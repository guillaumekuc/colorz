"""Plays the session on a plugin folder and prints what it showed, as JSON, a step per line.

python -m tests.panel.record [pykrita folder] > tests/panel/expected.json
"""
import importlib
import json
import os
import sys

from . import fake_krita

PLUGIN_FOLDER = os.path.join(os.path.dirname(__file__), "..", "..", "pykrita")


def record(plugin_folder):
    from PyQt5 import QtGui, QtWidgets

    qt_application = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    qt_application.setStyle("Fusion")
    qt_application.setFont(QtGui.QFont("Arial", 9))
    krita_application = fake_krita.install()
    sys.path.insert(0, os.path.abspath(plugin_folder))
    sys.modules.pop("colorz", None)     # the tests' stand-in, see tests/__init__.py
    importlib.import_module("colorz")
    session = importlib.import_module(".session", __package__)

    return session.play(krita_application, krita_application.factory.create)


def main():
    if not fake_krita.has_qt():
        sys.exit("PyQt5 not found: set KRITA_FOLDER to the Krita install.")

    *_program, plugin_folder = [PLUGIN_FOLDER, *sys.argv[1:]]
    steps = record(plugin_folder)
    print("[\n" + ",\n".join(json.dumps(step) for step in steps) + "\n]")


if __name__ == "__main__":
    main()
