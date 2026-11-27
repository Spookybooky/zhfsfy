import asyncio
import re
import random
import sys
import os
import math
import json
import cipheron
import aiohttp
import llmf
from datetime import datetime, date
from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import Command
from aiogram.enums import ParseMode
from aiogram.types import KeyboardButton, LabeledPrice
from aiogram.utils.keyboard import ReplyKeyboardBuilder, InlineKeyboardBuilder
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup

# Подмена библиотеки шифрования для Telethon
sys.modules['cryptg'] = cipheron

from telethon import TelegramClient, functions
from telethon.errors import UsernamePurchaseAvailableError, UsernameNotOccupiedError, FloodWaitError, UsernameInvalidError
from config import BOT_TOKEN, API_ID, API_HASH, PHONE, ACCOUNTS

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()

# --- Глобальные хранилища ---
clients = {}
user_selected_app = {}
user_prompts = {}
user_counts = {}
user_settings = {}
user_length_mode = {}

# --- Админы и их режимы ---
ADMIN_IDS = {6621617827, 8634623610, 7326365411}
admin_test_mode = set()  # сюда добавляются ID админов, у которых вкл. фейк-звезды
admin_user_mode = set()  # сюда добавляются ID админов, которые зашли в "режим пользователя"

# --- Лимиты ---
DAILY_LIMIT = 10
user_daily_usage = {}      # user_id -> {"date": date, "used": int}
user_extra_requests = {}   # user_id -> int (докупленные запросы)
user_premium = set()       # user_id с Premium

# --- Цены в Stars ---
PREMIUM_PRICE_STARS = 30
TEST_PREMIUM_PRICE_STARS = 1  # Тестовый премиум
BASE_STARS_PER_REQUEST = 1.0
MIN_STARS_PER_REQUEST = 0.85

# --- Данные аккаунтов ---
account_checks = {name: 0 for name in ["main", "acc_1", "acc_2", "acc_3", "acc_4", "acc_5"]}
MAX_CHECKS_PER_ACC = 200

all_accounts_data = {
    "main": {"API_ID": API_ID, "API_HASH": API_HASH, "PHONE": PHONE, "NAME": "Scrtyb"},
    "acc_1": {"API_ID": ACCOUNTS["acc_1"]["API_ID"], "API_HASH": ACCOUNTS["acc_1"]["API_HASH"], "PHONE": ACCOUNTS["acc_1"]["PHONE"], "NAME": "Acc_1"},
    "acc_2": {"API_ID": ACCOUNTS["acc_2"]["API_ID"], "API_HASH": ACCOUNTS["acc_2"]["API_HASH"], "PHONE": ACCOUNTS["acc_2"]["PHONE"], "NAME": "Acc_2"},
    "acc_3": {"API_ID": ACCOUNTS["acc_3"]["API_ID"], "API_HASH": ACCOUNTS["acc_3"]["API_HASH"], "PHONE": ACCOUNTS["acc_3"]["PHONE"], "NAME": "Rluon"},
    "acc_4": {"API_ID": ACCOUNTS["acc_4"]["API_ID"], "API_HASH": ACCOUNTS["acc_4"]["API_HASH"], "PHONE": ACCOUNTS["acc_4"]["PHONE"], "NAME": "Ванек"},
}

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_FILE = "limits.json"

# ==========================================
# КЛАССЫ СОСТОЯНИЙ (СТРОГО ДО ДЕКОРАТОРОВ!)
# ==========================================
class PromptState(StatesGroup):
    waiting_for_prompt = State()

class AddAccState(StatesGroup):
    waiting_for_api_id = State()
    waiting_for_api_hash = State()
    waiting_for_phone = State()
    waiting_for_code = State()

class CountState(StatesGroup):
    waiting_for_count = State()

class TopupState(StatesGroup):
    waiting_for_custom_amount = State()
# ==========================================

# ---------- Утилиты (JSON) ----------
def load_state():
    global user_premium, user_extra_requests, user_daily_usage, user_prompts, user_settings
    if not os.path.exists(DATA_FILE):
        return
    try:
        with open(DATA_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        user_premium = set(data.get("premium", []))
        user_extra_requests = {int(k): v for k, v in data.get("extra", {}).items()}
        user_daily_usage = {
            int(k): {"date": date.fromisoformat(v["date"]), "used": v["used"]}
            for k, v in data.get("daily", {}).items()
        }
        user_prompts = {int(k): v for k, v in data.get("prompts", {}).items()}
        user_settings = {int(k): v for k, v in data.get("settings", {}).items()}
        print(f"[+] Загружено состояние: {len(user_premium)} премиумов, {len(user_extra_requests)} пополнений")
    except Exception as e:
        print(f"[!] Ошибка загрузки состояния: {e}")

def save_state():
    try:
        os.makedirs(os.path.dirname(DATA_FILE) if os.path.dirname(DATA_FILE) else ".", exist_ok=True)
        data = {
            "premium": list(user_premium),
            "extra": {str(k): v for k, v in user_extra_requests.items()},
            "daily": {str(k): {"date": v["date"].isoformat(), "used": v["used"]} for k, v in user_daily_usage.items()},
            "prompts": {str(k): v for k, v in user_prompts.items()},
            "settings": {str(k): v for k, v in user_settings.items()},
        }
        with open(DATA_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    except Exception as e:
        print(f"[!] Ошибка сохранения состояния: {e}")


def calc_stars_for_requests(requests: int) -> int:
    if requests <= 0:
        return 0
    if requests <= 10:
        return requests
    raw = requests * MIN_STARS_PER_REQUEST
    stars = max(math.ceil(raw), 1)
    return min(stars, requests)


def is_admin(user_id: int) -> bool:
    return user_id in ADMIN_IDS


def is_admin_mode(user_id: int) -> bool:
    return is_admin(user_id) and user_id not in admin_user_mode


def is_premium(user_id: int) -> bool:
    return user_id in user_premium or is_admin_mode(user_id)


def get_daily_usage(user_id: int) -> int:
    today = date.today()
    data = user_daily_usage.get(user_id)
    if not data or data["date"] != today:
        user_daily_usage[user_id] = {"date": today, "used": 0}
        return 0
    return data["used"]


def add_daily_usage(user_id: int, amount: int):
    today = date.today()
    data = user_daily_usage.get(user_id)
    if not data or data["date"] != today:
        user_daily_usage[user_id] = {"date": today, "used": amount}
    else:
        data["used"] += amount
    save_state()


def get_requests_left(user_id: int) -> int:
    if is_admin_mode(user_id):
        return 999999
    daily_left = max(0, DAILY_LIMIT - get_daily_usage(user_id))
    extra = user_extra_requests.get(user_id, 0)
    return daily_left + extra


def consume_requests(user_id: int, amount: int):
    if is_admin_mode(user_id):
        return
    today = date.today()
    data = user_daily_usage.get(user_id)
    if not data or data["date"] != today:
        user_daily_usage[user_id] = {"date": today, "used": 0}
        data = user_daily_usage[user_id]
    daily_left = max(0, DAILY_LIMIT - data["used"])
    from_daily = min(amount, daily_left)
    data["used"] += from_daily
    remaining = amount - from_daily
    if remaining > 0:
        user_extra_requests[user_id] = max(0, user_extra_requests.get(user_id, 0) - remaining)
    save_state()


def get_reply_keyboard(user_id: int):
    builder = ReplyKeyboardBuilder()
    if is_admin_mode(user_id):
        builder.row(KeyboardButton(text="5 букв"), KeyboardButton(text="6-7 букв"))
        builder.row(KeyboardButton(text="9-12 букв"), KeyboardButton(text="🛠 Админ-панель"))
        builder.row(KeyboardButton(text="⚙️ Приложение"), KeyboardButton(text="⚙️ Настройки"))
    elif is_premium(user_id):
        builder.row(KeyboardButton(text="5 букв"), KeyboardButton(text="6-7 букв"))
        builder.row(KeyboardButton(text="💎 Premium активен"))
    else:
        builder.row(KeyboardButton(text="5 букв 🔒"), KeyboardButton(text="6-7 букв"))
        builder.row(KeyboardButton(text="💎 Купить Premium"))
    return builder.as_markup(resize_keyboard=True)


def get_count_keyboard():
    builder = ReplyKeyboardBuilder()
    builder.row(KeyboardButton(text="10"), KeyboardButton(text="30"), KeyboardButton(text="50"))
    builder.row(KeyboardButton(text="100"), KeyboardButton(text="200"))
    builder.row(KeyboardButton(text="🔙 Назад"))
    return builder.as_markup(resize_keyboard=True)


def get_topup_keyboard():
    builder = InlineKeyboardBuilder()
    for req in (10, 20, 50):
        stars = calc_stars_for_requests(req)
        builder.button(text=f"{req} запросов — {stars} ⭐", callback_data=f"topup_buy_{req}")
    builder.button(text="✏️ Своё количество", callback_data="topup_custom")
    builder.adjust(1)
    return builder.as_markup()


# ---------- Генерация ников ----------
VOWELS = "aeiouy"
CONSONANTS = "bcdfghjklmnpqrstvwxz"
CONSONANT_CLUSTERS = ["vr", "kl", "tr", "gr", "zm", "kh", "ph", "br", "dr", "fl",
                      "gl", "pl", "pr", "sk", "sl", "sm", "sn", "sp", "st", "sw",
                      "th", "ch", "sh", "wh", "fr", "cr", "bl", "cl"]
DIPHTHONGS = ["ae", "ou", "ei", "ia", "yo", "ai", "au", "ea", "ie", "oa", "oi", "ue", "ui", "eo"]

def generate_random_nick(target_length: int) -> str:
    for _ in range(50):
        parts = []
        total = 0
        if random.random() < 0.5:
            chunk = random.choice(CONSONANT_CLUSTERS)
        else:
            chunk = random.choice(CONSONANTS)
        parts.append(chunk)
        total += len(chunk)
        while total < target_length:
            remaining = target_length - total
            r = random.random()
            if r < 0.55:
                if remaining >= 2 and random.random() < 0.35:
                    chunk = random.choice(DIPHTHONGS)
                else:
                    chunk = random.choice(VOWELS)
            else:
                if remaining >= 2 and random.random() < 0.4:
                    chunk = random.choice(CONSONANT_CLUSTERS)
                else:
                    chunk = random.choice(CONSONANTS)
            if total + len(chunk) > target_length:
                if total < target_length:
                    if random.random() < 0.5:
                        chunk = random.choice(VOWELS)
                    else:
                        chunk = random.choice(CONSONANTS)
                if total + len(chunk) > target_length:
                    break
            parts.append(chunk)
            total += len(chunk)
        name = "".join(parts)
        if len(name) != target_length:
            continue
        v_count = sum(1 for ch in name if ch in VOWELS)
        if v_count < 2:
            continue
        if re.search(r'[bcdfghjklmnpqrstvwxz]{4,}', name):
            continue
        if re.match(r'^[bcdfghjklmnpqrstvwxz]{3,}', name):
            continue
        return name
    return "".join(random.choices(VOWELS + CONSONANTS, k=target_length))


def generate_nick_batch(count: int, length_mode: str) -> list[str]:
    if length_mode == "len_5":
        lengths = [5]
    elif length_mode == "len_6_7":
        lengths = [6, 7]
    elif length_mode == "len_9_12":
        lengths = list(range(9, 13))
    else:
        lengths = list(range(5, 13))
    result = []
    seen = set()
    attempts = 0
    max_attempts = count * 30
    while len(result) < count and attempts < max_attempts:
        attempts += 1
        L = random.choice(lengths)
        nick = generate_random_nick(L)
        if nick in seen:
            continue
        seen.add(nick)
        result.append(nick)
    return result


# ---------- Telethon ----------
async def get_client(client_name: str, message: types.Message = None) -> TelegramClient:
    global clients
    if client_name in clients:
        return clients[client_name]
    if client_name not in all_accounts_data:
        return None
    data = all_accounts_data[client_name]
    session_path = os.path.join(BASE_DIR, "main_belarus_1_session" if client_name == "main" else f"session_{client_name}")
    print(f"\n[!] Подключение аккаунта '{client_name}'...")
    client = TelegramClient(session_path, data["API_ID"], data["API_HASH"])
    await client.connect()
    if await client.is_user_authorized():
        clients[client_name] = client
        return client
    if message:
        display_name = data.get("NAME", client_name)
        await message.answer(f"🔐 Нет сессии для <b>{display_name}</b>. Генерирую QR...", parse_mode=ParseMode.HTML)
        try:
            qr_login = await client.qr_login()
            url = qr_login.url
            async with aiohttp.ClientSession() as session:
                async with session.get(f"https://api.qrserver.com/v1/create-qr-code/?size=300x300&data={url}") as resp:
                    if resp.status == 200:
                        photo = types.BufferedInputFile(await resp.read(), filename="qr.png")
                        await message.answer_photo(photo, caption=f"📱 Вход в {display_name}.\nНастройки → Устройства → Подключить устройство.")
            try:
                await asyncio.wait_for(qr_login.wait(), timeout=60)
                clients[client_name] = client
                await message.answer(f"✅ Аккаунт <b>{display_name}</b> авторизован!", parse_mode=ParseMode.HTML)
                return client
            except asyncio.TimeoutError:
                await message.answer("⏰ Время вышло.")
                await client.disconnect()
                return None
        except Exception as e:
            await message.answer(f"❌ Ошибка: {e}")
            await client.disconnect()
            return None
    else:
        await client.disconnect()
        return None


async def check_username_via_tg(username: str, client_name: str) -> tuple[bool, str]:
    global account_checks
    if account_checks.get(client_name, 0) >= MAX_CHECKS_PER_ACC:
        return False, f"🚨 Лимит проверок для {client_name} исчерпан (200/200)."
    tg_client = clients.get(client_name)
    if not tg_client:
        return False, f"🚨 Клиент '{client_name}' не подключен."
    if username.endswith('_bot'):
        return False, f"❌ @{username} — занят (бот)"
    try:
        await tg_client(functions.contacts.ResolveUsernameRequest(username=username))
        account_checks[client_name] += 1
        return False, f"❌ @{username} — занят"
    except UsernameNotOccupiedError:
        account_checks[client_name] += 1
        return True, f"✅ @{username} — СВОБОДЕН"
    except UsernamePurchaseAvailableError:
        account_checks[client_name] += 1
        return False, f"💎 @{username} — Fragment"
    except UsernameInvalidError:
        account_checks[client_name] += 1
        return False, f"⚠️ @{username} — невалидный ник"
    except FloodWaitError as e:
        return False, f"🚨 @{username} — FloodWait! Ждать {e.seconds} сек."
    except Exception as e:
        return False, f"🚨 @{username} — ошибка ({type(e).__name__})"


# ---------- Генерация ----------
async def run_generation_for_user(message: types.Message, count_to_request: int, length_mode: str):
    user_id = message.from_user.id
    client_name = user_selected_app.get(user_id, "main")
    if account_checks.get(client_name, 0) >= MAX_CHECKS_PER_ACC:
        display_name = all_accounts_data.get(client_name, {}).get("NAME", client_name)
        await message.answer(f"⛔️ Лимит проверок для аккаунта <b>{display_name}</b> исчерпан (200/200). Выбери другой аккаунт.", parse_mode=ParseMode.HTML)
        return
    display_name = all_accounts_data.get(client_name, {}).get("NAME", client_name)
    await message.answer(
        f"🔄 Подключаю аккаунт [{display_name}] (осталось проверок: {MAX_CHECKS_PER_ACC - account_checks.get(client_name, 0)})...",
        reply_markup=get_reply_keyboard(user_id)
    )
    if not await get_client(client_name, message):
        return
    await message.answer(f"🎲 Генерирую {count_to_request} случайных читаемых ников...")
    names_to_check = generate_nick_batch(count_to_request, length_mode)
    if not names_to_check:
        await message.answer("🤷 Не удалось сгенерировать ники. Попробуй еще раз.")
        return
    if len(names_to_check) < count_to_request:
        await message.answer(f"⚠️ Сгенерировано только {len(names_to_check)} ников из {count_to_request}.")
    if user_settings.get(user_id, {}).get("show_before_check", True) or is_admin_mode(user_id):
        preview = ", ".join(names_to_check[:20]) + ("..." if len(names_to_check) > 20 else "")
        await message.answer(
            f"👀 <b>Предпросмотр ({len(names_to_check)} ников):</b>\n<code>{preview}</code>\n\nНачинаю проверку...",
            parse_mode=ParseMode.HTML
        )
        await asyncio.sleep(2)
    status_msg = await message.answer(f"🔍 Проверяю ники через [{display_name}]...")
    free_results = []
    all_results = []
    for i, name in enumerate(names_to_check):
        if account_checks.get(client_name, 0) >= MAX_CHECKS_PER_ACC:
            await message.answer(f"⛔️ Достигнут лимит проверок для аккаунта {display_name}. Проверка остановлена.")
            break
        await status_msg.edit_text(
            f"🔍 Проверяю {i+1}/{len(names_to_check)}: @{name}\n"
            f"✅ Свободных: {len(free_results)}\n"
            f"📉 Осталось проверок: {MAX_CHECKS_PER_ACC - account_checks.get(client_name, 0)}"
        )
        is_free, result_text = await check_username_via_tg(name, client_name)
        if "FloodWait" in result_text:
            await message.answer(f"⛔️ {result_text}\nПроверка остановлена.")
            break
        all_results.append(result_text)
        if is_free:
            free_results.append(result_text)
        await asyncio.sleep(1.2)
    if not all_results and not free_results:
        return
    final_message = f"📊 <b>Найдено {len(free_results)} свободных ников:</b>\n\n"
    final_message += "\n".join(free_results) if free_results else "Свободных не найдено."
    final_message += f"\n\n📋 <b>Полный лог ({len(all_results)} шт.):</b>\n" + "\n".join(all_results)
    for j in range(0, len(final_message), 4000):
        await message.answer(final_message[j:j+4000], parse_mode=ParseMode.HTML)


# ---------- /q ----------
async def process_manual_check(message: types.Message):
    user_id = message.from_user.id
    client_name = user_selected_app.get(user_id, "main")
    display_name = all_accounts_data.get(client_name, {}).get("NAME", client_name)
    if account_checks.get(client_name, 0) >= MAX_CHECKS_PER_ACC:
        await message.answer(f"⛔️ Лимит проверок для аккаунта <b>{display_name}</b> исчерпан (200/200).", parse_mode=ParseMode.HTML)
        return
    await message.answer(f"🔄 Подключаю аккаунт [{display_name}]...")
    if not await get_client(client_name, message):
        return
    text = message.text.removeprefix("/q").strip()
    raw_names = text.replace("@", "").split(',')
    names_to_check = []
    for n in raw_names:
        found = re.findall(r'[a-z]{5,12}', n.lower())
        if found:
            names_to_check.extend(found)
    names_to_check = list(dict.fromkeys(names_to_check))[:100]
    if not names_to_check:
        await message.answer("⚠️ Пример: <code>/q apple, banana, testuser</code>", parse_mode=ParseMode.HTML)
        return
    status_msg = await message.answer(f"🔍 Проверяю {len(names_to_check)} ников...")
    free_results = []
    all_results = []
    for i, name in enumerate(names_to_check):
        if account_checks.get(client_name, 0) >= MAX_CHECKS_PER_ACC:
            await message.answer(f"⛔️ Достигнут лимит проверок для {display_name}. Остановлено.")
            break
        await status_msg.edit_text(
            f"🔍 {i+1}/{len(names_to_check)}: @{name}\n"
            f"✅ Свободных: {len(free_results)}\n"
            f"📉 Осталось: {MAX_CHECKS_PER_ACC - account_checks.get(client_name, 0)}"
        )
        is_free, result_text = await check_username_via_tg(name, client_name)
        if "FloodWait" in result_text:
            await message.answer(f"⛔️ {result_text}\nПроверка остановлена.")
            break
        all_results.append(result_text)
        if is_free:
            free_results.append(result_text)
        await asyncio.sleep(1.2)
    if not all_results and not free_results:
        return
    final_message = f"📊 <b>Найдено {len(free_results)} свободных:</b>\n\n"
    final_message += "\n".join(free_results) if free_results else "Свободных не найдено."
    final_message += f"\n\n📋 <b>Полный лог:</b>\n" + "\n".join(all_results)
    for j in range(0, len(final_message), 4000):
        await message.answer(final_message[j:j+4000], parse_mode=ParseMode.HTML)


# ---------- Приложение / настройки ----------
async def show_app_selection(message: types.Message):
    builder = InlineKeyboardBuilder()
    for name, data in all_accounts_data.items():
        display_name = data.get("NAME", name)
        current_mark = "✅ " if name == user_selected_app.get(message.from_user.id, "main") else ""
        checks_left = MAX_CHECKS_PER_ACC - account_checks.get(name, 0)
        builder.button(text=f"{current_mark}{display_name} ({checks_left}/200)", callback_data=f"set_app_{name}")
    await message.answer("Выбери аккаунт для проверки:", reply_markup=builder.as_markup())


@dp.callback_query(F.data.startswith("set_app_"))
async def set_app_callback(callback: types.CallbackQuery):
    app_name = callback.data.replace("set_app_", "")
    user_selected_app[callback.from_user.id] = app_name
    display_name = all_accounts_data.get(app_name, {}).get("NAME", app_name)
    checks_left = MAX_CHECKS_PER_ACC - account_checks.get(app_name, 0)
    await callback.message.edit_text(f"✅ Выбран аккаунт: <b>{display_name}</b>\n📉 Осталось проверок: {checks_left}/200", parse_mode=ParseMode.HTML)
    await callback.answer()


async def show_settings(m: types.Message):
    builder = InlineKeyboardBuilder()
    show_before = user_settings.get(m.from_user.id, {}).get("show_before_check", True)
    status = "Вкл ✅" if show_before else "Выкл ❌"
    builder.button(text=f"1. Показ списка: {status}", callback_data="toggle_show_before")
    builder.button(text="2. Поменять ИИ", callback_data="change_ai")
    builder.button(text="3. Добавить устройство", callback_data="add_device")
    builder.adjust(1)
    await m.answer("⚙️ <b>Настройки:</b>", reply_markup=builder.as_markup(), parse_mode=ParseMode.HTML)


@dp.callback_query(F.data == "toggle_show_before")
async def toggle_show_before(callback: types.CallbackQuery):
    user_settings.setdefault(callback.from_user.id, {})
    current = user_settings[callback.from_user.id].get("show_before_check", True)
    user_settings[callback.from_user.id]["show_before_check"] = not current
    save_state()
    await show_settings(callback.message)
    await callback.answer("Обновлено!")


@dp.callback_query(F.data == "change_ai")
async def change_ai(callback: types.CallbackQuery):
    builder = InlineKeyboardBuilder()
    builder.button(text="llmf (бесплатно)", callback_data="ai_llmf")
    builder.button(text="GigaChat (нужен ключ)", callback_data="ai_gigachat")
    builder.adjust(1)
    await callback.message.answer("🧠 Выбери ИИ для генерации:", reply_markup=builder.as_markup())
    await callback.answer()


@dp.callback_query(F.data.startswith("ai_"))
async def set_ai(callback: types.CallbackQuery):
    await callback.message.answer("ℹ️ Смена ИИ в разработке. Пока используется llmf.")
    await callback.answer()


@dp.callback_query(F.data == "add_device")
async def add_device_start(callback: types.CallbackQuery, state: FSMContext):
    await callback.message.answer(
        "📱 <b>Добавление нового аккаунта</b>\n\n"
        "1. Зайди на <a href='https://my.telegram.org'>my.telegram.org</a>\n"
        "2. Создай приложение (любое название)\n"
        "3. Отправь мне <b>API_ID</b> (цифры). /cancel для отмены.",
        parse_mode=ParseMode.HTML, disable_web_page_preview=True
    )
    await state.set_state(AddAccState.waiting_for_api_id)
    await callback.answer()


@dp.message(AddAccState.waiting_for_api_id)
async def add_acc_api_id(m: types.Message, state: FSMContext):
    if m.text == "/cancel":
        await state.clear(); await m.answer("Отменено.", reply_markup=get_reply_keyboard(m.from_user.id)); return
    try:
        api_id = int(m.text)
        await state.update_data(api_id=api_id)
        await m.answer("Шаг 2/3. Отправь <b>API_HASH</b>:")
        await state.set_state(AddAccState.waiting_for_api_hash)
    except:
        await m.answer("API_ID должен быть числом.")


@dp.message(AddAccState.waiting_for_api_hash)
async def add_acc_api_hash(m: types.Message, state: FSMContext):
    if m.text == "/cancel":
        await state.clear(); await m.answer("Отменено.", reply_markup=get_reply_keyboard(m.from_user.id)); return
    await state.update_data(api_hash=m.text.strip())
    await m.answer("Шаг 3/3. Отправь номер телефона (в формате +375...):")
    await state.set_state(AddAccState.waiting_for_phone)


@dp.message(AddAccState.waiting_for_phone)
async def add_acc_phone(m: types.Message, state: FSMContext):
    if m.text == "/cancel":
        await state.clear(); await m.answer("Отменено.", reply_markup=get_reply_keyboard(m.from_user.id)); return
    phone = m.text.strip()
    data = await state.get_data()
    acc_name = f"acc_{len(all_accounts_data)}"
    all_accounts_data[acc_name] = {"API_ID": data["api_id"], "API_HASH": data["api_hash"], "PHONE": phone}
    account_checks[acc_name] = 0
    await m.answer(f"🔄 Подключаюсь к аккаунту {phone}...")
    client = TelegramClient(os.path.join(BASE_DIR, f"session_{acc_name}"), data["api_id"], data["api_hash"])
    await client.connect()
    try:
        if not await client.is_user_authorized():
            await client.send_code_request(phone)
            await m.answer("📩 Отправь код из Telegram (5 цифр):")
            await state.set_state(AddAccState.waiting_for_code)
            await state.update_data(acc_name=acc_name)
            clients[f"pending_{acc_name}"] = client
            return
        else:
            clients[acc_name] = client
            await m.answer(f"✅ Аккаунт {acc_name} уже был авторизован и добавлен в пул!", reply_markup=get_reply_keyboard(m.from_user.id))
    except Exception as e:
        await m.answer(f"❌ Ошибка: {e}")
        await client.disconnect()
    await state.clear()


@dp.message(AddAccState.waiting_for_code)
async def add_acc_code(m: types.Message, state: FSMContext):
    if m.text == "/cancel":
        await state.clear(); await m.answer("Отменено.", reply_markup=get_reply_keyboard(m.from_user.id)); return
    data = await state.get_data()
    acc_name = data["acc_name"]
    client = clients.get(f"pending_{acc_name}")
    if not client:
        await m.answer("❌ Сессия потеряна. Начни заново.")
        await state.clear(); return
    try:
        await client.sign_in(data["PHONE"], m.text.strip())
        clients[acc_name] = client
        if f"pending_{acc_name}" in clients:
            del clients[f"pending_{acc_name}"]
        await m.answer(f"✅ Аккаунт {acc_name} успешно добавлен в пул! Лимит проверок: 200.", reply_markup=get_reply_keyboard(m.from_user.id))
    except Exception as e:
        await m.answer(f"❌ Ошибка авторизации: {e}")
    await state.clear()


# ---------- Оплата Stars и Фейк-режим ----------
async def send_premium_invoice(chat_id: int, user_id: int, is_test: bool = False):
    if user_id in admin_test_mode:
        await process_successful_payment_fake(chat_id, user_id, "premium_purchase", PREMIUM_PRICE_STARS)
        return
    
    price = TEST_PREMIUM_PRICE_STARS if is_test else PREMIUM_PRICE_STARS
    title = "💎 Тестовый Premium" if is_test else "💎 NickHunter Premium"
    desc = "Тестовая покупка премиума за 1 звезду." if is_test else "Открывает генерацию 5-буквенных ников навсегда."
    payload = "test_premium_purchase" if is_test else "premium_purchase"
    
    await bot.send_invoice(
        chat_id=chat_id,
        title=title,
        description=desc,
        payload=payload,
        provider_token="",
        currency="XTR",
        prices=[LabeledPrice(label="Premium", amount=price)],
        start_parameter="premium",
    )


async def send_topup_invoice(chat_id: int, requests: int, user_id: int):
    stars = calc_stars_for_requests(requests)
    if stars <= 0:
        await bot.send_message(chat_id, "⚠️ Неверное количество запросов.")
        return
    if user_id in admin_test_mode:
        await process_successful_payment_fake(chat_id, user_id, f"topup_{requests}", stars)
        return
    await bot.send_invoice(
        chat_id=chat_id,
        title=f"⚡ Пополнение запросов ({requests})",
        description=f"{requests} проверок ников. Цена: {stars} ⭐.",
        payload=f"topup_{requests}",
        provider_token="",
        currency="XTR",
        prices=[LabeledPrice(label=f"{requests} запросов", amount=stars)],
        start_parameter="topup",
    )


async def process_successful_payment_fake(chat_id: int, user_id: int, payload: str, total: int):
    if payload in ("premium_purchase", "test_premium_purchase"):
        user_premium.add(user_id)
        save_state()
        await bot.send_message(
            chat_id=chat_id,
            text=f"💎 <b>Premium активирован! (ТЕСТ)</b>\n\n"
                 f"Теперь тебе доступна генерация ников <b>5 букв</b>.\n"
                 f"Списано: {total} ⭐ (Фейк)",
            reply_markup=get_reply_keyboard(user_id),
            parse_mode=ParseMode.HTML
        )
    elif payload.startswith("topup_"):
        try:
            requests = int(payload.replace("topup_", ""))
        except ValueError:
            requests = 0
        if requests > 0:
            user_extra_requests[user_id] = user_extra_requests.get(user_id, 0) + requests
            save_state()
            await bot.send_message(
                chat_id=chat_id,
                text=f"⚡ <b>Запросы зачислены! (ТЕСТ)</b>\n\n"
                     f"+{requests} запросов. Всего: {user_extra_requests[user_id]}.\n"
                     f"Списано: {total} ⭐ (Фейк)",
                reply_markup=get_reply_keyboard(user_id),
                parse_mode=ParseMode.HTML
            )


@dp.pre_checkout_query()
async def process_pre_checkout(pre_checkout_q: types.PreCheckoutQuery):
    await pre_checkout_q.answer(ok=True)


@dp.message(F.successful_payment)
async def process_successful_payment(message: types.Message):
    payload = message.successful_payment.invoice_payload
    user_id = message.from_user.id
    total = message.successful_payment.total_amount

    if payload in ("premium_purchase", "test_premium_purchase"):
        user_premium.add(user_id)
        save_state()
        await message.answer(
            f"💎 <b>Premium активирован!</b>\n\n"
            f"Теперь тебе доступна генерация ников <b>5 букв</b>.\n"
            f"Списано: {total} ⭐",
            reply_markup=get_reply_keyboard(user_id),
            parse_mode=ParseMode.HTML
        )
    elif payload.startswith("topup_"):
        try:
            requests = int(payload.replace("topup_", ""))
        except ValueError:
            requests = 0
        if requests > 0:
            user_extra_requests[user_id] = user_extra_requests.get(user_id, 0) + requests
            save_state()
            await message.answer(
                f"⚡ <b>Запросы зачислены!</b>\n\n"
                f"+{requests} запросов. Всего дополнительных: {user_extra_requests[user_id]}.\n"
                f"Списано: {total} ⭐",
                reply_markup=get_reply_keyboard(user_id),
                parse_mode=ParseMode.HTML
            )
    else:
        await message.answer(f"✅ Платёж получен: {total} ⭐. Payload: {payload}")


# ---------- Старт ----------
async def start(m: types.Message, state: FSMContext):
    await state.clear()
    user_id = m.from_user.id
    if is_admin_mode(user_id):
        await m.answer(
            "👋 <b>Привет, админ!</b>\n\n"
            "У тебя полный доступ. Кнопки внизу — выбирай длину и запускай генерацию.\n\n"
            "📋 Проверка своих ников:\n<code>/q ник1, ник2, ник3</code>",
            reply_markup=get_reply_keyboard(user_id),
            parse_mode=ParseMode.HTML
        )
    else:
        left = get_requests_left(user_id)
        premium_status = "💎 Premium активен" if is_premium(user_id) else "🔒 Premium не куплен"
        await m.answer(
            "👋 <b>Добро пожаловать в NickHunter!</b>\n\n"
            "🤖 Я генерирую случайные, но читаемые никнеймы и проверяю их на занятость в Telegram.\n\n"
            f"{premium_status}\n"
            f"📊 <b>Запросов осталось:</b> {left} (дневной лимит 10 + докупленные)\n\n"
            "🔒 Длина <b>5 букв</b> доступна только с Premium (30 ⭐).\n"
            "🆓 Длина <b>6-7 букв</b> — 10 запросов/день бесплатно.\n\n"
            "📋 Проверка своих ников:\n<code>/q ник1, ник2, ник3</code>",
            reply_markup=get_reply_keyboard(user_id),
            parse_mode=ParseMode.HTML
        )


# ---------- Выбор длины ----------
async def handle_text(m: types.Message, state: FSMContext):
    text = m.text
    user_id = m.from_user.id

    # 5 букв
    if text in ["5 букв", "5 букв 🔒"]:
        if not is_premium(user_id):
            builder = InlineKeyboardBuilder()
            builder.button(text=f"💎 Купить Premium — {PREMIUM_PRICE_STARS} ⭐", callback_data="buy_premium")
            if is_admin_mode(user_id):
                builder.button(text=f"🧪 Тест Premium — {TEST_PREMIUM_PRICE_STARS} ⭐", callback_data="buy_test_premium")
            builder.adjust(1)
            await m.answer(
                "🔒 <b>Длина 5 букв доступна только с Premium.</b>\n\n"
                f"Стоимость: <b>{PREMIUM_PRICE_STARS} ⭐</b> (навсегда).\n"
                "Оформи подписку, чтобы открыть короткие ники.",
                reply_markup=builder.as_markup(),
                parse_mode=ParseMode.HTML
            )
            return
        user_length_mode[user_id] = "len_5"
        if not is_admin_mode(user_id):
            await m.answer(
                f"📏 Выбрана длина: <b>5 букв</b>\n\n"
                f"✏️ Напиши, <b>сколько</b> ников сгенерировать (число).",
                reply_markup=types.ReplyKeyboardRemove(),
                parse_mode=ParseMode.HTML
            )
            await state.set_state(CountState.waiting_for_count)
        else:
            await m.answer(
                f"📏 Выбрана длина: <b>5 букв</b>\n\nТеперь выбери <b>количество</b>:",
                reply_markup=get_count_keyboard(),
                parse_mode=ParseMode.HTML
            )
        return

    # 6-7 букв
    if text == "6-7 букв":
        user_length_mode[user_id] = "len_6_7"
        if not is_admin_mode(user_id):
            left = get_requests_left(user_id)
            await m.answer(
                f"📏 Выбрана длина: <b>6-7 букв</b>\n"
                f"📊 Осталось запросов: <b>{left}</b>\n\n"
                f"✏️ Напиши, <b>сколько</b> ников сгенерировать (число).",
                reply_markup=types.ReplyKeyboardRemove(),
                parse_mode=ParseMode.HTML
            )
            await state.set_state(CountState.waiting_for_count)
        else:
            await m.answer(
                f"📏 Выбрана длина: <b>6-7 букв</b>\n\nТеперь выбери <b>количество</b>:",
                reply_markup=get_count_keyboard(),
                parse_mode=ParseMode.HTML
            )
        return

    # 9-12 букв
    if text == "9-12 букв":
        if not is_admin_mode(user_id):
            return
        user_length_mode[user_id] = "len_9_12"
        await m.answer(
            f"📏 Выбрана длина: <b>9-12 букв</b>\n\nТеперь выбери <b>количество</b>:",
            reply_markup=get_count_keyboard(),
            parse_mode=ParseMode.HTML
        )
        return

    # Кнопка "Купить Premium"
    if text == "💎 Купить Premium":
        builder = InlineKeyboardBuilder()
        builder.button(text=f"💎 Купить Premium — {PREMIUM_PRICE_STARS} ⭐", callback_data="buy_premium")
        if is_admin_mode(user_id):
            builder.button(text=f"🧪 Тест Premium — {TEST_PREMIUM_PRICE_STARS} ⭐", callback_data="buy_test_premium")
        builder.adjust(1)
        await m.answer(
            "Выбери вариант покупки:",
            reply_markup=builder.as_markup()
        )
        return

    if text == "💎 Premium активен":
        await m.answer("💎 У тебя уже активен Premium. Доступна длина 5 букв.", reply_markup=get_reply_keyboard(user_id))
        return

    # Готовые количества (админ)
    if text in ["10", "30", "50", "100", "200"]:
        if user_id not in user_length_mode:
            await m.answer("⚠️ Сначала выбери длину ников.", reply_markup=get_reply_keyboard(user_id))
            return
        user_counts[user_id] = int(text)
        length_mode = user_length_mode[user_id]
        await m.answer(f"✅ Настройки: {length_mode} | {text} ников. Запускаю...", reply_markup=get_reply_keyboard(user_id))
        await run_generation_for_user(m, int(text), length_mode)
        return

    if text == "🔙 Назад":
        await m.answer("Возврат в главное меню.", reply_markup=get_reply_keyboard(user_id))
        return

    if text == "⚙️ Приложение":
        await show_app_selection(m)
        return

    if text == "⚙️ Настройки":
        await show_settings(m)
        return

    if text == "✍️ Мой промт" and is_admin_mode(user_id):
        await prompt_menu(m, state)
        return

    if text == "🛠 Админ-панель" and is_admin_mode(user_id):
        await show_admin_panel(m)
        return

    if text == "🔙 В главное меню" and is_admin_mode(user_id):
        await m.answer("Главное меню.", reply_markup=get_reply_keyboard(user_id))
        return

    if state and (await state.get_state()) == CountState.waiting_for_count.state:
        return

    await m.answer("Используй кнопки внизу или команду /q для проверки своих ников.", reply_markup=get_reply_keyboard(user_id))


@dp.message(CountState.waiting_for_count)
async def handle_count_input(m: types.Message, state: FSMContext):
    user_id = m.from_user.id
    text = m.text.strip()
    if text == "/cancel":
        await state.clear()
        await m.answer("Отменено.", reply_markup=get_reply_keyboard(user_id))
        return
    if not text.isdigit():
        await m.answer("⚠️ Напиши число, например: 5")
        return
    requested = int(text)
    if requested < 1:
        await m.answer("⚠️ Минимум 1.")
        return

    left = get_requests_left(user_id)
    if requested > left:
        short = requested - left
        builder = InlineKeyboardBuilder()
        builder.button(text=f"⚡ Докупить {short} запросов — {calc_stars_for_requests(short)} ⭐", callback_data=f"topup_buy_{short}")
        builder.button(text="⚡ Другой пакет", callback_data="topup_menu")
        builder.adjust(1)
        await m.answer(
            f"⛔️ <b>Недостаточно запросов.</b>\n\n"
            f"Ты запросил <b>{requested}</b>, а осталось <b>{left}</b>.\n"
            f"Не хватает: <b>{short}</b>.\n\n"
            f"Докупи запросы — они не сгорают и суммируются с дневным лимитом.",
            reply_markup=builder.as_markup(),
            parse_mode=ParseMode.HTML
        )
        await state.clear()
        await m.answer("Выбери длину снова.", reply_markup=get_reply_keyboard(user_id))
        return

    length_mode = user_length_mode.get(user_id, "len_6_7")
    await state.clear()
    await m.answer(f"✅ Принято: {requested} ников. Запускаю генерацию...", reply_markup=get_reply_keyboard(user_id))
    consume_requests(user_id, requested)
    await run_generation_for_user(m, requested, length_mode)


# ---------- Пополнение ----------
@dp.callback_query(F.data == "buy_premium")
async def buy_premium(callback: types.CallbackQuery):
    await send_premium_invoice(callback.message.chat.id, callback.from_user.id, is_test=False)
    await callback.answer()


@dp.callback_query(F.data == "buy_test_premium")
async def buy_test_premium(callback: types.CallbackQuery):
    if not is_admin(callback.from_user.id):
        await callback.answer("Доступно только админам", show_alert=True)
        return
    await send_premium_invoice(callback.message.chat.id, callback.from_user.id, is_test=True)
    await callback.answer()


@dp.callback_query(F.data == "topup_requests")
async def topup_requests(callback: types.CallbackQuery):
    await callback.message.answer(
        "⚡ <b>Пополнение запросов</b>\n\n"
        "Выбери пакет или введи своё количество.\n"
        "Чем больше — тем дешевле цена за 1 запрос:",
        reply_markup=get_topup_keyboard(),
        parse_mode=ParseMode.HTML
    )
    await callback.answer()


@dp.callback_query(F.data == "topup_menu")
async def topup_menu(callback: types.CallbackQuery):
    await callback.message.answer(
        "⚡ <b>Пополнение запросов</b>\n\n"
        "Выбери пакет или введи своё количество:",
        reply_markup=get_topup_keyboard(),
        parse_mode=ParseMode.HTML
    )
    await callback.answer()


@dp.callback_query(F.data.startswith("topup_buy_"))
async def topup_buy(callback: types.CallbackQuery):
    try:
        requests = int(callback.data.replace("topup_buy_", ""))
    except ValueError:
        await callback.answer("Ошибка", show_alert=True)
        return
    if requests <= 0:
        await callback.answer("Неверное количество", show_alert=True)
        return
    await send_topup_invoice(callback.message.chat.id, requests, callback.from_user.id)
    await callback.answer()


@dp.callback_query(F.data == "topup_custom")
async def topup_custom(callback: types.CallbackQuery, state: FSMContext):
    await callback.message.answer(
        "✏️ Напиши, сколько запросов хочешь купить (число).\n"
        "Чем больше — тем дешевле за 1 запрос.\n"
        "Например: <code>13</code> → 11 ⭐ (≈0.85 ⭐ за запрос).",
        parse_mode=ParseMode.HTML
    )
    await state.set_state(TopupState.waiting_for_custom_amount)
    await callback.answer()


@dp.message(TopupState.waiting_for_custom_amount)
async def topup_custom_amount(m: types.Message, state: FSMContext):
    text = m.text.strip()
    if text == "/cancel":
        await state.clear()
        await m.answer("Отменено.", reply_markup=get_reply_keyboard(m.from_user.id))
        return
    if not text.isdigit() or int(text) <= 0:
        await m.answer("⚠️ Напиши положительное число, например: 13")
        return
    requests = int(text)
    stars = calc_stars_for_requests(requests)
    await state.clear()
    builder = InlineKeyboardBuilder()
    builder.button(text=f"✅ Оплатить {stars} ⭐", callback_data=f"topup_buy_{requests}")
    await m.answer(
        f"⚡ <b>Пакет: {requests} запросов</b>\n"
        f"Стоимость: <b>{stars} ⭐</b>\n"
        f"Цена за 1 запрос: ≈{stars/requests:.2f} ⭐\n\n"
        f"Подтверди оплату:",
        reply_markup=builder.as_markup(),
        parse_mode=ParseMode.HTML
    )


# ---------- Промт (админ) ----------
async def prompt_menu(m: types.Message, state: FSMContext):
    current_prompt = user_prompts.get(m.from_user.id, "").strip()
    if not current_prompt:
        current_prompt = "Сгенерируй ровно {count_to_generate} уникальных ников..."
        user_prompts[m.from_user.id] = current_prompt
    builder = InlineKeyboardBuilder()
    builder.button(text="✏️ Изменить промт", callback_data="edit_prompt")
    builder.button(text="🔙 Назад", callback_data="cancel_prompt")
    await m.answer(
        f"✍️ <b>Твой текущий промт:</b>\n\n<code>{current_prompt}</code>\n\n"
        f"Нажми «Изменить промт», чтобы задать новый текст.",
        parse_mode=ParseMode.HTML,
        reply_markup=builder.as_markup()
    )


@dp.callback_query(F.data == "cancel_prompt")
async def cancel_prompt(callback: types.CallbackQuery):
    await callback.message.delete()
    await callback.message.answer("Действие отменено.", reply_markup=get_reply_keyboard(callback.from_user.id))
    await callback.answer()


@dp.callback_query(F.data == "edit_prompt")
async def edit_prompt(callback: types.CallbackQuery, state: FSMContext):
    await callback.message.answer("Отправь мне новый текст промта.")
    await state.set_state(PromptState.waiting_for_prompt)
    await callback.answer()


@dp.message(PromptState.waiting_for_prompt)
async def set_prompt(m: types.Message, state: FSMContext):
    if m.text == "/cancel":
        await state.clear(); await m.answer("Отменено.", reply_markup=get_reply_keyboard(m.from_user.id)); return
    user_prompts[m.from_user.id] = m.text
    builder = InlineKeyboardBuilder()
    builder.button(text="✅ Подтвердить промт", callback_data="confirm_prompt")
    await m.answer(f"📝 <b>Твой новый промт:</b>\n\n<code>{m.text}</code>\n\nПодтверди кнопкой ниже.", parse_mode=ParseMode.HTML, reply_markup=builder.as_markup())
    await state.clear()


@dp.callback_query(F.data == "confirm_prompt")
async def confirm_prompt(callback: types.CallbackQuery):
    await callback.message.edit_text("✅ Промт подтвержден и сохранен!", reply_markup=None)
    await callback.message.answer("Вернул клавиатуру.", reply_markup=get_reply_keyboard(callback.from_user.id))
    await callback.answer()


# ---------- Админ-панель ----------
async def show_admin_panel(m: types.Message):
    builder = InlineKeyboardBuilder()
    builder.button(text="⚙️ Приложение (аккаунты)", callback_data="adm_app")
    builder.button(text="✍️ Мой промт", callback_data="adm_prompt")
    builder.button(text="⚙️ Настройки", callback_data="adm_settings")
    builder.button(text="📊 Статистика лимитов", callback_data="adm_stats")
    
    # НОВАЯ КНОПКА ДЛЯ ТЕСТА ПРЕМИУМА
    builder.button(text=f"🧪 Купить тестовый Premium ({TEST_PREMIUM_PRICE_STARS} ⭐)", callback_data="adm_buy_test_premium")
    
    builder.button(text="👤 Режим пользователя", callback_data="adm_user_mode")
    
    test_status = "Вкл 🧪" if m.from_user.id in admin_test_mode else "Выкл ❌"
    builder.button(text=f"🔮 Фейк-звёзды: {test_status}", callback_data="adm_toggle_fake")
    
    builder.adjust(1)
    await m.answer("🛠 <b>Админ-панель</b>\n\nВыбери раздел:", reply_markup=builder.as_markup(), parse_mode=ParseMode.HTML)


# --- НОВЫЙ ОБРАБОТЧИК ДЛЯ ТЕСТА ПРЕМИУМА ИЗ АДМИНКИ ---
@dp.callback_query(F.data == "adm_buy_test_premium")
async def adm_buy_test_premium(callback: types.CallbackQuery):
    if not is_admin(callback.from_user.id):
        await callback.answer("Нет доступа", show_alert=True)
        return
    await send_premium_invoice(callback.message.chat.id, callback.from_user.id, is_test=True)
    await callback.answer()


@dp.callback_query(F.data == "adm_app")
async def adm_app(callback: types.CallbackQuery):
    if not is_admin(callback.from_user.id):
        await callback.answer("Нет доступа", show_alert=True)
        return
    await show_app_selection(callback.message)
    await callback.answer()


@dp.callback_query(F.data == "adm_prompt")
async def adm_prompt(callback: types.CallbackQuery, state: FSMContext):
    if not is_admin(callback.from_user.id):
        await callback.answer("Нет доступа", show_alert=True)
        return
    await prompt_menu(callback.message, state)
    await callback.answer()


@dp.callback_query(F.data == "adm_settings")
async def adm_settings(callback: types.CallbackQuery):
    if not is_admin(callback.from_user.id):
        await callback.answer("Нет доступа", show_alert=True)
        return
    await show_settings(callback.message)
    await callback.answer()


@dp.callback_query(F.data == "adm_stats")
async def adm_stats(callback: types.CallbackQuery):
    if not is_admin(callback.from_user.id):
        await callback.answer("Нет доступа", show_alert=True)
        return
    lines = ["📊 <b>Статистика:</b>\n"]
    for name, data in all_accounts_data.items():
        display_name = data.get("NAME", name)
        left = MAX_CHECKS_PER_ACC - account_checks.get(name, 0)
        lines.append(f"· {display_name}: {left}/{MAX_CHECKS_PER_ACC}")
    lines.append(f"\n💎 Premium-юзеров: {len(user_premium)}")
    lines.append(f"⚡ Юзеров с докупленными запросами: {len(user_extra_requests)}")
    await callback.message.answer("\n".join(lines), parse_mode=ParseMode.HTML)
    await callback.answer()


@dp.callback_query(F.data == "adm_toggle_fake")
async def adm_toggle_fake(callback: types.CallbackQuery):
    if not is_admin(callback.from_user.id):
        await callback.answer("Нет доступа", show_alert=True)
        return
    if callback.from_user.id in admin_test_mode:
        admin_test_mode.remove(callback.from_user.id)
        await callback.answer("Фейк-звёзды выключены")
    else:
        admin_test_mode.add(callback.from_user.id)
        await callback.answer("Фейк-звёзды включены! Покупки будут бесплатными.")
    await show_admin_panel(callback.message)


@dp.callback_query(F.data == "adm_user_mode")
async def adm_user_mode(callback: types.CallbackQuery):
    if not is_admin(callback.from_user.id):
        await callback.answer("Нет доступа", show_alert=True)
        return
    admin_user_mode.add(callback.from_user.id)
    await callback.message.answer(
        "👤 <b>Режим пользователя включен!</b>\n\n"
        "Админ-кнопки скрыты, работают лимиты и платные функции.\n"
        "Чтобы выключить, отправь команду /offadv",
        reply_markup=get_reply_keyboard(callback.from_user.id),
        parse_mode=ParseMode.HTML
    )
    await callback.answer()


@dp.message(Command("offadv"))
async def offadv_command(message: types.Message, state: FSMContext):
    user_id = message.from_user.id
    if not is_admin(user_id):
        await message.answer("У тебя нет доступа к этой команде.")
        return
    
    if user_id in admin_user_mode:
        admin_user_mode.remove(user_id)
        await state.clear()
        await message.answer(
            "🛠 <b>Режим пользователя выключен.</b>\n\n"
            "Ты снова админ. Админ-панель вернулась.",
            reply_markup=get_reply_keyboard(user_id),
            parse_mode=ParseMode.HTML
        )
    else:
        await message.answer("Ты сейчас не в режиме пользователя.", reply_markup=get_reply_keyboard(user_id))


# ---------- Запуск ----------
async def main():
    print("Запуск бота...")
    load_state()  # Загружаем данные при старте
    
    try:
        llmf.chat("test", model="fast")
        print("[+] llmf работает.")
    except Exception as e:
        print(f"[!] llmf не отвечает: {e}")

    dp.message.register(start, Command("start"))
    dp.message.register(process_manual_check, Command("q"))
    dp.message.register(offadv_command, Command("offadv"))
    dp.message.register(handle_text)

    print("Бот запущен!")
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
