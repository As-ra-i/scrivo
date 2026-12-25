"""First-run tour and setup.

Introduces the app, shows how dictation works, then walks through access and
the model download. TOUR_VERSION tells a beta, which imports
stable settings, whether it has introduced itself; stable updates never replay it.

Each step is a centered header (icon, title, one-line subtitle) above the same
grouped cards the Settings window uses, with Back and a single primary button
in the footer. The primary button carries the step's main action, including
downloading the model on the last step.
"""

import threading

import objc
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
    NSLayoutAttributeTop,
    NSLayoutConstraint,
    NSPopUpButton,
    NSProgressIndicator,
    NSProgressIndicatorStyleBar,
    NSStackView,
    NSTextAlignmentCenter,
    NSUserInterfaceLayoutOrientationVertical,
    NSWorkspace,
)
from Foundation import NSTimer

from scrivo import APP_NAME, form
from scrivo.permissions import Control, Mic, label
from scrivo.locales import t, get_locale, set_locale, SUPPORTED_LANGUAGES
from scrivo.permission_guide import column, pinned, tint
from scrivo.permission_panel import PermissionPanel
from scrivo.tour_labels import tour
from scrivo.widgets import ShortcutField, packaged_app_bundle_path
from scrivo import switcher, transcriber


TOUR_VERSION = 1

# Window dimensions
_WIDTH = 440
_HEIGHT = 450
_MARGIN = 24
_CONTENT_W = _WIDTH - 2 * _MARGIN
_FOOTER_H = 64

# Step indices
_WELCOME = 0
_HOTKEY = 1       # how it works, before asking for anything
_PERMISSIONS = 2
_MODEL = 3
_READY = 4
_NUM_STEPS = 5

_ALL_STEPS = tuple(range(_NUM_STEPS))
# Seen again from Settings: how it works, without access or the download.
_REPLAY_STEPS = (_WELCOME, _HOTKEY, _READY)

# SF Symbol shown in each step header.
_STEP_SYMBOLS = {
    _WELCOME: "waveform",
    _PERMISSIONS: "lock",
    _HOTKEY: "keyboard",
    _MODEL: "lock.laptopcomputer",
    _READY: "checkmark",
}


class StepBadge(NSView):
    def wantsUpdateLayer(self):
        return True

    def updateLayer(self):
        self.layer().setCornerRadius_(19)
        self.layer().setBackgroundColor_(
            NSColor.controlAccentColor().colorWithAlphaComponent_(0.10).CGColor()
        )


class DictationDemo(NSView):
    """Three tiles and a text field that act out one dictation, on a loop."""

    @objc.python_method
    def build(self):
        self._phase = 0
        self._timer = None
        self.setTranslatesAutoresizingMaskIntoConstraints_(False)
        self._tiles, self._icons, self._captions = [], [], []
        tile_w = (_CONTENT_W - 2 * 8) / 3
        for name in ("keyboard", "waveform", "text.cursor"):
            icon = form.symbol(name, NSColor.secondaryLabelColor(), 22)
            icon.heightAnchor().constraintEqualToConstant_(28).setActive_(True)
            caption = form.wrapping_label("", tile_w - 12, size=12, secondary=False)
            caption.setAlignment_(NSTextAlignmentCenter)
            body = column([icon, caption], 6)
            body.setAlignment_(NSLayoutAttributeCenterX)
            tile = tint(NSColor.labelColor(), 0.05, 10)
            pinned(tile, body, 6, 11)
            tile.widthAnchor().constraintEqualToConstant_(tile_w).setActive_(True)
            self._tiles.append(tile)
            self._icons.append(icon)
            self._captions.append(caption)
        row = form.hstack(self._tiles, spacing=8)
        row.setAlignment_(NSLayoutAttributeTop)
        for tile in self._tiles[1:]:
            tile.heightAnchor().constraintEqualToAnchor_(self._tiles[0].heightAnchor()).setActive_(True)
        self._text = form.label(tour("sample"), size=14)
        field = tint(NSColor.labelColor(), 0.05, 8)
        pinned(field, self._text, 12, 9)
        field.widthAnchor().constraintEqualToConstant_(_CONTENT_W).setActive_(True)
        self.setAccessibilityElement_(True)
        self.setAccessibilityRole_("AXGroup")
        return pinned(self, column([row, field], 8), 0, 0)

    @objc.python_method
    def set_keys(self, hold, key):
        names = (tour("hold" if hold else "press"), tour("speak"),
                 tour("release" if hold else "press_again"))
        for caption, text in zip(self._captions, (f"{names[0]}\n{key}", *names[1:])):
            caption.setStringValue_(text)
        self.setAccessibilityLabel_(", ".join((f"{names[0]} {key}", *names[1:])))
        self._draw()

    @objc.python_method
    def _draw(self):
        # Without a timer (reduced motion) every step and the result stay lit.
        for i, (tile, icon) in enumerate(zip(self._tiles, self._icons)):
            lit = self._timer is None or i == self._phase
            tile._color = NSColor.controlAccentColor() if lit else NSColor.labelColor()
            tile._alpha = 0.16 if lit else 0.05
            tile.setNeedsDisplay_(True)
            icon.setContentTintColor_(
                NSColor.controlAccentColor() if lit else NSColor.secondaryLabelColor())
        self._text.setAlphaValue_(1.0 if self._timer is None or self._phase == 2 else 0.0)

    def viewDidMoveToWindow(self):
        if self._timer is not None:
            self._timer.invalidate()
            self._timer = None
        if (self.window() is not None and not
                NSWorkspace.sharedWorkspace().accessibilityDisplayShouldReduceMotion()):
            self._phase = 0
            self._timer = NSTimer.scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_(
                1.5, self, "advance:", None, True)
        self._draw()

    @objc.typedSelector(b"v@:@")
    def advance_(self, _):
        self._phase = (self._phase + 1) % 3
        self._draw()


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
        self._mode_hint_label = None
        self._progress_bar = None
        self._progress_label = None
        self._size_label = None
        self._error_label = None
        self._retry_btn = None
        self._download_btn = None
        self._load_retries = 0
        self._local_model_path = None
        self._model_busy = False
        self._demo = None
        self._lang_popup = None
        self._permissions = None
        self._permissions_only = False
        self._steps = _ALL_STEPS
        self._shortcut_failed = False
        self._finished = False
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
        self._window.setTitle_(APP_NAME)
        self._window.setTitlebarAppearsTransparent_(True)
        self._window.setTitleVisibility_(NSWindowTitleHidden)
        self._window.setFrame_display_(frame, False)
        self._window.setReleasedWhenClosed_(False)
        self._window.center()
        self._window.setDelegate_(self)

        root = self._window.contentView()
        self._content_height = root.bounds().size.height
        self._title_height = self._window.frame().size.height - self._content_height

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
        switcher.show(self)
        self._window.makeKeyAndOrderFront_(None)
        NSApp.activateIgnoringOtherApps_(True)

    @objc.python_method
    def showMicTest(self):
        if self._step < _PERMISSIONS:
            self._show_step(_PERMISSIONS)
        if self._permissions is not None and self._permissions.access.mic == Mic.ALLOWED:
            self._permissions.testClicked_(None)

    @objc.python_method
    def show_permissions(self, *, shortcut_failed=False):
        """Restore only missing grants, including on a migrated Beta install."""
        self._permissions_only = True
        self._shortcut_failed = shortcut_failed
        for dot in self._dots:
            dot.setHidden_(True)
        self._show_step(_PERMISSIONS)
        self._window.center()
        self.show()

    @objc.python_method
    def show_replay(self):
        """Show the tour again to someone who is already set up."""
        self._steps = _REPLAY_STEPS
        while len(self._dots) > len(self._steps):
            self._dots.pop().removeFromSuperview()
        self._show_step(_WELCOME)
        self._window.center()
        self.show()

    def windowDidBecomeKey_(self, notification):
        if self._permissions is not None and not self._finished:
            self._update_permission_status()

    def windowWillClose_(self, notification):
        if self._permissions is not None:
            self._permissions.close()
        if self._permission_timer:
            self._permission_timer.invalidate()
            self._permission_timer = None
        if (self._step == _READY or self._steps is _REPLAY_STEPS) and not self._finished:
            # Setup is done. The red button means "got it", not "quit".
            self._finished = True
            switcher.hide(self)
            self._window.setDelegate_(None)
            callback, self._on_complete = self._on_complete, None
            callback()
            return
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

        if icon is not None:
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
        self._stack = stack
        return stack

    @objc.python_method
    def _fit_content(self):
        """Grow for long translations; never let text reach the footer."""
        self._stack.layoutSubtreeIfNeeded()
        needed = self._stack.fittingSize().height
        self._fit_step(max(_HEIGHT, needed + self._title_height + _FOOTER_H + 52))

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
        if self._permissions is not None:
            self._permissions.close()
        self._step = step
        self._update_dots()

        # Clear content area + drop stale per-step control references.
        for sub in list(self._content_area.subviews()):
            sub.removeFromSuperview()
        self._lang_popup = None
        self._shortcut_field = None
        self._ptt_shortcut_field = None
        self._mode_hint_label = None
        self._demo = None
        self._permissions = None

        if self._permission_timer:
            self._permission_timer.invalidate()
            self._permission_timer = None

        builders = {
            _WELCOME: self._build_welcome,
            _PERMISSIONS: self._build_permissions,
            _HOTKEY: self._build_hotkey,
            _MODEL: self._build_model,
            _READY: self._build_ready,
        }
        builders[step]()
        self._fit_content()
        self._update_buttons()

    def _update_dots(self):
        n = len(self._dots)
        current = self._steps.index(self._step)
        widths = [22 if i == current else 7 for i in range(n)]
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
            if i == current:
                color = accent
            elif i < current:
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
        self._back_btn.setHidden_(
            self._step in (_WELCOME, _READY) or self._permissions_only)
        self._back_btn.setTitle_(t("common.back"))

        labels = {
            _WELCOME: t("common.get_started"),
            _PERMISSIONS: t("common.next"),
            _HOTKEY: t("common.next"),
            _MODEL: t("common.next"),
            _READY: t("common.done"),
        }
        title = labels[self._step]
        enabled = True
        if self._step == _PERMISSIONS:
            access = self._permissions.access
            enabled = access.mic == Mic.ALLOWED
            if enabled and access.control != Control.ALLOWED:
                title = label("open_settings")
            elif self._permissions_only:
                title = t("common.retry" if self._shortcut_failed else "common.done")
        elif self._step == _MODEL:
            action = self._model_action()
            if action == "download":
                title = t("common.download")
            elif action == "retry":
                title = t("common.retry")
            enabled = action is not None
        self._next_btn.setTitle_(title)
        self._next_btn.setHidden_(self._step == _PERMISSIONS and not enabled)
        self._next_btn.setEnabled_(enabled)
        self._layout_footer()

    @objc.typedSelector(b"v@:@")
    def backClicked_(self, sender):
        if self._step > _WELCOME and not self._permissions_only:
            self._show_step(self._steps[self._steps.index(self._step) - 1])

    @objc.typedSelector(b"v@:@")
    def nextClicked_(self, sender):
        if self._finished:
            return
        if self._step == _PERMISSIONS:
            self._update_permission_status()
            if self._finished or self._permissions.access.mic != Mic.ALLOWED:
                return
            if not self._permissions.access.ready:
                self._permissions.controlClicked_(sender)
                return
            if self._permissions_only:
                self._finish()
                return
        if self._step == _READY:
            self._finish()
            return
        if self._step != _MODEL:
            self._show_step(self._steps[self._steps.index(self._step) + 1])
            return
        action = self._model_action()
        if action == "download":
            self.downloadClicked_(sender)
        elif action == "retry":
            self._retry_btn.sendAction_to_(self._retry_btn.action(), self)
        elif action == "done":
            self._prefs.onboarding_completed = True
            self._prefs.tour_version = TOUR_VERSION
            self._show_step(_READY)

    def _finish(self):
        if self._finished:
            return
        self._finished = True
        if self._permissions is not None:
            self._permissions.close()
        if self._permission_timer:
            self._permission_timer.invalidate()
            self._permission_timer = None
        self._window.setDelegate_(None)
        self._window.close()
        switcher.hide(self)
        callback, self._on_complete = self._on_complete, None
        callback()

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

        features, _ = self._card([
            self._feature("any", "text.cursor", NSColor.systemBlueColor()),
            self._feature("private", "lock.fill", NSColor.systemGreenColor()),
            self._feature("language", "globe", NSColor.systemOrangeColor()),
        ])
        cards = [features]
        if self._steps is not _REPLAY_STEPS:  # Settings owns the language by then
            section, _ = self._card(
                [form.row(t("onboarding.language.title"), self._lang_popup)]
            )
            cards.append(section)
        stack = self._build_step(
            self._app_icon(76),
            APP_NAME,
            t("onboarding.welcome.subtitle"),
            cards,
            title_size=28,
        )
        stack.setCustomSpacing_afterView_(14.0, features)

    @objc.python_method
    def _feature(self, key, symbol, color):
        limit = _CONTENT_W - 72
        return form.row(
            "", title_view=form.wrapping_label(tour(key), limit, size=13, secondary=False),
            subtitle_view=form.wrapping_label(tour(key + ".sub"), limit), icon=(symbol, color))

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

    # --- Step 3: Permissions ---

    @objc.python_method
    def _fit_step(self, height):
        frame = self._window.frame()
        if abs(frame.size.height - height) < 1:
            return
        frame.origin.y += frame.size.height - height
        frame.size.height = height
        self._window.setFrame_display_(frame, False)
        self._content_height = self._window.contentView().bounds().size.height
        self._content_area.setFrame_(NSMakeRect(
            0, _FOOTER_H, _WIDTH, self._content_height - _FOOTER_H - 32))
        self._update_dots()

    def _build_permissions(self):
        self._permissions = PermissionPanel.alloc().init().build(
            self, _CONTENT_W, shortcut_failed=self._shortcut_failed)
        self._build_step(
            self._header_icon(_STEP_SYMBOLS[_PERMISSIONS]),
            t("onboarding.permissions.title"), None, [self._permissions.view])
        self._update_permission_status()
        self._permission_timer = NSTimer.scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_(
            1.0, self, "pollPermissions:", None, True)

    @objc.python_method
    def _update_permission_status(self, *, force=False):
        if self._permissions is None or self._finished:
            return
        before = self._permissions.access
        if not self._permissions.refresh(force=force):
            return
        if (self._permissions_only and not self._shortcut_failed and before is not None
                and not self._permissions.testing()
                and not before.ready and self._permissions.access.ready):
            # A returning user should be able to dictate straight away.
            self._finish()
            return
        if (before is not None and before.control != Control.ALLOWED
                and self._permissions.access.control == Control.ALLOWED
                and self._window.isVisible()):
            self.show()  # done in System Settings; carry on here
        self._fit_content()
        self._update_buttons()

    @objc.typedSelector(b"v@:@")
    def permissionChanged_(self, panel):
        if panel is self._permissions:
            self._update_permission_status(force=True)

    @objc.typedSelector(b"v@:@")
    def pollPermissions_(self, timer):
        if self._step == _PERMISSIONS:
            self._update_permission_status()

    # --- Step 2: How it works, recording mode + hotkey ---

    def _build_hotkey(self):
        # One way to record, so there is nothing to choose here. Settings has
        # the other mode, and a mode picked there earlier is kept.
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
            [form.row(t("settings.shortcut.title"), keys)],
            footnote=" ",
        )
        self._demo = DictationDemo.alloc().init().build()
        stack = self._build_step(
            None, tour("how"), tour("how.sub"), [self._demo, section])
        stack.setCustomSpacing_afterView_(14.0, self._demo)
        self._apply_onboarding_mode_ui()

    def _apply_onboarding_mode_ui(self):
        hold = self._prefs.recording_mode == "hold"
        if self._shortcut_field is not None:
            self._shortcut_field.setHidden_(hold)
        if self._ptt_shortcut_field is not None:
            self._ptt_shortcut_field.setHidden_(not hold)
        if self._mode_hint_label is not None:
            hint = tour("hands_free") if hold else t("settings.recording.toggle_hint")
            if get_locale() == "ko" and not hold:
                key = self._shortcut_field.stringValue()
                keys = "Option과 스페이스 바를 함께" if key == "⌥ Option  Space" else f"{key} 키를"
                hint = f"{keys} 누르면 녹음이 시작됩니다.\n한 번 더 누르면 녹음이 끝납니다."
            self._mode_hint_label.setStringValue_(hint)
        if self._demo is not None:
            self._demo.set_keys(hold, self._active_key())

    @objc.python_method
    def _active_key(self):
        """The recording shortcut by name, e.g. "⌥ Right Option"."""
        hold = self._prefs.recording_mode == "hold"
        if self._shortcut_field is not None:
            field = self._ptt_shortcut_field if hold else self._shortcut_field
            return str(field.stringValue())
        keys = ("ptt_hotkey_keycode", "ptt_hotkey_modifiers") if hold else (
            "hotkey_keycode", "hotkey_modifiers")
        field = (ShortcutField.alloc()
                 .initWithFrame_preferences_keycodeKey_modifiersKey_allowModifierOnly_(
                     NSMakeRect(0, 0, 100, 24), self._prefs, *keys, hold))
        field.show_key_names = True
        field._update_display()
        return str(field.stringValue())

    # --- Step 6: Ready ---

    def _build_ready(self):
        hold = self._prefs.recording_mode == "hold"
        subtitle = tour("ready.hold" if hold else "ready.press", key=self._active_key())
        section, _ = self._card(
            [self._feature("menu_bar", "menubar.rectangle", NSColor.systemBlueColor())])
        self._build_step(
            self._header_icon(_STEP_SYMBOLS[_READY]), tour("ready"), subtitle, [section])

    @objc.typedSelector(b"v@:@")
    def changeShortcut_(self, sender):
        if self._prefs.recording_mode == "hold":
            self._ptt_shortcut_field.startCapture()
        else:
            self._shortcut_field.startCapture()

    # --- Step 4: Model Download ---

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
            self._size_label.setStringValue_("")
            self._progress_label.setHidden_(False)
            self._progress_label.setStringValue_(t("onboarding.model.ready"))
            return
        # Already on this Mac, or on its way: nothing to ask for or wait on.
        if self._model_busy:
            self._show_model_progress()
            return
        if transcriber.is_model_cached(self._prefs.model_id):
            self.downloadClicked_(None)
            self._size_label.setStringValue_("")
            self._progress_label.setStringValue_(t("onboarding.model.loading"))
            return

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
        self._show_model_progress()
        self._model_busy = True
        threading.Thread(target=self._do_download, daemon=True).start()

    @objc.python_method
    def _show_model_progress(self):
        self._download_btn.setHidden_(True)
        self._retry_btn.setHidden_(True)
        self._error_label.setHidden_(True)
        self._progress_bar.setHidden_(False)
        self._progress_bar.setIndeterminate_(True)
        self._progress_bar.startAnimation_(None)
        self._progress_label.setHidden_(False)
        self._progress_label.setStringValue_(t("onboarding.model.downloading"))
        self._update_buttons()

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
        self._model_busy = False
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
        self._model_busy = False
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
        self._model_busy = True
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
        self._model_busy = False
        self._load_retries = 0
        self._progress_bar.setIndeterminate_(False)
        self._progress_bar.stopAnimation_(None)
        self._progress_bar.setDoubleValue_(100.0)
        self._progress_label.setStringValue_(t("onboarding.model.ready"))
        self._update_buttons()
