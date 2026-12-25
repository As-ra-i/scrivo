"""Bounded Accessibility tests. No access to the real field, clipboard or event loop."""

from dataclasses import replace
import threading
from types import MethodType, SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from scrivo import clipboard, editing
from scrivo.dictionary import CorrectionTracker, make_entry, replace_words
from scrivo.editing import CorrectionWatch, PasteSpan
from scrivo.recovery import Target, _utf16_len as units


class EditorTest(unittest.TestCase):
    """In-memory AX editor with UTF-16 ranges and a separately tracked insertion point."""

    def setUp(self):
        self.prefix = "앞의 글 🐈‍⬛ "
        self.start = units(self.prefix)
        self.field = object()
        self.target = Target(42, 9, self.field, (self.start, 0), "AXTextArea",
                             bundle_id="org.example.Editor")
        self.origin = self.target
        self.pasted = "스크리보에서 🎧 들어 봐."
        self.edit(self.pasted)
        self.ax = Mock()
        self.ax.AXValueCreate.side_effect = lambda _kind, span: span
        self.ax.AXUIElementCopyParameterizedAttributeValue.side_effect = self.read
        self.ax.AXUIElementSetAttributeValue.side_effect = self.write
        self.ax.AXUIElementIsAttributeSettable.return_value = (0, True)
        self.capture = Mock(side_effect=self.focused)
        self.count = Mock(side_effect=self.read_count)
        self.paste = Mock(return_value=False)
        self.enterContext(patch.multiple(editing, AX=self.ax, capture=self.capture,
                                         _read=self.count))

    def edit(self, text):
        self.value = (self.prefix + text).encode("utf-16-le")
        self.end = len(self.value) // 2
        self.selection = (self.end, 0)

    def focused(self):
        return replace(self.origin, selection=self.selection) if self.origin else None

    def read_count(self, field, attribute):
        self.assertIs(field, self.field)
        self.assertEqual(attribute, "AXNumberOfCharacters")
        return len(self.value) // 2

    def read(self, field, attribute, span, _):
        self.assertIs(field, self.field)
        self.assertEqual(attribute, "AXStringForRange")
        start, length = span
        self.assertGreaterEqual(start, self.start)
        self.assertGreater(length, 0)
        self.assertLessEqual(start + length, len(self.value) // 2)
        return 0, self.value[2 * start:2 * (start + length)].decode("utf-16-le")

    def write(self, field, attribute, value):
        self.assertIs(field, self.field)
        if attribute == "AXSelectedTextRange":
            self.assertIn(value, [(self.end - 1, 1), (self.end, 0)])
            self.selection = value
        else:
            self.assertEqual(attribute, "AXSelectedText")
            self.assertEqual(self.selection, (self.end - 1, 1))
            self.assertIn(value, (".", "?"))
            self.value = self.value[:-2] + value.encode("utf-16-le")
            self.selection = (self.end, 0)
        return 0


class TestCorrectionSpan(EditorTest):
    def test_only_the_inserted_text_is_read_after_the_length_changes(self):
        span = PasteSpan.verify(self.target, self.pasted)
        for change in ("Scrivo에서 🎧 들어 봐.", "앱에서 🎧 들어 봐."):
            self.edit(change)
            self.assertEqual(span.snapshot(), change)
            self.assertEqual(self.ax.AXUIElementCopyParameterizedAttributeValue.call_args.args[2],
                             (self.start, units(change)))

    def test_unverifiable_paste_is_not_observed(self):
        for count in (None, "unknown", self.end - 1, self.end + 1):
            self.count.side_effect = None
            self.count.return_value = count
            self.assertIsNone(PasteSpan.verify(self.target, self.pasted))
        self.count.side_effect = self.read_count
        self.edit(self.pasted[:-1] + "?")
        self.assertIsNone(PasteSpan.verify(self.target, self.pasted))
        self.selection = self.end, 1
        self.assertIsNone(PasteSpan.verify(self.target, self.pasted))

    def test_focus_change_stops_reads_even_for_identical_content(self):
        span = PasteSpan.verify(self.target, self.pasted)
        self.ax.reset_mock()
        self.count.reset_mock()
        for target in (None, replace(self.target, field=object()), replace(self.target, window=11),
                       replace(self.target, app=7), replace(self.target, role="AXSecureTextField")):
            self.origin = target
            self.assertIsNone(span.snapshot())
        self.count.assert_not_called()
        self.ax.AXUIElementCopyParameterizedAttributeValue.assert_not_called()

    def test_appending_or_leaving_inserted_range_ends_observation(self):
        span = PasteSpan.verify(self.target, self.pasted)
        self.edit(self.pasted + " 새 문장")
        self.assertIsNone(span.snapshot())
        self.edit(self.pasted + "x" * 49)
        self.assertIsNone(span.snapshot())
        self.edit(self.pasted)
        for selection in ((self.start - 1, 0), (self.end + 1, 0), (self.end - 1, 2)):
            self.selection = selection
            self.assertIsNone(span.snapshot())

    def test_skip_uncommitted_selection_and_empty_composition(self):
        span = PasteSpan.verify(self.target, self.pasted)
        self.selection = self.start, 3
        self.assertEqual(span.snapshot(), "")
        self.edit("")
        self.assertIsNone(span.snapshot())


class TestCorrectionWatch(EditorTest):
    def setUp(self):
        super().setUp()
        self.now = 0.
        self.changed = self.pasted.replace("스크리보", "Scrivo")
        self.callback = Mock()
        self.stop = threading.Event()
        self.step = lambda: None
        self.source, self.loop, self.observer = object(), object(), object()
        self.add, self.remove = Mock(), Mock()
        self.ax.AXObserverCreate.side_effect = self.create_observer
        self.ax.AXObserverAddNotification.return_value = 0
        self.ax.AXObserverGetRunLoopSource.return_value = self.source
        self.enterContext(patch.multiple(
            editing, CFRunLoopGetCurrent=lambda: self.loop,
            CFRunLoopAddSource=self.add, CFRunLoopRemoveSource=self.remove,
            CFRunLoopRunInMode=lambda mode, delay, once: self.advance(delay),
            time=SimpleNamespace(monotonic=lambda: self.now), _TIMEOUT=6.0))

    def create_observer(self, pid, notify, error):
        self.notify = notify
        return 0, self.observer

    def advance(self, delay):
        self.now += delay
        self.step()
        if hasattr(self, "notify"):
            self.notify(self.observer, self.field, "AXValueChanged", None)
        return self.stop.is_set()

    def observe(self):
        span = PasteSpan.verify(self.target, self.pasted)
        self.assertIsNotNone(span)
        CorrectionWatch._observe(self.stop, span, self.callback)

    def test_only_stable_edit_reaches_callback_and_only_once(self):
        def compose():
            self.edit("쓰" if self.now < .5 else self.changed)

        self.step = compose
        self.observe()
        self.assertGreaterEqual(self.now, .5 + editing._SETTLED)
        self.callback.assert_called_once_with(self.pasted, self.changed)
        self.add.assert_called_once()
        self.remove.assert_called_once_with(self.loop, self.source, editing.kCFRunLoopDefaultMode)
        self.ax.AXObserverRemoveNotification.assert_called_once()

    def test_polling_fallback_detects_same_fix_across_two_verified_pastes(self):
        self.ax.AXObserverCreate.side_effect = None
        self.ax.AXObserverCreate.return_value = 1, None
        self.step = lambda: self.edit(self.changed)
        tracker = CorrectionTracker()
        self.stop = SimpleNamespace(wait=self.advance, is_set=lambda: False)
        results = []
        self.callback.side_effect = lambda a, b: results.append(tracker.observe(a, b))
        for _ in range(2):
            self.edit(self.pasted)
            self.observe()
        self.assertEqual(results, [[], [("", "Scrivo")]])
        self.add.assert_not_called()
        self.remove.assert_not_called()

    def test_reverting_a_change_or_altering_meaning_does_not_learn(self):
        for change in (self.pasted, self.pasted[:-1] + "?"):
            self.step = lambda: self.edit(self.changed if self.now < .5 else change)
            self.now = 0
            self.edit(self.pasted)
            self.observe()
            self.callback.assert_not_called()
            self.assertGreaterEqual(self.now, editing._TIMEOUT)

    def test_fix_sent_or_followed_by_a_new_take_is_still_learned(self):
        for end in (lambda: self.edit(""), self.stop.set):
            def step():
                if self.now >= 1.2:
                    end()
                elif self.now > .5:
                    self.edit(self.changed)
            self.now, self.step = 0., step
            self.stop.clear()
            self.callback.reset_mock()
            self.edit(self.pasted)
            self.observe()
            self.callback.assert_called_once_with(self.pasted, self.changed)
            self.assertLess(self.now, 1.6)

    def test_fix_sent_when_observer_stays_silent_is_still_learned(self):
        def silent_advance(delay):
            self.now += delay
            if self.now >= .95:
                self.edit("")
            elif self.now >= .3:
                self.edit(self.changed)
            return self.stop.is_set()

        with patch.object(editing, "CFRunLoopRunInMode",
                          side_effect=lambda mode, delay, once: silent_advance(delay)):
            self.now = 0.
            self.edit(self.pasted)
            self.observe()
        self.callback.assert_called_once_with(self.pasted, self.changed)

    def test_word_sent_half_typed_is_not_learned(self):
        self.step = lambda: self.edit(self.changed if self.now < .6 else "")
        self.edit(self.pasted)
        self.now = .45
        self.observe()
        self.callback.assert_not_called()

    def test_a_second_fix_is_reported_on_its_own(self):
        both = self.changed.replace("들어", "틀어")
        self.step = lambda: self.edit(self.changed if self.now < 3.2 else both)
        with patch.object(editing, "detect_corrections", return_value=[1]):
            self.observe()
        self.assertEqual([c.args for c in self.callback.call_args_list],
                         [(self.pasted, self.changed), (self.changed, both)])

    def test_cancel_during_wait_stops_before_another_read(self):
        self.step = self.stop.set
        self.observe()
        self.callback.assert_not_called()
        self.count.assert_called_once()  # Just the anchor, no additional snapshot.
        self.remove.assert_called_once()

    def test_timeout_during_wait_stops_before_delayed_commit(self):
        def delayed_update():
            if self.now >= .5:
                self.edit(self.changed)
                self.now = editing._TIMEOUT + 1
        self.step = delayed_update
        self.observe()
        self.callback.assert_not_called()
        self.remove.assert_called_once()

    def test_retry_paste_then_abandon_unsupported_editor_silently(self):
        self.stop = SimpleNamespace(wait=self.advance, is_set=lambda: False)
        self.count.side_effect = None
        self.count.return_value = None
        CorrectionWatch._run(self.stop, self.target, self.pasted, self.callback)
        self.assertGreaterEqual(self.count.call_count, 1)
        self.callback.assert_not_called()
        self.add.assert_not_called()

    def test_new_take_and_cancel_stop_previous_worker(self):
        watch = CorrectionWatch()
        with patch.object(editing, "threading", SimpleNamespace(
                Thread=Mock(), Event=threading.Event)) as thread:
            watch.start(self.target, self.pasted, self.callback)
            first = thread.Thread.call_args.kwargs["args"][0]
            self.assertFalse(first.is_set())
            watch.start(self.target, self.pasted, self.callback)
            self.assertTrue(first.is_set())
            second = thread.Thread.call_args.kwargs["args"][0]
            watch.cancel()
            self.assertTrue(second.is_set())
            watch.cancel()
            self.assertEqual(thread.Thread.call_count, 2)

    def test_never_start_for_secrets_or_overlong_utf16_ranges(self):
        watch = CorrectionWatch()
        with patch.object(editing, "threading", SimpleNamespace(
                Thread=Mock(), Event=threading.Event)) as thread:
            for text in ("", "비밀번호", "인증번호", "🎧" * 2049, "a" * 4097):
                watch.start(self.target, text, self.callback)
            watch.start(replace(self.target, bundle_id="com.apple.Passwords"),
                        self.pasted, self.callback)
            thread.Thread.assert_not_called()


class TestLearningIntegration(unittest.TestCase):
    """Run the app's callbacks without constructing the app, recorder or settings."""

    class MemoryPrefs:
        auto_learn_enabled = True
        locked = False
        learning_state = None

        def __init__(self):
            self.records = []

        @property
        def dictionary_entries(self):
            return [dict(item) for item in self.records]

        @dictionary_entries.setter
        def dictionary_entries(self, value):
            if self.locked:
                raise OSError("Unavailable")
            self.records = value

    def setUp(self):
        from scrivo import main

        self.main = main
        self.prefs = self.MemoryPrefs()
        self.queue = []
        operations = SimpleNamespace(addOperationWithBlock_=self.queue.append)
        self.alert = Mock()
        self.enterContext(patch.multiple(
            main, NSOperationQueue=SimpleNamespace(mainQueue=lambda: operations),
            NSAlert=self.alert, w=lambda key, **kwargs: key))
        self.app = SimpleNamespace(
            _prefs=self.prefs, _watch=Mock(), _learning_generation=0, _suggestions=[],
            _status_bar=Mock(), _overlay=Mock(), _pending=None, _card_due=False, _corrections=CorrectionTracker(), _settings_wc=Mock(),
            _recent_protected=False, _busy=False, _recording=False,
            _recent=SimpleNamespace(entries=[]), _lock=threading.Lock())
        for name in ("_remember_delivery", "_offer_correction", "_learned", "_show_card", "_save_learning",
                     "_restore_learning", "_suggestion_answered", "_decide_correction", "_add_entry", "_has_entry", "_remove_suggestion",
                     "_reset_learning", "writingSettingsChanged", "approveCorrection_",
                     "dismissCorrection_"):
            method = getattr(main.AppDelegate, name)
            # Expose the Python implementation of a PyObjC menu action.
            setattr(self.app, name, MethodType(getattr(method, "callable", method), self.app))
        self.pair = ("", "Scrivo")
        self.sender = SimpleNamespace(representedObject=lambda: self.pair)
        self.target = Target(1, 2, 3, (0, 0), "AXTextArea", bundle_id="org.test")

    def submit_correction(self):
        before, after = "스크리보에서 확인해.", "Scrivo에서 확인해."
        self.app._remember_delivery(before, self.target)
        self.app._watch.start.call_args.args[2](before, after)

    def offer(self):
        for shown in (False, True):
            self.submit_correction()
            self.queue.pop()()
            self.assertEqual(self.app._overlay.suggest.called, shown)
        self.assertEqual(self.app._suggestions, [self.pair])
        self.assertFalse(self.prefs.records)
        self.app._status_bar.show_suggestion.assert_called_with(self.pair)

    def test_only_explicit_acceptance_saves_and_enables_the_correction(self):
        self.offer()
        self.app.approveCorrection_(self.sender)
        self.app.approveCorrection_(self.sender)  # A stale second click must be inert.
        self.assertEqual(self.prefs.records, [make_entry("word", "Scrivo", origin="learned")])
        self.assertEqual(replace_words("스크리보를 써.", self.prefs.records), "스크리보를 써.")
        self.assertFalse(self.app._suggestions)
        self.app._settings_wc.refreshWritingSettings.assert_called_once()
        self.app._status_bar.show_suggestion.assert_called_with(None)

    def test_dismissal_never_applies_and_suppresses_repeats(self):
        self.offer()
        self.app.dismissCorrection_(self.sender)
        self.app.approveCorrection_(self.sender)
        self.submit_correction()
        self.submit_correction()
        while self.queue:
            self.queue.pop()()
        self.assertFalse(self.prefs.records)
        self.assertFalse(self.app._suggestions)

    def test_card_waits_for_the_next_dictation(self):
        self.app._recording = True
        self.submit_correction()
        self.submit_correction()
        while self.queue:
            self.queue.pop(0)()
        self.app._overlay.suggest.assert_not_called()
        self.app._recording = False
        self.app._show_card()
        self.app._show_card()
        self.app._overlay.suggest.assert_called_once_with(self.pair)

    def test_card_answer_and_restart_keep_the_offer(self):
        self.offer()
        saved = self.prefs.learning_state
        self.assertEqual(saved["offers"], [list(self.pair)])
        self.app._suggestions.clear()
        self.app._corrections = CorrectionTracker()
        self.app._restore_learning()
        self.assertEqual(self.app._suggestions, [self.pair])
        self.app._suggestion_answered(True)
        self.assertEqual(len(self.prefs.records), 1)
        self.assertEqual(self.prefs.learning_state["offers"], [])
        self.app._suggestion_answered(True)  # Nothing left to answer.
        self.assertEqual(len(self.prefs.records), 1)

    def test_failed_save_keeps_the_offer_for_retry(self):
        self.offer()
        self.prefs.locked = True
        self.app.approveCorrection_(self.sender)
        self.alert.alloc.return_value.init.return_value.runModal.assert_called_once()
        self.assertEqual(self.app._suggestions, [self.pair])
        self.assertFalse(self.prefs.records)
        self.prefs.locked = False
        self.app.approveCorrection_(self.sender)
        self.assertFalse(self.app._suggestions)
        self.assertEqual(len(self.prefs.records), 1)

    def test_approving_already_added_entry_clears_suggestion_without_error(self):
        self.offer()
        self.prefs.records.append(make_entry("word", self.pair[1]))
        self.app.approveCorrection_(self.sender)
        self.alert.alloc.assert_not_called()
        self.assertFalse(self.app._suggestions)
        self.assertEqual(len(self.prefs.records), 1)

    def test_deliver_passes_live_editor_to_remember_delivery(self):
        from scrivo.recovery import Target
        hidden = Target(1, 2, None, None, "AXApplication", number=2)
        concrete = Target(1, 2, "F", (0, 0), "AXTextArea", number=2)
        remembered = []
        app = SimpleNamespace(
            _remember_delivery=lambda text, tgt, retry=False: remembered.append((text, tgt, retry)),
            performSelectorOnMainThread_withObject_waitUntilDone_=Mock(),
        )
        with (patch.object(self.main, "capture", return_value=concrete),
              patch.object(self.main.permissions, "can_control", return_value=True),
              patch.object(self.main, "paste_and_restore",
                           side_effect=lambda text, after_paste=None, guard=None:
                               bool(guard() and (after_paste() or True)))):
            self.main.AppDelegate._deliver(app, "안녕", hidden, lambda: None)
        self.assertEqual(remembered, [("안녕", concrete, False)])

    def test_disabling_learning_invalidates_callbacks_and_clears_pending_pairs(self):
        self.submit_correction()
        self.submit_correction()
        stale_callback = self.app._watch.start.call_args.args[2]
        self.prefs.auto_learn_enabled = False
        self.app.writingSettingsChanged()
        self.app._watch.cancel.assert_called_once()
        self.prefs.auto_learn_enabled = True
        self.assertIsNone(self.prefs.learning_state)
        while self.queue:
            self.queue.pop()()
        stale_callback(*self.pair)
        self.submit_correction()
        while self.queue:
            self.queue.pop()()
        self.assertFalse(self.app._suggestions)
        self.assertFalse(self.prefs.records)

    def test_disabling_learning_hides_the_menu_and_blocks_a_stale_action(self):
        self.offer()
        self.prefs.auto_learn_enabled = False
        self.app.writingSettingsChanged()
        self.app.approveCorrection_(self.sender)
        self.assertFalse(self.app._suggestions)
        self.assertFalse(self.prefs.records)
        self.app._status_bar.show_suggestion.assert_called_with(None)

    def test_never_watch_protected_retry_or_disabled_input(self):
        self.app._recent_protected = True
        self.app._remember_delivery("스크리보", self.target)
        self.app._recent_protected = False
        self.app._remember_delivery("스크리보", self.target, retry=True)
        self.prefs.auto_learn_enabled = False
        self.app._remember_delivery("스크리보", self.target)
        self.app._watch.start.assert_not_called()

if __name__ == "__main__":
    unittest.main()
