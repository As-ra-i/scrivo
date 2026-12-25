"""Exercise real AppKit controls with isolated preferences and no global tap."""

import string
import unittest
from unittest.mock import Mock, patch

import AppKit
from scrivo import main, settings
from scrivo.dictionary import make_entry
from scrivo.locales import SUPPORTED_LANGUAGES, get_locale, set_locale
from scrivo.status_bar import StatusBarController
from scrivo.writing import WritingSession
from scrivo.writing_labels import _TABLES, w
from scrivo.writing_settings import AppProfilesSheetController, DictionarySheetController, RULES
from tests.test_writing_preferences import MemoryKey, MemoryPreferences


class TestLabels(unittest.TestCase):
    def test_all_writing_strings_and_format_arguments_exist(self):
        self.addCleanup(set_locale, get_locale())
        self.assertEqual(set(_TABLES), {code for code, _ in SUPPORTED_LANGUAGES})
        parser = string.Formatter()
        for code, table in _TABLES.items():
            set_locale(code)
            self.assertEqual(set(table), set(_TABLES["en"]), code)
            for key, message in _TABLES["en"].items():
                with self.subTest(code=code, key=key):
                    fields = {v for _, v, _, _ in parser.parse(message) if v}
                    translated = {v for _, v, _, _ in parser.parse(table[key]) if v}
                    self.assertEqual(fields, translated)
                    self.assertTrue(table[key].strip())
                    self.assertNotEqual(w(key, n=2, name="Qwen", word="Scrivo"), key)


class WritingControls(unittest.TestCase):
    def setUp(self):
        self.keys = MemoryKey()
        self.prefs = MemoryPreferences(self.keys, {"ui_language": "ko", "auto_update_check": False})
        self.addCleanup(set_locale, get_locale())
        set_locale("ko")

    def window(self):
        cls = settings.SettingsWindowController
        for name in ("_update_permissions", "_refresh_login_checkbox", "_refresh_model_status"):
            self.enterContext(patch.object(cls, name))
        self.enterContext(patch.object(settings.release_check, "last_result", return_value=None))
        controller = cls.alloc().initWithPreferences_(self.prefs)
        self.addCleanup(controller._window.close)
        for name in ("language", "writing"):
            controller._select_tab(name, animate=False)
        return controller

    def library(self, on_change=None):
        sheet = DictionarySheetController.alloc().initWithPreferences_onChange_(self.prefs, on_change)
        self.addCleanup(sheet._window.close)
        self.addCleanup(sheet._editor.close)
        sheet.reload()
        return sheet

    def test_switches_are_independent(self):
        controller = self.window()
        self.assertEqual(set(controller._writing_switches), set(settings._WRITING_TOGGLES))
        for name, switch in controller._writing_switches.items():
            existing = getattr(self.prefs, name)
            switch.setState_(int(not existing))
            self.assertTrue(switch.sendAction_to_(switch.action(), switch.target()))
            self.assertEqual(getattr(self.prefs, name), not existing)
        self.assertFalse(self.prefs.auto_learn_enabled)  # on until switched off

    def test_custom_words_field_grows_for_wrapped_tokens_and_caps_height(self):
        controller = self.window()
        field = controller._custom_words_field
        empty_h = field.intrinsicContentSize().height
        self.prefs.custom_words = ", ".join(f"단어{i}" for i in range(1, 20))
        controller._load_custom_words()
        wrapped_h = field.intrinsicContentSize().height
        self.assertGreater(wrapped_h, empty_h * 2)
        self.prefs.custom_words = ", ".join(f"단어{i}" for i in range(1, 100))
        controller._load_custom_words()
        capped_h = field.intrinsicContentSize().height
        self.assertLessEqual(capped_h, settings._CUSTOM_WORDS_MAX_H)

    def test_token_edit_merges_other_changes_and_updates_count(self):
        self.prefs.custom_words = "MLX, Qwen"
        controller = self.window()
        sheet = self.library(controller._load_custom_words)
        self.assertIsNone(sheet._replace(None, make_entry("snippet", "인사 문구", "안녕하세요.\n고맙습니다.")))
        controller._custom_words_field.setObjectValue_(["Qwen", "Swift"])
        self.prefs.dictionary_entries = self.prefs.dictionary_entries + [make_entry("word", "Scrivo")]
        controller._save_custom_words()
        self.assertEqual(set(settings.split_words(self.prefs.custom_words)), {"Qwen", "Swift", "Scrivo"})
        self.assertEqual(controller._dictionary_count.stringValue(), w("dict.count", n=1))
        self.assertEqual(WritingSession(self.prefs).finish("인사 문구."), "안녕하세요.\n고맙습니다.")
        self.assertNotIn("Swift", str(self.prefs.state))

    def test_edit_search_delete_and_stale_usage(self):
        sheet = self.library()
        old = make_entry("replacement", "스크리보", "Scrivo", "learned")
        self.assertIsNone(sheet._replace(None, old))
        self.assertEqual(sheet._selected()["origin"], "learned")
        self.assertEqual(sheet._replace(None, old), "err.invalid")
        self.assertEqual(WritingSession(self.prefs).finish("스크리보는"), "Scrivo는")
        self.assertIsNone(sheet._replace(old, dict(old, target="SCrivo")))
        self.assertEqual(self.prefs.dictionary_entries[0]["count"], 1)
        self.assertIsNone(sheet._replace(None, make_entry("snippet", "안내", "한 줄\n두 줄")))
        for word, match in (("SCRIVO", [0]), ("스크리보", [0]), ("두 줄", [1]), ("없는말", [])):
            sheet._search.setStringValue_(word)
            sheet.searchChanged_(None)
            self.assertEqual(sheet._rows, match)
        sheet._delete_confirmed(AppKit.NSAlertSecondButtonReturn, old)
        self.assertEqual(len(self.prefs.dictionary_entries), 2)
        sheet._delete_confirmed(AppKit.NSAlertFirstButtonReturn, old)
        self.assertEqual([e["kind"] for e in self.prefs.dictionary_entries], ["snippet"])

    def test_locked_keychain_is_not_shown_as_an_empty_dictionary(self):
        self.prefs.custom_words = "SwiftUI"
        self.keys.locked = True
        self.prefs = MemoryPreferences(self.keys, self.prefs.state)
        controller = self.window()
        self.assertEqual(controller._dictionary_count.stringValue(), w("dict.locked"))
        self.assertFalse(controller._custom_words_field.isEnabled())
        self.keys.locked = False
        controller.refreshWritingSettings()
        self.assertEqual(controller._custom_words_loaded, ["SwiftUI"])
        self.assertTrue(controller._custom_words_field.isEnabled())

    def test_invalid_editor_fields_do_not_commit(self):
        sheet = self.library()
        sheet._editing = None
        sheet._kind_popup.selectItemAtIndex_(2)
        sheet.kindChanged_(None)
        sheet._source_field.setStringValue_("인사")
        sheet._target_view.setString_(" ")
        sheet.saveEntry_(None)
        self.assertEqual(sheet._error_label.stringValue(), w("err.target"))
        sheet._source_field.setStringValue_("")
        sheet.saveEntry_(None)
        self.assertEqual(sheet._error_label.stringValue(), w("err.source"))
        self.assertFalse(self.prefs.dictionary_entries)

    def test_app_group_overrides_reset_and_individual_exceptions(self):
        controller = AppProfilesSheetController.alloc().initWithPreferences_onChange_(self.prefs, None)
        self.addCleanup(controller._window.close)
        controller.reload()
        self.assertEqual(controller._note.stringValue(), w("prof.note.off"))
        app = "com.apple.iChat"
        self.prefs.app_profiles_enabled = True
        controller._key = "chat"
        controller.reload()
        control = controller._switches[RULES.index("trim_period")]
        self.assertEqual(control.state(), 1)
        control.setState_(0)
        controller.ruleToggled_(control)
        self.assertEqual(WritingSession(self.prefs, app).finish("지금 가요."), "지금 가요.")
        controller._apps.append(app)
        controller._key = app
        controller.reload()
        control.setState_(1)
        controller.ruleToggled_(control)
        self.assertEqual(WritingSession(self.prefs, app).finish("지금 가요."), "지금 가요")
        controller.resetTarget_(None)
        self.assertEqual(control.state(), 0)
        controller.removeApp_(None)
        self.assertEqual(self.prefs.app_profiles, {"chat": {"trim_period": False}})
        controller.resetTarget_(None)
        self.assertEqual(self.prefs.app_profiles, {})

    def test_real_menu_dispatch_and_next_dictation(self):
        # No system status item, real NSMenu, real ObjC selector and action.
        with patch.object(main, "Preferences", return_value=self.prefs), \
             patch.object(main, "Recorder"), patch.object(main.updater, "SparkleUpdater"):
            app = main.AppDelegate.alloc().init()
        status = StatusBarController.alloc().init()
        status._suggestion_menu = None
        status._delegate = app
        status._status_item = Mock()
        status._menu = AppKit.NSMenu.alloc().init()
        item = status._menu.addItemWithTitle_action_keyEquivalent_("설정", "openSettings:", ",")
        item.setTarget_(status)
        app._status_bar = status
        app._overlay = Mock()
        self.prefs.auto_learn_enabled = True
        app._offer_correction(("스크리보", "Scrivo"), app._learning_generation)
        app._offer_correction(("테스트", "Test"), app._learning_generation)
        for index, key in ((2, "suggest.accept"), (3, "suggest.dismiss")):
            self.assertEqual(status._menu.itemAtIndex_(0).title(), w("suggest.title"))
            option = status._menu.itemAtIndex_(0).submenu().itemAtIndex_(index)
            self.assertEqual(option.title(), w(key))
            self.assertTrue(AppKit.NSApp.sendAction_to_from_(option.action(), option.target(), option))
        self.assertEqual(status._menu.numberOfItems(), 1)
        self.assertEqual(WritingSession(self.prefs).finish("스크리보에서 테스트."), "Scrivo에서 테스트.")
        self.assertEqual(self.prefs.dictionary_entries[0]["origin"], "learned")
        self.assertFalse(app._suggestions)
        self.assertEqual(status._status_item.button().setTitle_.call_args.args, ("",))
