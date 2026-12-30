"""Run outside Krita: python -m unittest discover -s tests"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "pykrita", "colorz"))
import oklab  # noqa: E402
import relative  # noqa: E402
from keys import MAX, MIN  # noqa: E402
from relative import BLACK, WHITE, Link, Pair  # noqa: E402

LIT = (0.75, 0.10, 60.0)
PICK = (0.2, 0.5, 0.8)


def rgb8(lch):
    """As Krita gives it back: rounded to 8 bits."""
    return tuple(round(c * 255) / 255 for c in oklab.oklch_to_srgb(*lch))


class LinkTest(unittest.TestCase):
    def test_offset(self):
        link = Link()
        link.offset = (-0.22, -0.03, 30.0)
        for a, b in zip(link.result(LIT), (0.53, 0.07, 90.0)):
            self.assertAlmostEqual(a, b)

    def test_hue_wraps(self):
        link = Link()
        link.take((0.5, 0.05, 350.0), (0.5, 0.05, 10.0))
        self.assertAlmostEqual(link.offset[2], 20.0)
        self.assertAlmostEqual(link.result((0.5, 0.05, 350.0))[2], 10.0)

    def test_out_of_gamut_loses_chroma_only_and_comes_back(self):
        link = Link()
        link.offset = (0.2, 0.0, 0.0)
        L, C, h = link.result((0.75, 0.15, 30.0))
        self.assertAlmostEqual(L, 0.95)
        self.assertLess(C, 0.15)
        self.assertAlmostEqual(h, 30.0)
        self.assertEqual(link.offset, (0.2, 0.0, 0.0))
        self.assertAlmostEqual(link.result((0.45, 0.15, 30.0))[1], 0.15)

    def test_limits(self):
        link = Link()
        link.offset = (-0.5, 0.0, 0.0)
        link.limits["L"] = (0.12, 1.0)
        self.assertAlmostEqual(link.result((0.4, 0.02, 60.0))[0], 0.12)
        link.take(LIT, (0.05, 0.02, 60.0))      # a pick below the limit is stored at it
        self.assertAlmostEqual(LIT[0] + link.offset[0], 0.12)

    def test_one_channel_leaves_the_others_exact(self):
        link = Link()
        link.offset = (0.5, 0.3, 10.0)          # L and C both end up clipped
        link.take_channel(LIT, "h", 40.0)
        self.assertEqual(link.offset, (0.5, 0.3, -20.0))
        link.take_channel((0.5, 0.05, 350.0), "h", 10.0)
        self.assertAlmostEqual(link.offset[2], 20.0)
        link.limits["L"] = (0.0, 0.9)
        link.take_channel(LIT, "L", 1.0)
        self.assertAlmostEqual(LIT[0] + link.offset[0], 0.9)
        self.assertEqual(link.offset[1], 0.3)

    def test_hue_limits_across_zero(self):
        self.assertEqual(relative.limit_hue(5, 340, 20), 5)
        self.assertEqual(relative.limit_hue(40, 340, 20), 20)
        self.assertEqual(relative.limit_hue(300, 340, 20), 340)
        self.assertEqual(relative.limit_hue(200, 0, 360), 200)

    def test_floor_holds_while_the_base_darkens_and_lets_go_after(self):
        link = Link()
        link.offset = (-0.3, 0.0, 0.0)
        link.set_limit("L", 0, 0.35)
        for base_L, expected in ((0.8, 0.5), (0.5, 0.35), (0.2, 0.35), (0.8, 0.5)):
            self.assertAlmostEqual(link.result((base_L, 0.02, 60.0))[0], expected)
        self.assertEqual(link.offset, (-0.3, 0.0, 0.0))
        link.clear_limits("L")
        self.assertAlmostEqual(link.result((0.5, 0.02, 60.0))[0], 0.2)

    def test_set_limit_keeps_min_below_max(self):
        link = Link()
        link.set_limit("L", 1, 0.4)
        link.set_limit("L", 0, 0.6)
        self.assertEqual(link.limits["L"], (0.6, 0.6))
        link.set_limit("L", 1, 0.3)
        self.assertEqual(link.limits["L"], (0.3, 0.3))
        link.set_limit("h", 0, 340.0)
        link.set_limit("h", 1, 20.0)
        self.assertEqual(link.limits["h"], (340.0, 20.0))

    def test_scaled_chroma_follows_the_base(self):
        link = Link()
        link.offset, link.scaled = (0.0, 0.5, 0.0), frozenset("C")
        self.assertAlmostEqual(link.result((0.6, 0.10, 60.0))[1], 0.05)
        self.assertAlmostEqual(link.result((0.6, 0.04, 60.0))[1], 0.02)
        self.assertEqual(link.result((0.6, 0.0, 60.0))[1], 0.0)

    def test_changing_mode_keeps_the_color(self):
        link = Link()
        link.offset = (-0.3, -0.04, 15.0)
        before = link.result(LIT)
        for kind, on, value in (("C", True, 0.6), ("L", True, 0.6), ("C", False, -0.04), ("L", False, -0.3)):
            link.set_scaled(LIT, kind, on)
            self.assertAlmostEqual(link.offset["LCh".index(kind)], value)
            for a, b in zip(link.result(LIT), before):
                self.assertAlmostEqual(a, b)
        link.set_scaled(LIT, "h", True)         # a hue has nothing to scale
        self.assertEqual(link.scaled, frozenset())

    def test_scaled_picks(self):
        link = Link()
        link.scaled = frozenset("LC")
        link.take(LIT, (0.375, 0.05, 70.0))
        for a, b in zip(link.offset, (0.5, 0.5, 10.0)):
            self.assertAlmostEqual(a, b)
        link.take_channel(LIT, "C", 0.02)
        self.assertAlmostEqual(link.offset[1], 0.2)
        link.take_channel((0.5, 0.0, 0.0), "C", 0.1)    # grey base: the factor stays
        self.assertAlmostEqual(link.offset[1], 0.2)
        link.take_channel((0.5, 0.005, 0.0), "C", 0.3)
        self.assertEqual(link.offset[1], relative.MAX_FACTOR)

    def test_scaling_from_nothing_starts_at_one(self):
        link = Link()
        link.offset = (0.0, 0.1, 0.0)
        link.set_scaled((0.5, 0.0, 0.0), "C", True)
        self.assertEqual(link.offset[1], 1.0)

    def test_start_never_moves_the_colors(self):
        dark = (0.5, 0.05, 90.0)
        link = Link()
        link.scaled = frozenset("LC")
        link.start(LIT, dark, "fg")
        self.assertEqual(link.scaled, frozenset("LC"))
        link.start((0.5, 0.0, 90.0), dark, "fg")        # no factor leads from grey to dark
        self.assertEqual(link.scaled, frozenset("L"))
        for a, b in zip(link.asked((0.5, 0.0, 90.0)), dark):
            self.assertAlmostEqual(a, b)

    def test_aim_turns_each_hue_its_shorter_way(self):
        link = Link()
        link.offset, link.aimed = (0.0, 0.0, 30.0), True
        for base, orange, blue in ((142.0, 112.0, 172.0), (330.0, 0.0, 300.0), (264.0, 294.0, 240.0),
                                 (50.0, 60.0, 20.0), (60.0, 60.0, 30.0)):
            for link.target, expected in ((60.0, orange), (240.0, blue)):
                h = link.result((0.6, 0.05, base))[2]
                self.assertAlmostEqual(relative.wrap(h - expected), 0.0)
        self.assertEqual(link.offset, (0.0, 0.0, 30.0))

    def test_aimed_picks(self):
        link = Link()
        link.aimed, link.target = True, 60.0
        green = (0.6, 0.05, 142.0)
        for value, amount in ((122.0, 20.0), (160.0, -18.0), (30.0, 82.0), (60.0, 82.0),
                              (239.0, -97.0), (250.0, -98.0), (331.0, 82.0)):
            link.take_channel(green, "h", value)
            self.assertAlmostEqual(link.offset[2], amount)

    def test_negative_aim_turns_each_hue_away_from_the_target(self):
        link = Link()
        link.offset, link.aimed, link.target = (0.0, 0.0, -30.0), True, 60.0
        for base, hue in ((142.0, 172.0), (330.0, 300.0), (50.0, 20.0), (220.0, 240.0), (250.0, 240.0)):
            self.assertAlmostEqual(link.result((0.6, 0.05, base))[2], hue)      # 240: opposite
        self.assertEqual(link.offset, (0.0, 0.0, -30.0))
        green = (0.6, 0.05, 142.0)
        link.set_target(green, 240.0)           # the other side: still away
        self.assertAlmostEqual(link.result(green)[2], 112.0)
        self.assertEqual(link.offset[2], -30.0)

    def test_negative_aim_keeps_its_amount_at_the_opposite_hue(self):
        link = Link()
        link.offset, link.aimed, link.target = (0.0, 0.0, -30.0), True, 60.0
        near_opposite = (0.6, 0.05, 230.0)
        link.take(near_opposite, (0.5, 0.04, link.result(near_opposite)[2]))
        self.assertEqual(link.offset[2], -30.0)

    def test_aim_off_and_on_moves_nothing(self):
        for base in (142.0, 330.0):
            for amount in (30.0, -30.0):
                link = Link()
                link.offset, link.aimed, link.target = (0.0, 0.0, amount), True, 60.0
                color = (0.6, 0.05, base)
                before = link.result(color)[2]
                for on in (False, True):
                    link.set_aimed(color, on)
                    self.assertAlmostEqual(link.result(color)[2], before)
                self.assertAlmostEqual(link.offset[2], amount)

    def test_aim_keeps_its_amount_at_the_target(self):
        link = Link()
        link.offset, link.aimed, link.target = (0.0, 0.0, 30.0), True, 60.0
        near_target = (0.6, 0.05, 50.0)
        link.take(near_target, (0.5, 0.04, link.result(near_target)[2]))     # L and C picked
        self.assertEqual(link.offset[2], 30.0)

    def test_aiming_first_moves_nothing(self):
        green = (0.6, 0.05, 142.0)
        for delta in (30.0, -30.0, 0.0):
            link = Link()
            link.offset = (0.0, 0.0, delta)
            link.set_aimed(green, True)
            self.assertEqual((link.target, link.offset[2]), (142.0 + delta, abs(delta)))
            self.assertAlmostEqual(link.result(green)[2], 142.0 + delta)
            link.set_aimed(green, False)
            self.assertEqual((link.offset[2], link.target), (delta, 142.0 + delta))

    def test_target_forces_the_direction(self):
        link = Link()
        green = (0.6, 0.05, 142.0)
        link.offset = (0.0, 0.0, 30.0)
        for target, hue in ((60.0, 112.0), (240.0, 172.0), (150.0, 150.0), (330.0, 112.0), (300.0, 172.0)):
            link.set_target(green, target)
            self.assertTrue(link.aimed)
            self.assertAlmostEqual(link.result(green)[2], hue)
            self.assertEqual(link.offset[2], 30.0)      # stopped at 150, the amount stays
        link.set_target(green, 360.0)
        self.assertEqual(link.target, 0.0)

    def test_start_drops_an_aim_that_cannot_lead_there(self):
        green = (0.6, 0.05, 142.0)
        for hue, aimed, offset in ((120.0, True, 22.0), (170.0, True, -28.0), (40.0, False, -102.0)):
            link = Link()
            link.aimed, link.target = True, 60.0
            link.start(green, (0.5, 0.05, hue), "fg")
            self.assertEqual((link.aimed, link.target), (aimed, 60.0))
            self.assertAlmostEqual(link.offset[2], offset)
            self.assertAlmostEqual(link.result(green)[2], hue)

    def test_end_beside(self):
        link = Link()
        self.assertEqual(link.end_beside("L", 0.2, 0.5), 0)
        self.assertEqual(link.end_beside("L", 0.8, 0.5), 1)
        self.assertEqual(link.end_beside("h", 345.0, 5.0), 1)   # no limits: along the slider
        link.limits["h"] = (340.0, 20.0)
        self.assertEqual(link.end_beside("h", 345.0, 5.0), 0)   # allowed arc crosses 0
        self.assertEqual(link.end_beside("h", 10.0, 350.0), 1)

    def test_outside(self):
        link = Link()
        for kind in "Lh":
            self.assertEqual(link.outside(kind), [])
        link.set_limit("L", 0, 0.2)
        self.assertEqual(link.outside("L"), [(0.0, 0.2)])
        link.set_limit("L", 1, 0.9)
        self.assertEqual(link.outside("L"), [(0.0, 0.2), (0.9, 1.0)])
        link.limits["h"] = (340.0, 20.0)
        self.assertEqual(link.outside("h"), [(20.0, 340.0)])

    def test_start_keeps_the_shared_limits(self):
        link = Link()
        link.scaled = frozenset("L")
        link.limits.update(L=(0.6, 1.0), h=(340.0, 20.0))
        link.start(LIT, (0.5, 0.05, 90.0), "fg")
        self.assertEqual((link.limits["L"], link.limits["h"]), ((0.6, 1.0), (0.0, 360.0)))
        self.assertAlmostEqual(link.result(LIT)[0], 0.6)
        self.assertEqual(link.scaled, frozenset("L"))
        link.clear_limits("L")                  # the color comes back when the limit goes
        for a, b in zip(link.result(LIT), (0.5, 0.05, 90.0)):
            self.assertAlmostEqual(a, b)

    def test_outside_range(self):
        link = Link()
        self.assertEqual(link.outside_range(LIT), [])
        link.limits.update(L=(0.2, 0.6), h=(100.0, 200.0))
        link.keys.set_at(MIN, 60.0, 0.2)
        link.keys.set_at(MAX, 60.0, 0.5)
        lit, dim = oklab.max_chroma(LIT[0], 60.0), oklab.max_chroma(0.4, 60.0)
        self.assertEqual(link.outside_range((0.4, 0.3 * dim, 60.0)), [])    # h is not shared
        self.assertEqual(link.outside_range(LIT), [("L", 0.75, 0.6, 1), ("C", 0.10, 0.5 * lit, 1)])
        self.assertEqual(link.outside_range((0.4, 0.0, 60.0)), [("C", 0.0, 0.2 * dim, 0)])

    def test_outside_range_leaves_rounding(self):
        link = Link()
        link.limits["L"] = (0.0, 0.75)
        link.keys.set_at(MIN, 60.0, LIT[1] / oklab.max_chroma(LIT[0], 60.0))
        read = oklab.srgb_to_oklch(*rgb8(LIT))  # on both limits, read back from Krita
        self.assertEqual(link.outside_range(read), [])

    def test_keys_hold_the_relative_color_at_the_hue_it_lands_on(self):
        link = Link()
        link.offset = (0.0, 0.05, 100.0)
        link.keys.sets[MAX].extend([(60.0, 0.1), (160.0, 0.5)])
        L, C, h = link.result(LIT)
        self.assertAlmostEqual(C, 0.5 * oklab.max_chroma(L, 160.0))
        link.take_channel(LIT, "h", 60.0)       # through a low key and back: as strong as before
        self.assertAlmostEqual(link.result(LIT)[1], 0.1 * oklab.max_chroma(L, 60.0))
        link.take_channel(LIT, "h", 160.0)
        self.assertAlmostEqual(link.result(LIT)[1], C)
        self.assertEqual(link.offset[1], 0.05)
        link.keys.clear()
        self.assertAlmostEqual(link.result(LIT)[1], min(0.15, oklab.max_chroma(L, 160.0)))

    def test_start_from_either_slot(self):
        dark = (0.5, 0.05, 90.0)
        for slot in ("fg", "bg"):
            link = Link()
            link.start(LIT, dark, slot)
            self.assertEqual((link.on, link.base_slot, link.start_slot), (True, slot, slot))
            for a, b in zip(link.result(LIT), dark):
                self.assertAlmostEqual(a, b)

    def test_load_link_saved_without_start(self):
        link = Link.loads('{"on": true, "base": "bg", "offset": [0, 0, 0], '
                          '"limits": {"L": [0, 1], "C": [0, 0.4], "h": [0, 360]}}')
        self.assertEqual((link.on, link.base_slot, link.start_slot), (True, "bg", "fg"))
        self.assertEqual((link.aimed, link.target), (False, None))
        self.assertFalse(link.keys)             # nor chroma keys: its C min/max is dropped

    def test_save_and_load(self):
        link = Link()
        link.start(LIT, (0.5, 0.05, 250.0), "bg")
        link.base_slot = "fg"                   # swapped since
        link.limits["L"] = (0.1, 0.9)
        link.set_scaled(LIT, "C", True)
        link.set_target(LIT, 250.0)
        link.keys.set_at(MAX, 250.0, 0.4)
        back = Link.loads(link.dumps())
        self.assertEqual(back.keys.state(), link.keys.state())
        self.assertEqual((back.aimed, back.target), (True, 250.0))
        self.assertEqual(back.scaled, frozenset("C"))
        self.assertEqual((back.on, back.base_slot, back.start_slot, back.offset, back.limits),
                         (True, "fg", "bg", link.offset, link.limits))
        for bad in ("", "{}", "[]", "null", '{"offset": [1], "limits": {}, "base": "fg", "on": true}'):
            self.assertFalse(Link.loads(bad).on)


class PairTest(unittest.TestCase):
    def setUp(self):
        self.link = Link()
        self.link.on = True
        self.link.offset = (-0.3, -0.02, 15.0)
        self.fg = rgb8(LIT)
        self.bg = rgb8(self.link.result(LIT))
        self.pair = Pair("fg", self.fg, self.bg)
        self.offset = self.link.offset

    def test_nothing_changed(self):
        self.assertIsNone(self.pair.read(self.fg, self.bg, self.link))

    def test_swap_keeps_offset(self):
        for i in range(20):
            fg, bg = (self.bg, self.fg) if i % 2 == 0 else (self.fg, self.bg)
            self.assertEqual(self.pair.read(fg, bg, self.link), {"swap"})
            self.assertEqual(self.pair.base_slot, "bg" if i % 2 == 0 else "fg")
        self.assertEqual(self.link.offset, self.offset)

    def test_base_changed(self):
        self.assertEqual(self.pair.read(PICK, self.bg, self.link), {"base"})
        self.assertEqual(self.link.offset, self.offset)
        self.assertAlmostEqual(self.pair.base[0], oklab.srgb_to_oklch(*PICK)[0])

    def test_relative_changed(self):
        base = self.pair.base
        self.assertEqual(self.pair.read(self.fg, PICK, self.link), {"offset"})
        self.assertEqual(self.pair.base, base)
        for a, b in zip(rgb8(self.link.result(base)), PICK):
            self.assertAlmostEqual(a, b, delta=1 / 255)

    def test_sampling_the_relative_color_as_base_is_no_swap(self):
        self.assertEqual(self.pair.read(self.bg, self.bg, self.link), {"base"})
        self.assertEqual(self.pair.base_slot, "fg")

    def test_pick_then_swap_between_two_readings(self):
        self.assertEqual(self.pair.read(self.bg, PICK, self.link), {"swap", "base"})
        self.assertEqual(self.pair.base_slot, "bg")
        self.assertEqual(self.link.offset, self.offset)

    def test_swap_then_pick_between_two_readings(self):
        self.assertEqual(self.pair.read(PICK, self.fg, self.link), {"swap", "offset"})
        self.assertEqual(self.pair.base_slot, "bg")

    def test_default_colors(self):
        for swapped in (False, True):
            self.setUp()
            if swapped:
                self.pair.read(self.bg, self.fg, self.link)
            self.assertEqual(self.pair.read(BLACK, WHITE, self.link), {"default"})
            self.assertEqual(self.pair.base_slot, "fg")
            self.assertEqual(self.link.offset, (1.0, 0.0, 0.0))

    def test_default_colors_while_scaled(self):
        self.link.scaled = frozenset("LC")
        self.pair.read(BLACK, WHITE, self.link)
        self.assertEqual((self.link.scaled, self.link.offset), (frozenset("C"), (1.0, 1.0, 0.0)))
        self.assertAlmostEqual(self.link.result(self.pair.base)[0], 1.0)

    def test_swap_of_the_default_colors(self):
        self.pair.read(BLACK, WHITE, self.link)
        self.assertEqual(self.pair.read(WHITE, BLACK, self.link), {"swap"})
        self.assertEqual(self.pair.read(BLACK, WHITE, self.link), {"swap"})

    def test_grey_base_keeps_hue(self):
        hue = self.pair.base[2]
        self.pair.read((0.5, 0.5, 0.5), self.bg, self.link)
        self.assertEqual(self.pair.base[2], hue)


if __name__ == "__main__":
    unittest.main()
