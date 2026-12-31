"""The ring of hues, the triangle of the current hue, and the dots of the chroma keys."""
import functools
import math
import typing

from PyQt5 import QtCore, QtGui, QtWidgets

from . import color, keys, limits, oklab, painting, wheel_geometry

TRIANGLE_COLUMNS = 80   # rendered width of the triangle, scaled up smoothly
ROUGH_COLUMNS = 40      # while the hue is dragged: each step renders a new triangle
DOT_RADIUS = 3.5
CURRENT_DOT_RADIUS = 5.0     # of the keys at the current hue: the C slider edits those
DOT_GRAB = DOT_RADIUS + 3
CLICK_SLACK = 3         # pixels a press on a dot may move and still be a click
END_NAMES = {limits.MINIMUM: "Min", limits.MAXIMUM: "Max"}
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
        self.is_rough = False           # the image has ROUGH_COLUMNS
        self.is_hue_dragged = False     # here or on the h slider
        self.drag = None                # called with the mouse event of each move
        self.held = {}                  # {channel: its value} kept during a triangle drag
        self.setToolTip("Drag in the triangle with Shift to keep the lightness, "
                        "with Ctrl to keep the chroma.")
        self.setMouseTracking(True)
        self.setMinimumSize(150, 150)
        self.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Expanding)

    def sizeHint(self):
        return QtCore.QSize(260, 260)

    @property
    def keys(self):
        return self.picker.link.keys

    def _geometry(self):
        """Of the current hue."""
        hue = self.picker.lch.hue
        if self.gamut is None or self.gamut.hue != hue:
            self.gamut = wheel_geometry.Gamut(hue)

        return wheel_geometry.WheelGeometry(self.width(), self.height(), self.gamut)

    def set_hue_dragged(self, is_dragged):
        self.is_hue_dragged = is_dragged
        self.update()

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
        if self.triangle_place != place or (self.is_rough and not self.is_hue_dragged):
            self.is_rough = self.is_hue_dragged
            self.triangle_image = self._rendered_triangle(
                geometry, ROUGH_COLUMNS if self.is_rough else TRIANGLE_COLUMNS)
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
    def _rendered_triangle(geometry, columns):
        bounds = geometry.bounds()
        scale = columns / max(1.0, bounds.width())
        rows = max(2, int(bounds.height() * scale))
        image = QtGui.QImage(columns, rows, QtGui.QImage.Format_RGB32)
        for row in range(rows):
            down = bounds.top() + (row + 0.5) / scale
            for column in range(columns):
                lch = geometry.color_at(bounds.left() + (column + 0.5) / scale, down)
                image.setPixel(column, row, painting.packed(oklab.oklch_to_srgb(lch)))

        return image

    def _shade_ruled_out(self, painter, geometry):
        """Darken what the lightness range and the chroma keys rule out at this hue, once
        where both do: the outlines all turn the same way, so a winding fill joins them.
        QPainterPath.united loses one of them at some hues."""
        ruled_out = QtGui.QPainterPath()
        ruled_out.setFillRule(QtCore.Qt.WindingFill)
        for outline in (*self._ruled_out_lightness(geometry), *self._ruled_out_chroma(geometry)):
            ruled_out.addPolygon(QtGui.QPolygonF(outline))
            ruled_out.closeSubpath()
        painter.fillPath(ruled_out, SHADE)

    def _ruled_out_lightness(self, geometry):
        return [geometry.band(ruled.minimum, ruled.maximum)
                for ruled in self.picker.link.ruled_out(color.LIGHTNESS)]

    def _ruled_out_chroma(self, geometry):
        """A part of the chroma is the same part of every row, so a limit is the triangle
        with its tip pulled in."""
        black, white, tip = geometry.black, geometry.white, geometry.tip
        parts = self.keys.parts(geometry.gamut.hue)
        grey = black + (white - black) * geometry.gamut.cusp_lightness
        outlines = {limits.MINIMUM: [white, black], limits.MAXIMUM: [black, tip, white]}

        return [[*outline, grey + (tip - grey) * parts.end(end)]
                for end, outline in outlines.items()
                if parts.end(end) != keys.NO_KEY.end(end)]

    def _draw_key_dot(self, painter, dot):
        """Max keys are full, min keys hollow, those of the current hue larger."""
        is_current = self.keys.find(dot.end, self.picker.lch.hue) == dot.index
        radius = CURRENT_DOT_RADIUS if is_current else DOT_RADIUS
        is_hollow = dot.end == limits.MINIMUM
        light_pen = QtGui.QPen(painting.LIGHT_DOT, 1.5)
        painter.setBrush(QtCore.Qt.NoBrush)
        painter.setPen(QtGui.QPen(painting.DARK, 3.5 if is_hollow else 2))
        painter.drawEllipse(dot.center, radius, radius)
        painter.setPen(light_pen if is_hollow else QtCore.Qt.NoPen)
        painter.setBrush(QtCore.Qt.NoBrush if is_hollow else painting.LIGHT_DOT)
        painter.drawEllipse(dot.center, radius, radius)

    # Chroma keys

    def _key_dots(self, geometry):
        """Max keys outside the ring, min keys inside."""
        radii = {limits.MINIMUM: geometry.inner_radius - wheel_geometry.DOT_ROOM / 2,
                 limits.MAXIMUM: geometry.outer_radius + wheel_geometry.DOT_ROOM / 2 + 1}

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
            self._key_text(dot) + "\nClick to go to its hue, then set its % on the C slider.\n"
            "Drag to change its hue. Ctrl-click to delete. Right-click: menu.",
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
        command = commands.get(menu.exec_(event.globalPos()))
        if command:
            command()
            self.keyed.emit()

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
        if dot:
            self.set_hue_dragged(True)
            self.drag = self._pressed_key(dot, event)
            return

        geometry = self._geometry()
        is_on_ring = geometry.distance(event.pos()) >= geometry.inner_radius - 2
        self.drag = self._drag_ring if is_on_ring else self._drag_triangle
        self.held = {}
        self.set_hue_dragged(is_on_ring)
        self.drag(event)

    def mouseMoveEvent(self, event):
        if event.buttons() & QtCore.Qt.LeftButton:
            if self.drag:
                self.drag(event)
            return

        self.setCursor(QtCore.Qt.PointingHandCursor if self._dot_at(event.pos())
                       else QtCore.Qt.ArrowCursor)

    def mouseReleaseEvent(self, _event):
        self.drag = None
        self.set_hue_dragged(False)

    def _pressed_key(self, dot, event):
        """Ctrl deletes the key, as on a point of Photoshop's curves. Else its hue becomes the
        current one, so the C slider edits this key. Returns what the next moves do."""
        if event.modifiers() & QtCore.Qt.ControlModifier:
            self.keys.remove(dot.end, dot.index)
            self.keyed.emit()
            return None

        self._pick_hue(self.keys.sets[dot.end][dot.index].hue)

        return functools.partial(self._start_key_drag, dot, event.pos())

    def _start_key_drag(self, dot, pressed, event):
        """The key keeps its exact hue until the mouse has clearly moved."""
        if (event.pos() - pressed).manhattanLength() > CLICK_SLACK:
            self.drag = functools.partial(self._drag_key, dot)
            self.drag(event)

    def _drag_key(self, dot, event):
        """The current hue goes along: the triangle shows what the key allows there."""
        hue = self._geometry().hue_at(event.pos())
        self.keys.set_hue(dot.end, dot.index, hue)
        self.keyed.emit()
        self._pick_hue(hue)

    def _drag_ring(self, event):
        self._pick_hue(self._geometry().hue_at(event.pos()))

    def _pick_hue(self, hue):
        if hue != self.picker.lch.hue:
            self.picked.emit(self.picker.lch._replace(hue=hue))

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
