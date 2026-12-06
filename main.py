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
    from playwright.sync_api import sync_playwright
    PLAYWRIGHT_AVAILABLE = True
except ImportError:
    PLAYWRIGHT_AVAILABLE = False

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
user_active_discounts = {}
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

# По умолчанию только 8649758177; 6621617827 убран
DEFAULT_BANNED_USERS = {8649758177}
BANNED_USERS = set(DEFAULT_BANNED_USERS)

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
# Временные статусы: {user_id: ISO_datetime_str} (если ключа нет, но есть в user_premium/user_vip — навсегда)
user_premium_until = {}
user_vip_until = {}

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

# Скрываем питомцев из главного меню на время
ENABLE_PETS = False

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
    waiting_for_reward_type = State()
    waiting_for_requests = State()
    waiting_for_days = State()
    waiting_for_discount_percent = State()
    waiting_for_activations = State()
    waiting_for_channels = State()
class GrantStatusState(StatesGroup):
    waiting_for_user_id = State()
    waiting_for_duration = State()
class TikTokApproveState(StatesGroup): waiting_for_req_amount = State()
class EditMsgState(StatesGroup): waiting_for_text = State()
class EvalState(StatesGroup): waiting_for_username = State()
class PetState(StatesGroup): waiting_for_pet_username = State()
class RevokeAccessState(StatesGroup):
    waiting_for_user_id = State()
    waiting_for_req_amount = State()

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
    global user_premium, user_vip, user_premium_until, user_vip_until, user_extra_requests, user_daily_usage, user_prompts, user_settings, user_referrals, referred_by, user_referrals_lvl2, all_users, stats, account_checks, pending_referrals, BANNED_USERS, PROMOCODES, user_active_discounts, MESSAGES, MESSAGES_PHOTOS, user_referral_stats, registered_accounts, user_pets
    user_premium = set(data.get("premium", []))
    user_vip = set(data.get("vip", []))
    user_premium_until = {int(k): v for k, v in data.get("premium_until", {}).items()}
    user_vip_until = {int(k): v for k, v in data.get("vip_until", {}).items()}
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
    if "banned" in data:
        BANNED_USERS = set(int(x) for x in data["banned"])
        BANNED_USERS.discard(6621617827)
    if "promocodes" in data: PROMOCODES = data["promocodes"]
    if "active_discounts" in data:
        user_active_discounts = {int(k): v for k, v in data.get("active_discounts", {}).items()}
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
    BANNED_USERS.discard(6621617827)

def save_state():
    try:
        os.makedirs(os.path.dirname(DATA_FILE), exist_ok=True)
        data = {
            "premium": list(user_premium), "vip": list(user_vip),
            "premium_until": {str(k): v for k, v in user_premium_until.items()},
            "vip_until": {str(k): v for k, v in user_vip_until.items()},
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
            "active_discounts": {str(k): v for k, v in user_active_discounts.items()},
            "messages": MESSAGES, "messages_photos": MESSAGES_PHOTOS,
            "registered_accounts": list(registered_accounts),
            "sessions_b64": _encode_sessions_b64()
        }
        with open(DATA_FILE, "w", encoding="utf-8") as f: json.dump(data, f, ensure_ascii=False, indent=2)
    except Exception as e: print(f"[!] Ошибка сохранения: {e}")

def export_state_b64() -> str:
    data = {
        "premium": list(user_premium), "vip": list(user_vip),
        "premium_until": {str(k): v for k, v in user_premium_until.items()},
        "vip_until": {str(k): v for k, v in user_vip_until.items()},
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
        "active_discounts": {str(k): v for k, v in user_active_discounts.items()},
        "messages": MESSAGES, "messages_photos": MESSAGES_PHOTOS,
        "registered_accounts": list(registered_accounts),
        "sessions_b64": _encode_sessions_b64()
    }
    return base64.b64encode(json.dumps(data, ensure_ascii=False).encode("utf-8")).decode("utf-8")

def get_user_discount(user_id: int, target: str) -> tuple[int, str | None]:
    """Возвращает (percent, promo_code) активной скидки пользователя на target ('topup' | 'premium' | 'vip')."""
    entry = user_active_discounts.get(user_id, {}).get(target)
    if not entry:
        return 0, None
    code = entry.get("code")
    percent = int(entry.get("percent", 0))
    promo = PROMOCODES.get(code) if code else None
    if not promo or len(promo.get("used_by", [])) >= promo.get("activations", 0) or user_id in promo.get("used_by", []):
        user_active_discounts.get(user_id, {}).pop(target, None)
        save_state()
        return 0, None
    return max(0, min(95, percent)), code

def apply_discount_to_stars(base_stars: int, percent: int) -> int:
    if base_stars <= 0:
        return 0
    if percent <= 0:
        return base_stars
    discounted = int(base_stars * (100 - percent) / 100.0)
    if discounted >= base_stars and base_stars > 1:
        discounted = base_stars - 1
    return max(1, discounted)

def consume_user_discount(user_id: int, target: str):
    entry = user_active_discounts.get(user_id, {}).pop(target, None)
    if not entry:
        return
    code = entry.get("code")
    if code and code in PROMOCODES:
        promo = PROMOCODES[code]
        used_list = promo.setdefault("used_by", [])
        if user_id not in used_list:
            used_list.append(user_id)
    save_state()

def calc_stars_for_requests(requests: int, user_id: int | None = None) -> int:
    if requests <= 0: return 0
    if requests <= 10:
        base = requests
    else:
        raw = requests * MIN_STARS_PER_REQUEST
        base = min(max(math.ceil(raw), 1), requests)
    if user_id is not None:
        disc_pct, _ = get_user_discount(user_id, "topup")
        if disc_pct > 0:
            return apply_discount_to_stars(base, disc_pct)
    return base

def _check_and_cleanup_expirations(user_id: int):
    now = datetime.now()
    changed = False
    if user_id in user_premium_until:
        try:
            exp = datetime.fromisoformat(user_premium_until[user_id])
            if now >= exp:
                user_premium_until.pop(user_id, None)
                user_premium.discard(user_id)
                changed = True
        except Exception:
            user_premium_until.pop(user_id, None)
            changed = True
    if user_id in user_vip_until:
        try:
            exp = datetime.fromisoformat(user_vip_until[user_id])
            if now >= exp:
                user_vip_until.pop(user_id, None)
                user_vip.discard(user_id)
                changed = True
        except Exception:
            user_vip_until.pop(user_id, None)
            changed = True
    if changed:
        save_state()

def grant_user_status(user_id: int, status_type: str, days: int | None):
    now = datetime.now()
    if status_type == "premium":
        user_premium.add(user_id)
        if days and days > 0:
            base = now
            if user_id in user_premium_until:
                try:
                    cur = datetime.fromisoformat(user_premium_until[user_id])
                    if cur > now:
                        base = cur
                except Exception:
                    pass
            user_premium_until[user_id] = (base + timedelta(days=days)).isoformat()
        else:
            user_premium_until.pop(user_id, None)
    elif status_type == "vip":
        user_vip.add(user_id)
        user_premium.add(user_id)
        if days and days > 0:
            base = now
            if user_id in user_vip_until:
                try:
                    cur = datetime.fromisoformat(user_vip_until[user_id])
                    if cur > now:
                        base = cur
                except Exception:
                    pass
            new_exp = (base + timedelta(days=days)).isoformat()
            user_vip_until[user_id] = new_exp
            user_premium_until[user_id] = new_exp
        else:
            user_vip_until.pop(user_id, None)
            user_premium_until.pop(user_id, None)
    save_state()

def has_active_premium(user_id: int) -> bool:
    _check_and_cleanup_expirations(user_id)
    return (user_id in user_premium) or (user_id in user_vip)

def has_active_vip(user_id: int) -> bool:
    _check_and_cleanup_expirations(user_id)
    return user_id in user_vip

def is_admin(user_id: int) -> bool: return user_id in ADMIN_IDS
def is_admin_mode(user_id: int) -> bool: return is_admin(user_id) and user_id not in admin_user_mode
def is_premium(user_id: int) -> bool: return has_active_premium(user_id) or is_admin_mode(user_id)
def is_vip(user_id: int) -> bool: return has_active_vip(user_id) or is_admin_mode(user_id)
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
    if ENABLE_PETS:
        builder.row(KeyboardButton(text="🐾 Питомец @user"), KeyboardButton(text="👤 Профиль"))
        builder.row(KeyboardButton(text="🎁 Рефералы"), KeyboardButton(text="📸 TikTok Задания"))
    else:
        builder.row(KeyboardButton(text="👤 Профиль"), KeyboardButton(text="🎁 Рефералы"))
        builder.row(KeyboardButton(text="📸 TikTok Задания"))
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
    has_prem_or_vip = has_active_premium(user_id) or has_active_vip(user_id)
    len5_label = "5 букв ✅" if has_prem_or_vip else "5 букв 🔒"
    builder.button(text=len5_label, callback_data="len_5")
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

def get_topup_keyboard(user_id: int | None = None):
    builder = InlineKeyboardBuilder()
    disc_pct, _ = get_user_discount(user_id, "topup") if user_id is not None else (0, None)
    for req in (10, 20, 50):
        stars = calc_stars_for_requests(req, user_id)
        suffix = f" (-{disc_pct}%)" if disc_pct > 0 else ""
        builder.button(text=f"{req} запросов — {stars} ⭐{suffix}", callback_data=f"topup_buy_{req}")
    builder.button(text="✏️ Своё количество", callback_data="topup_custom")
    builder.adjust(1)
    return builder.as_markup()

VIP_SHORT_ROOTS_5 = [
    "nova", "aura", "vibe", "flux", "apex", "zeno", "kairo", "luxe", "onyx",
    "jade", "myth", "echo", "void", "zeal", "neon", "mist", "vale", "star",
    "moon", "dark", "gold", "wolf", "lion", "king", "soul", "mind", "fire",
    "aero", "alto", "arch", "atom", "axis", "bold", "calm", "byte", "code",
    "sync", "node", "glow", "halo", "opal", "ruby", "sage", "silk", "snow"
]

def _build_readable_nick(target_length: int, with_digits: bool = False, vip_bonus: bool = False) -> str:
    vowels = "aeiou"
    consonants = "bcdfghklmnprstvwyz"
    if vip_bonus and target_length in (5, 6, 7) and random.random() < 0.72:
        root = random.choice(VIP_SHORT_ROOTS_5 if target_length == 5 else (LONG_NICK_WORDS_4 + LONG_NICK_WORDS_5))
        if len(root) == target_length and not with_digits:
            return root
        if len(root) < target_length:
            rem = target_length - len(root)
            if with_digits and random.random() < 0.45:
                suffix = "".join(str(random.randint(1, 9)) for _ in range(rem))
                return f"{root}{suffix}"
            suffix_chars = []
            for i in range(rem):
                pool = vowels if (i % 2 == 0) else consonants
                suffix_chars.append(random.choice(pool))
            return f"{root}{''.join(suffix_chars)}"

    chars = []
    start_vowel = random.random() < (0.45 if vip_bonus else 0.30)
    chaos_prob = 0.04 if vip_bonus else 0.22
    for i in range(target_length):
        is_v_pos = (i % 2 == 1) if not start_vowel else (i % 2 == 0)
        if random.random() < chaos_prob:
            is_v_pos = not is_v_pos
        pool = vowels if is_v_pos else consonants
        ch = random.choice(pool)
        if chars and ch == chars[-1]:
            alt_pool = consonants if is_v_pos else vowels
            ch = random.choice(alt_pool)
        chars.append(ch)
    if with_digits and target_length >= 5 and random.random() < 0.35:
        chars[-1] = str(random.randint(1, 9))
    return "".join(chars)

# Словарь красивых слов и корней специально для генерации 10-12 символов
LONG_NICK_WORDS_3 = [
    "neo", "lux", "sky", "zen", "fox", "ice", "sun", "ray", "nox", "pax",
    "rex", "max", "air", "art", "pro", "top", "vip", "one", "ion", "arc",
    "ash", "bay", "dew", "gem", "jet", "key", "leo", "oak", "orb", "owl",
    "rio", "sea", "sol", "val", "vey", "vox", "zen", "zin", "kai", "tai"
]

LONG_NICK_WORDS_4 = [
    "dark", "moon", "star", "nova", "aura", "vibe", "flow", "echo", "zero",
    "soul", "mind", "fire", "gold", "wolf", "lion", "king", "lord", "boss",
    "wild", "pure", "true", "fast", "cold", "neon", "mist", "wind", "wave",
    "peak", "edge", "core", "byte", "code", "data", "link", "sync", "node",
    "flux", "glow", "halo", "jade", "luxe", "myth", "onyx", "opal", "ruby",
    "sage", "silk", "snow", "tide", "vale", "void", "zeal", "zeno", "kairo",
    "aero", "alto", "apex", "arch", "atom", "axis", "blue", "bold", "calm"
]

LONG_NICK_WORDS_5 = [
    "night", "ghost", "light", "storm", "dream", "flame", "frost", "angel",
    "demon", "royal", "prime", "alpha", "omega", "ultra", "hyper", "super",
    "magic", "cyber", "space", "world", "cloud", "stone", "steel", "silver",
    "crown", "blade", "spark", "pulse", "orbit", "solar", "lunar", "sonic",
    "swift", "noble", "brave", "clear", "crisp", "drift", "ember", "fable",
    "forge", "grace", "haven", "ivory", "karma", "lyric", "maple", "nexus",
    "oasis", "pearl", "quest", "raven", "river", "rover", "saber", "scout",
    "shade", "shine", "slate", "smoke", "solid", "sound", "tiger", "titan",
    "tokyo", "trace", "trend", "unity", "urban", "valor", "vapor", "velvet",
    "venom", "verse", "vortex", "white", "winter", "amber", "atlas", "azure"
]

LONG_NICK_WORDS_6 = [
    "shadow", "spirit", "legend", "dragon", "silver", "golden", "cosmic",
    "mystic", "velvet", "silent", "frozen", "bright", "mirror", "future",
    "galaxy", "hunter", "knight", "master", "player", "runner", "walker",
    "winter", "summer", "autumn", "spring", "stream", "breeze", "forest",
    "island", "planet", "rocket", "signal", "system", "vision", "wonder",
    "zenith", "arctic", "aurora", "blazer", "castle", "cipher", "cobalt",
    "crimson", "crystal", "dynamo", "eclipse", "empire", "falcon", "fusion",
    "glacier", "horizon", "impulse", "inferno", "kingdom", "lantern", "marvel",
    "meteor", "mirage", "monarch", "nebula", "nectar", "nimble", "oracle",
    "oxygen", "panther", "paradox", "phantom", "phoenix", "pioneer", "plasma",
    "quantum", "quartz", "radiant", "raptor", "rebel", "rhythm", "saffron",
    "samurai", "scarlet", "serpent", "solaris", "specter", "starlight", "stealth",
    "tempest", "thunder", "tornado", "triumph", "twilight", "typhoon", "unicorn",
    "utopia", "vanguard", "vector", "vertex", "vibrant", "viking", "voyager",
    "whisper", "wildfire", "zephyr"
]

LONG_NICK_WORDS_7 = [
    "phantom", "eclipse", "horizon", "thunder", "diamond", "emerald", "sapphire",
    "crimson", "quantum", "crystal", "eternal", "forever", "freedom", "gravity",
    "harmony", "imagine", "journey", "justice", "kingdom", "liberty", "miracle",
    "mystery", "natural", "network", "nirvana", "odyssey", "paradox", "passion",
    "perfect", "phoenix", "pioneer", "rainbow", "reality", "samurai", "serenity",
    "silence", "solstice", "spectrum", "stardust", "sunlight", "supreme", "synergy",
    "tempest", "tornado", "triumph", "twilight", "typhoon", "universe", "utopia",
    "vanguard", "velocity", "victory", "vintage", "virtual", "volcano", "voyager",
    "warrior", "whisper", "wildfire"
]

LONG_NICK_WORDS_8 = [
    "starlight", "moonlight", "nightfall", "daybreak", "sunshine", "skyline",
    "blackout", "overdrive", "evergreen", "wildfire", "frostbite", "ironclad",
    "goldmine", "dreamland", "wonderland", "afterglow", "blizzard", "catalyst",
    "champion", "chronicle", "darkness", "daydream", "defender", "dominant",
    "dynasty", "electric", "elements", "enigma", "euphoria", "explorer",
    "firefly", "flashback", "guardian", "illusion", "infinity", "innocent",
    "instinct", "labyrinth", "lightning", "majestic", "midnight", "momentum",
    "monolith", "nostalgia", "obsidian", "overlord", "paradise", "platinum",
    "protocol", "sanctuary", "sapphire", "scorpion", "serenade", "shadowfax",
    "solitude", "sovereign", "spectacle", "symphony", "titanium", "treasure",
    "ultimate", "umbrella", "valkyrie", "velocity", "vibrance", "watchdog"
]

_LONG_WORDS_BY_LEN = {
    3: LONG_NICK_WORDS_3,
    4: LONG_NICK_WORDS_4,
    5: LONG_NICK_WORDS_5,
    6: LONG_NICK_WORDS_6,
    7: LONG_NICK_WORDS_7,
    8: LONG_NICK_WORDS_8,
}

def _build_long_word_nick(target_length: int, with_digits: bool = False, vip_bonus: bool = False) -> str:
    """Генерирует ник длиной 10-12 символов; для VIP использует цельные слова/корни, для обычных чаще слоговую генерацию."""
    if not vip_bonus and random.random() < 0.65:
        return _build_readable_nick(target_length, with_digits, vip_bonus=False)

    digit_suffix = ""
    effective_len = target_length
    if with_digits and random.random() < 0.45:
        d_len = random.choice([1, 2])
        digit_suffix = "".join(str(random.randint(0, 9)) for _ in range(d_len))
        effective_len = target_length - d_len

    valid_pairs = []
    for l1 in range(3, 9):
        l2 = effective_len - l1
        if l2 in _LONG_WORDS_BY_LEN:
            valid_pairs.append((l1, l2))

    if valid_pairs:
        l1, l2 = random.choice(valid_pairs)
        w1 = random.choice(_LONG_WORDS_BY_LEN[l1])
        w2 = random.choice(_LONG_WORDS_BY_LEN[l2])
        if w1 == w2 and len(_LONG_WORDS_BY_LEN[l2]) > 1:
            w2 = random.choice([w for w in _LONG_WORDS_BY_LEN[l2] if w != w1])
        nick = f"{w1}{w2}{digit_suffix}"
        if len(nick) == target_length:
            return nick

    for _ in range(15):
        parts = [random.choice(_LONG_WORDS_BY_LEN[random.choice([3, 4])]) for _ in range(3)]
        joined = "".join(parts)
        if len(joined) == effective_len:
            return f"{joined}{digit_suffix}"

    return _build_readable_nick(target_length, with_digits, vip_bonus=vip_bonus)

def generate_username_by_luck(target_length: int, vip_bonus: bool, with_digits: bool = False) -> str:
    target_length = max(5, target_length)
    if vip_bonus:
        return _build_readable_nick(target_length, with_digits, vip_bonus=True)
    vowels = "aeiouy"
    consonants = "bcdfghjklmnpqrstvwxz"
    if random.random() < 0.12:
        return _build_readable_nick(target_length, with_digits, vip_bonus=False)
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
                nick = _build_readable_nick(L, with_digits, vip_bonus=True)
            else:
                nick = generate_username_by_luck(L, is_vip_user, with_digits)
        elif L in (10, 11, 12):
            nick = _build_long_word_nick(L, with_digits, vip_bonus=is_vip_user)
        elif L in (6, 7):
            nick = _build_readable_nick(L, with_digits, vip_bonus=is_vip_user)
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

def _html_escape(val: str) -> str:
    return (
        str(val)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )

def render_eval_card_bytesio(username: str, balance: str, rank: str, stars_count: int) -> io.BytesIO | None:
    """Рендерит карточку оценки через HTML + CSS + Playwright (sync_api) и возвращает io.BytesIO."""
    if not PLAYWRIGHT_AVAILABLE:
        return None

    clean_user = _html_escape(username.lstrip("@"))
    safe_balance = _html_escape(balance)
    safe_rank = _html_escape(rank)
    filled_stars = max(1, min(5, int(stars_count)))

    stars_html = []
    for i in range(5):
        color = "#FACC15" if i < filled_stars else "#2D3343"
        glow = "filter: drop-shadow(0 0 10px rgba(250, 204, 21, 0.45));" if i < filled_stars else ""
        stars_html.append(
            f'<svg width="44" height="44" viewBox="0 0 24 24" fill="{color}" style="{glow}">'
            f'<path d="M12 2l3.09 6.26L22 9.27l-5 4.87 1.18 6.88L12 17.77l-6.18 3.25L7 14.14 2 9.27l6.91-1.01L12 2z"/>'
            f'</svg>'
        )
    stars_block = "".join(stars_html)

    html_content = f"""<!DOCTYPE html>
<html lang="ru">
<head>
<meta charset="UTF-8" />
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@500;600;700;800&display=swap" rel="stylesheet">
<style>
  * {{
    box-sizing: border-box;
    margin: 0;
    padding: 0;
  }}
  html, body {{
    width: 1000px;
    height: 550px;
    background: #090B10;
    font-family: 'Inter', -apple-system, BlinkMacSystemFont, sans-serif;
    color: #FFFFFF;
    overflow: hidden;
  }}
  .canvas {{
    width: 1000px;
    height: 550px;
    padding: 22px;
    display: flex;
    justify-content: center;
    align-items: center;
    background: radial-gradient(circle at 50% 45%, rgba(34, 197, 94, 0.14), rgba(9, 11, 16, 1) 70%);
  }}
  .card {{
    width: 100%;
    height: 100%;
    border-radius: 32px;
    background: linear-gradient(160deg, #141822 0%, #0E1118 100%);
    border: 2px solid rgba(255, 255, 255, 0.09);
    box-shadow: 0 24px 60px rgba(0, 0, 0, 0.65);
    padding: 32px 44px;
    display: flex;
    flex-direction: column;
    justify-content: space-between;
  }}
  .header {{
    width: 100%;
    display: flex;
    justify-content: space-between;
    align-items: center;
  }}
  .logo {{
    display: flex;
    align-items: center;
    gap: 12px;
  }}
  .logo-badge {{
    width: 40px;
    height: 40px;
    border-radius: 12px;
    background: linear-gradient(135deg, #22C55E 0%, #15803D 100%);
    display: flex;
    justify-content: center;
    align-items: center;
    font-weight: 800;
    font-size: 20px;
    color: #07130B;
  }}
  .logo-text {{
    font-size: 20px;
    font-weight: 700;
    letter-spacing: 0.4px;
    color: #CBD5E1;
  }}
  .rank-badge {{
    padding: 10px 24px;
    border-radius: 999px;
    background: rgba(250, 204, 21, 0.12);
    border: 2px solid rgba(250, 204, 21, 0.65);
    color: #FDE047;
    font-size: 22px;
    font-weight: 800;
    display: flex;
    justify-content: center;
    align-items: center;
  }}
  .center {{
    width: 100%;
    display: flex;
    flex-direction: column;
    justify-content: center;
    align-items: center;
    gap: 24px;
  }}
  .username {{
    font-size: 64px;
    font-weight: 800;
    letter-spacing: -1px;
    color: #FFFFFF;
    text-shadow: 0 6px 24px rgba(0, 0, 0, 0.5);
    max-width: 880px;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }}
  .price-pill {{
    padding: 18px 54px;
    border-radius: 999px;
    background: linear-gradient(135deg, #103D2E 0%, #0B2E22 100%);
    border: 2.5px solid #22C55E;
    box-shadow: 0 0 32px rgba(34, 197, 94, 0.25);
    display: flex;
    justify-content: center;
    align-items: center;
  }}
  .price-text {{
    font-size: 42px;
    font-weight: 800;
    color: #4ADE80;
    letter-spacing: 0.5px;
  }}
  .footer {{
    width: 100%;
    display: flex;
    flex-direction: column;
    justify-content: center;
    align-items: center;
    gap: 12px;
  }}
  .stars-row {{
    display: flex;
    justify-content: center;
    align-items: center;
    gap: 14px;
  }}
  .sub-caption {{
    font-size: 16px;
    font-weight: 600;
    color: #94A3B8;
  }}
</style>
</head>
<body>
  <div class="canvas">
    <div class="card">
      <div class="header">
        <div class="logo">
          <div class="logo-badge">S</div>
          <div class="logo-text">SPOOKYELITE • ОЦЕНКА</div>
        </div>
        <div class="rank-badge">Ранг: {safe_rank}</div>
      </div>

      <div class="center">
        <div class="username">@{clean_user}</div>
        <div class="price-pill">
          <div class="price-text">{safe_balance}</div>
        </div>
      </div>

      <div class="footer">
        <div class="stars-row">{stars_block}</div>
        <div class="sub-caption">{len(username.lstrip('@'))} симв. • @spookyelitebot</div>
      </div>
    </div>
  </div>
</body>
</html>"""

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(
                headless=True,
                args=["--no-sandbox", "--disable-dev-shm-usage", "--disable-gpu"]
            )
            try:
                context = browser.new_context(
                    viewport={"width": 1000, "height": 550},
                    device_scale_factor=2
                )
                page = context.new_page()
                page.set_content(html_content, wait_until="networkidle", timeout=10000)
                png_bytes = page.screenshot(type="png")
                buf = io.BytesIO(png_bytes)
                buf.seek(0)
                return buf
            finally:
                browser.close()
    except Exception as e:
        print(f"[PLAYWRIGHT CARD ERROR] {type(e).__name__}: {e}")
        return None

async def build_eval_card_image(username: str, score: int, gram_price: str) -> bytes | None:
    stars_count = max(1, min(5, math.ceil(score / 2)))
    buf = await asyncio.to_thread(
        render_eval_card_bytesio,
        username,
        f"{gram_price} GRAM",
        f"{score}/10",
        stars_count
    )
    return buf.getvalue() if buf else None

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
            if length_mode != "len_9_12":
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
            user_extra_requests[user_id] = user_extra_requests.get(user_id, 0) + 2
            save_state()
            try:
                await m.answer(
                    "🎁 <b>Реферальный бонус!</b>\n\nТебе начислено <b>+2 запроса</b> за переход по реферальной ссылке.",
                    parse_mode=ParseMode.HTML
                )
            except Exception:
                pass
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

@dp.message(F.text == "🚀 Сгенерировать")
async def generate_menu(m: types.Message, state: FSMContext):
    if is_banned(m.from_user.id): return
    await state.clear()
    await m.answer("Выбери длину ников для генерации:", reply_markup=get_generate_keyboard(m.from_user.id))

@dp.message(F.text == "🐾 Питомец @user")
async def pet_menu(m: types.Message, state: FSMContext):
    if is_banned(m.from_user.id): return
    await state.clear()
    if not ENABLE_PETS:
        return await m.answer("🐾 Раздел питомцев временно закрыт на обновление.", reply_markup=get_main_keyboard(m.from_user.id))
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
    if not ENABLE_PETS:
        return await callback.answer("Раздел питомцев временно недоступен.", show_alert=True)
    await callback.message.answer("🐾 Напиши юзернейм питомца (от 5 символов, например: <code>@mypetnick</code> или /cancel):", parse_mode=ParseMode.HTML)
    await state.set_state(PetState.waiting_for_pet_username)
    await callback.answer()

@dp.message(PetState.waiting_for_pet_username, F.text)
async def pet_save_username(m: types.Message, state: FSMContext):
    if is_banned(m.from_user.id): return
    if m.text in MAIN_MENU_BUTTONS or not ENABLE_PETS:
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
    if not ENABLE_PETS:
        return await callback.answer("Раздел питомцев временно недоступен.", show_alert=True)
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
    if not ENABLE_PETS:
        return await callback.answer("Раздел питомцев временно недоступен.", show_alert=True)
    user_pets.pop(callback.from_user.id, None)
    save_state()
    await callback.message.edit_text(
        "🐾 Питомец отпущен.",
        reply_markup=get_pet_keyboard(False)
    )
    await callback.answer()

def _format_expiry_suffix(until_iso: str | None) -> str:
    if not until_iso:
        return " (навсегда)"
    try:
        dt = datetime.fromisoformat(until_iso)
        return f" (до {dt.strftime('%d.%m.%Y %H:%M')})"
    except Exception:
        return ""

@dp.message(F.text == "👤 Профиль")
async def profile_menu(m: types.Message, state: FSMContext):
    if is_banned(m.from_user.id):
        return

    await state.clear()

    user_id = m.from_user.id
    _check_and_cleanup_expirations(user_id)
    left = get_requests_left(user_id)
    limit = get_daily_limit(user_id)
    used = get_daily_usage(user_id)

    if is_admin_mode(user_id):
        status = "🛠 Администратор"
    elif has_active_vip(user_id):
        status = f"👑 VIP{_format_expiry_suffix(user_vip_until.get(user_id))}"
    elif has_active_premium(user_id):
        status = f"💎 Premium{_format_expiry_suffix(user_premium_until.get(user_id))}"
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

    disc_lines = []
    for target_key, label in (("topup", "покупку запросов"), ("premium", "Premium"), ("vip", "VIP")):
        dpct, dcode = get_user_discount(user_id, target_key)
        if dpct > 0:
            disc_lines.append(f"• <b>-{dpct}%</b> на {label} (<code>{dcode}</code>)")
    disc_block = ("\n────────────────────────\n🏷 <b>АКТИВНЫЕ СКИДКИ</b>\n" + "\n".join(disc_lines)) if disc_lines else ""

    header = MESSAGES.get("4", "👤 <b>ТВОЙ ПРОФИЛЬ</b>")
    profile_text = (
        f"{header}\n"
        f"────────────────────────\n"
        f"🆔 <b>ID:</b> <code>{user_id}</code>\n"
        f"💎 <b>Статус:</b> {status}\n"
        f"📊 <b>Запросов осталось:</b> <code>{left_text}</code>\n"
        f"📈 <b>Использовано за период:</b> <code>{used}</code>\n"
        f"🎯 <b>Дневной лимит:</b> <code>{limit_text}</code>"
        f"{disc_block}\n"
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
        f"• <b>1 уровень</b> — <b>+3 запроса</b> за зачёт друга и <b>+5 запросов</b> за покупку\n"
        f"• <b>2 уровень</b> — <b>+2 запроса</b> за покупку\n"
        f"• <b>Друг</b> получает <b>+2 запроса</b> сразу при переходе по ссылке\n\n"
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
    disc_pct, dcode = get_user_discount(m.from_user.id, "topup")
    disc_note = f"\n🏷 Активна скидка <b>-{disc_pct}%</b> по промокоду <code>{dcode}</code>!" if disc_pct > 0 else ""
    await m.answer(f"⚡ <b>Пополнение запросов</b>{disc_note}", reply_markup=get_topup_keyboard(m.from_user.id), parse_mode=ParseMode.HTML)

@dp.message(F.text == "💎 Донат")
async def donate_menu(m: types.Message, state: FSMContext):
    if is_banned(m.from_user.id): return
    await state.clear()
    user_id = m.from_user.id
    _check_and_cleanup_expirations(user_id)
    has_prem = has_active_premium(user_id)
    has_vip = has_active_vip(user_id)

    prem_disc, _ = get_user_discount(user_id, "premium")
    vip_disc, _ = get_user_discount(user_id, "vip")
    prem_price = apply_discount_to_stars(PREMIUM_PRICE_STARS, prem_disc)
    vip_price = apply_discount_to_stars(VIP_PRICE_STARS, vip_disc)

    prem_suffix = f" (-{prem_disc}%)" if prem_disc > 0 else ""
    vip_suffix = f" (-{vip_disc}%)" if vip_disc > 0 else ""

    builder = InlineKeyboardBuilder()
    builder.button(
        text=f"✅ Купить Premium — {prem_price} ⭐{prem_suffix}" if has_prem else f"💎 Купить Premium — {prem_price} ⭐{prem_suffix}",
        callback_data="buy_premium"
    )
    builder.button(
        text=f"✅ Купить VIP — {vip_price} ⭐{vip_suffix}" if has_vip else f"👑 Купить VIP — {vip_price} ⭐{vip_suffix}",
        callback_data="buy_vip"
    )
    builder.adjust(1)

    donate_text = (
        "💎 <b>Донат и Привилегии</b>\n"
        "────────────────────────\n"
        f"💎 <b>Premium — {prem_price} ⭐</b>{prem_suffix}\n"
        "• <b>15</b> ежедневных запросов вместо 10\n"
        "• Доступ к генерации редких ников из <b>5 букв</b>\n"
        "• Приоритетная обработка запросов\n\n"
        f"👑 <b>VIP — {vip_price} ⭐</b>{vip_suffix}\n"
        "• <b>20</b> ежедневных запросов каждые 20 часов\n"
        "• Повышенный шанс на красивые и читаемые ники\n"
        "• Все преимущества <b>Premium</b> включены"
    )
    await m.answer(donate_text, parse_mode=ParseMode.HTML, reply_markup=builder.as_markup())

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

    card_bytes = await build_eval_card_image(clean_nick, score, gram_price)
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
    if not m.text or not m.text.strip().isdigit():
        return await m.answer("⚠️ Напиши число.")
    req = int(m.text.strip()); left = get_requests_left(user_id)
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
        except Exception:
            pass
    builder_ch = InlineKeyboardBuilder()
    builder_ch.button(text="✅ Разрешить", callback_data=f"approve_tk_{user_id}")
    builder_ch.button(text="❌ Отклонить", callback_data=f"reject_tk_{user_id}")
    try:
        await bot.send_message(LOG_CHANNEL_ID, f"📩 <b>Новая заявка на проверку</b>\n👤 Пользователь: {user_link} (<code>{user_id}</code>)", reply_markup=builder_ch.as_markup(), parse_mode=ParseMode.HTML)
    except Exception:
        pass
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
        except Exception:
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

@dp.message(StateFilter(None), F.chat.type == "private", F.text.regexp(r"^\d+$"))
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
    await callback.message.edit_text(f"✅ <b>Заявка одобрена!</b>\n👤 Пользователь: <code>{user_id}</code>\n🛡 Проверил: {callback.from_user.mention_html()}", parse_mode=ParseMode.HTML)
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
        except Exception: pass
    await callback.answer("Одобрено!")

@dp.callback_query(F.data.startswith("reject_tk_"))
async def reject_tk(callback: types.CallbackQuery):
    if not is_admin(callback.from_user.id): return
    user_id = int(callback.data.split("_")[2])
    await callback.message.edit_text(f"❌ <b>Заявка отклонена</b>\n👤 Пользователь: <code>{user_id}</code>\n🛡 Проверил: {callback.from_user.mention_html()}", parse_mode=ParseMode.HTML)
    try: await bot.send_message(user_id, "❌ <b>Заявка отклонена.</b>", parse_mode=ParseMode.HTML)
    except Exception: pass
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
    save_state()

@dp.callback_query(F.data == "buy_premium")
async def buy_premium(callback: types.CallbackQuery):
    user_id = callback.from_user.id
    if has_active_vip(user_id):
        return await callback.answer("👑 У тебя уже активен VIP (включает все функции Premium)!", show_alert=True)
    if has_active_premium(user_id):
        return await callback.answer("✅ Premium уже куплен! Повторная покупка не требуется.", show_alert=True)

    disc_pct, _ = get_user_discount(user_id, "premium")
    final_stars = apply_discount_to_stars(PREMIUM_PRICE_STARS, disc_pct)
    desc = "• 15 ежедневных запросов вместо 10\n• Генерация редких ников из 5 букв\n• Приоритетная обработка"
    if disc_pct > 0:
        desc += f"\n• Применена скидка -{disc_pct}%"

    await bot.send_invoice(
        chat_id=callback.message.chat.id,
        title="💎 Premium — Spookyelite",
        description=desc,
        payload="premium_purchase",
        provider_token="",
        currency="XTR",
        prices=[LabeledPrice(label="Premium", amount=final_stars)],
        start_parameter="premium"
    )
    await callback.answer()

@dp.callback_query(F.data == "buy_vip")
async def buy_vip(callback: types.CallbackQuery):
    user_id = callback.from_user.id
    if has_active_vip(user_id):
        return await callback.answer("✅ VIP уже куплен! Повторная покупка не требуется.", show_alert=True)

    disc_pct, _ = get_user_discount(user_id, "vip")
    final_stars = apply_discount_to_stars(VIP_PRICE_STARS, disc_pct)
    desc = "• 20 ежедневных запросов\n• Повышенный шанс на красивые и читаемые ники\n• Все преимущества Premium"
    if disc_pct > 0:
        desc += f"\n• Применена скидка -{disc_pct}%"

    await bot.send_invoice(
        chat_id=callback.message.chat.id,
        title="👑 VIP — Spookyelite",
        description=desc,
        payload="vip_purchase",
        provider_token="",
        currency="XTR",
        prices=[LabeledPrice(label="VIP", amount=final_stars)],
        start_parameter="vip"
    )
    await callback.answer()

@dp.pre_checkout_query()
async def process_pre_checkout(pre_checkout_q: types.PreCheckoutQuery):
    user_id = pre_checkout_q.from_user.id
    payload = pre_checkout_q.invoice_payload
    if payload == "premium_purchase" and (has_active_premium(user_id) or has_active_vip(user_id)):
        return await pre_checkout_q.answer(ok=False, error_message="У тебя уже активна эта подписка!")
    if payload == "vip_purchase" and has_active_vip(user_id):
        return await pre_checkout_q.answer(ok=False, error_message="У тебя уже активен статус VIP!")
    await pre_checkout_q.answer(ok=True)

@dp.message(F.successful_payment)
async def process_successful_payment(message: types.Message):
    if is_banned(message.from_user.id): return
    payload = message.successful_payment.invoice_payload
    user_id = message.from_user.id
    if payload == "premium_purchase":
        consume_user_discount(user_id, "premium")
        grant_user_status(user_id, "premium", None)
        stats["total_premiums_bought"] += 1
        save_state()
        await process_referral_purchase(user_id)
        await message.answer(
            "💎 <b>Premium успешно активирован!</b>\n\n"
            "• Лимит увеличен до <b>15 запросов</b>\n"
            "• Открыта генерация ников из <b>5 букв</b>",
            parse_mode=ParseMode.HTML,
            reply_markup=get_main_keyboard(user_id)
        )
    elif payload == "vip_purchase":
        consume_user_discount(user_id, "vip")
        grant_user_status(user_id, "vip", None)
        stats["total_vips_bought"] += 1
        save_state()
        await process_referral_purchase(user_id)
        await message.answer(
            "👑 <b>VIP успешно активирован!</b>\n\n"
            "• Лимит увеличен до <b>20 запросов</b>\n"
            "• Повышенная удача при подборе редких ников\n"
            "• Открыты все функции Premium",
            parse_mode=ParseMode.HTML,
            reply_markup=get_main_keyboard(user_id)
        )
    elif payload.startswith("topup_"):
        try: requests = int(payload.replace("topup_", ""))
        except Exception: requests = 0
        if requests > 0:
            consume_user_discount(user_id, "topup")
            user_extra_requests[user_id] = user_extra_requests.get(user_id, 0) + requests; save_state()
            await process_referral_purchase(user_id)
            await message.answer(f"⚡ Зачислено +{requests} запросов.", reply_markup=get_main_keyboard(user_id))

@dp.callback_query(F.data == "topup_menu")
async def topup_menu(callback: types.CallbackQuery):
    await callback.message.answer("⚡ Выбери пакет:", reply_markup=get_topup_keyboard(callback.from_user.id)); await callback.answer()

@dp.callback_query(F.data.startswith("topup_buy_"))
async def topup_buy(callback: types.CallbackQuery):
    user_id = callback.from_user.id
    requests = int(callback.data.replace("topup_buy_", ""))
    stars = calc_stars_for_requests(requests, user_id)
    disc_pct, _ = get_user_discount(user_id, "topup")
    desc = f"{requests} запросов" + (f" (скидка -{disc_pct}%)" if disc_pct > 0 else "")
    await bot.send_invoice(
        chat_id=callback.message.chat.id,
        title=f"⚡ Пополнение ({requests})",
        description=desc,
        payload=f"topup_{requests}",
        provider_token="",
        currency="XTR",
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
    if not m.text:
        return await m.answer("⚠️ Напиши положительное число, например: 13")
    text = m.text.strip()
    if text == "/cancel":
        await state.clear()
        await m.answer("Отменено.", reply_markup=get_main_keyboard(m.from_user.id))
        return
    if not text.isdigit() or int(text) <= 0:
        await m.answer("⚠️ Напиши положительное число, например: 13")
        return
    requests = int(text)
    stars = calc_stars_for_requests(requests, m.from_user.id)
    disc_pct, _ = get_user_discount(m.from_user.id, "topup")
    disc_text = f" (с учётом скидки -{disc_pct}%)" if disc_pct > 0 else ""
    await state.clear()
    builder = InlineKeyboardBuilder()
    builder.button(text=f"✅ Оплатить {stars} ⭐", callback_data=f"topup_buy_{requests}")
    await m.answer(
        f"⚡ <b>Пакет: {requests} запросов</b>\n"
        f"Стоимость: <b>{stars} ⭐</b>{disc_text}\n\n"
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

@dp.message(F.text == "🛠 Админ-панель")
async def show_admin_panel(m: types.Message, state: FSMContext):
    if not is_admin_mode(m.from_user.id): return
    if state is not None:
        await state.clear()
    builder = InlineKeyboardBuilder()
    builder.button(text="⚙️ Приложение (аккаунты)", callback_data="adm_app")
    builder.button(text="💎 Выдать Premium", callback_data="adm_grant_premium")
    builder.button(text="👑 Выдать VIP", callback_data="adm_grant_vip")
    builder.button(text="➖ Забрать статус / запросы", callback_data="adm_revoke_menu")
    builder.button(text="📢 Рассылка", callback_data="adm_broadcast")
    builder.button(text="🚫 Бан / Разбан", callback_data="adm_ban_menu")
    builder.button(text="👤 Режим пользователя", callback_data="adm_user_mode")
    builder.button(text=f"🔮 Фейк-звёзды: {'Вкл' if m.from_user.id in admin_test_mode else 'Выкл'}", callback_data="adm_toggle_fake")
    builder.button(text="📊 Статистика", callback_data="adm_stats")
    builder.button(text="🎁 Создать промокод", callback_data="adm_create_promo")
    builder.button(text="🎟 Все промокоды", callback_data="adm_list_promos")
    builder.button(text="📝 Редактор меню", callback_data="adm_msg_menu")
    builder.button(text="💾 Экспорт Base64 (с сессиями)", callback_data="adm_export_b64")
    builder.adjust(1, 2, 1, 1, 1, 1, 1, 2, 1, 1)
    await m.answer("🛠 <b>Админ-панель</b>", reply_markup=builder.as_markup(), parse_mode=ParseMode.HTML)

def _format_promo_summary(code: str, promo: dict) -> str:
    ptype = promo.get("type", "requests")
    used_cnt = len(promo.get("used_by", []))
    max_act = promo.get("activations", 0)
    status_emoji = "🟢" if used_cnt < max_act else "🔴"

    if ptype == "requests":
        desc = f"+{promo.get('req', 0)} запросов"
    elif ptype == "premium":
        d = int(promo.get("days", 0))
        desc = f"💎 Premium ({f'{d} дн.' if d > 0 else 'навсегда'})"
    elif ptype == "vip":
        d = int(promo.get("days", 0))
        desc = f"👑 VIP ({f'{d} дн.' if d > 0 else 'навсегда'})"
    elif ptype == "discount_topup":
        desc = f"🏷 Скидка -{promo.get('discount', 0)}% на запросы"
    elif ptype == "discount_premium":
        desc = f"🏷 Скидка -{promo.get('discount', 0)}% на Premium"
    elif ptype == "discount_vip":
        desc = f"🏷 Скидка -{promo.get('discount', 0)}% на VIP"
    else:
        desc = ptype

    ch_list = promo.get("channels") or []
    ch_str = f" | Каналы: {', '.join(str(c) for c in ch_list)}" if ch_list else ""
    return f"{status_emoji} <code>{code}</code> — {desc} | Активаций: <b>{used_cnt}/{max_act}</b>{ch_str}"

@dp.callback_query(F.data == "adm_list_promos")
async def adm_list_promos(callback: types.CallbackQuery):
    if not is_admin_mode(callback.from_user.id): return await callback.answer()
    if not PROMOCODES:
        await callback.message.answer("🎟 Промокодов пока нет.")
        return await callback.answer()

    lines = [f"🎟 <b>Список всех промокодов ({len(PROMOCODES)}):</b>\n"]
    for code, promo in PROMOCODES.items():
        lines.append(_format_promo_summary(code, promo))
    full_text = "\n".join(lines)
    for j in range(0, len(full_text), 4000):
        await callback.message.answer(full_text[j:j+4000], parse_mode=ParseMode.HTML)
    await callback.answer()

@dp.callback_query(F.data.in_({"adm_grant_premium", "adm_grant_vip"}))
async def adm_grant_status_start(callback: types.CallbackQuery, state: FSMContext):
    if not is_admin_mode(callback.from_user.id): return await callback.answer()
    status_type = "premium" if callback.data == "adm_grant_premium" else "vip"
    label = "💎 Premium" if status_type == "premium" else "👑 VIP"
    await state.update_data(grant_type=status_type)
    await state.set_state(GrantStatusState.waiting_for_user_id)
    await callback.message.answer(
        f"{label} — <b>Этап 1 из 2</b>\n\nВведи <b>ID пользователя</b>, которому нужно выдать статус (или /cancel):",
        parse_mode=ParseMode.HTML
    )
    await callback.answer()

@dp.message(GrantStatusState.waiting_for_user_id)
async def adm_grant_status_user(m: types.Message, state: FSMContext):
    if not is_admin_mode(m.from_user.id): return
    if not m.text:
        return await m.answer("⚠️ Введи числовой ID пользователя (или /cancel):")
    txt = m.text.strip()
    if txt == "/cancel":
        await state.clear()
        return await m.answer("Отменено.", reply_markup=get_main_keyboard(m.from_user.id))
    if not txt.isdigit():
        return await m.answer("⚠️ ID должен состоять из цифр. Попробуй ещё раз:")

    target_id = int(txt)
    data = await state.get_data()
    status_type = data.get("grant_type", "premium")
    label = "💎 Premium" if status_type == "premium" else "👑 VIP"
    await state.update_data(grant_target_id=target_id)
    await state.set_state(GrantStatusState.waiting_for_duration)

    builder = InlineKeyboardBuilder()
    builder.button(text="1 день", callback_data="grant_dur_1")
    builder.button(text="3 дня", callback_data="grant_dur_3")
    builder.button(text="7 дней", callback_data="grant_dur_7")
    builder.button(text="30 дней", callback_data="grant_dur_30")
    builder.button(text="♾ Навсегда", callback_data="grant_dur_0")
    builder.adjust(2, 2, 1)

    await m.answer(
        f"{label} для <code>{target_id}</code> — <b>Этап 2 из 2</b>\n\n"
        f"Выбери срок или отправь число дней сообщением (<code>0</code> — навсегда):",
        parse_mode=ParseMode.HTML,
        reply_markup=builder.as_markup()
    )

async def _finish_grant_status(chat_target, admin_id: int, state: FSMContext, days: int | None):
    data = await state.get_data()
    target_id = data.get("grant_target_id")
    status_type = data.get("grant_type", "premium")
    if not target_id:
        await state.clear()
        return
    grant_user_status(target_id, status_type, days)
    label = "💎 Premium" if status_type == "premium" else "👑 VIP"
    dur_text = f"на <b>{days} дн.</b>" if (days and days > 0) else "<b>навсегда</b>"
    await state.clear()

    await bot.send_message(
        admin_id,
        f"✅ Пользователю <code>{target_id}</code> выдан {label} {dur_text}.",
        parse_mode=ParseMode.HTML,
        reply_markup=get_main_keyboard(admin_id)
    )
    try:
        await bot.send_message(
            target_id,
            f"🎉 Тебе выдан статус {label} {dur_text}!",
            parse_mode=ParseMode.HTML
        )
    except Exception:
        pass

@dp.callback_query(GrantStatusState.waiting_for_duration, F.data.startswith("grant_dur_"))
async def adm_grant_status_dur_cb(callback: types.CallbackQuery, state: FSMContext):
    if not is_admin_mode(callback.from_user.id): return await callback.answer()
    days = int(callback.data.replace("grant_dur_", ""))
    await callback.answer()
    await _finish_grant_status(callback.message, callback.from_user.id, state, days if days > 0 else None)

@dp.message(GrantStatusState.waiting_for_duration)
async def adm_grant_status_dur_msg(m: types.Message, state: FSMContext):
    if not is_admin_mode(m.from_user.id): return
    if not m.text:
        return await m.answer("⚠️ Введи количество дней числом (или 0 для выдачи навсегда):")
    txt = m.text.strip()
    if txt == "/cancel":
        await state.clear()
        return await m.answer("Отменено.", reply_markup=get_main_keyboard(m.from_user.id))
    if not txt.isdigit():
        return await m.answer("⚠️ Введи количество дней числом (например, 7 или 0 — навсегда):")
    days = int(txt)
    await _finish_grant_status(m, m.from_user.id, state, days if days > 0 else None)

@dp.callback_query(F.data == "adm_revoke_menu")
async def adm_revoke_menu(callback: types.CallbackQuery, state: FSMContext):
    if not is_admin_mode(callback.from_user.id): return await callback.answer()
    builder = InlineKeyboardBuilder()
    builder.button(text="⚡ Забрать запросы", callback_data="adm_revoke_requests")
    builder.button(text="💎 Забрать Premium", callback_data="adm_revoke_premium")
    builder.button(text="👑 Забрать VIP", callback_data="adm_revoke_vip")
    builder.adjust(1)
    await callback.message.answer("➖ <b>Что забрать у пользователя?</b>", reply_markup=builder.as_markup(), parse_mode=ParseMode.HTML)
    await callback.answer()

@dp.callback_query(F.data.in_({"adm_revoke_requests", "adm_revoke_premium", "adm_revoke_vip"}))
async def adm_revoke_start(callback: types.CallbackQuery, state: FSMContext):
    if not is_admin_mode(callback.from_user.id): return await callback.answer()
    rtype = callback.data.replace("adm_revoke_", "")
    labels = {"requests": "⚡ Запросы", "premium": "💎 Premium", "vip": "👑 VIP"}
    await state.update_data(revoke_type=rtype)
    await state.set_state(RevokeAccessState.waiting_for_user_id)
    await callback.message.answer(
        f"➖ Снятие: <b>{labels[rtype]}</b>\n\nВведи <b>ID пользователя</b> (или /cancel):",
        parse_mode=ParseMode.HTML
    )
    await callback.answer()

@dp.message(RevokeAccessState.waiting_for_user_id)
async def adm_revoke_user(m: types.Message, state: FSMContext):
    if not is_admin_mode(m.from_user.id): return
    if not m.text:
        return await m.answer("⚠️ Введи числовой ID пользователя (или /cancel):")
    txt = m.text.strip()
    if txt == "/cancel":
        await state.clear()
        return await m.answer("Отменено.", reply_markup=get_main_keyboard(m.from_user.id))
    if not txt.isdigit():
        return await m.answer("⚠️ ID должен состоять из цифр. Попробуй ещё раз:")

    target_id = int(txt)
    data = await state.get_data()
    rtype = data.get("revoke_type")

    if rtype == "premium":
        user_premium.discard(target_id)
        user_premium_until.pop(target_id, None)
        save_state()
        await state.clear()
        await m.answer(f"✅ У пользователя <code>{target_id}</code> забран статус <b>💎 Premium</b>.", parse_mode=ParseMode.HTML, reply_markup=get_main_keyboard(m.from_user.id))
        try: await bot.send_message(target_id, "ℹ️ Администратор отозвал твой статус <b>💎 Premium</b>.", parse_mode=ParseMode.HTML)
        except Exception: pass
    elif rtype == "vip":
        user_vip.discard(target_id)
        user_vip_until.pop(target_id, None)
        user_premium.discard(target_id)
        user_premium_until.pop(target_id, None)
        save_state()
        await state.clear()
        await m.answer(f"✅ У пользователя <code>{target_id}</code> забран статус <b>👑 VIP</b>.", parse_mode=ParseMode.HTML, reply_markup=get_main_keyboard(m.from_user.id))
        try: await bot.send_message(target_id, "ℹ️ Администратор отозвал твой статус <b>👑 VIP</b>.", parse_mode=ParseMode.HTML)
        except Exception: pass
    else:
        cur_extra = user_extra_requests.get(target_id, 0)
        cur_left = get_requests_left(target_id)
        await state.update_data(revoke_target_id=target_id)
        await state.set_state(RevokeAccessState.waiting_for_req_amount)
        await m.answer(
            f"👤 Пользователь: <code>{target_id}</code>\n"
            f"• Доп. запросов: <b>{cur_extra}</b> (всего доступно: <b>{cur_left}</b>)\n\n"
            f"Введи количество запросов, которое нужно забрать (или <code>all</code>, чтобы обнулить все):",
            parse_mode=ParseMode.HTML
        )

@dp.message(RevokeAccessState.waiting_for_req_amount)
async def adm_revoke_req_amount(m: types.Message, state: FSMContext):
    if not is_admin_mode(m.from_user.id): return
    if not m.text:
        return await m.answer("⚠️ Введи число запросов или all:")
    txt = m.text.strip().lower()
    if txt == "/cancel":
        await state.clear()
        return await m.answer("Отменено.", reply_markup=get_main_keyboard(m.from_user.id))
    data = await state.get_data()
    target_id = data.get("revoke_target_id")
    if not target_id:
        await state.clear()
        return

    if txt == "all":
        user_extra_requests[target_id] = 0
        user_daily_usage[target_id] = {"reset_time": datetime.now().isoformat(), "used": get_daily_limit(target_id)}
        removed_label = "все доступные запросы"
    elif txt.isdigit() and int(txt) > 0:
        amt = int(txt)
        cur_extra = user_extra_requests.get(target_id, 0)
        if cur_extra >= amt:
            user_extra_requests[target_id] = cur_extra - amt
        else:
            rem = amt - cur_extra
            user_extra_requests[target_id] = 0
            used_now = get_daily_usage(target_id)
            user_daily_usage[target_id]["used"] = min(get_daily_limit(target_id), used_now + rem)
        removed_label = f"<b>{amt}</b> запросов"
    else:
        return await m.answer("⚠️ Введи положительное число или <code>all</code>:", parse_mode=ParseMode.HTML)

    save_state()
    await state.clear()
    await m.answer(f"✅ У пользователя <code>{target_id}</code> списано: {removed_label}.", parse_mode=ParseMode.HTML, reply_markup=get_main_keyboard(m.from_user.id))
    try: await bot.send_message(target_id, f"ℹ️ Администратор списал у тебя {removed_label}.", parse_mode=ParseMode.HTML)
    except Exception: pass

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
    if app_name not in all_accounts_data:
        return await callback.answer("Аккаунт не найден.", show_alert=True)
    user_selected_app[callback.from_user.id] = app_name
    connected_client = await get_client(app_name, message=None, allow_qr=False)
    disp_name = all_accounts_data[app_name].get("NAME", app_name)
    if connected_client is not None or app_name in registered_accounts:
        await callback.message.edit_text(
            f"✅ Выбран аккаунт <b>{disp_name}</b> (<code>{app_name}</code>) — подключён.",
            parse_mode=ParseMode.HTML
        )
    else:
        await callback.message.edit_text(
            f"⚠️ Выбран аккаунт <b>{disp_name}</b> (<code>{app_name}</code>), но он <b>не подключён</b>.\n\n"
            f"<b>Как зарегистрировать аккаунт:</b>\n"
            f"1. Открой раздел <b>⚙️ Приложение (аккаунты)</b>.\n"
            f"2. Нажми <b>🔑 По коду: {app_name}</b> (введи номер телефона, код из Telegram и при необходимости 2FA-пароль) "
            f"либо <b>📷 QR: {app_name}</b> и отсканируй QR-код в Telegram.",
            parse_mode=ParseMode.HTML
        )
    await callback.answer()

@dp.callback_query(F.data.startswith("qr_acc_"))
async def qr_acc_callback(callback: types.CallbackQuery):
    if not is_admin_mode(callback.from_user.id): return await callback.answer()
    acc_name = callback.data.replace("qr_acc_", "")
    await callback.answer()
    msg = callback.message.model_copy(update={"from_user": callback.from_user})
    await get_client(acc_name, message=msg, allow_qr=True)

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
    if not m.text: return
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
    if not m.text: return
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
    if not m.text: return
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
    await callback.message.answer("🎁 Введи название промокода (или /cancel):")
    await state.set_state(PromoCreateState.waiting_for_code)
    await callback.answer()

@dp.message(PromoCreateState.waiting_for_code)
async def adm_promo_code(m: types.Message, state: FSMContext):
    if not is_admin_mode(m.from_user.id): return
    if not m.text:
        return await m.answer("⚠️ Введи название промокода текстом:")
    txt = m.text.strip()
    if txt == "/cancel":
        await state.clear()
        return await m.answer("Отменено.", reply_markup=get_main_keyboard(m.from_user.id))
    code = txt.upper()
    await state.update_data(code=code)

    builder = InlineKeyboardBuilder()
    builder.button(text="⚡ Запросы", callback_data="promo_type_requests")
    builder.button(text="💎 Premium", callback_data="promo_type_premium")
    builder.button(text="👑 VIP", callback_data="promo_type_vip")
    builder.button(text="🏷 Скидка на запросы", callback_data="promo_type_discount_topup")
    builder.button(text="🏷 Скидка на Premium", callback_data="promo_type_discount_premium")
    builder.button(text="🏷 Скидка на VIP", callback_data="promo_type_discount_vip")
    builder.adjust(1)

    await state.set_state(PromoCreateState.waiting_for_reward_type)
    await m.answer(
        f"Промокод <code>{code}</code>.\nВыбери, что он будет выдавать:",
        parse_mode=ParseMode.HTML,
        reply_markup=builder.as_markup()
    )

@dp.callback_query(PromoCreateState.waiting_for_reward_type, F.data.startswith("promo_type_"))
async def adm_promo_reward_type(callback: types.CallbackQuery, state: FSMContext):
    if not is_admin_mode(callback.from_user.id): return await callback.answer()
    rtype = callback.data.replace("promo_type_", "")
    await state.update_data(reward_type=rtype)
    await callback.answer()
    if rtype == "requests":
        await state.set_state(PromoCreateState.waiting_for_requests)
        await callback.message.answer("⚡ Сколько запросов даёт промокод? (введи число):")
    elif rtype in ("premium", "vip"):
        label = "💎 Premium" if rtype == "premium" else "👑 VIP"
        await state.set_state(PromoCreateState.waiting_for_days)
        await callback.message.answer(f"{label} — на сколько дней выдавать? (введи число дней, или <code>0</code> — навсегда):", parse_mode=ParseMode.HTML)
    elif rtype.startswith("discount_"):
        target_labels = {
            "discount_topup": "покупку запросов",
            "discount_premium": "💎 Premium",
            "discount_vip": "👑 VIP"
        }
        await state.set_state(PromoCreateState.waiting_for_discount_percent)
        await callback.message.answer(f"🏷 Введи процент скидки на {target_labels[rtype]} (от 1 до 95):")

@dp.message(PromoCreateState.waiting_for_discount_percent)
async def adm_promo_discount_percent(m: types.Message, state: FSMContext):
    if not is_admin_mode(m.from_user.id): return
    if not m.text:
        return await m.answer("⚠️ Введи процент скидки числом (1–95):")
    txt = m.text.strip().replace("%", "")
    if txt == "/cancel":
        await state.clear()
        return await m.answer("Отменено.", reply_markup=get_main_keyboard(m.from_user.id))
    if not txt.isdigit() or not (1 <= int(txt) <= 95):
        return await m.answer("⚠️ Введи число от 1 до 95:")
    await state.update_data(discount=int(txt), req=0, days=0)
    await m.answer("🔢 Сколько активаций у промокода?")
    await state.set_state(PromoCreateState.waiting_for_activations)

@dp.message(PromoCreateState.waiting_for_requests)
async def adm_promo_req(m: types.Message, state: FSMContext):
    if not is_admin_mode(m.from_user.id): return
    if not m.text:
        return await m.answer("⚠️ Введи количество запросов числом:")
    txt = m.text.strip()
    if txt == "/cancel":
        await state.clear()
        return await m.answer("Отменено.", reply_markup=get_main_keyboard(m.from_user.id))
    if not txt.isdigit() or int(txt) <= 0:
        return await m.answer("⚠️ Введи положительное число:")
    await state.update_data(req=int(txt), days=0, discount=0)
    await m.answer("🔢 Сколько активаций у промокода?")
    await state.set_state(PromoCreateState.waiting_for_activations)

@dp.message(PromoCreateState.waiting_for_days)
async def adm_promo_days(m: types.Message, state: FSMContext):
    if not is_admin_mode(m.from_user.id): return
    if not m.text:
        return await m.answer("⚠️ Введи число дней:")
    txt = m.text.strip()
    if txt == "/cancel":
        await state.clear()
        return await m.answer("Отменено.", reply_markup=get_main_keyboard(m.from_user.id))
    if not txt.isdigit():
        return await m.answer("⚠️ Введи число дней (0 — навсегда):")
    await state.update_data(days=int(txt), req=0, discount=0)
    await m.answer("🔢 Сколько активаций у промокода?")
    await state.set_state(PromoCreateState.waiting_for_activations)

@dp.message(PromoCreateState.waiting_for_activations)
async def adm_promo_act(m: types.Message, state: FSMContext):
    if not is_admin_mode(m.from_user.id): return
    if not m.text:
        return await m.answer("⚠️ Введи количество активаций числом:")
    txt = m.text.strip()
    if txt == "/cancel":
        await state.clear()
        return await m.answer("Отменено.", reply_markup=get_main_keyboard(m.from_user.id))
    if not txt.isdigit() or int(txt) <= 0:
        return await m.answer("⚠️ Введи положительное число:")
    await state.update_data(act=int(txt))
    await m.answer("📢 ID каналов для подписки через запятую (или <code>skip</code>):", parse_mode=ParseMode.HTML)
    await state.set_state(PromoCreateState.waiting_for_channels)

@dp.message(PromoCreateState.waiting_for_channels)
async def adm_promo_channels(m: types.Message, state: FSMContext):
    if not is_admin_mode(m.from_user.id): return
    if not m.text:
        return await m.answer("⚠️ Введи ID каналов через запятую или skip:")
    txt = m.text.strip()
    if txt == "/cancel":
        await state.clear()
        return await m.answer("Отменено.", reply_markup=get_main_keyboard(m.from_user.id))
    data = await state.get_data()
    if txt.lower() == "skip":
        channels = []
    else:
        try:
            channels = [int(c.strip()) for c in txt.split(",") if c.strip()]
        except ValueError:
            return await m.answer("⚠️ Некорректный ID канала. Введи числовые ID через запятую (например: <code>-1001234567890</code>) или <code>skip</code>:", parse_mode=ParseMode.HTML)

    rtype = data.get("reward_type", "requests")
    PROMOCODES[data["code"]] = {
        "type": rtype,
        "req": data.get("req", 0),
        "days": data.get("days", 0),
        "discount": data.get("discount", 0),
        "activations": data["act"],
        "used_by": [],
        "channels": channels
    }
    save_state()

    if rtype == "requests":
        reward_desc = f"+{data.get('req', 0)} запросов"
    elif rtype == "premium":
        d = data.get("days", 0)
        reward_desc = f"💎 Premium ({f'{d} дн.' if d > 0 else 'навсегда'})"
    elif rtype == "vip":
        d = data.get("days", 0)
        reward_desc = f"👑 VIP ({f'{d} дн.' if d > 0 else 'навсегда'})"
    elif rtype == "discount_topup":
        reward_desc = f"🏷 Скидка -{data.get('discount', 0)}% на запросы"
    elif rtype == "discount_premium":
        reward_desc = f"🏷 Скидка -{data.get('discount', 0)}% на Premium"
    else:
        reward_desc = f"🏷 Скидка -{data.get('discount', 0)}% на VIP"

    await m.answer(
        f"✅ Промокод <code>{data['code']}</code> создан!\n"
        f"Награда: <b>{reward_desc}</b>\n"
        f"Активаций: <b>{data['act']}</b>",
        parse_mode=ParseMode.HTML,
        reply_markup=get_main_keyboard(m.from_user.id)
    )
    await state.clear()

def _apply_promo_reward(user_id: int, code: str, promo: dict) -> str:
    ptype = promo.get("type", "requests")
    if ptype == "premium":
        promo.setdefault("used_by", []).append(user_id)
        days = int(promo.get("days", 0))
        grant_user_status(user_id, "premium", days if days > 0 else None)
        return f"💎 Статус <b>Premium</b> ({f'на {days} дн.' if days > 0 else 'навсегда'})"
    elif ptype == "vip":
        promo.setdefault("used_by", []).append(user_id)
        days = int(promo.get("days", 0))
        grant_user_status(user_id, "vip", days if days > 0 else None)
        return f"👑 Статус <b>VIP</b> ({f'на {days} дн.' if days > 0 else 'навсегда'})"
    elif ptype in ("discount_topup", "discount_premium", "discount_vip"):
        target = ptype.replace("discount_", "")
        pct = int(promo.get("discount", 0))
        user_active_discounts.setdefault(user_id, {})[target] = {"code": code, "percent": pct}
        save_state()
        labels = {
            "topup": "покупку запросов",
            "premium": "💎 Premium",
            "vip": "👑 VIP"
        }
        return f"🏷 Скидка <b>-{pct}%</b> на {labels[target]} (применится при следующей оплате)"
    else:
        promo.setdefault("used_by", []).append(user_id)
        req = int(promo.get("req", 0))
        user_extra_requests[user_id] = user_extra_requests.get(user_id, 0) + req
        save_state()
        return f"<b>+{req} запросов</b>"

@dp.message(PromoActivateState.waiting_for_code)
async def promo_enter(m: types.Message, state: FSMContext):
    if is_banned(m.from_user.id): return
    if not m.text:
        return await m.answer("⚠️ Введи промокод текстом (или /cancel):")
    if m.text.strip() == "/cancel":
        await state.clear()
        return await m.answer("Отменено.", reply_markup=get_main_keyboard(m.from_user.id))
    code = m.text.strip().upper(); promo = PROMOCODES.get(code)
    if not promo:
        await state.clear()
        return await m.answer("❌ Промокод не найден.", reply_markup=get_main_keyboard(m.from_user.id))
    if m.from_user.id in promo.get("used_by", []):
        await state.clear()
        return await m.answer("❌ Уже использован.", reply_markup=get_main_keyboard(m.from_user.id))
    if len(promo.get("used_by", [])) >= promo.get("activations", 0):
        await state.clear()
        return await m.answer("активации промокода исчерпаны/промокод истек⛔", reply_markup=get_main_keyboard(m.from_user.id))
    if promo.get("channels"):
        not_subbed = []
        for ch in promo["channels"]:
            try:
                member = await bot.get_chat_member(ch, m.from_user.id)
                if member.status in [ChatMemberStatus.LEFT, ChatMemberStatus.KICKED]: not_subbed.append(ch)
            except Exception:
                not_subbed.append(ch)
        if not_subbed:
            builder = InlineKeyboardBuilder()
            for ch in not_subbed: builder.button(text="📢 Подписаться", url=f"https://t.me/{str(ch).replace('-100', '')}")
            builder.button(text="✅ Проверить", callback_data=f"check_promo_{code}")
            builder.button(text="⏭️ Пропустить", callback_data=f"skip_promo_{code}")
            builder.adjust(1); await m.answer("⚠️ Подпишись:", reply_markup=builder.as_markup()); await state.clear(); return
    reward_text = _apply_promo_reward(m.from_user.id, code, promo)
    save_state()
    await m.answer(f"🎉 Промокод активирован! Начислено: {reward_text}.", parse_mode=ParseMode.HTML, reply_markup=get_main_keyboard(m.from_user.id))
    await state.clear()

@dp.callback_query(F.data.startswith("check_promo_"))
async def promo_check(callback: types.CallbackQuery):
    code = callback.data.replace("check_promo_", ""); promo = PROMOCODES.get(code)
    if not promo: return await callback.answer("Ошибка", show_alert=True)
    if callback.from_user.id in promo.get("used_by", []): return await callback.answer("Уже использован", show_alert=True)
    if len(promo.get("used_by", [])) >= promo.get("activations", 0): return await callback.answer("активации промокода исчерпаны/промокод истек⛔", show_alert=True)
    not_subbed = []
    for ch in promo.get("channels", []):
        try:
            member = await bot.get_chat_member(ch, callback.from_user.id)
            if member.status in [ChatMemberStatus.LEFT, ChatMemberStatus.KICKED]: not_subbed.append(ch)
        except Exception:
            not_subbed.append(ch)
    if not_subbed: return await callback.answer("❌ Не подписан!", show_alert=True)
    reward_text = _apply_promo_reward(callback.from_user.id, code, promo)
    save_state()
    await callback.message.edit_text(f"🎉 Промокод активирован! Начислено: {reward_text}.", parse_mode=ParseMode.HTML); await callback.answer()

@dp.callback_query(F.data.startswith("skip_promo_"))
async def skip_promo(callback: types.CallbackQuery):
    code = callback.data.replace("skip_promo_", ""); promo = PROMOCODES.get(code)
    if not promo: return await callback.answer("Ошибка", show_alert=True)
    if callback.from_user.id in promo.get("used_by", []): return await callback.answer("Уже использован", show_alert=True)
    if len(promo.get("used_by", [])) >= promo.get("activations", 0): return await callback.answer("активации промокода исчерпаны/промокод истек⛔", show_alert=True)
    reward_text = _apply_promo_reward(callback.from_user.id, code, promo)
    save_state()
    await callback.message.edit_text(f"🎉 Промокод активирован! Начислено: {reward_text}.", parse_mode=ParseMode.HTML); await callback.answer()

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
    banned_list_str = ", ".join(str(uid) for uid in sorted(BANNED_USERS)) or "пусто"
    builder = InlineKeyboardBuilder()
    builder.button(text="🚫 Забанить", callback_data="adm_ban_user")
    builder.button(text="✅ Разбанить", callback_data="adm_unban_user")
    builder.adjust(1)
    await callback.message.answer(
        f"🚫 <b>Управление банами</b>\n\nСейчас в бане: <code>{banned_list_str}</code>",
        parse_mode=ParseMode.HTML,
        reply_markup=builder.as_markup()
    )
    await callback.answer()

@dp.callback_query(F.data == "adm_ban_user")
async def adm_ban_start(callback: types.CallbackQuery, state: FSMContext):
    await callback.message.answer("Введи ID для бана:")
    await state.set_state(BanState.waiting_for_ban_id)
    await callback.answer()

@dp.message(BanState.waiting_for_ban_id)
async def adm_ban_process(m: types.Message, state: FSMContext):
    if not is_admin_mode(m.from_user.id): return
    if not m.text:
        return await m.answer("ID числом.")
    try:
        tid = int(m.text.strip())
        if tid in ADMIN_IDS:
            await m.answer("❌ Нельзя забанить администратора.", reply_markup=get_main_keyboard(m.from_user.id))
        else:
            BANNED_USERS.add(tid)
            save_state()
            await m.answer(f"✅ Пользователь <code>{tid}</code> добавлен в бан-лист.", parse_mode=ParseMode.HTML, reply_markup=get_main_keyboard(m.from_user.id))
    except Exception:
        await m.answer("ID числом.")
    await state.clear()

@dp.callback_query(F.data == "adm_unban_user")
async def adm_unban_start(callback: types.CallbackQuery, state: FSMContext):
    await callback.message.answer("Введи ID для разбана:")
    await state.set_state(UnbanState.waiting_for_unban_id)
    await callback.answer()

@dp.message(UnbanState.waiting_for_unban_id)
async def adm_unban_process(m: types.Message, state: FSMContext):
    if not is_admin_mode(m.from_user.id): return
    if not m.text:
        return await m.answer("ID числом.")
    try:
        tid = int(m.text.strip())
        if tid in BANNED_USERS:
            BANNED_USERS.remove(tid)
            save_state()
            await m.answer(f"✅ Пользователь <code>{tid}</code> убран из бан-листа.", parse_mode=ParseMode.HTML, reply_markup=get_main_keyboard(m.from_user.id))
        else:
            await m.answer("Не в бан-листе.", reply_markup=get_main_keyboard(m.from_user.id))
    except Exception:
        await m.answer("ID числом.")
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
    promo_lines = []
    if PROMOCODES:
        promo_lines.append(f"\n\n🎟 <b>Промокоды ({len(PROMOCODES)}):</b>")
        for c, p in PROMOCODES.items():
            promo_lines.append(_format_promo_summary(c, p))
    else:
        promo_lines.append("\n\n🎟 <b>Промокоды:</b> пока не созданы")

    text = (
        f"📊 <b>Статистика бота</b>\n"
        f"────────────────────────\n"
        f"👥 Юзеров: <b>{len(all_users)}</b>\n"
        f"💎 Premium: <b>{len(user_premium)}</b>\n"
        f"👑 VIP: <b>{len(user_vip)}</b>\n"
        f"⚡ Докуплено запросов: <b>{sum(user_extra_requests.values())}</b>\n"
        f"📸 TikTok заявок: <b>{stats['total_tiktok_requests']}</b>"
        + "\n".join(promo_lines)
    )
    for j in range(0, len(text), 4000):
        await callback.message.answer(text[j:j+4000], parse_mode=ParseMode.HTML)
    await callback.answer()

@dp.callback_query(F.data == "adm_broadcast")
async def adm_broadcast_start(callback: types.CallbackQuery, state: FSMContext):
    await callback.message.answer("📢 Отправь текст:"); await state.set_state(BroadcastState.waiting_for_message); await callback.answer()

@dp.message(BroadcastState.waiting_for_message)
async def adm_broadcast_send(m: types.Message, state: FSMContext):
    await state.clear(); status = await m.answer("⏳ Рассылка..."); s, f = 0, 0
    for uid in all_users:
        if is_banned(uid): continue
        try: await m.copy_to(uid); s += 1; await asyncio.sleep(0.05)
        except Exception: f += 1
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
