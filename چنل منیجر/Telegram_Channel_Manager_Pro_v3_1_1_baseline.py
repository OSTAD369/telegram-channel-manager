#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Telegram Channel Manager Pro — سامانه جامع مدیریت کانال‌های تلگرام
Version: 3.1.1 (Ownership, Authorization & Inline Configuration)
Runtime: Python 3.11+ | python-telegram-bot 21.9+ | SQLite3 (WAL Mode)
Engineered for Telerun, VPS and Standalone Environments

توسعه‌یافته به صورت کاملاً دکمه‌محور (Button-First)، پایدار، چندکاناله،
دارای سیستم نقش‌های مستقل (مالک سراسری، مالک کانال، ادمین با ماتریس دسترسی، نویسنده، مهمان)،
استودیوی تولید محتوای بدون پیش‌نویس خالی، واترمارک هوشمند با حفظ لینک‌های HTML،
گارد ضداسپم و پاکسازی پست‌های ادمین متخلف (Rogue Admin Purge)، صف زمان‌بندی پایدار،
صندوق ورودی هوشمند (Inbox)، موتور پیام‌رسانی همگانی (Broadcast)، و سیستم پشتیبان‌گیری آنلاین.

توسعه‌دهنده و سازنده سامانه: @OUNEN
"""

import asyncio
import datetime
import html
import io
import json
import logging
import os
import re
import secrets
import sqlite3
import sys
import time
from contextlib import contextmanager
from typing import Any, Dict, List, Optional, Tuple, Union
from zoneinfo import ZoneInfo

# کتابخانه اصلی تلگرام
from telegram import (
    CallbackQuery,
    Chat,
    ChatMember,
    ChatMemberUpdated,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    InputMediaAudio,
    InputMediaDocument,
    InputMediaPhoto,
    InputMediaVideo,
    Message,
    Update,
    User,
    WebAppInfo,
)
from telegram.constants import ChatAction, ChatMemberStatus, ChatType, ParseMode
from telegram.error import (
    BadRequest,
    ChatMigrated,
    Conflict,
    Forbidden,
    InvalidToken,
    NetworkError,
    RetryAfter,
    TelegramError,
    TimedOut,
)
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    ChatMemberHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

# =========================================================
#                   بخش توکن و تنظیمات
# =========================================================

# =========================================================
# تنظیمات اصلی ربات — فقط همین قسمت را ویرایش کنید
# =========================================================
# ۱) توکن ربات را از BotFather بگیرید و بین کوتیشن قرار دهید.
# ۲) آیدی عددی تلگرامِ مالک اصلی/مدیر کل سامانه را وارد کنید.
#    این شناسه، آیدی شخصی تلگرام است؛ نه آیدی کانال و نه آیدی خود ربات.
# نمونه: OWNER_ID = 123456789
# =========================================================
BOT_TOKEN = "توکن_ربات_را_اینجا_قرار_دهید"
OWNER_ID = 123456789

# متغیر داخلی برنامه؛ نیازی به تغییر این خط نیست.
TOKEN = BOT_TOKEN.strip()

BOT_VERSION = "3.1.1"
DEFAULT_TIMEZONE = "Asia/Tehran"

# مسیرهای محلی ذخیره‌سازی داده‌ها و بکاپ
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "channel_manager_pro.db")
BACKUP_DIR = os.path.join(BASE_DIR, "backups")
EXPORTS_DIR = os.path.join(BASE_DIR, "exports")

os.makedirs(BACKUP_DIR, exist_ok=True)
os.makedirs(EXPORTS_DIR, exist_ok=True)

# تنظیمات لاگینگ امنیتی و سیستمی
logging.basicConfig(
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    level=logging.INFO,
    datefmt="%Y-%m-%d %H:%M:%S",
)
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("telegram").setLevel(logging.WARNING)
logger = logging.getLogger("ChannelManagerPro")

# زمان شروع ربات برای محاسبه Uptime
BOT_START_TIME = datetime.datetime.now(datetime.timezone.utc)

# =========================================================
#                 ثابت‌ها و تعاریف سیستم
# =========================================================

TELEGRAM_MSG_LIMIT = 4096
TELEGRAM_CAPTION_LIMIT = 1024
TELEGRAM_CALLBACK_LIMIT = 64
MAX_BUTTONS_PER_ROW = 4
MAX_TOTAL_BUTTONS = 40
MAX_MEDIA_GROUP_SIZE = 10

CONTENT_TYPE_LABELS = {
    "text": "📝 متن ساده / فرمت‌دار",
    "photo": "🖼 تصویر",
    "video": "🎥 ویدیو",
    "document": "📁 سند / فایل",
    "audio": "🎵 فایل صوتی",
    "animation": "🎞 گیف / انیمیشن",
    "voice": "🎙 پیام صوتی (Voice)",
    "album": "📚 آلبوم رسانه‌ای (مدیاگروپ)",
}

POST_STATUS_LABELS = {
    "draft": "📝 پیش‌نویس",
    "pending_approval": "⏳ در انتظار بررسی مالک",
    "scheduled": "⏰ زمان‌بندی‌شده در صف",
    "publishing": "🚀 در حال انتشار...",
    "published": "✅ منتشرشده در تمام کانال‌ها",
    "partial": "⚠️ انتشار ناقص (برخی کانال‌ها)",
    "failed": "❌ ناموفق در انتشار",
    "rejected": "🚫 رد شده توسط مالک",
    "cancelled": "⛔️ لغو شده",
}

TARGET_STATUS_LABELS = {
    "scheduled": "⏰ در صف",
    "publishing": "🚀 در حال ارسال",
    "published": "✅ منتشرشده",
    "failed": "❌ ناموفق",
    "cancelled": "⛔️ لغو شده",
    "unknown": "❓ وضعیت نامشخص",
}

ROLE_LABELS = {
    "global_owner": "👑 مالک سراسری سامانه",
    "owner": "👑 مالک کانال",
    "admin": "🛡 مدیر کانال (Channel Admin)",
    "writer": "✍️ نویسنده کانال (Writer)",
    "guest": "👤 مهمان اولیه (Guest)",
}

DEFAULT_ADMIN_PERMISSIONS = {
    # Least privilege for newly added internal admins: they can create and
    # publish/edit/delete their own posts, but cannot alter other people's posts.
    "can_compose": True,
    "can_publish_own": True,
    "can_edit_own": True,
    "can_delete_own": True,
    "can_publish": False,
    "can_schedule": False,
    "can_edit_posts": False,
    "can_delete_posts": False,
    "can_pin_posts": False,
    "can_manage_writers": False,
    "can_manage_admins": False,
    "can_view_stats": False,
    "can_manage_settings": False,
    "can_manage_security": False,
    "can_purge_posts": False,
}

# Exact v3.0 defaults only. During migration, these are narrowed to the new
# least-privilege defaults; any owner-customized permission set is preserved.
LEGACY_V30_DEFAULT_ADMIN_PERMISSIONS = {
    "can_compose": True,
    "can_publish": True,
    "can_schedule": True,
    "can_edit_posts": True,
    "can_delete_posts": True,
    "can_pin_posts": True,
    "can_manage_writers": False,
    "can_manage_admins": False,
    "can_view_stats": False,
    "can_manage_settings": False,
    "can_manage_security": False,
    "can_purge_posts": False,
}

DEFAULT_WRITER_PERMISSIONS = {
    "can_compose": True,
    "can_edit_own": True,
    "can_delete_own": True,
    "can_submit_for_approval": True,
    "can_publish": False,
    "can_schedule": False,
}

AUDIT_PERSIAN_ACTIONS = {
    "channel_add": ("افزودن کانال جدید", "عملیات موفق"),
    "channel_remove": ("حذف کانال", "هشدار"),
    "channel_update": ("تغییر تنظیمات کانال", "عملیات موفق"),
    "post_create": ("ساخت پست جدید", "عملیات موفق"),
    "post_publish": ("انتشار پست در کانال‌ها", "عملیات مهم"),
    "post_schedule": ("زمان‌بندی انتشار پست", "عملیات موفق"),
    "post_delete_remote": ("حذف پیام از راه دور از کانال", "هشدار"),
    "post_pin_remote": ("سنجاق کردن پیام در کانال", "عملیات موفق"),
    "post_unpin_remote": ("برداشتن سنجاق پیام در کانال", "عملیات موفق"),
    "editor_add": ("افزودن نویسنده جدید", "عملیات موفق"),
    "editor_remove": ("حذف نویسنده", "هشدار"),
    "editor_status": ("تغییر وضعیت نویسنده", "عملیات موفق"),
    "post_approved": ("تأیید پست نویسنده توسط مالک", "عملیات مهم"),
    "post_rejected": ("رد پست نویسنده توسط مالک", "عملیات مهم"),
    "admin_promote": ("ارتقای ادمین کانال", "عملیات حساس"),
    "admin_demote": ("عزل ادمین کانال", "هشدار امنیتی"),
    "fast_ban_incident": ("رخداد بن سریع (Fast-Ban Guard)", "بحران امنیتی"),
    "admin_post_purge": ("پاکسازی پست‌های ادمین متخلف", "اقدام امنیتی"),
    "anti_spam_violation": ("تخلف ارسال اسپم", "هشدار امنیتی"),
    "backup_create": ("تهیه فایل پشتیبان", "عملیات موفق"),
    "backup_restore": ("بازیابی کامل پایگاه داده", "عملیات بحرانی"),
    "settings_update": ("به‌روزرسانی تنظیمات عمومی", "عملیات موفق"),
    "system_maintenance": ("نگهداری و بهینه‌سازی دیتابیس", "عملیات موفق"),
    "broadcast_campaign": ("ارسال پیام سراسری", "عملیات مهم"),
}

# =========================================================
#           ابزارهای کمکی زمان، تاریخ شمسی و متن
# =========================================================

def now_utc() -> datetime.datetime:
    """دریافت زمان فعلی جهان به صورت آگاه از منطقه زمانی UTC"""
    return datetime.datetime.now(datetime.timezone.utc)

def now_utc_str() -> str:
    """دریافت رشته استاندارد زمان UTC برای ذخیره یکنواخت در دیتابیس"""
    return now_utc().strftime("%Y-%m-%d %H:%M:%S")

def get_tz() -> datetime.tzinfo:
    """دریافت منطقه زمانی رسمی ایران با بازگشت امن برای ویندوز فاقد tzdata"""
    try:
        return ZoneInfo(DEFAULT_TIMEZONE)
    except Exception:
        # Fallback امن برای ویندوز: UTC+03:30
        return datetime.timezone(datetime.timedelta(hours=3, minutes=30), name="Asia/Tehran")

def utc_to_local_str(utc_dt_str: Optional[str]) -> str:
    """تبدیل رشته زمان UTC ذخیره‌شده به زمان محلی تهران همراه با تاریخ شمسی"""
    if not utc_dt_str:
        return "ثبت نشده"
    try:
        dt = datetime.datetime.strptime(utc_dt_str, "%Y-%m-%d %H:%M:%S").replace(tzinfo=datetime.timezone.utc)
        local_dt = dt.astimezone(get_tz())
        return format_persian_datetime(local_dt)
    except Exception:
        return utc_dt_str

def gregorian_to_jalali(gy: int, gm: int, gd: int) -> Tuple[int, int, int]:
    """تبدیل تقویم میلادی به تقویم شمسی جلالی بدون نیاز به کتابخانه خارجی"""
    g_d_m = [0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334]
    if gy > 1600:
        jy = 979
        gy -= 1600
    else:
        jy = 0
        gy -= 621

    gy2 = gy + 1 if gm > 2 else gy
    days = (365 * gy) + ((gy2 + 3) // 4) - ((gy2 + 99) // 100) + ((gy2 + 399) // 400) - 80 + gd + g_d_m[gm - 1]
    jy += 33 * (days // 12053)
    days %= 12053
    jy += 4 * (days // 1461)
    days %= 1461

    if days > 365:
        jy += (days - 1) // 365
        days = (days - 1) % 365

    if days < 186:
        jm = 1 + (days // 31)
        jd = 1 + (days % 31)
    else:
        jm = 7 + ((days - 186) // 30)
        jd = 1 + ((days - 186) % 30)

    return jy, jm, jd

def jalali_to_gregorian(jy: int, jm: int, jd: int) -> Tuple[int, int, int]:
    """تبدیل تقویم شمسی جلالی به تقویم میلادی دقیق"""
    if jy > 979:
        gy = 1600
        jy -= 979
    else:
        gy = 621

    days = (365 * jy) + ((jy // 33) * 8) + (((jy % 33) + 3) // 4) + 78 + jd
    if jm < 7:
        days += (jm - 1) * 31
    else:
        days += ((jm - 7) * 30) + 186

    gy += 400 * (days // 146097)
    days %= 146097

    if days > 36524:
        days -= 1
        gy += 100 * (days // 36524)
        days %= 36524
        if days >= 365:
            days += 1

    gy += 4 * (days // 1461)
    days %= 1461

    if days > 365:
        gy += (days - 1) // 365
        days = (days - 1) % 365

    sal_a = [0, 31, 29 if ((gy % 4 == 0 and gy % 100 != 0) or (gy % 400 == 0)) else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
    gm = 0
    while gm < 13 and days >= sal_a[gm]:
        days -= sal_a[gm]
        gm += 1

    return gy, gm, days + 1

def format_persian_datetime(dt: datetime.datetime) -> str:
    """فرمت‌دهی تاریخ و زمان به صورت کاملاً فارسی و خوانا"""
    months = ["فروردین", "اردیبهشت", "خرداد", "تیر", "مرداد", "شهریور", "مهر", "آبان", "آذر", "دی", "بهمن", "اسفند"]
    jy, jm, jd = gregorian_to_jalali(dt.year, dt.month, dt.day)
    month_name = months[jm - 1]
    time_str = dt.strftime("%H:%M")
    persian_time = to_persian_numbers(time_str)
    persian_day = to_persian_numbers(jd)
    persian_year = to_persian_numbers(jy)
    return f"{persian_day} {month_name} {persian_year} ساعت {persian_time}"

def to_persian_numbers(text: Union[str, int]) -> str:
    """تبدیل تمام ارقام انگلیسی متن به ارقام فارسی"""
    text_str = str(text)
    mapping = {"0": "۰", "1": "۱", "2": "۲", "3": "۳", "4": "۴", "5": "۵", "6": "۶", "7": "۷", "8": "۸", "9": "۹"}
    for en, fa in mapping.items():
        text_str = text_str.replace(en, fa)
    return text_str

def parse_relative_or_scheduled_time(user_input: str) -> Optional[datetime.datetime]:
    """
    تحلیلگر هوشمند زمان ورود کاربر برای زمان‌بندی:
    پشتیبانی از فرمت‌های نسبی: +10m, +2h, +1d, +30 دقیقه, +2 ساعت
    پشتیبانی از فرمت‌های مطلق ساعت: 14:30, 09:15
    پشتیبانی از فرمت‌های شمسی: 1405/08/26 18:30
    """
    s = user_input.strip()
    tz = get_tz()
    now_local = datetime.datetime.now(tz)

    # ۱. الگوهای نسبی مانند +15m, +2h, +3d
    m_rel = re.match(r"^\+?\s*(\d+)\s*(m|min|h|hr|hour|d|day|دقیقه|ساعت|روز)$", s, re.IGNORECASE)
    if m_rel:
        val = int(m_rel.group(1))
        unit = m_rel.group(2).lower()
        if unit in ("m", "min", "دقیقه"):
            return (now_local + datetime.timedelta(minutes=val)).astimezone(datetime.timezone.utc)
        elif unit in ("h", "hr", "hour", "ساعت"):
            return (now_local + datetime.timedelta(hours=val)).astimezone(datetime.timezone.utc)
        elif unit in ("d", "day", "روز"):
            return (now_local + datetime.timedelta(days=val)).astimezone(datetime.timezone.utc)

    # ۲. الگوی ساعت روز جاری یا فردا مانند 18:30 یا 9:00
    m_time = re.match(r"^(\d{1,2}):(\d{2})$", s)
    if m_time:
        hour = int(m_time.group(1))
        minute = int(m_time.group(2))
        if 0 <= hour <= 23 and 0 <= minute <= 59:
            candidate = now_local.replace(hour=hour, minute=minute, second=0, microsecond=0)
            if candidate <= now_local:
                # اگر ساعت گذشته باشد، برای فردا در همان ساعت تنظیم می‌شود
                candidate += datetime.timedelta(days=1)
            return candidate.astimezone(datetime.timezone.utc)

    # ۳. الگوی شمسی کامل: 1405/08/25 14:30
    m_jalali = re.match(r"^(\d{4})[/-](\d{1,2})[/-](\d{1,2})\s+(\d{1,2}):(\d{2})$", s)
    if m_jalali:
        jy = int(m_jalali.group(1))
        jm = int(m_jalali.group(2))
        jd = int(m_jalali.group(3))
        hour = int(m_jalali.group(4))
        minute = int(m_jalali.group(5))
        try:
            gy, gm, gd = jalali_to_gregorian(jy, jm, jd)
            candidate = datetime.datetime(gy, gm, gd, hour, minute, tzinfo=tz)
            return candidate.astimezone(datetime.timezone.utc)
        except Exception:
            return None

    # ۴. الگوی میلادی استاندارد YYYY-MM-DD HH:MM
    try:
        dt_naive = datetime.datetime.strptime(s, "%Y-%m-%d %H:%M")
        return dt_naive.replace(tzinfo=tz).astimezone(datetime.timezone.utc)
    except Exception:
        pass

    return None

def sanitize_html(text: str) -> str:
    """خنثی‌سازی کاراکترهای خطرناک HTML بدون تغییر لینک‌ها"""
    return html.escape(text or "")

def validate_url(url: str) -> bool:
    """اعتبارسنجی آدرس اینترنتی دکمه‌های شیشه‌ای"""
    pattern = re.compile(
        r"^(https?://|tg://)[a-zA-Z0-9.-]+(\:[0-9]+)?(/.*)?$",
        re.IGNORECASE,
    )
    return bool(pattern.match(url.strip()))

# =========================================================
#             سیستم مدیریت پایگاه داده (SQLite)
# =========================================================

@contextmanager
def db_session(db_file: str = DB_PATH):
    """مدیریت ایمن اتصال و تراکنش پایگاه داده SQLite با قابلیت WAL و RowFactory"""
    con = sqlite3.connect(db_file, timeout=45.0)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("PRAGMA foreign_keys=ON")
    con.execute("PRAGMA busy_timeout=45000")
    try:
        yield con
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()

def init_database(db_file: str = DB_PATH) -> None:
    """ایجاد ۳۵ جدول اصلی و شاخص‌های دیتابیس مطابق با استاندارد چندکاناله و چندنقشی"""
    with db_session(db_file) as con:
        con.executescript("""
        -- ۱. جدول تنظیمات سراسری سیستم
        CREATE TABLE IF NOT EXISTS settings (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );

        -- ۲. کاربران تلگرام تعامل‌کننده با ربات
        CREATE TABLE IF NOT EXISTS bot_users (
            user_id INTEGER PRIMARY KEY,
            username TEXT DEFAULT '',
            first_name TEXT DEFAULT '',
            last_name TEXT DEFAULT '',
            role TEXT NOT NULL DEFAULT 'guest',
            is_banned INTEGER NOT NULL DEFAULT 0,
            ban_reason TEXT DEFAULT '',
            daily_post_quota INTEGER NOT NULL DEFAULT 10,
            first_seen TEXT NOT NULL,
            last_seen TEXT NOT NULL
        );

        -- ۳. وضعیت مکالمه و پنل ویزارد هر کاربر (State Machine پایدار)
        CREATE TABLE IF NOT EXISTS user_states (
            user_id INTEGER PRIMARY KEY,
            state TEXT NOT NULL,
            data_json TEXT NOT NULL DEFAULT '{}',
            active_panel_msg_id INTEGER,
            updated_at TEXT NOT NULL
        );

        -- ۴. کانال‌های مدیریت‌شده توسط ربات
        CREATE TABLE IF NOT EXISTS channels (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            chat_id INTEGER NOT NULL UNIQUE,
            title TEXT NOT NULL DEFAULT '',
            username TEXT DEFAULT '',
            internal_name TEXT DEFAULT '',
            owner_id INTEGER,
            is_active INTEGER NOT NULL DEFAULT 1,
            member_count INTEGER NOT NULL DEFAULT 0,
            discussion_chat_id INTEGER,
            watermark_enabled INTEGER NOT NULL DEFAULT 0,
            watermark_text TEXT DEFAULT '',
            watermark_position TEXT NOT NULL DEFAULT 'bottom',
            default_template_id INTEGER,
            bot_can_post INTEGER NOT NULL DEFAULT 1,
            bot_can_edit INTEGER NOT NULL DEFAULT 1,
            bot_can_delete INTEGER NOT NULL DEFAULT 1,
            bot_can_pin INTEGER NOT NULL DEFAULT 1,
            last_health_check TEXT,
            last_error TEXT DEFAULT '',
            created_at TEXT NOT NULL
        );

        -- ۵. نویسندگان داخلی سیستم (سازگاری با نسخه قبلی)
        CREATE TABLE IF NOT EXISTS internal_editors (
            user_id INTEGER PRIMARY KEY,
            role TEXT NOT NULL DEFAULT 'basic',
            allowed_channels_json TEXT NOT NULL DEFAULT '[]',
            daily_quota INTEGER NOT NULL DEFAULT 10,
            require_approval INTEGER NOT NULL DEFAULT 1,
            is_active INTEGER NOT NULL DEFAULT 1,
            posts_submitted INTEGER NOT NULL DEFAULT 0,
            posts_approved INTEGER NOT NULL DEFAULT 0,
            posts_rejected INTEGER NOT NULL DEFAULT 0,
            added_by INTEGER NOT NULL,
            added_at TEXT NOT NULL,
            FOREIGN KEY(user_id) REFERENCES bot_users(user_id)
        );

        -- ۶. لینک‌های دعوت یک‌بارمصرف نویسندگان
        CREATE TABLE IF NOT EXISTS editor_invites (
            token TEXT PRIMARY KEY,
            role TEXT NOT NULL DEFAULT 'basic',
            allowed_channels_json TEXT NOT NULL DEFAULT '[]',
            daily_quota INTEGER NOT NULL DEFAULT 10,
            created_by INTEGER NOT NULL,
            created_at TEXT NOT NULL,
            expires_at TEXT NOT NULL,
            is_used INTEGER NOT NULL DEFAULT 0,
            used_by INTEGER,
            used_at TEXT
        );

        -- ۷. ادمین‌های واقعی کانال‌های تلگرام و ذخیره مجوزها
        CREATE TABLE IF NOT EXISTS channel_admins (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            channel_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            custom_title TEXT DEFAULT '',
            permissions_json TEXT NOT NULL DEFAULT '{}',
            is_monitored INTEGER NOT NULL DEFAULT 1,
            last_known_status TEXT NOT NULL DEFAULT 'administrator',
            updated_at TEXT NOT NULL,
            UNIQUE(channel_id, user_id),
            FOREIGN KEY(channel_id) REFERENCES channels(id) ON DELETE CASCADE
        );

        -- ۸. پست‌های سیستم (پیشنویس، در انتظار، منتشرشده)
        CREATE TABLE IF NOT EXISTS posts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            author_id INTEGER NOT NULL,
            title TEXT DEFAULT '',
            content_type TEXT NOT NULL DEFAULT 'text',
            text_content TEXT DEFAULT '',
            caption_position TEXT NOT NULL DEFAULT 'below',
            has_spoiler INTEGER NOT NULL DEFAULT 0,
            spoiler_text INTEGER NOT NULL DEFAULT 0,
            spoiler_media INTEGER NOT NULL DEFAULT 0,
            watermark_override INTEGER NOT NULL DEFAULT 0,
            protect_content INTEGER NOT NULL DEFAULT 0,
            disable_notification INTEGER NOT NULL DEFAULT 0,
            disable_web_page_preview INTEGER NOT NULL DEFAULT 0,
            auto_pin INTEGER NOT NULL DEFAULT 0,
            self_destruct_minutes INTEGER NOT NULL DEFAULT 0,
            status TEXT NOT NULL DEFAULT 'draft',
            rejection_reason TEXT DEFAULT '',
            scheduled_time TEXT,
            published_at TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            FOREIGN KEY(author_id) REFERENCES bot_users(user_id)
        );

        -- ۹. رسانه‌های متصل به پست (عکس، ویدیو، آلبوم)
        CREATE TABLE IF NOT EXISTS post_media (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            post_id INTEGER NOT NULL,
            media_type TEXT NOT NULL,
            file_id TEXT NOT NULL,
            file_unique_id TEXT DEFAULT '',
            file_size INTEGER DEFAULT 0,
            sequence_order INTEGER NOT NULL DEFAULT 0,
            FOREIGN KEY(post_id) REFERENCES posts(id) ON DELETE CASCADE
        );

        -- ۱۰. مقاصد انتشار هر پست در کانال‌ها و وضعیت مستقل هر کانال
        CREATE TABLE IF NOT EXISTS post_targets (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            post_id INTEGER NOT NULL,
            channel_id INTEGER NOT NULL,
            status TEXT NOT NULL DEFAULT 'scheduled',
            message_id INTEGER,
            error_message TEXT DEFAULT '',
            published_at TEXT,
            UNIQUE(post_id, channel_id),
            FOREIGN KEY(post_id) REFERENCES posts(id) ON DELETE CASCADE,
            FOREIGN KEY(channel_id) REFERENCES channels(id) ON DELETE CASCADE
        );

        -- ۱۱. گزارش جامع لاگ انتشار
        CREATE TABLE IF NOT EXISTS publish_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            post_id INTEGER NOT NULL,
            channel_id INTEGER NOT NULL,
            attempt_number INTEGER NOT NULL DEFAULT 1,
            status TEXT NOT NULL,
            error_text TEXT DEFAULT '',
            duration_ms INTEGER DEFAULT 0,
            created_at TEXT NOT NULL
        );

        -- ۱۲. صف پایدار زمان‌بندی انتشار (Scheduler Jobs)
        CREATE TABLE IF NOT EXISTS scheduled_posts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            post_id INTEGER NOT NULL UNIQUE,
            scheduled_at TEXT NOT NULL,
            is_locked INTEGER NOT NULL DEFAULT 0,
            locked_at TEXT,
            retry_count INTEGER NOT NULL DEFAULT 0,
            max_retries INTEGER NOT NULL DEFAULT 3,
            status TEXT NOT NULL DEFAULT 'pending',
            FOREIGN KEY(post_id) REFERENCES posts(id) ON DELETE CASCADE
        );

        -- ۱۳. پست‌های دریافت شده در اینباکس (Inbound Hub)
        CREATE TABLE IF NOT EXISTS received_posts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL DEFAULT 0,
            from_chat_id INTEGER,
            from_message_id INTEGER,
            forward_origin_type TEXT DEFAULT '',
            sender_name TEXT DEFAULT '',
            content_type TEXT NOT NULL,
            text_or_caption TEXT DEFAULT '',
            media_file_id TEXT DEFAULT '',
            is_converted_to_draft INTEGER NOT NULL DEFAULT 0,
            received_at TEXT NOT NULL
        );

        -- ۱۴. دکمه‌های شیشه‌ای تعریف‌شده برای هر پست
        CREATE TABLE IF NOT EXISTS post_buttons (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            post_id INTEGER NOT NULL,
            button_type TEXT NOT NULL DEFAULT 'url',
            text TEXT NOT NULL,
            target_value TEXT NOT NULL,
            row_index INTEGER NOT NULL DEFAULT 0,
            col_index INTEGER NOT NULL DEFAULT 0,
            like_count INTEGER NOT NULL DEFAULT 0,
            FOREIGN KEY(post_id) REFERENCES posts(id) ON DELETE CASCADE
        );

        -- ۱۵. ثبت کلیک کاربران روی دکمه‌ها
        CREATE TABLE IF NOT EXISTS button_clicks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            button_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            clicked_at TEXT NOT NULL,
            FOREIGN KEY(button_id) REFERENCES post_buttons(id) ON DELETE CASCADE
        );

        -- ۱۶. سیستم ثبت لایک زنده (Live Likes)
        CREATE TABLE IF NOT EXISTS post_likes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            button_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            created_at TEXT NOT NULL,
            UNIQUE(button_id, user_id),
            FOREIGN KEY(button_id) REFERENCES post_buttons(id) ON DELETE CASCADE
        );

        -- ۱۷. قالب‌های ذخیره‌شده دکمه‌ها (Templates)
        CREATE TABLE IF NOT EXISTS button_templates (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            description TEXT DEFAULT '',
            layout_json TEXT NOT NULL DEFAULT '[]',
            usage_count INTEGER NOT NULL DEFAULT 0,
            created_by INTEGER NOT NULL,
            created_at TEXT NOT NULL
        );

        -- ۱۸. قالب‌های ذخیره‌شده متن و واتر‌مارک
        CREATE TABLE IF NOT EXISTS text_templates (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            content TEXT NOT NULL,
            category TEXT DEFAULT 'عمومی',
            created_by INTEGER NOT NULL,
            created_at TEXT NOT NULL
        );

        -- ۱۹. رویدادهای بن و تخلفات ادمین‌ها
        CREATE TABLE IF NOT EXISTS admin_ban_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            channel_id INTEGER NOT NULL,
            admin_user_id INTEGER NOT NULL,
            target_user_id INTEGER NOT NULL,
            action_type TEXT NOT NULL DEFAULT 'ban',
            created_at TEXT NOT NULL
        );

        -- ۲۰. قوانین امنیتی ضدسوءاستفاده ادمین‌ها (Guard Rules)
        CREATE TABLE IF NOT EXISTS admin_security_rules (
            channel_id INTEGER PRIMARY KEY,
            max_bans_limit INTEGER NOT NULL DEFAULT 5,
            window_seconds INTEGER NOT NULL DEFAULT 60,
            auto_demote_enabled INTEGER NOT NULL DEFAULT 1,
            is_guard_active INTEGER NOT NULL DEFAULT 1,
            FOREIGN KEY(channel_id) REFERENCES channels(id) ON DELETE CASCADE
        );

        -- ۲۱. رخدادها و هشدارهای امنیتی ثبت‌شده
        CREATE TABLE IF NOT EXISTS security_incidents (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            channel_id INTEGER NOT NULL,
            admin_user_id INTEGER NOT NULL,
            incident_type TEXT NOT NULL,
            details TEXT DEFAULT '',
            action_taken TEXT DEFAULT '',
            occurred_at TEXT NOT NULL
        );

        -- ۲۲. آمار و سنجه‌های عملکرد پست‌ها
        CREATE TABLE IF NOT EXISTS post_stats (
            post_id INTEGER PRIMARY KEY,
            total_views INTEGER NOT NULL DEFAULT 0,
            total_likes INTEGER NOT NULL DEFAULT 0,
            total_clicks INTEGER NOT NULL DEFAULT 0,
            comments_count INTEGER NOT NULL DEFAULT 0,
            last_synced_at TEXT NOT NULL,
            FOREIGN KEY(post_id) REFERENCES posts(id) ON DELETE CASCADE
        );

        -- ۲۳. نمونه‌های آماری رشد اعضای کانال
        CREATE TABLE IF NOT EXISTS channel_snapshots (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            channel_id INTEGER NOT NULL,
            member_count INTEGER NOT NULL DEFAULT 0,
            snapshot_at TEXT NOT NULL,
            FOREIGN KEY(channel_id) REFERENCES channels(id) ON DELETE CASCADE
        );

        -- ۲۴. تاریخچه ممیزی تمام عملیات مهم (Audit Log)
        CREATE TABLE IF NOT EXISTS audit_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            actor_id INTEGER NOT NULL,
            action_type TEXT NOT NULL,
            details TEXT DEFAULT '',
            target_id TEXT DEFAULT '',
            result TEXT NOT NULL DEFAULT 'ok',
            created_at TEXT NOT NULL
        );

        -- ۲۵. سوابق بکاپ‌های سیستم
        CREATE TABLE IF NOT EXISTS backups (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            filename TEXT NOT NULL UNIQUE,
            file_path TEXT NOT NULL,
            size_bytes INTEGER NOT NULL DEFAULT 0,
            sha256_hash TEXT DEFAULT '',
            integrity_ok INTEGER NOT NULL DEFAULT 1,
            created_by INTEGER NOT NULL,
            created_at TEXT NOT NULL
        );

        -- ۲۶. فهرست سیاه سراسری کاربران
        CREATE TABLE IF NOT EXISTS blacklist (
            user_id INTEGER PRIMARY KEY,
            reason TEXT DEFAULT '',
            blocked_by INTEGER NOT NULL,
            blocked_at TEXT NOT NULL
        );

        -- ۲۷. نگاشت پیام‌های منتشرشده در تلگرام به شناسه پست
        CREATE TABLE IF NOT EXISTS remote_message_map (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            post_id INTEGER NOT NULL,
            channel_chat_id INTEGER NOT NULL,
            message_id INTEGER NOT NULL,
            self_destruct_at TEXT,
            FOREIGN KEY(post_id) REFERENCES posts(id) ON DELETE CASCADE
        );

        -- ۲۸. رویدادهای سیستمی و عیب‌یابی فنی
        CREATE TABLE IF NOT EXISTS system_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            event_name TEXT NOT NULL,
            severity TEXT NOT NULL DEFAULT 'info',
            details TEXT DEFAULT '',
            logged_at TEXT NOT NULL
        );

        -- ۲۹. نسخه‌بندی تغییرات پست‌ها (Revisions)
        CREATE TABLE IF NOT EXISTS post_revisions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            post_id INTEGER NOT NULL,
            editor_id INTEGER NOT NULL,
            content_before TEXT DEFAULT '',
            content_after TEXT DEFAULT '',
            created_at TEXT NOT NULL,
            FOREIGN KEY(post_id) REFERENCES posts(id) ON DELETE CASCADE
        );

        -- ۳۰. عضویت و نقش‌های چندکاناله کاربران (Multi-Channel Memberships)
        CREATE TABLE IF NOT EXISTS channel_memberships (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            channel_id INTEGER NOT NULL,
            role TEXT NOT NULL, -- 'owner', 'admin', 'writer'
            permissions_json TEXT NOT NULL DEFAULT '{}',
            is_active INTEGER NOT NULL DEFAULT 1,
            added_by INTEGER,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            UNIQUE(user_id, channel_id),
            FOREIGN KEY(channel_id) REFERENCES channels(id) ON DELETE CASCADE
        );

        -- ۳۱. درخواست‌های متقاضیان نویسندگی در کانال‌ها
        CREATE TABLE IF NOT EXISTS writer_requests (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            channel_id INTEGER NOT NULL,
            note TEXT DEFAULT '',
            sample_text TEXT DEFAULT '',
            status TEXT NOT NULL DEFAULT 'pending', -- 'pending', 'approved', 'rejected'
            reviewed_by INTEGER,
            created_at TEXT NOT NULL,
            reviewed_at TEXT,
            FOREIGN KEY(channel_id) REFERENCES channels(id) ON DELETE CASCADE
        );

        -- ۳۲. درخواست‌های ادمینی در کانال‌ها
        CREATE TABLE IF NOT EXISTS admin_requests (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            channel_id INTEGER NOT NULL,
            note TEXT DEFAULT '',
            status TEXT NOT NULL DEFAULT 'pending', -- 'pending', 'approved', 'rejected'
            reviewed_by INTEGER,
            created_at TEXT NOT NULL,
            reviewed_at TEXT,
            FOREIGN KEY(channel_id) REFERENCES channels(id) ON DELETE CASCADE
        );

        -- ۳۳. تنظیمات پیشرفته و اختصاصی هر کانال (واترمارک، ضداسپم، درخواست‌ها)
        CREATE TABLE IF NOT EXISTS watermark_change_requests (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            channel_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            watermark_text TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending',
            reviewed_by INTEGER,
            created_at TEXT NOT NULL,
            reviewed_at TEXT,
            FOREIGN KEY(channel_id) REFERENCES channels(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS channel_settings (
            channel_id INTEGER PRIMARY KEY,
            allow_writer_requests INTEGER NOT NULL DEFAULT 1,
            allow_admin_requests INTEGER NOT NULL DEFAULT 1,
            auto_approve_writers INTEGER NOT NULL DEFAULT 0,
            notify_owner_on_post INTEGER NOT NULL DEFAULT 1,
            notify_admins_on_post INTEGER NOT NULL DEFAULT 1,
            delegate_writer_approvals INTEGER NOT NULL DEFAULT 0,
            watermark_text TEXT DEFAULT '',
            watermark_pos TEXT NOT NULL DEFAULT 'bottom',
            watermark_active INTEGER NOT NULL DEFAULT 0,
            watermark_separator TEXT NOT NULL DEFAULT '\n\n',
            anti_spam_enabled INTEGER NOT NULL DEFAULT 1,
            anti_spam_max_posts INTEGER NOT NULL DEFAULT 5,
            anti_spam_window_minutes INTEGER NOT NULL DEFAULT 10,
            anti_spam_action TEXT NOT NULL DEFAULT 'restrict', -- 'restrict', 'demote'
            mandatory_join_active INTEGER NOT NULL DEFAULT 0,
            updated_at TEXT NOT NULL,
            FOREIGN KEY(channel_id) REFERENCES channels(id) ON DELETE CASCADE
        );

        -- ۳۴. کانال‌های عضویت اجباری سراسری سیستم
        CREATE TABLE IF NOT EXISTS global_forced_join (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            chat_id TEXT NOT NULL,
            title TEXT NOT NULL,
            invite_link TEXT NOT NULL,
            is_active INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL
        );

        -- ۳۵. کمپین‌های پیام‌رسانی همگانی سراسری (Broadcast)
        CREATE TABLE IF NOT EXISTS broadcast_campaigns (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            created_by INTEGER NOT NULL,
            target_group TEXT NOT NULL, -- 'all', 'guests', 'writers', 'admins', 'owners'
            content_text TEXT DEFAULT '',
            media_type TEXT DEFAULT 'text',
            file_id TEXT DEFAULT '',
            is_pinned INTEGER NOT NULL DEFAULT 0,
            total_targets INTEGER NOT NULL DEFAULT 0,
            sent_count INTEGER NOT NULL DEFAULT 0,
            failed_count INTEGER NOT NULL DEFAULT 0,
            status TEXT NOT NULL DEFAULT 'pending', -- 'pending', 'sending', 'completed', 'cancelled'
            created_at TEXT NOT NULL,
            completed_at TEXT
        );

        CREATE INDEX IF NOT EXISTS idx_memberships_user ON channel_memberships(user_id);
        CREATE INDEX IF NOT EXISTS idx_memberships_ch ON channel_memberships(channel_id);
        CREATE INDEX IF NOT EXISTS idx_posts_author ON posts(author_id);
        CREATE INDEX IF NOT EXISTS idx_posts_sched ON posts(status, scheduled_time);
        CREATE INDEX IF NOT EXISTS idx_rem_msg ON remote_message_map(channel_chat_id, message_id);
        """)

        # مهاجرت‌های امن (Safe Schema Migrations)
        try:
            con.execute("ALTER TABLE channels ADD COLUMN owner_id INTEGER")
        except sqlite3.OperationalError:
            pass

        try:
            con.execute("ALTER TABLE posts ADD COLUMN spoiler_text INTEGER NOT NULL DEFAULT 0")
        except sqlite3.OperationalError:
            pass

        try:
            con.execute("ALTER TABLE posts ADD COLUMN spoiler_media INTEGER NOT NULL DEFAULT 0")
        except sqlite3.OperationalError:
            pass

        try:
            con.execute("ALTER TABLE received_posts ADD COLUMN user_id INTEGER NOT NULL DEFAULT 0")
        except sqlite3.OperationalError:
            pass

        try:
            con.execute("ALTER TABLE channel_settings ADD COLUMN delegate_writer_approvals INTEGER NOT NULL DEFAULT 0")
        except sqlite3.OperationalError:
            pass

        # Legacy inbox records belong to the global owner until explicitly reassigned.
        con.execute("UPDATE received_posts SET user_id=? WHERE user_id=0", (OWNER_ID,))

        now_ts = now_utc_str()

        # اطمینان از ایجاد تنظیمات پیش‌فرض برای هر کانال
        con.execute("""
            INSERT OR IGNORE INTO channel_settings(channel_id, allow_writer_requests, allow_admin_requests, auto_approve_writers, watermark_active, updated_at)
            SELECT id, 1, 1, 0, watermark_enabled, ? FROM channels
        """, (now_ts,))

        # Ownership source of truth is channels.owner_id. Never infer an unknown legacy
        # owner from OWNER_ID: unresolved rows stay unowned until Telegram Creator is verified.
        con.execute("""
            INSERT OR IGNORE INTO channel_memberships(user_id, channel_id, role, permissions_json, is_active, added_by, created_at, updated_at)
            SELECT owner_id, id, 'owner', '{"all": true}', 1, owner_id, created_at, created_at
            FROM channels WHERE owner_id IS NOT NULL
        """)
        # Revoke stale/forged owner memberships left by older builds. A membership row
        # can never grant channel ownership; only the canonical owner_id can do that.
        con.execute("""
            UPDATE channel_memberships
            SET is_active=0, updated_at=?
            WHERE role='owner' AND NOT EXISTS (
                SELECT 1 FROM channels c
                WHERE c.id=channel_memberships.channel_id
                  AND c.owner_id=channel_memberships.user_id
            )
        """, (now_ts,))

        # Narrow only untouched v3.0 default admin grants. Any non-default
        # permission matrix was explicitly customized and must be retained.
        legacy_admin_rows = con.execute(
            "SELECT user_id, channel_id, permissions_json FROM channel_memberships WHERE role='admin' AND is_active=1"
        ).fetchall()
        for admin_row in legacy_admin_rows:
            try:
                stored_permissions = json.loads(admin_row["permissions_json"] or "{}")
            except (TypeError, ValueError, json.JSONDecodeError):
                continue
            if stored_permissions == LEGACY_V30_DEFAULT_ADMIN_PERMISSIONS:
                con.execute(
                    "UPDATE channel_memberships SET permissions_json=?, updated_at=? WHERE user_id=? AND channel_id=?",
                    (json.dumps(DEFAULT_ADMIN_PERMISSIONS), now_ts, admin_row["user_id"], admin_row["channel_id"]),
                )

        # ثبت مقادیر پیش‌فرض تنظیمات عمومی در صورت نبودن
        defaults = {
            "system_timezone": DEFAULT_TIMEZONE,
            "auto_backup_hours": "24",
            "fast_ban_threshold": "5",
            "fast_ban_window": "60",
            "db_schema_version": "3.1.0",
        }
        for k, v in defaults.items():
            con.execute("INSERT OR IGNORE INTO settings(key, value, updated_at) VALUES(?, ?, ?)", (k, v, now_ts))

        # ثبت مالک اصلی سامانه به عنوان Global Owner
        con.execute("""
            INSERT INTO bot_users(user_id, role, first_seen, last_seen)
            VALUES(?, 'global_owner', ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET role='global_owner', last_seen=excluded.last_seen
        """, (OWNER_ID, now_ts, now_ts))

def log_audit(actor_id: int, action: str, details: str = "", target_id: str = "", result: str = "ok") -> None:
    """ثبت رویداد در گزارش ممیزی سیستم"""
    try:
        with db_session() as con:
            con.execute("""
                INSERT INTO audit_logs(actor_id, action_type, details, target_id, result, created_at)
                VALUES(?, ?, ?, ?, ?, ?)
            """, (actor_id, action, details, str(target_id), result, now_utc_str()))
    except Exception as exc:
        logger.warning("Audit log write failed: %s", exc)

# =========================================================
#            سیستم احراز هویت و مدیریت نقش‌ها
# =========================================================

def register_or_update_user(user: User) -> Dict[str, Any]:
    """ثبت یا به‌روزرسانی مشخصات کاربر تلگرام"""
    uid = user.id
    uname = (user.username or "").strip()
    fname = (user.first_name or "").strip()
    lname = (user.last_name or "").strip()
    now_ts = now_utc_str()

    with db_session() as con:
        row = con.execute("SELECT * FROM bot_users WHERE user_id=?", (uid,)).fetchone()
        if not row:
            role = "global_owner" if uid == OWNER_ID else "guest"
            con.execute("""
                INSERT INTO bot_users(user_id, username, first_name, last_name, role, first_seen, last_seen)
                VALUES(?, ?, ?, ?, ?, ?, ?)
            """, (uid, uname, fname, lname, role, now_ts, now_ts))
            return {"user_id": uid, "role": role, "is_new": True}
        else:
            role = "global_owner" if uid == OWNER_ID else row["role"]
            con.execute("""
                UPDATE bot_users
                SET username=?, first_name=?, last_name=?, role=?, last_seen=?
                WHERE user_id=?
            """, (uname, fname, lname, role, now_ts, uid))
            return {"user_id": uid, "role": role, "is_new": False}

def is_super_owner(user_id: int) -> bool:
    """آیا کاربر مالک عالی و سراسری کل سامانه است؟"""
    return int(user_id) == int(OWNER_ID)

def is_owner(user_id: int) -> bool:
    """آیا کاربر مالک سراسری یا مالک تأییدشده حداقل یک کانال است؟"""
    if is_super_owner(user_id):
        return True
    with db_session() as con:
        row = con.execute("SELECT 1 FROM channels WHERE owner_id=? LIMIT 1", (user_id,)).fetchone()
    return bool(row)

def get_user_channel_role(user_id: int, channel_id: int) -> str:
    """نقش قطعی در یک کانال؛ نقش owner فقط از channels.owner_id استخراج می‌شود."""
    if is_super_owner(user_id):
        return "global_owner"
    with db_session() as con:
        ch = con.execute("SELECT owner_id FROM channels WHERE id=?", (channel_id,)).fetchone()
        if not ch:
            return "guest"
        if ch["owner_id"] is not None and int(ch["owner_id"]) == int(user_id):
            return "owner"
        mem = con.execute(
            "SELECT role FROM channel_memberships WHERE user_id=? AND channel_id=? AND is_active=1",
            (user_id, channel_id),
        ).fetchone()
    if mem and mem["role"] in ("admin", "writer"):
        return str(mem["role"])
    # رکورد owner بدون تطابق با channels.owner_id، مجوز محسوب نمی‌شود.
    return "guest"

def is_channel_owner(user_id: int, channel_id: int) -> bool:
    """Only the canonical channel owner (or global system owner) owns a channel."""
    if is_super_owner(user_id):
        return True
    with db_session() as con:
        row = con.execute("SELECT owner_id FROM channels WHERE id=?", (channel_id,)).fetchone()
    return bool(row and row["owner_id"] is not None and int(row["owner_id"]) == int(user_id))

def has_channel_access(user_id: int, channel_id: int) -> bool:
    """Only canonical owner or active admin/writer membership can view a channel."""
    if is_channel_owner(user_id, channel_id):
        return True
    with db_session() as con:
        row = con.execute(
            "SELECT 1 FROM channel_memberships WHERE user_id=? AND channel_id=? "
            "AND is_active=1 AND role IN ('admin','writer')",
            (user_id, channel_id),
        ).fetchone()
    return bool(row)

def get_post_channel_ids(post_id: int) -> List[int]:
    with db_session() as con:
        rows = con.execute("SELECT channel_id FROM post_targets WHERE post_id=? ORDER BY channel_id", (post_id,)).fetchall()
    return [int(r["channel_id"]) for r in rows]

def get_user_channel_ids(user_id: int, permission: Optional[str] = None) -> List[int]:
    with db_session() as con:
        if is_super_owner(user_id):
            rows = con.execute("SELECT id FROM channels WHERE is_active=1").fetchall()
        else:
            rows = con.execute("""SELECT DISTINCT c.id FROM channels c
                LEFT JOIN channel_memberships cm
                  ON cm.channel_id=c.id AND cm.user_id=? AND cm.is_active=1
                 AND cm.role IN ('admin','writer')
                WHERE c.is_active=1 AND (c.owner_id=? OR cm.user_id=?)""",
                (user_id, user_id, user_id)).fetchall()
    ids = [int(r["id"]) for r in rows]
    if permission:
        ids = [cid for cid in ids if has_channel_permission(user_id, cid, permission)]
    return ids

async def notify_channel_owners(bot, channel_ids: List[int], message_text: str, exclude_user_id: Optional[int] = None) -> None:
    """Deliver operational notices to every affected channel owner, deduplicated."""
    if not channel_ids:
        return
    unique_ids = sorted(set(int(cid) for cid in channel_ids))
    placeholders = ",".join("?" for _ in unique_ids)
    with db_session() as con:
        rows = con.execute(
            f"SELECT id, title, owner_id FROM channels WHERE id IN ({placeholders})", tuple(unique_ids)
        ).fetchall()
    recipients = {}
    unresolved = []
    for row in rows:
        if row["owner_id"] is not None:
            recipients[int(row["owner_id"])] = int(row["owner_id"])
        else:
            unresolved.append(str(row["title"] or row["id"]))
    if unresolved and OWNER_ID:
        recipients.setdefault(int(OWNER_ID), int(OWNER_ID))
    for owner_id in sorted(recipients):
        if exclude_user_id is not None and owner_id == int(exclude_user_id):
            continue
        text = message_text
        if unresolved and owner_id == int(OWNER_ID):
            text = ("⚠️ مالک رسمی تلگرامی برای این کانال(ها) هنوز در دیتابیس تأیید نشده است: "
                    + html.escape('، '.join(unresolved)) + "\n\n") + text
        try:
            await bot.send_message(chat_id=owner_id, text=text, parse_mode=ParseMode.HTML)
        except Exception as exc:
            logger.warning("Could not notify channel owner %s: %s", owner_id, exc)
            if OWNER_ID and owner_id != int(OWNER_ID):
                try:
                    await bot.send_message(chat_id=OWNER_ID, text=f"⚠️ پیام زیر به مالک کانال <code>{owner_id}</code> تحویل نشد.\n\n{message_text}", parse_mode=ParseMode.HTML)
                except Exception:
                    pass

def can_access_post(user_id: int, post_id: int, permission: str = "view") -> bool:
    """Authorize a post against every destination; authors only get their own draft rights."""
    if is_super_owner(user_id):
        return True
    with db_session() as con:
        post = con.execute("SELECT author_id FROM posts WHERE id=?", (post_id,)).fetchone()
        targets = con.execute("SELECT channel_id FROM post_targets WHERE post_id=?", (post_id,)).fetchall()
    if not post:
        return False
    channel_ids = [int(r["channel_id"]) for r in targets]
    if not channel_ids:
        if permission in ("view", "edit_own", "can_delete_own"):
            return int(post["author_id"]) == int(user_id)
        return False
    if permission == "view":
        return all(has_channel_access(user_id, cid) for cid in channel_ids)
    if permission == "edit_own":
        if int(post["author_id"]) != int(user_id):
            return False
        return all(has_channel_permission(user_id, cid, "can_edit_own") or is_channel_owner(user_id, cid) for cid in channel_ids)
    if permission == "can_delete_own":
        if int(post["author_id"]) != int(user_id):
            return False
        return all(has_channel_permission(user_id, cid, "can_delete_own") or is_channel_owner(user_id, cid) for cid in channel_ids)
    if permission == "can_publish" and int(post["author_id"]) == int(user_id):
        if all(has_channel_permission(user_id, cid, "can_publish_own") or is_channel_owner(user_id, cid) for cid in channel_ids):
            return True
    return all(has_channel_permission(user_id, cid, permission) for cid in channel_ids)

def has_channel_permission(user_id: int, channel_id: int, permission: str) -> bool:
    """Strict role allowlists: a writer cannot gain admin/owner powers via stale JSON."""
    if permission in {"can_compose", "can_publish", "can_publish_own", "can_schedule"}:
        with db_session() as con:
            active = con.execute("SELECT is_active FROM channels WHERE id=?", (channel_id,)).fetchone()
        if not active or not active["is_active"]:
            return False
    if is_super_owner(user_id) or is_channel_owner(user_id, channel_id):
        return True
    with db_session() as con:
        mem = con.execute("""
            SELECT role, permissions_json FROM channel_memberships
            WHERE user_id=? AND channel_id=? AND is_active=1
        """, (user_id, channel_id)).fetchone()
    if not mem:
        return False
    role = mem["role"]
    # Ownership is canonical in channels.owner_id; a membership role cannot elevate.
    if role == "admin":
        allowed = DEFAULT_ADMIN_PERMISSIONS
    elif role == "writer":
        allowed = DEFAULT_WRITER_PERMISSIONS
    else:
        return False
    if permission not in allowed:
        return False
    try:
        perms = json.loads(mem["permissions_json"] or "{}")
        if not isinstance(perms, dict):
            return bool(allowed.get(permission, False))
        return bool(perms.get(permission, allowed.get(permission, False)))
    except (TypeError, ValueError, json.JSONDecodeError):
        return bool(allowed.get(permission, False))

def can_view_scheduled_post(user_id: int, post_id: int) -> bool:
    """Owners/managers see their channel queue; writers may inspect only their own queued posts."""
    if not can_access_post(user_id, post_id, "view"):
        return False
    if is_super_owner(user_id) or can_access_post(user_id, post_id, "can_schedule") or can_access_post(user_id, post_id, "can_publish"):
        return True
    with db_session() as con:
        row = con.execute("SELECT author_id FROM posts WHERE id=?", (post_id,)).fetchone()
    return bool(row and int(row["author_id"]) == int(user_id))

def get_visible_scheduled_posts(user_id: int) -> List[Dict[str, Any]]:
    """Fetch only queue items in the user's own posts or channels they can manage.

    Filtering by authorized channel IDs before ordering avoids the old global LIMIT
    hiding a writer's own queued posts behind unrelated channels' jobs.
    """
    if is_super_owner(user_id):
        with db_session() as con:
            rows = con.execute("""SELECT sp.post_id, sp.scheduled_at, sp.retry_count,
                    p.author_id, p.content_type, p.text_content
                FROM scheduled_posts sp JOIN posts p ON p.id=sp.post_id
                WHERE sp.status='pending'
                  AND EXISTS (SELECT 1 FROM post_targets pt WHERE pt.post_id=p.id)
                ORDER BY sp.scheduled_at ASC""").fetchall()
        return [dict(r) for r in rows]

    managed_ids = sorted(set(get_user_channel_ids(user_id, "can_schedule") +
                             get_user_channel_ids(user_id, "can_publish")))
    where_parts = ["p.author_id=?"]
    args: List[Any] = [int(user_id)]
    if managed_ids:
        marks = ",".join("?" for _ in managed_ids)
        where_parts.append(
            f"EXISTS (SELECT 1 FROM post_targets pt WHERE pt.post_id=p.id AND pt.channel_id IN ({marks}))"
        )
        args.extend(managed_ids)
    where_sql = " OR ".join(f"({x})" for x in where_parts)
    with db_session() as con:
        rows = con.execute(f"""SELECT sp.post_id, sp.scheduled_at, sp.retry_count,
                p.author_id, p.content_type, p.text_content
            FROM scheduled_posts sp JOIN posts p ON p.id=sp.post_id
            WHERE sp.status='pending'
              AND EXISTS (SELECT 1 FROM post_targets pt0 WHERE pt0.post_id=p.id)
              AND ({where_sql})
            ORDER BY sp.scheduled_at ASC""", tuple(args)).fetchall()
    return [dict(r) for r in rows if can_view_scheduled_post(user_id, int(r["post_id"]))]

def get_user_primary_role(user_id: int) -> str:
    """تعیین بالاترین سطح نقش کلی کاربر برای نمایش منوی اصلی مناسب"""
    if is_super_owner(user_id):
        return "global_owner"

    with db_session() as con:
        # آیا کاربر مالک کانالی هست؟
        is_ch_owner = con.execute("SELECT id FROM channels WHERE owner_id=? LIMIT 1", (user_id,)).fetchone()
        if is_ch_owner:
            return "owner"
        # role='owner' in memberships is intentionally ignored; channels.owner_id is authoritative.

        # آیا کاربر ادمین کانالی هست؟
        is_admin = con.execute("SELECT id FROM channel_memberships WHERE user_id=? AND role='admin' AND is_active=1 LIMIT 1", (user_id,)).fetchone()
        if is_admin:
            return "admin"

        # آیا کاربر نویسنده کانالی هست؟
        is_writer = con.execute("SELECT id FROM channel_memberships WHERE user_id=? AND role='writer' AND is_active=1 LIMIT 1", (user_id,)).fetchone()
        if is_writer:
            return "writer"

        # نقش legacy بدون عضویت صریح در یک کانال، دسترسی ایجاد نمی‌کند.

    return "guest"

def get_user_role(user_id: int) -> str:
    """تابع سازگار جهت بازگردانی نقش کاربر"""
    return get_user_primary_role(user_id)

def is_authorized_editor(user_id: int) -> bool:
    """آیا کاربر مجاز به استفاده از استودیوی تولید محتوا است؟"""
    role = get_user_primary_role(user_id)
    return role in ("global_owner", "owner", "admin", "writer")

# =========================================================
#          سیستم State Machine و ویزاردهای تعاملی
# =========================================================

def set_user_state(user_id: int, state: str, data: Optional[Dict[str, Any]] = None, panel_msg_id: Optional[int] = None) -> None:
    """ذخیره وضعیت ویزارد کاربر به صورت پایدار در SQLite"""
    payload = json.dumps(data or {}, ensure_ascii=False)
    now_ts = now_utc_str()
    with db_session() as con:
        if panel_msg_id is not None:
            con.execute("""
                INSERT INTO user_states(user_id, state, data_json, active_panel_msg_id, updated_at)
                VALUES(?, ?, ?, ?, ?)
                ON CONFLICT(user_id) DO UPDATE SET
                    state=excluded.state,
                    data_json=excluded.data_json,
                    active_panel_msg_id=excluded.active_panel_msg_id,
                    updated_at=excluded.updated_at
            """, (user_id, state, payload, panel_msg_id, now_ts))
        else:
            con.execute("""
                INSERT INTO user_states(user_id, state, data_json, updated_at)
                VALUES(?, ?, ?, ?)
                ON CONFLICT(user_id) DO UPDATE SET
                    state=excluded.state,
                    data_json=excluded.data_json,
                    updated_at=excluded.updated_at
            """, (user_id, state, payload, now_ts))

def get_user_state(user_id: int) -> Tuple[Optional[str], Dict[str, Any], Optional[int]]:
    """بازیابی وضعیت فعلی کاربر"""
    with db_session() as con:
        row = con.execute("SELECT state, data_json, active_panel_msg_id FROM user_states WHERE user_id=?", (user_id,)).fetchone()
        if not row:
            return None, {}, None
        try:
            return row["state"], json.loads(row["data_json"] or "{}"), row["active_panel_msg_id"]
        except Exception:
            return row["state"], {}, row["active_panel_msg_id"]

def clear_user_state(user_id: int) -> None:
    """پاک‌سازی کامل وضعیت ویزارد کاربر"""
    with db_session() as con:
        con.execute("DELETE FROM user_states WHERE user_id=?", (user_id,))

# =========================================================
#            سیستم ساخت کیبوردهای دکمه‌محور تلگرام
# =========================================================

def btn(text: str, callback_data: Optional[str] = None, url: Optional[str] = None, web_app_url: Optional[str] = None) -> InlineKeyboardButton:
    """تولید استاندارد دکمه شیشه‌ای اینلاین با کنترل سقف ۶۴ بایت CallbackData"""
    if url:
        return InlineKeyboardButton(text=text, url=url)
    if web_app_url:
        return InlineKeyboardButton(text=text, web_app=WebAppInfo(url=web_app_url))
    cd = callback_data or ""
    if len(cd.encode("utf-8")) > TELEGRAM_CALLBACK_LIMIT:
        logger.error("Rejected oversized callback_data (%s bytes): %r", len(cd.encode("utf-8")), cd)
        raise ValueError("Telegram callback_data must not exceed 64 UTF-8 bytes")
    return InlineKeyboardButton(text=text, callback_data=cd)

def guest_menu_keyboard() -> InlineKeyboardMarkup:
    """منوی کامل و استاندارد کاربر مهمان با توضیحات و گزینه‌های مستقل"""
    return InlineKeyboardMarkup([
        [btn("📖 معرفی سامانه", "gst:intro"), btn("📚 راهنمای جامع ربات", "gst:guide")],
        [btn("✍️ درخواست نویسندگی", "req:writer_start"), btn("👑 اتصال کانال جدید", "ch:add_wizard")],
        [btn("🛡 درخواست ادمینی", "req:admin_start"), btn("📡 کانال‌های من", "gst:my_channels")],
        [btn("📋 وضعیت درخواست‌های من", "req:my_status"), btn("👤 حساب کاربری", "gst:profile")],
        [btn("💬 پشتیبانی و توسعه‌دهنده (@OUNEN)", "gst:support")],
    ])

def writer_menu_keyboard() -> InlineKeyboardMarkup:
    """نویسنده همچنان کاربر کامل ربات است و می‌تواند کانال خودش را متصل کند."""
    return InlineKeyboardMarkup([
        [btn("✍️ ساخت پست جدید", "cp:start"), btn("📢 کانال‌های من", "gst:my_channels")],
        [btn("📰 آرشیو پست‌های منتشرشده قبلی", "arc:list:0"), btn("📥 صندوق ورودی من", "inb:list")],
        [btn("⏰ صف زمان‌بندی و وضعیت پست‌های من", "sch:menu")],
        [btn("👑 اتصال کانال متعلق به خودم", "ch:add_wizard")],
        [btn("✍️ درخواست نویسندگی در کانال دیگر", "req:writer_start"), btn("🛡 درخواست ادمینی", "req:admin_start")],
        [btn("🚪 خروج از نقش نویسنده", "writer:leave_menu"), btn("📋 وضعیت درخواست‌ها", "req:my_status")],
        [btn("👤 حساب کاربری", "gst:profile"), btn("📚 راهنما", "hlp:compose")],
    ])

def admin_menu_keyboard() -> InlineKeyboardMarkup:
    """منوی ادمین‌های کانال‌ها با دسترسی‌های عملیاتی"""
    return InlineKeyboardMarkup([
        [btn("✍️ ساخت و انتشار پست", "cp:start"), btn("📢 کانال‌های تحت مدیریت من", "ch:list")],
        [btn("🕒 صف و زمان‌بندی انتشار", "sch:menu"), btn("📰 آرشیو پست‌های منتشرشده قبلی", "arc:list:0")],
        [btn("📥 صندوق ورودی محتوا", "inb:list"), btn("👥 همکاران کانال", "adm:channels")],
        [btn("🔘 قالب‌های دکمه‌های من", "btnm:menu")],
        [btn("📩 درخواست‌های واگذارشده", "req:owner_inbox"), btn("📚 راهنمای ادمین", "hlp:menu")],
        [btn("👑 اتصال کانال متعلق به خودم", "ch:add_wizard"), btn("✍️ درخواست نویسندگی", "req:writer_start")],
        [btn("🛡 درخواست ادمینی", "req:admin_start"), btn("🚪 خروج از نقش نویسنده", "writer:leave_menu")],
    ])

def owner_menu_keyboard() -> InlineKeyboardMarkup:
    """منوی مالکان کانال‌ها با دسترسی‌های مدیریتی کامل"""
    return InlineKeyboardMarkup([
        [btn("📊 داشبورد و آمار کانال‌ها", "m:dash"), btn("📢 مدیریت کانال‌های من", "ch:list")],
        [btn("✍️ استودیوی ساخت پست", "cp:start"), btn("🕒 زمان‌بندی و صف انتشار", "sch:menu")],
        [btn("📰 آرشیو پست‌های منتشرشده قبلی", "arc:list:0"), btn("📥 صندوق ورودی محتوا", "inb:list")],
        [btn("👥 مدیران و نویسندگان کانال", "adm:channels"), btn("📩 بررسی درخواست‌های ورودی", "req:owner_inbox")],
        [btn("👑 اتصال کانال خودم", "ch:add_wizard"), btn("🚪 خروج از نقش نویسنده", "writer:leave_menu")],
        [btn("✍️ درخواست نویسندگی", "req:writer_start"), btn("🛡 درخواست ادمینی", "req:admin_start")],
        [btn("🔘 قالب‌های دکمه شیشه‌ای", "btnm:menu")],
        [btn("📚 راهنمای جامع و کاتالوگ", "hlp:menu")],
    ])

def super_owner_menu_keyboard() -> InlineKeyboardMarkup:
    """منوی مالک سراسری کل سامانه (Super Owner / Global Owner)"""
    return InlineKeyboardMarkup([
        [btn("👑 پنل مدیریت عالی سامانه", "sowner:menu"), btn("📊 داشبورد کل سیستم", "m:dash")],
        [btn("🚪 مدیریت نقش‌های نویسندگی", "writer:leave_menu"), btn("👑 اتصال کانال", "ch:add_wizard")],
        [btn("📢 مدیریت تمام کانال‌ها", "ch:list"), btn("✍️ استودیوی ساخت پست", "cp:start")],
        [btn("🕒 زمان‌بندی و صف انتشار", "sch:menu"), btn("📰 آرشیو پست‌های منتشرشده", "arc:list:0")],
        [btn("📥 صندوق ورودی محتوا", "inb:list"), btn("👥 مدیران و نویسندگان", "adm:channels")],
        [btn("📢 ارسال پیام همگانی (Broadcast)", "bc:menu"), btn("🔒 عضویت اجباری سراسری", "gfjoin:menu")],
        [btn("🔘 قالب‌های دکمه شیشه‌ای", "btnm:menu"), btn("🗄 پشتیبان‌گیری و بازیابی", "bkp:menu")],
        [btn("🧰 ممیزی و وضعیت سیستم", "diag:menu"), btn("📚 راهنما و کاتالوگ", "hlp:menu")],
    ])

def main_menu_keyboard(role: str) -> InlineKeyboardMarkup:
    """منوی اصلی بر اساس سطح دسترسی واقعی کاربر"""
    if role == "global_owner":
        return super_owner_menu_keyboard()
    elif role == "owner":
        return owner_menu_keyboard()
    elif role == "admin":
        return admin_menu_keyboard()
    elif role == "writer":
        return writer_menu_keyboard()
    else:
        return guest_menu_keyboard()

def make_forced_join_keyboard(channels: List[Dict[str, Any]]) -> InlineKeyboardMarkup:
    """ساخت کیبورد عضویت اجباری به همراه دکمه بررسی مجدد"""
    kb = []
    for ch in channels:
        kb.append([btn(f"📢 عضویت در «{ch['title']}»", url=ch["invite_link"])])
    kb.append([btn("🔄 بررسی مجدد عضویت", "check_join_refresh")])
    return InlineKeyboardMarkup(kb)

# =========================================================
#             بخش پنجم: مدیریت کامل کانال‌ها
# =========================================================

async def verify_channel_and_get_info(bot, chat_ref: Union[int, str], requester_id: Optional[int] = None) -> Dict[str, Any]:
    """اعتبارسنجی کانال و (در زمان اتصال اولیه) احراز مالک واقعی کانال"""
    try:
        chat = await bot.get_chat(chat_ref)
        if chat.type != ChatType.CHANNEL:
            return {"ok": False, "error": "چت واردشده از نوع کانال نیست (گروه یا سوپرگروه پذیرفته نمی‌شود)."}

        me = await bot.get_me()
        member = await bot.get_chat_member(chat.id, me.id)

        channel_creator_id = None
        try:
            administrators = await bot.get_chat_administrators(chat.id)
            creator = next((a for a in administrators if str(getattr(a.status, "value", a.status)) == "creator"), None)
            channel_creator_id = creator.user.id if creator else None
        except Exception:
            channel_creator_id = None

        requester_is_creator = False
        if requester_id is not None:
            try:
                requester_member = await bot.get_chat_member(chat.id, requester_id)
                requester_is_creator = str(getattr(requester_member.status, "value", requester_member.status)) == "creator"
            except Exception:
                requester_is_creator = False

        if member.status != ChatMemberStatus.ADMINISTRATOR:
            return {"ok": False, "error": "ربات در این کانال عضو یا ادمین نیست! ابتدا ربات را با اختیارات کامل در کانال ادمین کنید."}

        can_post = getattr(member, "can_post_messages", False)
        can_edit = getattr(member, "can_edit_messages", False)
        can_delete = getattr(member, "can_delete_messages", False)
        can_pin = getattr(member, "can_pin_messages", False)
        if not can_post:
            return {"ok": False, "channel_creator_id": channel_creator_id, "error": "ربات ادمین است اما مجوز ارسال پست در کانال را ندارد. دسترسی Post Messages را فعال کنید."}

        member_count = 0
        try:
            member_count = await bot.get_chat_member_count(chat.id)
        except Exception:
            pass

        return {
            "ok": True,
            "requester_is_creator": requester_is_creator,
            "channel_creator_id": channel_creator_id,
            "chat_id": chat.id,
            "title": chat.title or "",
            "username": chat.username or "",
            "member_count": member_count,
            "can_post": can_post,
            "can_edit": can_edit,
            "can_delete": can_delete,
            "can_pin": can_pin,
            "discussion_chat_id": getattr(chat, "linked_chat_id", None),
        }
    except BadRequest as exc:
        return {"ok": False, "error": f"خطای تلگرام: {str(exc)}"}
    except Exception as exc:
        return {"ok": False, "error": f"خطای پیش‌بینی نشده: {str(exc)}"}

def add_or_update_channel(info: Dict[str, Any], owner_id: int) -> int:
    """Create a channel only for its verified creator; updates never transfer ownership."""
    chat_id = int(info["chat_id"])
    now_ts = now_utc_str()
    with db_session() as con:
        existing = con.execute("SELECT id, owner_id FROM channels WHERE chat_id=?", (chat_id,)).fetchone()
        if existing:
            channel_id = int(existing["id"])
            recorded_owner = int(existing["owner_id"] or 0)
            if not is_super_owner(owner_id):
                actual_creator = int(info.get("channel_creator_id") or (owner_id if info.get("requester_is_creator", False) else 0))
                if not info.get("requester_is_creator", False) or actual_creator != int(owner_id):
                    raise PermissionError("فقط Creator فعلی تلگرام مالک این کانال محسوب می‌شود؛ ادمین یا مالک قبلی اجازه اتصال مجدد به‌عنوان مالک را ندارد.")
                if recorded_owner != int(owner_id):
                    con.execute("UPDATE channels SET owner_id=? WHERE id=?", (owner_id, channel_id))
                    con.execute("UPDATE channel_memberships SET is_active=0, updated_at=? WHERE channel_id=? AND role='owner' AND user_id<>?", (now_ts, channel_id, owner_id))
                    con.execute("""INSERT INTO channel_memberships(user_id, channel_id, role, permissions_json, is_active, added_by, created_at, updated_at)
                        VALUES(?, ?, 'owner', '{"all": true}', 1, ?, ?, ?)
                        ON CONFLICT(user_id, channel_id) DO UPDATE SET role='owner', permissions_json='{"all": true}', is_active=1, updated_at=excluded.updated_at""",
                        (owner_id, channel_id, owner_id, now_ts, now_ts))
            con.execute("""
                UPDATE channels SET title=?, username=?, member_count=?, discussion_chat_id=?,
                    bot_can_post=?, bot_can_edit=?, bot_can_delete=?, bot_can_pin=?,
                    last_health_check=?, is_active=1 WHERE id=?
            """, (
                info["title"], info["username"], info["member_count"], info["discussion_chat_id"],
                int(bool(info["can_post"])), int(bool(info["can_edit"])),
                int(bool(info["can_delete"])), int(bool(info["can_pin"])), now_ts, channel_id,
            ))
            # Crucial: never create/update a membership for the actor during a health refresh.
        else:
            actual_creator = int(info.get("channel_creator_id") or 0)
            if is_super_owner(owner_id):
                if actual_creator <= 0:
                    raise PermissionError("شناسه Creator فعلی کانال از تلگرام قابل تأیید نیست؛ برای جلوگیری از ثبت مالک اشتباه، مالک واقعی باید خودش کانال را متصل کند.")
            else:
                actual_creator = actual_creator or int(owner_id)
                if not info.get("requester_is_creator", False) or actual_creator != int(owner_id):
                    raise PermissionError("فقط Creator فعلی (مالک واقعی) کانال می‌تواند آن را به حساب خود متصل کند.")
            channel_owner_id = actual_creator
            cur = con.execute("""
                INSERT INTO channels(
                    chat_id, title, username, owner_id, is_active, member_count,
                    discussion_chat_id, bot_can_post, bot_can_edit, bot_can_delete,
                    bot_can_pin, last_health_check, created_at
                ) VALUES(?, ?, ?, ?, 1, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                chat_id, info["title"], info["username"], channel_owner_id, info["member_count"],
                info["discussion_chat_id"], int(bool(info["can_post"])), int(bool(info["can_edit"])),
                int(bool(info["can_delete"])), int(bool(info["can_pin"])), now_ts, now_ts,
            ))
            channel_id = int(cur.lastrowid)
            con.execute("""
                INSERT INTO channel_memberships(user_id, channel_id, role, permissions_json, is_active, added_by, created_at, updated_at)
                VALUES(?, ?, 'owner', '{"all": true}', 1, ?, ?, ?)
            """, (channel_owner_id, channel_id, owner_id, now_ts, now_ts))

        con.execute("""
            INSERT OR IGNORE INTO channel_settings(channel_id, allow_writer_requests, allow_admin_requests, auto_approve_writers, watermark_active, updated_at)
            VALUES(?, 1, 1, 0, 0, ?)
        """, (channel_id, now_ts))
        con.execute("""
            INSERT OR IGNORE INTO admin_security_rules(channel_id, max_bans_limit, window_seconds, auto_demote_enabled, is_guard_active)
            VALUES(?, 5, 60, 1, 1)
        """, (channel_id,))
        return channel_id

def update_channel_health(info: Dict[str, Any]) -> None:
    """Refresh technical channel metadata without touching owner or memberships."""
    with db_session() as con:
        con.execute("""
            UPDATE channels SET title=?, username=?, member_count=?, discussion_chat_id=?,
                bot_can_post=?, bot_can_edit=?, bot_can_delete=?, bot_can_pin=?,
                last_health_check=?, last_error='' WHERE chat_id=?
        """, (
            info["title"], info["username"], info["member_count"], info["discussion_chat_id"],
            int(bool(info["can_post"])), int(bool(info["can_edit"])),
            int(bool(info["can_delete"])), int(bool(info["can_pin"])), now_utc_str(), info["chat_id"],
        ))

async def reconcile_channel_creator(bot, channel_id: int) -> Optional[Dict[str, Any]]:
    """Sync stored ownership to Telegram's current Creator; never trusts stale local roles."""
    with db_session() as con:
        channel = con.execute("SELECT id, chat_id, title, owner_id FROM channels WHERE id=?", (channel_id,)).fetchone()
    if not channel:
        return None
    info = await verify_channel_and_get_info(bot, int(channel["chat_id"]))
    creator_id = int(info.get("channel_creator_id") or 0)
    old_owner_id = int(channel["owner_id"] or 0)
    if creator_id <= 0 or creator_id == old_owner_id:
        return None

    now_ts = now_utc_str()
    with db_session() as con:
        current = con.execute("SELECT owner_id FROM channels WHERE id=?", (channel_id,)).fetchone()
        if not current or int(current["owner_id"] or 0) != old_owner_id:
            return None
        con.execute("UPDATE channels SET owner_id=? WHERE id=?", (creator_id, channel_id))
        con.execute("UPDATE channel_memberships SET is_active=0, updated_at=? WHERE channel_id=? AND role='owner' AND user_id<>?", (now_ts, channel_id, creator_id))
        con.execute("""INSERT INTO channel_memberships(user_id, channel_id, role, permissions_json, is_active, added_by, created_at, updated_at)
            VALUES(?, ?, 'owner', '{"all": true}', 1, ?, ?, ?)
            ON CONFLICT(user_id, channel_id) DO UPDATE SET role='owner', permissions_json='{"all": true}', is_active=1, updated_at=excluded.updated_at""",
            (creator_id, channel_id, OWNER_ID or creator_id, now_ts, now_ts))
        if info.get("ok"):
            con.execute("""UPDATE channels SET title=?, username=?, member_count=?, discussion_chat_id=?,
                bot_can_post=?, bot_can_edit=?, bot_can_delete=?, bot_can_pin=?, last_health_check=? WHERE id=?""",
                (info["title"], info["username"], info["member_count"], info["discussion_chat_id"],
                 int(bool(info["can_post"])), int(bool(info["can_edit"])), int(bool(info["can_delete"])),
                 int(bool(info["can_pin"])), now_ts, channel_id))
    log_audit(OWNER_ID or old_owner_id, "channel_update", f"همگام‌سازی مالکیت کانال #{channel_id} با Creator فعلی تلگرام؛ مالک قبلی {old_owner_id}، مالک جدید {creator_id}", str(channel_id))
    notice = (f"🔐 مالکیت کانال «{html.escape(channel['title'])}» با وضعیت واقعی تلگرام همگام شد.\n"
              f"مالک قبلی: <code>{old_owner_id}</code>\nمالک فعلی (Creator): <code>{creator_id}</code>\n"
              "دسترسی مالک قبلی به این کانال لغو شد.")
    if old_owner_id:
        try:
            await bot.send_message(chat_id=old_owner_id, text=notice, parse_mode=ParseMode.HTML)
        except Exception:
            pass
    await notify_channel_owners(bot, [channel_id], f"👑 شما به‌عنوان Creator فعلی تلگرام، مالک کانال «{html.escape(channel['title'])}» در سامانه ثبت شدید.", exclude_user_id=old_owner_id)
    return {"channel_id": channel_id, "old_owner_id": old_owner_id, "new_owner_id": creator_id, "title": channel["title"]}

async def reconcile_ownership_for_callback(bot, user_id: int, callback_data: str) -> List[Dict[str, Any]]:
    """Before showing protected data/actions, reconcile any channel the user still owns locally."""
    if is_super_owner(user_id):
        return []
    parts = callback_data.split(":")
    prefix = parts[0] if parts else ""
    action = parts[1] if len(parts) > 1 else ""
    channel_ids = set()
    broad_views = {
        "ch:list", "adm:channels", "req:owner_inbox", "m:dash", "sch:menu",
        "cp:start", "gst:my_channels", "inb:cat:scheduled", "inb:cat:immediate",
    }
    if callback_data in broad_views or (prefix == "arc" and action == "list"):
        with db_session() as con:
            rows = con.execute("SELECT id FROM channels WHERE owner_id=?", (user_id,)).fetchall()
        channel_ids.update(int(r["id"]) for r in rows)
    elif prefix in ("ch", "wm", "sec", "adm") and len(parts) >= 3 and parts[2].lstrip("-").isdigit():
        channel_ids.add(int(parts[2]))
    elif prefix == "req" and action in ("list", "delegate_toggle") and len(parts) >= 3 and parts[2].isdigit():
        channel_ids.add(int(parts[2]))
    elif prefix in ("wreq", "areq", "wmreq") and len(parts) >= 3 and parts[2].isdigit():
        table = {"wreq": "writer_requests", "areq": "admin_requests", "wmreq": "watermark_change_requests"}[prefix]
        with db_session() as con:
            row = con.execute(f"SELECT channel_id FROM {table} WHERE id=?", (int(parts[2]),)).fetchone()
        if row:
            channel_ids.add(int(row["channel_id"]))
    elif prefix == "appr" and len(parts) >= 3 and parts[2].isdigit():
        channel_ids.update(get_post_channel_ids(int(parts[2])))
    elif prefix == "cp" and len(parts) >= 3 and parts[2].isdigit():
        if action == "start_for":
            channel_ids.add(int(parts[2]))
        else:
            channel_ids.update(get_post_channel_ids(int(parts[2])))
    elif prefix in ("bb", "arc", "sch") and len(parts) >= 3 and parts[2].isdigit():
        channel_ids.update(get_post_channel_ids(int(parts[2])))
    elif prefix == "btnm" and len(parts) >= 3:
        if action == "apply" and len(parts) >= 4 and parts[3].isdigit():
            channel_ids.update(get_post_channel_ids(int(parts[3])))
        elif action in ("save_from", "load_to") and parts[2].isdigit():
            channel_ids.update(get_post_channel_ids(int(parts[2])))

    changed = []
    for cid in sorted(channel_ids):
        if is_channel_owner(user_id, cid):
            result = await reconcile_channel_creator(bot, cid)
            if result:
                changed.append(result)
    return changed

def apply_channel_watermark(text: str, channel_id: int) -> str:
    """
    اعمال واترمارک اختصاصی کانال با حفظ قطعی و بدون تغییر تمام لینک‌ها، انتیتی‌ها و تگ‌های HTML.
    تگ‌های <a href="..."> یا <b> یا <code> به هیچ وجه پاک یا تخریب نمی‌شوند.
    """
    if not text:
        return text

    with db_session() as con:
        cs = con.execute("""
            SELECT watermark_text, watermark_pos, watermark_active, watermark_separator
            FROM channel_settings WHERE channel_id=?
        """, (channel_id,)).fetchone()

        if not cs or not cs["watermark_active"] or not cs["watermark_text"]:
            # fallback به جدول channels در صورت وجود
            ch = con.execute("SELECT watermark_text, watermark_enabled, watermark_position FROM channels WHERE id=?", (channel_id,)).fetchone()
            if not ch or not ch["watermark_enabled"] or not ch["watermark_text"]:
                return text
            wm_text = ch["watermark_text"].strip()
            wm_pos = ch["watermark_position"] or "bottom"
            wm_sep = "\n\n"
        else:
            wm_text = cs["watermark_text"].strip()
            wm_pos = cs["watermark_pos"] or "bottom"
            wm_sep = cs["watermark_separator"] or "\n\n"

    # الحاق استاندارد بدون فیلتر کردن کدهای HTML
    if wm_pos == "top":
        return f"{wm_text}{wm_sep}{text}"
    else:
        return f"{text}{wm_sep}{wm_text}"

async def check_channel_anti_spam(bot, author_id: int, channel_id: int) -> Tuple[bool, str]:
    """ارزیابی آستانه ارسال پست توسط ادمین/نویسنده و واکنش خودکار در صورت تشخیص اسپم"""
    if is_super_owner(author_id):
        return True, ""

    with db_session() as con:
        ch = con.execute("SELECT owner_id, title FROM channels WHERE id=?", (channel_id,)).fetchone()
        if ch and ch["owner_id"] == author_id:
            return True, ""

        cs = con.execute("""
            SELECT anti_spam_enabled, anti_spam_max_posts, anti_spam_window_minutes, anti_spam_action
            FROM channel_settings WHERE channel_id=?
        """, (channel_id,)).fetchone()

        if not cs or not cs["anti_spam_enabled"]:
            return True, ""

        max_posts = cs["anti_spam_max_posts"] or 5
        window_minutes = cs["anti_spam_window_minutes"] or 10
        action = cs["anti_spam_action"] or "restrict"

        cutoff = (now_utc() - datetime.timedelta(minutes=window_minutes)).strftime("%Y-%m-%d %H:%M:%S")
        count = con.execute("""
            SELECT COUNT(rm.id) FROM remote_message_map rm
            JOIN posts p ON rm.post_id = p.id
            WHERE rm.channel_chat_id = (SELECT chat_id FROM channels WHERE id=?)
            AND p.author_id = ?
            AND p.created_at >= ?
        """, (channel_id, author_id, cutoff)).fetchone()[0]

        if count >= max_posts:
            # تخلف رخ داده است
            con.execute("""
                INSERT INTO security_incidents(channel_id, admin_user_id, incident_type, details, action_taken, occurred_at)
                VALUES(?, ?, 'anti_spam_violation', ?, ?, ?)
            """, (channel_id, author_id, f"ارسال {count+1} پست در {window_minutes} دقیقه (سقف مجاز: {max_posts})", action, now_utc_str()))

            if action == "demote":
                con.execute("UPDATE channel_memberships SET role='writer', is_active=0 WHERE user_id=? AND channel_id=?", (author_id, channel_id))
            else:
                con.execute("UPDATE channel_memberships SET is_active=0 WHERE user_id=? AND channel_id=?", (author_id, channel_id))

            # ارسال هشدار فوری به مالک کانال
            owner_id = ch["owner_id"] if ch and ch["owner_id"] else OWNER_ID
            ch_title = ch["title"] if ch else str(channel_id)
            alert_msg = (
                f"🚨 <b>هشدار گارد امنیتی ضداسپم!</b>\n"
                f"کانال: <b>{html.escape(ch_title)}</b>\n"
                f"کاربر متخلف: <code>{author_id}</code>\n"
                f"تعداد ارسال در {to_persian_numbers(window_minutes)} دقیقه اخیر: <b>{to_persian_numbers(count+1)} پست</b>\n"
                f"اقدام خودکار سیستم: <b>{'عزل کامل و غیرفعال‌سازی' if action == 'demote' else 'تعلیق موقت دسترسی'}</b>\n\n"
                f"برای پاکسازی پیام‌های اسپم ارسال‌شده توسط این کاربر، می‌توانید از بخش گارد امنیتی در پنل کانال استفاده کنید."
            )
            try:
                await bot.send_message(chat_id=owner_id, text=alert_msg, parse_mode=ParseMode.HTML)
            except Exception:
                pass

            return False, f"⛔️ سقف مجاز ارسال پست ({max_posts} پست در {window_minutes} دقیقه) پر شده است. دسترسی شما تعلیق گردید."

    return True, ""

async def purge_admin_posts_from_channel(bot, channel_id: int, target_user_id: int) -> Tuple[int, int]:
    """حذف تمام پست‌های ارسال‌شده توسط یک ادمین در یک کانال مشخص با استفاده از remote_message_map"""
    with db_session() as con:
        ch = con.execute("SELECT chat_id FROM channels WHERE id=?", (channel_id,)).fetchone()
        if not ch:
            return 0, 0
        chat_id = ch["chat_id"]
        messages = con.execute("""
            SELECT rm.id, rm.message_id FROM remote_message_map rm
            JOIN posts p ON rm.post_id = p.id
            WHERE rm.channel_chat_id=? AND p.author_id=?
        """, (chat_id, target_user_id)).fetchall()

    deleted = 0
    failed = 0
    for row in messages:
        try:
            await bot.delete_message(chat_id=chat_id, message_id=row["message_id"])
            deleted += 1
            with db_session() as con:
                con.execute("DELETE FROM remote_message_map WHERE id=?", (row["id"],))
        except Exception:
            failed += 1
        await asyncio.sleep(0.04)

    log_audit(OWNER_ID, "admin_post_purge", f"حذف {deleted} پیام از کاربر {target_user_id} در کانال {channel_id}", str(channel_id))
    return deleted, failed

def render_post_inline_keyboard(post_id: int) -> Optional[InlineKeyboardMarkup]:
    """تولید کیبورد شیشه‌ای دینامیک زیر پست‌های منتشرشده تلگرام"""
    with db_session() as con:
        buttons = con.execute("""
            SELECT id, button_type, text, target_value, row_index, col_index, like_count
            FROM post_buttons
            WHERE post_id=?
            ORDER BY row_index ASC, col_index ASC
        """, (post_id,)).fetchall()

    if not buttons:
        return None

    rows: Dict[int, List[InlineKeyboardButton]] = {}
    for b in buttons:
        r_idx = b["row_index"]
        b_type = b["button_type"]
        b_id = b["id"]
        b_text = b["text"]
        target = b["target_value"]

        if b_type == "url":
            ikb = InlineKeyboardButton(text=b_text, url=target)
        elif b_type == "like":
            count_label = f" ({to_persian_numbers(b['like_count'])})" if b["like_count"] > 0 else ""
            ikb = InlineKeyboardButton(text=f"{b_text}{count_label}", callback_data=f"plk:{b_id}")
        elif b_type == "alert":
            ikb = InlineKeyboardButton(text=b_text, callback_data=f"pal:{b_id}")
        elif b_type == "copy":
            ikb = InlineKeyboardButton(text=b_text, callback_data=f"pcp:{b_id}")
        else:
            ikb = InlineKeyboardButton(text=b_text, callback_data=f"pbtn:{b_id}")

        if r_idx not in rows:
            rows[r_idx] = []
        if len(rows[r_idx]) < MAX_BUTTONS_PER_ROW:
            rows[r_idx].append(ikb)

    sorted_matrix = [rows[r] for r in sorted(rows.keys())]
    return InlineKeyboardMarkup(sorted_matrix)

# =========================================================
#            بخش دهم: موتور انتشار و ارسال به کانال‌ها
# =========================================================

async def publish_single_post_to_channel(
    bot,
    post_id: int,
    channel_id: int,
) -> Tuple[bool, Optional[int], str]:
    """
    انتشار اتمیک یک پست در یک کانال مشخص با عایق‌بندی خطا (Fault Isolation).
    اگر در این کانال با خطا مواجه شود، سایر کانال‌ها دستخوش توقف نمی‌شوند.
    """
    with db_session() as con:
        p = con.execute("SELECT * FROM posts WHERE id=?", (post_id,)).fetchone()
        ch = con.execute("SELECT * FROM channels WHERE id=?", (channel_id,)).fetchone()
        media_list = con.execute("SELECT * FROM post_media WHERE post_id=? ORDER BY sequence_order ASC", (post_id,)).fetchall()

    if not p or not ch:
        return False, None, "پست یا کانال در پایگاه داده یافت نشد."

    chat_id = ch["chat_id"]
    content_type = p["content_type"]
    raw_text = p["text_content"] or ""

    # اعمال واترمارک اختصاصی کانال با حفظ لینک‌های HTML
    final_text = apply_channel_watermark(raw_text, channel_id)

    # اسپویلر متن در صورت فعال بودن
    if p["spoiler_text"] and final_text:
        final_text = f"<tg-spoiler>{final_text}</tg-spoiler>"

    # ایجاد کیبورد شیشه‌ای دکمه‌های زیر پست
    markup = render_post_inline_keyboard(post_id)
    protect = bool(p["protect_content"])
    silent = bool(p["disable_notification"])
    show_above = (p["caption_position"] == "above")
    has_media_spoiler = bool(p["spoiler_media"] or p["has_spoiler"])

    try:
        sent_message_id: Optional[int] = None

        if content_type == "text":
            msg = await bot.send_message(
                chat_id=chat_id,
                text=final_text[:TELEGRAM_MSG_LIMIT] or "—",
                parse_mode=ParseMode.HTML,
                reply_markup=markup,
                protect_content=protect,
                disable_notification=silent,
                disable_web_page_preview=bool(p["disable_web_page_preview"]),
            )
            sent_message_id = msg.message_id

        elif content_type == "photo":
            file_id = media_list[0]["file_id"]
            kwargs = {}
            if show_above:
                kwargs["show_caption_above_media"] = True
            msg = await bot.send_photo(
                chat_id=chat_id,
                photo=file_id,
                caption=final_text[:TELEGRAM_CAPTION_LIMIT] if final_text else None,
                parse_mode=ParseMode.HTML,
                reply_markup=markup,
                protect_content=protect,
                disable_notification=silent,
                has_spoiler=has_media_spoiler,
                **kwargs,
            )
            sent_message_id = msg.message_id

        elif content_type == "video":
            file_id = media_list[0]["file_id"]
            kwargs = {}
            if show_above:
                kwargs["show_caption_above_media"] = True
            msg = await bot.send_video(
                chat_id=chat_id,
                video=file_id,
                caption=final_text[:TELEGRAM_CAPTION_LIMIT] if final_text else None,
                parse_mode=ParseMode.HTML,
                reply_markup=markup,
                protect_content=protect,
                disable_notification=silent,
                has_spoiler=has_media_spoiler,
                **kwargs,
            )
            sent_message_id = msg.message_id

        elif content_type == "document":
            file_id = media_list[0]["file_id"]
            msg = await bot.send_document(
                chat_id=chat_id,
                document=file_id,
                caption=final_text[:TELEGRAM_CAPTION_LIMIT] if final_text else None,
                parse_mode=ParseMode.HTML,
                reply_markup=markup,
                protect_content=protect,
                disable_notification=silent,
            )
            sent_message_id = msg.message_id

        elif content_type == "audio":
            file_id = media_list[0]["file_id"]
            msg = await bot.send_audio(
                chat_id=chat_id,
                audio=file_id,
                caption=final_text[:TELEGRAM_CAPTION_LIMIT] if final_text else None,
                parse_mode=ParseMode.HTML,
                reply_markup=markup,
                protect_content=protect,
                disable_notification=silent,
            )
            sent_message_id = msg.message_id

        elif content_type == "animation":
            file_id = media_list[0]["file_id"]
            msg = await bot.send_animation(
                chat_id=chat_id,
                animation=file_id,
                caption=final_text[:TELEGRAM_CAPTION_LIMIT] if final_text else None,
                parse_mode=ParseMode.HTML,
                reply_markup=markup,
                protect_content=protect,
                disable_notification=silent,
                has_spoiler=has_media_spoiler,
            )
            sent_message_id = msg.message_id

        elif content_type == "voice":
            file_id = media_list[0]["file_id"]
            msg = await bot.send_voice(
                chat_id=chat_id,
                voice=file_id,
                caption=final_text[:TELEGRAM_CAPTION_LIMIT] if final_text else None,
                parse_mode=ParseMode.HTML,
                reply_markup=markup,
                protect_content=protect,
                disable_notification=silent,
            )
            sent_message_id = msg.message_id

        elif content_type == "album":
            media_group = []
            for idx, m in enumerate(media_list[:MAX_MEDIA_GROUP_SIZE]):
                m_type = m["media_type"]
                fid = m["file_id"]
                cap = final_text[:TELEGRAM_CAPTION_LIMIT] if idx == 0 and final_text else None
                pm = ParseMode.HTML if cap else None
                if m_type == "photo":
                    media_group.append(InputMediaPhoto(media=fid, caption=cap, parse_mode=pm, has_spoiler=has_media_spoiler))
                elif m_type == "video":
                    media_group.append(InputMediaVideo(media=fid, caption=cap, parse_mode=pm, has_spoiler=has_media_spoiler))
                elif m_type == "audio":
                    media_group.append(InputMediaAudio(media=fid, caption=cap, parse_mode=pm))
                else:
                    media_group.append(InputMediaDocument(media=fid, caption=cap, parse_mode=pm))

            msgs = await bot.send_media_group(chat_id=chat_id, media=media_group, protect_content=protect, disable_notification=silent)
            sent_message_id = msgs[0].message_id if msgs else None

        # سنجاق خودکار پیام در کانال در صورت فعال بودن
        if sent_message_id and p["auto_pin"]:
            try:
                await bot.pin_chat_message(chat_id=chat_id, message_id=sent_message_id, disable_notification=silent)
            except Exception as exc:
                logger.warning("Auto-pin failed for post %s in %s: %s", post_id, chat_id, exc)

        # نگاشت شناسه پیام منتشرشده در جدول remote_message_map
        if sent_message_id:
            with db_session() as con:
                con.execute("""
                    INSERT INTO remote_message_map(post_id, channel_chat_id, message_id)
                    VALUES(?, ?, ?)
                """, (post_id, chat_id, sent_message_id))

        return True, sent_message_id, "ok"

    except RetryAfter as exc:
        err_msg = f"Flood control: {exc.retry_after}s"
        return False, None, err_msg
    except Forbidden as exc:
        err_msg = f"ربات دسترسی ارسال پیام در این کانال را ندارد: {str(exc)}"
        return False, None, err_msg
    except BadRequest as exc:
        err_msg = f"خطای درخواست تلگرام: {str(exc)}"
        return False, None, err_msg
    except Exception as exc:
        err_msg = f"خطای ناشناخته: {str(exc)}"
        return False, None, err_msg

async def execute_multi_channel_publish(bot, post_id: int, actor_id: Optional[int] = None) -> Dict[str, Any]:
    """Atomic multi-channel publishing; a stale callback cannot publish the same post twice."""
    with db_session() as con:
        p = con.execute("SELECT * FROM posts WHERE id=?", (post_id,)).fetchone()
        if not p:
            return {"ok": False, "status": "not_found", "total": 0, "successful": 0, "failed": 0, "results": []}
        if p["status"] == "published":
            return {"ok": True, "status": "already_published", "total": 0, "successful": 0, "failed": 0, "results": []}
        if p["status"] in ("publishing", "cancelled", "rejected"):
            return {"ok": False, "status": "busy" if p["status"] == "publishing" else "blocked", "total": 0, "successful": 0, "failed": 0, "results": []}
        all_targets = con.execute("SELECT * FROM post_targets WHERE post_id=? ORDER BY channel_id", (post_id,)).fetchall()
        if not all_targets:
            return {"ok": False, "status": "no_targets", "total": 0, "successful": 0, "failed": 0, "results": []}
        targets = [t for t in all_targets if t["status"] != "published"]
        already_published = len(all_targets) - len(targets)
        if not targets:
            con.execute("UPDATE posts SET status='published', updated_at=? WHERE id=?", (now_utc_str(), post_id))
            return {"ok": True, "status": "already_published", "total": len(all_targets), "successful": len(all_targets), "failed": 0, "results": []}
        claim = con.execute("UPDATE posts SET status='publishing', updated_at=? WHERE id=? AND status NOT IN ('published','publishing','cancelled','rejected')", (now_utc_str(), post_id))
        if claim.rowcount != 1:
            return {"ok": False, "status": "busy", "total": len(all_targets), "successful": already_published, "failed": len(targets), "results": []}

    author_id = int(p["author_id"])

    total = len(all_targets)
    successful = already_published
    failed = 0
    results: List[Dict[str, Any]] = [{"channel_id": int(t["channel_id"]), "ok": True, "already_published": True} for t in all_targets if t["status"] == "published"]

    for t in targets:
        cid = t["channel_id"]
        # بررسی گارد ضداسپم
        spam_ok, spam_msg = await check_channel_anti_spam(bot, author_id, cid)
        if not spam_ok:
            failed += 1
            with db_session() as con:
                con.execute("UPDATE post_targets SET status='failed', error_message=? WHERE post_id=? AND channel_id=?", (spam_msg, post_id, cid))
                con.execute("INSERT INTO publish_logs(post_id, channel_id, status, error_text, created_at) VALUES(?, ?, 'failed', ?, ?)", (post_id, cid, spam_msg, now_utc_str()))
            results.append({"channel_id": cid, "ok": False, "error": spam_msg})
            continue

        start_time = time.time()
        ok, msg_id, err = await publish_single_post_to_channel(bot, post_id, cid)
        elapsed_ms = int((time.time() - start_time) * 1000)

        with db_session() as con:
            if ok:
                successful += 1
                con.execute("""
                    UPDATE post_targets
                    SET status='published', message_id=?, published_at=?, error_message=''
                    WHERE post_id=? AND channel_id=?
                """, (msg_id, now_utc_str(), post_id, cid))
                con.execute("""
                    INSERT INTO publish_logs(post_id, channel_id, status, duration_ms, created_at)
                    VALUES(?, ?, 'published', ?, ?)
                """, (post_id, cid, elapsed_ms, now_utc_str()))
            else:
                failed += 1
                con.execute("""
                    UPDATE post_targets
                    SET status='failed', error_message=?
                    WHERE post_id=? AND channel_id=?
                """, (err, post_id, cid))
                con.execute("""
                    INSERT INTO publish_logs(post_id, channel_id, status, error_text, duration_ms, created_at)
                    VALUES(?, ?, 'failed', ?, ?, ?)
                """, (post_id, cid, err, elapsed_ms, now_utc_str()))

        results.append({"channel_id": cid, "ok": ok, "message_id": msg_id, "error": err})
        # تأخیر کوتاه جهت احترام به سقف Rate Limit تلگرام
        await asyncio.sleep(0.08)

    # به‌روزرسانی وضعیت نهایی پست
    now_ts = now_utc_str()
    final_status = "published" if successful == total else ("partial" if successful > 0 else "failed")
    with db_session() as con:
        con.execute("UPDATE posts SET status=?, published_at=?, updated_at=? WHERE id=?", (final_status, now_ts, now_ts, post_id))

    log_audit(int(actor_id or author_id), "post_publish", f"پست #{post_id} | نویسنده: {author_id} | موفق: {successful} | ناموفق: {failed}", str(post_id), result=final_status)
    return {
        "ok": final_status == "published",
        "status": final_status,
        "total": total,
        "successful": successful,
        "failed": failed,
        "results": results,
    }

# =========================================================
#            سیستم زمان‌بندی و ورکر پس‌زمینه (Scheduler)
# =========================================================

async def scheduler_worker_loop(app: Application) -> None:
    """
    ورکر پس‌زمینه مستقل و پایدار برای بررسی ثانیه‌ای صف پست‌های زمان‌بندی‌شده.
    مجهز به مکانیزم Lock در SQLite برای جلوگیری قطعی از انتشار دوباره یک پست (Race Condition).
    """
    logger.info("Scheduler worker loop started.")
    while True:
        try:
            now_iso = now_utc_str()
            with db_session() as con:
                con.execute("BEGIN IMMEDIATE")
                stale_before = (now_utc() - datetime.timedelta(minutes=15)).strftime("%Y-%m-%d %H:%M:%S")
                con.execute("UPDATE posts SET status=CASE WHEN id IN (SELECT post_id FROM scheduled_posts WHERE status='pending') THEN 'scheduled' ELSE 'failed' END, updated_at=? WHERE status='publishing' AND updated_at < ?", (now_utc_str(), stale_before))
                con.execute("UPDATE scheduled_posts SET is_locked=0, locked_at=NULL WHERE status='pending' AND is_locked=1 AND locked_at IS NOT NULL AND locked_at < ?", (stale_before,))
                # Claim due jobs under a write lock so two workers cannot publish the same post.
                due_jobs = con.execute("""
                    SELECT s.id as job_id, s.post_id, s.retry_count, s.max_retries
                    FROM scheduled_posts s
                    JOIN posts p ON p.id = s.post_id
                    WHERE s.status='pending' AND s.is_locked=0 AND s.scheduled_at <= ?
                    ORDER BY s.scheduled_at ASC
                    LIMIT 5
                """, (now_iso,)).fetchall()

                # بلافاصله قفل کردن رکوردها
                claimed_jobs = []
                for j in due_jobs:
                    cur = con.execute("UPDATE scheduled_posts SET is_locked=1, locked_at=? WHERE id=? AND is_locked=0 AND status='pending'", (now_iso, j["job_id"]))
                    if cur.rowcount == 1:
                        claimed_jobs.append(j)
                due_jobs = claimed_jobs

            for job in due_jobs:
                pid = job["post_id"]
                jid = job["job_id"]
                retries = job["retry_count"]
                max_r = job["max_retries"]

                logger.info("Scheduler executing job %s for post %s", jid, pid)
                try:
                    author, channel_ids = _post_author_and_channels(pid)
                    if not author or not channel_ids or not all(
                        is_channel_owner(author, cid) or has_channel_permission(author, cid, "can_schedule")
                        for cid in channel_ids
                    ):
                        with db_session() as con:
                            con.execute("UPDATE scheduled_posts SET status='cancelled', is_locked=0, locked_at=NULL WHERE id=?", (jid,))
                            con.execute("UPDATE posts SET status='cancelled', updated_at=? WHERE id=?", (now_utc_str(), pid))
                        await notify_channel_owners(app.bot, channel_ids, f"⚠️ زمان‌بندی پست <code>#{pid}</code> لغو شد؛ مجوز زمان‌بندی نویسنده در یکی از کانال‌ها دیگر فعال نیست.")
                        continue
                    res = await execute_multi_channel_publish(app.bot, pid, actor_id=author)
                    if res.get("status") == "busy":
                        with db_session() as con:
                            next_try = (now_utc() + datetime.timedelta(minutes=1)).strftime("%Y-%m-%d %H:%M:%S")
                            con.execute("UPDATE scheduled_posts SET scheduled_at=?, is_locked=0, locked_at=NULL WHERE id=?", (next_try, jid))
                        continue
                    if res.get("status") == "already_published":
                        with db_session() as con:
                            con.execute("UPDATE scheduled_posts SET status='completed', is_locked=0, locked_at=NULL WHERE id=?", (jid,))
                        continue
                    await notify_channel_owners(
                        app.bot, channel_ids,
                        f"⏰ گزارش انتشار زمان‌بندی‌شده پست <code>#{pid}</code>\nوضعیت: <b>{html.escape(str(res.get('status', 'unknown')))}</b>\nموفق: {res.get('successful', 0)} | ناموفق: {res.get('failed', 0)}",
                        exclude_user_id=author,
                    )
                    if author:
                        try:
                            await app.bot.send_message(chat_id=author, text=f"📬 نتیجه انتشار زمان‌بندی‌شده پست <code>#{pid}</code>: موفق {res.get('successful', 0)} کانال، ناموفق {res.get('failed', 0)} کانال.", parse_mode=ParseMode.HTML)
                        except Exception:
                            pass
                    with db_session() as con:
                        if res["ok"]:
                            con.execute("UPDATE scheduled_posts SET status='completed', is_locked=0 WHERE id=?", (jid,))
                        else:
                            if retries + 1 < max_r:
                                # تلاش مجدد ۲ دقیقه بعد
                                next_try = (now_utc() + datetime.timedelta(minutes=2)).strftime("%Y-%m-%d %H:%M:%S")
                                con.execute("""
                                    UPDATE scheduled_posts
                                    SET retry_count=retry_count+1, scheduled_at=?, is_locked=0, status='pending'
                                    WHERE id=?
                                """, (next_try, jid))
                            else:
                                con.execute("UPDATE scheduled_posts SET status='failed', is_locked=0 WHERE id=?", (jid,))
                except Exception as exc:
                    logger.exception("Job %s crashed: %s", jid, exc)
                    with db_session() as con:
                        if retries + 1 < max_r:
                            next_try = (now_utc() + datetime.timedelta(minutes=2)).strftime("%Y-%m-%d %H:%M:%S")
                            con.execute("UPDATE scheduled_posts SET retry_count=retry_count+1, scheduled_at=?, is_locked=0, locked_at=NULL, status='pending' WHERE id=?", (next_try, jid))
                            con.execute("UPDATE posts SET status='scheduled', updated_at=? WHERE id=?", (now_utc_str(), pid))
                        else:
                            con.execute("UPDATE scheduled_posts SET status='failed', is_locked=0, locked_at=NULL WHERE id=?", (jid,))
                            con.execute("UPDATE posts SET status='failed', updated_at=? WHERE id=?", (now_utc_str(), pid))

        except Exception as exc:
            logger.error("Scheduler worker loop encountered an error: %s", exc)

        await asyncio.sleep(4)

# =========================================================
#       سیستم گارد ضدسوءاستفاده ادمین‌ها (Anti-Treason Guard)
# =========================================================

async def handle_chat_member_guard(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Fast-Ban guard for real Telegram administrators; channel Creator is never a target."""
    # my_chat_member concerns the bot itself and must not be counted as an admin ban.
    cmu: Optional[ChatMemberUpdated] = update.chat_member
    if not cmu or not cmu.from_user or not cmu.new_chat_member:
        return

    chat = cmu.chat
    if chat.type != ChatType.CHANNEL:
        return

    old_status = cmu.old_chat_member.status if cmu.old_chat_member else None
    new_status = cmu.new_chat_member.status
    actor = cmu.from_user
    if new_status != ChatMemberStatus.BANNED or old_status == ChatMemberStatus.BANNED:
        return

    actor_id = int(actor.id)
    target_user = getattr(cmu.new_chat_member, "user", None)
    if not target_user or actor_id == int(getattr(target_user, "id", 0) or 0):
        return
    if OWNER_ID and actor_id == int(OWNER_ID):
        return
    bot_id = int(getattr(context.bot, "id", 0) or 0)
    if bot_id and actor_id == bot_id:
        return

    now_ts = now_utc_str()
    now_dt = now_utc()
    with db_session() as con:
        ch_row = con.execute("SELECT id, title, owner_id FROM channels WHERE chat_id=?", (chat.id,)).fetchone()
        if not ch_row:
            return
        cid = int(ch_row["id"])
        owner_id = int(ch_row["owner_id"] or OWNER_ID or 0)
        # Crucial: the verified Telegram Creator and the global system owner are exempt.
        if ch_row["owner_id"] is not None and actor_id == int(ch_row["owner_id"]):
            return
        rule = con.execute("SELECT * FROM admin_security_rules WHERE channel_id=?", (cid,)).fetchone()
        if not rule or not rule["is_guard_active"]:
            return

    # A status update can be spoofed/stale in local storage. Confirm the actor's
    # current Telegram role and fail closed if Telegram cannot verify it.
    try:
        actor_member = await context.bot.get_chat_member(chat.id, actor_id)
        actor_status = str(getattr(actor_member.status, "value", actor_member.status))
    except Exception as exc:
        logger.warning("Fast-Ban event ignored; could not verify actor %s in channel %s: %s", actor_id, chat.id, exc)
        return
    if actor_status == "creator":
        return
    if actor_status != "administrator":
        return

    with db_session() as con:
        # Re-check ownership and guard state inside the write transaction.
        current = con.execute("SELECT owner_id FROM channels WHERE id=?", (cid,)).fetchone()
        rule = con.execute("SELECT * FROM admin_security_rules WHERE channel_id=?", (cid,)).fetchone()
        if not current or (current["owner_id"] is not None and actor_id == int(current["owner_id"])):
            return
        if not rule or not rule["is_guard_active"]:
            return
        con.execute("""INSERT INTO admin_ban_events
            (channel_id, admin_user_id, target_user_id, action_type, created_at)
            VALUES(?, ?, ?, 'ban', ?)""", (cid, actor_id, int(target_user.id), now_ts))
        cutoff = (now_dt - datetime.timedelta(seconds=int(rule["window_seconds"]))).strftime("%Y-%m-%d %H:%M:%S")
        ban_count = int(con.execute("""SELECT COUNT(*) FROM admin_ban_events
            WHERE channel_id=? AND admin_user_id=? AND created_at>=?""",
            (cid, actor_id, cutoff)).fetchone()[0])
        limit = int(rule["max_bans_limit"])
        auto_demote = bool(rule["auto_demote_enabled"])
        if ban_count < limit:
            return
        con.execute("""INSERT INTO security_incidents
            (channel_id, admin_user_id, incident_type, details, action_taken, occurred_at)
            VALUES(?, ?, 'fast_ban_treason', ?, ?, ?)""",
            (cid, actor_id, f"تعداد {ban_count} بن در {rule['window_seconds']} ثانیه", "سلب دسترسی و عزل ادمین", now_ts))
        con.execute("UPDATE channel_memberships SET is_active=0, updated_at=? WHERE user_id=? AND channel_id=? AND role='admin'",
                    (now_ts, actor_id, cid))

    demoted_in_tg = False
    if auto_demote:
        # Last-moment owner check before touching Telegram permissions.
        with db_session() as con:
            current = con.execute("SELECT owner_id FROM channels WHERE id=?", (cid,)).fetchone()
        if current and current["owner_id"] is not None and actor_id == int(current["owner_id"]):
            logger.error("Fast-Ban demotion aborted: actor %s is the current channel owner %s", actor_id, chat.id)
            return
        try:
            await context.bot.promote_chat_member(
                chat_id=chat.id, user_id=actor_id,
                can_post_messages=False, can_edit_messages=False, can_delete_messages=False,
                can_invite_users=False, can_restrict_members=False, can_pin_messages=False,
                can_promote_members=False, can_manage_chat=False,
            )
            demoted_in_tg = True
        except Exception as exc:
            logger.error("Failed to auto-demote Fast-Ban admin %s: %s", actor_id, exc)

    alert_text = (
        "🚨 <b>هشدار بحران امنیتی: رفتار Fast-Ban شناسایی شد</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        f"📢 <b>کانال:</b> {html.escape(ch_row['title'])}\n"
        f"👤 <b>ادمین متخلف:</b> {html.escape(actor.first_name or str(actor_id))} (<code>{actor_id}</code>)\n"
        f"⚠️ <b>شرح:</b> {to_persian_numbers(ban_count)} عضو در {to_persian_numbers(rule['window_seconds'])} ثانیه مسدود شده‌اند.\n"
        f"🛡 <b>اقدام:</b> {'مجوز ادمینی تلگرام نیز لغو شد.' if demoted_in_tg else 'عضویت مدیریتی داخلی مسدود شد؛ عزل تلگرامی ناموفق بود یا غیرفعال است.'}"
    )
    if owner_id:
        try:
            await context.bot.send_message(chat_id=owner_id, text=alert_text, parse_mode=ParseMode.HTML)
        except Exception:
            if OWNER_ID and owner_id != int(OWNER_ID):
                try:
                    await context.bot.send_message(chat_id=OWNER_ID, text=alert_text, parse_mode=ParseMode.HTML)
                except Exception:
                    pass

# =========================================================
#            بخش بکاپ‌گیری آنلاین و بازیابی پایگاه داده
# =========================================================

def create_online_backup(admin_id: int) -> Dict[str, Any]:
    """تهیه نسخه پشتیبان زنده از پایگاه داده با استفاده از SQLite Online Backup API"""
    ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = f"ChannelManagerPro_Backup_{BOT_VERSION.replace('.', '_')}_{ts}.db"
    dest_path = os.path.join(BACKUP_DIR, filename)

    src_con = sqlite3.connect(DB_PATH, timeout=30.0)
    dest_con = sqlite3.connect(dest_path)
    try:
        src_con.backup(dest_con, pages=250)
    finally:
        dest_con.close()
        src_con.close()

    size_bytes = os.path.getsize(dest_path)
    with db_session() as con:
        con.execute("""
            INSERT INTO backups(filename, file_path, size_bytes, integrity_ok, created_by, created_at)
            VALUES(?, ?, ?, 1, ?, ?)
        """, (filename, dest_path, size_bytes, admin_id, now_utc_str()))

    log_audit(admin_id, "backup_create", f"فایل {filename} ({size_bytes} بایت)", filename)
    return {"filename": filename, "path": dest_path, "size_bytes": size_bytes}

def restore_database_from_file(backup_file_path: str, admin_id: int) -> None:
    """بازیابی ایمن پایگاه داده از فایل بکاپ با ایجاد نسخه اضطراری قبل از رونویسی"""
    if not os.path.exists(backup_file_path):
        raise FileNotFoundError("فایل پشتیبان در مسیر مشخص‌شده وجود ندارد.")

    # اعتبارسنجی یکپارچگی فایل ارائه‌شده
    chk_con = sqlite3.connect(backup_file_path)
    try:
        cur = chk_con.execute("PRAGMA integrity_check")
        res = cur.fetchone()[0]
        if res != "ok":
            raise ValueError(f"فایل پشتیبان مخدوش یا ناقص است (خطای یکپارچگی: {res})")
    finally:
        chk_con.close()

    # تهیه بکاپ اضطراری از دیتابیس فعلی قبل از هر تغییری
    emergency_ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    emergency_backup = os.path.join(BACKUP_DIR, f"EMERGENCY_BEFORE_RESTORE_{emergency_ts}.db")
    if os.path.exists(DB_PATH):
        src = sqlite3.connect(DB_PATH)
        dest = sqlite3.connect(emergency_backup)
        src.backup(dest)
        dest.close()
        src.close()

    # انتقال داده‌ها با Online Backup API
    target_con = sqlite3.connect(DB_PATH, timeout=60.0)
    restore_src = sqlite3.connect(backup_file_path)
    try:
        restore_src.backup(target_con, pages=250)
    finally:
        target_con.close()
        restore_src.close()

    log_audit(admin_id, "backup_restore", f"بازیابی پایگاه داده از {os.path.basename(backup_file_path)}", backup_file_path)

# =========================================================
#       بخش پیام‌رسانی سراسری و عضویت اجباری سراسری
# =========================================================

async def execute_global_broadcast(
    bot,
    campaign_id: int,
    super_owner_id: int,
) -> None:
    """ارسال همگانی پیام با فیلتر مخاطبان، مدیریت Rate Limit و ارسال گزارش نهایی"""
    with db_session() as con:
        camp = con.execute("SELECT * FROM broadcast_campaigns WHERE id=?", (campaign_id,)).fetchone()
    if not camp:
        return

    target_group = camp["target_group"]
    text_content = camp["content_text"] or ""
    media_type = camp["media_type"]
    file_id = camp["file_id"]
    is_pinned = bool(camp["is_pinned"])

    # واکشی مخاطبان هدف
    with db_session() as con:
        if target_group == "all":
            rows = con.execute("SELECT user_id FROM bot_users WHERE is_banned=0").fetchall()
        elif target_group == "guests":
            rows = con.execute("""
                SELECT user_id FROM bot_users WHERE is_banned=0
                AND user_id NOT IN (SELECT user_id FROM channel_memberships WHERE is_active=1)
                AND user_id != ?
            """, (OWNER_ID,)).fetchall()
        elif target_group == "writers":
            rows = con.execute("""
                SELECT DISTINCT user_id FROM channel_memberships WHERE role='writer' AND is_active=1
            """).fetchall()
        elif target_group == "admins":
            rows = con.execute("""
                SELECT DISTINCT user_id FROM channel_memberships WHERE role='admin' AND is_active=1
            """).fetchall()
        elif target_group == "owners":
            rows = con.execute("""
                SELECT DISTINCT user_id FROM channel_memberships WHERE role='owner' AND is_active=1
            """).fetchall()
        else:
            rows = con.execute("SELECT user_id FROM bot_users WHERE is_banned=0").fetchall()

    target_user_ids = [r["user_id"] for r in rows]
    total = len(target_user_ids)
    with db_session() as con:
        con.execute("UPDATE broadcast_campaigns SET total_targets=?, status='sending' WHERE id=?", (total, campaign_id))

    sent = 0
    failed = 0
    for uid in target_user_ids:
        try:
            sent_msg = None
            if media_type == "photo" and file_id:
                sent_msg = await bot.send_photo(chat_id=uid, photo=file_id, caption=text_content or None, parse_mode=ParseMode.HTML)
            elif media_type == "video" and file_id:
                sent_msg = await bot.send_video(chat_id=uid, video=file_id, caption=text_content or None, parse_mode=ParseMode.HTML)
            elif media_type == "document" and file_id:
                sent_msg = await bot.send_document(chat_id=uid, document=file_id, caption=text_content or None, parse_mode=ParseMode.HTML)
            else:
                sent_msg = await bot.send_message(chat_id=uid, text=text_content, parse_mode=ParseMode.HTML)

            if is_pinned and sent_msg:
                try:
                    await bot.pin_chat_message(chat_id=uid, message_id=sent_msg.message_id)
                except Exception:
                    pass
            sent += 1
        except Exception:
            failed += 1
        await asyncio.sleep(0.04)

    now_ts = now_utc_str()
    with db_session() as con:
        con.execute("""
            UPDATE broadcast_campaigns
            SET sent_count=?, failed_count=?, status='completed', completed_at=?
            WHERE id=?
        """, (sent, failed, now_ts, campaign_id))

    # گزارش اتمام کار به سوپر اونر
    report = (
        f"📢 <b>گزارش ارسال پیام سراسری #{campaign_id}</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        f"🎯 <b>گروه هدف:</b> {target_group}\n"
        f"👥 <b>کل مخاطبان هدف:</b> {to_persian_numbers(total)}\n"
        f"✅ <b>ارسال‌های موفق:</b> {to_persian_numbers(sent)}\n"
        f"❌ <b>ناموفق / بلاک:</b> {to_persian_numbers(failed)}\n"
        f"🕒 <b>زمان پایان:</b> {utc_to_local_str(now_ts)}"
    )
    try:
        await bot.send_message(chat_id=super_owner_id, text=report, parse_mode=ParseMode.HTML)
    except Exception:
        pass

async def check_user_global_forced_join(bot, user_id: int) -> Tuple[bool, List[Dict[str, Any]]]:
    """بررسی اینکه آیا کاربر در کانال‌های عضویت اجباری عضو است یا خیر"""
    if is_super_owner(user_id):
        return True, []

    with db_session() as con:
        channels = con.execute("SELECT id, chat_id, title, invite_link FROM global_forced_join WHERE is_active=1").fetchall()

    if not channels:
        return True, []

    not_joined = []
    for ch in channels:
        try:
            m = await bot.get_chat_member(chat_id=ch["chat_id"], user_id=user_id)
            if m.status in (ChatMemberStatus.LEFT, ChatMemberStatus.BANNED):
                not_joined.append(dict(ch))
        except Exception:
            not_joined.append(dict(ch))

    return len(not_joined) == 0, not_joined

# =========================================================
#            توابع کمکی نمایش ویزاردها و پنل‌ها
# =========================================================

async def show_dashboard_panel(query_or_message, user_id: int) -> None:
    """Dashboard totals are scoped to the channels the current user may inspect."""
    channel_ids = get_user_channel_ids(user_id, "can_view_stats") if not is_super_owner(user_id) else get_user_channel_ids(user_id)
    with db_session() as con:
        if is_super_owner(user_id):
            total_channels = con.execute("SELECT COUNT(*) FROM channels WHERE is_active=1").fetchone()[0]
            total_posts = con.execute("SELECT COUNT(*) FROM posts WHERE status='published'").fetchone()[0]
            total_scheduled = con.execute("SELECT COUNT(*) FROM posts WHERE status='scheduled'").fetchone()[0]
            total_drafts = con.execute("SELECT COUNT(*) FROM posts WHERE status='draft'").fetchone()[0]
            total_editors = con.execute("SELECT COUNT(DISTINCT user_id) FROM channel_memberships WHERE role='writer' AND is_active=1").fetchone()[0]
            total_likes = con.execute("SELECT COUNT(*) FROM post_likes").fetchone()[0]
            total_clicks = con.execute("SELECT COUNT(*) FROM button_clicks").fetchone()[0]
            total_users = con.execute("SELECT COUNT(*) FROM bot_users").fetchone()[0]
        elif channel_ids:
            marks = ",".join("?" for _ in channel_ids)
            args = tuple(channel_ids)
            total_channels = len(channel_ids)
            total_posts = con.execute(f"SELECT COUNT(DISTINCT post_id) FROM post_targets WHERE status='published' AND channel_id IN ({marks})", args).fetchone()[0]
            total_scheduled = con.execute(f"SELECT COUNT(DISTINCT pt.post_id) FROM post_targets pt JOIN posts p ON p.id=pt.post_id WHERE p.status='scheduled' AND pt.channel_id IN ({marks})", args).fetchone()[0]
            total_drafts = con.execute(f"SELECT COUNT(DISTINCT pt.post_id) FROM post_targets pt JOIN posts p ON p.id=pt.post_id WHERE p.status='draft' AND pt.channel_id IN ({marks})", args).fetchone()[0]
            total_editors = con.execute(f"SELECT COUNT(DISTINCT user_id) FROM channel_memberships WHERE role='writer' AND is_active=1 AND channel_id IN ({marks})", args).fetchone()[0]
            total_likes = con.execute(f"SELECT COUNT(DISTINCT pl.id) FROM post_likes pl JOIN post_buttons pb ON pb.id=pl.button_id JOIN post_targets pt ON pt.post_id=pb.post_id WHERE pt.channel_id IN ({marks})", args).fetchone()[0]
            total_clicks = con.execute(f"SELECT COUNT(DISTINCT bc.id) FROM button_clicks bc JOIN post_buttons pb ON pb.id=bc.button_id JOIN post_targets pt ON pt.post_id=pb.post_id WHERE pt.channel_id IN ({marks})", args).fetchone()[0]
            total_users = 0
        else:
            total_channels = total_posts = total_scheduled = total_drafts = total_editors = total_likes = total_clicks = total_users = 0

    uptime_delta = datetime.datetime.now(datetime.timezone.utc) - BOT_START_TIME
    days, rem = divmod(int(uptime_delta.total_seconds()), 86400)
    hours, rem = divmod(rem, 3600)
    minutes = rem // 60
    uptime_str = f"{days} روز و {hours} ساعت و {minutes} دقیقه"
    title = "داشبورد جامع سامانه" if is_super_owner(user_id) else "داشبورد کانال‌های تحت دسترسی شما"
    text = (
        f"📊 <b>{title}</b>\n━━━━━━━━━━━━━━━━━━━━\n"
        f"📢 <b>کانال‌های قابل مشاهده:</b> {to_persian_numbers(total_channels)}\n"
        f"✍️ <b>نویسندگان فعال:</b> {to_persian_numbers(total_editors)}\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        f"✅ <b>پست‌های منتشرشده:</b> {to_persian_numbers(total_posts)}\n"
        f"⏰ <b>پست‌های زمان‌بندی‌شده:</b> {to_persian_numbers(total_scheduled)}\n"
        f"📝 <b>پیش‌نویس‌ها:</b> {to_persian_numbers(total_drafts)}\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        f"❤️ <b>لایک‌ها:</b> {to_persian_numbers(total_likes)} | <b>کلیک‌ها:</b> {to_persian_numbers(total_clicks)}\n"
        f"⏱ <b>مدت فعالیت ربات:</b> {to_persian_numbers(uptime_str)}\n"
        f"🕒 <b>زمان گزارش:</b> {utc_to_local_str(now_utc_str())}"
    )
    kb = InlineKeyboardMarkup([
        [btn("🔄 به‌روزرسانی", "m:dash"), btn("📢 کانال‌های من", "ch:list")],
        [btn("🕒 صف زمان‌بندی", "sch:menu"), btn("📰 آرشیو پست‌های منتشرشده", "arc:list:0")],
        [btn("⬅️ بازگشت به منوی اصلی", "m:home")],
    ])
    if hasattr(query_or_message, "edit_message_text"):
        await query_or_message.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=kb)
    else:
        await query_or_message.reply_text(text, parse_mode=ParseMode.HTML, reply_markup=kb)

async def show_compose_hub(target, post_id: int, user_id: int) -> None:
    """نمایش هاب اصلی تنظیمات و ویژگی‌های پست در حال ساخت"""
    with db_session() as con:
        p = con.execute("SELECT * FROM posts WHERE id=?", (post_id,)).fetchone()
        targets = con.execute("""
            SELECT c.title FROM post_targets pt
            JOIN channels c ON c.id = pt.channel_id
            WHERE pt.post_id=?
        """, (post_id,)).fetchall()
        btn_count = con.execute("SELECT COUNT(*) FROM post_buttons WHERE post_id=?", (post_id,)).fetchone()[0]

    if not p:
        return

    ch_titles = "، ".join([c["title"] for c in targets]) if targets else "هیچ کانالی انتخاب نشده"
    content_txt = (p["text_content"] or "هنوز محتوایی ثبت نشده است")[:120].replace("\n", " ")
    sp_media_str = "🟢 روشن" if p["spoiler_media"] or p["has_spoiler"] else "🔴 خاموش"
    sp_text_str = "🟢 روشن" if p["spoiler_text"] else "🔴 خاموش"
    pin_str = "🟢 روشن" if p["auto_pin"] else "🔴 خاموش"
    pos_str = "بالای رسانه" if p["caption_position"] == "above" else "پایین رسانه"

    text = (
        f"✍️ <b>استودیوی ساخت و ویرایش پست #{post_id}</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        f"📢 <b>کانال‌های مقصد:</b> {html.escape(ch_titles)}\n"
        f"📂 <b>نوع محتوا:</b> {CONTENT_TYPE_LABELS.get(p['content_type'], p['content_type'])}\n"
        f"🔘 <b>دکمه‌های شیشه‌ای:</b> {to_persian_numbers(btn_count)} دکمه\n"
        f"👁 <b>اسپویلر رسانه:</b> {sp_media_str} | <b>اسپویلر متن:</b> {sp_text_str}\n"
        f"📌 <b>سنجاق خودکار:</b> {pin_str} | <b>جایگاه کپشن:</b> {pos_str}\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        f"📝 <b>بخشی از متن:</b>\n<i>{html.escape(content_txt)}</i>"
    )

    kb = [
        [btn("✏️ وارد کردن / ویرایش متن یا رسانه", f"cp:set_content:{post_id}")],
        [btn("📢 انتخاب کانال‌های مقصد", f"cp:targets:{post_id}"), btn("🔘 تنظیم دکمه‌های شیشه‌ای", f"bb:manage:{post_id}")],
        [
            btn(f"👁 اسپویلر رسانه: {sp_media_str}", f"cp:tog_spoiler_media:{post_id}"),
            btn(f"👁 اسپویلر متن: {sp_text_str}", f"cp:tog_spoiler_text:{post_id}"),
        ],
        [
            btn(f"📌 سنجاق: {pin_str}", f"cp:tog_pin:{post_id}"),
            btn(f"📐 کپشن: {pos_str}", f"cp:tog_caption_pos:{post_id}"),
        ],
        [btn("👁 مشاهده پیش‌نمایش دقیق در چت", f"cp:preview:{post_id}")],
        [
            btn("🚀 انتشار فوری در کانال‌ها", f"cp:publish_now:{post_id}"),
            btn("⏰ زمان‌بندی برای بعد", f"cp:schedule_ask:{post_id}"),
        ],
        [btn("⬅️ انصراف و منوی اصلی", "m:home")],
    ]

    if hasattr(target, "edit_message_text"):
        await target.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup(kb))
    else:
        await target.reply_text(text, parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup(kb))

async def show_button_builder_menu(target, post_id: int) -> None:
    """نمایش پنل مدیریت دکمه‌های شیشه‌ای زیر پست"""
    with db_session() as con:
        buttons = con.execute("""
            SELECT id, button_type, text, target_value, row_index, col_index, like_count
            FROM post_buttons
            WHERE post_id=?
            ORDER BY row_index ASC, col_index ASC
        """, (post_id,)).fetchall()

    lines = [
        f"🔘 <b>مدیریت دکمه‌های شیشه‌ای زیر پست #{post_id}</b>",
        "━━━━━━━━━━━━━━━━━━━━",
        "دکمه‌های تعریف‌شده در زیر پیام منتشرشده در کانال نمایش داده خواهند شد:",
        "",
    ]
    if buttons:
        for b in buttons:
            lines.append(f"• ردیف {b['row_index']} | نوع: <code>{b['button_type']}</code> | متن: <b>{html.escape(b['text'])}</b>")
    else:
        lines.append("<i>هنوز دکمه‌ای برای این پست تعریف نشده است.</i>")

    kb = [
        [btn("➕ دکمه لینک (URL)", f"bb:add_url:{post_id}"), btn("❤️ دکمه لایک زنده", f"bb:add_like:{post_id}")],
        [btn("💬 دکمه پاپ‌آپ (Alert)", f"bb:add_alert:{post_id}"), btn("📋 دکمه کپی متن", f"bb:add_copy:{post_id}")],
        [btn("💾 ذخیره به عنوان قالب", f"btnm:save_from:{post_id}"), btn("📂 بارگذاری از قالب‌ها", f"btnm:load_to:{post_id}")],
        [btn("🗑 حذف تمام دکمه‌ها", f"bb:clear_all:{post_id}")],
        [btn("⬅️ بازگشت به استودیوی پست", f"cp:hub:{post_id}")],
    ]

    if hasattr(target, "edit_message_text"):
        await target.edit_message_text("\n".join(lines), parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup(kb))
    else:
        await target.reply_text("\n".join(lines), parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup(kb))

async def send_post_preview_to_user(bot, user_id: int, post_id: int) -> None:
    """ارسال پیش‌نمایش دقیق پست در چت خصوصی کاربر بدون انتشار در کانال"""
    with db_session() as con:
        p = con.execute("SELECT * FROM posts WHERE id=?", (post_id,)).fetchone()
        media_list = con.execute("SELECT * FROM post_media WHERE post_id=? ORDER BY sequence_order ASC", (post_id,)).fetchall()

    if not p:
        return

    content_type = p["content_type"]
    final_text = p["text_content"] or ""
    if p["spoiler_text"] and final_text:
        final_text = f"<tg-spoiler>{final_text}</tg-spoiler>"

    markup = render_post_inline_keyboard(post_id)
    show_above = (p["caption_position"] == "above")
    has_media_spoiler = bool(p["spoiler_media"] or p["has_spoiler"])

    try:
        await bot.send_message(chat_id=user_id, text="👇 <b>پیش‌نمایش خروجی واقعی پست در تلگرام:</b>", parse_mode=ParseMode.HTML)
        if content_type == "text" or not media_list:
            await bot.send_message(
                chat_id=user_id,
                text=final_text[:TELEGRAM_MSG_LIMIT] or "—",
                parse_mode=ParseMode.HTML,
                reply_markup=markup,
            )
        elif content_type == "photo":
            kwargs = {"show_caption_above_media": True} if show_above else {}
            await bot.send_photo(
                chat_id=user_id,
                photo=media_list[0]["file_id"],
                caption=final_text[:TELEGRAM_CAPTION_LIMIT] if final_text else None,
                parse_mode=ParseMode.HTML,
                reply_markup=markup,
                has_spoiler=has_media_spoiler,
                **kwargs,
            )
        elif content_type == "video":
            kwargs = {"show_caption_above_media": True} if show_above else {}
            await bot.send_video(
                chat_id=user_id,
                video=media_list[0]["file_id"],
                caption=final_text[:TELEGRAM_CAPTION_LIMIT] if final_text else None,
                parse_mode=ParseMode.HTML,
                reply_markup=markup,
                has_spoiler=has_media_spoiler,
                **kwargs,
            )
        elif content_type == "document":
            await bot.send_document(
                chat_id=user_id,
                document=media_list[0]["file_id"],
                caption=final_text[:TELEGRAM_CAPTION_LIMIT] if final_text else None,
                parse_mode=ParseMode.HTML,
                reply_markup=markup,
            )
    except Exception as exc:
        await bot.send_message(chat_id=user_id, text=f"⚠️ خطا در تولید پیش‌نمایش: {str(exc)}")

async def submit_post_for_owner_approval(bot, post_id: int, author_id: int) -> None:
    """ارسال کارت درخواست بررسی و تأیید پست نویسنده برای مالک کانال"""
    with db_session() as con:
        con.execute("UPDATE posts SET status='pending_approval', updated_at=? WHERE id=?", (now_utc_str(), post_id))
        u = con.execute("SELECT * FROM bot_users WHERE user_id=?", (author_id,)).fetchone()
        p = con.execute("SELECT * FROM posts WHERE id=?", (post_id,)).fetchone()
        channels = con.execute("""
            SELECT c.id, c.title, c.owner_id FROM post_targets pt
            JOIN channels c ON c.id = pt.channel_id
            WHERE pt.post_id=?
        """, (post_id,)).fetchall()

    author_name = u["first_name"] if u else str(author_id)
    ch_names = "، ".join([c["title"] for c in channels]) if channels else "تعیین نشده"
    t_snippet = (p["text_content"] or "")[:200]

    card_text = (
        f"📬 <b>پست جدید در انتظار تأیید مالک!</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        f"🆔 <b>شناسه پست:</b> <code>#{post_id}</code>\n"
        f"👤 <b>نویسنده:</b> {html.escape(author_name)} (<code>{author_id}</code>)\n"
        f"📢 <b>کانال‌های مقصد:</b> {html.escape(ch_names)}\n"
        f"📂 <b>نوع محتوا:</b> {CONTENT_TYPE_LABELS.get(p['content_type'], p['content_type'])}\n"
        f"🕒 <b>زمان ارسال:</b> {utc_to_local_str(p['created_at'])}\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        f"📝 <b>بخشی از متن:</b>\n<i>{html.escape(t_snippet)}</i>"
    )
    kb = InlineKeyboardMarkup([
        [btn("👁 مشاهده پیش‌نمایش کامل", f"cp:preview:{post_id}")],
        [
            btn("✅ تأیید و انتشار فوری", f"appr:ok:{post_id}"),
            btn("🚫 رد پست", f"appr:rej_ask:{post_id}"),
        ],
    ])

    recipient_ids = set()
    for ch in channels:
        if ch["owner_id"]:
            recipient_ids.add(ch["owner_id"])
    if not recipient_ids:
        recipient_ids.add(OWNER_ID)

    for oid in recipient_ids:
        try:
            await bot.send_message(chat_id=oid, text=card_text, parse_mode=ParseMode.HTML, reply_markup=kb)
        except Exception as exc:
            logger.warning("Failed to deliver approval card to owner %s: %s", oid, exc)

def can_manage_channel_members(user_id: int, channel_id: int) -> bool:
    return is_channel_owner(user_id, channel_id) or has_channel_permission(user_id, channel_id, "can_manage_writers") or has_channel_permission(user_id, channel_id, "can_manage_admins")

def can_review_writer_request(user_id: int, channel_id: int) -> bool:
    if is_channel_owner(user_id, channel_id):
        return True
    with db_session() as con:
        row = con.execute("SELECT delegate_writer_approvals FROM channel_settings WHERE channel_id=?", (channel_id,)).fetchone()
    return bool(row and row["delegate_writer_approvals"] and has_channel_permission(user_id, channel_id, "can_manage_writers"))

def _post_author_and_channels(post_id: int):
    with db_session() as con:
        post = con.execute("SELECT author_id FROM posts WHERE id=?", (post_id,)).fetchone()
        targets = con.execute("SELECT channel_id FROM post_targets WHERE post_id=?", (post_id,)).fetchall()
    if not post:
        return None, []
    return int(post["author_id"]), [int(r["channel_id"]) for r in targets]

CALLBACK_ACTION_ALLOWLIST = {
    "m": {"home", "dash"},
    "gst": {"intro", "guide", "my_channels", "profile", "support"},
    "hlp": {"menu", "roles", "compose", "schedule", "security", "about"},
    "req": {"writer_start", "writer_select", "admin_start", "admin_select", "my_status", "owner_inbox", "delegate_toggle", "list"},
    "writer": {"leave_menu", "leave"},
    "ch": {"list", "add_wizard", "view", "toggle", "del_ask", "del_do", "check", "stats"},
    "adm": {"channels", "list", "add_ask", "edit_perms", "tog_perm", "remove"},
    "wm": {"ch", "request", "set_sep", "set_text", "tog_active", "tog_pos"},
    "wmreq": {"appr", "rej"},
    "sec": {"ch", "incidents", "purge_menu", "purge_do", "set_limit", "tog_spam"},
    "wreq": {"appr", "rej"},
    "areq": {"appr", "rej"},
    "appr": {"ok", "rej_ask"},
    "cp": {"start", "start_for", "hub", "set_content", "targets", "tog_caption_pos", "tog_spoiler_media", "tog_spoiler_text", "tog_pin", "preview", "publish_now", "schedule_ask", "tog_target"},
    "bb": {"manage", "add_alert", "add_copy", "add_like", "add_url", "clear_all"},
    "btnm": {"menu", "create", "view", "save_from", "load_to", "apply", "del"},
    "arc": {"list", "view", "rem_del", "duplicate"},
    "sch": {"menu", "filter", "view", "publish_now", "resched", "cancel"},
    "inb": {"list", "menu", "cat", "convert", "del", "view"},
    "bkp": {"menu", "create_now", "send", "upload_restore"},
    "diag": {"menu", "vacuum", "recent_audits"},
    "gfjoin": {"menu", "add", "del"},
    "bc": {"menu", "target", "cancel", "confirm"},
    "sowner": {"menu", "stats", "channels", "users"},
}

def can_use_button_templates(user_id: int) -> bool:
    """Only users with at least one active compose-capable channel may manage templates."""
    return is_super_owner(user_id) or bool(get_user_channel_ids(user_id, "can_compose"))

def authorize_callback_action(data: str, user_id: int) -> Tuple[bool, str]:
    """Default-deny callback authorization; every privileged route is checked server-side."""
    try:
        parts = (data or "").split(":")
        if not parts or not parts[0]:
            return False, "درخواست نامعتبر است."
        prefix = parts[0]
        action = parts[1] if len(parts) > 1 else ""

        if prefix in ("bkp", "diag", "gfjoin", "bc", "sowner"):
            return (is_super_owner(user_id), "این بخش فقط در اختیار مالک سراسری سامانه است.")

        if data == "m:dash":
            if is_super_owner(user_id) or is_owner(user_id):
                return True, ""
            with db_session() as con:
                rows = con.execute("SELECT channel_id FROM channel_memberships WHERE user_id=? AND is_active=1 AND role='admin'", (user_id,)).fetchall()
            if any(has_channel_permission(user_id, int(r["channel_id"]), "can_view_stats") for r in rows):
                return True, ""
            return False, "آمار رشد و داشبورد برای نقش نویسنده فعال نیست."

        if prefix == "ch" and len(parts) >= 3:
            cid = int(parts[2])
            if action == "view":
                return (has_channel_access(user_id, cid), "شما عضو مجاز این کانال نیستید.")
            if action in ("toggle", "del_ask", "del_do", "check"):
                return (is_channel_owner(user_id, cid), "این عملیات فقط در اختیار مالک اصلی کانال است.")
            if action == "stats":
                ok = is_channel_owner(user_id, cid) or has_channel_permission(user_id, cid, "can_view_stats")
                return (ok, "آمار کانال برای نقش شما مجاز نیست.")

        if prefix == "wm" and len(parts) >= 3:
            cid = int(parts[2])
            if action in ("ch", "request"):
                return (has_channel_access(user_id, cid), "شما به این کانال دسترسی ندارید.")
            return (is_channel_owner(user_id, cid), "تغییر مستقیم واترمارک فقط در اختیار مالک اصلی است؛ می‌توانید درخواست ثبت کنید.")

        if prefix == "wmreq" and len(parts) >= 3:
            req_id = int(parts[2])
            with db_session() as con:
                req = con.execute("SELECT channel_id FROM watermark_change_requests WHERE id=?", (req_id,)).fetchone()
            return (bool(req and is_channel_owner(user_id, int(req["channel_id"]))), "فقط مالک اصلی کانال می‌تواند درخواست واترمارک را بررسی کند.")

        if prefix == "sec" and len(parts) >= 3:
            cid = int(parts[2])
            if action in ("purge_menu", "purge_do"):
                ok = is_channel_owner(user_id, cid) or has_channel_permission(user_id, cid, "can_purge_posts")
                return (ok, "پاکسازی انبوه فقط در اختیار مالک یا ادمین دارای مجوز صریح پاکسازی است.")
            ok = is_channel_owner(user_id, cid) or has_channel_permission(user_id, cid, "can_manage_security")
            return (ok, "تنظیمات امنیتی برای نویسنده بسته است و فقط مالک یا ادمین دارای مجوز صریح می‌تواند آن را تغییر دهد.")

        if prefix == "adm" and len(parts) >= 3 and action != "channels":
            cid = int(parts[2])
            if action in ("edit_perms", "tog_perm", "remove"):
                return (is_channel_owner(user_id, cid), "تغییر یا حذف سطح دسترسی همکاران فقط در اختیار مالک کانال است.")
            return (can_manage_channel_members(user_id, cid), "شما مجوز مدیریت همکاران این کانال را ندارید.")

        if prefix == "req" and len(parts) >= 3 and action == "list":
            cid = int(parts[2])
            return (can_review_writer_request(user_id, cid), "شما مجوز مشاهده درخواست‌های این کانال را ندارید.")
        if prefix == "req" and len(parts) >= 3 and action == "delegate_toggle":
            cid = int(parts[2])
            return (is_channel_owner(user_id, cid), "فقط مالک اصلی می‌تواند واگذاری بررسی درخواست‌ها را تغییر دهد.")

        if prefix == "wreq" and len(parts) >= 3:
            req_id = int(parts[2])
            with db_session() as con:
                req = con.execute("SELECT channel_id FROM writer_requests WHERE id=?", (req_id,)).fetchone()
            if not req:
                return False, "درخواست موردنظر پیدا نشد."
            return (can_review_writer_request(user_id, int(req["channel_id"])), "فقط مالک یا ادمینِ مجازشده توسط مالک می‌تواند درخواست را بررسی کند.")

        if prefix == "areq" and len(parts) >= 3:
            req_id = int(parts[2])
            with db_session() as con:
                req = con.execute("SELECT channel_id FROM admin_requests WHERE id=?", (req_id,)).fetchone()
            return (bool(req and is_channel_owner(user_id, int(req["channel_id"]))), "بررسی درخواست ادمینی فقط در اختیار مالک کانال است.")

        if prefix == "appr" and len(parts) >= 3:
            pid = int(parts[2])
            author, cids = _post_author_and_channels(pid)
            if author is None or not cids:
                return False, "پست یا کانال مقصد آن پیدا نشد."
            ok = all(is_channel_owner(user_id, cid) or has_channel_permission(user_id, cid, "can_publish") for cid in cids)
            return (ok, "شما مجوز تأیید و انتشار این پست را ندارید.")

        if prefix == "cp":
            if len(parts) >= 3 and action == "start_for":
                cid = int(parts[2])
                return (has_channel_permission(user_id, cid, "can_compose"), "شما در این کانال مجوز ساخت محتوا ندارید.")
            if len(parts) >= 4 and action == "tog_target":
                pid, cid = int(parts[2]), int(parts[3])
                ok = (can_access_post(user_id, pid, "edit_own") or can_access_post(user_id, pid, "can_edit_posts")) and has_channel_permission(user_id, cid, "can_compose")
                return (ok, "دسترسی ویرایش پست یا افزودن این کانال به مقصد را ندارید.")
            if len(parts) >= 3 and action in ("hub", "set_content", "targets", "tog_caption_pos", "tog_spoiler_media", "tog_spoiler_text", "tog_pin", "preview", "publish_now", "schedule_ask"):
                pid = int(parts[2])
                if action == "publish_now":
                    author, cids = _post_author_and_channels(pid)
                    if author == user_id and cids and all(has_channel_permission(user_id, cid, "can_submit_for_approval") for cid in cids):
                        return True, ""
                    return (can_access_post(user_id, pid, "can_publish"), "شما مجوز انتشار مستقیم این پست را ندارید.")
                if action == "schedule_ask":
                    return (can_access_post(user_id, pid, "can_schedule"), "شما مجوز زمان‌بندی این پست را ندارید.")
                if action == "preview":
                    return (can_access_post(user_id, pid, "view"), "شما به این پست دسترسی ندارید.")
                return (can_access_post(user_id, pid, "edit_own") or can_access_post(user_id, pid, "can_edit_posts"), "شما به این پست دسترسی ندارید.")

        if prefix == "bb" and len(parts) >= 3:
            pid = int(parts[2])
            return (can_access_post(user_id, pid, "edit_own") or can_access_post(user_id, pid, "can_edit_posts"), "فقط نویسنده مجاز یا مدیر دارای مجوز می‌تواند دکمه‌های این پست را تغییر دهد.")

        if prefix == "btnm" and len(parts) >= 3 and action in ("save_from", "load_to"):
            pid = int(parts[2])
            return (can_access_post(user_id, pid, "edit_own") or can_access_post(user_id, pid, "can_edit_posts"), "به این پست دسترسی ویرایش ندارید.")
        if prefix == "btnm" and len(parts) >= 4 and action == "apply":
            tpl_id, pid = int(parts[2]), int(parts[3])
            with db_session() as con:
                tpl = con.execute("SELECT created_by FROM button_templates WHERE id=?", (tpl_id,)).fetchone()
            tpl_ok = bool(tpl and (is_super_owner(user_id) or int(tpl["created_by"]) == user_id))
            post_ok = can_access_post(user_id, pid, "edit_own") or can_access_post(user_id, pid, "can_edit_posts")
            return (tpl_ok and post_ok, "قالب یا پست متعلق به شما نیست یا مجوز ویرایش ندارید.")
        if prefix == "btnm" and action in ("menu", "create", "view", "del"):
            return (can_use_button_templates(user_id), "برای استفاده از قالب‌ها باید در دست‌کم یک کانال مجوز ساخت محتوا داشته باشید.")

        if prefix == "arc" and len(parts) >= 3 and action in ("view", "rem_del", "duplicate"):
            pid = int(parts[2])
            if action == "rem_del":
                return (can_access_post(user_id, pid, "can_delete_own") or can_access_post(user_id, pid, "can_delete_posts"), "مجوز حذف پیام‌های این پست را ندارید.")
            return (can_access_post(user_id, pid, "view"), "این پست متعلق به شما یا کانال‌های تحت مدیریت شما نیست.")

        if prefix == "sch":
            # Queue filters carry a category and page offset, not a post ID.
            # Only item-level actions are parsed as post IDs.
            if action in ("view", "publish_now", "resched", "cancel") and len(parts) >= 3:
                pid = int(parts[2])
                if action == "view":
                    return (can_view_scheduled_post(user_id, pid), "شما فقط می‌توانید صف کانال‌های مجاز یا پست‌های زمان‌بندی‌شده خودتان را مشاهده کنید.")
                if action == "publish_now":
                    ok = can_access_post(user_id, pid, "can_publish")
                else:
                    ok = can_access_post(user_id, pid, "can_schedule")
                return (ok, "شما مجوز مدیریت این پست زمان‌بندی‌شده را ندارید.")

        # Explicit allowlist for non-sensitive navigation and handlers that apply
        # their own row-level checks. Anything not listed above is denied.
        allowed_actions = CALLBACK_ACTION_ALLOWLIST.get(prefix)
        if not allowed_actions or action not in allowed_actions:
            return False, "این عملیات ناشناخته یا غیرفعال است؛ برای جلوگیری از دورزدن مجوزها رد شد."
        return True, ""
    except (ValueError, IndexError, TypeError):
        return False, "درخواست نامعتبر است."

# =========================================================
#            مسیریاب مرکزی کلیک‌ها و دکمه‌ها (Callback Router)
# =========================================================

async def _handle_callback_section_2(update, context, query, uid: int, data: str, role: str, user) -> bool:
    """Isolated callback section: ۲. ناوبری و منوی اصلی."""
    # -------------------------------------------------------------
    # ۲. ناوبری و منوی اصلی
    # -------------------------------------------------------------
    if data == "m:home":
        clear_user_state(uid)
        role = get_user_primary_role(uid)
        role_fa = ROLE_LABELS.get(role, role)
        await query.edit_message_text(
            f"🏠 <b>منوی اصلی سامانه مدیریت کانال</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            f"👤 <b>کاربر:</b> {html.escape(user.first_name)} (<code>{uid}</code>)\n"
            f"🎖 <b>سطح دسترسی شما:</b> <b>{role_fa}</b>\n\n"
            "برای ادامه، لطفاً یکی از گزینه‌های زیر را انتخاب کنید:",
            parse_mode=ParseMode.HTML,
            reply_markup=main_menu_keyboard(role),
        )
        return True
    if data == "m:dash":
        await show_dashboard_panel(query, uid)
        return True
    if data == "writer:leave_menu":
        with db_session() as con:
            rows = con.execute("""
                SELECT cm.channel_id, c.title FROM channel_memberships cm
                JOIN channels c ON c.id=cm.channel_id
                WHERE cm.user_id=? AND cm.role='writer' AND cm.is_active=1
                ORDER BY c.title COLLATE NOCASE
            """, (uid,)).fetchall()
        if not rows:
            await query.edit_message_text("شما در حال حاضر نقش نویسندگی فعالی ندارید.", reply_markup=InlineKeyboardMarkup([[btn("⬅️ بازگشت", "m:home")]]))
            return True
        kb = [[btn(f"🚪 خروج از نویسندگی «{r['title']}»", f"writer:leave:{r['channel_id']}")] for r in rows]
        kb.append([btn("⬅️ بازگشت", "m:home")])
        await query.edit_message_text("برای لغو نقش نویسندگی، کانال موردنظر را انتخاب کنید. سایر نقش‌ها و حساب شما در ربات حفظ می‌شوند:", reply_markup=InlineKeyboardMarkup(kb))
        return True
    if data.startswith("writer:leave:"):
        cid = int(data.split(":")[2])
        with db_session() as con:
            row = con.execute("SELECT role FROM channel_memberships WHERE user_id=? AND channel_id=? AND is_active=1", (uid, cid)).fetchone()
            if not row or row["role"] != "writer":
                await query.answer("نقش نویسندگی فعالی برای این کانال ندارید.", show_alert=True)
                return True
            con.execute("UPDATE channel_memberships SET is_active=0, updated_at=? WHERE user_id=? AND channel_id=? AND role='writer'", (now_utc_str(), uid, cid))
            owner = con.execute("SELECT owner_id, title FROM channels WHERE id=?", (cid,)).fetchone()
        if owner and owner["owner_id"]:
            try:
                await context.bot.send_message(chat_id=owner["owner_id"], text=f"ℹ️ کاربر <code>{uid}</code> نقش نویسندگی خود را در کانال «{html.escape(owner['title'])}» لغو کرد.", parse_mode=ParseMode.HTML)
            except Exception:
                pass
        clear_user_state(uid)
        await query.edit_message_text("✅ نقش نویسندگی شما برای این کانال لغو شد. حساب شما در ربات فعال است و می‌توانید سایر قابلیت‌های مجاز را استفاده کنید.", reply_markup=main_menu_keyboard(get_user_primary_role(uid)))
        return True
    return False


async def _handle_callback_section_3(update, context, query, uid: int, data: str, role: str, user) -> bool:
    """Isolated callback section: ۳. بخش مهمان (Guest Hub)."""
    # -------------------------------------------------------------
    # ۳. بخش مهمان (Guest Hub)
    # -------------------------------------------------------------
    if data == "gst:intro":
        text = (
            "📖 <b>معرفی سامانه جامع Telegram Channel Manager Pro</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "این سامانه یک دستیار قدرتمند، امن و Enterprise برای مدیریت کانال‌های تلگرام است:\n\n"
            "• مدیریت یکپارچه چندین کانال از یک نقطه مرکزی\n"
            "• استودیوی ساخت محتوا بدون درج پیش‌نویس‌های بیهوده\n"
            "• دکمه‌ساز شیشه‌ای با لایک زنده و قابلیت کپی\n"
            "• صف انتشار و زمان‌بندی دقیق در منطقه زمانی تهران\n"
            "• سیستم چندنقشی (مالک سراسری، مالک کانال، ادمین و نویسنده)\n"
            "• گارد امنیتی ضداسپم و ضدتخلف ادمین‌ها\n"
            "• پاکسازی فوری پیام‌های ادمین متخلف (Rogue Admin Purge)\n\n"
            "برای شروع، از دکمه‌های زیر جهت درخواست دسترسی یا اتصال کانال خود اقدام فرمایید."
        )
        await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup([[btn("⬅️ بازگشت", "m:home")]]))
        return True
    if data == "gst:guide":
        text = (
            "📚 <b>راهنمای گام‌به‌گام شروع به کار در سامانه</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "<b>۱. اگر مالک کانال هستید:</b>\n"
            "ابتدا ربات را با تمام دسترسی‌های لازم در کانال خود ادمین کنید، سپس از دکمه «اتصال کانال جدید» آیدی کانال را ارسال نمایید.\n\n"
            "<b>۲. اگر قصد نویسندگی دارید:</b>\n"
            "از دکمه «درخواست نویسندگی» استفاده کرده و آیدی کانال موردنظر را وارد نمایید تا درخواست شما برای مالک ارسال شود.\n\n"
            "<b>۳. اگر درخواست ادمینی دارید:</b>\n"
            "از دکمه «درخواست ادمینی» استفاده نموده و انگیزه و سوابق خود را قید فرمایید."
        )
        await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup([[btn("⬅️ بازگشت", "m:home")]]))
        return True
    if data == "gst:my_channels":
        with db_session() as con:
            if is_super_owner(uid):
                chans = con.execute("SELECT id, title, username, 'مالک سراسری' as role_title FROM channels WHERE is_active=1").fetchall()
            else:
                chans = con.execute("""
                    SELECT c.id, c.title, c.username,
                           CASE WHEN c.owner_id=? THEN '👑 مالک کانال'
                                WHEN cm.role='admin' THEN '🛡 ادمین'
                                WHEN cm.role='writer' THEN '✍️ نویسنده'
                                ELSE 'عضو' END as role_title
                    FROM channels c
                    LEFT JOIN channel_memberships cm ON cm.channel_id = c.id AND cm.user_id = ? AND cm.is_active=1 AND cm.role IN ('admin','writer')
                    WHERE c.owner_id=? OR cm.user_id=?
                """, (uid, uid, uid, uid)).fetchall()

        if not chans:
            text = "📡 <b>شما هنوز به هیچ کانالی متصل نیستید.</b>\n\nبرای اتصال می‌توانید کانال خود را اضافه کنید یا برای نویسندگی در یک کانال درخواست دهید."
            kb = InlineKeyboardMarkup([
                [btn("👑 اتصال کانال جدید", "ch:add_wizard"), btn("✍️ درخواست نویسندگی", "req:writer_start")],
                [btn("⬅️ بازگشت", "m:home")],
            ])
        else:
            lines = ["📡 <b>کانال‌های متصل به حساب شما:</b>", "━━━━━━━━━━━━━━━━━━━━"]
            kb_btns = []
            for c in chans:
                lines.append(f"• <b>{html.escape(c['title'])}</b> ({c['role_title']})")
                kb_btns.append([btn(f"مدیریت {c['title']}", f"ch:view:{c['id']}")])
            kb_btns.append([btn("⬅️ بازگشت به منوی اصلی", "m:home")])
            text = "\n".join(lines)
            kb = InlineKeyboardMarkup(kb_btns)

        await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=kb)
        return True
    if data == "gst:profile":
        with db_session() as con:
            u = con.execute("SELECT * FROM bot_users WHERE user_id=?", (uid,)).fetchone()
            memberships = con.execute("""
                SELECT c.title, cm.role FROM channel_memberships cm
                JOIN channels c ON c.id = cm.channel_id
                WHERE cm.user_id=? AND cm.is_active=1
            """, (uid,)).fetchall()

        role_fa = ROLE_LABELS.get(role, role)
        mem_lines = [f"• {html.escape(m['title'])}: <code>{m['role']}</code>" for m in memberships] if memberships else ["<i>هیچ عضویتی ثبت نشده است.</i>"]

        text = (
            "👤 <b>اطلاعات حساب کاربری شما</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            f"🆔 <b>شناسه عددی (Telegram ID):</b> <code>{uid}</code>\n"
            f"🏷 <b>نام کاربری:</b> @{user.username or 'تعیین نشده'}\n"
            f"👤 <b>نام:</b> {html.escape(user.first_name or '')}\n"
            f"🎖 <b>نقش کلی در سامانه:</b> <b>{role_fa}</b>\n"
            f"🕒 <b>تاریخ اولین ورود:</b> {utc_to_local_str(u['first_seen'] if u else '')}\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "<b>نقش‌های شما در کانال‌ها:</b>\n" + "\n".join(mem_lines)
        )
        await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup([[btn("⬅️ بازگشت", "m:home")]]))
        return True
    if data == "gst:support":
        text = (
            "💬 <b>پشتیبانی و ارتباط با توسعه‌دهنده سامانه</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "برای گزارش مشکلات فنی، پیشنهاد امکانات جدید، یا مشاوره راه‌اندازی ربات روی سرورهای اختصاصی می‌توانید مستقیماً ارتباط برقرار فرمایید.\n\n"
            "👨‍💻 <b>توسعه‌دهنده و سازنده سامانه:</b> @OUNEN\n"
            f"📦 <b>نسخه نرم‌افزار:</b> {BOT_VERSION}\n"
            "🛡 <b>سطح امنیت:</b> Enterprise Zero-Trust"
        )
        await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup([[btn("⬅️ بازگشت", "m:home")]]))
        return True
    return False


async def _handle_callback_section_4(update, context, query, uid: int, data: str, role: str, user) -> bool:
    """Isolated callback section: ۴. گردش کار درخواست نقش‌ها (Writer & Admin Requests)."""
    # -------------------------------------------------------------
    # ۴. گردش کار درخواست نقش‌ها (Writer & Admin Requests)
    # -------------------------------------------------------------
    if data == "req:writer_start":
        set_user_state(uid, "req_wait_writer_manual", {}, query.message.message_id)
        await query.edit_message_text(
            "✍️ <b>درخواست خصوصی نویسندگی</b>\n\nشناسه عددی کانال، @username یا owner:شناسه مالک / admin:شناسه ادمین را ارسال کنید.\n\nفهرست کانال‌های متصل به هیچ‌کس نمایش داده نمی‌شود و فقط همان کانالی بررسی می‌شود که خودتان معرفی می‌کنید.",
            parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup([[btn("⬅️ انصراف", "m:home")]]),
        )
        return True
    if data.startswith("req:writer_select:"):
        set_user_state(uid, "req_wait_writer_manual", {}, query.message.message_id)
        await query.edit_message_text(
            "🔒 فهرست عمومی کانال‌ها حذف شده است. برای ثبت درخواست، شناسه کانال، @username یا owner:شناسه مالک / admin:شناسه ادمین را به‌صورت خصوصی ارسال کنید.",
            reply_markup=InlineKeyboardMarkup([[btn("⬅️ انصراف", "m:home")]])
        )
        return True
    if data == "req:admin_start":
        set_user_state(uid, "req_wait_admin_manual", {}, query.message.message_id)
        await query.edit_message_text(
            "🛡 <b>درخواست خصوصی مدیریت کانال</b>\n\nشناسه عددی کانال، @username یا owner:شناسه مالک / admin:شناسه ادمین را ارسال کنید.\nفهرست کانال‌های متصل نمایش داده نمی‌شود.",
            parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup([[btn("⬅️ انصراف", "m:home")]]),
        )
        return True
    if data.startswith("req:admin_select:"):
        set_user_state(uid, "req_wait_admin_manual", {}, query.message.message_id)
        await query.edit_message_text(
            "🔒 فهرست عمومی کانال‌ها حذف شده است. برای ثبت درخواست، شناسه کانال، @username یا owner:شناسه مالک / admin:شناسه ادمین را به‌صورت خصوصی ارسال کنید.",
            reply_markup=InlineKeyboardMarkup([[btn("⬅️ انصراف", "m:home")]])
        )
        return True
    if data == "req:my_status":
        with db_session() as con:
            w_reqs = con.execute("""
                SELECT wr.id, wr.status, wr.created_at, c.title, 'نویسندگی' as type_label
                FROM writer_requests wr
                JOIN channels c ON c.id = wr.channel_id
                WHERE wr.user_id=?
                ORDER BY wr.id DESC LIMIT 5
            """, (uid,)).fetchall()
            a_reqs = con.execute("""
                SELECT ar.id, ar.status, ar.created_at, c.title, 'مدیریت (ادمین)' as type_label
                FROM admin_requests ar
                JOIN channels c ON c.id = ar.channel_id
                WHERE ar.user_id=?
                ORDER BY ar.id DESC LIMIT 5
            """, (uid,)).fetchall()

        all_reqs = list(w_reqs) + list(a_reqs)
        if not all_reqs:
            text = "📋 <b>شما تاکنون هیچ درخواستی ثبت نکرده‌اید.</b>"
        else:
            status_fa = {"pending": "⏳ در انتظار بررسی", "approved": "✅ تأیید شده", "rejected": "❌ رد شده"}
            lines = ["📋 <b>وضعیت آخرین درخواست‌های شما:</b>", "━━━━━━━━━━━━━━━━━━━━"]
            for r in all_reqs:
                st = status_fa.get(r["status"], r["status"])
                lines.append(f"• <b>{r['type_label']}</b> در کانال <b>{html.escape(r['title'])}</b>\n  وضعیت: <b>{st}</b> | زمان: {utc_to_local_str(r['created_at'])}")
            text = "\n".join(lines)

        await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup([[btn("⬅️ بازگشت", "m:home")]]))
        return True
    if data == "req:owner_inbox":
        with db_session() as con:
            all_writer = con.execute("""
                SELECT wr.id, wr.user_id, wr.channel_id, wr.note, c.title, c.owner_id, u.first_name, u.username
                FROM writer_requests wr JOIN channels c ON c.id=wr.channel_id
                LEFT JOIN bot_users u ON u.user_id=wr.user_id
                WHERE wr.status='pending' ORDER BY wr.id DESC LIMIT 100
            """).fetchall()
            all_admin = con.execute("""
                SELECT ar.id, ar.user_id, ar.channel_id, ar.note, c.title, c.owner_id, u.first_name, u.username
                FROM admin_requests ar JOIN channels c ON c.id=ar.channel_id
                LEFT JOIN bot_users u ON u.user_id=ar.user_id
                WHERE ar.status='pending' ORDER BY ar.id DESC LIMIT 100
            """).fetchall()
        pending_w = [r for r in all_writer if can_review_writer_request(uid, int(r["channel_id"]))]
        pending_a = [r for r in all_admin if is_channel_owner(uid, int(r["channel_id"]))]
        if not pending_w and not pending_a:
            await query.edit_message_text("📩 <b>هیچ درخواست بررسی‌نشده‌ای برای کانال‌های تحت اختیار شما وجود ندارد.</b>", parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup([[btn("⬅️ بازگشت", "m:home")]]))
            return True
        lines = ["📩 <b>صندوق درخواست‌های دسترسی</b>", "━━━━━━━━━━━━━━━━━━━━"]
        kb = []
        for r in pending_w[:8]:
            name = r["first_name"] or str(r["user_id"])
            lines.append(f"✍️ <b>نویسندگی</b> | {html.escape(r['title'])} | {html.escape(name)} (<code>{r['user_id']}</code>)\n{html.escape((r['note'] or '')[:100])}")
            kb.append([btn(f"✅ تأیید نویسندگی {name}", f"wreq:appr:{r['id']}"), btn("❌ رد", f"wreq:rej:{r['id']}")])
        for r in pending_a[:8]:
            name = r["first_name"] or str(r["user_id"])
            lines.append(f"🛡 <b>ادمینی</b> | {html.escape(r['title'])} | {html.escape(name)} (<code>{r['user_id']}</code>)\n{html.escape((r['note'] or '')[:100])}")
            kb.append([btn(f"✅ تأیید ادمینی {name}", f"areq:appr:{r['id']}"), btn("❌ رد", f"areq:rej:{r['id']}")])
        kb.append([btn("⬅️ بازگشت", "m:home")])
        await query.edit_message_text("\n".join(lines), parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup(kb))
        return True
    if data.startswith("wreq:appr:"):
        req_id = int(data.split(":")[2])
        with db_session() as con:
            req = con.execute("SELECT * FROM writer_requests WHERE id=?", (req_id,)).fetchone()
            if not req or req["status"] != "pending":
                await query.answer("این درخواست قبلاً بررسی شده یا وجود ندارد.", show_alert=True)
                return True
            chid = int(req["channel_id"])
            target_uid = int(req["user_id"])
            ch = con.execute("SELECT title, owner_id FROM channels WHERE id=?", (chid,)).fetchone()
            existing = con.execute("SELECT role, is_active FROM channel_memberships WHERE user_id=? AND channel_id=?", (target_uid, chid)).fetchone()
            if is_channel_owner(target_uid, chid) or (existing and existing["is_active"] and existing["role"] == "admin"):
                con.execute("UPDATE writer_requests SET status='rejected', reviewed_by=?, reviewed_at=? WHERE id=?", (uid, now_utc_str(), req_id))
                await query.answer("کاربر از قبل نقش بالاتری دارد؛ نقش او تغییر نکرد.", show_alert=True)
                return True
            con.execute("UPDATE writer_requests SET status='approved', reviewed_by=?, reviewed_at=? WHERE id=? AND status='pending'", (uid, now_utc_str(), req_id))
            con.execute("""INSERT INTO channel_memberships(user_id, channel_id, role, permissions_json, is_active, added_by, created_at, updated_at)
                VALUES(?, ?, 'writer', ?, 1, ?, ?, ?)
                ON CONFLICT(user_id, channel_id) DO UPDATE SET role='writer', permissions_json=excluded.permissions_json, is_active=1, updated_at=excluded.updated_at""",
                (target_uid, chid, json.dumps(DEFAULT_WRITER_PERMISSIONS), uid, now_utc_str(), now_utc_str()))
        try:
            await context.bot.send_message(chat_id=target_uid, text=f"🎉 درخواست نویسندگی شما برای کانال «{html.escape(ch['title'] if ch else '')}» تأیید شد. اکنون می‌توانید از امکانات مجاز نویسنده استفاده کنید.", parse_mode=ParseMode.HTML)
        except Exception:
            pass
        if ch and not is_channel_owner(uid, chid):
            await notify_channel_owners(
                context.bot, [chid],
                f"🔔 درخواست نویسندگی کاربر <code>{target_uid}</code> در کانال «{html.escape(ch['title'])}» توسط ادمین مجاز <code>{uid}</code> تأیید شد. مالک اصلی از این تصمیم مطلع شد.",
                exclude_user_id=uid,
            )
        log_audit(uid, "editor_add", f"تأیید درخواست نویسندگی #{req_id} برای کاربر {target_uid}", str(chid))
        await query.answer("✅ درخواست نویسندگی تأیید شد.", show_alert=True)
        await query.edit_message_text("✅ درخواست نویسندگی تأیید شد.", reply_markup=InlineKeyboardMarkup([[btn("⬅️ صندوق درخواست‌ها", "req:owner_inbox")], [btn("⬅️ منوی اصلی", "m:home")]]))
        return True
    if data.startswith("wreq:rej:"):
        req_id = int(data.split(":")[2])
        with db_session() as con:
            req = con.execute("SELECT * FROM writer_requests WHERE id=?", (req_id,)).fetchone()
            if not req or req["status"] != "pending":
                await query.answer("این درخواست قبلاً بررسی شده یا وجود ندارد.", show_alert=True)
                return True
            ch = con.execute("SELECT title, owner_id FROM channels WHERE id=?", (req["channel_id"],)).fetchone()
            con.execute("UPDATE writer_requests SET status='rejected', reviewed_by=?, reviewed_at=? WHERE id=? AND status='pending'", (uid, now_utc_str(), req_id))
        try:
            await context.bot.send_message(chat_id=req["user_id"], text=f"🚫 درخواست نویسندگی شما برای کانال «{html.escape(ch['title'] if ch else '')}» رد شد.", parse_mode=ParseMode.HTML)
        except Exception:
            pass
        if ch and not is_channel_owner(uid, int(req["channel_id"])):
            await notify_channel_owners(
                context.bot, [int(req["channel_id"])],
                f"🔔 درخواست نویسندگی کاربر <code>{req['user_id']}</code> در کانال «{html.escape(ch['title'])}» توسط ادمین مجاز <code>{uid}</code> رد شد. مالک اصلی از این تصمیم مطلع شد.",
                exclude_user_id=uid,
            )
        log_audit(uid, "editor_remove", f"رد درخواست نویسندگی #{req_id}", str(req["channel_id"]))
        await query.answer("❌ درخواست رد شد.", show_alert=True)
        await query.edit_message_text("❌ درخواست رد شد.", reply_markup=InlineKeyboardMarkup([[btn("⬅️ صندوق درخواست‌ها", "req:owner_inbox")], [btn("⬅️ منوی اصلی", "m:home")]]))
        return True
    if data.startswith("areq:appr:"):
        req_id = int(data.split(":")[2])
        with db_session() as con:
            req = con.execute("SELECT * FROM admin_requests WHERE id=?", (req_id,)).fetchone()
            if not req or req["status"] != "pending":
                await query.answer("این درخواست قبلاً بررسی شده یا وجود ندارد.", show_alert=True)
                return True
            chid, target_uid = int(req["channel_id"]), int(req["user_id"])
            ch = con.execute("SELECT title FROM channels WHERE id=?", (chid,)).fetchone()
            existing = con.execute("SELECT role, is_active FROM channel_memberships WHERE user_id=? AND channel_id=?", (target_uid, chid)).fetchone()
            if is_channel_owner(target_uid, chid) or (existing and existing["is_active"] and existing["role"] == "admin"):
                await query.answer("کاربر مالک اصلی کانال است؛ نقش او تغییر نمی‌کند.", show_alert=True)
                return True
            con.execute("UPDATE admin_requests SET status='approved', reviewed_by=?, reviewed_at=? WHERE id=? AND status='pending'", (uid, now_utc_str(), req_id))
            con.execute("""INSERT INTO channel_memberships(user_id, channel_id, role, permissions_json, is_active, added_by, created_at, updated_at)
                VALUES(?, ?, 'admin', ?, 1, ?, ?, ?)
                ON CONFLICT(user_id, channel_id) DO UPDATE SET role='admin', permissions_json=excluded.permissions_json, is_active=1, updated_at=excluded.updated_at""",
                (target_uid, chid, json.dumps(DEFAULT_ADMIN_PERMISSIONS), uid, now_utc_str(), now_utc_str()))
        try:
            await context.bot.send_message(chat_id=target_uid, text=f"🎉 درخواست ادمینی شما برای کانال «{html.escape(ch['title'] if ch else '')}» تأیید شد. سطح دسترسی شما طبق ماتریس مالک کانال تنظیم شده است.", parse_mode=ParseMode.HTML)
        except Exception:
            pass
        log_audit(uid, "admin_promote", f"تأیید درخواست ادمینی #{req_id} برای {target_uid}", str(chid))
        await query.answer("✅ درخواست ادمینی تأیید شد.", show_alert=True)
        await query.edit_message_text("✅ درخواست ادمینی تأیید شد.", reply_markup=InlineKeyboardMarkup([[btn("⬅️ صندوق درخواست‌ها", "req:owner_inbox")], [btn("⬅️ منوی اصلی", "m:home")]]))
        return True
    if data.startswith("areq:rej:"):
        req_id = int(data.split(":")[2])
        with db_session() as con:
            req = con.execute("SELECT * FROM admin_requests WHERE id=?", (req_id,)).fetchone()
            if not req or req["status"] != "pending":
                await query.answer("این درخواست قبلاً بررسی شده یا وجود ندارد.", show_alert=True)
                return True
            ch = con.execute("SELECT title FROM channels WHERE id=?", (req["channel_id"],)).fetchone()
            con.execute("UPDATE admin_requests SET status='rejected', reviewed_by=?, reviewed_at=? WHERE id=? AND status='pending'", (uid, now_utc_str(), req_id))
        try:
            await context.bot.send_message(chat_id=req["user_id"], text=f"🚫 درخواست ادمینی شما برای کانال «{html.escape(ch['title'] if ch else '')}» رد شد.", parse_mode=ParseMode.HTML)
        except Exception:
            pass
        log_audit(uid, "admin_demote", f"رد درخواست ادمینی #{req_id}", str(req["channel_id"]))
        await query.answer("❌ درخواست ادمینی رد شد.", show_alert=True)
        await query.edit_message_text("❌ درخواست ادمینی رد شد.", reply_markup=InlineKeyboardMarkup([[btn("⬅️ صندوق درخواست‌ها", "req:owner_inbox")], [btn("⬅️ منوی اصلی", "m:home")]]))
        return True
    return False


async def _handle_callback_section_5(update, context, query, uid: int, data: str, role: str, user) -> bool:
    """Isolated callback section: ۵. بخش مدیریت کانال‌ها (Channels Hub)."""
    # -------------------------------------------------------------
    # ۵. بخش مدیریت کانال‌ها (Channels Hub)
    # -------------------------------------------------------------
    if data == "ch:list":
        with db_session() as con:
            if is_super_owner(uid):
                channels = con.execute("SELECT * FROM channels ORDER BY id DESC").fetchall()
            else:
                channels = con.execute("""
                    SELECT c.* FROM channels c
                    LEFT JOIN channel_memberships cm ON cm.channel_id = c.id AND cm.user_id=? AND cm.is_active=1 AND cm.role IN ('admin','writer')
                    WHERE c.owner_id=? OR (cm.user_id=? AND c.is_active=1)
                    GROUP BY c.id ORDER BY c.id DESC
                """, (uid, uid, uid)).fetchall()

        if not channels:
            text = (
                "📢 <b>لیست کانال‌های متصل به سامانه</b>\n"
                "━━━━━━━━━━━━━━━━━━━━\n"
                "<i>در حال حاضر هیچ کانالی متصل نشده است.</i>\n\n"
                "💡 برای اتصال اولین کانال خود، دکمه «افزودن کانال جدید» را لمس کنید."
            )
            kb = InlineKeyboardMarkup([
                [btn("➕ افزودن کانال جدید", "ch:add_wizard")],
                [btn("⬅️ بازگشت به منوی اصلی", "m:home")],
            ])
            await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=kb)
            return True
        kb_rows = []
        for ch in channels:
            st = "🟢" if ch["is_active"] else "🔴"
            kb_rows.append([btn(f"{st} {ch['title']} ({to_persian_numbers(ch['member_count'])} عضو)", f"ch:view:{ch['id']}")])

        kb_rows.append([btn("➕ افزودن کانال جدید", "ch:add_wizard")])
        kb_rows.append([btn("⬅️ بازگشت به منوی اصلی", "m:home")])

        text = (
            f"📢 <b>مدیریت کانال‌های تلگرام ({to_persian_numbers(len(channels))} کانال)</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "کانال مورد نظر خود را برای مشاهده وضعیت، تغییر تنظیمات یا ارسال پست انتخاب کنید:"
        )
        await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup(kb_rows))
        return True
    if data == "ch:add_wizard":
        set_user_state(uid, "ch_wait_input", {}, query.message.message_id)
        text = (
            "➕ <b>راهنمای اتصال کانال جدید به سامانه</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "۱. ابتدا ربات را با تمام دسترسی‌های مدیریتی (ارسال، ویرایش، حذف و سنجاق پیام) در کانال خود <b>ادمین</b> کنید.\n\n"
            "۲. سپس یکی از موارد زیر را به این چت ارسال نمایید:\n"
            "   • <b>فوروارد یک پیام</b> از کانال به ربات\n"
            "   • <b>یوزرنیم عمومی کانال</b> (مثال: <code>@mychannel</code>)\n"
            "   • <b>شناسه عددی کانال</b> (مثال: <code>-1001234567890</code>)\n\n"
            "💡 <i>ربات به صورت خودکار دسترسی‌ها و مجوزها را ارزیابی و کانال را متصل خواهد کرد.</i>"
        )
        await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup([[btn("⬅️ انصراف و بازگشت", "ch:list")]]))
        return True
    if data.startswith("ch:view:"):
        cid = int(data.split(":")[2])
        with db_session() as con:
            ch = con.execute("SELECT * FROM channels WHERE id=?", (cid,)).fetchone()
            cs = con.execute("SELECT * FROM channel_settings WHERE channel_id=?", (cid,)).fetchone()
            post_count = con.execute("SELECT COUNT(*) FROM post_targets WHERE channel_id=? AND status='published'", (cid,)).fetchone()[0]
            member_count = con.execute("SELECT COUNT(*) FROM channel_memberships WHERE channel_id=? AND is_active=1", (cid,)).fetchone()[0]

        if not ch:
            await query.answer("کانال مورد نظر یافت نشد.", show_alert=True)
            return True
        if not has_channel_access(uid, cid):
            await query.answer("⛔️ شما به این کانال دسترسی ندارید.", show_alert=True)
            return True
        is_ch_owner = is_channel_owner(uid, cid)
        user_role = get_user_channel_role(uid, cid)
        can_manage_members = can_manage_channel_members(uid, cid)
        can_manage_security = is_ch_owner or has_channel_permission(uid, cid, "can_manage_security")
        can_view_stats = is_ch_owner or has_channel_permission(uid, cid, "can_view_stats")

        active_str = "🟢 فعال" if ch["is_active"] else "🔴 غیرفعال"
        wm_active = cs["watermark_active"] if cs else ch["watermark_enabled"]
        wm_str = "🟢 روشن" if wm_active else "🔴 خاموش"
        anti_spam_str = "🟢 فعال" if cs and cs["anti_spam_enabled"] else "🔴 غیرفعال"

        text = (
            f"📢 <b>کارت مشخصات و مدیریت کانال</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            f"🏷 <b>نام کانال:</b> <b>{html.escape(ch['title'])}</b>\n"
            f"🔗 <b>یوزرنیم:</b> @{ch['username'] or 'خصوصی'}\n"
            f"🆔 <b>شناسه تلگرام:</b> <code>{ch['chat_id']}</code>\n"
            + (f"👑 <b>شناسه مالک:</b> <code>{ch['owner_id'] or OWNER_ID}</code>\n" if is_ch_owner else "")
            + f"🎖 <b>نقش شما در این کانال:</b> <b>{ROLE_LABELS.get(user_role, user_role)}</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            + (f"👥 <b>تعداد اعضای کانال:</b> {to_persian_numbers(ch['member_count'])}\n📝 <b>پست‌های منتشرشده:</b> {to_persian_numbers(post_count)}\n🛡 <b>ادمین‌ها و نویسندگان فعال:</b> {to_persian_numbers(member_count)} نفر\n" if can_view_stats else "")
            + (f"🎨 <b>وضعیت واترمارک:</b> {wm_str}\n" if is_ch_owner else "")
            + (f"🚨 <b>گارد امنیتی ضداسپم:</b> {anti_spam_str}\n" if can_manage_security else "")
            + f"🔘 <b>وضعیت اتصال:</b> {active_str}\n"
            f"🕒 <b>آخرین بررسی سلامت:</b> {utc_to_local_str(ch['last_health_check'])}"
        )

        kb = [[btn("✍️ ارسال پست در این کانال", f"cp:start_for:{cid}")]]
        if can_manage_members:
            kb.append([btn("👥 مدیران و نویسندگان", f"adm:list:{cid}"), btn("📥 درخواست‌های نویسندگی", f"req:list:{cid}")])
        if is_ch_owner:
            kb.append([btn("🎨 واترمارک اختصاصی", f"wm:ch:{cid}")])
            kb.append([btn("🔄 بررسی سلامت دسترسی‌ها", f"ch:check:{cid}")])
        else:
            kb.append([btn("📝 درخواست تغییر واترمارک با تأیید مالک", f"wm:ch:{cid}")])
        if can_manage_security:
            kb.append([btn("🛡 گارد امنیتی و ضداسپم", f"sec:ch:{cid}")])
        if can_view_stats:
            kb.append([btn("📊 آمار کانال", f"ch:stats:{cid}")])
        if is_ch_owner:
            kb.append([
                btn("🔘 فعال/غیرفعال‌سازی کانال", f"ch:toggle:{cid}"),
                btn("🗑 حذف اتصال کانال", f"ch:del_ask:{cid}"),
            ])
        kb.append([btn("⬅️ بازگشت به لیست کانال‌ها", "ch:list")])

        await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup(kb))
        return True
    if data.startswith("ch:toggle:"):
        cid = int(data.split(":")[2])
        with db_session() as con:
            ch = con.execute("SELECT is_active, title, owner_id FROM channels WHERE id=?", (cid,)).fetchone()
            if not ch:
                return True
            if not is_super_owner(uid) and ch["owner_id"] != uid:
                await query.answer("⛔️ تنها مالک کانال می‌تواند وضعیت را تغییر دهد.", show_alert=True)
                return True
            new_st = 0 if ch["is_active"] else 1
            con.execute("UPDATE channels SET is_active=? WHERE id=?", (new_st, cid))

        log_audit(uid, "channel_update", f"تغییر وضعیت کانال #{cid} به {new_st}", str(cid))
        await query.answer("وضعیت کانال تغییر کرد.")
        # بازخوانی کارت کانال
        query.data = f"ch:view:{cid}"
        await callback_router(update, context)
        return True
    if data.startswith("ch:check:"):
        cid = int(data.split(":")[2])
        with db_session() as con:
            ch = con.execute("SELECT chat_id FROM channels WHERE id=?", (cid,)).fetchone()
        if not ch:
            return True
        info = await verify_channel_and_get_info(context.bot, ch["chat_id"])
        if info["ok"]:
            update_channel_health(info)
            await query.answer("✅ وضعیت فنی کانال به‌روزرسانی شد؛ مالکیت و نقش‌ها بدون تغییر ماندند.", show_alert=True)
        else:
            await query.answer(f"⚠️ نقص در دسترسی:\n{info['error']}", show_alert=True)
        query.data = f"ch:view:{cid}"
        await callback_router(update, context)
        return True
    if data.startswith("ch:del_ask:"):
        cid = int(data.split(":")[2])
        with db_session() as con:
            ch = con.execute("SELECT title, owner_id FROM channels WHERE id=?", (cid,)).fetchone()
        if not ch:
            return True
        if not is_super_owner(uid) and ch["owner_id"] != uid:
            await query.answer("⛔️ تنها مالک کانال اجازه حذف دارد.", show_alert=True)
            return True
        text = (
            f"⚠️ <b>هشدار حذف اتصال کانال «{html.escape(ch['title'])}»</b>\n\n"
            "آیا مطمئن هستید که می‌خواهید اتصال این کانال به ربات را لغو فرمایید؟\n"
            "<i>پست‌های قبلی منتشرشده در کانال تلگرام حذف نخواهند شد.</i>"
        )
        kb = InlineKeyboardMarkup([
            [btn("🔴 بله، قطع اتصال کانال", f"ch:del_do:{cid}")],
            [btn("⬅️ انصراف", f"ch:view:{cid}")],
        ])
        await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=kb)
        return True
    if data.startswith("ch:del_do:"):
        cid = int(data.split(":")[2])
        with db_session() as con:
            ch = con.execute("SELECT title, owner_id FROM channels WHERE id=?", (cid,)).fetchone()
            if ch and (is_super_owner(uid) or ch["owner_id"] == uid):
                con.execute("DELETE FROM channels WHERE id=?", (cid,))
                con.execute("DELETE FROM channel_memberships WHERE channel_id=?", (cid,))
                con.execute("DELETE FROM channel_settings WHERE channel_id=?", (cid,))

        log_audit(uid, "channel_remove", f"حذف کانال #{cid}", str(cid))
        await query.answer("کانال با موفقیت حذف شد.", show_alert=True)
        # بازگشت به لیست
        query.data = "ch:list"
        await callback_router(update, context)
        return True
    return False


async def _handle_callback_section_6(update, context, query, uid: int, data: str, role: str, user) -> bool:
    """Isolated callback section: ۶. بخش مدیریت واترمارک اختصاصی کانال (Watermark Hub)."""
    # -------------------------------------------------------------
    # ۶. بخش مدیریت واترمارک اختصاصی کانال (Watermark Hub)
    # -------------------------------------------------------------
    if data.startswith("wm:ch:"):
        cid = int(data.split(":")[2])
        if not is_channel_owner(uid, cid):
            await query.edit_message_text(
                "🎨 <b>درخواست تغییر واترمارک</b>\n\nبرای جلوگیری از درج شناسه یا لینک ناخواسته در واترمارک کانال، تغییر مستقیم فقط با تأیید مالک اصلی انجام می‌شود. می‌توانید متن پیشنهادی خود را برای بررسی مالک ارسال کنید.",
                parse_mode=ParseMode.HTML,
                reply_markup=InlineKeyboardMarkup([[btn("📝 درخواست تغییر واترمارک", f"wm:request:{cid}")], [btn("⬅️ بازگشت", f"ch:view:{cid}")]])
            )
            return True
        with db_session() as con:
            ch = con.execute("SELECT title, owner_id FROM channels WHERE id=?", (cid,)).fetchone()
            cs = con.execute("SELECT * FROM channel_settings WHERE channel_id=?", (cid,)).fetchone()

        if not ch:
            return True
        wm_text = (cs["watermark_text"] if cs else "") or "<i>(متنی ثبت نشده)</i>"
        wm_active = cs["watermark_active"] if cs else 0
        wm_pos = cs["watermark_pos"] if cs else "bottom"
        wm_sep = cs["watermark_separator"] if cs else "\n\n"

        pos_fa = "بالای متن" if wm_pos == "top" else "پایین متن"
        st_fa = "🟢 فعال" if wm_active else "🔴 غیرفعال"

        text = (
            f"🎨 <b>تنظیمات واترمارک اختصاصی کانال «{html.escape(ch['title'])}»</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "واترمارک به انتهای یا ابتدای تمام پست‌های ارسالی به این کانال پیوست می‌شود.\n"
            "💡 <i>لینک‌های داخل متن و کدهای HTML به هیچ عنوان دستخوش تغییر یا حذف نخواهند شد.</i>\n\n"
            f"🔘 <b>وضعیت واترمارک:</b> <b>{st_fa}</b>\n"
            f"📐 <b>موقعیت قرارگیری:</b> <b>{pos_fa}</b>\n"
            f"➖ <b>جداکننده:</b> <code>{repr(wm_sep)}</code>\n"
            f"📝 <b>متن یا امضای فعلی:</b>\n{wm_text}"
        )

        kb = InlineKeyboardMarkup([
            [btn("✏️ تنظیم / ویرایش متن واترمارک", f"wm:set_text:{cid}")],
            [btn(f"🔄 جابجایی موقعیت ({pos_fa})", f"wm:tog_pos:{cid}")],
            [btn(f"🔘 وضعیت: {st_fa}", f"wm:tog_active:{cid}")],
            [btn("➖ تغییر خط جداکننده", f"wm:set_sep:{cid}")],
            [btn("⬅️ بازگشت به پنل کانال", f"ch:view:{cid}")],
        ])
        await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=kb)
        return True
    if data.startswith("wm:set_text:"):
        cid = int(data.split(":")[2])
        set_user_state(uid, "wm_wait_text", {"channel_id": cid}, query.message.message_id)
        await query.edit_message_text(
            "✏️ لطفاً متن یا امضای واترمارک مورد نظر را ارسال فرمایید (می‌توانید از لینک‌های HTML یا متنی استفاده کنید):",
            parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup([[btn("⬅️ انصراف", f"wm:ch:{cid}")]])
        )
        return True
    if data.startswith("wm:tog_pos:"):
        cid = int(data.split(":")[2])
        with db_session() as con:
            cs = con.execute("SELECT watermark_pos FROM channel_settings WHERE channel_id=?", (cid,)).fetchone()
            cur_pos = cs["watermark_pos"] if cs else "bottom"
            new_pos = "top" if cur_pos == "bottom" else "bottom"
            con.execute("UPDATE channel_settings SET watermark_pos=?, updated_at=? WHERE channel_id=?", (new_pos, now_utc_str(), cid))
            con.execute("UPDATE channels SET watermark_position=? WHERE id=?", (new_pos, cid))
        await query.answer("موقعیت واترمارک تغییر یافت.")
        query.data = f"wm:ch:{cid}"
        await callback_router(update, context)
        return True
    if data.startswith("wm:request:"):
        cid = int(data.split(":")[2])
        set_user_state(uid, "wm_wait_request_text", {"channel_id": cid}, query.message.message_id)
        await query.edit_message_text(
            "📝 متن دقیق واترمارک پیشنهادی را ارسال کنید. این متن تا زمان تأیید مالک روی کانال اعمال نخواهد شد.",
            reply_markup=InlineKeyboardMarkup([[btn("⬅️ انصراف", f"wm:ch:{cid}")]])
        )
        return True
    if data.startswith("wmreq:appr:"):
        req_id = int(data.split(":")[2])
        with db_session() as con:
            req = con.execute("SELECT * FROM watermark_change_requests WHERE id=?", (req_id,)).fetchone()
            if not req or req["status"] != "pending":
                await query.answer("این درخواست قبلاً بررسی شده است.", show_alert=True)
                return True
            cid = int(req["channel_id"])
            con.execute("UPDATE channel_settings SET watermark_text=?, watermark_active=1, updated_at=? WHERE channel_id=?", (req["watermark_text"], now_utc_str(), cid))
            con.execute("UPDATE channels SET watermark_text=?, watermark_enabled=1 WHERE id=?", (req["watermark_text"], cid))
            con.execute("UPDATE watermark_change_requests SET status='approved', reviewed_by=?, reviewed_at=? WHERE id=? AND status='pending'", (uid, now_utc_str(), req_id))
            ch = con.execute("SELECT title FROM channels WHERE id=?", (cid,)).fetchone()
        try:
            await context.bot.send_message(chat_id=req["user_id"], text=f"✅ مالک کانال درخواست واترمارک شما را برای «{html.escape(ch['title'] if ch else '')}» تأیید کرد.", parse_mode=ParseMode.HTML)
        except Exception:
            pass
        await query.answer("واترمارک با تأیید مالک اعمال شد.", show_alert=True)
        await query.edit_message_text("✅ درخواست واترمارک تأیید و اعمال شد.", reply_markup=InlineKeyboardMarkup([[btn("⬅️ پنل واترمارک", f"wm:ch:{cid}")]]))
        return True
    if data.startswith("wmreq:rej:"):
        req_id = int(data.split(":")[2])
        with db_session() as con:
            req = con.execute("SELECT * FROM watermark_change_requests WHERE id=?", (req_id,)).fetchone()
            if not req or req["status"] != "pending":
                await query.answer("این درخواست قبلاً بررسی شده است.", show_alert=True)
                return True
            con.execute("UPDATE watermark_change_requests SET status='rejected', reviewed_by=?, reviewed_at=? WHERE id=? AND status='pending'", (uid, now_utc_str(), req_id))
            ch = con.execute("SELECT title FROM channels WHERE id=?", (req["channel_id"],)).fetchone()
        try:
            await context.bot.send_message(chat_id=req["user_id"], text=f"❌ درخواست واترمارک شما برای «{html.escape(ch['title'] if ch else '')}» توسط مالک رد شد.", parse_mode=ParseMode.HTML)
        except Exception:
            pass
        await query.answer("درخواست رد شد.", show_alert=True)
        await query.edit_message_text("❌ درخواست واترمارک رد شد.", reply_markup=InlineKeyboardMarkup([[btn("⬅️ منوی اصلی", "m:home")]]))
        return True
    if data.startswith("wm:tog_active:"):
        cid = int(data.split(":")[2])
        with db_session() as con:
            cs = con.execute("SELECT watermark_active FROM channel_settings WHERE channel_id=?", (cid,)).fetchone()
            cur_act = cs["watermark_active"] if cs else 0
            new_act = 0 if cur_act else 1
            con.execute("UPDATE channel_settings SET watermark_active=?, updated_at=? WHERE channel_id=?", (new_act, now_utc_str(), cid))
            con.execute("UPDATE channels SET watermark_enabled=? WHERE id=?", (new_act, cid))
        await query.answer("وضعیت واترمارک تغییر کرد.")
        query.data = f"wm:ch:{cid}"
        await callback_router(update, context)
        return True
    if data.startswith("wm:set_sep:"):
        cid = int(data.split(":")[2])
        set_user_state(uid, "wm_wait_sep", {"channel_id": cid}, query.message.message_id)
        await query.edit_message_text(
            "➖ لطفاً جداکننده دلخواه خود را ارسال کنید (مثال: <code>\n──────────\n</code> یا دو خط فاصله):",
            parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup([[btn("⬅️ انصراف", f"wm:ch:{cid}")]])
        )
        return True
    return False


async def _handle_callback_section_7(update, context, query, uid: int, data: str, role: str, user) -> bool:
    """Isolated callback section: ۷. بخش امنیت، ضداسپم و پاکسازی پست‌ها (Security Hub)."""
    # -------------------------------------------------------------
    # ۷. بخش امنیت، ضداسپم و پاکسازی پست‌ها (Security Hub)
    # -------------------------------------------------------------
    if data.startswith("sec:ch:"):
        cid = int(data.split(":")[2])
        with db_session() as con:
            ch = con.execute("SELECT title, owner_id FROM channels WHERE id=?", (cid,)).fetchone()
            cs = con.execute("SELECT * FROM channel_settings WHERE channel_id=?", (cid,)).fetchone()
            incidents_count = con.execute("SELECT COUNT(*) FROM security_incidents WHERE channel_id=?", (cid,)).fetchone()[0]

        if not ch:
            return True
        spam_act = cs["anti_spam_enabled"] if cs else 1
        max_p = cs["anti_spam_max_posts"] if cs else 5
        win_m = cs["anti_spam_window_minutes"] if cs else 10
        act = "عزل کامل" if cs and cs["anti_spam_action"] == "demote" else "تعلیق دسترسی"
        st_fa = "🟢 فعال" if spam_act else "🔴 غیرفعال"

        text = (
            f"🛡 <b>گارد امنیتی و ضدسوءاستفاده کانال «{html.escape(ch['title'])}»</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "این سیستم رفتار ادمین‌ها و نویسندگان را پایش می‌کند تا از ارسال رگباری، خرابکاری و اسپم جلوگیری کند.\n\n"
            f"🔘 <b>وضعیت گارد ضداسپم:</b> <b>{st_fa}</b>\n"
            f"⏱ <b>سقف مجاز:</b> حداکثر <b>{to_persian_numbers(max_p)} پست</b> در هر <b>{to_persian_numbers(win_m)} دقیقه</b>\n"
            f"🚨 <b>واکنش سیستمی:</b> <b>{act}</b>\n"
            f"📋 <b>تعداد رخدادهای ثبت‌شده:</b> {to_persian_numbers(incidents_count)} مورد"
        )

        security_rows = [
            [btn(f"🔘 وضعیت ضداسپم: {st_fa}", f"sec:tog_spam:{cid}")],
            [btn("⏱ تنظیم سقف مجاز و بازه زمانی", f"sec:set_limit:{cid}")],
            [btn("📋 مشاهده رخدادهای امنیتی", f"sec:incidents:{cid}")],
        ]
        if is_channel_owner(uid, cid) or has_channel_permission(uid, cid, "can_purge_posts"):
            security_rows.append([btn("🚨 پاکسازی پست‌های ادمین متخلف (Purge)", f"sec:purge_menu:{cid}")])
        security_rows.append([btn("⬅️ بازگشت به پنل کانال", f"ch:view:{cid}")])
        kb = InlineKeyboardMarkup(security_rows)
        await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=kb)
        return True
    if data.startswith("sec:tog_spam:"):
        cid = int(data.split(":")[2])
        with db_session() as con:
            cs = con.execute("SELECT anti_spam_enabled FROM channel_settings WHERE channel_id=?", (cid,)).fetchone()
            cur_s = cs["anti_spam_enabled"] if cs else 1
            new_s = 0 if cur_s else 1
            con.execute("UPDATE channel_settings SET anti_spam_enabled=?, updated_at=? WHERE channel_id=?", (new_s, now_utc_str(), cid))
        await query.answer("وضعیت ضداسپم تغییر یافت.", show_alert=True)
        await notify_channel_owners(context.bot, [cid], f"🛡 وضعیت گارد ضداسپم کانال توسط ادمین <code>{uid}</code> تغییر کرد.", exclude_user_id=uid)
        query.data = f"sec:ch:{cid}"
        await callback_router(update, context)
        return True
    if data.startswith("sec:set_limit:"):
        cid = int(data.split(":")[2])
        set_user_state(uid, "sec_wait_limit", {"channel_id": cid}, query.message.message_id)
        await query.edit_message_text(
            "⏱ لطفاً سقف تعداد پست مجاز و مدت زمان را با علامت | ارسال نمایید.\n"
            "مثال: <code>5 | 10</code> (یعنی حداکثر ۵ پست در ۱۰ دقیقه)",
            parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup([[btn("⬅️ انصراف", f"sec:ch:{cid}")]])
        )
        return True
    if data.startswith("sec:incidents:"):
        cid = int(data.split(":")[2])
        with db_session() as con:
            incidents = con.execute("""
                SELECT si.*, u.first_name, u.username
                FROM security_incidents si
                LEFT JOIN bot_users u ON u.user_id = si.admin_user_id
                WHERE si.channel_id=?
                ORDER BY si.id DESC LIMIT 10
            """, (cid,)).fetchall()

        if not incidents:
            text = "📋 <b>هیچ تخلف یا رخداد امنیتی برای این کانال ثبت نشده است.</b>"
        else:
            lines = ["📋 <b>آخرین رخدادهای امنیتی پایش‌شده:</b>", "━━━━━━━━━━━━━━━━━━━━"]
            for inc in incidents:
                u_name = inc["first_name"] or str(inc["admin_user_id"])
                lines.append(f"• <b>{inc['incident_type']}</b> توسط <b>{html.escape(u_name)}</b>\n  شرح: {html.escape(inc['details'])}\n  زمان: {utc_to_local_str(inc['occurred_at'])}\n")
            text = "\n".join(lines)

        await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup([[btn("⬅️ بازگشت", f"sec:ch:{cid}")]]))
        return True
    if data.startswith("sec:purge_menu:"):
        cid = int(data.split(":")[2])
        with db_session() as con:
            authors = con.execute("""
                SELECT p.author_id, u.first_name, u.username, COUNT(rm.id) as post_count
                FROM remote_message_map rm
                JOIN posts p ON rm.post_id = p.id
                JOIN channels ch ON ch.chat_id = rm.channel_chat_id
                LEFT JOIN bot_users u ON p.author_id = u.user_id
                WHERE ch.id=?
                GROUP BY p.author_id
            """, (cid,)).fetchall()

        if not authors:
            await query.edit_message_text(
                "🚨 <b>هیچ پیامی برای پاکسازی در سوابق این کانال یافت نشد.</b>",
                reply_markup=InlineKeyboardMarkup([[btn("⬅️ بازگشت", f"sec:ch:{cid}")]])
            )
            return True
        kb = []
        for a in authors:
            name = a["first_name"] or str(a["author_id"])
            cnt = to_persian_numbers(a["post_count"])
            kb.append([btn(f"🗑 پاکسازی تمام پیام‌های {name} ({cnt} پست)", f"sec:purge_do:{cid}:{a['author_id']}")])
        kb.append([btn("⬅️ انصراف و بازگشت", f"sec:ch:{cid}")])

        text = (
            "🚨 <b>سیستم پاکسازی پیام‌های ادمین متخلف (Rogue Admin Purge)</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "در صورت بروز تخلف، با انتخاب ادمین مورد نظر، تمام پیام‌های ارسال‌شده توسط وی در این کانال با استفاده از شناسه واقعی تلگرام به صورت دسته‌جمعی حذف خواهند شد:"
        )
        await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup(kb))
        return True
    if data.startswith("sec:purge_do:"):
        parts = data.split(":")
        cid = int(parts[2])
        target_author = int(parts[3])

        await query.edit_message_text("⏳ در حال حذف تمام پیام‌های ارسال‌شده توسط ادمین در کانال تلگرام...")
        deleted, failed = await purge_admin_posts_from_channel(context.bot, cid, target_author)

        res_text = (
            "✅ <b>عملیات پاکسازی پست‌های ادمین به اتمام رسید.</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            f"🗑 <b>تعداد پیام‌های حذف‌شده از کانال:</b> {to_persian_numbers(deleted)}\n"
            f"⚠️ <b>خطا در حذف (پیام‌های خیلی قدیمی یا قبلاً حذف‌شده):</b> {to_persian_numbers(failed)}"
        )
        await query.edit_message_text(res_text, parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup([[btn("⬅️ بازگشت", f"sec:ch:{cid}")]]))
        return True
    return False


async def _handle_callback_section_8(update, context, query, uid: int, data: str, role: str, user) -> bool:
    """Isolated callback section: ۸. بخش هاب زمان‌بندی و صف انتشار (Scheduling Hub)."""
    # -------------------------------------------------------------
    # ۸. بخش هاب زمان‌بندی و صف انتشار (Scheduling Hub)
    # -------------------------------------------------------------
    if data == "sch:menu":
        visible_rows = get_visible_scheduled_posts(uid)
        visible_rows = [r for r in visible_rows if can_view_scheduled_post(uid, int(r["post_id"]))]
        now_dt = now_utc()
        today_end = (now_dt + datetime.timedelta(hours=24)).strftime("%Y-%m-%d %H:%M:%S")
        week_end = (now_dt + datetime.timedelta(days=7)).strftime("%Y-%m-%d %H:%M:%S")
        total_q = len(visible_rows)
        today_q = sum(1 for r in visible_rows if now_utc_str() <= r["scheduled_at"] <= today_end)
        week_q = sum(1 for r in visible_rows if now_utc_str() <= r["scheduled_at"] <= week_end)
        manage_q = sum(1 for r in visible_rows if can_access_post(uid, int(r["post_id"]), "can_schedule") or can_access_post(uid, int(r["post_id"]), "can_publish") or is_super_owner(uid))
        text = (
            "🕒 <b>صندوق زمان‌بندی و صف انتشار</b>\n━━━━━━━━━━━━━━━━━━━━\n"
            f"⏰ <b>کل پست‌های قابل مشاهده:</b> {to_persian_numbers(total_q)}\n"
            f"🛠 <b>پست‌های قابل مدیریت:</b> {to_persian_numbers(manage_q)}\n"
            f"📅 <b>موعد ۲۴ ساعت آینده:</b> {to_persian_numbers(today_q)}\n"
            f"📆 <b>موعد ۷ روز آینده:</b> {to_persian_numbers(week_q)}\n\n"
            "نویسنده فقط وضعیت پست‌های زمان‌بندی‌شده خودش را می‌بیند؛ انتشار، تغییر زمان و لغو فقط با مجوز صریح ممکن است."
        )
        kb = InlineKeyboardMarkup([
            [btn(f"📅 صف ۲۴ ساعت آینده ({today_q})", "sch:filter:today:0"), btn("🌅 صف فردا", "sch:filter:tomorrow:0")],
            [btn(f"📆 صف کل هفته ({week_q})", "sch:filter:week:0")],
            [btn(f"📑 مشاهده کل صف ({total_q})", "sch:filter:all:0")],
            [btn("📥 بازگشت به صندوق ورودی", "inb:list")],
            [btn("⬅️ بازگشت به منوی اصلی", "m:home")],
        ])
        await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=kb)
        return True
    if data.startswith("sch:filter:"):
        parts = data.split(":")
        mode = parts[2] if len(parts) > 2 else "all"
        offset = max(0, int(parts[3])) if len(parts) > 3 else 0
        now_dt = now_utc()
        rows = get_visible_scheduled_posts(uid)
        rows = [r for r in rows if can_view_scheduled_post(uid, int(r["post_id"]))]
        if mode == "today":
            lower = now_dt.strftime("%Y-%m-%d %H:%M:%S")
            upper = (now_dt + datetime.timedelta(hours=24)).strftime("%Y-%m-%d %H:%M:%S")
            rows = [r for r in rows if lower <= r["scheduled_at"] <= upper]
        elif mode == "tomorrow":
            start_dt = (now_dt + datetime.timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
            end_dt = start_dt + datetime.timedelta(days=1)
            lower, upper = start_dt.strftime("%Y-%m-%d %H:%M:%S"), end_dt.strftime("%Y-%m-%d %H:%M:%S")
            rows = [r for r in rows if lower <= r["scheduled_at"] < upper]
        elif mode == "week":
            lower = now_dt.strftime("%Y-%m-%d %H:%M:%S")
            upper = (now_dt + datetime.timedelta(days=7)).strftime("%Y-%m-%d %H:%M:%S")
            rows = [r for r in rows if lower <= r["scheduled_at"] <= upper]
        elif mode != "all":
            await query.answer("فیلتر صف معتبر نیست.", show_alert=True)
            return True
        total_rows = len(rows)
        page_rows = rows[offset:offset + 10]
        if not page_rows:
            await query.edit_message_text(
                "⏰ <b>در این بازه پست زمان‌بندی‌شده‌ای برای نمایش وجود ندارد.</b>",
                reply_markup=InlineKeyboardMarkup([[btn("⬅️ بازگشت به هاب صف", "sch:menu")]])
            )
            return True
        kb = []
        for r in page_rows:
            pid = int(r["post_id"])
            snip = (r["text_content"] or CONTENT_TYPE_LABELS.get(r["content_type"], "پست"))[:24]
            own_readonly = int(r["author_id"]) == int(uid) and not (can_access_post(uid, pid, "can_schedule") or can_access_post(uid, pid, "can_publish") or is_super_owner(uid))
            suffix = " | فقط مشاهده" if own_readonly else ""
            kb.append([btn(f"#{pid} | {utc_to_local_str(r['scheduled_at'])} | {snip}{suffix}", f"sch:view:{pid}")])
        nav = []
        if offset > 0:
            nav.append(btn("◀️ صفحه قبل", f"sch:filter:{mode}:{max(0, offset-10)}"))
        if offset + 10 < total_rows:
            nav.append(btn("صفحه بعد ▶️", f"sch:filter:{mode}:{offset+10}"))
        if nav:
            kb.append(nav)
        kb.append([btn("⬅️ بازگشت به هاب صف", "sch:menu")])
        await query.edit_message_text(
            f"⏰ <b>پست‌های زمان‌بندی‌شده ({to_persian_numbers(total_rows)} مورد) — نمایش {offset+1} تا {min(offset+10,total_rows)}</b>",
            parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup(kb)
        )
        return True
    if data.startswith("sch:view:"):
        pid = int(data.split(":")[2])
        with db_session() as con:
            p = con.execute("SELECT * FROM posts WHERE id=?", (pid,)).fetchone()
            sp = con.execute("SELECT * FROM scheduled_posts WHERE post_id=?", (pid,)).fetchone()
            targets = con.execute("""
                SELECT c.title FROM post_targets pt
                JOIN channels c ON c.id = pt.channel_id
                WHERE pt.post_id=?
            """, (pid,)).fetchall()

        if not p or not sp:
            await query.answer("پست در صف یافت نشد.", show_alert=True)
            return True
        ch_names = "، ".join([c["title"] for c in targets]) if targets else "تعیین نشده"
        sched_time_fa = utc_to_local_str(sp["scheduled_at"])
        snippet = (p["text_content"] or "")[:150]

        text = (
            f"⏰ <b>مشخصات پست زمان‌بندی‌شده #{pid}</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            f"📢 <b>کانال‌های مقصد:</b> {html.escape(ch_names)}\n"
            f"🕒 <b>موعد انتشار:</b> <b>{sched_time_fa}</b>\n"
            f"📂 <b>نوع محتوا:</b> {CONTENT_TYPE_LABELS.get(p['content_type'], p['content_type'])}\n"
            f"🔄 <b>تعداد تلاش:</b> {to_persian_numbers(sp['retry_count'])} بار\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            f"📝 <b>بخشی از متن:</b>\n<i>{html.escape(snippet)}</i>"
        )
        can_publish_this_post = (is_super_owner(uid) or can_access_post(uid, pid, "can_publish"))
        can_manage_schedule = (is_super_owner(uid) or can_access_post(uid, pid, "can_schedule"))
        kb_rows = []
        if can_publish_this_post:
            kb_rows.append([btn("🚀 انتشار فوری (همین حالا)", f"sch:publish_now:{pid}")])
        if can_manage_schedule:
            kb_rows.extend([
                [btn("🕒 تغییر زمان انتشار", f"sch:resched:{pid}")],
                [btn("❌ لغو زمان‌بندی و حذف از صف", f"sch:cancel:{pid}")],
            ])
        if not can_publish_this_post and not can_manage_schedule:
            text += "\n\n🔒 <b>حالت فقط‌خواندنی:</b> شما نویسنده این پست هستید؛ برای انتشار، تغییر زمان یا لغو صف باید مجوز لازم را از مالک دریافت کنید."
        kb_rows.extend([[btn("👁 مشاهده پیش‌نمایش در چت", f"cp:preview:{pid}")], [btn("⬅️ بازگشت به صف", "sch:menu")]])
        kb = InlineKeyboardMarkup(kb_rows)
        await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=kb)
        return True
    if data.startswith("sch:publish_now:"):
        pid = int(data.split(":")[2])
        await query.edit_message_text("🚀 در حال انتشار فوری پست در کانال‌ها...")
        res = await execute_multi_channel_publish(context.bot, pid, actor_id=uid)
        if res.get("status") == "busy":
            await query.edit_message_text("⏳ این پست هم‌اکنون در حال انتشار است. برای جلوگیری از ارسال تکراری، درخواست دوم اجرا نشد.", reply_markup=InlineKeyboardMarkup([[btn("⬅️ بازگشت به صف", "sch:menu")]]))
            return True
        if res.get("ok") or res.get("status") == "already_published":
            with db_session() as con:
                con.execute("UPDATE scheduled_posts SET status='completed', is_locked=0, locked_at=NULL WHERE post_id=?", (pid,))
        else:
            with db_session() as con:
                con.execute("UPDATE scheduled_posts SET is_locked=0, locked_at=NULL WHERE post_id=? AND status='pending'", (pid,))
        author_id, channel_ids = _post_author_and_channels(pid)
        await notify_channel_owners(context.bot, channel_ids,
            f"🔔 انتشار فوری پست زمان‌بندی‌شده <code>#{pid}</code> توسط <code>{uid}</code> انجام شد. وضعیت: <b>{html.escape(str(res.get('status', 'unknown')))}</b>.",
            exclude_user_id=uid)
        if author_id and int(author_id) != uid:
            try:
                await context.bot.send_message(chat_id=author_id, text=f"📬 پست زمان‌بندی‌شده شما (#{pid}) توسط کاربر <code>{uid}</code> به‌صورت فوری منتشر شد. وضعیت: {html.escape(str(res.get('status', 'unknown')))}.", parse_mode=ParseMode.HTML)
            except Exception:
                pass
        msg = (f"ℹ️ <b>پست #{pid} قبلاً منتشر شده بود؛ مورد تکراری ارسال نشد.</b>"
               if res.get("status") == "already_published"
               else (f"✅ <b>پست #{pid} منتشر شد.</b>\nموفق: {to_persian_numbers(res.get('successful', 0))} کانال | ناموفق: {to_persian_numbers(res.get('failed', 0))} کانال"
                     if res.get("ok")
                     else f"⚠️ <b>انتشار پست #{pid} کامل نشد.</b>\nوضعیت: {html.escape(str(res.get('status', 'unknown')))}\nپست از صف حذف نشد و می‌توانید دوباره بررسی کنید."))
        await query.edit_message_text(msg, parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup([[btn("⬅️ بازگشت", "sch:menu")]]))
        return True
    if data.startswith("sch:resched:"):
        pid = int(data.split(":")[2])
        set_user_state(uid, "sch_wait_resched_time", {"post_id": pid}, query.message.message_id)
        await query.edit_message_text(
            f"🕒 <b>تغییر موعد انتشار پست #{pid}</b>\n\n"
            "لطفاً زمان جدید را وارد کنید (مثال: <code>+2h</code>، <code>19:30</code> یا <code>1405/08/26 14:00</code>):",
            parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup([[btn("⬅️ انصراف", f"sch:view:{pid}")]])
        )
        return True
    if data.startswith("sch:cancel:"):
        pid = int(data.split(":")[2])
        with db_session() as con:
            con.execute("UPDATE scheduled_posts SET status='cancelled' WHERE post_id=?", (pid,))
            con.execute("UPDATE posts SET status='cancelled' WHERE id=?", (pid,))
        await query.answer("پست از صف زمان‌بندی خارج شد.", show_alert=True)
        await query.edit_message_text("⛔️ زمان‌بندی پست لغو گردید.", reply_markup=InlineKeyboardMarkup([[btn("⬅️ بازگشت به هاب صف", "sch:menu")]]))
        return True
    return False


async def _handle_callback_section_9(update, context, query, uid: int, data: str, role: str, user) -> bool:
    """Isolated callback section: ۹. صندوق ورودی هوشمند پیام‌ها (Inbound Hub)."""
    # -------------------------------------------------------------
    # ۹. صندوق ورودی هوشمند پیام‌ها (Inbound Hub)
    # -------------------------------------------------------------
    if data == "inb:list" or data == "inb:menu":
        await query.edit_message_text(
            "📥 <b>صندوق ورودی و مدیریت پیام‌ها</b>\n━━━━━━━━━━━━━━━━━━━━\nاز این بخش می‌توانید محتوای دریافتی، پست‌های فوری/بدون زمان‌بندی و پست‌های زمان‌بندی‌شده را یکجا و به تفکیک مشاهده کنید.",
            parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup([
                [btn("📨 پیام‌های دریافتی و فورواردشده", "inb:cat:received")],
                [btn("⚡️ پست‌های فوری و بدون زمان‌بندی", "inb:cat:immediate")],
                [btn("⏰ پست‌های زمان‌بندی‌شده", "inb:cat:scheduled")],
                [btn("📰 آرشیو پست‌های منتشرشده", "arc:list:0")],
                [btn("⬅️ بازگشت به منوی اصلی", "m:home")],
            ])
        )
        return True
    if data.startswith("inb:cat:immediate"):
        parts = data.split(":")
        offset = max(0, int(parts[3])) if len(parts) > 3 else 0
        # Immediate items include active drafts/reviews/failures and immediately
        # published posts (published_at present, scheduled_time absent). Scheduled
        # publications remain distinguishable and are shown in the scheduled tab.
        with db_session() as con:
            if is_super_owner(uid):
                candidate_posts = con.execute("""SELECT p.id, p.content_type, p.text_content, p.status, p.created_at
                    FROM posts p WHERE p.status IN ('draft','pending_approval','failed','partial')
                       OR (p.status='published' AND p.scheduled_time IS NULL)
                    ORDER BY p.id DESC""").fetchall()
            else:
                channel_ids = get_user_channel_ids(uid)
                where_parts = ["p.author_id=?"]
                args: List[Any] = [uid]
                if channel_ids:
                    marks = ",".join("?" for _ in channel_ids)
                    where_parts.append(f"EXISTS (SELECT 1 FROM post_targets pt WHERE pt.post_id=p.id AND pt.channel_id IN ({marks}))")
                    args.extend(channel_ids)
                visible_sql = " OR ".join(f"({item})" for item in where_parts)
                candidate_posts = con.execute(f"""SELECT p.id, p.content_type, p.text_content, p.status, p.created_at
                    FROM posts p WHERE ((p.status IN ('draft','pending_approval','failed','partial'))
                       OR (p.status='published' AND p.scheduled_time IS NULL))
                       AND ({visible_sql}) ORDER BY p.id DESC""", tuple(args)).fetchall()
        posts = [p for p in candidate_posts if can_access_post(uid, int(p["id"]), "view")]
        page_posts = posts[offset:offset + 20]
        kb = []
        for p in page_posts:
            status_label = {
                "draft": "پیش‌نویس", "pending_approval": "در انتظار تأیید",
                "failed": "ناموفق", "partial": "انتشار ناقص",
                "published": "منتشرشده فوری",
            }.get(p["status"], p["status"])
            snippet = (p["text_content"] or CONTENT_TYPE_LABELS.get(p["content_type"], "پست"))[:24]
            if p["status"] == "draft" and (can_access_post(uid, int(p["id"]), "edit_own") or can_access_post(uid, int(p["id"]), "can_edit_posts")):
                callback = f"cp:hub:{p['id']}"
            else:
                callback = f"arc:view:{p['id']}"
            kb.append([btn(f"#{p['id']} | {status_label} | {snippet}", callback)])
        nav = []
        if offset > 0:
            nav.append(btn("◀️ صفحه قبل", f"inb:cat:immediate:{max(0, offset-20)}"))
        if offset + 20 < len(posts):
            nav.append(btn("صفحه بعد ▶️", f"inb:cat:immediate:{offset+20}"))
        if nav:
            kb.append(nav)
        if not kb:
            kb.append([btn("موردی در این دسته وجود ندارد", "inb:list")])
        kb.append([btn("⬅️ بازگشت به صندوق ورودی", "inb:list")])
        await query.edit_message_text(
            f"⚡️ <b>پست‌های فوری و بدون زمان‌بندی ({to_persian_numbers(len(posts))} مورد)</b>\n"
            "پیش‌نویس‌ها، موارد در انتظار بررسی، خطاها و پست‌هایی که بدون زمان‌بندی منتشر شده‌اند در این بخش قرار می‌گیرند.",
            parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup(kb)
        )
        return True
    if data.startswith("inb:cat:scheduled"):
        parts = data.split(":")
        offset = max(0, int(parts[3])) if len(parts) > 3 else 0
        rows = get_visible_scheduled_posts(uid)
        rows = [r for r in rows if can_view_scheduled_post(uid, int(r["post_id"]))]
        page_rows = rows[offset:offset + 20]
        kb = []
        for r in page_rows:
            pid = int(r["post_id"])
            snippet = (r["text_content"] or CONTENT_TYPE_LABELS.get(r["content_type"], "پست"))[:22]
            read_only = int(r["author_id"]) == int(uid) and not (can_access_post(uid, pid, "can_schedule") or can_access_post(uid, pid, "can_publish") or is_super_owner(uid))
            suffix = " | فقط مشاهده" if read_only else ""
            kb.append([btn(f"#{pid} | {utc_to_local_str(r['scheduled_at'])} | {snippet}{suffix}", f"sch:view:{pid}")])
        nav = []
        if offset > 0:
            nav.append(btn("◀️ صفحه قبل", f"inb:cat:scheduled:{max(0,offset-20)}"))
        if offset + 20 < len(rows):
            nav.append(btn("صفحه بعد ▶️", f"inb:cat:scheduled:{offset+20}"))
        if nav:
            kb.append(nav)
        if not kb:
            kb.append([btn("پست زمان‌بندی‌شده‌ای برای نمایش وجود ندارد", "inb:list")])
        kb.append([btn("⬅️ بازگشت به صندوق ورودی", "inb:list")])
        await query.edit_message_text(
            f"⏰ <b>پست‌های زمان‌بندی‌شده ({to_persian_numbers(len(rows))} مورد)</b>\n"
            "مالک و ادمینِ دارای مجوز، صف کانال خود را مدیریت می‌کنند؛ نویسنده فقط وضعیت پست خودش را می‌بیند.",
            parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup(kb)
        )
        return True
    if data == "inb:cat:received":
        with db_session() as con:
            inbox_items = con.execute("""
                SELECT id, content_type, text_or_caption, sender_name, received_at, is_converted_to_draft
                FROM received_posts WHERE user_id=? ORDER BY id DESC LIMIT 10
            """, (uid,)).fetchall()

        if not inbox_items:
            await query.edit_message_text(
                "📥 <b>صندوق ورودی محتوا خالی است.</b>\n\n"
                "💡 <i>شما می‌توانید هر متنی، عکسی یا پیامی را از سایر کانال‌ها یا چت‌ها به این ربات فوروارد کنید تا در اینجا ذخیره شده و با یک کلیک به پیش‌نویس تبدیل شود.</i>",
                parse_mode=ParseMode.HTML,
                reply_markup=InlineKeyboardMarkup([[btn("⬅️ بازگشت به صندوق ورودی", "inb:list")]]),
            )
            return True
        kb = []
        for itm in inbox_items:
            snip = (itm["text_or_caption"] or CONTENT_TYPE_LABELS.get(itm["content_type"], "رسانه"))[:25]
            status_tag = " [پیش‌نویس شد]" if itm["is_converted_to_draft"] else ""
            kb.append([btn(f"#{itm['id']} | {snip}{status_tag}", f"inb:view:{itm['id']}")])
        kb.append([btn("⬅️ بازگشت به صندوق ورودی", "inb:list")])

        await query.edit_message_text(
            f"📥 <b>صندوق ورودی پیام‌ها ({to_persian_numbers(len(inbox_items))} پیام اخیر):</b>\n"
            "پیام مورد نظر را جهت تبدیل به پیش‌نویس یا بررسی انتخاب کنید:",
            parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup(kb),
        )
        return True
    if data.startswith("inb:view:"):
        rec_id = int(data.split(":")[2])
        with db_session() as con:
            itm = con.execute("SELECT * FROM received_posts WHERE id=? AND user_id=?", (rec_id, uid)).fetchone()
        if not itm:
            await query.answer("پیام یافت نشد.", show_alert=True)
            return True
        text = (
            f"📥 <b>پیام دریافتی در اینباکس #{rec_id}</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            f"👤 <b>ارسال‌کننده / فوروارد:</b> {html.escape(itm['sender_name'] or 'نامشخص')}\n"
            f"📂 <b>نوع محتوا:</b> {CONTENT_TYPE_LABELS.get(itm['content_type'], itm['content_type'])}\n"
            f"🕒 <b>زمان دریافت:</b> {utc_to_local_str(itm['received_at'])}\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            f"📝 <b>متن یا کپشن:</b>\n<i>{html.escape((itm['text_or_caption'] or '')[:300])}</i>"
        )
        kb = [
            [btn("✍️ تبدیل به پیش‌نویس و ویرایش", f"inb:convert:{rec_id}")],
            [btn("🗑 حذف از اینباکس", f"inb:del:{rec_id}")],
            [btn("⬅️ بازگشت به اینباکس", "inb:list")],
        ]
        await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup(kb))
        return True
    if data.startswith("inb:convert:"):
        rec_id = int(data.split(":")[2])
        with db_session() as con:
            itm = con.execute("SELECT * FROM received_posts WHERE id=? AND user_id=?", (rec_id, uid)).fetchone()
            if not itm:
                return True
            if is_super_owner(uid):
                channels = con.execute("SELECT id FROM channels WHERE is_active=1").fetchall()
            else:
                channels = con.execute("""SELECT c.id FROM channels c
                    LEFT JOIN channel_memberships cm ON cm.channel_id=c.id AND cm.user_id=? AND cm.is_active=1 AND cm.role IN ('admin','writer')
                    WHERE c.is_active=1 AND (c.owner_id=? OR cm.user_id=?)""", (uid, uid, uid)).fetchall()
            channels = [ch for ch in channels if has_channel_permission(uid, int(ch["id"]), "can_compose")]
            cur = con.execute("""
                INSERT INTO posts(author_id, content_type, text_content, status, created_at, updated_at)
                VALUES(?, ?, ?, 'draft', ?, ?)
            """, (uid, itm["content_type"], itm["text_or_caption"], now_utc_str(), now_utc_str()))
            new_pid = cur.lastrowid

            if itm["media_file_id"]:
                con.execute("""
                    INSERT INTO post_media(post_id, media_type, file_id, sequence_order)
                    VALUES(?, ?, ?, 0)
                """, (new_pid, itm["content_type"], itm["media_file_id"]))

            for ch in channels:
                con.execute("INSERT INTO post_targets(post_id, channel_id, status) VALUES(?, ?, 'scheduled')", (new_pid, ch["id"]))

            con.execute("UPDATE received_posts SET is_converted_to_draft=1 WHERE id=?", (rec_id,))

        await query.answer("✅ پیام با موفقیت به پیش‌نویس در استودیو تبدیل شد!", show_alert=True)
        await show_compose_hub(query, new_pid, uid)
        return True
    if data.startswith("inb:del:"):
        rec_id = int(data.split(":")[2])
        with db_session() as con:
            con.execute("DELETE FROM received_posts WHERE id=? AND user_id=?", (rec_id, uid))
        await query.answer("پیام از اینباکس حذف شد.")
        query.data = "inb:list"
        await callback_router(update, context)
        return True
    return False


async def _handle_callback_section_10(update, context, query, uid: int, data: str, role: str, user) -> bool:
    """Isolated callback section: ۱۰. مدیریت قالب‌های دکمه‌های شیشه‌ای (Button Templates)."""
    # -------------------------------------------------------------
    # ۱۰. مدیریت قالب‌های دکمه‌های شیشه‌ای (Button Templates)
    # -------------------------------------------------------------
    if data == "btnm:menu":
        with db_session() as con:
            if is_super_owner(uid):
                templates = con.execute("SELECT id, name, usage_count FROM button_templates ORDER BY id DESC").fetchall()
            else:
                templates = con.execute("SELECT id, name, usage_count FROM button_templates WHERE created_by=? ORDER BY id DESC", (uid,)).fetchall()

        kb = []
        if templates:
            for tpl in templates:
                cnt = to_persian_numbers(tpl["usage_count"])
                kb.append([btn(f"🔘 {tpl['name']} ({cnt} بار استفاده)", f"btnm:view:{tpl['id']}")])

        kb.append([btn("➕ ایجاد قالب جدید", "btnm:create")])
        kb.append([btn("⬅️ بازگشت به منوی اصلی", "m:home")])
        text = (
            "🔘 <b>مدیریت قالب‌های آماده دکمه‌های شیشه‌ای</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "شما می‌توانید دکمه‌های پرکاربرد را ذخیره و روی پست‌های جدید اعمال کنید.\n"
            + ("هنوز قالبی ذخیره نشده است؛ از گزینه «ایجاد قالب جدید» شروع کنید." if not templates else f"تعداد قالب‌های ذخیره‌شده شما: {len(templates)}")
        )
        await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup(kb))
        return True
    if data == "btnm:create":
        set_user_state(uid, "btnm_wait_new_template", {}, query.message.message_id)
        await query.edit_message_text(
            "➕ <b>ساخت قالب جدید دکمه شیشه‌ای</b>\n\nقالب را در چند خط ارسال کنید. خط اول نام قالب و خط‌های بعدی دکمه‌ها هستند:\n<code>نام قالب</code>\n<code>url | متن دکمه | https://example.com</code>\n<code>alert | متن دکمه | پیام نمایشی</code>\n<code>copy | متن دکمه | متن قابل کپی</code>\n<code>like | متن دکمه</code>",
            parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup([[btn("⬅️ انصراف", "btnm:menu")]])
        )
        return True
    if data.startswith("btnm:view:"):
        tpl_id = int(data.split(":")[2])
        with db_session() as con:
            tpl = con.execute("SELECT * FROM button_templates WHERE id=?", (tpl_id,)).fetchone()
        if not tpl or (not is_super_owner(uid) and int(tpl["created_by"]) != uid):
            await query.answer("قالب پیدا نشد یا متعلق به شما نیست.", show_alert=True)
            return True
        try:
            layout = json.loads(tpl["layout_json"] or "[]")
        except Exception:
            layout = []
        lines = [f"🔘 <b>قالب «{html.escape(tpl['name'])}»</b>", "━━━━━━━━━━━━━━━━━━━━"]
        for i, item in enumerate(layout, 1):
            lines.append(f"{i}. {html.escape(item.get('text', 'دکمه'))} — <code>{html.escape(item.get('button_type', 'url'))}</code>")
        if not layout:
            lines.append("این قالب هنوز دکمه‌ای ندارد.")
        kb = [[btn("🗑 حذف قالب", f"btnm:del:{tpl_id}")], [btn("⬅️ بازگشت", "btnm:menu")]]
        await query.edit_message_text("\n".join(lines), parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup(kb))
        return True
    if data.startswith("btnm:save_from:"):
        pid = int(data.split(":")[2])
        set_user_state(uid, "btnm_wait_name", {"post_id": pid}, query.message.message_id)
        await query.edit_message_text(
            "💾 لطفاً یک نام مشخص برای این قالب دکمه شیشه‌ای ارسال فرمایید (مثال: <code>دکمه‌های کانال اصلی</code>):",
            parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup([[btn("⬅️ انصراف", f"bb:manage:{pid}")]])
        )
        return True
    if data.startswith("btnm:load_to:"):
        pid = int(data.split(":")[2])
        with db_session() as con:
            if is_super_owner(uid):
                templates = con.execute("SELECT id, name FROM button_templates ORDER BY id DESC").fetchall()
            else:
                templates = con.execute("SELECT id, name FROM button_templates WHERE created_by=? ORDER BY id DESC", (uid,)).fetchall()

        if not templates:
            await query.answer("هیچ قالب ذخیره‌شده‌ای وجود ندارد.", show_alert=True)
            return True
        kb = []
        for tpl in templates:
            kb.append([btn(f"🔘 اعمال قالب: {tpl['name']}", f"btnm:apply:{tpl['id']}:{pid}")])
        kb.append([btn("⬅️ انصراف", f"bb:manage:{pid}")])

        await query.edit_message_text(
            "📂 <b>انتخاب قالب دکمه جهت اعمال بر روی این پست:</b>",
            parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup(kb),
        )
        return True
    if data.startswith("btnm:apply:"):
        parts = data.split(":")
        tpl_id = int(parts[2])
        pid = int(parts[3])

        with db_session() as con:
            tpl = con.execute("SELECT layout_json, created_by FROM button_templates WHERE id=?", (tpl_id,)).fetchone()
            if tpl and (is_super_owner(uid) or int(tpl["created_by"]) == uid):
                buttons = json.loads(tpl["layout_json"])
                for b in buttons:
                    con.execute("""
                        INSERT INTO post_buttons(post_id, button_type, text, target_value, row_index, col_index)
                        VALUES(?, ?, ?, ?, ?, ?)
                    """, (pid, b.get("button_type", "url"), b.get("text", "دکمه"), b.get("target_value", ""), b.get("row_index", 0), b.get("col_index", 0)))
                con.execute("UPDATE button_templates SET usage_count=usage_count+1 WHERE id=?", (tpl_id,))

        await query.answer("✅ قالب دکمه‌ها با موفقیت اعمال شد!", show_alert=True)
        await show_button_builder_menu(query, pid)
        return True
    if data.startswith("btnm:del:"):
        tpl_id = int(data.split(":")[2])
        with db_session() as con:
            tpl = con.execute("SELECT created_by FROM button_templates WHERE id=?", (tpl_id,)).fetchone()
            if not tpl or (not is_super_owner(uid) and int(tpl["created_by"]) != uid):
                await query.answer("قالب پیدا نشد یا متعلق به شما نیست.", show_alert=True)
                return True
            con.execute("DELETE FROM button_templates WHERE id=?", (tpl_id,))
        await query.answer("قالب حذف شد.")
        query.data = "btnm:menu"
        await callback_router(update, context)
        return True
    return False


async def _handle_callback_section_11(update, context, query, uid: int, data: str, role: str, user) -> bool:
    """Isolated callback section: ۱۱. استودیوی تولید محتوای بدون پیش‌نویس خالی (Compose Studio)."""
    # -------------------------------------------------------------
    # ۱۱. استودیوی تولید محتوای بدون پیش‌نویس خالی (Compose Studio)
    # -------------------------------------------------------------
    if data == "cp:start" or data.startswith("cp:start_for:"):
        target_chid: Optional[int] = None
        if data.startswith("cp:start_for:"):
            target_chid = int(data.split(":")[2])

        if not is_authorized_editor(uid):
            await query.edit_message_text("⛔️ شما مجوز دسترسی به استودیوی تولید محتوا را ندارید.", reply_markup=InlineKeyboardMarkup([[btn("⬅️ بازگشت", "m:home")]]))
            return True
        with db_session() as con:
            if target_chid:
                channels = con.execute("SELECT id, title FROM channels WHERE id=? AND is_active=1", (target_chid,)).fetchall()
            elif is_super_owner(uid):
                channels = con.execute("SELECT id, title FROM channels WHERE is_active=1").fetchall()
            else:
                channels = con.execute("""
                    SELECT c.id, c.title FROM channels c
                    LEFT JOIN channel_memberships cm ON cm.channel_id = c.id AND cm.user_id=? AND cm.is_active=1 AND cm.role IN ('admin','writer')
                    WHERE (c.owner_id=? OR cm.user_id=?) AND c.is_active=1
                """, (uid, uid, uid)).fetchall()
        channels = [ch for ch in channels if has_channel_permission(uid, int(ch["id"]), "can_compose")]

        if not channels:
            await query.edit_message_text(
                "⚠️ هیچ کانال فعالی برای ارسال پست در دسترس شما نیست. ابتدا باید به یک کانال متصل باشید.",
                reply_markup=InlineKeyboardMarkup([[btn("👑 اتصال کانال جدید", "ch:add_wizard"), btn("⬅️ بازگشت", "m:home")]]),
            )
            return True
        target_ids = [ch["id"] for ch in channels]
        ch_names = "، ".join([ch["title"] for ch in channels])

        # ایجاد جلسه در حافظه ویزارد بدون ایجاد رکورد پیش‌نویس خالی در دیتابیس
        set_user_state(uid, "cp_session", {
            "target_channel_ids": target_ids,
            "spoiler_media": 0,
            "spoiler_text": 0,
            "pin": 0,
            "caption_position": "below",
        }, query.message.message_id)

        text = (
            "✍️ <b>استودیوی هوشمند تولید و ساخت محتوا</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            f"📢 <b>کانال‌های پیش‌فرض ارسال:</b> {html.escape(ch_names)}\n\n"
            "لطفاً محتوای موردنظر خود را ارسال فرمایید:\n"
            "• <b>متن ساده یا فرمت‌دار</b>\n"
            "• <b>تصویر، ویدیو، گیف، صدا یا فایل سند</b>\n\n"
            "💡 <i>توجه معماری: تا پیش از ارسال محتوا توسط شما، هیچ پیش‌نویس خالی یا اضافی در دیتابیس ثبت نخواهد شد.</i>"
        )
        await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup([[btn("⬅️ انصراف و بازگشت", "m:home")]]))
        return True
    if data.startswith("cp:hub:"):
        post_id = int(data.split(":")[2])
        await show_compose_hub(query, post_id, uid)
        return True
    if data.startswith("cp:set_content:"):
        post_id = int(data.split(":")[2])
        set_user_state(uid, "cp_wait_media_or_text", {"post_id": post_id}, query.message.message_id)
        await query.edit_message_text(
            f"✏️ <b>تغییر محتوای پست #{post_id}</b>\n\n"
            "لطفاً متن جدید یا رسانه (عکس/ویدیو/سند) مورد نظر را به همراه کپشن ارسال کنید:",
            parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup([[btn("⬅️ بازگشت به استودیو", f"cp:hub:{post_id}")]])
        )
        return True
    if data.startswith("cp:targets:"):
        post_id = int(data.split(":")[2])
        with db_session() as con:
            if is_super_owner(uid):
                all_chans = con.execute("SELECT id, title FROM channels WHERE is_active=1").fetchall()
            else:
                all_chans = con.execute("""
                    SELECT DISTINCT c.id, c.title FROM channels c
                    LEFT JOIN channel_memberships cm
                      ON cm.channel_id=c.id AND cm.user_id=? AND cm.is_active=1
                     AND cm.role IN ('admin','writer')
                    WHERE c.is_active=1 AND (c.owner_id=? OR cm.user_id=?)
                    ORDER BY c.title COLLATE NOCASE
                """, (uid, uid, uid)).fetchall()
            active_targets = {r["channel_id"] for r in con.execute("SELECT channel_id FROM post_targets WHERE post_id=?", (post_id,)).fetchall()}

        all_chans = [ch for ch in all_chans if has_channel_permission(uid, int(ch["id"]), "can_compose")]
        kb = []
        for ch in all_chans:
            chk = "✅" if ch["id"] in active_targets else "⬜️"
            kb.append([btn(f"{chk} {ch['title']}", f"cp:tog_target:{post_id}:{ch['id']}")])
        kb.append([btn("⬅️ بازگشت به استودیو", f"cp:hub:{post_id}")])

        await query.edit_message_text(
            f"📢 <b>انتخاب کانال‌های مقصد برای پست #{post_id}:</b>\n\n"
            "روی هر کانال ضربه بزنید تا وضعیت ارسال در آن فعال یا غیرفعال شود:",
            parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup(kb),
        )
        return True
    if data.startswith("cp:tog_target:"):
        parts = data.split(":")
        post_id = int(parts[2])
        chid = int(parts[3])
        with db_session() as con:
            exists = con.execute("SELECT id FROM post_targets WHERE post_id=? AND channel_id=?", (post_id, chid)).fetchone()
            if exists:
                con.execute("DELETE FROM post_targets WHERE post_id=? AND channel_id=?", (post_id, chid))
            else:
                con.execute("INSERT INTO post_targets(post_id, channel_id, status) VALUES(?, ?, 'scheduled')", (post_id, chid))

        await query.answer("کانال مقصد تغییر یافت.")
        query.data = f"cp:targets:{post_id}"
        await callback_router(update, context)
        return True
    if data.startswith("cp:tog_caption_pos:"):
        post_id = int(data.split(":")[2])
        with db_session() as con:
            p = con.execute("SELECT caption_position FROM posts WHERE id=?", (post_id,)).fetchone()
            new_pos = "above" if p["caption_position"] == "below" else "below"
            con.execute("UPDATE posts SET caption_position=?, updated_at=? WHERE id=?", (new_pos, now_utc_str(), post_id))
        await show_compose_hub(query, post_id, uid)
        return True
    if data.startswith("cp:tog_spoiler_media:"):
        post_id = int(data.split(":")[2])
        with db_session() as con:
            p = con.execute("SELECT spoiler_media, has_spoiler FROM posts WHERE id=?", (post_id,)).fetchone()
            cur_sp = p["spoiler_media"] or p["has_spoiler"]
            new_sp = 0 if cur_sp else 1
            con.execute("UPDATE posts SET spoiler_media=?, has_spoiler=?, updated_at=? WHERE id=?", (new_sp, new_sp, now_utc_str(), post_id))
        await show_compose_hub(query, post_id, uid)
        return True
    if data.startswith("cp:tog_spoiler_text:"):
        post_id = int(data.split(":")[2])
        with db_session() as con:
            p = con.execute("SELECT spoiler_text FROM posts WHERE id=?", (post_id,)).fetchone()
            new_sp = 0 if p["spoiler_text"] else 1
            con.execute("UPDATE posts SET spoiler_text=?, updated_at=? WHERE id=?", (new_sp, now_utc_str(), post_id))
        await show_compose_hub(query, post_id, uid)
        return True
    if data.startswith("cp:tog_pin:"):
        post_id = int(data.split(":")[2])
        with db_session() as con:
            p = con.execute("SELECT auto_pin FROM posts WHERE id=?", (post_id,)).fetchone()
            new_pin = 0 if p["auto_pin"] else 1
            con.execute("UPDATE posts SET auto_pin=?, updated_at=? WHERE id=?", (new_pin, now_utc_str(), post_id))
        await show_compose_hub(query, post_id, uid)
        return True
    if data.startswith("cp:preview:"):
        post_id = int(data.split(":")[2])
        await send_post_preview_to_user(context.bot, uid, post_id)
        return True
    if data.startswith("cp:publish_now:"):
        post_id = int(data.split(":")[2])
        with db_session() as con:
            p = con.execute("SELECT author_id, text_content, status FROM posts WHERE id=?", (post_id,)).fetchone()
            targets = con.execute("SELECT channel_id FROM post_targets WHERE post_id=?", (post_id,)).fetchall()

        if not p:
            await query.answer("پست موردنظر پیدا نشد.", show_alert=True)
            return True
        if p["status"] in ("pending_approval", "publishing", "published", "cancelled", "rejected"):
            await query.answer("این پست قبلاً ارسال یا در حال بررسی است؛ عملیات تکراری انجام نشد.", show_alert=True)
            return True
        if not targets:
            await query.answer("❌ هیچ کانال مقصدی انتخاب نشده است.", show_alert=True)
            return True
        author_id = int(p["author_id"]) if p else 0
        can_direct_publish = is_super_owner(uid) or can_access_post(uid, post_id, "can_publish")

        if not can_direct_publish:
            if author_id != uid or not all(has_channel_permission(uid, int(t["channel_id"]), "can_submit_for_approval") for t in targets):
                await query.answer("⛔️ مجوز انتشار یا ارسال برای تأیید را ندارید.", show_alert=True)
                return True
            await submit_post_for_owner_approval(context.bot, post_id, author_id)
            await query.edit_message_text(
                f"📬 <b>پست #{post_id} جهت تأیید و انتشار برای مالک کانال ارسال شد.</b>\n"
                "به محض تأیید یا رد پست توسط مالک، نتیجه به اطلاع شما خواهد رسید.",
                parse_mode=ParseMode.HTML,
                reply_markup=InlineKeyboardMarkup([[btn("⬅️ منوی اصلی", "m:home")]]),
            )
            return True
        await query.edit_message_text("🚀 در حال انتشار پست در کانال‌های مقصد...")
        res = await execute_multi_channel_publish(context.bot, post_id, actor_id=uid)
        if res.get("status") == "busy":
            await query.edit_message_text("⏳ این پست هم‌اکنون در حال انتشار است؛ درخواست تکراری اجرا نشد.", reply_markup=InlineKeyboardMarkup([[btn("⬅️ بازگشت به استودیو", f"cp:hub:{post_id}")]]))
            return True
        await notify_channel_owners(context.bot, [int(t["channel_id"]) for t in targets],
            f"🔔 پست <code>#{post_id}</code> توسط کاربر <code>{uid}</code> منتشر شد. موفق: {res['successful']} | ناموفق: {res['failed']}",
            exclude_user_id=uid)
        if author_id and int(author_id) != uid:
            try:
                await context.bot.send_message(chat_id=author_id, text=f"📬 پست شما (#{post_id}) توسط ادمین/مالک منتشر شد. موفق: {res['successful']} کانال، ناموفق: {res['failed']} کانال.", parse_mode=ParseMode.HTML)
            except Exception:
                pass
        msg_text = (
            f"✅ <b>عملیات انتشار پست #{post_id} به اتمام رسید.</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            f"📢 <b>کانال‌های موفق:</b> {to_persian_numbers(res['successful'])}\n"
            f"⚠️ <b>کانال‌های ناموفق:</b> {to_persian_numbers(res['failed'])}\n"
            f"🕒 <b>زمان انتشار:</b> {utc_to_local_str(now_utc_str())}"
        )
        await query.edit_message_text(msg_text, parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup([[btn("📰 مشاهده در آرشیو", f"arc:view:{post_id}")], [btn("⬅️ منوی اصلی", "m:home")]]))
        return True
    if data.startswith("cp:schedule_ask:"):
        post_id = int(data.split(":")[2])
        set_user_state(uid, "cp_wait_sched_time", {"post_id": post_id}, query.message.message_id)
        text = (
            f"⏰ <b>تنظیم زمان‌بندی انتشار پست #{post_id}</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "لطفاً زمان مورد نظر را با یکی از فرمت‌های زیر ارسال نمایید:\n\n"
            "• <b>نسبی:</b> <code>+15m</code> (۱۵ دقیقه بعد) یا <code>+2h</code> (دو ساعت بعد)\n"
            "• <b>ساعت روز جاری:</b> <code>21:30</code> یا <code>18:00</code>\n"
            "• <b>تاریخ کامل شمسی:</b> <code>1405/08/26 14:30</code>"
        )
        await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup([[btn("⬅️ بازگشت به استودیو", f"cp:hub:{post_id}")]]))
        return True
    return False


async def _handle_callback_section_12(update, context, query, uid: int, data: str, role: str, user) -> bool:
    """Isolated callback section: ۱۲. دکمه‌ساز شیشه‌ای (Button Builder Hub)."""
    # -------------------------------------------------------------
    # ۱۲. دکمه‌ساز شیشه‌ای (Button Builder Hub)
    # -------------------------------------------------------------
    if data.startswith("bb:manage:"):
        post_id = int(data.split(":")[2])
        await show_button_builder_menu(query, post_id)
        return True
    if data.startswith("bb:add_url:"):
        post_id = int(data.split(":")[2])
        set_user_state(uid, "bb_wait_url_btn", {"post_id": post_id}, query.message.message_id)
        await query.edit_message_text(
            "➕ <b>افزودن دکمه شیشه‌ای حاوی لینک (URL)</b>\n\n"
            "لطفاً متن دکمه و آدرس را با کاراکتر | ارسال فرمایید:\n"
            "مثال:\n<code>مشاهده سایت | https://example.com</code>",
            parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup([[btn("⬅️ انصراف", f"bb:manage:{post_id}")]])
        )
        return True
    if data.startswith("bb:add_like:"):
        post_id = int(data.split(":")[2])
        with db_session() as con:
            max_r = con.execute("SELECT COALESCE(MAX(row_index), 0) FROM post_buttons WHERE post_id=?", (post_id,)).fetchone()[0]
            con.execute("""
                INSERT INTO post_buttons(post_id, button_type, text, target_value, row_index, col_index)
                VALUES(?, 'like', '❤️ پسندیدم', 'like', ?, 0)
            """, (post_id, max_r + 1))
        await query.answer("❤️ دکمه لایک زنده اضافه شد!")
        await show_button_builder_menu(query, post_id)
        return True
    if data.startswith("bb:add_alert:"):
        post_id = int(data.split(":")[2])
        set_user_state(uid, "bb_wait_alert_btn", {"post_id": post_id}, query.message.message_id)
        await query.edit_message_text(
            "💬 <b>افزودن دکمه پاپ‌آپ (Alert)</b>\n\n"
            "لطفاً عنوان دکمه و پیام پاپ‌آپ را با | ارسال نمایید:\n"
            "مثال:\n<code>قوانین کانال | لطفاً از کپی مطالب بدون ذکر منبع خودداری کنید.</code>",
            parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup([[btn("⬅️ انصراف", f"bb:manage:{post_id}")]])
        )
        return True
    if data.startswith("bb:add_copy:"):
        post_id = int(data.split(":")[2])
        set_user_state(uid, "bb_wait_copy_btn", {"post_id": post_id}, query.message.message_id)
        await query.edit_message_text(
            "📋 <b>افزودن دکمه کپی متن</b>\n\n"
            "لطفاً عنوان دکمه و متنی که باید کپی شود را با | بفرستید:\n"
            "مثال:\n<code>کپی کد تخفیف | NOROOZ1405</code>",
            parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup([[btn("⬅️ انصراف", f"bb:manage:{post_id}")]])
        )
        return True
    if data.startswith("bb:clear_all:"):
        post_id = int(data.split(":")[2])
        with db_session() as con:
            con.execute("DELETE FROM post_buttons WHERE post_id=?", (post_id,))
        await query.answer("تمام دکمه‌های این پست حذف شدند.")
        await show_button_builder_menu(query, post_id)
        return True
    return False


async def _handle_callback_section_13(update, context, query, uid: int, data: str, role: str, user) -> bool:
    """Isolated callback section: ۱۳. گردش کار تأیید پست نویسنده توسط مالک (Approval System)."""
    # -------------------------------------------------------------
    # ۱۳. گردش کار تأیید پست نویسنده توسط مالک (Approval System)
    # -------------------------------------------------------------
    if data.startswith("appr:ok:"):
        post_id = int(data.split(":")[2])
        with db_session() as con:
            p = con.execute("SELECT author_id, status FROM posts WHERE id=?", (post_id,)).fetchone()
        if not p or p["status"] != "pending_approval":
            await query.answer("این پست در انتظار تأیید نیست یا قبلاً بررسی شده است.", show_alert=True)
            return True
        author_id = int(p["author_id"])
        await query.edit_message_text("🚀 در حال انتشار پست تأییدشده...")
        res = await execute_multi_channel_publish(context.bot, post_id, actor_id=uid)
        if res.get("status") == "busy":
            await query.edit_message_text("⏳ انتشار این پست هم‌اکنون توسط فرایند دیگری در حال انجام است.", reply_markup=InlineKeyboardMarkup([[btn("⬅️ منوی اصلی", "m:home")]]))
            return True
        channel_ids = get_post_channel_ids(post_id)
        await notify_channel_owners(context.bot, channel_ids,
            f"🔔 پست <code>#{post_id}</code> توسط تأییدکننده <code>{uid}</code> بررسی شد. وضعیت: <b>{html.escape(str(res.get('status', 'unknown')))}</b>.",
            exclude_user_id=uid)
        if author_id:
            try:
                notice = (f"🎉 پست شما (#{post_id}) تأیید و منتشر شد." if res.get("ok") else f"⚠️ پست شما (#{post_id}) تأیید شد اما انتشار کامل نشد؛ وضعیت: {res.get('status')}.")
                await context.bot.send_message(chat_id=author_id, text=notice, parse_mode=ParseMode.HTML)
            except Exception:
                pass
        log_audit(uid, "post_approved", f"بررسی پست #{post_id} | نتیجه {res.get('status')}", str(post_id))
        await query.edit_message_text(
            (f"✅ <b>پست #{post_id} منتشر شد.</b>" if res.get("ok") else f"⚠️ <b>پست #{post_id} بررسی شد اما انتشار کامل نشد.</b>\nوضعیت: {html.escape(str(res.get('status', 'unknown')))}"),
            parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup([[btn("📰 مشاهده در آرشیو", f"arc:view:{post_id}")], [btn("⬅️ منوی اصلی", "m:home")]])
        )
        return True
    if data.startswith("appr:rej_ask:"):
        post_id = int(data.split(":")[2])
        with db_session() as con:
            p = con.execute("SELECT status FROM posts WHERE id=?", (post_id,)).fetchone()
        if not p or p["status"] != "pending_approval":
            await query.answer("این پست دیگر در انتظار بررسی نیست.", show_alert=True)
            return True
        set_user_state(uid, "appr_wait_reject_reason", {"post_id": post_id}, query.message.message_id)
        await query.edit_message_text(
            f"🚫 <b>رد پست #{post_id}</b>\n\n"
            "لطفاً دلیل رد کردن این پست را ارسال کنید تا به نویسنده اطلاع داده شود:",
            parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup([[btn("⬅️ انصراف", "m:home")]])
        )
        return True
    if data.startswith("ch:stats:"):
        cid = int(data.split(":")[2])
        with db_session() as con:
            ch = con.execute("SELECT title, member_count, created_at FROM channels WHERE id=?", (cid,)).fetchone()
            total = con.execute("SELECT COUNT(*) FROM post_targets WHERE channel_id=? AND status='published'", (cid,)).fetchone()[0]
            scheduled = con.execute("SELECT COUNT(*) FROM post_targets WHERE channel_id=? AND status='scheduled'", (cid,)).fetchone()[0]
            writers = con.execute("SELECT COUNT(*) FROM channel_memberships WHERE channel_id=? AND role='writer' AND is_active=1", (cid,)).fetchone()[0]
            admins = con.execute("SELECT COUNT(*) FROM channel_memberships WHERE channel_id=? AND role='admin' AND is_active=1", (cid,)).fetchone()[0]
        if not ch:
            await query.answer("کانال پیدا نشد.", show_alert=True)
            return True
        text = (f"📊 <b>آمار کانال «{html.escape(ch['title'])}»</b>\n━━━━━━━━━━━━━━━━━━━━\n"
                f"👥 اعضای آخرین بررسی: {to_persian_numbers(ch['member_count'])}\n"
                f"✅ پست‌های منتشرشده: {to_persian_numbers(total)}\n"
                f"⏰ پست‌های زمان‌بندی‌شده: {to_persian_numbers(scheduled)}\n"
                f"🛡 ادمین‌های ربات: {to_persian_numbers(admins)}\n"
                f"✍️ نویسندگان فعال: {to_persian_numbers(writers)}")
        await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup([[btn("⬅️ بازگشت", f"ch:view:{cid}")]]))
        return True
    if data.startswith("req:list:"):
        cid = int(data.split(":")[2])
        with db_session() as con:
            ch = con.execute("SELECT title FROM channels WHERE id=?", (cid,)).fetchone()
            rows = con.execute("""SELECT wr.id, wr.user_id, wr.note, wr.created_at, u.first_name, u.username
                FROM writer_requests wr LEFT JOIN bot_users u ON u.user_id=wr.user_id
                WHERE wr.channel_id=? AND wr.status='pending' ORDER BY wr.id DESC LIMIT 20""", (cid,)).fetchall()
            settings = con.execute("SELECT delegate_writer_approvals FROM channel_settings WHERE channel_id=?", (cid,)).fetchone()
            admin_rows = con.execute("""SELECT ar.id, ar.user_id, ar.note, u.first_name FROM admin_requests ar
                LEFT JOIN bot_users u ON u.user_id=ar.user_id WHERE ar.channel_id=? AND ar.status='pending' ORDER BY ar.id DESC LIMIT 20""", (cid,)).fetchall() if is_channel_owner(uid, cid) else []
        lines = [f"📩 <b>درخواست‌های دسترسی «{html.escape(ch['title'] if ch else str(cid))}»</b>", "━━━━━━━━━━━━━━━━━━━━"]
        kb = []
        for r in rows:
            nm = r["first_name"] or str(r["user_id"])
            lines.append(f"• {html.escape(nm)} (<code>{r['user_id']}</code>)\n  {html.escape((r['note'] or '')[:120])}")
            kb.append([btn(f"✅ تأیید {nm}", f"wreq:appr:{r['id']}"), btn("❌ رد", f"wreq:rej:{r['id']}")])
        for ar in admin_rows:
            nm = ar["first_name"] or str(ar["user_id"])
            lines.append(f"🛡 درخواست ادمینی: {html.escape(nm)} (<code>{ar['user_id']}</code>)\n{html.escape((ar['note'] or '')[:100])}")
            kb.append([btn(f"✅ تأیید ادمینی {nm}", f"areq:appr:{ar['id']}"), btn("❌ رد", f"areq:rej:{ar['id']}")])
        if not rows and not admin_rows:
            lines.append("درخواست در انتظار بررسی وجود ندارد.")
        if is_channel_owner(uid, cid):
            delegated = bool(settings and settings["delegate_writer_approvals"])
            kb.append([btn(("🟢 واگذاری بررسی به ادمین‌های مجاز" if not delegated else "🔴 لغو واگذاری بررسی به ادمین‌ها"), f"req:delegate_toggle:{cid}")])
        kb.append([btn("⬅️ بازگشت به کانال", f"ch:view:{cid}")])
        await query.edit_message_text("\n".join(lines), parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup(kb))
        return True
    if data.startswith("req:delegate_toggle:"):
        cid = int(data.split(":")[2])
        if not is_channel_owner(uid, cid):
            await query.answer("فقط مالک اصلی می‌تواند واگذاری را تغییر دهد.", show_alert=True)
            return True
        with db_session() as con:
            row = con.execute("SELECT delegate_writer_approvals FROM channel_settings WHERE channel_id=?", (cid,)).fetchone()
            new_value = 0 if row and row["delegate_writer_approvals"] else 1
            con.execute("UPDATE channel_settings SET delegate_writer_approvals=?, updated_at=? WHERE channel_id=?", (new_value, now_utc_str(), cid))
        await query.answer("واگذاری بررسی درخواست‌ها به‌روزرسانی شد.", show_alert=True)
        await query.edit_message_text(
            "✅ تنظیم واگذاری بررسی درخواست‌های نویسندگی ذخیره شد. مالک اصلی همچنان از تمام درخواست‌ها و تصمیم‌های ادمین مطلع می‌شود.",
            reply_markup=InlineKeyboardMarkup([[btn("📩 بازگشت به درخواست‌های کانال", f"req:list:{cid}")], [btn("⬅️ پنل کانال", f"ch:view:{cid}")]])
        )
        return True
    return False


async def _handle_callback_section_14(update, context, query, uid: int, data: str, role: str, user) -> bool:
    """Isolated callback section: ۱۴. مدیریت مدیران، نویسندگان و ماتریس دسترسی‌ها (Permissions Hub)."""
    # -------------------------------------------------------------
    # ۱۴. مدیریت مدیران، نویسندگان و ماتریس دسترسی‌ها (Permissions Hub)
    # -------------------------------------------------------------
    if data == "adm:channels":
        with db_session() as con:
            if is_super_owner(uid):
                chans = con.execute("SELECT id, title FROM channels WHERE is_active=1").fetchall()
            else:
                chans = con.execute("""SELECT DISTINCT c.id, c.title FROM channels c
                    LEFT JOIN channel_memberships cm ON cm.channel_id=c.id AND cm.user_id=? AND cm.is_active=1 AND cm.role IN ('admin','writer')
                    WHERE c.owner_id=? OR cm.user_id=?""", (uid, uid, uid)).fetchall()
        chans = [c for c in chans if is_channel_owner(uid, int(c["id"])) or can_manage_channel_members(uid, int(c["id"]))]

        if not chans:
            await query.edit_message_text(
                "👥 <b>شما مالک هیچ کانال فعالی برای مدیریت اعضا نیستید.</b>",
                reply_markup=InlineKeyboardMarkup([[btn("⬅️ بازگشت", "m:home")]])
            )
            return True
        kb = [[btn(f"👥 اعضای {c['title']}", f"adm:list:{c['id']}")] for c in chans]
        kb.append([btn("⬅️ بازگشت به منوی اصلی", "m:home")])
        await query.edit_message_text(
            "👥 <b>انتخاب کانال جهت مدیریت اعضا، ادمین‌ها و نویسندگان:</b>",
            parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup(kb),
        )
        return True
    if data.startswith("adm:list:"):
        cid = int(data.split(":")[2])
        with db_session() as con:
            ch = con.execute("SELECT title, owner_id FROM channels WHERE id=?", (cid,)).fetchone()
            members = con.execute("""
                SELECT cm.*, u.first_name, u.username
                FROM channel_memberships cm
                LEFT JOIN bot_users u ON u.user_id = cm.user_id
                WHERE cm.channel_id=? AND cm.is_active=1
            """, (cid,)).fetchall()

        if not ch:
            return True
        lines = [
            f"👥 <b>مدیران و نویسندگان کانال «{html.escape(ch['title'])}»</b>",
            "━━━━━━━━━━━━━━━━━━━━",
            f"👑 <b>مالک کانال:</b> <code>{ch['owner_id']}</code>",
            "",
            "<b>لیست همکاران فعال:</b>",
        ]
        kb = []
        for m in members:
            u_name = m["first_name"] or str(m["user_id"])
            role_badge = "🛡 ادمین" if m["role"] == "admin" else ("✍️ نویسنده" if m["role"] == "writer" else "👑 مالک")
            lines.append(f"• <b>{html.escape(u_name)}</b> (<code>{m['user_id']}</code>) — {role_badge}")
            if m["role"] != "owner" and (is_super_owner(uid) or ch["owner_id"] == uid):
                kb.append([btn(f"⚙️ تنظیم دسترسی {u_name}", f"adm:edit_perms:{cid}:{m['user_id']}")])

        kb.append([btn("➕ افزودن ادمین یا نویسنده جدید", f"adm:add_ask:{cid}")])
        kb.append([btn("⬅️ بازگشت به پنل کانال", f"ch:view:{cid}")])

        await query.edit_message_text("\n".join(lines), parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup(kb))
        return True
    if data.startswith("adm:add_ask:"):
        cid = int(data.split(":")[2])
        set_user_state(uid, "adm_wait_add_input", {"channel_id": cid}, query.message.message_id)
        await query.edit_message_text(
            "➕ <b>افزودن همکار به پنل مدیریت ربات</b>\n\n"
            "لطفاً شناسه عددی کاربر را همراه با نقش داخلی ارسال کنید:\n<code>123456789 | admin</code> یا <code>123456789 | writer</code>\nهمچنین می‌توانید یک پیام قابل شناسایی از همان کاربر را فوروارد کنید و نقش را پس از علامت | بنویسید.\nکاربر باید قبلاً ربات را Start کرده و عضو کانال باشد. این نقش، دسترسی داخل ربات است و به‌تنهایی ادمین تلگرام ایجاد نمی‌کند.",
            parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup([[btn("⬅️ انصراف", f"adm:list:{cid}")]])
        )
        return True
    if data.startswith("adm:edit_perms:"):
        parts = data.split(":")
        cid = int(parts[2])
        target_uid = int(parts[3])

        with db_session() as con:
            mem = con.execute("SELECT * FROM channel_memberships WHERE channel_id=? AND user_id=?", (cid, target_uid)).fetchone()
            u = con.execute("SELECT first_name, username FROM bot_users WHERE user_id=?", (target_uid)).fetchone()

        if not mem:
            await query.answer("عضو یافت نشد.", show_alert=True)
            return True
        perms = json.loads(mem["permissions_json"] or "{}")
        u_name = u["first_name"] if u else str(target_uid)

        if mem["role"] == "writer":
            writer_keys = [
                ("can_compose", "ساخت و ارسال محتوا"),
                ("can_edit_own", "ویرایش پست‌های خودش"),
                ("can_delete_own", "حذف پست‌های خودش"),
                ("can_submit_for_approval", "ارسال پست برای تأیید مالک"),
                ("can_publish", "انتشار مستقیم با اجازه مالک"),
                ("can_schedule", "زمان‌بندی با اجازه مالک"),
            ]
            text = (
                f"⚙️ <b>مجوزهای نویسنده {html.escape(u_name)}</b>\n"
                "━━━━━━━━━━━━━━━━━━━━\n"
                "این نقش فقط در محدوده کانال‌های مجاز کار می‌کند؛ تنظیمات امنیتی، واترمارک و آمار رشد در اختیار نویسنده قرار نمی‌گیرد."
            )
            kb = [[btn(f"{'✅' if perms.get(key, DEFAULT_WRITER_PERMISSIONS.get(key, False)) else '❌'} {label}", f"adm:tog_perm:{cid}:{target_uid}:{key}")] for key, label in writer_keys]
        else:
            admin_keys = [
                ("can_compose", "ساخت محتوا و پیش‌نویس"),
                ("can_publish_own", "انتشار مستقیم پست‌های خودش"),
                ("can_edit_own", "ویرایش پست‌های خودش"),
                ("can_delete_own", "حذف پست‌های خودش"),
                ("can_publish", "انتشار مستقیم تمام پست‌های کانال"),
                ("can_schedule", "زمان‌بندی پست‌های کانال"),
                ("can_edit_posts", "ویرایش تمام پست‌های کانال"),
                ("can_delete_posts", "حذف تمام پست‌های کانال"),
                ("can_pin_posts", "سنجاق کردن پست‌ها"),
                ("can_manage_writers", "مدیریت نویسندگان"),
                ("can_manage_admins", "مدیریت ادمین‌ها"),
                ("can_view_stats", "مشاهده آمار کانال"),
                ("can_manage_settings", "مدیریت تنظیمات عمومی"),
                ("can_manage_security", "مدیریت گارد امنیتی و ضداسپم"),
                ("can_purge_posts", "پاکسازی انبوه پیام‌ها"),
            ]
            text = (
                f"⚙️ <b>ماتریس مجوزهای ادمین {html.escape(u_name)}</b>\n"
                "━━━━━━━━━━━━━━━━━━━━\n"
                "مالک می‌تواند هر مجوز عملیاتی را مستقل فعال یا غیرفعال کند. گارد امنیتی و واترمارک همچنان فقط در اختیار مالک اصلی است."
            )
            kb = [[btn(f"{'✅' if perms.get(key, DEFAULT_ADMIN_PERMISSIONS.get(key, False)) else '❌'} {label}", f"adm:tog_perm:{cid}:{target_uid}:{key}")] for key, label in admin_keys]
        kb.extend([
            [btn("🗑 حذف کامل دسترسی از کانال", f"adm:remove:{cid}:{target_uid}")],
            [btn("⬅️ بازگشت به لیست اعضا", f"adm:list:{cid}")],
        ])
        await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup(kb))
        return True
    if data.startswith("adm:tog_perm:"):
        parts = data.split(":")
        cid = int(parts[2])
        target_uid = int(parts[3])
        perm_key = parts[4]

        with db_session() as con:
            mem = con.execute("SELECT role, permissions_json FROM channel_memberships WHERE channel_id=? AND user_id=?", (cid, target_uid)).fetchone()
            if mem:
                allowed_keys = set(DEFAULT_ADMIN_PERMISSIONS if mem["role"] == "admin" else DEFAULT_WRITER_PERMISSIONS if mem["role"] == "writer" else ())
                if perm_key not in allowed_keys:
                    await query.answer("این مجوز برای نقش فعلی تعریف نشده است.", show_alert=True)
                    return True
                try:
                    perms = json.loads(mem["permissions_json"] or "{}")
                except Exception:
                    perms = {}
                cur_v = bool(perms.get(perm_key, (DEFAULT_ADMIN_PERMISSIONS if mem["role"] == "admin" else DEFAULT_WRITER_PERMISSIONS).get(perm_key, False)))
                perms[perm_key] = not cur_v
                con.execute("UPDATE channel_memberships SET permissions_json=?, updated_at=? WHERE channel_id=? AND user_id=?", (json.dumps(perms), now_utc_str(), cid, target_uid))

        await query.answer("مجوز به‌روزرسانی شد.")
        query.data = f"adm:edit_perms:{cid}:{target_uid}"
        await callback_router(update, context)
        return True
    if data.startswith("adm:remove:"):
        parts = data.split(":")
        cid = int(parts[2])
        target_uid = int(parts[3])
        with db_session() as con:
            con.execute("DELETE FROM channel_memberships WHERE channel_id=? AND user_id=?", (cid, target_uid))
        await query.answer("دسترسی کاربر از کانال حذف گردید.", show_alert=True)
        query.data = f"adm:list:{cid}"
        await callback_router(update, context)
        return True
    return False


async def _handle_callback_section_15(update, context, query, uid: int, data: str, role: str, user) -> bool:
    """Isolated callback section: ۱۵. پنل مالک عالی سراسری (Super Owner Hub)."""
    # -------------------------------------------------------------
    # ۱۵. پنل مالک عالی سراسری (Super Owner Hub)
    # -------------------------------------------------------------
    if data == "sowner:menu":
        if not is_super_owner(uid):
            await query.answer("⛔️ این بخش منحصراً در اختیار مالک عالی سامانه است.", show_alert=True)
            return True
        text = (
            "👑 <b>پنل مدیریت عالی سراسری سامانه (Super Owner Dashboard)</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "مدیریت کلان کاربران، کانال‌ها، پیام‌رسانی همگانی و تنظیمات زیرساختی سامانه:"
        )
        kb = InlineKeyboardMarkup([
            [btn("📊 آمار جامع کل سامانه", "sowner:stats"), btn("📢 مدیریت تمام کانال‌ها", "sowner:channels:0")],
            [btn("👥 مدیریت کاربران سیستم", "sowner:users:0"), btn("📢 ارسال پیام همگانی (Broadcast)", "bc:menu")],
            [btn("🔒 عضویت اجباری سراسری", "gfjoin:menu"), btn("🗄 پشتیبان‌گیری و بازیابی", "bkp:menu")],
            [btn("🧰 ممیزی و وضعیت سیستم", "diag:menu"), btn("⬅️ منوی اصلی", "m:home")],
        ])
        await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=kb)
        return True
    if data == "sowner:stats":
        if not is_super_owner(uid):
            return True
        with db_session() as con:
            u_cnt = con.execute("SELECT COUNT(*) FROM bot_users").fetchone()[0]
            c_cnt = con.execute("SELECT COUNT(*) FROM channels").fetchone()[0]
            p_cnt = con.execute("SELECT COUNT(*) FROM posts").fetchone()[0]
            m_cnt = con.execute("SELECT COUNT(*) FROM channel_memberships").fetchone()[0]
            inc_cnt = con.execute("SELECT COUNT(*) FROM security_incidents").fetchone()[0]

        text = (
            "📊 <b>آمار کلان و سازمانی سامانه</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            f"👤 <b>کل کاربران دیتابیس:</b> {to_persian_numbers(u_cnt)}\n"
            f"📢 <b>کل کانال‌های ثبت‌شده:</b> {to_persian_numbers(c_cnt)}\n"
            f"📝 <b>مجموع پست‌های ثبت‌شده:</b> {to_persian_numbers(p_cnt)}\n"
            f"🛡 <b>کل روابط عضویت و نقش‌ها:</b> {to_persian_numbers(m_cnt)}\n"
            f"🚨 <b>تعداد رخدادهای امنیتی پایش‌شده:</b> {to_persian_numbers(inc_cnt)}"
        )
        await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup([[btn("⬅️ بازگشت", "sowner:menu")]]))
        return True
    if data.startswith("sowner:users:"):
        page = int(data.split(":")[2])
        offset = page * 10
        with db_session() as con:
            users = con.execute("SELECT user_id, username, first_name, role, first_seen FROM bot_users ORDER BY first_seen DESC LIMIT 10 OFFSET ?", (offset,)).fetchall()
            total_u = con.execute("SELECT COUNT(*) FROM bot_users").fetchone()[0]

        lines = [f"👥 <b>لیست کاربران سامانه (صفحه {page+1} از {(total_u//10)+1}):</b>", "━━━━━━━━━━━━━━━━━━━━"]
        for u in users:
            name = u["first_name"] or "بی‌نام"
            lines.append(f"• <b>{html.escape(name)}</b> (<code>{u['user_id']}</code>) — @{u['username'] or '—'} [{u['role']}]")

        kb = []
        nav = []
        if page > 0:
            nav.append(btn("◀️ صفحه قبل", f"sowner:users:{page-1}"))
        if offset + 10 < total_u:
            nav.append(btn("صفحه بعد ▶️", f"sowner:users:{page+1}"))
        if nav:
            kb.append(nav)
        kb.append([btn("⬅️ بازگشت به پنل سوپر اونر", "sowner:menu")])

        await query.edit_message_text("\n".join(lines), parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup(kb))
        return True
    if data.startswith("sowner:channels:"):
        with db_session() as con:
            chans = con.execute("SELECT id, title, chat_id, owner_id, member_count, is_active FROM channels ORDER BY id DESC").fetchall()

        lines = ["📢 <b>تمام کانال‌های متصل در کل سامانه:</b>", "━━━━━━━━━━━━━━━━━━━━"]
        kb = []
        for ch in chans:
            st = "🟢" if ch["is_active"] else "🔴"
            lines.append(f"• {st} <b>{html.escape(ch['title'])}</b> | اعضا: {to_persian_numbers(ch['member_count'])} | مالک: <code>{ch['owner_id']}</code>")
            kb.append([btn(f"مدیریت {ch['title']}", f"ch:view:{ch['id']}")])
        kb.append([btn("⬅️ بازگشت به پنل سوپر اونر", "sowner:menu")])

        await query.edit_message_text("\n".join(lines), parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup(kb))
        return True
    return False


async def _handle_callback_section_16(update, context, query, uid: int, data: str, role: str, user) -> bool:
    """Isolated callback section: ۱۶. موتور ارسال پیام سراسری (Broadcast Engine)."""
    # -------------------------------------------------------------
    # ۱۶. موتور ارسال پیام سراسری (Broadcast Engine)
    # -------------------------------------------------------------
    if data == "bc:menu":
        if not is_super_owner(uid):
            return True
        text = (
            "📢 <b>سامانه پیام‌رسانی سراسری و همگانی (Broadcast)</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "لطفاً گروه مخاطبان هدف پیام را مشخص فرمایید:"
        )
        kb = InlineKeyboardMarkup([
            [btn("👥 تمام کاربران ثبت‌شده", "bc:target:all")],
            [btn("👤 فقط کاربران مهمان", "bc:target:guests"), btn("✍️ فقط نویسندگان کانال‌ها", "bc:target:writers")],
            [btn("🛡 فقط ادمین‌های کانال‌ها", "bc:target:admins"), btn("👑 فقط مالکان کانال‌ها", "bc:target:owners")],
            [btn("⬅️ بازگشت به پنل سوپر اونر", "sowner:menu")],
        ])
        await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=kb)
        return True
    if data.startswith("bc:target:"):
        target_group = data.split(":")[2]
        set_user_state(uid, "bc_wait_content", {"target_group": target_group}, query.message.message_id)
        group_fa = {"all": "تمام کاربران", "guests": "مهمانان", "writers": "نویسندگان", "admins": "ادمین‌ها", "owners": "مالکان"}.get(target_group, target_group)
        await query.edit_message_text(
            f"📢 <b>ارسال پیام به گروه: {group_fa}</b>\n\n"
            "لطفاً متن پیام، تصویر یا ویدیوی موردنظر را ارسال فرمایید تا پیش‌نمایش و تاییدیه ارسال ایجاد شود:",
            parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup([[btn("⬅️ انصراف", "bc:menu")]])
        )
        return True
    if data.startswith("bc:confirm:"):
        camp_id = int(data.split(":")[2])
        # شروع ارسال در پس‌زمینه
        asyncio.create_task(execute_global_broadcast(context.bot, camp_id, uid))
        await query.edit_message_text(
            f"🚀 <b>ارسال پیام سراسری #{camp_id} آغاز گردید!</b>\n\n"
            "ربات در پس‌زمینه پیام را با رعایت دقیق سقف Rate Limit تلگرام ارسال خواهد کرد و پس از پایان، گزارش نهایی به شما تحویل داده می‌شود.",
            parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup([[btn("⬅️ بازگشت به منوی اصلی", "m:home")]]),
        )
        return True
    if data.startswith("bc:cancel:"):
        camp_id = int(data.split(":")[2])
        with db_session() as con:
            con.execute("UPDATE broadcast_campaigns SET status='cancelled' WHERE id=?", (camp_id,))
        await query.answer("کمپین لغو شد.")
        await query.edit_message_text("❌ ارسال پیام سراسری لغو گردید.", reply_markup=InlineKeyboardMarkup([[btn("⬅️ بازگشت", "bc:menu")]]))
        return True
    return False


async def _handle_callback_section_17(update, context, query, uid: int, data: str, role: str, user) -> bool:
    """Isolated callback section: ۱۷. عضویت اجباری سراسری (Global Forced Join)."""
    # -------------------------------------------------------------
    # ۱۷. عضویت اجباری سراسری (Global Forced Join)
    # -------------------------------------------------------------
    if data == "gfjoin:menu":
        if not is_super_owner(uid):
            return True
        with db_session() as con:
            channels = con.execute("SELECT * FROM global_forced_join WHERE is_active=1").fetchall()

        lines = ["🔒 <b>کانال‌های عضویت اجباری سراسری:</b>", "━━━━━━━━━━━━━━━━━━━━"]
        kb = []
        if channels:
            for ch in channels:
                lines.append(f"• <b>{html.escape(ch['title'])}</b> (<code>{ch['chat_id']}</code>)")
                kb.append([btn(f"🗑 حذف {ch['title']}", f"gfjoin:del:{ch['id']}")])
        else:
            lines.append("<i>در حال حاضر هیچ کانال اجباری فعالی وجود ندارد.</i>")

        kb.append([btn("➕ افزودن کانال اجباری جدید", "gfjoin:add")])
        kb.append([btn("⬅️ بازگشت به پنل سوپر اونر", "sowner:menu")])

        await query.edit_message_text("\n".join(lines), parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup(kb))
        return True
    if data == "gfjoin:add":
        set_user_state(uid, "gfjoin_wait_info", {}, query.message.message_id)
        await query.edit_message_text(
            "➕ <b>افزودن کانال به عضویت اجباری سراسری</b>\n\n"
            "لطفاً عنوان کانال، آیدی عددی و لینک جوین را با علامت | بفرستید:\n"
            "مثال:\n<code>کانال اخبار | -1001234567890 | https://t.me/mychannel</code>",
            parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup([[btn("⬅️ انصراف", "gfjoin:menu")]])
        )
        return True
    if data.startswith("gfjoin:del:"):
        ch_id = int(data.split(":")[2])
        with db_session() as con:
            con.execute("DELETE FROM global_forced_join WHERE id=?", (ch_id,))
        await query.answer("کانال اجباری حذف شد.")
        query.data = "gfjoin:menu"
        await callback_router(update, context)
        return True
    return False


async def _handle_callback_section_18(update, context, query, uid: int, data: str, role: str, user) -> bool:
    """Isolated callback section: ۱۸. بخش پشتیبان‌گیری و بازیابی (Backup Hub)."""
    # -------------------------------------------------------------
    # ۱۸. بخش پشتیبان‌گیری و بازیابی (Backup Hub)
    # -------------------------------------------------------------
    if data == "bkp:menu":
        with db_session() as con:
            backups = con.execute("SELECT filename, size_bytes, created_at FROM backups ORDER BY id DESC LIMIT 5").fetchall()

        lines = [
            "🗄 <b>سیستم پشتیبان‌گیری آنلاین و بازیابی پایگاه داده</b>",
            "━━━━━━━━━━━━━━━━━━━━",
            f"📁 <b>مسیر ذخیره بکاپ‌ها:</b> <code>{BACKUP_DIR}</code>",
            f"📦 <b>دیتابیس فعال:</b> <code>channel_manager_pro.db</code>",
            "",
            "<b>آخرین نسخه‌های پشتیبان موجود:</b>",
        ]
        kb = []
        if backups:
            for b in backups:
                sz_kb = b["size_bytes"] // 1024
                lines.append(f"• <code>{b['filename']}</code> ({to_persian_numbers(sz_kb)} KB)")
                kb.append([btn(f"📥 دریافت {b['filename'][:20]}...", f"bkp:send:{b['filename']}")])
        else:
            lines.append("<i>هنوز هیچ نسخه پشتیبانی تهیه نشده است.</i>")

        kb.append([btn("💾 تهیه نسخه پشتیبان فوری", "bkp:create_now")])
        if is_super_owner(uid):
            kb.append([btn("📤 آپلود فایل جهت بازیابی (Restore)", "bkp:upload_restore")])
        kb.append([btn("⬅️ بازگشت به منوی اصلی", "m:home")])

        await query.edit_message_text("\n".join(lines), parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup(kb))
        return True
    if data == "bkp:create_now":
        await query.edit_message_text("⏳ در حال تهیه نسخه پشتیبان زنده با مکانیزم آنلاین SQLite...")
        info = create_online_backup(uid)
        await query.edit_message_text(
            f"✅ <b>پشتیبان‌گیری با موفقیت به پایان رسید!</b>\n\n"
            f"نام فایل: <code>{info['filename']}</code>\n"
            f"حجم: {to_persian_numbers(info['size_bytes'] // 1024)} کیلوبایت",
            parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup([
                [btn("📥 دریافت فایل بکاپ در چت", f"bkp:send:{info['filename']}")],
                [btn("⬅️ بازگشت به منوی پشتیبان‌گیری", "bkp:menu")],
            ])
        )
        return True
    if data.startswith("bkp:send:"):
        fname = data.split(":", 2)[2]
        fpath = os.path.join(BACKUP_DIR, fname)
        if os.path.exists(fpath):
            await query.answer("در حال ارسال فایل...")
            with open(fpath, "rb") as f:
                await context.bot.send_document(chat_id=uid, document=f, caption=f"🗄 نسخه پشتیبان پایگاه داده: {fname}")
        else:
            await query.answer("فایل بکاپ در دیسک یافت نشد.", show_alert=True)
        return True
    if data == "bkp:upload_restore":
        if not is_super_owner(uid):
            return True
        set_user_state(uid, "bkp_wait_upload", {}, query.message.message_id)
        text = (
            "⚠️ <b>هشدار مهم بازیابی پایگاه داده (Restore)</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "لطفاً فایل پشتیبان با پسوند <code>.db</code> را به صورت <b>فایل (Document)</b> در همین چت ارسال نمایید.\n\n"
            "🛡 <i>سیستم پیش از بازیابی، یک نسخه بکاپ اضطراری از دیتابیس فعلی ذخیره خواهد کرد.</i>"
        )
        await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup([[btn("⬅️ انصراف", "bkp:menu")]]))
        return True
    return False


async def _handle_callback_section_19(update, context, query, uid: int, data: str, role: str, user) -> bool:
    """Isolated callback section: ۱۹. آرشیو و مدیریت از راه دور (Archive & Remote Management)."""
    # -------------------------------------------------------------
    # ۱۹. آرشیو و مدیریت از راه دور (Archive & Remote Management)
    # -------------------------------------------------------------
    if data.startswith("arc:list:"):
        page = max(0, int(data.split(":")[2]))
        offset = page * 8
        with db_session() as con:
            if is_super_owner(uid):
                posts = con.execute("SELECT DISTINCT p.id, p.content_type, p.text_content, p.status, p.published_at FROM posts p WHERE p.status='published' ORDER BY p.id DESC LIMIT 8 OFFSET ?", (offset,)).fetchall()
                total_posts = con.execute("SELECT COUNT(*) FROM posts WHERE status='published'").fetchone()[0]
            else:
                rows = con.execute("""SELECT DISTINCT p.id, p.content_type, p.text_content, p.status, p.published_at
                    FROM posts p JOIN post_targets pt ON pt.post_id=p.id
                    LEFT JOIN channel_memberships cm ON cm.channel_id=pt.channel_id AND cm.user_id=? AND cm.is_active=1 AND cm.role IN ('admin','writer')
                    JOIN channels c ON c.id=pt.channel_id
                    WHERE p.status='published' AND (p.author_id=? OR c.owner_id=? OR cm.user_id=?)
                    ORDER BY p.id DESC""", (uid, uid, uid, uid)).fetchall()
                posts = [r for r in rows if can_access_post(uid, int(r["id"]), "view")][offset:offset+8]
                total_posts = len([r for r in rows if can_access_post(uid, int(r["id"]), "view")])

        if not posts:
            await query.edit_message_text("📰 <b>آرشیو پست‌های منتشرشده خالی است.</b>", reply_markup=InlineKeyboardMarkup([[btn("⬅️ منوی اصلی", "m:home")]]))
            return True
        kb = []
        for post in posts:
            snip = (post["text_content"] or CONTENT_TYPE_LABELS.get(post["content_type"], "پست"))[:28]
            kb.append([btn(f"#{post['id']} | {snip}", f"arc:view:{post['id']}")])
        nav = []
        if page > 0:
            nav.append(btn("◀️ صفحه قبل", f"arc:list:{page-1}"))
        if offset + 8 < total_posts:
            nav.append(btn("صفحه بعد ▶️", f"arc:list:{page+1}"))
        if nav:
            kb.append(nav)
        kb.append([btn("⬅️ بازگشت به منوی اصلی", "m:home")])
        await query.edit_message_text(f"📰 <b>آرشیو پست‌های منتشرشده (صفحه {page+1}):</b>", parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup(kb))
        return True
    if data.startswith("arc:view:"):
        post_id = int(data.split(":")[2])
        with db_session() as con:
            p = con.execute("SELECT * FROM posts WHERE id=?", (post_id,)).fetchone()
            remotes = con.execute("""
                SELECT rm.id, rm.message_id, rm.channel_chat_id, c.title
                FROM remote_message_map rm
                JOIN channels c ON c.chat_id = rm.channel_chat_id
                WHERE rm.post_id=?
            """, (post_id,)).fetchall()

        if not p:
            await query.answer("پست یافت نشد.", show_alert=True)
            return True
        ch_list = [f"• {html.escape(r['title'])} (پیام #{r['message_id']})" for r in remotes] if remotes else ["<i>اطلاعات ریموت ثبت نشده</i>"]
        text = (
            f"📰 <b>مشخصات و مدیریت از راه دور پست #{post_id}</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            f"📂 <b>نوع محتوا:</b> {CONTENT_TYPE_LABELS.get(p['content_type'], p['content_type'])}\n"
            f"🕒 <b>تاریخ انتشار:</b> {utc_to_local_str(p['published_at'])}\n"
            f"👤 <b>نویسنده:</b> <code>{p['author_id']}</code>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "<b>پیام‌های منتشرشده در کانال‌ها:</b>\n" + "\n".join(ch_list) + "\n\n"
            f"📝 <b>متن:</b>\n<i>{html.escape((p['text_content'] or '')[:200])}</i>"
        )
        kb = [
            [btn("🗑 حذف پیام از راه دور از کانال‌ها", f"arc:rem_del:{post_id}")],
            [btn("📋 کپی به عنوان پیش‌نویس جدید", f"arc:duplicate:{post_id}")],
            [btn("⬅️ بازگشت به آرشیو", "arc:list:0")],
        ]
        await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup(kb))
        return True
    if data.startswith("arc:rem_del:"):
        post_id = int(data.split(":")[2])
        with db_session() as con:
            remotes = con.execute("SELECT channel_chat_id, message_id FROM remote_message_map WHERE post_id=?", (post_id,)).fetchall()

        deleted = 0
        for r in remotes:
            try:
                await context.bot.delete_message(chat_id=r["channel_chat_id"], message_id=r["message_id"])
                deleted += 1
            except Exception:
                pass

        with db_session() as con:
            con.execute("DELETE FROM remote_message_map WHERE post_id=?", (post_id,))
            con.execute("UPDATE posts SET status='cancelled', updated_at=? WHERE id=?", (now_utc_str(), post_id))

        log_audit(uid, "post_delete_remote", f"حذف {deleted} پیام از کانال‌ها برای پست #{post_id}", str(post_id))
        await query.answer(f"✅ تعداد {deleted} پیام از کانال‌ها حذف شد.", show_alert=True)
        query.data = f"arc:view:{post_id}"
        await callback_router(update, context)
        return True
    if data.startswith("arc:duplicate:"):
        post_id = int(data.split(":")[2])
        with db_session() as con:
            p = con.execute("SELECT * FROM posts WHERE id=?", (post_id,)).fetchone()
            media = con.execute("SELECT * FROM post_media WHERE post_id=?", (post_id,)).fetchall()
            buttons = con.execute("SELECT * FROM post_buttons WHERE post_id=?", (post_id,)).fetchall()
            channels = con.execute("SELECT channel_id FROM post_targets WHERE post_id=?", (post_id,)).fetchall()

            cur = con.execute("""
                INSERT INTO posts(author_id, title, content_type, text_content, caption_position, has_spoiler, auto_pin, status, created_at, updated_at)
                VALUES(?, ?, ?, ?, ?, ?, ?, 'draft', ?, ?)
            """, (uid, p["title"], p["content_type"], p["text_content"], p["caption_position"], p["has_spoiler"], p["auto_pin"], now_utc_str(), now_utc_str()))
            new_id = cur.lastrowid

            for m in media:
                con.execute("INSERT INTO post_media(post_id, media_type, file_id, sequence_order) VALUES(?, ?, ?, ?)", (new_id, m["media_type"], m["file_id"], m["sequence_order"]))
            for b in buttons:
                con.execute("INSERT INTO post_buttons(post_id, button_type, text, target_value, row_index, col_index) VALUES(?, ?, ?, ?, ?, ?)", (new_id, b["button_type"], b["text"], b["target_value"], b["row_index"], b["col_index"]))
            for c in channels:
                con.execute("INSERT INTO post_targets(post_id, channel_id, status) VALUES(?, ?, 'scheduled')", (new_id, c["channel_id"]))

        await query.answer("پست در یک پیش‌نویس جدید کپی شد.")
        await show_compose_hub(query, new_id, uid)
        return True
    return False


async def _handle_callback_section_20(update, context, query, uid: int, data: str, role: str, user) -> bool:
    """Isolated callback section: ۲۰. عیب‌یابی و وضعیت سیستم (Diagnostics Hub)."""
    # -------------------------------------------------------------
    # ۲۰. عیب‌یابی و وضعیت سیستم (Diagnostics Hub)
    # -------------------------------------------------------------
    if data == "diag:menu":
        with db_session() as con:
            db_sz = os.path.getsize(DB_PATH) if os.path.exists(DB_PATH) else 0
            audit_cnt = con.execute("SELECT COUNT(*) FROM audit_logs").fetchone()[0]

        text = (
            "🧰 <b>عیب‌یابی، ممیزی و وضعیت سیستم</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            f"📦 <b>حجم فایل دیتابیس:</b> {to_persian_numbers(db_sz // 1024)} KB\n"
            f"📋 <b>تعداد لاگ‌های ممیزی (Audit):</b> {to_persian_numbers(audit_cnt)} رکورد\n"
            f"⚙️ <b>وضعیت موتور زمان‌بندی:</b> 🟢 فعال و در حال پردازش\n"
            f"🛡 <b>وضعیت گارد ضداسپم:</b> 🟢 فعال"
        )
        kb = InlineKeyboardMarkup([
            [btn("🧹 بهینه‌سازی دیتابیس (VACUUM)", "diag:vacuum")],
            [btn("📋 مشاهده سوابق ممیزی اخیر", "diag:recent_audits")],
            [btn("⬅️ بازگشت به منوی اصلی", "m:home")],
        ])
        await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=kb)
        return True
    if data == "diag:vacuum":
        with db_session() as con:
            con.execute("VACUUM")
        await query.answer("✅ دیتابیس با موفقیت بهینه‌سازی و فشرده شد.", show_alert=True)
        query.data = "diag:menu"
        await callback_router(update, context)
        return True
    if data == "diag:recent_audits":
        with db_session() as con:
            audits = con.execute("SELECT * FROM audit_logs ORDER BY id DESC LIMIT 8").fetchall()

        lines = ["📋 <b>گزارش ممیزی ۸ عملیات اخیر سیستم:</b>", "━━━━━━━━━━━━━━━━━━━━"]
        for a in audits:
            lines.append(f"• <b>{a['action_type']}</b> توسط <code>{a['actor_id']}</code>\n  شرح: {html.escape(a['details'])}\n  زمان: {utc_to_local_str(a['created_at'])}\n")

        await query.edit_message_text("\n".join(lines), parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup([[btn("⬅️ بازگشت", "diag:menu")]]))
        return True
    return False


async def _handle_callback_section_21(update, context, query, uid: int, data: str, role: str, user) -> bool:
    """Isolated callback section: ۲۱. راهنما و کاتالوگ جامع امکانات (Help & Catalog)."""
    # -------------------------------------------------------------
    # ۲۱. راهنما و کاتالوگ جامع امکانات (Help & Catalog)
    # -------------------------------------------------------------
    if data == "hlp:menu":
        text = (
            f"📚 <b>کاتالوگ و راهنمای جامع Telegram Channel Manager Pro</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            f"نسخه: <b>{BOT_VERSION}</b> | توسعه‌دهنده: <b>@OUNEN</b>\n\n"
            "لطفاً بخش مورد نظر خود را جهت مطالعه راهنما انتخاب نمایید:"
        )
        kb = InlineKeyboardMarkup([
            [btn("👑 راهنمای نقش‌ها و مجوزها", "hlp:roles"), btn("✍️ راهنمای استودیوی ساخت محتوا", "hlp:compose")],
            [btn("⏰ راهنمای زمان‌بندی و انتشار", "hlp:schedule"), btn("🛡 راهنمای گارد امنیتی و ضداسپم", "hlp:security")],
            [btn("ℹ️ درباره سامانه و مشخصات فنی", "hlp:about")],
            [btn("⬅️ بازگشت به منوی اصلی", "m:home")],
        ])
        await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=kb)
        return True
    if data == "hlp:roles":
        text = (
            "👑 <b>راهنمای ساختار نقش‌ها و سیستم چندکاناله</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "• <b>مالک سراسری (Super Owner):</b> بالاترین سطح اختیارات در کل سیستم.\n\n"
            "• <b>مالک کانال (Channel Owner):</b> کنترل کامل کانال متصل‌شده، مدیریت ادمین‌ها و نویسندگان، واتر‌مارک، ضداسپم و تأیید پست‌ها.\n\n"
            "• <b>ادمین کانال (Admin):</b> اختیارات اختصاصی و قابل تنظیم توسط مالک (انتشار، زمان‌بندی، ویرایش، حذف پیام و مدیریت نویسندگان).\n\n"
            "• <b>نویسنده (Writer):</b> تولید پیش‌نویس و ارسال برای تایید مالک بدون نیاز به ادمین شدن در کانال تلگرام.\n\n"
            "• <b>مهمان (Guest):</b> کاربر ورودی بدون دسترسی که می‌تواند درخواست نویسندگی یا اتصال کانال دهد."
        )
        await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup([[btn("⬅️ بازگشت به فهرست راهنما", "hlp:menu")]]))
        return True
    if data == "hlp:compose":
        text = (
            "✍️ <b>راهنمای استودیوی ساخت محتوا و دکمه‌ساز</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "• <b>عدم ثبت پیش‌نویس خالی:</b> تا زمانی که محتوایی نفرستید پیش‌نویسی ایجاد نمی‌شود.\n"
            "• <b>اسپویلر مستقل:</b> امکان فعال‌سازی اسپویلر مجزا برای متن (<tg-spoiler>) و رسانه (عکس/ویدیو).\n"
            "• <b>دکمه‌های شیشه‌ای:</b> پشتیبانی از لینک، لایک زنده زیر پست، پاپ‌آپ و کپی متن.\n"
            "• <b>واترمارک اختصاصی:</b> الحاق خودکار امضا به پست با حفظ کامل لینک‌های داخل متن."
        )
        await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup([[btn("⬅️ بازگشت به فهرست راهنما", "hlp:menu")]]))
        return True
    if data == "hlp:schedule":
        text = (
            "⏰ <b>راهنمای سیستم زمان‌بندی و صف انتشار</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "• پشتیبانی از بازه‌های نسبی: <code>+15m</code> (۱۵ دقیقه بعد) یا <code>+2h</code> (دو ساعت بعد)\n"
            "• پشتیبانی از ساعت امروز یا فردا: <code>21:30</code>\n"
            "• پشتیبانی از تاریخ شمسی کامل: <code>1405/08/26 14:00</code>\n"
            "• موتور پس‌زمینه با عایق‌بندی خطا و جلوگیری از Race Condition"
        )
        await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup([[btn("⬅️ بازگشت به فهرست راهنما", "hlp:menu")]]))
        return True
    if data == "hlp:security":
        text = (
            "🛡 <b>راهنمای گارد امنیتی و ضداسپم</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "• <b>گارد ضداسپم:</b> پایش نرخ ارسال پست‌ها توسط ادمین‌ها در بازه زمانی تعیین‌شده.\n"
            "• <b>گارد ضدتخلف اخراج (Fast-Ban):</b> جلوگیری از اخراج دسته‌جمعی اعضای کانال توسط ادمین متخلف.\n"
            "• <b>پاکسازی فوری (Rogue Admin Purge):</b> حذف ۱-کلیکی تمام پیام‌های ارسالی توسط ادمین خاطی در کانال تلگرام."
        )
        await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup([[btn("⬅️ بازگشت به فهرست راهنما", "hlp:menu")]]))
        return True
    if data == "hlp:about":
        text = (
            f"🌟 <b>سامانه جامع Telegram Channel Manager Pro</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            f"📦 <b>نسخه نرم‌افزار:</b> {BOT_VERSION} (Enterprise Single-File)\n"
            "👨‍💻 <b>توسعه‌دهنده و سازنده سامانه:</b> @OUNEN\n"
            "🔹 <b>پلتفرم:</b> Python 3.11+ | PTB 21.9+ | SQLite WAL\n"
            "🛡 <b>طراحی امنیت:</b> Zero-Trust Architecture\n"
            f"👑 <b>مالک سراسری سیستم:</b> <code>{OWNER_ID}</code>\n\n"
            "این سامانه با هدف ارائه بالاترین سطح پایداری و امنیت برای مدیریت همزمان ده‌ها کانال تلگرام طراحی شده است."
        )
        await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup([[btn("⬅️ بازگشت به فهرست راهنما", "hlp:menu")]]))
        return True
    return False


async def callback_router(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """مسیریاب مرکزی تمام دکمه‌های شیشه‌ای و کلیک‌ها با احراز هویت بدون‌اعتماد (Zero-Trust)"""
    query: Optional[CallbackQuery] = update.callback_query
    if not query:
        return

    user = query.from_user
    register_or_update_user(user)
    data = query.data or ""
    uid = user.id
    role = get_user_primary_role(uid)

    # -------------------------------------------------------------
    # ۱. تعاملات عمومی کاربران در کانال (لایک، پاپ‌آپ، کپی متن)
    # -------------------------------------------------------------
    if data.startswith("plk:"):
        btn_id = int(data.split(":")[1])
        now_ts = now_utc_str()
        liked = False
        with db_session() as con:
            existing = con.execute("SELECT id FROM post_likes WHERE button_id=? AND user_id=?", (btn_id, uid)).fetchone()
            if existing:
                con.execute("DELETE FROM post_likes WHERE button_id=? AND user_id=?", (btn_id, uid))
                con.execute("UPDATE post_buttons SET like_count=MAX(0, like_count-1) WHERE id=?", (btn_id,))
                liked = False
            else:
                con.execute("INSERT INTO post_likes(button_id, user_id, created_at) VALUES(?, ?, ?)", (btn_id, uid, now_ts))
                con.execute("UPDATE post_buttons SET like_count=like_count+1 WHERE id=?", (btn_id,))
                con.execute("INSERT INTO button_clicks(button_id, user_id, clicked_at) VALUES(?, ?, ?)", (btn_id, uid, now_ts))
                liked = True

            b_row = con.execute("SELECT post_id, like_count FROM post_buttons WHERE id=?", (btn_id,)).fetchone()
            post_id = b_row["post_id"] if b_row else 0

        ans_text = "❤️ لایک شما ثبت شد!" if liked else "💔 لایک برداشته شد."
        try:
            await query.answer(text=ans_text, show_alert=False)
        except Exception:
            pass

        if post_id > 0 and query.message:
            new_markup = render_post_inline_keyboard(post_id)
            if new_markup:
                try:
                    await query.message.edit_reply_markup(reply_markup=new_markup)
                except Exception:
                    pass
        return

    if data.startswith("pal:"):
        btn_id = int(data.split(":")[1])
        with db_session() as con:
            con.execute("INSERT INTO button_clicks(button_id, user_id, clicked_at) VALUES(?, ?, ?)", (btn_id, uid, now_utc_str()))
            b_row = con.execute("SELECT target_value FROM post_buttons WHERE id=?", (btn_id,)).fetchone()
        alert_msg = b_row["target_value"] if b_row else "اطلاعیه"
        try:
            await query.answer(text=alert_msg, show_alert=True)
        except Exception:
            pass
        return

    if data.startswith("pcp:"):
        btn_id = int(data.split(":")[1])
        with db_session() as con:
            con.execute("INSERT INTO button_clicks(button_id, user_id, clicked_at) VALUES(?, ?, ?)", (btn_id, uid, now_utc_str()))
            b_row = con.execute("SELECT target_value FROM post_buttons WHERE id=?", (btn_id,)).fetchone()
        copy_text = b_row["target_value"] if b_row else ""
        try:
            await query.answer(text=f"متن آماده کپی:\n{copy_text}", show_alert=True)
        except Exception:
            pass
        return

    # بازنشانی بررسی عضویت اجباری
    if data == "check_join_refresh":
        joined, _ = await check_user_global_forced_join(context.bot, uid)
        if joined:
            await query.answer("✅ عضویت شما در تمام کانال‌ها تأیید شد!", show_alert=True)
            clear_user_state(uid)
            await query.edit_message_text(
                "🎉 <b>خوش آمدید! عضویت شما تأیید شد.</b>\nاکنون به تمام امکانات مجاز ربات دسترسی دارید.",
                parse_mode=ParseMode.HTML,
                reply_markup=main_menu_keyboard(role),
            )
        else:
            await query.answer("❌ شما هنوز در تمام کانال‌های اعلام‌شده عضو نشده‌اید.", show_alert=True)
        return

    # بررسی عضویت اجباری سراسری
    is_joined, forced_chans = await check_user_global_forced_join(context.bot, uid)
    if not is_joined:
        await query.answer("⚠️ لطفاً ابتدا در کانال‌های اجباری عضو شوید.", show_alert=True)
        await query.edit_message_text(
            "⚠️ <b>توجه: برای استفاده از این سامانه، ابتدا باید در کانال‌های زیر عضو شوید:</b>",
            parse_mode=ParseMode.HTML,
            reply_markup=make_forced_join_keyboard(forced_chans),
        )
        return

    changed_ownership = await reconcile_ownership_for_callback(context.bot, uid, data)
    if changed_ownership:
        titles = "، ".join(html.escape(x["title"]) for x in changed_ownership)
        await query.answer("مالکیت کانال با Creator فعلی تلگرام همگام شد؛ دسترسی مالک قبلی لغو شد.", show_alert=True)
        await query.edit_message_text(
            f"🔐 مالکیت این کانال‌ها با وضعیت واقعی تلگرام هماهنگ شد: {titles}\nمنوی شما بر اساس نقش‌های باقی‌مانده به‌روزرسانی شد.",
            parse_mode=ParseMode.HTML,
            reply_markup=main_menu_keyboard(get_user_primary_role(uid)),
        )
        return

    allowed, denial_reason = authorize_callback_action(data, uid)
    if not allowed:
        await query.answer(f"⛔️ {denial_reason}", show_alert=True)
        return

    try:
        await query.answer()
    except Exception:
        pass

    if await _handle_callback_section_2(update, context, query, uid, data, role, user):
        return
    if await _handle_callback_section_3(update, context, query, uid, data, role, user):
        return
    if await _handle_callback_section_4(update, context, query, uid, data, role, user):
        return
    if await _handle_callback_section_5(update, context, query, uid, data, role, user):
        return
    if await _handle_callback_section_6(update, context, query, uid, data, role, user):
        return
    if await _handle_callback_section_7(update, context, query, uid, data, role, user):
        return
    if await _handle_callback_section_8(update, context, query, uid, data, role, user):
        return
    if await _handle_callback_section_9(update, context, query, uid, data, role, user):
        return
    if await _handle_callback_section_10(update, context, query, uid, data, role, user):
        return
    if await _handle_callback_section_11(update, context, query, uid, data, role, user):
        return
    if await _handle_callback_section_12(update, context, query, uid, data, role, user):
        return
    if await _handle_callback_section_13(update, context, query, uid, data, role, user):
        return
    if await _handle_callback_section_14(update, context, query, uid, data, role, user):
        return
    if await _handle_callback_section_15(update, context, query, uid, data, role, user):
        return
    if await _handle_callback_section_16(update, context, query, uid, data, role, user):
        return
    if await _handle_callback_section_17(update, context, query, uid, data, role, user):
        return
    if await _handle_callback_section_18(update, context, query, uid, data, role, user):
        return
    if await _handle_callback_section_19(update, context, query, uid, data, role, user):
        return
    if await _handle_callback_section_20(update, context, query, uid, data, role, user):
        return
    if await _handle_callback_section_21(update, context, query, uid, data, role, user):
        return
    await query.answer("این دکمه معتبر نیست یا نسخه آن منقضی شده است. از منوی اصلی دوباره وارد شوید.", show_alert=True)

# =========================================================
#             مسیریاب پیام‌های متنی و اسناد ورودی
# =========================================================

async def _handle_message_state_machine(update, context, msg, uid: int, user, role: str, state, s_data: Dict[str, Any], panel_mid) -> bool:
    """Handle wizard states in isolation; each state returns True when it consumes the message."""

    # درخواست نویسندگی/ادمینی به‌صورت خصوصی: فقط کانال معرفی‌شده بررسی می‌شود.
    if state in ("req_wait_writer_manual", "req_wait_admin_manual"):
        raw = (msg.text or "").strip()
        ch = None
        setting = existing = None
        if ":" in raw and raw.split(":", 1)[0].lower() in ("owner", "admin"):
            kind, ident = raw.split(":", 1)
            if not ident.isdigit():
                await msg.reply_text("❌ شناسه باید عددی باشد؛ نمونه: <code>owner:123456789</code> یا <code>admin:123456789</code>", parse_mode=ParseMode.HTML)
                return True
            target_id = int(ident)
            with db_session() as con:
                if kind.lower() == "owner":
                    candidates = con.execute("SELECT id, title, owner_id FROM channels WHERE owner_id=? AND is_active=1", (target_id,)).fetchall()
                else:
                    candidates = con.execute("""SELECT c.id, c.title, c.owner_id FROM channels c
                        JOIN channel_memberships cm ON cm.channel_id=c.id
                        WHERE cm.user_id=? AND cm.role='admin' AND cm.is_active=1 AND c.is_active=1""", (target_id,)).fetchall()
            if len(candidates) != 1:
                await msg.reply_text("❌ هیچ کانال یکتایی برای این شناسه پیدا نشد. اگر آن مالک/ادمین چند کانال دارد، شناسه عددی خود کانال را بفرستید؛ فهرست کانال‌ها نمایش داده نمی‌شود.")
                return True
            ch = candidates[0]
        else:
            chat_ref = int(raw) if raw.lstrip("-").isdigit() else (raw if raw.startswith("@") else None)
            if not chat_ref:
                await msg.reply_text("❌ شناسه کانال، @username، owner:شناسه یا admin:شناسه را ارسال کنید.")
                return True
            try:
                chat = await context.bot.get_chat(chat_ref)
            except Exception:
                await msg.reply_text("❌ کانال پیدا نشد یا ربات امکان شناسایی آن را ندارد. شناسه/یوزرنیم را بررسی کنید.")
                return True
            if chat.type != ChatType.CHANNEL:
                await msg.reply_text("❌ شناسه واردشده مربوط به کانال تلگرام نیست.")
                return True
            with db_session() as con:
                ch = con.execute("SELECT id, title, owner_id FROM channels WHERE chat_id=? AND is_active=1", (chat.id,)).fetchone()
        if not ch:
            await msg.reply_text("❌ کانال معرفی‌شده در سامانه ثبت نشده یا اتصال فعالی ندارد. از مالک بخواهید ابتدا آن را متصل کند.")
            clear_user_state(uid)
            return True
        with db_session() as con:
            setting = con.execute("SELECT allow_writer_requests, allow_admin_requests FROM channel_settings WHERE channel_id=?", (ch["id"],)).fetchone()
            existing = con.execute("SELECT role, is_active FROM channel_memberships WHERE user_id=? AND channel_id=?", (uid, ch["id"])).fetchone()
        if (is_channel_owner(uid, int(ch["id"])) or
                (existing and existing["is_active"] and existing["role"] in ("admin", "writer"))):
            await msg.reply_text("ℹ️ شما از قبل در این کانال دسترسی فعال دارید؛ نیازی به این درخواست نیست.", reply_markup=InlineKeyboardMarkup([[btn("⬅️ منوی اصلی", "m:home")]]))
            clear_user_state(uid)
            return True
        if state == "req_wait_writer_manual":
            if setting and not setting["allow_writer_requests"]:
                await msg.reply_text("❌ این کانال در حال حاضر درخواست نویسندگی نمی‌پذیرد.")
                clear_user_state(uid)
                return True
            set_user_state(uid, "req_wait_writer_note", {"channel_id": ch["id"]}, panel_mid)
            await msg.reply_text(f"✍️ درخواست نویسندگی برای «{html.escape(ch['title'])}»\nلطفاً توضیح کوتاهی درباره سابقه و انگیزه خود بفرستید:", parse_mode=ParseMode.HTML)
        else:
            if setting and not setting["allow_admin_requests"]:
                await msg.reply_text("❌ این کانال در حال حاضر درخواست ادمینی نمی‌پذیرد.")
                clear_user_state(uid)
                return True
            set_user_state(uid, "req_wait_admin_note", {"channel_id": ch["id"]}, panel_mid)
            await msg.reply_text(f"🛡 درخواست ادمینی برای «{html.escape(ch['title'])}»\nلطفاً سوابق و دلیل درخواست را ارسال کنید:", parse_mode=ParseMode.HTML)
        return True
    # افزودن همکار: شناسه عددی | admin یا شناسه عددی | writer
    if state == "adm_wait_add_input":
        cid = int(s_data.get("channel_id") or 0)
        raw = (msg.text or "").strip()
        bits = [x.strip() for x in raw.split("|", 1)]
        forwarded_user = None
        origin = getattr(msg, "forward_origin", None)
        if origin is not None:
            forwarded_user = getattr(origin, "sender_user", None)
        if forwarded_user is None:
            forwarded_user = getattr(msg, "forward_from", None)
        if forwarded_user is not None:
            target_uid = int(forwarded_user.id)
            target_role = bits[1].lower() if len(bits) > 1 and bits[1] else "admin"
        else:
            if not bits or not bits[0].isdigit():
                await msg.reply_text("❌ شناسه عددی کاربر را وارد کنید یا یک پیام قابل شناسایی از همان عضو فوروارد کنید. نمونه: <code>123456789 | admin</code> یا <code>123456789 | writer</code>", parse_mode=ParseMode.HTML)
                return True
            target_uid = int(bits[0])
            target_role = (bits[1].lower() if len(bits) > 1 else "admin")
        if target_role not in ("admin", "writer"):
            await msg.reply_text("❌ نقش باید admin یا writer باشد.")
            return True
        if target_uid == uid:
            await msg.reply_text("❌ نمی‌توانید خودتان را به‌عنوان همکار اضافه کنید.")
            return True
        if target_role == "admin" and not (is_channel_owner(uid, cid) or has_channel_permission(uid, cid, "can_manage_admins")):
            await msg.reply_text("⛔️ شما مجوز افزودن ادمین ندارید؛ فقط مالک یا ادمین دارای مجوز صریح می‌تواند ادمین اضافه کند.")
            return True
        if target_role == "writer" and not (is_channel_owner(uid, cid) or has_channel_permission(uid, cid, "can_manage_writers")):
            await msg.reply_text("⛔️ شما مجوز افزودن نویسنده ندارید.")
            return True
        with db_session() as con:
            ch = con.execute("SELECT chat_id, title, owner_id FROM channels WHERE id=?", (cid,)).fetchone()
            target_started = con.execute("SELECT 1 FROM bot_users WHERE user_id=?", (target_uid,)).fetchone()
        if not ch:
            clear_user_state(uid)
            await msg.reply_text("❌ کانال دیگر در سامانه موجود نیست.")
            return True
        if not target_started:
            await msg.reply_text("⚠️ این کاربر هنوز ربات را Start نکرده است. ابتدا باید یک‌بار ربات را اجرا کند تا بتواند اعلان‌ها و پنل دسترسی را دریافت کند.")
            return True
        try:
            member = await context.bot.get_chat_member(ch["chat_id"], target_uid)
            if str(getattr(member.status, "value", member.status)) in ("left", "kicked") or (str(getattr(member.status, "value", member.status)) == "restricted" and not getattr(member, "is_member", False)):
                await msg.reply_text("❌ کاربر عضو این کانال نیست. ابتدا باید عضو کانال شود.")
                return True
        except Exception:
            await msg.reply_text("❌ عضویت کاربر در کانال قابل تأیید نیست. مطمئن شوید شناسه صحیح است و ربات دسترسی لازم را دارد.")
            return True
        now_ts = now_utc_str()
        permissions = DEFAULT_ADMIN_PERMISSIONS if target_role == "admin" else DEFAULT_WRITER_PERMISSIONS
        with db_session() as con:
            existing = con.execute("SELECT role, is_active FROM channel_memberships WHERE user_id=? AND channel_id=?", (target_uid, cid)).fetchone()
            if is_channel_owner(target_uid, cid):
                await msg.reply_text("این کاربر مالک اصلی کانال است و نقش او قابل جایگزینی نیست.")
                return True
            if existing and existing["role"] == "admin" and target_role == "writer" and not is_channel_owner(uid, cid):
                await msg.reply_text("⛔️ فقط مالک اصلی می‌تواند نقش ادمین را به نویسنده تنزل دهد.")
                return True
            if existing and existing["role"] == "admin" and target_role == "admin" and not (is_channel_owner(uid, cid) or has_channel_permission(uid, cid, "can_manage_admins")):
                await msg.reply_text("⛔️ شما مجوز مدیریت ادمین‌های موجود را ندارید.")
                return True
            con.execute("""INSERT INTO channel_memberships(user_id, channel_id, role, permissions_json, is_active, added_by, created_at, updated_at)
                VALUES(?, ?, ?, ?, 1, ?, ?, ?)
                ON CONFLICT(user_id, channel_id) DO UPDATE SET role=excluded.role, permissions_json=excluded.permissions_json,
                    is_active=1, added_by=excluded.added_by, updated_at=excluded.updated_at""",
                (target_uid, cid, target_role, json.dumps(permissions), uid, now_ts, now_ts))
        clear_user_state(uid)
        log_audit(uid, "admin_promote" if target_role == "admin" else "editor_add", f"افزودن {target_role} {target_uid} به کانال #{cid}", str(cid))
        if target_started:
            try:
                await context.bot.send_message(chat_id=target_uid, text=f"🎉 شما به‌عنوان {'ادمین' if target_role == 'admin' else 'نویسنده'} در کانال «{html.escape(ch['title'])}» به سامانه اضافه شدید. برای مشاهده دسترسی‌ها /start را بزنید.", parse_mode=ParseMode.HTML)
            except Exception:
                pass
        else:
            await msg.reply_text("ℹ️ دسترسی ثبت شد؛ کاربر باید یک‌بار ربات را Start کند تا بتواند پنل و اعلان‌های خود را دریافت کند.")
        if not is_channel_owner(uid, cid):
            await notify_channel_owners(
                context.bot, [cid],
                f"🔔 ادمین مجاز <code>{uid}</code> کاربر <code>{target_uid}</code> را به‌عنوان نقش داخلی {target_role} در کانال «{html.escape(ch['title'])}» اضافه کرد.",
                exclude_user_id=uid,
            )
        await msg.reply_text("✅ همکار با موفقیت اضافه شد. سطح دسترسی او در ماتریس مجوزها قابل تنظیم است.", reply_markup=InlineKeyboardMarkup([[btn("👥 بازگشت به اعضای کانال", f"adm:list:{cid}")]]))
        return True
    # دریافت فایل دیتابیس برای بازیابی (Restore)
    if state == "bkp_wait_upload" and is_super_owner(uid):
        if not msg.document:
            await msg.reply_text("❌ لطفاً فایل بکاپ را به صورت Document ارسال کنید.")
            return True
        clear_user_state(uid)
        try:
            remote_file = await msg.document.get_file()
            raw_bytes = await remote_file.download_as_bytearray()
            temp_path = os.path.join(BACKUP_DIR, f"RESTORE_INCOMING_{datetime.datetime.now().strftime('%Y%m%d_%H%M%S')}.db")
            with open(temp_path, "wb") as f:
                f.write(raw_bytes)

            restore_database_from_file(temp_path, uid)
            await msg.reply_text(
                "✅ <b>پایگاه داده با موفقیت از فایل ارسالی بازیابی شد!</b>\n"
                "یک نسخه بکاپ اضطراری از دیتابیس قبلی نیز ذخیره گردید.",
                parse_mode=ParseMode.HTML,
                reply_markup=InlineKeyboardMarkup([[btn("⬅️ بازگشت به منوی اصلی", "m:home")]]),
            )
        except Exception as exc:
            await msg.reply_text(f"❌ خطا در عملیات بازیابی: {str(exc)}", reply_markup=InlineKeyboardMarkup([[btn("⬅️ بازگشت", "bkp:menu")]]))
        return True
    # دریافت مشخصات کانال جدید (چت آیدی یا فوروارد)
    if state == "ch_wait_input":
        chat_ref: Optional[Union[int, str]] = None
        f_origin = getattr(msg, "forward_origin", None)
        f_chat = getattr(msg, "forward_from_chat", None)

        if f_chat:
            chat_ref = f_chat.id
        elif f_origin and hasattr(f_origin, "chat"):
            chat_ref = f_origin.chat.id
        else:
            txt = (msg.text or "").strip()
            if txt.lstrip("-").isdigit():
                chat_ref = int(txt)
            elif txt.startswith("@"):
                chat_ref = txt

        if not chat_ref:
            await msg.reply_text("❌ ورودی نامعتبر بود. لطفاً آیدی عددی، یوزرنیم عمومی (@username) بفرستید یا پیامی از کانال فوروارد کنید.")
            return True
        clear_user_state(uid)
        await msg.reply_text("⏳ در حال ارزیابی مشخصات کانال و بررسی دسترسی‌های ربات...")
        info = await verify_channel_and_get_info(context.bot, chat_ref, requester_id=uid)
        if not info["ok"]:
            await msg.reply_text(f"❌ اتصال کانال ناموفق بود:\n{info['error']}", reply_markup=InlineKeyboardMarkup([[btn("🔄 تلاش مجدد", "ch:add_wizard")]]))
            return True
        if not is_super_owner(uid) and not info.get("requester_is_creator", False):
            await msg.reply_text("⛔️ فقط مالک اصلی کانال (Creator) می‌تواند کانال را به‌عنوان مالک متصل کند. ادمین یا نویسنده بودن کافی نیست.", reply_markup=InlineKeyboardMarkup([[btn("⬅️ بازگشت", "m:home")]]))
            return True
        try:
            cid = add_or_update_channel(info, uid)
        except PermissionError as exc:
            await msg.reply_text(f"⛔️ {html.escape(str(exc))}", reply_markup=InlineKeyboardMarkup([[btn("⬅️ بازگشت", "m:home")]]))
            return True
        log_audit(uid, "channel_add", f"اتصال کانال {info['title']} ({info['chat_id']})", str(cid))
        await msg.reply_text(
            f"✅ <b>کانال «{html.escape(info['title'])}» با موفقیت متصل شد!</b>\n\n"
            f"شناسه کانال: <code>{info['chat_id']}</code>\n"
            f"تعداد اعضا: {to_persian_numbers(info['member_count'])}\n"
            "شما به عنوان مالک این کانال در سامانه ثبت شدید.",
            parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup([
                [btn("📢 مشاهده کارت کانال", f"ch:view:{cid}")],
                [btn("✍️ ساخت پست برای این کانال", f"cp:start_for:{cid}")],
                [btn("⬅️ منوی اصلی", "m:home")],
            ]),
        )
        return True
    # استودیوی تولید محتوای بدون پیش‌نویس (جلسه ساخت پست اولیه)
    if state == "cp_session":
        target_ids = [int(x) for x in s_data.get("target_channel_ids", [])]
        if not target_ids or any(not has_channel_permission(uid, cid, "can_compose") for cid in target_ids):
            clear_user_state(uid)
            await msg.reply_text("⛔️ دسترسی ساخت محتوا در یکی از کانال‌های مقصد تغییر کرده است. دوباره از منوی کانال‌های مجاز شروع کنید.")
            return True
        ctype = "text"
        fid = ""
        text_body = msg.text or msg.caption or ""

        if msg.photo:
            ctype = "photo"
            fid = msg.photo[-1].file_id
        elif msg.video:
            ctype = "video"
            fid = msg.video.file_id
        elif msg.document:
            ctype = "document"
            fid = msg.document.file_id
        elif msg.audio:
            ctype = "audio"
            fid = msg.audio.file_id
        elif msg.animation:
            ctype = "animation"
            fid = msg.animation.file_id
        elif msg.voice:
            ctype = "voice"
            fid = msg.voice.file_id

        # ایجاد ردیف در جدول posts تنها پس از دریافت واقعی محتوا
        with db_session() as con:
            cur = con.execute("""
                INSERT INTO posts(author_id, content_type, text_content, caption_position, has_spoiler, auto_pin, status, created_at, updated_at)
                VALUES(?, ?, ?, 'below', 0, 0, 'draft', ?, ?)
            """, (uid, ctype, text_body, now_utc_str(), now_utc_str()))
            new_pid = cur.lastrowid

            if fid:
                con.execute("INSERT INTO post_media(post_id, media_type, file_id, sequence_order) VALUES(?, ?, ?, 0)", (new_pid, ctype, fid))

            for chid in target_ids:
                con.execute("INSERT INTO post_targets(post_id, channel_id, status) VALUES(?, ?, 'scheduled')", (new_pid, chid))

        clear_user_state(uid)
        await msg.reply_text("✅ محتوای ارسالی با موفقیت در استودیو بارگذاری گردید.")
        await show_compose_hub(msg, new_pid, uid)
        return True
    # ویرایش مجدد محتوای پست موجود
    if state == "cp_wait_media_or_text":
        post_id = int(s_data.get("post_id") or 0)
        if not post_id or not (can_access_post(uid, post_id, "edit_own") or can_access_post(uid, post_id, "can_edit_posts")):
            clear_user_state(uid)
            await msg.reply_text("⛔️ دسترسی ویرایش این پست را ندارید یا دسترسی شما لغو شده است.")
            return True
        ctype = "text"
        fid = ""
        text_body = msg.text or msg.caption or ""

        if msg.photo:
            ctype = "photo"
            fid = msg.photo[-1].file_id
        elif msg.video:
            ctype = "video"
            fid = msg.video.file_id
        elif msg.document:
            ctype = "document"
            fid = msg.document.file_id
        elif msg.audio:
            ctype = "audio"
            fid = msg.audio.file_id
        elif msg.animation:
            ctype = "animation"
            fid = msg.animation.file_id
        elif msg.voice:
            ctype = "voice"
            fid = msg.voice.file_id

        with db_session() as con:
            con.execute("UPDATE posts SET content_type=?, text_content=?, updated_at=? WHERE id=?", (ctype, text_body, now_utc_str(), post_id))
            con.execute("DELETE FROM post_media WHERE post_id=?", (post_id,))
            if fid:
                con.execute("INSERT INTO post_media(post_id, media_type, file_id, sequence_order) VALUES(?, ?, ?, 0)", (post_id, ctype, fid))

        clear_user_state(uid)
        await msg.reply_text("✅ محتوای پست با موفقیت به‌روزرسانی شد.")
        await show_compose_hub(msg, post_id, uid)
        return True
    # تنظیم زمان‌بندی انتشار
    if state == "cp_wait_sched_time":
        post_id = int(s_data.get("post_id") or 0)
        if not post_id or not can_access_post(uid, post_id, "can_schedule"):
            clear_user_state(uid)
            await msg.reply_text("⛔️ شما مجوز زمان‌بندی این پست را ندارید.")
            return True
        raw_t = (msg.text or "").strip()
        parsed_dt = parse_relative_or_scheduled_time(raw_t)
        if not parsed_dt:
            await msg.reply_text("❌ فرمت زمان واردشده قابل تشخیص نبود. لطفاً مجدداً طبق الگو (مثلاً <code>+1h</code> یا <code>21:30</code>) ارسال کنید.")
            return True
        now_u = now_utc()
        if parsed_dt <= now_u:
            await msg.reply_text("⚠️ زمان انتخاب‌شده در گذشته است! لطفاً زمانی در آینده تعیین کنید.")
            return True
        sched_str = parsed_dt.strftime("%Y-%m-%d %H:%M:%S")
        with db_session() as con:
            con.execute("UPDATE posts SET status='scheduled', scheduled_time=?, updated_at=? WHERE id=?", (sched_str, now_utc_str(), post_id))
            con.execute("""
                INSERT INTO scheduled_posts(post_id, scheduled_at, status)
                VALUES(?, ?, 'pending')
                ON CONFLICT(post_id) DO UPDATE SET scheduled_at=excluded.scheduled_at, status='pending'
            """, (post_id, sched_str))

        clear_user_state(uid)
        log_audit(uid, "post_schedule", f"پست #{post_id} برای {sched_str}", str(post_id))
        channel_ids = get_post_channel_ids(int(post_id))
        await notify_channel_owners(
            context.bot, channel_ids,
            f"🔔 یک پست توسط کاربر <code>{uid}</code> برای زمان {utc_to_local_str(sched_str)} زمان‌بندی شد. شناسه پست: <code>#{post_id}</code>.",
            exclude_user_id=uid,
        )
        await msg.reply_text(
            f"⏰ <b>پست با موفقیت در صف زمان‌بندی قرار گرفت!</b>\n\n"
            f"زمان انتشار: <b>{format_persian_datetime(parsed_dt.astimezone(get_tz()))}</b>\n"
            "موتور پس‌زمینه ربات در موعد مقرر پست را به طور خودکار در تمام کانال‌های مقصد منتشر خواهد کرد.",
            parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup([[btn("📰 مشاهده در آرشیو", f"arc:view:{post_id}")], [btn("⬅️ منوی اصلی", "m:home")]]),
        )
        return True
    # تغییر زمان‌بندی پست موجود در صف
    if state == "sch_wait_resched_time":
        post_id = int(s_data.get("post_id") or 0)
        if not post_id or not can_access_post(uid, post_id, "can_schedule"):
            clear_user_state(uid)
            await msg.reply_text("⛔️ شما مجوز تغییر زمان‌بندی این پست را ندارید.")
            return True
        raw_t = (msg.text or "").strip()
        parsed_dt = parse_relative_or_scheduled_time(raw_t)
        if not parsed_dt or parsed_dt <= now_utc():
            await msg.reply_text("❌ زمان واردشده نامعتبر است. لطفاً زمانی در آینده تعیین کنید.")
            return True
        sched_str = parsed_dt.strftime("%Y-%m-%d %H:%M:%S")
        with db_session() as con:
            con.execute("UPDATE scheduled_posts SET scheduled_at=?, status='pending' WHERE post_id=?", (sched_str, post_id))
            con.execute("UPDATE posts SET scheduled_time=?, updated_at=? WHERE id=?", (sched_str, now_utc_str(), post_id))

        clear_user_state(uid)
        await notify_channel_owners(context.bot, get_post_channel_ids(post_id),
            f"🕒 زمان انتشار پست <code>#{post_id}</code> توسط <code>{uid}</code> به {html.escape(format_persian_datetime(parsed_dt.astimezone(get_tz())))} تغییر یافت.",
            exclude_user_id=uid)
        await msg.reply_text(f"✅ زمان انتشار پست #{post_id} به {format_persian_datetime(parsed_dt.astimezone(get_tz()))} تغییر یافت.", reply_markup=InlineKeyboardMarkup([[btn("⬅️ بازگشت به صف", "sch:menu")]]))
        return True
    if state == "wm_wait_request_text":
        cid = int(s_data.get("channel_id") or 0)
        if not has_channel_access(uid, cid) or is_channel_owner(uid, cid):
            clear_user_state(uid)
            await msg.reply_text("⛔️ این مسیر فقط برای درخواست‌کننده غیرمالک است.")
            return True
        proposed = (msg.text or msg.caption or "").strip()
        if not proposed or len(proposed) > 300:
            await msg.reply_text("❌ متن واترمارک باید بین ۱ تا ۳۰۰ نویسه باشد.")
            return True
        with db_session() as con:
            cur = con.execute("INSERT INTO watermark_change_requests(channel_id, user_id, watermark_text, status, created_at) VALUES(?, ?, ?, 'pending', ?)", (cid, uid, proposed, now_utc_str()))
            req_id = cur.lastrowid
            owner = con.execute("SELECT owner_id, title FROM channels WHERE id=?", (cid,)).fetchone()
        clear_user_state(uid)
        recipient_id = int(owner["owner_id"] or OWNER_ID) if owner else int(OWNER_ID or 0)
        if recipient_id:
            request_text = (
                f"🎨 <b>درخواست تغییر واترمارک</b>\nکانال: {html.escape(owner['title'] if owner else str(cid))}\n"
                f"درخواست‌دهنده: <code>{uid}</code>\nمتن پیشنهادی: <code>{html.escape(proposed)}</code>"
            )
            request_kb = InlineKeyboardMarkup([[btn("✅ تأیید و اعمال", f"wmreq:appr:{req_id}"), btn("❌ رد درخواست", f"wmreq:rej:{req_id}")]])
            try:
                await context.bot.send_message(chat_id=recipient_id, text=request_text, parse_mode=ParseMode.HTML, reply_markup=request_kb)
            except Exception:
                if OWNER_ID and recipient_id != int(OWNER_ID):
                    try:
                        await context.bot.send_message(chat_id=OWNER_ID, text=request_text, parse_mode=ParseMode.HTML, reply_markup=request_kb)
                    except Exception:
                        pass
        await msg.reply_text("✅ درخواست واترمارک ثبت شد. تا زمان تأیید مالک، هیچ تغییری روی کانال اعمال نمی‌شود.")
        return True
    # ثبت متن و امضای واترمارک
    if state == "wm_wait_text":
        cid = int(s_data.get("channel_id") or 0)
        if not is_channel_owner(uid, cid):
            clear_user_state(uid)
            await msg.reply_text("⛔️ فقط مالک اصلی کانال می‌تواند واترمارک را تغییر دهد.")
            return True
        wm_txt = msg.text or msg.caption or ""
        with db_session() as con:
            con.execute("UPDATE channel_settings SET watermark_text=?, watermark_active=1, updated_at=? WHERE channel_id=?", (wm_txt, now_utc_str(), cid))
            con.execute("UPDATE channels SET watermark_text=?, watermark_enabled=1 WHERE id=?", (wm_txt, cid))
        clear_user_state(uid)
        await msg.reply_text("✅ متن واترمارک کانال ذخیره و فعال شد.", reply_markup=InlineKeyboardMarkup([[btn("🎨 بازگشت به پنل واترمارک", f"wm:ch:{cid}")]]))
        return True
    # ثبت جداکننده واترمارک
    if state == "wm_wait_sep":
        cid = int(s_data.get("channel_id") or 0)
        if not is_channel_owner(uid, cid):
            clear_user_state(uid)
            await msg.reply_text("⛔️ فقط مالک اصلی کانال می‌تواند واترمارک را تغییر دهد.")
            return True
        sep_txt = msg.text or "\n\n"
        with db_session() as con:
            con.execute("UPDATE channel_settings SET watermark_separator=?, updated_at=? WHERE channel_id=?", (sep_txt, now_utc_str(), cid))
        clear_user_state(uid)
        await msg.reply_text("✅ جداکننده واترمارک به‌روزرسانی شد.", reply_markup=InlineKeyboardMarkup([[btn("🎨 بازگشت به پنل واترمارک", f"wm:ch:{cid}")]]))
        return True
    # تنظیم سقف ضداسپم
    if state == "sec_wait_limit":
        cid = int(s_data.get("channel_id") or 0)
        if not (is_channel_owner(uid, cid) or has_channel_permission(uid, cid, "can_manage_security")):
            clear_user_state(uid)
            await msg.reply_text("⛔️ تنظیمات ضداسپم فقط در اختیار مالک یا ادمین دارای مجوز صریح است.")
            return True
        raw = (msg.text or "").strip()
        if "|" in raw:
            parts = [x.strip() for x in raw.split("|", 1)]
            if parts[0].isdigit() and parts[1].isdigit():
                max_p, win_m = int(parts[0]), int(parts[1])
                with db_session() as con:
                    con.execute("UPDATE channel_settings SET anti_spam_max_posts=?, anti_spam_window_minutes=?, anti_spam_enabled=1, updated_at=? WHERE channel_id=?", (max_p, win_m, now_utc_str(), cid))
                clear_user_state(uid)
                await notify_channel_owners(context.bot, [cid], f"🛡 سقف ضداسپم کانال توسط ادمین <code>{uid}</code> به {max_p} پست در {win_m} دقیقه تغییر یافت.", exclude_user_id=uid)
                await msg.reply_text(f"✅ سقف ضداسپم به حداکثر {max_p} پست در {win_m} دقیقه تنظیم شد.", reply_markup=InlineKeyboardMarkup([[btn("🛡 بازگشت به پنل امنیت", f"sec:ch:{cid}")]]))
                return True
        await msg.reply_text("❌ فرمت نامعتبر است. لطفاً به صورت <code>5 | 10</code> ارسال نمایید.")
        return True
    # درخواست نویسندگی: دریافت توضیحات
    if state == "req_wait_writer_note":
        cid = int(s_data.get("channel_id") or 0)
        note = msg.text or ""
        with db_session() as con:
            ch = con.execute("SELECT title, owner_id FROM channels WHERE id=? AND is_active=1", (cid,)).fetchone()
            if not ch:
                clear_user_state(uid)
                await msg.reply_text("❌ کانال دیگر فعال یا ثبت‌شده نیست.")
                return True
            setting = con.execute("SELECT allow_writer_requests FROM channel_settings WHERE channel_id=?", (cid,)).fetchone()
            active_role = con.execute("SELECT role FROM channel_memberships WHERE user_id=? AND channel_id=? AND is_active=1", (uid, cid)).fetchone()
            if (setting and not setting["allow_writer_requests"]) or is_channel_owner(uid, cid) or (active_role and active_role["role"] in ("admin", "writer")):
                clear_user_state(uid)
                await msg.reply_text("❌ وضعیت دسترسی یا پذیرش درخواست این کانال تغییر کرده است؛ درخواست ثبت نشد.")
                return True
            duplicate = con.execute("SELECT id FROM writer_requests WHERE user_id=? AND channel_id=? AND status='pending'", (uid, cid)).fetchone()
            if duplicate:
                clear_user_state(uid)
                await msg.reply_text("⏳ درخواست قبلی شما هنوز در انتظار بررسی است.")
                return True
            cur = con.execute("""
                INSERT INTO writer_requests(user_id, channel_id, note, status, created_at)
                VALUES(?, ?, ?, 'pending', ?)
            """, (uid, cid, note, now_utc_str()))
            req_id = cur.lastrowid

        clear_user_state(uid)
        owner_id = ch["owner_id"] if ch and ch["owner_id"] else OWNER_ID

        # ارسال هشدار به مالک کانال
        card = (
            "📬 <b>درخواست نویسندگی جدید برای کانال شما!</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            f"📢 <b>کانال:</b> {html.escape(ch['title'] if ch else '')}\n"
            f"👤 <b>کاربر:</b> {html.escape(user.first_name)} (<code>{uid}</code>) @{user.username or '—'}\n"
            f"📝 <b>پیام متقاضی:</b>\n<i>{html.escape(note[:300])}</i>"
        )
        kb = InlineKeyboardMarkup([
            [btn("✅ تأیید درخواست", f"wreq:appr:{req_id}"), btn("❌ رد درخواست", f"wreq:rej:{req_id}")],
        ])
        recipients = {int(owner_id)} if owner_id else {OWNER_ID}
        with db_session() as con:
            delegation = con.execute("SELECT delegate_writer_approvals FROM channel_settings WHERE channel_id=?", (cid,)).fetchone()
            if delegation and delegation["delegate_writer_approvals"]:
                admin_rows = con.execute("SELECT user_id FROM channel_memberships WHERE channel_id=? AND role='admin' AND is_active=1", (cid,)).fetchall()
                for admin_row in admin_rows:
                    if has_channel_permission(int(admin_row["user_id"]), int(cid), "can_manage_writers"):
                        recipients.add(int(admin_row["user_id"]))
        for recipient in recipients:
            try:
                await context.bot.send_message(chat_id=recipient, text=card, parse_mode=ParseMode.HTML, reply_markup=kb)
            except Exception:
                logger.warning("Writer request notification failed for recipient %s", recipient)
                if owner_id and int(recipient) == int(owner_id) and OWNER_ID and int(OWNER_ID) != int(owner_id):
                    try:
                        await context.bot.send_message(chat_id=OWNER_ID, text="⚠️ مالک کانال هنوز امکان دریافت پیام خصوصی ندارد؛ درخواست نویسندگی زیر به مالک سراسری ارجاع شد.\n\n" + card, parse_mode=ParseMode.HTML, reply_markup=kb)
                    except Exception:
                        pass

        await msg.reply_text(
            "✅ <b>درخواست نویسندگی شما با موفقیت ثبت شد و برای مالک کانال ارسال گردید.</b>\nنتیجه به زودی از طریق ربات به شما اعلام خواهد شد.",
            parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup([[btn("📋 وضعیت درخواست‌های من", "req:my_status")], [btn("⬅️ منوی اصلی", "m:home")]]),
        )
        return True
    # درخواست ادمینی: دریافت توضیحات
    if state == "req_wait_admin_note":
        cid = int(s_data.get("channel_id") or 0)
        note = msg.text or ""
        with db_session() as con:
            ch = con.execute("SELECT title, owner_id FROM channels WHERE id=? AND is_active=1", (cid,)).fetchone()
            if not ch:
                clear_user_state(uid)
                await msg.reply_text("❌ کانال دیگر فعال یا ثبت‌شده نیست.")
                return True
            setting = con.execute("SELECT allow_admin_requests FROM channel_settings WHERE channel_id=?", (cid,)).fetchone()
            active_role = con.execute("SELECT role FROM channel_memberships WHERE user_id=? AND channel_id=? AND is_active=1", (uid, cid)).fetchone()
            if (setting and not setting["allow_admin_requests"]) or is_channel_owner(uid, cid) or (active_role and active_role["role"] == "admin"):
                clear_user_state(uid)
                await msg.reply_text("❌ وضعیت دسترسی یا پذیرش درخواست این کانال تغییر کرده است؛ درخواست ثبت نشد.")
                return True
            duplicate = con.execute("SELECT id FROM admin_requests WHERE user_id=? AND channel_id=? AND status='pending'", (uid, cid)).fetchone()
            if duplicate:
                clear_user_state(uid)
                await msg.reply_text("⏳ درخواست قبلی ادمینی شما هنوز در انتظار بررسی است.")
                return True
            cur = con.execute("""
                INSERT INTO admin_requests(user_id, channel_id, note, status, created_at)
                VALUES(?, ?, ?, 'pending', ?)
            """, (uid, cid, note, now_utc_str()))
            req_id = cur.lastrowid

        clear_user_state(uid)
        owner_id = ch["owner_id"] if ch and ch["owner_id"] else OWNER_ID

        card = (
            "🛡 <b>درخواست ادمینی جدید برای کانال شما!</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            f"📢 <b>کانال:</b> {html.escape(ch['title'] if ch else '')}\n"
            f"👤 <b>کاربر:</b> {html.escape(user.first_name)} (<code>{uid}</code>) @{user.username or '—'}\n"
            f"📝 <b>شرح درخواست:</b>\n<i>{html.escape(note[:300])}</i>"
        )
        kb = InlineKeyboardMarkup([
            [btn("✅ تأیید ادمینی", f"areq:appr:{req_id}"), btn("❌ رد درخواست", f"areq:rej:{req_id}")],
        ])
        try:
            await context.bot.send_message(chat_id=owner_id, text=card, parse_mode=ParseMode.HTML, reply_markup=kb)
        except Exception:
            pass

        await msg.reply_text(
            "✅ <b>درخواست مدیریت شما با موفقیت برای مالک کانال ارسال گردید.</b>",
            parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup([[btn("📋 وضعیت درخواست‌های من", "req:my_status")], [btn("⬅️ منوی اصلی", "m:home")]]),
        )
        return True
    if state == "btnm_wait_new_template":
        if not can_use_button_templates(uid):
            clear_user_state(uid)
            await msg.reply_text("⛔️ دسترسی ساخت قالب برای حساب شما فعال نیست یا مجوز کانال لغو شده است.")
            return True
        raw = (msg.text or "").strip()
        lines = [line.strip() for line in raw.splitlines() if line.strip()]
        if len(lines) < 2:
            await msg.reply_text("❌ حداقل نام قالب و یک خط دکمه لازم است. نمونه را از پیام راهنما کپی کنید.")
            return True
        name = lines[0][:80]
        layout = []
        for index, line in enumerate(lines[1:]):
            bits = [x.strip() for x in line.split("|", 2)]
            kind = bits[0].lower()
            if kind == "like" and len(bits) == 2:
                btype, btxt, target = "like", bits[1], "like"
            elif kind in ("url", "alert", "copy") and len(bits) == 3:
                btype, btxt, target = kind, bits[1], bits[2]
                if kind == "url" and not validate_url(target):
                    await msg.reply_text(f"❌ لینک خط {index+2} معتبر نیست؛ باید با https:// یا tg:// شروع شود.")
                    return True
            else:
                await msg.reply_text(f"❌ قالب خط {index+2} نادرست است. از url | متن | لینک یا alert/copy | متن | مقدار یا like | متن استفاده کنید.")
                return True
            if not btxt or not target:
                await msg.reply_text(f"❌ متن یا مقدار دکمه در خط {index+2} خالی است.")
                return True
            layout.append({"button_type": btype, "text": btxt[:64], "target_value": target[:1000], "row_index": index, "col_index": 0})
        if len(layout) > MAX_TOTAL_BUTTONS:
            await msg.reply_text(f"❌ حداکثر {MAX_TOTAL_BUTTONS} دکمه در هر قالب مجاز است.")
            return True
        with db_session() as con:
            con.execute("INSERT INTO button_templates(name, layout_json, created_by, created_at) VALUES(?, ?, ?, ?)", (name, json.dumps(layout, ensure_ascii=False), uid, now_utc_str()))
        clear_user_state(uid)
        await msg.reply_text(f"✅ قالب «{html.escape(name)}» با {len(layout)} دکمه ساخته شد.", reply_markup=InlineKeyboardMarkup([[btn("🔘 مشاهده قالب‌ها", "btnm:menu")], [btn("⬅️ منوی اصلی", "m:home")]]))
        return True
    # ذخیره قالب دکمه شیشه‌ای
    if state == "btnm_wait_name":
        pid = int(s_data.get("post_id") or 0)
        if not pid or not (can_access_post(uid, pid, "edit_own") or can_access_post(uid, pid, "can_edit_posts")):
            clear_user_state(uid)
            await msg.reply_text("⛔️ دسترسی ذخیره قالب از این پست را ندارید.")
            return True
        tpl_name = (msg.text or "قالب دکمه").strip()
        with db_session() as con:
            btns = con.execute("SELECT button_type, text, target_value, row_index, col_index FROM post_buttons WHERE post_id=?", (pid,)).fetchall()
            layout = [dict(b) for b in btns]
            con.execute("""
                INSERT INTO button_templates(name, layout_json, created_by, created_at)
                VALUES(?, ?, ?, ?)
            """, (tpl_name, json.dumps(layout, ensure_ascii=False), uid, now_utc_str()))

        clear_user_state(uid)
        await msg.reply_text(f"✅ قالب دکمه‌های شیشه‌ای با نام «{html.escape(tpl_name)}» ذخیره گردید.", reply_markup=InlineKeyboardMarkup([[btn("🔘 بازگشت به دکمه‌ساز", f"bb:manage:{pid}")]]))
        return True
    # پیام همگانی: دریافت محتوا و نمایش پیش‌نمایش
    if state == "bc_wait_content" and is_super_owner(uid):
        target_group = s_data.get("target_group", "all")
        ctype = "text"
        fid = ""
        b_text = msg.text or msg.caption or ""

        if msg.photo:
            ctype = "photo"
            fid = msg.photo[-1].file_id
        elif msg.video:
            ctype = "video"
            fid = msg.video.file_id
        elif msg.document:
            ctype = "document"
            fid = msg.document.file_id

        with db_session() as con:
            cur = con.execute("""
                INSERT INTO broadcast_campaigns(created_by, target_group, content_text, media_type, file_id, status, created_at)
                VALUES(?, ?, ?, ?, ?, 'pending', ?)
            """, (uid, target_group, b_text, ctype, fid, now_utc_str()))
            camp_id = cur.lastrowid

        clear_user_state(uid)
        preview_card = (
            f"📢 <b>پیش‌نمایش پیام سراسری #{camp_id}</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            f"🎯 <b>گروه هدف:</b> {target_group}\n"
            f"📂 <b>نوع محتوا:</b> {ctype}\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            f"📝 <b>متن پیام:</b>\n{html.escape(b_text[:200])}\n\n"
            "آیا مایل به تأیید و شروع ارسال همگانی هستید؟"
        )
        kb = InlineKeyboardMarkup([
            [btn("🚀 تأیید و ارسال همگانی", f"bc:confirm:{camp_id}")],
            [btn("❌ انصراف و لغو", f"bc:cancel:{camp_id}")],
        ])
        await msg.reply_text(preview_card, parse_mode=ParseMode.HTML, reply_markup=kb)
        return True
    # افزودن کانال به عضویت اجباری سراسری
    if state == "gfjoin_wait_info" and is_super_owner(uid):
        raw = (msg.text or "").strip()
        if "|" in raw:
            parts = [x.strip() for x in raw.split("|")]
            if len(parts) >= 3:
                title, chat_id_str, link = parts[0], parts[1], parts[2]
                with db_session() as con:
                    con.execute("""
                        INSERT INTO global_forced_join(chat_id, title, invite_link, is_active, created_at)
                        VALUES(?, ?, ?, 1, ?)
                    """, (chat_id_str, title, link, now_utc_str()))
                clear_user_state(uid)
                await msg.reply_text(f"✅ کانال «{html.escape(title)}» به عضویت اجباری اضافه شد.", reply_markup=InlineKeyboardMarkup([[btn("🔒 بازگشت", "gfjoin:menu")]]))
                return True
        await msg.reply_text("❌ فرمت نامعتبر است. لطفاً طبق الگو ارسال فرمایید:\n<code>عنوان کانال | شناسه چت | لینک دعوت</code>")
        return True
    # دکمه لینک در دکمه‌ساز
    if state == "bb_wait_url_btn":
        post_id = int(s_data.get("post_id") or 0)
        if not post_id or not (can_access_post(uid, post_id, "edit_own") or can_access_post(uid, post_id, "can_edit_posts")):
            clear_user_state(uid)
            await msg.reply_text("⛔️ مجوز ویرایش دکمه‌های این پست را ندارید یا دسترسی شما لغو شده است.")
            return True
        raw = (msg.text or "").strip()
        if "|" not in raw:
            await msg.reply_text("❌ لطفاً عنوان دکمه و لینک را با علامت | جدا کنید. مثال:\n<code>سایت | https://google.com</code>")
            return True
        btxt, bval = [x.strip() for x in raw.split("|", 1)]
        if not validate_url(bval):
            await msg.reply_text("❌ آدرس URL نامعتبر است. آدرس باید با https:// یا tg:// شروع شود.")
            return True
        with db_session() as con:
            max_r = con.execute("SELECT COALESCE(MAX(row_index), 0) FROM post_buttons WHERE post_id=?", (post_id,)).fetchone()[0]
            con.execute("""
                INSERT INTO post_buttons(post_id, button_type, text, target_value, row_index, col_index)
                VALUES(?, 'url', ?, ?, ?, 0)
            """, (post_id, btxt, bval, max_r + 1))

        clear_user_state(uid)
        await msg.reply_text("✅ دکمه لینک با موفقیت اضافه شد.")
        await show_button_builder_menu(msg, post_id)
        return True
    # دکمه پاپ‌آپ در دکمه‌ساز
    if state == "bb_wait_alert_btn":
        post_id = int(s_data.get("post_id") or 0)
        if not post_id or not (can_access_post(uid, post_id, "edit_own") or can_access_post(uid, post_id, "can_edit_posts")):
            clear_user_state(uid)
            await msg.reply_text("⛔️ مجوز ویرایش دکمه‌های این پست را ندارید یا دسترسی شما لغو شده است.")
            return True
        raw = (msg.text or "").strip()
        if "|" not in raw:
            await msg.reply_text("❌ فرمت نامعتبر است. مثال:\n<code>قوانین | پیام قوانین کانال ما</code>")
            return True
        btxt, bval = [x.strip() for x in raw.split("|", 1)]
        with db_session() as con:
            max_r = con.execute("SELECT COALESCE(MAX(row_index), 0) FROM post_buttons WHERE post_id=?", (post_id,)).fetchone()[0]
            con.execute("""
                INSERT INTO post_buttons(post_id, button_type, text, target_value, row_index, col_index)
                VALUES(?, 'alert', ?, ?, ?, 0)
            """, (post_id, btxt, bval, max_r + 1))
        clear_user_state(uid)
        await msg.reply_text("✅ دکمه پاپ‌آپ اضافه شد.")
        await show_button_builder_menu(msg, post_id)
        return True
    # دکمه کپی متن در دکمه‌ساز
    if state == "bb_wait_copy_btn":
        post_id = int(s_data.get("post_id") or 0)
        if not post_id or not (can_access_post(uid, post_id, "edit_own") or can_access_post(uid, post_id, "can_edit_posts")):
            clear_user_state(uid)
            await msg.reply_text("⛔️ مجوز ویرایش دکمه‌های این پست را ندارید یا دسترسی شما لغو شده است.")
            return True
        raw = (msg.text or "").strip()
        if "|" not in raw:
            await msg.reply_text("❌ فرمت نامعتبر است. مثال:\n<code>کپی کد تخفیف | DISCOUNT2026</code>")
            return True
        btxt, bval = [x.strip() for x in raw.split("|", 1)]
        with db_session() as con:
            max_r = con.execute("SELECT COALESCE(MAX(row_index), 0) FROM post_buttons WHERE post_id=?", (post_id,)).fetchone()[0]
            con.execute("""
                INSERT INTO post_buttons(post_id, button_type, text, target_value, row_index, col_index)
                VALUES(?, 'copy', ?, ?, ?, 0)
            """, (post_id, btxt, bval, max_r + 1))
        clear_user_state(uid)
        await msg.reply_text("✅ دکمه کپی متن اضافه شد.")
        await show_button_builder_menu(msg, post_id)
        return True
    # رد پست نویسنده همراه با دلیل
    if state == "appr_wait_reject_reason":
        post_id = int(s_data.get("post_id") or 0)
        if not post_id or not can_access_post(uid, post_id, "can_publish"):
            clear_user_state(uid)
            await msg.reply_text("⛔️ شما مجوز رد این پست را ندارید.")
            return True
        reason = (msg.text or "").strip()
        with db_session() as con:
            p = con.execute("SELECT author_id, status FROM posts WHERE id=?", (post_id,)).fetchone()
            if not p or p["status"] != "pending_approval":
                clear_user_state(uid)
                await msg.reply_text("این پست دیگر در انتظار تأیید نیست.")
                return True
            con.execute("UPDATE posts SET status='rejected', rejection_reason=?, updated_at=? WHERE id=? AND status='pending_approval'", (reason, now_utc_str(), post_id))

        if p and p["author_id"] != OWNER_ID:
            try:
                await context.bot.send_message(
                    chat_id=p["author_id"],
                    text=f"🚫 <b>پست شما (#{post_id}) توسط مالک رد شد.</b>\n\n📝 <b>توضیح مالک:</b> {html.escape(reason)}",
                    parse_mode=ParseMode.HTML,
                )
            except Exception:
                pass

        clear_user_state(uid)
        log_audit(uid, "post_rejected", f"پست #{post_id} | دلیل: {reason}", str(post_id))
        await msg.reply_text(f"🚫 پست #{post_id} رد شد و دلیل آن به نویسنده اطلاع داده شد.", reply_markup=InlineKeyboardMarkup([[btn("⬅️ منوی اصلی", "m:home")]]))
        return True
    # دریافت پیام‌های فورواردشده از کانال‌ها و ذخیره در صندوق ورودی (Inbound Hub)
    if msg.forward_origin or msg.forward_from_chat or msg.forward_from:
        sender_title = ""
        if msg.forward_from_chat:
            sender_title = msg.forward_from_chat.title or ""
        elif msg.forward_from:
            sender_title = msg.forward_from.first_name or ""
        elif hasattr(msg.forward_origin, "chat"):
            sender_title = msg.forward_origin.chat.title or ""

        ctype = "text"
        fid = ""
        t_body = msg.text or msg.caption or ""
        if msg.photo:
            ctype = "photo"
            fid = msg.photo[-1].file_id
        elif msg.video:
            ctype = "video"
            fid = msg.video.file_id
        elif msg.document:
            ctype = "document"
            fid = msg.document.file_id

        with db_session() as con:
            cur = con.execute("""
                INSERT INTO received_posts(user_id, from_chat_id, sender_name, content_type, text_or_caption, media_file_id, is_converted_to_draft, received_at)
                VALUES(?, ?, ?, ?, ?, ?, 0, ?)
            """, (uid, msg.chat_id, sender_title, ctype, t_body, fid, now_utc_str()))
            rec_id = cur.lastrowid

        await msg.reply_text(
            f"📥 <b>پیام شما در صندوق ورودی ذخیره گردید!</b> (شناسه #{rec_id})\n\n"
            "آیا مایلید این پیام را مستقیماً به یک پیش‌نویس در استودیو تبدیل کنید؟",
            parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup([
                [btn("✍️ تبدیل به پیش‌نویس و ویرایش", f"inb:convert:{rec_id}")],
                [btn("📥 مشاهده کل صندوق ورودی", "inb:list")],
                [btn("⬅️ منوی اصلی", "m:home")],
            ])
        )
        return True
    # پیام پیش‌فرض برای چت‌های عادی بدون وضعیت ویزارد
    role_fa = ROLE_LABELS.get(role, role)
    await msg.reply_text(
        f"👋 سلام <b>{html.escape(user.first_name)}</b> عزیز!\n"
        f"سطح دسترسی شما: <b>{role_fa}</b>\n\n"
        "برای مدیریت کانال‌ها و استفاده از قابلیت‌های پیشرفته، از دکمه‌های زیر استفاده کنید:",
        parse_mode=ParseMode.HTML,
        reply_markup=main_menu_keyboard(role),
    )

# =========================================================
#                    دستورات متنی ربات
# =========================================================

async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """ورود /start، فعال‌سازی دعوتنامه امن و نمایش منوی متناسب با نقش واقعی."""
    user = update.effective_user
    if not user:
        return

    register_or_update_user(user)
    clear_user_state(user.id)
    uid = int(user.id)

    is_joined, forced_chans = await check_user_global_forced_join(context.bot, uid)
    if not is_joined:
        await update.effective_message.reply_text(
            "⚠️ <b>برای استفاده از این سامانه ابتدا باید در کانال‌های زیر عضو شوید:</b>",
            parse_mode=ParseMode.HTML,
            reply_markup=make_forced_join_keyboard(forced_chans),
        )
        return

    # Deep-link invitations are scoped to explicit channels and never downgrade owner/admin roles.
    if context.args:
        arg = context.args[0]
        if arg.startswith("inv_"):
            invite_token = arg[4:]
            with db_session() as con:
                inv = con.execute("SELECT * FROM editor_invites WHERE token=? AND is_used=0", (invite_token,)).fetchone()
            if inv:
                try:
                    exp_dt = datetime.datetime.strptime(inv["expires_at"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=datetime.timezone.utc)
                    allowed_channels = json.loads(inv["allowed_channels_json"] or "[]")
                except Exception:
                    exp_dt, allowed_channels = now_utc(), []
                if exp_dt > now_utc() and allowed_channels and "*" not in allowed_channels:
                    valid_ids = []
                    with db_session() as con:
                        for raw_cid in allowed_channels:
                            try:
                                cid = int(raw_cid)
                            except (TypeError, ValueError):
                                continue
                            channel = con.execute("SELECT id FROM channels WHERE id=? AND is_active=1", (cid,)).fetchone()
                            existing = con.execute("SELECT role FROM channel_memberships WHERE user_id=? AND channel_id=?", (uid, cid)).fetchone()
                            if channel and not (existing and existing["role"] in ("owner", "admin")):
                                valid_ids.append(cid)
                        if valid_ids:
                            now_ts = now_utc_str()
                            con.execute("UPDATE editor_invites SET is_used=1, used_by=?, used_at=? WHERE token=? AND is_used=0", (uid, now_ts, invite_token))
                            for cid in valid_ids:
                                con.execute("""INSERT INTO channel_memberships(user_id, channel_id, role, permissions_json, is_active, added_by, created_at, updated_at)
                                    VALUES(?, ?, 'writer', ?, 1, ?, ?, ?)
                                    ON CONFLICT(user_id, channel_id) DO UPDATE SET role='writer', permissions_json=excluded.permissions_json, is_active=1, updated_at=excluded.updated_at
                                    WHERE channel_memberships.role='writer'""",
                                    (uid, cid, json.dumps(DEFAULT_WRITER_PERMISSIONS), inv["created_by"], now_ts, now_ts))
                    if valid_ids:
                        await update.effective_message.reply_text("🎉 دعوتنامه نویسندگی فعال شد؛ فقط در کانال‌های مشخص‌شده نقش نویسنده دریافت کردید.", parse_mode=ParseMode.HTML)
                    else:
                        await update.effective_message.reply_text("⚠️ دعوتنامه معتبر است، اما کانال مجاز یا دسترسی قابل افزودن پیدا نشد.", parse_mode=ParseMode.HTML)
                else:
                    await update.effective_message.reply_text("⚠️ دعوتنامه منقضی، نامعتبر یا فاقد کانال مشخص است.", parse_mode=ParseMode.HTML)

    role = get_user_primary_role(uid)
    role_fa = ROLE_LABELS.get(role, role)
    welcome_text = (
        f"👋 سلام <b>{html.escape(user.first_name)}</b> گرامی!\n"
        f"به <b>Telegram Channel Manager Pro</b> خوش آمدید.\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        f"🆔 شناسه کاربری: <code>{uid}</code>\n"
        f"🎖 سطح دسترسی فعلی: <b>{role_fa}</b>\n"
        f"📦 نسخه نرم‌افزار: <code>{BOT_VERSION}</code>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "این سامانه مجهز به مدیریت چندکاناله، استودیوی محتوا، زمان‌بندی و کنترل دسترسی مبتنی بر نقش است.\n\n"
        "برای شروع، از گزینه‌های زیر استفاده کنید:"
    )
    await update.effective_message.reply_text(welcome_text, parse_mode=ParseMode.HTML, reply_markup=main_menu_keyboard(role))

async def handle_private_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """مدیریت هوشمند پیام‌های ارسالی کاربر به ربات بر اساس State Machine و دریافت فوروارد اینباکس"""
    msg = update.effective_message
    user = update.effective_user
    if not msg or not user:
        return

    register_or_update_user(user)
    uid = user.id
    role = get_user_primary_role(uid)

    # بررسی عضویت اجباری سراسری
    is_joined, forced_chans = await check_user_global_forced_join(context.bot, uid)
    if not is_joined:
        await msg.reply_text(
            "⚠️ <b>توجه: برای استفاده از این سامانه، ابتدا باید در کانال‌های زیر عضو شوید:</b>",
            parse_mode=ParseMode.HTML,
            reply_markup=make_forced_join_keyboard(forced_chans),
        )
        return

    state, s_data, panel_mid = get_user_state(uid)
    if await _handle_message_state_machine(update, context, msg, uid, user, role, state, s_data, panel_mid):
        return

    role = get_user_primary_role(uid)
    role_fa = ROLE_LABELS.get(role, role)

    welcome_text = (
        f"👋 سلام <b>{html.escape(user.first_name)}</b> گرامی!\n"
        f"به <b>Telegram Channel Manager Pro</b> خوش آمدید.\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        f"🆔 شناسه کاربری: <code>{uid}</code>\n"
        f"🎖 سطح دسترسی فعلی: <b>{role_fa}</b>\n"
        f"📦 نسخه نرم‌افزار: <code>{BOT_VERSION}</code>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "این سامانه مجهز به موتور مدیریت چندکاناله، استودیوی ساخت محتوا، زمان‌بندی دقیق و گارد امنیتی ضداسپم است.\n\n"
        "برای شروع کار، از گزینه‌های دکمه‌محور زیر استفاده فرمایید:"
    )

    await update.effective_message.reply_text(
        welcome_text,
        parse_mode=ParseMode.HTML,
        reply_markup=main_menu_keyboard(role),
    )

async def cmd_help(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """دستور راهنما /help"""
    text = (
        f"📚 <b>کاتالوگ و راهنمای کامل Telegram Channel Manager Pro (v{BOT_VERSION})</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "این ربات به صورت کاملاً دکمه‌محور طراحی شده و نیازی به تایپ دستورات پیچیده نیست.\n\n"
        "👨‍💻 <b>توسعه‌دهنده و سازنده سامانه:</b> @OUNEN\n\n"
        "برای مشاهده سرفصل‌های آموزشی و قابلیت‌های کامل، از منوی زیر استفاده کنید:"
    )
    kb = InlineKeyboardMarkup([
        [btn("👑 راهنمای نقش‌ها و مجوزها", "hlp:roles"), btn("✍️ راهنمای استودیوی ساخت محتوا", "hlp:compose")],
        [btn("⏰ راهنمای زمان‌بندی و انتشار", "hlp:schedule"), btn("🛡 راهنمای گارد امنیتی و ضداسپم", "hlp:security")],
        [btn("ℹ️ درباره سامانه", "hlp:about"), btn("⬅️ منوی اصلی", "m:home")],
    ])
    await update.effective_message.reply_text(text, parse_mode=ParseMode.HTML, reply_markup=kb)

async def error_handler(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    """مدیریت فراگیر خطاهای پیش‌بینی‌نشده جهت جلوگیری از توقف ربات"""
    exc = context.error
    if isinstance(exc, (TimedOut, NetworkError)):
        logger.warning("Telegram network timeout occurred, retrying automatically...")
        return
    if isinstance(exc, Conflict):
        logger.critical("Conflict: Another instance of this bot is already running with the same token!")
        return

    logger.error("Unhandled exception occurred: %s", exc, exc_info=exc)
    try:
        with db_session() as con:
            con.execute("""
                INSERT INTO system_events(event_name, severity, details, logged_at)
                VALUES('unhandled_exception', 'error', ?, ?)
            """, (str(exc), now_utc_str()))
    except Exception:
        pass

# =========================================================
#            نقطه شروع و اجرای اصلی برنامه (Entrypoint)
# =========================================================

def run_selftest() -> int:
    """Run isolated offline regression tests against a temporary SQLite database."""
    import tempfile
    from pathlib import Path
    from types import SimpleNamespace

    checks: List[str] = []
    original_db_path = DB_PATH
    db_session_inner = getattr(db_session, "__wrapped__", db_session)
    original_defaults = db_session_inner.__defaults__
    temp_dir = tempfile.TemporaryDirectory(prefix="tcm_v31_selftest_")
    try:
        test_db = str(Path(temp_dir.name) / "selftest.sqlite3")
        globals()["DB_PATH"] = test_db
        # Most DB helpers use db_session() without an explicit path; rebind its
        # default for this isolated run, then restore it in finally.
        db_session_inner.__defaults__ = (test_db,)
        init_database(test_db)

        base = 9_000_000_000
        while OWNER_ID in range(base, base + 20):
            base -= 1000
        channel_owner, writer_id, admin_id, stale_owner_id = base, base + 1, base + 2, base + 3
        now_ts = now_utc_str()
        with db_session() as con:
            for uid in (channel_owner, writer_id, admin_id, stale_owner_id):
                con.execute(
                    "INSERT OR IGNORE INTO bot_users(user_id, role, first_seen, last_seen) VALUES(?, 'guest', ?, ?)",
                    (uid, now_ts, now_ts),
                )
            con.execute(
                "INSERT INTO channels(chat_id,title,owner_id,is_active,created_at) VALUES(?,?,?,?,?)",
                (-1009876543210, "Selftest Channel", channel_owner, 1, now_ts),
            )
            channel_id = int(con.execute("SELECT id FROM channels WHERE chat_id=?", (-1009876543210,)).fetchone()[0])
            con.execute(
                "INSERT INTO channel_memberships(user_id,channel_id,role,permissions_json,is_active,added_by,created_at,updated_at) VALUES(?,?,?,?,1,?,?,?)",
                (writer_id, channel_id, "writer", json.dumps(DEFAULT_WRITER_PERMISSIONS), channel_owner, now_ts, now_ts),
            )
            con.execute(
                "INSERT INTO channel_memberships(user_id,channel_id,role,permissions_json,is_active,added_by,created_at,updated_at) VALUES(?,?,?,?,1,?,?,?)",
                (admin_id, channel_id, "admin", json.dumps(DEFAULT_ADMIN_PERMISSIONS), channel_owner, now_ts, now_ts),
            )
            # Simulate a legacy forged/stale owner membership from an older release.
            con.execute(
                "INSERT INTO channel_memberships(user_id,channel_id,role,permissions_json,is_active,added_by,created_at,updated_at) VALUES(?,?,?,?,1,?,?,?)",
                (stale_owner_id, channel_id, "owner", '{"all":true}', channel_owner, now_ts, now_ts),
            )
            con.execute(
                "INSERT INTO posts(author_id,content_type,text_content,status,created_at,updated_at) VALUES(?, 'text', 'Writer scheduled post', 'scheduled', ?, ?)",
                (writer_id, now_ts, now_ts),
            )
            post_id = int(con.execute("SELECT last_insert_rowid()").fetchone()[0])
            con.execute(
                "INSERT INTO post_targets(post_id,channel_id,status) VALUES(?,?,'scheduled')",
                (post_id, channel_id),
            )
            con.execute(
                "INSERT INTO scheduled_posts(post_id,scheduled_at,status) VALUES(?,?,'pending')",
                (post_id, now_ts),
            )
            con.execute(
                "INSERT INTO posts(author_id,content_type,text_content,status,created_at,updated_at) VALUES(?, 'text', 'Admin own post', 'draft', ?, ?)",
                (admin_id, now_ts, now_ts),
            )
            admin_post_id = int(con.execute("SELECT last_insert_rowid()").fetchone()[0])
            con.execute("INSERT INTO post_targets(post_id,channel_id,status) VALUES(?,?,'scheduled')", (admin_post_id, channel_id))
            # Legacy channel without verified owner must remain unresolved.
            con.execute(
                "UPDATE channel_memberships SET permissions_json=? WHERE user_id=? AND channel_id=? AND role='admin'",
                (json.dumps(LEGACY_V30_DEFAULT_ADMIN_PERMISSIONS), admin_id, channel_id),
            )
            con.execute(
                "INSERT INTO channels(chat_id,title,owner_id,is_active,created_at) VALUES(?,?,?,?,?)",
                (-1009876543211, "Unresolved Legacy Channel", None, 1, now_ts),
            )
            unresolved_id = int(con.execute("SELECT id FROM channels WHERE chat_id=?", (-1009876543211,)).fetchone()[0])

        # Re-run migrations: stale owner memberships are revoked, unknown owners remain unknown.
        init_database(test_db)
        with db_session() as con:
            stale = con.execute(
                "SELECT is_active FROM channel_memberships WHERE user_id=? AND channel_id=? AND role='owner'",
                (stale_owner_id, channel_id),
            ).fetchone()
            unresolved = con.execute("SELECT owner_id FROM channels WHERE id=?", (unresolved_id,)).fetchone()
            admin_perms_row = con.execute("SELECT permissions_json FROM channel_memberships WHERE user_id=? AND channel_id=? AND role='admin'", (admin_id, channel_id)).fetchone()
        assert stale is not None and int(stale["is_active"]) == 0
        checks.append("legacy_owner_membership_revoked")
        assert unresolved is not None and unresolved["owner_id"] is None
        assert json.loads(admin_perms_row["permissions_json"]) == DEFAULT_ADMIN_PERMISSIONS
        checks.append("untouched_legacy_admin_defaults_narrowed")
        checks.append("unverified_channel_owner_not_auto_assigned")

        assert get_user_channel_role(channel_owner, channel_id) == "owner"
        # The channel-target picker must find canonical owners even without a membership row.
        with db_session() as con:
            owner_target_rows = con.execute("""
                SELECT DISTINCT c.id FROM channels c
                LEFT JOIN channel_memberships cm
                  ON cm.channel_id=c.id AND cm.user_id=? AND cm.is_active=1
                 AND cm.role IN ('admin','writer')
                WHERE c.is_active=1 AND (c.owner_id=? OR cm.user_id=?)
            """, (channel_owner, channel_owner, channel_owner)).fetchall()
        assert channel_id in [int(row["id"]) for row in owner_target_rows]
        checks.append("canonical_owner_visible_in_post_target_picker")
        assert get_user_channel_role(writer_id, channel_id) == "writer"
        assert get_user_channel_role(stale_owner_id, channel_id) == "guest"
        assert not is_owner(writer_id) and not is_channel_owner(stale_owner_id, channel_id)
        assert not has_channel_access(stale_owner_id, channel_id)
        assert get_user_channel_ids(stale_owner_id) == []
        checks.append("canonical_channel_ownership_isolation")

        assert has_channel_permission(writer_id, channel_id, "can_compose")
        assert has_channel_permission(writer_id, channel_id, "can_edit_own")
        assert not has_channel_permission(writer_id, channel_id, "can_manage_security")
        assert not has_channel_permission(writer_id, channel_id, "can_view_stats")
        assert not has_channel_permission(writer_id, channel_id, "can_manage_admins")
        assert get_user_primary_role(stale_owner_id) == "guest"
        checks.append("writer_permission_boundary")

        assert has_channel_permission(admin_id, channel_id, "can_compose")
        assert has_channel_permission(admin_id, channel_id, "can_publish_own")
        assert has_channel_permission(admin_id, channel_id, "can_edit_own")
        assert has_channel_permission(admin_id, channel_id, "can_delete_own")
        assert not has_channel_permission(admin_id, channel_id, "can_publish")
        assert not has_channel_permission(admin_id, channel_id, "can_schedule")
        assert not has_channel_permission(admin_id, channel_id, "can_edit_posts")
        assert not has_channel_permission(admin_id, channel_id, "can_delete_posts")
        assert can_access_post(admin_id, admin_post_id, "can_publish")
        assert can_access_post(admin_id, admin_post_id, "edit_own")
        assert can_access_post(admin_id, admin_post_id, "can_delete_own")
        assert not can_access_post(admin_id, post_id, "can_publish")
        assert not can_access_post(admin_id, post_id, "can_edit_posts")
        assert authorize_callback_action(f"cp:publish_now:{admin_post_id}", admin_id)[0] is True
        assert authorize_callback_action(f"cp:publish_now:{post_id}", admin_id)[0] is False
        checks.append("admin_least_privilege_and_owner_overrides")

        # Simulate the owner explicitly granting security-management permission.
        owner_granted = dict(DEFAULT_ADMIN_PERMISSIONS)
        owner_granted["can_manage_security"] = True
        with db_session() as con:
            con.execute("UPDATE channel_memberships SET permissions_json=? WHERE user_id=? AND channel_id=?",
                        (json.dumps(owner_granted), admin_id, channel_id))
        assert has_channel_permission(admin_id, channel_id, "can_manage_security")
        assert authorize_callback_action(f"sec:ch:{channel_id}", admin_id)[0] is True
        assert not has_channel_permission(writer_id, channel_id, "can_manage_security")
        checks.append("owner_can_grant_admin_permissions_without_writer_escalation")

        assert authorize_callback_action(f"sec:ch:{channel_id}", writer_id)[0] is False
        assert authorize_callback_action(f"wm:set_text:{channel_id}", writer_id)[0] is False
        assert authorize_callback_action("m:dash", writer_id)[0] is False
        assert authorize_callback_action(f"sch:view:{post_id}", writer_id)[0] is True
        assert authorize_callback_action(f"sch:cancel:{post_id}", writer_id)[0] is False
        assert authorize_callback_action("sch:filter:today:0", writer_id)[0] is True
        assert authorize_callback_action("unknown:admin:delete", writer_id)[0] is False
        checks.append("callback_default_deny_and_role_guards")

        visible = get_visible_scheduled_posts(writer_id)
        assert any(int(row["post_id"]) == post_id for row in visible)
        assert can_view_scheduled_post(writer_id, post_id)
        checks.append("writer_sees_own_scheduled_post_read_only")

        # The real channel owner must never be evaluated as a rogue admin when banning.
        class _FakeBot:
            id = base + 99
            calls = 0
            async def get_chat_member(self, *_args, **_kwargs):
                self.calls += 1
                raise AssertionError("Owner ban event must be ignored before API lookup")

        owner_event = SimpleNamespace(
            chat=SimpleNamespace(id=-1009876543210, type=ChatType.CHANNEL),
            from_user=SimpleNamespace(id=channel_owner, first_name="Owner"),
            old_chat_member=SimpleNamespace(status="member"),
            new_chat_member=SimpleNamespace(status=ChatMemberStatus.BANNED, user=SimpleNamespace(id=base + 10)),
        )
        fake_bot = _FakeBot()
        asyncio.run(handle_chat_member_guard(SimpleNamespace(chat_member=owner_event, my_chat_member=None), SimpleNamespace(bot=fake_bot)))
        assert fake_bot.calls == 0
        checks.append("channel_creator_exempt_from_fast_ban_guard")

        print("\n".join(f"PASS  {name}" for name in checks))
        print(f"SELFTEST_OK: {len(checks)} regression groups passed")
        return 0
    except Exception as exc:
        print(f"SELFTEST_FAILED: {type(exc).__name__}: {exc}")
        raise
    finally:
        db_session_inner.__defaults__ = original_defaults
        globals()["DB_PATH"] = original_db_path
        temp_dir.cleanup()


def main() -> None:
    """اجرای سرتاسری نرم‌افزار، ایجاد دیتابیس، ثبت هندلرها و راه‌اندازی Long-Polling"""
    print("=" * 60)
    print(f"   Telegram Channel Manager Pro — Version {BOT_VERSION}")
    print("   Role-secure multi-channel publishing and scheduling")
    print("   Creator & Developer: @OUNEN")
    print("=" * 60)

    # اعتبارسنجی اولیه توکن
    if not TOKEN or OWNER_ID <= 0:
        logger.error("تنظیمات ناقص است: مقدار BOT_TOKEN و OWNER_ID را در بخش تنظیمات اصلی بالای فایل وارد کنید.")
        sys.exit(1)

    # مقداردهی اولیه پایگاه داده
    logger.info("Initializing enterprise SQLite database...")
    init_database()
    logger.info("Database schema initialized successfully.")

    # ساخت شیء اپلیکیشن تلگرام
    builder = Application.builder().token(TOKEN)
    app = builder.build()

    # ثبت هندلرهای دستورات متنی
    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler("help", cmd_help))

    # ثبت هندلر مرکزی تمام دکمه‌های شیشه‌ای
    app.add_handler(CallbackQueryHandler(callback_router))

    # ثبت هندلر گارد ضدسوءاستفاده اعضا در کانال‌ها
    app.add_handler(ChatMemberHandler(handle_chat_member_guard, ChatMemberHandler.CHAT_MEMBER))

    # ثبت هندلر پیام‌های متنی، اسناد و فورواردهای ورودی
    app.add_handler(MessageHandler(filters.ChatType.PRIVATE & ~filters.COMMAND, handle_private_message))

    # ثبت مدیریت مرکزی خطاها
    app.add_error_handler(error_handler)

    async def on_startup(application: Application) -> None:
        """رویداد راه‌اندازی اولیه و اجرای تسک‌های پس‌زمینه"""
        me = await application.bot.get_me()
        logger.info("Bot successfully authenticated as @%s (%s)", me.username, me.id)

        # راه‌اندازی تسک ورکر زمان‌بندی در پس‌زمینه
        asyncio.create_task(scheduler_worker_loop(application))

        # ارسال پیام اعلام آماده‌باش به مالک سیستم
        try:
            start_msg = (
                f"🟢 <b>سامانه مدیریت کانال‌های تلگرام روشن شد!</b>\n"
                "━━━━━━━━━━━━━━━━━━━━\n"
                f"🤖 <b>نام کاربری ربات:</b> @{me.username}\n"
                f"📦 <b>نسخه نرم‌افزار:</b> {BOT_VERSION}\n"
                f"🕒 <b>زمان اجرا:</b> {utc_to_local_str(now_utc_str())}\n"
                "👨‍💻 <b>توسعه‌دهنده:</b> @OUNEN\n"
                "🛡 تمام مکانیزم‌های امنیتی و صف زمان‌بندی فعال هستند."
            )
            await application.bot.send_message(chat_id=OWNER_ID, text=start_msg, parse_mode=ParseMode.HTML)
        except Exception as exc:
            logger.warning("Could not send startup notification to owner: %s", exc)

    app.post_init = on_startup

    logger.info("Bot is starting polling now...")
    app.run_polling(drop_pending_updates=True, allowed_updates=Update.ALL_TYPES)

if __name__ == "__main__":
    if "--selftest" in sys.argv[1:]:
        raise SystemExit(run_selftest())
    main()
