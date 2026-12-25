"""A single per-recording snapshot shared by live and one-shot dictation."""
from __future__ import annotations

import numpy as np

from scrivo.dictionary import expand_snippet, record_usage, replace_words, select_hints
from scrivo.profiles import trim_period, writing_policy
from scrivo.voice import has_voice


class WritingSession:
    """Freeze the destination at mic start, resolve its dictionary off the hotkey thread.

    These objects live for just one take. Audio is borrowed for the last pass only.
    Never feed formatted output or snippets back into an ASR preview.
    """
    def __init__(self, prefs, app=""):
        self.prefs = prefs
        self.app = app
        self.max_tokens = prefs.max_tokens
        self.asr_language = prefs.asr_language
        self.model_id = prefs.model_id
        self.policy = writing_policy(prefs, app)
        self.expanded = False
        self.protected = self.policy["protect_code"]
        self._hints = None
        self.entries = []

    @property
    def custom_words(self):
        if self._hints is None:
            try:
                self.entries = self.prefs.dictionary_entries
                words = self.prefs.custom_words if not self.entries else ""
                self._hints = select_hints(words, self.entries, self.app,
                                           include_triggers=not self.protected)
            except Exception:
                self.entries, self._hints = [], ""
        return self._hints

    def finish(self, text: str, audio=None, *, recognized=None) -> str:
        """Apply only what the user set up: snippets, replacements, the app's rules.

        Wording and punctuation are the model's. Any failure keeps the recognition.
        """
        if not text or self.protected:
            return text
        raw = recognized or text
        if self._hints is None:
            _ = self.custom_words
        original = text
        usage_input = text
        try:
            if self.entries:
                snippet = expand_snippet(raw, self.entries)
                if snippet is not None:
                    usage_input = raw
                elif text != raw:
                    snippet = expand_snippet(text, self.entries)
                if snippet is not None:
                    # A single noisy ASR prompt echo must never paste a full
                    # template. Real audio here is the same mono 16 kHz input.
                    if isinstance(audio, np.ndarray) and not has_voice(audio):
                        self.protected = True
                        return original if np.any(audio) else ""
                    self.expanded = True
                    return snippet
            if self.policy["trim_period"]:
                text = trim_period(text)
            if self.entries:
                text = replace_words(text, self.entries)
            return text if text.strip() else original
        except Exception:
            self.protected = True
            return original
        finally:
            try:
                if not self.protected and self.entries and record_usage(usage_input, self.entries, self.app):
                    self.prefs.note_usage(self.entries)
            except Exception:
                pass  # Ranking must never lose the dictated text.
