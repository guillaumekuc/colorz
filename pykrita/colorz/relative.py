"""Relative color: one of Krita's two colors defined from the other, per OKLCH channel:
an offset (base + delta), or for L and C a scale (base x factor), or for h a shift
toward a target hue (away from it if negative), whichever way around that is from the base.

No Krita or Qt here, so it is tested like oklab.py. Colors are (L, C, h) with L in
0..1 and h in degrees; "rgb" is sRGB 0..1; a slot is "fg" or "bg".

Krita always paints with the foreground, and X swaps the two colors themselves. So
Pair remembers which slot holds the base, and works out from each new reading
whether the colors were swapped, reset or changed.
"""
import json
import math

try:
    from . import oklab
    from .keys import Keys
except ImportError:         # tests import this file on its own
    import oklab
    from keys import Keys

NEAR = 1.5 / 255            # two readings of the same color
NO_LIMITS = {"L": (0.0, 1.0), "h": (0.0, 360.0)}     # C has keys instead, see keys.py
NO_BASE = 1e-3              # an L or C of the base too small to scale from
MAX_FACTOR = 10.0
SAME_HUE = 0.5              # degrees
BLACK, WHITE = (0.0, 0.0, 0.0), (1.0, 1.0, 1.0)


def other(slot):
    return "bg" if slot == "fg" else "fg"


def near(a, b):
    return max(abs(x - y) for x, y in zip(a, b)) <= NEAR


def _fitted(L, C, h):
    """sRGB of a color, its chroma lowered to fit."""
    return oklab.oklch_to_srgb(L, min(C, oklab.max_chroma(L, h)), h)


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
    """The offset and the limits: one for the whole app. The min/max of L and the chroma
    keys are shared by both colors, linked or not: the relative color never passes them, any
    other color may (outside_range() tells). The min/max of h is for the relative color only."""

    def __init__(self):
        self.on = False
        self.base_slot = "fg"               # where the base was last, for the next session
        self.start_slot = "fg"              # where it was when linked, for other windows
        self.offset = (0.0, 0.0, 0.0)       # as typed or picked, never read back
        self.scaled = frozenset()           # channels ("L", "C") whose offset is a factor
        self.aimed = False                  # the hue shifts toward the target, not by an offset
        self.target = None                  # that hue, kept while not aimed; None: never set
        self.limits = dict(NO_LIMITS)       # min/max of L and h
        self.keys = Keys()                  # min/max of C, per hue

    def limited(self, lch):
        """Within the limits: L and h first, then the chroma keys at the hue it lands on."""
        L, C, h = lch
        l0, l1 = self.limits["L"]
        L, h = min(l1, max(l0, L)), limit_hue(h, *self.limits["h"])
        return L, self.keys.limited(L, C, h), h

    def _applied(self, base):
        """The base with the offset or factor of each channel, before the limits."""
        L, C = (b * d if k in self.scaled else b + d
                for k, b, d in zip("LC", base, self.offset))
        return L, C, base[2] + self._turn(base[2])

    def _turn(self, h):
        """Degrees the hue h turns by. When aimed, toward the target by the shorter way
        and never past it, so a hue near the target turns less. A negative amount turns
        away from the target, never past the hue opposite it."""
        amount = self.offset[2]
        if not self.aimed:
            return amount
        way = wrap(self.target - h)
        amount = max(abs(way) - 180.0, min(abs(way), amount))
        return amount * math.copysign(1.0, way)

    def _between(self, kind, base, value):
        """The offset or factor that leads from one channel of the base to value. Nothing
        scales up from 0 (C of a grey, L of black): the factor stays as it is there."""
        i = "LCh".index(kind)
        if kind in self.scaled:
            if base[i] < NO_BASE:
                return self.offset[i]
            return min(MAX_FACTOR, max(0.0, value / base[i]))
        if kind != "h":
            return value - base[i]
        if not self.aimed:
            return wrap(value - base[i])
        # Within reach: from the target (last) back through the base to the hue opposite the
        # target (first, negative). Any other hue stands for the nearer of these two ends. At
        # an end, an amount that already leads there stays.
        way = wrap(self.target - base[i])
        first, last = abs(way) - 180.0, abs(way)
        amount = (value - base[i]) * math.copysign(1.0, way) % 360.0
        if amount > last:
            amount = max(first, amount - 360.0) if amount - last > 90.0 else last
        stays = (last - amount < SAME_HUE and self.offset[i] >= last
                 or amount - first < SAME_HUE and self.offset[i] <= first)
        return self.offset[i] if stays else amount

    def set_scaled(self, base, kind, on):
        """Define L or C as a factor of the base, or as an offset again. The relative color
        does not move, unless the base has nothing to scale (factor 1)."""
        if kind not in ("L", "C") or on == (kind in self.scaled):
            return
        i = "LCh".index(kind)
        value = self._applied(base)[i]
        self.scaled = self.scaled ^ {kind}
        self.set_channel(kind, 1.0 if on else 0.0)
        self.set_channel(kind, self._between(kind, base, value))

    def set_aimed(self, base, on):
        """Shift the hue toward the target, or by an offset again. The turn stays: one that
        leads away from the target becomes a negative amount. The first target is the hue
        the color has now, so nothing moves until it is set."""
        if on == self.aimed:
            return
        turn = self._turn(base[2])
        if on and self.target is None:
            self.target = (base[2] + turn) % 360.0
            turn = abs(turn)
        elif on:
            turn *= math.copysign(1.0, wrap(self.target - base[2]))
        self.aimed = on
        self.set_channel("h", turn)

    def set_target(self, base, hue):
        """Set the hue to shift toward, which forces the direction. The amount stays, so
        a color stopped at the target goes on when the target moves away. An offset
        becomes a shift toward the target, never away from it."""
        self.target = hue % 360.0
        if not self.aimed:
            self.aimed = True
            self.set_channel("h", abs(self.offset[2]))

    def reset_default(self):
        """The offset from black to white. Black has no lightness to scale: L is an offset."""
        self.scaled = self.scaled - {"L"}
        self.offset = (1.0, 1.0 if "C" in self.scaled else 0.0, 0.0)

    def asked(self, base):
        """The relative color within the limits; the chroma may be out of sRGB."""
        return self.limited(self._applied(base))

    def result(self, base):
        """The relative color: asked(), with only the chroma lowered to fit sRGB."""
        L, C, h = self.asked(base)
        return L, min(C, oklab.max_chroma(L, h)), h

    def take(self, base, picked):
        """Store a picked color, kept within the limits, as the offset from base."""
        self._take_exact(base, self.limited(picked))

    def _take_exact(self, base, color):
        self.offset = tuple(self._between(k, base, v) for k, v in zip("LCh", color))

    def take_channel(self, base, kind, value):
        """Store one picked channel; the other two offsets stay exact, even where the
        limits or the gamut hide part of them."""
        picked = list(self.asked(base))
        i = "LCh".index(kind)
        picked[i] = value
        self.set_channel(kind, self._between(kind, base, self.limited(picked)[i]))

    def set_channel(self, kind, delta):
        """Set one channel of the offset (its factor if scaled), as typed."""
        i = "LCh".index(kind)
        self.offset = self.offset[:i] + (delta,) + self.offset[i + 1:]

    def set_limit(self, kind, end, value):
        """Set the min (end 0) or max (end 1) of L or h. The offset is untouched, so the
        color comes back when the limit goes. L: a min above the max moves the max with it,
        and the reverse; hue limits may cross 0."""
        limits = list(self.limits[kind])
        limits[end] = value
        if kind != "h" and limits[0] > limits[1]:
            limits[1 - end] = value
        self.limits[kind] = tuple(limits)

    def end_beside(self, kind, value, color):
        """Which limit a value stands for, seen from the color: the min (0) below it, the
        max (1) above. When the hue limits cross 0, by the shorter way around."""
        gap = value - color
        if kind == "h" and self.limits["h"][0] > self.limits["h"][1]:
            gap = wrap(gap)
        return 0 if gap < 0 else 1

    def clear_limits(self, kind):
        self.limits[kind] = NO_LIMITS[kind]

    def outside(self, kind):
        """The ranges of L or h its limits rule out, as (from, to) pairs."""
        lo, hi = self.limits[kind]
        first, last = NO_LIMITS[kind]
        if kind == "h" and lo > hi:         # the allowed arc crosses 0
            return [(hi, lo)]
        return [(a, b) for a, b in ((first, lo), (hi, last)) if b > a]

    def outside_range(self, lch):
        """Which of L and C pass the shared min or max: (channel, value, limit, end) each,
        end 0 for the min and 1 for the max. Not by less than two readings of one color
        differ."""
        L, C, h = lch
        lo, hi = self.limits["L"]
        out = []
        for kind, value, limit in (("L", L, min(hi, max(lo, L))), ("C", C, self.keys.limited(L, C, h))):
            kept = (limit, C, h) if kind == "L" else (L, limit, h)
            if limit != value and not near(_fitted(*kept), _fitted(L, C, h)):
                out.append((kind, value, limit, 0 if value < limit else 1))
        return out

    def start(self, base, relative, base_slot):
        """Link two colors as they are: the offset is their difference, even where the
        shared limits then hold the relative color back. No hue limits. A channel stays
        scaled, and the hue aimed, if that can lead from one color to the other."""
        self.on = True
        self.base_slot = self.start_slot = base_slot
        self.clear_limits("h")
        self._take_exact(base, relative)
        reached = self._applied(base)
        self.scaled = frozenset(k for k in self.scaled
                                if abs(reached["LCh".index(k)] - relative["LCh".index(k)]) < NO_BASE)
        if abs(wrap(reached[2] - relative[2])) >= NO_BASE:
            self.aimed = False
        self._take_exact(base, relative)

    def dumps(self):
        return json.dumps({"on": self.on, "base": self.base_slot, "start": self.start_slot,
                           "offset": self.offset, "scaled": sorted(self.scaled),
                           "aimed": self.aimed, "target": self.target,
                           "limits": self.limits, "keys": self.keys.dump()})

    @classmethod
    def loads(cls, text):
        """Saved link, or a new one (off) if the text is missing or damaged."""
        link = cls()
        try:
            d = json.loads(text)
            offset = tuple(float(v) for v in d["offset"])
            limits = {k: (float(d["limits"][k][0]), float(d["limits"][k][1])) for k in "Lh"}
            start = d.get("start", "fg")    # these four: not in links saved by older versions
            scaled = frozenset(d.get("scaled", ()))
            target = d.get("target")
            target = None if target is None else float(target) % 360.0
            if not scaled <= {"L", "C"}:
                return link
            if len(offset) != 3 or d["base"] not in ("fg", "bg") or start not in ("fg", "bg"):
                return link
            link.offset, link.scaled, link.limits = offset, scaled, limits
            link.target, link.aimed = target, bool(d.get("aimed")) and target is not None
            link.base_slot, link.start_slot, link.on = d["base"], start, bool(d["on"])
            link.keys = Keys.load(d.get("keys"))    # not in older links, whose C min/max is dropped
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
            link.reset_default()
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
