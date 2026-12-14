"""Tests for the verify-and-continue decode in scrivo.streaming."""

import random
import unittest

from scrivo import streaming
from scrivo.streaming import EOS_TOKEN_IDS, speculative_decode

EOS = EOS_TOKEN_IDS[0]


class ScriptedLM:
    """A greedy LM that 'reads' a fixed transcript.

    After a token that occurs in the transcript it predicts the token that
    follows it there (tokens are unique), so text that drifted from the
    transcript finds its way back, as a speech model does once it hears the
    next word. After an unknown token it restarts from the position reached.
    """

    def __init__(self, truth):
        self.truth = list(truth)
        self.index = {tok: i for i, tok in enumerate(self.truth)}
        self.consumed = []
        self.fed = 0          # tokens pushed through the model, one at a time or batched
        self.feed_calls = 0

    def _next(self, prefix):
        if not prefix:
            i = 0
        elif prefix[-1] in self.index:
            i = self.index[prefix[-1]] + 1
        else:
            i = min(len(prefix), len(self.truth))
        return self.truth[i] if i < len(self.truth) else EOS

    def first(self):
        return self._next([])

    def feed(self, tokens):
        self.feed_calls += 1
        out = []
        for tok in tokens:
            self.consumed.append(tok)
            self.fed += 1
            out.append(self._next(self.consumed))
        return out

    def rewind(self, n):
        if n:
            del self.consumed[-n:]


def greedy(truth):
    lm = ScriptedLM(truth)
    out, tok = [], lm.first()
    while tok != EOS:
        out.append(tok)
        tok = lm.feed([tok])[0]
    return out


def run(truth, guess, **kwargs):
    lm = ScriptedLM(truth)
    stats = {}
    tokens, finished, leftover = speculative_decode(
        lm, lm.first(), guess, max_tokens=10_000, stats=stats, **kwargs
    )
    return tokens, finished, leftover, lm, stats


class TestSpeculativeDecode(unittest.TestCase):
    def setUp(self):
        self.truth = list(range(100, 160))

    def test_no_guess_is_plain_greedy(self):
        tokens, finished, leftover, _, stats = run(self.truth, [])
        self.assertEqual(tokens, self.truth)
        self.assertTrue(finished)
        self.assertEqual(leftover, [])
        self.assertEqual(stats["generated"], len(self.truth))

    def test_correct_guess_is_verified_in_one_batch(self):
        tokens, finished, _, lm, stats = run(self.truth, self.truth[:50])
        self.assertEqual(tokens, self.truth)
        self.assertTrue(finished)
        self.assertEqual(stats["verified"], 50)
        self.assertEqual(stats["generated"], 10)
        # one batch for the guess, then one call per new token
        self.assertEqual(lm.feed_calls, 1 + 10)

    def test_precomputed_predictions_skip_the_first_batch(self):
        guess = self.truth[:50]
        lm = ScriptedLM(self.truth)
        first = lm.first()
        preds = lm.feed(guess)
        calls_before = lm.feed_calls
        tokens, finished, _ = speculative_decode(
            lm, first, guess, guess_preds=preds, max_tokens=10_000
        )
        self.assertEqual(tokens, self.truth)
        self.assertTrue(finished)
        self.assertEqual(lm.feed_calls - calls_before, 10)

    def test_wrong_token_is_replaced_and_the_rest_of_the_guess_survives(self):
        guess = list(self.truth)
        guess[20] = 999
        tokens, _, _, _, stats = run(self.truth, guess)
        self.assertEqual(tokens, self.truth)
        self.assertLessEqual(stats["generated"], 3)
        self.assertGreaterEqual(stats["verified"], len(self.truth) - 3)

    def test_extra_token_in_guess_is_dropped(self):
        guess = self.truth[:20] + [999] + self.truth[20:]
        tokens, _, _, _, stats = run(self.truth, guess)
        self.assertEqual(tokens, self.truth)
        self.assertEqual(stats["generated"], 0)

    def test_token_missing_from_guess_is_inserted(self):
        guess = self.truth[:20] + self.truth[21:]
        tokens, _, _, _, stats = run(self.truth, guess)
        self.assertEqual(tokens, self.truth)
        self.assertLessEqual(stats["generated"], 2)

    def test_guess_running_past_the_end_is_cut(self):
        tokens, finished, _, _, _ = run(self.truth, self.truth + [999, 998])
        self.assertEqual(tokens, self.truth)
        self.assertTrue(finished)

    def test_garbage_guess_still_gives_greedy_output(self):
        tokens, _, _, _, _ = run(self.truth, [7, 8, 9] * 30)
        self.assertEqual(tokens, self.truth)

    def test_any_perturbed_guess_gives_exactly_the_greedy_output(self):
        rng = random.Random(1234)
        for _ in range(300):
            truth = rng.sample(range(1000, 5000), rng.randint(1, 80))
            guess = list(truth[: rng.randint(0, len(truth))])
            for _ in range(rng.randint(0, 5)):
                if not guess:
                    break
                i = rng.randrange(len(guess))
                op = rng.choice("sid")
                if op == "s":
                    guess[i] = rng.randint(1, 900)
                elif op == "i":
                    guess.insert(i, rng.randint(1, 900))
                else:
                    del guess[i]
            tokens, finished, leftover, _, _ = run(truth, guess)
            self.assertEqual(tokens, greedy(truth))
            self.assertTrue(finished)
            self.assertEqual(leftover, [])

    def test_max_tokens_caps_the_output(self):
        lm = ScriptedLM(self.truth)
        tokens, finished, _ = speculative_decode(lm, lm.first(), [], max_tokens=7)
        self.assertEqual(tokens, self.truth[:7])
        self.assertTrue(finished)

    def test_stop_during_generation_keeps_what_was_decoded(self):
        calls = {"n": 0}

        def stop():
            calls["n"] += 1
            return calls["n"] > 5

        tokens, finished, leftover, _, _ = run(self.truth, self.truth[:10], should_stop=stop)
        self.assertFalse(finished)
        self.assertEqual(tokens, self.truth[: len(tokens)])
        self.assertGreaterEqual(len(tokens), 10)
        self.assertEqual(leftover, [])

    def test_stop_before_a_recheck_hands_back_the_unchecked_guess(self):
        # Mismatch at 5, lines up again a few tokens later; stop right when
        # the rest of the guess is about to be re-verified.
        guess = list(self.truth[:40])
        guess[5] = 999
        state = {"armed": False}
        lm = ScriptedLM(self.truth)
        original_feed = lm.feed

        def feed(tokens):
            out = original_feed(tokens)
            if len(tokens) == 1:
                state["armed"] = True
            return out

        lm.feed = feed
        tokens, finished, leftover = speculative_decode(
            lm, lm.first(), guess, max_tokens=10_000,
            should_stop=lambda: state["armed"] and len(lm.consumed) >= 8,
        )
        self.assertFalse(finished)
        self.assertEqual(tokens, self.truth[: len(tokens)])
        # Whatever is handed back continues the transcript where `tokens` ends.
        self.assertEqual(leftover, self.truth[len(tokens) : len(tokens) + len(leftover)])


class TestHelpers(unittest.TestCase):
    def test_split_language_strips_auto_detect_header(self):
        self.assertEqual(streaming.split_language("language Korean<asr_text>안녕"), "안녕")
        self.assertEqual(streaming.split_language("안녕"), "안녕")

    def test_background_cap_grows_with_audio(self):
        self.assertGreater(streaming.background_token_cap(60), streaming.background_token_cap(5))
        self.assertGreaterEqual(streaming.background_token_cap(1), 32)

    def test_final_cap_never_exceeds_the_configured_limit(self):
        self.assertEqual(streaming.final_token_cap(60, 100), 100)
        self.assertEqual(streaming.final_token_cap(10, 128000), 264)
        # Real speech (about 5 tokens per second) stays far below it.
        self.assertGreater(streaming.final_token_cap(60, 128000), 60 * 5 * 3)


if __name__ == "__main__":
    unittest.main()
