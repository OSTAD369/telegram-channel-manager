import asyncio
import json
from pathlib import Path
from contextlib import closing
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, patch

import bot


class PostWorkflows(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        folder = self.enterContext(TemporaryDirectory())
        self.enterContext(patch.multiple(bot, DB_PATH=str(Path(folder) / "test.db"), OWNER_ID=101))
        bot.init_database()
        self.owner = NS(id=101, first_name="Owner", username=None, last_name=None)
        self.writer = NS(id=102, first_name="Writer", username=None, last_name=None)
        bot.register_or_update_user(self.writer)
        bot.set_language(self.owner.id, "fa")
        bot.set_language(self.writer.id, "fa")
        with bot.db_session() as con:
            self.channel = con.execute(
                "INSERT INTO channels(chat_id, title, owner_id, created_at) VALUES(?, ?, ?, ?)",
                (-100010101, "Test channel", self.owner.id, bot.now_utc_str()),
            ).lastrowid
            con.execute(
                """INSERT INTO channel_memberships
                (user_id, channel_id, role, permissions_json, is_active, added_by, created_at, updated_at)
                VALUES (?, ?, 'writer', ?, 1, ?, ?, ?)""",
                (self.writer.id, self.channel, json.dumps(bot.DEFAULT_WRITER_PERMISSIONS),
                 self.owner.id, bot.now_utc_str(), bot.now_utc_str()),
            )
        self.context = NS(bot=bot.FakeBot())

    async def message(self, user, state, data, text):
        msg = NS(text=text, reply_text=AsyncMock(), caption=None, photo=[], video=None,
                 document=None, audio=None, voice=None, animation=None)
        self.assertTrue(await bot._handle_message_state_machine(
            None, self.context, msg, user.id, user, bot.get_user_primary_role(user.id),
            state, data, None,
        ))
        msg.reply_text.assert_awaited()
        return msg

    async def make_draft(self, author):
        await self.message(author, "cp_session", {"target_channel_ids": [self.channel]}, "First draft")
        with bot.db_session() as con:
            post = con.execute("SELECT * FROM posts WHERE author_id=?", (author.id,)).fetchone()
        self.assertEqual((post["status"], post["text_content"]), ("draft", "First draft"))
        self.assertEqual(bot.get_post_channel_ids(post["id"]), [self.channel])
        return post["id"]

    async def test_compose_schedule_and_reschedule(self):
        pid = await self.make_draft(self.owner)
        await self.message(self.owner, "cp_wait_media_or_text", {"post_id": pid}, "Edited")
        await self.message(self.owner, "cp_wait_sched_time", {"post_id": pid}, "+1h")
        with bot.db_session() as con:
            old_time = con.execute("SELECT scheduled_at FROM scheduled_posts WHERE post_id=?", (pid,)).fetchone()[0]
        await self.message(self.owner, "sch_wait_resched_time", {"post_id": pid}, "+2h")
        with bot.db_session() as con:
            post = con.execute("SELECT * FROM posts WHERE id=?", (pid,)).fetchone()
            job = con.execute("SELECT * FROM scheduled_posts WHERE post_id=?", (pid,)).fetchone()
        self.assertEqual((post["status"], post["text_content"]), ("scheduled", "Edited"))
        self.assertEqual(job["scheduled_at"], post["scheduled_time"])
        self.assertGreater(job["scheduled_at"], old_time)

    async def test_writer_schedule_requires_approval_and_is_published(self):
        pid = await self.make_draft(self.writer)
        self.assertTrue(bot.authorize_callback_action(f"cp:schedule_ask:{pid}", self.writer.id)[0])
        await self.message(self.writer, "cp_wait_sched_time", {"post_id": pid}, "+1h")
        with bot.db_session() as con:
            self.assertEqual(con.execute("SELECT status FROM scheduled_posts").fetchone()[0], "pending_approval")
        query = NS(answer=AsyncMock(), edit_message_text=AsyncMock())
        callback = f"appr:do_sched:{pid}"
        await bot._handle_callback_section_13(None, self.context, query, self.writer.id, callback, "writer", self.writer)
        with bot.db_session() as con:
            self.assertEqual(con.execute("SELECT status FROM scheduled_posts").fetchone()[0], "pending_approval")
        await bot._handle_callback_section_13(None, self.context, query, self.owner.id, callback, "global_owner", self.owner)
        with bot.db_session() as con:
            job = con.execute("SELECT status, approved_by FROM scheduled_posts").fetchone()
            self.assertEqual(tuple(job), ("pending", self.owner.id))
            con.execute("UPDATE scheduled_posts SET scheduled_at='2000-01-01 00:00:00'")
        sleep = asyncio.sleep

        async def stop_after_one_worker_iteration(delay):
            if delay == 4:
                raise asyncio.CancelledError
            await sleep(delay)

        with patch.object(bot.asyncio, "sleep", side_effect=stop_after_one_worker_iteration):
            with self.assertRaises(asyncio.CancelledError):
                await bot.scheduler_worker_loop(self.context)

        with bot.db_session() as con:
            self.assertEqual(con.execute("SELECT status FROM scheduled_posts").fetchone()[0], "completed")
            self.assertEqual(con.execute("SELECT status FROM posts WHERE id=?", (pid,)).fetchone()[0], "published")

    async def test_existing_queue_survives_upgrade(self):
        pid = await self.make_draft(self.owner)
        await self.message(self.owner, "cp_wait_sched_time", {"post_id": pid}, "+1h")
        with bot.db_session() as con:
            old_time = con.execute("SELECT scheduled_at FROM scheduled_posts WHERE post_id=?", (pid,)).fetchone()[0]
            con.execute("ALTER TABLE scheduled_posts DROP COLUMN approved_by")
        bot.init_database()
        bot.init_database()
        with bot.db_session() as con:
            job = con.execute("SELECT scheduled_at, status, approved_by FROM scheduled_posts WHERE post_id=?", (pid,)).fetchone()
        self.assertEqual(tuple(job), (old_time, "pending", None))

    async def test_approval_reports_success_after_publication(self):
        pid = await self.make_draft(self.writer)
        with bot.db_session() as con:
            con.execute("UPDATE posts SET status='pending_approval' WHERE id=?", (pid,))
        query = NS(answer=AsyncMock(), edit_message_text=AsyncMock())
        self.assertTrue(await bot._handle_callback_section_13(
            None, self.context, query, self.owner.id, f"appr:do_pub:{pid}", "global_owner", self.owner,
        ))
        self.assertIn("با موفقیت", query.edit_message_text.call_args.args[0])
        with bot.db_session() as con:
            self.assertEqual(con.execute("SELECT status FROM posts WHERE id=?", (pid,)).fetchone()[0], "published")

    async def callback(self, user, data, chat_type="private"):
        class Query:
            @property
            def data(self):
                return data

        query = Query()
        query.from_user = user
        query.message = NS(chat=NS(type=chat_type), message_id=1, edit_reply_markup=AsyncMock())
        query.answer = AsyncMock()
        query.edit_message_text = AsyncMock()
        await bot.callback_router(NS(callback_query=query), self.context)
        return query

    async def test_read_only_callback_navigates_after_channel_toggle(self):
        query = await self.callback(self.owner, f"ch:toggle:{self.channel}")
        query.edit_message_text.assert_awaited()
        with bot.db_session() as con:
            self.assertEqual(con.execute("SELECT is_active FROM channels").fetchone()[0], 0)
        group = await self.callback(self.owner, f"ch:toggle:{self.channel}", "group")
        group.edit_message_text.assert_not_awaited()
        with bot.db_session() as con:
            self.assertEqual(con.execute("SELECT is_active FROM channels").fetchone()[0], 0)

    async def test_button_wizards_validate_and_render(self):
        pid = await self.make_draft(self.writer)
        await self.callback(self.writer, f"bb:add_url:{pid}")
        state, args, _ = bot.get_user_state(self.writer.id)
        await self.message(self.writer, state, args, "Open | invalid")
        self.assertEqual(bot.get_user_state(self.writer.id)[0], state)
        await self.message(self.writer, state, args, "Open | https://example.com")
        await self.message(self.writer, "bb_wait_alert_btn", args, "Notice | Hello")
        await self.message(self.writer, "bb_wait_copy_btn", args, "Copy | Code")
        markup = bot.render_post_inline_keyboard(pid).inline_keyboard
        self.assertEqual([row[0].text for row in markup], ["Open", "Notice", "Copy"])
        self.assertEqual(markup[0][0].url, "https://example.com")
        notification = await self.callback(self.writer, markup[1][0].callback_data, "channel")
        self.assertEqual(notification.answer.call_args.kwargs["text"], "Hello")
        await self.message(self.writer, "bb_wait_url_btn", {"post_id": pid + 10}, "X | https://example.org")
        self.assertEqual(len(bot.render_post_inline_keyboard(pid).inline_keyboard), 3)

    async def test_forwarded_inbox_is_private_and_converts_once(self):
        msg = NS(text="A < B", reply_text=AsyncMock(), forward_origin=NS(
            type="channel", chat=NS(id=-10009, title="Sender"), message_id=10,
        ))
        await bot.handle_private_message(NS(effective_user=self.writer, effective_message=msg), self.context)
        msg.reply_text.assert_awaited_once()
        with bot.db_session() as con:
            row = con.execute("SELECT * FROM received_posts").fetchone()
        self.assertEqual((row["user_id"], row["text_or_caption"]), (self.writer.id, "A &lt; B"))
        await self.callback(self.owner, f"inb:convert:{row['id']}")
        with bot.db_session() as con:
            self.assertEqual(con.execute("SELECT COUNT(*) FROM posts").fetchone()[0], 0)
        await self.callback(self.writer, f"inb:convert:{row['id']}")
        await self.callback(self.writer, f"inb:convert:{row['id']}")
        with bot.db_session() as con:
            self.assertEqual(con.execute("SELECT COUNT(*) FROM posts").fetchone()[0], 1)

    async def test_admin_review_requires_channel_owner(self):
        with bot.db_session() as con:
            rid = con.execute("INSERT INTO admin_requests(user_id,channel_id,created_at) VALUES(?,?,?)",
                              (self.writer.id, self.channel, bot.now_utc_str())).lastrowid
        await self.callback(self.writer, f"areq:appr:{rid}")
        self.assertEqual(bot.get_user_channel_role(self.writer.id, self.channel), "writer")
        await self.callback(self.owner, f"areq:appr:{rid}")
        await self.callback(self.owner, f"areq:rej:{rid}")
        self.assertEqual(bot.get_user_channel_role(self.writer.id, self.channel), "admin")
        with bot.db_session() as con:
            self.assertEqual(con.execute("SELECT status FROM admin_requests").fetchone()[0], "approved")

    async def test_broadcast_claim_and_forced_join(self):
        await self.message(self.writer, "bc_wait_content", {"target_group": "all"}, "Denied")
        await self.message(self.owner, "bc_wait_content", {"target_group": "writers"}, "News")
        with bot.db_session() as con:
            campaign_id = con.execute("SELECT id FROM broadcast_campaigns").fetchone()[0]
        await asyncio.gather(*(bot.execute_global_broadcast(self.context.bot, campaign_id, self.owner.id) for _ in range(2)))
        news = [call for call in self.context.bot.calls if call[2] == "News"]
        self.assertEqual([call[1] for call in news], [self.writer.id])
        await self.message(self.owner, "gfjoin_wait_info", {}, "Required | -100010101 | https://t.me/test_ch")
        with patch.object(self.context.bot, "get_chat_member", AsyncMock(return_value=NS(status="left"))):
            allowed, missing = await bot.check_user_global_forced_join(self.context.bot, self.writer.id)
            self.assertFalse(allowed)
            self.assertEqual(len(missing), 1)

    async def test_stats_and_error_storage(self):
        query = await self.callback(self.owner, f"ch:stats:{self.channel}")
        self.assertIn("1250", query.edit_message_text.call_args.args[0])
        secret = "private-credential-marker"
        await bot.error_handler(None, NS(error=RuntimeError(secret)))
        with bot.db_session() as con:
            self.assertEqual(con.execute("SELECT details FROM system_events").fetchone()[0], "RuntimeError")
            self.assertEqual(con.execute("SELECT member_count FROM channel_snapshots").fetchone()[0], 1250)

    async def test_delegated_writer_review_cannot_grant_admin(self):
        helper = NS(id=103, first_name="Helper", username=None, last_name=None)
        bot.register_or_update_user(helper)
        now = bot.now_utc_str()
        with bot.db_session() as con:
            con.execute("""INSERT INTO channel_memberships
                (user_id,channel_id,role,permissions_json,is_active,added_by,created_at,updated_at)
                VALUES (?,?,'admin',?,1,?,?,?)""",
                (helper.id, self.channel, json.dumps({"can_manage_writers": True}), self.owner.id, now, now))
        checks = [f"adm:pick_role:{self.channel}:{self.writer.id}:admin",
                  f"adm:promote_tg:{self.channel}:{self.writer.id}",
                  f"wreq:owner_revoke:{self.channel}:{self.writer.id}"]
        for data in checks:
            self.assertFalse(bot.authorize_callback_action(data, helper.id)[0], data)

    def test_restore_rejects_unrelated_valid_database(self):
        import sqlite3
        fake = Path(bot.DB_PATH).with_name("unrelated.db")
        with closing(sqlite3.connect(fake)) as con:
            con.execute("CREATE TABLE unrelated(value TEXT)")
        with self.assertRaises(ValueError):
            bot.restore_database_from_file(str(fake), self.owner.id)
        with bot.db_session() as con:
            self.assertEqual(con.execute("SELECT COUNT(*) FROM channels").fetchone()[0], 1)

    async def test_start_requires_language_and_settings_persist(self):
        guest = NS(id=104, first_name="Guest", username=None, last_name=None)
        message = NS(reply_text=AsyncMock())
        context = NS(bot=self.context.bot, args=[], user_data={})
        await bot.cmd_start(NS(effective_user=guest, effective_message=message), context)
        keyboard = message.reply_text.call_args.kwargs["reply_markup"]
        offered = {button.callback_data.removeprefix("lang:set:")
                   for row in keyboard.inline_keyboard for button in row}
        self.assertEqual(offered, set(bot.LANGUAGES))
        self.assertIsNone(bot.get_language(guest.id))
        await self.callback(guest, "lang:set:en")
        self.assertEqual(bot.get_language(guest.id), "en")
        await self.callback(guest, "lang:set:fake")
        self.assertEqual(bot.get_language(guest.id), "en")
        await self.callback(guest, "lang:set:ar")
        self.assertEqual(bot.get_language(guest.id), "ar")
        self.assertEqual(bot.get_language(self.owner.id), "fa")
        self.assertEqual(bot.current_language.get(), "fa")

    def test_localized_template_preserves_dynamic_values(self):
        for lang in bot.LANGUAGES:
            token = bot.current_language.set(lang)
            try:
                result = bot.tr("52", "📢 عضویت در «{0}»", "کانال_A&B")
                self.assertIn("کانال_A&B", result, lang)
                menu = bot.main_menu_keyboard(self.owner.id)
                self.assertEqual(menu.inline_keyboard[-1][0].callback_data, "lang:menu")
            finally:
                bot.current_language.reset(token)

    def test_backup_restore_recreates_language_table_in_old_backup(self):
        backup_dir = str(Path(bot.DB_PATH).parent)
        with patch.object(bot, "BACKUP_DIR", backup_dir):
            info = bot.create_online_backup(self.owner.id)
            import sqlite3
            with closing(sqlite3.connect(info["path"])) as old:
                old.execute("DROP TABLE user_languages")
                old.commit()
            bot.restore_database_from_file(info["path"], self.owner.id)
        self.assertIsNone(bot.get_language(self.owner.id))
        bot.set_language(self.owner.id, "en")
        self.assertEqual(bot.get_language(self.owner.id), "en")

    def test_log_filter_redacts_owner_and_token_from_messages_and_errors(self):
        import logging
        test_value = "synthetic-token-for-test"
        error = RuntimeError(test_value)
        record = logging.LogRecord("provider", logging.ERROR, __file__, 1, "owner %s: %s",
                                   (self.owner.id, test_value), (RuntimeError, error, None))
        with patch.object(bot, "TOKEN", test_value):
            self.assertTrue(bot.PrivacyLogFilter().filter(record))
        self.assertNotIn(test_value, record.getMessage())
        self.assertIn("[redacted owner]", record.getMessage())
        self.assertIsNone(record.exc_info)

    async def test_owner_primary_sections_render_and_acknowledge_once(self):
        sections = [
            "m:home", "sowner:menu", "sowner:stats", "sowner:users:0", "sowner:channels:0",
            "m:dash", "ch:list", f"ch:view:{self.channel}", f"wm:ch:{self.channel}",
            f"sec:ch:{self.channel}", "sch:menu", "inb:list", "inb:cat:scheduled",
            "inb:cat:pending", "inb:cat:received", "arc:list:0", "adm:channels",
            "req:owner_inbox", "bc:menu", "gfjoin:menu", "btnm:menu", "bkp:menu",
            "diag:menu", "diag:recent_audits", "hlp:menu", "hlp:roles", "hlp:schedule", "hlp:security",
            "hlp:about", "lang:menu",
        ]
        for data in sections:
            with self.subTest(callback=data):
                query = await self.callback(self.owner, data)
                query.answer.assert_awaited_once()
                query.edit_message_text.assert_awaited_once()
                self.assertNotIn("گزینه در منوی فعلی موجود نیست", query.edit_message_text.call_args.args[0])

    def test_invalid_large_relative_date_and_bad_url_port(self):
        self.assertIsNone(bot.parse_relative_or_scheduled_time("+999999999999d"))
        self.assertIsNotNone(bot.parse_relative_or_scheduled_time("+2h"))
        self.assertFalse(bot.validate_url("https://example.com:99999"))
        self.assertTrue(bot.validate_url("https://example.com/?q=42"))

    async def test_concurrent_callbacks_keep_user_languages_separate(self):
        bot.set_language(self.owner.id, "en")
        bot.set_language(self.writer.id, "ru")
        owner, writer = await asyncio.gather(self.callback(self.owner, "m:home"),
                                             self.callback(self.writer, "m:home"))
        self.assertIn("Main menu", owner.edit_message_text.call_args.args[0])
        self.assertIn("Главное меню", writer.edit_message_text.call_args.args[0])
        self.assertEqual(bot.current_language.get(), "fa")
