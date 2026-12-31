"""Colorz: the docker that picks Krita's two colors in OKLCH. What it does: README.md."""
import functools
import typing

import krita
from PyQt5 import QtCore, QtWidgets

from . import color, fields, hue_wheel, krita_colors, oklab, pair, sliders, swatch

READ_INTERVAL = 250     # milliseconds between two readings of Krita's colors
SAVE_DELAY = 500        # milliseconds after the last change of the link
NARROW = 240            # below this width the rows leave more of it to the sliders


class RowSpace(typing.NamedTuple):
    """What the sliders do not get of the width, in pixels."""
    swatch_gap: int
    gap: int
    field: int
    has_units: bool


WIDE_ROWS, NARROW_ROWS = RowSpace(10, 8, 48, True), RowSpace(8, 4, 46, False)


class OklchDocker(krita.DockWidget):
    """Mediator (GoF) between the widgets, which only know the docker, Krita's two colors and
    the link. The widgets tell it by signals (Observer).

    Picks go to the active one of Krita's colors, within the shared limits; a color set
    elsewhere is read back, and may be outside them."""

    def __init__(self, session):
        super().__init__()
        self.setWindowTitle("Colorz")
        self.session = session
        self.krita_colors = krita_colors.KritaColors()
        self.lch = color.Lch(0.7, 0.12, 250.0)
        self.wanted = self.lch      # as asked for; the shown one is kept in the limits and sRGB
        self.bounds = self.link.shared_limits()     # as last applied to the color edited here
        self.sent_rgb = None        # last color sent to Krita, to ignore its echo
        self.active = color.FOREGROUND
        self.other_rgb = color.WHITE        # of the slot this picker does not edit
        self.shown = None           # what the sliders and fields show
        self.sliders, self.fields, self.labels, self.unit_labels = {}, {}, {}, {}
        self.rows, self.row_space = [], None
        self._build()
        self._fit_rows(self.width())
        self._start_timers()
        self._show_color(self.lch)

    @property
    def link(self):
        return self.session.link

    # Building

    def _build(self):
        root = QtWidgets.QWidget(self)
        root.setFocusPolicy(QtCore.Qt.ClickFocus)   # a click takes the keyboard off a field
        layout = QtWidgets.QVBoxLayout(root)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(4)
        self.wheel = hue_wheel.HueWheel(self)
        self.wheel.picked.connect(self._pick_on_wheel)
        self.wheel.keyed.connect(self._apply_link)
        layout.addWidget(self.wheel, 1)
        layout.addLayout(self._built_bottom())
        self.setWidget(root)

    def _built_bottom(self):
        self.bottom = bottom = QtWidgets.QHBoxLayout()
        bottom.setContentsMargins(2, 4, 2, 0)
        self.swatch = swatch.Swatch(self)
        self.swatch.activated.connect(self._activate)
        self.swatch.link_toggled.connect(self._toggle_link)
        self.swatch.offset_opened.connect(self._open_offset)
        bottom.addWidget(self.swatch, 0, QtCore.Qt.AlignVCenter)
        rows = QtWidgets.QVBoxLayout()
        rows.setSpacing(4)
        for channel in color.CHANNELS:
            rows.addLayout(self._built_row(channel))
        self.sliders[color.HUE].dragged.connect(self.wheel.set_hue_dragged)
        bottom.addLayout(rows, 1)

        return bottom

    def _built_row(self, channel):
        label = fields.ChannelLabel(channel)
        label.clicked.connect(functools.partial(self._next_mode, channel))
        slider = sliders.SLIDERS[channel](self)
        slider.moved.connect(functools.partial(self._pick_channel, channel))
        slider.limited.connect(self._apply_link)
        field = fields.ValueField(channel)
        field.edited.connect(functools.partial(self._type_channel, channel))
        unit_label = QtWidgets.QLabel(fields.UNITS[channel].symbol)
        unit_label.setFixedWidth(16)
        unit_label.setContentsMargins(4, 0, 0, 0)
        self.labels[channel] = label
        self.sliders[channel] = slider
        self.fields[channel] = field
        self.unit_labels[channel] = unit_label

        number = QtWidgets.QHBoxLayout()
        number.setSpacing(0)
        number.addWidget(field)
        number.addWidget(unit_label)
        row = QtWidgets.QHBoxLayout()
        row.addWidget(label)
        row.addWidget(slider, 1)
        row.addLayout(number)
        self.rows.append(row)

        return row

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._fit_rows(event.size().width())

    def _fit_rows(self, width):
        space = NARROW_ROWS if width < NARROW else WIDE_ROWS
        if space == self.row_space:
            return

        self.row_space = space
        self.bottom.setSpacing(space.swatch_gap)
        for row in self.rows:
            row.setSpacing(space.gap)
        for channel in color.CHANNELS:
            self.fields[channel].setFixedWidth(space.field)
            self.unit_labels[channel].setVisible(space.has_units)

    def _start_timers(self):
        self.read_timer = QtCore.QTimer(self)
        self.read_timer.timeout.connect(self._read_krita)
        self.read_timer.start(READ_INTERVAL)
        self.save_timer = QtCore.QTimer(self)
        self.save_timer.setSingleShot(True)
        self.save_timer.timeout.connect(self.session.save)

    # What is shown

    def _show_color(self, lch):
        self.lch = oklab.fitted(lch._replace(
            lightness=min(1.0, max(0.0, lch.lightness)), hue=lch.hue % 360.0))
        self._refresh_rows()
        self.fields[color.CHROMA].setToolTip(
            "Max in sRGB at this L and h: %.3f"
            % oklab.max_chroma(self.lch.lightness, self.lch.hue))
        self.wheel.update()
        self.swatch.update()

    def _show_other(self, rgb):
        if rgb != self.other_rgb:
            self.other_rgb = rgb
            self.swatch.update()

    def _refresh_rows(self):
        """Sliders and fields: the color, or its offset while it is the relative one."""
        base = self.reference()
        shown = (self.lch, self.wanted.chroma, base, self.link.dumps())
        if shown == self.shown:
            return

        self.shown = shown
        self.wheel.update()             # the chroma keys can change alone
        values = self.link.offset if base else self.lch
        for channel in color.CHANNELS:
            mode = fields.offset_mode(self.link, channel) if base else None
            self.labels[channel].show_mode(mode, self.link.target)
            self.fields[channel].show_value(values.channel(channel), mode)
            self.sliders[channel].update()

    # Picks

    def _pick(self, wanted):
        """Take a color picked here, kept within the shared limits."""
        self.wanted = wanted
        self._show_color(self.link.bounded(wanted))
        if self._send_linked():
            return

        rgb = oklab.oklch_to_srgb(self.lch)
        if self.krita_colors.write(self.active, rgb):
            self.sent_rgb = rgb

    def _pick_on_wheel(self, lch):
        if lch.hue != self.lch.hue:
            self._pick_channel(color.HUE, lch.hue)
        else:
            self._pick(self.link.bounded(lch))

    def _pick_channel(self, channel, value):
        """The other two stay as asked for, even where the limits hide part of them."""
        current_pair = self._relative_pair()
        if current_pair:
            self.link.take_channel(current_pair.base, channel, value)
            self._apply_link()
        else:
            wanted = self.wanted.with_channel(channel, value)
            kept = self.link.bounded(wanted).channel(channel)
            self._pick(wanted.with_channel(channel, kept))

    def _type_channel(self, channel, value):
        self.shown = None           # a number the limits refuse is set back
        if self.fields[channel].mode:
            self.link.set_channel(channel, value)
            self._apply_link()
        else:
            self._pick_channel(channel, value % 360.0 if channel == color.HUE else value)

    # Krita's colors

    def _read_krita(self, is_forced=False):
        """The active color drives the picker. Returns whether there is a canvas."""
        if self.link.is_on:             # also when hidden, or the relative color goes stale
            return self._read_linked()

        readings = self.krita_colors.read() if is_forced or self.isVisible() else None
        if readings is None:
            return False

        rgb = readings[self.active]
        self._show_other(readings[color.other_slot(self.active)])
        own_rgb = self.sent_rgb or oklab.oklch_to_srgb(self.lch)
        if is_forced or not color.is_near(rgb, own_rgb):
            self.sent_rgb = None
            self._show_reading(rgb)

        return True

    def _show_reading(self, rgb):
        self.wanted = oklab.srgb_to_oklch(rgb, self.lch.hue)
        self._show_color(self.wanted)

    def _activate(self, slot):
        if slot == self.active:
            return

        own_rgb = oklab.oklch_to_srgb(self.lch)
        self.active = slot
        current_pair = self._pair()
        if current_pair:
            self._show_pair(current_pair)
            return

        self.sent_rgb = None
        if not self._read_krita(is_forced=True):    # no canvas: swap what we hold
            new_rgb, self.other_rgb = self.other_rgb, own_rgb
            self._show_reading(new_rgb)

    # The link

    def relative_slot(self):
        """The slot holding the relative color, None if not linked or no canvas."""
        current_pair = self._known_pair()

        return current_pair.relative_slot if current_pair else None

    def reference(self):
        """The base color while the relative one is edited here, else None."""
        current_pair = self._known_pair()
        is_relative = bool(current_pair) and self.active == current_pair.relative_slot

        return current_pair.base if is_relative else None

    def _known_pair(self):
        """The active window's pair as last read."""
        if not self.link.is_on:
            return None

        return self.session.pairs.get(self.krita_colors.window())

    def _relative_pair(self):
        """The pair, up to date, if the relative color is the one edited here."""
        current_pair = self._pair()

        return current_pair if current_pair and self.active == current_pair.relative_slot else None

    def _pair(self):
        """The active window's two colors, up to date with Krita. None if not linked
        or no canvas."""
        readings = self.krita_colors.read() if self.link.is_on else None
        if readings is None:
            return None

        current_pair = self._known_pair()
        if current_pair is None:
            current_pair = self._added_pair(readings)
        else:
            self._update_pair(current_pair, readings)
        self._push_relative(current_pair)

        return current_pair

    def _added_pair(self, readings):
        pairs = self.session.pairs
        base_slot = self.link.start_slot if pairs else self.link.base_slot
        added = pair.Pair(base_slot, readings, self.lch.hue)
        pairs[self.krita_colors.window()] = added

        return added

    def _update_pair(self, current_pair, readings):
        events = current_pair.read(readings, self.link)
        if events:
            self._save_later(current_pair)
        if pair.OFFSET_CHANGED in events:       # a color the link cannot give is set back
            current_pair.pushed = None

    def _push(self, current_pair, slot, rgb):
        """Set one of Krita's colors. What Krita returns is what the next reading is
        compared with: it can differ from rgb (rounding, the image's color space)."""
        self.krita_colors.write(slot, rgb)
        current_pair.seen[slot] = self.krita_colors.read()[slot]

    def _push_relative(self, current_pair, is_edited=False):
        """Send the relative color if it moved. After an edit made here, always: a step
        too small to tell two readings apart still counts."""
        slot = current_pair.relative_slot
        rgb = oklab.oklch_to_srgb(self.link.result(current_pair.base))
        if not is_edited and current_pair.pushed == (slot, rgb):
            return

        current_pair.pushed = (slot, rgb)
        if is_edited or not color.is_near(rgb, current_pair.seen[slot]):
            self._push(current_pair, slot, rgb)

    def _send_linked(self):
        """Send a pick made here while linked. False if not linked or no canvas."""
        current_pair = self._pair()
        if current_pair is None:
            return False

        if self.active == current_pair.base_slot:
            current_pair.set_base(self.lch, self.wanted)
            self._push(current_pair, self.active, oklab.oklch_to_srgb(self.lch))
        else:
            self.link.take(current_pair.base, self.lch._replace(chroma=self.wanted.chroma))
        self._push_relative(current_pair, is_edited=True)
        self._save_later(current_pair)
        self._show_pair(current_pair)

        return True

    def _read_linked(self):
        current_pair = self._pair()
        if current_pair:
            self._show_pair(current_pair)
        else:
            self._refresh_rows()

        return current_pair is not None

    def _show_pair(self, current_pair):
        colors = {current_pair.base_slot: current_pair.base,
                  current_pair.relative_slot: self.link.result(current_pair.base)}
        lch = colors[self.active]
        self._show_other(oklab.oklch_to_srgb(colors[color.other_slot(self.active)]))
        self.sent_rgb = None
        is_base = self.active == current_pair.base_slot
        self.wanted = (current_pair.wanted_base if is_base
                       else self.link.asked(current_pair.base))
        if lch != self.lch:
            self._show_color(lch)
        self._refresh_rows()            # the base or the offset can change alone

    def _apply_link(self):
        """After an edit of the offset, the limits or the chroma keys."""
        bounds = self.link.shared_limits()
        has_new_bounds, self.bounds = bounds != self.bounds, bounds
        current_pair = self._pair()
        if current_pair:
            if has_new_bounds:
                self._bound_base(current_pair)
            self._push_relative(current_pair, is_edited=True)
            self._show_pair(current_pair)
        else:                           # the shared limits can change with the link off
            if has_new_bounds and self._bounded_anew(self.wanted, self.lch):
                self._pick(self.wanted)
            self._refresh_rows()
        self.swatch.update()
        self.save_timer.start(SAVE_DELAY)

    def _bounded_anew(self, wanted, shown):
        """The color as asked for within the limits, None if that is the one shown."""
        kept = oklab.fitted(self.link.bounded(wanted))

        return None if kept == oklab.fitted(shown) else kept

    def _bound_base(self, current_pair):
        kept = self._bounded_anew(current_pair.wanted_base, current_pair.base)
        if kept:
            current_pair.set_base(kept, current_pair.wanted_base)
            self._push(current_pair, current_pair.base_slot, oklab.oklch_to_srgb(kept))

    def _save_later(self, current_pair):
        self.link.base_slot = current_pair.base_slot
        self.swatch.update()
        self.save_timer.start(SAVE_DELAY)

    def _next_mode(self, channel):
        current_pair = self._relative_pair()
        if current_pair is None:
            return

        if channel == color.HUE:
            self.link.set_aimed(current_pair.base, not self.link.is_aimed)
        else:
            self.link.set_scaled(current_pair.base, channel, channel not in self.link.scaled)
        self._apply_link()

    def _toggle_link(self):
        """The active color becomes the relative one, the other its base."""
        self._read_krita(is_forced=True)
        self.session.pairs.clear()
        if self.link.is_on:
            self.link.is_on = False
        else:
            base = oklab.srgb_to_oklch(self.other_rgb, self.lch.hue)
            self.link.start(base, self.lch, color.other_slot(self.active))
            self._read_krita(is_forced=True)
        self.sent_rgb = None
        self._refresh_rows()
        self.swatch.update()
        self.save_timer.start(SAVE_DELAY)

    def _open_offset(self):
        editor = fields.OffsetEditor(self, self.link)
        editor.changed.connect(self._apply_link)
        editor.move(self.swatch.mapToGlobal(self.swatch.rect().bottomLeft()))
        editor.show()

    def canvasChanged(self, canvas):
        """Krita requires it; the colors are read by the timer."""
