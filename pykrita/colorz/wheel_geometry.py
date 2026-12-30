"""Where colors sit on the wheel: the ring of hues and the triangle of one hue.

The triangle points right, as in Photoshop's wheel: the hue's cusp at the right tip, white
top-left, black bottom-left. Lightness is linear across it, so lines of equal lightness are
straight; chroma runs from the grey edge to the two outer edges, the sRGB gamut edge. So it is
stretched per row, and every in-gamut color of the hue is in the triangle.
"""
import math
import typing

from PyQt5 import QtCore

from . import color, oklab, painting

SAMPLES = 128           # lightness samples of the gamut edge for one hue
DOT_ROOM = 10           # on both sides of the ring, for the dots of the chroma keys
NEARLY_NOTHING = 1e-9


class Gamut:
    """The gamut edge of one hue: quick to read, for painting."""

    def __init__(self, hue):
        self.hue = hue
        self.edge = [oklab.max_chroma(sample / SAMPLES, hue) for sample in range(SAMPLES + 1)]
        self.cusp_lightness = oklab.cusp(hue).lightness

    def max_chroma(self, lightness):
        place = min(1.0, max(0.0, lightness)) * SAMPLES
        sample = min(SAMPLES - 1, int(place))
        before, after = self.edge[sample], self.edge[sample + 1]

        return before + (after - before) * (place - sample)


class Row(typing.NamedTuple):
    """The line of one lightness across the triangle."""
    grey_end: QtCore.QPointF
    gamut_end: QtCore.QPointF


class WheelGeometry:
    def __init__(self, width, height, gamut):
        middle_left, middle_top = width / 2, height / 2
        self.gamut = gamut
        self.center = QtCore.QPointF(middle_left, middle_top)
        self.outer_radius = min(middle_left, middle_top) - 2 - DOT_ROOM
        self.inner_radius = self.outer_radius - max(10.0, self.outer_radius * 0.14)
        radius = self.inner_radius - DOT_ROOM
        half_height = radius * math.cos(math.pi / 6)
        self.black = QtCore.QPointF(middle_left - radius / 2, middle_top + half_height)
        self.white = QtCore.QPointF(middle_left - radius / 2, middle_top - half_height)
        self.tip = QtCore.QPointF(middle_left + radius, middle_top)
        self.shares_at = self._barycentric()

    def bounds(self):
        return QtCore.QRectF(self.white, QtCore.QPointF(self.tip.x(), self.black.y()))

    def row(self, lightness):
        cusp_lightness = self.gamut.cusp_lightness
        grey_end = self.black + (self.white - self.black) * lightness
        if lightness >= cusp_lightness:
            rest = 1 - cusp_lightness
            share = (lightness - cusp_lightness) / rest if rest > 0 else 0.0
            gamut_end = self.tip + (self.white - self.tip) * share
        else:
            gamut_end = self.black + (self.tip - self.black) * (lightness / cusp_lightness)

        return Row(grey_end, gamut_end)

    def band(self, low, high):
        """The outline of the triangle's part between two lightnesses."""
        first, last = self.row(low), self.row(high)
        corner = [self.tip] if low < self.gamut.cusp_lightness < high else []

        return [first.grey_end, first.gamut_end, *corner, last.gamut_end, last.grey_end]

    def point_of(self, lch):
        edge_chroma = self.gamut.max_chroma(lch.lightness)
        share = min(1.0, lch.chroma / edge_chroma) if edge_chroma > 1e-6 else 0.0
        row = self.row(lch.lightness)

        return row.grey_end + (row.gamut_end - row.grey_end) * share

    def chroma_along(self, point, lightness):
        """Chroma of the point of the lightness' row nearest to the given one."""
        row = self.row(lightness)
        along, toward = row.gamut_end - row.grey_end, point - row.grey_end
        length_squared = along.x() ** 2 + along.y() ** 2
        share = 0.0
        if length_squared > NEARLY_NOTHING:
            share = (toward.x() * along.x() + toward.y() * along.y()) / length_squared

        return min(1.0, max(0.0, share)) * self.gamut.max_chroma(lightness)

    def color_at(self, across, down):
        """The color of a point; one outside is clamped onto the triangle."""
        cusp_lightness = self.gamut.cusp_lightness
        white_share, tip_share = self.shares_at(across, down)
        lightness = white_share + tip_share * cusp_lightness
        rest = 1 - lightness
        chroma_share = 0.0
        if lightness >= cusp_lightness and rest > NEARLY_NOTHING:
            chroma_share = tip_share * (1 - cusp_lightness) / rest
        elif NEARLY_NOTHING < lightness < cusp_lightness:
            chroma_share = tip_share * cusp_lightness / lightness
        lightness = min(1.0, max(0.0, lightness))
        chroma = min(1.0, max(0.0, chroma_share)) * self.gamut.max_chroma(lightness)

        return color.Lch(lightness, chroma, self.gamut.hue)

    def _barycentric(self):
        """The function that tells how much of white and of the tip a point is made of. Its
        constants are worked out once: it runs for each pixel of the triangle."""
        tip_across, tip_down = self.tip.x(), self.tip.y()
        white_down, white_across = self.white.y() - tip_down, tip_across - self.white.x()
        black_down, black_across = tip_down - self.black.y(), self.black.x() - tip_across
        area = white_down * black_across + white_across * (self.black.y() - tip_down)

        def shares_at(across, down):
            across -= tip_across
            down -= tip_down
            black = max(0.0, (white_down * across + white_across * down) / area)
            white = max(0.0, (black_down * across + black_across * down) / area)
            tip = max(0.0, 1 - black - white)
            total = black + white + tip

            return white / total, tip / total

        return shares_at

    def hue_at(self, point):
        angle = math.degrees(math.atan2(self.center.y() - point.y(),
                                        point.x() - self.center.x()))

        return painting.hue_at_angle(angle)

    def distance(self, point):
        """From the center."""
        return math.hypot(point.x() - self.center.x(), point.y() - self.center.y())
