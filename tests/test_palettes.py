"""The colorblind palette: same keys, readable text, and colours that stay apart for CVD."""
import itertools
import math

import pytest  # pylint: disable=import-error

from casetrainer import palettes

# Machado et al. (2009), full severity, applied to linear RGB
CVD = {
    "protanopia": ((0.152286, 1.052583, -0.204868), (0.114503, 0.786281, 0.099216),
                   (-0.003882, -0.048116, 1.051998)),
    "deuteranopia": ((0.367322, 0.860646, -0.227968), (0.280085, 0.672501, 0.047413),
                     (-0.011820, 0.042940, 0.968881)),
    "tritanopia": ((1.255528, -0.076749, -0.178779), (-0.078411, 0.930809, 0.147602),
                   (0.004733, 0.691367, 0.303900)),
}
LOOKS = [(dark, look) for dark in (False, True) for look in (False, True, *palettes.CHANGES)]


def _linear(value):
    """One sRGB channel (0..1) as linear light."""
    return value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4


def _rgb(colour):
    """'#rrggbb' as three linear channels."""
    return [_linear(int(colour[i:i + 2], 16) / 255) for i in (1, 3, 5)]


def _lab(linear):
    """Linear RGB to CIE Lab (D65)."""
    red, green, blue = linear
    xyz = (0.4124 * red + 0.3576 * green + 0.1805 * blue,
           0.2126 * red + 0.7152 * green + 0.0722 * blue,
           0.0193 * red + 0.1192 * green + 0.9505 * blue)
    fx, fy, fz = [
        value ** (1 / 3) if value > 0.008856 else 7.787 * value + 16 / 116
        for value in (xyz[0] / 0.95047, xyz[1], xyz[2] / 1.08883)
    ]
    return 116 * fy - 16, 500 * (fx - fy), 200 * (fy - fz)


def _seen(colour, kind):
    """The Lab value of a colour as someone with this kind of colour blindness sees it."""
    linear = _rgb(colour)
    if kind != "normal":
        linear = [min(1.0, max(0.0, sum(m * c for m, c in zip(row, linear))))
                  for row in CVD[kind]]
    return _lab(linear)


def _apart(colours, kind):
    """The smallest colour difference between any two of the colours."""
    return min(math.dist(_seen(a, kind), _seen(b, kind))
               for a, b in itertools.combinations(colours, 2))


def _contrast(first, second):
    """WCAG contrast ratio of two '#rrggbb' colours."""
    lums = sorted(0.2126 * r + 0.7152 * g + 0.0722 * b
                  for r, g, b in (_rgb(first), _rgb(second)))
    return (lums[1] + 0.05) / (lums[0] + 0.05)


@pytest.mark.parametrize("dark,colorblind", LOOKS)
def test_every_look_has_the_same_keys(dark, colorblind):
    """Code can use any look without checking which one it got."""
    base = palettes.DARK if dark else palettes.LIGHT
    look = palettes.palette(dark, colorblind)
    assert set(look) == set(base)
    assert set(look["cases"]) == set(palettes.CASE_NAMES)
    assert set(look["heat"]) == set(base["heat"]) and len(look["bands"]) == len(base["bands"])


def test_the_plain_palettes_are_not_changed():
    """Asking for the colorblind look must not alter LIGHT or DARK."""
    before = (dict(palettes.LIGHT["cases"]), dict(palettes.DARK["cases"]))
    palettes.palette(False, True)
    palettes.palette(True, True)
    assert before == (palettes.LIGHT["cases"], palettes.DARK["cases"])
    assert palettes.palette(False) is palettes.LIGHT and palettes.palette(True) is palettes.DARK


@pytest.mark.parametrize("dark,colorblind", LOOKS)
def test_text_is_readable_on_the_case_colours(dark, colorblind):
    """Body text stays readable on every case colour."""
    look = palettes.palette(dark, colorblind)
    for colour in look["cases"].values():
        assert _contrast(look["fg"] or "#000000", colour) >= 4.5


@pytest.mark.parametrize("dark", [False, True])
def test_right_and_wrong_text_is_readable_on_its_tint(dark):
    """In the colorblind look, the blue / orange texts read well on their tints."""
    look = palettes.palette(dark, True)
    assert _contrast(look["ok_fg"], look["ok_tint"]) >= 4.5
    assert _contrast(look["bad_fg"], look["bad_tint"]) >= 4.5


@pytest.mark.parametrize("dark", [False, True])
@pytest.mark.parametrize("kind", ["normal", *CVD])
def test_colorblind_case_colours_stay_apart(dark, kind):
    """No two cases look alike, for normal vision and the three kinds of colour blindness."""
    cases = palettes.palette(dark, True)["cases"].values()
    assert _apart(list(cases), kind) >= 10


@pytest.mark.parametrize("dark", [False, True])
@pytest.mark.parametrize("kind", ["normal", *CVD])
def test_right_and_wrong_differ_in_every_vision(dark, kind):
    """The right / wrong colours are far apart, which the red / green pair is not."""
    look = palettes.palette(dark, True)
    assert _apart([look["ok_fg"], look["bad_fg"]], kind) >= 50


@pytest.mark.parametrize("dark", [False, True])
@pytest.mark.parametrize("look", list(palettes.CHANGES))
def test_every_choice_has_readable_right_and_wrong_text(dark, look):
    """Right and wrong read well on their tints, and differ for the eyes the look is made for."""
    pal = palettes.palette(dark, look)
    assert _contrast(pal["ok_fg"], pal["ok_tint"]) >= 4.5
    assert _contrast(pal["bad_fg"], pal["bad_tint"]) >= 4.5
    kinds = {"blueyellow": ["normal", "tritanopia"]}.get(look, ["normal", *CVD])
    for kind in kinds:
        assert _apart([pal["ok_fg"], pal["bad_fg"]], kind) >= 40


@pytest.mark.parametrize("dark", [False, True])
@pytest.mark.parametrize("kind", ["normal", "tritanopia"])
def test_blue_yellow_case_colours_stay_apart(dark, kind):
    """The look for tritanopia keeps the cases further apart than the all-round one has to."""
    cases = list(palettes.palette(dark, "blueyellow")["cases"].values())
    assert _apart(cases, kind) >= 16


@pytest.mark.parametrize("dark", [False, True])
def test_high_contrast_works_without_colour_vision(dark):
    """The cases differ in lightness alone, and text on them has a contrast of 7."""
    pal = palettes.palette(dark, "contrast")
    light = [_lab([0.2126 * r + 0.7152 * g + 0.0722 * b] * 3)[0]
             for r, g, b in map(_rgb, pal["cases"].values())]
    assert min(abs(a - b) for a, b in itertools.combinations(light, 2)) >= 8
    assert min(_contrast(pal["fg"], colour) for colour in pal["cases"].values()) >= 7
    for name in ("ok", "bad"):
        assert _contrast(pal[f"{name}_fg"], pal[f"{name}_tint"]) >= 7
