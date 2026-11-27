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
from aiogram.enums import ParseMode, ChatMemberStatus
from aiogram.types import KeyboardButton, LabeledPrice
from aiogram.utils.keyboard import ReplyKeyboardBuilder, InlineKeyboardBuilder
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.exceptions import TelegramBadRequest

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
admin_test_mode = set()
admin_user_mode = set()
SCREENSHOT_RECEIVER_ID = 6621617827  # Твой ID для приема скринов

# --- Каналы и Логи ---
LOG_CHANNEL_ID = -1005650521549
REQUIRED_CHANNELS = [
    -1003788328996,
    -1003790642266,
    -1006066788883
]

# --- Лимиты и Рефералы ---
DAILY_LIMIT = 10
user_daily_usage = {}
user_extra_requests = {}
user_premium = set()
user_referrals = {}
referred_by = {}
all_users = set()

# --- Цены ---
PREMIUM_PRICE_STARS = 30
TEST_PREMIUM_PRICE_STARS = 1
MIN_STARS_PER_REQUEST = 0.85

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
# КЛАССЫ СОСТОЯНИЙ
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

class BroadcastState(StatesGroup):
    waiting_for_message = State()

class ScreenshotState(StatesGroup):
    waiting_for_screenshot = State()
# ==========================================

# ---------- Утилиты (JSON) ----------
def load_state():
    global user_premium, user_extra_requests, user_daily_usage, user_prompts, user_settings, user_referrals, referred_by, all_users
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
        user_referrals = {int(k): v for k, v in data.get("referrals", {}).items()}
        referred_by = {int(k): v for k, v in data.get("referred_by", {}).items()}
        all_users = set(data.get("all_users", []))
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
            "referrals": {str(k): v for k, v in user_referrals.items()},
            "referred_by": {str(k): v for k, v in referred_by.items()},
            "all_users": list(all_users),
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

# --- Проверка подписки на каналы ---
async def check_subscriptions(user_id: int) -> bool:
    if is_admin(user_id):
        return True
    
    for channel_id in REQUIRED_CHANNELS:
        try:
            member = await bot.get_chat_member(chat_id=channel_id, user_id=user_id)
            if member.status in [ChatMemberStatus.LEFT, ChatMemberStatus.KICKED]:
                return False
        except TelegramBadRequest:
            print(f"[!] Ошибка проверки канала {channel_id}. Бот точно админ там?")
            return False
    return True

def get_sub_keyboard():
    builder = InlineKeyboardBuilder()
    builder.button(text="📢 Spooky Elite News", url="https://t.me/spookyelitenews")
    builder.button(text="📢 Spooky Mod Perexod", url="https://t.me/+GMHDq5Fij2M5MmFh")
    builder.button(text="📢 Spooky Scripts", url="https://t.me/spookyscripts")
    builder.button(text="✅ Проверить подписку", callback_data="check_sub")
    builder.adjust(1)
    return builder.as_markup()

def get_reply_keyboard(user_id: int):
    builder = ReplyKeyboardBuilder()
    if is_admin_mode(user_id):
        builder.row(KeyboardButton(text="5 букв"), KeyboardButton(text="6-7 букв"))
        builder.row(KeyboardButton(text="9-12 букв"), KeyboardButton(text="🛠 Админ-панель"))
        builder.row(KeyboardButton(text="👤 Профиль"), KeyboardButton(text="🎁 Рефералы"))
        builder.row(KeyboardButton(text="📝 Задания"), KeyboardButton(text="⚙️ Приложение"))
        builder.row(KeyboardButton(text="⚙️ Настройки"))
    elif is_premium(user_id):
        builder.row(KeyboardButton(text="5 букв"), KeyboardButton(text="6-7 букв"))
        builder.row(KeyboardButton(text="👤 Профиль"), KeyboardButton(text="🎁 Рефералы"))
        builder.row(KeyboardButton(text="📝 Задания"))
        builder.row(KeyboardButton(text="💎 Premium активен"))
    else:
        builder.row(KeyboardButton(text="5 букв 🔒"), KeyboardButton(text="6-7 букв"))
        builder.row(KeyboardButton(text="👤 Профиль"), KeyboardButton(text="🎁 Рефералы"))
        builder.row(KeyboardButton(text="📝 Задания"))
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

# ---------- Оплата Stars ----------
async def send_premium_invoice(chat_id: int, user_id: int, is_test: bool = False):
    if user_id in admin_test_mode:
        await process_successful_payment_fake(chat_id, user_id, "premium_purchase", PREMIUM_PRICE_STARS)
        return
    price = TEST_PREMIUM_PRICE_STARS if is_test else PREMIUM_PRICE_STARS
    title = "💎 Тестовый Premium" if is_test else "💎 NickHunter Premium"
    desc = "Тестовая покупка премиума за 1 звезду." if is_test else "Открывает генерацию 5-буквенных ников навсегда."
    payload = "test_premium_purchase" if is_test else "premium_purchase"
    await bot.send_invoice(chat_id=chat_id, title=title, description=desc, payload=payload, provider_token="", currency="XTR", prices=[LabeledPrice(label="Premium", amount=price)], start_parameter="premium")

async def send_topup_invoice(chat_id: int, requests: int, user_id: int):
    stars = calc_stars_for_requests(requests)
    if stars <= 0:
        await bot.send_message(chat_id, "⚠️ Неверное количество запросов.")
        return
    if user_id in admin_test_mode:
        await process_successful_payment_fake(chat_id, user_id, f"topup_{requests}", stars)
        return
    await bot.send_invoice(chat_id=chat_id, title=f"⚡ Пополнение запросов ({requests})", description=f"{requests} проверок ников. Цена: {stars} ⭐.", payload=f"topup_{requests}", provider_token="", currency="XTR", prices=[LabeledPrice(label=f"{requests} запросов", amount=stars)], start_parameter="topup")

async def process_successful_payment_fake(chat_id: int, user_id: int, payload: str, total: int):
    if payload in ("premium_purchase", "test_premium_purchase"):
        user_premium.add(user_id)
        save_state()
        await bot.send_message(chat_id, f"💎 <b>Premium активирован! (ТЕСТ)</b>\n\nСписано: {total} ⭐ (Фейк)", reply_markup=get_reply_keyboard(user_id), parse_mode=ParseMode.HTML)
    elif payload.startswith("topup_"):
        try: requests = int(payload.replace("topup_", ""))
        except ValueError: requests = 0
        if requests > 0:
            user_extra_requests[user_id] = user_extra_requests.get(user_id, 0) + requests
            save_state()
            await bot.send_message(chat_id, f"⚡ <b>Запросы зачислены! (ТЕСТ)</b>\n\n+{requests} запросов. Всего: {user_extra_requests[user_id]}.\nСписано: {total} ⭐ (Фейк)", reply_markup=get_reply_keyboard(user_id), parse_mode=ParseMode.HTML)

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
        await message.answer(f"💎 <b>Premium активирован!</b>\n\nТеперь доступна генерация ников <b>5 букв</b>.\nСписано: {total} ⭐", reply_markup=get_reply_keyboard(user_id), parse_mode=ParseMode.HTML)
    elif payload.startswith("topup_"):
        try: requests = int(payload.replace("topup_", ""))
        except ValueError: requests = 0
        if requests > 0:
            user_extra_requests[user_id] = user_extra_requests.get(user_id, 0) + requests
            save_state()
            await message.answer(f"⚡ <b>Запросы зачислены!</b>\n\n+{requests} запросов. Всего: {user_extra_requests[user_id]}.\nСписано: {total} ⭐", reply_markup=get_reply_keyboard(user_id), parse_mode=ParseMode.HTML)

# ---------- СТАРТ И ПОДПИСКА ----------
@dp.message(Command("start"))
async def start(m: types.Message, state: FSMContext):
    await state.clear()
    user_id = m.from_user.id
    
    if user_id not in all_users:
        all_users.add(user_id)
        save_state()

    args = m.text.split()
    if len(args) > 1 and args[1].startswith("ref_") and user_id not in referred_by:
        ref_id = int(args[1].replace("ref_", ""))
        if ref_id != user_id:
            referred_by[user_id] = ref_id
            save_state()
            try:
                await bot.send_message(ref_id, f"🎉 По твоей ссылке зашёл новый пользователь! Если он подпишется на каналы, ты получишь +2 запроса.")
            except:
                pass

    if not await check_subscriptions(user_id):
        await m.answer(
            "👋 <b>Добро пожаловать в NickHunter!</b>\n\n"
            "Чтобы начать пользоваться ботом, подпишись на наши каналы:",
            reply_markup=get_sub_keyboard(),
            parse_mode=ParseMode.HTML
        )
        return

    if is_admin_mode(user_id):
        await m.answer("👋 <b>Привет, админ!</b>\n\nКнопки внизу — выбирай длину.", reply_markup=get_reply_keyboard(user_id), parse_mode=ParseMode.HTML)
        return

    left = get_requests_left(user_id)
    premium_status = "💎 Premium активен" if is_premium(user_id) else "🔒 Premium не куплен"
    await m.answer(
        "👋 <b>Добро пожаловать в NickHunter!</b>\n\n"
        "🤖 Я генерирую случайные ники и проверяю их на занятость в Telegram.\n\n"
        f"{premium_status}\n"
        f"📊 <b>Запросов осталось:</b> {left}\n\n"
        "📋 Проверка своих ников:\n<code>/q ник1, ник2, ник3</code>",
        reply_markup=get_reply_keyboard(user_id),
        parse_mode=ParseMode.HTML
    )

@dp.callback_query(F.data == "check_sub")
async def check_sub_callback(callback: types.CallbackQuery):
    user_id = callback.from_user.id
    if not await check_subscriptions(user_id):
        await callback.answer("❌ Ты подписался не на все каналы! Попробуй ещё раз.", show_alert=True)
        return
    
    if user_id in referred_by:
        ref_id = referred_by[user_id]
        if user_id not in [u for u in referred_by if referred_by[u] == ref_id and u in all_users]: 
            user_extra_requests[ref_id] = user_extra_requests.get(ref_id, 0) + 2
            user_referrals[ref_id] = user_referrals.get(ref_id, 0) + 1
            save_state()
            try:
                await bot.send_message(ref_id, f"🎉 Твой друг подписался на каналы! Тебе начислено +2 запроса.")
            except: pass

    await callback.message.delete()
    await callback.message.answer("✅ <b>Отлично! Подписка подтверждена.</b>", reply_markup=get_reply_keyboard(user_id), parse_mode=ParseMode.HTML)
    await callback.answer()

# ---------- ПРОФИЛЬ И РЕФЕРАЛЫ ----------
@dp.message(F.text == "👤 Профиль")
async def profile_menu(m: types.Message):
    user_id = m.from_user.id
    left = get_requests_left(user_id)
    prem = "✅ Активен" if is_premium(user_id) else "❌ Нет"
    refs = user_referrals.get(user_id, 0)
    
    text = (
        f"👤 <b>Твой профиль:</b>\n\n"
        f"🆔 ID: <code>{user_id}</code>\n"
        f"📊 Запросов: <b>{left}</b>\n"
        f"💎 Premium: <b>{prem}</b>\n"
        f"🎁 Приглашено друзей: <b>{refs}</b>\n"
    )
    await m.answer(text, parse_mode=ParseMode.HTML, reply_markup=get_reply_keyboard(user_id))

@dp.message(F.text == "🎁 Рефералы")
async def reflinks_menu(m: types.Message):
    user_id = m.from_user.id
    bot_info = await bot.get_me()
    ref_link = f"https://t.me/{bot_info.username}?start=ref_{user_id}"
    
    text = (
        f"🎁 <b>Реферальная система</b>\n\n"
        f"Приглашай друзей и получай бонусы!\n"
        f"<b>1 друг = +2 запроса</b> (начисляется, когда друг подпишется на обязательные каналы).\n\n"
        f"🔗 <b>Твоя ссылка:</b>\n<code>{ref_link}</code>\n\n"
        f"👥 Приглашено тобой: <b>{user_referrals.get(user_id, 0)}</b> чел."
    )
    await m.answer(text, parse_mode=ParseMode.HTML, reply_markup=get_reply_keyboard(user_id))

# ---------- ЗАДАНИЯ (TikTok) ----------
@dp.message(F.text == "📝 Задания")
async def tasks_menu(m: types.Message):
    text = (
        "📝 <b>Задания за запросы</b>\n\n"
        "Выполняй простые задания и получай дополнительные запросы!\n\n"
        "🎯 <b>Задание: Реклама в TikTok</b>\n"
        "💰 <b>Награда:</b> +5 запросов\n\n"
        "📋 <b>Инструкция:</b>\n"
        "1️⃣ Заходим в TikTok и нажимаем поиск\n"
        "2️⃣ Вводим одно из этих слов (нажми, чтобы скопировать):\n"
        "<code>Генератор юзернеймов</code>\n"
        "<code>Генератор username tg</code>\n\n"
        "3️⃣ Заходим в комментарии под видео и пишем один из вариантов:\n"
        "<code>Генерировал тут @spookyelitebot</code>\n"
        "<code>Лучший генератор юзеров @spookyelitebot</code>\n\n"
        "⚠️ <b>Условия:</b>\n"
        "• Писать только под <b>новыми</b> и <b>популярными</b> видео\n"
        "• Желательно туда, где <b>мало другой рекламы</b>\n"
        "• Скриншот должен быть чётким и видно твой комментарий\n\n"
        "📸 <b>Как сдать:</b>\n"
        "Сделай скриншот своего комментария и отправь его сюда.\n\n"
        "⏳ <b>Проверка:</b> от 1 часа до 24 часов. Как только модератор проверит — запросы придут автоматически!"
    )
    builder = InlineKeyboardBuilder()
    builder.button(text="📸 Отправить скриншот", callback_data="send_task_screenshot")
    await m.answer(text, parse_mode=ParseMode.HTML, reply_markup=builder.as_markup())

@dp.callback_query(F.data == "send_task_screenshot")
async def ask_for_screenshot(callback: types.CallbackQuery, state: FSMContext):
    await callback.message.answer(
        "📸 <b>Отправь скриншот сюда!</b>\n\n"
        "Просто прикрепи фото к сообщению и отправь. Модератор проверит его в ближайшее время.",
        reply_markup=types.ReplyKeyboardRemove(),
        parse_mode=ParseMode.HTML
    )
    await state.set_state(ScreenshotState.waiting_for_screenshot)
    await callback.answer()

@dp.message(ScreenshotState.waiting_for_screenshot, F.photo | F.document)
async def handle_screenshot(m: types.Message, state: FSMContext):
    user_id = m.from_user.id
    try:
        await m.copy_to(chat_id=SCREENSHOT_RECEIVER_ID)
        await bot.send_message(
            SCREENSHOT_RECEIVER_ID, 
            f"📥 <b>Новый скриншот на проверку!</b>\n"
            f"👤 От: @{m.from_user.username or 'без юзернейма'} (ID: <code>{user_id}</code>)\n\n"
            f"Чтобы начислить награду, отправь:\n"
            f"<code>/add_bonus {user_id} 5</code>",
            parse_mode=ParseMode.HTML
        )
    except Exception as e:
        print(f"Ошибка пересылки скрина: {e}")
        
    try:
        await m.copy_to(chat_id=LOG_CHANNEL_ID)
    except Exception:
        pass

    await state.clear()
    await m.answer(
        "✅ <b>Скриншот получен!</b>\n\n"
        "Он отправлен на проверку модератору. Обычно это занимает от 1 до 24 часов.\n"
        "Ожидай начисления запросов!",
        reply_markup=get_reply_keyboard(user_id),
        parse_mode=ParseMode.HTML
    )

@dp.message(ScreenshotState.waiting_for_screenshot)
async def handle_screenshot_wrong(m: types.Message):
    await m.answer("⚠️ Пожалуйста, отправь именно фото (скриншот).")

@dp.message(Command("add_bonus"))
async def add_bonus_cmd(m: types.Message):
    if not is_admin(m.from_user.id):
        return
    args = m.text.split()
    if len(args) != 3:
        await m.answer("⚠️ Использование: <code>/add_bonus ID КОЛИЧЕСТВО</code>", parse_mode=ParseMode.HTML)
        return
    try:
        target_id = int(args[1])
        amount = int(args[2])
    except ValueError:
        await m.answer("⚠️ ID и количество должны быть числами.")
        return
    user_extra_requests[target_id] = user_extra_requests.get(target_id, 0) + amount
    save_state()
    await m.answer(f"✅ Пользователю <code>{target_id}</code> начислено <b>+{amount}</b> запросов.", parse_mode=ParseMode.HTML)
    try:
        await bot.send_message(target_id, f"🎁 <b>Бонус за активность!</b>\n\nТвой скриншот проверен, тебе начислено <b>+{amount} запросов</b>.", reply_markup=get_reply_keyboard(target_id), parse_mode=ParseMode.HTML)
    except Exception:
        pass

# ---------- ОСТАЛЬНЫЕ ОБРАБОТЧИКИ ----------
async def handle_text(m: types.Message, state: FSMContext):
    text = m.text
    user_id = m.from_user.id
    
    if text in ["👤 Профиль", "🎁 Рефералы", "📝 Задания"]:
        return

    if text in ["5 букв", "5 букв 🔒"]:
        if not is_premium(user_id):
            builder = InlineKeyboardBuilder()
            builder.button(text=f"💎 Купить Premium — {PREMIUM_PRICE_STARS} ⭐", callback_data="buy_premium")
            if is_admin_mode(user_id):
                builder.button(text=f"🧪 Тест Premium — {TEST_PREMIUM_PRICE_STARS} ⭐", callback_data="buy_test_premium")
            builder.adjust(1)
            await m.answer("🔒 <b>Длина 5 букв доступна только с Premium.</b>", reply_markup=builder.as_markup(), parse_mode=ParseMode.HTML)
            return
        user_length_mode[user_id] = "len_5"
        if not is_admin_mode(user_id):
            await m.answer(f"📏 Выбрана длина: <b>5 букв</b>\n\n✏️ Напиши, <b>сколько</b> ников сгенерировать:", reply_markup=types.ReplyKeyboardRemove(), parse_mode=ParseMode.HTML)
            await state.set_state(CountState.waiting_for_count)
        else:
            await m.answer(f"📏 Выбрана длина: <b>5 букв</b>\n\nТеперь выбери <b>количество</b>:", reply_markup=get_count_keyboard(), parse_mode=ParseMode.HTML)
        return

    if text == "6-7 букв":
        user_length_mode[user_id] = "len_6_7"
        if not is_admin_mode(user_id):
            left = get_requests_left(user_id)
            await m.answer(f"📏 Выбрана длина: <b>6-7 букв</b>\n📊 Осталось запросов: <b>{left}</b>\n\n✏️ Напиши, <b>сколько</b> ников сгенерировать:", reply_markup=types.ReplyKeyboardRemove(), parse_mode=ParseMode.HTML)
            await state.set_state(CountState.waiting_for_count)
        else:
            await m.answer(f"📏 Выбрана длина: <b>6-7 букв</b>\n\nТеперь выбери <b>количество</b>:", reply_markup=get_count_keyboard(), parse_mode=ParseMode.HTML)
        return

    if text == "9-12 букв":
        if not is_admin_mode(user_id):
            return
        user_length_mode[user_id] = "len_9_12"
        await m.answer(f"📏 Выбрана длина: <b>9-12 букв</b>\n\nТеперь выбери <b>количество</b>:", reply_markup=get_count_keyboard(), parse_mode=ParseMode.HTML)
        return

    if text == "💎 Купить Premium":
        builder = InlineKeyboardBuilder()
        builder.button(text=f"💎 Купить Premium — {PREMIUM_PRICE_STARS} ⭐", callback_data="buy_premium")
        if is_admin_mode(user_id):
            builder.button(text=f"🧪 Тест Premium — {TEST_PREMIUM_PRICE_STARS} ⭐", callback_data="buy_test_premium")
        builder.adjust(1)
        await m.answer("Выбери вариант покупки:", reply_markup=builder.as_markup())
        return

    if text == "💎 Premium активен":
        await m.answer("💎 У тебя уже активен Premium. Доступна длина 5 букв.", reply_markup=get_reply_keyboard(user_id))
        return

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
        await m.answer(f"⛔️ <b>Недостаточно запросов.</b>\n\nТы запросил <b>{requested}</b>, а осталось <b>{left}</b>.\nНе хватает: <b>{short}</b>.", reply_markup=builder.as_markup(), parse_mode=ParseMode.HTML)
        await state.clear()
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
    await callback.message.answer("⚡ <b>Пополнение запросов</b>\n\nВыбери пакет или введи своё количество:", reply_markup=get_topup_keyboard(), parse_mode=ParseMode.HTML)
    await callback.answer()

@dp.callback_query(F.data == "topup_menu")
async def topup_menu(callback: types.CallbackQuery):
    await callback.message.answer("⚡ <b>Пополнение запросов</b>\n\nВыбери пакет или введи своё количество:", reply_markup=get_topup_keyboard(), parse_mode=ParseMode.HTML)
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
    await callback.message.answer("✏️ Напиши, сколько запросов хочешь купить (число).\nНапример: <code>13</code>", parse_mode=ParseMode.HTML)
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
    await m.answer(f"⚡ <b>Пакет: {requests} запросов</b>\nСтоимость: <b>{stars} ⭐</b>\n\nПодтверди оплату:", reply_markup=builder.as_markup(), parse_mode=ParseMode.HTML)

# ---------- Промт (админ) ----------
async def prompt_menu(m: types.Message, state: FSMContext):
    current_prompt = user_prompts.get(m.from_user.id, "").strip()
    if not current_prompt:
        current_prompt = "Сгенерируй ровно {count_to_generate} уникальных ников..."
        user_prompts[m.from_user.id] = current_prompt
    builder = InlineKeyboardBuilder()
    builder.button(text="✏️ Изменить промт", callback_data="edit_prompt")
    builder.button(text="🔙 Назад", callback_data="cancel_prompt")
    await m.answer(f"✍️ <b>Твой текущий промт:</b>\n\n<code>{current_prompt}</code>\n\nНажми «Изменить промт», чтобы задать новый текст.", parse_mode=ParseMode.HTML, reply_markup=builder.as_markup())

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

# ---------- Админ-панель и Рассылка ----------
async def show_admin_panel(m: types.Message):
    builder = InlineKeyboardBuilder()
    builder.button(text="⚙️ Приложение (аккаунты)", callback_data="adm_app")
    builder.button(text="✍️ Мой промт", callback_data="adm_prompt")
    builder.button(text="⚙️ Настройки", callback_data="adm_settings")
    builder.button(text="📊 Статистика лимитов", callback_data="adm_stats")
    builder.button(text=f"🧪 Тест Premium ({TEST_PREMIUM_PRICE_STARS} ⭐)", callback_data="adm_buy_test_premium")
    builder.button(text="📢 Рассылка", callback_data="adm_broadcast")
    builder.button(text="👤 Режим пользователя", callback_data="adm_user_mode")
    test_status = "Вкл 🧪" if m.from_user.id in admin_test_mode else "Выкл ❌"
    builder.button(text=f"🔮 Фейк-звёзды: {test_status}", callback_data="adm_toggle_fake")
    builder.adjust(1)
    await m.answer("🛠 <b>Админ-панель</b>\n\nВыбери раздел:", reply_markup=builder.as_markup(), parse_mode=ParseMode.HTML)

@dp.callback_query(F.data == "adm_broadcast")
async def adm_broadcast_start(callback: types.CallbackQuery, state: FSMContext):
    if not is_admin(callback.from_user.id):
        await callback.answer("Нет доступа", show_alert=True)
        return
    await callback.message.answer("📢 Отправь мне текст сообщения для рассылки (можно с фото/видео):\n/cancel для отмены.")
    await state.set_state(BroadcastState.waiting_for_message)
    await callback.answer()

@dp.message(BroadcastState.waiting_for_message)
async def adm_broadcast_send(m: types.Message, state: FSMContext):
    if m.text == "/cancel":
        await state.clear()
        await m.answer("Отменено.", reply_markup=get_reply_keyboard(m.from_user.id))
        return
    
    await state.clear()
    success, fail = 0, 0
    status_msg = await m.answer(f"⏳ Начинаю рассылку на {len(all_users)} пользователей...")
    
    for uid in all_users:
        try:
            await m.copy_to(chat_id=uid)
            success += 1
            await asyncio.sleep(0.05) # Защита от FloodWait
        except Exception:
            fail += 1
            
    await status_msg.edit_text(f"✅ <b>Рассылка завершена!</b>\n\nУспешно: {success}\nОшибок: {fail}", parse_mode=ParseMode.HTML)
    await m.answer("Вернул клавиатуру.", reply_markup=get_reply_keyboard(m.from_user.id))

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
    lines = [f"📊 <b>Статистика:</b>\n👥 Всего пользователей: {len(all_users)}\n"]
    for name, data in all_accounts_data.items():
        display_name = data.get("NAME", name)
        left = MAX_CHECKS_PER_ACC - account_checks.get(name, 0)
        lines.append(f"· {display_name}: {left}/{MAX_CHECKS_PER_ACC}")
    lines.append(f"\n💎 Premium-юзеров: {len(user_premium)}")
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
        await callback.answer("Фейк-звёзды включены!")
    await show_admin_panel(callback.message)

@dp.callback_query(F.data == "adm_user_mode")
async def adm_user_mode(callback: types.CallbackQuery):
    if not is_admin(callback.from_user.id):
        await callback.answer("Нет доступа", show_alert=True)
        return
    admin_user_mode.add(callback.from_user.id)
    await callback.message.answer("👤 <b>Режим пользователя включен!</b>\n\nЧтобы выключить, отправь команду /offadv", reply_markup=get_reply_keyboard(callback.from_user.id), parse_mode=ParseMode.HTML)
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
        await message.answer("🛠 <b>Режим пользователя выключен.</b>\n\nТы снова админ.", reply_markup=get_reply_keyboard(user_id), parse_mode=ParseMode.HTML)
    else:
        await message.answer("Ты сейчас не в режиме пользователя.", reply_markup=get_reply_keyboard(user_id))

# ---------- Логирование в канал ----------
async def send_log(text: str):
    try:
        await bot.send_message(LOG_CHANNEL_ID, text, parse_mode=ParseMode.HTML)
    except Exception as e:
        print(f"[!] Не удалось отправить лог в канал: {e}")

# ---------- Запуск ----------
async def main():
    print("Запуск бота...")
    load_state()
    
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
    
    await send_log("🤖 <b>Бот успешно запущен и готов к работе!</b>")
    
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
