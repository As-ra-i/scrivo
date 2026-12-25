"""Shared microphone picker and level check for setup and Audio settings."""

import math
import threading
import time

import AppKit as A
import objc
from Foundation import NSOperationQueue, NSTimer

from scrivo import form, permissions
from scrivo.audio_devices import resolve_input_device, scan_inputs, selected_name
from scrivo.locales import t
from scrivo.mic_probe import MicProbe
from scrivo.permissions import Mic, label


class InputMeter(A.NSView):
    """A continuous, log-scaled meter, mirrored with the rest of the card."""

    @objc.python_method
    def configure(self):
        self.setTranslatesAutoresizingMaskIntoConstraints_(False)
        self.heightAnchor().constraintEqualToConstant_(12).setActive_(True)
        self.setAccessibilityElement_(True)
        self.setAccessibilityRole_(A.NSAccessibilityLevelIndicatorRole)
        self.setAccessibilityLabel_(label("level"))
        self.setDoubleValue_(0)
        return self

    @objc.typedSelector(b"v@:d")
    def setDoubleValue_(self, value):
        self._value = min(max(value, 0.0), 1.0)
        self.setAccessibilityValue_(f"{round(self._value * 100)}%")
        self.setNeedsDisplay_(True)

    @objc.typedSelector(b"d@:")
    def doubleValue(self):
        return self._value

    def drawRect_(self, rect):
        bounds = self.bounds()
        A.NSColor.quaternaryLabelColor().setFill()
        A.NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(bounds, 6, 6).fill()
        if self._value:
            width = max(2, bounds.size.width * self._value)
            x = bounds.size.width - width if form.is_rtl() else 0
            A.NSColor.controlAccentColor().setFill()
            filled = A.NSMakeRect(x, 0, width, bounds.size.height)
            A.NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(filled, 6, 6).fill()


class MicrophoneCard(A.NSObject):
    @objc.python_method
    def build(self, prefs, width=form.COLUMN_W):
        self._prefs = prefs
        self._request = self._timer = self.probe = self.sheet = self._access = None
        self._device_ids = [None]
        self._visible = self._requesting = False
        self._last_message = ""
        self._chosen = prefs.mic_device
        self._actual_name = None
        self._default_name = None
        self._switch_offered = False
        self.popup = A.NSPopUpButton.alloc().initWithFrame_pullsDown_(
            A.NSMakeRect(0, 0, 215, 24), False)
        self.popup.setTranslatesAutoresizingMaskIntoConstraints_(False)
        self.popup.setTarget_(self)
        self.popup.setAction_("deviceChanged:")
        self.popup.setAccessibilityLabel_(t("settings.microphone.input"))
        self.popup.addItemWithTitle_(t("common.system_default"))
        self.popup.setEnabled_(False)
        self.popup.widthAnchor().constraintEqualToConstant_(width - 86).setActive_(True)
        refresh = form.round_icon_button("arrow.clockwise", self, "rescan:", label("recheck"))
        self.rescan = refresh
        devices = form.hstack([self.popup, refresh], spacing=8)
        self.meter = InputMeter.alloc().init().configure()
        self.actual = form.label(t("settings.microphone.input"), size=12)
        self.actual.setLineBreakMode_(A.NSLineBreakByTruncatingTail)
        self.actual.widthAnchor().constraintEqualToConstant_(width - 30).setActive_(True)
        levels = A.NSStackView.stackViewWithViews_([self.meter, self.actual])
        levels.setTranslatesAutoresizingMaskIntoConstraints_(False)
        levels.setOrientation_(A.NSUserInterfaceLayoutOrientationVertical)
        levels.setAlignment_(A.NSLayoutAttributeLeading)
        levels.setSpacing_(6)
        self.meter.widthAnchor().constraintEqualToAnchor_(levels.widthAnchor()).setActive_(True)
        self.button = form.capsule(label("test_start"), self, "testClicked:", "tint")
        self.button.setTranslatesAutoresizingMaskIntoConstraints_(False)
        self.button.setContentCompressionResistancePriority_forOrientation_(1000, 0)
        self.message = form.wrapping_label(label("level"), width - 155, 12, secondary=False)
        self.state_row = form.row("", self.button, title_view=self.message)
        self.state_row.heightAnchor().constraintGreaterThanOrEqualToConstant_(55).setActive_(True)
        self.sound = form.link_button(label("open_sound"), self, "soundClicked:")
        self._sound_title = self.sound.attributedTitle()
        self._switch_title = form.link_button(
            label("switch_default"), self, "soundClicked:").attributedTitle()
        self.sound.setToolTip_(label("sound_path"))
        self.view, _ = form.section(
            label("test"),
            [form.full_row(devices, 10), form.full_row(levels, 10), self.state_row,
             form.full_row(self.sound, 9)],
            width=width, footnote=label("test_private"))
        form.apply_layout_direction(self.view)
        return self

    @objc.python_method
    def present(self, parent):
        if self.sheet is not None or parent is None:
            return
        done = form.capsule(t("common.done"), self, "closeClicked:", "primary")
        done.setTranslatesAutoresizingMaskIntoConstraints_(False)
        done.setKeyEquivalent_("\r")
        stack = A.NSStackView.stackViewWithViews_([self.view, done])
        stack.setOrientation_(A.NSUserInterfaceLayoutOrientationVertical)
        stack.setAlignment_(A.NSLayoutAttributeTrailing)
        stack.setSpacing_(20)
        stack.setTranslatesAutoresizingMaskIntoConstraints_(False)
        form.apply_layout_direction(stack)
        size = stack.fittingSize()
        root = A.NSView.alloc().initWithFrame_(A.NSMakeRect(0, 0, size.width + 48, size.height + 48))
        root.addSubview_(stack)
        stack.topAnchor().constraintEqualToAnchor_constant_(root.topAnchor(), 24).setActive_(True)
        stack.centerXAnchor().constraintEqualToAnchor_(root.centerXAnchor()).setActive_(True)
        self.sheet = A.NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
            root.frame(), A.NSWindowStyleMaskTitled,
            A.NSBackingStoreBuffered, False)
        self.sheet.setReleasedWhenClosed_(False)
        self.sheet.setTitle_(label("test"))
        self.sheet.setContentView_(root)
        self.sheet.setDelegate_(self)
        parent.beginSheet_completionHandler_(self.sheet, None)
        self.show()

    @objc.typedSelector(b"v@:@")
    def closeClicked_(self, _):
        self.hide()

    def cancelOperation_(self, _):
        self.hide()

    @objc.python_method
    def show(self):
        self._visible = True
        self.refresh(rescan=True)

    @objc.python_method
    def hide(self):
        self._visible = False
        self._request = None
        self._stop()
        self._access = None
        if self.sheet is not None:
            sheet, self.sheet = self.sheet, None
            sheet.setDelegate_(None)
            if sheet.sheetParent() is not None:
                sheet.sheetParent().endSheet_(sheet)

    @objc.python_method
    def _note(self, text, *, announce=False):
        if self._last_message == text:
            return
        self._last_message = text
        self.message.setStringValue_(text)
        self.message.setToolTip_(text)
        if announce and self.message.window() is not None:
            A.NSAccessibilityPostNotificationWithUserInfo(
                self.message.window(), A.NSAccessibilityAnnouncementRequestedNotification,
                {A.NSAccessibilityAnnouncementKey: text,
                 A.NSAccessibilityPriorityKey: A.NSAccessibilityPriorityMedium})

    @objc.python_method
    def _actual(self, name):
        self._actual_name = name
        title = t("settings.microphone.input")
        self.actual.setStringValue_(f"{title} · {name}" if name else title)
        self.actual.setToolTip_(name)

    @objc.python_method
    def _offer_default(self, offer):
        offer = bool(offer and self._prefs.mic_device)
        if self._switch_offered != offer:
            self._switch_offered = offer
            self.sound.setAttributedTitle_(self._switch_title if offer else self._sound_title)
            self.sound.setToolTip_(label("switch_default" if offer else "sound_path"))

    @objc.python_method
    def refresh(self, *, rescan=False):
        if not self._visible:
            return
        state = permissions.microphone()
        changed = state != self._access
        if not changed and not rescan:
            return
        self._access = state
        if state != Mic.ALLOWED:
            self._request = None
            self._stop()
            self._actual(None)
            self.rescan.setEnabled_(False)
            self.popup.setEnabled_(False)
            self.button.setEnabled_(state != Mic.RESTRICTED and not self._requesting)
            self.button.setTitle_(label("allow" if state == Mic.NEW else "open_settings"))
            self._note(label("restricted" if state == Mic.RESTRICTED else "need_mic"))
            return
        if changed:
            self._note(label("level"))
        if self.probe is None:
            self._scan()

    @objc.typedSelector(b"v@:@")
    def rescan_(self, _):
        self.refresh(rescan=True)

    @objc.python_method
    def _scan(self):
        if self._request is not None:
            return
        request = self._request = object()
        self.popup.setEnabled_(False)
        self.button.setEnabled_(False)
        self.rescan.setEnabled_(False)

        def scan():
            with objc.autorelease_pool():
                try:
                    result = scan_inputs()
                except Exception:
                    result = ([], None)

                def finish():
                    if self._request is not request:
                        return
                    self._request = None
                    self.rescan.setEnabled_(True)
                    self.button.setEnabled_(True)
                    self.button.setTitle_(label("test_start"))
                    if result is None:
                        self._note(label("busy"))
                    else:
                        self._apply(*result)

                NSOperationQueue.mainQueue().addOperationWithBlock_(finish)

        threading.Thread(target=scan, daemon=True, name="Scrivo input list").start()

    @objc.python_method
    def _apply(self, devices, default):
        selected = resolve_input_device(self._prefs.mic_device, devices)
        self._default_name = default.name if default else None
        self._chosen = self._prefs.mic_device
        self._offer_default(False)
        self._actual(None)
        self.popup.removeAllItems()
        title = t("common.system_default")
        if default is not None:
            title = f"{title} ({default.name})"
        self.popup.addItemWithTitle_(title)
        self._device_ids = [None]
        if devices:
            self.popup.menu().addItem_(A.NSMenuItem.separatorItem())
            self._device_ids.append(None)
        for device in devices:
            item = A.NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(
                device.name if device == default else device.display_name, None, "")
            self.popup.menu().addItem_(item)
            self._device_ids.append(device.device_id)
        if selected is None and self._chosen:
            self.popup.addItemWithTitle_(selected_name(self._chosen) + " · " + label("offline"))
            self._device_ids.append(self._chosen)
            self._offer_default(True)
        self.popup.selectItemAtIndex_(self._device_ids.index(
            selected.device_id if selected else self._chosen))
        self.popup.setEnabled_(bool(devices))
        active = selected or default or (devices[0] if devices else None)
        if active is not None:
            self._actual(active.name)
        if not devices:
            self._note(label("no_device"))
        elif self._prefs.mic_device and selected is None:
            self._note(label("fallback", device=(default or devices[0]).name))
        else:
            self._note(label("level"))

    @objc.typedSelector(b"v@:@")
    def deviceChanged_(self, sender):
        index = sender.indexOfSelectedItem()
        if 0 <= index < len(self._device_ids):
            self._stop()
            self._prefs.mic_device = self._device_ids[index]
            self.selectionChanged()

    @objc.python_method
    def selectionChanged(self):
        if not self._visible:
            return
        self._stop()
        self._chosen = self._prefs.mic_device
        self._request = None
        self.popup.selectItemAtIndex_(self._device_ids.index(
            self._chosen) if self._chosen in self._device_ids else 0)
        self._note(label("mic_changed" if self._chosen else "using_default"))
        self._actual(selected_name(self._chosen) or self._default_name)
        delegate = A.NSApp.delegate()
        if delegate is not None and hasattr(delegate, "inputSelectionChanged"):
            delegate.inputSelectionChanged()

    @objc.typedSelector(b"v@:@")
    def soundClicked_(self, _):
        if self._switch_offered:
            self._prefs.mic_device = None
            self.selectionChanged()
            return
        self._stop()
        self._note(label("sound_path"))
        permissions.open_sound_input()

    @objc.typedSelector(b"v@:@")
    def testClicked_(self, _):
        if self.probe is not None:
            self.probe.stop()
            self.button.setEnabled_(False)
            return
        if not self._visible or self._requesting or self._request is not None:
            return
        state = permissions.microphone()
        if state != Mic.ALLOWED:
            self._requesting = state == Mic.NEW
            if self._requesting:
                self.button.setEnabled_(False)

            def finished():
                self._requesting = False
                self.refresh(rescan=True)

            if not permissions.open_microphone(state, finished):
                self._note(label("privacy") + " → " + label("microphone"))
            return

        self.probe = MicProbe(self._prefs.mic_device)
        self._offer_default(False)
        self.button.setTitle_(label("stop"))
        self.rescan.setEnabled_(False)
        self._note(label("waiting"))
        self.probe.start()
        self._timer = NSTimer.scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_(
            0.05, self, "tick:", None, True)

    @objc.python_method
    def _stop(self):
        if self._timer is not None:
            self._timer.invalidate()
            self._timer = None
        if self.probe is not None:
            self.probe.stop()
            self.probe = None
        self.meter.setDoubleValue_(0)
        self._offer_default(False)
        self.button.setTitle_(label("test_start"))
        self.rescan.setEnabled_(True)
        self.button.setEnabled_(True)

    @objc.typedSelector(b"v@:@")
    def tick_(self, timer):
        probe = self.probe
        if timer != self._timer or probe is None:
            return
        if probe.name and self._actual_name != probe.name:
            self._actual(probe.name)
        if probe.result is not None:
            self._stop()
            self._offer_default(probe.result in ("no_blocks", "silent", "disconnected",
                                                 "input_error", "no_device"))
            self.button.setTitle_(t("common.retry"))
            text = label(probe.result)
            if probe.fallback and probe.name:
                text += " " + label("fallback", device=probe.name)
            self._note(text, announce=True)
            self.refresh()
            return
        if probe.deadline is not None:
            now = time.monotonic()
            seconds = max(0, math.ceil(probe.deadline - now))
            silent = probe.silent(now)
            self._offer_default(silent)
            self._note(label("no_sound") if silent else label("testing", seconds=seconds))
            self.meter.setDoubleValue_(max(probe.level, 0.78 * self.meter.doubleValue()))

    def windowDidBecomeKey_(self, _):
        self.refresh(rescan=True)

