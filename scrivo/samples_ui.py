"""Settings rows and the review sheet for kept dictations (private beta)."""

import threading
import time

import AppKit as A
import objc
from Foundation import NSData, NSIndexSet, NSOperationQueue

from scrivo import form, samples
from scrivo.locales import get_locale
from scrivo.writing_settings import _app_info, _bar, _fit, _sheet, _sized

W = 540.0
_TEXT = {
    "en": {
        "section": "Model improvement", "enable": "Improve the model with my dictation",
        "enable.hint": "Keeps audio and text encrypted on this Mac.",
        "kept": "Kept dictations", "count": "{n} · {m} min", "manage": "Manage…",
        "pause": "Pause Keeping Dictations", "title": "Kept dictations",
        "note": "Fix the text to match what you meant to write, then save. Sent only when you press Send. "
                "Password fields and code snippets you expand are never kept.",
        "when": "When", "app": "App", "text": "Text", "play": "Play", "save": "Save Text",
        "delete": "Delete", "exclude": "Never Keep This App", "excluded": "Excluded apps",
        "all": "Delete All…", "send": "Send…", "done": "Done", "cancel": "Cancel",
        "all.confirm": "Delete all kept dictations?", "all.info": "This can’t be undone.",
        "send.title": "Send {n} new dictations?",
        "send.info": "Audio and text go to the computer you choose, over Tailscale.",
        "send.none": "Nothing new to send", "send.nobody": "No computer found on Tailscale",
        "send.nobody.info": "Check that Tailscale is on here and on the other computer.",
        "sending": "Sending…", "sent": "Sent. Find it as {name}.", "failed": "Couldn’t send. Nothing was marked as sent.",
        "full": "Storage is full. Send, then delete some.",
    },
    "ko": {
        "section": "모델 개선", "enable": "내 받아쓰기로 모델 개선",
        "enable.hint": "소리와 글을 이 Mac에 암호화해 저장합니다.",
        "kept": "저장한 받아쓰기", "count": "{n}개 · {m}분", "manage": "관리…",
        "pause": "받아쓰기 저장 잠시 끄기", "title": "저장한 받아쓰기",
        "note": "원래 쓰려던 글과 다르면 고친 뒤 저장하세요. 보내기를 누를 때만 전송합니다. "
                "비밀번호 입력칸과 단축 문구는 저장하지 않습니다.",
        "when": "시각", "app": "앱", "text": "글", "play": "듣기", "save": "글 저장",
        "delete": "삭제", "exclude": "이 앱은 저장 안 함", "excluded": "제외한 앱",
        "all": "모두 삭제…", "send": "보내기…", "done": "완료", "cancel": "취소",
        "all.confirm": "저장한 받아쓰기를 모두 삭제할까요?", "all.info": "삭제하면 되돌릴 수 없습니다.",
        "send.title": "새 받아쓰기 {n}개를 보낼까요?",
        "send.info": "고른 컴퓨터로 소리와 글을 Tailscale을 통해 보냅니다.",
        "send.none": "새로 보낼 받아쓰기가 없습니다", "send.nobody": "Tailscale에서 컴퓨터를 찾지 못했습니다",
        "send.nobody.info": "이 Mac과 받을 컴퓨터에서 Tailscale이 켜져 있는지 확인하세요.",
        "sending": "보내는 중…", "sent": "보냈습니다. 파일 이름은 {name}입니다.",
        "failed": "보내지 못했습니다. 보낸 것으로 표시하지 않았습니다.",
        "full": "저장 공간이 찼습니다. 보낸 뒤 일부를 삭제하세요.",
    },
}


def s(key, **values):
    text = _TEXT.get(get_locale(), _TEXT["en"])[key]
    return text.format(**values) if values else text


def summary(store):
    kept = store.list()
    if store.size() > samples.MAX_BYTES * .98:
        return s("full")
    return s("count", n=len(kept), m=round(sum(x["seconds"] for x in kept) / 60))


def _main(block):
    NSOperationQueue.mainQueue().addOperationWithBlock_(block)


class SamplesSheetController(A.NSObject):
    def initWithPreferences_store_onChange_(self, prefs, store, on_change):
        self = objc.super(SamplesSheetController, self).init()
        if self is None:
            return None
        self._prefs, self._store, self._on_change = prefs, store, on_change
        self._parent = self._sound = None
        self._items = []
        self._build()
        return self

    @objc.python_method
    def _button(self, key, action, variant="secondary"):
        return form.capsule(s(key), self, action, variant, small=True)

    @objc.python_method
    def _build(self):
        table = A.NSTableView.alloc().initWithFrame_(A.NSMakeRect(0, 0, W, 220))
        for ident, width in (("when", 104.0), ("app", 96.0), ("text", W - 230.0)):
            column = A.NSTableColumn.alloc().initWithIdentifier_(ident)
            column.setTitle_(s(ident))
            column.setWidth_(width)
            table.addTableColumn_(column)
        table.setStyle_(1)
        table.setRowHeight_(24.0)
        table.setUsesAlternatingRowBackgroundColors_(True)
        table.setDataSource_(self)
        table.setDelegate_(self)
        table.setTarget_(self)
        table.setDoubleAction_("play:")
        self._table = table
        scroll = _sized(A.NSScrollView.alloc().initWithFrame_(A.NSMakeRect(0, 0, W, 220)), W, 220.0)
        scroll.setBorderType_(A.NSBezelBorder)
        scroll.setHasVerticalScroller_(True)
        scroll.setAutohidesScrollers_(True)
        scroll.setDocumentView_(table)

        edit = _sized(A.NSTextView.scrollableTextView(), W, 72.0)
        edit.setBorderType_(A.NSBezelBorder)
        self._text = edit.documentView()
        self._text.setRichText_(False)
        self._text.setFont_(A.NSFont.systemFontOfSize_(13))
        self._text.setAllowsUndo_(True)
        self._text.setAutomaticQuoteSubstitutionEnabled_(False)
        self._text.setAutomaticDashSubstitutionEnabled_(False)

        self._excluded = _sized(
            A.NSPopUpButton.alloc().initWithFrame_pullsDown_(A.NSMakeRect(0, 0, 150, 24), True), 150.0)
        self._excluded.setTarget_(self)
        self._excluded.setAction_("include:")
        self._row_buttons = [self._button("play", "play:"), self._button("save", "saveText:"),
                             self._button("delete", "remove:"), self._button("exclude", "exclude:")]
        self._all = self._button("all", "removeAll:")
        self._send = self._button("send", "send:")
        done = self._button("done", "done:", "primary")
        self._status = form.label("", size=11.0, secondary=True)
        self._window, _ = _sheet([
            _bar([form.label(s("title"), size=15.0, weight=A.NSFontWeightSemibold)],
                 [self._status], W),
            scroll, form.wrapping_label(s("note"), W), edit,
            _bar(self._row_buttons, [], W),
            _bar([self._all, self._excluded], [self._send, done], W),
        ], W)

    @objc.python_method
    def present(self, parent):
        self._parent = parent
        self.reload()
        _fit(self._window, W)
        parent.beginSheet_completionHandler_(self._window, None)

    @objc.python_method
    def reload(self, select=0):
        self._items = self._store.list()
        self._table.reloadData()
        if self._items:
            row = min(select, len(self._items) - 1)
            self._table.selectRowIndexes_byExtendingSelection_(NSIndexSet.indexSetWithIndex_(row), False)
        self._status.setStringValue_(summary(self._store))
        self._excluded.removeAllItems()
        self._excluded.addItemWithTitle_(s("excluded"))
        for app in self._prefs.samples_excluded:
            self._excluded.menu().addItemWithTitle_action_keyEquivalent_(
                "✓ " + _app_info(app)[0], None, "").setRepresentedObject_(app)
        self._excluded.setEnabled_(bool(self._prefs.samples_excluded))
        self._show()
        if self._on_change is not None:
            self._on_change()

    @objc.python_method
    def _selected(self):
        row = self._table.selectedRow()
        return self._items[row] if 0 <= row < len(self._items) else None

    @objc.python_method
    def _show(self):
        item = self._selected()
        self._text.setString_(item["text"] if item else "")
        self._text.setEditable_(item is not None)
        for button in self._row_buttons:
            button.setEnabled_(item is not None)
        self._all.setEnabled_(bool(self._items))
        self._send.setEnabled_(bool(self._items))

    def numberOfRowsInTableView_(self, table):
        return len(self._items)

    def tableView_viewForTableColumn_row_(self, table, column, row):
        item, ident = self._items[row], str(column.identifier())
        if ident == "when":
            mark = "✓ " if item["checked"] else ""
            value = mark + time.strftime("%m.%d %H:%M", time.localtime(item["time"]))
        elif ident == "app":
            value = _app_info(item["app"])[0]
        else:
            value = " ".join(item["text"].split())
        cell = A.NSTableCellView.alloc().initWithFrame_(A.NSMakeRect(0, 0, 100, 24))
        text = form.label(value, secondary=ident != "text")
        text.setLineBreakMode_(A.NSLineBreakByTruncatingTail)
        text.setContentCompressionResistancePriority_forOrientation_(250, 0)
        cell.addSubview_(text)
        A.NSLayoutConstraint.activateConstraints_([
            text.leadingAnchor().constraintEqualToAnchor_constant_(cell.leadingAnchor(), 2.0),
            text.trailingAnchor().constraintEqualToAnchor_constant_(cell.trailingAnchor(), -2.0),
            text.centerYAnchor().constraintEqualToAnchor_(cell.centerYAnchor())])
        return cell

    def tableViewSelectionDidChange_(self, _notification):
        self._stop()
        self._show()

    @objc.python_method
    def _stop(self):
        if self._sound is not None:
            self._sound.stop()
            self._sound = None

    @objc.typedSelector(b"v@:@")
    def play_(self, _sender):
        item = self._selected()
        self._stop()
        if item is None:
            return
        try:
            data = self._store.wav(item["id"])
        except Exception:
            A.NSBeep()
            return
        self._sound = A.NSSound.alloc().initWithData_(NSData.dataWithBytes_length_(data, len(data)))
        if self._sound is not None:
            self._sound.play()

    @objc.typedSelector(b"v@:@")
    def saveText_(self, _sender):
        item, text = self._selected(), str(self._text.string()).strip()
        if item is None or not text:
            A.NSBeep()
            return
        # A corrected text has to be sent again.
        self._store.update(item["id"], text=text, checked=True, sent=False)
        self.reload(self._table.selectedRow() + 1)

    @objc.typedSelector(b"v@:@")
    def remove_(self, _sender):
        item = self._selected()
        if item is not None:
            self._stop()
            self._store.delete(item["id"])
            self.reload(self._table.selectedRow())

    @objc.typedSelector(b"v@:@")
    def exclude_(self, _sender):
        item = self._selected()
        if item is not None:
            self._prefs.samples_excluded = [*self._prefs.samples_excluded, item["app"]]
            self.reload(self._table.selectedRow())

    @objc.typedSelector(b"v@:@")
    def include_(self, sender):
        app = sender.selectedItem().representedObject()
        self._prefs.samples_excluded = [x for x in self._prefs.samples_excluded if x != app]
        self.reload(max(0, self._table.selectedRow()))

    @objc.python_method
    def _alert(self, title, info, buttons, done=None, accessory=None):
        alert = A.NSAlert.alloc().init()
        alert.setMessageText_(title)
        alert.setInformativeText_(info)
        for b in buttons:
            alert.addButtonWithTitle_(b)
        if accessory is not None:
            alert.setAccessoryView_(accessory)
        alert.beginSheetModalForWindow_completionHandler_(
            self._window, lambda r: done() if done and r == A.NSAlertFirstButtonReturn else None)

    @objc.typedSelector(b"v@:@")
    def removeAll_(self, _sender):
        def go():
            self._stop()
            self._store.delete_all()
            self.reload()
        self._alert(s("all.confirm"), s("all.info"), [s("delete"), s("cancel")], go)

    @objc.typedSelector(b"v@:@")
    def send_(self, _sender):
        new = [x for x in self._items if not x["sent"]]
        if not new:
            self._alert(s("send.none"), "", [s("done")])
            return
        self._send.setEnabled_(False)

        def find():
            try:
                found = samples.destinations()
            except Exception:
                found = []
            _main(lambda: self._choose(new, found))
        threading.Thread(target=find, daemon=True).start()

    @objc.python_method
    def _choose(self, new, found):
        self._send.setEnabled_(True)
        if not found:
            self._alert(s("send.nobody"), s("send.nobody.info"), [s("done")])
            return
        popup = A.NSPopUpButton.alloc().initWithFrame_pullsDown_(A.NSMakeRect(0, 0, 230, 26), False)
        for name, address in found:
            popup.menu().addItemWithTitle_action_keyEquivalent_(name, None, "").setRepresentedObject_(address)

        def go():
            address = str(popup.selectedItem().representedObject())
            self._send.setEnabled_(False)
            self._status.setStringValue_(s("sending"))

            def work():
                try:
                    result = s("sent", name=samples.send(self._store, new, address))
                except Exception:
                    result = s("failed")
                _main(lambda: self._sent(result))
            threading.Thread(target=work, daemon=True).start()
        self._alert(s("send.title", n=len(new)), s("send.info"),
                    [s("send").rstrip("…"), s("cancel")], go, popup)

    @objc.python_method
    def _sent(self, result):
        self.reload(max(0, self._table.selectedRow()))
        self._status.setStringValue_(result)

    @objc.typedSelector(b"v@:@")
    def done_(self, _sender):
        self._stop()
        if self._parent is not None:
            self._parent.endSheet_(self._window)
