"""Settings dialog: edits cfg.ini from inside the app."""
import tkinter as tk
from tkinter import messagebox, ttk

from casetrainer import core
from desktop.theme import apply_theme

CHECKS = (
    ("shuffle", "Shuffle questions", "Shuffle"),
    ("show_hint", "Show the English line under a question", "Show_Hint"),
    ("show_note", "Show the explanation after each answer", "Show_Note"),
    ("lenient", "Accept ae / oe / ue / ss for umlauts", "Lenient_Umlauts"),
    ("case_sensitive", "Capital letters must match", "Case_Sensitive"),
    ("retype", "Retype the correct answer after a miss", "Retype_After_Miss"),
    ("second_chance", "Second chance: replay missed questions once", "Second_Chance"),
    ("mix_vocab", "Vocabulary in the daily mix", "Mix_Vocabulary"),
    ("colorblind", "Colorblind-friendly colors (blue / orange instead of green / red)",
     "Colorblind"),
)


class SettingsDialog:
    """A small form for the most useful options of cfg.ini."""

    def __init__(self, app):
        """Remember the main window; the dialog is built when it is opened."""
        self.app = app
        self.dialog = None
        self.vars = {}

    def _languages(self):
        """Folders under content/ that hold quizzes (used for the language drop-down)."""
        root = core.BASE / self.app.cfg.content_dir
        if not root.is_dir():
            return [self.app.cfg.lang]
        return sorted(path.name for path in root.iterdir() if path.is_dir()) or [self.app.cfg.lang]

    def show(self):
        """Open the settings window (or bring it to the front)."""
        if self.dialog is not None and self.dialog.winfo_exists():
            self.dialog.lift()
            return
        cfg = self.app.cfg
        dialog = tk.Toplevel(self.app)
        self.dialog = dialog
        dialog.title("Settings")
        dialog.transient(self.app)
        dialog.configure(bg=self.app.cget("background"))
        frame = ttk.Frame(dialog, padding=18)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text="Settings", font=self.app.big).grid(
            row=0, column=0, columnspan=2, sticky="w", pady=(0, 10)
        )
        self.vars = {
            "lang": tk.StringVar(value=cfg.lang),
            "per_round": tk.IntVar(value=cfg.questions_per_round),
            "font": tk.IntVar(value=cfg.font),
            "special": tk.StringVar(value=cfg.special),
            "theme": tk.StringVar(value=cfg.theme),
        }
        for key, _label, _name in CHECKS:
            self.vars[key] = tk.BooleanVar(value=getattr(cfg, key))
        self._fields(frame)
        buttons = ttk.Frame(frame)
        buttons.grid(row=20, column=0, columnspan=2, sticky="e", pady=(16, 0))
        ttk.Button(buttons, text="Save", command=self.save).pack(side="left", padx=(0, 8))
        ttk.Button(buttons, text="Cancel", command=dialog.destroy).pack(side="left")

    def _fields(self, frame):
        """Lay out the entry fields and check boxes."""
        rows = (
            ("Language folder", ttk.Combobox(frame, textvariable=self.vars["lang"], width=10,
                                             values=self._languages(), state="readonly")),
            ("Questions per round", ttk.Spinbox(frame, from_=5, to=40, width=6,
                                                textvariable=self.vars["per_round"])),
            ("Font size", ttk.Spinbox(frame, from_=9, to=24, width=6,
                                      textvariable=self.vars["font"])),
            ("Special characters", ttk.Entry(frame, textvariable=self.vars["special"], width=16)),
        )
        for idx, (label, widget) in enumerate(rows, start=1):
            ttk.Label(frame, text=label).grid(row=idx, column=0, sticky="w", pady=4, padx=(0, 16))
            widget.grid(row=idx, column=1, sticky="w", pady=4)
        ttk.Label(frame, text="Theme").grid(row=5, column=0, sticky="w", pady=4)
        theme_row = ttk.Frame(frame)
        theme_row.grid(row=5, column=1, sticky="w")
        for name in ("light", "dark"):
            ttk.Radiobutton(theme_row, text=name.capitalize(), value=name,
                            variable=self.vars["theme"]).pack(side="left", padx=(0, 10))
        for idx, (key, label, _name) in enumerate(CHECKS, start=6):
            ttk.Checkbutton(frame, text=label, variable=self.vars[key]).grid(
                row=idx, column=0, columnspan=2, sticky="w", pady=2
            )

    def save(self):
        """Write the values to cfg.ini, then reload the look and the menu."""
        try:
            per_round = max(1, int(self.vars["per_round"].get()))
            font = min(32, max(7, int(self.vars["font"].get())))
        except (tk.TclError, ValueError):
            messagebox.showinfo("Settings", "Questions per round and font size must be numbers.")
            return
        updates = {
            "Lang_Code": self.vars["lang"].get(),
            "Questions_Per_Round": per_round,
            "Font_Size": font,
            "Special_Chars": self.vars["special"].get().strip(),
            "Theme": self.vars["theme"].get(),
        }
        for key, _label, name in CHECKS:
            updates[name] = str(bool(self.vars[key].get())).lower()
        core.save_settings(updates)
        app = self.app
        app.cfg = core.Config()
        app.dark_var.set(app.cfg.theme == "dark")
        app.title(f"Case Trainer ({app.cfg.lang})")
        app.apply_fonts()
        apply_theme(app, app.cfg.theme)
        self.dialog.destroy()
        app.menu()
