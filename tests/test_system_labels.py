"""The guide quotes System Settings, so its words must match this macOS."""

import os
import plistlib
import string
import tempfile
import unittest

from scrivo import permissions, system_labels, tour_labels
from scrivo.locales import SUPPORTED_LANGUAGES
from scrivo.permissions import Pane


def fields(text):
    return {name for _, name, _, _ in string.Formatter().parse(text) if name}


class SystemLabelsTest(unittest.TestCase):
    def test_built_in_copy_matches_this_system(self):
        if permissions.control_pane() != Pane.OVERRIDE:
            self.skipTest("needs macOS 27.3")
        for lang in ("en", "ko"):
            self.assertEqual(system_labels.load([lang]), system_labels.load([lang], ""))

    def test_follows_the_system_language_and_never_mixes_two(self):
        full = {key: "fr:" + name for name, key in system_labels._KEYS.items()}
        partial = dict(full)
        partial.pop(system_labels._KEYS["ok"])
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "t.loctable")
            for table, expected in ((full, "fr:override"), (partial, "Override System Protections")):
                with open(path, "wb") as f:
                    plistlib.dump({"fr": table}, f)
                self.assertEqual(system_labels.load(["fr-FR"], path)["override"], expected)
            with open(path, "wb") as f:
                f.write(b"not a plist")
            self.assertEqual(system_labels.load(["ko-KR"], path)["choose_apps"], "앱 선택")

    def test_every_language_has_every_row_with_the_same_placeholders(self):
        english = tour_labels._TABLES["en"]
        self.assertEqual(set(tour_labels._TABLES), {code for code, _ in SUPPORTED_LANGUAGES})
        for lang, row in tour_labels._TABLES.items():
            self.assertEqual(len(row), len(tour_labels._ORDER), lang)
            for name, source, text in zip(tour_labels._ORDER, english, row):
                self.assertEqual(fields(source), fields(text), (lang, name))


if __name__ == "__main__":
    unittest.main()
