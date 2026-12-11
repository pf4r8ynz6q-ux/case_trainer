"""Case Trainer GUI entrypoint - run with: python app.py"""
import tkinter as tk
import tkinter.font as tkf
from tkinter import messagebox, ttk

import core
from reference import ReferenceWindow, reference_target
from results import Results
from settings import SettingsDialog
from theme import LIGHT, apply_theme


FEEDBACK_MIN = 96
LEVEL_ORDER = ("A1", "A2", "B1", "B2", "C1", "C2")
LEVEL_NAMES = {"A1": "A1 - Beginner", "A2": "A2 - Elementary", "B1": "B1 - Intermediate"}
DAILY = "Daily practice"
OTHER = "Other"
MENU_HEADINGS = (
    ("#0", "Quiz", 470),
    ("n", "Questions", 90),
    ("tries", "Attempts", 80),
    ("best", "Best", 70),
    ("avg", "Avg", 70),
)


def level_rank(level):
    """Sort key: Daily practice, then A1 < A2 < B1 ..., unknown levels, then Other."""
    if level == DAILY:
        return 0
    if level in LEVEL_ORDER:
        return 1 + LEVEL_ORDER.index(level)
    return 50 if level != OTHER else 99


class App(tk.Tk):  # pylint: disable=too-many-ancestors,too-many-instance-attributes
    """Main application window for Case Trainer."""

    def __init__(self):
        """Initialize the application window, state variables, and main layout."""
        super().__init__()
        core.load_plugins()
        self.cfg = core.Config()
        core.apply_renames(self.cfg)
        self.hist = core.History(core.BASE / self.cfg.history_file)

        self.quizzes = []
        self.quiz = None
        self.order = []
        self.pos = 0
        self.items = []
        self.entries = []
        self.last = None
        self.feedback_label = None
        self.btn = None
        self.phase = 0  # 0 answering, 1 retyping a missed answer, 2 ready for the next one
        self.main_len = 0  # questions of the scored round (second-chance ones come after)
        self.missed_idx = []
        self.skip_btn = None
        self.ref_btn = None
        self.bold_font = None
        self.note_label = None
        self.tree = None
        self.quiz_by_id = {}
        self.pal = LIGHT
        self.menu_sort = ("#0", False, False)  # column, descending, chosen by the user
        self.cover = {}  # per-level progress, filled in when the menu is drawn
        self.reference = ReferenceWindow(self)
        self.results = Results(self)
        self.settings = SettingsDialog(self)
        self._restore_state()

        self.title(f"Case Trainer ({self.cfg.lang})")
        self.geometry(self.state.get("geometry") or self.cfg.size)
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.big = tkf.Font()
        self.hint_font = tkf.Font(slant="italic")
        self.normal_font = tkf.nametofont("TkDefaultFont")
        self.bold_font = tkf.Font(font=self.normal_font, weight="bold")
        self.default_theme = ttk.Style(self).theme_use()
        self.default_bg = self.cget("background")
        self.apply_fonts()
        apply_theme(self, self.cfg.theme)
        self.box = ttk.Frame(self, padding=16)
        self.box.pack(fill="both", expand=True)
        self._setup_menu()
        self.menu()

    def _restore_state(self):  # pylint: disable=attribute-defined-outside-init
        """Load state.json: hidden levels, menu open state and sort, plus the menu variables."""
        self.state = core.State(core.BASE / self.cfg.state_file)
        hidden = self.state.get("hidden_levels", [])
        self.level_vars = {level: tk.BooleanVar(value=False) for level in hidden}
        self.menu_open = dict(self.state.get("menu_open", {}))  # group iid -> expanded?
        saved_sort = self.state.get("menu_sort", ["#0", False, False])
        self.menu_sort = tuple(saved_sort)  # column, descending, chosen by the user
        self.cover = {}
        self.search_var = tk.StringVar(value="")
        self.search_var.trace_add("write", self._on_search)
        self.dark_var = tk.BooleanVar(value=self.cfg.theme == "dark")

    def apply_fonts(self):
        """Set every font to the configured size."""
        for name in ("TkDefaultFont", "TkTextFont", "TkHeadingFont"):
            tkf.nametofont(name).configure(size=self.cfg.font)
        self.big.configure(size=self.cfg.font + 7)
        self.hint_font.configure(size=self.cfg.font)
        self.bold_font.configure(size=self.cfg.font)

    def _on_close(self):
        """Remember the window size, then quit."""
        self.state.set("geometry", self.geometry().split("+")[0])
        self.destroy()

    def toggle_theme(self):
        """View > Dark mode: switch the look and rebuild the menu."""
        name = "dark" if self.dark_var.get() else "light"
        core.save_settings({"Theme": name})
        self.cfg = core.Config()
        apply_theme(self, name)
        self.menu()

    def clear(self):
        """Clear existing child widgets from the content frame."""
        self.unbind("<Return>")
        for widget in self.box.winfo_children():
            widget.destroy()

    # ---------- menu ----------
    def menu(self):
        """Display the quiz selection menu and overall statistics."""
        self.clear()
        self.cfg = core.Config()
        self.quizzes, errors = core.discover(self.cfg)
        ttk.Label(self.box, text="Choose a quiz", font=self.big).pack(anchor="w")
        self._due_banner()
        self._level_filter()
        self._search_box()
        tree = ttk.Treeview(
            self.box, columns=("n", "tries", "best", "avg"), height=12, selectmode="browse"
        )
        for col, _title, width in MENU_HEADINGS:
            tree.column(col, width=width, anchor="w" if col == "#0" else "center")
        tree.pack(fill="both", expand=True, pady=8)

        quiz_by_id = {quiz.id: quiz for quiz in self.quizzes}
        self.tree = tree
        self.quiz_by_id = quiz_by_id
        self._populate_tree(tree)
        self._restore_selection(tree)
        tree.bind("<<TreeviewSelect>>", self._remember_selection)

        frame_bar = ttk.Frame(self.box)
        frame_bar.pack(anchor="w")
        ttk.Button(
            frame_bar,
            text="Start round",
            command=lambda: self._on_quiz_action(tree, quiz_by_id, self.start),
        ).pack(side="left")

        tree.bind(
            "<Double-1>",
            lambda _event: self._on_tree_double_click(tree, quiz_by_id),
        )
        for button in ("<Button-3>", "<Button-2>", "<Control-Button-1>"):
            tree.bind(button, self._on_tree_right_click)
        if errors:
            ttk.Label(self.box, text="\n".join(errors), foreground="red").pack(anchor="w", pady=6)
        if not self.quizzes and not errors:
            content_path = core.BASE / self.cfg.content_dir / self.cfg.lang
            ttk.Label(
                self.box,
                text=f"No quizzes found in {content_path}",
            ).pack(anchor="w")

    def _due_count(self):
        """How many answered questions are due for review today (vocabulary has its own)."""
        prompts = {
            quiz.id: {question["prompt"] for question in quiz.questions}
            for quiz in self.quizzes if quiz.type_id not in ("mix", "vocab")
        }
        return sum(
            1 for quiz_id, prompt in self.hist.due(self.cfg.lang)
            if prompt in prompts.get(quiz_id, ())
        )

    def _due_banner(self):
        """One line above the list: what is due today, with a button to review it."""
        due = self._due_count()
        row = ttk.Frame(self.box)
        row.pack(fill="x", pady=(6, 0))
        review = next((quiz for quiz in self.quizzes if getattr(quiz, "due_only", False)), None)
        if due and review is not None:
            plural = "" if due == 1 else "s"
            ttk.Label(row, text=f"Due for review today: {due} question{plural}",
                      font=self.bold_font).pack(side="left", padx=(0, 10))
            ttk.Button(row, text="Review now", command=lambda: self.start(review)).pack(
                side="left"
            )
        else:
            ttk.Label(row, text="Nothing is due for review today.",
                      foreground=self.pal["muted"]).pack(side="left")

    def _search_box(self):
        """Search field that narrows the quiz list as you type."""
        row = ttk.Frame(self.box)
        row.pack(fill="x", pady=(6, 0))
        ttk.Label(row, text="Search:").pack(side="left", padx=(0, 6))
        ttk.Entry(row, textvariable=self.search_var, width=28).pack(side="left")
        ttk.Button(row, text="Clear", command=lambda: self.search_var.set("")).pack(
            side="left", padx=6
        )

    def _on_search(self, *_args):
        """Refill the list while typing in the search box."""
        if self.tree is not None and self.tree.winfo_exists():
            self._populate_tree(self.tree)

    def _restore_selection(self, tree):
        """Select the quiz that was selected last time (if it is still listed)."""
        last = self.state.get("last_quiz")
        if last in self.quiz_by_id and tree.exists(last):
            tree.selection_set(last)
            tree.focus(last)
            tree.see(last)

    def _remember_selection(self, _event=None):
        """Remember which quiz was selected for the next start."""
        chosen = self.tree.focus()
        if chosen in self.quiz_by_id:
            self.state.set("last_quiz", chosen)

    def _on_level_toggle(self):
        """A level check box changed: remember it and refill the list."""
        hidden = sorted(level for level, var in self.level_vars.items() if not var.get())
        self.state.set("hidden_levels", hidden)
        self._populate_tree(self.tree)

    def _level_filter(self):
        """Row of check buttons that show or hide whole levels."""
        levels = sorted({quiz.level for quiz in self.quizzes if quiz.level and
                         quiz.type_id != "mix"}, key=level_rank)
        if not levels:
            return
        level_row = ttk.Frame(self.box)
        level_row.pack(anchor="w", pady=(4, 0))
        ttk.Label(level_row, text="Show levels:").pack(side="left", padx=(0, 8))
        for level in levels:
            var = self.level_vars.setdefault(level, tk.BooleanVar(value=True))
            ttk.Checkbutton(
                level_row, text=level, variable=var, command=self._on_level_toggle
            ).pack(side="left", padx=4)

    def _menu_rows(self):
        """One record per quiz with the numbers the menu shows and sorts by."""
        rows = []
        for quiz in self.quizzes:
            runs = self.hist.runs(quiz.id, self.cfg.lang)
            pct = [100 * run["score"] / run["total"] for run in runs if run["total"]]
            rows.append({
                "quiz": quiz, "tries": len(runs), "n": len(quiz.questions),
                "best": max(pct) if pct else -1,
                "avg": sum(pct) / len(pct) if pct else -1,
            })
        return rows

    def _sorted_rows(self, rows):
        """Order quizzes inside a group by the chosen heading (default: file order)."""
        col, descending, chosen = self.menu_sort
        if col != "#0":
            return sorted(rows, key=lambda row: (row[col], row["quiz"].id), reverse=descending)
        if chosen:
            return sorted(rows, key=lambda row: row["quiz"].title.lower(), reverse=descending)
        return sorted(rows, key=lambda row: row["quiz"].id)

    def _sort_menu(self, column):
        """Heading click: sort by that column, click again to reverse."""
        old, descending, _chosen = self.menu_sort
        if column == old:
            descending = not descending
        else:
            descending = column != "#0"  # numbers: best first; titles: A-Z
        self.menu_sort = (column, descending, True)
        self.state.set("menu_sort", list(self.menu_sort))
        self._populate_tree(self.tree)

    def _group_node(self, parent, iid, text, default_open):
        """Insert a group row once (kept open or closed as the user left it)."""
        if not self.tree.exists(iid):
            searching = bool(self.search_var.get().strip())
            is_open = True if searching else self.menu_open.get(iid, default_open)
            self.tree.insert(parent, "end", iid=iid, text=text, open=is_open)
        return iid

    def _menu_groups(self):
        """Map (level, kind) to the quiz rows shown there, honouring hidden levels."""
        groups = {}
        query = self.search_var.get().strip().lower()
        for row in self._menu_rows():
            quiz = row["quiz"]
            if query and query not in f"{quiz.title} {quiz.level} {quiz.description}".lower():
                continue
            if quiz.type_id == "mix":
                groups.setdefault((DAILY, ""), []).append(row)
                continue
            level = quiz.level or OTHER
            if level in self.level_vars and not self.level_vars[level].get():
                continue
            kind = "Vocabulary" if quiz.type_id == "vocab" else "Grammar and practice"
            groups.setdefault((level, kind), []).append(row)
        return groups

    def _level_label(self, level):
        """Level name with a small progress bar: how much was seen and how much was right."""
        label = LEVEL_NAMES.get(level, level)
        info = self.cover.get(level)
        if not info or not info["total"]:
            return label
        seen = 100 * info["seen"] // info["total"]
        meter = "\u2588" * (seen // 10) + "\u2591" * (10 - seen // 10)
        label += f"    {meter}  {seen}% seen"
        if info["seen"]:
            label += f"  \u00b7  {100 * info['right'] // info['seen']}% right"
        return label

    def _insert_group(self, level, kind, rows):
        """Add one group (level + kind) with its quizzes to the menu tree."""
        if level == DAILY:
            parent = self._group_node("", "lvl:" + DAILY, DAILY, True)
        else:
            top = self._group_node("", "lvl:" + level, self._level_label(level), True)
            parent = self._group_node(
                top, f"{top}:{kind}", f"{kind} ({len(rows)})", kind != "Vocabulary"
            )
        for row in rows:
            best = f"{row['best']:.0f}%" if row["best"] >= 0 else "-"
            avg = f"{row['avg']:.0f}%" if row["avg"] >= 0 else "-"
            self.tree.insert(parent, "end", iid=row["quiz"].id, text=row["quiz"].title,
                             values=(row["n"] or "-", row["tries"], best, avg))

    def _populate_tree(self, tree):
        """Fill the menu: Daily practice first, then A1 / A2 / B1 with Grammar and Vocabulary."""
        tree.delete(*tree.get_children())
        self.cover = self.hist.coverage(self.cfg.lang, self.quizzes)
        col, descending, chosen = self.menu_sort
        for key, title, _width in MENU_HEADINGS:
            arrow = (" \u25bc" if descending else " \u25b2") if chosen and key == col else ""
            tree.heading(key, text=title + arrow, command=lambda c=key: self._sort_menu(c))
        groups = self._menu_groups()
        for level, kind in sorted(groups, key=lambda g: (level_rank(g[0]), g[1])):
            self._insert_group(level, kind, self._sorted_rows(groups[(level, kind)]))
        tree.bind("<<TreeviewOpen>>", lambda _e: self._remember_open(tree, True))
        tree.bind("<<TreeviewClose>>", lambda _e: self._remember_open(tree, False))

    def _remember_open(self, tree, is_open):
        """Keep groups expanded or collapsed when the menu is rebuilt."""
        self.menu_open[tree.focus()] = is_open
        self.state.set("menu_open", self.menu_open)

    def _on_quiz_action(self, tree, quiz_by_id, action):
        """Execute an action on the currently focused quiz in the tree."""
        selected_quiz = quiz_by_id.get(tree.focus())
        if selected_quiz:
            action(selected_quiz)
        else:
            messagebox.showinfo("Pick a quiz", "Select a quiz first.")

    def _on_tree_double_click(self, tree, quiz_by_id):
        """Start the selected quiz upon double-clicking a tree row."""
        selected_quiz = quiz_by_id.get(tree.focus())
        if selected_quiz:
            self.start(selected_quiz)

    def _on_tree_right_click(self, event):
        """Right-click on a quiz: select it and offer take / weak spots / stats."""
        row = self.tree.identify_row(event.y)
        quiz = self.quiz_by_id.get(row)
        if quiz is None:
            return
        self.tree.selection_set(row)
        self.tree.focus(row)
        popup = tk.Menu(self, tearoff=0)
        popup.add_command(label="Take quiz", command=lambda: self.start(quiz))
        popup.add_command(label="Review weak spots", command=lambda: self.review(quiz))
        popup.add_command(label="Stats", command=lambda: self.stats(quiz))
        try:
            popup.tk_popup(event.x_root, event.y_root)
        finally:
            popup.grab_release()

    def _setup_menu(self):
        """Create the top menu bar with File, Review, and Case Reference options."""
        menubar = tk.Menu(self)
        file_menu = tk.Menu(menubar, tearoff=0)
        file_menu.add_command(label="Reload files", command=self.menu)
        file_menu.add_command(label="Settings...", command=self.settings.show)
        file_menu.add_separator()
        file_menu.add_command(label="Clear quiz results", command=self.clear_results)
        menubar.add_cascade(label="File", menu=file_menu)

        review_menu = tk.Menu(menubar, tearoff=0)
        review_menu.add_command(label="Review weak spots", command=self._menu_review)
        review_menu.add_command(label="Stats", command=self._menu_stats)
        review_menu.add_command(label="Readiness (all quizzes)", command=self.readiness)
        review_menu.add_command(label="Common mistakes (all quizzes)",
                                command=self.results.mistakes_all)
        review_menu.add_command(label="Progress over time", command=self.results.progress)
        menubar.add_cascade(label="Review", menu=review_menu)

        view_menu = tk.Menu(menubar, tearoff=0)
        view_menu.add_checkbutton(
            label="Dark mode", variable=self.dark_var, command=self.toggle_theme
        )
        menubar.add_cascade(label="View", menu=view_menu)
        menubar.add_command(label="Case reference", command=self.show_case_reference)
        menubar.add_command(label="Grammar guide",
                            command=lambda: self.show_case_reference("Grammar guide"))
        self.config(menu=menubar)

    def _menu_review(self):
        """Open weak spots review for the selected quiz from the menu bar."""
        selected_quiz = None
        if self.tree is not None and self.tree.winfo_exists():
            selected_quiz = self.quiz_by_id.get(self.tree.focus())
        if not selected_quiz and self.quiz is not None:
            selected_quiz = self.quiz
        if selected_quiz:
            self.review(selected_quiz)
        else:
            messagebox.showinfo("Pick a quiz", "Select a quiz first.")

    def _menu_stats(self):
        """Open stats for the selected quiz from the menu bar."""
        selected_quiz = None
        if self.tree is not None and self.tree.winfo_exists():
            selected_quiz = self.quiz_by_id.get(self.tree.focus())
        if not selected_quiz and self.quiz is not None:
            selected_quiz = self.quiz
        if selected_quiz:
            self.stats(selected_quiz)
        else:
            messagebox.showinfo("Pick a quiz", "Select a quiz first.")

    def clear_results(self):
        """Confirm and clear all quiz attempt history."""
        if messagebox.askyesno(
            "Clear Quiz Results",
            "Are you sure you want to clear all quiz results and history?",
        ):
            self.hist.clear()
            self.menu()
            messagebox.showinfo(
                "Quiz Results Cleared", "All quiz results have been cleared."
            )

    def show_case_reference(self, tab=None, row=None):
        """Open the grammar reference (optionally at a tab and row)."""
        self.reference.show(tab, row)

    # ---------- quiz flow ----------
    def start(self, quiz, only=None):
        """Start a quiz session with the given quiz and optional question indices."""
        self.quiz = quiz
        self.order = quiz.pick(only)
        if not self.order:
            messagebox.showinfo(
                "Nothing to practice",
                getattr(quiz, "empty_message", "This quiz has no questions to draw from."),
            )
            return
        self.pos = 0
        self.items = []
        self.main_len = len(self.order)
        self.missed_idx = []
        self.show_q()

    def review(self, quiz):
        """Start a review round containing only recently missed questions."""
        weak = self.hist.weak(quiz.id, self.cfg.lang)
        indices = [idx for idx, question in enumerate(quiz.questions) if question["prompt"] in weak]
        if not indices:
            messagebox.showinfo("Nothing to review", "No weak spots yet. Take a round first")
            return
        self.start(quiz, indices)

    def show_q(self):
        """Render the current question: header, question card, feedback area and buttons."""
        self.clear()
        quiz = self.quiz
        question = quiz.questions[self.order[self.pos]]
        self._question_header(quiz)
        card = self._question_card(quiz, question)
        self._answer_boxes(card, quiz, question)
        self._special_keys(card)
        self._feedback_and_buttons()
        self.bind("<Return>", lambda _event: self.advance())
        self.phase = 0

    def _question_header(self, quiz):
        """Quiz title, progress text and progress bar."""
        top = ttk.Frame(self.box)
        top.pack(fill="x")
        ttk.Label(top, text=quiz.title, font=self.bold_font).pack(side="left")
        done = sum(1 for item in self.items if item["ok"])
        if self.pos < self.main_len:
            where = f"Question {self.pos + 1} of {self.main_len}   \u00b7   {done} correct"
        else:
            where = (f"Second chance {self.pos - self.main_len + 1} of "
                     f"{len(self.order) - self.main_len}   \u00b7   not scored")
        ttk.Label(top, text=where).pack(side="right")
        if quiz.description:
            holder = ttk.Frame(self.box)
            holder.pack(fill="x", pady=(2, 0))
            self._fluid(ttk.Label(
                holder, text=quiz.description, foreground=self.pal["muted"],
                font=self.hint_font, wraplength=740,
            )).pack(anchor="w")
        ttk.Progressbar(self.box, maximum=len(self.order), value=self.pos).pack(
            fill="x", pady=(8, 12)
        )

    def _question_card(self, quiz, question):
        """White card with the instruction, the prompt and the hint; returns its inner frame."""
        card = tk.Frame(self.box, bg=self.pal["card"], highlightthickness=1,
                        highlightbackground=self.pal["edge"])
        card.pack(fill="x")
        inner = tk.Frame(card, bg=self.pal["card"])
        inner.pack(fill="x", padx=24, pady=18)
        instructions = quiz.instructions_for(question)
        if instructions:
            self._card_label(inner, instructions, muted=True, font=self.normal_font).pack(
                anchor="w"
            )
        prompt_font = self.big if quiz.prompt_big else self.normal_font
        self._card_label(inner, quiz.display(question), font=prompt_font).pack(
            anchor="w", pady=(10, 4)
        )
        if self.cfg.show_hint and question.get("hint"):
            self._card_label(
                inner, f"Hint:  {question['hint']}", muted=True, font=self.hint_font
            ).pack(anchor="w")
        return inner

    @staticmethod
    def _fluid(label, pad=4):
        """Re-wrap a label whenever the frame holding it changes width (resizable window)."""
        def rewrap(event):
            label.configure(wraplength=max(200, event.width - pad))

        label.master.bind("<Configure>", rewrap, add="+")
        return label

    def _card_label(self, parent, text, muted=False, **options):
        """A label on the question card (grey when ``muted``)."""
        return self._fluid(tk.Label(
            parent, text=text, bg=self.pal["card"], fg=self.pal["muted" if muted else "fg"],
            wraplength=700, justify="left", **options,
        ))

    def _answer_boxes(self, parent, quiz, question):
        """One entry box per blank (numbered when there are several), four per row."""
        grid = tk.Frame(parent, bg=self.pal["card"])
        grid.pack(anchor="w", pady=(14, 0))
        count = quiz.n_inputs(question)
        self.entries = []
        for idx in range(count):
            cell = tk.Frame(grid, bg=self.pal["card"])
            cell.grid(row=idx // 4, column=idx % 4, padx=(0, 12), pady=(0, 8), sticky="w")
            if count > 1:
                tk.Label(cell, text=f"({idx + 1})", bg=self.pal["card"], fg=self.pal["muted"],
                         font=self.hint_font).pack(anchor="w")
            entry = ttk.Entry(cell, width=quiz.entry_width_for(question), font=self.big)
            entry.pack(anchor="w")
            entry.bind("<FocusIn>", lambda _event, current=entry: setattr(self, "last", current))
            self.entries.append(entry)
        self.last = self.entries[0]
        self.last.focus_set()

    def _special_keys(self, parent):
        """Buttons that insert special characters (umlauts, ß) into the active box."""
        keys = tk.Frame(parent, bg=self.pal["card"])
        keys.pack(anchor="w", pady=(2, 0))
        self._card_label(keys, "Insert:", muted=True, font=self.hint_font).pack(
            side="left", padx=(0, 6)
        )
        for char in self.cfg.special:
            ttk.Button(
                keys,
                text=char,
                width=3,
                takefocus=False,
                command=lambda character=char: self.ins(character),
            ).pack(side="left")

    def _feedback_and_buttons(self):
        """Feedback area (keeps a minimum height so buttons do not jump) and action buttons."""
        neutral = self.cget("background")
        area = tk.Frame(self.box, bg=neutral)
        area.pack(fill="x", pady=(14, 0))
        tk.Frame(area, width=1, height=FEEDBACK_MIN, bg=neutral).pack(side="left")
        text_box = tk.Frame(area, bg=neutral)
        text_box.pack(side="left", fill="both", expand=True)
        self.feedback_label = self._fluid(tk.Label(
            text_box, text="", bg=neutral, fg=self.pal["fg"], font=self.big,
            wraplength=720, justify="left", anchor="w",
        ), pad=32)
        self.feedback_label.pack(fill="x", padx=14, pady=(8, 2))
        self.note_label = self._fluid(tk.Label(
            text_box, text="", bg=neutral, fg=self.pal["dim"], font=self.normal_font,
            wraplength=720, justify="left", anchor="w",
        ), pad=32)
        self.note_label.pack(fill="x", padx=14)
        buttons = ttk.Frame(self.box)
        buttons.pack(fill="x", pady=(12, 0))
        self.btn = ttk.Button(buttons, text="Check", command=self.advance)
        self.btn.pack(side="left", padx=(0, 8))
        self.skip_btn = ttk.Button(buttons, text="I don't know", command=self.skip)
        self.skip_btn.pack(side="left", padx=(0, 8))
        self.ref_btn = ttk.Button(
            buttons, text="See in reference", command=self.open_reference, state="disabled"
        )
        self.ref_btn.pack(side="left", padx=(0, 8))
        ttk.Button(buttons, text="Back to menu", command=self.confirm_exit).pack(side="left")
        ttk.Label(buttons, text="Press Enter to check, and again to continue",
                  foreground=self.pal["muted"], font=self.hint_font).pack(side="right")

    def _tint(self, widget, colour):
        """Give the feedback area and everything inside it the same background."""
        widget.configure(bg=colour)
        for child in widget.winfo_children():
            self._tint(child, colour)

    def ins(self, char):
        """Insert a special character into the currently active input field."""
        if self.last is not None and str(self.last["state"]) == "normal":
            self.last.insert("insert", char)
            self.last.focus_set()

    def confirm_exit(self):
        """Prompt to confirm exiting the current quiz without saving progress."""
        if messagebox.askyesno(
            "Exit Quiz", "Are you sure you want to exit? Your progress will not be saved."
        ):
            self.menu()

    def _show_feedback(self, question, given, is_ok):
        """Colour the feedback area and show the result, what was typed, and the note."""
        details = []
        if not is_ok:
            details.append(f"You typed:  {', '.join(given).strip(', ') or '(nothing)'}")
        if self.cfg.show_note and question["note"]:
            details.append(question["note"])
        text = (
            "\u2713  Correct!" if is_ok
            else f"\u2717  Answer:  {self.quiz.answer_text(question)}"
        )
        tint = self.pal["ok_tint"] if is_ok else self.pal["bad_tint"]
        self._tint(self.feedback_label.master.master, tint)
        self.feedback_label.config(text=text, fg=self.pal["ok_fg"] if is_ok else self.pal["bad_fg"])
        self.note_label.config(text="\n".join(details))

    def _current(self):
        """The question being shown (from the quiz, or from the mix's source quiz)."""
        return self.quiz.questions[self.order[self.pos]]

    def advance(self):
        """Check the answer, check a retyped answer, or move on, depending on the phase."""
        if self.phase == 0:
            self._grade([entry.get() for entry in self.entries])
        elif self.phase == 1:
            self._grade_retype([entry.get() for entry in self.entries])
        else:
            self._next_question()

    def skip(self):
        """'I don't know' (counts as wrong, no guessing) or 'Skip' while retyping."""
        if self.phase == 0:
            self._grade([""] * len(self.entries), skipped=True)
        elif self.phase == 1:
            self._lock_question()

    def _grade(self, given, skipped=False):
        """Score the first attempt, show the feedback, then ask for a retype after a miss."""
        quiz = self.quiz
        question = self._current()
        is_ok = False if skipped else quiz.check(question, given)
        if self.pos < self.main_len:  # second-chance answers are practice only
            self.items.append(
                {
                    "q": question["prompt"],
                    "ok": is_ok,
                    "given": ", ".join(given),
                    "a": quiz.answer_text(question),
                    "tags": question["tags"],
                }
            )
            if not is_ok:
                self.missed_idx.append(self.order[self.pos])
        self._show_feedback(question, given, is_ok)
        source = question.get("_quiz", quiz)
        self.ref_btn.config(state="normal" if reference_target(source, question) else "disabled")
        if is_ok or not self.cfg.retype:
            self._lock_question()
            return
        for entry in self.entries:
            entry.config(state="normal")
            entry.delete(0, "end")
        self.last = self.entries[0]
        self.last.focus_set()
        self.note_label.config(
            text=self.note_label.cget("text") + "\nNow type the correct answer to lock it in."
        )
        self.btn.config(text="Check again")
        self.skip_btn.config(text="Skip")
        self.phase = 1

    def _grade_retype(self, given):
        """After a miss: the retyped answer must be right before moving on."""
        question = self._current()
        if self.quiz.check(question, given):
            self.feedback_label.config(
                text=f"\u2713  Got it:  {self.quiz.answer_text(question)}", fg=self.pal["ok_fg"]
            )
            self._tint(self.feedback_label.master.master, self.pal["ok_tint"])
            self.note_label.config(text=question["note"] if self.cfg.show_note else "")
            self._lock_question()
        else:
            self.note_label.config(
                text="Not quite. Look at the answer above and type it exactly (or press Skip)."
            )

    def _lock_question(self):
        """Question finished: lock the boxes and offer Next / Finish."""
        for entry in self.entries:
            entry.config(state="disabled")
        self.btn.config(text="Next" if self.pos + 1 < len(self.order) else "Finish")
        self.skip_btn.config(state="disabled")
        self.phase = 2

    def _next_question(self):
        """Go to the next question; after the scored round, replay the misses once."""
        self.pos += 1
        if self.pos == self.main_len and self.cfg.second_chance and self.missed_idx:
            self.order = self.order + list(dict.fromkeys(self.missed_idx))
        if self.pos < len(self.order):
            self.show_q()
        else:
            self.finish()

    def open_reference(self):
        """Open the case reference at the table and row that explain this question."""
        question = self._current()
        target = reference_target(question.get("_quiz", self.quiz), question)
        if target:
            self.show_case_reference(*target)

    # ---------- results / stats ----------
    def finish(self):
        """Show the summary of the finished round."""
        self.results.finish()

    def readiness(self):
        """Show accuracy per area across all quizzes."""
        self.results.readiness()

    def stats(self, quiz):
        """Show the statistics of one quiz."""
        self.results.stats(quiz)


if __name__ == "__main__":
    App().mainloop()
