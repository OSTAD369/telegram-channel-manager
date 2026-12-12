"""Validate the complete embedded interface catalogue."""

from pathlib import Path
import unittest

import bot
from scripts.locale_catalog import source_templates, STRUCTURE


class LocaleCatalog(unittest.TestCase):
    def test_templates_are_complete_for_every_offered_language(self):
        expected = source_templates(Path(bot.__file__).read_text(encoding="utf-8"))
        self.assertEqual(set(bot.TRANSLATIONS), set(bot.LANGUAGES) - {"fa"})
        for language, catalogue in bot.TRANSLATIONS.items():
            with self.subTest(language=language):
                self.assertEqual(expected.keys(), catalogue.keys())
                for key, template in expected.items():
                    translated = catalogue[key]
                    self.assertTrue(translated.strip(), key)
                    self.assertEqual(STRUCTURE.findall(template), STRUCTURE.findall(translated), key)
                    self.assertNotRegex(translated, r"‹unk›|<unk>|⁇")

    def test_buttons_differ_by_language_but_keep_callback(self):
        for language in bot.LANGUAGES:
            with self.subTest(language=language):
                token = bot.current_language.set(language)
                try:
                    keyboard = bot.main_menu_keyboard("global_owner").inline_keyboard
                    settings = keyboard[-1][0]
                    self.assertEqual(settings.callback_data, "lang:menu")
                    if language != "fa":
                        self.assertNotEqual(settings.text, "🌐 تنظیمات زبان")
                finally:
                    bot.current_language.reset(token)

    def test_first_menu_is_localized_without_replacing_user_content(self):
        samples = {"en": "Main menu", "ar": "القائمة الرئيسية", "ru": "Главное меню"}
        for language, title in samples.items():
            token = bot.current_language.set(language)
            try:
                text = bot.tr("158", "<b>{0}</b> <code>{1}</code> <b>{2}</b>", "نام A &amp; B", 42, "Editor")
                self.assertIn(title, text)
                self.assertIn("نام A &amp; B", text)
                self.assertIn("<code>42</code>", text)
                self.assertNotIn("سامانه", text)
            finally:
                bot.current_language.reset(token)
