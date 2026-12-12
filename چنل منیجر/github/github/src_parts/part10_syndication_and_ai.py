# -*- coding: utf-8 -*-
"""
Part 10: RSS / Atom Syndication, AI Content Assistant & Channel Monitoring.
"""

# =================================================================================
#                       خبرخوان و اتوماسیون انتشار RSS / Atom (Syndication)
# =================================================================================

def fetch_and_parse_rss(feed_url: str) -> List[Dict[str, str]]:
    """دریافت و استخراج استاندارد آیتم‌های فید RSS بدون نیاز به وابستگی سنگین"""
    req = urllib.request.Request(
        feed_url,
        headers={"User-Agent": "TelegramChannelManagerPro/5.0 (+https://t.me/OUNEN)"}
    )
    items = []
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            content = resp.read()
        root = ET.fromstring(content)

        # پشتیبانی از RSS 2.0
        channel = root.find("channel")
        if channel is not None:
            for item in channel.findall("item"):
                t = item.findtext("title", "")
                l = item.findtext("link", "")
                d = item.findtext("description", "")
                g = item.findtext("guid", l or t)
                items.append({"title": t, "link": l, "description": d, "guid": g})
        else:
            # پشتیبانی از فرمت Atom
            ns = {"atom": "http://www.w3.org/2005/Atom"}
            for entry in root.findall("atom:entry", ns) or root.findall("entry"):
                t = entry.findtext("atom:title", "", ns) or entry.findtext("title", "")
                l_elem = entry.find("atom:link", ns) or entry.find("link")
                l = l_elem.attrib.get("href", "") if l_elem is not None else ""
                d = entry.findtext("atom:summary", "", ns) or entry.findtext("summary", "")
                g = entry.findtext("atom:id", "", ns) or entry.findtext("id", l or t)
                items.append({"title": t, "link": l, "description": d, "guid": g})

    except Exception as exc:
        logger.warning("Failed to fetch RSS from %s: %s", feed_url, exc)

    return items

def add_rss_feed(url: str, title: str, channel_ids: List[int], poll_interval: int, auto_publish: bool, user_id: int) -> int:
    """ثبت منبع خبری جدید جهت دریافت و پردازش خودکار محتوا"""
    now_ts = now_utc_str()
    with db_session() as con:
        cur = con.execute("""
            INSERT INTO rss_feeds(url, title, target_channel_ids_json, poll_interval_min, is_active, auto_publish, created_by, created_at)
            VALUES(?, ?, ?, ?, 1, ?, ?, ?)
        """, (url, title, json.dumps(channel_ids), poll_interval, 1 if auto_publish else 0, user_id, now_ts))
        return cur.lastrowid

def list_rss_feeds(user_id: int) -> List[sqlite3.Row]:
    """دریافت لیست فیدهای فعال"""
    with db_session() as con:
        if is_owner(user_id):
            return con.execute("SELECT * FROM rss_feeds ORDER BY id DESC").fetchall()
        return con.execute("SELECT * FROM rss_feeds WHERE created_by=? ORDER BY id DESC", (user_id,)).fetchall()

def delete_rss_feed(feed_id: int, user_id: int) -> bool:
    """حذف فید خبری"""
    with db_session() as con:
        if is_owner(user_id):
            cur = con.execute("DELETE FROM rss_feeds WHERE id=?", (feed_id,))
        else:
            cur = con.execute("DELETE FROM rss_feeds WHERE id=? AND created_by=?", (feed_id, user_id))
        return cur.rowcount > 0

async def poll_rss_feeds_and_dispatch(bot) -> None:
    """بررسی دوره‌ای فیدهای خبری و ثبت در صندوق ورودی یا انتشار فوری"""
    with db_session() as con:
        feeds = con.execute("SELECT * FROM rss_feeds WHERE is_active=1").fetchall()

    for f in feeds:
        items = fetch_and_parse_rss(f["url"])
        if not items:
            continue

        latest = items[0]
        if latest["guid"] == f["last_entry_guid"]:
            continue

        # آیتم جدید شناسایی شد
        now_ts = now_utc_str()
        post_text = f"📰 <b>{latest['title']}</b>\n\n{latest['description'][:400]}\n\n🔗 <a href='{latest['link']}'>ادامه خبر...</a>"

        with db_session() as con:
            con.execute("UPDATE rss_feeds SET last_polled_at=?, last_entry_guid=? WHERE id=?", (now_ts, latest["guid"], f["id"]))

            if f["auto_publish"]:
                # ایجاد و انتشار مستقیم
                cur = con.execute("INSERT INTO posts(author_id, content_type, text_content, status, created_at, updated_at) VALUES(?, 'text', ?, 'draft', ?, ?)", (f["created_by"], post_text, now_ts, now_ts))
                pid = cur.lastrowid
                targets = json.loads(f["target_channel_ids_json"] or "[]")
                for cid in targets:
                    con.execute("INSERT INTO post_targets(post_id, channel_id, status) VALUES(?, ?, 'pending')", (pid, cid))
                asyncio.create_task(execute_multi_channel_publish(bot, pid))
            else:
                # ثبت در صندوق ورودی محتوا جهت بررسی سردبیر
                con.execute("""
                    INSERT INTO received_posts(user_id, category, raw_content_json, received_at)
                    VALUES(?, 'rss', ?, ?)
                """, (f["created_by"], json.dumps(latest), now_ts))

# =================================================================================
#                       دستیار هوش مصنوعی محتوا (AI Content Assistant)
# =================================================================================

def call_ai_assistant(prompt_type: str, input_text: str, custom_instruction: str = "") -> str:
    """
    دستیار هوشمند نگارش، بازنویسی، تیترزنی و استخراج هشتگ.
    در صورت عدم تنظیم API Key خارجی، الگوریتم بهینه‌ساز قواعدی آفلاین فعال می‌شود.
    """
    if not input_text:
        return "متن ورودی خالی است."

    # اگر کلید API تنظیم شده باشد، تماس با سرویس هوش مصنوعی
    if AI_API_KEY:
        try:
            endpoint = f"{AI_API_ENDPOINT}/chat/completions"
            system_prompt = (
                "تو یک دستیار ارشد تولید محتوا و کپی‌رایتر حرفه‌ای کانال‌های تلگرام فارسی هستی. "
                "خروجی را تمیز، جذاب، با فونت فارسی روان و مناسب انتشار در تلگرام تولید کن."
            )
            prompts = {
                "rewrite": f"این متن را با لحنی جذاب، روان، پرانرژی و متناسب با کانال‌های تلگرامی بازنویسی کن:\n{input_text}",
                "grammar": f"اشکالات نگارشی، علائم سجاوندی، نیم‌فاصله‌ها و غلط‌های املایی این متن را اصلاح کن بدون اینکه ساختار اصلی دگرگون شود:\n{input_text}",
                "headline": f"۵ تیتر بسیار جذاب، کلیک‌خور و گیرا برای این متن پیشنهاد بده:\n{input_text}",
                "hashtags": f"برای این پست، ۸ تا ۱۲ هشتگ فارسی پرکاربرد و کاملاً مرتبط استخراج و در یک سطر بنویس:\n{input_text}",
            }
            user_msg = prompts.get(prompt_type, input_text)
            payload = json.dumps({
                "model": AI_MODEL,
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_msg}
                ],
                "temperature": 0.7
            }).encode("utf-8")

            req = urllib.request.Request(
                endpoint,
                data=payload,
                headers={
                    "Content-Type": "application/json",
                    "Authorization": f"Bearer {AI_API_KEY}"
                }
            )
            with urllib.request.urlopen(req, timeout=15) as resp:
                res_data = json.loads(resp.read().decode("utf-8"))
                return res_data["choices"][0]["message"]["content"].strip()
        except Exception as exc:
            logger.warning("AI online call failed: %s; falling back to rule-based engine.", exc)

    # الگوریتم‌های پشتیبان آفلاین در غیاب اینترنت بین‌الملل یا API Key
    clean = input_text.strip()
    # اصلاح نیم‌فاصله‌های رایج
    clean = re.sub(r'\bمی\s+', 'می‌', clean)
    clean = re.sub(r'\s+ها\b', '‌ها', clean)
    clean = re.sub(r'\s+های\b', '‌های', clean)
    clean = re.sub(r'\s+تر\b', '‌تر', clean)
    clean = re.sub(r'\s+ترین\b', '‌ترین', clean)

    if prompt_type == "grammar":
        return f"✨ <b>متن اصلاح‌شده با ویرایشگر هوشمند:</b>\n\n{clean}"
    elif prompt_type == "rewrite":
        return f"🔥 <b>نسخه بازنویسی‌شده جذاب:</b>\n\n📢 {clean}\n\n⚡️ برای دریافت تازه‌ترین خبرها با ما همراه باشید."
    elif prompt_type == "headline":
        first_few = clean.split()[:6]
        base_h = " ".join(first_few)
        return (
            "🎯 <b>پیشنهاد ۵ تیتر جذاب:</b>\n\n"
            f"۱. فوریت: {base_h} [جزئیات مهم]\n"
            f"۲. تحلیلی: همه‌چیز درباره {base_h}\n"
            f"۳. خبری: انتشار رسمی خبر {base_h}\n"
            f"۴. جذاب: ناگفته‌هایی درباره {base_h}\n"
            f"۵. تیتر کوتاه: {base_h}!"
        )
    elif prompt_type == "hashtags":
        words = [w for w in re.findall(r'[\u0600-\u06FF]{4,}', clean) if len(w) > 3]
        unique_words = list(dict.fromkeys(words))[:6]
        tags = " ".join(f"#{w}" for w in unique_words)
        return f"🏷 <b>هشتگ‌های پیشنهادی:</b>\n\n{tags} #خبر_مهم #تلگرام"

    return clean
