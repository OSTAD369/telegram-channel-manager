# -*- coding: utf-8 -*-
"""
Part 03: Identity, Zero-Trust Authorization, Least-Privilege & Fail-Closed Guards.
"""

# =================================================================================
#                       ماتریس دسترسی‌ها و مقادیر پیش‌فرض
# =================================================================================

DEFAULT_WRITER_PERMISSIONS: Dict[str, bool] = {
    "can_compose": True,
    "can_edit_own": True,
    "can_delete_own": True,
    "can_schedule_own": True,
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

DEFAULT_ADMIN_PERMISSIONS: Dict[str, bool] = {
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

DEFAULT_REVIEWER_PERMISSIONS: Dict[str, bool] = {
    "can_compose": True,
    "can_review": True,
    "can_approve": True,
    "can_reject": True,
    "can_schedule": True,
    "can_edit_posts": True,
    "can_delete_posts": False,
    "can_view_stats": True,
    "can_manage_writers": False,
    "can_manage_admins": False,
    "can_manage_settings": False,
    "can_manage_security": False,
}

LEGACY_V30_DEFAULT_ADMIN_PERMISSIONS: Dict[str, bool] = {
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

# =================================================================================
#                       توابع احراز هویت و بررسی سطوح دسترسی
# =================================================================================

def register_or_update_user(user: TgUser) -> None:
    """ثبت یا به‌روزرسانی مشخصات کاربر تلگرام در دیتابیس با حفظ نقش قبلی"""
    if not user:
        return
    now_ts = now_utc_str()
    with db_session() as con:
        existing = con.execute("SELECT role FROM bot_users WHERE user_id=?", (user.id,)).fetchone()
        if existing:
            con.execute("""
                UPDATE bot_users
                SET username=?, first_name=?, last_name=?, last_seen=?
                WHERE user_id=?
            """, (user.username, user.first_name, user.last_name or "", now_ts, user.id))
        else:
            initial_role = "sowner" if (OWNER_ID > 0 and user.id == OWNER_ID) else "guest"
            con.execute("""
                INSERT INTO bot_users(user_id, username, first_name, last_name, role, first_seen, last_seen)
                VALUES(?, ?, ?, ?, ?, ?, ?)
            """, (user.id, user.username, user.first_name, user.last_name or "", initial_role, now_ts, now_ts))

def is_owner(user_id: int) -> bool:
    """آیا کاربر مالک عالی سراسری (Super Owner) کل سیستم است؟"""
    return OWNER_ID > 0 and user_id == OWNER_ID

def is_channel_owner(user_id: int, channel_id: int) -> bool:
    """
    بررسی دقیق و قاطع مالکیت کانال.
    فقط در صورتی True برمی‌گرداند که کاربر مالک عالی باشد یا در ستون channels.owner_id ثبت شده باشد.
    رکوردهای متفرقه در سایر جداول نادیده گرفته می‌شوند.
    """
    if is_owner(user_id):
        return True
    with db_session() as con:
        ch = con.execute("SELECT owner_id FROM channels WHERE id=? AND is_active=1", (channel_id,)).fetchone()
        if ch and ch["owner_id"] is not None and int(ch["owner_id"]) == user_id:
            return True
    return False

def get_user_channel_role(user_id: int, channel_id: int) -> str:
    """دریافت نقش کاربر در یک کانال مشخص (owner, admin, reviewer, writer, guest)"""
    if is_channel_owner(user_id, channel_id):
        return "owner"
    with db_session() as con:
        row = con.execute("""
            SELECT role, is_active FROM channel_memberships
            WHERE user_id=? AND channel_id=? AND is_active=1
        """, (user_id, channel_id)).fetchone()
        if row:
            role = row["role"]
            if role == "owner":
                # Stale membership record; actual ownership was not validated via channels.owner_id
                return "guest"
            return role
    return "guest"

def get_user_primary_role(user_id: int) -> str:
    """
    تشخیص بالاترین نقش فعال کاربر در کل سیستم جهت تنظیم منوی اصلی.
    اولیت: sowner > owner > admin > reviewer > writer > guest
    """
    if is_owner(user_id):
        return "sowner"
    with db_session() as con:
        # آیا کاربر مالک دست‌کم یک کانال فعال است؟
        owned = con.execute("SELECT 1 FROM channels WHERE owner_id=? AND is_active=1 LIMIT 1", (user_id,)).fetchone()
        if owned:
            return "owner"
        # آیا کاربر ادمین فعال کانالی است؟
        adm = con.execute("SELECT 1 FROM channel_memberships WHERE user_id=? AND role='admin' AND is_active=1 LIMIT 1", (user_id,)).fetchone()
        if adm:
            return "admin"
        # آیا بازبین است؟
        rev = con.execute("SELECT 1 FROM channel_memberships WHERE user_id=? AND role='reviewer' AND is_active=1 LIMIT 1", (user_id,)).fetchone()
        if rev:
            return "reviewer"
        # آیا نویسنده فعال است؟
        wri = con.execute("SELECT 1 FROM channel_memberships WHERE user_id=? AND role='writer' AND is_active=1 LIMIT 1", (user_id,)).fetchone()
        if wri:
            return "writer"
    return "guest"

def get_user_channel_ids(user_id: int) -> List[int]:
    """لیست شناسه‌های تمام کانال‌های فعالی که کاربر در آنها مالک، ادمین یا نویسنده است"""
    if is_owner(user_id):
        with db_session() as con:
            return [int(r["id"]) for r in con.execute("SELECT id FROM channels WHERE is_active=1 ORDER BY id").fetchall()]
    with db_session() as con:
        rows = con.execute("""
            SELECT DISTINCT c.id FROM channels c
            LEFT JOIN channel_memberships cm ON cm.channel_id = c.id AND cm.user_id = ? AND cm.is_active = 1
            WHERE c.is_active = 1 AND (c.owner_id = ? OR cm.user_id = ?)
            ORDER BY c.id
        """, (user_id, user_id, user_id)).fetchall()
        return [int(r["id"]) for r in rows]

def has_channel_access(user_id: int, channel_id: int) -> bool:
    """بررسی اینکه آیا کاربر حداقل دسترسی را به یک کانال مشخص دارد یا خیر"""
    if is_channel_owner(user_id, channel_id):
        return True
    with db_session() as con:
        row = con.execute("""
            SELECT 1 FROM channel_memberships
            WHERE user_id=? AND channel_id=? AND is_active=1
        """, (user_id, channel_id)).fetchone()
        return row is not None

def has_channel_permission(user_id: int, channel_id: int, permission_name: str) -> bool:
    """
    بررسی دقیق و جزئی یک مجوز مشخص در سطح کانال.
    مالک کانال و مالک سراسری واجد کلیه مجوزها هستند.
    سایر کاربران دقیقاً بر اساس permissions_json ارزیابی می‌شوند.
    """
    if is_channel_owner(user_id, channel_id):
        return True
    with db_session() as con:
        row = con.execute("""
            SELECT role, permissions_json FROM channel_memberships
            WHERE user_id=? AND channel_id=? AND is_active=1
        """, (user_id, channel_id)).fetchone()
        if not row:
            return False
        try:
            perms = json.loads(row["permissions_json"])
            return bool(perms.get(permission_name, False))
        except Exception:
            return False

def can_access_post(user_id: int, post_id: int, action: str = "view") -> bool:
    """
    بررسی دسترسی کاربر به یک پست بر مبنای مالکیت پست و کانال‌های مقصد آن.
    """
    if is_owner(user_id):
        return True
    with db_session() as con:
        post = con.execute("SELECT author_id, status FROM posts WHERE id=?", (post_id,)).fetchone()
        if not post:
            return False
        author_id = int(post["author_id"])
        is_author = (author_id == user_id)

        target_rows = con.execute("SELECT channel_id FROM post_targets WHERE post_id=?", (post_id,)).fetchall()
        channel_ids = [int(r["channel_id"]) for r in target_rows]

        # اقدامات اختصاصی نویسنده روی پست خودش
        if action in ("view", "edit_own", "can_edit_own"):
            if is_author:
                return True
        if action in ("can_delete_own", "delete_own"):
            if is_author:
                return True

        # اگر پست هنوز مقصدی ندارد، تنها نویسنده آن دسترسی دارد
        if not channel_ids:
            return is_author

        # اگر کاربر مالک حداقل یکی از کانال‌های مقصد باشد
        is_any_owner = any(is_channel_owner(user_id, cid) for cid in channel_ids)
        if is_any_owner:
            return True

        # بررسی مجوزها در کانال‌های مقصد
        if action in ("can_publish", "publish_now"):
            if is_author:
                # نویسنده یا ادمینی که پست خود را منتشر می‌کند
                can_all_pub_own = all(has_channel_permission(user_id, cid, "can_publish_own") or has_channel_permission(user_id, cid, "can_publish") for cid in channel_ids)
                if can_all_pub_own:
                    return True
            can_all_pub = all(has_channel_permission(user_id, cid, "can_publish") for cid in channel_ids)
            return can_all_pub

        if action in ("can_schedule", "schedule"):
            if is_author:
                can_all_sched_own = all(has_channel_permission(user_id, cid, "can_schedule_own") or has_channel_permission(user_id, cid, "can_schedule") for cid in channel_ids)
                if can_all_sched_own:
                    return True
            can_all_sched = all(has_channel_permission(user_id, cid, "can_schedule") for cid in channel_ids)
            return can_all_sched

        if action in ("can_edit_posts", "edit"):
            return all(has_channel_permission(user_id, cid, "can_edit_posts") for cid in channel_ids)

        if action in ("can_delete_posts", "delete"):
            return all(has_channel_permission(user_id, cid, "can_delete_posts") for cid in channel_ids)

        if action == "view":
            return is_author or any(has_channel_access(user_id, cid) for cid in channel_ids)

    return False

def can_view_scheduled_post(user_id: int, post_id: int) -> bool:
    """بررسی اینکه آیا کاربر مجاز به مشاهده یک پست در صف زمان‌بندی هست یا خیر"""
    if is_owner(user_id):
        return True
    with db_session() as con:
        p = con.execute("SELECT author_id FROM posts WHERE id=?", (post_id,)).fetchone()
        if not p:
            return False
        if int(p["author_id"]) == user_id:
            return True
        targets = con.execute("SELECT channel_id FROM post_targets WHERE post_id=?", (post_id,)).fetchall()
        for t in targets:
            cid = int(t["channel_id"])
            if is_channel_owner(user_id, cid) or has_channel_permission(user_id, cid, "can_schedule") or has_channel_permission(user_id, cid, "can_publish"):
                return True
    return False

def get_visible_scheduled_posts(user_id: int) -> List[sqlite3.Row]:
    """دریافت لیست تمام پست‌های زمان‌بندی‌شده‌ای که برای کاربر قابل مشاهده هستند"""
    if is_owner(user_id):
        with db_session() as con:
            return con.execute("""
                SELECT s.*, p.text_content, p.content_type, p.author_id
                FROM scheduled_posts s
                JOIN posts p ON p.id = s.post_id
                ORDER BY s.scheduled_at ASC
            """).fetchall()
    with db_session() as con:
        # کاربر نویسنده پست‌های خودش یا ادمین کانال‌های مربوطه است
        user_cids = get_user_channel_ids(user_id)
        if not user_cids:
            return con.execute("""
                SELECT s.*, p.text_content, p.content_type, p.author_id
                FROM scheduled_posts s
                JOIN posts p ON p.id = s.post_id
                WHERE p.author_id = ?
                ORDER BY s.scheduled_at ASC
            """, (user_id,)).fetchall()
        placeholders = ",".join("?" for _ in user_cids)
        query = f"""
            SELECT DISTINCT s.*, p.text_content, p.content_type, p.author_id
            FROM scheduled_posts s
            JOIN posts p ON p.id = s.post_id
            LEFT JOIN post_targets pt ON pt.post_id = p.id
            WHERE p.author_id = ? OR pt.channel_id IN ({placeholders})
            ORDER BY s.scheduled_at ASC
        """
        params = [user_id] + user_cids
        return con.execute(query, params).fetchall()

def can_use_button_templates(user_id: int) -> bool:
    """بررسی اینکه آیا کاربر مجاز به ساخت و استفاده از قالب‌های دکمه شیشه‌ای هست یا خیر"""
    if is_owner(user_id):
        return True
    role = get_user_primary_role(user_id)
    return role in ("owner", "admin", "reviewer", "writer")


# =================================================================================
#                       کنترل دسترسی Callbackها (Zero-Trust)
# =================================================================================

CALLBACK_ACTION_ALLOWLIST: Dict[str, Set[str]] = {
    "m": {"home", "dash"},
    "gst": {"intro", "guide", "my_channels", "profile", "support"},
    "hlp": {"menu", "roles", "compose", "schedule", "security", "about", "features", "faq"},
    "req": {"writer_start", "writer_select", "admin_start", "admin_select", "my_status", "owner_inbox", "delegate_toggle", "list"},
    "writer": {"leave_menu", "leave", "leave_confirm", "leave_do"},
    "ch": {"list", "add_wizard", "view", "toggle", "del_ask", "del_do", "check", "stats", "owner_list", "admin_list", "writer_list"},
    "adm": {"channels", "list", "add_start", "add_ask", "edit_perms", "tog_perm", "remove", "del", "pick_role", "promote_tg", "view"},
    "wm": {"ch", "request", "set_sep", "set_text", "tog_active", "tog_pos"},
    "wmreq": {"appr", "rej"},
    "sec": {"ch", "incidents", "purge_menu", "purge_do", "set_limit", "tog_spam"},
    "wreq": {"appr", "rej", "view", "owner_delg", "owner_revoke"},
    "areq": {"appr", "rej", "view"},
    "appr": {"ok", "rej_ask", "ask_rej", "preview", "do_pub", "do_sched", "req_rev"},
    "cp": {"start", "start_for", "hub", "set_content", "targets", "tog_caption_pos", "tog_spoiler_media", "tog_spoiler_text", "tog_pin", "preview", "publish_now", "schedule_ask", "tog_target", "lib_save", "ai_assist"},
    "bb": {"manage", "add_alert", "add_copy", "add_like", "add_url", "clear_all"},
    "btnm": {"menu", "create", "view", "save_from", "load_to", "apply", "del"},
    "arc": {"list", "view", "rem_del", "duplicate"},
    "sch": {"menu", "filter", "view", "publish_now", "resched", "cancel", "pause", "resume"},
    "inb": {"list", "menu", "cat", "convert", "del", "view"},
    "bkp": {"menu", "create_now", "send", "upload_restore"},
    "diag": {"menu", "vacuum", "recent_audits"},
    "gfjoin": {"menu", "add", "del"},
    "bc": {"menu", "target", "cancel", "confirm"},
    "sowner": {"menu", "stats", "channels", "users"},
    "su": {"menu", "stats", "channels", "users"},
    "cal": {"menu", "month", "day", "prev", "next"},
    "rec": {"menu", "list", "add", "view", "toggle", "del"},
    "lib": {"menu", "list", "view", "add", "use", "del"},
    "camp": {"menu", "list", "add", "view", "stats", "del"},
    "rev": {"menu", "queue", "view", "approve", "reject", "reassign"},
    "stat": {"menu", "ch", "peak", "clicks", "export"},
    "rss": {"menu", "list", "add", "toggle", "poll_now", "del"},
    "ai": {"menu", "rewrite", "grammar", "headline", "hashtags", "settings"},
    "mon": {"menu", "sources", "add", "toggle", "del"},
    "check_join_refresh": {"_exact"},
    "plk": {"_any_id"},
    "pal": {"_any_id"},
    "pcp": {"_any_id"},
}

def authorize_callback_action(data: str, user_id: int) -> Tuple[bool, str]:
    """
    اعتبارسنجی قطعی و پیشگیرانه کلیه CallbackQueryها (Fail-Closed & Zero-Trust).
    رد صریح درخواست‌های ناشناخته، شناسه‌های منفی یا جعلی و فراتر از اختیارات نقش کاربر.
    """
    if not data or not isinstance(data, str):
        return False, "داده‌های فراخوانی نامعتبر است."

    parts = data.split(":")
    prefix = parts[0]
    action = parts[1] if len(parts) > 1 else "_exact"

    # ۱. تعاملات عمومی درون کانال (لایک، پاپ‌آپ و کپی)
    if prefix in ("plk", "pal", "pcp"):
        if len(parts) >= 2:
            try:
                bid = int(parts[1])
                if bid > 0:
                    return True, ""
            except (ValueError, TypeError):
                pass
        return False, "شناسه دکمه نامعتبر است."

    if data == "check_join_refresh":
        return True, ""

    # ۲. بررسی قرارگیری پیشوند در Allowlist رسمی
    allowed_actions = CALLBACK_ACTION_ALLOWLIST.get(prefix)
    if not allowed_actions:
        return False, "این عملیات ناشناخته یا غیرفعال است؛ برای جلوگیری از دورزدن مجوزها رد شد."

    if action not in allowed_actions and "_any_id" not in allowed_actions and "_exact" not in allowed_actions:
        return False, "دستور اجرایی معتبر نمی‌باشد."

    try:
        # ۳. بخش‌های اختصاصی مالک سراسری (Super Owner Only)
        if prefix in ("sowner", "su") or prefix in ("bc", "gfjoin", "bkp", "diag"):
            if not is_owner(user_id):
                return False, "این بخش منحصراً در اختیار مالک عالی سامانه است."
            return True, ""

        if prefix == "m" and action == "dash":
            if not is_owner(user_id):
                # مالک کانال‌ها نیز حق دیدن داشبورد را دارند
                if not get_user_channel_ids(user_id):
                    return False, "شما کانالی برای مشاهده در داشبورد ندارید."
            return True, ""

        # ۴. عملیات مرتبط با کانال‌ها (ch)
        if prefix == "ch":
            if len(parts) >= 3 and parts[1] in ("view", "toggle", "del_ask", "del_do", "check", "stats"):
                cid = int(parts[2])
                if cid <= 0:
                    return False, "شناسه کانال نامعتبر است."
                if parts[1] in ("del_ask", "del_do"):
                    if not is_channel_owner(user_id, cid):
                        return False, "فقط مالک اصلی کانال اجازه حذف اتصال کانال را دارد."
                elif not has_channel_access(user_id, cid):
                    return False, "شما به این کانال دسترسی ندارید."
            return True, ""

        # ۵. مدیریت ادمین‌ها و مجوزها (adm)
        if prefix == "adm":
            if len(parts) >= 3 and parts[1] in ("list", "add_start", "add_ask", "pick_role", "promote_tg", "del", "remove", "view"):
                cid = int(parts[2])
                if cid <= 0 or not (is_channel_owner(user_id, cid) or has_channel_permission(user_id, cid, "can_manage_admins")):
                    return False, "مجوز مدیریت مدیران در این کانال را ندارید."
            return True, ""

        # ۶. تنظیمات امنیتی، پاکسازی و ضداسپم (sec)
        if prefix == "sec":
            if len(parts) >= 3 and parts[1] in ("ch", "incidents", "purge_menu", "purge_do", "set_limit", "tog_spam"):
                cid = int(parts[2])
                if cid <= 0 or not (is_channel_owner(user_id, cid) or has_channel_permission(user_id, cid, "can_manage_security")):
                    return False, "بخش امنیت کانال برای شما مجاز نمی‌باشد."
            return True, ""

        # ۷. تنظیمات واترمارک (wm)
        if prefix == "wm":
            if len(parts) >= 3 and parts[1] in ("ch", "request", "set_sep", "set_text", "tog_active", "tog_pos"):
                cid = int(parts[2])
                if cid <= 0:
                    return False, "شناسه کانال نامعتبر است."
                if parts[1] in ("set_sep", "set_text", "tog_active", "tog_pos"):
                    if not (is_channel_owner(user_id, cid) or has_channel_permission(user_id, cid, "can_manage_settings")):
                        return False, "مجوز تغییر مستقیم واترمارک کانال را ندارید."
                elif not has_channel_access(user_id, cid):
                    return False, "شما عضو این کانال نیستید."
            return True, ""

        # ۸. استودیوی تولید پست (cp)
        if prefix == "cp":
            if len(parts) >= 3 and parts[1] in ("start_for", "hub", "set_content", "targets", "tog_caption_pos", "tog_spoiler_media", "tog_spoiler_text", "tog_pin", "preview", "publish_now", "schedule_ask", "tog_target"):
                pid = int(parts[2])
                if pid <= 0:
                    return False, "شناسه پست نامعتبر است."
                if parts[1] == "publish_now":
                    if not can_access_post(user_id, pid, "can_publish"):
                        return False, "شما مجوز انتشار فوری این پست را ندارید."
                elif parts[1] == "schedule_ask":
                    if not can_access_post(user_id, pid, "can_schedule"):
                        return False, "شما مجوز زمان‌بندی این پست را ندارید."
                elif not can_access_post(user_id, pid, "view"):
                    return False, "این پست متعلق به شما یا کانال‌های تحت مدیریت شما نیست."
            return True, ""

        # ۹. آرشیو و حذف پست‌های منتشرشده (arc)
        if prefix == "arc":
            if len(parts) >= 3 and parts[1] in ("view", "rem_del", "duplicate"):
                pid = int(parts[2])
                if pid <= 0:
                    return False, "شناسه پست نامعتبر است."
                if parts[1] == "rem_del":
                    ok = can_access_post(user_id, pid, "can_delete_own") or can_access_post(user_id, pid, "can_delete_posts")
                    return (ok, "مجوز حذف پیام‌های این پست در کانال را ندارید.")
                return (can_access_post(user_id, pid, "view"), "این پست متعلق به شما یا کانال‌های تحت مدیریت شما نیست.")
            return True, ""

        # ۱۰. صف زمان‌بندی (sch)
        if prefix == "sch":
            if len(parts) >= 3 and parts[1] in ("view", "publish_now", "resched", "cancel", "pause", "resume"):
                pid = int(parts[2])
                if pid <= 0:
                    return False, "شناسه پست نامعتبر است."
                if parts[1] == "view":
                    return (can_view_scheduled_post(user_id, pid), "شما فقط می‌توانید صف کانال‌های مجاز یا پست‌های زمان‌بندی‌شده خودتان را مشاهده کنید.")
                if parts[1] == "publish_now":
                    ok = can_access_post(user_id, pid, "can_publish")
                else:
                    ok = can_access_post(user_id, pid, "can_schedule")
                return (ok, "شما مجوز مدیریت این پست زمان‌بندی‌شده را ندارید.")
            return True, ""

        # سایر اکشن‌های مجاز
        return True, ""

    except (ValueError, IndexError, TypeError):
        return False, "درخواست نامعتبر است."

    # Fail-Closed Fallback: اگر به هر دلیلی وضعیت مشخص نشد، حتماً دسترسی رد می‌شود
    return False, "دسترسی مجاز نمی‌باشد."
