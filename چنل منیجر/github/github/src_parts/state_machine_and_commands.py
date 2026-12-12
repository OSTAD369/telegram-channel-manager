async def _handle_message_state_machine(update, context, msg, uid: int, user, role: str, state, s_data: Dict[str, Any], panel_mid) -> bool:
    """Handle wizard states in isolation; each state returns True when it consumes the message."""

    # ۱. درخواست نویسندگی/ادمینی به‌صورت خصوصی (بدون افشای فهرست کانال‌ها)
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
                await msg.reply_text("❌ هیچ کانال یکتایی برای این شناسه پیدا نشد. اگر آن مالک/ادمین چند کانال دارد، شناسه عددی خود کانال را ارسال فرمایید.")
                return True
            ch = candidates[0]
        else:
            chat_ref = int(raw) if raw.lstrip("-").isdigit() else (raw if raw.startswith("@") else None)
            if not chat_ref:
                await msg.reply_text("❌ شناسه عددی کانال (مثال: <code>-100...</code>) یا @username کانال را ارسال کنید.", parse_mode=ParseMode.HTML)
                return True
            try:
                chat = await context.bot.get_chat(chat_ref)
            except Exception:
                await msg.reply_text("❌ کانال پیدا نشد یا ربات امکان شناسایی آن را ندارد. شناسه یا یوزرنیم را بررسی فرمایید.")
                return True
            if chat.type != ChatType.CHANNEL:
                await msg.reply_text("❌ شناسه واردشده مربوط به کانال تلگرام نیست.")
                return True
            with db_session() as con:
                ch = con.execute("SELECT id, title, owner_id FROM channels WHERE chat_id=? AND is_active=1", (chat.id,)).fetchone()

        if not ch:
            await msg.reply_text("❌ کانال معرفی‌شده در سامانه ثبت نشده یا اتصال فعالی ندارد. از مالک بخواهید ابتدا آن را به ربات متصل کند.")
            clear_user_state(uid)
            return True

        with db_session() as con:
            setting = con.execute("SELECT allow_writer_requests, allow_admin_requests FROM channel_settings WHERE channel_id=?", (ch["id"],)).fetchone()
            existing = con.execute("SELECT role, is_active FROM channel_memberships WHERE user_id=? AND channel_id=?", (uid, ch["id"])).fetchone()

        if existing and existing["is_active"] and (existing["role"] in ("owner", "admin") or (state == "req_wait_writer_manual" and existing["role"] == "writer")):
            await msg.reply_text("ℹ️ شما از قبل در این کانال دسترسی فعال دارید؛ نیازی به ثبت مجدد درخواست نیست.", reply_markup=InlineKeyboardMarkup([[btn("⬅️ منوی اصلی", "m:home")]]))
            clear_user_state(uid)
            return True

        if state == "req_wait_writer_manual":
            if setting and not setting["allow_writer_requests"]:
                await msg.reply_text("❌ این کانال در حال حاضر درخواست نویسندگی نمی‌پذیرد.")
                clear_user_state(uid)
                return True
            set_user_state(uid, "req_wait_writer_note", {"channel_id": ch["id"]}, panel_mid)
            await msg.reply_text(f"✍️ درخواست نویسندگی برای «{html.escape(ch['title'])}»\nلطفاً رزومه، سابقه یا توضیح کوتاهی درباره انگیزه خود بفرستید:", parse_mode=ParseMode.HTML)
        else:
            if setting and not setting["allow_admin_requests"]:
                await msg.reply_text("❌ این کانال در حال حاضر درخواست ادمینی نمی‌پذیرد.")
                clear_user_state(uid)
                return True
            set_user_state(uid, "req_wait_admin_note", {"channel_id": ch["id"]}, panel_mid)
            await msg.reply_text(f"🛡 درخواست ادمینی برای «{html.escape(ch['title'])}»\nلطفاً سوابق و دلیل درخواست خود را ارسال فرمایید:", parse_mode=ParseMode.HTML)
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
                    await msg.reply_text("⚠️ کاربری با این یوزرنیم هنوز در ربات Start نزده است. لطفاً شناسه عددی تلگرام او را ارسال فرمایید یا پیامی از او فوروارد کنید.", parse_mode=ParseMode.HTML)
                    return True
        else:
            await msg.reply_text("❌ شناسه عددی تلگرام کاربر را ارسال کنید یا یک پیام از او به ربات فوروارد نمایید.", parse_mode=ParseMode.HTML)
            return True

        if target_uid == uid:
            await msg.reply_text("❌ نمی‌توانید خودتان را به‌عنوان همکار اضافه فرمایید.")
            return True

        with db_session() as con:
            ch = con.execute("SELECT chat_id, title, owner_id FROM channels WHERE id=?", (cid,)).fetchone()
            target_user = con.execute("SELECT * FROM bot_users WHERE user_id=?", (target_uid,)).fetchone()

        if not ch:
            clear_user_state(uid)
            await msg.reply_text("❌ کانال در سامانه یافت نشد.")
            return True

        # بررسی عضویت در کانال از طریق تلگرام
        try:
            member = await context.bot.get_chat_member(ch["chat_id"], target_uid)
            m_status = str(getattr(member.status, "value", member.status))
            if m_status in ("left", "kicked"):
                await msg.reply_text("❌ کاربر مورد نظر عضو این کانال نیست. ابتدا باید در کانال عضو شود.")
                return True
        except Exception:
            pass # در صورت مخفی بودن اعضا، ثبت دسترسی ادامه می‌یابد

        clear_user_state(uid)
        t_name = (target_user["first_name"] if target_user else "") or str(target_uid)
        text = (
            f"👥 <b>تعیین نقش همکار در کانال «{html.escape(ch['title'])}»</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            f"👤 <b>کاربر:</b> {html.escape(t_name)} (<code>{target_uid}</code>)\n\n"
            "مایلید این کاربر را با چه نقشی به کانال اضافه کنید؟"
        )
        kb = InlineKeyboardMarkup([
            [btn("🎖 افزودن به‌عنوان ادمین کانال (Admin)", f"adm:pick_role:{cid}:{target_uid}:admin")],
            [btn("✍️ افزودن به‌عنوان نویسنده (Writer)", f"adm:pick_role:{cid}:{target_uid}:writer")],
            [btn("⬅️ انصراف", f"adm:list:{cid}")]
        ])
        await msg.reply_text(text, parse_mode=ParseMode.HTML, reply_markup=kb)
        return True

    # ۳. دریافت فایل دیتابیس برای بازیابی (Restore)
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
                reply_markup=InlineKeyboardMarkup([[btn("⬅️ بازگشت به منوی اصلی", "m:home")]])
            )
        except Exception as exc:
            await msg.reply_text(f"❌ خطا در بازیابی فایل: {str(exc)}")
        return True

    # ۴. اتصال کانال جدید (Add Channel Wizard)
    if state == "ch_wait_input":
        chat_ref = None
        if msg.forward_origin and hasattr(msg.forward_origin, "chat") and msg.forward_origin.chat.type == ChatType.CHANNEL:
            chat_ref = msg.forward_origin.chat.id
        elif msg.forward_from_chat and msg.forward_from_chat.type == ChatType.CHANNEL:
            chat_ref = msg.forward_from_chat.id
        elif msg.text:
            raw = msg.text.strip()
            chat_ref = int(raw) if raw.lstrip("-").isdigit() else (raw if raw.startswith("@") else None)

        if not chat_ref:
            await msg.reply_text("❌ ورودی نامعتبر است! لطفاً پیامی از کانال فوروارد کنید، یا شناسه عددی / یوزرنیم کانال را بفرستید.")
            return True

        info = await verify_channel_and_get_info(context.bot, chat_ref, requester_id=uid)
        if not info["ok"]:
            await msg.reply_text(
                f"⚠️ <b>خطا در اتصال کانال:</b>\n{info['error']}\n\n"
                "<i>مطمئن شوید ربات را در کانال ادمین کرده و دسترسی Post Messages به آن داده‌اید.</i>",
                parse_mode=ParseMode.HTML,
                reply_markup=InlineKeyboardMarkup([[btn("⬅️ بازگشت به منوی اصلی", "m:home")]])
            )
            return True

        clear_user_state(uid)
        try:
            cid = add_or_update_channel(info, uid)
            log_audit(uid, "channel_add", f"اتصال کانال جدید «{info['title']}» با شناسه {cid}", str(cid))
            await msg.reply_text(
                f"🎉 <b>کانال «{html.escape(info['title'])}» با موفقیت به سامانه متصل شد!</b>\n"
                "━━━━━━━━━━━━━━━━━━━━\n"
                f"🆔 شناسه دیتابیس: <code>#{cid}</code>\n"
                f"👑 مالک ثبت‌شده: <b>{html.escape(user.first_name)}</b>\n"
                f"👥 تعداد اعضا: {to_persian_numbers(info['member_count'])}\n\n"
                "هم‌اکنون می‌توانید برای این کانال پست ارسال کنید، زمان‌بندی کنید یا نویسنده و ادمین دعوت نمایید.",
                parse_mode=ParseMode.HTML,
                reply_markup=InlineKeyboardMarkup([
                    [btn("📢 مدیریت این کانال", f"ch:view:{cid}")],
                    [btn("✍️ ارسال اولین پست", f"cp:start_for:{cid}")],
                    [btn("⬅️ منوی اصلی", "m:home")],
                ])
            )
        except Exception as exc:
            await msg.reply_text(f"⛔️ {html.escape(str(exc))}", parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup([[btn("⬅️ بازگشت", "m:home")]]))
        return True

    # ۵. استودیوی تولید محتوا (Composer Session)
    if state == "cp_session":
        pid = int(s_data.get("post_id") or 0)
        if not can_access_post(uid, pid, "can_compose"):
            clear_user_state(uid)
            return True

        text_content = msg.text or msg.caption or ""
        media_fid = None
        m_type = "text"

        if msg.photo:
            media_fid = msg.photo[-1].file_id
            m_type = "photo"
        elif msg.video:
            media_fid = msg.video.file_id
            m_type = "video"
        elif msg.document:
            media_fid = msg.document.file_id
            m_type = "document"
        elif msg.audio:
            media_fid = msg.audio.file_id
            m_type = "audio"
        elif msg.voice:
            media_fid = msg.voice.file_id
            m_type = "voice"
        elif msg.animation:
            media_fid = msg.animation.file_id
            m_type = "animation"

        with db_session() as con:
            con.execute("UPDATE posts SET text_content=?, content_type=?, updated_at=? WHERE id=?", (text_content, m_type, now_utc_str(), pid))
            if media_fid:
                con.execute("DELETE FROM post_media WHERE post_id=?", (pid,))
                con.execute("INSERT INTO post_media(post_id, media_type, file_id, sequence_order) VALUES(?, ?, ?, 0)", (pid, m_type, media_fid))

        await show_compose_hub(None, pid, uid, message_obj=msg)
        return True

    # ۶. زمان‌بندی انتشار پست
    if state == "cp_wait_sched_time":
        pid = int(s_data.get("post_id") or 0)
        raw = (msg.text or "").strip()
        dt_utc = parse_persian_or_iso_datetime(raw)
        if not dt_utc:
            await msg.reply_text("❌ فرمت تاریخ و ساعت واردشده معتبر نیست. لطفاً مجدداً مطابق نمونه ارسال فرمایید:")
            return True

        if dt_utc < now_utc():
            await msg.reply_text("⚠️ زمان انتخاب‌شده در گذشته است! لطفاً زمانی در آینده انتخاب نمایید.")
            return True

        now_ts = now_utc_str()
        sched_str = dt_utc.strftime("%Y-%m-%d %H:%M:%S")

        # اگر کاربر نویسنده است، پست در وضعیت pending_approval قرار می‌گیرد و به مالک اطلاع‌رسانی می‌شود
        post_targets = get_post_channel_ids(pid)
        primary_cid = post_targets[0] if post_targets else 0
        user_ch_role = get_user_channel_role(uid, primary_cid) if primary_cid else "guest"
        is_writer = (user_ch_role == "writer")

        new_status = "pending_approval" if is_writer else "scheduled"
        sched_status = "pending_approval" if is_writer else "pending"

        with db_session() as con:
            con.execute("UPDATE posts SET status=?, scheduled_time=?, updated_at=? WHERE id=?", (new_status, sched_str, now_ts, pid))
            con.execute("""
                INSERT INTO scheduled_posts(post_id, scheduled_at, status, created_at, updated_at)
                VALUES(?, ?, ?, ?, ?)
                ON CONFLICT(post_id) DO UPDATE SET scheduled_at=excluded.scheduled_at, status=excluded.status, updated_at=excluded.updated_at
            """, (pid, sched_str, sched_status, now_ts, now_ts))

        clear_user_state(uid)
        local_time_fa = utc_to_local_str(sched_str)

        if is_writer:
            # اطلاع‌رسانی فوری به مالک کانال
            with db_session() as con:
                ch = con.execute("SELECT title, owner_id FROM channels WHERE id=?", (primary_cid,)).fetchone()
                p = con.execute("SELECT text_content, content_type FROM posts WHERE id=?", (pid,)).fetchone()

            if ch and ch["owner_id"]:
                owner_kb = InlineKeyboardMarkup([
                    [btn("✅ تأیید زمان‌بندی", f"appr:do_sched:{pid}")],
                    [btn("❌ رد زمان‌بندی", f"appr:ask_rej:{pid}")],
                    [btn("👁 مشاهده کامل پست", f"appr:preview:{pid}")],
                ])
                try:
                    await context.bot.send_message(
                        chat_id=ch["owner_id"],
                        text=f"⏰ <b>درخواست زمان‌بندی پست از نویسنده</b>\n"
                             f"━━━━━━━━━━━━━━━━━━━━\n"
                             f"📢 کانال مقصد: <b>{html.escape(ch['title'])}</b>\n"
                             f"✍️ نویسنده: <b>{html.escape(user.first_name)}</b> (<code>{uid}</code>)\n"
                             f"⏰ زمان پیشنهادی: <b>{local_time_fa}</b>\n"
                             f"📝 خلاصه: <i>{html.escape((p['text_content'] or '')[:100])}</i>",
                        parse_mode=ParseMode.HTML,
                        reply_markup=owner_kb
                    )
                except Exception:
                    pass

            await msg.reply_text(
                f"⏰ <b>درخواست زمان‌بندی پست #{pid} برای تاریخ {local_time_fa} ثبت شد.</b>\n\n"
                "به دلیل داشتن نقش نویسندگی، این زمان‌بندی پس از تأیید مالک کانال در صف نهایی انتشار قرار خواهد گرفت.",
                parse_mode=ParseMode.HTML,
                reply_markup=InlineKeyboardMarkup([[btn("📰 مشاهده در آرشیو", f"arc:view:{pid}")], [btn("⬅️ منوی اصلی", "m:home")]])
            )
        else:
            log_audit(uid, "post_schedule", f"زمان‌بندی پست #{pid} برای {sched_str}", str(pid))
            await msg.reply_text(
                f"✅ <b>پست #{pid} با موفقیت برای تاریخ {local_time_fa} زمان‌بندی گردید!</b>",
                parse_mode=ParseMode.HTML,
                reply_markup=InlineKeyboardMarkup([[btn("🕒 مشاهده صف زمان‌بندی", "sch:menu")], [btn("⬅️ منوی اصلی", "m:home")]])
            )
        return True

    # ۷. پیشنهاد واترمارک اختصاصی برای تأیید مالک
    if state == "wm_wait_request_text":
        cid = int(s_data.get("channel_id") or 0)
        wm_txt = (msg.text or "").strip()
        if not wm_txt:
            await msg.reply_text("❌ متن واترمارک نمی‌تواند خالی باشد.")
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
                [btn("✅ تأیید و اعمال واترمارک", f"wmreq:appr:{req_id}")],
                [btn("❌ رد پیشنهاد", f"wmreq:rej:{req_id}")],
            ])
            try:
                await context.bot.send_message(
                    chat_id=ch["owner_id"],
                    text=f"🎨 <b>پیشنهاد تنظیم یا تغییر واترمارک کانال</b>\n"
                         f"━━━━━━━━━━━━━━━━━━━━\n"
                         f"📢 کانال: <b>{html.escape(ch['title'])}</b>\n"
                         f"👤 پیشنهاددهنده: <b>{html.escape(user.first_name)}</b> (<code>{uid}</code>)\n\n"
                         f"📝 <b>متن پیشنهادی:</b>\n<code>{html.escape(wm_txt)}</code>",
                    parse_mode=ParseMode.HTML,
                    reply_markup=owner_kb
                )
            except Exception:
                pass

        await msg.reply_text(
            "✅ <b>پیشنهاد واترمارک با موفقیت برای مالک کانال ارسال شد!</b>\n"
            "به محض بررسی و تأیید توسط مالک، نتیجه به شما اطلاع داده خواهد شد.",
            parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup([[btn("⬅️ پنل کانال", f"ch:view:{cid}")]])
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
        log_audit(uid, "channel_update", f"تنظیم متن واترمارک کانال #{cid}", str(cid))
        await msg.reply_text("✅ متن واترمارک کانال به‌روزرسانی و فعال شد.", reply_markup=InlineKeyboardMarkup([[btn("🎨 بازگشت به تنظیمات واترمارک", f"wm:ch:{cid}")]]))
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
        await msg.reply_text("✅ جداکننده واترمارک ذخیره شد.", reply_markup=InlineKeyboardMarkup([[btn("🎨 بازگشت به تنظیمات واترمارک", f"wm:ch:{cid}")]]))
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
            max_p, win_m = parts[0], parts[1]
        except Exception:
            await msg.reply_text("❌ فرمت نامعتبر است. نمونه صحیح: <code>5 | 10</code> (۵ پست در ۱۰ دقیقه)", parse_mode=ParseMode.HTML)
            return True
        clear_user_state(uid)
        with db_session() as con:
            con.execute("UPDATE channel_settings SET anti_spam_max_posts=?, anti_spam_window_minutes=?, updated_at=? WHERE channel_id=?", (max_p, win_m, now_utc_str(), cid))
        log_audit(uid, "channel_update", f"تنظیم سقف ضداسپم کانال #{cid} روی {max_p} در {win_m} دقیقه", str(cid))
        await msg.reply_text(f"✅ تنظیمات گارد ضداسپم روی حداکثر {to_persian_numbers(max_p)} پست در {to_persian_numbers(win_m)} دقیقه ذخیره شد.", reply_markup=InlineKeyboardMarkup([[btn("🛡 بازگشت به گارد امنیت", f"sec:ch:{cid}")]]))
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
            f"✍️ <b>درخواست جدید نویسندگی</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            f"📢 <b>کانال:</b> <b>{html.escape(ch['title'] if ch else '')}</b>\n"
            f"👤 <b>متقاضی:</b> {html.escape(user.first_name)} (@{user.username or 'ندارد'})\n"
            f"🆔 <b>شناسه عددی:</b> <code>{uid}</code>\n"
            f"📝 <b>توضیحات:</b>\n<i>{html.escape(note)}</i>"
        )
        kb = InlineKeyboardMarkup([
            [btn("✅ تأیید درخواست", f"wreq:appr:{req_id}"), btn("❌ رد صلاحیت", f"wreq:rej:{req_id}")],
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
            "✅ <b>درخواست نویسندگی شما با موفقیت ثبت شد!</b>\n"
            "اطلاعیه برای مدیران کانال ارسال گردید و پس از بررسی، نتیجه به شما اعلام خواهد شد.",
            parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup([[btn("📋 وضعیت درخواست‌های من", "req:my_status")], [btn("⬅️ منوی اصلی", "m:home")]])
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
            f"🛡 <b>درخواست جدید مدیریت (ادمین)</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            f"📢 <b>کانال:</b> <b>{html.escape(ch['title'] if ch else '')}</b>\n"
            f"👤 <b>متقاضی:</b> {html.escape(user.first_name)} (@{user.username or 'ندارد'})\n"
            f"🆔 <b>شناسه عددی:</b> <code>{uid}</code>\n"
            f"📝 <b>سوابق و توضیحات:</b>\n<i>{html.escape(note)}</i>"
        )
        kb = InlineKeyboardMarkup([
            [btn("✅ تأیید درخواست ادمینی", f"areq:appr:{req_id}"), btn("❌ رد صلاحیت", f"areq:rej:{req_id}")],
        ])
        owner_id = ch["owner_id"] if ch and ch["owner_id"] else OWNER_ID
        if owner_id:
            try:
                await context.bot.send_message(chat_id=owner_id, text=card, parse_mode=ParseMode.HTML, reply_markup=kb)
            except Exception:
                pass

        await msg.reply_text(
            "✅ <b>درخواست ادمینی شما با موفقیت ثبت شد و به اطلاع مالک کانال رسید.</b>",
            parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup([[btn("📋 وضعیت درخواست‌های من", "req:my_status")], [btn("⬅️ منوی اصلی", "m:home")]])
        )
        return True

    # ۱۳. ساخت قالب دکمه شیشه‌ای (Button Templates Builder)
    if state == "btnm_wait_new_template":
        raw = (msg.text or "").strip()
        lines = [x.strip() for x in raw.split("\n") if x.strip()]
        if not lines:
            await msg.reply_text("❌ فرمت نامعتبر است. حداقل نام قالب و یک دکمه لازم است.")
            return True
        name = lines[0]
        layout = []
        for line in lines[1:]:
            parts = [p.strip() for p in line.split("|")]
            b_type = parts[0].lower() if parts else "url"
            b_text = parts[1] if len(parts) > 1 else "دکمه"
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
            await msg.reply_text("❌ حداقل یک دکمه معتبر برای ذخیره قالب وارد فرمایید.")
            return True
        clear_user_state(uid)
        with db_session() as con:
            cur = con.execute("INSERT INTO button_templates(name, layout_json, created_by, created_at) VALUES(?, ?, ?, ?)", (name, json.dumps(layout, ensure_ascii=False), uid, now_utc_str()))
            tpl_id = cur.lastrowid
        await msg.reply_text(
            f"✅ <b>قالب «{html.escape(name)}» با موفقیت با {to_persian_numbers(len(layout))} دکمه ایجاد گردید!</b>",
            parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup([
                [btn("🔘 مشاهده و مدیریت این قالب", f"btnm:view:{tpl_id}")],
                [btn("🔘 فهرست تمام قالب‌ها", "btnm:menu")]
            ])
        )
        return True

    # ۱۴. ثبت نام قالب از دکمه‌های پست موجود
    if state == "btnm_wait_name":
        pid = int(s_data.get("post_id") or 0)
        name = (msg.text or "").strip()
        if not name:
            await msg.reply_text("❌ نام قالب نمی‌تواند خالی باشد.")
            return True
        clear_user_state(uid)
        with db_session() as con:
            buttons = con.execute("SELECT button_type, text, target_value, row_index, col_index FROM post_buttons WHERE post_id=? ORDER BY row_index, col_index", (pid,)).fetchall()
            layout = [dict(b) for b in buttons]
            con.execute("INSERT INTO button_templates(name, layout_json, created_by, created_at) VALUES(?, ?, ?, ?)", (name, json.dumps(layout, ensure_ascii=False), uid, now_utc_str()))
        await msg.reply_text(f"✅ دکمه‌های این پست به‌عنوان قالب «{html.escape(name)}» ذخیره شدند.", reply_markup=InlineKeyboardMarkup([[btn("⬅️ بازگشت به دکمه‌ساز", f"bb:manage:{pid}")]]))
        return True

    # ۱۵. دریافت علت رد صلاحیت پست نویسنده
    if state == "appr_wait_reject_reason":
        post_id = int(s_data.get("post_id") or 0)
        reason = (msg.text or "").strip()
        clear_user_state(uid)
        now_ts = now_utc_str()
        with db_session() as con:
            p = con.execute("SELECT * FROM posts WHERE id=?", (post_id,)).fetchone()
            con.execute("UPDATE posts SET status='rejected', rejection_reason=?, updated_at=? WHERE id=?", (reason, now_ts, post_id))

        if p and p["author_id"] != uid:
            try:
                await context.bot.send_message(
                    chat_id=p["author_id"],
                    text=f"🚫 <b>پست #{post_id} شما رد صلاحیت شد.</b>\n"
                         f"━━━━━━━━━━━━━━━━━━━━\n"
                         f"📝 <b>دلیل رد:</b>\n<i>{html.escape(reason)}</i>",
                    parse_mode=ParseMode.HTML
                )
            except Exception:
                pass
        await msg.reply_text(f"🚫 پست #{post_id} رد شد و دلیل آن به نویسنده اطلاع داده شد.", reply_markup=InlineKeyboardMarkup([[btn("⬅️ صندوق ورودی", "inb:list")]]))
        return True

    return False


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
        "👨‍💻 سازنده ربات: @OUNEN | <a href=\"https://github.com/OSTAD369\">OSTAD369</a>\n\n"
        "برای شروع، از گزینه‌های زیر استفاده کنید:"
    )
    await update.effective_message.reply_text(welcome_text, parse_mode=ParseMode.HTML, reply_markup=main_menu_keyboard(uid))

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
        reply_markup=main_menu_keyboard(uid),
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
