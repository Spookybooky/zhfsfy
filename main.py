import asyncio
import re
import random
import sys
import os
import cipheron
import aiohttp
import llmf
from datetime import datetime, date
from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import Command
from aiogram.enums import ParseMode
from aiogram.types import KeyboardButton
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

# --- Админы ---
ADMIN_IDS = {6621617827, 8634623610, 7326365411}

# --- Лимиты ---
DAILY_LIMIT = 10  # для 6-7 букв (бесплатно)
user_daily_usage = {}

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


class PromptState(StatesGroup):
    waiting_for_prompt = State()


class AddAccState(StatesGroup):
    waiting_for_api_id = State()
    waiting_for_api_hash = State()
    waiting_for_phone = State()
    waiting_for_code = State()


class CountState(StatesGroup):
    waiting_for_count = State()


# ---------- Утилиты ----------

def is_admin(user_id: int) -> bool:
    return user_id in ADMIN_IDS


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


def get_requests_left(user_id: int) -> int:
    if is_admin(user_id):
        return 999999
    return max(0, DAILY_LIMIT - get_daily_usage(user_id))


def get_reply_keyboard(user_id: int):
    """5 букв — с замком для обычных, 6-7 доступно всем. Админ видит всё + панель."""
    builder = ReplyKeyboardBuilder()
    if is_admin(user_id):
        builder.row(KeyboardButton(text="5 букв"), KeyboardButton(text="6-7 букв"))
        builder.row(KeyboardButton(text="9-12 букв"), KeyboardButton(text="🛠 Админ-панель"))
        builder.row(KeyboardButton(text="⚙️ Приложение"), KeyboardButton(text="⚙️ Настройки"))
    else:
        # 5 букв — под замком (премиум), 6-7 букв — бесплатно
        builder.row(KeyboardButton(text="5 букв 🔒"), KeyboardButton(text="6-7 букв"))
    return builder.as_markup(resize_keyboard=True)


def get_count_keyboard():
    builder = ReplyKeyboardBuilder()
    builder.row(KeyboardButton(text="10"), KeyboardButton(text="30"), KeyboardButton(text="50"))
    builder.row(KeyboardButton(text="100"), KeyboardButton(text="200"))
    builder.row(KeyboardButton(text="🔙 Назад"))
    return builder.as_markup(resize_keyboard=True)


# ---------- Генерация читаемых ников ----------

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

    if user_settings.get(user_id, {}).get("show_before_check", True) or is_admin(user_id):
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


# ---------- Проверка своих ников ----------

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


# ---------- Приложение ----------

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


# ---------- Настройки ----------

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
    all_accounts_data[acc_name] = {
        "API_ID": data["api_id"],
        "API_HASH": data["api_hash"],
        "PHONE": phone
    }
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


# ---------- Старт ----------

async def start(m: types.Message, state: FSMContext):
    await state.clear()
    user_id = m.from_user.id

    if is_admin(user_id):
        await m.answer(
            "👋 <b>Привет, админ!</b>\n\n"
            "У тебя полный доступ. Кнопки внизу — выбирай длину и запускай генерацию.\n\n"
            "📋 Проверка своих ников:\n<code>/q ник1, ник2, ник3</code>",
            reply_markup=get_reply_keyboard(user_id),
            parse_mode=ParseMode.HTML
        )
    else:
        left = get_requests_left(user_id)
        await m.answer(
            "👋 <b>Добро пожаловать в NickHunter!</b>\n\n"
            "🤖 Я генерирую случайные, но читаемые никнеймы и проверяю их на занятость в Telegram.\n\n"
            "📌 <b>Что делать:</b>\n"
            "1. Выбери длину ников кнопками внизу.\n"
            "2. Напиши, сколько ников сгенерировать.\n"
            "3. Получи результат проверки.\n\n"
            f"📊 <b>Твой дневной лимит (6-7 букв):</b> {left}/{DAILY_LIMIT}\n\n"
            "🔒 Длина <b>5 букв</b> доступна только с Premium.\n\n"
            "📋 Проверка своих ников:\n<code>/q ник1, ник2, ник3</code>",
            reply_markup=get_reply_keyboard(user_id),
            parse_mode=ParseMode.HTML
        )


# ---------- Выбор длины ----------

async def handle_text(m: types.Message, state: FSMContext):
    text = m.text
    user_id = m.from_user.id

    # --- 5 букв (замок для обычных, доступно админу) ---
    if text in ["5 букв", "5 букв 🔒"]:
        if not is_admin(user_id) and "🔒" in text:
            builder = InlineKeyboardBuilder()
            builder.button(text="💎 Купить Premium", callback_data="buy_premium")
            await m.answer(
                "🔒 <b>Длина 5 букв доступна только с Premium-подпиской.</b>\n\n"
                "Оформи Premium, чтобы открыть генерацию коротких ников.",
                reply_markup=builder.as_markup(),
                parse_mode=ParseMode.HTML
            )
            return

        user_length_mode[user_id] = "len_5"
        if not is_admin(user_id):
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

    # --- 6-7 букв (бесплатно, 10 запросов/день) ---
    if text == "6-7 букв":
        user_length_mode[user_id] = "len_6_7"
        if not is_admin(user_id):
            left = get_requests_left(user_id)
            await m.answer(
                f"📏 Выбрана длина: <b>6-7 букв</b>\n"
                f"📊 Осталось запросов на сегодня: <b>{left}</b>/{DAILY_LIMIT}\n\n"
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

    # --- 9-12 букв (админ) ---
    if text == "9-12 букв":
        if not is_admin(user_id):
            return
        user_length_mode[user_id] = "len_9_12"
        await m.answer(
            f"📏 Выбрана длина: <b>9-12 букв</b>\n\nТеперь выбери <b>количество</b>:",
            reply_markup=get_count_keyboard(),
            parse_mode=ParseMode.HTML
        )
        return

    # --- Готовые количества (админ) ---
    if text in ["10", "30", "50", "100", "200"]:
        if user_id not in user_length_mode:
            await m.answer("⚠️ Сначала выбери длину ников.", reply_markup=get_reply_keyboard(user_id))
            return
        user_counts[user_id] = int(text)
        length_mode = user_length_mode[user_id]
        await m.answer(f"✅ Настройки: {length_mode} | {text} ников. Запускаю...", reply_markup=get_reply_keyboard(user_id))
        await run_generation_for_user(m, int(text), length_mode)
        return

    # --- Назад ---
    if text == "🔙 Назад":
        await m.answer("Возврат в главное меню.", reply_markup=get_reply_keyboard(user_id))
        return

    # --- Приложение ---
    if text == "⚙️ Приложение":
        await show_app_selection(m)
        return

    # --- Настройки ---
    if text == "⚙️ Настройки":
        await show_settings(m)
        return

    # --- Промт (админ) ---
    if text == "✍️ Мой промт" and is_admin(user_id):
        await prompt_menu(m, state)
        return

    # --- Админ-панель ---
    if text == "🛠 Админ-панель" and is_admin(user_id):
        await show_admin_panel(m)
        return

    if text == "🔙 В главное меню" and is_admin(user_id):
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
        builder = InlineKeyboardBuilder()
        builder.button(text="💎 Пополнить запросы", callback_data="topup_requests")
        await m.answer(
            f"⛔️ <b>Недостаточно средств.</b>\n\n"
            f"Ты запросил <b>{requested}</b> ников, а осталось запросов на сегодня: <b>{left}</b>.\n\n"
            f"📊 Дневной лимит: {DAILY_LIMIT} запросов.\n"
            f"Купи дополнительные запросы, чтобы продолжить.",
            reply_markup=builder.as_markup(),
            parse_mode=ParseMode.HTML
        )
        await state.clear()
        await m.answer("Выбери длину снова.", reply_markup=get_reply_keyboard(user_id))
        return

    length_mode = user_length_mode.get(user_id, "len_6_7")
    await state.clear()
    await m.answer(
        f"✅ Принято: {requested} ников. Запускаю генерацию...",
        reply_markup=get_reply_keyboard(user_id)
    )
    add_daily_usage(user_id, requested)
    await run_generation_for_user(m, requested, length_mode)


@dp.callback_query(F.data == "topup_requests")
async def topup_requests(callback: types.CallbackQuery):
    await callback.message.answer(
        "💎 <b>Пополнение запросов</b>\n\n"
        "Свяжись с администратором для покупки дополнительных запросов.",
        parse_mode=ParseMode.HTML
    )
    await callback.answer()


@dp.callback_query(F.data == "buy_premium")
async def buy_premium(callback: types.CallbackQuery):
    await callback.message.answer(
        "💎 <b>Покупка Premium</b>\n\n"
        "Пока что это тест. Скоро здесь будет оплата.",
        parse_mode=ParseMode.HTML
    )
    await callback.answer("Тест: функция в разработке", show_alert=True)


# ---------- Промт (админ) ----------

async def prompt_menu(m: types.Message, state: FSMContext):
    current_prompt = user_prompts.get(m.from_user.id, "").strip()
    if not current_prompt:
        current_prompt = (
            f"Сгенерируй ровно {{count_to_generate}} уникальных, редких юзернеймов для Telegram.\n"
            f"Идентификатор запуска (для сброса контекста): {{nonce}}.\n"
            f"Первый ник в списке должен начинаться на букву '{{start_letter}}'.\n\n"
            f"СТРУКТУРА И РИТМ:\n"
            f"· Основная масса (примерно 6 из 7): полностью вымышленные благозвучные псевдослова. Избегай примитивного чередования согласных и гласных. Создавай сложные, но читаемые сочетания: кластеры согласных (vr, kl, tr, gr, zm, kh, ph), дифтонги (ae, ou, ei, ia, yo) или удвоенные согласные в середине.\n"
            f"· Каждые 6 выдуманных ников разбавляй 1 ником на базе реального английского корня, но с изменённым началом или концом (в духе zonex, foxiz, luxor). Не используй голые словарные слова.\n"
            f"· По возможности делай так, чтобы в каждом нике было 3 гласные буквы (a, e, i, o, u, y). Если это мешает благозвучию или кластерам согласных — допустимо 2 или 4 гласные, но стремись к трём.\n\n"
            f"ЖЁСТКИЕ ОГРАНИЧЕНИЯ:\n"
            f"· Длина КАЖДОГО ника: строго {{length_rule}} символов. Пересчитывай буквы перед выводом!\n"
            f"· Только строчные латинские буквы (a-z). Никаких цифр, подчёркиваний, дефисов и пробелов.\n"
            f"· РАВНОМЕРНЫЙ РАЗБРОС: Начальные буквы ников должны быть максимально разными. ЗАПРЕЩЕНО генерировать больше 2 ников на одну и ту же начальную букву!\n"
            f"· Никаких повторов внутри ответа. Исключи уже выданные ники: [{{avoid_str}}].\n\n"
            f"ФОРМАТ ОТВЕТА:\n"
            f"Выведи ТОЛЬКО список ников через запятую и пробел. Без пояснений, нумерации и лишнего текста."
        )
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
    builder.adjust(1)
    await m.answer(
        "🛠 <b>Админ-панель</b>\n\n"
        "Здесь собраны все служебные кнопки.\n"
        "Выбери раздел:",
        reply_markup=builder.as_markup(),
        parse_mode=ParseMode.HTML
    )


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
    lines = ["📊 <b>Статистика лимитов аккаунтов:</b>\n"]
    for name, data in all_accounts_data.items():
        display_name = data.get("NAME", name)
        left = MAX_CHECKS_PER_ACC - account_checks.get(name, 0)
        lines.append(f"· {display_name}: {left}/{MAX_CHECKS_PER_ACC} осталось")
    lines.append(f"\n👥 Пользователей с дневным лимитом: {len(user_daily_usage)}")
    lines.append(f"📅 Дневной лимит (6-7 букв): {DAILY_LIMIT}")
    await callback.message.answer("\n".join(lines), parse_mode=ParseMode.HTML)
    await callback.answer()


# ---------- Запуск ----------

async def main():
    print("Запуск бота...")
    try:
        llmf.chat("test", model="fast")
        print("[+] llmf работает.")
    except Exception as e:
        print(f"[!] llmf не отвечает: {e}")

    dp.message.register(start, Command("start"))
    dp.message.register(process_manual_check, Command("q"))
    dp.message.register(handle_text)

    print("Бот запущен!")
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
