"""The colors passed around, and what their channels and Krita's two slots are called."""
import typing

LIGHTNESS, CHROMA, HUE = "L", "C", "h"
CHANNELS = (LIGHTNESS, CHROMA, HUE)
FIELDS = {LIGHTNESS: "lightness", CHROMA: "chroma", HUE: "hue"}

FOREGROUND, BACKGROUND = "fg", "bg"
SLOTS = (FOREGROUND, BACKGROUND)

READING_GAP = 1.5 / 255     # Krita rounds: two readings of one color differ by up to this


class Lch(typing.NamedTuple):
    """OKLCH: lightness 0..1, hue in degrees. Also an offset between two such colors."""
    lightness: float
    chroma: float
    hue: float

    def channel(self, channel):
        return getattr(self, FIELDS[channel])

    def with_channel(self, channel, value):
        return self._replace(**{FIELDS[channel]: value})


class Rgb(typing.NamedTuple):
    """sRGB, or linear sRGB, 0..1."""
    red: float
    green: float
    blue: float


BLACK, WHITE = Rgb(0.0, 0.0, 0.0), Rgb(1.0, 1.0, 1.0)


def other_slot(slot):
    return BACKGROUND if slot == FOREGROUND else FOREGROUND


def is_near(first, second):
    """Whether two sRGB readings can be the same color."""
    return max(abs(one - two) for one, two in zip(first, second)) <= READING_GAP
