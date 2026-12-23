#!/usr/bin/env python3
"""Tests for minion_bot.py (stdlib unittest, no network access)."""

from __future__ import annotations

import io
import unittest
from contextlib import redirect_stdout
from unittest import mock

import minion_bot


class TranslationTests(unittest.TestCase):
    def test_known_words_are_translated(self):
        result = minion_bot.translate_to_minion("Привет, папа! Банан!")
        lowered = result.lower()
        self.assertIn("bello", lowered)
        self.assertIn("papoy", lowered)
        self.assertIn("banana", lowered)

    def test_unknown_cyrillic_is_transliterated(self):
        result = minion_bot.translate_to_minion("концерт")
        self.assertIn("concert", result.lower())
        self.assertNotIn("концерт", result.lower())

    def test_empty_text_still_returns_a_phrase(self):
        self.assertTrue(minion_bot.translate_to_minion("").strip())

    def test_format_translation_escapes_html(self):
        formatted = minion_bot.format_translation("<b>привет</b>")
        self.assertIn("&lt;b&gt;", formatted)
        self.assertIn("Перевод на миньонский", formatted)


class PapoyTests(unittest.TestCase):
    def test_score_is_stable_and_bounded(self):
        text = "папа банан 🍌 миньон"
        first = minion_bot.papoy_score(text)
        second = minion_bot.papoy_score(text)
        self.assertEqual(first, second)
        self.assertGreaterEqual(first[0], 0)
        self.assertLessEqual(first[0], 100)

    def test_banana_and_papoy_raise_score(self):
        plain = minion_bot.papoy_score("совсем обычный текст про погоду")[0]
        papoy = minion_bot.papoy_score("ПАПА БАНАН 🍌👀")[0]
        self.assertGreater(papoy, plain)

    def test_analyze_contains_score_and_bar(self):
        result = minion_bot.analyze_papoy("Привет, <b>папа</b>! 🍌")
        self.assertIn("Папойность:", result)
        self.assertIn("%", result)
        self.assertIn("&lt;b&gt;", result)


class RandomPhraseTests(unittest.TestCase):
    def test_phrase_has_prefix_and_meaning(self):
        result = minion_bot.random_phrase()
        self.assertIn("🎲", result)
        self.assertIn("\n", result)


class HandlerTests(unittest.TestCase):
    def setUp(self):
        self.calls = []
        self.patcher = mock.patch.object(
            minion_bot,
            "api_call",
            side_effect=self.fake_api_call,
        )
        self.patcher.start()
        self.state = {"offset": 0, "pending": {}}

    def tearDown(self):
        self.patcher.stop()

    def fake_api_call(self, token, method, params, timeout=30):
        self.calls.append((method, params))
        return True

    def message(self, text):
        return {"chat": {"id": 42}, "from": {"id": 42, "is_bot": False}, "text": text}

    def test_start_sends_menu(self):
        minion_bot.handle_message("TOKEN", self.state, self.message("/start"))
        method, params = self.calls[-1]
        self.assertEqual(method, "sendMessage")
        self.assertEqual(params["chat_id"], 42)
        self.assertIn("inline_keyboard", params["reply_markup"])

    def test_minion_command_uses_argument(self):
        minion_bot.handle_message("TOKEN", self.state, self.message("/minion привет"))
        text = self.calls[-1][1]["text"]
        self.assertIn("Перевод на миньонский", text)
        self.assertIn("bello", text.lower())

    def test_minion_button_sets_mode_then_plain_text_translates(self):
        minion_bot.handle_callback(
            "TOKEN",
            self.state,
            {"id": "cb", "data": "minion", "message": {"chat": {"id": 42}}, "from": {"id": 42}},
        )
        self.assertEqual(minion_bot.get_pending(self.state, 42), "minion")
        self.assertEqual(self.calls[0][0], "answerCallbackQuery")

        self.calls.clear()
        minion_bot.handle_message("TOKEN", self.state, self.message("спасибо"))
        self.assertIn("Перевод на миньонский", self.calls[-1][1]["text"])
        self.assertIsNone(minion_bot.get_pending(self.state, 42))

    def test_papoy_button_sets_mode_then_analyzes(self):
        minion_bot.handle_callback(
            "TOKEN",
            self.state,
            {"id": "cb", "data": "papoy", "message": {"chat": {"id": 42}}, "from": {"id": 42}},
        )
        self.calls.clear()
        minion_bot.handle_message("TOKEN", self.state, self.message("папа и банан"))
        self.assertIn("Анализатор папойности", self.calls[-1][1]["text"])

    def test_plain_message_gets_random_phrase_with_menu(self):
        minion_bot.handle_message("TOKEN", self.state, self.message("просто сообщение"))
        method, params = self.calls[-1]
        self.assertEqual(method, "sendMessage")
        self.assertIn("🎲", params["text"])
        self.assertIn("inline_keyboard", params["reply_markup"])

    def test_cancel_clears_pending_mode(self):
        minion_bot.set_pending(self.state, 42, "minion")
        minion_bot.handle_message("TOKEN", self.state, self.message("/cancel"))
        self.assertIsNone(minion_bot.get_pending(self.state, 42))

    def test_conversation_is_logged_in_and_out(self):
        buffer = io.StringIO()
        with redirect_stdout(buffer):
            minion_bot.handle_message("TOKEN", self.state, self.message("привет"))
        output = buffer.getvalue()
        self.assertIn("[IN]", output)
        self.assertIn('text="привет"', output)
        self.assertIn("[OUT]", output)
        self.assertIn("chat=42", output)

    def test_non_text_message_is_logged(self):
        buffer = io.StringIO()
        sticker_message = {"chat": {"id": 42}, "from": {"id": 42}, "sticker": {}}
        with redirect_stdout(buffer):
            minion_bot.handle_message("TOKEN", self.state, sticker_message)
        self.assertIn("<sticker>", buffer.getvalue())

    def test_stale_callback_still_sends_reply(self):
        calls = []

        def fake(token, method, params, timeout=30):
            calls.append((method, params))
            if method == "answerCallbackQuery":
                raise RuntimeError("Bad Request: query is too old")
            return True

        callback = {
            "id": "old", "data": "papoy",
            "message": {"chat": {"id": 42}},
            "from": {"id": 42},
        }
        with mock.patch.object(minion_bot, "api_call", side_effect=fake):
            with redirect_stdout(io.StringIO()), mock.patch("sys.stderr", io.StringIO()):
                minion_bot.handle_callback("TOKEN", self.state, callback)
        self.assertEqual([method for method, _ in calls], ["answerCallbackQuery", "sendMessage"])
        self.assertEqual(minion_bot.get_pending(self.state, 42), "papoy")

    def test_callback_is_logged(self):
        buffer = io.StringIO()
        callback = {
            "id": "cb", "data": "papoy",
            "message": {"chat": {"id": 42}},
            "from": {"id": 42, "username": "tester"},
        }
        with redirect_stdout(buffer):
            minion_bot.handle_callback("TOKEN", self.state, callback)
        output = buffer.getvalue()
        self.assertIn("[CALLBACK]", output)
        self.assertIn('data="papoy"', output)
        self.assertIn("user=(id=42 @tester)", output)


if __name__ == "__main__":
    unittest.main()
