import asyncio
import json
from pathlib import Path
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
