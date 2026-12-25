"""Kept dictations: consent, exclusions, encryption, deletion and sending."""

import io
import json
import tempfile
import unittest
import zipfile
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np

from scrivo import main, samples, writing_preferences
from tests.test_writing_preferences import MemoryKey, MemoryPreferences

APP = "md.obsidian"
SECRET = "아주 비밀스러운 문장"


def tone(seconds=1.0):
    return (np.sin(np.arange(int(16000 * seconds)) / 20) * .2).astype(np.float32)


class Store(unittest.TestCase):
    def setUp(self):
        self.dir = self.enterContext(tempfile.TemporaryDirectory())
        self.keys = MemoryKey()
        self.store = samples.SampleStore(self.dir + "/S", self.keys)

    def test_audio_and_text_are_sealed_and_round_trip(self):
        self.assertEqual(self.store.list(), [])
        self.assertFalse(self.keys.calls)
        key = self.store.add(tone(), SECRET, APP, "model")
        path = self.store._path(key)
        raw = path.read_bytes()
        self.assertNotIn(SECRET.encode(), raw)
        self.assertNotIn(APP.encode(), raw)
        self.assertNotIn((tone() * 32767).astype("<i2").tobytes()[:64], raw)
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        item, = self.store.list()
        self.assertEqual((item["text"], item["app"], item["seconds"], item["checked"]),
                         (SECRET, APP, 1.0, False))
        self.assertEqual(len(self.store.wav(key)), 44 + 32000)
        self.store.update(key, text="고침", checked=True)
        item, = self.store.list()
        self.assertEqual((item["text"], item["heard"], item["checked"]), ("고침", SECRET, True))
        self.assertEqual(len(self.store.wav(key)), 44 + 32000)

    def test_another_key_reads_nothing_and_deletes_nothing(self):
        self.store.add(tone(), SECRET, APP)
        other = MemoryKey()
        other(True)
        self.assertEqual(samples.SampleStore(self.dir + "/S", other).list(), [])
        self.assertEqual(len(self.store.list()), 1)

    def test_limits_and_deletion(self):
        for audio, text in ((tone(), ""), (tone(0), "가"), (np.zeros(16000 * 181), "가")):
            self.assertIsNone(self.store.add(audio, text, APP))
        first, second = (self.store.add(tone(), str(i), APP) for i in range(2))
        with patch.object(samples, "MAX_BYTES", self.store.size() + 10):
            self.assertIsNone(self.store.add(tone(), "가", APP))
        self.assertEqual(len(self.store.list()), 2)
        self.store.delete(first)
        self.assertEqual([x["id"] for x in self.store.list()], [second])
        with self.assertRaises(ValueError):
            self.store.delete("../../x")
        self.store.delete_all()
        self.assertEqual(self.store.list(), [])

    def test_send_marks_only_after_success_and_leaves_no_readable_file(self):
        self.store.add(tone(), SECRET, APP)
        items = self.store.list()
        with patch.object(samples, "_tailscale", side_effect=OSError), self.assertRaises(OSError):
            samples.send(self.store, items, "100.0.0.1")
        self.assertFalse(self.store.list()[0]["sent"])
        with patch.object(samples, "_tailscale") as run:
            samples.send(self.store, items, "100.0.0.1")
        self.assertEqual(run.call_args.args[-1], "100.0.0.1:")
        z = zipfile.ZipFile(io.BytesIO(run.call_args.kwargs["data"]))
        self.assertEqual(json.loads(z.read("samples.json"))[0]["text"], SECRET)
        self.assertEqual(len(z.namelist()), 2)
        self.assertTrue(self.store.list()[0]["sent"])
        self.assertEqual({p.suffix for p in self.store._folder.iterdir()}, {".sample"})

    def test_only_own_online_computers_are_offered(self):
        def peer(name, **k):
            return {"HostName": name, "Online": True, "UserID": 1, "TailscaleIPs": ["1.1.1.1"], "OS": "macOS", **k}
        status = {"Self": {"UserID": 1}, "Peer": {
            "a": peer("mini"), "b": peer("off", Online=False), "c": peer("other", UserID=2), "d": peer("phone", OS="iOS")}}
        with patch.object(samples, "_tailscale", return_value=json.dumps(status).encode()):
            self.assertEqual(samples.destinations(), [("mini", "1.1.1.1")])


class Consent(unittest.TestCase):
    def setUp(self):
        self.prefs = MemoryPreferences(MemoryKey(), {})
        self.enterContext(patch.object(writing_preferences, "IS_BETA", True))

    def test_off_by_default_and_never_outside_the_beta(self):
        self.assertFalse(samples.allowed(self.prefs, APP))
        self.prefs.samples_enabled = True
        self.assertTrue(samples.allowed(self.prefs, APP))
        with patch.object(writing_preferences, "IS_BETA", False):
            self.assertFalse(samples.allowed(self.prefs, APP))

    def test_pause_exclusions_and_password_apps(self):
        self.prefs.samples_enabled = True
        for app in ("", "com.apple.Passwords", "com.1password.1password"):
            self.assertFalse(samples.allowed(self.prefs, app))
        self.prefs.samples_excluded = [APP]
        self.assertFalse(samples.allowed(self.prefs, APP))
        self.prefs.samples_excluded = []
        self.prefs.samples_paused = True
        self.assertFalse(samples.allowed(self.prefs, APP))

    def test_the_app_keeps_a_take_only_when_every_check_passes(self):
        self.prefs.samples_enabled = True
        keep = getattr(main.AppDelegate._keep_sample, "callable", main.AppDelegate._keep_sample)
        take = ((tone() * 32767).astype(np.int16), 16000)
        for ok, expanded, secure, expected in (
                (True, False, False, 1), (False, False, False, 0), (True, True, False, 0), (True, False, True, 0)):
            app = SimpleNamespace(_sample_ok=ok, _prefs=self.prefs, _samples=Mock())
            with patch.object(samples, "secure_input", return_value=secure):
                keep(app, take, "글", SimpleNamespace(app=APP, expanded=expanded))
            self.assertEqual(app._samples.add.call_count, expected)


if __name__ == "__main__":
    unittest.main()
