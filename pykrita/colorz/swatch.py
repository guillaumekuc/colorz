"""Krita's foreground and background, the mark that links them and the range warning."""
from PyQt5 import QtCore, QtGui, QtWidgets

from . import color, limits, oklab, painting

SQUARE = 30
CORNER_RADIUS = 3
MARK_SIZE = 13
SLOT_NAMES = {color.FOREGROUND: "Foreground", color.BACKGROUND: "Background"}
SIDES = {limits.MINIMUM: "below", limits.MAXIMUM: "above"}
VALUE_TEXTS = {color.LIGHTNESS: lambda value: "%.1f%%" % (value * 100),
               color.CHROMA: lambda value: "%.3f" % value}


def draw_link(painter, area, pen_color, width):
    """Two overlapping rings."""
    size = area.width() * 0.6
    painter.setPen(QtGui.QPen(pen_color, width))
    painter.setBrush(QtCore.Qt.NoBrush)
    painter.drawEllipse(QtCore.QRectF(area.left(), area.bottom() - size, size, size))
    painter.drawEllipse(QtCore.QRectF(area.right() - size, area.top(), size, size))


def draw_warning(painter, area):
    """Amber triangle with an exclamation mark."""
    middle, top = area.center().x(), area.top()
    painter.setPen(QtGui.QPen(painting.DARK, 1, QtCore.Qt.SolidLine, QtCore.Qt.RoundCap,
                              QtCore.Qt.RoundJoin))
    painter.setBrush(QtGui.QColor(255, 190, 40))
    painter.drawPolygon(QtGui.QPolygonF([
        QtCore.QPointF(middle, top + 1),
        QtCore.QPointF(area.right() - 0.5, area.bottom() - 1),
        QtCore.QPointF(area.left() + 0.5, area.bottom() - 1)]))
    painter.setPen(QtGui.QPen(QtGui.QColor(0, 0, 0), 1.5, QtCore.Qt.SolidLine,
                              QtCore.Qt.FlatCap))
    for start, stop in ((4.5, 8.3), (9.3, 10.8)):
        painter.drawLine(QtCore.QPointF(middle, top + start), QtCore.QPointF(middle, top + stop))


class Swatch(QtWidgets.QWidget):
    """Clicking a square makes it the color the picker edits: it comes to the front, outlined.
    Nothing is swapped, and Krita still paints with the foreground."""
    activated = QtCore.pyqtSignal(str)      # a slot
    link_toggled = QtCore.pyqtSignal()
    offset_opened = QtCore.pyqtSignal()

    def __init__(self, picker):
        super().__init__()
        self.picker = picker
        self.warnings = []      # a line for each value outside the shared range
        self.setFixedSize(46, 46)
        self.setToolTip(
            "Click foreground or background to edit it here. "
            "Painting still uses the foreground.\n"
            "Corner mark: link the active color to the other one by an offset.\n"
            "Double-click the linked color (small mark) to edit its offset, minimum and maximum.")

    # The squares fill two corners, the link mark and the warning the other two.

    def _squares(self):
        return {color.FOREGROUND: QtCore.QRectF(1, 1, SQUARE, SQUARE),
                color.BACKGROUND: QtCore.QRectF(self.width() - SQUARE - 1,
                                                self.height() - SQUARE - 1, SQUARE, SQUARE)}

    def _link_area(self):
        return QtCore.QRectF(self.width() - MARK_SIZE, 0, MARK_SIZE, MARK_SIZE)

    def _warning_area(self):
        return QtCore.QRectF(0, self.height() - MARK_SIZE, MARK_SIZE, MARK_SIZE)

    def _slot_at(self, point):
        """The active square is in front, so it wins the overlap."""
        squares, active = self._squares(), self.picker.active

        return next((slot for slot in (active, color.other_slot(active))
                     if squares[slot].contains(point)), None)

    # Warnings

    def _found_warnings(self):
        picker = self.picker
        other = oklab.srgb_to_oklch(picker.other_rgb, picker.lch.hue)
        colors = {picker.active: picker.lch, color.other_slot(picker.active): other}

        return [self._warning_text(slot, passed) for slot in color.SLOTS
                for passed in picker.link.passed_limits(colors[slot])]

    @staticmethod
    def _warning_text(slot, passed):
        value_text = VALUE_TEXTS[passed.channel]

        return "%s: %s %s is %s the %s, %s" % (
            SLOT_NAMES[slot], passed.channel, value_text(passed.value), SIDES[passed.end],
            passed.end, value_text(passed.limit))

    def event(self, event):
        is_on_warning = (event.type() == QtCore.QEvent.ToolTip and bool(self.warnings)
                         and self._warning_area().contains(QtCore.QPointF(event.pos())))
        if not is_on_warning:
            return super().event(event)

        QtWidgets.QToolTip.showText(
            event.globalPos(), "Outside the shared range\n" + "\n".join(self.warnings), self)

        return True

    # Painting

    def paintEvent(self, _event):
        painter = QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.Antialiasing)
        self._draw_squares(painter)
        self._draw_link_mark(painter)
        self.warnings = self._found_warnings()
        if self.warnings:
            draw_warning(painter, self._warning_area())
        self._draw_relative_mark(painter)

    def _draw_squares(self, painter):
        """The active one in front: dark outline outside, light inside, like the markers."""
        squares, active = self._squares(), self.picker.active
        behind, front = squares[color.other_slot(active)], squares[active]
        middle_grey = self.palette().mid().color()
        for square, rgb, outline in (
                (behind, self.picker.other_rgb, middle_grey),
                (front, oklab.oklch_to_srgb(self.picker.lch), QtGui.QColor(0, 0, 0))):
            painter.setPen(QtGui.QPen(outline, 1))
            painter.setBrush(QtGui.QColor.fromRgbF(*rgb))
            painter.drawRoundedRect(square.adjusted(0.5, 0.5, -0.5, -0.5),
                                    CORNER_RADIUS, CORNER_RADIUS)
        painter.setPen(QtGui.QPen(painting.LIGHT, 1))
        painter.setBrush(QtCore.Qt.NoBrush)
        painter.drawRoundedRect(front.adjusted(1.5, 1.5, -1.5, -1.5),
                                CORNER_RADIUS - 1, CORNER_RADIUS - 1)

    def _draw_link_mark(self, painter):
        """Off, not in mid(): it is almost the window color in dark themes."""
        mark_color = self.palette().windowText().color()
        mark_color.setAlpha(170)
        if self.picker.link.is_on:
            mark_color = self.palette().highlight().color()
        draw_link(painter, self._link_area().adjusted(2, 2, -2, -2), mark_color, 1.5)

    def _draw_relative_mark(self, painter):
        """In the outer corner, visible even when the square is behind."""
        slot = self.picker.relative_slot()
        if slot is None:
            return

        square = self._squares()[slot]
        corner = square.topLeft() + QtCore.QPointF(3, 3)
        if slot == color.BACKGROUND:
            corner = square.bottomRight() - QtCore.QPointF(11, 11)
        mark = QtCore.QRectF(corner, QtCore.QSizeF(8, 8))
        draw_link(painter, mark, painting.DARK, 3)
        draw_link(painter, mark, painting.LIGHT, 1.2)

    # Mouse

    def mousePressEvent(self, event):
        if event.button() != QtCore.Qt.LeftButton:
            return

        point = QtCore.QPointF(event.pos())
        slot = self._slot_at(point)
        if self._link_area().contains(point):
            self.link_toggled.emit()
        elif slot not in (None, self.picker.active):
            self.activated.emit(slot)

    def mouseDoubleClickEvent(self, event):
        """Its first click brought the square to the front."""
        slot = self._slot_at(QtCore.QPointF(event.pos()))
        is_on_relative = slot is not None and slot == self.picker.relative_slot()
        is_left = event.button() == QtCore.Qt.LeftButton
        if is_left and is_on_relative and slot == self.picker.active:
            self.offset_opened.emit()
        else:
            self.mousePressEvent(event)
