"""Tests for transcriber download/load split."""
from array import array
import threading
import unittest
from unittest.mock import patch, MagicMock

import numpy as np


class TestGetModelSize(unittest.TestCase):
    @patch("scrivo.transcriber.model_info")
    def test_returns_size_in_bytes(self, mock_info):
        sibling = MagicMock()
        sibling.size = 600_000_000
        mock_info.return_value = MagicMock(siblings=[sibling, sibling])

        from scrivo.transcriber import get_model_size
        size = get_model_size("mlx-community/Qwen3-ASR-1.7B-8bit")
        self.assertEqual(size, 1_200_000_000)
        mock_info.assert_called_once_with("mlx-community/Qwen3-ASR-1.7B-8bit", files_metadata=True)

    @patch("scrivo.transcriber.model_info")
    def test_returns_zero_on_error(self, mock_info):
        mock_info.side_effect = Exception("network error")

        from scrivo.transcriber import get_model_size
        size = get_model_size("mlx-community/Qwen3-ASR-1.7B-8bit")
        self.assertEqual(size, 0)


class TestDownloadModel(unittest.TestCase):
    @patch("scrivo.transcriber.snapshot_download")
    def test_calls_snapshot_download(self, mock_dl):
        mock_dl.return_value = "/fake/path"

        from scrivo.transcriber import download_model
        path = download_model("test-model")
        self.assertEqual(path, "/fake/path")
        mock_dl.assert_called_once_with(repo_id="test-model")


class TestWarmUp(unittest.TestCase):
    def test_warm_up_runs_single_dummy_generate(self):
        import scrivo.transcriber as transcriber

        model = MagicMock()
        old_model = transcriber._model
        old_warmed_up = transcriber._warmed_up
        try:
            transcriber._model = model
            transcriber._warmed_up = False

            transcriber.warm_up()

            model.generate.assert_called_once()
            audio = model.generate.call_args.args[0]
            np.testing.assert_array_equal(
                audio,
                np.zeros(transcriber.SAMPLE_RATE // 2, dtype=np.float32),
            )
            self.assertEqual(model.generate.call_args.kwargs, {"max_tokens": 1})
            self.assertTrue(transcriber._warmed_up)
        finally:
            transcriber._model = old_model
            transcriber._warmed_up = old_warmed_up

    @patch("scrivo.transcriber._safe_warm_up")
    @patch("scrivo.transcriber.load_model", return_value=MagicMock())
    def test_load_from_local_triggers_warm_up(self, mock_load_model, mock_safe_warm_up):
        from scrivo.transcriber import load_from_local

        load_from_local("/tmp/model")

        mock_load_model.assert_called_once_with("/tmp/model")
        mock_safe_warm_up.assert_called_once_with()


class TestUnloadAndEnsureLoaded(unittest.TestCase):
    def setUp(self):
        import scrivo.transcriber as transcriber
        self.transcriber = transcriber
        self._old = (transcriber._model, transcriber._warmed_up)

    def tearDown(self):
        self.transcriber._model, self.transcriber._warmed_up = self._old

    def test_unload_releases_model_and_reports(self):
        t = self.transcriber
        t._model = MagicMock()
        t._warmed_up = True
        with patch.object(t.mx, "clear_cache") as clear:
            self.assertTrue(t.unload())
        self.assertIsNone(t._model)
        self.assertFalse(t._warmed_up)
        self.assertFalse(t.is_model_loaded())
        clear.assert_called_once()

    def test_unload_when_nothing_loaded_is_noop(self):
        t = self.transcriber
        t._model = None
        with patch.object(t.mx, "clear_cache") as clear:
            self.assertFalse(t.unload())
        clear.assert_not_called()

    @patch("scrivo.transcriber._safe_warm_up")
    @patch("scrivo.transcriber.load_model")
    def test_ensure_loaded_loads_once(self, mock_load_model, _warm):
        t = self.transcriber
        t._model = None
        mock_load_model.return_value = MagicMock()
        prefs = MagicMock(model_id="some/model")
        t.ensure_loaded(prefs)
        t.ensure_loaded(prefs)
        mock_load_model.assert_called_once_with("some/model")

    @patch("scrivo.transcriber._safe_warm_up")
    @patch("scrivo.transcriber.load_model")
    def test_cached_model_loads_from_disk_without_asking_the_hub(self, mock_load_model, _warm):
        t = self.transcriber
        t._model = None
        mock_load_model.return_value = MagicMock()
        with patch("scrivo.transcriber.snapshot_download", return_value="/cache/snap") as dl:
            t.ensure_loaded(MagicMock(model_id="some/model"))
        dl.assert_called_once_with(repo_id="some/model", local_files_only=True)
        mock_load_model.assert_called_once_with("/cache/snap")
        self.assertTrue(t.is_model_loaded())

    @patch("scrivo.transcriber._safe_warm_up")
    @patch("scrivo.transcriber.load_model")
    def test_concurrent_ensure_loaded_loads_once(self, mock_load_model, _warm):
        import threading, time
        t = self.transcriber
        t._model = None

        def slow_load(model_id):
            time.sleep(0.2)
            return MagicMock()

        mock_load_model.side_effect = slow_load
        prefs = MagicMock(model_id="some/model")
        threads = [threading.Thread(target=t.ensure_loaded, args=(prefs,)) for _ in range(3)]
        for th in threads:
            th.start()
        for th in threads:
            th.join()
        self.assertEqual(mock_load_model.call_count, 1)


class TestCustomWordsEcho(unittest.TestCase):
    def test_full_list_echo_is_detected(self):
        from scrivo.transcriber import is_custom_words_echo
        self.assertTrue(is_custom_words_echo("하늘, 물리학과", "하늘, 물리학과"))
        self.assertTrue(is_custom_words_echo("하늘 물리학과.", "하늘, 물리학과"))
        self.assertTrue(is_custom_words_echo("MLX, Qwen, Scrivo", "MLX, Qwen, Scrivo"))
        self.assertTrue(is_custom_words_echo("qwen Scrivo", "MLX, Qwen, Scrivo"))

    def test_single_word_or_real_speech_is_kept(self):
        from scrivo.transcriber import is_custom_words_echo
        self.assertFalse(is_custom_words_echo("하늘", "하늘, 물리학과"))
        self.assertFalse(is_custom_words_echo("하늘은 물리학과 학생입니다", "하늘, 물리학과"))
        self.assertFalse(is_custom_words_echo("", "하늘, 물리학과"))
        self.assertFalse(is_custom_words_echo("하늘", "하늘"))

    @patch("scrivo.transcriber._decode_audio", return_value=np.zeros(16000, dtype=np.float32))
    def test_transcribe_drops_echo(self, _decode):
        import os, tempfile
        import scrivo.transcriber as t
        fd, path = tempfile.mkstemp(suffix=".wav"); os.close(fd)
        old = t._model
        try:
            t._model = MagicMock()
            t._model.generate.return_value = MagicMock(text="하늘, 물리학과")
            prefs = MagicMock(max_tokens=10, custom_words="하늘, 물리학과", asr_language="auto")
            self.assertEqual(t.transcribe(path, prefs), "")
            t._model.generate.return_value = MagicMock(text="안녕하세요")
            fd, path = tempfile.mkstemp(suffix=".wav"); os.close(fd)
            self.assertEqual(t.transcribe(path, prefs), "안녕하세요")
        finally:
            t._model = old


class TestNumberHandling(unittest.TestCase):
    def test_system_prompt_always_asks_for_digits(self):
        from scrivo.transcriber import NUMBER_STYLE_HINT, _build_system_prompt
        self.assertEqual(_build_system_prompt(""), NUMBER_STYLE_HINT)
        prompt = _build_system_prompt("하늘, 물리학과")
        self.assertTrue(prompt.startswith("Use the following spellings: 하늘, 물리학과\n"))
        self.assertTrue(prompt.endswith(NUMBER_STYLE_HINT))

    @patch("scrivo.transcriber._decode_audio", return_value=np.zeros(32000, dtype=np.float32))
    def test_transcribe_converts_numbers_and_records_timing(self, _decode):
        import os, tempfile
        import scrivo.transcriber as t
        fd, path = tempfile.mkstemp(suffix=".wav"); os.close(fd)
        old = t._model
        try:
            t._model = MagicMock()
            t._model.generate.return_value = MagicMock(
                text="키보드는 사십이만 원에 샀어", generation_tokens=12
            )
            prefs = MagicMock(max_tokens=10, custom_words="", asr_language="auto")
            self.assertEqual(t.transcribe(path, prefs), "키보드는 42만 원에 샀어")
            self.assertEqual(
                t._model.generate.call_args.kwargs["system_prompt"], t.NUMBER_STYLE_HINT
            )
            self.assertEqual(t.last_timing["audio_s"], 2.0)
            self.assertEqual(t.last_timing["tokens"], 12)
            self.assertEqual(
                set(t.last_timing), {"audio_s", "decode_ms", "generate_ms", "tokens", "numbers_ms"}
            )
        finally:
            t._model = old

    @patch("scrivo.transcriber._decode_audio", return_value=np.zeros(16000, dtype=np.float32))
    def test_a_failing_number_rule_never_loses_the_transcript(self, _decode):
        import os, tempfile
        import scrivo.transcriber as t
        fd, path = tempfile.mkstemp(suffix=".wav"); os.close(fd)
        old = t._model
        try:
            t._model = MagicMock()
            t._model.generate.return_value = MagicMock(text="사십이만 원")
            prefs = MagicMock(max_tokens=10, custom_words="", asr_language="auto")
            with patch("scrivo.transcriber.normalize_numbers", side_effect=RuntimeError("boom")):
                self.assertEqual(t.transcribe(path, prefs), "사십이만 원")
        finally:
            t._model = old


class TestDecodeAudio(unittest.TestCase):
    @patch("scrivo.transcriber.miniaudio.decode_file")
    def test_decodes_as_mono_16khz_float32(self, mock_decode):
        from scrivo import transcriber

        mock_decode.return_value = MagicMock(samples=array("f", [0.25, -0.5]))

        audio = transcriber._decode_audio("/tmp/recording.wav")

        mock_decode.assert_called_once_with(
            "/tmp/recording.wav",
            output_format=transcriber.miniaudio.SampleFormat.FLOAT32,
            nchannels=1,
            sample_rate=transcriber.SAMPLE_RATE,
        )
        np.testing.assert_array_equal(
            audio,
            np.array([0.25, -0.5], dtype=np.float32),
        )


class TestResample(unittest.TestCase):
    def test_matches_decoding_the_same_samples_from_a_wav_file(self):
        import os, tempfile
        import soundfile as sf
        from scrivo.transcriber import _decode_audio, resample

        rng = np.random.default_rng(0)
        samples = (rng.standard_normal(44100 * 2) * 3000).astype(np.int16)
        fd, path = tempfile.mkstemp(suffix=".wav"); os.close(fd)
        try:
            sf.write(path, samples, 44100, subtype="PCM_16")
            from_file = _decode_audio(path)
        finally:
            os.unlink(path)
        in_memory = resample(samples, 44100.0)
        self.assertEqual(in_memory.dtype, np.float32)
        n = min(len(from_file), len(in_memory))
        self.assertLessEqual(abs(len(from_file) - len(in_memory)), 1)
        np.testing.assert_array_equal(in_memory[:n], from_file[:n])


class FakeSession:
    """Stands in for streaming.StreamingSession: records what it was given."""

    instances = []
    fail_on_final = False
    fail_in_background = False

    def __init__(self, model, **kwargs):
        self.kwargs = kwargs
        self.steps = []          # (seconds of audio, background?)
        self.tokens = [1, 2, 3]
        self.last_timing = {"generated": 2, "prefill_ms": 1.0}
        FakeSession.instances.append(self)

    def step(self, audio, should_stop=None, max_tokens=None):
        background = should_stop is not None
        if background and FakeSession.fail_in_background:
            raise RuntimeError("background boom")
        if not background and FakeSession.fail_on_final:
            raise RuntimeError("final boom")
        self.steps.append((len(audio) / 16000, background))
        self.max_tokens = max_tokens
        return True

    def text(self):
        return "사십이만 원 냈어"


class TestLiveTranscription(unittest.TestCase):
    def setUp(self):
        import scrivo.transcriber as t
        from scrivo import streaming

        self.t = t
        FakeSession.instances = []
        FakeSession.fail_on_final = False
        FakeSession.fail_in_background = False
        self._old_model = t._model
        t._model = MagicMock()
        t._model.generate.return_value = MagicMock(text="원샷 결과", generation_tokens=4)
        self.prefs = MagicMock(max_tokens=100, custom_words="", asr_language="auto")
        patches = [
            patch("scrivo.transcriber.ensure_loaded"),
            patch("scrivo.transcriber._CLEANUP_DELAY", 0),
            patch.object(streaming, "StreamingSession", FakeSession),
            patch.object(streaming, "FIRST_PASS_SECONDS", 0.5),
            patch.object(streaming, "PASS_INTERVAL_SECONDS", 0.5),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(lambda: setattr(t, "_model", self._old_model))

    def _take(self, seconds):
        return np.zeros(int(16000 * seconds), dtype=np.int16), 16000.0

    def test_final_text_is_postprocessed_and_timed(self):
        live = self.t.LiveTranscription(self.prefs, lambda: None)
        live.start()
        text = live.finish(*self._take(2.0))
        live._thread.join(5)
        self.assertEqual(text, "42만 원 냈어")
        session = FakeSession.instances[0]
        self.assertEqual(session.steps, [(2.0, False)])
        self.assertEqual(self.t.last_timing["audio_s"], 2.0)
        self.assertEqual(self.t.last_timing["passes"], 0)
        self.assertEqual(self.t.last_timing["final_generated"], 2)
        self.assertEqual(session.max_tokens, 100)  # min(prefs.max_tokens, cap for 2 s)
        self.t._model.generate.assert_not_called()

    def test_background_passes_run_on_growing_audio_while_recording(self):
        import time

        state = {"seconds": 0.0}
        live = self.t.LiveTranscription(self.prefs, lambda: self._take(state["seconds"]) if state["seconds"] else None)
        live.start()
        deadline = time.monotonic() + 5
        for seconds in (0.6, 1.2, 1.8):
            state["seconds"] = seconds
            while time.monotonic() < deadline:
                steps = FakeSession.instances[0].steps if FakeSession.instances else []
                if steps and steps[-1][0] == seconds:
                    break
                time.sleep(0.01)
        live.release()
        live.finish(*self._take(2.0))
        live._thread.join(5)
        steps = FakeSession.instances[0].steps
        self.assertEqual(steps, [(0.6, True), (1.2, True), (1.8, True), (2.0, False)])
        self.assertEqual(live.background_passes, 3)
        self.assertEqual(live.preview, "사십이만 원 냈어")

    def test_audio_is_not_copied_until_a_pass_is_due(self):
        import time

        snapshots = []

        def snapshot():
            snapshots.append(1)
            return self._take(0.2)

        live = self.t.LiveTranscription(self.prefs, snapshot, seconds=lambda: 0.2)
        live.start()
        time.sleep(0.3)
        live.finish(*self._take(0.2))
        live._thread.join(5)
        self.assertEqual(snapshots, [])

    def test_failed_final_pass_falls_back_to_one_shot(self):
        FakeSession.fail_on_final = True
        live = self.t.LiveTranscription(self.prefs, lambda: None)
        live.start()
        self.assertEqual(live.finish(*self._take(1.0)), "원샷 결과")
        live._thread.join(5)
        self.t._model.generate.assert_called_once()

    def test_failed_background_pass_falls_back_to_one_shot(self):
        import time

        FakeSession.fail_in_background = True
        live = self.t.LiveTranscription(self.prefs, lambda: self._take(1.0))
        live.start()
        deadline = time.monotonic() + 5
        while live.background_passes == 0 and time.monotonic() < deadline:
            time.sleep(0.01)
        self.assertEqual(live.finish(*self._take(1.0)), "원샷 결과")
        live._thread.join(5)

    def test_cleanup_is_left_to_the_newest_dictation(self):
        # Freeing GPU buffers holds the interpreter lock; it must not happen
        # while a newer dictation is recording.
        transcriber = self.t
        calls = []
        me = threading.current_thread()
        live = transcriber.LiveTranscription.__new__(transcriber.LiveTranscription)
        live._session = object()
        live._done = threading.Event()
        live._work = lambda: None
        with patch.object(transcriber, "_CLEANUP_DELAY", 0), \
                patch.object(transcriber, "_stale_sessions", []) as stale, \
                patch.object(transcriber.mx, "clear_cache", lambda: calls.append(1)):
            with patch.object(transcriber, "_last_worker", object()):
                live._run()
            self.assertEqual((calls, len(stale)), ([], 1))
            live._session = object()
            with patch.object(transcriber, "_last_worker", me):
                live._run()
            self.assertEqual((calls, stale), ([1], []))

    def test_finish_gives_up_when_the_worker_never_answers(self):
        import threading

        gate = threading.Event()
        with (
            patch("scrivo.transcriber.ensure_loaded", side_effect=lambda prefs: gate.wait(5)),
            patch("scrivo.transcriber.FINISH_TIMEOUT_SECONDS", 0.05),
        ):
            live = self.t.LiveTranscription(self.prefs, lambda: None)
            live.start()
            with self.assertRaises(TimeoutError):
                live.finish(*self._take(0.1))
            gate.set()
            live._thread.join(5)
        self.assertFalse(live._thread.is_alive())
        # The late worker must not transcribe a dictation nobody waits for.
        self.assertEqual([s.steps for s in FakeSession.instances], [[]])

    def test_cancel_discards_the_dictation(self):
        live = self.t.LiveTranscription(self.prefs, lambda: None)
        live.start()
        live.cancel()
        live._thread.join(5)
        self.assertFalse(live._thread.is_alive())
        self.assertEqual(FakeSession.instances[0].steps, [])
        self.t._model.generate.assert_not_called()

    def test_forced_language_reaches_the_session(self):
        self.prefs.asr_language = "ko"
        live = self.t.LiveTranscription(self.prefs, lambda: None)
        live.start()
        live.finish(*self._take(1.0))
        live._thread.join(5)
        self.assertEqual(FakeSession.instances[0].kwargs["language"], "Korean")


if __name__ == "__main__":
    unittest.main()
