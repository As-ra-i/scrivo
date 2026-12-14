"""Tests for clipboard helper functions."""

import unittest
from unittest.mock import patch

from Quartz import kCGEventFlagMaskCommand

from scrivo import clipboard


class TestClipboardHelpers(unittest.TestCase):
    @patch("scrivo.clipboard._post_keypress")
    def test_simulate_cmd_v_uses_command_modifier(self, mock_post_keypress):
        clipboard._simulate_cmd_v()

        mock_post_keypress.assert_called_once_with(
            clipboard.kVK_ANSI_V, kCGEventFlagMaskCommand
        )

    @patch("scrivo.clipboard._simulate_delete_backward")
    def test_delete_selection_sends_one_delete(self, mock_delete):
        clipboard.delete_selection()
        mock_delete.assert_called_once_with(1)


class TestPasteAndRestore(unittest.TestCase):
    def test_guard_stops_paste_and_restores_clipboard(self):
        with (patch("scrivo.clipboard.backup", return_value=["old"]),
              patch("scrivo.clipboard._set_text"),
              patch("scrivo.clipboard._simulate_cmd_v") as paste,
              patch("scrivo.clipboard.restore") as restore):
            self.assertFalse(clipboard.paste_and_restore("new", guard=lambda: False))
            paste.assert_not_called()
            restore.assert_called_once_with(["old"])

    def test_after_paste_runs_between_the_keystroke_and_the_restore(self):
        order = []
        with (
            patch("scrivo.clipboard.backup", return_value=["old"]),
            patch("scrivo.clipboard._set_text", side_effect=lambda t: order.append("set")),
            patch("scrivo.clipboard._simulate_cmd_v", side_effect=lambda: order.append("cmd_v")),
            patch("scrivo.clipboard.restore", side_effect=lambda s: order.append("restore")),
            patch("scrivo.clipboard.time.sleep"),
        ):
            clipboard.paste_and_restore("hello", after_paste=lambda: order.append("after"))
        self.assertEqual(order, ["set", "cmd_v", "after", "restore"])

    def test_a_failing_after_paste_still_restores_the_clipboard(self):
        def boom():
            raise RuntimeError("ui gone")

        with (
            patch("scrivo.clipboard.backup", return_value=["old"]),
            patch("scrivo.clipboard._set_text"),
            patch("scrivo.clipboard._simulate_cmd_v"),
            patch("scrivo.clipboard.restore") as restore,
            patch("scrivo.clipboard.time.sleep"),
        ):
            clipboard.paste_and_restore("hello", after_paste=boom)
        restore.assert_called_once_with(["old"])



class _FakeBoard:
    def __init__(self):
        self.count = 0

    def changeCount(self):
        return self.count


class TestUserCopyIsKept(unittest.TestCase):
    def _run(self, bump_at):
        board = _FakeBoard()

        def set_text(_):
            board.count += 1

        def sleep(_):
            if bump_at == "sleep":
                board.count += 1

        def cmd_v():
            if bump_at == "after_paste":
                board.count += 1

        fake_cls = type("NSPB", (), {"generalPasteboard": staticmethod(lambda: board)})
        with (patch("scrivo.clipboard.NSPasteboard", fake_cls),
              patch("scrivo.clipboard.backup", return_value=["old"]),
              patch("scrivo.clipboard._set_text", side_effect=set_text),
              patch("scrivo.clipboard._simulate_cmd_v", side_effect=cmd_v) as paste,
              patch("scrivo.clipboard.time.sleep", side_effect=sleep),
              patch("scrivo.clipboard.restore") as restore):
            result = clipboard.paste_and_restore("new")
        return result, paste, restore

    def test_copy_after_paste_is_not_overwritten(self):
        result, paste, restore = self._run("after_paste")
        self.assertTrue(result)
        restore.assert_not_called()

    def test_copy_before_keystroke_cancels_paste(self):
        result, paste, restore = self._run("sleep")
        self.assertFalse(result)
        paste.assert_not_called()
        restore.assert_not_called()

    def test_untouched_clipboard_is_restored(self):
        result, paste, restore = self._run(None)
        self.assertTrue(result)
        restore.assert_called_once_with(["old"])


if __name__ == "__main__":
    unittest.main()
