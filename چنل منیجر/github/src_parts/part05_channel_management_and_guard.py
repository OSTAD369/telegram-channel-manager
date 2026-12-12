# -*- coding: utf-8 -*-
"""
Part 05: Channel Lifecycle Management, Anti-Privilege Escalation & Fast-Ban Guard.
"""

def add_or_update_channel(info: Dict[str, Any], requester_id: int) -> int:
    """
    ثبت یا به‌روزرسانی کانال در دیتابیس با حفظ دقیق مالکیت و پیشگیری از ارتقای ناخواسته دسترسی.
    مالکیت فقط در صورتی تنظیم یا تغییر می‌کند که احراز هویت سازنده (Creator) رسماً تأیید شده باشد.
    """
    chat_id = info["chat_id"]
    title = info.get("title", "کانال بدون عنوان")
    username = info.get("username")
    member_count = info.get("member_count", 0)
    disc_id = info.get("discussion_chat_id")
    can_post = 1 if info.get("can_post", True) else 0
    can_edit = 1 if info.get("can_edit", True) else 0
    can_del = 1 if info.get("can_delete", True) else 0
    can_pin = 1 if info.get("can_pin", True) else 0
    is_creator = info.get("requester_is_creator", False)
    creator_id = info.get("channel_creator_id")
    now_ts = now_utc_str()

    with db_session() as con:
        ch = con.execute("SELECT id, owner_id FROM channels WHERE chat_id=?", (chat_id,)).fetchone()
        if ch:
            cid = int(ch["id"])
            current_owner = ch["owner_id"]
            # اگر کانال مالک نداشته باشد یا سازنده تأییدشده جدید متصل شده باشد
            new_owner = current_owner
            if is_creator and creator_id:
                new_owner = creator_id
            elif current_owner is None and requester_id > 0:
                new_owner = requester_id

            con.execute("""
                UPDATE channels
                SET title=?, username=?, member_count=?, discussion_chat_id=?,
                    can_post=?, can_edit=?, can_delete=?, can_pin=?,
                    owner_id=?, is_active=1
                WHERE id=?
            """, (title, username, member_count, disc_id, can_post, can_edit, can_del, can_pin, new_owner, cid))
            return cid
        else:
            # ایجاد کانال جدید
            initial_owner = creator_id if (is_creator and creator_id) else requester_id
            cur = con.execute("""
                INSERT INTO channels(chat_id, title, username, owner_id, is_active,
                                    can_post, can_edit, can_delete, can_pin,
                                    member_count, discussion_chat_id, created_at)
                VALUES(?, ?, ?, ?, 1, ?, ?, ?, ?, ?, ?, ?)
            """, (chat_id, title, username, initial_owner, can_post, can_edit, can_del, can_pin, member_count, disc_id, now_ts))
            cid = cur.lastrowid

            # ایجاد تنظیمات پیش‌فرض کانال
            con.execute("INSERT OR IGNORE INTO channel_settings(channel_id) VALUES(?)", (cid,))
            # ایجاد تنظیمات گارد ضداسپم و بن سریع
            con.execute("INSERT OR IGNORE INTO admin_security_rules(channel_id) VALUES(?)", (cid,))
            return cid

def update_channel_health(info: Dict[str, Any]) -> None:
    """
    به‌روزرسانی سلامت فنی و مشخصات فراداده‌ای کانال.
    این تابع تحت هیچ شرایطی فیلد owner_id را دستکاری نمی‌کند تا نفوذ از طریق هلث‌چک غیرممکن باشد.
    """
    chat_id = info["chat_id"]
    with db_session() as con:
        con.execute("""
            UPDATE channels
            SET title=?, username=?, member_count=?, discussion_chat_id=?,
                can_post=?, can_edit=?, can_delete=?, can_pin=?, is_active=1
            WHERE chat_id=?
        """, (
            info.get("title", ""),
            info.get("username"),
            info.get("member_count", 0),
            info.get("discussion_chat_id"),
            1 if info.get("can_post", True) else 0,
            1 if info.get("can_edit", True) else 0,
            1 if info.get("can_delete", True) else 0,
            1 if info.get("can_pin", True) else 0,
            chat_id
        ))

# =================================================================================
#                       گارد امنیتی و ضدسوءاستفاده اعضا (Fast-Ban Guard)
# =================================================================================

async def handle_chat_member_guard(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """
    شنود لحظه‌ای رویدادهای تغییر وضعیت اعضا در کانال جهت شناسایی و خنثی‌سازی حملات Fast-Ban.
    رویدادهای مربوط به خود ربات (my_chat_member) و تغییرات اعمال‌شده توسط سازنده/مالک کانال
    به طور قطعی مستثنی شده و مورد اقدام تدافعی قرار نمی‌گیرند.
    """
    # ۱. تفکیک رویداد تغییر وضعیت خود ربات از تغییر وضعیت سایر اعضا
    if update.my_chat_member is not None:
        # وضعیت دسترسی‌های خود ربات تغییر کرده است
        my_cmu = update.my_chat_member
        chat = my_cmu.chat
        if chat.type != ChatType.CHANNEL:
            return
        new_status = my_cmu.new_chat_member.status
        with db_session() as con:
            if new_status in (ChatMemberStatus.LEFT, ChatMemberStatus.BANNED):
                con.execute("UPDATE channels SET is_active=0 WHERE chat_id=?", (chat.id,))
                logger.warning("Bot was removed or banned from channel %s (%s). Channel marked inactive.", chat.title, chat.id)
            elif new_status == ChatMemberStatus.ADMINISTRATOR:
                con.execute("UPDATE channels SET is_active=1 WHERE chat_id=?", (chat.id,))
        return

    cmu: Optional[ChatMemberUpdated] = update.chat_member
    if not cmu:
        return

    chat = cmu.chat
    if chat.type != ChatType.CHANNEL:
        return

    old_status = cmu.old_chat_member.status if cmu.old_chat_member else None
    new_status = cmu.new_chat_member.status if cmu.new_chat_member else None
    actor = cmu.from_user
    if not actor:
        return

    actor_id = actor.id

    # ۲. استثنای فوری مالک سراسری بدون کوئری دیتابیس
    if is_owner(actor_id):
        return

    # فقط در صورت اخراج/بن شدن یک عضو
    if new_status == ChatMemberStatus.BANNED and old_status != ChatMemberStatus.BANNED:
        with db_session() as con:
            ch_row = con.execute("SELECT id, title, owner_id FROM channels WHERE chat_id=?", (chat.id,)).fetchone()
            if not ch_row:
                return
            cid = ch_row["id"]
            owner_id = ch_row["owner_id"]

            # ۳. استثنای قطعی سازنده و مالک تأییدشده کانال (Creator Exemption)
            # سازنده کانال هرگز ادمین خرابکار تلقی نمی‌شود و هیچ تماسی با تلگرام گرفته نمی‌شود.
            if owner_id is not None and actor_id == int(owner_id):
                return

            now_ts = now_utc_str()
            now_dt = now_utc()
            target_user_id = cmu.new_chat_member.user.id if (cmu.new_chat_member and cmu.new_chat_member.user) else 0

            # ثبت رویداد بن در دیتابیس
            con.execute("""
                INSERT INTO admin_ban_events(channel_id, admin_user_id, target_user_id, action_type, created_at)
                VALUES(?, ?, ?, 'ban', ?)
            """, (cid, actor_id, target_user_id, now_ts))

            rule = con.execute("SELECT * FROM admin_security_rules WHERE channel_id=?", (cid,)).fetchone()
            if not rule or not rule["is_guard_active"]:
                return

            limit = rule["max_bans_limit"]
            window_sec = rule["window_seconds"]
            auto_demote = rule["auto_demote_enabled"]

            # بررسی تعداد اخراج‌های اخیر توسط این ادمین در پنجره زمانی
            cutoff = (now_dt - datetime.timedelta(seconds=window_sec)).strftime("%Y-%m-%d %H:%M:%S")
            ban_count = con.execute("""
                SELECT COUNT(*) FROM admin_ban_events
                WHERE channel_id=? AND admin_user_id=? AND created_at >= ?
            """, (cid, actor_id, cutoff)).fetchone()[0]

            if ban_count >= limit:
                # بحران امنیتی: رفتار Fast-Ban شناسایی شد!
                incident_desc = f"ادمین {actor_id} تعداد {ban_count} عضو را در بازه {window_sec} ثانیه بن کرد!"
                con.execute("""
                    INSERT INTO security_incidents(channel_id, admin_user_id, incident_type, actions_taken, created_at)
                    VALUES(?, ?, 'fast_ban_detected', ?, ?)
                """, (cid, actor_id, incident_desc, now_ts))

                if auto_demote:
                    try:
                        # خلع ید ادمین از طریق API رسمی تلگرام
                        await context.bot.promote_chat_member(
                            chat_id=chat.id,
                            user_id=actor_id,
                            can_change_info=False,
                            can_post_messages=False,
                            can_edit_messages=False,
                            can_delete_messages=False,
                            can_invite_users=False,
                            can_restrict_members=False,
                            can_pin_messages=False,
                            can_promote_members=False
                        )
                        logger.warning("Auto-demoted rogue admin %s in channel %s (%s).", actor_id, chat.title, chat.id)
                    except Exception as exc:
                        logger.error("Failed to auto-demote rogue admin %s: %s", actor_id, exc)

                # اطلاع‌رسانی به مالک کانال و مالک سراسری
                alert_text = (
                    f"🚨 <b>هشدار امنیتی آنی: رفتار خرابکارانه Fast-Ban!</b>\n"
                    f"━━━━━━━━━━━━━━━━━━━━\n"
                    f"📢 <b>کانال:</b> {chat.title}\n"
                    f"👤 <b>شناسه ادمین متخلف:</b> <code>{actor_id}</code>\n"
                    f"⚡️ <b>تعداد بن در {window_sec} ثانیه:</b> {to_persian_numbers(ban_count)}\n"
                    f"🛡 <b>اقدام سیستم:</b> {'اختیارات ادمین سلب شد.' if auto_demote else 'فقط ثبت گزارش شد.'}"
                )
                recipients = set()
                if owner_id:
                    recipients.add(int(owner_id))
                if OWNER_ID > 0:
                    recipients.add(OWNER_ID)

                for r_uid in recipients:
                    try:
                        await context.bot.send_message(chat_id=r_uid, text=alert_text, parse_mode=ParseMode.HTML)
                    except Exception:
                        pass
