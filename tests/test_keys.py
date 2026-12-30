"""Run outside Krita: python -m unittest discover -s tests"""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "pykrita", "colorz"))
import keys  # noqa: E402
import oklab  # noqa: E402
from keys import MAX, MIN, Keys  # noqa: E402

RED, GREEN, BLUE, PURPLE = 29.0, 142.0, 264.0, 317.0


def example():
    k = Keys()
    k.sets = ([(BLUE, 0.3)], [(PURPLE, 0.2), (RED, 0.35), (BLUE, 1.0), (GREEN, 0.2)])
    return k


class KeysTest(unittest.TestCase):
    def test_no_key_is_no_limit(self):
        k = Keys()
        self.assertFalse(k)
        self.assertEqual(k.parts(100.0), (0.0, 1.0))
        self.assertEqual(k.limited(0.6, 0.4, 100.0), 0.4)       # left out of sRGB

    def test_one_key_is_every_hue(self):
        k = Keys()
        k.set_at(MAX, RED, 0.4)
        for h in (0.0, RED, 200.0, 359.9):
            self.assertEqual(k.part(MAX, h), 0.4)

    def test_each_key_keeps_its_value_in_every_curve(self):
        k = example()
        for k.curve in keys.CURVES:
            for h, part in k.sets[MAX]:
                self.assertAlmostEqual(k.part(MAX, h), part)

    def test_between_keys_stays_between_their_values(self):
        k = example()
        for k.curve in keys.CURVES:
            order = sorted(k.sets[MAX])
            for (h0, v0), (h1, v1) in zip(order, order[1:] + order[:1]):
                for i in range(21):
                    part = k.part(MAX, h0 + (h1 - h0) % 360.0 * i / 20)
                    self.assertGreaterEqual(part, min(v0, v1) - 1e-9)
                    self.assertLessEqual(part, max(v0, v1) + 1e-9)

    def test_halfway(self):
        k = Keys()
        k.sets[MAX].extend([(350.0, 0.2), (30.0, 1.0)])         # across 0
        for k.curve, part in (("1", 0.6), ("2", 0.4), ("3", 0.3), (keys.ROUND, 0.354)):
            self.assertAlmostEqual(k.part(MAX, 10.0), part, places=3)
            self.assertAlmostEqual(k.part(MAX, 190.0), part, places=3)

    def test_round_takes_a_key_at_zero(self):
        k = Keys()
        k.sets[MAX].extend([(0.0, 0.0), (180.0, 1.0)])
        self.assertAlmostEqual(k.part(MAX, 0.0), 0.0)
        self.assertGreater(k.part(MAX, 90.0), 0.0)

    def test_max_wins_where_they_cross(self):
        k = example()
        self.assertEqual(k.parts(BLUE), (0.3, 1.0))
        low, high = k.parts(PURPLE)                 # one min key: 30% everywhere
        self.assertAlmostEqual(low, 0.2)
        self.assertAlmostEqual(high, 0.2)

    def test_limited(self):
        k = example()
        holds = oklab.max_chroma(0.6, RED)
        self.assertAlmostEqual(k.limited(0.6, 0.3, RED), 0.35 * holds)
        self.assertAlmostEqual(k.limited(0.6, 0.0, RED), 0.30 * holds)
        self.assertAlmostEqual(k.limited(0.6, 0.32 * holds, RED), 0.32 * holds)

    def test_set_at_moves_the_key_of_the_hue_or_adds_one(self):
        k = Keys()
        k.set_at(MAX, 359.0, 0.5)
        k.set_at(MAX, 1.0, 0.4)                     # the same key, across 0
        self.assertEqual(k.sets[MAX], [(359.0, 0.4)])
        k.set_at(MAX, 20.0, 1.5)
        self.assertEqual(k.sets[MAX], [(359.0, 0.4), (20.0, 1.0)])
        self.assertEqual(k.sets[MIN], [])

    def test_a_key_dragged_over_another(self):
        k = Keys()
        k.sets[MAX].extend([(10.0, 0.2), (50.0, 0.8)])
        for h in (30.0, 50.0, 70.0):
            k.set_hue(MAX, 0, h)
            self.assertTrue(0.2 <= k.part(MAX, 50.0) <= 0.8)
        self.assertAlmostEqual(k.part(MAX, 70.0), 0.2)

    def test_save_and_load(self):
        k = example()
        k.curve = "2"
        self.assertEqual(Keys.load(json.loads(json.dumps(k.dump()))).state(), k.state())
        for bad in (None, {}, [], {"min": [[1]], "max": [], "curve": "round"},
                    {"min": [], "max": [[0, 1]], "curve": "9"}):
            self.assertFalse(Keys.load(bad))


if __name__ == "__main__":
    unittest.main()
