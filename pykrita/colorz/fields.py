"""The label and number of each channel, and the popup that edits the whole offset."""
import functools
import typing

from PyQt5 import QtCore, QtGui, QtWidgets

from . import color, limits, link, oklab, sliders

# How a channel of the relative color follows the base.
ADD = "add"             # base + offset
SCALE = "scale"         # base x factor
AIM = "aim"             # toward the target hue, negative: away from it
SIGNS = {None: "", ADD: "\u0394", SCALE: "\u00d7", AIM: "\u00bb"}


class Unit(typing.NamedTuple):
    symbol: str
    scale: float            # shown value for 1
    decimals: int
    step: float             # of the arrows and the mouse wheel, as shown


UNITS = {color.LIGHTNESS: Unit("%", 100, 1, 1.0), color.CHROMA: Unit("", 1, 3, 0.005),
         color.HUE: Unit("\u00b0", 1, 1, 1.0)}
FACTOR_UNIT = Unit("", 1, 2, 0.05)
FACTOR_RANGE = limits.Limits(0.0, link.MAX_FACTOR)
OFFSET_RANGES = {color.LIGHTNESS: limits.Limits(-1.0, 1.0),
                 color.CHROMA: limits.Limits(-oklab.CHROMA_MAX, oklab.CHROMA_MAX),
                 color.HUE: limits.Limits(-180.0, 180.0)}

# A hue typed or stepped past an end goes around, as on its slider.
TYPED_RANGES = {**sliders.CHANNEL_RANGES, color.HUE: limits.Limits(-360.0, 720.0)}


def offset_mode(current_link, channel):
    if channel == color.HUE and current_link.is_aimed:
        return AIM

    return SCALE if channel in current_link.scaled else ADD


def offset_unit(channel, mode):
    return FACTOR_UNIT if mode == SCALE else UNITS[channel]


def offset_range(channel, mode):
    return FACTOR_RANGE if mode == SCALE else OFFSET_RANGES[channel]


class NumberField(QtWidgets.QDoubleSpinBox):
    """Shows a value in its unit; edited reports it back in the channel's own scale."""
    edited = QtCore.pyqtSignal(float)

    def __init__(self, width):
        super().__init__()
        self.unit = FACTOR_UNIT
        self.setButtonSymbols(QtWidgets.QAbstractSpinBox.NoButtons)
        self.setKeyboardTracking(False)
        self.setFixedWidth(width)
        self.setAlignment(QtCore.Qt.AlignRight)
        self.valueChanged.connect(lambda shown: self.edited.emit(shown / self.unit.scale))

    # A dot or a comma, whichever the system uses: a tablet's keypad often has only one.

    def _with_system_point(self, text):
        point = self.locale().decimalPoint()

        return text.replace(".", point).replace(",", point)

    def validate(self, text, cursor):
        return super().validate(self._with_system_point(text), cursor)

    def valueFromText(self, text):
        return super().valueFromText(self._with_system_point(text))

    def show_number(self, value, unit, allowed):
        """Set the field without reporting it as typed."""
        self.unit = unit
        self.blockSignals(True)
        self.setDecimals(unit.decimals)
        self.setSingleStep(unit.step)
        self.setRange(allowed.minimum * unit.scale, allowed.maximum * unit.scale)
        self.setValue(value * unit.scale)
        self.blockSignals(False)


class ValueField(NumberField):
    """A channel's value, or while the relative color is edited, its offset. The keyboard goes
    back to Krita's shortcuts after Enter; a click elsewhere in Colorz does it too, see
    docker.py."""

    def __init__(self, channel):
        super().__init__(48)
        self.channel = channel
        self.mode = None
        self.setFocusPolicy(QtCore.Qt.StrongFocus)      # the mouse wheel does not take it
        self.show_value(0.0, None)

    def textFromValue(self, value):
        text = super().textFromValue(value)

        return "+" + text if self.mode == ADD and value > 0 else text

    def keyPressEvent(self, event):
        super().keyPressEvent(event)
        if event.key() in (QtCore.Qt.Key_Return, QtCore.Qt.Key_Enter):
            self.clearFocus()

    def show_value(self, value, mode):
        self.mode = mode
        allowed = offset_range(self.channel, mode) if mode else TYPED_RANGES[self.channel]
        self.show_number(value, offset_unit(self.channel, mode), allowed)


class ChannelLabel(QtWidgets.QLabel):
    """L, C or h, with the sign of its mode while the relative color is edited. In the
    target's hue while aimed."""
    TIPS = {ADD: "Added to the base. Click to scale the base instead.",
            SCALE: "Scales the base. Click to add to the base instead."}
    HUE_TIPS = {ADD: "Turns the hue the same way for every base. "
                     "Click to shift toward a target hue.",
                AIM: "Shifts toward the target hue (the ring on the slider, drag it), "
                     "by the shorter way\nand never past it. Negative: away from it. "
                     "Click for a plain offset."}
    TARGET_LIGHTNESS = 0.7      # one for all, so any hue reads on the panel
    TARGET_CHROMA = 0.13
    clicked = QtCore.pyqtSignal()

    def __init__(self, channel):
        super().__init__(channel)
        self.channel = channel
        self.tips = self.HUE_TIPS if channel == color.HUE else self.TIPS
        self.setFixedWidth(16)          # room for the sign
        self.setAlignment(QtCore.Qt.AlignCenter)

    def show_mode(self, mode, target):
        self.setText(SIGNS[mode] + self.channel)
        style = self._target_style(target) if mode == AIM else ""
        if style != self.styleSheet():
            self.setStyleSheet(style)
        self.setToolTip(self.tips[mode] if mode else "")
        if mode:
            self.setCursor(QtCore.Qt.PointingHandCursor)
        else:
            self.unsetCursor()

    def _target_style(self, target):
        rgb = oklab.oklch_to_srgb(oklab.fitted(
            color.Lch(self.TARGET_LIGHTNESS, self.TARGET_CHROMA, target)))

        return "ChannelLabel { color: %s; }" % QtGui.QColor.fromRgbF(*rgb).name()

    def mousePressEvent(self, event):
        if event.button() == QtCore.Qt.LeftButton:
            self.clicked.emit()


class OffsetEditor(QtWidgets.QWidget):
    """Popup: the offset (or factor) of the relative color, and the min/max of the result.
    Only an edited field is stored: the others stay exact, not rounded."""
    changed = QtCore.pyqtSignal()

    def __init__(self, parent, current_link):
        super().__init__(parent, QtCore.Qt.Popup)
        self.setAttribute(QtCore.Qt.WA_DeleteOnClose)
        self.link = current_link
        self.grid = QtWidgets.QGridLayout(self)
        self.grid.setContentsMargins(8, 8, 8, 8)
        for column, title in enumerate(("Offset", "Min", "Max"), 1):
            self.grid.addWidget(QtWidgets.QLabel(title), 0, column, QtCore.Qt.AlignRight)
        for row, channel in enumerate(color.CHANNELS, 1):
            self._add_offset(row, channel)
            if channel in limits.NO_LIMITS:     # C has keys, set on its slider and the ring
                self._add_limits(row, channel)
        if current_link.is_aimed:
            self._add_target(len(color.CHANNELS) + 1)

    def _add_offset(self, row, channel):
        mode = offset_mode(self.link, channel)
        self.grid.addWidget(QtWidgets.QLabel(SIGNS[mode] + channel), row, 0)
        field = self._added_field(row, 1, functools.partial(self.link.set_channel, channel))
        field.show_number(self.link.offset.channel(channel), offset_unit(channel, mode),
                          offset_range(channel, mode))

    def _add_limits(self, row, channel):
        for column, end in enumerate(limits.ENDS, 2):
            field = self._added_field(row, column,
                                      functools.partial(self._store_limit, channel, end))
            field.show_number(self.link.limits[channel].end(end), UNITS[channel],
                              limits.NO_LIMITS[channel])

    def _add_target(self, row):
        self.grid.addWidget(QtWidgets.QLabel("Toward"), row, 0)
        self._added_field(row, 1, self.link.set_target).show_number(
            self.link.target, UNITS[color.HUE], limits.NO_LIMITS[color.HUE])

    def _added_field(self, row, column, store):
        def store_and_report(value):
            store(value)
            self.changed.emit()

        field = NumberField(56)
        field.edited.connect(store_and_report)
        self.grid.addWidget(field, row, column)

        return field

    def _store_limit(self, channel, end, value):
        """As typed: unlike a dragged one, it does not push the other limit."""
        self.link.limits[channel] = self.link.limits[channel].with_end(end, value)
