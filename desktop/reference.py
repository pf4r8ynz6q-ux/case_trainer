"""The tabbed grammar reference window (articles, pronouns, prepositions, examples)."""
import tkinter as tk
from tkinter import messagebox, ttk

from casetrainer import core
from casetrainer.refdata import (GUIDE_TITLE, case_tag, load_reference, parse_guide,
                                 row_matches, split_marked)
from desktop.guide import GuidePage

EXAMPLE_LINES = 8
TAB_PAD = 14  # horizontal padding inside every tab button
TAB_PAD_TIGHT = 7  # used when the screen is too narrow for the normal padding
TAB_PAD_MIN = 3  # last step before the tabs wrap onto two rows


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
            cells = table["rows"][tree.index(item)]
            if row and row_matches(cells, row):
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
        for pad in (TAB_PAD, TAB_PAD_TIGHT, TAB_PAD_MIN):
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
        self._fill_tree(tree, table)
        tree.grid(row=0, column=0, sticky="nsew")
        scroll_x.grid(row=1, column=0, sticky="ew")
        scroll_y.grid(row=0, column=1, sticky="ns")
        return tree

    def _fill_tree(self, tree, table):
        """Define the row colours (cases, then bands for rows without a case) and add the rows."""
        pal = self.app.pal
        for name, colour in pal["cases"].items():
            tree.tag_configure(name, background=colour, foreground=pal["fg"])
        tree.tag_configure("plain", background=pal["field"] or "#ffffff", foreground=pal["fg"])
        for idx, band in enumerate(pal["bands"]):
            tree.tag_configure(f"band{idx}", background=band, foreground=pal["fg"])
        plain = 0
        for row in table["rows"]:
            tag = case_tag(row[0])
            if tag == "plain":  # no case colour: cycle through the band colours instead
                tag = f"band{plain % len(pal['bands'])}"
                plain += 1
            tree.insert("", "end", values=row, tags=(tag,))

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
