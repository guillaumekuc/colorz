"""Run all, without Krita: python -m unittest discover -s tests -t ."""
import os
import sys
import types

PLUGIN_FOLDER = os.path.join(os.path.dirname(__file__), "..", "pykrita", "colorz")


def add_logic_package():
    """colorz without its __init__, which needs Krita: enough for the modules that do not."""
    package = types.ModuleType("colorz")
    package.__path__ = [PLUGIN_FOLDER]
    sys.modules["colorz"] = package


add_logic_package()
