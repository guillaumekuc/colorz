"""The code keeps the coding QC rules, and the check still sees what breaks them."""
import os
import unittest

from style import check

REPOSITORY = os.path.join(os.path.dirname(__file__), "..")
BROKEN_CODE = {
    "descriptive-names": "def show(ctx):\n    pass\n",
    "boolean-prefix": "class Link:\n    enabled = True\n",
    "whole-imports": "from math import pi\n",
    "named-fields": "HUE = COLOR[2]\n",
    "no-globals": "link = None\n",
    "explicit-blocks": "if DEBUG: print()\n",
    "guard-clauses": "def find():\n    if DEBUG:\n        return 1\n    else:\n        print()\n",
    "function-blocks": "def find():\n    value = 1\n    return value\n",
    "tiny-functions": "def show():\n" + "    print()\n" * 60,
    "granular-files": "print()\n" * 1001,
}


class StyleTest(unittest.TestCase):
    def test_code_keeps_every_rule(self):
        self.assertEqual(check.check_folders(check.default_folders(REPOSITORY)), [])

    def test_each_rule_sees_what_breaks_it(self):
        for rule, code in BROKEN_CODE.items():
            with self.subTest(rule=rule):
                found_rules = {found.rule for found in check.Checker("code", code).check()}
                self.assertEqual(found_rules, {rule})


if __name__ == "__main__":
    unittest.main()
