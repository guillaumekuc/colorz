"""The ring of hues, the triangle of the current hue, and the dots of the chroma keys."""
import functools
import math
import typing

from PyQt5 import QtCore, QtGui, QtWidgets

from . import color, keys, limits, oklab, painting, wheel_geometry

TRIANGLE_COLUMNS = 80   # rendered width of the triangle, scaled up smoothly
DOT_RADIUS = 3.5
DOT_GRAB = DOT_RADIUS + 3
DOT_ROOM = 10           # between the ring and the widget's edge or the triangle
END_NAMES = {limits.MINIMUM: "Min", limits.MAXIMUM: "Max"}
CURVE_NAMES = {keys.ROUND: "Round", "1": "Smooth", "2": "Low for longer",
               "3": "Low for longest"}
SHADE = QtGui.QColor(0, 0, 0, 150)


class KeyDot(typing.NamedTuple):
    """A chroma key as drawn: its place in keys.Keys, and on the widget."""
    end: str
    index: int
    center: QtCore.QPointF


def kept_channel(event):
    """The channel a modifier key keeps: Shift the lightness, Ctrl the chroma."""
    if event.modifiers() & QtCore.Qt.ShiftModifier:
        return color.LIGHTNESS

    return color.CHROMA if event.modifiers() & QtCore.Qt.ControlModifier else None


class HueWheel(QtWidgets.QWidget):
    picked = QtCore.pyqtSignal(object)      # color.Lch
    keyed = QtCore.pyqtSignal()             # a chroma key was changed here

    def __init__(self, picker):
        super().__init__()
        self.picker = picker
        self.gamut = None
        self.triangle_image = None
        self.triangle_place = None      # the hue and bounds the image was rendered for
        self.drag = None                # called with the mouse event of each move
        self.held = {}                  # {channel: its value} kept during a triangle drag
        self.setToolTip("Drag in the triangle with Shift to keep the lightness, "
                        "with Ctrl to keep the chroma.")
        self.setMinimumSize(150, 150)
        self.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Expanding)

    def sizeHint(self):
        return QtCore.QSize(260, 260)

    @property
    def keys(self):
        return self.picker.link.keys

    def _geometry(self):
        """Of the current hue. The ring gives way to the dots when there are keys."""
        hue = self.picker.lch.hue
        if self.gamut is None or self.gamut.hue != hue:
            self.gamut = wheel_geometry.Gamut(hue)

        return wheel_geometry.WheelGeometry(self.width(), self.height(),
                                            DOT_ROOM if self.keys else 0, self.gamut)

    # Painting

    def paintEvent(self, _event):
        geometry = self._geometry()
        painter = painting.smooth_painter(self)
        self._draw_ring(painter, geometry)
        self._draw_triangle(painter, geometry)
        for dot in self._key_dots(geometry):
            self._draw_key_dot(painter, dot)

        direction = painting.hue_direction(self.picker.lch.hue)
        painting.draw_marker_line(painter,
                                  geometry.center + direction * (geometry.inner_radius - 1),
                                  geometry.center + direction * (geometry.outer_radius + 1))
        painting.draw_marker_ring(painter, geometry.point_of(self.picker.lch), 5)

    @staticmethod
    def _draw_ring(painter, geometry):
        ring = QtGui.QPainterPath()
        for radius in (geometry.outer_radius, geometry.inner_radius):
            ring.addEllipse(geometry.center, radius, radius)
        painter.fillPath(ring, painting.hue_ring_gradient(geometry.center))

    def _draw_triangle(self, painter, geometry):
        bounds = geometry.bounds()
        place = (geometry.gamut.hue, bounds.toRect())
        if self.triangle_place != place:
            self.triangle_image = self._rendered_triangle(geometry)
            self.triangle_place = place

        outline = QtGui.QPainterPath()
        outline.addPolygon(QtGui.QPolygonF([geometry.black, geometry.white, geometry.tip]))
        outline.closeSubpath()
        painter.save()
        painter.setClipPath(outline)
        painter.drawImage(bounds, self.triangle_image)
        self._shade_ruled_out(painter, geometry)
        painter.restore()

    @staticmethod
    def _rendered_triangle(geometry):
        bounds = geometry.bounds()
        scale = TRIANGLE_COLUMNS / max(1.0, bounds.width())
        rows = max(2, int(bounds.height() * scale))
        image = QtGui.QImage(TRIANGLE_COLUMNS, rows, QtGui.QImage.Format_RGB32)
        for row in range(rows):
            down = bounds.top() + (row + 0.5) / scale
            for column in range(TRIANGLE_COLUMNS):
                lch = geometry.color_at(bounds.left() + (column + 0.5) / scale, down)
                image.setPixel(column, row, painting.packed(oklab.oklch_to_srgb(lch)))

        return image

    def _shade_ruled_out(self, painter, geometry):
        """Darken what the chroma keys rule out at this hue. A part of the chroma is the
        same part of every row, so a limit is the triangle with its tip pulled in."""
        black, white, tip = geometry.black, geometry.white, geometry.tip
        parts = self.keys.parts(geometry.gamut.hue)
        grey = black + (white - black) * geometry.gamut.cusp_lightness
        outlines = {limits.MINIMUM: [black, white], limits.MAXIMUM: [black, tip, white]}
        for end, outline in outlines.items():
            if parts.end(end) == keys.NO_KEY.end(end):
                continue
            limit_tip = grey + (tip - grey) * parts.end(end)
            painter.setPen(QtCore.Qt.NoPen)
            painter.setBrush(SHADE)
            painter.drawPolygon(QtGui.QPolygonF([*outline, limit_tip]))
            painter.setPen(QtGui.QPen(painting.LIMIT_LINE, 1))
            painter.drawPolyline(QtGui.QPolygonF([black, limit_tip, white]))

    @staticmethod
    def _draw_key_dot(painter, dot):
        """Max keys are full, min keys hollow."""
        is_hollow = dot.end == limits.MINIMUM
        light_pen = QtGui.QPen(painting.LIGHT_DOT, 1.5)
        painter.setBrush(QtCore.Qt.NoBrush)
        painter.setPen(QtGui.QPen(painting.DARK, 3.5 if is_hollow else 2))
        painter.drawEllipse(dot.center, DOT_RADIUS, DOT_RADIUS)
        painter.setPen(light_pen if is_hollow else QtCore.Qt.NoPen)
        painter.setBrush(QtCore.Qt.NoBrush if is_hollow else painting.LIGHT_DOT)
        painter.drawEllipse(dot.center, DOT_RADIUS, DOT_RADIUS)

    # Chroma keys

    def _key_dots(self, geometry):
        """Max keys outside the ring, min keys inside."""
        radii = {limits.MINIMUM: geometry.inner_radius - DOT_ROOM / 2,
                 limits.MAXIMUM: geometry.outer_radius + DOT_ROOM / 2 + 1}

        return [KeyDot(end, index,
                       geometry.center + painting.hue_direction(key.hue) * radius)
                for end, radius in radii.items()
                for index, key in enumerate(self.keys.sets[end])]

    def _dot_at(self, point):
        """The key dot under a point, or None."""
        def gap(dot):
            return math.hypot(point.x() - dot.center.x(), point.y() - dot.center.y())

        dots = [dot for dot in self._key_dots(self._geometry()) if gap(dot) <= DOT_GRAB]

        return min(dots, key=gap, default=None)

    def _key_text(self, dot):
        key = self.keys.sets[dot.end][dot.index]

        return "%s chroma %.0f%% at %.0f\u00b0" % (END_NAMES[dot.end], key.part * 100, key.hue)

    def event(self, event):
        dot = self._dot_at(event.pos()) if event.type() == QtCore.QEvent.ToolTip else None
        if dot is None:
            return super().event(event)

        QtWidgets.QToolTip.showText(
            event.globalPos(),
            self._key_text(dot) + "\nDrag to change its hue. Right-click: %, delete, curve.",
            self)

        return True

    def contextMenuEvent(self, event):
        dot = self._dot_at(event.pos())
        if dot is None:
            return

        menu = QtWidgets.QMenu(self)
        commands = {menu.addAction(self._key_text(dot) + "..."):
                    functools.partial(self._ask_part, dot),
                    menu.addAction("Delete"):
                    functools.partial(self.keys.remove, dot.end, dot.index)}
        menu.addSeparator()
        commands.update(self._add_curves(menu.addMenu("Between keys")))
        command = commands.get(menu.exec_(event.globalPos()))
        if command:
            command()
            self.keyed.emit()

    def _add_curves(self, menu):
        """A checkable entry per curve. Returns what each one does."""
        commands = {}
        for curve in keys.CURVES:
            action = menu.addAction(CURVE_NAMES[curve])
            action.setCheckable(True)
            action.setChecked(curve == self.keys.curve)
            commands[action] = functools.partial(setattr, self.keys, "curve", curve)

        return commands

    def _ask_part(self, dot):
        part, is_accepted = QtWidgets.QInputDialog.getDouble(
            self, "Colorz", "%s chroma, in %% of what sRGB holds" % END_NAMES[dot.end],
            self.keys.sets[dot.end][dot.index].part * 100, 0.0, 100.0, 1)
        if is_accepted:
            self.keys.set_part(dot.end, dot.index, part / 100)

    # Mouse

    def mousePressEvent(self, event):
        if event.button() != QtCore.Qt.LeftButton:
            return

        dot = self._dot_at(event.pos())
        if dot:                         # it moves with the first move, not on the press
            self.drag = functools.partial(self._drag_key, dot)
            return

        geometry = self._geometry()
        is_on_ring = geometry.distance(event.pos()) >= geometry.inner_radius - 2
        self.drag = self._drag_ring if is_on_ring else self._drag_triangle
        self.held = {}
        self.drag(event)

    def mouseMoveEvent(self, event):
        if event.buttons() & QtCore.Qt.LeftButton and self.drag:
            self.drag(event)

    def mouseReleaseEvent(self, _event):
        self.drag = None

    def _drag_key(self, dot, event):
        self.keys.set_hue(dot.end, dot.index, self._geometry().hue_at(event.pos()))
        self.keyed.emit()

    def _drag_ring(self, event):
        self.picked.emit(self.picker.lch._replace(hue=self._geometry().hue_at(event.pos())))

    def _drag_triangle(self, event):
        geometry, point = self._geometry(), QtCore.QPointF(event.pos())
        kept = self._kept_value(kept_channel(event))
        picked = geometry.color_at(point.x(), point.y())
        if color.LIGHTNESS in kept:
            lightness = kept[color.LIGHTNESS]
            picked = picked._replace(lightness=lightness,
                                     chroma=geometry.chroma_along(point, lightness))
        elif color.CHROMA in kept:
            picked = picked._replace(chroma=kept[color.CHROMA])
            picked = picked._replace(lightness=oklab.nearest_lightness(
                picked, geometry.gamut.cusp_lightness))
        self.picked.emit(picked)

    def _kept_value(self, channel):
        """{channel: its value when the modifier key went down}, empty without one."""
        if channel not in self.held:
            self.held = {channel: self.picker.lch.channel(channel)} if channel else {}

        return self.held
