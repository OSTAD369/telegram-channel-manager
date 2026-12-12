# -*- coding: utf-8 -*-
"""
Part 06: Compose Studio, Inline Button Builder, Button Templates & Content Library.
"""

def create_or_get_draft(user_id: int) -> int:
    """دریافت آخرین پیش‌نویس فعال کاربر یا ایجاد پیش‌نویس جدید خالی"""
    now_ts = now_utc_str()
    with db_session() as con:
        draft = con.execute("""
            SELECT id FROM posts
            WHERE author_id=? AND status='draft'
            ORDER BY id DESC LIMIT 1
        """, (user_id,)).fetchone()
        if draft:
            return int(draft["id"])
        cur = con.execute("""
            INSERT INTO posts(author_id, content_type, text_content, status, created_at, updated_at)
            VALUES(?, 'text', '', 'draft', ?, ?)
        """, (user_id, now_ts, now_ts))
        return cur.lastrowid

def build_post_preview_keyboard(post_id: int) -> Optional[InlineKeyboardMarkup]:
    """تولید کیبورد شیشه‌ای پیش‌نمایش یا انتشار برای دکمه‌های متصل به پست"""
    with db_session() as con:
        buttons = con.execute("""
            SELECT * FROM post_buttons
            WHERE post_id=?
            ORDER BY row_index ASC, col_index ASC, id ASC
        """, (post_id,)).fetchall()

    if not buttons:
        return None

    # سازماندهی دکمه‌ها در سطرهای مجزا
    rows: Dict[int, List[InlineKeyboardButton]] = {}
    for b in buttons:
        r_idx = b["row_index"]
        b_type = b["button_type"]
        text = b["text"]
        target = b["target_value"] or ""
        bid = b["id"]

        if b_type == "url":
            ikb = InlineKeyboardButton(text=text, url=target)
        elif b_type == "alert":
            ikb = InlineKeyboardButton(text=text, callback_data=f"pal:{bid}")
        elif b_type == "copy":
            ikb = InlineKeyboardButton(text=text, callback_data=f"pcp:{bid}")
        elif b_type == "like":
            cnt = b["like_count"]
            display_text = f"{text} ({to_persian_numbers(cnt)})" if cnt > 0 else text
            ikb = InlineKeyboardButton(text=display_text, callback_data=f"plk:{bid}")
        else:
            ikb = InlineKeyboardButton(text=text, callback_data=f"pal:{bid}")

        rows.setdefault(r_idx, []).append(ikb)

    sorted_matrix = [rows[k] for k in sorted(rows.keys())]
    return InlineKeyboardMarkup(sorted_matrix)

def format_post_text(post_row: sqlite3.Row, channel_settings_row: Optional[sqlite3.Row] = None) -> str:
    """اعمال واترمارک، امضا و فرمت‌های تکمیلی روی متن پست"""
    raw_text = post_row["text_content"] or ""
    if not channel_settings_row:
        return raw_text

    wm_active = channel_settings_row["watermark_active"]
    wm_text = channel_settings_row["watermark_text"]
    if not wm_active or not wm_text:
        return raw_text

    pos = channel_settings_row["watermark_position"] or "bottom_left"
    sep = "\n\n" if channel_settings_row["watermark_separator"] == "newline" else " — "

    if "top" in pos:
        return f"{wm_text}{sep}{raw_text}"
    else:
        return f"{raw_text}{sep}{wm_text}"

# =================================================================================
#                       مدیریت قالب‌های دکمه شیشه‌ای (Button Templates)
# =================================================================================

def save_button_template(name: str, layout_json: str, user_id: int) -> int:
    """ذخیره چیدمان دکمه‌های یک پست در قالب‌های آماده کاربر"""
    now_ts = now_utc_str()
    with db_session() as con:
        cur = con.execute("""
            INSERT INTO button_templates(name, layout_json, created_by, created_at)
            VALUES(?, ?, ?, ?)
        """, (name, layout_json, user_id, now_ts))
        return cur.lastrowid

def list_button_templates(user_id: int) -> List[sqlite3.Row]:
    """دریافت تمام قالب‌های ذخیره‌شده کاربر و قالب‌های عمومی"""
    with db_session() as con:
        if is_owner(user_id):
            return con.execute("SELECT * FROM button_templates ORDER BY id DESC").fetchall()
        return con.execute("""
            SELECT * FROM button_templates
            WHERE created_by=? OR created_by IN (SELECT owner_id FROM channels)
            ORDER BY id DESC
        """, (user_id,)).fetchall()

def load_button_template_to_post(template_id: int, post_id: int) -> bool:
    """اعمال قالب دکمه شیشه‌ای ذخیره‌شده روی یک پست"""
    with db_session() as con:
        tpl = con.execute("SELECT layout_json FROM button_templates WHERE id=?", (template_id,)).fetchone()
        if not tpl:
            return False
        try:
            items = json.loads(tpl["layout_json"])
        except Exception:
            return False

        # حذف دکمه‌های قبلی پست
        con.execute("DELETE FROM post_buttons WHERE post_id=?", (post_id,))
        for it in items:
            con.execute("""
                INSERT INTO post_buttons(post_id, button_type, text, target_value, row_index, col_index, like_count)
                VALUES(?, ?, ?, ?, ?, ?, 0)
            """, (post_id, it.get("button_type", "url"), it.get("text", "دکمه"), it.get("target_value", ""), it.get("row_index", 0), it.get("col_index", 0)))
        return True

# =================================================================================
#                       کتابخانه محتوا و دارایی‌های رسانه‌ای (Content Library)
# =================================================================================

def save_to_library(title: str, text_content: str, media_file_id: Optional[str], media_type: Optional[str], category: str, tags: str, user_id: int) -> int:
    """افزودن محتوا، متن یا تصویر به کتابخانه رسانه‌ای جهت استفاده مکرر"""
    now_ts = now_utc_str()
    with db_session() as con:
        cur = con.execute("""
            INSERT INTO content_library(title, category, content_type, text_content, media_file_id, media_type, tags, created_by, created_at)
            VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (title, category or "general", media_type or "text", text_content, media_file_id, media_type, tags, user_id, now_ts))
        return cur.lastrowid

def list_library_items(user_id: int, category: Optional[str] = None) -> List[sqlite3.Row]:
    """فهرست اقلام کتابخانه محتوا با قابلیت فیلتر بر اساس دسته‌بندی"""
    with db_session() as con:
        if category and category != "all":
            if is_owner(user_id):
                return con.execute("SELECT * FROM content_library WHERE category=? ORDER BY id DESC", (category,)).fetchall()
            return con.execute("SELECT * FROM content_library WHERE category=? AND created_by=? ORDER BY id DESC", (category, user_id)).fetchall()
        else:
            if is_owner(user_id):
                return con.execute("SELECT * FROM content_library ORDER BY id DESC").fetchall()
            return con.execute("SELECT * FROM content_library WHERE created_by=? ORDER BY id DESC", (user_id,)).fetchall()

def get_library_item(item_id: int) -> Optional[sqlite3.Row]:
    """دریافت یک آیتم مشخص از کتابخانه محتوا"""
    with db_session() as con:
        return con.execute("SELECT * FROM content_library WHERE id=?", (item_id,)).fetchone()

def apply_library_item_to_post(item_id: int, post_id: int) -> bool:
    """انتقال مستقیم متن و رسانه یک آیتم کتابخانه به استودیوی ویرایش پست"""
    with db_session() as con:
        item = con.execute("SELECT * FROM content_library WHERE id=?", (item_id,)).fetchone()
        if not item:
            return False
        now_ts = now_utc_str()
        con.execute("""
            UPDATE posts
            SET text_content=?, content_type=?, updated_at=?
            WHERE id=?
        """, (item["text_content"], item["content_type"] or "text", now_ts, post_id))

        if item["media_file_id"]:
            con.execute("DELETE FROM post_media WHERE post_id=?", (post_id,))
            con.execute("""
                INSERT INTO post_media(post_id, file_id, media_type, order_index)
                VALUES(?, ?, ?, 0)
            """, (post_id, item["media_file_id"], item["media_type"] or "photo"))
        return True

def delete_library_item(item_id: int, user_id: int) -> bool:
    """حذف آیتم از کتابخانه محتوا"""
    with db_session() as con:
        if is_owner(user_id):
            cur = con.execute("DELETE FROM content_library WHERE id=?", (item_id,))
        else:
            cur = con.execute("DELETE FROM content_library WHERE id=? AND created_by=?", (item_id, user_id))
        return cur.rowcount > 0
