"""Menu bar status item and dropdown menu.

Keep dictation and a microphone check accessible if a global shortcut
can't start. Holding Option reveals device and memory details.
"""

import objc
from AppKit import (
    NSObject,
    NSStatusBar,
    NSVariableStatusItemLength,
    NSMenu,
    NSMenuItem,
    NSImage,
    NSTimer,
    NSEventTrackingRunLoopMode,
    NSEvent,
    NSEventModifierFlagOption,
    NSColor,
    NSImageSymbolConfiguration,
    NSBezierPath,
)
from Foundation import NSRunLoop, NSDefaultRunLoopMode

from scrivo import IS_BETA
from scrivo.locales import t
from scrivo.audio_devices import selected_name
from scrivo.permissions import label
from scrivo.widgets import format_shortcut, active_shortcut

_READY_STATES = {"ready", "idle", "recording", "transcribing"}
_OFFER_DEFAULT = {"no_signal", "no_sound", "quiet", "start_error", "disconnected"}

# Bar heights of the app icon: the spoken name "Scrivo", reduced to seven bars.
BRAND_WAVEFORM = (0.58, 0.32, 0.62, 1.0, 0.46, 0.81, 0.59)


def brand_waveform_image(size=18.0):
    """Template image of the app icon's waveform for the menu bar."""
    gap = size * 0.84 / len(BRAND_WAVEFORM)
    bar = gap * 0.7
    left = (size - gap * len(BRAND_WAVEFORM)) / 2
    tallest = size * 0.78

    def draw(rect):
        NSColor.blackColor().setFill()
        for i, h in enumerate(BRAND_WAVEFORM):
            height = tallest * h
            x = left + gap * (i + 0.5) - bar / 2
            y = (size - height) / 2
            NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(
                ((x, y), (bar, height)), bar / 2, bar / 2
            ).fill()
        return True

    image = NSImage.imageWithSize_flipped_drawingHandler_((size, size), False, draw)
    image.setTemplate_(True)
    return image

# Status dot colour per state; anything not listed (errors) is red.
_STATUS_COLORS = {
    "ready": "systemGreenColor",
    "idle": "systemGreenColor",
    "recording": "systemRedColor",
    "transcribing": "systemOrangeColor",
    "loading_model": "systemOrangeColor",
    "waiting_permissions": "systemYellowColor",
}


class StatusBarController(NSObject):
    def initWithDelegate_(self, delegate):
        self = objc.super(StatusBarController, self).init()
        if self is None:
            return None
        self._delegate = delegate
        self._recording = False
        self._status_key = "ready"
        self._input_issue = None
        self._using_default = False
        self._actual_input = None
        self._hotkey_str = ""
        # Refreshes the memory line once a second while the menu is open.
        self._memory_timer = None
        self._suggestion_menu = None
        self._setup()
        return self

    def _setup(self):
        self._status_item = NSStatusBar.systemStatusBar().statusItemWithLength_(
            NSVariableStatusItemLength
        )
        button = self._status_item.button()
        button.setImage_(self._sf_symbol("exclamationmark.triangle"))
        button.setTitle_("")

        self._menu = NSMenu.alloc().init()

        # Status line; the shortcut hint rides along as its subtitle.
        self._status_menu_item = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(
            "", None, ""
        )
        self._status_menu_item.setEnabled_(False)
        self._menu.addItem_(self._status_menu_item)
        self._switch_input = self._action("switch_default", "useDefault:")

        prefs = self._delegate._prefs
        self._hotkey_str = format_shortcut(*active_shortcut(prefs))
        # Fallback for systems without menu item subtitles (before macOS 14).
        self._hotkey_item = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(
            t("menu.hotkey", hotkey=self._hotkey_str), None, ""
        )
        self._hotkey_item.setEnabled_(False)
        self._hotkey_item.setHidden_(self._supports_subtitles())
        self._menu.addItem_(self._hotkey_item)

        # Detail lines, shown only while Option is held as the menu opens.
        self._mic_item = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(
            t("menu.microphone", microphone=t("common.system_default")), None, ""
        )
        self._mic_item.setEnabled_(False)
        self._menu.addItem_(self._mic_item)
        self.setMicDisplay_(selected_name(prefs.mic_device))

        # Live memory: app footprint and the model's share, refreshed while
        # the menu is open (see menuWillOpen_).
        self._memory_item = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(
            "", None, ""
        )
        self._memory_item.setEnabled_(False)
        self._menu.addItem_(self._memory_item)
        self._set_details_visible(False)
        self._test = self._action("test", "testMic:")
        self._pause = None
        if IS_BETA:
            from scrivo.samples_ui import s
            self._pause = self._menu.addItemWithTitle_action_keyEquivalent_(
                s("pause"), "pauseSamples:", "")
            self._pause.setTarget_(self)
        self.setStatus_("ready")

        self._menu.addItem_(NSMenuItem.separatorItem())

        # Settings
        settings_item = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(
            t("menu.settings"), "openSettings:", ","
        )
        settings_item.setTarget_(self)
        self._menu.addItem_(settings_item)

        self._menu.addItem_(NSMenuItem.separatorItem())

        # Quit
        quit_item = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(
            t("menu.quit"), "terminate:", "q"
        )
        self._menu.addItem_(quit_item)

        self._menu.setDelegate_(self)
        self._status_item.setMenu_(self._menu)

    @objc.python_method
    def _action(self, key, action):
        item = self._menu.addItemWithTitle_action_keyEquivalent_(label(key), action, "")
        item.setTarget_(self)
        return item

    @objc.typedSelector(b"v@:@")
    def testMic_(self, sender):
        self._delegate.showSetupTab("audio")

    @objc.typedSelector(b"v@:@")
    def setInputIssue_(self, key):
        self._input_issue = str(key) if key else None
        self._using_default = False
        self._refresh_status_item()

    @objc.typedSelector(b"v@:@")
    def useDefault_(self, sender):
        if (self._input_issue not in _OFFER_DEFAULT or not self._delegate._prefs.mic_device
                or self._status_key not in ("ready", "idle")):
            return
        if self._delegate.useSystemInput():
            self._input_issue = None
            self._using_default = True
            self.setMicDisplay_(None)
            self._refresh_status_item()

    # --- Live memory line ---

    def _refresh_memory(self):
        from scrivo import memory, transcriber

        total = memory.format_bytes(memory.process_footprint_bytes())
        if transcriber.is_model_loaded():
            title = t(
                "menu.memory",
                total=total,
                model=memory.format_bytes(memory.model_memory_bytes()),
            )
        else:
            title = t("menu.memory_unloaded", total=total)
        self._memory_item.setTitle_(title)

    @objc.typedSelector(b"v@:@")
    def refreshMemory_(self, timer):
        self._refresh_memory()

    @objc.python_method
    def _supports_subtitles(self):
        return NSMenuItem.instancesRespondToSelector_(b"setSubtitle:")

    @objc.python_method
    def _set_details_visible(self, visible):
        self._mic_item.setHidden_(not visible or (bool(self._input_issue) and self._supports_subtitles()))
        self._memory_item.setHidden_(not visible)

    @objc.python_method
    def _refresh_status_item(self):
        item = self._status_menu_item
        recording = self._status_key == "recording"
        idle = self._status_key in ("ready", "idle")
        issue = self._input_issue if idle else None
        self._switch_input.setHidden_(
            not (issue in _OFFER_DEFAULT and self._delegate._prefs.mic_device))
        self._test.setHidden_(recording or self._status_key == "transcribing")
        title = t(f"status.{self._status_key}")
        if issue:
            title = label(issue)
        elif idle and self._using_default:
            title = label("using_default")
        item.setTitle_(title)
        color = getattr(NSColor, _STATUS_COLORS.get(self._status_key, "systemRedColor"))()
        if issue:
            color = NSColor.systemOrangeColor()
        dot = self._sf_symbol("circle.fill")
        if dot is not None:
            config = NSImageSymbolConfiguration.configurationWithPointSize_weight_(7.0, 0.0)
            try:
                config = config.configurationByApplyingConfiguration_(
                    NSImageSymbolConfiguration.configurationWithPaletteColors_([color])
                )
            except AttributeError:
                pass
            item.setImage_(dot.imageWithSymbolConfiguration_(config))
        if self._supports_subtitles():
            prefs = self._delegate._prefs
            if self._status_key == "waiting_permissions":
                item.setSubtitle_(t("onboarding.permissions.title"))
                return
            if issue:
                item.setSubtitle_((self._actual_input if issue in _OFFER_DEFAULT else None)
                                  or label("test"))
                return
            # Read the live shortcut: onboarding can change it without
            # calling setHotkeyDisplay_.
            self._hotkey_str = format_shortcut(*active_shortcut(prefs))
            hold = prefs.recording_mode == "hold"
            hint_key = "menu.hint_hold" if hold else "menu.hint_toggle"
            item.setSubtitle_(t(hint_key, hotkey=self._hotkey_str))

    @objc.typedSelector(b"v@:@")
    def pauseSamples_(self, _sender):
        prefs = self._delegate._prefs
        prefs.samples_paused = not prefs.samples_paused

    def menuWillOpen_(self, menu):
        if self._pause is not None:
            prefs = self._delegate._prefs
            self._pause.setHidden_(not prefs.samples_enabled)
            self._pause.setState_(1 if prefs.samples_paused else 0)
        self._refresh_status_item()
        option_held = bool(NSEvent.modifierFlags() & NSEventModifierFlagOption)
        self._set_details_visible(option_held)
        if self._memory_timer is not None:
            self._memory_timer.invalidate()
            self._memory_timer = None
        if not option_held:
            return
        self._refresh_memory()
        # An open menu runs the run loop in event-tracking mode, where a
        # default-mode timer never fires; register it for both modes explicitly
        # rather than relying on the common-modes set.
        timer = NSTimer.timerWithTimeInterval_target_selector_userInfo_repeats_(
            1.0, self, "refreshMemory:", None, True
        )
        run_loop = NSRunLoop.currentRunLoop()
        run_loop.addTimer_forMode_(timer, NSDefaultRunLoopMode)
        run_loop.addTimer_forMode_(timer, NSEventTrackingRunLoopMode)
        self._memory_timer = timer

    def menuDidClose_(self, menu):
        if self._memory_timer is not None:
            self._memory_timer.invalidate()
            self._memory_timer = None

    def _sf_symbol(self, name):
        return NSImage.imageWithSystemSymbolName_accessibilityDescription_(name, None)

    def _brand_icon(self):
        if getattr(self, "_brand_image", None) is None:
            self._brand_image = brand_waveform_image()
        return self._brand_image

    def _update_icon(self, ready: bool):
        button = self._status_item.button()
        if ready:
            button.setImage_(self._brand_icon())
        else:
            button.setImage_(self._sf_symbol("exclamationmark.triangle"))

    def setStatus_(self, status_key: str):
        """Set status using a key (e.g. 'ready', 'recording'). Translates internally."""
        self._status_key = str(status_key)
        self._refresh_status_item()
        self._update_icon(self._status_key in _READY_STATES)

    def setRecording_(self, recording: bool):
        self._recording = recording

    @objc.python_method
    def show_suggestion(self, pair):
        """A reviewable, non-activating menu item. Never interrupt typing."""
        from scrivo.writing_labels import w
        if self._suggestion_menu is not None:
            self._menu.removeItem_(self._suggestion_menu)
            self._suggestion_menu = None
        button = self._status_item.button()
        button.setTitle_(" +" if pair else "")
        if not pair:
            return
        item = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(
            w("suggest.title" if pair[0] else "suggest.word"), None, "")
        sub = NSMenu.alloc().init()
        sub.addItemWithTitle_action_keyEquivalent_(" → ".join(filter(None, pair)), None, "")
        sub.addItem_(NSMenuItem.separatorItem())
        for label, selector in (("suggest.accept", "approveCorrection:"),
                                ("suggest.dismiss", "dismissCorrection:")):
            option = sub.addItemWithTitle_action_keyEquivalent_(w(label), selector, "")
            option.setTarget_(self._delegate)
            option.setRepresentedObject_(list(pair))
        item.setSubmenu_(sub)
        where = self._menu.indexOfItemWithTarget_andAction_(self, "openSettings:")
        self._menu.insertItem_atIndex_(item, max(0, where))
        self._suggestion_menu = item

    def setDownloadProgress_(self, percent: int):
        """Show download percentage on menu bar button. -1 to clear."""
        button = self._status_item.button()
        if percent < 0:
            button.setTitle_("")
        else:
            button.setTitle_(f"{percent}%")

    def setHotkeyDisplay_(self, hotkey_str: str):
        self._hotkey_str = str(hotkey_str)
        self._hotkey_item.setTitle_(t("menu.hotkey", hotkey=self._hotkey_str))
        self._refresh_status_item()

    def setMicDisplay_(self, device_name: str | None):
        self._actual_input = str(device_name) if device_name else None
        display = device_name or t("common.system_default")
        self._mic_item.setTitle_(t("menu.microphone", microphone=display))

    @objc.typedSelector(b"v@:@")
    def openSettings_(self, sender):
        self._delegate.openSettings()
