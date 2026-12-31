"""The number fields, typed in as on a keyboard."""
import unittest

from colorz import color

from .panel import fake_krita

LIGHTNESS, CHROMA, HUE = color.CHANNELS


@unittest.skipUnless(fake_krita.has_qt(), "no PyQt5: set KRITA_FOLDER to the Krita install")
class FieldCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PyQt5 import QtWidgets

        cls.application = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def field(self, channel, value=0.0, mode=None):
        from colorz import fields

        field = fields.ValueField(channel)
        field.show_value(value, mode)
        self.edits = []
        field.edited.connect(self.edits.append)

        return field

    @staticmethod
    def press(field, key, text=""):
        from PyQt5 import QtCore, QtGui, QtWidgets

        for kind in (QtCore.QEvent.KeyPress, QtCore.QEvent.KeyRelease):
            QtWidgets.QApplication.sendEvent(
                field, QtGui.QKeyEvent(kind, key, QtCore.Qt.NoModifier, text))

    def type_text(self, field, text):
        """As a person does: over what the field holds, then Enter."""
        from PyQt5 import QtCore

        field.selectAll()
        for character in text:
            self.press(field, 0, character)
        self.press(field, QtCore.Qt.Key_Return, "\r")


class StepTest(FieldCase):
    def test_a_step_fits_the_unit(self):
        from colorz import fields

        for channel, mode, start, stepped in (
                (LIGHTNESS, None, 0.5, 0.51), (CHROMA, None, 0.1, 0.105), (HUE, None, 50.0, 51.0),
                (CHROMA, fields.ADD, -0.1, -0.095), (LIGHTNESS, fields.SCALE, 1.0, 1.05),
                (CHROMA, fields.SCALE, 1.0, 1.05)):
            with self.subTest(channel=channel, mode=mode):
                self.field(channel, start, mode).stepUp()

                (edit,) = self.edits
                self.assertAlmostEqual(edit, stepped)


if __name__ == "__main__":
    unittest.main()
