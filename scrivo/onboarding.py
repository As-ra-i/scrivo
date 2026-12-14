"""First-run onboarding wizard.

Each step is a centered header (icon, title, one-line subtitle) above the same
grouped cards the Settings window uses, with Back and a single primary button
in the footer. The primary button carries the step's main action, including
downloading the model on the last step.
"""

import threading

import objc
import ApplicationServices
import AVFoundation
from AppKit import (
    NSObject,
    NSMakeRect,
    NSWindow,
    NSWindowTitleHidden,
    NSWindowStyleMaskTitled,
    NSWindowStyleMaskClosable,
    NSBackingStoreBuffered,
    NSTextField,
    NSFont,
    NSFontWeightBold,
    NSFontWeightRegular,
    NSButton,
    NSColor,
    NSApp,
    NSView,
    NSImage,
    NSImageView,
    NSImageScaleProportionallyUpOrDown,
    NSImageSymbolConfiguration,
    NSLayoutAttributeCenterX,
    NSLayoutConstraint,
    NSPopUpButton,
    NSProgressIndicator,
    NSProgressIndicatorStyleBar,
    NSStackView,
    NSTextAlignmentCenter,
    NSUserInterfaceLayoutOrientationVertical,
    NSWorkspace,
)
from Foundation import NSURL, NSTimer

from scrivo import form
from scrivo.locales import t, get_locale, set_locale, SUPPORTED_LANGUAGES
from scrivo.widgets import AppBundleDragView, ShortcutField, packaged_app_bundle_path
from scrivo import transcriber


# Window dimensions
_WIDTH = 440
_HEIGHT = 450
_MARGIN = 24
_CONTENT_W = _WIDTH - 2 * _MARGIN
_FOOTER_H = 64

# Step indices
_WELCOME = 0
_PERMISSIONS = 1
_HOTKEY = 2
_RETRACT = 3
_MODEL = 4
_NUM_STEPS = 5

# SF Symbol shown in each step header.
_STEP_SYMBOLS = {
    _WELCOME: "waveform",
    _PERMISSIONS: "lock",
    _HOTKEY: "keyboard",
    _RETRACT: "arrow.uturn.backward",
    _MODEL: "lock.laptopcomputer",
}


class StepBadge(NSView):
    def wantsUpdateLayer(self):
        return True

    def updateLayer(self):
        self.layer().setCornerRadius_(19)
        self.layer().setBackgroundColor_(
            NSColor.controlAccentColor().colorWithAlphaComponent_(0.10).CGColor()
        )


class OnboardingWindowController(NSObject):
    def initWithPreferences_statusBar_onComplete_(self, prefs, status_bar, on_complete):
        self = objc.super(OnboardingWindowController, self).init()
        if self is None:
            return None
        self._prefs = prefs
        self._status_bar = status_bar
        self._on_complete = on_complete
        self._step = _WELCOME
        self._window = None
        self._content_area = None
        self._dots = []
        self._back_btn = None
        self._next_btn = None
        self._permission_timer = None
        self._shortcut_field = None
        self._ptt_shortcut_field = None
        self._mode_segmented = None
        self._mode_hint_label = None
        self._retract_checkbox = None
        self._retract_shortcut_field = None
        self._retract_change_btn = None
        self._progress_bar = None
        self._progress_label = None
        self._size_label = None
        self._error_label = None
        self._retry_btn = None
        self._download_btn = None
        self._load_retries = 0
        self._local_model_path = None
        self._lang_popup = None
        self._acc_status = None
        self._mic_status = None
        self._app_drag_view = None
        self._build_window()
        return self

    # --- Window ---

    def _build_window(self):
        frame = NSMakeRect(0, 0, _WIDTH, _HEIGHT)
        self._window = NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
            frame,
            NSWindowStyleMaskTitled | NSWindowStyleMaskClosable,
            NSBackingStoreBuffered,
            False,
        )
        self._window.setTitle_("Scrivo")
        self._window.setTitlebarAppearsTransparent_(True)
        self._window.setTitleVisibility_(NSWindowTitleHidden)
        self._window.setFrame_display_(frame, False)
        self._window.setReleasedWhenClosed_(False)
        self._window.center()
        self._window.setDelegate_(self)

        root = self._window.contentView()
        self._content_height = root.bounds().size.height

        # Step indicator (capsule pills) near the top.
        for _ in range(_NUM_STEPS):
            pill = NSView.alloc().initWithFrame_(NSMakeRect(0, 0, 7, 7))
            pill.setWantsLayer_(True)
            pill.layer().setCornerRadius_(3.5)
            root.addSubview_(pill)
            self._dots.append(pill)

        # Content area between the dots and the footer.
        self._content_area = NSView.alloc().initWithFrame_(
            NSMakeRect(0, _FOOTER_H, _WIDTH, self._content_height - _FOOTER_H - 32)
        )
        root.addSubview_(self._content_area)

        # Footer: Back (secondary) and one primary button.
        self._back_btn = form.capsule(
            t("common.back"), self, "backClicked:"
        )
        root.addSubview_(self._back_btn)

        self._next_btn = form.capsule(
            t("common.get_started"), self, "nextClicked:", "primary"
        )
        self._next_btn.setKeyEquivalent_("\r")  # Return triggers the primary action
        root.addSubview_(self._next_btn)

        self._show_step(_WELCOME)

    @objc.python_method
    def _layout_footer(self):
        """Size the footer buttons to their titles; mirror for RTL."""
        y = 20
        for button, min_w in ((self._back_btn, 80.0), (self._next_btn, 110.0)):
            size = button.intrinsicContentSize()
            button.setFrameSize_((max(min_w, size.width), size.height))
        back_w = self._back_btn.frame().size.width
        next_w = self._next_btn.frame().size.width
        if form.is_rtl():
            self._next_btn.setFrameOrigin_((_MARGIN, y))
            self._back_btn.setFrameOrigin_((_WIDTH - _MARGIN - back_w, y))
        else:
            self._back_btn.setFrameOrigin_((_MARGIN, y))
            self._next_btn.setFrameOrigin_((_WIDTH - _MARGIN - next_w, y))

    def show(self):
        self._window.makeKeyAndOrderFront_(None)
        NSApp.activateIgnoringOtherApps_(True)

    def windowWillClose_(self, notification):
        if self._permission_timer:
            self._permission_timer.invalidate()
            self._permission_timer = None
        NSApp.terminate_(None)

    # --- Shared building blocks ---

    def _symbol_image(self, symbol, point_size):
        img = NSImage.imageWithSystemSymbolName_accessibilityDescription_(symbol, None)
        if img is None:
            return None
        cfg = NSImageSymbolConfiguration.configurationWithPointSize_weight_(
            point_size, NSFontWeightRegular
        )
        configured = img.imageWithSymbolConfiguration_(cfg)
        return configured if configured is not None else img

    @objc.python_method
    def _header_icon(self, symbol):
        badge = StepBadge.alloc().init()
        badge.setWantsLayer_(True)
        badge.setTranslatesAutoresizingMaskIntoConstraints_(False)
        view = NSImageView.alloc().init()
        view.setTranslatesAutoresizingMaskIntoConstraints_(False)
        img = self._symbol_image(symbol, 30)
        if img is not None:
            view.setImage_(img)
        view.setImageScaling_(NSImageScaleProportionallyUpOrDown)
        view.setContentTintColor_(NSColor.controlAccentColor())
        badge.addSubview_(view)
        NSLayoutConstraint.activateConstraints_([
            badge.widthAnchor().constraintEqualToConstant_(56),
            badge.heightAnchor().constraintEqualToConstant_(56),
            view.widthAnchor().constraintEqualToConstant_(36),
            view.heightAnchor().constraintEqualToConstant_(36),
            view.centerXAnchor().constraintEqualToAnchor_(badge.centerXAnchor()),
            view.centerYAnchor().constraintEqualToAnchor_(badge.centerYAnchor()),
        ])
        return badge

    @objc.python_method
    def _app_icon(self, size):
        """The app's own icon when running from the bundle, else a symbol."""
        if packaged_app_bundle_path() is None:
            return self._header_icon(_STEP_SYMBOLS[_WELCOME])
        view = NSImageView.alloc().init()
        view.setTranslatesAutoresizingMaskIntoConstraints_(False)
        view.setImage_(NSApp.applicationIconImage())
        view.setImageScaling_(NSImageScaleProportionallyUpOrDown)
        NSLayoutConstraint.activateConstraints_([
            view.widthAnchor().constraintEqualToConstant_(size),
            view.heightAnchor().constraintEqualToConstant_(size),
        ])
        return view

    @objc.python_method
    def _centered_text(self, text, size, weight=NSFontWeightRegular, secondary=False):
        field = form.wrapping_label(text, _CONTENT_W, size=size, secondary=secondary)
        field.setFont_(NSFont.systemFontOfSize_weight_(size, weight))
        field.setAlignment_(NSTextAlignmentCenter)
        return field

    @objc.python_method
    def _build_step(self, icon, title_text, subtitle_text, body, title_size=22):
        """Lay out a step: icon, title, subtitle, then the body views."""
        stack = NSStackView.alloc().init()
        stack.setTranslatesAutoresizingMaskIntoConstraints_(False)
        stack.setOrientation_(NSUserInterfaceLayoutOrientationVertical)
        stack.setAlignment_(NSLayoutAttributeCenterX)
        stack.setSpacing_(6.0)

        stack.addArrangedSubview_(icon)
        stack.setCustomSpacing_afterView_(10.0, icon)
        title = self._centered_text(title_text, title_size, NSFontWeightBold)
        self._step_title = title
        stack.addArrangedSubview_(title)
        last = title
        if subtitle_text:
            subtitle = self._centered_text(subtitle_text, 13.0, secondary=True)
            self._step_subtitle = subtitle
            stack.addArrangedSubview_(subtitle)
            last = subtitle
        stack.setCustomSpacing_afterView_(18.0, last)
        for view in body:
            stack.addArrangedSubview_(view)

        # Mirror before insertion: constraints resolve leading/trailing when the
        # stack joins the window, so setting the direction later is too late.
        form.apply_layout_direction(stack)
        area = self._content_area
        area.addSubview_(stack)
        NSLayoutConstraint.activateConstraints_([
            stack.topAnchor().constraintEqualToAnchor_constant_(area.topAnchor(), 8.0),
            stack.centerXAnchor().constraintEqualToAnchor_(area.centerXAnchor()),
            stack.widthAnchor().constraintEqualToConstant_(_CONTENT_W),
        ])
        return stack

    @objc.python_method
    def _card(self, rows, footnote=None):
        for row in rows:
            row.heightAnchor().constraintGreaterThanOrEqualToConstant_(52).setActive_(True)
        section, note = form.section(None, rows, footnote=footnote, width=_CONTENT_W)
        if note is not None:
            note.setAlignment_(NSTextAlignmentCenter)
            note.setFont_(NSFont.systemFontOfSize_(12.5))
        return section, note

    # --- Navigation ---

    def _show_step(self, step):
        self._step = step
        self._update_dots()

        # Clear content area + drop stale per-step control references.
        for sub in list(self._content_area.subviews()):
            sub.removeFromSuperview()
        self._lang_popup = None
        self._mode_segmented = None
        self._shortcut_field = None
        self._ptt_shortcut_field = None
        self._mode_hint_label = None
        self._retract_checkbox = None
        self._retract_shortcut_field = None
        self._retract_change_btn = None
        self._acc_status = None
        self._mic_status = None
        self._app_drag_view = None

        # Stop permission timer if leaving permissions step
        if step != _PERMISSIONS and self._permission_timer:
            self._permission_timer.invalidate()
            self._permission_timer = None

        builders = {
            _WELCOME: self._build_welcome,
            _PERMISSIONS: self._build_permissions,
            _HOTKEY: self._build_hotkey,
            _RETRACT: self._build_retract,
            _MODEL: self._build_model,
        }
        builders[step]()
        self._update_buttons()

    def _update_dots(self):
        n = len(self._dots)
        widths = [22 if i == self._step else 7 for i in range(n)]
        gap = 6
        total = sum(widths) + gap * (n - 1)
        x = (_WIDTH - total) / 2.0
        y = self._content_height - 23
        accent = NSColor.controlAccentColor()
        done = accent.colorWithAlphaComponent_(0.45)
        future = NSColor.tertiaryLabelColor()
        for i, pill in enumerate(self._dots):
            w = widths[i]
            pill.setFrame_(NSMakeRect(_WIDTH - x - w if form.is_rtl() else x, y, w, 7))
            if i == self._step:
                color = accent
            elif i < self._step:
                color = done
            else:
                color = future
            pill.layer().setBackgroundColor_(color.CGColor())
            x += w + gap

    @objc.python_method
    def _model_action(self):
        """What the primary button does on the model step, or None if busy."""
        if transcriber.is_model_loaded():
            return "done"
        if self._retry_btn is not None and not self._retry_btn.isHidden():
            return "retry"
        if self._download_btn is not None and not self._download_btn.isHidden():
            return "download"
        return None

    def _update_buttons(self):
        self._back_btn.setHidden_(self._step == _WELCOME)
        self._back_btn.setTitle_(t("common.back"))

        labels = {
            _WELCOME: t("common.get_started"),
            _PERMISSIONS: t("common.next"),
            _HOTKEY: t("common.next"),
            _RETRACT: t("common.next"),
            _MODEL: t("common.done"),
        }
        title = labels[self._step]
        enabled = True
        if self._step == _PERMISSIONS:
            enabled = self._all_permissions_granted()
        elif self._step == _MODEL:
            action = self._model_action()
            if action == "download":
                title = t("common.download")
            elif action == "retry":
                title = t("common.retry")
            enabled = action is not None
        self._next_btn.setTitle_(title)
        self._next_btn.setEnabled_(enabled)
        self._layout_footer()

    @objc.typedSelector(b"v@:@")
    def backClicked_(self, sender):
        if self._step > _WELCOME:
            self._show_step(self._step - 1)

    @objc.typedSelector(b"v@:@")
    def nextClicked_(self, sender):
        if self._step < _MODEL:
            self._show_step(self._step + 1)
            return
        action = self._model_action()
        if action == "download":
            self.downloadClicked_(sender)
        elif action == "retry":
            self._retry_btn.sendAction_to_(self._retry_btn.action(), self)
        elif action == "done":
            # Done — finish onboarding
            self._prefs.onboarding_completed = True
            if self._permission_timer:
                self._permission_timer.invalidate()
                self._permission_timer = None
            self._window.setDelegate_(None)
            self._window.close()
            self._on_complete()

    # --- Step 1: Welcome ---

    def _build_welcome(self):
        self._lang_popup = NSPopUpButton.alloc().initWithFrame_pullsDown_(
            NSMakeRect(0, 0, 220, 26), False
        )
        self._lang_popup.setTranslatesAutoresizingMaskIntoConstraints_(False)
        self._lang_popup.widthAnchor().constraintEqualToConstant_(220.0).setActive_(True)
        self._lang_popup.addItemWithTitle_(t("common.system_default"))
        for code, native_name in SUPPORTED_LANGUAGES:
            self._lang_popup.addItemWithTitle_(native_name)

        current = self._prefs.ui_language
        if current is None:
            self._lang_popup.selectItemAtIndex_(0)
        else:
            for i, (code, _) in enumerate(SUPPORTED_LANGUAGES):
                if code == current:
                    self._lang_popup.selectItemAtIndex_(i + 1)
                    break
        self._lang_popup.setTarget_(self)
        self._lang_popup.setAction_("onboardingLanguageChanged:")

        section, _ = self._card(
            [form.row(t("onboarding.language.title"), self._lang_popup)]
        )
        spacer = NSView.alloc().init()
        spacer.setTranslatesAutoresizingMaskIntoConstraints_(False)
        spacer.heightAnchor().constraintEqualToConstant_(18.0).setActive_(True)
        self._build_step(
            self._app_icon(76),
            "Scrivo",
            t("onboarding.welcome.subtitle"),
            [spacer, section],
            title_size=28,
        )

    @objc.typedSelector(b"v@:@")
    def onboardingLanguageChanged_(self, sender):
        index = sender.indexOfSelectedItem()
        if index == 0:
            self._prefs.ui_language = None
            from scrivo.locales import resolve_system_locale
            set_locale(resolve_system_locale())
        else:
            code = SUPPORTED_LANGUAGES[index - 1][0]
            self._prefs.ui_language = code
            set_locale(code)

        # Refresh persistent buttons and current step
        self._back_btn.setTitle_(t("common.back"))
        self._show_step(self._step)

    # --- Step 2: Permissions ---

    def _all_permissions_granted(self):
        ax_ok = ApplicationServices.AXIsProcessTrusted()
        mic_ok = AVFoundation.AVCaptureDevice.authorizationStatusForMediaType_(
            AVFoundation.AVMediaTypeAudio
        ) == 3
        return ax_ok and mic_ok

    def _build_permissions(self):
        acc_row, acc_check, acc_btn = self._permission_row(
            t("onboarding.permissions.accessibility"),
            t("onboarding.permissions.accessibility_desc"),
            "openAccessibility:",
        )
        mic_row, mic_check, mic_btn = self._permission_row(
            t("onboarding.permissions.microphone"),
            t("onboarding.permissions.microphone_desc"),
            "openMicrophonePrivacy:",
        )
        self._acc_status = (acc_check, acc_btn)
        self._mic_status = (mic_check, mic_btn)
        section, _ = self._card([acc_row, mic_row])
        body = [section]

        bundle_path = packaged_app_bundle_path()
        self._settings_hint = self._centered_text(
            t("onboarding.permissions.settings_hint"), 12.5, secondary=True
        )
        if bundle_path:
            self._app_drag_view = (
                AppBundleDragView.alloc()
                .initWithFrame_bundlePath_accessibilityLabel_(
                    NSMakeRect(0, 0, _CONTENT_W, 44),
                    bundle_path,
                    t("onboarding.permissions.drag_hint"),
                )
            )
            self._app_drag_view.setTranslatesAutoresizingMaskIntoConstraints_(False)
            NSLayoutConstraint.activateConstraints_([
                self._app_drag_view.widthAnchor().constraintEqualToConstant_(_CONTENT_W),
                self._app_drag_view.heightAnchor().constraintEqualToConstant_(44.0),
            ])
            body.append(self._app_drag_view)
        body.append(self._settings_hint)

        stack = self._build_step(
            self._header_icon(_STEP_SYMBOLS[_PERMISSIONS]),
            t("onboarding.permissions.title"),
            t("onboarding.permissions.subtitle"),
            body,
        )
        stack.setCustomSpacing_afterView_(14.0, section)

        self._update_permission_status()
        self._permission_timer = NSTimer.scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_(
            2.0, self, "pollPermissions:", None, True
        )

    @objc.python_method
    def _permission_row(self, title, subtitle, action):
        check = form.symbol(
            "checkmark.circle.fill", NSColor.systemGreenColor(), 16.0,
            t("onboarding.permissions.granted"),
        )
        status = form.label(t("onboarding.permissions.granted"), size=12)
        status.setTextColor_(NSColor.systemGreenColor())
        check = form.hstack([check, status], spacing=4)
        button = form.capsule(t("onboarding.permissions.allow"), self, action, "tint")
        button.setTranslatesAutoresizingMaskIntoConstraints_(False)
        trailing = form.hstack([check, button], spacing=0.0)
        return form.row(title, trailing, subtitle=subtitle), check, button

    def _update_permission_status(self):
        if self._acc_status is None or self._mic_status is None:
            return
        ax_ok = bool(ApplicationServices.AXIsProcessTrusted())
        mic_state = AVFoundation.AVCaptureDevice.authorizationStatusForMediaType_(
            AVFoundation.AVMediaTypeAudio
        )
        mic_ok = mic_state == 3
        self._acc_status[1].setTitle_(t("onboarding.permissions.open_settings"))
        self._mic_status[1].setTitle_(t(
            "onboarding.permissions.allow" if mic_state == 0 else "onboarding.permissions.open_settings"
        ))
        if self._app_drag_view is not None:
            self._app_drag_view.setHidden_(ax_ok)
        needs_settings = (not ax_ok and self._app_drag_view is None) or (
            ax_ok and mic_state in (1, 2)
        )
        self._settings_hint.setHidden_(not needs_settings)
        for granted, (check, button) in ((ax_ok, self._acc_status), (mic_ok, self._mic_status)):
            check.setHidden_(not granted)
            button.setHidden_(granted)
        self._update_buttons()

    @objc.typedSelector(b"v@:@")
    def pollPermissions_(self, timer):
        if self._step == _PERMISSIONS:
            self._update_permission_status()

    @objc.typedSelector(b"v@:@")
    def openAccessibility_(self, sender):
        url = NSURL.URLWithString_(
            "x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility"
        )
        NSWorkspace.sharedWorkspace().openURL_(url)

    @objc.typedSelector(b"v@:@")
    def openMicrophonePrivacy_(self, sender):
        status = AVFoundation.AVCaptureDevice.authorizationStatusForMediaType_(
            AVFoundation.AVMediaTypeAudio
        )
        if status == 0:  # NotDetermined — trigger system dialog
            AVFoundation.AVCaptureDevice.requestAccessForMediaType_completionHandler_(
                AVFoundation.AVMediaTypeAudio, lambda granted: None
            )
        else:  # Denied/Restricted — open System Settings
            url = NSURL.URLWithString_(
                "x-apple.systempreferences:com.apple.preference.security?Privacy_Microphone"
            )
            NSWorkspace.sharedWorkspace().openURL_(url)

    # --- Step 3: Recording mode + hotkey ---

    def _build_hotkey(self):
        self._mode_segmented = form.mode_picker(self)

        self._shortcut_field = ShortcutField.alloc().initWithFrame_preferences_(
            NSMakeRect(0, 0, 100, 24), self._prefs
        )
        self._shortcut_field.setTranslatesAutoresizingMaskIntoConstraints_(False)
        self._ptt_shortcut_field = (
            ShortcutField.alloc()
            .initWithFrame_preferences_keycodeKey_modifiersKey_allowModifierOnly_(
                NSMakeRect(0, 0, 100, 24),
                self._prefs,
                "ptt_hotkey_keycode",
                "ptt_hotkey_modifiers",
                True,
            )
        )
        self._ptt_shortcut_field.setTranslatesAutoresizingMaskIntoConstraints_(False)
        for field in (self._shortcut_field, self._ptt_shortcut_field):
            field.show_key_names = True
            field._update_display()
            field._on_change = self._apply_onboarding_mode_ui
        keys = form.hstack([self._shortcut_field, self._ptt_shortcut_field])

        section, self._mode_hint_label = self._card(
            [
                form.row(t("settings.recording.mode"), self._mode_segmented),
                form.row(t("settings.shortcut.title"), keys),
            ],
            footnote=" ",
        )
        self._build_step(
            self._header_icon(_STEP_SYMBOLS[_HOTKEY]),
            t("onboarding.hotkey.title"),
            t("onboarding.hotkey.subtitle"),
            [section],
        )
        self._apply_onboarding_mode_ui()

    @objc.typedSelector(b"v@:@")
    def recordingModeChanged_(self, sender):
        self._prefs.recording_mode = "hold" if sender.selectedSegment() == 1 else "toggle"
        self._apply_onboarding_mode_ui()

    def _apply_onboarding_mode_ui(self):
        hold = self._prefs.recording_mode == "hold"
        if self._mode_segmented is not None:
            self._mode_segmented.setSelectedSegment_(1 if hold else 0)
        if self._shortcut_field is not None:
            self._shortcut_field.setHidden_(hold)
        if self._ptt_shortcut_field is not None:
            self._ptt_shortcut_field.setHidden_(not hold)
        if self._mode_hint_label is not None:
            hint = t("settings.recording.ptt_hint" if hold else "settings.recording.toggle_hint")
            if get_locale() == "ko" and not hold:
                key = self._shortcut_field.stringValue()
                keys = "Option과 스페이스 바를 함께" if key == "⌥ Option  Space" else f"{key} 키를"
                hint = f"{keys} 누르면 녹음이 시작됩니다.\n한 번 더 누르면 녹음이 끝납니다."
            self._mode_hint_label.setStringValue_(hint)

    @objc.typedSelector(b"v@:@")
    def changeShortcut_(self, sender):
        if self._prefs.recording_mode == "hold":
            self._ptt_shortcut_field.startCapture()
        else:
            self._shortcut_field.startCapture()

    # --- Step 4: Retract ---

    def _build_retract(self):
        self._retract_checkbox = form.switch(
            self, "retractShortcutToggled:",
            self._prefs.retract_last_dictation_enabled,
        )
        self._retract_shortcut_field = (
            ShortcutField.alloc().initWithFrame_preferences_keycodeKey_modifiersKey_(
                NSMakeRect(0, 0, 100, 24),
                self._prefs,
                "retract_hotkey_keycode",
                "retract_hotkey_modifiers",
            )
        )
        self._retract_shortcut_field.setTranslatesAutoresizingMaskIntoConstraints_(False)
        section, _ = self._card(
            [
                form.row(
                    t("onboarding.retract.enable"),
                    self._retract_checkbox,
                    subtitle=t("onboarding.retract.hint"),
                ),
                form.row(t("settings.shortcut.title"), self._retract_shortcut_field),
            ]
        )
        self._build_step(
            self._header_icon(_STEP_SYMBOLS[_RETRACT]),
            t("onboarding.retract.title"),
            t("onboarding.retract.subtitle"),
            [section],
        )
        self._refresh_retract_controls()

    @objc.typedSelector(b"v@:@")
    def retractShortcutToggled_(self, sender):
        self._prefs.retract_last_dictation_enabled = sender.state() == 1
        self._refresh_retract_controls()

    @objc.typedSelector(b"v@:@")
    def changeRetractShortcut_(self, sender):
        self._retract_shortcut_field.startCapture()

    def _refresh_retract_controls(self):
        enabled = bool(self._prefs.retract_last_dictation_enabled)
        if self._retract_checkbox is not None:
            self._retract_checkbox.setState_(1 if enabled else 0)
        if self._retract_shortcut_field is not None:
            self._retract_shortcut_field.setEnabled_(enabled)
        if self._retract_change_btn is not None:
            self._retract_change_btn.setEnabled_(enabled)

    # --- Step 5: Model Download ---

    def _build_model(self):
        name = form.label(
            str(self._prefs.model_id).split("/")[-1], secondary=False
        )
        name.setToolTip_(str(self._prefs.model_id))
        self._size_label = form.label(t("onboarding.model.checking_size"), secondary=True)

        self._progress_bar = NSProgressIndicator.alloc().init()
        self._progress_bar.setTranslatesAutoresizingMaskIntoConstraints_(False)
        self._progress_bar.setStyle_(NSProgressIndicatorStyleBar)
        self._progress_bar.setMinValue_(0.0)
        self._progress_bar.setMaxValue_(100.0)
        self._progress_bar.setHidden_(True)
        self._progress_bar.widthAnchor().constraintEqualToConstant_(_CONTENT_W - 24).setActive_(True)

        self._progress_label = self._centered_text("", 13.0)
        self._progress_label.setHidden_(True)
        self._error_label = self._centered_text("", 12.0)
        self._error_label.setTextColor_(NSColor.systemRedColor())
        # Exceptions can be long; keep them clear of the footer buttons.
        self._error_label.setMaximumNumberOfLines_(3)
        self._error_label.cell().setTruncatesLastVisibleLine_(True)
        self._error_label.setHidden_(True)

        section, _ = self._card([form.row(None, self._size_label, title_view=name)])

        # The footer's primary button runs these; they stay off-screen and only
        # carry state (hidden == not the current action) and the retry target.
        self._download_btn = NSButton.buttonWithTitle_target_action_(
            t("common.download"), self, "downloadClicked:"
        )
        self._retry_btn = NSButton.buttonWithTitle_target_action_(
            t("common.retry"), self, "downloadClicked:"
        )
        self._retry_btn.setHidden_(True)

        self._details = form.capsule(t("onboarding.model.technical"), self, "toggleDetails:", "tint")
        self._details.setTranslatesAutoresizingMaskIntoConstraints_(False)
        self._details.setHidden_(True)
        self._model_icon = self._header_icon(_STEP_SYMBOLS[_MODEL])
        stack = self._build_step(
            self._model_icon,
            t("onboarding.model.title"),
            t("onboarding.model.subtitle"),
            [section, self._progress_bar, self._progress_label, self._details, self._error_label],
        )
        stack.setCustomSpacing_afterView_(18.0, section)

        # If the model is already loaded (e.g. navigating back), reflect that.
        if transcriber.is_model_loaded():
            self._download_btn.setHidden_(True)
            self._progress_label.setHidden_(False)
            self._progress_label.setStringValue_(t("onboarding.model.ready"))

        # Check model size in background
        threading.Thread(target=self._fetch_model_size, daemon=True).start()

    def _fetch_model_size(self):
        size = transcriber.get_model_size(self._prefs.model_id)
        self.performSelectorOnMainThread_withObject_waitUntilDone_(
            "updateSizeLabel:", str(size), False
        )

    @objc.typedSelector(b"v@:@")
    def updateSizeLabel_(self, size_str):
        if self._size_label is None or self._download_btn.isHidden():
            return
        size = int(size_str)
        if size > 0:
            gb = size / (1024 ** 3)
            self._size_label.setStringValue_(t("onboarding.model.size_gb", size_gb=gb))
        else:
            self._size_label.setStringValue_(t("onboarding.model.size_unknown"))

    @objc.typedSelector(b"v@:@")
    def downloadClicked_(self, sender):
        self._step_title.setStringValue_(t("onboarding.model.title"))
        self._step_subtitle.setStringValue_(t("onboarding.model.subtitle"))
        self._model_icon.subviews()[0].setImage_(self._symbol_image(_STEP_SYMBOLS[_MODEL], 30))
        self._details.setHidden_(True)
        self._size_label.setTextColor_(NSColor.secondaryLabelColor())
        self._size_label.setStringValue_(t("onboarding.model.downloading"))
        self._download_btn.setHidden_(True)
        self._retry_btn.setHidden_(True)
        self._error_label.setHidden_(True)
        self._progress_bar.setHidden_(False)
        self._progress_bar.setIndeterminate_(True)
        self._progress_bar.startAnimation_(None)
        self._progress_label.setHidden_(False)
        self._progress_label.setStringValue_(t("onboarding.model.downloading"))
        self._update_buttons()
        threading.Thread(target=self._do_download, daemon=True).start()

    def _do_download(self):
        model_id = self._prefs.model_id
        try:
            local_path = transcriber.download_model(model_id)
        except Exception as e:
            self.performSelectorOnMainThread_withObject_waitUntilDone_(
                "downloadFailed:", str(e), False
            )
            return

        self.performSelectorOnMainThread_withObject_waitUntilDone_(
            "downloadComplete:", local_path, False
        )

    @objc.typedSelector(b"v@:@")
    def toggleDetails_(self, sender):
        self._error_label.setHidden_(not self._error_label.isHidden())

    @objc.typedSelector(b"v@:@")
    def downloadFailed_(self, error_msg):
        self._progress_bar.setHidden_(True)
        self._progress_label.setHidden_(True)
        # Exception messages can include local paths, URLs and tokens.
        message = str(error_msg).lower()
        timeout = "timeout" in message or "timed out" in message
        self._model_icon.subviews()[0].setImage_(self._symbol_image("icloud.and.arrow.down", 30))
        self._step_title.setStringValue_(t("onboarding.model.interrupted"))
        self._step_subtitle.setStringValue_(t(
            "onboarding.model.check_network" if timeout else "onboarding.model.try_again"
        ))
        self._size_label.setTextColor_(NSColor.systemOrangeColor())
        self._size_label.setStringValue_(t("onboarding.model.timeout") if timeout else "")
        self._error_label.setStringValue_("Hugging Face Hub / " + ("Timeout" if timeout else "DownloadError"))
        self._details.setHidden_(False)
        self._retry_btn.setAction_("downloadClicked:")
        self._retry_btn.setHidden_(False)
        self._status_bar.setDownloadProgress_(-1)
        self._update_buttons()

    @objc.typedSelector(b"v@:@")
    def downloadComplete_(self, local_path):
        self._size_label.setStringValue_("")
        self._local_model_path = str(local_path)
        self._progress_label.setStringValue_(t("onboarding.model.loading"))
        threading.Thread(
            target=self._do_load_model,
            args=(self._local_model_path,),
            daemon=True,
        ).start()

    def _do_load_model(self, local_path):
        try:
            transcriber.load_from_local(local_path)
        except Exception as e:
            self.performSelectorOnMainThread_withObject_waitUntilDone_(
                "modelLoadFailed:", str(e), False
            )
            return
        self.performSelectorOnMainThread_withObject_waitUntilDone_(
            "modelLoadComplete:", None, False
        )

    @objc.typedSelector(b"v@:@")
    def modelLoadFailed_(self, error_msg):
        self._load_retries += 1
        self._progress_bar.setIndeterminate_(False)
        self._progress_bar.stopAnimation_(None)
        if self._load_retries >= 3:
            self._progress_bar.setHidden_(True)
            self._progress_label.setHidden_(True)
            self._error_label.setStringValue_(t("onboarding.model.failed_after_retries"))
            self._error_label.setHidden_(False)
            self._update_buttons()
            return
        self._progress_bar.setHidden_(True)
        self._progress_label.setHidden_(True)
        self._error_label.setStringValue_(t("alerts.model_failed.title"))
        self._error_label.setHidden_(False)
        self._retry_btn.setAction_("retryLoad:")
        self._retry_btn.setHidden_(False)
        self._update_buttons()

    @objc.typedSelector(b"v@:@")
    def retryLoad_(self, sender):
        if self._local_model_path is None:
            return
        self._retry_btn.setHidden_(True)
        self._error_label.setHidden_(True)
        self._progress_bar.setHidden_(False)
        self._progress_bar.setIndeterminate_(True)
        self._progress_bar.startAnimation_(None)
        self._progress_label.setStringValue_(t("onboarding.model.loading"))
        self._progress_label.setHidden_(False)
        self._update_buttons()
        threading.Thread(
            target=self._do_load_model,
            args=(self._local_model_path,),
            daemon=True,
        ).start()

    @objc.typedSelector(b"v@:@")
    def modelLoadComplete_(self, _):
        self._load_retries = 0
        self._progress_bar.setIndeterminate_(False)
        self._progress_bar.stopAnimation_(None)
        self._progress_bar.setDoubleValue_(100.0)
        self._progress_label.setStringValue_(t("onboarding.model.ready"))
        self._update_buttons()
