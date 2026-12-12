# -*- coding: utf-8 -*-
"""
Part 04: Dynamic Keyboards, Role-Specific Menus & Persian UI Builders.
"""

def btn(text: str, callback_data: str) -> InlineKeyboardButton:
    """ساخت سریع دکمه شیشه‌ای استاندارد با callback_data"""
    return InlineKeyboardButton(text=text, callback_data=callback_data)

def btn_url(text: str, url: str) -> InlineKeyboardButton:
    """ساخت دکمه شیشه‌ای لینک دار"""
    return InlineKeyboardButton(text=text, url=url)

def back_to_home_button() -> List[InlineKeyboardButton]:
    """دکمه بازگشت به منوی اصلی"""
    return [btn("🏠 بازگشت به منوی اصلی", "m:home")]

def super_owner_menu_keyboard() -> InlineKeyboardMarkup:
    """منوی عالی مالک سراسری کل سامانه (Super Owner)"""
    return InlineKeyboardMarkup([
        [btn("📊 داشبورد و آمار کل", "m:dash"), btn("👑 پنل مالک سراسری", "sowner:menu")],
        [btn("📢 تمام کانال‌های متصل", "ch:list"), btn("✍️ استودیوی ساخت پست", "cp:start")],
        [btn("🕒 زمان‌بندی و صف انتشار", "sch:menu"), btn("📅 تقویم محتوایی", "cal:menu")],
        [btn("🔄 پست‌های تکرارشونده", "rec:menu"), btn("📦 کتابخانه محتوا", "lib:menu")],
        [btn("🎯 مدیریت کمپین‌ها", "camp:menu"), btn("📡 خبرخوان RSS", "rss:menu")],
        [btn("📰 آرشیو پست‌های منتشرشده", "arc:list:0"), btn("👥 مدیران و نویسندگان", "adm:channels")],
        [btn("📥 صندوق ورودی محتوا", "inb:list"), btn("📩 بررسی درخواست‌ها", "req:owner_inbox")],
        [btn("📢 پیام همگانی", "bc:menu"), btn("🔒 عضویت اجباری سراسری", "gfjoin:menu")],
        [btn("🔘 قالب‌های دکمه شیشه‌ای", "btnm:menu"), btn("🗄 پشتیبان‌گیری و بازیابی", "bkp:menu")],
        [btn("👑 اتصال کانال جدید", "ch:add_wizard"), btn("🚪 خروج از نقش نویسندگی", "writer:leave_menu")],
        [btn("🧰 ممیزی و وضعیت سیستم", "diag:menu"), btn("📚 راهنما و کاتالوگ", "hlp:menu")],
    ])

def owner_menu_keyboard() -> InlineKeyboardMarkup:
    """منوی اصلی مالک کانال‌های تلگرام"""
    return InlineKeyboardMarkup([
        [btn("📢 مدیریت کانال‌های من", "ch:list"), btn("✍️ استودیوی ساخت پست", "cp:start")],
        [btn("🕒 زمان‌بندی و صف انتشار", "sch:menu"), btn("📅 تقویم محتوایی", "cal:menu")],
        [btn("🔄 پست‌های تکرارشونده", "rec:menu"), btn("📦 کتابخانه محتوا", "lib:menu")],
        [btn("🎯 مدیریت کمپین‌ها", "camp:menu"), btn("📡 خبرخوان RSS", "rss:menu")],
        [btn("👥 مدیران و نویسندگان", "adm:channels"), btn("📥 صندوق ورودی محتوا", "inb:list")],
        [btn("📰 آرشیو پست‌های منتشرشده", "arc:list:0"), btn("📩 بررسی درخواست‌ها", "req:owner_inbox")],
        [btn("👑 اتصال کانال جدید", "ch:add_wizard"), btn("🔘 قالب‌های دکمه شیشه‌ای", "btnm:menu")],
        [btn("🚪 خروج از نقش نویسندگی", "writer:leave_menu"), btn("📊 آمار و تحلیل", "stat:menu")],
        [btn("👤 حساب کاربری و نقش‌ها", "gst:profile"), btn("📚 راهنمای جامع", "hlp:menu")],
    ])

def admin_menu_keyboard() -> InlineKeyboardMarkup:
    """منوی اختصاصی مدیران با دسترسی‌های تفکیک‌شده بر اساس مجوزها"""
    return InlineKeyboardMarkup([
        [btn("📢 کانال‌های مدیریتی من", "ch:admin_list"), btn("✍️ استودیوی ساخت پست", "cp:start")],
        [btn("🕒 صف زمان‌بندی و انتشار", "sch:menu"), btn("📅 تقویم محتوایی", "cal:menu")],
        [btn("📦 کتابخانه محتوا", "lib:menu"), btn("📥 صندوق ورودی محتوا", "inb:list")],
        [btn("📰 آرشیو پست‌های منتشرشده", "arc:list:0"), btn("🔘 قالب‌های دکمه شیشه‌ای", "btnm:menu")],
        [btn("👑 اتصال کانال جدید", "ch:add_wizard"), btn("🚪 خروج از نقش نویسندگی", "writer:leave_menu")],
        [btn("👤 حساب کاربری و نقش‌ها", "gst:profile"), btn("📚 راهنمای جامع", "hlp:menu")],
    ])

def reviewer_menu_keyboard() -> InlineKeyboardMarkup:
    """منوی اختصاصی بازبین محتوا جهت تأیید یا رد پیش‌نویس‌ها"""
    return InlineKeyboardMarkup([
        [btn("🔍 کارتابل بازبینی و تأیید", "rev:queue"), btn("✍️ استودیوی ساخت پست", "cp:start")],
        [btn("🕒 صف زمان‌بندی و انتشار", "sch:menu"), btn("📅 تقویم محتوایی", "cal:menu")],
        [btn("📦 کتابخانه محتوا", "lib:menu"), btn("📥 صندوق ورودی محتوا", "inb:list")],
        [btn("📰 آرشیو پست‌های منتشرشده", "arc:list:0"), btn("👑 اتصال کانال جدید", "ch:add_wizard")],
        [btn("👤 حساب کاربری و نقش‌ها", "gst:profile"), btn("📚 راهنمای جامع", "hlp:menu")],
    ])

def writer_menu_keyboard() -> InlineKeyboardMarkup:
    """منوی اختصاصی نویسنده با حفظ امکان خروج و اتصال کانال شخصی"""
    return InlineKeyboardMarkup([
        [btn("✍️ استودیوی ساخت پست", "cp:start"), btn("✍️ کانال‌های نویسندگی من", "ch:writer_list")],
        [btn("🕒 وضعیت پست‌های زمان‌بندی من", "sch:menu"), btn("📅 تقویم محتوایی", "cal:menu")],
        [btn("📦 کتابخانه محتوا", "lib:menu"), btn("📥 صندوق ورودی محتوا", "inb:list")],
        [btn("📰 آرشیو پست‌های منتشرشده", "arc:list:0"), btn("👑 اتصال کانال جدید", "ch:add_wizard")],
        [btn("✍️ درخواست در کانال دیگر", "req:writer_start"), btn("🛡 درخواست ادمینی", "req:admin_start")],
        [btn("🚪 خروج از نقش نویسندگی", "writer:leave_menu"), btn("📋 وضعیت درخواست‌ها", "req:my_status")],
        [btn("👤 حساب کاربری و نقش‌ها", "gst:profile"), btn("📚 راهنما", "hlp:compose")],
    ])

def guest_menu_keyboard() -> InlineKeyboardMarkup:
    """منوی پیش‌فرض کاربران عادی و مهمان"""
    return InlineKeyboardMarkup([
        [btn("👑 اتصال و مدیریت کانال من", "ch:add_wizard")],
        [btn("✍️ درخواست نویسندگی در کانال", "req:writer_start"), btn("🛡 درخواست ادمینی", "req:admin_start")],
        [btn("📋 پیگیری درخواست‌های من", "req:my_status"), btn("👤 پروفایل کاربری", "gst:profile")],
        [btn("📚 معرفی جامع امکانات سامانه", "gst:intro"), btn("💡 راهنمای اتصال سریع", "gst:guide")],
        [btn("📞 پشتیبانی و ارتباط با توسعه‌دهنده", "gst:support")],
    ])

def main_menu_keyboard(user_id: int) -> InlineKeyboardMarkup:
    """
    تولید داینامیک کیبورد اصلی بدون قفل کردن کاربر در یک نقش تک‌بعدی (Zero-Trapping).
    کاربر بر اساس بالاترین شأن، کیبورد اختصاصی خود را دریافت می‌کند.
    """
    role = get_user_primary_role(user_id)
    if role == "sowner":
        return super_owner_menu_keyboard()
    if role == "owner":
        return owner_menu_keyboard()
    if role == "admin":
        return admin_menu_keyboard()
    if role == "reviewer":
        return reviewer_menu_keyboard()
    if role == "writer":
        return writer_menu_keyboard()
    return guest_menu_keyboard()

def compose_studio_keyboard(post_id: int, user_id: int) -> InlineKeyboardMarkup:
    """کیبورد کامل استودیوی ساخت پست با امکانات پیشرفته و هوش مصنوعی"""
    with db_session() as con:
        p = con.execute("SELECT * FROM posts WHERE id=?", (post_id,)).fetchone()
        t_count = con.execute("SELECT COUNT(*) FROM post_targets WHERE post_id=?", (post_id,)).fetchone()[0]
        b_count = con.execute("SELECT COUNT(*) FROM post_buttons WHERE post_id=?", (post_id,)).fetchone()[0]

    spoiler_txt = "✅ اسپویلر متن: روشن" if (p and p["spoiler_text"]) else "▫️ اسپویلر متن: خاموش"
    spoiler_med = "✅ اسپویلر مدیا: روشن" if (p and p["spoiler_media"]) else "▫️ اسپویلر مدیا: خاموش"
    pin_txt = "📌 پین پس از انتشار: فعال" if (p and p["pin_after_publish"]) else "▫️ پین پس از انتشار: غیرفعال"

    kb = [
        [btn(f"📢 انتخاب کانال‌های مقصد ({to_persian_numbers(t_count)})", f"cp:targets:{post_id}")],
        [btn("📝 ویرایش متن پست", f"cp:set_content:{post_id}"), btn(f"🔘 دکمه‌های شیشه‌ای ({to_persian_numbers(b_count)})", f"bb:manage:{post_id}")],
        [btn("🔘 اعمال قالب دکمه آماده", f"btnm:load_to:{post_id}"), btn("💾 ذخیره به عنوان قالب دکمه", f"btnm:save_from:{post_id}")],
        [btn("📦 ذخیره در کتابخانه محتوا", f"cp:lib_save:{post_id}"), btn("🤖 دستیار هوش مصنوعی (AI)", f"cp:ai_assist:{post_id}")],
        [btn(spoiler_txt, f"cp:tog_spoiler_text:{post_id}"), btn(spoiler_med, f"cp:tog_spoiler_media:{post_id}")],
        [btn(pin_txt, f"cp:tog_pin:{post_id}")],
        [btn("👁 پیش‌نمایش نهایی در ربات", f"cp:preview:{post_id}")],
        [btn("🚀 انتشار فوری در کانال‌ها", f"cp:publish_now:{post_id}"), btn("⏰ زمان‌بندی برای ارسال خودکار", f"cp:schedule_ask:{post_id}")],
        back_to_home_button()
    ]
    return InlineKeyboardMarkup(kb)
