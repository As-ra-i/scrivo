"""Integration tests for formatting and per-app policies, without preferences I/O."""

from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import numpy as np

from scrivo.dictionary import make_entry
from scrivo.profiles import (
    FEATURES, group_for, profile_values, trim_period, validate_profiles, writing_policy,
)
from scrivo.writing import WritingSession


CHAT = "com.kakao.KakaoTalkMac"
CODE = "com.apple.Terminal"
MAIL = "com.apple.mail"
ASSISTANT = "sh.paseo.desktop"
UNKNOWN = "org.example.plain"


def preferences(**overrides):
    values = dict(
        model_id="model", asr_language="auto", max_tokens=256,
        app_profiles_enabled=True, app_profiles={},
        dictionary_entries=[], custom_words="", note_usage=Mock(),
    )
    return SimpleNamespace(**{**values, **overrides})


def replacement():
    return make_entry("replacement", "스크리보", "Scrivo", "learned")


class TestProfiles(unittest.TestCase):
    def test_only_known_apps_and_explicit_groups(self):
        for name, identifiers in {
            "chat": [CHAT, "com.apple.iChat", "COM.HNC.DISCORD"],
            "assistant": [ASSISTANT, "com.openai.chat", "com.anthropic.claudefordesktop"],
            "document": [MAIL, "md.obsidian", "com.apple.Notes"],
            "code": [CODE, "com.microsoft.VSCode", "com.jetbrains.pycharm", "com.apple.dt.Xcode"],
            "": [UNKNOWN, None, "", "chat editor", CODE + ".test", "com.jetbrainsclone"],
        }.items():
            for bundle_id in identifiers:
                with self.subTest(app=bundle_id):
                    self.assertEqual(group_for(bundle_id), name)
            if name:
                self.assertEqual(group_for(name), name)

    def test_bundle_id_overrides_are_case_insensitive(self):
        prefs = preferences(app_profiles={CODE.lower(): {"protect_code": False},
                                           CHAT: {"trim_period": False}})
        self.assertFalse(writing_policy(prefs, CODE)["protect_code"])
        self.assertFalse(writing_policy(prefs, CHAT.lower())["trim_period"])

    def test_chat_only_trims_an_ordinary_terminal_period(self):
        self.assertEqual(trim_period("안녕. 내일 봐."), "안녕. 내일 봐")
        self.assertEqual(trim_period("Hello there."), "Hello there")
        for text in ["", ".", "...", "그렇지?", "그래!", "글쎄...", "3.14.", "1.",
                     "a@b.example.", "https://example.org/page.", "일정.txt.", "U.S.",
                     "Dr.", "abc_def.", "A.", "`task`.", "“안녕.”"]:
            with self.subTest(text=text):
                self.assertEqual(trim_period(text), text)

    def test_profiles_validate_and_drop_retired_rules(self):
        self.assertEqual(validate_profiles({
            "chat": {"cleanup": False, "trim_period": False}, "org.example.editor": {"lists": True},
        }), {"chat": {"trim_period": False}})
        for invalid in [
            None, [], "chat", {1: {}}, {"": {}}, {"bad/app": {}}, {"x" * 256: {}},
            {"chat": {"trim_period": "false"}}, {"chat": {"trim_period": 1}},
            {"unknown": {"auto_learn": True}}, {"chat": None},
        ]:
            with self.subTest(value=invalid), self.assertRaises(ValueError):
                validate_profiles(invalid)

    def test_app_outranks_group_which_outranks_presets(self):
        self.assertEqual(set(FEATURES), {"trim_period", "protect_code"})
        plain = dict(trim_period=False, protect_code=False)
        for app in (UNKNOWN, "", None, MAIL, ASSISTANT):
            self.assertEqual(writing_policy(preferences(), app), plain)
        prefs = preferences(app_profiles={
            "chat": {"trim_period": False}, CHAT: {"trim_period": True},
            CODE: {"protect_code": False}})
        self.assertTrue(writing_policy(prefs, CHAT)["trim_period"])
        self.assertFalse(writing_policy(prefs, "com.apple.iChat")["trim_period"])
        self.assertFalse(writing_policy(prefs, CODE)["protect_code"])
        prefs.app_profiles_enabled = False
        self.assertEqual(writing_policy(prefs, CHAT), plain)
        self.assertTrue(writing_policy(prefs, CODE)["protect_code"])
        self.assertFalse(profile_values(prefs, CODE)["protect_code"])


class TestWriting(unittest.TestCase):
    def test_the_models_words_and_marks_are_left_alone_in_every_language(self):
        for text in ["어 그니까 이거 이거 어떻게 할까요.", "내일 세 시, 아니 네 시에 만나.",
                     "이거 여기서 샀어", "월요일 수요일 금요일", "첫 번째, 녹음. 두 번째, 정리.",
                     "Um, so I think, uh, at four.", "えーと、会議は三時からですか。",
                     "git commit -m 스크리보.", "첫 문장이에요. " * 20]:
            for app in (MAIL, ASSISTANT, UNKNOWN, CODE):
                self.assertEqual(WritingSession(preferences(), app).finish(text), text)

    def test_recording_policy_and_hint_snapshot(self):
        first = make_entry("word", "SwiftUI")
        second = make_entry("word", "Paseo")
        second["apps"] = {ASSISTANT: 4}
        snippet = make_entry("snippet", "긴 문구", "민감한 본문 예시")
        prefs = preferences(dictionary_entries=[first, second, snippet, replacement()])
        session = WritingSession(prefs, ASSISTANT)
        self.assertEqual((session.model_id, session.max_tokens, session.asr_language),
                         ("model", 256, "auto"))
        self.assertEqual(session.custom_words, "Paseo, SwiftUI, 긴 문구, Scrivo")
        prefs.dictionary_entries = []
        prefs.model_id = "other"
        self.assertEqual(session.model_id, "model")
        self.assertEqual(session.custom_words, "Paseo, SwiftUI, 긴 문구, Scrivo")
        self.assertEqual(session.finish("스크리보에서 어떻게 할까요."),
                         "Scrivo에서 어떻게 할까요.")
        prefs.note_usage.assert_called_once()
        self.assertEqual(session.entries[-1]["apps"], {ASSISTANT: 1})
        self.assertEqual(WritingSession(prefs, ASSISTANT).finish("스크리보에서 어떻게 할까요."),
                         "스크리보에서 어떻게 할까요.")

    def test_legacy_spelling_hints_and_no_usage_without_a_match(self):
        self.assertEqual(WritingSession(preferences(custom_words="Qwen, MLX, Qwen")).custom_words,
                         "Qwen, MLX")
        prefs = preferences(dictionary_entries=[replacement()])
        self.assertEqual(WritingSession(prefs).finish("내일 어디서 만나나요."), "내일 어디서 만나나요.")
        prefs.note_usage.assert_not_called()

    def test_explicit_snippet_precedes_all_formatters_and_stays_literal(self):
        value = "  어 그니까 스크리보.\n어떻게 할까요."
        prefs = preferences(dictionary_entries=[make_entry("snippet", "검토 요청", value), replacement()])
        session = WritingSession(prefs, CHAT)
        self.assertEqual(session.finish("검토 요청."), value)
        self.assertTrue(session.expanded)
        self.assertEqual([item["count"] for item in session.entries], [1, 0])
        second = WritingSession(prefs, CHAT)
        self.assertEqual(second.finish("검토 요청?"), "검토 요청?")
        self.assertFalse(second.expanded)

    def test_only_the_spoken_trigger_is_hinted_and_not_in_terminal(self):
        prefs = preferences(dictionary_entries=[
            make_entry("snippet", "검토 요청", "긴 내용\n검토해 주세요."),
            make_entry("snippet", "인증번호", "숫자는 쓰지 마세요."),
        ])
        self.assertEqual(WritingSession(prefs, MAIL).custom_words, "검토 요청")
        self.assertEqual(WritingSession(prefs, CODE).custom_words, "")

    def test_template_cannot_be_triggered_by_silence_or_noise(self):
        prefs = preferences(dictionary_entries=[make_entry("snippet", "검토 요청", "긴 내용입니다.")])
        for sound in [np.zeros(16000), np.ones(800), np.random.default_rng(2).normal(0, .01, 24000)]:
            session = WritingSession(prefs)
            self.assertNotEqual(session.finish("검토 요청.", sound), "긴 내용입니다.")
            self.assertFalse(session.expanded)
        self.assertEqual(prefs.dictionary_entries[0]["count"], 0)

    def test_a_voiced_trigger_expands(self):
        prefs = preferences(dictionary_entries=[make_entry("snippet", "검토 요청", "긴 내용입니다.")])
        t = np.arange(16000) / 16000
        voice = sum(np.sin(2 * np.pi * 140 * k * t) / k for k in range(1, 6)) * .1
        self.assertEqual(WritingSession(prefs).finish("검토 요청.", voice), "긴 내용입니다.")

    def test_spoken_trigger_with_numbers_precedes_number_conversion(self):
        prefs = preferences(dictionary_entries=[make_entry("snippet", "세 시 안내", "세 시에 만나요.")])
        session = WritingSession(prefs)
        self.assertEqual(session.finish("3시 안내.", recognized="세 시 안내."), "세 시에 만나요.")
        self.assertEqual(prefs.dictionary_entries[0]["count"], 1)

    def test_code_destination_bypasses_even_user_replacements_and_snippets(self):
        for enabled in (False, True):
            prefs = preferences(app_profiles_enabled=enabled, dictionary_entries=[
                replacement(), make_entry("snippet", "코드 검토", "검토해 주세요."),
            ])
            for text in ("코드 검토.", "어 그니까 스크리보에서 할까요.", "스크리보."):
                with self.subTest(enabled=enabled, text=text):
                    session = WritingSession(prefs, CODE)
                    self.assertEqual(session.finish(text), text)
                    self.assertTrue(session.protected)
                    self.assertFalse(session.expanded)
            prefs.note_usage.assert_not_called()

    def test_any_formatter_exception_restores_original_and_skips_usage(self):
        text = "어 그니까 스크리보에서 어떻게 할까요."
        for name in ("expand_snippet", "trim_period", "replace_words"):
            with self.subTest(step=name), patch("scrivo.writing." + name, side_effect=RuntimeError) as f:
                prefs = preferences(dictionary_entries=[replacement()])
                session = WritingSession(prefs, CHAT)
                self.assertEqual(session.finish(text, [0.]), text)
                f.assert_called_once()
                self.assertTrue(session.protected)
                prefs.note_usage.assert_not_called()

    def test_usage_failures_do_not_lose_text(self):
        prefs = preferences(dictionary_entries=[replacement()])
        prefs.note_usage.side_effect = OSError
        result = WritingSession(prefs, MAIL).finish("스크리보에서 하실까요.")
        self.assertEqual(result, "Scrivo에서 하실까요.")
        prefs.note_usage.assert_called_once()
        with patch("scrivo.writing.record_usage", side_effect=ValueError):
            self.assertEqual(WritingSession(prefs, CHAT).finish("스크리보."), "Scrivo")

    def test_broken_dictionary_hints_do_not_block_ordinary_dictation(self):
        prefs = preferences(dictionary_entries=[replacement()])
        session = WritingSession(prefs, MAIL)
        with patch("scrivo.writing.select_hints", side_effect=ValueError):
            self.assertEqual(session.custom_words, "")
        self.assertEqual(session.finish("지금 몇 시야."), "지금 몇 시야.")


if __name__ == "__main__":
    unittest.main()
