"""Regression tests for local vocabulary, edit detection and exact phrase expansion."""

import unicodedata
import json
import unittest
from concurrent.futures import ThreadPoolExecutor

from scrivo.dictionary import (
    MAX_HINT_CHARS, MAX_HINTS, MAX_SNIPPET, MAX_SOURCE, CorrectionTracker,
    detect_corrections, expand_snippet, make_entry, record_usage, replace_words,
    search_entries, select_hints, valid_entry,
)


def replacement(source="스크리보", target="Scrivo", origin="manual"):
    return make_entry("replacement", source, target, origin)


class TestEntries(unittest.TestCase):
    def test_creation_and_compact_entries(self):
        first = make_entry("word", "  Qwen  ")
        second = replacement("스크리보", " Scrivo ", "learned")
        self.assertEqual(first, {"kind": "word", "source": "Qwen", "target": "",
                                 "origin": "manual", "count": 0, "last_used": 0.0, "apps": {}})
        self.assertEqual(second["origin"], "learned")
        self.assertEqual(second["target"], "Scrivo")
        self.assertIsNot(first["apps"], second["apps"])
        self.assertTrue(valid_entry({"kind": "word", "source": "Qwen"}))
        self.assertTrue(valid_entry({"kind": "replacement", "source": "abc", "target": "ABC"}))

    def test_invalid_edits(self):
        for args in [
            ("other", "a"), ("word", ""), ("word", "   "), ("word", ","),
            ("word", "one,two"), ("word", "a\nb"), ("word", "a", "b"),
            ("replacement", "Scrivo", "Scrivo"), ("replacement", "a", ""),
            ("replacement", "foo", "hello\nworld"), ("word", "a", "", "untrusted"),
            ("word", "x" * (MAX_SOURCE + 1)), ("snippet", "abc", "x" * (MAX_SNIPPET + 1)),
            ("snippet", "hi", " \n\t"), ("snippet", "a", "no\x00thanks"),
            ("word", "a\u202eb"), ("word", 123), ("word", None),
        ]:
            with self.subTest(args=args[:2]), self.assertRaises(ValueError):
                make_entry(*args)
        for item in [None, {}, [], True, {"kind": "word", "source": {}}]:
            self.assertFalse(valid_entry(item))

    def test_search_origin_and_target(self):
        word = make_entry("word", "MLX")
        entry = replacement(origin="learned")
        snippet = make_entry("snippet", "코드 검토", "코드를 검토하고\n결과를 알려 줘.")
        entries = [word, entry, snippet, None]
        self.assertEqual(search_entries(entries, "sCRiVo"), [entry])
        self.assertEqual(search_entries(entries, "스크리"), [entry])
        self.assertEqual(search_entries(entries, "결과"), [snippet])
        self.assertEqual(search_entries(entries, origin="manual"), [word, snippet])
        self.assertEqual(search_entries(entries, kind="word", origin="learned"), [])
        self.assertIs(search_entries(entries, kind="replacement")[0], entry)


class TestHints(unittest.TestCase):
    def test_existing_prefs_and_dictionary(self):
        entries = [make_entry("word", "MLX"), replacement(),
                   make_entry("snippet", "코드 검토", "긴 설명 문구"), None]
        self.assertEqual(select_hints("  Qwen,, MLX, qwen  ", entries), "Qwen, MLX, Scrivo")
        self.assertEqual(select_hints("", []), "")
        self.assertEqual(select_hints("A, B", []), "A, B")

    def test_priority_includes_time_frequency_and_app(self):
        now = 200 * 86400
        one, two, three = [make_entry("word", term) for term in ("One", "Two", "Three")]
        entries = [one, two, three]
        one.update(count=2, last_used=now, apps={"org.example.editor": 2})
        two.update(count=5, last_used=now - 150 * 86400)
        three.update(count=5, last_used=now)
        self.assertEqual(select_hints("", entries, now=now), "Three, One, Two")
        self.assertTrue(select_hints("", entries, "org.example.editor", now=now).startswith("One, "))
        self.assertTrue(select_hints("Other", entries, now=now).endswith(", Other"))

    def test_oversized_dictionary_does_not_truncate_terms(self):
        words = [f"Item{i}" for i in range(100)]
        hints = select_hints(",".join(words), [])
        self.assertEqual(hints.split(", "), words[:MAX_HINTS])
        long = ["L" * 78 + str(i) for i in range(100)]
        hints = select_hints(", ".join(long), [])
        self.assertLessEqual(len(hints), MAX_HINT_CHARS)
        self.assertTrue(all(word in long for word in hints.split(", ")))

    def test_active_snippet_triggers_are_bounded_and_never_include_their_body(self):
        triggers = [make_entry("snippet", "호출 " + str(i), "본문 " + str(i)) for i in range(12)]
        triggers[-1]["apps"] = {"org.example": 3}
        hints = select_hints("", triggers, "org.example", include_triggers=True).split(", ")
        self.assertEqual(len(hints), 6)
        self.assertEqual(hints[0], "호출 11")
        self.assertNotIn("본문", " ".join(hints))

    def test_hints_exclude_links_and_unusable_data(self):
        entries = [replacement("사이트", "https://example.test"),
                   make_entry("snippet", "hello", "never include a snippet"),
                   {"kind": "word", "source": "Hello", "count": "broken", "apps": 1},
                   {"kind": "word", "source": None}]
        self.assertEqual(select_hints("hi,broken\nentry,", entries), "hi, Hello")


class TestReplacements(unittest.TestCase):
    def test_korean_particles_preserved(self):
        entries = [replacement()]
        for suffix in ("", "를", "을", "에서", "는", "에게", "가", "의", "와", "도", "으로",
                       "으로부터", "에서만", "에서부터는", "한테서", "인가요", "이랑도", "라고"):
            with self.subTest(suffix=suffix):
                self.assertEqual(replace_words(f"오늘 스크리보{suffix} 써 봐.", entries),
                                 f"오늘 Scrivo{suffix} 써 봐.")
        self.assertEqual(replace_words("scrivo에서 scrivo를", [replacement("scrivo", "Scrivo")]),
                         "Scrivo에서 Scrivo를")

    def test_substrings_and_compounds_not_changed(self):
        for text in ["스크리보스", "뉴스크리보", "스크리보드", "스크리보에서만든", "스크리보의미",
                     "스크리보에서Here", "스크리보는것", "스크리보2", "스크리보_테스트",
                     "Test스크리보", "abc스크리보는", "테스트-스크리보", "스크리보-v2"]:
            with self.subTest(text=text):
                self.assertEqual(replace_words(text, [replacement()]), text)

    def test_quotes_punctuation_and_non_latin(self):
        text = "🍏 ‘스크리보’와 “스크리보”, 스크리보! 스크리보?\n'스크리보'。"
        self.assertEqual(replace_words(text, [replacement()]), text.replace("스크리보", "Scrivo"))
        self.assertEqual(replace_words("C++은 C에는 없어요.", [replacement("C", "C언어")]),
                         "C++은 C언어에는 없어요.")

    def test_longest_match_without_chaining(self):
        entries = [replacement("비주얼", "Visual"), replacement("비주얼 코드", "VS Code"),
                   replacement("VS Code", "Editor"), replacement("코드", "code")]
        self.assertEqual(replace_words("비주얼   코드를 비주얼 코드, VS CODE.", entries),
                         "VS Code를 VS Code, Editor.")
        self.assertEqual(replace_words("비주얼\n코드", entries), "Visual\ncode")
        self.assertEqual(replace_words("비주얼\u2028코드", entries), "Visual\u2028code")
        self.assertEqual(replace_words("비주얼" + " " * 10000 + "코드", entries), "VS Code")
        self.assertEqual(replace_words("스크리보", [replacement(), replacement("Scrivo", "다른 말")]),
                         "Scrivo")

    def test_nfd_input_only_changes_matched_characters(self):
        prefix, word, suffix = (unicodedata.normalize("NFD", s) for s in
                                ("Café 앞에 ", "스크리보", "에서 써 봐."))
        text = prefix + word + suffix
        entries = [replacement()]
        self.assertEqual(replace_words(text, entries), prefix + "Scrivo" + suffix)
        self.assertTrue(record_usage(text, entries))
        self.assertEqual(entries[0]["count"], 1)
        self.assertEqual(detect_corrections(text, prefix + "Scrivo" + suffix), [("스크리보", "Scrivo")])

    def test_manual_entry_beats_learned_for_same_trigger(self):
        for entries in ([replacement(origin="learned"), replacement(target="SCRIVO")],
                        [replacement(target="SCRIVO"), replacement(origin="learned")]):
            self.assertEqual(replace_words("스크리보", entries), "SCRIVO")

    def test_protected_context(self):
        entries = [replacement("scrivo", "Scrivo"), replacement()]
        for text in [
            "https://example.test/scrivo?q=스크리보", "scrivo.example.test", "mail@scrivo.test",
            "scrivo@example.test", "www.example.test/스크리보", "스크리보.py", "scrivo()",
            "/tmp/scrivo", "./스크리보", "~/스크리보", "dir/scrivo", "스크리보=YES", "@scrivo",
            "#scrivo", "--scrivo", "<scrivo value='스크리보'>", "let name = scrivo",
            "`scrivo`", "```python\nprint(scrivo)\n스크리보\n```", "`scrivo never closed",
        ]:
            with self.subTest(text=text):
                self.assertEqual(replace_words(text, entries), text)
        text = "스크리보는 `scrivo` 또는 https://example.test/scrivo 로 써. 스크리보."
        self.assertEqual(replace_words(text, entries), text.replace("스크리보", "Scrivo"))

    def test_no_replacement_for_word_hints_or_invalid_entries(self):
        text = "스크리보를 써."
        entries = [None, make_entry("word", "스크리보"),
                   {"kind": "replacement", "source": "스크리보", "target": ""}]
        self.assertIs(replace_words(text, entries), text)
        self.assertEqual(replace_words("", [replacement()]), "")

    def test_snippets_require_whole_utterance(self):
        expansion = "  첫 줄\n스크리보에서 고쳐 줘.\n"
        entries = [make_entry("snippet", "코드 검토", expansion), replacement()]
        for text in ("코드 검토", " 코드  검토  ", "코드 검토.", "코드 검토。"):
            self.assertEqual(expand_snippet(text, entries), expansion)
        for text in ("", "코드 검토?", "코드 검토!", "코드 검토를", "이 코드 검토",
                     "코드 검토 요청", "코드 검토..", "코드\n검토", "코드\u2028검토", "스크리보"):
            self.assertIsNone(expand_snippet(text, entries))
        entries.append(make_entry("snippet", "코드 검토.", "명시적"))
        self.assertEqual(expand_snippet("코드 검토.", entries), "명시적")


class TestUsage(unittest.TestCase):
    def test_only_actual_matches_are_counted(self):
        word, fix = make_entry("word", "MLX"), replacement()
        entries = [word, fix]
        self.assertTrue(record_usage("스크리보를 Scrivo에. mlx와 MLX. `MLX`", entries,
                                     "org.editor", now=123))
        self.assertEqual((word["count"], fix["count"]), (2, 2))
        self.assertEqual(fix["last_used"], 123)
        self.assertEqual(fix["apps"], {"org.editor": 2})
        self.assertFalse(record_usage("비슷한 스크리보드", entries, "org.editor"))
        self.assertEqual(fix["count"], 2)

    def test_snippet_does_not_increment_other_words(self):
        trigger = make_entry("snippet", "코드 검토", "출력")
        word = make_entry("word", "코드")
        self.assertTrue(record_usage("코드 검토.", [trigger, word]))
        self.assertEqual((trigger["count"], word["count"]), (1, 0))

    def test_no_arbitrary_titles_saved_and_app_statistics_are_bounded(self):
        word = make_entry("word", "Scrivo")
        record_usage("Scrivo", [word], "user's document title")
        self.assertFalse(word["apps"])
        for i in range(30):
            record_usage("Scrivo", [word], f"org.app{i}")
        self.assertEqual(len(word["apps"]), 24)
        self.assertIn("org.app29", word["apps"])


class TestDetection(unittest.TestCase):
    def test_extract_approved_spelling_candidates(self):
        for source, target in [
            ("스크리보", "Scrivo"), ("파세오", "Paseo"), ("큐웬", "Qwen"),
            ("옵시디언", "Obsidian"), ("스위프트 유아이", "SwiftUI"),
            ("챗지피티", "ChatGPT"), ("깃허브", "GitHub"), ("지피티", "GPT"),
            ("파이썬", "Python"), ("아이폰", "iPhone"),
            ("엑스코드", "Xcode"), ("에이아이", "AI"), ("테스트 플라이트", "TestFlight"),
            ("scrivo", "Scrivo"), ("open ai", "OpenAI"), ("메세지", "메시지"),
            ("홍길돈", "홍길동"), ("스크리브", "스크리보"), ("Whispr", "Whisper"),
            # Fixes made in real dictations.
            ("재미나이", "제미나이"), ("리티놀", "레티놀"), ("클라우드", "클로드"), ("쏘넷", "소넷"),
            ("컨텍스", "컨텍스트"), ("고언 국어", "고원국어"), ("요금대지", "요금제지"),
            ("Cloud code", "Claude Code"), ("클라우드 코드", "Claude Code"), ("시대인지", "시대인재"),
            ("커서", "Cursor"),
        ]:
            with self.subTest(source=source, target=target):
                before = f"🍏 오늘 {source}에서 확인해."
                after = f"🍏 오늘 {target}에서 확인해."
                self.assertEqual(detect_corrections(before, after), [(source, target)])

    def test_paired_korean_particles_with_different_batchim(self):
        self.assertEqual(detect_corrections("이제 스크립을 켜", "이제 Scrivo를 켜"), [("스크립", "Scrivo")])
        self.assertEqual(detect_corrections("스너그가 좋아", "Snug이 좋아"), [("스너그", "Snug")])
        self.assertEqual(detect_corrections("제미날을 써", "제미나이를 써"), [("제미날", "제미나이")])
        # Do not strip '이' from a vowel-final stem like 제미나이.
        self.assertEqual(detect_corrections("제미나이 봐", "제미나이가 봐"), [])

    def test_skip_grammar_and_meaning_edits(self):
        for before, after in [
            ("", "Scrivo"), ("스크리보", ""), ("스크리보.", "스크리보?"),
            ("저녁에 봐.", "저녁에 봐."), ("확인해", "확인해 줘"), ("가자", "가지 말자"),
            ("내일 만나요", "모레 만나요"), ("오전", "오후"), ("월요일에", "금요일에"),
            ("오늘 3시", "오늘 4시"), ("좋아요", "싫어요"), ("cancel", "accept"),
            ("paid", "unpaid"), ("enabled", "disabled"),
            ("한번 보러 갑니다", "한번 보러 갑니까"), ("그건 홍길동이다", "그건 홍길동이지"),
            ("기능을 봐", "기능이 봐"), ("검토해서", "검토하고"), ("가능", "불가능"),
            ("보내줘", "보내 줘"), ("스크리보를", "스크리보는"),
            ("A" * 5000 + " 스크리보", "A" * 5000 + " Scrivo"),
        ]:
            with self.subTest(before=before[:40], after=after[:40]):
                self.assertEqual(detect_corrections(before, after), [])

    def test_replacements_work_without_spaces(self):
        for text, source, target, expected in [
            ("コーデックを開いて", "コーデック", "Codex", "Codexを開いて"),
            ("今日はコーデックです", "コーデック", "Codex", "今日はCodexです"),
            ("打开云代码看看", "云代码", "Claude Code", "打开Claude Code看看"),
            ("请用codex写", "codex", "Codex", "请用Codex写"),
            ("アイデアを出す", "アイ", "AI", "アイデアを出す"),
            ("codexes", "codex", "Codex", "codexes"),
            ("코덱스북", "코덱스", "Codex", "코덱스북"),
        ]:
            with self.subTest(text=text):
                self.assertEqual(replace_words(text, [make_entry("replacement", source, target)]), expected)

    def test_a_clause_without_spaces_is_not_a_word(self):
        self.assertEqual(detect_corrections("明日の会議は三時", "明日の会議は四時"), [])

    def test_sound_does_not_matter(self):
        for source, target in [("코드 리스트", "코덱스"), ("스크리보", "Paseo"),
                               ("コーデック", "コーデックス"), ("कोडेक", "कोडेक्स")]:
            with self.subTest(source=source):
                self.assertEqual(detect_corrections(source, target), [(source, target)])
        self.assertEqual(detect_corrections("스크리보가 좋아", "Scrivo를 좋아"), [("스크리보", "Scrivo")])

    def test_ignore_sensitive_context_and_code(self):
        for prefix in ("비밀번호 ", "계좌 ", "암호 ", "인증 코드 ", "access token ", "PIN ",
                       "아이디 ", "API key ", "0000 ", "mail@example.test ", "https://example.test/",
                       "password: ", "`", "name="):
            with self.subTest(prefix=prefix):
                self.assertEqual(detect_corrections(prefix + "스크리보", prefix + "Scrivo"), [])


    def test_several_fixes_in_one_dictation_and_added_text(self):
        self.assertEqual(
            detect_corrections("재미나이랑 스크리보를 오늘 써 보고 리티놀도 샀어.",
                               "제미나이랑 Scrivo를 오늘 써 보고 레티놀도 샀어. 고마워"),
            [("재미나이", "제미나이"), ("스크리보", "Scrivo"), ("리티놀", "레티놀")])

    def test_distant_number_does_not_block_a_fix(self):
        head = "2026년 회의가 끝나고 나서 이제 "
        self.assertEqual(detect_corrections(head + "스크리보를 켜", head + "Scrivo를 켜"),
                         [("스크리보", "Scrivo")])


class TestTracker(unittest.TestCase):
    def test_different_mishearings_count_together_and_survive_a_restart(self):
        tracker = CorrectionTracker()
        self.assertEqual(tracker.observe("코드 X를 켜", "코덱스를 켜", now=1000), [])
        state = json.loads(json.dumps(tracker.state()))
        tracker = CorrectionTracker()
        tracker.restore(state)
        self.assertEqual(tracker.observe("코드 리스트를 켜", "코덱스를 켜", now=1001), [("", "코덱스")])
        again = CorrectionTracker(threshold=1)
        again.restore(json.loads(json.dumps(tracker.state())))
        self.assertEqual(again.observe("코드 X를 켜", "코덱스를 켜", now=1002), [])
        for bad in (None, [], {"pending": [1, ["a"], ["", "", 1, 1]], "seen": [3, ["x"]]}):
            again.restore(bad)

    def test_word_first_then_replacement(self):
        tracker = CorrectionTracker()
        self.assertFalse(tracker.observe("코드 X를 켜", "코덱스를 켜"))
        self.assertEqual(tracker.observe("코드 X를 켜", "코덱스를 켜"), [("", "코덱스")])
        known = ["코덱스"]
        self.assertFalse(tracker.observe("코드 X를 켜", "코덱스를 켜", known=known))
        self.assertFalse(tracker.observe("코드 리스트를 켜", "코덱스를 켜", known=known))
        self.assertEqual(tracker.observe("코드 X를 켜", "코덱스를 켜", known=known),
                         [("코드 X", "코덱스")])
        self.assertFalse(tracker.observe("코드 X를 켜", "코덱스를 켜", known=known))

    def test_expiration_and_conflicting_preference(self):
        tracker = CorrectionTracker(ttl_seconds=30)
        self.assertFalse(tracker.observe("스크리보", "Scrivo", now=0))
        self.assertFalse(tracker.observe("스크리보", "Scrivo", now=30))
        self.assertFalse(tracker.observe("스크리보", "SCRIVO", now=31))
        self.assertFalse(tracker.observe("스크리보", "Scrivo", now=32))
        self.assertEqual(tracker.observe("스크리보", "Scrivo", now=33), [("", "Scrivo")])

    def test_reset_and_rejection(self):
        tracker = CorrectionTracker(threshold=1)
        pair = ("", "Scrivo")
        for _ in range(2):
            tracker.dismiss(*pair)
            self.assertFalse(tracker.observe("스크리보", "Scrivo"))
            tracker.clear()
            self.assertEqual(tracker.observe("스크리보", "Scrivo"), [pair])
            tracker.clear()

    def test_one_proposal_even_with_concurrent_calls(self):
        tracker = CorrectionTracker()
        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(lambda _: tracker.observe("스크리보", "Scrivo"), range(12)))
        self.assertEqual(results.count([("", "Scrivo")]), 1)


if __name__ == "__main__":
    unittest.main()
