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
