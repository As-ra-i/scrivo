"""Qwen3 ASR transcription using mlx-audio."""

import atexit
import gc
import os
import re
import threading
import time

import miniaudio
import mlx.core as mx
import numpy as np
from huggingface_hub import model_info, snapshot_download

from scrivo.mlx_runtime import (
    install_qwen_only_model_namespace,
    install_qwen_tokenizer_registry,
)


install_qwen_only_model_namespace()
install_qwen_tokenizer_registry()

from mlx_audio.stt.utils import load_model  # noqa: E402

from scrivo.korean_numbers import normalize_numbers  # noqa: E402
from scrivo.preferences import Preferences, SAMPLE_RATE  # noqa: E402
from scrivo.writing import WritingSession  # noqa: E402
from scrivo.writing_preferences import WritingPreferences  # noqa: E402


_model = None
_warmed_up = False
# Serializes load/unload so a background reload started when recording begins
# and the transcription that follows never race each other.
_load_lock = threading.Lock()


# Stage timings (ms) of the most recent transcribe() call, for the timing log.
last_timing: dict = {}


def is_model_loaded() -> bool:
    """Return True if the ASR model is loaded in memory."""
    return _model is not None


def is_model_cached(model_id: str) -> bool:
    """Return True if the model is already downloaded locally."""
    try:
        snapshot_download(repo_id=model_id, local_files_only=True)
        return True
    except Exception:
        return False


def get_model_size(model_id: str) -> int:
    """Return total model size in bytes. Returns 0 on error."""
    try:
        info = model_info(model_id, files_metadata=True)
        return sum(s.size for s in info.siblings if s.size)
    except Exception:
        return 0


def download_model(model_id: str) -> str:
    """Download model files and return local path."""
    return snapshot_download(repo_id=model_id)


def load_from_local(local_path: str):
    """Load model from a local directory into memory."""
    global _model, _warmed_up
    _model = load_model(local_path)
    _warmed_up = False
    _safe_warm_up()


def _local_snapshot(model_id: str) -> str | None:
    """Path of the already-downloaded model, or None.

    Loading by repo id asks the Hugging Face hub whether the files are still
    current on every load: half a second when the network is fine, and a
    stall when it is not. The app reloads the model after every idle unload,
    so it loads from the local copy whenever there is one.
    """
    try:
        return snapshot_download(repo_id=model_id, local_files_only=True)
    except Exception:
        return None


def _load_locked(prefs: Preferences = None):
    """Load the configured model. Caller must hold _load_lock."""
    global _model, _warmed_up
    if prefs is None:
        prefs = Preferences()
    model_id = prefs.model_id
    print(f"Loading model: {model_id} ...")
    _model = load_model(_local_snapshot(model_id) or model_id)
    _warmed_up = False
    _safe_warm_up()
    print("Model loaded.")


def load(prefs: Preferences = None):
    """Download + load in one step. Used by existing non-onboarding flow."""
    with _load_lock:
        _load_locked(prefs)


def ensure_loaded(prefs: Preferences = None):
    """Load the model unless it is already resident.

    Safe to call from several threads: the check and the load happen under one
    lock, so a transcription that starts while a background reload is running
    waits for that reload instead of loading a second copy.
    """
    with _load_lock:
        if _model is None:
            _load_locked(prefs)


def unload() -> bool:
    """Release the model and its GPU buffers. Returns True if something was freed."""
    global _model, _warmed_up
    with _load_lock:
        if _model is None:
            return False
        _model = None
        _warmed_up = False
    gc.collect()
    try:
        mx.clear_cache()
    except Exception as e:  # pragma: no cover - best effort
        print(f"mx.clear_cache failed: {e}")
    return True


def _decode_audio(path: str) -> np.ndarray:
    """Decode and resample a recorded WAV to mono 16 kHz float32 audio."""
    decoded = miniaudio.decode_file(
        path,
        output_format=miniaudio.SampleFormat.FLOAT32,
        nchannels=1,
        sample_rate=SAMPLE_RATE,
    )
    return np.asarray(decoded.samples, dtype=np.float32)


_ECHO_STRIP = re.compile(r"[\s,;:.!?、。，·'\"()\[\]-]+")


def _normalize_for_echo(text: str) -> str:
    return _ECHO_STRIP.sub("", text).casefold()


def is_custom_words_echo(text: str, custom_words: str) -> bool:
    """True when `text` is just the custom-words list (or a prefix/suffix run of it).

    The list is compared with punctuation and whitespace removed, so
    "하늘, 물리학과" and "하늘 물리학과." match. A single word from the list is NOT
    an echo: the user may legitimately have said it.
    """
    words = [w.strip() for w in custom_words.split(",") if w.strip()]
    if len(words) < 2 or not text:
        return False
    norm_text = _normalize_for_echo(text)
    if not norm_text:
        return False
    # Full list, or any contiguous run of at least two listed words.
    normalized = [_normalize_for_echo(word) for word in words]
    for i in range(len(normalized) - 1):
        offset = 0
        for j in range(i, len(normalized)):
            if not norm_text.startswith(normalized[j], offset):
                break
            offset += len(normalized[j])
            if offset == len(norm_text) and j > i:
                return True
    return False


def _build_system_prompt(custom_words: str) -> str | None:
    return f"Use the following spellings: {custom_words}" if custom_words else None


def warm_up():
    """Run a tiny silent transcription to trigger first-use compilation work."""
    global _warmed_up
    if _model is None or _warmed_up:
        return

    silence = np.zeros(SAMPLE_RATE // 2, dtype=np.float32)
    _model.generate(silence, max_tokens=1)
    _warmed_up = True


def _safe_warm_up():
    try:
        warm_up()
    except Exception as e:
        print(f"Model warm-up skipped: {e}")
    try:
        # The number rules build their tables on first use (about 45 ms);
        # pay that here rather than on the first dictation.
        normalize_numbers("삼십 분")
    except Exception:
        pass


def resample(samples: np.ndarray, samplerate: float) -> np.ndarray:
    """Mono int16 samples at the device rate -> 16 kHz float32.

    Same miniaudio converter _decode_audio() uses on a WAV file, so the model
    hears the same samples whether the audio came from memory or from disk.
    """
    converted = miniaudio.convert_frames(
        miniaudio.SampleFormat.SIGNED16,
        1,
        int(samplerate),
        np.ascontiguousarray(samples, dtype=np.int16).tobytes(),
        miniaudio.SampleFormat.FLOAT32,
        1,
        SAMPLE_RATE,
    )
    return np.frombuffer(converted, dtype=np.float32)


def _generation_options(prefs: Preferences) -> dict:
    """language / system_prompt / max_tokens for the current preferences."""
    from scrivo.locales import ASR_LANGUAGE_MAP

    options = {
        "max_tokens": prefs.max_tokens,
        "system_prompt": _build_system_prompt(prefs.custom_words.strip()),
    }
    asr_lang = prefs.asr_language
    if asr_lang != "auto":
        language_param = ASR_LANGUAGE_MAP.get(asr_lang)
        if language_param is None:
            print(f"Unknown ASR language code: {asr_lang}, falling back to auto-detect")
        else:
            options["language"] = language_param
    return options


def _postprocess(text: str, prefs: Preferences, timing: dict, audio=None) -> str:
    """Apply final-only effects once, with a shared local timing breakdown."""
    started = time.perf_counter()
    recognized = text
    custom_words = prefs.custom_words.strip()
    if custom_words and is_custom_words_echo(text, custom_words):
        # Qwen3-ASR parrots the spelling hint back when the audio has no
        # intelligible speech (noise, muffled mic). That is never what the
        # user said, so treat it as an empty result.
        print("Dropped transcription that merely echoed the custom words.")
        text = ""
    elif not (isinstance(prefs, WritingSession) and prefs.protected):
        try:
            text = normalize_numbers(text)
        except Exception as e:  # never lose the transcript over a formatting rule
            print(f"Number normalization skipped: {e}")
    timing["numbers_ms"] = (time.perf_counter() - started) * 1000 if text else 0.0
    if text and isinstance(prefs, WritingSession):
        started = time.perf_counter()
        text = prefs.finish(text, audio, recognized=recognized)
        timing["writing_ms"] = (time.perf_counter() - started) * 1000
    last_timing.clear()
    last_timing.update(timing)
    return text


def _for_dictation(prefs):
    """Share the app's final pass with standalone and WAV transcription."""
    if prefs is None:
        prefs = Preferences()
    if isinstance(prefs, WritingPreferences):
        return WritingSession(prefs)
    return prefs


def transcribe_audio(audio: np.ndarray, prefs: Preferences = None) -> str:
    """One-shot transcription of 16 kHz float32 audio (no temp file)."""
    prefs = _for_dictation(prefs)
    t0 = time.perf_counter()
    result = _model.generate(audio, **_generation_options(prefs))
    tokens = getattr(result, "generation_tokens", None)
    timing = {
        "audio_s": len(audio) / SAMPLE_RATE,
        "decode_ms": 0.0,
        "generate_ms": (time.perf_counter() - t0) * 1000,
        "tokens": tokens if isinstance(tokens, int) else None,
    }
    return _postprocess(result.text.strip(), prefs, timing, audio)


# How long finish() waits for the text beyond the length of the recording.
# Covers a cold model load plus the last pass with a wide margin.
FINISH_TIMEOUT_SECONDS = 45.0
# Seconds between handing the text over and freeing the dictation's buffers.
_CLEANUP_DELAY = 0.5
# Held while a finished dictation frees its buffers; the next one waits for it
# before touching the GPU.
_cleanup_lock = threading.Lock()
_last_worker: threading.Thread | None = None
# Sessions whose buffers are waiting to be freed (see LiveTranscription._run).
_stale_sessions: list = []


def _wait_for_cleanup():
    """At exit, let the last dictation finish freeing its GPU buffers.

    A daemon thread frozen in the middle of that by interpreter shutdown can
    leave the process hanging instead of quitting.
    """
    worker = _last_worker
    if worker is not None and worker.is_alive():
        worker.join(5.0)


atexit.register(_wait_for_cleanup)


class LiveTranscription:
    """Transcribes one dictation while it is still being recorded.

    A single worker thread owns the model from start() until the text is
    ready. While the key is held it re-decodes the audio captured so far every
    PASS_INTERVAL_SECONDS (see scrivo.streaming); after release it runs the
    last pass over the complete audio. The text is that of a one-shot
    transcription of the whole recording, bar near-ties between two tokens
    (see scrivo.streaming); only the waiting moves.

        live = LiveTranscription(prefs, recorder.snapshot)
        live.start()            # key down
        ...
        live.release()          # key up: stop background work right away
        text = live.finish(samples, samplerate)
    """

    def __init__(self, prefs: Preferences, snapshot, seconds=None):
        """`snapshot()` returns (int16 samples, sample rate) recorded so far,
        or None. `seconds()`, if given, is a cheap way to ask how much that
        is, so the audio is only copied when a pass is actually due."""
        self._prefs = _for_dictation(prefs)
        self._snapshot = snapshot
        self._seconds = seconds
        self._released = threading.Event()
        self._have_final = threading.Event()
        self._done = threading.Event()
        self._cancelled = False
        self._final = None
        self._finish_called_at = 0.0
        self._text = ""
        self._error: Exception | None = None
        self._thread: threading.Thread | None = None
        # Keeps the decode state alive until _run frees it (see there).
        self._session = None
        # Filled in by the worker, read by the timing log.
        self.model_wait_ms = 0.0
        self.background_passes = 0
        self.preview = ""
        self.background_ms = 0.0

    def start(self):
        global _last_worker
        self._thread = _last_worker = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def release(self):
        """The key is up: let a pass in flight stop after its current token."""
        self._released.set()

    def cancel(self):
        """Discard the dictation (accidental tap, cancelled recording)."""
        self._cancelled = True
        self._released.set()
        self._have_final.set()

    def finish(self, samples: np.ndarray, samplerate: float) -> str:
        """Hand over the complete recording and wait for its text."""
        self._final = (samples, samplerate)
        self._finish_called_at = time.perf_counter()
        self._released.set()
        self._have_final.set()
        # Never leave the app busy forever: if the worker is stuck (a model
        # load that does not return, a GPU call that hangs), report an error
        # so the hotkey works again.
        seconds = len(samples) / samplerate if samplerate else 0.0
        if not self._done.wait(FINISH_TIMEOUT_SECONDS + seconds):
            self._cancelled = True
            raise TimeoutError("Transcription did not finish in time")
        if self._error is not None:
            raise self._error
        return self._text

    # --- worker thread ---

    def _run(self):
        try:
            self._work()
        except Exception as e:
            self._error = e
        finally:
            self._done.set()
            # Freeing this dictation's GPU buffers takes a few hundred ms and
            # holds the interpreter lock while it does, which would stall the
            # thread that is about to paste the text. Let the paste go first.
            time.sleep(_CLEANUP_DELAY)
            with _cleanup_lock:
                _stale_sessions.append(self._session)
                self._session = None
                # A quick next dictation may already be recording. The same
                # lock that would stall the paste also stalls the microphone
                # callback, so leave the freeing to that dictation's worker.
                if _last_worker is threading.current_thread():
                    _stale_sessions.clear()
                    try:
                        mx.clear_cache()
                    except Exception:
                        pass

    def _work(self):
        from scrivo import streaming

        t0 = time.perf_counter()
        ensure_loaded(self._prefs)
        self.model_wait_ms = (time.perf_counter() - t0) * 1000
        with _cleanup_lock:
            pass  # the previous dictation has finished freeing its buffers
        options = _generation_options(self._prefs)
        session = self._session = streaming.StreamingSession(
            _model,
            language=options.get("language"),
            system_prompt=options["system_prompt"],
            max_tokens=options["max_tokens"],
        )

        decoded_seconds = 0.0
        while not self._released.wait(0.05):
            if session is None:
                continue
            due = streaming.FIRST_PASS_SECONDS if not decoded_seconds else (
                decoded_seconds + streaming.PASS_INTERVAL_SECONDS
            )
            if self._seconds is not None and not (
                due <= self._seconds() <= streaming.MAX_STREAMING_SECONDS
            ):
                continue
            snap = self._snapshot()
            if snap is None:
                continue
            samples, samplerate = snap
            seconds = len(samples) / samplerate
            if seconds < due or seconds > streaming.MAX_STREAMING_SECONDS:
                continue
            decoded_seconds = seconds
            started = time.perf_counter()
            try:
                session.step(
                    resample(samples, samplerate),
                    should_stop=self._released.is_set,
                    max_tokens=streaming.background_token_cap(seconds),
                )
                if not self._released.is_set():
                    draft = session.text()
                    words = self._prefs.custom_words.strip()
                    if draft and not (words and is_custom_words_echo(draft, words)):
                        self.preview = draft
            except Exception as e:
                # Background passes are an optimisation; the dictation itself
                # falls back to a plain one-shot transcription.
                print(f"Background transcription pass failed: {e}")
                session = self._session = None
            self.background_passes += 1
            self.background_ms += (time.perf_counter() - started) * 1000

        self._have_final.wait()
        if self._cancelled or self._final is None:
            return

        samples, samplerate = self._final
        t0 = time.perf_counter()
        # How long finish() had to wait for a background pass to let go.
        handover_ms = (t0 - self._finish_called_at) * 1000
        audio = resample(samples, samplerate)
        t_resampled = time.perf_counter()
        seconds = len(audio) / SAMPLE_RATE
        text = None
        timing = {"audio_s": seconds, "decode_ms": (t_resampled - t0) * 1000}
        if session is not None and seconds <= streaming.MAX_STREAMING_SECONDS:
            try:
                session.step(
                    audio,
                    max_tokens=streaming.final_token_cap(seconds, options["max_tokens"]),
                )
                text = session.text()
                timing.update(
                    generate_ms=(time.perf_counter() - t_resampled) * 1000,
                    tokens=len(session.tokens),
                    final_generated=session.last_timing.get("generated"),
                    final=dict(session.last_timing),
                )
            except Exception as e:
                print(f"Streaming transcription failed, falling back to one-shot: {e}")
        if text is None:
            result = _model.generate(audio, **options)
            text = result.text.strip()
            tokens = getattr(result, "generation_tokens", None)
            timing.update(
                generate_ms=(time.perf_counter() - t_resampled) * 1000,
                tokens=tokens if isinstance(tokens, int) else None,
            )
        timing.update(
            passes=self.background_passes,
            background_ms=self.background_ms,
            handover_ms=handover_ms,
        )
        self._text = _postprocess(text, self._prefs, timing, audio)
        self._done.set()


def transcribe(raw_wav_path: str, prefs: Preferences = None) -> str:
    """
    Transcribe a recorded WAV with Qwen3-ASR.

    miniaudio decodes and resamples the WAV to 16 kHz mono, so no external
    ffmpeg or SciPy runtime is needed. Cleans up the temp file after processing.
    """
    prefs = _for_dictation(prefs)
    try:
        kwargs = _generation_options(prefs)
        t0 = time.perf_counter()
        audio = _decode_audio(raw_wav_path)
        t_decode = time.perf_counter()
        result = _model.generate(audio, **kwargs)
        t_generate = time.perf_counter()
        tokens = getattr(result, "generation_tokens", None)
        timing = {
            "audio_s": len(audio) / SAMPLE_RATE,
            "decode_ms": (t_decode - t0) * 1000,
            "generate_ms": (t_generate - t_decode) * 1000,
            "tokens": tokens if isinstance(tokens, int) else None,
        }
        return _postprocess(result.text.strip(), prefs, timing, audio)
    finally:
        try:
            os.unlink(raw_wav_path)
        except OSError:
            pass
