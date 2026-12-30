import unittest

from colorz import color, link, oklab, pair

from . import samples

PICK = color.Rgb(0.2, 0.5, 0.8)
FOREGROUND, BACKGROUND = color.SLOTS


def readings(foreground, background):
    return {FOREGROUND: foreground, BACKGROUND: background}


class PairTest(unittest.TestCase):
    def setUp(self):
        self.link = link.Link()
        self.link.is_on = True
        self.link.offset = self.offset = color.Lch(-0.3, -0.02, 15.0)
        self.lit = samples.as_read(samples.LIT)
        self.shadow = samples.as_read(self.link.result(samples.LIT))
        self.pair = pair.Pair(FOREGROUND, readings(self.lit, self.shadow))

    def read(self, foreground, background):
        return self.pair.read(readings(foreground, background), self.link)

    def test_nothing_changed(self):
        self.assertEqual(self.read(self.lit, self.shadow), set())

    def test_swap_keeps_offset(self):
        for _repeat in range(10):
            self.assertEqual(self.read(self.shadow, self.lit), {pair.SWAPPED})
            self.assertEqual(self.pair.base_slot, BACKGROUND)
            self.assertEqual(self.read(self.lit, self.shadow), {pair.SWAPPED})
            self.assertEqual(self.pair.base_slot, FOREGROUND)
        self.assertEqual(self.link.offset, self.offset)

    def test_base_changed(self):
        self.assertEqual(self.read(PICK, self.shadow), {pair.BASE_CHANGED})
        self.assertEqual(self.link.offset, self.offset)
        self.assertAlmostEqual(self.pair.base.lightness, oklab.srgb_to_oklch(PICK).lightness)

    def test_a_new_reading_replaces_the_base_as_asked_for(self):
        wanted = self.pair.base._replace(chroma=0.3)
        self.pair.set_base(self.pair.base, wanted)
        self.read(self.shadow, self.lit)
        self.assertEqual(self.pair.wanted_base, wanted)     # a swap keeps it

        self.read(self.shadow, PICK)

        self.assertEqual(self.pair.wanted_base, self.pair.base)

    def test_relative_changed(self):
        base = self.pair.base

        self.assertEqual(self.read(self.lit, PICK), {pair.OFFSET_CHANGED})
        self.assertEqual(self.pair.base, base)
        for value, expected in zip(samples.as_read(self.link.result(base)), PICK):
            self.assertAlmostEqual(value, expected, delta=1 / 255)

    def test_sampling_the_relative_color_as_base_is_no_swap(self):
        self.assertEqual(self.read(self.shadow, self.shadow), {pair.BASE_CHANGED})
        self.assertEqual(self.pair.base_slot, FOREGROUND)

    def test_pick_then_swap_between_two_readings(self):
        self.assertEqual(self.read(self.shadow, PICK), {pair.SWAPPED, pair.BASE_CHANGED})
        self.assertEqual(self.pair.base_slot, BACKGROUND)
        self.assertEqual(self.link.offset, self.offset)

    def test_swap_then_pick_between_two_readings(self):
        self.assertEqual(self.read(PICK, self.lit), {pair.SWAPPED, pair.OFFSET_CHANGED})
        self.assertEqual(self.pair.base_slot, BACKGROUND)

    def test_default_colors(self):
        self.assertEqual(self.read(color.BLACK, color.WHITE), {pair.RESET})
        self.assertEqual(self.pair.base_slot, FOREGROUND)
        self.assertEqual(self.link.offset, (1.0, 0.0, 0.0))

    def test_default_colors_after_a_swap(self):
        self.read(self.shadow, self.lit)

        self.test_default_colors()

    def test_default_colors_while_scaled(self):
        self.link.scaled = link.SCALABLE

        self.read(color.BLACK, color.WHITE)

        self.assertEqual(self.link.scaled, {color.CHROMA})
        self.assertEqual(self.link.offset, (1.0, 1.0, 0.0))
        self.assertAlmostEqual(self.link.result(self.pair.base).lightness, 1.0)

    def test_swap_of_the_default_colors(self):
        self.read(color.BLACK, color.WHITE)

        self.assertEqual(self.read(color.WHITE, color.BLACK), {pair.SWAPPED})
        self.assertEqual(self.read(color.BLACK, color.WHITE), {pair.SWAPPED})

    def test_grey_base_keeps_hue(self):
        hue = self.pair.base.hue

        self.read(color.Rgb(0.5, 0.5, 0.5), self.shadow)

        self.assertEqual(self.pair.base.hue, hue)


if __name__ == "__main__":
    unittest.main()
