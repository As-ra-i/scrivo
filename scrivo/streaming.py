"""Incremental Qwen3-ASR decoding: transcribe while the user is still speaking.

One-shot transcription spends almost all of its time generating text tokens
one at a time (about 16 ms each on an M5), and it cannot start before the key
is released, so the wait grows with the length of the dictation.

Here the work moves into the recording itself, without changing the result:

* While recording, a pass runs every second or two over *all* the audio
  captured so far and keeps the text it produced as a guess for the next pass.
* A pass does not trust the guess. It feeds the guess to the model in one
  batch, which yields the model's own choice at every position at once
  (about 0.3 ms per token instead of 16). Wherever the model, now hearing
  more audio, would have written something else, the guess is cut, the
  correct token is generated, and the rest of the guess is tried again from
  the point where the two line up.
* The pass after key release sees the complete audio. Its output is therefore
  the greedy decode a one-shot transcription would produce; the earlier
  passes only decided how much of it was already sitting there to be checked
  rather than generated. The one exception is a near-tie: the model's scores
  are 16-bit floats, a batched and a single-token forward can round them
  differently, and when the two best tokens are that close (about 0.2% of
  tokens) either may win. Seen once in testing, as one optional space.

Two caches make a pass cheap. The audio encoder works in independent
8-second windows, so finished windows are encoded once. And the prompt puts
the audio before the text, so the language model's key/value cache for the
finished windows carries over to the next pass.

Everything takes the model as an argument and keeps no global state, so
scripts/bench_asr.py can replay recordings through exactly what the app runs.
"""

from __future__ import annotations

import time
from typing import Callable, Optional, Protocol

import numpy as np

EOS_TOKEN_IDS = (151645, 151643)
SAMPLE_RATE = 16000

# Audio shorter than this is padded with silence, as mlx-audio's generate() does.
MIN_AUDIO_SECONDS = 1.0
# First background pass once this much audio exists; then one per interval.
FIRST_PASS_SECONDS = 1.5
PASS_INTERVAL_SECONDS = 1.5
# generate() cuts longer audio into separate chunks; one-shot handles those.
MAX_STREAMING_SECONDS = 1200.0

# After a mismatch, how far ahead in the old guess to look for the point where
# the freshly generated text lines up with it again.
_RESYNC_LOOKAHEAD = 4
# Stop trying to line up after this many generated tokens / failed attempts.
_RESYNC_GIVE_UP_TOKENS = 24
_RESYNC_MAX_FAILURES = 4
_HEAD_CHUNK = 256
_PREFILL_CHUNK = 2048


def background_token_cap(audio_seconds: float) -> int:
    """Most tokens a background pass may hold for this much audio.

    Speech runs at about 5 tokens per second; the cap leaves ample room and
    only bites when the model loops on audio that was cut mid-word.
    """
    return int(audio_seconds * 12) + 32


def final_token_cap(audio_seconds: float, max_tokens: int) -> int:
    """Token limit for the pass after key release.

    The configured limit is far above anything a dictation can contain, so on
    its own a model stuck repeating itself would keep the app busy for many
    minutes. Four times the usual speaking rate is still never reached by
    real speech and ends such a loop within seconds.
    """
    return min(max_tokens, int(audio_seconds * 20) + 64)


class GreedyLM(Protocol):
    """A language model positioned somewhere in a sequence."""

    def feed(self, tokens: list[int]) -> list[int]:
        """Consume tokens; for each, return the greedy next token after it."""

    def rewind(self, n: int) -> None:
        """Un-consume the last n tokens."""


def _resync_index(rest: list[int], generated: list[int], next_token: int) -> Optional[int]:
    """Where in `rest` (the unverified remainder of the guess) decoding lines up.

    Returns j such that rest[j] is the token the model is about to write, or
    None. Right after a mismatch only j=1 is considered (the guess had one
    extra token). Later, rest[j-1] must also equal the last generated token,
    unless j=0 (the model inserted tokens the guess did not have).
    """
    if not generated:
        return 1 if len(rest) > 1 and rest[1] == next_token else None
    limit = min(len(rest), len(generated) + _RESYNC_LOOKAHEAD)
    for j in range(limit):
        if rest[j] == next_token and (j == 0 or rest[j - 1] == generated[-1]):
            return j
    return None


def speculative_decode(
    lm: GreedyLM,
    next_token: int,
    guess: list[int],
    *,
    guess_preds: Optional[list[int]] = None,
    max_tokens: int,
    should_stop: Optional[Callable[[], bool]] = None,
    stats: Optional[dict] = None,
) -> tuple[list[int], bool, list[int]]:
    """Greedy-decode from the lm's position, using `guess` to skip ahead.

    `next_token` is the model's choice for the first position. If
    `guess_preds` is given, the lm has already consumed `guess` and these are
    its predictions after each guess token.

    Returns (tokens, finished, leftover). `tokens` is exactly what token-by-
    token greedy decoding would give, up to the point reached. `finished` is
    False if should_stop() ended the pass early; `leftover` is then the part
    of the guess that was still waiting to be checked.
    """
    stop = should_stop or (lambda: False)
    out: list[int] = []
    rest = list(guess)
    preds = guess_preds
    failures = 0
    resyncing = False
    n_generated = n_verified = n_batches = 0

    def done(finished, leftover):
        if stats is not None:
            stats.update(generated=n_generated, verified=n_verified, batches=n_batches)
        return out, finished, leftover

    while True:
        if rest:
            if preds is None:
                if stop():
                    return done(False, rest)
                preds = lm.feed(rest)
                n_batches += 1
            k = 0
            while k < len(rest) and rest[k] == next_token:
                next_token = preds[k]
                k += 1
            if k < len(rest):
                lm.rewind(len(rest) - k)
            out.extend(rest[:k])
            n_verified += k
            rest = rest[k:]
            preds = None
            if resyncing and k < 2:
                failures += 1
            if len(out) >= max_tokens:
                return done(True, [])

        generated: list[int] = []
        while True:
            if rest and failures < _RESYNC_MAX_FAILURES:
                j = _resync_index(rest, generated, next_token)
                if j is not None:
                    rest = rest[j:]
                    resyncing = True
                    break
            if next_token in EOS_TOKEN_IDS or len(out) >= max_tokens:
                return done(True, [])
            if stop():
                return done(False, rest if not generated else [])
            out.append(next_token)
            generated.append(next_token)
            n_generated += 1
            next_token = lm.feed([next_token])[0]
            if len(generated) >= _RESYNC_GIVE_UP_TOKENS:
                rest = []


class _KVDecoder:
    """GreedyLM over the Qwen3 text decoder and its key/value cache."""

    def __init__(self, core, cache):
        self._core = core
        self._cache = cache

    def _predict(self, hidden) -> list[int]:
        import mlx.core as mx

        core = self._core
        out: list[int] = []
        for start in range(0, hidden.shape[1], _HEAD_CHUNK):
            h = hidden[:, start : start + _HEAD_CHUNK, :]
            logits = (
                core.lm_head(h)
                if core.lm_head is not None
                else core.model.embed_tokens.as_linear(h)
            )
            out.extend(mx.argmax(logits, axis=-1)[0].tolist())
        return out

    def prefill(self, embeds, n_tail: int) -> list[int]:
        """Consume embeddings (L, H); return predictions at the last n_tail positions."""
        total = embeds.shape[0]
        first_kept = max(0, total - n_tail)
        kept = []
        for start in range(0, total, _PREFILL_CHUNK):
            chunk = embeds[start : start + _PREFILL_CHUNK]
            hidden = self._core.model(inputs_embeds=chunk[None], cache=self._cache)
            if start + chunk.shape[0] > first_kept:
                kept.append(hidden[:, max(0, first_kept - start) :, :])
        return self._predict(kept[0] if len(kept) == 1 else _concat(kept))

    def feed(self, tokens: list[int]) -> list[int]:
        import mlx.core as mx

        hidden = self._core.model(input_ids=mx.array([tokens]), cache=self._cache)
        return self._predict(hidden)

    def rewind(self, n: int) -> None:
        for layer_cache in self._cache:
            layer_cache.trim(n)


def _concat(arrays):
    import mlx.core as mx

    return mx.concatenate(arrays, axis=1)


def split_language(text: str) -> str:
    """Strip the 'language X<asr_text>' header the model writes in auto mode."""
    if "<asr_text>" in text and text.startswith("language "):
        return text[text.find("<asr_text>") + len("<asr_text>") :]
    return text


class StreamingSession:
    """One dictation, decoded a little further every time step() is called.

    Not thread-safe: every call must come from the one thread that owns the
    model for the duration of the dictation.
    """

    def __init__(
        self,
        model,
        *,
        language: Optional[str],
        system_prompt: Optional[str],
        max_tokens: int,
        reuse: bool = True,
    ):
        self._model = model
        self._core = getattr(model, "_model", model)
        self._language = language
        self._system_prompt = system_prompt
        self._max_tokens = max_tokens
        self._reuse = reuse
        audio_config = self._core.config.audio_config
        # The encoder attends within windows of this many mel frames (8 s).
        self._window_frames = int(audio_config.n_window_infer)
        self._window_tokens = self._tokens_per_window()
        # Finished windows: (mel frames they were computed from, features).
        self._windows: list[tuple[np.ndarray, object]] = []
        self._kv = None
        self._kv_audio_start = -1
        self._kv_windows = 0
        self.tokens: list[int] = []
        self.audio_seconds = 0.0
        self.passes = 0
        self.last_timing: dict = {}

    # --- audio encoder with per-window cache ---

    def _mel(self, audio: np.ndarray) -> np.ndarray:
        out = self._model._feature_extractor(
            audio,
            sampling_rate=SAMPLE_RATE,
            return_attention_mask=True,
            truncation=False,
            padding=True,
            return_tensors="np",
        )
        return np.asarray(out["input_features"][0])  # (mel bins, frames)

    def _encode(self, mel: np.ndarray):
        """Audio features for `mel`. Returns (features, index of first re-encoded window)."""
        import mlx.core as mx

        wf = self._window_frames
        n_complete = mel.shape[1] // wf
        reusable = 0
        if self._reuse:
            # The log-mel floor follows the loudest frame of the whole
            # recording, so a louder moment later can change earlier frames.
            # A window is reused only if its mel frames are bit-identical.
            while (
                reusable < min(n_complete, len(self._windows))
                and np.array_equal(self._windows[reusable][0], mel[:, reusable * wf : (reusable + 1) * wf])
            ):
                reusable += 1
        del self._windows[reusable:]

        parts = [features for _, features in self._windows]
        tail = mel[:, reusable * wf :]
        if tail.shape[1] > 0:
            features = self._core.get_audio_features(mx.array(tail[None]), None)
            mx.eval(features)
            parts.append(features)
            per_window = self._window_tokens
            for w in range(reusable, n_complete):
                i = (w - reusable) * per_window
                self._windows.append(
                    (mel[:, w * wf : (w + 1) * wf].copy(), features[i : i + per_window])
                )
        return (parts[0] if len(parts) == 1 else mx.concatenate(parts, axis=0)), reusable

    def _tokens_per_window(self) -> int:
        from mlx_audio.stt.models.qwen3_asr.qwen3_asr import _get_feat_extract_output_lengths
        import mlx.core as mx

        return int(_get_feat_extract_output_lengths(mx.array([self._window_frames]))[0].item())

    # --- one pass ---

    def step(
        self,
        audio: np.ndarray,
        should_stop: Optional[Callable[[], bool]] = None,
        max_tokens: Optional[int] = None,
    ) -> bool:
        """Decode over `audio` (16 kHz float32, everything recorded so far).

        Returns False if should_stop() ended the pass before the end of the
        text; `tokens` then holds the best guess so far. `max_tokens` caps
        this pass only (background passes use it so a repetition loop on
        half-heard audio cannot run away).
        """
        try:
            return self._step(audio, should_stop, max_tokens or self._max_tokens)
        except BaseException:
            # The key/value cache may be half written; never reuse it.
            self._kv = None
            self._windows = []
            raise

    def _step(self, audio, should_stop, max_tokens) -> bool:
        import mlx.core as mx

        t0 = time.perf_counter()
        min_samples = int(MIN_AUDIO_SECONDS * SAMPLE_RATE)
        if len(audio) < min_samples:
            audio = np.pad(audio, (0, min_samples - len(audio)))
        mel = self._mel(audio)
        t_mel = time.perf_counter()
        audio_features, first_new_window = self._encode(mel)
        n_audio = int(audio_features.shape[0])
        t_encode = time.perf_counter()

        head = np.asarray(
            self._model._build_prompt(n_audio, self._language, self._system_prompt)
        ).reshape(-1)
        guess = self.tokens
        ids = np.concatenate([head, np.asarray(guess, dtype=head.dtype)]) if guess else head
        embeds = self._core.model.embed_tokens(mx.array(ids)[None])[0]
        audio_start = int(np.flatnonzero(head == self._core.config.audio_token_id)[0])
        embeds = mx.concatenate(
            [
                embeds[:audio_start],
                audio_features.astype(embeds.dtype),
                embeds[audio_start + n_audio :],
            ],
            axis=0,
        )

        # Reuse the key/value cache up to the last audio window that is the
        # same as in the previous pass; everything after it is recomputed.
        reused = 0
        if self._reuse and self._kv is not None and self._kv_audio_start == audio_start:
            windows = min(self._kv_windows, first_new_window)
            reused = audio_start + windows * self._window_tokens
            for layer_cache in self._kv:
                layer_cache.trim(layer_cache.offset - reused)
        else:
            self._kv = self._core.make_cache()
        self._kv_audio_start = audio_start

        lm = _KVDecoder(self._core, self._kv)
        preds = lm.prefill(embeds[reused:], len(guess) + 1)
        t_prefill = time.perf_counter()

        stats: dict = {}
        tokens, finished, leftover = speculative_decode(
            lm,
            preds[0],
            guess,
            guess_preds=preds[1:],
            max_tokens=max_tokens,
            should_stop=should_stop,
            stats=stats,
        )
        t_end = time.perf_counter()

        self.tokens = tokens + leftover
        self._kv_windows = mel.shape[1] // self._window_frames
        self.audio_seconds = len(audio) / SAMPLE_RATE
        self.passes += 1
        self.last_timing = dict(
            mel_ms=(t_mel - t0) * 1000,
            encode_ms=(t_encode - t_mel) * 1000,
            prefill_ms=(t_prefill - t_encode) * 1000,
            decode_ms=(t_end - t_prefill) * 1000,
            prompt_tokens=int(len(ids)),
            reused_tokens=int(reused),
            guess_tokens=len(guess),
            **stats,
        )
        return finished

    def text(self) -> str:
        raw = self._model._tokenizer.decode(self.tokens, skip_special_tokens=True)
        if self._language is None:
            raw = split_language(raw)
        return raw.strip()
