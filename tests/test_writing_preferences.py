"""Storage and migration contracts using only ephemeral keys and in-memory defaults."""

import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from cryptography.fernet import Fernet

from scrivo.dictionary import make_entry, record_usage, select_hints
from scrivo.preferences import Preferences, _DEFAULTS, _PREFERENCE_KEYS
from scrivo.private_dictionary import PrivateDictionary
from scrivo.writing_preferences import WRITING_DEFAULTS


_TOKEN = "personal_dictionary_v1"


class MemoryKey:
    """Simulate initial creation, reuse, a locked keychain and a new installation."""

    def __init__(self):
        self.key = None
        self.calls = []
        self.locked = False

    def __call__(self, create):
        self.calls.append(create)
        if self.locked or (not create and self.key is None):
            raise OSError("Unavailable")
        if self.key is None:
            self.key = Fernet.generate_key()
        return self.key


class MemoryPreferences(Preferences):
    """Use the actual properties, without opening NSUserDefaults or a backup file."""

    def __init__(self, key_source, state=None):
        self.state = dict(state or {})
        self._defaults = SimpleNamespace(objectForKey_=self._get)
        self.writes = []
        with patch("scrivo.writing_preferences.PrivateDictionary",
                   return_value=PrivateDictionary(key_source=key_source)):
            self._init_writing()

    def _get(self, key):
        return self.state.get(key, _DEFAULTS.get(key))

    def _set(self, key, value):
        self.writes.append(key)
        self.state[key] = value


class StorageTest(unittest.TestCase):
    def setUp(self):
        self.real_keys = self.enterContext(
            patch("scrivo.private_dictionary._keychain_key",
                  side_effect=AssertionError("Tests must not contact Keychain")))
        self.real_defaults = self.enterContext(patch("scrivo.preferences.NSUserDefaults"))
        self.real_defaults.standardUserDefaults.side_effect = AssertionError("No system preferences")
        self.keys = MemoryKey()
        self.prefs = MemoryPreferences(self.keys)
        self.word = make_entry("word", "가상제품")
        self.correction = make_entry("replacement", "스크리보", "Scrivo", "learned")
        self.snippet = make_entry("snippet", "코드 검토", "코드를 검토해 줘.\n변경점도 알려 줘. 💡")
        self.entries = [self.word, self.correction, self.snippet]

    def tearDown(self):
        self.real_keys.assert_not_called()
        self.real_defaults.standardUserDefaults.assert_not_called()


class TestPrivateDictionary(StorageTest):
    def test_empty_dictionary_does_not_request_a_key(self):
        store = PrivateDictionary(key_source=self.keys)
        self.assertEqual(store.read(""), [])
        self.assertEqual(self.prefs.dictionary_entries, [])
        self.assertFalse(self.keys.calls)
        self.assertFalse(self.prefs.writes)

    def test_round_trip_is_private_and_reads_are_isolated(self):
        store = PrivateDictionary(key_source=self.keys)
        token = store.encode(self.entries, "")
        self.assertTrue(token)
        self.assertTrue(token.isascii())
        for entry in self.entries:
            self.assertNotIn(entry["source"], token)
        self.assertNotIn(self.snippet["target"], token)
        first = store.read(token)
        self.assertEqual(first, self.entries)
        first[0]["source"] = "변경됨"
        first[0]["apps"]["org.example.app"] = 5
        first.pop()
        self.assertEqual(store.read(token), self.entries)
        self.assertEqual(self.keys.calls, [True])
        reopened = PrivateDictionary(key_source=self.keys)
        self.assertEqual(reopened.read(token), self.entries)
        self.assertEqual(self.keys.calls, [True, False])

    def test_no_replacement_key_when_old_library_is_unreadable(self):
        prior = PrivateDictionary(key_source=self.keys).encode(self.entries, "")
        missing = MemoryKey()
        store = PrivateDictionary(key_source=missing)
        with self.assertRaises(OSError):
            store.encode([], prior)
        self.assertEqual(missing.calls, [False])
        self.assertIsNone(missing.key)
        self.assertEqual(PrivateDictionary(key_source=self.keys).read(prior), self.entries)

    def test_corrupt_or_unrelated_backup_does_not_wipe_valid_cache(self):
        store = PrivateDictionary(key_source=self.keys)
        token = store.encode(self.entries, "")
        self.assertEqual(store.read(token), self.entries)
        unrelated = PrivateDictionary(key_source=MemoryKey()).encode([], "")
        for bad in ("missing data", unrelated):
            with self.assertRaises(OSError):
                store.read(bad)
            with self.assertRaises(OSError):
                store.encode([], bad)
            self.assertEqual(store.read(token), self.entries)

    def test_failure_does_not_expose_or_write_partial_contents(self):
        self.keys.locked = True
        with self.assertRaises(OSError) as error:
            self.prefs.dictionary_entries = self.entries
        self.assertNotIn(self.snippet["target"], str(error.exception))
        self.assertEqual(self.prefs.state, {})
        self.assertFalse(self.prefs.writes)


class TestDictionaryPreferences(StorageTest):
    def test_backup_contains_only_ciphertext_after_saving(self):
        self.prefs.dictionary_entries = self.entries
        self.assertEqual(self.prefs.writes, [_TOKEN])
        backup = json.dumps(self.prefs.state, ensure_ascii=False)
        self.assertNotIn(self.word["source"], backup)
        self.assertNotIn(self.correction["source"], backup)
        self.assertNotIn(self.snippet["target"].splitlines()[0], backup)
        reopened = MemoryPreferences(self.keys, json.loads(backup))
        self.assertEqual(reopened.dictionary_entries, self.entries)
        self.assertEqual(reopened.custom_words, self.word["source"])
        self.assertFalse(reopened.writes)

    def test_keychain_recovery_preserves_existing_ciphertext_without_prompting(self):
        self.prefs.dictionary_entries = self.entries
        self.keys.locked = True
        locked = MemoryPreferences(self.keys, self.prefs.state)
        self.assertEqual(locked.dictionary_entries, [])
        self.assertTrue(locked.dictionary_unavailable)
        with self.assertRaises(OSError):
            locked.dictionary_entries = []
        self.assertEqual(locked.state, self.prefs.state)
        self.assertFalse(locked.writes)
        self.assertEqual(self.keys.calls, [True, False])
        self.keys.locked = False
        self.assertEqual(locked.dictionary_entries, self.entries)
        self.assertFalse(locked.dictionary_unavailable)

    def test_edit_before_first_read_must_also_preserve_locked_library(self):
        self.prefs.dictionary_entries = self.entries
        self.keys.locked = True
        locked = MemoryPreferences(self.keys, self.prefs.state)
        with self.assertRaises(OSError):
            locked.dictionary_entries = [self.word]
        self.assertEqual(locked.state, self.prefs.state)
        self.assertFalse(locked.writes)

    def test_legacy_read_is_lazy_and_migration_commits_in_safe_order(self):
        state = {"custom_words": " MLX, Qwen,mlx, ,"}
        prefs = MemoryPreferences(self.keys, state)
        self.assertEqual([e["source"] for e in prefs.dictionary_entries], ["MLX", "Qwen"])
        self.assertFalse(prefs.writes)
        self.assertFalse(self.keys.calls)
        prefs.dictionary_entries = prefs.dictionary_entries + [self.correction]
        self.assertEqual(prefs.writes, [_TOKEN, "custom_words"])
        self.assertEqual(prefs.state["custom_words"], "")
        self.assertEqual(prefs.custom_words, "MLX, Qwen")
        self.assertEqual(prefs.dictionary_entries[-1], self.correction)

    def test_legacy_unusual_tokens_are_preserved_then_editable(self):
        unusual = ["MLX", "📚", "단" * 110, "C++", "Qwen"]
        prefs = MemoryPreferences(self.keys, {"custom_words": ", ".join(unusual)})
        entries = prefs.dictionary_entries
        self.assertFalse(prefs.dictionary_unavailable)
        self.assertEqual([e["source"] for e in entries], unusual)
        prefs.dictionary_entries = entries + [self.snippet]
        reopened = MemoryPreferences(self.keys, prefs.state)
        self.assertEqual([e["source"] for e in reopened.dictionary_entries[:-1]], unusual)
        reopened.save_spelling_words("MLX, C++, Qwen, 새단어")
        self.assertEqual(reopened.custom_words, "MLX, C++, Qwen, 새단어")
        self.assertEqual(reopened.dictionary_entries[-1], self.snippet)

    def test_failed_upgrade_keeps_readable_legacy_data(self):
        old = {"custom_words": "기존 단어, SwiftUI"}
        prefs = MemoryPreferences(self.keys, old)
        self.keys.locked = True
        with self.assertRaises(OSError):
            prefs.save_spelling_words("추가 단어")
        self.assertEqual(prefs.state, old)
        self.assertEqual(prefs.custom_words, old["custom_words"])
        self.assertFalse(prefs.writes)

    def test_editing_visible_words_preserves_other_entries_and_learned_metadata(self):
        self.word.update(count=3, last_used=45.0, apps={"org.editor": 3})
        self.prefs.dictionary_entries = self.entries
        self.prefs.writes.clear()
        self.prefs.save_spelling_words(self.prefs.custom_words)
        self.assertFalse(self.prefs.writes)
        self.prefs.custom_words = "가상제품, Xcode"
        self.assertEqual(self.prefs.dictionary_entries,
                         [self.word, make_entry("word", "Xcode"), self.correction, self.snippet])
        self.assertEqual(self.prefs.writes, [_TOKEN])
        self.assertNotIn("custom_words", self.prefs.state)

    def test_invalid_or_duplicate_entries_rejected_before_any_key_request(self):
        for items in (None, {"unexpected": "shape"}, [{"kind": "unknown"}],
                      [make_entry("word", "MLX"), make_entry("word", "mlx")]):
            with self.assertRaises(ValueError):
                self.prefs.dictionary_entries = items
        self.assertFalse(self.keys.calls)
        self.assertFalse(self.prefs.writes)

    def test_usage_reprioritizes_in_memory_and_persists_only_after_flush(self):
        self.prefs.dictionary_entries = self.entries
        self.prefs.writes.clear()
        snapshot = self.prefs.dictionary_entries
        self.assertTrue(record_usage("스크리보를 써.", snapshot, "org.editor", now=100.0))
        self.prefs.note_usage(snapshot)
        snapshot[1]["apps"]["org.editor"] = 100
        self.assertEqual(self.prefs.dictionary_entries[1]["apps"], {"org.editor": 1})
        self.assertTrue(select_hints("", self.prefs.dictionary_entries,
                                    "org.editor", now=100).startswith("Scrivo"))
        self.assertFalse(self.prefs.writes)
        self.assertEqual(MemoryPreferences(self.keys, self.prefs.state).dictionary_entries,
                         self.entries)
        self.prefs.flush_usage()
        self.prefs.flush_usage()
        self.assertEqual(self.prefs.writes, [_TOKEN])
        reopened = MemoryPreferences(self.keys, self.prefs.state)
        self.assertEqual(reopened.dictionary_entries[1]["count"], 1)
        self.assertEqual(reopened.dictionary_entries[1]["last_used"], 100.0)
        self.assertEqual(reopened.dictionary_entries[1]["apps"], {"org.editor": 1})
        self.assertNotIn("org.editor", json.dumps(self.prefs.state))

    def test_usage_does_not_force_migration_or_prompt_for_a_key(self):
        prefs = MemoryPreferences(self.keys, {"custom_words": "SwiftUI"})
        snapshot = prefs.dictionary_entries
        record_usage("SwiftUI", snapshot, "org.editor", now=1)
        prefs.note_usage(snapshot)
        prefs.flush_usage()
        self.assertEqual(prefs.dictionary_entries[0]["count"], 1)
        self.assertFalse(self.keys.calls)
        self.assertFalse(prefs.writes)


class TestWritingSettings(StorageTest):
    def test_writing_options_are_backed_up_and_independently_configurable(self):
        self.assertTrue(set(WRITING_DEFAULTS).issubset(_PREFERENCE_KEYS))
        self.assertTrue(self.prefs.auto_learn_enabled)
        self.assertFalse(self.prefs.app_profiles_enabled)
        for key in WRITING_DEFAULTS:
            if key.endswith("_enabled") and key != "samples_enabled":  # beta only
                setattr(self.prefs, key, not getattr(self.prefs, key))
        restored = MemoryPreferences(self.keys, self.prefs.state)
        for key, default in WRITING_DEFAULTS.items():
            if key.endswith("_enabled") and key != "samples_enabled":  # beta only
                self.assertIs(getattr(restored, key), not default)
        self.assertFalse(self.keys.calls)

    def test_invalid_profiles_do_not_dirty_settings(self):
        self.prefs.app_profiles = {"chat": {"trim_period": False}, "org.app": {"protect_code": True}}
        expected = self.prefs.app_profiles
        with self.assertRaises(ValueError):
            self.prefs.app_profiles = {"chat": {"trim_period": "no"}}
        self.assertEqual(self.prefs.app_profiles, expected)
        self.prefs.state["app_profiles_json"] = "not a JSON object"
        self.assertEqual(self.prefs.app_profiles, {})


if __name__ == "__main__":
    unittest.main()
