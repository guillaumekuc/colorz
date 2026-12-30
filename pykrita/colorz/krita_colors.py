"""Krita's foreground and background colors as sRGB (Krita converts them to the image's
color space)."""
import krita
from PyQt5 import QtGui

from . import color


class KritaColors:
    """Adapter (GoF) from Krita's windows, views and managed colors to a color per slot."""

    @staticmethod
    def window():
        """The active window, None without one."""
        window = krita.Krita.instance().activeWindow()

        return window.qwindow() if window else None

    @staticmethod
    def _view():
        """The active view if it has a canvas, else None."""
        window = krita.Krita.instance().activeWindow()
        view = window.activeView() if window else None

        return view if view is not None and view.canvas() is not None else None

    def read(self):
        """The color of each slot, None without a canvas."""
        view = self._view()
        if view is None:
            return None

        managed = {color.FOREGROUND: view.foregroundColor(),
                   color.BACKGROUND: view.backgroundColor()}
        shown = {slot: managed_color.colorForCanvas(view.canvas())
                 for slot, managed_color in managed.items()}

        return {slot: color.Rgb(qt_color.redF(), qt_color.greenF(), qt_color.blueF())
                for slot, qt_color in shown.items()}

    def write(self, slot, rgb):
        """Returns whether there was a canvas to set the color on."""
        view = self._view()
        if view is None:
            return False

        managed = krita.ManagedColor.fromQColor(QtGui.QColor.fromRgbF(*rgb), view.canvas())
        if slot == color.FOREGROUND:
            view.setForeGroundColor(managed)
        else:
            view.setBackGroundColor(managed)

        return True
