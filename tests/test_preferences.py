"""Tests for preferences module."""
import unittest
from Foundation import NSBundle, NSProcessInfo, NSUserDefaults

from scrivo.preferences import APP_DEFAULTS_DOMAIN

_TEST_KEYS = [
    "hotkey_keycode",
    "hotkey_modifiers",
    "recording_mode",
    "ptt_hotkey_keycode",
    "ptt_hotkey_modifiers",
    "retract_last_dictation_enabled",
    "retract_hotkey_keycode",
    "retract_hotkey_modifiers",
    "mic_device",
    "model_id",
    "max_tokens",
    "launch_at_login",
    "sound_start",
    "sound_stop",
    "start_volume",
    "stop_volume",
    "onboarding_completed",
    "custom_words",
    "auto_update_check",
    "ui_language",
    "asr_language",
    "idle_unload_minutes",
]
_LEGACY_DOMAINS = ["com.vvrite.app", "python3", "python", "Python"]


def _clear_backup_file():
    import os
    path = os.environ.get("SCRIVO_SETTINGS_BACKUP")
    if path and os.path.exists(path):
        os.remove(path)


# Persistent domains as they were before this module ran, restored afterwards.
# The tests clear these domains, and on a developer's Mac they hold real data:
# other Python tools' defaults and the old com.vvrite.app migration source.
_DOMAIN_SNAPSHOT = {}


def _touched_domains():
    """Domains these tests clear: legacy sources plus this process's own."""
    names = list(_LEGACY_DOMAINS)
    bundle_id = NSBundle.mainBundle().bundleIdentifier()
    process = NSProcessInfo.processInfo().processName()
    for name in (bundle_id, process, process.lower() if process else None):
        if name and str(name) not in names:
            names.append(str(name))
    return names


def _read_domain(defaults, name):
    domain = defaults.persistentDomainForName_(name)
    return dict(domain) if domain is not None else None


# The real pre-rename bundle id holds the developer's live settings; tests must
# neither migrate from it nor clear it, so it is left out while they run.
_REAL_OLD_DOMAIN = "com.saturnstudio.vvrite"
_SAVED_LEGACY_SOURCES = None


def setUpModule():
    import os, tempfile
    import scrivo.preferences as preferences_module
    global _BACKUP_DIR, _SAVED_LEGACY_SOURCES
    _SAVED_LEGACY_SOURCES = preferences_module._LEGACY_DEFAULTS_DOMAINS
    preferences_module._LEGACY_DEFAULTS_DOMAINS = tuple(
        d for d in _SAVED_LEGACY_SOURCES if d != _REAL_OLD_DOMAIN
    )
    _BACKUP_DIR = tempfile.mkdtemp()
    os.environ["SCRIVO_SETTINGS_BACKUP"] = os.path.join(_BACKUP_DIR, "settings-backup.json")
    defaults = NSUserDefaults.standardUserDefaults()
    _DOMAIN_SNAPSHOT.clear()
    for name in _touched_domains() + [APP_DEFAULTS_DOMAIN]:
        _DOMAIN_SNAPSHOT[name] = _read_domain(defaults, name)


def tearDownModule():
    import os, shutil
    import scrivo.preferences as preferences_module
    preferences_module._LEGACY_DEFAULTS_DOMAINS = _SAVED_LEGACY_SOURCES
    os.environ.pop("SCRIVO_SETTINGS_BACKUP", None)
    shutil.rmtree(_BACKUP_DIR, ignore_errors=True)

    defaults = NSUserDefaults.standardUserDefaults()
    for name, saved in _DOMAIN_SNAPSHOT.items():
        if name == APP_DEFAULTS_DOMAIN:
            continue
        if saved is None:
            defaults.removePersistentDomainForName_(name)
        else:
            defaults.setPersistentDomain_forName_(saved, name)

    # The installed app's own settings must never be touched by tests: a
    # running Scrivo reads them live. Put them back and fail loudly if so.
    saved_app = _DOMAIN_SNAPSHOT.get(APP_DEFAULTS_DOMAIN)
    if _read_domain(defaults, APP_DEFAULTS_DOMAIN) != saved_app:
        if saved_app is None:
            defaults.removePersistentDomainForName_(APP_DEFAULTS_DOMAIN)
        else:
            defaults.setPersistentDomain_forName_(saved_app, APP_DEFAULTS_DOMAIN)
        raise AssertionError(
            f"test_preferences changed the real {APP_DEFAULTS_DOMAIN} defaults"
        )


class TestPreferences(unittest.TestCase):
    def setUp(self):
        defaults = NSUserDefaults.standardUserDefaults()
        for key in _TEST_KEYS:
            defaults.removeObjectForKey_(key)
        # Never clear APP_DEFAULTS_DOMAIN: it is the installed app's live
        # settings, and Preferences in this process never reads it anyway.
        for domain in _LEGACY_DOMAINS:
            defaults.removePersistentDomainForName_(domain)
        _clear_backup_file()

    def tearDown(self):
        defaults = NSUserDefaults.standardUserDefaults()
        for key in _TEST_KEYS:
            defaults.removeObjectForKey_(key)
        # Never clear APP_DEFAULTS_DOMAIN: it is the installed app's live
        # settings, and Preferences in this process never reads it anyway.
        for domain in _LEGACY_DOMAINS:
            defaults.removePersistentDomainForName_(domain)
        _clear_backup_file()

    def test_default_hotkey_keycode(self):
        from scrivo.preferences import Preferences
        prefs = Preferences()
        self.assertEqual(prefs.hotkey_keycode, 0x31)

    def test_default_hotkey_modifiers(self):
        from scrivo.preferences import Preferences
        prefs = Preferences()
        from Quartz import kCGEventFlagMaskAlternate
        expected = int(kCGEventFlagMaskAlternate)
        self.assertEqual(prefs.hotkey_modifiers, expected)

    def test_default_mic_device_is_none(self):
        from scrivo.preferences import Preferences
        prefs = Preferences()
        self.assertIsNone(prefs.mic_device)

    def test_default_retract_last_dictation_enabled(self):
        from scrivo.preferences import Preferences
        prefs = Preferences()
        self.assertFalse(prefs.retract_last_dictation_enabled)

    def test_default_retract_hotkey(self):
        from scrivo.preferences import Preferences
        from Quartz import kCGEventFlagMaskAlternate, kCGEventFlagMaskShift

        prefs = Preferences()
        self.assertEqual(prefs.retract_hotkey_keycode, 0x06)
        self.assertEqual(
            prefs.retract_hotkey_modifiers,
            int(kCGEventFlagMaskAlternate | kCGEventFlagMaskShift),
        )

    def test_default_recording_mode_is_toggle(self):
        from scrivo.preferences import Preferences
        prefs = Preferences()
        self.assertEqual(prefs.recording_mode, "toggle")

    def test_set_recording_mode(self):
        from scrivo.preferences import Preferences
        prefs = Preferences()
        prefs.recording_mode = "hold"
        self.assertEqual(prefs.recording_mode, "hold")
        prefs.recording_mode = "toggle"
        self.assertEqual(prefs.recording_mode, "toggle")

    def test_default_ptt_hotkey(self):
        from scrivo.preferences import Preferences
        prefs = Preferences()
        self.assertEqual(prefs.ptt_hotkey_keycode, 0x36)  # Right Command
        self.assertEqual(prefs.ptt_hotkey_modifiers, 0)

    def test_set_ptt_hotkey(self):
        from scrivo.preferences import Preferences
        prefs = Preferences()
        prefs.ptt_hotkey_keycode = 0x3D  # Right Option
        prefs.ptt_hotkey_modifiers = 0
        self.assertEqual(prefs.ptt_hotkey_keycode, 0x3D)
        self.assertEqual(prefs.ptt_hotkey_modifiers, 0)

    def test_recording_mode_persists_across_instances(self):
        from scrivo.preferences import Preferences
        prefs = Preferences()
        prefs.recording_mode = "hold"
        self.assertEqual(Preferences().recording_mode, "hold")

    def test_default_max_tokens(self):
        from scrivo.preferences import Preferences
        prefs = Preferences()
        self.assertEqual(prefs.max_tokens, 128000)

    def test_default_model_id(self):
        from scrivo.preferences import Preferences
        prefs = Preferences()
        self.assertEqual(prefs.model_id, "mlx-community/Qwen3-ASR-1.7B-8bit")

    def test_default_sounds(self):
        from scrivo.preferences import Preferences
        prefs = Preferences()
        self.assertEqual(prefs.sound_start, "Scrivo Rise")
        self.assertEqual(prefs.sound_stop, "Scrivo Fall")

    def test_default_launch_at_login(self):
        from scrivo.preferences import Preferences
        prefs = Preferences()
        self.assertFalse(prefs.launch_at_login)

    def test_set_and_get_hotkey_keycode(self):
        from scrivo.preferences import Preferences
        prefs = Preferences()
        prefs.hotkey_keycode = 0x00  # 'A'
        self.assertEqual(prefs.hotkey_keycode, 0x00)

    def test_set_and_get_mic_device(self):
        from scrivo.preferences import Preferences
        prefs = Preferences()
        prefs.mic_device = "Blue Yeti"
        self.assertEqual(prefs.mic_device, "Blue Yeti")

    def test_set_retract_preferences(self):
        from scrivo.preferences import Preferences
        prefs = Preferences()
        prefs.retract_last_dictation_enabled = True
        prefs.retract_hotkey_keycode = 0x06  # Z
        prefs.retract_hotkey_modifiers = 1 << 20

        self.assertTrue(prefs.retract_last_dictation_enabled)
        self.assertEqual(prefs.retract_hotkey_keycode, 0x06)
        self.assertEqual(prefs.retract_hotkey_modifiers, 1 << 20)

    def test_set_mic_device_to_none(self):
        from scrivo.preferences import Preferences
        prefs = Preferences()
        prefs.mic_device = "Blue Yeti"
        prefs.mic_device = None
        self.assertIsNone(prefs.mic_device)

    def test_default_onboarding_completed(self):
        from scrivo.preferences import Preferences
        prefs = Preferences()
        self.assertFalse(prefs.onboarding_completed)

    def test_set_onboarding_completed(self):
        from scrivo.preferences import Preferences
        prefs = Preferences()
        prefs.onboarding_completed = True
        self.assertTrue(prefs.onboarding_completed)

    def test_default_custom_words(self):
        from scrivo.preferences import Preferences
        prefs = Preferences()
        self.assertEqual(prefs.custom_words, "")

    def test_set_custom_words(self):
        from scrivo.preferences import Preferences
        prefs = Preferences()
        prefs.custom_words = "MLX, Qwen, Scrivo"
        self.assertEqual(prefs.custom_words, "MLX, Qwen, Scrivo")

    def test_custom_words_persist_across_instances(self):
        from scrivo.preferences import Preferences
        prefs = Preferences()
        prefs.custom_words = "MLX, Qwen, Scrivo"

        reloaded = Preferences()
        self.assertEqual(reloaded.custom_words, "MLX, Qwen, Scrivo")

    def test_migrates_custom_words_from_legacy_python_domain(self):
        defaults = NSUserDefaults.standardUserDefaults()
        defaults.setPersistentDomain_forName_(
            {"custom_words": "legacy term"}, "python3"
        )

        from scrivo.preferences import Preferences

        prefs = Preferences()
        self.assertEqual(prefs.custom_words, "legacy term")

    def test_migrates_custom_words_from_old_bundle_identifier(self):
        defaults = NSUserDefaults.standardUserDefaults()
        defaults.setPersistentDomain_forName_(
            {"custom_words": "old bundle term"}, "com.vvrite.app"
        )

        from scrivo.preferences import Preferences

        prefs = Preferences()
        self.assertEqual(prefs.custom_words, "old bundle term")

    def test_default_auto_update_check(self):
        from scrivo.preferences import Preferences
        prefs = Preferences()
        self.assertTrue(prefs.auto_update_check)

    def test_set_auto_update_check(self):
        from scrivo.preferences import Preferences
        prefs = Preferences()
        prefs.auto_update_check = False
        self.assertFalse(prefs.auto_update_check)

    def test_default_start_volume(self):
        from scrivo.preferences import Preferences
        prefs = Preferences()
        self.assertEqual(prefs.start_volume, 1.0)

    def test_default_stop_volume(self):
        from scrivo.preferences import Preferences
        prefs = Preferences()
        self.assertEqual(prefs.stop_volume, 1.0)

    def test_set_start_volume(self):
        from scrivo.preferences import Preferences
        prefs = Preferences()
        prefs.start_volume = 0.5
        self.assertAlmostEqual(prefs.start_volume, 0.5)

    def test_set_stop_volume(self):
        from scrivo.preferences import Preferences
        prefs = Preferences()
        prefs.stop_volume = 0.3
        self.assertAlmostEqual(prefs.stop_volume, 0.3)

    def test_default_ui_language_is_none(self):
        from scrivo.preferences import Preferences
        prefs = Preferences()
        self.assertIsNone(prefs.ui_language)

    def test_set_ui_language(self):
        from scrivo.preferences import Preferences
        prefs = Preferences()
        prefs.ui_language = "ko"
        self.assertEqual(prefs.ui_language, "ko")

    def test_set_ui_language_to_none(self):
        from scrivo.preferences import Preferences
        prefs = Preferences()
        prefs.ui_language = "ko"
        prefs.ui_language = None
        self.assertIsNone(prefs.ui_language)

    def test_default_asr_language(self):
        from scrivo.preferences import Preferences
        prefs = Preferences()
        self.assertEqual(prefs.asr_language, "auto")

    def test_set_asr_language(self):
        from scrivo.preferences import Preferences
        prefs = Preferences()
        prefs.asr_language = "ko"
        self.assertEqual(prefs.asr_language, "ko")




class TestSettingsBackup(unittest.TestCase):
    def setUp(self):
        defaults = NSUserDefaults.standardUserDefaults()
        for key in _TEST_KEYS:
            defaults.removeObjectForKey_(key)
        _clear_backup_file()

    def tearDown(self):
        defaults = NSUserDefaults.standardUserDefaults()
        for key in _TEST_KEYS:
            defaults.removeObjectForKey_(key)
        _clear_backup_file()

    def test_setting_a_value_writes_backup(self):
        import json, os
        from scrivo.preferences import Preferences
        prefs = Preferences()
        prefs.custom_words = "하늘, 물리학과"
        prefs.sound_start = "Blow"
        path = os.environ["SCRIVO_SETTINGS_BACKUP"]
        self.assertTrue(os.path.exists(path))
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        self.assertEqual(data["custom_words"], "하늘, 물리학과")
        self.assertEqual(data["sound_start"], "Blow")

    def test_restore_repopulates_lost_defaults(self):
        from scrivo.preferences import Preferences
        prefs = Preferences()
        prefs.custom_words = "하늘, 물리학과"
        prefs.sound_start = "Blow"
        prefs.recording_mode = "hold"
        defaults = NSUserDefaults.standardUserDefaults()
        for key in _TEST_KEYS:
            defaults.removeObjectForKey_(key)
        restored = Preferences()  # restore runs in __init__
        self.assertEqual(restored.custom_words, "하늘, 물리학과")
        self.assertEqual(restored.sound_start, "Blow")
        self.assertEqual(restored.recording_mode, "hold")

    def test_restore_does_not_override_existing_value(self):
        from scrivo.preferences import Preferences
        prefs = Preferences()
        prefs.sound_start = "Blow"
        prefs.sound_start = "Glass"
        restored = Preferences()
        self.assertEqual(restored.sound_start, "Glass")

class TestIdleUnloadPreference(unittest.TestCase):
    def setUp(self):
        defaults = NSUserDefaults.standardUserDefaults()
        for key in _TEST_KEYS:
            defaults.removeObjectForKey_(key)
        _clear_backup_file()

    def test_default_is_ten_minutes(self):
        from scrivo.preferences import Preferences
        self.assertEqual(Preferences().idle_unload_minutes, 10)

    def test_roundtrip_and_clamp(self):
        from scrivo.preferences import Preferences
        prefs = Preferences()
        prefs.idle_unload_minutes = 30
        self.assertEqual(Preferences().idle_unload_minutes, 30)
        prefs.idle_unload_minutes = -5
        self.assertEqual(Preferences().idle_unload_minutes, 0)
        NSUserDefaults.standardUserDefaults().removeObjectForKey_("idle_unload_minutes")



class TestRenamedCues(unittest.TestCase):
    def test_cues_saved_under_the_old_name_map_to_the_new_ones(self):
        from scrivo.preferences import _renamed_cue
        self.assertEqual(_renamed_cue("vvrite Rise"), "Scrivo Rise")
        self.assertEqual(_renamed_cue("vvrite Fall"), "Scrivo Fall")
        self.assertEqual(_renamed_cue("Glass"), "Glass")
        self.assertEqual(_renamed_cue("/Users/me/vvrite Rise.aiff"), "/Users/me/vvrite Rise.aiff")


if __name__ == "__main__":
    unittest.main()
