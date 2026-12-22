"""Colour palettes (no GUI imports, so the website can read them too)."""

CASE_NAMES = ("Nominativ", "Akkusativ", "Dativ", "Genitiv", "Wechsel")

LIGHT = {
    "bg": "", "fg": "#000000", "field": "#ffffff", "card": "#ffffff", "edge": "#d0d7de",
    "muted": "#57606a", "dim": "#444444", "box": "#fafafa",
    "ok_tint": "#e6f4ea", "bad_tint": "#fdecea", "ok_fg": "#1a7f37", "bad_fg": "#c62828",
    "tab_on": "#2f6fb0", "tab_off": "#e6e6e6", "tab_hover": "#cfe0f2", "tab_fg": "#000000",
    "cases": {
        "Nominativ": "#e3effb", "Akkusativ": "#fde7e4", "Dativ": "#e4f4e3",
        "Genitiv": "#fff3d6", "Wechsel": "#efe7f7",
    },
    "heat": {"red": "#f8d7da", "yellow": "#fff3cd", "green": "#d4edda"},
    "bands": ["#d9eeee", "#fde6d0", "#f9dfec", "#e8f1cf", "#efe9dc"],  # rows without a case
    "zebra": "#f0f0f0",  # every second row of a guide table
    "marks": {"default": "#e8e8e8"}, "mark_fg": "#000000",  # highlight of the example word
    "accent": "#1f5a99",  # headings in the grammar guide
}
DARK = {
    "bg": "#1e2227", "fg": "#e6e6e6", "field": "#15181c", "card": "#2a2f36", "edge": "#444c56",
    "muted": "#9aa4af", "dim": "#c9d1d9", "box": "#242a30",
    "ok_tint": "#16331f", "bad_tint": "#3a1d1f", "ok_fg": "#56d364", "bad_fg": "#ff7b72",
    "tab_on": "#2f6fb0", "tab_off": "#2f353d", "tab_hover": "#3d4650", "tab_fg": "#e6e6e6",
    "cases": {
        "Nominativ": "#24476e", "Akkusativ": "#6b3037", "Dativ": "#27593a",
        "Genitiv": "#65531b", "Wechsel": "#4d3a78",
    },
    "heat": {"red": "#5a2328", "yellow": "#58471a", "green": "#1f4a2a"},
    "marks": {
        "Nominativ": "#3d7ab8", "Akkusativ": "#b04a55", "Dativ": "#3f8f5c",
        "Genitiv": "#a88a2a", "Wechsel": "#7a5cb8", "default": "#5a6570",
    },
    "mark_fg": "#ffffff",
    "bands": ["#1f5558", "#6b4326", "#6b2f52", "#4a5a22", "#52493a"],
    "zebra": "#2b3037",
    "accent": "#6cb2f5",
}

# Colorblind-friendly changes, laid over LIGHT / DARK by palette(). Based on the Okabe-Ito set
# (blue, orange, yellow, purple, grey) so that no pair needs red against green. Right is blue and
# wrong is orange. The five case colours were chosen so that every pair stays apart under
# protanopia, deuteranopia and tritanopia (tests/test_palettes.py). Every case row also keeps its
# name, and the website adds a check mark or cross.
COLORBLIND_LIGHT = {
    "ok_tint": "#dcecf8", "bad_tint": "#fbe4d2", "ok_fg": "#0b5a8f", "bad_fg": "#a64400",
    "cases": {
        "Nominativ": "#bbdcfa", "Akkusativ": "#ecbb8e", "Dativ": "#e6db7e",
        "Genitiv": "#cb99cc", "Wechsel": "#b8b8b8",
    },
    "heat": {"red": "#ecbb8e", "yellow": "#e6db7e", "green": "#bbdcfa"},
    "bands": ["#d6e7f3", "#f6dcc0", "#e9d2e1", "#e7e8bf", "#e3e3e3"],
}
COLORBLIND_DARK = {
    "ok_tint": "#12324a", "bad_tint": "#4a2a10", "ok_fg": "#56b4e9", "bad_fg": "#ffa24d",
    "cases": {
        "Nominativ": "#1a3956", "Akkusativ": "#4c2b0b", "Dativ": "#6a6115",
        "Genitiv": "#8f4890", "Wechsel": "#383838",
    },
    "heat": {"red": "#4c2b0b", "yellow": "#6a6115", "green": "#1a3956"},
    "marks": {
        "Nominativ": "#3d8fd1", "Akkusativ": "#c27a22", "Dativ": "#8a8120",
        "Genitiv": "#b560b6", "Wechsel": "#7a828b", "default": "#5a6570",
    },
    "bands": ["#1d4a66", "#6b4318", "#5f3a55", "#5e5a24", "#3f454c"],
}
# For tritanopia (blue looks like green, yellow like pink): teal against red, and case colours that
# differ in red, teal or lightness.
BLUEYELLOW_LIGHT = {
    "ok_tint": "#d9f1ed", "bad_tint": "#fbdfe5", "ok_fg": "#0a6b62", "bad_fg": "#b3123a",
    "cases": {
        "Nominativ": "#f4aba4", "Akkusativ": "#9adfc6", "Dativ": "#eadb8f",
        "Genitiv": "#d9a3e6", "Wechsel": "#e3eef2",
    },
    "heat": {"red": "#f4aba4", "yellow": "#eadb8f", "green": "#9adfc6"},
}
BLUEYELLOW_DARK = {
    "ok_tint": "#0f3f3a", "bad_tint": "#4d1c29", "ok_fg": "#6fe0d0", "bad_fg": "#ff8fa3",
    "cases": {
        "Nominativ": "#5c2226", "Akkusativ": "#17605a", "Dativ": "#6b6330",
        "Genitiv": "#8a3a63", "Wechsel": "#26303f",
    },
    "heat": {"red": "#5c2226", "yellow": "#6b6330", "green": "#17605a"},
}
# High contrast: the cases step evenly in lightness, so they stay apart without any colour vision,
# and black (or white) text on them has a contrast of 7 or more.
CONTRAST_LIGHT = {
    "fg": "#000000", "edge": "#000000", "muted": "#333333", "dim": "#1a1a1a", "box": "#ffffff",
    "ok_tint": "#e6eeff", "bad_tint": "#ffeceb", "ok_fg": "#003a8c", "bad_fg": "#8f0000",
    "cases": {
        "Nominativ": "#ffffff", "Akkusativ": "#ffe0ad", "Dativ": "#a3cdf2",
        "Genitiv": "#d49bd8", "Wechsel": "#96987a",
    },
    "heat": {"red": "#d49bd8", "yellow": "#ffe0ad", "green": "#ffffff"},
    "bands": ["#ffffff", "#ececec", "#ffffff", "#ececec", "#ffffff"],
    "zebra": "#ececec", "accent": "#00308f",
}
CONTRAST_DARK = {
    "fg": "#ffffff", "field": "#000000", "card": "#000000", "edge": "#ffffff",
    "muted": "#dddddd", "dim": "#f2f2f2", "box": "#000000", "tab_fg": "#ffffff",
    "ok_tint": "#00284a", "bad_tint": "#4a1000", "ok_fg": "#8fd3ff", "bad_fg": "#ffb4a3",
    "cases": {
        "Nominativ": "#000000", "Akkusativ": "#2c1a05", "Dativ": "#0c3156",
        "Genitiv": "#66306a", "Wechsel": "#5f5b12",
    },
    "heat": {"red": "#66306a", "yellow": "#2c1a05", "green": "#000000"},
    "marks": {
        "Nominativ": "#1f5fa8", "Akkusativ": "#8a4b00", "Dativ": "#2a6f97",
        "Genitiv": "#8f3f94", "Wechsel": "#6b6710", "default": "#4a4a4a",
    },
    "bands": ["#000000", "#262626", "#000000", "#262626", "#000000"],
    "zebra": "#262626", "accent": "#ffe14d",
}
CHANGES = {  # name of a look: what it changes in LIGHT and in DARK
    "redgreen": (COLORBLIND_LIGHT, COLORBLIND_DARK),
    "blueyellow": (BLUEYELLOW_LIGHT, BLUEYELLOW_DARK),
    "contrast": (CONTRAST_LIGHT, CONTRAST_DARK),
}


def palette(dark=False, colorblind=False):
    """The colours for a look: LIGHT or DARK, with the changes of a colorblind look laid over.

    ``colorblind`` is a name from CHANGES, or True for the red-green one (the desktop option).
    """
    base = DARK if dark else LIGHT
    look = "redgreen" if colorblind is True else colorblind
    if look not in CHANGES:
        return base
    changes = CHANGES[look][int(bool(dark))]
    merged = dict(base)
    for key, value in changes.items():
        merged[key] = {**base.get(key, {}), **value} if isinstance(value, dict) else value
    return merged
