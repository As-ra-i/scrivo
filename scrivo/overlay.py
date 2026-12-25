"""Floating overlay panel for recording/transcribing state."""

import math
import os
import time

import objc
import AppKit
from scrivo.caption import Caption
from scrivo.glass import W_PT as W, H_PT as H, BLUR_PT, clear_capsule
from scrivo.locales import t
from scrivo.mic_probe import no_input_yet
from scrivo.permissions import label
from AppKit import (
    NSObject,
    NSMakeRect,
    NSPanel,
    NSColor,
    NSView,
    NSTextField,
    NSFont,
    NSScreen,
    NSTimer,
    NSVisualEffectView,
    NSVisualEffectMaterialHUDWindow,
    NSVisualEffectBlendingModeBehindWindow,
    NSWindowStyleMaskBorderless,
    NSWindowStyleMaskNonactivatingPanel,
    NSFloatingWindowLevel,
    NSBackingStoreBuffered,
    NSProgressIndicator,
    NSProgressIndicatorSpinningStyle,
    NSAppearance,
    NSWorkspace,
    NSEvent,
    NSShadow,
    NSBitmapImageRep,
)
from Quartz import (
    CALayer,
    CAShapeLayer,
    CATransaction,
    CGPathCreateWithRoundedRect,
    CGWindowListCopyWindowInfo,
    kCGWindowListOptionOnScreenOnly,
    kCGWindowListExcludeDesktopElements,
    kCGNullWindowID,
)

# Panel dimensions
CY = H / 2  # vertical center
CORNER_RADIUS = H / 2  # capsule
STATUS_PAD = 18  # beside a message; the pill grows from W up to MAX_W to fit
MAX_W = 420

BAR_COUNT = 11
BAR_WIDTH = 2.44
BAR_SPACING = 5.25
FRAME_RATE = 30


def waveform_level(rms):
    """Keep normal speech dynamics but make quiet inputs visible."""
    if rms <= 0.0001:
        return 0.0
    return min(1.0, math.sqrt((rms - 0.0001) / 0.027))


def wave_height(index, level, elapsed, reduced):
    """Centre-weighted motion driven by the smoothed microphone level."""
    envelope = 0.29 + 0.71 * math.sin(math.pi * index / (BAR_COUNT - 1)) ** 0.75
    if reduced:
        return BAR_WIDTH + 17 * envelope * level
    idle = 1.5 + 1.4 * math.sin(index * 0.66 - elapsed * 3)
    voice = 0.56 + 0.25 * math.sin(index * 1.71 - elapsed * 9)
    voice += 0.19 * math.cos(index * 2.91 - elapsed * 5)
    return BAR_WIDTH + envelope * ((1 - level) * idle + level * 20.5 * voice)

# Transcribing layout: [spinner 16] 8 [label ~100]
TRANS_W = 16 + 8 + 100  # 124
TRANS_X0 = (W - TRANS_W) / 2


def _lookup(name):
    try:
        return objc.lookUpClass(name)
    except objc.nosuchclass_error:
        return None


def _cgimage_from_rgba(arr):
    """uint8 HxWx4 (row 0 = top, premultiplied) -> CGImage."""
    h, w = arr.shape[:2]
    rep = NSBitmapImageRep.alloc().initWithBitmapDataPlanes_pixelsWide_pixelsHigh_bitsPerSample_samplesPerPixel_hasAlpha_isPlanar_colorSpaceName_bytesPerRow_bitsPerPixel_(
        None, w, h, 8, 4, True, False, "NSDeviceRGBColorSpace", w * 4, 32)
    rep.bitmapData()[:h * w * 4] = arr.tobytes()
    return rep.CGImage()


class PhysicalGlass:
    """Clear capsule with a live backdrop (see scrivo/glass.py).

    A private CABackdropLayer samples whatever is behind the panel at full
    resolution; the window server's `displacementMap` filter moves each
    pixel inward along the rounded edge. A light blur softens
    background details beneath the tint and illuminated rim. Maps are built with
    numpy for the screen's backing scale and cached per scale.
    """

    def __init__(self, host_layer, width, height, radius):
        self.width, self.height, self.radius = width, height, radius
        self._maps = {}
        Backdrop = _lookup("CABackdropLayer")
        CAFilter = _lookup("CAFilter")
        self.backdrop = Backdrop.layer()
        # The pixels under this floating panel belong to other windows.
        # Let WindowServer re-sample them even when our own layers are still.
        self.backdrop.setWindowServerAware_(True)
        self.backdrop.setFrame_(NSMakeRect(0, 0, width, height))
        self.backdrop.setValue_forKey_(1.0, "scale")  # sample at full resolution
        self.mask = CAShapeLayer.layer()
        self.backdrop.setMask_(self.mask)
        self.filter = CAFilter.filterWithType_("displacementMap")
        self.filter.setValue_forKey_(0.5, "inputOffset")
        self.blur = CAFilter.filterWithType_("gaussianBlur")
        self.blur.setValue_forKey_(BLUR_PT, "inputRadius")
        self.blur.setValue_forKey_(True, "inputNormalizeEdges")
        self.tint = CALayer.layer()
        self.rim = CALayer.layer()
        host_layer.addSublayer_(self.backdrop)
        host_layer.addSublayer_(self.tint)
        host_layer.addSublayer_(self.rim)
        self.scale = 1.0
        self.resize(width)

    def resize(self, width):
        self.width = width
        frame = NSMakeRect(0, 0, width, self.height)
        CATransaction.begin()
        CATransaction.setDisableActions_(True)  # no stretching between sizes
        for layer in (self.backdrop, self.tint, self.rim):
            layer.setFrame_(frame)
        self.mask.setPath_(CGPathCreateWithRoundedRect(
            ((0.0, 0.0), (width, self.height)), self.radius, self.radius, None))
        self.apply_scale(self.scale)
        CATransaction.commit()

    def apply_scale(self, scale):
        """(Re)build the displacement/rim maps for a backing scale factor."""
        scale = float(scale)
        key = (self.width, scale)
        if key not in self._maps:
            (disp_rgba, amount_px), tint, rim = clear_capsule(scale, self.width)
            self._maps[key] = (
                _cgimage_from_rgba(disp_rgba),
                amount_px / scale,  # inputAmount is in layer units (points)
                _cgimage_from_rgba(tint),
                _cgimage_from_rgba(rim),
            )
        disp_img, amount_pt, tint_img, rim_img = self._maps[key]
        self.filter.setValue_forKey_(disp_img, "inputMaskImage")
        self.filter.setValue_forKey_(amount_pt, "inputAmount")
        self.backdrop.setFilters_([self.blur, self.filter])
        self.backdrop.setContentsScale_(scale)
        self.tint.setContents_(tint_img)
        self.tint.setContentsScale_(scale)
        self.rim.setContents_(rim_img)
        self.rim.setContentsScale_(scale)
        self.scale = scale


def physical_glass_available():
    backdrop = _lookup("CABackdropLayer")
    if not hasattr(backdrop, "setWindowServerAware_") or _lookup("CAFilter") is None:
        return False
    try:
        import numpy  # noqa: F401
    except ImportError:
        return False
    return True

class OverlayController(NSObject):
    def init(self):
        self = objc.super(OverlayController, self).init()
        if self is None:
            return None
        self._panel = None
        self._timer_label = None
        self._level_bars = []
        self._status_label = None
        self._spinner = None
        self._content = None
        self._glass = None
        self._native_glass = None
        self._effect = None
        self._width = W
        self._uses_glass = False
        self._text_color = NSColor.whiteColor()
        self._error_color = NSColor.colorWithRed_green_blue_alpha_(1.0, 0.4, 0.4, 1.0)
        self._record_start_time = 0
        self._update_timer = None
        self._current_level = 0.0
        self._smoothed_level = 0.0
        self.input_meter = None
        self._input_hint = None
        self._reduced_motion = False
        self._tick_count = 0
        self._reposition_timer = None
        self._dark_ink = None
        self._setup_panel()
        self._sync_ink()
        self._caption = Caption(self)
        self._suggestion = None
        self._suggestion_timer = None
        self.on_suggestion = None
        self.on_hold_closed = None
        self._error_timer = None
        return self

    def _setup_panel(self):
        frame = NSMakeRect(0, 0, W, H)

        self._panel = NSPanel.alloc().initWithContentRect_styleMask_backing_defer_(
            frame,
            NSWindowStyleMaskBorderless | NSWindowStyleMaskNonactivatingPanel,
            NSBackingStoreBuffered,
            False,
        )
        self._panel.setLevel_(NSFloatingWindowLevel)
        self._panel.setOpaque_(False)
        self._panel.setBackgroundColor_(NSColor.clearColor())
        self._panel.setHasShadow_(True)
        self._panel.setIgnoresMouseEvents_(True)
        self._panel.setCollectionBehavior_(
            (1 << 1)  # NSWindowCollectionBehaviorMoveToActiveSpace
            | (1 << 8)  # NSWindowCollectionBehaviorFullScreenAuxiliary
        )

        # Use our transparent backdrop first: native clear glass can appear
        # opaque white in a floating, nonactivating panel.
        # All widgets live in self._content, layered above the background.
        self._content = NSView.alloc().initWithFrame_(frame)
        self._content.setWantsLayer_(True)
        native = _lookup("NSGlassEffectView")
        if physical_glass_available():
            self._uses_glass = True
            # Keep the backdrop live during pauses and static status messages.
            if hasattr(self._panel, "_setShouldAutoFlattenLayerTree_"):
                self._panel._setShouldAutoFlattenLayerTree_(False)
            root = self._panel.contentView()
            root.setWantsLayer_(True)
            self._glass = PhysicalGlass(root.layer(), W, H, CORNER_RADIUS)
            root.addSubview_(self._content)
        elif native is not None:
            self._uses_glass = True
            effect = native.alloc().initWithFrame_(frame)
            effect.setStyle_(AppKit.NSGlassEffectViewStyleClear)
            effect.setCornerRadius_(CORNER_RADIUS)
            effect.setContentView_(self._content)
            self._panel.contentView().addSubview_(effect)
            self._native_glass = self._effect = effect
        else:
            effect = NSVisualEffectView.alloc().initWithFrame_(frame)
            self._effect = effect
            effect.setMaterial_(NSVisualEffectMaterialHUDWindow)
            effect.setBlendingMode_(NSVisualEffectBlendingModeBehindWindow)
            effect.setState_(1)  # NSVisualEffectStateActive
            effect.setAppearance_(NSAppearance.appearanceNamed_("NSAppearanceNameVibrantDark"))
            effect.setWantsLayer_(True)
            effect.layer().setCornerRadius_(CORNER_RADIUS)
            effect.layer().setMasksToBounds_(True)
            effect.layer().setBackgroundColor_(
                NSColor.colorWithRed_green_blue_alpha_(0.0, 0.0, 0.0, 0.15).CGColor()
            )
            self._panel.contentView().addSubview_(effect)
            self._panel.contentView().addSubview_(self._content)

        # Timer label
        timer_w = 54
        timer_h = 20
        self._timer_label = NSTextField.labelWithString_("0:00")
        self._timer_label.setFrame_(NSMakeRect(6, CY - timer_h / 2, timer_w, timer_h))
        self._timer_label.setAlignment_(AppKit.NSTextAlignmentCenter)
        self._timer_label.setFont_(NSFont.monospacedDigitSystemFontOfSize_weight_(14, AppKit.NSFontWeightMedium))
        self._timer_label.setTextColor_(self._text_color)
        self._timer_label.setBezeled_(False)
        self._timer_label.setDrawsBackground_(False)
        self._timer_label.setEditable_(False)
        self._timer_label.setSelectable_(False)
        self._apply_label_shadow(self._timer_label)
        self._content.addSubview_(self._timer_label)

        # Level bars
        for i in range(BAR_COUNT):
            center = W / 2 + 22 + (i - BAR_COUNT // 2) * BAR_SPACING
            bar = NSView.alloc().initWithFrame_(
                NSMakeRect(center - BAR_WIDTH / 2, CY - BAR_WIDTH / 2, BAR_WIDTH, BAR_WIDTH)
            )
            bar.setWantsLayer_(True)
            bar.layer().setCornerRadius_(BAR_WIDTH / 2)
            bar.layer().setBackgroundColor_(self._text_color.CGColor())
            if self._uses_glass:
                self._apply_label_shadow(bar)
            self._level_bars.append(bar)
            self._content.addSubview_(bar)

        # --- Transcribing/error elements (centered as a group) ---
        tx = TRANS_X0

        # Spinner (16x16)
        spinner_size = 16
        self._spinner = NSProgressIndicator.alloc().initWithFrame_(
            NSMakeRect(tx, CY - spinner_size / 2, spinner_size, spinner_size)
        )
        self._spinner.setStyle_(NSProgressIndicatorSpinningStyle)
        self._spinner.setControlSize_(1)  # NSControlSizeSmall
        self._spinner.setHidden_(True)
        self._content.addSubview_(self._spinner)

        # Status label
        label_x = tx + spinner_size + 8
        label_w = W - label_x - 10
        label_h = 20
        self._status_label = NSTextField.labelWithString_("")
        self._status_label.setFrame_(NSMakeRect(label_x, CY - label_h / 2, label_w, label_h))
        self._status_label.setFont_(NSFont.systemFontOfSize_(13.0))
        self._status_label.setTextColor_(self._text_color)
        self._status_label.setBezeled_(False)
        self._status_label.setDrawsBackground_(False)
        self._status_label.setEditable_(False)
        self._status_label.setSelectable_(False)
        self._status_label.setLineBreakMode_(AppKit.NSLineBreakByTruncatingTail)
        self._status_label.setHidden_(True)
        self._apply_label_shadow(self._status_label)
        self._content.addSubview_(self._status_label)

    def _find_active_screen(self):
        """Return the NSScreen the user is most likely looking at.

        Fallback chain: frontmost app window → mouse cursor → main screen.
        """
        screen = self._screen_from_frontmost_window()
        if screen is not None:
            return screen

        screen = self._screen_from_mouse()
        if screen is not None:
            return screen

        return NSScreen.mainScreen()

    def _screen_from_frontmost_window(self):
        """Find the screen containing the frontmost app's key window."""
        frontmost = NSWorkspace.sharedWorkspace().frontmostApplication()
        if frontmost is None:
            return None

        pid = frontmost.processIdentifier()

        # Exclude Scrivo's own windows (Settings, Onboarding)
        if pid == os.getpid():
            return None

        window_list = CGWindowListCopyWindowInfo(
            kCGWindowListOptionOnScreenOnly | kCGWindowListExcludeDesktopElements,
            kCGNullWindowID,
        )
        if window_list is None:
            return None

        for win in window_list:
            if win.get("kCGWindowOwnerPID") != pid:
                continue
            if win.get("kCGWindowLayer", -1) != 0:
                continue
            bounds = win.get("kCGWindowBounds")
            if not bounds:
                continue
            w = bounds.get("Width", 0)
            h = bounds.get("Height", 0)
            if w <= 0 or h <= 0:
                continue

            # Convert Quartz coords (origin top-left) to Cocoa (origin bottom-left)
            primary = NSScreen.screens()[0].frame()
            cg_x = bounds["X"]
            cg_y = bounds["Y"]
            cocoa_x = cg_x
            cocoa_y = primary.size.height - cg_y - h

            # Find the screen containing the center of this window
            center_x = cocoa_x + w / 2
            center_y = cocoa_y + h / 2
            for s in NSScreen.screens():
                f = s.frame()
                if (f.origin.x <= center_x < f.origin.x + f.size.width
                        and f.origin.y <= center_y < f.origin.y + f.size.height):
                    return s
            return None
        return None

    def _screen_from_mouse(self):
        """Find the screen containing the mouse cursor."""
        mouse = NSEvent.mouseLocation()
        for s in NSScreen.screens():
            f = s.frame()
            if (f.origin.x <= mouse.x < f.origin.x + f.size.width
                    and f.origin.y <= mouse.y < f.origin.y + f.size.height):
                return s
        return None

    def _position_panel(self):
        self._sync_ink()
        screen = self._find_active_screen()
        if screen is None:
            return
        screen_frame = screen.visibleFrame()
        panel_frame = self._panel.frame()
        x = screen_frame.origin.x + (screen_frame.size.width - panel_frame.size.width) / 2
        y = screen_frame.origin.y + 60
        self._panel.setFrameOrigin_((x, y))
        if self._caption.text or self._caption.needs_focus:
            self._caption.place(self._panel)
        # Re-order front to trigger MoveToActiveSpace when Space changes
        if self._panel.isVisible():
            self._panel.orderFront_(None)

    def _sync_ink(self):
        if self._glass is None:
            return
        # Use the panel's appearance without reading pixels from other apps.
        match = self._panel.effectiveAppearance().bestMatchFromAppearancesWithNames_(
            [AppKit.NSAppearanceNameAqua, AppKit.NSAppearanceNameDarkAqua])
        dark_ink = match == AppKit.NSAppearanceNameAqua
        if self._dark_ink == dark_ink:
            return
        self._dark_ink = dark_ink
        self._text_color = (NSColor.colorWithRed_green_blue_alpha_(0.06, 0.10, 0.17, 1)
                            if dark_ink else NSColor.whiteColor())
        self._timer_label.setTextColor_(self._text_color)
        if not self._spinner.isHidden() or self._status_label.isHidden():
            self._status_label.setTextColor_(self._text_color)
        for bar in self._level_bars:
            bar.layer().setBackgroundColor_(self._text_color.CGColor())
        for view in (self._timer_label, self._status_label, *self._level_bars):
            self._apply_label_shadow(view)

    def _apply_label_shadow(self, label):
        if not self._uses_glass:
            return
        shadow = NSShadow.alloc().init()
        white = 1.0 if self._dark_ink else 0.0
        shadow.setShadowColor_(NSColor.colorWithCalibratedWhite_alpha_(white, 0.85))
        shadow.setShadowBlurRadius_(2.0)
        shadow.setShadowOffset_((0.0, -1.0))
        label.setShadow_(shadow)

    def _sync_glass_scale(self):
        """Rebuild the refraction maps if the panel moved to a screen with a
        different backing scale (maps are pixel-exact)."""
        if self._glass is None:
            return
        scale = self._panel.backingScaleFactor() or 1.0
        if scale != self._glass.scale:
            self._glass.apply_scale(scale)

    @objc.python_method
    def _set_width(self, width):
        if width == self._width:
            return
        self._width = width
        origin = self._panel.frame().origin
        self._panel.setFrame_display_(
            ((origin.x + (self._panel.frame().size.width - width) / 2, origin.y), (width, H)), False)
        frame = NSMakeRect(0, 0, width, H)
        self._content.setFrame_(frame)
        if self._effect is not None:
            self._effect.setFrame_(frame)
        if self._glass is not None:
            self._glass.resize(width)

    @objc.python_method
    def _center_status_group(self):
        """Center spinner + label as one group for the current text."""
        label = self._status_label
        spinner_w = 0 if self._spinner.isHidden() else 16 + 8
        # Steps of 8 keep the number of cached glass maps small.
        wanted = label.intrinsicContentSize().width + spinner_w
        width = min(MAX_W, max(W, math.ceil((wanted + 2 * STATUS_PAD) / 8) * 8))
        self._set_width(width)
        text_w = min(label.intrinsicContentSize().width, width - 2 * STATUS_PAD - spinner_w)
        x0 = (width - spinner_w - text_w) / 2.0
        if spinner_w:
            sf = self._spinner.frame()
            self._spinner.setFrameOrigin_((x0, sf.origin.y))
        lf = label.frame()
        label.setFrame_(NSMakeRect(x0 + spinner_w, lf.origin.y, text_w + 4, lf.size.height))

    def _show_recording_elements(self, show: bool):
        self._timer_label.setHidden_(not show)
        for bar in self._level_bars:
            bar.setHidden_(not show)

    @objc.python_method
    def preview_needsFocus_(self, text, needs_focus):
        if self._update_timer and self._input_hint is None:
            self._caption.show(self._panel, str(text or ""), needs_focus=needs_focus)

    @objc.python_method
    def _update_input_hint(self, elapsed, now):
        meter = self.input_meter
        hint = None
        if meter is not None and no_input_yet(meter, elapsed, now):
            hint = label("no_signal")
            if meter.last_device_name:
                hint += " · " + meter.last_device_name
            self._current_level = 0
        if hint == self._input_hint:
            return
        self._input_hint = hint
        if hint:
            # Device names never become part of the transcription or clipboard.
            self._caption.show(self._panel, "", needs_focus=True, input_hint=hint)
        else:
            self._caption.hide()

    @objc.python_method
    def suggest(self, pair):
        """Offer one dictionary entry where the pill was. It stays in the menu."""
        from scrivo.writing_labels import w
        self.hide_suggestion()
        self._suggestion = Caption(self, (("suggest.dismiss", "dismissSuggestion:"),
                                          ("suggest.accept", "acceptSuggestion:")), w)
        self._suggestion.hint.setStringValue_(w("suggest.title" if pair[0] else "suggest.word"))
        self._position_panel()
        self._suggestion.show(self._panel, " → ".join(filter(None, pair)), held=True)
        self._suggestion_timer = NSTimer.scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_(
            12.0, self, "hideSuggestion:", None, False)

    @objc.python_method
    def hide_suggestion(self):
        if self._suggestion_timer is not None:
            self._suggestion_timer.invalidate()
            self._suggestion_timer = None
        if self._suggestion is not None:
            self._suggestion.hide()
            self._suggestion = None

    def hideSuggestion_(self, _timer):
        self.hide_suggestion()

    def acceptSuggestion_(self, _sender):
        self.hide_suggestion()
        if self.on_suggestion:
            self.on_suggestion(True)

    def dismissSuggestion_(self, _sender):
        self.hide_suggestion()
        if self.on_suggestion:
            self.on_suggestion(False)

    def hold_(self, text):
        self.hide_suggestion()
        self._position_panel()
        self._caption.show(self._panel, str(text), held=True)

    def copyHeld_(self, sender):
        if self.on_hold_closed:
            self.on_hold_closed()
        self._caption.copy()
        self._caption.hide()

    def closeHeld_(self, sender):
        if self.on_hold_closed:
            self.on_hold_closed()
        self._caption.hide()

    def showRecording(self):
        self.hide_suggestion()
        self._input_hint = None
        self._caption.hide()
        if self._error_timer:
            self._error_timer.invalidate()
            self._error_timer = None
        self._record_start_time = time.monotonic()
        self._reduced_motion = NSWorkspace.sharedWorkspace().accessibilityDisplayShouldReduceMotion()
        self._panel.setAnimationBehavior_(AppKit.NSWindowAnimationBehaviorNone if self._reduced_motion
                                          else AppKit.NSWindowAnimationBehaviorUtilityWindow)
        self._tick_count = 0
        self._current_level = 0.0
        self._smoothed_level = 0.0
        self.updateDisplay_(None)
        if self._reposition_timer:
            self._reposition_timer.invalidate()
            self._reposition_timer = None
        self._set_width(W)
        self._show_recording_elements(True)
        self._status_label.setHidden_(True)
        self._spinner.setHidden_(True)
        self._spinner.stopAnimation_(None)
        self._position_panel()
        self._panel.setAlphaValue_(1.0)
        self._panel.orderFront_(None)
        self._sync_glass_scale()

        self._update_timer = NSTimer.scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_(
            1 / FRAME_RATE, self, "updateDisplay:", None, True
        )

    def showTranscribing(self):
        if self._update_timer:
            self._update_timer.invalidate()
            self._update_timer = None
        self._show_recording_elements(False)
        self._status_label.setStringValue_(t("overlay.transcribing"))
        self._status_label.setTextColor_(self._text_color)
        self._status_label.setHidden_(False)
        self._spinner.setHidden_(False)
        self._spinner.startAnimation_(None)
        self._center_status_group()
        self._position_panel()
        self._reposition_timer = NSTimer.scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_(
            1.0, self, "repositionPanel:", None, True
        )

    @objc.typedSelector(b"v@:@")
    def showError_(self, message):
        self.hide_suggestion()
        self._caption.hide()
        if self._error_timer:
            self._error_timer.invalidate()
        if self._update_timer:
            self._update_timer.invalidate()
            self._update_timer = None
        if self._reposition_timer:
            self._reposition_timer.invalidate()
            self._reposition_timer = None
        self._show_recording_elements(False)
        self._spinner.setHidden_(True)
        self._spinner.stopAnimation_(None)
        self._status_label.setStringValue_(str(message))
        self._status_label.setTextColor_(self._error_color)
        self._status_label.setHidden_(False)
        self._center_status_group()
        self._position_panel()
        self._panel.setAlphaValue_(1.0)
        self._panel.orderFront_(None)
        self._sync_glass_scale()
        self._error_timer = NSTimer.scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_(
            3.0, self, "dismiss:", None, False
        )

    @objc.typedSelector(b"v@:@")
    def updateDisplay_(self, timer):
        elapsed = time.monotonic() - self._record_start_time
        minutes = int(elapsed) // 60
        seconds = int(elapsed) % 60
        timestamp = f"{minutes}:{seconds:02d}"
        if self._timer_label.stringValue() != timestamp:
            self._timer_label.setStringValue_(timestamp)

        # Short attack, longer decay so pauses between syllables stay fluid.
        level = waveform_level(self._current_level)
        response = 0.45 if level > self._smoothed_level else 0.18
        self._smoothed_level += response * (level - self._smoothed_level)

        for i, bar in enumerate(self._level_bars):
            bar_height = wave_height(i, self._smoothed_level, elapsed, self._reduced_motion)
            frame = bar.frame()
            bar.setFrame_(NSMakeRect(
                frame.origin.x,
                CY - bar_height / 2,
                BAR_WIDTH,
                bar_height,
            ))

        # Reposition every ~0.5s.
        self._tick_count += 1
        if self._tick_count % (FRAME_RATE // 2) == 0:
            self._update_input_hint(elapsed, time.monotonic())
            self._position_panel()

    @objc.typedSelector(b"v@:@")
    def repositionPanel_(self, timer):
        self._position_panel()

    @objc.typedSelector(b"v@:@")
    def dismiss_(self, _=None):
        self._caption.hide()
        if self._update_timer:
            self._update_timer.invalidate()
            self._update_timer = None
        if self._reposition_timer:
            self._reposition_timer.invalidate()
            self._reposition_timer = None
        self._panel.orderOut_(None)

    def dismiss(self):
        self.dismiss_(None)
