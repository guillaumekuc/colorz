import unittest

from colorz import color, oklab


class OklabTest(unittest.TestCase):
    def test_white_and_black(self):
        white, black = oklab.srgb_to_oklch(color.WHITE), oklab.srgb_to_oklch(color.BLACK)

        self.assertAlmostEqual(white.lightness, 1.0, places=3)
        self.assertLess(white.chroma, 1e-3)
        self.assertAlmostEqual(black.lightness, 0.0, places=6)

    def test_red_is_as_in_ottossons_post(self):
        red = oklab.srgb_to_oklch(color.Rgb(1, 0, 0))   # OKLab (0.6280, 0.2249, 0.1258)

        self.assertAlmostEqual(red.lightness, 0.6280, places=3)
        self.assertAlmostEqual(red.chroma, 0.2577, places=3)
        self.assertAlmostEqual(red.hue, 29.23, places=1)

    def test_round_trip(self):
        for rgb in [(0.2, 0.5, 0.8), (0.9, 0.1, 0.4), (0.5, 0.5, 0.5), (0.05, 0.9, 0.3)]:
            back = oklab.oklch_to_srgb(oklab.srgb_to_oklch(rgb))
            for expected, value in zip(rgb, back):
                self.assertAlmostEqual(expected, value, places=4)

    def test_max_chroma_is_gamut_edge(self):
        for lightness, hue in [(0.5, 30), (0.7, 140), (0.45, 265), (0.9, 100)]:
            edge = color.Lch(lightness, oklab.max_chroma(lightness, hue), hue)
            past = edge._replace(chroma=edge.chroma + 0.01)
            self.assertTrue(oklab.is_in_gamut(oklab.oklch_to_linear(edge)))
            self.assertFalse(oklab.is_in_gamut(oklab.oklch_to_linear(past)))

    def test_cusp_of_red_is_red(self):
        red = oklab.cusp(29.2338)

        self.assertAlmostEqual(red.lightness, 0.628, places=2)
        self.assertAlmostEqual(red.chroma, 0.2577, places=2)

    def test_cusp_is_dark_for_blue_and_light_for_yellow(self):
        self.assertLess(oklab.cusp(264.05).lightness, 0.5)
        self.assertGreater(oklab.cusp(109.77).lightness, 0.9)

    def test_nearest_lightness_is_where_the_chroma_still_fits(self):
        for hue in (30, 110, 200, 265):
            cusp = oklab.cusp(hue)
            muted = cusp._replace(chroma=cusp.chroma * 0.6)
            self.assertEqual(oklab.nearest_lightness(muted, cusp.lightness), cusp.lightness)
            for asked, step_out in ((0.0, -0.01), (1.0, 0.01)):
                nearest = oklab.nearest_lightness(muted._replace(lightness=asked),
                                                  cusp.lightness)
                self.assertGreaterEqual(oklab.max_chroma(nearest, hue), muted.chroma)
                self.assertLess(oklab.max_chroma(nearest + step_out, hue), muted.chroma)

    def test_nearest_lightness_of_a_grey_and_of_too_much_chroma(self):
        for hue in (30, 110, 200, 265):
            cusp = oklab.cusp(hue)
            grey, too_strong = color.Lch(1.0, 0.0, hue), color.Lch(1.0, cusp.chroma + 0.05, hue)
            self.assertEqual(oklab.nearest_lightness(grey, cusp.lightness), 1.0)
            self.assertAlmostEqual(oklab.nearest_lightness(too_strong, cusp.lightness),
                                   cusp.lightness, places=3)

    def test_grey_keeps_hue(self):
        grey = oklab.srgb_to_oklch(color.Rgb(0.5, 0.5, 0.5), hue_if_grey=123.0)

        self.assertEqual(grey.hue, 123.0)

    def test_parse(self):
        lch = oklab.parse("oklch(62.8% 0.258 29.2)")
        for value, expected in zip(lch, (0.628, 0.258, 29.2)):
            self.assertAlmostEqual(value, expected)
        self.assertAlmostEqual(oklab.parse("#ff0000").hue, 29.23, places=1)
        self.assertEqual(oklab.parse("#f00"), oklab.parse("ff0000"))
        for damaged in ("nonsense", "", "oklch(1 2)", "oklch(a b c)", "#12345g"):
            self.assertIsNone(oklab.parse(damaged))

    def test_to_hex(self):
        self.assertEqual(oklab.to_hex(color.Rgb(1, 0, 0)), "#ff0000")


if __name__ == "__main__":
    unittest.main()
