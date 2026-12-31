"""The number fields, typed in as on a keyboard."""
import itertools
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


class TypingTest(FieldCase):
    def test_dot_and_comma_in_any_language(self):
        from PyQt5 import QtCore

        languages = QtCore.QLocale.French, QtCore.QLocale.English, QtCore.QLocale.German
        for language, text in itertools.product(languages, ("0.05", "0,05")):
            with self.subTest(language=language, text=text):
                field = self.field(CHROMA, 0.2)
                field.setLocale(QtCore.QLocale(language))
                self.type_text(field, text)

                self.assertEqual(self.edits, [0.05])

    def test_hue_past_an_end_is_not_cut(self):
        for text, typed in (("-10", -10.0), ("370", 370.0)):
            with self.subTest(text=text):
                self.type_text(self.field(HUE, 50.0), text)

                self.assertEqual(self.edits, [typed])


class KeyboardTest(FieldCase):
    def setUp(self):
        from PyQt5 import QtWidgets

        self.window = QtWidgets.QWidget()
        self.typed_in = self.field(LIGHTNESS, 0.5)
        self.typed_in.setParent(self.window)
        self.window.show()
        QtWidgets.QApplication.setActiveWindow(self.window)
        self.typed_in.setFocus()

    def test_enter_gives_the_keyboard_back(self):
        self.assertTrue(self.typed_in.hasFocus())

        self.type_text(self.typed_in, "40")

        self.assertEqual(self.edits, [0.4])
        self.assertFalse(self.typed_in.hasFocus())

    def test_the_mouse_wheel_does_not_take_it(self):
        from PyQt5 import QtCore

        self.assertFalse(self.typed_in.focusPolicy() & ~QtCore.Qt.StrongFocus)


if __name__ == "__main__":
    unittest.main()
