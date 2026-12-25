"""Exercise macOS consent without opening a privacy pane or changing a grant."""

import unittest
from unittest.mock import Mock, patch

import AppKit
from scrivo import (locales, main, onboarding, permission_guide, permission_panel, permissions, switcher,
                    settings, system_labels)
from scrivo.permissions import Access, Control, Mic, Pane, label
from scrivo.recovery import Target
from tests.test_writing_preferences import MemoryKey, MemoryPreferences


MISSING = Access(Control.MISSING, Mic.NEW)
ALLOWED = Access(Control.ALLOWED, Mic.ALLOWED)
SELECTED = Access(Control.SELECTED, Mic.ALLOWED)


class PermissionChecks(unittest.TestCase):
    def test_correct_panel_names_before_and_after_split(self):
        cases = [
            ((26, 6, 1), Pane.ACCESSIBILITY),
            ((27, 0, 0), Pane.DEVICE_CONTROL),
            ((27, 2, 3), Pane.DEVICE_CONTROL),
            ((27, 3, 0), Pane.OVERRIDE),
            ((27, 3, 1), Pane.OVERRIDE),
        ]
        with patch.object(permissions, "NSProcessInfo") as os:
            for version, expected in cases:
                os.processInfo().isOperatingSystemAtLeastVersion_.side_effect = (
                    lambda required: version >= required)
                self.assertEqual(permissions.control_pane(), expected)

    def test_check_never_prompts_or_opens_settings(self):
        with (patch.object(permissions, "AX") as ax,
              patch.object(permissions, "_target_keys", return_value=("target", "all")),
              patch.object(permissions, "microphone", return_value=Mic.ALLOWED),
              patch.object(permissions, "NSWorkspace") as workspace):
            ax.kAXTrustedCheckOptionPrompt = "prompt"
            ax.AXIsProcessTrusted.return_value = False
            self.assertEqual(permissions.read(), Access(Control.MISSING, Mic.ALLOWED))
            ax.AXIsProcessTrustedWithOptions.assert_not_called()
            ax.AXIsProcessTrusted.return_value = True
            ax.AXIsProcessTrustedWithOptions.return_value = False
            self.assertEqual(permissions.read(), SELECTED)
            ax.AXIsProcessTrustedWithOptions.assert_called_once_with({"target": "all", "prompt": False})
            self.assertFalse(SELECTED.ready)
            self.assertFalse(permissions.can_control("test.editor"))
            ax.AXIsProcessTrustedWithOptions.assert_called_with({"target": "test.editor", "prompt": False})
            ax.AXIsProcessTrustedWithOptions.return_value = True
            self.assertEqual(permissions.read(), ALLOWED)
            workspace.sharedWorkspace.assert_not_called()

    def test_pre_split_does_not_try_to_load_27_3_symbols(self):
        permissions._target_keys.cache_clear()
        self.addCleanup(permissions._target_keys.cache_clear)
        with (patch.object(permissions, "control_pane", return_value=Pane.DEVICE_CONTROL),
              patch.object(permissions, "objc") as bridge):
            self.assertIsNone(permissions._target_keys())
            self.assertTrue(permissions.can_control("test.editor"))
            bridge.loadBundleVariables.assert_not_called()

    def test_missing_symbols_on_new_system_never_assume_full_access(self):
        with (patch.object(permissions, "control_pane", return_value=Pane.OVERRIDE),
              patch.object(permissions, "_target_keys", return_value=None)):
            self.assertFalse(permissions.can_control("test.editor"))

    def test_27_3_public_symbols_are_available_on_supported_host(self):
        if permissions.control_pane() == Pane.OVERRIDE:
            self.assertTrue(all(permissions._target_keys()))

    def test_user_initiated_control_request_opens_verified_pane_even_without_prompt(self):
        with (patch.object(permissions, "control_pane", return_value=Pane.OVERRIDE),
              patch.object(permissions, "AX") as ax,
              patch.object(permissions, "NSWorkspace") as ws):
            ax.kAXTrustedCheckOptionPrompt = "prompt"
            ax.AXIsProcessTrusted.return_value = False
            ax.AXIsProcessTrustedWithOptions.return_value = False
            workspace = ws.sharedWorkspace.return_value
            workspace.openURL_.return_value = True
            self.assertTrue(permissions.open_control())
            ax.AXIsProcessTrustedWithOptions.assert_called_once_with({"prompt": True})
            self.assertEqual(str(workspace.openURL_.call_args.args[0]),
                             "x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility")
            ax.AXIsProcessTrusted.return_value = True
            self.assertTrue(permissions.open_control())
            self.assertEqual(ax.AXIsProcessTrustedWithOptions.call_count, 1)

    def test_stale_control_entries_are_dropped_only_for_the_installed_app(self):
        with (patch.object(permissions, "NSBundle") as bundle,
              patch.object(permissions.subprocess, "run") as run):
            current = bundle.mainBundle.return_value.bundleIdentifier
            current.return_value = "org.python.python"
            permissions.forget_stale_control()
            run.assert_not_called()
            current.return_value = permissions.APP_BUNDLE_IDENTIFIER
            permissions.forget_stale_control()
            commands = [c.args[0] for c in run.call_args_list]
            self.assertIn(["/usr/bin/tccutil", "reset", "AccessibilityPerTarget",
                           permissions.APP_BUNDLE_IDENTIFIER], commands)
            self.assertFalse({"Microphone", "All"} & {c[2] for c in commands})

    def test_deep_link_fallback_and_manual_path(self):
        with patch.object(permissions, "NSWorkspace") as ws:
            op = ws.sharedWorkspace.return_value.openURL_
            op.side_effect = [False, True, False, False]
            self.assertTrue(permissions._open_privacy("Microphone"))
            self.assertFalse(permissions._open_privacy("Microphone"))
            self.assertTrue(all(str(c.args[0]).endswith("?Privacy_Microphone")
                                for c in op.call_args_list))

    def test_native_microphone_callback_dispatched_to_main_queue(self):
        refresh = Mock()
        with (patch.object(permissions, "AV") as av,
              patch.object(permissions, "NSOperationQueue") as queue,
              patch.object(permissions, "_open_privacy") as show):
            self.assertTrue(permissions.open_microphone(Mic.NEW, refresh))
            request = av.AVCaptureDevice.requestAccessForMediaType_completionHandler_
            request.assert_called_once()
            request.call_args.args[1](False)
            queue.mainQueue().addOperationWithBlock_.assert_called_once_with(refresh)
            show.assert_not_called()
            permissions.open_microphone(Mic.DENIED, refresh)
            show.assert_called_once_with("Microphone")
            permissions.open_microphone(Mic.RESTRICTED, refresh)
            permissions.open_microphone(Mic.ALLOWED, refresh)
            show.assert_called_once()
            request.assert_called_once()

    def test_finder_selects_the_running_app_even_outside_applications(self):
        with patch.object(permissions, "NSWorkspace") as ws:
            show = ws.sharedWorkspace.return_value.activateFileViewerSelectingURLs_
            for path in (None, "/usr/bin/python3", ""):
                permissions.reveal_bundle(path)
            show.assert_not_called()
            path = "/Users/example/Downloads/Scrivo Beta 2.app"
            permissions.reveal_bundle(path)
            self.assertEqual(str(show.call_args.args[0][0].path()), path)

    def test_per_target_denial_retains_dictation_without_touching_clipboard(self):
        target = Target(1, 2, 3, (0, 0), "AXTextArea", bundle_id="test.editor")
        app = Mock()
        with (patch.object(main, "capture", return_value=target),
              patch.object(main, "paste_and_restore") as paste,
              patch.object(permissions, "can_control", return_value=False) as grant):
            main.AppDelegate._deliver(app, "held", target, Mock())
            grant.assert_called_once_with("test.editor")
            paste.assert_not_called()
            app.performSelectorOnMainThread_withObject_waitUntilDone_.assert_called_once_with(
                "holdDictation:", "held", False)


class PermissionWindows(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        AppKit.NSApplication.sharedApplication()

    def setUp(self):
        self.addCleanup(locales.set_locale, locales.get_locale())
        locales.set_locale("ko")
        self.prefs = MemoryPreferences(MemoryKey(), {"ui_language": "ko", "auto_update_check": False})
        self.enterContext(patch.multiple(locales, APP_NAME="Scrivo Beta", IS_BETA=True))
        self.enterContext(patch.object(permission_panel, "APP_NAME", "Scrivo Beta"))
        self.enterContext(patch.object(permission_guide, "APP_NAME", "Scrivo Beta"))
        self.enterContext(patch.object(system_labels, "current", return_value=system_labels.load(["ko"], "")))
        self.enterContext(patch.object(permission_panel, "packaged_app_bundle_path",
                                       return_value="/Applications/Scrivo Beta.app"))
        self.pane = self.enterContext(patch.object(permissions, "control_pane", return_value=Pane.OVERRIDE))
        self.access = self.enterContext(patch.object(permissions, "read", return_value=MISSING))
        self.enterContext(patch.object(permissions, "microphone", return_value=Mic.NEW))
        self.open = self.enterContext(patch.object(permissions, "_open_privacy", return_value=True))
        self.ax = self.enterContext(patch.object(permissions, "AX"))
        self.ax.AXIsProcessTrusted.return_value = False
        self.request = self.enterContext(patch.object(permissions, "open_microphone", return_value=True))
        self.done = Mock()

    def wizard(self, recovery=False, shortcut=False):
        cls = onboarding.OnboardingWindowController
        ctrl = cls.alloc().initWithPreferences_statusBar_onComplete_(self.prefs, Mock(), self.done)
        self.addCleanup(self.close_wizard, ctrl)
        if recovery:
            with patch.object(cls, "show"):
                ctrl.show_permissions(shortcut_failed=shortcut)
        else:
            ctrl._show_step(onboarding._PERMISSIONS)
        return ctrl

    @staticmethod
    def close_wizard(ctrl):
        if ctrl._permission_timer:
            ctrl._permission_timer.invalidate()
        ctrl._window.setDelegate_(None)
        ctrl._window.close()

    @staticmethod
    def click(button):
        assert button.sendAction_to_(button.action(), button.target())

    def test_native_landing_actions_and_version_correct_guide(self):
        ctrl = self.wizard()
        panel = ctrl._permissions
        self.assertFalse(ctrl._next_btn.isEnabled())
        self.assertFalse(panel.route.isHidden())
        self.assertEqual(panel.route.stringValue(),
                         "‘앱 선택’ 말고 ‘시스템 보호 기능 오버라이드’ 버튼을 누르세요.")
        self.assertNotIn("손쉬운 사용", panel.note.stringValue())
        self.assertIsNone(panel.drag)
        self.assertEqual(str(panel.control_button.title()), "설정 열기…")
        self.open.assert_not_called()
        self.request.assert_not_called()
        self.click(panel.control_button)
        self.open.assert_called_once_with("Accessibility")
        self.request.assert_not_called()
        self.ax.AXIsProcessTrustedWithOptions.assert_called_once()
        with patch.object(permissions, "reveal_bundle") as reveal:
            panel._companion.finderClicked_(None)
            reveal.assert_called_once_with("/Applications/Scrivo Beta.app")
        self.assertEqual(ctrl._step, onboarding._PERMISSIONS)
        ctrl.nextClicked_(None)
        self.assertEqual(ctrl._step, onboarding._PERMISSIONS)

    def texts(self, view):
        found = [str(view.stringValue())] if isinstance(view, AppKit.NSTextField) else []
        return found + [text for sub in view.subviews() for text in self.texts(sub)]

    def test_guide_leads_past_choose_apps_and_never_changes_a_grant(self):
        panel = self.wizard()._permissions
        panel._show_steps()
        texts = self.texts(panel._companion.window.contentView())
        order = [texts.index(t) for t in (
            "최근 요청  ›  Scrivo Beta", "시스템 보호 기능 오버라이드", "앱 선택",
            "사용자의 모든 데이터 읽기, 변경, 삭제 및 내보내기", "모든 활동 읽기 및 모니터링",
            "‘시스템 및 앱 보호 기능 오버라이드’ 허용")]
        self.assertEqual(order, sorted(order))
        self.assertEqual(texts.count("확인"), 5)
        self.assertEqual(texts[texts.index("앱 선택") + 1], "파란색이어도 누르지 마세요")
        self.open.assert_not_called()
        self.request.assert_not_called()
        self.ax.AXIsProcessTrustedWithOptions.assert_not_called()
        panel.close()

    def test_choose_apps_mistake_is_caught_while_settings_is_open(self):
        self.access.return_value = Access(Control.MISSING, Mic.ALLOWED)
        ctrl = self.wizard()
        panel = ctrl._permissions
        panel._show_steps()
        guide = panel._companion
        self.access.return_value = SELECTED
        ctrl.pollPermissions_(None)
        self.assertEqual(str(panel.control_text.stringValue()), "다시 설정 필요")
        self.assertIn("목록에서 Scrivo Beta 고르고 ‘−’ 누르기",
                      self.texts(guide.window.contentView()))
        # It must not let the person continue to a shortcut that can't work.
        self.assertEqual(ctrl._next_btn.title(), label("open_settings"))
        ctrl.nextClicked_(None)
        self.assertEqual(ctrl._step, onboarding._PERMISSIONS)
        self.open.assert_called_once_with("Accessibility")
        # Removed from the list, then added the right way.
        self.access.return_value = Access(Control.MISSING, Mic.ALLOWED)
        ctrl.pollPermissions_(None)
        self.assertIn("시스템 설정에서 순서대로 눌러 주세요", self.texts(guide.window.contentView()))
        self.access.return_value = ALLOWED
        ctrl.pollPermissions_(None)
        self.assertFalse(guide.window.isVisible())
        self.assertEqual(ctrl._next_btn.title(), locales.t("common.next"))

    def test_tour_can_be_seen_again_without_setup_or_quitting(self):
        cls = onboarding.OnboardingWindowController
        self.access.return_value = ALLOWED
        for close_early in (False, True):
            self.done.reset_mock()
            ctrl = cls.alloc().initWithPreferences_statusBar_onComplete_(self.prefs, Mock(), self.done)
            self.addCleanup(self.close_wizard, ctrl)
            with patch.object(cls, "show"):
                ctrl.show_replay()
            with patch.object(onboarding, "NSApp") as app:
                self.assertEqual(len(ctrl._dots), 3)
                self.assertNotIn(locales.t("onboarding.language.title"), self.texts(ctrl._content_area))
                seen = [ctrl._step]
                if close_early:
                    ctrl._window.close()
                else:
                    for _ in range(2):
                        ctrl.nextClicked_(None)
                        seen.append(ctrl._step)
                    self.assertEqual(seen, list(onboarding._REPLAY_STEPS))
                    ctrl._show_step(onboarding._READY)
                    ctrl.backClicked_(None)
                    self.assertEqual(ctrl._step, onboarding._HOTKEY)
                    ctrl._show_step(onboarding._READY)
                    ctrl.nextClicked_(None)
                self.done.assert_called_once_with()
                app.terminate_.assert_not_called()
            self.assertFalse(self.prefs.onboarding_completed)

    def test_tour_shows_how_it_works_first_and_ends_ready_without_quitting(self):
        cls = onboarding.OnboardingWindowController
        self.access.return_value = ALLOWED
        ctrl = cls.alloc().initWithPreferences_statusBar_onComplete_(self.prefs, Mock(), self.done)
        self.addCleanup(self.close_wizard, ctrl)
        self.assertIn("어느 앱에서나 받아쓰기", self.texts(ctrl._content_area))
        ctrl.nextClicked_(None)
        self.assertEqual(ctrl._step, onboarding._HOTKEY)
        self.assertIn("누르고 있기\n오른쪽 ⌥", self.texts(ctrl._content_area))
        timer = ctrl._demo._timer
        self.assertNotIn("녹음 방식", self.texts(ctrl._content_area))
        self.assertTrue(any("두 번 누르면" in x for x in self.texts(ctrl._content_area)))
        # A mode chosen in Settings earlier is shown as it is, not replaced.
        self.prefs.recording_mode = "toggle"
        ctrl._show_step(onboarding._HOTKEY)
        self.assertIn("다시 누르기", self.texts(ctrl._content_area))
        ctrl.nextClicked_(None)
        if timer is not None:
            self.assertFalse(timer.isValid())
        ctrl.nextClicked_(None)
        with patch.object(onboarding.transcriber, "is_model_loaded", return_value=True):
            self.assertEqual(ctrl._step, onboarding._MODEL)
            self.assertFalse(self.prefs.onboarding_completed)
            ctrl.nextClicked_(None)
        self.assertEqual(ctrl._step, onboarding._READY)
        self.assertTrue(self.prefs.onboarding_completed)
        self.assertEqual(self.prefs.tour_version, onboarding.TOUR_VERSION)
        self.done.assert_not_called()
        with patch.object(onboarding, "NSApp") as app:
            ctrl.windowWillClose_(None)
            app.terminate_.assert_not_called()
        self.done.assert_called_once_with()

    def test_downloaded_model_loads_once_without_asking(self):
        ctrl = self.wizard()
        with (patch.object(onboarding.transcriber, "is_model_loaded", return_value=False),
              patch.object(onboarding.transcriber, "is_model_cached", return_value=True),
              patch.object(onboarding.threading, "Thread") as thread):
            ctrl._show_step(onboarding._MODEL)
            thread.assert_called_once()
            self.assertFalse(ctrl._next_btn.isEnabled())
            ctrl.backClicked_(None)
            ctrl._show_step(onboarding._MODEL)
            thread.assert_called_once()
            ctrl.modelLoadFailed_("x")
            self.assertTrue(ctrl._next_btn.isEnabled())

    def test_setup_is_in_cmd_tab_and_leaves_it_when_done(self):
        regular = AppKit.NSApplicationActivationPolicyRegular
        accessory = AppKit.NSApplicationActivationPolicyAccessory
        for close in ("finish", "close"):
            with self.subTest(close=close), patch.object(switcher, "NSApp") as app:
                self.done.reset_mock()
                ctrl = self.wizard()
                app.setActivationPolicy_.assert_not_called()
                switcher.show(ctrl)
                app.setActivationPolicy_.assert_called_once_with(regular)
                ctrl._step = onboarding._READY
                ctrl._finish() if close == "finish" else ctrl.windowWillClose_(None)
                app.setActivationPolicy_.assert_called_with(accessory)
                self.done.assert_called_once_with()

    def test_the_last_window_to_close_leaves_cmd_tab(self):
        setup, settings = object(), object()
        with patch.object(switcher, "NSApp") as app:
            switcher.show(setup)
            switcher.show(settings)
            switcher.show(settings)
            switcher.hide(setup)
            app.setActivationPolicy_.assert_called_with(AppKit.NSApplicationActivationPolicyRegular)
            switcher.hide(settings)
            app.setActivationPolicy_.assert_called_with(AppKit.NSApplicationActivationPolicyAccessory)
            app.reset_mock()
            switcher.hide(settings)
            app.setActivationPolicy_.assert_not_called()

    def test_menu_commands_are_translated(self):
        self.addCleanup(locales.set_locale, locales.get_locale())
        for code, _name in locales.SUPPORTED_LANGUAGES:
            if code != "en":
                locales.set_locale(code)
                for title in ("Edit", "Undo", "Redo", "Cut", "Copy", "Paste", "Select All", "Close"):
                    self.assertNotEqual(switcher._word(title), title, code)

    def test_guide_stays_above_system_settings_on_every_space(self):
        panel = self.wizard()._permissions
        panel._show_steps()
        window = panel._companion.window
        self.assertGreater(window.level(), AppKit.NSNormalWindowLevel)
        self.assertFalse(window.hidesOnDeactivate())
        self.assertTrue(window.collectionBehavior() & AppKit.NSWindowCollectionBehaviorCanJoinAllSpaces)

    def test_audio_tab_does_not_start_capture_and_cancels_on_tab_change(self):
        cls = settings.SettingsWindowController
        with (patch.object(cls, "_refresh_login_checkbox"), patch.object(cls, "_refresh_model_status"),
              patch.object(settings.release_check, "last_result", return_value=None),
              patch.object(permissions, "microphone", return_value=Mic.ALLOWED),
              patch("scrivo.mic_card.scan_inputs", return_value=([], None)),
              patch("scrivo.mic_card.MicProbe") as probe):
            ctrl = cls.alloc().initWithPreferences_(self.prefs)
            self.addCleanup(ctrl._window.close)
            ctrl._select_tab("audio", animate=False)
            probe.assert_not_called()
            card = ctrl._mic_card
            card._request = None
            card.button.setEnabled_(True)
            self.click(card.button)
            probe.return_value.start.assert_called_once()
            timer = card._timer
            ctrl._select_tab("general", animate=False)
            self.assertFalse(timer.isValid())
            probe.return_value.stop.assert_called_once()
            self.assertIsNone(card.probe)

    def test_direct_picker_fallback_when_both_links_fail(self):
        ctrl = self.wizard()
        panel = ctrl._permissions
        self.open.return_value = False
        self.click(panel.control_button)
        self.assertIn("시스템 설정 → 개인정보 보호 및 보안 → 시스템 및 앱 보호 기능 오버라이드",
                      panel.note.stringValue())

    def test_microphone_consent_not_stacked_and_rechecked_immediately(self):
        ctrl = self.wizard()
        panel = ctrl._permissions
        self.click(panel.mic_button)
        panel.microphoneClicked_(None)
        self.request.assert_called_once()
        self.assertFalse(panel.mic_button.isEnabled())
        self.ax.AXIsProcessTrustedWithOptions.assert_not_called()
        self.open.assert_not_called()
        self.access.return_value = Access(Control.MISSING, Mic.ALLOWED)
        self.request.call_args.args[1]()
        self.assertTrue(panel.mic_button.isHidden())
        self.assertFalse(panel.mic_status.isHidden())
        self.access.return_value = ALLOWED
        ctrl.windowDidBecomeKey_(None)
        self.assertTrue(ctrl._next_btn.isEnabled())
        self.assertEqual(str(panel.control_text.stringValue()), "허용됨")
        self.assertTrue(panel.route.isHidden())
        timer = ctrl._permission_timer
        ctrl.nextClicked_(None)
        self.assertEqual(ctrl._step, onboarding._MODEL)
        self.assertFalse(timer.isValid())
        self.done.assert_not_called()
        self.assertEqual(ctrl._window.frame().size.height, onboarding._HEIGHT)

    def test_denied_restricted_and_revoked_have_distinct_paths(self):
        self.access.return_value = Access(Control.ALLOWED, Mic.DENIED)
        ctrl = self.wizard()
        panel = ctrl._permissions
        self.assertIn("마이크", panel.note.stringValue())
        self.assertEqual(panel.mic_button.title(), label("open_settings"))
        self.access.return_value = Access(Control.ALLOWED, Mic.RESTRICTED)
        ctrl.pollPermissions_(None)
        self.assertIn("제한", panel.note.stringValue())
        self.assertTrue(panel.mic_button.isHidden())
        self.access.return_value = ALLOWED
        ctrl.windowDidBecomeKey_(None)
        self.assertTrue(ctrl._next_btn.isEnabled())
        self.access.return_value = MISSING
        ctrl.nextClicked_(None)
        self.assertFalse(ctrl._next_btn.isEnabled())
        self.assertEqual(ctrl._step, onboarding._PERMISSIONS)

    def test_migrated_or_returning_user_resumes_once_without_repeating_wizard(self):
        self.prefs.onboarding_completed = True
        ctrl = self.wizard(recovery=True)
        self.assertTrue(ctrl._back_btn.isHidden())
        self.assertTrue(all(dot.isHidden() for dot in ctrl._dots))
        self.assertEqual(ctrl._next_btn.title(), locales.t("common.done"))
        self.assertFalse(ctrl._next_btn.isEnabled())
        timer = ctrl._permission_timer
        self.access.return_value = ALLOWED
        ctrl.windowDidBecomeKey_(None)
        ctrl.pollPermissions_(timer)
        ctrl.nextClicked_(None)
        self.assertTrue(self.prefs.onboarding_completed)
        self.assertFalse(timer.isValid())
        self.done.assert_called_once_with()

    def test_retry_does_not_loop_if_the_event_tap_failed(self):
        self.access.return_value = ALLOWED
        ctrl = self.wizard(recovery=True, shortcut=True)
        ctrl.pollPermissions_(None)
        self.assertIn("단축키", ctrl._permissions.note.stringValue())
        self.assertIn("입력 모니터링", ctrl._permissions.note.stringValue())
        self.assertFalse(ctrl._permissions.control_button.isHidden())
        self.assertTrue(ctrl._next_btn.isEnabled())
        self.done.assert_not_called()
        ctrl.nextClicked_(None)
        self.done.assert_called_once()

    def test_no_stale_callback_after_back(self):
        ctrl = self.wizard()
        self.click(ctrl._permissions.mic_button)
        callback = self.request.call_args.args[1]
        ctrl.backClicked_(None)
        callback()
        self.assertEqual(ctrl._step, onboarding._HOTKEY)
        self.assertIsNone(ctrl._permission_timer)
        self.assertIsNone(ctrl._permissions)
        self.done.assert_not_called()

    def test_settings_already_allowed_guide_is_optional(self):
        self.access.return_value = ALLOWED
        cls = settings.SettingsWindowController
        with (patch.object(cls, "_refresh_login_checkbox"), patch.object(cls, "_refresh_model_status"),
              patch.object(settings.release_check, "last_result", return_value=None)):
            ctrl = cls.alloc().initWithPreferences_(self.prefs)
            self.addCleanup(ctrl._window.close)
            ctrl._select_tab("model", animate=False)
            panel = ctrl._permissions
            self.assertTrue(panel.note.isHidden())
            self.assertFalse(panel.guide.isHidden())
            before = ctrl._window.frame().size.height
            self.click(panel.guide)
            self.assertFalse(panel.route.isHidden())
            self.assertGreater(ctrl._window.frame().size.height, before)
            self.click(panel.guide)
            self.assertTrue(panel.note.isHidden())
            self.assertAlmostEqual(ctrl._window.frame().size.height, before, delta=1)
            self.open.assert_not_called()
            self.request.assert_not_called()

    def test_before_27_3_the_guide_is_one_switch_and_nothing_from_27_3(self):
        new_only = ("앱 선택", "최근 요청", "오버라이드", "다섯", "파란색")
        for pane, title in ((Pane.ACCESSIBILITY, "손쉬운 사용"),
                            (Pane.DEVICE_CONTROL, "기기 제어 및 데이터 접근")):
            with self.subTest(pane=pane):
                self.pane.return_value = pane
                self.access.return_value = Access(Control.MISSING, Mic.ALLOWED)
                self.ax.AXIsProcessTrustedWithOptions.reset_mock()
                ctrl = self.wizard()
                panel = ctrl._permissions
                self.assertEqual(panel.route.stringValue(), "목록에서 Scrivo Beta 스위치 켜기")
                self.assertEqual(panel.drag is not None, pane == Pane.ACCESSIBILITY)
                ctrl.nextClicked_(None)
                # Asking macOS is what adds Scrivo to the list.
                self.ax.AXIsProcessTrustedWithOptions.assert_called_once()
                texts = self.texts(panel._companion.window.contentView())
                self.assertIn("목록에서 Scrivo Beta 스위치 켜기", texts)
                shown = " ".join(texts + [str(panel.route.stringValue()), str(panel.note.stringValue())]
                                 + self.texts(panel.section))
                self.assertIn(title, shown)
                for word in new_only:
                    self.assertNotIn(word, shown)
                self.access.return_value = ALLOWED
                ctrl.pollPermissions_(None)
                self.assertEqual(ctrl._next_btn.title(), locales.t("common.next"))
                self.access.return_value = MISSING

    def test_all_languages_fit_without_colliding_with_footer(self):
        for lang, _ in locales.SUPPORTED_LANGUAGES:
            locales.set_locale(lang)
            self.access.return_value = MISSING
            ctrl = self.wizard()
            for state in (MISSING, Access(Control.MISSING, Mic.RESTRICTED), ALLOWED, SELECTED):
                with self.subTest(lang=lang, state=state):
                    self.access.return_value = state
                    ctrl.pollPermissions_(None)
                    ctrl._window.contentView().layoutSubtreeIfNeeded()
                    self.assertGreaterEqual(ctrl._stack.frame().origin.y, -1)
                    self.assertLessEqual(ctrl._window.frame().size.height, 620)
                    self.assertEqual(ctrl._next_btn.isEnabled(), state.mic == Mic.ALLOWED)
                    for text in self.texts(ctrl._content_area):
                        self.assertNotIn("{", text)
            ctrl._permissions._show_steps()
            for state in (MISSING, SELECTED):
                self.access.return_value = state
                ctrl.pollPermissions_(None)
                window = ctrl._permissions._companion.window
                with self.subTest(lang=lang, guide=state):
                    # Has to fit beside System Settings on a 13-inch MacBook.
                    self.assertLessEqual(window.frame().size.height, 800)
                    for text in self.texts(window.contentView()):
                        self.assertNotIn("{", text)
            for step in range(onboarding._MODEL):
                ctrl._show_step(step)
                ctrl._window.contentView().layoutSubtreeIfNeeded()
                with self.subTest(lang=lang, step=step):
                    self.assertGreaterEqual(ctrl._stack.frame().origin.y, -1)
                    self.assertLessEqual(ctrl._window.frame().size.height, 620)


class ConsentStartup(unittest.TestCase):
    def setUp(self):
        prefs = MemoryPreferences(MemoryKey(), {"ui_language": "ko", "auto_update_check": False})
        prefs.onboarding_completed = True
        self.enterContext(patch.object(main, "Preferences", return_value=prefs))
        self.enterContext(patch.object(main, "Recorder"))
        self.enterContext(patch.object(main.updater, "SparkleUpdater"))
        self.app = main.AppDelegate.alloc().init()
        self.app._status_bar = Mock()
        self.status = self.app._status_bar.setStatus_
        self.access = self.enterContext(patch.object(permissions, "read", return_value=MISSING))
        self.wizard = self.enterContext(patch.object(main, "OnboardingWindowController"))
        self.hotkeys = self.enterContext(patch.object(main, "HotkeyManager"))
        self.worker = self.enterContext(patch.object(main.threading, "Thread"))
        self.enterContext(patch.object(main.transcriber, "is_model_loaded", return_value=False))

    def test_user_with_cached_model_receives_guidance_once_instead_of_parallel_alerts(self):
        app = self.app
        with patch.object(main, "NSAlert") as alert:
            app._check_permissions()
            self.status.assert_called_once_with("waiting_permissions")
            init = self.wizard.alloc().initWithPreferences_statusBar_onComplete_
            self.assertTrue(app._prefs.onboarding_completed)
            init.return_value.show_permissions.assert_called_once_with(shortcut_failed=False)
            app._check_permissions()
            init.assert_called_once()
            self.worker.assert_not_called()
            alert.alloc.assert_not_called()
            self.access.return_value = ALLOWED
            init.call_args.args[-1]()
            self.assertIsNone(app._onboarding_wc)
            self.status.assert_called_with("loading_model")
            self.worker.return_value.start.assert_called_once()

    def test_already_granted_launch_skips_the_guide(self):
        self.access.return_value = ALLOWED
        self.app._check_permissions()
        self.wizard.alloc.assert_not_called()
        self.status.assert_called_once_with("loading_model")
        self.worker.return_value.start.assert_called_once()

    def test_tour_replay_opens_once_and_gives_way_to_missing_access(self):
        init = self.wizard.alloc().initWithPreferences_statusBar_onComplete_
        self.app.showTour()
        self.app.showTour()
        init.assert_called_once()
        init.return_value.show_replay.assert_called_once_with()
        init.return_value.show.assert_called_once_with()
        self.app._settings_wc = Mock()
        init.return_value._finish.side_effect = init.call_args.args[-1]
        self.app._check_permissions()
        self.assertIsNone(self.app._tour_wc)
        self.app._settings_wc.refreshShortcuts.assert_called_once_with()
        init.return_value.show_permissions.assert_called_once_with(shortcut_failed=False)
        self.app.showTour()
        self.assertEqual(init.call_count, 2)  # setup is open: bring it forward

    def test_microphone_alone_is_not_enough_and_leads_to_the_guide(self):
        self.access.return_value = Access(Control.MISSING, Mic.ALLOWED)
        self.app._check_permissions()
        self.status.assert_called_once_with("waiting_permissions")
        self.hotkeys.assert_not_called()

    def test_permission_can_change_between_model_load_and_shortcut_setup(self):
        self.app.modelDidLoad_(None)
        self.status.assert_called_once_with("waiting_permissions")
        self.hotkeys.assert_not_called()

    def test_choose_apps_grant_reopens_the_guide_instead_of_a_dead_shortcut(self):
        self.access.return_value = SELECTED
        self.app._check_permissions()
        self.status.assert_called_once_with("waiting_permissions")
        self.hotkeys.assert_not_called()

    def test_new_install_with_imported_settings_still_gets_the_tour(self):
        self.access.return_value = ALLOWED
        with (patch.object(main, "StatusBarController"), patch.object(main, "OverlayController"),
              patch.object(main, "RecentMenu"), patch.object(main.launch_at_login, "ensure_registered"),
              patch.object(main, "IS_BETA", True),
              patch.object(main.transcriber, "is_model_cached", return_value=True)):
            self.app.applicationDidFinishLaunching_(None)
        shown = self.wizard.alloc().initWithPreferences_statusBar_onComplete_.return_value
        shown.show.assert_called_once_with()
        shown.show_permissions.assert_not_called()

    def test_updating_the_stable_app_never_replays_the_tour(self):
        self.access.return_value = ALLOWED
        with (patch.object(main, "StatusBarController"), patch.object(main, "OverlayController"),
              patch.object(main, "RecentMenu"), patch.object(main.launch_at_login, "ensure_registered"),
              patch.object(main, "IS_BETA", False),
              patch.object(main.transcriber, "is_model_cached", return_value=True)):
            self.app.applicationDidFinishLaunching_(None)
        self.wizard.alloc.assert_not_called()

    def test_tap_failure_does_not_display_ready_or_repeat_model_load(self):
        self.access.return_value = ALLOWED
        self.hotkeys.return_value.available = False
        self.app.modelDidLoad_(None)
        self.status.assert_called_once_with("waiting_permissions")
        init = self.wizard.alloc().initWithPreferences_statusBar_onComplete_
        init.return_value.show_permissions.assert_called_once_with(shortcut_failed=True)
        self.assertIsNone(self.app._hotkey)
        self.hotkeys.return_value.available = True
        init.call_args.args[-1]()
        self.status.assert_called_with("ready")
        self.worker.assert_not_called()
        self.assertIsNotNone(self.app._hotkey)
