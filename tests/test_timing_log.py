"""Tests for the per-dictation timing log."""
import os
import tempfile
import unittest

from scrivo import timing_log


class TestFormatLine(unittest.TestCase):
    def test_full_line(self):
        line = timing_log.format_line(
            release_to_asr_ms=120, model_wait_ms=0, asr_ms=915, paste_ms=253,
            total_ms=1290, audio_s=5.28, decode_ms=2, generate_ms=910, tokens=39,
            numbers_ms=0.3,
        )
        self.assertEqual(
            line,
            "audio=5.28s release_to_asr=120ms model_wait=0ms decode=2ms "
            "generate=910ms tokens=39 (23.3ms/tok) numbers=0.3ms paste=253ms total=1290ms",
        )

    def test_missing_stage_stats_fall_back_to_asr_total(self):
        line = timing_log.format_line(
            release_to_asr_ms=5, model_wait_ms=1, asr_ms=800, paste_ms=250, total_ms=1056,
        )
        self.assertIn("asr=800ms", line)
        self.assertNotIn("generate=", line)


    def test_live_transcription_fields_follow_the_classic_ones(self):
        line = timing_log.format_line(
            release_to_asr_ms=41, model_wait_ms=0, asr_ms=300, paste_ms=52,
            total_ms=393, audio_s=30.0, decode_ms=1, generate_ms=298, tokens=160,
            numbers_ms=0.1, passes=19, background_ms=4402.4, final_generated=7,
            mic_start_ms=84.6, mic_close_ms=118.2,
            mic_block=512, mic_overflows=0, mic_lost_ms=0.4,
        )
        self.assertTrue(line.endswith(
            "paste=52ms total=393ms passes=19 background=4402ms tail_tokens=7 "
            "mic_start=85ms mic_close=118ms mic_block=512 mic_overflows=0 mic_lost=0ms"
        ))


class TestAppend(unittest.TestCase):
    def test_appends_timestamped_lines(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "sub", "timing.log")
            timing_log.append("a=1", path)
            timing_log.append("b=2", path)
            with open(path, encoding="utf-8") as f:
                lines = f.read().splitlines()
        self.assertEqual(len(lines), 2)
        self.assertTrue(lines[0].endswith(" a=1"))
        self.assertTrue(lines[1].endswith(" b=2"))

    def test_stops_growing_past_the_cap(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "timing.log")
            with open(path, "w") as f:
                f.write("x" * (timing_log.MAX_LOG_BYTES + 1))
            timing_log.append("late=1", path)
            self.assertEqual(os.path.getsize(path), timing_log.MAX_LOG_BYTES + 1)

    def test_io_errors_are_swallowed(self):
        timing_log.append("a=1", "/dev/null/not-a-dir/timing.log")


if __name__ == "__main__":
    unittest.main()
