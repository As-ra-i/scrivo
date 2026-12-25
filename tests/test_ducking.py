import json
import unittest

import CoreAudio as ca

from scrivo.ducking import LEVEL, Ducker, Output


class Out:
    def __init__(self, volume=0.8, playing=True):
        self.level, self.playing, self.mute, self.steps = volume, playing, False, 0

    def device(self): return 7
    def uid(self, device): return "speaker"
    def find(self, uid): return 7 if uid == "speaker" else None
    def muted(self, device): return self.mute
    def music(self): return self.playing
    def volume(self, device): return self.level

    def set_volume(self, device, value):
        self.level = round(value * 64) / 64  # devices settle on steps
        return self.level


class Store(dict):
    def setObject_forKey_(self, value, key): self[key] = value
    def stringForKey_(self, key): return self.get(key)
    def removeObjectForKey_(self, key): self.pop(key, None)


class Processes(Output):
    """Output with made-up (playing, transports of the devices it records) apps."""

    def __init__(self, *apps): self.apps = apps

    def _read(self, obj, selector, scope=0):
        if selector == ca.kAudioProcessPropertyDevices:
            ids = [100 * obj + i + 100 for i in range(len(self.apps[obj][1]))]
        else:
            ids = range(len(self.apps))
        return b"".join(i.to_bytes(4, "little") for i in ids)

    def _number(self, obj, selector, *_, kind="I"):
        if selector == ca.kAudioDevicePropertyTransportType:
            process, device = divmod(obj - 100, 100)
            return self.apps[process][1][device]
        playing, inputs = self.apps[obj]
        return {ca.kAudioProcessPropertyIsRunningOutput: playing,
                ca.kAudioProcessPropertyIsRunningInput: bool(inputs)}.get(selector, -1)


class MusicTests(unittest.TestCase):
    def test_a_loopback_app_is_neither_music_nor_a_call(self):
        virtual, mic = ca.kAudioDeviceTransportTypeVirtual, ca.kAudioDeviceTransportTypeBuiltIn
        router, song = (1, [virtual]), (1, [])
        call, mixed = (1, [mic]), (1, [virtual, mic])
        for apps, expected in (((router, song), True), ((song, router), True), ((router,), False),
                               ((router, song, call), False), ((song, mixed), False),
                               ((song,), True), ((song, call), False)):
            self.assertIs(Processes(*apps).music(), expected, apps)


class DuckTests(unittest.TestCase):
    def make(self, on=True, **kw):
        self.out, self.store = Out(**kw), Store()
        self.now = 0.0
        duck = Ducker(lambda: on, self.out, self.store, self.tick, lambda: self.now)
        self.addCleanup(duck._worker.shutdown)
        return duck

    def tick(self, seconds):
        self.now += seconds

    def wait(self, duck):
        duck._worker.submit(int).result(5)

    def test_lowers_then_returns_to_the_same_volume(self):
        duck = self.make(volume=0.75)
        duck.start(); self.wait(duck)
        self.assertAlmostEqual(self.out.level, 0.75 * LEVEL, delta=0.02)
        self.assertIn("duck_restore", self.store)
        duck.stop(); self.wait(duck)
        self.assertEqual(self.out.level, 0.75)
        self.assertEqual(self.store, {})

    def test_leaves_silence_mute_quiet_calls_and_off_alone(self):
        for on, kw, mute in ((True, {"playing": False}, False), (True, {}, True),
                             (True, {"volume": 0.05}, False), (False, {}, False)):
            duck = self.make(on, **kw)
            self.out.mute, before = mute, self.out.level
            duck.start(); self.wait(duck); duck.stop(); self.wait(duck)
            self.assertEqual(self.out.level, before)

    def test_a_volume_changed_by_hand_wins(self):
        duck = self.make()
        duck.start(); self.wait(duck)
        self.out.level = 0.5
        duck.stop(); self.wait(duck)
        self.assertEqual(self.out.level, 0.5)
        self.assertEqual(self.store, {})

    def test_stopping_and_starting_midway_keeps_the_first_volume(self):
        duck = self.make(volume=0.75)
        calls = []

        def flip(seconds):
            self.tick(seconds)
            calls.append(1)
            if len(calls) == 3:
                duck.stop()
            elif len(calls) == 5:
                duck.start()
        duck._sleep = flip
        duck.start()
        for _ in range(4):
            self.wait(duck)
        self.assertAlmostEqual(self.out.level, 0.75 * LEVEL, delta=0.02)
        duck.stop(); self.wait(duck)
        self.assertEqual(self.out.level, 0.75)

    def test_quitting_restores_at_once(self):
        duck = self.make(volume=0.75)
        duck.start(); self.wait(duck); duck.close()
        self.assertEqual(self.out.level, 0.75)

    def test_recovers_after_a_crash_unless_changed_since(self):
        for now, expected in ((0.25, 0.75), (0.5, 0.5)):
            duck = self.make(volume=now)
            self.store["duck_restore"] = json.dumps(
                {"uid": "speaker", "original": 0.75, "level": 0.25})
            duck.recover(); self.wait(duck)
            self.assertEqual(self.out.level, expected)
            self.assertEqual(self.store, {})


if __name__ == "__main__":
    unittest.main()
