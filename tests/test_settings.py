"""Tests for settings sound customization behavior."""

import unittest
from unittest.mock import MagicMock, patch

from scrivo.settings import SettingsWindowController


class TestCustomSoundPanelResult(unittest.TestCase):
    def setUp(self):
        self.controller = SettingsWindowController.alloc().init()
        self.controller._prefs = MagicMock()
        self.controller._prefs.start_volume = 0.4
        self.controller._prefs.stop_volume = 0.6
        self.controller._populate_sounds = MagicMock()

    @patch("scrivo.settings.sounds.play")
    def test_handle_custom_sound_panel_result_saves_start_sound(self, mock_play):
        panel = MagicMock()
        panel.URL.return_value.path.return_value = "/Users/foo/start.wav"

        self.controller._handle_custom_sound_panel_result(1, panel, True)

        self.assertEqual(self.controller._prefs.sound_start, "/Users/foo/start.wav")
        mock_play.assert_called_once_with("/Users/foo/start.wav", 0.4)
        self.controller._populate_sounds.assert_called_once()

    @patch("scrivo.settings.sounds.play")
    def test_handle_custom_sound_panel_result_cancel_keeps_existing_value(self, mock_play):
        self.controller._prefs.sound_stop = "Purr"
        panel = MagicMock()

        self.controller._handle_custom_sound_panel_result(0, panel, False)

        self.assertEqual(self.controller._prefs.sound_stop, "Purr")
        mock_play.assert_not_called()
        self.controller._populate_sounds.assert_called_once()


class TestOpenCustomSoundPanel(unittest.TestCase):
    def setUp(self):
        self.controller = SettingsWindowController.alloc().init()
        self.controller._window = MagicMock()
        self.controller._handle_custom_sound_panel_result = MagicMock()

    @patch("scrivo.settings.NSOpenPanel")
    @patch("scrivo.settings.NSApp")
    def test_open_custom_sound_panel_uses_sheet_for_window(self, mock_app, mock_open_panel):
        panel = MagicMock()
        mock_open_panel.openPanel.return_value = panel

        self.controller._open_custom_sound_panel(True)

        mock_app.activateIgnoringOtherApps_.assert_called_once_with(True)
        self.controller._window.makeKeyAndOrderFront_.assert_called_once_with(None)
        panel.setAllowedFileTypes_.assert_called_once_with(["aiff", "wav", "mp3", "m4a", "caf"])
        panel.beginSheetModalForWindow_completionHandler_.assert_called_once()

        args = panel.beginSheetModalForWindow_completionHandler_.call_args[0]
        self.assertIs(args[0], self.controller._window)
        args[1](1)
        self.controller._handle_custom_sound_panel_result.assert_called_once_with(1, panel, True)


class TestSoundPopupActions(unittest.TestCase):
    def setUp(self):
        self.controller = SettingsWindowController.alloc().init()
        self.controller._prefs = MagicMock()
        self.controller._prefs.start_volume = 0.4
        self.controller._prefs.stop_volume = 0.6

    def test_start_sound_changed_schedules_custom_panel_after_menu_closes(self):
        sender = MagicMock()
        sender.titleOfSelectedItem.return_value = "Custom..."

        with patch("scrivo.settings.t", return_value="Custom..."), patch.object(
            self.controller, "performSelector_withObject_afterDelay_"
        ) as mock_schedule:
            self.controller.startSoundChanged_(sender)

        mock_schedule.assert_called_once_with("openStartCustomSoundPanel:", None, 0.0)

    def test_stop_sound_changed_schedules_custom_panel_after_menu_closes(self):
        sender = MagicMock()
        sender.titleOfSelectedItem.return_value = "Custom..."

        with patch("scrivo.settings.t", return_value="Custom..."), patch.object(
            self.controller, "performSelector_withObject_afterDelay_"
        ) as mock_schedule:
            self.controller.stopSoundChanged_(sender)

        mock_schedule.assert_called_once_with("openStopCustomSoundPanel:", None, 0.0)


class TestMicrophoneRefresh(unittest.TestCase):
    def test_scan_is_deferred_coalesced_and_ignored_after_close(self):
        controller = SettingsWindowController.alloc().init()
        controller._mic_request = None
        controller._custom_words_field = None
        controller._permission_timer = None
        controller._mic_popup = MagicMock()
        with (patch("scrivo.settings.threading.Thread") as worker,
              patch("scrivo.settings.list_input_devices", return_value=[]) as scan,
              patch("scrivo.settings.get_default_input_device", return_value=None),
              patch("scrivo.settings.NSOperationQueue") as queue):
            controller._populate_mics()
            controller._populate_mics()
            worker.assert_called_once()
            scan.assert_not_called()
            worker.call_args.kwargs["target"]()
            scan.assert_called_once()
            controller.windowWillClose_(None)
            queue.mainQueue().addOperationWithBlock_.call_args.args[0]()
            controller._mic_popup.removeAllItems.assert_not_called()


class TestCustomWordsHelpers(unittest.TestCase):
    def test_round_trip(self):
        from scrivo.settings import join_words, split_words

        for text in ("하늘, 물리학과, iOS, MacOS", "", "MLX"):
            self.assertEqual(join_words(split_words(text)), text)
        self.assertEqual(split_words(" a,, b ,c "), ["a", "b", "c"])
        self.assertEqual(join_words(["a", " ", "b"]), "a, b")

    def test_model_display_name(self):
        from scrivo.settings import model_display_name

        self.assertEqual(model_display_name("mlx-community/Qwen3-ASR-1.7B-8bit"), "Qwen3-ASR 1.7B")
        self.assertEqual(model_display_name("some/model"), "model")


if __name__ == "__main__":
    unittest.main()
