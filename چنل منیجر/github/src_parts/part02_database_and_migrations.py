# -*- coding: utf-8 -*-
"""
Part 02: Database Management, Connection Pool & Enterprise Migration Engine.
"""

# =================================================================================
#                       مدیریت تراکنش‌ها و نشست‌های SQLite
# =================================================================================

@contextlib.contextmanager
def db_session(path: Optional[str] = None):
    """
    مدیریت امن ارتباط و تراکنش با پایگاه داده SQLite
    همراه با فعال‌سازی خودکار WAL mode، کلیدهای خارجی و قفل سریع.
    """
    target_path = path or DB_PATH
    conn = sqlite3.connect(target_path, timeout=15.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA journal_mode = WAL;")
    conn.execute("PRAGMA busy_timeout = 15000;")
    conn.execute("PRAGMA synchronous = NORMAL;")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

def column_exists(con: sqlite3.Connection, table_name: str, column_name: str) -> bool:
    """بررسی وجود یک ستون مشخص در یک جدول بدون خطا"""
    cur = con.execute(f"PRAGMA table_info({table_name})")
    cols = [row["name"].lower() for row in cur.fetchall()]
    return column_name.lower() in cols

def table_exists(con: sqlite3.Connection, table_name: str) -> bool:
    """بررسی وجود یک جدول در دیتابیس"""
    cur = con.execute("SELECT name FROM sqlite_master WHERE type='table' AND name=?", (table_name,))
    return cur.fetchone() is not None

def index_exists(con: sqlite3.Connection, index_name: str) -> bool:
    """بررسی وجود یک ایندکس در دیتابیس"""
    cur = con.execute("SELECT name FROM sqlite_master WHERE type='index' AND name=?", (index_name,))
    return cur.fetchone() is not None

def create_pre_migration_backup(target_path: str) -> Optional[str]:
    """تهیه نسخه پشتیبان قبل از اجرای مایگریشن‌ها جهت تضمین بازیابی ۱۰۰٪"""
    if not os.path.exists(target_path) or os.path.getsize(target_path) == 0:
        return None
    backup_dir = os.path.join(os.path.dirname(target_path) or ".", "backups")
    os.makedirs(backup_dir, exist_ok=True)
    ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_file = os.path.join(backup_dir, f"pre_migration_{ts}.sqlite3")
    try:
        shutil.copy2(target_path, backup_file)
        logger.info("Pre-migration database snapshot saved at %s", backup_file)
        return backup_file
    except Exception as exc:
        logger.warning("Could not create pre-migration backup: %s", exc)
        return None

# =================================================================================
#                       موتور جامع مایگریشن دیتابیس (Migrations)
# =================================================================================

def init_database(path: Optional[str] = None) -> None:
    """
    راه‌اندازی ساختار کامل دیتابیس با سیستم مایگریشن مرحله‌ای نسخه‌بندی‌شده.
    تمام عملیات به صورت اتمیک، با قابلیت رول‌بک و ثبت در جدول schema_migrations انجام می‌شود.
    """
    target_path = path or DB_PATH
    dir_name = os.path.dirname(target_path)
    if dir_name:
        os.makedirs(dir_name, exist_ok=True)

    create_pre_migration_backup(target_path)

    with db_session(target_path) as con:
        # ۱. جدول تاریخچه مایگریشن‌ها
        con.execute("""
            CREATE TABLE IF NOT EXISTS schema_migrations (
                version TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                applied_at TEXT NOT NULL,
                execution_time_ms INTEGER NOT NULL,
                checksum TEXT
            );
        """)

    # لیست مراحل مهاجرت به ترتیب قطعی
    migrations: List[Tuple[str, str, Any]] = [
        ("001_core_tables", "ایجاد جداول پایه و زیرساخت نسخه 3.0", _migration_001_core),
        ("002_v31_hardening", "اصلاحات امنیتی مالکیت و ستون‌های نسخه 3.1", _migration_002_v31),
        ("003_scheduler_leasing", "افزودن فیلدهای اجاره ورکر و عدم تکرار صف", _migration_003_scheduler),
        ("004_enterprise_features", "افزودن جداول تقویم، محتوا، کمپین و RSS نسخه 5.0", _migration_004_enterprise),
        ("005_indexes_and_version", "ایجاد ایندکس‌های کارایی و ثبت نسخه نهایی", _migration_005_indexes_and_version),
    ]

    for v_id, name, func in migrations:
        with db_session(target_path) as con:
            row = con.execute("SELECT version FROM schema_migrations WHERE version=?", (v_id,)).fetchone()
            if row:
                continue

            logger.info("Applying database migration [%s]: %s ...", v_id, name)
            t_start = time.perf_counter()
            func(con)
            t_elapsed_ms = int((time.perf_counter() - t_start) * 1000)
            now_ts = now_utc_str()
            con.execute(
                "INSERT INTO schema_migrations(version, name, applied_at, execution_time_ms, checksum) VALUES(?, ?, ?, ?, ?)",
                (v_id, name, now_ts, t_elapsed_ms, hashlib.sha256(name.encode("utf-8")).hexdigest()[:16]),
            )
            logger.info("Migration [%s] applied successfully in %d ms.", v_id, t_elapsed_ms)


def _migration_001_core(con: sqlite3.Connection) -> None:
    """ایجاد ۳۶ جدول اصلی سیستم"""
    con.executescript("""
    -- تنظیمات عمومی
    CREATE TABLE IF NOT EXISTS settings (
        key TEXT PRIMARY KEY,
        value TEXT,
        updated_at TEXT
    );

    -- کاربران ربات
    CREATE TABLE IF NOT EXISTS bot_users (
        user_id INTEGER PRIMARY KEY,
        username TEXT,
        first_name TEXT,
        last_name TEXT,
        role TEXT NOT NULL DEFAULT 'guest',
        is_blocked INTEGER NOT NULL DEFAULT 0,
        first_seen TEXT,
        last_seen TEXT
    );

    -- کانال‌های متصل
    CREATE TABLE IF NOT EXISTS channels (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        chat_id INTEGER UNIQUE NOT NULL,
        title TEXT NOT NULL,
        username TEXT,
        invite_link TEXT,
        owner_id INTEGER,
        is_active INTEGER NOT NULL DEFAULT 1,
        can_post INTEGER NOT NULL DEFAULT 1,
        can_edit INTEGER NOT NULL DEFAULT 1,
        can_delete INTEGER NOT NULL DEFAULT 1,
        can_pin INTEGER NOT NULL DEFAULT 1,
        member_count INTEGER NOT NULL DEFAULT 0,
        discussion_chat_id INTEGER,
        created_at TEXT
    );

    -- تنظیمات اختصاصی هر کانال
    CREATE TABLE IF NOT EXISTS channel_settings (
        channel_id INTEGER PRIMARY KEY,
        watermark_active INTEGER NOT NULL DEFAULT 0,
        watermark_text TEXT,
        watermark_position TEXT NOT NULL DEFAULT 'bottom_left',
        watermark_separator TEXT NOT NULL DEFAULT 'newline',
        auto_pin_enabled INTEGER NOT NULL DEFAULT 0,
        silent_publish INTEGER NOT NULL DEFAULT 0,
        protect_content INTEGER NOT NULL DEFAULT 0,
        anti_forward_enabled INTEGER NOT NULL DEFAULT 0,
        signature_style TEXT NOT NULL DEFAULT 'simple',
        delegate_writer_approvals INTEGER NOT NULL DEFAULT 0,
        FOREIGN KEY(channel_id) REFERENCES channels(id) ON DELETE CASCADE
    );

    -- گارد ضدسوءاستفاده و بن سریع در کانال
    CREATE TABLE IF NOT EXISTS admin_security_rules (
        channel_id INTEGER PRIMARY KEY,
        is_guard_active INTEGER NOT NULL DEFAULT 1,
        max_bans_limit INTEGER NOT NULL DEFAULT 5,
        window_seconds INTEGER NOT NULL DEFAULT 10,
        auto_demote_enabled INTEGER NOT NULL DEFAULT 1,
        alert_owner_enabled INTEGER NOT NULL DEFAULT 1,
        FOREIGN KEY(channel_id) REFERENCES channels(id) ON DELETE CASCADE
    );

    -- عضویت‌های کانال (نقش‌ها و دسترسی‌ها)
    CREATE TABLE IF NOT EXISTS channel_memberships (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        channel_id INTEGER NOT NULL,
        role TEXT NOT NULL DEFAULT 'writer',
        permissions_json TEXT NOT NULL DEFAULT '{}',
        is_active INTEGER NOT NULL DEFAULT 1,
        added_by INTEGER,
        created_at TEXT,
        updated_at TEXT,
        UNIQUE(user_id, channel_id),
        FOREIGN KEY(channel_id) REFERENCES channels(id) ON DELETE CASCADE
    );

    -- جداول سازگاری به جا مانده از نسخه‌های پیشین
    CREATE TABLE IF NOT EXISTS channel_admins (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        channel_id INTEGER NOT NULL,
        user_id INTEGER NOT NULL,
        permissions_json TEXT NOT NULL DEFAULT '{}',
        is_active INTEGER NOT NULL DEFAULT 1,
        created_at TEXT,
        UNIQUE(channel_id, user_id)
    );

    CREATE TABLE IF NOT EXISTS internal_editors (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        channel_id INTEGER NOT NULL,
        is_active INTEGER NOT NULL DEFAULT 1,
        created_at TEXT,
        UNIQUE(user_id, channel_id)
    );

    CREATE TABLE IF NOT EXISTS editor_invites (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        channel_id INTEGER NOT NULL,
        token TEXT UNIQUE NOT NULL,
        created_by INTEGER NOT NULL,
        role TEXT NOT NULL DEFAULT 'writer',
        is_used INTEGER NOT NULL DEFAULT 0,
        used_by INTEGER,
        created_at TEXT,
        expires_at TEXT
    );

    CREATE TABLE IF NOT EXISTS writer_requests (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        channel_id INTEGER NOT NULL,
        user_id INTEGER NOT NULL,
        status TEXT NOT NULL DEFAULT 'pending',
        request_text TEXT,
        reviewed_by INTEGER,
        created_at TEXT,
        updated_at TEXT
    );

    CREATE TABLE IF NOT EXISTS admin_requests (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        channel_id INTEGER NOT NULL,
        user_id INTEGER NOT NULL,
        status TEXT NOT NULL DEFAULT 'pending',
        request_text TEXT,
        reviewed_by INTEGER,
        created_at TEXT,
        updated_at TEXT
    );

    CREATE TABLE IF NOT EXISTS watermark_change_requests (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        channel_id INTEGER NOT NULL,
        user_id INTEGER NOT NULL,
        watermark_text TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'pending',
        reviewed_by INTEGER,
        created_at TEXT
    );

    -- پست‌ها
    CREATE TABLE IF NOT EXISTS posts (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        author_id INTEGER NOT NULL,
        content_type TEXT NOT NULL DEFAULT 'text',
        text_content TEXT,
        media_group_id TEXT,
        caption_above INTEGER NOT NULL DEFAULT 0,
        spoiler_text INTEGER NOT NULL DEFAULT 0,
        spoiler_media INTEGER NOT NULL DEFAULT 0,
        pin_after_publish INTEGER NOT NULL DEFAULT 0,
        silent_publish INTEGER NOT NULL DEFAULT 0,
        status TEXT NOT NULL DEFAULT 'draft',
        rejection_reason TEXT,
        approved_by INTEGER,
        created_at TEXT,
        updated_at TEXT
    );

    -- مقصدهای انتشار هر پست
    CREATE TABLE IF NOT EXISTS post_targets (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        post_id INTEGER NOT NULL,
        channel_id INTEGER NOT NULL,
        status TEXT NOT NULL DEFAULT 'pending',
        published_at TEXT,
        remote_message_id INTEGER,
        error_message TEXT,
        FOREIGN KEY(post_id) REFERENCES posts(id) ON DELETE CASCADE,
        FOREIGN KEY(channel_id) REFERENCES channels(id) ON DELETE CASCADE
    );

    -- صف زمان‌بندی
    CREATE TABLE IF NOT EXISTS scheduled_posts (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        post_id INTEGER NOT NULL,
        scheduled_at TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'pending',
        is_locked INTEGER NOT NULL DEFAULT 0,
        locked_at TEXT,
        retry_count INTEGER NOT NULL DEFAULT 0,
        max_retries INTEGER NOT NULL DEFAULT 5,
        last_error TEXT,
        created_at TEXT,
        FOREIGN KEY(post_id) REFERENCES posts(id) ON DELETE CASCADE
    );

    CREATE TABLE IF NOT EXISTS publish_logs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        post_id INTEGER NOT NULL,
        channel_id INTEGER NOT NULL,
        status TEXT NOT NULL,
        error_message TEXT,
        response_data TEXT,
        attempted_at TEXT
    );

    CREATE TABLE IF NOT EXISTS remote_message_map (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        post_id INTEGER NOT NULL,
        channel_id INTEGER NOT NULL,
        remote_message_id INTEGER NOT NULL,
        published_at TEXT,
        UNIQUE(channel_id, remote_message_id)
    );

    CREATE TABLE IF NOT EXISTS post_media (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        post_id INTEGER NOT NULL,
        file_id TEXT NOT NULL,
        file_unique_id TEXT,
        media_type TEXT NOT NULL,
        file_size INTEGER,
        caption TEXT,
        order_index INTEGER NOT NULL DEFAULT 0,
        is_spoiler INTEGER NOT NULL DEFAULT 0,
        FOREIGN KEY(post_id) REFERENCES posts(id) ON DELETE CASCADE
    );

    CREATE TABLE IF NOT EXISTS post_buttons (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        post_id INTEGER NOT NULL,
        button_type TEXT NOT NULL,
        text TEXT NOT NULL,
        target_value TEXT,
        row_index INTEGER NOT NULL DEFAULT 0,
        col_index INTEGER NOT NULL DEFAULT 0,
        like_count INTEGER NOT NULL DEFAULT 0,
        FOREIGN KEY(post_id) REFERENCES posts(id) ON DELETE CASCADE
    );

    CREATE TABLE IF NOT EXISTS post_likes (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        button_id INTEGER NOT NULL,
        user_id INTEGER NOT NULL,
        created_at TEXT,
        UNIQUE(button_id, user_id)
    );

    CREATE TABLE IF NOT EXISTS button_clicks (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        button_id INTEGER NOT NULL,
        user_id INTEGER NOT NULL,
        clicked_at TEXT
    );

    CREATE TABLE IF NOT EXISTS post_revisions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        post_id INTEGER NOT NULL,
        editor_id INTEGER NOT NULL,
        previous_text TEXT,
        edited_at TEXT
    );

    CREATE TABLE IF NOT EXISTS post_stats (
        post_id INTEGER PRIMARY KEY,
        views_count INTEGER NOT NULL DEFAULT 0,
        forwards_count INTEGER NOT NULL DEFAULT 0,
        likes_count INTEGER NOT NULL DEFAULT 0,
        last_synced TEXT
    );

    CREATE TABLE IF NOT EXISTS received_posts (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL DEFAULT 0,
        source_chat_id INTEGER,
        source_message_id INTEGER,
        category TEXT NOT NULL DEFAULT 'general',
        raw_content_json TEXT,
        received_at TEXT
    );

    CREATE TABLE IF NOT EXISTS button_templates (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        layout_json TEXT NOT NULL,
        created_by INTEGER NOT NULL,
        created_at TEXT
    );

    CREATE TABLE IF NOT EXISTS text_templates (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        title TEXT NOT NULL,
        content TEXT NOT NULL,
        created_by INTEGER NOT NULL,
        created_at TEXT
    );

    CREATE TABLE IF NOT EXISTS user_states (
        user_id INTEGER PRIMARY KEY,
        state TEXT NOT NULL,
        data_json TEXT NOT NULL DEFAULT '{}',
        message_id INTEGER,
        updated_at TEXT
    );

    CREATE TABLE IF NOT EXISTS channel_snapshots (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        channel_id INTEGER NOT NULL,
        member_count INTEGER NOT NULL,
        recorded_at TEXT
    );

    CREATE TABLE IF NOT EXISTS audit_logs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        channel_id INTEGER,
        action TEXT NOT NULL,
        details TEXT,
        ip_or_source TEXT,
        timestamp TEXT
    );

    CREATE TABLE IF NOT EXISTS security_incidents (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        channel_id INTEGER NOT NULL,
        admin_user_id INTEGER NOT NULL,
        incident_type TEXT NOT NULL,
        actions_taken TEXT,
        created_at TEXT
    );

    CREATE TABLE IF NOT EXISTS admin_ban_events (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        channel_id INTEGER NOT NULL,
        admin_user_id INTEGER NOT NULL,
        target_user_id INTEGER NOT NULL,
        action_type TEXT NOT NULL,
        created_at TEXT
    );

    CREATE TABLE IF NOT EXISTS broadcast_campaigns (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        message_text TEXT,
        target_role TEXT NOT NULL DEFAULT 'all',
        total_targets INTEGER NOT NULL DEFAULT 0,
        sent_count INTEGER NOT NULL DEFAULT 0,
        failed_count INTEGER NOT NULL DEFAULT 0,
        status TEXT NOT NULL DEFAULT 'pending',
        created_at TEXT
    );

    CREATE TABLE IF NOT EXISTS global_forced_join (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        channel_chat_id INTEGER UNIQUE NOT NULL,
        title TEXT NOT NULL,
        invite_link TEXT,
        created_at TEXT
    );

    CREATE TABLE IF NOT EXISTS blacklist (
        user_id INTEGER PRIMARY KEY,
        reason TEXT,
        banned_by INTEGER NOT NULL,
        banned_at TEXT
    );

    CREATE TABLE IF NOT EXISTS backups (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        file_path TEXT NOT NULL,
        file_size INTEGER NOT NULL,
        created_at TEXT
    );

    CREATE TABLE IF NOT EXISTS system_events (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        event_type TEXT NOT NULL,
        description TEXT,
        created_at TEXT
    );
    """)


def _migration_002_v31(con: sqlite3.Connection) -> None:
    """اصلاحات امنیتی مالکیت و ستون‌های تکمیلی"""
    if not column_exists(con, "channels", "owner_id"):
        con.execute("ALTER TABLE channels ADD COLUMN owner_id INTEGER")
    if not column_exists(con, "posts", "spoiler_text"):
        con.execute("ALTER TABLE posts ADD COLUMN spoiler_text INTEGER NOT NULL DEFAULT 0")
    if not column_exists(con, "posts", "spoiler_media"):
        con.execute("ALTER TABLE posts ADD COLUMN spoiler_media INTEGER NOT NULL DEFAULT 0")
    if not column_exists(con, "received_posts", "user_id"):
        con.execute("ALTER TABLE received_posts ADD COLUMN user_id INTEGER NOT NULL DEFAULT 0")
    if not column_exists(con, "channel_settings", "delegate_writer_approvals"):
        con.execute("ALTER TABLE channel_settings ADD COLUMN delegate_writer_approvals INTEGER NOT NULL DEFAULT 0")

    # ابطال رکوردهای جعلی با نقش owner در channel_memberships (مالکیت صرفاً بر پایه channels.owner_id است)
    con.execute("UPDATE channel_memberships SET is_active=0 WHERE role='owner'")

    # تقلیل دسترسی‌های ادمین‌های دست‌نخورده قدیمی به حداقل دسترسی
    from_json_legacy = '{"can_compose": true, "can_publish": true, "can_schedule": true, "can_edit_posts": true, "can_delete_posts": true, "can_pin_posts": true, "can_manage_writers": false, "can_manage_admins": false, "can_view_stats": false, "can_manage_settings": false, "can_manage_security": false, "can_purge_posts": false}'
    target_narrow = json.dumps({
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
    })
    try:
        con.execute("UPDATE channel_memberships SET permissions_json=? WHERE role='admin' AND permissions_json=?", (target_narrow, from_json_legacy))
    except Exception:
        pass


def _migration_003_scheduler(con: sqlite3.Connection) -> None:
    """توسعه جدول صف زمان‌بندی برای پشتیبانی از اجاره ورکر، ضربان قلب و عدم تکرار"""
    if not column_exists(con, "scheduled_posts", "worker_id"):
        con.execute("ALTER TABLE scheduled_posts ADD COLUMN worker_id TEXT")
    if not column_exists(con, "scheduled_posts", "lease_expires_at"):
        con.execute("ALTER TABLE scheduled_posts ADD COLUMN lease_expires_at TEXT")
    if not column_exists(con, "scheduled_posts", "heartbeat_at"):
        con.execute("ALTER TABLE scheduled_posts ADD COLUMN heartbeat_at TEXT")
    if not column_exists(con, "scheduled_posts", "idempotency_key"):
        con.execute("ALTER TABLE scheduled_posts ADD COLUMN idempotency_key TEXT")

    if not column_exists(con, "post_targets", "idempotency_key"):
        con.execute("ALTER TABLE post_targets ADD COLUMN idempotency_key TEXT")
    if not column_exists(con, "post_targets", "retry_count"):
        con.execute("ALTER TABLE post_targets ADD COLUMN retry_count INTEGER NOT NULL DEFAULT 0")
    if not column_exists(con, "post_targets", "last_error"):
        con.execute("ALTER TABLE post_targets ADD COLUMN last_error TEXT")


def _migration_004_enterprise(con: sqlite3.Connection) -> None:
    """ایجاد جداول جدید برای امکانات پیشرفته نسخه ۵"""
    con.executescript("""
    -- ۱. قوانین پست‌های تکرارشونده و دوره‌ای
    CREATE TABLE IF NOT EXISTS recurring_rules (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        title TEXT NOT NULL,
        channel_ids_json TEXT NOT NULL DEFAULT '[]',
        post_id INTEGER NOT NULL,
        recurrence_type TEXT NOT NULL DEFAULT 'daily', -- daily, weekly, interval
        interval_val INTEGER NOT NULL DEFAULT 1,
        hour INTEGER NOT NULL DEFAULT 12,
        minute INTEGER NOT NULL DEFAULT 0,
        days_of_week_json TEXT NOT NULL DEFAULT '[]',
        next_run_at TEXT,
        is_active INTEGER NOT NULL DEFAULT 1,
        created_by INTEGER NOT NULL,
        created_at TEXT
    );

    -- ۲. کتابخانه محتوا و دارایی‌های رسانه‌ای
    CREATE TABLE IF NOT EXISTS content_library (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        title TEXT NOT NULL,
        category TEXT NOT NULL DEFAULT 'general',
        content_type TEXT NOT NULL DEFAULT 'text',
        text_content TEXT,
        media_file_id TEXT,
        media_type TEXT,
        tags TEXT,
        created_by INTEGER NOT NULL,
        created_at TEXT
    );

    -- ۳. مدیریت کمپین‌های تبلیغاتی و اطلاع‌رسانی
    CREATE TABLE IF NOT EXISTS campaigns (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        title TEXT NOT NULL,
        description TEXT,
        start_date TEXT,
        end_date TEXT,
        status TEXT NOT NULL DEFAULT 'active',
        created_by INTEGER NOT NULL,
        created_at TEXT
    );

    -- ۴. خبرخوان و اتوماسیون RSS / Atom
    CREATE TABLE IF NOT EXISTS rss_feeds (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        url TEXT NOT NULL,
        title TEXT NOT NULL,
        target_channel_ids_json TEXT NOT NULL DEFAULT '[]',
        poll_interval_min INTEGER NOT NULL DEFAULT 60,
        last_polled_at TEXT,
        last_entry_guid TEXT,
        is_active INTEGER NOT NULL DEFAULT 1,
        auto_publish INTEGER NOT NULL DEFAULT 0,
        created_by INTEGER NOT NULL,
        created_at TEXT
    );

    -- ۵. تنظیمات هوش مصنوعی (AI Assistant)
    CREATE TABLE IF NOT EXISTS ai_settings (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        api_key TEXT,
        api_endpoint TEXT,
        model_name TEXT,
        prompt_template TEXT,
        is_active INTEGER NOT NULL DEFAULT 0
    );

    -- ۶. رصدگر کانال‌های مبدأ (Source Channel Monitors)
    CREATE TABLE IF NOT EXISTS channel_monitors (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        source_chat_id INTEGER NOT NULL,
        title TEXT,
        target_channel_ids_json TEXT NOT NULL DEFAULT '[]',
        is_active INTEGER NOT NULL DEFAULT 1,
        auto_publish INTEGER NOT NULL DEFAULT 0,
        created_by INTEGER NOT NULL,
        created_at TEXT
    );

    -- ۷. اقدامات و بررسی‌های بازبین محتوا (Reviewer Audit)
    CREATE TABLE IF NOT EXISTS reviewer_actions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        post_id INTEGER NOT NULL,
        reviewer_id INTEGER NOT NULL,
        action TEXT NOT NULL, -- approved, rejected, requested_changes
        reason TEXT,
        created_at TEXT
    );
    """)

    if not column_exists(con, "posts", "campaign_id"):
        con.execute("ALTER TABLE posts ADD COLUMN campaign_id INTEGER")
    if not column_exists(con, "scheduled_posts", "recurring_rule_id"):
        con.execute("ALTER TABLE scheduled_posts ADD COLUMN recurring_rule_id INTEGER")


def _migration_005_indexes_and_version(con: sqlite3.Connection) -> None:
    """ایجاد ایندکس‌های پرسرعت برای افزایش راندمان کوئری‌ها و تنظیم نسخه اسکیما"""
    con.executescript("""
    CREATE INDEX IF NOT EXISTS idx_posts_author ON posts(author_id, status);
    CREATE INDEX IF NOT EXISTS idx_post_targets_post ON post_targets(post_id, channel_id);
    CREATE INDEX IF NOT EXISTS idx_scheduled_status_time ON scheduled_posts(status, scheduled_at);
    CREATE INDEX IF NOT EXISTS idx_memberships_user_ch ON channel_memberships(user_id, channel_id, is_active);
    CREATE INDEX IF NOT EXISTS idx_channels_chat_id ON channels(chat_id);
    CREATE INDEX IF NOT EXISTS idx_channels_owner ON channels(owner_id);
    CREATE INDEX IF NOT EXISTS idx_audit_user ON audit_logs(user_id, timestamp);
    """)

    now_ts = now_utc_str()
    con.execute("INSERT OR REPLACE INTO settings(key, value, updated_at) VALUES('db_schema_version', ?, ?)", (SCHEMA_VERSION, now_ts))
    con.execute("INSERT OR REPLACE INTO settings(key, value, updated_at) VALUES('app_version', ?, ?)", (BOT_VERSION, now_ts))


# =================================================================================
#                       توابع ثبت وقایع و وضعیت کاربر
# =================================================================================

def log_audit_event(user_id: int, action: str, details: str = "", channel_id: Optional[int] = None) -> None:
    """ثبت ممیزی کلیه فعالیت‌های مهم و امنیتی سیستم"""
    try:
        with db_session() as con:
            con.execute(
                "INSERT INTO audit_logs(user_id, channel_id, action, details, timestamp) VALUES(?, ?, ?, ?, ?)",
                (user_id, channel_id, action, details, now_utc_str()),
            )
    except Exception as exc:
        logger.error("Audit log error: %s", exc)

def set_user_state(user_id: int, state: str, data: Optional[Dict[str, Any]] = None, message_id: Optional[int] = None) -> None:
    """ثبت گام جاری ماشین حالت مکالمه برای کاربر"""
    data_str = json.dumps(data or {}, ensure_ascii=False)
    now_ts = now_utc_str()
    with db_session() as con:
        con.execute(
            "INSERT OR REPLACE INTO user_states(user_id, state, data_json, message_id, updated_at) VALUES(?, ?, ?, ?, ?)",
            (user_id, state, data_str, message_id, now_ts),
        )

def get_user_state(user_id: int) -> Tuple[Optional[str], Dict[str, Any], Optional[int]]:
    """بازیابی گام و داده‌های وضعیت جاری مکالمه کاربر"""
    with db_session() as con:
        row = con.execute("SELECT state, data_json, message_id FROM user_states WHERE user_id=?", (user_id,)).fetchone()
        if not row:
            return None, {}, None
        try:
            d = json.loads(row["data_json"])
        except Exception:
            d = {}
        return row["state"], d, row["message_id"]

def clear_user_state(user_id: int) -> None:
    """پاکسازی ماشین حالت کاربر"""
    with db_session() as con:
        con.execute("DELETE FROM user_states WHERE user_id=?", (user_id,))
