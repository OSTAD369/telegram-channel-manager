# -*- coding: utf-8 -*-
"""
Part 07: Editorial Calendar (Jalali), Recurring Posts & Automation Engine.
"""

# =================================================================================
#                       تقویم محتوایی شمسی (Editorial Calendar)
# =================================================================================

def build_jalali_calendar_keyboard(year: int, month: int, user_id: int) -> InlineKeyboardMarkup:
    """
    تولید شبکه تعاملی ماهانه تقویم محتوایی به تاریخ خورشیدی (جلالی).
    نمایش وضعیت انتشار روزانه با نشانگرهای بصری (سبز: منتشرشده، ساعت: زمان‌بندی‌شده).
    """
    # تصحیح محدوده ماه
    if month < 1:
        month = 12
        year -= 1
    elif month > 12:
        month = 1
        year += 1

    days_in_m = jalali_days_in_month(year, month)
    m_name = jalali_month_name(month)

    # دریافت تعداد پست‌های این ماه برای کاربر
    user_cids = get_user_channel_ids(user_id)
    post_counts_by_day: Dict[int, Dict[str, int]] = {}

    with db_session() as con:
        # جستجوی پست‌های زمان‌بندی‌شده
        cur = con.execute("SELECT s.scheduled_at, s.status, p.author_id FROM scheduled_posts s JOIN posts p ON p.id=s.post_id")
        for r in cur.fetchall():
            s_at = r["scheduled_at"]
            if not s_at:
                continue
            try:
                dt = datetime.datetime.strptime(s_at, "%Y-%m-%d %H:%M:%S")
                loc_dt = utc_to_local_dt(dt)
                jy, jm, jd = gregorian_to_jalali(loc_dt.year, loc_dt.month, loc_dt.day)
                if jy == year and jm == month:
                    post_counts_by_day.setdefault(jd, {"scheduled": 0, "published": 0})
                    if r["status"] == "pending":
                        post_counts_by_day[jd]["scheduled"] += 1
            except Exception:
                pass

        # جستجوی پست‌های منتشرشده در لاگ‌ها
        cur_pub = con.execute("SELECT published_at FROM remote_message_map")
        for r in cur_pub.fetchall():
            p_at = r["published_at"]
            if not p_at:
                continue
            try:
                dt = datetime.datetime.strptime(p_at, "%Y-%m-%d %H:%M:%S")
                loc_dt = utc_to_local_dt(dt)
                jy, jm, jd = gregorian_to_jalali(loc_dt.year, loc_dt.month, loc_dt.day)
                if jy == year and jm == month:
                    post_counts_by_day.setdefault(jd, {"scheduled": 0, "published": 0})
                    post_counts_by_day[jd]["published"] += 1
            except Exception:
                pass

    # روز شروع هفته (در تقویم شمسی روز اول شنبه است)
    gy, gm, gd = jalali_to_gregorian(year, month, 1)
    g_weekday = datetime.date(gy, gm, gd).weekday()  # Monday=0 ... Sunday=6
    # تبدیل به شنبه=0 ... جمعه=6
    j_start_weekday = (g_weekday + 2) % 7

    kb: List[List[InlineKeyboardButton]] = []

    # سربرگ نام ماه و دکمه‌های ناوبری قبلی/بعدی
    prev_m = 12 if month == 1 else month - 1
    prev_y = year - 1 if month == 1 else year
    next_m = 1 if month == 12 else month + 1
    next_y = year + 1 if month == 12 else year

    kb.append([
        btn("◀️ ماه قبل", f"cal:month:{prev_y}:{prev_m}"),
        btn(f"📅 {m_name} {to_persian_numbers(year)}", "cal:menu"),
        btn("ماه بعد ▶️", f"cal:month:{next_y}:{next_m}"),
    ])

    # ردیف نام روزهای هفته
    week_headers = ["ش", "ی", "د", "س", "چ", "پ", "ج"]
    kb.append([btn(h, "cal:menu") for h in week_headers])

    # ساخت شبکه‌های روزها
    row: List[InlineKeyboardButton] = []
    # سلول‌های خالی قبل از روز اول
    for _ in range(j_start_weekday):
        row.append(btn(" ", "cal:menu"))

    for d in range(1, days_in_m + 1):
        info = post_counts_by_day.get(d)
        label = to_persian_numbers(d)
        if info:
            if info.get("scheduled", 0) > 0:
                label += "🕒"
            elif info.get("published", 0) > 0:
                label += "🟢"

        row.append(btn(label, f"cal:day:{year}:{month}:{d}"))
        if len(row) == 7:
            kb.append(row)
            row = []

    if row:
        while len(row) < 7:
            row.append(btn(" ", "cal:menu"))
        kb.append(row)

    kb.append(back_to_home_button())
    return InlineKeyboardMarkup(kb)

def get_calendar_day_summary(year: int, month: int, day: int, user_id: int) -> Tuple[str, InlineKeyboardMarkup]:
    """تهیه گزارش و دکمه‌های پست‌های یک روز خاص تقویم خورشیدی"""
    m_name = jalali_month_name(month)
    text = (
        f"📅 <b>تقویم محتوایی روز: {to_persian_numbers(day)} {m_name} {to_persian_numbers(year)}</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
    )

    items: List[Dict[str, Any]] = []
    with db_session() as con:
        cur = con.execute("""
            SELECT s.id as sched_id, s.scheduled_at, s.status, p.id as post_id, p.text_content, p.content_type
            FROM scheduled_posts s
            JOIN posts p ON p.id = s.post_id
            ORDER BY s.scheduled_at ASC
        """)
        for r in cur.fetchall():
            s_at = r["scheduled_at"]
            if not s_at:
                continue
            try:
                dt = datetime.datetime.strptime(s_at, "%Y-%m-%d %H:%M:%S")
                loc_dt = utc_to_local_dt(dt)
                jy, jm, jd = gregorian_to_jalali(loc_dt.year, loc_dt.month, loc_dt.day)
                if jy == year and jm == month and jd == day:
                    items.append({
                        "post_id": r["post_id"],
                        "time": loc_dt.strftime("%H:%M"),
                        "status": r["status"],
                        "preview": (r["text_content"] or "بدون متن")[:35],
                    })
            except Exception:
                pass

    kb = []
    if not items:
        text += "▫️ در این روز هیچ پست زمان‌بندی‌شده‌ای ثبت نشده است.\n"
    else:
        text += f"تعداد پست‌های ثبت‌شده: {to_persian_numbers(len(items))}\n\n"
        for idx, it in enumerate(items, 1):
            st_badge = "🕒 در صف" if it["status"] == "pending" else ("🟢 منتشر شده" if it["status"] == "published" else "⚠️ وضعیت نامشخص")
            text += f"{to_persian_numbers(idx)}. ساعت {to_persian_numbers(it['time'])} [{st_badge}]\n"
            text += f"   متن: {it['preview']}...\n"
            kb.append([btn(f"🔍 مشاهده پست #{it['post_id']}", f"sch:view:{it['post_id']}")])

    kb.append([btn("🔙 بازگشت به تقویم ماه", f"cal:month:{year}:{month}")])
    kb.append(back_to_home_button())
    return text, InlineKeyboardMarkup(kb)

# =================================================================================
#                       موتور پست‌های تکرارشونده و دوره‌ای (Recurring Posts)
# =================================================================================

def compute_next_run(recurrence_type: str, interval_val: int, hour: int, minute: int, days_of_week: List[int], from_dt: Optional[datetime.datetime] = None) -> datetime.datetime:
    """محاسبه دقیق زمان اجرای بعدی بر اساس نوع تناوب، ساعت و روزهای هفته"""
    base = from_dt or now_utc()
    loc_base = utc_to_local_dt(base)

    if recurrence_type == "daily":
        # اجرای روزانه در ساعت و دقیقه مشخص
        target = loc_base.replace(hour=hour, minute=minute, second=0, microsecond=0)
        if target <= loc_base:
            target += datetime.timedelta(days=interval_val or 1)
        return local_to_utc_dt(target)

    elif recurrence_type == "interval":
        # اجرای با فاصله ساعتی مشخص (مثلاً هر ۴ ساعت یک بار)
        step_hours = max(1, interval_val)
        target = loc_base + datetime.timedelta(hours=step_hours)
        return local_to_utc_dt(target)

    elif recurrence_type == "weekly":
        # هفتگی در روزهای انتخابی (۰=شنبه تا ۶=جمعه)
        target = loc_base.replace(hour=hour, minute=minute, second=0, microsecond=0)
        gy, gm, gd = target.year, target.month, target.day
        g_w = datetime.date(gy, gm, gd).weekday()
        current_j_weekday = (g_w + 2) % 7

        if not days_of_week:
            days_of_week = [0]  # پیش‌فرض شنبه‌ها

        sorted_days = sorted(days_of_week)
        # یافتن نزدیک‌ترین روز
        found_day = None
        for d in sorted_days:
            if d > current_j_weekday or (d == current_j_weekday and target > loc_base):
                found_day = d
                break
        if found_day is not None:
            days_diff = found_day - current_j_weekday
        else:
            days_diff = 7 - current_j_weekday + sorted_days[0]

        target += datetime.timedelta(days=days_diff)
        return local_to_utc_dt(target)

    return base + datetime.timedelta(days=1)

def create_recurring_rule(title: str, channel_ids: List[int], post_id: int, recurrence_type: str, interval_val: int, hour: int, minute: int, days_of_week: List[int], user_id: int) -> int:
    """ایجاد قاعده تناوب جدید و زمان‌بندی نخستین نوبت اجرای آن"""
    now_ts = now_utc_str()
    next_dt = compute_next_run(recurrence_type, interval_val, hour, minute, days_of_week)
    next_ts = next_dt.strftime("%Y-%m-%d %H:%M:%S")

    with db_session() as con:
        cur = con.execute("""
            INSERT INTO recurring_rules(title, channel_ids_json, post_id, recurrence_type, interval_val, hour, minute, days_of_week_json, next_run_at, is_active, created_by, created_at)
            VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?)
        """, (title, json.dumps(channel_ids), post_id, recurrence_type, interval_val, hour, minute, json.dumps(days_of_week), next_ts, user_id, now_ts))
        rule_id = cur.lastrowid

        # ایجاد ردیف زمان‌بندی نخست در جدول scheduled_posts
        con.execute("""
            INSERT INTO scheduled_posts(post_id, scheduled_at, status, recurring_rule_id, created_at)
            VALUES(?, ?, 'pending', ?, ?)
        """, (post_id, next_ts, rule_id, now_ts))

        return rule_id

def list_recurring_rules(user_id: int) -> List[sqlite3.Row]:
    """دریافت لیست تمام قوانین تناوب فعال"""
    with db_session() as con:
        if is_owner(user_id):
            return con.execute("SELECT * FROM recurring_rules ORDER BY id DESC").fetchall()
        return con.execute("SELECT * FROM recurring_rules WHERE created_by=? ORDER BY id DESC", (user_id,)).fetchall()

def toggle_recurring_rule(rule_id: int, user_id: int) -> bool:
    """فعال/غیرفعال‌سازی موقت قانون تناوب"""
    with db_session() as con:
        r = con.execute("SELECT is_active, created_by FROM recurring_rules WHERE id=?", (rule_id,)).fetchone()
        if not r or (not is_owner(user_id) and r["created_by"] != user_id):
            return False
        new_st = 0 if r["is_active"] else 1
        con.execute("UPDATE recurring_rules SET is_active=? WHERE id=?", (new_st, rule_id))
        return True

def delete_recurring_rule(rule_id: int, user_id: int) -> bool:
    """حذف قانون تناوب"""
    with db_session() as con:
        r = con.execute("SELECT created_by FROM recurring_rules WHERE id=?", (rule_id,)).fetchone()
        if not r or (not is_owner(user_id) and r["created_by"] != user_id):
            return False
        con.execute("DELETE FROM recurring_rules WHERE id=?", (rule_id,))
        con.execute("DELETE FROM scheduled_posts WHERE recurring_rule_id=? AND status='pending'", (rule_id,))
        return True

def handle_recurring_after_publish(con: sqlite3.Connection, post_id: int, rule_id: Optional[int]) -> None:
    """تولید و ثبت خودکار نوبت بعدی زمان‌بندی پس از انتشار موفقیت‌آمیز پست تناوبی"""
    if not rule_id:
        return
    rule = con.execute("SELECT * FROM recurring_rules WHERE id=? AND is_active=1", (rule_id,)).fetchone()
    if not rule:
        return

    try:
        days = json.loads(rule["days_of_week_json"] or "[]")
    except Exception:
        days = []

    next_dt = compute_next_run(
        rule["recurrence_type"],
        rule["interval_val"],
        rule["hour"],
        rule["minute"],
        days,
        from_dt=now_utc()
    )
    next_ts = next_dt.strftime("%Y-%m-%d %H:%M:%S")
    now_ts = now_utc_str()

    con.execute("UPDATE recurring_rules SET next_run_at=? WHERE id=?", (next_ts, rule_id))
    con.execute("""
        INSERT INTO scheduled_posts(post_id, scheduled_at, status, recurring_rule_id, created_at)
        VALUES(?, ?, 'pending', ?, ?)
    """, (post_id, next_ts, rule_id, now_ts))
    logger.info("Spawned next recurring post job for rule #%d at %s", rule_id, next_ts)
