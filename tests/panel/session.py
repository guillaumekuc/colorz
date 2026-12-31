"""The recorded session: every feature of the docker, one step after the other."""
import math

from PyQt5 import QtWidgets

from . import driver, fake_krita

SLIDER_MIDDLE = 9
CHROMA_MAX = 0.33       # at the C slider's right end
LINK_MARK = (40, 6)
FOREGROUND_SPOT = (6, 20)
BACKGROUND_SPOT = (40, 40)
WARNING_SPOT = (5, 40)


def ring_spot(user, angle, depth):
    """A point of the wheel, depth pixels inside its widest circle."""
    middle_left, middle_top = user.wheel.width() / 2, user.wheel.height() / 2
    radius = min(middle_left, middle_top) - 2 - depth
    turn = math.radians(angle)

    return (round(middle_left + radius * math.cos(turn)),
            round(middle_top - radius * math.sin(turn)))


def slider_spot(user, channel, share):
    return round((user.sliders[channel].width() - 1) * share), SLIDER_MIDDLE


def held_share(user):
    """Where the C slider's colors end: the chroma sRGB holds, from the field's tooltip."""
    return float(user.fields["C"].toolTip().split()[-1]) / CHROMA_MAX


def pick(user):
    user.note("start")
    user.wait()
    user.note("krita's colors read")
    left, top = middle = user.wheel.width() // 2, user.wheel.height() // 2
    user.click(user.wheel, middle)
    user.note("triangle")
    beside = left + 30, top + 25
    user.drag(user.wheel, [middle, beside], driver.SHIFT)
    user.note("triangle, lightness kept")
    user.drag(user.wheel, [beside, middle, (left, top - 60)], driver.CTRL)
    user.note("triangle, chroma kept")
    user.press(user.wheel, middle)
    user.move(user.wheel, beside, driver.SHIFT)
    user.move(user.wheel, (left + 90, top + 200), driver.CTRL)
    user.move(user.wheel, (2, 2))
    user.release(user.wheel, (2, 2))
    user.note("triangle, keys changed on the way")
    user.drag(user.wheel, [ring_spot(user, 30, 5), ring_spot(user, 100, 5), ring_spot(user, 200, 9)])
    user.note("ring")
    for channel, shares in (("L", (0.2, 0.65)), ("C", (0.1, 0.9)), ("h", (0.9, 1.2)), ("h", (0.5, 0.31))):
        user.drag(user.sliders[channel], [slider_spot(user, channel, share) for share in shares])
        user.note("slider %s to %s" % (channel, shares[-1]))
    for channel, value in (("L", 40.0), ("C", 0.09), ("h", 300.0), ("L", 100.0), ("L", 55.0)):
        user.fields[channel].setValue(value)
        user.note("field %s %s" % (channel, value))


def follow_krita(user):
    user.set_krita_colors("#c08040", "#204060")
    user.wait()
    user.note("both colors set in krita")
    user.set_krita_colors("#808080")
    user.wait()
    user.note("grey keeps the hue")
    user.click(user.swatch, BACKGROUND_SPOT)
    user.note("background active")
    user.click(user.swatch, (20, 20))
    user.click(user.sliders["L"], slider_spot(user, "L", 0.7))
    user.note("background picked")
    user.click(user.swatch, FOREGROUND_SPOT)
    user.krita.window.view.has_canvas = False
    user.click(user.swatch, BACKGROUND_SPOT)
    user.click(user.sliders["C"], slider_spot(user, "C", 0.2))
    user.wait()
    user.note("no canvas")
    user.krita.window.view.has_canvas = True
    user.wait()
    user.note("canvas back")
    window, user.krita.window = user.krita.window, None
    user.wait()
    user.click(user.sliders["h"], slider_spot(user, "h", 0.4))
    user.krita.window = window
    user.note("no window")


def limits(user):
    user.set_krita_colors("#c08040", "#30507a")
    user.click(user.swatch, FOREGROUND_SPOT)
    user.wait()
    user.note("before the limits")
    lightness, hue = user.sliders["L"], user.sliders["h"]
    user.drag(lightness, [slider_spot(user, "L", 0.3), slider_spot(user, "L", 0.45)], driver.SHIFT)
    user.note("minimum lightness")
    user.drag(lightness, [slider_spot(user, "L", 0.8), slider_spot(user, "L", 0.62)], driver.SHIFT)
    user.wait()
    user.note("maximum lightness")
    user.hover(lightness, slider_spot(user, "L", 0.45))
    user.note("over a limit")
    beside, middle = slider_spot(user, "L", 0.45)
    for gap in (-6, -4, 4, 6):
        user.hover(lightness, (beside + gap, middle))
        user.note("%d pixels beside a limit" % gap)
    user.hover(lightness, slider_spot(user, "L", 0.1))
    user.tip(user.swatch, WARNING_SPOT)
    user.tip(user.swatch, BACKGROUND_SPOT)
    user.note("warning read")
    user.drag(lightness, [slider_spot(user, "L", 0.45), slider_spot(user, "L", 0.9),
                          slider_spot(user, "L", 0.62)])
    user.note("minimum pushed the maximum, then met it")
    user.drag(lightness, [slider_spot(user, "L", 0.63), slider_spot(user, "L", 0.7)])
    user.note("the upper of two limits in one place")
    user.menu(lightness, slider_spot(user, "L", 0.5), "Set minimum")
    user.note("minimum from the menu")
    user.menu(lightness, slider_spot(user, "L", 0.9), "Set maximum")
    user.menu(hue, slider_spot(user, "h", 0.9), "Set maximum")
    user.menu(lightness, slider_spot(user, "L", 0.9))
    user.note("maximum from the menu, no menu for the hue")
    user.drag(hue, [slider_spot(user, "h", 0.2), slider_spot(user, "h", 0.3)], driver.SHIFT)
    user.note("no hue limits without a link")
    user.menu(lightness, slider_spot(user, "L", 0.5), "Clear")
    user.note("limits cleared")


def chroma_keys(user):
    chroma = user.sliders["C"]
    user.drag(chroma, [slider_spot(user, "C", 0.5), slider_spot(user, "C", 0.4)], driver.SHIFT)
    user.wait()
    user.note("maximum key")
    user.menu(chroma, slider_spot(user, "C", 0.05), "Set minimum key")
    user.note("minimum key")
    user.menu(chroma, slider_spot(user, "C", 0.9))
    user.fields["h"].setValue(200.0)
    user.menu(chroma, slider_spot(user, "C", 0.1), "Set maximum key")
    user.note("second maximum key")
    user.click(chroma, slider_spot(user, "C", 0.35))
    user.tip(user.swatch, WARNING_SPOT)
    user.note("a pick stops at the keys")
    user.hover(chroma, slider_spot(user, "C", 0.1))
    user.drag(chroma, [slider_spot(user, "C", 0.1), slider_spot(user, "C", 0.2)])
    user.note("key line dragged")
    user.fields["L"].setValue(100.0)
    user.menu(chroma, slider_spot(user, "C", 0.3), "Set maximum key")
    user.note("no key on white")
    user.fields["L"].setValue(60.0)

    second_key = ring_spot(user, 180 + 29.2 - 200, 4)
    user.tip(user.wheel, second_key)
    user.tip(user.wheel, (user.wheel.width() // 2, 60))
    user.drag(user.wheel, [second_key, ring_spot(user, 40, 4), ring_spot(user, 80, 4)])
    user.note("key dragged around the ring")
    moved_key = ring_spot(user, 80, 4)
    user.hover(user.wheel, moved_key)
    user.note("over a key")
    user.hover(user.wheel, (user.wheel.width() // 2, user.wheel.height() // 2))
    user.fields["h"].setValue(250.0)
    user.note("away from the key")
    across, down = moved_key
    user.press(user.wheel, moved_key)
    user.move(user.wheel, (across + 1, down + 1))
    user.release(user.wheel, moved_key)
    user.note("key clicked: its exact hue")
    user.menu(chroma, slider_spot(user, "C", 0.9), "Set maximum key")
    user.note("key at 100%")
    edge = slider_spot(user, "C", held_share(user))
    user.drag(chroma, [edge, slider_spot(user, "C", 0.15)])
    user.note("key at 100% dragged down on the slider")
    user.menu(user.wheel, moved_key, "Max chroma", (35.0, True))
    user.note("key typed")
    user.menu(user.wheel, moved_key, "Max chroma", (90.0, False))
    user.menu(user.wheel, moved_key)
    user.menu(user.wheel, (user.wheel.width() // 2, user.wheel.height() // 2), "Delete")
    user.note("dialog and menu left, no menu in the triangle")
    user.menu(user.wheel, moved_key, "Delete")
    user.note("key deleted")
    user.menu(chroma, slider_spot(user, "C", 0.1), "Set maximum key")
    hue = user.fields["h"].value()
    user.click(user.wheel, ring_spot(user, 180 + 29.2 - hue, 4), driver.CTRL)
    user.wait()
    user.note("key deleted with ctrl-click")


def shared_limits(user):
    """What is picked here stays inside, a color set elsewhere in Krita does not have to."""
    lightness, chroma = user.sliders["L"], user.sliders["C"]
    user.set_krita_colors("#c08040")
    user.wait()
    user.menu(chroma, slider_spot(user, "C", 0.15), "Set maximum key")
    user.menu(lightness, slider_spot(user, "L", 0.5), "Set minimum")
    user.note("the color is pulled inside new limits")
    user.click(user.wheel, (user.wheel.width() // 2 + 60, user.wheel.height() // 2 + 10))
    user.drag(lightness, [slider_spot(user, "L", 0.6), slider_spot(user, "L", 0.1)])
    user.fields["L"].setValue(20.0)
    user.note("picks and typed numbers stop at the limits")
    user.set_krita_colors("#a01010")
    user.wait()
    user.note("a color set elsewhere is left outside")
    user.tip(user.swatch, WARNING_SPOT)
    user.note("with the warning")
    user.click(user.sliders["h"], slider_spot(user, "h", 0.2))
    user.note("the next pick is inside")
    user.set_krita_colors("#a01010")
    user.click(user.swatch, BACKGROUND_SPOT)
    user.click(user.swatch, LINK_MARK)
    user.wait()
    user.note("linked to a base outside")
    user.fields["h"].setValue(20.0)
    user.note("an offset leaves the base outside")
    user.drag(lightness, [slider_spot(user, "L", 0.5), slider_spot(user, "L", 0.55)])
    user.note("a limit moved pulls the base in")
    user.click(user.swatch, LINK_MARK)
    user.menu(lightness, slider_spot(user, "L", 0.5), "Clear")
    user.menu(chroma, slider_spot(user, "C", 0.5), "Delete all")
    user.click(user.swatch, FOREGROUND_SPOT)
    user.set_krita_colors("#c08040", "#30507a")
    user.wait()
    user.note("limits and keys cleared")


def link(user):
    user.click(user.swatch, BACKGROUND_SPOT)
    user.click(user.swatch, LINK_MARK)
    user.wait()
    user.note("linked")
    user.set_krita_colors("#a0b060")
    user.wait()
    user.note("base changed")
    view = user.krita.window.view
    user.set_krita_colors(view.background.color.name(), view.foreground.color.name())
    user.wait()
    user.note("swapped")
    user.click(user.swatch, FOREGROUND_SPOT)
    user.note("relative color active")
    user.click(user.wheel, (user.wheel.width() // 2 + 20, user.wheel.height() // 2))
    user.note("relative color picked in the triangle")
    user.drag(user.wheel, [ring_spot(user, 60, 14), ring_spot(user, 90, 14)])
    user.note("relative color picked on the ring")
    for channel in "LC":
        user.click(user.sliders[channel], slider_spot(user, channel, 0.3))
        user.click(user.labels[channel], (3, 3))
        user.note("scaled " + channel)
        user.fields[channel].setValue(0.8)
        user.note("factor typed " + channel)
    user.click(user.labels["L"], (3, 3))
    user.note("lightness added again")
    user.drag(user.sliders["h"], [slider_spot(user, "h", 0.2), slider_spot(user, "h", 0.3)], driver.SHIFT)
    user.menu(user.sliders["h"], slider_spot(user, "h", 0.8), "Set maximum")
    user.note("hue limits")
    user.menu(user.sliders["h"], slider_spot(user, "h", 0.8), "Clear")
    user.click(user.labels["h"], (3, 3))
    user.note("aimed")
    user.menu(user.sliders["h"], slider_spot(user, "h", 0.6), "Shift toward")
    user.fields["h"].setValue(25.0)
    user.note("target from the menu")
    user.hover(user.sliders["h"], slider_spot(user, "h", 0.6))
    user.drag(user.sliders["h"], [slider_spot(user, "h", 0.6), slider_spot(user, "h", 0.1)])
    user.fields["h"].setValue(-25.0)
    user.wait()
    user.note("target dragged, shifted away")
    for time in ("once", "again"):
        user.set_krita_colors(foreground="#ff00ff")
        user.wait()
        user.note("a color the link cannot give is set back " + time)


def offset_popup(user):
    user.double_click(user.swatch, FOREGROUND_SPOT)
    popup, fields = user.popup()
    for field, value in zip(fields, (12.5, 20.0, 80.0, 1.25, -40.0, 30.0, 300.0, 210.0)):
        field.setValue(value)
        user.note("popup field %s" % value)
    popup.close()
    user.click(user.labels["h"], (3, 3))
    user.click(user.labels["C"], (3, 3))
    user.double_click(user.swatch, FOREGROUND_SPOT)
    popup, _fields = user.popup()
    popup.close()
    user.note("plain offsets")


def typing(user):
    user.set_krita_colors("#c08040", "#606a70")
    user.click(user.swatch, FOREGROUND_SPOT)
    user.wait()
    for channel, text in (("C", "0.05"), ("C", "0,08"), ("h", "-10"), ("h", "370"), ("h", "0")):
        user.type_text(user.fields[channel], text)
        user.note("typed %s %s" % (channel, text))
    for channel, steps in (("C", 1), ("C", -2), ("h", -1), ("L", 1)):
        user.fields[channel].stepBy(steps)
        user.note("%d steps of the %s field" % (steps, channel))


def keyboard(user):
    """A click on any other part of Colorz takes the keyboard off a field."""
    QtWidgets.QApplication.setActiveWindow(user.docker)
    field = user.fields["L"]
    for widget in (user.wheel, user.swatch, *user.sliders.values(), *user.labels.values()):
        field.setFocus()
        has_focus = [field.hasFocus()]
        user.focus_by_click(widget)
        user.seen.append([*has_focus, field.hasFocus()])
    user.note("clicks beside a field")


def hue_drag(user):
    """The triangle is rougher until the button is released, then the same as without a drag."""
    user.press(user.wheel, ring_spot(user, 30, 14))
    user.move(user.wheel, ring_spot(user, 100, 14))
    user.note("on the ring, button held")
    user.release(user.wheel, ring_spot(user, 100, 14))
    user.note("on the ring, released")
    user.press(user.sliders["h"], slider_spot(user, "h", 0.5))
    user.move(user.sliders["h"], slider_spot(user, "h", 0.2))
    user.note("on the slider, button held")
    user.release(user.sliders["h"], slider_spot(user, "h", 0.2))
    user.note("on the slider, released")


def narrow_docker(user):
    """The rows tighten, then come back as they were."""
    for width in (239, 200, driver.DOCKER_WIDTH):
        user.docker.resize(width, user.docker.height())
        QtWidgets.QApplication.processEvents()
        user.seen.append([slider.width() for slider in user.sliders.values()])
        user.note("%d pixels wide" % width)


def link_below_grey(user):
    """The linked color, duller than its base, stays a grey while the base is one."""
    user.set_krita_colors("#c08040", "#606a70")
    user.click(user.swatch, BACKGROUND_SPOT)
    user.click(user.swatch, LINK_MARK)
    user.wait()
    user.note("linked to a more colorful base")
    for name, base in (("grey", "#808080"), ("colorful again", "#c08040")):
        user.set_krita_colors(foreground=base)
        user.wait()
        user.note("base " + name)
    user.fields["C"].stepBy(1)
    user.note("a step of the chroma offset")
    user.click(user.swatch, LINK_MARK)
    user.wait()


def two_windows(user, other_user):
    first, second = user.krita.window, fake_krita.Window()
    user.krita.window = second
    other_user.wait()
    other_user.note("second window")
    other_user.click(other_user.swatch, BACKGROUND_SPOT)
    other_user.fields["L"].setValue(50.0)
    other_user.wait()
    other_user.note("second window, offset changed")
    user.krita.window = first
    user.wait()
    user.note("first window follows the offset")
    user.set_krita_colors("#000000", "#ffffff")
    user.wait()
    user.note("default colors")
    user.krita.window.view.has_canvas = False
    user.wait()
    user.note("linked, no canvas")
    user.krita.window.view.has_canvas = True
    user.menu(user.sliders["C"], slider_spot(user, "C", 0.5), "Delete all")
    user.click(user.swatch, LINK_MARK)
    user.wait()
    user.note("unlinked")
    user.menu(user.sliders["C"], slider_spot(user, "C", 0.5))
    user.note("no keys left")


def play(krita_application, create_docker):
    """The whole session, then a second start from the saved settings."""
    driver.hold_timers()
    user = driver.Driver(krita_application, create_docker())
    for part in (pick, follow_krita, limits, chroma_keys, shared_limits, link,
                 offset_popup):
        part(user)
        user.steps[-1]["step"] += " (end of %s)" % part.__name__
    other_user = driver.Driver(krita_application, create_docker())
    two_windows(user, other_user)
    typing(user)
    keyboard(user)
    hue_drag(user)
    narrow_docker(user)
    link_below_grey(user)

    return user.steps + other_user.steps
