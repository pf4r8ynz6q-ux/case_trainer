"""The tabbed grammar reference window (articles, pronouns, prepositions, examples)."""
import tkinter as tk
from tkinter import messagebox, ttk

import core
from guide import GUIDE_TITLE, GuidePage, parse_guide, split_marked
from theme import CASE_NAMES

REFERENCE_TABS = {
    "205_dieser_ein_mein": "Dieser / kein",
    "300_adjective_endings": "Adjective endings",
    "225_a2_reflexive_pronouns": "Pronouns",
    "320_b1_relative_pronouns": "Relative pronouns",
}
GUIDE_TOPICS = {  # quiz file name -> topic of the Grammar guide tab (when no table fits)
    "100_a1_present_tense": "Present tense", "105_a1_modal_verbs": "Modal verbs",
    "110_a1_negation_imperative": "Negation", "115_a1_a2_word_order": "Word order",
    "125_a1_noun_gender": "Gender", "130_a1_noun_plurals": "Plurals",
    "220_a2_separable_verbs": "Separable", "230_a2_comparatives": "Comparatives",
    "235_a2_haben_sein_perfekt": "Perfekt", "240_verb_government": "The four cases",
    "305_verb_forms": "Perfekt", "310_word_order": "Word order",
    "315_b1_genitive": "Genitive", "325_b1_verb_prepositions": "Verbs with prepositions",
    "330_b1_da_wo_compounds": "Verbs with prepositions", "335_b1_konjunktiv_ii": "Konjunktiv II",
    "340_b1_passive": "Passive", "345_b1_combine_sentences": "Subordinate clauses",
}
PREP_CASES = {"akk": "Akkusativ", "dat": "Dativ", "gen": "Genitiv", "wechsel": "Wechsel"}
EXAMPLE_LINES = 8
TAB_PAD = 14  # horizontal padding inside every tab button
TAB_PAD_TIGHT = 7  # used when the screen is too narrow for the normal padding
TABLE_META_KEYS = ("title", "columns", "note", "label_cols")


def reference_target(quiz, question):
    """(tab title, row start) of the reference window that explains a question, or None."""
    if quiz.type_id == "prep_case":
        return "Prepositions", PREP_CASES.get(question["answer"].split("/")[0].strip().lower())
    case = question["tags"].get("case", "")
    tab = REFERENCE_TABS.get(quiz.id)
    if tab == "Pronouns":
        return tab, "Reflexiv (Akk)" if case.startswith("Akk") else "Reflexiv (Dat)"
    if case:
        return tab or "Articles", case
    if quiz.id in GUIDE_TOPICS:
        return GUIDE_TITLE, GUIDE_TOPICS[quiz.id]
    return None


def case_tag(first_cell):
    """Return the colour tag for a row whose first cell starts with a case name."""
    for name in CASE_NAMES:
        if first_cell.startswith(name):
            return name
    return "plain"


def split_row(line, width):
    """Split a ``a | b | c`` row and pad it to the number of columns."""
    cells = [cell.strip() for cell in line.split("|")]
    return (cells + [""] * width)[:width]


def read_examples(parser, section):
    """Return {row key: [(german, english), ...]} from [examples.<section>]."""
    name = f"examples.{section}"
    if not parser.has_section(name):
        return {}
    found = {}
    for key, val in parser.items(name):
        pairs = []
        for sentence in val.split(" | "):
            german, _sep, english = sentence.strip().partition(" :: ")
            if german:
                pairs.append((german, english))
        found[key] = pairs
    return found


def load_reference(parser):
    """Read cases.ini into (title, tables, tips); old files with only [rows] still work."""
    title = parser.get("reference", "title", fallback="German Grammar Reference")
    tables = []
    for section in parser.sections():
        if not section.startswith("table"):
            continue
        columns = [col.strip() for col in parser.get(section, "columns", fallback="").split(",")]
        keys = [
            key for key, val in parser.items(section)
            if key not in TABLE_META_KEYS and val.strip()
        ]
        tables.append({
            "title": parser.get(section, "title", fallback=section),
            "columns": columns,
            "note": parser.get(section, "note", fallback=""),
            "label_cols": parser.getint(section, "label_cols", fallback=1),
            "keys": keys,
            "rows": [split_row(parser.get(section, key), len(columns)) for key in keys],
            "examples": read_examples(parser, section),
        })
    if not tables and parser.has_section("rows"):  # legacy single-table format
        raw = parser.get("reference", "columns", fallback="Case, Question, Role")
        columns = [col.strip() for col in raw.split(",")]
        rows = [split_row(val, len(columns)) for val in parser["rows"].values()]
        tables.append({"title": "Cases", "columns": columns, "note": "", "label_cols": 1,
                       "keys": [str(idx + 1) for idx in range(len(rows))], "rows": rows,
                       "examples": {}})
    tips = [val.strip() for val in parser["tips"].values()] if parser.has_section("tips") else []
    return title, tables, tips


class ReferenceWindow:  # pylint: disable=too-few-public-methods
    """Tabbed, colour-coded reference tables with example sentences for the clicked row."""

    def __init__(self, app):
        """Remember the main window; the dialog itself is built on first use."""
        self.app = app
        self.dialog = None
        self.trees = {}
        self.select_page = None
        self.page_index = {}
        self.guide = None
        self.tab_pad = TAB_PAD

    def show(self, tab=None, row=None):
        """Display the grammar reference (optionally jumping to a tab and a row)."""
        if self.dialog is not None and self.dialog.winfo_exists():
            self.dialog.lift()
            self._focus_reference(tab, row)
            return

        ref_path = core.BASE / self.app.cfg.content_dir / self.app.cfg.lang / "cases.ini"
        if not ref_path.exists():
            messagebox.showinfo(
                "Reference Not Found",
                f"No reference file found at {ref_path.name}.",
            )
            return

        title, tables, tips = load_reference(core.read_ini(ref_path))
        guide_path = ref_path.with_name("guide.txt")
        topics = parse_guide(guide_path.read_text("utf-8")) if guide_path.exists() else []
        frame = self._open_reference_dialog(title)
        self._build_tab_bar(frame, tables, tips, topics)
        self._focus_reference(tab, row)

    def _focus_reference(self, tab, row):
        """Switch to a tab of the reference window and select the row that starts with ``row``."""
        if self.select_page is None:
            return
        if tab == GUIDE_TITLE and self.guide is not None:
            self.select_page(self.page_index[GUIDE_TITLE])
            self.guide.select_topic(row or "")
            return
        if tab not in self.trees:
            return
        self.select_page(self.page_index[tab])
        tree, table = self.trees[tab]
        for item in tree.get_children():
            if row and table["rows"][tree.index(item)][0].startswith(row):
                tree.selection_set(item)
                tree.see(item)
                break

    def _open_reference_dialog(self, title):
        """Create the reference window with its header, colour legend and Close button."""
        dialog = tk.Toplevel(self.app)
        self.dialog = dialog
        self.trees = {}
        dialog.title(title)
        dialog.geometry("1060x760")
        dialog.minsize(800, 560)
        dialog.transient(self.app)
        dialog.configure(bg=self.app.cget("background"))

        frame = ttk.Frame(dialog, padding=14)
        frame.pack(fill="both", expand=True)
        header = ttk.Frame(frame)
        header.pack(fill="x", pady=(0, 8))
        ttk.Label(header, text=title, font=self.app.big).pack(side="left")
        legend = ttk.Frame(header)
        legend.pack(side="right")
        for name, colour in self.app.pal["cases"].items():
            tk.Label(
                legend, text=f" {name} ", background=colour, foreground=self.app.pal["fg"]
            ).pack(side="left", padx=2)
        ttk.Button(frame, text="Close", command=dialog.destroy).pack(
            side="bottom", anchor="e", pady=(8, 0)
        )
        self._style_tree(ttk.Style(dialog))
        return frame

    def _build_tab_bar(self, frame, tables, tips, topics=()):
        """Build the coloured tab buttons and the pages they switch between."""
        tab_rows = tk.Frame(frame, bg=self.app.cget("background"))
        tab_rows.pack(fill="x")
        body = ttk.Frame(frame)
        body.pack(fill="both", expand=True)
        pages = [(table["title"], self._build_reference_page(body, table)) for table in tables]
        if tips:
            pages.append(("Quick rules", self._build_tips_page(body, tips)))
        self.guide = None
        if topics:
            self.guide = GuidePage(self.app, body, topics)
            pages.append((GUIDE_TITLE, self.guide.frame))
        self.page_index = {name: idx for idx, (name, _page) in enumerate(pages)}
        buttons = self._make_tab_buttons(tab_rows, pages)
        self.select_page = self._make_selector(buttons, pages)
        self.select_page(0)

    def _make_selector(self, buttons, pages):
        """Return select(i): show page i and highlight its tab button."""
        pal = self.app.pal

        def select(chosen):
            """Show one page and highlight its tab button."""
            for idx, (button, (_title, page)) in enumerate(zip(buttons, pages)):
                on = idx == chosen
                if on:
                    page.pack(fill="both", expand=True)
                else:
                    page.pack_forget()
                button.configure(
                    bg=pal["tab_on"] if on else pal["tab_off"],
                    fg="#ffffff" if on else pal["tab_fg"],
                    activebackground=pal["tab_on"] if on else pal["tab_hover"],
                    activeforeground="#ffffff" if on else pal["tab_fg"],
                    font=self.app.bold_font if on else self.app.normal_font,
                )

        return select

    def _make_tab_buttons(self, tab_rows, pages):
        """Create one button per page (all in one row when they fit); clicks call select_page."""
        per_row = self._tabs_per_row([name for name, _page in pages])
        buttons, tab_row = [], None
        for idx, (page_title, _page) in enumerate(pages):
            if idx % per_row == 0:
                tab_row = tk.Frame(tab_rows, bg=self.app.cget("background"))
                tab_row.pack(fill="x", pady=(0, 2))
            button = tk.Button(tab_row, text=page_title, relief="flat", borderwidth=0,
                               padx=self.tab_pad, pady=7,
                               command=lambda chosen=idx: self.select_page(chosen))
            button.pack(side="left", padx=(0, 2))
            buttons.append(button)
        return buttons

    def _tabs_per_row(self, titles):
        """Widen the window so every tab fits in one row (tighter tabs, then two rows, if not)."""
        bold = self.app.bold_font
        screen = self.dialog.winfo_screenwidth()
        for pad in (TAB_PAD, TAB_PAD_TIGHT):
            needed = sum(bold.measure(title) + pad * 2 + 4 for title in titles) + 60
            if needed <= screen - 40:
                self.tab_pad = pad
                self.dialog.geometry(f"{max(1060, needed)}x760")
                self.dialog.minsize(needed, 560)
                return len(titles)
        self.tab_pad = TAB_PAD_TIGHT
        return (len(titles) + 1) // 2

    def _build_reference_page(self, parent, table):
        """Build one table (table, example box, note) and return its frame."""
        tab = ttk.Frame(parent, padding=(0, 8))
        if table["note"]:
            ttk.Label(tab, text=table["note"], wraplength=900, foreground=self.app.pal["dim"]).pack(
                side="bottom", anchor="w", pady=(8, 0)
            )
        holder = ttk.Frame(tab)
        holder.pack(side="top", fill="both", expand=True)
        tree = self._make_reference_tree(holder, table)
        pal = self.app.pal
        box = tk.Text(tab, height=EXAMPLE_LINES, wrap="word", relief="flat", padx=10, pady=6,
                      background=pal["box"], foreground=pal["fg"], font=self.app.normal_font)
        box.pack(side="bottom", fill="x", pady=(8, 0), before=holder)
        self._bind_examples(tree, box, table)
        self.trees[table["title"]] = (tree, table)
        return tab

    def _style_tree(self, style):
        """Give the reference tables explicit colours so no theme can turn rows white or dim."""
        pal = self.app.pal
        field = pal["field"] or "#ffffff"
        style.configure("CaseRef.Treeview", rowheight=28, font=self.app.normal_font,
                        background=field, fieldbackground=field, foreground=pal["fg"])
        # Tk 8.6.9 ignores row-tag colours while the style maps colours for other states
        keep = [("selected", pal["tab_on"])]
        style.map("CaseRef.Treeview", background=keep, foreground=[("selected", "#ffffff")])

    def _make_reference_tree(self, holder, table):
        """Create the colour-coded table with its scroll bars inside ``holder``."""
        holder.rowconfigure(0, weight=1)
        holder.columnconfigure(0, weight=1)
        columns = table["columns"]
        tree = ttk.Treeview(holder, columns=columns, show="headings", style="CaseRef.Treeview")
        scroll_x = ttk.Scrollbar(holder, orient="horizontal", command=tree.xview)
        scroll_y = ttk.Scrollbar(holder, orient="vertical", command=tree.yview)
        tree.configure(xscrollcommand=scroll_x.set, yscrollcommand=scroll_y.set)
        for idx, col in enumerate(columns):
            longest = max([len(col)] + [len(row[idx]) for row in table["rows"]])
            tree.heading(col, text=col)
            tree.column(col, width=max(70, longest * 9 + 24), minwidth=60, anchor="w")
        pal = self.app.pal
        for name, colour in pal["cases"].items():
            tree.tag_configure(name, background=colour, foreground=pal["fg"])
        tree.tag_configure("plain", background=pal["field"] or "#ffffff", foreground=pal["fg"])
        for row in table["rows"]:
            tree.insert("", "end", values=row, tags=(case_tag(row[0]),))
        tree.grid(row=0, column=0, sticky="nsew")
        scroll_x.grid(row=1, column=0, sticky="ew")
        scroll_y.grid(row=0, column=1, sticky="ns")
        return tree

    def _bind_examples(self, tree, box, table):
        """Show the example sentences of whichever row is selected."""

        def show_examples(_event=None):
            """Fill the example box for the selected row."""
            chosen = tree.selection()
            if not chosen:
                return
            idx = tree.index(chosen[0])
            row = table["rows"][idx]
            label = "  \u00b7  ".join(row[: table["label_cols"]])
            pairs = table["examples"].get(table["keys"][idx], [])
            marks = self.app.pal["marks"]
            colour = marks.get(case_tag(row[0])) or self.app.pal["cases"].get(
                case_tag(row[0]), marks["default"])
            self._fill_examples(box, label, pairs, colour)

        tree.bind("<<TreeviewSelect>>", show_examples)
        first = tree.get_children()
        if first:
            tree.selection_set(first[0])

    def _build_tips_page(self, parent, tips):
        """Build the quick-rules page and return its frame."""
        tab = ttk.Frame(parent, padding=(4, 12))
        for tip in tips:
            ttk.Label(tab, text=f"\u2022  {tip}", wraplength=900, font=self.app.normal_font).pack(
                anchor="w", pady=3
            )
        return tab

    def _fill_examples(self, box, label, pairs, colour):
        """Write the heading and example sentences into the read-only text box."""
        box.configure(state="normal")
        box.delete("1.0", "end")
        box.tag_configure("head", font=self.app.bold_font)
        box.tag_configure("key", font=self.app.bold_font, background=colour,
                          foreground=self.app.pal["mark_fg"])
        box.tag_configure("english", foreground=self.app.pal["muted"])
        box.insert("end", f"Examples: {label}\n", "head")
        if not pairs:
            box.insert("end", "No examples for this row yet.", "english")
        for german, english in pairs:
            box.insert("end", "\u2022  ")
            for piece, marked in split_marked(german):
                box.insert("end", piece, "key" if marked else "")
            if english:
                box.insert("end", f"   \u2014 {english}", "english")
            box.insert("end", "\n")
        box.configure(state="disabled")
