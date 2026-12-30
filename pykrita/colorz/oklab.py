"""OKLab / OKLCH <-> sRGB, pure Python (Krita ships no numpy).

Matrices from Bjorn Ottosson, "A perceptual color space for image processing",
2020-12-23, https://bottosson.github.io/posts/oklab/
"""
import math

from . import color

CHROMA_MAX = 0.33           # chroma axis of the picker; sRGB peaks near 0.32
ROUNDING = 1e-7             # gamut tolerance on 0..1 channels
GREY_CHROMA = 2e-4          # below it the hue is noise
SEARCH_STEPS = 16
CUSP_STEPS = 32
GOLDEN_RATIO = (math.sqrt(5) - 1) / 2


def _cube_root(value):
    return math.copysign(abs(value) ** (1.0 / 3.0), value)


def _clamped(value):
    return min(1.0, max(0.0, value))


def srgb_to_linear(value):
    if value <= 0.04045:
        return value / 12.92

    return ((value + 0.055) / 1.055) ** 2.4


def linear_to_srgb(value):
    if value <= 0.0031308:
        return 12.92 * value

    return 1.055 * value ** (1.0 / 2.4) - 0.055


def linear_srgb_to_oklab(red, green, blue):
    """(lightness, green-red axis, blue-yellow axis)."""
    long = _cube_root(0.4122214708 * red + 0.5363325363 * green + 0.0514459929 * blue)
    medium = _cube_root(0.2119034982 * red + 0.6806995451 * green + 0.1073969566 * blue)
    short = _cube_root(0.0883024619 * red + 0.2817188376 * green + 0.6299787005 * blue)

    return (0.2104542553 * long + 0.7936177850 * medium - 0.0040720468 * short,
            1.9779984951 * long - 2.4285922050 * medium + 0.4505937099 * short,
            0.0259040371 * long + 0.7827717662 * medium - 0.8086757660 * short)


def oklab_to_linear_srgb(lightness, green_red, blue_yellow):
    """A plain tuple: called thousands of times for each hue shown."""
    long = (lightness + 0.3963377774 * green_red + 0.2158037573 * blue_yellow) ** 3
    medium = (lightness - 0.1055613458 * green_red - 0.0638541728 * blue_yellow) ** 3
    short = (lightness - 0.0894841775 * green_red - 1.2914855480 * blue_yellow) ** 3

    return (+4.0767416621 * long - 3.3077115913 * medium + 0.2309699292 * short,
            -1.2684380046 * long + 2.6097574011 * medium - 0.3413193965 * short,
            -0.0041960863 * long - 0.7034186147 * medium + 1.7076147010 * short)


def oklch_to_linear(lch):
    lightness, chroma, hue = lch
    angle = math.radians(hue)

    return oklab_to_linear_srgb(lightness, chroma * math.cos(angle), chroma * math.sin(angle))


def is_in_gamut(linear):
    return all(-ROUNDING <= value <= 1 + ROUNDING for value in linear)


def oklch_to_srgb(lch):
    """Clamped: check is_in_gamut(oklch_to_linear(lch)) first if that matters."""
    red, green, blue = oklch_to_linear(lch)

    return color.Rgb(_clamped(linear_to_srgb(_clamped(red))),
                     _clamped(linear_to_srgb(_clamped(green))),
                     _clamped(linear_to_srgb(_clamped(blue))))


def srgb_to_oklch(rgb, hue_if_grey=0.0):
    lightness, green_red, blue_yellow = linear_srgb_to_oklab(*map(srgb_to_linear, rgb))
    chroma = math.hypot(green_red, blue_yellow)
    hue = hue_if_grey
    if chroma > GREY_CHROMA:
        hue = math.degrees(math.atan2(blue_yellow, green_red)) % 360.0

    return color.Lch(lightness, chroma, hue)


def max_chroma(lightness, hue):
    """Largest chroma inside sRGB at this lightness and hue (binary search)."""
    if lightness <= 0.0 or lightness >= 1.0:
        return 0.0
    if is_in_gamut(oklch_to_linear((lightness, CHROMA_MAX, hue))):
        return CHROMA_MAX

    inside, outside = 0.0, CHROMA_MAX
    for _step in range(SEARCH_STEPS):
        middle = (inside + outside) / 2
        if is_in_gamut(oklch_to_linear((lightness, middle, hue))):
            inside = middle
        else:
            outside = middle

    return inside


def fitted(lch):
    """The color with only its chroma lowered to fit sRGB."""
    return lch._replace(chroma=min(lch.chroma, max_chroma(lch.lightness, lch.hue)))


def cusp(hue):
    """The most chromatic sRGB color of a hue (golden-section search on the lightness)."""
    low, high = 0.0, 1.0
    lower = high - GOLDEN_RATIO * (high - low)
    upper = low + GOLDEN_RATIO * (high - low)
    lower_chroma, upper_chroma = max_chroma(lower, hue), max_chroma(upper, hue)
    for _step in range(CUSP_STEPS):
        if lower_chroma < upper_chroma:
            low, lower, lower_chroma = lower, upper, upper_chroma
            upper = low + GOLDEN_RATIO * (high - low)
            upper_chroma = max_chroma(upper, hue)
        else:
            high, upper, upper_chroma = upper, lower, lower_chroma
            lower = high - GOLDEN_RATIO * (high - low)
            lower_chroma = max_chroma(lower, hue)
    lightness = (low + high) / 2

    return color.Lch(lightness, max_chroma(lightness, hue), hue)


def nearest_lightness(lch, cusp_lightness):
    """The lightness nearest to the color's where its chroma is still inside sRGB.
    cusp_lightness, that of the hue's cusp, is returned if none holds that much chroma."""
    lightness, chroma, hue = lch
    if max_chroma(lightness, hue) >= chroma:
        return lightness

    outside, inside = lightness, cusp_lightness
    for _step in range(SEARCH_STEPS):
        middle = (outside + inside) / 2
        if max_chroma(middle, hue) >= chroma:
            inside = middle
        else:
            outside = middle

    return inside


def to_hex(rgb):
    return "#" + "".join("%02x" % round(value * 255) for value in rgb)


def css_oklch(lch):
    return "oklch(%.1f%% %.3f %.1f)" % (lch.lightness * 100, lch.chroma, lch.hue)


def parse(text, hue_if_grey=0.0):
    """'#rrggbb', '#rgb' or 'oklch(L% C h)' / 'oklch(L C h)' -> color, or None."""
    text = text.strip().lower()
    try:
        if text.startswith("oklch(") and text.endswith(")"):
            return _parse_oklch(text[len("oklch("):-1])

        return srgb_to_oklch(_parse_hex(text.lstrip("#")), hue_if_grey)
    except ValueError:
        return None


def _parse_oklch(values):
    lightness, chroma, hue, *_alpha = values.replace(",", " ").replace("/", " ").split()
    unit = 100 if lightness.endswith("%") else 1

    return color.Lch(_clamped(float(lightness.rstrip("%")) / unit),
                     max(0.0, float(chroma)),
                     float(hue.rstrip("deg")) % 360)


def _parse_hex(digits):
    if len(digits) == 3:
        digits = "".join(digit * 2 for digit in digits)
    if len(digits) != 6:
        raise ValueError(digits)

    return color.Rgb(*(int(digits[start:start + 2], 16) / 255 for start in (0, 2, 4)))
