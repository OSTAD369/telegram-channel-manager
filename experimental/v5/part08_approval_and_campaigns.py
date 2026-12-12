# -*- coding: utf-8 -*-
"""
Part 08: Multi-Stage Approval Workflow, Campaigns Hub & Performance Analytics.
"""

# =================================================================================
#                       گردش کار تأیید محتوا و بازبینی (Approval Flow)
# =================================================================================

def submit_post_for_approval(post_id: int, user_id: int) -> bool:
    """ارسال پست پیش‌نویس توسط نویسنده به صف بررسی و تأیید مدیران/بازبین‌ها"""
    now_ts = now_utc_str()
    with db_session() as con:
        p = con.execute("SELECT status, author_id FROM posts WHERE id=?", (post_id,)).fetchone()
        if not p or int(p["author_id"]) != user_id:
            return False
        con.execute("UPDATE posts SET status='pending_approval', updated_at=? WHERE id=?", (now_ts, post_id))
        return True

def get_pending_approvals(user_id: int) -> List[sqlite3.Row]:
    """دریافت لیست پست‌های منتظر تأیید که کاربر بر آنها نظارت دارد"""
    with db_session() as con:
        if is_owner(user_id):
            return con.execute("""
                SELECT p.*, u.username as author_username, u.first_name as author_name
                FROM posts p
                LEFT JOIN bot_users u ON u.user_id = p.author_id
                WHERE p.status = 'pending_approval'
                ORDER BY p.id DESC
            """).fetchall()

        user_cids = get_user_channel_ids(user_id)
        if not user_cids:
            return []
        placeholders = ",".join("?" for _ in user_cids)
        query = f"""
            SELECT DISTINCT p.*, u.username as author_username, u.first_name as author_name
            FROM posts p
            JOIN post_targets pt ON pt.post_id = p.id
            LEFT JOIN bot_users u ON u.user_id = p.author_id
            WHERE p.status = 'pending_approval' AND pt.channel_id IN ({placeholders})
            ORDER BY p.id DESC
        """
        return con.execute(query, user_cids).fetchall()

def approve_post(post_id: int, reviewer_id: int) -> bool:
    """تأیید نهایی پست توسط بازبین یا مالک و تغییر وضعیت به تأییدشده"""
    now_ts = now_utc_str()
    with db_session() as con:
        cur = con.execute("""
            UPDATE posts
            SET status='approved', approved_by=?, updated_at=?
            WHERE id=? AND status='pending_approval'
        """, (reviewer_id, now_ts, post_id))
        if cur.rowcount > 0:
            con.execute("""
                INSERT INTO reviewer_actions(post_id, reviewer_id, action, reason, created_at)
                VALUES(?, ?, 'approved', '', ?)
            """, (post_id, reviewer_id, now_ts))
            return True
        return False

def reject_post(post_id: int, reviewer_id: int, reason: str = "") -> bool:
    """رد پست توسط بازبین با ذکر علت و بازگردانی به نویسنده"""
    now_ts = now_utc_str()
    with db_session() as con:
        cur = con.execute("""
            UPDATE posts
            SET status='rejected', rejection_reason=?, updated_at=?
            WHERE id=? AND status='pending_approval'
        """, (reason, now_ts, post_id))
        if cur.rowcount > 0:
            con.execute("""
                INSERT INTO reviewer_actions(post_id, reviewer_id, action, reason, created_at)
                VALUES(?, ?, 'rejected', ?, ?)
            """, (post_id, reviewer_id, reason, now_ts))
            return True
        return False

# =================================================================================
#                       مدیریت کمپین‌های تبلیغاتی و پروژه‌ها (Campaigns)
# =================================================================================

def create_campaign(title: str, description: str, start_date: str, end_date: str, user_id: int) -> int:
    """ایجاد کمپین تبلیغاتی یا مناسبتی جدید"""
    now_ts = now_utc_str()
    with db_session() as con:
        cur = con.execute("""
            INSERT INTO campaigns(title, description, start_date, end_date, status, created_by, created_at)
            VALUES(?, ?, ?, ?, 'active', ?, ?)
        """, (title, description, start_date, end_date, user_id, now_ts))
        return cur.lastrowid

def list_campaigns(user_id: int) -> List[sqlite3.Row]:
    """دریافت فهرست تمام کمپین‌ها"""
    with db_session() as con:
        if is_owner(user_id):
            return con.execute("SELECT * FROM campaigns ORDER BY id DESC").fetchall()
        return con.execute("SELECT * FROM campaigns WHERE created_by=? ORDER BY id DESC", (user_id,)).fetchall()

def get_campaign_stats(campaign_id: int) -> Dict[str, Any]:
    """تحلیل و تجمیع آماری کلیه پست‌های وابسته به یک کمپین مشخص"""
    with db_session() as con:
        c_row = con.execute("SELECT * FROM campaigns WHERE id=?", (campaign_id,)).fetchone()
        if not c_row:
            return {"ok": False}

        post_rows = con.execute("SELECT id, status FROM posts WHERE campaign_id=?", (campaign_id,)).fetchall()
        total_posts = len(post_rows)
        published_posts = sum(1 for p in post_rows if p["status"] == "published")

        p_ids = [p["id"] for p in post_rows]
        total_clicks = 0
        total_likes = 0
        if p_ids:
            ph = ",".join("?" for _ in p_ids)
            b_stats = con.execute(f"""
                SELECT SUM(like_count) as total_likes,
                       (SELECT COUNT(*) FROM button_clicks WHERE button_id IN (SELECT id FROM post_buttons WHERE post_id IN ({ph}))) as total_clicks
                FROM post_buttons WHERE post_id IN ({ph})
            """, p_ids + p_ids).fetchone()
            if b_stats:
                total_likes = b_stats["total_likes"] or 0
                total_clicks = b_stats["total_clicks"] or 0

        return {
            "ok": True,
            "title": c_row["title"],
            "description": c_row["description"],
            "status": c_row["status"],
            "start_date": c_row["start_date"],
            "end_date": c_row["end_date"],
            "total_posts": total_posts,
            "published_posts": published_posts,
            "total_clicks": total_clicks,
            "total_likes": total_likes,
        }

def attach_post_to_campaign(post_id: int, campaign_id: int) -> bool:
    """متصل کردن یک پست به یک کمپین خاص"""
    with db_session() as con:
        cur = con.execute("UPDATE posts SET campaign_id=? WHERE id=?", (campaign_id, post_id))
        return cur.rowcount > 0

# =================================================================================
#                       موتور آمار و تحلیل عملکرد کانال‌ها (Analytics)
# =================================================================================

def get_channel_performance_stats(channel_id: int) -> Dict[str, Any]:
    """استخراج گزارش جامع از عملکرد کانال، ساعات اوج و نرخ کلیک دکمه‌ها"""
    with db_session() as con:
        ch = con.execute("SELECT * FROM channels WHERE id=?", (channel_id,)).fetchone()
        if not ch:
            return {"ok": False}

        pub_count = con.execute("SELECT COUNT(*) FROM remote_message_map WHERE channel_id=?", (channel_id,)).fetchone()[0]
        sched_count = con.execute("""
            SELECT COUNT(*) FROM scheduled_posts s
            JOIN post_targets pt ON pt.post_id = s.post_id
            WHERE pt.channel_id=? AND s.status='pending'
        """, (channel_id,)).fetchone()[0]

        # بیشترین ساعات ارسال
        hour_counts: Dict[int, int] = {}
        for r in con.execute("SELECT published_at FROM remote_message_map WHERE channel_id=?", (channel_id,)).fetchall():
            if r["published_at"]:
                try:
                    dt = datetime.datetime.strptime(r["published_at"], "%Y-%m-%d %H:%M:%S")
                    loc_dt = utc_to_local_dt(dt)
                    h = loc_dt.hour
                    hour_counts[h] = hour_counts.get(h, 0) + 1
                except Exception:
                    pass

        peak_hours = sorted(hour_counts.items(), key=lambda x: x[1], reverse=True)[:3]
        peak_str = ", ".join(f"{to_persian_numbers(h)}:00 ({to_persian_numbers(c)} پست)" for h, c in peak_hours) if peak_hours else "داده ناکافی"

        return {
            "ok": True,
            "title": ch["title"],
            "member_count": ch["member_count"],
            "published_count": pub_count,
            "scheduled_count": sched_count,
            "peak_hours_str": peak_str,
        }

def generate_performance_report_text(channel_id: int) -> str:
    """تولید گزارش متنی زیبا جهت ارائه در پیام‌رسان تلگرام"""
    stats = get_channel_performance_stats(channel_id)
    if not stats.get("ok"):
        return "❌ کانال مورد نظر یافت نشد."

    return (
        f"📊 <b>گزارش تحلیلی و آمار عملکرد کانال</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"📢 <b>کانال:</b> {stats['title']}\n"
        f"👥 <b>تعداد اعضا:</b> {to_persian_numbers(stats['member_count'])}\n"
        f"🟢 <b>پست‌های منتشرشده با ربات:</b> {to_persian_numbers(stats['published_count'])}\n"
        f"🕒 <b>پست‌های در صف انتشار:</b> {to_persian_numbers(stats['scheduled_count'])}\n"
        f"⏰ <b>ساعات اوج انتشار:</b> {stats['peak_hours_str']}\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"⚡️ تحلیل شده بر مبنای آخرین گزارشات لاگ سیستم"
    )
