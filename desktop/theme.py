"""Colour palettes and the light / dark switch."""
from tkinter import ttk

from casetrainer.palettes import palette


def apply_theme(app, name):
    """Switch the window to the light (system) or dark look; screens are rebuilt afterwards.

    The colorblind option (cfg.ini ``Colorblind``) changes the colours inside either look.
    """
    style = ttk.Style(app)
    if name != "dark":
        app.pal = palette(False, app.cfg.colorblind)
        style.theme_use(app.default_theme)
        app.configure(bg=app.default_bg)
        return
    pal = palette(True, app.cfg.colorblind)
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
