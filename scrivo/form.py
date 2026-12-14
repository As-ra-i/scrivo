"""Grouped-form building blocks in the style of macOS System Settings.

A pane is a vertical stack of sections; a section is an optional title, a
rounded card of rows, and an optional footnote. Each row puts its title on the
leading edge and its control on the trailing edge. Everything is laid out with
Auto Layout and leading/trailing anchors, so long translations grow the rows
and right-to-left languages mirror without extra code.
"""

import objc
from AppKit import (
    NSAttributedString,
    NSBezierPath,
    NSCompositingOperationSourceAtop,
    NSMakeRect,
    NSRectFillUsingOperation,
    NSButton,
    NSFontAttributeName,
    NSForegroundColorAttributeName,
    NSMakeSize,
    NSInsetRect,
    NSSegmentedControl,
    NSSegmentStyleSmallSquare,
    NSAppearanceNameAqua,
    NSAppearanceNameDarkAqua,
    NSBox,
    NSBoxSeparator,
    NSColor,
    NSControlSizeSmall,
    NSFont,
    NSFontWeightMedium,
    NSFontWeightRegular,
    NSFontWeightSemibold,
    NSImage,
    NSImageSymbolConfiguration,
    NSImageView,
    NSImageScaleProportionallyDown,
    NSLayoutAttributeCenterX,
    NSLayoutAttributeCenterY,
    NSLayoutAttributeLeading,
    NSLayoutConstraint,
    NSLineBreakByWordWrapping,
    NSStackView,
    NSSwitch,
    NSTextField,
    NSUserInterfaceLayoutOrientationHorizontal,
    NSUserInterfaceLayoutOrientationVertical,
    NSView,
)
from Foundation import NSEdgeInsets, NSString

# Width of the content column inside a pane (window width minus side insets).
COLUMN_W = 500.0
SIDE_INSET = 20.0
ROW_MIN_H = 38.0
ICON_TILE = 26.0
ICON_GAP = 11.0
ROW_PAD_X = 15.0
CARD_RADIUS = 19.0
SECTION_GAP = 22.0


def _no_autoresize(view):
    view.setTranslatesAutoresizingMaskIntoConstraints_(False)
    return view


def _activate(constraints):
    NSLayoutConstraint.activateConstraints_(constraints)


def _is_dark(view) -> bool:
    match = view.effectiveAppearance().bestMatchFromAppearancesWithNames_(
        [NSAppearanceNameAqua, NSAppearanceNameDarkAqua]
    )
    return match == NSAppearanceNameDarkAqua


def _draw_capsule(bounds, fill):
    radius = bounds.size.height / 2
    fill.setFill()
    NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(bounds, radius, radius).fill()


def _draw_title(text, bounds, font, ink):
    title = NSString.stringWithString_(text)
    attrs = {NSFontAttributeName: font, NSForegroundColorAttributeName: ink}
    size = title.sizeWithAttributes_(attrs)
    title.drawAtPoint_withAttributes_(
        (bounds.origin.x + (bounds.size.width - size.width) / 2,
         bounds.origin.y + (bounds.size.height - size.height) / 2), attrs
    )


class ModePicker(NSSegmentedControl):
    """Draw over the native segment geometry so hit testing and keyboard actions match."""

    def intrinsicContentSize(self):
        size = objc.super(ModePicker, self).intrinsicContentSize()
        return NSMakeSize(size.width, 32)

    def drawRect_(self, rect):
        cell = self.cell()
        if not hasattr(cell, "rectForSegment_inFrame_"):
            return objc.super(ModePicker, self).drawRect_(rect)
        bounds = self.bounds()
        _draw_capsule(bounds, NSColor.labelColor().colorWithAlphaComponent_(0.065))
        for index in range(self.segmentCount()):
            frame = cell.rectForSegment_inFrame_(index, bounds)
            frame.origin.y = 0
            frame.size.height = bounds.size.height
            if index == self.selectedSegment():
                fill = NSColor.colorWithWhite_alpha_(0.38 if _is_dark(self) else 1, 1)
                _draw_capsule(NSInsetRect(frame, 2, 3), fill)
            _draw_title(self.labelForSegment_(index), frame, self.font(), NSColor.labelColor())


def mode_picker(target):
    from scrivo.locales import t

    control = _no_autoresize(ModePicker.alloc().init())
    control.setSegmentStyle_(NSSegmentStyleSmallSquare)
    control.setFont_(NSFont.systemFontOfSize_(12))
    control.setSegmentCount_(2)
    for i, key in enumerate(("toggle", "push_to_talk")):
        control.setLabel_forSegment_(t("settings.recording." + key), i)
    control.setTarget_(target)
    control.setAction_("recordingModeChanged:")
    return control


class CapsuleButton(NSButton):
    """Keep NSButton keyboard, tracking and accessibility behavior."""

    def intrinsicContentSize(self):
        small = getattr(self, "_small", False)
        width = NSString.stringWithString_(self.title()).sizeWithAttributes_(
            {NSFontAttributeName: self.font()}
        ).width
        return NSMakeSize(round(width + (24 if small else 40)), 28 if small else 36)

    def drawRect_(self, rect):
        bounds = self.bounds()
        accent = NSColor.controlAccentColor()
        if not self.isEnabled():
            fill, ink = NSColor.quaternaryLabelColor(), NSColor.disabledControlTextColor()
        elif self._variant == "primary":
            fill, ink = accent, NSColor.whiteColor()
        elif self._variant == "tint":
            fill, ink = accent.colorWithAlphaComponent_(0.13), accent
        elif getattr(self, "_small", False):
            fill = NSColor.labelColor().colorWithAlphaComponent_(0.08)
            ink = NSColor.labelColor()
        else:
            fill = NSColor.colorWithWhite_alpha_(0.29 if _is_dark(self) else 1, 1)
            ink = NSColor.labelColor()
        _draw_capsule(bounds, fill)
        if self.isHighlighted():
            _draw_capsule(bounds, NSColor.blackColor().colorWithAlphaComponent_(0.13))
        _draw_title(self.title(), bounds, self.font(), ink)

    def drawFocusRingMask(self):
        radius = self.bounds().size.height / 2
        NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(self.bounds(), radius, radius).fill()


def capsule(title, target, action, variant="secondary", small=None):
    """Pill button. ``small`` (default: tint buttons) fits inside a form row."""
    button = CapsuleButton.alloc().init()
    button._variant = variant
    button._small = (variant == "tint") if small is None else small
    button.setBordered_(False)
    button.setFont_(NSFont.systemFontOfSize_weight_(12 if button._small else 14, NSFontWeightSemibold))
    button.setTitle_(title)
    button.setTarget_(target)
    button.setAction_(action)
    return button


class FormCard(NSView):
    """Rounded, softly filled group background that follows light/dark mode."""

    def wantsUpdateLayer(self):
        return True

    def updateLayer(self):
        layer = self.layer()
        layer.setCornerRadius_(CARD_RADIUS)
        layer.setBorderWidth_(0.5)
        if _is_dark(self):
            fill = NSColor.colorWithWhite_alpha_(1.0, 0.05)
            edge = NSColor.colorWithWhite_alpha_(1.0, 0.08)
        else:
            fill = NSColor.whiteColor()
            edge = NSColor.colorWithWhite_alpha_(0.0, 0.07)
        layer.setBackgroundColor_(fill.CGColor())
        layer.setBorderColor_(edge.CGColor())


# --- Layout direction ---------------------------------------------------------

# Scrivo can run in a UI language different from the system's, so AppKit's
# process-wide layout direction (taken from the system language) may be wrong
# for it. Right-to-left UI languages mirror their windows explicitly.
_RTL_LOCALES = {"ar"}


def is_rtl() -> bool:
    from scrivo.locales import get_locale

    return get_locale() in _RTL_LOCALES


def apply_layout_direction(view):
    """Mirror ``view`` and its subviews when the UI language is right-to-left."""
    if not is_rtl():
        return view
    _set_rtl(view)
    return view


def _set_rtl(view):
    view.setUserInterfaceLayoutDirection_(1)  # NSUserInterfaceLayoutDirectionRightToLeft
    for sub in view.subviews():
        _set_rtl(sub)


# --- Text ----------------------------------------------------------------


def label(text, size=13.0, secondary=False, weight=NSFontWeightRegular):
    field = _no_autoresize(NSTextField.labelWithString_(text))
    field.setFont_(NSFont.systemFontOfSize_weight_(size, weight))
    if secondary:
        field.setTextColor_(NSColor.secondaryLabelColor())
    return field


def wrapping_label(text, width, size=11.0, secondary=True):
    field = label(text, size=size, secondary=secondary)
    field.setLineBreakMode_(NSLineBreakByWordWrapping)
    field.setUsesSingleLineMode_(False)
    field.setMaximumNumberOfLines_(0)
    field.setPreferredMaxLayoutWidth_(width)
    return field


# --- Controls ----------------------------------------------------------------


def switch(target, action, on):
    """A small switch, sized to sit inside a form row (HIG: mini/small switch
    for a single-row setting in a grouped form)."""
    control = _no_autoresize(NSSwitch.alloc().init())
    control.setControlSize_(NSControlSizeSmall)
    control.setState_(1 if on else 0)
    control.setTarget_(target)
    control.setAction_(action)
    return control


def symbol(name, color=None, point_size=13.0, description=None):
    image = NSImage.imageWithSystemSymbolName_accessibilityDescription_(
        name, description
    )
    view = _no_autoresize(NSImageView.alloc().init())
    if image is not None:
        config = NSImageSymbolConfiguration.configurationWithPointSize_weight_(
            point_size, 0.0
        )
        view.setImage_(image.imageWithSymbolConfiguration_(config))
    if color is not None:
        view.setContentTintColor_(color)
    return view


class IconTile(NSView):
    """Rounded colored square holding a white SF Symbol, as in System Settings."""

    def wantsUpdateLayer(self):
        return True

    def updateLayer(self):
        layer = self.layer()
        layer.setCornerRadius_(7.0)
        layer.setBackgroundColor_(self._fill.CGColor())


def icon_tile(name, color, size=ICON_TILE):
    tile = _no_autoresize(IconTile.alloc().init())
    tile._fill = color
    tile.setWantsLayer_(True)
    glyph = symbol(name, NSColor.whiteColor(), size * 0.5)
    tile.addSubview_(glyph)
    _activate([
        tile.widthAnchor().constraintEqualToConstant_(size),
        tile.heightAnchor().constraintEqualToConstant_(size),
        glyph.centerXAnchor().constraintEqualToAnchor_(tile.centerXAnchor()),
        glyph.centerYAnchor().constraintEqualToAnchor_(tile.centerYAnchor()),
    ])
    return tile


def link_button(title, target, action):
    """Borderless accent-colored text button (for links under a pane)."""
    button = _no_autoresize(NSButton.alloc().init())
    button.setBordered_(False)
    attrs = {
        NSFontAttributeName: NSFont.systemFontOfSize_(12.0),
        NSForegroundColorAttributeName: NSColor.linkColor(),
    }
    button.setAttributedTitle_(
        NSAttributedString.alloc().initWithString_attributes_(title, attrs)
    )
    button.setTarget_(target)
    button.setAction_(action)
    return button


class RoundIconButton(NSButton):
    """Small circular button with a symbol (e.g. play a sound)."""

    def intrinsicContentSize(self):
        return NSMakeSize(24, 24)

    def drawRect_(self, rect):
        bounds = self.bounds()
        _draw_capsule(bounds, NSColor.labelColor().colorWithAlphaComponent_(
            0.16 if self.isHighlighted() else 0.07))
        image = self.image()
        if image is not None:
            size = image.size()
            image.drawInRect_(NSMakeRect(
                (bounds.size.width - size.width) / 2,
                (bounds.size.height - size.height) / 2,
                size.width, size.height))


def round_icon_button(name, target, action, description=None):
    button = _no_autoresize(RoundIconButton.alloc().init())
    button.setBordered_(False)
    image = NSImage.imageWithSystemSymbolName_accessibilityDescription_(name, description)
    if image is not None:
        config = NSImageSymbolConfiguration.configurationWithPointSize_weight_(9.0, 0.0)
        image = image.imageWithSymbolConfiguration_(config)
        image.setTemplate_(False)
        button.setImage_(_tinted(image, NSColor.labelColor()))
    button.setToolTip_(description)
    button.setTarget_(target)
    button.setAction_(action)
    _activate([
        button.widthAnchor().constraintEqualToConstant_(24.0),
        button.heightAnchor().constraintEqualToConstant_(24.0),
    ])
    return button


def _tinted(image, color):
    def draw(rect):
        image.drawInRect_(rect)
        color.set()
        NSRectFillUsingOperation(rect, NSCompositingOperationSourceAtop)
        return True
    return NSImage.imageWithSize_flipped_drawingHandler_(image.size(), False, draw)


def status_label(text, color):
    """Colored dot + text, e.g. "● Ready"."""
    dot = symbol("circle.fill", color, 7.0)
    words = label(text, size=12.0, weight=NSFontWeightMedium)
    words.setTextColor_(color)
    return hstack([dot, words], spacing=5.0), dot, words


def hstack(views, spacing=8.0):
    stack = _no_autoresize(NSStackView.stackViewWithViews_(views))
    stack.setOrientation_(NSUserInterfaceLayoutOrientationHorizontal)
    stack.setAlignment_(NSLayoutAttributeCenterY)
    stack.setSpacing_(spacing)
    return stack


# --- Rows, sections, panes ---------------------------------------------------


def row(title, control=None, subtitle=None, title_view=None, icon=None,
        subtitle_view=None):
    """One settings row: title (and optional subtitle) leading, control trailing.

    Returns the row view. Pass ``title_view`` to supply a prebuilt title label
    (so callers can keep a reference and retitle it later). ``icon`` is a
    ``(symbol name, NSColor)`` pair drawn as a colored tile before the title.
    """
    view = _no_autoresize(NSView.alloc().init())
    title_field = title_view if title_view is not None else label(title)
    text_leading = view.leadingAnchor()
    text_inset = ROW_PAD_X
    tile = None
    if icon is not None:
        tile = icon_tile(*icon)
        view.addSubview_(tile)
        _activate([
            tile.leadingAnchor().constraintEqualToAnchor_constant_(
                view.leadingAnchor(), ROW_PAD_X
            ),
            tile.centerYAnchor().constraintEqualToAnchor_(view.centerYAnchor()),
            tile.topAnchor().constraintGreaterThanOrEqualToAnchor_constant_(
                view.topAnchor(), 9.0
            ),
        ])
        text_leading = tile.trailingAnchor()
        text_inset = ICON_GAP
    if isinstance(control, ModePicker):
        title_field.setUsesSingleLineMode_(False)
        title_field.setLineBreakMode_(NSLineBreakByWordWrapping)
        title_field.setMaximumNumberOfLines_(0)
    view.addSubview_(title_field)
    title_field.setContentCompressionResistancePriority_forOrientation_(750, 0)

    cons = [
        view.heightAnchor().constraintGreaterThanOrEqualToConstant_(
            ROW_MIN_H + (14.0 if icon is not None else 0.0)
        ),
        title_field.leadingAnchor().constraintEqualToAnchor_constant_(
            text_leading, text_inset
        ),
    ]
    text_bottom = title_field
    if subtitle or subtitle_view is not None:
        sub = subtitle_view if subtitle_view is not None else wrapping_label(
            subtitle, COLUMN_W * 0.6 - (ICON_TILE + ICON_GAP + 20.0 if icon else 0.0)
        )
        view.addSubview_(sub)
        cons += [
            title_field.topAnchor().constraintEqualToAnchor_constant_(
                view.topAnchor(), 9.0
            ),
            sub.topAnchor().constraintEqualToAnchor_constant_(
                title_field.bottomAnchor(), 2.0
            ),
            sub.leadingAnchor().constraintEqualToAnchor_(title_field.leadingAnchor()),
            sub.bottomAnchor().constraintEqualToAnchor_constant_(
                view.bottomAnchor(), -9.0
            ),
        ]
        text_bottom = sub
    else:
        cons += [
            title_field.centerYAnchor().constraintEqualToAnchor_(view.centerYAnchor()),
            title_field.topAnchor().constraintGreaterThanOrEqualToAnchor_constant_(
                view.topAnchor(), 8.0
            ),
        ]

    if control is not None:
        view.addSubview_(control)
        cons += [
            control.trailingAnchor().constraintEqualToAnchor_constant_(
                view.trailingAnchor(), -ROW_PAD_X
            ),
            control.centerYAnchor().constraintEqualToAnchor_(view.centerYAnchor()),
            control.leadingAnchor().constraintGreaterThanOrEqualToAnchor_constant_(
                title_field.trailingAnchor(), 8.0 if isinstance(control, ModePicker) else 16.0
            ),
            control.topAnchor().constraintGreaterThanOrEqualToAnchor_constant_(
                view.topAnchor(), 6.0
            ),
        ]
        if text_bottom is not title_field:
            cons.append(
                control.leadingAnchor().constraintGreaterThanOrEqualToAnchor_constant_(
                    text_bottom.trailingAnchor(), 16.0
                )
            )
    else:
        cons.append(
            title_field.trailingAnchor().constraintLessThanOrEqualToAnchor_constant_(
                view.trailingAnchor(), -ROW_PAD_X
            )
        )
    _activate(cons)
    return view


def full_row(control, pad_y=8.0):
    """A row whose single control spans the card width (text field, etc.)."""
    view = _no_autoresize(NSView.alloc().init())
    view.addSubview_(control)
    _activate([
        control.leadingAnchor().constraintEqualToAnchor_constant_(
            view.leadingAnchor(), ROW_PAD_X
        ),
        control.trailingAnchor().constraintEqualToAnchor_constant_(
            view.trailingAnchor(), -ROW_PAD_X
        ),
        control.topAnchor().constraintEqualToAnchor_constant_(view.topAnchor(), pad_y),
        control.bottomAnchor().constraintEqualToAnchor_constant_(
            view.bottomAnchor(), -pad_y
        ),
    ])
    return view


def _separator():
    holder = _no_autoresize(NSView.alloc().init())
    line = _no_autoresize(NSBox.alloc().init())
    line.setBoxType_(NSBoxSeparator)
    holder.addSubview_(line)
    _activate([
        holder.heightAnchor().constraintEqualToConstant_(1.0),
        line.leadingAnchor().constraintEqualToAnchor_constant_(
            holder.leadingAnchor(), ROW_PAD_X
        ),
        line.trailingAnchor().constraintEqualToAnchor_constant_(
            holder.trailingAnchor(), -ROW_PAD_X
        ),
        line.centerYAnchor().constraintEqualToAnchor_(holder.centerYAnchor()),
    ])
    return holder


def card(rows):
    """Wrap rows in a rounded card with hairline separators between them."""
    box = _no_autoresize(FormCard.alloc().init())
    box.setWantsLayer_(True)
    stack = _no_autoresize(NSStackView.alloc().init())
    stack.setOrientation_(NSUserInterfaceLayoutOrientationVertical)
    stack.setSpacing_(0.0)
    box.addSubview_(stack)
    _activate([
        stack.leadingAnchor().constraintEqualToAnchor_(box.leadingAnchor()),
        stack.trailingAnchor().constraintEqualToAnchor_(box.trailingAnchor()),
        stack.topAnchor().constraintEqualToAnchor_(box.topAnchor()),
        stack.bottomAnchor().constraintEqualToAnchor_(box.bottomAnchor()),
    ])
    for index, item in enumerate(rows):
        if index:
            sep = _separator()
            stack.addArrangedSubview_(sep)
            sep.widthAnchor().constraintEqualToAnchor_(stack.widthAnchor()).setActive_(True)
        stack.addArrangedSubview_(item)
        item.widthAnchor().constraintEqualToAnchor_(stack.widthAnchor()).setActive_(True)
    return box


def section(title, rows, footnote=None, width=COLUMN_W):
    """Title + card + footnote, stacked. Returns (section_view, footnote_label)."""
    stack = _no_autoresize(NSStackView.alloc().init())
    stack.setOrientation_(NSUserInterfaceLayoutOrientationVertical)
    stack.setAlignment_(NSLayoutAttributeLeading)
    stack.setSpacing_(8.0)

    if title:
        heading = label(title, size=12.0, secondary=True, weight=NSFontWeightMedium)
        stack.addArrangedSubview_(heading)
        # Optical inset so the heading lines up with row text, not the card edge.
        stack.setCustomSpacing_afterView_(8.0, heading)

    box = card(rows)
    stack.addArrangedSubview_(box)
    box.widthAnchor().constraintEqualToConstant_(width).setActive_(True)

    note = None
    if footnote is not None:
        note = wrapping_label(footnote, width - 2 * ROW_PAD_X)
        holder = _no_autoresize(NSView.alloc().init())
        holder.addSubview_(note)
        _activate([
            note.leadingAnchor().constraintEqualToAnchor_constant_(
                holder.leadingAnchor(), ROW_PAD_X
            ),
            note.trailingAnchor().constraintEqualToAnchor_constant_(
                holder.trailingAnchor(), -ROW_PAD_X
            ),
            note.topAnchor().constraintEqualToAnchor_(holder.topAnchor()),
            note.bottomAnchor().constraintEqualToAnchor_(holder.bottomAnchor()),
            holder.widthAnchor().constraintEqualToConstant_(width),
        ])
        stack.setCustomSpacing_afterView_(6.0, box)
        stack.addArrangedSubview_(holder)
    return stack, note


def pane(sections, top=20.0, bottom=24.0):
    """Stack sections vertically with System Settings spacing."""
    stack = _no_autoresize(NSStackView.alloc().init())
    stack.setOrientation_(NSUserInterfaceLayoutOrientationVertical)
    # Sections share one fixed width, so centering them equals the side insets
    # in both directions (a stack ignores the trailing inset when mirrored).
    stack.setAlignment_(NSLayoutAttributeCenterX)
    stack.setSpacing_(SECTION_GAP)
    stack.setEdgeInsets_(NSEdgeInsets(top, SIDE_INSET, bottom, SIDE_INSET))
    for sec in sections:
        stack.addArrangedSubview_(sec)
    return stack
