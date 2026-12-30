"""Colors shared by the tests."""
from colorz import color, oklab

LIT = color.Lch(0.75, 0.10, 60.0)
DARK = color.Lch(0.5, 0.05, 90.0)
GREEN = color.Lch(0.6, 0.05, 142.0)


def as_read(lch):
    """As Krita gives it back: rounded to 8 bits."""
    return color.Rgb(*(round(value * 255) / 255 for value in oklab.oklch_to_srgb(lch)))
