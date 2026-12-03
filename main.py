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
user_selected_app = {}
user_prompts = {}
user_counts = {}
user_settings = {}
user_length_mode = {}
user_with_digits = {} 
admin_reply_state = {} 
pending_referrals = {}
TEMP_DIGITS_CHOICE = {} 

PROMOCODES = {}
user_requests_for_tiktok = {}
tiktok_media_groups = {}

MESSAGES = {
    "1": "👋 <b>Добро пожаловать!</b>\n\nТы в лучшем боте для генерации юзернеймов <b>Spookyelite</b>.",
    "2": "⚖️ <b>Оценка юзернеймов</b>\n\nНапиши ник, и я скажу его ценность.",
    "3": "📸 <b>TikTok Задания</b>"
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
    "👤 Профиль",
    "🎁 Рефералы",
    "📸 TikTok Задания",
    "⚡ Купить запросы",
    "💎 Донат",
    "🛠 Админ-панель",
}

class PromptState(StatesGroup): waiting_for_prompt = State()
class AddAccState(StatesGroup): waiting_for_api_id = State(); waiting_for_api_hash = State(); waiting_for_phone = State(); waiting_for_code = State()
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

def _apply_state(data):
    global user_premium, user_vip, user_extra_requests, user_daily_usage, user_prompts, user_settings, user_referrals, referred_by, user_referrals_lvl2, all_users, stats, account_checks, pending_referrals, BANNED_USERS, PROMOCODES, MESSAGES, MESSAGES_PHOTOS, user_referral_stats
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
    all_users = set(data.get("all_users", []))
    stats.update(data.get("stats", {}))
    if "checks" in data: account_checks.update(data["checks"])
    if "banned" in data: BANNED_USERS = set(data["banned"])
    if "promocodes" in data: PROMOCODES = data["promocodes"]
    if "messages" in data: MESSAGES.update(data["messages"])
    if "messages_photos" in data: MESSAGES_PHOTOS.update(data["messages_photos"])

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
            "all_users": list(all_users), "stats": stats, "checks": account_checks,
            "banned": list(BANNED_USERS), "promocodes": PROMOCODES,
            "messages": MESSAGES, "messages_photos": MESSAGES_PHOTOS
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
    if is_admin_mode(user_id): builder.row(KeyboardButton(text="🛠 Админ-панель"))
    return builder.as_markup(resize_keyboard=True)

def get_eval_again_keyboard():
    builder = InlineKeyboardBuilder()
    builder.button(text="🔄 Оценить ещё", callback_data="eval_again")
    builder.adjust(1)
    return builder.as_markup()

def get_generate_keyboard(user_id: int):
    builder = InlineKeyboardBuilder()
    builder.button(text="5 букв ✅" if is_premium(user_id) else "5 букв 🔒", callback_data="len_5")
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
        builder.button(text=f"{req} запросов — {calc_stars_for_requests(req)} ⭐", callback_data=f"topup_buy_{req}")
    builder.button(text="✏️ Своё количество", callback_data="topup_custom")
    builder.adjust(1)
    return builder.as_markup()

def generate_username_by_luck(target_length: int, vip_bonus: bool, with_digits: bool = False) -> str:
    vowels = "aeiouy"
    consonants = "bcdfghjklmnpqrstvwxz"
    if random.random() < (0.35 if vip_bonus else 0.05):
        chars = vowels * 2 + consonants
        name = "".join(random.choices(chars, k=target_length))
        if with_digits and random.random() < 0.3: name = name[:-1] + str(random.randint(0,9))
        return name
    chars = vowels + consonants * 4 + ("0123456789" if with_digits else "")
    return "".join(random.choices(chars, k=target_length))

def generate_nick_batch(count: int, length_mode: str, with_digits: bool, is_admin_user: bool, is_vip_user: bool) -> list[str]:
    lengths = [5] if length_mode == "len_5" else ([6, 7] if length_mode == "len_6_7" else list(range(9, 13)))
    result, seen, attempts = [], set(), 0
    while len(result) < count and attempts < count * 50:
        attempts += 1
        L = random.choice(lengths)
        if is_admin_user: nick = "".join(random.choices("aeiouybcdfghjklmnpqrstvwxz", k=L))
        else: nick = generate_username_by_luck(L, is_vip_user, with_digits)
        if nick not in seen: seen.add(nick); result.append(nick)
    return result

BRAND_PATTERN = re.compile(
    r'(durov|telegram|tiktok|google|apple|microsoft|ton|crypto|bitcoin|btc|eth|nft|'
    r'elite|spooky|king|queen|boss|lord|god|angel|demon|dark|night|shadow|ghost|wolf|'
    r'fox|bear|lion|tiger|dragon|star|moon|sun|sky|fire|ice|gold|silver|diamond|vip|'
    r'pro|top|best|rich|cash|money|bank|pay|coin|wallet|market|shop|store|game|play|'
    r'music|art|film|news|club|team|gang|clan|squad|alex|ivan|max|mark|elon|musk|pavel)'
)

def estimate_ton_price(username: str, score: int) -> str:
    clean = username.lower().replace("@", "").strip()
    length = max(1, len(clean))
    vowels = sum(1 for c in clean if c in "aeiouy")
    consonants = sum(1 for c in clean if c in "bcdfghjklmnpqrstvwxz")
    digits = sum(1 for c in clean if c.isdigit())

    # База от длины
    if length <= 3:
        price = 450.0
    elif length == 4:
        price = 180.0
    elif length == 5:
        price = 75.0
    elif length in (6, 7):
        price = 25.0
    elif length <= 9:
        price = 8.0
    else:
        price = 3.0

    # Бренд / узнаваемость
    if BRAND_PATTERN.search(clean):
        price *= 2.4

    # Читаемость и произносимость
    readability_ratio = vowels / length
    if 0.25 <= readability_ratio <= 0.65 and vowels >= 1:
        price *= 1.35
    elif vowels == 0 and length > 3:
        price *= 0.45

    alternations = sum(
        1 for i in range(length - 1)
        if clean[i].isalpha() and clean[i + 1].isalpha()
        and ((clean[i] in "aeiouy") != (clean[i + 1] in "aeiouy"))
    )
    if length >= 4 and alternations >= length - 2:
        price *= 1.3

    # Итоговый балл
    price *= (0.55 + score * 0.1)

    # Штрафы за цифры и символы
    if digits > 0:
        price *= max(0.2, 0.75 ** digits)
    if "_" in clean:
        price *= 0.65
    if consonants > length * 0.8 and length > 4:
        price *= 0.6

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
    score = 4
    reasons = []

    if re.search(r'(scam|fraud|porno|porn|sex|nazi|hitler|drugs|meth|cocaine)', username):
        score -= 5; reasons.append("❌ Запрещённая тематика")

    if BRAND_PATTERN.search(username):
        score += 3; reasons.append("🔥 Узнаваемое слово / бренд / имя")

    if length <= 4:
        score += 4; reasons.append("✅ Ультра-короткий ник")
    elif length == 5:
        score += 3; reasons.append("✅ Идеальная длина")
    elif length in (6, 7):
        score += 2; reasons.append("✅ Хорошая длина")
    elif length <= 9:
        score += 0
    else:
        score -= 2; reasons.append("⚠️ Слишком длинный")

    if vowels == 0:
        score -= 4; reasons.append("❌ Нет гласных")
    elif vowels == 1 and length > 4:
        score -= 1; reasons.append("⚠️ Мало гласных")
    elif vowels >= 2:
        score += 1; reasons.append("✅ Хорошо читается")

    alternations = 0
    for i in range(len(username) - 1):
        c1_v = username[i] in "aeiouy"
        c2_v = username[i + 1] in "aeiouy"
        if username[i].isalpha() and username[i + 1].isalpha() and c1_v != c2_v:
            alternations += 1
    if length >= 4 and alternations >= length - 2:
        score += 2; reasons.append("✅ Плавное звучание")

    if any(c in username for c in "xzjq"):
        score -= 1; reasons.append("⚠️ Редкие буквы (x/z/j/q)")

    if digits > 0:
        score -= 3; reasons.append("❌ Есть цифры")
    if "_" in username:
        score -= 2; reasons.append("⚠️ Есть нижнее подчёркивание")
    if re.search(r'(.)\1{2,}', username):
        score -= 2; reasons.append("⚠️ Повторы букв")
    if re.search(r'[bcdfghjklmnpqrstvwxz]{4,}', username):
        score -= 3; reasons.append("❌ Скопление согласных")

    if username.isalpha():
        score += 1

    score = max(1, min(10, score))
    return score, "\n".join(reasons)

def build_eval_card_image(username: str, score: int, ton_price: str) -> bytes | None:
    if not PIL_AVAILABLE:
        return None
    try:
        w, h = 1000, 520
        img = Image.new("RGB", (w, h), (16, 18, 27))
        draw = ImageDraw.Draw(img)

        # Акцентные полосы и рамка
        draw.rectangle([24, 24, w - 24, h - 24], outline=(67, 97, 238), width=3)
        draw.rectangle([24, 24, w - 24, 92], fill=(28, 33, 51))

        font_header = ImageFont.load_default()
        font_title = ImageFont.load_default()
        font_stat = ImageFont.load_default()
        for font_path in (
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        ):
            if os.path.exists(font_path):
                font_header = ImageFont.truetype(font_path, 28)
                font_title = ImageFont.truetype(font_path, 64)
                font_stat = ImageFont.truetype(font_path, 38)
                break

        draw.text((54, 42), "SPOOKYELITE  •  USERNAME EVALUATION", fill=(142, 160, 255), font=font_header)
        draw.text((54, 135), f"@{username}", fill=(255, 255, 255), font=font_title)

        score_color = (74, 222, 128) if score >= 7 else ((250, 204, 21) if score >= 4 else (248, 113, 113))
        draw.rounded_rectangle([54, 255, 470, 445], radius=18, fill=(24, 29, 46), outline=(52, 62, 95), width=2)
        draw.text((82, 282), "SCORE", fill=(156, 163, 175), font=font_header)
        draw.text((82, 335), f"{score} / 10", fill=score_color, font=font_stat)

        draw.rounded_rectangle([510, 255, 946, 445], radius=18, fill=(24, 29, 46), outline=(52, 62, 95), width=2)
        draw.text((538, 282), "EST. VALUE", fill=(156, 163, 175), font=font_header)
        draw.text((538, 335), f"{ton_price} TON", fill=(56, 189, 248), font=font_stat)

        buf = io.BytesIO()
        img.save(buf, format="PNG")
        return buf.getvalue()
    except Exception:
        return None

async def search_fragment_similar(username: str) -> str:
    clean = re.sub(r'[^a-zA-Z0-9_]', '', username.lower().replace("@", "").strip())
    if not clean:
        return ""

    queries = [clean]
    if len(clean) >= 5:
        queries.append(clean[:-1])
    if len(clean) >= 6:
        queries.append(clean[:-2])

    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    }

    found_items = {}
    try:
        timeout = aiohttp.ClientTimeout(total=8)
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
        price_str = f"<b>{price} TON</b>" if price != "—" else "нет цены"
        status_str = f" ({status})" if status else ""
        lines.append(f"• <code>@{nick}</code> — {price_str}{status_str}")
    return "\n".join(lines)

async def get_client(client_name: str, message: types.Message = None) -> TelegramClient:
    global clients
    if client_name in clients: return clients[client_name]
    if client_name not in all_accounts_data: return None
    data = all_accounts_data[client_name]
    session_path = os.path.join("/data", "main_belarus_1_session" if client_name == "main" else f"session_{client_name}")
    client = TelegramClient(session_path, data["API_ID"], data["API_HASH"])
    await client.connect()
    if await client.is_user_authorized():
        clients[client_name] = client; return client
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
                clients[client_name] = client; return client
            except asyncio.TimeoutError: await message.answer("⏰ Время вышло."); await client.disconnect(); return None
        except Exception as e: await message.answer(f"❌ Ошибка: {e}"); await client.disconnect(); return None
    else: await client.disconnect(); return None

async def check_username_via_tg(username: str, client_name: str) -> tuple[bool, str]:
    global account_checks
    if account_checks.get(client_name, 0) >= SAFE_LIMIT: return False, f"🚨 Лимит безопасности аккаунта {client_name} исчерпан."
    tg_client = clients.get(client_name)
    if not tg_client: return False, f"🚨 Ошибка: аккаунт не подключен."
    if username.endswith('_bot'): return False, f"❌ @{username} — занят (бот)"
    try:
        await tg_client(functions.contacts.ResolveUsernameRequest(username=username))
        account_checks[client_name] += 1; save_state(); return False, f"❌ @{username} — занят"
    except UsernameNotOccupiedError:
        account_checks[client_name] += 1; save_state(); return True, f"✅ @{username} — СВОБОДЕН"
    except UsernamePurchaseAvailableError:
        account_checks[client_name] += 1; save_state(); return False, f"💎 @{username} — Fragment"
    except UsernameInvalidError:
        account_checks[client_name] += 1; save_state(); return False, f"❌ @{username} — занят"
    except FloodWaitError as e: return False, f"🚨 FloodWait! {e.seconds} сек."
    except Exception as e: return False, f"🚨 Ошибка ({type(e).__name__})"

async def run_generation_for_user(message: types.Message, count_to_request: int, length_mode: str, with_digits: bool):
    user_id = message.from_user.id
    available_accounts = [name for name in all_accounts_data.keys() if account_checks.get(name, 0) < SAFE_LIMIT]
    if not available_accounts: return await message.answer("⛔️ Все аккаунты исчерпали безопасный лимит проверок.")
    client_name = user_selected_app.get(user_id)
    if not client_name or account_checks.get(client_name, 0) >= SAFE_LIMIT:
        client_name = available_accounts[0]; user_selected_app[user_id] = client_name
    if not await get_client(client_name, message): return
    names = generate_nick_batch(count_to_request, length_mode, with_digits, is_admin_mode(user_id), is_vip(user_id))
    status_msg = await message.answer(f"🔍 Проверяю {len(names)} ников...")
    free_results, all_results = [], []
    for i, name in enumerate(names):
        if account_checks.get(client_name, 0) >= SAFE_LIMIT:
            next_acc = next((acc for acc in available_accounts if account_checks.get(acc, 0) < SAFE_LIMIT), None)
            if next_acc: client_name = next_acc; user_selected_app[user_id] = client_name; await get_client(client_name, message)
            else: break
        is_free, res_text = await check_username_via_tg(name, client_name)
        if "FloodWait" in res_text: break
        all_results.append(res_text)
        if is_free: free_results.append(res_text)
        try: await status_msg.edit_text(f"🔍 Проверяю {i+1}/{len(names)}: @{name}\n✅ Свободных: {len(free_results)}")
        except Exception: pass
        await asyncio.sleep(1.2)
    if is_admin_mode(user_id):
        final_msg = f"📊 <b>Найдено {len(free_results)} свободных:</b>\n\n"
        if not free_results: final_msg += "Свободных ников не найдено.\n\n"
        else:
            for res in free_results:
                nick = res.split("@")[1].split(" ")[0]
                score, details = await evaluate_username(nick)
                ton_price = estimate_ton_price(nick, score)
                final_msg += f"⭐ <b>@{nick}</b> — Оценка: {score}/10 (~{ton_price} TON)\n<i>{details}</i>\n\n"
        final_msg += f"\n📋 <b>Лог:</b>\n" + "\n".join(all_results)
        for j in range(0, len(final_msg), 4000):
            try: await message.answer(final_msg[j:j+4000], parse_mode=ParseMode.HTML)
            except: await message.answer(final_msg[j:j+4000])
    else:
        final_msg = "🎲 <b>Результаты генерации:</b>\n\n"
        if not free_results: final_msg += "К сожалению, свободных ников не найдено."
        else:
            for res in free_results:
                nick = res.split("@")[1].split(" ")[0]
                score, _ = await evaluate_username(nick)
                ton_price = estimate_ton_price(nick, score)
                final_msg += f"👤 <b>@{nick}</b>\n📈 Ценность: <b>{score}/10</b> (~{ton_price} TON)\n\n"
        for j in range(0, len(final_msg), 4000): await message.answer(final_msg[j:j+4000], parse_mode=ParseMode.HTML)

@dp.message(Command("start"))
async def start(m: types.Message, state: FSMContext):
    if is_banned(m.from_user.id): return
    await state.clear()
    user_id = m.from_user.id
    is_new = user_id not in all_users
    if is_new: all_users.add(user_id); save_state()
    
    args = m.text.split()
    if len(args) > 1 and args[1].startswith("ref_") and user_id not in referred_by:
        ref_id = int(args[1].replace("ref_", ""))
        if ref_id != user_id and is_new:
            referred_by[user_id] = ref_id
            pending_referrals[user_id] = ref_id
            save_state()
            try: await bot.send_message(ref_id, "🎉 Твой друг перешёл по ссылке!\n\nЗапросы засчитаются, когда он потратит свой дневной лимит.")
            except: pass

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

# ИСПРАВЛЕННАЯ ФУНКЦИЯ ПРОФИЛЯ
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

    # БЕЗОПАСНЫЙ ПОДСЧЕТ РЕФЕРАЛОВ (фикс бага TypeError)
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

    profile_text = (
        f"👤 <b>ТВОЙ ПРОФИЛЬ</b>\n"
        f"━━━━━━━━━━━━━━━\n\n"
        f"🆔 ID: <code>{user_id}</code>\n"
        f"📊 Запросов осталось: <b>{left_text}</b>\n"
        f"📈 Использовано за период: <b>{used}</b>\n"
        f"🎯 Дневной лимит: <b>{limit_text}</b>\n"
        f"💎 Статус: <b>{status}</b>\n\n"
        f"━━━━━━━━━━━━━━━\n"
        f"🎁 <b>РЕФЕРАЛЬНАЯ СИСТЕМА</b>\n\n"
        f"👤 Рефералы 1 уровня: <b>{lvl1_count}</b>\n"
        f"👥 Рефералы 2 уровня: <b>{lvl2_count}</b>\n"
        f"🤝 Заработано запросов: <b>{earned}</b>"
    )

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
    text = (
        f"🎁 <b>Реферальная система</b>\n\n"
        f"Приглашай друзей и получай процент с каждой их покупки:\n\n"
        f"<b>👤 1 уровень</b> — друг, который пришёл по твоей ссылке\n"
        f"<b>👥 2 уровень</b> — друг твоего друга\n\n"
        f"💰 <b>Сколько ты получаешь:</b>\n"
        f"1 уровень — <b>3 запроса</b> за его вход и <b>5 запросов</b> за покупку любого тарифа/пакета\n"
        f"2 уровень — <b>2 запроса</b> за любую покупку тарифа/пакета\n\n"
        f"🎁 Друг получает <b>2 запроса</b> за регистрацию по твоей ссылке.\n"
        f"<i>Реферал засчитывается только если он потратит лимит запросов.</i>\n\n"
        f"🔗 Твоя ссылка:\n<code>{ref_link}</code>"
    )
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
    await m.answer(MESSAGES.get("2", "Напиши ник для оценки."), parse_mode=ParseMode.HTML)
    await state.set_state(EvalState.waiting_for_username)

@dp.callback_query(F.data == "eval_again")
async def eval_again_callback(callback: types.CallbackQuery, state: FSMContext):
    if is_banned(callback.from_user.id): return
    await callback.message.answer(MESSAGES.get("2", "Напиши ник для оценки."), parse_mode=ParseMode.HTML)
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
    score, details = await evaluate_username(clean_nick)
    ton_price = estimate_ton_price(clean_nick, score)
    fragment_info = await search_fragment_similar(clean_nick)
    caption = (
        f"⚖️ <b>Оценка @{clean_nick}: {score}/10</b>\n"
        f"💰 Примерная цена: <b>~{ton_price} TON</b>\n\n"
        f"{details}{fragment_info}"
    )

    card_bytes = build_eval_card_image(clean_nick, score, ton_price)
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
    await run_generation_for_user(callback.message, req, length_mode, wd)
    await callback.answer()

@dp.message(CountState.waiting_for_count)
async def handle_count_input(m: types.Message, state: FSMContext):
    if is_banned(m.from_user.id): return
    user_id = m.from_user.id
    if not m.text.isdigit(): return await m.answer("⚠️ Напиши число.")
    req = int(m.text); left = get_requests_left(user_id)
    if left != -1 and req > left:
        await m.answer(f"⛔️ Недостаточно запросов.", reply_markup=get_main_keyboard(user_id)); return await state.clear()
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
        await bot.send_message(LOG_CHANNEL_ID, f"📥 <b>Заявка в TikTok!</b>\n👤 {user_link} (ID: <code>{user_id}</code>)", reply_markup=builder_ch.as_markup(), parse_mode=ParseMode.HTML)
        media_group = [InputMediaPhoto(media=m.photo[-1].file_id) for m in data["messages"] if m.photo]
        if media_group: await bot.send_media_group(LOG_CHANNEL_ID, media=media_group)
    except: pass
    await state.clear()
    await message.answer("✅ <b>Все скрины получены!</b> Ожидайте проверки.", reply_markup=get_main_keyboard(user_id))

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
    await state.update_data(target_user=user_id)
    await callback.message.answer(f"Сколько запросов выдать юзеру <code>{user_id}</code>?", parse_mode=ParseMode.HTML)
    await state.set_state(TikTokApproveState.waiting_for_req_amount); await callback.answer()

@dp.message(TikTokApproveState.waiting_for_req_amount)
async def setreq_amount(m: types.Message, state: FSMContext):
    if not is_admin(m.from_user.id): return
    if not m.text.isdigit(): return await m.answer("Введи число.")
    data = await state.get_data(); target_user = data["target_user"]; amount = int(m.text)
    user_requests_for_tiktok[target_user] = amount
    await m.answer(f"✅ Сохранено. Юзеру <code>{target_user}</code> будет выдано <b>{amount}</b> запросов.", parse_mode=ParseMode.HTML)
    await state.clear()

@dp.callback_query(F.data.startswith("approve_tk_"))
async def approve_tk(callback: types.CallbackQuery):
    if not is_admin(callback.from_user.id): return
    user_id = int(callback.data.split("_")[2])
    amount = user_requests_for_tiktok.get(user_id, 5)
    user_extra_requests[user_id] = user_extra_requests.get(user_id, 0) + amount
    stats["total_requests_issued"] += amount; save_state()
    await callback.message.edit_text(f"✅ Заявка одобрена!\nВыдано <b>{amount}</b> запросов.")
    try: await bot.send_message(user_id, f"🎉 <b>Заявка одобрена!</b>\n\nТебе начислено <b>+{amount} запросов</b>.", parse_mode=ParseMode.HTML)
    except: pass
    await callback.answer("Одобрено!")

@dp.callback_query(F.data.startswith("reject_tk_"))
async def reject_tk(callback: types.CallbackQuery):
    if not is_admin(callback.from_user.id): return
    user_id = int(callback.data.split("_")[2])
    await callback.message.edit_text(f"❌ Заявка отклонена.")
    try: await bot.send_message(user_id, "❌ <b>Заявка отклонена.</b>", parse_mode=ParseMode.HTML)
    except: pass
    await callback.answer("Отклонено!")

async def process_referral_purchase(user_id: int):
    if user_id not in referred_by: return
    lvl1_id = referred_by[user_id]
    user_extra_requests[lvl1_id] = user_extra_requests.get(lvl1_id, 0) + 5
    if lvl1_id not in user_referral_stats: user_referral_stats[lvl1_id] = {"earned": 0}
    user_referral_stats[lvl1_id]["earned"] += 5
    
    if lvl1_id in referred_by:
        lvl2_id = referred_by[lvl1_id]
        user_extra_requests[lvl2_id] = user_extra_requests.get(lvl2_id, 0) + 2
        if lvl2_id not in user_referral_stats: user_referral_stats[lvl2_id] = {"earned": 0}
        user_referral_stats[lvl2_id]["earned"] += 2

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

# --- АДМИН-ПАНЕЛЬ ---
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
    builder.adjust(1)
    await m.answer("🛠 <b>Админ-панель</b>", reply_markup=builder.as_markup(), parse_mode=ParseMode.HTML)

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
            for ch in not_subbed: builder.button(text=f"📢 Подписаться", url=f"https://t.me/{str(ch).replace('-100', '')}")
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
    await callback.message.answer("⚙️ <b>Редактор меню</b>\n\n/message 1 - Приветствие\n/message 2 - Оценка\n/message 3 - TikTok"); await callback.answer()

@dp.message(Command("message"))
async def edit_msg_choose(m: types.Message, state: FSMContext):
    if not is_admin_mode(m.from_user.id): return
    parts = m.text.split()
    if len(parts) != 2 or parts[1] not in ["1", "2", "3"]: return await m.answer("Пример: /message 1")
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

@dp.callback_query(F.data == "adm_app")
async def adm_app(callback: types.CallbackQuery):
    builder = InlineKeyboardBuilder()
    for name, data in all_accounts_data.items():
        left = SAFE_LIMIT - account_checks.get(name, 0)
        builder.button(text=f"{name} ({left}/{SAFE_LIMIT})", callback_data=f"set_app_{name}")
    builder.adjust(1); await callback.message.answer("Выбери аккаунт:", reply_markup=builder.as_markup())

@dp.callback_query(F.data.startswith("set_app_"))
async def set_app_callback(callback: types.CallbackQuery):
    app_name = callback.data.replace("set_app_", ""); user_selected_app[callback.from_user.id] = app_name
    await callback.message.edit_text(f"✅ Выбран {app_name}")

async def main():
    print("Запуск Spookyelite...")
    load_state()
    dp.message.register(start, Command("start"))
    dp.message.register(offadv_command, Command("offadv"))
    dp.message.register(balance_cmd, Command("balance"))
    print("Бот запущен!")
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
