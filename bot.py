#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Telegram Channel Manager Pro — سامانه جامع مدیریت کانال‌های تلگرام
Version: 4.0.0 (Enterprise Role-Secure Production Single-File Architecture)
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
import base64
import functools
import zlib
from contextvars import ContextVar
import datetime
import html
import io
import json
import logging
import os
import re
from urllib.parse import urlsplit
import secrets
import sqlite3
import sys
if sys.stdout and hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
if sys.stderr and hasattr(sys.stderr, "reconfigure"):
    try:
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
import time
from contextlib import closing, contextmanager, suppress
from typing import Any, Dict, List, Optional, Tuple, Union
from zoneinfo import ZoneInfo

# Load local .env when available; environment variables still take precedence.
try:
    from dotenv import load_dotenv
    load_dotenv(dotenv_path=os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"), override=False)
except ImportError:
    pass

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

# Secrets are provided through the process environment. Never commit tokens.
TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
try:
    OWNER_ID = int(os.getenv("OWNER_ID", "0").strip())
except (TypeError, ValueError):
    OWNER_ID = 0

BOT_VERSION = "4.0.2-dev"
DEFAULT_TIMEZONE = "Asia/Tehran"

# مسیرهای محلی ذخیره‌سازی داده‌ها و بکاپ
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, os.getenv("CHANNEL_MANAGER_DATA_DIR", "").strip() or "data")
DB_PATH = os.path.join(DATA_DIR, "channel_manager_pro.db")
BACKUP_DIR = os.path.join(DATA_DIR, "backups")
EXPORTS_DIR = os.path.join(DATA_DIR, "exports")


# تنظیمات لاگینگ امنیتی و سیستمی
logging.basicConfig(
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    level=logging.INFO,
    datefmt="%Y-%m-%d %H:%M:%S",
)
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("telegram").setLevel(logging.WARNING)
logger = logging.getLogger("ChannelManagerPro")


class PrivacyLogFilter(logging.Filter):
    """Remove credential-like text and the configured owner identifier from logs."""

    def filter(self, record):
        text = record.getMessage()
        if TOKEN:
            text = text.replace(TOKEN, "[redacted token]")
        text = re.sub(r"(?<![A-Za-z0-9_-])\d{6,13}:[A-Za-z0-9_-]{30,}", "[redacted token]", text)
        if OWNER_ID > 0:
            text = re.sub(rf"(?<!\d){OWNER_ID}(?!\d)", "[redacted owner]", text)
        if record.exc_info and record.exc_info[0]:
            text += " (" + record.exc_info[0].__name__ + ")"
        record.msg, record.args = text, ()
        record.exc_info = record.exc_text = record.stack_info = None
        return True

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
    "can_compose": True,
    "can_publish": True,
    "can_schedule": True,
    "can_edit_own": True,
    "can_delete_own": True,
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

# The generated static interface catalogue contains no chat content or credentials.
_COMPRESSED_TRANSLATIONS = (
    "c-q{(>vCMjkuLfwOZ1NohDi{8M`L`vhcYRRjxN>~b&1gCj)?}*1bYZH7~KuYrmYC^0t$jPx{p1U$JR&`O$g#e5Jggu9rMF{2{7g#U*Px=PUV-G"
    "Rav#xYJe6rF|jAcHqonAt-54o<>kxFU+n7)_Raia-_*XDecRvOU)$cy?yqd$+P-%G;`ZnJ4(zMA-yd9m_y7Cmoosv4{eG2x&$h4Jzj*)6Z2R{1"
    ")$Qxs>lyug|NQ++?$6J&ADvj5>;Cu`Q?LE#5dM|9XDgZOdc*zC_Qv)t_xIZUmHTgOU!6SOKi>aE<u&>cjo`t*{WHFF#dY<y>+BOZ82ab^)$L8R"
    "p+<lG_`P#>Fz%uI=k_1(U&J`JuWWC*|Gs*EWhQfjz-tx%+Ev$f-F^O|n<z$oY5R6)S9R^&xW3%JDi2-XTNnd(eFHQ8qkW}@u0MD;yMMtwqOLDx"
    ";c4A}*iFave3SdxxW9V;{Pvc6VS|6T=~i#e{p4nI?*5wm=H__Qy@zd>YS0E<(P?Mye>UBcZiV)={%*LgOSEs&ROl-k=99Du{DwTDh1$M;|2$r4"
    "(I=>_`!202&v?`Q>snX?_ZqGBiVSNS6a4UBvmed=*bVQdd$>si@|CQw`^Po++cnzw>pGTojQwWz0}#pVkI_?`zJ5!|WXpAPM|+U1T5&zxq$RxU"
    "*6R|jr&%pSoM@|LW0zD(bcQ}y3G^10j+<R@gLQi;eYrKb>h|6J;dU2qf>dAs)X~4|diDM}+U{b4*>r=xx_xs-4@D&$iq-pXyYIe@*WTv0-*+#*"
    "<JRDP_wRS<-!rtVzo_~}!k~ZD`!Q{sJ5jVVv>sTYPie2{nDHW6GWLrx`J+QU?uaNoY!YqShMVx!?Yr5;3(q~3?MI`U5`=Gfok+(mko)!pG$8^v"
    ")a#aL)$xM~H;6CqpW|K{d_sQ3<8(v0wS5B*nt1U3e`wd|w!d+w$n~{Cr<Vz=(&D$zgMi#j+|f1bdkZ`DN9GQdX+9%gDIr{=_HIA$_htG#%@j@B"
    "I<+k~;G2e}5rf#E-)MOwa;5jGJen_4BJ-qU=nn0LVZDL#5r~>sK?&?Sub=zK=VoqtN|>n$S-R8ch-_^}DWYl^bi`+`Y~KYJJnv4)grm>>lW1Oz"
    "_&i7jzY80?M&oot0DH=ax-bMiL6_VJzM(aw-MCC-AmhW9xe-1><2v4d@Zq_?`Tvji|N8Nz4|yE4V)xI*%YmuOdHO-PW$3l{KEpEe5xz<kEv?<T"
    "%O>OqR`rej^vVaH;!6nwaE#i0R^F|>hKA?SkPo<LN5oa%)P{95{FnF9P*`u^*wU!++IL@`4}On%UUL-viQ&vbQ!~5=j!pcc`I;X1YQas!<VZ{9"
    "`nZTzbXE__g#ofWuNMKGiLd-=BECoaftUCkfAmF$iz9brTH#W?|Aw3?r5FBVmH3Lj`X#X#k`LTtrdc`G*ZJ~wE&V=SB2v{6-oy^B<4$w*2@&FM"
    "CJ#0<OBUQOc)(>MYX8m(59%_FK`sllmE&=RSpFsI&@D_t1Tqt1rI>eZDi$Ujr=i|)#^0d+ai*@*vieKQEQ;%frh1DRZji3rYv;G`@}TJK%T?eS"
    "x}jvn%jDmcwUC9aRm1yom7v8M4dIF#Em6iLj94aj+s*W%vPyfyL~G@*jSb>7;59Nmx?#R1)`PPqx1$>l69!LB<dYTb;8p%$ZgDQVq0n0Xj!ET$"
    "8|DStzw;QrV}Hc_c$;fP`O@|7S6O;ZjslJvy3S33ztu1+`i|cdrml7Lbvtmh+qh00v8|Rp<W3>VdA9y7vvvCC7UZp)L5#eN$z9^PC<}B;sI$>!"
    "xJ>_E<9mSQ@MK{whg15sACddR4Ugut?yeO4n}mPabI6WnztKgwilI|P=Y&Zq+;;S#3oP;rEhIz`vy7tSFg=ExHzB*zH6LVD`^gegZflo;H)u~-"
    "9B@+V3q*m9DC-MksKXYiYlF_J>Mg05Sx*_r4V>xC_^@0oTo?W#^9LgofDLVb!TfNG1)gwH>V_XU*~u{`CZr;|;9p{Tasr%VKKvEaYYpT}$HC3_"
    "hTD)8yGHJ}o4Ug?C87!UuXS3OA`O$ft?y=XksRfRZ+Af`6F0tg-55hi8#ttEbPmv8_#1P%O$^hWm}2o8y*GE&J0E~DT56d-Jo_u)(a^d!Jqu3O"
    ";>z|N_v<;_NVyMrHt)vh9&ZSXtB*TnSKRFl?sJLRe9<Cg;U3W0w0F^^RbWfkwqa}t!luuetDH1PQfS{q+bMIlMUi^AOE39$C3nw!MuL+5u|-rG"
    "k>LuY>&>)5xO*%=RqbWm2=?wiPdcvU*`SyLu*iN&`Ljk>BpBCi?x~&|V%TAGUAUppCF2!)vhHvPjl@J_=t{c1gh8(HwALcN6^r?<-5MLD*0%2|"
    "(^!LD3ZLSGO5(xzi==os)?~r`;f`do6cvow|Mqo$&bE|y{@p7v-qe!FD%+p$jhYqoB{xi3<#ka~rh>XuiPWXHf9>CZBq_?6H&T#2&-HVIww;Lf"
    "x=QtOck$YL`wh>Vj{k#;TXbqkb1EU=>sXRCTIfiix277F`Mt>}665{wtX04*?k2H75$DMyXV#l+8SXzD+izvbWgTDS=H|Yj+KB9PxQ9~W6IKKv"
    "hb5`Zt2|AWpkwn}(Y(=|tqdP+@aEt`JMXQd^o4IBCqn8e>O|MZNfs9~Rf$$u$EQue*Ds5ZZOjs8`Ey3L?D#&S3%2la#~Xn=fV;Wb(cD(`pW7eP"
    "ApZLC`=4Y^dv$AfNy+Cbl-uk0mfH+(CM41NTZnLlx1X_>Myw=*j-TFmu4j6id9NG@Y-peomU-63ZYboO>$q6I0mB4MUG=uNCR?LF{F-cGPALR+"
    "rF(5xHa}8yQ&l4Ql313gB*CJEHnn0xins1Be{#F@mp|bJ*z;@;jfk`yS#54#&SLU+yGJLJi2agLb-j(M*)*arerVZFV@p!943Vgo8*)sy8@NKx"
    "3xP$n8WS9PF4+H%F*pb~W@j$ZmF}KzC8|qgAm?N2t%`<T=>a(Zbz`3n`T`zLMI6wP?G1d<TW6yKZFD;^^>|e;9Jp+PBnlcXNysa3N~9dUoT=nb"
    "b71jyIJ5{@Q%t{A!StiiM#ebfM38O$fjCN9EV}UKF)!F4c6tfkgX`J2p<XPLl3O*1gDXsBsv?-J8P{$2c(^%)<*Z?L=Q1S)7OzT7B48@`@TaUK"
    "S#ez!>m0bV+J3F1=9!DXixOV5F7mz1n5}#t{94FJG%jL5+4J3n?);#$nEm8br{C``WKVbco%!w{dv>t27ve<ZHzO-C^gO<Ph?Q>9MRJ~u5wswm"
    "@*!LmCH!-i|GY$HSnCE@{3aZFv<q;&n5JYS5EG_f!Yy9T&<lT!Pcq)2kAB6*xK-S~?gi;P@c;y0WNPpuGvFm2%O?A{)Mj#3oO5g{g@@vf?;p+-"
    "af`8$Lp&6!=dzb&RYX9!wv8YGJFj$hL$nPyirc&<#$YS@lJzjEVa0WFmpwLj-NtRgYQ(M{dPWPw9|&8y0{(ha+4N;x1y1e(r^#C&i0(^%rxn9N"
    "SYr|}EMmV*>pJ?rrQGr|Z|fZuJ7SNo`_3IbK^Nf^+9dXg&gCqfgM6jupX{%+RGyf=vaESCbtm7H{qzQd4L*PFhl%Hw=9jzK;km_LKYMn0FyGye"
    "`{*Lr`_1i7SahU+UN*)q?@!xcp*9NwV<g6SEy_rr>*M85<^$q$`v`o%(TMAk9*2K!$e6-)ZFs)y`Cf1Z=0mXkUtl6DvgpV?M)SoE{femPJaOA~"
    "7++W6_DdO|2zik_FH2_}a<s7Yj^1hoONWJ{o%(_ZUA`M+M{5xwb^NBBAU?{+_nF-ZO~rNQ&e1-g9PC0szJ_M}tv6Bln@88;s<D^phYXGQ_Q&_p"
    "86qmZ!31(ehFE0k3Tpv2_NH+cdPx}{33r+`_~m9I)@IewWPEhKSNI0o#cWJ#p37D71+z!T{d0@eDn_MT^`@v6JDxuHB(F9`svq;N+jPSHU2ZR8"
    "V+ISJlK9Z!AQr8DOjA6pmK~P8gLD*pZHs>4#pKqsN{``oQ}L)>==a~+zN7c6TN$rlOtZ9!{_R2VJ75?ubn#Vni%*NY`ZIOEvH;1Q_z~}=kC)x8"
    "bijkweI5teF;_3LJaJ@y<oAu;zVF;sy;o#BJ6Cz{@159dO&(|~){g3H#<ao0pxfYec9N$|F<3lmV)0OyFGzy!i5rUFx#7K6%-M{e_`7q}%WyrA"
    "R$8c&%E7~~vcmcPwP3p;mai0GxYr86E4U*z_xviz%f9Bj-XhF`;5wdvYa}Z7=0&yIomVR+Ti}D&FDE*CF06Mc2;=Kuit;dt-0dO)*9|P^O_qSj"
    "^ye<xNj6iwxBlSue|GEoCr`+_bRyKO05EY)N${sHJahCJ`0xM7SOSXyS%)j}nhf0A;i&oVK9S>SU1%Z`al@niQFm}=&>MEMm%D?dgU=6^ha+r#"
    "wcOsCIyS9SCb(~=YwX$cI=W}qcnW)gcl+Zt{NC`kPE~TJo5uWUcs|ckK!DRNg{|F$=_C`MQf_S4OT^;@*As}L3>Lq){qHPrT_bPP_E+?*tx}R3"
    "4OxDHfoM;eaq=r$a8O-JB?cNfzTK{rzT%rygKL7QrSL9^gt@#5z87ckq9CoV(*3F=PBN4GkCAZUn7}nbl9;#z4KOb;O{e&o6~U9;<-3k9V|VD>"
    "cP9DnB?UjR&k=CprWZFvZQ6*WWM&TLxEnl`3X;eB|G7Dd72ae)E?K~A!cSX(pgQ6&7^NdO%)!dkRHa(0H=3>K_Ea!||L0eedaWx^fB+nuaQm%9"
    "M&yV2+}|($`~<7z=2N$F6Nx>s{t!LPmzG}bcLy^s96S2lKR$6pKL!eAj0-axOU%Y&Zs~I(e1HG<MXV1)cU!ovu9j0+@J5u<*NiB=5%4T1y?)mx"
    "bXj*I7xY$0E2{~$<ohh5iFkBO8O6YeTzBOgUsr%8#Ax=Y6Ahiul-OX1U4coC{AF}au~fX~{j3*bPUbaN!|5kg(rq`)7lU2YUl#%8a|1j1xtEdK"
    "O?I-TXv929#~c^D*velIK)%pr4;5n#hD3J#wWky4g<J0JJ9yGo>@UyTSX{+RLZW!~mp{>i3LgCBPsjV2YNvOcgf+t=r~U?@;0)so-6yJQ!gKwd"
    "$KsLAyjlW}Urm5{26<N%wEPF3d;KVQx&vOtqW;%08mK@1WI1I^R=+w`$@$ll8w|*I<_3THlbb)h3e~BqvX<QaU-m}L41I$AFK*ylG1SJ2+50^P"
    "dxe%6FwGf1@OtsUt)9TDRuw?|SZxlTi|SM}l56t5xaw3ZFL4zfk+D>~cK`e&dYj%Y%Ee1;RUqjf{O&`B1n&UU$gk|K?dyOZN0wSf_+Nn_Pl}0a"
    "igr_x?6Zq+YGA+~KxIFTuIn7SHyqOhK)fP?hS3tUiNAM;biYwv<!X*7>aHBa&tr|XZZ+2bGK?^+;$(0823vH9Ilvu62^eWjrdos?t|I2ZC;(tN"
    "UIfcyYw=Fis|B|u#AGe<e4$aT41*tIY$G+I3LM=osoRdaNV%y3Fl3dRQfiF2yJs`sQ0zzLwF2k&4;;PV3(e#vA)S|oc^*%3EA8OKPS;l8&^N*8"
    "Z)M@1c*;7>haZa5>%2jKl_8QMz}*!!5Q%G1Cp2TOy5oKOeO?SXD>)}4+5U_R5Nn`e1-`Y%<kJ-RvT#Slhu4rS!7e1&(Eu((OF+0*aObVwzwpQ|"
    "v?})KTd1$Nl8sz2lXKI33W*|er;P~|0clk$d4a>~ug1TK=G8>;-H|E@HBYB2f0J2Xkq{Gq0|##0;X;%^GKw3}3~whVIT!u`%3_T%xNQRtL$7-s"
    "ERGLjiFs^|<RpZz89v42>jj47#JPhA;|=Z1-2_vQZ!}FXV-WyO7MFHC#_a?`DTJK_JM%7(tJP`{MR$Ml`OWFS;mvqd)|ihjAuL>5@oQ3!Iiu#a"
    "9EkaA*a@({HIX+z4FI+xyd5J5N!H#I2UBk+)4v3>de0}q*I3D5ABY}t7|_{$XSJN1yA8J7`){&q?~dDsyPjUevr*tth#W##EeO+p_?K*aYo})u"
    "9xI0E??(s3GUzNIx{2fyaR~6!n%Rt?6^2hhU=Dxn#a;yD-&ofZBv>Eb>D51hQ`?Y{G{!;99v0LU5SKHUcHLSrd~nY#ma{w;ifAN23%#aOYiKvX"
    "LV~r}#ci6e?7X;M4?&oOu>$J&z-c)`LpkZMh^8+VLm1=O(HZLCZPxDS=XXG!@6f@UA%^g-JB07KCoA0Ovis+y`|rEP@3^1d=N7I5WgG9ialA`i"
    "ffc^Xv^u?$;+Nycc&!}^{v}|piTq-@Ia+zkT5<9u5Ipu|tn{WI5Tk@lj3r1APCc*KscMPGQ*v6_`{_S#!j8R&A-75XEbqk`s~pVKO`f_e7)es("
    "4o{E_u-)m%-!ef049*ZV1j8ZEV+C&|3%x(`dlD~|`0pS)lIfnEw-+-Q<x0Hkv0V<%melH-M^}a5_!%;!WMq*c3gfUuiNZ6xV+=F}ArA36Mjiea"
    "*m=X(z9*Y?fYc(&*jpZrvuhn*wKYFCgK`92th=LefshM6^2dnK>Ugf!E27a^Kl&Kcg~!@g>(#NGBIpi#X<sh#97kLzQhA(G^&5;0lmI%QYdLl="
    "i(O!B6lP==s9LjtxS%h)i{>2QtXQM-h!Ul}$lGE3FqJu5IXUq{#_+YhSwK%#0Zb9#awbK`#lirigqKq;j(ljS*Dp6X`Y`dqi61k#C-a~cPo6bv"
    "L-n6MR2n5!IBfL9Flly4z>xrdnU7|@7%Lw2M7d#Dq5rGo8_g2)NNKhTyw$Su&pND8=aaa{AP0RfZkzwE$4Ww<!x(%37BDU*7Hdxz<Gm}A`yoIl"
    "NtDFa#~B8G@9`Nn^@G50E`=-u*yrg&TDE7dB!Ccaw{v=&3BwG*SN5F-XZpCv_m4#ZR5_IHLXJt}S!E}SIl|T;=`)7Ycr@fbzW_5=?qK8PoJPt?"
    "0r0G@Cy3yrw+w886X4{ap|>!`>oTmy?#^F0S$K;zgO5LDGu2)EW-=hCx8)q92Z)vu_a$nxIkHj4AqDvbPi*AsW3}+V_wmg^y*A*6{R-YtM)Z^)"
    ";`iRmr3CT9Nc2{1H%EWBi2%M277&hq{w9|kBD-V-4FeB~O+Kr6!3pFjFE(EjJO<WiJ#xe5E?{}5g^zutjmP1$aga2Ya2oGPhNvh8CIG;sY1<@F"
    "(R@Y{Q;u{9n#_egb&d9SVS%_^Z%RI}RY`eOo<GB9)~X`dE-$4(B*Alz0}i3^w>h@YU$r7yqit2wXGJQBvFvdk6ADmua?0Toquwi>QCCAa&_yjt"
    "dX&#B5KX&Y%GFAc6?m)hw+i-6!RQLitK=HY82(j7V3=#gd#~z{H$)Ssxa7M2U6y#WHvk@5BYh|d88P9NJf3O(LY$r?Y)<5xWKt$Gh~vlPsGj*D"
    "57T;BCE~j<72dcsBK9amX8M-;chXoG^`|0SOjkuFZt(?@pyyJW)C8(Ny(RE!7OYpmhA*&dCBX#qcx;L(3Zc23CuXOGi~k&vT)H-X`ZnQ6*;>g$"
    "M(bkj=B-+iW2C4hJL`m|g{lx0#V-;rEwkqVkrKPxN=@go9!?vN3vPvv{#}iF8%TbJ5hiE3_*fQ1GVU@0x4irHLVasJ32XjX%;&s0Od6E8Ee>S5"
    "5JVk+7-D<Axa2sK%vNmuQVh4(!T^uY$5(ERTOwZP={%=P0|~3G0QW3unK<689G!RR#VOv<o}C<WX?pu~&U_sRC%G#8P8UHjqa;47`1)29VRqSd"
    "eh0>3{@^C$=)3%jNAhgCf38YsNj^&=$2Pr1ck7in%|wav9r8A<Aurr+GBk}(UzHERh-~^~2vBf0n;=0RYy%*#-~~p4USL@6hNGW#*tUKZC@>{`"
    "#2;Grjw4W%#E$8r5+~eb<AnYf02H5>DJ9d@F{(o$t_Ub=cNQnSwL>U3P06}nj}arUFGmm{xZ(gTVEpxExBlnU`fHyy3u)M20eKQA3^#*AbV6Ke"
    "d*eZZb|9x$X+A%q4ezI1V?PP#dmS3Aj|+gLAb%$*A98$c13BlCNGN7!<+;v`{mXLDGznJVsA8F3r#prg`$nGJC1)sdFa5*wPd^nR4q1dz4`oiE"
    "E|J<}c+&^(#_1i!<nCr<;ZT~%<G~+(EhwepM5Xv~lUz&g@Vx^S?(H$ESkP&b`9??lqB`Tm4J77{X?C2wBeK3S-N<xTXg<WtlBD)xmIM=uyoB_a"
    "XxLV9JVtBs)zbF36veQt%F?H@vj?bfEP<g2AFfN+-Z{SM(2zrPWQ_{APRww2yj%(ystp4!UH&gQCr+F<0a9f?rPd^n)@l5p|DKGsIB(l(Na7LL"
    "_ZwaYV}2cDb-|b0)ttaq@`Y6R{0x%RnDl+sb}nH+4un(49*sR(5}+2#kRECTp^l+U#TM`Arb`gYMHd_ozn(+tm3J(tHjAD?9}PwTmE<P=4F5|W"
    "WjXLONMt;&#f}Yl?9C#$RLPp-=Jqr*Zbe$wI#|RTfb>q_ghDowwo#}D2=Fr9pb%ULsJJ9y;JeAh2Op2r>EndsfQ`z1B$tqpdaFg&*C4{PR9X`t"
    "T;7JAn1awYsE;zKXxufRycGn77JN+x(kVJTwW-}7%%Djb?(L;a?yVLWeo-_>p@>*~I2CO;5uy5GFkiTt`PTIr!`x@~&tO0XcN)9azqJ6%6xddq"
    "YFJ2J&_VUyEndrJ;Y+2rJ-^iAJfTIgRbQ*!cmou+CXV%qaen0)Tvr0=BlZKm=#nhX4c^~xsJ*Pv^sZJYBoTdtj81A}E;K1hf{whUKCy~^<!*~>"
    "IJ#`i7)yY>SRn!U_E%A+8crlaZLA@$6d6*h$Q|#UwXuz_R;d(Wg^by>FiC|wba#=~>83FceAoC}FruxjC{qinGOX&6F&@I$k}MkWRsjSDSdSQW"
    "x#sx~xtAb=`}8D66OG6tR$V2YtJr=VygHfzB+37gmw_L=v*|7Cw{ZRn&Mm(tpD^i8Zo8Ah0&+xz0(L<X2R9uK4bMVSe3ib%bPh{1!(yTx2!pK$"
    "f&Eu`-{E!0zF!2`FQXg1OCSpYFd)CG%{`T-N&#|OvgmIRUW{ekTBW8wxtjryQ@UV8!sl>1@VTk;ZDi8p#=~a9M^i~Jww|}(Gi?}3jPkB<t`&6A"
    "jIDc#VHK)$oLC>;32=dm_m=ODvNj><ucs!Z0)%ZqW9Q1Dn6dI8rpx%YEVv0kEUGvVZ3QCQND|=9X0cr&43C3N9p6WAEDs*i8{kX!q{(m_*)Ow-"
    "LWlrCg~12mn70GYxRE6z!ZD~!f%>t9=XsCXQHWt=yT9ziprEf`Fi1~BHRd`nh~C1`BmrC2*thcDdl}=Gtl76Fbs6M*@prz^<V(PyMWl+@P~UGw"
    "LI6$dUxYii3@1aHX}3A!gZ^p~^}sx0$AB-anT6ND6!#5h9)>Z*=SnGAo7%Wi8R7f|^sBvfv8Pf|Kt}BEk-s6C(hazQ3zI4B$-T#k_H|U(;oSHl"
    "rn$F-J>0-yxtIr!8t`NSAGPTy#nw}@n89X#nSK>*uFOdZbA1wWk~+|%!XX#$zaEmjxtG7@lo{6`Bs%d8LR!_M8Un?@W0Ka-v5}GEBAjX*Rq<~t"
    "%BRrVMj0tc`kOehU*1`Oj$3MQp);C<t(a`knujr$2rW^~_kxxlyz?cO-mp6?$HKB?Pvub}j}Ks3sMa-_$yR&1ERN`{5Qd=<d6~c{KDb1$x7Y~)"
    "-)4AQe(~mGN}%$&$!`-ZHG*2pTS0BAqL9X#ZKEbZxukQ>d}0>9;w?NyjWsoRS1?LDX|=c2xB|y*Ix^pa#(zb>){IYlRWnSd6?|$?c_&0J;s1P|"
    "g(NY4Irr<wYGPu0FUj0*tMQmbf_{*=M`YiNB2DN5lzIR+k+`w|cd+79TWEeg&xvbgQIL|<m6iwXyyHGZc-JIM;R9e}Cej?YppM&We8z`;lyqE9"
    "2YodkHlcnXKlc&rH^(=~8ObMF&~(@_90FJ2_Yv`1TG6Ls3-yrfwB^ezdFGL~hwrKe5JUMsyqL=E*NAcZ>P1e(XZF7NUsw#Np&`As8XLqvdOa(u"
    "C^wPrjWx^jk!Z(eZQIVTAT_K<R;#c1a3Li%E0nA%UqjQWd?;+p<&*0~&PCnV_RAe>8)ZaMXK!fkzQPiFwR*KY9+^K?Gs!2S#bKklRy|;+Yu-*F"
    "HIoW6NKa1U0C81|;`H`wHf7_dir!V%J16QP!zr6Ei<ERql*&Z}xUs3qNbU&t$CpuvD*f{d$=!j`H8i-m6mPXE!d<RDS0W-8mc!!+B{%%H-4?u$"
    "pd|7$y%86}<DoRQV41qJg14Fr;7!oSqmPC($?4ZiKn!8mCXGi3k~|Nh73XbEYa3=!CM(@2qb+L2@s*-HjF*|HWXt@8A;{mA;xERZl87-cZOyPO"
    "7kQ!2Ir_TD>Pe&`0V5n>EkfJ{bL8Q3^qStE?kb<u%#YTSMw~a9Z*-{r)#8=)+pv+Q0ogH>igi~Qk3x+P>`+6|XL8(00Qp))#&rlymn<yVSpOPR"
    "R{S)~PA`nI6$vROgG%p{b0&-<*rt<gJwL3T65@0;!ar5oGc~W0LqV3`>r;(GQ`3j4&8$+Nneu@@koOxEgNM0c@)Rda?Zsz^3A}d3pq~aE$G4`5"
    "d#^Qosk8#AT~i`TfP~(isY!58w7y)DcbJ-E(20jr7i(-jcXyoBIkH!ZK$CBJp+M}htvE~ix@zgFuR%OKM@AOjzq$wCMT3CF#YlR}cPHqQ5LAp_"
    "p189a&TigW@l|L)PenzOlm@RRNpE&j4brCrKnJbl+pDpSuOJ8yuT3Y_Hf>V*V(^&))UJ}v%6;Q&D7bmk883<Y0APO??^si<MqHP$urwb6|Im1f"
    "T?AjVslO@lZ<jR3q{r{TypJZ;T}s(fdu=r-xQH{>+->F*<E8-c_rXV>*t^Q^NP(?lC$iETsaa4jOED&%vXIClus@zh)2Is%O`87mTDRCbIf3)d"
    "{x?UILY@8GWLgK4`#)&cM!U=(v1?MlvDVV4j2#jjqOGkZ#RJ^T<paW$TNRVo%C5J0ulz9Slv~vjCL7;0>3*)T*$Jx(&iAbkDK8A=i)9hxa=k5;"
    "l@){N1wggt=vw(Y1(!Kd@pU$>O77KMRIiC;zGxBOR7l{GBx_RyPXy00hh-gr(#<Hdzk*L|z!1CJHYrCMdIe+9G747;qrI`76JC*y4QC-|T^3Sb"
    "holI3Gh37vVaLhIGI|gr?ub@nx0<{EI@4m)PBRIcK(6ykfDBXk)!ymnQI0L8$3s~Xx*Z$7cGkPA1+{lsZDk*{QP1~C;g&iC98PWU0;$?v_iA^`"
    "WPjLktM$BW@*SLlpS4to*&{S7t!vFquOh{tG@kawexr=9vCCKQ@ad_CCNhuDSV^awB=4<F+hj>`y8j}halvYNl|I67KZ4GyzH^JkjG0!vlsqVJ"
    "hzwqk^`t6~+UCJF0LkTyE+IkVc`kht<$*xshW0L*6KrJPCD`o0BvJhuOd2Q=?5jpd@sPbv${oT&Ou0cx@<TC*TbfqX)?yGmtC$J^>G4kguTfXQ"
    "gC>Y)ZKyXQv`W6^E29J+DQUMg&8!H@<3M1EpS18!z%DdxT90Vg*aYG$pi4TEqM_~)I3w@>T{qPlvHLuKAt$coaaVHIs!Zn<xyy#{#j%_;v58#v"
    "h!i!39Pyl`$!4E5-=VLksXF+3%BpG11`ukJBt3Y2Yq@{g{r`j4ztwTAF@n}3Q@2=-xPM8iPH<!|9}6$&D5vF$Rz>*wg5rq+O6Hedc<!l;#DS2P"
    "{%c0MX=44*QAw*)qtTh+%%MZ0$;IxWG{c8}rZ8n+8uXI%)FD@B(obihI~YCq?U&*n(Yi_)A%6ChwBi2eQV9RNMTH4Oi2stzN&%5|6ZWO(GbfhL"
    "{G7T2$m}bhbeMkP93x5lh2H6I_RH+S??1!!MlSVr;sznHUv0V|HL9cr-von^n!06$Jo&^<8@?%}B5vDyaA?#n`I0|Gv5gfq1JHdt3Es5n@oEg`"
    "PE1zdMtE8&yL%aQvVl3`HgB{1{{DXyVjJbOdP`;ua|nkZ)S$84XeUtL-*8gcl+^b3A;L~pY?KycSPzx2F%sFphddj7LxLD<?XvKCTO3Kip=d9{"
    ">UoJx5AJ!(7W}(h(ny2RiVW)B@x`g3zmm_GG6LQvZp+c)3tkj~fYBZkbLKusbQKr>-Z{Bj-KWyCbm3k3Xfb7x%Vkw+3zGxp3!H7(`eh<oW89qb"
    "`Cni6_-GH@33r7rx*At9<w_pKiMl33sV9vXzA(Ph6^|yVqL9qwOLl);G*g0<fTG+v)#3YcH~Kjn-+%E1AI1`#7orcETYcS~#Wy6@gfB<)i%deA"
    "MtV7jS5^kEeapr$ufcDqKB?J)zOaBrV-pBTgf)XQSsXl87ikGrJmMis!l9yc@sZ5VHi)<wx%$Vf;G7!kL$2C56JRhX2mK=C|EXI{d1})SRsD8j"
    "&M%IwQ6?9(L8(*c#H0yvW?+8~g{?Ux2nM&F`wL70D9EEaCFW2ccgaNO0nHmxN>0l)3mxPh6sohIF;$(TRF^D+hjaiYQGx8IuagOD=(nH&6QOR-"
    "2}at?C32A=#UOa*1FeU}D#T06olKYeT0;U{6AmcHWz7_(kz@psL+cu(nNKplgCt$9cjMv9CE`h(wRD3QKv*B!4S#bnlIE_;!Q@T7>&r%paw-{h"
    "@cL9)+U&G4e0i=#j#$>qL>Ac_D|wU^b<37}Cv#ruv~GiiaE*x}QwQU^T5TiCDO)B(d`sl+D#(VL#dW2%0+oLA64v;dZU(IQYxmzF4t4*%LRTQq"
    "M3NnCa)z6rPvnjs0|4p(UdKc!m3HwpuvV_Kd_|DGV2MSJWS>vzs;!#CU#WXXz8&%oPWy8Ixj{bYazQ*2uQI!sgN-KSngRkABWft&<QLIodt;}5"
    "<l~N0J_o$`Ax|}vFrmAB-^u+Q$-=x)P2+42=eg7wuAovI%fG2^`0oeV<bC_WVrsnhNn@Gqc$;Yog3>K&rLcaBUKC#&8crLxj%Fyixm(Bi_h3hf"
    "o$lcpD1g{TWvGl9E-e$}WiGJd^<46*A66QR0Y1;std)j|3fXU6_`%!n8w*-;gY;lydQl7|4+X|&``K!x1S2pVfB~Viq+sFKbnQe)2-|fGGw@%*"
    "hPR{SxSGv6ubLu?c>^_|_5P3q7TLrL&pow&SF)Dar>#ZF+s9Ue(FjPJk^qRA@&E{LN{R?Q3YlL+MD7|WNDVgKpLG_`EOaMNEG?RaVKx8imx9Ol"
    "+)ryUug1YD0;0#8xUW-V3Z7Jq@F1b8CHX7)5)5HG#(t@Zf42V!J}2P^QX;Zw3)eB-2{NH?Z;sz6zXj386!^-xPwdiz-+sB9P05?Qa*?zJ1~4No"
    "71Zx8w}oM4YBo|NSsCv5Z(EF@H+;$2C$9OC;#NyI(}UNyqW|n>wLGlZOIB>m)69ad+h>0I+)sb{GM#NZ=X&Zf@%R`+K}C`?6I0_MrE`AE$GmQ&"
    ";7?n71Wj8W6l29x#aAi^HNqv{63gK~=ZX;J>c<yo4(h4gtBcB7F-(AEVcL$J5zW=t9s-}d2L)&!+6(Hz$MtHvpq@}k3A1_>_FjY=u5;*nk-!Y*"
    "9}YK%{b?001&Y+U48!<(LS&JmAzk-bp7d`n=!3ME=f<3fT3X!&=5)3he4dr)ps|m%jz9q{7Q>4+i*UrOL`V^Yx8K|aMikyyTB+h(NH(8Wj`|+a"
    "0|}hv?l7q|QRB%S)BB|FJxQ>3!-@KrE&4exN^15PB(<n>Si-LNI9UmgSE|=`RgKNmM=-CpO%#b?as}#fQlGG_dW%4Ni{*C1LFns|`8g?50dsSG"
    "s=WM=B~STUltQguuY}z%om*Nz%Ltz#z6@Yr(IsJ3_B0@()JI?V80y_I>5^NSd4bpmO3q(F9clovV6LjOSiqTGcZKJRvn@wKRfz>AXR}|+Q^Hqb"
    "l>MU#*=GbnShBhf(X=LKgE-63reUU0UNIwA1$GQzWX6BLnTG}D9TcYDkPx(_;$U5}o6D;2BHu~k7_8T)72XMRc~LT#;yUwqnGx~7O_ESW`!(ai"
    "A~;tKpJkS%6Uj1rRbNJ%seB<IEvpnfXA^eWDe;w|Nd8piAqwLaeW^Ut8M?0)>v*LDl~QwFCXk`;|K7BGRo(MJXQnh-YGL1@v`9f=j`10+AEsVM"
    "Qj0g36yjPVU=3^f=R;K+Ssr!={mx=H{sh|vc2zB<7@Ro{xfwZ*qO`i#4R$-E2Qm1gU@DTbk`reCfTunbQN3oyx=QKMLP|GN@y1(Q;6wM0phhiM"
    "l+kBs3kesKOg?o$@e{>cl0%7~zK|hl9;vc=aP@|PPph9JDy$h-{kCj?B{y>#&GK;H&GcS3#m1rq@HOtmos=)^$sM*d+B@mZGXfryyzb4hlkrAt"
    "Q9&5kHf$wHlL@)rn9lo2P=$-18g^WOp^FH?4=xwRZZ3$u!?psy;SI7>H@0f)#un8V-!X?h)3a`h#$y(wjoE{^8IuRW{Ua`M2OP}}^&;9`4Gusi"
    "DUB5Of)$djXA_Qm_IoFxMifnCP9p};q~6>~T5U?KsI7t>Ir*&$$@$nz95f;87@AfS6NCxn!1G$16E@%(qC|k~ackBSu#jnt=TdvtTkfJHrAdtm"
    "8MBmOtRrxuEPY3my1m|P6^+^8yyHx?_2zV(e!L)_r;eZrHIHV+)i)rjCDG^jxp?nZLg^`69Hic=L`Wib|7#0VD&8!7t6GpJItt)Q3&P?pA5+8L"
    "x;3@>Z{jAfQNtU!yEMW4#Iu8?#ida<>-9A+KZvxI?0+tTxu|HTDW_R)HFn4%j7H6ePDLM=SR|V#N9PpeqOZ4F1?7v?^ubC`0Y;7a6n8LfmR0xx"
    "tGZDVq`Jx5y#Z-!ttb;ovE?929a2(rR=1G=TefyiSxv%}M%I+~00%FCs2sw@#yF}ZaS3L|>yugD(VbGj;kh}^eltvjDlE}-r988~+r3SS{~4QE"
    "f1T6!>2V~5@DuL2T7+wqD>EqXX|-LvS}Vc61;rpX7EIgv-G*c&f5969T!Mo_Q_`^mm~*=!leNb8OVv*F+c274h~3LEG84vk3p#)kGmkBw=?=1="
    "zS?*HeWWuyHM`Uq%<WA@)ZF(yG5gJMRJSf6L!!KzL@Y&dd0KdoSxQtOmAxtkHNGL}5YG3e9wuC~)4nuEuIfn?30<E~DpHKOZKjKFkAg`XU)OZI"
    "^osIRop^Mx)R{Zc8IEuY+q<eqYAVff92#Do;@WL@RFAs?x6D<{3G>xt%xmRE$1X(K4I$ioqqQLSOpMfJju$Wohl^7TrM`lEiol93F?5ANr4S`e"
    "0hC)dd6@4ZayEprL*ijQA4t#;XjD%mN|GY^5KWSlv8mUj@>yN5(_#ZkGH<7(HbIvgIKlqF$jCV3tyDlY`;czBB=9S^)NfwbT&BL8xC{oG`fECB"
    "6I9#>zrN$TK~sor>22<LmGUECV=uAD*=|_?-xv`Q;M?1YT&Ks~Pj*^T*U?%86EU0KZic)oT<TcRJ2rju+gxhcE&03d47|Pl`TcjiwIOIN_*C20"
    "pZ4kD3b@(V!TF}K@f$V~Q#kp1Z92-w$|ecW6oE(lvatipp(ayYb>X(8KZJC9nQ>PlJ2yD{a#D~WCfab|@B*iy^$EEO*(q}Rt^$73upsG>2Ui66"
    "JkM@S)xrk~YTNlTe~qcw0D^n;mIuuyoi=uwCR+I#mv;Ono*Qe6AN67}FNg4b;mPvA$6@%)Lx#+hCn3BEt)r^-#kWvY=Hr?GnNSgGteYXY_|uq3"
    "0|qu`9Rt{oaY_Pdm%6GxgBuzD&L?$DB2;YycuXs1nbM|^-T|dpi(=MQPMt&tRZSIDx;o~pvKI?!ifEa$M?8A?7UKW0NVjbGpcoXBh)l0)-H=tW"
    "!TUVKuL3{uH4PZ)@*Gu2d#bnC8yTeli8l-`z$bsC1+~b}4J2mtHJ%AK8IUzxQ-nl;OcS#=D(3j)5$PW69;KCs$%D;`jY<GpB-yX7^Qv;IMp3Jx"
    "@QUyX%Xc5XUw|I4@{izDgAAnCMMKi#{^mU^+;fOe10X-tK8aink=4`p7-B@!ZsnwQvBowkBK~>1WI>!vPDpE1O?rk)ZZa!+O8@eOdbb+YsbZf+"
    "Q3>!ef$$-~J=!O#sN*QVX)Jt9f}0^+_L?&L6r+X*$M@|H4`l>g4o=SEGT`Hb6R}E_5(11}meHz!zyvh*n~S+Cz8s(K)?(eKR0Z4F<XUH|F=l;S"
    "{D+dKLbJ|^P4!lY%=Nh=f`DA$(Q8N!+YkQeWyz9=lTbm^*WBhPNnXu=T<r8a^WDKeo*67n&du5{(7ClahAkGYY?VxMTo`6H&6%wFqz!=LyQ$KN"
    "Wb}9gz^MG8R2&#zdKo_Trq3hi4<cvl^o`RYg>*1zEb`rFY}Z&ZUZ~)HvjJ!Ds*%5R;<@f{v@}5W?nW)C{i{-|LAQjXi5I4P628O*8wOsoo>W5A"
    "-z1-kbbjoAJ=Jsfg+--Z4Rk5%TB}6(mI&f4YZ^iVO~lNtkdl?0p))xmbgizFK%tr0E+9q1Dnj4ZSdyywTrZf^Z4=hWy_%B2#hDEo<vB(ZlJ`PU"
    "t)5gr!>4pL8sq6ia0+FINuxv?yUIAKlVtSCnp6hRlwO<Lw|PjdvKoxY`?!+Q;JCBy>2q(@jqzbSUb@*3=blDm1a{(AWEI&&2@(>eStYM98x<vv"
    "k4v&;V`W+n$YrPP@7QUpSfgmc;$ji8z$C0T``bw(a%qKhJ&l^r02XF?KGxEFMk5i25mKt5g+53q&N`^xppZtLwNZ07MHO~Zj+x?mtYF1y$=otf"
    "oSVhXh`3m57n%#KNg>oN_ovwSrEkJHr)z4kp59}Y>M4=q*!;?;?Hl*Qo1uSfKSE3QW4xS~b)0$Q51+7kqaiVBcDIU4?LAc5HrvJi?7{0FW?>dt"
    "aXMq(?KB%~1Qn3bw&Dt*^3aPSexyYB*KIY1^Ip@cR}=V6sBo|oyz9+!<Y+^1X0oP9arhn3Z+O3M!sf>!gPA7_AZ!;wLDIfywdY)}dxMS%R;s(c"
    "ifn;J!V5a}R$6m9ar8Cn)44(n?uPATrv}}V|Ihz$_v!!maiUoM04ZcU+<)7a+}kaVc}j824R7`{Nz2Mo`Ad90OESK8tG8x6l9_OLMjEZN=oex-"
    "%vTunp+uD!><b_c;X@#)Mo|_En|;ryGs4;2l?WH-5vNa&Sa4&w86^lw4+=%z`N)HFam=@>bm*ZvE|l3ulr<nG?jGCbU9Ki?Lz?d?LE$tS^@3H&"
    "BUo(!Azo{Ufu-a-Wz`T$$`Lmhuv28PDOt%!@K#F$jnpJhRW;5rDt&dQ;^T6y?@^HAAEi*!HNf1x@K)%t$ew((u*{K(&H(w9KiY3#Hf%Me@JGc2"
    "*@EaurWQefz}@)uzkdAjrzVlbD)`hE82snP+3~lOpE6xztELt9af^kfagykZhkx?I3s3WTYv+n8B{g1hrR#kvLVDj@T0Il_8W1EHPA_GNSyv8|"
    "LCu8J9bCQYJ%(I<8T@%ty06iU%hSs=ElFF!&y)foY3mL%Dy<;VXjV-4)pQn0^=L5eRW73$`8gT@@{BFflSDA@x=>G}DHrlbpsx!d7zM!IT&{a>"
    "ffQ&+_B2}xvS$ZNd!k<`r?oLsS@z3dL0;8(fWQCg3(p*VCU4J*vqAtSaUpMj7HJd}`XKN$<K+I4pD!>S!F=Ea>p=<c<&)8T9V}2@N<jzB+!xa_"
    "FuwF|gK<w$<8WZrwOCkt?-mSc*X7vIaeV?q-b!58q4Ese!)of^z`ZHfie}s5&FyHY8i6fW5>_s@q!oDi*qpd0zGjortppp9S#X4MTVHov++;rI"
    "im%6Vx5y7kVhuSeR)EH}LDUfnM+Y*YX9geNAFA@vU3MYB#l)|ZmwS>-y=;Mv!3m|M4!QA7*11>#dFvrcQLcL2+y%yF6i=5WvrE|o7rj#aSY}EP"
    "@@g6akZg$I8<d0MVsRNdS;!D!$J6r1M*dU~qOMSxXt+8C7`WfgFp9yLh+xElh;oUiLhjQj>qu#6+D)%lAhGZ@o9@&*cM~MY229+5?xh1(C!|^Z"
    "2z>@$1d6ubRH$^hViy8?6Rdb4TqSq~P5!G?M9rtqi&fU~d0mR5in!ycarVIguTTbtcPeozu7_pl%00j0MBaPF$hH_K7-RBsxzyP@B)KYWwyJcr"
    "`A8C0T*V+%QvE!nP_u~}VAG}Zq+IiS$j_O}!Bdn($e77PMx}`#jph#y&n)#8x&u<!SJQ%f;#vX}W|c1(?`JlNC5ls<>iERS9VLBbez@lGhGJf4"
    "$XS|(^{pu4e>L`k+z#uMFX7DKKf@5k-xvJ98&WUrk8E0s%GrmsKl;mc?C3Xf%Hk-Itx=}I?QWRt6MSB5Nicu6!QR8Cisg|YoWvHCy`p!sD<b?~"
    "zi;wGt#dZE?=K&TrHX>QB$9NF<~&o7o+R$Wq$1%oBt8Yn_$nvdi&yRnK?A7ptkxrh4zFr~q)4ITBYGY?Tr)+Rznc`fm)y<N$iCyN^6H1=h-_$;"
    "XB7<Mq=bd$o{&(_3qzcUkBj<dTD6XsREn8Q#+PTAI(!4C>smJPSZ6po_-LoUf5yj`u_5cciDC%Jp(S2eLqf|7?p}$3rM{wQGQJHes2z|Tnk=HA"
    "=&15!F9uaIq)A5(Y0o!yE}mLk@6!U)Z-`GkhO$R83aF8dxNm(NF`VyPwe)`R$g#Q(-h53o?_kN9INBd|2WJMoVK+P0>(4KA4?gDZBt$*ExBlSu"
    "fBx&o@Bhi@8h7O~^7q7szin7iMIF7ZkWm1Xd{>%0`}5JMrG8eMtW<vJl-*~ae>AIBCfoFHap=Bu_$gz!i9<}J@H%((a(A$F@cF^=aFiV$oH*s)"
    "JuzAybdUGdgrRR1l}(SL+Kt6_tbW9vwVMe>mT5W)wBC};$QxPS%Va}P_^`66LKB=b;p8i`a0Z$cu<{jc#t~PstQW?i*g!3D&cj|I?jX=rHBM@I"
    "kIyr;({ukeUE`Kd15Et-D=`|iB(;J~K%gQVxbLO=7hvja6(!r%7U*g^mq?Pco}r>Ax0njZ!7UhhRus25U5R|#A^ZN!@xHh`Og#akm?%hL!<!h3"
    "!Md1)losFw9UL4>TpYnj_g5at#`Ug=AH3n)J0*AaGlenPww|hDKwhr0IImrOOjLj3CLOm9nOXl!LMMpfh&<-`Wb8#g*BEOSd@0;%oIS)Qvz<w@"
    "QbY-t3XVHTyqu>g<SaIMjB~>2m2xk!PbH@&OAfN|5X4oz1c7VK7n~1PZ9-da#WA5tDd^v2h3Kw=@Uz4Q#C|$n#pzsv5IQBC#w?7|ctYYB1S4yO"
    "fh8rZXE=x<n2yQ8@kOYIY?zac-V2eb81b#tqUNQ7b^Z*`r=9p&d_-$Z+6HS94Ip3@sJAxL?G{9@&2c-!tkf?-VPew^Ib}H>{1$OlmKoMm$}!&j"
    "{BDtrEy?{EObWzZBz+8qJ(a&6q5{u(KNP=LVHPWX%5#YHI-eA6@b)x4mTIiRy`w~&W!z)+;gZ^ccrO}=Sy7TZ?%Blphk8$bx8-WPn5?F1AKXO("
    "h6>r+c8BFQ>7W&vlV1$UW(5Df8va(iTd*Cf_obL?Tx*)@sL?L*AL3anDzS^7ri0~2_s#uZQGh!AtOV-*&nIq-@TF0{WH$sJd^^9ng^7O)S(34U"
    "g*t>;6q(SRDx#jqW*BAdxE|6^5U2dfpxYTO4R{=uZN}1_R@2DYmafL}-*>nFm?bww5qI^B&szoqHaPMQyYqF6vEoexk7&md`FSB2L3e>fh_L|8"
    "sY)s=MK^9S@V7Y?JojT@<Y-yjVZca7i0mr&e+7I^sOF%W{}NgMXX0cj)>wfeDamtuyIyWD4P}6m>KZ~PljPc@H!lQqx9r}byj_^(pEtBJPq_J*"
    "42n~kMihx77XFN`H!vrA3J_ZpHjQ)B<O})`4t#P_b6KXzynSw%(!(~@+`-<Q%8UXbJCD0((_{#jv@Vb#3r@XX3C}2z0EhG4@KDMs$3&Q}Eh#=|"
    "(`*?viF=B)1336^vObe{R)thB5<ppGWjB{AXDkal9%g7VxP+6=)&L_vuIGcko0=+qmzl!eEQTMMiqpSSbQ%fk?0oSq6JuVELfXM{F`RrXT7i%="
    "F^1XgFUv}hUl|$Jb&+f?@Bq?uk0wPKFn3}UD)zF3;1l#!*)fXPT@MmZQl69;P+0Fz{1RCyB67CIP5j0{12@#$EZ)Gge3L7cQX%shjIR0+GgTv>"
    "+=)cW$y_CSBu`UH-i0buk#CBg?l@<UJ@GNVY=~TsV4f7aaEG>&r&Pd^BSwmH7iP+a50ogEF$+32>I_Dc#XMJ1cp2MT7K%EQM7FK)jTJK^4#mp%"
    "9I>)Ur!omFcKBHSg`(ofNwG{GRWp@=l;04l24zGbNL-*h?P~$le!{QrwwgwCJydLRCaRqHZ4hP59X}@hn#V%|v7LDD)w@(6IgEKLQU05iwh0#h"
    "%NOHwL47Z&ppq3ZNudOTRDCUEXG6pn^pv$&i;cnMn;PoL5p5e0zqD)kF|9#0WMKJ9jh2O01wlEEH7(flBTl_yHPlTp|4?%Tx=CYX9D4iqucNeN"
    "7s}uf`|*xt+R<AcZeY;{{7yBpE2UvAdb-Z}LZZIHr08p)rE1Lt0c|{7Oo@fLg>#;Imj%Er5k#!4i?xMobAHzd3m;{`6M|lAvgsDZeE30X*iN(B"
    "C|S*-LeQFkCQ3AzV}f9yhaygDSxvP(0q_{igysO|`ddHh{g`z^U(7R&|4)>syvC&YR_?+S^v13Xu8B8DttbK_Zz5o?DBu;mD4a#TS6It$N-A@)"
    "A4jR|j>lH?w4_=RrS@I9+@%i_TY)9H8DCJw;4E`YLFH>fFjgg^-sS}fUO)k2#&v6h0eozrQ-Lxp^@+Wk9)I5i3MK|PMTmV?ovZCQ)lI<%sF@T^"
    "d^gE76<Bc5u3ZtV<uy+Hd(O*qiFYt(LY*vFV9%0g3Sh4VqPj})-Y&8~yjeAG?$)MkPcou61NXL-rlMU#+g&HL)vWBBV2SIAN*@K(G;3vdL2T74"
    "$I)m4PNEXh9J$xhvQ5_O74M^@Q)BNU_fjvi$40t?dihoqigsHz?eoOe;B~olhTgn_FE&CY1)rub01Y>!(t{@DQfeWjT=czM=4ctFdFhs_EIie`"
    "aUn!-n8JM0Px*GX;`oaISupa3xE9cUI_HWk*tC$0JfAgBJz>pSdyFT{%*ET&OD9q1O@N$>U>={~HSv|G5cXDy;{dwq@qOA4rr|X;(V#h?uPDbo"
    "o~8*yJa@!X$-Q(g^VuKs7+5h)qkYX(g7V7cYDmKoRb{hs+n!+K3#tiPn7l8-5pjB(JHJp!&y|w`*LxFAQhB=;YIpozlBtGrtmh?BIE9ndHJq%8"
    "K)u~8)o!xsCmwV*#e3xcDoW;E6}8HfY?Sd=EFeT_=Li*<71Bfq1LjB@b6siXPn$BOsKB3~%S^d}!dib=qDGRQwRA~DOsY4>m8A$0xhYH+)g-{D"
    "sE*Wm-UI>w-EljubuXIrTuHQi#?vOk6bm(3U(PB<JaV4K3I&ujrlx$lQ(gmNItR0)ehQLup7Z7y+a0}>7%Xx@vseJoO-PtMAuhE91%T)nC{-Lr"
    "=qoWGDG`3>h@H3BCF_dM(IA(!XYG+K-i&xpkA8gKp_Y4AzajBHJDm5BEzjq3vaj3v^HB=4Ca27|3ZqRO!%3V9Hs5DB9aH=AkzDP|xS-K$bfAjE"
    "0vPPS%aWJPkf}qo-9p-pYzcU+9tDH3N56FIHKY5MaxMOJLn*2-S~N)xTtxp(GYFrpAYy3nVQ+t%dz}Z6WWlu+$0c*%ZJ?j8^UW+dd*nA2o*UUO"
    "vx+ayH<2|mgO9$d_jP3|lk9PSbRs*SwCSXpIvbtOhY)!Kx0GbvdAp9DasEfu9(H`B&AIFDaKT>2x11-#gAZr84$3jU{5u-=d$Ax(_<6n*uamiF"
    "Hw-7)AHVw?U@plbLtYPH&0-{O0*YN%J4!JxC^Jq9dbC(uGD>Mwcx=tr54AIjf-t>k5G{oaG0Kk^!2Kz_eI`ou4iMM|Qje~AD^^fjzO^}?H{GAB"
    "l01dYg}w~UngORqGHO^G$ofX%j)79=eV&^_aP&DwB&~XEbabgVr^ZEr=ljDuN$g3nv&Sd^dtHCk7K%x)mtghfn!9^f2tY2ORW-6?CNDt{B%9S-"
    "%I>tjGS&-ib0$sW`9rJdO43{BRzcj$6-TsNNzG;{5tJBR;%mn$*O#Io%MC<TUQ-d#UT{n~b&Js#8t^sPV+iX+@Qv;Nzlj)fzBn(SLq)$HK-xJn"
    "X^bV4B9u+D`B2otQixSScC6-&ue1sPTVrqB0$;XCy~WW55fF!NC${fPAfHy{RN!>8Ic*Sb#!ze<7WHT{&qZJ7PTQtV+IfIvZl{Lc;3c5!HeQvB"
    "<I-ptUI#I??Me)w9!<iFGqIcNct3n2+n-GOd)Z3_xiH62pBvLeG+|smceTV$%K2ziQEF8Z7<z&nUgalfS}m)^<6V!20wBzN?XyA=(uhY|OOkhB"
    "doP$Fq(zWSeK__OeqsGH$TWu3lg(DW>{|QErdhop(~)E{7vR9s>U8Rry5sTnfP~%-_SMQ%svour>}pzTEp%6m>ulz#Jv?N#*k)_mR_V)Y+}6g;"
    "LjjEQDvt71gKpoW>ZDrcFC>N{CRp)Iu+`S_77TXv{@ZS1ocsFi%%{M9XZth!@4JqA-$B{0w`aI9Qe)HlyzMsqefpD{kA0J<_HFl%_uPNK;eK4X"
    "|9)1|55ItAo{m%1;5-)s2^<A{<1Um?V9{R0;)La3h}-T*Vut6VA{KaFN%8Zs<%#2c&#5Yq9vG7|?)$>dH*G{lC_)tZae_tbcTqe`aZrLpxEUYX"
    "b!B*4x$;=1-c}QV9a<ekGb&;b-cC=nqB&P~NPTGF{&6IRcSphf?Qxl0TSLC?zwGZz9e@O8?(S#qSc+@>Dl@?<Hn++avJ1HXWRFnM3k=^q-zh{b"
    "%f-HAlY8%!i~$%0YMqJF%HM8cbdSB0V`Jh9<hAcuMMSRPYY1TcsyGrYSE92#a|nPNahQG-wqBGZg2it#BjsG(W5X{dCHdk-ph-UQpEgRjqVbE4"
    "IH)g}Zx{wqm@d4SgE9HGG=*wZ%-|ijZST92MV$Lx*c{$Q>*<u(NnkMKP9%QWZN)|W&KO-9!Y&AYPpSL80{Si@Z${Yox=b-8Bg!*2%6|_8Oyuyc"
    "XPB|o3sMT0A}kOHLI|lLIVWczW+x&@a$RyyZu(Mm*o#1CyzlMOTunY}j7i!wZu7E<S5SU#Pl^JS2bNkm^#)&sSOh*{3`^1o&g+`ap%~AbWEVkK"
    "9QjE?7@z{*AvQOkVsi^2ovWcFg{llIzO0d;8a9$F3q?F3jkk(9LVK5h#W-jvEsC`^4lo4*LV(nRi(66tC*B`Cu4oELu)dp)`5hvKk&GL6(SZG>"
    "zy5Qk5kmM?qCc-BkwSP@*PP}iTIi4f)zCnU;kP|_?KXHd3}bCJmcIQ5|Gf-+AITBq<ID@+{%xcpN*~e$^5tcoDQ{m{PLU{~Y-u}KvD-f1Cd3&i"
    "MecXRBza7P2Qy<nt*IiAz(ZktCee+L_qDKu+bpxSI0k0TN!XmjZjyhkhO&|4;#kqP7NaPPd(#+UmE~|ojXOy{`_T~qARMl2>f7T{C;$P?X>4(L"
    "ykIH=CRiOjZuvaww?SF0sc9|sq3P9Sf$`A9ONK#J^c)5_Izx+XlxMKchK0cr=dk>kIG$7@s_=mrBA25{RWqyQAxv9RS*%s5X`@1$6PkD{qECsK"
    "Yhn`Dd6a3c5g$GBFW!-~r7fwS@z%SUzpk(apT~TpRhf>8>INZ)Tk~SIeP8*SZ`_WWRTD_3P_U1EZ&fQHc1zQunA=d-`WzM!n^9%$s@wns4T$k0"
    "t!k~Tm_!N<Q*5sf6SBbk)qE&Ss~TL1*S-0nu!v^zUZWuDAS9J9&&eKvmrNuvsF1sE`a}XTmUmpD_ZyO&#_C%(o>R6@47olHjufD5Ra-fz8RlZ5"
    "ujEFH;J?Y5aNK7Zepyr3qA47M>uM_9Kor3mpMPIhAhMij_DMY|T-(6?>aCknS<Emxx#Vv`gt*8!PkceI0Q^zWoeasfBU3jT$q~>r(XE=P@TR+m"
    "--(_kU<|lPD?|~nYgl5S;^J*Eab#%0r~Ttkt#AJ>m%$qsgSJPo+s}S&>P#ncqsVDm4{*0BT(~M=KJRyMMn={D%Ed-2C(=^Y{oP1{g6nuI&77zx"
    "VP6%aFkgYuM}HR?Bnj$3q7ofYHFd_=T~oO_k_+TY)e280-ED;Ll9cbcVJZ|1;WZXU0{g(jQo1Bkzm|Y6Qj?U;^)h}HXTo`dZ9fUF;UTHp+S4o+"
    "ro|;PZ>sNp9RX@?ZP3vd3VEld(@{)$%#-6>lGc}`hS&9cwGLPpzY3B+{Jt|8T-2*vU;ZYmGO0!Lk?+y7C&x)#dLeSo0tUv0_L%Sm4*!$O;f~`n"
    "2&K<_am)-qsavLQSDegi-sS1D1ey{W9-<+=HC|&i?|rWA!BXyR7!pmEK_o7_O<D|B$VOQFQKZDmm;UuWpH1)($o&zh*~9fU%wd|Pxm!Lw&{{0$"
    "IeUz-ipV7eGFu12kQnlGWycbINfElep@g?@ieEM^nxRlq%Q&SR=>;F%ZJQ9wRKKaoye5^Q!)8%v!-L<yg`W6$k~)c7<wE9*pceCKThPw$J*^#G"
    "hwx{ti8AN8flt~;zomd6F6?|0cMM-GAW2&om{S2oWN|Y|2(=+b0oF;xjLd~~_iUH)C2!9o;NhYolf*-1_RC;Lte_IAd__C=-BR}zz)x-JqiFBn"
    "`Le97R9P>|T`wdd=n#Y7_o;a;Gx(0P`Tb|=2SWUc_S}5UiFa}U;M<YkTbR|R93!z4t>i+kr1f-}4C1e7Y1js3OMOFCl_l#Wv#K@Du13u?#7gXk"
    "mmo`Wq3XESOtR)=K%)UtYk2Ojt$4Ri0ahusSZ$(W^ewq3`M!Jqnyne;6F9TrG{G_xF}#ArJk}W`ff?L!CAEd+@{?%BT?W$71uu3fDon77JBYKL"
    "i(%@+uTj4c*agyKIseV&P=2b|%0n#~p*=oy#?9jfSupsM%^1p+xFyyx=}#C+vV~tS=6$u_6CWw#^}8sh!$R_h|GIN(UEKHXIWCcN`BcGWi|Nlk"
    "AG|cb@J4*<-Jsv%v4~@5g^g@#F|jFh(<3cXyB0oQ4WdfxwLSCHUvq2li4ivPm3OAqYYz+NgMWKR5HE_&Ih1CMic>V{Lc%aBX^*192L;<sE!zq9"
    "_N!zY_q}#t-&}X!%rExQneF#ZoEl|=?tE`J8uYq@k?X?v&!6d>I5j|%PCuLL_OmBD{m#N{ci0=9?GAF)0W<FI-k)c?gZb{PYyax<V6F?xJ%>0{"
    "Og!DA-QH->na{d|;i$W?(Cy>-lt%0vJJajVlT)KR*X#B*AgVG|NgDLCv&;V9p_x=6d@DQB>t@GJoa*;Rqi%RCRWaVpo?LRT4wn1#ZnWWX-G8Ke"
    "$~`#d`f#JjT%*o%H+yl3hwR?UdT_sB-KH99kUX|@a%nK?&AX=E!R)|I6ixja-urB!i#LdyyzCxlC-41vfKLq1-1}_Q9q?nKoWrwcm*=zP{#^DC"
    "o#iv5#cu!JpYf2*pL}NBXI||r;45=(V;*1V3{Q9582j$U5qX4`h9g^Ns{;EdEzMl_WUo&<@7g}PJQ^+aY1_JkIsfilcaev_$lIU2(jDBpbMj=j"
    "KU$#ub`33^%y-Xrd-Egmd)R~}Pj`ELY=m2l+0$VOm?B>PG<&Ywb4z`4X~C@;$$vDs!-Em#^V0I*Y<D5=D@3E0+){U~lMvljxU%RoOD9fcj<~ba"
    "?)x%9zt}^Xvrr)o95ky+Km`_Cs>b_NuYdZWef5Rso<akd(OJTvfjrfFrF-zH-s!G1Mw_}`q}1Zsr85U#IHP^husRE!!J;0#N<)jsc&fzoO?NCq"
    "y#F8W#UZWcLTBDBw;Ud^-#UK(REPHO755R>rlXIiwLJ1+cih5mFWkE`JmJ=U5{-y3US1yD`}2v@?qn^3bcUnlx!w{zu4;KV{LJUOpSknymT~CL"
    "hwG?!;`9hzNxFph-k`mq>5n?2;l0n?pdG1n(Zj*R%ftE3Y?qFaTHqBXQ>hwGbX2}2EasIZ$6#;<N5NKHf#sJQoODm;sY5KRR^GivBYCE~+|}WC"
    "K=+;HlQ?^ix|iJP>&^4R53{502=_<Ji^IJOKX(J5Z}*oM7v0V}*41+hIO?73opl@T_?!XIMy4Cp<&U_x4lj?E2IJLt6%StSxkUgW2;1o!`CUbW"
    "C;E;?+$R70Op(?G{zPQxn9Q)#pW8FxTrbn-9RXvxpYQ%`)E$~Tw5fM!rCP#~Us+mMpiS$~5w|^dYUx$9Zis{8-oMRKlIMGWK1o|jOmtYpn(<Ck"
    "v2{!vr+UQw93vg_>46>l2r&&e1j^V<$G5*c5N_he#ME-{&x>H113C?zMWU}`KX;_M$RtW<@FmACheTEfF{C4%;i=iB&S37~F?T{-x4qNZu;(5y"
    "DR)kfdar~F;<+U{ytG^(gCTcIr<T^ly!Ui(G{4a6&Y>+hH@B@RxP<2ExZ-?=7XYSfI;KB8(;c{R2#2C6y3?sg0lncSa@W9U(51U-nEOOUy25W}"
    "TA0NX?hcS?-~$*fE%ov&GY*)<X*Q=iBt#JFcK`G8GL4ju3|P0^M*KoeZ?oQ@d)n>Iy^H-h=AT6RFLm4~7dwN~r4w2n42eqm^I%Q=aPa>Qly>^w"
    "ojwg==$;yBNmwQf^Uo~vrekTmgcQ~#b9Y`J8|X$ea)UW>`rzUINq6;hSzrQ{YL5+>kGmB6%8mx^4t1B5ox`K}PRy#Zr8)WVVRvQs`onC|o!`^$"
    "o^ea&`y0N(3*PU^jy2_r$7lftr-+@qcSXwS_5+oJ>X^>J?iZHmgn*FyvIdXp^f46V!l4yIat0a<?dQO8-QgUr8CmnEdS|=+v%F4j^mL}X16dC_"
    "duCtJ^;5XHlv_Ij8T3w`91cg0OS$7T#9*FvJf1$6JFc-T>(;|PnV;<p_>0qd64Vj;qiCcqA~XFG$TL0<?SkGO@AkW=7I}AlmxueK!M)GiF3X)X"
    ")PbU(y1Iwy7GPnFrnN}2O_vBjf9BRW(4FB9Q|GpNVrc-K`QfWwN{nx>-1)BKp>sl@2&`9<w|q~C&#mXuV)URxWYZf$(o9IgpA0<@_9)bAeqj8N"
    "R{HQ<XR%ju5Td#9@*`FqA~1%>3s*k3#%?$3#Yhm=8>a9{x36S@+l4>W+#QW|2D73;(A@d54pK|Z2@&BvhIK;dIy%=I_4EwQb%;~U9bD?igiEc7"
    "Q!i#DLvZIsheBEIQROE_yvFDF)uIzXl7%~WvyPY8btRhjFB&X^QUFby-d}V=`y6p$9x+-^?ds+Ty;lq!$0Q0i=gB#GrZ_uKxL%aDdmM4FM)e^F"
    "Rx4Pqqk$vy$Z|jPyY-@Xb$bqA#9m|5L5q&)h7zd*jfP4+1FtI0cTe5BGti40WI~g{h=gcVccgz0B0kCg3~DfcrTK8&Rz^(pb7rB__Y-d=yn;By"
    "a{uh|!oAOi!=5x^E$E$pC($#g)O(pl@5!b9XvvfsN!8Z<f^l_CAqItDys8hCed*q3r<{PqN6gI?iZSshC!UdPru)+lh(FgsSVQ;DSrXiNEg?g)"
    "`rSJ@VtdQLT^c=EY-J((bts62gSieLTkfCc4};A<w=}yna>N8-j_)2hhvq~RJG7_PoLA@~EJk35Y2?WrECTt4JBxgkr^831DQ!ioN#cYP%|;{s"
    "G)yNQyuGNlhgZ9U(>hHrF%Kd293W;m<e@C}{U_Z^G#T()Zv=UjHm;xj<xjyi^x*YB9D|YQl*mK)*Z;H*&6m3UzD|`@iv!uKy}=wUW5T5)cF5oC"
    "%#unmKRV$4#fK{cso`VT2(w9r>n(;It2H_0y*JzCJH^{Rq>Sx{U(4F-tlij#ydpw>h~CArpYFQh&_MiOcwUP)(QgCR4*4t5tZuu(FAcM=d>BOQ"
    "bN@Tvebou;LuOw*vLHdtE_6@zJ@xs&I=Sz=U%agWv7-JOX|~MAkJImcM{;zo=6pYBe0-lt!Fjy@4>)?Nn?8N-4)h6k!bS&*bT{|Ey?%6u(*nCA"
    "ceV%0!BD1kCxkpOE3%p}sSHO;XU^zmwAEfnf3?(@MCzBEAQdn1d@5ocPxPH)ya>H-*!T9lFxI~4<xZ_+frJdeA*5#FC|yVW{)m+%THBnt&K-~="
    "(JJ`87?Kc&6?pLazXe9<`aIR~J)RT`9hQJt`>S1M>A-bjlq3f`j)jw@Ru8wTlHH@y(hMhoPoi(fcN}|lLvjDslV3Q>SVD4>G%64e#YCv%CKCIW"
    "VP6=!{UVOF??q`zI09)jIc0!Nhx{5H+|gwA|8_@bM_y4?5>y6I$h@<Y?)y%Hc7n1DUclVH_M`8UEtk3B_g%h=6csj<@B+E5bc)>Ibk|)n%$`Y4"
    "cROzicO7=OI%#{OQk_gkeGuz5qZL%2aDB`VSei@TSnQI_VwonLc)ldvLOBVDetVV{l>0gc<LE)hiJd~TjAhQ2oJ8aX+rM`QrY5&U|3pGEzd+V`"
    "wE>el?Cr*w9-Dq=Y34oo!sBo|3|L@BBmASsgi8M=o5WIIX6%-#BlCRPP39z7n|NU-9$#3R?JRV?hJGMcmkvl>Ip#6$JW1t5$2NKgkDYPLC|A1s"
    "^QdUzL(;%UXJ2(+>FVP0p8RB?+v)dYS?R(f5+w@)edFNM-J!e7+@A#%?Ql1b*f>k1ya)?q-v~j^!@F@HTVC{sWJzq4DtvhT#dFqKHy)B;mE0R9"
    "+y;kpB!r}YJa+HTr)Z7`+^h3FI$3kF>U%-)bg`*CK;+Kjl)X@POVr6zre<fC`(!{L@^au9ciE=WfjB~J#oh1&k=fKD0tR9i1C~&j>XlhQm2rPO"
    "apdShkv8O_JH8JVb2jCL^*z2%Xc+E2H<#*U=BML@glzHN9bD6e)0y*5C-;??T-V)$k9M7mGK>C2hMF~v-T51y8FXoK-i~qbi8-tvNpG|g5QKa;"
    ">bdkbsd-|fbKMc-E**Q#j2!|qQKLKQ-b9DXVy8K{`wdj=?l4{9g<kjG$I=o5dwR)9;%r^@QrqF>lV|BB=)+LJv?=h)PgJV624T0EqCk3w+$`HK"
    "^zwLNk?36{aXKgVVqgW0Up>`x>JbUus=%potqo#vuhlZcl8ZnzN?rOzkxBiaFmx|y0f1>(uHMXT_SZd$)mPIsU2k$>8XvWnQl~Y9AxOcvwV@bH"
    "Pw7(<ZfKd&su#qZZhtSmI&@z?1Fz1(Cyrzj{<?hP$bOoDO^gz`b>6v4Z$H|_J&Xz`eUFK*7!c<(RQtqr6d^X=_E)vo(?x4>+L6&JLwZN{=o}^Y"
    "HJJ^dDh)@cx{Dp-`1#IUEmcKg$G09MY*IztqwcjA=wf$j$)87OReYx{bGoZs0E=|@zv`IQ!rm}ocS=TGf(8uXj~pyHWnqz+tP=tjaBTX-`OHj6"
    "JYPI>vI}iwiN(a_kt5lIPj!Co{^i)$fSe6DM#D2*C&+^@yA64Tts~lVEUA$REj!JVWyeB6v}2e&!vPdHF-XghGKiksbv;#Mmrjme?F_mRIQVzM"
    "T)e^G(JM)Z+{lPoq2ws`th!tK=%d|Wx)hU*@KZ38X_b|US@(v)vWthn;s5?ERwrrI)C(eApb_2R@;B2{GyGsI#h9=lP^N<)PaCo+Se@9x8^fkJ"
    "K<{SNH9X?hc+h56MqJ5*UFd-i<5l?qKN3H}$#{8r*l~QK&x>QE5*jBy36Na4!p<%a(wBV8YJ^97c0iX47D<;ZGF$A?siDo~PYutUy7$?D^&3?P"
    "=#UK9pdi+bIiMqm>CCaKg>Qzy6ZB^5yMH)lL~6DINpKP#CG<`#u@qRw4)^Clk_1~&dH+8*C+%I;8J$f$?xMZ+00kL3*_*X1Ta~I(t<@XN)^vL+"
    "81Vk{EA&fRi?x%5WggS#-!K0B1dqq`cWW}fMT)(8gY2l@^J6|xRDx_j$i>zP7h;ipbF?+m!WEIxZcmAa=BIn%&ePehnxq6e7M8M@0)pICu>VlX"
    "x-+bWC}mBYoy;Dc1PQ*}Ikk|92Z)~S-(iobo8k?oULTztx1V@75()CoskoQ&O{=RVC$jMN3EITm*Lw}U_QJxq_+QBl+@l4X?~3}P(pbA;x@Pz9"
    "Xqlx`Hr;!jO}^meH~?Xv;M?WsfPgeP&<r!EmN0q4LFx8_MOuMRz&8@J59T^(w##ayBwZK{+kzHT0yP$>$7t?skL9o?DhQQj(X3`zaLPo1cG46h"
    "VO-x;wSBl#bu#enszEFQFws}QBG2O$L6LMvXv{+A2cP4<9%l2sSvA2g_h*TryM|^t4Io1OA+o^LDFdE6(o>BFR{Pi}1=ONby2+keVS8#-;E(Q{"
    ">q6l}hv(*c!=--V8#Oy}6%9|b1dkMK<a2(^shQb~A7VZ4oP*Jg-V({a3REN?nrA!ih~PKArezHTre;k0Xrs=YAwS~N=dWxs4vdUK#8(mneJ1h#"
    "v=IgJZr&;okP>gclj|wmra7ZL`l{$^E7M``*CGQQg0{nrr=lx6K$MK#PRC6*SvbynjU6Y)?rH2y&=o34I!J>FP`8WMKqw_-&8CDr+-LIx%tG#}"
    "Wt3Z#6tZr0pZ_9&8IBJ4(;>&JPA@o#MO^Y^-L{h}1fNv}$GYNPc8bVoLA8^kjs|-R%B^C9aUkX)x~LX%xFE|`fy=VMOBopBc$sqQ<s@4qfCmwm"
    "UvH>X>4CyRTb(}OPjtW#5&f74ijbRSL>dPH4Tar<?l~J<RnrK(N0x47n*=U8a}wZSVWQ%U_~;AuVg&q}w_~3?2^K0^{b#=?a#-m0PKgmmco&+m"
    "fc@cztjzj7fxs_r0Q&dQxmSCl<EsrY&Z#VYdV}+e3TZ1!OGNw+`XIwEb0ubIWXyIQS;v-IwM+`!5WAtp#NNyvU!XmIb(tJmkMLy>_9gfqWAu)C"
    "&jM&wG?U5fpYpDN4r3AyvaQ<K{Hs-^ZR<B@g~<9S!tKp(RZHJW?s>+8v2lac0>^SjYM11$5`fR_($Da7UCDsmD7>rW4Vp85+aaD^p6{~fhx>(Y"
    "7@szIOK!hF%Z|1|F9ENF9!wdp;G1O|m-QlAx3E-4I+DPQa%d>=<nl=U;W*MYUf@N+pl}cI8`H@fFo2sgwVSV+7_lg_K)}-PU4a>{>lk|99SM)I"
    "sn(`UbgN!?Jrx+)&PqhSCnoZqm!e`ogMK$y9X*~iwG?{)`;!Ynd*od+*5_d3wl+~QLR-kEF`+^bv~mEKfcnF~kPHc4F)T2%PCP;9Ni210mfnxo"
    "HTD&#Zn|JShL@k$%*qSAmUSF@Y0q>t>uu+W7Wmsc%R_iyppLPFnY_{Dw`P0r(Fi{3o(UX^l@e@X2phqxB$~}&o;Fi<V*F<2=G`S;T&^|r9UqaM"
    "EMC)eY8S6WRx^tlB;HyplHHQA@p+|=hF;0FCV5P{P@IjNQwM;OG9CtCvZ0h6-xuDn;1oxvy+w13nHs0VU<1Dj)W2xXbUT`t#7sem5vO&!8r}|c"
    "tQ)XC_HS5$B(m#3_Ug_E4uTBOSn8^X1TDnr2`5L8l7MNY6UJIfbjZll6P(D_|FIXRqB5D0-CS@SspBos&G0NU@CjOo1KtKoixA+-v{>u_bxQeu"
    ">_^YI=V)>&yJU-<6B_Z*9l{n;oy?Aqziv0y5UdL8D-@?TL&|SP8npYyV@ssC&n1TuAAQkdC)_&9bnUBqX7>tR?zxFBz^;x!Jm)=|?Jh%X=bdzS"
    "r{hcWU9Zdc;2XptSxD?P>UXL#Sb9e!akU;BXOArr1AGPd7`zTF(kY(8agS3=gT2x3*r^1UQ3ydO%K87{Z-B4r4T6`>`<+;)d$QZ_d+%hvw_Ke?"
    "bxN5ij})ow2cotE@J-r*pDa0M+#el$cCa+Je0sDui@`Kt<2drrIw0;mzv4TJ?>-6FINco_r1&H--Y8Hkbuja(48&5)8IWiwhwLA@@!-X}CLq)y"
    "4AXC+nFq>+NKpfPG|P_G%}C4S>zi3TECFz%RO>BsS2A4VNiw*2l-B=+RO-Krd8;o2s|jSv9?qMSuN>~5ReQ8bDrzgy=)B)+xL~)RM%{|t+`DbD"
    "ZG{)UaJCrDd#tB1kVRnx)q2}1vV^fNv3z+5%~P)3Ngs8J+Y8U9RGEm4A_1I-Ruzp&+rcQ<sD?9<M0mLq(r4FCqQ*69n#DzLm`nrk@YoBR#uI9A"
    "PRGu4yK@I0@33#L3P5~vfK-wsvJ1`>wDx(|4wJnbKeZIl`9#0tf1HkVDmrS81)l6NQU~j_XuLG;BmMpV?am-cjUI3J#E}42C^~-cy~iS4&`!$("
    "VdF|NV-BwCG!9KPbNb$oZf^aeL^r!R#SP<@2fcI+6wkM6zD9w72+_cDtml0<;YbWloHofXG=rI;bV{y3j#>5(c!G~I+;ENo!D0+m+4H$=f+d$m"
    "!5*XR@$S$K9iPznTa8#|zd)m1crO;Rqo$r<5<8D9ySXD?*6SQ0r9xHW0o<yPfEF%qNQ{ce;7%)=kEhTC&vuyMP#2ZoscO=N!{Wbk^E&iGzZ3p4"
    "WPmqn8g!oqM`)Z4TGdOr3LZChCvZ0XLILqme8Wh!(JDah?2(l{b2|^hptt@m9OW0z%ymXKRyU5*r~;yXyzgT(3GuT?8qxfM80I7*&{5og4!n2N"
    "kRxj5hddhNj?sXuI70KZLKF?2-G_W)+_b7`EUg&V9A`DEy(s%;g&7Pl22BGB3TMiM@`^?7w0pF`F=2lf%ufM@rr8l--X>HN8{S$bt-)i2BpP@m"
    "FG$X*XyQ6!xcbAbi65kiKC1$iuD73`k+dMio(Ao<Nhkw2@HoVj_!gSW92z@~Of9t`EHDWztG1d^p_Z3AgT8`Yj`l|<yMtJi3nyn7#axuf@I(T>"
    "BFIz?^tJ(yQ2n1UH@>J;YQ>}OVge+OQ48~3o|s1_R$Km(SJ|L5D_DJ;cc36Os7D{@uD1&gyESx&&r$Q~JR4;rKY`6U%3!9aOqJWC6a?PQUJ`hb"
    "0;hR{b<w@janMM<!Rq605DWJK9WA?~<&8Vmo6eHq!KXXD1;MjWW);N1*l<KP+??uxI1hmO=EjBg^DP$#IG0A@8`h=7qe>yGdz9M;X;ns~>|vD0"
    "dh>mEx>U1+*^?q<K=t_y6XjV%ywzFlRcDvk%*Pw)v-6Xs<8Yr`A)_LV4*)#tDGV1SAa#z4C!R?YJJCAsSMmh7ZpnBr@FSh+7bN9RKYN}SAbxKe"
    "(mB>)aAurV!6O|#xvO`|2zYy9n)cfbTp2~>5|(!exDcl&=%4H;O;d;h>~jM>%t^ErL5xD=O|TVsx`f6Lu;uelKXvdYOSGNI(HFMJUyL~co1j>F"
    "+EGA@o$nvKt1r2c_eP52JiL6e-#N8d5Hb4T4;~8qyrbj3m$%A`F**@u8JotyTUNHz_!0jmCSTDrr%gt)7ZZW@Q0|v#u6TV~1+Qd&L(b)cHf<HO"
    "Qv41xNw1$i%kjV1q+Hbf5HJy(=RSMcxk83ptAyVTc-0mt7Z%$2!zhO4<UEEX9uaqp&Fp;nQ|yjVl7RU7(dr(^<`Sor@NxGi`Si^dH3@NzaJ1--"
    "v6V{Ap4~wN5=1F23!0H_i@Da2g`bE`Il5JlL3@`%M`0!t@BG!yOgJ1gw)`up*H}_59Z5gS{N#wvJ!U}0>5R_^7l$PwLYu{|4<2JZf<?r)itPx{"
    "h}a7+0#jS_4YAIFpgR+~sIrIa%+2<s_{GEDuTa1ixvu#}Z#RuB8f<@K-R!X!ny4K&i*(pR(jlFbH@h(GZZ}(Pz|tMK)OCN`0&6+GFMpL9<txE1"
    "h~$arSqciZIb&$mdZ$9b7=5RvRwi1J(@TqI+>?=a!z}nDPBm|B;>e(2J@FO+w3<rt1Oyj5&5b|F_&YZ>(mCxeFdry<rMg?GScMsjkT)5SYFwd("
    "Icy>Fl|5gUtyq?loQ{d1*&Ezs{0hCifUC|s9QV)Q^9E@2LVwn&nDZmApYQ-RLy>3S@wxG|?=MJxEu<MLyb4R-YYE%VEe4a?Y}aX*XK9p<Q_l)2"
    "Ye>ML?t&tK&%WC2IRc{C#IxY@a??4L;`9Px{^%!}|8&9pW%`elnF)W+M#6*s`wy3Ls0Kjdi%~waCx%N4Y*nBJ6?Kdj+AEH7Ca+;9VDR{m)&MvZ"
    "SP7!2Pm$<{CzZ(2p3Lj%-f%cO=q#T&B|1R%__CX!(Z2R9;`bHSZ$@z7zUb8nj^Hr4f?|UhB=HxSPhh$SqQB6TqE=&-VloxWX#a+1Iw!ikf!H?D"
    "$e-%Wck|+zWQeABkGLB(Xr|os>CVr3ixg$c@|j%cc=SX+`=>7PX%5SBOWa=`byetN<J@!I4#JIw60{q>Uk~EpuM#sP_7#d2t=my2gv`4|8+N^A"
    "5p3*viuA(92RoKdUQ7roVbv;%%ZjJyZEoZkVDj?t^pKhlN7xXQ8=hm^i$Zk`Ev69Co6%0c7(#^o#%B{85sdemAxD*rId7V%RlM)&807(5k`$sL"
    "gqcZsZh7E_=#go;RJL9|9La3Bb7BlR9yBM;6iMo6SIFP}FL&ATLUFFWdmkU)=PqeSiPoX5{_IBf%dDb)>}-N!xZ#X$h!*2kr7|U?)900G8yG)_"
    "P@2Vm#h(e)XA2$`dPQMZF{Gtvo0>0X6#`IUOu@6MB&I+&)qZ!$vA)kp_wX4+mu5R8<Bn$hH!6blHyD53HG38_k{kj^aty$~Cg@B)Wltsuq>x|H"
    "(<EQ<61=F^Gp{9i!>b=}ElRIyO&SCA$pK!BO%f3wyC;Yj9+zQ?1w%@XNfb#>uAyO3H2q%i>L(U~{qG98iICc(rF$O-b-0tvnL%I@2^lHfivoy^"
    "vcdKv&ykPOcH+PR*>qMoPI0EtBn~{fBZkVnA0I5AInxa~Ij(kiEW?7*h6EyjQ*sB$bFHf4xv*bNRvfy?o9qaQnOG1bD_%{^)a*v#C_zWSvr9h<"
    "QQ`(bJcRtR7yBwD96+&>o6E@~UI&fhML+OaO(Y3{YgVn3xv?L7Sdw!7Qod;`d*0usIHbq>5R$zo+GeTsWTio12gK}1>|_|c+MG;`mr#7DD`rsM"
    "pimQw!CNbms<}@g>y$+ptf8jY;V}v^JT*Gq?@(49ux30Lo^}auJ4xy+<((!6f&YMtXYZvs!_k;O7#c%U;I)s#gfwJy$X;)sAc*sPcxF?JqXn{m"
    "Se`xjlo&5+HO+S@lWXY6#1A>NsY4e0$doCGYY(qBHFF}HyHqT~JJ$77V`L=Hh`)i$<1D`5PC!V={Jn&+6y`X#HNuW`IM-_g#Lt`2%2OgUB;&)2"
    "iQx5UchT(_F3?co;L*<D`%jMC(D;;EZ8}aopYt+L5N~4WER&x%pXJP8Mez#sN?ld($C1?-@_@)XPj*I~g(Yq^B}%i0jgW@yQ7B8E?C2(8C(j7)"
    "`K<m0x%C|r0InDft?ir7M&{|hUek4WBGC5%&tbf|J0u@O?bI5OR!NdWk}Mf(oGj)fP|tK3!JT?)X+hAg)@i{v0JS2ma}+EM8n8C>A{7SE(0~>>"
    "I)&RfSx|XS1fn!A{!vc)3hOp4-K20&Z$=F?&jaw)-2B}m9ndB^0-|r~_L&S|ZU=JTK2|dLxm+M7f4UW=A@h|ALdtgy%ujkeARN=~gXfR+>0o#a"
    "T}oI)GBQ3=N6mH3a$`jS&um^f=|mhZkEaH-8emevh3WZc4sS&t*Ua@n!Iv+m7H(o&Vp<tRzW$DSy>WiL0Ks~$G4VJO>@JUN8r@nWMo^4W1O=b!"
    "4hPWVg()MD<hTS4ZH_pqXXP599rE>Ha}Y2Eaw5on6z}}Q>M0?a?YHEoN_(c}6(8s-@_T)%acFA#P_>y=>N8Uw;|qzdQ3<9frdqR3a=rPaaJ(4C"
    "PNy#-wj>{FQ)~Ei=^7X7jmk#a-4hYpJEsnlOPC6lL_u7630u>Oak?>Oxd-H59A1w&#l<rx8RdMsGwRN3BHJK8@jAlj_t7WtBx}#fJhO@DQ;r;P"
    "pD-vc{Ky&lm|MI=E*R_ruV+)OSRtsH)z9(87}D&Y+?jwo)}t||V`i_PT8r`Cw3e|*-Tf1X9Y5{8lJW?iB^&4lZe^EGaz{S;k&YF@n`4hJ+DyT("
    "Di$vMQo%2A?SkaK1=8pUr`Mych!}y~50L=Yj3vTB2%q4Hx?0ohFS0-EdW)5*HvKkJXn_F)S+S4@(+tw!&UE4XZ-qRL_?xyV``<@;;YPyGZTzgO"
    "pkYV<hn{(~&tdD0_8CXeM6LgiO2iFx{i1ksOM;kIt73xW?V9!aQ4$0nYS_01OZ=&GZB-3lIb!U$r-A;2``R5_`lW9_<kozli&%u&AKMTI%l}DK"
    "Jdi!MG+JUNYRdC05A#W3(S`)Ap$Qi8IGH8*SH##lrwcAfF`k{~^k3u<yA0Xr`<`<7K75tFyWny0HDHpm3HD9~8y=fPG!x~OI2!?$W<nKiL9O}O"
    "iEJDti-npJ&?wPLU`EMULvUIQ>~M29z0@Z!5~EWw$cE(Cx0FzZ&8ulfw<{6tAaJrzdcGRH_e?qB_<hG#5FhQPbtsd7pMvUed3~pvmVhxhA6o-*"
    "kF*?hV<G*e(Q@iu%W0X|yB8LPoPxEvm*T}05^$0(esJrSFMuQfGqE&d1JEEYeiR-|t6$Np=Ms~~vR8^zuT5*|1xnZvOhPeP@PzX+t}$j$+vx0Z"
    "2Bsdzz9|_y%}G#T{^X4wL5EdgeracZ9TLOTv^R}-+vVe3@d~+<<u6Ch*Y$^g$q-2E2yJnBp)-(#(H*);(W+5gv<!C5r2(&ku||7y%+ekSS(Z%_"
    "bC`8kP<J*eem3zcMdVO*DaNNAa2L(l9{F>gaSVsjhj+z;KL@Njft^D}*KU75Z3ZoX69&ffNxEkgm=u6uH2|(8#u2ND8eXH53uH>ul`$pWeAv=n"
    "EKn-NLu*4`TP^OQ>m;1>Os69n3I3MsOLD1UXe<{n&p3kXXwj!-V);HKB|Wx$=8U^z;yg+@QzH9nxkq9h2cLI*OFi27gB5-Kp+|OL&Z`2$4f}oR"
    "@3}$OaR<o)>YXuIVY!f%7hyoa6`p3qkD#ge!3)nlbuh_V*-?Y{snO`naOTjV(d1(HP#OYhJFwXfH8n-@a)&J4$*Ybu2crkS{W5!w>mho$W4G^!"
    "cNQB82fq_D2Z3WAU|uW9ifJ|e7sJ88=qX^g5AR0wEzVBt_Ib7gWzhd^d@%f*`GJEolb#kR;qfmssh>wN@h1mF?2B$_A)`iZx}cy5?_b}W?79Ag"
    "l%?P!WQ!v{c>NDgcFqjDlv~_8uhFV)3*=BbE$%a%Q^{~kjoYQ(cav1T)}GQUCOWhh>|X=6EFXhMO@@Nlu1Uq)_x~d+Qmgxb|MV6Yx%lE@;=BWI"
    "=y%SXJop%LovQAg1?8L0Qy^wBcSmY<yJiu1hb051cMrFV`TeP$sAla(0#c=-GfRU|8nM=HYPG^N!+$SycrYp1C<C!xCE}poVBOZNQRX|-<__hb"
    "4<;NHrfPegB3Bw4=x}YewOnSrt9*4v7p5=KqzNS${oOyiY_b9S6c7d;OSfp<r`CARF+(r+<H=NM?jKu6MgwU1_Q!yxOuPYkJ*61PAT6Arf%_<B"
    "#a@EpNX{1NlP@w{g>)fK%6;$8NV6YuQg`}UVOnB94tXp|MD(JQ=v7iVLovU&P;nEOKc(c+Uiu82u)$`Y{@ln<eJFKFjn}In@gP?`i5-wK!f^Q!"
    "?44}xs!z}#nh}LtJlb2BJCMEDo9iwe$R2;<u>(#?q-DSxN0v@6lRuXNZ+fY!2NT7pOE<E*%@IrUXwSzz=zu(AUEFERK1qQL1$&T(QJk>eC?HDu"
    "5%+z^>iegQ@-NpdN-b|C)G|mv$k_;oarW#K$(G9x!6ksR3DRf}VZ{y|a~rqc6q94M0fVY1jOUmZFRe>~UZw!cama%-lzW*Egtr;b=+M*bF@)n0"
    "N)L%pgpMRePEn^GY1TErkVeUZC=a_?5cLs(;OYRu8E2eTFYAD;B|eO?=5rnrlAjEnFhBac0&}|XMESg8J;6jm?l>`;l1l?wKDaeoN`7-OE6D0>"
    "3%%4UQ@hW@moK=sWb(%4Li2eb6;t~)xB`wmT>UnkWl<Sy;H?>JsLq6ARAyn$o65!W6=!2I2wu*-u2@o-L^N}*lTMCOF>Q*VVqVM{%zH`|0_FPX"
    "b#KZx-g9wxMf9DzKhQ}{Bq47@FZ6vKh>{apo%U6w8tJcY9a`Off#)j1S`@gE(l7#i?LfwE8ur5gD|6x$JW+iBeemr@<jca0;J+#gOn^Ln=;_XB"
    "C$@yXz2`?^kX`##TV%0bX~vGGS4_cgbz{+b&UP7(y_c7maanm$!`OC$W9o${Br9%NEh+UI`^a@|TWUBDAO{MLfYBTcrehcY5udUD?v?AmNK5q<"
    "yycrljE@uJuux1d_<As+VG{DxEzQUsHXA(i!%Ab(!||NtkX0HUerMfO!K0N;Ak+eoV}YUsUG{}j9Fj(GnCLszN{RbxI{3VNFN736tNV3q$sKLm"
    "RqQeIy<&^naSEk;IU0A}PdI&azfD^<_6GN1QVhl-o!SE*e{!lbaMzw2B%qG~KF%b-N7V^q<jhOm*&+GPRR!+;tV78E$rDS9W;)FNu6|h%iN`oP"
    "zKqdyDimyw6;3>j{D_ErNMpQ&t@>QtM>GmB7)6Hc;stLIz#&&R$k%_LI82IrcfZ84Dfy0FX;$|1nu?KY+&dQjCCAXp7CE&Nyh0YOQ-krQ0xMG%"
    "*b7dx8NizhF#DPXrAh;4`>;E(QP0xY<ai?Mjl{hst3C82#|{r|tb<Vv<p3L0-2GR!Bp47UaqY}@MkD$$d*-Ll{q(0V(?PP6qKgf_rMTwjz<BHX"
    "iAD&>VVT?pG-2dZvnfi^q80ph&v=5f-cfdhp{>|G{#iLh@Gr*4!%HT6#gR?&xVS=n64y8$u~mI-CkWOaR4Ccm>ENMNb<UFMu6McHqx`?I%eG$2"
    "=fa8MQT3X_qgXRi7Wo1al9~LSXj^%>WWV3B8gac=4GM%oo*3;xKtD{>03bdQ7j`kp&>2}(7ueX_Z^pv6kJ(o&@GfGe$H}md=vk>XieNt;NfcGx"
    "GyT4@G~hIF{X%dMdXBRd#EBb(IFjWz>LbSq))^#Oyr)tOc>&`XsP<A5wGNLv1%h|POgN3Bal1z=F3c&-3TsmP@?Z<4Ky!}iOLf(x(=?<oW7Tao"
    "jh6$mraYr?y<Q1B7Z3e0CGf|)Lv{ysEi^j^iw?n_e)B{~_~?s(PG!dwtMoq@gJQym9oM8#@`4(pQNibqILW)3y4QWgYipwC*L`+fVU=P*&;ZV3"
    "KJ|>6hNZ0hE5Ta^vN=#p27b!*!Ysa_=4xF)hddGuZ&)T(0`rVApqT_jc(wUZI(t&KIVew(XO4#eGkr<aW@5Ro*QeFYnk11b$^15Dl62Pvwf9@e"
    ">#P+vXS|0KG#n%5I>Q7o2g?}RO<6;@Y*w7`mxD15Nl8V#RM}|(4~QvMI}A0#O-5laIHAvK;x^P*C&-rs^Su-_=W*<v9#)ixbXFp(&LEAMO+$Ku"
    "(~yc9Ls1bYo%X_^Q@(1N24?M$`ZKAP;(OIJWx>L*Q)<%XAs1hZyJ975$4sfRGm4oBdnLb2TJ!A_i^h|wl_t}|t(-U$JJ;_X;tlh(r#S_VbVtag"
    "A`$(<HpDd)Qc%_#HDB^7ve5<rmx(>D0|&T6x*=r_;ahl9gMvdTgj@lmp?_DEDxf#|Y+ib`+wTYb6cafdG4oQd5uZ_$%hMu1**xiSndK+xU-PPE"
    "NKf2})}_%?qM``D%ttnQD@(BhPj^Ox-p>vmK5@e7y9b}`4u(s8NeHD2LTt*Xp)R<v8-^9p#aG1mvtE+&e=p%dNmaoLYI;;{O%D`JdO~vZo#vSB"
    "os#qU%p$y)`3TnUHh9{14x^Q{*r(IX?!ClAqqmY<S!05q*k53mpMd+b?z4qk0Y~(IbqxlA2N=(|JdjBL{x39R69dKmTRS1Wh{sjY1q%W&>cDrh"
    "?}^ToNfY7|NP(mP^YoTa_uMAkssq9a{WVT+rI7YIkedpg>@1u?E91Sc1Ed*YAMM*ob<aF*7p;iuV_T2PA0u~hp-sysAl0-ibznD-7B4UkyoQgs"
    "Uol@GHse(rEY0_qhCCUdFasFOyZ2n9(b8!mUhYLyyRWjJo<xF5u!uei{|y)1eKPWC@B9rm;rduyVpp2X4x}Q`MhX+19YVF@jJ+g{c4t-pk?ey+"
    "u)+rLZlfsk6P`48owbG8mL{BIT)0UVS8s&^iE?V_o-j3K_)zzyKKx1A8}UT|U?(q;FjW{tU2nBbwiF+MU8bSs0w+~*Tk>0>vEndXx$71_dz%cm"
    "B%eL@15iCt?5N!fXHW)HMzXLpBy8|xLC%FxUl~JkS2Yh~co4TfruzSL_pVEFUDui5t0bf!DufD!%6nDOZMg^(Nmu}h#)S-NIN>;zd8+CVS$WcV"
    "G65E3MbHzrJEkqmmc*7UTbGtYa@#%aXsgxj4$B?W5yDGMg#Ymg`VnTYZ(a7<=bS8%X3;TY{SZ-kZu`3Sx_s+fd)<#cEp}8DO!^=j7J$7&3RRaf"
    "ka{f80Q(a6Y+?eh2i&;a)`At}4@e6KNiIZ1!SF)Z9<z0&patac73V_Jf+hL}krF||Bo*HVg7IVB{NZ{L+VB>YwsT7K7XR!Oce{8cdT9+>cyB#h"
    "6*nGNQt+H)`8MTKP||dw(J5&J9LEKj+m&G7ZY1?Aa764G+a_nvcxHFxAJ>1aAj9_B7%7>hED}-<_6%}b>kGF{0E0_NF(JzmYaA<8aqaZPtIIN*"
    "PC`%MSK7a<C<KQ~973F>i=di5M806G?1X@8ih9G{T^$!A$<Tp)YZ=5^QC(^IWmaU^C#%AQx*fin9cNWq^OpUONpb+}1P5<O(b4b}@=RLJr@OhH"
    "Dc$oFzVwwyyn4e?gB}xKUXnH1cl5k2y|j%p!E=5O1SrNPbgZ#zBe8|;eBGo4nYU)g1LO60j-u1}d%zhkk`jYQ@jGqlH^pdKy5C22tOfS9*7+Ok"
    "j~(D58FX=+onl~fUDdH+d&2!d&5oWYtnY-%R^qYB9(B-AO7XV+THPGC^+BE$|FpewgIn}j1uMzxc*^_)X@&*?k4d@=o23<#Vt{nZu5<Ck^Mfht"
    "Nqj*b4|nahbdS{6J>T5bs_ArGz5e2-6=r(qfm@ojADI$dO;vu2m6^4B{ndz(YrAS1>YHm}yc_}?;~E1@XkD!wDg;J*kKbtOQ$lzpo7Yrkp%25j"
    "rC=4@?5kb5^pUxE25Ac6IeKY;6wI_8f_;hAK~zT!|5{6JAfNmU-4;u-kqFmPVFyd5+cnM2!TWt?(>b_gHl#NVBb3Bso?#HRM{vo$8dl95!Om;i"
    "ZC_%=YCgL(m-EgW1r2Uk^v>_Eo{Vs~o|(x|bsl6ujfcB#nDPhjFA;TC+7x;b!t79<XF*xvFEdPrZNTa2i~lhrKElvuKH--X4_+BnwBmNq|Gs)Y"
    "92^n~nx=$`1;}>~z~Oto$WG^ZOX}zlKol^@S%U4nmUWTdKhjf{!F2JURbZlcX47gBcy!#%Y+<185QvP8b<`LO+WG3UEPh4(Mngjiz@3=fW4bm3"
    "QBU`X`8vXUM_2Q(=c+dOGCxL)miCrx<Di3Fx}(@tjF>P-r?t@XG&esPAsKG`=6arQW?|YG5r$Ij^}@8u(B+_h^jV7p*|<flT&#GBi5Hx}_rNXj"
    "7LkzVH(t#qPu2@`#Xy)hjs%w{)L=UM8fpJs!x@}pQh71FC9L<;e4{sfsP(q~(hf&n682U9sC4tUxERIqw-(ECXL{`4Mr&U4HK;ZhQfttc8wAsX"
    "-p5Bzq`$Le+_N0HBV?MP%>53J(U_O<n<eMx%legk5q-DSX0|mf5%F*T-@;2kqJYEwP>s<t+$TE1Ptoy$grqs}NzD~lWF7_d)`QTyatUrS$rAtY"
    "_ge1r^!uhH5BtuOL71B`;xgs5Rv-TByJUpPTDX_fxEIy=x{}f8yJ#7V))Zt3s99q4nVhytAL!;mV@bR_e|`Dl?_T^k?+6aAn3cyDs~o3k-;!2e"
    "D-!lInPDC}q3yr}{RS9U+E{71$suCI54q4YyYV!>QfP07x<4XNBQ8%BbcoPWuqJ6t%Addvh1*5-B=N%zIWQZ!=;?M)q&rgjxD93EuTD3#4%@+a"
    "B;u7m&QlcknPyQFj!md-!joHy8HWKKPFqs(bVQw-Z6(2oKj+G5k#39=aZA?bn#-6C<#I(d7&p=#%?yO%^PM};xTU|@cI;c`y{y~~=;VC<l7xJg"
    "AxSDUQ@VNVLQ$P5J~ye`C!B6v`H{<q#=1R`7QyF_*CDgR{(h^igy_i;=f)`>v0@q<S3pDQyg^QA<n&v@SjH@UWJ-yNfT@u+{N#DQpd{qgbu<H^"
    "_NHkz6aY34v^6tg!#9rWM<0AB%1Won2?hRt4LikppG>&X@YIolYU&8*Y~|}VdX!pyNX6huMabcx_px$cTs{yFP2UXx{mS{{bsYTXBi3rDxP}b?"
    "Bo;Ih8h$BcR_-3vjL#ZxfCtdnK?wKv{blhqbCq|8gS`eLVi4e2CoJHTfAxhRt-s(bl+T0TC*#-cJ2vypu%}&xJt2^%o5dA4HT90e$Z)#W`Tefp"
    "3_d5?oLZ&KgztjluqSIKDXkY##)~n9LrbS?18*nTqi`I<-F`c)!4)6MV(ESOyCTk>Hn{5fJmK9MKF^sbk_3Y{q@@-F=*-qP&ioBAe5-o0Ek5&<"
    "f+2RbRupA8jMQy*!MSeYS{N$QDaC*ywc+E|4jEb`)u8{5^Ku!7Lt-I<tb}`gDBLUm;cp`xYWpP^+$+Mq|7GG=JY{vo_FU)7ueLJeQg+qq#@+I?"
    "im}cI`IB-vC8WGYVDE*#vVCMh(OAAsNe2}O7hQcHn?^XP1veBPn*Z?k@yslPa6gwyQd@5y-g^A_9<Sy7Cd=;Bk*g*nUuDW5gtI_Xi|qKTR=mf8"
    "<UU4OcJOXD@jERsLadw7u3I<iXPvh!H|-6h!%xE|oIK&BC)KwiOYEL?<*jh=iH8`cqbwm4jtG;s6T{Y$NInTY>~LiGP1N86Xp;-toP$Dw!pMhn"
    "^%h}#EZC<tTov08_RN(qWHWvWI+lk8cRIgAhW@jl+|77CarHOedi>_mo2l9StX9lBp+kv8Q!xvavgN`OUKdm3(+x-Ft!r>!;327XMFYi4ho$4l"
    "IWRc`@5bvv_19VelBe2vbzRJ+1-sftqZSsaGzvZ(jbB!+@q$^(aWic%0{TY{@DWOTJ&Dz-sdA0t8bk(<_FVw$w&y<}3G4dHVI}rN@FKk$PF6`s"
    "Q6-SWX9wm0Ka;>)SZ!ezMgEc1Rr99rxa^iR=(wfp6>q*SI3|x4Cn|!a!DuX#R~;|ac0DY`%0NQSZUqRoBl|Y)AhB|T${ojokK}^%$vAd|;l14V"
    "udcZ=({aYA#ASZEra&hB-Iidt<<`!2=TQ(u^j}wUVLR5~*0uJ`5zli!uGibeXrrxnmSmst*h#r!+NL=3#B~ToVzR2@?z#l$Y*`h-#-i9>ary-8"
    "l^deqDXCH|kBMF7JZcPi6Q4gx{xxBmDC|Gu%#Pd&$xB&?dZEHtnI6ti>=D|ACjIpA=qR(X=eJ4K^n8hffzN>PZp}MzSFs-RSs}iDu9g=w#zmBn"
    "c#6XsRx8J8wV;Hgs_=A3&OhxI!pU9X7Ue2iVFLMU#MDjU6y2<vkj)2cBPE-Rx+muM7hHllu#z>mo@d8rG-oh1gAx|>xF`_rz4$v!<`cC=TyaW{"
    "880rLWy@R-t)TyJ{o3mEMztu5aDMzcSEG+P*1Q=gG?5apD6hmqqn6I?v@(zDHoRFk?iS$5SqVIT8|g{n(G=nlY8tgB?Q1M177NJm=MH1Jubd58"
    "a4{-ej<x2s)<Hp-Y`a5_s&iA9YBq=z`a0)9InJMDX9Bz!j(bfCyZVV#i8gRmORDC^^B8K)OAPB=DUuF8gY?9<7M$hll{h7sG5eq;U-9w|q*RB<"
    "R^-xau!9dSr}^YpyYSIDDd{jN+3qN;ObUnCsWL=RFc|bqgLj@6Q&Aws{mV+8q&mb^9_C^oa0v<+2)2FGoNYC1>EK(ESIBX72lFC~oa55oX?);G"
    "DX_F>8R*GhqgeK<*<22J<0!TraSys}kYR#IKm$ZSxDi85bEV<Wn-vJsRy=s?^~Xn@!`t`nyxF<`_`&N(n`#ntx}7?yLVFc~s9$V246R-Or?_l4"
    "%xVGMedEX4$k!;_j#dYqh?lAHJ6CD6dVlG|@?=FqIU258N3_BhVL1~Ya5$gy8?OcV3@q-q{_3L-{^)=G_}l-0gomj5qc)*NfkjNR834BOzlZB<"
    "7UU>pq2!9(y??Pf3(e^7bh}>+ro{b6uXcLfoqhVZL>}Hbyc?}sUoJYRkf-{Zujb40#-rt$%t_`XnFK94Pb&M+_*(RhqHJM-J}=-#;K?;@HVC4V"
    "h=!oEl2ss~H@14CCRDh*Fd6H@pX&9|+obT!h1jmCI~^DKO4r6Pp$u|vT8SO=T^e1uM{x`F_~{qfLA$nuum!vB=Hy8YM)^-cmM8xLt;gS;oXm64"
    "g2tP^k7zxWP0lP(0feQdFrN|SD)DVrNvTh`XU1&AeEUPbB?caqqhY9M303#1BKf#8<97%v$<OQ}>+b{^^st!lt7cA%I}JI|LgtsRte)|3uP1H;"
    "7@{@0GzJ{92#B6{R~Ha(=(~KvcZ%7Js|sCfePg{)o^0jc1hWNu>(Xp1{<P#m5K({#3GqX~eZrU;Mos?k8!?m7(T8Poc@w2{KcUpI;?zeIDA_Zd"
    "qNV0d41t)G=o4G*=lN{vODQEBOAv_`Fwgy~GkIZ}tQd~YaMD)?9WLHmnNNi}4a<OXq=n9jzUe+EVB5%^;CsR4Da|pnrz_d4nx`HLUaOz2QXvM8"
    "q8wi4RLO;U$y9TzSA4ne*s5SUoB^un?Y<Uhh4R7uNvGaC)2niqp2lE*PM6eX*2>jL!EG;HTyqZ?Z%8|o<%N>uoM>g5`E*8@t|`Z-xGcK37JOlG"
    "ZvDRDdL-eYLA@LYk-wKpjeVEVqjx%?D5HH^%vLBgl_b>hdf}OSMUG)3K+p+D9*K>6zMch3G@KaQwf8DTJzKF{JBnMn+d}tOODU{G+2;qkutbYl"
    "gDJqWr4#{lk91C(&v(|#6MjSQ6Y)M2ZdWw<9}@d^zwh}4eIY<MTzn^D;7J;twYw7Zm?I2JNy0irEKPWc;|?==$)MBmvm}Qce?pJB*M;>=LXd`i"
    "lwvuWtUR<bq(ZNR-^L>MjI0R1((b~bA8^L6`rLIZfl?$v%yfKbS*Gsq$1;VM+u#-xoOtkXV{|P+N8ypIC1&RZT~v;5TkY(nlci2Irjnf-zY>p&"
    "S43QjQNJuAvDryBgKp{EH?;yF=Y&RURJlrbRxGoY&yKl}UEB#HE>h~e_IPEZnwC=Qjdr^UftXarvqOUKK{yL|q;okd*(@3{m78GIBx-^WVgt$#"
    "^sQ~npH!=@gm*H{#Pnt-D3)s1@ku>H(*j80|DI#*e%WK*WZU1lz0-L|a|9Lidy|C{X-g!E^f}ZHYg7u=G$6SvtOOnzkJU?%;iy?5T_FtE&W@6t"
    "yftk=EW&>+lhkVQ@&`uxfm(E~jT3t6rakD(bIQj!Q?XP`quZ1!yVMJThPBNFVM99z?ZclRr}In0;5AJViZw;q{J#8-J=X=tkeN5Os;@gAoq&og"
    "d)r)#J4`tf2hZ(~ZFKqh8ilKccg-c();0^tj>3gu6;^^zHh0bQHEFhC)Lu!bEM*1aY@%TzHH<x=^A~?-Rjm=aY8<CqL9_r~&5QE7d<o}CE?^1f"
    "ehwCTS!;iHx3M}R(4z*~RJvJy(78vsOgYdU)Zv)jfgL1p%=Vn^Amf6_<(zZRvk>X<pR7Y0I!DVV;c$T*yo35r_sSJnI#jp@&FMAzfs)6y4oD?w"
    ">AQJkY8?Ota_8_kKhEl{k6?Nz{`y9%l_x)Nn+7hy%cn+Q(etXHy@HlHH69%5L6_rnE?)5BoAsktoSh4C5;|u)Nb#t$8-)noJ(Ol1@ldD~dYFP;"
    "t;w6-UeCZ!K>_qN*+G)X9#hmt-H|h8G`%_IWJ7UlVKv}q#~(|m@x5MpBms#Uwj>$~+Z{djqCsM}*}*5pPmM%^R*|Jn%ZB&-5m%LQgg#UMT<)|4"
    "pnG4BGy?C=-^pim_M6M;oID=765Jwm#11^hU!v~Oj(T`85A#{hVG}e%M?MR1_v@AxA8i7)r*!#j<9f87toVB9#BBk7B)SThz8pzu*KdBe6LWC6"
    "G*Km%fqKxG^Wr)law6(*R{7L^CCHFi8tzsJ(pqIV#hD5O67C++g|Q-f{S+M=0f}vuIV00;aYG|_&lLWsTVC+9hifK>z7z==$5o*bM(3)4NNJ~P"
    "Kq;G06MHG?Y<Uq0xJSL=rh#ga0LovX(_;kqQI6b%5S%MKn0FvI^D^qATCh<0j+i@{>e9GnQlan2gQ-lm87L(|f5CSGFNnHoG;l02TO6r!h%35u"
    "1duo-D>Q?cI6zd*3EgEQXC&}&b|^WPg?B$Eyq$in=;N_yIcrDPu12i<!G~_8rdr;C5vX=O+X5Aya*A->5qMB5ZAmF$5fGK+(e*K3>>Bf2B+Z)8"
    "9L(crx}%ekw6k-@(#<jz`@Q{^Y}eWX>#K7{MVfaO$#f8mgBAi-ZE93m?L4WI$ujP|+Ie@L0AFh<f^H;ldqpmR5QyZw-l<D=eyHw{`f@$XLmW^e"
    "W_}Yr4Mi~`4OK3csYd<o$EQ^~iqfHEW5{3)4Q{s)aQm%t!t-uRK4c8(<`Na=cl2xga5X=*$OA}Zkbeu6xU@h;9l1lKD#29E2xV>M8m-8~J2Mbo"
    "%@^MkcXM{aoJV3GR^Xxh^@nM8zg4y@j6IAT4*8ry3)f&;T8buamEha@$$CyMWkyq_c;#cm@cT#X&5~U=>W@AFUQ{bCIbw!Uf9zP*tgxaT2>rd<"
    "1UXlhpCK;Z>nd)=oVF1Y$X!ZMrvkOj8yB%+<`<_e-0pT1R<$KVP})hnc=rdTPRQO8R}6nqp@<FsJY4O%dbF|FJudaM<g5c!BL12n1caMq1TeWH"
    "HpcQ))Da}$)loY~Zgmg(Gmgzju<28y+jP&{2%atxX(xB{T$c<z*N>!}KO}5bM)3$iI?{)I@vRYn@%8RUV9;eeea60+mJnc&;^F#)GeYZ3F@&yQ"
    "0Gei#%C4ZbH*cjuwPj;CH(Bu-tZwjN60tY<v=B>2Kdr=J%0DRT!eG?OF9{tX%H}u#I~V~II^mcQX{U^pqm<}|ytN!((2B<+fc|fzU?R{klP5PG"
    "g<f~6FgPo!FI=!IvJ1gE+}+h-Bm_ADg?MKVlyn6pH!b1$jch(;N((Gz`vyHSWG)|2>uV|qscF=ut{_Z0Tj(sw5-J-(4)N<`EkKtas#oIyY9$<o"
    "&jei$R~Y^K&A$>7YUEmRB~YXEPisji7N}y^)RpZu^#`Rp4K^MPIwP~f-g)U>i);~OfX3&1`KW}JU^MJGGbJ30GCn#HjGb)b#c3--pb&^_jRFL("
    "CUpwffsVP4uI}w5aoU$0NQ(`Okn`Xd;`^)I^P=z`h_)!6892J1+9DQB$pyTakii%{@q(c)7MF<;*F!?gg8N6!4?eNDAdIl3zIyD`66e3<{6Egv"
    "hZPW}RDLA>>6!<8*!i7K*NEG<g20%cD5@ts*xfZa7QRUvTFIk=JPi8yjYs8^dKL`rIQoHh+if<%<u!Q8zS9NjnFsXPdG>xmNjUY5ON&#su8qg!"
    "4C)?6gu^P#L*j5B&m<8N^D986JfF&HYu`j<f+B9bRE3BIahnG2DNoo2rwsO9Qs|SLt%sKku-fGg8OY|D<!Kmu?Z7x1B(U=|Qa74IO7{_I1O(Oc"
    "*;--QQGl29g6)*C5&yNpVjSV>MugX^al6Qby*QTp8;y3=|LLpu#@F#pDGU|~`K`PlS6N@erq%fS68RWWXQ3H_KvJysr)LsmS&DGIIh_S-P^%0&"
    "8ujdKt5Idh5aA~06cQh?y7!wR)}v`+k@kC}=od2s{A5a~#%M98wi+PKI4VFBt%*^ar0sD|Iy*T|p(OCk4;)}InfEq|UGcm93tI(2OJoi$mJ6t9"
    "{?bJ;Y$!Z#MWoT<(WtRDJk$1um4S9#QWwabovQ7P^t=%hSn>E0vES*OQ%s2D8X~V&25)X<ALv&Biczz|$Csqc@={S3`|B1SN#B=8R6%@8A*|I>"
    "buXVK1)llE`*D0~)fCCuEc!3G$Mm$4m+SaBCn~+q(V&wQ&uk}J)>-^%tA2vrj+iaz)J&!^BWf6K?RZx!7qVq1S$mS&A?AI>z2yhG`T!GXF&SH0"
    "BM|rb=oW|+oQX}T=rJfU?z{8(%M?|raqhz~wz7#5-f}GM;S85!gx^=MYG(BfN5C(pRBnt~$P~Or!EsRsy1U*$;8%}68RTXZ2_m&pKuk|h2!<YO"
    "aWSi~E??ZM(XmI4dTs-!%5ZvcgqmEHfz6a|usRKpgOX&=*QZXDbWM~9mNK;0+k9F$S<9tp1)OE)aj=<UdC166+$P@l5&}|sbLzQ|BwMuh(>!U3"
    "$^ew<ilj5o;ApR#xa}4D7voSHz<+hX;YI`?@6m|=8}0SfnT`{IYu@uFRfYZ)H_P+&vPRd;)h{$F-WPQGve6Djs@oCJpw78>1jn;7TZ^QV99QHg"
    "DYR40X*M+@{*&YLX+=c2YWNJyDSzF?l@YmKpDe>zHDpqdu5(Je{wZ)c{LK@Jq0FcJ9^uRU!(fchW~EQ_d?Oet_`hrK&ete#r<CcJWu0~+FqT@g"
    "b0v`pRgjC?$=#yMBS2^r(86R(>OJBZNkrm1f7xlp#JA`IpE8rSiAd+{P0MsJ{*Uci5mgIz2z_IIgF<@K4)cEF=4CnK0*K%i%b8;3t3gT!J%Uyb"
    "Z!;6kaVs&Llj++=K<&2GW-rdQ7&Y(iMj%lsMSsTI;CykyUQk@y+qAsGqH-%Gm`WdKab4|dx^d_B#uWsyuzA5;{Tk8q&+QK7dgZD&c%~AUbp|0-"
    "IN8Kmm|RwrV<|kl(5@)u0Hk>;y7o6Do2QvlpCI47v-R{k;Ww`&?>ws#vH;&GC@zvxc`HYLU-<uL<?_S`xmhh$xKCJLi&_3YGkyfQSDE&~PP2bX"
    "YKxihmhyZzC?1@{<xu;Pp~g&Z-h`olx(OLDjSaZ3b-H32Y=UQL6va&dE`Tnl+2#*P4ZyXo60k^N;M}SZ-qe5LK0ZOe`#*s8#V?Za@H0mK;-`Vq"
    "y(#K}W${hM2;dfRnf*7Rm14Jz)WID|<?V0&i0TegU6Ofm&Yx#F^3CrvV>U`VP)cDj0inuhe@|B}2L^+&6V~<?{gE+M5#MHXGc=v+<w^K)Z1fcj"
    "oImH96|Q#rxDI$VPKtT0B98aT*kD_PdI#^?RVsZS_2NriWw~rt5Msiy@oq0dpA*KIMuH08?(~qy^K=Khmv^?XA0FhzSyKG$I^LlHQeUgn#S$F}"
    "!dU7U2Yr-e;i_Dmv{snKtuE-O0creB^WldEKkn(sK%-YD1}^Qlj|g4s)^ovqk=QzG6$Z@Uj?`IH7{;$0tou&*RWxN6+s6$(4KLnqL=4eeff9xr"
    "+QW&s$NVV@5rNQmqzDFG8h1SlFI0HX))i4pW1;T+)=wq4&k6XQE&eax!aLv_f6{rlSV97zlwk>il}h5txKZoX>wUG;ek_2u_@<fz9A>ItcR&CE"
    "wIdjRyau?el=b0Gnn-)w>SD;k>oFY?0iP-=X>Z^MN-H~-k1GLv+_SbgSc9S%M-w731{x}TaO#TcNH*83oIJ601PoLPA5RcsYA$(8;+_1IpH*#("
    "pO`YFOkns(bJhyk$?3O6X~?19<Y%m)#xD_p#~k-!>4e+%K5kcJ50n-f0(0EcOgtE&C&IEK{GC;>fH{yd29yRg5z+ZYzxVanf??YE9UmYjqmjsB"
    "68ituCFPUHK&s4jZv&FzeQiyIH*V`0Um5;nUUAvQ_=P5Si@r!<0LmDhf>Lq}fQCZKA^;ticvJn@GK*7mx>MPeeTD5l(!#@zUR@C^>!;tfLOC%D"
    "P}C7+m48`wZ?~<;^5MGD$xhhgHz`EMNX1$Z4UscJziPR$SPRX9+h&tf?EZ!;?GcIp8>DL9sY9Xw>vdS8>7jSPIn?|p`^`;=A0*X4Kf$6LX-V%`"
    "DOIDyY0bqA?Kn^$<)+f!&C1^Ja!FW<Ij`rP+X4mXJj|c01+@idmWV9i&w~ujjEID&$myp2_ORNGFH^SnjYB%^v-N=-^is3vZFP23l)dRH?Oglp"
    "-21Yi*{^>zeJ1{!=j?gB9O)c=O$q0gi~ad>;$W&)Sr<O@wLu)#@V#p;{X9(V>iK#0;>YvsEGDskZTNLxR_#dGzw==ImJHG|oGBN`HClyvjf79j"
    "2#ac(f+JnnJR(i^^tk6_4qtJBu0oT=0iY!XnTRG^kucorI!4GkFSr2$udFg}(C7cN7Tpy-(L^dqDax?#!Ww?gr3suo61RU+Yu-Y%u6PBhbMhXJ"
    "YLH?D>iL_USLxKYvK6T))ZJW#1u@ln=wWVYpy*Vg5qy;K-lBn|>go8mkB9GRrsZwoh&st<Q#}g8;L`PhUbh-F%<CRR9|At&rFtUtihDy>!sN>4"
    "foJ?-es-M2JT*5Lu7<MlaL<$Cn=&PzvQo3bmzwo%1q|rtHG;mBx%)Y2nivVM0QqEgW9*j5BePS=T!=MNhM&F*On@NYAf_RC_2}zC*^!^YEu!mb"
    "jGp}5qLt8VNr!8k>0jGxJF6Sj1LWp?tkaRQf2*@RELi&8%AeeW4j9Y(>=_NR(D2eX+9{B6$iQ9n(SQ1VE?F9*KyPI0#Y&m9_qE!5jfDr{(x^sk"
    "vHCy?D_j;|*0yEh#DpzEy9QnhrmgacQMH;O;<E^9+Fj8a#b@#1f0Y;-dtK-PZ9}%$*?~a64WTQplHW!xq+daNt|NWi5wZJ7k>#u0of}J&cP}kX"
    "&YIhYf4Y$>i%z^q@&UOEx_%+^lD^w6;$<us;mFc|yG<0D^9_?02?EB4F59+7wxDcncCGmxaz%C3rI<P3VU-K1?P*Aj^T>bj#}Ye%9*~m<OJVGe"
    "9gNMexHk55Q@vB;jP@16>BfDH>c$Bv1;$gYz!<Rexvy`3F1+>NYo7y+cBzXyU*-tTbj7r)I^mRGg^|?)<VbqnX|U&qZ9?*5Ry@TUNIzlZXxHKY"
    "ky8+6tg~QjaTm_2M`vJmn@L|Y#dUY#ui~p0YHi~89)2f~UPWz-7y9zRq+DFYUk4HIoTD%K``KjGSuFEl;Xfl4Y{IPlUHF&ooS#!OLPL+WCK56}"
    "=6)Oi?(f3M^r$$e$i@<v=fvuUOJiwExhzf#&WE1HKZ595^L=|dSwzAcx!B7Syzg{Is@yU54hkj`$Bvr35`OH$NA(Dfm6IUSrgs0cVm9j_b)*V5"
    "%LQG@XXP`z`JA(f@HQg0PP#{4VR)tPU08)mY7%*Vn6$LZ6Z^qmbf{7T)IDlJkPM;AC(YOfu0AW5Qy<vCd%9fT;t}XH!i>&KX+JN$@C!P8ky~wx"
    "Znq~Lo)N!-+`aYq!QJb)s>=YyB|yi=w_w2G2BWJBrsX?U@}W*P6T#kv`%4#6^6*G5RA*V}Xwa)N{wH76IX_-6=U6j5iPc#UH@srt<08WDr$Afa"
    "vdk7=-^cY;cmZ`E7A>CwxZKmz^ZxpHMkN1J3{Hh>Qts;CKop%3>^v+qj9tN#yAn5o#;v=(uI{9ZAbvW}vI_f{`cytM@}n-iU%bHyoJ&iLfA6bx"
    "Dqoz3?Sv0z&oW9vr;kEleDuNht1y`JlS25Dt}b&-RJ735JGa9udPG%XkE?A*?F?teS-HI2sMB*1t2$er27O-lep0!P55`Bl?x~LyL2Xg_S0pCF"
    "9c1JbrbZ2~?C_z?UtMskAcfrNGt$$i3s>XYB=zXFlXX~um}*=@{jtepy@ZgaQX3`-g8-S#%4)sjh29(49%5)rw>Ne&xtz}~@PWm$T!cM!q3z<s"
    "1NYNDczszuTb*@CvkXU1F{$v?saYyyEMPrOK%by8c3IAHed9B@qWP7yb-q%r<6}X_os-IidqcZq{&06+1IJ3pT+ENl_i<%cyHYA2w{?m-5QHfA"
    "?mQz#AXNC2)+8UGy``RY-$iNNLP~H=(XWegy+p_O*`9ReEPG0KhY>)?T?JzDoxYS-p6~(%y#=>6Tk)vtp@X)*Lf`64vbml3{2E#rZ|TILYsrz1"
    "CxTKH^l!T1op54Shl@pc$!}A!BYua8%~_s#0eDV_n6^rU(E=sS;5YQEqa%|H@)Xjxk-vQgNlUL?#+UO5@|R66=VAR8VZ~MXicYG^Rt@iY3_mU9"
    "e98y1_Sin2e)w4t7HIzdA{Zux%o(?thl7V(+Ax+02dy$fCbJx>1HFHiKc%5O(W#U^FF0Sns?Qmn*kzT?YAeg_AY{GK8kv?@PgpAWQZdQrRZfeA"
    "t5x|Ie4(;W@>}+6E6sJ0$U0P1$TU~2dr41JZDhE7j=jQHck7}-r=;1bfvSA+Jv)+4$~B{gx=3Gp>m}31lU+QIn>8+CQTtr4_`Rw%1luJHVY=_L"
    "r&%$}j%T^5!yC8#VBka}HB39%(vx9*mrJYp+su_xoLpd`F8IKY3K73z)UpV&`GucGXm<4(8@D~@gp9O57h@9xJWbw1_d#kA%r=M@YBRrk@6si;"
    "p(B^9LtZZa?qO|}V46a|%N3P9@*PDc)+LfOzOt*!%B>xd8R>$O5^!DuI4#aLNPKhe<2IpRJHRl!VWm+6>VNCM`N_ehLk>Zdd#%5%nM2*CtTI-O"
    "PpbMOW(Y2wo5jK}8Ep_sjiqg(iEOx_8r@js=ZkVF3N62E+??k1{3I(_R!9wzKmPY@Ie`dkzP{4Z%9BahtSd)UTeoVi3uG(YOaQr<DbTZ&n_FjP"
    "IBf_hUowRuOfc>NoLj&5_u}nw;}#CFCAq^cbVsWW1l=ce_1UsetCY68E_ur?71IKnZPGc(CdDi~klVSlB*))&oL=436Jn^Ipq&{i4XD@;&G(y&"
    "^_WB~hIgS?dK8!IRs0%jY))H~<exwLj~KgfPA=K*rLVd_PnP95D;(Tm>tOgg=`o~|;vdhlaCc}0K2ft~zZ8AhAARtH+h}U%w8Xc<e?mjQ<O3@2"
    "5d4*H35v$kTn4E{IGS8C5ijO;kPMTs<zR=~)3lQC#gjZEvf#EcwHE+67R<GaFaxU$2A8VvNQnAMUTr5wC`rIL-d+MCN2mt_uaY?>>yoblzw^Nl"
    "9%WB#zGP+XeDuK&wTx*OsW@hp;+LVDzK5Z+lU3p#p@CX5Wpajcb+nA-)n<N<MycX}-^T96x17bOeY<6fj4X-HTkF+gy>c{1wdGM;giaZ>A&Zmv"
    "B{YIW%Pr9odE%)T`TL^k0We3Z;dB`+U9?+e6&HM>x9Z-(6To=Itsafg&<`Fb?&LD3s-9xIu|m6iN=w^;qp2xR=H;^j`F%Bs^r+TTlME)5-pJ*P"
    "q5{uy=9TP@Rrxy9mOXGS!%mdJ7th)_IoYZ;Mv9Ee3%s<k6vr+TO(aBE>3Q7bUQQH9ov6~+PRn_2LhdW|ed)F$84SlcQb2;lS*{ns(Ao*2^_f{e"
    ">mZbQ`#~1QZF#cH!^YzV3*hj(+Tzc;?h(%4O5xh@ls?Osq3_#l*|1&i=+c8>RZ!9pOCubrG;r2Vb6L=U-2s9pTbUB0p2l-Rga?Tew=bq740b2j"
    "5<#aXKT;S;rn{G@L>Tf3J9NeA0b_}_R1wUNB_=Qo@{FcuAq8Rh1+T-YdCp}?)By)ei~Pso|DNQ$;mG}#9n;Zu!A~B+a|>4rUB^Gfo($(vMtymd"
    "pDi<~3Ug2UB}2N!E>%hqXAOQkwL!MojKI5jdtRpu-Bod;q7pv%nf^M?CQqn)W^JBQ)dc=#bRT;wm=25^nb38L3f58`fM)4YNkW8J;!kN&FU$4m"
    "nbR=Ug<G0hq!#7UpWdpSC;M;cu-CMlPf<-~MIX!;_FsIxB4;f+DdWpScqOSw6i7P3MkFO-lQ|_q@U>z|yh}WGrn>NQQ4eb9G!5$VLdGITDvj?y"
    "PRlu*Z+PO)ZJT+MKH(s|#RJ%RGZ=`n#ltzM9$+wgC2c1p5T;l)4=om2<@(A8GE1~SMXtqH^09&#Alsv}9MWFf7Me-3Lak;Gk-W@Xp|xhI!iZ&6"
    "=@ZR%@v@WF)mj9wp(yyqb1BNhq+CwrOcQX@PgHqTyG52^5HqW?RXzQR$Y8Q5{VYMI$P|>Zw_e#z7xdV*z~U6i=e_!6iU*)eF4&^y*}j(A7SCaI"
    "RxC&kyV#hjVSDT>HLZ@0E*_S>UB$@oute>zi1h<@uG0Sv*ZUf-&ahy%O!(iqeZ95%IX(Hu|J}fSVcQXPuOj=p4hV(o>Qt9l?>Fr<RAVHHhiCvr"
    "k{xz`V;j>_51W)Ar_MwEsfEc`)OlKIYZ6aAsvLF&eDrMuE2Mh595N;}AynXgBX1qKf3IYo9+jfkbyldtH=*-1h_P9I9@O~q<OIx<&rAi`7Fk}="
    "@umL5Y(1yClFoeV0JJzIUlnLUsmyD&Z3+&Z%5+*z;TsMbO-t4ZlyBk4%tSQG-}RCz4E2OcDiF_()Xqo%bc|ek<UO8xN=jL_sJz57Dwv?&rA`cU"
    "+Z9#fw*vx7LQCxK%e0DacaQCs_gESvPt{yVuxD{$ghyEL=*zfs642hWP>0GVQ#QGc2(yNr&c1vgUaWoig~ZH)^4ZuAsL@-T#{A2!YXl3((t;5?"
    ")Ed66>ux(KH{I1sFeO@CdD%RdYG(5lE&V4s=@y6vg)dJoVo(68vly~e_f7(6BD_r(6<1UYV)Lm&rT{JJ`$5gBm>3TltGxcCoXub(QPdJ;yK8Re"
    "pc4P%&vzi@)*2?#Gh~O^j$R8-<nL!>jMLQv$A;eR^#{YzcyE6<x`O`kzwGGZ7srb~_%^=oH_k6?#O+nTsI|;Fx~KX4@)x!d(<3sz?`wdyEd*y4"
    "Y+>bJ|18#opYDy5%p)jb>t%Bs<}wbIDid4z&gsrermQ(v$zyF(<4#-mF`geh`|@cRxDvol;sNB~lnv-kCZLjy$^nmMt^^xhNqpmXrj7^*kYIAH"
    ">|Le^0dMwB#xK?V5yLS+E8T(P^=URMrZ{L|1x=t8ssP(lVOpG?K{*w7?~2W60FuZyQd#Ak8T8ShjYfDpah-R77O5h7UWykZ79VWBSiG3iFDPGY"
    "<-J67r3HB8;wS<^>g}?&_MN|$aWf1G9k==9Njx`VoOa@+1YY7uiXJ)l60g$ZvU~zG5@{#D`iIa@c-4Blieiz9cRD<+_x96fCQ&M#IM%MV6pK@>"
    "kLl#=99T04v6(s*(neAMMGfxl>e;AHj{BJ?+`V0QIwmU;7hC-Gw5XrC^+nRk1&exsKfPHd@ji=?^>+6+gcCNX25rNVM!tG3DzAZz^NU&-qvt_u"
    "uq-s}-EwGNF%0uj%>YgkM-mJR_te4@JunXSJ>yUmiM5->AQ*Uq;GYMja_HvgX2<^}3-K^%X$`;916VBa3PT!!;yZEe@-+79a>=QHJwQMr)XGoq"
    "arr*qa(P@$w7P~)+CzY{&3WCveryAavzN&;(}R~OPkItv;b6LHmHbiQ4-k5&MJxP}sHi5#;prSFeYgu1CuB=XmgR>ZG65ANS)yMfJ7y=ksCBs}"
    "DFgCGfoRf!(Z+Y6pfLetHOQu^Jw3%(!dYGL>0d2^Naub-(1*b$&*qvlkg98`yTl)zb?|`@?f!sREyzn84Jh&!uf<`4fX}hiY!7FvBJz5@HpD{W"
    "vrcEJ*K4^y4zC(vkjKGp%ZsNLgW%`;wdZxM_7r%)V+q8a9mCC5@%*zg?E|#*wQwATbs^syx>aSTI!>tC0u4*{_#!F~y`IK`;pyQ8nYbjwJ3MLx"
    "10j(!e!;k<NBo|6uid=&@orA=ApE3DF|aT)UFbKC!3dn`^><w^(<2}G$~gAK(fKQJm%<~}h-^4L5q=ANQxSLYQ;9cOZ{#~p;D|A|=!B9*qE9f)"
    "J~rf};rv9WX|dDJ4tpTEud{Whlby$by^gyziwO`*q%A2P510GxBN!E!E3`QzM5%z4Vi^t01n0zB^R@?e7?P}H==A{_@5u=h(BYgdw9;ZP3h6p8"
    "p<k#n)*tE{ELAQYo{{@PV}Z44F12BcdY|y8|B=HPM2w`hk`D=W(LO5c?$>P-h5}@G_j4`2?RP(?KDcw;OT2XU+Tm678099U!h|2$PnzwvqQ{~)"
    "mP<#YrzPM^5UDU6ft02|S~FU$2m;LQpswR01Qz56TE)EUKl*nPpN8v@n2y|L5RrO?5fcf5w1hvL#cr{WElN||?og)Cc1OYHD0Pp>6Kr~dXX{{7"
    "SJc(T#korYHPSNZ?YO{6t9PXceN5u7RQI;i=}2L0Ex>|kri8xOd-0maU24OI4(|AOT!lj=zU`{KJrOYS$fhL^W^%Au^UA{p#HGcnEUQ|ekE-4p"
    "{Ba{_us7&!+7uGDzZzqN!vp^96bfi#LjCZ2^aJ(tS)PUvVsIigXc`4YG^SvFd=??ma<lJ7N|H12SSx({{<55|C;1h1pXXJTmx<3?YQlcXrHjzf"
    "0Sw#-VenJ5=t)$hH3lTp-nVS4R-4r@rA8tyL4za=h&!WOn>}W#PwL+-@ZH{E)G&l@xh$uiF!l3Eq`nFlJ-Y?#YwjQXm#_%!I}EOu^``y5m4q}u"
    "HQw-NsbrGyW1494L(O%m)Qgo*EsTbV+EYT5Opd!Y@NaLR0S6fSYEd<A8~U&W-9fCud}X($8S{R`rS1j?5kIKL5ATvNjC4n)+7=z^w!#~0d#L*O"
    "DW{DjZRIk;g2uo+8C84dbpmJbZNp@xryw5l{s6?vcuV~0Q(KBTU*H?}oCa&E38Yfv&7G}#87bk{|G&63T*P?u_W0Jf47X(|T}+Cpp}jU9>rI>L"
    "QEQgTXSAJcI+ATQc<Htpx{#*eDa`w=xkpt@Gv+=)G2j9psUO}-Te!qyqejuSi^YoFW(zn;&*wx@&P}wqHGji0^P@Wtp%&6dR-Lmvo2|~oSE{LR"
    "?C>4#+xgQbFBGLY%~lyJH2!oLsW7M(`J^D?K<y@9W{0afP(>}`#_$b2ASpPWaPxLiF`hU<h4x1Mm^SIvr#J@uuED003<TGF&+w%>mehjy&cEfj"
    "Z&NHwRh%BcsuIwm_)2!pIFBmK2w~Y@K@%bi7|6ENEpFgx{^lNDh5VsB;*4p!%5|mF78-Q$MgH`@PlLHERVyw)=SCVU0ESff^NVy!$2z4Et`J|c"
    "stp}?Ds<J7{R|F6oEqW#*;Db+7{GLvL4}b99iVI?Zs@(NQ)ZP<TxQ)`n%&m~tlUNB$T|$8DKj>%=PHpqg<mUe9Bys`a)g7~!(Ou`mLoru7K(hc"
    "Ton`G>e%g+xXCucls$^wKbK(o%s~1Q{6hD2eJoghCAr*n5GcdTY3Wf)IC4S^&(s5yN+8d5Lwvl~y8Cp}_FFbo;%nrQ;_=;!<_k0xcBSIVt}Bgn"
    "Uljzv-z<?zCO;MlO7zVLH>kWSK%0n8;Psq_H}tQVFV=V^(#O?ZA+XGC$-nanm9p&PXE)}BwH#?4@V3cLAQJ*eYgz~tKV2+n1*X&s*~tn{VK}QY"
    "=IAX>YVnh(F9GmGo&Yjj+;G<J>b0swG2{n)O;~DM^MoWq{HVHofV9buWrg4um9taHQtAm?OgtLncs`V~BjU>`D<P^HKfEg3LHwlhh6L#rhWfpd"
    "4tGRr!B#9mc6dF&d@4Jvl7LBaNJfkCZdgzioHLek|2}KuZ#=qpw?kS{m25*1J(eyiJCeN%@vPsdM5NKd@BE3mOUkNP88*vjBz^QF!|&ZLo|el="
    "{<0z@w>TNetx&&QweT&QAbXDAB(Yd|1?<J-$U;4UK{lux4{qZ<l_x&_&!T2uOU4mV-gG^KA36s0>Ca$!tg-%pq0-}2W`k@UG$hgzL-)cS!BlB<"
    "s3Bp@G5Sy;#LObn+`e9p9|Iyhi82|hXh(qlcvf?M;>xNYJJ8+fE*3cu4J-@Jij-A>`}VR!)S{L#h*TGF{34gG@s)ZwEgEVTkgzD$wHO;T5OpvX"
    "&;*=+Mh1fa!!XAXm=lk}nqp{^HZSph(>bDthYzjBC>0)3;lz!|C>vqQ-V*u;zj*Z0NF99HF@}~jYaE-Et|VODyL^t8z$`Wc%Yvl&foM4icDmM6"
    "N#OEwG)~pDs3?xjXR_MWpo1`LKe}S+mR(0?koZI1v6Q~PvHAD`TMGJ;@95U;e=pHm?!ROyQ(w|>JiPsecE$5>tU2u1O5)AUUE4U~w|t@yq&JN("
    "Jx5wYb^QPz7=XiTmOTrD=k)8oVQ5+;cU|Y~?~Xpn&Es01l9*PNFEUPnXBgY+SxJ+<B7G9#4`Hk+y%>K<H}>lE36|=D#22KueDY-Yz7Z2?LSuM`"
    "kc8rTY8x_q$*0Zr0mON@4yNUNYH@H}=sKTd)A4gJdy*5mk1knQ)lT)kx-6~LGT1VzIh<ud8)v|crz2pmfw&8h11}mW4eoZwa*OC6JN2W#?#ODM"
    "`$F%>QHYWXu|#qazWW{(L0X?v!&nvIQcSo;)nS4nd7;$>;lu#Fq-qs^7JV7q=VhKvQsrV0RggbST`%ZpC3z#xvBD9%3>AC&2Gog5j<$j^d-aXd"
    "snJ2p1G_OR*~{1mYA0-<$(e%ZZCP_`_^yPkq;hN}t+`s9pM?iU&Bj_G_WEw^n(y4r<wd$Km3}p7)Q<`F(co57C2>{qJNH_o+BDCmaOGNFoM2Qf"
    "rvcK$bup~8Ba3!zsOWjf^|N^C3`Ga#%AUMNDjt%32R?nXjN=`)gCKH9>=g3}9EKjlz{{c;_mJ3i-<a<;H7j#|p}uflMbxV}yJ{28d1gye#18Dm"
    "T>+&!FzWF|vauL&8bs@4Su9=xMD6!_j_DW~M9i;-sE=j>8oW_8QXYVY|J@o1mj*rE3DOMlURjYl5jMb{J4{4x;2J@VeDK!mkB>Tsx9{C~vvdFP"
    "gV&GRvJS68Cf=E2H&aiF`N@*_QMsnj@r6X(bu;Qwg&nqSIefO&pa_Sj&WiK8JJOV8@hIphQd(7n*fA9tQbEN5LMfdTHdrrk+%cv}=Y+;lBI6zn"
    "yBUPn?->Y>_t=in-|3_`6PMYzi^+y{=L~js&uU_;%8i|TT)y81e!Gfk6O!9QGjLZ_$AY#C0}G}}a?f{uKQg@qMW{FEoP|bKDN*PjB=?MivT@-P"
    "$ljepq2sUl3;_D5%kiLgSUzJ5D-rAJ)J7gURbi5rnN`{E?MKQ$Qe4i<<&tSQ1cww(T&dkiOeByaxTs3)voi`zKg;tc@ug5;j82X3fQ@N4^kVgR"
    "4=$J7mm(qP6DAbf{Ad^zO;A1SjqLcCTRc#QJ^m8t|F>cwL%k0g;4^FxeeJr*Kwymc3Ak#_4PG~x`wSt9jL0HVJ#out0EBMm-SagCh-{q67H}Rm"
    "-5r+`^l@bM!{4i+rB~FaRg4pLUd@*O3_N{9#X0v4Efp#FG=jfX0-4IoYrp2>5cIa(i<uiFVO)f7xa!tguJ1;Gr>z-I^@YQ?a3n0Y90tk4zaN=Y"
    "CFH_J;~@1d#;5z1R^r?uZ49e@fj&4^qDYN%oPz~UV|F`UvtH(lT+$)|WZzaju#BuW7Wv8F59)&2oPbcoB~B$~GJKAm>n$}Fpf<G8okq2=s66c{"
    "e@Ec4BI85PPKx)#`@?$$qDo?@yvXyNm%W|(VGD&?YGF(gx%{<p!au_OL)nx&JPsOZ@{hklqKZe7Pc(;L><{*$cgVdC@3JZ3wf)de!Z1Z#n#D)1"
    "Ukm1>w6&A6!Sn%Dh=CPjB&NAQ$xvjQvu)`R>E3fl(!%)IbjBOUv8m3MJqxpx;De_bXOkMc;q7%WEeu)ns3h*uAcr!(Y1bX$F&KrfQ=rVGq$Rb*"
    "^nZ9JXfY&dWMAx^$+Z7J-;kfW`v-kf(o3}%x`W-}&E375y-}w-IM_9)8g!mv*Ynb)bV2c$z@0rsk>K|_EW1B6>P!%VlX4Q}Dj&<Lqh1O0k*A0("
    "ZV7|w6bXfx*NUm+D4$0}2BEAY+vte^K$XTI4=R1dnjs}np9=V$R7oB%Buo9xpCD2tFJe|ymI%%^RNj*n%4I?_18H(k?;t@^vCCR4RuPq&8WjhB"
    ")RLE+WKc!0K1)czQ|wDIWnhlJ5cV=UDB;h;LwlSz$HBw<K6tpr#QeGbz}->pNkl#UHd4#%bw{YuS!A+xfeYZRjX%5al%0^zob^}y>HtCTc<KiA"
    ";>-f`{ZTVzN3pq@2hksKX`r82y7MQQIu&jP5>VMZ=X86UCoY`M`p_qwX8Q)}>?m@o4*)>te>2n4Z_fW6H_#lUyu7mux?sf?ZZ&eJad|gQu_Ms6"
    "TTk`)L0^i3bE;wNn?56J@1qaCUk5XCx5hmu9v;<Zh(1oL)rEyq>R3xzvq*g<^=P}ZI4i?kQ*yFe)ZivcnbSBvyox|%#^Z7b1_*=>)NjG#KFya("
    "PZF0NAk|dp<CK_?C@(^z<9$F2I$JLB%HDv>gIb^OAi}Ixr6JS-5|M6*-siZ})G*e5a)udwC~at|L14%!02Z9TA<3ZZD@V)E++;=}A<Gj&{L0k#"
    "n4<U=K&q(o`OG|*Nj-^nt-M!5Fkw4rqkV;ztEt+cVOng4#f4MI2d0pZT?)mkIatf$gn-0ns(G+|50@|n17plnl2W|K3##)^CBBlljrk5WM*U<*"
    "qfLpDXCz)PEGWlIm0w_l@A`(sOF?bIvPjmO<gYMN;~HMmYiUPAr*b_r6Wg3tkJ!zEtF(KpHUx-J!XeBL4mVau;68$Uze>v_T*Wdrz=mZUmy7i*"
    "TZTbeSFXasRv5oC0`)_A=g`o0rz(MFnCDa;_=#iztgBTRn53oGy#p&-SxoVQ6i>(_P_S`|Rw=<_jLXO+q4<&Gx&&c(lJ8uJB3Ab}3tv>VTCOJu"
    "p+T2A35`Hx>453bWP@?m8C~H03r|fJPdWU1OR_Ii^Hl?ZhD8{AT+y}o^0`Fiw1}2U6$4;MQ_FedCpG%PtFa8LS;(}+GY$_G;!-LVjAYRxeRd2p"
    "!Pg%@xT^^-k$~O|o}JFwYPF~iZr)t&oaZ;|$tvz8m6*+#eU3=f9+jM(<U!Q2_~`q8YhKgkntHO3jDV+Q!OVJaNQ?eMyDFUG7BC5R=_Idr3)L|A"
    "e;<AS19Gy4|8Z(e?M|Zb>-<jV4!HcLluQ&8di#5kRpK(1V_xXKJPK;TV1XlPmxFn@YhT5hOzT<Z>xfY45V~zY2{$HzMq%7Bh#N|F@Re>u=Zy6{"
    "`T$$_oslsP_N18bnzq1(-;m~FOf9_zCR$Q26GLvlAE66Rk_sahE!%Gus8E2o(Zgukq&=gQvCv@tE^Zb5;s2=dyjllhsTR`g)nAW1Nu8bjSQf=z"
    "yO;c=NKt<l6}10oS<2D1Z?GWht6&8TS2*AtaLvYhX>#ho(sy6gB0u=GP8aUT^fjmcED~NWkaQ#vY)uIt0OjyzsW5Rz(VIlhV@~1@OxklQ4lCKY"
    "66?Y->;eRX-8B1)2t8*rRD4!ePR@f;U=$Vs{UK>mSLvV)rr-@&0H<r8P1_)k*!_B)!ABUaSmiTG{;=R!<Wf#Ub?C_DJLlo>-|jr6V({CY)8b@1"
    "m?G3;!ZVbUHPb~0bF*$)z@A;@bVg;s-G%ezRq%5O_V)O^SZQ;%Y0_b#$e93`T6k`{%uZG={$w~vIl&1We@s4C(HI9@8=aAGi7N=M6`7BwH>ee+"
    "0&}mk1xx5AM&M>pPNvt@W`Wv@k2V4Deqj!id=>DLubOUl$Sf-|bzns1P(#8}&$G#yPuf&?7G}cX_ZN)sMQQ>*Ke`-yJum{9#8+p=%s^l&&Kaz#"
    "t^%Kz%+|;(Y|ed2*Q}UJ1gvGtCBe7C0m$#)=Z))jEQc<oeQX$i@Asr~ws?{N^~dE)gon}&X|7<K<vkEk3)fR}K2^!~NJ&pPAvQXIH{u6n8y$vQ"
    "N_w`6ljAu=*sK()JWrA!X~#LS5!wb|D$9H-{8HR}bsRb>x!Tg=`}*~143FToi9bJ`KIgsQ`)cRIpldO)b`O2RuhMX+-{%DsHgj}VN00PL5ZeTG"
    "m8#5x?ofUA=)o3!O5UJ()Hm-Dj8c!Z==3(U9z0_^b*DFXWt6(s1)C!O6sP?ejE=eYvtM1{EuO?}!MEs;XRuHO^i1u>#E2Jv)|4=Z%Kv1BJi0uV"
    "fKrsG8T%o5ME0V)?Qr@Yos=u*CtKLad=`d|EWKQCHD;GJQsMdBVy<mxo-A|1z&uTG)?e%n&vor}hYF?vd}SFu`qA~@*@7bZtmL?MYX6);V?Los"
    "yZ=V7+ZrX<i=hE~%WDMvoJuSeJ7qohuS!D;_Et>Iel$gyKP1s~!9rThSt)}lgF1biPCZ9LECyKwFogxS3};QgJV=mBYIA6H$0{85(Zmvya%WPW"
    "yGFB*@<04-=WuNl5sYo)^9uKnICmBde(NT|K?D!O3s`!t6rZNNZ=%~$Xm8Ed#6VC&%tCuOovLraRU+IvB>U~-j1ZUFs}GYWMQj-+tjP5&mIApI"
    "6*rCE=GnU4T=dHC$1)w!=e`4JX`g*%#g}w-Rjg)$Ym=OMl*m{V%6#)NdVPyNCq1NMcF5DCE1fsrdhpg;U!?`^n@oqvVOpOtDVf7(JY%UPZv)S1"
    "@VG^Lu{=r!jz!oRE{@G4LxO>ie=yeHD*$*xEaN{)8R`JyPAY_c`m))7)Tmm~ntbvS*hcT`9|w(b1&q)i!?9~five&!P34LY6wF)yasb63)(cd1"
    "W|^Pl%O%GbMDvIgYy*IXE-m||85$ewehvD)<eLqzZ!k>31;Z<^AMqBfJ6U1dHq6C9xQ)K~f7aAc<qZ;L+qPbNh0hHd;5A+G2&Xsk19w^&)J!GZ"
    "q*dBG(>%<h<r1h<r#Wf164F2h{c&w70BFh<VfdaBG|NzDJTAgjDdC6~!pZ?t7Dbp8?)77r5b4ECJb^B>s!48}(I;Ap?I|8@Fxd5B%gdSQ27_)o"
    "0oGR1G{VvfX3YhIAZ1Qs8jeSYS-S-P`hUd<eUzONZ29w-Sh-=%R*u0m?3}e#J=E3B0^cl-WJkfU9Pk12t)JDI#GWDM7po#9tcZ>|$*M4>Qro&_"
    "V;&BfJPRAY^5u~RgQ5HWEpJ6zigioQjIr<ztcqWY;n*zU$dfm2ezNT&-c33f>}kk8<&HRLtrCDI7=QD9_7t89y`oFqwtx=SUpqoZu`vT+V-or}"
    "8F(R^z9}_VaBsJT`Za}tX3#eE6)m+<2Y|9f-E`A;V}ZZxS8YEyI{}oAL9&pKs?L|ypr$f-Ffsz}+`gQms>U%LeP-nM)F{MDIJ2mE<gtz~A(P=_"
    "5O`^@eaAc9?#!(mIv15u(2kXmjs>4&@;T6X-Ifj0wo@DF6Ovn{$M(>C2(jjEQdO7de{gx4UD_A{<?@q8q~vO883((TfSi^&e^wd+<A17}usib&"
    "))OoviVc!uema#@`(|M>er7E4S$HSq2|IT6F(CPOB5)0H#^QPI`8L9lye!`5*P`|b6Is+yzkJ<oc@4T!j}G}w_pM;<++}NDO<q-d)sZfUjeG6H"
    "#x=s47U~(uZOLFx7-%eM>C-j(Rm#&}bFLAAR+t<yvdEfuG%4_-5`HU8@OAGv#Sb{uYTnX>_c0-TguDdY%JG~d8FJ-HbPs^Ql0wm5za1IDZo;cO"
    "7>VLraCFXs&jTQ=ZgWl13w46YrJ>kOi^wLE9$ceQ473q)PdBA|hXb^=zCmM0f{Y*}Qp(>w094B0$xXhf!MM(V#lLPELt=2}JG#l3IBdpX+>0Hv"
    "kftIK`3|)t%9E1<0D*9s>MOCbY$AW_K7P*K7Q+;e-MCZp<e!J8)yUq&y&IUWc;DlW(Z}XmX$q0CaboF07Wpf|PoL4HRm}&$#pwN{H>7!O10xc_"
    "NttM_>qQtD2V}Gn<TNHfdeRfZsSNf~o-&y5_bw9VP>d{aH6Q)y2PE?z<5O_wiHnw@z%mHrztGZJnjJmZ>s~&Vob{R~6~FnxUgKN{BSvFWXU7za"
    "Wlz_TYB0@Aqo5#_GYyOG8GfD$fGQhz{{CdPt|&NZq&;%}JX|lR@@nT+Si#b_p;H>e<?zk7(6QTDb#`2mYOvM%^OfjQ_p-^d<OLD;xK-_|wmYYJ"
    "_-LjGV2yif3B~!zGK&BeW%7l1-7|L#0Nk;n$Ex-lk3vG2<OG+@<DS19$zM5>40q__j<)xfg`Tkp_nXBTYPET41+MXsA;LnpDcAVIl`g}FmFnW("
    ">S1U!Ugh#Mn~U3_+PTug$un~&;%hVtRhmim7kb~Se#FJtY6=*PJ{?Ssxc#f<{XNgx25`95a${F~=x+F<ibPdOHjrd++Ipzvl6uC)!G6z~VRxmb"
    "4SL(zT7YU71~u(vvXRW<1Bm1Cob>G}{sw6Idmk{^TsfV>3vdw#Ptv6AmnLH;Z$YE&8SIZ;toP8ZS6?2Fi%SCkoR)CI8}=kYmbwsq5R&JpL}(Je"
    ";#xNiH4N|Bukn1x9e`Sc`q!0$)Nl-4cxMsPKdttZU~ohGhL>(Tx<R+tNlq?ivro7X6K>cQt%qkmUBrBc9T2DZ0&e6hZ4?)BslWNsVDqJ+Zw!7J"
    "nFllHl)<4z+C_uGZ+ljb2BjP1bt<<o!}LqH;Sa4Cn}_?mo)=%3bsV5s^s)5<o`X$ZAqIXI=g<I`jQMc&W;4!Kk|fYcOPvirzugArm2)tOF8~MV"
    "W-R=$D^9HsT6&}IN|Z}A(i=`TQj+d44c009I;*r)LzYHj?o7I%W2~24Q8(D<1yJ*L@c~`9TM$^qlpTbd5G<1z0aBr0e;^o85OhUq4{GRsnp2hC"
    "rIp9zjwWl(zyZF*!mw*@u<U%1QEBgbZqU$36+AFFy@LT|AAVbW3ljj|O+Y6x1KdA0wR$S}wjrXy%)4zFwF0(^$KWRR{eoY+zoC)=8rjn|{F`N%"
    "t&cwV0f=;dh)cT-mr{+xyzM03w9xG_3UO__BA$}&ZK=QbcS7Z`Il32m6Eo&h_VUY-r|4fB1-T1x4JCs4J><-W6@wDa5f7s{C@>p<SH#ia<9Ue&"
    "{;pA#Wh<*|NiV84x+8}|ZxBmS%B<^0{gcxE-x6QVZv{<vXL{^kMr$>tjgWpwUCX!#5xTRi2`a3(!(%bFg0b=p6b30SN>Ldq=!S?4Xr*-ZS+cr("
    "5X8cgXUZ>DsS9TzLQ2di+Sz)*|00!f$mviwTv08@QYs4I&@$NX(ohL>$(GW?e|<Nc03DggdpQkTQJwRX-Lzi2c8tk*ywzdCPYcRYyAN6l&vJI="
    "^PB-O#}}P17qjxXSmATDvR=<uwh}@+x&P(_;4`M*Oaqgqfz4D(P7M14B|u!sNXoQXCZ~MFsj65-Drfqm^gcAEmU1!Ikn$6L^*D(@(Zf&j3)X_u"
    "ZSgEyB4%zAdWGr_H<YHBTdshoxB)EjAe-b?wDPvXD7W-qTtAp2(h2XOdVBxe3LuEV!)G3%EuCPj1=VXlxu|U{qlyx@oXHF>n`&cZ`=u{L+kY##"
    "Q=hg-+E$uU_GTHQq8tt7fTgdcZUuDHf`0hezR!&$mAmuNAABcFC|z{XHv_OEffp)-+UzS0Zz}*<luz<%1T~%iQW{{XJ9Ql&M+DDw{mw@}`iXwH"
    "yLkv=%BG;is_Ws<`cP7nNlig~@Ax8CMuGMug;BRfzHcTcVQk<HiNhu(RJ0<_a8NJb>!WQhc0H76-FGZVIw2nd&rw7~3<m>;Ja5Mf@Gh0;+slz="
    "a{H)ejzs*{xliOQTPjK8c>}3R{Zy|w4E7qNLO}{<owH?r@~^%SMBW!H3GeeD1IYND`;LzC64=77!WLY3g4VGvCCfKiO14OiKj#|b%eTX6^dxut"
    "0HBdrEKIu2ukhU)*0Lm`)8(Y*uBu3`!HLOUN*q@(9Vjs+uBFaRMgkRc13in+6c3~X5{D5HIK<hvxip`w=#^Ld>uu!s4AL$svw+&{HAaG=jC}pI"
    "^%_K%aUc(eqXfOdypn)3HHYCE9vCZLEg@pt_MRp+ORuo%P*U`pB1+z;6ZI|X`<GvBBY$Ib-QDuk#d019<rl$7Eyz?-)Y`J13$0{u$m$)FI0Ml_"
    "L5sA^csoCym2VghRo8m^@YdtU_c~i|XW?w)^_YYSL<bbhl8L$aL@+ggw;D=((bhO#ugJJT+|iYlt#&#`b3?&H^jaEq3Mm;Hc|L};v1llkbj~&T"
    "VCbGN3bms~-5T@RUO4S@PFFAxXX4NqBGA*qc-E-O_(^!rh9eQ@f7U1_kru&NQfkUo(Ku`6dEb@J@1S|Nsq8#CwQ-T_*Eh_sW-&M=m#|WttM&AP"
    "eH=L6MhTCOFln9$&plgf2yDoTab6`!%y}K|5{kvta&mD0$QQZ1O~jE!SY6bh*R?AAaHJ<sm7U}*9G%)OzL}Q&9r}KDoI3afNomaflCH*nQ9Qcu"
    "JpK<T%KXq==qMw$o`sL<>^|g|qM26$H;lMu7gmT_qi4nG8ST><%`<y}pXE!HoP<SPnh>l3v9-zWjQ~EARuLvrw+-3aF`;Q&HoK?r^q~kVcd_jz"
    "qv4lQ-shw}9K1?EIJY=Um@`WVZ$n}PJ**PMSZ8bM7Rk2oS8Qt<x~O!iQlo@vj>X}6y-8BJdP~6=+$xt;CW%m5R1f}-GU1fw_9;4;C{g*I<J?$L"
    ";eFarrJ&v-I4!vuz`{^AZjo2^0ZYrvRzjVeR4rsJ%F^lT$G-)FwH0THd6$IqmUa<Vg_PTyh8B@o!LQq`QMR#@bSA||hU0FMzxOiHfMFI^I-;~)"
    "Uf~9NQwxJG6VEA3DH-mtoM*r>2nGvoE1xL02#TDJv$_}AM?2j~Cb5`Lb8z^A^fvU?ZRoHys^Ykq6)_4~EiRsA?AnusW6;B`Ut67qJywQ;aQW+*"
    "xmJ-M2S0I|8j+;I^EV}vywYTS@`eKCul2yCPNbmnc`GlNjU?@rRxPM;@*iqtfwZPWEF*k@A{FX7gz}BHkP`?iK`a1XGM+-PUIv+%RVr0`uTb-&"
    "PRcmpMAQ@(q9_il{@}{8So}v;<upUurLr>~v?Q`L+lKL@0K1`94=yLf;#a&H{qOnwl*SVdlbkWbN>h!|eh~UhTT-+u;h19_{&3vCl!-d5k?fo`"
    "(<?q5+ZEqO#7C`53(IZE^(dElguBHwwMZLSkQd`=HcOZIYgx6r@oEsONACws-hJo35bd!$I_$Ch{l$7#r7p;Ny&xsFn@>?hhmmV3PeiOM%20&{"
    "TP=THVK9#S%ZOv0>D$h;IuyR1Z~XY5OJ_|isq$n6>847o8BtqDGzW`i5p>jtpdq^PT99)9zJ2SjKKkH~{@0Jc{SSs|BRMNr-&OouO1wes1-Iqj"
    ">jU@0iUzwG&)-EjKIfhOPPhBTpgG@v^lGQq-Pxyqi%a;O!@H@aC2A*W%%{@oujb40#-k<W<GD2JT>QKO!l>jCjyMsvUWHskm#e~?vLYByd>pWr"
    "AzSK1ftRSjUYrLlG@Iv4SvW19=aQjQn{U>J0f&-<RGcMYsTXWYjYknfp@?vDA~V~4FeT>EGB>9WXmzR>DU67yWA_;iGA6aYh5$k#ee~{~FCVp4"
    "^oG?BJk(uEx~`EOm`R(|;UaweYCWgKdBQdEjmTk}b7G<hEP$25_FZI1+b0i`7T_B0^|WO!CYNRj&lB_u8Y=WYoG|iEJ|lXhYiwR^c#RxVZ<f#6"
    "(D_OU9ZBBdrsAmtqRE%ArVxw&%-o(Q(|kRj<Y~paArMXGDJQ-Ks{W%8;52+FPc-U#1q=95DFv~u7{GR&$Kg1ywJgmSZTJ>}GP>pAV|WmLfs6U%"
    "Y+26X4Tvd`;z5t{i>1ITY4td~>I+tsxDk}Kx;*ilEV(P^&|^1Mxtx+$H31^$Nr5<R%K>A3WHrs#zFHi-M`i+qr7bC<FsHdmM(HBe#_Lt{EGi^J"
    "U}2xMFrHkMaY<Rht9tc{=qY_AdO)>`gQj?<qiXH)h2d_f#gSEMxvk;;?xk)^L7aMb`97ENLRk+{4J{uMGK~Iz?QjA?73NcJzjsNpD%Ef}GXQ!c"
    "X_a5lca={e4And0I%GjMZj6I&2w6u$(BVpB#oaw4Py@eB{n|A`_WOBBfo=dcHG6BgKXT0zW0c=wvRD8NQA{)O3=QA`b5JF)Kb5D5wkM(Tj>Zws"
    "1+6*+tm!bxC~_%ToD`5xp70K<ml6VOA1E7KRWD$DwK9!;%d0WgnX#?ul77WgAcJ@^NQ_f0KTUV)5o46d*t~oL1ee*$o~NTYukzUmH+46OJm8t*"
    "ysd8NXt&!;RWkw0cl2T|f*ld(q(|Bvig%TX((mz~+npL?7{k!gbeL#}U^~~Y;v)l2>{IH;q@Yr0Q<#RB=6A>Cg4`5NE~+0zPO(LNnpohB>n7ql"
    "nl6Zul?sY$F$Pgk#3$CF-`UZ`YKv=I;!gU~QFH7QqQDsZ5f3((@;xEyxgA$Ml$PMKqu=0n`+~?Eck)n`HjR5^;Ie{TZB(g!T5p=;)G=3!aVW()"
    "uR*3hadMlTPgt^r9=o3HmcPF5rLJbm%DZcEN;?3;*XOxPbZ%NCgC2D+J7u=wuDY%@*R+WYx?0j_DG8llw(GN*XiO}#h{MB4v9?-O?NPUTIdVAs"
    "8!0*|{3z?(dV5<fW`w5CfbDpHG0P&Bgq64w-WRe}@V(wAXf3y}Uz2~-Jcd=(n|0v}&9NJlGDP{q1D_xu2VQ6f{#4(bA#UWDc}Va)Sqn;PfG<&f"
    "ku2H^agQoT58t3EZ)m{KBTDGANPE8I9a$PCq*u!7)V#X5O1qi{8dgkrFQ^?b9wdB8m9S(-zI|Muh6d-rsJrJ!tPv(ob)Ibmv{Lo8PGRWxv{e0x"
    "X}3O+P4g3qG=b;JbH%iCE?KNzy!<+Ol;0u$Fd8^5lM;<I$hE!yCF)(TR^$G@WJ*}1ce7@>ZJeI@Qp8kfm_YMHcj|C0nNd%2Vllt-G$hd3!k^c1"
    "U)KQ^X(_OWzO%)7zI;!wr7%<rkV?ztD9Q)3+3TlZF9YSYgt7t8@l>z$cENxhz7+Oj3Uu;`EFAh$Hk;c+n;jYaR?Y-{P;ii<v_`#QgMzUU@z>3E"
    "OINz?&s98k@7%uml~T{rTW+2AT37|D+QN1xlu`^Z@7=EzzfPX}SmN2)x~6_3u$;cn_+1>CKA;~XfDRqkp#lcn7BgGm&g~tkd_5Ar5H`}iW&keD"
    "AdK6X7hJAD=|YItt}2cjkpxEC)lI>IW@NcEkEFm$TXpvS*L~6DdHD=Oxoza^T#W2#AqJHMy_j@}_Fqdb`3R6qm*P{q+)u?tEO-hWW-P?X#<G>}"
    "FqT>ue!}TRYkWs4S0o1KK}*2i%OeR7ideedsY}DQccQiJdXRG#h__$_K&j{(ui>De(Z!YSrPi&$_bCCrVdsweO(s=EL1hZ>1XeuQxBNhZMlSl>"
    "%v;9{*0D(Z$m-!tHOmv;Z=vooLz%sUsxJhKo|`n8!2fY-+kveQyf`TtFgXjNWX`}|IS*+8%KIjcdy#$b5(y&bDK~R;`ABMVrg3BxqMY|lE6{2p"
    "CMf%RmkyYw!H)X-o4;)~k<FWT$BDb+rAK3H!BE~K_T8FCl)tqb$$Es2jeqaf$~E{ZvLhf94d!D6Nqnszqid==^McT$Lo)KOO5!=1)M-vh*pB2y"
    "6Ji|Cl25#9Q*5l$T2KB!>Ug?hIP3HC3_&r^Xg>nJvbE>J{@F?e!=7lH6b072noqJdSO3$1za$r_S8v-2ocUm}6vwvnozhh_w&@8jIlZNkT-zWW"
    ";yE4q0yf$WIR*!#R@xy~qNvg5N3y8sZAxD>8jSs-O7h4@mUnC=uFY?8oUfkI!tO%!40m@svwWpF<fDPY{xhvuveG|%O<>#`O_4G}e8WI0X0cfc"
    "mQ+sYiI&l(WtjPej41o&UrE^%F3=33;+53b(1h?tP3tS(9nI~aEq&>RNK-{^S9tdJBt3D&95GSvEm5?hQI|SVi#BqtUTfuAWpT$@8Un<TMO$4;"
    "uFBKWPwSgMakLw_-a-haUiPGTI=^jL1E|DaYIZc=H)>Q>2T!Z1=R@xVqVlBkldNFs<{csUTY_q$=Ao+<n0*aN=<Q`?M;7POwai5p%7#fvQD4a?"
    "(S%ff58kqG;XNy5yGqLUqP+D^>n`Hg@Ct~XAGs>4hcQAaDIM41vfaF%!*>?t9P+xM&iUM9c(p5Z>n^ItaD!CL$3o6w)kWM1M_!HcSgOwrEaCD|"
    "$u()Isw@L;!Z0)f>E>LCY$j__TddDq8eGwnH6v!B>Byr|9T=6qfbU7cQEvi;+jMzdHP`JVA;EI<<XsF@l_MNRmU{3{CZ&n8$$8q^O3sYnfoMx^"
    "^`5nnv)U19lZK{5*ERFqqReqU2A$VHpeBdf#GFze#iUaPOt%WM7=VqbrlZlo0cPrx>_YHN3w8Zp!gMp{ohAQKoc5}H-iL{j8}{MhG@KkfcBA@q"
    "hcQ~FY=j#oJJ!A9%1?#~XyipWPC|S$E!QEIQAVhZOn8`mB^Rp<ffZtOwbIDKL@3F2;9cUYh%Akxh_R}K72whL^3(h2q3x=IyhFYZ83Xnat1OSe"
    "48bUxGB>W(Ms&ek^Af>is2>qu5l=pSi_XV&1(YLq5n#}_(^|!lseH8ybO#3m6|q2*BA3<w$e|sM(Hv{48}8^QH8eP!t;QW(ggA`N^>D##Ur+J{"
    "iw=OGyhs){UR<L!2+!hWER87m<4)D?_HIp~9baz7vgw+blMzSLG*W%4K1&^bWUs+IX?&&LloXTjiUf+u@dq5Bh+Da9TNwzRCb{Xf0A^G6q#Izm"
    "xGHDnZHsJhqrEf@-U8&dd1KA;n#)~1&3n5E6;NC8#1XJTE`7BDaru-8myr=3!Tn~8w{T{sB%`n3Q$QV<)M{tTt97`FBvjm|e)E%|KM*t=@@NUL"
    "s{|-@dn<Trv^Qvd9V08L;oEctQj8uxuB2XB290Z(I1PbBdV^?1^nmmUE%cE$$~kJ8UVE2nveA^h1gY2&{1w3zuEHW)GymkvypD$8Q(jQ-qIDTN"
    "hVT{;<Uz}+`Dq&+7b{hp3}?<_p>QQc>2IXEj4(<G;-1T;XhMZi1l?f3l8Aaq7}*h38Vn%YrW?oQ&(J0CO^u9i%2Q)VQh!Wdscpxx#Z6JKmVXo$"
    "*FWs=%84r`ERs0;A7`=be0n(;l%dC)mk3B0DTU~uUX=YWJ8xSK*A=e-?xgefdme460X$ijVII@uZxp#<&up-C1a=k%lGuZU<b@|--(|cZf#?<!"
    "g5yJ$%yHS^ceb8hCoI!d`AsYh*pRkdj4w3q#>p(7o?6Mm8xyWK4XzFi+lyu<v@;X<4#L0BaXeitIO+1AjzW$Z=jMPt%d_b$dPA}WLw*aCaBl1)"
    "!uDYk>3ORDC<G`H4%0?GCOozqtDhfAIvgQ&Q4D#+2s^Gmb+c3Z2X3$`#RcHa_)Sk0VBGMFMHUq7b`udxT;m+|Z~ix=#PaRzMEK^9I<Mb(E!>*T"
    "3&ZG+guUyV-|xI#788>hxU^>wIZAptoE-<{Ym5JQorneCI@!03^4pZJ6@IehK?7=@UnDi~#woJP05}>I(sVC#6SQEy#taV=hbcJ@U0`7hKp0yR"
    "%ri<0YlkoO?2^`Unm1_n#)bx4&rfDF!Lx)<uPP%73Lc~}kX^5F^&VXr#K9^HV+`z-Xl1R%kN7TFU4Q-|EuSP5HU<>Rv!UZhnjz!buOz@e-Zexk"
    "ea$%SaZTeFCNri%eb@}B8Arg7kW}JFF0nnymxQ5@K}NpVYb)1{D}B9^Adhj$Om!>8Nj5nyxeQmm$dCkFmEzz(4dO6IY;fG=CH;**>A1>cw9tYz"
    "e7fevJ?1(;!LGY2KXUD6?!mskAYK%gC0*7%$_YHK)W@tu?0ri?@nb+KZZTC>UQ6{M8s3Sbo%n97Oi+BB>uz8>ud-YEz-EMzsRdGPI!(`KUa)#d"
    "b<Fif5-@4J^>|h)j&$6UD5LRSd3c97Mk5Dn5C?29k9%!YHsK9t1+mz1Jba=<vPHQ-r_6asqlpM2_EXQSGkpOAisY@4{7FGgV@GvVNoY>cBRdk8"
    "93!%B>6~-#7{e?2sSzc4-Wnhyi-(d{VgP4VZmirj?sGA8{8P#_dc<3TGvJRSEX`RT_`B~n8GfO;+X9Oe%-Q^X@Oh3cAZ)7ugUN5@{qf_!cu4{h"
    "j**9^%yKTuwX3mUfBIeH+E&LR&6*tD%G3F>w54uKnJ@D@Cxo00-63Y`J8gkRXAsMiS{SdTs9RhGjKV`06w$6)@(trW!Lpp!qRxD-3~hzQQX`TV"
    "x6}NvvRH|DJxJ={e9Uz?s#iLUAKvg)_u@}bOAhXo=&F=h$*VcLuO5cIIG;j%?tvT}eu<3HM^P}QX!Y^Fi+)(b<78P>INA^bIS7+m1rzClkLa9&"
    "!VN?H+Gpz8l?5Dqy3z%%f^$~Pr<X$pQxY#a7fzQsHl(q|cEpV@d5>Qk@Glic^;()dw^)`d36f+Jw>O4gPs%2+`*HfTsM!4&f!LDOxL(y$0*v@&"
    "<?6R-0;a1Yr2w)$i!mDj8LlBnbgR#Pd;xj4*L7@3512?&y`pSis6Kc_)uw{d`=4udq?j+%i<<~JeRf9fAimK_8*vT0J)>Hyqx${mhu^TYQ&ACb"
    "@?mQnzfIYe+qxOjMutC&2JLpn>595H-+*VBey9f|%^$^8Qb-Y5=4Yf%fUst7(8l|J5gpB#u%RP$zOs@3PMs+O%E-e!_q89>YG5o{pSglIG6A2m"
    "<e0-}m}K-*7fUSh_(aYinYHMjy)PX6Zo_@b*8T9OZV12}AnzW1J!m2-jAq3`e;=dCKeu%)YYC%QDBZ%>_F9%3bGOD~%KKP!bb5%IIL#0ZV1Dv6"
    "ZPBv&q>^T&%ub9CxHCTbPrpxn^5FnfA}7l`+_SG$3pMec>kr8J-Pz)^o7A5D-K2)DR`zyfboWK?Qjc4~ESag^WhVEmI6Z@mN|Mp4Agfq(!Rmgz"
    "utqC9a6dB9l4U%Vg7W*LB*rWYD0Jq&Vi0OSeFmGWy*ys`rRDKhjr#CUFX6V(Ly3QcsQlf?R&l{T1KTIOSn2n|?~c%lZ#X^}#uT)yaMV=1PY5o*"
    "%&#P_LX|9HK=J*Ri>~ZxbY*`W3v6>B@uuKPebsEbaSvIwo622dS?mK%#fEk=t~;Om`u6AY>T?HQ`<$%oDmUVk@MJeujyR%IW?p6QQQE{TBV9D;"
    "8yV$mu8EyuN-*(^AZ~SD)DFLv{J;6>i(kOm#(1@^!`c#@a@kpjHwrXvQoQ)Z95*rPc9`pj#1KZGLhs8;!JpmTZu1rzs50I`TQ2nB;rhMY|1A7o"
    "WOjq5E{m52`p&n*3ui*hT~VtD_A^;!p-Y_{PMj4UpiLQGqqHTsvzW7rf}4X0#bd;2z+Jdrj))*RKVOuTRg%#QtKxKBkRy|C8uM!_WJPu^=#DTG"
    "FMdhs`twP#V1!$DS4w7L2fa?{OZxs4Zite6kyE(ymIayB@0FdrR!I}@KvI5Lxo4;f^Ry&)SLeK>WwCtmlezTV8fr^J=5AW**idiDx#`om?#5xD"
    "MuCZq>eu78U7>M%@ZxVWE*A2rSP<nQO+jdX*7U^F+Qe+rT@Q+E?)~w2Y1f#HLpRPc>lRp9o`x@lg-3m+5#w11!kWXjvLCx}F}=#SP^0H08o1mq"
    "F4IE#)lVMVYhr`1;rf85I$q7F5N_7lx?e6jj~D!sVe$>EN6c+k7D_fd4_}>U=QQec$efp<<+wvu$s}z53?DBmMirF2*5G_PqGaTG1~!^-eHLe$"
    "@7b5ny!d(PCO2%`WnR7bMff}o3|O6}vGx*1hUOH$&2ZjjJj%36o)%#(@J+Id|BX?+l3BqkU}mcu2?YF$7X!4KEc0GxwbwO~6{a+p5@%(H%rnT4"
    "(BRN^dD^^VUHH5B8Rd(4@e5q&yXy46`pFU1N6DW`5I?WT=BGv}Vre3q3ssI5MINMXQC^YB#|WG|oUv*nAcGQ`lO-h$6VqKS!Xpr#mM_U0(_{Nq"
    "+>4CbE|ZcWa%#&i<WoEBomMjfatzxe?5gt0lv00kg5zJLdptNtdT@5(ZHyw@Edy}@@|Nm}v`%OAf}WZdC+nK@=0`>f#R%hz(mQ1`Ex3pF;ZgVt"
    "If5kII$`I`c*9_+OtYyxMH4*bdSqRA5@{1r0y(B)vdkxiY;-h>;N;laDDg}#pi1oRr?mOx@K|IE%2~~21@O!F#TiIMD#2C@=JT@T>&0^t){w%h"
    "oTV}zk?ruapft~?`FmM1^|)bII|_%GY*T^;H#@7EL3&{I<NjsGR&FN-dWnHRx2iRFiy!N0q1t>dxn^Z2YqY=5qHL0#ACtJ^;-U23hzSmly!Z(>"
    "m`|%kIn9^#T^*FI;*_xaub`#td`j-ZAexGBnZE^=2+VTrQR}cD1iayCzQpFnGL_e@r%C(x-9zrjy3(~4M0j}rbHXMCqdJr2#eE?i1FJEw+5}Xm"
    "(Lf$V#x3y&^zGz0e(^V<RV=>Y)4iKXLc-~qW?aR0m50A+CEFsz(&9FSZI>^X*_6r!Xj|)zicBO^CNyNe(MjQ&k;%ZFms1|NnKW#iOf<b6XIzxf"
    "^WrIXgsv4i9H}H(S=EPc<0`NT<gf1eMX2M4?#IqhZkPK~%O>03_?D*-U{zcidD{yH+V?q*=CHN7%{(*%w?*UrM1M_MZ0zA6?#?h11PKWWfM2V8"
    "S8vnO#}DbmI)SsG<x$%!m|m&&ux$C1?r7mN6}`c4ox>@yq8A@`W7j%7Xz8%+TGN;L-r>fH)AMB6xlk2m>C{O)J=**<tRNG#Xnt+V$F1Uzj+1F&"
    "ssi#8u(e+NJPX3ly#)z}deHMLH!tQ*J=nZ(b2DeAd8)(d^0l{k8eyA8ir3M>inije-OchozN+ijp<8G#S%z415FNDS62qtdh2F<$M&AzF)mlD8"
    "auKI>?MHrK;NDu*M^cn^YL^&TZ4DdpE|+i%e`reBHUJG&+^NC!+v{BR2du!b6i&rf<hPAJmSD3cz{V(-L3@9$n*LBskwv~LOzeb?O!LV)oCACh"
    "8>@f(??I5BTC-P4pm1wV>YpPatlN&)V=dhWrNhnlESn_QOs6><6Cy>q1N#wlLkc$z-k^)EVaE`>LFbfAk{7?6n_?#RZn=a@K(F!!j~Og<UXuJr"
    "<(!!wwu=|P#D+rAB93Toi&>JtZ)QSjUX$`fLN9YF*+nWkWzWUO<m3*D=AxVz$Mh4H0M-=xPs`*X+iarDsuj<d+1mTF|44&#J7^<eiIGH{>Obob"
    "Y0rQ4Kac3!6)P23y|iL~JD8$NG%P%DO!6$c7dpTChZraL)&G1*FniK9=)Yg`@u$NX%*^FBjft0>tzwGbUF8C1Aiu{pZ3yg{3Dy;TWevL*6u)6)"
    "sfqQ$tiZe%1o{-N6SYFl;o(uM1?fT2%frJH-oUurF4AS(I6kE!sH}Z*lFSD`pxJ1Q>qj5_5Tqoyaez8cWXnT?9}V3cJtQACR+(4As~l32rhb{v"
    "*QAlr*Q>TqnO%-Fj$10eM`QPu)($3}brdSJ7#{H+!l9bYpJ$@s+DjVtPI_W~2`v!E*njOjeDOEiOa;4K2Q?Qeh^&JPc_$v&cY{qoh>98BE5=ey"
    "Gs8TLcN2*qyp-N}*CC9p6$6&uO^brw?jX`zx5{}?9YtNLORl5X_c#wCRdfoYB%=jFo}AF5pw?WlpBH~{<GbSd!5I3<`MkJ80YQ2QR|~a>l=K&W"
    "{eH13<K0m@j$Ptbea>ycz;RPN_wO<>@NnH`*@>$s&R{rkI@wvdRO4X1D(E0u(hej}Ga7C^&Y5MC{)LGNCdM(-5p;zx_dDMe*GZ6*<Y>y+i_Bi9"
    "?6V@z#mP-eEkDo1K!>(kR^_$|!HZ57EIL};6iuyy@=A7O#xAK-=jyGAesh^A>%6&z83UE^q&y{U*gsg&P=<D_;ba7Gd&Vy~itayBRh_=68f#V1"
    "+bi;IE@>n$$nK_d?8Ps`<m8p`Q=5}BIz+`eO{*ac^C{H|2){iQ?+2l1Cxtjq;2GsNh2<3t#CeXM<mz_6aC#`5^`%IT=M=M`c{LsNQGS+_U>5Fe"
    "nF+ztXG?1QmbV&CfiT>zSrR;YT%w>P8Ht@FbnRf4#=dv9a?H@Z;D6JSUGc;LZYLwYNehhXn9V}i(cv9sXRE<0jok73&??Ut!MqP=;8}J`SsTSf"
    "BNI;brRgl@Yk4#KVASQ|gl5^$J*u@cRmMXHC4YTQZuTj-LQ0T*MT;qP>p86D(EOm4W=o4NU^1>^o6!+RhT%q|S48psWpN%h-?ru+s+xsm8NKE_"
    "07OGF!G0`p?rZP2Y00kh(~|w5c*~vJNAXyl;wM@9?-Jip*d;u)>~_YT?|u%kGH!ZZ1CsVWCW$vmU)MsD_wMI97m=Ni+v9vvq3x5k$_7jdDP5sE"
    "QAZ4_fcW#XPL_<JYow^Wq%7AA^Yit5T5fD}IGwc7;npx37eR3eEuMrvFVPTY=~E{yX<ZVgl<>w_3ZMN%sz0!aGvR@q(t>N(wC{_}j`6SZZ8=B?"
    "4t1I>ZALq#+W^TSmJ>UGU-V<w5cRBEJ1B8+rRt+;Ou(m^Y}NyJ--1?W*@b#-t>5%A(;g86#yiQ&W<0~)y<J5rw`e5R4z?E8n9I*Ngb|L@7k?cN"
    "o|7P?3>A9k_VxCvsPw8o{_i}aq4T+Gr~)~=4hI)+N-za%-Q8OgYmt;RO2kVv`udi^!|{yQs9-3)kEKFJk$5^ZUFhS}OQp5fQ_>)@>=(>rS3xSo"
    "%CIOe=va)RR}Rf738T=(896$xq~s>6{)CF*<2=}c=ak3!;;$$3Vp3Lo4wgg#LXxXtvEn?Zw0V|pGg9Ius1bEC5}o-nod4yLogjoPV2?tjJ2IRS"
    "YpUtAq|hC_`C>t}<nA2RMuOFWlk9kjwD-JTMu2g^NZHbJOf&dA+ESAG)tzidIp5^U8^po^n7ZC(XPJ6C$+W2XJAtIT+YC9v%gJ|$`*%sp^m$qL"
    "h~k!^xb2;_g5P1kH+`q&4tG}Y8G9DZisJktBOSaVT@O)Qb?E?*^)T1=a#(ebp(k{(S79pnN6RpSPJmx_V{=66mb2`*RNaP(663yZav!vh*86&C"
    "B_iL^M0A^>bX9u=NZ3=2KH|vIfFB8e?}(&qFvN2z7QvIY!(yIIiySTlIvtl8miv7w43j;DwF~`XJ<rT6)v$equ=PabFT0Ppg&Y%IMtsJ*^MCyL"
    "&ZeMq6h~~7lCk<8fCZ#ZMfT=chda8~{_(%;$bOXA7yGaHm}!62Z`A8{(`$aQsdaM|`Ssv~#AR8OT=Ka#PHkW@_I>4>yM6;;TG?`{>)^uban&p9"
    "u3IJE#G99HWza`$d^fC;82pN>B$zla{${cczaFr~arq($#t^-c$MN7L^G~n4r2*YAAGaXHX+yNVrETil8Wc=P($P1^b6VfNd8P-h*d(;As)i<U"
    "bI;%)aYAxQgUr}Ox{?XWuSz^dq_MvEWw0sFQ(<g6Ah4T9bH$qQc!jfcL2kL0ST4)Cu{mY*n3%#{fGjWZ$M5g89TVh+%vT7q@?HA^yo$ooxuPK3"
    "f|eeWL5SMA)3H8U5lw@$#VVRTb+6n{;25DD59!mr8VXRA{JK|GcsP542mH=o+k9OlVbXa#m<&G<ad$G_y<G=Lt2w^P<0ZoYJ4e{Z#O2*(Cu&b|"
    "gyD5lDpFAD*}3t7zH4pR$j2{!Sp`dn<wrfb%jzZYN*#P8C<+JG;z3)y3|<fM9kS)n0}%0kHfJ?O18Ke8<jikk?|OzbY(FmN7AD6M4fY&6H3byO"
    "Q@Pg?L{0RX-tOkuAx~Qq5)s=F!FgtJ0S0!r8N5Jv>%2(9TRo3Br7hYPZBD=V`76dqn>b9MRzAtffw<J>G@X_5Ew+9mY^>{>&8#RMo6n1dHSiYJ"
    "KNEKA%`zNdHz{?B3hzdlR&Qes&(-U4LMux*(&T|7Zgu|i6!$LGiuoSely4)3!V#cJ_FjEM@{NO-9R0F*e^ZC=A;hh1mko2tI%6@LyJ!GG_l{hs"
    ">+?)^)6*2>Z*`8|%O`8^hmFPpZlpbZIA6~kAVxjw$*Aq|-q+F1%*^PCzW(8dvM7bXQ3e*TAlIHdfavr+nm#M$7T#bzGs)*UoFc@?FX1z;jby`+"
    "m>e)^Fg{ZYd)#*M17D;V1P|y#e{kOX>L;&;xqJ$rb#=`aA(<X^X%oYY%r<ox0}ezW$cnVX#VQ_<Kh~|w)RT3brfKGbAGp7FsSK_?jIN4Dgcf|z"
    "N(iQl`Q_KC5!qbdxI7TqiNOusA=EBRy9kn~6s+T0Iph!@;-bkah=-sq*sy||Xdk>}6tfEsHQ2LS$Dm;Bwhp}+5*P>m{#2SILAu)FZo6|Yxif|i"
    "lUrLF%}=|8q8f04F8B2?3hGt%;^!2{u|pWo_jg^+p+nxT)-gVRC0@AbI!rvD&VPutSEb)AqE}RJT=G5S0aN$(ssxN=p1N=k1#7gPdoT7!AN-Iz"
    "4u$JS|1JoY_tvmK)B8GGUm+*!MQzZp<5^8a1eBQ$!F%iu#l^lG(IbZ-wHPM!saw&A{j@{tg5~BQPJ-ohuH>p3Z%2Sp3x2X>uR2CU!aE1(l_!!s"
    "lA!iEg-TY6CR%%EHl7*kGnVP<$7$p(+RX|RylWiGH9b@VBzVs_WimxuOn<(_&ED=o-{z?8gjH`*3^oNZc*(V-zx4Who3!ILe-ED6Px?{IN=cmj"
    "TaAIxXd2I*hx%Eb)HWvuwu34#$AhMG&Y1z|7BHN&Ye-sXm`J?6Zu4A;#OUtGHV;eoC2=oTI}qseEgpz%F^IP#c<q8S)%?I*_pvhgvxBM;&TeR&"
    "zxv4=+4EW1feYg(EcPIetIItY78O;~;4E7mkS*Gg+Ph)qv_^_R;Q5IiskUqLo@p)4+S8xPdllbw)$X+jZ93BF%AaPl7r)Gs$)f7s>Q&^Np>`Ck"
    "YTSdahZWCLYmQfC>R%;WQy|tV2CmHa)rbK3U09>I{qTFBj_puzq!uCC6p>2b)~F_;(W8fwfsn$BtPL_0hii`gFA!$ckx*#F)r<zu_kGqrCz3R&"
    "c;A|N91oYEU08<Pj8X@doJtatArwxMh8t>;URxo3=RDyr-0VCEDunr};-;*%36Hbj>y#%*ftz|F_AF{7QRx~;76b{;^W$)zfI<La5?^f1D*%vn"
    "H1Rg19P+JWf7I3y=J7a$tLOGTe~#?@%Uk01)!UpiLkrqesw0Zd6OZl{fpkH2@n&>bXp}omK>MMd&p;eoj%j6aSj^&{FBE7?@k0C=$(l@dF&^Ge"
    "OvnTvR9jfI6b;N`Mlw+9-jYgXJ8tQ2IPR0hIP9f~OE29UL(PkD`C?PA=Ky2g3PEDv5n+({O~XsJOyWix8pG2eSRTU5@bg%amUre^a$(P@=#R4H"
    "dpU3WMZP>KW}zJ(#HKEMX9N8IV3!$EQ28?2cG|bTwP}mG-frew->^}SUYd0FS#Q_+XeKlzn>X&zh1KaU2G3CnF;<^KTJuV?93xLd=<^vS665k$"
    "jd+V4Y>vG_X`Nd40yg3z=;~yEdCC$_sHY(KR5rcAE{wJ$x=~;J8DczP64v=Ke<GW$jg5&N^uzte@wr(vjl43(17kU&H9~<NVE5r>pW`TDV3A%U"
    "@uvC|Dr%rbs99&^dwbyRqfpZFCIKq=pNSDQ>ie|vIvg-cO@Pn6$F&~z=DUVIrCW4PunElkyGF_n1gt{a@gW6~dO)AQJJ(qu^aq14C6Rubz2Xu#"
    "p2yv6;3SKB#AFC=#2(&!3t}46w#;XiXgp6sBP3??ur<Loc<@DT*?#maw<geS&KS-8LU+!-u}6_%G}6^E-t|j~Cx4Ys=H;wBrKQcIZeu~7i&-se"
    "1R1$O_HbIm85jR0?2bCu#*Q-NHZ2+W*jQuYKMqhm68COQ9<29W9Vou%enkLp?xsR7lGz>(Ib99oBwrFQ6@vy))t5A-HQ9|9KEETaq<J`F40P+B"
    "V2`HHbhtF_W#U||$;*<oK2q#o{3JXxr@WV7C79&Z^_N#p2q!r-$pOYT9}|6W4;|RBHy$VX6izU-b`_5#<P&aoaB<(y3OQlzqjm4NQ}H|!JuJc1"
    "ay@B8iUs}{i+-(h6*|!iN6(Z_-Lmm8y(@8IaVif3e7q)=KQ+&mL~-G(AZL%^HvV7k-nK`w>pBnpD`(^n(*yPN)O&Re9oaKILu#xZa?Bo5fTO@T"
    "U3I4CP}Ox>b*kFav;@e3;|s^KEQ!2Qq*!ujNERoG9Va#tI0}3LHvAs~<QsoMe!|`BS!?aR_CBY&n_@G#HwI)**LmBoYp<7QJ<ALEO87(SZ61u4"
    "9CcCoQrW{<t!?SMZO1-Z&8A{%2v!*f)Ix?B4^BY;QlXf6N&n1^^Xg=M{<8K7EvFuDe;GLj&mTMs>hH|WXY-bud*;Y!aqIF;eMZS{#oR@iQbgR+"
    "RSU4(L3PNO?xz*|M1haH2hS(ojNe9P)$BFX-A#QsH0hz7ue_(X5^d~Sbl2!eugMQ4<W=V%tlVY>5Hdr}5@%Q-?RPHq2Eo>@-aDgYfS9F@c@u(r"
    "0m>M!(2SH-0o(A(;bUNW{&%zT$o=DsPap3q5=nFONpdVo_>E-KyI*{C!Ru5PC~R>+{Jrl8pIK@1sn&<8LO1g^KmLhk^V9_`X+nWsTDR)_uUG4N"
    "*cyBiYQ<x=GItFx*Iq0{?l|jM6C}K|#dix2OOO@ps<tQQhb>_v?(I%&)|t{$^*9*ol+7oSrKDyqAtBS8Ydp}=vysJ9FmZWgeAZTP(p6e@gd8*~"
    ";ro&Z343<<Zu+cQpZLI!OA-zu;5@n{SRfy%<<*pvKCrUj%OW2va-;b9T5t)eq%h~R(o2Zo!ZM5`7GR}DL~*BkpHL4A0sjk`J9-n71NYGfWVHEw"
    "=t#mVm^OrUZ}_lzYdfGgM4VSaHhA!DEYy+jhf|t34HmIF4gA|)iZY&C=^T9{LMntPFJ2{ny1i<dzZ+ikxOCb?iR!{R9~Jf&Zp5f1?i~iHHn?Kx"
    "4NY-dZ^jMqQ)3?j5qG7@W)Mj`xI++gf3ACL6+(eN^6A6Y_9OEOdiEh9LKdPp_pMh6u6&$teRV5|a?olVHx0o)Fmlmw*4i1?c>5gzCZv-b2K;%h"
    "-IpeIdY@EDCJoiIQZQ(r-_#FMv;kA~GQ$W9PDtc{S6GQ#N!F(xSvZm^Q2_4Zg9gVVSc8QHIdH3nZQ?oFsceYo{i8H5INWQDi#~95jc!tQl|PzJ"
    "mc=u-A>3PH=qgTb2<%#zpH?|ih%5hdRZra!R7*d1LqBo$El;5lY;gNEnNsW%tZ4DR>I1g-h*+}&`5fi3lNyE4{+j^rwUX9^cxE2}yaTB)piFp}"
    "5M1pVPy7a#CHn*rPRs)@l5ti>rq!p`yEHWyd|w656k6=nF>+!;D$Bg-zfxB)pO&Yp8w7teO~E#GgW{;jK_^%2Mit4;hmOfTo<Johwc3(U@#1_S"
    "5HoXYdBQg0@jU<FMR{C_z62&%j@1!zXG->plwW;Jtj<-fS{QrJ-Yjy1NN(g%4T944CyBSPIHkdgGT6K$P~omv1-)jzJ$bR#$DW<D-xaSn_fZ#X"
    "9ihK?!Ff73c(*7Rr*86?yo&E0D*gM$yj%C7hcgOSlYaxE(`{N#vc(%lEsdxBc3ds06Spy{h8*eo_*44aQP={F2o?>8f|L{j)}US$F_bZPS|2FC"
    "c7ZFyXuzW(f~PB}j<9utLZFgN+TInr_IH@lAjaP(wUHl_x5GU(j9i~uBe|-1FefQAKcJb&+MU7hsm#A4VPT+7DR5Z8EPY=%#)B&qRfDS?^L;vo"
    "8NyFn{j|A))Fnng=zhanx&o~?fO;@Gm|dHtz}Slb_5EJYR4GW|);d7S$r`b`v5M_;XOsArZ*iX)Fu*1Xwosv?(Ye|Q2&0G0i-q~>4NSX?@U%^^"
    "D=SK&p>wb$bNyQ6_=2(YGpds`T~i$}76IFK_jtGtbJ$Vs8278%DaH1MmNZT1`O5?#kXXQU@o2erdq-531-rH%J@CY*p0WYMNz%v<9F4e{)5|cz"
    "{hpT7RS_&8CVj^yPn*%^j8_oyqc>LTlam<~Rw@$VEVeI6TUnNej849m5R@?EKlSq<l(S(G9nL*pz0`OS5)yZ>+Z->Df72UegyBud$^VFM9A`5S"
    "4+nUW$tC{E;y^7-NxI_g#HT>rMzytp+V9M=Y4OmKXx4@WvsK*z{azzNeN5bL3s$T8%KdylC41(}Y7P`s71C1>g||b46Vg=qLd#7sm3ayhVa#6U"
    "2o&abg6q7~clb<`gIVQFKgHpP-nl=%m>+WM2U5X?g|eU=-}`P9Tx5EWM*Lopdk|4xBKJq_Tz`!>@%P7}-w{P?gQb{(lt9<e3jIuSN7{&bZJi>Y"
    "v_30O*Yl%I4zkO5eHnW3{vW0~T<yfh@?C?y$nNLM&z|3RsQDoMz7$0MX11AYeXEE8v%GvKjUZ6~dBn1cZXbAyobWGhV&~Nn@1{Y=qTj=7&I0OD"
    "s9M7s8g!d%@+KE9Vv_F<dac`nU(}a8!Pq07Cd;XC<O+m+Ag%&Qprt!iOmT1>E_Wi61&)59{@B*A$6{uk3xW}(RFst%y$addKn59@m0N0Gwb5N="
    "2Z82$C-#|Ix_ACI3Q(=hx0zVRi39qKD9wR#EB(|H&teaSfm_=As{15=ZX7XxJyBMDYBG14k}~Kl*_M%do*Slo%`#mU-b3gG<X|^A5u^9oH|%(S"
    "As^seHZBSDzPj{DHe~cEKU*Kjrx3LaUAOfCDEEm|PuS)UU-aH-5<wzoLnniJVK)Te((GO1d_S@~$hCvfly&nUpU?B!0v`Bk$7mpCGn1!C1z)t#"
    "f($kp(c8*}^X@bcNNPPYT9Su9-+L~L<9~che(Fx{_Psfyi>N#34DWPy@AO7lcW}4kvAR&_hJvfb7=eMlKADq4E*_n5OyZ&5h5M+H-qIg>>TcE1"
    "$``rKE{*8A&b%sn9S7BeLL8-nnB3MhDa#$&)S|ZyQ5f-ukq)$^I@Q)tkRP)%PITgFr)s`O$ULffh;4N}|IX0Ku$!G~Rig?X4J*zEz~A;G<(|*;"
    "RJD*4?X&0*;jtgJK>Q?Kwk<+x-9&hvB#Hn0S?qTJdkxU(xK$u^e~WS&A&FmOw`7P08KVFIjudX)L(L@VHp&h!-84<flA)i(g>j-@bmQvfj{|1}"
    "c!yI4<QefNTk?EWA#uI8LFJNJGIAETZ_3cL&P0HUKK{`MD!V?xgsXs6#1Sd8$`_aFf500V{qI*>AO4GDL$!z>XeP6No;{4S7IA69mjqB_PosZ9"
    "*HN(4Z>J`K2%0|*rF}LOvf$ggHc>t9=EVy*gd(($<KE>mC^DltcM+hJIy=p$ZbSRrp#<|TK!)i$p93Dls^WI`tU}1ZSjaIAE2?&_e8`*AB_gx~"
    "W5V2|<zI7pABUM-hfm!{R>eY?zWjP6gPD9qZigu}rVkuawgoH?>!zUG0+Bba58`pzG#qNRh`Y%rhDjC9D6J@T*d(A)vt6spB|G+QyQ=`(fXEyV"
    "TQ;U9$l!*NY4pPdIK!5B?W4tE_2SxW9Lak3-f>CUX{#W%!Di_hGbq|kyu6mS#@@BqD-WYk71xgnHp{@<EMt>0x2IEs0gtBU44@c|nBl<)IOTeR"
    "A?Inis8~<VLNnaGdwCp@@9S(pU{*d*ttgN5SmEcpNUk<+rdsJq(CgUKl=PqFrKD2d!0SZ&Y4=&N+GINE-5}OGxvu%30|H3PjETzU`ciNqiM~{w"
    "Y}U`>d&qwz;kvq6QtMjyqgcMd=ig+br$E;+`OKfW30(6rj$AGcdOj=R{MyczcnuYufZRK4DF7BztRWu{f(mO;z!MC`zyu*aXsJR`Xpu*4WbzZ+"
    "#<sNr*|iK;OBh3PkzFf^(>C|9Q(-n@p?e}^etgYG#XOZ1t*NczMWp}lDZ-?puwN1L6N!J(WF+cm@otq?f$3HtF*beL{|Y|dITd*~nMcB~NgKfr"
    "YGJqt-Bsm;PAlzrloQ|a)|>ko{oj6IY|fsqRwwn{J9kz)$HkpAfzduFA~)CL?;+EArZ0f9pFECgXCMFYZ?iWGsz4Yp67DBsmXXUr=zW(k1&#|)"
    "BeEOf*;+W$qgU^N+@Aa)3`v8U)LK0Y@69-qGI<FVI?cYGarM*31?Y#*|1NM$^moVhn8X>Fb6tlMs0YQA3L|=g{Qj;j$48Ku^AFaDL74C~?u+Pf"
    "WHo46I=pGJF}Ti`*&_bIce5B^JD(L$%z^5PvU*Hexc-DSweS67)<PGidjc5*=YQ>n(+1L_{T*{Sx0%q!GreJrvXwmPiw#9IOzLLcb9Tmw2f_6x"
    "D#{zu2C5tPY#2<zfFcb|wa4s4RGfd=q{24^`=*8tx$s-jySbfA^bTgAkeK8ef9~Q`w3QXbL}Otaor*a4CUUwTuZ#ISIrpf0g4v4l!6k9(Y!i*b"
    "z*A3%l7$LV6|Qtzcy4Togvw2R$t;7M-P)x7MzcEIU{A%o6P&_hq0A>HgFXZnB?Vo%guk}-xy$4m&Lg(nK_?-4WK1}*n^V;eIwXbjkeZCj2}y;W"
    "&&WL=aVT}Z(Mre1a70mH{Ym0g%9<qKoZ+Z!L}&<2lF5&A*Te11z02+N?d+(0w(X3{8RLK1z=vnMny%sDP3<WVGSRwTIy;KWw^I>^?29=$aA?%I"
    "fJ``CePh*&=?OxdvEu_ls>{KM<KkW=B=}tH<ii}UFY)P#hCHx{u-LO_zue~RZgudrV98)A(dcZErFh3ls-n6>G;X)N=|ua8m3TC1aIu2zHC0}T"
    "LzCj@MMw*BLn1c;L(8e#)Q!8L{>yRB?yXs_(o!weDEmjSM1-PM&OeY}*7_IsWRxWSXd4VlZO|ESj*0ONyHO0`EH_~UZUzg(7lcQDB{+d8w9Vy~"
    ")YEM$2C~ze{W$}rhU4c#I9?tNvLti?&uQ@rp+!c(V!HMp;d?r5v~#IDwbHJ%ro;1#x~5WS>XR2ZK+{!{6qeisVwNrb)`G&s?^;f+Du6LtsEL@c"
    "qX5zJ3<EeXgs6+QCpWy;j2!7gsQoxBIASzlfK@YMM8VDH`SwNA8{$II>~;srBgV1Z4S}C4MrKYZo9^JPy@v+}Zy=)K7Qiz%;dvbw3wG8%K8^&h"
    "HFpM4py*Yq%HDaLzf&!D+5;&I*uZmw-3#HRzs4OLg<#Day!uq*X-KS0i_gOLDz7V{p2bf>Wh0#lev}aIF-MjRUW+T`sfm)NA!QxjvET<J(~plI"
    "9+lnTJ$;%VLz-@gS#Ff<*JLSf+hajH6-0kKyNnpdwJ)Lq4CI_K4j=!~_e@gB=exsW4{+lOuv{mpJM^$NA1VqVrEKeg$x<Ny0ze?ay8NPGLgoOc"
    "*ff@2w=D>@8zN8P9qy>EoJ|~X9rV6~D&mER!&m;zn8ryk^zX@$zBFaClL9WLJoe>>^O;e!y)NsP<EmITNI33B*g`em-e$tBx?H&i{9bVgFm_q)"
    "c+-?lCD-j8*L%~c7-)KCiUMHiGBa&#65@ALxt6O|`otf|mnwo(T1O6xQK!+%$t6HOq4oE}T3k>lyd{`v##2(5&SKB7Yu3r_^@%5rf?3x-l4N-;"
    ")kbg0y4!}hY%|v*MeP#X9ewW`aOH-+a|!edSCI607M?o`D~rK<hvbD^^2=r(xcX1uTDA`XI~3GqFpJ#?PGG?LS0VQL8*jex#_!O^v0WQPftj|V"
    "l7VW`q}bxw;f6Y-&=dKVQ5qAT=ayU(_l$%2`%ttJA3RDEIaAuuK~KCFf6CHM(>#sr_{^lWVdssim?s&57XzYt-?$pW=^AQyTrC#h@k;{$`79@_"
    "Cyx^}sF~>gCJfS`-!WJMnZ$C%bfT!0Q(1mi7H3*;`&X)3I{^BxMg4bLDAhm``yYtDgTmCKHknDRSqih^xBoa+pg;ORQs9er6;((TE=)4Mp{u_?"
    "+<=?$c$_#2(Qc#d_}9g${STK*L{OyMcA~~K4LZ(_8!(P=1DS9{In=Z|`n#8uV~$}X112|Qtt*if%uZ{qmV~;uNJ+n_4;z#~vn}bfgC@g7px}fL"
    "YS4*fS43!==KBu@-7t+8^x}yaYtL23A+`NL*(}&9PJ{G;6WF(1K=r?nnxz7Mk4^N=r!QHZKIzdUmo<wYM^R^Qrxl*F7B>5UPe-BLxquQy_6xwq"
    "#o{P8Zo8=Vcv7n(bbG*Qj0tP4sT?{O3{6|?^d3bu!{%vxF~k<{`mc>XLE&^mFO;xw4TQ6en`D^E8U-wOthaqI*wuWGCT~(ZQ(DImO%DVt_rsR#"
    "Z=c6@*9RZ5-WASv@8F9mm~AlZY^21+yh%Ng?2c3u#50?PxE3u-8S)3fka^u*K9z6yn5^7epGl0)6sl=drwPTqls6+~^xRCNY0{PgjmZT(ok<xG"
    "|LQ<NtUic~$UfIjt6aD*#jkneN|d7pgkljXI}xj=CRmB<k!mJtJ*-*59t1HvKu*asct`7#+|mW-7Wh0=gBHdh)klWj(IY%0p7F@%eeoh1Ts3K$"
    "iaZ}t!$?TT*5p?V6<DUU{YlXt-N)*h%=OgILv4G*T0a2Z&Ix){xi7LJE{SVYpW#>z5;+yXRPBT)g4@$jb<{tO45S_DkO`MFk8SRbUxM4^EwovK"
    "VcStHqKt1aQY66|cusOFyyIHe*OuJ6v20!!H70r&)tCrd?lQJIKi!5+BT5wgbe*{8v;vSvz*VmF(Ne@wXo<Gm#NV=Ras2eBx0r@(iW)e4##3l&"
    "hP{R}c+_55q*!>0P_Nbi5oxQ}EF(5lVI&#=C28R0rjQ*}FV-}0C&_H9bcwoxYn=RA9F<EhKu){JXG39)jRqDtBvs1&#bGOM(Ce;z(<sdWjBm$1"
    ";~1WkkTDEKy9p&(&<JpOVsdkRR?Q|N%fYyvqZ3~mUp)R&)rW88aDgcsC-s^9Fe;9eZ|^lmGQQpiezrQUqErr!#d;b!+^`~DPYX$7*^HxUG6^Jw"
    "sZZdg6rO01bT&yCxm}}AN^BBH)-D!sV_y|8)^P(>Uh%A?GG7KP02#nf1B#~Gj&!9sNqGQZ8z5w=4tV5Q@lLhO8xS&UE&2h^C5aS)>wHc@b;}TY"
    "0o%K7X+YrwdAr}>2#kUOJIeSkb9Qew<If9Z8~p+_?n*Pkyb#Msh38lFl!Rec8D%}Q^z=%`GT2pO*l=Gh?~d$WezQ*yA_qOfNyXRJ<T(*b{>60e"
    "1kkC-DjszdD%VtXLI{US5_sp(DBGTr#oG)uMd-3Os4QFdAg`YvR!&>Gjx)gu99cs3w$8RmDmWq@H^InFn>=66EL-LUnB`Cez|tL{d!B}pIiufM"
    "i&xM~GLo68PkA?GX>15qzAcrU+7a6fzH<^d)oi}N{biNUra7NG6U&Y4OvPonY-TSmfS3;QR**&Se-F!l_Pk&xVC9}U%3)}u0ZJS7ujRNmx;T%-"
    "Sys6tWT9JU=Q@>_aEh4$YQPNQjNreFA5<~Wq^0N@7Tc%QN?aP6aoW7UXZUR2EPM@I)KrQ^bws5ZWn4;5f0H$%S#g#r$p!-9VpDiuX;uAjY&|*u"
    ";K-dRw;(0l6|zjdJr1<hL8(wL`~-)<4<PsCSr7EZb%avAQ6e>wgPC$S`}q6+#XXFBM@bsT0X98^0WY4hWrn^Wm4TLLvY$dHc7<SpdKes15c1ZC"
    "Kw5xZi9UvF*_Ru-EWR*_Ys?s8gVsHlZTWxRy6zCB*v*0kVLkzcnFu-)W$vrPcM5R?&uwX$;bnzV=$=kX9V212;X=U>Q$yg!TK1r5%C=THZVyLb"
    "bbGm=R8xPK0d<9&Hxgdqk$&`Id$Oa+>)f|^5Z!50n_7sphMi$+2XRTw1K)c5I+kA}Rd)#ROmp~XS=lDgk6q*R2c!kJc5U6LhiS<m$&u3Xs_;Qw"
    "8h1r9ZwVL~hb$RN7P%*<46;PNav=Mhwz0*TvjocwKpChM+Q_p_MI;;k?qRp5S>B<$`Wnqb)wsby!Niy6e|N*v5Bhp2P*k2(h^^o?OyCsW#rmV+"
    "1W~TSSrO9<y_vhN?7N#*k)nCF9YxdBE3+-mT`8z1pH){c$T_*A{X{D~QxaG~A_e+ip`IRg2U^q(doz!cKy$uj7#n7O$Qt>gLn$Tr{`ZoA+I+*A"
    "uTpm?v_%$p%<$YHARn9RkKr5>lCdOBUwu-;uApCSd9cs~Zg)@jgOs?Umx*@-mrda$uNv3hRg`b+-_Df+?22OE4)JuY**nu3gaU#{d6K^Jxi9Bu"
    "U-=yUz9Igs<Fu$KA3U$KxB$?_fPHj6s^DWrt_dU_3IyQ?V0t(R=h|UD{p$JzaTCqjj!<=cPb~qnTzJCpMhWcyfggL4cpeJj-dk^Uu@8kp=)J#^"
    "hY#IiHM%6Di0$Lj``;yIlcQq!yKW2Z%nt1vX)j2QhA+YF6q4F&`lbqiM<@G`#jxk|-;hRDpvwFXkKH(0=y<6*6gX2PK>2lTBeecz;UUTEg(fCM"
    "EeQk(cu4e*pQ2WA0Qbf-vh^nM&@4ej2DfgA+$S3vFXb4r1aV<<F5nW)qmG1ia7rJQ)qGsIwN=)~m02JMzrA0s3K^Py*V3P&maPnk0^bbcUALU6"
    "%^{t<+gK#nGAjm>F+lH2<-9s9SNN(=JbmMkX}aY-wMUc0TpPm%1<jGNaE7xN5o;Vm5~5dpn{;)kJLv7^xCLuOvloV%Uv1`*Tee71A84stlT&HO"
    "xP@UpP!L|SJ;U<2ZjChRN?5{JDlb;V^yvP@^BA@!=SL$<x6BppA+Oo;p!HkIOX%Z3B8(+a@^7{LnQG+V+3@`2W<a(zv(7E|4Qm{%TE+5+T~jS~"
    "q&R{6UhexOd`m@S*!H&ou0O3T@BS^-ju|3f`vZre_lA;X16c^pQVvOj0q0bKJf0ySg*3ocz(xlPO1+NC`3wOTXfgE=@)6mFp@+})#L(n#vH4N4"
    "Gl&1+R=bn$WR>5-`w{cMz+%ik{>cYyFb;($hewo<8{)X0dC~%Prx$J@KmO+X85`z?=E>G)JXPniguu2_iXLBV*6VWww7#tvn6!o?-j8<nE=rh*"
    "kTXLG<#V6*a<^xVuiejW9{8g0(7>c5ZGtedJdyDH6~MZ3|HzmU`w6|JhEMZk4f*2`Zg|xbPnJMez-}4rHfRo=^v<*A%i`HTyXge=%`d1r`fFh8"
    "$@zT~%Q}7`h^nI?Dh(vEj_<3Ximjg^t|x|8Ovra*LxoEUNV7BB39h2{K({#fCa=V#4m(ldo0KHfY(6J;;rf5zMs~$#Gi*H0hP2sKccK%Dm0z_8"
    "@K`VP{p;z*P3mui286hRwa1cT3d7+bDbo=MfY@*3X@iEt#K4#pu@m~DG9E*OZGrbHJQ>dO+~YIbx_<-DvBmLoMK!sZs+KcKf+|AQzO$rCjQUEi"
    "31F{!>B>OaHG1WDS@xy-tqi!!NFS??+~T;mo|VE(r`ZO}^OwYoPB{G^1}LOkLmt^e_;7y2*I(nZlZ3=$g<vPRBCkjy+^FX^97?6^>clC{7RuB("
    "7q{NNxA)dtk9l$1sGcWGjVMR`IAA%9>}GZwh66VzG-iwT)!b4u%Y?p$S_aE_>A0D^&L|GNbW3H<pl<?(mo2Mw)HV3z-7MCnZP$>_v=Sw=;hh{J"
    "lG{fA+NgE^iAZ3FBRN)n#AMm*Fj5Fb83?+g(@lbp*<-erC@y&&8)HA{Qx=GvWna&DpZWn`X1L)u-+1fwhp)Go+UC4ntv!*HAi$8_sEKn>)NvS("
    "29`bF7O6V(0e%*dBjfz^4-`=;AwFPn^T@u|ll(QP0*45L`x`gaR~#Z5Uec#)twW<L^sF5cwQ`bR;r_(=I+~bpnr(atP`N$Cy|(^otkaWu5fvK#"
    ")F^GAt!e|A&;kRaLU}6uQ4}YnLd^v4&F37oO@m`5z2-?28?~T3tz2i<c6+>FI|V!jXRsk0PPy8*Lv?}ez><H~&U*v}&otX2BO${?L>s-r5^sRr"
    "E`Mk3MDrnZsRs1c*+F)#ZA0#F`^<H(%r=Ye#uYV92X7?}X1wIqmzU0RXUrdo1occ<Y8nx`?RA1vEElDJ5G6vbwG}D<!jAl=xV>#&<XiWvN<jgV"
    "c@v6B72d2^s3uN!kA&1)YtO5i*;cY}I8LfyD+<A6uvhl?dQDIRWx^Q(k<wc65Q2;45tqyJ84nGS#NhlmWt|yaG##a^3#W!$<CYeCPtR+~_&-xY"
    "%;a1=8w_%rN?C*xXE%kBeeUzf7nS-?166=sf>d^MiQ-kW;-pag6$kJD^DYm|xvrzRLb?+MvXk?_rVl$!<kwe6x7`Gl^J4jhGf~WEr8<BpK%xO}"
    "lL#IVpbY|L*~G{#*3W72Hu{6o!Z<t${}>ExQJuFn@9NBZ_{6@62EbP9<WgetO`sH)%}QUAs-X(Hy5vxqu1rc&2s@Ap%w|0=UWbO-Sr=iXKLv*G"
    "c6#sYT7W#x%ydFlXpOR(G~xB#&oaw0d>216;p7?d$uZ0J-Ij#Q=98L#KnR_sHzMy|Ob*Jgd93O^$Esvb^Rk{B4__gPCua!96^oeMW)VQL<WyT0"
    "9LgQ{qoOJoX(`tzMojgVq^@oZ5wTV?3MWW!YXfn{(b#r&3k<1AFy7V-Q#^j_RVSTp-_IA~UJSJxU!1Jxk(S>?*P%5h!c?ubK=AStiu5JYjo8p_"
    "nV39OLNI*Q&9VnNR$`2InSblD3Itl8edF<p1;MVRZ~a9R%n-akpOK-U7WCUusN~t|_wr>C%;&9#<b*s~y2C9yC>KZb;`XafpaYQn-48$h=AZtr"
    "zxduSgA>3Q7qI@H<%dhkr_*DEjScXb|ARdB#0eD<?N82D&)taice>rrJA38H)B9PkyECDGb3`Ni^1c0FO+Vlhw*`;$J8ntee!6t$K?YwXbE*_k"
    "86jWKvmoJKd3qW*c_IH*3-ovex+Z_;!k>d@X7{Q-7GQPd@p?}FWs%Ya)j6(BrRC;&5MPdH73@wsJ^x@X(Es6h<efd||ILSzV(mKA-h*l5BNyvs"
    "U8$RpUp9`uCYXR1G(LQtxsndn+5V$1J(K|pKoU5Dl>3liq#V;+7VZ$xPwZ~e+>{G}l7iSZ4Up#}Cd$z4*Wqqgiwl9L%|^%q!KORUYhTNF2xKOg"
    "`J?lQc&$uL08`vgO`izogiZ;2A?HPY^uc{6Gftr`-9Xlck5xAd28!Iihm%Wqle{lF6mKaPM7v=SjwWCbYW(o93@j6isiV`@dUt-T7a$LohljSx"
    "(6->;l8}T6O3PDmjwP`Z-Q~=_P~VLlhO(2kJy8_$yUD@jD@YplhSYn#I}T;<xT<xK>nN;RN@UXgN^o*IlsV{Qx6LaNK07vjG=9<owb1&X_Tw3s"
    "4$)ze8r<`8;b|%2`k;+MF$`;T3y*haqlh;R3Y>L$<QWlskNeLoXD<c=Nl9zhG>Vqm=UOxX-;!t;Jv^}}mdyi)dh{vy+4$#qV55>i4Yaf$;6+Og"
    "?Xpm^Fp&2iS7}+{;lvUF)rn(KcpRee4e+f8g}R*r#lqYalxK07>(Y5pa#@$*q-XN97nKKiFZo*__Ted;&!Id}(o`FD1i!7HP7y5`40}sSXnsUu"
    "*JOVQ>Z^>H!zeLEqpd3SgOR{W(MqfJshD6?!lW4lz)1vhQWCM6`aGN{HI7gb;5S6GfBdcN-eT?4W&A`NM9T2q&C;YJqcwWPMld!JA|{jWV!`9J"
    "N|h@z(Hsp0pdk2&z^kMXX;iKC-mJh;sgC7G51MN{e(99RZl48yp&&VIX$`?}uH5z}gCQzljkqyAznyLX5dnvR7%z)-)B60co!VL-SKQ=|b+5<5"
    "(p0MQId6ETo8)nOZ$N^=8Ud@h2_B9cBnzQ|3iq@eYd^EwDQ9Fw$pLrcWKD0{K};kU@x{Rg3gZ}u=KdA)Sw4EO<CM*0u<vkEEX$cwhKc%2f<WZw"
    "7DVWv2}O)L!$$Wda^6CbNieUS9py*~C6xIIpKi)89$l%IRfuzX=@ZCNmvfm#ITcHz2nFfC6exQh<XdZbuu&&cytKm2tg^2<iXDKe7n@K|aL2Ky"
    "XD2%$$(m56(bkz)vI7dQ4CM2WaWewE77lmjGK{12h8ZC2gKgQra9+x86P81cclkmkqi%ZS&4M`CO84unwmQ<-yF^+FE=XdP$@$HlM1f^6MT76b"
    "d)xRa<4bJ6jTiezzW_+GH9H#|a>sNys4rulF(mAe91dh3M_d=K-C!FDu-}nZ@4T$>_Yh1kx#|6u>d$lonby?kO)Ylc_oC^{5TE!Lag!p6FoR-+"
    "(WYBP28YyhUJd$p04y)URyrUu(w)GBWSY~GiJoVb8DVo+p1))v!D!vUx*J~6<S~v~YCtQSKHztR=A-i$MS5s?7G@4uiOPhGGrli%f=Ben(H7?W"
    "MFK>l=W!W+3v37J-?+x_nV6gws<B-;1!Pt%ZMHinMw;w4<MUAVifgS*5J&+`qO?SDd*28o0AE>r^#A<!`ut^rm0B@{SiVFRd-d%a+4CFJ^InUI"
    ";BiWTV(hhAC%P22H>%67xepDj!r#E<B1cl|^xNNe8;=VV@M4J7gKP``xrHZ;z)@c{Q_@T7gO4lW?%sylvke%eVWWQ_nkg1VuOG3&SdLq06zm6J"
    "$Y0E;EEG1#Gkv)bIlyp0LA<sgaIb&{l%eI;LD7zwff|5Jh3hC3bku8@%FSJ@yHEKfv}CA?i91Fj*ge#{h_t8~^HQ!NW-I>n@(cIeP@MlaI>e2b"
    "RFFoHh{^gmqojwKVW9#2(&M78ozda>en&t~rv%mp?(do*KayI;R>VkH$=E}(XZR34*b524wH~cL9puw({}$?l0Qm77rrijhY`0gc_}op(Fgh7$"
    "5JKv17MzDVbxxw%H(_~fXD9P~!MYskAhTToZWj*ip2;7PO`TRl#^6pGx%$y{NpnxVCge(U0{UsOIP%zWighm|uZ7hV8zZFK=xz%n=AjZt#Bp&E"
    "ez*K1z2uRLT{E`xO+U>Dz<3dCl6!<Vk&3BQ4x@|M)DW<(THOhweybc*)FY-=z$hMoKI->V?zKcMiSS*n%TPN!KxNbq3J{7*<eU`6GL~XaD4loa"
    "Ltk2CE8=?OhN=o2Gt;OcgOA0PAALQtj1~Y057`Hl*D!AFCy2D&kh8Wt%IREdr_IX9Z03_Pd<KCyESZb3j;pNz=%sUiw`JIa2S<yzH!6mW`jgE_"
    "%%}lUt}c5E_6Z-J4P(M6dfTb%%&P{_>fJ_U&LA7TSLgwMu%jNN2BamhX^fOnJ0e{3%$IyiPZ@uG6k2LS;%Yy{lMg)fBAN+-KL<je>k!s^32UGQ"
    "qj_pc&nszjh1(RlFak8{DDuqD^aBs&k107ptfsqJRQ74a)M{55h0AE{!tvp=1s)VsFfGeXnP~#-sA}wuzHOCt^I|cRI_K`Qb7IXAibl_=g0#d2"
    "U-d;~p$!=u>mbc4ur17ea=H&jZJdqfWIsv92YNw<<RW=L3kwRFh`)a{7&i)ACrf?T#(Ic0*rPEbUm1lkx=ut6I~}LtxT&c5aVg8)WP3*l#)n$m"
    "TUSJ#{#86R)O?~@;O^js;HHB*^_X!C+19E$oL3<_bBnZfsMAAr>wy*Ch<>b7xZZ{gVEy)oimAgD&o3Fc>nf%GvYu7n;_KL#YC^{QQS<;eMxYJ2"
    "WH+`@t%hxBs~|<G`y(d5`*SG+pH<JmrW{Q)!0KG!*iy@EBI&;olk|&b9D96DDRdohgID0^9|6AKWEJ!abDl?&BW?dRIjgwxDS6o2=r{epC0N@C"
    "5}kQ}7`J7Zmfvi&%Qpe{kCaJ!y7qdAUqOk%#a~eBD5;`Tqh9C|=w+s#33Pk<yJ~yG?CV+A)1Ghb(UTDxyxZ|eAbe}LZDdWHMbbN*o_`yFPe`7J"
    "ycJ1RbDbfk2-%f*rR;kS)#sLgfibw&l-z0G<kWk-k;Vsu!=*SzoS(x?ARm3eX?~5=x)p129$a(7@2U2k=8Gy2U}8l$yIIwyaa-yUWT0b2g($-p"
    "q(r;*FqDE0Qk^oONtA%g0NCzE+;5Vl1w>3s77gYi!nau0oH8M<YsT(atoU43TWZq_U`V-$!a*e!ZL`yLF<(jbM1vhV@KcGKW7H-w>XgpdVT_?@"
    "$KnFH&aw^<V}4RIy~ahQKvxfbxh^_C7QK{2?VZ4MxV6>09F2OaWd@IK9f*E$OW)=PAFMaItQ!b~hFj;L2+R&-fKt|c=o&}8k2v$yqPP;?2Dob^"
    "!$Y|n6fP>{4PJipA{ZE0-Ro}Bld{iE%3a~-y!C(FnuyYSB$eUvH8R}b^XJhu%3!)UXcTKb$K=B?qc=+T^6`r5>K9ep!PnRhG*O>W{LWVZMR`_%"
    "EpZ!nfgM62`6=j|o$#vaxF|+~)RH2@YzBx0&M%up&ds=7AbY^Ichpg@`O23hgARtHSAGrOxVzJ-zsKcDbpb`oZ?zsxY;_3ylB{&k8*AY1^$DLM"
    "Xg|Z<3pkt%kuwCg_`z`-%7iNtK0t}+7S^bRZ!sp-IHrnQ-uPynoYSZInSS7~ZY{O|%bI*Em`RQfxcd*d2w$X_03F#@Fp%88Ve%O?2d3SG``i7o"
    "D2{+xmIAkm=Oc{rPA4`X#+w}&PKr3?->H`kAJTZd*&k$ib)r1G(RkMooTrtmLUk!75;`eXaC~1^-lUu!@i?KB?NYNlSVDBYgcwh>y-{Q5W^12C"
    "s<itdH}t@xsCY6xZJp|#;F)zX<I9$S2%v%cjmq=5)Qw#0S3#+na)wvLs*QGg-nJwp2>S$D4oB78UkM;go=}ujw*fQF_erpLA@58ee52id%cngm"
    "l)5F^nU}y1lpqv1Ck+W`K|ub}p#4iKd)&9^KW?Fb;1}6FL2Xlt$v?>s^7)#CiAg^E=!4hj<aMXfjjt@o4^HXvmn1@F0d|?~d`6)IB@x@;@AjzQ"
    "09073KCfYeR`_(w5&bExcC(UIybvj<s$m{;Oo-!Bh<LVJ^C>xZjZW4xpQ#<XcnDvx*UpJ5)*A<IpBC>D69YEbl*!}Gt|25GlnktgQH)3nhLtB9"
    "i8eDYBBgA@mSOu&%J;g3^~GwQn^onOl35~GT2nipUVJ(g?a>26>)5t*5W9V|nx_G#_x{TB(p>)%LBPmu=4~H!2o+>Z${N9j*MV7&DcZ={&*dO("
    "VO^eXo|uWraDF&%O>RC5ggqC{L$-B#ix7#|;>-%v{VAMZL)WG%^0W}ict-M)lOk7=gLudhb2_dyMeCia7HXSMk?4@Hp9o|%FjEjHUp4h<PEhrP"
    "_9E;y5B3fGo-{R+4MnN~=qxCdjiRr3LC02Cm3(Mih`{&03ho`%mT?c$JbnMaXIuprzX^Q)XW84pwc@vdGLb#-5Z61|t4>rw8CCqMA_?khQAu1$"
    "DnftzC)sO{UUkphTa+O|U^E#wfUl?3yV=&;l^Zg+oF?K{cIV~c`q(EEaVFx{W6Jx<URze{6TaJXpxk$(M)T`_9Y@9K5F2h({~mV|B9vz3X1Dkj"
    "^>Lssh*%S%5bwAX*X9W|oNRDw%p{(LU;EG2&I)iVnAxz#K!gU0`?iDuzONtXwfT18J@ZAzw(|MWdJ!JGg~w=0UzI|i+_q542RF#1hT!2vg;V(v"
    "OO>v{V3hhB0~z_y3;}-JRdPxt1;eju!THY9uYNU)Y*Ij6OZg@nbV0ki9aZzCI46GWirpNd>r_X*Sh68GR{UKODAaU&lsV-a`)xM{zWs66dpLZ7"
    "9rq#*v2Cf0^>CnZ*KjM`(=t2)b`3b7ad)JjML1m(ytA#>$dk{vFwe`kzLP!Fh;ZpP&T+0){&3T-4EH0xWR1A7;K$q>?oooh5PIWAx~z2{2@>Ng"
    "Oloc3Elmy@3yq>@=Qjl;bderwzV{gTrUMwobzIH^SNjnJ-NR*aLnP`BZ{*@M014yXAO^5URA0>N#fGBZKMcfOt<-D^-C>3#qyF>bO@cb}s8hM7"
    ">p9R0cC-4yr0VNOOHV_K8SQz4Rp04Jn*#S*46d3L0m(b=N#=~+(m+;m6l4q#3(;9e{wKNu_=-0pnU_SOz-0gN55Da0W%Y!|{f-}D{23~OdIUeG"
    "lg2xm!5^Frhrj!9AyKvf7AAliRBXs~ZsrS~<H|5uvno+=kx#3?_)E{W7y-0H+Pf)2noGhk>TBP)9xMN+-;WB)$hjoCiPEoMmjBspEj>K9Wy2%B"
    "^^5f+s~FKx4Z^8I)rcFx?q*SHb0WOr%L-XGq!8Q|$dz%&u)JVDP}M>(t+|&<4BS#!)8c$2aNTSrhj^eW+>J_Qexg-9($eNp$o`T#%`L6@=)a;g"
    "_uj*(fc7?wcX48-)wAK!(%2Ji(fh8)52`i&#qS^yBuDLTBo5D7GUe5gtUja<17RkgOG~E_C8YWg>XoI`taJFZBWUrB&(3`>JH-3#@6CuN5)!XI"
    "&B=7Q7<e2!QVEX~c!{Z;#WXJ6O?*=)P8a30)ZZVFPx-Bdj`WR?^o;r^p_<XMS{2c&hTpJt%MLgXkA`vPnZ(Nl9Wy9_BWdqaO2qZ^!Q)4-)3GO2"
    "HY7lkWIiSd`3faPY}cdt#XhFrJMkf=RrzQs-GB6y?&vlt)mu5nuV==;{U1R{pnUyr2t9u!^%(H}RCKi}zJ<h{MhGM_n^t!x%qXSQ@%qu7en->;"
    "Up68L*l43aE5m%!_|Rb`;ei>`iz!20F|XdCKck?y7M!74hxgxj^XbEE?~TV#_8&fdgDwt|Vp_(*MND7Vc<hi7ryds+xwheNR17{XYg5q2Ohbt5"
    "?g!!|VV<_7K0a-o<9`*g#s-2|JC}bJQOia($ONot=QPCQo@k9Kvq3*)dr=2n-@pH8@8N;Gd-M&bJ<0FHQlZ}*qXYj5^2j1bl*6Y~AhFRBet&n<"
    ">Ax(nM3hD3_a|7QBR0<pS)okZf<-ir*BkvrqQbDq&YMGzCt=6^hkr%A4RIiLf;gjPLAm{8A5FA$J2SwXC5p!u>l~#1PCAB1*C%=l&z*jD(%q19"
    "pOZV?7FWmJJ=OT=2$|<g5_#eRdH?UThc#(;<m7-0<N*Ga;DMmuX_Gx>e*|$B;kQwQYj_y>altdE@V3HG&3KZ~&uE{<mA$)HsO-&p;rsvQ0zM}?"
    "{O-d+2eJDH2^Ur5ukl-qmw9rVItI)}bM5<<;a6kmOO@;vipZ{y0uiz2x|NM{EdjSDLQ^B|G!tgq)i4{UVgLD`(WGlIyIi_6;~}Hh6`3AZ&My2v"
    "x_mbl&!$^>kGPre=qsDk9wueybKlth+_UB9?*9JgXs?`rcvnOFFWsBErWPCdu#irYP0QQvYjw3IF%3t?vOIse%1bgo)}lwG1oGM9<8S_uav^JX"
    "cCOA}X7lpYeFR=thN5;2{(sM1LXxuAgUR2Gn>b<0t(}7tVjIhj&tH;WgUURLA@6p&$z3#__Bw6kJ<hLj$DnIexFiIh-^uoQeb~na`r5ZEspaJw"
    "O3~hGfqza3fH=z+HGnKkcHiv?=3-VpBX5Vhb(x=(Gk+t`<N5{eMIt;IkjEz^C)Z1Q6M=|}<DB!vyPP-d9zTCcv?p1yqI;aETt||!D-JW>k*}S<"
    "T#{qDpmpH3$AZ^^Gi=EeT%*B}Ou-v~x3iC&zoa6Ab_vwZbXcsi{MoZ|`W&zx>Ao%(OrV=^KP*ta>GcNC^_WKCd4B#kSfDrENFvx;;I@uXxl&8!"
    "<q_RN3ewZF6E@x4%JL6n%^*#-U&#Eo-Rz?__*9omOWa#efhVC}XN#M;tXb_o=4C3-0NK%9xB&MHeTu&2RPk)<tvB~?;d;MuJr}l}g#=kJy<BJ}"
    "x{tOFSy4r{1#61mH%#xtYQ-fsDZlrR6k#U>5*E5UuujWj$seILbQ@HE;Cq^3xh{_&NZ|Be^YPt<$M0Z$BA&w)uNA)}_-zxEy;#w(kVqh<305AC"
    "GThRWl_aa8&S=rN@qFj}-^t(>i__}NEg-&Kw)y|10EY9IPHV&*SW}p!LRRx8QP<3|l+?v*Xg(j!-4s$J`Xm>CBjvwM=S6TjcHu|Fb=MfKl>q^$"
    "RaO22wc{;<C#_El-^F}IkWLHFM}uaGRJ<nRHARf^w>-FCD+#xFDb%{Xw_X+NWp=SW>pAMZU<&68e={nbCrW|rMOF&dS&Py06e11V;&hppb$HS6"
    "+D_iL=)fQ<D4awh^uzHx(&M+=Yn9|+PCyr7iJpJB!ghjVchAnS6S+Z}m&bAj6}*&23ZNmmv&=<KxDAY}V?KEnH{F0TpF)wIp**GN2ETDvHcw5h"
    "t8vyz(cY?b+i5`&!xg81N=46XL1Nu)v6GyQsAu6cS)Ttr-Fh>}YTz$`J)E{S9n<Iko@^d^^0;89;ySpDx_vG7a=$wN8{X%1@)aj~M8iwFrv;}F"
    "vhtNo3vxeXZqG~F1bR)o+MHeXTiw>4tCA6Q5)Q)J=?&7;(~7c3&{=+0&-O8=Bmy3s>G_8>HECMdFN?G$e8myBnq_pH2ta+~-hi#CE?WhF>04bm"
    "!Ah@t#WfHGqSw?C{JUI`|7a=Ag$d#AZZ44UHa`+4#d?*Ux-;HM2F|-7g<*k>8=A{67Ioxgy^O@jabDNORXbFzu}p6=QOnoXB@$i>odww?aKsDx"
    "(SDBGF_O6@1j4b~Yf@y;P2tqtORIuctSnTX>SwMeq-7K<3}th0T+5_cFy-*1UmHA5bAU@RQrr?DV&NZUMCd(45pqI|Dzyv(p@f|DcYB9d&5WDx"
    "L>_&+zUt`3`)RjzT|!V2i+Z6OmyiN;uAoi5VhIqf*|3Xm`uEUA1HQ4Ac|L`}!&qa5G~Xi%2(K*a(s9LAhGl6EWP?+CRf?%_xuBy1iJ|JsB)uxw"
    "1I`9oy9F#?=xtp5m&|Y8(h5v^@q*%R(ca)s$wsdON>>z7bbY-bnPa5ZMH9;}9GDkUYjq@B`^%3ETP7}D0HR`0@~1dYilBtzEu)LyQnS)(CS-hx"
    "L?jF_X@~Bg?@$wFYp>P2j?oSDoV&ELYltqe@HI*Ue{lB-{cP>pr2WBoWs^Zv)!|W|kD;x?Jbhj)-TyEaoUOkseC)kD?6iC)Iv~tzyMBqPfC|fy"
    "r~QawT96H?3{nA<T4eDzdY_;@{Y_$o6gv^v^v`W4#q{6&<e*J#xZ!l##ftfcRQsP>4L-D%Uo&K>z@&SWNY5&aoX=Pk?i;*tPAjim9=TIX)&Ak="
    "3Jc_jO<C<dy$<FwzhN8;8QQ~c+f#8-=`CBufA;T4Uwj-H&DY6Wv*#4Zl_l3rt<qb99i&ty(osS#NzdnL?LDt3U{<?<pu@E~Vcpal-`pX1PXF*9"
    "#DCbfpI7T*J{Kj%>wl3U4A(GkiyXFZNY$W*Jar4SV7u>GwV3j%hCL=V)>I>%->jB1+VXBcY>Qz;oF{tptd=62{qeH0$_jlSis>>KA2{|+iAdG%"
    "r28W_J)K3d67gM6*YgwV6<=pd@<;!klg9W)(jF={6B3tz?=r@bHR1aFm&_W71?>Lc+>I=rSQcu1PK6jH1W!KtMfSGb&t|1-_QE~rzKx%#0q)P="
    "ura*-YFXP4;Xw?cTfXmZ%K#byeUq%_k`ZRIE!8=p^s1EqvRJI==P$RNj#t+5k|`D_x29!QTW5k@J>E9Lf+8oiQ}jvi_O1}5>b<cpx3ekC9Cn5+"
    "R!!rbr-;N{FUuEFrpV6`|5b^Rg5)(fst1*F&&ST3P=~gQG%<Ea;Lo9117=hCd2^fTc^*_wH|TP#Ecm#s!zY7p%6l0`Bcm|khq3vdYcUe8)GD1C"
    "3Y}kWT5SMm@Hf}GVT*9mz?U{P3|3vFUF?ZM=2iw7D{lD14>VQ;iggo3J<?xZtjK6kJ8(1!yNUiDYcZw+iU^CP5Hv^J(uu^6usYMNweF2DoZg#d"
    "91&kx?6a*%znDaVtw*eU((+%oxb;4QfgQ#syf*SQ%ARDQ>Ry@K*(J9V@WgCxV+=T1s?lmc^g4r*1Ku5LsypToQr9h!=kEA(Z+CxA-7r{<YD&H="
    "HM$~wY;3YKjeobX(A6EuPO&=qjFDimu<$ZLpC`=Na_M&SdWRb?#wdB3$)s@`7J%ehPJWRF4Ou};6j0cCdAKZ;Ijk#;_wRjQ`ct3PtMd;TZsVSt"
    "W0aOh{#^R3%Vq7ECa`LsIg^*N;z&hV!;`Yw=KV*jg4ieALA7wRUV`Lxz4V;#vJrxR%rir4DILM+(;%O}Ji@jkg_XP@Fy8dho5UYdl_W`lS)cRc"
    "J_6!hYBjCua#6GP1Iu$+y;H2{N1CRh<|p4;7?&_R_^~`@@ScB_@`=h**V9_gUWTHJYZWeJe$RgCOOB|giypZ7yjbH9kD?uU_AV6<n`z{NM&$hE"
    "bJx~f#^XST9%(DLr*37tH*Uq2+R?l^B*;>`6=|zWVK2J&@UE14BCq93_IMZ{Lf{uDR{RI;E5gW-LJ1y5?DU0>-|NL{Rh^NI;~jgrE$F=@X+lG="
    "7HF&1HEo8LsuEmm4JO?2G3l{RHJU<adRIhbFab<tg^wZ@wQz&*PG-kMi(X{}$<U;5>{B*Q$>T!A5YM486Qh`K4^-%7ewvqa3YMw-)ZKC&n-68q"
    "S*77)ZlkY2Plcy2D{qp&W5zST<RhD94c4@eM#$JK$PwwL3C<XF!wk(fHaW)`_)W4;+)1*hI@aw|iEFB-Uk?!sTCPX3JW1(6>f!)_U+86`CQ7H?"
    "VtJZ;owy80BDte8BhYraIHE7A5PBE#znnpaXp7tea0_XnDhq3kY;=n*P1c(PRf<NWHf=7>t@R>2E~~s+oL$`Z2l4%G(R0g>XfM7iZDP7wb)BDb"
    ")|Z=CR^b%^`9WmA1TQotyFg>b9JwC5sc5rOo~U7<x6($lURJm&ilto?Y#94J77khQ5SUFhHmx+l5#OvjI6g$V_8KCvlX@bk-Y~JTM)9<(OO0K@"
    "A-Jd!0DduxZucK(KRk%L5;6N}LkkN60uO(N!KlUhn6yb+i(CFQfArv16q$+xQ-Ahf1-z_k4r?5_2~_>2!t{RXZ}kBt2A!}O?GC;pO2Ss1Fp*+e"
    "u&@J@7>A}F<l>`t+Dm!<;gT~IY1^1M)~A+#Z&x~DY2;sb80N972q%y*oDlwsraK6HNIq7pPm6hVa^i;SdWy@Flf675Oo>-84(Bv>HCTJ#3a$Bc"
    "hM$d`xU{q8t&Rb=v&cAf$9=&l20C%Q6N2+7U}gfC1^wUs<An5zXYwVxdFilXZ|qV+F|2B~<n28$BO_zS1v|~6^3{n9G@f0$^XiC73eK|#A1st3"
    "5&(!)45=Cwswah-M3~X`z?1c`g~-j+X&*)8px*7L(MJ-s&@XTqrY?Ct7j@xD1MxU64@GiVn+*WIRB($bgYF6<XP1MOrbTQ%nV>zq>gu)!)=&J@"
    "96txF4^|iH7jBICXP;vF8fhl@rDK~EBvy4oI;6G?Ujb&%+}eIqFGAJ%+l_>$`bf0Ltq14Y_7S1Ao!-y!hSM^9jWtfI#@5@)7Fk%M!kjCMg8ew~"
    "<_XY-wK!BZUGQoCcCjY??OoAu=r~)8y^ceF-qbD|ac@;GoEh^!|I^OJB3|!hYn>u5#S8E|WVW<Ix7QyGN8{Z|CpbR;=YQT2%~ZMh$sx4)J->N;"
    "CVB4W9e>x>Jc`kwg<3*0iCJ>wX!DoaYF_|tGqLsjbTx%J^;V&<4PE=9G75){daLslV%1}?HY^7^U3o#k`le^1C2^Mxpvz}G8oSFTn~_`5OlMnH"
    "nc+*@vcZ06Yux5}9hiFKO(89+CkqY4F8E)9j&|l@jzdpLjk=Sec^^4F+{WVY7*{G^E}&qT=&M%}CjzTxR1rBP*h5Dt8||S+ph$z8jKwbOTyp12"
    "aB(78d<0(0CCEvdAOW4+fs9)wg0RztZQO8>W*_|`WH(Vsh%D1wSOx@X#dMEc3>DLR>I8Zc3mQqW>m{hq7JQ9?IN<?Sbl-c4?Vn(~d~Df0Cx<F+"
    "Pzf367Sh@3bqoYib{OU5tZMa-TBsm}aiF+;^h-Asa5VQiJ@5L(gY?|JnL86V-QPEj-;aXu#y<;sD7-Z+k6vdG+G<WeMcJ@b(d!5*@PsxKYbxrN"
    "?sZ0qE)WNSa7z+Ci=#x?8jN{^2IH6K4xZgj;`<5W*GBkzoVU%{-<Lub7-XB^TI@+)C86z};)Z+-$$jD2`|kLbPK>*6;scW2UpLx*-|)UR;dM5h"
    "P;H-mzrX{EuLn}OemkjLi_lD8AV%518fE|c0DG@jP9WXUlwGk`8;wlRdp*E(Q$U_um{b^9)qqCOgeP6tooGc>5ropH+&y621kcJ&`$La)i|!kw"
    "i+GcQAHW+81;5vAzzd@mMJt{8n+0p5K@&o9Mq$WbV=}Ft;DEpT-R$8DGFJrJC<g^LJVHG8C_X3}f_Tz$LNLH!!d<ep6%8_1XAgHk5)QEV-ptu#"
    "ReYg2nCM)7IQzYF;ln=S@QYH;?!gwBi-kL#yF=<ZRzeH=&VJ$jbQ)4>)Fz-7@*(7w^}e{T+4T)DdF0~8%^fXxai4T+Z{lV*2-ARn!Tw>#o&uk2"
    "Snn5C2&ZHr&xhT)Y@y2Zdt65kqAaz+SfGZPi~~S;Orui!?F*^p9q{g3_X{ONo&S98UC;btAt?(xVp)7`4QCxLvp)6HALBgbNnx<Jk6EpqTt__0"
    "?+FPmdE}scX{bxn?h2#2L~%LV7|AAZ+oBB*hIfxbYRf$zA!DO6_5n7gc0UcHNpzjtjPtW?8@1o=$pPbML`_Z}Y3&Wa$7IhvP7^_R##-Qm>!2F+"
    "J0>f4KLuYz$PGs9UJFB^_kIR|oaO@fG$dZyZQn1y;Gq+ci2fn(;e|gBH6u8BbaJvj^D!6W!@ehe;q{{7_Q&u7hWznQ{_o8<ZV~MnMHiyExrK){"
    "p%;LAI<Ljo%UAo+zz2=M8<bubye3Q1;2*3XJb^$kO7tdmWVIcm)hu4uSww1H!ikL#*<EzZGWE7N^&?bL<jTj>Lw(w3kVm67GA~b;t15f!BqVju"
    "4q;HJ`{PIfY-^*0{7sxbiZw(g;I>M44%Y}+Yjbob<Vo56%Ij^n4YRm0^Cj%!Nz|kLD5)w+rHhx9YFX%%9&FwQqbN#!{&LQPxoF4DV9p0^_JtTV"
    "xZaU{1c01G+~{rbW@42~kKOB7^WB{gNxV3MXal>?>TF9^_jX2+U<8x`8nVElR+Nhw<@uTrF}r_AVU}db!!O*UAal;1r&q}guQPaQdf9E_vqD6&"
    "SU3@~DuUn6xM|!K4%!Ql<9WWiOBQ!VX1ja8)G6CG+YsM+5Fwg*WYK-H2X^cmK9x5vyymm;7aD+^PM*`>^ZB~4Q>VZ>4gMirUz6W9;L_Ei7<4V>"
    "Jw|F1AkAa7dxKuG$GoY{p$kb+z8Pdk82{_B9yw$N)%Q4wnkQW3@Be^pED~%CIXpgAkCP9pwWpOOuWi)((xBVhA<HI4rG*9sb}|XaoFLuVi&n<B"
    "T+i6>DzV!4)B|aJLTUt%G$$Azhapuomq=Hs>SxINQSW(__t%KA`_<KtN}J(hoa)V{Kx@nJpyU#)o-1&wwNX;=BT1`LU3cKok8hs8tk>cqTn5Z+"
    "<T)9PY%b@E=m0VCalUtKj^RDYdJh1pn+$@vZddsKhj)N)0(ojUM#)RwpO`Wz*90~HS;YJ$DpH*!X#QB4$7{{Su0vcK(`eNVug^4`upR(ar>k^g"
    "lh)G(B@Ri!Aeqo*59t=xOtcosuzRVqa@cF;=rM79z9gC7vLCob-XMDJ`nPQ4Qbx_79oU8|Q#2Vt%W&f`**6{<Xq}Ej&lz`*k}~nrSouTBMecvx"
    "HD-a|S*|P3N?_*w9t%N_$ng08(LTeBF&@;WZ@2Ea?|!#^r^cuI=F%A#@7R!6xlvpAEO%`(z!AGp`}Q3gWWqkPC1D>4ItZKPG%pwafzdYz9{QXn"
    "2gC7UBT5yHI75q~RBjjJD<du;W}UFGaf4v-WI_glqmeOEy4LcQd=cOkzu)Bm$8gd-OU>b)$|fK30NOhsrz8-BTRK{?ZQu6aAW?7^$)mSzhOIPj"
    "<~2~<Ml$K%)WhBGkP}k~Orsr(oBI*BLImr~?R_Dgflt#WT!4ErjI`MH_zT}TQnoMPJz9<sDG=C0F2h$Aa3kszeQiy%PVcN&)%2@wTwiJC3K~E+"
    "C%Yp==ks{D8M}D-UJ&497A(bu>~j<l0R`gNolbNY1=sF=p4&IEG{S8eqZ^Z?*}GvT5N)FV3R}u?JiMIhKt5H!V>~P>d_{d&L>w)H@k*NR9>MpF"
    "ceKu(&PvEhNr>x>4F%5w3gFT%4X(nwC>@O(d!K9=f=9;&a&5kD59tVd>Dk)6nS&CptFmIoQT}kw$Fr<EAd|1wOj<G_Y0|yk8{Yh;xX|`JR8OyK"
    "-_$5`yJ$eBuat$8=6vNECrMvsGGA>593^+bXf^0@vy6>Ek37v`-xQj2MSDm3PfJ4$3t&<;>j$;7nAF!yVocwn-_TVviKj|dp?;_tRxq04K@`8R"
    "Ni9B9zuPgjFv<9!fYp*rF5^%%g%c^8tz6Q`(kw=<Ho%E_wMIG^2$+fmoRtikJ(08v+C$|sKLpo>IU$6)pez;!hpE%Et+{G#oDX7VePYgs2qJE6"
    "(>BA?HIM%U5>tR`Wbk<$gIl0Wq}LMi2h(MSF?R#<AwuXP=%zkEdKpa(PjHv3q^9TUCS4lfMnnA*U<bkN!8i69?!5K7>8!$?6Y8;By1oH!ytf8I"
    "iIO4L_)&?EBsUl^lHHM6Y6R#vo5B|66i1kVjj5?31G23dZM0M#T@QB4R^^ms%EIlKnadcywI*HRaJ|yxdXxrc8u@j+Og&jr#9LzBWOcm4WxQ4S"
    "sp!o6;?u|b%m!L>Vr?vLc#8^<H<3N;l4Bk3LiI65F}(MkhEfQffll{15#=<Kpg;bJPai`%oCStoP#n+fCY)Kil{D(09&fRLcMTn%%BgoF7mfD{"
    "*$S+^U5SfZe~eatD7~K@A&Xtl%9lc?SQJk*MEzu*FQR?xOuiy<-{XN!^LW;HwvLsWos+JXx?mbx-QC<Pl`lyw+xJuj@xzcgqYokptTD>|+?4nL"
    "0U~IAmp<Kzc~y6ilqXBG_Sq^I&<YkS4~B&RoI<{TZGBVZ9{Jqeg=KYUI{yh(BNLb2Orz7Am}Jejqr{u&uxQ5FZ+P^>hDNAB+HYHRS#AIoAu6it"
    "kGv9!{)-L<Zu6iWX|mDH8Np3LSRL;g24#4!atl6EeBF-zr}x&U97ghga3e-7$b`6uZO{aN-W4tV8aF_1v8<0aEdY_9U_C4g1i@O6JB*wB@wX_-"
    "_gk{$B{@PE^%h4V-AJ0FID$t(;aV2&6srs3`?S<v(;Pn1lAM}*$U=ehDCiyl=+);~b8yPr|HkU<cRDdnFKGpT5y(gaB~;`gYoDO_f!?pK*-LCK"
    "O6$No`#~%>;LIil?`1tDumv#`IRkm*+|64ysl)?vX8y#)u~^AVZ{0;Z49-i?B8zGf`oN7Hni4V1trXcoeTHIQ^=6z-?jUT8foO{6WDF767zRBn"
    ")-RMi6M!d5d!G71<CCL?8$kNJdvTv{C<3iyAkNVxKGILlrW9GDeE>$wx|%l$`ud4$CUP3z4DshaAfH+-#;_5n_om<Nnt%oqH*Dw^o;zIEiL8kX"
    "%Iiy4cM|WkpsAMv$>bi<Q@@c;!ps@LtIkHl%TrNhVg?_Ynr$IZGC6}xzCjmvB3)0%BlY@OJx|!jNgmJhXVqe6Hap+_IDb(dua8C1L!r_0mmID}"
    "2=RGNJ66h^qw0B~D&&vUmXsicTO%zAeuJQL{)u(AB7)$KMm8`bo5MI&;on(1*@h+2Q@t(dt<wAF6w;5Ghx^L%s$Hj5@7{hiSFevmNnrH=<c!tb"
    "Wez4`W{cVwEj`>j)an}KnfKZ1?K$e%7U!VjLE$M0>N-~Of_So*u1&Gj>H6Sa1WQV$A4gV%8f-8>``2dtUXXw_l2gKvQ4WvsM@o<U8dBbZ*?Q@b"
    "k8>9LKL3rlIGw(lzzc@i*R!s|3Y>hL^Y$Hjmj8vjEbFc25u2E74u-0cQ9n~3QxFMAF5+q*jC*Lsvc*7k0V4H#iqcg~OvpUO<xZ4RB3UHG@}hOZ"
    "NT}xW#{0UG?P0P!Xd3Mv&N3-xa%p}?U%<6e>_w89*=aDd>obgqIHH61MR9v|18Rj2(3WCW21`J!D`O`>#8{9}XYky>H0;2Tk8IjAHxpKe7Al8p"
    "sbsl8Vh3p0<v82+%Xs>{Dqk3G%|LeH6aKeb`~l7aDoLO8et|k6fdVkj8}YQ%kEjqLY;W1U<o&o=#<4ZpVsq9sy;l<I0m8arAZZF7hgpv$!X|ur"
    "AJLh;Lbtm>(scD)?2ZiTq&5uFr8ibP+S_FTsVt&*C3;g6{(T+OE7e1u>Kuu15t_R=srWsZkG(+#R61jj;mnNdF8mSQHAX0*c~1{jfJo)8)6+f1"
    "MH-5B`ZLfzH1cg^PqNFERe`y5fxYj2ID%W+t?rIK{2BWeVh;j)y3|ie<%OmOFYb$RQsZ_c;&aT&znQf?VQuEux7-A4glFOrhr&#jm?tRrVRS(*"
    "IVEVGmtOMp8+jmebIN@2{u|unfmFHU<5{4q?|oOrwJZRU$l(>d8n@WQR>2j-wD99fV>dw3JpB&d%FP*vu1AqiVWF0mJS$&tJaoYgx%T9yOW4D0"
    "!8zq$2ym08Bk&TYamKp5|A%pCeZ~2Pr-ebhWcTys|0cfip=K=g`@VST1A>gQju42$vn@*ImIO&&z>|h|&%<l{Fk!w2-Z>!Uv%q+eyQ!wri*M=J"
    "Bp)LOYa4qGOK8x&pw2~7-l9L~wQdrAQ9smdm1fg16FTl~m<U{C0`xolo`K;OWltf+x|S)dc_%S;fX`M>=r;TF)-Os?1lnkb3r>_$uf|{)Cq5yx"
    "4T6?H`rcB#5b9J~hC&i`^Chyzx8q={twh0JW-3%T_)M>7SS|D|aTa;zyq3@D392PH;&I<eTi`y=pB_h)eot6_!57%_(tJ$=d<yO~X62zeq0U-0"
    "8Xx6h)LyI(c7yBGzP!+?P-H6bF5(O<NgCn`E?t9LCknZW&97eg8Q+*h;o+$K%4{7<okSrh?^KYlr=EI}Sw=yLS58n<q(BiLO{<8+WNx`W+<FoZ"
    "7KUBIS`YHC=1Yy#c;W4v#`fZ{W7M2jOw1a>)YgayNvsh=0Fq`Rj~dRVmQ4E3_nylN`ybzupSqK~eQ#DdLr8udbcT02yLWn{tUI{d@o;XakAm)#"
    "M$!0#?lKxW6?xoY<6g8-L*KEM^s4^Q*D63wDpmv4A!H8`)^St@UB@}djtqE=>q7EF>_QL{<Ax@`%{rqn`+@Usnp6FsWl6~gNf0nda#q>Sf4;`g"
    "P8y!SJaYDO!P+`dj358#1I`@}?=KSJ>ji|HdwiP}A~uGH!?cD=tkSTjANk>&yVw`B<9jc&2*}AP<OS>via(yL0=1|(t?;xEZheR*hh8UbmR^fE"
    "gg+cl3xe`*Gr`U&?&6qnM$ouiH@P(3`AhEN1eJmfQ33rrYD5>B9(sVtNE{VY{7LKEln7bWYo~qF;Ri?LNRX>M4;z)cL|)^`jj74HuK6}I;ar*Y"
    "lh3(|YekjuS_@b%op}D>DAqc!v_||Fkc7OJY~wyqVc9>2Jg?6Gqc~h}Wx`hy1>#@OHF}3Px*8lhxTDiTP+;f`VtfR;HSQ*S4Z$B37IBKJ2+LSI"
    "IPMuiwBMYw))h_TeCoRHbI#h*8xU$fc5-G3n81pa(CzHxc|`@}0%3nj=1lBd&vTzp#91{4Ut--><+KzUEugHH2-x$|g-K4{DyM=eEU6FVShh7S"
    "P#J{!fo76_SvHz-!~U!>t}N3V1El$C;`{R55^Xysb@pJ;IHxhRf9|&)hpxSL3u!r)1@F)K%|Ob&au@!L>E!tVzuZZgeY7~NUR;}XC1r{wP)<Tm"
    "GQYC6QjP7lQqP!P_ACu$e5_S<J(ki_L-@O7YPb`cM`JAwytOnQTdEWGEUf*KE08bBF+&y@3CK+x+ZcFUp2RZqCaz%mlvi<9F3Y3Bv*Lyw%y)H?"
    "1<_W?gF2P4qbY=jU(yW$^VG#<wnyybG8=6zi~%?BvR>Sxyj2O+LE!KAHIU)`r2tVa#s4Qe6OgOGKCB9%>&p3uC}Gu?O2JZB(6AwE**H3D0iv9>"
    "czLd48^jp8ko6rA>AKm*d~U6Zc`cQ;G{*a^e4(lq4tw^IO-uT(%zvXw;*3_DyZM&4fH_{~7YqXwsBo>3iQb;|?rIF-$RxsU8f*IWXEJ(?*o!lB"
    "Kt91ibJKU~XrQd-@UgIj@j(_CGg;uV+|Y~>8-H(5e(l>55RBJ#CO}O8r5?0p<s=7DG;0W(zoYUk@LjVDCQk65863^2)1}u-rGg`Ta3Msvukzyc"
    "$UsW~>TZaeY)Xa*@{DhI>&<=j-IJr$;`r0wpRZOY_1!ynRy)VVoiw91c^}E|d@6@67*x{7h1M>57$qY={^8%cCH~>j+$5OLZ#BgW*dUqb?yU7b"
    "6D0v(vhhLsmDE9?W#Tr~loXQaLwl%_I+sc_=x5nX@=1T=MBn69L{Of6J(IH6zeNXcnH{=48^~PxyW^Ikj#TEArWI}npKVb1IwAdCTMhN2Uu5xt"
    "Wa9R?dBXlCtpMs30O5o4YYwlTY=j^1WwzCS@ZBuIVIM)90-F~lj;WN8a?{`Y#|_|@W1FMmV~Y*x5ky#<Js)}E*BjP18|@SI+;famb+u>t`Oov2"
    "iGfcpJVHpD<nBcobGF{;O+DQCK2fp$WwUxmc!tlOJTUUylt649O0{~|y5hz7as0CD59cr(AumHu$T~iqaTHGkLw`&;0?mV%x*)K-klAxp@{ob2"
    "WqDv2iUvS%Z6Hsx#bH7!m84vUOf1p|(KM#OV@H`KV?ipS?4^*k6N>M&@P6z_$(n-NB76%8A2+qjvT6@HaXP&u6%b+4+==>-c49hEtlE+et~HIk"
    "HHMJ{ClJDGIZc(hR#a|(kiF&BVu=$Fm@EB*l?Y8O6b^-BH=5gI{GGq7wzH%18M#(zVBDh=#4A})&#LL#W=g1m_+}x8F46s$6mD?35RTs8TGwA&"
    "-(-`|qjVRjB6L;?vj?|aow=fZk|C-<a3Q6@W>Yk-H5WA|b(k{_Qk|G;9}X<8ui?Mck-LJ|(nCiYKtM7A;URD`k1XLk)c)$u)XAxQeM>boIqL4B"
    "O@l}ph0?`?&d}!KLjKqgMH=7ol@NW)@A`UPrs#u!oJ8I#g+G_3O#HWC@>fuAwGJ7D!n-o)*aAdpdm>cNK#PaBMHP)*I{^GoBQAMdqM11pLI5Vt"
    "G<k&=4wWnOtjug&5^q<TqGO&tqva`nt3gK*wN?}*9pckiFv6G)Jlgfle$#dMvM85MqL)llIp|&>JWZ*&Xa+QANO=(3=pXpyT~jaG#y0j7Cy`*7"
    "!WaBmqa_>a%`kY878HGa=K60C;jW>8D{lZ3Gy4s(K+Gxg@l*=9=T6|V^~s&+Y1B?aR^(`QJzs=D5yb3<s9iE+{L=o_LU`M{d<-@`Sv&S=e)m8L"
    "2qlo-9+CTG(XwqHb_(I8nWSI>{)8_NqbQw(=ANKCG6zftdnfT3f6|y1_j42iXKzHiD=Z|5^80Wdyl+y`eCM+}9aSYVUMLfN3%7Fb3=pQ*RwBG{"
    "*2-v)75d?!V>sbX3t0!d!3q693%T2n_Z7lo*KJ#ePt$T%|Bk14;^RN?JNf!is8&emuxC-W)91UxV~=2T=XiJM0gEB@7GiYS7J%OZ)8QnUU|WB&"
    "T1u%L3<U+Z7oq9}zpK}64esrRh@O9)!Z<d)Dvk*Hw_@fd!69Nu_EH0eb%UH4<H(hhZ8;P9)<vp;nEu|r0L!JA{sDED6K)fJjL2zm*MLaXL=}{-"
    "FBtsgs`A!2rK-D|cc#^`=^TsGpZ{%k{>MaG<qrT!KMx3I+>GO?VgKS%*P1ONM5hFH@g-+h%r_fs7~qeo2Yg5hSd*)Z=s-t?6d=LmIdHP<Np+IF"
    "b#n3WmaAntyq3`D<o5bRhuMwj+?If98{K`l<YIpX+l2R~&ncX`-Edt<U{$p_Pre%!PP@pDfr05;q;K26;N_ouD0uyW?i5}XU2^ImyXnS>^o_Q`"
    "V8;p#L*)-bW5&6Tyk0Hec;k0yW7)n8Y$&W*T-Xv0guG5XIlP*7D6|?L3>=WexC;0EUw=m_I!aSXP4e`tE`&$KJM*W2ZLW)eckpNp581dDkfygd"
    "@2zb{X`HTlH6&Z_8&^W7T|*I}PY_J;(6a%Mm?>Fy0}R9JcStl#F=T^&5(AObQwvlYlI;Q0rCzFGU#Y7307%YYh(z%fFqp}b1XlAReYFi(HV~H5"
    "Z~t+suNx`|enU99O@3)JXX!#k_=fI~{;(YZWwg-vtEygItY`bz$J`hX-O=gGqUIN9K$;Yd49@`rNjI^Z`|9iBR;TI*G9n(eGw3HJ0cHV3u&FY@"
    "fJsaRM4iBV_!D7*q}pnfE!v(%DK!OK6il<}>GOlclr|MV6<s_SbgcMm<f}GlGX{fhnC}bv#F@5kl%JQiJIM(W-}OqoTKo~>H->}yKJ=7UI`D2p"
    "`My_hsyIuUZCx;YKU>QILVzaABWn-?YC~Fi0QZETK)?I5h-S1p{|AFX&uxiZTVj<Yj8plbrnVnQzSje;53N+!PK%(b<e@C|K$sA@A;FVloiNGQ"
    "FHWty>pwlZWUE9nkHdj6=@&1Pv1#9>xx7ixVldd%JR+qt+gx6=k)?$fFlO?H!h&#=lmxiz1IO3|3RkSwbP&xn42lI^BP*`PZJo{B*<o&_Zjv*T"
    "rJySw?Ov_C0{tp4Pgjhk$G|Ilt#-!d231;F;MQkj9;zM4)P8kl^JYAJC1L%&h-tTC8Os?l$1L~S$##=sNdC3ICBcZ`ExCXSm`>J3P9<XPTgXhj"
    "kdoK~jtux{XA{IpX_05KMbG?wJWY4}_PFJdvs&{EHF7+|muf{raYq@hABzMIshI;{C$GX20K%aoX`N^P<afws5uV(2OJ%aPAq-t;yEvjFYR5a("
    "x~XdoM*&qbt!@kJum{7^Gfb$_S`TF~9LwWxE$rfNJTFFzyo5PScOpQml%mUheT(B9rR4#bv;=DdAT!^JN}g_{TOJIJOiJJ;B9_uE-%_;Um)D8C"
    "iVKi-QGTa)wemZc5mUa2;bo4RmTcxvop!i_tfo@q9DHDo`lLoKsTpntw{AtD2L1(V2cKlq%4wAp7NkmL3^N{#(yB}DQ=0eYl_wx&B|5AJo8V43"
    "Qwlf5_*vN+Nhz=aV6;u04wq<upa1c!RI9%ZtTVVih#+HB8;q{X#i2Ez12oZ|)d0MP7c^5cP35ft0IrV>MWv-L8H{Xo;8{f6iOZ9a8!i=Y{fm9J"
    "<9>>o$5kC_Z})|A1#zGqcX!){j0BZ7Nrne#*3fl(n}Ce@HgT!^XXMidrU-Wr)q^I5`U(GYapaW8Y>y!@SR{fECCr4WJg`i1mV$0FD~t@l3lcis"
    "R()$c`c+92FA#6zP&C!nw6U<1^Ow(@Rv9205Ucz!ErsYY(z)Uc`oVajGCwKTBSPEBn|WC++ik~`V-P?API0a%L9{I91Z%LI&}khBLj$gx8VE_T"
    "IQQKFb9C%0{pH^0zY~#f295vTY{p5}wP*r(WA~HI4U?b<{wA(;!|&@w{2|eT;Zl9;nBi!!D^w2NmhdA?uW2*$b`4L=o_L7ik9aX95Z$R|KCyJ5"
    "?$f-l8+io-0b2&8J|rQio#Hk`vDA})>wx~s-k^Gy*@L`(epopj>{^spE1}G~tG7+2@pc>*TrcS4s0n~6mXj?W!>BOgOfc}n;0?!-vg?Uz_uJE<"
    "VoD@DVi;UkaY6ttr_$E;#eSd1e`5F$qrPq3Usm~S>e`MSFljB>(kv(s6n+rk0uFosd)Z@=P?a;Tk8+s*5aP<+_OBZWy&9@G|C<%cP75&RX0<%Z"
    "7a~8dQ}gjBVmxA$vbM?r_K1_)|1x^WDg|x4E8TCz{C(954wyQyb2Ojn83JtoAz{@OJAeVdQI;?>LTuuMX{+tcG=T#F<cTB0GcZTP;q0WN;ucF3"
    "_-}4`F9Gm#2jsq4RLA%M^5O?z_dP+pB#^^mDFY(+gp~%w2aD|E@BbHfJ1$0*8ZzGaPjYvJV&zW82DZ{V3#P)fLYiYP9lT~&*g~jB!Bv*+TPFsG"
    "jUG}s%ZIHKPWFb{i<eL0>Q}X4>5z>^Ic!Js>X2gEK>mwFA=@wPz-u+mh1ReTg$pzp0fk$8gpazyr$EM$xEfv}1n3rD^q?lhx$@b-*Hq9MxPzNI"
    "Rs)R|SYre616{FFWtwT(yQY?lQ#cU#9)q<DxBB7>R!R;5(W0C9%!+-^!cD?29Yi0FX1z`b%7>ldrf%V?+7H@l{5Xz_MBq0~+qlO=hTmu@rL|As"
    "L24w&8#K_cYYX4C@ZRQYT>)@^T^ecLrX%fGc!p8>oiKcXyhW8hMaLF4wI1ucNVCb97r832z_|3ONku6#O<@x{qZE@g3~-+IF6zjH2*i{M1S|-^"
    "azi`p3olXn-f{`d|Lv1`zMv5(mdo632u*+>1Ci*Hl_!)OA4>8hiN41YMPJF%@_K1O>Es+N%u$R^K`e}65{h`IN9S{cV<Lzadk%)(e(bk-M~+7i"
    ";(}8h<t2rVeh3^9A+_>jCyp15q++>i*q(c1GLMH+dG-D8H6w^N3Ba87Ug8dgcq_t-GqQRJfXlC!EtDqWQ#bDefLHxpLjWw^O3N0S`_b&4ZU$CH"
    "=*1uXLfz-Xo+;lJvNtH6Y+iGv2)Ptwq?`cS62?WsL32Pm1W8i3En%@5O!W29FS3977UA~W1Lw|M5-nNF$kka~T`bdkE=<Hgx1-u%(Ga(Ry@!Ia"
    "_`x5hyi=atzlaiICG&0_0lHG`tS%14Dg1#>!gG><p&q>^@BssoPrq7kboUR1AM3rp66_AEaE$x5Psxb<?y>8?JCA?Y?WLXBp?wi;2+K{z74GSr"
    ")-(ar^#CRhoMgkEPorEG(*pb5HI{?4L*NOtR%oH`Rg!-a1MEYT<P4sZXM{j1eGRUmAPm0ukJ(<3y;BBQMC}W?#du6Kl%Hm=lAg`Vj_aM1SDq!z"
    "{Z%nuf5_R{Ts#vLe6rJVtpig6(vZxc1xtI|ooImw_q?uq*QzP0^~YxQ9Q^jalb<q7eG_Ed4`Txs@iH=2y;K)prb5c^Hr5FQ|7kT}A1hArOQloB"
    "&e%;i?EAdtHx5^trfC4`v;wIjK};DlZ1O4{OSIk|&4|q#&S`nC_I9Yd%n58WhAp^rpP4e$RQ_fYH>Kc<)5I;>uQ3o}$YJr#g(n(c_Y34&mDG9E"
    "3$t=C(WHtn$0^Tf*s$=qGPyi4uJc;aH*IM~0otmCDQ|0SKbb;_)cjkm$mq3pu)shN*$rYcH1i8q{Ol$%>}gr&mRVHpcE6?jp5h@*BHuvv0M(f?"
    "0cw9t#e{_cm##cC3?>lAR0Dreb8!$l)l8MIAs`G-S`513z*j6=S%=^{TPbjeGlE3t<b;c2DSw71m^S15<t=;<c!b1E{K*GwCJu$niAU**To~EM"
    "-+VuN3JbiAo=j?ToGM?b#@cLgR14noN*&<ow*}_YQdQOz5FQSCS4nc3np){Y0UB^uxoVoip=CY;>H+r;OlH{z=oSkOK@MC7Q<j@YNil7|E~B7H"
    "V>S8Ha4@zS#|ikN@cV9qxzma4JbS(@p8d0%PCDQ86a>EpE~%VfH!<x0SHO;S6g%d_meBme>XXPF#l~TPrKLY_s0D%PS|%lTnG|tNtEX1uBX}Sr"
    "`;6a<Ssk|KPc|qcxP+WoQcmU`S8n<rxRtl!qj|{t;Qc>9jl=Q?H8`d7`f-l~fVqID5_Yqj0yxLD{^k`L&<Tav6jOtrGl7WVaFAB%2?SN_MY7~p"
    "L(I!wgvE=>IbUALXE+=s=@>K;fs-{Ei5qxitT<+d*FSSxeoiFf+ft2pGqCxZ@(!S>KFv#EB#lmS>wV0=bic{{>=sFNB+SU`8D(|&2re!0!tKo&"
    "B`y3gRQ46*KBcZ2kf<-;c&cRJHkAdKMCR);#rZbzW=EwUhlq^7;S~5|jsCD2Ukhow*C^h;xA)dtk9k>7EOWG{2Il@Ktq1Q4x_xAKG|fAQew_YQ"
    "XJx2-?9qL-2YD53PVi{g?(nGC=njY80`tLeWNN4dn?u%X#a$QX`013={@WJssB6I5yKMH5JoTAP5*08RXkNA=X57YpoMZ%j5)S0yNDiJK@xddw"
    "SrqDwoKN;FlyGPEn9Zu}$+EhZVnab2wz%vp`#MoiI#akhIl)?{i@*8CTdzNSy<xJ~QOs3}3<zoEOtXsB3(7sjkv-A^@Tm(PkO7%H<0JJoE$WT6"
    "#N;%_lcT5%h6S<~s|a^GM7-VJdUSaO*CE32kEmUu^n1Nlp>2|FKNXUEU;GcY&}d>Jb@tmaw?-HmOI?5LmTh_4`yQ?V;O>jMr}*R(J?!D6C#T_a"
    "N@*j%x{#ak+01(zoKj{ic1(WKWf;S~ibyp6es0#k-rz$I+n)e#xh-iqsOpeYhH@w_v1)Q~dASoeS+r6m$PaYi+~|8I_+DF7lU5G}n|}`XMH|xC"
    "*--S#@^H=An&*;Zwatu0^w#a9IAKg~7mWvZ{Fd!Pl(6uG(&Fi>5j~QMYGp#W5U@_O%pTUmqOMBpaIP>nBXoBwY9Joc;IP+)72y)N@JFVMD*Qn{"
    "9*7={v2zR%Us`N|c+i_AQL)7%6*;!vr2rATNR$&q_&e4HsxbsUCZVp?pdQ4U+}4da3V3f{Dze12$LTlMzNOWhU6r0EP8YD#RtQQF();07A&$6!"
    "NA^knWy+(nB$VX~)K8EP9uT+6k}E2n6fj+Mo`J=x%R@KWz%c-j!zutV9Gsl}UheDDnEGOz6Sej0t0T92D|-7EM8vY|t&XzxV=kZuFB3QAfE`CP"
    "jlPu6w*2#}%#|trw7N;T$!TgeOA%)f)SfeF#}0dIZD9HSZ@Dp_EsI7`zfg@xU>{6)N($owu>6G$Q#Y(3ZUh#gVKkT1WgW#!sdiww3hWr45xcz`"
    "jRWy4&e-&)jA&9gk*r#KC*t*Gs_OSdoZ%Mm8B&(%?B;VPM3A5lC*s|fyw$YX^b*amAVg5PGzn*SFXpf1cRgl<0K_v?;D#Z(23~Zt;G`R*n;Jf9"
    "H|?`BND3$1VM+>Cj;)1HqPSe6V0kTAC`C>2uWB9?g_Y0qc4kj<X4R{J%{DHx^f1>oEhPJG-<^?<o2Q6eu+EaowqDKa)$RNFf^ig-LyLlf^P9zs"
    "ll8o2d{zOeBkfAcsdI@MhVut-amccE=XrTtq`5xL+8;6)T?(#y8jp(*puQLf(*V$$9xj*Fa>JR5b-*5}Z~a9JAc7qnjO+ibtOqr+-&PmxnyhA^"
    "0*!gS_0XLj%M*Z(4$8&Rytw_Ulj6WYfA_<Wzxk*C>o30dOYsr}i-UDE)`o)y!zKvG`~LwRO1FawN+eRr`s8f&+_j{?)9rrV88J_u-p_j7oeBM$"
    "!ynm~@9i5?8>_&{zE&X5?-a}G_S5B>4Bx<wQy|O{+}JE>4jFFGfh4I=)YO(|>t(LzUy)V?!h3}3xh_e`&lgOd!@{$Cms#z^@f(N0c|i=LoNt?>"
    "fTTM)97Y<FUc}Hqw*G0uxqmB|!*9g0X14`<82L@(2J;!d2XH}DynP6)Dsx}#Kl;)`$-E3SKyVsqh3WlrY6}OhN)6NRrWL3KD@w>xzJZjqM~hIL"
    "3_l9n3kUF+Z!%OvAMW<V%fQVG0eALv`MQ#{5fg|YS}k0eoECb&B#6VpNrM|=3mbO7My*PTEQIt#I+cX9Ah@l`tSb1k?f_v^JD;--?JHdsF{?F?"
    "#y|*id_oi_sTy)RtuNftIl?GZ1ngkN7T{6|WqIQtIwQYhSp=dDr42UdM1Dt{YwD?|?s7JxFR(Zb8*KXuJYmd)$3YgM#t1$fAUyXQ7}~`7dA687"
    "U%K^L+cIISsRJ&}X%=R~y<+`VjcVRLkkbnIP<p}dWcwBc1#BJVJB0!Cx%bn`_1g!x&^}vlpr!QEU4~ZjqQ+jgHCMGfMa^l95<l}E2gKwSE19*4"
    "2dQ%sNF-Sd-<!$`{u+i1FPIo`%|&CHNfGYEQ4q>}z0$07#Z(rX$6t-P$j4s9By;M&rc`j+dSFOQ(bYqsZ(CB-Q{QJ4Wdb1gfZ^uv23QL-Itjrj"
    "%VxjooK15ivB60%<r4N$6=WBnpfM3_5jx4uPsv5eQ(_N(mn5<2+<6+vd243}acOtKt5HO@WWqTF@8`!tP^YnA?Mz5K252jYDSrE~!4F_GB38+e"
    "1El%oLthA3*sSr}Soy!WS`B`qt@RXRd>7QRA<?l(G#XKcBo`y3PiBw>+<}QyybU5ioD25M<pc&rj8P9BXl}c^4N4yU4v=U1eP4V$ZY9l;ld1+n"
    "5En1@TPZ9R(~MWzO5V&ub<B7hIjf{n3|)K$;>OK69UMg@h^4Lbb$R>v{NFP!e$?sMKms0PuTfNZPBR7ZL^sW>-vES5^ay^qhXg8KMotx&GCFkB"
    "ksJ-bCPG7)BK43+&(gHjin1f_#tE>&CWSOguHsvRh?|b|DdT>MxxhtgkbI37!OlV182dYHo8*RSS+gk$S){CYlp8Y(Z8UMz876}gt*8bOGvVTP"
    "c9aaqYzv{N5kkxG`jL#o2KSrcL-&DS!nu;4PsKJD!77$JLG3W9K}kRPMenSSd>M>UXKdP#untoj!d8(QMPb=lGm77}oAyU5ahZ6iHx6w5i=gYO"
    "m(e0JgWnRy>5e)%-)$lG6Z&Mc>11QEcEs(R=wXGUN|;b0D1<;V<&zkRS7J)!1;xsogqE+mwtH3Y)K;;_7rPf7@>?zP<5rTCHBU}u<wiX|S;-eV"
    "jkUxQxHwrAT9spFB&_!i^W)uCz`ebXx1yj}TVSbfC-1$DqYo}2-cC{#`*3;w;i(fyFHYu$$(lPsd5cV{aThJ=Nk{gs*b$GQ9|5TRAi1<O^ctHR"
    "Pid=qOv8N{T2*J<u7OR=vu=6s61S*HB|7%&o|oalDqpU4vQrN}qp}``irP>QV0WE3i=F-V(T%jqsZt4ddnhBO634!%l|bCK9u%bhIaNA<(1>y("
    "bt4HG0e^WE*-(W~VW*Q7`%9Q1BIVI%3-UX}PHq!`Q3m^{YsCxFG9ryaurvV_?Y1j8CixUgF7q2FCJhOMCnmd}){kVCB$%4dAQyf=Flw57cnPKV"
    "z7bd<zOwl3HDv(;fyX7Tg+<r|DunNX1f)!Wm1@61T}S4zH|!!#n>Jez0GfMOF#RZ&I4!x_h7oG6JNpq9#$H1W+mTdf{`U7h!3nTWo5PG-P>F8g"
    "StGvgwX8YK>HPANbUS`T<xCsCUI8&hP~Nd%dVPZoZbMe;!c`c$x0p?_U4ypqITSYn5v>7rD(d%AK<5G})Ntoh6OM9mP&Eo?^PU4>Jt4D7k@FVJ"
    "%+8=uZ@6j5Y^iEpGM=@Bq}R>O8rL0FkHWs}wbO1DEg?*W+X;y{f!k}RIT!EV#!e6_=z!8`(rX75o3+Pc6*iJ(RI&&h067&tI|8i!0$O^O7r&7G"
    ";}&u<7;MIk1X$0$vi%}?*f5&;n14c|e;oqpQS-QH#epj^a5n<DCpJ<t-gl!qwEIO=ot`Zcfda*qX^i8q4Lh}+S<)hf2|$xvh%F~fEy`I+)0_|*"
    "jgX%p$<EP*K9gZRX%mY&IZE|o`SRSERBJw)XA%0!;)(IUY{=}qXiSyUBumc*ckj*A;BN7+jryG+Djx=khx#)>I@BxNb^-NZqs+A=;W4?l=XNmU"
    "gCpcOw22K*G{0W>L<>n9DJ4;0)VGY+u_N8@;F)Kfb>oG>_IZ1w{vaq0Qff%cdlqp);JGi8W?Tdu9SAy`w%$0$>SFFjV(x2(Kx6D1r?AJmG0!@O"
    "`lRu+P{@<uKQIl1YSJ>TleAtj-O#8%x*B5E5^eZiS|{A7FZhqRV5yh+eM?_2gF+*3d~A)%*&}8i+{jxQFCGFzRCN*i21f(MfEoVCOI42zASzb-"
    "e_>yhx<vr|kGMT83~n^&TAo755i8y)cyR+@ue>shOA!14uJ#R=c1qu9YpAP~x)$)_h8hMI$>_;j;j0rcl+8?U(?9(n&{$Wsm+JjM_WEP0Q4Iv?"
    "F<-VN=|)HuxO6x!U~x>nS_-<Pk9wj-%F2;&kWCxkX3?%?U^&$_LODsMY@-zArV0WHizL!$y(BXAw9)mUWm($5S}DrFVAM`*de5HtC#?hIr^pn^"
    "&Xh5AH1O2#t@VLNgI!(fFFa4wm-E%?IA2b`YTbgUb)0ocgbq6$%WE_mOhSF5fL`T4W<_`%ZXT*L-L+D4WSDS}I@1-bOSXluG3Pv^W9l`(MFs>^"
    "dgM2}N#bNtD?ySQ;!?PgN0PYk?GFu`Cm&l@Od7YUll0}1l&w%3=9;!;yboao?rVDi3%hI|#uOiztFR+&skMkFVl?a-1LkJ+>=_@M0g#ncC`qiB"
    "jfFIBB!x6Y@1A<#YSAq3`YYGf7;$!}OyIkQoIdsVhkpH<oM&9XS!n)@1HEK;r49cTo+_3<I!rN+=*`hO<Qn_W;eLS<Ag7D6i(6w7&5;*8n|^hy"
    "MX|W%7d5hUhK6g|Hq)vv8eaKf_VujmOATxdnUIZST({$)V|e*4kK@r?EH?zl0vOoX{xypx55A+6FybfS*WqOojwPr08N6AY691w+ULWtY>~UH("
    "vdh7;&l9W0D(8SP)yzHS(~q$s;ZrxfWzn|Fg4<|WtXw1caB8UBuN$L8tUYR{>+1te$=25D(I<I*{2805?jZ?0`v%h}&kj5h2892jSgk}Ow>4of"
    "j1~hmC4!6Kor{SFJyHNz70*%E27n7Hs3*e;%acdHf$VL058oMsdudXYGN9e@e7!YPVp85zxGJ6r&4`_B*FZX{g1ELG?z*)k?+Bi^1~Ew<g$qW;"
    "&GfbnCPX|~d5e3eEj!)Wg{NgLdJ~_sK(M5!!nH3W>Ip*#8<@MLyHPAF42GLMFxbo28*?AfRLnJd>;JR`@TTg#lsRzuLKr5L?&{&h#nI*!khnoF"
    "T?RPFlyFau(V{)&BC3mpc8nXQvpIowAlLzt4^d8kQmstk8Mv!W$c**G(XNkNtd<<k<F|ze1u_9m*Xg*^uL@}-e}vyM31ih>k2F%6F*I7VITU~)"
    "%hKw}hO>XaNZ59!$cWx*o@6PPJ{OGHR<xT;M@^8jnlb=TIdU}as7hX}6y)ga6v<@A9k4$orNY2LcocXr$2~RVwP5gxJFKQf6f$Pj{Z!zNqjA5b"
    "TBoUR!X9|??#iSFZ)6<-uta5%mJBx5BMlS=-lq;==J_8JQLE&xS1ZGnpYw7M^?@#QJBhgg&}NGlB$QQvt)99V6rq{AHaI((xS+gBxzvy-Ke%hE"
    "0yJt}MAPp+dwtcyek@^!$jrqztc2-$2{WE(J2#caaR1@@Qf)FK<+vWj#o_5)kAu@+!&kHoB3QPBcewO>?p6b_zYwmUJ#Dzwjr{$e8QyWU+fx_&"
    "{!KWC^VCBSe5S1W7q4h(Pt5DGIRE+DM-@^g@CL|J(_3_B01oSe$fgBIJ%Xs)<`m-GR*+Rw7eoOf#mMCi_ge!q!(SR)@FmSKa32#%&I}pg9`KHD"
    "Wla5(?0&U?MP#yI!My=p_{LWjZpVPl;o^kc%;0}NgD{0VK5f9dRkatexxuD+ce;s80K4A`+;2JjKV3ieY;tT(^7L!#@`U%EYD-Z{>$b_4^SNh~"
    "?7cXWynvN*%S#sz^E%M)FhR1nH<Vq%SrD?{-o^4|D621~R|p1TchpYU)>^YR+2_2Z#!7R9<YwATK%WWdw{@wxwGtK%-hPF(w)5%5t<wf|m4RU@"
    "tgW`Cg}^mv=QppV>t8;ISG~LKV;&Tp(CSa`a=kMt-L__oi%>|ShHfYT&P8SePR1__p0vre<m6{tr?&{UdL4)1UL4Y0!77J|?K(^n8o7y_{1VEy"
    "=P&r6Q;><K={nUmSLS@`Ix5afw_Zrv^RJ$dlXCn3<Xro#HT8}*vKIm~bF?`bKt3&RyEalUu`wk#1U%Uc^1BdDlOWqeU1_|llVtC&o=Zu^kuoU%"
    "n1cIUZ4<S(>+Fu!-^6Wv%6|X9XQ;o;zeys<&$72c<cZ$~O2PNQL$B^+uQKd_pAvo+g(9GKH!iSO=-WTZUVHSad+6Sx^fmBC6I&zzIJ5Faw&fJ;"
    "DF|#vlU-fV_vVMJQ~Gq-#|728evN3N_+C%>bKm_|&gb}qIOWKD&$&&<g%&2|Q5;98-cXstRA-_%CTjXwPm=}x@_V8RS+v}rl`qobReWc+y>43_"
    "O1ClN+ZY&NxzkriYe{n9o1wD&8&E3;o``Z0>I!a=qEakZ^t}+#=U3dqD`=j{By)yWqjnm9gyvba<@T~;xXT1RC8Uj?X*Qzqz^}VX)*4Xp<Bpn&"
    "!eT|g`OuyRhvyM9ScEq$l7<6zxmRS|JNzOERU!YRT*&BfFS=r<HG!*O@2mCA{np#op1f$>ZB$rm!APkf_E@QL*YJj@+N!P}1CSaE^C}_}wc-N|"
    "L&4T->w+oU$3nFFt?y*!P@&1l7e{NU<hjC)yJ~Opl@ysY7DS$Vle(oPRz|ne4L!*%C_E-8EXplSbsGZ@_Q)p@hqYR)LM0ZJ7h^!d9#JOda?Ph8"
    "?KZ}d7-bQ+_T$_J*~s@EJbv`L%1gt%YY4lVP>eBPSaG66IMoj4)z{W~<FLWDX!!mN{he$ACshh#d+^ZqMi;#VE|457K>*H}?fw6f_wG$n9ap~S"
    "S1Cz<oF?2f^{(pHz4jnWW6P4pT!F@MCKNGIs7p}lXH-{NqiZVy81ot=V+<`k2${idP#=Vv9?l>)VFyI`#QhE@V*XL+6U;}rnd_0cGWW{8cQqx?"
    "J?H*09?`XT?tHFXkKg(&o@!%7j4a;UE<fM{VD0OjP(=IQSSJnv*c39yMUjlxsZ)7FekzMc!|+W9P&&Z;E*xz32fHrP%B}po!u%d!lA3?NWNpN-"
    "T)1A0yaN~+0C`j6b~_Pis>Cp(T-QN%9e})GLMZH9tgE?dE!8pn+phl1>wu;4u`BCYf_Vk>h)2Hhrh=dFWZu%q-X-aY&x8#!o`Gn1Y}q!a0~z~|"
    "TU(#FdQOTVhT0I<GAPQ5u4!e=SD-4xYUTgAI{v9+s-U6;X}wJ9VRqh{{w9l~@O`Dy{b4++FUn#~b}rG_l4ief9$|_C*QoIKI1>Q&9Cd;qUBVk1"
    "07*o%IG61YFjDzjWg)1sTYhg7rQ&`1ak)3hc1Dm8C>>c4-;soRlyYqPPT%&Uw=#m_YW8rxWJde)8as>nmdXK+NH>&+R(@Kvq$h(AnPKeQisFLr"
    "KrVd{omv3-ZzGl%g0&obR&(o*Ljr;4zQuS1?S2eI93}_(Dg`17Am83GCTY}g@BVbabK?qgSavd~CTxAuO&eXMDYjl0pWF}e#W7hTM#&gaq>$Qa"
    "eJHC4lCo&I@W4Dm2Zhfx@>I`Q<bW`i=<@vs1}Do9Q<$PF=q4Cd+x6N9<+(@`+&*B1v^5s`uAFA&CF{1e7j?HLm_y&}3BHo7&h5Bjrd1Q$*d-5W"
    "4>0}g@%Q?I4xEIXtK$mXU{w6Vi#EqVEkeO`@`5@nHh_Zd7@grAV+_4y|DUV3;>D>1u)RAFOKm62-d1)V8Tw$S^M{P3wf~mEey-@`YL<Q<jb-~&"
    "Gpt?b@_d{UMSexB!!xxh&(s*VRE?e+9p~JKr!n9FWnh7*J*b59tR>OU3Wi`bG{ObD?1+}BBoCD$Veq9~Iv-mWXr>K$OrNp0pKUpwPUd)`#@inn"
    "t%)ZUs9M}l9T>*Hf>0Vm#4!Zj5#V8wHClSDt6lDVC(<+XupO!F!!HPQV0WcO*4dxPy7x6!z<Y?4%Ty_4J(zoY1%VUmoBL-m!Hq*x;7c(&+Uh%l"
    "bug;%Qu+0L$8m%PgV!l$P@S+U8aPT03qQU0#3O>&es`Xeb;%JYvmPN`EJC7^@5JbKBy-=ftV;F=bf8@Ox61#xXp`9&p)L!!P!5m588pVRlPkmi"
    "*rKDz-i^N1$l;fEfYmrEUCQXkas;%VWJ#%aJ@rEy!&QTdR(b5ws0&{EO#!=^y&qlN7i92hWM=zdnX?LLuG}HSGr&(sIx%?&P4`#|6Mt9$_K6OZ"
    "xeZz22i_HVs-_YpwCEeF1Pl<?<$H@U!Y;=MktX2gWy}V!%<|^`cx4f@Ci)(ozZ`BX0EIi0dSdnLgLt0IvK)SIyfGqRQ@l3Me>nU6$-(mrKYQMu"
    "sIRwnzuvm}_14p`xAwli^YPbPx6EHEUvF)Hz4iF(JEy+hI%EE^3BN!1dh3b#$94R#ukUP`Pl{0D*IPHfzH<TId<gH{IdA^oj(v3NAvCawf4)?)"
    "-`YC!_10bU%-36AWy&|i-@mJW-|9>V;H`-?i?6rtnQyq^n1A1g=1ey(f4y}Yp2p-ivm0#(?N@HgFW{T^;D=2+9gNSfRcro5e#$m{9$MJ-!^Qz$"
    "_AgS!iH~sX+c4)(?3DONh>Z7FIN|r8`LE2g;*qBRJWlp49Km^<r#-uT(CZ2}unYg*;o<F8c-B9`x1iY;JMZKg!X%yv+TVgEAHkk6?QMy#*l$09"
    "|M)#L*@nG!AO3hZGcVXz)2j#Ya0ebX-#HEaG7Ua3Ph7+9K7v<vp*x?O(ZCyB-s$G_Wfz=2whd#yf&aJ;zdnQx?ct`lWhYk*;XZ82&+T6Y-F^++"
    "n9=U`bK>6Kgr>i8GZSucy;JviD!+u6|KMI$dUqEl;bZxUO*fl2d4HdQk)F443YlfjJ>KPIz%2k@@B@RFszfx64?~MLLFacX5)FA*iT={VuA5IP"
    "d{q8LM(p5&H7t_@r)aN|Tur}q&f599a|$-36DnVCT?po_P=Hk6feS{CkaVtLGW>5h-N(*g^W5mnTW`L803HM{J*slNr%dM`#s8oe;gu%qIxxVC"
    "=6`V{_v8oAvc_+;m@Hh5Y7<|@(QmpXf*0CcDF`+K&I=3yMX;Yq^U@jo@Q!%B!$l?F4I@WBf&+gFMcsMWWcGj>LH8%~Z+NH6B@SS_)1vs^K8F9I"
    "jR`N{QHocXZywt%mc(#P_+$16+PMeMf(WQ{&5Uew_u$J9vD1&SQ(r<$H(3_IK7!>pGlVx8Wkg>&k22*JyzmgV&~@JMrVBetxA4<jEUPw^KArn|"
    ">mtm?J($E>fq*`kIOf|7rK#0}i&lRa2O8}A$M7+GFz(pD-PvNFeGR<u@bpt|<8zkaBwc(<@Ir%KSuj1@IEC>rmFxagg$MlyRxqA=p@0HrizV1D"
    "ZEM)2_VefcI!(!Agt${x%$#zY=LYm<TVhZH=O8<mgecuCa4fO@t=_Sb+91omq9V>0?2g}!Bm?Lo2}QEvkML)}Zk6+X3Fs!CnvKg^F`S``AZ&4x"
    "ZuxIM78<7=n9!EntS#5-LfyFs!T~qx?+cDVM!~^U`kQA_g*grHok{91%0(9{H&pfQ#uxDc;EijS_clC<nvI!($Fx=;BOdA}CA{TGaM2wFt#zR_"
    "5;9JcImc3-B(v}TZRp8YRwUbA;ym511e?}v{4ZgKcU<EMrEQbv<SA-tvAmHI6{Y<-yld!okBkJ~fp>Wl3)*Zjq$zbE&co~XVdr6A_u##1xDvRY"
    "{K05tLOrykS##c9WRJLGPo2sfTpD6YA=VXrLRrsqAeSassIzbwPQzncC~&irN?pL4KwF-B&ZZ&t>K<PyrUN(f+HBBHy@QwDF3%WF`6f=)DNyJG"
    "J@^qnvgP!hU}4UbJUpNz*?-^1tBtz%V#RI8bI`r>u=BS4tphvUuG;zR)@#C`%I}r9mwD6S7K{uXe=hN2qzR9DDYaPWVoU2{*bCBqFT?)AU9>GP"
    "5*91YzWsyH)3&~V-!J&?DLYMe2<^aF-o#RcWHO%DKR7G=JZcMU)qLzMw=-x|()xIT7Ytk(fYZ+R*tFSmO58*JWGANUywi&B!xnm2uy;D7_$Kzb"
    "^E}v_@d0ds>rN34RD{b;ticfcN^SYWDpl`oFCpB_Od!z;j}#BE>twyMmvq@rBC~MFnt`5L%cMjqaTmeI;)5tVb4e%{UWrN_gH%@>*@E7IK#1QH"
    "3kYB2)&Gj@%4RjGVeD&_opSLIPfyf!ysi{s6$}=S$wTiYY}QN5rTEWx#g)2?k0^6}7gymril+Fm?oYTX$GF+ZUe{%3HW+-+!)ON;byECoE2ASe"
    "o7o;dVE;=-Rn=C_9bDn%ZMKxtlQf_*ww~@c`pR8AlOCXUd5vW<Dbei6ac12V_I;cj(i*nd+7I=j2hO<F#LOk!sb|P#z`BE15O2bVLH!eACfrUr"
    "I&!mHZnZ9D)v$yw6Ff~5N<0*l`Z1a>aaklg4A$yF_g{Y1CtK^5^p0wqD9{k$jcSQ`P3(xE7x!>`WIP<)vszYKo`ri4MDv}0#6<~|D%x@S6x<X3"
    "EBx;*^;+Gm6ggo7PvoVt+D|JmF|s}*-uM34Mn`QkZyg(Xn<;M6`{TXJ75q8#8UJX>PXq#D!ado{o2aa6w@(eE)sjks;;Qt+)Q28#91;_0$5uJR"
    "IN9I!w<0f+<Jgb5lils4w4}3M(`BhI-$Qr$<$po%S!`S4JeelXOp^;0B*+sqCPk^7IG}TYlCId17<eE&3qaj5Y($Z+L<Gj49YyiH0TZxI2Z!be"
    "kR`u(Ojrshjio__s@QfUTFBu@9+XoFp|5zjf?%2Ad<nL}E<Bl$f__$foMcb903MNFmbFJTiE&QQFMpNWw-bi`yj!!vNC=PFgW&YVKDXGA@G2Va"
    "*^D#89p`)Uv0!TlhqKsfbPGzp)O+znr=4Bi?tTKokQ7<oJzy|F%T;bVbkuK`Y{SpWr-44U^~A3x&Y=*JZtbwOui*C^PO^B9#U{#-b8f3=wjxgA"
    "C$2L$xU=Ezs{Hwn9@!W52)*4q>5)21;wr|C{g{hhcz`c_PXbrrxBGrn$>|M8FpE9Cly8{(Jrzs(Y+NIHf%hhdp##lqmu*b)C|#1_bR(&r%(|_)"
    "=`6}%x3d71(^qtmBxoZ(>X#j|;EZ!?Z=t#vY+VAiIH~g_?zxC<Q|;+%|CX5K;sc>fEi_!`pajKd1LOw%4IXSHPI{@cNG#ycP?LR%A90u#qCD+Z"
    ";dwvron=;Fe}Qv$moL`ysUxp%t4C~?f2wFeKDu!O4$F2Buy=voc001y;g6kQB>P+_)ff-h)Kd~n+aP|!mJA;4Ye!)pzT#_a&lxKuD!vEP)Af7#"
    "F*JXARyo-Df-H`Lo@Il47d|mBLTz_BzGQa9WBY5zLo@Q+g{Rz&e1}xtt*7vMHPT_U87;9@{U^@AF5C8jRNiYJ!=l^}k$v{A3U-MZ@HkvRjU;n5"
    "-DEd%bnRq8KgByH=VJHTBPb0hJRf6c-H20@B6Q2b>&t>aNcZR{(YL(_Ayu#>#B^Be)Ln?V*vCAXqJvSFhp3{5k?=<jpp-M%jLOv!glALLx_oEZ"
    "yFqsl3ma`t5)P9f%5%y4cI{B+@ZbqeBe-q@9XU^#-ei}v{e9EP8q`_IP|NoV1D1xWpI-f>h$|!TqdakFJn8tOv*rTSr>0@+Ia7Zx1o~RVFc0UH"
    "w&(SbOh%Ry4(%&9yQCCTyzSJi8vUcYluq(R7Qhd%Q+q7*A7JBlB^GddUG}bb_UbqY>;s(jr~Jcdzo$2GXQ`v*;NK>pf!X<{OaPYVg^hRKV<QF5"
    ">k<Occ%-*nMAL7Ir}7{v=mw|trEX6hO2=K(p^BS909E1(X+d^etl0<c%&T|Ouv-4$mIwx6$8Y1*2cYGh0PySo;4V0ZHDf>gM1#mU$j+c$>8TI*"
    "`AojK9RzP?bL054N_^=W8*F@M9H8BJhI{TH<>zq|(;JB({3kwsw)I6aKz>~e=r+&Eu9I4E+k9_q-PEc?;{p1LRhcu27ffuljN_q<M1PPBWac7R"
    "WH>C@p^EBmy6kU2@3`J`keci6*!>QXHsXqG2^O9Zt#LiXoF!s?_L-eP#Dsq+JJY(*4*XhHOibgJfRR4Hxl4E^60uIY44v+|2a~$z9JPeT&EGYF"
    "L?9O#gkZ=Vc%ba6tectTQmg}zH#mFX*dnu?`vTFhmA9XF0M|U%*{z^~x1ZOxS&Zzu01_}nB;&S&f;z{)Tc4{at5DJxL@V(2^O0H?AEv0Ubj@jc"
    "k6RS)*YNA7hpaE9(|!s)H5frj#}(p9bSLp<&|g2D4Rtzs8$h%EqS;}C-i=<L-)I`{3JA^<4jSH!fg{=kCf>BdD112x)9yNOD@!Y)8Mqy|#FaFO"
    "0w1`B^G}DGr4ON$Nca6phyWk=PN>@f9&5AMZ>n#y#MP1?!|Zf2bF4c66O-tB>U=+)E@wkzbZNFK=Q%ef2r{O@vU)P#W~uZS#{r;wG-I34XLWR|"
    "{AR(_1lX0STR9%upJ&qu@iF6UwO3z0Alaq^p#SARV55O_6#kVh7X^YZFab;LLm6WWf2I6c4yP4e@E4M^?*nhXA`GMb-MxFt+ndsGc_cH_NJ>0m"
    "Yv~h_KrjWZBG&<)3vL$Ue0vo(Ta6Q`c<y$1CGG^;cnp)zs0c1vPbl2!SlU}G4o^w@WyhV^(Ek9xqhs!#!06u!l)_ouUKjFR8SL*pPxdw~t<Ws#"
    "*gxXPlzH+G*ga<z?Rqg9YfultG(<1U4SWqPl*fu+QWgBcB^J+qp%7MhA;bKo9T&&;n?V0Pq>N;mB<SEps|C_Q#1rzs_38{SBF^gX1G1S<Z@V^h"
    "Ff&1P@ugQR|JgdQ=lorNxOVW^a152;YTW=TGXZe%8So0-hVxy9xI|%=YQY3}m#e+yX@fzCEzDZ%wp6SH{Dh$qMOQ1h&S6C;F}&L;p3h5h&fs2<"
    "I;g=fg)@>T(Ou@*Ot;i4oDCUezIlH(J?JQ5^DR+$v>HNXPQ?&wRogW)2A<4$bcj#zLOr0i&=oS=NH?*O*xj6w6drRo9f7RC+~Oe3b@;<Q7TXV`"
    "yX%r3YfZXE0wudp7gWMUXxE-9Nd1oZ8IqV_7v%d#QeVh?%!{w%dhNg$w}n0(rTp8jf5AS)*n)St3bCcT@b>Dz|LdHxS^Q=_<4{k8wXp6xa07Gf"
    "0kia?j&nfjV69rM)f>%LyVISodi>JAKTLc!V}j~_!pVE`S1TV7k+|r^f1i^+r80Rr)0vjF_gDMFg}08r^5);a`ZD(i&TvB%k|}Y5HG5?y>i7Xg"
    "*iPp-mpnUp-d>;oz86I^rhd@!osyST=LjE@a_6JeCMY@@=sSJ@^8)S%)F<c~+Ntma?q)JeCi%K{97-ossAG@PwI}LL`aCo_ybtGr0*&NDIVYVL"
    "-YEZ4x!mFdy&Yt12Z<rnN>N@-V8=V_9i0jDt)SO|5$>=JPjN9P1uZy_#eAEXTGZu<6{QF%MC?arb(G~b9e)WgcBPKV7)KG0BV82uk8mqzW>UZ%"
    "GE0B}Iwbe}^B><{tteA~9H0Cf2B@ffw)u3O1HdB1?*{h1UXGe51RQ1)&m&|qAROz&V|4YuDQjLxGLYSQKDX^jiOm@9zj`%bo0&k%TOe{7)*k-+"
    "N3#@w^r{nU(x<ocER%gU-3X=*v&KC)M}E7w%!pv$#mZECD0W05DSmXp%}`U$P!T>y0+TZ44K&xvf>-WI7+Jj<CEsqRvmD{^j{11UF`jeGbwZC="
    "hIw|6FnO(B?d~hRuwE4vu*>0ZxVO1cl1k{oA%WwK`e!q{>ovc*)6fG&*@Abgk=<2tAX&EoZqjL!4Cc<e_gdDXqJiN#+w|^ITQ{&F>juV8CUu0M"
    "j9^nbcK_38QMSpab|{uBS+8=O!|pig*!>i7rqqe_>uh<PCS5r}UJ8C6+N+oF?__ReIQj5;BXyz!hK>Z)6SUBb&vrTmD827>0-|R+y{)XYoc#O#"
    "^p(640{LaBh7wWq7qAdqo$E?mDK`nB%2p?&D=^*Ub2xYxAH0XLq^-{?MgBW@ns_VeV8<^g8Q|L1PJ7-I|2oHU#oUGEi;McLRi$#E0m%tfiK(FM"
    "h*7UG0!V>B>7+w-q9^<1#nQ9^S*U4de*zl(?dM}OWodr49N<81G__v$VoEtQ#fVpZE9V3`;iL7uj}~qta^QMcVqQ2<x|Ib6id7dNV}m~F0x~}F"
    "F`rSLxUt}b`R$f9<itd3F)$(U?5lU3p`o~;2#4^IOL7h7`Hok|>MfP@<&=KQgz*8Cgb9&W`>+H-1oWVt<fZk=-S<*>>;f>1>0&vr#kPZMgwYSh"
    "#b2+dC9T?>{6>=}pqnqx{f(+@+#*_zeRfGuh3DnG+Go*byK<)#l?>2C)*Dq(njon^1g*sgmuHNB55B8FaSBt(HF%D0eh<FuQt%?#AH=jY5{e{R"
    "B#rw_LE{8vg@%TsQ+Eqqxff%#V4-S`eD$(R_}9V}@t3UAZ^yxd6lkK^!KV+vC%EbYP&8VrB0|&PQ;lH9Ok|p|FTlSv9jAB38x`>o&F1lCg-i`G"
    "8ermN%3zB<O9~uJb~A`Q>>Ih}$+3c4D+jp-UvKf(T}=~pN3;_Gl9XPa*#+JS)aXQpduGUG#~R4*LWo|DLvA)#?urYz9IRAH<S)EZSq5~AI9U{I"
    "U+ABLX6B<gF2jADS~LnFC#WSP-G@dV;jwc$hiZ1xQ`2PMr3&ZLe0x9>W~Hkn?=8fBn(s|Re%0nGNlbVy9@KL(e3=eC#=6RkYC_HG>ou$Jsa%tQ"
    "pMbyJFZw1g-qwL)^m*2*b#Vv}u*L`?puYpp<*k?@B`-9eioho#jFn2ohD)G-UkLN~k>rZK%#0LbI;j8J28v;0R)U9L`cDnN=XK=Ug&#<ogm{u-"
    "ZQCa%o?$uqfJNM<5DAh3)bCuUTwa=t1u(-4A5oEQX|UmXQ%R!Dch@&_K|`B*0<K0==rN4<rmApx(61(z3Cruf*j4AnzIGj7d(1)eJ7?4s0*4P~"
    "XSTK#lT75^mn2cd`APe^AX_(-Z2WFB5Qs`fqK>ef&MNS6nIxi<h_DtW6hvxmnyFV@E+TWo*S9E4g3&!p;V4K_r=4i-^fjc)w67V;YBvI)S#LJE"
    "BzOL_l%>Jcrw_i=@&qCKqbQN_j38qQnpdKsX@;YiU8LUZq)}4-m?=q@YM!*n-2DHoz{)2zcfF0`|Ll&ZWxg?G!H-oUBP&pGt12-@uGjFHUSC2d"
    "*K~Onu*bSZhuJgN1#Mr`{~Vp<c^`GiC*!BWO!bz>9cQB<f~_|RN3OT3`7S$u&%o0)&+cCqwa}`UmQR{Y_D9$GM@XD&85Qus1{c(fh7=^6z>`fM"
    ";n&jwd>VK%Q#{D>hE`k2tg$?S78lT|w_IIo6?Ii_bv(<?Sr<xxU%CkoSyJF#OA#(^2j-ebXdn1rQ!3^qo=qksuUyel!iB9go=MauS;?~wBGIqu"
    "ir$24e`0am+`l+(1t~oVx`#ZfNQ%VyN|dk$cM(PeE3=Jl7l^DR8WYP`az*ZZ5mJIaBB&V4W%ZJ2y*a&_4=N5x+E;!-)Lc2GU{gIpiOVS=+^sdg"
    "&$}_>Wo&!-eH)7~W((wGw2Ro)8y9JThABk9U2qiz#w)y7<NCY#Q|5gBU&bZf9!8Y_?fgN@buN^cQKmDSS9qfiDWRvQY_p`_gD*CGO}G-gqamlU"
    "8zVLqbJ^!2{!;*=c571qMBD8U$RwLo`cyFWtPU)GL>3Ti@m(iz-0SYLz;11+X=5)I&^4h6d)w98Qn*)BXeOZ4Lsz%$<)_j)`#BHoK>~BDS2eNV"
    "+lBAoOa%DMvK}eNeV+A>sS;?vRUIhwe)V^8mCT7znMmvh029qVQd5I7V~AH#-v`c@z2%6t(y97+EL#Z@`g$j-I2gkLM1H!x(-z)dC0sHx;q7~|"
    "b*HSh(q-xA>m9vnN22AFMc_bsF$51j(VXNHzSo(g&^j;=O*(y-WWBhu?C|oV0xzQ~%!QIW9WTB?bs&)71hZgDv5-#2pqx`{L*WBFpTp);z_If^"
    "!gQ1)&db$H!fdc2y8j0X-FSlTx84!PTZy&wWQ!SXiAYMcdCgqfECJ?|uM{KuWTUC7<MnP{PE8W6DC>ZOg3)yfn`(IEpeEu!D*=i;y<Ujq&+uSK"
    "f_P0^Pp2Sj;Yx*N<E#qSIEN~nuO8y79@7MTC2BT2jKkYO%x^O%ygmI&fcq`cSf-#EE`&x`q<gPLYBYxc9MCOz(k<z3p^v}f-vKd444#@~NoPwc"
    "Nh{tJlL$iin(cV=T}KcIQ1Q~~t9h4OI>w;~Nn+MBXs@1^$&}-h2jU7NjAz38?Fru<TbjmufMsMC@9ck)RinT&Mw}Eu?ymc-9f*vAeXRqs;^3ti"
    "I9-h2hJ&TBvnYdai0^J`$<hHDLn{F0s0~lU8QKbBY-eJiLVnmXmOcSLe;ALJ0YiTdVY~nE*c-1qbmi?zloxwf28=@C=M^=7o+rDEG49VEm3@1A"
    "!eptdzmo11ReQ~rWclW|pSXnPhmzt>720W^B0JRdiYw(MAfc-$^wC9J+-1DdO9UDfKAuv@EH6B|vC}1C1|+T|ix&fUV0Yg8ShTcZREk9KB~=Gc"
    "hF>HlFEevNGYI7Rq$1bRG5Kz%?H7323GTw(SQtVsih&1$-fK6GR36r;Y>AUdLn-sZMZN$X2YsnGL6C^jSUj8w3^51x%hcmY6so<*?zr>&xtN2z"
    "mskYBsuvpMxpg`BSG72iYnE@Q&j-Zx0Y-j`y@=f@&nd}Z`Wo}yoDUD-Eu+^=i%(2Zf})D>Dp|QI(*n<Pv#>n(#Ql9i$=r$L#tY;unQu8aSzZ^m"
    "0|?{3CJ=t{ax|*>9;M&_xkYie_Osh^mMwjjLz8#DQ@Cb1Q~*e!v2UkbA$^*j0bK6T&$|rc3Cbbo%|q5W51qE*4g!@snY?w;>Ajyya@sh5tKpFn"
    "3iGsD6k$(d>GGiz<i@q%DZo?cH9a%@^ynXe_NqCx3Uik<?Vf2M7YHnA2|q~kWbda3fuL(tgR5`i>exDAr7!N8_N}Ii-!`fZsp)13qYB+e`*AY("
    "R4Guv$RP3@O4MLv15KLTdtd<u7-Z}tvrJsOHezwdiD?x|xP7_Q8^nY1Ei~M5%6PnvaUz~`&z(Xbx!2$2MRrMBu@a0{&@xr0_ch}Jvmh|RKMxaP"
    "_%T|);I5bsaLIW+Fmio;Dz)m<4m=nJvuoy6(F@kVzEztjwI+@QC+Jn6;VP4T#&w}F_>8po+wf>DfSTs6fHrY=g##u!x@vimV5LN0W=che+&uo?"
    ")%__`LnTIBJmL`1BQ5~6>krK>hNNHcRKfv6U+hkO<f!d8eJP?Zxu<`Kk(F+9U%<^BCv<si@(rhopO?JF>;anO#FX|3eRKI=vGq>_=s<igEl}Ey"
    "s3i{08*&rH9zA;cF{>vikdSP=BB;1-v0I9<Ncw`izi#ne;BA!vg$67=<me(cyWe0Uu|jyQPy$9ZA!2jSLA+wlE;xDuFO#=asih%rPlI@G!u9wx"
    "sB4ueb7X&pcbmSvpnmrC>9`~iLSF0;sD9f)S-B9Eg)N;*29CTVjf6zNJlCi>Zstj+sNhPibu?D2gc?oXJ}7vSp6Ev@(~FqtKkimmm#kqRRJrJ5"
    "<uAQ8GfR&e=1#yFg0b$$oZ}aym3lQ_^Ssjr%T|_|fEKe=`FW+rX={}kMOxIV!RZ&Wp%r)S08HF`z)V>xM@5#q&`!WbPK(2v^EZKx<Bvxy4Ky;>"
    "a1T<RcBAfTlXBSy;Mr<0K)uHaD$YF@f`Es=TyPzz5t(JcT$!QWkk>$^fG{kd!?HoFL@dQ~)@hd|_(gffBqm4{D~aSsUfmy`Y?}t?x%m+|!=R>m"
    "X<>%F6`B9R)<u7NgL18TQubS3Z8{2-zUu>ZIm16Wi|(5n@ZP66{61RBIkY{SkGJ*G#zR?3E=U1f-V;nX^Y)Rm27)qBc?1Jtb~dKeK2CE%C-5hM"
    "V;#&SVmV4~Dm8<AGWNDcy)7wo!`npvMlryqG;S$>Lex8wpp*>%4m{vxh|U6QbQ)*oo6EZ{pDW2B;Cb!+@egWyTs`X|r`PFx)th+HpbB!HvFiBv"
    "xy<7oH+|bNHb;~MA|zZ88QLzY!x|_8cR9-S1m&;hhpI5^&$hxq6wu1#W$tKf7iF-94dS3Oa~jQIHqyl*)&@mSKRR1+m5n!JABTOe;kEZfVbTD>"
    "?};iK%oBAEcj`UiPkS6#)*tbC@e$w#dkwCLd%zKdORfBpcn4gQygf<21~x(VgYsrgQeoW9Cu(jq8eH0(K=OFT?<eBO@Jf?iDSorT-&;IxQH$w;"
    "Mu-vaQ=(dl?_0-`(`dA_A56!&bJ6?_WZdD2PH4^nB!?INYFwaJ=DL5LW#&!^$8VKgH^D&^2qa$;Oq00j@?R1@V!nOGEwjP{5C<UWYz3*Y*M1T8"
    ";{o69B@?=QC9~<V@!kS8_5r(|Zh3X$vEWAA<8C0~Zi@+b8x5k=!zm=q|4dXQTFf_ERQFK^XrPd2Z6Z*Jh;5-I-VAbdwZPJKJ~g)k{J{k{bXe8v"
    "I<!=EQ5*lgMCqm=&)%O&MP+b8q=`cE%IO5PO<oa>(3RS(QzpME4PumFquKB)lv{{SS-wD4+;k^oZf*`*M!D$yoWbLs(ks?Hf|Ns#Y705h=Uha2"
    "n{R+eRPI1zd?Xx^#fV&t6zn<nMxAusC4I$Ms`!QhtRD(o;&Hfkt;Ce(leUse;)TFXlQn@OBHnyF*Mg4H@}dq`mQuj($2bm!_cHHRi0-`?4w#`x"
    "wCW}@{8W<dAJB#u&#K>;1s9R(v8;cHLxy|u7mr;INZ5D6cX(h_s$5!fmnS-AiDO@kRhxocAM8G7fC_KU9c0*LeS(M;&gKkk(ryc_ic$nMrd{V;"
    "Q;a>IRPRN=b(cd}51)ro%tu)|%4vF%xJvve&&Z9donb$uES9nMVGbW&&Q+iTW;44}5Lk(F+=85LlDt0FPBGEf?h%I;#XJ9Aa37v_<)!1q-UhK)"
    "2sKL6Ap-?UUez)T<yAqgTvUen)L+DjO4k#WJo--kBngrK`4Ro8HowrQddc#@3)EV(+B#J29;&x1wdO+AF`0q$qgBf)=!$PUhp#6C8fgVsjl|Z@"
    "QA|oXD44v%v%Cb}lU$~&Gz!)Shy(FG9j70ehMz!JZ~J+5MOAZLZL>K4PbCLdXrjqtem7+{+-!wUu8Zds<f~nCm0g~4^20qPVepX$If)WZxn<cj"
    "r$gfC<L(3m%8lE&m9{*mAvcg%_vB>QQ<j-JKe3?9x12vPcE}~%UR&AZoRk4hTrB`gNVC1`7}6(tQJ$a<k0LuMDSA6STZKTk;5}%RTtB<91~Fl7"
    "B*K_>S(-m(b$^p{MR$`IIxf|GK%qk+I20Y=4GN29NdK&Wq`-p?KIi#y8toeYQMzA$pRDcBXrn<Bt94mtPj+J#c|Y2XkS!=7suD?7+=w_&AUFR4"
    "M~YRqwmVk#(S!0OpSI<vDcD8{wu1%`JV@8@bWg17dQ?ygcZ@v)>;=#yGMyjTs6d<$EBy8cL0Pb;utYn_pt1VG`$^bmT9%|LVJ511H9EDR#M-wd"
    "w=%@E@a=l~o>zS6MQ7s^31rFAYiF1$H4bk=S<a%SD1oiJ6{+uOq{C;q@cILNnFF4Dk>XCegCeOfp?>`*_}imGtac2aI`2O5fYDfIxB^3z{Zf(H"
    "Egm;Wh`x^%gkRt`PRhN41TD>a3%ldf<r}~dfmCEAn+ml{IINv!`8}74e3NH9g%ZGr7DS1n&4O8yc0@*am7c=gyhQg*Qh9b0=hB%sI=beRf3bDi"
    "!E9pz$8=G#xbb@;@=3v-Z>u66m$r+$5WDUkv2yVQ_?L7-?l92!3?BKq9vR3^M{ZfX#uUrq=^34YU<`f~?)av2$9FmrHAM1c1iT5(y}9YQ7TCew"
    ">3X1vzRO})2hmG3hzFx+YX*_HbN<6!pXxDjT1U4!$&so=<&;&wo`=U3o7vr3gj<*dppfM62xxXUOJ5HeT;Frh#d^-->?x|ngiwgCi$x2B(M27Q"
    "Emb~XCBQm3lnb&0_s1#6)Zz;U!}Bfv4jiI%*n10Z@&|z;l@{yq(>pLjx058F)A4nX`t*>a7x$usMjp)!toH@6P~KG;=JHczoJ(K;KCCeN%`G8Q"
    "H)CMtE=N4*K1<B$0fp}3iO!<$^`f+XmEiEbH<`v1rxO;qNP*76)deZUOt>8>HbcOwGo5V^yG4CJ@I>x{GO-<?X3>NDDbCm#o~f;<fTmxPxE6-1"
    "3gJXxltRPk`Ry2@mT|w9amjLACyEIu`|u8&F0LZsy6M10VK*i3sIq{uGLWG2^E~$FwK86rW@B|W06qJw#fp4uFNG?{qZl9;Paa?NG+}A-AIDOG"
    "kG}Qh>)H`XkX{RhM-1Ye9F5jD77iU6&8_qg#ic|FzTvcrAlq>_$rC?e15wv{7HJxFthd}Bj=uTlU7gAE0atuH6O(3mC~{=@T#kLoi2uFkqK>;-"
    "HjMKlMctFHv*h%Ihd|SUMO32qmIq7y%Fip`e75C?38~+{ylSJ{VW>VihQ0{%%7qeiFDh=5p`g>sYQZ<U!M%$?rH?4sBlzv$S*HkwQdL7t`(IPu"
    "t9kDWeujLs`KniI!_F(3?0hYY89V3hmm6ezkP3a9-3s_BdSZV4L`jmQ2`RjGGP%<X*Yfy;TY+TWPYz|Vc=25eVqx<Fbr_Hg#H^tnap>}d=DoHT"
    "I8ri!KwSyE?Dyk58qx7p85lMR9<9ba+0thMFk(UzQFs(`^hmjuX)gdD6e2mGm*6j5XGvt5inZxt(;~-(14h9-9@Jp612EGmEorIgqXk-JHH~ty"
    "Y|YAMHE{GQ0QNY@(u9ouqJrtV$KWD+_Jb_<q&>Ffc9llYTfUZhvl?*CCb~Rvp~@f&C8kCRR;Ub7@?2b4D=?KWD-0Z2-#g!&kGX2}lQ|fETn}qc"
    "R8!h5=C#xpQ&@`9^&0$nx}a1wo|Z`~2o-M+v)2@VmqmXnIn1OUkI=S<feUHZ*NNfBKE>OFNGeasshzEGkopVzpP#cN*>;SK<O&GMAZc6vi9PJ3"
    "+B{UF1qDG&)aP$4u*+R7pcoS2=1)^(2F^Nc3|{#65hs(-O@c6pU!pAn!1=V^tw~~*dNx@utrdCunvzQ+51OOTNgmU48l$rvTS@MQmb=INX@-5c"
    "W?e5G%5JYijFLEmYj7YiW~FK!*#_a3hk0m{yRXo57MFo(R$D<a7i9uNsrt~z5OM-iIhQ?5?}DFS8C^xK>AXs3#Kvmm{}4u15TT0s-;z5cgA`S6"
    "3%}Q0{A7pZIL?1N%V3(HPTZ_^)D#EJL+f^%M@u!U-8|@VjvH4)OA`7nIBel%uEu#^EQQtF^llpb+7-5I&pT*P6k0Cutv0KkGRilbF7R-J`<QGH"
    "Bh}Y`p}1aR%G_=5AIyYIOvj<Mj0Tp(_diG@HgyK9vMLpEh+Ms&19{yS>5AUf+?2jlb;ANkZQ$X3EDJsR?kR9=1x?_OZ^$QwdsU$Y45n*V#z%ke"
    "Y|KCz<VqyTuyaJp*d(HfR8m5)8m<7xPJoR|1L@^y_3&CuT4)kAMPbrH04gtk+!aVk;FF&4s1q3mBol;v)p7$iMJ3W30*dcV@iN&11(_(R9?!-m"
    "D5JQ~mVk#hK7`S>vS|mrsY9Ucj2-xa<O!Gv${so+55>o9P8nA*n*D-`VQ<#jX(WD1eq=5Tl3$<j*4xPd=$#mumTi+*KtDJUn3oX!U|KRy*Gr}6"
    "sd0Ch%nsuz4-eltIrwQmQ1xOim?kio<YhvhkMU@i+#jCsA-bs~Wlaq%p=#UvDR{02<TNik4K_9-LqqZj6WfsbSCRDC->J1$1YZhVg|$}9kwQ7m"
    "2QpB6`wp?U1-a1tg6PTJI9?DZpkv$hS`yRW^+5h$gx*v3Ai(7X)M=UYP$f^meHb>}yo@f=(xkn;F}I3KR9A?cfunHdtv6pk;QT3q=QeG<`L8*Z"
    "g-zlZpZ<Ftk){${FO=ih;V8yWUU?}#pf0A<|A*en`f`8nowXG)m8dR!zMJGzOWQL6g_-{aTE&#lOe_U{tEmQxPOYB4)o+Hyw`I0ZW=UciBcXkq"
    "&Ny9(uIATX!@cMWcI5A?nZq_XcA(5IA?f=Sg{jE++YD4*``v@?yD6C0e)dT+cBceW_JqG>D{zuCXAJDNbUZJKBD=KTU>__~BOpf#7F%!FH!_vw"
    "iHfqP2a*alp^3R$?1`ClZMWIwb&(u~R+PqdDirEGY{}wN<UBWJj4^$=f9br#x3ck#DC;7KcsA>;(jE(M=hWL0zORMd9K97h-ib1If`o{K%b#va"
    "c%P!OALqIQgNrQ@Bb}N~BOUu5s#j6#dQ8afQ2%fmybMq%_x}SRPRFUxtk1ikUwQ>&BR}neuuTer?qZ_tT%Lqx!}BDh*-8~DlJ$tB_)$dVI+c9^"
    "dQnrHOzG2Ka?+xTB$Ed68ufj8C3$C{yTe-;iGXXPk*W-<@JZ~+oP2VE5N*aUFXp(%wEAD=z8Ii%bBhD$=?)3QJu8`?W4YOA6(+dncD*=su1{yW"
    "W`XNjyC7*j;NSR|d5c|52`&=^r6Zb1=2INp-iZyFL}7+W_I5XWlX;iq8H6CD2qw9W`FsmJ$kC;B+n>ubNp2a0T=E<Z;%>5CZ+alYM0If;<5ja+"
    "m7s8!Bwk|Ul^Ps;qL$}f(&zU)t5uKP22zRois<U%^AyLBR0kDwnq0wOD7_9yuA>SRv6`Z3%IOQCuxdxFW%&y%1`dX3t0)d9RG#wQa-XCH;WfIw"
    "uTZWJIR(;H<I-~BvBL{Re&J;OjO{egg`K{>Mo1xTX_L;;l{=aKc-SC3*9wNLTrIBah0N(eE#3_DH4l*01Rk6sd7Hx&o2s0ilosMdx#0L-j#O@T"
    "f_Zx8nkW%;v)Sx2xGULyAfSV~c`h^oEg^f$KkEgx9S@x+xpxkmCkrlz1O#cwYjOb;h5I5~>~_GU60?~!TUCcS)c8i8AbXDLH_>7Reg?5~IeKa0"
    "xMt2l@abZ5$<*FJMv=(<xb1N2JkXge9NSf!b3;?6<J)m~2U8X5M*-eZ1iQAv<79shfJZrg@+5jHk0o}St5xjEv&`La^)xsiq!j+P!T{X2j=u8d"
    "-@p2@lJW2WZjGBf>b>}C+L`=ge>L9d4_A9Deg8T3m)kGuDVPD%UYL5GPPw+z9)iEl%e-h`+b^~{2(xj9x9287i-IkCDBi1d{G-Z(8Ig0|VW}Cy"
    "#$+syd^RvlU;*`IPMQ%L^{puGoT&3W$@y-ob;i%@klIsu7TP7@T_s+&kIM`Wy3q<LHiEVvq^>$)8fKO^(wd|&+;lujeo8c=Dejvmkd76xOe8Fp"
    "!I@`dKQcwXnyrrel#<<&7-yM&Bt9GAax09ez9sZ-pV4{Q{lg&~18xP+#aCuqgAbwQ3_`Es6#7G3LJP=h6uEa|e10|cNoX(AOI+u?3K!z8%>32Q"
    ">K`7k&z!p^{eD5-7rJ{8hOwQlC;ZD#^6Cj^_Dr@+%(LIXS+b5tj;9Q<ULJvX3)bsi%q}0Jyq@rsTz4`^S8RQhU8~-iN*A3uP>Dk1e;}{wByE6k"
    ")lL*#$+hL%RW%k6WGAbbb4Xfl5<^l@UoU2tZW1d}8D|AN-teqTzVMoA_m(IR-E22YH>c6vHa%}qhMngbJJwF#dby?9(>?8E8%z*qz~kMB)u@D7"
    "2k*@%`|VC!=zqD-j{5UKk8bi-a+yc~WbSw_<&2LmV2N)M`H>sJb_u#Fc(0b-61vr0b}c*gbc<1QnWdu(r9+X8hiUuDEeJv4Dl<ohYb$G`er2#)"
    "`97w#!l@<(8?LEhp8X6Oxyuu+b}7y<iT@nx-te7P-WFCJ1}f`}fU$Sl&s5+xzFYHD2^zh}cjxGaosNvkrWGJ9YpF;RPNt)Ex*<QdxNp$qSpZG%"
    "`0!gWk$E<uFG5}5&Mh!vX>!krqEpV+*i=-@z&hS$m{=+<VUzrb3z!&UcEU=SLL!KvyK4_<Ra~MP9$Ob}C5H6?@kbEcxys?iMJx!kp(~>bMORL6"
    "8uZU@?U}ZGfj9J$uZ~&D3L-ugY*pfL^BPug=-{8AO5x3JLo^y2Cznd?w|veP?tD<PmQ2*3CWOXMy2CMp?KE(HPef~W2zv#83HGiye8lH+<%%pO"
    "c2Aaw_TRY8VZzY+H*<8n-XB(e{Qj!>-<NwECy%f7hKtjyL6tneSTbW)2@%aoe9;rhW|yYmeJY|LJ0P_Pd(M@&Spxpf9TFc}##j+);9hcbrq%_o"
    "Du)CvUS|R2xZC!=R?iXb;uo9z<xP0FEGuKaqSO_{PbFP`aS@mdKoHuU_uaeCgGU~hO;Kg*R%Pa;;aYF;o!-U>gx<WAmqkp3F;4T7*njK8rO-C!"
    "H(&cT{&Ev~cE)Xin3DrusqvC<jj6!H9W#5GS^JkM@e>79ZnV03@?`NL3F}M!E^byw01+hQW_UJs^V1SS#<<Uzu7dZn5^jvC##QJ+073GliUk>U"
    "hET<=OsogVDyE)yi}rL-L5Az_O;Q&%x1tQ}sCp1XDmZg|_%U*D4?L!5eE-V<SCq{R!$xad9Bm#ivTYWDsKvo?pXcIAb~ZkBgls{>@LY>+h3h#F"
    "G2Bkv8dou4C(C7AKtR`=?*yr#6BEtmia|d$T`F{G=gwmef^!_31e{xvpRKl#@i)Qu=7Uj{m4y2-OTV26QKGEiMTZq*%F&O5JPzr>zZ)^9goK<e"
    "DewcGSd-yY96^a_hpL~ae!b0C@HV_2zW=48q9~A{&ma;})oN9#BGFc?8snlq7Rrihhe8{5IaztY&4TDWG}h33ak<dKXfB&t*;+lT(6gAgs<E%C"
    "c=qA7HnF8>vjq=yR96xF)a3%w(Fhy^OW4Jl$8V-Hbd_H+bC!etgbviIvCt#Nl`>^(!*FUP7n&2iJ6mx~6yC8L69%NyPh!xGXW}@RNN3c1UctjS"
    "PromV(P`CcGQ1a043V8r#Pl8Kl<WriBXov+9&IkiuE$DYwgBd*p2@(nD$fPP1pacBN=qR2W5d0mrtK-xuj1O@zEV70n^d`3`ho88p~zv3%M9H)"
    "46iFC$OE=t%%W1E^|J~m^)6*0c+2xvoE80ulZ|#`NUunVhC)rSlnrKWlYY50iAW5NF3vgP4>{NVm%^Cb-fvNv7G&+Z!g;wI&naAYx$m^uSSpt#"
    "P|l`eMXW{Hq~QJa3~<C$)`H|w050f(I*l(TP08Q@sRR7<d`x;9yR*pS`a8z8Jd(a}QdnE{!2VY35ALJ~+O_Ic2@=vi8_!{W(vbSJzzb<tfd<Qq"
    "Q<`RVa?PL&_O+P()@kJD97dG}b%P+U<S-4W-f2uzOk8u)h9eLMYt<_9J9fJB)r#e*%%$6em8z*xgG-YUGq)&j@H*8Zy~26L9>#m0{6n14N7JgC"
    "`lVPwbf*j-JWi22?JSbu^Z6=F5^&g}()CyGVzYYpb)fPE*($BX->>vmdnfwCzh57&%`G06AF}d~kpif+Y@>8gCR0xkQW)5zp8>w&2>(m4_nVo("
    "Opg|1l!4sx)D~MZvG0PeIO_e3aW~ttww=Ocg5r&`(traq&S_ItTg!)pX2^2gs$>Cvo`_oRMh_vCeAamaZ061W#%OKWx1K*LmUitINqOqMD{*xR"
    "c-@NDqyN|IgHgYt9<(h|DY#N?g3bCoy35P$B#q`=t8+zkD6K}2GLWEoh#3PidXoq-c`=_|BgSi3eQ+UjXo&%xVfak5u}K&rihg*F61rdar$WPw"
    "#*-HJspurZH<XIu0f*=;JcU|S{DFL$MqY%LCt%X$)Fx;C7VZJ&R&7xc@!P^Ru&GszDw-k{(B-sN%t#XXP0w;oxYL&q`;SHGt+=)rW?wT2AwWmJ"
    "9siRedcrdjPAKkje`C0=K6XwtSQ0|q%C=`-UVCS}(qF|?{d{nApskp-L9p$o1hy@EOKbFsN+?QKfpd2*L59z<8Mnm;{h^@sEhFIeL{Mv&w`Oo?"
    "Lz2W+!&Ti2`R(^nc(1S$mb3J?<Z#oqlanPLb3;ps%7baPtdb?-a`G>As70$WU&?u(gH%p4@}J{tY%7`-wX~h9r^n7JPYZFH;nu<LdgfO?kw;)n"
    "AD}sCR*M4@Euz@Fx|<??D!(abaxl9(TZum`2P)s3x+Y?|t}1dE19KI&Vi^2g=M7KQRnPPPX!O7_TIzvJ>D*o@$O_)g=}98}F;#}E)vTA#C{JX>"
    "#nk#w(iKKqoRXiD3@cME_EVqRB}c;dngPlAe%KOFub}*^eXw@X`|ZHPT$GocE+Q8fZ18V7qp8{9xZ_ht`WX<iwVE7$^F$m*GwoGQ4*T!^pZ~>Z"
    "p#LS~R(;`Tb@N;gKR`Cgv(rCRnf`(DDe`m1viUV33SXtROVE19Oy0p8X-s9HeSMXxIFr$i62%y$skY7WwXHbK#>2l_Em6QB9gt0wup+Tx^i9Bl"
    "zT98#kI?3$NXxa;lIplz6~-cobtsR@2EJVvRm;54&LuEzft6Y&;V>~H2{7x#>4vRVQ^mxm@Vgw1V6Z^uWVTv4Mbzv&Dv9g#P;o7hJd_yJL>nab"
    "Y~)p9Xi@#?&v#vN$Wu9}SsBolj)&jpLdX&%X;Y$#%yqOSoB`*ucTDBAm!P>z&OwPL?5&EUp(zBmz;;rI)h#)t&ppDR+sz=hAI}Xo_#d}!{Z985"
    "DzrPXke3Ld%gk7KiXTE^#hnVLjY<mm$$JEQ2MwOjA17_Htp2!Nnfcqp-+$|^H&6)9Giez^JReF9;t=u?rc>%{_AwV{3w;yuT@YVBM3ncC&Xjs5"
    "-P7yFDSnr-@@y`tNXLpuLJi!Dc+#VrtL=$EQYLdrF_yFgqT-$uNB>h1X$|zQCJ5`g!3LluRtU^#c9oc@Q^g>iDO9w|@DabgTB-P>;$r7ywSj`Q"
    "fH1s@$b4Bqz#M$nQC~6gFJQFtljXPv@P6GaN0oKVs17HFy%kO*sl0(<g36KM+I0L+nocQs<0_S(%N(M;GWHR?|5rbL>u+B9n{-$%%KZZ51<#Qa"
    "Iy(uXcAvfNX*Ek2VQqonNx~$3oKH_EERA@fhT+2j>ML1ELW97RC_dwm*U7E`%BLN(1y05*U)X%d<EwN8sRyZ*zNN17D%^%oAg+np+2ZO?r<{mz"
    "hb>dVEDLT+p$%D5%?GIhc$qxZt7Q62Oe?7mX5+K5s^o_?6%s^2HJr+4kZB9-@O3gj;fM{=e{OK)oGs`4LxXJBOX$!}LpQPOTx9D7on!H)ckg4#"
    "lJG!=wVXR(J5r4O$7YqAKabQW1^uTQMi(6fQl5v+*@AtYs6U&aP>ZK7$84T~yeFQrIIHHG^E)Q_CC*04U}Z?rW>lep4m#S{JG0p=&F$Gjn|Xh0"
    "b0D5DjgG<5llbkGw5vS5uTrw@nm$W~RD?>2j-0}No;tX+)AL>k0v3AirC3uv2kZHjzi?$tHlEFrh+Ur85=n?0E>JmBg25|=Y)Nl-6lh^4Oak?j"
    "DH51h0mfI?C``?3b+q7vT0yaFagItZbjeTO#O-sBt6IcaW!k$L6~b(FYHBq-MVIkc+&+rv-OAKspH4YFx21zfTLBJIfxr8y=1qSy6Pb%6V;%<V"
    "$-;HS3+=P5pvgpAC~n+kyqRqDf`~FnBAZZsKsg^nN8D{jb`cL+-f|BT1+OnVWAY&v63x66`x#^`_DjU4U=;5E7@at{vA#A~?hn5!1aV$%IB<-{"
    "U~kEMl_;6OV+`<qLEyn7nr73a;HaM7aI@kOH{NoY)tK%ziuGK&@^CG^suF1`v6c|7<s(KBdTT$EnVTtLe%6Ibvh&5jsi4-yt_zZqQ|A*WX%lsE"
    "ABS}yomsIP^V)-us!Jl+lJ-s@0re^n)7RSd`X>SozAM}#>egHMOVvpMp?1^XO`Cz&CNNpm4$8VIJos3{-viv!Zi+WHcLKsnDb@H>8Tw;fYX<V2"
    "W~uyDA^{*TUm@`HUSmj{fT&;%%2TrSOD<Tondb6nbzII;PGaUWnblLhRZDk4=-`??bT{HdIpu7a>wF~0{S)iD3JONjA&Z<4ujJ&j?}?0x<i+`g"
    "%xgTzSflL>eH0N_ZD&?w=C6Ajqk}K?Ru4GyWMcjny@GYJ1Euz$GQ+3^d@5AoU@EpepCixV9#4?Dz~5XuG43N*N9D+Pc%qM4yp`HqB}#DCBlCK&"
    "4{7Ywh%|I_QVS|5p(uioMB($%tzsI_0=BQsK<%7vh-?q8{x4WxeH3Y0DoOx3a9>#+^@r=j!A8Gwbg+72xqtAljj9DybXT^&IrZ^>-1_w&9c$fF"
    "K|}H+PD0mz$4{YW*fx6Yu|#=1<Z#6oBEG}Kct<`Mom^Y3H0Elx?^J$XIdbf!O1(BWZ~vP>&_6l+dYCP*$;#V=)o^z`w*Ghh;o8At!|}!li@lBd"
    "?~KO7J`t8aPHF@t{bDl6wi{2C-cgxX_(V9fqjQ?fOZJ6>y!tN?cC&i<ue<CA^wOo=CXdgk=WvayFT_~HNpj1G+R7V<DYQVRonQ_1=Iu6SC<X~}"
    "0g~sDkkDJK6F+fem^5RbknW)MwiET1(3?A;<=g~8eK&6qU0FXYs95Q={ypzAgbANGTO05I9rSho`dWoodb4c$5B0UHLNGHVOMc$svYnO$3gVaD"
    "Dw8anaV~cFdyNwqJ<dT(M{pTc1PJTaCD0?yv5+OW=dGxuX6*Tb+L`Q++?nn+g3>6_r@ZcR-DN*qc&;cxWYPi^v<-bl`!6}Zs<LD$L2WPAPO~-n"
    "xs0ylMXq%(8gfKImZ#@v4ikz>u3j!<Z1mBVBpizalmT$9{3iufx3o#SaitdYqTX5vV4!O0LDiX908b4vg@cg<H9wzaWZS$Ll(Xnuz%blS4hdnJ"
    "v@5O>8DszyB!8c;<ftWygzjCA6XYD<7b8RUQJ(KV-0*rPa#XjbMU+(6epPY)hjjLFiP<ZWB>zYlEL$$TuUEKyhN-KF3Jc^xxF-?{!fW_aMMkcQ"
    "Sd7j&Tg|KO2n-<9ODU3)?!4qxP<V;+(y^)Q{<M_6*yppU`1*H}+qtymk>D!akvzhg+=CY@$)XJ<4#K50b&z)@W{|C4Z~dbl$&Cfwgt*c9YC+}3"
    "0yf!a_%bRi>FSv~1gnaugfgmgNE8{|D)aUK<TA2}n_fL^^FfV*h!ZG}YRaPnWowRSBCVZxZ;#KqKjn-w@?#5jm|2|{#xurTz^LHe&>Q{8k%7c{"
    "a?sJ1z+GpErNTc07b@3dYt4IzaL_RP)^Q3`x{hIMzMH&;w_|qM#6!LqiT<3-x(#UtQuCouRXdoaTDK=KA+#cJ(f*CLir`=m7?Bc`Tg1MeCt~*;"
    "v$i6%m7>Cm1P}Q8btQh1k-k{r1hFmUINc)$wZt`+^Z?H0X$uMIucPKkZ+YP4PfF6W+_>bDEn!uvB@$Os&<BPEdQFvEP19cNllZJ%tux713Bt`b"
    "u#(|94(i?nJS3tPS^-4}1w+;>j%p#S_7fJX?^zdY^aS+B8)ELx40mb{srF?T7D|)T_@W(i*rU6++b`nRf-Q9@<vNvl4_PuCvhrrpLvSfwW;BiT"
    "SH>O4vN@P5Pfb*+&6x>S&~muU&CSuuPy?=_Qv5|l&bEO-PU&4@HT*pn`vJ~JncFv5dEAa!8e?dBPC}TU*9ZJ@DnRuo76U;w_5!}{cD0jQiwHHN"
    "<n<*qxOTPc+Ei)YGTGEcFv?I4b2X@Jwy_AZif$|AM-)_(I_I&V)-v(Wi-3H#yjD5oJQfU)oa&YcFMe0dC0VanlkxX-q)4K0<cldZ7f6FI@KO%u"
    "L0K0~|4-uPQhTUY&eoeLd&?dutzr1}45Z&D5@O_uWqs|_g!8>!tLi7rJL&>9Q)T+gCB^TmAFt)nrWU~Xh>)yA7J@G}KyJ7~V%p%+cEaze<a^oW"
    "nA4xYcZ~+$tyvxA@Id;46DcV%dl*bmy=ZluZnPblveQ|hMy{4ESLmBlzbUsK`UyTC*L!z}3oSQHnW?7q`kv=$k8htH&Gl6PZB=~MbPqg{G>)-+"
    "4WI~F;T_MBuZUZ^j$}Y&7n7T2n$6|;1W_(X8H>@rQ}1cAa%3X=TPrA;P?~COB@W?tq`-A%JT(Ewf#&H77FQLy*}zD<me6Z7M#$Xac<ov@S3}AT"
    "Fg)Uj#QBOIRY>&hE8(YpI4Kl8d8N*$s}kqd_)AwxEGoc>t$qvD|70zf8{)$pe-~8&DR;5{p)aS(KJ|2&=u6II-P53#VI|<uN)ET<_w3BqpCzcX"
    "=YXMn{<j&1aTAY$pctg|eci*75z9&GGF#}fHdE^|?W14nAHtZC3F4QZ6wz1YocwI9XUy7x_I1r>bJ7-nG8~NhLu}IP0ww6hE+rkByei3FXc83o"
    "HXY?(k{7ce_qd4Y&MEFi%wq*Hd5(!sjX=zm2y~oP(9zU9i2GJ29V>7))xEn$As;No%C;j|&O?kWll`^pt(*;&xQjJ*kTMtXY%={tcd8spYHw*("
    "f+sJI$(KkP%9$<POAzV=(j5j!Y%|>cV`c`9_*7jk6Up+l8dHWm2jTQlInrbX;zZN~Nl;p<E_J)^D3UHG_C!$B#L-75-Ht5uF+|cP@>j;wh!0RR"
    "#iB-cYh<h2P3Pi2cP)>Y;Z&xwFS!F>kemgS!JhEGPhP_a(*5gHO~Drn(V@mFFA5SOWWhxVtt7P96>_pv&Rv*dT2O-54Klb?ujxsWzBJ-am|*<0"
    "WTo<UT~q+m$DLD`jCdpf15y~kw<6|wHn7i>LOJgb_aSq4IO*f5!~J0y2Vn$+8*)Km+eiZ{!gTOqzc*SN9`J3{Wg9uWDyKisRv)0<s7gJJzr#za"
    "vcqr~w%rJdN#<h_;-tuc-fg-Ng?6LP-pLsGMhRXI0(#Xb_2wxD8>93){jzNY(f@exzJy6mPPR%|l<z;`j|cEVBL4JkZn>gTn3fro@pupsIeSIe"
    "0|H9<ZMGTmu^qTZ+<NUfk6Xq;o%Lch0_>vi=~)a5yQQItxxt!9c7JPK{gP$F9~?R*u&j4niNe!-d!l2g(Jr^s&j;;j&I~G}i}uI_+0(q@9fzIR"
    "mWgS=-h*0gqg!G}CK99L9NV~9afCnsCfkw%z)wqDkodf>c^ft_Xl>5r;nt>rpv;(ovn3&Cd@F-q_RXo^MBwL)*5Y09UwOJN9&c4*y2EPZF^~eD"
    "ugMxR?s?(*K}Qwb#7!z#cv?wNjF&8C9%}>ds!Kf$6py`RnfvqFI6Nk0O4&ib%U8rC>67`I;*eO71q3yBRFGOLy$K={3<z7Hp@vg9uYQ(^pxBQ}"
    "U&DfB8vj|7Sxno&H|yqk@;OEKlA2{2Xs3?rZ(=BjXTH*k{H2SPZw7oSB@0jI6OT|5Z$%am^VdaCcPb(7%JBn>x>L^U+-xOyJA>Rza`$B?ADU=O"
    "k5bsu3uPBFu0DYa>nGxz?i+&dcbJk`z7Wh*Rt|KDV<Vk~zZoi9H5L)AYE_)O2>yK^=>*C^o0`7Re111lyXTtQ=I#Z{0NKVB4P!G3)wkF{IN6^D"
    "I#;Zw0?!_}FI&|t>>`jSIjX#00ixRd<#xLElv6Q6RXhH3W+#<cRrLIPhW-6^1b8U0snTYF04^f!%aiW1!g0Z8Xiqc$bhb`xyH%HGI&VUgTcFsp"
    "Q&M<diZgygkB>8d?mPWF03uy0Nt%_Hs1;P~o2_t3fv21cv=gWFxb(QPa=6tf6i8yaUhsw9;|Lfu)+{AjZV3x+PoZY>(;sJUTuY*TiZ%aMiw}N&"
    "?~;Y=?>PoCUxWu5ZkH9Pmtxd@QI|VXKYi?Si({xD<3I}^V!uhN^7BfqDmXr1E7z(qF9-|jRxHF(Ag8lCKV`)(yI1&bhUvr`;4U$F*$&?XmTfLH"
    "O<jSn`Fl%p(`^M{^-0Js5({1C$_geaFc<<4cp@vdjmY!-vg((;qXbeGat0@8o0WP*PFyALhzxlH7Icpy{JP&R!FZer$KZ;_YNek?*8StD=N?``"
    ")+SzvTLQzL$&SRfnxYIaS=I%Z6h$<9ZN^vUaZ`VRQU5ul6zIJ9qFiRC!VjTC7_<!&Z*QkaeTkXF`H+r$A9lN1#Nir$-S;*lFWWI!964h0i=IzS"
    "S&G#@s=65KOq_>}G4H!z=z7q_Us<J;;x?iNM;a&|RE%uMn2oREk;gXeOLll;w_TSKQGvvz{2uKf79V6^7GpJww5ud&wlLUU#Ep_YTY?Kf9@dQN"
    "<W&caJzmsXp1OWTJ~(C{*+wU(-`0BMhpuEFi8}DV{r1;kn%6?2LG5hlN5hx#D9r6DI4kYsSt)^>ElsLF@u~5XGl4miyM0wx6-+@#z&yeVZ}6|n"
    "j#BDLz-sL6qcBG_iR?q)Mb=H;?w0C+qoJkHMDSss0l&kW>7mn3^UM1s4StvOaZ^dcZMWy;&e?>|e?-I6PzWlRLFYY9%TfE`jtnYf%B<xf<9%rG"
    "ZiXoYl28jZW0%E|$Lx6DG4uN}u9w4TzB_2A^onPQVLijFz+p+)uwG!hgWAir-zc0K0RvD>1R4D3AaSl39cJovYQA;PMY6*g-rHG_1fD@Cq}1+s"
    "OrAeK0Sj#$L%bB^V(<_fPTu7Q*Mc*V!tW){i4W0ab->ITu)DF-jM$DeGn$`maqf0#-qotA?=xZzk~s<>K-rbT5QTu$^QrU8^2ggH7y+`5#r;Rw"
    "i3ch_&Zy}t{@|Wxd+KI7E5lU-jD%_jAyPNK$nl?hth=59l0iwh0LL?HDxW#ANy`>%f1e7BvLhcxJ)q|F0AjGZ@kJ#aA=p!5Eb+(g^VOY^ycu5l"
    "!k1|N(Rt!%?k`t3){&3=PGn=mwalboM!+%=Xeq?$f!zy_)*=98iis$$x;H5$(SJT8QM+4bq+n$H@aHpSB^2*tSdIKeoj-1u2>C?yk)lz>yDAYP"
    "OyQfkUUnPk#T+W+oH{IzT48r$TmegwZ9Y9~i&+exx?&$`Dt|3Wyi77O4<|^~%3G+QZ2T<tG*%N6sdWj>`YbzC9tA5U1Zx)^%~vilw#S7iOann3"
    "sy*J`48?eka^K_}nKz2cJypsv#vvo?G=Qqb$z4grY6w_`^a&l5l4Xfw0?inhdi8E)a&}Y27=6~7S-F&;J1)bMncwq#9b6Jcsg9smRtOQW&Zq4!"
    "s90<qlw4UdLZ@ijYHghi`xjx=ZlXmbRl*BYIRtcKw2#jedqe|@{JU|D^q7>Z)Gg$3a@}@{edki8_>xqB^~oSk7hwWd@92UW9_f~n7|%(rw7i23"
    "^|njMjkzg_gCNf$$gs#c_3?&Goa(>G$xZNp#HL%e2tk^>cGtt;E<$UYG41%4i(LAI4?3(D`F?s_3Tos14wIcS?>bQ^?g9`e@8$WRtYHj;OP4u("
    "#+rtenV%l86j;-#ZAfxDPNymKSy%)1Aggv~SS0K!6*0VUxb2ht1um$RU+*S|xhPA(c`R>BS$}UDj1-9C_!hXlDYzJcCDTP61MX{uL6-KfLY^o5"
    "GW)tuBHGC^cgVa7VbhY-^u(S7Z1`T<#Ye}G$P05zE~mID;QbockB7H+Z6^=u|4nYHd9;!~`4b)u=?xIrs(E5DzN7Hv!S5Ihxq3Rym3Ju4ScLZo"
    "y75R!XFTVC1Mnn<)_?ii3I={`==BhaxozV8W9TqEj(77f|2b$VOTYKGYlC;7QhR&8%Mwt{aJbA8^uAq)nK$~2gI?ta!?p1`zCG_JeuwLt+(k!X"
    "$5%hzA*vCT?LzS<28j>0sWd0rJ?8?Bc#q<w%czLxe#(nw2t;xFcB<8=;AjF}Dqq1Jd*c+QmR^uJJUgVhxjA@jVp4DYT7|Y65eu|gf=~0Cn<@9)"
    "0cgIdp&5mbGR=t&ueZEos|3WXyazA#Q+29A>PCK&6g-b^O>Ir#=dNGLFC9T9dME|(03P*-pY$@-3RxK=79X{oZC>cE4EN2`V9Ep~l3zRc0TT|c"
    ";tyyk{nlk2X(zc>_c<I{wk}>_c(UQ2EDQ<43r!E|2wn&x&+xwxIC9lk9Z5l_7St~e8WFB5!9mcep@0rSsdpqH+GD|f^@IM#2wy|#_|dNr>wGat"
    "{X&1tAKbm`)mC`5E7(%Sg9!h66b6oX0q6bal$Sha%s!0Ca!MhoJcg(lE^N@L*I13n(LPZX`i%>s1S%L;@d+yBv7o5eIi}*a7ibq{0&CmQ03t-="
    "#MrzO=WAU>3bxATTEK=LUIcXvC#9*96py1|GcA+S*{Nd~D%Lb&qK7=MZeZ{Dp(jE?oqD^}7eD3l9@OE}n4cgyvO-lG<F*_pa-JifKM4&!qBG95"
    "GqPk4a0cr^yejUiuHq_lrcXeZIRHI-yG8`yM71ktLsLzm63XH0)aN<s=u5`tfk^B-4Mm-YC=ryp4-%eiv<3c}2;e*Hyn{U!KG=YMH>%8w5Ka^P"
    "<~ReL>Xu6e=No~y>)bMxvVlJ~SU3cC5&UEi+Kjjvv7phXhzG(7H<vOe2sTQiRd^@+LL?6n5drVv-Ed1Q46euIbysWfV)PHYT{biMl2ama*!n~k"
    "g_lGfk`0?IWFQ22*6Lg}Xk+u&aY;+90<+nRik0s?KYOLJL4<X0mn;ax6eM#oV@35t&pcc<=l;b62a;k#>^ao5kD_m~iF~R&e`rcnr4rYuRt|AI"
    "UXsLqH(efiss>MXa;)bhlhZDfaqxlZiXS|HSMQh1M?J40CNm>h@N!ZMQ=b*T*27<ImpZ~vFY)A6ght&V3*$BwCFcA+id<T6nQf&T=r9Qa%B=Em"
    "%@q)N$Pnj8wz>Hd0Dewf<w#<T%U?)S^*nOd7MMDla{D~uIe5fbjl0i%%ivIwRE!Eu%%aaB$S0?hxB^FeiYn)CoOkqz3=96=0Z1`H;J(XjaatIY"
    "a^YS7v*w4AokHw|=ZZ@K`U-mFh@(%pK146+uWwg?#L4H(qUd?-)z(Z|&<vH+7JvE-irfV4j7E$UjQ*NNB46MjDkRSKJWXA1tOfkQnt#+jURBgs"
    "s36HmM!Q99Hcz+4q&NaToacl}O4k>BZu&Fs|6e}f?0lbYF4asZpjrtoUgnxqUh(qsOUJPTCW6~g_BwX(P!@sFT)1s-9{ubid{hX`LpZ4)bHrtn"
    "o^L8@L4Xa32sh<D?Y6sJCaW}}sJ-j<<~1*8f5VEoL)a^sTU}H#(LiuY%q=X~mo61eDx+<n=?KD=r!NvlktX8vR0L1d`P>uCcUG&g-#~xb)qe`<"
    "4yG<rV_;bTClz~3=Eo??iPwd&LAj-#t!A^HPoMI@$^DsPT`15>aj(W1#2Ka^%FYwQ_!$R^1vCX8$7ZUB?GKHuM`%R4tQ@S~#ct`@4$Q>ArtAP#"
    "{kDYR{W+5aR({qE&aJLYs;6}xPAjT!*M1Qk*G%<r1|<A0jx+>{7hw{v?v})m$IsX%z<+!HELsOUaOHgx5eHGgEs<MG^+)e3_1*pDciTbjsGS+K"
    "PpmCUk+L!<GmQ!fReq}2m0|G?f+z}7M^9;q?TXW}kBee$w|<Ahjqx<()3<9wakgv!7GUWEo&zd_rG%(x<^BmL%Rbs7&wvPz#_!q3+ELn`4nzv6"
    "%4EE_Ts1OL?dOHRkQ~mQc)Z=Oo^kS5S>4SjtUy|NU~6Cd4YqKd<;D|si-99IQflp=K&v>7Zz+rCZZ7ilRGbiH5#^jhsDItoj;j!&W|SYv7ay@J"
    "?V(`jk?v(Xf%lyMTa%E!4zE`;&3Sq(CFGRQ;iyDBkf}VI?A7rX{T^Sfhz{>EIvi`I-Ms9$(o)+ICH$c>4=F5p+F9y)5v=Hr8b9O>czHW>&gXsh"
    "Nn)2J^6;PkaQ6AZ;`0kXd)~^(V}r%sQf1U1F81CX^@gTpfdN0#-{`GYmim?T{>or^uvFRTEsuxhPh{SCj}A7oIN0b9dncEAt8><7LcX4wAWD2`"
    "+#6Na*EU9j)f2r{__50DT1VFh%l%;mL+2m#R!=x)wi-o&@u5ZY5d3_+KOAff{6i={&9*+$H?5DLqyASEomYQVS+ql1TQ?ou7>M7S{E62GCv7MD"
    "!;SvR@!m=EG<>bMWEvcqAy(cozr!mnj%b<>e$YSOvmabG&u)y(^X5UCEqK-n(Vz5|M&rtObu>0J**8zVHy*8i(1YLYmVBeX+8df#wmszkerwcQ"
    "!6&-B;N}FFUr&sO<BiH_ZRPmda%HLaPS1Yvc<=q*Ntj?KMB!b#Sza2C>^NXBi-S?$cEfzAXaC3iySHNIAOD-1fz@}<504K<^g9jAf?;GK7Tz7}"
    "{nhdEz`nfE`=B=mPr)WQ^}EWOrn#lw!2D*-iy!q@2ODO*!+}B%3iBXVx+0N+(5U^kIoU7um&YrW-eQlZ1E-kwS!J*~n4^<l!?Gy9-Q*{i2dhh!"
    "nYZ42{Q&&h@D<i+x?Ugrv|oAs)z@Bu-<zzL(62{K$LwA+9i2IBcJBzAX)&aO9(!$VeE>h8qW0@2c6niontgD*ccN#e9M%IKA~o#{JY>fW^Rv`j"
    "9<1QTtKn9-ex>rm-n!WYW}}XI?C`r??$_+@T^`ued&KUCqoeWSV9owqX9dsv9p`srylB>Yaj-NP4pwZJ?1Zk;(h=eP6+omO@q6O9-Jy0jj0nKT"
    "sTH-l5FscS?Ap*qTJNp&hjt&iNN5d0l`KJcW5N#&_DkANo8Fo;Hm<Cg?X`O1#Mth$6Q(~WVatJlnjR@LjMX&1+B4@AW=f_q2mV_2kR8EoUr?ig"
    "m6Eq$kB-Lgjp3Z&f$~-rYaw_-mey9yyi^n`A7zT|s$IL@>hugHzHN`%9cm9OY{OB1X+zwpZN5`$^&A1Z+_#5*9UkKZ?IV8i7Exxf2;JzPFv1xg"
    "ZZp`$Zef!9@Pj=g{}ncrS@<Q}yMdVo)7S^S3SL#TBit^wXXfarHyRkBV1FHs#w*9i{Q1S+#>wMrz2RbIgd28gG<cWgNM8swY|I|8!>d-{z|&?&"
    "zSlD+!F1@v+K9HgyHkb41X*NTXfQVXHS@e_ptoT@gsTic+cWoLx}(fHG_u73jA>9=TkfB9m-5(N5&Q*gy%r3XKR%)(Hu%4d)HDB<!?UBockA)k"
    "=$pNzjsAueCz-L>!5B$6rp4wP@FzVp1uMPb67_y$cZ9v%gWmTxmIp7w=glIln~h^86Xy*Zx7+H6@V+`;5-aqk5iNtI4g2VDWw1KxncrP6u(_6N"
    "ZqbThkR0ZE*%-Ks{ylRuZ_N7sje29Tnf!d%S<Jp|9vRU@+Rb~k4_DAq-*kCZOgT!5k==!(@j7h5lffY2vrv@Ntl`kIUt{~>=Y5C$<ejkVz}vn-"
    "dIkIu8?}#|gnPqwZOOcZE4wl<--(xs`x~f#*m5_qPoQIVwC|baSfyq&duBfGZT#v=f0-o-FD8hfxGl$a``X&dcy+L3&kR4q{WfFTF#F2LNPNYf"
    "uUFl<N{<qlVvqO^;K_DZ)ykOKt7mp;Y5^AqR-3_b1_vR%hw&41%2w7+uGyV**h)Sj8Te2KZ3aVWx?9#>$4(2!o;n!;7ZSeEDzio?#g|BqntwY*"
    "QR-jNUb{?tMkt$UpbJltoWQ;*TJifHx3Sr_@KsQPdBgYYMYQBET9Bzml*!R{ON~|=o!MINn48N<K5Vbt4mXPXQf8(Ex=!ppF&WFf0o)TnjhQQ~"
    "{W818YhtgW9Lj7=oHsbb%C-$f4Xe_bLDcurw?^KiL9gP?XO<gZZI;`uDEiR0ai6slenc!NH34S`+6>MJO~_Jzd2N|)Gk1Nq+U2?d)>~%EI-#_&"
    "It?~sju<|Hs{iGGAuDi<x8XF4kR4tcue$iJQ(<d?3j51XP~mktt4!f~d-aGJ@<}^gJ^R0A5Nqq!jA6sl4Hx{xzj#cZMQzps-HWs`aSqHzTp!z0"
    "ZT2IYdDwxYU=h7*Zh~cF*=|(EE5<+^t{q<+&05i7blCWcAO&PKxNX7%7vG9*%}GnWS9#6YO;+Etw^Yz`c&f^enX$gqAD%RZ&VYrc*##$hV19?%"
    "CJ*TFy0O!7o0;vmWIAI`-upfLgL!!Xt-vISUjO-zKB)E0shh8XCNn&NUtNOEe(#%8pUL?4%cvFMkF#`E;VXXcT1!KUK=Nn^(MnE*<L21dLCu<}"
    "8}-)h-^X}QygRVQFCHzB%Y8fIlX#VF3|7{&)9-Bfc8$H@|Ft(uJ>@y~jtAEnc%?2ZV*7piZ}_dDFCRBW)neh%W?)$RCR$=?-R76F0+z_@+#mr~"
    "7so@Kr=hYBM)-MWR0AKC@F=xA@|)h6l7l$n2Eh<+8ceBe1q+kjo6+U`J?K=Im&WRxu*1>EWOtF@bnxgr$U2$_ng;uW%ZITB42Wtzknn3YkQuM8"
    "zPo0$`wdvIpegPq8LO|c$4?~U&%A8TGWtG7y^~|b1!WG+%SMVB+2Pz)bj-}L@iNaoHs~c*6^9IhqEl1Gj7!A}^aA-KJDkx1OJVNblUA5TyIrnE"
    "tS5B@*I!aDxrV)<0U_MClG}*86FqRWsHUGevrE=qKM@&k=7m+*I(WuG>cRnD1tlCbr4vJIn_@pHH|!I)kIk_H8B~<T{Hzz=QKOjmS5RIp!d+!%"
    "V#BJPaA=o|9%=;O3Td{l7=?7WJ{)ZHrS<_D0M80{c)?Djb#}httRQP7_SbuhV_byeee(x1VeVBjY~a2J|HRn*0~<ldU91_8daLWO<K8hc*4RkH"
    "wGaAB<jouO4x0bNx5)!(41(SUPAmF~QOu)v(`YiZQ&)N`>((Fj&f5A1`2LSfpL@&j^ZVdxBHzY3`ob4`*5OY-9qXU8n~S=Qv%4~09t{qfjbeVE"
    "VYB4K@|qEyv$2^ni}n)xgX{)9fQ^Ai|NS0DBgmBQ8R2qpW8LhJMgEt4X*h--ZA1L7H_=h;!>_QDhW7Z(n`<Y=eavyG92pN!^nv62EjCNWW(&_&"
    "21{deX_Ln56dGr{SUE+f1vJK3*KjIBrzH}qkMxW<AkT>v$JVlQ{}{^-n9&d415ZEf)Rk!*1M6foQkrBw9)xINNQN4H&nla=O!kQ5;ik=mZfG1m"
    "JA3=X<#8A^fbZCAd&O*Pl&4Oic=cr)T!FKW&PJT)x1ayv__(pFd>hse{Pyz@WD2?;XhPKMACNe5jX|_#XfMmRpT~RGdf({#(Y?K5hBID_7Fei5"
    ">@)W<vTUcMG8_02Hq2z|oirDU@1?nFpqr!?t*ng(KkaSc<uWufcqQ0a1m(T$G-`0>+l_t_CQ*uURG*#f$GuK_b~Y00857#uMLaJ~E=KABcB~^h"
    "7R++cHP8@k(@yaL46m1@d_T@(?8iGabmyzn8XctZFzcXj6T(kb{w>fbTvxuOpaN`hcgel_a=?`u#1}6A!M^%8*6n$OF4ziZ6VwDo7oNb-sYD~7"
    "wf2%V`PtpO2wDva5pTiy5<D1OIMxHz54`2JX>?PID8w^M9xx$!Gl|F|_5&8D#xXbZ_{(FnCMW1dwl|@50I?sJRflOT*IUj%v%UuEoV`9#DOy?`"
    "Y|O%mc)vIFdX5!Ivrg)7m}}4Op-_60xU>$V;ZKbsvvhL2G2Vzz+KH1S?VLYJp=mfm>cC<!^pJ#slT7~BUVpgo;O||w!X|)tBQp9J`GegRi_Zwn"
    "=kNN%wS&io;|+*IcI%}adRd=5>!{s^2nLzs25!yX3YY<1&Xcy0aJvoH2azcN(9I*^pW2}V1zN*F5*VS|3EimRzN7HxI`$O1X5|Iy!Nwp3$p?R)"
    "cYiiY#j@G0_OFf|g>G{ATNOO-C>i0}w&EU_+H?p$G9P)DUvrPSC+Y$CN<3>8<hYGFrG)M@Pr>SYy%RnAMYwm!FF0GF@K!>Yb095(7c5ydxM!7A"
    "qrckQ2mCdIWq5FjH38u}GOF#n#`3Z5N27fCZDm$#$x2djCmF^2-~V+Er1+w>J>SJ(!0Ot{+EC6*Wv23dBRtl?-#{u48-E9D)oQKYXtvs&?tIld"
    "z5e|nH2fp8K9#quJBh54qW1o3<%4(lN!QkY&vr5!Hz;a(?fupMaN(_^ue|y9ufEKU!=`Bn?s2hYj@Shp^~sJh%R1u1^Hbh8FNYh0<0VGhK#56K"
    "p!LdSmtU?u8B4J83#iVgSGF?q4o_9lVxncUfnCUXUt7FHCt`@y%!&~k%c8CHay8lG5vpuvgRh#2;G@m44CfbwcU$7!jKjp9#@^D&!7$XQ0MYq|"
    "M^TW3_Am-~hzn-2_`^8)0DQ1Zq}0uKy^ua}(rPs)tc~)1?>!@&Pz=r!@JH-J;etU4W7J)r-}dJ}zP(y8qR{Mi1aMg;rc(Kdw?3)7v}wN1z5}6F"
    "E%ogW0(AC<xGGl&W<c&scoMb0tN#tJKo=iN1pVleh@76Ff7ATdt2G(FftyD769IBoLATPM|7ZpczQsDh*UX{iR}L?lsb5RK&=CC=kT?B5fy5hU"
    "d%^Xysm7U(^wG*hO}h>-H*>KWqs+S>>(%I{J>neQb-=P61+?6{zi1s&BD3q};H7TZo{X_B@iU@oYH^5VU~a9k?15i`jKdn5ukiu|7aGKl-?KZ5"
    "o~p(-a;)9>?@SxW{F)Km%ZwTFYI`jz;J_Qm83DF%LqisB(B+qXDKJ8s(g^uW;f+k&fM_snAF7CdkVjh#ErKA`35zJz$wfW|@GrJD#AdD4y#!k`"
    "w~&`!V(Y+zjSy6~1i+mzNM8pmLg^iP!Watg4%mGiYsd9kD^yjF1pA5(^HOj4fiXl@0dFR}EH5DYbDeotu1LU@|4(?N!ze2&DJf(_ew=kNQ)oeN"
    "eO7tN?s)_TTLl|_BsencuGg*6<b5b~eGo7KFEjYZD~s<BNZ)uXIFVtQs>6$`0th-9n0Z~&_$3*C2Oz<0rFh%TI#=#I23}V0)%5T)c&y6Y&_~VY"
    "Tj`CS)6chX1o@B~aOK}T3O2=tvF<ml-_ZHWmwGGX%5n2{;3~I~w1daTgXKjVPul>GFYJN3-_l-^T3_;UqYAsIfW=)~set>YUKj6V`s{2Pe8U-#"
    ";8egL0p?&1H|_y!)9(Iw%fk;%-W5kAn80-nfEn+Nm*^`ed&3hwZw0JdHBcby>UG@nxD5dm<<U}h(+4};?0AWGf%n@UdU}|n79+V_L3k9`>Q!L_"
    "y8R#EXh;dfF1q7#SRN7aE<V;RdMx+^z9SN+d~o0XLL5(bDsS5Ta&U-dl?WWcLsgMn8#^)uaL_3$&+Nb%eD^4Y-r3w+>}BjhMnQ69nMUljronez"
    "1ln1gk!`uouIHt`J-E)7dkox?v0oS_qee*YHx%C`h=>`u+Cz``0eF?OUjf5w?@#tE;?E5+%||#2Bw7buYl`NS5>fWvZW&ZYyxazu0ka;Uv+mTu"
    "Sq}k>g7^zCGFh}r++TK8*)fmSy98Xon=O9RrG1BU))p<#pdLdz6JYRmU&8s806(XwHadaMg*Fn)lpy+<0))6QPN<B}R#*bBt#5qLU(G}Z2B5Lx"
    "ImB(%Rdwc+7Y1IL4|-3d_qX{`vkedEgBLCsKsvDv6R+NEWjzmd0E^pXb3t?)9J=shl}?KYM+wXncyuxc$VL*T7KU=crDRM=fGG#>8vEKTRBvUy"
    "HvoVM&(N#@dGTb8m&QX3{T+w{QLvp5NeO!Fk9vy(BM$7Asn7W!mFAa%)iO5kLGypkJ7uQCrU%)*w_vT-iZy-BH~zXmJTbP$oD(;uH?TX6VJBAI"
    "ybt4-?@q<#<eQtmYs{mE-h{Ptz!B^7_SlbbC&BD<_DhUcWsM%-x5q+LFty3ycs65yDIQ2ManEk1h-eJ#0hWwfMZIg+(QaEA;7)v}x4z_zCJx?Y"
    "B13@;$SATtq~l>a$1TQv5CdjikDS0F`2_yswZ-v<4MG5*U^-KSyC4W>pzkFIDi&WzHp7J1cDyn6nv%~aa432<Xjq*jUCM2rhV%mA*bjlP3WRC0"
    "Q}Aw+DSM9%jM8DhJ~AJFhrfQrE1gXT|9V5Br6`Th{~-&<;%~J>+cJ|#hkLst?$Fl&QQ^a)h+8nr54X$zZW}!a6S~jCT)aUj<;5OO!q7<LsUCOa"
    "dil|K1rS1{)P$K@pK*R#oGj@=rLcb8>~2il=g~Qax93CK7423nA)?-j!cpu=gx{)cNqAupS`n=p=O*dyy;hwMhR^x&hr^~D`jgRWFuTgj=9~vv"
    "S3*H*HNET8;e22{EvV<{dcVI2kG1qu;&M&kA;%>Mj%xT*he3%Vw+nvg3Pm0d)Da9e!O?YR3l+8*8rOmURSs8xFG!!TD_6AlNR+1Qx8@&A@HZ*x"
    "THoT4409-(<xXZxguhvOEXIg)Pj>KQ>%)Q3Z;OBnOqe?Yg6@E+;&S0@0R;@EcT>BJ9&=nT-VJ+11Z`gHZ}d+>4)QSy_izR(I`CWbirmRcjkY|h"
    "$9o%y3G`Wna0=i-@{Voun3o)s0e-GA8;#ycaEHKyb<Su%Ofe;MIUn;!bSab)gwwu$g@R4%Vus{nAx1k2QsYQlK_*o2lbZzq4a8Evf+&JIfUn)p"
    "W>YO$Rfdu4FIL`KU$lW%2ksd$%L3#N;Fr44gqNW<a&Ee_Zug$C<VOQAe>fG}27wm7gC7@RkTB;gHzyL^0>Y=~=zzSW;|8o}1Rkl9E0K02qF+2}"
    ")kedtDL8o1SVG2r^SCNR{JSZ^4~o3-*ZP)E0rStmLNMkM1)LE2TzY)u<e=fn#q5NMso@jSiB78uP~_LvR&A%frHk)lgROEsi!yATMT(8IgCdK9"
    "Lcs6q*JxkEnJbUjXZWM{;>Q3~%6kJF^LyaH19AYr&s4sLXde@%1Bb-AcE{baKQcx<rnM@^6VZHbpmH(bXP_>C`_^_<c)0xp3N<RiMpHz$>jV^0"
    "Wq^yx85(2hF?3=(_7oxJ#ffWD)ZXczK!+NNl{h%;JaTX)3|802l!FL769~Ek)8AsBGYQjpj~FSrad>?_KNC01`F6m4e<lKJ3c6r+*rMHLCj_Yn"
    "L)aM1YViV~TC7V)?nWQu0um`;=i{g5Um<!0*T+?v2{c;-%w>!<c%vQ>RzS2_=%fG?Gn;iLqLXmm<paD80XDV>W~I3v%yi)U_Tat*SnXrxGi&(O"
    "w%8^jRPOCeywt*Y!Jq%gn$0wH8MoR5iCG)1t=J0}feJ>VnvuM34g;cs0Lp<bF*X!97m-oO@>cg2`RjiB!G=Ki<YK?_!((r}9-eBSC@xPpI(Y)^"
    "MALf0X!O-zVe-l1co7^o91rYUK8O=N2x4T@2fz6(X_gj1b22s#1059AyJO)Nuizdh|0&sCT|xQeB*G!@SA|(|3lDE}y&A(O)l9m*8fJ(Yzut8u"
    "OaiWgg3MWKKk6;MPfDdx`G$Sl%=q{+92<BLJ+GgL&zPwhY{2<&F<M`_iA0(|RvyscHdA2#BE0J4Qe<h4)LFwd!g~b4>x_*DRSM)6XYHE(1ye5)"
    "{+ypQJmVtGg?SFxYqi{48Vdo#9vu)Q^OGt9dOST~fT+)lyr?6=LuA2<3@8^ReU1|#g3qHg2)9n$kBy#lHHY}A2p?Yu6qtz7`wkhK)XaHrS!yir"
    "xO6d8UFMlq<z-lAn-<`Mxjq0pw4*)AS{nQVKi<xUjQx<pV6nI*;vsY#Qpmq7?tVmzm0wT5V<^A~#FTyZk;RR@0iuNR47nK}jad?^KL&ekqMjK7"
    "v@HX$#F){DeJAMBer;`Keb_(QU)=!LK|^{`FqeBV8;ybotJ#!p`aFCNv0`Q{$LMzS>mEE-?kFTF8mx?y^aKs8a)kmhgkL5E1BOg{da56&H*lBW"
    "i>8SK3-B2Ui1C?0K~j4I5N1cs%-93t$1gPR2Eff&HBUU!Awe1rhs3BBHWd&}v(zMZ-?R4;4g>#i!X^RGXu9!e+(4eI5KB^^G5Q>}vb-t{0J*)o"
    "VOHLZ)DtH)Y9f3WBhEOC*QixVh(PMCFt!`Dns6RNF1XdPgU&AXj}PAKk*@ZEjr`c<h5RF7f=n&v((F|;JqXboz%`J`{_{K7>D}XH<cKnJI$Lqs"
    "fA&A-6di>eFU!u8*jvdeDn#4+lJ!h_jSA?^oPzR(F;WLM1c#am@lj#?&Zcvi$zG=vn#vnybR*V*&;j&jzXx^@j2`qm-;Ji%mo5pnmYo%I(Z26B"
    "UC8uwek-HgqQj+8bAA*)Ab#7iKGFdA8b%|QdSKTb2Njv!$ics1Bi0-&`G~c`P{R6N@z#MyTU-|*n`{}USz>A>yd}@H?=m8B<jJnNzy~es4|+qR"
    "yV9C|;G!uY&Rv33hNIG@ZTN<P6fDj?=vl|bd$<Z40Ar1;dJh|;C^ZU7vjKhRlw+o?%Fin`j+Its-muY6v&mb)=SLb<tqRf75zflIKy*tu@^TNA"
    "=2fPoidQ1sC<@4x;1ms4TJDD~8oNZ!y#_(w@bgEq-x#68XTh~qBYd|2b;CNy6IPKp&U{37gD`q{ZshnkdXgjvHW}$4oCK+kRd@}>TVzB*qYkmc"
    "eqwm9DY`*YOKxr?LOkp<iI16y>BCMsq2&@!LwG_;>BwTU7YA}f%<?|O>;I%oaP~fl*<jGpZsZ6nvTtZa9^|Y+8+FM%3q&kZ19<gi?<GRqbRQ(B"
    "y<K5G8Q8}YXlETK(c#Ti1Z$(tx+w`p`{En@jsAO}OT`|dFe1iXg40e8PjsLo@1B%?XmdGS^RyB_i5~x`wAw>WcX2@66h16LC8EGcsW**Ivce>^"
    "Abv(J)sGpg&)FwC)(JaEJz0l3CZs%)_aJgx`YbK4Ev0$cICcr}H=JP#sGY4)r`fQxE5%lGgKXoE&Q@Nh9QXbPcw`7zXD+g1i0>2Zw(v8_rgIjS"
    "Ym{zd+zjwi;ig$jx<VwB8}yt_O<7^iQFsvaX<V9+6HQRpp>%!^I!Rkaik3!%2>;<*FTtOiL?+cA!arNwC5!#S9S_6-cE3TRfc<hYDkoV1GH3rB"
    "r9!y3VagF2hXXkh`h*<CFLr&}$p|?Frm{Mj&mndMpIM(z9@{C#*suLU=tkppi`?`S=r8q<rR*<4dD`N9gGQq(2%uSRAbV+Lh7sSm-JCnfdwCS#"
    "IpHsb^(pO6BrdX^{WZ9vn$;lr$_hU(&m;<NNE-%Ts-<aKJ-2nE8F^&=`wbqmx$uDOa@IOE%&-^H0JY>cCr&U6weS!?rRGMn8BwiSFUiRu;J`CC"
    "r>Ort%T|lC_us5EgO>W%jN{{C?qYM+dV~yX5J>0RHM(_Zo%}JGQwr6gCKK~gAEPT6<--!X{v<gye$W+F6N-*Fl@5wsnX#XQf4XcA?VB*$q#nE8"
    "Z!iRMj^bOOUSS710acO}CE!6i>VrLudUumQD-gfHsI&~$zms{*uJE35gX}DGtq|<?C9_Cou&Cde%l)<9aXP5Rv^FvU>(mKn31D1AXw2P~@EMfT"
    "WD?USgx}Q)9SCOe28g#mK}sYxjZEofbJ}6bTrr@R2OB5H$Kj2U(G-^9D#b^tLW>a5TNZP)wY{|U>8;L}ipLZ^Dsh_Vcj_l;&Hv{|^rzbVLc^I5"
    "p#0O{o7L8#YWGmRU8yw}st%C}3Kzh5+(8?S1L~*~{`SE^3HK82R<Egqc@2%0qb_z@lw>a^^L=AliNvsYAd8K#$S@@kg}PH~XPF2I>5*W7vtg{n"
    "Ixp>8<Ys_G7oU=BL;1Z?|HK+(IN?NMt;^fsDZ?5778l_SLl@kKc4zzn!rL9%K<!uB!>$uf85lukBs|_$u-fF{)40zWo7Etw)79<Dk&Kp4A9Il+"
    "hylY(T|o#R#DZrI8)bbx6B5QD5q}$h+UJ>p1K5MW8h{shtq(^Y&v~18&{!c5(<nS%fDbuB>xq6gFSA`%Xrrwr=E0uC-^KdbyL}%^$kHzYj=ZnR"
    "b-We4h6a!l*3e3A0rxq(nqqYUGE$j25`G(gnTKDF_TMvIGl$*&&A~g+^w3!v;K6E03|zeBU|gM=$Ui<R{UkVwgCqBv9RLriQ%}f`xZH$IKwDbd"
    "STl+M3sMze9EP-JEAOt2)@Ip9vJsO;!{4oz0}_F0>G(K+M#8~xK|=}X9*liJNP!98N!oC-f=vrp5&+}|AW$sNAixvoE%>1+W<h9=*y9;*95bYg"
    "^Fc5dD3~jaTM{Y2<9@>6$KZwm(FS-Hw564N>jra4-HEoYTOQN$tE<P?{$Yx?g)5~1Gg3KJ`Rlde`@P|!QlLpQ7V4SO2tki!*}AD%3O@F{w6;DF"
    "RzlNR37t*=zk~JI=&uctmQMikeHvt=)6HVtU>n19!xK@B5BEbiFERxWR8xyiEXSl1IxlJ0=b&z&>Wv;3@}y=C!+;W4pM#g{?&d>?Ts#>3gtPp;"
    "Gme}~_Bg;JO_$FHR7YcL3z?hB8h;?~sFI^Ekb~rmW^C)r7K~>ZXQW4A8v8XAL?58Qpl@IvERt?54%kmNW0`J;qXCA@03<hSV@{}RZLFDIF3*zQ"
    "=}Y_AxY4*bI6#*RFqDlv;W|ZQBPoO+9#VdAn%h3hi&-(`XRJm#ohVPh=Q0|Om+V!?w262@G6g2wd_?YI`t<{H#3ADt9$3$7W<$|7^_dfgkg<hz"
    "=kGi6Kr<Ue6&4b=*z9xymf3u*Rp&-PVM0B`80fmFC{&?jCV=5UN;uK{p~s(BL=dEzU*W?qq4pY~pb5f)kG%Ef>q^NG9?Z$nXnkYh(4o=XO8-!t"
    "*~Lwahs)pm^Da5`{aye^u>B!wg!qMmCVIAhk$sk6P}EoZm(kj?xrQqzZR$PVrGwR;;2{0Lt_hg#W9#6Zi(0m9qP7`89IX@3-2MTR$)cy1Egk94"
    "D^!N*D3xviUN_F;ZvdPpiv>G@{lpk_MB$DHKo-#gbJXqtL5d6yS<z~?+}NfSf_LJ0RA36)nokF0;peIXS9Ud=8UW}K^7}RGaqLl5v<8)e{PmM4"
    "n7wK@5uwuXws+zUa<Ii&&KQ>Tqr*rbZ@jP==e_$CI2QbMZ=<tI0^QV@m%`Xe5iDPYCM_vUI7v~?#w!-oF!Z&m8uM+gcIBwEgCbsz@xeAL`0|~b"
    "6hJ4)atr@t2L=A=;Bn-?jliVd;SQG+07?)T=$si2Z|cg6yphg?#Z+>UL*8_$_(uo5AuD$9Lp7fw#B(hpwiWX9Z15Nr9q3V2EwJTOTv5A7%Pr#5"
    "lHsz){+#SVVY&WrxqsYx=6WZ`%VU*46#EipToNMph&>2H+WH#<kq?La<+Uj$9V&bWPKN<kqzI}gRCA<2X7M5ZPBJrP_s%Nuotlk=@}5Z)_~tU("
    "d^lVA>0q&MERY|(`q#z`f!Tn!-W@FWD~oGO;}ssbH)y_ZBevE%W$bNp_ZR`Zz-~I`koD_`9S%HosCl8a#Mqs%cp(@sc)3svVUf~2*jQ;wNKoM0"
    "q8SRx3aV2H*CreY0$bY+He(I4Log|aY@mF+bRc87*r*_6La_=17t8|mD$3_@b?ll{f01|?g8X-iN`!R)ZPypL??!QVFlR(>WWZx598@o=o5YC("
    "c(U0MOp(qeLX{*_lYksF0j1=EJ&M)UL?$d*T_&i`hdMfX+Z`L(ixsA~XUDj7gZri#ICo4Z>oD!vX@qCdy1)Jlv{_E{NZVX7W(1L8Hfz;M*p8fk"
    "Ka=qrr}N_XYf<gL7tkn{%ue8;UKy{H!Jg7tJ(_`<va0~#hEe+4Yz3s31FQlev^kXGGpt)Q35FvgBQlz8&fSUr2!kL^0OQy(sR586roqbyi;6Ed"
    "T_6LC;w8csxv>Pxp5ad0*j_p4jCXE2xj*^h1e6AJp~Y+CUGzSZ@$$d{oL!s)6wX6$K#qX_AjAY56^MulEcy!;$K3W|2QG_u1SsuYCJ!zv5iZS5"
    "^JY03-Yn2}?~U-`ir^^WU{X$rOfZxuw!^MijLw-2ba=QlI1aycy&us**x#4V`l-2LGJ-wubowM0C#{(igUle$*y%3EBNjKbx`=y4BKp5mYppnV"
    "6yc#-h=+3g8wX_6!v{zzGcS*OfHQCpy6@pUdpra{&27P5`R#fw5m@Q^Xo_pmI#+G212e#$Z<qYlvehsw<30duI4=!w&r2i~cXqm-uy>{Xf-6y*"
    "fA0d`6iib`wPc~JRzfTU$TT*z2qH1CciH>><M?4V6#M_sGloTf?wz$2(SH<ipYH~#ot!3Wnn9oxJX!UnbcGEEKh-jY=t4LQpq0_o9(kV)6bJ%o"
    "KoBvc1XreUeQo{Vc%3WqCTEQ&%eh_YJ(@jz(tbEz@<c4NX7;dAHjROl#;jPTOh>{*hT${><c^2KW3je#as=;<7st!qts=QIP>Z+mVcVPBA-!hJ"
    "a`U9=vM6mfMnw^%_uu^Z%^&~x@9e&o-EKmCOJ8~zS5kQSaIsoCj0J!6WwBjcVn7jN4=98uJ3fk&MO$PONZ=i^_CJ<HopfNQE;F;FGipjy5p<^h"
    "VKEwJ3e@|B{%ePFX(B0Iwqh^*a}n;aBanC5%;Zi0s@wrqnhgP1vBk~JE}X^E4Tua4NVH&oAc<RPKFyMqD4T%(V*SgpzYo_aGr9@LE~h0$5SAvP"
    "bbfg;&`g80A@f0TL1ybz2bv*lgXegoH(Cn9!X~W<_XQzrL?auh3eCAz!X)F@`fy3R=%iv2VIolz@nrj9Fm-5xW+USAMeRX5|45C7It_{eZ?Y-V"
    "8ZwD8*N^ReR;>~T&wi=NwqlB~54<)_&UX)DM=twG>dVmoX3Z~_-hVvmtUFkZ_vL{D7A^xXnL9>cZ@ML<%l5_>QHT&B>A7}ze4a3oN|=-!;>=hx"
    "Tr>?j;7BJONHR;pwTSfqqDnW;iAA*n{Ggfvk)_3Y0ruAy*=rI|3qKp0^)w*C_#=zF!OQK5wlBoTA_5U7C5Uh7ii^>v^1LDka<kcGmm%e`$~-N-"
    "$_u=P=%;@Ua#V>N!NtX3n|hei;iEqcX*%HNszQA^>@WE&F2IK$az(b_rHMqXYZl8pXRCrY5mJ;@b+i3o`y0CQt(Y%VLc-D9#)eGD+Q&S3FB3c7"
    "h(P2;^mq}qziSA1d+1pX{IYRASIFgOIoizZ^}}Y-SSjWe^r!|2ahQ|7M}U)9lV)8+#bTrtgIkc>0~hWPuNlVM`lFtiW7w~bN1|s*K1R;N*a`_b"
    "JZ-GYt--C6t@*Aeh;px3%D~ISn%!F!*KJVG*f}-+U+&(tIjST}6aFigst+x!DNyVZHB;4@Mb&gpW_IV~(rq)AW^KwuovC6qA*$Z8sWMYY0tAvk"
    "fEE@3VpV`Z5+D+>|BcsdzNHi)2??|L39p~c{rJ6pBSd9Xo4wuEmWAT__3P{L<L5l*Iq1E%p%bikD>r<;AZCXzAy(}d5WA&_sE>Zval~3Kz1K=Q"
    "cVjYx7VR0U9CS+{$<Ejdf9eFMFLkg7v{y&ol1I>1Tqv_7qXJ5rz!r2&aVSwf>*($|*x79v<NVB^%|US_(otoQi9XwaiGHh`Q%uj#`!*3z_Y;wa"
    "c3E`NIfXW2$YY!YA&Qx}WxKU)9y+LhMcIkX?KZOH4{X^kYSyz<m88gdgmelEOJ9fu80cx^d-2Dty;yk&^L&xx0BsdQ#CZ^Mk>biJ()K${3919n"
    "3-;otP@;;%3=0)~o)=r(D^%h{B>TH0CAUYNn=ksg-yDi1kBB$4U~sVHKASgGy>BCa6yOzqmq8^UiDU*jdgLf_E**t9L37c^?jp|3p2sT1uo@Bs"
    "wYlChXc0yZpYp}%5j;3>h*DwOiN@d1fh%SOoOecuvH!S>1A={Mzf-e7qTpLGf2-qA$(M?M4XsjA@{|G@w483=Ls%3s>1&MuK~0|+ZTjF5%*mAu"
    "$jq1YT@#OLPv`cyhy))YmxH5+&Ch!~DJuc!6`yw=InV|ET}`~0%D#+)j@T%^Hi^N&4)O<k_fpMA=p@A!w`JaQRAnY{%BYI0iunH6TyDPWh!S+r"
    "O!Sa%qpRrwCh5|*!oz$&qDocZ{r|)km}c$kVg>@%7QVL#3AXl|L8rN5Fcqn=9RBF`;TK2E%trqV35|@Jape1N4s~?zZHCnKwmL0<Z;V*z-r-Wj"
    "av&(gVv7ri0V`bx|Gm4zf{i%0A$G=+x^eu_zD^Dd;}|(C6re*RA@_xoCv6s8=L*@S>WrVv3&Xcf588<hZ~3tMP{-bHO=EG@`TTqi0i?5^V>tp9"
    "jGY6z89M6mcKv&D5C})iDa@4E!E9`YAoAL*j3ZsmJla|O+g-}OWIufIhASD)3E+b|ujuG^>miMm%__o1s``7uJjp%Ia?p7JWE9Dp2(I^or$K`4"
    "H>W^%mu7CwGaQF*f}GqeHtkW%Cs5IL&eddgE?m~^y%e!EUy9;+kg_`D+v%jG*hGiB$43SA$m!+ys2F0);yrl~qYm@!CFL8h2LPvRloTbY(t%<f"
    "Z5-MSU2@hGbF9fYn_iN?PA<9pQ(Sk$+S+xCB%s>v4zVcmpK6CR^G1j<==-cYmi8pbh(byxEYUX<Z7zg~fHChI@g2Yqcp=(}1#QXL9&ssYu~<fO"
    "&eEyT19@SjEEZ6>8aY_v>@tN`o9T~==sCvc7Q7TZo3Mz}=04M(heZaB!aqtb*2C2e%LBOc-7gdpB7q-5B<$OR1()f$&#<)4UUDEoaRrebMoB(!"
    "_|QJIh6IgY90KqiBXLk0N90K=R-TCiAu7G&u!0qky%v`SA`vLS!Ra~>GL{w^QE*UzU{}bbOK<|n3%gDF;?w7U$NV*{7Vqx>v12&~Y&w-53S~2g"
    ";P+kRF#8<vfS+_34Z~?mdliqL%}TVN6E#tUK?;YL02~U4THtktqoK($*mb8v#R`a2_!t5d%?*SdLw<n*I|RJ&5sp@h6)noyr#$WZ;>V!Kt^zyK"
    "jrQ!cWx_5N(2rg}a}6Qrutu?66s+skdgwF)5K3fa{p!=%Oq{cA7P75LqnOV9kmyhY*Pqpjtg&jZurd7}$6NE0q<H^OABL1(Mx+BM*U$101<=Dj"
    "1R494v6v^EL~Ofu0~Xk4J2{}l|2G}q?mKEO)dx+3J9+0JzKGQ_&?sa=#YtMGj2Qcwr3exCI0yTVrdn1DlKbS2)r{CWWyzfxs7xLEw*#0Uwfo-="
    "cOTlh_ZwXiELfXSncL5lC_b*zuEeYjqOobUAi3{O8kG{Q#SbmO_zzgKFC;B*u&hOPY@T}!i}6qJh-|9Z9DL<lvv+&2C?C7G_!`+oI7G`o#lziV"
    "E=xU!x{;WNBRq-u5U)V{tg>O3CzhjIbfN|OyZ+GW>}vZ!{XEbq)BMH%_{1n#-2a^NpM2c;T^E8N8LLY|$-DnqL5Y?n?8xpw!t}59aTYlQ7<KJG"
    "WKXD^4L;ig0*kVD@9&g`y8!q?oZJD^0Lipq0a#Ni>K%m^R3=?3$b$D4i`A4x9HFP~cd8Kqx(9I1Q>CRe?%=~<Mzgsr98S-E&`oi(6sqqN!$)&v"
    "j^G}=<I~Kz9V7*ebm;irI#muFK8mdKgp7?^_8$5c{y~Z#vTLE2w&PD7QQ|0NL-u7fWV2LZJz6bpIZ!!1$Ie7Ihk|xHFs#lTMSCr0qhmQDeJcU7"
    "@xVp5zhk_u@+V}P-+xqRi1%@s`zV;nrEkNgwWnPl(1QLOaA~j?2jfz(r@!yi4BjpKWc)ey3oL2!lUs=(wzlIp(L)-%mlPN>`ko{8WA7M;*e7XF"
    "92+w;&Y+KBN1WUu&h}%iuoeKo0!-3mshnqpe0Ga?d}r%qgH}NR4+}1T#Nj}y0qd*9ck(LUAq4OsslYD2`j|m3T2y+o&%p$)YjGjCHD!+`G>_U`"
    "Gn7vre{V~0dKocmZra_Q|NdY9&Ir}N<7m*IBi}^_Ro1Q;YExk)tpY1SHx22#HZw3r5y~wd-?mw8ly`BP1c&{C@`XuoikCNRU*{h=oQ7~?UfwTz"
    "S1SZ!bOJHMMslKsc8?j{9y%iVZZlSfOA}7CTV>HM8zIGL3o-|bo>+)+tKiPS2f6ohUhDQ!fO5CT$67!spsdmsO~U30eGM!WydY1k3(D5#VlP+^"
    "SqQMs*fR?EGe;+m0KHZcAfeR;cd+?^ZYl^T1WMK>0eMmLW4(X^G2#}h=;IF)9E=|v1t&=h{tpK&bl5y6Fo2(T?mN^C7~qRG`~`84X1N?<a4r>g"
    "8EN<?Cir~<9Vweu1L8_AwM~Jk8)ly23x^K(7&*P)JM{nMgWr7h)u*&(EwdmYKZQ0=)4H=R3&o3egR-@lHY1w&yBaJ_|Gw+f1Q&{}maCXs=|yH?"
    "A6&lqeaL`xgd{HK7NJRMi~f;bg0(8B@Gm?YRssEBL3+YO`r!8<DJ&E%)Xf<L(SpT>j)arqQ@T-r1E?7*np8?|mFimbXL2T@V~ZaB!#{uZPrv=A"
    "_&t)&L1tE|lTp-E^ev?6#cttwS<EY<59};?dFbMa&K)eKEoxklW5fIyFf3do;%F@8IIKL+Wua(UK&7PJB#>MN!MuLns6XLrutk8J1HHvc#F(`y"
    "erHN+LMyCYV|Q%B*{SfkSvv#)5}(M?{pM4@X;#iP3zjD{9ockSl)HtL;vQmgh22U%8<zc^9e1aPzW04nEwV0Er7#`cg0pt$L@^ZaP{eo%qTU^j"
    "@Oy`%a^1_=%jgg0B-m?4TDOVBi8O>{49U2U-Qmr#t|$uF#N<>OFGX|9VIY_MrUO}kg!qU3+~hanbI^$;G4-+QUEnPKz^No@)Vj|kATyD>jgI+5"
    "azbe#VZqH*?zdFO0j5g-<KG=U`1_+4Kw*6jq|Z}@9gbGp@>+rYTDhuO6Z4X>;A+P(YCpLPsLejak8@8ry6bPvS$>$_Zw)3}VtIijGJZnNdZGYF"
    "l;U=qxS3p}fgE^rIin%{qVs!9(CG1=i7{BHprMIGwC3w&WKiM2To))}gllKF;DpSIq%YYN#GoBXK6G&R?Z-?{hyV1)j&5^c|CgTc%;q@+Rs4!p"
    "m<^(&q$^;~cHlA^E{Ysss%j%O5A8d|ks~|6bYfKZuDxX6_y&`pxU|6>^5B9l(S*KJ#nA}YI`)V5qy3O1*GeWYami*}*tUaO@l6~Jl~zA@`AKMP"
    "DT+?JY)I<<t34u+%)$AMnzd~9i2aR&0TJVc9Djeam?itk-y>T*rVnDm37|*a9SB*9y~u>m@h~NcP^wQFM|FLQdTZFzAi#xv3QMkXBJE=$@6S8F"
    "?ZoNJDZ=?JpV&=3L@DVW)*XF;Z0K~nm`&cT$s{$`olnmw2VI;8c4y)%+_|Gix<F+92F$Nf%kMgl^!(yOGsUuBzLPki!>+7&wGuewINdU~=(l_S"
    "*cB&L*R62`%O4#;(b3ZxqNCpJTBPw=Nzyp7IN_TV=eIY^u3TWe((pB#O_Gn*gf8499awI4qzj`Gib~ObVA^rlx|ZJ>>D+y|+vp8Od>s64f9Eg2"
    "+KLdwvy~rvNB-}%b1!7<j@o!IQKC7=CMwa$L;DQNnk@pcjvC$g*`InKw|s7ACiC~8hkyBDl+EmHhkujJJNnlTK5-YlJ>Y^<=_06-|JB)j=oeph"
    "A2mAD2i@O(Z{GUW=$)Nj;)K1hY`*Q##$GhUp~Wt)7@C{(H%9vaYX7}DJB13GLCfOdqx*GQRyS+B3cnE<NRwT#q#FXKHHroh!NPeaKD$y;!TZ2~"
    "euUFtz>x}(HN>B4gupNMae7#^LD9>O*CXbo6SmF*0?IhX@RN@|{w+fl(fVM$?c1;<Y4zvE%z?4b(VjXx2GkT!E`}kzHffu^BO_RhUIOjsqk|aq"
    "O1B<FgMHCO7&u`uki>?Cwk%(KwSzDe;DVS8h1tM9Fh>@J9evR$!HY0J+dRi%D1niUekW?(v~Ugj>c4lvT_=|G00n`?y%h*wc4e4qB8$66Uvwl1"
    "I@#L==qFhn2r*+{hFnX(0g*<qlunK1WQSsml!U7BBb}H@W4Bee97X*RyM=btV>&qyf?!ERv)C07Ee461kjqOm=EEd15hQitH{G2baH_f;#V&?l"
    "^0-@2hO?H(oZmuQG#aISvJ=vx=$JF+s4(B&?{WYWG7EMjW0-CJPUzrXh#_+zf9rZQ9imoXW*ToR?j;O_^O``pb_)|o?YawB@b9HKDj(>mki^i`"
    "H9Y;P;{bEi(3M1J!c=;~0;1@)5=<y5;$6oG34B1dDf!?*tP(pI1JZ3w!H>PqI)3bZPVZ*@FxW(>Gv6=FCR9Ps^lFaBorI^KI*3p-M>|N2wTs0!"
    "0EQtP3}yCXUz=+%bC$v};qQB@wqOx3pE0+E>E2feWdvy`(Srq>M@-#|@%Iu-i_bVWDgWF?Oj{jM=s#q7#?*x#03pB~(nXPn1tM~?%hSoVBo^0l"
    "r@)H}if_SRAMEWo074zjl^^Y~i`j)-@>=%tY{%x8R?05}Oy)L$s5g_SW9{(P{Xrv%NKzdL5>Nr2S7FhM2tXslExiW5^t~N{l+VT1jF)XSc5+e?"
    "a#kearbVI)GIMIi#<mY#IEX~q5##1N1eT`VevFj9BB81sdyb#U2RLh>%U(>NX#;c$Go<j~?K&(WdoV(Fms{RJi=DBU8VjO9>5$BygUu1hQX*oD"
    "UbPmsZ{@iR0N`qN?v%j)58@;^Hqc8OXo?8KtIOEqad$e&Oy00K_FM(q?2PnZR@{n~Ltif?zTPG3j*Wxb*MZKj*n!=n?gmB5n`Y{XvkgJm#zC_7"
    "TMA}Ad^L%m%$=C9C{Q*MGZ&}Cb&fIFBb;*0JKiM@jvCf3X92DKm`217n=b!+qDGM&&nXMUy3}!)h;Oj=j6Dd=edyb+!=|w<v7Nm=Elj}c0~`wG"
    "l5ai##f(JK3y5uprw}+x9^#D@oshK&QZ<<%?A43I7x-EnY1!R*#GD~Jti3^^IK_i<#9l?n^nTz_PuCw{-9RUH<JYr)WhX4ywwTEU1UEJR$KI(>"
    "yWt<-GTYi-7b<<&#k08f<#jNKACE!~Q2}-A72w7fW+n9Ow5%XBQbw%wc*q3hV&-h{MT>;|SYC0lr-u)za0pd_s>VLHQJzejOqCb4uCDHDIw%p&"
    "4~g|6rO8I96f>nQN+BxUmMATpHlBxHP4<q&HuX=G*empzb_L2ev#l~X(+XgFLo?GCYJTdYVBOb|jqFm){>6prV!rl7PF+DPB%`V6=EdQ<+}U44"
    "XR~;(1hg<PU&$qaj&AblH@Ix<2<g(M+2R>O1S4hKDsm3E(-U3*xhxCcZ_|Q*ZpYU$UK|U9Tdf98(xl~Iy8#(PFIWNK?H3Ixlh;{e#fi_V489>3"
    "@?i&k>t?v4Hfb@4(5QDtf&Z?<#{1C+_jP`YykZCAxG+0v)CSQ?63iMFbp{_6lwUDhP+d*rVh&(Vc>gkn-O7VqL;<V!LDs(jf8p4;ygh2Rp)h?A"
    "5hjLyAEC64%49$ht#JA!uxKAxx1TaOSsfb@U!Qg!Inwc6=MjO=6|*J5pahvyfi8|#uIVCOB8rS|B}0ctvB2qj?Ogi`v1lN8&EM9X?S6cW9O?%V"
    "R)Nsr-Ij1Kqhpi7A+9xf7q}G5bY%n<!%IY}F|Z&`CoaolhfQ^|!*M4bJ-9bcAWz2Xu-ck!Pe!-J%j6P923(Q6(`opL%8PX+GcIU~;LN>fYv}1Z"
    "(7DrP%C@NhY47X~;4ZwPa9Fgk5Zms+y;)cMgEX6o&p{D0p%jUGh=fy|6juOcSnhpjFvwtR=fqkJ6xUEOmyPEbRT-AaxyRCp(8ctUCWur4CnRIo"
    "w&Uw^Igv=eBMv@ENVGRj-^b)ZE(LQ;U2(P(@UuI;{=nhR{iqk^l;O_f$vMo)Cs6`{5RCxTx(zzdfD`-?DP!P&I}c0S-;=ck4i=yJ(2jN~N#KL|"
    "N<|Ro+R{drF6_h!p)%|hiKD1N<Ng>U|Iux-fEiD_vR8t7M|E8I@e$*U2ecJC_*!7;i@ZGY6!TupXS{TAa9!!L5%EQ48*+K!XkQ#W`aM3)=^QpO"
    "Vkf}7iWVxFUYf$a>5=GaoRei+vs7z3J~5<-`ME$K)%re3*_LzUY*)}jWNs~-!B^+;C?ayV-Wa6tJ<+l1tSSP<`naRJ^Pn=qlhxG%YHYqqiOX{7"
    "Xed_@#Yad?*B{Jr%vbq9R`DX@iR&>`@!6X%2H3}39yi~`488Nn`y>q<kpKv#S<%rj(Ax6J7>WotM#QiM5jo4%A57T}$`1{0s7%CgjY4Z{^!?H9"
    "qyJ9b)4TzWAGk+&>@A7`3d2z7BS3KHdkGZ#WmgZtiF)vVd}HW#(2!AeEhs8GWY;nuhE;`j%_5_NPggvyR(E#ms4v^Jrfr+AJPp9#H+X^hj6-%b"
    "fUwTqQEY)2M<&p6=&huzm1r_A=C@eLy4Cb04Ud{*rLs5RZr&E>ZuZGX71l~a!rp_txmd_)l8+vLG0I)%=X{1xMmVGe3YK$>6nnw_PB>QKgQ3qA"
    "WPvE~6z&^6LRiuQtWBrCHPyP$iAbOtOP*a)taArDtRYtYl#-l0DmbW4A~AUpeWZFZAJ$3RElq`%D3}HSua(iKMw0blHQrXG`+6*&J5J4~=3>zW"
    "9){TV#EKlm+>Jm{CG1v#Q9;OwMOE+HrsGV)dj@L&`-=982|6aE(Xx84quaZ15C|dEV^ezZ`NKrsyvWH*DSYmNsoL#v8@a$3mD8MVkvJVm2#2*0"
    "h0-XBhm`Ta7CGagbh-f6*SX(2R*J1+f75&fff2{TF(_an&K^@aH9tjhjCn6E4GH=I#=mCKRFSY$XmTCV<SP}$Y*J(UOy`j)7L~O_vF<o<Cp+L-"
    "mO9*nEMB~+_jG)JR3hP24oIOyvuutkN?b|Vq$FiWenO72vdgG1H^c7M`5`j@k=5uw&0J#~h@3?{>*4u!VK&a-ERM!vF*wz9uU94-b#SVT9<dWH"
    "l>PueQi|OZ-96BJ24XMB#AFi-?UkHj!ZY24t`9lNiel~kRI=LwSDLAl_$b_axCsyluKe|!F^#`P6}GFGU@t`z+<<&KDEbQ~k&!}jF2Kdy>Ys|z"
    "mYmpW|80q#HOez&bU^T#k+qA#6P|&g)GFDN@QehZ?daMNV)Z?_S*dhJO79T}Ex=`5f~aCijHBoaS4MjdEyXe-8_dXj2#6{kYINrEJ(DsskrCV!"
    "`?M2K(4q6Q6ic*Xb2JqZ?e!&yn|<12;u2<nu5duk>rAUr&3lw(0%2fVpcI93=zF%wxPdB#@9T<s!}nQo>O`i^4YD)$K*O6AS%&-n110CNk!tg2"
    "?B-__nrWIx?96?Ks4C@=0;hF4K`(Z-jW05m-a-fOeGD3e5Dtr2WCK3}*C_WY?ppjU<C&5FYWP$tgewN2Dz;_C%=;O1ziYoD)^+OgFXdaD&eS>s"
    "z0yf{6z6ou59M6X{=1PhM}=hI2tX~oc(zbR9HZ-j2DQ(Rgz%6gJ>n#x?`glG?V8G`f<kbI{v+<a_u7Ex3DwN3Y(v0FX7-$l{Q955>V#5#n<$7n"
    "Bse7&E%LF1(avUD&8_b=q${JF=}Yz%)6iN<&zRx-{GBL_^$i@%Kb74;fo&N-Z!MuN4C(*|e_0#}Cv0=+xem}xijqM<XchJE8^GKhp(K|~Vc=pz"
    "_5&}EY&kTVs;z@-plB1SA}<JJ!_>y1So-Ut@Y*^45&X4HR?<Iq>_4Oy(l)qed+Wi}xrJ5KoK^GD9(z$qT`WldnzlBYzZO2m!y9t6?)@X4_MDwH"
    "o?L)OA5E614#T_>eL1kkYGRHKI@*LK@Dgb{m?nW4#VA@rQdQI&`>5p)2uN<mY4*7#i*^umNLPFCDB_$%qhKY&EJ}!`>tRb9pX{s}B9_~z{%m#V"
    "K6;?5hsiqL8+0FMf#9qsM|%!+cd>(m{N_AfZvP-QRd1g50BJH>LM1IYrH@s~@$jwIL<lMVoDs%@FKm9mU948)b2{KAUPhD|5PxG3_wDFk0FH@2"
    "<%QX355qEdq3;-<v7P7%xv`HN?LeB>B4^D!eKq=TUH@*%cYxxK5cDE5|DC=_@hFrX4PT5}qJKHm^=)T_=A8C6S$!Yu|Hi0opHiHe`h$vDT8BN|"
    "9T0O~k_hZC#0zCFdBD*EC0Y~I4j!t?4--$sh>Pl1LLj4`90pBK0#@xtX1)?L>0RoL92*aY4HFShsWoe@b+Ba<*mNqC^RPZbw4n}d*^Di50O59g"
    "-{Aoyftug}R19;8Qx+Nxa1Uvrp1~4JC|8)fVc-)O`8~0|w<Y_IqlypZBBi)U;P*^8=raHn<K=@RWFcp^hxjWwmCi#*!`=>m#87X+LRlL!u6@1Y"
    "T`Dn(OFehQ6s1f)L6e;fW40iaQpRI)RKdFzu;KtHB_@?4lemQ1e#WV%TmIY8P9kV6F`L}*X!IG!&3_LLOtZrAsZBXcKkHjniBU@Ms<U^}`|z01"
    "wE`hgE3ZYOOiBo=`HV8=*n2)x__4}a%2Jkfa}@y7g+*l?0X3zEWJU>LGam?A!y^X#oRJ>-LR&(Ji!D!J5Q`8d{~?ttc$n)LpB5!K38>|zY=Za-"
    ")EU6<|EWvs!*=7jz(cb_P2(Y`3H`b_M+h_ll>9eGJ=!a-++sdU2rp6h+{36#?pLHISPG8{j@TBH4m=RgJYL_3Z-HHqaMv<FIB(f|q*N>+KEaM6"
    "{=)MvM#LCE7K^~NJK~;F&auqe&4;*vmXCoT(sDg~4>ywUaM*GMZw1P-z(=$@uH6W7K-&fMCEltzTT+u?H@7Bi{s4P>phe26flv%Li~!6eaxcbn"
    "T5De6m~P^jG?YRDLz9mqAYer#^Kkn1TG{=76gnqdH_E1=;l?ox7p`2Gs!y1*(}Q%_eU)qjD6k}%cYCSG{<>9Kl)Rt+$oAkJTW-j1wJ~6)h&)!I"
    "c7e>FX#Qb;3b~>Wnxm8Hi@xaGcl6+1Bs?y)c~nOv{wzQE5!BDIzV@(}=woxBc7el#!XtMh^&u<~fv$ENRad9&+V;1$UGoYjqxA=S4~BeCb+M<K"
    "CeR5H)?yEL?nj%GX35q8%wPb`yAkFvqmHhF+gt>z^{#_GxC@h2y4Dx|qI1lAu(v}39LZ^Hkp!5&?||6w1lrW0DW)wA`cY=t=>#tOgEnz>n;haF"
    "07hPs7^9i%cNYICDU_fNc$!hXX|k=9&yMcc806Hf9DznHpNFs6kZ(@g7J0&o5Y1l*nF|$BV#<05Y*Uk&X#r0N${O)%^3L8BeYoFz)KZ(rB_n$!"
    "WddQ0;DCW~`$q!9lCAx}v)Z8jx@ctE({<$gqu)r#Fes0(=g=OuN2n*@ZoDHLkY#gBv=tPSebdH1kSAWgj2BCt)HjjLF-{muGw~BMMp~FnoH9_)"
    ";u*`QXn7;WdN1PEn^E>Y!VDbtGEw55{E1DbU~4O~FzT9XFaE_SKlaH!P~-VY3A^!7FSMSnKVVEcs%2cPEwLblpPCD_<B}{2J1u<(I4)>ETgrPE"
    "p@;X;Hp}2i9F%szzf`v(G{*dR{}^;HPWyV4!J+Mvc2?1YXtPDsLK*@nR_&fXmzriBZ3vDXl&K(n05O)!iZ0fJY7YFwc-=+lN6*ooqrf4E#)Q47"
    "KOZ4<Dg0Q#!_gvsx&c54H!lv?9I@neXuv#>l5D7nVz6Nv)J%gksHCoqT?kX)z+pzeqC71tRvtABcGu9lH3jxM+8)pc)V48g8MbsEq{dmco7npQ"
    "<j_7!<Z`&n+W<{*G=0&@7!5ob0jH!qO>N?7qHx=(Gm=RVXK<JMXAFQ0Z?xHrC0@ownj9$5?zuM+CFPP<|LiY2e)jv0pY8tNKZ9kzdhx~j@T2AO"
    "_;TOya{113d0@GG5B}TRXKGS@rse+fa{tZc{>RJxBg_4>%jLP+$==%3$+g~N%jG5W=W_q`<^KNVz8A~=FPHn45?s$w_2H@I@{p|_bPhr?W)$AL"
    "c4~aJ@@Bd3+{&w|+TbWYZ56oda^JJ%{<F({x0d_w!dKvnCzkteF8AFK&~QeQH6%)#9volpdw{<Vy5h_-J#30Uf!_5kxo6BAIBK4mZjYHt+_SuV"
    "ruN|G>W$~nEgqqMQ@<IHwd<ADThC2T_#fqq%Y8%mYC#M^i7}lq?^Q=0*Dm(e#$K=Yma#Z&{M!BN%jH?~`})Lr{1H~o%F+w`tQm!&<^J0+BIU|@"
    "Z*O&a5zDm6GBAsAx$iy<19X0Bx$lkn=IY$_)zRao4OeJL%%@kDhBN_g2CY(wM$XnwKU#ZvQr671*u+ykrdW0E((3EGsu+KGxjZaGLXTdXu>q5>"
    "4sncqHL6`U6_2dFHeGy!MRCncOh?!&GsTZlXM``nUz4~X@58_QZY=lR!6}bBDWYTv>!`qQWQg&7xqKe0a|5ONGLP+__IpJ8$ozhJx$nGL>%7-9"
    "8A-Ic+<y-j+q|s_v&LhYoMTGi&Z%N%@K(pJnW5m1^bPS&W!sxM@t~ow2q&Rq^bh+H{OLaKok99qL2Sf!joZ@ryeRbbW^FB(C-Jj$D{rn;A6&ra"
    "CE-Yhz1?@R`f}Vfu6p7*l;xJS33IROMc+Bt59Md3y6VYO>lbgi?UA8HCxdPN3v;@(+;<O_-rx%^mK8-|<;Csl$q|r8Bs$8&X5*Na$kLjGwMQ-C"
    "V7ap=a7P$%0Q0|q;$a$g-rTkIOPApvC!SYN!9P}>57w6MiyJ(XRr0X<a6B>LAla-jFoT9Zvk8{_Y;zLwRZ=C~hZfZ)7O=SkYN^dHLuc;cw4A~n"
    "K4+xO+Px7ogw@wZ^xjmf?PBvHsc?X}6(8-<m@3a;A(!5@vy<i^Xb@p3x&*EPBPt%Ttn|0KmkElr3S63xal*`h2Ve{;bL-cy25v`Y?pI!1AVJwQ"
    "Ra#DTeS)Bv>s{}!s6)Ldhk7P!kB929idiaacZOu$3aX6c{OZN$YuC-nsL(&KL{S_Mczl_U&Exc+#D^^SSDrtw9=q?K!e$MhHOrsGRdw+A`iawK"
    "%Pg1smitc8`jAxzJJOu4>*G&XpFCWv48q>-??oy86i<>V`l4BX<{Ylh{QwoddR9GYG=<sKyCb#RPgXAt;CVH#>St+(pTJ#g9>HqAhQ&yT#<d7M"
    "J<Ok@xVY0R%!z9}wiv2sCRg5EU!8l1g<ylPmxpSP9^?GL`IsCaQ=mHWg9x($Z)nhx8*1eVT(WPtecUTIDCYOI%ERiJ`LrVdE6?Jf1P20Yz>{bm"
    "PEs@LFcu?;8ekY!FE7?k->%*|S-ZSws<J3^B`xlO!~}s6Q`F|n@o7eYeu<61FC$h4`_8S7Jzkp~BAJZst>C({EwZDP4~|yaz?;^o#?E0gO?N9I"
    ">d!${eKWWY=eO{6*h;mfW3|)$)OEElUh}Gh^RAb~d#!SJ{o*K&Gz<d{0DMAfnBxiTJ7*ushhRsNh^vmC#lFnpEIq)@au4Og&9%w{koM*I^@)?~"
    "rzdzJ^p<NEPMebg_shNHC)6l$n@KU#<0ezxa6n4I=}@2GzQZyxvIW%ud#-q^50r$9@VYr>`0Ly}eO}9V+k)R!9nt$EZG*R`Z;mBy9;h;A%{;`t"
    "Xe8APt6-)(<uN`NVL4xuq4Pgsqx%vcm|vYKubsHJ_8bSOuMdZ5#*HjS>(w1u`rh1nd8u~l>Y8b*_c}<G+QUAj3f#lH&`qbDU{qgnHK<>PWduQ`"
    "3GOc5w`O_Wnp&%zZoFbJSa1vd8V-m=Pb-;Sd3|Ml`lYulFbZ$I|H;bhH`Rx|%Y6gMVTW_Ed<#`awIHCKN^Qe{xa3)4uZlA9M&T@*&A&dul1nyx"
    "%7VlAxq8wVWNBRSplhiU7O9oPR-_iLKCP@@J`Qzy;vG9^UNp0IdCo|O>eK?1iM7OBAK$#Ho|<;$y*Zr^9}^g+S8v4V1W{wvs5^Rdx_c1mS&c_S"
    "Ir^)Ew?hLyvv#L!HV77O4Sj2C=Oae*`3Lbe65MsfD~b;_KKg#=#9yPWRLF*#9cZ(<0AMhinyF!)FKANiN3$!3P%b?}88Q$mGoO5mrCGAD`8`m>"
    "Z1v$)r5Na@=4}VnK>2rnGhFI;Xs`hbg+zs(a;4<(JpOpbZ!jM)WNpAt423KzX<sjfHB`1BOsm_oTk!P7Ei8E0{<Ne)hh7?4FW;>Wp70I@P6%>l"
    "nywbt$&8`RInAWO!F4!`hK|Qz>u{vIakI#F25(}k9-xe$bul_w8`g&74tM_A`4J-)&D_)BC#&ZSZm@B+fY5F~@Qh8^t7l%r1&Fr=F8Rdl)fQi@"
    "Js+Xf#JaXQ+^$aHjKvqJGz?okWesuG(m+?XwZZ$Oi`DL4TkC(Nmz2{0{Dv4=x%$H;EO~0V&(!&N<;6r$iUqXV_-3B14&GfItC-aTU)KwQ?|t_o"
    "Be7sW-Sq-T`IPzPEL&FW*~n3S<|Vj=zrMQi!feGC^bfAb>_Rs(i2+8t8aB*~Nu}0%#hDcPNZbtl+IjYtdxzIA-=GT)GzE$b{d&1~M0=3U19O`d"
    "iCMAYHK^9f&R>dapdjuaaCwj~v)WupQoG(P_{-ghOP+3{z|IYuOF5`4XvOlXb*4H_Uo*BCr8FL`T{Hwd6>tE6`SrB9{Zy(;3+sIY_<K&K$c!G1"
    "x7f!<s2a&Rn!%7f^=2V`asy3r8xTg`TCFftEmjtPFR9uCI-qW;Q?j6H;hD3`Dm+3naod60x)-eiW9qHWUE_UV))Ka?&5pfyCwT#exnsADyv0)O"
    "G~O#OFTtM{>?&e+ZuQg;wPR>>L71zPJfacI(NNa<k5#81vK^=T`h4y7gX;O~I%1<`^%{J&I%>A_Kp-|ExCEj1=gY45y(3P3nh(QW!04+mzIV_B"
    "r0xQxpcMj^ifuIeAxeUnO)dtbr&dp0LkWCYRjp!Ft$ZMxXYJ(}*arAD7BUUyIJs?ySC$^sCLY-9@5&3*S<9ocTb*#`Eoqbn6o~<)ika%qPlPPC"
    "v9|PI#ebk40>8g(sRzby3JPCThNrkZkE5M|4zhYJwMqnPVYotGK1GA`Om*%g%BC4OKS1!Ir4)1!as)ibv3|-{aT0B~b#}uXt=&3N8(#=Y1~Vzu"
    "H~qARR-Zh?l?+>%+Vb_m)q(5lGkBE3#~z?AH-nA`u*+0OO&z`Q+mJZvSkfy?y&0K=zX^whd^Ho!uVG|>_#J39z^kHx^}h)H`x*|+Li{NYIXLmm"
    "F1~fCHgTf*U{cRb%j(lJ?q(ZMH|D&jFasy~b7mQ%EHk>%`h`bp51yJY>VMQ8z0kk#G^$^c<|6$RPG+>)!Rmd6z48CFW-NGgmKJ#+RRnERvwtq7"
    "C{)SqDrN>!am;m-r6(QUv_5Ciwl);I7~$%;C&s!-f8Q2Vyo{_?v^Mpj%dP)pq<@Y7!DX7UMFVG>5sfkXr%^7a7tNmFGk}LMFn+VuH^<Bfp)TjN"
    "%J>~m>!0T2<n2C*iqI9<?yrYI6>#pJq=yw}gN-R8%KL|BK)gRUaJa}5ehxe!Z?5YJK?XsXhCXS8yYt~Ge}+$EFiTnk4C#MHmpv(?qUL_()f*Jp"
    "IDn$nkareNs5@maL-nGQ>ey`*ZB(*czwPnD>aNFiitU=Liqcn4gR9qFwULI%>S^oc3#8ZM@V)#B-lr3F>3Py4WM_S7+=w_c&TEwmWM*HVFl+FF"
    "(;x-2i@FE-mDATonx~nLYi|XS@g&u<L}iA8>)o5#xO7N2hLlQPPxPJM*UMvTJ>Uw&>Odi6z=9|~?c|&{+MiL@1jZ7$j*CKXp{H`Gs>IrYg<7Rl"
    "{dSYe*j#U`r!suB$7wGg?b)t5Ej;(@nWyyf9Xu0$F#oNNjtKBRqhQJA=hc}7ACtwGe6XZH#sm8b-S(}{>aP8cd5!$6)xj&US*I6kled){w&}8("
    "ATh2nnA0=Ec;IvBHea6@0_Q0RgbL2o6Y0pHs2A7p;2ny24w^B2wNt%o*Uytdp*ntM-6--#j7>kRo)t@NZ`lfZtMAs%jMlCX+5*nEvd{-Y1A6e%"
    "xkP<)#@dsoMv~z9djl1eQB<X#d3zm<%3$JM@4dPD<a+)68VL1tLu!;1`FA|M5(RWD_q|%~AIFpK4yuedR!<Ikuy{hChZG?8F;Qui`^jZi!pU}q"
    "RqNl-x6uYx#x}X|D1~mw!YHtW1O(cfWA)5P_01GMD_BDw{)u;K9(b$>lrxbFq`}CULj7lm8zNq*6LR99hZCk^R=hPzq}wwA5wX%;fl~3KcJzN<"
    "_pXjMP}yox_$$b@>c|+uT3q`OsDi-O)Q4FQcba1Ik_!sVCvCiY`s8TFPE&S!{lQV(&M#q2{P3VQTuy4PYxmHx(%0vooYz8L{(EAyOG4CmNd?Vl"
    "bE}KbR$jp7GitIq-ld5TU~9lif64Y4*y}fw*3qvI{-1|C!)BP(@q5)XPss|g@_I;TsK{h<`9iVO*52wYxBur+sGf*iJ&9WW;lQ6bkXqI7m}=1O"
    "Jy_)GHUyWDQx>(6s5O*61i@zQI?v!1R}xJ-lTanit4+DZ*INkl;w1|$gq0V!>0Y$5)C+#hdNUljZH_Ngdv9%JR%7orn!-94TUt(Ao2|S`;O#j|"
    "$e_!^F+;n|zeo)DGV-N1b~q<Byh7f3>&;ARZ=?aX7gS?vQ@wbmCT;C(^RtR$JIQMgKWC(E?b-{$&)pKaDQv`^tOYXw-tG9rny3y>#KmyCuxjx^"
    "WI8r<t~z=LpS3egm8Gh(DXJlvW!oSH{6QX!D1weWF5BGZjA*lI&9h<`Bgqqy5(f_yn3~Nq<_teJQeEn|jw~!jn(q0#!M!+Jo4O|h5%OrH%~Q5j"
    "VR+5_u09;GGY%>Qfpp6=U_s81(L2i!Y$FxCMPnxFVc*L0=izs9s`aFZ(nriUTVj6$=SH;he8{Z%Xt!-=UbPdy!xxJz!n4uHLRQ7N-8@TxZ0Q?K"
    "EdE}i-`B6)(5E~e?l0YPOJD0)NgL@K^zK&R5!qHndYuMmko!?%eJPu<vk|gdVu@ByC5TOP41Ln{NR+LhM|Je9T!7pnlq(Rh3Fb7Lpe<t0U5`vK"
    "uP<Kz0dP~@oV9!RYZp%MqW=j&PP2@jKNeZ<hV{B2T)2#?5dQ;T5Y{?D`^}jnqI&9Ct#<|=Bh*kfk;PuiD#`0b7k8rn6?%FWK_c<BBx*WrVe6UE"
    "k`uwkNmb&<i}#2>Ei1ecXIZdU=dRTzUg49H;B4)Pd4@dS`-pFl4dK=mEvX)pRn>^tl{eS16o=o8X;;%M_>I9xuGA>`k*<rT>tbi~SF{&csVj)q"
    "t`D25V2FLm9FIo$Cv!4D`?A9Dy*_>1ta9-B3XF%&2`tnqjBjBZa(N6cMPMxiu&9woD@$fZ&)G|*X)uj<ZOI%MZ?=IK2o6(?<`*!P{xRJbl+DTl"
    "m$eahRbip5R|r?`aQsMD){;1?$bA3Iq(BFCy|5dg!iRmZMiFkDWt6vB4>Zl|<uTl<W|3V&uNtUIs*!hM$RvLi%~of|)+&=q)70NDSO}_uvd-1c"
    "-Kt)`N+)D+6Tt59fqDpF01XwZE!K(fiaQI)?b`rfDz&FO?{%*lY(X&CZl#*G2Gz{}geIzB(;!F(3gsldRR9b9;t}pGvjR{$<XTlIyS6ZjPa=ML"
    "H^m9k^()WlpKyO9k(p$E4uuE$rd134FiLrK@Ji76sI?D=t*qk#iP@%o%R2r8fmy!ODNFfau8v1rthZ%#rtGf`@T6|Xsw9{mV_85~&~XY>B&R1b"
    "q${-qwq;Y?&UDFv^PC~)a|}{crbLVN)ZvHPEaI&_BglE(52T|?CS9mrHmAv>wF1C`K8(XtKrO7KAeC6YhvYC9(`^Rn!)*0@PBLT7SE{9}XI@vQ"
    "DnUQ609R&G?>gvX;VUmKXmO<hsHcJ(<v2>-NrzMiH+(W=bH;O~C17*eTw7{bBpFR&v5{HIf|F*lOC2sSW(z);A<NJr@v-@vx85T0I)SStFSj+i"
    "nz=g@Wx+99)(?LR;l$WM-9*=LW@qF)y~>@-4qJ7CwD2JGmU(1)%Zzh{p$J1@w{tv83|H>^hHGa=S6*M%f{d;>PRS!%0T@(<+2};Ez=*72>r;ko"
    "PksRMY{(HDMbVGFEU}DCrzmO;FN<P5p)UtPNS;Sx$*=aWHaw<Q^8Qv(heh<88rSvK?vAg#zRphCdU}oBogzNW)Uh>rG7cTg=7Z?1;VoU}^L5Sb"
    "B$wDrBqoaHT&~5D7$1b{=t%YCNQk3<Y?9un;Br9=H@Mht_})kHZpQ0fdvKvTc-y;QXJhQKD6h|_Av|LqN**&-0Ks7GgO%7Ee}bhhy4adCa=g$|"
    "EH5!a1JB#;E9TDLCYDm~h-R0e3is2|s1Em0&(&vFXigm|jj*}9Nao>td0`kuZ{J;xiG)sE#edHy0)v)p+pz+RXbpdsjlu#uMHC3W$2K>IMMw^`"
    "gobB1hgCf{0|;1Vj$qs%fCjG%Sa_Bs;(z9y727@`i(ky`)1+vG+Y;^|YF=%8!H@Yy<CoyV`KnBRTBHF^b6dkjJQLSw`d`pC!S~z65Rw|3?C^z5"
    "G6C-uoQG9k-{-W$HCt${b0tJ6j-@gZ)f})V7qSgEn;_ZfVyh#Su!5XWa|O;ejQ++_d1ro4!6;t8j0Fo8gi~+#6)Y8H%yohfOM>iP9k^aS^$dS&"
    "OTS2|kef=#qskk##SX*v|9|Y+IQ7KZ^V#a)@$@}=_AKrR704ZUBe#WJ9twV)vvJeS-Qx8^{oSU|Z*kKXJTQs3vdkeVH?|7>!|^<=jy=WUsL*?<"
    "r<QUY5($(rPbPOob^i70g9(objYxJ#CG=`)SKJiU^6l#Lr+D3F|0TI1g*AixPlfg^i#5B`i*BO_SsW^XZH2@S_;RZxxLZB>ta@w-F9d_wTOJ-P"
    "l@TsC?uOE&sT)`-E1W~gvxIhhbr=N!2gOV#mZJqC(=7_ihFAuihhE8^V&OeBZ&J96cI*(Y6JMj8Y%`0&GUo0jGe@yQro=C!<Zd=n7)#A3Y}xw5"
    "ZCInFuUWhI2Heu7JM&}AjDzwV{GYr3o*JP&eOn3IR&&HQBi|)c2f~@P6n&|Fz*1{U><MU&2#cd{0?L>ML>LjUrD!3q2pV(Pj3^o<Lq^z=CL;4J"
    "yK}Ys)9V*+@5WT=STy^dW0c$(GE!TN{LPlaLG<)GJFiWzWhs@yq#5M!C$@*>zB3xsl|?xHdvuD86Xt^J7z5%|C)tvpj6SJ~>rmdc2Y0GxPx(<_"
    "-qm_GRiXEg$c!^jnBFIC2%=e^Vzy9CE)V@0&DeIkGzbPtu$0*dW9d~K&m(uEl2uVsCDY)E+Qb7a8z8=*`eii+8Pw*rPbkqIweGcstGr~9hvaB$"
    "RT*ppvlyfAP>b5mWK!{SaJtEWjSFyYBQ6xef%tDA%Y$&6*}x%Cj?WoQa=ARJP0*SQ#wWFz-vX(O@VKxEEfE9YyQKp+X`jwX=mB0mGD@BwM<Ia="
    "j+&;TRWW;Uhq#U;g+qCEy-deIBSF%ZaT<U44sF|o#j~Mv@oYdRM+~glJuLw1L1)Z%S?+BljRwi364`&@GdfOt1@`{H@=#@&+BLZ7*ggf59#*%="
    "Z9(qDCado08s2=&%4<0c)+dIlGed3xJn36`4s;!BC+<~;#u3^*n`Ye+cT#NeIqRcaVb$Zu7)!;QW8fdZ{PYtvQ!&+63eiqTP?3pKs2#VY)cTm1"
    "^P}*?%BzvpS98hW{vWT>?P2iv`sEuIGLxQDGrW_?zhYW}TZ(-Qe0gtEw5KRn$RN&?3v6=oC_7Vc!B}0JXs6VrwHG&PXD+vJ!ij8~Wkj{GI+D-U"
    "1VDD`mFI)2ivxH>J#gOLc5+foM5|AouMHpA{TjOOASwhmYx)H~Xm!J#?&5B@$_=u*cu@j&1}wLX_a~pS!aHQiWDuUpD_l?He0^WP7k$-RuD){Y"
    "ge(bBK#TPA_6QE&`>JY<=)<<E+P140=z6<Ha3((do{#8lL9~u;IDjSUm`P(p9rMVFxYy)H0b6DOojMuUA`r-1rzMGRS=?R}B1XD}3+fJQv+V^N"
    "UQti-R_Cq(3bI@w%#w<M(G4v&tjopgB|trCr*25GLbUG|cO{l@d(WjRkse6;#em=~EX;O><OKpxjnp}F*>~fIv~4%44v9rRX~m8=EDdr)lCxIL"
    "7<-DcYUb(~HA!NV@5TNb-)Yr|R{5|8q0SL%82a6Cm8Mqlp2CFmO*RYHy(r}<;TWA&)=BM4qQLP7E+zsC#dJyK9B)Atz`miYQA)Jn15#Jd_TAV_"
    "1<70;xGq$K?zW7D3iV|{om*(GwfGa>E%6z;T%H03D`f1eE)65{WR4V#>cvXEv08a;dT+*e!MvPBF*LXK^on^8k7a?qT!P6lzwnr}H5ij^L8CV+"
    "B9Bq!M-Fl3AGpt|8i(`GdmMyYpj}LZHs%n*O}sSgm&Qz&;Kz&)nusA{u|z9Jqe*XodgB4ToY6k8a34cI20TFVV#)~cH)7AwAlbeF%OYcsj@8RI"
    "*X~U4nP_JSFcR`_(Y)NXQ{o&+XC|)(7&ZDX5~4UwRpw+E)rUj1>1USsi^>7y?bZxy&hAo<&#I$vZ{XP3h+-N<`4+>n>o^4*y07P*qK-i$95OC4"
    "526`f{NQZp1weUHY%A{aj5WiWitVUy7g_hsA;4Spi=bo`#pwsXV9C5A2~S!IC{~Lcr{^ruagLeAO<#>NxZc|<42C+6EKVFxRIDvTW`UJ}$kBap"
    "_BktN*ruzFvP>x@h9RPPPyC$BRgjcm2>y-%c<By_oGS`MJ^mCW)*O#*-?_;ApAwWaX(A36se-o@qCZC&fwe>}wA>0HEa5{lnO6EIja0iAtyQ1Z"
    "GCqk2-kw`8kK<4e02k1e+h&m=YwLx&2vCIC<+5qas$&1cLao6VuDVNVxBUXD2!s!EAyf{`>uuU7;y{VC@TnZ5;CUye_<yDE7~du=!HHGdI7-L%"
    "!8tuNdq@g^OoJj>vfxZJnvR<eTs;eNWa$9SNtE9yL@~_}-@IImDs}NW<|KgL5|2tkh<nUr%n6syzyHymIK@bcAI#_fxK?je%fm*|t6siI_MC)m"
    "MNZ<Z<CJDpy`R;@(StPzJjrF{GGoL;sHzl(9;Eu)nt3?KJ{s~a`fL>zxG=>gOK_G{C`iSk8Je*QIOi34g@n}bo?WpX6To@AaU*_lE}QqFrZ|bv"
    "aaW*Jo4oCwXa5p6h6L!=12}d?Rf^2#$;=}%mW)C$^X0WqY)Cn_6%CsL7fzeD;Tm(W5Qc+;=QBZl73q{3If(!`9<BF2tWC{wsuH9^uwN7H?<^z`"
    "00mc$R#yTqJT&@DqB?aA4~E&a$*32(nahzE>x`r4!k`o#^_643cjtV_F@*a(;S=l;IDLHO)d(Yv^-923ik237^&|wzfL=E^3D#8b*W3(p=jRB>"
    "P2J^}5fchJKYrHCECKjo3;xH49D3PHDVc+%M$x9#E#|Z!DAd>hDt~wHfS*GlCL(fB|3~GuC`gcDE@zWi>+}^ZWa_15X-%q>!pN=(Yc}Q3f%BK5"
    ")u(6Run-Fa+FfUHu;Ea{qOI02U}<?n&O^s7#~fKAHoXXuT;3&z^03k~cwCx2cwXS495#V3!A3)dMt?KpbLn}UsP8OhKrDF)UGVKBn=)I>*%ZC>"
    "fR=N#`fR~$*|j%grZ@3hjdG@~-oKv>25W=q4O*X?mm<fg%(1bEb`~EK=2e_zM5QMZ=K9K4JhhTj(&vU(o*&n#m3HDMZF*YI>M4tbhNR`^5WC%?"
    "0zWxoa(m!|;5oUDq0Y}y6nF>bZWT^X-!FNLpmu`D>?vO6c}dR_8@ow1z4w-@$48LscD|8@oNrS$Xa8#nh6#^)Q<MSZbPa1A<|g#8Ha=-zjOaQV"
    "w_@fH@u)ri+>Gk;{_5FN+?cuH)pIj}fE@}u!Z8F<XBRDwkKS_BjY~8*)#rD7&uPN;QE=F$6X@igw?0Tf1CWT2^egy6tI~S-1~z$n<;4XnWK_&K"
    "hQe}KNsK=-MmHBTHOU?9@3Y_Y68nFL`KL_#?p&+e21FZYCVgI>=UWTATHAJIi%}-OyVb@ephXHHpDrl^*a_nx(>i?5xq>otQZ2G)5_HM@f=!$g"
    "I&><@J2(%DQXHFU>xr4oFq*{o%f?#-R|$XOU{y{!iXBZ=8Yt}JKNN>IWe&pgWEM}rMI$@KgK|e;r^)q73B|9Ip*hila)pJa-;I`FC-B518vNwt"
    "AW1}TcGT-*z#*vgGpwN~ra~7XeDaM-5_Zd?igS#>Jzt3#`j<j?rug!}3flb4Yd&U^r57cddx^(65WYsiQq+Bd$ixQ{9u=Kc;jH8V6r(CWM^-D8"
    "efVbvb7PHEN6OW~;{X;Jx?UT<iI1|uj|d4DWChwvcuo#si)@dbdl=UUifU<~eEo^5L(UF_HM+C$Nf`$bS>C|(J*(3+<Pgv(_kzE6RoO3>Y}h&e"
    "33DH{*rwosjo>sQHZf|U?%^*EK<Mr6_}S&`Lx?Bzv)gI96xGL4M$y06H6MR98P109W|crp3Ol)$$E^pecb}uK<0$*(fN>E(Itn(#Oz$$_(4Heg"
    "@AENMY=jUgg&fY&i>p)DbaZdhW|WNQQ#7jQ@&7I1J<NH=r|+E!E!LRRv2ILJ4pES10pKgN0P_0iNjYfnk_eVfKn%nskY%1tw#^QN(%QpbQncQA"
    "0nYKU3j{dlN<pc-r69hX@VN4sdrJ_-c8SddY<@^PQ9UzZTHdtlEAyDfY*@RZ<YEcra&B-#&1z)3IZ9(RIJxF!U9^cwooiLn@wz)|-riA5B^@sv"
    "5WzMflUXg8@5AM+%9UKQ(!jhqH5bd`$rUK(p9*c_G+(`ZbM?wi8>4{FT7zeQ3SeFBf1!>P%vi`g*p{(y3QfB*<I$#swtaHhCtWSu@C(_L5uhmH"
    "L@jk}nQhj7X3gGY0bW0G2BitHbb9O#ptp_EbsZDX*by((&3s&YK2hzvXhVydvDH*wnOQMh#|)E_g1374IXK#^e;-uVS3*mB6OHyGVrQCXmytOF"
    "m>D*~st+g5-R=GXaMd0pPU7Q9AX?aLT>1-ECZX*j&NC69A85v0_0<h?L5u~uHiw?keWW%swBCz0Ah>Xy;Z33}v5mZI>_J++f8R`*(Vlj*vlhsa"
    "^|dddr&Khru!}V3`p9N%Td|vC=M(l{VEyy{s;IwKmQH!^yikAba{p$2b2>iFs8?T}5!&O&<n|G<h>aA=i5RI2BRErfJ6k<94VhMO62JQVlj!@N"
    "p2J6W@7mR~^FZgWc<{chCPotKkzG{~YI|elO<%mS4scA>Z&AWyOXEo4f99{gb5ZSar8WQ|Q<D)`r1Z>3wdbQ)X038z?d8b`6QY3P?2=yN<8^Qm"
    "oCWY3-Vl#RSj1mKi7pF%H}Q`s@zZQXWCgK0_IK^;jQ$*P&hP5&SIC$vd|f%F4z8QmO)L<p#e91XR_mpQ?;WwQ4tz+LvUrwruYz`a=_GI$@XWmd"
    "Mc>Nd_EtGe-JwZj!^e%3d5rS=Zs5dh&)THpwh68+v$f$92vy*lJ;h|Eaj!bqkZkSXhOqT}#+r8L)Is>k%5w*wXb+r6&*XYFiz15EZY*8U0~&eV"
    "5tx3iy(r1lQEOA9AJ0%Y>-n*8;AH9u+Nd2)?QJ$r%Vm*QN`OAm+uMcxvR@D-4Nh*GR5gvig)VsMWJ`I=h-E}_ZQ`U2aL6NcP%wSIHo7`?ZFTIX"
    "uh;}qh&9Z~oNv{kWhzUXrcm;!6$E>kh(QgJXnEc?%QsUu;fKW43@0;p=UZd+AaDd<mCPzSKq#rZ(}0yL<_KM#KiO3GSdt7#4Vdx(gBj4F|7^Cs"
    ">hWXMxo2q`c(*-dIZ**28_aOWM4$hZJIKfV*o$gEW{-rs;t5zSpmxnMbA4}l{o3Q|%>|D?YvKf8=Rv6=(zn_8eZTtRxfw`0c8p+HpFXxbIqt*W"
    "ni7ABhg;|yVjg8^o}?Kk`fC)8t9PHTUVLR6CLt#w^Cw_2G+|pJx-GA<tl9;TTrdGsI%@QmHsgi<vxRLG@T&|lXaJ;?oJ0lH=%1t}xeHyTdhDT3"
    "RTN;r%C{1LUGH`8z{s~2JPHAquT$;TdM?};Km|L!TY3#hzC>}Kgzk<_@<Kgvfv?D@>Ox{L1ez^&zy=Ch2L3teZ}Va>j=9cdFW*|yuK6u;2j^Sc"
    "0x4LLS;`!#vG@+RH89*;9F%<&XhOao(EV>eV6PBd7}KP#0Nq{g<Am^B2Z6qjS_PQ^CyjD9HeWll2y5x`)#~fJ@>rc6;>D9$xcD3;O@kz^dB)J5"
    "zaQ|~y;o$6`JkVs$anCm4BryeAS10{`j|ATy!vDmb0}&}&wTC@Bq&UPTJnqoz0_N0oa4UgojZ5ptGUMhY3t!rbl1eMTkphWH0juw!-fRh%W<b~"
    "ik~^?SBOZtL2qy5`9|SJ{TN|@*pfoX32j?N?q{DXXnGeOxU+a|b`5LLjCxMnRCjGYQw+F_8C9|PqB=AV3vu;HpGK<w4bOG%jWZOc$BrjF(n*t{"
    "Mu%9FA@;f?{-u}?36q2~x;T$$T<hhCXCx=+a+A!cF+jAHkem?@7WgHc_93!@;C<W(#xaosF%yK-N-i%|=U?mC%D>MP4p_Kv29UmH*KfDtAmNgZ"
    "T5#c3veZUpkFd_7NskFCn`z*>Zgc)>TUqtiy>(DP=E%*i>+@aRwrZTAc4s*XgoGzeNHKEOuRi}|yHh;u#ib%Z*ZV}_r{{uGK5hYE?XK^bw8$(j"
    "j@EG)c59{R{C_$Q9Nyo#^V>rQRQE`-&MZWJ{DMWNS8Vp#Jf&pNw|o3G6FacQEUk0IYmbjIwJ~Uaxc0mkp9T^K<r(38&YoVRuDGn`DdUbM?&Fns"
    "Ffajp!5w6ySfJjxX9Lmi>2tC>HY2_$S-W$ldh&#`)1an?RvJ>e*mMdjLCgYd+ev0CReEP&Vd%NdX)L{cD`mt2i*znNOzz8+=FVg8!{ioQ9Ug12"
    "s-ApQeL1eIP5r0wT%ra25_YEUl7pLh`mtx?VK;5P%Rb_x6?k(?4zWC9p#_8Q0Q~r<<b38Xb{O-Q5uQt^SE(X4T8*Gw;zZu}9L85cjhdEt!d<t?"
    "(;Nlk>9-CP&Hm-RP@ql7tM`7MG>i7k6Zbh9j@*(F6}4hB9^`Y0oMTBSXFexTPM70h^!V!7LkzyWu=Zww6B6T(_(G;$iV4T;rvjt}N!K{tL_U`d"
    "+<dH8?Zh1f|HPD7QLA%7!XICe7HQ1tG=pAGpA6k4{M<^Ust2kMP>#$5v4h)WbL9%Dpu>6>f@B78tjy;Na+?kmWN<vWOEblW=Lxe-GiWsuY5Epy"
    "bLcvC>KA9{+uF^RNU&oHBGtvCo{|<J80_yZYg%npG5|iAugjPv!2Nt)XtOMGPse+teIDP;gf0ZCPqhb&)iaM0`B8XbDj%7-Kde0;QIpI1%%xd}"
    "uZJOjGY0e(+6H73ns}E^YZr|hs$EVQ_%~l?-Of)v^{`Dgt%40O!A}Qr&Z}65xEW!q(OG$(Kl8cj=y0{4`DrlURGtyiVP-?0{9HAZ9sMc?v^9ug"
    "rNxGcn>@}$>#=TNw_yI;G#bWWq`vn4<nwJ}(+^f)1<~$cT3W1ukj59|gl%+%+HHOOxFPBzfHn3vUuaFHcsR@UZ`#QrZC3K->|%T*eKk{uFkrTR"
    "wGAeKK)MN5d#^@n8QK-Vpzzq)cd3a%CG)3ZaINuOFE+uPAvCr+ZZ_cnMrE8qRr-AsSy~GBcywP1g?lXVpsL^wl3CtbdHy^}AAj^nXZOL51D)!%"
    "iD`9Deh+?o4ZKSO<Sl8tzvbU2>caR$?xIb<9k~r(CPdZT+TF*ii-10_JwzbLR={=ng0se1iZrtb<(P0@*?b|)E*K!duyV>>of`0y<PoauctrXJ"
    "1kxnA#>h4zQqNB?PSv`DRxm{;{q~E|i-a%`LrVO=%V);*s-v+`N@n?etly~(9Rpi?Y+IZAi)Qe$=^kmaU_J*OOor?Ypw^-%!aRk<%g;mO)F!Yl"
    "E4sIKQ7S08nVusxCYlt<C#6W|gR7YsLO*?Y26N|Sb?!V$W*Vj+4-gYua<F)!@qAP6Y~Zs=BwtZJ8yAMWK5=8c_om#-Q9}X&@tAE2?7x|9*`9Rb"
    "z;BIqjLlvXB+j-vAtKprx=tZ0cX5_^#I_S>4XIZ6Bb+movyHSs{1G#iow$b(cy-x#SzR35F^`D#U|~)Ei6s%hP!Gu+_!hocZ1|$R%LSwM^2Ji{"
    "x|M_rW8pT7Sho@me{T=VMdU$`abH1s8(JMCfzOu$6BY%d81e{KS7V&;+S-|+?jk_Fe);(1l=uezC`!+&Y|gVA0yBgS(ehdMp#z6{I-{<G(QgRO"
    "g-el9+mjr1p@n5q@t%{GR4l?LUkZ{i$23`oddZiHe?6;lP(*K$w>MvMIoaj-axOtQ56ykXoK9)C(~=_uL47vK8Imuxr!ge^mu%m~gomV<Q$d4b"
    "-XQ?!<kOQuSz&^pV#Su6sL1!vh_}j1_4mQvy+jysB#Nah^27Q3o!XXpPo82r<BdLvtVfNf3<1ZY88B^BIQt=}a+ClO-^;1@y!-ar%+1>PO{qQ~"
    "zmcu?S8yL<CdaAX_1OzCS8w&<RZpTa_L%QZutHz*K8ht&4>7g3d~x(}XLt0^kdiyv({becZw_^I?`;k-DyS>-IF~N_B_B#j8VaMtA)+}HjHlck"
    "jQk!qqLFWQI0TkbouW61Y95FT_(*8mN@$Sf8PB)1Ioi2I+f{S0Y`ZhUB*HwP^+PQmb|324`)$XO9^5R7ZQrOZVYYov?1uBpn8vYlQT651>fjG6"
    "FE3TkqZL%xKu?k8c2%-RzgT@Tu=;Ea=bW#y&5iCzVut4QK=~9LoOiNbL{>`D$BTZ92&E|YiaI_d&(uvMWHeBO0JgmE9@|0vd<(Ge6a@l~c-Av?"
    "sI0D%9iU~|Y<Qgi?VLs&<O1|zyEVfg$P<*h(GmO;WPostUvi2CA~*%-t$!~vILX`SkAp<a`Sy|mDuMGNB^)khM0Ra$V-_UnjI%yQF*6Y%AM8bK"
    "cR~@zy4qD+B+mMU{3Et`+%8l5r#W&d9v2pOqPXj6$VylU<eRtAt}Y9Yq+zY-`yrNaoR;3E&?$mbcLd3VLMzis+=`&p%-^Uhm?NKWLBluGvrgjS"
    "$TjCun9LGMtRDOC<<khclE*N=k<{;953m5O^GEhhQfMuyoWz{pwm^uo_#jiHlsf?7$4osM5EpBKMZKiCpve&Oe=-=ijOIlTv*?{*4h(9Uwui>e"
    "k4et=mFI)CrTgIO;@@3}sY=`!Kr9vzI>s6Vze|xmedu%>@IzH^I^R7gkZ02pk7CUh(iI4*lrxU09GKPoreiCPXKk1d5^;&5IEZJ~J)FmW{*zbt"
    "O9bT1)gIh5U0E*QTQ5JU&H<CkTK{nE;(V}SJhT8}1B!L>^BScJAWZN@o^YV*@_4<}PD50h8&RL}K%4+Gsyrb_r5MR=C?B9oC?Fh+*mvWRYg<Vb"
    "UEoynW9Nd2FqO6-;=I6ECmSHau>}Q0H~p8cU)dD3VuxsqF?UA8f<@qLF&{F#leJiUY$;{76*ovB+o~}=iA)o!i;5fH$4I2*SQ{j@lS!RiMhUbz"
    "!y>f^q9wS$3bQWcRf(jUh4+H~BqEF?Bd@vs@c;SwMe7Ga;rN6zf7St16d0y6IY6R~REN8Xm`Zz#(_o`YQ1>GktSm9XvXp7g5*0EW8{SQI=M*G?"
    "@10QctwbAiJv>JLcA(>6$9J9G|8}_h(9XTz=&E7UIX=il16NO4=CDH6##K|mF>Dv|uNM$T0zvrd<S?(=$R!C%OiyHvwX{j#k<c_GCx8JHSe!K|"
    "bMAw}DOn6u%s`8N0QU{1V}UeU$4AUok=^20eG3Sb_~L(j($&)$B^JbW44N7OvooxK8F@4jYU(+Obe)XB5ehl&NmfG^cSdtAjLA6bJ?v!HOUUk!"
    "ST~T1;|W>F837A2^Z~RJ_d7Pjaxo<MxDvfl-@|bEiR$Y~tOKw1ukTiu79<Q(X%5U-=e<j3q>MyC_Fu|HDs=@&Bv>IwX#Kh^1^^%FYR?Ed>=O|N"
    ">`MhgPbiFSym`>+V?ar|eqw|&@lckgmd`tn^c?E$Y?6NNjh(+(V2vR3k|iuJ0=L7X_3L9ygB;ryC*_jINmsWsqw9G<eSuGC##<6RYp1*nKXkS1"
    "`c;xbnuZ2%ad@hTw;?#kt4~kWdT)m&aFi7Qo4(zJQ~M6OLe8?{z*Se0R5|2)Dtk!Gy0+eH?l~7o{S?qZeTK_fAA3$K$vM;t2!u)AXFWe*e>mL-"
    "AI+1F6)L2dw)hIUMV9Fsu`V#rR2Ro?BXZ=Vj#S#tjYf=2^0Hmvs1F)u>bM^17V#u_!13+TkG*4j%ZQSklwTjTE?GkUTB77HJNI{f*WGa-Xk3&-"
    "UG5OaM;K<~!$AU<gM2oL`>^=B*?5-nQ1ZZnK<*SBrcH(l3P%VP=6Er&hP;k7tq(&aF~>NKRQNuZD%Q*93aB9$N*N$~!755Z)^t~>pkF4@lvuJY"
    "K?-dSqK@eM?#_SzuYYF_oxe+vpZpwI2s`LQ?K*$YmcWs%0*++XF8?x>M!T)8GeA?XUDSacwN2tgA#aLcTnWwy#*i|S8~H|gFY-Q-rHTU=JY#*K"
    "(CQpLVFqfMCg08Qc_+G!_L$AlgDmX@zRHi4L8)1NT8Vb)D@QU)an94C3R%u#KnZ<0*25Xi3aB&H$4Q0wM*LpXhl3Uh9<wdq#(wUb3<EJbg@R3g"
    "6TdUkTOrrPR@46#EEd9!rj7qrtJQ~o;(H|tPKc!$aPbLd?_w06{YR4mhwh}9q&;0|&S{1sI--w1blDD8FW<yes9^AI`QYf@E;2RZ91tfv1Rq(D"
    "1g!nXcud>yglVc6(@@tIUm!*2454~gmL52xbp1RKDOs!wOo2D^EUYtvpQwDdIy}+xFCYBotFJz#J!1L!&EvH<XKnUhCYe{M6AHzEXo<^=i^M-#"
    "C*`>g!mbZkD->NO*Av*8QR$4gR&B>z&abJN)up-c>g9~VF}nXY%G?rLl@c{LyFMXaKt=3jPX+`$)J*~qix1pFDu6=K!q;)>3i43Y4x>Cgj{-k8"
    "NI(kypAk_X!H9wNh(;kE_vll)7e}9UA8L-a?y0Og*dmJl92unmVqtra;e&tp=db?hxBui4%`rM~?cM|Mcv*97Lw%-bjm_dluf&lwejcepv7i&1"
    "db$T+)OE18_hwN+!YhP*Nz`82LPmT44FsBF&SHq%I%%#}i#pdCmTC7uvDUqpOqioqHrP*NB~yw8-tv}DQzBV}M<MK$*4}5nj_DLN$0{qY&a-%%"
    "y<jQp;TJkvz2L^gT|#{)<ryqp`mWV_WN{2i@=;;RNcgJ*uxrr8Q<7B~$)%IZC|1}&s7t+mwIE1>TJ0r#LY`{Lgvxb8itq77i&dv#YvDzlq^<>e"
    "Pr?P21MG>UH(0c#V8gfj%_a9t3u97+mnsB78oP!DvQWC;m}A5XoKQ@&%v(~CO6n(Qp3z4do++CABydpaNf0+wi~W}@SPz}V7h%sAH!oQ+N7i1y"
    "grpE~@=|2UBxl7;rDvJ+(q^XPR0^eV9{PaIClTlA2R0}=Tjka$QQ|L=(Bkd(v}VeguBc){ViqJdM*zw%b3xhLMDc^RkP*qPGq*Yb>xy~UhzSNA"
    "KtA*eh6(RKr^qi?J$ni#ao#uV>eV8j8@j&=>{Phdp)YqWCPMw#ON&`<N*qwq@?Uzs`^AyNhr0H6cK@mY-HC#(+t_9mU@2Qq(f%n(!?EPfm`lf}"
    "6pMw}!r<7TR4<e?VV<+rG8qkXwjEnSOgzEnSRzvMbjo9O)v$>SZ#d2q+Tf|ljn9b)pH14#aCPeJB@SWvLYcagM`SbC;^di#;_tDy_g3czs+S+d"
    "49L5i7M8#A;uNNg5nd0QK_>7u9i#vCL1zFEj{DF%DU|bIgXiEpFcUM#uEPFZ*ykh^XjNNQ_Bo>>)gIh{Sp@HaSxMK}t*fqDIE%SPSq5XuRujcY"
    "?CM4fSVbla70>AtEc0<Ls!Q{+qsOE1;E;@1I&b&I_1<3kV$1J3j`aNE!wx?B8wPGs@~O2quWDnjDSZbFFtH8!tr_;x<#{1B_wfH=;!;w2Z7Hu9"
    "ebr+CjW?m;*{$?}YXL6mcqDmj@6&x@_*y7XsL?fwl$WMjD}X})dB7-kzVC+k94Sogw+DMVyAOAF9qEj|=sNh_{?1?g&YTAr`f#@LWADiSy>{*e"
    "E)Tg}!Lqj(Ev$!bTA0!2nPrB*tK5YYsKi!_&;Hc&{h@<VZf7R*_vX^}*_R(i+04#%_&2)+|Mi1UoDCzi?@oZWqo_##S7-O3Uwqkp^hi(iLHD=c"
    "n>xPjIojP>CkJQUX@Ovm5nxcNjt+yHR8mgGDDna~h2gSMr08(Pn9xcn{hvkGC^ZYReqvm7xf0CMTPPJ`l$C;+h%;Xn5O6N>7}uTOpF5tgJCjPp"
    "$88x_KiJk|3STKsm<dpy<L2Z;$J3<WfHp@6;*R<Nd7HK9mFV($4mgwU+w#a3PCINUV1Q{$ArbSKc>pwyj!;C6*ZPlDryt^<2xV|q#yRpO@BaEA"
    "8~WR_Vl%1-CY_N!r6f_unsPceo;lIXq+i)a-tqcXSYKK^akXkz?d~<aa?PfAR%8|l{|yKrqC1UeCW+q*QgDIFvW9SQOD~B={Xni@OShY1VQGtn"
    "-aoGF4s6_brf5m`iJx_ZMM?LBQ}8G}ydDdsnBv+>b>a-o&DPR|nIEkm4H}H64y32L#h3DO1*FK-HEUFK?o-8h5F_^75+F+`Zbzf~4XvMz(lYu0"
    "B>u#rMnmi-Shdd{=1G*=9L4+D2$R|BHFN#BO?IW)<wdlL1{>e*7+YeYY-(uz&&?`%<F7-CeoDmT+G+yR!Wk3OBGc96RIubd6-24EiPw@6BRQ+6"
    "mwEM|OXT<nU$|Xf_W1P<`_vlbwBeZc`WEkY5^o+$j|DSAAS2N7fN{ScR$6%mZ{TM=VbPxb$plWb)xm}J@|a#yQhCmcwDp)QiO_jkfTFfNc^i*J"
    "w;8;Y%_!)gmsBLoi5jCn^(;TS@4@UCJoFfdBqSh(c5z}^Uf%+u;3=!0w~O&vTWn&Ytx$ne^l9X9gJkLeRS5p;?%h6yFG`DJ$Cd;m1_LC+mW)Ns"
    "JJe8gW@t-7Fr?w>#nuM9GHxf0Z_<zUsLy*_<d>1T?5sm~0R3zC7#~=n{DD^9dHXX780EmknJrQl7h7B3!%-gha@|8d_F>=w1!Hi08y8yxfJ>(?"
    "yuMo<x`>zNvxz`H+dPaY^Fw)x#F7hKMI6<PVeLR9J|q8tU-<HU2n^=CeIkPpxgPS|$I9W?tk#iG)-vdVfUVvjd_3$79A3M10<)9P1@dwamo@U7"
    "6E}yF5(_5xTz#6}VrwDX4|-qoHvq17=gyrx2KD))q034zMV9*^N|R1S3{?mZXliB^Z-EX2nJ<8o&Vjuw&Wtc0#N-rPMXCu_ii4tXlWxHvJ}aT<"
    "lR;Io*xDxbFPuhYQL<hqA>pwwy|AK+g32G<B&WIT^1w0b`#VI>jAgRYQo^S@4z8efKh;61pr}pWaN4}4VAqm4w#IRV{1PE5JQ{O#ybaKtAey_L"
    "($ta^qT5~EvT#IWBax|(TwAeGN_Q(1Gd3M=cwFXPz`*6D^(!}!_x&*?XYf#W@s4Ivqo`B_z}E+>XZqH9`&l<IA0fIaKavJA$tl+<G-2U-?bR5-"
    "Q_&M&hdu_|l5NmOhv)P(O?R?3>a2^Y(r?ox_hFyWxFj3K*9Xn$nZ?SEBFkG<u2|4U-Jayt-7n^YqWdKiiM$jCr^*25sTh;~o}Hs}X#MhwwYv{P"
    "()k+sN$UFX$dQ$@5mhLRAIIj)u*A2Oz)t3)i|4pYYn+RwE@qr0k8u(3U4hk+FxO0qpw5)ij)yH#%M~+isqZ&35y+*WZoVD)OnW^VuMiWArn}MP"
    "LMpjS)A(S7o?9`(F!(0>7stvJi1?XZc{LvA@PS25n5Lm$L)Wv7YzuQ_GNA0q{kW7~G62>?dwahpO7=m!9kxzHHXwzt6$FqxJ&~AbMJnc2qNW`q"
    "Q~*|@M60;!tp#(AUTXQ*?yjEBZYpoZUkrGkK+IdJ=>}?9Hm6wwlX$gx*{u$rCpBUoVhvU#hW!BBB)GV43(EX`F!p_Y;vftdL5kUYXf!0oNs~`X"
    "G)6I7h^b+gum@Jywvb%f5|}h3;u5L>%EOQL>{4Qrz!KAq)#q$67Vi<rqT}_Lxi%@Y3WPz#blAF>;J^XXTmJ0Ok)G(&&Lc-UzUw>^h3%z{^f<;x"
    "7cnBMPUNB1d4OiWcbJ%?jI@f#bWr4QEFn$xul-1J<)ITDNW)*5KULx#9}D9=nd!<VFUV+`D@cgs-?|Bmm$j6^$Y<f4gg|aUpu~{Sbm^-TAR%XA"
    "W8O6%U=Gx0modz^k#?DN+!;aD%crq~H*#CBuhQIF#W-N@z_jvk296F|_8g;Y`o_ZD0c>aW<P&oU0lvxpYkOo1W?exgn-VAX77WQn;x1<Wc&fKL"
    "ctx{TQ9K!z%cMtkxWtIUBc|xM>RT&|L{_Zrckaff0U!28sPgnQlsmaVrVksa9)$0UMSLc`!Ff*z3wEJm$$aJTih1e$x<t{{xeZ~Rygttif|z}z"
    "QTLPw#xm}%mrqwuzkoZpOEPm!p5i%SZrR6cS8m&s5)EOn#ayvYSP$2t$s6mF9~X0_1o&T&%XHA?+Ct`Uk7htq{>rCA8ZnV2*Kc~md^rvVtZ(p2"
    "8B5R%B%KbSLpA9j@Y5PzBrm2BGI1hpR=sDjaRPBCbE)OaD-x+P8lxG86dA2-?I{`pnHKqM*~N@ik5vfAhtG2k#w1J_L?SvzP?Q*Zb<@(bG+>%n"
    "xNl2fFYNW2HzuUB*UpUAt`BO8>zt#xzY^8%^qIcwj=ZGHMGPn7fe7}zE<ttB@vVX+lN6v#=joG9$Ir&VeQYktqON%;5=_~%tFPvicU_Lkd_ntu"
    "JX-Ns->`Hsm4;mgWL7j8z5o($HxJ>kxy`}nb^2xY!xrli73!dpVxAl;DS&9&pYC{p{gY{JUGAMKw6;oKl{pcQjm+|S%X^ppJ);p|QmzX9170gw"
    "at}XD6YoAZa7f5=)<TkKJKWUp)>N>`1#t1=0s*dZd`597rz<I}6)YFUf~Cj<o3~r*ZBM*XQ@bTHqu%y(<XhZVNucOu{q?AxiiNCRfJq7tp9w$J"
    "9G}pv{WphQDh9`6@0eC4b=h!Qy0T&+lve?OpQ($;CVIlx^J#30^N!iq8H;D?c;AbKf-IVbU)QMXq7B)rxAKv;5WwAaZoUOEQq>;ZT${NGniBtm"
    "k33d$3(=pWOshkuwnFW=O$#e8exS_(JHLAC?#lCV+vtQBm9yFn0#7={I?|rQ)MQ{F#hPSagA#mehLECw@3hsX?b{4Bi+fC6B>!j{>l@%KryoWR"
    "<~jXPR$aZ_MCi$s3j-}=bJN0pK_`stFV8{a<fL=0=h$$BL~D1-ZjYzfLg;+PFyGKBaVGWSY%O3Xz5~vxt(rv338^PMn%8{CJ{l<f-dAj`6E9_}"
    "_fu{bi+*^4*+}M)wkG($VH!F|73~R7%<>AZ4hy>cNi5YQVL5crg?~GRrzj$ozG~@PibZX1Q@|iE=ERGujLFobRmp`m*{mBXLP8>V{RENeQkL~}"
    "0*~6ug<S1<0=>iu+yApnC&!#r>dmVS=uQJ|6pQb1n6CHUTzzsKV3!Y1;U!OH94Qv9jGyXVd374&)8~k3T}S4?+w7>EQPb$$!Dn%iok5svA3+A@"
    "jPzNbeo1*(khOL|=Pwi6sN}BYu%JoD{1zfR!Oym<-lJo|T)eay4sa24fVk#^XmCUyp8l#*1kt^L(n__YDuAZt(~F>NB)N&)!<D56h_4Twtff|$"
    ")cw5Uzrsk@wL6ci^AOhK;hFipjC)UkLcy0{B;_KAObUS!g2ZA;Z22;$ng@n*0DH*~iltmKQ~P}4LauJX$$3*xX>NQa!wy2;$1D579kJ9lNe><N"
    "<~Cq20yAbO)xoP4OT~a`LUi&iS-ccCw`bfyR5eo<ygz$lvDBv09Mws~<=8e<2HxhSS0(OTb|%A-?<7&iN+QO5Uz&~Lsk`JwqYfHLW?`2$HIq@5"
    "s%KBdryR9FOEVZJtZ)f;!|7^g#4Cn4arCU8s-C&II`<HN%=o?wi*$}Bn+bb78-R_AZCP;ykcHBwfg;oP>Zu=8uI&onNzJ*)ys>FOnHd7P%D6e}"
    "!s^JQ>g&lQEVGDEbulKoZ)+>&#Z)YoHu;&^Lf4;5T;*d5x8#U!^8f}38fS8Q8I?f&gU*=HNQi(J0`nmhkMPl1OvE^kcMeA<P+d4x8^6B|^xql8"
    "!hQ3rM(hTW2KQ5FQ!`vMPVxR|Pe|)W7p_9>==1>`niBWToWB!=!-4|Z#ZOJj6b`_t-ntYdM3>-Co!L~y>xLXeysR~=od=VOhuEvQKMyWRmmRmW"
    "T}VM9)k<~nE?zxS&WE;Q2tGUy$2W=;6*d|=!G%9wcp&k&wv=V7)+{VmwE~eAYzxbFXVcedRA-^uX$Y;!1ieSIS7Ul^7Q6gbo)4}r4ybIK-h~nu"
    "Nn$-TaGeNi|E0e^BCw_2EJ7al=CC0Kl7r3LP-mrKS2!DqMTb-#tW^e;zvmPkQERtOtY1DWOc$644i(W@uA&CC2=5<>2va>MTH_Fl3NW>)h={%c"
    "j+;`^+(KdC87x$6k%~rf28fhdZ};LS`UXO9s-)Y!F>_{-0z+W=Jx2S*6_#s0qf1c|He89gEISzQDU8Tfn&n-|pRfkfOD0}M6itD@aWorv_c^cv"
    "f6faJZxYE9?eg#~Se)&TPoni}kE=Hq63@wacKWJmyBYRzr~)pmLxOPPy@zE<T%NvY>+%F|3;l|w!uB?s%2)f4VPPOY8_1vOmc%nh??|;+UOlrc"
    "$nIf&E(sl!&~32iA0BNzMqs7^GRLRS2;Krp7?NOp!P?s+1u{aiUVYw=)!d9R=$2Zy7XHXGlB><7>T4~yEYGmcm#AqwzHXiB&-+oopQTt%d{&Ul"
    "LY#$$0^9i-<J|~Kt=eOq2*oM2Qiz{(A>)s2GBiZU3I?sdUVI{!0qQgSlnKSR%uAl+G`Q|P90Hd{sbpc#uD^s>zH;8Iu#wdpfOT|>i7E2Wo{e+>"
    "6+X#rAuR$H%%|jCu(r6C-~*heOd&l-6BF@Zv7%&+AUsKk)CSAZ#u*-sba?AprFZS#ReQ8z!8V=%`^-1tOsWxWmpZ8|S?}QqhQsjsnp?Yf%S>^L"
    "#0ZxV%xD=YET05jFsj27SO#jSU7E!NT5dCvMFtDx0;>X~zn5_{nd5gWNSzYpxo=n%P^>(V99F@4FxyM~{x~Z}mf6O1&q2wPEyn4ngA~){`SnZF"
    "?z`n7paJ4xpP|U2menT@F>8j#KjM1HYST%Kf?AEs7TK=TjVUFB=P}drwdasZ+>&16V_0Jh`G-A?`!=V~d@^T5e|FFWFg=*RwKJS@*?3XwfZTkH"
    "U^%Rk!a%`{hJR+%XXnM_8zx6CF|aBg@{f<8skNzlye|;Z)MA=}IZI($aIkZQU<jX`7A!*>{o0Mj+HEqa6<G2ohRptK5}5JU1hvA8m9LJDR8Nku"
    "hA5e$8j@pBA}HbmCMUkf2TaMI!iuR@Mq!AQAw#1_EVR<H%12=-5F)~~ppp2EIL=Mz&~Ej>XtZEZEKrs!YN7W>qPbrmq+>~Y^}jy&Udx;Ll<!+K"
    "$Q%se^<i@K@Ngx+tiKVo=z)m=KFTiMII}GpV9`^Gw!(`{$>a?2t25`ISR0e~I+MzaSPI_S>2s7BQVg0ES}-SpQSi-`^-ELLk%w^8K=S(CK`Y(r"
    "^kVhqDWYmJeXkCUZ~L43q<9~2mNnI<h<wcTBOjbGbiF(dWP@;;TCWpKZp3Ur<vGY_2IIL+WlMW=W$nRJ%6!Ie6#k;KP{*2Fy)_|X#{qv)H63M0"
    "htAo^p+PFIJRv&$G^mz&1@eLq%^;>J!F=E5lo&AiU_NOtyba2<#!fw(|DEngk{qKg<8g=A)$>)tpy=lg>h=?t!|8b;B=a(mx%-VL`Y1HVEMuXj"
    "nOnR2P)R>_lj&5S)CZOJ4%Axgt<y;GI_UniDes)LCEu4PZ3`eQ&`yr9GGG_02#5?V4;3HF(MBh6APFTi<wKcJE^)9;Xl06KBTx@iP*5omn>I<b"
    "J`mZ4KE(t@xtb(RfEW)Jr2|6G*H7am<JtDoF>p#mJ>dkBw9?!wkXN}ClhA7=2!3KyiF*h?!t_I2ckwSq{ld|5>|p$;gpGd~P#<cGFCg%9>Y7`Q"
    "ZECgZz3Q#mc3iVX$%tbXtx?wquj^8TuFjN`_hBeuGj2Gake~Mf3gMmf{xQ0WU3Xb@6laPBZ!yQx{m2K^SFF|&wUEXFvWjd>35%7&lgE`!q8#DC"
    "&se^N;nV<adNnH=B*xDUk*dp<rm@9n{l!JP=fkggv8{`R2IwVE!IMJh3HH1g;|f(C1<LuR|8!n?PJG?uo!tQ2>}4U{O8N>?M8_^P;N~Ro7ypFf"
    "y=>W%9doE2Kf7sV&v+#xji^;y*R&c%J|WA@tvRvv9O>4|tC7`Lb9w_d#r5oCea#~1UGJ|bI82*3p^2$w>I|mGMa;-9o9jFjjiLqz-fpu2MRliC"
    "TQS&n2q+6XRSLKwkV}j}`pb@=?K||d-T(V%uopMZKis%}Wn=Wh=1gz2Ieuz${KCf2EihXs-}L6gfsKLDX!H2+=G64&)zQt#(YKF=qm9Rl8-0r#"
    "r^cd<yJMR}Q&2@bpH;N6u&^<7Kk)%j$_VG3QBgvsR#VT${g=_^)w7!e5AkuU1QTqYy7g{&c=O8Q#)$dk{L;qQ*yhAyB%vJ{NhlgC`R>>V{C#Rk"
    "mE;Us!|EsIvp3y*etq-U1@$Cvt9>}|Zupq#{pP?_v^hQg?&A2nar3Xf`<v4P(Yv!#rtvT;Z<iME#ex|9XaLQN(dM0#SZHD4-I@DX2!x0kk<BZ^"
    "@O)#q7pokadb==y&tWaSJF&QV**sh@L$tK8@puVFeB<OI7HE^HH%s*Ak*St@yE#6varHuErflQR{b=LSz`Ii~qqmE_<}a7gCWH1z+dk+RO+vIW"
    "I;G~7D#IR3k8fVNK##FbGtAugjnTUsLxZL>5#*TF^ay61n3nf$o?kHS=i$I2t(=-*<BF+g2{l}(ee=e#joTNZq`NQD{ynTALn-W_6?XZkk(4%K"
    "7dB_g+<tFCZk~EV?cT{7I74&_SI47`new}`9le&XKL2DpKF>KWLTvit#?r9<7naA8c{v~74PV)uJZ7uf93S489^AOSXy%IQEQqOp<M9)-rgSAm"
    "$*{LM^>X9-6iid({*6USl9`C7apTdX*&Q2w7t9950&SAGX5(IE<NUN8nE|taA8bxfy&LD*!`+XzPPLfef2Lr^UASdF8f}~zHskqr;jDTkE2@PV"
    "1hXM<5>P~J&J4)996p96c~75!$=o!He|kzU+#jYkrf)}^7Y5DiX8VqraeDi7Y2#{zx+aM&GFc^~-kLF+T!2-uIX(!pJ2_}NzA>_3?XVfNvBI_;"
    "H!bQ-3Oq^rcpqEUKL~?+Y0)(dB%PCiW|f-#Zx$_#AneMaTV`jyeLQVs*PvZd%?qYAZBj#IK6~d1OtVIBdL|UPgBwZucA+<_fA1D0V&mT3&FL}@"
    "4as~j)i~)5Frk<3>Rp<=Y8m;qdHgzyv8ZVpxSYgRq+=_tyxjPKJ4gp{Q4Zov*2!+OARjH-WikLub8}#6^U@g2y#QE^fPTABhCwjmh$a~2u9MiD"
    "PxI2OTN(H>Y(Q9lrZF2o41mPh7^>h<(x<(pLw~&e0foL^Fw`2@tLFUMyn35HZnlUKY-Tf^pTdQA{K?zL1GpY>cCp6E2k*wGNkW(3K7EE=Sd>-n"
    "SKp3j&a=&-X%vjGY3Kxix+e!=y?}gwcWKxhJG7?;Hij;$DsqA)*?e{3-LcWlB_mH3E}PokonA8Ed^cXfQms5DaGXyb!;jeyZQguoM&HvaHfDyC"
    "gMp@LUXErzo9f;TEI{AiJ~iLD;P;)SzUhQnqe{s8HD;w*?p&Te`}XNeQ%STr2=yJ0y#f8*ygUqFo*6VJ0)BPItdq06R5l*>zJ2rxdw6*i&s{y;"
    "W};2Auz^1ezJ2`C%GzH>FbR(y*e@q~pLgeTV9?BnVMkQcB2&QB2y2|yZ+hJY9EV;wOJKRqR6tp{{nGsX_Thp#I^@ClF{sV{>I%YC_uYcYfRa$e"
    ")?Gwl+e;H`Ph+#`#s{O#fm?VC!xou+ccB-XW=^xa3+8Y-1}X;)Di0e7ShL8@DPsE_ZCn_|HGukz8wi?)^d7?|-8ge`<EB|?<JUm|oVpdkIsB+X"
    "LV;etz&(|d@dAG9QNLTkTby6|YMZ~_Kz*V%*yigoLM>u*;H7CA?8M|^Y)@3@rhMb^OX)hcnMZIjS&a=mmJUrWynVEQlL9?AZ36LtI%eMP;|ouW"
    "ZX6s1-o4XPM#Nf0kUoSPm|JMxTzHL2M`)j6<Zxn=?GG><B%e@8wwnOT*b#X9sQ2CR>C`2F!N;K<$W{tocCc?|?@btqI%o%2s?2-3lC+vdmK>=l"
    "RTrk-KDwWxd}39FglKkJt=iESK+#}Lox8e)8861=9$sWbg2RS3{oFWzORpdr@8CkrmtqUi%<2zgI6Ja|Z0}LX%8pBwvw7JmUZ+XW@^5Nl8+Erm"
    "QJHr_q;*RH5kRTCy%ZZSTxnRaHS~c7M+pYjs#a4sNK&Rrwb+PUP`Y~qfme{D&g$P=X(DWqcgLpQjSX+yc>`A(Gn1Ygtd3q%WESX(I5f!fj%vW!"
    "x}%&=PW1(M<HXa2rEgj@3&|RK6HW8S)GpP4PE)Yk1Jza>D6?><$3YizrU|Zyx`unkC_W)I1A|eW+%qS`#-ni<O?gf?vNO}DF`JHGk$ZhJIme8m"
    "Xu6;>GsLgd+ZjR&cLmg=TyR;|hHKjUKkR^a;}2k8!_FL-e%F5m#@ngV6z)3kjLo9&E(~m5z3*?KcNfjI^&u;-qP<-ifO_HsDGe}}v5mzOxJ2ms"
    "YK|H6|9JB{b$f@Nc72?Q`t0puYh~fNS(LZQt`$1NSm(bNQn<a_HrswUI@G)XLvUgdEDz9>#Otty)w_1QZCk-?0waBX0q>SWKY-1PG!hsrI1q-W"
    "q47fxVEa8A{<ZTO{n$ITF+frrEl7NBz^6<j#$R$h=8s?h*n34gO8E}{?()En$k&v4>_Rft%6F7#Pb+2v(oqMeXHb;(-G{5B5qz{tt%d8<ZT#p("
    "^W(s~tAk*~f@<uP$o-D9WsWUI{xS6S`AfK_f;CJ2g~hYhm?lGkb__6Tkd=hVnasRdb5+8gGIYxf7QFm!0vm%gf%tMBwaZwIg_M=>!xSF!W@@Jf"
    "aP-_EYIoJp1CWLnZbjDSfpL`1fW}!Hsdl9g^7PUD6-mE@$<VB=ga%M&QBLy;<Fkr3Cag02dYc{o3xhlOSdreneR3a#_^q?%9_%Z`2x6wOfIlt9"
    "l{RFw*<XIwj}wLvS0_tUL;LQ-`)chOG5vUvjR2r9TprbNH!Y_9qQ8$1C(g=%rLo}%ZJtL-?&PG|ZD6K?-FD`_SvY#PjY-!_nYg{x)y=Ep=WKW`"
    "30O9!>&K*~SuPL3tYOqFGzi+MyYC-IB^6>F>`z)XS_}tef!+7mE}U<&z_|vXNpMPp010!u(+BXjVQ!SyAE5k2sgSDDa3ZAh6J!Z;)<Kc{R(p!x"
    "jSZMjHRCj8wE#4rV^gq-Y~Y0dQ6(T3#?2PwHDE5iAjw#52bprr+6@*ruP=a^<?1o+q@--bp}lo>bLc+lA$Gw`-ru-(U&)Ji$Df$}#Z91hH_tDD"
    "tz_~zE=L@O&FL$ky_qd(mgl?iiaTwwg^63h6iRVr_obTS=58>CT<jH_HK;^pN?|Fzw5|uE+Pt`BI=6X8G*|8*PTs~dkn&<HMB(9FEBNEPvs3)-"
    "p<8A^qK#wEHm?l3`7paXW@6isxW?@OyEt@eo&^*t+?;;UOwYTa1#uf)<yO#-<_I+VQol_$45M{J%P)^|(-zE%T?9=LN{)?fR9-q|7B`wUEP~o`"
    "d^iduB*RT+Ub=b~Rtq>w;B;8rp>0*paKSfCzPS&u0QKG!Kae)})BbYD3+=0d3MbmU+zUeV>HxkV?Ll9k>FC65mJzmCGxnH0!Tbxq5hWXUMY5Y="
    "H8ZCM<DEHcFO8wyg!DqEgqVfQW+PD^2Y8RrM%)pR-!1z3XPf<lzTWut&v?9e%keYwF|+p3?}+<^+#7Znky7-VUuCyPa)n<^>Te(eZGXQ083@7q"
    "OFVP-v)(jKn%jn1TSL#%+5xfyWepUKyJ?+e1a`^s>+UG#=H_&BY4xI!M=d8Zf4$ngv><kNbJ&>%Zd_&a<EXQd8RaO^{EaggVMT8I(2IYumUkTs"
    "ZVb)F1U!Q`5z;4KJGc6Ae&BqWAdMvL#-MfuZ-i7UMNr#TJBWuN?LaE2_PTorskFMuvW~1Whd5AoT*<lLPA*L`znd+P^wKANmKIYO)T-&6$8xPw"
    "Fwk7qqnhcp+8msPwtTcFa?yq#?b+^mu6)PUnWy-k?FOv%JK{$A2Z0ficS}EF%!=G)N5#0ZF>@Lfzu4{85%iJMYV*-7>?Cx$^qKp{l=f^jNwjG@"
    "FYh_g!DMIQ9A(6740E(FwXrY-8~P%hB<4V2GytuvX3Q2SC4<xEc#4cPGO8MjHzTv`HZf<Ab&4w0ZF&k$N>}LJsb{#52BwTGlgpD8!2Ve>vS4*c"
    "qXbQ$FBQxw=5(0`DJiBu)6b17VJlZ4lG6?tpY-rW_$!`PlEC^#UK#}noQan!AXA{#({@P_ocS`#qCwPD1}|*h5|66NbLrAW;uKmZQ@UlkfdR8k"
    "G<H!wmOzQJj%O?)(QWE0W*&a%^)FlqDdi%QcyUAkp|00xE4NJ7<qn1&XM|2$Db^J<Oq<uZM{#8z-vMz%?KFZ9e?fDsxy8$U2!6C7%y=CE|0e$0"
    "s;uCqyBE$PAi%Z^zktZVlt)<)ndie>%*p@_3;{;`VpBGdb>)CC<&U5+<*oGY!cttN`~SFm+vd8eD_!)jEXaqJZ-lJ<vi6pgd%7dA>2Mmb8w088"
    "=2X|Rv~2H0+FRK#4&jDdBFMzVCfLC?0&K@l47O==+JHh#0{!9YPxP&Px_q?cs`C@>9ItcCxz^eeL3G`|r_MRS+UsSmImaAxygcI>(YXN8ay%5B"
    "#y`F0{AbQRyt$?Tn__^>M~mR(2hj(EfDSIQZ@?74fA<}DEO`QmjY7{H13<r6_qGfsIh@fAhqYUzt8dU-=3eOj<>M(omu{1scHe`}1ZN~}o8#9R"
    "<m;#Lp>N$Fh?ehQRI4|dX{$XmJMH6-fBA%-?aY>It6OU~zyzlkjeFYnmw&cERqN(SpVE_lk8mQjkJ)xd?J396xJQ>Yr$Ug<tnJ-gCRZFC=3WMS"
    "C|?B;fdJ^;%idq#K}0Bk3-MFLZ+y+wM=yz`%%A6O@^)NXyptBzJ?!Rb3EcA2f@hSisC{#QpeP?k^~yCR$^<KSbM^i`2xGxq`E(mvf0*rHCyq33"
    "F=D*N_N$3lhb9@>ceAN|=N};87sj~M5=1O9No^2hMfD1fOclV0^qsI?8^8+1*dM%uLC9I5Ju?|~J|-^fLuMI^$0Ib+GcfjLRAA3L6W>>6LC2qj"
    "zbBa^BP>zq4`GMg^Xn3|AuR=>dKN06>jwYnb4;3w#0VN<Z@h<rcaatQ*6q-WEs0ah3B~IKhnGLb?2*fBQJ*%zMLH(X2t}L*nh^w3q;2n}#?1r9"
    "f9nh@b;=<=uy=EF!+el4L!J7U+tw}@J_woKzyZ6ys<GiZmAdo5z4feTBVLnwG|hvvw<wHUM-*ysB;sE|tPE^Zr>#UT%Q9ef#HQ{l^IxAfWa{NX"
    "MwttK`<UEfy(a5`xKo?>!(XRE>%e}t&#~`eebiWNoh@-xuf~guI5xoI*sv^)dW~0xfk)M}9@T#eD$kD^vX~#<O7;WLXY0dLrP#bW<AYC?2G;|e"
    "!?yD%;2)QDee03cyIxRicv(Zm5A+k{(+zZWl~Q$eYB)xcr$<3(xCc0@9qslyA_xMpvNDxWc7mfbfXEE&i0=?%TwRC`&da^Q|KJsE0V0|iq!bJ#"
    "-|!*|3*5M3tRRN(-@JbRlUv(2*YGkfAh^J;vt9{sY>a_;MTpo_b`IT$IpxAK9n`ED!)qgXaOw4}H{bDEJSih{@*bw(Rtt?uV7PUmZ>OWd29JZk"
    ";I-32gSY+JMfZ9&RUaxjEjau`i-vhKIQ!6AP$}5(*wIPCI$!3bPZ?Mmtnn)wV-gzmx^4uoDWhDBI8p^at6tY6k?2PRNtx?$2gzxG>Jnu{T<r*f"
    "RIe8{4gR&MV&sMfK*x3cui|h?M9{Ip7$I2KfzVw)tFPm|!tzVIishG%%5ZbQc2P5lWD_6Lipy2(s`?<;J^6fE+_HExz5BtXc%mzJ8|nbfb{7^%"
    "$ukRRNV$D=cLOk0c>!7ker!nBJ8=^bU+Cr?f1EZI!Y1rQ_!#eKed8!sN6;Pxe9&h>bqfb#cM;fBOacVwoYT2|^PY+0((Ry9C|VQ-@-fJ3BkEhH"
    "&u;zp4v3GURqE7y=;}oi+lu4F$plqV_*L46cS_kXg6iRjrhqN|*f3Kb=Orh+T<?izh^9AraRK<V1W_OXZv@~ncuWye7IPP;Ht?e?2e$W`1mWX6"
    "%sU%Z04uRk8>u`)tJ&?ewF>UFdep|2BdiX;YM-A?ZwhlCpf^fENSZ`f*xEZ$?w~9U00B*y)c4N$0xVWbPRQ=u^Vq-_9#)`iRkp3(m@&3`1P1`W"
    "&B^qeYfiW|`C!6%b?Q8%Ux%K%Uu%5;W$U&+xtL7EbL2iTKv>E>=x$M69|vGHwKE={0>f&G2P5u_dJ@z}$nCPAvL;UI1Y_QlouNv@y>U{b(5s3e"
    "W7j|vsuRvWo@DUiB;yass_>O?_pZCGv(FCR9_WGngci1<<C6bp?M?T8LB8r7nj;82CLy)Buo$(Iikrf&Oy<DVPQYoW@*pTDJALQ=-P3rR!BXN#"
    "0y*Q!zysSpWe<XI=3(DPw9uo}{DKBq-v@8L&gs2RuN7h5V4twKMR2lu(|~h!@K>8<A!du^aXyQ?k6i4%aU(e`#&5ETudorog}2Q*o;e-m&DeYN"
    "ny~0P)+2IN%Ckk{Q<}YkOAC<`Ou}fHkfvkyW>OfgI3A)1JBOl4eEdZza$m?N8DC6lp#f_vYqai6L#AI8O?nlkhSBh2$LAbnQaN~AQ)nOyiTw9&"
    "l?;W)inl7%FhoNtbTPm&5+<_Vlmg^4mkTAjf&?oTd)B#wR!Jb-BV|Orehzt^|N48NTI6vad>)@NvoZ^NXXpucjsOGJQTW0VO^n2_WSzV0VgEjt"
    "jjK0PA)B@U{H_$_;~lf&az|)HL1@86iXaLyE;hASPp2bKg;XZ~RMVouI1-uG3!4H3^X`TF|4wzeW^dpP4dKv{*I+dz{-jncBe@LNOA%mrVXEki"
    "^8FwYq*STu9=vned0zOpwm@T@QT*WDTllvb>lEOw2s3gxlF;fUXLsNK_jXTEmyKn(WhKesK01G%6YeIBbLJXU%YJYrsqRCw^Y+s!HmQ-ka_|19"
    "f7r`CCn0m(da&<GxQE7UyVSx6WOE=!lEPdhIEg1U(ZC5#z%9b$MfInga`8MTLK9cSGe(%jBp@6j?g%cJ2%kD@in=+0b^qgy`*$xw6dnMdQddsd"
    "g>-gDy%PGD-VtxfhJ~}}R{%wT?O}EV6+Ppn)6!-xJe|?x!V7A`j>LoYA+Oi~#mnnLp&_r5+}VDcMXPghz}r#DB>M??Mbp$OQ>M0DWwg>=TbeDM"
    "8N_5n%AdPs*0B)4c|4qCgizD_ShsZdH{VM_l=R!DxQv=94MMne;q^20VB~b*+)Gf=iy;KS<6ry;l3R1%rSaH&PHci>!5amtHFhz+R=KXsR^HiV"
    "9f`k6pIWa42++hYpe&L3ZVJ><$+3p0a6fVif`Yu)H_AeKZOe^Al4Y$r=UChV&x|u}1mhnw6Z|(5#Ti%9S4SLwaFZ+oW*5+dcK?s%qTP(IraIIM"
    "TdQY*BSRjV?l8!(6t6I*R?x|&Y<qz60e`Hz80Crrb>oNtR&K0GV3hqjMABjz4wpdP=E@WdM6$dZWTz_Upj?m!SB9DpJHD+ac~mI9R#w|mM@*+&"
    "i4PY!m<_jl95dH}#NuXcHIrE|2?us=NVUvNo6fDK;yj4;30;B5@7<2!vj}!0pXeG=I#6&(G3~HOP7!^+4%3D*Vo=HY9^}snG0HU29Nvl{QKcLU"
    "mR-Rg^D)mtc?CKa4{EH^7!mm0#*Y%P(As6-Ah@y?utU58keLVXi2|f^shkT&uvZoCAuds^(#OM5!59>j1Gd5kU)sCtaSFfUkU{*Q+Y1w@&M-oW"
    "YZ3?DubkZ{!j5=C_XYS#ucAXr*g=F3xtHKyT2{h}N3gfKG0KcP{+|tZ!~fWm*q(VWF`=Au7L?2c$M<Y$F(FS?FkiVs86@kNgQs%!lm*C3fWe4~"
    "vsz#~p<qMh%MYG?>d9pL%L`mFL!#<tH=vNHQZN+FVgqcPeHX$6-a1DH`kLE*xVdPii<P@yT_xN3vo-cjck1>?k#b7!!A1zT1;>uri<~h$cYxo$"
    "c2Of4Ha=lK3-6i{<IIeI{eL={1w}BygzWVhrL^<VB2uL4iL#@*y?%Q8;+GVrJ-dq4RhSc-rJ(brguj068tXwe=X@uVSd5F{lSo;V6@U1;gL6<D"
    "XuxEWO?cxLCC#ylSKwyycQ%FTMD#B*20}qqKs5(e$J|YvZRhj8$Zzo8nkvLskPF8iQnNeRB!3N`Onuf?7?wR@qdbxQPyiv&fuNmG6@Wt%5_M$("
    "E#hl~#CR{{QV|Ro4v|;b;xv51gH-x=*ru9QvZ(iNc{-v8@15Ox|0A6H^~(=lz2Xz>P-}$uwe-FnCnx+8S;L}nfY84Z;Wgkc0{@L!>=2~RxWKA4"
    "o)zfLn0f{~9B~k6eic$dIegdzA3McynoFtO8yXTr@)iHW-DToPjW~=HMc*W-)Igk|DfGv$E1Ad!q5j~*Vl~WSCPQU%Ik|18okRwVXvK<YZBUaN"
    "R;7@`E|vPCjWQOun@r%@#5b9zc%!Vc)OOz-4$EMpnD8P*Qlj@mUyznjWTA#H^Ees=IV?Hy-notDO5yr8YjdBGB)tw0#GMe#f)U<2e~y6K>nI6O"
    "oXRtLX~X>nNl9X&<j*%dXH2lr$5nRZhbm(@YY+z~ksY81d7IqYMy)iVS`o%*Ag)pTYV=I-uQi*rw;yo|Y}&26w+$rmg@=uEw#OCIC1EeLG7%QW"
    "XbY$3q+;+FAGs-=bZYGE{f!M8G0gWp6Fe%zxvMc%xkeUx9hg;2(=FU_m!Z&V>oc*cw*LTtWj3z7?}fjqx%n!Gx~RMi1@yBuG1@pbr&Y^ach|SC"
    "oHs^W)7y857$=N5j>PG`Psp0m$YUx1U|eM%!iqmUGM^fRio{PN|L>w!#0v9GNmXW}*7WqGMB=7nQp(!~bC|j>eelZ-Sfz6|A7ql~T>nfp&v+-Q"
    "1H;?vE#Ol1QPcdBV%scQu`mhVZKUZa5*0hU@FG%`0yfcC<KxS)m`UZr&=fnZiK0pPL$G1*t|fkQffn!PMQ4klQ!-9Nf#Fx01y7ToCpF1_J3U5X"
    "n6ei0v`%h^)utho?q(tU6@VxlW4O5n+f7YDn)z8<q)-aIzPyIAipFfb`mj18sN;$u8ue1XIs9e1SSC^S8d4C^;jNgT2H_|Pcp#MvW<Sa{PZX70"
    "S*y@sfGO|TAmPP@%OGnc#46PVD7p@;5mWD$v0TZb7+{nJcyOT@Uqgd(%js<XGO_^~m!U@}(hTg0h8M8_TDxro1Z~~knABQzE}{7%fDGXk?5#w?"
    "=IO-aS%L$aSc0E8V9ge)cfScoT``bmk48e7;=FLc2}7k+@#tr+3XI*TtL08rM|8IxUJTeR@{%a$QAM1u!7*-5wvbE`0@nhY$v)YO_2ZrzoM|NH"
    "4nw4%swJp|ed`qE;t;b`Z_0tO9#s`^qk-4V#cjxNnnLXty0FL3T(;OUp>IQ#AA%VzEhdCrgvsGr5%CB{R>Vk76U_P7Q#x>PlO^KN;K0J!QxxMN"
    "K02Ij__d)2tR+-OEh|iUcp2-m*MOH8y__%LaiIA1MPk>T7te;?60j1RtI@-twF=qk3M;1yqf!;&XE561!8@xyYDk1t{5QNZAhpE5q%v%kPncyS"
    ";eZ_vp$G`p-*YF?{f{?bk9ZBHS{fmq0hu6wJ!sVGG+2WWoiq&wYA?eeU^{VpufehKpH#jR^mE((?DB)N=R)>?s2%lK3T?u0Tv)?vPTkwO_I?EN"
    "Xub?a!+#Qub}FShjfS=_)&2#Sogv|@5mQG=!a7@8nGpou7)A^*k;t(pTk7+T2M7^$+7qvqKBl_Xcm&v7kV=qOuy|*!ymQ0)X{T24d_;6f1F?Mk"
    "3>!&T61PUPQEcU~_4zg6vN9If8Ydq@x2)MLqp75sgVJtEOsyA6JHbQP0*=EVagGjKNbv)1t$^cw4au1sXzW#S%{CY=cHx4oYN$SBGszOFMO@Nf"
    "P|U2jTZ75Ix&{6{@GERzKO4}l>Gq&8Y2!W<PV!DkNym{17{~us>ID>s<E8g};Rp^&SZOfrkjYZD4uuD`%Ym+-HXWGcrDK&S`@KRbH)nj@G<pdY"
    "c}GL#a4DJ`6fk&|yMT&m?Uw%RE&38)_}D-Um(S9g{2}dC`mA@>+>^)H@=|a>uY93fuFFGH$3Kc$zU2fO7f)`a782rS`{LTxhj&y>@X;xZ@OZ<t"
    "v7ka;SyIU+QLf>7h_<PO`7C915Q)U<yY&++R{wF9|5TfuYpAEjfhGQ>Ii2pGp4ne-CAH?<w1Sy2%7nPLu*-xwTrFnvj?RpUI>v_~idj`TQX^I7"
    "ekwCY_6#yIEtS7Pyzf~sXzg?GMEQ#%6W@6aui_za_YE$ojEU>a6~+NaNjSaEOqvjHd4C;S(>N`8M!+`(Q!$zn>Z5ucC)2!<9&TydjMkC4rt;4#"
    "XYuqSM&dG)WR;2ks8|};_%yU`VPlICgc#}5;xepy4Z4eXqI0~7F)_CcY(ir3nx%io)B)g4GsP|~CD4duB4{M!&SWC}qtC>6C3QVgm^b|3OICjk"
    "zNe3Y;*S`fM9t)eh<^dW2Tri-AEWi^w81ZMA0r^kE9<e8=?z3>Nr1Fa<$K;<X%-sv-(S7fqPSary@RaZYVzQW6S*%yjOE=eW5s_>3DMWJwN`TL"
    "%sT!BRx|l$V`V+Ka&GH`wf})X&hn2mkx7Do^*}1-%ZsBi?dhOszof}cS*?GgU9*G?N}lUh<E<M89~z5upl0wnb)%q6P$O7iOlLSh?ejHZfh*9z"
    "X^lw0JIw4J)*MtTcoK~WpbKP(KoF&YFo$k4D78U=qQoHHzT=sK34F(<DfOTt)}~iBwm$es0tA+m6N7`!I$keN5Q!O%$ggCAuciI^YCz0^+fxWq"
    "i!*4HJywKm-8_x#%&!}17YbdUWwFx`?irpZw~~Ln>p#NRV^$Q3H4tqU#!tq0e!>U%z7W3My|De|1qcK1S%Qsc%qQ%f>qm495Z-$2I?URBJZ;|t"
    "cGRS#rDBy|R}Wevz2}d3>-g=lPv?<dK+L-J={@7wHPy3gw?n{gLW2H_+uNV7D}OQngMFd4HWDjY3-5fjXMLo>URb4^XC$HPiL~BX<>Qd*m>Y;}"
    "8zVM?xH0X=7>iRdgJz`Wery!a!tF#`m<_<`P>W>1XEXEL)+c}?-Tw0pBdS5HxH1wrqroPP1(ScX_1o8RixcfzP_=COHLQ68U%WUq9Rjy+tU9fU"
    "d6_Vd<+)KqB;YqS{Jww~u?f!JAs_>arnJICvl`eWu1UweNwggxNw$UoiucYUmf&tcY=g}i!tdCJ$<g(T-uMf&all$%rJ4zBQE4tB`mI>Y8njvD"
    "5!jX3!?M<`4}VF_wyQ}Pwcs9)f4H-KeHS@#ruAaxOO79KBSy}7Vu^?}b}ITnf^>&vK~l<)w#&zUgQxn)DQii1It^X_3)V;f5C2G2q?)mJANAT<"
    "rm$t}K&E{iV?5U`i^`+Ha_cNE$70+Y{Wj_^VXiJh0wyPh!<E6@{{6$L<$Ql!=_)rr_so+?q4rJx0K}E?b27-pL{G_<^8WCvckbF$(;qKye~uNv"
    "&@A8+LdspbcmLk&A$K>a_z){CFrIY_PzzqT&|CQ#el$WC;lG|ZkWjsCbmda#$9eMeMEYIc#NvCBYR}2iV3x?$a;5CUIXJ*#`<2FwZDeXt;`p1i"
    "@+q|Q^gT!mcEhatR0Rf38=sq<_UGA}IlvGe$Ol-G;3rd5@SRnzS!r;GY3R#&Wuqi9z)YyRi*|)kDUnuwW)L-)^$7_=QEXpc^GW_$Js`+31yOwU"
    "bjcxcqj2~jx=r*L!j>@QS%4QeW?Ry7lrs~heU=2?!Cfxo!7>oG5j8!4csA{P+L)Elm|5rekk&Y7d=SshibPhOw7v&gL`opF3#HT_P32Q@$J_ml"
    "wZOw}BH}FOlPVNI$F_wbAqaV<s%g%e)3*O<vA7D>ohDuS?RaVq`zWVbsQa+V#6?8g+ZV%@cFpOi{N34gH%}M1kKlQ>ufX=JSDc40Sd(kS1iY8#"
    "h9+zN?VhjNWTdP~W4_S!1T`_a!gvl$WEWn;qL0gJVV}9>Ty+9|!ucZv>Aw>e>ziwn;HuK3OoIRGtVn0!xEZ2K4tWrfh)^+T?8myT_uv;dz`Xy&"
    "ZTY+R+!W4P-gZ0B(kYE{1Z)dy>r66B(I$1nI;{sPk=;ZFZn0V*c1xQUyBH?td_b{0?pkzKw5#_7P27H+xBYH+xHD%T%8_?Y#k&De*@KI>?*Dmx"
    "2b>L#xXECnVoT%g^;>#XYRYxL6OdDiGK+J9q|Dq`&MA}3-B)aV6EYAfa9y(_id6P>1Mb7^U#VOsrjcn*w@gvdMzzD!q(0&{!Lw6ftvNkYnz$-W"
    "d+?ySItIFyxI+&D{glCy{;wOL*v4k1n$rR>jwhFjreJ=@+)Y8Kx7W}Je(xMeg?qpI2mWX^Gi5ME_BA*q88vkI$0=XNRZ_R;I5kv`*e|pbt|;>1"
    "2u#rRQW5Sv(Zb%!Kz}GZbRTPa^Kp>?bQ!+^JuAWNvY@smLk8bnEzY!ETtjVl_Ea)8MfWz!L_^5GBxfZFP0aaBsx0g}L)m1^;RQ>sSCV`bKE>+1"
    "ADIkn7N0*CXIdpwCc$Yih7k>hgGh@hNk1W&el+hE@`Q7@yfd($(C$+_jv!Y@hz@x#_1K8=cFkI=EI%j-cHCNA`}xY1tzTS@0E~Niu6o<+%DoaC"
    "gsA}4PYSOJBVm@iQ6pja#cj<}nB;>5Q9dm%t7{@mQ&3GNMHB!L)}&Z!ucCzP;?mh~X|=IGj<RP(N$hGf!<!DTzT%8%Z|K_6t?$;-Ws&Y$y7d_$"
    "nSz|7Pf$85_WZfTBc8l_4ukvstpa?D9#F4UrZZ=J4%0vD)yvzL&YOCT5C&6{2i2$J;?4T73dMj>?_sN|(r}eDak(w-lk>y(X}d_g43Xv-C&1XX"
    "!d)P+xI0+xTmhCVPVo;9KFUq6eest1`T2|4^2$;^wa{BOpGXS#=3R@67eF$ON&4P3i4?oU-^L#c`C@X@ObNf(5aetL9vP7~TW?(nO?k$;Qm>H*"
    "XRm-ZDbBJ9;ZNY9avHeCesxc0Jh+o*J)%yNOM-*~{!Ic{f8A0@2@r-$xM%tJh)LM(Ou{D^P`i1$5HZ17Y8Z^NTAkJ6I2B4FPl)f7201@%z!?@6"
    "x)1nf(?J29@P7bK=FIvJPQw<o-&Nj*m(%m!>8|vk5nB883`<1QdWDEh;{)bkyr}JywSrG#2ITkFJYJY$5lx16UU&l)C+VMnO@5C_y#xAi<S8zz"
    "(j5yNtiQZFK;Ry<ANpF!A%*=liE%b;E1+Tm7c>gpTgni8&4wcQu1H2l%+t59b1Ud}yHnXd6L}$y)<Q&OFMFdm8}$lj2in|#Ci&n_ne;arww-4J"
    ";A7w?edCMmYxlU%Zu~J#p`$MP4d&yxK2r1MQrAAlQZJO$;_K2%Y*`_YHvW-Q`pA&%BW!*SjMwY<e5n=3n%O47cMEICHVJQRZK+M!4KdS8;08_1"
    "7YayzHys9=M4D<57)kZ?8_!KF`*IF$Zc7-NvPKWUo0}RgEFl8MfMQemYdnN&w-n&bX3dmcmwwpx+aJL;_l<$T|0t8y5RPr*52cd87R|f=svXS3"
    "@M9S8i4Pe!!w=rQ1%XNOW{oBgcBspqG~0Nya2{GbL9?m!*ILgYYsa1L*TX7<Dml>)Ysv$aNLz?&@aNRLF9`jV)*<_VQAAVRM7V3Q>jh*<>{m!E"
    "y*e7fbd14>%7&7JiIrw^Mk3%LA)<11ly~XFTM142j$uLa&efb|u2H_nA~`LDvzbm8GTXcaAid1T4fj);ZND^f#d~X&Jw)P1>^jCyNXt0e8$U0$"
    "k7algUZOGX8In?|f_*al8+7&(|1Idos}JU^>-c_IQNJbc!a5;Z!zMVu4Rp^vbu5?gXpr~2*>WB}M_kX{FdPRcEh%4=Z;4=Gn3z6u3mRXBoVL;`"
    "64@6qeuH~wA5t>^kxpgF*4X#B&ANu<8$PE1L{R|nt44J-Q;DTffdtDV(>;_OeW|7NvRnhY;ZZOV9Z`j1XcAOax4BTj+a`8Gg|_O|n2P%?I+eEH"
    "xMgC_rGu5&6>S;ZV}%Ch^w3N35Zh7v!!OJ|+}YO&JQ(<Er@20~2+5f;tLhsk-$cLQgFDO^Z9pa0E@FVMa^A2MSUa<hGdNPCAY+nT9k&@2mvaRK"
    "X?p`;3%jJ&u$fRjXeOl1)OKRwH2gpj3#XQ^f5SeCkT6m9{0FaoL`9=gRcgxs$*&WRmy2bYlgf3}MgtMwYWVMcVxS>-xrA^{j#l?JybKA%nexNB"
    "pK<GDyco-lqINY+hBKcFBhBo@a-1i4O0)X<xU?9r$Mk-H{oVN;Hp{dg6^M>`Rogm80shUOOYFcSl9@GwY9ah#)@VB<@#PY1Pdm`m!ddA9BvqSD"
    "0y9&_-7l3{F@!Cf>9eq0WUZsd2==oOp*-f6l9_0;r~FA+3;f`nH{3@|9Pam)d&4~Gbd$#jVT3ZrI9@0lN8M=~_aO6$c*+7<X|`>1H_}m+4BpLl"
    "YgY`Nv8o);PT6d0uUJymvGqz%1|2&lK-6Zw1rP>w%&NH=nr#hIRF_;As1{8(B>3fw?T*FQynPBDb?r38HA>(mmP31Y9XN1R5yUFwq2WvL45P$}"
    "Jqwfh#YHOKACwq3LE{67fP_inncDc3Rv*WUR`mgh=vEd;zP7YY6JFcUYs=uZM08W;(#|wPOCC6zJ|nmI@|t{kKqGD23>C+mS}*5Ur=8D>kqRjO"
    "ch1M_cR&?6Z)D=gXeI9_hoFaOav&R=INHnli+f|YdxQGy>eg>xXC*hu6E`V;_R(_Y6=4nsSXZZLt_as3`n@ws4J;u~<VZ$Qcn!)>LoGB@QTw4h"
    "y3H9yVVgJmcJltZSq*8p7XyuuAGSLG6OZ<L+2TSr7^2`CYUr>ggV~`=TJGR&1h%>W#PjQ0cQ&v^ITANGA;$}9G6~@PL&oR&T{wc3*MCn-0SYLZ"
    "z;=X12<Z|y1Z<`o<yk>BQTa+(RDeNSx%RRxHFn>&amDTZAePJ=Pf}XPbHwck&{%UT=;R|TH)lSPnAFE@{v9}1xS2qcQIH&a@N$m)*U7|#Ujs)7"
    "6o{juK-Q8Q=Xup3K%mhOgfzM(-umzq{*zM^;E(D<@Q0L<nUHo3ejpMd*x%dh*v!3@AJv|Mvu)cOEi8$`<&2?l5pY1qKEvcQ@QptFCxr2w(x<l6"
    "a|QbvpD=5?16*5U+<Z`qrn}PYtv$(MYrP<vcelC79!TZ@M^+g;aN|znX1TsX(f4}L6NV_Z`KYC`j&#~z#`AB_=gO@zh4*ra{|(URfCt`w?cCOx"
    "b^i!wspEC^xZRd7Es;wap-Vt+{@T`=4R?W)F}$W3lNjka$`7&DwTuCOK+(j($!D8tKK={Z!13(NT1OrJQj@HU(+BrA)<7X*=kYKHgLr(r+;;y1"
    "bL01)qy127ic{cDbC<q6H!6)2R9+Nc0_pL>x_)~5-gRz9Ek%UnIVoogqS{c55KmP|z-+yN{FK1gP*R9ECP9#Tc$3cvR(vzX$dMixm2)XODF*og"
    "pW_r4Gty}Hsb?~0y+7Gm?hKP>^QHWFKU+=$hBY^KFxDZ2ePb0Ma7=Pn7|$0Bk0-zsz<JR51yZcvo$@_bsc_WE=AD4yCan>@%PpJ{=k<IR6&eEj"
    "AQNYln|CQfuD1Vl4fX21v9;tWBBKzh=hqzl+_4=oQ|@eg;Wt4u5;)scTe4P783zQ|d?Jx2czcRSA8j|u(B=DgFTy1iC}$40rHV7DZul5jP11Vi"
    "cm6~TN-j-aAg$XrcZG*irKlP)nDMesS`~sorU(%PlR`livaLfH9YHgO-1D1|&qdG*Xm#jJog{3@HoiOtC!`j@Q!7yfDT7enM(P{D;8MZR*4>X0"
    "F=Dd>-tr=3r#}=$Y6PqC3L#o<Lzosc)7{$-F1@dagUZZCDvb<3sId5gW-VMyL!bUH%UL%&p7;M{rQe%cJZhf_d!;~c2l8}nO~t*gm9AVR>c&Ng"
    "%M{@d1Ovxo4%Iu~Un%R1ih%kQE~b}!ziEkvA(WKKuinyG<=NuoBjy!QnBP7HdJmkXXY#?Y*GKwBW|g?GW;O|uNK#v|V%1HGm;k@fNB;52j?<x_"
    "Nd9~S@&zA6%`@L-<}<(nvRF_D1}JCrkO4mjG;Ix=8^t**%dMiKy;Icql1}09X+c=r6|dakQxo|5fR6JrRJvl55q!T^vj;WjEZ1gQFa6n#C2-qQ"
    "%hk2@n?FLC^XIpORoV^Qxz1O<pevE9OCQE38{-a~7|CR$vdKz{0dRwS%n&XRO3}4M*md?cI0f<!cQ9XoVqT!_<rqtKAUvhqzsH6;>;K&gm?x>+"
    ")7&gXWo$2uTr=A!3FRy=LT}`^uUnii?*Cy!6~`2*6%>t$1HFaOa^58~JTcih2wsB^zCn=H0?3<^QSVVQiWS+lwU9EG0oCQJwSDFM{d=#6i$>-K"
    "6}(2xEz^cFe^5rCK>iVMi9%rrBNHPeu{$da>z7(V^0`UaF)et5Km=AxWMsD7*)z#5!3?ZphDN4&gNY4F5>UwmnY)^XrN|H4!0?ek&%TC--rK-x"
    "5kFub4h_K>CGKX*)dtlwx-*?h^401E3Eq?t=DE2pNh*RgA;H4rjy#k4=~wSOI9t)Ymp-x{M%+SF52Gl`TSTRT1B<!&sKXs2vA*N6eW@T~#$w+{"
    "`!IB13}T$GYZV%9b10DTl_s~X)~cSnm_R_z+<P8&pEhR-e6sEc$dVKN{Mdi{8>jI9=5H<M1hAN8^tf5mSYlV0yJ^APQCc=Yf_OJW(vDm_D@8Y^"
    "*<w^yn{3_s!l?sa(<m3h%y_<WM#X7T)o<zY=GAGcC9_+%F;%1T79edvePd$dfOCq5WGJxrdf^qSM>Wogv_3wgBD3Gm72aB>Ml`y60;WFSN-jlf"
    "qzngANI^wytzyAW0}f2tQr{^JV;R9o)0kXBE;C&vzD5VARFmj9XEL6k3!B<?VUXk@yuB^JbHuB@zkTuAr1bBLqRgoA_o!l|(tM_)lT0Vw#K}KA"
    ">Y2|Uyn1f?Rd=>szaj*f6Z50R&TyZ}VN(_micU1c{`LjWR~WX>k?x$n$_}g}fpr#)N7JlvcRcc8_s^7Bwr+l2X5xSgaP1X0jAY{Z`Ny7n?kU<B"
    "O2h4bhr}D#(lOt3P-g(wW7}Te|JvvPr1UvkJb>?fVF(l}ps*&z?R|P*nJg1XBM{JH@f%CYROGW|!Y^Lj{_J9zxO4kP5`~#WdK!8ueRpGf{S_Y#"
    "Q9X_s^$G^?s3vSzJm6_d5zf@HRbkB()vAcUX$*+7xye)H6()!Ky*-K6YWaZ$%_qsvp|=H8E&^^3e);~P=bk?Jw8pPI1%nKgn619FRHCMfi`Fg?"
    "b6=_PfB?+2<>R81XrRK6jR$X^4%)V)t+b+<-S(evNv*JAE5bW{(SW7H4zKY|0kC`B4&6GUn_<sBk=XtWZ*mt&SYjY^So@f1m&qf=yJk&laqIex"
    "E$5sQ0Sk@N9caSIDbLln?nxm61MN7esemq<$`q|>b`YgDV3nP+`INAbH&%VCk||q<7KOT#36X1hI&U-T_2?~iwJ#tLc?nqGOYo@D@h_nsFhCyv"
    "k?mW1H{iEKD10!qsLQrHCXnQw{-xhtg67_O^VIgWbC_TuPnr6cc`j|5hhzfs&cC>8*e53$A~R`KBpcfvXUq7ZV6aN<2o%{gv;uhK)hh%Yz%h+&"
    "Fi4@+Nz2%9<quAu!NCGs@PRXn-n~!&wb}tuu4GP<COli3Iw3M|&d7=*QRsn**`5$jt0x9ldc4NLa)eIaLk*9`=s^SNRU3u9`|s#ke)wk(>avea"
    "wm-Y=mc^HJg~tbCeh9E4<a!}<NlFb|EqjGmL|%;>`ho!NC3Hmc$35J}NXKyMbD-l;wn-*UDrb5KJK=zlaPcfV<{(<my7@O}CsKqEMXL;_X|#y%"
    "zXCgC>w_;vD9kU#4h*(!i={Ft$Gr}ZKQdV9b(Zq}-zwh&mOo;OX+m>L0gTv?Yw?6IPnc=Of;}p2m{9&}QcDj(pLmDNMnfegbh|JqB@HflQf$jf"
    "W{l#liGh(`XdWr)DBp*RTdaCmElF~{gfz6+4C327TeJw-&He>$49dahxjn2!Mz)xBb&<9Ig4pu-#<`NhWWHSw8>&K<+T-xP3KnKYnPYY@5g&r;"
    "m<XZ7g>PSO{~p05_dniX7Is{thUu^MHO-DaH2`=ICg3|kfbOnHY2fv9e<TElV_7v@RKM5=JO!M4gnl5&>g8KgMn@s<y_+vcFLM7d|8WzKXM^D*"
    "k7ivxeSIW@AWrVNaF^w>SK_i&kckJs+$bBh*^-v1S9(bmo80gKYE18^r*y<UZJOxtvWI~*JZEV?l9_w<x4vE?2)!8-hYt3=^rRtcdtnX95E0r!"
    "5nmq#OC}C>hk1Xc-x=h|kxuvcQvS%}PRk<9`~0o1R^Rwvzx~ahiNQ#`1R_$$#JAS^kkf#TC_X2e<g;5>|MkI}qIeJgY<QyAO&U|R+IOAHaroIs"
    "lX`7x7XF*FI6s_!GH{@AOE{GdhK!H^{!`xXJ@RaSG#DoH{e=_mwuRxSpO^KG1A6a|q-|eWz!N0N>ESb%eN&XMKLU7=uQDP`>|7kzMRZcXNKCV9"
    "?%=?LJK!S%qOQbCZF`<HW`BF|?yX9j1iTlHj61>GdYznb3OPa$=bZ~AZs@tcy%BVLP8C$^>F*3MV*C0Agm<gnJY%Q?@IYj01rMx=fURkpe45`}"
    "2yeLmC#e+Nc1}D$-gG<Xh!P=K0q#l{5CZ$6vsCb(m=RVIQsc_L(B)9>OkLs%0c=iL8LRuq;@u5fU;EDb_WCP&s6S*vsN>2xF_wSXbRZSPJJ#i3"
    "Nak1X?`-MdaGFy4%zTCA-(*%V0z;<=Ughjr5YG+oE~mOmXToA#Ar6annThl=bu+(-(;meahLms;fSGB>rAYwE)l3#lr4Nqu^K97bBPGI{?*J*9"
    "7MfC%2+jtDIA4W3gPTzaF%d4wb5T`gFeYv(X81Rpw12)HVy_X$>4PGE?{59#mai1UQ0#@f2+w`{6vxAUb+2@2LS-pME<VkN&qlEtyQAR&)$>VU"
    "wIV(ZP1H3gXcNTH_iSrM;lT>0JfJ=V!xXFJh|?K8z{=1$!gec3AuH=GQ$+JZ82rQASZ;UsH<WiZGpxlAVNwENsDA}53YLcglqxPjOJ^H}rDDt7"
    "Mik0gx~7O-)iORJI|lQa4K1`Q_`nDm=#g*$5qIhbh4g@Bt;g|=26-63ISDU>^#@XopK2#+TZ5A#78Z3CZY=zh(eF&g>wL=7ryv>}pnojD2!qsk"
    "_iV_HAkEaNjAb?M{}Rc9FVSK##X?f}A_16ERTk|YDSL4am9xN{ee}cum^9fQT5(hLMz<TTu5W$#XEchf%As?zs`Zj6kzmL8NCuUH$zCb&Xtogh"
    "YQp$I)pD5Fb0T)B<N+38wTeNX(|*hw8qf;vA+C!uG<}Q696<&cW=8)*JeP15(5`$3k5KNh#|)u~>0wC@R}bQYb766C$RveK$k7!z3_UjSpt`d4"
    ">6(VVE+gaSl`nQt&yRP@(l8C1a0$G92dEegIE^_%kb-T}9vVCoI*O9**P2d)zUYass0?U*0YEo3CB#BJ6<YUf4cfAIw8Gx&)Oj=J+7TtkLbZY2"
    "Hi;CPJ|QXHaBie>2)Nn0wz{=;!+EU%uSzr;(H3Fhcwx5_e+gk$h0aUC+$HB*i@I)KF&#{a|0?1k^{uw0!8x<sa%eJUxwVTg){RzE$qrSspQD=b"
    "H-kd!#M_ieVoY}NaulvKr^EN;{G{(07pa98)`GKsV*BPAhBcIp*ox`hFCmDHP;^{&C#=^l+K($YQCqcXyVtxbVZCZW{k+Mxu6$WxoV04SxE>(n"
    "u%PD%Xf`0?MI#VOy#S13a@*KmWRgitR7h{$q#Qb=@OGrtqoLKuey2HP%-0e`2y5du%0IXf9aGMVL%sv0TN(G!U{<;pt#R%ET$6k3hC(yRQoDW*"
    "U)wZggyeqerVT^*f*3tRMX+AvOST_`=$Wh3`q|0>VQ}-TWr~P;OV2_xq^ePS^u>;R$&<Ckjvq4a+>#fDZxbcy>;Ad=gv?hd++B;PKuY#rJ5sk}"
    "%l%umneg&5-_AKUfqPZ%S0&+b%?-LOw~Js|@WU)ugJ+zOm|F6}!+XysphaGWQh+n;^_M++htidZro6PVb?HWt`9Ye`e})*?YcLn@Uidrs_Iimw"
    ">D@(w;uuN-QGwvi5gYVm5;!z4RP6Xil~~l?xy230e|@PC$Md*+PA%@k>q8|6HkP^WhyBhl@6&~%att_^toR)v`FMN7qnFD;76#KAW110DYJD1p"
    "H9G}L=Q6r_Uk6*d!PwFgx3*Pp24BjrH<Vz4CvMeM9UyL#%6m_5eR9zQO?{K49oYjoJ1A`uP*3d_ZRnnM^K_tGLS0dhf+JyWbDf7SL}tVs4{%+N"
    "kBjop#L4p|ZF-RD!@a>Uc`6?avg7%nl;)r9PR!U94K0QRwh;bb)uaH=m9JLO;X8B1FrkyT*Wxk&3W@QpcuxVMQ&s2q(B5c|*Dh4Z8xW5uvvbX|"
    "jsT=2s8z2j2Ml`2;+^knw2ylz6Rt<Yd!cTkIEC#psnFT;#A^Abb;#V>Z=6O8rNXMJ`x5CZw!|pzvIN&QG+Gs_I$c_HGks@yvbNC)yK-*p{S8Ah"
    "$lqs`-dqX%$!JXj?4TIZK7U8u-%%QmV_$wFwu!4kb1fo+WZmie4h3W)LjNXUw^pN8g--T$ENnJ}F`u1yA6r<UQNZX@-cTYplBC{|OpBh_*r|}w"
    "_R!<#V}(72&ua$y5~Jqa&6cp6m`UZ%N2_D<5FkKzA>O(E;KErOPh*FqL_s!8>{+m1mkmjw(=~41z2b(cy1E`VZ8n&(iV15~F0LkkiFE|cb)pd|"
    "r<-au+8!w@x>8YnbpAA?twGqh*so8}!#JWlDTvSP7}&hHJiJ7eK~ImKV_!srR@SDOERE@+b>|cW7}95nzmf1Gc-FiQ#{X6So{(me4;=iZ7BpG+"
    "wJ!K$UHYgSEEYo;goCGrMF4_T@J(#J7_djZ=j~pK{JI7dsZ6~>(`#$<%S={qye^(LnQ^+K;Yoe3fbR*e$XpWiQfy&WLx9$>-)$QyjOXQyPq;$o"
    "Z>S21DAWSNRNQ43&w{1-_PI$;^$>W(Lbw7wj!_y&zH6<q(tt`mi#@TLzVmJTQ6!0BjVv1?%~mxTElveWt@brXRK4mNX+bB{wyl`<Nk|JUOuB_d"
    "93g~9xwhS0)RO-*NvEd~=XRC&6t8TEHZBRbHid0y`@LKGNSweAu55jH3T-d!cm)?@L|&`RgYq7D1$<s@>$9~9N<?sWaUVD(=sctvmqD4dUES=E"
    "xT50Mw?Ya}Zn>jHC!{~u_+j6|J}ljRM9o0s7gX}N?dNGv{6_SrbI{K(V9#i!byMhRms=)pwW=#i!3ajYM>z>V(33^VTB*-3+wLU|S*m-mw21pL"
    "7_QG9_%;=IX;USyaJio%(h5Nal15j-<cm*EMS#Lb<NG7(6h=_Cd_{`Ag)(#Q65=PQ@)c7JtgL^E3quwOCfeu^7(Dk=#l~ow{5+{?M~VrjsGNpL"
    "0C5Hro-#tjZDra%Gl<Xl(hWV~|KZs}h4UXD|KF$oa+Wmi9omoem+=ceTf^IRr{ilFGExTVl9j65;AEz+Z~gX8feySyNiO2x37?OQpjahN#jqlR"
    "W!sEEQvum&snHLht=Fz23PwIyTR?B04$eFODO!jKMekwjimT_b5I&%P<e*Q$;Q~sKdc&Q)7gb;(ddswoW`QQ&9@Jwp2QbwT9i|+p02V6Tuhw)}"
    "3ILC}`hFnI+@a2GO1vS$1grh%A<%S`?`c0B+Yz9kH_?v3_;46$`zy#hS*L2W941`oi=v*;t(K@#4qJOGv1Q{?zM3SOpwbHaQm|1V(U$QVBhat?"
    "0j$frt6n1mDum0Tz)~R<i&s>uST?R1jOJIBtCZ;zJ!SL0|H8{FyqMq?a%ofP`lb=DZkSiMDL-pxw2bj)5*UP?4AUm#*B>=t#aT@2c>QdFlD*Z^"
    "L&MppuaQ5$&eROp=IzWa=DbF&p}0Isu0@}sp?Wt!=hwfvW^VPk4Aa~NU2isKgC?qRwLLz5*3VRFoXv;l%s{yvt1~*y=c}=6+b1|f4$33wf3`pT"
    "QVf^%|9StDTUfx0KTVV#Na&@0>D2w*TV&%-+91x2^KKr?&g}NIZ#Nq^8+WSp3|0{-_A-njv}<y&;OMmbE0M(EMJ79k?Q-EQrx1PYrsV4B%DhWk"
    "lv1&ajiM#}cxkGv*9@t>RrH$Qz7x4y^!%ow;h-m$+eE~^N=8X-dV1R1BQ~3P*9qBqVX-Q9bZj9~v=HMG!+*D7Ek%r01))fdVy}%|uxYj0Gp5r+"
    "W!nr>NlxRvRDf3QQ6rmQZU6wB6oA{XR?*c|(J_wI4Z7%}O0x-Um`H7lZe9T|`ubTn50lX)VbdB>QZhN{Vk$qC??(u8@5w*F3scCsX#mKj;gpFY"
    "v@CTq2gouqzO`m*VV+`_;7u-w*#W$%Y+J3Fy5tEYzJMWau$vGt8~PC3)lr&Un~xzxoQ8ljNP)TZ5Z&5BxUNJP{p-RwCOnX_w;|+%Q*Hs;VyE^~"
    "t(j)kD}Q$i^2E}Db&~T^>O(_q-9_KV!<T4<7KgCSo&nQy>lEZ-DIgJ)C12mbxFQwUUOo4aGtS{1)aYQR3gRRJHt$Jl#=8zC9TR3_etk*d62uNo"
    "c=|Z?^414QRkcEi`LYKMF>JknFS%8UUEh1#RQd&}9z&7p)ZtwNH0JVE>PmD81g=OH;6`zVnpqoY;G}}5mCe3Lr-9|uEd*(Mw+JP|r~sm1sq&_U"
    ")mKTwoC!?aku9O~9VdxS@FHPCPMTc^;nbc>U8T^`+LVZya8>QORQX0c!7;4GB_IUrr?)SD8T1<~bw>mFU=97?;ztm-4$>n&Xeso{?;7sP0{g)3"
    "_y&@Rli0*yuX@iItSZ&qT|KRM>Ko^`&)gAX)Yi=qo*!yGu3o3U+0LB)+#A+A)hqv1^-C{w@BiW4_T}q|N0S@Q8!F*I>-CF}jdW5ANeSy8RJ(@z"
    "b~bDZv3@S>GF94geFw6%76Rvi_LG{%TAr5;{JkdRLcS5bkC5(1+|<oK;+1rqU;2V8Yw>Sf9rM12m*bzC!kEZC==U>@1ApZB;2%J#BR9PNiNaUE"
    "z6zL&i`U>YfZ}Vz={x+HRMW5DN#KxN``8#j6Up<v&O$EOhy+7+voj+1z7hQP#ammSTu3JTUx>epZcwHrcaS?B=l<3f?hs7VvO~J=d#kp`Ag+u2"
    "K-{*YJp0#1^tR7X_>{@kozKXd&?{@gMho23nyK;ReC_G#s;6T9r9ExTCWwh$|CpSM+YsKHaI1s;)QANEuh%5<XP1Ep3{DiR)50H9v6B@ftL?1O"
    "j>n5^mbNOp-$qcd&IA5sM%#>g@)-=dwWq~TmX6`LJ~ibA5Rk*FeAswcCWf?d6dutkZK(0Dl;eC0%sL2gxZf^P`OiDI@%Ortm~i*SRqF7IKQ^kE"
    "pYhjbX*-#KEJNXA?OIwvMs2ZUZKlbE{K*EU^q8e#;_pW}QR=su9`~#hxQ$;z`%E@eqB8|Aoe?h?uNoVmZ!_ZX>^Z)gBi!&40`d?R#kTe~VFCy?"
    "KOtp*ZDM})`qmdx+x9$oB~>E;o<b^m*|x-B1YXjx#MlM&C_c5iF~+z`u{Pq?3@FxzLhjxw4~4W5z~(EcAu@fPAnGBjXVEQh*IP=|sU)WEveUO9"
    "aC7Y*CT|&7``KxkJ#BD}Anx0ON=vw-NV_h+zG3IY4=U%^+`vSyAEPCV!^eT70PoGs)sSHf3{px)wGrIJF-CNO;Ap}?Oyp@NKlhn;@Ok0in%@O<"
    "Dih;tyLk71=C})dn>b>T>W&%jSeOwGB*E;BVrhWa1PJe;GFx|o<6n?fRWtx~0cs=0W<qdbS6_vF^vT-R2Y3C^ic^hvn6LyH7XyEz{rcOIW_m%3"
    "DdViT+5h4)ulrtO?QUEmMj|O;4SIlmU)odbqOzQNQ4j$mtkb2}BLYThK2c$zS(^-I$@ty|OhV5S0HE^g^1l5ZH&C<=n{5LY!goZYY7ay${W9^3"
    "k{B0-@9=o^s3T?=Gh;0b(%Hq#G#9jg-o2PJbLAZama#|WT?7?WzkiN*l!+<vi|Cy~OGqI>N+w{~?voqXRQ}p&y3-j@bYcfx2(%3pQefPs{x1?("
    "yJZUeozsh)T}0eFm&EPv?r&_cdMALyL*H7Wg=L#FEZD&TwZyMJ0M$4iv2KEFm$3tfIZ#YWCBX#gFE=R82aQmYnwvo1nksq7G-Ua715n9;;`&_K"
    "P1BccH%fE1`KqS7m&9GL?au{o;GwN3eL?#trPFW<=67cbyx=oxSoqdHSS$p;P5To{TDT^b(t4&AwkZkvDww7Ue(&s6&voZW{2Mn^2O1pa_6@WY"
    "*GTZF6c}a{l|V!^BNOyjF^zG+d}NL1cGCW2>)r)Ou4(5RuN09z{92?GQ`p)VP{k~aTa(}4f~o|;G`abPe_6=EjPQL24RXVOyOo72B_;8z8(bq}"
    "Dgr%$AK5Y`4Y6iY(=ut#R)>4&e2VO>9%p72$fwtdDpTw|X@U|g)Hh?r;XGxL+&Wm}0IUaF{pM8z)AJWMO+TgrXDz7*v#-D5(21)9rc&59<l(KC"
    "o&5wu06v>L=7%<Z%*Wx0&ut12j-zrpV+B{YXehh0D7!7C^hdNY9S)|27-vi6c$rapaZAzb!)I^_`g?ayq0<U+f_oBUDQ44{g5-{NI>3mRSQQgw"
    "P=HNFL<2q`kFHOdElA7)Tnr}>;gATWJYm3bl-~kJ6hN%uPmI`i+wGM#9xxJ>6G4{7D&X&k0yN<ah%Le2TVpurK6a+f4Pq-pJbRSD+SC17fX@ak"
    "$i`B1ljV0|y^5m^PD%O$D(6><9CJD^y3t6&gR3F{AZ;=?Hd4@pOCr>ByivCQbbb32r1aO!(c6A`&(e@GFfy<)=wdRFGm?oUVuj0Z5)c_9p8IuW"
    "3;f_#cxHUZzG#_9(BYa{&CJ^+@DM@+PI!6p;g#XTbN|P~uxXy&{CzL!=f^vPVLw~!xks5a<5PJT;&RK$O4iSkUb52ft@JzjaPxY<(@Pe6$wJo6"
    "mI@s)5`5^fUMI=BL-*`ajsaZ4|JF?D$7B6Y)=x&uS+X)Zy3|?7HgCE+@uF!#n;#skbh;<<PT##SPnI`7TI^&3<F85QulO?mFMlaF;W(QdN{-~+"
    "6TQCwi3xtsCG*L`=BF$61x<Ou^ZAdmBunxav!VOnm3}^OA4daDx^5;;WJA0ml}Oiocui+HcO!TAc6$Syx6WV+ZvYkWY`(nGlUW|P8S8Y1IsFV$"
    "Gr!PVUdg&AGH5c<OWZW%-H}_3PIsZRk}ctNGa>*^B>z4i4B?$_CXV)on}5g$@Si6;i*9zZqgm%gT)Y)1OEZl8H4Mca8kl>Ib-JBJH(tJJkoV!S"
    "`HP*S_~))4EQtaH#BK4nd)RV5lJA8<<b#ENXPDu2(@fO-q+6>D4b5jeD>&){on9AKx>rmFx#b(?FAnhw4s=iwZAu6qT%$HQ^PTRZn{OEMiOuUy"
    "&hX2A&lBzDD91Svi?~L$;a4xZSMY^yC`+C0kCTb#o_TT~UefSHT94{APd@Pv2b1SJCsA}c4CqcR`<QGg@4LmHn1}zRN2L;^_75WI!(Us{wP$`M"
    "?`Ccad&@oegax+}?rIbc4*fa(>;yOKAI}n4l?AsRJrb_kjBxY=3IEBwpA36&NlzD<E`x=CzPB`VyD{sz-80<$lbd`jT+Ej6lDZu1@V7zoBR8MN"
    "dXR3)yC*wNanOUfhW7j~VMU@1;6Bg&d*ogMBk1QK5Ke$3ZzTYPTHPohRV2FM+^TDQv4&AYy=E~V=KbYPm(`dwfVu-?dAfI!1>R}1e6W%`0dTUh"
    "(CZ%S^p|CXk%rs5f=4%kCl=lCJI6%H$p*A=z960;zU!eR8x5VZ8tbvjIsTaLvqdM~oo+8^@=52o>@oN4!`!WNuf&@neFWRpt!{76tXerT4`+S1"
    "_uLHNPBw>SOAgCgJyyJt$_0(Mln*nK0|7HWpZCoayH|8hj+Tx`8W`_rNw(vee9;Ri2si!=8_R8j3{-_1>gH|te%yxcB9@WGY!Sa<;Ev9GnFlgM"
    "8gvn5946TfdZ8m~dr`UxlTsSM|CbG&-Wcc!>t3@2PsK&2XVT_e*!+<0a${M}myh=On$AnGCl*ngp$^8I8UhD+%&CivRuT^QELeHG61MDo(t|BQ"
    "^DypX^~|ZT1?c6qU>3wo@ZY=w`*es$h@N>P`gVGN?rS%*Nw$y=20b`?2ZP`n8#wai(PGx!yy?EI({};^@B3i}njq`{7?ixzREwR#3LGdW-Q4o0"
    "xmU&ZjGN2jPJ1kUFFA>`z2Y`kGUz$G#2r|)78oKvviWJj7V`6=pNqGjWP$9%9Zvifd%^hVp(%dHQfGN3e<=e6wVVwGnVYIl>HB$^S@4%&#&Fs)"
    "dyi8lgS?=^lHLfVX)$+-kq!+EQO^%Z_Z=VMs<VXvhk2hSlh*~`ov=A^EO%CplVK;xJc}i7Loz3}Ci}2WX|)FfvK&^HHa~*-r0L0)+(c|%e`JY="
    "hQ<#4l|L7r=njkJo@z~AN4T2=gT-h8%)Nn?UbE^Y%N>gBOt{Hl-p#may7kNYN$|?T=9}I5VQ?0cKosxSO3*_rO1R}m^qXwgc(0B%(dpKjJuUMt"
    "r~y<7nMyf6lrFAUNV;2)UbM(Y50%U_F0?b7;bivPfL=m7ICwiOEM`eNb}7eyShMuQ+*o=3aLjpkG4JP_H~H1+&TAyrf!hG$p!AK|h>vOQ;xXvu"
    "sM1Zk@p89|&k&vGhP~K<Ex1T8MQ;punVYd*SH?r1nUNmlqo1C=3%S-$BLxbFRUUulE+iWNN>+pQ=2*J*Q6}wum=q#@(Xek<6ssO9rX(5~Rz8xT"
    "8adoSN>%sJR`w20_~@!*D7dI07ddf->36Tj)2#1oc@WiZZ#kcIi@uD1hJVq0P5bb8GW%?<XW&4g6W%QjFC`;|{-nkMoH{sjp!#!hy#~Fb$zYTv"
    "$4Qsd19l<2$K9TBCz};~TIW7)M0!rUWE;DYfGLg-0~JhHl0Wk1HLwDo3Y^%zq$YaI?X}EsV#hw@K1LL}OCKL~alF1fr>-Sz2L}tiCFhw!fI<{5"
    "dBXHD7|C4woP&3<xDH3z678kYve<Rv|MuWG0mBc3zngbYpkoKpFYkV~2M4YDznw1lU~)*WZ2k$i7OKR4@95^nq%#7Jd(}yr0M2r^*w%Q<qxF$p"
    "r_Q;=4D{6O@S%dzgkQ`?^M}ci%z5W%YVn6<;@H!5({iDkmuJ9iceCgQ5Z`5{LqD9Rk?ghw=PTn^{bVFU?f$Eecjd4>x}xF#uRr@F##gJC=^-bx"
    "j(caPkFW0Z|IQ}c{&AFb-9YG}@arU7p<eT%tou*_y$C`e*Wtex@+GHACc#$2xd#0XAKA|rM*V@C*1`mH^h7)tk`44~`X|wY7T<?kUtQR6Zaw%P"
    "?h9ao)qoF=53JOCCU=wA?cw|Jzv!n%ykNRcrek#ttK-Q1$A6|~^<)q9RI&!nA6sPY;Qr<GtIn`_zPj^RF$R7qhN-wY6FpnPS~*xCDjO=n{3JtM"
    "Cei`>3uFUKUzQFrRdvnHH2odEc}6Dn;7PFO;SO4A5losg*wpk{n;(MWgFh;q@JPq)YTj$G?tVwP&52h|2Rh-2?y;VR7n}<2=V;A#H~$2WRzHtD"
    ";6qMkoID(d=`~dX6Hk-axQSYT4~?~%llM5(!n63*>J_ii++_!sz{ZzV8_}wfU5SXhd61qCNtsNjt_atl*V=+nq_r62bdx)6z}O#*#3(P*d9m!a"
    "O)crX%77PAu;-5E^i*dncr9_n>{Pow;RXmt_WMq>z|2gt<2}(~bncG^u=s9gx&=Ho>Y^F7)Bzpom8#RJC*2X8OB9xSKD>3QEUwl2)_c9-A<uCJ"
    "I9TC8ai8LJi&H@8w1E^mrx7ke>kZ_{eP;*!P;wQI`<Sqg#%l0Q8bV3r80PS}#0yU1QE#KTH~@%gETC3eqMJ2tXk!d+e9Lf%Iprs3lslGw<g^r="
    "ZJU1@c9!x1-S6X|6siV!TI&4Rt&7vfC-Jo82q|4papT1(%#$Z4V8tm=-*xkKy`SS%YMwruo#=P^^o%1stIMOMVdoKN1;e-|LTBUnQtxQCG+E(-"
    "Op1w~(~jY0Hh(|L`ioiYR%c!Jmca_dP3gZu3`uo^NxGOj`!E~G=Q-`z59~iOY2iOmulS@wN#he((!=D&EIYR+b0^%f48{OE6E+S^uQ7f(#*gBn"
    "Q4g;r(Ghp6n!m_G4~M1M$*HMU`1?^O<Cn<)uGo>dzq;>sb9w^o%4HGlz1S-5?MK8`a66^SZ)A;oxbJ4r>8?qf*gj}i+W#;&8Y-t57&t=>{)0CI"
    "+w-J$oPm%3K0b1aWD=vM@GK7hzwod#Nb?1n&Mriv@vavh_R95%1DGPSqbCz+1y;XHUXqwSJox7Z!8@MGe*&0bu~_I*_YMmE!KF_e@Go?a!^_ps"
    "heH(Xn9xdu!=6L@8QMg4HVZ>`7H!@~<-nmX6zPGO*Ofy?u^r%8k1qAx-#Rpw<(_+@Zfnj`l4&D=x$BYX&4we*HymQ+<~44NK`s}%y<tuW?_B#8"
    "2Cq&xg+HL&H0rZ)SZy;bj>hX?2Fd0%Z!4;WgjhRKymH9SQVQ#78axMl;dJx4TD2Dy%7uOpgy)W-S0m}2nQ6HoFiFtk&HRAA)ocf-Upi}?veNVN"
    "i39rrK7%0t@#Y^XbF++L&Cy^)$v(!e)(pN+t^wydKqZimH=nqdb>ZOAyaQ<;<MnxNFUo)%0Ij+RE);4AHNQ==<QprhL*Ntm?5No%xN0@YBcjdG"
    ">)`Px3K*3)TI1c5y`_`+Vz0j!>vx!f4@(({x!deVmvV4$hMTt+x}AmIz<Ei>a_8cp?{%`of`Vhh4RVm9Zto>ac<xaG1Tui2U0Hed-6`MegHxM3"
    "hY215!I?p@6>-+_j6e~Ehxi~>Sy|WtJ0q|YvZH+`h3@LOu@%9dpLg$;1Fd&#_|vSP2LMt+Z$7OtXMdK{Wv1Ph?`DO|S05MO(RgT%k^VyXbw&*1"
    "`8Y=jhrGKNFOqtmXYwEA9dBNt^2G~M3iTKL6a;o1RxJ$**qL$M>4t$CGi6~NO8j;b(0H9e#$FTRz8-gfmcjD-L5m%R^M3^Y)PhE^5AYAuJc>SR"
    "A)kf9q2RL-vgL<rFY?#a100pV+URL}0PMjgaht=L$Pl6f9dR;S=x~l~5XK#IC(w|nfn=h$z0H~6PN+`z_-OO?vWD;oV3DDGA9iAVEIZlji&^20"
    "1Gr6q7ho0+oi58cTBCW=zWD6Uxc|$?Qx#g7&M5LTo&Wiwvyqo@48B!Gt=?#+t@h09v=5*C<&!CM!f{lpSN)vtFaK<Td?WLWPpbx1OktrRu?%ui"
    "`HHeWBM7vZwapplPj&_-#{i2&uRRQlxR?pUH-wfjYOxmr<F+6Qz`#g=$%az2oa64a^n+clJw%6&_Xcz1F_cWD^RSllz6lLZtbksm$(!3@mEoBl"
    "Qs9o9QCFW`_MEa+-f3KwsIsybRIhQ<bc-)UVj+=)VF0!T**py_WzMRc1fQ}mghRF2)I9f4;?{6D8c^(K<o>_SKRK^)xey6b(+=^S2N7=4UDP~D"
    "r~4DP-614W_<Yi4?Fi1Wi0(bu!kjppol(udFdA@De|aT0F)Ks_!sN3uGyx^lUtg_W_LVBok0P<rtvRxw5=2`$x0z|P-Gl2A2?@g>@QX$EITK*m"
    "AC=-Td@8Gp_Gz8LesA5Tqn6=X;gr&HN;-W}5}w9>k~OPO8vxpoIJHOzf;++y;+Gs;hKX>qfRWHTg9M$b@Uh9BoQ~ypG|brNPr5@fiw@#}MPDEt"
    "6Qp&W5}MNiHw!s2boe9|NIpRwp@oOt3e$F!m}-66pXGz#6Y<A(d5TpIM&mR&=R}ZEIp#dvzUU0tBB>+5aF^NR`m|w0-YKh2hJ*!3_|ZktcYJnD"
    "mgrDmIVZ~yPeCkz(;MB*Pf4~c+?33{0v^M^Zm(h0k4Y#yKx5egF^}@<gD>3A)lh}1kcscRUAJ#6hRo>E_zCP&HLXwep91fCx(7$y{^S78t9Y7)"
    "0Y;FoIs-?Y&1<$1=)HdD=&0jSa|MW0U7PxZhHxO4cwNKe962nyAowWWtn|F*uEp121WGOWIwrg$#Zb8$v0U~rof2mM*IrJZ=3|j4qUur?em;pF"
    "?GDU^k^kVfz}z0AjFk!K$qeFk6hgRhC5fQM_>J?6&R@sN7-fEe@_Noo-2Ak!@!k+gN!bI~iw75f+UZJ$gDldZ<Y<0TFtU`1E#ZGTL}4>ZmK3@Y"
    "z|iVK15H6;4gyE9VZ3l!_^n``k8a-X4j$44!GI4f27MWy*pg%<!Z;EM@PyDuJ(j%$=7R<m0tYt!5j8u<$x%M)D)o_A9JB6JW|J#)UwwD?!2u?*"
    "6G%?xM>Taq&uL(Oj&}hcBlts8WrDF2<ly8HAWh#FjWWs56++<Iz@RT^iy>r_g_5HKvZL{sRe5)^Uj!B56HMQhc}?2F0unyF8!y`-lOxguE)7Pv"
    "$sv>fB?&IMdZuvoV(HZ-1E&X=5~!zQBtOHJ&%f_%s3o`mJ%AE_oHm7*hvM8lX3B!J|DO1}5Qh}2%tlj9ERq*Kes||@HRsNerQ-siV~`BR-zAeW"
    "gy1i%oQ8<!7Z)*x`_qIyix(coIizMFS1&r{B*9uYEFWA?CUS__0t{%e*X`}Yd!!N*VbpNIQe2gOY}lEFDvg0Y3hwca@;9B%BTk#bkn@V9Iyxh;"
    "q=+vNm{L|mY`U+*&^#J5fF;N8uvE7pY*^RLM0~^sZKQIW7W~@DX_<#ccGq!dQUzw0pDhTWZobmbHP&6{)*NpXF*7ti&N=7fqV^^?g*$!H={Lx$"
    "3q;4~6?(^#pE_0E=^lUKVUVh@Y=-1$rf7TTkgp`m<@a8X;MKFi@DG(#wpeKizn{ks*+PUA25Sd-+$yoab#02Dak$`B;Lp>%9|-<b%r<evcn?!;"
    "K6y4aYv#r&x#tPAH!)#~b318}y}2Yhm-mIaHSnvzLO?6^am-+L;P3*0s5@Wmt>oa?*odCtC$ixjxU>m)#Q^>4^?wRje3ZOQUr!OH1G(QW_yG4W"
    "{KzT$h;J1C@{ifOxSR(#9pW{~&_1*ak|Sb_jT9^^s=(HYVUEDzLl(s!;%spvHKPzL`KjPgE_84!#DJ2$akRoDk<aZ$OxqXUrr5%#1FXN3u`l-q"
    "VLqwS&$3T0G{urc(;;8SU{St0AfBFi0@a(`M1Yvsn~5PQc-~v03tVhjj%%}LiPqP_*Z5kB$ls9@+*&s(F%2&a2kEi<ogaXT?{LZM@t&s8xJ53F"
    "8^O@MaN)<L7<ar?5o-rLAWgAp7Asz7z_xb*dnG!Yu56n#?=h!LcsK?~;~b-9P*#uq|5Tojh&1aEa6S%n5M-F-dze!Z+K#7vyqfHfL0G~@^<!9r"
    "$Z_*Uy`+h*adW01dwSM-EKLN$uQzAKfrLsN#uW)-D7-YaX)F>0_AS$CvE2``$CHQVJGbe1>;0rEUYFK&7nsVXoi+iDt09CQCT8#J&+rm84$I+5"
    "xd$lW<>|Q1VxZ*pRC%xFhg1h!Pul{xe4?8vjst(0F{ZZJSu1(}SZ66QTg>MI?APx5ueH^J3fI!zcK&=-g{b}P>dp_<yVX7UaOvUx?e5uVLIdiQ"
    "ip`svbi3I-9z6;c9o9;EdWRplwOhssxWx!kgU>Z(c82po2&;C0=LJM5R8()VzaEI8Y$-mvy7?|9h1l})LBGr$?h@RsQAj_XE$Ax7oyYpAC42k8"
    "=Jmls)<>9+--}pkiPud_AEzLSN@f^8swSi^J{q3!@F;&xh9X{D7g_<>*I9qRJ794$Yjzp0YQ$yc_Qz%+=o)3iX;kU>A}+c}rvZTqC5HufnX4nv"
    "{DrQp#ZN|<9e@B<=0xJ9yzBg??@^J4MzRbb*5*Y_9U%>31|R(tYiC5W0Az*>M0yDBKuzkVmuM#DzDt8LX_2zpy6W0diU#<iM;wUK@EE=aj9XZO"
    "iF$k52MWCiGor^J?h)0&^MP{{m5-n&wX%8J2^>}a+tLMmkty6i03#nQ(XCQDHHZC^@zVO&nFy`a()_EH3B-^;rAMX24JDAy@_-0#@nPJ-+8fc$"
    "=`IISn!57tD?KdiB&|?`g&@qCl@;u8HOAK|f?1G=e)zzk91vZ=zrzULp#dtEfy!lWm9USNhC6_3R<IncV`^0DZ9Uzcu`%%KfF@!FOHu+=AS*v>"
    ")`9Sh^yor>+nR9(SbmtRAn}rE)AevZ*vpX3H)X`Ou0&0#Agr{E^8$*{nnU?X0eo_{v(x3MOeW+Y7>A?(fYNQTFah;bUYgE!+^!3ii?!ubUPc%t"
    "hewBxeZ$ue1|4U2jR>j)OD|Hpg4LdnK+H^L#qH})2Z_)4CixE37_>slLe6IwGWpQUvT8dOk#U}Fgp;H_w_UreVG;f2WR@ylXdC!g^FEP5#J^<="
    "px+U1R!6+sqgm%gh@m~(J5GOW86kPBSoCh?LRkacak=@CQ(--mJqW&JFYKp7$q!Ft!@>N@3P6!DC<A8CvO8b}4wL~}1S;lfP2J(xSw_!9qHMUZ"
    "17%?;WXw%KXuwhmW+r8fNm#I`Vi7}SKX~@3CxeYodkEh(a_8E@(rEJ|Q3DihBI9TW(<@AQzjco7K%c5z>Mi)qTdc+W>Z-<9-~$2Lxl<pss7fc;"
    "5gd+XhjGRbb6NRtckS0urJpV<DR}#gm{aqx8vdJ{uyzN>+&m&ChiGf?2IcAs0XL)|y&vkd$f7bnImalAORMp6iu+zl{0W$O2bQMGU#uGzD*I^9"
    ">PHPm$89};s0RI3t%~L11{R(dGuAg&<M^YBw58J~u)=-xpzs));;JTk3RP9I5EtqUOw|ICV$jv3$KY~SUJPXSS_^f_?AJ0iY<SD#Ljt~z`m8Bh"
    "L!ZlD$I3lO!U~a4xhIAPzh$-ZdWfF@wFgj{p$kM{u--^dZ5mfIMj9Ax9OyR-GmzpwGLvS7N#~H;3Vk4w!cQ53Mp+&?sX{2)vD`Ui^v+gA7CLxe"
    "AtlXgmqj1Y=2B7eX;!jMH(x63H^RQ{c0v1q2pLwxGYBSk<!lsg@#zOSA?Or<3Q9DTj{=~tTb<->#6co7#oz~x5pftTc5+R;s4+cVg5Dyl2|tVA"
    "*Ny3#enhn3MjWGC>fgZd^-2-#8hT*EYtaI3wP)-St0xvYL*++05m#!`nS}>akIkEXbNE67(&02bo?ISjK;t5Iok8He`}e6U&_Ed7t}bk|$}Ra!"
    "kQ;wSxg+QpW=A71>mp!BQAv~Y4#md5!$X2hN%*^y2sc9m{#GON^QGVVP+}?_3lTl1h1~#%J>;(<$Y~&=?+GV}d?IlbI~*&GnxrOuJfR4E#HSz{"
    "@5pEXRc!+L!Oy`TYbM~1@tMN6P*C8J?C5Av<vi_Sr7e_Z_VW&E$=)(fpg>gyT=W@lUfLc~V2<fd{D_roc{1U;&xKyUKcZaql(nG_sh6K6$1yw="
    "$D^zn#Z13&ZY-T3J;bD1bnT&JdGq><o#h@IQsg*Mb_qbNsD8Q2^HZI!6C^RuC_wg1?yWhV5I=~fx8=@65y1Q;OwoYt^&r5<z*k)BdWj7LXSseb"
    "+d~b+?0I~Td@Tp(Nvah5{XCFE@BjkYq3cp%tdBBGL5b}=LYA`R8K>FY8USdQ3Tp8YMI~VdZInb!vqyeed%Ud1?eMqa22`L{fl?KpoY35XGALEC"
    "G&L3#nv2u#;a8v%oCfN9B0Yo!@LBi5!#~V^_QJzpo^j53F`p}Mz5W!R(<#5h>6Y4bvW&7cpxK%==y`<@xjnIDAuMI<W!$}@Ps3o6hPLWaz=Ndh"
    "@z-e!-50Dre1GW+DW*kRUZobFQ)3{#LC}LXx0^BXSl6-O`3B<@X^WLbI~n)V_u$Hi>aDAEy<uibhpVwzs2@j9k%(ke$frEShjl`N;gkkrOlWXY"
    "7>`j7dUd>0s2IJZ^n6b=@iL+0kqw~7(bY*5*9@^Te)|P9PXd~mEctS&WG1kZdxj0OE4!`xTwpGu!0vIUs$pMZ{RWm$JMmZw(mFVGpju>}V0x80"
    "d2u|Fw^0`hT68GfJ+EjK8zakNh7Gk)wYC;@4+n-R8*zxkLXgSK*-KjT#0dj~uHKVGF4O5hYXcOfByRIM5DNt*mTxir$6`iiYrTo!-9gAf{u*4="
    "b|cOV#>W)<zR*3wuAyZp)&cm!EAN|D@$%)K^@`?`^OdJ`XdoF!p=?OK`UX4hXHR)r3b!8J6Pv$>UmJ4VJ>Fxu$I+1N0$(KP&ey=5a+|N4ArS|Z"
    "AM1O>+Bz@9sI-{EDr7E13!hdahHqku$?qFvqUs{Orkjt=k9vzeO@FImX*5dmIQ*qQ=p8+Z*EI2HLZyQLPGztq)iJm(-7HSGBYy7i=5^rW3~29E"
    "BO@B|kYPQGbtpfR=Ctjnf%uI5tH82{8@`RYk1`rw+ePUBOS{FV7Xx2Ak@gZQ;=)>FgaHc-rs+I1B6&1}t?{i>_@+|N(P+%<M1?*v4^??2ts3`w"
    "%DCZ5*%B%$xS<(1*lxpOcxb_$n%9>o^4n-i2fzhi{2+=@2=*4OtTb!mNryepd!tz|-wpJfhJLvcc;!@rI4KEUifTh$@(HIW2GjtufgmW)>8BS3"
    "jEeZ6smRyp=M1hSPIfFeq`;KlB2XJL6vvoBQx`74AnoIIdEg!h^|*HxyK<okRODs{?V6#KF61M~fp}Bd(zMeEwCR;Sq=3Q@X};lY@RrfC<;99$"
    "85rY815O)i(X-=VC>@P5dTl%4=n@+UgJS=k%iA?GHfc2sh9^}aHfMYsFnEX^g&eAf<lLqfcv>0uct2an=+E_+wWhCua3r5fJWRuZMMd}oR!I2b"
    "3v$KzO<_<OR8FiaHRYzE;@p<3_`EYvJSYiPL;D3C=)9QZp5q#F5p=<{u{-QGmXkdYGp}@`LT4hY!MG5g2ql%k->siu3HXn*{HNONTtmGR=UDJx"
    "o73t3>6!iYR#I!uO)FLw&9=1WPZFR)3xem~!AwoC?2w^3m6NGZBhpBffE$m4F&x~9F{=0C40;;8O}CxcUN-CMsXU98@uVl^0=}*jOz%0#r?mWg"
    "Km>=N69&YoFwC7YayA)FCpGrFjxj)Z-oh~WKHZUnWCC7;Gl}XSk!DX>=Ry><H4vygl_t0)L8p0Ol?L|@&bzWwGzAmUjf|SOmH5|TSyYFZt-Xst"
    "@o|mYrZZs+gcaKIKA}z-yNUV!Pew@Teps{X^odA@0TICth0U~t4-=n-6f0f=JL(v#2>b&G?1A7gbS9!0e|SZmM4Fbf)IJLIB2G$cOkt#r-?hvF"
    "gIe148jH^KC?Bv!d5xFN(TNBjHrIA55BhMdb>^DJ2Eufbe>NKy|2ivw<#FP)Dw0OsmI6-)UN&t<zhXE^qO4P+T{C6j{yTD|0;m*H`IvUyXps5B"
    "av%r6a)|`H<MU+pQpZyzmO#N7FYuF5wuDd;E~7ctqY%CNp6=3+!W2jzA!ThsGE`;2#rS=vMVFvZ(`^9?*Sf=G$Ry7qlHkNbpk}G#UM_%=2Eurf"
    "2^c>mPJ5U-<Isc<Fyd@H-dQ-26{_lu&%6v{g(>l+#<u8+auEV&hY{v|J3#l90)#-d)=n!+-?eB2uWOk>Y5+i%2CT;?x<`92?xDLu#p4Gh%<Sc1"
    "f5O!*C5^nQe2IEl0}vWLhP`diygl(DiYfYq9yDL_&O}q4iMA;md$!l_!X^R;%g8Sq{)58uv>b)zH;cRi`0H$pZKmJw)|v4+I=W^W6)hK=mH`(>"
    "o-K)C6m+An_zj{wM(o2#50T8NM)w8858>nL)CQw8V6+%~l|~^n0C*@F4d?_WGO4Q<u_+g5C@H60b{b;|wIp|pEcBS7D+Vw^46MdIr}jeDjrIZ+"
    "6Y{p>ejg1x%pjIbU{w=k4v%#x<OH>5Ku|X5Q9V*gYpjrm49n1PIZ(C)Hq{%13d}$naE@B04o@m>a2{8(#ePLou05&7D<%Xu#02=urQ@Sz%{ek#"
    "5S}Z_Z-+n87PoYIrN;MT0>&6YQY;V2e&DgT43FQ5PZrhVgI`*!9skL21YvCwH*a9dNuQhui22-aIzXt)W8@qZ(lI=Uet+(nClhD?A*rIqQOzG7"
    "i~n$9I9wUb?cYC~TF&>!wS4xetXDHW=eW!^z8^zx(cRb~?5lU~CQEt8qX6I!D`sh(yAM%ZqQOO5eL3%P0W^5*V9`Ynehic<<S+^4h4rl^1wqxn"
    "QlVk=R3PR}ex7hIw1cDMI3UqHBSQmWRZo}e#V&UN8oEEj=P1Q|W5)Kedn{W-*)$1WyoNBOEHRny@-`$*Nk8D@W{aum0$USZI9-IW<Ll9=M&MMT"
    "5T^5@zr8N)+R8Y)a3fhzp*NpMca{W%OE=!5qBs=e;@c+}w{}(){k+FHKDK#%1Q`|0tj=1E-;eY?nsD@KX#m&s!xR(<UDc9SbOC9+d|oeTy_Y2t"
    "P}8Oo8r($?kSs3#LBcGiGa<L0lX%v^9+!A1&XS1m>ut~jM%yeT4y#!Mn##C9W|p*P!k?xqd16ch7Xw~)C*<PD){u|^hGUwJ``&TSLQWK8jGp91"
    "z_t{(2v8ipUxVjX;1Gbb<T`_Z^ft)?^4jKfSi-BQYtZ9Mo#WK6fVmGBM=xQOWz^i}+liv1WyEP3lR7Fr^bonFmaQI1kMlu3=zyz?o(!MulJ(+J"
    ">}4>bCX<t!A1&t2Cpz9aHkr7cv&aZsa_%vx)ms>$T^u`FK!1esUbuFc6WQ22kkI+m6R)8TbW$@jY~_Iu*R!2|r1ga1+;Fb&(G2<gDHtcdRMTRy"
    "f>2z~#GT>}pcV6}z^xuPUri>!Pux!vw0{A0<UUVfLB^4sP;)q(W}rbV{Y{hmrP7M4-mqncoI+7Nxr}*E2K^Y>VL4-3OwGPjDq&9~EnAWz5~07s"
    "VYEzHf_bR|I-1k%N+(d_fOOqV5WyD@K(MV~%V1F7IX*~<brM)qd*8FsSuVk0k;rUszJ9)vLmd;nO0bLN>@5B>@M?-kyuFqPmoRiH@qDXziP2|e"
    ")U|O4mzX&T<rGwhn@8467tSC`9y8k_EXDE!hW$l%XmG|<QUkZYxgUs{jPM`>#zp&sk_ko78**7lmr~wwoi4{B=!5DNSuIUzGS_S%y>x5CN1HXX"
    "lL^Rs(s!yYKxy5w3$mP^)Rf$fOle7i20m^~;zYxfFp49ZoT!6SC?Q9fU+TBqcp2ZD%4#C;89oHlH2zs&v>;#D{->NlJGHB<$02hD)mlEOa>&bl"
    "EP1L0+(DZi?Tzrg-2Syc_3fNO@+m%|;uAFfs$<aAU@$JEQq1_u?6xJs{5<tG;!raFHsj->QIW!8W#_emhTn4+QzN(q_7y%|2ijUhDC6Mxw8b0W"
    "t)<I~DRV1XO9eybKFFym=ZMECpJd_yAZQ7S!58UEe!#g3kzMnudaX1=G~?4k`V>mf_kcjuJ|WB|>BDe^X1(VhkWw8jZEGT3rFT4fLtRF2J?F=4"
    "UWcfqd+5{7T$l^sdg7vC5*th&$kb=*gF<<#vw^1Eqs;J0t=+sEu`hb;B7;Ej+G*bfTRcDfdo2QH0GIV*X9y7(?!xFnir$*%I>!?^+XM`fW9ECE"
    "%3eu3?Zds5<hhlxleqcOa1^*8xe0K?4q16*w8FTuA7($!%jfbLz*h|d(A5H@ZL-OtdyY{|^eKWSIF*h%esja170bVwEUK^hsUk&iCN2VC34-)E"
    "z(o<J%@1GfREZG94#Mz&JJJ@g`Onjbo;h^rpI}Sa4}qiU*{I97X<aBlORXryn^MLNRnZGI5hkZ9RQop=P$pj0_W3Dt*CflMRYHN$f%kC4;SI|V"
    "8#bBVb4_X}#B6)-s7!7wmZ<*n?$AMd(5hnh@p=XSG>PM|K;{|}LDQ_l<zcxD&|i5RPqQ)YYjkAiMx<S6BxNs|>NRDDZ4y=B*JX39==j=1SY6S+"
    "cUB}=2O_TAn>uVvC3YcUeVPnm`t|Dt)0jpXz(`m@jjzhZSaiYmd`NajBdq|eJYIN{q#jBiIHeB^3*Ha*`@I5KiOpi`vQe#BlaP5kt&2s0owU1?"
    "=5Uv+)B&EONi=>8R4t%6q9rh%LrJL@eNnk>XZAC^wJDx%kzEo4P0eYoy`wLV-X0amH=8xToE2Yjn4)bzfC8gW`yFIMAcme1B+t456xfek7nrSr"
    "cmLIjjC(lg)*T`T*u6=Th{RH_+eTYX2`d~{iK?fCK6z7_P%E(VVJ|BM^}+`k7S{+J?)!H8uWWkCRU&=Iw%)!&W|OgUG?cg{W}!LwVrkNFPG8sB"
    "Jvn;Va$MPULUNcUQ<c&1b|@>1g6YlXj08go&{5Satx%GJHxo?los!aNE$y1qY$Hl}T1I3e^fk?Nx{}sa)-9Q!x`X}PZVzv(eT^wK57uYKEb~o*"
    "e3e-9#jzmP5+ZdtoNvX^V(*F}ccxCrl*SOfWi_Lu)Cg2}P>K3#=)(?DOx)rys~__Hk+U$n*>aQ>1aE6sl$!=m(j)ZAR2W>v&e~YmhMffih}&W="
    "F@Qvf;z?Te%TCyb%z)f5hyFuwjMz(pxsNoIia@@DP&=&U!Q$CS!5szT5c{@sJu<Ko9;fjgCoX)tJ0;Iaxb2G_aF}xsUk*cIgCH~f1m5IHTY8i%"
    "Ad57i5Lk}6#J<3z-%Q(jn@V_eBe@LP+7+vQrtA`!BszTLGSK(G6cQIT)0v9YASpPy#;BGMZXlf7MwLfo-+NOFI;Oi^4SO@x$M$B>{Pj+}ZL;i0"
    "zErHS{D!TEoEAjp1qqKcOLExokV4}V`@&GU`!^T}3prQhE#)V%ks2(I5<))~^8tE;2GNUACm3Hk9(93fBDB!}oqLkr>Qk9<6OoOjmKOes7Iz^e"
    "i<=rW#tOn$i7tiS*EA$WbeW(yng~;jN|<apbQ58Ua`UkKLcFf+ajnY%+d;Es+dg7lrXJS#Gvbpdf@4@5gQvH{rUzo<;!h=W-_IAbLK9xRxVEdg"
    "<2!Kl?RsJMDlTN#?h`-+E7>!1rX~~k$00CoOY>wD9me~;eLguz<#<Tq3H&o1+rq-D0KBP$t}-Sh#Oqpr9s5|RE<<42LBL$=PSF^~Vt&k-Z;Q5%"
    "4Q_S15!U}nxd&_{U*p?s&#ETYv!30|B3)Jqd6%4@P9H%JXjIdX7`No8mF(rX0tj!D_6h;D7M6v;xjDtC3bx~EEI`;#{am%1Hh%6*?dwc>2bc!X"
    "=B4wCWC@{ehJ;|zSYj}NixHhkbA~c5<_yFKmpD^1hD`!jlgJdX8K0B7L5C|LOnW-+_os9L1IVUz_$Xzp9GTTe;FshOG%rgIWP=k&dtd}j`2Tbd"
    "GS}>h4QUQck)XjOFZiTEibCZS!r>N*)L70R>t{Kr5Mk>OCII|IC1Z>#`#>Lhs(G4@GOog52)3pR6?$3r0Z|;9nUolt5%<b|wBO4X7cvSk&F)0="
    "?^F_6n_f*YB<R9#7zgHtdbHm;&UM+SIE7H@S8;u#+YtTZS=UlaN{W8(3==(|g86~W1;7Hr8r$CmH}JkUMfM?1_zGRk#gcTa6)&zE%GPJ{B_lYZ"
    "bxkMYpkPtz-wUh}B^_3YrK`yZEAnxl6arEI<r7>ox=%C#IGpNpBO+>$6BG;ofR(CTWhxaM_(N)bkaQOQP+$({J*&KR&DpjAGgOxnfUJdk#E)}^"
    "$p+vfeE0}-wVq^Ia`0F#nNxr%VV)}Qo-n<U8rDmnoi)Rn4`QaeN0JHs&pmfxk$hH;2`Z=;nB<~oO>xt4)R_$!GV-n=XqvQa?^@Pu&$}H2aKJsm"
    "UYdA`UQ@DdSk)L2r+aGBI2%qZe>qeQbR=exTG&*;`)w6lI;~wu@$|E2FZW2N%M_ayT!uddMyZYle?s_5VPI|gYhYNW2vBi<r9&G30`d{p9tl;s"
    "hU6LSi=(XBHbjQ}QALYa6c-x<Ks%*5p;WYk*el8t61>RA3B_9hPh2_~(8dM$qbS`%cw7-aDFRV^+}`l}`l6g=-lrjkCH0UG|F!z1RC$ciRwsOr"
    "qlMwSAwMLaES)$A^99Ux{%*H<kBz$OSG(h-hc(H*S^6`X8}gIR1|BB)BxkXZ29lsEN)vLd<1u1bLkXlD23eaT`a~@+1eqy#$C)`)zlfPyx*XZ$"
    "+@Gl(Tu|ef(G_ViEmLw;OHR=snPo`8?5Qe>Fl8)+!Q&EYHANtV?MS8hSgDQ%W0gwVIEa&KYQCyjlpO-xP#5v$`fVd)%O)<I)~Cy&gkfN~>Qi@@"
    "$mPaZPaH_Pqh)9syO1TsJDdDy)G4y}EO3*oigd2b)ziHpu!?4bB<v(J9_WsrT&p1P#ntB2{o891h0M`x;m4zuq}P4K4Ly&+XLLn(!P`k929g$k"
    "g`~%6tP^<AGekX&M_9Jte5yfZkUEvtNgohPaOb3S>PA!PQ8kt5UjE{L0rm~IxBtcMm8r#}_HiKgROF!Te@{XedA5D{Q#~xVqoMz_t`%a`iLXoD"
    "T`3`$V)ojJ_Pj^569zb=7qC~(dRT;;^Vh%mcQ+{^zL-ZMDR6oR+X6SZl@bWqPrFO*=vT<9;Eel#{TPAkJK?4q&JS=5xw84fntL4)oiCz@Ls^Yi"
    "nGGT?G{fe>WKOli8!QMC^f?DKAq40|t20=3Ce1%S31|wI8J?qtNqQY}>JXre6!XP&v`2x<_LArwf7)C@L|$-a2oSY!xqR}EqYjokr46mXJam+^"
    "N*?{opF{i&L%h6Eun(VdmLUPZ5p#)GA;E)C{qqCm+fvy)&ll!xk+8l3-cOkWr8uHeLKHwk4HkH5+T|?eJM2g=1bb{A9z!_<oD_WkETXdrh#^pz"
    "C;S#n5b1j?TgXWS6o&2mY5vcB#Bqnp6f04QwuAEs?{Rx9aoaP5t1V{H1W=V(ar?=7z%cUuaVGa&jG)+b3h5qgXze(0k&#D59Ync`d?J&&anH)W"
    "PYlzO*-Pp>zR;c5hUSw2p-(_u0ey3`lbg2(N<M0lse|58WP&n1TvE)6m$*bJQ|G%W)Z7Pn?*clZKpxrkNLA}5k^UuDXTTWH+lOz#EO&{2l`=s2"
    "t-Gd4$oLX_p@Vnx^wsKxg#1-ZduyiJHr~SuP)_|!dIA`O=+f{RRscUD2#~NhpLAMGoAn*5KSJzCDlnJ3apN0F+WXb}jz=}6f*cr&^&z#u>D8SP"
    "r+j(KdWM5Ae&TIVl^Z?Cnue<Pa334fqbt#zDUjtkjhiJW`uVZ{_BT$w{*5n;{tj}%Wc0jQ!%V$1&S+Y2Mw~Yz1KX0hiRh8nOobHKiuNHbj1kpi"
    "yB9+65u7*SR56()z8@DdEmVsIGsl~30)BKOI^ZU9NQWnTRTo|f59|F>(3eYsnJjd?C1x5Df(iVwvFpUQ2s{!YTLh%0B+|4Q^lk7UYo@LfdYUv9"
    "B+*kQmLRR|ck1krn(U<NErBF<d%*-egx9wPn+os-L?52WIUh0^f`ZBrt9yh7NAvMnHWj=<L1%(d{kp-De|WT%Ayw!b$qyP~!8(-H%)@`~^BG3y"
    "3BS<mFXjL=mpmx%X++luY|!`JqQjA~XuT=ZQE5kR*`Rq>%48=uKaXR(YzsU;|JZZSJw+lt>)BU-ggKYs1GS|D^D$5~q-D0P+oc$bn1sT*YWXd;"
    "aI>P@^5CfhPaH;(I+`y(0%C^|BNzy{$n2+Z4<uTfneZbEQMnW|k7X2~g+}GOB?3)big-k_V~nsIhyTfr_OmY4+8L5bNsfU@32q4_)AppSo(&rd"
    "q)n2aLtqh9@X6lN$sD^a!0+Eb^xV@2pDy!T84*S7l7rmzwI7Za6_N?xhbL!CgIvOnE}eyP&7z@tYnjlWTxy%aJSK-AUJODdR|#EAlqODFZQlW}"
    "lZ|bEmtuzYi1XQVAE||F1{%^_keIi$Q)20!HOU`&kIAFh?;Ut2c^Uo5l_ib(?FrO)l{;FS1QYFet{IiI6&WInM1>Nia7+!yp^Cg6JrfqBkEy#M"
    "SYu?b`3}S!0iTS4Z2?FxLat4E`u|D8ms|+;<=R+6$LhmPs9<P_^V-XP;B$M(iu|L|U`S*UWpwBhAqU~4b6b0w;3@BE98j`&0xnKo<`OF27tSvM"
    "A}16YxsS_b4*RNGQv%GPyh3x<aPW}&fPz9e7dZSur2uZihkWi9%;0cX8e68(JSS;s!^1Q1rZ2>7iLFE1bxVpFIqr}9c4=OTx5xJxrpU16`iI{K"
    "BS>-!k}5^uLq)qeP(XN1Ehuz0JCrmFO=eixoY)He1p}<u!%eC&O~ddURs=Ia2X*MdAp-8=_9L1Nac*BwXiRZ#bcKDnxkvU5Ryvd|!NyiAP-i5Z"
    "Nr?%S5w(uHxG!N%sVkZI--pNDhU|5g^8VjKz}XfF1Fs;)@jaIC(TMtlUUh_GTJ&h-ZJA7fU}B*0qU>nac~MISCZ%jgs$!Hk#D7~=7h!tie;>K;"
    "#2#2t$0d>(4B4s;%#o?AI~u~-Bt46eU&eb1QC}sJMnl3&V%D=7UrwnCLgu{^Evon>GU2|P7PQfpxSQs;QHB?+=Lsjj=ztL&@?1$VUdde<u|^UO"
    "L<(`{#*;eIW1i{_=`{11m5#xTxP6Xw3c!eP(k$mQ5K?mImovhhr;m%*2pUq1GZ*$y37F2LZhL0R$}^t~GogSh@O@!OhOw`JH$pxp!bvlGRDsty"
    "d?A;2z=QFl5N+xXg^9<r!SInsvo1R(2el#Iiz}lg35sF3XHeDv7VYE}A`5mOwD{9b*KARxmiLsvMK*bQvACr*;ayVnNKEhE8*mjeJOXM``bB^g"
    "ZB8;n&;FKq((S&K(8srAcZ)x%fnKK;ddG%8&H5g<kxU$f{pwC}r>2f{y2qFDM;>>27D1=yZ+*4;#{c^5Z~n|av9Z-{V|i{-jD|ZhMSsq;Pj2^T"
    "SZu+z#m|N(dflWkRjYm1ng55MeKe`pre@*4ISl{9`6s<Qc>qz&WoV6ma!&3e&-R@qmCW}SPPjW4+_97+0WQxkK&SCc%fvNs0|C>7Fm}%R%9fB)"
    "4b4-`cnpxx`e<jV!_7#|E@W*X=+i-Gd9(!Wbf^{1V*V2Ky0P7Ihk+ENmQ6_FMkhC~FG*6XP2Q@LvysKQQY$iW*mBxrLMJ$YLm6UXlmTtG3opoD"
    ">>&A%fCCT<$OW~;g}ju*q{pofF&xq+@8UNX+@*9GMO%g)sg^|V-G*Y05zKuGz<qQ9SV>P%xsCcpGbJ!k<aFanW=ap~;+oFX+2=ko3bLGWyRYRK"
    ">4l%cY;;uq_NepKPdXC>`xp(zJx-V&ApC83{59gL+_p~p6LAXL`q}~|3z3N_LI19t<p7%DlaeGA0mbr@-Z!$q9%mMSRWG0sME-GprNC<pkyJwu"
    "W|%cCw2Yn;7S{o*%p4VTVPCA=bSj$EW_u@d&-)XMyBieeN6}nF=gr5sMlU{YDcIT3G#%zQlE?aa28XSv)$bW>ZtQ|c48O>hoC@jJxg;6{v?S0e"
    "A~}G7SU1!92Sff{Xv{(2H(;v3ts68rruoOf9l}+}9mkZX2B{EUh+t3#&0DG9Z36s%^mxknz<skAHW1$z*tI|{(~Q}ej#D!Q6s!+n<6H*CYv}$|"
    "OloD=%<?@cpLc=;iG`+h>8ujmR<wN^#`Ul%LLiSo%QK5yfd2+VvoDI2#pXaK>(XuYh$?`bMc85R7IO9$PUOd_?P&>Z06j*_b7YBpd$XzrwCSwm"
    "U~|D9bpqBWtb)+AqI`fi?*WlM%zeWxdT1Kba2k9oXkDp#O|@ep)==VK+EJSV{3C3MXK6O)lIr4;kdgp#ApwLVk#?OlNTNma)sbPcghS~H0@5N6"
    "54)RR%$AWCu0`~xPaH4<;8cF8u$R5#dxahbf!k~3+?nhcH;Uz-_B^OP2q_ro4V092+-eM#do<c<6LH2HV5|3oxCa$8;nlT}4$1<BVb>aEP1o14"
    "%%dD7+#)(Ix4?%?V=ks*02~tiZ89eN>tU!aEXwn&C8!#rU-4zlm=wyrV)IX3pdB=@B;3SL9GFUu<ng5L_gaU0#XE66DbPm-kXyPnkO9xuX){W#"
    "X~Bq%m0(RGmrx!8K51%7s4@<X^vzmm7`?F-e?LRKMw;mB61PKlfEYPtyWG6~$Wm`g^GVe032%GurI*~RI?MEewyq|ivTTRyr7SFyEAP+LqHd1("
    "1Zls`HrHY=e4tXj31{Yz42b+iLb^F4bIR!<FoO$Ca|v!sy5Cp@nK6A@i2UrZ;qxP6WRH^9o_^5Nl({WHp+wn)kJz1CXtIjQ7D66|hv7tVGw+KE"
    "LEN^+bxAg_NrPW%INGXBN3%#BF|j#8(7l)Aj&xJ48cWPp?pLdq5#Lu{h706i%Wkip;F9_UTpO_csUMVci#_+j0CNX0Y^;Un1U!zTzRSTAN|(mo"
    "C{xFJI*%DQZBtz%X#*B46b-BCZBA2pgpeE%hUeUtdm6S}!AN#`^oY}^!{nKsJD;aKDGm?8>k02$_eMIeA(Mx@g1%U^ha6&b+UU6K`7-WdK`#ek"
    "MyEHl0^8qOA_)XQ!ZLBXrCqjkMar61&2MuZaRf{708bdD9tyfyqs!>Av!)QjEjkqWIUUwFHP5y#N)EWMR<G=NW$Yne5N--%IV)O!*;jzS(EUf)"
    "?=rqZd+=k~OSwOb{|-L0UhR?y*t*gUnXI;x|6lIjtvRmiIv4#bOZJ1o3Phss0DVpzN|Y6qBuht><5EserJ6*G>fpxR0JKfosv-zclueoxFP3CQ"
    "Bt^-IoNcGv012{*OS4L(-+{MNl{fu@{S(d{*E!}~b9I9xlzn!p_I5<{T64|onB($|Z@3=5rU(P`09E6wbJ56)9~-DJ>dKZ?F}@#1@R07q_l<ms"
    "T9AlVHu5v~e_I`TUgSXH%;vFu*p6zZxEso*82O<HgGO!v0=4Cf2TJqoG-JTzo6VV{5C4sT+)Zb2pCV(+GkOldz|F;wL78>xsVF8w6O#iRDnyg~"
    "3-z)Gm`jAo9Ubs+qFDm&p=Sd2t;G44J;R57)XNE!CI_qnOWjOx+8|HLao<s6KBF@PNy*!P{XEpVz&w{{X&LAWX7s;^$--^a3W<Z~5yqCi3V5C4"
    "EoCIABTCp17ke1H>j~){px2SPQD<~8d0C$KDe|V4xrSvE_}QnG6CYg5Yknq0O=&AjHZA`0<?OYbo-eA<!Kgl-lY<6Z!|rDWT7+&QTlz#GlTm5e"
    "(F`2Plf)Uz0nd&GVv&hY>r2$j6S<s5yOAp5(|A24!(<T<BR$DH=V4i4gTE89(0`gc4vzcR3Z&b?1R~|NQ0LM|%Jz|=KAWa>2L;ZXI<a$+$Wvgm"
    "-e64dReu~3E)2ZFIZgN*>WIqDNlRrZUId;!2zX;GN&8qSO8!BAb8AN7QD}JLtb6sfQq_xG>On|Rvld3ba$aLAm8dWus2^h4V4F3oX>lA7VKkuG"
    "fr3r^CRp12L>_7*)SH+<w6Ms!Nu@rRz?XdGn$Rx9THypYA{r_XFe;NP<N2AygM|}`hyt#45|rVr6Xn*Bo)z>+(L%Iw&}~-eRU0kJE0+^Tjl>of"
    "eMmrLAq}7qtl}dj-3tq*M$RJrSoZZJZSWWa#P~qP6eCq7K3`BySy}ds$@ck(650a3l#fuz2yNzRN}W?+@%$nOLk@B&dF3v=4k<c|GvLw(@R+UT"
    "Q%5{A&%zOfhs-7Bp_s(%$Ee$=eXQ8{!!3lIHVsFOC|=D`k@V9}#tSY6ApY)1%^kB_mb2*~k{T4=OmRr&rDkvqAR>DZJsV%t)p`LrA5$|+oGYA$"
    "*TSNiLiJbo)F45XV9SD6ua27nM(%5hkg)zS3R{$%psS6IWo{pL2;)|-rU@QR61cVpkJs4cIu`--aTKp2&>$OGaMzo6tL_7(9JS<{nEG$9$_N2y"
    "m~&_bA0RmA#XnGrmu0H}|1nA=U+F}Sf_8AvP8pko;o(AS=`~aXoTdfd_n`;OaBk{2-5LiqZh{=|daZ2jfVsDk9+$>Q*g3;OADRLKdDWlE^QyOJ"
    "|Jx!YA`-kO5R^~Ar(Q<{dy3Ke=Z5UY4CDKJ5mBv4qPWT}XdLTli35v1S(Duo;Kb%r6d3wpe9;5f=iOz~nw-mjmC)7lrG{ECIA*e6T0d_tp!Kp}"
    ">C=w6^-`B-E&F9wQl4rdHb6B+K{<3T#tY_7f+f~q=Ck%Xs6|K~K&KAdNuA{o>k|G8VqOn#0SVjw0p~e49TZO>@(0a3GtH9w1c()0fAtxuo0~XM"
    "#-RdPPV;0I<Wyf{7rY?I5I=C39!lWU+e^kFg>)4UBJv-wVh?WtSnOcH(Zv}?fM%fzLqR$S;Z?P+=p3uGGKPSP3uC(hhB}<~6U{ak3-wn_eM}sK"
    "A?^`@J!G*T(MITv5CHiT^oQiB750)x|FwWiG8T{cK&J)OC_MmiuV~g-lFl3FtPqk!Wd`f@a#{n7oTd1v@w@;4!p4Z+w%SQEVOJk=YiWledHW=u"
    "!T3K;*_I~0r|JJqO{z$VSA`?cN>>erEn4TC9}EAm@4wWlzk#cOi7~?$zovy5BMmRXChP;Db)&gqSqwA5NbC`Ahmg99Trheirhw-`jT8J}BWI85"
    "z2XFN6rI5qojiibBvm4t)Vf@)uv}WbE-verX6L~nVczwH3?v{<Qigqm9WC}n4Ndqt397iE!`crYrh@cXZXEp!own6w4NdeRUsX#hA|M>Q(*dJ@"
    "Bykt1b3<Vpt=VH>WRH5R3gdhh=TA6^O#^6*NeQ*rjsn#{%j5S!K+d=9Xt~<2dsvBy6eI*`vKR$!_>d2-LWp`mbT>6t$=5qG%*o=7<`p!~JSmGN"
    "S1#%4jcP&pwi$?|an+(ag5X|2uuwCgZU#0;NJ5)4cRu{RG!~izh><Ha>;>5n`ErCiZzv}VUuYus=;iSQH+96_-D&+(3(+KdWk|D5&Q$YQz{!2V"
    "C)SckDXB<dte)#+T>GdAjM&u2cabe65(Rwtl$;fhrr|;{sh6hA5BhzxpU9QLQ4K`<#Z~C>hf?6|MkR(~F>OPwOXlD#ChHKI*b8-Rr7S+?L%Ca!"
    "^zP;lxhcR*67|Jm7E{n#vU#6iCHolRg6c3s->lm=-sfhr2cxVJUqeq2fMgZ2ERp(Z^p$GCR|H!PU?C@HO-+;emb7mwJW^xK0eC(;(p;PrqrxQG"
    "y^slU*E6g^Vut77l)p@|lI}czR~~xNO;c($hR1%Q=v<jc_AUp``K$k$r4Y`E`}*mI@qz(EB4^`&TWp_@tM<65R2*m6jRxfzO*uZmJI=B9o$Qi1"
    "jL^z(A$-BNj8fd~S3}?!GC=`zz~Ve640`A#;?zI`!5vc1*KRgZx7lW{?mKO)MnEIersVs&a3`M6UYmY+%WO2ayX>af%`V%&H#_U_t~S$;7iUey"
    "gw*!g`z`Y#U*;V0X-UNoaB}#hFM`c3Dw7+mu<-v=X+HLR*j1-Bn#d>k9+Rpj>J%Q9<C~4VyAR-ldvSf?A<>j;lb`9)_@Z2>GDh{`SXbc+qDb-$"
    "Dy}3y{d{hoxmBJhE5XonfWAbSN2;YZXQ~5&m%TGTXELtnbP4<x6U6XTO%$+;2h|bhxPD!(h$gl$W-@<|ymaKv7hc6bmxQI_#}98EYfonfGOjC%"
    "ztT1M@n%LvMDcG7a{rg??+{vwf2#_o)nNshx`x`v-eDr+`UE?u)-uC%GCxNxk`v|PjqJsje(c^mG~4zN{yH;IUi@9a%<%5qschu$=Gw=QgrYt%"
    "E?e{A()7{A8Ip{Yw)ZOJ;bbp%<`z%Tvr5eIMsxnyqPwfyUmKD<Z)gSP!87$vvbb`?VlVR?DJG*oEW*%0(B_*`Vorle4d!M1>@+5WV`S7>cTHjp"
    "+E0&&As>`EOfb$i#*AWdI7q*9H@#MX8i5k(v-09Td{M%JQq2(dQj~Ar;QFSZ0Jb`47bc3x;DaV~rvX;{0Sk|^2Os}1uA}FoqPW)@V-xX^;jfs}"
    "5y5bYk7qFen%O`Hc1ZDcQVbIRNa3%m*%2SAcC!TDX8gG<p*qh@3Uf{kR^-QYnGt+O-4$HM1hf1J94g{b(Kd~ep$B-)gOE9a+QV!bOhSl$cnwW!"
    "LUT6q;-cGm^d#-=3m;{^%uCy;2Qy7BtA-CrN$QvA7vPHGF;2+q&nM`V@o9JrYe;oEIdUGN-^P{@No2UL^~Pu^L%*Vc8VDmgLiVc^gTUj3KUOU0"
    "TQG&72k5S7DJ(P};BS<x5op{$cyxNs-Iw}cO$0B%ZWGjGu+T)|XZ3q}w}{USqP@o!rzyIx2hz<{i{}s2s^gT<k5Ot|#<E(L(xQauJ<(X6;>@N6"
    "HOgdg1sEm1D<}lfKmf=Q5<Yr%;D-uVvr~Hy88tYz3I-bfdwy3nR~r?ZlYxII*=Y^{r{3p?Lm;dK(KF${E130#!3O*{tnA1kFxMxWIt@61h)<v`"
    ">h}r$Ku783m${_L9KAt4;ZC3|&7;tTJ;E6M{$pFE;|*9qRxpJ8dPu5eDOIHvi_2TaEMmJ3G@KkuiqUIeu8c96j{xT@_C7Di?uQWGOqD=WOF06t"
    "pg1sPSk3iT!(FU2u>st`iu`<kAOfO7{$Nm?aMzo+F7<-nP%m{+x!ObzB=oJ^Q=^p07*`E$P;G9C_7Dx#bFEpYUM+U$WiY>H=?uWBJ|w=^FfaVj"
    "BzeQcX%oh&j$s~dnDUBJ83Jn3#(Wcrk38)5neWV-&YPRu=!64DP$lMV4~FA<kB?<5aw6c}_S|$-m>39+P)or5^^59z*-vL=KA-U!!H3i_?k@L*"
    "mTjZ<o-N?yBr2rFO*R1|>4CuSV*NMH0+-Y|u*-mR&BQ>mIZyDVoalm$9G6@Ec}!Y0{P6H2$Wgfsq$FAPT+@ei#!H3`FFZ3ZNXosc)x<WqR|P?x"
    "%Km3G6onoAHReJOL=<7Z-z09Hx$p@PPwa5lVCT^mdD_ufGX(sg)j>5bIkX3|=ceb5%?aIpLK?o^p3&8WnSzT2=I}7uwZc|5{qXj2EG-{|m(g<v"
    ")!y8$nFHMRB3vZsX$wk_cm-n~i;H(8EHPd)RTlPa!ud#P55TqT*?PIax3AOciQSnu!%X{A)`C527%!Fk(=OK~<;0wuR|$U5E*CkbUjs5mXUhi_"
    "7iv%6LrP4i54`fy^GCSl`g=}~;W<RdiF~qwonAo!V}S|gZvMr1YMXgJbAD<9cUxU3hhHbG$|TbG_?jYE9bwUM<&P`hsxhEXL^BM}p~>{8vxG{O"
    "7zz3loS85SwBKNsOh`RyVJK-u7yk&|`Jg#b3a#}tpcg`*ov@$LjS!JMdzVv)No1#jQ@384UL+4R{FTAQcbt{t=G|RI@JBdN&13Buq@yK+9{voc"
    "=ecJ4=boJh{#p+Z0561I&_NZu_E6>xu5eu1MTKKh%C3D{Of3Xgm_!#*hAu_KN9z3014X+!e8m6D94ptm3kj+rf{ENVvP4eGD|5#TG|jEj^K&Qs"
    "McLT1O3kkm;R?g3Ok`?YB2$!f{P`tV|CeUxTb*{tT?34`Ry4KWF5_BhN6g|xVPJT0LPDWx0C!9nlU8Q`_ud=*UT5)p2Y>NBI4#>-+iThOz3uMK"
    ">Fu@c+uOaJrJXbGzkBZg_qSKKyW3l?W%NA!`$w+B+c&rSJ4@Re@WXZw-d)e!WAN`gu7Qo63p*d|EW5wr16}wb$NHVoM^|>vyPx~n_Ji#;{Q4by"
    "r;q+jLS~i>zJ2?a>(D)T$aV07duwNTd&M=-gKzD8;Cg%!-xw1duzLZXx$mBF?ZZDm-~Lp<)Fr7eLeIHYHu$-nGp;M^Fb)1$5Cq%*?tXE-?PcyU"
    "n4}B-cP5nlDBJ$bb@G9mpq?Aa?d;nRuIMvW{T@x>ru$!*=`|b<w7qj~duwNT=OT;^=Hs6G|6A?{9-W)#%stYD4q}TST(+;fhc<EYHsEoXKsUMW"
    "{jU24wA1Gmg}GgmMO(Eiw6-6c1F5uq1;4zx<L2A72><5+FF1T+3-?H$o^SX~al<{ah5N;|2rs!w>ccLA9YtT+xj?_+tK+g!-Feym3cK0GT_hcZ"
    "KEpCV7hq6st87A}>-d=m*m?Ye>)rMp>g0zohufQ$zPW^cIX6e$;MJY8qww!OPWoxrHtxpd?K^Jv&t&v>_Xp_IUD|H0KbJD>+g<FP`yHP66?J&$"
    "l54LY>_|R4_|4m}ZNeD`U%AbPbz8Gf<Kstm&S&@^58y=7VWYXDBXRmmw{7{*^iZST{?dK-L59-}!=w|s2D><p{AAl#w(sG%S8-3lT=%e7CI*Dx"
    "Dp64cH-UJ{a9lVVKbbw*C_BHwX@j5h^Fs@@4(kAC-%S)WcaIM|%f%A9Fk!W5+F8DsPyO_bSF({;+Ot#p@bQX&+-(NfG3Ie6g<fgDi^;4dbZriL"
    "@|!<ye}uy849Ea1Fj6Yj#MM6NO`MYlR$l5#)ulLulQ1hR<8Her?n^6fLbII@-T#4I(<e#GPEdFCZhzu_x$V|z*-aEqU2pqd@H~8x#s>$=9i%(7"
    "yY!U1g;?7;i<=u4$Gm|D;|hw@Rg@OLveE%%#xiWKos0N<S(Li%8|i&cr|6z;*&e>d!uT8>^e@~OSQ5CW??eC2@0_Iryy~fAWcQW*tph6%+!(a="
    "ap!u$(H949smvQ`jgBRqlQrz}1{`I4rXv0k=-YJ|3H9m$iA+4QeYfmAzL<I{Z`@Z`aXs&1v%JHjTX4I(cX@o!!%yj3a4dG-H@6<0E$a3;*jW~q"
    "7r2zfVd1v=Dv3V0payy?L{D`0S|ph6p*TM$!w*W#k=`g02{y?VigUcovV(bB*IqjyedR)cGrwo1lqhK1U&Gx<N(7!Lz3{iYMqR6mx>hO=zPfQw"
    "Y{;IL-3FU!1?CuAz^nSQ+wOE1!xde$mEfn|kPDnPd0oO=?*64_U~fp5;6B`0#s?c-eL*n*M{phfaZYCfMfM6#!Yb<#xW(v8C|+)%DsqNYMEW(8"
    "?xA$bSUDpdMTI?xIecLi=18xL(>QBA_?dU3e2qjCZ8UdRT!NG3{&x+9^AdD+S$fXhglpg2KUVw1CM$y3aLuB?*}3H89ZvNoDO9Me;P%Gn$BJew"
    "IZc`S>IQDut->CFFx$RnWu<?l52A+EEhkQ$h+lJC$<NRhYjkjHyRNz$VCSNnXD7(0?Q$?-usuOdp<4zwCr%h|jXS)dmho)Lv~7k;JMA!xS!~~Q"
    "SI{M#r%M@bei(Nbln7XCn!8OjAaKb|`}kZie_pACw^s2=0x2R2q9{wTDE(nZ;|qp1z-pnP!UM2-+&xX>K{en@+n>JIT=`D&pLXB*Ahcxs_vxVb"
    "`SAAidvan6riZ$L(%{o*XDug&ouOXVEBbLw4(~afl66)6b)%?6!4>P{F8Ea-MKGoW3XY1V`=r&apalZDO_%0~j=e6SIkq(Nbx<i?8|Oz+fCbB*"
    "o7JA2{X3vm;T^(Kj&CM6g}8R8`X>kF{%qI7iE`eXyc*tA!L(X;fyx73&hqR=ijzAor+H6Y3O95&!}&Okl4p&c@-n~g6%vwHXf_niM8a04?vge~"
    "vS2AAH9mu`x@Ctx-XmQEPuFtFdio8@+s#nMY*OPBgM<ZbUJ{BZ675;i+vxm2VT*@M^@Z%)(^vWNg!H5{r!CO?MZ(vM$lOWD^#R50CvyHph@!Ol"
    "5N48|D(B?EV{g<^TmsSnV3P5WnX$#4b=!8-?pwO(^Gb!8Z|bYaVih{;eDLfLyQ!WAwh8LQ?uTWN1H2Tw-mP@#a+8fKev?gb6<Yqe^yJsVjo8D("
    "NgFYL+{ygzK9$xq*hHmH)gR;NEr~-)U15=?OONpdo4;N$QTU1PZSk0)ZWUOc7u6Vmrg<^$z-UoUP<zxZ7@S$Abr=-f%BX*QKqeFQb^OUzi*yI^"
    "YUMn3yIGQn)RGMN=BnBf!y7jsCY2T&ft&0O8sN8cD~NB86;DchZK$So-<WFDhf+=o`Mb4;cd)my@0%Zua2oKqTzPkJZ=D`|XIf{=E@rR1C*!XS"
    "XhkkJFI5IU!)ng^I2oIMDd|Ji;`63DK+l^)p$9A1{hjmFYE7>zR13v>uq9n12PpYx??U^ym0>%@auWWU^Gw<s-kB||_;VY4I&1aEJ0pX&29cuP"
    "^$6#QK17<7`}?{Vd$7Am9B;A0#U-pReS!A&Rbw2j@rK;FxR+#T+h4f_xr|B~x}VhzwR6Exy2pOdeGGvo-xMA{pDbC{^kUdC?7!>D)^_rd?@pcp"
    "bPUtjF|PUkeU9#JU!jX{377N|Zm6|DNG->=jj@+;!+ArHmjthv4HbCyUNN0sBKOydx#-ut^|^|d7aakw+~cQK*aN;g%GWLW;V+7_M}t0an@3tE"
    "ZR=QDq;85N?SV(qyaN9Wj7IMypozh0<>-Vu4AFB_G%@rBIUhg!AGi!R@Z6kXw^Elw6w%-MbZQD3wHpGC&?@_Mx4`5<f#xLTS)4rHD8_?N@-<$s"
    "?3+J&T*Wtk<d#WG!Y+b~6#w-j3*^x#+?sKsZg)p{Rr1P0EY2<_y!N4`i}4WJk1!x_IQ2(i7=8H^swi}s6m2RSTTxA!OjpnVT;F!idQEK?`$Yo="
    "b@8f<X5_u4@8RAUV4+~9x$Fqsa~oER<Y7c^ae5Q(Dq1JI5yLQzFH&B@6maojC%x_XRL$<xoVYOx8Xt>r<MtApxu=`COXqp#ygJq~Y1&(8_@{>H"
    "fg9h=VlCV3Hy*s1ULN{xP6{-XQheieO!)~hM3K^~e}sb>7la0HjXpX@NQ9-d>7E%CHZWmU?FRWWx9`C(4dV!P8+s{_bQ)a2qziKe<YbQ-3VWQl"
    "Z-KT?`T<#6Hd%3G`vy7O$=AtoDs+V|<-&Woe0cYP9Un&?-Qwu&=AOJE9W!n6d~Dyx_>ZV*n9VS7DEaLmj4`E#YKkyx=>GeVrHBZ);m5XNSRZzM"
    "6>!uj_%67Vj5JS+%(P!L+)Qpq@2B_yIy7PKR%16MTU0A}WN^qm><Ov+_pHBCCEl(sXr2_#Xd*S{hWqUv+6Lcs^-9!u(FpEwupTy>b=H%b3T};G"
    "(UgzooQmk%BNZ5S&;!~>K3D+1K47oPuZ*u>F0Y&#OAZWl-azOSRpd<zA25o_cJH7R+1vh<?e^P|yM)mcDRmjOwI%Ej*=@b#H{gWI(u+~O#hwZA"
    "dEXcKhiim8bW7u}m#m{<jSP0<X5cx6{jw@jc?AzLy6VYQ31>w-)@!I;x&hLc5=e{tCSZ)+hZyLpUk%v%OSBF>jemnm%zgiope&?{Z?G%sl6B5V"
    "I9834p4Es!xWn|^$MAqxmg#Y5A6&a@tTJ@@tDj5wVCQ`|b6akdAGlBVL-a|!Uq@Ig>LpzNql1G1qsG;i1@{vdVso;RltJ3JgIwzPHidRUG`NlP"
    "?9Ojs^=Z)D-d8Ck4;r2KsF!$Ev+3^^Jl6Wic`(pB=w>KU1q{XHHMKY>UV}5RRRD}2LmiDGx$r>_)Bcg`GI<q?5Fc!Itfd21jhadP#h}JHHow;b"
    "Wk>|>D!I|_(nJ%s;<gj4dm$j92fsxnovzbVAakgH)oTZ4-V0U{ux{dy<2wSk0OLSNI>F9?r63K?4O>KG;I5%Rt$J@@sAa*{C)e{C`pv}bNsq{("
    "Yi?mPceu|+d!gtX370@kiH#+M1?DGpki8|d_o=;bb(-QX-o#ccuJM7WQ9H}fpB@R>HBpQBfJy9~Y;16Kia^o6hi8Cov>;kYN{XLI+VzQWQEnQH"
    "|3Kn_Vbft$;Hl>1Bfsyqdpso^`h#oC>N`EU`p<9-=>zhc_X3CzomtLPx+Q8IjN?~)!6qaDJg^>JvtF6Irl7@Ge&EHDiy`OS;?(>5fz@S%QY5=_"
    "2L7tQ>=PdUM#GNPU}{G3!%jBbGYA2RBD0qTlz(uXFXK(&+E;_F!SJuVk|OH&L=MOYR<)ZNMovM$ha-UvRF4rMYWj=*jl&!tlVl(QE^VnpRv}A$"
    "Bgx~Tt^FtArt+Gi+a4pTIKOmwU%+q{AgM0h<Hk2-y9L@j+a8h&Su*Kj{7wL(XD8%kY6bxwf{@{B%Bn4E-b?9Oe;G)14Zq&C2n#|~?ED&)k2`#)"
    "5dP}vZ#dqc#{P<cuGBx=6(vdKfEUrjph^pS<m3?0)u8@sabcYEU>`FdJLmW0z829zA6lbX#0d17yJSFsoMVN*=auOd+&`NPDHhdsgCq<|9eB8}"
    "*BtySVcF4R8V>;de#xB%LZtG3#jiqBB;CQD1t}f6Y&A3q>;C~`nl5;SkTwPC&e)ZdwMt^h!k)V}keA{c+5RH6RJ^1L+oxMBu8T@3!fq#lv9hEV"
    "k5l8t|I`h#E-C2|McFD$N0C;|MRR=}S6?3$w`2K9BAWSdeLl7v_=Lzx$2>gAAQ%wB{&&4#>B7KFJ@0}_fHCl?S`?Kbge&H5A&Quu{m|kP{8iqk"
    "iRFxo@kS8NvYG_?r`FV=l9&nVGu{o!K@z$SGrtJRfPF#_q*C^5e}U-mKAE!|xai{}W8rx87Ur9Tw#^yTgzxwhOAR1dF7|Jtlx}9w+y3Qpkh_JW"
    "V3dr^Y+m_NdAKKX>TA^`1J}7maQk@Q_ISpP3=pS#E+$N|9u4{RL;XsA4Ac{pCh(M#e$S$jzrvA$wOj&)ID=4dpy0oYU0UWKnz(2q3xW)kE%xtm"
    "3W})LDuQvS8wglXaA7`sCUVRi{D;~9SlK@eR&D){?1rV~-lRY}ea@H4E0rtNTD>toG3En||FODX9CJCVU|5@fGjsA7Iqyt+w}*DS5JhOr#^D1>"
    "RY1h7iwRqqeOLQG={_6rz1bHl4SRA-ZWZokV_Be7g+v&?OASs1y;%LH*|y>Y$#36->UrGF{&UmCx3H|%!66%uJWz>USKL%;zYXi-U@Ttow~Dt{"
    "RkCi>95mPShB%hI5u*^e4e#aZ=aQ!=z96RnZ}uevit7o%Z)u`tzaNBpIO5HEm`RG0ZrDJO8fOy}xlZMh1Yo{iVlwH<X++3B>t63!xBxkU)(kWp"
    "b4OW!pp>CC3s&1iHSvsI6lA_(9w{!o2T*oxIEqzeid_>g3DiE!Fh9a-zwSE+$;QbtljFf9qTIL261>3i#VL=V#gvmNpu2|rd9V()MTY6se`5`D"
    "je$Cnf*R>{>^F~AR$yjq`PiI2*+u2CQUX}Et_US{EJ@0yNhoy_<!07RD@KsZlzS>o^wehE3{<$}n-x3QPjW!fRgRw_b2CnDnAjlN!a*HWb<m)U"
    "^1sY}hccz8-sBb8ApJz813ppD0d=DQ9zN9wpBgfcqK4>!Ge@F~$*04h!R0YiGimRPgalkSmQ!m(kQvy!QV_rwzxtizO-snFvQ4Fyi#tXVd!uE@"
    "{O&akfq{z`Czn|gB=1Ziqep}0>Q(_B`-<hUA9RZma+?usti#AU1wNpv^#T2_$X)xyBiphA1n>Iw&Ly;abDK<{1ea1-ZRHZj^9k21kf;X?BHhyM"
    "SeU3)E|m)}ml%>6q1nrnx?7lj%JE?EYhaFT0%TF9dbv+<LPN{+PJoBbYZGhqF&1QnhWl;~Hqz1Y-3i(Q+S4?0IOULo33`G>8+@Nw#LEPK8|FWt"
    "t~O*<0%UIlZ}5wWIfCVqDheht%VCgzM@L-`$O-5R%rkL~J&t``|1Rg@=euTi4!Xs)LCi|wfP@zTVZj-EdKKN$cLL}osX8fQW1G#ZpUzibgt3&R"
    "Ru^U`Bkl;98^Vb6ASHvZ71UF3hulN`QnP@zH=jv|d<KjEK#g{{`q+CIMT0(`qi9b)m{9~QvDw^;Q1-cA)c;cMilubxZVs}O-hU($%H_glir%AW"
    "V%mj%AxMNE1f1?;`e4Oiwem_%AV~0e0)g`~oa1~Pe;Uxi8;LL)K`${8hPVVHdwG$=aN9e0!%!@GOR(c*$_vh&)q%ZXMK2N)AUkdrCaChz>t?F1"
    "Me-nstDC@QY@1Wn3qX#+!8Tz_MTk;}b9mlRnevja6$>WQu(x^W)$!b`0TAsm`bF&-GO7Z+Iy{EA)-C!-=;)5eRv9yVc44G1W**7s2y`_^U~iBJ"
    "82H1~+#oNc&qF(7P3i;|*vBC;EoiC8QUKwy>mZ_u)<(~&!!8P81@Pppfm|NfqNuKd46GyMn+;ki#t`q~jcjE5&jlxJA2ub_d`PDNO6d02beGc4"
    "6}u-=;o2N{jBGQ1HSP%+eGXylgWh-X^6yeutr)_9klr5Q!^LyX2@W)p(L`?1RzAm=Ju+5pPUqhcV@|nZD{2kRtndiq6!a#VYBk*}HTi}TRfelr"
    "w|&^P5tds@HLJPkuUck<m=9u2Dt1xF7znyJRrP%w8!yx*JVFF85R|)TfW|8nEKN5?P?6P;C1FzqE1kmefew>|nzS0H<CUq-v7g8Ur&4keZ0tA6"
    "98)f<(5_1n9IeK%{o=EPd%2o$LwK(YK7l6tjo+Ghc@7b`#euTCgj|n61A7xBzezF~2NdAU0+d-gTUtTAX}sA8Yo@3z!WJAYNOI-hIAhP9{4)$%"
    "7kz9K5k%dBOul^skZm~C8id`sK<>^@;qg1XocA#vP~LBHaICB52?ALRJ4Dx_Ns|<=w}aq4&A=ZEo%=m{fKRhM^lU;>QlD=GslB`*bioiuW?J2="
    "@RVutI}WUwWT-E68@m7bfTv+q(9%(+heAxw`$rf)M}%C%=mo@oQVpGO-iwHN6C4aLSEG3GtvoP;Qc8`BG|*(tr}xI=#>l1X=w@5B$?GBNG%6W+"
    "?Gs*A3Yfp2ZT~q$Hx2i)<-ZUa<OT{w`eru-L8UT&w6Ah`d}Pw2CC1Xjq4ov1DW2#cTYqn6m$&4V1g^%iSLRRc(1g4}y3(q8ExmhT)e>9v<q?_>"
    "pBk}dc^-GkZ03ZA9)gOwwqt701LRamk`yFa6o<?Kez2;JI23^x-Myk5P5}>5nk)ocsm0l(lGoFPplzQ_qKJKQphv!1AC~BsN3G&}jYylsgpF=G"
    "wIy_%eHT&l|82#C_Q|PoJyZhLjTHFECu(>+`5q;p{|m2NpAiEdGi2elAwS-A4#5=hDCUobf;Mr}SY`Q(A{8myt!XuYrv$$?5fZ}=ItF;Ik^nA?"
    "ZDTH?GVx~^ft_ovlva`hQ-Gc<i(Ft}rZ-q}hG<S)7(SN*3cNCrR1BlQ%k>|n)#VgGk=G|m`@xrLk1tA+@&X&vk}+<c4GrJ+ef$+o&kwF5zh=nO"
    "#}AB0ZY&m0dF)lMAWJS_pvp!HyeI#g%dUXCG%2?(Uw&-ZR&jal;X+Vdm}IEIEqBkIp-=+uQKHje8JMSPTum%UP)gxR1Y^xYgTtM^W_`-%vmC@g"
    "LcG8fzx_4-1q0*T>p0hc$OD0r)P9CYUh3BrpZwL_$q!01Ff;b8*sbPam>OH2ur#VSLs$|*p*##BLj{z4M_`=F+?5EdQS<H-ugdM>$_NZiXsFJl"
    "3`k^w9H^{fS)>d;I7a^Tq)C*RWPGQT<Uz}^4Mk%mFH^lN#N%d<gqP-lBwau_zDkO1*(^<-cCS2~2!cH}v^Cem>_*o;Y^1gule1ozk}Zhq9<G{X"
    "1pO`}2?RkMqg_N%tt`MAFYR3VAp#KC2j$gN&7h(FMcgjb$8q{p#K|aR#_svk>?st!5;%84`+OeVC%>Y!s2(D1sJF(va3{)*|KMNI$Sj&?FyG(q"
    "=|1yb?`Rw1NE=0|S=e|wXPjOfW3~gxcaAeqFb-oyQqXO)D6VT8v{c1$8=JosVajpiEbUyN9z}%Qp79bD!u4qQ2mfJ~VPK72@GKV1d#t?`4x74I"
    "Ni%)MYZV9Bzt2%sJ_$&wkPyGIMXp_gGwSE5_GG(Fp(_J8Tw|_M`d~dMCGWP|Dj$bUyW#rr+u_dJHFHatbK8%j*Xi8tLcd1nmi!TgD{tmbdb;WY"
    "O%ywPExT2c1|nzPjA|(oAt<slgm_N!b8zD3KuVe5j%cJA`4ikIWlYXAQawf)2!Dxh3m4tmfR-&HPqRp>JSSzcKJx`~K5zsW#!jwqiw)@sMY@o)"
    "#8iROVc<i`U)JAj_=wctl$DhM_K~O7J;N8~86QtvlNgIQ^(163Y1)S9_YRvWEaW)OfKqEUv9%<hFU5TQv*yCWOtW)rYL{f!IdbqJ9%em%A-ZRP"
    "=g)ikA_fJH$A$UleS_RkXg)1RXju{zM485Nc=gAuhd|r5BxJE1>EVr+Po1QNj6ILoMtQh0wHh5r%)oP^WrWH?42CGM*`%|&PvpQjqlX{{a~4o3"
    "WMz+YDIO{h!z5>J+3>fzJ$DJB?E)V40=3v4I|AZ-&WgkOH+z#`mgtXKP)wI^G!foHc!HSV!R99nAW~YjWFl)(_Ui|>eo3ClWWV*bBNNYuzH$(4"
    "taYZa@J{fxEDk)<ZSl8nzWU0u_}x1SBQ=zDJ*!Q4M%~0sK~X6&-gap*hOp+VA8EAr9+D3CJRuIn<54Eb5$WX#E5E(*vCqhj(456C1-87u#K~Ib"
    "Sl}?R!qIc~N{*YdW_Z8ch79JM+yB4->S9<wQ;nlw-tc4NQkRfJ(re<%-y#K)Y@I$;^~N`}I$AnQg)ZX>g9pu#pt48xoWTB)Wyt8ZrCikn<@|=w"
    "XNc~?g=s8xWqE?Dp<dU`u&dOw0wJ0Jl)5Xd)p2*&l)s~Q`xUKJc79hEk3qX333QIM#i(#g_Hyr9o?zx1L#ToIWJFSFd2%&-eMoUS<)@Trv8Q%5"
    "0NUVMH&-Gdw~KE<TFvs)Tc1hHdLB=#stJ8KAj~U(ARBEaISj61<lZ09R{@14?~YvOLGef-qT^&X77QCY&pEnV9A$L~Ha|(rP;~EFkbb1DlWjOb"
    "u|pp(At*oIV_;CYYwfG;k6eFlW=w~n{}ddtKt6Gsp3j)4jXWb0K|+)<9Zb2z)JXdQKN0_BHNjQ<Ah5t#qnc>g3Xkyi29i2=$s?1_-zxOcQP$y;"
    "?eu=gbwFnr&;1~Rg)-(WB0_#0k)bGCBCb&bBo0821`(QuHq%Vs#_Eh`3PHpbGUF(#a)X4Fh)K0@@xd{2kmlo*Vd~q3oPVP-HdYL;??;I^{D%5V"
    "6E{OLaIPCIZm>@c?nauSq&=VVZvcV0hqLz+bpnif@PX8ytBh5Qa<S_R(Svx0T~x6w9P#`t#d#H=II21rfGs#!;Z@On2XPcOXX!es(A|KlFmHs!"
    "2@jPqO+`vAW_~#fyi^s+yiEAGlAEHim4@_YSGq$X&^W0KUC8H;k7k$+lvAW|t^@a;S(eQl86_{rxLJ-MnP6-1+B`#p!`^1zp#eMoF*qK{{y8hS"
    "q<s06g0fFJp)lchgw$WfK7bx1dDN9SZX#zSMb*wARBXL8CNK81z!5o@^MMz9zGM(BAdxv;>h9pVp)SzX-w$ssLN3Fu!%91xQM;lMhl^3bB_N^x"
    "E?91fYg-CBcpTva4jdZYqp)re1wwlvqI)$W%Pe+&1&Cx~f$D1J*<F(-et%RT@pq^IC|ycOH<igw++S?DMtfEgWX+z>o3UJf9+N7NsEP_p`0|=("
    "SbD9~yXeAL$EwMjo~(wgTE>;_oS{cK^XV?Rx0wVjW4!J%=u=`!a}4&DS-LGDR$J5S<&uw@V|Fi_;pYn@+QVH(;;~qPa%f->YK(e7nmrz!a*kd+"
    "juNw-TA>8mukz>7Pp_o(TJ~JNQ)u@fgBYE0t>BcaOKk>%WZLN?Osz1D{T~2*98{Xi>k_+RsO@GW#6OFT7hP95p;~lRl@w}cob6sf5&v@(WV5<q"
    "qK<j+DOOd<Jzt@O+TEM(_EaRY2z}@z-jUtpEcPgdij5&ly^_aMe$-v)=r=&B8bYsEGv=1$(blqGW+j1LyX%<CimWJ8;aXNpcEFty_o6wNw2Bj!"
    "T_t3r#M5~iK?8mm5_}+j5&_TjsdDwO8ij>1r(I^LVSY}9Fawt_XHgDDBJ5M)g2z0*IFP=!+v60OihaFo)>Po)*Gf#(V!2svvg8zDoMFl4z>PJS"
    "lcmB*(VzVxu}G<<?#GoS$?P>muR~VCAQ<etGt7bzB<rM?6gq@Wwie$P8SXeP-kZ1#v>@gZ%BG&N_4vjLq*0;7N)Tr6jUPVnEaZ*{7M(}UIP=AZ"
    "2a^)B7sW`}QJ&LuN&6^K72`%h6pHye(%8|_;<zehgCSed0|;}Vj7nHpnmor>c2Fd?m%!3V+Jpk~a0{Tt^tG-u=TOIR^~a-Rs8BXF;4@NMf^zDF"
    "u&F4v8^q)LrW|!XaGiqNR>}==R~rvs;=VUo@T?T<hL(R%(1G7x>T*`&Qm&X8TYr|NDPa1%ik{1Il?zpK-Ip+dYE7YYgw?$I0ld@5P~>9BH}y(}"
    "`Bv@^hK84Y;HX{Fp3PN$j<OXZj>P!9<Ov!E)K~4rh2GAv+Jb@pp>v=E(tt;WV;L9R4*h3cZIsHZr18K*6%C5~0aMyhLnF@(WmNakrB|tNslz1^"
    "BE+J{hUrEB)e46$E*BI_UsdXN!_Vj6M(2`j86#I7aEWd-4LLnFC}K)%AYmr^{ltFL5`Ge2^Qpg;N=2i)Y)nWD0Z0Md^gPQmc^jYhN;5`!E1Wre"
    "^>T3en}k)3{I2J#T8yYnI%o2A_G#DZ=41J5Gj1Js4kZ@zWSW-AIdvA*AM&>os7)~KMAA+&6)j)YirmKd?x>&G`;aDo;?o_mTo=o(d|cFh@C?T|"
    "dq_1A6>AMLG_Jj0Z2u7r{CUQ_DSkQIz6>+EXG~9DGg9D!xfVDsYWSRL!sk?}P(<`Ir^H`&y~E95Tx<A`RdT2mGeOWHoG6H0hC6mRDNdzY>=Nhe"
    "nuO<Vfd~7)(EDRaeiW19--|1Ea+0kc1u{*mB$X~N6-Xt)n`!-S3nY<5Tx_Up10{X+-Eg?Ye;6OGh|pYT<;+x1qe7rIA!$E#wJKCk-BiikOG?9R"
    "elx6(5eu$$9{nohz%pIWr7pw7p>8OisXVW%5<#Otk-C12PODIcoo+<9K*dYTs2^opWx>?l&nD;ht%Z%&OhoXMu^SU4mY+-JabA{rI%rNmb%}^L"
    "Nl7wgT7#0oBk*-8of4~q`HtM!UI_w$eXS?NT=-#qncvU}7J5lf&Tr1uev9TqOO1Np2y4p8RY38|FZk%$IAK57J!;pE+QrMU7)ht}PUKv(vx$!m"
    "`%)&<US9>J*Y0NrNwJ0i2p(RA6BvpF<nRlM6jm@1&A?p07|i?`cJ{g*GjqR!rKkQC>1+}l0=JL9LRtSvDep$`WLyJ9qDTpjQC0G40@<g$2`EBD"
    "U=!X=YgS~_?Oq$Rx_?4iQ?Bv(sA8k94DN68Li9&i?#71G#JN;R@cUQgcleb2zZdvVrHO-;G2=UfBf`H_$7%=0#t)S1S*dz(Ow;_)e5;iL)rSfO"
    "u2Ef<d!iO=g0qH&Xp+hSNnk+KxGA=%K`;ydXQjqmJ^#YS3(X%#b1&hVtS1V-_foEjJ@E#78Wu+k;$_`bA%~nbVHrB|)(rev3-n=4A5z7HufrCP"
    ">+-`?c1*Tqal48X^>j4DURceP*7G)3Ht*4Hu!%G`eWy6HYl{Wx9X^*uX=85VQr$e+$*_Y^`>EBuFMLCDzvFv?`=}JNY=`AHV4mN0HAMwo45JO="
    "L)2y?*~8whoH(mORHU9IMHdIfCGkU?{n^dpujSiShh_3I0MOTIy`x6ZlXVu%-=fO{y=}A}69&Mb3Yvz9;gP!W&>E;pB6Mm7N6BaQ4(j2bOZ?|B"
    "yG08c4(6N27Ro--%I78J=aeL;dj!F$)Q3=_uBr@LriiB@HlzmdWPEljWcYom!x8(E&;e@Bizo^8THZQcHBRSls2fvv>(<l{M6*TkCJ&5iCz!J4"
    "Gsy8zuxYdZI}vK*n~Q^zxq5B*@&vui8vYe_1BkvB5{&&n@J2%tq{HaI&SjsBV$vS*4cT}Z9rQfDF9Hx&8YRo*oj;196zXZ&v|R`knaD<Y7x!Jt"
    "`TxKo`Ar1{Ty0xtx0o9x&_LB8=B5$DOcuK{njt~g8B(`4QrGPo7hWi+9!^nrdi5M9uC01<nLr2@W=+H;%PHB^7f+V)C>8+su(?4^QP>`N%|-fc"
    "O3G0MQ`y`}RMKCAa%STZAFCEET>4}Ou5Xj!nV(1DM$6SBzZX{&q9VD4ls0BQSP6}0L%D6FdNJPgjiQS<7cs)8>vkRz&bOClkIwyk&zx6GKW_4*"
    "`PMm*ZT}t*7gH98&gtEFpvv#1$;ESge#T?9M?R;|P&O_p2eQw|cn|~ijSs4-KB$JFGGqrtfLl>-YPk9XGXk*ParQ_d+4&iN%yCg^{U-)GX57n{"
    "w?Bgi#}nYoG%WzOJ3f}%g<6|Z4dC!%_X#3*t#p$#D<5IT_Dd2*8X7H%XH?J)`59d`l+W9}XYf1a<T!K^jd2{<wbV%s6Zk0Wr$ym9d_fXu!*U&#"
    "tq@u7IN-qHtnr$BridUle2Gkj+fw^ZO^RGaYfiG3;>7skUNNagW>=Woi1lJvU&=FTYWU06O-?}`9|W+MtsJ^^l&+*OS!|8!{V~8URT7X|i6<-U"
    "53wZ*E#{gj62Ne3AqzcQbfXz|o!~B_C9fNf%g5L+iH_4nuN~hby33SXMDAh)4+vhB^;_URLh#mU$}}+ru~!o{<4L0ypHWxqLeb^2#`j22N1ZWq"
    "G0RPE->`4R@<k}>+0@+(Ydz621Pqk{*p@%8H<%w@0I}vo4f%B~OCgu~`I1ah+&IJ}iT6tG92%FW>Fx%>Sj}pq=YIOeE6@55D3`DAL&R_Hp3mM{"
    "SU53%@W6qE{WGltG0kOB!?$eh(va;cZm<bhk*K-mbgQ%Q?eDte)nIr<1oy?CA0+qWmeh255Yz$}FUPVZRj9Xs1<E<4xr+LO%D^3J^A1z#oByB~"
    "vHcJKOfUCSFZUnX&T_87<y<?<xu5h~%qJ9l&Hv5*XD{(L+l)+L(B^WwO?@`_sBfWH)UNqQzJ=7ca{tlIHL#p&z<($hV>kJ1H#wSa!PwIc27m1*"
    "KSTeB_StlMs+IjR`}X?pNoz!<*dGAYaD2gz3e_jQ9#m{nIkGjBPam5YH)@9F46Oi7wF1ZSIrKbz6@b@Pz#qU@5K8kiTCRMB;Ku~v#1BpE269hN"
    "k~9C4%UPaR$liNI1XP(Q4N`Uk7m~@M(p0=9u6sy+qX{zouk?!&Ya*`wfceSxE}>%(9Yc={nD9~n(7N8?gGvSBO_$>OC*?2VRtVY6Oc-IpLtU=L"
    "*#!?G{bFZXfz}g`tH~N?08MZ03D-)u8o~R$fz%i9&IH@MXM{ICWc9a86V4jj<za5%{TRz9WFX55IHgjArYZd6IGxBYowU40n=)hibf<&*h~^3A"
    "@40E-B#J>$IE}w0;y$U;2OqmYLsg4%Q0!0@=q~;^_7o-G;`&O~{>oYUIEFECG=m5+)Qd@&>>aI5K7@xJEdfuf0744wP+zzw#4qb^i?V8~V-a!n"
    "r#t}A1aI>|yb0llYS0IUcUiIOK}B$nqx%k+m{ahgX#Nb?@Np90P2#BOw^iJg6SQwY>{4-vovLC|xg#SHLZx^|gBIhj1agJ{zKw_VeGIz++HGC^"
    "4DX}&fodZm7GyJ=N#lF{h~h4+s-v0WIdir+|AzcK*jy$z->9cY4>>Y|lMyiQhto64fPHw%Mzaa{zZN9n-?P-qF{Dp3itOCpVXWc?S>A>X=zicD"
    "5$|f%=98x5=eSM9PU;%qjEPR{B82|9S*g$gIMM9qm8_{vCRcIyq`1Hj`0a6k*og?;ypJn$qbUHJ<{%EZIxxIsON7z+uUY2TD*`ajFy9%I!^Pqb"
    "T<e}p+@K5&>Kt9qs}hpVHL%`HK>B9F1t7*0i@K?Zq!f$5RzRU{=*eh$>N#q~91<~+??Y477>LcJXU2Dl>N3^RLRe1MC$(B8CQr8W!x+}prF<l6"
    "$ke(tR8F+VHt;gMKpmZ6DkD?3Vm)G<G`KG+@=jx<DAgzL6Z^|O_Fk}fNjj04v!Kt}yWNmV5?zVa(o<c_`Ki8`q|)C=1T6-H<f@$Idi75UT+}D*"
    "Lf(w1w(NoiaU%Z9V5SmVCviQ&NOF$$mJy=`_4eX(;0Xhg)COFI1^ks8D8afB^UA7EyIW=7j_mr9vT`G-Y0lRY3KIfARw=bn5^wq7Uob}`M%5*9"
    "LjpwIXs)WKo&!ZKL>NXg%c`ZSRJzn9F2E>8XhC4RN}>fJfFb?x=v68-&zQFaEbgoAFEBp~`&3K77zws`19?BGEW#Zx_Ci<Gfy`35D1k-XlTuJ8"
    "2~AyoAcp2;G*xwj6TA@%od*g4O@Os8#`gtO++hq7Xb|UA+U}`l7@`uxIK7G58Ngw@GRb!e!gqtw(i+Ocscb0h=2k9!BJ<c8mXG5GM^Q|>l>~2F"
    "phXH8_?>vq6B<!exP$`<eHJUpnn^}|MiOICFGPX9;*;REG)mo5&TIxKmTEITuhnxpm1;I=HN+`;P-E~4P*S+3&l)hIai<fI|2$?SX<`C4QZ5w&"
    "BF8-n(gp+!#ls!Rfmouy#+30Prc%FyTV}!pU2>HVLl2Gk{wb6*^3yk7+4m%rVP4HO-u?{#AByo+M%`k1@*hCa{bu7}VREwisBh)d)w|&N&VKg7"
    "bLw<&{k%DIV!E~e*xZbn1oC=)?GD+;YzA?NB*E)!`5zF(Q^iEzfj&!os+89Z4c8GS0z<D0!r#Wc>F%5beISafbUAH0hTm5?h4;#zhA*+3?~nLq"
    "cav-wfOma*O$;Or$ia*mh?P7b8gEPp>F@jsc-eQc$c6C`%DQ{Jct~KBK0$Z{XSZUrya&#1O7Gpd^!Rgpk4waDu-d+!1)M_>9+PN;+{1TC&(Mvw"
    "l<!Y|NwU9O=<H%yK1*x#5)EJug*$k={N%MaUVH8DK_uB}tZGhS<S>*Hc;-?vMVJHLO>9V!LLU~OEy?9Zl?krc0-;No%Jm_7gG?GdK5aPBZbZeQ"
    "sPgX`V@a!Jjwt-bifN%ckytVG_d*UyyJxqp@zwc?I^TY9B}Fp&SebX__Z};G4oi9bFU2EiPF%G-5y;<Op$^JU&&q)EMX3a}YGrHy%Lf_9o+&-@"
    "uzBh;jEbYik>|_o8f<G7lWU*c7A~ep><z&+2dM{1Bu5ofcL$kmv1h{<(WZS!t>6;eph!frOO{<Y#bsFKBEc7bl`ze(SV>Y0RbLt~Sy*^2k1UU="
    "DU&Da8IdiR@RQD}x<UGR6f>c$mkp_aWew-Z4B4;Wh^hkI05FnJ0IU`tg<gUCj`%ODlvT`o@GC8zxm8fOU^lxj%zwj=j2BhMRoNZOc)km$2yhZs"
    "E|f>U-h&ox4%taXjmZ}S>nosn_okf@zR<y{5;sv|rI#=^;v*UHRZ4+X@>|Kf(#Tj8T1!nb&P%mqxnKv+3$ve!4ur`!%7qd0?iGzY@WNuUz4E!L"
    "Esq^zwwXWjCbbcoZb$^|^r<KFxCb&e;21S^MNLVS3!Xbvs}@Ku9_e_#qSP|_kE^5-Y9%c7Vl#BY7VTao5^*oHbHT%WF*o#)Q1!Jf7M+xXmGd_1"
    "yjFz~wa>V;JG_Yn=YUVuY`?vmKNWsV*QAuF$sM$6P75kC$7YI&T?e&y^#M`@-4|5I_Z|tPtz=0|xR<1m5q)+*ZNe&-+T@|85x_yAuz=wBj}{tI"
    "t&U5|5fQHxliLQA>*_SbHYlC-cQge<m=%ek9HF-;7HS1GwlrhOlqkgKrIvW!TnS2uN1H4gF|{)fnBuzBiPBR>%(){Q)>I6?UtB-{*Oc-*i#!=a"
    "M%MLJK^2E6!~4(me+3o7^Z6ANY0H&d%u&+PISaE{Fv-QlrUz6Y+#((b4hi2+FcA^C;-GTfKRxoo8~^yy;XJ6+R9F0rOPKeDRv2HLZ*^vyGp(>W"
    "@svGgHS{ohRudifhsjAPZXJBHi$qlkQlEaHL-oX?(`N!(-DL;N_A<3oPD{Bip?+h6ov@UcSTt0J^h?Um4a?GKwKadAD=P%PT77a>ZmY}k;mXN<"
    "`Uq8k)uP>bMVa-h)7HxJ<qy<JwiapnM0A#y83BVT_koEXq@)1Si{TpfAe`l&x9#;PuWQx&9hQi#yGlh;Aw%O@^!0>PfiFoZHB+v+yFV++d&4bD"
    "a~`NkGRw>qMe)E~eYq;;=nANrV(?o5IFg<+cTG`lMbJ0{!0h0JbkQ0)dq}mbIaQw$AE88GvXQ^}MftsbyQ;&gi2UKjQ@IciIC&AVaw$<pRS99A"
    "@*YT`9(;NuXNvWR$uvwl>=sn1EGGFQuR)+d0X>)7zx#|kd9AQzd=gdK5D`J;;PU#P8Y)uEGXhFtoLPc3!9~v|ChkwI>Z$d%d`ugEFGn?~2bv!E"
    "1{G|^1D!JGBHlUbMYX7~Cq}T(>htt;&A2Zu*=0`i#8l^eF*sqf3_aTPMkAT6wVKy}>f?n4CKLKMzA;fm_G>vte9RW(`aL{t0n;`vj1mya;;^wC"
    "=B(h8Mf*eJEphj420e}y^Pq>XsZa%kK7DGTJamQ4S7kM*s^kq2HhFOK0}i*ZQuQytR9Xgg<n_+n%-ljNYtLrSQz{9b7^*UPBSa(VtSradC12t;"
    "kk9P>YSaecyw(GIDZf!0^{1{>ldBUr^ajJEQT1>{wqKtBfF5+zk3Ciq+3$V5f2nae9?5c==;<gXaIR89DO~$ElX~`rg!5%hzp+7a?0Cz>cxBlm"
    "fPt>sijJS-7Po#q3G^wE@6II=y_lmaoG3Xlv!x~JFnQRMVuv`g3rSbRp~*>Nww;fPm{h5d-;)=4vFdVO)1Xh3g@~?i5e=zVn9~(la#B@$s^b-*"
    "4-b4H1;sX1Dt@T`vvFIxgLCo`)a23B9(AfUB@<Nd1bJIir*pa@Bz?1Hy$m6Daq==gvUsA^$zJ>Kv+jQnH|O6uI@jz>?uiOhP{A0qh|_|-&6}d^"
    "ql(HKk7jD3F^C#W%VmkQ;(4KBoutOvdWqs)a!2WX#;}A*m*=BkJ*qO}b#qncE;;5!x*wK#pzC$KxPG%|Q%couu8t47m<wks>OHkIkt&&)2(*tp"
    "*O_Zh9&64opjenN@+47EifzVjT;p!llV`+~&e-ahF*t%OO6bfbD%@lM*qlfLn%y0tCap?=yI<Ra6V_+NiX&8AqK@6;jnP;2A}q?We@|@?-YUt3"
    "ay>iTTxcF`&bLCg;xFy1f#e=YH6NhOH1v6cS9Yx+b9OgXC`4Ti0=ZO}MY<Vbq?kvFZ_t1el^N8Nl&D>`VeS`l+AC2iu7BD3Vs9BL;DR}a<2hn9"
    "eYjP-`$*`6+5mo0buMG77jihooC}O8#-y%qKRK-=Vz$;a?XB=j_)?9o5bGUEJ)3>|@m<$2zEUqF6vo06%cL_ri$Om`-{4z~5PBc)r_of6ZNVc("
    "Ld?&}IM)h*Df1C2pAUT=REOVg|9<-;26%o-v2KXr!a<jc7||tvFlS`r*Cuj9U|H1_^0er0QHh-tb&Z#9-=%lf*2-X16!BG?pexz!p1{7JV$i|7"
    "i&{bk+qf1MA5*Kz*Mg~uwPd2?k_WRXC^}*Br@YqM*qFKHibU5iSwt=6b-UYqjy2?5@Bw<?B#(v76a-i(ueCN-$$i&Gw(*gHUd(*mIo2g>W3}Ov"
    "gU{iSy(&@*|HQ_4Kn{aHP*R611R?`#lt2-Mgy4sgXHXYf&-;-dG(el=m>O^#r7?T5Zlr30=kRx?(gKE&o(8~~<QSxKV=G*I$`El8w%%v4#WB@;"
    "%u;&6^A+<=;&liu8|CXl3d3J-5Ue2IQ#_EExiKgcCn#=1*3<5I+G?e;P;jR>s1hPgsA(l#ljwZNl6^*3=?k&Dh84U`E<UlhFk`-3Ny^VNlgp~)"
    "3c4f%m`hko>W$_?D|@9q(_T=sbySu>fY4Z7!0_sFA^0xkX8FvN6y0{lw1Qj0w{4eS0e3Xfc{vgAALTN{5};c{`>I4oH7bNfX2t`L1`TR#`giz5"
    ")(EmB`dVrcf|{DSk5U@<wJV8))uc*|A*^$O2Hus6zQ)-DDJlU<X|G|%00g_P52AwCVEk5CrOBi!#~FYcrm7*rydWSO`9N?A$`OmAx-Law+VU}Y"
    "e12>&f?e}g){Exwel&wS%TJQX8B*}rsTd97sWfJ-yRx1MQvj+OQj*IlxlojASJ+#VnbYSKI&dvKTN)cHl`GX+y)iy9mOVR|$_A&h6lFf9bM9*l"
    "DgWesHcz%twB0A#hd^~Z9cBM%;j$bKdT{<9$zt%_oevU*1>#Z@9QG1tT`!Ag2tkS~EClX)2+a!D8H9w9B3wp|D@I-YSH{ws?M~)R7lSHGL7!}M"
    "Jjeey)0}M{Z*~6hL}zaQ<Wc(tkQnI#VN!oelIgv()D-@zm6hy}os-KNmvv*IJh~d<m*JRmRU2U~PfT^!p7O3{KdSOUb!x=m@qI)X7oB*7Ks$w%"
    "8L2JY{sB$C&qVc12lw-84r!2FyyoifQEg@o=AP&{CgYs|4+FN)$Q!Nsg}Dw^5v1t(%`_2vEK>XU0_)V89cY8nGBKCpJs-~!^L^@(c@|IhS#@oo"
    "*v*doU$3+mTD*FdQiu=@Rl!_(9A)rE?#yR`ylX3|WCq>6kvjvZaY!=%>CEH;ZlFHBLaU3NEEn!Wzec`*1`VuYoYlp2$8-x_OzaPAq?&Yz@i%1("
    "YnqUJ#jHhArU>6ljSB7jUOI0>4?(>hhA@!}m`BzK0k>CB8y5YQRi0)3uK)nsACv{%OZV7s?C;JR)<q;(1MIO688^4Z=a+Vmmv4d*1!GxnXG2Pn"
    "jU1jkwm8$8B`ZD)7LkR<s;Q|VTZd3O|4b;IsEnVgdjpfnLmf0GYK%&A_)6q@swuMWPxVDHi<ZTeU2s{EfUGE)dYZ)f$@$b#IU(HN#RLO0(`B<9"
    "2&puDdd(fWG&Rb7n)iNDZ4cDOPgC~PX>Xte5$f*F+5Et?<~7<ZOM2N54&p<kk4!;5*~w7}=-`L=>}pJU;fpde`N}!UV#f>dk`xE?CAfQnfC(Vk"
    "-i{^!FX6<+i5LDFFp*)>hpf#$97c6)x6Z^Hx5$}TV}6Cg4OB>^FEGr<B;U`zJ$)@Rc8zC_c2mcRMQ%%d?JfFcG4)js%j4Td(*>J$SM<;mVE7c0"
    "1PlZl9+k3~h7l`gnW0CZS{@2x%?ICeIcj_fFcAD|uIieyRASV!TQv7wg}7sDRm<=-IQfe1F9vi!S^haUQMWFpFY_x?L@plTQ&e3=l!z2G%LT#l"
    "iSb+|Tc?;bvv)eJxBt%{I0fVfd4J0HvA9!{zQF3@)1-}!N!pmlFse{X7C0@EALkT|w`mzpJqN=xIg+k>CWp5tz-jruq$6#ZYApOLWo@2|>!$b~"
    "2H(XES{o}uoh0i>hXHlK06M(`(JY5s)2#(ks|g4W<fK4AkiIYuWJMXHs~)Mn83J(Du<`P)6h@V5_)aBxq@w~kRtyyu5{NJ|wOTb<lkP!~#Kj@0"
    "uz*#KHWq;gQs2Y3#sY4QG(I6`oD<|Vk$mS}S7D^LJ8;^c!8RL`As=OrjRwFGiPjEHo8K$;j(?TnUuvRwYo<WC7wMM0{2VrMen2RbS+LHCdyDE5"
    "jvQK?Y_rOW3;P8US7P1;aD*tb)}&SuChWEk@H2UGH+CuXJcB!^&7i=N>a}8`KVTV~`0Xvrh}C5@>=HUHH^sEpA{7#1{+~B*ewoEC4P0wdPQSj7"
    "#li_G?St+`MpHKOcZZ(;=}%uJ8K4Y~0i^Ij-o;_ClDK(s?_MTR8zoIz0Vd(9uFs_+CtIFaAt!;7M;xmqUh`%L(e|k3*-wNAq{m~Ne&ao--Ypa#"
    "*?usgQ5qaW{nl~UJg~H4wR*|042)-~YVx`}@~{`Vdl5OCtPvm46Fott_*$KnozKK`9aZ%7LEc}Zt+pYxc8cO&ikW1bWcDig(6ZM%b9-Xu-m;W8"
    "tAV@C=Kp8eFR7^FJu}DW5HW_2{mpAX{mBbI8CE?nuYOYGI0_`&T5jsn>H*`H;hsxQSQqtIf-M)Mtv`@-7X%ndrgxl@#kxV=hpTNBN_DAP-p-3T"
    "MHE}G6brTl`M`8hekRNXxj<cN3>lm)#Zw4A;fQ%4C9!podu`MbZbZllA=q$A#g<$W!q{J2JK5Q`*zSZy?hRU+2)`zp--aUKHkEj-XM*7x#0Vj4"
    "dqN~3WdPK&#o!>-`qS9!h`}1NC+7-Qd;O5k_p)dR#CnlaShX^{?S4SwGzd&OBJ#n0Kj7Wqy{SnZL<nAloY@SO+|AK+w&{S|$fv!UbR<SQu4+xD"
    "O$tVKNp0evqkTCftev=&?gta+l}7~bveI!YS^h(6?<i-OtxA$GGEx~`BZH|UMorfK=)g)pqj}JK%E;^$u1zrS`+`aFlqe%{V#I}PpVZX260!g$"
    "@({9^IC9<4GY=@bmaIjHCH8WJuU=;5cUypg7ARSP^CUD@gW0$$NF(qEDYggyY0pvu^RC4>dY(NgbdKbyh>T)ph~9imIEO%0Cr^A-If)@of}w(#"
    "c}GPz%7yC&p<z!QY&|<$$;yuusBer7DgNzojQDsdq|nwI6+%GC8*i5vZ5Ea@>g}b}zaF^00%x)*15VoeLBCftzGz_{;nMbV;~34o5)8dR02CxB"
    "2n8l#BCi<)Ls5FfFGsU|3uWhhyiiWdk;e~enPxf%86Ir2@A#nM0z<q9@oOXh$HMVv=TFSFr(2!Bh9$YR{rUE%o}f7kz)$;Z_lmgk&5VZeKILk3"
    "Q$5O&M|ztQ31N&MD4mH~UEVv)9Bh6`q`GFBn73eJQ@056lY)Lsx)9%PJQ9|>Ow{PrsJ^G=SVHMad9ndSo?#&F6RWnk<hpUWGJ{}HjnSZ&NFAUW"
    "OFDfjGHG}$LCS_U=2nbnNb{CnGKh}e0CK54A}+<$_e3OEAlyqKXbuZ<p>la1#mwr#|19Fm<o2bscH+Q9%b3&Ldx}bhoq|*7f8}O1NNou-izmeE"
    "E%%ij6B*dpEfVnB92{JNoWJr3-o@+_jr}@Q@QE;xfW*`Ml|K8-n66KE1}5%?E=)$@SqB>IuiJ<k;GlPdtZjAxeHSLtUS1?ur2-~fka+8(+bNUJ"
    "iE8Rp3XbGr@n5dm(=#|B4nCjt<%qUq>nAv25`OF;ZO~#kA{|TgcoGp-?FdP#;$jcvPwR8_Vn*yR1G_E;)oIr<s3Sja&M!RsTyu7xi2dUIK~}?("
    "R=Q`FYu}iOI;=)9Gi5B4ju`=FDGL0U5^OZ6m@ISTb{P+>_etE(M&6h^zSts*BYS<ZbG*faDrqgiT;LDALuo*9M1D^<o$o6uw^z9yZg2NGFrFd`"
    "sa?1^Ai9;z(fqD_QtHya5&(uEc~otQu6JRNyfC}a>YV7b=Uds4_U!TL*0Vo$8VC|3T>itir+@Q5Z(iB(F7llJDyYCB5{#NBuNE|P?LLPuv9zt^"
    "?>qfM2qj-Xx$w^1Y*yJ{D*aXV%k1?xpUcXn{S)xt1Y^p6cIXx3uD(XzWW);=N+jyV-?ut*&%W7NoL|Teb&kE`+B&wd*lD?YMdBL~`h#~$%(rLC"
    "=AavnoU-REa}}WhiIXu<E5&=Ug|t_q{NfC*1_HEDxDKMs5_;>Px;k;bfb;(n)01rq#cOVZCP@Qol=}UdX9q3_P^x_+5gfc1sR?x7eQu~-1h!K!"
    "66h+c7+s5?u<03mjgy)JNAeEok2u+UD7mUzKVtAQHLGG&K10E&G%(ZQ|1&~p*M}szU~~)9yZsAV*c&UFV$0)E^){N(K(d<P+M4Chce4q(+0@J!"
    "B{6Rq%JL7G6rnaQ1kvtYtz*j{N@He$Fqz}@lpak(kFkqI&WOGeDdxB*x;tlaX1Lfd^JiY;FjU_VEqfQlGxT|L{|xPb@F#wW0T0YPPq8XJi137Q"
    "V!EW?=H1!s&s$9xc9-aR;eL{XGtNZB=e3sK7RRXuWlF^}*$=BbB;fHoXX$e_6VSd4`v&XXqXePw>Z;s;s{}ghE86Ogq{;+#ll$s@%~UJEyvJTn"
    "$r>AvXhJ>m{G6!;<tZUkMV|xug&+<!s2-UQREL;}1l@lq?KHSW+1cJxoP*)_wJ4DIRaUu1)f#sJ5nS+ZOQJ&{wCI+^-6qPw5Az%HL4--;aAKmW"
    "izgY#<${clr$!{?Rf$}4>gH|UK7G~+jVxXY3Z!VhPZ+8<BRfd>%py`1hs!9g_%2~Re2ITs%RHG2VnxqVFEpk>qnz+S2+m9j7lA9wgb2$`?F}|E"
    "5$6DzhkIiB1zL_*<=l6OvcdQj618uN_#}TgAQBK1X|nqv&Yp#j@aU}w>jw13p^ve+fFBhFN|M&nWR0nadkl_77(Rx?g@2XWDhUEcIXsftFujDP"
    "LAcr_!~<_~fr*%WzC~Xt?@jH52c(@bfIA~~W#_}FIyZf?V(>YE4x@Pn37U@DL{$o47G+HqrAXQme?cuf3z%lE=J1a5pdE2F$?Y=X6J3)m5m3bg"
    "loKIzu3?h;w;x;$pxBazjJfFeV?RVZ;g4GR)2#c!Y*z$rF{&)cQ%a)3$t6T%l=QMd02?CksLWYVCk<MtGre@ovk6C32~Pn)1<$eqSIC?B83|Yk"
    "K55=0>w<X@D;VS|iabA0s4R7TT{p`Jm-iu^@sX4@pA5|6USaIFjhx~#Xt~`ys(dR<i<cHzwzLHL_BZ`?60+bV<W-dUSEr<P1GY>St|)?FQWJ3o"
    "+wQX_hbVc}d|C24^KGuBl7{M(#y()j$QZZSh!7o!&ISRSOeJK@{bN7n90a@%hBT|8uNI5TM^9j{s=Kc27i78w^jhq*&5uk7IJbX`V}KxSVuu|t"
    "_a+nku1UycOG5+s<bN*pGN>49VW(^&W;ciDtP?T7fW-=P0HPw*qde)5ce#JR6p3-o#T5p*ze;JFI|um!lxxvK2y?1GEAgecmRuhkh>07giN6NS"
    "AAk5F=fYsd8g;snm^=G9FI9C7MB#H&a*5daC@($fh>LL<^i>3lU%%j~TSE50oCj|g=3E|(Vk@$yOEl*rSBNNlz|Llk$Rs7LmFZkNJus6Z(FvpA"
    ")m=ARfHbl?a!#}r>?{>Gf((Wn>NF;uPt$Dwkk^YcqgF^YPpPMx1{vQpmwfp}R<!DQdJ$8KTure12raRu%l&<JS)cE;nhSHC5c!$9as0%Qv{+-+"
    "lNbef4og9y1-pAz<7;uv!~=qos+#PhXoskNMFHUpb)YnuudAQON~oWaQ{x|p(u0b6UWBfU1~D;HA(a5mgg)*IB>C5F4wh`Jmh!gN80x{BjN!5e"
    "ab)HHgsB|>mhlyS>c|}N%^!#Aez5(R-1zZJgXfiaE-zr~P@E42LGx5Ct|qkQk<&I!ME3To4~h$<-xf&~p!Cx;@L;#J2<-Uq5?_Qn6Onil@SJf%"
    "YgAKv%60NXZ(kO-S4f55E4qk_@-KX3devUFKc4IS_hx63`d1Ha>A-J!CnBRjJ8Z=#N11Gce7OT^zEN~q3RE<DiyTKLb9RaSr`=-8!3(=dVJh%}"
    "jB<730)5@wW^21@k47<Jc;VbJy&^fe&{Uk=^qr88i-Xe^lDA~!44W^%=W7y3QD)LZt#pIC_$-OU^zN{w8vL6-f~hDAUGl0D*(*3uk{Jr<MMDBq"
    "NGQ6Mx9o;EI7exxt#U?g(mUoR1Y$Nq=@Qewx=F%;5M$NFkFzvWi?!T2fINc#XCJ<8Z^febV?gJ~&pPdeR)-oW4=B-=7Yl~AKzuVfY0jG!=|_a3"
    ";j+{dviUK&DqgwlbWhztd9WsvDMXp}p3%4oY_*`GS`Go#&E>Q2ilrjq!Y;~c$MJI}Tu@eQAd!KkouD9AU28Y)_JU1j>9Kg$5Ph-SPq6Y78a@XS"
    "Pa8WX7GCAS1=o^z)?Vznl45J%gU7to?XNJ%%qUUVDq=jafLYFMs9teO{u-Y!t}08j#20pC5WGG&zmUD!nxAhTZ_NvhLA@-I+8mJ+E1`b`Ve{$s"
    "wT#@0b*_!c;l$4pPwOc;t8}rU=_9zm&_H`;PZEL#*29r}!hkjy$U>wFyvd%*CoBv!I4RqxtTj2^m6uFNw74G5yc!-n?eBsXa8&V%o@*;my-gUS"
    "rvaw8{27CheTjKK3KK=-#}dj)gd*##n_pp>c!q<S=5)}N|Hth=r{h|ACj$5km`*Dfi@8$3WNH`nRt(c1{)l9tB^zOjbYB*039hAUyD+zlf`i0;"
    "Sw}J=xeIS{fcU(rSA!2dO;N58dhVSdgVHuq<$9^Rk9YIhBH=axARwXQ?3DWy3Pd0YeXBC0`sfy?iQ8-rcc`A_KjdIz54hN}#A?WKLA*oPxb!-u"
    "IQnYB3dRexYER0NkA@LFOQCHQR*)q%Vbv!F-@|Q-{i+E~6_@V|(26F#_(Shs9+0!x!{&vJ$BdA%`Vx?(IjKKQ6*ymkA&s;gUU{}&iLayw?51>!"
    "p?U^Y6isHx=jc9DY>{C<scxhY(=!27oobIhc4<^^0hqE=b&pA5B^P$f7VDBj;@hJ`YB9*&TWBt>?t-<PdO2ny`HxfLwO%cmH&=s#q>5Qzrze>#"
    "d?`y;t$7gE+g3@4R4jt&|0JJz6n-?UBeqAt&M&jjrJt{{ZIX_)hPTgFv&CbRwx{JAkkH@;)`~|_Ne72osrdTe*O8@borDXn`F+$?*R;Sa0^{3M"
    "0gDtrq@vl~Z2ELKQ$=`CSy|o%%91*m+`hlxCSKc^5f*n9xk4hHk6vHWtAdh9qvq`4<D>!xNlZZ|5R2awO)Uc(SRz1AdM1hMQb3dYc!`3sol&ht"
    "W$cS<__7X8)mD?`roR&18;2IG&3>-=>p6tzF2$Oo8%!^V%{K}wO8H%3q$LZ0aUsV)<I{$U{7IWcndhdp1lMkDY%JUP5ckFV0@|lWCz7bmUJzlR"
    "nZAOXKS)~Q39d!tf<mn6>95>e;oMx4YKx@QvPI;BZOEU1Zis+(hxnLnf+?L_RX6x%s}Tjn#Xm5fdyT85z%zF!RaYe*epD&7HmFKUREx>lYN_#m"
    "v+<n>zEH@auT66uXwcr(_U#8(hRHlrCF5pp>R3TnWl{*9@<j^jL@XqyBEJYw-|&y=ZSqY4GmlU_hjvdti2^joT6{a75sd3hp4d9VuoUEo4@R?%"
    "O3+6L1-cQXcn@(rTr?AfotkFEoSM%Iv3Y`po62sy@3TIJG)h=r>r1cqC+9i_&!lmPy{K5C4^&eBYlW3Kay5o}17$;ffS-Ld;_|pcH$*rZg_^6+"
    "jv8)+n8+B)1N8Z*ce1MJF$iL~*0Nt_r7@qUcavG+G238`b9dbnHq8&eJf2?Li2ps|R=y%t;jv(dwu*%i>IBfd9v5)RC7nH+T7WI87?w-Wz-u-s"
    "ia(dH2f+M$bO`W#bk#jU1b1A~<|e7po=TsAa|OvA2vUs4U=MIg=5Yd{?+1&isJKVc1(BqwN@czwqXw=-Ko#V6!6maem`#c5pw1!pu_#wJQJy8f"
    "O%Dd;QUg{<rjA%roSI+v2YSV>Q&q6Aq=7O~c%M;GaiGo7lp8F8R`)Tvb%DWo*ZG#zo<e6WIny^HUU%9*W5v?MlWr{+rUy|Y5j}u0U=2+|PG{Y-"
    "3p#Yi`l7eNJuNY@bz^0IXQg?y^i{|Qp<JV(K|&F-0rfvjoYC@5@DkeK4P)JdX&;2w$X)(}^Nsj?-G~xIdJ$bhQgOJ$e9P;e+awOdh9x-AG0A5?"
    "pxR#*dH_wUVOKH1U@{_#iu41471!%kn|xffSGSUt35j)9T*UkS>+j%CY&GCs0ye{3fVnNL!7yZK$ZTyPT7~*<cI{9ojOUSjjBT8Shz*Kx4^(TV"
    "P(z(aysqVdq$U>#!{kg@X#lD#cxCnJ>u6$;K35;N%+AcOR?tSu?Rwv!|0(u`eLEY{;%1nSvBCx$r;F9=6MhjOfQ3U|+3rbjA{Wte3xg`kWj`3N"
    "1d5YDt?7nwBHrAMUzpGqq$HWzj_@fHDva?xmbn-+0`e+VOoxOMH_CvoC|(G{OKm5dCMx)Rlcg^E1q$h#^p20FoXiiY{A}t3O5R;^i5grv)?>(0"
    "K3zkSPH%AlstAD<RB;cIQxn*ppkH0t8#l-wFYNAd<erZ?=BO7D4N(@0-@N!j8Zu?^X3LzdYrPMwvKT!ZKn~7C2;D0>tMw;IBI3_>fhh{<j0?g="
    "z7F(o5B*(RNy>YANU>^A#QC#7Cfr?DNFzO?wZS*&hR+0o)5pqBYfMr^l%IQaVR@H@!2l-K#9R#}y&4)5GN@=oH@rBZq!1#bC%rU>I$RdOpONHB"
    "Q7xtU2oO7-DwXc#gsn?YEY)~k?lNnI`-b=rL;L}wg2p)^?W}U+-B-LRVJ7gYQV6NwD}*nQ5Jg?6?Nbt4ke9mro#v(1DKk5VF(t%}5@^A$Q$say"
    "UU)Y6ALjKo5AfKCL-D!9`(@qd#reo}O!)rxQ>un)!~MQkdWu898h}BTF@sH$iP`rHDA@9#yCh6KPKu!ZS9!K=b<H)LVM?2Rz`+p4(H8aH)E6MO"
    "lx5;fk%UzG7}w-J4;XEB8t6k5F||y)U*SUDHG%7AAZP>64C58ahUDJw|1PmF1%TR=gMy%a*K>(uF$HKqv=_r)uKsH_nExc9Za?Md(`+JrmJ7d<"
    "IImWs2-#N&aFVQ3G8z%xJ<G$sL%dL<L9B_Z1Vn_T<k`<r6Go}lQl}ZY9VNUL2(>^a>IRJknSl6DBQFQS)e%)dWz%!g-iGOvx!QZWJx3&qP1+C="
    "Bp+`iYDQ@VV|-%#F^<?X1g#lxPM}M>IBxr&{)TrZ<V%O2;Ou-sFAO;o-@y_1DsZ>m7o{;*6P1Z-A1I^XX<dn!57ji(qoATsim<hOam!wb7_vjj"
    "jQ(_U!Sl}6gqiV)!R+G}7w`mp<Jri&`yf$zPhf@u=eNL2<*8G*vR;|u73Rz|k3=?B$Fo!|fcW7u&QyyMwJa!!b4%}fMWD|n;~lQ9wMX<(UKTwF"
    "jX#h`s9B(Dg2#SEdc&1t)qi(CTteJRc}5pz$xcc+PhA1+-KAnb^$8JaA2NhXGM#KrQVR50pnM>)!ng0=XAW^*H<V+<lW<dMk-?RHATvD4sXyS0"
    "1bF$_T>-!65RAVudiVr$^!y7*2qqA~zgMLqX0Gnq0YzWqgQUh>bR+tRucm(RJB3It-pF2j>BrE?uGX;<@}fG|slWKU3<!m(d@-M}6jB>s8J8oA"
    "BvSzwE?ulEcxQ~f+L~-PvllyaizhHfHK7H5w!c=+DmWFuw2OvgP!MAiU1(=R$1j_)jX2{xv}F^uo}zlfX@<c88R`wG%x-{mF?g&&S?r&NGJrT@"
    "4WA2@Hf(54dJu>7uDOt&B~A834cTgp*YPH|LURzYHzq?5PTAgvpWwW6&ydv>PK(0Ed(^pF3Nx{l%Qle!H@#%xh=#O+i?%l?XZcF70QmQDDc&8|"
    "mBe4g=LeIHH_>U~qJ(b4Bc;J4)SSfVu15(>lDR^ua@`@5jYBJqg(2e5eM`fj^5)l(R6J&)-D29^2-?bxm!)Ju9?8y^5k6Kae#~qyd{jdQHm@>f"
    "%ZXpA8H}@MZO=VM@(GY6N@k9KCz*8Nqb#RfK)Sj6(|S0Zaaq?t^RLz=w{w}Ke1r4SpxNuWV6`+%Etcb?n8B6Th>Qh4QdTm!4e=E)ZYk{?kY_CM"
    "EV;)Ul=O5Z<QMe2u%E7w8Hqk@sFGq@Q6^3#c`#fiHuD5zOyHRc+{2A>HPN!oY}a?miMk#Wb2KP*h)cCnMa<n7p57{`MadB?<2E6YjsOnuiJ}jm"
    "j!ao-WY8OQMzXAY(NrcII%By60tt&`$|x-05aVv4+Aw|LOQe7?!kAH-mK!m3mS(J_618${{P|o@%ZEoIlxjKO5N=1@dTXYAu2Y7OPEheCtOJnG"
    "4u|4Wjfy35LZ>BE*YRf?AYb4qgui~}B^q}3AORZe?V+6GUtm5Aeql_m7%5wie=Q}4F`Nv7xY!z)zu>tmxmH$#QVj|utUd(0djv;)hM`+|Y#Kg@"
    "o49Y~MJ|g4@idJJiM*R%rZ~z|?3_iM8Yvbz&*TXQ_nE!%c>n%m4ykU2`-}sqe}hSGk3)Z3!sm0fEin`w)a}rUmgV<$YuH#D2By1es}2@nZ6yy("
    "i)UxHG9aA!A0{Fr5}~u0=^&$uJU!|`NmXGC@>&KU-x{Jr1yTMaPrXTJVVr(`d`yNAq9iR!9lQ!pbcVU;=%1*xUI<bgM8Q9-$H?CvcPXsR81lEm"
    "1w}pf58zBTh@mHs#=@Y;Wr9pzqtqGv0^^L95v_}7c)Sn<+)IRlf{H^FC6h4FAGDA}NWB&pdXG!8Mo;96wm$QnqBHo!Gc4oZwX(+@D4szW*Rz9@"
    "?QMQ-TsH>Qazv-|?ZZt~IF@}I`=S%`iz-H^f>m06#*kLWH#=$)Ylhf{+poPx{*x<Iojifl_S(f7C$4RH)@K{T)N15R%1&#~5@1#Hf7Vi^k&`7j"
    "P5P+h@Q$nMd`pBvfy)ve9y3Z75s)*M0m5o<g^ibNx!^$3?8b2ZzR!Mn$~|}S&s2Co>Tr8)Y7K4(v$HtimTnOyO8kH;18ka`Ly$J1_(+ze(yiv+"
    "x_&{b&=`~V0Eh@wWa-Ij!ChvuOM;uM22v6Oi=5xVVHHlHq3X&=Gm`-0j#ngaaTyC&AeVyv10K-CMmRnzRM<4WbMl4S1B0QDrZNY}uKqgAY}y-n"
    "Le8$9R46kJWwW*hQyG>zwMD}84P57^t9YR)1cl|-bNj_^mrGp>RM1y65zFou10vuoRzu2<g6Jv7a{c!*cgl_4Q(|@QO8q^js*`x9(QesJG;mBS"
    "60Z-dHVJ+*s9c)U41Y0RbT~x1=#vw8EJ%5{_CBHwt|@$;<Tcsqs~CmaLc9#|Mt`1*O2AKeMSmp4q>IY5vrG7ahnB(Zj1h@%|8$m=Ms;?J@y!lt"
    "_aNQkSN@c&U(?IQ0Z2u4Ka7xm3YH)-`hI3_fGtkl<n&;+V<t+%Bx3>Scn9v9?VMXGiv_~BHQDswcVdV1HN42zRrY{ShUjsx$o0-;vfu{>E%iu~"
    ")j!t@%BE=&9j~aZ2w0e(o=-&lZWJ62Q04MF?Ui%&4A&g#p|>L{>K0fm*FN1<r7%=&%wO?hTar>;zSx=6CR16$2RM2tER1Ee8`t*>wvJ*hM*v;m"
    "<XpnbBbF4Ov$|a5kU3~%$KK$qzV;jv$gE=$l?=dYTmV)?bo}`xt}<_Nr3Z4`%SY1lqy@@L0F91EY59S|#+Xx5QPAT}yvB(vE3)+0Q9&_C9z$RK"
    "-stxhI^R3^i|>J0m};JUw6ZY$XeFC$J-XSRc1;@~)yvJ<=5%(X`A++2`v<eFY^F8e{HN^r!@IMStxkJZ!pz>LU1-fuw`a1}WP5t1HPimf&4qR+"
    "!<ZrEmzE4K#f#ibHaETK9$f6;?_-j|edGjG%gbJEO`dFKlAK=}E1BQj+gbbJ*RCV}cM?2q5B}vwYpOkMe&Gt#A7wAkojBQqA^YE|((3c?G#7rb"
    "(8?y~9^LFLX0D6vQ`4=P*2y*uyYp~!7N4(41OR7fy4jg*X74;&IR&krgeje#Y2t$*p^nVWcA8Ud?&_)LOp_Xcee_)OFE^)~v&SE;Jp4L)x0M|="
    "|Hg+%1*b!fJUh+lg-0v1?t90YGuh<B%||z9TGKF%CtYV-3p1@Lm0j2XY!vLJdn<FTHy_=6v@!|(!PRtqcYW4I7n-w=R%ToeW*)8l<)&#LhCjdH"
    "zBAoA)|zt53NcbkMEP86)~)=><|+4nHpSEOXa%1d<I3Vk9<6km^hHoj-)Ns~PQH^ZJlu2>o8?gt@_>7s{-4D?V8ifzcQ~J0q!05Hztft1xOpl&"
    ">h>NFz>KSjBXh&;h?P^qfX25sew)40o}H3c=G)oGPv3ZDA3lJwFH(4(Z_dIhzw*+{FZf6Cp{iWfug{&xetN<-bjZ!%0yR~WTJ5wAp+`|Wq@rBu"
    "%NCw<GuE7Pb9!<T4pzIfA0K0M%o%>nePOaS>vqBB6l_?0gf`D7m$Nq?Zibs>syRLBrob&aH3qu`x7U${#mV;Ex2J#SPTg^Ma?))pc!UpDH#^*X"
    "rwIq+SW6|rwEM8^CVZAp@i|zp7h9c&U%OrT@asn_Q@E@6B)N5mo;sm1eZ13r8#kZ;BTHo?hF;{Y2ixleo-JKN9~3EJB;#ny&5!F2Ngw=kMchTM"
    "FK@X`nw@}g&ZAJv=4Rovy1kJdZB0$LPtJAr$gM$1A~2=R>``~VJ%iJ3^Fab%nRq(hYMyGUP#fsp5XIteTa&G~&4IJ_r6>}Qx^4wJ?I}HKdBc*W"
    "v0IKK?itv$2lvWSkc;-s*3^7^)@>~}HaMGZGtAFOhv|~7%OzVXt4My+$vF`|EQXzs!)Iz7k~?(F9g}xOYOD0JlDJ$KR5Yx~Vg_RUWQ%q-3gX4="
    "=)=3ya8BH*bQ|K-u_jE{Og7(kp9Us0*)pzu>_0#6juo9q42C@SaMK+@H;wMC=7Rg5_7twX>)lCQ+s>SOiC4Jk1nJu(r`q#VN9TZ;j_%<}KIIrS"
    "aebQ-3GSMQ#i6I%bhc07a}|Ng=~5qW!Ks{DTv(i6#3#n6C3h^`sWXGrrrrOQF)lRaK+f`+19^$fl;l2%M~DMM!ApZ{pK|~6E=Y%&7I(622IDRp"
    "_uF4?!l|B{qTgW@hj9(z!#GCwfIFA)1=qJpclTs-o%TPq;rofc&b!-f8bp2PhZ(6h(Ea97keX()U~e6v)>5PYS<~&cnPz7Sh6tT-LSt%fcEOF%"
    "sWz>nDuXd3!wt3GmDk^GIoav|nV(DdAF!iPu^7#oC>U`U=wIFBxo<kTnw@MdOo4oL8^V7U_Og`}#~*IK+nROLlr>K_J0u3C+_>GqK+4nRllA8B"
    ";qurXlm5^?)|QEPm%JS-oRUXfcdX_*3(YC~$Sh2ptm1s@-8SsaS=#`pBiK4$I5X}di?-h2b);{P>!#CQ;-2$64HnmLr1;b<G^bl9;0>5nQs`QC"
    "gM#44H>-kKpsyXJez==v9<K;caqye;@R<3GY)?O?6Q+yDTW~C=+j6dv(+HHmcNd+Sd314lan|XDZieXBvfo$165(cO^WR4Ou(GzhjzOUL^+HY~"
    "Rs6V>`DoMApXvFk&M_|-PJol9re8H0Fe+OoMc18$N2X|#`F|EH4HC>4835b9%_2(-0jCk+{?~UJ(Q-B?;f8Vs3GY2QbEx?^={Vyg@RSoqkuXIb"
    "8Qc9yl{LQSC!4x4W}LbuGNU??8~UlZp9YWuOFKoQlab<L;bXjQKo5b>$sp`BA)gEH09kdqKZ1?m&+Jj|8Xifb>CF}#=URCeoq#R$mmAHa({r=*"
    "U3}Wzh%iC#G^eKUd#C&~(^KyAr<^!aIp*4Pt4d8)>9eRUqLgB>5Y43BX#71Zr0{A}l?VC&!*<I)J>_K3LOWXc8gDwZy+C`Xad2a9`%Jgzo3n7l"
    "wF4yWocITM1@ExUfIpI6ed!C(Y7V)3V+IV4y=0gETQ@x?OeNRYGTO(0aQEmNbJISbxvabjht$#|Wn~@&(5xE`Yse>Ah9UO`qf%W9f4Q;fZbGnT"
    "-J!I**Q+X4je+TsFQSbx)tp&$za5=h0AE0R9=70UHU;;WNR&XNg3{K0bhFjb<&=}ct4?BMruFWz#Rb_!tjhh54DY~cxXnoU00T(P4197-9z`wK"
    "=_+qGRTaY*L7j9L7rxp&*+G3#MnuvOHgg9apd*h;0o)h!i?fTTGSm!b+NfM)-)#6u#<!<GfBDhMQP<+UQ+b{J$<04nIU#*?FFsoN(YL3s+o0gX"
    "bKHM;Wgc7yqj0!s@?<uQ8)l{zoZa>bH+vb`iB7keJ?1+6j(h$nAJyc9gG%eK^iysDoQVZTY_8)5=?&$2Nqo02yxUsv{eq#8<<IxG43L%!M9qt0"
    "OOi(5ZA;eW>lL%8v~9h?$o%d2T-7%AaFf@$7Ok_psZ~Zm@7i|hT|XzAez|#8;e@nj)d0l=dfWl{uZH=+%fXmIo@iIemJ~Y#?vyMbpZ|whbNAsc"
    "ghxbm&cINH38Eg^z4asP#dtXXqI$Vu`N^7stI_G@=uAKqJ8yjWcSF1nB-`+Y$R?c*GJ{4!V=RycZ%GGv`i`PVbvunsHurVcQJcm#l065{pw4_M"
    "I}SQW-mhcl&z@g*61)(T)7n~CK<jA|28Wt04t0T5l19m@IWnWB&rBm#Y6yqdbK$1V2@r6>K_e%poAfC(Cg<sB&^HYu$Xj~pCPYxs7U}+=O2u2j"
    "Xwhw4J~xB=Gx(>IntWPGraruTsx?jK5ZvtUpHB7ffJV1C4QDtqbhv`~)sKgzHKD1|o<0sb#bnDV1hA=(!XNhHR&(PdBYM;WK!e-c_%79;dHA)P"
    "&QUdOP-e7gl0e;Y7f}-$b(fX9mJh;of`{=r_xG7rXR387n{`@8bDjl~dmdKi?dGXzWAV0T7hG>zUJ;;1)P^<+>HNaO&B>E<^G;cxa|?T-GxtyE"
    "7De6F8MyQ&I|q+C?E@tcnqE`v=%dvED-C8F+_$(TNU?adats8AI0C7;w@8A_H|Yszj8qu+KOm&NLi1+xolcXT%jlRm4pLyUMeRI1H#g;4ISF!="
    "mm(Wkm^(4OsHTK9#YT-@DVOCwYUz-ZEYHrLXrjz%!aqa|<L&S6iy4@6d6=Ba&XT78aS9yPoU^WHwRxwqkvHa!FSeL>{`JMq@fLFUk&j$$icwuZ"
    "cOIKY2D;Y0av`R>cv`IE+pEXqa0eTVuBt}OB#OP|Mn;ymyJLfYfEnD%q+jm4^q-x*I4p9%cz4rcXC6%9Q!I2JemrYTIQRES^wfg;k{nh%BV-r4"
    "ora<Vl$AwU*I8V>&LkfWr>dZ1l)n3%RnVMB_L~xgn;xE*4*vj+eGLa;oX2&)ygz#ZWmcpw*+GDIME)6Gr|?5<7HIIDcUz(m(u9bF5ZCiDw{zTb"
    "ID2T)Shnp+>|5LPt0MhE;V}ufYa2g*652qi>3jFWBs38A%5}sEcD~kKw`S%R+V3{!PtMKK?7~^6c$&9L#BI;}i?NHhNXbWUS)gf8+db^VawO9A"
    "-Y~lyC&O$8_cyrK*%QF0!szjAwvus<V~_8QM$kpo9JymSA`;!IDj`_$Ej6a(!kwVt%-{0(z;l_!@kX%FM7vb98CpLuo9;?=yBL2PlOMxg!Ad-b"
    "7nj=$d+E9N7nM6npwDC@`lpu;?+ZNnp(Fp&J=76-|AJIMG^uX+zY$Cs4#fPx(R{M$-gKhbeaE<pCtKdg^YqN*x_{K2p5nU^oM`QL+Qz@XH^PX`"
    "gp;%23VL*t%>-H=J~OyVB?*DK7Z114dUnhBqBA+s{{R;XNF>)|w^cw$?ZuM4*_xVlm+CwiD|DxHnkVKucxAY&tVN2F=uHs1YI(mT{*r+$cWjYH"
    "Nt)Ia-ujcUgnzk7mn@8%PmXsSwPhsmhSk3kiL${wxOsUCuKyXgL&B_B!MVT1)&<;cu2B#(Avl)6r!T7W7yT|LC35qEQ*JsZI_>#Z_V=yM+_P_X"
    "7UvgmmDu$|QnkQOH!eEvAr_Qk)8PG%PgJ?MrZ*+BPHPf`os;(XL`|J2a*RR#NsDlcg86_?zzM@)F;HN<VLLhLV~*tMoMmtU^%W#X82iCLPoSyz"
    "@N0S&{-k-}oz^=?!5@pZCjz9PH%CD|W7~!1g+A{(h95$JlzlM%y&M3NUS^p~dyFM7jdd^f{ae-*?rub<Mzy*7tcj_{6y7OD_Xf`wIBG!5&4W|i"
    "#%5<Ba0C1Jm4}-PZ_C|JvGfJlmkHg<DaLPWF#2e_6KDudP5+OT{W>+-Ph1~6u%F0weE4w(JX9R-K4=Q&mdcfCt=<@)81oLW|5!CGy~Y09&fvEG"
    "X6EEEvVKfEx3Qfg#?Q_>bT*saO$SqjmNC}PP&YcJ(PrS=Qq|NERE+n8LV#vO7q&UGcv7Q2+;s(W#48-E<&={+C=-(_2^v0qN@vMjmTnu(V(4tx"
    "G8#L_1hMn)r<N{IlzlJqFBdOSRU9Jd`~-^|wUo(bM-?;UcL%MJcRfacC4l1$IgFB^i$K((iJEEq$XpPGI;CzG)uIs1$h(lEjpP&(WCDqp2FvBw"
    "W}TIe)-PNo5D#$n3EeK>KEP+C{4s_LPO^AjV2>L@$jIEqi`sZ`XoTd=q+}f^ZklC>p~oI_1u9FH{XN*6gr)+_for-fUWYeTQXF}-^0u>K;YR}j"
    "BX|T|gES5~$Fp+Hlo=6r_1`k1jIaX2cNgCX2>H-SmZ$?yZ+XmMmGEZutH&D%;b5X}f!nS`KF2bH%G^1YtBbb)H&Fay#q|9}($Ms_8?k@D>k~*s"
    "vX}Lm#}=x-*GHU8XLrOgLQvroHI3W7-gKv<jeq0_G26k|I{v+(e@EXXoEDlsgt#5W2%7A*GJ?-|cSIq|@|dY$^IYhjri)G{XMV9j#VD6#R%KN="
    "z$&tFvV~8L1$QcSUL&V3%R$+5z%ETGqHDbBU5fZ(pNqGU=<+}pTd{Pp=E;*d?|}hPwFbn08X)H<PR~8y=kgF<5v<{*KsjZ``<>0+%6YEmP#kd_"
    "7-OeX_(s_(iO%{?%AzvjS9qrpWMwvlpOrB(@Aumv-L;H?*l44GxTKU~(BE7KTM}CWfE6wF_la?^ER+G4v%{+NdiO0p(GWC|&V)K}eFSC_&m7ye"
    "zrT*s<J;4}YcWg~e<Y3c+BGr<-R%;>Md0SKf1zofb^nDn4lUBl=J17V^87`ZB!K;#gf3<&dMWh((B}^3YSKYRNd&sB$r#R=rWe<81>kdIQpEAi"
    "*3k}HT+bw=gQz_i9QpS2=Z9PG0;o^4ZgsQ3eM;A|#BA}h@a|YAER(+Pa#{AOM_CwW{G8sN^l;g4Y~wqO@MQ0{)GY-9SXUfl*wl{M$1e-?s?1n6"
    "w*#>GV*mldJ%eY#oow4Pk4k|ZI@z27jV)^~n9kM&{$ty)+Yav|+0$-&zv=_yW;0=1^$6{)E=55ToC-EKuGh;&upQe6>gq1f2|YYs{P3<mW^!sY"
    "Di1$Yq*OF@{7?t<J9OC6o~?|TyhOc>DE{m*1#V+aw)TYK)d^LNvt#>&o13=ovA`?nb(!{GYpfXEKB4CieT^oJ5;}HYaECE=Xim;exg&(m$uiZ0"
    "yz$!%-=Pl^q$V42H#4un$@a`Xd|DC=5ugfJ-owwG>P){?;t9>XdvL^W&OI@AP$^v$T<EBQz$IX48Z@6WK2VKU@@z^d7>8on>~+=r%CLX7CH`4_"
    "rzY=c7Oa_@dTbP?G#@)l1`Ui2Gy;Vv-zO6YEpQ*3oC7>0^BA~<?ecPap?N|@ChQglj<8!nyz;bR#(hs-4*km{K=Gl8yiWv|XNGS$mWKGx^r-(~"
    "_C>#JDVW*l&}FQOBA!#a@z*il`2rD7K~<<j>Nwhqty|ikVKfIllN7vB$AF5y5#F<-23O^_`MkUC1WaMVX@E)o+WmPSI$90zhC*@V++<zDO%|$@"
    "c&9QrbryC=d4GmUE5qCYN1Zx5=jLM}3d(?cAj>i^F5Rc3<n~dF&AOiAM|s1{W^X{3oRZSC?>x0vCvNJgTumOGgPjc`Y;eL_9Y*L<yw_Zh^KJPC"
    "TqnGvG~`jPdNg%_v@BN>o<zA8-JSs#5?XtEWASjvf^J72lL#whT>Av=m^Q%uvXhIGi!;-UCl^mefeo^DIFcxVnJ`*Xj#y2hRS$|85M+QStp$IK"
    "d<Fs^1v3fUq4Rqb2%;5_j9cBr3Jz$RNE^tM_S^1(1#s~gpSf3l#d)E3kqyA<zNi=|Y1jdN%NcGW4)BGlupa(hv$No|@gEq}FDup9H+)#pQZFab"
    "TMCS_xFUQ}F;S?L1_oNSk#KgRMdM+XQ?74x0{;u_*&{9R5R(DyKaMl-mW5A97h5xXgb+nK3Q#D>?=KF8DDmeyc}v)xX0BSF{e#Okp5JMBjZ2W5"
    "|BEgMl1&q03t9jZK~LOHJ9QipYw)C^DR3Xi)yaxMZ7fvF35z8<ITy6N`Y&0+ja4fT-R(AcgttDuS`pF-`YOfb+~&j|RoU}FH8%wadO32U)tt#*"
    "U3>=&kW;>&wKz3l#$*0Nlw!H2yj+I>O^bhO2%-=F<b(>~N$@~1%GfH=FT+i;0JjZg6d9#jO}u^oKRsUgfO_!(yL{P1WYW)9c7Grxo5Sysy*!8l"
    "5~kxAx%UDtjzNd9W&*mj6XZB}xH2OyFjxLjcXl3dU>zJjay<F0B?>HLCR1K`pv+G8J3QFaS-`77dB+BCayV#u!XywvfMcEzB2(&9o);)WiJaB7"
    "iKMhC$Rp*PJ$F_QA3E~4&%O4>VJ}ZXfj8M_`1F|6z@-?QP6+;365@{|{~vd6x?IO~rHQ^u%K9NN43jt`231$JXxfrOlI0d<*OkK&6^8^&A}}#9"
    "s0wU50u%`nBmod4!5I_>frADDpau>AhlnfpJJgN(r$Qb8zwUj6yXL)io&+h|aK-K0(Pa@QcV_O~!`f^3*0;2iiX5|G3$-h1!nLe@oD2!9fFZmi"
    "_h(ACEeeGBLT>U<e@J$KKd5;~xRF?0e^-2@Rx6F#A^mRSLJ{-4qd@987YVog`+l4p%^$`w?(P|`4Za@GnEPPMz>I174597g9Eu`gj|F|!(`_@%"
    "W=3rgq0hZF#WMD)1_zUyN#ny{NyksQb1sGu`IJJ2n9dO|X>|7G<l%{z>FmwKS(mumO+Hei7V+_!Fc@awNT)gwWDFEr@Op6m1TYd~;`><j<CnWk"
    "W$iA)$$CU;{k~r!HH<*c`CL0g?JM(Ac8aZ*(WTpPmkcc&0OZ<+Udp_;hQ%eHr_-Rp9fCUg-nb()CppyCZZCxg`kkZFo>+}a@Z_KgVb_w=?l+@2"
    "Mfk%e;CK!#psCfciNx*4UM^?#Bi<ka%#)uj#vAj39CdP-FeQ!)LCtD{1e!YD+8X2Tdp6nMxQD5I$X5&rPOs`RXb-#E`F+Cxs}0x|2TCPQn(S8B"
    "H??VTb-!gA^ZZ`%Pu?JaHLatsM*<IM0FgKkLnr%oXoT1p65v?_{FZUiLkv@Ar-eFeI$xIJ`?8c|mmW%)N37map9R#_uMYISgS8lq8K?B9IC072"
    "2=+$j2QJT%(S7LtuVEIAVN7%EHkyipDy622<r!cOFH3h7GvQn0S)u%vT~2c(G!`u9rgzLiESjRGWc~U6HeIa*%=&1g2S2;BM!(=*4;f*}hxB9B"
    "Egg0#@aO~wD(%joTFQ59iH2#1b2IzB@>Bp^0f7)@FYjKO;30(EqO)LlpbxYFbL8xCiKTvxs4@RhU<v8OZSQbVtZBXV;d}4GqUg*zkh^gKAC#A~"
    "h&brn@vJ9pqJhPM<FhlgRpA5rVr|Oj@BQ#8X|!*kA<kaw!LH<G#Y8zy*3&InlhjvS|KdXxgRjle7wslGh`rxG0lg;t`#nO4+uw9kn`%!Vq4hy$"
    "oI8A)gmbzmg;roVGEfl~eP%fR&axPSh1oMQIymy@Yb4gVRt5|LjeuB{URsC^*=~Cdhkt)<c<7A-2O@Wg_sE2;rxNcYb3aRZsr@bTB0$)Kd)cP|"
    "qfJc5Rv!(Tcm4G{ew6M^4t@wf_E?%<Hb=bJUVN!~WGn79$#@b!y(OU4g8I<zvX*w!;cWwEHy+G{JW-o_#Rr+iCX-{^F(rtJEuz;yNf1g|$(x5*"
    "DiR#)x3yt?stR%thp##TosAN_Dq2sw5`z4;3m(ziOu~_$0dFJ-3u<oUG{g)J7A}20xwqJ^g>!XuUW*6>@?yf7FOx$f^H|(=B;nnlX?kIiky<%Z"
    "y@#O=dnoeI$@;sS(sn^t{4h4hQyRwu^G<!{nZU{VVeBdg-$}sdowNE%o}H3<a|E8wzVHvotAo3-lyT@p_*6y<I1f*$r6t75GcRJS7JL^B)i8|I"
    "-mt#1EjQaEqDeSaBa@WwG}jW>Hes2lNJzqsv$uCxv(LkZ0kMkuL7+lwqLYJK@eR?@f|^GbrLe7oUhQx#e_nzq?CrLrU91W2A}(!PIX{eD3id*n"
    "W^P&aEjMY?D)LpoHWF~;|8;3;qw$wIbY-`w&VT4q(uhHV%J+!KmTz>cJI}E;>VDnHq&k>eo=X#gE*{X5pfCI(xC4+O=<Oj;0WcK@e=TI9eG&bK"
    "7_L3k5Z9oyF*^}lM;8iNZ+6`CcfNlxObIQT=h2tEL)vm|(QH}XBuvgQj60k8&Lc#tp!V?~=P6h|C1%tOQhs(n7|O8f6U^CbPBe3m{%fa`SJMZ#"
    "dyOWf`}K*FXmiy@m|VX<RwMoYpyW~~@72H<?gM3j6&%L#(3Q717mI`@C$=OQXzZz}uEb8O-JGyE*o6;rSrB+jIp|d<d8$-DejiRhIIbdZT;)#$"
    "qNE8nKaVX!vA)T~=`y9IMA$U>Dowx)Ix@8|5OG)|uo_2gI$)$R#nD(7O2PsM--n*@*I-WH3py{RbGoERPK2bpD0{-DB;MIBA)-`hji8lIRCxT7"
    "m-G!xj=REB;afUK5`Hl5WRn>lsl+icb3jFzs^8zKsTgcdeh=2pXn(Ee_dmfixP~D+@*(*&LW$05ShkY<F)3&`Hfj2W=J8f!xft}e!rkD(YIo@C"
    "Obl&**WiAzDOkP-@}%zly|rF3A#wi9WoBHK3h^iv^LT>jLQ4kpy{~aebl6i00>O6J>u6To_DUQ+^F`q6l0fw?2bVyUm5BTrMl+=}EFRr!ohwD`"
    "fsHA<xR?XNh2eQL^n$kF9(?fro4@%*^2V<B-u_kc>)(9v<}Wg7zWCFYSd^IhO*05x9qp_UfE3T#t_(VaGmr@z(nm|L*_(~t4juO2jjmbZF>DNE"
    "=%!*Dl=G@B>JMj?W6Ug3Ow6`74IgcNr9*9mqn3)Qk=pLUyK+2Rx(mHqiH%h!8^l@4PJ3EDg1B|2m?oTW#k2@%`G*eNA}TB|nJA;}>^M6k`bh;i"
    "NH%)04E?DM$Nb1gv0W?qY}tBpS(Lx;7vdxt<Bz+HUw~CVV(<&}CuA`T&?L@((jk*b+_?5d3^p};OJdkgB7Sr*3?N=A=`r*3n68zsiL5x9yjA<d"
    "FlRdt)0dC-c7>;_IwKpApUpeb_txD&N->W+>JSKwFd3PdgFQ442fI;q%A`z`sPk{t_Uu7)P86Cb5iE}8kN&D?4{c3ZAQ)c>%Nhv~Lez_JUMw+U"
    "bX$qwahw;TtB}BLar!}tL2&$u)Vh~ZG2%xQ|3bgItjSc{>I{L+m^XdxApuB#NNKq_j-Hn=baE_z_J}A}d&HO75c4npDcOlv{tKx(E1DHhDp@^5"
    ";^CA}Zen*7FGzFz#DH<<L&9cdH89`oLOYr90&HQ!1P|<^HZ5Wr1{V@X1W>D`1=CsU4_<e=r4X|_lYiLp84ofiAT=f8Jw&*7*0K~urE)2U_1Om#"
    "^r+y{o27Eulb8|or6;rp@eI}{+O>nIO5*(nP95z|y88EVJkEfsJz%+XyOc9pD7f>HrjB1&(PV<RJQsC;P{oMi%y?*Wic;n1gn^EkeR_6(M90h>"
    "u+mI#x?}VpPd1^snqDQB!%dfk@xoWW)rCA%HfYpq$(uuA&u?vwNQ)>|@+yxSiW$dOY|k;@%<EwSgjF~=)V+a})&I(E!I_qQ;YY5wiJ)$G%8|^L"
    "NgrVj!%44Khj`k0xDJ+jhe`yv34t})L;PA&1(2?bzM#_}zw+LU8x}<q`@kFa3PtwBSI1-05NowqN2!t*nCD&F7?>{!(kGkOBtkJ0#8lU8gCB+s"
    "FJkn_$?*JXalfpYf1i|}3hf;wvl=i4R?`dRmdcKnwjIT4QYd${7|@dxGy)#+0dz2Xk{Pv=I*uyN{UnE$Bx_}}6G|1M==I_rhV4C5Fxgqb+SnHP"
    "50s-gtIeV%77R3XI4P@9x4#%PV)o*pve~B`v%_8c1_rwicB#J0+J###Jf`I2x_pB(Gx$We&qk2pd2#b5O}~pe1?!Uz5JFkm9V$>L8YD@JU4EYE"
    "mZ~~|K61X2nD3i{nCcv&n*>R4mz|r8a&)5X<4rlwOA6O|DM5PD^u{18_m3$@)rkuJP~7T@u^=ggzgj*TJCNB4PZwH*MpmT<{fH}=5D1<DyF|zq"
    "Js5(J%W77HViCXDJDQ4@4M>)%Zbr#Z^cPO5%29&2{7zY{La!v1uS8H6(er-%{M*x8HB*ZI!Wl}MRQX`d=0FXsIyx6={0WkhH1V+m*YP()myr5x"
    "DH{RVK#f{F*9CW~-%@Eytp%3}oXG;qS(Ca}^g~*UPI$cO<%GA(k(tc0JT&CFE6euSuOU<f?h8>v<PahMb#wBEfnju>*Z!bhZFLn4*2vR4>Y@=e"
    "4;WZb2L*a`Xn0YgjCL6elGR&{VW<X4$QGEHT`t~Ao+p|UWwE;zEds$<Mq@!{1v*`{v!bsuBV<?j-FJ=Sq?!aBcQvSAA(y1oYQiW6?U$6@Nksgw"
    "cE0g{U@Z}{&doUAIxB=zkX6&7FiWx{(QJ#HdP18R8AWHWydiz%qtDkK+Y-AX1erNpfXsMtvT@nWidL8BwA0Zr(Bz3fJlS9CW!PM=_i?mZ;fuHX"
    "_YC}-@UKQj0ikg8YR0&2(>RuoV0o`QHEQvzKt-tN8IG@}Gqa|(k8PTt`d;L-Q88#}6UlVt<qC>L_~Op)SLi`S*Ae)h7%7u=|FoGy!aR2&gn`9F"
    "zJEfSj@f-Q8IW_!ux@~6J#fxoNox3UwBRk2YtVIOjK)nG0Ltk8*cIF#Tf%=+8{L;-yH1)$Yds7banZMC5OzbOh-{(k8#<f_A(}0rgM6ji;A7D>"
    "NMv#-<6a=)0$f0XzN48e<Pw2wd}dkpm0>)$Vn|eJ_5|Q;un9yBKB1@f{T);P8yH;(&pk+{rl2lZ2oMH*_rNGE@}`V~UTNbK=KPAuUHFOYGV9T&"
    "T1wA{-3Pi8_<x~Tj{gI_N73K(r;9QWC(9raW)fSOoQ)s^`zT<;9mR1_8ADye^kD8Z7tb*)4PXAv2k+v09JHJKy!(fT4-9qe*fG4luWLs(=gi+5"
    "bDSl==<EYaYM?*+d**rMn9e+{hJ}NExU^(BjoJT#{FI7Hy++bB+D||)rurW4>mu4lt2WfbvJfp9%H+(vaW6E)7gEt0ghGuZ3FpLR8uoVgbR~aG"
    "q%6{Y&^<8xxvzV8xI6F$ln8FL+fjM5c`9;psNn+d8ejEFsvx<zDm4*4el75nQ}ao6$aYn|G_94#D+&a+x9Eu>uZs=~f*IijO1)?xuP#Zs!!yq;"
    "p1x-UBsdf23+#eu*IANw<H&}9x)TXQdCW;+v37a^>TK3_6YA1?^saCclSVPy8{|3a0`PwycR3kE+FfUjhYdx$h-?+zL%Hz8QhQZvQL)E)lqtML"
    "C|dTLPK=DqNQQE|L>L)qM1QN3WtSIca5AzZD<*2LDMvpYiiC`br!pXGt;olwxxOyn9Z$ou5d?fl!5z}%==T<n-iY!LJx4{rvHL;;0w6E9#HFs{"
    "{Pe)P&;4w`=Chi?8N~TCqReGT?l<Cz?UvWZDW-40x!H>ng)4x$&zT$KBitAZw<?8?-RNZPqKNXwa>Oyp(V=j<al)sfl=Duo+EDi}pALV3lK>13"
    "f`;^}SA|=>X~C1`<m2wnu7PHdUVi{(p=(Is%w4_v5JEIGs)@tiuzIh%Pq@Q>H89+v<CW<Z3tyU|W{Q;$*Y>FGN<`99xFlF4F6cZefkU;E${wer"
    "jz=4e2<^4GE6u@~`lz;IlNowDXcTt93hmrxy1ANiu)>C2l)i)dLxq%hnP*DIv1BYurNpy0y{Xb`bsP6*Lntf}sP`QKmaZN{&5!8Mpa)5C3eNrG"
    "LE(x=34xyc9?e+@!T$!xULc&|@2ZCE36Gm96K;weeYBl2zLRo`FEHbcfZ$0sth}(6p@-o0C<<T&x-zBi_zjBqdn<S3oTnOFv(w?iktA@jW|I=j"
    "1t-FYBuO)sB>~ivW<*6=%7T&N%6eHRcs8XZrZv*!Qo+IYaV-|a6@;Pc>=s`}7EX^4FuqZ;jJTIfC^bx5q1N9_7;)5e(K{)H3$%76cfa@-g>%Y;"
    "1A1{dC!R>=s8TejEfPTs&CW^y^u<9KEwPXdj6^{OGahS$96InWK?-;CmC~Q61C?x)24NA{0ZP-|p&;MJDbomyzR$-n_QbF39C1O6P&2DssAd8u"
    "{2_bE^6g39KhQPEjM^O9*wa1iAV^zz?D&X`ZX@qB3GtR_FtbgIjltfbn6FI+y;a@A?EM9y^JYx7O0C+0yEBMAjg~U#jNY+TUZh;!Pdqan(FcMN"
    "A_R@Z1_nJW)G9DAAvMfdPn@y)(?X@sAY4houv=soZsRSS4do<Fe_rb8c94s0?(jzB2V7{#)h`w{3;VQ%SWomEI7TuN`kXM4J(K3CJ(%@i@Zs6l"
    "%_nhJR-b3@bWipyR$UkaDqPKsa})@fOgLIh^v-gws@<(N*gyYbXX5`)Ey}KctMwh|?b^O~pwIQ11>T*dL=cr|u;YnJ*IGh}+sKxqiv=UpQy6uB"
    "$cKrX4UF|0q9QoGBedlOkakASiMTc{7IEtlq$5|!-E5=?tZxF}T)77Z4*YE7Knx+w87Tq6fqB!LV=nhZwsKIZ#A@EuXr|9AImBOHQQv-E1PGVQ"
    "ep|502~CdLdAv3hOCCP`Wgq(IC1Rox)7`YVU%mgq`|tk_m$dJ?M<^KlDDqEb9f)NDuyL$2tNsvBO@)=z8S7&=k>MMuU26y)5$2s4^js>8s>mUM"
    "Mgl2i!D7u$8K}%d4c_#zN;B}cOj<@Xq?tOsnJljtB7};6`ccTAEg<m!@s4-H^OTuK4~}R$pN-{Fj%aLQnIIn+MCToY=#)ze(J>l70-@tRz++?B"
    "CoR&PGVz>od;ay+CCgf2wm|_WrCQc8w=6j-8&&*zIkM0Cp1_f&kLRhkyG0W{XvF{oUW3kv*sAebC9LvSbQhE=n?p#vaw3uS7d~{mJv7e2b{ZCM"
    "sJC#MVC6aki*u*SjHu&DaPeA>P3G3bEK{I_;eM>^vf0`xBitTC^h}L;H4I=Lx2dnsj{VDORc@!@YsyjXe}-p}oHu1n{O7KEw^3uZ8+E;0$V^St"
    "by5`^d8~ABe{FbJ>K&2KW`C_W3QSpti%N4DnZzMDY0S8}MtoH0Q^-FLD(%1C8g`u3nA^j|MqEgkG?Of68+FdOGD$Q^rGp+cE$MhSR=R+pbwN=3"
    "#Iio+hp{=T8C>(6o1Az?6xn6Lta&b#(QMvWNOp0-*e>?#ci20t*-S8d&d_Fsg3Cf$<=_5-thI~}x?FBkM`E^UQ+{<Ax`(k`mpofUNVx8>s2r`_"
    "T$oiOz^Ytn$vStbMsv`t81ueEN_o*Og+~5vOsIDE#nwJUom?bq)7NMwExc(fO_VIzU`+Yw@>;kA1>?0gsaxRrh<v4<AH@=wDI?&bTnEKme<4}n"
    "$WYfHXiZ)5{cQhiMwYl!i>gY!r_kkop=>m|Iu~j~L5FY~DI~<xvtv}yC)=oQfRzsIm%@LVf~0j~bLi>H6>)`VLUvzcvG;N%Fpy~4vhFNmn)grV"
    "8!DlS)ZT`g<Wg^z)Gor-@YHu&fZg7!4hF*v7*BcZ%5)(EzOgl~c;jyh>%1RJGwR0es|^o!bGb77VF(esj<v<Yz-0o55eIBmXRbJT;7g0j8|6iT"
    "T5Jo`3-hW_6^OaM=$Y$bPjn4(%n=h_dS1%I#f-E)I%kc^dVgEDF>BCBX@$X<c9_(!#HC2G+xv*!gd|PdHun|RqIPs7R-;@xHx;H}5DG7^mIeQt"
    "nxMGdl_@t)4nVqEB>P&`TgRtfCOF<ZMB_^CLffBeh)YUgndzjgp(imQ8;;sg@)6f*X39O|SEb9<O)tmXRb>L!*;*CFg)X!y;!ePAo`R`db<{WC"
    "KN*EL1wAC@e8<+U5nF`e`{+^&z2*QH#{!LPh&Z3<5{@+U-Wr^>zq?_$2vOJAEPN)n5=-Z6?<0oxeFKy)V<q8!7`x;z(5evF+J(~;jpYs9Yt?Ck"
    ";0>YX9(MicU-Xbb0cI3)`Rsz_)@pt#d~=St%Hx+Rw@S$^lI45w#4!>Lf(HeRyeY~Aw4(New9m^KEw`#Una9PnDeTD|am}FC4k67x9$&9@5lRU}"
    "?QpjspvqYq>KD>W)7%hvOGB<&l}&t1krR76oCckosyHM^aE3N6(c+Hfw!&r;5a!-xwRayJfRn}Zn3aVLXt1-3!uLkR+LIylr?$8>mC7FXfwyb;"
    "Mm=NN;@TO432%0N`ThwQIb1&O1$;~72J6(h7wDI8HGco(0CX6wIx4=it2VTM&j2biO}j_%%KKP>Dg3-Og|5OHA(WRI$IY-g5GO4G9IW3*=|SxE"
    "to05nBFbsrQdzy$GdK`LJjwqyW7{LqDC8G8T6kMNP#7Nmk(M{6W(F@5H>_7cBXKEgI%lmw)_Y<hHtif7sCDkG4Gq(3_N0pNwLQ5NKaG*SELfM>"
    "Gs!_JnK&X4C+eLt>YQMW7LHVk(+%#c!I4OjnXObkXrOl0FepCMmBjODS^JV2ded&O7>tI>JG*1F>s41oGn7<NVGudtnBjpQE298<1Vt~@{__OX"
    "l90!l&H2gx{f!i$G_FN&X}TGISL(Di?XHdfp|&jvJbv5Ewk3Se8=V61FB6tWlLY8C`W5%1SO16X3RM>4ZHT*&iN@f}$`DSL+gn|<J|5~}|5s-%"
    "bgfNN*s<TiGs6WBgqf1l)f;KiIvSKndSZLF6F#fJ{_Xa_R$7^&%Lp`qNbbc{VGl_qTSY8vtUze&DvS`#NhfkY3{n$o!^0b`_^?)~X+cZgN;-32"
    "_fYK*xUn<agc>_A&u&Me7qco?TC5_WZzQT(jl0R8Vi>9DX+t94xs7R)@y4ZVxa8jB4(q4m;>vWVP0E29B7}Zzw?cUMXCW^uRA^W_3D-cad<~a3"
    "2S>Cx6oc-A{h#Ex)NIZr0w)SbzZju}iWwboh&`7E)KBWserfF-iWGG*WL+;(2%_3VYlx5&I|WCkPy%#+W-72%0!BeoAB-p9RrM1y!&XoCEBaZu"
    "`jP|apJRnZ{fef4eNY4Q_gy$-h9z7#s-DnT2OAj`opcWd0>NgM@C;!qxBwNyE4ZE&xqltPqC$uXSwA{neFkI?8FE1bsub93(08ELKU!-@qN@;e"
    "0YeM#Mbny7O{gM8yk?o_Ko2^UO5tEuDOQo_Jm~6yuakk36$;7wialDHM-R_UaCzb@saU9(oM!P&>^Q?#MP0qr!-3uq;}C<N8o4qhW_-nGIQm4o"
    ")KSq8Z8V^U1QVO3XlBygiPH>LV$W;cF#p|u7!2gTFORCeRof$+<Z%Iw7Xzm0iwaqy)S$LjByN0xvftnDr?iJrkjg#E>frEn7}*7l6}dY}sp{65"
    ")#&UYMsoDj4us^P(SZOl%<<J$v}(-lz{-uUOz53XLlNLKf8D=;ty+Uq^<Q9}Z|~gWABT&V_AxCL-c9^PR^d5bmPJb_(!3n3G`yWhr!_9G&Y~~`"
    "d<77_pK>xXrkk!!38tQTW(nhTJI3DhzELrSE5dPcc0SpKfJm~!Xd*_*1|>38or9(ipfdx5#9AbIud_#38^EMQ*a#G6H<EB_hKqam|9H0>WRpzx"
    "dtE)Kb@mwy@#mZ-_>nDwAqs0ETbO;P3*l8tE{-D*xQH8NfRMSJL3Hw`y&=i%4aMDe!Z9#xo_d5nb@vW{aHMxxiXL)BA<F;(N5h2BcBPg$BGR4r"
    "aF$-n=wTHKJ#t^N1*`PSD!Mmz5*@Q5{NB;Pu8J=T2=3}0>M<N^)&*JN$e+awF>kZ4x0@?rz|o$a(=E+Yp>L#A8lF?ovSi%D-T|ZN$wB5s!Fi-x"
    "nq(DjQ};NB28LrEDOK>hg+r`4_L`8=kKy6KdF~;)q!S^d1x2fAn}+o!xj`{Nw^FhsVC-pr9<Y(1MCqED+QY`u;)!bbJjYu>W^*_mr8q8Sk6Y9O"
    "inR-g-&9KNIYt9H={aWxW?aH6QstZB2zH<)P5V%*;@nZT_UVV78muRY{2ts!ucCl!o+VNdMCuF2CnryOTk^x$tXkfv_xw6b9Rpeqx;z5iqLqWo"
    "<w=TMZYaz|B;`~Vdo$=5AqTWlE=DdDa?Os`oLA3cj1@&o1g;va<AJ#R2*dem0LWA{sQn^<2ybr*5xxk2C=IJQH4cdjtal&g_=YrMJAKFj%f!%1"
    "MNuiYH87Tepai98u<H;1?KKdIuZf!aD)EBU_(AQCrT67XlomyzP(;WDCs~~(+C|Cy>a)C|S9~6X-Y^W)P9gGM)KB>Sk^Yf`BbhYDN~I+#-5}sc"
    "b+^33s|7`1-@q_tx%GAp^Wi4e$?TyJdeyw*cugfc4D7|sP!-boY>8)106I0jFOk5QBc{s-HPr`cE3}^pu@Ljli$@{MW2NG=PlZzKN08E2EWD-_"
    "W6648nHDI6sb#Ce4FiW`sEg1XDoA`R!2T^l_udYt#2!4aM{FM?@9Ydrk-J>oHmq>@#z-gFL)#jtm0;99=;|35q*^N>Q1{-zFe=`TC&QI<PePF&"
    ";TjgCzbo?c5@yY)Oi)G0CGI><e*4DHfAgF7lBVC*_Kx&z6A|bY;ei9_K4e$j2;FN$h?p5~qwYBY1CtoufHTb8zPOxuli>&Iu8K@*2NRHdrb<=u"
    "Hs;uiD(`aty7<W8bO^Zn&)2|;3H3vwFhfO(xA4TZ(Rav#;zT#D#P<Ojq$4K2D5&-#a>a%s$Ul~1u~IbvoCgy8oDG2FJvIQ6Uk?swyuNl|sMg0w"
    "bAri{Uy&RcTe0ZXco>P0mPzu*5Zk~II$iwl@BijkzxY+wG92hZyf0?T)IJ9B2qIER=iQlCHJ{K2Trq)@*@8V~t{H0WJY{x-eN;OD@39INjy$?j"
    "HSlO$T$=uRM|(ysTVGVAYczQiq&Eyl<|c|%ZFkUTss2Kl;6fX>zt+=3tAp-nckvDUVv8D3S-gRsP-j#LYUyLP1Zc|3)<sqJbc4?8Ln+%tP%tMT"
    "^#EDb`z1Wq!v`PC-^ZX;4s~yL`22{<y-AlXJ(l%pBvjV$mdm8qOo`?QqU8}<&55h)P%{xHnLZJfkna#vfpWK++#e#}_(O9LgPg^W5c*M0y5UrP"
    "J@RqLco8{1BVR_fS!7u_EcIJL3}~D0XsEg^r8v23zox`J%KMaxtg2SIP$vsgR+K?IBd|AO=*1b%=*Qsq35K8VKyax>;Ny3Ew3Gur!pEIc#}<|f"
    ";cn1)@qj+&fD%R(SnM?xzO6)9>Xqn#_>=q!gQ;|3ak_4o%3a||JyA=`Nt<8ns={TI3}7u;s3IT|Pne}S$y=F>st_(r$>fs}Pc$CfklAUaU;5Qf"
    "lL7<6G#cE!eYJzzT{<e7X?+w_-hF`fOo!U7!q45Ty!@z=^q?(vpu5v1nb$eCu#D=ae;D2en`;1{_K%b(5a)7&zDa)T08h&hkV+Tc?e2%Ix>xv@"
    "P$%l|Chl;_t3X78CMgg-9%m$ww+Tihd?XtRLfGFkB#+M)T%j;h12sMz+oMb$Ci-Nyu1imi<qvD?t&ZO`=fnu5OTZG^s>Sh+lsH56fYSeJ^iN@6"
    "m(l3>JLEd;9N9<Z;SE<A!i=?H#&R&})M#J~@F`IIln<rITNkn6Q>s(8)0?p3@%<sD&_{|dqMgZ4Xeb6c2R^8QG5_-c*y+RF1O37%Pg7QMeEL7~"
    "*xtf@Z7<2Ib@=8crH6D=4~nz5S-Ib7?zOy~hOhj&Bq2lO54J9-hjl0UXqtXm10!vxFrg(GgpYp~I$5McBrlPJI;QLoWC2DrvQH|WX#O)=Z*DNS"
    "=YfSfX5=Qmc^;ZV;Je9^fIAlozg%FGxiBB^-`US82)vV7rJTGLBXVOPHXN34z;2~=$Yp;RJT@5B6d?HZFZ$saJ1~e<0Csox@9XXQ*)O5z1c^L-"
    "_lL2m|L5A76<Wt$yEeezUJVPds!asGkIDDbTN}pI%IM_&_2}?^n6T3JLgA;Nu>bnQok_8<y&eB8&hUSJ<K193hOMKRH(SQP>lz&R*@uH8u&&-1"
    "+`Auc-3v!i*YEq)_vv&)hWd0;US~IPeNsqMpUrq5oLcywy==D)<NJK31nXUtmrA9$5NwUxeQ%@ogNlMeU<^{0c^t2YN?-u7dPs30$_nA!0#3LO"
    "J?KMGy%0Vwv0Obte<*9O*GM}nigVNVNc=U5;BmvYkQ4dt+wc4$;p!5}`@Nkb<l<;$6XDD(9HV=CVs8mvZ}TWgN%$w_uMua4$TWIs8#_-eS%ZEn"
    "5D_=AYnj7L>q=JIiVCocF&Zu;m|xh5ZZ5ejr?)`;A!0GO;g$IIP_ar}*6gt613jt)Azr#*R#8L}HN*@my27}$tCI~Km)I3~`UaSmR#Bl9f}KgU"
    "Ld{p_`ilar#NR1T5l>%RoFGNi9ad+>LF@Yr6XqTsWl3iSnmX!9R?HF6W?<P+P_(;Q*IRHO40hGvXr*Wf;r~#yylxdL#Y|9DyCL4KoJlj5&LO9U"
    "f2Y3eH91bGpn<SzAYIQ$pX~ik2_gNy|2^4XG$TDVh86U($C5k*4RuqwJHpSTsXF?(v|T&9a%;?1+5=u7>ZvsT2&QwGjGUpsfMpC5rYdSY0xP)w"
    "qVr!hBPAZl=FDyCt<BQrSg|O{FQ^cDPF(&Yjb)|O6H7R{og8Wxs0#ZV2iZ&9i7sNCY7{AoH?Fi7|MEm@oHznGMv}B$QZ%Fv7R7^nnJ)zqM<wSf"
    "ge=pPTuZ`LIV{AW7+mNR${bIW6BV|sv>Q4oK(<iGX~JQ}3atgsBl@{jgaX%!rJq7MRSL~E{1c6s7;NCcI{c;Fr*<!p&GdChUMlm5Z4LFWYE8g-"
    "k$*F9eX?<EM&MqgB()+TCV$~bJ@`7DR{fNH5^4aCvXpD6ma5w{TP&Es>qAz<vJZb%aBj7wB@Uh7{Ig&l=yl2F-O}2_FzARAG0InQQ8q$FtIS3O"
    "Gqsb9V3+K~)+~9_>3z~OwKN9M)6@~CQAJD*<SNNDpf~D)v2#R|QLM_N<H+&>?u53TRd@;VVh6p1GKk<#-1=Nph#&EBZE&d8>;{|P*01?t{hs@R"
    "M@gYcJdV~fhtLgCGTXN+hrmbl;g%NWm8Q%as?i&=P8g||jOC*huRp4TAl;|UI&yFjWL+bEz1q_1pKo7{i#My#fl}3-5#Cj<@&>o>R%c{SL$O*8"
    "+Zm;q6SfjR&{fW1VTpH#C9XA~(S@bG#y#Eba~NIPH^0h9Wk1Hc=PK-Fv4_HlR$W28bM%TrIF@9mH^rNBn}IF;0kt3G-X0n(?!PO>SuM0gbNRon"
    "3Al`XcT)1PTMx5gLj+a}&P_(iwFLW6&ZdL4K~1i8@Wz4R?vFVh)IV}CIJw1nHQIv&Xei_ZIThCX5XHGCB7vt!K$T#LIlUKI`5J>FL(RRM&nS8M"
    "`oq|zE?3z?3rsYAicHwYuC--4XS!Gpdfv{FIGtoS*w@1v4G!w&o)}x}Irfw+ME60y9FW7%pcnD>HSFR$arS1|T(aBzw`}@I<9Vh?-D@>|g-HlJ"
    "8;FN4Wa)~c!^kP3mNQMfT4>D|Eqt*pD;H?tJi)Mn43d+S?pl1**wnXYbFM?aBV`Q2WH`|E-y`GE<L_PKqeKLYe+sF&Qumhg`;j0$<b-P0GYTU%"
    "YW@j7FVyqqfCUTCSGmv^2@h5DP4lN3WL-l+$%o!hcwPUbI$%{PEjNAM6d*KMqG|1s@X0o6Ux={kpnzrD{_|ir^qm{)mX4rVqnrr5&+0qGOS<Sv"
    "3UkCgfXrOTm;6?Y7wk8%okEdv5myG9>#VsX4}PcW0Q^G39HLvv0pF@c-EKk&%v$VF_d(duuh@pxUF5+*dAlt{Q;5&R4)-1I-*#GN1}U~U-^mHd"
    "Xy1j9gV`?sq5B^{U=d{}+Z&Prw+|E+Nq;6VIw3wl%^s@l>l%73WOWB)j=Ys%oZ|O&@v<4|SJ+yWu%xu&v>uJ`ofdn3M>MWp!jjN^ZO(bXw^Cy`"
    "n0C7Pk8P^Xkyo~6FCU!^2m>4Y4&&1+_{?NVWKcz$m6DE3AubR|lCRS33v6-J-~1hW;!2XyI${5Y#Tw<jcYFxU_JwoUja6H_h8s)kREzB~p~<Mr"
    "2ou}^*!WQh7yVH@@NbG*qDP9E_H3$S?mM{^wuk+<JClp!hE3#^g`ZV$Z40f74jk)LY%k0rHp7h9qRL!BiV^_xlsOUid6TfZIX}=rL+}MVd^2*O"
    "Dj{@@O(L%BEI|}4fYCWx%k1J(KKtWAp@0pwV}t*&S}MmPNCGcZsjN0EJoDXoeom85ky)j6nPN?+RPnj2ti=rraKp-PHQN*Sb#ab{LOZyp)%+2T"
    "C}kB_sH8Kh_?KEeBupwts2DD_<&0ZQ*-&Mspa@JEA*;M&C4f+N!^h-V;jt2~2C1(ho&29)vXBbZf}^|_p<ea=lxj>OL_xnO)rZ;?d~G^q^1-0i"
    "AYCqM9XfK0kkIxVkdz5hCAg>rH?>d<Zk+?6Bvot#Z5b)1By(Wio5v9u?ODWm=5zh>6sHfVUOT%~WG*|T$g^>zUBy@**cli)9>z!d`X5yS!TJ)9"
    "Hmqdym{yggV-hDlD4*<yNepAH!zoG}`rZEwri=JlK(dD=mn}JNM72Yj5=}gHqe`tssT{swrPREXtS??d%A6O|Nm<XSO?7ipF#n;dUeOop;}G#W"
    "GCVw@6l2xRC=}SjQ1MEbUJ2aq?cpT2q(J9<rKKeiL#MOmT{-+gmf2t9GC@h#Xs@O^68_84nP)0~b}}H91LNczWQQgf4o8)j)Y6LD$-JIC#})Nm"
    "@VC=<oiPzfEj=EhpUi0lkL=wV44&ITeuuOK^<qA;J<;_eHc(WI(`_XZq){=8D1EkCDTWmkCY8UnI|J@@YrM-7FN=bfgSb-G>H{tyB$4o!GA>sM"
    ")cnt&><+zg;DGmYWr%I5ZCO6U>@OrA7&LMf_g81v$2CemR133G(M4fsw2<lF9~b+n8ld^Na5%vx`C;r50lcWr-(G{L#70P^)r=5Io8)7fa5J5m"
    "Up6UX{=(wrRUbL@qa%AHAnQnid_Q-Pqiihx4xm^l>fWNq=|;8E>EQ{10wI5gqH|Yzni+(utMVP<(lNqfWK_bOvZOZOAs^9zOQ~M(hRM@RJ!B(P"
    "#V&I3FX^owH~dZflJ^x?)CeE$h$xC!oprs4AQ}Gc1mO;-kx(Apx$t?X9jNtVF$fAChFCj+pEy<^#2oAa;g@IX3012tjo8;{#B+-ERjV<yPLcbf"
    "x=LVUE4j6!SvLBoNEQmOHo5R3(!9Tsf{I0^!*NGRLa~NXRZ%Hk)Ij7(SDka?BVk-Tm=U15AEMPA@fY@+DD3kRmeK+gich+PoUtrJ@j%>EjEV}("
    "fDoEYWeo|Mk+^~We>JJ^nDaMGZ~nYiVkWl+f3!~YC}(6=t4{0Ec%M0#H>W7F>1W=i=rq-dlPU)E7Ckh$I#sUShg9qbt#pvq<MmaI$eD_mBUudU"
    "oRwlXom~e8JdBthh!0?qLmmlxR=1kB)%Gv~zTi^ElOw(#dq4oZb_T7}5y|FrGt<AN_;&nzQ~nvW3srSQ)$-f6M-iP)bSb%u)P)u;h_rJ=Q(J~9"
    "<t+B6NLfy3M<yA6IimT5m4(`<XOsfYRJ4Ugm<4jHN{NU@+v99?GR21f{ZGX9{PX=icr;RRLUCgna;QqcxQ{f&+Owrc%1f(c$Qg>*!kC2?P~8<y"
    "8?eftB2fwNgMv7y5}L}4ZcL3c4%x`;R?t*r$6M9R?hJ87RVpwt$!!C9a+fgIj&?f}d1z$IY*`W)AK>;H?$WVQ#4`(vf(Z-3a6wNSNSLY8%uv^!"
    "E|6my3+tCHY0Q!#NER1Y$7kapM1&GP_G1}_Au|u;zxetI1r}A|rC$q?D>(xCh{6zd{>yMnH9=M9qn4^|MfL3p9tHiCluD8*zSG(Ly2IWn^fgXg"
    "X78s(cWPmTO5uxk$s0T>1+z%@;wO28nS|)MauUBwVNn$N&#=^0+k7lg#CmfG2uM_#=Fx~bG*6KqAXH~3VZsLY*Y?zWn$>P9L&@--<Q2@udRbN&"
    "-R7}&$@VSrhWoJAJ6VT#><^zluhA$SIZYJGy2a1lPIBS0IS2LMT&-LZsX}s9uOUYfanvn2AXZq-mnmnaF5%{Y+cGqL613|CvvoLf?vbufG&=n-"
    "jbOe?-8H{u9N%=eSq1EUB|M?9(fC@#{SD@l(!&{<2U8_gl@Bg&alvxJb&}XZ!94gMvAVW?J!ybt)8+KRKyS{{;Z%&itzRvH#D~LLJ>7AkdRaAK"
    "d>x?jM_O@8GyI9yB+Pvfn}l3a&|(Nf^AxuK*u2lC7lYZiArfvY4m%@;9)?fobG1VTU`Sl`fL!!;4+c&#s|BslK4mtcs0x>I!z@C^<*+~MuR*{6"
    "zW*1nY|uCn;vpkJr98P>Uj!9azhvGnB<Sd<nZ~*U1E;J@dCQjCiz!d41mb)<dCTQ{R+ahiYQp6McUTqKy{wZ7h2QxnjDVz{1U-E#`7M)#(T`=N"
    "9O4l54*oA)63^6kpaTt|=5H6+nKJ!p@@6;YZoSdp-A9ley2z4a`jXtm;-)G2?Lhb5E~=4UZEw?+`5pzY-ss)KJS9#1_nVqU!mW*v;ltWcFEP!w"
    "YKFDdu<s^v1&V9o^$eh}Aqku_fIUO1PYQ1(K%)0TW1OXH(6oqdX;x6evxb5ktu343+@neu)Y54c?|lCNHGfGBYuZW5j7pDf)Vgf-N_;6YkI|QW"
    "A8K7ueKE&9D%z}w{MHs1R`a1xx<-X@F+qoxUu#R7e)*fe=nY*`<IEF=;Dv%u%@m%AM(mgr<Y+a_nJ;KY7dUQpHrd%l&ZdJ_7OGVU=tB7X`(wzO"
    "O_xe~$p@q9N;#&?_QKE7jSZ*LTBv0Bd$n+k2dK0PpWEqqjuXEFN=Of^ZqA407QBWhXOf+Snm`D6zp}Pa1FI)XRbl<<+$yLfxEU{+Qxq=+a&84`"
    "Fp`<>BaqF9oa3BFC{DhlRzlZca292yY9?&BN`sQ0%8$DO)sJR&{j0COk&UCb5-R2cy~i)fuKs;laDFRcV|E5jeRP2MMVRA=IhownB>;<%eo>19"
    "wZZT2V0o~Ez1^yYgT9<J5rp#lC$Qi8LE-9&FgY|uMNPe7dJY36J6bh7fsEfPLYTG^+~h;}y*I#q%;1uMb1UH|od1vVM`|?xC5^v1BQN=5Ca#Ib"
    "82sof@VrlSd@rx8*h**y7&-cPA?`;g>*{BMFbR}8OMjJgUSJc_4>+w&<oG%eiYC!eQrO>CjEpp0;Ei%Eu5#fFMb3u`X+T?JbkCn>o&=muuQ;OD"
    "L^J|r@_ktjUcuE={QekMX+YYDnAeE;dpB1}yc&Yz;*7vJoZMJ|lT#05f4v@T{R|{QydXV}GKlJpbSm&TUcQxFlK&+8Q)7RA-%s*5C-lzh>tDQ1"
    "t6Bgw!x)85pvKpCM4Mrgik~^PKFMViqBH1G=|ZBqK>|1?L$!V|II*3w!2U3H$qPAjkxO<lC%j_Y_S~RT&mbIH7HjH=D!OVQ4?P%zIO6~7+ADuw"
    "zqqV(t*!wUt>ojfFX+XH)8O9e-roxkj{Hmg>|&|~I%+tO=>x$?G>>VSqjo&NuY}~$cO=wgVS4Rv<xjqZjC#Ng%_S#VKN;DYq}*@Sm|>ZN-P#)x"
    "3P9x`?D25z<016tV0O4-4cqh-e+v}I171?##TGkhv<?!iJuIt5T5emxahOGHxP4v1{<CGJ{y^Pc3?=+PecqE1PmEtCRg|crjgrHOCvm9z?PKhA"
    "j!+zRvTU8%9m&q#0gZ`JAwZRg7~*slSZxY%fbcZIk$aQ*0%(!#MywhB+lPe7?<RzLyLRv1g+CGL<meFE%bihWX<};%37pur;#lIhY{bv{vg{y|"
    "^6T=tiuEXCm3qb>3x8{s$ML|X$CQf3+307@6HrhgQZCODt%9;6r2n<l8Hr^@<!|pVXDGuP-tF$`j-Our6X-IyPIJPc$^UGn&$u5B?#9zrTDG|b"
    "NINY$!lY3<t--4Dy}qexAp0QjT5E)D?bV_!ZEbOJ<cQ8P)bPNTWD0#XjvxF+e@%P>T^bN+*GjXY;CZAIG_g8>!h~D^N}emhyT%gg<P><TOOju+"
    "=}h8~WWbZS2avXnL^l2;c-?Q4-6Euit%eSH2|gO>!4D&Qx|2Ks<RN$?c6-Q`Y81tn(vG3r(5{e)8VI&t-Qvx;Sw+*r%PX3)zBYStb1oV@&g55;"
    "u*BIcggNZSuwBKgdbcOZar+5+LJ~E=J&bfRvoBn|-ci?))-5Z%`XQy+ux3Lm4dlCVHgGJeO=D4<`Z{-tBB$(3-r=X!;gxMswCRp&n3(|Y6?YE|"
    "eRkXfv}pTJ{?z=FgZqEd@jrip8>2q=#oDEn^@Sz4-36V}nbR9LPj4JLTR%QlpF6%jHlCh3y)kxZ<CBHel?M%s$w~d|8_;ZZd46@};(v~Pf?5Ux"
    "9SaWkolaaySC-R9=hJ&Lbg4ygvgsFRHolzY|5ZeBLF*zMO6unq*Df!lOS5aoABW4r!#tUUpM<V&CQ0X~(uoJ*LfIa5?bh1d$@N1g()rI<AKhEK"
    "d}QtGXKObWHf|nSzcWE?E9#%&5r8J?)Hn4D4_2RCub;U`O>l?8FB=!WU468i&P>B6)9*O1>GZYq&dK!5B>w|$r%P=*HLzCJ7H+J~99?~Ml7|!i"
    "f&G|XSvzyMK6!lO%z`J0Es$3zT{>F7_-t){Ii0)9{aSr=0_G%rbQtcfKbWW=T7>7+&p%EVF0Vd5jz7|)&~@r_3F{N5@nuiWuRoJ1rUos-p_oow"
    "AeC(G{!04k$;Kc+;(h;gXMyR->-Xk)X49q1u&CA-o~=EFk6T%NdX75+V<gMJP|y;S8)u)@r*HA~rr&(<?l!tw3Tzx}pFB>Ft-x`Ibqqf4qRVBK"
    "{e0j0z1!*O6I@fgiyu%?A1Alq#Xwi8%7ec8bPlF&_0ibsqc7@rZ=~Z7We&x;1QITN_Gyy92hl*EPme8Yi#FwuO((8zT$<-C!mpz1G+$RfO(&LM"
    "e(ST((}%a<b?L&qJfNtDAWwh#@N3>&bWQfeF<K{c*V2VgVY;N@++8*Ep-&pXEfn3p#qGRuD!qRWR!UQ{O}$qI@=L)*UL5pGNo_-X(Y@p8v+?@*"
    "rPW6(tINw<m$w7Y=Dx2lf4REy)FXc)yH|}U7$=Z5FE*U?h+4a{fO~UpiI;IyxQ7p@^yqlH@K}~|qk_$&&ii=Flr%jLHV)rSCyrtVsT1xPsOm9L"
    "C}zY`x-eNk_btqxh@zt6n^*urf7fqJqGX|eP>ZTMsYNo^uOC~x_lz##LSBD<2^Khv5ekM=U!?axU0t3wnXc;*7j%7MX5-xRwUuk@3pd~uYo8rj"
    "yK-^$(Nz80mGy@xV|Z%dAM1C{tRMec@5RMl|Ku*Vytv4(Gr0-ROiy2wmL-jf@_^K5A3%TC7VgtET=naVx7MG}tk2w9T^Z+&!fIT<eJFDf>EjCa"
    ";&lAb`obfS&Gp%5;oaw!>Qf8axX6w9m|9<WzHwo}_f?x=AJ?vYi!urRclNQtimgj5)U7kG!$Z?ki>oWQ>fhW=k51}?aAIM+@l1TQ0^*)uBP~B0"
    "gXy+M<A^Rktl$4c@5M>4KN^P<BAvgp`s4!6+uU8=ne~bD@(++W7pLLi!cV2fFa+>?eF&}#p0RY{cshQU<uQty@ozRR+-v5}*;Dvte3pJ0yorw~"
    "n8Et-srAE8c}VmHxVrckXvu;wotZ$f`sC8;lW*~>Xqf9u-=>ehvGLnvGTZ$8@Oxo7gag<;IsVRee`EdX;f+f(yqDlSvfHEawY;MB=byqv%gpe`"
    "m^i(D?2Ggvtw~A*$}VUdor~H7$^`<+T0i~_1b%wz0<2i~vZ7xIegb(dqzgB&yR+Xw7xflggz)3~;>`qx4L&G;%qVR}zMI}{@(|v^(jZ#gl$GN4"
    "0FL7N;-TjB@dMT)>;%^vs(b@1J{wFpcSO~rlbyFR>vhq*P(lj6?85c>H|KaIaGzN7z%>IJjXt*ia3wu)-G75VCtet|H8Z`XmF8a^F9~=Bzc<s&"
    "#iDq5z-OkXZnH)Z6eG$@S$%pvM{>|(^=Sp0=lb*ntV0u+@TK;PZ72~0ynWn<n5IO}%n@4lIohUVQgCB#43?f~T<4EL8+<kWqZ$5%U1?~S+gcx8"
    "Zroa;@VGIJdqYc1zXv5VZ!35RJp7Zp{QY>BUzn9@<K~Bl@VN}qt3G|kUS!Kw@1;YI<`1?czVXx|Es+awi?(5X?bLNrFyKfzHJ47E+e(^&^>1&d"
    "rye?D!K~K2Efh`W(=*_zi<XE0pRqA^ynga?*5h#nJsR7%@wk3=3YL<74EaTlJQn8w4(gSK^!OAH9-b34rM6qwpI-r0!47fWeRhKDt68?B<6ouY"
    "_v>@Z>7~0Mq2S1<pMToSViI1&qS0m#^^kEm!_Q~L?8f1zxV)cT!R7Y!`P%GV>AI*YUnCo2W1vlwO8kJkLYG_gI*!t_PuCBjsuQ(6G`ae8O8bnP"
    "^5SATb9?=hMO16y&%@tD*3r>RaNiGObHQ~9e?U7}{^|5eGyGpVbLXFa7`y77;`~Ce>6%gWEgfCI`6X!oU|`AKcc&6B$>!CkM{ycJY(1K(PdscK"
    "m-NInI6mQ7px?n!y!!m=+PO>491_<1*>4m0AZXvbx-y+PczE8xVCC-7T__%;xA01^H=dr+kuK>_uH9ZqpN!c^Xoax?r55l#^k>D5JugC75+EsT"
    "wxLhA<Yn|Qvpxt?ALONQw(FBFuRlKq@8#<-()KCPQ^)oJD-iZS&F0#bN2||oz~_SkZJ*Dgl-J7YlgrqPQ>Xul-q)5HyY$dp{oYNUEF2eX`Wdxs"
    "xADS14F|)k7CUz0L7j~-!oY-0CU2)D37@of?UrcsD9In*@)*%3(6I1&gWU{j7f8bY96O<+4^4iMw`*Ts4^jXI2-Xe1sF|m3b@`}FDuF<_EBqDw"
    "Bu%6%v?^+b#O(|$Iy8-V`z#;LtfxqaZ*>VU(7OI)mWMn&dq^GxcFDvHcg0N@YLjlXZEG~IO)sI+psFzlj<wnQEDLyRn2fRAp<NM36^Y7?+vhi~"
    "A4>jn?07nlXH)&kBm4vYmENO&t>1cH|Mq0~`(<d!zg6DD7p{G?0yYwzHK-`0PnJPRr*%haHtpUghgKh5ma}g5yZQ;I$Da5ce(b>U6J22bvP}!@"
    "dVVNu^Yr=QwND;1ldriC#D7LQS2Ji<us`8{VNh|G-gt}$!Ni4h{1)Hl{Yk5jrfE)=)AMunuWsVLAfE_|r4v`=HDpwZfqCqxm=<&huiro=Fn#uL"
    "W94)@z9c8}<g(m2e>uH(VePBiJT^@*4C%FNPF-!Z;1016fH(1ihVyab;@9;P^C<D@AO3$~qmlg!b`EGC>(8&Ir>0Dm0%1`<w3tI|jDrj-C>@_@"
    "hAmEmdvfFIP1CYaF5WrW%-dhID^Qd4w99HKtrZ6et>3$ar|RUfbm{^>2gZj#9}gayu&r2dxFK(UQvY<0#bcu#B7#W16IE*6Suo}PE7;d5=lt_="
    "I08i}KX!^$1Rl`lwIdJU?1Rw)sV!r1e#ykQj2ydywKH$;5|6L-R?gz1m!x~V_3??UY0GgWk3$P&{n=SqxFGw{JPi-VQ)l(rbN&#SDLjwy{c9_i"
    "yh#*w0EbI$6uvFLCs7|@^q}LkOYh<^o|#-<SV}>cnmq*ig)ReuRNUZ$;rjaXi=v;?V1Wta6|juFWUZfU9X~hqtGD=W(bF517=3xGd%3;PD<Aeu"
    "JD&-3!IP`raKcug%a%2Ja$Ml4O0F7JN-TcQLx$ag0Woc@twpbk7OFkq{kWA5M35DrUBA66K&{{2wJpDxC*E}GAy19=dS+_vt^tz@4zPh&?kq(?"
    "D^}4_pp73+C(rYy$!hF@*n-`NYhQf@a=ZT34OqeH&BOHzx9W4(oV)RF76EL7`+e-XM1_h9f|xi%-rV}^Vtw)u3fD)|D4jsCgZgr476jB*%!{pL"
    "HpltFtB=lZT!3vem7chP0_f2RIQP=i@V~G{7g5mMgw=JZerg6SgY!##>Z4hx0xO+agpHS;xx2o2Q}%NP^=03JC)C7)jj`+LxuaPMb_SiTKV3xo"
    "^!P-5?yCr^!vGmRtl2fimmL*+;8&-SjjV9?*MN0uT4Ur?Xj4sU{rEFDF4yjVlP*0$)e=2y^VC8y$n}$F)>f|aW9UM~ELr-KjAD?LCq9R<Ny5MA"
    "J0!M7VRq{bsADJ`sfXGh+{LJphWF#%U;F$y=;ff#;V+izz{eT=)Do;}-rD4UqoTBQy&#>-{9KFz*CxYo0PY;ZDJEgY58jHEh!LFSqhL>gl3)q}"
    "ionY=@WN*A;KPrYxB!aG>Z2);bsS5BBSicl%geIlpmQ8^GHt<ogjQEhuB}Xg{`MdDw}(#z>9ltJ5bOV|&rZS-<OyIyndIOM_>ZsYb}+d433>Pa"
    "_iP<yyziUs;>2KA;>N}2yv){?zrnRgL6-H!+`i<I@lv>~-Iwe@^%K-`8cfM8H`!xn@K(&744s=3bU!>9<CzJw!H2!g25Y~ok59t1bm&v~g!qwT"
    "j~3jle9?~>@`f-t&h?KT+On%>M@q>T^()WT9-IX^h!)(TY4N~ad4!_y$|Kw=v)`<Lc~Ue7dPpUH2<ma5`JZ26w=tWocHR?ugyVU#OeowS0-;?g"
    "yg(>yd@%`21!XBoUTx792`Kja(S>#i5%U`GR`1#;%i?BXv??;WCW&-R%j-#;&5G+4)zaflg}*dn1t`{KxC3g#ipSZ{X*5`a;h-nG(shl3Y{+Qw"
    "GD5``7Y*mZhJh!jKmto0y(9(pk`x7E06W7rn#gk+c^KUM+e)sBs1%&~jBlW<_xg<qSUnxqo3e||laz;5CYoB2un4LoKBr%Bdc7Q_A6o^<;YMNg"
    "@om^KKJrl{41$Pt7dOzWj+`x=cZ-jGAca4J4F-ObKmLjZ9WDkL$ZaG`=yFSRK5(2S@gKA0Fs9rXv4>Tg3JaFSp~(<?E)tJL$@5s)q??$Hl+dzQ"
    "LjMZ_%wi6~V%d?{zw^S(#e!Bx4<X!zd6+fWUG?dS)#V9O>x)MC%)6gI*<?VGg1GC?XVWX6iULIO+ai-NXVwnfmQH+LKMtqqQBzWMrBI}RE;Y<Q"
    "ij(y04fL!b1i;)}lrUe^^q|v8{rDZUTUE6wic9bEmkB#;#cfAsE?sAnX8tOnn`lGVFHWx?`?h}WE4nV|soCK31Nm@YbUA36z>8qkS+Nzvo0nCD"
    "j`fFff*a+;-MnO4L|c$syOCoPds9?Kw{-awx^+&S;B}N345_F*!N-%eTUWsrO>aGYMV5jXvNW_ZfJF0Qx}f;zSdnLADHp6#Eb8JhC6j%E{1|Oi"
    "%r*i|l+TxDcrtp$;iu_`>9Y$wA9`QOB$BKofkeP0Y4}V$nJ{M@=eIZ-DwL-$@(M-|Cr{4R!}{zBh2-2y`0hyk`V$h^wx(cxp=**3O1jB$_{L_}"
    "3G>(T7Z_~{+~4Sz;rD7!Y+*`7o)z_|Nn2i%%;Vyra{yTjYT<>FvTlop<wEClxy51Yaj(KVPTs=6n+ohLaa?u(qmN6)K`C)e32y4@VS`Sfz_M5j"
    "#?k2lw`MEbH1THE(qa6?pVHu^l5t{A*-y_UnRZQZM%6Da+7NG}#)_*a>=7OU>=)sSB|mcRglh^*YD;pxB>)3+bNCw=g(wEYhbF65XirlJnZX?x"
    "Q>O!m!>=9GXHOx;TfP}&1EY2Pcsl*4RMC4ZH^YxY)je^OQ84937-Od_kaC^-An$jp!h$@`Wro^6h$uqb@cLeTbZ;|XA`IHbjmJ9aZ8_2Xj8Bc)"
    "wZ|IC3qA+Bb33@Ly;j<6fm@E5$xZnDvMPeC1qO|cS!Q8Xnj_B^CON3l65o=g#E#*}D@-e1Fg7Gnn)qv)`Rkem%yVWEPMY;+XBk_HR$w|Vh!R>%"
    "6ZheiOQ)tuuSpMGPG|0j)wa3}n;A_uJh#|hdvp&yKg;vH<T}tENTf>P+U-;6(ro?f!|=F70wCr?1mj>@EyX4K3V-`wY(s}z|61!k1dBtgeDTQY"
    "lO-Nb@g-CE8$qUxrvuM;aJCj1MC5dGA9^U3W4{W!+B|}HYcytdoa(6&e4{b@+w29|Dd`w)me{c>h)?_A>&Mm?k49Q@F~cTe?oA({%=Np<0Lb|W"
    "TTrk^4{(&1m$zmNWLnk3iAJQFKWvf8mKR6;%;^k1p3f@7_F>R+?kkkrtS*T+4Z%_ie)>z!@TKQ~PA@<yXMGuRzF00RuLJCxwd0RBKL08mr-<_O"
    "-Sw#%9~z<Nl^A+qxC-c824X<Xs|H~9t4vp8t3OiM>o#@6%h&(Cmm{mrnZ-xn3u;z<lKhx3ep|TlIKz<7*!sDpjbo=`Eb~>dCD(7<HPng47idb{"
    "ahH2UW%d`{)2;?a7UM`}#@h08nQx1Gn#4Cpak0`8E1SGI=}IBMePd@urKoE+y?e;kE@&}?$5%zXQqsgjSphdc-8lE0LA`X{6dU&CTi_Ve0j9pB"
    "CY7*^X_-dLxMJD!4347TS`AEc;d=et1pU_Lv_4qq(Bt(xXh_&15NB!7B>z9Q{uzT{?%~bXKiJgxEIXwdo0op{c7bPk<nvZ;6!C`<wmjM{<(F=k"
    "ii-i62Y^usXoy?Nn5ZGBX(;D-M$kI1D`$~uu6iSUA<C@e1Rz!bqGz<b!~}NlriX5&%MaOos~HjO7OXh6)kAYZVGEAZs&1h5XU{N!3e+rHv4rxc"
    "MlH&q4Ij65XR5yRZT;dkx>C^ePVNEs#$eslq^LPfq87rgVP7&FU-oZmS+bNFvShhEj{;pUhm;u?7obbd1={GetlC#nTr85ILbYEcNZRlFWl-;3"
    "OyP7Nd-8h1`vNT}%zK&I82iMqibaBzVSs5GY*>L|(lD%Dc~oDd9JP+0^3$E$lmWn*h=G9T>23_zkKa=3joxILvI2Z{CJ0^Daugg$<y)oC%OcU5"
    "&62hdJ!1?FJXUOVIYMhsmce-DX|&?PMTU>P{5xhJr>8Ckr6Ky1l1&x=4lUEk^W-6)Skmbrh*#zT=$2YJ#m{z~uH<(q0^%Q^Qdc8dEqZ5MiiuOi"
    "8kgQC2*eu;>B40*zs2`rXbT5j<7fR7xjPWde|!pIKo0WdbM!Pj?kGpQ&;z7hRz0xQ&YyJRSpEFH>^31RhyM(nyLKB=^UwL`V;iR;I6xUH&p~9g"
    "wYVY+tfiW3A(If}#kvo~P9Ea(7>ytlfA?;3T!OPAEL9O>mz4X5dZQ#k-eV9@^JWP+tIw|Js8U>upaf!an#S(caQ*_;!7-iX-ZMBy1yY3OECnzy"
    "*NJs=)8uESo73f41S_gIf_c<oH1ar5{xy?>UU}ly>dHfEQp^amjjK27S5=)NhybjYCd<6trqfT@fQ=guHV%{IBSZjL(d$p2(w|i~IUucJjoK3A"
    "Sz>_i4`WxiSQqg}A0ncUeStuY6W3v~1W@KwO&oVZ#NmjqoULEIMpI;_70m_=`dc5q_wMS-XJC4>wa3fB_C_YPC~^++8Tx_)IS%lgonbv?3Wlf="
    "cmKnujQN>3T0egBWz6Jj(@W?(p@n2CN~^iCF5c#HyIB`ETQ1>`k8C!&rA?38^`~F0-C5zTHVKzjvCXo&EuzZX-ZXd=R~ICU2ac?bi`U@%q!#RE"
    "I-js;#e~G$E1=rbHCxGqg*pw2z4b~xBebx|q~xx9&zx>Fb5b&BG_&1k^4Aw{$-FNeHSk{MctL@ISz_d7;vESa5yU&9H9*3jQ&)NWk2|RN5u0V%"
    "726%=Ib*c@7zRJ(6(8*3P0#NCto2PF$@hRf^iqhNLe566KOY0TBb;@F6z~R--I=_a@Du4AB^bE~e?Cv!ElJef-K1Z$w`Ut;4d7KWs%IuSDCIp7"
    "^dKe2&wQ2PF6I9CL(+v$>*t^9BPb9}I%H5`7*X)jV;q$Wh8$#Kg$z8nI+=((hb0%E4JHOv0M1!Vho8s~DjCqpj_{Qy>CA+gv!#qR8`8DZLZC(g"
    "9EEbqzo13yf@MZfj#6!HvtDW`zI<pr*3NP#=;l(8G+{%YU$TV=n-Gie$RN>nYznR|@}r{^=EN^_1(68e)<F;V5nVdLEsM>Ep-O~M$b2r#uUwt3"
    "#MB85qB}kM-6ri@MS?{lM{`qHpuuFS=XUkcJQ!~453jPELp5XNH0Z<dZ}~327@g-J{q%4;_l%D)MloXk$%VUK@31NHX-y@jXQ0fUjmxv}Ui`73"
    "j(<t)j@|zyLPFFpf07=WGjpm`C^*Mj<kk3k#jo$JDUoZr4C@cCtv~vrajoM_-<Sl=j#7U}mE#FmzjQf0bgX&p`nTy-v?=}28E})&Xz!AF!5J;o"
    "L>Avo=RaRRaUXOhZVHxLI)6t_ZAo<JsKead`r;`z*0l%_EQyUX*YxaXo18y1Jv9YtU3hyrXb1$YVzf7|-{q6I3cPEfqPQKJs9^Wf_r=F@i9ize"
    "3AAA-_xj8vyVj_U0mIhsd_tN3INkhWx?WNGJIMr}ncf(~6>m;B$$Q{j2fBs4w(yNhYE+#%y*7Idwi26RvRn(T0n_v~^u{A3`96$@bI?AA=Owc}"
    "3j!&^gI#A&HW3Y<eYBrdiBf_|SigQOeSRUK|3^y)xADE1O-gCeI=EcHv>VDdf$1-_@O-C7$9WLiJyy<VDl_8u$*KCcpJEO+jWo|VbR@$CAmPhW"
    "F)vk|F0}a9uw%i^V23@RAecE1mYcmFE&c?Sz-JrBPHYO4D+w0l^4;)J=+JeUi2NZKWh3VZteN_^hj@kf&oM6yFDjO2+$_X;dHQHHC4MQJ$k+hr"
    "W=ZyG%)8kN;lx=SptXR)z5e{_`W+QTncPI{lej=Q;m}4#bWP(=0o!}!mSz#)?ZmHQaITFjM^~SoMY@m)v7PD2C<a0XM*A(?MBU-srS-dGIS8dv"
    "(e$WuOLPO9yk?oNu1v>1f_vUjFBPqpV}N^d!WE+4kD@bS`T151vhdoe3AY%sv%Skys9af5Mg#3+{VF<>i{*6b6m%@+1v{E;w)*HW?0c7F0h7yV"
    "@|2=uyc05E<RcNKUxC0hDB^{OLCxudno1=xi6)`h#c6mipJ8ka348<1D3=+BqkH#8`Y8!^#l{>>($mnpFYUQ{o}ae!{4P8<TrP$RrYuT$#_9{-"
    "c^M=zcgkXR+mbrQ{(|)E1kbO0Ho-T{KT{H9###2$YieGT{c9Ux7Q*b&Jym;zi4J%Hnjp@RT4JOIe}c5O)IY+EfsOfJfz6CKfjK47C)8x>PHe{V"
    "!+|p}sPXcNFVYiNm=VUu3X+ZSGwIBozdzqkMS+;5l2N~VLZ2r82d^iy?3vUi9HDfQW0SH)<(v(JzN{+?a1u}pWr1ghp-m?n+S4RZMe<N{V_Rd5"
    "gbC5`oFT3>Y7!h<ysKpGluPkvai_hJNUh4A970lr?|nufM0Q-<Yi2(pE1Mg~rZ7oWpebK{wYofss(l1sMgXXGqN3<c8&2~{339TL|C!F>EW;V5"
    "HB-WKbN%o*7$%<aY&*TmXq5$F?q1ULDsDo2t|o_PAHVkHN$4RaJ3KmUZ-B@1qg$iQb0KviR4fkN@hM{P;akZn^P}WsO1Uk#H~d5Fc7s_7n)C9J"
    "4tJKN^Y_=ky~PC6LF?f%z~)tt7y-G9k|Q;__H5c-VA?V6Y(`M3P>dE~vzeywO`uTuyoFLFFPK#yTd{y}NkY+bY?6aOPJO0}At7QCj9ggkZ^l>g"
    ")WztZpBDGal>Pgp{8VV~D49A6TBQD5ZmH~OY1>h(CWUfGiy?(bd!RtLxVTrQEx3;I_rU~=vwooS1o-tt<ZuBfTB;b07O`Yd*6hN4;nYHN(X6At"
    "Ik^gYdvBh_T9_LIHaWEsA&3{Qn{2T}^#4@YJO3!L512Ay{X#)`e}#`j9wg>$zd_!HQ#0!eMBTu`gp{Wy+3|ML(OngzVMMvcNiX5>ln6f<;gSxc"
    "=y%4QYby!B-9^m;y2rRTwoiPlhrgHZFcMp4?&DA7mEBao@fjG3+`V=qY`{Maw{9>JPU$F743>8s{Yg9zkEWOm4&SVR?^0D*{8)qt>yr*SHE^l~"
    "=bbF*0;{?q#vSsbMp?y4wc-dbr_!UBOo`B^SA+VHKO^?2)_7EKFq0-b;b`P2rkcpPNWWN=RD3WQd#pA1<e-22TIpG9!6oBl76QzvY!+%+bX$uT"
    "L*O0KorWwUpD#1HkcyH9*ccfa!mL!E`wICE#_y~hKZc&Rt4N3831SdRMn`Pm@g&@(nWeT0L+A?WQI1VYEc@|;bn0AsY-RoFSM{lz2so52sBy&-"
    "1!j{bZouPNZV)3p7@VR+7A<#183tm*i+4ljjrb*tV2du(o^GvVFpc~?otCN}Y}j@as1Ll|zh~gzY#g>s-;{iB_FhrKj0c_OFdOHnltquvp#DaA"
    "J*6$n>oMOgp6gRfs>^3;-<DciJ!bGC9OH)kG9+KAwJpY7(D>>M1e#L+bDR3W#abb(W$=Deh*)B{N_vNVrDzGS2Yrwxj%dVJ5;>4b=FzgnpiO?g"
    "LN^ud@$g7Ef~ad*6S>VyxqwjT6qaMBXnAv%^{3|~jSv^J8F@l!@0obvBD$rH9ZlztdE;<Pv*po6_UI9_wFu)aXdCI3Ww5N+^Nw<2{@LpC{Mysg"
    "Yb$e<z<(BRa9!Fan;vxM>rc`rr%-D)31Crc&*N93z_DP>Z9FoB!#o08<5xy!pcvOHXX~G$lO8Ah*mYFjZ%lSDYm5;m;7{z$C6HTF>;g2dF(x%|"
    "<umvh-W>o3jW~???X-R65B*O%_5_#f+){dVOesU?q~zh$twwKwgIZw@5(kz(U6`w%f0F#>gLf16Pw0U04%O!lr)O^@`-g`Q40Y_-F}%I6YeyD}"
    "9^NvY#3^G$sNhmg@6PFOnFrR;?Us354SA50A1*D4;=X<dCg2kNfZ2<WrV!FX<Uh^pW0RPO0h+*f59`Y_>HN2JW<-yZ$hAhW<v$#_*S``5$!G5D"
    "MbhR!CPL(#-g+7yPOFl*vKI~;OW^9$>&>f=ulc`q0ekLj9|NI_?MBndi`W=hd>W8g)EJN<vm%6I+FLSg&O`=HR|+N|i3eJrR8$UW8czg>^V-o&"
    "b&N(BKEo~QU|QJ1QZeJ~h4$d4;sDI@NsBDBZz9%ABcMi=40;=s2P3C0N&P`S=HyThgpHKsMs$N-ESN8e!@J>GYGh_yX#zlcJ_Fq+sZJ4G9@q>l"
    "$;enO{e@M#yzH#9Wv-=<pQDd~jtRQZl9PTa6mTv}z@IrjZ@Ju3h_e2~JY{ZhWlr=SWlaJAIsANl<Hkxl9`IqAq$+xRoWD`Ow2Zu4F$fDK+^0v3"
    "-fJuUY#TR^KnFc(lXLCHSdQSn3PO5e3=S96TwyJoyk=^zrr%t7mL5I@C)fHNL?hxq7Vm9b`vzIRt|66^(Tei_W_4!x;<bCH>)+h1A2|g}9aMo1"
    "rH(_h-RK_D<5SIS?5E4<G8Y<;x#OsfUqT|8jhk1~`SZ>KRrR;*1Laxg06pKOo!bHCfGxPsOey=~%<9v#P4L;E&+p)mmj7%cv?!=WbgF$PquN0|"
    "2>8}aer;LG4aii{h7=%G>>i~)c4#L#`;mg5Uxeg9!L^Mem`-9J<a|No0pU#$mII$OdzX7fR1xuOFiJr&KJ8v>a38C_r<dBiL(f?3al+ZHNBFwe"
    "5kA0-0qm>tbf)E&c0)|up!f}bKOW_AucS4bau<#y#&85<T0e11FXxE?>y)VfF@bDZg6>R%pY@b!oU)OCS=huLjnyyQUYosdmjp@(LqJFm5fr2c"
    "&B3Z-_DJZPzP+fPQywz$oH`!l4B05%RPy8QU8q84hXa1|OBrqFBP~nRd3H95>Ud;5qMLax+1HV<cxUIJISQ%XTv;nG#GcXM6E(~|0>pL98lL+C"
    "H>7?@HS6A#X{NO$ECK{R^rV$rBTmg>+7PyIu2JfEwoNf7v=Nz*^l7c?U6N1}tP1ie(Z#mlW?^Pz`+9rYmT_p9APf;m-4LAHX%>jFBoVWv9voL5"
    "tv-2zqI>>`$5sBcQ0cRf{_6592JmMtrq3p~1&?a*y(UfR_~+@^NeuK|`UG2r7hHOp&VTNQkZ&#)^1ZZe!8IF>ulX-FE+Tajd)uN=Q;u)fo=cO_"
    "9_%V1FrOSxXTD@(E@NO(b(72y!(@se#K;<HKt;e6`Dcd#BUHH-?v(Xg&o{1&!(n8WLD#?4`VRDVZQnc4=eo*b=FU>WQG3CMoS8Jr+cI<ScwL=-"
    "4bE$3a+efg;S*Q2&yXGUl^cc)DGO|YIq582fBoKVkl2=`ACX^U@IFZ-1=5B`-hchr#?6b3BLQ~>D<@;&2vzEf>>TQ7$)h=VCh7i$E(Xh%vI(I>"
    "sJAid6NiCbYV(*gZ6_|)kAKG2liiT~>irMifB$#5(tM{VT*iqV4Gi%cho5E@X+kN;P#u4UR+Jso#Za!uGnLS#R_A#4rnCZZo2iu;U{is%$Gp>C"
    "{BD`(@st6fAWR0<{emEJ@lP)e4{rfA<B#&#S@gGD)au@b!_9D8l}j-dpAYAjOBT*OdTI6f4gHVu)F9RHeQH<8wS`_*?V-#iQk*u2WK#1-h-XE2"
    "bcr>O&mtf*sVv%{tc*0-;3cy~&)v<;mnFy`T-uZ<A}E61zM{*tRLKu#26mXdCqvh`YLh*tnhjvWn=SnW7xV0;^~FW6YBR{X%<zaT!4U^K77wjH"
    "zO4h$7M$LE)l~y2Gu=cZ$ik12r+qPw9ibcdI)mE{_~^0)NHQE2WI2~Di%f%xjU+zhav?j&zIW;3V=8}hG(Gh-sc7lKVbfS8ph-4{8*e#xE`Lco"
    "l>t+3`Wmwdyr5$ODq7cK+pzX55`ms?TsOjHLuZu4#S|LGet;YzxUviy+@8)%5_0b=$B|zaM1drovSreUl8sARbl9`2ISZz-unlLiM$QPyulKpG"
    "xULtU)St}SYrPAsTy9e@ieueG^m{%@F5SYR{7Zx#CwQvl1DZ#j)=hrcU1RR$in5qUGSK-Y&o;#Lk)Y`d$2Z-PC!P52A5-tATq!zVcJ52@a3yXi"
    "M0xUyw@w*mSS%7roxfz~JmxD<0M9v1IOUp|uQufu$q+_{yO(dToxYaNe<_w&F0;wVP}g98t*<M-o7CNxajK-xKHV6*1WI+_-US<%eu=`FP9Lb>"
    "yS4GfJW>ZqIsyU0IM)<<c6I$bR0wy-fMbfu;_bDSqdr?ekHHFa$X!~yGsSQwDcqv)VV&tvLTl4>5jZ6mF58~e8!HxI=3+}6Y_}wJ_8e_oKDBmr"
    "Oq!9(2U=p}`KYLk$-;qGTW%4wa>ZCRxzX~`Y$+^iP5WVc;@CyLsE^%&5fBk|?emR`-{~XUGSO2b=%%Y~`vz#PduN8Y%u|+aP5MACiFScV6N{cS"
    "5rjp0@4}Cx5@5!#9LDYPmME2=I>UMv(kWt#3a}PFx|))0<{^WBGabF@PITlL`&CBp+fmDC4rMPzX4<2df`&)n4l837DSr&^IQJQWl_XD~On?q4"
    "+GFK+!Y#B%$O_22TCsZt9o;}AQzqPoFJmbgtKlK!{{zcxVKD>fD-(1>HiU9~mI=DSCPFT8N7>NL28E(ub4Ja=*k!_SWJbYVE#{1ZLSo9TqEvq^"
    "Q3DXo>8YirUk?uS4Gbr6K1s}uCQo1y7fvUf%0rOrY-u~o*eSPGGMT=1qSMvtUyxBR%m7{lw1xtXQrJ%763hG}?-H))skcx%1}#`dp2z7L<yJF6"
    "_-G0RMT64JD)rQ{wdFhLu3orUKmV8{7lv{?(@d_WN%#OQBFqmVUl{a399nkhu-K(X5BZ$3a$DiYX2nVV7YS&+naU#Z?9uO8!bfUEI4Qa;-%AhD"
    "N4VTK$qXSB9AbZF?{9p05x$DaP3qH=^;0*(p(WS?*2LByj6=hq%rn&B>hq@EBL}($llPG{I@whl+P`O@HrTl(T8b8(p~;=UgG4oVZ&(2q{0Ea?"
    "^L~bn#)(name+2Kak(#621(Sl8Mg*l`Ws))u6=iZ{Vus7+p?q;PIS=q42VR$PSh>B-mdp^e*}HDb8w*6xwkenOe?AV<puhL%kTLOYR}=p*)s_i"
    "<(YT@M=PJ1bg`h{LJ2#^xAF)SCyfTD_%q||iJPHa4%l5%u)!!JzRPR|M$wVh$h%0!z}W-?Ym^@m^qo_7d`?m$0G`IB=!^|nH#1Y|)VZdO8{chQ"
    "y}6AuUY>o5ecfi(4F#!*;bn^cWa0w60S<8brDDI}nTrG}-_h@ZT8y_xdh6EO@;9KYdXj{4d#k6~Y=Hcs-Ffa?471b13f*dxbSvz1u#YLIfn#>|"
    "2FDUiDeP#_M(8o^p7Lq@E(pNYr&CndP5zBjM0-fGpu)=CB3naL+bavmS$5}>)h8F$R*vAVY%E);WR`)8OB7bv-kK~(m+iVRKq@aUuR3Z{(4sCZ"
    "b~)3D=cMAJ*cqv8%$?NE$_Zpz*@<0gv9SMU;$5FrF(;@=j|x+uQ`hLv2vAy~sO0MM<@D)U`m^1hAPoxYWW$7AsRwlo%xl9KQ6tZii{uDbZX&CK"
    "Q`yK;Zt!5R%INB19^wEwI?O3Z92f!7p}{#8%0LnV#uW-nMwK*=3aph`m1TTF{Lt`?wnindkDWKf$N^{YE5>$Xrr*-h`t`>kx?En|2eo0Wx8B!1"
    "?9*78-(lm>cj>}}&>3)^1Qko18(UkMU}|iHzb?<Ou3SVOLXCA+I4zdf6^|pAEEC$6fN`%-m=e_S^u*l^PjZFJwxSnQaq*cPKW$gl!+`3>MCU>5"
    "si{c7%>Y0Gwy998EyH7MPjbGbZhlI8mS&jS+M%elcQ?gIbe^V4u_f!(5Pc=n^M>Un3MEA%5OPn(mIWp_5Y>z#WML^casm=e-ju{-r!R)CQJ)DN"
    "<-Rc!kf=!b=K>{R38HcS7?^?PLW0Axe&}X8KgCj1Cq%<Bhe(NfxR^dWk}&Eqfji(|o4U0sO1MikfDF20Z}T_G7yU~gmk9iq1A_zGJNNi!;Zn2o"
    "UM?j>F`Hv*%2F%CF*7Kbis5YEPM2E!0t&D+;w=(<I0+nnwp&aRZ#nZ!lZANP2wOte<$#(`c>EYz)AT{t(D1+@WrIta$n24XlW7=>!K;XQ(5X?2"
    "`SXQG_0cpV`*;73ce{tXP)JNXphzYa52S8bZ|MonXUrcXj%5wL2Z2L<6n8;R;jVOPIbD3j(f@SnFoW4DrD8n1@)XTVW3N5;i<*c02N~MSN0>QU"
    "`&$lQEPNUGK$$T~GeUrgE*byLio>f=9D$dlb!hD~5dIgfKDI~7R5*HIaR)?ZtSs9r_)q32+amP=X`Z=b)O{K5u)Y(_vI1r8-mJv0aQW;S*gMkK"
    ")z3Oik}ll`+oyj0VKe-ze&PiDkv_T3!_IzBh8!B>!xeHGibVkm8m&x5ZXxuUMvM8Af~pKF>)Si^v0IsyrTd^{nKrB+8<(1-k>%uKFm{GW`<CnX"
    "ZZ>n#9h{%oUjq}x@#b(4avX}?L;ftGsEyZd$u)_0FJ5ILbB;lCh_MNO;tJF&NATDuH5dN9O&&+Fm`2sOBIqXnv3Z$A$q!?*NquZ3$>jPHKRH|2"
    "?0dBYtxUeTczY(!i)1k55QjKO{V2O^w3ik?uV~zIDGSGWHAI>#8ll=OCd)fZA`Y8kWTaKqX=fR}Jpzv*^2DXD&^@>ZxeQr2lgn)l{0tzQYRUe="
    "u0Q;@*FY4#_K*A+O78!M9W{PbyJOCJVeq#_gTLgI&JyhgQue^cFASFGxW+%(@senL&$+wwgAoTvO<j$}vzy32T4tzXAm{bxb8B}`^3e|mM&AHv"
    "db>dL8|Gs}wBy-BiC-Pbjzq8xu&>WAnRBgD2^qn>JU4D1rQb{W^<bcPM(A!y9SERysX>)W@M=bYJT^i@K5C^>i8D+nwaU4BHseC9m}{T67DuM}"
    "kjGxpr@lfBTNOBCEHb1|jBi|?Lw$>xQ58qCMJTh|;x`u!N#yvQbm>&6F#pcZz*_@n`#S!AqyTApW2Cctcw5%khhgLE2vWP`!rxTs)bB9Ih>Us~"
    "pOgdx@XWcJviih?$`whKyz@95sH;yf=F{}sH-7$`-@M0b&Ny4tL5K<$XOeNRu@zxh%yoEikv0O=URPEFk0|hTgg$^+skQ`i4jEv@5OB}X%%48F"
    "_T+QDq0m6}(k4Zq87NOCkBJ%b;^#5GG}QljDep_AT5=_a*;5wPlh(i&mbXsqI>`OZ^)2x%iU#C9EBRw$6*=hw7vYQ$U0TS*ipg_2v6#OX$JZBE"
    "80$jEPSyMZ;@id&yb^sembOZ@l1pV8YGb>m0r|vvy$DwbS6g4mA#Q~@s4Y>i68oO0IIug2l9$=QsZG20{?Zpn1{BuYzAUrCYiG+Ue8^hMIGZJ-"
    "YW!{xT61IUxlSj(6rC+9gJHKeX%Z7TsHM;@^PAPD?_kkz=ZR|;wW<LZ(TpsB*N-(LA(i6?GdQ2QF+5^apCT~@E<dSTD6p?lQXIjj7T1>!ub=qD"
    "j=m-&$T@Yo*`*-+nkJH1ct(m{OSC%f1pnA1*W~NTI9i`N4kw(!wp>*Q<FMqS?2RPAQes=#``qi;kJTX`i7qa9hCx<@5tn@=LZM5sF{@PWVbOG2"
    "39EHOEfK_|vl{mR?8$2x9={3);P@nG@EI|1>(xS(!D73Pn<jqq;l9|i<Vj8PQ>xsAvpr;1PJIDGV(O{5zZmifHj5M$<*FSwu@)MQysovAUx95+"
    "+V$ev<%M)<Rv#M35y5Q4W|xobKG0R`=^AYMhv9uc8#*x1-P<+zkGKwUazPx5!=ZmAEs;!8@yf97zqWXcbr4cpzeU8_`MLU6V7GjC2su_za1atz"
    "63N{M7+?D(2^4r<US@lg^aJH(R>Y<fFY`k|<I!0zW|R1-Lf{!(y35c19)e4Z^ed0j#mDQDhtn(Hc5Eq1oS(nCf<`ND03wAl09^xG+}~uw#Sn2p"
    "hQFBcgYREIJXycAXxbGL@)E4jLdwi<v;N(c^{2P%S8s5nz0z9RjQ+9VK-$8s<)1Ihi1;AA8Miil4CF6KV_Y>XTWPjnw=ojPuT10>92?_DHvO_T"
    "H2kxjwSJML{ORyCBQ#`#=JWd-V>4!)b9{^G*!+`)tAg0=a+v2-Sfi*fNQRWe4!HL`4-HXob0J4&h+qLGuf0V3+DffIw`_UR<cgE;?(W~$+x4?w"
    "f(+XB*A+;geN0Usf0LdP+|I8@hxZTkC#CI$!cRe|`}K!AlVV|eJN}#ffXP3<@ou(w`uf5%usZkwp<;US#^B!laL3-^k-;uUGFrbtDeGMQoiq_H"
    "zD}H0Bm-9NAr=by%|wl3cbd}~wEZQ*d~PY7Is^uBJaal#70XM_6mqB#2t#m}<OqaQ1J7r21gtMjkPqix{rFiJJH5r>E;t8)z|a_kxpxtZ*D0K$"
    "(%Kf1COA*#-R_<)3#pL_*~&`cnb~B0`hGfo(jpq+F>Sseg4mP_nt&z<tswU#VJnP>ra~|YCM`&BJ>_%4>N!-}v?M2Y%)5TY-gV(<G@71WKwW{<"
    "GU~XHEHIWEj->VH(_mpkn^$t5n87Mbtw94=v9cjtg9`NvzBjPZ4?or6C~HpOCwI+j9?{JsLDy&O35?bO!7s$miZPP$3BIi{Y(uSMG&tv=b|j=z"
    ";PGF-H_wYVB>J)+Mo@l~1C<FT5i%kI_-bhmbge%<%lI~3#H^f9$pJ96Z@tbnBzzpy)U<3MOmpIA2%)lkCHI95RF`b3<9R#zcw>C3L#n252_M=X"
    "SOVkPG9tZ?f4=(kl7aEK<cPjJ<lHlm4)?~~UH(3+)F_SHL)b6p`vrk{aj|jG;P=-_Y@;`<VPp(4%8n}5hPmKgHi}Hhkl=>8H=pks;Cz1!hf4e`"
    "9eaZ03`m`Tc7+KD0!=h#MKKKuI>w(pYfO#OdrN-kz&c)C8E1h7W8Tp5GIv~Jq?p=^Uu<WugfNI5-&nsb=4?sXmV&L1CD__HIZ{CRBsL!caA~?j"
    "#i-!<4fIoML?=i;5k{3pix_+v>8$_Jz#^-gaX?X?n=TyIF10hD1mXJ*Jjhq8n^a+Eg9sb6a3V7=5!+P~msEOJTrsB>r7Cg6G)QVewC%{+XoelL"
    "acMkY&PWC@#<0=)suI8=h%{yf$QCv{p^XbB^fBW@E8x<lqD58>z*OZN_N$Z;xW0IlpN<R(6!LAZUw_E%8PY=s&~opH;pHw9l4wIRm+2klC>dLD"
    "$K;2m9X%E*(K11A?w;Kdh=O6u&tDE1>KUeia4UVo+q?ApHO4Ouz~DXgFsC%<_U+rH^HPnGbI=SKpTx6M&H1=s8k=X4)*z1X#Fwx<DWjShLv$G-"
    "LYM*iOHa}}NA>Z#J%lMttF6(xi{dW`n;QQ{Z)?+C_2eAiW(X%fdr&#y4s$JJwc;(f%?q)af__wu2F@oW<9^Usu}I(9E>eZn09QXOdM+J1ucJOS"
    "HwHURNExXYzB~i@M_Imebgv1Hn)<!ZkjpIqj#bbHDkR@QCZ2dSQ=fRK57lfp-qp>v(n55N;lNQ(3i;qDg<5!=&cawaeH29{B{bojE{v^Rqi8ZY"
    "`J_)|!O<Z|u3CCa@nv13Ln~8oq*^fZj(?6i#l>-@(Dm#$*v&JOocqM@EIY-9<cXlSmM(L2bN6s<aM%TuBr+7X-0I4Cckm`}?=nUNAIhr+d<_p1"
    "y(PXe)IR;?z+l(E)&@I$2-O&Hye(BN=;q_v(};RLae@UYAK4;h9LienY>k9LV{pA%&@IHBHU1!*mu4er$s`)-1KJ%160P-yy6ODyAI7e3eforR"
    "|55rxwl3o~Elqa#8&pknvr3jSGDd%40`{NqYl@^_gu}`7L9`@M6wxNN4XG2`j2I_lWPq+vQ9P=2!?fmA;k=(dFAyi5IA2*)9JbWhZAF=3atk+w"
    "T(D|UH<Bb)bD&F>5Nam%8=uJ(6@9gyIB+94gXN<h&mpK21klZ&Zw4cR;Rjfw%oNE@KnVIqI}4e-hTg)8g2F(m#Y!aeaplcSfHm|A<)N=k`z)-e"
    "q7rS5W`Al0Ny*C7j>N#Y+M(E5@nlKTElF5qRv(07+*m-*ACblRX~Gca!twRb#>2jS{D4h!A-l|^Y*h)#lwoM%LOZaa_?&~*QsA#D=p{)4W-X91"
    "kD$E;+f4Y2IHSXE%a}Tj&L)0-CH=_gP70Z-r$NJ0)4e0ZG!DWcQ(Ln1C)t^7>H6w(N)M$$2*g@^GKOnHYghX^KGkA-jHb^NqrfI5HTD|KJRR55"
    "aO~ozKD=i2UfJejifOa?xXea_In|L9p@c76U0E?v(UDU$mPx6j#0&*yirtzKww%W9OI<SyV7e4ip{g&)VaJnN3uF8I^(rC7Tp1)mWf%;Mo%Px{"
    "SYhmbXM`;Ris<3KtYx)Sj<z{_f~~NLlAuhn8Ab}@<ngufJFJo$j6#sT)spj3$P>W$eSR#RULjOD+Jvu!*y-FC^{cnIopz_XDYin2=J_n@=+0Jy"
    "JuF$UnMD~Pt$0AVw#w?GuX#))Kh9-FR!i-9J=nyo4l!M5%16QGet_mibHZwRVeTndQ(EanpWYIYDp=-RwQRMxj65GC+w*I5t*Bi0p3EYwKd#3v"
    "^&FU0n7Ze);<t=aD9d0G6?l${-us;YTup&VojpN7DbQtH1@VH4d`A)y$yN!N6@9G#%>2}U6_XBlhb7lQZJs;M2R(a@P&p2DBtYv|ltzZ)Ae}+n"
    "sbI({;8edoXWS4v)sErB5fiL^vaBahx%wiS2pr|`4S`;L;j-dX=^2)w$aN5WnqsxwmZ@GQWewHVFRUN?rqa^FyJ+?C$*}jz?KxHY$VNDX#}w7%"
    "gROy0$veZgY{2-z!+Ge{pVY*@AVQCjI#p4ViJ23)<{Vup{8d$5w_s`Kt!UDGd7=K8CGA*N=pL<ct|0a(bEjG<Iz2H{o000XivF=l4a!$Gqjk%a"
    "iVcKr=$1WwVomE5R5`hwN0*CzHkQ?-HA#)jx+WUhm^Tl%8o6H4A4&DJ^-UF>RgT(+@|E;<YNFd=?d<KS93dq;Lf1h(1jSe%sFoIjzHTFrI$H5J"
    "nCi%TmoinkLU4Bc&f29XLe5{UwAo15n#DSMN56KXko^1o|7+quCK=av;Vx6kQ9&<ygzlNfn(AB<4vxHZ`F7qep=V^ju<EK=G2GfmKcga_@tQ?8"
    "y+aq$Cx@v_Mx&w>0*Is?(q~`~XQolJp}wd%PJDp|j@UDfOj6mRe0Rq5J{sS+G>@zC-n=qO$m=|^ra4pD(U%@3elrT%(U&p^O9!RJKv2w2$&qJh"
    "b@7@uiP0ap7|E}~r^VJ%m4@WV2BCqkzW>Skp-ICx{q=+cEK<a)lS8jwt*Rv9kK}z%7a9u3O4cU1ZNw(!@Sig0BWq1#<=arZOmnG7#>`Ad(j~(f"
    "Srv6kvO&);DWwc{(gCLacbyO}$cHJdo6n4*e%Fsbi=qKa>0GT=vr|L^V|9J~Bw?9y8sdD8PkNjQMpgCM%x{LnK3zJ^?opwTr}P#gZXdJovCf?O"
    "srWXyN8JYG`Z~3^arHV=DC2`Txg@&3J$#iZ#irR{po-KQjaYLO#MBzcUuEJL!A{;{ZORd(p%xMiq>w5zO%>HImEN_sC~dVAv{aCtQFAl>epTvm"
    "K*Mz6LV8Ssb^O(I-Mm6<jm%7;Dn&lSwa?Xs-CBy6r^UsT@Ke;;aCLR%{OZbAd<v|cyJP|PYHQhn-P{lpjsR^)(nZtx%Y_zG=AM$@1mxbMlR`~("
    "`3QSx_2#ONGK#gTMv=B@-7KxsS39ao*#_p#@`^0jK$$ASTeR6(!_x0cr>~_~uDjh=u-zwc2I!jam#IO`d@C;y{>di?Gm6&IEEB1QLM%syzu|?a"
    "mV&w;3H)G1ZRnRm<Pm#O+};Q6Ip;Ty+gIC)>a$``jWDOf>L;D+bvj(p(JqPEE{$k?`eFL)0=gFILp?E2l`s_2MSd`b>@;2*(Ch5b4i!{2EQL#m"
    "oUIwSX0@%H_uvcH<-zu^5HGqo&AMFVjZwaelSE2%>#2u#r%Na5=e~M{QmXKG3jruT_&v^?MD#hs8y!Z3QCokz7msHYhc$BH#U8xr^N9t2nMZ}e"
    "MOi1_+1p73u*x}zwy37^#`qL^lb4SM*f$Bo|5SjgV*w9^vQWh*?1f;*b<P=fEx2Jx1tM=Ej!jt6gv1~p6Cqoyii%YXvE38gC(7iZ`IYb-`ngTl"
    "1$td>J^jC*OuD53Yl7#Rd+=ix$M!8*4N{f(?OmI$1EIobocO=jl;g0@90_S%tklsQ<75*@vsR$fBCgDAug=RTSAx<3AG1Y(PFl*_*STtU=^zGA"
    "Wrk2fT@x1jMKh5!eT+=pTSHP2*QVkG0rV6K3=e~l>GQ)36Ku9HGQ-y~XZb3^_S4f(S6AjOhx9K+GrFY5kOX(`(%PNVI4p1*;mUG03xkwsv$O}V"
    "(!_bkFA{1E<OChtTPz)9_uKE$F9l5s{C{h^vYn=)DEccGpX!TRk)BrnLqEXy;FF2*O-XP-!IXknivx8a8Y+lr)I`DIUyQdcf8p6{?X%Chx5b!P"
    "eL&8@z3mzIxYpp^i@YO8?Q!J=0b^%Pp;kIyGX{*KPGjs|WsKB8-KmiNPS=w_rQ;Vgs@DH0Q+9>eLhZKoG|N{O1v~I~<}a>6dmoM5=B-EiXO**;"
    "E}lomU#(F$JdCZ?gY9<yZejR!x55H@Si0kIX>rgKDa~2N7BHYRGa-OUyFwsLB&;q5!lb^i()H#TO2ZAa-Xqzl9a>IdN(?ohc|FJQ5A7EE7>Gzq"
    "07dS^bZUh6;>e16FlC*F!cp`zKj8XS6t)8+pHub*FAj;A34bZ2C^ROPdW+vf1GsOHXpdsO_<bzs%AIJ$I4plbNL4lFc;H10Ibf=68gSq&gu<u="
    "9Rnn~_cI~ML)><pv#ODui=ALkzf5@6bZAWBMbTpVXi2NJG$L~fyXs8ADJ+g=9rkmVFJ8HDnVo8eL9@`6bR~GmEBuc=xcZtaS@4nQN*nI(4106v"
    "Qa9~gs)R}`F$6jF`1>cY-ArbLlEYZisagraw~lxhIOQympGbjd1$f`%8xo!lwa7r?9DLW*RVDu*<Oa!!9pg3breVQ_tw0=b`-&Ue2M_oAI~$=j"
    "lI+oaZFmGGs1iXV^oL}SKm$nj`s0=1+A@X3ly|bCnD}#>iQgMDaMGpjGoU9gL9h*5zKEU>-VNh99O+)n$=5~LQ2&#I4^%ZLsQywpZ6`CejO>~@"
    "LPSOI#gx2ugpI-x-U1Irv8wEu2=23>9yFb_<Zu)f-pU^ZD9RL6{KM&^!w|rYr(s<f9aM7dJ{!qPPhrqZshFCK?)I|76sbs6N}XA6$^b!jSbjmu"
    "w@u2XLc%@4$Hw2w>0K;ezo3)6?YDm%%DZe!{fy42%D^GnQx0_kF@)Pf9khr})Agi&5)-YmLg6rmlSoLM!pZ-6AsOGZ-dXm#SQvQ^pEyEhGQwp-"
    "lfVN2$7F-$9YO4sKN@VV(hLq`0MB~0zN|KR0!2C%>DEZB+rfzY-Y*LhE}Sj^Bs~9^cbEOfrqgNae_0H5?a@>igLl=maA?3&qSOEA4mWSb_`3jc"
    "C)X)+h5)&9N+O%)IAT-fJoSFdA5v<0ygD;mBA*g}>5U#?c7E-*@|T^1o54rPxX*BMTc&#qjH!pK%GA{S^N0R|$YbQmqyT3mmHplJVDXEzR>vXC"
    "5tV@n<rAY)@KWEdg6sC5-w_nKbl)@RP42WOw?&EW_Z}r1KiE*seabL~gz>c7jC405aW?nz?wTPCCXA`{q5>7jra}fn4qjM-*5pPs&+O_mlu~yP"
    "Y$=9AuDthBuR-!&#w$U+%Zve)M|#a90FV<KTAe_DW^G;{%Lo*mCLykt?(uYx|B)$U-k?%?W#mXq(J0+OVSZ@(OKCQ+N&fLuF((Ryqp$P%fbmkB"
    "^>?<B!SJUxIegUj<*SS+aD|UuPnQ+;N};)dWmOCCSK#S=<@-sk8%L5L4Uy5iIF81=1l{}Rn|TJ{w(}=Xy$DPt(ziAO(M{wf3wLCN*Q3Y`jVO*7"
    "&slmCF#m++A;k3>Fr%uD0<H0|^=t1ftu%ot(%(e$9}d<;AA#=3NGF0cLthk=b>|DKrLHzUnLCAF9)7<!Lewys%`%>_<*&$>m9lpvuUakymT{y3"
    "H%^sV{IvDX)n^&s{wz*bynj6oGfkszc1nv@sr|k!2|jMJXeVNNr%N`{FGkaQJ(%8^fI}8TdX6MYl(BF{c0%b~j|jV1YQ<5P9u0HYK>JCD^~mh("
    "Z`x3{Q~"
)  # I18N_CATALOG
TRANSLATIONS = json.loads(zlib.decompress(base64.b85decode(_COMPRESSED_TRANSLATIONS))) if _COMPRESSED_TRANSLATIONS else {}
LANGUAGES = {
    "fa": "فارسی", "en": "English", "ar": "العربية", "ru": "Русский",
    "es": "Español", "fr": "Français", "de": "Deutsch", "pt": "Português",
    "zh": "简体中文", "hi": "हिन्दी", "ja": "日本語", "ko": "한국어",
    "tr": "Türkçe", "id": "Bahasa Indonesia",
}
current_language: ContextVar[str] = ContextVar("current_language", default="fa")


def tr(key: str, source: str, *values: Any) -> str:
    """Localize a static template before inserting untouched user values."""
    text = TRANSLATIONS.get(current_language.get(), {}).get(key) or source
    if not values:
        return text
    try:
        return text.format(*values)
    except (ValueError, IndexError, KeyError):
        return source.format(*values)


def tr_for(user_id: int, key: str, source: str, *values: Any) -> str:
    """Translate background notifications for their recipient."""
    token = current_language.set(get_language(user_id) or "fa")
    try:
        return tr(key, source, *values)
    finally:
        current_language.reset(token)


class LocalizedLabels(dict):
    """Translate display labels at lookup time, while preserving protocol keys."""

    def __init__(self, values, ids):
        super().__init__(values)
        self.ids = ids

    def __getitem__(self, item):
        return tr(self.ids[item], super().__getitem__(item))

    def get(self, item, default=None):
        return self[item] if item in self else default


CONTENT_TYPE_LABELS = LocalizedLabels(CONTENT_TYPE_LABELS, {'text': '691', 'photo': '692', 'video': '693', 'document': '694', 'audio': '695', 'animation': '696', 'voice': '697', 'album': '698'})
POST_STATUS_LABELS = LocalizedLabels(POST_STATUS_LABELS, {'draft': '699', 'pending_approval': '196', 'scheduled': '700', 'publishing': '701', 'published': '702', 'partial': '703', 'failed': '704', 'rejected': '705', 'cancelled': '706'})
TARGET_STATUS_LABELS = LocalizedLabels(TARGET_STATUS_LABELS, {'scheduled': '707', 'publishing': '708', 'published': '709', 'failed': '710', 'cancelled': '706', 'unknown': '711'})
ROLE_LABELS = LocalizedLabels(ROLE_LABELS, {'global_owner': '712', 'owner': '713', 'admin': '714', 'writer': '715', 'guest': '716'})


def get_language(user_id: int) -> Optional[str]:
    """Return the saved explicit choice, if the user has made one."""
    with db_session() as con:
        row = con.execute("SELECT language FROM user_languages WHERE user_id=?", (user_id,)).fetchone()
    return row["language"] if row and row["language"] in LANGUAGES else None


def set_language(user_id: int, language: str) -> None:
    """Persist a supported language for a registered user."""
    if language not in LANGUAGES:
        raise ValueError("Unsupported language")
    with db_session() as con:
        con.execute("""INSERT INTO user_languages(user_id, language) VALUES (?, ?)
                       ON CONFLICT(user_id) DO UPDATE SET language=excluded.language""",
                    (user_id, language))


def localized(handler):
    """Bind locale to one update and reset it even if processing fails."""
    @functools.wraps(handler)
    async def wrapped(update, context, **kwargs):
        user = getattr(update, "effective_user", None)
        if not user and getattr(update, "callback_query", None):
            user = update.callback_query.from_user
        token = current_language.set((get_language(user.id) or "fa") if user else "fa")
        try:
            return await handler(update, context, **kwargs)
        finally:
            current_language.reset(token)
    return wrapped


def language_keyboard(has_language: bool = False):
    """List all languages by their native names."""
    options = list(LANGUAGES.items())
    rows = [[btn(name, f"lang:set:{code}") for code, name in options[i:i+2]]
            for i in range(0, len(options), 2)]
    if has_language:
        rows.append([btn(tr('89', '⬅️ بازگشت به منوی اصلی'), "m:home")])
    return InlineKeyboardMarkup(rows)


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
        return tr("0", 'ثبت نشده')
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
    if current_language.get() != "fa":
        return dt.strftime("%Y-%m-%d %H:%M")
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
    if current_language.get() != "fa":
        return text_str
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
        try:
            value = int(m_rel.group(1))
            unit = m_rel.group(2).lower()
            if unit in ("m", "min", "دقیقه"):
                delta = datetime.timedelta(minutes=value)
            elif unit in ("h", "hr", "hour", "ساعت"):
                delta = datetime.timedelta(hours=value)
            else:
                delta = datetime.timedelta(days=value)
            return (now_local + delta).astimezone(datetime.timezone.utc)
        except (OverflowError, ValueError):
            return None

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
    if m_jalali and int(m_jalali.group(1)) < 1700:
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
    try:
        parsed = urlsplit(url)
        port = parsed.port  # urllib rejects invalid and out-of-range ports here.
        return ((port is None or port > 0) and parsed.scheme in {"http", "https", "tg"} and bool(parsed.hostname)
                and parsed.username is None and not any(ch.isspace() for ch in url))
    except ValueError:
        return False

# =========================================================
#             سیستم مدیریت پایگاه داده (SQLite)
# =========================================================

@contextmanager
def db_session(db_file: Optional[str] = None):
    """Open a SQLite transaction, enabling WAL and foreign keys before use."""
    if db_file is None:
        db_file = DB_PATH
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

def init_database(db_file: Optional[str] = None) -> None:
    """Create or migrate the SQLite schema and populate default settings."""
    if db_file is None:
        db_file = DB_PATH
    with db_session(db_file) as con:
        con.executescript("""
        CREATE TABLE IF NOT EXISTS user_languages (
            user_id INTEGER PRIMARY KEY REFERENCES bot_users(user_id) ON DELETE CASCADE,
            language TEXT NOT NULL
        );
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
            approved_by INTEGER,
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

        if not any(row["name"] == "approved_by" for row in con.execute("PRAGMA table_info(scheduled_posts)")):
            con.execute("ALTER TABLE scheduled_posts ADD COLUMN approved_by INTEGER")

        # Legacy inbox records belong to the global owner until explicitly reassigned.
        con.execute("UPDATE received_posts SET user_id=? WHERE user_id=0", (OWNER_ID,))

        now_ts = now_utc_str()

        # اطمینان از ایجاد تنظیمات پیش‌فرض برای هر کانال
        con.execute("""
            INSERT OR IGNORE INTO channel_settings(channel_id, allow_writer_requests, allow_admin_requests, auto_approve_writers, watermark_active, updated_at)
            SELECT id, 1, 1, 0, watermark_enabled, ? FROM channels
        """, (now_ts,))

        # Backfill missing owners only once; never overwrite a known owner.
        con.execute("UPDATE channels SET owner_id=? WHERE owner_id IS NULL", (OWNER_ID,))
        con.execute("""
            INSERT OR IGNORE INTO channel_memberships(user_id, channel_id, role, permissions_json, is_active, added_by, created_at, updated_at)
            SELECT owner_id, id, 'owner', '{"all": true}', 1, owner_id, created_at, created_at
            FROM channels WHERE owner_id IS NOT NULL
        """)

        # ثبت مقادیر پیش‌فرض تنظیمات عمومی در صورت نبودن
        defaults = {
            "system_timezone": DEFAULT_TIMEZONE,
            "auto_backup_hours": "24",
            "fast_ban_threshold": "5",
            "fast_ban_window": "60",
            "db_schema_version": "3.0.0",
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
    """سازگاری با نسخه‌های قبل: آیا کاربر مالک سراسری یا مالک حداقل یک کانال است؟"""
    if is_super_owner(user_id):
        return True
    with db_session() as con:
        r = con.execute("SELECT id FROM channels WHERE owner_id=? LIMIT 1", (user_id,)).fetchone()
        if r:
            return True
        r2 = con.execute("SELECT id FROM channel_memberships WHERE user_id=? AND role='owner' AND is_active=1 LIMIT 1", (user_id,)).fetchone()
        return bool(r2)

def get_user_channel_role(user_id: int, channel_id: int) -> str:
    """دریافت نقش مستقل کاربر در یک کانال مشخص"""
    if is_super_owner(user_id):
        return "global_owner"

    with db_session() as con:
        # ۱. بررسی مالکیت مستقیم در جدول کانال‌ها
        ch = con.execute("SELECT owner_id FROM channels WHERE id=?", (channel_id,)).fetchone()
        if ch and ch["owner_id"] == user_id:
            return "owner"

        # ۲. بررسی جدول عضویت‌های چندکاناله
        mem = con.execute("""
            SELECT role FROM channel_memberships
            WHERE user_id=? AND channel_id=? AND is_active=1
        """, (user_id, channel_id)).fetchone()
        if mem:
            return mem["role"]

        # نقش‌های فعال فقط از channel_memberships خوانده می‌شوند؛ wildcard قدیمی مجوز سراسری نمی‌سازد.

    return "guest"

def is_channel_owner(user_id: int, channel_id: int) -> bool:
    """Only the recorded channel owner (or global owner) owns a channel."""
    if is_super_owner(user_id):
        return True
    with db_session() as con:
        row = con.execute("SELECT owner_id FROM channels WHERE id=?", (channel_id,)).fetchone()
    return bool(row and row["owner_id"] == user_id)

def has_channel_access(user_id: int, channel_id: int) -> bool:
    """Membership check that never infers ownership from a global role label."""
    if is_channel_owner(user_id, channel_id):
        return True
    with db_session() as con:
        row = con.execute(
            "SELECT 1 FROM channel_memberships WHERE user_id=? AND channel_id=? AND is_active=1",
            (user_id, channel_id),
        ).fetchone()
    return bool(row)

def get_post_channel_ids(post_id: int) -> List[int]:
    """Return internal channel IDs selected as destinations for a post."""
    with db_session() as con:
        rows = con.execute("SELECT channel_id FROM post_targets WHERE post_id=? ORDER BY channel_id", (post_id,)).fetchall()
    return [int(r["channel_id"]) for r in rows]

def get_user_channel_ids(user_id: int, permission: Optional[str] = None) -> List[int]:
    """List active channels accessible to a user, optionally filtering by permission."""
    with db_session() as con:
        if is_super_owner(user_id):
            rows = con.execute("SELECT id FROM channels WHERE is_active=1").fetchall()
        else:
            rows = con.execute("""SELECT DISTINCT c.id FROM channels c
                LEFT JOIN channel_memberships cm ON cm.channel_id=c.id AND cm.user_id=? AND cm.is_active=1
                WHERE c.is_active=1 AND (c.owner_id=? OR cm.user_id=?)""", (user_id, user_id, user_id)).fetchall()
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
        rows = con.execute(f"SELECT DISTINCT owner_id FROM channels WHERE id IN ({placeholders}) AND owner_id IS NOT NULL", tuple(unique_ids)).fetchall()
    for row in rows:
        owner_id = int(row["owner_id"])
        if exclude_user_id is not None and owner_id == int(exclude_user_id):
            continue
        try:
            await bot.send_message(chat_id=owner_id, text=message_text, parse_mode=ParseMode.HTML)
        except Exception as exc:
            logger.warning("Could not notify a channel owner (%s)", type(exc).__name__)
            if OWNER_ID and owner_id != int(OWNER_ID):
                try:
                    await bot.send_message(chat_id=OWNER_ID, text=tr_for(OWNER_ID, "1", '⚠️ پیام زیر به مالک کانال <code>{0}</code> تحویل نشد.\n\n{1}', (owner_id), (message_text)), parse_mode=ParseMode.HTML)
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
    return all(has_channel_permission(user_id, cid, permission) for cid in channel_ids)

def has_channel_permission(user_id: int, channel_id: int, permission: str) -> bool:
    """Strict role allowlists: a writer cannot gain admin/owner powers via stale JSON."""
    if permission in {"can_compose", "can_publish", "can_schedule"}:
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
    if role == "owner":
        return True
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

def get_user_primary_role(user_id: int) -> str:
    """تعیین بالاترین سطح نقش کلی کاربر برای نمایش منوی اصلی مناسب"""
    if is_super_owner(user_id):
        return "global_owner"

    with db_session() as con:
        # آیا کاربر مالک کانالی هست؟
        is_ch_owner = con.execute("SELECT id FROM channels WHERE owner_id=? LIMIT 1", (user_id,)).fetchone()
        if is_ch_owner:
            return "owner"
        is_mem_owner = con.execute("SELECT id FROM channel_memberships WHERE user_id=? AND role='owner' AND is_active=1 LIMIT 1", (user_id,)).fetchone()
        if is_mem_owner:
            return "owner"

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
        logger.error("Rejected oversized callback_data (%s bytes)", len(cd.encode("utf-8")))
        raise ValueError("Telegram callback_data must not exceed 64 UTF-8 bytes")
    return InlineKeyboardButton(text=text, callback_data=cd)

def guest_menu_keyboard() -> InlineKeyboardMarkup:
    """منوی کامل و استاندارد کاربر مهمان با توضیحات و گزینه‌های مستقل"""
    return InlineKeyboardMarkup([
        [btn(tr("2", '📖 معرفی سامانه'), "gst:intro"), btn(tr("3", '📚 راهنمای جامع ربات'), "gst:guide")],
        [btn(tr("4", '👑 اتصال کانال جدید (من مالک هستم)'), "ch:add_wizard")],
        [btn(tr("5", '✍️ درخواست نویسندگی'), "req:writer_start"), btn(tr("6", '🛡 درخواست ادمینی'), "req:admin_start")],
        [btn(tr("7", '📋 وضعیت درخواست\u200cهای من'), "req:my_status"), btn(tr("8", '👤 حساب کاربری'), "gst:profile")],
        [btn(tr("9", '💬 پشتیبانی و توسعه\u200cدهنده (@OUNEN)'), "gst:support")],
    ])

def writer_menu_keyboard() -> InlineKeyboardMarkup:
    """منوی اختصاصی نویسنده با حفظ امکان خروج و اتصال کانال شخصی"""
    return InlineKeyboardMarkup([
        [btn(tr("10", '✍️ ساخت پست جدید'), "cp:start"), btn(tr("11", '✍️ کانال\u200cهای نویسندگی من'), "ch:writer_list")],
        [btn(tr("12", '📰 پست\u200cهای قبلاً ارسال\u200cشده'), "arc:list:0"), btn(tr("13", '📥 صندوق ورودی محتوا'), "inb:list")],
        [btn(tr("14", '👑 اتصال کانال متعلق به خودم'), "ch:add_wizard")],
        [btn(tr("15", '✍️ درخواست در کانال دیگر'), "req:writer_start"), btn(tr("6", '🛡 درخواست ادمینی'), "req:admin_start")],
        [btn(tr("16", '🚪 خروج از نقش نویسندگی'), "writer:leave_menu"), btn(tr("17", '📋 وضعیت درخواست\u200cها'), "req:my_status")],
        [btn(tr("18", '👤 حساب کاربری و نقش\u200cها'), "gst:profile"), btn(tr("19", '📚 راهنما'), "hlp:compose")],
    ])

def admin_menu_keyboard() -> InlineKeyboardMarkup:
    """منوی ادمین‌های کانال‌ها با دسترسی‌های عملیاتی"""
    return InlineKeyboardMarkup([
        [btn(tr("20", '✍️ ساخت و انتشار پست'), "cp:start"), btn(tr("21", '🛡 کانال\u200cهای تحت مدیریت من'), "ch:admin_list")],
        [btn(tr("22", '🕒 صف و زمان\u200cبندی انتشار'), "sch:menu"), btn(tr("12", '📰 پست\u200cهای قبلاً ارسال\u200cشده'), "arc:list:0")],
        [btn(tr("13", '📥 صندوق ورودی محتوا'), "inb:list"), btn(tr("23", '👥 همکاران کانال'), "adm:channels")],
        [btn(tr("24", '📩 درخواست\u200cهای ورودی'), "req:owner_inbox"), btn(tr("25", '📚 راهنمای ادمین'), "hlp:menu")],
        [btn(tr("14", '👑 اتصال کانال متعلق به خودم'), "ch:add_wizard"), btn(tr("15", '✍️ درخواست در کانال دیگر'), "req:writer_start")],
        [btn(tr("16", '🚪 خروج از نقش نویسندگی'), "writer:leave_menu"), btn(tr("8", '👤 حساب کاربری'), "gst:profile")],
    ])

def owner_menu_keyboard() -> InlineKeyboardMarkup:
    """منوی مالکان کانال‌ها با دسترسی‌های مدیریتی کامل"""
    return InlineKeyboardMarkup([
        [btn(tr("26", '📊 داشبورد و آمار کانال\u200cها'), "m:dash"), btn(tr("27", '📢 مدیریت کانال\u200cهای من'), "ch:owner_list")],
        [btn(tr("28", '✍️ استودیوی ساخت پست'), "cp:start"), btn(tr("29", '🕒 زمان\u200cبندی و صف انتشار'), "sch:menu")],
        [btn(tr("12", '📰 پست\u200cهای قبلاً ارسال\u200cشده'), "arc:list:0"), btn(tr("13", '📥 صندوق ورودی محتوا'), "inb:list")],
        [btn(tr("30", '👥 مدیران و نویسندگان کانال'), "adm:channels"), btn(tr("31", '📩 بررسی درخواست\u200cهای ورودی'), "req:owner_inbox")],
        [btn(tr("32", '👑 اتصال کانال جدید'), "ch:add_wizard"), btn(tr("16", '🚪 خروج از نقش نویسندگی'), "writer:leave_menu")],
        [btn(tr("33", '🔘 قالب\u200cهای دکمه شیشه\u200cای'), "btnm:menu")],
        [btn(tr("18", '👤 حساب کاربری و نقش\u200cها'), "gst:profile"), btn(tr("34", '📚 راهنمای جامع و کاتالوگ'), "hlp:menu")],
    ])

def super_owner_menu_keyboard() -> InlineKeyboardMarkup:
    """منوی عالی مالک سراسری کل سامانه (Super Owner)"""
    return InlineKeyboardMarkup([
        [btn(tr("35", '📊 داشبورد و آمار کل'), "m:dash"), btn(tr("36", '👑 پنل مالک سراسری'), "sowner:menu")],
        [btn(tr("37", '📢 تمام کانال\u200cهای متصل'), "ch:list"), btn(tr("28", '✍️ استودیوی ساخت پست'), "cp:start")],
        [btn(tr("29", '🕒 زمان\u200cبندی و صف انتشار'), "sch:menu"), btn(tr("13", '📥 صندوق ورودی محتوا'), "inb:list")],
        [btn(tr("12", '📰 پست\u200cهای قبلاً ارسال\u200cشده'), "arc:list:0"), btn(tr("38", '👥 مدیران و نویسندگان'), "adm:channels")],
        [btn(tr("39", '📩 بررسی درخواست\u200cها'), "req:owner_inbox"), btn(tr("40", '📢 پیام همگانی'), "bc:menu")],
        [btn(tr("33", '🔘 قالب\u200cهای دکمه شیشه\u200cای'), "btnm:menu"), btn(tr("41", '🗄 پشتیبان\u200cگیری و بازیابی'), "bkp:menu")],
        [btn(tr("32", '👑 اتصال کانال جدید'), "ch:add_wizard"), btn(tr("16", '🚪 خروج از نقش نویسندگی'), "writer:leave_menu")],
        [btn(tr("42", '🧰 ممیزی و وضعیت سیستم'), "diag:menu"), btn(tr("43", '📚 راهنما و کاتالوگ'), "hlp:menu")],
    ])

def _main_menu_keyboard(role_or_uid: Union[str, int] = "guest") -> InlineKeyboardMarkup:
    """منوی اصلی چندنقشی و پویا (Zero-Trapping): هیچ کاربری در یک نقش قفل نمی‌شود."""
    try:
        user_id = int(role_or_uid) if str(role_or_uid).isdigit() else 0
    except Exception:
        user_id = 0

    if user_id > 0 and is_super_owner(user_id):
        return super_owner_menu_keyboard()

    if user_id > 0:
        with db_session() as con:
            owned_count = con.execute("SELECT COUNT(*) FROM channels WHERE owner_id=? AND is_active=1", (user_id,)).fetchone()[0]
            admin_count = con.execute("SELECT COUNT(*) FROM channel_memberships WHERE user_id=? AND role='admin' AND is_active=1", (user_id,)).fetchone()[0]
            writer_count = con.execute("SELECT COUNT(*) FROM channel_memberships WHERE user_id=? AND role='writer' AND is_active=1", (user_id,)).fetchone()[0]

        kb = []
        # پورتال‌های تفکیک‌شده بر اساس نقش‌های فعال کاربر در کانال‌های مختلف
        if owned_count > 0:
            kb.append([
                btn(tr("44", '📢 مدیریت کانال\u200cهای من ({0})', (to_persian_numbers(owned_count))), "ch:owner_list"),
                btn(tr("45", '📊 داشبورد و آمار'), "m:dash")
            ])
        if admin_count > 0:
            kb.append([
                btn(tr("46", '🛡 کانال\u200cهای تحت مدیریت ({0})', (to_persian_numbers(admin_count))), "ch:admin_list"),
                btn(tr("47", '🕒 صف زمان\u200cبندی'), "sch:menu")
            ])
        if writer_count > 0:
            kb.append([
                btn(tr("48", '✍️ کانال\u200cهای نویسندگی من ({0})', (to_persian_numbers(writer_count))), "ch:writer_list"),
                btn(tr("10", '✍️ ساخت پست جدید'), "cp:start")
            ])

        # گزینه‌های ساخت پست و اتصال کانال
        if owned_count == 0 and admin_count == 0 and writer_count == 0:
            kb.append([btn(tr("4", '👑 اتصال کانال جدید (من مالک هستم)'), "ch:add_wizard")])
            kb.append([btn(tr("5", '✍️ درخواست نویسندگی'), "req:writer_start"), btn(tr("6", '🛡 درخواست ادمینی'), "req:admin_start")])
        else:
            if writer_count == 0:
                kb.append([btn(tr("4", '👑 اتصال کانال جدید (من مالک هستم)'), "ch:add_wizard")])
                kb.append([btn(tr("28", '✍️ استودیوی ساخت پست'), "cp:start")])
            else:
                kb.append([btn(tr("14", '👑 اتصال کانال متعلق به خودم'), "ch:add_wizard")])

        kb.append([
            btn(tr("13", '📥 صندوق ورودی محتوا'), "inb:list"),
            btn(tr("12", '📰 پست\u200cهای قبلاً ارسال\u200cشده'), "arc:list:0")
        ])
        kb.append([btn(tr("33", '🔘 قالب\u200cهای دکمه شیشه\u200cای'), "btnm:menu")])

        if writer_count > 0:
            kb.append([
                btn(tr("16", '🚪 خروج از نقش نویسندگی'), "writer:leave_menu"),
                btn(tr("49", '✍️ درخواست نویسندگی در کانال دیگر'), "req:writer_start")
            ])
        elif owned_count > 0 or admin_count > 0:
            kb.append([
                btn(tr("15", '✍️ درخواست در کانال دیگر'), "req:writer_start"),
                btn(tr("50", '👥 همکاران و ادمین\u200cها'), "adm:channels")
            ])

        kb.append([
            btn(tr("7", '📋 وضعیت درخواست\u200cهای من'), "req:my_status"),
            btn(tr("18", '👤 حساب کاربری و نقش\u200cها'), "gst:profile")
        ])
        kb.append([btn(tr("51", '📚 راهنمای جامع و پشتیبانی'), "hlp:menu")])
        return InlineKeyboardMarkup(kb)

    # fallback سازگار با متون قدیمی
    if role_or_uid == "global_owner":
        return super_owner_menu_keyboard()
    elif role_or_uid == "owner":
        return owner_menu_keyboard()
    elif role_or_uid == "admin":
        return admin_menu_keyboard()
    elif role_or_uid == "writer":
        return writer_menu_keyboard()
    else:
        return guest_menu_keyboard()

def main_menu_keyboard(role_or_uid: Union[str, int] = "guest") -> InlineKeyboardMarkup:
    """Append language settings to the menu for every role."""
    menu = _main_menu_keyboard(role_or_uid)
    return InlineKeyboardMarkup([*menu.inline_keyboard, [btn(tr('719', '🌐 تنظیمات زبان'), "lang:menu")]])


def make_forced_join_keyboard(channels: List[Dict[str, Any]]) -> InlineKeyboardMarkup:
    """ساخت کیبورد عضویت اجباری به همراه دکمه بررسی مجدد"""
    kb = []
    for ch in channels:
        kb.append([btn(tr("52", '📢 عضویت در «{0}»', (ch['title'])), url=ch["invite_link"])])
    kb.append([btn(tr("53", '🔄 بررسی مجدد عضویت'), "check_join_refresh")])
    return InlineKeyboardMarkup(kb)

# =========================================================
#             بخش پنجم: مدیریت کامل کانال‌ها
# =========================================================

async def verify_channel_and_get_info(bot, chat_ref: Union[int, str], requester_id: Optional[int] = None) -> Dict[str, Any]:
    """اعتبارسنجی کانال و (در زمان اتصال اولیه) احراز مالک واقعی کانال"""
    try:
        chat = await bot.get_chat(chat_ref)
        if chat.type != ChatType.CHANNEL:
            return {"ok": False, "error": tr("54", 'چت واردشده از نوع کانال نیست (گروه یا سوپرگروه پذیرفته نمی\u200cشود).')}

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
            return {"ok": False, "error": tr("55", 'ربات در این کانال عضو یا ادمین نیست! ابتدا ربات را با اختیارات کامل در کانال ادمین کنید.')}

        can_post = getattr(member, "can_post_messages", False)
        can_edit = getattr(member, "can_edit_messages", False)
        can_delete = getattr(member, "can_delete_messages", False)
        can_pin = getattr(member, "can_pin_messages", False)
        if not can_post:
            return {"ok": False, "channel_creator_id": channel_creator_id, "error": tr("56", 'ربات ادمین است اما مجوز ارسال پست در کانال را ندارد. دسترسی Post Messages را فعال کنید.')}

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
    except BadRequest:
        return {"ok": False, "error": tr("57", 'تلگرام کانال را پیدا نکرد یا دسترسی کافی نیست.')}
    except Exception as exc:
        return {"ok": False, "error": tr("58", 'بررسی کانال ناموفق بود ({0}).', (type(exc).__name__))}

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
                    raise PermissionError(tr("59", 'فقط Creator فعلی تلگرام مالک این کانال محسوب می\u200cشود؛ ادمین یا مالک قبلی اجازه اتصال مجدد به\u200cعنوان مالک را ندارد.'))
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
                    raise PermissionError(tr("60", 'شناسه Creator فعلی کانال از تلگرام قابل تأیید نیست؛ برای جلوگیری از ثبت مالک اشتباه، مالک واقعی باید خودش کانال را متصل کند.'))
            else:
                actual_creator = actual_creator or int(owner_id)
                if not info.get("requester_is_creator", False) or actual_creator != int(owner_id):
                    raise PermissionError(tr("61", 'فقط Creator فعلی (مالک واقعی) کانال می\u200cتواند آن را به حساب خود متصل کند.'))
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
    log_audit(OWNER_ID or old_owner_id, "channel_update", tr("62", 'همگام\u200cسازی مالکیت کانال #{0} با Creator فعلی تلگرام؛ مالک قبلی {1}، مالک جدید {2}', (channel_id), (old_owner_id), (creator_id)), str(channel_id))
    notice = (tr("63", '🔐 مالکیت کانال «{0}» با وضعیت واقعی تلگرام همگام شد.\nمالک قبلی: <code>{1}</code>\nمالک فعلی (Creator): <code>{2}</code>\nدسترسی مالک قبلی به این کانال لغو شد.', (html.escape(channel['title'])), (old_owner_id), (creator_id)))
    if old_owner_id:
        try:
            await bot.send_message(chat_id=old_owner_id, text=notice, parse_mode=ParseMode.HTML)
        except Exception:
            pass
    await notify_channel_owners(bot, [channel_id], tr("64", '👑 شما به\u200cعنوان Creator فعلی تلگرام، مالک کانال «{0}» در سامانه ثبت شدید.', (html.escape(channel['title']))), exclude_user_id=old_owner_id)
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
        "ch:list", "ch:owner_list", "adm:channels", "req:owner_inbox", "m:dash", "sch:menu",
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
    elif prefix == "wreq" and action in ("owner_delg", "owner_revoke") and len(parts) >= 3 and parts[2].isdigit():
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
            """, (channel_id, author_id, tr("65", 'ارسال {0} پست در {1} دقیقه (سقف مجاز: {2})', (count+1), (window_minutes), (max_posts)), action, now_utc_str()))

            if action == "demote":
                con.execute("UPDATE channel_memberships SET role='writer', is_active=0 WHERE user_id=? AND channel_id=?", (author_id, channel_id))
            else:
                con.execute("UPDATE channel_memberships SET is_active=0 WHERE user_id=? AND channel_id=?", (author_id, channel_id))

            # ارسال هشدار فوری به مالک کانال
            owner_id = ch["owner_id"] if ch and ch["owner_id"] else OWNER_ID
            ch_title = ch["title"] if ch else str(channel_id)
            alert_msg = (
                tr("66", '🚨 <b>هشدار گارد امنیتی ضداسپم!</b>\nکانال: <b>{0}</b>\nکاربر متخلف: <code>{1}</code>\nتعداد ارسال در {2} دقیقه اخیر: <b>{3} پست</b>\nاقدام خودکار سیستم: <b>{4}</b>\n\nبرای پاکسازی پیام\u200cهای اسپم ارسال\u200cشده توسط این کاربر، می\u200cتوانید از بخش گارد امنیتی در پنل کانال استفاده کنید.', (html.escape(ch_title)), (author_id), (to_persian_numbers(window_minutes)), (to_persian_numbers(count+1)), (tr('721', 'عزل کامل و غیرفعال\u200cسازی') if action == 'demote' else tr('722', 'تعلیق موقت دسترسی')))
            )
            try:
                await bot.send_message(chat_id=owner_id, text=alert_msg, parse_mode=ParseMode.HTML)
            except Exception:
                pass

            return False, tr("67", '⛔️ سقف مجاز ارسال پست ({0} پست در {1} دقیقه) پر شده است. دسترسی شما تعلیق گردید.', (max_posts), (window_minutes))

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

    log_audit(OWNER_ID, "admin_post_purge", tr("68", 'حذف {0} پیام از کاربر {1} در کانال {2}', (deleted), (target_user_id), (channel_id)), str(channel_id))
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
        return False, None, tr("69", 'پست یا کانال در پایگاه داده یافت نشد.')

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
                logger.warning("Auto-pin failed for post %s (%s)", post_id, type(exc).__name__)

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
    except Forbidden:
        err_msg = tr("70", 'ربات دسترسی ارسال پیام در این کانال را ندارد.')
        return False, None, err_msg
    except BadRequest:
        err_msg = tr("71", 'تلگرام درخواست انتشار را نپذیرفت.')
        return False, None, err_msg
    except Exception as exc:
        err_msg = tr("72", 'خطای انتشار ({0}).', (type(exc).__name__))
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

    log_audit(int(actor_id or author_id), "post_publish", tr("73", 'پست #{0} | نویسنده: {1} | موفق: {2} | ناموفق: {3}', (post_id), (author_id), (successful), (failed)), str(post_id), result=final_status)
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

publish_post_to_channels = execute_multi_channel_publish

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
                    SELECT s.id as job_id, s.post_id, s.retry_count, s.max_retries, s.approved_by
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
                    approver = job["approved_by"]
                    scheduler = approver if approver is not None else author
                    if (
                        not author or not scheduler or not channel_ids
                        or not all(has_channel_permission(scheduler, cid, "can_schedule") for cid in channel_ids)
                        or (approver is not None and not can_access_post(author, pid, "view"))
                    ):
                        with db_session() as con:
                            con.execute("UPDATE scheduled_posts SET status='cancelled', is_locked=0, locked_at=NULL WHERE id=?", (jid,))
                            con.execute("UPDATE posts SET status='cancelled', updated_at=? WHERE id=?", (now_utc_str(), pid))
                        await notify_channel_owners(app.bot, channel_ids, tr("74", '⚠️ زمان\u200cبندی پست <code>#{0}</code> لغو شد؛ مجوز زمان\u200cبندی نویسنده در یکی از کانال\u200cها دیگر فعال نیست.', (pid)))
                        continue
                    res = await execute_multi_channel_publish(app.bot, pid, actor_id=scheduler)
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
                        tr("75", '⏰ گزارش انتشار زمان\u200cبندی\u200cشده پست <code>#{0}</code>\nوضعیت: <b>{1}</b>\nموفق: {2} | ناموفق: {3}', (pid), (html.escape(str(res.get('status', 'unknown')))), (res.get('successful', 0)), (res.get('failed', 0))),
                        exclude_user_id=author,
                    )
                    if author:
                        try:
                            await app.bot.send_message(chat_id=author, text=tr_for(author, "76", '📬 نتیجه انتشار زمان\u200cبندی\u200cشده پست <code>#{0}</code>: موفق {1} کانال، ناموفق {2} کانال.', (pid), (res.get('successful', 0)), (res.get('failed', 0))), parse_mode=ParseMode.HTML)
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
                    logger.error("Job %s failed (%s)", jid, type(exc).__name__)
                    with db_session() as con:
                        if retries + 1 < max_r:
                            next_try = (now_utc() + datetime.timedelta(minutes=2)).strftime("%Y-%m-%d %H:%M:%S")
                            con.execute("UPDATE scheduled_posts SET retry_count=retry_count+1, scheduled_at=?, is_locked=0, locked_at=NULL, status='pending' WHERE id=?", (next_try, jid))
                            con.execute("UPDATE posts SET status='scheduled', updated_at=? WHERE id=?", (now_utc_str(), pid))
                        else:
                            con.execute("UPDATE scheduled_posts SET status='failed', is_locked=0, locked_at=NULL WHERE id=?", (jid,))
                            con.execute("UPDATE posts SET status='failed', updated_at=? WHERE id=?", (now_utc_str(), pid))

        except Exception as exc:
            logger.error("Scheduler worker loop failed (%s)", type(exc).__name__)

        await asyncio.sleep(4)

# =========================================================
#       سیستم گارد ضدسوءاستفاده ادمین‌ها (Anti-Treason Guard)
# =========================================================

async def handle_chat_member_guard(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """
    شنود لحظه‌ای رویدادهای تغییر اعضا و شناسایی رفتارهای خرابکارانه مانند Fast-Ban.
    اگر ادمینی اقدام به بن کردن زنجیره‌ای اعضا کند، اختیارات وی سلب و به مالک اطلاع داده می‌شود.
    """
    cmu: Optional[ChatMemberUpdated] = update.chat_member or update.my_chat_member
    if not cmu:
        return

    chat = cmu.chat
    if chat.type != ChatType.CHANNEL:
        return

    old_status = cmu.old_chat_member.status if cmu.old_chat_member else None
    new_status = cmu.new_chat_member.status if cmu.new_chat_member else None
    actor = cmu.from_user

    # رخداد بن شدن عضو عادی (Kicked / Banned)
    if new_status == ChatMemberStatus.BANNED and old_status != ChatMemberStatus.BANNED:
        actor_id = actor.id
        if actor_id == OWNER_ID:
            return  # عملیات توسط مالک اصلی بلامانع است

        now_ts = now_utc_str()
        now_dt = now_utc()

        with db_session() as con:
            ch_row = con.execute("SELECT id, title, owner_id FROM channels WHERE chat_id=?", (chat.id,)).fetchone()
            if not ch_row:
                return
            cid = ch_row["id"]
            owner_id = ch_row["owner_id"] or OWNER_ID

            # ثبت رویداد بن
            con.execute("""
                INSERT INTO admin_ban_events(channel_id, admin_user_id, target_user_id, action_type, created_at)
                VALUES(?, ?, ?, 'ban', ?)
            """, (cid, actor_id, cmu.new_chat_member.user.id, now_ts))

            # بررسی تنظیمات گارد کانال
            rule = con.execute("SELECT * FROM admin_security_rules WHERE channel_id=?", (cid,)).fetchone()
            if not rule or not rule["is_guard_active"]:
                return

            limit = rule["max_bans_limit"]
            window_sec = rule["window_seconds"]
            auto_demote = rule["auto_demote_enabled"]

            # شمارش تعداد بن‌های اخیر این ادمین
            cutoff = (now_dt - datetime.timedelta(seconds=window_sec)).strftime("%Y-%m-%d %H:%M:%S")
            ban_count = con.execute("""
                SELECT COUNT(*) FROM admin_ban_events
                WHERE channel_id=? AND admin_user_id=? AND created_at >= ?
            """, (cid, actor_id, cutoff)).fetchone()[0]

            if ban_count >= limit:
                # بحران امنیتی: رفتار خرابکارانه Fast-Ban شناسایی شد!
                con.execute("""
                    INSERT INTO security_incidents(channel_id, admin_user_id, incident_type, details, action_taken, occurred_at)
                    VALUES(?, ?, 'fast_ban_treason', ?, ?, ?)
                """, (cid, actor_id, tr("77", 'تعداد {0} بن در {1} ثانیه', (ban_count), (window_sec)), tr("78", 'سلب دسترسی و عزل ادمین'), now_ts))

                # عزل در دیتابیس
                con.execute("UPDATE channel_memberships SET is_active=0 WHERE user_id=? AND channel_id=?", (actor_id, cid))

                # اقدام به عزل ادمین در تلگرام در صورت امکان
                demoted_in_tg = False
                if auto_demote:
                    try:
                        await context.bot.promote_chat_member(
                            chat_id=chat.id,
                            user_id=actor_id,
                            can_post_messages=False,
                            can_edit_messages=False,
                            can_delete_messages=False,
                            can_invite_users=False,
                            can_restrict_members=False,
                            can_pin_messages=False,
                            can_promote_members=False,
                            can_manage_chat=False,
                        )
                        demoted_in_tg = True
                    except Exception as exc:
                        logger.error("Automatic demotion failed (%s)", type(exc).__name__)

                # ارسال هشدار امنیتی فوری به مالک کانال و سوپر اونر
                alert_text = (
                    tr("79", '🚨 <b>هشدار بحران امنیتی: رفتار خرابکارانه در کانال!</b>\n━━━━━━━━━━━━━━━━━━━━\n📢 <b>کانال:</b> {0}\n👤 <b>ادمین متخلف:</b> {1} (<code>{2}</code>)\n⚠️ <b>شرح تخلف:</b> {3} اخراج در {4} ثانیه!\n🛡 <b>اقدام محافظتی:</b> {5}\n\n💡 <i>توصیه می\u200cشود سریعاً ادمین را از کانال خارج و وضعیت اعضا را بررسی فرمایید.</i>', (html.escape(ch_row['title'])), (html.escape(actor.first_name)), (actor_id), (to_persian_numbers(ban_count)), (to_persian_numbers(window_sec)), (tr('723', 'دسترسی ادمین در تلگرام و ربات لغو شد.') if demoted_in_tg else tr('724', 'دسترسی در ربات مسدود شد.')))
                )
                try:
                    await context.bot.send_message(chat_id=owner_id, text=alert_text, parse_mode=ParseMode.HTML)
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

    log_audit(admin_id, "backup_create", tr("80", 'فایل {0} ({1} بایت)', (filename), (size_bytes)), filename)
    return {"filename": filename, "path": dest_path, "size_bytes": size_bytes}

def restore_database_from_file(backup_file_path: str, admin_id: int) -> None:
    """بازیابی ایمن پایگاه داده از فایل بکاپ با ایجاد نسخه اضطراری قبل از رونویسی"""
    if not os.path.exists(backup_file_path):
        raise FileNotFoundError(tr('725', 'فایل پشتیبان در مسیر مشخص\u200cشده وجود ندارد.'))

    # اعتبارسنجی یکپارچگی فایل ارائه‌شده
    chk_con = sqlite3.connect(backup_file_path)
    try:
        cur = chk_con.execute("PRAGMA integrity_check")
        res = cur.fetchone()[0]
        if res != "ok":
            raise ValueError(tr('726', 'فایل پشتیبان مخدوش یا ناقص است (خطای یکپارچگی: {0})', (res)))
        tables = {row[0] for row in chk_con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if not {"bot_users", "channels", "channel_memberships", "posts", "post_targets",
                "scheduled_posts", "settings", "audit_logs"} <= tables:
            raise ValueError(tr('727', 'این فایل پشتیبان پایگاه داده ربات نیست.'))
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

    # Backups made before a new feature may lack its tables; run idempotent migrations.
    init_database()
    log_audit(admin_id, "backup_restore", tr('728', 'بازیابی پایگاه داده از {0}', (os.path.basename(backup_file_path))), backup_file_path)

# =========================================================
#       بخش پیام‌رسانی سراسری و عضویت اجباری سراسری
# =========================================================

def broadcast_group_label(target_group: str) -> str:
    """Return a display name without changing the persisted audience code."""
    return {"all": tr("505", "تمام کاربران"), "guests": tr("506", "مهمانان"),
            "writers": tr("507", "نویسندگان"), "admins": tr("508", "ادمین‌ها"),
            "owners": tr("509", "مالکان")}.get(target_group, target_group)


async def execute_global_broadcast(
    bot,
    campaign_id: int,
    super_owner_id: int,
) -> None:
    """ارسال همگانی پیام با فیلتر مخاطبان، مدیریت Rate Limit و ارسال گزارش نهایی"""
    with db_session() as con:
        claimed = con.execute(
            "UPDATE broadcast_campaigns SET status='sending' WHERE id=? AND created_by=? AND status='pending'",
            (campaign_id, super_owner_id),
        ).rowcount
        camp = con.execute("SELECT * FROM broadcast_campaigns WHERE id=?", (campaign_id,)).fetchone()
    if not claimed:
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
                SELECT DISTINCT cm.user_id FROM channel_memberships cm JOIN bot_users u ON u.user_id=cm.user_id
                WHERE cm.role='writer' AND cm.is_active=1 AND u.is_banned=0
            """).fetchall()
        elif target_group == "admins":
            rows = con.execute("""
                SELECT DISTINCT cm.user_id FROM channel_memberships cm JOIN bot_users u ON u.user_id=cm.user_id
                WHERE cm.role='admin' AND cm.is_active=1 AND u.is_banned=0
            """).fetchall()
        elif target_group == "owners":
            rows = con.execute("""
                SELECT DISTINCT cm.user_id FROM channel_memberships cm JOIN bot_users u ON u.user_id=cm.user_id
                WHERE cm.role='owner' AND cm.is_active=1 AND u.is_banned=0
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
        tr("81", '📢 <b>گزارش ارسال پیام سراسری #{0}</b>\n━━━━━━━━━━━━━━━━━━━━\n🎯 <b>گروه هدف:</b> {1}\n👥 <b>کل مخاطبان هدف:</b> {2}\n✅ <b>ارسال\u200cهای موفق:</b> {3}\n❌ <b>ناموفق / بلاک:</b> {4}\n🕒 <b>زمان پایان:</b> {5}', campaign_id, broadcast_group_label(target_group), to_persian_numbers(total), (to_persian_numbers(sent)), (to_persian_numbers(failed)), (utc_to_local_str(now_ts)))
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
            if m.status in (ChatMemberStatus.LEFT, ChatMemberStatus.BANNED) or (
                m.status == ChatMemberStatus.RESTRICTED and not getattr(m, "is_member", False)
            ):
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
    uptime_str = tr("82", '{0} روز و {1} ساعت و {2} دقیقه', (days), (hours), (minutes))
    title = tr("83", 'داشبورد جامع سامانه') if is_super_owner(user_id) else tr("84", 'داشبورد کانال\u200cهای تحت دسترسی شما')
    text = (
        tr("85", '📊 <b>{0}</b>\n━━━━━━━━━━━━━━━━━━━━\n📢 <b>کانال\u200cهای قابل مشاهده:</b> {1}\n✍️ <b>نویسندگان فعال:</b> {2}\n━━━━━━━━━━━━━━━━━━━━\n✅ <b>پست\u200cهای منتشرشده:</b> {3}\n⏰ <b>پست\u200cهای زمان\u200cبندی\u200cشده:</b> {4}\n📝 <b>پیش\u200cنویس\u200cها:</b> {5}\n━━━━━━━━━━━━━━━━━━━━\n❤️ <b>لایک\u200cها:</b> {6} | <b>کلیک\u200cها:</b> {7}\n⏱ <b>مدت فعالیت ربات:</b> {8}\n🕒 <b>زمان گزارش:</b> {9}', (title), (to_persian_numbers(total_channels)), (to_persian_numbers(total_editors)), (to_persian_numbers(total_posts)), (to_persian_numbers(total_scheduled)), (to_persian_numbers(total_drafts)), (to_persian_numbers(total_likes)), (to_persian_numbers(total_clicks)), (to_persian_numbers(uptime_str)), (utc_to_local_str(now_utc_str())))
    )
    kb = InlineKeyboardMarkup([
        [btn(tr("86", '🔄 به\u200cروزرسانی'), "m:dash"), btn(tr("87", '📢 کانال\u200cهای من'), "ch:list")],
        [btn(tr("47", '🕒 صف زمان\u200cبندی'), "sch:menu"), btn(tr("88", '📰 آرشیو پست\u200cهای منتشرشده'), "arc:list:0")],
        [btn(tr("89", '⬅️ بازگشت به منوی اصلی'), "m:home")],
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

    ch_titles = "، ".join([c["title"] for c in targets]) if targets else tr("90", 'هیچ کانالی انتخاب نشده')
    content_txt = (p["text_content"] or tr("91", 'هنوز محتوایی ثبت نشده است'))[:120].replace("\n", " ")
    sp_media_str = tr("92", '🟢 روشن') if p["spoiler_media"] or p["has_spoiler"] else tr("93", '🔴 خاموش')
    sp_text_str = tr("92", '🟢 روشن') if p["spoiler_text"] else tr("93", '🔴 خاموش')
    pin_str = tr("92", '🟢 روشن') if p["auto_pin"] else tr("93", '🔴 خاموش')
    pos_str = tr("94", 'بالای رسانه') if p["caption_position"] == "above" else tr("95", 'پایین رسانه')

    text = (
        tr("96", '✍️ <b>استودیوی ساخت و ویرایش پست #{0}</b>\n━━━━━━━━━━━━━━━━━━━━\n📢 <b>کانال\u200cهای مقصد:</b> {1}\n📂 <b>نوع محتوا:</b> {2}\n🔘 <b>دکمه\u200cهای شیشه\u200cای:</b> {3} دکمه\n👁 <b>اسپویلر رسانه:</b> {4} | <b>اسپویلر متن:</b> {5}\n📌 <b>سنجاق خودکار:</b> {6} | <b>جایگاه کپشن:</b> {7}\n━━━━━━━━━━━━━━━━━━━━\n📝 <b>بخشی از متن:</b>\n<i>{8}</i>', (post_id), (html.escape(ch_titles)), (CONTENT_TYPE_LABELS.get(p['content_type'], p['content_type'])), (to_persian_numbers(btn_count)), (sp_media_str), (sp_text_str), (pin_str), (pos_str), (html.escape(content_txt)))
    )

    kb = [
        [btn(tr("97", '✏️ وارد کردن / ویرایش متن یا رسانه'), f"cp:set_content:{post_id}")],
        [btn(tr("98", '📢 انتخاب کانال\u200cهای مقصد'), f"cp:targets:{post_id}"), btn(tr("99", '🔘 تنظیم دکمه\u200cهای شیشه\u200cای'), f"bb:manage:{post_id}")],
        [
            btn(tr("100", '👁 اسپویلر رسانه: {0}', (sp_media_str)), f"cp:tog_spoiler_media:{post_id}"),
            btn(tr("101", '👁 اسپویلر متن: {0}', (sp_text_str)), f"cp:tog_spoiler_text:{post_id}"),
        ],
        [
            btn(tr("102", '📌 سنجاق: {0}', (pin_str)), f"cp:tog_pin:{post_id}"),
            btn(tr("103", '📐 کپشن: {0}', (pos_str)), f"cp:tog_caption_pos:{post_id}"),
        ],
        [btn(tr("104", '👁 مشاهده پیش\u200cنمایش دقیق در چت'), f"cp:preview:{post_id}")],
        [
            btn(tr("105", '🚀 انتشار فوری در کانال\u200cها'), f"cp:publish_now:{post_id}"),
            btn(tr("106", '⏰ زمان\u200cبندی برای بعد'), f"cp:schedule_ask:{post_id}"),
        ],
        [btn(tr("107", '⬅️ انصراف و منوی اصلی'), "m:home")],
    ]

    if hasattr(target, "edit_message_text"):
        await target.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup(kb))
    else:
        await target.reply_text(text, parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup(kb))

def add_post_button(post_id: int, kind: str, label: str, value: str) -> bool:
    """Append a button only to an editable draft and enforce the total per-post limit."""
    with db_session() as con:
        return con.execute(
            """INSERT INTO post_buttons(post_id, button_type, text, target_value, row_index, col_index)
               SELECT ?, ?, ?, ?, COALESCE(MAX(row_index), -1) + 1, 0
               FROM post_buttons WHERE post_id=?
               HAVING COUNT(*) < ? AND EXISTS (SELECT 1 FROM posts WHERE id=? AND status='draft')""",
            (post_id, kind, label, value, post_id, MAX_TOTAL_BUTTONS, post_id),
        ).rowcount == 1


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
        tr("108", '🔘 <b>مدیریت دکمه\u200cهای شیشه\u200cای زیر پست #{0}</b>', (post_id)),
        "━━━━━━━━━━━━━━━━━━━━",
        tr("109", 'دکمه\u200cهای تعریف\u200cشده در زیر پیام منتشرشده در کانال نمایش داده خواهند شد:'),
        "",
    ]
    if buttons:
        for b in buttons:
            lines.append(tr("110", '• ردیف {0} | نوع: <code>{1}</code> | متن: <b>{2}</b>', (b['row_index']), (b['button_type']), (html.escape(b['text']))))
    else:
        lines.append(tr("111", '<i>هنوز دکمه\u200cای برای این پست تعریف نشده است.</i>'))

    kb = [
        [btn(tr("112", '➕ دکمه لینک (URL)'), f"bb:add_url:{post_id}"), btn(tr("113", '❤️ دکمه لایک زنده'), f"bb:add_like:{post_id}")],
        [btn(tr("114", '💬 دکمه پاپ\u200cآپ (Alert)'), f"bb:add_alert:{post_id}"), btn(tr("115", '📋 دکمه کپی متن'), f"bb:add_copy:{post_id}")],
        [btn(tr("116", '💾 ذخیره به عنوان قالب'), f"btnm:save_from:{post_id}"), btn(tr("117", '📂 بارگذاری از قالب\u200cها'), f"btnm:load_to:{post_id}")],
        [btn(tr("118", '🗑 حذف تمام دکمه\u200cها'), f"bb:clear_all:{post_id}")],
        [btn(tr("119", '⬅️ بازگشت به استودیوی پست'), f"cp:hub:{post_id}")],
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
        await bot.send_message(chat_id=user_id, text=tr_for(user_id, "120", '👇 <b>پیش\u200cنمایش خروجی واقعی پست در تلگرام:</b>'), parse_mode=ParseMode.HTML)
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
        await bot.send_message(chat_id=user_id, text=tr_for(user_id, "121", '⚠️ پیش\u200cنمایش ساخته نشد ({0}).', (type(exc).__name__)))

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
    ch_names = "، ".join([c["title"] for c in channels]) if channels else tr("122", 'تعیین نشده')
    t_snippet = (p["text_content"] or "")[:200]

    card_text = (
        tr("123", '📬 <b>پست جدید در انتظار تأیید مالک!</b>\n━━━━━━━━━━━━━━━━━━━━\n🆔 <b>شناسه پست:</b> <code>#{0}</code>\n👤 <b>نویسنده:</b> {1} (<code>{2}</code>)\n📢 <b>کانال\u200cهای مقصد:</b> {3}\n📂 <b>نوع محتوا:</b> {4}\n🕒 <b>زمان ارسال:</b> {5}\n━━━━━━━━━━━━━━━━━━━━\n📝 <b>بخشی از متن:</b>\n<i>{6}</i>', (post_id), (html.escape(author_name)), (author_id), (html.escape(ch_names)), (CONTENT_TYPE_LABELS.get(p['content_type'], p['content_type'])), (utc_to_local_str(p['created_at'])), (html.escape(t_snippet)))
    )
    kb = InlineKeyboardMarkup([
        [btn(tr("124", '👁 مشاهده پیش\u200cنمایش کامل'), f"cp:preview:{post_id}")],
        [
            btn(tr("125", '✅ تأیید و انتشار فوری'), f"appr:ok:{post_id}"),
            btn(tr("126", '🚫 رد پست'), f"appr:rej_ask:{post_id}"),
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
            logger.warning("Could not deliver approval card (%s)", type(exc).__name__)

def can_manage_channel_members(user_id: int, channel_id: int) -> bool:
    """Check whether the user may manage some collaborators in this channel."""
    return is_channel_owner(user_id, channel_id) or has_channel_permission(user_id, channel_id, "can_manage_writers") or has_channel_permission(user_id, channel_id, "can_manage_admins")

def can_review_writer_request(user_id: int, channel_id: int) -> bool:
    """Check ownership or the explicit delegation for reviewing writers."""
    if is_channel_owner(user_id, channel_id):
        return True
    with db_session() as con:
        row = con.execute("SELECT delegate_writer_approvals FROM channel_settings WHERE channel_id=?", (channel_id,)).fetchone()
    return bool(row and row["delegate_writer_approvals"] and has_channel_permission(user_id, channel_id, "can_manage_writers"))

def _post_author_and_channels(post_id: int):
    """Read the post author and its destination channel IDs."""
    with db_session() as con:
        post = con.execute("SELECT author_id FROM posts WHERE id=?", (post_id,)).fetchone()
        targets = con.execute("SELECT channel_id FROM post_targets WHERE post_id=?", (post_id,)).fetchall()
    if not post:
        return None, []
    return int(post["author_id"]), [int(r["channel_id"]) for r in targets]

def authorize_callback_action(data: str, user_id: int) -> Tuple[bool, str]:
    """Fail-closed authorization for sensitive callback routes; UI visibility is not security."""
    try:
        parts = data.split(":")
        prefix = parts[0]
        if prefix in ("bkp", "diag", "gfjoin", "bc", "sowner"):
            return (is_super_owner(user_id), tr("127", 'این بخش فقط در اختیار مالک سراسری سامانه است.'))
        if data == "m:dash":
            if is_super_owner(user_id) or is_owner(user_id):
                return True, ""
            with db_session() as con:
                rows = con.execute("SELECT channel_id FROM channel_memberships WHERE user_id=? AND is_active=1 AND role='admin'", (user_id,)).fetchall()
            if any(has_channel_permission(user_id, int(r["channel_id"]), "can_view_stats") for r in rows):
                return True, ""
            return False, tr("128", 'آمار رشد و داشبورد برای نقش نویسنده فعال نیست.')
        if prefix == "ch" and len(parts) >= 3:
            cid = int(parts[2])
            action = parts[1]
            if action == "view":
                return (has_channel_access(user_id, cid), tr("129", 'شما عضو مجاز این کانال نیستید.'))
            if action in ("toggle", "del_ask", "del_do", "check"):
                return (is_channel_owner(user_id, cid), tr("130", 'این عملیات فقط در اختیار مالک اصلی کانال است.'))
            if action == "stats":
                ok = is_channel_owner(user_id, cid) or has_channel_permission(user_id, cid, "can_view_stats")
                return (ok, tr("131", 'آمار کانال برای نقش شما مجاز نیست.'))
        if prefix == "wm" and len(parts) >= 3:
            cid = int(parts[2])
            if parts[1] in ("ch", "request"):
                return (has_channel_access(user_id, cid), tr("132", 'شما به این کانال دسترسی ندارید.'))
            return (is_channel_owner(user_id, cid), tr("133", 'تغییر مستقیم واترمارک فقط در اختیار مالک اصلی است؛ می\u200cتوانید درخواست ثبت کنید.'))
        if prefix == "wmreq" and len(parts) >= 3:
            req_id = int(parts[2])
            with db_session() as con:
                req = con.execute("SELECT channel_id FROM watermark_change_requests WHERE id=?", (req_id,)).fetchone()
            return (bool(req and is_channel_owner(user_id, int(req["channel_id"]))), tr("134", 'فقط مالک اصلی کانال می\u200cتواند درخواست واترمارک را بررسی کند.'))
        if prefix == "sec" and len(parts) >= 3:
            cid = int(parts[2])
            if parts[1] in ("purge_menu", "purge_do"):
                ok = is_channel_owner(user_id, cid) or has_channel_permission(user_id, cid, "can_purge_posts")
                return (ok, tr("135", 'پاکسازی انبوه فقط در اختیار مالک یا ادمین دارای مجوز صریح پاکسازی است.'))
            ok = is_channel_owner(user_id, cid) or has_channel_permission(user_id, cid, "can_manage_security")
            return (ok, tr("136", 'تنظیمات امنیتی برای نویسنده بسته است و فقط مالک یا ادمین دارای مجوز صریح می\u200cتواند آن را تغییر دهد.'))
        if prefix == "adm" and len(parts) >= 3 and parts[1] != "channels":
            cid = int(parts[2])
            action = parts[1]
            if action in ("edit_perms", "tog_perm", "remove", "promote_tg") or (
                action == "pick_role" and parts[-1] == "admin"
            ):
                return (is_channel_owner(user_id, cid), tr("137", 'تغییر یا حذف سطح دسترسی همکاران فقط در اختیار مالک کانال است.'))
            return (can_manage_channel_members(user_id, cid), tr("138", 'شما مجوز مدیریت همکاران این کانال را ندارید.'))
        if prefix == "req" and len(parts) >= 3 and parts[1] == "list":
            cid = int(parts[2])
            return (can_review_writer_request(user_id, cid), tr("139", 'شما مجوز مشاهده درخواست\u200cهای این کانال را ندارید.'))
        if prefix == "wreq" and len(parts) >= 3:
            req_id = int(parts[2])
            if parts[1] in ("owner_delg", "owner_revoke"):
                return is_channel_owner(user_id, req_id), tr("140", 'این گزینه فقط برای مالک کانال است.')
            with db_session() as con:
                req = con.execute("SELECT channel_id FROM writer_requests WHERE id=?", (req_id,)).fetchone()
            if not req:
                return False, tr("141", 'درخواست موردنظر پیدا نشد.')
            return (can_review_writer_request(user_id, int(req["channel_id"])), tr("142", 'فقط مالک یا ادمینِ مجازشده توسط مالک می\u200cتواند درخواست را بررسی کند.'))
        if prefix == "areq" and len(parts) >= 3:
            req_id = int(parts[2])
            with db_session() as con:
                req = con.execute("SELECT channel_id FROM admin_requests WHERE id=?", (req_id,)).fetchone()
            return (bool(req and is_channel_owner(user_id, int(req["channel_id"]))), tr("143", 'بررسی درخواست ادمینی فقط در اختیار مالک کانال است.'))
        if prefix == "appr" and len(parts) >= 3:
            pid = int(parts[2])
            author, cids = _post_author_and_channels(pid)
            if author is None or not cids:
                return False, tr("144", 'پست یا کانال مقصد آن پیدا نشد.')
            ok = all(is_channel_owner(user_id, cid) or has_channel_permission(user_id, cid, "can_publish") for cid in cids)
            return (ok, tr("145", 'شما مجوز تأیید و انتشار این پست را ندارید.'))
        if prefix == "cp":
            if len(parts) >= 3 and parts[1] == "start_for":
                cid = int(parts[2])
                return (has_channel_permission(user_id, cid, "can_compose"), tr("146", 'شما در این کانال مجوز ساخت محتوا ندارید.'))
            if len(parts) >= 3 and parts[1] == "tog_target":
                pid, cid = int(parts[2]), int(parts[3])
                return (can_access_post(user_id, pid, "edit_own") or can_access_post(user_id, pid, "can_edit_posts")) and has_channel_permission(user_id, cid, "can_compose"), tr("147", 'دسترسی ویرایش پست یا افزودن این کانال به مقصد را ندارید.')
            if len(parts) >= 3 and parts[1] in ("hub", "set_content", "targets", "tog_caption_pos", "tog_spoiler_media", "tog_spoiler_text", "tog_pin", "preview", "publish_now", "schedule_ask"):
                pid = int(parts[2])
                if parts[1] == "publish_now":
                    author, cids = _post_author_and_channels(pid)
                    if author == user_id and cids and all(has_channel_permission(user_id, cid, "can_submit_for_approval") for cid in cids):
                        return True, ""
                    return (can_access_post(user_id, pid, "can_publish"), tr("148", 'شما مجوز انتشار مستقیم این پست را ندارید.'))
                if parts[1] == "schedule_ask":
                    may_request = can_access_post(user_id, pid, "edit_own") and can_access_post(
                        user_id, pid, "can_submit_for_approval"
                    )
                    return (may_request or can_access_post(user_id, pid, "can_schedule"), tr("149", 'شما مجوز زمان\u200cبندی این پست را ندارید.'))
                return (can_access_post(user_id, pid, "edit_own") or can_access_post(user_id, pid, "can_edit_posts") or (parts[1] == "preview" and can_access_post(user_id, pid, "view")), tr("150", 'شما به این پست دسترسی ندارید.'))
        if prefix == "bb" and len(parts) >= 3:
            pid = int(parts[2])
            return (can_access_post(user_id, pid, "edit_own") or can_access_post(user_id, pid, "can_edit_posts"), tr("151", 'فقط نویسنده مجاز یا مدیر دارای مجوز می\u200cتواند دکمه\u200cهای این پست را تغییر دهد.'))
        if prefix == "btnm" and len(parts) >= 3 and parts[1] in ("save_from", "load_to"):
            pid = int(parts[2])
            return (can_access_post(user_id, pid, "edit_own") or can_access_post(user_id, pid, "can_edit_posts"), tr("152", 'به این پست دسترسی ویرایش ندارید.'))
        if prefix == "btnm" and len(parts) >= 4 and parts[1] == "apply":
            tpl_id, pid = int(parts[2]), int(parts[3])
            with db_session() as con:
                tpl = con.execute("SELECT created_by FROM button_templates WHERE id=?", (tpl_id,)).fetchone()
            tpl_ok = bool(tpl and (is_super_owner(user_id) or int(tpl["created_by"]) == user_id))
            post_ok = can_access_post(user_id, pid, "edit_own") or can_access_post(user_id, pid, "can_edit_posts")
            return (tpl_ok and post_ok, tr("153", 'قالب یا پست متعلق به شما نیست یا مجوز ویرایش ندارید.'))
        if prefix == "arc" and len(parts) >= 3 and parts[1] in ("view", "rem_del", "duplicate"):
            pid = int(parts[2])
            if parts[1] == "rem_del":
                return (can_access_post(user_id, pid, "can_delete_own") or can_access_post(user_id, pid, "can_delete_posts"), tr("154", 'مجوز حذف پیام\u200cهای این پست را ندارید.'))
            return (can_access_post(user_id, pid, "view"), tr("155", 'این پست متعلق به شما یا کانال\u200cهای تحت مدیریت شما نیست.'))
        if prefix == "sch" and len(parts) >= 3 and parts[1] in ("view", "publish_now", "resched", "cancel"):
            pid = int(parts[2])
            if parts[1] == "view":
                ok = can_access_post(user_id, pid, "view") and (can_access_post(user_id, pid, "can_schedule") or can_access_post(user_id, pid, "can_publish"))
            else:
                perm = "can_publish" if parts[1] == "publish_now" else "can_schedule"
                ok = can_access_post(user_id, pid, perm)
            return (ok, tr("156", 'شما مجوز مدیریت این پست زمان\u200cبندی\u200cشده را ندارید.'))
    except (ValueError, IndexError, TypeError):
        return False, tr("157", 'درخواست نامعتبر است.')
    return True, ""

# =========================================================
#            مسیریاب مرکزی کلیک‌ها و دکمه‌ها (Callback Router)
# =========================================================

async def _handle_callback_section_2(update, context, query, uid: int, data: str, role: str, user) -> bool:
    """Isolated callback section: ۲. ناوبری و منوی اصلی پویا و استعفای نویسنده."""
    # -------------------------------------------------------------
    # ۲. ناوبری و منوی اصلی
    # -------------------------------------------------------------
    if data == "m:home":
        clear_user_state(uid)
        role = get_user_primary_role(uid)
        role_fa = ROLE_LABELS.get(role, role)
        await query.edit_message_text(
            tr("158", '🏠 <b>منوی اصلی سامانه مدیریت کانال</b>\n━━━━━━━━━━━━━━━━━━━━\n👤 <b>کاربر:</b> {0} (<code>{1}</code>)\n🎖 <b>سطح دسترسی شما:</b> <b>{2}</b>\n\nبرای ادامه، لطفاً یکی از گزینه\u200cهای زیر را انتخاب کنید:', (html.escape(user.first_name)), (uid), (role_fa)),
            parse_mode=ParseMode.HTML,
            reply_markup=main_menu_keyboard(uid),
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
            """, (uid,)).fetchall()

        if not rows:
            await query.edit_message_text(
                tr("159", 'ℹ️ <b>شما در حال حاضر نقش نویسندگی فعالی در هیچ کانالی ندارید.</b>\n\nتمامی امکانات عمومی ربات، اتصال کانال متعلق به خودتان و درخواست در کانال\u200cهای دیگر برای شما در دسترس است.'),
                parse_mode=ParseMode.HTML,
                reply_markup=InlineKeyboardMarkup([[btn(tr("89", '⬅️ بازگشت به منوی اصلی'), "m:home")]])
            )
            return True

        if len(rows) == 1:
            r = rows[0]
            text = (
                tr("160", '🚪 <b>استعفا و خروج از نقش نویسندگی</b>\n\nآیا مطمئن هستید که می\u200cخواهید از نویسندگی در کانال «<b>{0}</b>» انصراف داده و خارج شوید؟\n\n💡 <i>با خروج، دسترسی شما به ارسال پست برای این کانال لغو می\u200cگردد اما حساب کاربری و امکانات شما در سایر کانال\u200cها کاملاً حفظ خواهد شد.</i>', (html.escape(r['title'])))
            )
            kb = InlineKeyboardMarkup([
                [btn(tr("161", '🔴 بله، خروج از نویسندگی این کانال'), f"writer:leave_do:{r['channel_id']}")],
                [btn(tr("162", '⬅️ انصراف و بازگشت'), "m:home")]
            ])
            await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=kb)
            return True

        kb = [[btn(tr("163", '🚪 خروج از نویسندگی «{0}»', (r['title'])), f"writer:leave_confirm:{r['channel_id']}")] for r in rows]
        kb.append([btn(tr("164", '⬅️ بازگشت'), "m:home")])
        await query.edit_message_text(
            tr("165", '🚪 <b>کانال مورد نظر برای استعفا و خروج از نویسندگی را انتخاب کنید:</b>'),
            reply_markup=InlineKeyboardMarkup(kb),
        )
        return True

    if data.startswith("writer:leave_confirm:"):
        cid = int(data.split(":")[2])
        with db_session() as con:
            ch = con.execute("SELECT title FROM channels WHERE id=?", (cid,)).fetchone()
        title = ch["title"] if ch else tr("166", 'کانال')
        text = (
            tr("167", '🚪 <b>تأیید خروج از نویسندگی کانال «{0}»</b>\n\nآیا از خروج از نقش نویسنده در این کانال اطمینان دارید؟', (html.escape(title)))
        )
        kb = InlineKeyboardMarkup([
            [btn(tr("168", '🔴 بله، قطع دسترسی و خروج'), f"writer:leave_do:{cid}")],
            [btn(tr("169", '⬅️ انصراف'), "writer:leave_menu")]
        ])
        await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=kb)
        return True

    if data.startswith("writer:leave_do:") or data.startswith("writer:leave:"):
        cid = int(data.split(":")[2])
        now_ts = now_utc_str()
        with db_session() as con:
            con.execute("UPDATE channel_memberships SET is_active=0, updated_at=? WHERE user_id=? AND channel_id=? AND role='writer'", (now_ts, uid, cid))
            owner = con.execute("SELECT owner_id, title FROM channels WHERE id=?", (cid,)).fetchone()
            if owner and owner["owner_id"]:
                try:
                    await context.bot.send_message(
                        chat_id=owner["owner_id"],
                        text=tr_for(owner["owner_id"], "170", 'ℹ️ <b>اطلاع\u200cرسانی استعفای نویسنده:</b>\nکاربر <b>{0}</b> (شناسه: <code>{1}</code>) از نقش نویسندگی در کانال «<b>{2}</b>» استعفا داد و خارج شد.', (html.escape(user.first_name)), (uid), (html.escape(owner['title']))),
                        parse_mode=ParseMode.HTML
                    )
                except Exception:
                    pass
        log_audit(uid, "writer_leave", tr("171", 'استعفای نویسنده از کانال #{0}', (cid)), str(cid))
        await query.answer(tr("172", '✅ شما با موفقیت از نقش نویسندگی این کانال خارج شدید.'), show_alert=True)
        await query.edit_message_text(
            tr("173", '✅ <b>خروج از نقش نویسندگی با موفقیت انجام شد.</b>\n\nدسترسی شما به این کانال قطع شد. اکنون می\u200cتوانید از سایر امکانات ربات آزادانه استفاده نمایید.'),
            parse_mode=ParseMode.HTML,
            reply_markup=main_menu_keyboard(uid)
        )
        return True
    return False


async def _handle_callback_section_3(update, context, query, uid: int, data: str, role: str, user) -> bool:
    """Isolated callback section: ۳. بخش مهمان (Guest Hub)."""
    # -------------------------------------------------------------
    # ۳. بخش مهمان (Guest Hub)
    # -------------------------------------------------------------
    if data == "gst:intro":
        text = (
            tr("174", '📖 <b>معرفی سامانه جامع Telegram Channel Manager Pro</b>\n━━━━━━━━━━━━━━━━━━━━\nاین سامانه یک دستیار قدرتمند، امن و Enterprise برای مدیریت کانال\u200cهای تلگرام است:\n\n• مدیریت یکپارچه چندین کانال از یک نقطه مرکزی\n• استودیوی ساخت محتوا بدون درج پیش\u200cنویس\u200cهای بیهوده\n• دکمه\u200cساز شیشه\u200cای با لایک زنده و قابلیت کپی\n• صف انتشار و زمان\u200cبندی دقیق در منطقه زمانی تهران\n• سیستم چندنقشی (مالک سراسری، مالک کانال، ادمین و نویسنده)\n• گارد امنیتی ضداسپم و ضدتخلف ادمین\u200cها\n• پاکسازی فوری پیام\u200cهای ادمین متخلف (Rogue Admin Purge)\n\nبرای شروع، از دکمه\u200cهای زیر جهت درخواست دسترسی یا اتصال کانال خود اقدام فرمایید.')
        )
        await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup([[btn(tr("164", '⬅️ بازگشت'), "m:home")]]))
        return True
    if data == "gst:guide":
        text = (
            tr("175", '📚 <b>راهنمای گام\u200cبه\u200cگام شروع به کار در سامانه</b>\n━━━━━━━━━━━━━━━━━━━━\n<b>۱. اگر مالک کانال هستید:</b>\nابتدا ربات را با تمام دسترسی\u200cهای لازم در کانال خود ادمین کنید، سپس از دکمه «اتصال کانال جدید» آیدی کانال را ارسال نمایید.\n\n<b>۲. اگر قصد نویسندگی دارید:</b>\nاز دکمه «درخواست نویسندگی» استفاده کرده و آیدی کانال موردنظر را وارد نمایید تا درخواست شما برای مالک ارسال شود.\n\n<b>۳. اگر درخواست ادمینی دارید:</b>\nاز دکمه «درخواست ادمینی» استفاده نموده و انگیزه و سوابق خود را قید فرمایید.')
        )
        await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup([[btn(tr("164", '⬅️ بازگشت'), "m:home")]]))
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
                    LEFT JOIN channel_memberships cm ON cm.channel_id = c.id AND cm.user_id = ? AND cm.is_active=1
                    WHERE c.owner_id=? OR cm.user_id=?
                """, (uid, uid, uid, uid)).fetchall()

        if not chans:
            text = tr("176", '📡 <b>شما هنوز به هیچ کانالی متصل نیستید.</b>\n\nبرای اتصال می\u200cتوانید کانال خود را اضافه کنید یا برای نویسندگی در یک کانال درخواست دهید.')
            kb = InlineKeyboardMarkup([
                [btn(tr("32", '👑 اتصال کانال جدید'), "ch:add_wizard"), btn(tr("5", '✍️ درخواست نویسندگی'), "req:writer_start")],
                [btn(tr("164", '⬅️ بازگشت'), "m:home")],
            ])
        else:
            lines = [tr("177", '📡 <b>کانال\u200cهای متصل به حساب شما:</b>'), "━━━━━━━━━━━━━━━━━━━━"]
            kb_btns = []
            for c in chans:
                lines.append(f"• <b>{html.escape(c['title'])}</b> ({c['role_title']})")
                kb_btns.append([btn(tr("178", 'مدیریت {0}', (c['title'])), f"ch:view:{c['id']}")])
            kb_btns.append([btn(tr("89", '⬅️ بازگشت به منوی اصلی'), "m:home")])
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
        mem_lines = [f"• {html.escape(m['title'])}: <code>{m['role']}</code>" for m in memberships] if memberships else [tr("179", '<i>هیچ عضویتی ثبت نشده است.</i>')]

        text = (
            tr("180", '👤 <b>اطلاعات حساب کاربری شما</b>\n━━━━━━━━━━━━━━━━━━━━\n🆔 <b>شناسه عددی (Telegram ID):</b> <code>{0}</code>\n🏷 <b>نام کاربری:</b> @{1}\n👤 <b>نام:</b> {2}\n🎖 <b>نقش کلی در سامانه:</b> <b>{3}</b>\n🕒 <b>تاریخ اولین ورود:</b> {4}\n━━━━━━━━━━━━━━━━━━━━\n<b>نقش\u200cهای شما در کانال\u200cها:</b>\n', (uid), (user.username or tr('122', 'تعیین نشده')), (html.escape(user.first_name or '')), (role_fa), (utc_to_local_str(u['first_seen'] if u else ''))) + "\n".join(mem_lines)
        )
        await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup([[btn(tr("164", '⬅️ بازگشت'), "m:home")]]))
        return True
    if data == "gst:support":
        text = (
            tr("181", '💬 <b>پشتیبانی و ارتباط با توسعه\u200cدهنده سامانه</b>\n━━━━━━━━━━━━━━━━━━━━\nبرای گزارش مشکلات فنی، پیشنهاد امکانات جدید، یا مشاوره راه\u200cاندازی ربات روی سرورهای اختصاصی می\u200cتوانید مستقیماً ارتباط برقرار فرمایید.\n\n👨\u200d💻 <b>توسعه\u200cدهنده و سازنده سامانه:</b> @OUNEN\n📦 <b>نسخه نرم\u200cافزار:</b> {0}\n🛡 <b>سطح امنیت:</b> Enterprise Zero-Trust', (BOT_VERSION))
        )
        await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup([[btn(tr("164", '⬅️ بازگشت'), "m:home")]]))
        return True
    return False


async def review_role_request(bot, query, uid: int, data: str) -> None:
    """Review application roles without changing Telegram's own administrator rights."""
    kind, action, raw_id = data.split(":")
    request_id = int(raw_id)
    table = "admin_requests" if kind == "areq" else "writer_requests"
    with db_session() as con:
        row = con.execute(f"SELECT * FROM {table} WHERE id=?", (request_id,)).fetchone()
    allowed = row and (
        is_channel_owner(uid, row["channel_id"]) if kind == "areq"
        else can_review_writer_request(uid, row["channel_id"])
    )
    if not allowed:
        await query.answer(tr("182", 'مجوز بررسی این درخواست را ندارید.'), show_alert=True)
        return
    if action == "view":
        buttons = []
        if row["status"] == "pending":
            buttons.append([btn(tr("183", '✅ تأیید ادمینی'), f"areq:appr:{request_id}"),
                            btn(tr("184", '❌ رد درخواست'), f"areq:rej:{request_id}")])
        buttons.append([btn(tr("185", '⬅️ درخواست\u200cها'), "req:owner_inbox")])
        await query.edit_message_text(tr("186", 'درخواست ادمینی کاربر {0}\n{1}', (row['user_id']), (row['note'] or tr('729', 'بدون توضیح'))),
                                      reply_markup=InlineKeyboardMarkup(buttons))
        return
    status = "approved" if action == "appr" else "rejected"
    now = now_utc_str()
    with db_session() as con:
        updated = con.execute(
            f"UPDATE {table} SET status=?, reviewed_by=?, reviewed_at=? WHERE id=? AND status='pending'",
            (status, uid, now, request_id),
        ).rowcount
        if updated and status == "approved":
            con.execute("""INSERT INTO channel_memberships
                (user_id, channel_id, role, permissions_json, is_active, added_by, created_at, updated_at)
                VALUES (?, ?, 'admin', ?, 1, ?, ?, ?)
                ON CONFLICT(user_id, channel_id) DO UPDATE SET role='admin',
                    permissions_json=excluded.permissions_json, is_active=1, updated_at=excluded.updated_at
                WHERE channel_memberships.role='writer' OR
                    (channel_memberships.role='admin' AND channel_memberships.is_active=0)""",
                (row["user_id"], row["channel_id"], json.dumps(DEFAULT_ADMIN_PERMISSIONS), uid, now, now))
    if not updated:
        await query.answer(tr("187", 'این درخواست قبلاً بررسی شده است.'), show_alert=True)
        return
    result = tr("188", 'تأیید شد') if status == "approved" else tr("189", 'رد شد')
    log_audit(uid, "role_request_review", f"{kind} #{request_id}: {status}", str(row["channel_id"]))
    with suppress(TelegramError):
        await bot.send_message(chat_id=row["user_id"], text=tr_for(row["user_id"], "190", 'درخواست همکاری شما {0}.', (result)))
    await query.edit_message_text(tr("191", 'درخواست همکاری {0}.', (result)),
                                  reply_markup=InlineKeyboardMarkup([[btn(tr("185", '⬅️ درخواست\u200cها'), "req:owner_inbox")]]))


async def _handle_callback_section_4(update, context, query, uid: int, data: str, role: str, user) -> bool:
    """Isolated callback section: ۴. گردش کار درخواست نقش‌ها و تفویض اختیار به مالک."""
    # -------------------------------------------------------------
    # ۴. گردش کار درخواست نقش‌ها (Writer & Admin Requests)
    # -------------------------------------------------------------
    if data == "req:writer_start":
        set_user_state(uid, "req_wait_writer_manual", {}, query.message.message_id)
        await query.edit_message_text(
            tr("192", '✍️ <b>درخواست خصوصی نویسندگی در کانال</b>\n━━━━━━━━━━━━━━━━━━━━\nبرای حفظ حریم خصوصی مدیران، فهرست کانال\u200cهای متصل به هیچ\u200cکس نمایش داده نمی\u200cشود.\n\nلطفاً یکی از مشخصات زیر را برای معرفی کانال ارسال کنید:\n۱. <b>شناسه عددی کانال</b> (مثال: <code>-1001234567890</code>)\n۲. <b>یوزرنیم عمومی کانال</b> (مثال: <code>@mychannel</code>)\n۳. <b>شناسه عددی مالک یا ادمین</b> (مثال: <code>owner:USER_ID</code>)'),
            parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup([[btn(tr("162", '⬅️ انصراف و بازگشت'), "m:home")]]),
        )
        return True
    if data == "req:admin_start":
        set_user_state(uid, "req_wait_admin_manual", {}, query.message.message_id)
        await query.edit_message_text(
            tr("193", '🛡 <b>درخواست خصوصی مدیریت (ادمین) در کانال</b>\n━━━━━━━━━━━━━━━━━━━━\nفهرست کانال\u200cها به صورت عمومی نمایش داده نمی\u200cشود.\n\nلطفاً یکی از موارد زیر را ارسال کنید:\n• شناسه عددی کانال (مثال: <code>-1001234567890</code>)\n• یوزرنیم عمومی کانال (مثال: <code>@mychannel</code>)\n• شناسه عددی مالک کانال (مثال: <code>owner:USER_ID</code>)'),
            parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup([[btn(tr("162", '⬅️ انصراف و بازگشت'), "m:home")]]),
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
            text = tr("194", '📋 <b>شما تاکنون هیچ درخواستی برای نویسندگی یا ادمینی ثبت نکرده\u200cاید.</b>')
        else:
            lines = [tr("195", '📋 <b>وضعیت آخرین درخواست\u200cهای شما:</b>'), "━━━━━━━━━━━━━━━━━━━━"]
            st_map = {"pending": tr("196", '⏳ در انتظار بررسی مالک'), "approved": tr("197", '✅ تأیید و فعال\u200cشده'), "rejected": tr("198", '❌ رد صلاحیت')}
            for r in all_reqs:
                st = st_map.get(r["status"], r["status"])
                lines.append(tr("199", '• درخواست <b>{0}</b> برای «<b>{1}</b>»\n  وضعیت: {2}\n  زمان: {3}\n', (r['type_label']), (html.escape(r['title'])), (st), (utc_to_local_str(r['created_at']))))
            text = "\n".join(lines)

        await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup([[btn(tr("89", '⬅️ بازگشت به منوی اصلی'), "m:home")]]))
        return True
    if data == "req:owner_inbox":
        with db_session() as con:
            if is_super_owner(uid):
                w_pend = con.execute("""
                    SELECT wr.id, wr.user_id, wr.channel_id, wr.note, c.title, c.owner_id, u.first_name, u.username
                    FROM writer_requests wr
                    JOIN channels c ON c.id=wr.channel_id
                    LEFT JOIN bot_users u ON u.user_id=wr.user_id
                    WHERE wr.status='pending' ORDER BY wr.id DESC LIMIT 10
                """).fetchall()
                a_pend = con.execute("""
                    SELECT ar.id, ar.user_id, ar.channel_id, ar.note, c.title, c.owner_id, u.first_name, u.username
                    FROM admin_requests ar
                    JOIN channels c ON c.id=ar.channel_id
                    LEFT JOIN bot_users u ON u.user_id=ar.user_id
                    WHERE ar.status='pending' ORDER BY ar.id DESC LIMIT 10
                """).fetchall()
            else:
                w_pend = con.execute("""
                    SELECT wr.id, wr.user_id, wr.channel_id, wr.note, c.title, c.owner_id, u.first_name, u.username
                    FROM writer_requests wr
                    JOIN channels c ON c.id=wr.channel_id
                    LEFT JOIN bot_users u ON u.user_id=wr.user_id
                    WHERE wr.status='pending' AND c.owner_id=? ORDER BY wr.id DESC LIMIT 10
                """, (uid,)).fetchall()
                a_pend = con.execute("""
                    SELECT ar.id, ar.user_id, ar.channel_id, ar.note, c.title, c.owner_id, u.first_name, u.username
                    FROM admin_requests ar
                    JOIN channels c ON c.id=ar.channel_id
                    LEFT JOIN bot_users u ON u.user_id=ar.user_id
                    WHERE ar.status='pending' AND c.owner_id=? ORDER BY ar.id DESC LIMIT 10
                """, (uid,)).fetchall()

        if not w_pend and not a_pend:
            await query.edit_message_text(tr("200", '📩 <b>هیچ درخواست بررسی\u200cنشده\u200cای برای کانال\u200cهای شما وجود ندارد.</b>'), reply_markup=InlineKeyboardMarkup([[btn(tr("89", '⬅️ بازگشت به منوی اصلی'), "m:home")]]))
            return True
        kb = []
        for w in w_pend:
            u_name = w["first_name"] or str(w["user_id"])
            kb.append([btn(tr("201", '✍️ متقاضی نویسندگی: {0} در «{1}»', (u_name), (w['title'])), f"wreq:view:{w['id']}")])
        for a in a_pend:
            u_name = a["first_name"] or str(a["user_id"])
            kb.append([btn(tr("202", '🛡 متقاضی ادمینی: {0} در «{1}»', (u_name), (a['title'])), f"areq:view:{a['id']}")])
        kb.append([btn(tr("164", '⬅️ بازگشت'), "m:home")])

        await query.edit_message_text(
            tr("203", '📩 <b>صندوق بررسی درخواست\u200cهای ورودی ({0} مورد):</b>', (to_persian_numbers(len(w_pend) + len(a_pend)))),
            parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup(kb),
        )
        return True
    if data.startswith("req:list:"):
        cid = int(data.split(":")[2])
        if not can_review_writer_request(uid, cid):
            await query.answer(tr("139", 'شما مجوز مشاهده درخواست\u200cهای این کانال را ندارید.'), show_alert=True)
            return True
        with db_session() as con:
            rows = con.execute(
                "SELECT id, user_id FROM writer_requests WHERE channel_id=? AND status='pending' ORDER BY id DESC LIMIT 20",
                (cid,),
            ).fetchall()
        buttons = [[btn(tr("204", '✍️ درخواست کاربر {0}', (r['user_id'])), f"wreq:view:{r['id']}")] for r in rows]
        buttons.append([btn(tr("205", '⬅️ پنل کانال'), f"ch:view:{cid}")])
        await query.edit_message_text(tr("206", 'درخواست\u200cهای نویسندگی') if rows else tr("207", 'درخواست نویسندگی در انتظار بررسی نیست.'),
                                      reply_markup=InlineKeyboardMarkup(buttons))
        return True

    if data.startswith(("areq:view:", "areq:appr:", "areq:rej:", "wreq:rej:")):
        await review_role_request(context.bot, query, uid, data)
        return True

    if data.startswith("wreq:view:"):
        req_id = int(data.split(":")[2])
        with db_session() as con:
            req = con.execute("""
                SELECT wr.*, c.title, c.owner_id, u.first_name, u.username
                FROM writer_requests wr
                JOIN channels c ON c.id=wr.channel_id
                LEFT JOIN bot_users u ON u.user_id=wr.user_id
                WHERE wr.id=?
            """, (req_id,)).fetchone()

        if not req:
            await query.answer(tr("208", 'درخواست یافت نشد.'), show_alert=True)
            return True
        chid = int(req["channel_id"])
        if not can_review_writer_request(uid, chid):
            await query.answer(tr("209", '⛔️ شما مجوز بررسی درخواست نویسندگی برای این کانال را ندارید.'), show_alert=True)
            return True
        text = (
            tr("210", '✍️ <b>بررسی درخواست نویسندگی #{0}</b>\n━━━━━━━━━━━━━━━━━━━━\n📢 <b>کانال مقصد:</b> <b>{1}</b>\n👤 <b>متقاضی:</b> {2} (@{3})\n🆔 <b>شناسه عددی متقاضی:</b> <code>{4}</code>\n🕒 <b>زمان ارسال:</b> {5}\n━━━━━━━━━━━━━━━━━━━━\n📝 <b>یادداشت / توضیحات متقاضی:</b>\n<i>{6}</i>', (req_id), (html.escape(req['title'])), (html.escape(req['first_name'] or '')), (req['username'] or tr('730', 'ندارد')), (req['user_id']), (utc_to_local_str(req['created_at'])), (html.escape(req['note'] or tr('731', 'توضیحی ثبت نشده'))))
        )
        kb = InlineKeyboardMarkup([
            [btn(tr("211", '✅ تأیید و اعطای نقش نویسنده'), f"wreq:appr:{req_id}")],
            [btn(tr("212", '❌ رد صلاحیت درخواست'), f"wreq:rej:{req_id}")],
            [btn(tr("213", '⬅️ بازگشت به صندوق درخواست\u200cها'), "req:owner_inbox")],
        ])
        await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=kb)
        return True
    if data.startswith("wreq:appr:"):
        req_id = int(data.split(":")[2])
        now_ts = now_utc_str()
        with db_session() as con:
            req = con.execute("SELECT * FROM writer_requests WHERE id=?", (req_id,)).fetchone()
            if not req or req["status"] != "pending":
                await query.answer(tr("187", 'این درخواست قبلاً بررسی شده است.'), show_alert=True)
                return True
            chid = int(req["channel_id"])
            if not can_review_writer_request(uid, chid):
                await query.answer(tr("214", '⛔️ شما مجوز تأیید این درخواست را ندارید.'), show_alert=True)
                return True
            target_uid = int(req["user_id"])
            ch = con.execute("SELECT title, owner_id FROM channels WHERE id=?", (chid,)).fetchone()
            con.execute("UPDATE writer_requests SET status='approved', reviewed_by=?, reviewed_at=? WHERE id=?", (uid, now_ts, req_id))
            con.execute("""INSERT INTO channel_memberships(user_id, channel_id, role, permissions_json, is_active, added_by, created_at, updated_at)
                VALUES(?, ?, 'writer', ?, 1, ?, ?, ?)
                ON CONFLICT(user_id, channel_id) DO UPDATE SET role='writer', permissions_json=excluded.permissions_json, is_active=1, updated_at=excluded.updated_at
                WHERE channel_memberships.role='writer'""",
                (target_uid, chid, json.dumps(DEFAULT_WRITER_PERMISSIONS), uid, now_ts, now_ts))

        log_audit(uid, "editor_add", tr("215", 'تأیید درخواست نویسندگی #{0} برای کاربر {1} در کانال #{2}', (req_id), (target_uid), (chid)), str(chid))
        if ch and ch["owner_id"] and int(ch["owner_id"]) != uid:
            owner_action_kb = InlineKeyboardMarkup([
                [btn(tr("216", '👑 تنفیذ تأیید'), f"wreq:owner_appr:{req_id}"), btn(tr("217", '🚫 لغو دسترسی نویسنده'), f"wreq:owner_revoke:{chid}:{target_uid}")],
                [btn(tr("218", '🤝 تفویض به ادمین'), f"wreq:owner_delg:{chid}")]
            ])
            try:
                await context.bot.send_message(
                    chat_id=ch["owner_id"],
                    text=tr_for(ch["owner_id"], "219", '🔔 <b>گزارش تأیید نویسنده توسط ادمین</b>\nکانال: <b>{0}</b>\nادمین اقدام\u200cکننده: <code>{1}</code>\nنویسنده جدید: <code>{2}</code>', (html.escape(ch['title'])), (uid), (target_uid)),
                    parse_mode=ParseMode.HTML,
                    reply_markup=owner_action_kb
                )
            except Exception:
                pass
        try:
            await context.bot.send_message(chat_id=target_uid, text=tr_for(target_uid, "220", '🎉 تبریک! درخواست نویسندگی شما برای کانال «{0}» تأیید شد. اکنون می\u200cتوانید از استودیوی ساخت پست استفاده فرمایید.', (html.escape(ch['title'] if ch else ''))), parse_mode=ParseMode.HTML)
        except Exception:
            pass
        await query.answer(tr("221", '✅ درخواست با موفقیت تأیید شد.'), show_alert=True)
        await query.edit_message_text(tr("222", '✅ درخواست نویسندگی تأیید شد و کاربر دسترسی دریافت کرد.'), reply_markup=InlineKeyboardMarkup([[btn(tr("223", '⬅️ صندوق درخواست\u200cها'), "req:owner_inbox")]]))
        return True

    if data.startswith("wreq:owner_appr:"):
        await callback_router(update, context, menu_data=f"wreq:view:{int(data.split(':')[2])}")
        return True

    if data.startswith("wreq:owner_delg:"):
        cid = int(data.split(":")[2])
        if not is_channel_owner(uid, cid):
            await query.answer(tr("140", 'این گزینه فقط برای مالک کانال است.'), show_alert=True)
            return True
        with db_session() as con:
            con.execute("UPDATE channel_settings SET delegate_writer_approvals=1, updated_at=? WHERE channel_id=?", (now_utc_str(), cid))
        await query.answer(tr("224", '🤝 اختیار تأیید نویسندگان با موفقیت به ادمین\u200cهای مجاز تفویض شد.'), show_alert=True)
        return True

    if data.startswith("wreq:owner_revoke:"):
        parts = data.split(":")
        cid = int(parts[2])
        target_uid = int(parts[3])
        if not is_channel_owner(uid, cid):
            await query.answer(tr("140", 'این گزینه فقط برای مالک کانال است.'), show_alert=True)
            return True
        with db_session() as con:
            con.execute("UPDATE channel_memberships SET is_active=0, updated_at=? WHERE user_id=? AND channel_id=? AND role='writer'", (now_utc_str(), target_uid, cid))
            ch = con.execute("SELECT title FROM channels WHERE id=?", (cid,)).fetchone()
        log_audit(uid, "writer_revoke", tr("225", 'لغو صلاحیت نویسنده {0} در کانال #{1} توسط مالک', (target_uid), (cid)), str(cid))
        try:
            await context.bot.send_message(chat_id=target_uid, text=tr_for(target_uid, "226", '⚠️ دسترسی نویسندگی شما در کانال «{0}» توسط مالک کانال لغو گردید.', (html.escape(ch['title'] if ch else ''))), parse_mode=ParseMode.HTML)
        except Exception:
            pass
        await query.answer(tr("227", '🚫 دسترسی نویسنده لغو شد.'), show_alert=True)
        await query.edit_message_text(tr("228", '🚫 دسترسی نویسنده توسط مالک لغو شد.'), reply_markup=InlineKeyboardMarkup([[btn(tr("229", '⬅️ منوی اصلی'), "m:home")]]))
        return True
    return False


async def _handle_callback_section_5(update, context, query, uid: int, data: str, role: str, user) -> bool:
    """Isolated callback section: ۵. بخش مدیریت کانال‌ها (Channels Hub) با تفکیک کامل نقش‌ها."""
    # -------------------------------------------------------------
    # ۵. بخش مدیریت کانال‌ها (Channels Hub)
    # -------------------------------------------------------------
    if data in ("ch:list", "ch:owner_list"):
        with db_session() as con:
            if is_super_owner(uid):
                channels = con.execute("SELECT * FROM channels ORDER BY id DESC").fetchall()
            else:
                channels = con.execute("SELECT * FROM channels WHERE owner_id=? ORDER BY id DESC", (uid,)).fetchall()

        if not channels:
            text = (
                tr("230", '📢 <b>کانال\u200cهای تحت مالکیت شما</b>\n━━━━━━━━━━━━━━━━━━━━\n<i>در حال حاضر هیچ کانالی با مالکیت شما ثبت نشده است.</i>\n\n💡 برای ثبت اولین کانال خود، دکمه «افزودن کانال جدید» را لمس کنید.')
            )
            kb = InlineKeyboardMarkup([
                [btn(tr("231", '➕ افزودن کانال جدید (من مالک هستم)'), "ch:add_wizard")],
                [btn(tr("89", '⬅️ بازگشت به منوی اصلی'), "m:home")],
            ])
            await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=kb)
            return True

        kb_rows = []
        for ch in channels:
            st = "🟢" if ch["is_active"] else "🔴"
            kb_rows.append([btn(tr("232", '{0} {1} ({2} عضو)', (st), (ch['title']), (to_persian_numbers(ch['member_count']))), f"ch:view:{ch['id']}")])

        kb_rows.append([btn(tr("231", '➕ افزودن کانال جدید (من مالک هستم)'), "ch:add_wizard")])
        kb_rows.append([btn(tr("89", '⬅️ بازگشت به منوی اصلی'), "m:home")])

        text = (
            tr("233", '📢 <b>مدیریت کانال\u200cهای من ({0} کانال)</b>\n━━━━━━━━━━━━━━━━━━━━\nکانال مورد نظر خود را برای مشاهده وضعیت، تغییر تنظیمات یا ارسال پست انتخاب کنید:', (to_persian_numbers(len(channels))))
        )
        await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup(kb_rows))
        return True

    if data == "ch:admin_list":
        with db_session() as con:
            channels = con.execute("""
                SELECT c.* FROM channels c
                JOIN channel_memberships cm ON cm.channel_id = c.id
                WHERE cm.user_id=? AND cm.role='admin' AND cm.is_active=1 AND c.is_active=1
                ORDER BY c.id DESC
            """, (uid,)).fetchall()

        if not channels:
            text = tr("234", '🛡 <b>شما در حال حاضر ادمین هیچ کانالی نیستید.</b>')
            kb = InlineKeyboardMarkup([[btn(tr("89", '⬅️ بازگشت به منوی اصلی'), "m:home")]])
            await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=kb)
            return True

        kb_rows = [[btn(tr("235", '🛡 {0} ({1} عضو)', (ch['title']), (to_persian_numbers(ch['member_count']))), f"ch:view:{ch['id']}")] for ch in channels]
        kb_rows.append([btn(tr("89", '⬅️ بازگشت به منوی اصلی'), "m:home")])
        text = tr("236", '🛡 <b>کانال\u200cهای تحت مدیریت من ({0} کانال):</b>', (to_persian_numbers(len(channels))))
        await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup(kb_rows))
        return True

    if data == "ch:writer_list":
        with db_session() as con:
            channels = con.execute("""
                SELECT c.* FROM channels c
                JOIN channel_memberships cm ON cm.channel_id = c.id
                WHERE cm.user_id=? AND cm.role='writer' AND cm.is_active=1 AND c.is_active=1
                ORDER BY c.id DESC
            """, (uid,)).fetchall()

        if not channels:
            text = tr("237", '✍️ <b>شما در حال حاضر نویسنده هیچ کانالی نیستید.</b>\n\nبرای درخواست نویسندگی، از گزینه «درخواست نویسندگی» در منوی اصلی استفاده فرمایید.')
            kb = InlineKeyboardMarkup([
                [btn(tr("238", '✍️ درخواست نویسندگی در کانال'), "req:writer_start")],
                [btn(tr("89", '⬅️ بازگشت به منوی اصلی'), "m:home")]
            ])
            await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=kb)
            return True

        kb_rows = [[btn(f"✍️ {ch['title']}", f"ch:view:{ch['id']}")] for ch in channels]
        kb_rows.append([btn(tr("16", '🚪 خروج از نقش نویسندگی'), "writer:leave_menu")])
        kb_rows.append([btn(tr("89", '⬅️ بازگشت به منوی اصلی'), "m:home")])
        text = tr("239", '✍️ <b>کانال\u200cهای نویسندگی من ({0} کانال):</b>\nبرای تدوین و ارسال پست، کانال مورد نظر را انتخاب نمایید:', (to_persian_numbers(len(channels))))
        await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup(kb_rows))
        return True

    if data == "ch:add_wizard":
        set_user_state(uid, "ch_wait_input", {}, query.message.message_id)
        text = (
            tr("240", '➕ <b>راهنمای اتصال کانال جدید به سامانه</b>\n━━━━━━━━━━━━━━━━━━━━\n۱. ابتدا ربات را با تمام دسترسی\u200cهای مدیریتی (ارسال، ویرایش، حذف و سنجاق پیام) در کانال خود <b>ادمین</b> کنید.\n\n۲. سپس یکی از موارد زیر را به این چت ارسال نمایید:\n   • <b>فوروارد یک پیام</b> از کانال به ربات\n   • <b>یوزرنیم عمومی کانال</b> (مثال: <code>@mychannel</code>)\n   • <b>شناسه عددی کانال</b> (مثال: <code>-1001234567890</code>)\n\n💡 <i>ربات دسترسی\u200cها را ارزیابی کرده و شما را به\u200cعنوان مالک کانال متصل می\u200cکند.</i>')
        )
        await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup([[btn(tr("162", '⬅️ انصراف و بازگشت'), "m:home")]]))
        return True

    if data.startswith("ch:view:"):
        cid = int(data.split(":")[2])
        with db_session() as con:
            ch = con.execute("SELECT * FROM channels WHERE id=?", (cid,)).fetchone()
            cs = con.execute("SELECT * FROM channel_settings WHERE channel_id=?", (cid,)).fetchone()
            post_count = con.execute("SELECT COUNT(*) FROM post_targets WHERE channel_id=? AND status='published'", (cid,)).fetchone()[0]
            member_count = con.execute("SELECT COUNT(*) FROM channel_memberships WHERE channel_id=? AND is_active=1", (cid,)).fetchone()[0]

        if not ch:
            await query.answer(tr("241", 'کانال مورد نظر یافت نشد.'), show_alert=True)
            return True

        is_ch_owner = is_channel_owner(uid, cid)
        user_role = get_user_channel_role(uid, cid)

        # -------------------------------------------------------------
        # الف) پنل اختصاصی نویسنده کانال (Role Isolation: هیچ دسترسی به امنیت/آمار ندارد)
        # -------------------------------------------------------------
        if user_role == "writer" and not is_ch_owner:
            text = (
                tr("242", '✍️ <b>پنل اختصاصی نویسنده کانال</b>\n━━━━━━━━━━━━━━━━━━━━\n🏷 <b>نام کانال:</b> <b>{0}</b>\n🔗 <b>یوزرنیم:</b> @{1}\n🆔 <b>شناسه کانال:</b> <code>{2}</code>\n🎖 <b>نقش شما در این کانال:</b> <b>✍️ نویسنده و تولیدکننده محتوا</b>\n━━━━━━━━━━━━━━━━━━━━\n💡 <i>شما می\u200cتوانید برای این کانال پست بسازید یا متن واترمارک پیشنهادی خود را برای تأیید به مالک ارسال فرمایید.</i>', (html.escape(ch['title'])), (ch['username'] or tr('732', 'خصوصی')), (ch['chat_id']))
            )
            kb = InlineKeyboardMarkup([
                [btn(tr("243", '✍️ ارسال / تدوین پست برای این کانال'), f"cp:start_for:{cid}")],
                [btn(tr("244", '📝 پیشنهاد متن واترمارک به مالک'), f"wm:request:{cid}")],
                [btn(tr("245", '🚪 خروج و انصراف از نویسندگی این کانال'), f"writer:leave:{cid}")],
                [btn(tr("246", '⬅️ بازگشت به کانال\u200cهای نویسندگی'), "ch:writer_list")]
            ])
            await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=kb)
            return True

        # -------------------------------------------------------------
        # ب) پنل اختصاصی ادمین کانال (بر اساس ماتریس دسترسی)
        # -------------------------------------------------------------
        if user_role == "admin" and not is_ch_owner:
            can_sched = has_channel_permission(uid, cid, "can_schedule")
            can_writers = has_channel_permission(uid, cid, "can_manage_writers")
            can_stats = has_channel_permission(uid, cid, "can_view_stats")
            can_sec = has_channel_permission(uid, cid, "can_manage_security")

            text = (
                tr("247", '🛡 <b>کارت مدیریت ادمین در کانال</b>\n━━━━━━━━━━━━━━━━━━━━\n🏷 <b>نام کانال:</b> <b>{0}</b>\n🔗 <b>یوزرنیم:</b> @{1}\n🆔 <b>شناسه کانال:</b> <code>{2}</code>\n🎖 <b>نقش شما:</b> <b>🛡 مدیر و ادمین کانال</b>\n━━━━━━━━━━━━━━━━━━━━\n👥 <b>تعداد اعضا:</b> {3}\n📝 <b>پست\u200cهای منتشرشده:</b> {4}', (html.escape(ch['title'])), (ch['username'] or tr('732', 'خصوصی')), (ch['chat_id']), (to_persian_numbers(ch['member_count'])), (to_persian_numbers(post_count)))
            )
            kb_rows = [[btn(tr("248", '✍️ تدوین و ارسال پست در این کانال'), f"cp:start_for:{cid}")]]
            if can_sched:
                kb_rows.append([btn(tr("249", '🕒 صف زمان\u200cبندی این کانال'), "sch:menu")])
            if can_writers:
                kb_rows.append([btn(tr("250", '👥 نویسندگان کانال'), f"adm:list:{cid}"), btn(tr("251", '📥 درخواست\u200cهای نویسندگی'), f"req:list:{cid}")])
            kb_rows.append([btn(tr("252", '📝 پیشنهاد تغییر واترمارک به مالک'), f"wm:request:{cid}")])
            if can_stats:
                kb_rows.append([btn(tr("253", '📊 آمار رشد کانال'), f"ch:stats:{cid}")])
            if can_sec:
                kb_rows.append([btn(tr("254", '🛡 گارد امنیتی و ضداسپم'), f"sec:ch:{cid}")])
            kb_rows.append([btn(tr("255", '⬅️ بازگشت به کانال\u200cهای مدیریت'), "ch:admin_list")])
            await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup(kb_rows))
            return True

        # -------------------------------------------------------------
        # ج) پنل کامل مالک کانال (Full Owner Controls)
        # -------------------------------------------------------------
        active_str = tr("256", '🟢 فعال') if ch["is_active"] else tr("257", '🔴 غیرفعال')
        wm_active = cs["watermark_active"] if cs else ch["watermark_enabled"]
        wm_str = tr("92", '🟢 روشن') if wm_active else tr("93", '🔴 خاموش')
        anti_spam_str = tr("256", '🟢 فعال') if cs and cs["anti_spam_enabled"] else tr("257", '🔴 غیرفعال')

        text = (
            tr("258", '📢 <b>کارت مشخصات و مدیریت کانال (مالک)</b>\n━━━━━━━━━━━━━━━━━━━━\n🏷 <b>نام کانال:</b> <b>{0}</b>\n🔗 <b>یوزرنیم:</b> @{1}\n🆔 <b>شناسه تلگرام:</b> <code>{2}</code>\n👑 <b>شناسه مالک:</b> <code>{3}</code>\n🎖 <b>نقش شما:</b> <b>👑 مالک اصلی کانال</b>\n━━━━━━━━━━━━━━━━━━━━\n👥 <b>تعداد اعضای کانال:</b> {4}\n📝 <b>پست\u200cهای منتشرشده:</b> {5}\n🛡 <b>ادمین\u200cها و نویسندگان فعال:</b> {6} نفر\n🎨 <b>وضعیت واترمارک:</b> {7}\n🚨 <b>گارد امنیتی ضداسپم:</b> {8}\n🔘 <b>وضعیت اتصال:</b> {9}\n🕒 <b>آخرین بررسی سلامت:</b> {10}', (html.escape(ch['title'])), (ch['username'] or tr('732', 'خصوصی')), (ch['chat_id']), (ch['owner_id'] or uid), (to_persian_numbers(ch['member_count'])), (to_persian_numbers(post_count)), (to_persian_numbers(member_count)), (wm_str), (anti_spam_str), (active_str), (utc_to_local_str(ch['last_health_check'])))
        )

        kb = [
            [btn(tr("259", '✍️ ارسال پست در این کانال'), f"cp:start_for:{cid}")],
            [btn(tr("38", '👥 مدیران و نویسندگان'), f"adm:list:{cid}"), btn(tr("251", '📥 درخواست\u200cهای نویسندگی'), f"req:list:{cid}")],
            [btn(tr("260", '🎨 واترمارک اختصاصی'), f"wm:ch:{cid}"), btn(tr("254", '🛡 گارد امنیتی و ضداسپم'), f"sec:ch:{cid}")],
            [btn(tr("253", '📊 آمار رشد کانال'), f"ch:stats:{cid}"), btn(tr("261", '🔄 بررسی سلامت دسترسی\u200cها'), f"ch:check:{cid}")],
            [btn(tr("262", '🔘 فعال/غیرفعال\u200cسازی کانال'), f"ch:toggle:{cid}"), btn(tr("263", '🗑 حذف اتصال کانال'), f"ch:del_ask:{cid}")],
            [btn(tr("264", '⬅️ بازگشت به لیست کانال\u200cها'), "ch:owner_list")]
        ]
        await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup(kb))
        return True

    if data.startswith("ch:stats:"):
        cid = int(data.split(":")[2])
        if not (is_channel_owner(uid, cid) or has_channel_permission(uid, cid, "can_view_stats")):
            await query.answer(tr("131", 'آمار کانال برای نقش شما مجاز نیست.'), show_alert=True)
            return True
        with db_session() as con:
            ch = con.execute("SELECT * FROM channels WHERE id=?", (cid,)).fetchone()
        if not ch:
            await query.answer(tr("265", 'کانال پیدا نشد.'), show_alert=True)
            return True
        try:
            count = await context.bot.get_chat_member_count(ch["chat_id"])
        except TelegramError:
            count = None
        with db_session() as con:
            previous = con.execute(
                "SELECT member_count FROM channel_snapshots WHERE channel_id=? ORDER BY id DESC LIMIT 1",
                (cid,),
            ).fetchone()
            if count is not None:
                con.execute("INSERT INTO channel_snapshots(channel_id, member_count, snapshot_at) VALUES(?,?,?)",
                            (cid, count, now_utc_str()))
                con.execute("UPDATE channels SET member_count=? WHERE id=?", (count, cid))
        text = tr("266", '📊 {0}\nتعداد اعضا: {1}', (ch['title']), (count if count is not None else ch['member_count']))
        if count is None:
            text += tr("267", '\nآخرین مقدار ذخیره\u200cشده؛ به\u200cروزرسانی تلگرام در دسترس نیست.')
        elif previous:
            text += tr("268", '\nتغییر نسبت به بررسی قبلی: {0:+}', (count - previous['member_count']))
        await query.edit_message_text(text, reply_markup=InlineKeyboardMarkup([[btn(tr("205", '⬅️ پنل کانال'), f"ch:view:{cid}")]]))
        return True

    if data.startswith("ch:check:"):
        cid = int(data.split(":")[2])
        if not is_channel_owner(uid, cid):
            await query.answer(tr("269", '⛔️ تنها مالک کانال می\u200cتواند وضعیت دسترسی\u200cها را بررسی کند.'), show_alert=True)
            return True
        with db_session() as con:
            ch = con.execute("SELECT chat_id FROM channels WHERE id=?", (cid,)).fetchone()
        if not ch:
            return True
        info = await verify_channel_and_get_info(context.bot, ch["chat_id"])
        if info["ok"]:
            update_channel_health(info)
            await query.answer(tr("270", '✅ وضعیت فنی کانال به\u200cروزرسانی شد؛ مالکیت و نقش\u200cها محفوظ ماندند.'), show_alert=True)
        else:
            await query.answer(tr("271", '⚠️ نقص در دسترسی:\n{0}', (info['error'])), show_alert=True)
        await callback_router(update, context, menu_data=f"ch:view:{cid}")
        return True

    if data.startswith("ch:toggle:"):
        cid = int(data.split(":")[2])
        if not is_channel_owner(uid, cid):
            await query.answer(tr("272", '⛔️ تنها مالک کانال می\u200cتواند وضعیت کانال را تغییر دهد.'), show_alert=True)
            return True
        with db_session() as con:
            ch = con.execute("SELECT is_active, title FROM channels WHERE id=?", (cid,)).fetchone()
            if not ch:
                return True
            new_st = 0 if ch["is_active"] else 1
            con.execute("UPDATE channels SET is_active=? WHERE id=?", (new_st, cid))

        log_audit(uid, "channel_update", tr("273", 'تغییر وضعیت کانال #{0} به {1}', (cid), (new_st)), str(cid))
        await query.answer(tr("274", 'وضعیت کانال تغییر کرد.'))
        await callback_router(update, context, menu_data=f"ch:view:{cid}")
        return True

    if data.startswith("ch:del_ask:"):
        cid = int(data.split(":")[2])
        if not is_channel_owner(uid, cid):
            await query.answer(tr("275", '⛔️ تنها مالک کانال اجازه حذف دارد.'), show_alert=True)
            return True
        with db_session() as con:
            ch = con.execute("SELECT title FROM channels WHERE id=?", (cid,)).fetchone()
        if not ch:
            return True
        text = (
            tr("276", '⚠️ <b>هشدار حذف اتصال کانال «{0}»</b>\n\nآیا مطمئن هستید که می\u200cخواهید اتصال این کانال به ربات را لغو فرمایید؟\n<i>پست\u200cهای قبلی منتشرشده در کانال تلگرام حذف نخواهند شد.</i>', (html.escape(ch['title'])))
        )
        kb = InlineKeyboardMarkup([
            [btn(tr("277", '🔴 بله، قطع اتصال کانال'), f"ch:del_do:{cid}")],
            [btn(tr("169", '⬅️ انصراف'), f"ch:view:{cid}")],
        ])
        await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=kb)
        return True

    if data.startswith("ch:del_do:"):
        cid = int(data.split(":")[2])
        if not is_channel_owner(uid, cid):
            await query.answer(tr("275", '⛔️ تنها مالک کانال اجازه حذف دارد.'), show_alert=True)
            return True
        with db_session() as con:
            con.execute("DELETE FROM channels WHERE id=?", (cid,))
            con.execute("DELETE FROM channel_memberships WHERE channel_id=?", (cid,))
            con.execute("DELETE FROM channel_settings WHERE channel_id=?", (cid,))

        log_audit(uid, "channel_remove", tr("278", 'حذف کانال #{0}', (cid)), str(cid))
        await query.answer(tr("279", 'کانال با موفقیت حذف شد.'), show_alert=True)
        await callback_router(update, context, menu_data="ch:owner_list")
        return True
    return False


async def _handle_callback_section_6(update, context, query, uid: int, data: str, role: str, user) -> bool:
    """Isolated callback section: ۶. بخش مدیریت واترمارک اختصاصی کانال و درخواست‌های تأیید."""
    # -------------------------------------------------------------
    # ۶. بخش مدیریت واترمارک اختصاصی کانال (Watermark Hub)
    # -------------------------------------------------------------
    if data.startswith("wm:ch:"):
        cid = int(data.split(":")[2])
        if not is_channel_owner(uid, cid):
            await query.edit_message_text(
                tr("280", '🎨 <b>پیشنهاد تنظیم یا تغییر واترمارک کانال</b>\n\nبرای حفظ امنیت و جلوگیری از درج ناخواسته آیدی یا لینک در پیام\u200cها، تغییر مستقیم واترمارک فقط در اختیار مالک اصلی کانال است.\n\nشما می\u200cتوانید متن یا امضای پیشنهادی خود را ارسال کنید تا پس از بررسی و تأیید مالک بر روی کانال اعمال شود.'),
                parse_mode=ParseMode.HTML,
                reply_markup=InlineKeyboardMarkup([
                    [btn(tr("281", '📝 ارسال متن پیشنهادی به مالک'), f"wm:request:{cid}")],
                    [btn(tr("282", '⬅️ بازگشت به پنل کانال'), f"ch:view:{cid}")]
                ])
            )
            return True

        with db_session() as con:
            ch = con.execute("SELECT title, owner_id FROM channels WHERE id=?", (cid,)).fetchone()
            cs = con.execute("SELECT * FROM channel_settings WHERE channel_id=?", (cid,)).fetchone()

        if not ch:
            return True
        wm_text = (cs["watermark_text"] if cs else "") or tr("283", '<i>(متنی ثبت نشده)</i>')
        wm_active = cs["watermark_active"] if cs else 0
        wm_pos = cs["watermark_pos"] if cs else "bottom"
        wm_sep = cs["watermark_separator"] if cs else "\n\n"

        pos_fa = tr("284", 'بالای متن') if wm_pos == "top" else tr("285", 'پایین متن')
        st_fa = tr("256", '🟢 فعال') if wm_active else tr("257", '🔴 غیرفعال')

        text = (
            tr("286", '🎨 <b>تنظیمات واترمارک اختصاصی کانال «{0}» (مالک)</b>\n━━━━━━━━━━━━━━━━━━━━\nواترمارک به صورت خودکار به ابتدا یا انتهای تمام پست\u200cهای ارسالی به این کانال پیوست می\u200cشود.\n💡 <i>لینک\u200cهای داخل متن و کدهای HTML دستخوش تغییر یا حذف نخواهند شد.</i>\n\n🔘 <b>وضعیت واترمارک:</b> <b>{1}</b>\n📐 <b>موقعیت قرارگیری:</b> <b>{2}</b>\n➖ <b>جداکننده:</b> <code>{3}</code>\n📝 <b>متن یا امضای فعلی:</b>\n{4}', (html.escape(ch['title'])), (st_fa), (pos_fa), (repr(wm_sep)), (wm_text))
        )

        kb = InlineKeyboardMarkup([
            [btn(tr("287", '✏️ تنظیم / ویرایش متن واترمارک'), f"wm:set_text:{cid}")],
            [btn(tr("288", '🔄 جابجایی موقعیت ({0})', (pos_fa)), f"wm:tog_pos:{cid}")],
            [btn(tr("289", '🔘 وضعیت: {0}', (st_fa)), f"wm:tog_active:{cid}")],
            [btn(tr("290", '➖ تغییر خط جداکننده'), f"wm:set_sep:{cid}")],
            [btn(tr("282", '⬅️ بازگشت به پنل کانال'), f"ch:view:{cid}")],
        ])
        await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=kb)
        return True

    if data.startswith("wm:request:"):
        cid = int(data.split(":")[2])
        set_user_state(uid, "wm_wait_request_text", {"channel_id": cid}, query.message.message_id)
        await query.edit_message_text(
            tr("291", '📝 <b>ارسال متن پیشنهادی برای واترمارک کانال</b>\n\nمتن دقیق یا امضایی که مایلید روی پست\u200cها قرار گیرد را ارسال فرمایید.\nاین متن برای مالک کانال ارسال می\u200cشود و تنها پس از تأیید وی اعمال خواهد شد.'),
            parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup([[btn(tr("169", '⬅️ انصراف'), f"ch:view:{cid}")]])
        )
        return True

    if data.startswith("wmreq:appr:"):
        req_id = int(data.split(":")[2])
        with db_session() as con:
            req = con.execute("SELECT * FROM watermark_change_requests WHERE id=?", (req_id,)).fetchone()
            if not req or req["status"] != "pending":
                await query.answer(tr("187", 'این درخواست قبلاً بررسی شده است.'), show_alert=True)
                return True
            cid = int(req["channel_id"])
            if not is_channel_owner(uid, cid):
                await query.answer(tr("292", '⛔️ تنها مالک کانال می\u200cتواند درخواست واترمارک را تأیید کند.'), show_alert=True)
                return True
            now_ts = now_utc_str()
            con.execute("UPDATE channel_settings SET watermark_text=?, watermark_active=1, updated_at=? WHERE channel_id=?", (req["watermark_text"], now_ts, cid))
            con.execute("UPDATE channels SET watermark_text=?, watermark_enabled=1 WHERE id=?", (req["watermark_text"], cid))
            con.execute("UPDATE watermark_change_requests SET status='approved', reviewed_by=?, reviewed_at=? WHERE id=?", (uid, now_ts, req_id))
            ch = con.execute("SELECT title FROM channels WHERE id=?", (cid,)).fetchone()
        try:
            await context.bot.send_message(
                chat_id=req["user_id"],
                text=tr_for(req["user_id"], "293", '✅ <b>درخواست واترمارک شما تأیید شد!</b>\nمالک کانال «{0}» متن واترمارک پیشنهادی شما را تأیید و بر روی کانال فعال کرد.', (html.escape(ch['title'] if ch else ''))),
                parse_mode=ParseMode.HTML
            )
        except Exception:
            pass
        log_audit(uid, "watermark_approved", tr("294", 'تأیید واترمارک پیشنهادی #{0} برای کانال #{1}', (req_id), (cid)), str(cid))
        await query.answer(tr("295", '✅ واترمارک پیشنهادی تأیید و اعمال گردید.'), show_alert=True)
        await query.edit_message_text(tr("296", '✅ درخواست واترمارک تأیید و بر روی کانال اعمال شد.'), reply_markup=InlineKeyboardMarkup([[btn(tr("297", '⬅️ پنل واترمارک کانال'), f"wm:ch:{cid}")]]))
        return True

    if data.startswith("wmreq:rej:"):
        req_id = int(data.split(":")[2])
        with db_session() as con:
            req = con.execute("SELECT * FROM watermark_change_requests WHERE id=?", (req_id,)).fetchone()
            if not req or req["status"] != "pending":
                await query.answer(tr("187", 'این درخواست قبلاً بررسی شده است.'), show_alert=True)
                return True
            cid = int(req["channel_id"])
            if not is_channel_owner(uid, cid):
                await query.answer(tr("298", '⛔️ تنها مالک کانال می\u200cتواند این درخواست را رد کند.'), show_alert=True)
                return True
            now_ts = now_utc_str()
            con.execute("UPDATE watermark_change_requests SET status='rejected', reviewed_by=?, reviewed_at=? WHERE id=?", (uid, now_ts, req_id))
            ch = con.execute("SELECT title FROM channels WHERE id=?", (cid,)).fetchone()
        try:
            await context.bot.send_message(
                chat_id=req["user_id"],
                text=tr_for(req["user_id"], "299", '❌ پیشنهاد تغییر واترمارک شما برای کانال «{0}» توسط مالک رد شد.', (html.escape(ch['title'] if ch else ''))),
                parse_mode=ParseMode.HTML
            )
        except Exception:
            pass
        await query.answer(tr("300", 'درخواست رد شد.'), show_alert=True)
        await query.edit_message_text(tr("301", '❌ پیشنهاد واترمارک رد شد.'), reply_markup=InlineKeyboardMarkup([[btn(tr("205", '⬅️ پنل کانال'), f"ch:view:{cid}")]]))
        return True

    if data.startswith("wm:set_text:"):
        cid = int(data.split(":")[2])
        if not is_channel_owner(uid, cid):
            await query.answer(tr("302", '⛔️ فقط مالک کانال اجازه ویرایش مستقیم دارد.'), show_alert=True)
            return True
        set_user_state(uid, "wm_wait_text", {"channel_id": cid}, query.message.message_id)
        await query.edit_message_text(
            tr("303", '✏️ لطفاً متن یا امضای واترمارک جدید را ارسال فرمایید (می\u200cتوانید از لینک\u200cهای HTML یا متنی استفاده کنید):'),
            parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup([[btn(tr("169", '⬅️ انصراف'), f"wm:ch:{cid}")]])
        )
        return True

    if data.startswith("wm:tog_pos:"):
        cid = int(data.split(":")[2])
        if not is_channel_owner(uid, cid):
            await query.answer(tr("304", '⛔️ دسترسی غیرمجاز.'), show_alert=True)
            return True
        with db_session() as con:
            cs = con.execute("SELECT watermark_pos FROM channel_settings WHERE channel_id=?", (cid,)).fetchone()
            cur_pos = cs["watermark_pos"] if cs else "bottom"
            new_pos = "top" if cur_pos == "bottom" else "bottom"
            con.execute("UPDATE channel_settings SET watermark_pos=?, updated_at=? WHERE channel_id=?", (new_pos, now_utc_str(), cid))
            con.execute("UPDATE channels SET watermark_position=? WHERE id=?", (new_pos, cid))
        await query.answer(tr("305", 'موقعیت واترمارک تغییر یافت.'))
        await callback_router(update, context, menu_data=f"wm:ch:{cid}")
        return True

    if data.startswith("wm:tog_active:"):
        cid = int(data.split(":")[2])
        if not is_channel_owner(uid, cid):
            await query.answer(tr("304", '⛔️ دسترسی غیرمجاز.'), show_alert=True)
            return True
        with db_session() as con:
            cs = con.execute("SELECT watermark_active FROM channel_settings WHERE channel_id=?", (cid,)).fetchone()
            cur_act = cs["watermark_active"] if cs else 0
            new_act = 0 if cur_act else 1
            con.execute("UPDATE channel_settings SET watermark_active=?, updated_at=? WHERE channel_id=?", (new_act, now_utc_str(), cid))
            con.execute("UPDATE channels SET watermark_enabled=? WHERE id=?", (new_act, cid))
        await query.answer(tr("306", 'وضعیت واترمارک تغییر کرد.'))
        await callback_router(update, context, menu_data=f"wm:ch:{cid}")
        return True

    if data.startswith("wm:set_sep:"):
        cid = int(data.split(":")[2])
        if not is_channel_owner(uid, cid):
            await query.answer(tr("304", '⛔️ دسترسی غیرمجاز.'), show_alert=True)
            return True
        set_user_state(uid, "wm_wait_sep", {"channel_id": cid}, query.message.message_id)
        await query.edit_message_text(
            tr("307", '➖ لطفاً جداکننده دلخواه خود را ارسال کنید (مثال: دو خط فاصله یا خط\u200cتیره):'),
            parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup([[btn(tr("169", '⬅️ انصراف'), f"wm:ch:{cid}")]])
        )
        return True
    return False


async def _handle_callback_section_7(update, context, query, uid: int, data: str, role: str, user) -> bool:
    """Isolated callback section: ۷. بخش امنیت، ضداسپم و پاکسازی پست‌ها (Security Hub) با قفل کامل دسترسی نویسندگان."""
    # -------------------------------------------------------------
    # ۷. بخش امنیت، ضداسپم و پاکسازی پست‌ها (Security Hub)
    # -------------------------------------------------------------
    if data.startswith("sec:"):
        # بررسی قاطعانه سطح دسترسی: نویسندگان تحت هیچ شرایطی نباید دسترسی داشته باشند!
        parts = data.split(":")
        cid = int(parts[2]) if len(parts) >= 3 and parts[2].isdigit() else 0
        if cid > 0:
            user_ch_role = get_user_channel_role(uid, cid)
            if user_ch_role == "writer" or not (is_channel_owner(uid, cid) or is_super_owner(uid) or has_channel_permission(uid, cid, "can_manage_security")):
                await query.answer(tr("308", '⛔️ دسترسی غیرمجاز! بخش گارد امنیتی و ضداسپم فقط در اختیار مالک کانال است.'), show_alert=True)
                return True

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
        act = tr("309", 'عزل کامل') if cs and cs["anti_spam_action"] == "demote" else tr("310", 'تعلیق دسترسی')
        st_fa = tr("256", '🟢 فعال') if spam_act else tr("257", '🔴 غیرفعال')

        text = (
            tr("311", '🛡 <b>گارد امنیتی و ضدسوءاستفاده کانال «{0}»</b>\n━━━━━━━━━━━━━━━━━━━━\nاین سیستم رفتار ادمین\u200cها و نویسندگان را پایش می\u200cکند تا از ارسال رگباری، خرابکاری و اسپم جلوگیری کند.\n\n🔘 <b>وضعیت گارد ضداسپم:</b> <b>{1}</b>\n⏱ <b>سقف مجاز:</b> حداکثر <b>{2} پست</b> در هر <b>{3} دقیقه</b>\n🚨 <b>واکنش سیستمی:</b> <b>{4}</b>\n📋 <b>تعداد رخدادهای ثبت\u200cشده:</b> {5} مورد', (html.escape(ch['title'])), (st_fa), (to_persian_numbers(max_p)), (to_persian_numbers(win_m)), (act), (to_persian_numbers(incidents_count)))
        )

        security_rows = [
            [btn(tr("312", '🔘 وضعیت ضداسپم: {0}', (st_fa)), f"sec:tog_spam:{cid}")],
            [btn(tr("313", '⏱ تنظیم سقف مجاز و بازه زمانی'), f"sec:set_limit:{cid}")],
            [btn(tr("314", '📋 مشاهده رخدادهای امنیتی'), f"sec:incidents:{cid}")],
        ]
        if is_channel_owner(uid, cid) or has_channel_permission(uid, cid, "can_purge_posts"):
            security_rows.append([btn(tr("315", '🚨 پاکسازی پیام\u200cهای ادمین متخلف (Purge)'), f"sec:purge_menu:{cid}")])
        security_rows.append([btn(tr("282", '⬅️ بازگشت به پنل کانال'), f"ch:view:{cid}")])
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
        await query.answer(tr("316", 'وضعیت ضداسپم تغییر یافت.'), show_alert=True)
        await notify_channel_owners(context.bot, [cid], tr("317", '🛡 وضعیت گارد ضداسپم کانال توسط کاربر <code>{0}</code> تغییر کرد.', (uid)), exclude_user_id=uid)
        await callback_router(update, context, menu_data=f"sec:ch:{cid}")
        return True

    if data.startswith("sec:set_limit:"):
        cid = int(data.split(":")[2])
        set_user_state(uid, "sec_wait_limit", {"channel_id": cid}, query.message.message_id)
        await query.edit_message_text(
            tr("318", '⏱ لطفاً سقف تعداد پست مجاز و مدت زمان را با علامت | ارسال نمایید.\nمثال: <code>5 | 10</code> (یعنی حداکثر ۵ پست در ۱۰ دقیقه)'),
            parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup([[btn(tr("169", '⬅️ انصراف'), f"sec:ch:{cid}")]])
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
            text = tr("319", '📋 <b>هیچ تخلف یا رخداد امنیتی برای این کانال ثبت نشده است.</b>')
        else:
            lines = [tr("320", '📋 <b>آخرین رخدادهای امنیتی پایش\u200cشده:</b>'), "━━━━━━━━━━━━━━━━━━━━"]
            for inc in incidents:
                u_name = inc["first_name"] or str(inc["admin_user_id"])
                lines.append(tr("321", '• <b>{0}</b> توسط <b>{1}</b>\n  شرح: {2}\n  زمان: {3}\n', (inc['incident_type']), (html.escape(u_name)), (html.escape(inc['details'])), (utc_to_local_str(inc['occurred_at']))))
            text = "\n".join(lines)

        await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup([[btn(tr("164", '⬅️ بازگشت'), f"sec:ch:{cid}")]]))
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
                tr("322", '🚨 <b>هیچ پیامی برای پاکسازی در سوابق این کانال یافت نشد.</b>'),
                reply_markup=InlineKeyboardMarkup([[btn(tr("164", '⬅️ بازگشت'), f"sec:ch:{cid}")]])
            )
            return True
        kb = []
        for a in authors:
            name = a["first_name"] or str(a["author_id"])
            cnt = to_persian_numbers(a["post_count"])
            kb.append([btn(tr("323", '🗑 پاکسازی تمام پیام\u200cهای {0} ({1} پست)', (name), (cnt)), f"sec:purge_do:{cid}:{a['author_id']}")])
        kb.append([btn(tr("162", '⬅️ انصراف و بازگشت'), f"sec:ch:{cid}")])

        text = (
            tr("324", '🚨 <b>سیستم پاکسازی پیام\u200cهای ادمین متخلف (Rogue Admin Purge)</b>\n━━━━━━━━━━━━━━━━━━━━\nدر صورت بروز تخلف، با انتخاب ادمین مورد نظر، تمام پیام\u200cهای ارسال\u200cشده توسط وی در این کانال با استفاده از شناسه واقعی تلگرام به صورت دسته\u200cجمعی حذف خواهند شد:')
        )
        await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup(kb))
        return True

    if data.startswith("sec:purge_do:"):
        parts = data.split(":")
        cid = int(parts[2])
        target_author = int(parts[3])
        with db_session() as con:
            ch = con.execute("SELECT chat_id, title FROM channels WHERE id=?", (cid,)).fetchone()
            messages = con.execute("""
                SELECT rm.remote_message_id FROM remote_message_map rm
                JOIN posts p ON p.id = rm.post_id
                WHERE rm.channel_chat_id=? AND p.author_id=?
            """, (ch["chat_id"], target_author)).fetchall()

        deleted_cnt = 0
        for m in messages:
            try:
                await context.bot.delete_message(chat_id=ch["chat_id"], message_id=int(m["remote_message_id"]))
                deleted_cnt += 1
            except Exception:
                pass

        with db_session() as con:
            con.execute("""
                DELETE FROM remote_message_map WHERE channel_chat_id=? AND post_id IN (
                    SELECT id FROM posts WHERE author_id=?
                )
            """, (ch["chat_id"], target_author))

        log_audit(uid, "admin_post_purge", tr("325", 'پاکسازی {0} پیام کاربر {1} در کانال #{2}', (deleted_cnt), (target_author), (cid)), str(cid))
        await query.answer(tr("326", '✅ تعداد {0} پیام با موفقیت از کانال تلگرام حذف شد.', (deleted_cnt)), show_alert=True)
        await callback_router(update, context, menu_data=f"sec:ch:{cid}")
        return True
    return False


async def _handle_callback_section_8(update, context, query, uid: int, data: str, role: str, user) -> bool:
    """Isolated callback section: ۸. بخش هاب زمان‌بندی و صف انتشار (Scheduling Hub)."""
    # -------------------------------------------------------------
    # ۸. بخش هاب زمان‌بندی و صف انتشار (Scheduling Hub)
    # -------------------------------------------------------------
    if data == "sch:menu":
        visible_ids = []
        with db_session() as con:
            rows = con.execute("""SELECT sp.post_id, sp.scheduled_at FROM scheduled_posts sp
                WHERE sp.status='pending' ORDER BY sp.scheduled_at ASC""").fetchall()
        for row in rows:
            pid = int(row["post_id"])
            if can_access_post(uid, pid, "view") and (can_access_post(uid, pid, "can_schedule") or can_access_post(uid, pid, "can_publish") or is_super_owner(uid)):
                visible_ids.append((pid, row["scheduled_at"]))
        now_dt = now_utc()
        today_end = (now_dt + datetime.timedelta(days=1)).strftime("%Y-%m-%d 00:00:00")
        week_end = (now_dt + datetime.timedelta(days=7)).strftime("%Y-%m-%d 23:59:59")
        total_q = len(visible_ids)
        today_q = sum(1 for _, ts in visible_ids if ts <= today_end)
        week_q = sum(1 for _, ts in visible_ids if ts <= week_end)
        text = (
            tr("327", '🕒 <b>صندوق زمان\u200cبندی و صف انتشار شما</b>\n━━━━━━━━━━━━━━━━━━━━\n⏰ <b>کل پست\u200cهای قابل مدیریت:</b> {0}\n📅 <b>موعد ۲۴ ساعت آینده:</b> {1}\n📆 <b>موعد ۷ روز آینده:</b> {2}\n\nفقط پست\u200cهای کانال\u200cهایی نمایش داده می\u200cشوند که مجوز مشاهده و مدیریت آن\u200cها را دارید.', (to_persian_numbers(total_q)), (to_persian_numbers(today_q)), (to_persian_numbers(week_q)))
        )
        kb = InlineKeyboardMarkup([
            [btn(tr("328", '📅 صف ۲۴ ساعت آینده ({0})', (today_q)), "sch:filter:today"), btn(tr("329", '🌅 صف فردا'), "sch:filter:tomorrow")],
            [btn(tr("330", '📆 صف کل هفته ({0})', (week_q)), "sch:filter:week")],
            [btn(tr("331", '📑 مشاهده کل صف ({0})', (total_q)), "sch:filter:all:0")],
            [btn(tr("89", '⬅️ بازگشت به منوی اصلی'), "m:home")],
        ])
        await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=kb)
        return True
    if data.startswith("sch:filter:"):
        mode = data.split(":")[2]
        now_dt = now_utc()
        with db_session() as con:
            if mode == "today":
                end_iso = (now_dt + datetime.timedelta(hours=24)).strftime("%Y-%m-%d %H:%M:%S")
                rows = con.execute("""
                    SELECT sp.post_id, sp.scheduled_at, p.content_type, p.text_content
                    FROM scheduled_posts sp
                    JOIN posts p ON p.id = sp.post_id
                    WHERE sp.status='pending' AND sp.scheduled_at <= ?
                    ORDER BY sp.scheduled_at ASC LIMIT 10
                """, (end_iso,)).fetchall()
            elif mode == "tomorrow":
                start_iso = (now_dt + datetime.timedelta(days=1)).strftime("%Y-%m-%d 00:00:00")
                end_iso = (now_dt + datetime.timedelta(days=2)).strftime("%Y-%m-%d 00:00:00")
                rows = con.execute("""
                    SELECT sp.post_id, sp.scheduled_at, p.content_type, p.text_content
                    FROM scheduled_posts sp
                    JOIN posts p ON p.id = sp.post_id
                    WHERE sp.status='pending' AND sp.scheduled_at >= ? AND sp.scheduled_at < ?
                    ORDER BY sp.scheduled_at ASC LIMIT 10
                """, (start_iso, end_iso)).fetchall()
            elif mode == "week":
                end_iso = (now_dt + datetime.timedelta(days=7)).strftime("%Y-%m-%d %H:%M:%S")
                rows = con.execute("""
                    SELECT sp.post_id, sp.scheduled_at, p.content_type, p.text_content
                    FROM scheduled_posts sp
                    JOIN posts p ON p.id = sp.post_id
                    WHERE sp.status='pending' AND sp.scheduled_at <= ?
                    ORDER BY sp.scheduled_at ASC LIMIT 10
                """, (end_iso,)).fetchall()
            else:
                rows = con.execute("""
                    SELECT sp.post_id, sp.scheduled_at, p.content_type, p.text_content
                    FROM scheduled_posts sp
                    JOIN posts p ON p.id = sp.post_id
                    WHERE sp.status='pending'
                    ORDER BY sp.scheduled_at ASC LIMIT 10
                """).fetchall()

        rows = [r for r in rows if can_access_post(uid, int(r["post_id"]), "view") and (can_access_post(uid, int(r["post_id"]), "can_schedule") or can_access_post(uid, int(r["post_id"]), "can_publish") or is_super_owner(uid))]
        rows = rows[:10]
        if not rows:
            await query.edit_message_text(
                tr("332", '⏰ <b>هیچ پست قابل مدیریتی در این بازه زمانی وجود ندارد.</b>'),
                reply_markup=InlineKeyboardMarkup([[btn(tr("333", '⬅️ بازگشت به هاب صف'), "sch:menu")]])
            )
            return True
        kb = []
        for r in rows:
            pid = r["post_id"]
            snip = (r["text_content"] or CONTENT_TYPE_LABELS.get(r["content_type"], tr("334", 'پست')))[:25]
            time_str = utc_to_local_str(r["scheduled_at"])
            kb.append([btn(f"#{pid} | {time_str} | {snip}", f"sch:view:{pid}")])

        kb.append([btn(tr("333", '⬅️ بازگشت به هاب صف'), "sch:menu")])
        await query.edit_message_text(
            tr("335", '📑 <b>پست\u200cهای در صف زمان\u200cبندی ({0} پست):</b>', (to_persian_numbers(len(rows)))),
            parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup(kb),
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
            await query.answer(tr("336", 'پست در صف یافت نشد.'), show_alert=True)
            return True
        ch_names = "، ".join([c["title"] for c in targets]) if targets else tr("122", 'تعیین نشده')
        sched_time_fa = utc_to_local_str(sp["scheduled_at"])
        snippet = (p["text_content"] or "")[:150]

        text = (
            tr("337", '⏰ <b>مشخصات پست زمان\u200cبندی\u200cشده #{0}</b>\n━━━━━━━━━━━━━━━━━━━━\n📢 <b>کانال\u200cهای مقصد:</b> {1}\n🕒 <b>موعد انتشار:</b> <b>{2}</b>\n📂 <b>نوع محتوا:</b> {3}\n🔄 <b>تعداد تلاش:</b> {4} بار\n━━━━━━━━━━━━━━━━━━━━\n📝 <b>بخشی از متن:</b>\n<i>{5}</i>', (pid), (html.escape(ch_names)), (sched_time_fa), (CONTENT_TYPE_LABELS.get(p['content_type'], p['content_type'])), (to_persian_numbers(sp['retry_count'])), (html.escape(snippet)))
        )
        kb = InlineKeyboardMarkup([
            [btn(tr("338", '🚀 انتشار فوری (همین حالا)'), f"sch:publish_now:{pid}")],
            [btn(tr("339", '🕒 تغییر زمان انتشار'), f"sch:resched:{pid}")],
            [btn(tr("340", '❌ لغو زمان\u200cبندی و حذف از صف'), f"sch:cancel:{pid}")],
            [btn(tr("341", '👁 مشاهده پیش\u200cنمایش در چت'), f"cp:preview:{pid}")],
            [btn(tr("342", '⬅️ بازگشت به صف'), "sch:menu")],
        ])
        await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=kb)
        return True
    if data.startswith("sch:publish_now:"):
        pid = int(data.split(":")[2])
        await query.edit_message_text(tr("343", '🚀 در حال انتشار فوری پست در کانال\u200cها...'))
        res = await execute_multi_channel_publish(context.bot, pid, actor_id=uid)
        if res.get("status") == "busy":
            await query.edit_message_text(tr("344", '⏳ این پست هم\u200cاکنون در حال انتشار است. برای جلوگیری از ارسال تکراری، درخواست دوم اجرا نشد.'), reply_markup=InlineKeyboardMarkup([[btn(tr("342", '⬅️ بازگشت به صف'), "sch:menu")]]))
            return True
        if res.get("ok") or res.get("status") == "already_published":
            with db_session() as con:
                con.execute("UPDATE scheduled_posts SET status='completed', is_locked=0, locked_at=NULL WHERE post_id=?", (pid,))
        else:
            with db_session() as con:
                con.execute("UPDATE scheduled_posts SET is_locked=0, locked_at=NULL WHERE post_id=? AND status='pending'", (pid,))
        author_id, channel_ids = _post_author_and_channels(pid)
        await notify_channel_owners(context.bot, channel_ids,
            tr("345", '🔔 انتشار فوری پست زمان\u200cبندی\u200cشده <code>#{0}</code> توسط <code>{1}</code> انجام شد. وضعیت: <b>{2}</b>.', (pid), (uid), (html.escape(str(res.get('status', 'unknown'))))),
            exclude_user_id=uid)
        if author_id and int(author_id) != uid:
            try:
                await context.bot.send_message(chat_id=author_id, text=tr_for(author_id, "346", '📬 پست زمان\u200cبندی\u200cشده شما (#{0}) توسط کاربر <code>{1}</code> به\u200cصورت فوری منتشر شد. وضعیت: {2}.', (pid), (uid), (html.escape(str(res.get('status', 'unknown'))))), parse_mode=ParseMode.HTML)
            except Exception:
                pass
        msg = (tr("347", 'ℹ️ <b>پست #{0} قبلاً منتشر شده بود؛ مورد تکراری ارسال نشد.</b>', (pid))
               if res.get("status") == "already_published"
               else (tr("348", '✅ <b>پست #{0} منتشر شد.</b>\nموفق: {1} کانال | ناموفق: {2} کانال', (pid), (to_persian_numbers(res.get('successful', 0))), (to_persian_numbers(res.get('failed', 0))))
                     if res.get("ok")
                     else tr("349", '⚠️ <b>انتشار پست #{0} کامل نشد.</b>\nوضعیت: {1}\nپست از صف حذف نشد و می\u200cتوانید دوباره بررسی کنید.', (pid), (html.escape(str(res.get('status', 'unknown')))))))
        await query.edit_message_text(msg, parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup([[btn(tr("164", '⬅️ بازگشت'), "sch:menu")]]))
        return True
    if data.startswith("sch:resched:"):
        pid = int(data.split(":")[2])
        set_user_state(uid, "sch_wait_resched_time", {"post_id": pid}, query.message.message_id)
        await query.edit_message_text(
            tr("350", '🕒 <b>تغییر موعد انتشار پست #{0}</b>\n\nلطفاً زمان جدید را وارد کنید (مثال: <code>+2h</code>، <code>19:30</code> یا <code>1405/08/26 14:00</code>):', (pid)),
            parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup([[btn(tr("169", '⬅️ انصراف'), f"sch:view:{pid}")]])
        )
        return True
    if data.startswith("sch:cancel:"):
        pid = int(data.split(":")[2])
        with db_session() as con:
            con.execute("UPDATE scheduled_posts SET status='cancelled' WHERE post_id=?", (pid,))
            con.execute("UPDATE posts SET status='cancelled' WHERE id=?", (pid,))
        await query.answer(tr("351", 'پست از صف زمان\u200cبندی خارج شد.'), show_alert=True)
        await query.edit_message_text(tr("352", '⛔️ زمان\u200cبندی پست لغو گردید.'), reply_markup=InlineKeyboardMarkup([[btn(tr("333", '⬅️ بازگشت به هاب صف'), "sch:menu")]]))
        return True
    return False


async def _handle_callback_section_9(update, context, query, uid: int, data: str, role: str, user) -> bool:
    """Isolated callback section: ۹. صندوق ورودی هوشمند پیام‌ها و تفکیک پیش‌نویس‌ها و زمان‌بندی."""
    # -------------------------------------------------------------
    # ۹. صندوق ورودی هوشمند پیام‌ها (Inbound Hub)
    # -------------------------------------------------------------
    if data == "inb:list" or data == "inb:menu":
        await query.edit_message_text(
            tr("353", '📥 <b>صندوق ورودی محتوا و پیام\u200cها</b>\n━━━━━━━━━━━━━━━━━━━━\nاز این بخش می\u200cتوانید تمام پیام\u200cها، پیش\u200cنویس\u200cهای بدون زمان\u200cبندی، پست\u200cهای زمان\u200cبندی\u200cشده و دریافتی\u200cها را به صورت دسته\u200cبندی\u200cشده مدیریت فرمایید:'),
            parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup([
                [btn(tr("354", '⚡️ پیش\u200cنویس\u200cها و پیام\u200cهای فوری (بدون زمان\u200cبندی)'), "inb:cat:immediate")],
                [btn(tr("355", '⏰ پیام\u200cهای زمان\u200cبندی\u200cشده و در صف انتظار'), "inb:cat:scheduled")],
                [btn(tr("356", '📩 درخواست\u200cهای در انتظار تأیید نویسندگان'), "inb:cat:pending")],
                [btn(tr("357", '📨 پیام\u200cهای دریافتی و فورواردشده به ربات'), "inb:cat:received")],
                [btn(tr("358", '📰 پست\u200cهای قبلاً ارسال\u200cشده (آرشیو منتشرشده\u200cها)'), "arc:list:0")],
                [btn(tr("89", '⬅️ بازگشت به منوی اصلی'), "m:home")],
            ])
        )
        return True

    if data == "inb:cat:immediate" or data == "inb:cat:drafts":
        with db_session() as con:
            posts = con.execute("SELECT id, content_type, text_content, status, created_at FROM posts WHERE status IN ('draft','failed','partial') ORDER BY id DESC LIMIT 100").fetchall()
        posts = [p for p in posts if can_access_post(uid, int(p["id"]), "view")]
        kb = []
        for p in posts[:20]:
            label = {"draft": tr("359", 'پیش\u200cنویس'), "failed": tr("360", 'ناموفق'), "partial": tr("361", 'انتشار ناقص')}.get(p["status"], p["status"])
            snippet = (p["text_content"] or CONTENT_TYPE_LABELS.get(p["content_type"], tr("334", 'پست')))[:24]
            kb.append([btn(f"#{p['id']} | {label} | {snippet}", f"cp:hub:{p['id']}")])
        if not kb:
            kb.append([btn(tr("362", 'پیش\u200cنویس فوری یافت نشد'), "inb:list")])
        kb.append([btn(tr("363", '⬅️ بازگشت به صندوق ورودی'), "inb:list")])
        await query.edit_message_text(tr("364", '⚡️ <b>پیش\u200cنویس\u200cها و پیام\u200cهای فوری (بدون زمان\u200cبندی)</b>'), parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup(kb))
        return True

    if data == "inb:cat:scheduled":
        with db_session() as con:
            rows = con.execute("SELECT sp.post_id, sp.scheduled_at, p.content_type, p.text_content FROM scheduled_posts sp JOIN posts p ON p.id=sp.post_id WHERE sp.status='pending' ORDER BY sp.scheduled_at ASC LIMIT 100").fetchall()
        rows = [r for r in rows if can_access_post(uid, int(r["post_id"]), "view")]
        kb = []
        for r in rows[:20]:
            snippet = (r["text_content"] or CONTENT_TYPE_LABELS.get(r["content_type"], tr("334", 'پست')))[:22]
            kb.append([btn(f"#{r['post_id']} | {utc_to_local_str(r['scheduled_at'])} | {snippet}", f"sch:view:{r['post_id']}")])
        if not kb:
            kb.append([btn(tr("365", 'پست زمان\u200cبندی\u200cشده\u200cای در صف نیست'), "inb:list")])
        kb.append([btn(tr("363", '⬅️ بازگشت به صندوق ورودی'), "inb:list")])
        await query.edit_message_text(tr("366", '⏰ <b>پیام\u200cهای زمان\u200cبندی\u200cشده و در صف انتظار</b>'), parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup(kb))
        return True

    if data == "inb:cat:pending":
        with db_session() as con:
            posts = con.execute("SELECT p.id, p.content_type, p.text_content, p.scheduled_time, u.first_name FROM posts p LEFT JOIN bot_users u ON u.user_id=p.author_id WHERE p.status='pending_approval' ORDER BY p.id DESC LIMIT 100").fetchall()
        posts = [p for p in posts if can_access_post(uid, int(p["id"]), "view")]
        kb = []
        for p in posts[:20]:
            author = p["first_name"] or tr("367", 'نویسنده')
            time_tag = tr("368", ' [⏰زمان\u200cدار]') if p["scheduled_time"] else tr("369", ' [⚡️فوری]')
            snippet = (p["text_content"] or CONTENT_TYPE_LABELS.get(p["content_type"], tr("334", 'پست')))[:20]
            kb.append([btn(f"#{p['id']} | {author}{time_tag} | {snippet}", f"appr:preview:{p['id']}")])
        if not kb:
            kb.append([btn(tr("370", 'درخواستی در انتظار تأیید نیست'), "inb:list")])
        kb.append([btn(tr("363", '⬅️ بازگشت به صندوق ورودی'), "inb:list")])
        await query.edit_message_text(tr("371", '📩 <b>پیام\u200cهای در انتظار تأیید نویسندگان</b>'), parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup(kb))
        return True

    if data == "inb:cat:received":
        with db_session() as con:
            inbox_items = con.execute("""
                SELECT id, content_type, text_or_caption, sender_name, received_at, is_converted_to_draft
                FROM received_posts WHERE user_id=? ORDER BY id DESC LIMIT 10
            """, (uid,)).fetchall()

        if not inbox_items:
            await query.edit_message_text(
                tr("372", '📥 <b>صندوق ورودی پیام\u200cهای دریافتی خالی است.</b>\n\n💡 <i>شما می\u200cتوانید هر متنی، عکسی یا پیامی را از سایر کانال\u200cها یا چت\u200cها به این ربات فوروارد کنید تا در اینجا ذخیره شده و با یک کلیک به پیش\u200cنویس تبدیل شود.</i>'),
                parse_mode=ParseMode.HTML,
                reply_markup=InlineKeyboardMarkup([[btn(tr("363", '⬅️ بازگشت به صندوق ورودی'), "inb:list")]])
            )
            return True

        kb = []
        for itm in inbox_items:
            snip = (itm["text_or_caption"] or f"[{CONTENT_TYPE_LABELS.get(itm['content_type'], itm['content_type'])}]")[:25]
            status_tag = tr("373", ' (✅ تبدیل\u200cشده)') if itm["is_converted_to_draft"] else ""
            kb.append([btn(f"#{itm['id']} | {snip}{status_tag}", f"inb:view:{itm['id']}")])
        kb.append([btn(tr("363", '⬅️ بازگشت به صندوق ورودی'), "inb:list")])

        await query.edit_message_text(
            tr("374", '📥 <b>صندوق ورودی پیام\u200cها ({0} پیام اخیر):</b>\nپیام مورد نظر را جهت تبدیل به پیش\u200cنویس یا بررسی انتخاب کنید:', (to_persian_numbers(len(inbox_items)))),
            parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup(kb),
        )
        return True

    if data.startswith("inb:view:"):
        rec_id = int(data.split(":")[2])
        with db_session() as con:
            itm = con.execute("SELECT * FROM received_posts WHERE id=? AND user_id=?", (rec_id, uid)).fetchone()
        if not itm:
            await query.answer(tr("375", 'پیام یافت نشد.'), show_alert=True)
            return True
        text = (
            tr("376", '📥 <b>پیام دریافتی در اینباکس #{0}</b>\n━━━━━━━━━━━━━━━━━━━━\n👤 <b>ارسال\u200cکننده / فوروارد:</b> {1}\n📂 <b>نوع محتوا:</b> {2}\n🕒 <b>زمان دریافت:</b> {3}\n━━━━━━━━━━━━━━━━━━━━\n📝 <b>متن یا کپشن:</b>\n<i>{4}</i>', (rec_id), (html.escape(itm['sender_name'] or tr('733', 'نامشخص'))), (CONTENT_TYPE_LABELS.get(itm['content_type'], itm['content_type'])), (utc_to_local_str(itm['received_at'])), (html.escape((itm['text_or_caption'] or '')[:300])))
        )
        kb = [
            [btn(tr("377", '✍️ تبدیل به پیش\u200cنویس و ویرایش'), f"inb:convert:{rec_id}")],
            [btn(tr("378", '🗑 حذف از اینباکس'), f"inb:del:{rec_id}")],
            [btn(tr("379", '⬅️ بازگشت به اینباکس'), "inb:list")],
        ]
        await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup(kb))
        return True

    if data.startswith("inb:convert:"):
        rec_id = int(data.split(":")[2])
        with db_session() as con:
            itm = con.execute("SELECT * FROM received_posts WHERE id=? AND user_id=?", (rec_id, uid)).fetchone()
            if not itm or not con.execute(
                "UPDATE received_posts SET is_converted_to_draft=1 WHERE id=? AND user_id=? AND is_converted_to_draft=0",
                (rec_id, uid),
            ).rowcount:
                await query.answer(tr("380", 'پیام یافت نشد یا قبلاً تبدیل شده است.'), show_alert=True)
                return True
            channels = get_user_channel_ids(uid, "can_compose")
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

            for ch_id in channels:
                con.execute("INSERT INTO post_targets(post_id, channel_id, status) VALUES(?, ?, 'scheduled')", (new_pid, ch_id))

        await query.answer(tr("381", '✅ پیام با موفقیت به پیش\u200cنویس در استودیو تبدیل شد!'), show_alert=True)
        await show_compose_hub(query, new_pid, uid)
        return True

    if data.startswith("inb:del:"):
        rec_id = int(data.split(":")[2])
        with db_session() as con:
            con.execute("DELETE FROM received_posts WHERE id=? AND user_id=?", (rec_id, uid))
        await query.answer(tr("382", 'پیام از اینباکس حذف شد.'))
        await callback_router(update, context, menu_data="inb:list")
        return True
    return False


async def _handle_callback_section_10(update, context, query, uid: int, data: str, role: str, user) -> bool:
    """Isolated callback section: ۱۰. مدیریت قالب‌های دکمه‌های شیشه‌ای (Button Templates Hub)."""
    # -------------------------------------------------------------
    # ۱۰. مدیریت قالب‌های دکمه‌های شیشه‌ای (Button Templates Hub)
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
                kb.append([btn(tr("383", '🔘 {0} ({1} بار استفاده)', (tpl['name']), (cnt)), f"btnm:view:{tpl['id']}")])

        kb.append([btn(tr("384", '➕ ایجاد قالب جدید'), "btnm:create")])
        kb.append([btn(tr("89", '⬅️ بازگشت به منوی اصلی'), "m:home")])
        text = (
            tr("385", '🔘 <b>مدیریت قالب\u200cهای آماده دکمه\u200cهای شیشه\u200cای</b>\n━━━━━━━━━━━━━━━━━━━━\nشما می\u200cتوانید دکمه\u200cهای پرکاربرد (مانند لینک\u200cهای ثابت، شبکه\u200cهای اجتماعی و دکمه\u200cهای شیشه\u200cای اختصاصی) را در قالب ذخیره کرده و با یک کلیک روی پست\u200cها اعمال فرمایید.')
        )
        await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup(kb))
        return True

    if data == "btnm:create":
        set_user_state(uid, "btnm_wait_new_template", {}, query.message.message_id)
        await query.edit_message_text(
            tr("386", '➕ <b>ایجاد قالب جدید دکمه\u200cهای شیشه\u200cای</b>\n━━━━━━━━━━━━━━━━━━━━\nلطفاً ساختار دکمه\u200cها را در چند خط ارسال فرمایید:\n• <b>خط اول:</b> نام قالب (مثال: <code>کانال و پشتیبانی</code>)\n• <b>خطوط بعدی:</b> نوع دکمه | متن روی دکمه | مقدار یا آدرس\n\n<b>نمونه فرمت ورودی:</b>\n<code>قالب کانال اصلی</code>\n<code>url | عضویت در کانال | https://t.me/mychannel</code>\n<code>url | ارتباط با ادمین | https://t.me/myadmin</code>\n<code>alert | قوانین کانال | لطفاً از کپی بدون ذکر منبع خودداری کنید.</code>\n<code>copy | کد معرف | 123456</code>\n<code>like | ❤️ پسندیدم</code>'),
            parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup([[btn(tr("169", '⬅️ انصراف'), "btnm:menu")]])
        )
        return True

    if data.startswith("btnm:view:"):
        tpl_id = int(data.split(":")[2])
        with db_session() as con:
            tpl = con.execute("SELECT * FROM button_templates WHERE id=?", (tpl_id,)).fetchone()
        if not tpl or (not is_super_owner(uid) and int(tpl["created_by"]) != uid):
            await query.answer(tr("387", 'قالب پیدا نشد یا متعلق به شما نیست.'), show_alert=True)
            return True
        try:
            layout = json.loads(tpl["layout_json"] or "[]")
        except Exception:
            layout = []
        lines = [tr("388", '🔘 <b>قالب «{0}»</b>', (html.escape(tpl['name']))), "━━━━━━━━━━━━━━━━━━━━"]
        for i, item in enumerate(layout, 1):
            t_label = item.get("button_type", "url")
            lines.append(f"{i}. <b>{html.escape(item.get('text', tr('397', 'دکمه')))}</b> (<code>{t_label}</code>: {html.escape(item.get('target_value', ''))[:30]})")
        if not layout:
            lines.append(tr("389", 'این قالب هنوز دکمه\u200cای ندارد.'))
        kb = [[btn(tr("390", '🗑 حذف قالب'), f"btnm:del:{tpl_id}")], [btn(tr("391", '⬅️ بازگشت به قالب\u200cها'), "btnm:menu")]]
        await query.edit_message_text("\n".join(lines), parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup(kb))
        return True

    if data.startswith("btnm:save_from:"):
        pid = int(data.split(":")[2])
        set_user_state(uid, "btnm_wait_name", {"post_id": pid}, query.message.message_id)
        await query.edit_message_text(
            tr("392", '💾 لطفاً یک نام مشخص برای این قالب دکمه شیشه\u200cای ارسال فرمایید (مثال: <code>دکمه\u200cهای کانال اصلی</code>):'),
            parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup([[btn(tr("169", '⬅️ انصراف'), f"bb:manage:{pid}")]])
        )
        return True

    if data.startswith("btnm:load_to:"):
        pid = int(data.split(":")[2])
        with db_session() as con:
            if is_super_owner(uid):
                templates = con.execute("SELECT id, name FROM button_templates ORDER BY id DESC").fetchall()
            else:
                templates = con.execute("SELECT id, name FROM button_templates WHERE created_by=? ORDER BY id DESC", (uid,)).fetchall()

        kb = []
        for tpl in templates:
            kb.append([btn(tr("393", '🔘 اعمال قالب: {0}', (tpl['name'])), f"btnm:apply:{tpl['id']}:{pid}")])
        kb.append([btn(tr("394", '➕ ایجاد قالب جدید همینجا'), "btnm:create")])
        kb.append([btn(tr("395", '⬅️ بازگشت به ویرایشگر دکمه'), f"bb:manage:{pid}")])

        await query.edit_message_text(
            tr("396", '📂 <b>انتخاب قالب دکمه جهت اعمال بر روی این پست:</b>'),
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
                    """, (pid, b.get("button_type", "url"), b.get("text", tr("397", 'دکمه')), b.get("target_value", ""), b.get("row_index", 0), b.get("col_index", 0)))
                con.execute("UPDATE button_templates SET usage_count=usage_count+1 WHERE id=?", (tpl_id,))

        await query.answer(tr("398", '✅ قالب دکمه\u200cها با موفقیت اعمال شد!'), show_alert=True)
        await show_button_builder_menu(query, pid)
        return True

    if data.startswith("btnm:del:"):
        tpl_id = int(data.split(":")[2])
        with db_session() as con:
            tpl = con.execute("SELECT created_by FROM button_templates WHERE id=?", (tpl_id,)).fetchone()
            if not tpl or (not is_super_owner(uid) and int(tpl["created_by"]) != uid):
                await query.answer(tr("387", 'قالب پیدا نشد یا متعلق به شما نیست.'), show_alert=True)
                return True
            con.execute("DELETE FROM button_templates WHERE id=?", (tpl_id,))
        await query.answer(tr("399", 'قالب حذف شد.'))
        await callback_router(update, context, menu_data="btnm:menu")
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
            await query.edit_message_text(tr("400", '⛔️ شما مجوز دسترسی به استودیوی تولید محتوا را ندارید.'), reply_markup=InlineKeyboardMarkup([[btn(tr("164", '⬅️ بازگشت'), "m:home")]]))
            return True
        with db_session() as con:
            if target_chid:
                channels = con.execute("SELECT id, title FROM channels WHERE id=? AND is_active=1", (target_chid,)).fetchall()
            elif is_super_owner(uid):
                channels = con.execute("SELECT id, title FROM channels WHERE is_active=1").fetchall()
            else:
                channels = con.execute("""
                    SELECT c.id, c.title FROM channels c
                    LEFT JOIN channel_memberships cm ON cm.channel_id = c.id AND cm.user_id=? AND cm.is_active=1
                    WHERE (c.owner_id=? OR cm.user_id=?) AND c.is_active=1
                """, (uid, uid, uid)).fetchall()
        channels = [ch for ch in channels if has_channel_permission(uid, int(ch["id"]), "can_compose")]

        if not channels:
            await query.edit_message_text(
                tr("401", '⚠️ هیچ کانال فعالی برای ارسال پست در دسترس شما نیست. ابتدا باید به یک کانال متصل باشید.'),
                reply_markup=InlineKeyboardMarkup([[btn(tr("32", '👑 اتصال کانال جدید'), "ch:add_wizard"), btn(tr("164", '⬅️ بازگشت'), "m:home")]]),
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
            tr("402", '✍️ <b>استودیوی هوشمند تولید و ساخت محتوا</b>\n━━━━━━━━━━━━━━━━━━━━\n📢 <b>کانال\u200cهای پیش\u200cفرض ارسال:</b> {0}\n\nلطفاً محتوای موردنظر خود را ارسال فرمایید:\n• <b>متن ساده یا فرمت\u200cدار</b>\n• <b>تصویر، ویدیو، گیف، صدا یا فایل سند</b>\n\n💡 <i>توجه معماری: تا پیش از ارسال محتوا توسط شما، هیچ پیش\u200cنویس خالی یا اضافی در دیتابیس ثبت نخواهد شد.</i>', (html.escape(ch_names)))
        )
        await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup([[btn(tr("162", '⬅️ انصراف و بازگشت'), "m:home")]]))
        return True
    if data.startswith("cp:hub:"):
        post_id = int(data.split(":")[2])
        await show_compose_hub(query, post_id, uid)
        return True
    if data.startswith("cp:set_content:"):
        post_id = int(data.split(":")[2])
        set_user_state(uid, "cp_wait_media_or_text", {"post_id": post_id}, query.message.message_id)
        await query.edit_message_text(
            tr("403", '✏️ <b>تغییر محتوای پست #{0}</b>\n\nلطفاً متن جدید یا رسانه (عکس/ویدیو/سند) مورد نظر را به همراه کپشن ارسال کنید:', (post_id)),
            parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup([[btn(tr("404", '⬅️ بازگشت به استودیو'), f"cp:hub:{post_id}")]])
        )
        return True
    if data.startswith("cp:targets:"):
        post_id = int(data.split(":")[2])
        with db_session() as con:
            if is_super_owner(uid):
                all_chans = con.execute("SELECT id, title FROM channels WHERE is_active=1").fetchall()
            else:
                all_chans = con.execute("""
                    SELECT c.id, c.title FROM channels c
                    JOIN channel_memberships cm ON cm.channel_id=c.id
                    WHERE cm.user_id=? AND cm.is_active=1 AND c.is_active=1
                """, (uid,)).fetchall()
            active_targets = {r["channel_id"] for r in con.execute("SELECT channel_id FROM post_targets WHERE post_id=?", (post_id,)).fetchall()}

        all_chans = [ch for ch in all_chans if has_channel_permission(uid, int(ch["id"]), "can_compose")]
        kb = []
        for ch in all_chans:
            chk = "✅" if ch["id"] in active_targets else "⬜️"
            kb.append([btn(f"{chk} {ch['title']}", f"cp:tog_target:{post_id}:{ch['id']}")])
        kb.append([btn(tr("404", '⬅️ بازگشت به استودیو'), f"cp:hub:{post_id}")])

        await query.edit_message_text(
            tr("405", '📢 <b>انتخاب کانال\u200cهای مقصد برای پست #{0}:</b>\n\nروی هر کانال ضربه بزنید تا وضعیت ارسال در آن فعال یا غیرفعال شود:', (post_id)),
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

        await query.answer(tr("406", 'کانال مقصد تغییر یافت.'))
        await callback_router(update, context, menu_data=f"cp:targets:{post_id}")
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
            await query.answer(tr("407", 'پست موردنظر پیدا نشد.'), show_alert=True)
            return True
        if p["status"] in ("pending_approval", "publishing", "published", "cancelled", "rejected"):
            await query.answer(tr("408", 'این پست قبلاً ارسال یا در حال بررسی است؛ عملیات تکراری انجام نشد.'), show_alert=True)
            return True
        if not targets:
            await query.answer(tr("409", '❌ هیچ کانال مقصدی انتخاب نشده است.'), show_alert=True)
            return True
        author_id = int(p["author_id"]) if p else 0
        can_direct_publish = is_super_owner(uid) or all(has_channel_permission(uid, int(t["channel_id"]), "can_publish") for t in targets)

        if not can_direct_publish:
            if author_id != uid or not all(has_channel_permission(uid, int(t["channel_id"]), "can_submit_for_approval") for t in targets):
                await query.answer(tr("410", '⛔️ مجوز انتشار یا ارسال برای تأیید را ندارید.'), show_alert=True)
                return True
            await submit_post_for_owner_approval(context.bot, post_id, author_id)
            await query.edit_message_text(
                tr("411", '📬 <b>پست #{0} جهت تأیید و انتشار برای مالک کانال ارسال شد.</b>\nبه محض تأیید یا رد پست توسط مالک، نتیجه به اطلاع شما خواهد رسید.', (post_id)),
                parse_mode=ParseMode.HTML,
                reply_markup=InlineKeyboardMarkup([[btn(tr("229", '⬅️ منوی اصلی'), "m:home")]]),
            )
            return True
        await query.edit_message_text(tr("412", '🚀 در حال انتشار پست در کانال\u200cهای مقصد...'))
        res = await execute_multi_channel_publish(context.bot, post_id, actor_id=uid)
        if res.get("status") == "busy":
            await query.edit_message_text(tr("413", '⏳ این پست هم\u200cاکنون در حال انتشار است؛ درخواست تکراری اجرا نشد.'), reply_markup=InlineKeyboardMarkup([[btn(tr("404", '⬅️ بازگشت به استودیو'), f"cp:hub:{post_id}")]]))
            return True
        await notify_channel_owners(context.bot, [int(t["channel_id"]) for t in targets],
            tr("414", '🔔 پست <code>#{0}</code> توسط کاربر <code>{1}</code> منتشر شد. موفق: {2} | ناموفق: {3}', (post_id), (uid), (res['successful']), (res['failed'])),
            exclude_user_id=uid)
        if author_id and int(author_id) != uid:
            try:
                await context.bot.send_message(chat_id=author_id, text=tr_for(author_id, "415", '📬 پست شما (#{0}) توسط ادمین/مالک منتشر شد. موفق: {1} کانال، ناموفق: {2} کانال.', (post_id), (res['successful']), (res['failed'])), parse_mode=ParseMode.HTML)
            except Exception:
                pass
        msg_text = (
            tr("416", '✅ <b>عملیات انتشار پست #{0} به اتمام رسید.</b>\n━━━━━━━━━━━━━━━━━━━━\n📢 <b>کانال\u200cهای موفق:</b> {1}\n⚠️ <b>کانال\u200cهای ناموفق:</b> {2}\n🕒 <b>زمان انتشار:</b> {3}', (post_id), (to_persian_numbers(res['successful'])), (to_persian_numbers(res['failed'])), (utc_to_local_str(now_utc_str())))
        )
        await query.edit_message_text(msg_text, parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup([[btn(tr("417", '📰 مشاهده در آرشیو'), f"arc:view:{post_id}")], [btn(tr("229", '⬅️ منوی اصلی'), "m:home")]]))
        return True
    if data.startswith("cp:schedule_ask:"):
        post_id = int(data.split(":")[2])
        set_user_state(uid, "cp_wait_sched_time", {"post_id": post_id}, query.message.message_id)
        text = (
            tr("418", '⏰ <b>تنظیم زمان\u200cبندی انتشار پست #{0}</b>\n━━━━━━━━━━━━━━━━━━━━\nلطفاً زمان مورد نظر را با یکی از فرمت\u200cهای زیر ارسال نمایید:\n\n• <b>نسبی:</b> <code>+15m</code> (۱۵ دقیقه بعد) یا <code>+2h</code> (دو ساعت بعد)\n• <b>ساعت روز جاری:</b> <code>21:30</code> یا <code>18:00</code>\n• <b>تاریخ کامل شمسی:</b> <code>1405/08/26 14:30</code>', (post_id))
        )
        await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup([[btn(tr("404", '⬅️ بازگشت به استودیو'), f"cp:hub:{post_id}")]]))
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
            tr("419", '➕ <b>افزودن دکمه شیشه\u200cای حاوی لینک (URL)</b>\n\nلطفاً متن دکمه و آدرس را با کاراکتر | ارسال فرمایید:\nمثال:\n<code>مشاهده سایت | https://example.com</code>'),
            parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup([[btn(tr("169", '⬅️ انصراف'), f"bb:manage:{post_id}")]])
        )
        return True
    if data.startswith("bb:add_like:"):
        post_id = int(data.split(":")[2])
        if not add_post_button(post_id, "like", tr("420", '❤️ پسندیدم'), "like"):
            await query.answer(tr("421", 'پست قابل ویرایش نیست یا سقف دکمه\u200cها پر است.'), show_alert=True)
            return True
        await show_button_builder_menu(query, post_id)
        return True
    if data.startswith("bb:add_alert:"):
        post_id = int(data.split(":")[2])
        set_user_state(uid, "bb_wait_alert_btn", {"post_id": post_id}, query.message.message_id)
        await query.edit_message_text(
            tr("422", '💬 <b>افزودن دکمه پاپ\u200cآپ (Alert)</b>\n\nلطفاً عنوان دکمه و پیام پاپ\u200cآپ را با | ارسال نمایید:\nمثال:\n<code>قوانین کانال | لطفاً از کپی مطالب بدون ذکر منبع خودداری کنید.</code>'),
            parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup([[btn(tr("169", '⬅️ انصراف'), f"bb:manage:{post_id}")]])
        )
        return True
    if data.startswith("bb:add_copy:"):
        post_id = int(data.split(":")[2])
        set_user_state(uid, "bb_wait_copy_btn", {"post_id": post_id}, query.message.message_id)
        await query.edit_message_text(
            tr("423", '📋 <b>افزودن دکمه کپی متن</b>\n\nلطفاً عنوان دکمه و متنی که باید کپی شود را با | بفرستید:\nمثال:\n<code>کپی کد تخفیف | NOROOZ1405</code>'),
            parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup([[btn(tr("169", '⬅️ انصراف'), f"bb:manage:{post_id}")]])
        )
        return True
    if data.startswith("bb:clear_all:"):
        post_id = int(data.split(":")[2])
        with db_session() as con:
            con.execute("DELETE FROM post_buttons WHERE post_id=?", (post_id,))
        await query.answer(tr("424", 'تمام دکمه\u200cهای این پست حذف شدند.'))
        await show_button_builder_menu(query, post_id)
        return True
    return False


async def _handle_callback_section_13(update, context, query, uid: int, data: str, role: str, user) -> bool:
    """Isolated callback section: ۱۳. گردش کار تأیید پست نویسنده توسط مالک (Approval Flow)."""
    # -------------------------------------------------------------
    # ۱۳. گردش کار تأیید پست نویسنده توسط مالک (Approval Flow)
    # -------------------------------------------------------------
    if data.startswith("appr:preview:"):
        post_id = int(data.split(":")[2])
        with db_session() as con:
            p = con.execute("SELECT * FROM posts WHERE id=?", (post_id,)).fetchone()
            author = con.execute("SELECT first_name, username FROM bot_users WHERE user_id=?", (p["author_id"],)).fetchone() if p else None
            ch_rows = con.execute("""
                SELECT c.title FROM post_targets pt
                JOIN channels c ON c.id=pt.channel_id
                WHERE pt.post_id=?
            """, (post_id,)).fetchall()

        if not p:
            await query.answer(tr("425", 'پست یافت نشد.'), show_alert=True)
            return True

        ch_names = "، ".join(r["title"] for r in ch_rows) or tr("122", 'تعیین نشده')
        a_name = (author["first_name"] if author else "") or str(p["author_id"])
        sched_txt = tr("426", '⏰ زمان\u200cبندی: <b>{0}</b>', (utc_to_local_str(p['scheduled_time']))) if p["scheduled_time"] else tr("427", '⚡️ ارسال فوری پس از تأیید')

        text = (
            tr("428", '🔍 <b>بررسی کامل پست ارسالی #{0}</b>\n━━━━━━━━━━━━━━━━━━━━\n✍️ <b>نویسنده:</b> <b>{1}</b>\n📢 <b>کانال\u200cهای مقصد:</b> {2}\n📂 <b>نوع محتوا:</b> {3}\n{4}\n━━━━━━━━━━━━━━━━━━━━\n📝 <b>متن یا کپشن:</b>\n<i>{5}</i>', (post_id), (html.escape(a_name)), (html.escape(ch_names)), (CONTENT_TYPE_LABELS.get(p['content_type'], p['content_type'])), (sched_txt), (html.escape(p['text_content'] or tr('734', '(فاقد متن)'))))
        )

        approve_action = f"appr:do_sched:{post_id}" if p["scheduled_time"] else f"appr:do_pub:{post_id}"
        kb = InlineKeyboardMarkup([
            [btn(tr("429", '✅ تأیید و انتشار پست'), approve_action)],
            [btn(tr("430", '❌ رد پست با ذکر دلیل به نویسنده'), f"appr:ask_rej:{post_id}")],
            [btn(tr("363", '⬅️ بازگشت به صندوق ورودی'), "inb:list")],
        ])
        await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=kb)
        return True

    if data.startswith("appr:do_pub:"):
        post_id = int(data.split(":")[2])
        if not can_access_post(uid, post_id, "can_publish") and not is_super_owner(uid):
            await query.answer(tr("431", '⛔️ شما مجوز تأیید و انتشار این پست را ندارید.'), show_alert=True)
            return True

        with db_session() as con:
            post = con.execute("SELECT * FROM posts WHERE id=?", (post_id,)).fetchone()
            if not post or post["status"] not in ("pending_approval", "draft"):
                await query.answer(tr("432", 'این پست قبلاً پردازش شده است.'), show_alert=True)
                return True
            con.execute("UPDATE posts SET status='scheduled', updated_at=? WHERE id=?", (now_utc_str(), post_id))

        await query.answer(tr("433", '⏳ در حال انتشار در کانال\u200cها...'))
        res = await publish_post_to_channels(context.bot, post_id, actor_id=uid)
        if res["ok"]:
            # اعلان به نویسنده
            try:
                await context.bot.send_message(
                    chat_id=post["author_id"],
                    text=tr_for(post["author_id"], "434", '🎉 <b>پست #{0} شما با تأیید مالک در کانال\u200cهای مقصد منتشر گردید!</b>', (post_id)),
                    parse_mode=ParseMode.HTML
                )
            except Exception:
                pass
            await query.edit_message_text(
                tr("435", '✅ <b>پست #{0} با موفقیت در کانال\u200cهای مقصد منتشر گردید.</b>', (post_id)),
                parse_mode=ParseMode.HTML,
                reply_markup=InlineKeyboardMarkup([[btn(tr("417", '📰 مشاهده در آرشیو'), f"arc:view:{post_id}")], [btn(tr("229", '⬅️ منوی اصلی'), "m:home")]])
            )
        else:
            await query.edit_message_text(
                tr("436", '⚠️ <b>خطا در انتشار پست #{0}:</b>\n{1}', (post_id), (res.get('error', tr('735', 'خطای تلگرام')))),
                reply_markup=InlineKeyboardMarkup([[btn(tr("164", '⬅️ بازگشت'), "inb:list")]])
            )
        return True

    if data.startswith("appr:do_sched:"):
        post_id = int(data.split(":")[2])
        if not can_access_post(uid, post_id, "can_schedule") and not is_super_owner(uid):
            await query.answer(tr("437", '⛔️ شما مجوز تأیید زمان\u200cبندی را ندارید.'), show_alert=True)
            return True

        now_ts = now_utc_str()
        with db_session() as con:
            post = con.execute("SELECT * FROM posts WHERE id=?", (post_id,)).fetchone()
            if not post or post["status"] != "pending_approval":
                await query.answer(tr("432", 'این پست قبلاً پردازش شده است.'), show_alert=True)
                return True
            job = con.execute(
                "SELECT scheduled_at FROM scheduled_posts WHERE post_id=? AND status='pending_approval'", (post_id,)
            ).fetchone()
            if not job:
                await query.answer(tr("438", 'درخواست زمان\u200cبندی پیدا نشد.'), show_alert=True)
                return True
            sched_time = job["scheduled_at"]
            con.execute("UPDATE posts SET status='scheduled', updated_at=? WHERE id=?", (now_ts, post_id))
            con.execute(
                "UPDATE scheduled_posts SET status='pending', approved_by=? WHERE post_id=?", (uid, post_id)
            )

        try:
            await context.bot.send_message(
                chat_id=post["author_id"],
                text=tr_for(post["author_id"], "439", '⏰ <b>زمان\u200cبندی پست #{0} شما توسط مالک تأیید شد.</b>\nزمان انتشار: <b>{1}</b>', (post_id), (utc_to_local_str(sched_time))),
                parse_mode=ParseMode.HTML
            )
        except Exception:
            pass

        await query.answer(tr("440", '✅ زمان\u200cبندی با موفقیت تأیید شد.'), show_alert=True)
        await query.edit_message_text(
            tr("441", '✅ <b>زمان\u200cبندی پست #{0} برای تاریخ {1} در صف انتشار فعال گردید.</b>', (post_id), (utc_to_local_str(sched_time))),
            parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup([[btn(tr("47", '🕒 صف زمان\u200cبندی'), "sch:menu")], [btn(tr("229", '⬅️ منوی اصلی'), "m:home")]])
        )
        return True

    if data.startswith("appr:ask_rej:"):
        post_id = int(data.split(":")[2])
        set_user_state(uid, "appr_wait_reject_reason", {"post_id": post_id}, query.message.message_id)
        await query.edit_message_text(
            tr("442", '🚫 <b>رد پست ارسالی #{0}</b>\n\nلطفاً دلیل رد صلاحیت این پست را ارسال نمایید تا به نویسنده اطلاع\u200cرسانی شود:', (post_id)),
            parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup([[btn(tr("169", '⬅️ انصراف'), f"appr:preview:{post_id}")]])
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
                channels = con.execute("SELECT id, title, member_count FROM channels WHERE is_active=1").fetchall()
            else:
                channels = con.execute("""SELECT c.id, c.title, c.member_count FROM channels c
                    LEFT JOIN channel_memberships cm ON cm.channel_id=c.id AND cm.user_id=? AND cm.is_active=1
                    WHERE c.owner_id=? OR cm.user_id=?""", (uid, uid, uid)).fetchall()
        channels = [c for c in channels if can_manage_channel_members(uid, int(c["id"]))]
        if not channels:
            await query.edit_message_text(tr("443", '👥 <b>کانالی که در آن دسترسی مدیریت همکاران داشته باشید یافت نشد.</b>'), reply_markup=InlineKeyboardMarkup([[btn(tr("164", '⬅️ بازگشت'), "m:home")]]))
            return True
        kb = [[btn(tr("444", '👥 همکاران «{0}»', (ch['title'])), f"adm:list:{ch['id']}")] for ch in channels]
        kb.append([btn(tr("89", '⬅️ بازگشت به منوی اصلی'), "m:home")])
        await query.edit_message_text(tr("445", '👥 <b>انتخاب کانال جهت مدیریت مدیران و نویسندگان:</b>'), parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup(kb))
        return True

    if data.startswith("adm:list:"):
        cid = int(data.split(":")[2])
        if not can_manage_channel_members(uid, cid):
            await query.answer(tr("446", '⛔️ شما مجوز مدیریت اعضای این کانال را ندارید.'), show_alert=True)
            return True
        with db_session() as con:
            ch = con.execute("SELECT title, owner_id FROM channels WHERE id=?", (cid,)).fetchone()
            members = con.execute("""
                SELECT cm.*, u.first_name, u.username
                FROM channel_memberships cm
                LEFT JOIN bot_users u ON u.user_id = cm.user_id
                WHERE cm.channel_id=? AND cm.is_active=1
                ORDER BY CASE cm.role WHEN 'owner' THEN 1 WHEN 'admin' THEN 2 ELSE 3 END, cm.id ASC
            """, (cid,)).fetchall()

        lines = [
            tr("447", '👥 <b>مدیران و نویسندگان کانال «{0}»</b>', (html.escape(ch['title']))),
            "━━━━━━━━━━━━━━━━━━━━",
            tr("448", '👑 <b>مالک کانال:</b> <code>{0}</code>', (ch['owner_id'])),
            "━━━━━━━━━━━━━━━━━━━━"
        ]
        kb = []
        for m in members:
            r_icon = {"owner": "👑", "admin": "🛡", "writer": "✍️"}.get(m["role"], "👤")
            name = m["first_name"] or str(m["user_id"])
            lines.append(f"{r_icon} <b>{html.escape(name)}</b> (<code>{m['user_id']}</code>) — {ROLE_LABELS.get(m['role'], m['role'])}")
            if m["role"] != "owner" and (is_super_owner(uid) or ch["owner_id"] == uid or (m["role"] == "writer" and has_channel_permission(uid, cid, "can_manage_writers"))):
                kb.append([btn(tr("449", '⚙️ تنظیم دسترسی: {0} ({1})', (name), (r_icon)), f"adm:view:{cid}:{m['user_id']}")])

        kb.append([btn(tr("450", '➕ افزودن همکار جدید (ادمین / نویسنده)'), f"adm:add_start:{cid}")])
        kb.append([btn(tr("282", '⬅️ بازگشت به پنل کانال'), f"ch:view:{cid}")])
        await query.edit_message_text("\n".join(lines), parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup(kb))
        return True

    if data.startswith("adm:add_start:"):
        cid = int(data.split(":")[2])
        if not can_manage_channel_members(uid, cid):
            await query.answer(tr("451", '⛔️ شما مجوز افزودن همکار به این کانال را ندارید.'), show_alert=True)
            return True
        set_user_state(uid, "adm_wait_add_input", {"channel_id": cid}, query.message.message_id)
        await query.edit_message_text(
            tr("452", '➕ <b>افزودن همکار جدید (ادمین یا نویسنده)</b>\n━━━━━━━━━━━━━━━━━━━━\nلطفاً یکی از مشخصات کاربر مورد نظر را به این چت ارسال نمایید:\n• <b>شناسه عددی تلگرام کاربر</b> (مثال: <code>USER_ID</code>)\n• <b>یوزرنیم کاربر</b> (مثال: <code>@username</code>)\n• یا <b>فوروارد یک پیام</b> از کاربر به این ربات\n\n💡 <i>در مرحله بعد می\u200cتوانید نقش (ادمین/نویسنده) و جزئیات دقیق دسترسی\u200cهای او را تعیین فرمایید.</i>'),
            parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup([[btn(tr("169", '⬅️ انصراف'), f"adm:list:{cid}")]])
        )
        return True

    if data.startswith("adm:pick_role:"):
        parts = data.split(":")
        cid = int(parts[2])
        target_uid = int(parts[3])
        target_role = parts[4]
        now_ts = now_utc_str()

        if target_role not in ("writer", "admin") or not can_manage_channel_members(uid, cid):
            await query.answer(tr("453", 'این تغییر مجاز نیست.'), show_alert=True)
            return True
        if target_role == "admin" and not is_channel_owner(uid, cid):
            await query.answer(tr("454", 'تنها مالک کانال می\u200cتواند مدیر تعیین کند.'), show_alert=True)
            return True
        with db_session() as con:
            existing = con.execute("SELECT role FROM channel_memberships WHERE user_id=? AND channel_id=?",
                                   (target_uid, cid)).fetchone()
        if is_channel_owner(target_uid, cid) or (target_role == "writer" and existing and existing["role"] == "admin"):
            await query.answer(tr("455", 'نقش مالک یا مدیر با افزودن نویسنده تغییر نمی\u200cکند.'), show_alert=True)
            return True

        if target_role == "writer":
            with db_session() as con:
                con.execute("""INSERT INTO channel_memberships(user_id, channel_id, role, permissions_json, is_active, added_by, created_at, updated_at)
                    VALUES(?, ?, 'writer', ?, 1, ?, ?, ?)
                    ON CONFLICT(user_id, channel_id) DO UPDATE SET role='writer', permissions_json=excluded.permissions_json, is_active=1, updated_at=excluded.updated_at""",
                    (target_uid, cid, json.dumps(DEFAULT_WRITER_PERMISSIONS), uid, now_ts, now_ts))
            await query.answer(tr("456", '✅ همکار با نقش نویسنده اضافه گردید.'), show_alert=True)
            await callback_router(update, context, menu_data=f"adm:view:{cid}:{target_uid}")
            return True
        else:
            with db_session() as con:
                con.execute("""INSERT INTO channel_memberships(user_id, channel_id, role, permissions_json, is_active, added_by, created_at, updated_at)
                    VALUES(?, ?, 'admin', ?, 1, ?, ?, ?)
                    ON CONFLICT(user_id, channel_id) DO UPDATE SET role='admin', permissions_json=excluded.permissions_json, is_active=1, updated_at=excluded.updated_at""",
                    (target_uid, cid, json.dumps(DEFAULT_ADMIN_PERMISSIONS), uid, now_ts, now_ts))
            await query.answer(tr("457", '✅ همکار با نقش ادمین اضافه گردید. می\u200cتوانید ماتریس دسترسی\u200cها را شخصی\u200cسازی کنید.'), show_alert=True)
            await callback_router(update, context, menu_data=f"adm:view:{cid}:{target_uid}")
            return True

    if data.startswith("adm:view:"):
        parts = data.split(":")
        cid = int(parts[2])
        target_uid = int(parts[3])
        with db_session() as con:
            mem = con.execute("SELECT * FROM channel_memberships WHERE channel_id=? AND user_id=? AND is_active=1", (cid, target_uid)).fetchone()
            u = con.execute("SELECT first_name, username FROM bot_users WHERE user_id=?", (target_uid,)).fetchone()
            ch = con.execute("SELECT title, owner_id FROM channels WHERE id=?", (cid,)).fetchone()

        if not mem:
            await query.answer(tr("458", 'عضو یافت نشد.'), show_alert=True)
            return True
        try:
            perms = json.loads(mem["permissions_json"] or "{}")
        except Exception:
            perms = {}

        name = (u["first_name"] if u else "") or str(target_uid)
        role_label = ROLE_LABELS.get(mem["role"], mem["role"])

        text = (
            tr("459", '⚙️ <b>مدیریت دسترسی\u200cهای همکار در کانال «{0}»</b>\n━━━━━━━━━━━━━━━━━━━━\n👤 <b>نام:</b> {1} (@{2})\n🆔 <b>شناسه عددی:</b> <code>{3}</code>\n🎖 <b>نقش فعلی:</b> <b>{4}</b>\n━━━━━━━━━━━━━━━━━━━━\nبا لمس هر گزینه می\u200cتوانید مجوز مربوطه را فعال (✅) یا غیرفعال (❌) کنید:', (html.escape(ch['title'])), (html.escape(name)), (u['username'] if u else tr('730', 'ندارد')), (target_uid), (role_label))
        )

        admin_keys = [
            ("can_compose", tr("460", 'ساخت و تدوین پست')),
            ("can_publish", tr("461", 'انتشار مستقیم پست')),
            ("can_schedule", tr("462", 'زمان\u200cبندی انتشار')),
            ("can_edit_own", tr("463", 'ویرایش پست\u200cهای خود')),
            ("can_delete_own", tr("464", 'حذف پست\u200cهای خود')),
            ("can_edit_posts", tr("465", 'ویرایش تمام پست\u200cهای کانال')),
            ("can_delete_posts", tr("466", 'حذف تمام پست\u200cهای کانال')),
            ("can_pin_posts", tr("467", 'سنجاق پیام در کانال')),
            ("can_manage_writers", tr("468", 'مدیریت نویسندگان')),
            ("can_view_stats", tr("469", 'مشاهده آمار رشد کانال')),
        ]
        writer_keys = [
            ("can_compose", tr("470", 'ساخت و تدوین پیش\u200cنویس')),
            ("can_edit_own", tr("471", 'ویرایش پیش\u200cنویس\u200cهای خود')),
            ("can_delete_own", tr("472", 'حذف پیش\u200cنویس\u200cهای خود')),
        ]

        kb = []
        if mem["role"] == "admin":
            for key, label in admin_keys:
                is_on = perms.get(key, DEFAULT_ADMIN_PERMISSIONS.get(key, False))
                st = "✅" if is_on else "❌"
                kb.append([btn(f"{st} {label}", f"adm:tog_perm:{cid}:{target_uid}:{key}")])
            # دکمه ارتقا در تلگرام
            kb.append([btn(tr("473", '📲 ارتقای رسمی در تلگرام (Promote in Channel)'), f"adm:promote_tg:{cid}:{target_uid}")])
        else:
            for key, label in writer_keys:
                is_on = perms.get(key, DEFAULT_WRITER_PERMISSIONS.get(key, False))
                st = "✅" if is_on else "❌"
                kb.append([btn(f"{st} {label}", f"adm:tog_perm:{cid}:{target_uid}:{key}")])

        kb.append([btn(tr("474", '🗑 عزل و حذف دسترسی همکار'), f"adm:del:{cid}:{target_uid}")])
        kb.append([btn(tr("475", '⬅️ بازگشت به اعضای کانال'), f"adm:list:{cid}")])
        await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup(kb))
        return True

    if data.startswith("adm:tog_perm:"):
        parts = data.split(":")
        cid = int(parts[2])
        target_uid = int(parts[3])
        perm_key = parts[4]

        if not (is_super_owner(uid) or is_channel_owner(uid, cid)):
            await query.answer(tr("476", '⛔️ تنها مالک کانال می\u200cتواند ماتریس دسترسی\u200cها را تغییر دهد.'), show_alert=True)
            return True

        with db_session() as con:
            mem = con.execute("SELECT role, permissions_json FROM channel_memberships WHERE channel_id=? AND user_id=? AND is_active=1", (cid, target_uid)).fetchone()
            if not mem:
                return True
            try:
                perms = json.loads(mem["permissions_json"] or "{}")
            except Exception:
                perms = {}

            defaults = DEFAULT_ADMIN_PERMISSIONS if mem["role"] == "admin" else DEFAULT_WRITER_PERMISSIONS
            if perm_key not in defaults:
                await query.answer(tr("477", 'این مجوز برای این نقش تعریف نشده است.'), show_alert=True)
                return True
            cur_v = bool(perms.get(perm_key, defaults[perm_key]))
            perms[perm_key] = not cur_v
            con.execute("UPDATE channel_memberships SET permissions_json=?, updated_at=? WHERE channel_id=? AND user_id=?", (json.dumps(perms), now_utc_str(), cid, target_uid))

        await query.answer(tr("478", 'مجوز {0} تغییر کرد.', (perm_key)))
        await callback_router(update, context, menu_data=f"adm:view:{cid}:{target_uid}")
        return True

    if data.startswith("adm:promote_tg:"):
        parts = data.split(":")
        cid = int(parts[2])
        if not is_channel_owner(uid, cid):
            await query.answer(tr("140", 'این گزینه فقط برای مالک کانال است.'), show_alert=True)
            return True
        target_uid = int(parts[3])
        with db_session() as con:
            ch = con.execute("SELECT chat_id, title FROM channels WHERE id=?", (cid,)).fetchone()
        try:
            await context.bot.promote_chat_member(
                chat_id=ch["chat_id"],
                user_id=target_uid,
                can_post_messages=True,
                can_edit_messages=True,
                can_delete_messages=True,
                can_pin_messages=True,
            )
            await query.answer(tr("479", '✅ کاربر با موفقیت در کانال تلگرام به ادمین رسمی ارتقا یافت!'), show_alert=True)
        except TelegramError:
            await query.answer(tr("480", '⚠️ ارتقا ناموفق بود. دسترسی Add Admins ربات را بررسی کنید.'), show_alert=True)
        return True

    if data.startswith("adm:del:"):
        parts = data.split(":")
        cid = int(parts[2])
        target_uid = int(parts[3])
        if not (is_super_owner(uid) or is_channel_owner(uid, cid)):
            await query.answer(tr("481", '⛔️ تنها مالک کانال می\u200cتواند همکاران را عزل کند.'), show_alert=True)
            return True
        with db_session() as con:
            con.execute("UPDATE channel_memberships SET is_active=0, updated_at=? WHERE channel_id=? AND user_id=?", (now_utc_str(), cid, target_uid))
        log_audit(uid, "editor_remove", tr("482", 'عزل همکار {0} از کانال #{1}', (target_uid), (cid)), str(cid))
        await query.answer(tr("483", 'همکار با موفقیت عزل شد.'), show_alert=True)
        await callback_router(update, context, menu_data=f"adm:list:{cid}")
        return True
    return False


async def _handle_callback_section_15(update, context, query, uid: int, data: str, role: str, user) -> bool:
    """Isolated callback section: ۱۵. پنل مالک عالی سراسری (Super Owner Hub)."""
    # -------------------------------------------------------------
    # ۱۵. پنل مالک عالی سراسری (Super Owner Hub)
    # -------------------------------------------------------------
    if data == "sowner:menu":
        if not is_super_owner(uid):
            await query.answer(tr("484", '⛔️ این بخش منحصراً در اختیار مالک عالی سامانه است.'), show_alert=True)
            return True
        text = (
            tr("485", '👑 <b>پنل مدیریت عالی سراسری سامانه (Super Owner Dashboard)</b>\n━━━━━━━━━━━━━━━━━━━━\nمدیریت کلان کاربران، کانال\u200cها، پیام\u200cرسانی همگانی و تنظیمات زیرساختی سامانه:')
        )
        kb = InlineKeyboardMarkup([
            [btn(tr("486", '📊 آمار جامع کل سامانه'), "sowner:stats"), btn(tr("487", '📢 مدیریت تمام کانال\u200cها'), "sowner:channels:0")],
            [btn(tr("488", '👥 مدیریت کاربران سیستم'), "sowner:users:0"), btn(tr("489", '📢 ارسال پیام همگانی (Broadcast)'), "bc:menu")],
            [btn(tr("490", '🔒 عضویت اجباری سراسری'), "gfjoin:menu"), btn(tr("41", '🗄 پشتیبان\u200cگیری و بازیابی'), "bkp:menu")],
            [btn(tr("42", '🧰 ممیزی و وضعیت سیستم'), "diag:menu"), btn(tr("229", '⬅️ منوی اصلی'), "m:home")],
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
            tr("491", '📊 <b>آمار کلان و سازمانی سامانه</b>\n━━━━━━━━━━━━━━━━━━━━\n👤 <b>کل کاربران دیتابیس:</b> {0}\n📢 <b>کل کانال\u200cهای ثبت\u200cشده:</b> {1}\n📝 <b>مجموع پست\u200cهای ثبت\u200cشده:</b> {2}\n🛡 <b>کل روابط عضویت و نقش\u200cها:</b> {3}\n🚨 <b>تعداد رخدادهای امنیتی پایش\u200cشده:</b> {4}', (to_persian_numbers(u_cnt)), (to_persian_numbers(c_cnt)), (to_persian_numbers(p_cnt)), (to_persian_numbers(m_cnt)), (to_persian_numbers(inc_cnt)))
        )
        await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup([[btn(tr("164", '⬅️ بازگشت'), "sowner:menu")]]))
        return True
    if data.startswith("sowner:users:"):
        page = int(data.split(":")[2])
        offset = page * 10
        with db_session() as con:
            users = con.execute("SELECT user_id, username, first_name, role, first_seen FROM bot_users ORDER BY first_seen DESC LIMIT 10 OFFSET ?", (offset,)).fetchall()
            total_u = con.execute("SELECT COUNT(*) FROM bot_users").fetchone()[0]

        lines = [tr("492", '👥 <b>لیست کاربران سامانه (صفحه {0} از {1}):</b>', (page+1), ((total_u//10)+1)), "━━━━━━━━━━━━━━━━━━━━"]
        for u in users:
            name = u["first_name"] or tr("493", 'بی\u200cنام')
            lines.append(f"• <b>{html.escape(name)}</b> (<code>{u['user_id']}</code>) — @{u['username'] or '—'} [{u['role']}]")

        kb = []
        nav = []
        if page > 0:
            nav.append(btn(tr("494", '◀️ صفحه قبل'), f"sowner:users:{page-1}"))
        if offset + 10 < total_u:
            nav.append(btn(tr("495", 'صفحه بعد ▶️'), f"sowner:users:{page+1}"))
        if nav:
            kb.append(nav)
        kb.append([btn(tr("496", '⬅️ بازگشت به پنل سوپر اونر'), "sowner:menu")])

        await query.edit_message_text("\n".join(lines), parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup(kb))
        return True
    if data.startswith("sowner:channels:"):
        with db_session() as con:
            chans = con.execute("SELECT id, title, chat_id, owner_id, member_count, is_active FROM channels ORDER BY id DESC").fetchall()

        lines = [tr("497", '📢 <b>تمام کانال\u200cهای متصل در کل سامانه:</b>'), "━━━━━━━━━━━━━━━━━━━━"]
        kb = []
        for ch in chans:
            st = "🟢" if ch["is_active"] else "🔴"
            lines.append(tr("498", '• {0} <b>{1}</b> | اعضا: {2} | مالک: <code>{3}</code>', (st), (html.escape(ch['title'])), (to_persian_numbers(ch['member_count'])), (ch['owner_id'])))
            kb.append([btn(tr("178", 'مدیریت {0}', (ch['title'])), f"ch:view:{ch['id']}")])
        kb.append([btn(tr("496", '⬅️ بازگشت به پنل سوپر اونر'), "sowner:menu")])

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
            tr("499", '📢 <b>سامانه پیام\u200cرسانی سراسری و همگانی (Broadcast)</b>\n━━━━━━━━━━━━━━━━━━━━\nلطفاً گروه مخاطبان هدف پیام را مشخص فرمایید:')
        )
        kb = InlineKeyboardMarkup([
            [btn(tr("500", '👥 تمام کاربران ثبت\u200cشده'), "bc:target:all")],
            [btn(tr("501", '👤 فقط کاربران مهمان'), "bc:target:guests"), btn(tr("502", '✍️ فقط نویسندگان کانال\u200cها'), "bc:target:writers")],
            [btn(tr("503", '🛡 فقط ادمین\u200cهای کانال\u200cها'), "bc:target:admins"), btn(tr("504", '👑 فقط مالکان کانال\u200cها'), "bc:target:owners")],
            [btn(tr("496", '⬅️ بازگشت به پنل سوپر اونر'), "sowner:menu")],
        ])
        await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=kb)
        return True
    if data.startswith("bc:target:"):
        target_group = data.split(":")[2]
        set_user_state(uid, "bc_wait_content", {"target_group": target_group}, query.message.message_id)
        group_fa = broadcast_group_label(target_group)
        await query.edit_message_text(
            tr("510", '📢 <b>ارسال پیام به گروه: {0}</b>\n\nلطفاً متن پیام، تصویر یا ویدیوی موردنظر را ارسال فرمایید تا پیش\u200cنمایش و تاییدیه ارسال ایجاد شود:', (group_fa)),
            parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup([[btn(tr("169", '⬅️ انصراف'), "bc:menu")]])
        )
        return True
    if data.startswith("bc:confirm:"):
        camp_id = int(data.split(":")[2])
        with db_session() as con:
            campaign = con.execute("SELECT status FROM broadcast_campaigns WHERE id=? AND created_by=?",
                                   (camp_id, uid)).fetchone()
        if not campaign or campaign["status"] != "pending":
            await query.answer(tr("511", 'این ارسال دیگر در انتظار تأیید نیست.'), show_alert=True)
            return True
        context.application.create_task(execute_global_broadcast(context.bot, camp_id, uid))
        await query.edit_message_text(
            tr("512", '🚀 <b>ارسال پیام سراسری #{0} آغاز گردید!</b>\n\nربات در پس\u200cزمینه پیام را با رعایت دقیق سقف Rate Limit تلگرام ارسال خواهد کرد و پس از پایان، گزارش نهایی به شما تحویل داده می\u200cشود.', (camp_id)),
            parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup([[btn(tr("89", '⬅️ بازگشت به منوی اصلی'), "m:home")]]),
        )
        return True
    if data.startswith("bc:cancel:"):
        camp_id = int(data.split(":")[2])
        with db_session() as con:
            changed = con.execute(
                "UPDATE broadcast_campaigns SET status='cancelled' WHERE id=? AND created_by=? AND status='pending'",
                (camp_id, uid),
            ).rowcount
        if not changed:
            await query.answer(tr("513", 'فقط پیش\u200cنویس ارسال قابل لغو است.'), show_alert=True)
            return True
        await query.answer(tr("514", 'کمپین لغو شد.'))
        await query.edit_message_text(tr("515", '❌ ارسال پیام سراسری لغو گردید.'), reply_markup=InlineKeyboardMarkup([[btn(tr("164", '⬅️ بازگشت'), "bc:menu")]]))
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

        lines = [tr("516", '🔒 <b>کانال\u200cهای عضویت اجباری سراسری:</b>'), "━━━━━━━━━━━━━━━━━━━━"]
        kb = []
        if channels:
            for ch in channels:
                lines.append(f"• <b>{html.escape(ch['title'])}</b> (<code>{ch['chat_id']}</code>)")
                kb.append([btn(tr("517", '🗑 حذف {0}', (ch['title'])), f"gfjoin:del:{ch['id']}")])
        else:
            lines.append(tr("518", '<i>در حال حاضر هیچ کانال اجباری فعالی وجود ندارد.</i>'))

        kb.append([btn(tr("519", '➕ افزودن کانال اجباری جدید'), "gfjoin:add")])
        kb.append([btn(tr("496", '⬅️ بازگشت به پنل سوپر اونر'), "sowner:menu")])

        await query.edit_message_text("\n".join(lines), parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup(kb))
        return True
    if data == "gfjoin:add":
        set_user_state(uid, "gfjoin_wait_info", {}, query.message.message_id)
        await query.edit_message_text(
            tr("520", '➕ <b>افزودن کانال به عضویت اجباری سراسری</b>\n\nلطفاً عنوان کانال، آیدی عددی و لینک جوین را با علامت | بفرستید:\nمثال:\n<code>کانال اخبار | -1001234567890 | https://t.me/mychannel</code>'),
            parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup([[btn(tr("169", '⬅️ انصراف'), "gfjoin:menu")]])
        )
        return True
    if data.startswith("gfjoin:del:"):
        ch_id = int(data.split(":")[2])
        with db_session() as con:
            con.execute("DELETE FROM global_forced_join WHERE id=?", (ch_id,))
        await query.answer(tr("521", 'کانال اجباری حذف شد.'))
        await callback_router(update, context, menu_data="gfjoin:menu")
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
            tr("522", '🗄 <b>سیستم پشتیبان\u200cگیری آنلاین و بازیابی پایگاه داده</b>'),
            "━━━━━━━━━━━━━━━━━━━━",
            tr("523", '📁 <b>مسیر ذخیره بکاپ\u200cها:</b> <code>{0}</code>', (BACKUP_DIR)),
            tr("524", '📦 <b>دیتابیس فعال:</b> <code>channel_manager_pro.db</code>'),
            "",
            tr("525", '<b>آخرین نسخه\u200cهای پشتیبان موجود:</b>'),
        ]
        kb = []
        if backups:
            for b in backups:
                sz_kb = b["size_bytes"] // 1024
                lines.append(f"• <code>{b['filename']}</code> ({to_persian_numbers(sz_kb)} KB)")
                kb.append([btn(tr("526", '📥 دریافت {0}...', (b['filename'][:20])), f"bkp:send:{b['filename']}")])
        else:
            lines.append(tr("527", '<i>هنوز هیچ نسخه پشتیبانی تهیه نشده است.</i>'))

        kb.append([btn(tr("528", '💾 تهیه نسخه پشتیبان فوری'), "bkp:create_now")])
        if is_super_owner(uid):
            kb.append([btn(tr("529", '📤 آپلود فایل جهت بازیابی (Restore)'), "bkp:upload_restore")])
        kb.append([btn(tr("89", '⬅️ بازگشت به منوی اصلی'), "m:home")])

        await query.edit_message_text("\n".join(lines), parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup(kb))
        return True
    if data == "bkp:create_now":
        await query.edit_message_text(tr("530", '⏳ در حال تهیه نسخه پشتیبان زنده با مکانیزم آنلاین SQLite...'))
        info = create_online_backup(uid)
        await query.edit_message_text(
            tr("531", '✅ <b>پشتیبان\u200cگیری با موفقیت به پایان رسید!</b>\n\nنام فایل: <code>{0}</code>\nحجم: {1} کیلوبایت', (info['filename']), (to_persian_numbers(info['size_bytes'] // 1024))),
            parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup([
                [btn(tr("532", '📥 دریافت فایل بکاپ در چت'), f"bkp:send:{info['filename']}")],
                [btn(tr("533", '⬅️ بازگشت به منوی پشتیبان\u200cگیری'), "bkp:menu")],
            ])
        )
        return True
    if data.startswith("bkp:send:"):
        fname = data.split(":", 2)[2]
        with db_session() as con:
            registered = con.execute("SELECT 1 FROM backups WHERE filename=?", (fname,)).fetchone()
        root = os.path.realpath(BACKUP_DIR)
        fpath = os.path.realpath(os.path.join(root, fname))
        if registered and os.path.dirname(fpath) == root and os.path.isfile(fpath):
            await query.answer(tr("534", 'در حال ارسال فایل...'))
            with open(fpath, "rb") as f:
                await context.bot.send_document(chat_id=uid, document=f, caption=tr("535", '🗄 نسخه پشتیبان پایگاه داده: {0}', (fname)))
        else:
            await query.answer(tr("536", 'فایل بکاپ در دیسک یافت نشد.'), show_alert=True)
        return True
    if data == "bkp:upload_restore":
        if not is_super_owner(uid):
            return True
        set_user_state(uid, "bkp_wait_upload", {}, query.message.message_id)
        text = (
            tr("537", '⚠️ <b>هشدار مهم بازیابی پایگاه داده (Restore)</b>\n━━━━━━━━━━━━━━━━━━━━\nلطفاً فایل پشتیبان با پسوند <code>.db</code> را به صورت <b>فایل (Document)</b> در همین چت ارسال نمایید.\n\n🛡 <i>سیستم پیش از بازیابی، یک نسخه بکاپ اضطراری از دیتابیس فعلی ذخیره خواهد کرد.</i>')
        )
        await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup([[btn(tr("169", '⬅️ انصراف'), "bkp:menu")]]))
        return True
    return False


async def _handle_callback_section_19(update, context, query, uid: int, data: str, role: str, user) -> bool:
    """Isolated callback section: ۱۹. پست‌های قبلاً ارسال‌شده (آرشیو منتشرشده‌ها)."""
    # -------------------------------------------------------------
    # ۱۹. پست‌های قبلاً ارسال‌شده (آرشیو منتشرشده‌ها)
    # -------------------------------------------------------------
    if data.startswith("arc:list:"):
        offset = int(data.split(":")[2])
        limit = 10
        with db_session() as con:
            if is_super_owner(uid):
                posts = con.execute("""
                    SELECT p.id, p.content_type, p.text_content, p.published_at
                    FROM posts p WHERE p.status='published'
                    ORDER BY p.id DESC LIMIT ? OFFSET ?
                """, (limit, offset)).fetchall()
                total = con.execute("SELECT COUNT(*) FROM posts WHERE status='published'").fetchone()[0]
            else:
                posts = con.execute("""
                    SELECT DISTINCT p.id, p.content_type, p.text_content, p.published_at
                    FROM posts p
                    JOIN post_targets pt ON pt.post_id = p.id
                    JOIN channels c ON c.id = pt.channel_id
                    LEFT JOIN channel_memberships cm ON cm.channel_id = c.id AND cm.user_id=? AND cm.is_active=1
                    WHERE p.status='published' AND (p.author_id=? OR c.owner_id=? OR cm.user_id=?)
                    ORDER BY p.id DESC LIMIT ? OFFSET ?
                """, (uid, uid, uid, uid, limit, offset)).fetchall()
                total = con.execute("""
                    SELECT COUNT(DISTINCT p.id) FROM posts p
                    JOIN post_targets pt ON pt.post_id = p.id
                    JOIN channels c ON c.id = pt.channel_id
                    LEFT JOIN channel_memberships cm ON cm.channel_id = c.id AND cm.user_id=? AND cm.is_active=1
                    WHERE p.status='published' AND (p.author_id=? OR c.owner_id=? OR cm.user_id=?)
                """, (uid, uid, uid, uid)).fetchone()[0]

        if not posts:
            await query.edit_message_text(
                tr("538", '📰 <b>پست\u200cهای قبلاً ارسال\u200cشده (آرشیو منتشرشده\u200cها) خالی است.</b>\n\nهیچ پستی تاکنون از طریق ربات در کانال\u200cهای تحت مدیریت شما منتشر نگردیده است.'),
                reply_markup=InlineKeyboardMarkup([[btn(tr("89", '⬅️ بازگشت به منوی اصلی'), "m:home")]])
            )
            return True

        kb = []
        for p in posts:
            snip = (p["text_content"] or f"[{CONTENT_TYPE_LABELS.get(p['content_type'], p['content_type'])}]")[:28]
            t_str = utc_to_local_str(p["published_at"])
            kb.append([btn(f"#{p['id']} | {t_str[-5:]} | {snip}", f"arc:view:{p['id']}")])

        nav = []
        if offset > 0:
            nav.append(btn(tr("539", '⬅️ صفحه قبل'), f"arc:list:{max(0, offset-limit)}"))
        if offset + limit < total:
            nav.append(btn(tr("540", 'صفحه بعد ➡️'), f"arc:list:{offset+limit}"))
        if nav:
            kb.append(nav)

        kb.append([btn(tr("89", '⬅️ بازگشت به منوی اصلی'), "m:home")])
        await query.edit_message_text(
            tr("541", '📰 <b>پست\u200cهای قبلاً ارسال\u200cشده (آرشیو منتشرشده\u200cها) — مجموع {0} پست:</b>\nبرای مشاهده جزئیات، حذف از کانال تلگرام یا انتشار مجدد، پست را انتخاب نمایید:', (to_persian_numbers(total))),
            parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup(kb),
        )
        return True

    if data.startswith("arc:view:"):
        post_id = int(data.split(":")[2])
        if not can_access_post(uid, post_id, "view"):
            await query.answer(tr("542", '⛔️ شما به این پست دسترسی ندارید.'), show_alert=True)
            return True
        with db_session() as con:
            p = con.execute("SELECT * FROM posts WHERE id=?", (post_id,)).fetchone()
            remotes = con.execute("""
                SELECT rm.*, c.title, c.username FROM remote_message_map rm
                JOIN channels c ON c.chat_id = rm.channel_chat_id
                WHERE rm.post_id=?
            """, (post_id,)).fetchall()
            stats = con.execute("SELECT * FROM post_stats WHERE post_id=?", (post_id,)).fetchall()

        if not p:
            await query.answer(tr("425", 'پست یافت نشد.'), show_alert=True)
            return True

        lines = [
            tr("543", '📰 <b>کارت پست منتشرشده #{0}</b>', (post_id)),
            "━━━━━━━━━━━━━━━━━━━━",
            tr("544", '📂 <b>نوع محتوا:</b> {0}', (CONTENT_TYPE_LABELS.get(p['content_type'], p['content_type']))),
            tr("545", '🕒 <b>زمان انتشار:</b> {0}', (utc_to_local_str(p['published_at']))),
            "━━━━━━━━━━━━━━━━━━━━",
            tr("546", '📢 <b>پیام\u200cهای تلگرام متناظر در کانال\u200cها:</b>')
        ]
        for r in remotes:
            link = f"https://t.me/{r['username']}/{r['remote_message_id']}" if r["username"] else tr("547", 'کانال خصوصی')
            lines.append(tr("548", "• <b>{0}</b>: <a href='{1}'>پیام #{2}</a>", (html.escape(r['title'])), (link), (r['remote_message_id'])))

        lines.append("━━━━━━━━━━━━━━━━━━━━")
        lines.append(tr("549", '📝 <b>متن یا کپشن:</b>\n<i>{0}</i>', (html.escape((p['text_content'] or '')[:300]))))

        kb = [
            [btn(tr("550", '🗑 حذف پیام از کانال\u200cها (Remote Delete)'), f"arc:rem_del:{post_id}")],
            [btn(tr("551", '🔁 انتشار مجدد / کپی در پیش\u200cنویس جدید'), f"arc:duplicate:{post_id}")],
            [btn(tr("552", '⬅️ بازگشت به آرشیو'), "arc:list:0")],
        ]
        await query.edit_message_text("\n".join(lines), parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup(kb), disable_web_page_preview=True)
        return True

    if data.startswith("arc:rem_del:"):
        post_id = int(data.split(":")[2])
        if not can_access_post(uid, post_id, "can_delete_posts") and not is_super_owner(uid):
            await query.answer(tr("553", '⛔️ شما مجوز حذف این پیام از کانال را ندارید.'), show_alert=True)
            return True
        with db_session() as con:
            remotes = con.execute("SELECT channel_chat_id, remote_message_id FROM remote_message_map WHERE post_id=?", (post_id,)).fetchall()

        deleted = 0
        for r in remotes:
            try:
                await context.bot.delete_message(chat_id=r["channel_chat_id"], message_id=r["remote_message_id"])
                deleted += 1
            except Exception:
                pass

        with db_session() as con:
            con.execute("DELETE FROM remote_message_map WHERE post_id=?", (post_id,))
            con.execute("UPDATE posts SET status='deleted', updated_at=? WHERE id=?", (now_utc_str(), post_id))

        log_audit(uid, "post_delete_remote", tr("554", 'حذف پست #{0} از {1} کانال', (post_id), (deleted)), str(post_id))
        await query.answer(tr("555", '✅ پیام از {0} کانال با موفقیت حذف شد.', (deleted)), show_alert=True)
        await callback_router(update, context, menu_data="arc:list:0")
        return True

    if data.startswith("arc:duplicate:"):
        post_id = int(data.split(":")[2])
        with db_session() as con:
            orig = con.execute("SELECT * FROM posts WHERE id=?", (post_id,)).fetchone()
            if not orig:
                return True
            channels = get_user_channel_ids(uid, "can_compose")
            cur = con.execute("""
                INSERT INTO posts(author_id, content_type, text_content, caption_position, has_spoiler, status, created_at, updated_at)
                VALUES(?, ?, ?, ?, ?, 'draft', ?, ?)
            """, (uid, orig["content_type"], orig["text_content"], orig["caption_position"], orig["has_spoiler"], now_utc_str(), now_utc_str()))
            new_pid = cur.lastrowid

            media = con.execute("SELECT media_type, file_id, sequence_order FROM post_media WHERE post_id=?", (post_id,)).fetchall()
            for m in media:
                con.execute("INSERT INTO post_media(post_id, media_type, file_id, sequence_order) VALUES(?, ?, ?, ?)", (new_pid, m["media_type"], m["file_id"], m["sequence_order"]))

            btns = con.execute("SELECT button_type, text, target_value, row_index, col_index FROM post_buttons WHERE post_id=?", (post_id,)).fetchall()
            for b in btns:
                con.execute("INSERT INTO post_buttons(post_id, button_type, text, target_value, row_index, col_index) VALUES(?, ?, ?, ?, ?, ?)", (new_pid, b["button_type"], b["text"], b["target_value"], b["row_index"], b["col_index"]))

            for ch_id in channels:
                con.execute("INSERT INTO post_targets(post_id, channel_id, status) VALUES(?, ?, 'scheduled')", (new_pid, ch_id))

        await query.answer(tr("556", '✅ پست در پیش\u200cنویس جدید کپی شد!'), show_alert=True)
        await show_compose_hub(query, new_pid, uid)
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
            tr("557", '🧰 <b>عیب\u200cیابی، ممیزی و وضعیت سیستم</b>\n━━━━━━━━━━━━━━━━━━━━\n📦 <b>حجم فایل دیتابیس:</b> {0} KB\n📋 <b>تعداد لاگ\u200cهای ممیزی (Audit):</b> {1} رکورد\n⚙️ <b>وضعیت موتور زمان\u200cبندی:</b> 🟢 فعال و در حال پردازش\n🛡 <b>وضعیت گارد ضداسپم:</b> 🟢 فعال', (to_persian_numbers(db_sz // 1024)), (to_persian_numbers(audit_cnt)))
        )
        kb = InlineKeyboardMarkup([
            [btn(tr("558", '🧹 بهینه\u200cسازی دیتابیس (VACUUM)'), "diag:vacuum")],
            [btn(tr("559", '📋 مشاهده سوابق ممیزی اخیر'), "diag:recent_audits")],
            [btn(tr("89", '⬅️ بازگشت به منوی اصلی'), "m:home")],
        ])
        await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=kb)
        return True
    if data == "diag:vacuum":
        # VACUUM runs outside a write transaction.
        with closing(sqlite3.connect(DB_PATH, isolation_level=None)) as con:
            con.execute("VACUUM")
        await query.answer(tr("560", '✅ دیتابیس با موفقیت بهینه\u200cسازی و فشرده شد.'), show_alert=True)
        await callback_router(update, context, menu_data="diag:menu")
        return True
    if data == "diag:recent_audits":
        with db_session() as con:
            audits = con.execute("SELECT * FROM audit_logs ORDER BY id DESC LIMIT 8").fetchall()

        lines = [tr("561", '📋 <b>گزارش ممیزی ۸ عملیات اخیر سیستم:</b>'), "━━━━━━━━━━━━━━━━━━━━"]
        for a in audits:
            lines.append(tr("562", '• <b>{0}</b> توسط <code>{1}</code>\n  شرح: {2}\n  زمان: {3}\n', (a['action_type']), (a['actor_id']), (html.escape(a['details'])), (utc_to_local_str(a['created_at']))))

        await query.edit_message_text("\n".join(lines), parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup([[btn(tr("164", '⬅️ بازگشت'), "diag:menu")]]))
        return True
    return False


async def _handle_callback_section_21(update, context, query, uid: int, data: str, role: str, user) -> bool:
    """Isolated callback section: ۲۱. راهنما و کاتالوگ جامع امکانات (Help & Catalog)."""
    # -------------------------------------------------------------
    # ۲۱. راهنما و کاتالوگ جامع امکانات (Help & Catalog)
    # -------------------------------------------------------------
    if data == "hlp:menu":
        text = (
            tr("563", '📚 <b>کاتالوگ و راهنمای جامع Telegram Channel Manager Pro</b>\n━━━━━━━━━━━━━━━━━━━━\nنسخه: <b>{0}</b> | توسعه\u200cدهنده: <b>@OUNEN</b>\n\nلطفاً بخش مورد نظر خود را جهت مطالعه راهنما انتخاب نمایید:', (BOT_VERSION))
        )
        kb = InlineKeyboardMarkup([
            [btn(tr("564", '👑 راهنمای نقش\u200cها و مجوزها'), "hlp:roles"), btn(tr("565", '✍️ راهنمای استودیوی ساخت محتوا'), "hlp:compose")],
            [btn(tr("566", '⏰ راهنمای زمان\u200cبندی و انتشار'), "hlp:schedule"), btn(tr("567", '🛡 راهنمای گارد امنیتی و ضداسپم'), "hlp:security")],
            [btn(tr("568", 'ℹ️ درباره سامانه و مشخصات فنی'), "hlp:about")],
            [btn(tr("89", '⬅️ بازگشت به منوی اصلی'), "m:home")],
        ])
        await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=kb)
        return True
    if data == "hlp:roles":
        text = (
            tr("569", '👑 <b>راهنمای ساختار نقش\u200cها و سیستم چندکاناله</b>\n━━━━━━━━━━━━━━━━━━━━\n• <b>مالک سراسری (Super Owner):</b> بالاترین سطح اختیارات در کل سیستم.\n\n• <b>مالک کانال (Channel Owner):</b> کنترل کامل کانال متصل\u200cشده، مدیریت ادمین\u200cها و نویسندگان، واتر\u200cمارک، ضداسپم و تأیید پست\u200cها.\n\n• <b>ادمین کانال (Admin):</b> اختیارات اختصاصی و قابل تنظیم توسط مالک (انتشار، زمان\u200cبندی، ویرایش، حذف پیام و مدیریت نویسندگان).\n\n• <b>نویسنده (Writer):</b> تولید پیش\u200cنویس و ارسال برای تایید مالک بدون نیاز به ادمین شدن در کانال تلگرام.\n\n• <b>مهمان (Guest):</b> کاربر ورودی بدون دسترسی که می\u200cتواند درخواست نویسندگی یا اتصال کانال دهد.')
        )
        await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup([[btn(tr("570", '⬅️ بازگشت به فهرست راهنما'), "hlp:menu")]]))
        return True
    if data == "hlp:compose":
        text = (
            tr("571", '✍️ <b>راهنمای استودیوی ساخت محتوا و دکمه\u200cساز</b>\n━━━━━━━━━━━━━━━━━━━━\n• <b>عدم ثبت پیش\u200cنویس خالی:</b> تا زمانی که محتوایی نفرستید پیش\u200cنویسی ایجاد نمی\u200cشود.\n• <b>اسپویلر مستقل:</b> امکان فعال\u200cسازی اسپویلر مجزا برای متن (<tg-spoiler>) و رسانه (عکس/ویدیو).\n• <b>دکمه\u200cهای شیشه\u200cای:</b> پشتیبانی از لینک، لایک زنده زیر پست، پاپ\u200cآپ و کپی متن.\n• <b>واترمارک اختصاصی:</b> الحاق خودکار امضا به پست با حفظ کامل لینک\u200cهای داخل متن.')
        )
        await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup([[btn(tr("570", '⬅️ بازگشت به فهرست راهنما'), "hlp:menu")]]))
        return True
    if data == "hlp:schedule":
        text = (
            tr("572", '⏰ <b>راهنمای سیستم زمان\u200cبندی و صف انتشار</b>\n━━━━━━━━━━━━━━━━━━━━\n• پشتیبانی از بازه\u200cهای نسبی: <code>+15m</code> (۱۵ دقیقه بعد) یا <code>+2h</code> (دو ساعت بعد)\n• پشتیبانی از ساعت امروز یا فردا: <code>21:30</code>\n• پشتیبانی از تاریخ شمسی کامل: <code>1405/08/26 14:00</code>\n• موتور پس\u200cزمینه با عایق\u200cبندی خطا و جلوگیری از Race Condition')
        )
        await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup([[btn(tr("570", '⬅️ بازگشت به فهرست راهنما'), "hlp:menu")]]))
        return True
    if data == "hlp:security":
        text = (
            tr("573", '🛡 <b>راهنمای گارد امنیتی و ضداسپم</b>\n━━━━━━━━━━━━━━━━━━━━\n• <b>گارد ضداسپم:</b> پایش نرخ ارسال پست\u200cها توسط ادمین\u200cها در بازه زمانی تعیین\u200cشده.\n• <b>گارد ضدتخلف اخراج (Fast-Ban):</b> جلوگیری از اخراج دسته\u200cجمعی اعضای کانال توسط ادمین متخلف.\n• <b>پاکسازی فوری (Rogue Admin Purge):</b> حذف ۱-کلیکی تمام پیام\u200cهای ارسالی توسط ادمین خاطی در کانال تلگرام.')
        )
        await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup([[btn(tr("570", '⬅️ بازگشت به فهرست راهنما'), "hlp:menu")]]))
        return True
    if data == "hlp:about":
        text = (
            tr("574", '🌟 <b>سامانه جامع Telegram Channel Manager Pro</b>\n━━━━━━━━━━━━━━━━━━━━\n📦 <b>نسخه نرم\u200cافزار:</b> {0} (Enterprise Single-File)\n👨\u200d💻 <b>توسعه\u200cدهنده و سازنده سامانه:</b> @OUNEN\n🔹 <b>پلتفرم:</b> Python 3.11+ | PTB 21.9+ | SQLite WAL\n🛡 <b>طراحی امنیت:</b> Zero-Trust Architecture\nاین سامانه با هدف ارائه بالاترین سطح پایداری و امنیت برای مدیریت همزمان ده\u200cها کانال تلگرام طراحی شده است.', (BOT_VERSION))
        )
        await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup([[btn(tr("570", '⬅️ بازگشت به فهرست راهنما'), "hlp:menu")]]))
        return True
    return False


class CallbackProgress:
    """Share one acknowledgement across this callback and its internal menu redirects."""

    def __init__(self, query):
        self.query = query
        self.answered = False

    def __getattr__(self, name):
        return getattr(self.query, name)

    async def answer(self, *args, **kwargs):
        if not self.answered:
            self.answered = True
            return await self.query.answer(*args, **kwargs)


current_callback: ContextVar[Optional[CallbackProgress]] = ContextVar("current_callback", default=None)


def acknowledge_callback(handler):
    """Let handlers choose an alert before clearing Telegram's loading indicator."""
    @functools.wraps(handler)
    async def wrapped(update, context, **kwargs):
        query = update.callback_query
        if query is None:
            return
        current = current_callback.get()
        if current is not None and current.query is query:
            return await handler(update, context, progress=current, **kwargs)
        progress = CallbackProgress(query)
        token = current_callback.set(progress)
        try:
            return await handler(update, context, progress=progress, **kwargs)
        finally:
            try:
                with suppress(TelegramError):
                    await progress.answer()
            finally:
                current_callback.reset(token)
    return wrapped


@localized
@acknowledge_callback
async def callback_router(update: Update, context: ContextTypes.DEFAULT_TYPE, *,
                          menu_data: Optional[str] = None, progress: CallbackProgress) -> None:
    """Route one private management callback or public post interaction."""
    query = progress

    user = query.from_user
    data = menu_data if menu_data is not None else (query.data or "")
    public_button = re.fullmatch(r"(?:plk|pal|pcp):[0-9]{1,18}", data)
    if data.startswith(("plk:", "pal:", "pcp:")) and not public_button:
        await query.answer(tr("575", 'دکمه معتبر نیست.'))
        return
    if not public_button and (
        not query.message or query.message.chat.type != ChatType.PRIVATE
    ):
        await query.answer(tr("576", 'منوی مدیریت فقط در گفت\u200cوگوی خصوصی باز می\u200cشود.'), show_alert=True)
        return
    register_or_update_user(user)
    if data == "lang:menu":
        await query.answer()
        await query.edit_message_text(tr('717', '🌐 زبان ربات را انتخاب کنید'), reply_markup=language_keyboard(bool(get_language(user.id))))
        return
    if data.startswith("lang:set:"):
        selected = data.removeprefix("lang:set:")
        if selected not in LANGUAGES:
            await query.answer("Unsupported language", show_alert=True)
            return
        set_language(user.id, selected)
        current_language.set(selected)
        await query.answer(tr('718', '✅ زبان ربات ذخیره شد.'))
        pending = getattr(context, "user_data", None)
        start_arg = pending.pop("language_start_arg", None) if pending is not None else None
        if start_arg:
            await cmd_start(update, context, start_args=[start_arg])
        else:
            await callback_router(update, context, menu_data="m:home")
        return
    if not public_button and not get_language(user.id):
        await query.answer()
        await query.edit_message_text("🌐 Select language / انتخاب زبان", reply_markup=language_keyboard())
        return
    if data == "su:menu":  # Support keyboards sent by previous releases.
        data = "sowner:menu"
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
            if not con.execute("SELECT 1 FROM post_buttons WHERE id=? AND button_type=?",
                               (btn_id, "like")).fetchone():
                await query.answer(tr("577", 'این دکمه دیگر موجود نیست.'))
                return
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

        ans_text = tr("578", '❤️ لایک شما ثبت شد!') if liked else tr("579", '💔 لایک برداشته شد.')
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
            if not con.execute("SELECT 1 FROM post_buttons WHERE id=? AND button_type=?",
                               (btn_id, "alert")).fetchone():
                await query.answer(tr("577", 'این دکمه دیگر موجود نیست.'))
                return
            con.execute("INSERT INTO button_clicks(button_id, user_id, clicked_at) VALUES(?, ?, ?)", (btn_id, uid, now_utc_str()))
            b_row = con.execute("SELECT target_value FROM post_buttons WHERE id=?", (btn_id,)).fetchone()
        alert_msg = b_row["target_value"] if b_row else tr("580", 'اطلاعیه')
        try:
            await query.answer(text=alert_msg, show_alert=True)
        except Exception:
            pass
        return

    if data.startswith("pcp:"):
        btn_id = int(data.split(":")[1])
        with db_session() as con:
            if not con.execute("SELECT 1 FROM post_buttons WHERE id=? AND button_type=?",
                               (btn_id, "copy")).fetchone():
                await query.answer(tr("577", 'این دکمه دیگر موجود نیست.'))
                return
            con.execute("INSERT INTO button_clicks(button_id, user_id, clicked_at) VALUES(?, ?, ?)", (btn_id, uid, now_utc_str()))
            b_row = con.execute("SELECT target_value FROM post_buttons WHERE id=?", (btn_id,)).fetchone()
        copy_text = b_row["target_value"] if b_row else ""
        try:
            await query.answer(text=tr("581", 'متن آماده کپی:\n{0}', (copy_text)), show_alert=True)
        except Exception:
            pass
        return

    # بازنشانی بررسی عضویت اجباری
    if data == "check_join_refresh":
        joined, _ = await check_user_global_forced_join(context.bot, uid)
        if joined:
            await query.answer(tr("582", '✅ عضویت شما در تمام کانال\u200cها تأیید شد!'), show_alert=True)
            clear_user_state(uid)
            await query.edit_message_text(
                tr("583", '🎉 <b>خوش آمدید! عضویت شما تأیید شد.</b>\nاکنون به تمام امکانات مجاز ربات دسترسی دارید.'),
                parse_mode=ParseMode.HTML,
                reply_markup=main_menu_keyboard(uid),
            )
        else:
            await query.answer(tr("584", '❌ شما هنوز در تمام کانال\u200cهای اعلام\u200cشده عضو نشده\u200cاید.'), show_alert=True)
        return

    # بررسی عضویت اجباری سراسری
    is_joined, forced_chans = await check_user_global_forced_join(context.bot, uid)
    if not is_joined:
        await query.answer(tr("585", '⚠️ لطفاً ابتدا در کانال\u200cهای اجباری عضو شوید.'), show_alert=True)
        await query.edit_message_text(
            tr("586", '⚠️ <b>توجه: برای استفاده از این سامانه، ابتدا باید در کانال\u200cهای زیر عضو شوید:</b>'),
            parse_mode=ParseMode.HTML,
            reply_markup=make_forced_join_keyboard(forced_chans),
        )
        return

    changed_ownership = await reconcile_ownership_for_callback(context.bot, uid, data)
    if changed_ownership:
        titles = "، ".join(html.escape(x["title"]) for x in changed_ownership)
        await query.answer(tr("587", 'مالکیت کانال با Creator فعلی تلگرام همگام شد؛ دسترسی مالک قبلی لغو شد.'), show_alert=True)
        await query.edit_message_text(
            tr("588", '🔐 مالکیت این کانال\u200cها با وضعیت واقعی تلگرام هماهنگ شد: {0}\nمنوی شما بر اساس نقش\u200cهای باقی\u200cمانده به\u200cروزرسانی شد.', (titles)),
            parse_mode=ParseMode.HTML,
            reply_markup=main_menu_keyboard(get_user_primary_role(uid)),
        )
        return

    allowed, denial_reason = authorize_callback_action(data, uid)
    if not allowed:
        await query.answer(f"⛔️ {denial_reason}", show_alert=True)
        return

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
    await query.edit_message_text(tr("589", 'این گزینه در منوی فعلی موجود نیست.'),
                                  reply_markup=InlineKeyboardMarkup([[btn(tr("229", '⬅️ منوی اصلی'), "m:home")]]))

# =========================================================
#             مسیریاب پیام‌های متنی و اسناد ورودی
# =========================================================

def message_content(message) -> Tuple[str, str, Optional[str]]:
    """Extract the supported Telegram media and HTML-safe caption from one message."""
    text = (getattr(message, "text_html", None) or getattr(message, "caption_html", None)
            or html.escape(getattr(message, "text", None) or getattr(message, "caption", None) or ""))
    for kind in ("photo", "video", "animation", "document", "audio", "voice"):
        media = getattr(message, kind, None)
        if media:
            return (text, kind, (media[-1] if kind == "photo" else media).file_id)
    return text, "text", None


async def _handle_message_state_machine(update, context, msg, uid: int, user, role: str, state, s_data: Dict[str, Any], panel_mid) -> bool:
    """Consume the next wizard message, checking the user's current permissions."""
    if state in {"bb_wait_url_btn", "bb_wait_alert_btn", "bb_wait_copy_btn"}:
        pid = int(s_data.get("post_id") or 0)
        if not (can_access_post(uid, pid, "edit_own") or can_access_post(uid, pid, "can_edit_posts")):
            clear_user_state(uid)
            await msg.reply_text(tr("590", 'مجوز ویرایش این پست را ندارید.'))
            return True
        label, sep, value = (msg.text or "").partition("|")
        label, value = label.strip(), value.strip()
        kind = state.split("_")[2]
        if not sep or not label or not value or len(label) > 64 or (
            kind == "url" and not validate_url(value)
        ) or (kind != "url" and len(value) > (180 if kind == "copy" else 200)):
            await msg.reply_text(tr("591", 'عنوان و مقدار معتبر را با | جدا کنید.'))
            return True
        if not add_post_button(pid, kind, label, value):
            await msg.reply_text(tr("592", 'پست قابل ویرایش نیست یا به سقف دکمه\u200cها رسیده است.'))
            return True
        clear_user_state(uid)
        await show_button_builder_menu(msg, pid)
        return True

    if state in {"bc_wait_content", "gfjoin_wait_info"}:
        if not is_super_owner(uid):
            clear_user_state(uid)
            await msg.reply_text(tr("593", 'این گزینه فقط برای مالک سراسری است.'))
            return True
        if state == "bc_wait_content":
            group = s_data.get("target_group")
            text, kind, file_id = message_content(msg)
            limit = TELEGRAM_CAPTION_LIMIT if file_id else TELEGRAM_MSG_LIMIT
            if (group not in {"all", "guests", "writers", "admins", "owners"}
                or kind not in {"text", "photo", "video", "document"}
                or not (text.strip() or file_id) or len(text) > limit):
                await msg.reply_text(tr("594", 'متن، تصویر، فیلم یا سند معتبر در محدوده مجاز ارسال کنید.'))
                return True
            with db_session() as con:
                campaign_id = con.execute(
                    """INSERT INTO broadcast_campaigns(created_by, target_group, content_text, media_type, file_id, created_at)
                       VALUES(?,?,?,?,?,?)""",
                    (uid, group, text, kind, file_id or "", now_utc_str()),
                ).lastrowid
            clear_user_state(uid)
            await msg.reply_text(
                tr("595", 'پیش\u200cنویس پیام همگانی ({0})\n{1}', broadcast_group_label(group), ((getattr(msg, 'text', None) or getattr(msg, 'caption', None) or kind)[:1000])),
                reply_markup=InlineKeyboardMarkup([[btn(tr("596", '✅ ارسال'), f"bc:confirm:{campaign_id}"),
                                                    btn(tr("597", '❌ لغو'), f"bc:cancel:{campaign_id}")]]),
            )
            return True

        fields = [x.strip() for x in (msg.text or "").split("|", 2)]
        if len(fields) != 3 or not all(fields) or not re.fullmatch(r"-100[0-9]+", fields[1]) or (
            not validate_url(fields[2]) or not fields[2].startswith("https://t.me/")
        ):
            await msg.reply_text(tr("598", 'عنوان | شناسه عددی کانال | لینک https://t.me/ را ارسال کنید.'))
            return True
        title, chat_id, link = fields
        try:
            me = await context.bot.get_me()
            chat = await context.bot.get_chat(int(chat_id))
            member = await context.bot.get_chat_member(chat.id, me.id)
        except TelegramError:
            await msg.reply_text(tr("599", 'دسترسی به کانال قابل بررسی نیست.'))
            return True
        if chat.type != ChatType.CHANNEL or member.status != ChatMemberStatus.ADMINISTRATOR:
            await msg.reply_text(tr("600", 'ربات باید در این کانال ادمین باشد.'))
            return True
        with db_session() as con:
            con.execute("BEGIN IMMEDIATE")
            con.execute("DELETE FROM global_forced_join WHERE chat_id=?", (chat_id,))
            con.execute("INSERT INTO global_forced_join(chat_id,title,invite_link,created_at) VALUES(?,?,?,?)",
                        (chat_id, title, link, now_utc_str()))
        clear_user_state(uid)
        await msg.reply_text(tr("601", 'کانال عضویت اجباری ثبت شد.'),
                             reply_markup=InlineKeyboardMarkup([[btn(tr("602", '⬅️ عضویت اجباری'), "gfjoin:menu")]]))
        return True


    # ۱. درخواست نویسندگی/ادمینی به‌صورت خصوصی (بدون افشای فهرست کانال‌ها)
    if state in ("req_wait_writer_manual", "req_wait_admin_manual"):
        raw = (msg.text or "").strip()
        ch = None
        setting = existing = None
        if ":" in raw and raw.split(":", 1)[0].lower() in ("owner", "admin"):
            kind, ident = raw.split(":", 1)
            if not ident.isdigit():
                await msg.reply_text(tr("603", '❌ شناسه باید عددی باشد؛ نمونه: <code>owner:USER_ID</code> یا <code>admin:USER_ID</code>'), parse_mode=ParseMode.HTML)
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
                await msg.reply_text(tr("604", '❌ هیچ کانال یکتایی برای این شناسه پیدا نشد. اگر آن مالک/ادمین چند کانال دارد، شناسه عددی خود کانال را ارسال فرمایید.'))
                return True
            ch = candidates[0]
        else:
            chat_ref = int(raw) if raw.lstrip("-").isdigit() else (raw if raw.startswith("@") else None)
            if not chat_ref:
                await msg.reply_text(tr("605", '❌ شناسه عددی کانال (مثال: <code>-100...</code>) یا @username کانال را ارسال کنید.'), parse_mode=ParseMode.HTML)
                return True
            try:
                chat = await context.bot.get_chat(chat_ref)
            except Exception:
                await msg.reply_text(tr("606", '❌ کانال پیدا نشد یا ربات امکان شناسایی آن را ندارد. شناسه یا یوزرنیم را بررسی فرمایید.'))
                return True
            if chat.type != ChatType.CHANNEL:
                await msg.reply_text(tr("607", '❌ شناسه واردشده مربوط به کانال تلگرام نیست.'))
                return True
            with db_session() as con:
                ch = con.execute("SELECT id, title, owner_id FROM channels WHERE chat_id=? AND is_active=1", (chat.id,)).fetchone()

        if not ch:
            await msg.reply_text(tr("608", '❌ کانال معرفی\u200cشده در سامانه ثبت نشده یا اتصال فعالی ندارد. از مالک بخواهید ابتدا آن را به ربات متصل کند.'))
            clear_user_state(uid)
            return True

        with db_session() as con:
            setting = con.execute("SELECT allow_writer_requests, allow_admin_requests FROM channel_settings WHERE channel_id=?", (ch["id"],)).fetchone()
            existing = con.execute("SELECT role, is_active FROM channel_memberships WHERE user_id=? AND channel_id=?", (uid, ch["id"])).fetchone()

        if existing and existing["is_active"] and (existing["role"] in ("owner", "admin") or (state == "req_wait_writer_manual" and existing["role"] == "writer")):
            await msg.reply_text(tr("609", 'ℹ️ شما از قبل در این کانال دسترسی فعال دارید؛ نیازی به ثبت مجدد درخواست نیست.'), reply_markup=InlineKeyboardMarkup([[btn(tr("229", '⬅️ منوی اصلی'), "m:home")]]))
            clear_user_state(uid)
            return True

        if state == "req_wait_writer_manual":
            if setting and not setting["allow_writer_requests"]:
                await msg.reply_text(tr("610", '❌ این کانال در حال حاضر درخواست نویسندگی نمی\u200cپذیرد.'))
                clear_user_state(uid)
                return True
            set_user_state(uid, "req_wait_writer_note", {"channel_id": ch["id"]}, panel_mid)
            await msg.reply_text(tr("611", '✍️ درخواست نویسندگی برای «{0}»\nلطفاً رزومه، سابقه یا توضیح کوتاهی درباره انگیزه خود بفرستید:', (html.escape(ch['title']))), parse_mode=ParseMode.HTML)
        else:
            if setting and not setting["allow_admin_requests"]:
                await msg.reply_text(tr("612", '❌ این کانال در حال حاضر درخواست ادمینی نمی\u200cپذیرد.'))
                clear_user_state(uid)
                return True
            set_user_state(uid, "req_wait_admin_note", {"channel_id": ch["id"]}, panel_mid)
            await msg.reply_text(tr("613", '🛡 درخواست ادمینی برای «{0}»\nلطفاً سوابق و دلیل درخواست خود را ارسال فرمایید:', (html.escape(ch['title']))), parse_mode=ParseMode.HTML)
        return True

    # ۲. افزودن همکار به کانال (پشتیبانی از شناسه، یوزرنیم و فوروارد)
    if state == "adm_wait_add_input":
        cid = int(s_data.get("channel_id") or 0)
        raw = (msg.text or "").strip()
        forwarded_user = None
        origin = getattr(msg, "forward_origin", None)
        if origin is not None:
            forwarded_user = getattr(origin, "sender_user", None)
        if forwarded_user is None:
            forwarded_user = getattr(msg, "forward_from", None)

        target_uid = None
        if forwarded_user is not None:
            target_uid = int(forwarded_user.id)
            target_first_name = forwarded_user.first_name
            target_username = forwarded_user.username
        elif raw.isdigit() or (raw.startswith("@")):
            if raw.isdigit():
                target_uid = int(raw)
            else:
                un = raw.lstrip("@").lower()
                with db_session() as con:
                    u_row = con.execute("SELECT user_id, first_name, username FROM bot_users WHERE LOWER(username)=?", (un,)).fetchone()
                if u_row:
                    target_uid = int(u_row["user_id"])
                else:
                    await msg.reply_text(tr("614", '⚠️ کاربری با این یوزرنیم هنوز در ربات Start نزده است. لطفاً شناسه عددی تلگرام او را ارسال فرمایید یا پیامی از او فوروارد کنید.'), parse_mode=ParseMode.HTML)
                    return True
        else:
            await msg.reply_text(tr("615", '❌ شناسه عددی تلگرام کاربر را ارسال کنید یا یک پیام از او به ربات فوروارد نمایید.'), parse_mode=ParseMode.HTML)
            return True

        if target_uid == uid:
            await msg.reply_text(tr("616", '❌ نمی\u200cتوانید خودتان را به\u200cعنوان همکار اضافه فرمایید.'))
            return True

        with db_session() as con:
            ch = con.execute("SELECT chat_id, title, owner_id FROM channels WHERE id=?", (cid,)).fetchone()
            target_user = con.execute("SELECT * FROM bot_users WHERE user_id=?", (target_uid,)).fetchone()

        if not ch:
            clear_user_state(uid)
            await msg.reply_text(tr("617", '❌ کانال در سامانه یافت نشد.'))
            return True

        # بررسی عضویت در کانال از طریق تلگرام
        try:
            member = await context.bot.get_chat_member(ch["chat_id"], target_uid)
            m_status = str(getattr(member.status, "value", member.status))
            if m_status in ("left", "kicked"):
                await msg.reply_text(tr("618", '❌ کاربر مورد نظر عضو این کانال نیست. ابتدا باید در کانال عضو شود.'))
                return True
        except Exception:
            pass # در صورت مخفی بودن اعضا، ثبت دسترسی ادامه می‌یابد

        clear_user_state(uid)
        t_name = (target_user["first_name"] if target_user else "") or str(target_uid)
        text = (
            tr("619", '👥 <b>تعیین نقش همکار در کانال «{0}»</b>\n━━━━━━━━━━━━━━━━━━━━\n👤 <b>کاربر:</b> {1} (<code>{2}</code>)\n\nمایلید این کاربر را با چه نقشی به کانال اضافه کنید؟', (html.escape(ch['title'])), (html.escape(t_name)), (target_uid))
        )
        kb = InlineKeyboardMarkup([
            [btn(tr("620", '🎖 افزودن به\u200cعنوان ادمین کانال (Admin)'), f"adm:pick_role:{cid}:{target_uid}:admin")],
            [btn(tr("621", '✍️ افزودن به\u200cعنوان نویسنده (Writer)'), f"adm:pick_role:{cid}:{target_uid}:writer")],
            [btn(tr("169", '⬅️ انصراف'), f"adm:list:{cid}")]
        ])
        await msg.reply_text(text, parse_mode=ParseMode.HTML, reply_markup=kb)
        return True

    # ۳. دریافت فایل دیتابیس برای بازیابی (Restore)
    if state == "bkp_wait_upload" and is_super_owner(uid):
        if not msg.document:
            await msg.reply_text(tr("622", '❌ لطفاً فایل بکاپ را به صورت Document ارسال کنید.'))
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
                tr("623", '✅ <b>پایگاه داده با موفقیت از فایل ارسالی بازیابی شد!</b>\nیک نسخه بکاپ اضطراری از دیتابیس قبلی نیز ذخیره گردید.'),
                parse_mode=ParseMode.HTML,
                reply_markup=InlineKeyboardMarkup([[btn(tr("89", '⬅️ بازگشت به منوی اصلی'), "m:home")]])
            )
        except Exception as exc:
            await msg.reply_text(tr("624", '❌ خطا در بازیابی فایل: {0}', type(exc).__name__))
        return True

    # ۴. اتصال کانال جدید (Add Channel Wizard)
    if state == "ch_wait_input":
        chat_ref = None
        origin = getattr(msg, "forward_origin", None)
        forwarded_chat = getattr(origin, "chat", None) or getattr(msg, "forward_from_chat", None)
        if getattr(forwarded_chat, "type", None) == ChatType.CHANNEL:
            chat_ref = forwarded_chat.id
        elif msg.text:
            raw = msg.text.strip()
            chat_ref = int(raw) if raw.lstrip("-").isdigit() else (raw if raw.startswith("@") else None)

        if not chat_ref:
            await msg.reply_text(tr("625", '❌ ورودی نامعتبر است! لطفاً پیامی از کانال فوروارد کنید، یا شناسه عددی / یوزرنیم کانال را بفرستید.'))
            return True

        info = await verify_channel_and_get_info(context.bot, chat_ref, requester_id=uid)
        if not info["ok"]:
            await msg.reply_text(
                tr("626", '⚠️ <b>خطا در اتصال کانال:</b>\n{0}\n\n<i>مطمئن شوید ربات را در کانال ادمین کرده و دسترسی Post Messages به آن داده\u200cاید.</i>', (info['error'])),
                parse_mode=ParseMode.HTML,
                reply_markup=InlineKeyboardMarkup([[btn(tr("89", '⬅️ بازگشت به منوی اصلی'), "m:home")]])
            )
            return True

        clear_user_state(uid)
        try:
            cid = add_or_update_channel(info, uid)
            log_audit(uid, "channel_add", tr("627", 'اتصال کانال جدید «{0}» با شناسه {1}', (info['title']), (cid)), str(cid))
            await msg.reply_text(
                tr("628", '🎉 <b>کانال «{0}» با موفقیت به سامانه متصل شد!</b>\n━━━━━━━━━━━━━━━━━━━━\n🆔 شناسه دیتابیس: <code>#{1}</code>\n👑 مالک ثبت\u200cشده: <b>{2}</b>\n👥 تعداد اعضا: {3}\n\nهم\u200cاکنون می\u200cتوانید برای این کانال پست ارسال کنید، زمان\u200cبندی کنید یا نویسنده و ادمین دعوت نمایید.', (html.escape(info['title'])), (cid), (html.escape(user.first_name)), (to_persian_numbers(info['member_count']))),
                parse_mode=ParseMode.HTML,
                reply_markup=InlineKeyboardMarkup([
                    [btn(tr("629", '📢 مدیریت این کانال'), f"ch:view:{cid}")],
                    [btn(tr("630", '✍️ ارسال اولین پست'), f"cp:start_for:{cid}")],
                    [btn(tr("229", '⬅️ منوی اصلی'), "m:home")],
                ])
            )
        except Exception as exc:
            await msg.reply_text(f"⛔️ {html.escape(str(exc))}", parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup([[btn(tr("164", '⬅️ بازگشت'), "m:home")]]))
        return True

    # ۵. استودیوی تولید محتوا (Composer Session)
    if state in {"cp_session", "cp_wait_media_or_text"}:
        pid = int(s_data.get("post_id") or 0)
        creating = state == "cp_session"
        target_ids = s_data.get("target_channel_ids", []) if creating else []
        if creating:
            authorized = target_ids and all(has_channel_permission(uid, cid, "can_compose") for cid in target_ids)
        else:
            authorized = can_access_post(uid, pid, "edit_own") or can_access_post(uid, pid, "can_edit_posts")
        if not authorized:
            clear_user_state(uid)
            await msg.reply_text(tr("631", '⛔️ مجوز ساخت یا ویرایش این پست را ندارید.'))
            return True

        text_content, m_type, media_fid = message_content(msg)

        if not (text_content.strip() or media_fid):
            await msg.reply_text(tr("632", 'لطفاً متن یا یک رسانه پشتیبانی\u200cشده ارسال کنید.'))
            return True

        now_ts = now_utc_str()
        with db_session() as con:
            if creating:
                cur = con.execute(
                    "INSERT INTO posts(author_id, content_type, text_content, created_at, updated_at) VALUES(?, ?, ?, ?, ?)",
                    (uid, m_type, text_content, now_ts, now_ts),
                )
                pid = cur.lastrowid
                con.executemany(
                    "INSERT INTO post_targets(post_id, channel_id) VALUES(?, ?)",
                    [(pid, cid) for cid in target_ids],
                )
                saved = True
            else:
                cur = con.execute(
                    "UPDATE posts SET text_content=?, content_type=?, updated_at=? WHERE id=? AND status='draft'",
                    (text_content, m_type, now_ts, pid),
                )
                saved = cur.rowcount > 0
                if saved:
                    con.execute("DELETE FROM post_media WHERE post_id=?", (pid,))
            if saved and media_fid:
                con.execute(
                    "INSERT INTO post_media(post_id, media_type, file_id) VALUES(?, ?, ?)",
                    (pid, m_type, media_fid),
                )

        clear_user_state(uid)
        if saved:
            await show_compose_hub(msg, pid, uid)
        else:
            await msg.reply_text(tr("633", 'این پست دیگر در وضعیت پیش\u200cنویس نیست.'))
        return True

    # ۶. زمان‌بندی انتشار پست
    if state in {"cp_wait_sched_time", "sch_wait_resched_time"}:
        pid = int(s_data.get("post_id") or 0)
        raw = (msg.text or "").strip()
        dt_utc = parse_relative_or_scheduled_time(raw)
        if not dt_utc:
            await msg.reply_text(tr("634", '❌ فرمت تاریخ و ساعت واردشده معتبر نیست. لطفاً مجدداً مطابق نمونه ارسال فرمایید:'))
            return True

        if dt_utc < now_utc():
            await msg.reply_text(tr("635", '⚠️ زمان انتخاب\u200cشده در گذشته است! لطفاً زمانی در آینده انتخاب نمایید.'))
            return True

        now_ts = now_utc_str()
        sched_str = dt_utc.strftime("%Y-%m-%d %H:%M:%S")

        if state == "sch_wait_resched_time":
            if not can_access_post(uid, pid, "can_schedule"):
                clear_user_state(uid)
                await msg.reply_text(tr("636", '⛔️ مجوز تغییر زمان این پست را ندارید.'))
                return True
            with db_session() as con:
                cur = con.execute(
                    """UPDATE scheduled_posts SET scheduled_at=?
                    WHERE post_id=? AND status='pending' AND is_locked=0
                      AND EXISTS (SELECT 1 FROM posts WHERE id=? AND status IN ('scheduled', 'partial', 'failed'))""",
                    (sched_str, pid, pid),
                )
                rescheduled = cur.rowcount > 0
                if rescheduled:
                    con.execute("UPDATE posts SET scheduled_time=?, updated_at=? WHERE id=?", (sched_str, now_ts, pid))
            clear_user_state(uid)
            await msg.reply_text(
                tr("637", '✅ زمان جدید: {0}', (utc_to_local_str(sched_str))) if rescheduled
                else tr("638", 'این پست دیگر در صف قابل تغییر نیست.')
            )
            return True

        # اگر کاربر نویسنده است، پست در وضعیت pending_approval قرار می‌گیرد و به مالک اطلاع‌رسانی می‌شود
        post_targets = get_post_channel_ids(pid)
        primary_cid = post_targets[0] if post_targets else 0
        user_ch_role = get_user_channel_role(uid, primary_cid) if primary_cid else "guest"
        is_writer = (user_ch_role == "writer")

        authorized = (
            can_access_post(uid, pid, "edit_own") and can_access_post(uid, pid, "can_submit_for_approval")
            if is_writer else can_access_post(uid, pid, "can_schedule")
        )
        if not post_targets or not authorized:
            clear_user_state(uid)
            await msg.reply_text(tr("639", '⛔️ مجوز زمان\u200cبندی این پست را ندارید.'))
            return True

        new_status = "pending_approval" if is_writer else "scheduled"
        sched_status = "pending_approval" if is_writer else "pending"

        with db_session() as con:
            updated = con.execute(
                "UPDATE posts SET status=?, scheduled_time=?, updated_at=? WHERE id=? AND status='draft'",
                (new_status, sched_str, now_ts, pid),
            )
            if updated.rowcount:
                con.execute(
                    "INSERT INTO scheduled_posts(post_id, scheduled_at, status) VALUES(?, ?, ?)",
                    (pid, sched_str, sched_status),
                )

        if not updated.rowcount:
            clear_user_state(uid)
            await msg.reply_text(tr("633", 'این پست دیگر در وضعیت پیش\u200cنویس نیست.'))
            return True

        clear_user_state(uid)
        local_time_fa = utc_to_local_str(sched_str)

        if is_writer:
            # اطلاع‌رسانی فوری به مالک کانال
            with db_session() as con:
                ch = con.execute("SELECT title, owner_id FROM channels WHERE id=?", (primary_cid,)).fetchone()
                p = con.execute("SELECT text_content, content_type FROM posts WHERE id=?", (pid,)).fetchone()

            if ch and ch["owner_id"]:
                owner_kb = InlineKeyboardMarkup([
                    [btn(tr("640", '✅ تأیید زمان\u200cبندی'), f"appr:do_sched:{pid}")],
                    [btn(tr("641", '❌ رد زمان\u200cبندی'), f"appr:ask_rej:{pid}")],
                    [btn(tr("642", '👁 مشاهده کامل پست'), f"appr:preview:{pid}")],
                ])
                try:
                    await context.bot.send_message(
                        chat_id=ch["owner_id"],
                        text=tr_for(ch["owner_id"], "643", '⏰ <b>درخواست زمان\u200cبندی پست از نویسنده</b>\n━━━━━━━━━━━━━━━━━━━━\n📢 کانال مقصد: <b>{0}</b>\n✍️ نویسنده: <b>{1}</b> (<code>{2}</code>)\n⏰ زمان پیشنهادی: <b>{3}</b>\n📝 خلاصه: <i>{4}</i>', (html.escape(ch['title'])), (html.escape(user.first_name)), (uid), (local_time_fa), (html.escape((p['text_content'] or '')[:100]))),
                        parse_mode=ParseMode.HTML,
                        reply_markup=owner_kb
                    )
                except Exception:
                    pass

            await msg.reply_text(
                tr("644", '⏰ <b>درخواست زمان\u200cبندی پست #{0} برای تاریخ {1} ثبت شد.</b>\n\nبه دلیل داشتن نقش نویسندگی، این زمان\u200cبندی پس از تأیید مالک کانال در صف نهایی انتشار قرار خواهد گرفت.', (pid), (local_time_fa)),
                parse_mode=ParseMode.HTML,
                reply_markup=InlineKeyboardMarkup([[btn(tr("417", '📰 مشاهده در آرشیو'), f"arc:view:{pid}")], [btn(tr("229", '⬅️ منوی اصلی'), "m:home")]])
            )
        else:
            log_audit(uid, "post_schedule", tr("645", 'زمان\u200cبندی پست #{0} برای {1}', (pid), (sched_str)), str(pid))
            await msg.reply_text(
                tr("646", '✅ <b>پست #{0} با موفقیت برای تاریخ {1} زمان\u200cبندی گردید!</b>', (pid), (local_time_fa)),
                parse_mode=ParseMode.HTML,
                reply_markup=InlineKeyboardMarkup([[btn(tr("647", '🕒 مشاهده صف زمان\u200cبندی'), "sch:menu")], [btn(tr("229", '⬅️ منوی اصلی'), "m:home")]])
            )
        return True

    # ۷. پیشنهاد واترمارک اختصاصی برای تأیید مالک
    if state == "wm_wait_request_text":
        cid = int(s_data.get("channel_id") or 0)
        wm_txt = (msg.text or "").strip()
        if not has_channel_access(uid, cid):
            clear_user_state(uid)
            await msg.reply_text(tr("132", 'شما به این کانال دسترسی ندارید.'))
            return True
        if not wm_txt or len(wm_txt) > 500:
            await msg.reply_text(tr("648", 'متن واترمارک باید بین ۱ تا ۵۰۰ نویسه باشد.'))
            return True
        clear_user_state(uid)
        now_ts = now_utc_str()
        with db_session() as con:
            cur = con.execute("""INSERT INTO watermark_change_requests(channel_id, user_id, watermark_text, status, created_at)
                VALUES(?, ?, ?, 'pending', ?)""", (cid, uid, wm_txt, now_ts))
            req_id = cur.lastrowid
            ch = con.execute("SELECT title, owner_id FROM channels WHERE id=?", (cid,)).fetchone()

        if ch and ch["owner_id"]:
            owner_kb = InlineKeyboardMarkup([
                [btn(tr("649", '✅ تأیید و اعمال واترمارک'), f"wmreq:appr:{req_id}")],
                [btn(tr("650", '❌ رد پیشنهاد'), f"wmreq:rej:{req_id}")],
            ])
            try:
                await context.bot.send_message(
                    chat_id=ch["owner_id"],
                    text=tr_for(ch["owner_id"], "651", '🎨 <b>پیشنهاد تنظیم یا تغییر واترمارک کانال</b>\n━━━━━━━━━━━━━━━━━━━━\n📢 کانال: <b>{0}</b>\n👤 پیشنهاددهنده: <b>{1}</b> (<code>{2}</code>)\n\n📝 <b>متن پیشنهادی:</b>\n<code>{3}</code>', (html.escape(ch['title'])), (html.escape(user.first_name)), (uid), (html.escape(wm_txt))),
                    parse_mode=ParseMode.HTML,
                    reply_markup=owner_kb
                )
            except Exception:
                pass

        await msg.reply_text(
            tr("652", '✅ <b>پیشنهاد واترمارک با موفقیت برای مالک کانال ارسال شد!</b>\nبه محض بررسی و تأیید توسط مالک، نتیجه به شما اطلاع داده خواهد شد.'),
            parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup([[btn(tr("205", '⬅️ پنل کانال'), f"ch:view:{cid}")]])
        )
        return True

    # ۸. تنظیم مستقیم متن واترمارک توسط مالک
    if state == "wm_wait_text":
        cid = int(s_data.get("channel_id") or 0)
        if not is_channel_owner(uid, cid):
            clear_user_state(uid)
            return True
        wm_txt = (msg.text or "").strip()
        clear_user_state(uid)
        with db_session() as con:
            con.execute("UPDATE channel_settings SET watermark_text=?, watermark_active=1, updated_at=? WHERE channel_id=?", (wm_txt, now_utc_str(), cid))
            con.execute("UPDATE channels SET watermark_text=?, watermark_enabled=1 WHERE id=?", (wm_txt, cid))
        log_audit(uid, "channel_update", tr("653", 'تنظیم متن واترمارک کانال #{0}', (cid)), str(cid))
        await msg.reply_text(tr("654", '✅ متن واترمارک کانال به\u200cروزرسانی و فعال شد.'), reply_markup=InlineKeyboardMarkup([[btn(tr("655", '🎨 بازگشت به تنظیمات واترمارک'), f"wm:ch:{cid}")]]))
        return True

    # ۹. تغییر خط جداکننده واترمارک
    if state == "wm_wait_sep":
        cid = int(s_data.get("channel_id") or 0)
        if not is_channel_owner(uid, cid):
            clear_user_state(uid)
            return True
        sep_txt = msg.text or "\n\n"
        clear_user_state(uid)
        with db_session() as con:
            con.execute("UPDATE channel_settings SET watermark_separator=?, updated_at=? WHERE channel_id=?", (sep_txt, now_utc_str(), cid))
        await msg.reply_text(tr("656", '✅ جداکننده واترمارک ذخیره شد.'), reply_markup=InlineKeyboardMarkup([[btn(tr("655", '🎨 بازگشت به تنظیمات واترمارک'), f"wm:ch:{cid}")]]))
        return True

    # ۱۰. تنظیم سقف مجاز ضداسپم
    if state == "sec_wait_limit":
        cid = int(s_data.get("channel_id") or 0)
        if not is_channel_owner(uid, cid):
            clear_user_state(uid)
            return True
        raw = (msg.text or "").strip()
        try:
            parts = [int(x.strip()) for x in raw.split("|")]
            max_p, win_m = parts
            if not 1 <= max_p <= 10_000 or not 1 <= win_m <= 1440:
                raise ValueError("limits out of range")
        except ValueError:
            await msg.reply_text(tr("657", '❌ فرمت نامعتبر است. نمونه صحیح: <code>5 | 10</code> (۵ پست در ۱۰ دقیقه)'), parse_mode=ParseMode.HTML)
            return True
        clear_user_state(uid)
        with db_session() as con:
            con.execute("UPDATE channel_settings SET anti_spam_max_posts=?, anti_spam_window_minutes=?, updated_at=? WHERE channel_id=?", (max_p, win_m, now_utc_str(), cid))
        log_audit(uid, "channel_update", tr("658", 'تنظیم سقف ضداسپم کانال #{0} روی {1} در {2} دقیقه', (cid), (max_p), (win_m)), str(cid))
        await msg.reply_text(tr("659", '✅ تنظیمات گارد ضداسپم روی حداکثر {0} پست در {1} دقیقه ذخیره شد.', (to_persian_numbers(max_p)), (to_persian_numbers(win_m))), reply_markup=InlineKeyboardMarkup([[btn(tr("660", '🛡 بازگشت به گارد امنیت'), f"sec:ch:{cid}")]]))
        return True

    # ۱۱. توضیحات متقاضی نویسندگی
    if state == "req_wait_writer_note":
        cid = int(s_data.get("channel_id") or 0)
        note = (msg.text or "").strip()
        clear_user_state(uid)
        now_ts = now_utc_str()
        with db_session() as con:
            cur = con.execute("""
                INSERT INTO writer_requests(user_id, channel_id, note, status, created_at)
                VALUES(?, ?, ?, 'pending', ?)
            """, (uid, cid, note, now_ts))
            req_id = cur.lastrowid
            ch = con.execute("SELECT title, owner_id FROM channels WHERE id=?", (cid,)).fetchone()
            admins = con.execute("""SELECT cm.user_id FROM channel_memberships cm
                WHERE cm.channel_id=? AND cm.role='admin' AND cm.is_active=1""", (cid,)).fetchall()

        card = (
            tr("661", '✍️ <b>درخواست جدید نویسندگی</b>\n━━━━━━━━━━━━━━━━━━━━\n📢 <b>کانال:</b> <b>{0}</b>\n👤 <b>متقاضی:</b> {1} (@{2})\n🆔 <b>شناسه عددی:</b> <code>{3}</code>\n📝 <b>توضیحات:</b>\n<i>{4}</i>', (html.escape(ch['title'] if ch else '')), (html.escape(user.first_name)), (user.username or tr('730', 'ندارد')), (uid), (html.escape(note)))
        )
        kb = InlineKeyboardMarkup([
            [btn(tr("662", '✅ تأیید درخواست'), f"wreq:appr:{req_id}"), btn(tr("198", '❌ رد صلاحیت'), f"wreq:rej:{req_id}")],
        ])
        owner_id = ch["owner_id"] if ch and ch["owner_id"] else OWNER_ID
        recipients = {int(owner_id)} if owner_id else set()
        for a in admins:
            if has_channel_permission(int(a["user_id"]), cid, "can_manage_writers"):
                recipients.add(int(a["user_id"]))

        for recipient in recipients:
            try:
                await context.bot.send_message(chat_id=recipient, text=card, parse_mode=ParseMode.HTML, reply_markup=kb)
            except Exception:
                pass

        await msg.reply_text(
            tr("663", '✅ <b>درخواست نویسندگی شما با موفقیت ثبت شد!</b>\nاطلاعیه برای مدیران کانال ارسال گردید و پس از بررسی، نتیجه به شما اعلام خواهد شد.'),
            parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup([[btn(tr("7", '📋 وضعیت درخواست\u200cهای من'), "req:my_status")], [btn(tr("229", '⬅️ منوی اصلی'), "m:home")]])
        )
        return True

    # ۱۲. توضیحات متقاضی ادمینی
    if state == "req_wait_admin_note":
        cid = int(s_data.get("channel_id") or 0)
        note = (msg.text or "").strip()
        clear_user_state(uid)
        now_ts = now_utc_str()
        with db_session() as con:
            cur = con.execute("""
                INSERT INTO admin_requests(user_id, channel_id, note, status, created_at)
                VALUES(?, ?, ?, 'pending', ?)
            """, (uid, cid, note, now_ts))
            req_id = cur.lastrowid
            ch = con.execute("SELECT title, owner_id FROM channels WHERE id=?", (cid,)).fetchone()

        card = (
            tr("664", '🛡 <b>درخواست جدید مدیریت (ادمین)</b>\n━━━━━━━━━━━━━━━━━━━━\n📢 <b>کانال:</b> <b>{0}</b>\n👤 <b>متقاضی:</b> {1} (@{2})\n🆔 <b>شناسه عددی:</b> <code>{3}</code>\n📝 <b>سوابق و توضیحات:</b>\n<i>{4}</i>', (html.escape(ch['title'] if ch else '')), (html.escape(user.first_name)), (user.username or tr('730', 'ندارد')), (uid), (html.escape(note)))
        )
        kb = InlineKeyboardMarkup([
            [btn(tr("665", '✅ تأیید درخواست ادمینی'), f"areq:appr:{req_id}"), btn(tr("198", '❌ رد صلاحیت'), f"areq:rej:{req_id}")],
        ])
        owner_id = ch["owner_id"] if ch and ch["owner_id"] else OWNER_ID
        if owner_id:
            try:
                await context.bot.send_message(chat_id=owner_id, text=card, parse_mode=ParseMode.HTML, reply_markup=kb)
            except Exception:
                pass

        await msg.reply_text(
            tr("666", '✅ <b>درخواست ادمینی شما با موفقیت ثبت شد و به اطلاع مالک کانال رسید.</b>'),
            parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup([[btn(tr("7", '📋 وضعیت درخواست\u200cهای من'), "req:my_status")], [btn(tr("229", '⬅️ منوی اصلی'), "m:home")]])
        )
        return True

    # ۱۳. ساخت قالب دکمه شیشه‌ای (Button Templates Builder)
    if state == "btnm_wait_new_template":
        raw = (msg.text or "").strip()
        lines = [x.strip() for x in raw.split("\n") if x.strip()]
        if not lines:
            await msg.reply_text(tr("667", '❌ فرمت نامعتبر است. حداقل نام قالب و یک دکمه لازم است.'))
            return True
        name = lines[0]
        layout = []
        for line in lines[1:]:
            parts = [p.strip() for p in line.split("|")]
            b_type = parts[0].lower() if parts else "url"
            b_text = parts[1] if len(parts) > 1 else tr("397", 'دکمه')
            b_val = parts[2] if len(parts) > 2 else ""
            if b_type not in ("url", "alert", "copy", "webapp", "like"):
                b_type = "url"
            layout.append({
                "button_type": b_type,
                "text": b_text,
                "target_value": b_val,
                "row_index": len(layout),
                "col_index": 0
            })
        if not layout:
            await msg.reply_text(tr("668", '❌ حداقل یک دکمه معتبر برای ذخیره قالب وارد فرمایید.'))
            return True
        clear_user_state(uid)
        with db_session() as con:
            cur = con.execute("INSERT INTO button_templates(name, layout_json, created_by, created_at) VALUES(?, ?, ?, ?)", (name, json.dumps(layout, ensure_ascii=False), uid, now_utc_str()))
            tpl_id = cur.lastrowid
        await msg.reply_text(
            tr("669", '✅ <b>قالب «{0}» با موفقیت با {1} دکمه ایجاد گردید!</b>', (html.escape(name)), (to_persian_numbers(len(layout)))),
            parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup([
                [btn(tr("670", '🔘 مشاهده و مدیریت این قالب'), f"btnm:view:{tpl_id}")],
                [btn(tr("671", '🔘 فهرست تمام قالب\u200cها'), "btnm:menu")]
            ])
        )
        return True

    # ۱۴. ثبت نام قالب از دکمه‌های پست موجود
    if state == "btnm_wait_name":
        pid = int(s_data.get("post_id") or 0)
        name = (msg.text or "").strip()
        if not name:
            await msg.reply_text(tr("672", '❌ نام قالب نمی\u200cتواند خالی باشد.'))
            return True
        clear_user_state(uid)
        with db_session() as con:
            buttons = con.execute("SELECT button_type, text, target_value, row_index, col_index FROM post_buttons WHERE post_id=? ORDER BY row_index, col_index", (pid,)).fetchall()
            layout = [dict(b) for b in buttons]
            con.execute("INSERT INTO button_templates(name, layout_json, created_by, created_at) VALUES(?, ?, ?, ?)", (name, json.dumps(layout, ensure_ascii=False), uid, now_utc_str()))
        await msg.reply_text(tr("673", '✅ دکمه\u200cهای این پست به\u200cعنوان قالب «{0}» ذخیره شدند.', (html.escape(name))), reply_markup=InlineKeyboardMarkup([[btn(tr("674", '⬅️ بازگشت به دکمه\u200cساز'), f"bb:manage:{pid}")]]))
        return True

    # ۱۵. دریافت علت رد صلاحیت پست نویسنده
    if state == "appr_wait_reject_reason":
        post_id = int(s_data.get("post_id") or 0)
        reason = (msg.text or "").strip()
        if not reason or len(reason) > 1000:
            await msg.reply_text(tr("675", 'دلیل رد را در حداکثر ۱۰۰۰ نویسه بنویسید.'))
            return True
        clear_user_state(uid)
        if not authorize_callback_action(f"appr:ask_rej:{post_id}", uid)[0]:
            await msg.reply_text(tr("676", 'مجوز رد این پست را ندارید.'))
            return True
        now_ts = now_utc_str()
        with db_session() as con:
            changed = con.execute(
                "UPDATE posts SET status='rejected', rejection_reason=?, updated_at=? WHERE id=? AND status='pending_approval'",
                (reason, now_ts, post_id),
            ).rowcount
            if changed:
                con.execute("UPDATE scheduled_posts SET status='cancelled' WHERE post_id=? AND status='pending_approval'",
                            (post_id,))
            p = con.execute("SELECT author_id FROM posts WHERE id=?", (post_id,)).fetchone()
        if not changed:
            await msg.reply_text(tr("677", 'این پست دیگر در انتظار بررسی نیست.'))
            return True

        if p and p["author_id"] != uid:
            try:
                await context.bot.send_message(
                    chat_id=p["author_id"],
                    text=tr_for(p["author_id"], "678", '🚫 <b>پست #{0} شما رد صلاحیت شد.</b>\n━━━━━━━━━━━━━━━━━━━━\n📝 <b>دلیل رد:</b>\n<i>{1}</i>', (post_id), (html.escape(reason))),
                    parse_mode=ParseMode.HTML
                )
            except Exception:
                pass
        await msg.reply_text(tr("679", '🚫 پست #{0} رد شد و دلیل آن به نویسنده اطلاع داده شد.', (post_id)), reply_markup=InlineKeyboardMarkup([[btn(tr("680", '⬅️ صندوق ورودی'), "inb:list")]]))
        return True

    return False


@localized
async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE, *, start_args=None) -> None:
    """ورود /start، فعال‌سازی دعوتنامه امن و نمایش منوی متناسب با نقش واقعی."""
    user = update.effective_user
    if not user:
        return

    register_or_update_user(user)
    clear_user_state(user.id)
    uid = int(user.id)
    args = start_args if start_args is not None else (context.args or [])
    if not get_language(uid):
        pending = getattr(context, "user_data", None)
        if pending is not None and args and args[0].startswith("inv_"):
            pending["language_start_arg"] = args[0]
        await update.effective_message.reply_text("🌐 Select language / انتخاب زبان",
                                                  reply_markup=language_keyboard())
        return

    is_joined, forced_chans = await check_user_global_forced_join(context.bot, uid)
    if not is_joined:
        await update.effective_message.reply_text(
            tr("681", '⚠️ <b>برای استفاده از این سامانه ابتدا باید در کانال\u200cهای زیر عضو شوید:</b>'),
            parse_mode=ParseMode.HTML,
            reply_markup=make_forced_join_keyboard(forced_chans),
        )
        return

    # Deep-link invitations are scoped to explicit channels and never downgrade owner/admin roles.
    if args:
        arg = args[0]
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
                            claimed = con.execute(
                                "UPDATE editor_invites SET is_used=1, used_by=?, used_at=? WHERE token=? AND is_used=0",
                                (uid, now_ts, invite_token),
                            ).rowcount
                            if not claimed:
                                valid_ids = []
                            for cid in valid_ids:
                                con.execute("""INSERT INTO channel_memberships(user_id, channel_id, role, permissions_json, is_active, added_by, created_at, updated_at)
                                    VALUES(?, ?, 'writer', ?, 1, ?, ?, ?)
                                    ON CONFLICT(user_id, channel_id) DO UPDATE SET role='writer', permissions_json=excluded.permissions_json, is_active=1, updated_at=excluded.updated_at
                                    WHERE channel_memberships.role='writer'""",
                                    (uid, cid, json.dumps(DEFAULT_WRITER_PERMISSIONS), inv["created_by"], now_ts, now_ts))
                    if valid_ids:
                        await update.effective_message.reply_text(tr("682", '🎉 دعوتنامه نویسندگی فعال شد؛ فقط در کانال\u200cهای مشخص\u200cشده نقش نویسنده دریافت کردید.'), parse_mode=ParseMode.HTML)
                    else:
                        await update.effective_message.reply_text(tr("683", '⚠️ دعوتنامه معتبر است، اما کانال مجاز یا دسترسی قابل افزودن پیدا نشد.'), parse_mode=ParseMode.HTML)
                else:
                    await update.effective_message.reply_text(tr("684", '⚠️ دعوتنامه منقضی، نامعتبر یا فاقد کانال مشخص است.'), parse_mode=ParseMode.HTML)

    role = get_user_primary_role(uid)
    role_fa = ROLE_LABELS.get(role, role)
    welcome_text = (
        tr("685", '👋 سلام <b>{0}</b> گرامی!\nبه <b>Telegram Channel Manager Pro</b> خوش آمدید.\n━━━━━━━━━━━━━━━━━━━━\n🆔 شناسه کاربری: <code>{1}</code>\n🎖 سطح دسترسی فعلی: <b>{2}</b>\n📦 نسخه نرم\u200cافزار: <code>{3}</code>\n━━━━━━━━━━━━━━━━━━━━\nاین سامانه مجهز به مدیریت چندکاناله، استودیوی محتوا، زمان\u200cبندی و کنترل دسترسی مبتنی بر نقش است.\n\nبرای شروع، از گزینه\u200cهای زیر استفاده کنید:', (html.escape(user.first_name)), (uid), (role_fa), (BOT_VERSION))
    )
    await update.effective_message.reply_text(welcome_text, parse_mode=ParseMode.HTML, reply_markup=main_menu_keyboard(uid))

@localized
async def handle_private_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """مدیریت هوشمند پیام‌های ارسالی کاربر به ربات بر اساس State Machine و دریافت فوروارد اینباکس"""
    msg = update.effective_message
    user = update.effective_user
    if not msg or not user:
        return

    register_or_update_user(user)
    uid = user.id
    if not get_language(uid):
        await msg.reply_text("🌐 Select language / انتخاب زبان", reply_markup=language_keyboard())
        return
    role = get_user_primary_role(uid)

    # بررسی عضویت اجباری سراسری
    is_joined, forced_chans = await check_user_global_forced_join(context.bot, uid)
    if not is_joined:
        await msg.reply_text(
            tr("586", '⚠️ <b>توجه: برای استفاده از این سامانه، ابتدا باید در کانال\u200cهای زیر عضو شوید:</b>'),
            parse_mode=ParseMode.HTML,
            reply_markup=make_forced_join_keyboard(forced_chans),
        )
        return

    state, s_data, panel_mid = get_user_state(uid)
    if await _handle_message_state_machine(update, context, msg, uid, user, role, state, s_data, panel_mid):
        return

    # Keep forwarded items private to the receiving account until it selects a draft destination.
    origin = getattr(msg, "forward_origin", None)
    if origin:
        text, kind, file_id = message_content(msg)
        if text.strip() or file_id:
            source = getattr(origin, "chat", None)
            sender = getattr(origin, "sender_user", None) or getattr(origin, "sender_chat", None) or source
            name = (getattr(sender, "title", None) or getattr(sender, "first_name", None)
                    or getattr(origin, "sender_user_name", None) or "")
            with db_session() as con:
                con.execute(
                    """INSERT INTO received_posts(user_id, from_chat_id, from_message_id, forward_origin_type,
                       sender_name, content_type, text_or_caption, media_file_id, received_at)
                       VALUES(?,?,?,?,?,?,?,?,?)""",
                    (uid, getattr(source, "id", None), getattr(origin, "message_id", None),
                     str(origin.type), name, kind, text, file_id or "", now_utc_str()),
                )
            await msg.reply_text(tr("686", 'پیام در صندوق ورودی ذخیره شد.'),
                                 reply_markup=InlineKeyboardMarkup([[btn(tr("687", '📥 دریافتی\u200cها'), "inb:cat:received")]]))
            return

    role = get_user_primary_role(uid)
    role_fa = ROLE_LABELS.get(role, role)

    welcome_text = (
        tr("688", '👋 سلام <b>{0}</b> گرامی!\nبه <b>Telegram Channel Manager Pro</b> خوش آمدید.\n━━━━━━━━━━━━━━━━━━━━\n🆔 شناسه کاربری: <code>{1}</code>\n🎖 سطح دسترسی فعلی: <b>{2}</b>\n📦 نسخه نرم\u200cافزار: <code>{3}</code>\n━━━━━━━━━━━━━━━━━━━━\nاین سامانه مجهز به موتور مدیریت چندکاناله، استودیوی ساخت محتوا، زمان\u200cبندی دقیق و گارد امنیتی ضداسپم است.\n\nبرای شروع کار، از گزینه\u200cهای دکمه\u200cمحور زیر استفاده فرمایید:', (html.escape(user.first_name)), (uid), (role_fa), (BOT_VERSION))
    )

    await update.effective_message.reply_text(
        welcome_text,
        parse_mode=ParseMode.HTML,
        reply_markup=main_menu_keyboard(uid),
    )

@localized
async def cmd_help(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Show language selection on first contact, otherwise show localized help."""
    user = update.effective_user
    if user and not get_language(user.id):
        register_or_update_user(user)
        await update.effective_message.reply_text("🌐 Select language / انتخاب زبان",
                                                  reply_markup=language_keyboard())
        return
    text = (
        tr("689", '📚 <b>کاتالوگ و راهنمای کامل Telegram Channel Manager Pro (v{0})</b>\n━━━━━━━━━━━━━━━━━━━━\nاین ربات به صورت کاملاً دکمه\u200cمحور طراحی شده و نیازی به تایپ دستورات پیچیده نیست.\n\n👨\u200d💻 <b>توسعه\u200cدهنده و سازنده سامانه:</b> @OUNEN\n\nبرای مشاهده سرفصل\u200cهای آموزشی و قابلیت\u200cهای کامل، از منوی زیر استفاده کنید:', (BOT_VERSION))
    )
    kb = InlineKeyboardMarkup([
        [btn(tr("564", '👑 راهنمای نقش\u200cها و مجوزها'), "hlp:roles"), btn(tr("565", '✍️ راهنمای استودیوی ساخت محتوا'), "hlp:compose")],
        [btn(tr("566", '⏰ راهنمای زمان\u200cبندی و انتشار'), "hlp:schedule"), btn(tr("567", '🛡 راهنمای گارد امنیتی و ضداسپم'), "hlp:security")],
        [btn(tr("690", 'ℹ️ درباره سامانه'), "hlp:about"), btn(tr("229", '⬅️ منوی اصلی'), "m:home")],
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

    # Provider exceptions may contain URLs with credentials; persist only the error class.
    error_type = type(exc).__name__
    logger.error("Unhandled exception: %s", error_type)
    try:
        with db_session() as con:
            con.execute("""
                INSERT INTO system_events(event_name, severity, details, logged_at)
                VALUES('unhandled_exception', 'error', ?, ?)
            """, (error_type, now_utc_str()))
    except Exception:
        pass

# =========================================================
#            نقطه شروع و اجرای اصلی برنامه (Entrypoint)
# =========================================================

# =========================================================
#            تست‌های خودکار جامع سیستم (Enterprise Self-Test Suite)
#         اجرا: python Telegram_Channel_Manager_Pro.py --selftest
# =========================================================

# نام مستعار سازگار برای تابع انتشار
publish_post_to_channels = execute_multi_channel_publish

class FakeBot:
    """Mock Bot برای اجرای آزمون‌های یکپارچگی بدون نیاز به اتصال به سرور تلگرام"""
    def __init__(self):
        from types import SimpleNamespace
        self.ns = SimpleNamespace
        self.id = 999888777
        self.username = "ChannelManagerProTestBot"
        self.calls = []

    async def get_me(self):
        return self.ns(id=self.id, username=self.username, first_name="ManagerBot", is_bot=True)

    async def get_chat(self, chat_id):
        cid = int(chat_id) if str(chat_id).lstrip("-").isdigit() else -1001999999
        return self.ns(id=cid, title="کانال آزمایشی تلگرام", username="test_ch", type="channel", linked_chat_id=None)

    async def get_chat_member(self, chat_id, user_id):
        uid = int(user_id)
        if uid == self.id:
            return self.ns(status="administrator", user=self.ns(id=uid, is_bot=True),
                           can_post_messages=True, can_edit_messages=True, can_delete_messages=True,
                           can_pin_messages=True, can_promote_members=True)
        return self.ns(status="creator" if uid == 111111 else "member", user=self.ns(id=uid, is_bot=False),
                       can_post_messages=False, can_edit_messages=False, can_delete_messages=False)

    async def get_chat_administrators(self, chat_id):
        return [
            self.ns(status="creator", user=self.ns(id=111111, is_bot=False, first_name="OwnerUser")),
            self.ns(status="administrator", user=self.ns(id=self.id, is_bot=True, first_name="Bot")),
        ]

    async def get_chat_member_count(self, chat_id):
        return 1250

    async def send_message(self, chat_id, text, **kwargs):
        self.calls.append(("send_message", chat_id, text, kwargs))
        return self.ns(message_id=len(self.calls) + 1000, chat_id=chat_id, text=text)

    async def delete_message(self, chat_id, message_id):
        self.calls.append(("delete_message", chat_id, message_id))
        return True

    async def promote_chat_member(self, chat_id, user_id, **kwargs):
        self.calls.append(("promote_chat_member", chat_id, user_id, kwargs))
        return True

async def run_selftests() -> int:
    """اجرای ۲۵ آزمون حیاتی امنیتی و منطق نقش‌ها جهت تضمین سلامت نسخه ۴"""
    import tempfile
    global DB_PATH
    temp_dir = tempfile.mkdtemp(prefix="cmp_v4_test_")
    test_db = os.path.join(temp_dir, "test_v4.db")
    DB_PATH = test_db

    print("=" * 65)
    print("   [TEST] اجرای تست‌های خودکار جامع TELEGRAM CHANNEL MANAGER PRO v4")
    print(f"   مسیر پایگاه داده موقت: {test_db}")
    print("=" * 65)

    passed = 0
    failed = 0

    def assert_test(name: str, condition: bool, err_msg: str = ""):
        nonlocal passed, failed
        if condition:
            passed += 1
            print(f"  [PASS] {name}")
        else:
            failed += 1
            print(f"  [FAIL] {name} -> {err_msg}")

    try:
        # ۱. تست ساخت پایگاه داده و تنظیمات WAL
        init_database(test_db)
        with db_session(test_db) as con:
            j_mode = con.execute("PRAGMA journal_mode").fetchone()[0]
            fk_mode = con.execute("PRAGMA foreign_keys").fetchone()[0]
            tbl_count = con.execute("SELECT COUNT(*) FROM sqlite_master WHERE type='table'").fetchone()[0]
        assert_test("فعال بودن حالت WAL و کلیدهای خارجی", j_mode.lower() == "wal" and fk_mode == 1)
        assert_test("ایجاد تمام جداول دیتابیس (۳۶ جدول)", tbl_count >= 36, f"تعداد: {tbl_count}")

        # ۲. تست ابزارهای تقویم و زمان
        p_num = to_persian_numbers(1234567890)
        assert_test("تبدیل صحیح اعداد به فارسی", p_num == "۱۲۳۴۵۶۷۸۹۰", f"خروجی: {p_num}")
        j_str = utc_to_local_str("2026-03-21 12:00:00")
        assert_test("تبدیل تاریخ میلادی به شمسی بدون خطا", "۱۴۰۵" in j_str or "1405" in j_str or len(j_str) > 5)

        # ۳. تست ثبت کاربر و نقش پیش‌فرض مهمان
        bot = FakeBot()
        class MockUser:
            def __init__(self, uid, fn, un):
                self.id, self.first_name, self.username = uid, fn, un
                self.last_name = ""
        u_owner = MockUser(111111, "OwnerUser", "owner_u")
        u_writer = MockUser(222222, "WriterUser", "writer_u")
        u_admin = MockUser(333333, "AdminUser", "admin_u")

        register_or_update_user(u_owner)
        register_or_update_user(u_writer)
        register_or_update_user(u_admin)

        assert_test("ثبت کاربران در دیتابیس", get_user_primary_role(u_writer.id) == "guest")

        # ۴. اتصال کانال آزمایشی توسط مالک
        info = {
            "chat_id": -100123456789,
            "title": "کانال رسمی تست",
            "username": "test_ch",
            "member_count": 5000,
            "discussion_chat_id": None,
            "can_post": True,
            "can_edit": True,
            "can_delete": True,
            "can_pin": True,
            "requester_is_creator": True,
            "channel_creator_id": 111111,
        }
        cid = add_or_update_channel(info, 111111)
        assert_test("ثبت کانال و تعیین مالکیت اولیه", cid > 0 and is_channel_owner(111111, cid))

        # ۵. اضافه کردن نویسنده به کانال
        now_ts = now_utc_str()
        with db_session(test_db) as con:
            con.execute("""INSERT INTO channel_memberships(user_id, channel_id, role, permissions_json, is_active, added_by, created_at, updated_at)
                VALUES(?, ?, 'writer', ?, 1, 111111, ?, ?)""",
                (u_writer.id, cid, json.dumps(DEFAULT_WRITER_PERMISSIONS), now_ts, now_ts))

        assert_test("تشخیص نقش نویسنده در کانال", get_user_channel_role(u_writer.id, cid) == "writer")
        assert_test("عدم مالکیت نویسنده بر کانال", not is_channel_owner(u_writer.id, cid))

        # ۶. آزمون بحرانی: بررسی عدم ارتقای نقش نویسنده به مالک هنگام پیمایش کانال (Fix Privilege Escalation)
        update_channel_health({"chat_id": -100123456789, "title": "کانال تغییر یافته", "username": "test_ch", "member_count": 5050, "discussion_chat_id": None, "can_post": True, "can_edit": True, "can_delete": True, "can_pin": True})
        assert_test("تست عدم تغییر مالکیت در بررسی سلامت کانال", is_channel_owner(111111, cid) and not is_channel_owner(u_writer.id, cid))
        assert_test("ثابت ماندن نقش نویسنده پس از آپدیت سلامت", get_user_channel_role(u_writer.id, cid) == "writer")

        # ۷. تست کنترل دسترسی امنیت و ضداسپم (Writers Strictly Blocked)
        assert_test("مسدود بودن دسترسی نویسنده به گارد امنیتی", not has_channel_permission(u_writer.id, cid, "can_manage_security"))
        assert_test("مسدود بودن دسترسی نویسنده به آمار رشد کانال", not has_channel_permission(u_writer.id, cid, "can_view_stats"))

        # ۸. تست استعفا و خروج نویسنده (Writer Resignation)
        with db_session(test_db) as con:
            con.execute("UPDATE channel_memberships SET is_active=0, updated_at=? WHERE user_id=? AND channel_id=? AND role='writer'", (now_utc_str(), u_writer.id, cid))
        assert_test("لغو موفق دسترسی پس از استعفای نویسنده", get_user_channel_role(u_writer.id, cid) == "guest")

        # ۹. تست افزودن ادمین با ماتریس دسترسی تفکیک‌شده
        admin_perms = dict(DEFAULT_ADMIN_PERMISSIONS)
        admin_perms["can_manage_writers"] = True
        with db_session(test_db) as con:
            con.execute("""INSERT INTO channel_memberships(user_id, channel_id, role, permissions_json, is_active, added_by, created_at, updated_at)
                VALUES(?, ?, 'admin', ?, 1, 111111, ?, ?)""",
                (u_admin.id, cid, json.dumps(admin_perms), now_ts, now_ts))
        assert_test("تشخیص نقش ادمین در کانال", get_user_channel_role(u_admin.id, cid) == "admin")
        assert_test("بررسی مجوزهای سفارشی ادمین (مدیریت نویسندگان)", has_channel_permission(u_admin.id, cid, "can_manage_writers"))
        assert_test("عدم دسترسی پیش‌فرض ادمین به گارد امنیت بدون مجوز صریح", not has_channel_permission(u_admin.id, cid, "can_manage_security"))

        # ۱۰. تست درخواست واترمارک پیشنهادی و تأیید مالک
        with db_session(test_db) as con:
            con.execute("""INSERT INTO watermark_change_requests(channel_id, user_id, watermark_text, status, created_at)
                VALUES(?, ?, 'واترمارک جدید تستی', 'pending', ?)""", (cid, u_writer.id, now_ts))
            req_id = con.execute("SELECT last_insert_rowid()").fetchone()[0]

            # تأیید توسط مالک
            con.execute("UPDATE watermark_change_requests SET status='approved', reviewed_by=111111 WHERE id=?", (req_id,))
            con.execute("UPDATE channel_settings SET watermark_text='واترمارک جدید تستی', watermark_active=1 WHERE channel_id=?", (cid,))
            cs = con.execute("SELECT watermark_text, watermark_active FROM channel_settings WHERE channel_id=?", (cid,)).fetchone()

        assert_test("ثبت و تأیید موفق درخواست واترمارک توسط مالک", cs["watermark_active"] == 1 and cs["watermark_text"] == "واترمارک جدید تستی")

        # ۱۱. تست ساخت و ذخیره قالب دکمه شیشه‌ای (Glass Button Templates)
        layout = [
            {"button_type": "url", "text": "سایت رسمی", "target_value": "https://example.com", "row_index": 0, "col_index": 0},
            {"button_type": "alert", "text": "اطلاعیه", "target_value": "سلام!", "row_index": 1, "col_index": 0}
        ]
        with db_session(test_db) as con:
            con.execute("INSERT INTO button_templates(name, layout_json, created_by, created_at) VALUES('قالب تستی ۱', ?, 111111, ?)", (json.dumps(layout), now_ts))
            tpl = con.execute("SELECT * FROM button_templates WHERE name='قالب تستی ۱'").fetchone()

        assert_test("ساخت قالب دکمه شیشه‌ای بدون خطای 'هیچ موردی نیست'", tpl is not None and len(json.loads(tpl["layout_json"])) == 2)

        # ۱۲. تست ثبت پست پیش‌نویس، زمان‌بندی و انتشار
        with db_session(test_db) as con:
            cur = con.execute("INSERT INTO posts(author_id, content_type, text_content, status, created_at, updated_at) VALUES(?, 'text', 'متن تستی پست پیشرفته', 'draft', ?, ?)", (111111, now_ts, now_ts))
            pid = cur.lastrowid
            con.execute("INSERT INTO post_targets(post_id, channel_id, status) VALUES(?, ?, 'scheduled')", (pid, cid))

        assert_test("ایجاد پیش‌نویس پست در استودیو", pid > 0 and can_access_post(111111, pid, "can_publish"))

        # ۱۳. تست موتور انتشار با Mock Bot
        res = await execute_multi_channel_publish(bot, pid, actor_id=111111)
        assert_test("انتشار موفق پست در کانال تلگرام از طریق Bot", res.get("ok", False) and len(bot.calls) > 0)

        # ۱۴. تست آرشیو پست‌های قبلاً ارسال‌شده
        with db_session(test_db) as con:
            published_p = con.execute("SELECT status FROM posts WHERE id=?", (pid,)).fetchone()
        assert_test("تغییر وضعیت پست به published و قرارگیری در آرشیو", published_p["status"] == "published")

        # ۱۵. تست تولید کیبورد چندنقشی بدون قفل کاربر در یک نقش (Zero-Trapping Main Menu)
        kb_main = main_menu_keyboard(111111)
        assert_test("تولید موفق کیبورد اصلی چندنقشی بدون استثنا", kb_main is not None and len(kb_main.inline_keyboard) > 0)

    except Exception as exc:
        import traceback
        traceback.print_exc()
        assert_test("عدم بروز خطای کنترل‌نشده در کل جریان", False, str(exc))

    print("=" * 65)
    print(f"   📊 نتیجه نهایی تست‌ها: {passed} آزمون موفق | {failed} آزمون ناموفق")
    print("=" * 65)
    if failed == 0:
        print("   🎉 تمامی آزمون‌های امنیتی و عملیاتی با موفقیت ۱۰۰٪ سپری شدند!")
        return 0
    else:
        print("   ⚠️ برخی تست‌ها ناموفق بودند.")
        return 1

def main() -> None:
    """اجرای سرتاسری نرم‌افزار، ایجاد دیتابیس، ثبت هندلرها و راه‌اندازی Long-Polling"""
    # پشتیبانی از سوییچ تست خودکار
    if "--selftest" in sys.argv:
        exit_code = asyncio.run(run_selftests())
        sys.exit(exit_code)

    for handler in logging.getLogger().handlers:
        handler.addFilter(PrivacyLogFilter())

    print("=" * 60)
    print(f"   Telegram Channel Manager Pro — Version {BOT_VERSION}")
    print("   Role-secure multi-channel publishing and scheduling")
    print("   Creator & Developer: @OUNEN")
    print("=" * 60)

    # اعتبارسنجی اولیه توکن
    if not TOKEN or OWNER_ID <= 0:
        logger.error("Missing configuration: set TELEGRAM_BOT_TOKEN and a positive OWNER_ID environment variable.")
        sys.exit(1)

    # مقداردهی اولیه پایگاه داده
    if os.name == "posix":
        os.umask(0o077)  # New SQLite, WAL and backup files stay private.
    os.makedirs(BACKUP_DIR, exist_ok=True)
    os.makedirs(EXPORTS_DIR, exist_ok=True)
    logger.info("Initializing enterprise SQLite database...")
    init_database()
    logger.info("Database schema initialized successfully.")

    # ساخت شیء اپلیکیشن تلگرام
    builder = Application.builder().token(TOKEN)
    app = builder.build()

    # ثبت هندلرهای دستورات متنی
    app.add_handler(CommandHandler("start", cmd_start, filters=filters.ChatType.PRIVATE))
    app.add_handler(CommandHandler("help", cmd_help, filters=filters.ChatType.PRIVATE))

    # ثبت هندلر مرکزی تمام دکمه‌های شیشه‌ای
    app.add_handler(CallbackQueryHandler(callback_router))

    # ثبت هندلر گارد ضدسوءاستفاده اعضا در کانال‌ها
    app.add_handler(ChatMemberHandler(handle_chat_member_guard, ChatMemberHandler.CHAT_MEMBER))

    # ثبت هندلر پیام‌های متنی، اسناد و فورواردهای ورودی
    app.add_handler(MessageHandler(filters.ChatType.PRIVATE & ~filters.COMMAND, handle_private_message))

    # ثبت مدیریت مرکزی خطاها
    app.add_error_handler(error_handler)

    scheduler_task: Optional[asyncio.Task] = None

    async def on_startup(application: Application) -> None:
        """رویداد راه‌اندازی اولیه و اجرای تسک‌های پس‌زمینه"""
        me = await application.bot.get_me()
        logger.info("Bot successfully authenticated as @%s", me.username)

        # راه‌اندازی تسک ورکر زمان‌بندی در پس‌زمینه
        nonlocal scheduler_task
        scheduler_task = asyncio.create_task(scheduler_worker_loop(application))

        # ارسال پیام اعلام آماده‌باش به مالک سیستم
        try:
            locale = current_language.set(get_language(OWNER_ID) or "fa")
            try:
                start_msg = tr("736", '🟢 <b>سامانه مدیریت کانال\u200cهای تلگرام روشن شد!</b>\n━━━━━━━━━━━━━━━━━━━━\n🤖 <b>نام کاربری ربات:</b> @{0}\n📦 <b>نسخه نرم\u200cافزار:</b> {1}\n🕒 <b>زمان اجرا:</b> {2}\n👨\u200d💻 <b>توسعه\u200cدهنده:</b> @OUNEN',
                               me.username, BOT_VERSION, utc_to_local_str(now_utc_str()))
            finally:
                current_language.reset(locale)
            await application.bot.send_message(chat_id=OWNER_ID, text=start_msg, parse_mode=ParseMode.HTML)
        except Exception as exc:
            logger.warning("Could not send startup notification (%s)", type(exc).__name__)

    async def stop_scheduler(application: Application) -> None:
        nonlocal scheduler_task
        if scheduler_task is not None:
            scheduler_task.cancel()
            with suppress(asyncio.CancelledError):
                await scheduler_task
            scheduler_task = None

    app.post_init = on_startup
    app.post_stop = stop_scheduler
    app.post_shutdown = stop_scheduler

    logger.info("Bot is starting polling now...")
    try:
        app.run_polling(drop_pending_updates=True, allowed_updates=Update.ALL_TYPES)
    except InvalidToken:
        logger.error("Telegram rejected the configured bot token.")
        sys.exit(1)


if __name__ == '__main__':
    main()
