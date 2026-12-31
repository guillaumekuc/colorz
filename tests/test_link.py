import unittest

from colorz import color, limits, link, oklab

from . import samples

LIGHTNESS, CHROMA, HUE = color.CHANNELS
FOREGROUND, BACKGROUND = color.SLOTS
MINIMUM, MAXIMUM = limits.ENDS
LIT, DARK, GREEN = samples.LIT, samples.DARK, samples.GREEN
GREY = color.Lch(0.5, 0.0, 90.0)


class LinkCase(unittest.TestCase):
    def setUp(self):
        self.link = link.Link()

    def aim(self, amount, target=60.0):
        self.link.offset = color.Lch(0.0, 0.0, amount)
        self.link.is_aimed, self.link.target = True, target

    def assert_close(self, lch, expected):
        for value, expected_value in zip(lch, expected):
            self.assertAlmostEqual(value, expected_value)


class OffsetTest(LinkCase):
    def test_offset(self):
        self.link.offset = color.Lch(-0.22, -0.03, 30.0)

        self.assert_close(self.link.result(LIT), (0.53, 0.07, 90.0))

    def test_chroma_stops_at_grey_and_comes_back(self):
        self.link.offset = color.Lch(0.0, -0.08, 0.0)

        self.assertEqual(self.link.result(DARK).chroma, 0.0)
        self.assertAlmostEqual(self.link.result(LIT).chroma, 0.02)

    def test_hue_wraps(self):
        base = color.Lch(0.5, 0.05, 350.0)

        self.link.take(base, base._replace(hue=10.0))

        self.assertAlmostEqual(self.link.offset.hue, 20.0)
        self.assertAlmostEqual(self.link.result(base).hue, 10.0)

    def test_out_of_gamut_loses_chroma_only_and_comes_back(self):
        self.link.offset = color.Lch(0.2, 0.0, 0.0)

        light = self.link.result(color.Lch(0.75, 0.15, 30.0))

        self.assertAlmostEqual(light.lightness, 0.95)
        self.assertLess(light.chroma, 0.15)
        self.assertAlmostEqual(light.hue, 30.0)
        self.assertEqual(self.link.offset, (0.2, 0.0, 0.0))
        self.assertAlmostEqual(self.link.result(color.Lch(0.45, 0.15, 30.0)).chroma, 0.15)

    def test_one_channel_leaves_the_others_exact(self):
        self.link.offset = color.Lch(0.5, 0.3, 10.0)        # L and C both end up clipped
        self.link.take_channel(LIT, HUE, 40.0)
        self.assertEqual(self.link.offset, (0.5, 0.3, -20.0))
        self.link.take_channel(color.Lch(0.5, 0.05, 350.0), HUE, 10.0)
        self.assertAlmostEqual(self.link.offset.hue, 20.0)
        self.link.limits[LIGHTNESS] = limits.Limits(0.0, 0.9)
        self.link.take_channel(LIT, LIGHTNESS, 1.0)
        self.assertAlmostEqual(LIT.lightness + self.link.offset.lightness, 0.9)
        self.assertEqual(self.link.offset.chroma, 0.3)


class LimitsTest(LinkCase):
    def test_limits(self):
        self.link.offset = color.Lch(-0.5, 0.0, 0.0)
        self.link.limits[LIGHTNESS] = limits.Limits(0.12, 1.0)

        self.assertAlmostEqual(self.link.result(color.Lch(0.4, 0.02, 60.0)).lightness, 0.12)
        self.link.take(LIT, color.Lch(0.05, 0.02, 60.0))    # stored at the limit
        self.assertAlmostEqual(LIT.lightness + self.link.offset.lightness, 0.12)

    def test_hue_limits_across_zero(self):
        across_zero = limits.Limits(340, 20)
        for hue, kept in ((5, 5), (40, 20), (300, 340)):
            self.assertEqual(limits.limited_hue(hue, across_zero), kept)
        self.assertEqual(limits.limited_hue(200, limits.NO_LIMITS[HUE]), 200)

    def test_floor_holds_while_the_base_darkens_and_lets_go_after(self):
        self.link.offset = color.Lch(-0.3, 0.0, 0.0)
        self.link.set_limit(LIGHTNESS, MINIMUM, 0.35)
        for base_lightness, expected in ((0.8, 0.5), (0.5, 0.35), (0.2, 0.35), (0.8, 0.5)):
            base = color.Lch(base_lightness, 0.02, 60.0)
            self.assertAlmostEqual(self.link.result(base).lightness, expected)
        self.assertEqual(self.link.offset, (-0.3, 0.0, 0.0))
        self.link.clear_limits(LIGHTNESS)
        self.assertAlmostEqual(self.link.result(color.Lch(0.5, 0.02, 60.0)).lightness, 0.2)

    def test_set_limit_keeps_min_below_max(self):
        self.link.set_limit(LIGHTNESS, MAXIMUM, 0.4)
        self.link.set_limit(LIGHTNESS, MINIMUM, 0.6)
        self.assertEqual(self.link.limits[LIGHTNESS], (0.6, 0.6))
        self.link.set_limit(LIGHTNESS, MAXIMUM, 0.3)
        self.assertEqual(self.link.limits[LIGHTNESS], (0.3, 0.3))

    def test_hue_limits_may_cross_zero(self):
        self.link.set_limit(HUE, MINIMUM, 340.0)
        self.link.set_limit(HUE, MAXIMUM, 20.0)

        self.assertEqual(self.link.limits[HUE], (340.0, 20.0))

    def test_end_beside(self):
        self.assertEqual(self.link.end_beside(LIGHTNESS, 0.2, 0.5), MINIMUM)
        self.assertEqual(self.link.end_beside(LIGHTNESS, 0.8, 0.5), MAXIMUM)
        self.assertEqual(self.link.end_beside(HUE, 345.0, 5.0), MAXIMUM)    # along the slider
        self.link.limits[HUE] = limits.Limits(340.0, 20.0)                  # crosses 0
        self.assertEqual(self.link.end_beside(HUE, 345.0, 5.0), MINIMUM)
        self.assertEqual(self.link.end_beside(HUE, 10.0, 350.0), MAXIMUM)

    def test_ruled_out(self):
        for channel in limits.NO_LIMITS:
            self.assertEqual(self.link.ruled_out(channel), [])
        self.link.set_limit(LIGHTNESS, MINIMUM, 0.2)
        self.assertEqual(self.link.ruled_out(LIGHTNESS), [(0.0, 0.2)])
        self.link.set_limit(LIGHTNESS, MAXIMUM, 0.9)
        self.assertEqual(self.link.ruled_out(LIGHTNESS), [(0.0, 0.2), (0.9, 1.0)])
        self.link.limits[HUE] = limits.Limits(340.0, 20.0)
        self.assertEqual(self.link.ruled_out(HUE), [(20.0, 340.0)])

    def test_passed_limits(self):
        self.assertEqual(self.link.passed_limits(LIT), [])
        self.link.limits.update({LIGHTNESS: limits.Limits(0.2, 0.6),
                                 HUE: limits.Limits(100.0, 200.0)})
        self.link.keys.set_at(MINIMUM, 60.0, 0.2)
        self.link.keys.set_at(MAXIMUM, 60.0, 0.5)
        lit_chroma, dim_chroma = (oklab.max_chroma(lightness, 60.0)
                                  for lightness in (LIT.lightness, 0.4))

        inside_but_for_hue = color.Lch(0.4, 0.3 * dim_chroma, 60.0)     # h is not shared
        self.assertEqual(self.link.passed_limits(inside_but_for_hue), [])
        self.assertEqual(self.link.passed_limits(LIT),
                         [(LIGHTNESS, 0.75, 0.6, MAXIMUM),
                          (CHROMA, 0.10, 0.5 * lit_chroma, MAXIMUM)])
        self.assertEqual(self.link.passed_limits(color.Lch(0.4, 0.0, 60.0)),
                         [(CHROMA, 0.0, 0.2 * dim_chroma, MINIMUM)])

    def test_bounded_keeps_any_color_inside_but_for_its_hue(self):
        self.link.limits.update({LIGHTNESS: limits.Limits(0.2, 0.6),
                                 HUE: limits.Limits(100.0, 200.0)})
        self.link.keys.set_at(MAXIMUM, 60.0, 0.5)

        kept = self.link.bounded(color.Lch(0.75, 0.3, 60.0))

        self.assertEqual(kept, (0.6, 0.5 * oklab.max_chroma(0.6, 60.0), 60.0))
        self.assertEqual(self.link.passed_limits(kept), [])

    def test_passed_limits_leaves_rounding(self):
        held_chroma = oklab.max_chroma(LIT.lightness, 60.0)
        self.link.limits[LIGHTNESS] = limits.Limits(0.0, 0.75)
        self.link.keys.set_at(MINIMUM, 60.0, LIT.chroma / held_chroma)

        read_back = oklab.srgb_to_oklch(samples.as_read(LIT))       # on both limits

        self.assertEqual(self.link.passed_limits(read_back), [])

    def test_keys_hold_the_relative_color_at_the_hue_it_lands_on(self):
        self.link.offset = color.Lch(0.0, 0.05, 100.0)
        for hue, part in ((60.0, 0.1), (160.0, 0.5)):
            self.link.keys.set_at(MAXIMUM, hue, part)
        held = {hue: oklab.max_chroma(LIT.lightness, hue) for hue in (60.0, 160.0)}

        self.assertAlmostEqual(self.link.result(LIT).chroma, 0.5 * held[160.0])
        self.link.take_channel(LIT, HUE, 60.0)      # through a low key and back
        self.assertAlmostEqual(self.link.result(LIT).chroma, 0.1 * held[60.0])
        self.link.take_channel(LIT, HUE, 160.0)     # as strong as before
        self.assertAlmostEqual(self.link.result(LIT).chroma, 0.5 * held[160.0])
        self.assertEqual(self.link.offset.chroma, 0.05)
        self.link.keys.clear()
        self.assertAlmostEqual(self.link.result(LIT).chroma, min(0.15, held[160.0]))


class ScaleTest(LinkCase):
    def test_scaled_chroma_follows_the_base(self):
        self.link.offset, self.link.scaled = color.Lch(0.0, 0.5, 0.0), frozenset({CHROMA})

        for base_chroma, chroma in ((0.10, 0.05), (0.04, 0.02), (0.0, 0.0)):
            base = color.Lch(0.6, base_chroma, 60.0)
            self.assertAlmostEqual(self.link.result(base).chroma, chroma)

    def test_changing_mode_keeps_the_color(self):
        self.link.offset = color.Lch(-0.3, -0.04, 15.0)
        before = self.link.result(LIT)
        for channel, is_scaled, amount in ((CHROMA, True, 0.6), (LIGHTNESS, True, 0.6),
                                           (CHROMA, False, -0.04), (LIGHTNESS, False, -0.3)):
            self.link.set_scaled(LIT, channel, is_scaled)
            self.assertAlmostEqual(self.link.offset.channel(channel), amount)
            self.assert_close(self.link.result(LIT), before)

    def test_a_hue_has_nothing_to_scale(self):
        self.link.set_scaled(LIT, HUE, True)

        self.assertEqual(self.link.scaled, frozenset())

    def test_scaled_picks(self):
        self.link.scaled = link.SCALABLE
        self.link.take(LIT, color.Lch(0.375, 0.05, 70.0))
        self.assert_close(self.link.offset, (0.5, 0.5, 10.0))
        self.link.take_channel(LIT, CHROMA, 0.02)
        self.assertAlmostEqual(self.link.offset.chroma, 0.2)
        self.link.take_channel(GREY, CHROMA, 0.1)           # the factor stays
        self.assertAlmostEqual(self.link.offset.chroma, 0.2)
        self.link.take_channel(GREY._replace(chroma=0.005), CHROMA, 0.3)
        self.assertEqual(self.link.offset.chroma, link.MAX_FACTOR)

    def test_scaling_from_nothing_starts_at_one(self):
        self.link.offset = color.Lch(0.0, 0.1, 0.0)

        self.link.set_scaled(GREY, CHROMA, True)

        self.assertEqual(self.link.offset.chroma, 1.0)


class AimTest(LinkCase):
    def test_aim_turns_each_hue_its_shorter_way(self):
        orange, blue = 60.0, 240.0
        for hue, toward_orange, toward_blue in (
                (142.0, 112.0, 172.0), (330.0, 0.0, 300.0), (264.0, 294.0, 240.0),
                (50.0, 60.0, 20.0), (60.0, 60.0, 30.0)):
            for target, expected in ((orange, toward_orange), (blue, toward_blue)):
                self.aim(30.0, target)
                turned = self.link.result(GREEN._replace(hue=hue)).hue
                self.assertAlmostEqual(limits.signed_turn(turned - expected), 0.0)
        self.assertEqual(self.link.offset, (0.0, 0.0, 30.0))

    def test_aimed_picks(self):
        self.aim(0.0)
        for hue, amount in ((122.0, 20.0), (160.0, -18.0), (30.0, 82.0), (60.0, 82.0),
                            (239.0, -97.0), (250.0, -98.0), (331.0, 82.0)):
            self.link.take_channel(GREEN, HUE, hue)
            self.assertAlmostEqual(self.link.offset.hue, amount)

    def test_negative_aim_turns_each_hue_away_from_the_target(self):
        self.aim(-30.0)
        for hue, turned in ((142.0, 172.0), (330.0, 300.0), (50.0, 20.0), (220.0, 240.0),
                            (250.0, 240.0)):                # 240: opposite
            self.assertAlmostEqual(self.link.result(GREEN._replace(hue=hue)).hue, turned)
        self.assertEqual(self.link.offset, (0.0, 0.0, -30.0))
        self.link.set_target(240.0)                         # the other side: still away
        self.assertAlmostEqual(self.link.result(GREEN).hue, 112.0)
        self.assertEqual(self.link.offset.hue, -30.0)

    def test_aim_keeps_its_amount_at_the_target_and_opposite_it(self):
        for amount, hue in ((30.0, 50.0), (-30.0, 230.0)):
            self.aim(amount)
            base = GREEN._replace(hue=hue)
            self.link.take(base, color.Lch(0.5, 0.04, self.link.result(base).hue))
            self.assertEqual(self.link.offset.hue, amount)

    def test_aim_off_and_on_moves_nothing(self):
        for hue, amount in ((142.0, 30.0), (142.0, -30.0), (330.0, 30.0), (330.0, -30.0)):
            self.aim(amount)
            base = GREEN._replace(hue=hue)
            before = self.link.result(base).hue
            for is_aimed in (False, True):
                self.link.set_aimed(base, is_aimed)
                self.assertAlmostEqual(self.link.result(base).hue, before)
            self.assertAlmostEqual(self.link.offset.hue, amount)

    def test_aiming_first_moves_nothing(self):
        for amount in (30.0, -30.0, 0.0):
            self.link = link.Link()
            self.link.offset = color.Lch(0.0, 0.0, amount)
            self.link.set_aimed(GREEN, True)
            self.assertEqual(self.link.target, 142.0 + amount)
            self.assertEqual(self.link.offset.hue, abs(amount))
            self.assertAlmostEqual(self.link.result(GREEN).hue, 142.0 + amount)
            self.link.set_aimed(GREEN, False)
            self.assertEqual(self.link.offset.hue, amount)
            self.assertEqual(self.link.target, 142.0 + amount)

    def test_target_forces_the_direction(self):
        self.link.offset = color.Lch(0.0, 0.0, 30.0)
        for target, hue in ((60.0, 112.0), (240.0, 172.0), (150.0, 150.0), (330.0, 112.0),
                            (300.0, 172.0)):
            self.link.set_target(target)
            self.assertTrue(self.link.is_aimed)
            self.assertAlmostEqual(self.link.result(GREEN).hue, hue)
            self.assertEqual(self.link.offset.hue, 30.0)    # stopped at 150, the amount stays
        self.link.set_target(360.0)
        self.assertEqual(self.link.target, 0.0)


class StartTest(LinkCase):
    def test_start_from_either_slot(self):
        for slot in color.SLOTS:
            self.link = link.Link()
            self.link.start(LIT, DARK, slot)
            self.assertTrue(self.link.is_on)
            self.assertEqual((self.link.base_slot, self.link.start_slot), (slot, slot))
            self.assert_close(self.link.result(LIT), DARK)

    def test_start_never_moves_the_colors(self):
        self.link.scaled = link.SCALABLE
        self.link.start(LIT, DARK, FOREGROUND)
        self.assertEqual(self.link.scaled, link.SCALABLE)
        self.link.start(GREY, DARK, FOREGROUND)             # no factor leads from grey to dark
        self.assertEqual(self.link.scaled, {LIGHTNESS})
        self.assert_close(self.link.asked(GREY), DARK)

    def test_start_drops_an_aim_that_cannot_lead_there(self):
        for hue, is_aimed, amount in ((120.0, True, 22.0), (170.0, True, -28.0),
                                      (40.0, False, -102.0)):
            self.aim(0.0)
            self.link.start(GREEN, color.Lch(0.5, 0.05, hue), FOREGROUND)
            self.assertEqual((self.link.is_aimed, self.link.target), (is_aimed, 60.0))
            self.assertAlmostEqual(self.link.offset.hue, amount)
            self.assertAlmostEqual(self.link.result(GREEN).hue, hue)

    def test_start_keeps_the_shared_limits(self):
        self.link.scaled = frozenset({LIGHTNESS})
        self.link.limits.update({LIGHTNESS: limits.Limits(0.6, 1.0),
                                 HUE: limits.Limits(340.0, 20.0)})
        self.link.start(LIT, DARK, FOREGROUND)
        self.assertEqual(self.link.limits[LIGHTNESS], (0.6, 1.0))
        self.assertEqual(self.link.limits[HUE], limits.NO_LIMITS[HUE])
        self.assertAlmostEqual(self.link.result(LIT).lightness, 0.6)
        self.assertEqual(self.link.scaled, {LIGHTNESS})
        self.link.clear_limits(LIGHTNESS)                   # the color comes back
        self.assert_close(self.link.result(LIT), DARK)


class SavedLinkTest(LinkCase):
    def test_load_link_saved_by_an_older_version(self):
        old = link.Link.loads('{"on": true, "base": "bg", "offset": [0, 0, 0], '
                              '"limits": {"L": [0, 1], "C": [0, 0.4], "h": [0, 360]}}')

        self.assertTrue(old.is_on)
        self.assertEqual((old.base_slot, old.start_slot), (BACKGROUND, FOREGROUND))
        self.assertEqual((old.is_aimed, old.target), (False, None))
        self.assertFalse(old.keys)

    def test_save_and_load(self):
        self.link.start(LIT, color.Lch(0.5, 0.05, 250.0), BACKGROUND)
        self.link.base_slot = FOREGROUND                    # swapped since
        self.link.limits[LIGHTNESS] = limits.Limits(0.1, 0.9)
        self.link.set_scaled(LIT, CHROMA, True)
        self.link.set_target(250.0)
        self.link.keys.set_at(MAXIMUM, 250.0, 0.4)

        back = link.Link.loads(self.link.dumps())

        self.assertEqual(back.keys.state(), self.link.keys.state())
        for name in ("is_on", "base_slot", "start_slot", "offset", "scaled", "is_aimed",
                     "target", "limits"):
            self.assertEqual(getattr(back, name), getattr(self.link, name), name)

    def test_damaged_link_is_off(self):
        for damaged in ("", "{}", "[]", "null",
                        '{"offset": [1], "limits": {}, "base": "fg", "on": true}'):
            self.assertFalse(link.Link.loads(damaged).is_on)


if __name__ == "__main__":
    unittest.main()
