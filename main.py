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
user_with_digits = {} # Использовать ли цифры (0-o, 1-i)

# --- Админы и их режимы ---
ADMIN_IDS = {6621617827, 8634623610, 7326365411}
admin_test_mode = set()
admin_user_mode = set()
SCREENSHOT_RECEIVER_ID = 6621617827

# --- Каналы и Логи ---
LOG_CHANNEL_ID = -1005650521549
REQUIRED_CHANNELS = [-1003788328996, -1003790642266, -1006066788883]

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
class EvalState(StatesGroup):
    waiting_for_username = State()
# ==========================================

# ---------- Утилиты (JSON) ----------
def load_state():
    global user_premium, user_extra_requests, user_daily_usage, user_prompts, user_settings, user_referrals, referred_by, all_users
    if not os.path.exists(DATA_FILE): return
    try:
        with open(DATA_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        user_premium = set(data.get("premium", []))
        user_extra_requests = {int(k): v for k, v in data.get("extra", {}).items()}
        user_daily_usage = {int(k): {"date": date.fromisoformat(v["date"]), "used": v["used"]} for k, v in data.get("daily", {}).items()}
        user_prompts = {int(k): v for k, v in data.get("prompts", {}).items()}
        user_settings = {int(k): v for k, v in data.get("settings", {}).items()}
        user_referrals = {int(k): v for k, v in data.get("referrals", {}).items()}
        referred_by = {int(k): v for k, v in data.get("referred_by", {}).items()}
        all_users = set(data.get("all_users", []))
    except Exception as e: print(f"[!] Ошибка загрузки: {e}")

def save_state():
    try:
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
        with open(DATA_FILE, "w", encoding="utf-8") as f: json.dump(data, f, ensure_ascii=False, indent=2)
    except Exception as e: print(f"[!] Ошибка сохранения: {e}")

def calc_stars_for_requests(requests: int) -> int:
    if requests <= 0: return 0
    if requests <= 10: return requests
    raw = requests * MIN_STARS_PER_REQUEST
    return min(max(math.ceil(raw), 1), requests)

def is_admin(user_id: int) -> bool: return user_id in ADMIN_IDS
def is_admin_mode(user_id: int) -> bool: return is_admin(user_id) and user_id not in admin_user_mode
def is_premium(user_id: int) -> bool: return user_id in user_premium or is_admin_mode(user_id)

def get_daily_usage(user_id: int) -> int:
    today = date.today()
    data = user_daily_usage.get(user_id)
    if not data or data["date"] != today:
        user_daily_usage[user_id] = {"date": today, "used": 0}
        return 0
    return data["used"]

def get_requests_left(user_id: int) -> int:
    if is_admin_mode(user_id): return 999999
    daily_left = max(0, DAILY_LIMIT - get_daily_usage(user_id))
    return daily_left + user_extra_requests.get(user_id, 0)

def consume_requests(user_id: int, amount: int):
    if is_admin_mode(user_id): return
    today = date.today()
    data = user_daily_usage.get(user_id)
    if not data or data["date"] != today:
        user_daily_usage[user_id] = {"date": today, "used": 0}
        data = user_daily_usage[user_id]
    daily_left = max(0, DAILY_LIMIT - data["used"])
    from_daily = min(amount, daily_left)
    data["used"] += from_daily
    rem = amount - from_daily
    if rem > 0: user_extra_requests[user_id] = max(0, user_extra_requests.get(user_id, 0) - rem)
    save_state()

# --- Проверка подписки на каналы ---
async def check_subscriptions(user_id: int) -> bool:
    if is_admin(user_id): return True
    for channel_id in REQUIRED_CHANNELS:
        try:
            member = await bot.get_chat_member(chat_id=channel_id, user_id=user_id)
            if member.status in [ChatMemberStatus.LEFT, ChatMemberStatus.KICKED]: return False
        except TelegramBadRequest: return False
    return True

def get_sub_keyboard():
    builder = InlineKeyboardBuilder()
    builder.button(text="📢 Spooky Elite News", url="https://t.me/spookyelitenews")
    builder.button(text="📢 Spooky Mod Perexod", url="https://t.me/+GMHDq5Fij2M5MmFh")
    builder.button(text="📢 Spooky Scripts", url="https://t.me/spookyscripts")
    builder.button(text="✅ Проверить подписку", callback_data="check_sub")
    builder.adjust(1)
    return builder.as_markup()

def get_main_keyboard(user_id: int):
    builder = ReplyKeyboardBuilder()
    builder.row(KeyboardButton(text="🚀 Сгенерировать"), KeyboardButton(text="⚖️ Оценка"))
    builder.row(KeyboardButton(text="👤 Профиль"), KeyboardButton(text="🎁 Бонусы"))
    if is_admin_mode(user_id):
        builder.row(KeyboardButton(text="🛠 Админ-панель"))
    elif is_premium(user_id):
        builder.row(KeyboardButton(text="💎 Premium активен"))
    else:
        builder.row(KeyboardButton(text="💎 Купить Premium"))
    return builder.as_markup(resize_keyboard=True)

def get_generate_keyboard():
    builder = InlineKeyboardBuilder()
    builder.button(text="5 букв 🔒", callback_data="len_5")
    builder.button(text="6-7 букв 🆓", callback_data="len_6_7")
    builder.button(text="9-12 букв 💎", callback_data="len_9_12")
    builder.button(text="⚙️ Настройки (цифры)", callback_data="gen_settings")
    builder.adjust(1)
    return builder.as_markup()

# ---------- Генерация "плохих" ников (для экономии запросов) ----------
def generate_bad_username(target_length: int, with_digits: bool = False) -> str:
    """Генерирует ник, который с большой вероятностью будет свободен (плохое звучание, мало гласных)."""
    vowels = "aeiouy"
    consonants = "bcdfghjklmnpqrstvwxz"
    chars = vowels + consonants
    if with_digits: chars += "0123456789"
    
    for _ in range(100):
        # Пытаемся сделать так, чтобы было мало гласных (1 или 2)
        name = "".join(random.choices(chars, k=target_length))
        if not name[0].isalpha(): continue
        
        v_count = sum(1 for c in name if c in vowels)
        if v_count > 2: continue # Слишком читаемое
        
        if re.search(r'[bcdfghjklmnpqrstvwxz]{5,}', name): continue # Слишком много согласных подряд
        
        return name
    return "".join(random.choices(chars, k=target_length))

def generate_nick_batch(count: int, length_mode: str, with_digits: bool) -> list[str]:
    if length_mode == "len_5": lengths = [5]
    elif length_mode == "len_6_7": lengths = [6, 7]
    else: lengths = list(range(9, 13))
    
    result, seen, attempts = [], set(), 0
    while len(result) < count and attempts < count * 50:
        attempts += 1
        L = random.choice(lengths)
        # Для юзеров генерим "плохие" ники, для админов - красивые (старая логика)
        if True: # Мы юзаем новую функцию для всех
            nick = generate_bad_username(L, with_digits)
        if nick not in seen:
            seen.add(nick)
            result.append(nick)
    return result

# ---------- Оценка (Scoring) ----------
async def evaluate_username(username: str) -> tuple[int, str]:
    """Оценивает ник от 0 до 10."""
    username = username.lower().replace("@", "")
    length = len(username)
    vowels = sum(1 for c in username if c in "aeiouy")
    digits = sum(1 for c in username if c.isdigit())
    score = 10
    reasons = []

    # Штрафы
    if length == 5: score += 2
    elif length in (6, 7): score += 1
    elif length > 10: score -= 2
    
    if vowels == 0:
        score -= 5
        reasons.append("❌ Нет гласных (невозможно прочитать)")
    elif vowels == 1:
        score -= 2
        reasons.append("⚠️ Только 1 гласная")
    elif vowels >= 4:
        score += 1
        reasons.append("✅ Хорошая гласность")

    if digits > 0:
        score -= 2
        reasons.append("⚠️ Содержит цифры")
    if re.search(r'(.)\1{2,}', username):
        score -= 2
        reasons.append("⚠️ Повторяющиеся символы")
    if re.search(r'[bcdfghjklmnpqrstvwxz]{4,}', username):
        score -= 2
        reasons.append("⚠️ Сложночитаемые скопления согласных")
    
    # Бонусы
    if username.isalpha():
        score += 1
        reasons.append("✅ Только буквы")
    if re.search(r'(brand|store|shop|market|tech|soft|dev)', username):
        score += 1
        reasons.append("✅ Похоже на бренд")
    
    score = max(0, min(10, score))
    
    # Ссылка на фрагмент для визуальной проверки
    fragment_link = f"https://fragment.com/username/{username}"
    reasons.append(f"\n🔗 [Проверить на Fragment]({fragment_link})")
    
    return score, "\n".join(reasons)

# ---------- Остальные функции (Telethon, оплата и тд) ----------
async def get_client(client_name: str, message: types.Message = None) -> TelegramClient:
    global clients
    if client_name in clients: return clients[client_name]
    if client_name not in all_accounts_data: return None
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
            async with aiohttp.ClientSession() as session:
                async with session.get(f"https://api.qrserver.com/v1/create-qr-code/?size=300x300&data={qr_login.url}") as resp:
                    if resp.status == 200:
                        photo = types.BufferedInputFile(await resp.read(), filename="qr.png")
                        await message.answer_photo(photo, caption=f"📱 Вход в {display_name}.")
            try:
                await asyncio.wait_for(qr_login.wait(), timeout=60)
                clients[client_name] = client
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
    if account_checks.get(client_name, 0) >= MAX_CHECKS_PER_ACC: return False, f"🚨 Лимит проверок исчерпан."
    tg_client = clients.get(client_name)
    if not tg_client: return False, f"🚨 Клиент не подключен."
    if username.endswith('_bot'): return False, f"❌ @{username} — занят (бот)"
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
        return False, f"⚠️ @{username} — невалидный"
    except FloodWaitError as e: return False, f"🚨 FloodWait! {e.seconds} сек."
    except Exception as e: return False, f"🚨 Ошибка ({type(e).__name__})"

async def run_generation_for_user(message: types.Message, count_to_request: int, length_mode: str, with_digits: bool):
    user_id = message.from_user.id
    client_name = user_selected_app.get(user_id, "main")
    if account_checks.get(client_name, 0) >= MAX_CHECKS_PER_ACC:
        await message.answer("⛔️ Лимит проверок для этого аккаунта исчерпан.")
        return
    if not await get_client(client_name, message): return
    
    names = generate_nick_batch(count_to_request, length_mode, with_digits)
    status_msg = await message.answer(f"🔍 Проверяю {len(names)} ников...")
    
    free_results, all_results = [], []
    for i, name in enumerate(names):
        is_free, res_text = await check_username_via_tg(name, client_name)
        if "FloodWait" in res_text:
            await message.answer(f"⛔️ {res_text}")
            break
        all_results.append(res_text)
        if is_free: free_results.append(res_text)
        await status_msg.edit_text(f"🔍 Проверяю {i+1}/{len(names)}: @{name}\n✅ Свободных: {len(free_results)}")
        await asyncio.sleep(1.2)
    
    # Вывод с оценкой
    final_msg = f"📊 <b>Найдено {len(free_results)} свободных:</b>\n\n"
    for res in free_results:
        nick = res.split("@")[1].split(" ")[0]
        score, details = await evaluate_username(nick)
        final_msg += f"⭐ <b>@{nick}</b> — Оценка: {score}/10\n<i>{details}</i>\n\n"
    
    final_msg += f"\n📋 <b>Лог:</b>\n" + "\n".join(all_results)
    for j in range(0, len(final_msg), 4000):
        await message.answer(final_msg[j:j+4000], parse_mode=ParseMode.Markdown)

# ---------- СТАРТ ----------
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
            try: await bot.send_message(ref_id, "🎉 По твоей ссылке зашёл новый пользователь!")
            except: pass

    if not await check_subscriptions(user_id):
        await m.answer("👋 <b>Добро пожаловать в Spookyelite!</b>\n\nПодпишись на каналы:", reply_markup=get_sub_keyboard(), parse_mode=ParseMode.HTML)
        return

    await m.answer(f"👋 <b>Привет, {m.from_user.first_name}!</b>\n\nТы в лучшем боте для генерации юзернеймов <b>Spookyelite</b>.", reply_markup=get_main_keyboard(user_id), parse_mode=ParseMode.HTML)

@dp.callback_query(F.data == "check_sub")
async def check_sub_callback(callback: types.CallbackQuery):
    if not await check_subscriptions(callback.from_user.id):
        await callback.answer("❌ Ты подписался не на все каналы!", show_alert=True)
        return
    await callback.message.delete()
    await callback.message.answer("✅ <b>Подписка подтверждена!</b>", reply_markup=get_main_keyboard(callback.from_user.id), parse_mode=ParseMode.HTML)
    await callback.answer()

# ---------- ГЕНЕРАЦИЯ (МЕНЮ) ----------
@dp.message(F.text == "🚀 Сгенерировать")
async def generate_menu(m: types.Message):
    await m.answer("Выбери длину ников для генерации:", reply_markup=get_generate_keyboard())

@dp.callback_query(F.data.startswith("len_"))
async def set_length_callback(callback: types.CallbackQuery, state: FSMContext):
    length_mode = callback.data
    user_id = callback.from_user.id
    if length_mode == "len_5" and not is_premium(user_id):
        await callback.answer("🔒 Нужен Premium (30⭐) для 5 букв!", show_alert=True)
        return
    if length_mode == "len_9_12" and not is_admin(user_id):
        await callback.answer("💎 Доступно только админам.", show_alert=True)
        return
    
    user_length_mode[user_id] = length_mode
    left = get_requests_left(user_id)
    
    await callback.message.answer(f"📏 Выбрана длина: <b>{length_mode.replace('len_', '').replace('_', '-')} букв</b>\n"
                                  f"📊 Осталось запросов: {left}\n\n"
                                  f"✏️ Напиши, <b>сколько</b> ников сгенерировать:", 
                                  reply_markup=types.ReplyKeyboardRemove(), parse_mode=ParseMode.HTML)
    await state.set_state(CountState.waiting_for_count)
    await callback.answer()

@dp.callback_query(F.data == "gen_settings")
async def gen_settings(callback: types.CallbackQuery):
    user_id = callback.from_user.id
    wd = user_with_digits.get(user_id, False)
    status = "Вкл ✅" if wd else "Выкл ❌"
    builder = InlineKeyboardBuilder()
    builder.button(text=f"Использовать цифры (0-o, 1-i): {status}", callback_data="toggle_digits")
    await callback.message.answer("⚙️ <b>Настройки генерации:</b>", reply_markup=builder.as_markup(), parse_mode=ParseMode.HTML)
    await callback.answer()

@dp.callback_query(F.data == "toggle_digits")
async def toggle_digits(callback: types.CallbackQuery):
    user_id = callback.from_user.id
    user_with_digits[user_id] = not user_with_digits.get(user_id, False)
    await gen_settings(callback)
    await callback.answer("Обновлено!")

@dp.message(CountState.waiting_for_count)
async def handle_count_input(m: types.Message, state: FSMContext):
    user_id = m.from_user.id
    if not m.text.isdigit(): return await m.answer("⚠️ Напиши число.")
    req = int(m.text)
    left = get_requests_left(user_id)
    if req > left:
        await m.answer(f"⛔️ Недостаточно запросов (нужно {req}, есть {left}).")
        await state.clear()
        return
    
    length_mode = user_length_mode.get(user_id, "len_6_7")
    wd = user_with_digits.get(user_id, False)
    await state.clear()
    consume_requests(user_id, req)
    await m.answer(f"✅ Запускаю генерацию {req} ников...", reply_markup=get_main_keyboard(user_id))
    await run_generation_for_user(m, req, length_mode, wd)

# ---------- ОЦЕНКА ----------
@dp.message(F.text == "⚖️ Оценка")
async def eval_menu(m: types.Message, state: FSMContext):
    await m.answer("Отправь мне юзернейм (например, <code>@hollian</code>), и я оценю его от 0 до 10 на основе звучания и похожести на бренд.", parse_mode=ParseMode.HTML)
    await state.set_state(EvalState.waiting_for_username)

@dp.message(EvalState.waiting_for_username)
async def eval_input(m: types.Message, state: FSMContext):
    username = m.text.strip().replace("@", "")
    if not username.isalpha() and not username.isalnum():
        await m.answer("⚠️ Юзернейм должен содержать только буквы и цифры.")
        return
    
    await state.clear()
    score, details = await evaluate_username(username)
    # Проверяем занятость через ТГ
    is_free, status_text = await check_username_via_tg(username, user_selected_app.get(m.from_user.id, "main"))
    
    text = (
        f"⚖️ <b>Оценка юзернейма @{username}</b>\n\n"
        f"⭐ <b>Балл:</b> {score}/10\n"
        f"🔎 <b>Статус в TG:</b> {status_text}\n\n"
        f"📝 <b>Анализ:</b>\n{details}"
    )
    await m.answer(text, parse_mode=ParseMode.Markdown, reply_markup=get_main_keyboard(m.from_user.id))

# ---------- ПРОФИЛЬ, БОНУСЫ, ПОДДЕРЖКА (СТАРОЕ) ----------
@dp.message(F.text == "👤 Профиль")
async def profile_menu(m: types.Message):
    left = get_requests_left(m.from_user.id)
    prem = "✅ Активен" if is_premium(m.from_user.id) else "❌ Нет"
    refs = user_referrals.get(m.from_user.id, 0)
    await m.answer(f"👤 <b>Твой профиль:</b>\n\n🆔 ID: <code>{m.from_user.id}</code>\n📊 Запросов: <b>{left}</b>\n💎 Premium: <b>{prem}</b>\n🎁 Друзей: <b>{refs}</b>", parse_mode=ParseMode.HTML, reply_markup=get_main_keyboard(m.from_user.id))

@dp.message(F.text == "🎁 Бонусы")
async def bonuses_menu(m: types.Message):
    user_id = m.from_user.id
    bot_info = await bot.get_me()
    ref_link = f"https://t.me/{bot_info.username}?start=ref_{user_id}"
    text = f"🎁 <b>Бонусы</b>\n\n1️⃣ <b>Рефералы:</b> 1 друг = +2 запроса.\n<code>{ref_link}</code>\n\n2️⃣ <b>Задания (TikTok):</b> +5 запросов за скрин."
    builder = InlineKeyboardBuilder()
    builder.button(text="📸 Отправить скрин из TikTok", callback_data="send_task_screenshot")
    builder.adjust(1)
    await m.answer(text, parse_mode=ParseMode.HTML, reply_markup=builder.as_markup())

@dp.callback_query(F.data == "send_task_screenshot")
async def ask_for_screenshot(callback: types.CallbackQuery, state: FSMContext):
    await callback.message.answer("📸 Отправь скриншот твоего комментария в TikTok.", reply_markup=types.ReplyKeyboardRemove())
    await state.set_state(ScreenshotState.waiting_for_screenshot)
    await callback.answer()

@dp.message(ScreenshotState.waiting_for_screenshot, F.photo | F.document)
async def handle_screenshot(m: types.Message, state: FSMContext):
    await m.copy_to(SCREENSHOT_RECEIVER_ID)
    await bot.send_message(SCREENSHOT_RECEIVER_ID, f"📥 Скрин от @{m.from_user.username} (ID: <code>{m.from_user.id}</code>)\nЧтобы начислить: <code>/add_bonus {m.from_user.id} 5</code>", parse_mode=ParseMode.HTML)
    await state.clear()
    await m.answer("✅ Скриншот отправлен на проверку модератору!", reply_markup=get_main_keyboard(m.from_user.id))

# ---------- ПРОЧИЕ ОБРАБОТЧИКИ (АДМИНКА, ОПЛАТА) ----------
@dp.message(F.text == "💎 Купить Premium")
async def buy_premium_msg(m: types.Message):
    builder = InlineKeyboardBuilder()
    builder.button(text=f"💎 Купить Premium — {PREMIUM_PRICE_STARS} ⭐", callback_data="buy_premium")
    if is_admin_mode(m.from_user.id): builder.button(text=f"🧪 Тест Premium — 1 ⭐", callback_data="buy_test_premium")
    builder.adjust(1)
    await m.answer("🔒 <b>Длина 5 букв доступна с Premium.</b>", reply_markup=builder.as_markup(), parse_mode=ParseMode.HTML)

async def send_premium_invoice(chat_id: int, user_id: int, is_test: bool = False):
    if user_id in admin_test_mode:
        await process_successful_payment_fake(chat_id, user_id, "premium_purchase", PREMIUM_PRICE_STARS)
        return
    price = TEST_PREMIUM_PRICE_STARS if is_test else PREMIUM_PRICE_STARS
    await bot.send_invoice(chat_id=chat_id, title="💎 Spookyelite Premium", description="Доступ к 5-буквенным никам.", payload="test_premium_purchase" if is_test else "premium_purchase", provider_token="", currency="XTR", prices=[LabeledPrice(label="Premium", amount=price)], start_parameter="premium")

@dp.callback_query(F.data == "buy_premium")
async def buy_premium(callback: types.CallbackQuery):
    await send_premium_invoice(callback.message.chat.id, callback.from_user.id, is_test=False)
    await callback.answer()

@dp.callback_query(F.data == "buy_test_premium")
async def buy_test_premium(callback: types.CallbackQuery):
    await send_premium_invoice(callback.message.chat.id, callback.from_user.id, is_test=True)
    await callback.answer()

async def process_successful_payment_fake(chat_id: int, user_id: int, payload: str, total: int):
    if "premium" in payload:
        user_premium.add(user_id)
        save_state()
        await bot.send_message(chat_id, f"💎 <b>Premium активирован! (ТЕСТ)</b>", reply_markup=get_main_keyboard(user_id), parse_mode=ParseMode.HTML)

@dp.pre_checkout_query()
async def process_pre_checkout(pre_checkout_q: types.PreCheckoutQuery):
    await pre_checkout_q.answer(ok=True)

@dp.message(F.successful_payment)
async def process_successful_payment(message: types.Message):
    if "premium" in message.successful_payment.invoice_payload:
        user_premium.add(message.from_user.id)
        save_state()
        await message.answer("💎 <b>Premium активирован!</b>", reply_markup=get_main_keyboard(message.from_user.id), parse_mode=ParseMode.HTML)

# ---------- АДМИН-ПАНЕЛЬ ----------
@dp.message(F.text == "🛠 Админ-панель")
async def show_admin_panel(m: types.Message):
    builder = InlineKeyboardBuilder()
    builder.button(text="⚙️ Приложение (аккаунты)", callback_data="adm_app")
    builder.button(text="📢 Рассылка", callback_data="adm_broadcast")
    builder.button(text="👤 Режим пользователя", callback_data="adm_user_mode")
    builder.button(text=f"🔮 Фейк-звёзды: {'Вкл' if m.from_user.id in admin_test_mode else 'Выкл'}", callback_data="adm_toggle_fake")
    builder.adjust(1)
    await m.answer("🛠 <b>Админ-панель</b>", reply_markup=builder.as_markup(), parse_mode=ParseMode.HTML)

@dp.callback_query(F.data == "adm_broadcast")
async def adm_broadcast_start(callback: types.CallbackQuery, state: FSMContext):
    await callback.message.answer("📢 Отправь текст для рассылки:")
    await state.set_state(BroadcastState.waiting_for_message)
    await callback.answer()

@dp.message(BroadcastState.waiting_for_message)
async def adm_broadcast_send(m: types.Message, state: FSMContext):
    await state.clear()
    status = await m.answer("⏳ Рассылка...")
    s, f = 0, 0
    for uid in all_users:
        try:
            await m.copy_to(uid)
            s += 1
            await asyncio.sleep(0.05)
        except: f += 1
    await status.edit_text(f"✅ Рассылка завершена. Успешно: {s}, Ошибок: {f}")

@dp.callback_query(F.data == "adm_toggle_fake")
async def adm_toggle_fake(callback: types.CallbackQuery):
    if callback.from_user.id in admin_test_mode: admin_test_mode.remove(callback.from_user.id)
    else: admin_test_mode.add(callback.from_user.id)
    await show_admin_panel(callback.message)
    await callback.answer("Обновлено")

@dp.callback_query(F.data == "adm_user_mode")
async def adm_user_mode(callback: types.CallbackQuery):
    admin_user_mode.add(callback.from_user.id)
    await callback.message.answer("👤 Режим пользователя включен. /offadv для выключения.", reply_markup=get_main_keyboard(callback.from_user.id))

@dp.message(Command("offadv"))
async def offadv_command(message: types.Message):
    if is_admin(message.from_user.id):
        admin_user_mode.discard(message.from_user.id)
        await message.answer("🛠 Режим пользователя выключен.", reply_markup=get_main_keyboard(message.from_user.id))

@dp.callback_query(F.data == "adm_app")
async def adm_app(callback: types.CallbackQuery):
    builder = InlineKeyboardBuilder()
    for name, data in all_accounts_data.items():
        builder.button(text=f"{name} ({MAX_CHECKS_PER_ACC - account_checks.get(name, 0)})", callback_data=f"set_app_{name}")
    builder.adjust(1)
    await callback.message.answer("Выбери аккаунт:", reply_markup=builder.as_markup())

@dp.callback_query(F.data.startswith("set_app_"))
async def set_app_callback(callback: types.CallbackQuery):
    app_name = callback.data.replace("set_app_", "")
    user_selected_app[callback.from_user.id] = app_name
    await callback.message.edit_text(f"✅ Выбран {app_name}")

# ---------- ЗАПУСК ----------
async def main():
    print("Запуск Spookyelite...")
    load_state()
    dp.message.register(start, Command("start"))
    dp.message.register(offadv_command, Command("offadv"))
    print("Бот запущен!")
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
