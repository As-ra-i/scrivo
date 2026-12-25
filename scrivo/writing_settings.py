"""Sheets behind the Writing settings: the dictionary manager and app rules.

Both are plain windows presented as sheets on the settings window. They read
and write through the preferences object only, so the dictation logic stays
out of the UI.
"""

import objc
from AppKit import (
    NSAlert,
    NSAlertFirstButtonReturn,
    NSBackingStoreBuffered,
    NSBeep,
    NSBezelBorder,
    NSColor,
    NSFont,
    NSFontAttributeName,
    NSFontWeightSemibold,
    NSLayoutAttributeLeading,
    NSLayoutConstraint,
    NSLineBreakByTruncatingTail,
    NSMakeRect,
    NSMenuItem,
    NSObject,
    NSOpenPanel,
    NSPopUpButton,
    NSScrollView,
    NSSearchField,
    NSStackView,
    NSTableCellView,
    NSTableColumn,
    NSTableView,
    NSTextField,
    NSTextView,
    NSView,
    NSWindow,
    NSWindowStyleMaskTitled,
    NSWorkspace,
)
from Foundation import NSBundle, NSFileManager, NSIndexSet, NSString, NSURL

from scrivo import form
from scrivo.writing_labels import w

INSET = 20.0
DICT_W = 480.0
EDITOR_W = 380.0
PROFILE_W = 400.0

KINDS = ("replacement", "snippet")  # words have their own field
GROUPS = ("chat", "assistant", "document", "code")
RULES = ("trim_period", "protect_code")


def _sized(view, width=None, height=None):
    view.setTranslatesAutoresizingMaskIntoConstraints_(False)
    if width is not None:
        view.widthAnchor().constraintEqualToConstant_(width).setActive_(True)
    if height is not None:
        view.heightAnchor().constraintEqualToConstant_(height).setActive_(True)
    return view


def _bar(leading, trailing, width):
    """One line of controls: some on the leading edge, some on the trailing."""
    bar = form.hstack([])
    for view in leading:
        bar.addView_inGravity_(view, 1)  # NSStackViewGravityLeading
    for view in trailing:
        bar.addView_inGravity_(view, 3)  # NSStackViewGravityTrailing
    bar.widthAnchor().constraintEqualToConstant_(width).setActive_(True)
    return bar


def _button(key, target, action, variant="secondary", key_equivalent=None):
    button = form.capsule(w(key), target, action, variant, small=True)
    if key_equivalent:
        button.setKeyEquivalent_(key_equivalent)
    return button


def _content_rect(content, width):
    """Sheet content size: a fixed column plus INSET on every side."""
    content.layoutSubtreeIfNeeded()
    return NSMakeRect(0, 0, width + 2 * INSET, content.fittingSize().height)


def _sheet(views, width, spacing=12.0):
    """A sheet window holding a ``width`` wide column of ``views``.

    The column is pinned INSET from all four edges with explicit constraints,
    so every sheet has the same margins whatever its content or direction.
    """
    stack = NSStackView.stackViewWithViews_(views)
    stack.setOrientation_(1)  # vertical
    stack.setAlignment_(NSLayoutAttributeLeading)
    stack.setSpacing_(spacing)
    stack.setTranslatesAutoresizingMaskIntoConstraints_(False)
    content = NSView.alloc().initWithFrame_(NSMakeRect(0, 0, width + 2 * INSET, 200))
    content.addSubview_(stack)
    NSLayoutConstraint.activateConstraints_([
        stack.widthAnchor().constraintEqualToConstant_(width),
        stack.leadingAnchor().constraintEqualToAnchor_constant_(content.leadingAnchor(), INSET),
        stack.trailingAnchor().constraintEqualToAnchor_constant_(content.trailingAnchor(), -INSET),
        stack.topAnchor().constraintEqualToAnchor_constant_(content.topAnchor(), INSET),
        stack.bottomAnchor().constraintEqualToAnchor_constant_(content.bottomAnchor(), -INSET),
    ])
    form.apply_layout_direction(content)
    window = NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
        _content_rect(content, width), NSWindowStyleMaskTitled, NSBackingStoreBuffered, True,
    )
    window.setReleasedWhenClosed_(False)
    window.setContentView_(content)
    return window, stack


def _fit(window, width):
    """Resize a sheet to its content, keeping the top edge fixed."""
    frame = window.frame()
    new = window.frameRectForContentRect_(_content_rect(window.contentView(), width))
    new.origin.x = frame.origin.x + (frame.size.width - new.size.width) / 2
    new.origin.y = frame.origin.y + frame.size.height - new.size.height
    window.setFrame_display_animate_(new, True, bool(window.isVisible()))


def _text_width(text, size=13.0):
    attrs = {NSFontAttributeName: NSFont.systemFontOfSize_(size)}
    return NSString.stringWithString_(text).sizeWithAttributes_(attrs).width


def _same_entry(a, b):
    """True when two entries share the stored identity: kind and source."""
    if not a or not b:
        return False
    return (a.get("kind"), str(a.get("source") or "").casefold()) == (
        b.get("kind"), str(b.get("source") or "").casefold()
    )


def _title(key):
    return form.label(w(key), size=15.0, weight=NSFontWeightSemibold)


def _caption(key):
    return form.label(w(key), size=11.0, secondary=True)


# --- Dictionary -----------------------------------------------------------------


class DictionarySheetController(NSObject):
    """Search, add, edit and delete dictionary words, replacements and snippets."""

    def initWithPreferences_onChange_(self, prefs, on_change):
        self = objc.super(DictionarySheetController, self).init()
        if self is None:
            return None
        self._prefs = prefs
        self._on_change = on_change
        self._parent = None
        self._entries = []
        self._rows = []  # indexes into _entries that match the search
        self._editing = None  # entry being edited, or None for a new one
        self._build()
        self._build_editor()
        return self

    @objc.python_method
    def _build(self):
        self._search = _sized(
            NSSearchField.alloc().initWithFrame_(NSMakeRect(0, 0, 180, 22)), width=180.0
        )
        self._search.setPlaceholderString_(w("search"))
        self._search.setTarget_(self)
        self._search.setAction_("searchChanged:")

        table = NSTableView.alloc().initWithFrame_(NSMakeRect(0, 0, DICT_W, 260))
        # Type and source fit their longest label in the current language (up
        # to a cap); the two text columns share whatever width is left.
        kind_w = self._label_column_width("kind", ["kind." + kind for kind in KINDS], 132.0)
        origin_w = self._label_column_width(
            "origin", ["origin.manual", "origin.learned"], 104.0
        )
        rest = DICT_W - kind_w - origin_w - 16.0
        for ident, width, fixed in (
            ("source", round(rest * 0.45), False), ("target", round(rest * 0.55), False),
            ("kind", kind_w, True), ("origin", origin_w, True),
        ):
            column = NSTableColumn.alloc().initWithIdentifier_(ident)
            column.setTitle_(w("col." + ident))
            column.setHeaderToolTip_(w("col." + ident))
            column.setWidth_(width)
            column.setMinWidth_(44.0 if fixed else 80.0)
            if fixed:
                column.setResizingMask_(2)  # user resizing only
            table.addTableColumn_(column)
        if hasattr(table, "setStyle_"):
            table.setStyle_(1)  # NSTableViewStyleFullWidth
        table.setColumnAutoresizingStyle_(1)  # uniform
        table.setRowHeight_(24.0)
        table.setUsesAlternatingRowBackgroundColors_(True)
        table.setAllowsMultipleSelection_(False)
        table.setDataSource_(self)
        table.setDelegate_(self)
        table.setTarget_(self)
        table.setDoubleAction_("editEntry:")
        self._table = table

        scroll = _sized(
            NSScrollView.alloc().initWithFrame_(NSMakeRect(0, 0, DICT_W, 260)),
            width=DICT_W, height=260.0,
        )
        scroll.setBorderType_(NSBezelBorder)
        scroll.setHasVerticalScroller_(True)
        scroll.setAutohidesScrollers_(True)
        scroll.setDocumentView_(table)
        table.sizeToFit()

        self._edit_button = _button("edit", self, "editEntry:")
        self._delete_button = _button("delete", self, "deleteEntry:")
        self._window, _ = _sheet([
            _bar([_title("dict.title")], [self._search], DICT_W),
            scroll,
            form.wrapping_label(w("dict.note"), DICT_W),
            _bar(
                [_button("add", self, "addEntry:"), self._edit_button, self._delete_button],
                [_button("done", self, "done:", "primary", "\r")],
                DICT_W,
            ),
        ], DICT_W)

    @objc.python_method
    def _label_column_width(self, ident, keys, cap):
        """Width for a column of short labels, header included."""
        widest = max(_text_width(w(key)) for key in keys + ["col." + ident])
        return float(min(cap, max(56.0, round(widest) + 22.0)))

    @objc.python_method
    def _build_editor(self):
        self._editor_title = _title("editor.add")
        self._kind_popup = _sized(
            NSPopUpButton.alloc().initWithFrame_pullsDown_(NSMakeRect(0, 0, 180, 24), False),
            width=180.0,
        )
        self._kind_popup.addItemsWithTitles_([w("kind." + kind) for kind in KINDS])
        self._kind_popup.setTarget_(self)
        self._kind_popup.setAction_("kindChanged:")
        self._kind_hint = form.wrapping_label("", EDITOR_W)

        self._source_label = _caption("editor.source.phrase")
        self._source_field = _sized(
            NSTextField.alloc().initWithFrame_(NSMakeRect(0, 0, EDITOR_W, 22)), width=EDITOR_W
        )

        self._target_label = _caption("editor.target")
        self._target_scroll = _sized(NSTextView.scrollableTextView(), EDITOR_W, 96.0)
        self._target_scroll.setBorderType_(NSBezelBorder)
        self._target_view = self._target_scroll.documentView()
        self._target_view.setRichText_(False)
        self._target_view.setFont_(self._source_field.font())
        self._target_view.setAllowsUndo_(True)
        # Snippets are inserted verbatim, so leave quotes and dashes alone.
        self._target_view.setAutomaticQuoteSubstitutionEnabled_(False)
        self._target_view.setAutomaticDashSubstitutionEnabled_(False)
        self._target_view.setAutomaticTextReplacementEnabled_(False)

        self._error_label = form.wrapping_label(" ", EDITOR_W, secondary=False)
        self._error_label.setTextColor_(NSColor.systemRedColor())

        kind_label = _caption("editor.kind")
        self._editor, stack = _sheet([
            self._editor_title,
            kind_label, self._kind_popup, self._kind_hint,
            self._source_label, self._source_field,
            self._target_label, self._target_scroll,
            self._error_label,
            _bar([], [
                _button("cancel", self, "cancelEntry:", key_equivalent="\x1b"),
                _button("save", self, "saveEntry:", "primary", "\r"),
            ], EDITOR_W),
        ], EDITOR_W)
        for caption in (kind_label, self._source_label, self._target_label):
            stack.setCustomSpacing_afterView_(4.0, caption)
        stack.setCustomSpacing_afterView_(6.0, self._kind_popup)
        stack.setCustomSpacing_afterView_(4.0, self._target_scroll)

    # --- Presenting ---

    @objc.python_method
    def present(self, parent):
        self._parent = parent
        self._search.setStringValue_("")
        self.reload()
        parent.beginSheet_completionHandler_(self._window, None)

    @objc.typedSelector(b"v@:@")
    def done_(self, _sender):
        if self._parent is not None:
            self._parent.endSheet_(self._window)

    # --- Data ---

    @objc.python_method
    def _load(self):
        return [dict(entry) for entry in (self._prefs.dictionary_entries or [])]

    @objc.python_method
    def reload(self, select=None):
        """Re-read the entries from preferences and apply the search."""
        self._entries = self._load()
        query = str(self._search.stringValue()).strip().lower()
        self._rows = [
            index for index, entry in enumerate(self._entries)
            if entry.get("kind") in KINDS
            and (query in str(entry.get("source", "")).lower()
                 or query in str(entry.get("target", "")).lower())
        ]
        self._table.reloadData()
        index = self._find(self._entries, select)
        if index in self._rows:
            row = self._rows.index(index)
            self._table.selectRowIndexes_byExtendingSelection_(
                NSIndexSet.indexSetWithIndex_(row), False
            )
            self._table.scrollRowToVisible_(row)
        self._refresh_buttons()

    @objc.python_method
    def _find(self, entries, entry):
        """Index of the stored entry with ``entry``'s kind and source, or None."""
        for index, candidate in enumerate(entries):
            if _same_entry(candidate, entry):
                return index
        return None

    @objc.python_method
    def _replace(self, old, new):
        """Swap ``old`` for ``new`` (add when old is None, delete when new is None).

        Works on a fresh copy so entries added elsewhere meanwhile are kept.
        ``old`` is found by kind and source, not by equality: dictation updates
        an entry's usage counts while this sheet is open, and a stale copy
        must still edit or delete the stored entry instead of adding a twin.
        Returns an error label key, or None on success.
        """
        entries = self._load()
        index = self._find(entries, old)
        if new is None:
            if index is None:  # already gone
                self.reload()
                return None
            del entries[index]
        elif index is None:
            entries.append(new)
        else:
            if _same_entry(entries[index], new):
                # Same phrase: keep the usage recorded since the copy was made.
                new = {**entries[index], "target": new.get("target", ""),
                       "source": new["source"], "origin": new.get("origin", "manual")}
            entries[index] = new
        try:
            self._prefs.dictionary_entries = entries
        except ValueError:
            return "err.invalid"
        except OSError:
            return "err.save"
        self.reload(select=new)
        if self._on_change is not None:
            self._on_change()
        return None

    @objc.python_method
    def _selected(self):
        row = self._table.selectedRow()
        if 0 <= row < len(self._rows):
            return self._entries[self._rows[row]]
        return None

    @objc.python_method
    def _refresh_buttons(self):
        selected = self._selected() is not None
        self._edit_button.setEnabled_(selected)
        self._delete_button.setEnabled_(selected)

    # --- Table ---

    def numberOfRowsInTableView_(self, table):
        return len(self._rows)

    def tableView_viewForTableColumn_row_(self, table, column, row):
        ident = str(column.identifier())
        cell = table.makeViewWithIdentifier_owner_(ident, self)
        if cell is None:
            cell = NSTableCellView.alloc().initWithFrame_(NSMakeRect(0, 0, 100, 24))
            cell.setIdentifier_(ident)
            text = form.label("", secondary=ident in ("kind", "origin"))
            text.setLineBreakMode_(NSLineBreakByTruncatingTail)
            text.setContentCompressionResistancePriority_forOrientation_(250, 0)
            cell.addSubview_(text)
            cell.setTextField_(text)
            NSLayoutConstraint.activateConstraints_([
                text.leadingAnchor().constraintEqualToAnchor_constant_(cell.leadingAnchor(), 2.0),
                text.trailingAnchor().constraintEqualToAnchor_constant_(cell.trailingAnchor(), -2.0),
                text.centerYAnchor().constraintEqualToAnchor_(cell.centerYAnchor()),
            ])
        entry = self._entries[self._rows[row]]
        value = full = str(entry.get(ident) or "")
        if ident == "target":
            value = " ⏎ ".join(full.splitlines())
        elif ident == "kind":
            value = full = w("kind." + (full or "replacement"))
        elif ident == "origin":
            value = full = w("origin." + (full or "manual"))
        cell.textField().setStringValue_(value)
        # Show the whole text on hover whenever the cell can't.
        clipped = "\n" in full or _text_width(value) > column.width() - 6.0
        if len(full) > 600:
            full = full[:600].rstrip() + "…"
        cell.setToolTip_(full if clipped and full else None)
        return cell

    def tableViewSelectionDidChange_(self, _notification):
        self._refresh_buttons()

    @objc.typedSelector(b"v@:@")
    def searchChanged_(self, _sender):
        self.reload()

    # --- Add, edit, delete ---

    @objc.typedSelector(b"v@:@")
    def addEntry_(self, _sender):
        self._open_editor(None)

    @objc.typedSelector(b"v@:@")
    def editEntry_(self, _sender):
        entry = self._selected()
        if entry is not None:
            self._open_editor(entry)

    @objc.python_method
    def _open_editor(self, entry):
        self._editing = entry
        entry = entry or {}
        kind = str(entry.get("kind") or "replacement")
        self._kind_popup.selectItemAtIndex_(KINDS.index(kind) if kind in KINDS else 0)
        self._editor_title.setStringValue_(w("editor.edit" if self._editing else "editor.add"))
        self._source_field.setStringValue_(str(entry.get("source") or ""))
        self._target_view.setString_(str(entry.get("target") or ""))
        self._error_label.setStringValue_(" ")
        self._apply_kind()
        self._window.beginSheet_completionHandler_(self._editor, None)
        self._editor.makeFirstResponder_(self._source_field)

    @objc.python_method
    def _kind(self):
        return KINDS[max(0, self._kind_popup.indexOfSelectedItem())]

    @objc.python_method
    def _apply_kind(self):
        kind = self._kind()
        self._kind_hint.setStringValue_(w("editor.hint." + kind))
        self._source_label.setStringValue_(w("editor.source.phrase"))
        _fit(self._editor, EDITOR_W)

    @objc.typedSelector(b"v@:@")
    def kindChanged_(self, _sender):
        self._apply_kind()

    @objc.typedSelector(b"v@:@")
    def cancelEntry_(self, _sender):
        self._window.endSheet_(self._editor)

    @objc.typedSelector(b"v@:@")
    def saveEntry_(self, _sender):
        kind = self._kind()
        source = str(self._source_field.stringValue()).strip()
        target = str(self._target_view.string())
        old = self._editing
        error = None
        if not source:
            error = "err.source"
        elif not target.strip():
            error = "err.target"
        else:
            try:
                from scrivo.dictionary import make_entry

                entry = make_entry(
                    kind, source, target, origin=str((old or {}).get("origin") or "manual")
                )
                error = self._replace(old, entry)
            except ValueError:
                error = "err.invalid"
        if error:
            self._error_label.setStringValue_(w(error))
            _fit(self._editor, EDITOR_W)
            return
        self._window.endSheet_(self._editor)

    @objc.typedSelector(b"v@:@")
    def deleteEntry_(self, _sender):
        entry = self._selected()
        if entry is None:
            return
        alert = NSAlert.alloc().init()
        alert.setMessageText_(w("delete.confirm", name=str(entry.get("source") or "")))
        alert.setInformativeText_(w("delete.info"))
        delete = alert.addButtonWithTitle_(w("delete"))
        if hasattr(delete, "setHasDestructiveAction_"):
            delete.setHasDestructiveAction_(True)
        alert.addButtonWithTitle_(w("cancel"))
        alert.beginSheetModalForWindow_completionHandler_(
            self._window, lambda response: self._delete_confirmed(response, entry)
        )

    @objc.python_method
    def _delete_confirmed(self, response, entry):
        if response == NSAlertFirstButtonReturn and self._replace(entry, None):
            NSBeep()


# --- App rules --------------------------------------------------------------------


def _app_info(bundle_id):
    """(display name, 16pt icon or None) for an installed app's bundle id."""
    workspace = NSWorkspace.sharedWorkspace()
    url = workspace.URLForApplicationWithBundleIdentifier_(bundle_id)
    if url is None:
        return bundle_id, None
    path = url.path()
    name = str(NSFileManager.defaultManager().displayNameAtPath_(path))
    if name.endswith(".app"):
        name = name[:-4]
    icon = workspace.iconForFile_(path)
    if icon is not None:
        icon.setSize_((16.0, 16.0))
    return name or bundle_id, icon


class AppProfilesSheetController(NSObject):
    """Writing rules per app kind (chat, assistant, document, code) or single app."""

    def initWithPreferences_onChange_(self, prefs, on_change):
        self = objc.super(AppProfilesSheetController, self).init()
        if self is None:
            return None
        self._prefs = prefs
        self._on_change = on_change
        self._parent = None
        self._key = GROUPS[0]
        # Apps picked in this session; they persist once a rule is changed.
        self._apps = []
        self._build()
        return self

    @objc.python_method
    def _build(self):
        self._target_popup = _sized(
            NSPopUpButton.alloc().initWithFrame_pullsDown_(NSMakeRect(0, 0, 230, 24), False),
            width=230.0,
        )
        self._target_popup.setTarget_(self)
        self._target_popup.setAction_("targetChanged:")

        self._switches = []
        rows = []
        for index, rule in enumerate(RULES):
            control = form.switch(self, "ruleToggled:", False)
            control.setTag_(index)
            self._switches.append(control)
            rows.append(form.row(w("rule." + rule), control))
        rules, self._note = form.section(None, rows, footnote=" ", width=PROFILE_W)

        self._reset_button = _button("prof.reset", self, "resetTarget:")
        self._remove_button = _button("prof.remove_app", self, "removeApp:")
        self._window, _ = _sheet([
            _title("prof.title"),
            _bar([self._target_popup], [_button("prof.add_app", self, "addApp:")], PROFILE_W),
            rules,
            _bar(
                [self._reset_button, self._remove_button],
                [_button("done", self, "done:", "primary", "\r")],
                PROFILE_W,
            ),
        ], PROFILE_W)

    # --- Presenting ---

    @objc.python_method
    def present(self, parent):
        self._parent = parent
        self.reload()
        parent.beginSheet_completionHandler_(self._window, None)

    @objc.typedSelector(b"v@:@")
    def done_(self, _sender):
        if self._parent is not None:
            self._parent.endSheet_(self._window)

    # --- Data ---

    @objc.python_method
    def _profiles(self):
        return {
            str(key): dict(value or {})
            for key, value in dict(self._prefs.app_profiles or {}).items()
        }

    @objc.python_method
    def _save(self, profiles):
        try:
            self._prefs.app_profiles = profiles
        except (ValueError, OSError):
            NSBeep()
        self._show_target()
        if self._on_change is not None:
            self._on_change()

    @objc.python_method
    def reload(self):
        """Rebuild the target menu from preferences and show the current target."""
        apps = [key for key in self._profiles() if key not in GROUPS]
        apps += [key for key in self._apps if key not in apps]
        if self._key not in GROUPS and self._key not in apps:
            self._key = GROUPS[0]

        self._target_popup.removeAllItems()
        menu = self._target_popup.menu()
        for group in GROUPS:
            item = menu.addItemWithTitle_action_keyEquivalent_(w("group." + group), None, "")
            item.setRepresentedObject_(group)
        if apps:
            menu.addItem_(NSMenuItem.separatorItem())
        for bundle_id in apps:
            name, icon = _app_info(bundle_id)
            item = menu.addItemWithTitle_action_keyEquivalent_(name, None, "")
            item.setRepresentedObject_(bundle_id)
            item.setToolTip_(bundle_id)
            if icon is not None:
                item.setImage_(icon)
        self._target_popup.selectItemAtIndex_(
            self._target_popup.indexOfItemWithRepresentedObject_(self._key)
        )
        self._show_target()

    @objc.python_method
    def _show_target(self):
        from scrivo.profiles import profile_values

        values = profile_values(self._prefs, self._key) or {}
        for control, rule in zip(self._switches, RULES):
            control.setState_(1 if values.get(rule) else 0)
        is_group = self._key in GROUPS
        self._reset_button.setEnabled_(bool(self._profiles().get(self._key)))
        self._remove_button.setHidden_(is_group)
        note = w("prof.note.group" if is_group else "prof.note.app")
        if not self._prefs.app_profiles_enabled:
            note = w("prof.note.off")
        self._note.setStringValue_(note)
        _fit(self._window, PROFILE_W)

    # --- Actions ---

    @objc.typedSelector(b"v@:@")
    def targetChanged_(self, sender):
        key = sender.selectedItem().representedObject()
        if key is not None:
            self._key = str(key)
        self._show_target()

    @objc.typedSelector(b"v@:@")
    def ruleToggled_(self, sender):
        profiles = self._profiles()
        override = profiles.get(self._key, {})
        override[RULES[sender.tag()]] = sender.state() == 1
        profiles[self._key] = override
        self._save(profiles)

    @objc.typedSelector(b"v@:@")
    def resetTarget_(self, _sender):
        profiles = self._profiles()
        profiles.pop(self._key, None)
        if self._key not in GROUPS and self._key not in self._apps:
            self._apps.append(self._key)  # keep the app listed, now at defaults
        self._save(profiles)

    @objc.typedSelector(b"v@:@")
    def removeApp_(self, _sender):
        if self._key in GROUPS:
            return
        profiles = self._profiles()
        profiles.pop(self._key, None)
        if self._key in self._apps:
            self._apps.remove(self._key)
        self._key = GROUPS[0]
        self._save(profiles)
        self.reload()

    @objc.typedSelector(b"v@:@")
    def addApp_(self, _sender):
        panel = NSOpenPanel.openPanel()
        panel.setAllowedFileTypes_(["app"])
        panel.setCanChooseFiles_(True)
        panel.setCanChooseDirectories_(False)
        panel.setAllowsMultipleSelection_(False)
        panel.setDirectoryURL_(NSURL.fileURLWithPath_("/Applications"))
        panel.setMessage_(w("prof.choose"))
        panel.beginSheetModalForWindow_completionHandler_(
            self._window, lambda response: self._app_chosen(response, panel)
        )

    @objc.python_method
    def _app_chosen(self, response, panel):
        if response != 1:  # NSModalResponseOK
            return
        bundle = NSBundle.bundleWithURL_(panel.URL())
        bundle_id = bundle.bundleIdentifier() if bundle is not None else None
        if not bundle_id:
            NSBeep()
            return
        self._key = str(bundle_id)
        if self._key not in self._apps:
            self._apps.append(self._key)
        self.reload()
