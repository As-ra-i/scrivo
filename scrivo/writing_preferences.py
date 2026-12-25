"""Writing settings shared by the menu, settings window and dictation workers."""
from __future__ import annotations

import json
import unicodedata

from Quartz import kCGEventFlagMaskAlternate, kCGEventFlagMaskShift

from scrivo import IS_BETA
from scrivo.private_dictionary import PrivateDictionary
from scrivo.profiles import validate_profiles

_MODS = int(kCGEventFlagMaskAlternate | kCGEventFlagMaskShift)
WRITING_DEFAULTS = {
    "auto_learn_enabled": True, "app_profiles_enabled": False,
    # Private beta: keep dictations for training. See samples.py.
    "samples_enabled": False, "samples_paused": False, "samples_excluded_json": "[]",
    "app_profiles_json": "{}", "personal_dictionary_v1": "", "learning_v1": "",
}


def _pref(name):
    cast = type(WRITING_DEFAULTS[name])
    return property(lambda self: cast(self._get(name)), lambda self, value: self._set(name, cast(value)))


def _words(text, *, legacy=False, retained=()):
    from scrivo.dictionary import make_entry
    entries = []
    seen = set()
    for word in str(text).split(","):
        word = word.strip()
        key = _entry_key({"kind": "word", "source": word})
        if not word or key in seen:
            continue
        seen.add(key)
        try:
            entries.append(make_entry("word", word))
        except ValueError:
            # Pre-library versions accepted arbitrary comma-separated tokens.
            # Keep them editable, even if they're not eligible for a model hint.
            if not legacy and word not in retained:
                raise
            entries.append({"kind": "word", "source": word, "target": "", "origin": "manual",
                            "count": 0, "last_used": 0.0, "apps": {}})
    return entries


def _entry_key(item):
    normalized = unicodedata.normalize("NFC", item["source"])
    return item["kind"], " ".join(normalized.split()).casefold()


class WritingPreferences:
    auto_learn_enabled = _pref("auto_learn_enabled")
    app_profiles_enabled = _pref("app_profiles_enabled")

    samples_paused = _pref("samples_paused")

    @property
    def samples_enabled(self):
        return IS_BETA and bool(self._get("samples_enabled"))

    @samples_enabled.setter
    def samples_enabled(self, value):
        self._set("samples_enabled", bool(value))

    @property
    def samples_excluded(self):
        try:
            data = json.loads(str(self._get("samples_excluded_json")))
            return [x for x in data if isinstance(x, str)] if isinstance(data, list) else []
        except (TypeError, ValueError):
            return []

    @samples_excluded.setter
    def samples_excluded(self, apps):
        self._set("samples_excluded_json", json.dumps(sorted({str(x) for x in apps if x})))

    def _init_writing(self):
        self._private = PrivateDictionary()
        self._usage = {}
        self.dictionary_unavailable = False

    @property
    def app_profiles(self):
        try:
            return validate_profiles(json.loads(str(self._get("app_profiles_json"))))
        except (TypeError, ValueError):
            return {}

    @app_profiles.setter
    def app_profiles(self, value):
        self._set("app_profiles_json", json.dumps(validate_profiles(value), sort_keys=True))

    @property
    def dictionary_entries(self):
        with self._private.lock:
            token = str(self._get("personal_dictionary_v1") or "")
            try:
                if token:
                    entries = self._private.read(token)
                else:
                    entries = _words(str(self._get("custom_words") or ""), legacy=True)
                self.dictionary_unavailable = False
            except (ValueError, OSError):
                # Keep transcription available when the keychain is locked.
                # The setter still requires the old data to be readable.
                self.dictionary_unavailable = True
                return []
            if self._usage:
                for entry in entries:
                    usage = self._usage.get(_entry_key(entry))
                    if usage:
                        entry.update(usage, apps=dict(usage["apps"]))
            return entries

    @dictionary_entries.setter
    def dictionary_entries(self, items):
        from scrivo.dictionary import valid_entry
        if not isinstance(items, list):
            raise ValueError("Invalid dictionary")
        with self._private.lock:
            previous = str(self._get("personal_dictionary_v1") or "")
            invalid = [item for item in items if not valid_entry(item)]
            if invalid:
                old_words = [e for e in self.dictionary_entries if e["kind"] == "word"]
                if any(e not in old_words for e in invalid):
                    raise ValueError("Invalid dictionary")
            if len({_entry_key(item) for item in items}) != len(items):
                raise ValueError("Duplicate dictionary entry")
            if self.dictionary_unavailable:
                raise OSError("Personal dictionary is unavailable")
            token = self._private.encode(items, previous)
            # New entries and snippets never enter the legacy plain-text field.
            # Only migrate after the complete new library is encrypted.
            self._set("personal_dictionary_v1", token)
            if self._get("custom_words"):
                self._set("custom_words", "")
            self._usage.clear()

    def save_spelling_words(self, value):
        """Update just the visible tokens, retaining approved fixes and snippets."""
        with self._private.lock:
            if value == self.custom_words:
                return
            items = self.dictionary_entries
            existing = {_entry_key(e): e for e in items if e["kind"] == "word"}
            new = _words(value, retained={e["source"] for e in existing.values()})
            for item in new:
                old = existing.get(_entry_key(item))
                if old:
                    item.update(old, source=item["source"])
            self.dictionary_entries = new + [e for e in items if e["kind"] != "word"]

    @property
    def learning_state(self):
        """Fixes seen so far, so quitting does not start the count again."""
        return self._private.decrypt(str(self._get("learning_v1") or ""))

    @learning_state.setter
    def learning_state(self, state):
        token = ""
        if state:
            stored = self._get("personal_dictionary_v1") or self._get("learning_v1")
            token = self._private.encrypt(state, create=not stored)
        if token or self._get("learning_v1"):
            self._set("learning_v1", token)

    def note_usage(self, entries):
        """Update rankings in RAM. No writes, application names or transcripts in logs."""
        with self._private.lock:
            for item in entries:
                if item.get("count"):
                    self._usage[_entry_key(item)] = {
                        "count": item["count"], "last_used": item["last_used"],
                        "apps": dict(item.get("apps", {})),
                    }

    def flush_usage(self):
        """The library is saved on explicit edits or at quit, never on the paste path."""
        with self._private.lock:
            if self._usage and self._get("personal_dictionary_v1"):
                self.dictionary_entries = self.dictionary_entries
