"""The link: one of Krita's two colors defined from the other, its base, per channel.

An offset (base + amount), or for L and C a factor (base x amount), or for h a shift toward a
target hue (away from it if negative), whichever way around that is from the base.
"""
import json
import math
import typing

from . import color, keys, limits, oklab

NO_BASE = 1e-3              # an L or C of the base too small to scale from
MAX_FACTOR = 10.0
SAME_HUE = 0.5              # degrees
SCALABLE = frozenset((color.LIGHTNESS, color.CHROMA))


class PassedLimit(typing.NamedTuple):
    """A channel of a color outside the range shared by both colors."""
    channel: str
    value: float
    limit: float
    end: str


class Link:
    """One for the whole app. The min/max of L and the chroma keys are shared by both colors,
    linked or not: no color picked here passes them, one set elsewhere in Krita may
    (passed_limits() tells). The min/max of h is for the relative color only."""

    def __init__(self):
        self.is_on = False
        self.base_slot = color.FOREGROUND       # where the base was last, for the next session
        self.start_slot = color.FOREGROUND      # where it was when linked, for other windows
        self.offset = color.Lch(0.0, 0.0, 0.0)  # as typed or picked, never read back
        self.scaled = frozenset()               # channels whose offset is a factor
        self.is_aimed = False                   # the hue shifts toward the target
        self.target = None                      # kept while not aimed; None: never set
        self.limits = dict(limits.NO_LIMITS)
        self.keys = keys.Keys()

    # Any color

    def bounded(self, lch):
        """Within the limits shared by both colors: L first, then the chroma keys."""
        kept = lch._replace(lightness=self.limits[color.LIGHTNESS].clamped(lch.lightness))

        return kept._replace(chroma=self.keys.limited_chroma(kept))

    def shared_limits(self):
        """All of them, to compare."""
        return self.limits[color.LIGHTNESS], self.keys.state()

    # The relative color

    def limited(self, lch):
        """Within all limits: h first, the chroma keys count at the hue it lands on."""
        return self.bounded(lch._replace(
            hue=limits.limited_hue(lch.hue, self.limits[color.HUE])))

    def asked(self, base):
        """The relative color within the limits; the chroma may be out of sRGB."""
        return self.limited(self._applied(base))

    def result(self, base):
        """The relative color: asked(), with only the chroma lowered to fit sRGB."""
        return oklab.fitted(self.asked(base))

    def _applied(self, base):
        """The base with the offset or factor of each channel, before the limits."""
        return color.Lch(self._moved(base, color.LIGHTNESS), self._moved(base, color.CHROMA),
                         base.hue + self._turn(base.hue))

    def _moved(self, base, channel):
        start, amount = base.channel(channel), self.offset.channel(channel)
        moved = start * amount if channel in self.scaled else start + amount

        return max(0.0, moved)      # a chroma below 0 would be the opposite hue

    def _turn(self, hue):
        """Degrees the hue turns by. When aimed, toward the target by the shorter way
        and never past it, so a hue near the target turns less. A negative amount turns
        away from the target, never past the hue opposite it."""
        amount = self.offset.hue
        if not self.is_aimed:
            return amount

        way = limits.signed_turn(self.target - hue)
        amount = max(abs(way) - 180.0, min(abs(way), amount))

        return amount * math.copysign(1.0, way)

    # The offset that leads to a color

    def take(self, base, picked):
        """Store a picked color, kept within the limits, as the offset from base."""
        self._take_exact(base, self.limited(picked))

    def take_channel(self, base, channel, value):
        """Store one picked channel; the other two offsets stay exact, even where the
        limits or the gamut hide part of them."""
        picked = self.limited(self.asked(base).with_channel(channel, value))
        self.set_channel(channel, self._between(base, channel, picked.channel(channel)))

    def set_channel(self, channel, amount):
        """Set one channel of the offset (its factor if scaled), as typed."""
        self.offset = self.offset.with_channel(channel, amount)

    def _take_exact(self, base, lch):
        self.offset = color.Lch(*(self._between(base, channel, lch.channel(channel))
                                  for channel in color.CHANNELS))

    def _between(self, base, channel, value):
        """The offset or factor that leads from one channel of the base to value."""
        start = base.channel(channel)
        if channel in self.scaled:
            return self._factor_between(start, value, self.offset.channel(channel))
        if channel != color.HUE:
            return value - start
        if not self.is_aimed:
            return limits.signed_turn(value - start)

        return self._aimed_between(start, value)

    @staticmethod
    def _factor_between(start, value, current_factor):
        """Nothing scales up from 0 (C of a grey, L of black): the factor stays there."""
        if start < NO_BASE:
            return current_factor

        return min(MAX_FACTOR, max(0.0, value / start))

    def _aimed_between(self, start, hue):
        """Within reach: from the target (last) back through the base to the hue opposite the
        target (first, negative). Any other hue stands for the nearer of these two ends. At
        an end, an amount that already leads there stays."""
        way = limits.signed_turn(self.target - start)
        first, last = abs(way) - 180.0, abs(way)
        amount = (hue - start) * math.copysign(1.0, way) % 360.0
        if amount > last:
            amount = max(first, amount - 360.0) if amount - last > 90.0 else last
        is_kept_at_last = last - amount < SAME_HUE and self.offset.hue >= last
        is_kept_at_first = amount - first < SAME_HUE and self.offset.hue <= first

        return self.offset.hue if is_kept_at_last or is_kept_at_first else amount

    # How the offset applies

    def set_scaled(self, base, channel, is_scaled):
        """Define L or C as a factor of the base, or as an offset again. The relative color
        does not move, unless the base has nothing to scale (factor 1)."""
        if channel not in SCALABLE or is_scaled == (channel in self.scaled):
            return

        value = self._applied(base).channel(channel)
        self.scaled = self.scaled ^ {channel}
        self.set_channel(channel, 1.0 if is_scaled else 0.0)
        self.set_channel(channel, self._between(base, channel, value))

    def set_aimed(self, base, is_aimed):
        """Shift the hue toward the target, or by an offset again. The turn stays: one that
        leads away from the target becomes a negative amount. The first target is the hue
        the color has now, so nothing moves until it is set."""
        if is_aimed == self.is_aimed:
            return

        turn = self._turn(base.hue)
        if is_aimed and self.target is None:
            self.target = (base.hue + turn) % 360.0
            turn = abs(turn)
        elif is_aimed:
            turn *= math.copysign(1.0, limits.signed_turn(self.target - base.hue))
        self.is_aimed = is_aimed
        self.set_channel(color.HUE, turn)

    def set_target(self, hue):
        """Set the hue to shift toward, which forces the direction. The amount stays, so
        a color stopped at the target goes on when the target moves away. An offset
        becomes a shift toward the target, never away from it."""
        self.target = hue % 360.0
        if not self.is_aimed:
            self.is_aimed = True
            self.set_channel(color.HUE, abs(self.offset.hue))

    def reset_default(self):
        """The offset from black to white. Black has no lightness to scale: L is an offset."""
        self.scaled = self.scaled - {color.LIGHTNESS}
        self.offset = color.Lch(1.0, 1.0 if color.CHROMA in self.scaled else 0.0, 0.0)

    # The limits of L and h

    def set_limit(self, channel, end, value):
        """The offset is untouched, so the color comes back when the limit goes. L: a min
        above the max moves the max with it, and the reverse; hue limits may cross 0."""
        changed = self.limits[channel].with_end(end, value)
        if channel != color.HUE and changed.minimum > changed.maximum:
            changed = changed.with_end(limits.other_end(end), value)
        self.limits[channel] = changed

    def clear_limits(self, channel):
        self.limits[channel] = limits.NO_LIMITS[channel]

    def end_beside(self, channel, value, current):
        """Which limit a value stands for, seen from the color's current one: the min below
        it, the max above. When the hue limits cross 0, by the shorter way around."""
        gap = value - current
        if channel == color.HUE and self._is_crossing_zero():
            gap = limits.signed_turn(gap)

        return limits.MINIMUM if gap < 0 else limits.MAXIMUM

    def _is_crossing_zero(self):
        allowed = self.limits[color.HUE]

        return allowed.minimum > allowed.maximum

    def ruled_out(self, channel):
        """The ranges of L or h outside their limits."""
        allowed, full = self.limits[channel], limits.NO_LIMITS[channel]
        if channel == color.HUE and self._is_crossing_zero():
            return [limits.Limits(allowed.maximum, allowed.minimum)]

        ranges = (limits.Limits(full.minimum, allowed.minimum),
                  limits.Limits(allowed.maximum, full.maximum))

        return [ruled for ruled in ranges if ruled.maximum > ruled.minimum]

    def passed_limits(self, lch):
        """Which of L and C pass the shared min or max. Not by less than two readings of one
        color differ."""
        kept_values = (
            (color.LIGHTNESS, self.limits[color.LIGHTNESS].clamped(lch.lightness)),
            (color.CHROMA, self.keys.limited_chroma(lch)))

        return [PassedLimit(channel, lch.channel(channel), limit,
                            limits.MINIMUM if lch.channel(channel) < limit else limits.MAXIMUM)
                for channel, limit in kept_values
                if self._is_seen(lch, lch.with_channel(channel, limit))]

    @staticmethod
    def _is_seen(lch, kept):
        return kept != lch and not color.is_near(oklab.oklch_to_srgb(oklab.fitted(kept)),
                                                 oklab.oklch_to_srgb(oklab.fitted(lch)))

    # Start, save and load

    def start(self, base, relative, base_slot):
        """Link two colors as they are: the offset is their difference, even where the
        shared limits then hold the relative color back. No hue limits. A channel stays
        scaled, and the hue aimed, if that can lead from one color to the other."""
        self.is_on = True
        self.base_slot = self.start_slot = base_slot
        self.clear_limits(color.HUE)
        self._take_exact(base, relative)
        reached = self._applied(base)
        self.scaled = frozenset(
            channel for channel in self.scaled
            if abs(reached.channel(channel) - relative.channel(channel)) < NO_BASE)
        if abs(limits.signed_turn(reached.hue - relative.hue)) >= NO_BASE:
            self.is_aimed = False
        self._take_exact(base, relative)

    def dumps(self):
        return json.dumps({"on": self.is_on, "base": self.base_slot, "start": self.start_slot,
                           "offset": self.offset, "scaled": sorted(self.scaled),
                           "aimed": self.is_aimed, "target": self.target,
                           "limits": self.limits, "keys": self.keys.dump()})

    @classmethod
    def loads(cls, text):
        """Saved link, or a new one (off) if the text is missing or damaged."""
        link = cls()
        try:
            link._restore(json.loads(text))
        except (ValueError, KeyError, TypeError, IndexError):
            return cls()

        return link

    def _restore(self, saved):
        """Older versions saved no start, scaled, aimed, target or keys (their C min/max is
        dropped)."""
        slots = saved["base"], saved.get("start", color.FOREGROUND)
        scaled = frozenset(saved.get("scaled", ()))
        if not scaled <= SCALABLE or not set(slots) <= set(color.SLOTS):
            raise ValueError(saved)

        self.base_slot, self.start_slot = slots
        self.scaled = scaled
        self.offset = color.Lch(*map(float, saved["offset"]))
        self.limits = {channel: limits.Limits(*map(float, saved["limits"][channel]))
                       for channel in limits.NO_LIMITS}
        target = saved.get("target")
        self.target = None if target is None else float(target) % 360.0
        self.is_aimed = bool(saved.get("aimed")) and self.target is not None
        self.keys = keys.Keys.load(saved.get("keys"))
        self.is_on = bool(saved["on"])
