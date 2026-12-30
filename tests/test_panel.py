"""The docker behaves as recorded: same colors, pixels, texts, menus and saved settings.

After a wanted change: python -m tests.panel.record > tests/panel/expected.json
"""
import json
import os
import unittest

from .panel import fake_krita, record

EXPECTED_FILE = os.path.join(os.path.dirname(__file__), "panel", "expected.json")


@unittest.skipUnless(fake_krita.has_qt(), "no PyQt5: set KRITA_FOLDER to the Krita install")
class PanelTest(unittest.TestCase):
    def test_session_shows_what_was_recorded(self):
        with open(EXPECTED_FILE, encoding="utf-8") as expected_file:
            expected_steps = json.load(expected_file)

        steps = json.loads(json.dumps(record.record(record.PLUGIN_FOLDER)))

        for step, expected in zip(steps, expected_steps):
            with self.subTest(step=expected["step"]):
                self.assertEqual(step, expected)
        self.assertEqual(len(steps), len(expected_steps))


if __name__ == "__main__":
    unittest.main()
