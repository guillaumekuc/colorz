"""Relative color: one of Krita's two colors defined as an OKLCH offset from the other.

No Krita or Qt here, so it is tested like oklab.py. Colors are (L, C, h) with L in
0..1 and h in degrees; "rgb" is sRGB 0..1; a slot is "fg" or "bg".

Krita always paints with the foreground, and X swaps the two colors themselves. So
Pair remembers which slot holds the base, and works out from each new reading
whether the colors were swapped, reset or changed.
"""
import json

try:
    from . import oklab
except ImportError:         # tests import this file on its own
    import oklab

NEAR = 1.5 / 255            # two readings of the same color
NO_LIMITS = {"L": (0.0, 1.0), "C": (0.0, oklab.C_MAX), "h": (0.0, 360.0)}
BLACK, WHITE = (0.0, 0.0, 0.0), (1.0, 1.0, 1.0)


def other(slot):
    return "bg" if slot == "fg" else "fg"


def near(a, b):
    return max(abs(x - y) for x, y in zip(a, b)) <= NEAR


def wrap(degrees):
    """Hue difference as -180..180."""
    return (degrees + 180.0) % 360.0 - 180.0


def limit_hue(h, lo, hi):
    """h kept on the arc going up from lo to hi (it may cross 0), else the nearer end."""
    h %= 360.0
    if hi - lo >= 360.0 or (h - lo) % 360.0 <= (hi - lo) % 360.0:
        return h
    return (lo if abs(wrap(h - lo)) <= abs(wrap(h - hi)) else hi) % 360.0


class Link:
    """The offset and its limits: one for the whole app."""

    def __init__(self):
        self.on = False
        self.base_slot = "fg"               # where the base was last, for the next session
        self.start_slot = "fg"              # where it was when linked, for other windows
        self.offset = (0.0, 0.0, 0.0)       # as typed or picked, never read back
        self.limits = dict(NO_LIMITS)       # min/max of the result, per channel

    def limited(self, lch):
        L, C, h = lch
        (l0, l1), (c0, c1) = self.limits["L"], self.limits["C"]
        return (min(l1, max(l0, L)), min(c1, max(c0, C)), limit_hue(h, *self.limits["h"]))

    def asked(self, base):
        """Base + offset within the limits; the chroma may be out of sRGB."""
        return self.limited(tuple(b + d for b, d in zip(base, self.offset)))

    def result(self, base):
        """The relative color: asked(), with only the chroma lowered to fit sRGB."""
        L, C, h = self.asked(base)
        return L, min(C, oklab.max_chroma(L, h)), h

    def take(self, base, picked):
        """Store a picked color as the offset from base."""
        L, C, h = self.limited(picked)
        self.offset = (L - base[0], C - base[1], wrap(h - base[2]))

    def take_channel(self, base, kind, value):
        """Store one picked channel; the other two offsets stay exact, even where the
        limits or the gamut hide part of them."""
        picked = list(self.asked(base))
        i = "LCh".index(kind)
        picked[i] = value
        delta = self.limited(picked)[i] - base[i]
        self.set_channel(kind, wrap(delta) if kind == "h" else delta)

    def set_channel(self, kind, delta):
        """Set one channel of the offset, as typed."""
        i = "LCh".index(kind)
        self.offset = self.offset[:i] + (delta,) + self.offset[i + 1:]

    def set_limit(self, kind, end, value):
        """Set the min (end 0) or max (end 1) of one channel. The offset is untouched, so
        the color comes back when the limit goes. L and C: a min above the max moves the
        max with it, and the reverse; hue limits may cross 0."""
        limits = list(self.limits[kind])
        limits[end] = value
        if kind != "h" and limits[0] > limits[1]:
            limits[1 - end] = value
        self.limits[kind] = tuple(limits)

    def end_beside(self, kind, value, color):
        """Which limit a value stands for, seen from the color: the min (0) below it, the
        max (1) above. When the hue limits cross 0, by the shorter way around."""
        lo, hi = self.limits[kind]
        gap = value - color
        if kind == "h" and lo > hi:
            gap = wrap(gap)
        return 0 if gap < 0 else 1

    def clear_limits(self, kind):
        self.limits[kind] = NO_LIMITS[kind]

    def outside(self, kind):
        """The ranges of a channel its limits rule out, as (from, to) pairs."""
        lo, hi = self.limits[kind]
        first, last = NO_LIMITS[kind]
        if kind == "h" and lo > hi:         # the allowed arc crosses 0
            return [(hi, lo)]
        return [(a, b) for a, b in ((first, lo), (hi, last)) if b > a]

    def start(self, base, relative, base_slot):
        """Link two colors as they are: the offset is their difference, no limits."""
        self.on = True
        self.base_slot = self.start_slot = base_slot
        self.limits = dict(NO_LIMITS)
        self.take(base, relative)

    def dumps(self):
        return json.dumps({"on": self.on, "base": self.base_slot, "start": self.start_slot,
                           "offset": self.offset, "limits": self.limits})

    @classmethod
    def loads(cls, text):
        """Saved link, or a new one (off) if the text is missing or damaged."""
        link = cls()
        try:
            d = json.loads(text)
            offset = tuple(float(v) for v in d["offset"])
            limits = {k: (float(d["limits"][k][0]), float(d["limits"][k][1])) for k in "LCh"}
            start = d.get("start", "fg")    # not in links saved by older versions
            if len(offset) != 3 or d["base"] not in ("fg", "bg") or start not in ("fg", "bg"):
                return link
            link.offset, link.limits = offset, limits
            link.base_slot, link.start_slot, link.on = d["base"], start, bool(d["on"])
        except (ValueError, KeyError, TypeError, IndexError):
            pass
        return link


class Pair:
    """The two colors of one Krita window while linked."""

    def __init__(self, base_slot, fg, bg, hue_if_grey=0.0):
        self.base_slot = base_slot
        self.seen = {"fg": fg, "bg": bg}    # last known colors in Krita
        self.pushed = None                  # last relative color sent, for the docker
        self.base = oklab.srgb_to_oklch(*self.seen[base_slot], hue_if_grey=hue_if_grey)

    @property
    def relative_slot(self):
        return other(self.base_slot)

    def read(self, fg, bg, link):
        """Take a new reading of Krita's colors. Returns what happened: None, or a set
        of "swap", "default", "base" (base changed), "offset" (relative changed)."""
        same_fg, same_bg = near(fg, self.seen["fg"]), near(bg, self.seen["bg"])
        if same_fg and same_bg:
            return None
        crossed_fg, crossed_bg = near(fg, self.seen["bg"]), near(bg, self.seen["fg"])
        now = {"fg": fg, "bg": bg}

        if not (crossed_fg and crossed_bg) and near(fg, BLACK) and near(bg, WHITE):
            self.base_slot, self.seen = "fg", now
            self.base = (0.0, 0.0, self.base[2])
            link.offset = (1.0, 0.0, 0.0)
            return {"default"}

        events = set()
        # One color found in the other slot is enough: between two readings, X can
        # come with a pick. A slot that did not change rules a swap out.
        if (crossed_fg or crossed_bg) and not (same_fg or same_bg):
            self.base_slot = other(self.base_slot)
            self.seen = {"fg": self.seen["bg"], "bg": self.seen["fg"]}
            events.add("swap")
        base_rgb, rel_rgb = now[self.base_slot], now[self.relative_slot]
        base_changed = not near(base_rgb, self.seen[self.base_slot])
        rel_changed = not near(rel_rgb, self.seen[self.relative_slot])
        rel_hue = link.result(self.base)[2]
        if base_changed:
            self.base = oklab.srgb_to_oklch(*base_rgb, hue_if_grey=self.base[2])
            events.add("base")
        if rel_changed:
            link.take(self.base, oklab.srgb_to_oklch(*rel_rgb, hue_if_grey=rel_hue))
            events.add("offset")
        self.seen = now
        return events
