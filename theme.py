"""Colour palettes and the light / dark switch."""
from tkinter import ttk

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
    "accent": "#6cb2f5",
}


def apply_theme(app, name):
    """Switch the window to the light (system) or dark look; screens are rebuilt afterwards."""
    style = ttk.Style(app)
    if name != "dark":
        app.pal = LIGHT
        style.theme_use(app.default_theme)
        app.configure(bg=app.default_bg)
        return
    pal = DARK
    app.pal = pal
    style.theme_use("clam")
    app.configure(bg=pal["bg"])
    style.configure(".", background=pal["bg"], foreground=pal["fg"], fieldbackground=pal["field"],
                    bordercolor=pal["edge"], lightcolor=pal["card"], darkcolor=pal["card"],
                    troughcolor=pal["card"], insertcolor=pal["fg"])
    style.configure("TButton", background=pal["card"], foreground=pal["fg"])
    style.configure("Treeview", background=pal["field"], fieldbackground=pal["field"],
                    foreground=pal["fg"])
    style.map("Treeview", background=[("selected", pal["tab_on"])],
              foreground=[("selected", "#ffffff")])
    style.configure("Treeview.Heading", background=pal["card"], foreground=pal["fg"])
    style.configure("TNotebook", background=pal["bg"])
    style.configure("TNotebook.Tab", background=pal["card"], foreground=pal["fg"])
    style.map("TNotebook.Tab",
              background=[("selected", pal["tab_on"]), ("active", pal["tab_hover"])],
              foreground=[("selected", "#ffffff"), ("active", pal["fg"])])
    # clam paints hovered widgets light grey; keep every hover dark with readable text
    style.map(".", background=[("active", pal["tab_hover"])], foreground=[("active", pal["fg"])])
    style.map("TButton", background=[("active", pal["tab_hover"]), ("disabled", pal["bg"])],
              foreground=[("active", pal["fg"]), ("disabled", pal["muted"])])
    style.map("Treeview.Heading", background=[("active", pal["tab_hover"])],
              foreground=[("active", pal["fg"])])
    style.configure("TCombobox", fieldbackground=pal["field"], foreground=pal["fg"])
    # a read-only drop-down (the language folder) is painted light by clam unless mapped
    style.map("TCombobox", fieldbackground=[("readonly", pal["field"])],
              foreground=[("readonly", pal["fg"])],
              selectbackground=[("readonly", pal["field"])],
              selectforeground=[("readonly", pal["fg"])],
              background=[("active", pal["tab_hover"]), ("readonly", pal["card"])],
              arrowcolor=[("readonly", pal["fg"])])
    style.configure("Horizontal.TProgressbar", background=pal["tab_on"], troughcolor=pal["card"])
    app.option_add("*TCombobox*Listbox.background", pal["field"])
    app.option_add("*TCombobox*Listbox.foreground", pal["fg"])
