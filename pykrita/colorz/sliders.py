"""The slider of each channel, with its limits.

Template Method (GoF): ChannelSlider paints and follows the mouse, its subclasses say what is
specific to L, C or h.
"""
import functools
import typing

from PyQt5 import QtCore, QtGui, QtWidgets

from . import color, keys, limits, oklab, painting

CHANNEL_RANGES = {color.LIGHTNESS: limits.Limits(0.0, 1.0),
                  color.CHROMA: limits.Limits(0.0, oklab.CHROMA_MAX),
                  color.HUE: limits.Limits(0.0, 360.0)}
GRADIENT_SAMPLES = 48
LIMIT_GRAB = 4          # how close to a limit's line a press takes it, in pixels
SHADE = QtGui.QColor(0, 0, 0, 165)
SHARED_RANGE_TIP = ("Range shared by both colors: picks stay inside it. "
                    "A color set elsewhere in Krita can be outside.\n")
LIMITS_TIP = ("Shift-drag left of the color sets a minimum, right of it a maximum.\n"
              "Drag a limit's line to move it, to the slider's end to remove it. "
              "Right-click: menu.")


class PlacedLimit(typing.NamedTuple):
    end: str
    value: float


class Shade(typing.NamedTuple):
    """A darkened stretch in pixels, and where a limit's line is drawn on it."""
    left: float
    right: float
    lines: tuple


class ChannelSlider(QtWidgets.QWidget):
    moved = QtCore.pyqtSignal(float)
    limited = QtCore.pyqtSignal()       # its min or max, or the target hue, was changed here
    dragged = QtCore.pyqtSignal(bool)   # True at the press, False at the release
    channel = None
    tip = ""

    def __init__(self, picker):
        super().__init__()
        self.picker = picker
        self.range = CHANNEL_RANGES[self.channel]
        self.drag = None                # called with the position of each move
        self.setFixedHeight(18)
        self.setMouseTracking(True)
        self.setCursor(QtCore.Qt.PointingHandCursor)
        self.setToolTip(self.tip)

    @property
    def link(self):
        return self.picker.link

    # What is specific to a channel

    def _gradient(self):
        """(image, share of the width it covers)."""
        raise NotImplementedError

    def _shades(self):
        """What the limits rule out."""
        raise NotImplementedError

    def _placed_limits(self):
        """The limits that rule something out, the min first."""
        raise NotImplementedError

    def _set_limit(self, end, value):
        raise NotImplementedError

    def _has_limits(self):
        return True

    def _draw_extra_marker(self, painter):
        pass

    # Positions and values

    def _across(self, value):
        span = self.range.maximum - self.range.minimum

        return (value - self.range.minimum) / span * (self.width() - 1)

    def _share_at(self, across):
        return across / max(1, self.width() - 1)

    def _value_of(self, share):
        return self.range.minimum + share * (self.range.maximum - self.range.minimum)

    def _clamped_value_at(self, across):
        return self._value_of(min(1.0, max(0.0, self._share_at(across))))

    def _value_at(self, across):
        return self._clamped_value_at(across)

    # Painting

    def paintEvent(self, _event):
        painter = painting.smooth_painter(self)
        whole = QtCore.QRectF(self.rect())
        painter.fillRect(whole, self.palette().window().color().darker(120))
        image, share = self._gradient()
        painter.drawImage(QtCore.QRectF(whole.x(), whole.y(), whole.width() * share,
                                        whole.height()), image)
        if self._has_limits():
            self._draw_shades(painter)

        base = self.picker.reference()
        if base:
            painting.draw_marker_arrows(painter, self._across(base.channel(self.channel)),
                                        self.height())
        across = self._across(self.picker.lch.channel(self.channel))
        painting.draw_marker_line(painter, QtCore.QPointF(across, 0),
                                  QtCore.QPointF(across, self.height()))
        self._draw_extra_marker(painter)

    def _sampled_gradient(self, share, color_of):
        values = [self.range.minimum
                  + (self.range.maximum - self.range.minimum) * share * sample
                  / (GRADIENT_SAMPLES - 1)
                  for sample in range(GRADIENT_SAMPLES)]

        return painting.pixel_row([oklab.oklch_to_srgb(color_of(value)) for value in values])

    def _draw_shades(self, painter):
        for shade in self._shades():
            painter.fillRect(QtCore.QRectF(shade.left, 0, shade.right - shade.left,
                                           self.height()), SHADE)
            painter.setPen(QtGui.QPen(painting.LIMIT_LINE, 1))
            for across in shade.lines:
                painter.drawLine(QtCore.QPointF(across, 0),
                                 QtCore.QPointF(across, self.height()))

    # Mouse

    def mousePressEvent(self, event):
        if event.button() == QtCore.Qt.LeftButton:
            self.dragged.emit(True)
            is_shift_held = bool(event.modifiers() & QtCore.Qt.ShiftModifier)
            self.drag = self._started_drag(event.pos().x(), is_shift_held)

    def mouseMoveEvent(self, event):
        across = event.pos().x()
        if event.buttons() & QtCore.Qt.LeftButton and self.drag:
            self.drag(across)
        else:
            self._hover(across)

    def mouseReleaseEvent(self, event):
        if event.button() == QtCore.Qt.LeftButton:
            self.drag = None
            self.dragged.emit(False)
            self._hover(event.pos().x())

    def _started_drag(self, across, is_shift_held):
        """What the moves after a press do. A limit's line moves with the first of them, a
        new limit and a pick are set by the press already."""
        end = self._limit_at(across)
        if end is not None:
            return self._limit_drag(end)
        if not is_shift_held or not self._has_limits():
            self._pick(across)
            return self._pick

        current = self.picker.lch.channel(self.channel)
        pressed = self._value_of(self._share_at(across))
        drag = self._limit_drag(self.link.end_beside(self.channel, pressed, current))
        drag(across)
        self.setCursor(QtCore.Qt.SizeHorCursor)

        return drag

    def _limit_drag(self, end):
        return functools.partial(self._drag_limit, end)

    def _drag_limit(self, end, across):
        self._set_limit(end, self._clamped_value_at(across))

    def _pick(self, across):
        self.moved.emit(self._value_at(across))

    def _hover(self, across):
        self.setCursor(QtCore.Qt.SizeHorCursor if self._is_grabbable(across)
                       else QtCore.Qt.PointingHandCursor)

    def _is_grabbable(self, across):
        return self._limit_at(across) is not None

    def _limit_at(self, across):
        """The end whose line is under a position, or None."""
        def gap(limit):
            return abs(across - self._across(limit.value))

        placed = self._placed_limits() if self._has_limits() else []
        near = [limit for limit in placed if gap(limit) <= LIMIT_GRAB]
        if not near:
            return None

        nearest, farthest = min(near, key=gap), max(near, key=gap)
        is_tie = len(near) > 1 and gap(nearest) == gap(farthest)
        if is_tie and across >= self._across(nearest.value):    # both in one place
            return limits.MAXIMUM

        return nearest.end


class RangeSlider(ChannelSlider):
    """L and h: a minimum and a maximum in the channel's own unit."""

    def _shades(self):
        full = limits.NO_LIMITS[self.channel]
        shades = []
        for ruled in self.link.ruled_out(self.channel):
            left = self._across(ruled.minimum)
            is_up_to_end = ruled.maximum >= full.maximum
            right = self.width() if is_up_to_end else self._across(ruled.maximum)
            lines = [across for value, across in ((ruled.minimum, left), (ruled.maximum, right))
                     if full.minimum < value < full.maximum]
            shades.append(Shade(left, right, tuple(lines)))

        return shades

    def _placed_limits(self):
        full = limits.NO_LIMITS[self.channel]
        placed = [PlacedLimit(end, self.link.limits[self.channel].end(end))
                  for end in limits.ENDS]

        return [limit for limit in placed if full.minimum < limit.value < full.maximum]

    def _set_limit(self, end, value):
        self.link.set_limit(self.channel, end, value)
        self.limited.emit()

    def _limit_drag(self, end):
        return functools.partial(self._drag_limit_from, self.link.limits[self.channel], end)

    def _drag_limit_from(self, start, end, across):
        """From the limits at the press: one pushed on the way comes back."""
        self.link.limits[self.channel] = start
        self._drag_limit(end, across)

    def _value_text(self, value):
        raise NotImplementedError

    def _add_commands(self, _menu, _value):
        """Entries above the limits. Returns what each one does."""
        return {}

    def contextMenuEvent(self, event):
        if not self._has_limits():
            return

        value = self._clamped_value_at(event.pos().x())
        menu = QtWidgets.QMenu(self)
        commands = self._add_commands(menu, value)
        for end in limits.ENDS:
            action = menu.addAction("Set %s %s here: %s" % (end, self.channel,
                                                            self._value_text(value)))
            commands[action] = functools.partial(self.link.set_limit, self.channel, end, value)
        menu.addSeparator()
        clear = menu.addAction("Clear minimum and maximum")
        clear.setEnabled(bool(self.link.ruled_out(self.channel)))
        commands[clear] = functools.partial(self.link.clear_limits, self.channel)
        command = commands.get(menu.exec_(event.globalPos()))
        if command:
            command()
            self.limited.emit()


class LightnessSlider(RangeSlider):
    """Drawn at the current hue and the chroma asked for."""
    channel = color.LIGHTNESS
    tip = SHARED_RANGE_TIP + LIMITS_TIP

    def _gradient(self):
        wanted = self.picker.lch._replace(chroma=self.picker.wanted.chroma)

        return self._sampled_gradient(
            1.0, lambda lightness: oklab.fitted(wanted._replace(lightness=lightness))), 1.0

    def _value_text(self, value):
        return "%.1f%%" % (value * 100)


class HueSlider(RangeSlider):
    """Fixed, each hue at its cusp, so it stays readable at low chroma. Its limits and the
    target hue are for the relative color only."""
    channel = color.HUE
    tip = ("Linked color: " + LIMITS_TIP
           + "\nWith \u00bbh, drag the ring to set the hue to shift toward.")

    def _gradient(self):
        return painting.hue_strip(), 1.0

    def _has_limits(self):
        return bool(self.picker.reference())

    def _value_text(self, value):
        return "%.1f\u00b0" % value

    def _value_at(self, across):
        """Dragged past an end, it goes on from the other one."""
        share = self._share_at(across)

        return self._value_of(share if 0.0 <= share <= 1.0 else share % 1.0)

    def _add_commands(self, menu, value):
        aim = menu.addAction("Shift toward this hue: %s" % self._value_text(value))
        menu.addSeparator()

        return {aim: functools.partial(self.link.set_target, value)}

    def _target(self):
        """The hue the relative color shifts toward, None while it does not."""
        return self.link.target if self.link.is_aimed and self.picker.reference() else None

    def _draw_extra_marker(self, painter):
        target = self._target()
        if target is not None:
            painting.draw_marker_ring(
                painter, QtCore.QPointF(self._across(target), self.height() / 2), 4)

    def _is_on_target(self, across):
        target = self._target()

        return target is not None and abs(across - self._across(target)) <= LIMIT_GRAB + 1

    def _is_grabbable(self, across):
        return self._is_on_target(across) or super()._is_grabbable(across)

    def _started_drag(self, across, is_shift_held):
        if self._is_on_target(across):
            return self._drag_target

        return super()._started_drag(across, is_shift_held)

    def _drag_target(self, across):
        if self.picker.reference():
            self.link.set_target(self._value_at(across))
            self.limited.emit()


class ChromaSlider(ChannelSlider):
    """Drawn at the current lightness and hue, up to the gamut edge. Its limits are the
    chroma keys at this hue."""
    channel = color.CHROMA
    tip = (SHARED_RANGE_TIP
           + "Shift-drag left of the color sets a minimum key at this hue, right of it a\n"
             "maximum, in % of what sRGB holds. The hues between keys blend.\n"
             "Drag a limit's line to move this hue's key, or add one. Right-click: menu.")

    def _held_chroma(self):
        """The chroma sRGB holds at this lightness and hue: 100% of a key."""
        return oklab.max_chroma(self.picker.lch.lightness, self.picker.lch.hue)

    def _gradient(self):
        share = self._held_chroma() / oklab.CHROMA_MAX

        return self._sampled_gradient(
            share, lambda chroma: self.picker.lch._replace(chroma=chroma)), share

    def _placed_limits(self):
        """Those of a key of this hue too when it rules nothing out (a max at 100%, a min at
        0%): its line is there to drag."""
        chroma_keys, hue = self.link.keys, self.picker.lch.hue
        parts, held_chroma = chroma_keys.parts(hue), self._held_chroma()

        return [PlacedLimit(end, parts.end(end) * held_chroma) for end in limits.ENDS
                if parts.end(end) != keys.NO_KEY.end(end)
                or chroma_keys.find(end, hue) is not None]

    def _shades(self):
        edges = {limits.MINIMUM: self._across(0.0),
                 limits.MAXIMUM: self._across(self._held_chroma())}
        shades = []
        for limit in self._placed_limits():
            across, edge = self._across(limit.value), edges[limit.end]
            shades.append(Shade(min(across, edge), max(across, edge), (across,)))

        return shades

    def _set_limit(self, end, value):
        """Set this hue's key from a chroma. The min stops at the max, and the reverse."""
        held_chroma, hue = self._held_chroma(), self.picker.lch.hue
        if held_chroma <= 0.0:          # black or white: no chroma to take a part of
            return

        part, opposite = value / held_chroma, self.link.keys.part(limits.other_end(end), hue)
        part = max(opposite, part) if end == limits.MAXIMUM else min(opposite, part)
        self.link.keys.set_at(end, hue, part)
        self.limited.emit()

    def contextMenuEvent(self, event):
        held_chroma = self._held_chroma()
        value = self._value_at(event.pos().x())
        percent = min(1.0, value / held_chroma) * 100 if held_chroma else 0.0
        menu = QtWidgets.QMenu(self)
        commands = {}
        for end in limits.ENDS:
            action = menu.addAction("Set %s key here: %.0f%% at %.0f\u00b0"
                                    % (end, percent, self.picker.lch.hue))
            action.setEnabled(held_chroma > 0.0)
            commands[action] = functools.partial(self._set_limit, end, value)
        menu.addSeparator()
        clear = menu.addAction("Delete all chroma keys")
        clear.setEnabled(bool(self.link.keys))
        commands[clear] = self._clear_keys
        command = commands.get(menu.exec_(event.globalPos()))
        if command:
            command()

    def _clear_keys(self):
        self.link.keys.clear()
        self.limited.emit()


SLIDERS = {color.LIGHTNESS: LightnessSlider, color.CHROMA: ChromaSlider, color.HUE: HueSlider}
