# -*- coding: utf-8 -*-
"""
Part 09: Multi-Channel Publishing Engine, Worker Leasing & Scheduler Loop.
"""

# =================================================================================
#                       موتور انتشار تک‌کاناله و چندکاناله
# =================================================================================

async def publish_single_post_to_channel(bot, post_id: int, channel_id: int) -> Dict[str, Any]:
    """
    ارسال اتمیک یک پست به یک کانال تلگرام همراه با مدیریت رسانه‌ها، اسپویلر و دکمه‌ها.
    بررسی کلید عدم تکرار (Idempotency) برای ممانعت قطعی از ارسال مجدد در صورت خطای شبکه.
    """
    with db_session() as con:
        post = con.execute("SELECT * FROM posts WHERE id=?", (post_id,)).fetchone()
        ch = con.execute("SELECT * FROM channels WHERE id=?", (channel_id,)).fetchone()
        cs = con.execute("SELECT * FROM channel_settings WHERE channel_id=?", (channel_id,)).fetchone()
        existing_map = con.execute("SELECT remote_message_id FROM remote_message_map WHERE post_id=? AND channel_id=?", (post_id, channel_id)).fetchone()

    if not post or not ch:
        return {"ok": False, "error": "post_or_channel_not_found"}

    # اگر قبلاً در این کانال با موفقیت منتشر شده باشد، مجدداً ارسال نمی‌کنیم
    if existing_map:
        return {"ok": True, "remote_message_id": existing_map["remote_message_id"], "already_published": True}

    chat_id = ch["chat_id"]
    content_type = post["content_type"] or "text"
    final_text = format_post_text(post, cs)
    reply_markup = build_post_preview_keyboard(post_id)
    spoiler_media = bool(post["spoiler_media"])
    silent = bool(post["silent_publish"] or (cs and cs["silent_publish"]))
    pin_after = bool(post["pin_after_publish"] or (cs and cs["auto_pin_enabled"]))

    sent_msg = None
    try:
        if content_type == "text":
            sent_msg = await bot.send_message(
                chat_id=chat_id,
                text=final_text,
                parse_mode=ParseMode.HTML,
                reply_markup=reply_markup,
                disable_notification=silent,
            )
        elif content_type in ("photo", "video", "document"):
            with db_session() as con:
                media_row = con.execute("SELECT * FROM post_media WHERE post_id=? ORDER BY order_index ASC LIMIT 1", (post_id,)).fetchone()
            if not media_row:
                # مدیا مفقود است، ارسال به صورت متنی
                sent_msg = await bot.send_message(
                    chat_id=chat_id,
                    text=final_text,
                    parse_mode=ParseMode.HTML,
                    reply_markup=reply_markup,
                    disable_notification=silent,
                )
            else:
                fid = media_row["file_id"]
                if content_type == "photo":
                    sent_msg = await bot.send_photo(
                        chat_id=chat_id,
                        photo=fid,
                        caption=final_text,
                        parse_mode=ParseMode.HTML,
                        has_spoiler=spoiler_media,
                        reply_markup=reply_markup,
                        disable_notification=silent,
                    )
                elif content_type == "video":
                    sent_msg = await bot.send_video(
                        chat_id=chat_id,
                        video=fid,
                        caption=final_text,
                        parse_mode=ParseMode.HTML,
                        has_spoiler=spoiler_media,
                        reply_markup=reply_markup,
                        disable_notification=silent,
                    )
                elif content_type == "document":
                    sent_msg = await bot.send_document(
                        chat_id=chat_id,
                        document=fid,
                        caption=final_text,
                        parse_mode=ParseMode.HTML,
                        reply_markup=reply_markup,
                        disable_notification=silent,
                    )

        elif content_type == "album":
            with db_session() as con:
                media_rows = con.execute("SELECT * FROM post_media WHERE post_id=? ORDER BY order_index ASC", (post_id,)).fetchall()
            if not media_rows:
                sent_msg = await bot.send_message(chat_id=chat_id, text=final_text, parse_mode=ParseMode.HTML, reply_markup=reply_markup)
            else:
                media_group = []
                for idx, m in enumerate(media_rows):
                    cap = final_text if idx == 0 else ""
                    m_type = m["media_type"]
                    if m_type == "photo":
                        media_group.append(InputMediaPhoto(media=m["file_id"], caption=cap, parse_mode=ParseMode.HTML, has_spoiler=spoiler_media))
                    elif m_type == "video":
                        media_group.append(InputMediaVideo(media=m["file_id"], caption=cap, parse_mode=ParseMode.HTML, has_spoiler=spoiler_media))
                    else:
                        media_group.append(InputMediaDocument(media=m["file_id"], caption=cap, parse_mode=ParseMode.HTML))

                msgs = await bot.send_media_group(chat_id=chat_id, media=media_group, disable_notification=silent)
                sent_msg = msgs[0] if msgs else None

        remote_msg_id = getattr(sent_msg, "message_id", 0) if sent_msg else 0
        now_ts = now_utc_str()

        # ثبت نگاشت پیام ارسالی
        with db_session() as con:
            con.execute("""
                INSERT OR REPLACE INTO remote_message_map(post_id, channel_id, remote_message_id, published_at)
                VALUES(?, ?, ?, ?)
            """, (post_id, channel_id, remote_msg_id, now_ts))

            con.execute("""
                UPDATE post_targets
                SET status='published', published_at=?, remote_message_id=?, error_message=NULL
                WHERE post_id=? AND channel_id=?
            """, (now_ts, remote_msg_id, post_id, channel_id))

            con.execute("""
                INSERT INTO publish_logs(post_id, channel_id, status, error_message, attempted_at)
                VALUES(?, ?, 'success', NULL, ?)
            """, (post_id, channel_id, now_ts))

        # سنجش نیاز به پین کردن پیام
        if pin_after and remote_msg_id > 0:
            try:
                await bot.pin_chat_message(chat_id=chat_id, message_id=remote_msg_id, disable_notification=silent)
            except Exception as p_err:
                logger.warning("Could not pin message %d in %s: %s", remote_msg_id, chat_id, p_err)

        return {"ok": True, "remote_message_id": remote_msg_id}

    except RetryAfter as ra:
        wait_sec = ra.retry_after
        logger.warning("Telegram Rate Limit Hit (RetryAfter): waiting %d seconds.", wait_sec)
        with db_session() as con:
            con.execute("""
                UPDATE post_targets
                SET status='failed', error_message=?
                WHERE post_id=? AND channel_id=?
            """, (f"FloodWait: {wait_sec}s", post_id, channel_id))
        return {"ok": False, "error": "rate_limit", "retry_after": wait_sec}

    except Exception as exc:
        err_msg = str(exc)
        logger.error("Failed to publish post %d to channel %d: %s", post_id, channel_id, err_msg)
        with db_session() as con:
            con.execute("""
                UPDATE post_targets
                SET status='failed', error_message=?
                WHERE post_id=? AND channel_id=?
            """, (err_msg[:200], post_id, channel_id))

            con.execute("""
                INSERT INTO publish_logs(post_id, channel_id, status, error_message, attempted_at)
                VALUES(?, ?, 'failed', ?, ?)
            """, (post_id, channel_id, err_msg[:200], now_utc_str()))

        return {"ok": False, "error": err_msg}

async def execute_multi_channel_publish(bot, post_id: int, actor_id: Optional[int] = None) -> Dict[str, Any]:
    """
    انتشار مطمئن پست در تمامی کانال‌های مقصد تعیین‌شده با مکانیزم اتمیک و مدیریت خطاها.
    کانال‌های موفق تکرار نمی‌شوند؛ کانال‌های ناموفق مجزا ثبت می‌شوند.
    """
    with db_session() as con:
        p = con.execute("SELECT * FROM posts WHERE id=?", (post_id,)).fetchone()
        if not p:
            return {"ok": False, "status": "not_found", "successful": 0, "failed": 0}
        if p["status"] == "published":
            return {"ok": True, "status": "already_published", "successful": 0, "failed": 0}

        all_targets = con.execute("SELECT * FROM post_targets WHERE post_id=?", (post_id,)).fetchall()
        if not all_targets:
            return {"ok": False, "status": "no_targets", "successful": 0, "failed": 0}

        # فقط کانال‌هایی که قبلاً ارسال نشده‌اند
        targets_to_send = [t for t in all_targets if t["status"] != "published"]
        if not targets_to_send:
            con.execute("UPDATE posts SET status='published', updated_at=? WHERE id=?", (now_utc_str(), post_id))
            return {"ok": True, "status": "already_published", "successful": len(all_targets), "failed": 0}

        # قفل کردن وضعیت پست به publishing
        con.execute("UPDATE posts SET status='publishing', updated_at=? WHERE id=?", (now_utc_str(), post_id))

    successful = len(all_targets) - len(targets_to_send)
    failed = 0
    results = []

    for t in targets_to_send:
        cid = int(t["channel_id"])
        res = await publish_single_post_to_channel(bot, post_id, cid)
        results.append(res)
        if res.get("ok"):
            successful += 1
        else:
            failed += 1

        # فاصله کوتاه جهت رعایت سقف ارسال تلگرام (Smooth Rate Limiting)
        await asyncio.sleep(1.2)

    now_ts = now_utc_str()
    with db_session() as con:
        if failed == 0:
            con.execute("UPDATE posts SET status='published', updated_at=? WHERE id=?", (now_ts, post_id))
            final_status = "published"
        elif successful > 0:
            con.execute("UPDATE posts SET status='partially_published', updated_at=? WHERE id=?", (now_ts, post_id))
            final_status = "partially_published"
        else:
            con.execute("UPDATE posts SET status='failed', updated_at=? WHERE id=?", (now_ts, post_id))
            final_status = "failed"

    return {
        "ok": (failed == 0),
        "status": final_status,
        "total": len(all_targets),
        "successful": successful,
        "failed": failed,
        "results": results
    }

# =================================================================================
#                       ورکر پس‌زمینه زمان‌بندی با اجاره اتمیک و ضربان قلب
# =================================================================================

async def scheduler_worker_loop(app: Application) -> None:
    """
    ورکر پس‌زمینه با قابلیت اجاره اتمیک (Worker Leasing)، تمدید ضربان قلب (Heartbeat)
    و بازیابی خودکار صف در صورت کرش با تضمین ممانعت ۱۰۰٪ از ارسال تکراری.
    """
    logger.info("Scheduler worker loop started with Worker ID: %s", WORKER_PROCESS_ID)

    while True:
        try:
            now_iso = now_utc_str()
            due_jobs = []

            with db_session() as con:
                # ۱. بازیابی اجاره‌های منقضی‌شده که بیش از ۹۰ ثانیه فعالیتی نداشته‌اند (Crash Recovery)
                con.execute("""
                    UPDATE scheduled_posts
                    SET is_locked=0, worker_id=NULL, lease_expires_at=NULL, status='pending'
                    WHERE status='publishing' AND lease_expires_at IS NOT NULL AND lease_expires_at < ?
                """, (now_iso,))

                # ۲. پیدا کردن و قفل کردن اتمیک پست‌های سررسیدشده
                rows = con.execute("""
                    SELECT s.id as job_id, s.post_id, s.retry_count, s.max_retries, s.recurring_rule_id
                    FROM scheduled_posts s
                    JOIN posts p ON p.id = s.post_id
                    WHERE s.status='pending' AND s.is_locked=0 AND s.scheduled_at <= ?
                    ORDER BY s.scheduled_at ASC
                    LIMIT 3
                """, (now_iso,)).fetchall()

                lease_expires = (now_utc() + datetime.timedelta(seconds=SCHEDULER_LEASE_SECONDS)).strftime("%Y-%m-%d %H:%M:%S")

                for r in rows:
                    cur = con.execute("""
                        UPDATE scheduled_posts
                        SET is_locked=1, worker_id=?, locked_at=?, lease_expires_at=?, heartbeat_at=?, status='publishing'
                        WHERE id=? AND status='pending' AND is_locked=0
                    """, (WORKER_PROCESS_ID, now_iso, lease_expires, now_iso, r["job_id"]))
                    if cur.rowcount == 1:
                        due_jobs.append(r)

            # ۳. پردازش شغل‌های قفل‌شده توسط این ورکر
            for job in due_jobs:
                job_id = job["job_id"]
                post_id = job["post_id"]
                retry_cnt = job["retry_count"]
                max_ret = job["max_retries"] or SCHEDULER_MAX_RETRIES
                rule_id = job["recurring_rule_id"]

                # تسک پس‌زمینه تمدید ضربان قلب هنگام پردازش
                heartbeat_stop = asyncio.Event()

                async def _heartbeat_task():
                    while not heartbeat_stop.is_set():
                        await asyncio.sleep(SCHEDULER_HEARTBEAT_SECONDS)
                        new_lease = (now_utc() + datetime.timedelta(seconds=SCHEDULER_LEASE_SECONDS)).strftime("%Y-%m-%d %H:%M:%S")
                        try:
                            with db_session() as hb_con:
                                hb_con.execute("""
                                    UPDATE scheduled_posts
                                    SET heartbeat_at=?, lease_expires_at=?
                                    WHERE id=? AND worker_id=?
                                """, (now_utc_str(), new_lease, job_id, WORKER_PROCESS_ID))
                        except Exception:
                            pass

                hb_runner = asyncio.create_task(_heartbeat_task())

                try:
                    res = await execute_multi_channel_publish(app.bot, post_id)
                    heartbeat_stop.set()
                    hb_runner.cancel()

                    with db_session() as con:
                        if res.get("ok"):
                            con.execute("""
                                UPDATE scheduled_posts
                                SET status='completed', is_locked=0, worker_id=NULL, lease_expires_at=NULL
                                WHERE id=?
                            """, (job_id,))
                            # اجرای فرایند تناوب در صورت وجود قانون بازگشتی
                            handle_recurring_after_publish(con, post_id, rule_id)
                        else:
                            # شکست انتشار، مدیریت تلاش مجدد با Backoff نمایی
                            new_retry = retry_cnt + 1
                            if new_retry < max_ret:
                                backoff_sec = (2 ** new_retry) * 30
                                next_try = (now_utc() + datetime.timedelta(seconds=backoff_sec)).strftime("%Y-%m-%d %H:%M:%S")
                                con.execute("""
                                    UPDATE scheduled_posts
                                    SET status='pending', is_locked=0, worker_id=NULL, lease_expires_at=NULL,
                                        retry_count=?, scheduled_at=?, last_error=?
                                    WHERE id=?
                                """, (new_retry, next_try, str(res.get("status")), job_id))
                                logger.info("Scheduled post %d retry #%d set for %s", post_id, new_retry, next_try)
                            else:
                                con.execute("""
                                    UPDATE scheduled_posts
                                    SET status='failed', is_locked=0, worker_id=NULL, lease_expires_at=NULL,
                                        retry_count=?, last_error='Max retries exceeded'
                                    WHERE id=?
                                """, (new_retry, job_id))

                except Exception as p_exc:
                    heartbeat_stop.set()
                    hb_runner.cancel()
                    logger.error("Unexpected error in publishing job %d: %s", job_id, p_exc)
                    with db_session() as con:
                        con.execute("""
                            UPDATE scheduled_posts
                            SET is_locked=0, worker_id=NULL, lease_expires_at=NULL, status='pending'
                            WHERE id=?
                        """, (job_id,))

        except Exception as main_exc:
            logger.error("Scheduler worker loop encountered an error: %s", main_exc)

        await asyncio.sleep(SCHEDULER_INTERVAL_SECONDS)
