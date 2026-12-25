"""Nonactivating live transcript and recovery card above the recording pill."""
import AppKit as A
from Foundation import NSAttributedString

from scrivo.clipboard import copy_text
from scrivo.locales import t


class Caption:
    def __init__(self, owner, actions=(("overlay.close", "closeHeld:"), ("overlay.copy", "copyHeld:")),
                 label=t):
        self.panel = A.NSPanel.alloc().initWithContentRect_styleMask_backing_defer_(
            A.NSMakeRect(0, 0, 360, 72), A.NSWindowStyleMaskNonactivatingPanel,
            A.NSBackingStoreBuffered, False)
        self.panel.setOpaque_(False)
        self.panel.setBackgroundColor_(A.NSColor.clearColor())
        self.panel.setLevel_(A.NSFloatingWindowLevel)
        self.panel.setCollectionBehavior_(owner._panel.collectionBehavior())
        self.panel.setHidesOnDeactivate_(False)
        self.panel.setSharingType_(A.NSWindowSharingNone)
        root = self.panel.contentView()
        root.setWantsLayer_(True)
        self.layer = root.layer()
        self.layer.setMasksToBounds_(True)
        self.layer.setBorderWidth_(0.65)
        self.body = A.NSTextField.wrappingLabelWithString_("")
        self.body.setMaximumNumberOfLines_(2)
        root.addSubview_(self.body)
        self.hint = A.NSTextField.labelWithString_("")
        self.hint.setFont_(A.NSFont.systemFontOfSize_weight_(12, 0.3))
        self.hint.setTextColor_(A.NSColor.colorWithWhite_alpha_(1, 0.8))
        self.hint.setFrame_(A.NSMakeRect(16, 15, 222, 18))
        root.addSubview_(self.hint)
        self.controls = [self.hint]
        self.focus_hint = A.NSTextField.labelWithString_(t("overlay.focus_hint"))
        self.focus_hint.setFont_(A.NSFont.systemFontOfSize_weight_(12, A.NSFontWeightMedium))
        self.focus_hint.setAlignment_(A.NSTextAlignmentCenter)
        self.focus_hint.setLineBreakMode_(A.NSLineBreakByTruncatingTail)
        self._input_hint = None
        self.focus_hint.setHidden_(True)
        root.addSubview_(self.focus_hint)
        self.needs_focus = False
        right = 354
        buttons = []
        for title, action in actions:
            button = A.NSButton.buttonWithTitle_target_action_(label(title), owner, action)
            button.sizeToFit()
            btn_w = max(56, int(button.frame().size.width) + 4)
            right -= btn_w
            button.setFrame_(A.NSMakeRect(right, 9, btn_w, 30))
            right -= 4
            root.addSubview_(button)
            buttons.append(button)
        self.hint.setFrame_(A.NSMakeRect(16, 15, max(0, right - 20), 18))
        self.hint.setLineBreakMode_(A.NSLineBreakByTruncatingTail)
        self.controls.extend(reversed(buttons))
        self.text = ""

    def hide(self):
        self.panel.orderOut_(None)
        self._input_hint = None
        self.needs_focus = False
        self.text = ""
        self.body.setStringValue_("")

    def place(self, pill, held=False):
        frame = pill.frame()
        width = self.panel.frame().size.width
        self.panel.setFrameOrigin_((frame.origin.x + (frame.size.width - width) / 2,
                                    frame.origin.y + (0 if held else frame.size.height + 9)))

    def show(self, pill, text, held=False, needs_focus=False, input_hint=None):
        if (not held and self.text == text and self.needs_focus == needs_focus
                and self._input_hint == input_hint):
            return
        if not text and not needs_focus:
            self.hide()
            return
        previous = self.text or self.needs_focus
        self._input_hint = input_hint
        self.needs_focus = needs_focus
        self.text = text
        for control in self.controls:
            control.setHidden_(not held)
        self.panel.setIgnoresMouseEvents_(not held)
        light = not held and pill.effectiveAppearance().bestMatchFromAppearancesWithNames_(
            [A.NSAppearanceNameAqua, A.NSAppearanceNameDarkAqua]) == A.NSAppearanceNameAqua
        ink = A.NSColor.colorWithRed_green_blue_alpha_(0.055, 0.11, 0.2, 1) if light else A.NSColor.whiteColor()
        backing = (A.NSColor.colorWithWhite_alpha_(1, 0.94) if light else
                   A.NSColor.colorWithRed_green_blue_alpha_(0.064, 0.145, 0.27, 0.96 if held else 0.86))
        self.layer.setBackgroundColor_(backing.CGColor())
        self.layer.setBorderColor_(ink.colorWithAlphaComponent_(0.16 if light else 0.27).CGColor())
        self.layer.setCornerRadius_(18 if held else 13)
        self.body.setFont_(A.NSFont.systemFontOfSize_weight_(15 if held else 14, A.NSFontWeightMedium))
        self.body.setAlignment_(A.NSTextAlignmentNatural if held else A.NSTextAlignmentCenter)
        self.body.setTextColor_(ink)
        line = " ".join(text.split())
        attrs = {A.NSFontAttributeName: self.body.font()}
        # Measure the actual font, so wide Hangul and narrow Latin both fit.
        width = 368 if held else 348
        length = len(line)
        line = line[-200:]
        if not held:
            measured = NSAttributedString.alloc().initWithString_attributes_(line, attrs)
            width = min(width, max(202, int(measured.size().width) + 36))
        self.focus_hint.setHidden_(not needs_focus)
        self.body.setHidden_(not text)
        if needs_focus:
            self.focus_hint.setStringValue_(input_hint or t("overlay.focus_hint"))
            width = max(width, min(348, self.focus_hint.intrinsicContentSize().width + 32))
            self.focus_hint.setTextColor_(ink)
            self.focus_hint.setFrame_(A.NSMakeRect(8, 7, width - 16, 18))
        offset = 40 if held else (22 if needs_focus else 0)
        self.body.setFrame_(A.NSMakeRect(16, 12 + offset, width - 32, 42))
        self.body.setMaximumNumberOfLines_(0)
        while line:
            shown = ("…" if len(line) < length else "") + line
            self.body.setStringValue_(shown)
            height = self.body.cell().cellSizeForBounds_(A.NSMakeRect(0, 0, width - 32, 1000)).height
            if height <= 42:
                break
            line = line[max(1, len(line) // 10):]
        if not line and text:
            self.hide()
            return
        if not held and text:
            # Prefer a balanced word boundary when both halves fit. Only the
            # displayed draft gets this line break, never the saved transcript.
            if height > 24:
                spaces = [i for i, char in enumerate(shown) if char == " "]
                for split in sorted(spaces, key=lambda i: abs(2 * i - len(shown))):
                    candidate = shown[:split] + "\n" + shown[split + 1:]
                    self.body.setStringValue_(candidate)
                    bounds = A.NSMakeRect(0, 0, width - 32, 1000)
                    if self.body.cell().cellSizeForBounds_(bounds).height <= height:
                        shown = candidate
                        break
            prefix = shown[:max(0, shown.rfind(" "), shown.rfind("\n"))]
            style = A.NSMutableParagraphStyle.alloc().init()
            style.setAlignment_(A.NSTextAlignmentCenter)
            rich = A.NSMutableAttributedString.alloc().initWithString_attributes_(
                shown, {**attrs, A.NSForegroundColorAttributeName: ink, A.NSParagraphStyleAttributeName: style})
            start = len(prefix.encode("utf-16-le")) // 2
            rich.addAttribute_value_range_(A.NSForegroundColorAttributeName,
                ink.colorWithAlphaComponent_(0.78), (start, rich.length() - start))
            self.body.setAttributedStringValue_(rich)
        padding = 12 if held else 7
        if text:
            self.body.setFrame_(A.NSMakeRect(16, padding + offset, width - 32, height + 1))
        self.panel.setContentSize_((width, height + 2 * padding + 1 + offset if text else 32))
        self.place(pill, held)
        if not previous:
            reduce_motion = A.NSWorkspace.sharedWorkspace().accessibilityDisplayShouldReduceMotion()
            self.panel.setAlphaValue_(1 if reduce_motion else 0)
            self.panel.orderFront_(None)
            if not reduce_motion:
                self.panel.animator().setAlphaValue_(1)

    def copy(self):
        copy_text(self.text)
