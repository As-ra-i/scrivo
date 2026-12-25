"""Beta startup, one-time migration and channel isolation, without real Mac settings."""
from copy import deepcopy
import json
import os
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, mock_open, patch

from cryptography.fernet import Fernet

from scrivo import BETA_BUNDLE_IDENTIFIER, BETA_NAME, STABLE_BUNDLE_IDENTIFIER
from scrivo import preferences as config
from scrivo import private_dictionary as storage
from scrivo.dictionary import make_entry
from scrivo.private_dictionary import PrivateDictionary
from scrivo.writing import WritingSession


class FakeDefaults:
    def __init__(self):
        self.stable = {}
        self.beta = {}
        self.registered = {}
        self.reads = []

    def registerDefaults_(self, defaults):
        self.registered = dict(defaults)

    def objectForKey_(self, key):
        return self.beta.get(key, self.registered.get(key))

    def setObject_forKey_(self, value, key):
        self.beta[key] = value

    def persistentDomainForName_(self, name):
        self.reads.append(name)
        if name == STABLE_BUNDLE_IDENTIFIER:
            return self.stable
        if name == BETA_BUNDLE_IDENTIFIER:
            return SimpleNamespace(objectForKey_=self.beta.get)
        return None

    def synchronize(self):
        return True


class BetaPreferencesTest(unittest.TestCase):
    def setUp(self):
        self.defaults = FakeDefaults()
        self.keys = {name: Fernet.generate_key() for name in (STABLE_BUNDLE_IDENTIFIER, BETA_BUNDLE_IDENTIFIER)}
        self.locked = False

        def key(create, *, domain=BETA_BUNDLE_IDENTIFIER):
            if domain == STABLE_BUNDLE_IDENTIFIER:
                self.assertFalse(create)
            if self.locked:
                raise OSError("Test key unavailable")
            return self.keys[domain]

        self.enterContext(patch.object(storage, "_keychain_key", side_effect=key))
        self.enterContext(patch.multiple(
            config, IS_BETA=True, APP_NAME=BETA_NAME,
            _PREFERENCE_KEYS=config._PREFERENCE_KEYS + (config._BETA_IMPORTED,),
            _DEFAULTS={**config._DEFAULTS, "auto_update_check": False}))
        self.enterContext(patch.object(config, "NSUserDefaults",
                                     standardUserDefaults=Mock(return_value=self.defaults)))
        self.enterContext(patch.object(config, "NSBundle",
                                     mainBundle=lambda: SimpleNamespace(bundleIdentifier=lambda: BETA_BUNDLE_IDENTIFIER)))
        self.enterContext(patch.object(config, "NSProcessInfo",
                                     processInfo=lambda: SimpleNamespace(processName=lambda: BETA_NAME)))
        self.enterContext(patch.dict(os.environ, {"SCRIVO_SETTINGS_BACKUP": ""}))
        self.enterContext(patch.object(config.Preferences, "_write_backup"))
        self.enterContext(patch.object(config.os.path, "exists", return_value=False))
        self.fake_open = self.enterContext(patch("builtins.open", mock_open(read_data="{}")))

    def test_fresh_import_and_subsequent_editor_changes_are_isolated(self):
        self.defaults.stable = {
            "ui_language": "ko", "asr_language": "ko", "custom_words": "Qwen, 가상단어, MLX",
            "sound_start": "Glass", "mic_device": "Mic", "hotkey_keycode": 16, "menu_only": True,
            "recording_mode": "toggle", "auto_update_check": True, "launch_at_login": True,
            "auto_learn_enabled": True, "keep_last_recording": True, "unknown": "ignored",
            "model_id": "test/model", "onboarding_completed": True, "tour_version": 9,
        }
        initial = deepcopy(self.defaults.stable)
        prefs = config.Preferences()
        self.assertEqual(self.defaults.stable, initial)
        self.assertNotEqual(BETA_BUNDLE_IDENTIFIER, STABLE_BUNDLE_IDENTIFIER)
        self.assertIn("/Scrivo Beta/", prefs._backup_path())
        self.assertEqual(prefs.custom_words, "Qwen, 가상단어, MLX")
        self.assertEqual(prefs.sound_start, "Glass")
        self.assertEqual(prefs.ui_language, "ko")
        self.assertEqual(prefs.mic_device, "Mic")
        self.assertEqual(prefs.tour_version, 0)  # a new app still introduces itself
        self.assertEqual(prefs.hotkey_keycode, 16)
        self.assertEqual(prefs.recording_mode, "toggle")
        self.assertEqual(prefs.model_id, "test/model")
        self.assertTrue(prefs.auto_learn_enabled)  # the default, not a copy
        self.assertFalse(prefs.launch_at_login or prefs.keep_last_recording)
        self.assertFalse(prefs.auto_update_check)
        self.assertNotIn("unknown", self.defaults.beta)
        self.assertNotIn("가상단어", str(self.defaults.beta))
        self.assertTrue(self.defaults.beta[config._BETA_IMPORTED])
        prefs.custom_words = "BetaOnly"
        prefs.hotkey_keycode = 28
        self.assertEqual(self.defaults.stable, initial)
        self.defaults.stable["custom_words"] = "New"
        self.defaults.stable["asr_language"] = "de"
        self.defaults.reads.clear()
        reopen = config.Preferences()
        self.assertEqual(reopen.custom_words, "BetaOnly")
        self.assertEqual(reopen.asr_language, "ko")
        self.assertEqual(reopen.hotkey_keycode, 28)
        self.assertNotIn(STABLE_BUNDLE_IDENTIFIER, self.defaults.reads)

    def test_learning_turned_off_in_the_stable_app_stays_off(self):
        self.defaults.stable = {"auto_learn_enabled": False}
        self.assertFalse(config.Preferences().auto_learn_enabled)

    def test_existing_encrypted_dictionary_gets_a_new_key(self):
        old = PrivateDictionary(lambda _: self.keys[STABLE_BUNDLE_IDENTIFIER])
        entries = [make_entry("replacement", "스크리보", "Scrivo", "learned"),
                   make_entry("snippet", "인사 문구", "반가워요.\n감사합니다.")]
        source = old.encode(entries, "")
        self.defaults.stable["personal_dictionary_v1"] = source
        prefs = config.Preferences()
        self.assertEqual(prefs.dictionary_entries, entries)
        self.assertNotEqual(self.defaults.beta["personal_dictionary_v1"], source)
        with self.assertRaises(OSError):
            PrivateDictionary(lambda _: self.keys[STABLE_BUNDLE_IDENTIFIER]).read(
                self.defaults.beta["personal_dictionary_v1"])
        self.assertEqual(WritingSession(prefs).finish("스크리보에서"), "Scrivo에서")
        prefs.dictionary_entries = []
        self.assertEqual(config.Preferences().dictionary_entries, [])
        self.assertEqual(old.read(self.defaults.stable["personal_dictionary_v1"]), entries)

    def test_native_defaults_outrank_backup_and_no_plaintext_is_duplicated(self):
        self.defaults.stable.update({"asr_language": "ko", "custom_words": "Real"})
        backup = {"custom_words": "Old", "asr_language": "en", "sound_start": "Glass"}
        with patch("builtins.open", mock_open(read_data=json.dumps(backup))) as read:
            prefs = config.Preferences()
        self.assertEqual(prefs.custom_words, "Real")
        self.assertEqual(prefs.asr_language, "ko")
        self.assertEqual(prefs.sound_start, "Glass")
        self.assertTrue(read.call_args.args[0].endswith("/Scrivo/settings-backup.json"))
        self.assertNotIn("Real", str(self.defaults.beta))

    def test_first_launch_without_stable_keeps_its_own_defaults_forever(self):
        config.Preferences()
        self.defaults.stable["custom_words"] = "Do not import late"
        self.assertEqual(config.Preferences().custom_words, "")
        self.assertEqual(self.defaults.reads.count(STABLE_BUNDLE_IDENTIFIER), 1)

    def test_locked_keychain_retries_without_rolling_back_beta_changes(self):
        self.defaults.stable = {"custom_words": "한글", "hotkey_keycode": 6}
        self.locked = True
        prefs = config.Preferences()
        self.assertNotIn(config._BETA_IMPORTED, self.defaults.beta)
        self.assertNotIn("한글", str(self.defaults.beta))
        prefs.hotkey_keycode = 12
        self.locked = False
        reopen = config.Preferences()
        self.assertEqual(reopen.custom_words, "한글")
        self.assertEqual(reopen.hotkey_keycode, 12)
        self.assertEqual(self.defaults.stable["hotkey_keycode"], 6)

    def test_prior_migration_marker_restored_from_beta_backup(self):
        self.defaults.stable = {"custom_words": "Stable", "hotkey_keycode": 6}
        doc = {"hotkey_keycode": 12, config._BETA_IMPORTED: True}
        with patch.object(config.os.path, "exists", return_value=True), \
             patch("builtins.open", mock_open(read_data=json.dumps(doc))) as read:
            prefs = config.Preferences()
        self.assertEqual(prefs.hotkey_keycode, 12)
        self.assertEqual(prefs.custom_words, "")
        self.assertNotIn(STABLE_BUNDLE_IDENTIFIER, self.defaults.reads)
        self.assertTrue(read.call_args.args[0].endswith("/Scrivo Beta/settings-backup.json"))
