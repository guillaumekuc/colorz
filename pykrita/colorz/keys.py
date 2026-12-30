"""Chroma keys: how strong each hue may get, for both colors.

A key is a hue (degrees) and a part (0..1) of the chroma sRGB holds at a lightness and
hue. Max keys and min keys are two separate sets. No key: no limit. One key: the same part
for every hue. More: each hue takes a value between those of its two neighbours around the
circle, flat at each key and never past its value.
"""
import math
import typing

from . import limits, oklab

NO_KEY = limits.Limits(0.0, 1.0)
SAVED_NAMES = {limits.MINIMUM: "min", limits.MAXIMUM: "max"}
ROUND = "round"
CURVES = (ROUND, "1", "2", "3")     # between keys: round, or smooth and low for longer
ROUND_SHIFT = 0.05          # 1/part has no value at 0
SAME_KEY = 3.0              # degrees: a hue this near a key is that key's
SAME_PART = 1e-9


class Key(typing.NamedTuple):
    hue: float
    part: float


def _eased(low, high, progress, curve):
    """From low (progress 0) to high (1). Round eases 1/part: around the grey center that is
    an ellipse seen from its focus, so the outline of the keys has no pinch at the low ones."""
    if progress <= 0.0 or high - low < SAME_PART:
        return low
    if progress >= 1.0:
        return high

    if curve == ROUND:
        start, stop = 1 / (low + ROUND_SHIFT), 1 / (high + ROUND_SHIFT)
        inverse = start + (stop - start) * (1 - math.cos(math.pi * progress)) / 2
        value = 1 / inverse - ROUND_SHIFT
    else:
        smooth = progress * progress * (3 - 2 * progress)
        value = low + (high - low) * smooth ** int(curve)

    return min(high, max(low, value))


class Keys:
    def __init__(self):
        self.clear()
        self.curve = ROUND

    def __bool__(self):
        return any(self.sets.values())

    def state(self):
        """All of it, to compare."""
        return (*map(tuple, self.sets.values()), self.curve)

    def part(self, end, hue):
        """The min or max at a hue, as a part of what sRGB holds."""
        keys = sorted(self.sets[end])
        if not keys:
            return NO_KEY.end(end)

        hue %= 360.0
        following = next((index for index, key in enumerate(keys) if key.hue > hue), 0)
        before, after = keys[following - 1], keys[following]
        span = (after.hue - before.hue) % 360.0
        if span == 0.0:             # a single key, or all keys at one hue
            return before.part

        progress = (hue - before.hue) % 360.0 / span
        if before.part <= after.part:
            return _eased(before.part, after.part, progress, self.curve)

        return _eased(after.part, before.part, 1 - progress, self.curve)

    def parts(self, hue):
        """Both limits at a hue. Where they cross, the max wins."""
        high = self.part(limits.MAXIMUM, hue)

        return limits.Limits(min(high, self.part(limits.MINIMUM, hue)), high)

    def limited_chroma(self, lch):
        """The color's chroma within the min and max. Without a max it may be out of sRGB."""
        lightness, chroma, hue = lch
        low, high = self.parts(hue)
        if low <= 0.0 and high >= 1.0:
            return chroma

        held_chroma = oklab.max_chroma(lightness, hue)
        if high < 1.0:
            chroma = min(chroma, high * held_chroma)

        return max(chroma, low * held_chroma)

    def find(self, end, hue):
        """The index of the key of this hue, or None."""
        gaps = [(abs(limits.signed_turn(key.hue - hue)), index)
                for index, key in enumerate(self.sets[end])]
        gap, nearest = min(gaps, default=(360.0, None))

        return nearest if gap <= SAME_KEY else None

    def set_at(self, end, hue, part):
        """Set the key of this hue, or add one."""
        index = self.find(end, hue)
        if index is None:
            self.sets[end].append(Key(hue % 360.0, NO_KEY.clamped(part)))
        else:
            self.set_part(end, index, part)

    def set_part(self, end, index, part):
        self.sets[end][index] = self.sets[end][index]._replace(part=NO_KEY.clamped(part))

    def set_hue(self, end, index, hue):
        self.sets[end][index] = self.sets[end][index]._replace(hue=hue % 360.0)

    def remove(self, end, index):
        del self.sets[end][index]

    def clear(self):
        self.sets = {end: [] for end in limits.ENDS}

    def dump(self):
        return {**{SAVED_NAMES[end]: keys for end, keys in self.sets.items()},
                "curve": self.curve}

    @classmethod
    def load(cls, saved):
        """Saved keys, or none if they are missing or damaged."""
        keys = cls()
        try:
            sets = {end: [Key(float(hue) % 360.0, NO_KEY.clamped(float(part)))
                          for hue, part in saved[name]]
                    for end, name in SAVED_NAMES.items()}
            if saved["curve"] in CURVES:
                keys.sets, keys.curve = sets, saved["curve"]
        except (ValueError, KeyError, TypeError):
            return cls()

        return keys
