"""A companion to System Settings. Never reads or controls other windows.

Each macOS version gets only its own route: one switch through 27.2, the
override with five confirmations from 27.3. That longer one fits on one page, because nobody should have to
switch back here between clicks. Buttons are drawn with the exact words
System Settings uses, and the one that looks right but isn't is crossed out.
"""

import AppKit as A
import objc

from scrivo import APP_NAME, form, permissions, system_labels
from scrivo.permissions import Pane, label
from scrivo.tour_labels import tour

_WIDTH = 340
_INSET = 20
_BADGE = 20
_TEXT_W = _WIDTH - 2 * _INSET - _BADGE - 10


class Tint(A.NSView):
    """A rounded fill that follows light and dark appearance."""

    def wantsUpdateLayer(self):
        return True

    def updateLayer(self):
        layer = self.layer()
        layer.setCornerRadius_(self._radius)
        layer.setBackgroundColor_(self._color.colorWithAlphaComponent_(self._alpha).CGColor())


def tint(color, alpha, radius):
    view = Tint.alloc().init()
    view._color, view._alpha, view._radius = color, alpha, radius
    view.setWantsLayer_(True)
    view.setTranslatesAutoresizingMaskIntoConstraints_(False)
    return view


def pinned(outer, inner, x, y):
    """Put ``inner`` in ``outer`` with fixed padding."""
    outer.addSubview_(inner)
    A.NSLayoutConstraint.activateConstraints_([
        inner.leadingAnchor().constraintEqualToAnchor_constant_(outer.leadingAnchor(), x),
        inner.trailingAnchor().constraintEqualToAnchor_constant_(outer.trailingAnchor(), -x),
        inner.topAnchor().constraintEqualToAnchor_constant_(outer.topAnchor(), y),
        inner.bottomAnchor().constraintEqualToAnchor_constant_(outer.bottomAnchor(), -y),
    ])
    return outer


def column(views, spacing):
    stack = A.NSStackView.stackViewWithViews_(views)
    stack.setTranslatesAutoresizingMaskIntoConstraints_(False)
    stack.setOrientation_(A.NSUserInterfaceLayoutOrientationVertical)
    stack.setAlignment_(A.NSLayoutAttributeLeading)
    stack.setSpacing_(spacing)
    return stack


def number_badge(number):
    badge = tint(A.NSColor.controlAccentColor(), 1.0, _BADGE / 2)
    text = form.label(str(number), size=11, weight=A.NSFontWeightBold)
    text.setTextColor_(A.NSColor.whiteColor())
    badge.addSubview_(text)
    A.NSLayoutConstraint.activateConstraints_([
        badge.widthAnchor().constraintEqualToConstant_(_BADGE),
        badge.heightAnchor().constraintEqualToConstant_(_BADGE),
        text.centerXAnchor().constraintEqualToAnchor_(badge.centerXAnchor()),
        text.centerYAnchor().constraintEqualToAnchor_(badge.centerYAnchor()),
    ])
    return badge


def switch_picture():
    """A switch that is on. A real one here would look clickable, or, disabled, off."""
    track = tint(A.NSColor.systemGreenColor(), 1.0, 9)
    knob = tint(A.NSColor.whiteColor(), 1.0, 7)
    track.addSubview_(knob)
    A.NSLayoutConstraint.activateConstraints_([
        track.widthAnchor().constraintEqualToConstant_(32),
        track.heightAnchor().constraintEqualToConstant_(18),
        knob.widthAnchor().constraintEqualToConstant_(14),
        knob.heightAnchor().constraintEqualToConstant_(14),
        knob.centerYAnchor().constraintEqualToAnchor_(track.centerYAnchor()),
        knob.trailingAnchor().constraintEqualToAnchor_constant_(track.trailingAnchor(), -2),
    ])
    return track


class PermissionGuide(A.NSObject):
    @objc.python_method
    def build(self, pane, path, filename):
        self._pane = pane
        self._path = path
        self._file = filename
        self._fixing = None
        self.window = A.NSPanel.alloc().initWithContentRect_styleMask_backing_defer_(
            A.NSMakeRect(0, 0, _WIDTH, 400),
            A.NSWindowStyleMaskTitled | A.NSWindowStyleMaskClosable
            | A.NSWindowStyleMaskMiniaturizable | A.NSWindowStyleMaskUtilityWindow,
            A.NSBackingStoreBuffered, False)
        self.window.setReleasedWhenClosed_(False)
        self.window.setHidesOnDeactivate_(False)
        # Useful only while it can be read, so it stays above System Settings,
        # on every Space. It opens at the screen edge and can be dragged away
        # from anything it covers.
        self.window.setLevel_(A.NSFloatingWindowLevel)
        self.window.setCollectionBehavior_(
            A.NSWindowCollectionBehaviorCanJoinAllSpaces
            | A.NSWindowCollectionBehaviorFullScreenAuxiliary)
        self.window.setTitle_(label("help"))
        self.window.setMovableByWindowBackground_(True)
        self._stack = A.NSStackView.alloc().init()
        self._stack.setOrientation_(A.NSUserInterfaceLayoutOrientationVertical)
        self._stack.setAlignment_(A.NSLayoutAttributeLeading)
        self._stack.setSpacing_(16)
        self._stack.setTranslatesAutoresizingMaskIntoConstraints_(False)
        # Real constraints: a stack ignores its trailing inset when mirrored.
        self._root = pinned(A.NSView.alloc().init(), self._stack, _INSET, 17)
        self.window.setContentView_(self._root)
        return self

    @objc.python_method
    def _button(self, text, *, avoid=False):
        """A picture of a System Settings button. Not clickable here."""
        color = A.NSColor.systemRedColor() if avoid else A.NSColor.systemGreenColor()
        icon = form.symbol("xmark.circle.fill" if avoid else "checkmark.circle.fill", color, 14)
        title = form.wrapping_label(text, _TEXT_W - 48, size=12.5, secondary=avoid)
        if not avoid:
            title.setFont_(A.NSFont.systemFontOfSize_weight_(12.5, A.NSFontWeightSemibold))
        chip = tint(A.NSColor.labelColor() if avoid else color, 0.05 if avoid else 0.14, 8)
        return pinned(chip, form.hstack([icon, title], spacing=7), 10, 7)

    @objc.python_method
    def _review(self, names):
        """The five consent rows, each with its own button."""
        rows = []
        for name in system_labels.REVIEW:
            pill = pinned(tint(A.NSColor.systemGreenColor(), 0.18, 7),
                          form.label(names["ok"], size=11, weight=A.NSFontWeightSemibold), 8, 2)
            pill.setContentCompressionResistancePriority_forOrientation_(1000, 0)
            text = form.wrapping_label(names[name], _TEXT_W - 80, size=11.5, secondary=False)
            text.setContentHuggingPriority_forOrientation_(1, 0)
            line = form.hstack([text, pill], spacing=8)
            line.widthAnchor().constraintEqualToConstant_(_TEXT_W - 20).setActive_(True)
            rows.append(line)
        return pinned(tint(A.NSColor.labelColor(), 0.05, 8), column(rows, 7), 10, 9)

    @objc.python_method
    def _step(self, title, extras=()):
        self._count += 1
        heading = form.wrapping_label(title, _TEXT_W, size=13, secondary=False)
        heading.setFont_(A.NSFont.systemFontOfSize_weight_(13, A.NSFontWeightSemibold))
        body = column([heading, *extras], 7)
        body.widthAnchor().constraintEqualToConstant_(_TEXT_W).setActive_(True)
        line = form.hstack([number_badge(self._count), body], spacing=10)
        line.setAlignment_(A.NSLayoutAttributeTop)
        self._stack.addArrangedSubview_(line)

    @objc.python_method
    def _hint(self, text, width=_TEXT_W):
        return form.wrapping_label(text, width, size=11.5)

    @objc.python_method
    def update(self, *, fixing):
        """Show the route for a new grant, or the way out of a limited one.

        Limited grants exist only from 27.3.
        """
        if fixing == self._fixing:
            return
        self._fixing = fixing
        for view in list(self._stack.arrangedSubviews()):
            self._stack.removeArrangedSubview_(view)
            view.removeFromSuperview()
        self._count = 0

        full = _WIDTH - 2 * _INSET
        heading = form.wrapping_label(
            tour("fix.title" if fixing else "guide.title"), full, size=15, secondary=False)
        heading.setFont_(A.NSFont.systemFontOfSize_weight_(15, A.NSFontWeightBold))
        intro = tour("guide.why")
        if fixing:
            intro = tour("fix.text", app=APP_NAME,
                         choose_apps=system_labels.current()["choose_apps"])
        self._stack.addArrangedSubview_(column([heading, self._hint(intro, full)], 5))
        if self._pane == Pane.OVERRIDE:
            self._override_steps(fixing)
        else:
            self._switch_steps()

        form.apply_layout_direction(self._stack)
        self._root.layoutSubtreeIfNeeded()
        frame = self.window.frame()
        new = self.window.frameRectForContentRect_(
            A.NSMakeRect(0, 0, _WIDTH, self._root.fittingSize().height))
        new.origin.x = frame.origin.x
        new.origin.y = frame.origin.y + frame.size.height - new.size.height
        self.window.setFrame_display_(
            self.window.constrainFrameRect_toScreen_(new, self.window.screen()), True)

    @objc.python_method
    def _missing(self, text):
        """What to do when the app isn't on the list."""
        views = [self._hint(text)]
        if self._path:
            finder = form.link_button(label("finder", file=self._file), self, "finderClicked:")
            finder.widthAnchor().constraintLessThanOrEqualToConstant_(_TEXT_W).setActive_(True)
            views.append(finder)
        return views

    @objc.python_method
    def _switch_steps(self):
        name = form.label(APP_NAME, size=12.5, weight=A.NSFontWeightSemibold)
        name.setContentHuggingPriority_forOrientation_(1, 0)
        line = form.hstack([name, switch_picture()], spacing=8)
        line.widthAnchor().constraintEqualToConstant_(_TEXT_W - 20).setActive_(True)
        self._step(tour("switch", app=APP_NAME), [
            pinned(tint(A.NSColor.systemGreenColor(), 0.14, 8), line, 10, 7),
            self._hint(tour("switch.prompt")),
            *self._missing(tour("switch.missing", file=self._file)),
        ])
        self._step(tour("switch.confirm"))

    @objc.python_method
    def _override_steps(self, fixing):
        names = system_labels.current()
        if fixing:
            self._step(tour("fix.remove", app=APP_NAME))
        add = [self._button(names["recent"] + ("  ‹  " if form.is_rtl() else "  ›  ") + APP_NAME)]
        if not fixing:
            add += self._missing(tour(
                "guide.missing", choose_app=names["choose_app"], file=self._file))
        self._step(tour("guide.add", app=APP_NAME), add)
        self._step(tour("guide.choose"), [
            self._button(names["override"]),
            self._button(names["choose_apps"], avoid=True),
            self._hint(tour("guide.avoid")),
        ])
        self._step(tour("guide.confirm"), [self._review(names), self._hint(tour("guide.scroll"))])
        self._step(tour("guide.allow"), [self._button(names["allow"])])

    @objc.python_method
    def show(self, parent, *, fixing=False):
        self.update(fixing=fixing)
        if parent is None or not parent.isVisible():
            return
        bounds = (parent.screen() or A.NSScreen.mainScreen()).visibleFrame()
        rect = self.window.frame()
        margin = 12
        x = bounds.origin.x + bounds.size.width - rect.size.width - margin
        if parent.frame().origin.x + parent.frame().size.width + margin > x:
            x = bounds.origin.x + margin
        y = bounds.origin.y + bounds.size.height - rect.size.height - margin
        self.window.setFrameOrigin_((x, max(y, bounds.origin.y)))
        self.window.orderFront_(None)

    @objc.typedSelector(b"v@:@")
    def finderClicked_(self, _):
        permissions.reveal_bundle(self._path)
