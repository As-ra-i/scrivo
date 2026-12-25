"""User preferences backed by NSUserDefaults."""

import json
import os
from threading import RLock

from Foundation import NSBundle, NSProcessInfo, NSUserDefaults
from Quartz import (
    kCGEventFlagMaskAlternate,
    kCGEventFlagMaskShift,
)

from scrivo import APP_BUNDLE_IDENTIFIER, APP_NAME, IS_BETA, STABLE_BUNDLE_IDENTIFIER
from scrivo.writing_preferences import WRITING_DEFAULTS, WritingPreferences

APP_DEFAULTS_DOMAIN = APP_BUNDLE_IDENTIFIER
_BACKUP_LOCK = RLock()
# Earlier bundle ids first: the app was called vvrite before it became Scrivo.
_LEGACY_DEFAULTS_DOMAINS = ("com.saturnstudio.vvrite", "com.vvrite.app", "python3", "python")

_DEFAULTS = {
    **WRITING_DEFAULTS,
    "hotkey_keycode": 0x31,  # Space
    "hotkey_modifiers": int(kCGEventFlagMaskAlternate),
    # Recording mode: "toggle" (press to start / press to stop, the default)
    # or "hold" (push-to-talk — hold the key to record, release to transcribe).
    "recording_mode": "hold",
    # Push-to-talk hotkey, used only when recording_mode == "hold". Defaults to
    # Right Option (a modifier-only shortcut: keycode 0x3D, no extra modifiers).
    "ptt_hotkey_keycode": 0x3D,  # Right Option (kVK_RightOption)
    "ptt_hotkey_modifiers": 0,
    "click_paste_seconds": 30,
    # mic_device intentionally omitted — None/absent means system default
    "model_id": "mlx-community/Qwen3-ASR-1.7B-8bit",
    "max_tokens": 128000,
    "launch_at_login": False,
    "sound_start": "Scrivo Rise",
    "sound_stop": "Scrivo Fall",
    "start_volume": 1.0,
    "stop_volume": 1.0,
    # Lower music and videos while dictating. See ducking.py.
    "duck_enabled": True,
    "onboarding_completed": False,
    # Which first-run tour this app has shown (onboarding.TOUR_VERSION).
    "tour_version": 0,
    "custom_words": "",
    "auto_update_check": not IS_BETA,
    "asr_language": "auto",
    # Minutes of inactivity after which the ASR model is released from memory
    # (0 = keep it loaded forever). It is reloaded in the background as soon as
    # the next recording starts, so the reload overlaps with speaking.
    "idle_unload_minutes": 10,
    # Diagnostics (no UI; `defaults write io.github.as-ra-i.scrivo keep_last_recording -bool true`):
    # keep a copy of the most recent recording as ~/Library/Logs/scrivo/last-recording.wav.
    "keep_last_recording": False,
}

_PREFERENCE_KEYS = tuple(_DEFAULTS.keys()) + ("mic_device", "ui_language")
_BETA_IMPORTED = "beta_imported_v1"
_BETA_EXCLUDE = frozenset((
    "launch_at_login", "keep_last_recording", "auto_update_check",
    "tour_version",  # a new app on this Mac introduces itself once
    "samples_enabled", "samples_paused", "auto_learn_enabled", "personal_dictionary_v1", "learning_v1",
    "custom_words", _BETA_IMPORTED,
))
if IS_BETA:
    _PREFERENCE_KEYS += (_BETA_IMPORTED,)

# Hard-coded constants (not user-configurable)
SAMPLE_RATE = 16000
CLICK_PASTE_OPTIONS = (0, 5, 10, 15, 30)
CHANNELS = 1
# A busy web app can take a few hundred ms to read the clipboard after Cmd-V.
# Restoring sooner would paste what was there before the dictation.
CLIPBOARD_RESTORE_DELAY = 0.5


def _renamed_cue(name: str) -> str:
    """Cue names saved before the rename ("vvrite Rise") map to the current ones."""
    if name.startswith("vvrite "):
        return "Scrivo " + name[len("vvrite "):]
    return name


class Preferences(WritingPreferences):
    """Read/write app preferences via NSUserDefaults."""

    def __init__(self):
        self._init_writing()
        self._defaults = NSUserDefaults.standardUserDefaults()
        self._defaults.registerDefaults_(_DEFAULTS)
        if not IS_BETA:
            self._migrate_legacy_defaults_if_needed()
        # A hard power-off can lose cfprefsd's buffered plist; a rebuild never
        # should (same bundle id) but this makes both safe. Restore any key that
        # the defaults domain has lost from the JSON backup written on each save.
        self._restore_from_backup_if_needed()
        if IS_BETA and not self._get(_BETA_IMPORTED):
            self._import_stable_once()
        # Snapshot the current (good) config on every launch, so the backup
        # exists even if the user never opens Settings. Cheap; best effort.
        self._write_backup()

    def _import_stable_once(self):
        """Take a one-time copy on this Mac. Never write to the stable domain.

        Do not copy login registration, diagnostics or update preferences.
        Learning from corrections stays off for someone who turned it off.
        The model stays in its cache.
        """
        values = {}
        if not os.environ.get("SCRIVO_SETTINGS_BACKUP"):
            path = os.path.expanduser("~/Library/Application Support/Scrivo/settings-backup.json")
            try:
                with open(path, encoding="utf-8") as f:
                    backup = json.load(f)
                if isinstance(backup, dict):
                    values.update(backup)
            except (ValueError, OSError):
                pass
        # The live defaults domain takes priority over the backup.
        domain = self._defaults.persistentDomainForName_(STABLE_BUNDLE_IDENTIFIER)
        if domain is not None:
            values.update(dict(domain))
        for key in _PREFERENCE_KEYS:
            if key in _BETA_EXCLUDE or self._has_persisted_value(key):
                continue
            value = values.get(key)
            if not isinstance(value, (bool, str, int, float)):
                continue
            template = _DEFAULTS.get(key)
            if (isinstance(template, str) or template is None) != isinstance(value, str):
                continue
            self._defaults.setObject_forKey_(value, key)
        learn = values.get("auto_learn_enabled")
        if learn is not None and not learn and not self._has_persisted_value("auto_learn_enabled"):
            self._defaults.setObject_forKey_(False, "auto_learn_enabled")

        # Re-encrypt with an independent key. Never copy ciphertext across
        # keychain accounts, or write the stable spelling list out in plaintext.
        if not self._get("personal_dictionary_v1") and not self._get("custom_words"):
            try:
                self._copy_stable_words(values)
            except (ValueError, OSError):
                # A locked Keychain can be retried without overwriting later
                # edits. The original library and its backup remain intact.
                self._defaults.synchronize()
                return
        self._defaults.setObject_forKey_(True, _BETA_IMPORTED)
        self._defaults.synchronize()

    def _copy_stable_words(self, values):
        from scrivo.private_dictionary import PrivateDictionary, _keychain_key
        from scrivo.writing_preferences import _words

        token = values.get("personal_dictionary_v1")
        words = values.get("custom_words")
        if isinstance(token, str) and token:
            old = PrivateDictionary(
                lambda _: _keychain_key(False, domain=STABLE_BUNDLE_IDENTIFIER))
            records = old.read(token)
        elif isinstance(words, str) and words.strip():
            records = _words(words, legacy=True)
        else:
            return
        if records:
            encrypted = self._private.encode(records, "")
            self._defaults.setObject_forKey_(encrypted, "personal_dictionary_v1")

    def _migrate_legacy_defaults_if_needed(self):
        """Move values saved by older source runs into the current defaults domain."""
        standard_defaults = NSUserDefaults.standardUserDefaults()
        migrated = False

        for domain_name in _LEGACY_DEFAULTS_DOMAINS:
            domain = standard_defaults.persistentDomainForName_(domain_name)
            if not domain:
                continue

            for key in _PREFERENCE_KEYS:
                if self._has_persisted_value(key):
                    continue

                value = domain.objectForKey_(key)
                if value is None:
                    continue

                self._defaults.setObject_forKey_(value, key)
                migrated = True

        if migrated:
            self._defaults.synchronize()

    def _has_persisted_value(self, key: str) -> bool:
        """Return True when the current defaults domain already stores key."""
        bundle_identifier = NSBundle.mainBundle().bundleIdentifier()
        process_name = NSProcessInfo.processInfo().processName()
        candidate_domains = []

        for name in (
            bundle_identifier,
            process_name,
            process_name.lower() if process_name else None,
        ):
            if name and name not in candidate_domains:
                candidate_domains.append(name)

        for domain_name in candidate_domains:
            domain = self._defaults.persistentDomainForName_(domain_name)
            if domain and domain.objectForKey_(key) is not None:
                return True

        return False

    def _get(self, key):
        val = self._defaults.objectForKey_(key)
        if val is None:
            return _DEFAULTS.get(key)
        return val

    def _set(self, key, value):
        if value is None:
            self._defaults.removeObjectForKey_(key)
        else:
            self._defaults.setObject_forKey_(value, key)
        # Flush to disk immediately. Without this, a value written just before
        # the process exits (e.g. the last hotkey captured in onboarding before
        # the window closes) can be lost — NSUserDefaults buffers writes and the
        # process may terminate before cfprefsd flushes them.
        self._defaults.synchronize()
        self._write_backup()

    # --- Durable settings backup (survives a lost/corrupt prefs plist) ---

    @staticmethod
    def _backup_path() -> str:
        override = os.environ.get("SCRIVO_SETTINGS_BACKUP")
        if override:
            return override
        return os.path.expanduser(
            f"~/Library/Application Support/{APP_NAME}/settings-backup.json"
        )

    def _write_backup(self):
        """Mirror every persisted preference to a JSON file. Best effort."""
        with _BACKUP_LOCK:
            self._write_backup_locked()

    def _write_backup_locked(self):
        try:
            data = {}
            for key in _PREFERENCE_KEYS:
                if key == "custom_words" and self._get("personal_dictionary_v1"):
                    continue
                if not self._has_persisted_value(key):
                    continue
                value = self._defaults.objectForKey_(key)
                if value is None:
                    continue
                # NSUserDefaults returns Foundation types; coerce to JSON-safe.
                if isinstance(value, bool):
                    data[key] = bool(value)
                elif isinstance(value, (int, float, str)):
                    data[key] = value
                else:
                    data[key] = str(value)
            path = self._backup_path()
            os.makedirs(os.path.dirname(path), exist_ok=True)
            tmp = path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            os.replace(tmp, path)
        except Exception:
            # Never let a backup failure break saving a preference.
            pass

    def _restore_from_backup_if_needed(self):
        """Re-apply backed-up values for any key the defaults domain has lost."""
        try:
            path = self._backup_path()
            if not os.path.exists(path):
                if IS_BETA:
                    return
                # Before the rename the backup lived under the old app name.
                path = os.path.expanduser(
                    "~/Library/Application Support/vvrite/settings-backup.json"
                )
                if os.environ.get("SCRIVO_SETTINGS_BACKUP") or not os.path.exists(path):
                    return
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
        except Exception:
            return

        if not isinstance(data, dict):
            return
        restored = False
        for key, value in data.items():
            if key not in _PREFERENCE_KEYS or value is None:
                continue
            if self._has_persisted_value(key):
                continue
            self._defaults.setObject_forKey_(value, key)
            restored = True
        if restored:
            self._defaults.synchronize()

    @property
    def hotkey_keycode(self) -> int:
        return int(self._get("hotkey_keycode"))

    @hotkey_keycode.setter
    def hotkey_keycode(self, value: int):
        self._set("hotkey_keycode", value)

    @property
    def hotkey_modifiers(self) -> int:
        return int(self._get("hotkey_modifiers"))

    @hotkey_modifiers.setter
    def hotkey_modifiers(self, value: int):
        self._set("hotkey_modifiers", value)

    @property
    def recording_mode(self) -> str:
        return str(self._get("recording_mode"))

    @recording_mode.setter
    def recording_mode(self, value: str):
        self._set("recording_mode", value)

    @property
    def ptt_hotkey_keycode(self) -> int:
        return int(self._get("ptt_hotkey_keycode"))

    @ptt_hotkey_keycode.setter
    def ptt_hotkey_keycode(self, value: int):
        self._set("ptt_hotkey_keycode", value)

    @property
    def ptt_hotkey_modifiers(self) -> int:
        return int(self._get("ptt_hotkey_modifiers"))

    @ptt_hotkey_modifiers.setter
    def ptt_hotkey_modifiers(self, value: int):
        self._set("ptt_hotkey_modifiers", value)

    @property
    def click_paste_seconds(self) -> int:
        seconds = int(self._get("click_paste_seconds"))
        return seconds if seconds in CLICK_PASTE_OPTIONS else 0

    @click_paste_seconds.setter
    def click_paste_seconds(self, seconds: int):
        if seconds in CLICK_PASTE_OPTIONS:
            self._set("click_paste_seconds", seconds)

    @property
    def mic_device(self) -> str | None:
        val = self._defaults.objectForKey_("mic_device")
        if val is None:
            return None
        return str(val)

    @mic_device.setter
    def mic_device(self, value: str | None):
        self._set("mic_device", value)

    @property
    def model_id(self) -> str:
        return str(self._get("model_id"))

    @model_id.setter
    def model_id(self, value: str):
        self._set("model_id", value)

    @property
    def max_tokens(self) -> int:
        return int(self._get("max_tokens"))

    @max_tokens.setter
    def max_tokens(self, value: int):
        self._set("max_tokens", value)

    @property
    def launch_at_login(self) -> bool:
        return bool(self._get("launch_at_login"))

    @launch_at_login.setter
    def launch_at_login(self, value: bool):
        self._set("launch_at_login", value)

    @property
    def sound_start(self) -> str:
        return _renamed_cue(str(self._get("sound_start")))

    @sound_start.setter
    def sound_start(self, value: str):
        self._set("sound_start", value)

    @property
    def sound_stop(self) -> str:
        return _renamed_cue(str(self._get("sound_stop")))

    @sound_stop.setter
    def sound_stop(self, value: str):
        self._set("sound_stop", value)

    @property
    def start_volume(self) -> float:
        return float(self._get("start_volume"))

    @start_volume.setter
    def start_volume(self, value: float):
        self._set("start_volume", value)

    @property
    def stop_volume(self) -> float:
        return float(self._get("stop_volume"))

    @stop_volume.setter
    def stop_volume(self, value: float):
        self._set("stop_volume", value)

    @property
    def duck_enabled(self) -> bool:
        return bool(self._get("duck_enabled"))

    @duck_enabled.setter
    def duck_enabled(self, value: bool):
        self._set("duck_enabled", bool(value))

    @property
    def custom_words(self) -> str:
        if self._get("personal_dictionary_v1"):
            return ", ".join(e["source"] for e in self.dictionary_entries if e["kind"] == "word")
        return str(self._get("custom_words"))

    @custom_words.setter
    def custom_words(self, value: str):
        self.save_spelling_words(value)

    @property
    def onboarding_completed(self) -> bool:
        return bool(self._get("onboarding_completed"))

    @onboarding_completed.setter
    def onboarding_completed(self, value: bool):
        self._set("onboarding_completed", value)

    @property
    def tour_version(self) -> int:
        return int(self._get("tour_version") or 0)

    @tour_version.setter
    def tour_version(self, value: int):
        self._set("tour_version", int(value))

    @property
    def auto_update_check(self) -> bool:
        return bool(self._get("auto_update_check"))

    @auto_update_check.setter
    def auto_update_check(self, value: bool):
        self._set("auto_update_check", value)

    @property
    def ui_language(self) -> str | None:
        val = self._defaults.objectForKey_("ui_language")
        if val is None:
            return None
        return str(val)

    @ui_language.setter
    def ui_language(self, value: str | None):
        self._set("ui_language", value)

    @property
    def asr_language(self) -> str:
        return str(self._get("asr_language"))

    @asr_language.setter
    def asr_language(self, value: str):
        self._set("asr_language", value)

    @property
    def idle_unload_minutes(self) -> int:
        return max(0, int(self._get("idle_unload_minutes")))

    @idle_unload_minutes.setter
    def idle_unload_minutes(self, value: int):
        self._set("idle_unload_minutes", max(0, int(value)))

    @property
    def keep_last_recording(self) -> bool:
        return bool(self._get("keep_last_recording"))

    @keep_last_recording.setter
    def keep_last_recording(self, value: bool):
        self._set("keep_last_recording", bool(value))
