import json
import unittest

from colorz import color, keys, limits, oklab

MINIMUM, MAXIMUM = limits.ENDS
RED, GREEN, BLUE, PURPLE = 29.0, 142.0, 264.0, 317.0


def add_keys(chroma_keys, end, *pairs):
    chroma_keys.sets[end].extend(keys.Key(hue, part) for hue, part in pairs)


def example():
    chroma_keys = keys.Keys()
    add_keys(chroma_keys, MINIMUM, (BLUE, 0.3))
    add_keys(chroma_keys, MAXIMUM, (PURPLE, 0.2), (RED, 0.35), (BLUE, 1.0), (GREEN, 0.2))

    return chroma_keys


class KeysTest(unittest.TestCase):
    def setUp(self):
        self.keys = keys.Keys()

    def test_no_key_is_no_limit(self):
        past_srgb = color.Lch(0.6, 0.4, 100.0)

        self.assertFalse(self.keys)
        self.assertEqual(self.keys.parts(100.0), (0.0, 1.0))
        self.assertEqual(self.keys.limited_chroma(past_srgb), 0.4)

    def test_one_key_is_every_hue(self):
        self.keys.set_at(MAXIMUM, RED, 0.4)

        for hue in (0.0, RED, 200.0, 359.9):
            self.assertEqual(self.keys.part(MAXIMUM, hue), 0.4)

    def test_each_key_keeps_its_value(self):
        chroma_keys = example()
        for key in chroma_keys.sets[MAXIMUM]:
            self.assertAlmostEqual(chroma_keys.part(MAXIMUM, key.hue), key.part)

    def test_between_keys_stays_between_their_values(self):
        chroma_keys = example()
        first_key, *next_keys = ordered = sorted(chroma_keys.sets[MAXIMUM])
        cases = [(before, after, step / 20)
                 for before, after in zip(ordered, [*next_keys, first_key])
                 for step in range(21)]
        for before, after, progress in cases:
            hue = before.hue + (after.hue - before.hue) % 360.0 * progress
            part = chroma_keys.part(MAXIMUM, hue)
            self.assertGreaterEqual(part, min(before.part, after.part) - 1e-9)
            self.assertLessEqual(part, max(before.part, after.part) + 1e-9)

    def test_halfway(self):
        add_keys(self.keys, MAXIMUM, (350.0, 0.2), (30.0, 1.0))     # across 0

        self.assertAlmostEqual(self.keys.part(MAXIMUM, 10.0), 0.354, places=3)
        self.assertAlmostEqual(self.keys.part(MAXIMUM, 190.0), 0.354, places=3)

    def test_round_takes_a_key_at_zero(self):
        add_keys(self.keys, MAXIMUM, (0.0, 0.0), (180.0, 1.0))

        self.assertAlmostEqual(self.keys.part(MAXIMUM, 0.0), 0.0)
        self.assertGreater(self.keys.part(MAXIMUM, 90.0), 0.0)

    def test_max_wins_where_they_cross(self):
        chroma_keys = example()
        self.assertEqual(chroma_keys.parts(BLUE), (0.3, 1.0))
        for part in chroma_keys.parts(PURPLE):      # one min key: 30% everywhere
            self.assertAlmostEqual(part, 0.2)

    def test_limited_chroma(self):
        chroma_keys = example()
        held_chroma = oklab.max_chroma(0.6, RED)
        for chroma, limited in ((0.3, 0.35 * held_chroma), (0.0, 0.30 * held_chroma),
                                (0.32 * held_chroma, 0.32 * held_chroma)):
            self.assertAlmostEqual(
                chroma_keys.limited_chroma(color.Lch(0.6, chroma, RED)), limited)

    def test_set_at_moves_the_key_of_the_hue_or_adds_one(self):
        self.keys.set_at(MAXIMUM, 359.0, 0.5)
        self.keys.set_at(MAXIMUM, 1.0, 0.4)         # the same key, across 0
        self.assertEqual(self.keys.sets[MAXIMUM], [(359.0, 0.4)])
        self.keys.set_at(MAXIMUM, 20.0, 1.5)
        self.assertEqual(self.keys.sets[MAXIMUM], [(359.0, 0.4), (20.0, 1.0)])
        self.assertEqual(self.keys.sets[MINIMUM], [])

    def test_a_key_dragged_over_another(self):
        add_keys(self.keys, MAXIMUM, (10.0, 0.2), (50.0, 0.8))

        for hue in (30.0, 50.0, 70.0):
            self.keys.set_hue(MAXIMUM, 0, hue)
            self.assertTrue(0.2 <= self.keys.part(MAXIMUM, 50.0) <= 0.8)
        self.assertAlmostEqual(self.keys.part(MAXIMUM, 70.0), 0.2)

    def test_save_and_load(self):
        chroma_keys = example()

        saved = json.loads(json.dumps(chroma_keys.dump()))

        self.assertEqual(keys.Keys.load(saved).state(), chroma_keys.state())

    def test_keys_saved_with_a_curve_still_load(self):
        saved = {"min": [], "max": [[29.0, 0.4]], "curve": "2"}

        self.assertEqual(keys.Keys.load(saved).sets[MAXIMUM], [(29.0, 0.4)])

    def test_damaged_keys_are_none(self):
        for damaged in (None, {}, [], {"min": [[1]], "max": []}, {"min": []}):
            self.assertFalse(keys.Keys.load(damaged))


if __name__ == "__main__":
    unittest.main()
