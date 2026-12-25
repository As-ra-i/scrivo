"""Tests for the recording overlay's background selection (physical glass vs HUD)."""

import unittest
from unittest.mock import patch

from AppKit import NSApplication

from scrivo import overlay
from scrivo.overlay import OverlayController
from scrivo.permissions import label as overlay_label

ISSUES = ("mic_off", "mic_busy", "no_signal", "no_sound", "quiet", "no_speech", "start_error")


def glass_layer_contents(layer):
    return layer.contents()


class TestOverlayBackground(unittest.TestCase):
    def test_focus_hint_with_and_without_live_text(self):
        oc = OverlayController.alloc().init()
        card = oc._caption
        card.text = "previous"
        card.show(oc._panel, "", needs_focus=True)
        self.assertFalse(card.focus_hint.isHidden())
        self.assertTrue(card.body.isHidden())
        self.assertTrue(card.panel.ignoresMouseEvents())
        card.show(oc._panel, "오늘 회의", needs_focus=True)
        self.assertGreater(card.body.frame().origin.y,
                           card.focus_hint.frame().origin.y + card.focus_hint.frame().size.height)
        card.show(oc._panel, "오늘 회의")
        self.assertTrue(card.focus_hint.isHidden())
        self.assertEqual(card.text, "오늘 회의")
        card.hide()

    def test_compact_wave_responds_to_level_and_reduced_motion(self):
        oc = OverlayController.alloc().init()
        self.assertEqual(oc._panel.frame().size, (132, 40))
        self.assertTrue(oc._panel.ignoresMouseEvents())
        self.assertGreater(oc._level_bars[0].frame().origin.x,
                           oc._timer_label.frame().origin.x + oc._timer_label.frame().size.width)
        for reduced in (True, False):
            idle = [overlay.wave_height(i, 0, t, reduced) for t in range(10) for i in range(11)]
            speech = [overlay.wave_height(i, 1, t, reduced) for t in range(10) for i in range(11)]
            self.assertLess(max(idle), 5.5)
            self.assertGreater(max(speech), 17)
            self.assertLess(max(speech), 24)
            self.assertEqual(max(idle) == min(idle), reduced)

    def test_messages_fit_and_recording_returns_to_size(self):
        from scrivo.locales import SUPPORTED_LANGUAGES, get_locale, set_locale, t
        oc = OverlayController.alloc().init()
        self.addCleanup(set_locale, get_locale())
        messages = []
        for code, _name in SUPPORTED_LANGUAGES:
            set_locale(code)
            messages += [t("overlay.transcribing"), *map(overlay_label, ISSUES)]
        for message in messages:
            oc._status_label.setStringValue_(message)
            oc._spinner.setHidden_(True)
            oc._center_status_group()
            pill, text = oc._panel.frame().size.width, oc._status_label.frame()
            self.assertGreaterEqual(text.size.width, oc._status_label.intrinsicContentSize().width, message)
            self.assertGreaterEqual(text.origin.x, 17, message)
            self.assertLessEqual(text.origin.x + text.size.width, pill - 13, message)
            if oc._glass is not None:
                self.assertEqual(oc._glass.width, pill)
        oc._status_label.setStringValue_("x" * 400)
        oc._center_status_group()
        self.assertEqual(oc._panel.frame().size.width, overlay.MAX_W)
        oc._set_width(overlay.W)
        self.assertEqual(oc._panel.frame().size, (132, 40))

    def test_caption_expands_up_without_moving_pill(self):
        oc = OverlayController.alloc().init()
        card = oc._caption
        card.text = "previous"
        pill = oc._panel.frame()
        card.show(oc._panel, "내일 오전에 다시 확인할게요")
        short = card.panel.frame()
        self.assertEqual(short.size.width, 202)
        draft = "목요일 회의 자료는 오늘 오후에 공유하고 내일 오전에 다시 확인할게요"
        card.show(oc._panel, draft)
        lines = card.body.stringValue().splitlines()
        self.assertEqual(len(lines), 2)
        self.assertEqual(" ".join(lines), draft)
        self.assertEqual(card.text, draft)
        card.show(oc._panel, "다음 회의는 목요일 오전 열 시입니다. " * 8)
        long = card.panel.frame()
        self.assertGreater(long.size.height, short.size.height)
        self.assertEqual(long.origin.y, short.origin.y)
        self.assertEqual(long.origin.y, pill.origin.y + pill.size.height + 9)
        self.assertEqual(pill, oc._panel.frame())

    def test_live_caption_and_held_card_without_ordering_windows(self):
        oc = OverlayController.alloc().init()
        card = oc._caption
        card.text = "previous"
        text = "오늘 회의 내용입니다. " * 80 + "다시 확인할게요 🎧"
        card.show(oc._panel, text)
        self.assertTrue(card.panel.ignoresMouseEvents())
        self.assertLessEqual(card.body.frame().size.height, 43)
        self.assertTrue(card.body.stringValue().endswith("확인할게요 🎧"))
        card.show(oc._panel, text, held=True)
        self.assertFalse(card.panel.ignoresMouseEvents())
        with patch("scrivo.caption.copy_text") as copy:
            oc.copyHeld_(None)
            copy.assert_called_once_with(text)
        self.assertEqual(card.text, "")

    @classmethod
    def setUpClass(cls):
        NSApplication.sharedApplication()

    @patch.object(overlay, "physical_glass_available", return_value=False)
    def test_native_clear_glass_fallback(self, _available):
        if overlay._lookup("NSGlassEffectView") is None:
            self.skipTest("Native glass unavailable")
        oc = OverlayController.alloc().init()
        glass = oc._native_glass
        self.assertEqual(glass.style(), 1)
        self.assertIsNone(glass.tintColor())
        self.assertIsNone(oc._glass)
        self.assertEqual(glass.cornerRadius(), overlay.H / 2)
        self.assertEqual(glass.contentView(), oc._content)
        self.assertIsNotNone(oc._timer_label.shadow())
        self.assertIsNotNone(oc._level_bars[0].shadow())

    def test_uses_physical_glass_when_available(self):
        if not overlay.physical_glass_available():
            self.skipTest("CABackdropLayer/numpy unavailable")
        oc = OverlayController.alloc().init()
        self.assertTrue(oc._uses_glass)
        root = oc._panel.contentView().layer()
        names = [layer.className() for layer in root.sublayers()]
        self.assertEqual(names[:3], ["CABackdropLayer", "CALayer", "CALayer"])
        self.assertIsNotNone(glass_layer_contents(oc._glass.tint))
        glass = oc._glass
        self.assertTrue(glass.backdrop.windowServerAware())
        if hasattr(oc._panel, "_shouldAutoFlattenLayerTree"):
            self.assertFalse(oc._panel._shouldAutoFlattenLayerTree())
        self.assertEqual(glass.backdrop.valueForKey_("scale"), 1.0)
        f = glass.backdrop.filters()[1]
        self.assertEqual(str(f.type()), "displacementMap")
        self.assertEqual(f.valueForKey_("inputOffset"), 0.5)
        self.assertIsNotNone(f.valueForKey_("inputMaskImage"))
        self.assertGreater(f.valueForKey_("inputAmount"), 0)
        self.assertIsNotNone(glass.rim.contents())
        # widgets sit above the glass, at full opacity, with a legibility shadow
        self.assertEqual([v.className() for v in oc._panel.contentView().subviews()], ["NSView"])
        self.assertIsNotNone(oc._timer_label.shadow())
        self.assertTrue(oc._panel.hasShadow())
        blur = glass.backdrop.filters()[0]
        self.assertEqual(str(blur.type()), "gaussianBlur")
        self.assertEqual(blur.valueForKey_("inputRadius"), 1.2)
        self.assertEqual(len(oc._level_bars), 11)
        for appearance, dark in [("NSAppearanceNameAqua", True), ("NSAppearanceNameDarkAqua", False)]:
            oc._panel.setAppearance_(overlay.NSAppearance.appearanceNamed_(appearance))
            oc._sync_ink()
            self.assertEqual(oc._dark_ink, dark)

    def test_backdrop_without_cross_window_sampling_uses_fallback(self):
        lookup = overlay._lookup
        with patch.object(overlay, "_lookup",
                          side_effect=lambda name: object if name == "CABackdropLayer" else lookup(name)):
            self.assertFalse(overlay.physical_glass_available())

    def test_maps_follow_backing_scale(self):
        if not overlay.physical_glass_available():
            self.skipTest("CABackdropLayer/numpy unavailable")
        oc = OverlayController.alloc().init()
        f = oc._glass.filter
        amount_1x = f.valueForKey_("inputAmount")
        oc._glass.apply_scale(2.0)
        self.assertEqual(oc._glass.backdrop.contentsScale(), 2.0)
        # inputAmount is in points, so the 2x map encodes the same point displacement
        self.assertAlmostEqual(f.valueForKey_("inputAmount"), amount_1x, delta=0.2)

    def test_falls_back_to_hud_material_without_glass(self):
        with patch.object(overlay, "_lookup", return_value=None):
            oc = OverlayController.alloc().init()
        self.assertFalse(oc._uses_glass)
        names = [v.className() for v in oc._panel.contentView().subviews()]
        self.assertEqual(names, ["NSVisualEffectView", "NSView"])
        self.assertIsNone(oc._timer_label.shadow())


if __name__ == "__main__":
    unittest.main()
