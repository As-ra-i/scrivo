"""The same consent steps in first run, permission recovery, and Settings."""

from pathlib import Path

import objc
from AppKit import (
    NSColor, NSFont, NSFontWeightSemibold, NSMakeRect, NSObject, NSStackView, NSLayoutAttributeCenterX,
    NSTextAlignmentCenter, NSUserInterfaceLayoutOrientationVertical,
)

from scrivo import APP_NAME, form, permissions, system_labels
from scrivo.locales import t
from scrivo.mic_card import MicrophoneCard
from scrivo.permission_guide import PermissionGuide
from scrivo.permissions import Control, Mic, Pane, label
from scrivo.tour_labels import tour
from scrivo.widgets import AppBundleDragView, packaged_app_bundle_path


class PermissionPanel(NSObject):
    @objc.python_method
    def build(self, target, width, *, settings=False, shortcut_failed=False):
        self._settings = settings
        self._shortcut_failed = shortcut_failed
        self._width = width
        self._manual = None
        self._show_guide = False
        self._requesting = False
        self._prefs = target._prefs
        self._companion = self._test_card = None
        self.access = None
        self.pane = permissions.control_pane()
        self.path = packaged_app_bundle_path()
        self._file = Path(self.path).name if self.path else APP_NAME + ".app"
        self.mic_row, self.mic_status, self.mic_text, self.mic_button = self._row(
            label("microphone"), label("microphone_desc"), "microphoneClicked:",
            ("mic.fill", NSColor.systemRedColor()))
        (self.control_row, self.control_status, self.control_text,
         self.control_button) = self._row(
            label(self.pane.value), label("accessibility_desc"), "controlClicked:",
            ("hand.raised.fill", NSColor.systemBlueColor()))

        self.control_dot = self.control_status.arrangedSubviews()[0]

        self.section, _ = form.section(
            t("settings.permissions.title") if settings else None,
            [self.mic_row, self.control_row], width=width,
            footnote=t("settings.permissions.hint") if settings else None)
        self.view = NSStackView.alloc().init()
        self.view.setTranslatesAutoresizingMaskIntoConstraints_(False)
        self.view.setOrientation_(NSUserInterfaceLayoutOrientationVertical)
        self.view.setAlignment_(NSLayoutAttributeCenterX)
        self.view.setSpacing_(8.0)
        self.view.addArrangedSubview_(self.section)
        self.view.widthAnchor().constraintEqualToConstant_(width).setActive_(True)

        # The one thing to do on this macOS version. From 27.3 that is a choice
        # between two buttons, in the words of the System Settings dialog.
        route = tour("switch", app=APP_NAME)
        if self.pane == Pane.OVERRIDE:
            names = system_labels.current()
            route = tour("panel.hint", override=names["override"], choose_apps=names["choose_apps"])
        self.route = form.wrapping_label(route, width - 12, size=13, secondary=False)
        self.route.setFont_(NSFont.systemFontOfSize_weight_(13, NSFontWeightSemibold))
        self.route.setAlignment_(NSTextAlignmentCenter)
        self.view.addArrangedSubview_(self.route)
        self.note = form.wrapping_label("", width - 12, size=12.5)
        self.note.setAlignment_(NSTextAlignmentCenter)
        self.note.widthAnchor().constraintEqualToConstant_(width - 12).setActive_(True)
        self.view.addArrangedSubview_(self.note)
        self.view.setCustomSpacing_afterView_(16, self.section)
        self.view.setCustomSpacing_afterView_(5, self.route)

        # Dragging onto the old list is not the 27.3 consent flow.
        self.drag = None
        if self.path and self.pane == Pane.ACCESSIBILITY:
            self.drag = AppBundleDragView.alloc().initWithFrame_bundlePath_accessibilityLabel_(
                NSMakeRect(0, 0, width, 44), self.path, label("drag_hint"))
            self.drag.setTranslatesAutoresizingMaskIntoConstraints_(False)
            self.drag.widthAnchor().constraintEqualToConstant_(width).setActive_(True)
            self.drag.heightAnchor().constraintEqualToConstant_(44).setActive_(True)
            self.view.addArrangedSubview_(self.drag)

        self.guide = form.link_button(label("help"), self, "guideClicked:")
        self._help_text = self.guide.attributedTitle()
        self._close_text = form.link_button(t("common.dismiss"), self, "guideClicked:").attributedTitle()
        self.view.addArrangedSubview_(self.guide)
        self._target = objc.WeakRef(target)
        return self

    @objc.python_method
    def _row(self, title, subtitle, action, icon):
        status, _, text = form.status_label(label("granted"), NSColor.systemGreenColor())
        button = form.capsule(label("open_settings"), self, action, "tint")
        button.setTranslatesAutoresizingMaskIntoConstraints_(False)
        button.setContentCompressionResistancePriority_forOrientation_(1000, 0)
        items = [status, button]
        if action == "microphoneClicked:":
            self.test = form.link_button(label("test"), self, "testClicked:")
            items.append(self.test)
        trailing = form.hstack(items, spacing=8)
        trailing.setContentCompressionResistancePriority_forOrientation_(1000, 0)
        limit = self._width - (186 if self._settings else 148)
        heading = form.wrapping_label(title, limit, size=13, secondary=False)
        row = form.row("", trailing, title_view=heading,
                       subtitle_view=form.wrapping_label(subtitle, limit),
                       icon=icon if self._settings else None)
        row.heightAnchor().constraintGreaterThanOrEqualToConstant_(52).setActive_(True)
        return row, status, text, button

    @objc.python_method
    def refresh(self, *, force=False):
        access = permissions.read()
        if access == self.access and not force:
            return False
        self.access = access
        missing = access.control == Control.MISSING
        selected = access.control == Control.SELECTED
        override = self.pane == Pane.OVERRIDE
        mic_ok = access.mic == Mic.ALLOWED
        if self._test_card is not None:
            self._test_card.refresh()
        if self._companion is not None:
            if missing or selected:
                # A wrong turn is spotted here, while System Settings is open.
                self._companion.update(fixing=selected)
            elif not self._show_guide:
                self._companion.window.close()
        if ((self._manual == "microphone" and mic_ok)
                or (self._manual == "control" and access.control == Control.ALLOWED)):
            self._manual = None

        self.mic_status.setHidden_(not mic_ok)
        self.test.setHidden_(not mic_ok)
        self.mic_button.setHidden_(mic_ok or access.mic == Mic.RESTRICTED)
        self.mic_button.setEnabled_(not self._requesting)
        self.mic_button.setTitle_(label("allow" if access.mic == Mic.NEW else "open_settings"))
        self.mic_button.setAccessibilityLabel_(f'{label("microphone")} · {self.mic_button.title()}')
        self.control_status.setHidden_(missing or self._shortcut_failed)
        self.control_text.setStringValue_(tour("fix.status") if selected else label("granted"))
        color = NSColor.systemOrangeColor() if selected else NSColor.systemGreenColor()
        self.control_text.setTextColor_(color)
        self.control_dot.setContentTintColor_(color)
        self.control_button.setHidden_(
            not (((missing or selected) and (self._settings or not mic_ok))
                 or self._shortcut_failed or self._show_guide))
        self.control_button.setTitle_(label("open_settings"))
        self.control_button.setAccessibilityLabel_(
            f'{label(self.pane.value)} · {self.control_button.title()}')

        guide = missing or selected or self._show_guide or self._shortcut_failed
        notes = []
        if self._manual:
            pane_name = "microphone" if self._manual == "microphone" else self.pane.value
            notes.append(label("privacy") + " → " + label(pane_name))
        if selected:
            notes.append(tour("fix.text", app=APP_NAME,
                              choose_apps=system_labels.current()["choose_apps"]))
        elif self._shortcut_failed and not missing:
            notes.append(label("shortcut_retry"))
            if override:
                notes.append(tour("input_monitoring", app=APP_NAME))
        self.route.setHidden_(not (missing or self._show_guide))
        if missing:
            notes.append(tour("guide.why"))
        if access.mic == Mic.RESTRICTED:
            notes.append(label("restricted"))
        elif access.mic == Mic.DENIED:
            notes.extend([label("privacy") + " → " + label("microphone"), label("settings_hint")])
        self.note.setStringValue_("\n".join(dict.fromkeys(notes)))
        self.note.setHidden_(not notes)
        if self.drag is not None:
            self.drag.setHidden_(not guide)
        self.guide.setHidden_(not self._settings or missing or selected)
        self.guide.setAttributedTitle_(self._close_text if self._show_guide else self._help_text)
        return True

    @objc.python_method
    def _changed(self):
        target = self._target()
        if target is not None:
            target.permissionChanged_(self)

    @objc.typedSelector(b"v@:@")
    def guideClicked_(self, sender):
        self._show_guide = not self._show_guide
        if self._show_guide:
            self._show_steps()
        else:
            self.close()
        self._changed()

    @objc.python_method
    def close(self):
        if self._companion is not None:
            self._companion.window.close()
        if self._test_card is not None:
            self._test_card.hide()

    @objc.python_method
    def testing(self):
        return self._test_card is not None and self._test_card.sheet is not None

    @objc.python_method
    def _show_steps(self):
        if self._companion is None:
            self._companion = PermissionGuide.alloc().init().build(
                self.pane, self.path, self._file)
        self._companion.show(
            self.view.window(), fixing=permissions.read().control == Control.SELECTED)

    @objc.typedSelector(b"v@:@")
    def testClicked_(self, _):
        if self._test_card is None:
            self._test_card = MicrophoneCard.alloc().init().build(self._prefs, 344)
        self._test_card.present(self.view.window())

    @objc.typedSelector(b"v@:@")
    def controlClicked_(self, sender):
        self._show_steps()
        self._manual = None if permissions.open_control() else "control"
        self._changed()

    @objc.typedSelector(b"v@:@")
    def microphoneClicked_(self, sender):
        if self._requesting:
            return
        state = permissions.microphone()
        self._requesting = state == Mic.NEW

        def finished():
            self._requesting = False
            self._changed()

        self._manual = None if permissions.open_microphone(state, finished) else "microphone"
        self._changed()
