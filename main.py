import asyncio
import io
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
from aiogram.filters import Command, StateFilter
from aiogram.enums import ParseMode, ChatMemberStatus
from aiogram.types import KeyboardButton, LabeledPrice, InputMediaPhoto, BufferedInputFile
from aiogram.utils.keyboard import ReplyKeyboardBuilder, InlineKeyboardBuilder
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.base import StorageKey
from aiogram.exceptions import TelegramBadRequest

try:
    from PIL import Image, ImageDraw, ImageFont
    PIL_AVAILABLE = True
except ImportError:
    PIL_AVAILABLE = False

# Подмена библиотеки шифрования для Telethon
sys.modules['cryptg'] = cipheron

from telethon import TelegramClient, functions
from telethon.errors import UsernamePurchaseAvailableError, UsernameNotOccupiedError, FloodWaitError, UsernameInvalidError
from config import BOT_TOKEN, API_ID, API_HASH, PHONE, ACCOUNTS

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()

# --- Глобальные хранилища ---
clients = {}
pending_login_clients = {}
pending_tiktok_approve = {}
registered_accounts = set()
user_selected_app = {}
user_prompts = {}
user_counts = {}
user_settings = {}
user_length_mode = {}
user_with_digits = {}
user_pets = {}
admin_reply_state = {}
pending_referrals = {}
TEMP_DIGITS_CHOICE = {}

PROMOCODES = {}
user_requests_for_tiktok = {}
tiktok_media_groups = {}

MESSAGES = {
    "1": "👋 <b>Добро пожаловать в Spookyelite!</b>\n\nГенератор, оценка и отслеживание юзернеймов в одном месте.",
    "2": "⚖️ <b>Оценка юзернеймов</b>\n\nНапиши ник (от 5 символов), и я оценю его в баллах и <b>GRAM</b>.",
    "3": "📸 <b>TikTok Задания</b>",
    "4": "👤 <b>ТВОЙ ПРОФИЛЬ</b>",
    "5": "🎁 <b>Реферальная система</b>"
}
MESSAGES_PHOTOS = {}

ADMIN_IDS = {6621617827, 8634623610, 7326365411}
admin_test_mode = set()
admin_user_mode = set()

BANNED_USERS = {8649758177, 6621617827}

LOG_CHANNEL_ID = -1005650521549
REQUIRED_CHANNELS = [-1003788328996, -1003790642266, -1006066788883]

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
user_referrals_lvl2 = {}
user_referral_stats = {}
all_users = set()

stats = {
    "total_tiktok_requests": 0,
    "total_requests_issued": 0,
    "total_premiums_bought": 0,
    "total_vips_bought": 0
}

PREMIUM_PRICE_STARS = 30
VIP_PRICE_STARS = 50
MIN_STARS_PER_REQUEST = 0.85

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

MAIN_MENU_BUTTONS = {
    "🚀 Сгенерировать",
    "⚖️ Оценка",
    "🐾 Питомец @user",
    "👤 Профиль",
    "🎁 Рефералы",
    "📸 TikTok Задания",
    "⚡ Купить запросы",
    "💎 Донат",
    "🛠 Админ-панель",
}

class PromptState(StatesGroup): waiting_for_prompt = State()
class AddAccState(StatesGroup): waiting_for_api_id = State(); waiting_for_api_hash = State(); waiting_for_phone = State(); waiting_for_code = State()
class LoginAccState(StatesGroup): waiting_for_phone = State(); waiting_for_code = State(); waiting_for_password = State()
class CountState(StatesGroup): waiting_for_count = State()
class TopupState(StatesGroup): waiting_for_custom_amount = State()
class BroadcastState(StatesGroup): waiting_for_message = State()
class ScreenshotState(StatesGroup): waiting_for_screenshot = State()
class ReplyUserState(StatesGroup): waiting_for_reply_text = State()
class BanState(StatesGroup): waiting_for_ban_id = State()
class UnbanState(StatesGroup): waiting_for_unban_id = State()
class PromoActivateState(StatesGroup):
    waiting_for_code = State()
class PromoCreateState(StatesGroup):
    waiting_for_code = State()
    waiting_for_requests = State()
    waiting_for_activations = State()
    waiting_for_channels = State()
class TikTokApproveState(StatesGroup): waiting_for_req_amount = State()
class EditMsgState(StatesGroup): waiting_for_text = State()
class EvalState(StatesGroup): waiting_for_username = State()
class PetState(StatesGroup): waiting_for_pet_username = State()

def get_session_base_path(acc_name: str) -> str:
    return os.path.join("/data", "main_belarus_1_session" if acc_name == "main" else f"session_{acc_name}")

def _encode_sessions_b64() -> dict:
    encoded = {}
    for acc_name in all_accounts_data:
        session_file = f"{get_session_base_path(acc_name)}.session"
        if os.path.exists(session_file):
            try:
                with open(session_file, "rb") as f:
                    encoded[acc_name] = base64.b64encode(f.read()).decode("utf-8")
            except Exception:
                pass
    return encoded

def _restore_sessions_b64(encoded: dict):
    if not isinstance(encoded, dict):
        return
    os.makedirs("/data", exist_ok=True)
    for acc_name, b64_str in encoded.items():
        if not b64_str:
            continue
        session_file = f"{get_session_base_path(acc_name)}.session"
        if not os.path.exists(session_file):
            try:
                with open(session_file, "wb") as f:
                    f.write(base64.b64decode(b64_str.encode("utf-8")))
                registered_accounts.add(acc_name)
            except Exception as e:
                print(f"[!] Не удалось восстановить сессию {acc_name}: {e}")

def _apply_state(data):
    global user_premium, user_vip, user_extra_requests, user_daily_usage, user_prompts, user_settings, user_referrals, referred_by, user_referrals_lvl2, all_users, stats, account_checks, pending_referrals, BANNED_USERS, PROMOCODES, MESSAGES, MESSAGES_PHOTOS, user_referral_stats, registered_accounts, user_pets
    user_premium = set(data.get("premium", []))
    user_vip = set(data.get("vip", []))
    user_extra_requests = {int(k): v for k, v in data.get("extra", {}).items()}
    raw_daily = data.get("daily", {})
    user_daily_usage = {int(k): v for k, v in raw_daily.items()}
    user_prompts = {int(k): v for k, v in data.get("prompts", {}).items()}
    user_settings = {int(k): v for k, v in data.get("settings", {}).items()}
    user_referrals = {int(k): v for k, v in data.get("referrals", {}).items()}
    referred_by = {int(k): v for k, v in data.get("referred_by", {}).items()}
    user_referrals_lvl2 = {int(k): v for k, v in data.get("referrals_lvl2", {}).items()}
    user_referral_stats = {int(k): v for k, v in data.get("referral_stats", {}).items()}
    pending_referrals = {int(k): v for k, v in data.get("pending_referrals", {}).items()}
    user_pets = {int(k): v for k, v in data.get("pets", {}).items()}
    all_users = set(data.get("all_users", []))
    stats.update(data.get("stats", {}))
    if "checks" in data: account_checks.update(data["checks"])
    if "banned" in data: BANNED_USERS = set(data["banned"])
    if "promocodes" in data: PROMOCODES = data["promocodes"]
    if "messages" in data: MESSAGES.update(data["messages"])
    if "messages_photos" in data: MESSAGES_PHOTOS.update(data["messages_photos"])
    if "registered_accounts" in data: registered_accounts = set(data["registered_accounts"])
    if "sessions_b64" in data: _restore_sessions_b64(data["sessions_b64"])

def load_state():
    os.makedirs(os.path.dirname(DATA_FILE), exist_ok=True)
    if os.path.exists(DATA_FILE):
        try:
            with open(DATA_FILE, "r", encoding="utf-8") as f: _apply_state(json.load(f))
        except Exception as e: print(f"[!] Ошибка файла: {e}")
    b64_data = os.getenv("BOT_STATE_B64")
    if b64_data:
        try:
            json_str = base64.b64decode(b64_data.encode('utf-8')).decode('utf-8')
            _apply_state(json.loads(json_str))
            print("[+] Загружено из Base64!")
        except Exception as e: print(f"[!] Ошибка Base64: {e}")

def save_state():
    try:
        os.makedirs(os.path.dirname(DATA_FILE), exist_ok=True)
        data = {
            "premium": list(user_premium), "vip": list(user_vip),
            "extra": {str(k): v for k, v in user_extra_requests.items()},
            "daily": {str(k): v for k, v in user_daily_usage.items()},
            "prompts": {str(k): v for k, v in user_prompts.items()},
            "settings": {str(k): v for k, v in user_settings.items()},
            "referrals": {str(k): v for k, v in user_referrals.items()},
            "referred_by": {str(k): v for k, v in referred_by.items()},
            "referrals_lvl2": {str(k): v for k, v in user_referrals_lvl2.items()},
            "referral_stats": {str(k): v for k, v in user_referral_stats.items()},
            "pending_referrals": {str(k): v for k, v in pending_referrals.items()},
            "pets": {str(k): v for k, v in user_pets.items()},
            "all_users": list(all_users), "stats": stats, "checks": account_checks,
            "banned": list(BANNED_USERS), "promocodes": PROMOCODES,
            "messages": MESSAGES, "messages_photos": MESSAGES_PHOTOS,
            "registered_accounts": list(registered_accounts),
            "sessions_b64": _encode_sessions_b64()
        }
        with open(DATA_FILE, "w", encoding="utf-8") as f: json.dump(data, f, ensure_ascii=False, indent=2)
    except Exception as e: print(f"[!] Ошибка сохранения: {e}")

def export_state_b64() -> str:
    data = {
        "premium": list(user_premium), "vip": list(user_vip),
        "extra": {str(k): v for k, v in user_extra_requests.items()},
        "daily": {str(k): v for k, v in user_daily_usage.items()},
        "prompts": {str(k): v for k, v in user_prompts.items()},
        "settings": {str(k): v for k, v in user_settings.items()},
        "referrals": {str(k): v for k, v in user_referrals.items()},
        "referred_by": {str(k): v for k, v in referred_by.items()},
        "referrals_lvl2": {str(k): v for k, v in user_referrals_lvl2.items()},
        "referral_stats": {str(k): v for k, v in user_referral_stats.items()},
        "pending_referrals": {str(k): v for k, v in pending_referrals.items()},
        "pets": {str(k): v for k, v in user_pets.items()},
        "all_users": list(all_users), "stats": stats, "checks": account_checks,
        "banned": list(BANNED_USERS), "promocodes": PROMOCODES,
        "messages": MESSAGES, "messages_photos": MESSAGES_PHOTOS,
        "registered_accounts": list(registered_accounts),
        "sessions_b64": _encode_sessions_b64()
    }
    return base64.b64encode(json.dumps(data, ensure_ascii=False).encode("utf-8")).decode("utf-8")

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
    return max(0, limit - used) + user_extra_requests.get(user_id, 0)

async def _reward_pending_referral_if_ready(user_id: int, force: bool = False):
    ref_id = pending_referrals.get(user_id)
    if not ref_id:
        return
    if not force and not is_admin(ref_id) and get_daily_usage(user_id) < get_daily_limit(user_id):
        return
    pending_referrals.pop(user_id, None)
    lvl1_list = user_referrals.setdefault(ref_id, [])
    if isinstance(lvl1_list, list) and user_id not in lvl1_list:
        lvl1_list.append(user_id)
    user_extra_requests[ref_id] = user_extra_requests.get(ref_id, 0) + 3
    user_extra_requests[user_id] = user_extra_requests.get(user_id, 0) + 2
    if ref_id not in user_referral_stats or not isinstance(user_referral_stats[ref_id], dict):
        user_referral_stats[ref_id] = {"earned": 0}
    user_referral_stats[ref_id]["earned"] = user_referral_stats[ref_id].get("earned", 0) + 3
    if ref_id in referred_by:
        lvl2_id = referred_by[ref_id]
        lvl2_list = user_referrals_lvl2.setdefault(lvl2_id, [])
        if isinstance(lvl2_list, list) and user_id not in lvl2_list:
            lvl2_list.append(user_id)
    save_state()
    try:
        await bot.send_message(
            ref_id,
            "🎉 <b>Реферал засчитан!</b>\n\nТебе начислено <b>+3 запроса</b> за приглашённого друга.",
            parse_mode=ParseMode.HTML
        )
    except Exception:
        pass
    try:
        await bot.send_message(
            user_id,
            "🎁 <b>Реферальный бонус!</b>\n\nТебе начислено <b>+2 запроса</b> за переход по реферальной ссылке.",
            parse_mode=ParseMode.HTML
        )
    except Exception:
        pass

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
    if rem > 0: user_extra_requests[user_id] = max(0, user_extra_requests.get(user_id, 0) - rem)
    save_state()
    if user_id in pending_referrals and data["used"] >= limit:
        asyncio.create_task(_reward_pending_referral_if_ready(user_id, force=True))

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
    builder.row(KeyboardButton(text="🐾 Питомец @user"), KeyboardButton(text="👤 Профиль"))
    builder.row(KeyboardButton(text="🎁 Рефералы"), KeyboardButton(text="📸 TikTok Задания"))
    builder.row(KeyboardButton(text="⚡ Купить запросы"), KeyboardButton(text="💎 Донат"))
    if is_admin_mode(user_id): builder.row(KeyboardButton(text="🛠 Админ-панель"))
    return builder.as_markup(resize_keyboard=True)

def get_eval_again_keyboard():
    builder = InlineKeyboardBuilder()
    builder.button(text="🔄 Оценить ещё", callback_data="eval_again")
    builder.adjust(1)
    return builder.as_markup()

def get_pet_keyboard(has_pet: bool):
    builder = InlineKeyboardBuilder()
    builder.button(text="🔄 Проверить сейчас", callback_data="pet_check")
    builder.button(text="✏️ Сменить питомца" if has_pet else "➕ Завести питомца", callback_data="pet_set")
    if has_pet:
        builder.button(text="🗑 Отпустить", callback_data="pet_release")
    builder.adjust(1)
    return builder.as_markup()

def get_generate_keyboard(user_id: int):
    builder = InlineKeyboardBuilder()
    builder.button(text="5 букв ✅" if is_premium(user_id) else "5 букв 🔒", callback_data="len_5")
    builder.button(text="6-7 букв 🆓", callback_data="len_6_7")
    builder.button(text="10-12 букв 💎", callback_data="len_9_12")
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
        builder.button(text=f"{req} запросов — {calc_stars_for_requests(req)} ⭐", callback_data=f"topup_buy_{req}")
    builder.button(text="✏️ Своё количество", callback_data="topup_custom")
    builder.adjust(1)
    return builder.as_markup()

def _build_readable_nick(target_length: int, with_digits: bool = False) -> str:
    vowels = "aeiou"
    consonants = "bcdfghklmnprstvwyz"
    chars = []
    start_vowel = random.random() < 0.35
    for i in range(target_length):
        is_v_pos = (i % 2 == 1) if not start_vowel else (i % 2 == 0)
        if random.random() < 0.16:
            is_v_pos = not is_v_pos
        pool = vowels if is_v_pos else consonants
        ch = random.choice(pool)
        if chars and ch == chars[-1]:
            alt_pool = consonants if is_v_pos else vowels
            ch = random.choice(alt_pool)
        chars.append(ch)
    if with_digits and target_length >= 6 and random.random() < 0.35:
        chars[-1] = str(random.randint(1, 9))
    return "".join(chars)

def generate_username_by_luck(target_length: int, vip_bonus: bool, with_digits: bool = False) -> str:
    target_length = max(5, target_length)
    vowels = "aeiouy"
    consonants = "bcdfghjklmnpqrstvwxz"
    if random.random() < (0.35 if vip_bonus else 0.05):
        chars = vowels * 2 + consonants
        name = "".join(random.choices(chars, k=target_length))
        if with_digits and random.random() < 0.3: name = name[:-1] + str(random.randint(0, 9))
        return name
    chars = vowels + consonants * 4 + ("0123456789" if with_digits else "")
    return "".join(random.choices(chars, k=target_length))

def generate_nick_batch(count: int, length_mode: str, with_digits: bool, is_admin_user: bool, is_vip_user: bool) -> list[str]:
    lengths = [5] if length_mode == "len_5" else ([6, 7] if length_mode == "len_6_7" else [10, 11, 12])
    result, seen, attempts = [], set(), 0
    while len(result) < count and attempts < count * 50:
        attempts += 1
        L = max(5, random.choice(lengths))
        if length_mode == "len_5":
            if is_admin_user:
                nick = "".join(random.choices("aeiouybcdfghjklmnpqrstvwxz", k=L))
            else:
                nick = generate_username_by_luck(L, is_vip_user, with_digits)
        elif L in (6, 7, 10, 11, 12):
            nick = _build_readable_nick(L, with_digits)
        else:
            nick = generate_username_by_luck(L, is_vip_user, with_digits)
        if len(nick) >= 5 and nick not in seen:
            seen.add(nick)
            result.append(nick)
    return result

BRAND_PATTERN = re.compile(
    r'(durov|durove|telegram|tiktok|google|apple|microsoft|ton|gram|crypto|bitcoin|btc|eth|nft|'
    r'elite|spooky|king|queen|boss|lord|god|angel|demon|dark|night|shadow|ghost|wolf|'
    r'fox|bear|lion|tiger|dragon|star|moon|sun|sky|fire|ice|gold|silver|diamond|vip|'
    r'pro|top|best|rich|cash|money|bank|pay|coin|wallet|market|shop|store|game|play|'
    r'music|art|film|news|club|team|gang|clan|squad|alex|ivan|max|mark|elon|musk|pavel)'
)

FAMOUS_NAMES = {
    "durov", "durove", "pavel", "elon", "musk", "zuckerberg", "bezos", "altman",
    "vitalik", "buterin", "satoshi", "drake", "kanye", "ye", "messi", "ronaldo",
    "neymar", "mbappe", "snoop", "eminem", "rihanna", "beyonce", "adele", "weeknd",
    "morgenshtern", "buster", "bratishkin", "mellstroy", "pewdiepie", "mrbeast", "kai",
    "ishowspeed", "xqc", "hasan", "ninjaboi", "shroud", "pokimane", "valkyrae", "billie",
    "taylor", "ariana", "justin", "selena", "postmalone", "travis", "kendrick", "khalid"
}

COMMON_WORDS = {
    "admin", "owner", "official", "real", "public", "channel", "chat", "group",
    "bot", "support", "help", "info", "live", "stream", "streamer", "youtuber", "singer",
    "video", "photo", "media", "world", "global", "space", "cyber", "neo", "flux",
    "nova", "aura", "vibe", "flow", "echo", "zero", "one", "prime", "alpha", "omega",
    "ultra", "mega", "hyper", "super", "magic", "dream", "hope", "faith", "soul",
    "mind", "heart", "legend", "icon", "star", "famous", "creator", "artist"
}

def _classify_identity(clean: str) -> str:
    if clean in FAMOUS_NAMES or any(name in clean and len(name) >= 4 for name in FAMOUS_NAMES):
        return "celebrity"
    if BRAND_PATTERN.search(clean):
        return "brand"
    if clean in COMMON_WORDS or any(word in clean and len(word) >= 4 for word in COMMON_WORDS):
        return "word"
    return "generic"

def estimate_gram_price(username: str, score: int) -> str:
    clean = re.sub(r'[^a-z0-9_]', '', username.lower().replace("@", "").strip())
    length = max(5, len(clean))
    vowels = sum(1 for c in clean if c in "aeiouy")
    consonants = sum(1 for c in clean if c in "bcdfghjklmnpqrstvwxz")
    digits = sum(1 for c in clean if c.isdigit())
    kind = _classify_identity(clean)

    if kind == "celebrity":
        price = 750.0 if length <= 6 else (420.0 if length <= 8 else 210.0)
    elif kind == "brand":
        price = 520.0 if length <= 6 else (280.0 if length <= 8 else 140.0)
    elif kind == "word":
        price = 260.0 if length <= 6 else (140.0 if length <= 8 else 70.0)
    else:
        if length == 5:
            price = 28.0
        elif length in (6, 7):
            price = 11.5
        elif length <= 9:
            price = 4.5
        else:
            price = 1.8

    readability_ratio = vowels / length
    if 0.25 <= readability_ratio <= 0.65 and vowels >= 1:
        price *= 1.15
    elif vowels == 0 and kind == "generic":
        price *= 0.4

    price *= (0.6 + score * 0.08)

    if digits > 0:
        price *= max(0.3, 0.75 ** digits)
    if "_" in clean:
        price *= 0.7
    if consonants > length * 0.8 and kind == "generic":
        price *= 0.55

    price = max(1.0, price)
    if price >= 100:
        return f"{round(price):,}".replace(",", " ")
    if price >= 10:
        return f"{price:.1f}"
    return f"{price:.2f}"

async def evaluate_username(username: str) -> tuple[int, str]:
    username = username.lower().replace("@", "").strip()
    length = len(username)
    vowels = sum(1 for c in username if c in "aeiouy")
    digits = sum(1 for c in username if c.isdigit())
    kind = _classify_identity(username)
    score = 5 if kind != "generic" else 3
    reasons = []

    if length < 5:
        return 1, "❌ Минимум 5 символов"

    if re.search(r'(scam|fraud|porno|porn|sex|nazi|hitler|drugs|meth|cocaine)', username):
        score -= 5; reasons.append("❌ Запрещённая тематика")

    if kind == "celebrity":
        score += 4; reasons.append("🌟 Знаменитость / стример / ютубер / певец")
    elif kind == "brand":
        score += 4; reasons.append("🔥 Сильный бренд / ключевое слово")
    elif kind == "word":
        score += 3; reasons.append("✨ Полноценное слово")

    if length == 5:
        score += 2; reasons.append("✅ Длина 5 символов")
    elif length in (6, 7):
        score += 1; reasons.append("✅ Хорошая длина")
    elif length <= 9:
        score -= 1; reasons.append("⚠️ Средняя длина")
    else:
        score -= 2; reasons.append("❌ Длинный юзернейм")

    if vowels == 0 and kind == "generic":
        score -= 3; reasons.append("❌ Нет гласных")
    elif vowels >= 2:
        score += 1; reasons.append("✅ Хорошо читается")

    if digits > 0:
        score -= 2; reasons.append("❌ Есть цифры")
    if "_" in username:
        score -= 1; reasons.append("⚠️ Есть нижнее подчёркивание")
    if re.search(r'(.)\1{2,}', username):
        score -= 2; reasons.append("⚠️ Повторы букв")

    score = max(1, min(10, score))
    return score, "\n".join(reasons)

def _fit_font(draw: ImageDraw.ImageDraw, text: str, font_path: str | None, max_w: int, start_size: int, min_size: int = 24):
    if not font_path or not os.path.exists(font_path):
        return ImageFont.load_default()
    size = start_size
    while size >= min_size:
        font = ImageFont.truetype(font_path, size)
        bbox = draw.textbbox((0, 0), text, font=font)
        if (bbox[2] - bbox[0]) <= max_w:
            return font
        size -= 4
    return ImageFont.truetype(font_path, min_size)

def build_eval_card_image(username: str, score: int, gram_price: str) -> bytes | None:
    if not PIL_AVAILABLE:
        return None
    try:
        w, h = 1280, 720
        img = Image.new("RGB", (w, h), (12, 15, 24))
        draw = ImageDraw.Draw(img)

        font_path = None
        for candidate in (
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        ):
            if os.path.exists(candidate):
                font_path = candidate
                break

        draw.rounded_rectangle([24, 24, w - 24, h - 24], radius=32, fill=(18, 22, 36), outline=(99, 102, 241), width=4)
        draw.rounded_rectangle([24, 24, w - 24, 122], radius=32, fill=(30, 36, 58))
        draw.rectangle([24, 90, w - 24, 122], fill=(30, 36, 58))

        f_top = _fit_font(draw, "SPOOKYELITE // EVALUATION", font_path, 600, 36, 22)
        f_tag = _fit_font(draw, "GRAM VALUATION", font_path, 360, 30, 20)
        draw.text((56, 54), "SPOOKYELITE // EVALUATION", fill=(165, 180, 252), font=f_top)
        tag_text = "GRAM VALUATION"
        tb = draw.textbbox((0, 0), tag_text, font=f_tag)
        draw.text((w - 56 - (tb[2] - tb[0]), 58), tag_text, fill=(125, 211, 252), font=f_tag)

        nick_display = f"@{username}"
        f_nick = _fit_font(draw, nick_display, font_path, w - 120, 128, 48)
        draw.text((56, 152), nick_display, fill=(255, 255, 255), font=f_nick)

        score_color = (74, 222, 128) if score >= 7 else ((250, 204, 21) if score >= 4 else (248, 113, 113))
        draw.rounded_rectangle([56, 325, 616, 664], radius=28, fill=(24, 30, 48), outline=(71, 85, 105), width=3)
        f_lbl = _fit_font(draw, "SCORE", font_path, 480, 42, 24)
        f_score = _fit_font(draw, f"{score} / 10", font_path, 490, 96, 40)
        draw.text((92, 362), "SCORE", fill=(148, 163, 184), font=f_lbl)
        draw.text((92, 465), f"{score} / 10", fill=score_color, font=f_score)

        price_display = f"{gram_price} GRAM"
        draw.rounded_rectangle([664, 325, w - 56, 664], radius=28, fill=(24, 30, 48), outline=(71, 85, 105), width=3)
        f_price = _fit_font(draw, price_display, font_path, 490, 86, 36)
        draw.text((700, 362), "VALUE", fill=(148, 163, 184), font=f_lbl)
        draw.text((700, 468), price_display, fill=(56, 189, 248), font=f_price)

        buf = io.BytesIO()
        img.save(buf, format="PNG")
        return buf.getvalue()
    except Exception:
        return None

async def search_fragment_similar(username: str) -> str:
    clean = re.sub(r'[^a-zA-Z0-9_]', '', username.lower().replace("@", "").strip())
    if len(clean) < 5:
        return ""

    queries = [clean, clean[:-1]]
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    }

    found_items = {}
    try:
        timeout = aiohttp.ClientTimeout(total=6)
        async with aiohttp.ClientSession(timeout=timeout, headers=headers) as session:
            for q in queries:
                if len(found_items) >= 5:
                    break
                for url in (
                    f"https://fragment.com/?query={quote(q)}&filter=sale",
                    f"https://fragment.com/?query={quote(q)}",
                ):
                    try:
                        async with session.get(url) as resp:
                            if resp.status != 200:
                                continue
                            html = await resp.text()
                    except Exception:
                        continue

                    rows = re.findall(r'<tr[^>]*class="[^"]*tm-row-selectable[^"]*"[^>]*>(.*?)</tr>', html, re.S)
                    for row in rows:
                        u_match = re.search(r'href="/username/([a-zA-Z0-9_]+)"', row)
                        if not u_match:
                            continue
                        found_nick = u_match.group(1).lower()
                        if found_nick in found_items:
                            continue

                        price_match = re.search(r'class="[^"]*table-cell-value[^"]*tm-value[^"]*icon-ton[^"]*"[^>]*>\s*([^<]+)', row)
                        if not price_match:
                            price_match = re.search(r'icon-ton[^>]*>\s*([0-9,\.]+)', row)
                        status_match = re.search(r'class="[^"]*tm-status-[a-z]+[^"]*"[^>]*>\s*([^<]+)', row)

                        price = price_match.group(1).strip() if price_match else "—"
                        status = status_match.group(1).strip() if status_match else ""
                        found_items[found_nick] = (price, status)
                        if len(found_items) >= 5:
                            break
                    if len(found_items) >= 5:
                        break
    except Exception:
        return "\n\n💎 <b>Fragment:</b> не удалось получить данные."

    if not found_items:
        return "\n\n💎 <b>Похожие на Fragment:</b> активных лотов не найдено."

    lines = ["\n\n💎 <b>Похожие на Fragment:</b>"]
    for nick, (price, status) in list(found_items.items())[:5]:
        price_str = f"<b>{price} GRAM</b>" if price != "—" else "нет цены"
        status_str = f" ({status})" if status else ""
        lines.append(f"• <code>@{nick}</code> — {price_str}{status_str}")
    return "\n".join(lines)

async def get_client(client_name: str, message: types.Message = None, allow_qr: bool = True) -> TelegramClient:
    global clients
    existing = clients.get(client_name)
    if existing is not None:
        try:
            if not existing.is_connected():
                await asyncio.wait_for(existing.connect(), timeout=8)
            if await asyncio.wait_for(existing.is_user_authorized(), timeout=8):
                if client_name not in registered_accounts:
                    registered_accounts.add(client_name)
                    save_state()
                return existing
        except Exception:
            clients.pop(client_name, None)

    if client_name not in all_accounts_data:
        return None
    data = all_accounts_data[client_name]
    api_id = data.get("API_ID")
    api_hash = data.get("API_HASH")
    if not api_id or not api_hash:
        return None

    session_path = get_session_base_path(client_name)
    client = TelegramClient(session_path, api_id, api_hash)
    try:
        await asyncio.wait_for(client.connect(), timeout=10)
        if await asyncio.wait_for(client.is_user_authorized(), timeout=10):
            clients[client_name] = client
            if client_name not in registered_accounts:
                registered_accounts.add(client_name)
                save_state()
            return client
    except Exception:
        try:
            await client.disconnect()
        except Exception:
            pass
        return None

    user_id = message.from_user.id if message and message.from_user else None
    if message and user_id and is_admin_mode(user_id) and allow_qr:
        display_name = data.get("NAME", client_name)
        await message.answer(f"🔐 Нет сессии для <b>{display_name}</b>. Генерирую QR...", parse_mode=ParseMode.HTML)
        try:
            qr_login = await asyncio.wait_for(client.qr_login(), timeout=10)
            async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=8)) as session:
                async with session.get(f"https://api.qrserver.com/v1/create-qr-code/?size=300x300&data={qr_login.url}") as resp:
                    if resp.status == 200:
                        photo = types.BufferedInputFile(await resp.read(), filename="qr.png")
                        await message.answer_photo(photo, caption=f"📱 Вход в {display_name}.")
            try:
                await asyncio.wait_for(qr_login.wait(), timeout=60)
                clients[client_name] = client
                registered_accounts.add(client_name)
                save_state()
                return client
            except asyncio.TimeoutError:
                await message.answer("⏰ Время вышло.")
                await client.disconnect()
                return None
        except Exception as e:
            await message.answer(f"❌ Ошибка: {e}")
            try:
                await client.disconnect()
            except Exception:
                pass
            return None
    else:
        try:
            await client.disconnect()
        except Exception:
            pass
        return None

async def resolve_working_client(preferred_acc: str = None) -> str | None:
    available_accounts = [name for name in all_accounts_data.keys() if account_checks.get(name, 0) < SAFE_LIMIT]
    if not available_accounts:
        return None

    ordered = []
    if preferred_acc and preferred_acc in available_accounts:
        ordered.append(preferred_acc)
    for acc in available_accounts:
        if acc in registered_accounts and acc not in ordered:
            ordered.append(acc)
    for acc in available_accounts:
        if acc not in ordered:
            ordered.append(acc)

    for acc in ordered:
        client = await get_client(acc, message=None, allow_qr=False)
        if client is not None:
            return acc
    return None

async def check_username_via_tg(username: str, client_name: str) -> tuple[bool, str]:
    global account_checks
    if account_checks.get(client_name, 0) >= SAFE_LIMIT:
        return False, f"🚨 Лимит безопасности аккаунта {client_name} исчерпан."
    tg_client = clients.get(client_name)
    if not tg_client:
        return False, "🚨 Ошибка: аккаунт не подключен."
    if username.endswith('_bot'):
        return False, f"❌ @{username} — занят (бот)"
    try:
        await asyncio.wait_for(
            tg_client(functions.contacts.ResolveUsernameRequest(username=username)),
            timeout=10
        )
        account_checks[client_name] += 1; save_state(); return False, f"❌ @{username} — занят"
    except asyncio.TimeoutError:
        return False, f"⏳ Таймаут проверки @{username}"
    except UsernameNotOccupiedError:
        account_checks[client_name] += 1; save_state(); return True, f"✅ @{username} — СВОБОДЕН"
    except UsernamePurchaseAvailableError:
        account_checks[client_name] += 1; save_state(); return False, f"💎 @{username} — Fragment"
    except UsernameInvalidError:
        account_checks[client_name] += 1; save_state(); return False, f"❌ @{username} — занят"
    except FloodWaitError as e:
        return False, f"🚨 FloodWait! {e.seconds} сек."
    except Exception as e:
        return False, f"🚨 Ошибка ({type(e).__name__})"

async def check_pet_status(username: str) -> str:
    clean = username.lower().lstrip("@").strip()
    acc_name = await resolve_working_client(None)
    if not acc_name:
        return "⏳ Нет активных сессий для проверки"
    tg_client = clients.get(acc_name)
    if not tg_client:
        return "⏳ Аккаунт не подключен"
    try:
        await asyncio.wait_for(
            tg_client(functions.contacts.ResolveUsernameRequest(username=clean)),
            timeout=10
        )
        return "🔴 Занят"
    except UsernameNotOccupiedError:
        return "🟢 Свободен"
    except UsernamePurchaseAvailableError:
        return "💎 На Fragment"
    except FloodWaitError as e:
        return f"⏳ FloodWait ({e.seconds}s)"
    except Exception:
        return "⚪️ Нет данных"

async def run_generation_for_user(message: types.Message, count_to_request: int, length_mode: str, with_digits: bool):
    user_id = message.from_user.id
    finished_with_reply = False
    try:
        preferred = user_selected_app.get(user_id)
        client_name = await resolve_working_client(preferred)

        if not client_name:
            if is_admin_mode(user_id):
                fallback_acc = preferred if preferred in all_accounts_data else next(iter(all_accounts_data.keys()), None)
                if fallback_acc and await get_client(fallback_acc, message=message, allow_qr=True):
                    client_name = fallback_acc
                else:
                    await message.answer("❌ Нет авторизованных аккаунтов.", reply_markup=get_main_keyboard(user_id))
                    finished_with_reply = True
                    return
            else:
                await message.answer("Данный сервис не доступен, пожалуйста подождите", reply_markup=get_main_keyboard(user_id))
                finished_with_reply = True
                return

        user_selected_app[user_id] = client_name
        names = generate_nick_batch(count_to_request, length_mode, with_digits, is_admin_mode(user_id), is_vip(user_id))
        status_msg = await message.answer(f"🔍 Проверяю {len(names)} ников...")
        free_results, all_results = [], []
        last_edit = 0.0

        for i, name in enumerate(names):
            if account_checks.get(client_name, 0) >= SAFE_LIMIT or client_name not in clients:
                next_acc = await resolve_working_client(None)
                if next_acc:
                    client_name = next_acc
                    user_selected_app[user_id] = client_name
                else:
                    all_results.append("⛔️ Достигнут лимит проверок на всех аккаунтах.")
                    break

            is_free, res_text = await check_username_via_tg(name, client_name)
            if "FloodWait" in res_text or "не подключен" in res_text:
                next_acc = await resolve_working_client(None)
                if next_acc and next_acc != client_name:
                    client_name = next_acc
                    user_selected_app[user_id] = client_name
                    is_free, res_text = await check_username_via_tg(name, client_name)
                if "FloodWait" in res_text:
                    all_results.append(res_text)
                    break

            all_results.append(res_text)
            if is_free:
                free_results.append(res_text)

            now_ts = asyncio.get_running_loop().time()
            if now_ts - last_edit >= 1.5 or i == len(names) - 1:
                last_edit = now_ts
                try:
                    await status_msg.edit_text(f"🔍 Проверяю {i+1}/{len(names)}: @{name}\n✅ Свободных: {len(free_results)}")
                except Exception:
                    pass
            await asyncio.sleep(0.8)

        try:
            await status_msg.delete()
        except Exception:
            pass

        if is_admin_mode(user_id):
            final_msg = f"📊 <b>Найдено {len(free_results)} свободных:</b>\n\n"
            if not free_results:
                final_msg += "Свободных ников не найдено.\n\n"
            else:
                for res in free_results:
                    nick = res.split("@")[1].split(" ")[0]
                    score, details = await evaluate_username(nick)
                    gram_price = estimate_gram_price(nick, score)
                    final_msg += f"⭐ <b>@{nick}</b> — Оценка: {score}/10 (~{gram_price} GRAM)\n<i>{details}</i>\n\n"
            final_msg += "\n📋 <b>Лог:</b>\n" + "\n".join(all_results)
            for j in range(0, len(final_msg), 4000):
                try:
                    await message.answer(final_msg[j:j+4000], parse_mode=ParseMode.HTML, reply_markup=get_main_keyboard(user_id))
                except Exception:
                    await message.answer(final_msg[j:j+4000], reply_markup=get_main_keyboard(user_id))
        else:
            final_msg = "🎲 <b>Результаты генерации:</b>\n\n"
            if not free_results:
                final_msg += "К сожалению, свободных ников не найдено."
            else:
                for res in free_results:
                    nick = res.split("@")[1].split(" ")[0]
                    score, _ = await evaluate_username(nick)
                    gram_price = estimate_gram_price(nick, score)
                    final_msg += f"👤 <b>@{nick}</b>\n📈 Ценность: <b>{score}/10</b> (~{gram_price} GRAM)\n\n"
            for j in range(0, len(final_msg), 4000):
                await message.answer(final_msg[j:j+4000], parse_mode=ParseMode.HTML, reply_markup=get_main_keyboard(user_id))
        finished_with_reply = True
    except Exception as e:
        print(f"[GEN ERROR] {type(e).__name__}: {e}")
        try:
            await message.answer("Данный сервис не доступен, пожалуйста подождите", reply_markup=get_main_keyboard(user_id))
            finished_with_reply = True
        except Exception:
            pass
    finally:
        if not finished_with_reply:
            try:
                await message.answer("Данный сервис не доступен, пожалуйста подождите", reply_markup=get_main_keyboard(user_id))
            except Exception:
                pass

@dp.message(Command("start"))
async def start(m: types.Message, state: FSMContext):
    if is_banned(m.from_user.id): return
    await state.clear()
    user_id = m.from_user.id
    is_new = user_id not in all_users
    if is_new: all_users.add(user_id); save_state()

    args = m.text.split()
    if len(args) > 1 and args[1].startswith("ref_") and user_id not in referred_by:
        try:
            ref_id = int(args[1].replace("ref_", ""))
        except ValueError:
            ref_id = None
        if ref_id and ref_id != user_id and (is_new or user_id in ADMIN_IDS):
            referred_by[user_id] = ref_id
            pending_referrals[user_id] = ref_id
            save_state()
            try:
                await bot.send_message(
                    ref_id,
                    "🎉 <b>Твой друг перешёл по ссылке!</b>\n\nЗапросы засчитаются, когда он потратит свой дневной лимит.",
                    parse_mode=ParseMode.HTML
                )
            except Exception:
                pass

    if not await check_subscriptions(user_id):
        return await m.answer("👋 <b>Добро пожаловать в Spookyelite!</b>\n\nПодпишись на каналы:", reply_markup=get_sub_keyboard(), parse_mode=ParseMode.HTML)

    text = MESSAGES.get("1", "👋 Привет!")
    photo = MESSAGES_PHOTOS.get("1")
    if photo: await m.answer_photo(photo, caption=text, reply_markup=get_main_keyboard(user_id), parse_mode=ParseMode.HTML)
    else: await m.answer(text, reply_markup=get_main_keyboard(user_id), parse_mode=ParseMode.HTML)

@dp.callback_query(F.data == "check_sub")
async def check_sub_callback(callback: types.CallbackQuery):
    if is_banned(callback.from_user.id): return
    user_id = callback.from_user.id
    if not await check_subscriptions(user_id): return await callback.answer("❌ Ты подписался не на все каналы!", show_alert=True)
    await callback.message.delete()
    await callback.message.answer("✅ <b>Подписка подтверждена!</b>", reply_markup=get_main_keyboard(user_id), parse_mode=ParseMode.HTML)
    await callback.answer()

# --- ГЛАВНЫЕ КНОПКИ ---

@dp.message(F.text == "🚀 Сгенерировать")
async def generate_menu(m: types.Message, state: FSMContext):
    if is_banned(m.from_user.id): return
    await state.clear()
    await m.answer("Выбери длину ников для генерации:", reply_markup=get_generate_keyboard(m.from_user.id))

@dp.message(F.text == "🐾 Питомец @user")
async def pet_menu(m: types.Message, state: FSMContext):
    if is_banned(m.from_user.id): return
    await state.clear()
    user_id = m.from_user.id
    pet = user_pets.get(user_id)
    if not pet:
        await m.answer(
            "🐾 <b>Питомец @user</b>\n\nУ тебя пока нет питомца-юзернейма.\nНажми кнопку ниже, чтобы завести его и следить за статусом.",
            parse_mode=ParseMode.HTML,
            reply_markup=get_pet_keyboard(False)
        )
        return
    status_str = await check_pet_status(pet)
    await m.answer(
        f"🐾 <b>Твой питомец:</b> <code>@{pet}</code>\n📡 <b>Статус:</b> {status_str}",
        parse_mode=ParseMode.HTML,
        reply_markup=get_pet_keyboard(True)
    )

@dp.callback_query(F.data == "pet_set")
async def pet_set_cb(callback: types.CallbackQuery, state: FSMContext):
    if is_banned(callback.from_user.id): return
    await callback.message.answer("🐾 Напиши юзернейм питомца (от 5 символов, например: <code>@mypetnick</code> или /cancel):", parse_mode=ParseMode.HTML)
    await state.set_state(PetState.waiting_for_pet_username)
    await callback.answer()

@dp.message(PetState.waiting_for_pet_username, F.text)
async def pet_save_username(m: types.Message, state: FSMContext):
    if is_banned(m.from_user.id): return
    if m.text in MAIN_MENU_BUTTONS:
        await state.clear()
        return
    if m.text.strip() == "/cancel":
        await state.clear()
        return await m.answer("Отменено.", reply_markup=get_main_keyboard(m.from_user.id))
    clean = re.sub(r'[^a-zA-Z0-9_]', '', m.text.strip().lstrip("@").lower())
    if len(clean) < 5:
        return await m.answer("⚠️ Юзернейм питомца должен быть не короче 5 символов.")
    user_pets[m.from_user.id] = clean
    save_state()
    await state.clear()
    status_str = await check_pet_status(clean)
    await m.answer(
        f"✅ Питомец <code>@{clean}</code> добавлен!\n📡 <b>Статус:</b> {status_str}",
        parse_mode=ParseMode.HTML,
        reply_markup=get_pet_keyboard(True)
    )

@dp.callback_query(F.data == "pet_check")
async def pet_check_cb(callback: types.CallbackQuery):
    if is_banned(callback.from_user.id): return
    pet = user_pets.get(callback.from_user.id)
    if not pet:
        return await callback.answer("Сначала заведи питомца!", show_alert=True)
    status_str = await check_pet_status(pet)
    try:
        await callback.message.edit_text(
            f"🐾 <b>Твой питомец:</b> <code>@{pet}</code>\n📡 <b>Статус:</b> {status_str}",
            parse_mode=ParseMode.HTML,
            reply_markup=get_pet_keyboard(True)
        )
    except Exception:
        pass
    await callback.answer("Обновлено!")

@dp.callback_query(F.data == "pet_release")
async def pet_release_cb(callback: types.CallbackQuery):
    if is_banned(callback.from_user.id): return
    user_pets.pop(callback.from_user.id, None)
    save_state()
    await callback.message.edit_text(
        "🐾 Питомец отпущен.",
        reply_markup=get_pet_keyboard(False)
    )
    await callback.answer()

@dp.message(F.text == "👤 Профиль")
async def profile_menu(m: types.Message, state: FSMContext):
    if is_banned(m.from_user.id):
        return

    await state.clear()

    user_id = m.from_user.id
    left = get_requests_left(user_id)
    limit = get_daily_limit(user_id)
    used = get_daily_usage(user_id)

    if is_admin_mode(user_id):
        status = "🛠 Администратор"
    elif is_vip(user_id):
        status = "👑 VIP"
    elif user_id in user_premium:
        status = "💎 Premium"
    else:
        status = "🆓 Обычный пользователь"

    def safe_count(data_dict, u_id):
        val = data_dict.get(u_id, 0)
        if isinstance(val, int):
            return val
        return len(val)

    lvl1_count = safe_count(user_referrals, user_id)
    lvl2_count = safe_count(user_referrals_lvl2, user_id)

    earned_data = user_referral_stats.get(user_id, {})
    if isinstance(earned_data, int):
        earned = earned_data
    else:
        earned = earned_data.get("earned", 0)

    builder = InlineKeyboardBuilder()
    builder.button(text="🎁 Ввести промокод", callback_data="enter_promo")
    builder.adjust(1)

    left_text = "∞" if left == -1 else str(left)
    limit_text = "∞" if is_admin_mode(user_id) else str(limit)

    header = MESSAGES.get("4", "👤 <b>ТВОЙ ПРОФИЛЬ</b>")
    profile_text = (
        f"{header}\n"
        f"────────────────────────\n"
        f"🆔 <b>ID:</b> <code>{user_id}</code>\n"
        f"💎 <b>Статус:</b> {status}\n"
        f"📊 <b>Запросов осталось:</b> <code>{left_text}</code>\n"
        f"📈 <b>Использовано за период:</b> <code>{used}</code>\n"
        f"🎯 <b>Дневной лимит:</b> <code>{limit_text}</code>\n"
        f"────────────────────────\n"
        f"🎁 <b>РЕФЕРАЛЫ</b>\n"
        f"• <b>1 уровень:</b> <code>{lvl1_count}</code>\n"
        f"• <b>2 уровень:</b> <code>{lvl2_count}</code>\n"
        f"• <b>Заработано запросов:</b> <code>{earned}</code>"
    )

    photo = MESSAGES_PHOTOS.get("4")
    if photo:
        await m.answer_photo(photo, caption=profile_text[:1024], parse_mode=ParseMode.HTML, reply_markup=builder.as_markup())
    else:
        await m.answer(
            profile_text,
            parse_mode=ParseMode.HTML,
            reply_markup=builder.as_markup()
        )

@dp.message(F.text == "🎁 Рефералы")
async def referrals_menu(m: types.Message, state: FSMContext):
    if is_banned(m.from_user.id): return
    await state.clear()
    ref_link = f"https://t.me/{(await bot.get_me()).username}?start=ref_{m.from_user.id}"
    header = MESSAGES.get("5", "🎁 <b>Реферальная система</b>")
    text = (
        f"{header}\n"
        f"────────────────────────\n"
        f"Приглашай друзей и получай запросы за активность и покупки:\n\n"
        f"• <b>1 уровень</b> — <b>+3 запроса</b> за вход друга и <b>+5 запросов</b> за покупку\n"
        f"• <b>2 уровень</b> — <b>+2 запроса</b> за покупку\n"
        f"• <b>Друг</b> получает <b>+2 запроса</b> при зачёте реферала\n\n"
        f"<i>Реферал засчитывается после траты дневного лимита.</i>\n\n"
        f"🔗 <b>Твоя ссылка:</b>\n<code>{ref_link}</code>"
    )
    photo = MESSAGES_PHOTOS.get("5")
    if photo:
        await m.answer_photo(photo, caption=text[:1024], parse_mode=ParseMode.HTML, reply_markup=get_main_keyboard(m.from_user.id))
    else:
        await m.answer(text, parse_mode=ParseMode.HTML, reply_markup=get_main_keyboard(m.from_user.id))

@dp.message(F.text == "📸 TikTok Задания")
async def tiktok_menu(m: types.Message, state: FSMContext):
    if is_banned(m.from_user.id): return
    text = (
        "📸 <b>Задания в TikTok</b>\n\n"
        "🎯 <b>Задание 1 — писать под видео</b>\n"
        "Найди подходящее видео про Telegram, ники или генераторы и оставь уместный комментарий.\n"
        "<code>Генерировал тут @spookyelitebot</code>\n"
        "<code>Для подбора юзернеймов можно попробовать @spookyelitebot</code>\n\n"
        "💬 <b>Задание 2 — отвечать на комментарии</b>\n"
        "Отвечай на комментарии пользователей, если разговор действительно подходит по теме. Не отправляй одинаковые ответы массово и не засоряй обсуждения.\n"
        "<code>Нашёл крутой юз тут @spookyelitebot</code>\n"
        "<code>Я для поиска юзернеймов использую @spookyelitebot</code>\n"
        "<i>Можешь написать свой вариант — главное, чтобы ответ подходил к обсуждению.</i>\n\n"
        "📋 <b>Как найти видео:</b>\n"
        "1️⃣ Открой TikTok и нажми поиск.\n"
        "2️⃣ Попробуй запросы:\n"
        "<code>Генератор юзернеймов</code>\n"
        "<code>Генератор username tg</code>\n"
        "3️⃣ Выбирай подходящие видео и участвуй в обсуждении по теме.\n\n"
        "💰 <b>Расценка:</b>\n"
        "<b>1 подтверждённый комментарий = 1 запрос</b>\n"
        "<b>10 подтверждённых комментариев = 10 запросов</b>\n\n"
        "⚠️ <b>Условия:</b>\n"
        "• Комментарии должны быть размещены по теме и не повторяться массово.\n"
        "• На скриншоте должны быть видны твой комментарий и контекст обсуждения.\n\n"
        "📸 <b>Как сдать:</b>\n"
        "Сделай скриншоты комментариев и отправь их сюда.\n\n"
        "⏳ <b>Проверка:</b> от 1 часа до 24 часов."
    )
    await m.answer(text, parse_mode=ParseMode.HTML, reply_markup=get_main_keyboard(m.from_user.id))
    await state.set_state(ScreenshotState.waiting_for_screenshot)

@dp.message(ScreenshotState.waiting_for_screenshot, Command("cancel"))
async def tiktok_cancel(m: types.Message, state: FSMContext):
    if is_banned(m.from_user.id): return
    await state.clear()
    await m.answer("Отменено.", reply_markup=get_main_keyboard(m.from_user.id))

@dp.message(F.text == "⚡ Купить запросы")
async def buy_requests_msg(m: types.Message, state: FSMContext):
    if is_banned(m.from_user.id): return
    await state.clear()
    await m.answer("⚡ <b>Пополнение запросов</b>", reply_markup=get_topup_keyboard(), parse_mode=ParseMode.HTML)

@dp.message(F.text == "💎 Донат")
async def donate_menu(m: types.Message, state: FSMContext):
    if is_banned(m.from_user.id): return
    await state.clear()
    builder = InlineKeyboardBuilder()
    builder.button(text="✅ Купить Premium — 30 ⭐", callback_data="buy_premium")
    builder.button(text="👑 Купить VIP — 50 ⭐", callback_data="buy_vip")
    builder.adjust(1)
    await m.answer("💎 <b>Донат и Подписки</b>\n\nPremium (30⭐): 15 запросов + 5 букв.\nVIP (50⭐): 20 запросов + удача.", parse_mode=ParseMode.HTML, reply_markup=builder.as_markup())

@dp.message(F.text == "⚖️ Оценка")
async def eval_menu(m: types.Message, state: FSMContext):
    if is_banned(m.from_user.id): return
    await state.clear()
    await m.answer(MESSAGES.get("2", "Напиши ник (от 5 символов) для оценки."), parse_mode=ParseMode.HTML)
    await state.set_state(EvalState.waiting_for_username)

@dp.callback_query(F.data == "eval_again")
async def eval_again_callback(callback: types.CallbackQuery, state: FSMContext):
    if is_banned(callback.from_user.id): return
    await callback.message.answer(MESSAGES.get("2", "Напиши ник (от 5 символов) для оценки."), parse_mode=ParseMode.HTML)
    await state.set_state(EvalState.waiting_for_username)
    await callback.answer()

# --- ОСТАЛЬНЫЕ ХЕНДЛЕРЫ ---

@dp.message(EvalState.waiting_for_username, F.text)
async def eval_process(m: types.Message, state: FSMContext):
    if is_banned(m.from_user.id): return
    if m.text in MAIN_MENU_BUTTONS:
        return await state.clear()
    if m.text.strip() == "/cancel":
        await state.clear()
        return await m.answer("Отменено.", reply_markup=get_main_keyboard(m.from_user.id))

    clean_nick = m.text.strip().lstrip("@")
    if len(clean_nick) < 5:
        return await m.answer(
            "⚠️ Ник должен содержать минимум 5 символов. Напиши другой юзернейм (или /cancel):",
            reply_markup=get_main_keyboard(m.from_user.id)
        )

    score, details = await evaluate_username(clean_nick)
    gram_price = estimate_gram_price(clean_nick, score)
    fragment_info = await search_fragment_similar(clean_nick)
    caption = (
        f"⚖️ <b>Оценка @{clean_nick}: {score}/10</b>\n"
        f"💰 Примерная цена: <b>~{gram_price} GRAM</b>\n\n"
        f"{details}{fragment_info}"
    )

    card_bytes = build_eval_card_image(clean_nick, score, gram_price)
    if card_bytes:
        photo = BufferedInputFile(card_bytes, filename=f"{clean_nick}_eval.png")
        await m.answer_photo(
            photo,
            caption=caption[:1024],
            parse_mode=ParseMode.HTML,
            reply_markup=get_eval_again_keyboard()
        )
    else:
        await m.answer(
            caption,
            parse_mode=ParseMode.HTML,
            reply_markup=get_eval_again_keyboard()
        )
    await state.clear()

@dp.callback_query(F.data.startswith("len_"))
async def set_length_callback(callback: types.CallbackQuery):
    if is_banned(callback.from_user.id): return
    length_mode = callback.data; user_id = callback.from_user.id
    if length_mode == "len_5" and not is_premium(user_id): return await callback.answer("🔒 Нужен Premium для 5 букв!", show_alert=True)
    TEMP_DIGITS_CHOICE[user_id] = length_mode
    await callback.message.edit_text(f"📏 Выбрана длина: <b>{length_mode.replace('len_', '').replace('_', '-')} букв</b>\n\nГенерировать с цифрами или без?", reply_markup=get_digits_keyboard(), parse_mode=ParseMode.HTML)
    await callback.answer()

@dp.callback_query(F.data.startswith("choose_digits_"))
async def choose_digits_callback(callback: types.CallbackQuery):
    if is_banned(callback.from_user.id): return
    user_id = callback.from_user.id
    with_digits = (callback.data.replace("choose_digits_", "") == "yes")
    user_with_digits[user_id] = with_digits
    length_mode = TEMP_DIGITS_CHOICE.get(user_id, "len_6_7")
    user_length_mode[user_id] = length_mode
    left = get_requests_left(user_id)
    await callback.message.edit_text(f"📏 Длина: <b>{length_mode.replace('len_', '').replace('_', '-')} букв</b>\n🔢 Режим: <b>{'С цифрами' if with_digits else 'Без цифр'}</b>\n📊 Осталось запросов: {left if left != -1 else '∞'}\n\nВыбери количество ников:", reply_markup=get_count_inline_keyboard(), parse_mode=ParseMode.HTML)
    await callback.answer()

@dp.callback_query(F.data.startswith("set_count_"))
async def set_count_callback(callback: types.CallbackQuery, state: FSMContext):
    if is_banned(callback.from_user.id): return
    user_id = callback.from_user.id; val = callback.data.replace("set_count_", "")
    if val == "custom":
        await callback.message.answer("✏️ Напиши, сколько ников сгенерировать (число):", reply_markup=types.ReplyKeyboardRemove())
        return await state.set_state(CountState.waiting_for_count)
    req = int(val); left = get_requests_left(user_id)
    if left != -1 and req > left:
        builder = InlineKeyboardBuilder(); builder.button(text="⚡ Докупить запросы", callback_data="topup_menu")
        return await callback.message.answer(f"⛔️ <b>Недостаточно запросов.</b>\n\nТы запросил <b>{req}</b>, а осталось <b>{left}</b>.", reply_markup=builder.as_markup(), parse_mode=ParseMode.HTML)
    length_mode = user_length_mode.get(user_id, "len_6_7"); wd = user_with_digits.get(user_id, False)
    consume_requests(user_id, req)
    await callback.message.edit_text(f"✅ Запускаю генерацию {req} ников...")
    await callback.answer()
    await run_generation_for_user(callback.message, req, length_mode, wd)

@dp.message(CountState.waiting_for_count)
async def handle_count_input(m: types.Message, state: FSMContext):
    if is_banned(m.from_user.id): return
    user_id = m.from_user.id
    if not m.text.isdigit(): return await m.answer("⚠️ Напиши число.")
    req = int(m.text); left = get_requests_left(user_id)
    if left != -1 and req > left:
        await m.answer("⛔️ Недостаточно запросов.", reply_markup=get_main_keyboard(user_id)); return await state.clear()
    length_mode = user_length_mode.get(user_id, "len_6_7"); wd = user_with_digits.get(user_id, False)
    await state.clear(); consume_requests(user_id, req)
    await m.answer(f"✅ Запускаю генерацию {req} ников...", reply_markup=get_main_keyboard(user_id))
    await run_generation_for_user(m, req, length_mode, wd)

@dp.callback_query(F.data == "enter_promo")
async def enter_promo_cb(callback: types.CallbackQuery, state: FSMContext):
    if is_banned(callback.from_user.id): return
    await callback.message.answer("🎁 Введи промокод (или /cancel):")
    await state.set_state(PromoActivateState.waiting_for_code)
    await callback.answer()

async def process_tiktok_group(user_id: int, message: types.Message, state: FSMContext):
    data = tiktok_media_groups.pop(user_id, None)
    if not data: return
    user_link = f"@{message.from_user.username}" if message.from_user.username else f"<a href='tg://user?id={user_id}'>Пользователь</a>"
    builder_ls = InlineKeyboardBuilder(); builder_ls.button(text="✏️ Задать количество запросов", callback_data=f"setreq_{user_id}")
    for admin_id in ADMIN_IDS:
        try:
            await bot.send_message(admin_id, f"📥 <b>Заявка от</b> {user_link} (ID: <code>{user_id}</code>)\n\nСначала задай количество, потом жми Разрешить в канале.", reply_markup=builder_ls.as_markup(), parse_mode=ParseMode.HTML)
            media_group = [InputMediaPhoto(media=m.photo[-1].file_id) for m in data["messages"] if m.photo]
            if media_group: await bot.send_media_group(admin_id, media=media_group)
        except: pass
    builder_ch = InlineKeyboardBuilder()
    builder_ch.button(text="✅ Разрешить", callback_data=f"approve_tk_{user_id}")
    builder_ch.button(text="❌ Отклонить", callback_data=f"reject_tk_{user_id}")
    try:
        await bot.send_message(LOG_CHANNEL_ID, "Получена новая заявка", reply_markup=builder_ch.as_markup(), parse_mode=ParseMode.HTML)
    except: pass
    await state.clear()
    await message.answer("✅ <b>Все скрины получены!</b> Ожидайте проверки.", reply_markup=get_main_keyboard(user_id), parse_mode=ParseMode.HTML)

@dp.message(ScreenshotState.waiting_for_screenshot, F.photo | F.document)
async def handle_screenshot(m: types.Message, state: FSMContext):
    if is_banned(m.from_user.id): return
    user_id = m.from_user.id
    stats["total_tiktok_requests"] += 1; save_state()
    if user_id not in tiktok_media_groups: tiktok_media_groups[user_id] = {"messages": [], "task": None}
    tiktok_media_groups[user_id]["messages"].append(m)
    if tiktok_media_groups[user_id]["task"]: tiktok_media_groups[user_id]["task"].cancel()
    loop = asyncio.get_running_loop()
    tiktok_media_groups[user_id]["task"] = loop.call_later(3, lambda: asyncio.create_task(process_tiktok_group(user_id, m, state)))

@dp.callback_query(F.data.startswith("setreq_"))
async def setreq_start(callback: types.CallbackQuery, state: FSMContext):
    if not is_admin(callback.from_user.id): return
    user_id = int(callback.data.split("_")[1])
    admin_id = callback.from_user.id
    pending_tiktok_approve[admin_id] = {"target_user": user_id, "apply_immediately": False}
    pm_state = FSMContext(storage=dp.storage, key=StorageKey(bot_id=bot.id, chat_id=admin_id, user_id=admin_id))
    await pm_state.update_data(target_user=user_id, apply_immediately=False)
    await pm_state.set_state(TikTokApproveState.waiting_for_req_amount)
    await callback.message.answer(f"Сколько запросов выдать юзеру <code>{user_id}</code>?", parse_mode=ParseMode.HTML)
    await callback.answer()

async def _apply_tiktok_amount(m: types.Message, state: FSMContext, target_user: int, amount: int, apply_now: bool):
    user_requests_for_tiktok[target_user] = amount
    if apply_now:
        user_extra_requests[target_user] = user_extra_requests.get(target_user, 0) + amount
        stats["total_requests_issued"] += amount
        save_state()
        await m.answer(f"✅ Выдано <b>{amount}</b> запросов юзеру <code>{target_user}</code>.", parse_mode=ParseMode.HTML)
        try:
            await bot.send_message(target_user, f"🎉 <b>Заявка одобрена!</b>\n\nТебе начислено <b>+{amount} запросов</b>.", parse_mode=ParseMode.HTML)
        except:
            pass
    else:
        await m.answer(f"✅ Сохранено. Юзеру <code>{target_user}</code> будет выдано <b>{amount}</b> запросов.", parse_mode=ParseMode.HTML)
    pending_tiktok_approve.pop(m.from_user.id, None)
    await state.clear()

@dp.message(TikTokApproveState.waiting_for_req_amount)
async def setreq_amount(m: types.Message, state: FSMContext):
    if not is_admin(m.from_user.id): return
    if not m.text or not m.text.strip().isdigit():
        return await m.answer("Введи число.")
    data = await state.get_data()
    fallback = pending_tiktok_approve.get(m.from_user.id, {})
    target_user = data.get("target_user") or fallback.get("target_user")
    if not target_user:
        await state.clear()
        return
    apply_now = data.get("apply_immediately", fallback.get("apply_immediately", True))
    await _apply_tiktok_amount(m, state, int(target_user), int(m.text.strip()), apply_now)

@dp.message(F.chat.type == "private", F.text.regexp(r"^\d+$"))
async def setreq_amount_fallback(m: types.Message, state: FSMContext):
    admin_id = m.from_user.id
    if not is_admin(admin_id) or admin_id not in pending_tiktok_approve:
        return
    info = pending_tiktok_approve[admin_id]
    await _apply_tiktok_amount(m, state, int(info["target_user"]), int(m.text.strip()), info.get("apply_immediately", True))

@dp.callback_query(F.data.startswith("approve_tk_"))
async def approve_tk(callback: types.CallbackQuery):
    if not is_admin(callback.from_user.id): return
    user_id = int(callback.data.split("_")[2])
    admin_id = callback.from_user.id
    await callback.message.edit_text("Заявка одобрена")
    try:
        pm_state = FSMContext(storage=dp.storage, key=StorageKey(bot_id=bot.id, chat_id=admin_id, user_id=admin_id))
        await pm_state.update_data(target_user=user_id, apply_immediately=True)
        await pm_state.set_state(TikTokApproveState.waiting_for_req_amount)
        pending_tiktok_approve[admin_id] = {"target_user": user_id, "apply_immediately": True}
        await bot.send_message(
            admin_id,
            f"✏️ Сколько запросов дать пользователю <code>{user_id}</code>?",
            parse_mode=ParseMode.HTML
        )
    except Exception:
        amount = user_requests_for_tiktok.get(user_id, 5)
        user_extra_requests[user_id] = user_extra_requests.get(user_id, 0) + amount
        stats["total_requests_issued"] += amount; save_state()
        try: await bot.send_message(user_id, f"🎉 <b>Заявка одобрена!</b>\n\nТебе начислено <b>+{amount} запросов</b>.", parse_mode=ParseMode.HTML)
        except: pass
    await callback.answer("Одобрено!")

@dp.callback_query(F.data.startswith("reject_tk_"))
async def reject_tk(callback: types.CallbackQuery):
    if not is_admin(callback.from_user.id): return
    user_id = int(callback.data.split("_")[2])
    await callback.message.edit_text("Заявка отклонена")
    try: await bot.send_message(user_id, "❌ <b>Заявка отклонена.</b>", parse_mode=ParseMode.HTML)
    except: pass
    await callback.answer("Отклонено!")

async def process_referral_purchase(user_id: int):
    if user_id not in referred_by: return
    lvl1_id = referred_by[user_id]
    user_extra_requests[lvl1_id] = user_extra_requests.get(lvl1_id, 0) + 5
    if lvl1_id not in user_referral_stats or not isinstance(user_referral_stats[lvl1_id], dict):
        user_referral_stats[lvl1_id] = {"earned": 0}
    user_referral_stats[lvl1_id]["earned"] = user_referral_stats[lvl1_id].get("earned", 0) + 5

    if lvl1_id in referred_by:
        lvl2_id = referred_by[lvl1_id]
        user_extra_requests[lvl2_id] = user_extra_requests.get(lvl2_id, 0) + 2
        if lvl2_id not in user_referral_stats or not isinstance(user_referral_stats[lvl2_id], dict):
            user_referral_stats[lvl2_id] = {"earned": 0}
        user_referral_stats[lvl2_id]["earned"] = user_referral_stats[lvl2_id].get("earned", 0) + 2

@dp.callback_query(F.data == "buy_premium")
async def buy_premium(callback: types.CallbackQuery):
    await bot.send_invoice(chat_id=callback.message.chat.id, title="💎 Premium", description="15 запросов в день", payload="premium_purchase", provider_token="", currency="XTR", prices=[LabeledPrice(label="Premium", amount=30)], start_parameter="premium")
    await callback.answer()

@dp.callback_query(F.data == "buy_vip")
async def buy_vip(callback: types.CallbackQuery):
    await bot.send_invoice(chat_id=callback.message.chat.id, title="👑 VIP", description="20 запросов + удача", payload="vip_purchase", provider_token="", currency="XTR", prices=[LabeledPrice(label="VIP", amount=50)], start_parameter="vip")
    await callback.answer()

@dp.pre_checkout_query()
async def process_pre_checkout(pre_checkout_q: types.PreCheckoutQuery): await pre_checkout_q.answer(ok=True)

@dp.message(F.successful_payment)
async def process_successful_payment(message: types.Message):
    if is_banned(message.from_user.id): return
    payload = message.successful_payment.invoice_payload; user_id = message.from_user.id
    if "premium" in payload:
        user_premium.add(user_id); save_state()
        await process_referral_purchase(user_id)
        await message.answer("💎 Premium активирован! 15 запросов в день.", reply_markup=get_main_keyboard(user_id))
    elif "vip" in payload:
        user_vip.add(user_id); user_premium.add(user_id); save_state()
        await process_referral_purchase(user_id)
        await message.answer("👑 VIP активирован! 20 запросов и удача.", reply_markup=get_main_keyboard(user_id))
    elif payload.startswith("topup_"):
        try: requests = int(payload.replace("topup_", ""))
        except: requests = 0
        if requests > 0:
            user_extra_requests[user_id] = user_extra_requests.get(user_id, 0) + requests; save_state()
            await process_referral_purchase(user_id)
            await message.answer(f"⚡ Зачислено +{requests} запросов.", reply_markup=get_main_keyboard(user_id))

@dp.callback_query(F.data == "topup_menu")
async def topup_menu(callback: types.CallbackQuery):
    await callback.message.answer("⚡ Выбери пакет:", reply_markup=get_topup_keyboard()); await callback.answer()

@dp.callback_query(F.data.startswith("topup_buy_"))
async def topup_buy(callback: types.CallbackQuery):
    requests = int(callback.data.replace("topup_buy_", ""))
    await bot.send_invoice(chat_id=callback.message.chat.id, title=f"⚡ Пополнение ({requests})", description=f"{requests} запросов", payload=f"topup_{requests}", provider_token="", currency="XTR", prices=[LabeledPrice(label=f"{requests} запросов", amount=calc_stars_for_requests(requests))], start_parameter="topup")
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

@dp.message(Command("balance"))
async def balance_cmd(m: types.Message):
    if not is_admin(m.from_user.id): return
    try:
        balance = await bot.get_my_star_balance()
        await m.answer(f"⭐ <b>Баланс бота:</b> {balance.amount} звёзд", parse_mode=ParseMode.HTML)
    except Exception as e:
        await m.answer(f"❌ Ошибка получения баланса: {e}")

# --- АДМИН-ПАНЕЛЬ И ВХОД В АККАУНТЫ ---
@dp.message(F.text == "🛠 Админ-панель")
async def show_admin_panel(m: types.Message, state: FSMContext):
    if not is_admin_mode(m.from_user.id): return
    if state is not None:
        await state.clear()
    builder = InlineKeyboardBuilder()
    builder.button(text="⚙️ Приложение (аккаунты)", callback_data="adm_app")
    builder.button(text="📢 Рассылка", callback_data="adm_broadcast")
    builder.button(text="🚫 Бан / Разбан", callback_data="adm_ban_menu")
    builder.button(text="👤 Режим пользователя", callback_data="adm_user_mode")
    builder.button(text=f"🔮 Фейк-звёзды: {'Вкл' if m.from_user.id in admin_test_mode else 'Выкл'}", callback_data="adm_toggle_fake")
    builder.button(text="📊 Статистика", callback_data="adm_stats")
    builder.button(text="🎁 Создать промокод", callback_data="adm_create_promo")
    builder.button(text="📝 Редактор меню", callback_data="adm_msg_menu")
    builder.button(text="💾 Экспорт Base64 (с сессиями)", callback_data="adm_export_b64")
    builder.adjust(1)
    await m.answer("🛠 <b>Админ-панель</b>", reply_markup=builder.as_markup(), parse_mode=ParseMode.HTML)

@dp.callback_query(F.data == "adm_export_b64")
async def adm_export_b64(callback: types.CallbackQuery):
    if not is_admin_mode(callback.from_user.id): return await callback.answer()
    save_state()
    b64_str = export_state_b64()
    doc = BufferedInputFile(b64_str.encode("utf-8"), filename="bot_state_b64.txt")
    await callback.message.answer_document(
        doc,
        caption=f"💾 Актуальный <code>BOT_STATE_B64</code> (включая сессии: {', '.join(sorted(registered_accounts)) or 'нет'}).",
        parse_mode=ParseMode.HTML
    )
    await callback.answer()

@dp.callback_query(F.data == "adm_app")
async def adm_app(callback: types.CallbackQuery):
    if not is_admin_mode(callback.from_user.id): return await callback.answer()
    builder = InlineKeyboardBuilder()
    for name, data in all_accounts_data.items():
        left = SAFE_LIMIT - account_checks.get(name, 0)
        mark = "🟢" if (name in clients or name in registered_accounts) else "⚪️"
        builder.button(text=f"{mark} {name} ({left}/{SAFE_LIMIT})", callback_data=f"set_app_{name}")
        builder.button(text=f"🔑 По коду: {name}", callback_data=f"login_acc_{name}")
        builder.button(text=f"📷 QR: {name}", callback_data=f"qr_acc_{name}")
    builder.adjust(3)
    await callback.message.answer("Выбери аккаунт или способ входа (🟢 — зарегистрирован):", reply_markup=builder.as_markup())
    await callback.answer()

@dp.callback_query(F.data.startswith("set_app_"))
async def set_app_callback(callback: types.CallbackQuery):
    if not is_admin_mode(callback.from_user.id): return await callback.answer()
    app_name = callback.data.replace("set_app_", "")
    user_selected_app[callback.from_user.id] = app_name
    await callback.message.edit_text(f"✅ Выбран {app_name}")
    await callback.answer()

@dp.callback_query(F.data.startswith("qr_acc_"))
async def qr_acc_callback(callback: types.CallbackQuery):
    if not is_admin_mode(callback.from_user.id): return await callback.answer()
    acc_name = callback.data.replace("qr_acc_", "")
    await callback.answer()
    await get_client(acc_name, message=callback.message, allow_qr=True)

@dp.callback_query(F.data.startswith("login_acc_"))
async def login_acc_start(callback: types.CallbackQuery, state: FSMContext):
    if not is_admin_mode(callback.from_user.id): return await callback.answer()
    acc_name = callback.data.replace("login_acc_", "")
    data = all_accounts_data.get(acc_name)
    if not data or not data.get("API_ID") or not data.get("API_HASH"):
        return await callback.answer("Не заданы API_ID или API_HASH!", show_alert=True)

    session_path = get_session_base_path(acc_name)
    client = TelegramClient(session_path, data["API_ID"], data["API_HASH"])
    await client.connect()
    pending_login_clients[callback.from_user.id] = {"acc_name": acc_name, "client": client}

    default_phone = data.get("PHONE") or ""
    await state.set_state(LoginAccState.waiting_for_phone)
    await callback.message.answer(
        f"📱 Вход в <b>{acc_name}</b>.\n"
        f"Отправь номер телефона (например, <code>+79991234567</code>)"
        + (f"\nИли напиши <code>use</code>, чтобы взять номер из конфига: <code>{default_phone}</code>" if default_phone else ""),
        parse_mode=ParseMode.HTML
    )
    await callback.answer()

@dp.message(LoginAccState.waiting_for_phone)
async def login_acc_phone(m: types.Message, state: FSMContext):
    if not is_admin_mode(m.from_user.id): return
    if m.text.strip() == "/cancel":
        await state.clear()
        return await m.answer("Отменено.", reply_markup=get_main_keyboard(m.from_user.id))
    entry = pending_login_clients.get(m.from_user.id)
    if not entry:
        await state.clear()
        return
    phone = all_accounts_data[entry["acc_name"]].get("PHONE") if m.text.strip().lower() == "use" else m.text.strip()
    if not phone:
        return await m.answer("⚠️ Укажи номер телефона.")
    try:
        sent = await entry["client"].send_code_request(phone)
        entry["phone"] = phone
        entry["phone_code_hash"] = sent.phone_code_hash
        await state.set_state(LoginAccState.waiting_for_code)
        await m.answer("📩 Код отправлен в Telegram. Введи код (можно через пробел, например: <code>1 2 3 4 5</code>):", parse_mode=ParseMode.HTML)
    except Exception as e:
        await m.answer(f"❌ Ошибка отправки кода: <code>{e}</code>", parse_mode=ParseMode.HTML)

@dp.message(LoginAccState.waiting_for_code)
async def login_acc_code(m: types.Message, state: FSMContext):
    if not is_admin_mode(m.from_user.id): return
    if m.text.strip() == "/cancel":
        await state.clear()
        return await m.answer("Отменено.", reply_markup=get_main_keyboard(m.from_user.id))
    entry = pending_login_clients.get(m.from_user.id)
    if not entry:
        await state.clear()
        return
    code = m.text.strip().replace(" ", "").replace("-", "")
    try:
        await entry["client"].sign_in(
            phone=entry["phone"],
            code=code,
            phone_code_hash=entry["phone_code_hash"]
        )
        clients[entry["acc_name"]] = entry["client"]
        registered_accounts.add(entry["acc_name"])
        user_selected_app[m.from_user.id] = entry["acc_name"]
        save_state()
        pending_login_clients.pop(m.from_user.id, None)
        await state.clear()
        await m.answer(f"✅ Аккаунт <b>{entry['acc_name']}</b> авторизован и сохранён!", parse_mode=ParseMode.HTML, reply_markup=get_main_keyboard(m.from_user.id))
    except Exception as e:
        if "SessionPasswordNeededError" in type(e).__name__ or "password" in str(e).lower():
            await state.set_state(LoginAccState.waiting_for_password)
            await m.answer("🔐 Включён двухфакторный пароль (2FA). Введи пароль:")
        else:
            await m.answer(f"❌ Ошибка входа: <code>{e}</code>", parse_mode=ParseMode.HTML)

@dp.message(LoginAccState.waiting_for_password)
async def login_acc_password(m: types.Message, state: FSMContext):
    if not is_admin_mode(m.from_user.id): return
    entry = pending_login_clients.get(m.from_user.id)
    if not entry:
        await state.clear()
        return
    try:
        await entry["client"].sign_in(password=m.text)
        clients[entry["acc_name"]] = entry["client"]
        registered_accounts.add(entry["acc_name"])
        user_selected_app[m.from_user.id] = entry["acc_name"]
        save_state()
        pending_login_clients.pop(m.from_user.id, None)
        await state.clear()
        await m.answer(f"✅ Аккаунт <b>{entry['acc_name']}</b> авторизован (с 2FA)!", parse_mode=ParseMode.HTML, reply_markup=get_main_keyboard(m.from_user.id))
    except Exception as e:
        await m.answer(f"❌ Неверный пароль: <code>{e}</code>", parse_mode=ParseMode.HTML)

@dp.callback_query(F.data == "adm_create_promo")
async def adm_create_promo(callback: types.CallbackQuery, state: FSMContext):
    if not is_admin_mode(callback.from_user.id): return await callback.answer()
    await callback.message.answer("Введи название промокода:"); await state.set_state(PromoCreateState.waiting_for_code); await callback.answer()

@dp.message(PromoCreateState.waiting_for_code)
async def adm_promo_code(m: types.Message, state: FSMContext):
    if not is_admin_mode(m.from_user.id): return
    if m.text.strip() == "/cancel": await state.clear(); return await m.answer("Отменено.", reply_markup=get_main_keyboard(m.from_user.id))
    await state.update_data(code=m.text.strip().upper()); await m.answer("Сколько запросов дает?"); await state.set_state(PromoCreateState.waiting_for_requests)

@dp.message(PromoCreateState.waiting_for_requests)
async def adm_promo_req(m: types.Message, state: FSMContext):
    if not is_admin_mode(m.from_user.id): return
    if m.text.strip() == "/cancel": await state.clear(); return await m.answer("Отменено.", reply_markup=get_main_keyboard(m.from_user.id))
    if not m.text.isdigit(): return await m.answer("Число.")
    await state.update_data(req=int(m.text)); await m.answer("Сколько активаций?"); await state.set_state(PromoCreateState.waiting_for_activations)

@dp.message(PromoCreateState.waiting_for_activations)
async def adm_promo_act(m: types.Message, state: FSMContext):
    if not is_admin_mode(m.from_user.id): return
    if m.text.strip() == "/cancel": await state.clear(); return await m.answer("Отменено.", reply_markup=get_main_keyboard(m.from_user.id))
    if not m.text.isdigit(): return await m.answer("Число.")
    await state.update_data(act=int(m.text)); await m.answer("ID каналов через запятую (или skip):"); await state.set_state(PromoCreateState.waiting_for_channels)

@dp.message(PromoCreateState.waiting_for_channels)
async def adm_promo_channels(m: types.Message, state: FSMContext):
    if not is_admin_mode(m.from_user.id): return
    if m.text.strip() == "/cancel": await state.clear(); return await m.answer("Отменено.", reply_markup=get_main_keyboard(m.from_user.id))
    data = await state.get_data()
    channels = [] if m.text.lower() == "skip" else [int(c.strip()) for c in m.text.split(",")]
    PROMOCODES[data["code"]] = {"req": data["req"], "activations": data["act"], "used_by": [], "channels": channels}
    save_state(); await m.answer(f"✅ Промокод `{data['code']}` создан!", reply_markup=get_main_keyboard(m.from_user.id)); await state.clear()

@dp.message(PromoActivateState.waiting_for_code)
async def promo_enter(m: types.Message, state: FSMContext):
    if is_banned(m.from_user.id): return
    if m.text.strip() == "/cancel": await state.clear(); return await m.answer("Отменено.", reply_markup=get_main_keyboard(m.from_user.id))
    code = m.text.strip().upper(); promo = PROMOCODES.get(code)
    if not promo: await state.clear(); return await m.answer("❌ Промокод не найден.", reply_markup=get_main_keyboard(m.from_user.id))
    if m.from_user.id in promo.get("used_by", []): await state.clear(); return await m.answer("❌ Уже использован.", reply_markup=get_main_keyboard(m.from_user.id))
    if len(promo.get("used_by", [])) >= promo.get("activations", 0): await state.clear(); return await m.answer("❌ Лимит исчерпан.", reply_markup=get_main_keyboard(m.from_user.id))
    if promo.get("channels"):
        not_subbed = []
        for ch in promo["channels"]:
            try:
                member = await bot.get_chat_member(ch, m.from_user.id)
                if member.status in [ChatMemberStatus.LEFT, ChatMemberStatus.KICKED]: not_subbed.append(ch)
            except: not_subbed.append(ch)
        if not_subbed:
            builder = InlineKeyboardBuilder()
            for ch in not_subbed: builder.button(text="📢 Подписаться", url=f"https://t.me/{str(ch).replace('-100', '')}")
            builder.button(text="✅ Проверить", callback_data=f"check_promo_{code}")
            builder.button(text="⏭️ Пропустить", callback_data=f"skip_promo_{code}")
            builder.adjust(1); await m.answer("⚠️ Подпишись:", reply_markup=builder.as_markup()); await state.clear(); return
    promo.setdefault("used_by", []).append(m.from_user.id)
    user_extra_requests[m.from_user.id] = user_extra_requests.get(m.from_user.id, 0) + promo["req"]; save_state()
    await m.answer(f"🎉 Активирован! +{promo['req']} запросов.", reply_markup=get_main_keyboard(m.from_user.id)); await state.clear()

@dp.callback_query(F.data.startswith("check_promo_"))
async def promo_check(callback: types.CallbackQuery):
    code = callback.data.replace("check_promo_", ""); promo = PROMOCODES.get(code)
    if not promo: return await callback.answer("Ошибка", show_alert=True)
    not_subbed = []
    for ch in promo.get("channels", []):
        try:
            member = await bot.get_chat_member(ch, callback.from_user.id)
            if member.status in [ChatMemberStatus.LEFT, ChatMemberStatus.KICKED]: not_subbed.append(ch)
        except: not_subbed.append(ch)
    if not_subbed: return await callback.answer("❌ Не подписан!", show_alert=True)
    promo.setdefault("used_by", []).append(callback.from_user.id)
    user_extra_requests[callback.from_user.id] = user_extra_requests.get(callback.from_user.id, 0) + promo["req"]; save_state()
    await callback.message.edit_text(f"🎉 Активирован! +{promo['req']} запросов."); await callback.answer()

@dp.callback_query(F.data.startswith("skip_promo_"))
async def skip_promo(callback: types.CallbackQuery):
    code = callback.data.replace("skip_promo_", ""); promo = PROMOCODES.get(code)
    if not promo: return await callback.answer("Ошибка", show_alert=True)
    promo.setdefault("used_by", []).append(callback.from_user.id)
    user_extra_requests[callback.from_user.id] = user_extra_requests.get(callback.from_user.id, 0) + promo["req"]; save_state()
    await callback.message.edit_text(f"🎉 Активирован! +{promo['req']} запросов."); await callback.answer()

@dp.callback_query(F.data == "adm_msg_menu")
async def adm_msg_menu(callback: types.CallbackQuery):
    await callback.message.answer(
        "⚙️ <b>Редактор меню</b>\n\n"
        "/message 1 - Приветствие\n"
        "/message 2 - Оценка\n"
        "/message 3 - TikTok\n"
        "/message 4 - Профиль\n"
        "/message 5 - Рефералы",
        parse_mode=ParseMode.HTML
    )
    await callback.answer()

@dp.message(Command("message"))
async def edit_msg_choose(m: types.Message, state: FSMContext):
    if not is_admin_mode(m.from_user.id): return
    parts = m.text.split()
    if len(parts) != 2 or parts[1] not in ["1", "2", "3", "4", "5"]: return await m.answer("Пример: /message 1")
    await state.update_data(msg_key=parts[1]); await m.answer(f"Введи новый текст или отправь фото для меню {parts[1]}:"); await state.set_state(EditMsgState.waiting_for_text)

@dp.message(EditMsgState.waiting_for_text, F.text)
async def edit_msg_text(m: types.Message, state: FSMContext):
    data = await state.get_data(); MESSAGES[data["msg_key"]] = m.text; save_state()
    await m.answer("✅ Текст обновлен!", reply_markup=get_main_keyboard(m.from_user.id)); await state.clear()

@dp.message(EditMsgState.waiting_for_text, F.photo)
async def edit_msg_photo(m: types.Message, state: FSMContext):
    data = await state.get_data(); MESSAGES_PHOTOS[data["msg_key"]] = m.photo[-1].file_id; save_state()
    await m.answer("✅ Картинка обновлена!", reply_markup=get_main_keyboard(m.from_user.id)); await state.clear()

@dp.callback_query(F.data == "adm_ban_menu")
async def adm_ban_menu(callback: types.CallbackQuery):
    builder = InlineKeyboardBuilder(); builder.button(text="🚫 Забанить", callback_data="adm_ban_user"); builder.button(text="✅ Разбанить", callback_data="adm_unban_user"); builder.adjust(1)
    await callback.message.answer("Выбери действие:", reply_markup=builder.as_markup()); await callback.answer()

@dp.callback_query(F.data == "adm_ban_user")
async def adm_ban_start(callback: types.CallbackQuery, state: FSMContext):
    await callback.message.answer("Введи ID:"); await state.set_state(BanState.waiting_for_ban_id); await callback.answer()

@dp.message(BanState.waiting_for_ban_id)
async def adm_ban_process(m: types.Message, state: FSMContext):
    try:
        BANNED_USERS.add(int(m.text.strip())); save_state()
        await m.answer("✅ Забанен.", reply_markup=get_main_keyboard(m.from_user.id))
    except: await m.answer("ID числом.")
    await state.clear()

@dp.callback_query(F.data == "adm_unban_user")
async def adm_unban_start(callback: types.CallbackQuery, state: FSMContext):
    await callback.message.answer("Введи ID:"); await state.set_state(UnbanState.waiting_for_unban_id); await callback.answer()

@dp.message(UnbanState.waiting_for_unban_id)
async def adm_unban_process(m: types.Message, state: FSMContext):
    try:
        tid = int(m.text.strip())
        if tid in BANNED_USERS: BANNED_USERS.remove(tid); save_state(); await m.answer("✅ Разбанен.", reply_markup=get_main_keyboard(m.from_user.id))
        else: await m.answer("Не в бан-листе.")
    except: await m.answer("ID числом.")
    await state.clear()

@dp.callback_query(F.data == "adm_user_mode")
async def adm_user_mode(callback: types.CallbackQuery):
    admin_user_mode.add(callback.from_user.id)
    await callback.message.answer("👤 Режим юзера. /offadv для выхода.", reply_markup=get_main_keyboard(callback.from_user.id))

@dp.message(Command("offadv"))
async def offadv_command(message: types.Message):
    if is_admin(message.from_user.id):
        admin_user_mode.discard(message.from_user.id)
        await message.answer("🛠 Админ-режим.", reply_markup=get_main_keyboard(message.from_user.id))

@dp.callback_query(F.data == "adm_stats")
async def adm_stats(callback: types.CallbackQuery):
    await callback.message.answer(f"📊 Юзеров: {len(all_users)}\n💎 Premium: {len(user_premium)}\n👑 VIP: {len(user_vip)}\n⚡ Докуплено: {sum(user_extra_requests.values())}\n📸 Заявок: {stats['total_tiktok_requests']}"); await callback.answer()

@dp.callback_query(F.data == "adm_broadcast")
async def adm_broadcast_start(callback: types.CallbackQuery, state: FSMContext):
    await callback.message.answer("📢 Отправь текст:"); await state.set_state(BroadcastState.waiting_for_message); await callback.answer()

@dp.message(BroadcastState.waiting_for_message)
async def adm_broadcast_send(m: types.Message, state: FSMContext):
    await state.clear(); status = await m.answer("⏳ Рассылка..."); s, f = 0, 0
    for uid in all_users:
        if is_banned(uid): continue
        try: await m.copy_to(uid); s += 1; await asyncio.sleep(0.05)
        except: f += 1
    await status.edit_text(f"✅ Успешно: {s}, Ошибок: {f}")

@dp.callback_query(F.data == "adm_toggle_fake")
async def adm_toggle_fake(callback: types.CallbackQuery, state: FSMContext):
    if callback.from_user.id in admin_test_mode: admin_test_mode.remove(callback.from_user.id)
    else: admin_test_mode.add(callback.from_user.id)
    await show_admin_panel(callback.message, state); await callback.answer("ОК")

async def init_all_registered_clients():
    for acc_name in all_accounts_data:
        client = await get_client(acc_name, message=None, allow_qr=False)
        if client is not None:
            print(f"[+] Аккаунт {acc_name} успешно подключён")

async def main():
    print("Запуск Spookyelite...")
    load_state()
    await init_all_registered_clients()
    dp.message.register(start, Command("start"))
    dp.message.register(offadv_command, Command("offadv"))
    dp.message.register(balance_cmd, Command("balance"))
    print("Бот запущен!")
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
