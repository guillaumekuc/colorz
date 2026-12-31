# Colorz: OKLCH color picker for Krita

A Krita docker that picks colors in OKLCH, which Krita's own selectors do not offer (Krita 5.3.2: HSV, HSL, HSI, HSY' only). Equal steps in L look equally lighter whatever the hue, so value studies and palettes hold together.

![](docs/docker.png)

- **Ring:** hue, each at its most chromatic sRGB color. It never changes; sRGB red sits at 9 o'clock like Krita's own selector.
- **Triangle:** points right, as Photoshop's wheel: the hue's most chromatic color at the right tip, white top-left, black bottom-left. Lightness is linear across it; chroma runs from the grey edge to the gamut edge, stretched per row so every in-gamut color of the hue fits. So the triangle is not to scale in chroma: equal distances are equal fractions of the gamut, not equal C. Hold Shift while dragging to keep the lightness: only chroma changes. Hold Ctrl to keep the chroma: only lightness changes, as far as sRGB holds that chroma.
- **Sliders:** L, C, h, one row each, with the value on the right (type to set it, with a dot or a comma; Enter gives the keyboard back to Krita). L and C are drawn at the current other values (C ends at the gamut maximum); h is fixed, so the hue stays readable at low chroma. Drag h past an end and it goes on from the other one.
- **Swatch:** foreground and background. Click one to edit it with the picker: it comes to the front, outlined. Nothing is swapped: Krita still paints with the foreground.
- **Min and max:** Shift-drag the L slider to set a minimum (left of the color) or a maximum (right of it), or right-click it. One range for both colors, linked or not, kept between sessions; what it rules out is darkened on the slider and in the triangle. Picks stop at it, and moving a limit takes the color you edit along. Only a color set elsewhere in Krita (color sampler, other selectors) can be outside: a warning sign then shows in the swatch's lower corner, hover it to see which color and value. Drag a limit's line to move it, to the slider's end to remove it.
- **Chroma keys:** the same on the C slider sets a min or max *for the current hue*, in % of the chroma sRGB holds there. See below.
- **Link:** one color defined from the other, e.g. a shadow that follows the lit color. See below.
- **Sync:** picks set the active one of Krita's foreground and background colors. A color set elsewhere (other selectors, color sampler) is read back about 4 times a second; greys keep the last hue. Moving L or h keeps the chroma you asked for when the gamut and the chroma keys allow it again.

Colors are sRGB: Krita converts them to the image's color space. Pure Python, no numpy (Krita ships none).

## Link: a color that follows the other

![](docs/link.png)

![The main color changes, the linked shadow color follows](docs/link.gif)

Click the rings in the swatch's corner (off by default). The active color (outlined) becomes the relative color, an offset from the other one, its base. For a shadow that follows the lit color: click the shadow, then the rings.

- **Follow:** change the base and the relative color follows; change the relative color and its offset is stored. `X` swaps the roles with the colors, `D` gives a black base and a white relative color. One offset for all documents, kept between sessions.
- **Sliders and fields:** while you edit the relative color (small rings), two small arrows mark the base on each slider, for reference; only the full line moves. The fields hold the offset. Double-click the relative color to type the offset and a min/max.

Click a label to change how its channel follows the base:

| Label | The channel is | |
|---|---|---|
| ΔL, ΔC, Δh | base + offset | the default |
| ×L, ×C | base × factor | at ×0.80 a vivid color loses more chroma than a dull one, and a grey stays grey |
| »h | shifted toward a target hue | the label takes that hue's color |

- **Target hue:** drag the ring on the h slider, right-click the slider, or type it in the double-click popup. It starts at the color's current hue. The target forces the direction: at 30 toward an orange, a green goes to yellow and a magenta to red, each by its shorter way, and none passes the target. A negative number shifts away from the target instead, up to the hue opposite it.
- **Min and max:** the relative color never leaves the shared L range and chroma keys, whatever the offset asks (e.g. a lightness floor for bounced light). It also has a hue range of its own, set the same way on the h slider; turning the link on clears that one.

## Chroma keys: how strong each hue may get

![Reds at 35%, greens and purples at 20%, blues free: both colors stay inside the mask, also drawn on the hue circle](docs/keys.gif)

Decide once, e.g. reds at 35%, greens and purples at 20%, blues untouched (a 100% key), then pick freely. The hues between two keys blend from one to the other; a single key counts for every hue. Shared by both colors like the L range: no pick passes them, only a color set elsewhere in Krita can, with the warning sign.

- **Set:** Shift-drag the C slider, or right-click it. Dragging a limit's line moves this hue's key, or adds one.
- **Ring:** max keys are full dots outside it, min keys hollow dots inside.
- **Edit:** click a dot to go to its exact hue (the dot grows), then drag its line on the C slider. Drag the dot to change its hue, Ctrl-click it to delete it, right-click it to type its %.
- **Triangle and C slider:** what the keys rule out at the current hue is darkened. Where a min passes a max, the max wins.

## Install (Windows)
Close Krita (it rewrites its settings on exit), then:

```powershell
powershell -ExecutionPolicy Bypass -File .\Install-Colorz.ps1
```

Start Krita, then **Settings → Dockers → Colorz**. Remove with `-Uninstall`. Other systems: copy `pykrita/*` into Krita's `pykrita` resource folder and enable *Colorz* in *Configure Krita → Python Plugin Manager*.

Update: pull, then run the script again with Krita closed. An install under the first name, OKLCH Color Picker (`oklch_picker`), is replaced: its settings are kept, but show the docker again once.

| File | Installed to |
|---|---|
| `pykrita/colorz.desktop`, `pykrita/colorz/` | `%APPDATA%\krita\pykrita\` |
| `[python] enable_colorz=true` | `%LOCALAPPDATA%\kritarc` (backup `kritarc.bak-colorz-<time>` first) |

## Develop
- `Install-Colorz.ps1 -Link` (once, Krita closed): links the installed plugin to this folder instead of copying it, so a restart of Krita loads your changes. Running the script again keeps the link; `-Copy` goes back to a copy.
- Tests, nothing to install: `python -m unittest discover -s tests -t .`. They also run the style check (`python -m style`) and, on the PyQt5 of the Krita install (`KRITA_FOLDER` if it is not in `C:\Program Files\Krita (x64)`), a recorded session of the docker: `tests/panel/`. After a wanted change of what the docker shows: `python -m tests.panel.record > tests/panel/expected.json`.
- `git config core.hooksPath hooks` (once): the tests run before each merge into `main`.

| In `pykrita/colorz/` | |
|---|---|
| `color.py`, `oklab.py` | the color types; conversions, gamut test, max chroma |
| `limits.py`, `keys.py`, `link.py`, `pair.py` | min and max; chroma keys and their curves; the link's offset; swap detection. No Krita or Qt |
| `session.py`, `krita_colors.py` | what all windows share; Krita's two colors (Adapter) |
| `painting.py`, `wheel_geometry.py` | hue colors and marks; where colors sit on the wheel |
| `hue_wheel.py`, `sliders.py`, `fields.py`, `swatch.py` | the widgets (the sliders: Template Method) |
| `docker.py` | the docker, between the widgets, the link and Krita (Mediator, Observer) |

- OKLab: Björn Ottosson, [A perceptual color space for image processing](https://bottosson.github.io/posts/oklab/), 2020-12-23.
