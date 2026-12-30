"""Krita's Python API as far as Colorz uses it, on Krita's own PyQt5 without Krita."""
import os
import sys
import types

KRITA_FOLDER = os.environ.get("KRITA_FOLDER", r"C:\Program Files\Krita (x64)")


def has_qt():
    """Make PyQt5 importable, from the Krita install if Python has none."""
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    binaries = os.path.join(KRITA_FOLDER, "bin")
    if os.path.isdir(binaries) and hasattr(os, "add_dll_directory"):
        os.environ["QT_PLUGIN_PATH"] = binaries
        os.add_dll_directory(binaries)
        sys.path.append(os.path.join(KRITA_FOLDER, "lib", "site-packages"))
    try:
        import PyQt5.QtWidgets  # noqa: F401
    except ImportError:
        return False

    return True


class ManagedColor:
    """Rounded to 8 bits, as Krita gives a color back."""

    def __init__(self, color):
        self.color = color

    @classmethod
    def fromQColor(cls, color, _canvas):
        from PyQt5 import QtGui

        return cls(QtGui.QColor(color.red(), color.green(), color.blue()))

    def colorForCanvas(self, _canvas):
        return self.color


class View:
    def __init__(self):
        from PyQt5 import QtGui

        self.has_canvas = True
        self.sent = []
        self.foreground = ManagedColor(QtGui.QColor(0, 0, 0))
        self.background = ManagedColor(QtGui.QColor(255, 255, 255))

    def canvas(self):
        return self if self.has_canvas else None

    def foregroundColor(self):
        return self.foreground

    def backgroundColor(self):
        return self.background

    def setForeGroundColor(self, color):
        self.sent.append("fg " + color.color.name())
        self.foreground = color

    def setBackGroundColor(self, color):
        self.sent.append("bg " + color.color.name())
        self.background = color


class Window:
    def __init__(self):
        self.view = View()

    def activeView(self):
        return self.view

    def qwindow(self):
        return self


class Application:
    def __init__(self):
        self.window = Window()
        self.settings = {}
        self.factory = None

    def activeWindow(self):
        return self.window

    def readSetting(self, group, name, default):
        return self.settings.get((group, name), default)

    def writeSetting(self, group, name, value):
        self.settings[group, name] = value

    def addDockWidgetFactory(self, factory):
        self.factory = factory


class DockWidgetFactoryBase:
    DockRight = 1


class DockWidgetFactory(DockWidgetFactoryBase):
    def __init__(self, identifier, _position, create):
        self.identifier = identifier
        self.create = create


def install():
    """Put the fake in place of the krita module. Returns its application."""
    from PyQt5 import QtWidgets

    application = Application()
    module = types.ModuleType("krita")
    module.DockWidget = type("DockWidget", (QtWidgets.QDockWidget,), {})
    module.DockWidgetFactory = DockWidgetFactory
    module.DockWidgetFactoryBase = DockWidgetFactoryBase
    module.ManagedColor = ManagedColor
    module.Krita = type("Krita", (), {"instance": staticmethod(lambda: application)})
    sys.modules["krita"] = module

    return application
