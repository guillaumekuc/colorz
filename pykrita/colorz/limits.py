"""Minimum and maximum of a channel, and hues on their circle."""
import typing

from . import color

MINIMUM, MAXIMUM = "minimum", "maximum"
ENDS = (MINIMUM, MAXIMUM)


class Limits(typing.NamedTuple):
    minimum: float
    maximum: float

    def end(self, end):
        return getattr(self, end)

    def with_end(self, end, value):
        return self._replace(**{end: value})

    def clamped(self, value):
        return min(self.maximum, max(self.minimum, value))


# Chroma has keys instead, see keys.py.
NO_LIMITS = {color.LIGHTNESS: Limits(0.0, 1.0), color.HUE: Limits(0.0, 360.0)}


def other_end(end):
    return MAXIMUM if end == MINIMUM else MINIMUM


def signed_turn(degrees):
    """A hue difference by the shorter way around: -180..180."""
    return (degrees + 180.0) % 360.0 - 180.0


def limited_hue(hue, allowed):
    """The hue kept on the arc going up from the minimum to the maximum (it may cross 0),
    else the nearer end."""
    hue %= 360.0
    low, high = allowed
    if high - low >= 360.0 or (hue - low) % 360.0 <= (high - low) % 360.0:
        return hue

    is_low_nearer = abs(signed_turn(hue - low)) <= abs(signed_turn(hue - high))

    return (low if is_low_nearer else high) % 360.0
