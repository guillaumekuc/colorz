"""The two colors of one Krita window while linked.

Krita always paints with the foreground, and X swaps the two colors themselves. So Pair
remembers which slot holds the base, and works out from each new reading whether the colors
were swapped, reset or changed.
"""
from . import color, oklab

SWAPPED = "swap"
RESET = "default"
BASE_CHANGED = "base"
OFFSET_CHANGED = "offset"


class Pair:
    """seen holds the last known sRGB color of each slot; pushed, the last relative color
    sent to Krita, is for the docker."""

    def __init__(self, base_slot, seen, hue_if_grey=0.0):
        self.base_slot = base_slot
        self.seen = seen
        self.pushed = None
        self.set_base(oklab.srgb_to_oklch(seen[base_slot], hue_if_grey))

    @property
    def relative_slot(self):
        return color.other_slot(self.base_slot)

    def set_base(self, base, wanted=None):
        """wanted is the base as asked for, before the shared limits and the gamut."""
        self.base = base
        self.wanted_base = wanted or base

    def read(self, now, link):
        """Take a new reading of Krita's colors. Returns the set of what happened."""
        if not self._changed_slots(now):
            return set()
        if self._is_reset(now):
            self._reset(now, link)
            return {RESET}

        events = set()
        if self._is_swapped(now):
            self.base_slot = self.relative_slot
            self.seen = self._crossed()
            events.add(SWAPPED)
        events |= self._take_changes(now, link)
        self.seen = now

        return events

    def _changed_slots(self, now):
        return [slot for slot in color.SLOTS if not color.is_near(now[slot], self.seen[slot])]

    def _crossed(self):
        return {slot: self.seen[color.other_slot(slot)] for slot in color.SLOTS}

    def _crossed_slots(self, now):
        crossed = self._crossed()

        return [slot for slot in color.SLOTS if color.is_near(now[slot], crossed[slot])]

    def _is_swapped(self, now):
        """One color found in the other slot is enough: between two readings, X can
        come with a pick. A slot that did not change rules a swap out."""
        has_changed_both = len(self._changed_slots(now)) == len(color.SLOTS)

        return has_changed_both and bool(self._crossed_slots(now))

    def _is_reset(self, now):
        """Krita's default colors, unless they are only the two colors swapped."""
        is_default = (color.is_near(now[color.FOREGROUND], color.BLACK)
                      and color.is_near(now[color.BACKGROUND], color.WHITE))

        return is_default and len(self._crossed_slots(now)) < len(color.SLOTS)

    def _reset(self, now, link):
        self.base_slot, self.seen = color.FOREGROUND, now
        self.set_base(color.Lch(0.0, 0.0, self.base.hue))
        link.reset_default()

    def _take_changes(self, now, link):
        events = set()
        changed_slots = self._changed_slots(now)
        relative_hue = link.result(self.base).hue
        if self.base_slot in changed_slots:
            self.set_base(oklab.srgb_to_oklch(now[self.base_slot], self.base.hue))
            events.add(BASE_CHANGED)
        if self.relative_slot in changed_slots:
            link.take(self.base, oklab.srgb_to_oklch(now[self.relative_slot], relative_hue))
            events.add(OFFSET_CHANGED)

        return events
