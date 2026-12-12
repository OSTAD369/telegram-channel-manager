# -*- coding: utf-8 -*-
"""
===================================================================================
TELEGRAM CHANNEL MANAGER PRO — ENTERPRISE EDITION (vNext / Version 5.0.0)
===================================================================================
Role-Secure Multi-Channel Publishing, Scheduling, Editorial Calendar & Automation.
Engineered for High-Reliability, Fail-Closed Security, and Zero-Trust Workflows.
Author / Maintainer: @OUNEN | Master Audit & Enterprise Refactoring Edition
===================================================================================
"""

from __future__ import annotations

import os
import sys
import re
import json
import time
import uuid
import math
import shutil
import logging
import sqlite3
import datetime
import asyncio
import hashlib
import traceback
import contextlib
import urllib.request
import urllib.error
import xml.etree.ElementTree as ET
from typing import Dict, List, Optional, Tuple, Any, Set, Union

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

# Telegram Bot API v20+ / v21+ / v22+
import telegram
from telegram import (
    Update,
    User as TgUser,
    Chat,
    Message,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    CallbackQuery,
    ChatMember,
    ChatMemberUpdated,
    ChatMemberOwner,
    ChatMemberAdministrator,
    ChatMemberMember,
    ChatMemberBanned,
    ChatMemberRestricted,
    InputMediaPhoto,
    InputMediaVideo,
    InputMediaDocument,
    MessageEntity,
)
from telegram.constants import ParseMode, ChatType, ChatMemberStatus
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    CallbackQueryHandler,
    ChatMemberHandler,
    ContextTypes,
    filters,
)
from telegram.error import TelegramError, BadRequest, Forbidden, TimedOut, NetworkError, RetryAfter

# Jalali Calendar Support with Pure-Python Algorithmic Fallback
try:
    import jdatetime
    HAS_JDATETIME = True
except ImportError:
    HAS_JDATETIME = False

# =================================================================================
#                         تنظیمات و پیکربندی اصلی سامانه
# =================================================================================

BOT_VERSION = "5.0.0 Enterprise Edition (vNext)"
SCHEMA_VERSION = "5.0.0"

TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
try:
    OWNER_ID = int(os.getenv("OWNER_ID", "0").strip() or "0")
except ValueError:
    OWNER_ID = 0

DB_PATH = os.getenv("DB_PATH", "channel_manager_v5.sqlite3").strip()
try:
    TIMEZONE_OFFSET_HOURS = float(os.getenv("TIMEZONE_OFFSET_HOURS", "3.5"))
except ValueError:
    TIMEZONE_OFFSET_HOURS = 3.5

# Drop pending updates flag: Default is False to retain pending updates upon restart
DROP_PENDING_UPDATES = os.getenv("DROP_PENDING_UPDATES", "false").lower() in ("true", "1", "yes")

# Scheduler & Lease Parameters
SCHEDULER_INTERVAL_SECONDS = max(1, int(os.getenv("SCHEDULER_INTERVAL_SECONDS", "1")))
SCHEDULER_LEASE_SECONDS = max(30, int(os.getenv("SCHEDULER_LEASE_SECONDS", "90")))
SCHEDULER_HEARTBEAT_SECONDS = max(10, int(os.getenv("SCHEDULER_HEARTBEAT_SECONDS", "25")))
SCHEDULER_MAX_RETRIES = max(1, int(os.getenv("SCHEDULER_MAX_RETRIES", "5")))

# AI Assistant Integration (Optional API)
AI_API_KEY = os.getenv("AI_API_KEY", "").strip()
AI_API_ENDPOINT = os.getenv("AI_API_ENDPOINT", "https://api.openai.com/v1").rstrip("/")
AI_MODEL = os.getenv("AI_MODEL", "gpt-4o-mini").strip()

# =================================================================================
#                           سیستم لاگینگ ساختاریافته
# =================================================================================

LOG_FORMAT = "%(asctime)s | %(levelname)-8s | %(name)s:%(lineno)d | %(message)s"
logging.basicConfig(
    format=LOG_FORMAT,
    level=logging.INFO,
    handlers=[
        logging.StreamHandler(sys.stdout),
    ],
)
logger = logging.getLogger("ChannelManagerPro")

# Worker unique ID for atomic job leasing
WORKER_PROCESS_ID = f"worker_{os.getpid()}_{uuid.uuid4().hex[:8]}"

# =================================================================================
#                       ابزارهای تقویم، زمان و تبدیل اعداد
# =================================================================================

PERSIAN_DIGITS_MAP = {
    '0': '۰', '1': '۱', '2': '۲', '3': '۳', '4': '۴',
    '5': '۵', '6': '۶', '7': '۷', '8': '۸', '9': '۹'
}
LATIN_DIGITS_MAP = {v: k for k, v in PERSIAN_DIGITS_MAP.items()}

def to_persian_numbers(input_str: Union[str, int, float]) -> str:
    """تبدیل تمام اعداد انگلیسی موجود در متن به اعداد فارسی"""
    if input_str is None:
        return ""
    text = str(input_str)
    for en, fa in PERSIAN_DIGITS_MAP.items():
        text = text.replace(en, fa)
    return text

def to_latin_numbers(input_str: Union[str, int]) -> str:
    """تبدیل ارقام فارسی به ارقام انگلیسی استاندارد جهت پردازش عددی"""
    if input_str is None:
        return ""
    text = str(input_str)
    for fa, en in LATIN_DIGITS_MAP.items():
        text = text.replace(fa, en)
    return text

def now_utc() -> datetime.datetime:
    """زمان جاری به فرمت UTC"""
    return datetime.datetime.now(datetime.timezone.utc)

def now_utc_str() -> str:
    """زمان جاری UTC با فرمت استاندارد ایزو ISO YYYY-MM-DD HH:MM:SS"""
    return now_utc().strftime("%Y-%m-%d %H:%M:%S")

def gregorian_to_jalali(gy: int, gm: int, gd: int) -> Tuple[int, int, int]:
    """الگوریتم خالص پایتون برای تبدیل تاریخ میلادی به شمسی بدون نیاز به پکیج خارجی"""
    g_d_m = [0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334]
    if gy > 1600:
        jy = 979
        gy -= 1600
    else:
        jy = 0
        gy -= 621
    gy2 = gy if gm > 2 else gy - 1
    days = 365 * gy + (gy2 + 3) // 4 - (gy2 + 99) // 100 + (gy2 + 399) // 400 - 80 + gd + g_d_m[gm - 1]
    jy += 33 * (days // 12053)
    days %= 12053
    jy += 4 * (days // 1461)
    days %= 1461
    if days > 365:
        jy += (days - 1) // 365
        days = (days - 1) % 365
    if days < 186:
        jm = 1 + days // 31
        jd = 1 + (days % 31)
    else:
        jm = 7 + (days - 186) // 30
        jd = 1 + ((days - 186) % 30)
    return jy, jm, jd

def jalali_to_gregorian(jy: int, jm: int, jd: int) -> Tuple[int, int, int]:
    """الگوریتم خالص پایتون برای تبدیل تاریخ شمسی به میلادی"""
    if jy > 979:
        gy = 1600
        jy -= 979
    else:
        gy = 621
    days = 365 * jy + (jy // 33) * 8 + ((jy % 33) + 3) // 4 + 78 + jd
    if jm < 7:
        days += (jm - 1) * 31
    else:
        days += ((jm - 7) * 30) + 186
    gy += 400 * (days // 146097)
    days %= 146097
    if days > 36524:
        gy += 100 * (--days // 36524)
        days %= 36524
        if days >= 365:
            days += 1
    gy += 4 * (days // 1461)
    days %= 1461
    if days > 365:
        gy += (days - 1) // 365
        days = (days - 1) % 365
    sal_a = [0, 31, 29 if (gy % 4 == 0 and gy % 100 != 0) or (gy % 400 == 0) else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
    gm = 0
    while gm < 13 and days >= sal_a[gm]:
        days -= sal_a[gm]
        gm += 1
    return gy, gm, days + 1

JALALI_MONTH_NAMES = [
    "", "فروردین", "اردیبهشت", "خرداد", "تیر", "مرداد", "شهریور",
    "مهر", "آبان", "آذر", "دی", "بهمن", "اسفند"
]

def jalali_month_name(m: int) -> str:
    if 1 <= m <= 12:
        return JALALI_MONTH_NAMES[m]
    return f"ماه {m}"

def jalali_days_in_month(jy: int, jm: int) -> int:
    if 1 <= jm <= 6:
        return 31
    if 7 <= jm <= 11:
        return 30
    if jm == 12:
        # Check leap year in Jalali
        # A simple check using round-trip gregorian conversion
        gy, gm, gd = jalali_to_gregorian(jy, 12, 30)
        jy_back, jm_back, jd_back = gregorian_to_jalali(gy, gm, gd)
        return 30 if (jy_back == jy and jm_back == 12 and jd_back == 30) else 29
    return 30

def utc_to_local_dt(utc_dt: datetime.datetime) -> datetime.datetime:
    """تبدیل زمان UTC به زمان محلی بر مبنای افست تعریف‌شده (پیش‌فرض ایران +3:30)"""
    return utc_dt + datetime.timedelta(hours=TIMEZONE_OFFSET_HOURS)

def local_to_utc_dt(local_dt: datetime.datetime) -> datetime.datetime:
    """تبدیل زمان محلی به زمان UTC جهت ذخیره استاندارد در دیتابیس"""
    return local_dt - datetime.timedelta(hours=TIMEZONE_OFFSET_HOURS)

def utc_to_local_str(utc_str: str) -> str:
    """تبدیل رشته تاریخ میلادی UTC به رشته نمایشی شمسی همراه با ساعت"""
    if not utc_str:
        return "ثبت نشده"
    try:
        dt = datetime.datetime.strptime(utc_str, "%Y-%m-%d %H:%M:%S")
        loc_dt = utc_to_local_dt(dt)
        jy, jm, jd = gregorian_to_jalali(loc_dt.year, loc_dt.month, loc_dt.day)
        time_part = loc_dt.strftime("%H:%M")
        return to_persian_numbers(f"{jy:04d}/{jm:02d}/{jd:02d} - {time_part}")
    except Exception:
        return to_persian_numbers(utc_str)

def get_current_jalali_date() -> Tuple[int, int, int]:
    """دریافت سال، ماه و روز جاری شمسی"""
    loc_now = utc_to_local_dt(now_utc())
    return gregorian_to_jalali(loc_now.year, loc_now.month, loc_now.day)
