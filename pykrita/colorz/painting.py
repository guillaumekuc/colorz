"""Colors of the hue circle, and the marks drawn on the wheel, sliders and swatch."""
import functools
import math

from PyQt5 import QtCore, QtGui

from . import oklab

HUE_AT_LEFT = 29.2      # OKLCH hue of sRGB red: placed at 9 o'clock, as in Krita's selector
HUE_STEP = 5            # degrees between color stops

DARK = QtGui.QColor(0, 0, 0, 200)
LIGHT = QtGui.QColor(255, 255, 255, 230)
LIGHT_DOT = QtGui.QColor(255, 255, 255, 240)
LIMIT_LINE = QtGui.QColor(255, 255, 255, 150)


def packed(rgb):
    """As QImage.setPixel takes it."""
    red, green, blue = rgb

    return (0xFF000000 | (round(red * 255) << 16) | (round(green * 255) << 8)
            | round(blue * 255))


def hue_angle(hue):
    """Degrees from 3 o'clock, counterclockwise as Qt counts: hues run clockwise."""
    return 180 + HUE_AT_LEFT - hue


def hue_at_angle(angle):
    return (180 + HUE_AT_LEFT - angle) % 360


def hue_direction(hue):
    angle = math.radians(hue_angle(hue))

    return QtCore.QPointF(math.cos(angle), -math.sin(angle))


@functools.lru_cache(maxsize=None)
def hue_stops():
    """(hue, sRGB) of each hue's cusp."""
    hues = [step * HUE_STEP % 360 for step in range(360 // HUE_STEP + 1)]

    return [(hue, oklab.oklch_to_srgb(oklab.cusp(hue))) for hue in hues]


@functools.lru_cache(maxsize=None)
def hue_seam_color():
    """The color at 3 o'clock, where a conical gradient wraps."""
    return QtGui.QColor.fromRgbF(*oklab.oklch_to_srgb(oklab.cusp((180 + HUE_AT_LEFT) % 360)))


@functools.lru_cache(maxsize=None)
def hue_strip():
    """One pixel per hue stop."""
    return pixel_row([rgb for _hue, rgb in hue_stops()])


def pixel_row(colors):
    image = QtGui.QImage(len(colors), 1, QtGui.QImage.Format_RGB32)
    for column, rgb in enumerate(colors):
        image.setPixel(column, 0, packed(rgb))

    return image


def hue_ring_gradient(center):
    gradient = QtGui.QConicalGradient(center, 0)
    for hue, rgb in hue_stops():
        gradient.setColorAt(hue_angle(hue) % 360 / 360, QtGui.QColor.fromRgbF(*rgb))
    for seam in (0.0, 1.0):
        gradient.setColorAt(seam, hue_seam_color())

    return gradient


def smooth_painter(widget):
    painter = QtGui.QPainter(widget)
    painter.setRenderHint(QtGui.QPainter.Antialiasing)
    painter.setRenderHint(QtGui.QPainter.SmoothPixmapTransform)

    return painter


def draw_marker_ring(painter, center, radius):
    """Dark outside, light inside: reads on any color."""
    painter.setBrush(QtCore.Qt.NoBrush)
    painter.setPen(QtGui.QPen(DARK, 2))
    painter.drawEllipse(center, radius + 1, radius + 1)
    painter.setPen(QtGui.QPen(LIGHT, 1.5))
    painter.drawEllipse(center, radius - 0.5, radius - 0.5)


def draw_marker_line(painter, start, stop):
    for pen_color, width in ((DARK, 4), (LIGHT, 1.5)):
        painter.setPen(QtGui.QPen(pen_color, width, QtCore.Qt.SolidLine, QtCore.Qt.FlatCap))
        painter.drawLine(start, stop)


def draw_marker_arrows(painter, across, height):
    """Reference position: an arrow at each edge pointing at it, another shape than
    the full line of the movable marker."""
    painter.setPen(QtCore.Qt.NoPen)
    for half_width, depth, fill in ((5.0, 6.5, QtGui.QColor(0, 0, 0, 220)),
                                    (3.4, 4.4, LIGHT_DOT)):
        painter.setBrush(fill)
        for edge, direction in ((0, 1), (height, -1)):
            painter.drawPolygon(QtGui.QPolygonF([
                QtCore.QPointF(across - half_width, edge),
                QtCore.QPointF(across + half_width, edge),
                QtCore.QPointF(across, edge + direction * depth)]))
