"""Tests for scrivo.memory (live footprint readings)."""

import unittest


class TestFormatBytes(unittest.TestCase):
    def test_units(self):
        from scrivo.memory import format_bytes

        self.assertEqual(format_bytes(0), "0 B")
        self.assertEqual(format_bytes(-5), "0 B")
        self.assertEqual(format_bytes(900), "900 B")
        self.assertEqual(format_bytes(2048), "2 KB")
        self.assertEqual(format_bytes(512 * 1024 ** 2), "512 MB")
        self.assertEqual(format_bytes(int(2.5 * 1024 ** 3)), "2.5 GB")


class TestProcessFootprint(unittest.TestCase):
    def test_positive_and_tracks_allocation(self):
        from scrivo.memory import process_footprint_bytes

        before = process_footprint_bytes()
        self.assertGreater(before, 0)
        # Touch every page so the allocation actually becomes resident.
        block = bytearray(64 * 1024 ** 2)
        for i in range(0, len(block), 4096):
            block[i] = 1
        after = process_footprint_bytes()
        self.assertGreaterEqual(after - before, 48 * 1024 ** 2)
        del block


class TestModelMemory(unittest.TestCase):
    def test_returns_non_negative_int(self):
        from scrivo.memory import model_memory_bytes

        value = model_memory_bytes()
        self.assertIsInstance(value, int)
        self.assertGreaterEqual(value, 0)


if __name__ == "__main__":
    unittest.main()
