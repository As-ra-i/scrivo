"""Offline benchmark for the transcription path.

    .venv/bin/python scripts/bench_asr.py profile  <clips...>
    .venv/bin/python scripts/bench_asr.py stream   <clips...> [--interval S] [--grid 1:1.5,0:1.5]

`profile` times the stages of a one-shot transcription and checks that the
decode in scrivo/streaming.py returns the same text as mlx-audio's generate().

`stream` replays each clip as if it were being recorded in real time: passes
run against the audio that would have existed at that moment, on a simulated
clock that advances by the real compute time. It reports how long the user
waits after releasing the key and how the text differs from one-shot.

`live` runs each clip in real time through transcriber.LiveTranscription, the
class the app uses, and compares with the old WAV-file path. Any sample rate.

For `profile` and `stream`, clips are 16 kHz mono WAV files. Loads its own copy of the model (about
2.5 GB of GPU memory), so do not dictate while it runs.
"""

from __future__ import annotations

import argparse
import difflib
import json
import os
import sys
import time
import wave

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from scrivo import streaming  # noqa: E402
from scrivo import transcriber  # noqa: E402
from scrivo.preferences import Preferences  # noqa: E402

SR = 16000


def read_clip(path: str) -> np.ndarray:
    with wave.open(path) as w:
        assert w.getframerate() == SR and w.getnchannels() == 1, path
        pcm = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16)
    return pcm.astype(np.float32) / 32768.0


def char_diff(a: str, b: str) -> int:
    """Characters that differ between a and b (insert + delete + replace)."""
    n = 0
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if op != "equal":
            n += max(i2 - i1, j2 - j1)
    return n


def show_diff(a: str, b: str) -> str:
    out = []
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if op != "equal":
            out.append(f"[{a[i1:i2]!r} -> {b[j1:j2]!r}]")
    return " ".join(out)


def cmd_profile(model, clips, system_prompt, args):
    print(f"{'clip':<18}{'audio':>6}{'base':>7}{'ours':>7}   mel encode prefill decode  ntok same")
    for path in clips:
        audio = read_clip(path)
        t0 = time.perf_counter()
        base = model.generate(audio, max_tokens=128000, system_prompt=system_prompt)
        base_ms = (time.perf_counter() - t0) * 1000
        base_text = base.text.strip()

        session = streaming.StreamingSession(
            model, language=None, system_prompt=system_prompt, max_tokens=128000)
        t0 = time.perf_counter()
        session.step(audio)
        ours_ms = (time.perf_counter() - t0) * 1000
        text = session.text()
        timing = session.last_timing
        same = text == base_text
        print(
            f"{os.path.basename(path):<18}{len(audio)/SR:>5.1f}s{base_ms:>7.0f}{ours_ms:>7.0f}"
            f"  {timing['mel_ms']:>4.0f}{timing['encode_ms']:>7.0f}{timing['prefill_ms']:>8.0f}"
            f"{timing['decode_ms']:>7.0f}{timing['generated']:>6d} {same}"
        )
        if not same:
            print("   diff:", show_diff(base_text, text))


def simulate(model, audio, system_prompt, interval, reuse=True):
    """Replay a clip in simulated real time. Returns a result dict."""
    total = len(audio) / SR
    session = streaming.StreamingSession(
        model, language=None, system_prompt=system_prompt, max_tokens=128000, reuse=reuse,
    )
    clock = min(streaming.FIRST_PASS_SECONDS, total)
    busy = 0.0
    wait_for_cancel = 0.0
    pass_ms = []
    while clock < total:
        avail = clock
        start = time.perf_counter()

        def released(start=start, clock=clock):
            return clock + (time.perf_counter() - start) >= total

        chunk = audio[: int(avail * SR)]
        finished = session.step(chunk, should_stop=released,
                                max_tokens=streaming.background_token_cap(avail))
        elapsed = time.perf_counter() - start
        pass_ms.append(elapsed * 1000)
        busy += elapsed
        clock += elapsed
        if not finished or clock >= total:
            # The key was released while this pass was running: the app waits
            # for the step in flight, then starts the final pass.
            wait_for_cancel = max(0.0, clock - total)
            break
        clock = max(clock, avail + interval)

    start = time.perf_counter()
    session.step(audio)
    final_s = time.perf_counter() - start
    return {
        "text": session.text(),
        "wait_ms": (wait_for_cancel + final_s) * 1000,
        "cancel_ms": wait_for_cancel * 1000,
        "final_timing": dict(session.last_timing),
        "passes": session.passes,
        "max_pass_ms": max(pass_ms) if pass_ms else 0.0,
        "busy_fraction": busy / total if total else 0.0,
    }


def cmd_stream(model, clips, system_prompt, args):
    base = {}
    if args.base and os.path.exists(args.base):
        base = json.load(open(args.base))
    for path in clips:
        if path not in base:
            audio = read_clip(path)
            t0 = time.perf_counter()
            out = model.generate(audio, max_tokens=128000, system_prompt=system_prompt)
            base[path] = {"ms": (time.perf_counter() - t0) * 1000, "text": out.text.strip()}
    if args.base:
        json.dump(base, open(args.base, "w"), ensure_ascii=False, indent=1)

    grid = [(1, args.interval)]
    if args.grid:
        grid = [(int(g.split(":")[0]), float(g.split(":")[1])) for g in args.grid.split(",")]
    for rollback, interval in grid:  # first field: 1 = caches on, 0 = caches off
        rows = []
        print(f"--- reuse={bool(rollback)} interval={interval}s")
        print(f"{'clip':<18}{'audio':>6}{'1shot':>7}{'wait':>7}{'passes':>7}{'gpu%':>6}{'chars':>6}{'diff':>5}")
        for path in clips:
            audio = read_clip(path)
            base_ms, base_text = base[path]["ms"], base[path]["text"]
            r = simulate(model, audio, system_prompt, interval, reuse=bool(rollback))
            d = char_diff(base_text, r["text"])
            print(
                f"{os.path.basename(path):<18}{len(audio)/SR:>5.1f}s{base_ms:>7.0f}{r['wait_ms']:>7.0f}"
                f"{r['passes']:>7d}{r['busy_fraction']*100:>5.0f}%{len(base_text):>6d}{d:>5d}"
            )
            if d:
                print("   diff:", show_diff(base_text, r["text"]))
            rows.append({"clip": path, "audio_s": len(audio) / SR, "oneshot_ms": base_ms,
                         "oneshot_text": base_text, **r, "diff_chars": d})
        tot_chars = sum(len(r["oneshot_text"]) for r in rows)
        tot_diff = sum(r["diff_chars"] for r in rows)
        print(f"total: {tot_diff} differing chars of {tot_chars} "
              f"({100 * tot_diff / max(1, tot_chars):.2f}%), "
              f"wait {sum(r['wait_ms'] for r in rows):.0f} ms vs one-shot {sum(r['oneshot_ms'] for r in rows):.0f} ms",
              flush=True)
        if args.json:
            with open(f"{args.json}.r{rollback}_i{interval}.json", "w") as f:
                json.dump(rows, f, ensure_ascii=False, indent=1)


def cmd_live(model, clips, system_prompt, args):
    """Real time, through the class the app uses (worker thread, snapshots, release)."""
    import shutil
    import tempfile
    import threading

    prefs = Preferences()
    print(f"{'clip':<18}{'audio':>6}{'1shot':>7}{'wait':>7}{'passes':>7}{'bg ms':>7}{'tail':>5} same")
    for path in clips:
        with wave.open(path) as w:
            sr = w.getframerate()
            pcm = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16)
        total = len(pcm) / sr

        # The path the app used until now: WAV on disk -> transcribe().
        fd, tmp = tempfile.mkstemp(suffix=".wav")
        os.close(fd)
        shutil.copy(path, tmp)
        t0 = time.perf_counter()
        old_text = transcriber.transcribe(tmp, prefs)
        old_ms = (time.perf_counter() - t0) * 1000

        started = time.monotonic()

        def snapshot():
            n = int(min(total, time.monotonic() - started) * sr)
            return (pcm[:n], float(sr)) if n else None

        live = transcriber.LiveTranscription(prefs, snapshot)
        live.start()
        time.sleep(max(0.0, total - (time.monotonic() - started)))
        t0 = time.perf_counter()
        live.release()
        text = live.finish(pcm, float(sr))
        wait_ms = (time.perf_counter() - t0) * 1000
        timing = dict(transcriber.last_timing)
        print(
            f"{os.path.basename(path):<18}{total:>5.1f}s{old_ms:>7.0f}{wait_ms:>7.0f}"
            f"{timing.get('passes', 0):>7d}{timing.get('background_ms', 0):>7.0f}"
            f"{timing.get('final_generated') or 0:>5d} {text == old_text}",
            flush=True,
        )
        if text != old_text:
            print("   diff:", show_diff(old_text, text))
        if args.verbose:
            print("   handover %.0f ms, final pass: %s" % (
                timing.get("handover_ms", 0),
                " ".join(f"{k.replace('_ms', '')}={v:.0f}" for k, v in (timing.get("final") or {}).items())))
    print("threads alive:", threading.active_count())


def main():
    p = argparse.ArgumentParser()
    p.add_argument("mode", choices=["profile", "stream", "live"])
    p.add_argument("clips", nargs="+")
    p.add_argument("--interval", type=float, default=streaming.PASS_INTERVAL_SECONDS)
    p.add_argument("--json")
    p.add_argument("--verbose", action="store_true")
    p.add_argument("--base", help="JSON cache of one-shot results")
    p.add_argument("--grid", help="reuse:interval pairs, e.g. 1:1.5,0:1.5,1:1.0")
    args = p.parse_args()

    prefs = Preferences()
    system_prompt = transcriber._build_system_prompt(prefs.custom_words.strip())
    transcriber.load(prefs)
    model = transcriber._model
    {"profile": cmd_profile, "stream": cmd_stream, "live": cmd_live}[args.mode](model, args.clips, system_prompt, args)


if __name__ == "__main__":
    main()
