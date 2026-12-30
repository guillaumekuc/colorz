"""The triangle is darkened exactly where the lightness range or the chroma keys rule out."""
import itertools
import types
import unittest

from colorz import color, keys, limits

from .panel import fake_krita

SIZE = 265
HUES = [step * 3 + 0.1 for step in range(120)]
SPOT_STEP = 9
EDGE = 0.04             # nearer to a limit or to the triangle's edge, a pixel is a mix
LIGHTNESS_RANGES = (limits.Limits(0.18, 0.92), limits.Limits(0.3, 0.4), limits.Limits(0.0, 1.0))
WHITE, SHADED = 255, 105


def example_keys():
    chroma_keys = keys.Keys()
    chroma_keys.set_at(limits.MINIMUM, 260.0, 0.3)
    for hue, part in ((20.0, 0.4), (100.0, 0.5), (200.0, 0.3), (300.0, 0.6)):
        chroma_keys.set_at(limits.MAXIMUM, hue, part)

    return chroma_keys


def is_clear_of(value, allowed):
    return all(abs(value - allowed.end(end)) > EDGE for end in limits.ENDS)


@unittest.skipUnless(fake_krita.has_qt(), "no PyQt5: set KRITA_FOLDER to the Krita install")
class TriangleMaskTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PyQt5 import QtWidgets

        cls.application = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def test_both_masks_show_at_every_hue(self):
        for allowed, hue in itertools.product(LIGHTNESS_RANGES, HUES):
            with self.subTest(allowed=allowed, hue=hue):
                self.assertEqual(self._wrong_spots(self._wheel(allowed), allowed, hue), [])

    @staticmethod
    def _wheel(allowed):
        from colorz import hue_wheel, link

        pair_link = link.Link()
        pair_link.keys = example_keys()
        pair_link.limits[color.LIGHTNESS] = allowed

        return hue_wheel.HueWheel(types.SimpleNamespace(link=pair_link))

    def _wrong_spots(self, wheel, allowed, hue):
        from colorz import wheel_geometry

        geometry = wheel_geometry.WheelGeometry(SIZE, SIZE, wheel_geometry.Gamut(hue))
        image = self._shaded(wheel, geometry)
        parts = wheel.keys.parts(hue)
        wrong_spots = []
        for across, down in self._spots(geometry):
            lch = geometry.color_at(across + 0.5, down + 0.5)
            part = lch.chroma / geometry.gamut.max_chroma(lch.lightness)
            if not (is_clear_of(lch.lightness, allowed) and is_clear_of(part, parts)):
                continue

            is_allowed = (allowed.clamped(lch.lightness) == lch.lightness
                          and parts.clamped(part) == part)
            if image.pixelColor(across, down).red() != (WHITE if is_allowed else SHADED):
                wrong_spots.append((across, down))

        return wrong_spots

    @staticmethod
    def _shaded(wheel, geometry):
        from PyQt5 import QtCore, QtGui

        image = QtGui.QImage(SIZE, SIZE, QtGui.QImage.Format_RGB32)
        image.fill(QtCore.Qt.white)
        painter = QtGui.QPainter(image)
        painter.setRenderHint(QtGui.QPainter.Antialiasing)
        wheel._shade_ruled_out(painter, geometry)
        painter.end()

        return image

    @staticmethod
    def _spots(geometry):
        bounds = geometry.bounds().toRect()
        for across, down in itertools.product(
                range(bounds.left(), bounds.right(), SPOT_STEP),
                range(bounds.top(), bounds.bottom(), SPOT_STEP)):
            white, tip = geometry.shares_at(across + 0.5, down + 0.5)
            if min(white, tip, 1 - white - tip) > EDGE:
                yield across, down


if __name__ == "__main__":
    unittest.main()
