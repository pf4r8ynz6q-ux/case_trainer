"""Case Trainer GUI entrypoint - run with: python app.py"""
import tkinter as tk
import tkinter.font as tkf
from tkinter import messagebox, ttk

import core


class App(tk.Tk):  # pylint: disable=too-many-ancestors,too-many-instance-attributes
    """Main application window for Case Trainer."""

    def __init__(self):
        """Initialize the application window, state variables, and main layout."""
        super().__init__()
        core.load_plugins()
        self.cfg = core.Config()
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
        self.checked = False
        self.ref_dialog = None
        self.tree = None
        self.quiz_by_id = {}

        self.title(f"Case Trainer ({self.cfg.lang})")
        self.geometry(self.cfg.size)
        for name in ("TkDefaultFont", "TkTextFont", "TkHeadingFont"):
            tkf.nametofont(name).configure(size=self.cfg.font)
        self.big = tkf.Font(size=self.cfg.font + 7)
        self.hint_font = tkf.Font(size=self.cfg.font, slant="italic")
        self.box = ttk.Frame(self, padding=16)
        self.box.pack(fill="both", expand=True)
        self._setup_menu()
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
        tree = ttk.Treeview(self.box, columns=("n", "tries", "best", "avg"), height=12)
        for col, title, width in (
            ("#0", "Quiz", 380),
            ("n", "Questions", 90),
            ("tries", "Attempts", 80),
            ("best", "Best", 70),
            ("avg", "Avg", 70),
        ):
            tree.heading(col, text=title)
            tree.column(col, width=width, anchor="w" if col == "#0" else "center")
        tree.pack(fill="both", expand=True, pady=8)

        quiz_by_id = {quiz.id: quiz for quiz in self.quizzes}
        self.tree = tree
        self.quiz_by_id = quiz_by_id
        self._populate_tree(tree)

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
        if errors:
            ttk.Label(self.box, text="\n".join(errors), foreground="red").pack(anchor="w", pady=6)
        if not self.quizzes and not errors:
            content_path = core.BASE / self.cfg.content_dir / self.cfg.lang
            ttk.Label(
                self.box,
                text=f"No quizzes found in {content_path}",
            ).pack(anchor="w")

    def _populate_tree(self, tree):
        """Populate the quiz selection tree with available quizzes and attempt stats."""
        for type_id, quiz_cls in core.REGISTRY.items():
            group = [quiz for quiz in self.quizzes if quiz.type_id == type_id]
            if not group:
                continue
            tree.insert("", "end", iid="type:" + type_id, text=quiz_cls.type_name, open=True)
            for quiz_item in group:
                runs = self.hist.runs(quiz_item.id, self.cfg.lang)
                pct = [100 * run["score"] / run["total"] for run in runs if run["total"]]
                best = f"{max(pct):.0f}%" if pct else "-"
                avg = f"{sum(pct) / len(pct):.0f}%" if pct else "-"
                tree.insert(
                    "type:" + type_id,
                    "end",
                    iid=quiz_item.id,
                    text=quiz_item.title,
                    values=(len(quiz_item.questions), len(runs), best, avg),
                )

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

    def _setup_menu(self):
        """Create the top menu bar with File, Review, and Case Reference options."""
        menubar = tk.Menu(self)
        file_menu = tk.Menu(menubar, tearoff=0)
        file_menu.add_command(label="Reload files", command=self.menu)
        file_menu.add_separator()
        file_menu.add_command(label="Clear quiz results", command=self.clear_results)
        menubar.add_cascade(label="File", menu=file_menu)

        review_menu = tk.Menu(menubar, tearoff=0)
        review_menu.add_command(label="Review weak spots", command=self._menu_review)
        review_menu.add_command(label="Stats", command=self._menu_stats)
        menubar.add_cascade(label="Review", menu=review_menu)

        menubar.add_command(label="Case reference", command=self.show_case_reference)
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

    @staticmethod
    def _populate_case_reference(tree, parser):
        """Populate the case reference treeview with styled zebra rows."""
        if not parser.has_section("rows"):
            return
        for idx, line in enumerate(parser["rows"].values()):
            parts = [part.strip() for part in line.split("|")]
            tag = "even" if idx % 2 == 0 else "odd"
            tree.insert("", "end", values=parts, tags=(tag,))

    def show_case_reference(self):
        """Display a reference dialog with German grammatical cases."""
        if self.ref_dialog is not None and self.ref_dialog.winfo_exists():
            self.ref_dialog.lift()
            return

        ref_path = core.BASE / self.cfg.content_dir / self.cfg.lang / "cases.ini"
        if not ref_path.exists():
            messagebox.showinfo(
                "Reference Not Found",
                f"No reference file found at {ref_path.name}.",
            )
            return

        parser = core.read_ini(ref_path)
        title = parser.get("reference", "title", fallback="German Cases Reference")
        raw_cols = parser.get("reference", "columns", fallback="Case, Question, Role")
        columns = [col.strip() for col in raw_cols.split(",")]

        dialog = tk.Toplevel(self)
        self.ref_dialog = dialog
        dialog.title(title)
        dialog.geometry("1200x340")
        dialog.minsize(850, 260)
        dialog.transient(self)

        frame = ttk.Frame(dialog, padding=14)
        frame.pack(fill="both", expand=True)

        ttk.Label(frame, text=title, font=self.big).pack(anchor="w", pady=(0, 8))
        ttk.Button(frame, text="Close", command=dialog.destroy).pack(
            side="bottom", anchor="e", pady=(8, 0)
        )

        style = ttk.Style(dialog)
        style.configure("CaseRef.Treeview", rowheight=28)

        table_frame = ttk.Frame(frame)
        table_frame.pack(side="top", fill="both", expand=True)
        table_frame.rowconfigure(0, weight=1)
        table_frame.columnconfigure(0, weight=1)

        tree = ttk.Treeview(
            table_frame, columns=columns, show="headings", height=4, style="CaseRef.Treeview"
        )
        h_scroll = ttk.Scrollbar(table_frame, orient="horizontal", command=tree.xview)
        tree.configure(xscrollcommand=h_scroll.set)
        for col in columns:
            tree.heading(col, text=col)
            if "Possessive" in col:
                width = 300
            elif "Pronoun" in col:
                width = 250
            elif "Preposition" in col:
                width = 210
            elif "Role" in col or "Question" in col:
                width = 130
            else:
                width = 90
            tree.column(col, width=width, minwidth=70, anchor="w" if width > 100 else "center")

        tree.tag_configure("even", background="#f7f9fa")
        tree.tag_configure("odd", background="#ffffff")
        self._populate_case_reference(tree, parser)

        tree.grid(row=0, column=0, sticky="nsew")
        h_scroll.grid(row=1, column=0, sticky="ew")

    # ---------- quiz flow ----------
    def start(self, quiz, only=None):
        """Start a quiz session with the given quiz and optional question indices."""
        self.quiz = quiz
        self.order = quiz.pick(only)
        self.pos = 0
        self.items = []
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
        """Render the current question and input fields."""
        self.clear()
        quiz = self.quiz
        question = quiz.questions[self.order[self.pos]]
        ttk.Label(self.box, text=f"{quiz.title}  -  {self.pos + 1}/{len(self.order)}").pack(
            anchor="w"
        )
        ttk.Label(self.box, text=quiz.description,
                  foreground="#555555",
                  font=self.hint_font
                  ).pack(anchor="w", padx=(10, 0), pady=(0, 6))
        ttk.Progressbar(self.box, maximum=len(self.order), value=self.pos).pack(fill="x", pady=6)
        ttk.Label(self.box, text=quiz.instructions).pack(anchor="w", pady=(12, 4))
        ttk.Label(self.box, text=quiz.display(question), font=self.big, wraplength=740).pack(
            anchor="w"
        )
        if self.cfg.show_hint and question.get("hint"):
            ttk.Label(
                self.box,
                text=f"Hint: {question['hint']}",
                font=self.hint_font,
                foreground="#555555",
                wraplength=740,
            ).pack(anchor="w", padx=(10, 0), pady=(3, 10))
        row = ttk.Frame(self.box)
        row.pack(anchor="w")
        self.entries = []
        for _ in range(quiz.n_inputs(question)):
            entry = ttk.Entry(row, width=14, font=self.big)
            entry.pack(side="left", padx=(0, 10))
            entry.bind("<FocusIn>", lambda _event, current=entry: setattr(self, "last", current))
            self.entries.append(entry)
        self.last = self.entries[0]
        self.last.focus_set()
        frame_bar = ttk.Frame(self.box)
        frame_bar.pack(anchor="w", pady=6)
        for char in self.cfg.special:
            ttk.Button(
                frame_bar,
                text=char,
                width=3,
                takefocus=False,
                command=lambda character=char: self.ins(character),
            ).pack(side="left")
        self.feedback_label = ttk.Label(self.box, wraplength=740, font=self.big)
        self.feedback_label.pack(anchor="w", pady=10)
        action_bar = ttk.Frame(self.box)
        action_bar.pack(anchor="w")
        self.btn = ttk.Button(action_bar, text="Check", command=self.advance)
        self.btn.pack(side="left", padx=(0, 8))
        ttk.Button(action_bar, text="Back", command=self.confirm_exit).pack(side="left")
        self.bind("<Return>", lambda _event: self.advance())
        self.checked = False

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

    def advance(self):
        """Evaluate current answers or move forward to the next question."""
        quiz = self.quiz
        question = quiz.questions[self.order[self.pos]]
        if not self.checked:
            given = [entry.get() for entry in self.entries]
            is_ok = quiz.check(question, given)
            self.items.append(
                {
                    "q": question["prompt"],
                    "ok": is_ok,
                    "given": ", ".join(given),
                    "a": quiz.answer_text(question),
                    "tags": question["tags"],
                }
            )
            msg = "Correct!" if is_ok else f"Answer: {quiz.answer_text(question)}"
            if self.cfg.show_note and question["note"]:
                msg += "\n" + question["note"]
            self.feedback_label.config(text=msg, foreground="#1a7f37" if is_ok else "#c62828")
            for entry in self.entries:
                entry.config(state="disabled")
            self.btn.config(text="Next" if self.pos + 1 < len(self.order) else "Finish")
            self.checked = True
        else:
            self.pos += 1
            if self.pos < len(self.order):
                self.show_q()
            else:
                self.finish()

    # ---------- results / stats ----------
    def kpi_table(self, parent, items):
        """Build and return a Treeview displaying KPI breakdown."""
        table = ttk.Treeview(parent, columns=("score", "pct"), height=12)
        table.heading("#0", text="KPI")
        table.heading("score", text="Correct")
        table.heading("pct", text="%")
        table.column("#0", width=420)
        table.column("score", width=100, anchor="center")
        table.column("pct", width=80, anchor="center")
        for key, (ok_count, total) in self.quiz.kpis(items).items():
            table.insert(
                "",
                "end",
                text=key,
                values=(f"{ok_count}/{total}", f"{100 * ok_count // total}%"),
            )
        return table

    def finish(self):
        """Display the completion screen with score summary and KPI review."""
        self.hist.add(self.quiz, self.cfg.lang, self.items)
        self.clear()
        ok_count = sum(item["ok"] for item in self.items)
        total = len(self.items)
        score_pct = (100 * ok_count // total) if total else 0
        ttk.Label(
            self.box,
            text=f"Score: {ok_count}/{total}  ({score_pct}%)",
            font=self.big,
        ).pack(anchor="w")
        notebook = ttk.Notebook(self.box)
        notebook.pack(fill="both", expand=True, pady=8)
        table = ttk.Treeview(notebook, columns=("you", "ans"), height=12)
        for col, heading, width in (
            ("#0", "Question", 400),
            ("you", "You typed", 150),
            ("ans", "Correct", 150),
        ):
            table.heading(col, text=heading)
            table.column(col, width=width)
        table.tag_configure("bad", foreground="#c62828")
        for item in self.items:
            prefix = "OK  " if item["ok"] else "X   "
            table.insert(
                "",
                "end",
                text=prefix + item["q"],
                values=(item["given"], item["a"]),
                tags=() if item["ok"] else ("bad",),
            )
        notebook.add(table, text="Answers")
        notebook.add(self.kpi_table(notebook, self.items), text="KPIs")
        frame_bar = ttk.Frame(self.box)
        frame_bar.pack(anchor="w")
        quiz = self.quiz
        missed_prompts = {item["q"] for item in self.items if not item["ok"]}
        missed = [
            idx for idx, question in enumerate(quiz.questions)
            if question["prompt"] in missed_prompts
        ]
        ttk.Button(frame_bar, text="Retake (new draw)", command=lambda: self.start(quiz)).pack(
            side="left", padx=(0, 8)
        )
        if missed:
            ttk.Button(
                frame_bar, text="Retry missed", command=lambda: self.start(quiz, missed)
            ).pack(side="left", padx=(0, 8))
        ttk.Button(frame_bar, text="Menu", command=self.menu).pack(side="left")

    def stats(self, quiz):
        """Show historical attempt stats and cumulative KPIs for a quiz."""
        self.quiz = quiz
        self.clear()
        runs = self.hist.runs(quiz.id, self.cfg.lang)
        ttk.Label(self.box, text=f"Stats: {quiz.title}", font=self.big).pack(anchor="w")
        if not runs:
            ttk.Label(self.box, text="No attempts yet.").pack(anchor="w", pady=10)
        else:
            notebook = ttk.Notebook(self.box)
            notebook.pack(fill="both", expand=True, pady=8)
            all_items = [item for run in runs for item in run["items"]]
            notebook.add(self.kpi_table(notebook, all_items), text="KPIs (all attempts)")
            table = ttk.Treeview(notebook, columns=("score", "pct"), height=12)
            table.heading("#0", text="When")
            table.heading("score", text="Score")
            table.heading("pct", text="%")
            for run in reversed(runs):
                timestamp = run["ts"].replace("T", " ")
                total = max(run["total"], 1)
                pct = 100 * run["score"] // total
                table.insert(
                    "",
                    "end",
                    text=timestamp,
                    values=(f"{run['score']}/{run['total']}", f"{pct}%"),
                )
            notebook.add(table, text="Attempts")
        ttk.Button(self.box, text="Menu", command=self.menu).pack(anchor="w")


if __name__ == "__main__":
    App().mainloop()
