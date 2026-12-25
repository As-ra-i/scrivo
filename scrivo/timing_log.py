"""Per-dictation timing log, to see where the wait between key release and text goes.

One line per dictation in ~/Library/Logs/scrivo/timing.log (also sent to NSLog):

    2026-11-01 14:03:22 audio=5.28s release_to_asr=120ms model_wait=0ms
    decode=2ms generate=912ms tokens=39 (19.8ms/tok) numbers=0ms paste=253ms total=1290ms
    passes=3 background=640ms tail_tokens=7 mic_start=85ms mic_close=120ms
    mic_block=512 mic_overflows=0 mic_lost=0ms

With live transcription `generate` is only the pass after key release and
`paste`/`total` stop when the text has been pasted (the clipboard is put back
afterwards, out of the user's way).
"""

import os
import time
from scrivo import APP_NAME

LOG_DIR = os.path.expanduser(f"~/Library/Logs/{APP_NAME}")
LOG_PATH = os.path.join(LOG_DIR, "timing.log")
# A line is ~150 bytes, so this is years of use; stop rather than grow forever.
MAX_LOG_BYTES = 1_000_000


def format_line(
    *,
    release_to_asr_ms: float,
    model_wait_ms: float,
    asr_ms: float,
    paste_ms: float,
    total_ms: float,
    audio_s: float | None = None,
    decode_ms: float | None = None,
    generate_ms: float | None = None,
    tokens: int | None = None,
    numbers_ms: float | None = None,
    writing_ms: float | None = None,
    passes: int | None = None,
    background_ms: float | None = None,
    final_generated: int | None = None,
    mic_start_ms: float | None = None,
    mic_close_ms: float | None = None,
    mic_block: int | None = None,
    mic_overflows: int | None = None,
    mic_lost_ms: float | None = None,
) -> str:
    parts = []
    if audio_s is not None:
        parts.append(f"audio={audio_s:.2f}s")
    parts.append(f"release_to_asr={release_to_asr_ms:.0f}ms")
    parts.append(f"model_wait={model_wait_ms:.0f}ms")
    if decode_ms is not None:
        parts.append(f"decode={decode_ms:.0f}ms")
    if generate_ms is not None:
        gen = f"generate={generate_ms:.0f}ms"
        if tokens:
            gen += f" tokens={tokens} ({generate_ms / tokens:.1f}ms/tok)"
        parts.append(gen)
    else:
        parts.append(f"asr={asr_ms:.0f}ms")
    if numbers_ms is not None:
        parts.append(f"numbers={numbers_ms:.1f}ms")
    if writing_ms is not None:
        parts.append(f"writing={writing_ms:.1f}ms")
    parts.append(f"paste={paste_ms:.0f}ms")
    parts.append(f"total={total_ms:.0f}ms")
    # Live transcription: how much was done while the key was still held
    # (passes, their total compute time) and how many tokens were left to
    # generate after release. `total` now ends when the text is pasted.
    if passes is not None:
        parts.append(f"passes={passes}")
    if background_ms is not None:
        parts.append(f"background={background_ms:.0f}ms")
    if final_generated is not None:
        parts.append(f"tail_tokens={final_generated}")
    # Microphone: key press to first audio block, and stream shutdown time.
    if mic_start_ms is not None:
        parts.append(f"mic_start={mic_start_ms:.0f}ms")
    if mic_close_ms is not None:
        parts.append(f"mic_close={mic_close_ms:.0f}ms")
    # Capture health: frames per audio block, blocks flagged by the driver,
    # and audio missing between the first and last block (should be ~0).
    if mic_block:
        parts.append(f"mic_block={mic_block}")
    if mic_overflows is not None:
        parts.append(f"mic_overflows={mic_overflows}")
    if mic_lost_ms is not None:
        parts.append(f"mic_lost={mic_lost_ms:.0f}ms")
    return " ".join(parts)


def append(line: str, path: str = LOG_PATH) -> None:
    """Append a timestamped line; silently skip on any I/O problem."""
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        if os.path.exists(path) and os.path.getsize(path) > MAX_LOG_BYTES:
            return
        stamp = time.strftime("%Y-%m-%d %H:%M:%S")
        with open(path, "a", encoding="utf-8") as f:
            f.write(f"{stamp} {line}\n")
    except OSError:
        pass
