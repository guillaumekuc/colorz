"""Chroma keys: how strong each hue may get, for both colors.

A key is a hue (degrees) and a part (0..1) of the chroma sRGB holds at a lightness and
hue. Max keys and min keys are two separate sets. No key: no limit. One key: the same part
for every hue. More: each hue takes a value between those of its two neighbours around the
circle, flat at each key and never past its value.

No Krita or Qt here, so it is tested like oklab.py.
"""
import math

try:
    from . import oklab
except ImportError:         # tests import this file on its own
    import oklab

MIN, MAX = 0, 1             # the two sets, numbered as the ends of a limit
NO_KEY = (0.0, 1.0)         # the min and max of a hue without keys
ROUND = "round"
CURVES = (ROUND, "1", "2", "3")     # between keys: round, or smooth and low for longer
ROUND_SHIFT = 0.05          # 1/part has no value at 0
SAME_KEY = 3.0              # degrees: a hue this near a key is that key's


def _ease(low, high, t, curve):
    """From low (t = 0) to high (t = 1). Round eases 1/part: around the grey center that is
    an ellipse seen from its focus, so the outline of the keys has no pinch at the low ones."""
    if t <= 0.0 or high - low < 1e-9:       # exact at the keys
        return low
    if t >= 1.0:
        return high
    if curve == ROUND:
        a, b = 1 / (low + ROUND_SHIFT), 1 / (high + ROUND_SHIFT)
        value = 1 / (a + (b - a) * (1 - math.cos(math.pi * t)) / 2) - ROUND_SHIFT
    else:
        value = low + (high - low) * (t * t * (3 - 2 * t)) ** int(curve)
    return min(high, max(low, value))


class Keys:
    def __init__(self):
        self.sets = ([], [])        # min keys, max keys: (hue, part), in no order
        self.curve = ROUND

    def __bool__(self):
        return bool(self.sets[MIN] or self.sets[MAX])

    def state(self):
        """All of it, to compare."""
        return tuple(self.sets[MIN]), tuple(self.sets[MAX]), self.curve

    # --- limits ---------------------------------------------------------------
    def part(self, end, h):
        """The min or max at a hue, as a part of what sRGB holds."""
        keys = sorted(self.sets[end])
        if not keys:
            return NO_KEY[end]
        h %= 360.0
        after = next((i for i, key in enumerate(keys) if key[0] > h), 0)
        (h0, v0), (h1, v1) = keys[after - 1], keys[after]
        span = (h1 - h0) % 360.0
        if span == 0.0:             # a single key, or all keys at one hue
            return v0
        t = (h - h0) % 360.0 / span
        return _ease(v0, v1, t, self.curve) if v0 <= v1 else _ease(v1, v0, 1 - t, self.curve)

    def parts(self, h):
        """(min, max) at a hue. Where they cross, the max wins."""
        high = self.part(MAX, h)
        return min(high, self.part(MIN, h)), high

    def limited(self, L, C, h):
        """C within the min and max. Without a max here it may be out of sRGB."""
        low, high = self.parts(h)
        if low <= 0.0 and high >= 1.0:
            return C
        holds = oklab.max_chroma(L, h)
        if high < 1.0:
            C = min(C, high * holds)
        return max(C, low * holds)

    # --- editing --------------------------------------------------------------
    def find(self, end, h):
        """The index of the key of this hue, or None."""
        gaps = [(abs((key[0] - h + 180.0) % 360.0 - 180.0), i)
                for i, key in enumerate(self.sets[end])]
        gap, i = min(gaps, default=(360.0, None))
        return i if gap <= SAME_KEY else None

    def set_at(self, end, h, part):
        """Set the key of this hue, or add one."""
        i = self.find(end, h)
        if i is None:
            self.sets[end].append((h % 360.0, min(1.0, max(0.0, part))))
        else:
            self.set_part(end, i, part)

    def set_part(self, end, i, part):
        self.sets[end][i] = (self.sets[end][i][0], min(1.0, max(0.0, part)))

    def set_hue(self, end, i, h):
        self.sets[end][i] = (h % 360.0, self.sets[end][i][1])

    def remove(self, end, i):
        del self.sets[end][i]

    def clear(self):
        self.sets = ([], [])

    # --- saving ---------------------------------------------------------------
    def dump(self):
        return {"min": self.sets[MIN], "max": self.sets[MAX], "curve": self.curve}

    @classmethod
    def load(cls, d):
        """Saved keys, or none if they are missing or damaged."""
        keys = cls()
        try:
            sets = tuple([(float(h) % 360.0, min(1.0, max(0.0, float(part)))) for h, part in d[name]]
                         for name in ("min", "max"))
            if d["curve"] in CURVES:
                keys.sets, keys.curve = sets, d["curve"]
        except (ValueError, KeyError, TypeError):
            pass
        return keys
