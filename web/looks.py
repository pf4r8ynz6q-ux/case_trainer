"""The colours of the site as a style sheet (/palette.css), made from casetrainer/palettes.py.

``COLOURS`` are the choices on the Accessibility page. The chosen one is the ``data-cb`` attribute
of the page (none for the standard colours), the light or dark look is ``data-theme``. Visitors
who are not logged in have no ``data-theme``: they follow their device.
"""
from flask import Response

from casetrainer import palettes

COLOURS = {  # value: (name, what it is for)
    "standard": ("Standard", "Green is right, red is wrong."),
    "redgreen": ("Red-green", "Blue is right, orange is wrong. Works for the most common kinds "
                              "of colour blindness."),
    "blueyellow": ("Blue-yellow", "Teal is right, red is wrong. For tritan colour blindness."),
    "contrast": ("High contrast", "Black, white and strong outlines. Also works without any "
                                  "colour vision."),
}
WARN = {"redgreen": ("#e69f00", "#f0e442"), "blueyellow": ("#b07a00", "#f0c75e"),
        "contrast": ("#7a5200", "#ffe14d")}
# High contrast also changes the page itself, not only the colours that carry a meaning
CONTRAST_PAGE = (
    {"bg": "#ffffff", "glow": "transparent", "card": "#ffffff", "edge": "#000000",
     "fg": "#000000", "muted": "#333333", "accent": "#00308f", "accent-hover": "#001f5c",
     "accent-soft": "#dbe6ff", "on-accent": "#ffffff", "field": "#ffffff", "button": "#ffffff",
     "button-hover": "#e4e4e4", "track": "#cfcfcf", "top-bg": "#ffffff", "shadow": "none"},
    {"bg": "#000000", "glow": "transparent", "card": "#000000", "edge": "#ffffff",
     "fg": "#ffffff", "muted": "#dddddd", "accent": "#ffe14d", "accent-hover": "#fff0a0",
     "accent-soft": "#3a3300", "on-accent": "#000000", "field": "#000000", "button": "#1a1a1a",
     "button-hover": "#383838", "track": "#555555", "top-bg": "#000000", "shadow": "none"})


def _variables(pal):
    """The CSS custom properties every look has."""
    out = {"accent-text": pal["accent"], "tab-hover": pal["tab_hover"], "mark-fg": pal["mark_fg"],
           "mark-default": pal["marks"]["default"], "tab-on": pal["tab_on"],
           "tab-off": pal["tab_off"], "tab-fg": pal["tab_fg"], "box": pal["box"],
           "dim": pal["dim"]}
    out.update({f"case-{name}": colour for name, colour in pal["cases"].items()})
    out.update({f"mark-{name}": colour for name, colour in pal["marks"].items()
                if name != "default"})
    out.update({f"band{idx}": colour for idx, colour in enumerate(pal["bands"])})
    out["zebra"] = pal["zebra"]
    return out


def _chosen(look, dark):
    """The properties of one of the colour choices, right and wrong included."""
    pal = palettes.palette(dark, look)
    out = _variables(pal)
    out.update({"ok-bg": pal["ok_tint"], "ok-fg": pal["ok_fg"], "bad-bg": pal["bad_tint"],
                "bad-fg": pal["bad_fg"], "warn": WARN[look][int(dark)]})
    if look == "contrast":
        out.update(CONTRAST_PAGE[int(dark)])
    return out


def _block(selector, properties):
    """One CSS rule that sets custom properties."""
    lines = "".join(f"  --{name}: {value};\n" for name, value in properties.items())
    return f"{selector} {{\n{lines}}}\n"


def _sample(prefix, look, dark):
    """The small preview of a colour choice: right, wrong and the five cases."""
    pal, name = palettes.palette(dark, look), f"{prefix}.pv-{look}"
    rules = [f"{name} .ok {{ background: {pal['ok_tint']}; color: {pal['ok_fg']}; }}",
             f"{name} .bad {{ background: {pal['bad_tint']}; color: {pal['bad_fg']}; }}"]
    rules += [f"{name} .c{idx} {{ background: {colour}; }}"
              for idx, colour in enumerate(pal["cases"].values())]
    return "\n".join(rules) + "\n"


def palette_text():
    """All looks as CSS, so the site and the desktop app stay alike."""
    text = [_block(":root", _variables(palettes.palette(False))),
            _block('[data-theme="dark"]', _variables(palettes.palette(True)))]
    at_night = []  # for visitors, whose page has no data-theme
    for look in COLOURS:
        text += [_sample("", look, False), _sample('[data-theme="dark"] ', look, True)]
        at_night.append(_sample(":root:not([data-theme]) ", look, True))
        if look == "standard":
            continue
        mine = f':root[data-cb="{look}"]'
        text += [_block(mine, _chosen(look, False)),
                 _block(f'{mine}[data-theme="dark"]', _chosen(look, True))]
        at_night.append(_block(f"{mine}:not([data-theme])", _chosen(look, True)))
    return "".join(text) + ("@media (prefers-color-scheme: dark) {\n" + "".join(at_night) + "}\n")


def palette_css():
    """The palette as a style sheet."""
    return Response(palette_text(), mimetype="text/css")
