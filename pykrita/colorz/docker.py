"""Colorz: OKLCH color picker docker.

- Ring: hue, each at its most chromatic sRGB color; fixed, like Krita's ring.
  sRGB red sits at 9 o'clock and hue runs clockwise, as in Krita's selector.
- Triangle: fixed, pointing right as in Photoshop's wheel: the hue's most
  chromatic color (its cusp) at the right tip, white top-left, black
  bottom-left. Lightness is linear across it, so
  lines of equal L are straight; chroma runs from the grey edge (0) to the two
  outer edges (the sRGB gamut edge at that L). Every in-gamut color of the hue
  is in the triangle, chroma is stretched per row to fill it. Shift while dragging
  keeps the lightness: only chroma changes. Ctrl keeps the chroma: only lightness
  changes, as far as sRGB holds that chroma.
- Sliders, one row each: L and C drawn at the other two current values; h is
  fixed (each hue at its cusp) so the hue stays readable at low chroma. Dragging
  past an end of h goes on from the other end.
- Swatch: foreground and background; click one to edit it here (it comes to the
  front, outlined). Nothing is swapped: Krita still paints with the foreground.
- Link (the mark in the swatch's corner): the active color becomes an offset from the
  other one and follows it; X swaps the roles too. See relative.py.
  While the relative color is edited, the sliders also mark the base (arrows, not
  movable) and the fields hold the offset. Click the label of L or C to scale
  the base instead of adding to it, the label of h to shift toward a target hue (the ring
  on its slider, drag it) instead of by a fixed angle.
- Min and max: Shift-drag or right-click a slider; what they rule out is darkened. Drag a
  limit's line to move it. Those of L and C are shared by both colors, linked or not: a
  pick may pass them, and a warning sign then shows in the swatch's lower corner. The
  relative color never does, whatever the offset asks. Those of h are the relative
  color's only.
- Chroma keys: the min and max of C are set per hue, in % of what sRGB holds, and blend from
  one key to the next (keys.py). Dots around the ring: max keys outside, full; min keys
  inside, hollow. Drag one to change its hue, right-click it for its %, to delete it or to
  choose the curve between keys. The triangle darkens what they rule out at its hue.
Picks go to the active one of Krita's two colors; a color set elsewhere is
read back about 4 times a second. Colors are sRGB (Krita converts them to the
image's color space).
"""
import math

from krita import DockWidget, Krita, ManagedColor
from PyQt5.QtCore import Qt, QEvent, QTimer, QPointF, QRectF, QSize, pyqtSignal
from PyQt5.QtGui import (QColor, QImage, QPainter, QPainterPath, QPen,
                         QConicalGradient, QPolygonF)
from PyQt5.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QDoubleSpinBox,
                             QLabel, QSizePolicy, QAbstractSpinBox, QGridLayout, QMenu,
                             QToolTip, QInputDialog)

from . import keys, oklab, relative

HUE_AT_LEFT = 29.2      # OKLCH hue of sRGB red: placed at 9 o'clock
RING_STEP = 5           # degrees between ring color stops
TABLE_N = 128           # lightness samples of the gamut edge for one hue
TRI_RES = 80            # rendered width of the triangle, scaled up smoothly
SLIDER_RES = 48         # rendered samples of a slider gradient
POLL_MS = 250
KEY_R = 3.5             # radius of a chroma key's dot
KEY_ROOM = 10           # between the ring and the widget's edge or the triangle, for the dots
KEY_CURVES = {"round": "Round", "1": "Smooth", "2": "Low for longer", "3": "Low for longest"}
SAVE_MS = 500           # wait after the last change of the link before saving it

_link = None            # relative.Link, shared by the dockers of all windows
_pairs = {}             # Krita window -> relative.Pair, while linked


def shared_link():
    global _link
    if _link is None:
        _link = relative.Link.loads(Krita.instance().readSetting("colorz", "link", ""))
    return _link

_ring_stops = None


def ring_stops():
    """(hue, sRGB) of each hue's cusp, computed once."""
    global _ring_stops
    if _ring_stops is None:
        _ring_stops = []
        for i in range(0, 360 // RING_STEP + 1):
            h = (i * RING_STEP) % 360
            L, C = oklab.cusp(h)
            _ring_stops.append((h, oklab.oklch_to_srgb(L, C, h)))
    return _ring_stops


_seam = None
_hue_strip = [None]


def ring_seam_color():
    global _seam
    if _seam is None:
        h = (180 + HUE_AT_LEFT) % 360
        _seam = QColor.fromRgbF(*oklab.oklch_to_srgb(*oklab.cusp(h), h))
    return _seam


def _argb(rgb):
    r, g, b = rgb
    return 0xFF000000 | (round(r * 255) << 16) | (round(g * 255) << 8) | round(b * 255)


def _marker_ring(p, center, radius):
    """Selector circle: dark outside, light inside."""
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(QColor(0, 0, 0, 200), 2))
    p.drawEllipse(center, radius + 1, radius + 1)
    p.setPen(QPen(QColor(255, 255, 255, 230), 1.5))
    p.drawEllipse(center, radius - 0.5, radius - 0.5)


def _marker_line(p, a, b):
    p.setPen(QPen(QColor(0, 0, 0, 200), 4, Qt.SolidLine, Qt.FlatCap))
    p.drawLine(a, b)
    p.setPen(QPen(QColor(255, 255, 255, 230), 1.5, Qt.SolidLine, Qt.FlatCap))
    p.drawLine(a, b)


def _marker_arrows(p, x, height):
    """Reference position: an arrow at each edge pointing at it, another shape than
    the full line of the movable marker."""
    p.setPen(Qt.NoPen)
    for half, depth, color in ((5.0, 6.5, QColor(0, 0, 0, 220)),
                               (3.4, 4.4, QColor(255, 255, 255, 240))):
        p.setBrush(color)
        for edge, way in ((0, 1), (height, -1)):
            p.drawPolygon(QPolygonF([QPointF(x - half, edge), QPointF(x + half, edge),
                                     QPointF(x, edge + way * depth)]))


class HueTriangle(QWidget):
    picked = pyqtSignal(float, float, float)   # L, C, h
    keyed = pyqtSignal()                       # a chroma key was changed here

    def __init__(self, picker):
        super().__init__()
        self.picker = picker
        self.table_hue = None
        self.cmax = []
        self.Lc = 0.5
        self.image = None
        self.image_key = None
        self.mode = None
        self.held = None          # ("L" or "C", its value) kept during a triangle drag
        self.key = None           # the chroma key being dragged: (end, index)
        self.setToolTip("Drag in the triangle with Shift to keep the lightness, with Ctrl to keep the chroma.")
        self.setMinimumSize(150, 150)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

    def sizeHint(self):
        return QSize(260, 260)

    # --- hue table ----------------------------------------------------------
    def _table(self, h):
        if self.table_hue != h:
            self.cmax = [oklab.max_chroma(i / TABLE_N, h) for i in range(TABLE_N + 1)]
            self.Lc = oklab.cusp(h)[0]
            self.table_hue = h

    def cmax_at(self, L):
        x = min(1.0, max(0.0, L)) * TABLE_N
        i = min(TABLE_N - 1, int(x))
        return self.cmax[i] + (self.cmax[i + 1] - self.cmax[i]) * (x - i)

    # --- geometry -----------------------------------------------------------
    def _geometry(self):
        cx, cy = self.width() / 2, self.height() / 2
        room = KEY_ROOM if shared_link().keys else 0    # the ring gives way to the dots
        R = min(cx, cy) - 2 - room
        T = max(10.0, R * 0.14)
        r = R - T - max(4, room)
        # Points right, as Photoshop's wheel: cusp right, white top-left, black bottom-left.
        K = QPointF(cx - r / 2, cy + r * math.cos(math.pi / 6))
        W = QPointF(cx - r / 2, cy - r * math.cos(math.pi / 6))
        Cu = QPointF(cx + r, cy)
        return QPointF(cx, cy), R, T, K, W, Cu

    def _row(self, L):
        """The line of equal lightness L: its grey end and its gamut end."""
        _c, _R, _T, K, W, Cu = self._geometry()
        G = K + (W - K) * L
        Lc = self.Lc
        if L >= Lc:
            t = (L - Lc) / (1 - Lc) if Lc < 1 else 0.0
            B = Cu + (W - Cu) * t
        else:
            B = K + (Cu - K) * (L / Lc if Lc > 0 else 0.0)
        return G, B

    def to_point(self, L, C):
        cm = self.cmax_at(L)
        u = min(1.0, C / cm) if cm > 1e-6 else 0.0
        G, B = self._row(L)
        return G + (B - G) * u

    def chroma_along(self, P, L):
        """Chroma of the point of L's line nearest to P."""
        G, B = self._row(L)
        d, v = B - G, P - G
        length2 = d.x() ** 2 + d.y() ** 2
        u = (v.x() * d.x() + v.y() * d.y()) / length2 if length2 > 1e-9 else 0.0
        return min(1.0, max(0.0, u)) * self.cmax_at(L)

    def from_point(self, P, K, W, Cu):
        """Widget point -> (L, u); points outside are clamped onto the triangle."""
        return self._lu(P.x(), P.y(), K.x(), K.y(), W.x(), W.y(), Cu.x(), Cu.y())

    def _lu(self, x, y, kx, ky, wx, wy, cx, cy):
        den = (wy - cy) * (kx - cx) + (cx - wx) * (ky - cy)
        k = max(0.0, ((wy - cy) * (x - cx) + (cx - wx) * (y - cy)) / den)
        w = max(0.0, ((cy - ky) * (x - cx) + (kx - cx) * (y - cy)) / den)
        c = max(0.0, 1 - k - w)
        s = k + w + c
        w, c = w / s, c / s
        Lc = self.Lc
        L = w + c * Lc
        if L >= Lc:
            u = c * (1 - Lc) / (1 - L) if 1 - L > 1e-9 else 0.0
        else:
            u = c * Lc / L if L > 1e-9 else 0.0
        return min(1.0, max(0.0, L)), min(1.0, max(0.0, u))

    # --- painting -----------------------------------------------------------
    @staticmethod
    def _bounds(*pts):
        xs, ys = [q.x() for q in pts], [q.y() for q in pts]
        return min(xs), min(ys), max(xs), max(ys)

    def _render_triangle(self, K, W, Cu, h):
        left, top, right, bottom = self._bounds(K, W, Cu)
        scale = TRI_RES / max(1.0, right - left)
        iw = TRI_RES
        ih = max(2, int((bottom - top) * scale))
        img = QImage(iw, ih, QImage.Format_RGB32)
        pts = (K.x(), K.y(), W.x(), W.y(), Cu.x(), Cu.y())
        for j in range(ih):
            y = top + (j + 0.5) / scale
            for i in range(iw):
                L, u = self._lu(left + (i + 0.5) / scale, y, *pts)
                img.setPixel(i, j, _argb(oklab.oklch_to_srgb(L, u * self.cmax_at(L), h)))
        return img

    def paintEvent(self, _event):
        L, C, h = self.picker.lch
        self._table(h)
        center, R, T, K, W, Cu = self._geometry()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)

        # Ring: fixed hue colors.
        grad = QConicalGradient(center, 0)
        for hh, rgb in ring_stops():
            pos = ((180 + HUE_AT_LEFT - hh) % 360) / 360
            grad.setColorAt(pos, QColor.fromRgbF(*rgb))
        grad.setColorAt(0.0, ring_seam_color())   # 3 o'clock, where the gradient wraps
        grad.setColorAt(1.0, ring_seam_color())
        ring = QPainterPath()
        ring.addEllipse(center, R, R)
        ring.addEllipse(center, R - T, R - T)
        p.fillPath(ring, grad)

        # Triangle.
        left, top, right, bottom = self._bounds(K, W, Cu)
        key = (h, round(left), round(top), round(right), round(bottom))
        if self.image_key != key:
            self.image = self._render_triangle(K, W, Cu, h)
            self.image_key = key
        tri = QPainterPath()
        tri.addPolygon(QPolygonF([K, W, Cu]))
        tri.closeSubpath()
        p.save()
        p.setClipPath(tri)
        p.drawImage(QRectF(left, top, right - left, bottom - top), self.image)
        self._draw_ruled_out(p, h)
        p.restore()
        self._draw_keys(p)

        # Markers.
        a = math.radians(180 + HUE_AT_LEFT - h)
        d = QPointF(math.cos(a), -math.sin(a))
        _marker_line(p, center + d * (R - T - 1), center + d * (R + 1))
        _marker_ring(p, self.to_point(L, C), 5)

    def _draw_ruled_out(self, p, h):
        """Darken what the chroma keys rule out at this hue. A part of the chroma is the
        same part of every row, so a limit is the triangle with its tip pulled in."""
        _c, _R, _T, K, W, Cu = self._geometry()
        low, high = shared_link().keys.parts(h)
        G = K + (W - K) * self.Lc
        for part, nothing, rest in ((low, 0.0, [K, W]), (high, 1.0, [K, Cu, W])):
            if part == nothing:                 # rules nothing out
                continue
            tip = G + (Cu - G) * part
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(0, 0, 0, 150))
            p.drawPolygon(QPolygonF(rest + [tip]))
            p.setPen(QPen(QColor(255, 255, 255, 150), 1))
            p.drawPolyline(QPolygonF([K, tip, W]))

    # --- chroma keys --------------------------------------------------------
    def _key_dots(self):
        """(end, index, center) of each key's dot: max keys outside the ring, min inside."""
        center, R, T, _K, _W, _Cu = self._geometry()
        for end, radius in ((keys.MIN, R - T - KEY_ROOM / 2), (keys.MAX, R + KEY_ROOM / 2 + 1)):
            for i, (h, _part) in enumerate(shared_link().keys.sets[end]):
                a = math.radians(180 + HUE_AT_LEFT - h)
                yield end, i, center + QPointF(math.cos(a), -math.sin(a)) * radius

    def _draw_keys(self, p):
        for end, _i, dot in self._key_dots():
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(QColor(0, 0, 0, 200), 3.5 if end == keys.MIN else 2))
            p.drawEllipse(dot, KEY_R, KEY_R)
            p.setPen(QPen(QColor(255, 255, 255, 240), 1.5) if end == keys.MIN else Qt.NoPen)
            p.setBrush(Qt.NoBrush if end == keys.MIN else QColor(255, 255, 255, 240))
            p.drawEllipse(dot, KEY_R, KEY_R)

    def _key_at(self, pos):
        """The key whose dot is under pos: (end, index) or None."""
        near = [(math.hypot(pos.x() - dot.x(), pos.y() - dot.y()), (end, i))
                for end, i, dot in self._key_dots()]
        gap, key = min(near, default=(0.0, None))
        return key if gap <= KEY_R + 3 else None

    @staticmethod
    def _key_text(key):
        end, i = key
        h, part = shared_link().keys.sets[end][i]
        return "%s chroma %.0f%% at %.0f\u00b0" % (("Min", "Max")[end], part * 100, h)

    def event(self, e):
        if e.type() == QEvent.ToolTip:
            key = self._key_at(e.pos())
            if key:
                QToolTip.showText(e.globalPos(), self._key_text(key)
                                  + "\nDrag to change its hue. Right-click: %, delete, curve.", self)
                return True
        return super().event(e)

    def contextMenuEvent(self, e):
        key = self._key_at(e.pos())
        if not key:
            return
        end, i = key
        chroma = shared_link().keys
        menu = QMenu(self)
        value = menu.addAction(self._key_text(key) + "...")
        delete = menu.addAction("Delete")
        menu.addSeparator()
        between = menu.addMenu("Between keys")
        curves = {}
        for curve in keys.CURVES:
            action = between.addAction(KEY_CURVES[curve])
            action.setCheckable(True)
            action.setChecked(curve == chroma.curve)
            curves[action] = curve
        chosen = menu.exec_(e.globalPos())
        if chosen is None:
            return
        if chosen is value:
            part, ok = QInputDialog.getDouble(self, "Colorz", "%s chroma, in %% of what sRGB holds"
                                              % ("Min", "Max")[end],
                                              chroma.sets[end][i][1] * 100, 0.0, 100.0, 1)
            if not ok:
                return
            chroma.set_part(end, i, part / 100)
        elif chosen is delete:
            chroma.remove(end, i)
        else:
            chroma.curve = curves[chosen]
        self.keyed.emit()

    # --- mouse --------------------------------------------------------------
    def _hue_at(self, pos, center):
        a = math.degrees(math.atan2(-(pos.y() - center.y()), pos.x() - center.x()))
        return (180 + HUE_AT_LEFT - a) % 360

    @staticmethod
    def _kept(e):
        """The channel a modifier key keeps: Shift the lightness, Ctrl the chroma."""
        if e.modifiers() & Qt.ShiftModifier:
            return "L"
        return "C" if e.modifiers() & Qt.ControlModifier else None

    def _handle(self, pos, keep):
        center, R, T, K, W, Cu = self._geometry()
        L, C, h = self.picker.lch
        if self.mode == "key":
            shared_link().keys.set_hue(*self.key, self._hue_at(pos, center))
            self.keyed.emit()
            return
        if self.mode == "ring":
            self.picked.emit(L, C, self._hue_at(pos, center))
            return
        if not self.held or self.held[0] != keep:
            self.held = (keep, L if keep == "L" else C) if keep else None
        if keep == "L":
            L = self.held[1]
            self.picked.emit(L, self.chroma_along(QPointF(pos), L), h)
            return
        L, u = self.from_point(QPointF(pos), K, W, Cu)
        if keep == "C":
            C = self.held[1]
            self.picked.emit(oklab.lightness_with(C, L, h, self.Lc), C, h)
        else:
            self.picked.emit(L, u * self.cmax_at(L), h)

    def mousePressEvent(self, e):
        if e.button() != Qt.LeftButton:
            return
        self.key = self._key_at(e.pos())
        if self.key:                        # it moves with the first move, not on the press
            self.mode = "key"
            return
        center, R, T, _K, _W, _Cu = self._geometry()
        dist = math.hypot(e.pos().x() - center.x(), e.pos().y() - center.y())
        self.mode = "ring" if dist >= R - T - 2 else "triangle"
        self.held = None
        self._handle(e.pos(), self._kept(e))

    def mouseMoveEvent(self, e):
        if e.buttons() & Qt.LeftButton and self.mode:
            self._handle(e.pos(), self._kept(e))

    def mouseReleaseEvent(self, _e):
        self.mode = None


class LchSlider(QWidget):
    """One of L, C, h. L and C are drawn at the other two current values; h is fixed."""
    moved = pyqtSignal(float)
    limited = pyqtSignal()       # its min or max, or the target hue, was changed here
    RANGES = {"L": (0.0, 1.0), "C": (0.0, oklab.C_MAX), "h": (0.0, 360.0)}
    GRAB = 4                     # how close to a limit's line a press takes it, in pixels

    def __init__(self, picker, kind):
        super().__init__()
        self.picker = picker
        self.kind = kind
        self.lo, self.hi = self.RANGES[kind]
        self.setFixedHeight(18)
        self.dragged = None      # the limit being dragged: (end, limits at the press)
        self.aiming = False      # the target hue is being dragged
        self.setMouseTracking(True)
        self.setCursor(Qt.PointingHandCursor)
        who = ("Linked color: " if kind == "h" else
               "Range shared by both colors; only the linked color is kept inside it.\n")
        if kind == "C":
            self.setToolTip(who + "Shift-drag left of the color sets a minimum key at this hue, right of it a\n"
                            "maximum, in % of what sRGB holds. The hues between keys blend.\n"
                            "Drag a limit's line to move this hue's key, or add one. Right-click: menu.")
            return
        self.setToolTip(who + "Shift-drag left of the color sets a minimum, right of it a maximum.\n"
                        "Drag a limit's line to move it, to the slider's end to remove it. Right-click: menu."
                        + ("\nWith \u00bbh, drag the ring to set the hue to shift toward." if kind == "h" else ""))

    def _has_limits(self):
        """L and C: always, shared by both colors. h: only for the relative color."""
        return self.kind != "h" or bool(self.picker.reference())

    def _x(self, v):
        return (v - self.lo) / (self.hi - self.lo) * (self.width() - 1)

    def paintEvent(self, _event):
        L, C, h = self.picker.lch
        want_c = self.picker.want_c
        base = self.picker.reference()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        r = QRectF(self.rect())
        p.fillRect(r, self.palette().window().color().darker(120))
        end = 1.0
        if self.kind == "h":
            if _hue_strip[0] is None:
                img = QImage(len(ring_stops()), 1, QImage.Format_RGB32)
                for i, (_hh, rgb) in enumerate(ring_stops()):
                    img.setPixel(i, 0, _argb(rgb))
                _hue_strip[0] = img
            p.drawImage(r, _hue_strip[0])
            self._draw_markers(p, h, base)
            return
        if self.kind == "C":
            end = oklab.max_chroma(L, h) / oklab.C_MAX
        img = QImage(SLIDER_RES, 1, QImage.Format_RGB32)
        for i in range(SLIDER_RES):
            v = self.lo + (self.hi - self.lo) * end * i / (SLIDER_RES - 1)
            if self.kind == "L":
                rgb = oklab.oklch_to_srgb(v, min(want_c, oklab.max_chroma(v, h)), h)
            else:
                rgb = oklab.oklch_to_srgb(L, v, h)
            img.setPixel(i, 0, _argb(rgb))
        p.drawImage(QRectF(r.x(), r.y(), r.width() * end, r.height()), img)
        self._draw_markers(p, {"L": L, "C": C}[self.kind], base)

    def _draw_markers(self, p, value, base):
        if self._has_limits():
            self._draw_limits(p)
        if base:
            _marker_arrows(p, self._x(base["LCh".index(self.kind)]), self.height())
        x = self._x(value)
        _marker_line(p, QPointF(x, 0), QPointF(x, self.height()))
        target = self._target()
        if target is not None:
            _marker_ring(p, QPointF(self._x(target), self.height() / 2), 4)

    def _target(self):
        """The hue the relative color shifts toward, on the h slider while it does."""
        link = shared_link()
        return link.target if self.kind == "h" and link.aimed and self.picker.reference() else None

    def _draw_limits(self, p):
        """Darken what the min and max rule out, with a line at each limit."""
        if self.kind == "C":
            self._draw_key_limits(p)
            return
        first, last = relative.NO_LIMITS[self.kind]
        for a, b in shared_link().outside(self.kind):
            left, right = self._x(a), self._x(b) if b < last else self.width()
            p.fillRect(QRectF(left, 0, right - left, self.height()), QColor(0, 0, 0, 165))
            p.setPen(QPen(QColor(255, 255, 255, 150), 1))
            for v, x in ((a, left), (b, right)):
                if first < v < last:
                    p.drawLine(QPointF(x, 0), QPointF(x, self.height()))

    def _holds(self):
        """The chroma sRGB holds at this lightness and hue: 100% of a key."""
        L, _C, h = self.picker.lch
        return oklab.max_chroma(L, h)

    def _key_lines(self):
        """The (end, chroma) of the min and max that rule something out at this hue."""
        parts, holds = shared_link().keys.parts(self.picker.lch[2]), self._holds()
        return [(end, part * holds) for end, part in enumerate(parts)
                if part != keys.NO_KEY[end]]

    def _draw_key_limits(self, p):
        for end, value in self._key_lines():
            x, edge = self._x(value), self._x(self._holds() if end else 0.0)
            p.fillRect(QRectF(min(x, edge), 0, abs(edge - x), self.height()), QColor(0, 0, 0, 165))
            p.setPen(QPen(QColor(255, 255, 255, 150), 1))
            p.drawLine(QPointF(x, 0), QPointF(x, self.height()))

    def _set_key(self, end, value):
        """Set this hue's key from a chroma. The min stops at the max, and the reverse."""
        holds, h = self._holds(), self.picker.lch[2]
        if holds <= 0.0:                # black or white: no chroma to take a part of
            return
        chroma = shared_link().keys
        low, high = chroma.part(keys.MIN, h), chroma.part(keys.MAX, h)
        part = value / holds
        chroma.set_at(end, h, max(low, part) if end == keys.MAX else min(high, part))
        self.limited.emit()

    def _key_menu(self, e):
        chroma, holds, h = shared_link().keys, self._holds(), self.picker.lch[2]
        value = self._value_at(e.pos().x())
        text = "%.0f%% at %.0f\u00b0" % (min(1.0, value / holds) * 100 if holds else 0.0, h)
        menu = QMenu(self)
        low = menu.addAction("Set minimum key here: " + text)
        high = menu.addAction("Set maximum key here: " + text)
        for action in (low, high):
            action.setEnabled(holds > 0.0)
        menu.addSeparator()
        clear = menu.addAction("Delete all chroma keys")
        clear.setEnabled(bool(chroma))
        chosen = menu.exec_(e.globalPos())
        if chosen is clear:
            chroma.clear()
            self.limited.emit()
        elif chosen is not None:
            self._set_key(keys.MIN if chosen is low else keys.MAX, value)

    def contextMenuEvent(self, e):
        if not self._has_limits():
            return
        if self.kind == "C":
            self._key_menu(e)
            return
        t = min(1.0, max(0.0, e.pos().x() / max(1, self.width() - 1)))
        value = self.lo + t * (self.hi - self.lo)
        text = {"L": "%.1f%%" % (value * 100), "C": "%.3f" % value,
                "h": "%.1f\u00b0" % value}[self.kind]
        link = shared_link()
        menu = QMenu(self)
        aim = None
        if self.kind == "h":
            aim = menu.addAction("Shift toward this hue: %s" % text)
            menu.addSeparator()
        low = menu.addAction("Set minimum %s here: %s" % (self.kind, text))
        high = menu.addAction("Set maximum %s here: %s" % (self.kind, text))
        menu.addSeparator()
        clear = menu.addAction("Clear minimum and maximum")
        clear.setEnabled(bool(link.outside(self.kind)))
        chosen = menu.exec_(e.globalPos())
        if chosen is None:
            return
        if chosen is aim:
            link.set_target(self.picker.reference(), value)
        elif chosen is clear:
            link.clear_limits(self.kind)
        else:
            link.set_limit(self.kind, 0 if chosen is low else 1, value)
        self.limited.emit()

    def _limit_at(self, x):
        """The limit whose line is under x: 0 (min), 1 (max) or None."""
        if not self._has_limits():
            return None
        if self.kind == "C":
            limits = self._key_lines()
        else:
            first, last = relative.NO_LIMITS[self.kind]
            limits = [(end, v) for end, v in enumerate(shared_link().limits[self.kind]) if first < v < last]
        lines = [(abs(x - self._x(v)), end) for end, v in limits]
        if len(lines) == 2 and lines[0][0] == lines[1][0]:      # both in one place
            lines = [lines[0] if x < self._x(limits[0][1]) else lines[1]]
        gap, end = min(lines, default=(self.GRAB + 1, None))
        return end if gap <= self.GRAB else None

    def _drag_limit(self, x):
        end, start = self.dragged
        t = min(1.0, max(0.0, x / max(1, self.width() - 1)))
        if self.kind == "C":
            self._set_key(end, self.lo + t * (self.hi - self.lo))
            return
        link = shared_link()
        link.limits[self.kind] = start      # a limit pushed on the way comes back
        link.set_limit(self.kind, end, self.lo + t * (self.hi - self.lo))
        self.limited.emit()

    def _on_target(self, x):
        target = self._target()
        return target is not None and abs(x - self._x(target)) <= self.GRAB + 1

    def _drag_target(self, x):
        base = self.picker.reference()
        if base:
            shared_link().set_target(base, self._value_at(x))
            self.limited.emit()

    def _hover(self, x):
        held = self._on_target(x) or self._limit_at(x) is not None
        self.setCursor(Qt.SizeHorCursor if held else Qt.PointingHandCursor)

    def _value_at(self, x):
        t = x / max(1, self.width() - 1)
        if self.kind == "h" and not 0.0 <= t <= 1.0:
            t %= 1.0                    # dragged past an end: go on from the other one
        t = min(1.0, max(0.0, t))
        return self.lo + t * (self.hi - self.lo)

    def _pick(self, pos):
        self.moved.emit(self._value_at(pos.x()))

    def mousePressEvent(self, e):
        if e.button() != Qt.LeftButton:
            return
        x = e.pos().x()
        end = self._limit_at(x)
        limits = shared_link().limits.get(self.kind)    # None for C, which has keys
        if self._on_target(x):
            self.aiming = True              # like a limit, it moves with the first move
        elif end is not None:
            self.dragged = (end, limits)    # it moves with the first move, not on the press
        elif e.modifiers() & Qt.ShiftModifier and self._has_limits():
            value = self.lo + x / max(1, self.width() - 1) * (self.hi - self.lo)
            color = self.picker.lch["LCh".index(self.kind)]
            self.dragged = (shared_link().end_beside(self.kind, value, color), limits)
            self._drag_limit(x)
            self.setCursor(Qt.SizeHorCursor)
        else:
            self._pick(e.pos())

    def mouseMoveEvent(self, e):
        if not e.buttons() & Qt.LeftButton:
            self._hover(e.pos().x())
        elif self.aiming:
            self._drag_target(e.pos().x())
        elif self.dragged:
            self._drag_limit(e.pos().x())
        else:
            self._pick(e.pos())

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.dragged, self.aiming = None, False
            self._hover(e.pos().x())


class ValueField(QDoubleSpinBox):
    """A channel's value, or while the relative color is edited, its signed offset
    ("add"), its factor ("scale") or its shift toward the target hue ("aim",
    negative: away from it)."""
    REACH = {"L": 1.0, "C": oklab.C_MAX, "h": 180.0}

    def __init__(self, kind, decimals, scale):
        super().__init__()
        self.kind, self.mode = kind, None
        self.unit_decimals, self.unit_scale = decimals, scale
        self.scale = scale
        self.setButtonSymbols(QAbstractSpinBox.NoButtons)
        self.setKeyboardTracking(False)
        self.setFixedWidth(48)
        self.setAlignment(Qt.AlignRight)
        self.show_value(0.0, None)

    def textFromValue(self, value):
        text = super().textFromValue(value)
        return "+" + text if self.mode == "add" and value > 0 else text

    def show_value(self, value, mode):
        """Set the field without reporting it as typed."""
        self.mode = mode
        lo, hi = LchSlider.RANGES[self.kind]
        if mode in ("add", "aim"):
            lo, hi = -self.REACH[self.kind], self.REACH[self.kind]
        elif mode == "scale":
            lo, hi = 0.0, relative.MAX_FACTOR
        self.scale = 1 if mode == "scale" else self.unit_scale
        self.blockSignals(True)
        self.setDecimals(2 if mode == "scale" else self.unit_decimals)
        self.setRange(lo * self.scale, hi * self.scale)
        self.setValue(value * self.scale)
        self.blockSignals(False)


class FgBgSwatch(QWidget):
    """Foreground (top-left) and background (bottom-right). Clicking one makes it the
    color the picker edits: it comes to the front, outlined. Nothing is swapped, and
    Krita still paints with the foreground."""
    activate = pyqtSignal(str)   # "fg" or "bg"
    toggle_link = pyqtSignal()
    edit_offset = pyqtSignal()
    S = 30          # square size
    R = 3           # corner radius

    def __init__(self, picker):
        super().__init__()
        self.picker = picker
        self.setFixedSize(46, 46)
        self.setToolTip("Click foreground or background to edit it here. Painting still uses the foreground.\n"
                        "Corner mark: link the active color to the other one by an offset.\n"
                        "Double-click the linked color (small mark) to edit its offset, minimum and maximum.")
        self.warnings = []      # what is outside the shared range, a line each

    def _rects(self):
        s = self.S
        fg = QRectF(1, 1, s, s)
        bg = QRectF(self.width() - s - 1, self.height() - s - 1, s, s)
        return fg, bg

    def _link_rect(self):
        return QRectF(self.width() - 13, 0, 13, 13)     # free corner, top right

    def _warning_rect(self):
        return QRectF(0, self.height() - 13, 13, 13)    # the other free corner, bottom left

    def _find_warnings(self):
        """A line for each channel of the two colors outside the shared range."""
        picker, link = self.picker, shared_link()
        other = oklab.srgb_to_oklch(*picker.other_rgb, hue_if_grey=picker.lch[2])
        colors = {picker.active: picker.lch, relative.other(picker.active): other}
        lines = []
        for slot, name in (("fg", "Foreground"), ("bg", "Background")):
            for kind, value, limit, end in link.outside_range(colors[slot]):
                show = "%.1f%%" if kind == "L" else "%.3f"
                unit = 100 if kind == "L" else 1
                lines.append(("%s: %s " + show + " is %s the %s, " + show)
                             % (name, kind, value * unit, ("below", "above")[end],
                                ("minimum", "maximum")[end], limit * unit))
        return lines

    def event(self, e):
        if (e.type() == QEvent.ToolTip and self.warnings
                and self._warning_rect().contains(QPointF(e.pos()))):
            QToolTip.showText(e.globalPos(), "Outside the shared range\n" + "\n".join(self.warnings), self)
            return True
        return super().event(e)

    @staticmethod
    def _draw_warning(p, r):
        """Amber triangle with an exclamation mark."""
        x = r.center().x()
        p.setPen(QPen(QColor(0, 0, 0, 200), 1, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.setBrush(QColor(255, 190, 40))
        p.drawPolygon(QPolygonF([QPointF(x, r.top() + 1), QPointF(r.right() - 0.5, r.bottom() - 1),
                                 QPointF(r.left() + 0.5, r.bottom() - 1)]))
        p.setPen(QPen(QColor(0, 0, 0), 1.5, Qt.SolidLine, Qt.FlatCap))
        p.drawLine(QPointF(x, r.top() + 4.5), QPointF(x, r.top() + 8.3))
        p.drawLine(QPointF(x, r.top() + 9.3), QPointF(x, r.top() + 10.8))

    @staticmethod
    def _draw_link(p, r, color, width):
        """Two overlapping rings."""
        d = r.width() * 0.6
        p.setPen(QPen(color, width))
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(QRectF(r.left(), r.bottom() - d, d, d))
        p.drawEllipse(QRectF(r.right() - d, r.top(), d, d))

    def paintEvent(self, _event):
        fg_r, bg_r = self._rects()
        picker = self.picker
        own = oklab.oklch_to_srgb(*picker.lch)
        rects = {"fg": fg_r, "bg": bg_r}
        active = picker.active
        inactive = "bg" if active == "fg" else "fg"
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(self.palette().mid().color(), 1))
        p.setBrush(QColor.fromRgbF(*picker.other_rgb))
        p.drawRoundedRect(rects[inactive].adjusted(0.5, 0.5, -0.5, -0.5), self.R, self.R)
        # Active color in front: dark outline outside, light inside, like the markers.
        p.setPen(QPen(QColor(0, 0, 0), 1))
        p.setBrush(QColor.fromRgbF(*own))
        p.drawRoundedRect(rects[active].adjusted(0.5, 0.5, -0.5, -0.5), self.R, self.R)
        p.setPen(QPen(QColor(255, 255, 255, 230), 1))
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(rects[active].adjusted(1.5, 1.5, -1.5, -1.5), self.R - 1, self.R - 1)

        linked = shared_link().on
        pal = self.palette()
        off = pal.windowText().color()  # not mid(): it is almost the window color in dark themes
        off.setAlpha(170)
        self._draw_link(p, self._link_rect().adjusted(2, 2, -2, -2),
                        pal.highlight().color() if linked else off, 1.5)
        self.warnings = self._find_warnings()
        if self.warnings:
            self._draw_warning(p, self._warning_rect())
        slot = picker.relative_slot()
        if slot:                        # in the outer corner, visible even when behind
            r = rects[slot]
            mark = (QRectF(r.left() + 3, r.top() + 3, 8, 8) if slot == "fg"
                    else QRectF(r.right() - 11, r.bottom() - 11, 8, 8))
            self._draw_link(p, mark, QColor(0, 0, 0, 200), 3)
            self._draw_link(p, mark, QColor(255, 255, 255, 230), 1.2)

    def mousePressEvent(self, e):
        if e.button() != Qt.LeftButton:
            return
        fg_r, bg_r = self._rects()
        pos = QPointF(e.pos())
        if self._link_rect().contains(pos):
            self.toggle_link.emit()
            return
        front = self.picker.active
        if (fg_r if front == "fg" else bg_r).contains(pos):
            return                      # already active (the front square wins the overlap)
        if fg_r.contains(pos):
            self.activate.emit("fg")
        elif bg_r.contains(pos):
            self.activate.emit("bg")

    def mouseDoubleClickEvent(self, e):
        # The first click brought the square to the front.
        slot = self.picker.relative_slot()
        pos = QPointF(e.pos())
        if (e.button() == Qt.LeftButton and slot and slot == self.picker.active
                and self._rects()[0 if slot == "fg" else 1].contains(pos)):
            self.edit_offset.emit()
        else:
            self.mousePressEvent(e)


class ChannelLabel(QLabel):
    """L, C or h; while the relative color is edited, with a delta (offset from
    the base) or a times sign (scale of the base). A click on L or C goes from
    one to the other; on h, from an offset to a shift toward the target hue (a double
    chevron, in that hue) and back."""
    SIGNS = {None: "", "add": "\u0394", "scale": "\u00d7", "aim": "\u00bb"}
    TIPS = {"add": "Added to the base. Click to scale the base instead.",
            "scale": "Scales the base. Click to add to the base instead."}
    HUE_TIPS = {"add": "Turns the hue the same way for every base. Click to shift toward a target hue.",
                "aim": "Shifts toward the target hue (the ring on the slider, drag it), by the shorter way\n"
                       "and never past it. Negative: away from it. Click for a plain offset."}
    clicked = pyqtSignal()

    def __init__(self, kind):
        super().__init__(kind)
        self.kind = kind
        self.setFixedWidth(16)          # room for the sign
        self.setAlignment(Qt.AlignCenter)

    def show_mode(self, mode, target):
        self.setText(self.SIGNS[mode] + self.kind)
        style = ""
        if mode == "aim":               # one lightness, so any hue reads on the panel
            rgb = oklab.oklch_to_srgb(0.7, min(0.13, oklab.max_chroma(0.7, target)), target)
            style = "ChannelLabel { color: %s; }" % QColor.fromRgbF(*rgb).name()
        if style != self.styleSheet():
            self.setStyleSheet(style)
        if mode:
            self.setCursor(Qt.PointingHandCursor)
            self.setToolTip((self.HUE_TIPS if self.kind == "h" else self.TIPS)[mode])
        else:
            self.unsetCursor()
            self.setToolTip("")

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.clicked.emit()


class OffsetEditor(QWidget):
    """Popup: the offset (or factor) of the relative color, and the min/max of the result."""
    changed = pyqtSignal()
    ROWS = (("L", 1, 100, 100.0), ("C", 3, 1, oklab.C_MAX), ("h", 1, 1, 180.0))

    def __init__(self, parent, link):
        super().__init__(parent, Qt.Popup)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.link = link
        grid = QGridLayout(self)
        grid.setContentsMargins(8, 8, 8, 8)
        for col, text in enumerate(("Offset", "Min", "Max")):
            grid.addWidget(QLabel(text), 0, col + 1, Qt.AlignRight)
        self.fields = {}
        for i, (kind, decimals, scale, reach) in enumerate(self.ROWS):
            scaled = kind in link.scaled
            aim = kind == "h" and link.aimed
            sign = "\u00bb" if aim else "\u00d7" if scaled else "\u0394"
            grid.addWidget(QLabel(sign + kind), i + 1, 0)
            values, ranges = (link.offset[i],), ((-reach, reach),)
            if kind in link.limits:         # C has keys, set on its slider and the ring
                lo, hi = relative.NO_LIMITS[kind]
                values += tuple(link.limits[kind])
                ranges += ((lo * scale, hi * scale),) * 2
            self.fields[kind] = []
            columns = [(v, span, decimals, scale) for v, span in zip(values, ranges)]
            if scaled:
                columns[0] = (link.offset[i], (0.0, relative.MAX_FACTOR), 2, 1)
            for col, (value, span, digits, unit) in enumerate(columns):
                spin = QDoubleSpinBox()
                spin.setButtonSymbols(QAbstractSpinBox.NoButtons)
                spin.setDecimals(digits)
                spin.setRange(*span)
                spin.setKeyboardTracking(False)
                spin.setFixedWidth(56)
                spin.setAlignment(Qt.AlignRight)
                spin.setValue(value * unit)
                spin.valueChanged.connect(
                    lambda v, n=i, k=kind, c=col, sc=unit: self._edit(n, k, c, v / sc))
                grid.addWidget(spin, i + 1, col + 1)
                self.fields[kind].append(spin)
        if link.aimed:
            grid.addWidget(QLabel("Toward"), len(self.ROWS) + 1, 0)
            spin = QDoubleSpinBox()
            spin.setButtonSymbols(QAbstractSpinBox.NoButtons)
            spin.setDecimals(1)
            spin.setRange(0.0, 360.0)
            spin.setKeyboardTracking(False)
            spin.setFixedWidth(56)
            spin.setAlignment(Qt.AlignRight)
            spin.setValue(link.target)
            spin.valueChanged.connect(self._edit_target)
            grid.addWidget(spin, len(self.ROWS) + 1, 1)
            self.fields["target"] = [spin]

    def _edit_target(self, hue):
        self.link.target = hue % 360.0
        self.changed.emit()

    def _edit(self, index, kind, col, value):
        # Only the field that was edited: the others stay exact, not rounded.
        if col == 0:
            offset = list(self.link.offset)
            offset[index] = value
            self.link.offset = tuple(offset)
        else:
            limits = list(self.link.limits[kind])
            limits[col - 1] = value
            self.link.limits[kind] = tuple(limits)
        self.changed.emit()


class OklchDocker(DockWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Colorz")
        self.lch = (0.7, 0.12, 250.0)
        self.want_c = 0.12        # chroma asked for; shown C is clipped to the gamut
        self.sent_rgb = None      # last color sent to Krita, to ignore its echo
        self.active = "fg"        # which of Krita's two colors this picker edits
        self.other_rgb = (1.0, 1.0, 1.0)   # the one it does not
        self.shown = None         # what the sliders and fields show

        root = QWidget(self)
        lay = QVBoxLayout(root)
        lay.setContentsMargins(4, 4, 4, 4)
        lay.setSpacing(4)
        self.wheel = HueTriangle(self)
        self.wheel.picked.connect(self._from_wheel)
        self.wheel.keyed.connect(self._offset_edited)
        lay.addWidget(self.wheel, 1)

        bottom = QHBoxLayout()
        bottom.setContentsMargins(2, 4, 2, 0)
        bottom.setSpacing(10)
        self.swatch = FgBgSwatch(self)
        self.swatch.activate.connect(self._set_active)
        self.swatch.toggle_link.connect(self._toggle_link)
        self.swatch.edit_offset.connect(self._edit_offset)
        bottom.addWidget(self.swatch, 0, Qt.AlignVCenter)
        rows = QVBoxLayout()
        rows.setSpacing(4)
        bottom.addLayout(rows, 1)
        lay.addLayout(bottom)

        self.sliders, self.spins, self.labels = {}, {}, {}
        for kind, decimals, unit, scale in (("L", 1, "%", 100), ("C", 3, "", 1), ("h", 1, "\u00b0", 1)):
            row = QHBoxLayout()
            row.setSpacing(8)
            lab = ChannelLabel(kind)
            lab.clicked.connect(lambda k=kind: self._next_mode(k))
            slider = LchSlider(self, kind)
            slider.moved.connect(lambda v, k=kind: self._from_slider(k, v))
            slider.limited.connect(self._offset_edited)
            spin = ValueField(kind, decimals, scale)
            spin.valueChanged.connect(lambda v, k=kind: self._from_field(k, v / self.spins[k].scale))
            unit_lab = QLabel(unit)
            unit_lab.setFixedWidth(12)
            row.addWidget(lab)
            row.addWidget(slider, 1)
            row.addWidget(spin)
            row.addSpacing(-4)
            row.addWidget(unit_lab)
            rows.addLayout(row)
            self.sliders[kind], self.spins[kind], self.labels[kind] = slider, spin, lab
        self.setWidget(root)

        self.timer = QTimer(self)
        self.timer.timeout.connect(self._poll_krita)
        self.timer.start(POLL_MS)
        self.save_timer = QTimer(self)
        self.save_timer.setSingleShot(True)
        self.save_timer.timeout.connect(self._save_link)
        self.set_lch(*self.lch, send=False)

    # --- state ---------------------------------------------------------------
    def set_lch(self, L, C, h, send):
        L, h = min(1.0, max(0.0, L)), h % 360.0
        self.lch = (L, min(C, oklab.max_chroma(L, h)), h)
        self._refresh_rows()
        self.spins["C"].setToolTip("Max in sRGB at this L and h: %.3f" % oklab.max_chroma(L, h))
        self.wheel.update()
        self.swatch.update()
        if send and not self._send_linked():
            self._send(oklab.oklch_to_srgb(*self.lch))

    def reference(self):
        """The base color while the relative one is edited here, else None."""
        slot = self.relative_slot()
        return _pairs[self._window()].base if slot and slot == self.active else None

    def _refresh_rows(self):
        """Sliders and fields: the color, or its offset while it is the relative one."""
        base = self.reference()
        offset = shared_link().offset if base else None
        scaled = shared_link().scaled
        target = shared_link().target if base and shared_link().aimed else None
        limits = tuple(shared_link().limits.values()) + shared_link().keys.state()
        shown = (self.lch, self.want_c, base, offset, scaled, target, limits)
        if shown == self.shown:
            return
        self.shown = shown
        self.wheel.update()              # the chroma keys can change alone
        for kind, value in zip("LCh", offset or self.lch):
            mode = ("scale" if kind in scaled else "add") if base else None
            if kind == "h" and target is not None:
                mode = "aim"
            self.labels[kind].show_mode(mode, target)
            self.spins[kind].show_value(value, mode)
            self.sliders[kind].update()

    def _from_wheel(self, L, C, h):
        if h != self.lch[2]:
            self._from_slider("h", h)
            return
        self.want_c = C                  # triangle pick: this chroma is the one asked for
        self.set_lch(L, C, h, send=True)

    def _from_field(self, kind, v):
        if self.spins[kind].mode:
            shared_link().set_channel(kind, v)
            self._offset_edited()
        else:
            self._from_slider(kind, v)

    def _next_mode(self, kind):
        pair = self._pair()
        if pair and self.active == pair.relative_slot:
            link = shared_link()
            if kind == "h":
                link.set_aimed(pair.base, not link.aimed)
            else:
                link.set_scaled(pair.base, kind, kind not in link.scaled)
            self._offset_edited()

    def _from_slider(self, kind, v):
        pair = self._pair()
        if pair and self.active == pair.relative_slot:
            shared_link().take_channel(pair.base, kind, v)
            self._offset_edited()
            return
        L, C, h = self.lch
        if kind == "L":
            self.set_lch(v, self.want_c, h, send=True)
        elif kind == "C":
            self.want_c = v
            self.set_lch(L, v, h, send=True)
        else:
            self.set_lch(L, self.want_c, v, send=True)

    # --- Krita ---------------------------------------------------------------
    def _view(self):
        win = Krita.instance().activeWindow()
        return win.activeView() if win else None

    def _set_active(self, which):
        if which == self.active:
            return
        old = oklab.oklch_to_srgb(*self.lch)
        self.active = which
        pair = self._pair()
        if pair:
            self._show(pair)
            return
        self.sent_rgb = None
        if not self._poll_krita(force=True):        # no canvas: swap what we hold
            new, self.other_rgb = self.other_rgb, old
            L, C, h = oklab.srgb_to_oklch(*new, hue_if_grey=self.lch[2])
            self.want_c = C
            self.set_lch(L, C, h, send=False)

    def _send(self, rgb):
        view = self._view()
        if view is None or view.canvas() is None:
            return
        color = ManagedColor.fromQColor(QColor.fromRgbF(*rgb), view.canvas())
        if self.active == "fg":
            view.setForeGroundColor(color)
        else:
            view.setBackGroundColor(color)
        self.sent_rgb = rgb

    @staticmethod
    def _read(view):
        canvas = view.canvas()
        colors = (view.foregroundColor().colorForCanvas(canvas),
                  view.backgroundColor().colorForCanvas(canvas))
        return tuple((c.redF(), c.greenF(), c.blueF()) for c in colors)

    # --- link ----------------------------------------------------------------
    def relative_slot(self):
        """The slot holding the relative color, None if not linked or no canvas."""
        pair = _pairs.get(self._window()) if shared_link().on else None
        return pair.relative_slot if pair else None

    @staticmethod
    def _window():
        win = Krita.instance().activeWindow()
        return win.qwindow() if win else None

    def _pair(self):
        """The active window's two colors, up to date with Krita. None if not linked
        or no canvas."""
        link = shared_link()
        view = self._view() if link.on else None
        if view is None or view.canvas() is None:
            return None
        window = self._window()
        fg, bg = self._read(view)
        pair = _pairs.get(window)
        if pair is None:
            slot = link.start_slot if _pairs else link.base_slot
            pair = _pairs[window] = relative.Pair(slot, fg, bg, hue_if_grey=self.lch[2])
        else:
            events = pair.read(fg, bg, link)
            if events:
                self._changed(pair)
                if "offset" in events:      # a color the link cannot give is set back
                    pair.pushed = None
        self._push_relative(view, pair)
        return pair

    def _push(self, view, pair, slot, rgb):
        """Set one of Krita's colors. What Krita returns is what the next reading is
        compared with: it can differ from rgb (rounding, the image's color space)."""
        color = ManagedColor.fromQColor(QColor.fromRgbF(*rgb), view.canvas())
        if slot == "fg":
            view.setForeGroundColor(color)
        else:
            view.setBackGroundColor(color)
        pair.seen[slot] = self._read(view)[0 if slot == "fg" else 1]

    def _push_relative(self, view, pair, edited=False):
        """Send the relative color if it moved. After an edit made here, always: a step
        too small to tell two readings apart still counts."""
        rgb = oklab.oklch_to_srgb(*shared_link().result(pair.base))
        key = (pair.relative_slot, rgb)
        if not edited and pair.pushed == key:
            return
        pair.pushed = key
        if edited or not relative.near(rgb, pair.seen[pair.relative_slot]):
            self._push(view, pair, pair.relative_slot, rgb)

    def _send_linked(self):
        """Send a pick made here while linked. False if not linked or no canvas."""
        pair = self._pair()
        if pair is None:
            return False
        link, view = shared_link(), self._view()
        if self.active == pair.base_slot:
            pair.base = self.lch
            self._push(view, pair, pair.base_slot, oklab.oklch_to_srgb(*self.lch))
        else:
            link.take(pair.base, (self.lch[0], self.want_c, self.lch[2]))
        self._push_relative(view, pair, edited=True)
        self._changed(pair)
        self._show(pair, picking=True)
        return True

    def _show(self, pair, picking=False):
        """Show the pair in the picker. While picking, keep the chroma asked for."""
        link = shared_link()
        colors = {pair.base_slot: pair.base, pair.relative_slot: link.result(pair.base)}
        lch = colors[self.active]
        other_rgb = oklab.oklch_to_srgb(*colors[relative.other(self.active)])
        if other_rgb != self.other_rgb:
            self.other_rgb = other_rgb
            self.swatch.update()
        self.sent_rgb = None
        if self.active == pair.relative_slot:
            self.want_c = link.asked(pair.base)[1]
        elif lch != self.lch and not picking:
            self.want_c = lch[1]
        if lch != self.lch:
            self.set_lch(*lch, send=False)
        self._refresh_rows()             # the base or the offset can change alone

    def _changed(self, pair):
        shared_link().base_slot = pair.base_slot
        self.swatch.update()
        self.save_timer.start(SAVE_MS)

    def _save_link(self):
        Krita.instance().writeSetting("colorz", "link", shared_link().dumps())

    def _toggle_link(self):
        link = shared_link()
        self._poll_krita(force=True)
        _pairs.clear()
        if link.on:
            link.on = False
        else:
            # The active color becomes the relative one, the other its base.
            base = oklab.srgb_to_oklch(*self.other_rgb, hue_if_grey=self.lch[2])
            link.start(base, self.lch, relative.other(self.active))
            self._poll_krita(force=True)
        self.sent_rgb = None
        self._refresh_rows()
        self.swatch.update()
        self.save_timer.start(SAVE_MS)

    def _edit_offset(self):
        editor = OffsetEditor(self, shared_link())
        editor.changed.connect(self._offset_edited)
        editor.move(self.swatch.mapToGlobal(self.swatch.rect().bottomLeft()))
        editor.show()

    def _offset_edited(self):
        pair = self._pair()
        if pair:
            self._push_relative(self._view(), pair, edited=True)
            self._show(pair)
        else:                            # the shared limits can change with the link off
            self._refresh_rows()
        self.swatch.update()
        self.save_timer.start(SAVE_MS)

    def _poll_krita(self, force=False):
        """Read Krita's colors; the active one drives the picker. False if no canvas."""
        if shared_link().on:            # also when hidden, or the relative color goes stale
            pair = self._pair()
            if pair:
                self._show(pair)
            else:
                self._refresh_rows()
            return pair is not None
        if not force and not self.isVisible():
            return False
        view = self._view()
        if view is None or view.canvas() is None:
            return False
        fg, bg = self._read(view)
        rgb, other = (fg, bg) if self.active == "fg" else (bg, fg)
        if other != self.other_rgb:
            self.other_rgb = other
            self.swatch.update()
        ref = self.sent_rgb or oklab.oklch_to_srgb(*self.lch)
        if not force and max(abs(a - b) for a, b in zip(rgb, ref)) <= 1.5 / 255:
            return True   # our own color, or the same one
        self.sent_rgb = None
        L, C, h = oklab.srgb_to_oklch(*rgb, hue_if_grey=self.lch[2])
        self.want_c = C
        self.set_lch(L, C, h, send=False)
        return True

    def canvasChanged(self, canvas):
        pass
