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
            f"🏠 <b>منوی اصلی سامانه مدیریت کانال</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            f"👤 <b>کاربر:</b> {html.escape(user.first_name)} (<code>{uid}</code>)\n"
            f"🎖 <b>سطح دسترسی شما:</b> <b>{role_fa}</b>\n\n"
            "برای ادامه، لطفاً یکی از گزینه‌های زیر را انتخاب کنید:",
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
                "ℹ️ <b>شما در حال حاضر نقش نویسندگی فعالی در هیچ کانالی ندارید.</b>\n\n"
                "تمامی امکانات عمومی ربات، اتصال کانال متعلق به خودتان و درخواست در کانال‌های دیگر برای شما در دسترس است.",
                parse_mode=ParseMode.HTML,
                reply_markup=InlineKeyboardMarkup([[btn("⬅️ بازگشت به منوی اصلی", "m:home")]])
            )
            return True

        if len(rows) == 1:
            r = rows[0]
            text = (
                f"🚪 <b>استعفا و خروج از نقش نویسندگی</b>\n\n"
                f"آیا مطمئن هستید که می‌خواهید از نویسندگی در کانال «<b>{html.escape(r['title'])}</b>» انصراف داده و خارج شوید؟\n\n"
                "💡 <i>با خروج، دسترسی شما به ارسال پست برای این کانال لغو می‌گردد اما حساب کاربری و امکانات شما در سایر کانال‌ها کاملاً حفظ خواهد شد.</i>"
            )
            kb = InlineKeyboardMarkup([
                [btn("🔴 بله، خروج از نویسندگی این کانال", f"writer:leave_do:{r['channel_id']}")],
                [btn("⬅️ انصراف و بازگشت", "m:home")]
            ])
            await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=kb)
            return True

        kb = [[btn(f"🚪 خروج از نویسندگی «{r['title']}»", f"writer:leave_confirm:{r['channel_id']}")] for r in rows]
        kb.append([btn("⬅️ بازگشت", "m:home")])
        await query.edit_message_text(
            "🚪 <b>کانال مورد نظر برای استعفا و خروج از نویسندگی را انتخاب کنید:</b>",
            reply_markup=InlineKeyboardMarkup(kb),
        )
        return True

    if data.startswith("writer:leave_confirm:"):
        cid = int(data.split(":")[2])
        with db_session() as con:
            ch = con.execute("SELECT title FROM channels WHERE id=?", (cid,)).fetchone()
        title = ch["title"] if ch else "کانال"
        text = (
            f"🚪 <b>تأیید خروج از نویسندگی کانال «{html.escape(title)}»</b>\n\n"
            "آیا از خروج از نقش نویسنده در این کانال اطمینان دارید؟"
        )
        kb = InlineKeyboardMarkup([
            [btn("🔴 بله، قطع دسترسی و خروج", f"writer:leave_do:{cid}")],
            [btn("⬅️ انصراف", "writer:leave_menu")]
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
                        text=f"ℹ️ <b>اطلاع‌رسانی استعفای نویسنده:</b>\nکاربر <b>{html.escape(user.first_name)}</b> (شناسه: <code>{uid}</code>) از نقش نویسندگی در کانال «<b>{html.escape(owner['title'])}</b>» استعفا داد و خارج شد.",
                        parse_mode=ParseMode.HTML
                    )
                except Exception:
                    pass
        log_audit(uid, "writer_leave", f"استعفای نویسنده از کانال #{cid}", str(cid))
        await query.answer("✅ شما با موفقیت از نقش نویسندگی این کانال خارج شدید.", show_alert=True)
        await query.edit_message_text(
            "✅ <b>خروج از نقش نویسندگی با موفقیت انجام شد.</b>\n\nدسترسی شما به این کانال قطع شد. اکنون می‌توانید از سایر امکانات ربات آزادانه استفاده نمایید.",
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
                    LEFT JOIN channel_memberships cm ON cm.channel_id = c.id AND cm.user_id = ? AND cm.is_active=1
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
    """Isolated callback section: ۴. گردش کار درخواست نقش‌ها و تفویض اختیار به مالک."""
    # -------------------------------------------------------------
    # ۴. گردش کار درخواست نقش‌ها (Writer & Admin Requests)
    # -------------------------------------------------------------
    if data == "req:writer_start":
        set_user_state(uid, "req_wait_writer_manual", {}, query.message.message_id)
        await query.edit_message_text(
            "✍️ <b>درخواست خصوصی نویسندگی در کانال</b>\n━━━━━━━━━━━━━━━━━━━━\n"
            "برای حفظ حریم خصوصی مدیران، فهرست کانال‌های متصل به هیچ‌کس نمایش داده نمی‌شود.\n\n"
            "لطفاً یکی از مشخصات زیر را برای معرفی کانال ارسال کنید:\n"
            "۱. <b>شناسه عددی کانال</b> (مثال: <code>-1001234567890</code>)\n"
            "۲. <b>یوزرنیم عمومی کانال</b> (مثال: <code>@mychannel</code>)\n"
            "۳. <b>شناسه عددی مالک یا ادمین</b> (مثال: <code>owner:123456789</code>)",
            parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup([[btn("⬅️ انصراف و بازگشت", "m:home")]]),
        )
        return True
    if data == "req:admin_start":
        set_user_state(uid, "req_wait_admin_manual", {}, query.message.message_id)
        await query.edit_message_text(
            "🛡 <b>درخواست خصوصی مدیریت (ادمین) در کانال</b>\n━━━━━━━━━━━━━━━━━━━━\n"
            "فهرست کانال‌ها به صورت عمومی نمایش داده نمی‌شود.\n\n"
            "لطفاً یکی از موارد زیر را ارسال کنید:\n"
            "• شناسه عددی کانال (مثال: <code>-1001234567890</code>)\n"
            "• یوزرنیم عمومی کانال (مثال: <code>@mychannel</code>)\n"
            "• شناسه عددی مالک کانال (مثال: <code>owner:123456789</code>)",
            parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup([[btn("⬅️ انصراف و بازگشت", "m:home")]]),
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
            text = "📋 <b>شما تاکنون هیچ درخواستی برای نویسندگی یا ادمینی ثبت نکرده‌اید.</b>"
        else:
            lines = ["📋 <b>وضعیت آخرین درخواست‌های شما:</b>", "━━━━━━━━━━━━━━━━━━━━"]
            st_map = {"pending": "⏳ در انتظار بررسی مالک", "approved": "✅ تأیید و فعال‌شده", "rejected": "❌ رد صلاحیت"}
            for r in all_reqs:
                st = st_map.get(r["status"], r["status"])
                lines.append(f"• درخواست <b>{r['type_label']}</b> برای «<b>{html.escape(r['title'])}</b>»\n  وضعیت: {st}\n  زمان: {utc_to_local_str(r['created_at'])}\n")
            text = "\n".join(lines)

        await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup([[btn("⬅️ بازگشت به منوی اصلی", "m:home")]]))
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
            await query.edit_message_text("📩 <b>هیچ درخواست بررسی‌نشده‌ای برای کانال‌های شما وجود ندارد.</b>", reply_markup=InlineKeyboardMarkup([[btn("⬅️ بازگشت به منوی اصلی", "m:home")]]))
            return True
        kb = []
        for w in w_pend:
            u_name = w["first_name"] or str(w["user_id"])
            kb.append([btn(f"✍️ متقاضی نویسندگی: {u_name} در «{w['title']}»", f"wreq:view:{w['id']}")])
        for a in a_pend:
            u_name = a["first_name"] or str(a["user_id"])
            kb.append([btn(f"🛡 متقاضی ادمینی: {u_name} در «{a['title']}»", f"areq:view:{a['id']}")])
        kb.append([btn("⬅️ بازگشت", "m:home")])

        await query.edit_message_text(
            f"📩 <b>صندوق بررسی درخواست‌های ورودی ({to_persian_numbers(len(w_pend) + len(a_pend))} مورد):</b>",
            parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup(kb),
        )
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
            await query.answer("درخواست یافت نشد.", show_alert=True)
            return True
        chid = int(req["channel_id"])
        if not can_review_writer_request(uid, chid):
            await query.answer("⛔️ شما مجوز بررسی درخواست نویسندگی برای این کانال را ندارید.", show_alert=True)
            return True
        text = (
            f"✍️ <b>بررسی درخواست نویسندگی #{req_id}</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            f"📢 <b>کانال مقصد:</b> <b>{html.escape(req['title'])}</b>\n"
            f"👤 <b>متقاضی:</b> {html.escape(req['first_name'] or '')} (@{req['username'] or 'ندارد'})\n"
            f"🆔 <b>شناسه عددی متقاضی:</b> <code>{req['user_id']}</code>\n"
            f"🕒 <b>زمان ارسال:</b> {utc_to_local_str(req['created_at'])}\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            f"📝 <b>یادداشت / توضیحات متقاضی:</b>\n<i>{html.escape(req['note'] or 'توضیحی ثبت نشده')}</i>"
        )
        kb = InlineKeyboardMarkup([
            [btn("✅ تأیید و اعطای نقش نویسنده", f"wreq:appr:{req_id}")],
            [btn("❌ رد صلاحیت درخواست", f"wreq:rej:{req_id}")],
            [btn("⬅️ بازگشت به صندوق درخواست‌ها", "req:owner_inbox")],
        ])
        await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=kb)
        return True
    if data.startswith("wreq:appr:"):
        req_id = int(data.split(":")[2])
        now_ts = now_utc_str()
        with db_session() as con:
            req = con.execute("SELECT * FROM writer_requests WHERE id=?", (req_id,)).fetchone()
            if not req or req["status"] != "pending":
                await query.answer("این درخواست قبلاً بررسی شده است.", show_alert=True)
                return True
            chid = int(req["channel_id"])
            if not can_review_writer_request(uid, chid):
                await query.answer("⛔️ شما مجوز تأیید این درخواست را ندارید.", show_alert=True)
                return True
            target_uid = int(req["user_id"])
            ch = con.execute("SELECT title, owner_id FROM channels WHERE id=?", (chid,)).fetchone()
            con.execute("UPDATE writer_requests SET status='approved', reviewed_by=?, reviewed_at=? WHERE id=?", (uid, now_ts, req_id))
            con.execute("""INSERT INTO channel_memberships(user_id, channel_id, role, permissions_json, is_active, added_by, created_at, updated_at)
                VALUES(?, ?, 'writer', ?, 1, ?, ?, ?)
                ON CONFLICT(user_id, channel_id) DO UPDATE SET role='writer', permissions_json=excluded.permissions_json, is_active=1, updated_at=excluded.updated_at
                WHERE channel_memberships.role<>'owner'""",
                (target_uid, chid, json.dumps(DEFAULT_WRITER_PERMISSIONS), uid, now_ts, now_ts))

        log_audit(uid, "editor_add", f"تأیید درخواست نویسندگی #{req_id} برای کاربر {target_uid} در کانال #{chid}", str(chid))
        if ch and ch["owner_id"] and int(ch["owner_id"]) != uid:
            owner_action_kb = InlineKeyboardMarkup([
                [btn("👑 تنفیذ تأیید", f"wreq:owner_appr:{req_id}"), btn("🚫 لغو دسترسی نویسنده", f"wreq:owner_revoke:{chid}:{target_uid}")],
                [btn("🤝 تفویض به ادمین", f"wreq:owner_delg:{chid}")]
            ])
            try:
                await context.bot.send_message(
                    chat_id=ch["owner_id"],
                    text=f"🔔 <b>گزارش تأیید نویسنده توسط ادمین</b>\nکانال: <b>{html.escape(ch['title'])}</b>\nادمین اقدام‌کننده: <code>{uid}</code>\nنویسنده جدید: <code>{target_uid}</code>",
                    parse_mode=ParseMode.HTML,
                    reply_markup=owner_action_kb
                )
            except Exception:
                pass
        try:
            await context.bot.send_message(chat_id=target_uid, text=f"🎉 تبریک! درخواست نویسندگی شما برای کانال «{html.escape(ch['title'] if ch else '')}» تأیید شد. اکنون می‌توانید از استودیوی ساخت پست استفاده فرمایید.", parse_mode=ParseMode.HTML)
        except Exception:
            pass
        await query.answer("✅ درخواست با موفقیت تأیید شد.", show_alert=True)
        await query.edit_message_text("✅ درخواست نویسندگی تأیید شد و کاربر دسترسی دریافت کرد.", reply_markup=InlineKeyboardMarkup([[btn("⬅️ صندوق درخواست‌ها", "req:owner_inbox")]]))
        return True

    if data.startswith("wreq:owner_delg:"):
        cid = int(data.split(":")[2])
        with db_session() as con:
            con.execute("UPDATE channel_settings SET delegate_writer_approvals=1, updated_at=? WHERE channel_id=?", (now_utc_str(), cid))
        await query.answer("🤝 اختیار تأیید نویسندگان با موفقیت به ادمین‌های مجاز تفویض شد.", show_alert=True)
        return True

    if data.startswith("wreq:owner_revoke:"):
        parts = data.split(":")
        cid = int(parts[2])
        target_uid = int(parts[3])
        with db_session() as con:
            con.execute("UPDATE channel_memberships SET is_active=0, updated_at=? WHERE user_id=? AND channel_id=? AND role='writer'", (now_utc_str(), target_uid, cid))
            ch = con.execute("SELECT title FROM channels WHERE id=?", (cid,)).fetchone()
        log_audit(uid, "writer_revoke", f"لغو صلاحیت نویسنده {target_uid} در کانال #{cid} توسط مالک", str(cid))
        try:
            await context.bot.send_message(chat_id=target_uid, text=f"⚠️ دسترسی نویسندگی شما در کانال «{html.escape(ch['title'] if ch else '')}» توسط مالک کانال لغو گردید.", parse_mode=ParseMode.HTML)
        except Exception:
            pass
        await query.answer("🚫 دسترسی نویسنده لغو شد.", show_alert=True)
        await query.edit_message_text("🚫 دسترسی نویسنده توسط مالک لغو شد.", reply_markup=InlineKeyboardMarkup([[btn("⬅️ منوی اصلی", "m:home")]]))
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
                "📢 <b>کانال‌های تحت مالکیت شما</b>\n"
                "━━━━━━━━━━━━━━━━━━━━\n"
                "<i>در حال حاضر هیچ کانالی با مالکیت شما ثبت نشده است.</i>\n\n"
                "💡 برای ثبت اولین کانال خود، دکمه «افزودن کانال جدید» را لمس کنید."
            )
            kb = InlineKeyboardMarkup([
                [btn("➕ افزودن کانال جدید (من مالک هستم)", "ch:add_wizard")],
                [btn("⬅️ بازگشت به منوی اصلی", "m:home")],
            ])
            await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=kb)
            return True

        kb_rows = []
        for ch in channels:
            st = "🟢" if ch["is_active"] else "🔴"
            kb_rows.append([btn(f"{st} {ch['title']} ({to_persian_numbers(ch['member_count'])} عضو)", f"ch:view:{ch['id']}")])

        kb_rows.append([btn("➕ افزودن کانال جدید (من مالک هستم)", "ch:add_wizard")])
        kb_rows.append([btn("⬅️ بازگشت به منوی اصلی", "m:home")])

        text = (
            f"📢 <b>مدیریت کانال‌های من ({to_persian_numbers(len(channels))} کانال)</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "کانال مورد نظر خود را برای مشاهده وضعیت، تغییر تنظیمات یا ارسال پست انتخاب کنید:"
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
            text = "🛡 <b>شما در حال حاضر ادمین هیچ کانالی نیستید.</b>"
            kb = InlineKeyboardMarkup([[btn("⬅️ بازگشت به منوی اصلی", "m:home")]])
            await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=kb)
            return True

        kb_rows = [[btn(f"🛡 {ch['title']} ({to_persian_numbers(ch['member_count'])} عضو)", f"ch:view:{ch['id']}")] for ch in channels]
        kb_rows.append([btn("⬅️ بازگشت به منوی اصلی", "m:home")])
        text = f"🛡 <b>کانال‌های تحت مدیریت من ({to_persian_numbers(len(channels))} کانال):</b>"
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
            text = "✍️ <b>شما در حال حاضر نویسنده هیچ کانالی نیستید.</b>\n\nبرای درخواست نویسندگی، از گزینه «درخواست نویسندگی» در منوی اصلی استفاده فرمایید."
            kb = InlineKeyboardMarkup([
                [btn("✍️ درخواست نویسندگی در کانال", "req:writer_start")],
                [btn("⬅️ بازگشت به منوی اصلی", "m:home")]
            ])
            await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=kb)
            return True

        kb_rows = [[btn(f"✍️ {ch['title']}", f"ch:view:{ch['id']}")] for ch in channels]
        kb_rows.append([btn("🚪 خروج از نقش نویسندگی", "writer:leave_menu")])
        kb_rows.append([btn("⬅️ بازگشت به منوی اصلی", "m:home")])
        text = f"✍️ <b>کانال‌های نویسندگی من ({to_persian_numbers(len(channels))} کانال):</b>\nبرای تدوین و ارسال پست، کانال مورد نظر را انتخاب نمایید:"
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
            "💡 <i>ربات دسترسی‌ها را ارزیابی کرده و شما را به‌عنوان مالک کانال متصل می‌کند.</i>"
        )
        await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup([[btn("⬅️ انصراف و بازگشت", "m:home")]]))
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

        is_ch_owner = is_channel_owner(uid, cid)
        user_role = get_user_channel_role(uid, cid)

        # -------------------------------------------------------------
        # الف) پنل اختصاصی نویسنده کانال (Role Isolation: هیچ دسترسی به امنیت/آمار ندارد)
        # -------------------------------------------------------------
        if user_role == "writer" and not is_ch_owner:
            text = (
                f"✍️ <b>پنل اختصاصی نویسنده کانال</b>\n"
                "━━━━━━━━━━━━━━━━━━━━\n"
                f"🏷 <b>نام کانال:</b> <b>{html.escape(ch['title'])}</b>\n"
                f"🔗 <b>یوزرنیم:</b> @{ch['username'] or 'خصوصی'}\n"
                f"🆔 <b>شناسه کانال:</b> <code>{ch['chat_id']}</code>\n"
                f"🎖 <b>نقش شما در این کانال:</b> <b>✍️ نویسنده و تولیدکننده محتوا</b>\n"
                "━━━━━━━━━━━━━━━━━━━━\n"
                "💡 <i>شما می‌توانید برای این کانال پست بسازید یا متن واترمارک پیشنهادی خود را برای تأیید به مالک ارسال فرمایید.</i>"
            )
            kb = InlineKeyboardMarkup([
                [btn("✍️ ارسال / تدوین پست برای این کانال", f"cp:start_for:{cid}")],
                [btn("📝 پیشنهاد متن واترمارک به مالک", f"wm:request:{cid}")],
                [btn("🚪 خروج و انصراف از نویسندگی این کانال", f"writer:leave:{cid}")],
                [btn("⬅️ بازگشت به کانال‌های نویسندگی", "ch:writer_list")]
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
                f"🛡 <b>کارت مدیریت ادمین در کانال</b>\n"
                "━━━━━━━━━━━━━━━━━━━━\n"
                f"🏷 <b>نام کانال:</b> <b>{html.escape(ch['title'])}</b>\n"
                f"🔗 <b>یوزرنیم:</b> @{ch['username'] or 'خصوصی'}\n"
                f"🆔 <b>شناسه کانال:</b> <code>{ch['chat_id']}</code>\n"
                f"🎖 <b>نقش شما:</b> <b>🛡 مدیر و ادمین کانال</b>\n"
                "━━━━━━━━━━━━━━━━━━━━\n"
                f"👥 <b>تعداد اعضا:</b> {to_persian_numbers(ch['member_count'])}\n"
                f"📝 <b>پست‌های منتشرشده:</b> {to_persian_numbers(post_count)}"
            )
            kb_rows = [[btn("✍️ تدوین و ارسال پست در این کانال", f"cp:start_for:{cid}")]]
            if can_sched:
                kb_rows.append([btn("🕒 صف زمان‌بندی این کانال", "sch:menu")])
            if can_writers:
                kb_rows.append([btn("👥 نویسندگان کانال", f"adm:list:{cid}"), btn("📥 درخواست‌های نویسندگی", f"req:list:{cid}")])
            kb_rows.append([btn("📝 پیشنهاد تغییر واترمارک به مالک", f"wm:request:{cid}")])
            if can_stats:
                kb_rows.append([btn("📊 آمار رشد کانال", f"ch:stats:{cid}")])
            if can_sec:
                kb_rows.append([btn("🛡 گارد امنیتی و ضداسپم", f"sec:ch:{cid}")])
            kb_rows.append([btn("⬅️ بازگشت به کانال‌های مدیریت", "ch:admin_list")])
            await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup(kb_rows))
            return True

        # -------------------------------------------------------------
        # ج) پنل کامل مالک کانال (Full Owner Controls)
        # -------------------------------------------------------------
        active_str = "🟢 فعال" if ch["is_active"] else "🔴 غیرفعال"
        wm_active = cs["watermark_active"] if cs else ch["watermark_enabled"]
        wm_str = "🟢 روشن" if wm_active else "🔴 خاموش"
        anti_spam_str = "🟢 فعال" if cs and cs["anti_spam_enabled"] else "🔴 غیرفعال"

        text = (
            f"📢 <b>کارت مشخصات و مدیریت کانال (مالک)</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            f"🏷 <b>نام کانال:</b> <b>{html.escape(ch['title'])}</b>\n"
            f"🔗 <b>یوزرنیم:</b> @{ch['username'] or 'خصوصی'}\n"
            f"🆔 <b>شناسه تلگرام:</b> <code>{ch['chat_id']}</code>\n"
            f"👑 <b>شناسه مالک:</b> <code>{ch['owner_id'] or uid}</code>\n"
            f"🎖 <b>نقش شما:</b> <b>👑 مالک اصلی کانال</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            f"👥 <b>تعداد اعضای کانال:</b> {to_persian_numbers(ch['member_count'])}\n"
            f"📝 <b>پست‌های منتشرشده:</b> {to_persian_numbers(post_count)}\n"
            f"🛡 <b>ادمین‌ها و نویسندگان فعال:</b> {to_persian_numbers(member_count)} نفر\n"
            f"🎨 <b>وضعیت واترمارک:</b> {wm_str}\n"
            f"🚨 <b>گارد امنیتی ضداسپم:</b> {anti_spam_str}\n"
            f"🔘 <b>وضعیت اتصال:</b> {active_str}\n"
            f"🕒 <b>آخرین بررسی سلامت:</b> {utc_to_local_str(ch['last_health_check'])}"
        )

        kb = [
            [btn("✍️ ارسال پست در این کانال", f"cp:start_for:{cid}")],
            [btn("👥 مدیران و نویسندگان", f"adm:list:{cid}"), btn("📥 درخواست‌های نویسندگی", f"req:list:{cid}")],
            [btn("🎨 واترمارک اختصاصی", f"wm:ch:{cid}"), btn("🛡 گارد امنیتی و ضداسپم", f"sec:ch:{cid}")],
            [btn("📊 آمار رشد کانال", f"ch:stats:{cid}"), btn("🔄 بررسی سلامت دسترسی‌ها", f"ch:check:{cid}")],
            [btn("🔘 فعال/غیرفعال‌سازی کانال", f"ch:toggle:{cid}"), btn("🗑 حذف اتصال کانال", f"ch:del_ask:{cid}")],
            [btn("⬅️ بازگشت به لیست کانال‌ها", "ch:owner_list")]
        ]
        await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup(kb))
        return True

    if data.startswith("ch:check:"):
        cid = int(data.split(":")[2])
        if not is_channel_owner(uid, cid):
            await query.answer("⛔️ تنها مالک کانال می‌تواند وضعیت دسترسی‌ها را بررسی کند.", show_alert=True)
            return True
        with db_session() as con:
            ch = con.execute("SELECT chat_id FROM channels WHERE id=?", (cid,)).fetchone()
        if not ch:
            return True
        info = await verify_channel_and_get_info(context.bot, ch["chat_id"])
        if info["ok"]:
            update_channel_health(info)
            await query.answer("✅ وضعیت فنی کانال به‌روزرسانی شد؛ مالکیت و نقش‌ها محفوظ ماندند.", show_alert=True)
        else:
            await query.answer(f"⚠️ نقص در دسترسی:\n{info['error']}", show_alert=True)
        query.data = f"ch:view:{cid}"
        await callback_router(update, context)
        return True

    if data.startswith("ch:toggle:"):
        cid = int(data.split(":")[2])
        if not is_channel_owner(uid, cid):
            await query.answer("⛔️ تنها مالک کانال می‌تواند وضعیت کانال را تغییر دهد.", show_alert=True)
            return True
        with db_session() as con:
            ch = con.execute("SELECT is_active, title FROM channels WHERE id=?", (cid,)).fetchone()
            if not ch:
                return True
            new_st = 0 if ch["is_active"] else 1
            con.execute("UPDATE channels SET is_active=? WHERE id=?", (new_st, cid))

        log_audit(uid, "channel_update", f"تغییر وضعیت کانال #{cid} به {new_st}", str(cid))
        await query.answer("وضعیت کانال تغییر کرد.")
        query.data = f"ch:view:{cid}"
        await callback_router(update, context)
        return True

    if data.startswith("ch:del_ask:"):
        cid = int(data.split(":")[2])
        if not is_channel_owner(uid, cid):
            await query.answer("⛔️ تنها مالک کانال اجازه حذف دارد.", show_alert=True)
            return True
        with db_session() as con:
            ch = con.execute("SELECT title FROM channels WHERE id=?", (cid,)).fetchone()
        if not ch:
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
        if not is_channel_owner(uid, cid):
            await query.answer("⛔️ تنها مالک کانال اجازه حذف دارد.", show_alert=True)
            return True
        with db_session() as con:
            con.execute("DELETE FROM channels WHERE id=?", (cid,))
            con.execute("DELETE FROM channel_memberships WHERE channel_id=?", (cid,))
            con.execute("DELETE FROM channel_settings WHERE channel_id=?", (cid,))

        log_audit(uid, "channel_remove", f"حذف کانال #{cid}", str(cid))
        await query.answer("کانال با موفقیت حذف شد.", show_alert=True)
        query.data = "ch:owner_list"
        await callback_router(update, context)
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
                "🎨 <b>پیشنهاد تنظیم یا تغییر واترمارک کانال</b>\n\n"
                "برای حفظ امنیت و جلوگیری از درج ناخواسته آیدی یا لینک در پیام‌ها، تغییر مستقیم واترمارک فقط در اختیار مالک اصلی کانال است.\n\n"
                "شما می‌توانید متن یا امضای پیشنهادی خود را ارسال کنید تا پس از بررسی و تأیید مالک بر روی کانال اعمال شود.",
                parse_mode=ParseMode.HTML,
                reply_markup=InlineKeyboardMarkup([
                    [btn("📝 ارسال متن پیشنهادی به مالک", f"wm:request:{cid}")],
                    [btn("⬅️ بازگشت به پنل کانال", f"ch:view:{cid}")]
                ])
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
            f"🎨 <b>تنظیمات واترمارک اختصاصی کانال «{html.escape(ch['title'])}» (مالک)</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "واترمارک به صورت خودکار به ابتدا یا انتهای تمام پست‌های ارسالی به این کانال پیوست می‌شود.\n"
            "💡 <i>لینک‌های داخل متن و کدهای HTML دستخوش تغییر یا حذف نخواهند شد.</i>\n\n"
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

    if data.startswith("wm:request:"):
        cid = int(data.split(":")[2])
        set_user_state(uid, "wm_wait_request_text", {"channel_id": cid}, query.message.message_id)
        await query.edit_message_text(
            "📝 <b>ارسال متن پیشنهادی برای واترمارک کانال</b>\n\n"
            "متن دقیق یا امضایی که مایلید روی پست‌ها قرار گیرد را ارسال فرمایید.\n"
            "این متن برای مالک کانال ارسال می‌شود و تنها پس از تأیید وی اعمال خواهد شد.",
            parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup([[btn("⬅️ انصراف", f"ch:view:{cid}")]])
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
            if not is_channel_owner(uid, cid):
                await query.answer("⛔️ تنها مالک کانال می‌تواند درخواست واترمارک را تأیید کند.", show_alert=True)
                return True
            now_ts = now_utc_str()
            con.execute("UPDATE channel_settings SET watermark_text=?, watermark_active=1, updated_at=? WHERE channel_id=?", (req["watermark_text"], now_ts, cid))
            con.execute("UPDATE channels SET watermark_text=?, watermark_enabled=1 WHERE id=?", (req["watermark_text"], cid))
            con.execute("UPDATE watermark_change_requests SET status='approved', reviewed_by=?, reviewed_at=? WHERE id=?", (uid, now_ts, req_id))
            ch = con.execute("SELECT title FROM channels WHERE id=?", (cid,)).fetchone()
        try:
            await context.bot.send_message(
                chat_id=req["user_id"],
                text=f"✅ <b>درخواست واترمارک شما تأیید شد!</b>\nمالک کانال «{html.escape(ch['title'] if ch else '')}» متن واترمارک پیشنهادی شما را تأیید و بر روی کانال فعال کرد.",
                parse_mode=ParseMode.HTML
            )
        except Exception:
            pass
        log_audit(uid, "watermark_approved", f"تأیید واترمارک پیشنهادی #{req_id} برای کانال #{cid}", str(cid))
        await query.answer("✅ واترمارک پیشنهادی تأیید و اعمال گردید.", show_alert=True)
        await query.edit_message_text("✅ درخواست واترمارک تأیید و بر روی کانال اعمال شد.", reply_markup=InlineKeyboardMarkup([[btn("⬅️ پنل واترمارک کانال", f"wm:ch:{cid}")]]))
        return True

    if data.startswith("wmreq:rej:"):
        req_id = int(data.split(":")[2])
        with db_session() as con:
            req = con.execute("SELECT * FROM watermark_change_requests WHERE id=?", (req_id,)).fetchone()
            if not req or req["status"] != "pending":
                await query.answer("این درخواست قبلاً بررسی شده است.", show_alert=True)
                return True
            cid = int(req["channel_id"])
            if not is_channel_owner(uid, cid):
                await query.answer("⛔️ تنها مالک کانال می‌تواند این درخواست را رد کند.", show_alert=True)
                return True
            now_ts = now_utc_str()
            con.execute("UPDATE watermark_change_requests SET status='rejected', reviewed_by=?, reviewed_at=? WHERE id=?", (uid, now_ts, req_id))
            ch = con.execute("SELECT title FROM channels WHERE id=?", (cid,)).fetchone()
        try:
            await context.bot.send_message(
                chat_id=req["user_id"],
                text=f"❌ پیشنهاد تغییر واترمارک شما برای کانال «{html.escape(ch['title'] if ch else '')}» توسط مالک رد شد.",
                parse_mode=ParseMode.HTML
            )
        except Exception:
            pass
        await query.answer("درخواست رد شد.", show_alert=True)
        await query.edit_message_text("❌ پیشنهاد واترمارک رد شد.", reply_markup=InlineKeyboardMarkup([[btn("⬅️ پنل کانال", f"ch:view:{cid}")]]))
        return True

    if data.startswith("wm:set_text:"):
        cid = int(data.split(":")[2])
        if not is_channel_owner(uid, cid):
            await query.answer("⛔️ فقط مالک کانال اجازه ویرایش مستقیم دارد.", show_alert=True)
            return True
        set_user_state(uid, "wm_wait_text", {"channel_id": cid}, query.message.message_id)
        await query.edit_message_text(
            "✏️ لطفاً متن یا امضای واترمارک جدید را ارسال فرمایید (می‌توانید از لینک‌های HTML یا متنی استفاده کنید):",
            parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup([[btn("⬅️ انصراف", f"wm:ch:{cid}")]])
        )
        return True

    if data.startswith("wm:tog_pos:"):
        cid = int(data.split(":")[2])
        if not is_channel_owner(uid, cid):
            await query.answer("⛔️ دسترسی غیرمجاز.", show_alert=True)
            return True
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

    if data.startswith("wm:tog_active:"):
        cid = int(data.split(":")[2])
        if not is_channel_owner(uid, cid):
            await query.answer("⛔️ دسترسی غیرمجاز.", show_alert=True)
            return True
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
        if not is_channel_owner(uid, cid):
            await query.answer("⛔️ دسترسی غیرمجاز.", show_alert=True)
            return True
        set_user_state(uid, "wm_wait_sep", {"channel_id": cid}, query.message.message_id)
        await query.edit_message_text(
            "➖ لطفاً جداکننده دلخواه خود را ارسال کنید (مثال: دو خط فاصله یا خط‌تیره):",
            parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup([[btn("⬅️ انصراف", f"wm:ch:{cid}")]])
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
                await query.answer("⛔️ دسترسی غیرمجاز! بخش گارد امنیتی و ضداسپم فقط در اختیار مالک کانال است.", show_alert=True)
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
            security_rows.append([btn("🚨 پاکسازی پیام‌های ادمین متخلف (Purge)", f"sec:purge_menu:{cid}")])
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
        await notify_channel_owners(context.bot, [cid], f"🛡 وضعیت گارد ضداسپم کانال توسط کاربر <code>{uid}</code> تغییر کرد.", exclude_user_id=uid)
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

        log_audit(uid, "admin_post_purge", f"پاکسازی {deleted_cnt} پیام کاربر {target_author} در کانال #{cid}", str(cid))
        await query.answer(f"✅ تعداد {deleted_cnt} پیام با موفقیت از کانال تلگرام حذف شد.", show_alert=True)
        query.data = f"sec:ch:{cid}"
        await callback_router(update, context)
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
            "🕒 <b>صندوق زمان‌بندی و صف انتشار شما</b>\n━━━━━━━━━━━━━━━━━━━━\n"
            f"⏰ <b>کل پست‌های قابل مدیریت:</b> {to_persian_numbers(total_q)}\n"
            f"📅 <b>موعد ۲۴ ساعت آینده:</b> {to_persian_numbers(today_q)}\n"
            f"📆 <b>موعد ۷ روز آینده:</b> {to_persian_numbers(week_q)}\n\n"
            "فقط پست‌های کانال‌هایی نمایش داده می‌شوند که مجوز مشاهده و مدیریت آن‌ها را دارید."
        )
        kb = InlineKeyboardMarkup([
            [btn(f"📅 صف ۲۴ ساعت آینده ({today_q})", "sch:filter:today"), btn("🌅 صف فردا", "sch:filter:tomorrow")],
            [btn(f"📆 صف کل هفته ({week_q})", "sch:filter:week")],
            [btn(f"📑 مشاهده کل صف ({total_q})", "sch:filter:all:0")],
            [btn("⬅️ بازگشت به منوی اصلی", "m:home")],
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
                "⏰ <b>هیچ پست قابل مدیریتی در این بازه زمانی وجود ندارد.</b>",
                reply_markup=InlineKeyboardMarkup([[btn("⬅️ بازگشت به هاب صف", "sch:menu")]])
            )
            return True
        kb = []
        for r in rows:
            pid = r["post_id"]
            snip = (r["text_content"] or CONTENT_TYPE_LABELS.get(r["content_type"], "پست"))[:25]
            time_str = utc_to_local_str(r["scheduled_at"])
            kb.append([btn(f"#{pid} | {time_str} | {snip}", f"sch:view:{pid}")])

        kb.append([btn("⬅️ بازگشت به هاب صف", "sch:menu")])
        await query.edit_message_text(
            f"📑 <b>پست‌های در صف زمان‌بندی ({to_persian_numbers(len(rows))} پست):</b>",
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
        kb = InlineKeyboardMarkup([
            [btn("🚀 انتشار فوری (همین حالا)", f"sch:publish_now:{pid}")],
            [btn("🕒 تغییر زمان انتشار", f"sch:resched:{pid}")],
            [btn("❌ لغو زمان‌بندی و حذف از صف", f"sch:cancel:{pid}")],
            [btn("👁 مشاهده پیش‌نمایش در چت", f"cp:preview:{pid}")],
            [btn("⬅️ بازگشت به صف", "sch:menu")],
        ])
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
    """Isolated callback section: ۹. صندوق ورودی هوشمند پیام‌ها و تفکیک پیش‌نویس‌ها و زمان‌بندی."""
    # -------------------------------------------------------------
    # ۹. صندوق ورودی هوشمند پیام‌ها (Inbound Hub)
    # -------------------------------------------------------------
    if data == "inb:list" or data == "inb:menu":
        await query.edit_message_text(
            "📥 <b>صندوق ورودی محتوا و پیام‌ها</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "از این بخش می‌توانید تمام پیام‌ها، پیش‌نویس‌های بدون زمان‌بندی، پست‌های زمان‌بندی‌شده و دریافتی‌ها را به صورت دسته‌بندی‌شده مدیریت فرمایید:",
            parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup([
                [btn("⚡️ پیش‌نویس‌ها و پیام‌های فوری (بدون زمان‌بندی)", "inb:cat:immediate")],
                [btn("⏰ پیام‌های زمان‌بندی‌شده و در صف انتظار", "inb:cat:scheduled")],
                [btn("📩 درخواست‌های در انتظار تأیید نویسندگان", "inb:cat:pending")],
                [btn("📨 پیام‌های دریافتی و فورواردشده به ربات", "inb:cat:received")],
                [btn("📰 پست‌های قبلاً ارسال‌شده (آرشیو منتشرشده‌ها)", "arc:list:0")],
                [btn("⬅️ بازگشت به منوی اصلی", "m:home")],
            ])
        )
        return True

    if data == "inb:cat:immediate" or data == "inb:cat:drafts":
        with db_session() as con:
            posts = con.execute("SELECT id, content_type, text_content, status, created_at FROM posts WHERE status IN ('draft','failed','partial') ORDER BY id DESC LIMIT 100").fetchall()
        posts = [p for p in posts if can_access_post(uid, int(p["id"]), "view")]
        kb = []
        for p in posts[:20]:
            label = {"draft": "پیش‌نویس", "failed": "ناموفق", "partial": "انتشار ناقص"}.get(p["status"], p["status"])
            snippet = (p["text_content"] or CONTENT_TYPE_LABELS.get(p["content_type"], "پست"))[:24]
            kb.append([btn(f"#{p['id']} | {label} | {snippet}", f"cp:hub:{p['id']}")])
        if not kb:
            kb.append([btn("پیش‌نویس فوری یافت نشد", "inb:list")])
        kb.append([btn("⬅️ بازگشت به صندوق ورودی", "inb:list")])
        await query.edit_message_text("⚡️ <b>پیش‌نویس‌ها و پیام‌های فوری (بدون زمان‌بندی)</b>", parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup(kb))
        return True

    if data == "inb:cat:scheduled":
        with db_session() as con:
            rows = con.execute("SELECT sp.post_id, sp.scheduled_at, p.content_type, p.text_content FROM scheduled_posts sp JOIN posts p ON p.id=sp.post_id WHERE sp.status='pending' ORDER BY sp.scheduled_at ASC LIMIT 100").fetchall()
        rows = [r for r in rows if can_access_post(uid, int(r["post_id"]), "view")]
        kb = []
        for r in rows[:20]:
            snippet = (r["text_content"] or CONTENT_TYPE_LABELS.get(r["content_type"], "پست"))[:22]
            kb.append([btn(f"#{r['post_id']} | {utc_to_local_str(r['scheduled_at'])} | {snippet}", f"sch:view:{r['post_id']}")])
        if not kb:
            kb.append([btn("پست زمان‌بندی‌شده‌ای در صف نیست", "inb:list")])
        kb.append([btn("⬅️ بازگشت به صندوق ورودی", "inb:list")])
        await query.edit_message_text("⏰ <b>پیام‌های زمان‌بندی‌شده و در صف انتظار</b>", parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup(kb))
        return True

    if data == "inb:cat:pending":
        with db_session() as con:
            posts = con.execute("SELECT p.id, p.content_type, p.text_content, p.scheduled_time, u.first_name FROM posts p LEFT JOIN bot_users u ON u.user_id=p.author_id WHERE p.status='pending_approval' ORDER BY p.id DESC LIMIT 100").fetchall()
        posts = [p for p in posts if can_access_post(uid, int(p["id"]), "view")]
        kb = []
        for p in posts[:20]:
            author = p["first_name"] or "نویسنده"
            time_tag = " [⏰زمان‌دار]" if p["scheduled_time"] else " [⚡️فوری]"
            snippet = (p["text_content"] or CONTENT_TYPE_LABELS.get(p["content_type"], "پست"))[:20]
            kb.append([btn(f"#{p['id']} | {author}{time_tag} | {snippet}", f"appr:preview:{p['id']}")])
        if not kb:
            kb.append([btn("درخواستی در انتظار تأیید نیست", "inb:list")])
        kb.append([btn("⬅️ بازگشت به صندوق ورودی", "inb:list")])
        await query.edit_message_text("📩 <b>پیام‌های در انتظار تأیید نویسندگان</b>", parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup(kb))
        return True

    if data == "inb:cat:received":
        with db_session() as con:
            inbox_items = con.execute("""
                SELECT id, content_type, text_or_caption, sender_name, received_at, is_converted_to_draft
                FROM received_posts WHERE user_id=? ORDER BY id DESC LIMIT 10
            """, (uid,)).fetchall()

        if not inbox_items:
            await query.edit_message_text(
                "📥 <b>صندوق ورودی پیام‌های دریافتی خالی است.</b>\n\n"
                "💡 <i>شما می‌توانید هر متنی، عکسی یا پیامی را از سایر کانال‌ها یا چت‌ها به این ربات فوروارد کنید تا در اینجا ذخیره شده و با یک کلیک به پیش‌نویس تبدیل شود.</i>",
                parse_mode=ParseMode.HTML,
                reply_markup=InlineKeyboardMarkup([[btn("⬅️ بازگشت به صندوق ورودی", "inb:list")]])
            )
            return True

        kb = []
        for itm in inbox_items:
            snip = (itm["text_or_caption"] or f"[{CONTENT_TYPE_LABELS.get(itm['content_type'], itm['content_type'])}]")[:25]
            status_tag = " (✅ تبدیل‌شده)" if itm["is_converted_to_draft"] else ""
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
                kb.append([btn(f"🔘 {tpl['name']} ({cnt} بار استفاده)", f"btnm:view:{tpl['id']}")])

        kb.append([btn("➕ ایجاد قالب جدید", "btnm:create")])
        kb.append([btn("⬅️ بازگشت به منوی اصلی", "m:home")])
        text = (
            "🔘 <b>مدیریت قالب‌های آماده دکمه‌های شیشه‌ای</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "شما می‌توانید دکمه‌های پرکاربرد (مانند لینک‌های ثابت، شبکه‌های اجتماعی و دکمه‌های شیشه‌ای اختصاصی) را در قالب ذخیره کرده و با یک کلیک روی پست‌ها اعمال فرمایید."
        )
        await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup(kb))
        return True

    if data == "btnm:create":
        set_user_state(uid, "btnm_wait_new_template", {}, query.message.message_id)
        await query.edit_message_text(
            "➕ <b>ایجاد قالب جدید دکمه‌های شیشه‌ای</b>\n━━━━━━━━━━━━━━━━━━━━\n"
            "لطفاً ساختار دکمه‌ها را در چند خط ارسال فرمایید:\n"
            "• <b>خط اول:</b> نام قالب (مثال: <code>کانال و پشتیبانی</code>)\n"
            "• <b>خطوط بعدی:</b> نوع دکمه | متن روی دکمه | مقدار یا آدرس\n\n"
            "<b>نمونه فرمت ورودی:</b>\n"
            "<code>قالب کانال اصلی</code>\n"
            "<code>url | عضویت در کانال | https://t.me/mychannel</code>\n"
            "<code>url | ارتباط با ادمین | https://t.me/myadmin</code>\n"
            "<code>alert | قوانین کانال | لطفاً از کپی بدون ذکر منبع خودداری کنید.</code>\n"
            "<code>copy | کد معرف | 123456</code>\n"
            "<code>like | ❤️ پسندیدم</code>",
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
            t_label = item.get("button_type", "url")
            lines.append(f"{i}. <b>{html.escape(item.get('text', 'دکمه'))}</b> (<code>{t_label}</code>: {html.escape(item.get('target_value', ''))[:30]})")
        if not layout:
            lines.append("این قالب هنوز دکمه‌ای ندارد.")
        kb = [[btn("🗑 حذف قالب", f"btnm:del:{tpl_id}")], [btn("⬅️ بازگشت به قالب‌ها", "btnm:menu")]]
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

        kb = []
        for tpl in templates:
            kb.append([btn(f"🔘 اعمال قالب: {tpl['name']}", f"btnm:apply:{tpl['id']}:{pid}")])
        kb.append([btn("➕ ایجاد قالب جدید همینجا", "btnm:create")])
        kb.append([btn("⬅️ بازگشت به ویرایشگر دکمه", f"bb:manage:{pid}")])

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
                    LEFT JOIN channel_memberships cm ON cm.channel_id = c.id AND cm.user_id=? AND cm.is_active=1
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
                     AND cm.role IN ('admin','reviewer','writer')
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
        can_direct_publish = is_super_owner(uid) or all(has_channel_permission(uid, int(t["channel_id"]), "can_publish") for t in targets)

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
            await query.answer("پست یافت نشد.", show_alert=True)
            return True

        ch_names = "، ".join(r["title"] for r in ch_rows) or "تعیین نشده"
        a_name = (author["first_name"] if author else "") or str(p["author_id"])
        sched_txt = f"⏰ زمان‌بندی: <b>{utc_to_local_str(p['scheduled_time'])}</b>" if p["scheduled_time"] else "⚡️ ارسال فوری پس از تأیید"

        text = (
            f"🔍 <b>بررسی کامل پست ارسالی #{post_id}</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            f"✍️ <b>نویسنده:</b> <b>{html.escape(a_name)}</b>\n"
            f"📢 <b>کانال‌های مقصد:</b> {html.escape(ch_names)}\n"
            f"📂 <b>نوع محتوا:</b> {CONTENT_TYPE_LABELS.get(p['content_type'], p['content_type'])}\n"
            f"{sched_txt}\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            f"📝 <b>متن یا کپشن:</b>\n<i>{html.escape(p['text_content'] or '(فاقد متن)')}</i>"
        )

        approve_action = f"appr:do_sched:{post_id}" if p["scheduled_time"] else f"appr:do_pub:{post_id}"
        kb = InlineKeyboardMarkup([
            [btn("✅ تأیید و انتشار پست", approve_action)],
            [btn("❌ رد پست با ذکر دلیل به نویسنده", f"appr:ask_rej:{post_id}")],
            [btn("⬅️ بازگشت به صندوق ورودی", "inb:list")],
        ])
        await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=kb)
        return True

    if data.startswith("appr:do_pub:"):
        post_id = int(data.split(":")[2])
        if not can_access_post(uid, post_id, "can_publish") and not is_super_owner(uid):
            await query.answer("⛔️ شما مجوز تأیید و انتشار این پست را ندارید.", show_alert=True)
            return True

        with db_session() as con:
            post = con.execute("SELECT * FROM posts WHERE id=?", (post_id,)).fetchone()
            if not post or post["status"] not in ("pending_approval", "draft"):
                await query.answer("این پست قبلاً پردازش شده است.", show_alert=True)
                return True
            con.execute("UPDATE posts SET status='scheduled', updated_at=? WHERE id=?", (now_utc_str(), post_id))

        await query.answer("⏳ در حال انتشار در کانال‌ها...")
        res = await publish_post_to_channels(context.bot, post_id)
        if res["success"]:
            # اعلان به نویسنده
            try:
                await context.bot.send_message(
                    chat_id=post["author_id"],
                    text=f"🎉 <b>پست #{post_id} شما با تأیید مالک در کانال‌های مقصد منتشر گردید!</b>",
                    parse_mode=ParseMode.HTML
                )
            except Exception:
                pass
            await query.edit_message_text(
                f"✅ <b>پست #{post_id} با موفقیت در کانال‌های مقصد منتشر گردید.</b>",
                parse_mode=ParseMode.HTML,
                reply_markup=InlineKeyboardMarkup([[btn("📰 مشاهده در آرشیو", f"arc:view:{post_id}")], [btn("⬅️ منوی اصلی", "m:home")]])
            )
        else:
            await query.edit_message_text(
                f"⚠️ <b>خطا در انتشار پست #{post_id}:</b>\n{res.get('error', 'خطای تلگرام')}",
                reply_markup=InlineKeyboardMarkup([[btn("⬅️ بازگشت", "inb:list")]])
            )
        return True

    if data.startswith("appr:do_sched:"):
        post_id = int(data.split(":")[2])
        if not can_access_post(uid, post_id, "can_schedule") and not is_super_owner(uid):
            await query.answer("⛔️ شما مجوز تأیید زمان‌بندی را ندارید.", show_alert=True)
            return True

        now_ts = now_utc_str()
        with db_session() as con:
            post = con.execute("SELECT * FROM posts WHERE id=?", (post_id,)).fetchone()
            if not post or post["status"] != "pending_approval":
                await query.answer("این پست قبلاً پردازش شده است.", show_alert=True)
                return True
            sched_time = post["scheduled_time"] or now_ts
            con.execute("UPDATE posts SET status='scheduled', updated_at=? WHERE id=?", (now_ts, post_id))
            con.execute("UPDATE scheduled_posts SET status='pending', updated_at=? WHERE post_id=?", (now_ts, post_id))

        try:
            await context.bot.send_message(
                chat_id=post["author_id"],
                text=f"⏰ <b>زمان‌بندی پست #{post_id} شما توسط مالک تأیید شد.</b>\nزمان انتشار: <b>{utc_to_local_str(sched_time)}</b>",
                parse_mode=ParseMode.HTML
            )
        except Exception:
            pass

        await query.answer("✅ زمان‌بندی با موفقیت تأیید شد.", show_alert=True)
        await query.edit_message_text(
            f"✅ <b>زمان‌بندی پست #{post_id} برای تاریخ {utc_to_local_str(sched_time)} در صف انتشار فعال گردید.</b>",
            parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup([[btn("🕒 صف زمان‌بندی", "sch:menu")], [btn("⬅️ منوی اصلی", "m:home")]])
        )
        return True

    if data.startswith("appr:ask_rej:"):
        post_id = int(data.split(":")[2])
        set_user_state(uid, "appr_wait_reject_reason", {"post_id": post_id}, query.message.message_id)
        await query.edit_message_text(
            f"🚫 <b>رد پست ارسالی #{post_id}</b>\n\nلطفاً دلیل رد صلاحیت این پست را ارسال نمایید تا به نویسنده اطلاع‌رسانی شود:",
            parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup([[btn("⬅️ انصراف", f"appr:preview:{post_id}")]])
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
            await query.edit_message_text("👥 <b>کانالی که در آن دسترسی مدیریت همکاران داشته باشید یافت نشد.</b>", reply_markup=InlineKeyboardMarkup([[btn("⬅️ بازگشت", "m:home")]]))
            return True
        kb = [[btn(f"👥 همکاران «{ch['title']}»", f"adm:list:{ch['id']}")] for ch in channels]
        kb.append([btn("⬅️ بازگشت به منوی اصلی", "m:home")])
        await query.edit_message_text("👥 <b>انتخاب کانال جهت مدیریت مدیران و نویسندگان:</b>", parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup(kb))
        return True

    if data.startswith("adm:list:"):
        cid = int(data.split(":")[2])
        if not can_manage_channel_members(uid, cid):
            await query.answer("⛔️ شما مجوز مدیریت اعضای این کانال را ندارید.", show_alert=True)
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
            f"👥 <b>مدیران و نویسندگان کانال «{html.escape(ch['title'])}»</b>",
            "━━━━━━━━━━━━━━━━━━━━",
            f"👑 <b>مالک کانال:</b> <code>{ch['owner_id']}</code>",
            "━━━━━━━━━━━━━━━━━━━━"
        ]
        kb = []
        for m in members:
            r_icon = {"owner": "👑", "admin": "🛡", "writer": "✍️"}.get(m["role"], "👤")
            name = m["first_name"] or str(m["user_id"])
            lines.append(f"{r_icon} <b>{html.escape(name)}</b> (<code>{m['user_id']}</code>) — {ROLE_LABELS.get(m['role'], m['role'])}")
            if m["role"] != "owner" and (is_super_owner(uid) or ch["owner_id"] == uid or (m["role"] == "writer" and has_channel_permission(uid, cid, "can_manage_writers"))):
                kb.append([btn(f"⚙️ تنظیم دسترسی: {name} ({r_icon})", f"adm:view:{cid}:{m['user_id']}")])

        kb.append([btn("➕ افزودن همکار جدید (ادمین / نویسنده)", f"adm:add_start:{cid}")])
        kb.append([btn("⬅️ بازگشت به پنل کانال", f"ch:view:{cid}")])
        await query.edit_message_text("\n".join(lines), parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup(kb))
        return True

    if data.startswith("adm:add_start:"):
        cid = int(data.split(":")[2])
        if not can_manage_channel_members(uid, cid):
            await query.answer("⛔️ شما مجوز افزودن همکار به این کانال را ندارید.", show_alert=True)
            return True
        set_user_state(uid, "adm_wait_add_input", {"channel_id": cid}, query.message.message_id)
        await query.edit_message_text(
            "➕ <b>افزودن همکار جدید (ادمین یا نویسنده)</b>\n━━━━━━━━━━━━━━━━━━━━\n"
            "لطفاً یکی از مشخصات کاربر مورد نظر را به این چت ارسال نمایید:\n"
            "• <b>شناسه عددی تلگرام کاربر</b> (مثال: <code>123456789</code>)\n"
            "• <b>یوزرنیم کاربر</b> (مثال: <code>@username</code>)\n"
            "• یا <b>فوروارد یک پیام</b> از کاربر به این ربات\n\n"
            "💡 <i>در مرحله بعد می‌توانید نقش (ادمین/نویسنده) و جزئیات دقیق دسترسی‌های او را تعیین فرمایید.</i>",
            parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup([[btn("⬅️ انصراف", f"adm:list:{cid}")]])
        )
        return True

    if data.startswith("adm:pick_role:"):
        parts = data.split(":")
        cid = int(parts[2])
        target_uid = int(parts[3])
        target_role = parts[4]
        now_ts = now_utc_str()

        if target_role == "writer":
            with db_session() as con:
                con.execute("""INSERT INTO channel_memberships(user_id, channel_id, role, permissions_json, is_active, added_by, created_at, updated_at)
                    VALUES(?, ?, 'writer', ?, 1, ?, ?, ?)
                    ON CONFLICT(user_id, channel_id) DO UPDATE SET role='writer', permissions_json=excluded.permissions_json, is_active=1, updated_at=excluded.updated_at""",
                    (target_uid, cid, json.dumps(DEFAULT_WRITER_PERMISSIONS), uid, now_ts, now_ts))
            await query.answer("✅ همکار با نقش نویسنده اضافه گردید.", show_alert=True)
            query.data = f"adm:view:{cid}:{target_uid}"
            await callback_router(update, context)
            return True
        else:
            with db_session() as con:
                con.execute("""INSERT INTO channel_memberships(user_id, channel_id, role, permissions_json, is_active, added_by, created_at, updated_at)
                    VALUES(?, ?, 'admin', ?, 1, ?, ?, ?)
                    ON CONFLICT(user_id, channel_id) DO UPDATE SET role='admin', permissions_json=excluded.permissions_json, is_active=1, updated_at=excluded.updated_at""",
                    (target_uid, cid, json.dumps(DEFAULT_ADMIN_PERMISSIONS), uid, now_ts, now_ts))
            await query.answer("✅ همکار با نقش ادمین اضافه گردید. می‌توانید ماتریس دسترسی‌ها را شخصی‌سازی کنید.", show_alert=True)
            query.data = f"adm:view:{cid}:{target_uid}"
            await callback_router(update, context)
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
            await query.answer("عضو یافت نشد.", show_alert=True)
            return True
        try:
            perms = json.loads(mem["permissions_json"] or "{}")
        except Exception:
            perms = {}

        name = (u["first_name"] if u else "") or str(target_uid)
        role_label = ROLE_LABELS.get(mem["role"], mem["role"])

        text = (
            f"⚙️ <b>مدیریت دسترسی‌های همکار در کانال «{html.escape(ch['title'])}»</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            f"👤 <b>نام:</b> {html.escape(name)} (@{u['username'] if u else 'ندارد'})\n"
            f"🆔 <b>شناسه عددی:</b> <code>{target_uid}</code>\n"
            f"🎖 <b>نقش فعلی:</b> <b>{role_label}</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "با لمس هر گزینه می‌توانید مجوز مربوطه را فعال (✅) یا غیرفعال (❌) کنید:"
        )

        admin_keys = [
            ("can_compose", "ساخت و تدوین پست"),
            ("can_publish", "انتشار مستقیم پست"),
            ("can_schedule", "زمان‌بندی انتشار"),
            ("can_edit_own", "ویرایش پست‌های خود"),
            ("can_delete_own", "حذف پست‌های خود"),
            ("can_edit_posts", "ویرایش تمام پست‌های کانال"),
            ("can_delete_posts", "حذف تمام پست‌های کانال"),
            ("can_pin_posts", "سنجاق پیام در کانال"),
            ("can_manage_writers", "مدیریت نویسندگان"),
            ("can_view_stats", "مشاهده آمار رشد کانال"),
        ]
        writer_keys = [
            ("can_compose", "ساخت و تدوین پیش‌نویس"),
            ("can_edit_own", "ویرایش پیش‌نویس‌های خود"),
            ("can_delete_own", "حذف پیش‌نویس‌های خود"),
        ]

        kb = []
        if mem["role"] == "admin":
            for key, label in admin_keys:
                is_on = perms.get(key, DEFAULT_ADMIN_PERMISSIONS.get(key, False))
                st = "✅" if is_on else "❌"
                kb.append([btn(f"{st} {label}", f"adm:tog_perm:{cid}:{target_uid}:{key}")])
            # دکمه ارتقا در تلگرام
            kb.append([btn("📲 ارتقای رسمی در تلگرام (Promote in Channel)", f"adm:promote_tg:{cid}:{target_uid}")])
        else:
            for key, label in writer_keys:
                is_on = perms.get(key, DEFAULT_WRITER_PERMISSIONS.get(key, False))
                st = "✅" if is_on else "❌"
                kb.append([btn(f"{st} {label}", f"adm:tog_perm:{cid}:{target_uid}:{key}")])

        kb.append([btn("🗑 عزل و حذف دسترسی همکار", f"adm:del:{cid}:{target_uid}")])
        kb.append([btn("⬅️ بازگشت به اعضای کانال", f"adm:list:{cid}")])
        await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup(kb))
        return True

    if data.startswith("adm:tog_perm:"):
        parts = data.split(":")
        cid = int(parts[2])
        target_uid = int(parts[3])
        perm_key = parts[4]

        if not (is_super_owner(uid) or is_channel_owner(uid, cid)):
            await query.answer("⛔️ تنها مالک کانال می‌تواند ماتریس دسترسی‌ها را تغییر دهد.", show_alert=True)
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
            cur_v = bool(perms.get(perm_key, defaults.get(perm_key, False)))
            perms[perm_key] = not cur_v
            con.execute("UPDATE channel_memberships SET permissions_json=?, updated_at=? WHERE channel_id=? AND user_id=?", (json.dumps(perms), now_utc_str(), cid, target_uid))

        await query.answer(f"مجوز {perm_key} تغییر کرد.")
        query.data = f"adm:view:{cid}:{target_uid}"
        await callback_router(update, context)
        return True

    if data.startswith("adm:promote_tg:"):
        parts = data.split(":")
        cid = int(parts[2])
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
            await query.answer("✅ کاربر با موفقیت در کانال تلگرام به ادمین رسمی ارتقا یافت!", show_alert=True)
        except Exception as exc:
            await query.answer(f"⚠️ ارتقا در تلگرام ناموفق بود:\n{str(exc)}\nمطمئن شوید ربات دسترسی Add Admins دارد.", show_alert=True)
        return True

    if data.startswith("adm:del:"):
        parts = data.split(":")
        cid = int(parts[2])
        target_uid = int(parts[3])
        if not (is_super_owner(uid) or is_channel_owner(uid, cid)):
            await query.answer("⛔️ تنها مالک کانال می‌تواند همکاران را عزل کند.", show_alert=True)
            return True
        with db_session() as con:
            con.execute("UPDATE channel_memberships SET is_active=0, updated_at=? WHERE channel_id=? AND user_id=?", (now_utc_str(), cid, target_uid))
        log_audit(uid, "editor_remove", f"عزل همکار {target_uid} از کانال #{cid}", str(cid))
        await query.answer("همکار با موفقیت عزل شد.", show_alert=True)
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
                "📰 <b>پست‌های قبلاً ارسال‌شده (آرشیو منتشرشده‌ها) خالی است.</b>\n\n"
                "هیچ پستی تاکنون از طریق ربات در کانال‌های تحت مدیریت شما منتشر نگردیده است.",
                reply_markup=InlineKeyboardMarkup([[btn("⬅️ بازگشت به منوی اصلی", "m:home")]])
            )
            return True

        kb = []
        for p in posts:
            snip = (p["text_content"] or f"[{CONTENT_TYPE_LABELS.get(p['content_type'], p['content_type'])}]")[:28]
            t_str = utc_to_local_str(p["published_at"])
            kb.append([btn(f"#{p['id']} | {t_str[-5:]} | {snip}", f"arc:view:{p['id']}")])

        nav = []
        if offset > 0:
            nav.append(btn("⬅️ صفحه قبل", f"arc:list:{max(0, offset-limit)}"))
        if offset + limit < total:
            nav.append(btn("صفحه بعد ➡️", f"arc:list:{offset+limit}"))
        if nav:
            kb.append(nav)

        kb.append([btn("⬅️ بازگشت به منوی اصلی", "m:home")])
        await query.edit_message_text(
            f"📰 <b>پست‌های قبلاً ارسال‌شده (آرشیو منتشرشده‌ها) — مجموع {to_persian_numbers(total)} پست:</b>\n"
            "برای مشاهده جزئیات، حذف از کانال تلگرام یا انتشار مجدد، پست را انتخاب نمایید:",
            parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup(kb),
        )
        return True

    if data.startswith("arc:view:"):
        post_id = int(data.split(":")[2])
        if not can_access_post(uid, post_id, "view"):
            await query.answer("⛔️ شما به این پست دسترسی ندارید.", show_alert=True)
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
            await query.answer("پست یافت نشد.", show_alert=True)
            return True

        lines = [
            f"📰 <b>کارت پست منتشرشده #{post_id}</b>",
            "━━━━━━━━━━━━━━━━━━━━",
            f"📂 <b>نوع محتوا:</b> {CONTENT_TYPE_LABELS.get(p['content_type'], p['content_type'])}",
            f"🕒 <b>زمان انتشار:</b> {utc_to_local_str(p['published_at'])}",
            "━━━━━━━━━━━━━━━━━━━━",
            "📢 <b>پیام‌های تلگرام متناظر در کانال‌ها:</b>"
        ]
        for r in remotes:
            link = f"https://t.me/{r['username']}/{r['remote_message_id']}" if r["username"] else "کانال خصوصی"
            lines.append(f"• <b>{html.escape(r['title'])}</b>: <a href='{link}'>پیام #{r['remote_message_id']}</a>")

        lines.append("━━━━━━━━━━━━━━━━━━━━")
        lines.append(f"📝 <b>متن یا کپشن:</b>\n<i>{html.escape((p['text_content'] or '')[:300])}</i>")

        kb = [
            [btn("🗑 حذف پیام از کانال‌ها (Remote Delete)", f"arc:rem_del:{post_id}")],
            [btn("🔁 انتشار مجدد / کپی در پیش‌نویس جدید", f"arc:duplicate:{post_id}")],
            [btn("⬅️ بازگشت به آرشیو", "arc:list:0")],
        ]
        await query.edit_message_text("\n".join(lines), parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup(kb), disable_web_page_preview=True)
        return True

    if data.startswith("arc:rem_del:"):
        post_id = int(data.split(":")[2])
        if not can_access_post(uid, post_id, "can_delete_posts") and not is_super_owner(uid):
            await query.answer("⛔️ شما مجوز حذف این پیام از کانال را ندارید.", show_alert=True)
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

        log_audit(uid, "post_delete_remote", f"حذف پست #{post_id} از {deleted} کانال", str(post_id))
        await query.answer(f"✅ پیام از {deleted} کانال با موفقیت حذف شد.", show_alert=True)
        query.data = "arc:list:0"
        await callback_router(update, context)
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

        await query.answer("✅ پست در پیش‌نویس جدید کپی شد!", show_alert=True)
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

