"""Settings window for hotkey, microphone, permissions, and launch at login.

Laid out like macOS System Settings: a toolbar of panes, each pane a stack of
grouped cards (see scrivo.form). The window resizes to fit the selected pane.
"""

import objc
from scrivo.recovery import wording
from scrivo.preferences import CLICK_PASTE_OPTIONS
import ApplicationServices
import AVFoundation
import os
import re
import threading
import time
from Foundation import NSOperationQueue

from AppKit import (
    NSObject,
    NSMakeRect,
    NSWindow,
    NSWindowStyleMaskTitled,
    NSWindowStyleMaskClosable,
    NSBackingStoreBuffered,
    NSTextField,
    NSTokenField,
    NSImageView,
    NSStackView,
    NSFont,
    NSFontWeightBold,
    NSFontWeightSemibold,
    NSLayoutAttributeCenterX,
    NSLayoutAttributeLeading,
    NSPopUpButton,
    NSColor,
    NSApp,
    NSAlert,
    NSAlertFirstButtonReturn,
    NSWorkspace,
    NSSlider,
    NSOpenPanel,
    NSMenuItem,
    NSToolbar,
    NSToolbarItem,
    NSToolbarDisplayModeIconAndLabel,
    NSWindowToolbarStylePreference,
    NSImage,
    NSView,
    NSControlSizeSmall,
    NSLineBreakByTruncatingMiddle,
)
from Foundation import NSArray, NSLog, NSURL, NSTimer

from scrivo import __version__, form, launch_at_login, release_check, sounds, transcriber, updater
from scrivo.audio_devices import (
    get_default_input_device,
    list_input_devices,
    resolve_input_device,
)
from scrivo.locales import t, SUPPORTED_LANGUAGES
from scrivo.widgets import ShortcutField, format_shortcut, active_shortcut


PANE_W = form.COLUMN_W + 2 * form.SIDE_INSET
POPUP_W = 240.0

# Idle-unload choices in minutes; 0 keeps the model resident.
IDLE_UNLOAD_CHOICES = (0, 1, 5, 10, 30, 60)

_TAB_GENERAL = "general"
_TAB_AUDIO = "audio"
_TAB_LANGUAGE = "language"
_TAB_MODEL = "model"
_TAB_ABOUT = "about"
_TAB_IDS = [_TAB_GENERAL, _TAB_AUDIO, _TAB_LANGUAGE, _TAB_MODEL, _TAB_ABOUT]
_TAB_ICONS = {
    _TAB_GENERAL: "gearshape",
    _TAB_AUDIO: "speaker.wave.2",
    _TAB_LANGUAGE: "globe",
    _TAB_MODEL: "cpu",
    _TAB_ABOUT: "info.circle",
}

GITHUB_URL = "https://github.com/As-ra-i/scrivo"
LICENSE_URL = GITHUB_URL + "/blob/main/LICENSE"
ORIGINAL_URL = "https://github.com/shaircast/vvrite"
# With automatic checks on, opening About refreshes a result older than this.
RECHECK_SECONDS = 3600


def split_words(text):
    """"MLX, Qwen,  iOS" -> ["MLX", "Qwen", "iOS"] (same parsing as the model prompt)."""
    return [w.strip() for w in str(text or "").split(",") if w.strip()]


def join_words(words):
    return ", ".join(str(w).strip() for w in (words or []) if str(w).strip())


def model_display_name(model_id):
    """"mlx-community/Qwen3-ASR-1.7B-8bit" -> "Qwen3-ASR 1.7B"."""
    name = os.path.basename(str(model_id).rstrip("/"))
    match = re.match(r"(.+?)-(\d+(?:\.\d+)?[BM])(?:-.*)?$", name)
    if match:
        return f"{match.group(1)} {match.group(2)}"
    return name


def _fixed_width(view, width):
    view.setTranslatesAutoresizingMaskIntoConstraints_(False)
    view.widthAnchor().constraintEqualToConstant_(width).setActive_(True)
    return view


def _popup(target, action, width=POPUP_W):
    popup = NSPopUpButton.alloc().initWithFrame_pullsDown_(
        NSMakeRect(0, 0, width, 24), False
    )
    popup.setTarget_(target)
    popup.setAction_(action)
    return _fixed_width(popup, width)


def _keycap(field):
    field.setTranslatesAutoresizingMaskIntoConstraints_(False)
    return field


def _format_checked(timestamp):
    """Local "Today 00:41"-style time, in the UI language."""
    from Foundation import NSDate, NSDateFormatter, NSLocale
    from scrivo.locales import get_locale

    formatter = NSDateFormatter.alloc().init()
    formatter.setLocale_(NSLocale.localeWithLocaleIdentifier_(get_locale()))
    formatter.setDateStyle_(1)  # short
    formatter.setTimeStyle_(1)
    formatter.setDoesRelativeDateFormatting_(True)
    return formatter.stringFromDate_(NSDate.dateWithTimeIntervalSince1970_(timestamp))


class SettingsWindowController(NSObject):
    def initWithPreferences_(self, prefs):
        self = objc.super(SettingsWindowController, self).init()
        if self is None:
            return None
        self._prefs = prefs
        self._window = None
        self._panes = {}
        self._current_tab = _TAB_GENERAL
        self._permission_timer = None
        self._acc_status = None
        self._mic_status = None
        self._acc_button = None
        self._mic_button = None
        self._mode_segmented = None
        self._mode_hotkey_label = None
        self._mode_hint = None
        self._shortcut_field = None
        self._ptt_shortcut_field = None
        self._retract_checkbox = None
        self._retract_shortcut_field = None
        self._retract_change_btn = None
        self._mic_popup = None
        self._mic_device_ids = [None]
        self._mic_request = None
        self._login_checkbox = None
        self._update_checkbox = None
        self._custom_words_field = None
        self._start_sound_popup = None
        self._stop_sound_popup = None
        self._start_volume_slider = None
        self._stop_volume_slider = None
        self._start_volume_label = None
        self._stop_volume_label = None
        self._ui_lang_popup = None
        self._asr_lang_popup = None
        self._idle_popup = None
        self._model_status = None
        self._model_status_dot = None
        self._model_status_text = None
        self._latest_value = None
        self._update_status = None
        self._update_status_text = None
        self._checking = False
        self._build_window()
        return self

    def _build_window(self):
        self._window = NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
            NSMakeRect(0, 0, PANE_W, 300),
            NSWindowStyleMaskTitled | NSWindowStyleMaskClosable,
            NSBackingStoreBuffered,
            False,
        )
        self._window.setTitle_(t("settings.title"))
        self._window.setReleasedWhenClosed_(False)
        self._window.setDelegate_(self)

        builders = {
            _TAB_GENERAL: self._build_general_tab,
            _TAB_AUDIO: self._build_audio_tab,
            _TAB_LANGUAGE: self._build_language_tab,
            _TAB_MODEL: self._build_model_tab,
            _TAB_ABOUT: self._build_about_tab,
        }
        for tab_id in _TAB_IDS:
            self._panes[tab_id] = builders[tab_id]()

        # Toolbar: System-Settings style (centered icon + label tabs).
        toolbar = NSToolbar.alloc().initWithIdentifier_("ScrivoSettingsToolbar")
        toolbar.setDelegate_(self)
        toolbar.setDisplayMode_(NSToolbarDisplayModeIconAndLabel)
        toolbar.setAllowsUserCustomization_(False)
        toolbar.setSelectedItemIdentifier_(_TAB_GENERAL)
        self._window.setToolbar_(toolbar)
        try:
            self._window.setToolbarStyle_(NSWindowToolbarStylePreference)
        except Exception:
            pass

        # Initial dynamic states
        self._apply_recording_mode_ui()
        self._update_permissions()
        self._refresh_login_checkbox()
        self._refresh_retract_controls()

        self._select_tab(_TAB_GENERAL, animate=False)
        self._window.center()

    # --- Pane switching ---

    @objc.python_method
    def _tab_label(self, tab_id):
        return t(f"settings.tabs.{tab_id}")

    @objc.python_method
    def _pane_height(self, pane):
        pane.layoutSubtreeIfNeeded()
        return pane.fittingSize().height

    @objc.python_method
    def _select_tab(self, tab_id, animate=True):
        self._current_tab = tab_id
        pane = self._panes[tab_id]
        self._window.setTitle_(self._tab_label(tab_id))
        self._window.toolbar().setSelectedItemIdentifier_(tab_id)
        self._window.setContentView_(pane)
        if tab_id == _TAB_MODEL:
            self._refresh_model_status()
        elif tab_id == _TAB_ABOUT:
            self._refresh_release_if_stale()
        self._fit_window(animate)

    @objc.python_method
    def _fit_window(self, animate=True):
        """Resize the window to the current pane, keeping its top edge fixed."""
        pane = self._panes[self._current_tab]
        height = self._pane_height(pane)
        frame = self._window.frame()
        content = self._window.contentRectForFrameRect_(frame)
        new_content = NSMakeRect(content.origin.x, content.origin.y, PANE_W, height)
        new_frame = self._window.frameRectForContentRect_(new_content)
        new_frame.origin.y = frame.origin.y + frame.size.height - new_frame.size.height
        self._window.setFrame_display_animate_(
            new_frame, True, bool(animate and self._window.isVisible())
        )

    @objc.python_method
    def _make_pane(self, sections):
        pane = form.pane(sections)
        pane.setTranslatesAutoresizingMaskIntoConstraints_(True)
        return form.apply_layout_direction(pane)

    # --- Tab builders ---

    @objc.python_method
    def _build_general_tab(self):
        # Dictation: how recording starts, and the key that starts it.
        self._mode_segmented = form.mode_picker(self)
        self._mode_segmented.setSelectedSegment_(
            1 if self._prefs.recording_mode == "hold" else 0
        )

        self._shortcut_field = _keycap(
            ShortcutField.alloc().initWithFrame_preferences_(
                NSMakeRect(0, 0, 100, 24), self._prefs
            )
        )
        self._shortcut_field._on_change = self._update_hotkey_display
        self._ptt_shortcut_field = _keycap(
            ShortcutField.alloc()
            .initWithFrame_preferences_keycodeKey_modifiersKey_allowModifierOnly_(
                NSMakeRect(0, 0, 100, 24),
                self._prefs,
                "ptt_hotkey_keycode",
                "ptt_hotkey_modifiers",
                True,
            )
        )
        self._ptt_shortcut_field._on_change = self._update_hotkey_display
        # Only one of the two keycaps is visible; a stack drops the hidden one
        # from layout so the visible keycap stays flush with the trailing edge.
        keys = form.hstack([self._shortcut_field, self._ptt_shortcut_field])

        self._mode_hotkey_label = form.label(t("settings.shortcut.title"))
        dictation, self._mode_hint = form.section(
            t("settings.recording.title"),
            [
                form.row(t("settings.recording.mode"), self._mode_segmented,
                         icon=("keyboard", NSColor.systemBlueColor())),
                form.row(None, keys, title_view=self._mode_hotkey_label,
                         icon=("command", NSColor.systemIndigoColor())),
            ],
            footnote=t("settings.recording.toggle_hint"),
        )

        # Pasting: click-to-paste for held text, and undoing the last paste.
        self._click_paste_popup = _popup(self, "clickPasteChanged:", width=100.0)
        for seconds in CLICK_PASTE_OPTIONS:
            self._click_paste_popup.addItemWithTitle_(
                t("settings.paste.seconds", seconds=seconds) if seconds
                else t("settings.paste.off"))
        self._click_paste_popup.selectItemAtIndex_(
            CLICK_PASTE_OPTIONS.index(self._prefs.click_paste_seconds))

        self._retract_checkbox = form.switch(
            self, "retractShortcutToggled:",
            self._prefs.retract_last_dictation_enabled,
        )
        self._retract_shortcut_field = _keycap(
            ShortcutField.alloc().initWithFrame_preferences_keycodeKey_modifiersKey_(
                NSMakeRect(0, 0, 100, 24),
                self._prefs,
                "retract_hotkey_keycode",
                "retract_hotkey_modifiers",
            )
        )
        paste, _ = form.section(
            t("settings.paste.title"),
            [
                form.row(t("settings.paste.click"), self._click_paste_popup,
                         subtitle=t("settings.paste.click_hint"),
                         icon=("cursorarrow.click", NSColor.systemGreenColor())),
                form.row(t("settings.correction.enable"), self._retract_checkbox,
                         subtitle=t("settings.correction.hint"),
                         icon=("arrow.uturn.backward", NSColor.systemOrangeColor())),
                form.row(t("settings.shortcut.title"), self._retract_shortcut_field,
                         icon=("command", NSColor.systemGrayColor())),
            ],
        )

        self._login_checkbox = form.switch(
            self, "loginToggled:", self._prefs.launch_at_login
        )
        startup, _ = form.section(
            t("settings.startup.title"),
            [form.row(t("settings.login.title"), self._login_checkbox,
                      icon=("power", NSColor.systemGrayColor()))],
        )
        return self._make_pane([dictation, paste, startup])

    @objc.python_method
    def _build_audio_tab(self):
        self._mic_popup = _popup(self, "micChanged:", width=240.0)
        self._mic_popup.addItemWithTitle_(t("common.system_default"))
        self._mic_popup.setEnabled_(False)
        microphone, _ = form.section(
            t("settings.microphone.title"),
            [form.row(t("settings.microphone.input"), self._mic_popup,
                      icon=("mic.fill", NSColor.systemRedColor()))],
        )

        self._start_sound_popup = self._build_sound_control(
            self._prefs.start_volume, "startSoundChanged:", "startVolumeChanged:", "start"
        )
        self._stop_sound_popup = self._build_sound_control(
            self._prefs.stop_volume, "stopSoundChanged:", "stopVolumeChanged:", "stop"
        )
        sound, _ = form.section(
            t("settings.sound.cues"),
            [
                form.row(t("settings.sound.start"), self._sound_row_controls["start"],
                         icon=("speaker.wave.2.fill", NSColor.systemPinkColor())),
                form.row(t("settings.sound.stop"), self._sound_row_controls["stop"],
                         icon=("speaker.wave.2.fill", NSColor.systemPurpleColor())),
            ],
            footnote=t("settings.sound.hint"),
        )
        self._populate_sounds()
        return self._make_pane([microphone, sound])

    @objc.python_method
    def _build_sound_control(self, volume, sound_action, volume_action, which):
        """Sound picker, play button and volume slider as one trailing control."""
        popup = _popup(self, sound_action, width=140.0)
        play = form.round_icon_button(
            "play.fill", self,
            "playStartSound:" if which == "start" else "playStopSound:",
            t("settings.sound.play"),
        )

        slider = NSSlider.sliderWithValue_minValue_maxValue_target_action_(
            int(volume * 100), 0, 100, self, volume_action
        )
        slider.setControlSize_(NSControlSizeSmall)
        slider.setContinuous_(True)
        _fixed_width(slider, 110.0)

        controls = form.hstack([popup, play, slider], spacing=10.0)

        if not hasattr(self, "_sound_row_controls") or self._sound_row_controls is None:
            self._sound_row_controls = {}
        self._sound_row_controls[which] = controls
        if which == "start":
            self._start_volume_slider = slider
        else:
            self._stop_volume_slider = slider
        return popup

    @objc.python_method
    def _build_language_tab(self):
        self._ui_lang_popup = _popup(self, "uiLanguageChanged:", width=170.0)
        self._ui_lang_popup.addItemWithTitle_(t("common.system_default"))
        for code, native_name in SUPPORTED_LANGUAGES:
            self._ui_lang_popup.addItemWithTitle_(native_name)
        current_ui = self._prefs.ui_language
        selected = 0
        if current_ui is not None:
            for i, (code, _) in enumerate(SUPPORTED_LANGUAGES):
                if code == current_ui:
                    selected = i + 1
                    break
        self._ui_lang_popup.selectItemAtIndex_(selected)

        self._asr_lang_popup = _popup(self, "asrLanguageChanged:", width=170.0)
        self._asr_lang_popup.addItemWithTitle_(t("common.automatic"))
        for code, native_name in SUPPORTED_LANGUAGES:
            self._asr_lang_popup.addItemWithTitle_(native_name)
        current_asr = self._prefs.asr_language
        selected = 0
        if current_asr != "auto":
            for i, (code, _) in enumerate(SUPPORTED_LANGUAGES):
                if code == current_asr:
                    selected = i + 1
                    break
        self._asr_lang_popup.selectItemAtIndex_(selected)

        language, _ = form.section(
            t("settings.language.title"),
            [
                form.row(t("settings.language.ui_language"), self._ui_lang_popup,
                         icon=("globe", NSColor.systemBlueColor())),
                form.row(t("settings.language.asr_language"), self._asr_lang_popup,
                         subtitle=t("settings.language.asr_hint"),
                         icon=("waveform", NSColor.systemTealColor())),
            ],
        )

        self._custom_words_field = NSTokenField.alloc().initWithFrame_(
            NSMakeRect(0, 0, 200, 24)
        )
        self._custom_words_field.setTranslatesAutoresizingMaskIntoConstraints_(False)
        self._custom_words_field.setObjectValue_(split_words(self._prefs.custom_words))
        self._custom_words_field.setPlaceholderString_(t("settings.custom_words.placeholder"))
        self._custom_words_field.setBordered_(False)
        self._custom_words_field.setDrawsBackground_(False)
        self._custom_words_field.setFocusRingType_(1)  # NSFocusRingTypeNone
        self._custom_words_field.setFont_(NSFont.systemFontOfSize_(13.0))
        self._custom_words_field.cell().setWraps_(True)
        self._custom_words_field.setPreferredMaxLayoutWidth_(form.COLUMN_W - 2 * form.ROW_PAD_X)
        self._custom_words_field.setDelegate_(self)
        words, _ = form.section(
            t("settings.custom_words.title"),
            [form.full_row(self._custom_words_field, pad_y=11.0)],
            footnote=t("settings.custom_words.hint"),
        )
        return self._make_pane([language, words])

    @objc.python_method
    def _permission_row(self, title, subtitle, action, icon):
        """Row showing a green status when granted, or an Allow button."""
        status, _, _ = form.status_label(
            t("onboarding.permissions.granted"), NSColor.systemGreenColor()
        )
        button = form.capsule(t("onboarding.permissions.allow"), self, action, "tint")
        button.setTranslatesAutoresizingMaskIntoConstraints_(False)

        trailing = form.hstack([status, button], spacing=8.0)
        return form.row(title, trailing, subtitle=subtitle, icon=icon), status, button

    @objc.python_method
    def _build_model_tab(self):
        model_title = model_display_name(self._prefs.model_id)
        self._model_status, self._model_status_dot, self._model_status_text = \
            form.status_label("", NSColor.systemGreenColor())
        model_row = form.row(
            model_title, self._model_status,
            subtitle=t("settings.model.local"),
            icon=("cpu", NSColor.systemIndigoColor()),
        )
        model_row.setToolTip_(str(self._prefs.model_id))

        self._idle_popup = _popup(self, "idleUnloadChanged:", width=120.0)
        current_idle = self._prefs.idle_unload_minutes
        selected = 0
        for i, minutes in enumerate(IDLE_UNLOAD_CHOICES):
            if minutes == 0:
                self._idle_popup.addItemWithTitle_(t("settings.model.idle_never"))
            else:
                self._idle_popup.addItemWithTitle_(
                    t("settings.model.idle_minutes", minutes=minutes)
                )
            if minutes == current_idle:
                selected = i
        self._idle_popup.selectItemAtIndex_(selected)
        model, _ = form.section(
            t("settings.model.section"),
            [
                model_row,
                form.row(t("settings.model.idle_unload"), self._idle_popup,
                         subtitle=t("settings.model.idle_hint"),
                         icon=("memorychip", NSColor.systemGreenColor())),
            ],
        )

        acc_row, self._acc_status, self._acc_button = self._permission_row(
            t("onboarding.permissions.accessibility"),
            t("onboarding.permissions.accessibility_desc"),
            "openAccessibility:",
            ("hand.raised.fill", NSColor.systemBlueColor()),
        )
        mic_row, self._mic_status, self._mic_button = self._permission_row(
            t("onboarding.permissions.microphone"),
            t("onboarding.permissions.microphone_desc"),
            "openMicrophonePrivacy:",
            ("mic.fill", NSColor.systemRedColor()),
        )
        permissions, _ = form.section(
            t("settings.permissions.title"),
            [acc_row, mic_row],
            footnote=t("settings.permissions.hint"),
        )
        return self._make_pane([model, permissions])

    @objc.python_method
    def _build_about_tab(self):
        icon = NSImageView.alloc().init()
        icon.setTranslatesAutoresizingMaskIntoConstraints_(False)
        icon.setImage_(NSApp.applicationIconImage())
        icon.setImageScaling_(3)  # NSImageScaleProportionallyUpOrDown
        icon.widthAnchor().constraintEqualToConstant_(76.0).setActive_(True)
        icon.heightAnchor().constraintEqualToConstant_(76.0).setActive_(True)
        name = form.label("Scrivo", size=20.0, weight=NSFontWeightBold)
        tagline = form.label(t("settings.about.tagline"), size=12.0, secondary=True)
        header = NSStackView.stackViewWithViews_([icon, name, tagline])
        header.setTranslatesAutoresizingMaskIntoConstraints_(False)
        header.setOrientation_(1)  # vertical
        header.setAlignment_(NSLayoutAttributeCenterX)
        header.setSpacing_(4.0)
        header.setCustomSpacing_afterView_(8.0, icon)

        # Current vs latest version, side by side.
        self._latest_value = form.label("-", size=22.0, weight=NSFontWeightSemibold)
        columns = []
        for caption, value in (
            (t("settings.about.current_version"),
             form.label(__version__, size=22.0, weight=NSFontWeightSemibold)),
            (t("settings.about.latest_version"), self._latest_value),
        ):
            column = NSStackView.stackViewWithViews_(
                [form.label(caption, size=11.0, secondary=True), value]
            )
            column.setTranslatesAutoresizingMaskIntoConstraints_(False)
            column.setOrientation_(1)
            column.setAlignment_(NSLayoutAttributeLeading)
            column.setSpacing_(2.0)
            columns.append(column)
        versions = form.hstack(columns, spacing=0.0)
        versions.setDistribution_(1)  # NSStackViewDistributionFillEqually
        versions_row = form.full_row(versions, pad_y=12.0)

        self._update_status, self._update_status_dot, self._update_status_text = \
            form.status_label("", NSColor.secondaryLabelColor())
        self._checked_label = form.label("", size=11.0, secondary=True)
        self._check_button = form.capsule(t("settings.about.check_now"), self, "checkNow:", small=True)
        self._notes_button = form.capsule(t("settings.about.release_notes"), self, "openReleaseNotes:", small=True)
        self._install_button = form.capsule(t("settings.about.update"), self, "installUpdate:", "primary", small=True)
        actions = form.hstack(
            [self._checked_label, self._check_button, self._notes_button, self._install_button],
            spacing=8.0,
        )
        status_row = form.row(None, actions, title_view=self._update_status)
        update, _ = form.section(t("settings.about.updates"), [versions_row, status_row])

        self._update_checkbox = form.switch(
            self, "updateCheckToggled:", self._auto_update_check_enabled()
        )
        auto, _ = form.section(None, [form.row(
            t("settings.about.auto_check"), self._update_checkbox,
            subtitle=t("settings.about.auto_check_hint"),
            icon=("arrow.clockwise", NSColor.systemBlueColor()),
        )])

        links = form.hstack([
            form.link_button("GitHub", self, "openRepository:"),
            form.link_button(t("settings.about.license"), self, "openLicense:"),
            form.link_button(t("settings.about.original"), self, "openOriginal:"),
        ], spacing=16.0)

        pane = self._make_pane([header, update, auto, links])
        pane.setCustomSpacing_afterView_(14.0, auto)
        self._show_release(release_check.last_result())
        return pane

    # --- Toolbar delegate ---

    def toolbarAllowedItemIdentifiers_(self, toolbar):
        return list(_TAB_IDS)

    def toolbarDefaultItemIdentifiers_(self, toolbar):
        return list(_TAB_IDS)

    def toolbarSelectableItemIdentifiers_(self, toolbar):
        return list(_TAB_IDS)

    def toolbar_itemForItemIdentifier_willBeInsertedIntoToolbar_(
        self, toolbar, identifier, flag
    ):
        item = NSToolbarItem.alloc().initWithItemIdentifier_(identifier)
        item.setLabel_(self._tab_label(identifier))
        image = NSImage.imageWithSystemSymbolName_accessibilityDescription_(
            _TAB_ICONS.get(identifier, "gearshape"), None
        )
        if image is not None:
            item.setImage_(image)
        item.setTarget_(self)
        item.setAction_("tabSelected:")
        return item

    @objc.typedSelector(b"v@:@")
    def tabSelected_(self, sender):
        identifier = str(sender.itemIdentifier())
        if identifier in self._panes and identifier != self._current_tab:
            self._select_tab(identifier)

    # --- Recording mode ---

    @objc.typedSelector(b"v@:@")
    def clickPasteChanged_(self, sender):
        self._prefs.click_paste_seconds = CLICK_PASTE_OPTIONS[sender.indexOfSelectedItem()]

    @objc.typedSelector(b"v@:@")
    def recordingModeChanged_(self, sender):
        mode = "hold" if sender.selectedSegment() == 1 else "toggle"
        self._prefs.recording_mode = mode
        self._apply_recording_mode_ui()
        self._update_hotkey_display()

    def _apply_recording_mode_ui(self):
        hold = self._prefs.recording_mode == "hold"
        if self._mode_segmented is not None:
            self._mode_segmented.setSelectedSegment_(1 if hold else 0)
        if self._shortcut_field is not None:
            self._shortcut_field.setHidden_(hold)
        if self._ptt_shortcut_field is not None:
            self._ptt_shortcut_field.setHidden_(not hold)
        if self._mode_hotkey_label is not None:
            self._mode_hotkey_label.setStringValue_(
                t("settings.recording.ptt_shortcut") if hold
                else t("settings.recording.toggle_shortcut")
            )
        if self._mode_hint is not None:
            self._mode_hint.setStringValue_(
                t("settings.recording.ptt_hint") if hold
                else t("settings.recording.toggle_hint")
            )
        # The two hints differ in length; refit so the pane never clips.
        if self._window is not None and self._current_tab == _TAB_GENERAL \
                and self._window.contentView() is self._panes.get(_TAB_GENERAL):
            self._fit_window()

    def _populate_sounds(self):
        """Populate both sound dropdowns with system sounds + Custom option."""
        system_sounds = [*sounds.CUES, *sounds.list_system_sounds()]
        for popup, pref_value in [
            (self._start_sound_popup, self._prefs.sound_start),
            (self._stop_sound_popup, self._prefs.sound_stop),
        ]:
            popup.removeAllItems()
            for name in system_sounds:
                popup.addItemWithTitle_(name)
            popup.menu().addItem_(NSMenuItem.separatorItem())
            popup.addItemWithTitle_(t("settings.sound.custom"))

            # Select current value
            if sounds.is_custom_path(pref_value):
                filename = os.path.basename(pref_value)
                if filename:  # guard against empty/malformed paths
                    popup.insertItemWithTitle_atIndex_(filename, len(system_sounds))
                    popup.selectItemAtIndex_(len(system_sounds))
            else:
                idx = popup.indexOfItemWithTitle_(pref_value)
                if idx >= 0:
                    popup.selectItemAtIndex_(idx)

    def _populate_mics(self):
        if self._mic_request is not None:
            return
        request = self._mic_request = object()

        def scan():
            with objc.autorelease_pool():
                try:
                    devices = list_input_devices()
                    default_device = get_default_input_device(devices)
                except Exception as exc:
                    NSLog(f"Scrivo microphone scan failed: {exc}")
                    devices, default_device = None, None

                def finish():
                    if self._mic_request is not request:
                        return
                    self._mic_request = None
                    if devices is not None:
                        self._apply_mics(devices, default_device)

                NSOperationQueue.mainQueue().addOperationWithBlock_(finish)

        threading.Thread(target=scan, daemon=True).start()

    @objc.python_method
    def _apply_mics(self, devices, default_device):
        self._mic_popup.setEnabled_(True)
        self._mic_popup.removeAllItems()
        default_label = t("common.system_default")
        if default_device is not None:
            default_label = f"{t('common.system_default')} ({default_device.name})"
        self._mic_popup.addItemWithTitle_(default_label)

        self._mic_device_ids = [None]
        current = self._prefs.mic_device
        selected_idx = 0
        selected_device = resolve_input_device(current, devices)

        for device in devices:
            self._mic_popup.addItemWithTitle_(device.display_name)
            self._mic_device_ids.append(device.device_id)
            if selected_device is not None and selected_device.device_id == device.device_id:
                selected_idx = self._mic_popup.numberOfItems() - 1

        self._mic_popup.selectItemAtIndex_(selected_idx)

    def _update_permissions(self):
        trusted = bool(ApplicationServices.AXIsProcessTrusted())
        mic_authorized = AVFoundation.AVCaptureDevice.authorizationStatusForMediaType_(
            AVFoundation.AVMediaTypeAudio
        ) == 3  # AVAuthorizationStatusAuthorized
        for granted, status, button in (
            (trusted, self._acc_status, self._acc_button),
            (mic_authorized, self._mic_status, self._mic_button),
        ):
            if status is not None:
                status.setHidden_(not granted)
            if button is not None:
                button.setHidden_(granted)

    def showWindow_(self, sender):
        self._populate_mics()
        self._populate_sounds()
        self._refresh_model_status()
        self._window.makeKeyAndOrderFront_(sender)
        NSApp.activateIgnoringOtherApps_(True)
        if self._permission_timer is not None:
            self._permission_timer.invalidate()
        self._permission_timer = NSTimer.scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_(
            2.0, self, "pollPermissions:", None, True
        )

    def window(self):
        return self._window

    def windowWillClose_(self, notification):
        self._mic_request = None
        self._save_custom_words()
        if self._permission_timer:
            self._permission_timer.invalidate()
            self._permission_timer = None

    def _save_custom_words(self):
        if self._custom_words_field is None:
            return
        words = self._custom_words_field.objectValue()
        if isinstance(words, (list, tuple, NSArray)):
            self._prefs.custom_words = join_words(words)
        else:
            self._prefs.custom_words = join_words(split_words(self._custom_words_field.stringValue()))

    @objc.typedSelector(b"v@:@")
    def pollPermissions_(self, timer):
        self._update_permissions()

    def _update_hotkey_display(self):
        delegate = NSApp.delegate()
        if delegate and delegate._status_bar:
            hotkey_str = format_shortcut(*active_shortcut(self._prefs))
            delegate._status_bar.setHotkeyDisplay_(hotkey_str)

    @objc.typedSelector(b"v@:@")
    def changeShortcut_(self, sender):
        if self._prefs.recording_mode == "hold":
            self._ptt_shortcut_field.startCapture()
        else:
            self._shortcut_field.startCapture()

    @objc.typedSelector(b"v@:@")
    def changeRetractShortcut_(self, sender):
        self._retract_shortcut_field.startCapture()

    @objc.typedSelector(b"v@:@")
    def retractShortcutToggled_(self, sender):
        self._prefs.retract_last_dictation_enabled = sender.state() == 1
        self._refresh_retract_controls()

    @objc.typedSelector(b"v@:@")
    def micChanged_(self, sender):
        index = sender.indexOfSelectedItem()
        if index <= 0:
            self._prefs.mic_device = None
        else:
            self._prefs.mic_device = self._mic_device_ids[index]

    @objc.typedSelector(b"v@:@")
    def uiLanguageChanged_(self, sender):
        index = sender.indexOfSelectedItem()
        if index == 0:
            self._prefs.ui_language = None
        else:
            code = SUPPORTED_LANGUAGES[index - 1][0]
            self._prefs.ui_language = code

        # Show restart dialog
        alert = NSAlert.alloc().init()
        alert.setMessageText_(t("settings.language.restart_message"))
        alert.addButtonWithTitle_(t("settings.language.restart_now"))
        alert.addButtonWithTitle_(t("common.later"))
        response = alert.runModal()

        # Close this window and invalidate cached settings window
        self._window.close()
        from AppKit import NSApp
        delegate = NSApp.delegate()
        if hasattr(delegate, 'invalidateSettingsWindow'):
            delegate.invalidateSettingsWindow()

        if response == NSAlertFirstButtonReturn:
            # Restart the app
            import subprocess
            from Foundation import NSBundle
            bundle = NSBundle.mainBundle().bundlePath()
            subprocess.Popen(["/usr/bin/open", "-n", bundle])
            NSApp.terminate_(None)

    @objc.typedSelector(b"v@:@")
    def idleUnloadChanged_(self, sender):
        index = sender.indexOfSelectedItem()
        if 0 <= index < len(IDLE_UNLOAD_CHOICES):
            self._prefs.idle_unload_minutes = IDLE_UNLOAD_CHOICES[index]
        delegate = NSApp.delegate()
        if hasattr(delegate, "idleUnloadChanged"):
            delegate.idleUnloadChanged()

    @objc.typedSelector(b"v@:@")
    def asrLanguageChanged_(self, sender):
        index = sender.indexOfSelectedItem()
        if index == 0:
            self._prefs.asr_language = "auto"
        else:
            code = SUPPORTED_LANGUAGES[index - 1][0]
            self._prefs.asr_language = code

    @objc.typedSelector(b"v@:@")
    def loginToggled_(self, sender):
        enabled = sender.state() == 1
        try:
            actual_state = launch_at_login.set_enabled(enabled)
            self._prefs.launch_at_login = actual_state
        except launch_at_login.LaunchAtLoginError as e:
            NSLog(f"Launch at login toggle failed: {e}")
            self._show_launch_at_login_error(str(e))
        finally:
            self._refresh_login_checkbox()

    @objc.typedSelector(b"v@:@")
    def updateCheckToggled_(self, sender):
        enabled = sender.state() == 1
        delegate = NSApp.delegate()
        if hasattr(delegate, "setAutoUpdateCheckEnabled"):
            delegate.setAutoUpdateCheckEnabled(enabled)
        else:
            self._prefs.auto_update_check = enabled

    def _auto_update_check_enabled(self) -> bool:
        delegate = NSApp.delegate()
        if hasattr(delegate, "autoUpdateCheckEnabled"):
            enabled = delegate.autoUpdateCheckEnabled()
            if enabled is not None:
                return bool(enabled)
        return bool(self._prefs.auto_update_check)

    def controlTextDidEndEditing_(self, notification):
        field = notification.object()
        if field == self._custom_words_field:
            self._save_custom_words()

    @objc.typedSelector(b"v@:@")
    def openAccessibility_(self, sender):
        url = NSURL.URLWithString_(
            "x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility"
        )
        NSWorkspace.sharedWorkspace().openURL_(url)

    @objc.typedSelector(b"v@:@")
    def openMicrophonePrivacy_(self, sender):
        url = NSURL.URLWithString_(
            "x-apple.systempreferences:com.apple.preference.security?Privacy_Microphone"
        )
        NSWorkspace.sharedWorkspace().openURL_(url)

    def _refresh_login_checkbox(self):
        if self._login_checkbox is None:
            return

        support_error = launch_at_login.support_error()
        if support_error:
            self._login_checkbox.setEnabled_(False)
            self._login_checkbox.setState_(1 if self._prefs.launch_at_login else 0)
            return

        self._login_checkbox.setEnabled_(True)
        actual_state = launch_at_login.is_registered()
        self._prefs.launch_at_login = actual_state
        self._login_checkbox.setState_(1 if actual_state else 0)

    def _refresh_retract_controls(self):
        enabled = bool(self._prefs.retract_last_dictation_enabled)
        if self._retract_checkbox is not None:
            self._retract_checkbox.setState_(1 if enabled else 0)
        if self._retract_shortcut_field is not None:
            self._retract_shortcut_field.setEnabled_(enabled)
        if self._retract_change_btn is not None:
            self._retract_change_btn.setEnabled_(enabled)
        if not enabled and self._retract_shortcut_field is not None:
            self._retract_shortcut_field.setToolTip_(None)
        elif self._retract_shortcut_field is not None:
            self._retract_shortcut_field.setToolTip_(t("widgets.record_hint"))

    @objc.typedSelector(b"v@:@")
    def startSoundChanged_(self, sender):
        title = sender.titleOfSelectedItem()
        if title == t("settings.sound.custom"):
            self.performSelector_withObject_afterDelay_(
                "openStartCustomSoundPanel:", None, 0.0
            )
            return
        # If re-selecting the custom file entry, keep the full path
        current = self._prefs.sound_start
        if sounds.is_custom_path(current) and os.path.basename(current) == title:
            sounds.play(current, self._prefs.start_volume)
            return
        self._prefs.sound_start = title
        sounds.play(title, self._prefs.start_volume)

    @objc.typedSelector(b"v@:@")
    def stopSoundChanged_(self, sender):
        title = sender.titleOfSelectedItem()
        if title == t("settings.sound.custom"):
            self.performSelector_withObject_afterDelay_(
                "openStopCustomSoundPanel:", None, 0.0
            )
            return
        # If re-selecting the custom file entry, keep the full path
        current = self._prefs.sound_stop
        if sounds.is_custom_path(current) and os.path.basename(current) == title:
            sounds.play(current, self._prefs.stop_volume)
            return
        self._prefs.sound_stop = title
        sounds.play(title, self._prefs.stop_volume)

    @objc.typedSelector(b"v@:@")
    def startVolumeChanged_(self, sender):
        vol = sender.intValue() / 100.0
        self._prefs.start_volume = vol
        if self._start_volume_label is not None:
            self._start_volume_label.setStringValue_(f"{sender.intValue()}%")
        # Play preview only on mouse-up (NSEventTypeLeftMouseUp == 2)
        event = NSApp.currentEvent()
        if event and event.type() == 2:
            sounds.play(self._prefs.sound_start, vol)

    @objc.typedSelector(b"v@:@")
    def stopVolumeChanged_(self, sender):
        vol = sender.intValue() / 100.0
        self._prefs.stop_volume = vol
        if self._stop_volume_label is not None:
            self._stop_volume_label.setStringValue_(f"{sender.intValue()}%")
        # Play preview only on mouse-up (NSEventTypeLeftMouseUp == 2)
        event = NSApp.currentEvent()
        if event and event.type() == 2:
            sounds.play(self._prefs.sound_stop, vol)

    def _open_custom_sound_panel(self, for_start: bool):
        NSApp.activateIgnoringOtherApps_(True)
        if self._window is not None:
            self._window.makeKeyAndOrderFront_(None)

        panel = NSOpenPanel.openPanel()
        panel.setAllowedFileTypes_(["aiff", "wav", "mp3", "m4a", "caf"])
        panel.setCanChooseFiles_(True)
        panel.setCanChooseDirectories_(False)
        panel.setAllowsMultipleSelection_(False)
        panel.setTitle_(t("settings.sound.choose_file"))

        if self._window is not None:
            panel.beginSheetModalForWindow_completionHandler_(
                self._window,
                lambda response: self._handle_custom_sound_panel_result(
                    response, panel, for_start
                ),
            )
            return

        self._handle_custom_sound_panel_result(panel.runModal(), panel, for_start)

    def _handle_custom_sound_panel_result(self, response, panel, for_start: bool):
        if response == 1:  # NSModalResponseOK
            path = str(panel.URL().path())
            if for_start:
                self._prefs.sound_start = path
                sounds.play(path, self._prefs.start_volume)
            else:
                self._prefs.sound_stop = path
                sounds.play(path, self._prefs.stop_volume)

        # Rebuild the popup in both the success and cancel paths so it reflects
        # the persisted selection rather than the transient "Custom..." item.
        self._populate_sounds()

    @objc.typedSelector(b"v@:@")
    def openStartCustomSoundPanel_(self, _sender):
        self._open_custom_sound_panel(True)

    @objc.typedSelector(b"v@:@")
    def openStopCustomSoundPanel_(self, _sender):
        self._open_custom_sound_panel(False)

    # --- Sound preview ---

    @objc.typedSelector(b"v@:@")
    def playStartSound_(self, _sender):
        sounds.play(self._prefs.sound_start, self._prefs.start_volume)

    @objc.typedSelector(b"v@:@")
    def playStopSound_(self, _sender):
        sounds.play(self._prefs.sound_stop, self._prefs.stop_volume)

    # --- Model ---

    @objc.python_method
    def _refresh_model_status(self):
        if self._model_status_text is None:
            return
        if transcriber.is_model_loaded():
            text, color = t("settings.model.ready"), NSColor.systemGreenColor()
        else:
            text, color = t("settings.model.resting"), NSColor.secondaryLabelColor()
        self._model_status_text.setStringValue_(text)
        self._model_status_text.setTextColor_(color)
        self._model_status_dot.setContentTintColor_(color)

    # --- About and updates ---

    @objc.python_method
    def _refresh_release_if_stale(self):
        if self._checking or not self._auto_update_check_enabled():
            return
        last = release_check.last_result()
        if last is None or time.time() - last.checked_at > RECHECK_SECONDS:
            self._start_release_check()

    @objc.python_method
    def _start_release_check(self):
        self._checking = True
        self._show_release(release_check.last_result())
        release_check.check_in_background(self._release_check_done)

    @objc.python_method
    def _release_check_done(self, result):
        self._checking = False
        self._show_release(result)

    @objc.python_method
    def _show_release(self, result):
        if self._update_status_text is None:
            return
        newer = result is not None and result.status == release_check.STATUS_NEWER
        if self._checking:
            text, color = t("settings.about.checking"), NSColor.secondaryLabelColor()
        elif result is None:
            text, color = t("settings.about.not_checked"), NSColor.secondaryLabelColor()
        elif result.status == release_check.STATUS_CURRENT:
            text, color = t("settings.about.up_to_date"), NSColor.systemGreenColor()
        elif newer:
            text, color = t("settings.about.available"), NSColor.controlAccentColor()
        else:
            text, color = t("settings.about.unknown"), NSColor.systemOrangeColor()
        self._update_status_text.setStringValue_(text)
        self._update_status_text.setTextColor_(color)
        self._update_status_dot.setContentTintColor_(color)

        latest = result.latest if result is not None and result.latest else "-"
        self._latest_value.setStringValue_(latest)
        self._latest_value.setTextColor_(
            NSColor.controlAccentColor() if newer else NSColor.labelColor()
        )
        self._checked_label.setStringValue_(
            t("settings.about.checked_at", time=_format_checked(result.checked_at))
            if result is not None and not self._checking and not newer else ""
        )
        self._checked_label.setHidden_(newer)
        self._check_button.setHidden_(newer)
        self._check_button.setEnabled_(not self._checking)
        self._notes_button.setHidden_(not newer)
        self._install_button.setHidden_(not newer)

    @objc.typedSelector(b"v@:@")
    def checkNow_(self, _sender):
        if not self._checking:
            self._start_release_check()

    @objc.typedSelector(b"v@:@")
    def installUpdate_(self, _sender):
        delegate = NSApp.delegate()
        if hasattr(delegate, "checkForUpdates"):
            delegate.checkForUpdates()
        else:
            self._open_url(updater.REPOSITORY_RELEASES_URL)

    @objc.typedSelector(b"v@:@")
    def openReleaseNotes_(self, _sender):
        self._open_url(updater.REPOSITORY_RELEASES_URL)

    @objc.typedSelector(b"v@:@")
    def openRepository_(self, _sender):
        self._open_url(GITHUB_URL)

    @objc.typedSelector(b"v@:@")
    def openLicense_(self, _sender):
        self._open_url(LICENSE_URL)

    @objc.typedSelector(b"v@:@")
    def openOriginal_(self, _sender):
        self._open_url(ORIGINAL_URL)

    @objc.python_method
    def _open_url(self, url):
        NSWorkspace.sharedWorkspace().openURL_(NSURL.URLWithString_(url))

    def _show_launch_at_login_error(self, message):
        alert = NSAlert.alloc().init()
        alert.setMessageText_(t("settings.login.error"))
        alert.setInformativeText_(message)
        alert.runModal()
