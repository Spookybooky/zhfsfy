import asyncio
import re
import random
import sys
import os
import math
import json
import base64
import cipheron
import aiohttp
import llmf
from datetime import datetime, date, timedelta
from urllib.parse import quote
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
user_with_digits = {} 
admin_reply_state = {} 
pending_referrals = {}
TEMP_DIGITS_CHOICE = {} # Временное хранение выбора длины

# --- Админы и их режимы ---
ADMIN_IDS = {6621617827, 8634623610, 7326365411, 7795851233}
admin_test_mode = set()
admin_user_mode = set()

# --- Чёрный список (теперь сохраняется в JSON) ---
BANNED_USERS = {8649758177, 6621617827}

# --- Каналы и Логи ---
LOG_CHANNEL_ID = -1005650521549
REQUIRED_CHANNELS = [-1003788328996, -1003790642266, -1006066788883]

# --- Лимиты ---
DAILY_LIMIT = 10
PREMIUM_DAILY_LIMIT = 15
VIP_DAILY_LIMIT = 20
LIMIT_RESET_HOURS = 20

user_daily_usage = {}
user_extra_requests = {}
user_premium = set()
user_vip = set()
user_referrals = {}
referred_by = {}
all_users = set()

# --- Статистика ---
stats = {
    "total_tiktok_requests": 0,
    "total_requests_issued": 0,
    "total_premiums_bought": 0,
    "total_vips_bought": 0
}

# --- Цены ---
PREMIUM_PRICE_STARS = 30
VIP_PRICE_STARS = 50
MIN_STARS_PER_REQUEST = 0.85

# --- Лимиты аккаунтов ---
MAX_CHECKS_PER_ACC = 200
SAFE_LIMIT = MAX_CHECKS_PER_ACC - 1 

account_checks = {name: 0 for name in ["main", "acc_1", "acc_2", "acc_3", "acc_4", "acc_5"]}

all_accounts_data = {
    "main": {"API_ID": API_ID, "API_HASH": API_HASH, "PHONE": PHONE, "NAME": "Scrtyb"},
    "acc_1": {"API_ID": ACCOUNTS["acc_1"]["API_ID"], "API_HASH": ACCOUNTS["acc_1"]["API_HASH"], "PHONE": ACCOUNTS["acc_1"]["PHONE"], "NAME": "Acc_1"},
    "acc_2": {"API_ID": ACCOUNTS["acc_2"]["API_ID"], "API_HASH": ACCOUNTS["acc_2"]["API_HASH"], "PHONE": ACCOUNTS["acc_2"]["PHONE"], "NAME": "Acc_2"},
    "acc_3": {"API_ID": ACCOUNTS["acc_3"]["API_ID"], "API_HASH": ACCOUNTS["acc_3"]["API_HASH"], "PHONE": ACCOUNTS["acc_3"]["PHONE"], "NAME": "Rluon"},
    "acc_4": {"API_ID": ACCOUNTS["acc_4"]["API_ID"], "API_HASH": ACCOUNTS["acc_4"]["API_HASH"], "PHONE": ACCOUNTS["acc_4"]["PHONE"], "NAME": "Ванек"},
}

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_FILE = "/data/limits.json"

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
class ReplyUserState(StatesGroup):
    waiting_for_reply_text = State()
class BanState(StatesGroup):
    waiting_for_ban_id = State()
class UnbanState(StatesGroup):
    waiting_for_unban_id = State()
# ==========================================

# ---------- Утилиты (JSON и Base64) ----------
def _apply_state(data):
    global user_premium, user_vip, user_extra_requests, user_daily_usage, user_prompts, user_settings, user_referrals, referred_by, all_users, stats, account_checks, pending_referrals, BANNED_USERS
    user_premium = set(data.get("premium", []))
    user_vip = set(data.get("vip", []))
    user_extra_requests = {int(k): v for k, v in data.get("extra", {}).items()}
    
    raw_daily = data.get("daily", {})
    user_daily_usage = {}
    for k, v in raw_daily.items():
        if "reset_time" in v:
            user_daily_usage[int(k)] = v
        elif "date" in v:
            dt = datetime.fromisoformat(v["date"] + "T00:00:00")
            user_daily_usage[int(k)] = {"reset_time": dt.isoformat(), "used": v["used"]}

    user_prompts = {int(k): v for k, v in data.get("prompts", {}).items()}
    user_settings = {int(k): v for k, v in data.get("settings", {}).items()}
    user_referrals = {int(k): v for k, v in data.get("referrals", {}).items()}
    referred_by = {int(k): v for k, v in data.get("referred_by", {}).items()}
    pending_referrals = {int(k): v for k, v in data.get("pending_referrals", {}).items()}
    all_users = set(data.get("all_users", []))
    stats.update(data.get("stats", {}))
    if "checks" in data:
        account_checks.update(data["checks"])
    if "banned" in data:
        BANNED_USERS.update(data["banned"])

def load_state():
    os.makedirs(os.path.dirname(DATA_FILE), exist_ok=True)
    if os.path.exists(DATA_FILE):
        try:
            with open(DATA_FILE, "r", encoding="utf-8") as f:
                _apply_state(json.load(f))
        except Exception as e: print(f"[!] Ошибка загрузки из файла: {e}")
        
    b64_data = os.getenv("BOT_STATE_B64")
    if b64_data:
        try:
            json_str = base64.b64decode(b64_data.encode('utf-8')).decode('utf-8')
            _apply_state(json.loads(json_str))
            print("[+] Данные успешно загружены из Base64!")
        except Exception as e: 
            print(f"[!] Ошибка загрузки из Base64: {e}")

def save_state():
    try:
        data = {
            "premium": list(user_premium),
            "vip": list(user_vip),
            "extra": {str(k): v for k, v in user_extra_requests.items()},
            "daily": {str(k): v for k, v in user_daily_usage.items()},
            "prompts": {str(k): v for k, v in user_prompts.items()},
            "settings": {str(k): v for k, v in user_settings.items()},
            "referrals": {str(k): v for k, v in user_referrals.items()},
            "referred_by": {str(k): v for k, v in referred_by.items()},
            "pending_referrals": {str(k): v for k, v in pending_referrals.items()},
            "all_users": list(all_users),
            "stats": stats,
            "checks": account_checks,
            "banned": list(BANNED_USERS) # СОХРАНЯЕМ БАНЫ
        }
        with open(DATA_FILE, "w", encoding="utf-8") as f: json.dump(data, f, ensure_ascii=False, indent=2)
    except Exception as e: print(f"[!] Ошибка сохранения в файл: {e}")

def calc_stars_for_requests(requests: int) -> int:
    if requests <= 0: return 0
    if requests <= 10: return requests
    raw = requests * MIN_STARS_PER_REQUEST
    return min(max(math.ceil(raw), 1), requests)

def is_admin(user_id: int) -> bool: return user_id in ADMIN_IDS
def is_admin_mode(user_id: int) -> bool: return is_admin(user_id) and user_id not in admin_user_mode
def is_premium(user_id: int) -> bool: return user_id in user_premium or user_id in user_vip or is_admin_mode(user_id)
def is_vip(user_id: int) -> bool: return user_id in user_vip or is_admin_mode(user_id)
def is_banned(user_id: int) -> bool: return user_id in BANNED_USERS

def get_daily_limit(user_id: int) -> int:
    if is_vip(user_id): return VIP_DAILY_LIMIT
    return PREMIUM_DAILY_LIMIT if is_premium(user_id) else DAILY_LIMIT

def get_daily_usage(user_id: int) -> int:
    now = datetime.now()
    data = user_daily_usage.get(user_id)
    if not data or (now - datetime.fromisoformat(data["reset_time"])).total_seconds() > LIMIT_RESET_HOURS * 3600:
        user_daily_usage[user_id] = {"reset_time": now.isoformat(), "used": 0}
        save_state()
        return 0
    return data["used"]

def get_requests_left(user_id: int) -> int:
    if is_admin_mode(user_id): return -1 
    limit = get_daily_limit(user_id)
    used = get_daily_usage(user_id)
    daily_left = max(0, limit - used)
    return daily_left + user_extra_requests.get(user_id, 0)

def consume_requests(user_id: int, amount: int):
    if is_admin_mode(user_id): return
    now = datetime.now()
    data = user_daily_usage.get(user_id)
    if not data or (now - datetime.fromisoformat(data["reset_time"])).total_seconds() > LIMIT_RESET_HOURS * 3600:
        user_daily_usage[user_id] = {"reset_time": now.isoformat(), "used": 0}
        data = user_daily_usage[user_id]
    limit = get_daily_limit(user_id)
    daily_left = max(0, limit - data["used"])
    from_daily = min(amount, daily_left)
    data["used"] += from_daily
    rem = amount - from_daily
    if rem > 0: 
        user_extra_requests[user_id] = max(0, user_extra_requests.get(user_id, 0) - rem)
    save_state()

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
    builder.row(KeyboardButton(text="👤 Профиль"), KeyboardButton(text="🎁 Рефералы"))
    builder.row(KeyboardButton(text="📸 TikTok Задания"), KeyboardButton(text="⚡ Купить запросы"))
    builder.row(KeyboardButton(text="💎 Донат"))
    if is_admin_mode(user_id):
        builder.row(KeyboardButton(text="🛠 Админ-панель"))
    return builder.as_markup(resize_keyboard=True)

def get_generate_keyboard(user_id: int):
    builder = InlineKeyboardBuilder()
    len5_text = "5 букв ✅" if is_premium(user_id) else "5 букв 🔒"
    builder.button(text=len5_text, callback_data="len_5")
    builder.button(text="6-7 букв 🆓", callback_data="len_6_7")
    builder.button(text="9-12 букв 💎", callback_data="len_9_12")
    builder.adjust(1)
    return builder.as_markup()

def get_digits_keyboard():
    builder = InlineKeyboardBuilder()
    builder.button(text="🔢 С цифрами", callback_data="choose_digits_yes")
    builder.button(text="🔤 Без цифр", callback_data="choose_digits_no")
    builder.adjust(2)
    return builder.as_markup()

def get_count_inline_keyboard():
    builder = InlineKeyboardBuilder()
    builder.button(text="10", callback_data="set_count_10")
    builder.button(text="30", callback_data="set_count_30")
    builder.button(text="50", callback_data="set_count_50")
    builder.button(text="100", callback_data="set_count_100")
    builder.button(text="✏️ Своё количество", callback_data="set_count_custom")
    builder.adjust(4, 1)
    return builder.as_markup()

def get_topup_keyboard():
    builder = InlineKeyboardBuilder()
    for req in (10, 20, 50):
        stars = calc_stars_for_requests(req)
        builder.button(text=f"{req} запросов — {stars} ⭐", callback_data=f"topup_buy_{req}")
    builder.button(text="✏️ Своё количество", callback_data="topup_custom")
    builder.adjust(1)
    return builder.as_markup()

# ---------- Генерация ----------
def generate_username_by_luck(target_length: int, vip_bonus: bool, with_digits: bool = False) -> str:
    vowels = "aeiouy"
    consonants = "bcdfghjklmnpqrstvwxz"
    
    readable_chance = 0.35 if vip_bonus else 0.05
    
    if random.random() < readable_chance:
        chars = vowels * 2 + consonants
        name = "".join(random.choices(chars, k=target_length))
        if with_digits and random.random() < 0.3: 
            name = name[:-1] + str(random.randint(0,9))
        return name
    else:
        chars = vowels + consonants * 4
        if with_digits: chars += "0123456789"
        return "".join(random.choices(chars, k=target_length))

def generate_nick_batch(count: int, length_mode: str, with_digits: bool, is_admin_user: bool, is_vip_user: bool) -> list[str]:
    if length_mode == "len_5": lengths = [5]
    elif length_mode == "len_6_7": lengths = [6, 7]
    else: lengths = list(range(9, 13))
    
    result, seen, attempts = [], set(), 0
    while len(result) < count and attempts < count * 50:
        attempts += 1
        L = random.choice(lengths)
        if is_admin_user:
            chars = "aeiouy" + "bcdfghjklmnpqrstvwxz"
            nick = "".join(random.choices(chars, k=L))
        else:
            nick = generate_username_by_luck(L, is_vip_user, with_digits)
        if nick not in seen:
            seen.add(nick)
            result.append(nick)
    return result

async def evaluate_username(username: str) -> tuple[int, str]:
    username = username.lower().replace("@", "")
    length = len(username)
    vowels = sum(1 for c in username if c in "aeiouy")
    digits = sum(1 for c in username if c.isdigit())
    score = 5
    reasons = []

    if length == 5: score += 3; reasons.append("✅ Идеальная длина")
    elif length in (6, 7): score += 2; reasons.append("✅ Хорошая длина")
    elif length <= 9: score += 1
    else: score -= 2; reasons.append("⚠️ Слишком длинный")

    if vowels == 0: score -= 4; reasons.append("❌ Нет гласных")
    elif vowels == 1: score -= 2; reasons.append("⚠️ 1 гласная")
    elif vowels >= 3: score += 1; reasons.append("✅ Читаемость")

    if digits > 0: score -= 3; reasons.append("❌ Есть цифры")
    if re.search(r'(.)\1{2,}', username): score -= 2; reasons.append("⚠️ Повторы")
    if re.search(r'[bcdfghjklmnpqrstvwxz]{4,}', username): score -= 3; reasons.append("❌ Скопление согласных")

    if username.isalpha(): score += 1
    if re.search(r'(brand|store|shop|market|tech|soft|dev|tg|bot|user|nick)', username): score += 2; reasons.append("✅ Тематика")

    score = max(0, min(10, score))
    return score, "\n".join(reasons)

# ---------- Telethon ----------
async def get_client(client_name: str, message: types.Message = None) -> TelegramClient:
    global clients
    if client_name in clients: return clients[client_name]
    if client_name not in all_accounts_data: return None
    data = all_accounts_data[client_name]
    session_path = os.path.join("/data", "main_belarus_1_session" if client_name == "main" else f"session_{client_name}")
    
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
    if account_checks.get(client_name, 0) >= SAFE_LIMIT: 
        return False, f"🚨 Лимит безопасности аккаунта {client_name} исчерпан."
        
    tg_client = clients.get(client_name)
    if not tg_client: return False, f"🚨 Ошибка: аккаунт не подключен."
    if username.endswith('_bot'): return False, f"❌ @{username} — занят (бот)"
    
    try:
        await tg_client(functions.contacts.ResolveUsernameRequest(username=username))
        account_checks[client_name] += 1
        save_state()
        return False, f"❌ @{username} — занят"
    except UsernameNotOccupiedError:
        account_checks[client_name] += 1
        save_state()
        return True, f"✅ @{username} — СВОБОДЕН"
    except UsernamePurchaseAvailableError:
        account_checks[client_name] += 1
        save_state()
        return False, f"💎 @{username} — Fragment"
    except UsernameInvalidError:
        account_checks[client_name] += 1
        save_state()
        return False, f"❌ @{username} — занят"
    except FloodWaitError as e: return False, f"🚨 FloodWait! {e.seconds} сек."
    except Exception as e: return False, f"🚨 Ошибка ({type(e).__name__})"

async def run_generation_for_user(message: types.Message, count_to_request: int, length_mode: str, with_digits: bool):
    user_id = message.from_user.id
    available_accounts = [name for name in all_accounts_data.keys() if account_checks.get(name, 0) < SAFE_LIMIT]
    
    if not available_accounts:
        await message.answer("⛔️ Все аккаунты исчерпали безопасный лимит проверок.")
        return

    client_name = user_selected_app.get(user_id)
    if not client_name or account_checks.get(client_name, 0) >= SAFE_LIMIT:
        client_name = available_accounts[0]
        user_selected_app[user_id] = client_name

    if not await get_client(client_name, message): return
    
    names = generate_nick_batch(count_to_request, length_mode, with_digits, is_admin_mode(user_id), is_vip(user_id))
    status_msg = await message.answer(f"🔍 Проверяю {len(names)} ников...")
    
    free_results, all_results = [], []
    
    for i, name in enumerate(names):
        if account_checks.get(client_name, 0) >= SAFE_LIMIT:
            next_acc = next((acc for acc in available_accounts if account_checks.get(acc, 0) < SAFE_LIMIT), None)
            if next_acc:
                client_name = next_acc
                user_selected_app[user_id] = client_name
                await get_client(client_name, message)
            else: break

        is_free, res_text = await check_username_via_tg(name, client_name)
        if "FloodWait" in res_text: break
            
        all_results.append(res_text)
        if is_free: free_results.append(res_text)
        
        try:
            await status_msg.edit_text(f"🔍 Проверяю {i+1}/{len(names)}: @{name}\n✅ Свободных: {len(free_results)}")
        except Exception: pass
            
        await asyncio.sleep(1.2)
    
    if is_admin_mode(user_id):
        final_msg = f"📊 <b>Найдено {len(free_results)} свободных:</b>\n\n"
        if not free_results: final_msg += "Свободных ников не найдено.\n\n"
        else:
            for res in free_results:
                nick = res.split("@")[1].split(" ")[0]
                score, details = await evaluate_username(nick)
                final_msg += f"⭐ <b>@{nick}</b> — Оценка: {score}/10\n<i>{details}</i>\n\n"
        final_msg += f"\n📋 <b>Лог:</b>\n" + "\n".join(all_results)
        for j in range(0, len(final_msg), 4000):
            try: await message.answer(final_msg[j:j+4000], parse_mode=ParseMode.HTML)
            except: await message.answer(final_msg[j:j+4000])
    else:
        final_msg = "🎲 <b>Результаты генерации:</b>\n\n"
        if not free_results:
            final_msg += "К сожалению, свободных ников не найдено. Попробуй еще раз!"
        else:
            for res in free_results:
                nick = res.split("@")[1].split(" ")[0]
                score, _ = await evaluate_username(nick)
                final_msg += f"👤 <b>@{nick}</b>\n📈 Ценность: <b>{score}/10</b>\n\n"
        
        for j in range(0, len(final_msg), 4000):
            await message.answer(final_msg[j:j+4000], parse_mode=ParseMode.HTML)

@dp.message(Command("start"))
async def start(m: types.Message, state: FSMContext):
    if is_banned(m.from_user.id): return
    await state.clear()
    user_id = m.from_user.id
    is_new = user_id not in all_users
    if is_new:
        all_users.add(user_id)
        save_state()

    args = m.text.split()
    if len(args) > 1 and args[1].startswith("ref_") and user_id not in referred_by:
        ref_id = int(args[1].replace("ref_", ""))
        if ref_id != user_id and is_new:
            referred_by[user_id] = ref_id
            pending_referrals[user_id] = ref_id
            save_state()
            try: 
                await bot.send_message(ref_id, "🎉 Ваш друг перешёл по вашей реферальной ссылке!\n\nЗапросы засчитаются, когда реферал подпишется на каналы.")
            except: pass

    if not await check_subscriptions(user_id):
        await m.answer("👋 <b>Добро пожаловать в Spookyelite!</b>\n\nПодпишись на каналы:", reply_markup=get_sub_keyboard(), parse_mode=ParseMode.HTML)
        return

    await m.answer(f"👋 <b>Привет, {m.from_user.first_name}!</b>\n\nТы в лучшем боте для генерации юзернеймов <b>Spookyelite</b>.", reply_markup=get_main_keyboard(user_id), parse_mode=ParseMode.HTML)

@dp.callback_query(F.data == "check_sub")
async def check_sub_callback(callback: types.CallbackQuery):
    if is_banned(callback.from_user.id): return
    user_id = callback.from_user.id
    if not await check_subscriptions(user_id):
        await callback.answer("❌ Ты подписался не на все каналы!", show_alert=True)
        return
    
    if user_id in pending_referrals:
        ref_id = pending_referrals[user_id]
        user_extra_requests[ref_id] = user_extra_requests.get(ref_id, 0) + 2
        user_referrals[ref_id] = user_referrals.get(ref_id, 0) + 1
        save_state()
        try: 
            await bot.send_message(ref_id, "🎉 Твой друг подписался на каналы!\n\nТебе начислено +2 запроса.")
        except: pass
        del pending_referrals[user_id]
        save_state()

    await callback.message.delete()
    await callback.message.answer("✅ <b>Подписка подтверждена!</b>", reply_markup=get_main_keyboard(user_id), parse_mode=ParseMode.HTML)
    await callback.answer()

# ---------- ГЕНЕРАЦИЯ ----------
@dp.message(F.text == "🚀 Сгенерировать")
async def generate_menu(m: types.Message):
    if is_banned(m.from_user.id): return
    await m.answer("Выбери длину ников для генерации:", reply_markup=get_generate_keyboard(m.from_user.id))

@dp.callback_query(F.data.startswith("len_"))
async def set_length_callback(callback: types.CallbackQuery):
    if is_banned(callback.from_user.id): return
    length_mode = callback.data
    user_id = callback.from_user.id
    if length_mode == "len_5" and not is_premium(user_id):
        await callback.answer("🔒 Нужен Premium для 5 букв!", show_alert=True)
        return
    
    TEMP_DIGITS_CHOICE[user_id] = length_mode
    
    await callback.message.edit_text(
        f"📏 Выбрана длина: <b>{length_mode.replace('len_', '').replace('_', '-')} букв</b>\n\n"
        f"Генерировать с цифрами или без?", 
        reply_markup=get_digits_keyboard(), 
        parse_mode=ParseMode.HTML
    )
    await callback.answer()

@dp.callback_query(F.data.startswith("choose_digits_"))
async def choose_digits_callback(callback: types.CallbackQuery):
    if is_banned(callback.from_user.id): return
    user_id = callback.from_user.id
    choice = callback.data.replace("choose_digits_", "")
    with_digits = (choice == "yes")
    
    user_with_digits[user_id] = with_digits
    length_mode = TEMP_DIGITS_CHOICE.get(user_id, "len_6_7")
    user_length_mode[user_id] = length_mode
    
    left = get_requests_left(user_id)
    left_text = "∞" if left == -1 else left
    digits_text = "С цифрами" if with_digits else "Без цифр"
    
    await callback.message.edit_text(
        f"📏 Длина: <b>{length_mode.replace('len_', '').replace('_', '-')} букв</b>\n"
        f"🔢 Режим: <b>{digits_text}</b>\n"
        f"📊 Осталось запросов: {left_text}\n\n"
        f"Выбери количество ников (или напиши своё):", 
        reply_markup=get_count_inline_keyboard(), 
        parse_mode=ParseMode.HTML
    )
    await callback.answer()

@dp.callback_query(F.data.startswith("set_count_"))
async def set_count_callback(callback: types.CallbackQuery, state: FSMContext):
    if is_banned(callback.from_user.id): return
    user_id = callback.from_user.id
    val = callback.data.replace("set_count_", "")
    
    if val == "custom":
        await callback.message.answer("✏️ Напиши, сколько ников сгенерировать (число):", reply_markup=types.ReplyKeyboardRemove())
        await state.set_state(CountState.waiting_for_count)
        await callback.answer()
        return
    
    req = int(val)
    left = get_requests_left(user_id)
    if left != -1 and req > left:
        builder = InlineKeyboardBuilder()
        builder.button(text="⚡ Докупить запросы", callback_data="topup_menu")
        await callback.message.answer(
            f"⛔️ <b>Недостаточно запросов.</b>\n\nТы запросил <b>{req}</b>, а осталось <b>{left}</b>.",
            reply_markup=builder.as_markup(), parse_mode=ParseMode.HTML
        )
        await callback.answer()
        return
    
    length_mode = user_length_mode.get(user_id, "len_6_7")
    wd = user_with_digits.get(user_id, False)
    consume_requests(user_id, req)
    await callback.message.edit_text(f"✅ Запускаю генерацию {req} ников...")
    await run_generation_for_user(callback.message, req, length_mode, wd)
    await callback.answer()

@dp.message(CountState.waiting_for_count)
async def handle_count_input(m: types.Message, state: FSMContext):
    if is_banned(m.from_user.id): return
    user_id = m.from_user.id
    if not m.text.isdigit(): return await m.answer("⚠️ Напиши число.")
    req = int(m.text)
    left = get_requests_left(user_id)
    if left != -1 and req > left:
        await m.answer(f"⛔️ Недостаточно запросов.", reply_markup=get_main_keyboard(user_id))
        await state.clear()
        return
    
    length_mode = user_length_mode.get(user_id, "len_6_7")
    wd = user_with_digits.get(user_id, False)
    await state.clear()
    consume_requests(user_id, req)
    await m.answer(f"✅ Запускаю генерацию {req} ников...", reply_markup=get_main_keyboard(user_id))
    await run_generation_for_user(m, req, length_mode, wd)

# ---------- ОСТАЛЬНЫЕ ОБРАБОТЧИКИ ----------
@dp.message(F.text == "⚖️ Оценка")
async def eval_menu(m: types.Message, state: FSMContext):
    if is_banned(m.from_user.id): return
    await m.answer("⚖️ Функция оценки временно недоступна.", reply_markup=get_main_keyboard(m.from_user.id))

@dp.message(F.text == "👤 Профиль")
async def profile_menu(m: types.Message):
    if is_banned(m.from_user.id): return
    user_id = m.from_user.id
    
    left = get_requests_left(user_id)
    left_str = "∞ (Админ)" if left == -1 else left
    
    status = "👑 VIP" if is_vip(user_id) else ("✅ Premium" if user_id in user_premium else "❌ Нет")
    if is_admin_mode(user_id): status = "🛠 Админ"
    
    limit = get_daily_limit(user_id)
    
    friends_count = user_referrals.get(user_id, 0)
    guests_count = sum(1 for u_id, ref_id in pending_referrals.items() if ref_id == user_id)
    
    await m.answer(
        f"👤 <b>Твой профиль:</b>\n\n"
        f"🆔 ID: <code>{user_id}</code>\n"
        f"📊 Запросов: <b>{left_str}</b>\n"
        f"📈 Дневной лимит: <b>{limit}</b>\n"
        f"💎 Статус: <b>{status}</b>\n\n"
        f"🎁 Друзей (подписались): <b>{friends_count}</b>\n"
        f"👥 Гостей (не подписались): <b>{guests_count}</b>", 
        parse_mode=ParseMode.HTML, 
        reply_markup=get_main_keyboard(user_id)
    )

@dp.message(F.text == "🎁 Рефералы")
async def referrals_menu(m: types.Message):
    if is_banned(m.from_user.id): return
    user_id = m.from_user.id
    bot_info = await bot.get_me()
    ref_link = f"https://t.me/{bot_info.username}?start=ref_{user_id}"
    text = f"🎁 <b>Рефералы</b>\n\n1 друг = +2 запроса.\n<code>{ref_link}</code>\n\n👥 Приглашено: {user_referrals.get(user_id, 0)} чел."
    await m.answer(text, parse_mode=ParseMode.HTML, reply_markup=get_main_keyboard(user_id))

@dp.message(F.text == "📸 TikTok Задания")
async def tiktok_menu(m: types.Message, state: FSMContext):
    if is_banned(m.from_user.id): return
    text = (
        "📸 <b>Задание: Реклама в TikTok</b>\n\n"
        "🎯 <b>Условие:</b> писать под видео <b>Генератор юзернеймов</b>\n\n"
        "📋 <b>Инструкция:</b>\n"
        "1️⃣ Заходим в TikTok и нажимаем поиск\n"
        "2️⃣ Вводим одно из этих слов (нажми, чтобы скопировать):\n"
        "<code>Генератор юзернеймов</code>\n"
        "<code>Генератор username tg</code>\n\n"
        "3️⃣ Заходим в комментарии под <b>чужими</b> популярными видео и пишем:\n"
        "<code>Генерировал тут @spookyelitebot</code>\n"
        "<code>Лучший генератор юзеров @spookyelitebot</code>\n\n"
        "💰 <b>Расценка:</b>\n"
        "<b>1 комментарий = 1 запрос</b>\n"
        "<b>10 комментариев = 10 запросов</b>\n\n"
        "⚠️ <b>Условия:</b>\n"
        "• Писать только под <b>новыми</b> и <b>популярными</b> видео\n"
        "• Скриншот должен быть чётким и видно твой комментарий\n\n"
        "📸 <b>Как сдать:</b>\n"
        "Сделай скриншоты своих комментариев и отправь их сюда.\n\n"
        "⏳ <b>Проверка:</b> от 1 часа до 24 часов."
    )
    builder = InlineKeyboardBuilder()
    builder.button(text="🔙 Назад в меню", callback_data="cancel_screenshot")
    builder.adjust(1)
    
    await m.answer(text, parse_mode=ParseMode.HTML, reply_markup=builder.as_markup())
    await state.set_state(ScreenshotState.waiting_for_screenshot)

@dp.callback_query(F.data == "cancel_screenshot")
async def cancel_screenshot(callback: types.CallbackQuery, state: FSMContext):
    await state.clear()
    await callback.message.delete()
    await callback.message.answer("Действие отменено. Возврат в меню.", reply_markup=get_main_keyboard(callback.from_user.id))
    await callback.answer()

@dp.message(ScreenshotState.waiting_for_screenshot, F.photo | F.document)
async def handle_screenshot(m: types.Message, state: FSMContext):
    if is_banned(m.from_user.id): return
    user_id = m.from_user.id
    stats["total_tiktok_requests"] += 1
    save_state()
    
    user_link = f"@{m.from_user.username}" if m.from_user.username else f"<a href='tg://user?id={user_id}'>Пользователь</a>"
    
    builder = InlineKeyboardBuilder()
    builder.button(text="✅ Разрешить", callback_data=f"approve_{user_id}")
    builder.button(text="❌ Отклонить", callback_data=f"reject_{user_id}")
    builder.adjust(2)
    
    try:
        await bot.send_message(
            LOG_CHANNEL_ID,
            f"📥 <b>Новая заявка на запросы!</b>\n\n👤 От: {user_link} (ID: <code>{user_id}</code>)",
            reply_markup=builder.as_markup(), parse_mode=ParseMode.HTML
        )
    except Exception as e: print(f"Ошибка отправки: {e}")

    builder_ls = InlineKeyboardBuilder()
    builder_ls.button(text="✉️ Написать юзеру", callback_data=f"reply_{user_id}")
    
    for admin_id in ADMIN_IDS:
        try:
            await bot.send_message(
                admin_id,
                f"📥 <b>Заявка от</b> {user_link} (ID: <code>{user_id}</code>)\nНажми «Написать юзеру» для связи:",
                reply_markup=builder_ls.as_markup(), parse_mode=ParseMode.HTML
            )
            await m.copy_to(admin_id)
        except: pass

    await state.clear()
    await m.answer("✅ <b>Скриншот получен!</b>\n\nОн отправлен на проверку модератору.", reply_markup=get_main_keyboard(user_id))

@dp.message(ScreenshotState.waiting_for_screenshot)
async def handle_screenshot_wrong(m: types.Message):
    if is_banned(m.from_user.id): return
    await m.answer("⚠️ Пожалуйста, отправь именно фото (скриншот) или нажми «Назад».")

@dp.callback_query(F.data.startswith("approve_"))
async def approve_request(callback: types.CallbackQuery):
    if is_banned(callback.from_user.id): return
    user_id = int(callback.data.split("_")[1])
    user_extra_requests[user_id] = user_extra_requests.get(user_id, 0) + 5
    stats["total_requests_issued"] += 5
    save_state()
    
    await callback.message.edit_text(f"✅ <b>Заявка одобрена!</b>\nЮзеру <code>{user_id}</code> начислено +5 запросов.", parse_mode=ParseMode.HTML)
    try:
        await bot.send_message(user_id, "🎉 <b>Заявка одобрена!</b>\n\nТебе начислено <b>+5 запросов</b>.", parse_mode=ParseMode.HTML)
    except: pass
    await callback.answer("Одобрено!")

@dp.callback_query(F.data.startswith("reject_"))
async def reject_request(callback: types.CallbackQuery):
    if is_banned(callback.from_user.id): return
    user_id = int(callback.data.split("_")[1])
    await callback.message.edit_text(f"❌ <b>Заявка отклонена.</b>\nПользователь <code>{user_id}</code> не получит запросы.", parse_mode=ParseMode.HTML)
    try:
        await bot.send_message(user_id, "❌ <b>Заявка отклонена.</b>", parse_mode=ParseMode.HTML)
    except: pass
    await callback.answer("Отклонено!")

@dp.callback_query(F.data.startswith("reply_"))
async def reply_to_user_start(callback: types.CallbackQuery, state: FSMContext):
    if is_banned(callback.from_user.id): return
    user_id = int(callback.data.split("_")[1])
    admin_reply_state[callback.from_user.id] = user_id
    await callback.message.answer(f"✉️ Напиши текст для анонимного ответа юзеру <code>{user_id}</code>:", parse_mode=ParseMode.HTML)
    await state.set_state(ReplyUserState.waiting_for_reply_text)
    await callback.answer()

@dp.message(ReplyUserState.waiting_for_reply_text)
async def reply_to_user_send(m: types.Message, state: FSMContext):
    if is_banned(m.from_user.id): return
    admin_id = m.from_user.id
    user_id = admin_reply_state.get(admin_id)
    
    if not user_id:
        await m.answer("⚠️ Ошибка: не найден ID пользователя.")
        await state.clear()
        return
        
    if m.text == "/cancel":
        await state.clear()
        await m.answer("Отменено.", reply_markup=get_main_keyboard(admin_id))
        return

    try:
        await bot.send_message(user_id, f"✉️ <b>Сообщение от модератора:</b>\n\n{m.text}", parse_mode=ParseMode.HTML)
        await m.answer("✅ Отправлено анонимно.", reply_markup=get_main_keyboard(admin_id))
    except Exception as e:
        await m.answer(f"❌ Не удалось отправить: {e}")
        
    await state.clear()
    admin_reply_state.pop(admin_id, None)

# ---------- ДОНАТ / ПОКУПКА ЗАПРОСОВ ----------
@dp.message(F.text == "💎 Донат")
async def donate_menu(m: types.Message):
    if is_banned(m.from_user.id): return
    text = (
        "💎 <b>Донат и Подписки</b>\n\n"
        "Поддержи бота и получи крутые плюшки!\n\n"
        "✅ <b>Premium (30 ⭐)</b>\n"
        "• Доступ к длине <b>5 букв</b>\n"
        "• Дневной лимит: <b>15 запросов</b>\n\n"
        "👑 <b>VIP (50 ⭐)</b>\n"
        "• Все плюшки Premium\n"
        "• Дневной лимит: <b>20 запросов</b>\n"
        "• <b>+30% к удаче</b> на генерацию читаемого юзернейма!"
    )
    builder = InlineKeyboardBuilder()
    builder.button(text="✅ Купить Premium — 30 ⭐", callback_data="buy_premium")
    builder.button(text="👑 Купить VIP — 50 ⭐", callback_data="buy_vip")
    builder.adjust(1)
    
    await m.answer(text, parse_mode=ParseMode.HTML, reply_markup=builder.as_markup())

@dp.message(F.text == "⚡ Купить запросы")
async def buy_requests_msg(m: types.Message):
    if is_banned(m.from_user.id): return
    await m.answer(
        "⚡ <b>Пополнение запросов</b>\n\nВыбери пакет или введи своё количество:",
        reply_markup=get_topup_keyboard(),
        parse_mode=ParseMode.HTML
    )

async def send_invoice(chat_id: int, user_id: int, item_type: str):
    if user_id in admin_test_mode:
        await process_successful_payment_fake(chat_id, user_id, item_type, 1)
        return
    
    if item_type == "premium":
        price = PREMIUM_PRICE_STARS
        title = "💎 Spookyelite Premium"
        desc = "Доступ к 5-буквенным никам + 15 запросов в день."
        payload = "premium_purchase"
    else: # vip
        price = VIP_PRICE_STARS
        title = "👑 Spookyelite VIP"
        desc = "Все плюшки Premium + 20 запросов + Удача."
        payload = "vip_purchase"
        
    await bot.send_invoice(
        chat_id=chat_id, title=title, description=desc, 
        payload=payload, provider_token="", currency="XTR", 
        prices=[LabeledPrice(label=item_type.capitalize(), amount=price)], start_parameter=item_type
    )

@dp.callback_query(F.data == "buy_premium")
async def buy_premium(callback: types.CallbackQuery):
    if is_banned(callback.from_user.id): return
    await send_invoice(callback.message.chat.id, callback.from_user.id, "premium")
    await callback.answer()

@dp.callback_query(F.data == "buy_vip")
async def buy_vip(callback: types.CallbackQuery):
    if is_banned(callback.from_user.id): return
    await send_invoice(callback.message.chat.id, callback.from_user.id, "vip")
    await callback.answer()

async def process_successful_payment_fake(chat_id: int, user_id: int, payload: str, total: int):
    if "premium" in payload:
        user_premium.add(user_id)
        user_daily_usage[user_id] = {"reset_time": datetime.now().isoformat(), "used": 0}
        stats["total_premiums_bought"] += 1
        save_state()
        await bot.send_message(chat_id, f"💎 <b>Premium активирован! (ТЕСТ)</b>\n\nТеперь у тебя 15 запросов в день!", reply_markup=get_main_keyboard(user_id), parse_mode=ParseMode.HTML)
    elif "vip" in payload:
        user_vip.add(user_id)
        user_premium.add(user_id)
        user_daily_usage[user_id] = {"reset_time": datetime.now().isoformat(), "used": 0}
        stats["total_vips_bought"] += 1
        save_state()
        await bot.send_message(chat_id, f"👑 <b>VIP активирован! (ТЕСТ)</b>\n\nТеперь у тебя 20 запросов и +30% удачи!", reply_markup=get_main_keyboard(user_id), parse_mode=ParseMode.HTML)

@dp.pre_checkout_query()
async def process_pre_checkout(pre_checkout_q: types.PreCheckoutQuery):
    await pre_checkout_q.answer(ok=True)

@dp.message(F.successful_payment)
async def process_successful_payment(message: types.Message):
    if is_banned(message.from_user.id): return
    payload = message.successful_payment.invoice_payload
    user_id = message.from_user.id
    
    if "premium" in payload:
        user_premium.add(user_id)
        user_daily_usage[user_id] = {"reset_time": datetime.now().isoformat(), "used": 0}
        stats["total_premiums_bought"] += 1
        save_state()
        await message.answer("💎 <b>Premium активирован!</b>\n\nТеперь у тебя 15 запросов в день!", reply_markup=get_main_keyboard(user_id), parse_mode=ParseMode.HTML)
    elif "vip" in payload:
        user_vip.add(user_id)
        user_premium.add(user_id)
        user_daily_usage[user_id] = {"reset_time": datetime.now().isoformat(), "used": 0}
        stats["total_vips_bought"] += 1
        save_state()
        await message.answer("👑 <b>VIP активирован!</b>\n\nТеперь у тебя 20 запросов и +30% удачи!", reply_markup=get_main_keyboard(user_id), parse_mode=ParseMode.HTML)
    elif payload.startswith("topup_"):
        # Обработка покупки запросов
        try: requests = int(payload.replace("topup_", ""))
        except: requests = 0
        if requests > 0:
            user_extra_requests[user_id] = user_extra_requests.get(user_id, 0) + requests
            save_state()
            await message.answer(f"⚡ <b>Запросы зачислены!</b>\n\n+{requests} запросов. Всего доп: {user_extra_requests[user_id]}.", reply_markup=get_main_keyboard(user_id), parse_mode=ParseMode.HTML)

# --- Пополнение запросов ---
@dp.callback_query(F.data == "topup_menu")
async def topup_menu(callback: types.CallbackQuery):
    if is_banned(callback.from_user.id): return
    await callback.message.answer("⚡ <b>Пополнение запросов</b>\n\nВыбери пакет или введи своё количество:", reply_markup=get_topup_keyboard(), parse_mode=ParseMode.HTML)
    await callback.answer()

@dp.callback_query(F.data.startswith("topup_buy_"))
async def topup_buy(callback: types.CallbackQuery):
    if is_banned(callback.from_user.id): return
    try:
        requests = int(callback.data.replace("topup_buy_", ""))
    except ValueError:
        await callback.answer("Ошибка", show_alert=True)
        return
    if requests <= 0:
        await callback.answer("Неверное количество", show_alert=True)
        return
    
    stars = calc_stars_for_requests(requests)
    if callback.from_user.id in admin_test_mode:
        user_extra_requests[callback.from_user.id] = user_extra_requests.get(callback.from_user.id, 0) + requests
        save_state()
        await callback.message.edit_text(f"✅ <b>Фейк-оплата прошла!</b>\n\n+{requests} запросов.")
        await callback.answer()
        return
        
    await bot.send_invoice(
        chat_id=callback.message.chat.id, title=f"⚡ Пополнение ({requests})", 
        description=f"{requests} проверок ников.", 
        payload=f"topup_{requests}", provider_token="", currency="XTR", 
        prices=[LabeledPrice(label=f"{requests} запросов", amount=stars)], 
        start_parameter="topup"
    )
    await callback.answer()

@dp.callback_query(F.data == "topup_custom")
async def topup_custom(callback: types.CallbackQuery, state: FSMContext):
    if is_banned(callback.from_user.id): return
    await callback.message.answer("✏️ Напиши, сколько запросов хочешь купить (число).\nНапример: <code>13</code>", parse_mode=ParseMode.HTML)
    await state.set_state(TopupState.waiting_for_custom_amount)
    await callback.answer()

@dp.message(TopupState.waiting_for_custom_amount)
async def topup_custom_amount(m: types.Message, state: FSMContext):
    if is_banned(m.from_user.id): return
    text = m.text.strip()
    if text == "/cancel":
        await state.clear()
        await m.answer("Отменено.", reply_markup=get_main_keyboard(m.from_user.id))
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
        f"Стоимость: <b>{stars} ⭐</b>\n\n"
        f"Подтверди оплату:",
        reply_markup=builder.as_markup(),
        parse_mode=ParseMode.HTML
    )

# ---------- АДМИН-ПАНЕЛЬ ----------
@dp.message(F.text == "🛠 Админ-панель")
async def show_admin_panel(m: types.Message):
    if not is_admin_mode(m.from_user.id): return
    builder = InlineKeyboardBuilder()
    builder.button(text="⚙️ Приложение (аккаунты)", callback_data="adm_app")
    builder.button(text="📢 Рассылка", callback_data="adm_broadcast")
    builder.button(text="🚫 Бан / Разбан", callback_data="adm_ban_menu")
    builder.button(text="👤 Режим пользователя", callback_data="adm_user_mode")
    builder.button(text=f"🔮 Фейк-звёзды: {'Вкл' if m.from_user.id in admin_test_mode else 'Выкл'}", callback_data="adm_toggle_fake")
    builder.button(text="📊 Статистика", callback_data="adm_stats")
    builder.button(text="👑 Список админов", callback_data="adm_list_admins")
    builder.adjust(1)
    await m.answer("🛠 <b>Админ-панель</b>", reply_markup=builder.as_markup(), parse_mode=ParseMode.HTML)

@dp.callback_query(F.data == "adm_ban_menu")
async def adm_ban_menu(callback: types.CallbackQuery):
    if not is_admin_mode(callback.from_user.id): return
    builder = InlineKeyboardBuilder()
    builder.button(text="🚫 Забанить юзера", callback_data="adm_ban_user")
    builder.button(text="✅ Разбанить юзера", callback_data="adm_unban_user")
    builder.button(text="📋 Список забаненных", callback_data="adm_ban_list")
    builder.adjust(1)
    await callback.message.answer("Выбери действие:", reply_markup=builder.as_markup())
    await callback.answer()

@dp.callback_query(F.data == "adm_ban_list")
async def adm_ban_list(callback: types.CallbackQuery):
    if not is_admin_mode(callback.from_user.id): return
    if not BANNED_USERS:
        await callback.message.answer("Список забаненных пуст.")
    else:
        text = "🚫 <b>Забаненные пользователи:</b>\n\n"
        for b_id in BANNED_USERS:
            text += f"• <code>{b_id}</code>\n"
        await callback.message.answer(text, parse_mode=ParseMode.HTML)
    await callback.answer()

@dp.callback_query(F.data == "adm_ban_user")
async def adm_ban_start(callback: types.CallbackQuery, state: FSMContext):
    if not is_admin_mode(callback.from_user.id): return
    await callback.message.answer("Напиши ID пользователя, которого нужно забанить:")
    await state.set_state(BanState.waiting_for_ban_id)
    await callback.answer()

@dp.message(BanState.waiting_for_ban_id)
async def adm_ban_process(m: types.Message, state: FSMContext):
    if not is_admin_mode(m.from_user.id): return
    try:
        target_id = int(m.text.strip())
        BANNED_USERS.add(target_id)
        save_state()
        await m.answer(f"✅ Юзер <code>{target_id}</code> забанен.", reply_markup=get_main_keyboard(m.from_user.id), parse_mode=ParseMode.HTML)
    except ValueError:
        await m.answer("⚠️ Нужен числовой ID.")
    await state.clear()

@dp.callback_query(F.data == "adm_unban_user")
async def adm_unban_start(callback: types.CallbackQuery, state: FSMContext):
    if not is_admin_mode(callback.from_user.id): return
    await callback.message.answer("Напиши ID пользователя, которого нужно разбанить:")
    await state.set_state(UnbanState.waiting_for_unban_id)
    await callback.answer()

@dp.message(UnbanState.waiting_for_unban_id)
async def adm_unban_process(m: types.Message, state: FSMContext):
    if not is_admin_mode(m.from_user.id): return
    try:
        target_id = int(m.text.strip())
        if target_id in BANNED_USERS:
            BANNED_USERS.remove(target_id)
            save_state()
            await m.answer(f"✅ Юзер <code>{target_id}</code> разбанен.", reply_markup=get_main_keyboard(m.from_user.id), parse_mode=ParseMode.HTML)
        else:
            await m.answer(f"⚠️ Юзер <code>{target_id}</code> не найден в бан-листе.")
    except ValueError:
        await m.answer("⚠️ Нужен числовой ID.")
    await state.clear()

@dp.callback_query(F.data == "adm_list_admins")
async def adm_list_admins(callback: types.CallbackQuery):
    if not is_admin_mode(callback.from_user.id): return
    text = "👑 <b>Список администраторов:</b>\n\n"
    for a_id in ADMIN_IDS:
        text += f"• <code>{a_id}</code>\n"
    await callback.message.answer(text, parse_mode=ParseMode.HTML)
    await callback.answer()

@dp.callback_query(F.data == "adm_stats")
async def adm_stats(callback: types.CallbackQuery):
    if not is_admin_mode(callback.from_user.id): return
    total_users = len(all_users)
    total_premiums = len(user_premium)
    total_vips = len(user_vip)
    total_extra = sum(user_extra_requests.values())
    total_tiktok = stats.get("total_tiktok_requests", 0)
    total_issued = stats.get("total_requests_issued", 0)
    
    text = (
        f"📊 <b>Статистика бота:</b>\n\n"
        f"👥 Всего пользователей: <b>{total_users}</b>\n"
        f"💎 Premium куплено: <b>{total_premiums}</b>\n"
        f"👑 VIP куплено: <b>{total_vips}</b>\n"
        f"⚡ Запросов докуплено: <b>{total_extra}</b>\n"
        f"📸 Заявок на TikTok: <b>{total_tiktok}</b>\n"
        f"🎁 Запросов выдано (TikTok): <b>{total_issued}</b>\n"
    )
    await callback.message.answer(text, parse_mode=ParseMode.HTML)
    await callback.answer()

@dp.callback_query(F.data == "adm_broadcast")
async def adm_broadcast_start(callback: types.CallbackQuery, state: FSMContext):
    if not is_admin_mode(callback.from_user.id): return
    await callback.message.answer("📢 Отправь текст для рассылки:")
    await state.set_state(BroadcastState.waiting_for_message)
    await callback.answer()

@dp.message(BroadcastState.waiting_for_message)
async def adm_broadcast_send(m: types.Message, state: FSMContext):
    if not is_admin_mode(m.from_user.id): return
    await state.clear()
    status = await m.answer("⏳ Рассылка...")
    s, f = 0, 0
    for uid in all_users:
        if is_banned(uid): continue
        try:
            await m.copy_to(uid)
            s += 1
            await asyncio.sleep(0.05)
        except: f += 1
    await status.edit_text(f"✅ Рассылка завершена. Успешно: {s}, Ошибок: {f}")

@dp.callback_query(F.data == "adm_toggle_fake")
async def adm_toggle_fake(callback: types.CallbackQuery):
    if not is_admin_mode(callback.from_user.id): return
    if callback.from_user.id in admin_test_mode: admin_test_mode.remove(callback.from_user.id)
    else: admin_test_mode.add(callback.from_user.id)
    await show_admin_panel(callback.message)
    await callback.answer("Обновлено")

@dp.callback_query(F.data == "adm_user_mode")
async def adm_user_mode(callback: types.CallbackQuery):
    if not is_admin(callback.from_user.id): return
    admin_user_mode.add(callback.from_user.id)
    await callback.message.answer("👤 Режим пользователя включен. /offadv для выключения.", reply_markup=get_main_keyboard(callback.from_user.id))

@dp.message(Command("offadv"))
async def offadv_command(message: types.Message):
    if is_admin(message.from_user.id):
        admin_user_mode.discard(message.from_user.id)
        await message.answer("🛠 Режим пользователя выключен.", reply_markup=get_main_keyboard(message.from_user.id))

@dp.callback_query(F.data == "adm_app")
async def adm_app(callback: types.CallbackQuery):
    if not is_admin_mode(callback.from_user.id): return
    builder = InlineKeyboardBuilder()
    for name, data in all_accounts_data.items():
        left = SAFE_LIMIT - account_checks.get(name, 0)
        builder.button(text=f"{name} ({left}/{SAFE_LIMIT})", callback_data=f"set_app_{name}")
    builder.adjust(1)
    await callback.message.answer("Выбери аккаунт:", reply_markup=builder.as_markup())

@dp.callback_query(F.data.startswith("set_app_"))
async def set_app_callback(callback: types.CallbackQuery):
    if not is_admin_mode(callback.from_user.id): return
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
