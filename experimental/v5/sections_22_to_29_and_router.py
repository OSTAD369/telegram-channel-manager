# -*- coding: utf-8 -*-
"""
New Callback Sections 22..29 and Central Zero-Trust Callback Router.
"""

async def _handle_callback_section_22_calendar(update: Update, context: ContextTypes.DEFAULT_TYPE, query: CallbackQuery, uid: int, data: str, role: str, user) -> bool:
    """Isolated callback section: ۲۲. تقویم محتوایی شمسی (Editorial Calendar Hub)."""
    if not data.startswith("cal:"):
        return False

    parts = data.split(":")
    action = parts[1] if len(parts) > 1 else "menu"

    if action == "menu":
        loc_now = utc_to_local_dt(now_utc())
        jy, jm, jd = gregorian_to_jalali(loc_now.year, loc_now.month, loc_now.day)
        kb = build_jalali_calendar_keyboard(jy, jm, uid)
        text = (
            "📅 <b>تقویم جامع محتوایی و برنامه‌ریزی انتشار (خورشیدی)</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "در این بخش می‌توانید وضعیت انتشار، پست‌های برنامه‌ریزی‌شده و روزهای خالی را به تفکیک تقویم شمسی مشاهده و مدیریت فرمایید.\n\n"
            "🟢 <b>نشانگر سبز:</b> دارای پست‌های منتشرشده\n"
            "🕒 <b>نشانگر ساعت:</b> دارای پست در صف زمان‌بندی\n\n"
            "👇 روز مورد نظر خود را از تقویم زیر انتخاب کنید:"
        )
        await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=kb)
        return True

    if action == "month" and len(parts) >= 4:
        y, m = int(parts[2]), int(parts[3])
        kb = build_jalali_calendar_keyboard(y, m, uid)
        text = (
            f"📅 <b>تقویم محتوایی ماه {jalali_month_name(m)} {to_persian_numbers(y)}</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "برای مشاهده جزئیات پست‌ها و صف انتشار، روی هر روز کلیک فرمایید:"
        )
        await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=kb)
        return True

    if action == "day" and len(parts) >= 5:
        y, m, d = int(parts[2]), int(parts[3]), int(parts[4])
        text, kb = get_calendar_day_summary(y, m, d, uid)
        await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=kb)
        return True

    return False

async def _handle_callback_section_23_recurring(update: Update, context: ContextTypes.DEFAULT_TYPE, query: CallbackQuery, uid: int, data: str, role: str, user) -> bool:
    """Isolated callback section: ۲۳. پست‌های تکرارشونده و دوره‌ای (Recurring Posts Hub)."""
    if not data.startswith("rec:"):
        return False

    parts = data.split(":")
    action = parts[1] if len(parts) > 1 else "menu"

    if action == "menu":
        rules = list_recurring_rules(uid)
        text = (
            "🔄 <b>مدیریت پست‌های تکرارشونده و دوره‌ای (Recurring Rules)</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "شما می‌توانید پست‌های ثابت، تبلیغاتی، اذان، یادآوری یا اخبار را تنظیم کنید تا در فواصل مشخص (روزانه، هفتگی، هر X ساعت) به طور کاملاً خودکار بازتولید و منتشر شوند.\n\n"
            f"تعداد قوانین فعال شما: {to_persian_numbers(len(rules))}"
        )
        kb = [
            [btn("➕ ساخت قانون تناوب جدید", "rec:add")],
            [btn("📋 فهرست و وضعیت قوانین", "rec:list")],
            back_to_home_button()
        ]
        await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup(kb))
        return True

    if action == "list":
        rules = list_recurring_rules(uid)
        if not rules:
            await query.answer("هنوز هیچ قانون تناوبی ثبت نشده است.", show_alert=True)
            return True
        text = "📋 <b>فهرست قوانین انتشار دوره‌ای:</b>\n━━━━━━━━━━━━━━━━━━━━\n"
        kb = []
        for r in rules:
            st = "فعال ✅" if r["is_active"] else "غیرفعال ⏸"
            text += f"• <b>{r['title']}</b> | نوع: {r['recurrence_type']} | وضعیت: {st}\n"
            text += f"  نوبت بعدی: {utc_to_local_str(r['next_run_at'])}\n"
            tog_text = "⏸ توقف" if r["is_active"] else "▶️ فعال‌سازی"
            kb.append([btn(f"{r['title']} ({tog_text})", f"rec:toggle:{r['id']}"), btn("🗑 حذف", f"rec:del:{r['id']}")])
        kb.append([btn("🔙 بازگشت به هاب تناوب", "rec:menu")])
        kb.append(back_to_home_button())
        await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup(kb))
        return True

    if action == "toggle" and len(parts) >= 3:
        rid = int(parts[2])
        toggle_recurring_rule(rid, uid)
        await query.answer("وضعیت قانون با موفقیت تغییر یافت.")
        return await _handle_callback_section_23_recurring(update, context, query, uid, "rec:list", role, user)

    if action == "del" and len(parts) >= 3:
        rid = int(parts[2])
        delete_recurring_rule(rid, uid)
        await query.answer("قانون تناوب حذف شد.")
        return await _handle_callback_section_23_recurring(update, context, query, uid, "rec:list", role, user)

    if action == "add":
        set_user_state(uid, "rec_wait_title", {}, query.message.message_id)
        text = (
            "➕ <b>ساخت قانون پست تکرارشونده</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "لطفاً یک <b>عنوان کوتاه</b> برای این قانون ارسال فرمایید (مثال: پست صبحگاهی، پیام شبانگاهی):"
        )
        await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup([back_to_home_button()]))
        return True

    return False

async def _handle_callback_section_24_library(update: Update, context: ContextTypes.DEFAULT_TYPE, query: CallbackQuery, uid: int, data: str, role: str, user) -> bool:
    """Isolated callback section: ۲۴. کتابخانه محتوا و دارایی‌های رسانه‌ای (Content Library Hub)."""
    if not data.startswith("lib:") and data != "cp:lib_save":
        return False

    parts = data.split(":")
    action = parts[1] if len(parts) > 1 else "menu"

    if action == "menu":
        items = list_library_items(uid)
        text = (
            "📦 <b>کتابخانه محتوا و دارایی‌های رسانه‌ای (Content Library)</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "در این بخش می‌توانید متن‌ها، تصاویر، گیف‌ها و ویدیوهای پرکاربرد را ذخیره فرمایید تا هر زمان با یک کلیک در استودیو بارگذاری شوند.\n\n"
            f"تعداد دارایی‌های ذخیره‌شده: {to_persian_numbers(len(items))}"
        )
        kb = [
            [btn("➕ افزودن آیتم جدید به کتابخانه", "lib:add")],
            [btn("📁 مشاهده و انتخاب از کتابخانه", "lib:list:all")],
            back_to_home_button()
        ]
        await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup(kb))
        return True

    if action == "list":
        items = list_library_items(uid)
        if not items:
            await query.answer("کتابخانه محتوا در حال حاضر خالی است.", show_alert=True)
            return True
        text = "📁 <b>آیتم‌های ذخیره‌شده در کتابخانه محتوا:</b>\n━━━━━━━━━━━━━━━━━━━━\n"
        kb = []
        for it in items[:15]:
            snippet = (it["title"] or it["text_content"] or "بدون عنوان")[:30]
            kb.append([
                btn(f"📄 {snippet}", f"lib:view:{it['id']}"),
                btn("🗑", f"lib:del:{it['id']}")
            ])
        kb.append([btn("🔙 بازگشت به کتابخانه", "lib:menu")])
        kb.append(back_to_home_button())
        await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup(kb))
        return True

    if action == "view" and len(parts) >= 3:
        it_id = int(parts[2])
        it = get_library_item(it_id)
        if not it:
            await query.answer("آیتم یافت نشد.", show_alert=True)
            return True
        text = (
            f"📄 <b>عنوان:</b> {it['title']}\n"
            f"🏷 <b>دسته‌بندی:</b> {it['category']}\n"
            f"📌 <b>نوع رسانه:</b> {it['content_type']}\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            f"{it['text_content'] or 'بدون متن'}\n"
        )
        kb = [
            [btn("✍️ ایجاد پیش‌نویس با این محتوا", f"lib:use:{it['id']}")],
            [btn("🔙 بازگشت به فهرست", "lib:list:all")],
            back_to_home_button()
        ]
        await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup(kb))
        return True

    if action == "use" and len(parts) >= 3:
        it_id = int(parts[2])
        draft_id = create_or_get_draft(uid)
        apply_library_item_to_post(it_id, draft_id)
        await query.answer("محتوای کتابخانه به پیش‌نویس منتقل شد!")
        # انتقال به استودیو
        return await _handle_callback_section_11(update, context, query, uid, f"cp:start_for:{draft_id}", role, user)

    if action == "del" and len(parts) >= 3:
        it_id = int(parts[2])
        delete_library_item(it_id, uid)
        await query.answer("آیتم با موفقیت حذف گردید.")
        return await _handle_callback_section_24_library(update, context, query, uid, "lib:list:all", role, user)

    if action == "add":
        set_user_state(uid, "lib_wait_content", {}, query.message.message_id)
        text = (
            "➕ <b>افزودن محتوا به کتابخانه</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "لطفاً متن، تصویر یا سندی که مایلید در کتابخانه ذخیره شود را ارسال فرمایید:"
        )
        await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup([back_to_home_button()]))
        return True

    return False

async def _handle_callback_section_25_campaigns(update: Update, context: ContextTypes.DEFAULT_TYPE, query: CallbackQuery, uid: int, data: str, role: str, user) -> bool:
    """Isolated callback section: ۲۵. مدیریت کمپین‌ها و ردگیری اهداف (Campaigns Hub)."""
    if not data.startswith("camp:"):
        return False

    parts = data.split(":")
    action = parts[1] if len(parts) > 1 else "menu"

    if action == "menu":
        camps = list_campaigns(uid)
        text = (
            "🎯 <b>مدیریت کمپین‌های محتوایی و تبلیغاتی (Campaigns Hub)</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "پست‌های مرتبط با یک موضوع یا جشنواره را در قالب یک کمپین دسته‌بندی کنید و آمار تجمیعی بازدید، کلیک دکمه‌ها و تعامل را در یک نگاه ارزیابی فرمایید.\n\n"
            f"تعداد کمپین‌های تعریف‌شده: {to_persian_numbers(len(camps))}"
        )
        kb = [
            [btn("➕ تعریف کمپین جدید", "camp:add")],
            [btn("📋 فهرست و آمار کمپین‌ها", "camp:list")],
            back_to_home_button()
        ]
        await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup(kb))
        return True

    if action == "list":
        camps = list_campaigns(uid)
        if not camps:
            await query.answer("کمپینی ثبت نشده است.", show_alert=True)
            return True
        text = "🎯 <b>فهرست کمپین‌های شما:</b>\n━━━━━━━━━━━━━━━━━━━━\n"
        kb = []
        for c in camps:
            kb.append([btn(f"📊 {c['title']} ({c['status']})", f"camp:stats:{c['id']}")])
        kb.append([btn("🔙 بازگشت به هاب کمپین", "camp:menu")])
        kb.append(back_to_home_button())
        await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup(kb))
        return True

    if action == "stats" and len(parts) >= 3:
        cid = int(parts[2])
        st = get_campaign_stats(cid)
        if not st.get("ok"):
            await query.answer("اطلاعات کمپین یافت نشد.", show_alert=True)
            return True
        text = (
            f"🎯 <b>گزارش آماری کمپین: {st['title']}</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            f"📝 <b>توضیحات:</b> {st['description'] or 'ندارد'}\n"
            f"🟢 <b>وضعیت:</b> {st['status']}\n"
            f"📦 <b>کل پست‌های کمپین:</b> {to_persian_numbers(st['total_posts'])}\n"
            f"🚀 <b>پست‌های منتشرشده:</b> {to_persian_numbers(st['published_posts'])}\n"
            f"🔘 <b>مجموع کلیک روی دکمه‌ها:</b> {to_persian_numbers(st['total_clicks'])}\n"
            f"❤️ <b>مجموع لایک‌های دریافتی:</b> {to_persian_numbers(st['total_likes'])}\n"
        )
        kb = [
            [btn("🔙 بازگشت به فهرست کمپین‌ها", "camp:list")],
            back_to_home_button()
        ]
        await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup(kb))
        return True

    if action == "add":
        set_user_state(uid, "camp_wait_title", {}, query.message.message_id)
        text = "➕ <b>تعریف کمپین جدید</b>\n━━━━━━━━━━━━━━━━━━━━\nنام کمپین را ارسال فرمایید (مثال: جشنواره نوروز، کمپین تخفیف یلدا):"
        await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup([back_to_home_button()]))
        return True

    return False

async def _handle_callback_section_26_reviewer(update: Update, context: ContextTypes.DEFAULT_TYPE, query: CallbackQuery, uid: int, data: str, role: str, user) -> bool:
    """Isolated callback section: ۲۶. کارتابل بازبین محتوا و گردش کار بررسی (Reviewer Queue)."""
    if not data.startswith("rev:"):
        return False

    parts = data.split(":")
    action = parts[1] if len(parts) > 1 else "queue"

    if action == "queue":
        pending = get_pending_approvals(uid)
        text = (
            "🔍 <b>کارتابل بازبینی و تأیید پیش‌نویس‌ها (Review Queue)</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "پست‌های زیر توسط نویسندگان ارسال شده و در انتظار بررسی و تأیید نهایی جهت انتشار هستند:\n\n"
            f"تعداد موارد در انتظار: {to_persian_numbers(len(pending))}\n"
        )
        kb = []
        for p in pending:
            snip = (p["text_content"] or "بدون متن")[:25]
            author = p["author_name"] or p["author_username"] or str(p["author_id"])
            kb.append([btn(f"📝 #{p['id']} از {author}: {snip}...", f"rev:view:{p['id']}")])
        kb.append(back_to_home_button())
        await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup(kb))
        return True

    if action == "view" and len(parts) >= 3:
        pid = int(parts[2])
        with db_session() as con:
            p = con.execute("SELECT * FROM posts WHERE id=?", (pid,)).fetchone()
        if not p:
            await query.answer("پست یافت نشد.", show_alert=True)
            return True
        text = (
            f"🔍 <b>بررسی پست شناسه #{p['id']}</b>\n"
            f"👤 <b>نویسنده:</b> <code>{p['author_id']}</code>\n"
            f"🕒 <b>تاریخ ایجاد:</b> {utc_to_local_str(p['created_at'])}\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            f"{p['text_content'] or 'بدون متن'}\n"
        )
        kb = [
            [btn("✅ تأیید برای انتشار", f"rev:approve:{pid}"), btn("❌ رد پست", f"rev:reject:{pid}")],
            [btn("🔙 بازگشت به صف بازبینی", "rev:queue")],
            back_to_home_button()
        ]
        await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup(kb))
        return True

    if action == "approve" and len(parts) >= 3:
        pid = int(parts[2])
        approve_post(pid, uid)
        await query.answer("پست تأیید شد و به وضعیت آماده انتشار تغییر یافت.")
        return await _handle_callback_section_26_reviewer(update, context, query, uid, "rev:queue", role, user)

    if action == "reject" and len(parts) >= 3:
        pid = int(parts[2])
        set_user_state(uid, "rev_wait_reject_reason", {"post_id": pid}, query.message.message_id)
        await query.edit_message_text(
            f"❌ <b>رد پیش‌نویس #{pid}</b>\n━━━━━━━━━━━━━━━━━━━━\nلطفاً علت رد شدن یا دستورالعمل ویرایش را برای نویسنده ارسال فرمایید:",
            parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup([[btn("🔙 انصراف", "rev:queue")]])
        )
        return True

    return False

async def _handle_callback_section_27_analytics(update: Update, context: ContextTypes.DEFAULT_TYPE, query: CallbackQuery, uid: int, data: str, role: str, user) -> bool:
    """Isolated callback section: ۲۷. آمار تحلیلی و عملکرد کانال‌ها (Analytics Hub)."""
    if not data.startswith("stat:"):
        return False

    parts = data.split(":")
    action = parts[1] if len(parts) > 1 else "menu"

    if action == "menu":
        cids = get_user_channel_ids(uid)
        if not cids:
            await query.answer("شما به هیچ کانالی دسترسی ندارید.", show_alert=True)
            return True
        text = (
            "📊 <b>آمار و تحلیل عملکرد کانال‌ها (Analytics Hub)</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "کانال مورد نظر را جهت دریافت آمار تفصیلی، ساعات اوج انتشار و تعاملات انتخاب فرمایید:"
        )
        kb = []
        with db_session() as con:
            for cid in cids:
                ch = con.execute("SELECT id, title FROM channels WHERE id=?", (cid,)).fetchone()
                if ch:
                    kb.append([btn(f"📢 {ch['title']}", f"stat:ch:{ch['id']}")])
        kb.append(back_to_home_button())
        await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup(kb))
        return True

    if action == "ch" and len(parts) >= 3:
        cid = int(parts[2])
        rep_text = generate_performance_report_text(cid)
        kb = [
            [btn("🔙 انتخاب کانال دیگر", "stat:menu")],
            back_to_home_button()
        ]
        await query.edit_message_text(rep_text, parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup(kb))
        return True

    return False

async def _handle_callback_section_28_rss(update: Update, context: ContextTypes.DEFAULT_TYPE, query: CallbackQuery, uid: int, data: str, role: str, user) -> bool:
    """Isolated callback section: ۲۸. خبرخوان و اتوماسیون RSS / Atom."""
    if not data.startswith("rss:"):
        return False

    parts = data.split(":")
    action = parts[1] if len(parts) > 1 else "menu"

    if action == "menu":
        feeds = list_rss_feeds(uid)
        text = (
            "📡 <b>خبرخوان و اتوماسیون انتشار RSS / Atom</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "با اتصال فید سایت‌های خبری، وبلاگ‌ها و خبرگزاری‌ها، به محض انتشار مطلب جدید، پست به صورت خودکار فرمت‌بندی شده و به کانال یا صندوق ورودی ارسال می‌گردد.\n\n"
            f"تعداد فیدهای متصل: {to_persian_numbers(len(feeds))}"
        )
        kb = [
            [btn("➕ اتصال فید RSS جدید", "rss:add")],
            [btn("📋 فهرست فیدهای متصل", "rss:list")],
            back_to_home_button()
        ]
        await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup(kb))
        return True

    if action == "list":
        feeds = list_rss_feeds(uid)
        if not feeds:
            await query.answer("هیچ فیدی متصل نیست.", show_alert=True)
            return True
        text = "📡 <b>فهرست منابع RSS متصل:</b>\n━━━━━━━━━━━━━━━━━━━━\n"
        kb = []
        for f in feeds:
            auto_str = "انتشار مستقیم" if f["auto_publish"] else "به صندوق ورودی"
            text += f"• <b>{f['title']}</b>\n  🔗 <code>{f['url']}</code>\n  حالت: {auto_str}\n"
            kb.append([btn(f"🗑 حذف {f['title']}", f"rss:del:{f['id']}")])
        kb.append([btn("🔙 بازگشت به هاب RSS", "rss:menu")])
        kb.append(back_to_home_button())
        await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup(kb))
        return True

    if action == "del" and len(parts) >= 3:
        fid = int(parts[2])
        delete_rss_feed(fid, uid)
        await query.answer("فید با موفقیت حذف گردید.")
        return await _handle_callback_section_28_rss(update, context, query, uid, "rss:list", role, user)

    if action == "add":
        set_user_state(uid, "rss_wait_url", {}, query.message.message_id)
        text = "➕ <b>اتصال فید RSS جدید</b>\n━━━━━━━━━━━━━━━━━━━━\nلطفاً لینک مستقیم فید RSS یا Atom را ارسال فرمایید (مانند https://example.com/rss):"
        await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup([back_to_home_button()]))
        return True

    return False

async def _handle_callback_section_29_ai(update: Update, context: ContextTypes.DEFAULT_TYPE, query: CallbackQuery, uid: int, data: str, role: str, user) -> bool:
    """Isolated callback section: ۲۹. دستیار هوش مصنوعی محتوا (AI Content Assistant)."""
    if not data.startswith("ai:") and data != "cp:ai_assist":
        return False

    parts = data.split(":")
    action = parts[1] if len(parts) > 1 else "menu"
    pid = int(parts[2]) if len(parts) >= 3 else 0

    if data.startswith("cp:ai_assist"):
        pid = int(data.split(":")[2])
        text = (
            f"🤖 <b>دستیار هوش مصنوعی برای پست #{pid}</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "خدمت مورد نظر را انتخاب نمایید تا محتوای پست به صورت آنی بهینه‌سازی گردد:"
        )
        kb = [
            [btn("✍️ بازنویسی جذاب و ژورنالیستی", f"ai:rewrite:{pid}"), btn("🔍 اصلاح گرامر و نیم‌فاصله‌ها", f"ai:grammar:{pid}")],
            [btn("🎯 پیشنهاد ۵ تیتر جذاب", f"ai:headline:{pid}"), btn("🏷 استخراج هشتگ‌های پرکاربرد", f"ai:hashtags:{pid}")],
            [btn("🔙 بازگشت به استودیو", f"cp:start_for:{pid}")],
            back_to_home_button()
        ]
        await query.edit_message_text(text, parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup(kb))
        return True

    if action in ("rewrite", "grammar", "headline", "hashtags") and pid > 0:
        with db_session() as con:
            p = con.execute("SELECT text_content FROM posts WHERE id=?", (pid,)).fetchone()
        raw_text = p["text_content"] if p else ""
        if not raw_text:
            await query.answer("پست فاقد متن است؛ ابتدا متنی بنویسید.", show_alert=True)
            return True

        await query.answer("دستیار هوش مصنوعی در حال پردازش است...")
        res_text = call_ai_assistant(action, raw_text)

        if action in ("rewrite", "grammar"):
            # جایگزینی متن در پست
            with db_session() as con:
                con.execute("UPDATE posts SET text_content=?, updated_at=? WHERE id=?", (res_text, now_utc_str(), pid))

        res_display = (
            f"🤖 <b>نتیجه پردازش هوش مصنوعی:</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            f"{res_text}\n"
        )
        kb = [
            [btn("✍️ بازگشت به ویرایش پست", f"cp:start_for:{pid}")],
            back_to_home_button()
        ]
        await query.edit_message_text(res_display, parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup(kb))
        return True

    return False

# =================================================================================
#                       مسیریاب مرکزی تمام دکمه‌های شیشه‌ای (Callback Router)
# =================================================================================

async def callback_router(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """
    مسیریاب مرکزی تمام دکمه‌های شیشه‌ای و کلیک‌ها با احراز هویت بدون‌اعتماد (Zero-Trust).
    کلیه درخواست‌ها پیش از هرگونه پردازش از نظر ساختار، احراز هویت و مجوز بررسی می‌شوند.
    """
    query: Optional[CallbackQuery] = update.callback_query
    if not query:
        return

    user = query.from_user
    register_or_update_user(user)
    data = query.data or ""
    uid = user.id
    role = get_user_primary_role(uid)

    # ۱. تعاملات عمومی درون کانال (لایک، پاپ‌آپ، کپی متن)
    if data.startswith("plk:"):
        try:
            btn_id = int(data.split(":")[1])
        except (ValueError, IndexError):
            return
        now_ts = now_utc_str()
        liked = False
        with db_session() as con:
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
        ans_text = "❤️ لایک شما ثبت شد!" if liked else "💔 لایک برداشته شد."
        try:
            await query.answer(text=ans_text, show_alert=False)
        except Exception:
            pass
        return

    if data.startswith("pal:"):
        try:
            btn_id = int(data.split(":")[1])
        except (ValueError, IndexError):
            return
        with db_session() as con:
            row = con.execute("SELECT target_value FROM post_buttons WHERE id=?", (btn_id,)).fetchone()
            con.execute("INSERT INTO button_clicks(button_id, user_id, clicked_at) VALUES(?, ?, ?)", (btn_id, uid, now_utc_str()))
        al_msg = row["target_value"] if row else "پیامی ثبت نشده است."
        try:
            await query.answer(text=al_msg, show_alert=True)
        except Exception:
            pass
        return

    if data.startswith("pcp:"):
        try:
            btn_id = int(data.split(":")[1])
        except (ValueError, IndexError):
            return
        with db_session() as con:
            row = con.execute("SELECT target_value FROM post_buttons WHERE id=?", (btn_id,)).fetchone()
            con.execute("INSERT INTO button_clicks(button_id, user_id, clicked_at) VALUES(?, ?, ?)", (btn_id, uid, now_utc_str()))
        cp_val = row["target_value"] if row else ""
        try:
            await query.answer(text=f"📋 متن برای کپی:\n{cp_val}", show_alert=True)
        except Exception:
            pass
        return

    # ۲. اعتبارسنجی امنیتی بدون‌اعتماد کلیه CallbackQueryها (Zero-Trust)
    authorized, err_reason = authorize_callback_action(data, uid)
    if not authorized:
        log_audit_event(uid, "unauthorized_callback_attempt", f"data={data}, reason={err_reason}")
        try:
            await query.answer(text=f"⛔️ {err_reason}", show_alert=True)
        except Exception:
            pass
        return

    # ۳. ارجاع به ماژول‌های مجزای پردازش رویدادها (بخش‌های ۲ الی ۲۹)
    handlers = [
        _handle_callback_section_2,
        _handle_callback_section_3,
        _handle_callback_section_4,
        _handle_callback_section_5,
        _handle_callback_section_6,
        _handle_callback_section_7,
        _handle_callback_section_8,
        _handle_callback_section_9,
        _handle_callback_section_10,
        _handle_callback_section_11,
        _handle_callback_section_12,
        _handle_callback_section_13,
        _handle_callback_section_14,
        _handle_callback_section_15,
        _handle_callback_section_16,
        _handle_callback_section_17,
        _handle_callback_section_18,
        _handle_callback_section_19,
        _handle_callback_section_20,
        _handle_callback_section_21,
        _handle_callback_section_22_calendar,
        _handle_callback_section_23_recurring,
        _handle_callback_section_24_library,
        _handle_callback_section_25_campaigns,
        _handle_callback_section_26_reviewer,
        _handle_callback_section_27_analytics,
        _handle_callback_section_28_rss,
        _handle_callback_section_29_ai,
    ]

    for h in handlers:
        handled = await h(update, context, query, uid, data, role, user)
        if handled:
            try:
                await query.answer()
            except Exception:
                pass
            return

    # در صورتی که هیچ هندلری پردازش نکرد
    try:
        await query.answer("عملیات در دسترس نیست.")
    except Exception:
        pass
