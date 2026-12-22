"""Result screens: round summary, stats per quiz, readiness heat-map, trends, mistakes."""
from tkinter import ttk

from desktop.charts import LineChart


class Results:
    """Screens shown after a round and from the Review menu."""

    def __init__(self, app):
        """Remember the main window that owns the content frame."""
        self.app = app

    def kpi_table(self, parent, items):
        """Build and return a Treeview displaying KPI breakdown."""
        table = ttk.Treeview(parent, columns=("score", "pct"), height=12)
        table.heading("#0", text="KPI")
        table.heading("score", text="Correct")
        table.heading("pct", text="%")
        table.column("#0", width=420)
        table.column("score", width=100, anchor="center")
        table.column("pct", width=80, anchor="center")
        for key, (ok_count, total) in self.app.quiz.kpis(items, self.app.hist).items():
            table.insert(
                "",
                "end",
                text=key,
                values=(f"{ok_count}/{total}", f"{100 * ok_count // total}%"),
            )
        return table

    def finish(self):
        """Display the completion screen with score summary and KPI review."""
        self.app.round.record(self.app.hist)
        self.app.clear()
        ok_count = sum(item["ok"] for item in self.app.round.items)
        total = len(self.app.round.items)
        score_pct = (100 * ok_count // total) if total else 0
        ttk.Label(
            self.app.box,
            text=f"Score: {ok_count}/{total}  ({score_pct}%)",
            font=self.app.big,
        ).pack(anchor="w")
        notebook = ttk.Notebook(self.app.box)
        notebook.pack(fill="both", expand=True, pady=8)
        table = ttk.Treeview(notebook, columns=("you", "ans"), height=12)
        for col, heading, width in (
            ("#0", "Question", 400),
            ("you", "You typed", 150),
            ("ans", "Correct", 150),
        ):
            table.heading(col, text=heading)
            table.column(col, width=width)
        table.tag_configure("bad", foreground=self.app.pal["bad_fg"])
        for item in self.app.round.items:
            prefix = "OK  " if item["ok"] else "X   "
            table.insert(
                "",
                "end",
                text=prefix + item["q"],
                values=(item["given"], item["a"]),
                tags=() if item["ok"] else ("bad",),
            )
        notebook.add(table, text="Answers")
        notebook.add(self.kpi_table(notebook, self.app.round.items), text="KPIs")
        frame_bar = ttk.Frame(self.app.box)
        frame_bar.pack(anchor="w")
        quiz = self.app.quiz
        missed_prompts = {item["q"] for item in self.app.round.items if not item["ok"]}
        missed = [
            idx for idx, question in enumerate(quiz.questions)
            if question["prompt"] in missed_prompts
        ]
        ttk.Button(frame_bar, text="Retake (new draw)", command=lambda: self.app.start(quiz)).pack(
            side="left", padx=(0, 8)
        )
        if missed:
            ttk.Button(
                frame_bar, text="Retry missed", command=lambda: self.app.start(quiz, missed)
            ).pack(side="left", padx=(0, 8))
        ttk.Button(frame_bar, text="Menu", command=self.app.menu).pack(side="left")

    def readiness(self):
        """Show accuracy per tag (case, gender, tense, level...) across every quiz."""
        self.app.clear()
        ttk.Label(
            self.app.box, text="Readiness: your strongest and weakest areas", font=self.app.big
        ).pack(
            anchor="w"
        )
        rows = self.app.hist.tag_stats(self.app.cfg.lang)
        if not rows:
            ttk.Label(
                self.app.box,
                text="Not enough answers yet (an area needs at least 3). Take a few rounds.",
            ).pack(anchor="w", pady=10)
            ttk.Button(self.app.box, text="Menu", command=self.app.menu).pack(anchor="w")
            return
        ttk.Label(
            self.app.box,
            text="Weakest first. Red under 50%, yellow 50-74%, green 75% and up. "
            "Recent = your last 20 answers in that area.",
            foreground=self.app.pal["muted"],
            font=self.app.hint_font,
            wraplength=740,
        ).pack(anchor="w", pady=(0, 6))
        picker_row = ttk.Frame(self.app.box)
        picker_row.pack(anchor="w", pady=(0, 6))
        ttk.Label(picker_row, text="Show: ").pack(side="left")
        groups = ["All"] + sorted({row["tag"].split(":", 1)[0] for row in rows})
        picker = ttk.Combobox(picker_row, values=groups, state="readonly", width=18)
        picker.set("All")
        picker.pack(side="left")
        table = ttk.Treeview(self.app.box, columns=("n", "pct", "recent"), height=14)
        for col, heading, width in (
            ("#0", "Area", 340),
            ("n", "Answers", 90),
            ("pct", "Accuracy", 90),
            ("recent", "Recent", 90),
        ):
            table.heading(col, text=heading)
            table.column(col, width=width, anchor="w" if col == "#0" else "center")
        table.tag_configure("red", background=self.app.pal["heat"]["red"])
        table.tag_configure("yellow", background=self.app.pal["heat"]["yellow"])
        table.tag_configure("green", background=self.app.pal["heat"]["green"])
        table.pack(fill="both", expand=True, pady=(0, 8))

        def fill(_event=None):
            """Fill the table with the areas of the chosen tag group."""
            table.delete(*table.get_children())
            chosen = picker.get()
            for row in rows:
                if chosen != "All" and not row["tag"].startswith(chosen + ":"):
                    continue
                heat = "red" if row["pct"] < 50 else "yellow" if row["pct"] < 75 else "green"
                table.insert(
                    "",
                    "end",
                    text=row["tag"],
                    values=(
                        f"{row['ok']}/{row['total']}",
                        f"{row['pct']:.0f}%",
                        f"{row['recent_pct']:.0f}%",
                    ),
                    tags=(heat,),
                )

        picker.bind("<<ComboboxSelected>>", fill)
        fill()
        ttk.Button(self.app.box, text="Menu", command=self.app.menu).pack(anchor="w")

    def stats(self, quiz):
        """Show historical attempt stats and cumulative KPIs for a quiz."""
        app = self.app
        app.quiz = quiz
        app.clear()
        runs = app.hist.runs(quiz.id, app.cfg.lang)
        ttk.Label(app.box, text=f"Stats: {quiz.title}", font=app.big).pack(anchor="w")
        if not runs:
            ttk.Label(app.box, text="No attempts yet.").pack(anchor="w", pady=10)
        else:
            notebook = ttk.Notebook(app.box)
            notebook.pack(fill="both", expand=True, pady=8)
            all_items = [item for run in runs for item in run["items"]]
            notebook.add(self.kpi_table(notebook, all_items), text="KPIs (all attempts)")
            notebook.add(self._attempts_table(notebook, runs), text="Attempts")
            notebook.add(self._trend_page(notebook, runs), text="Trend")
            notebook.add(self._mistakes_page(notebook, quiz.id), text="Common mistakes")
        ttk.Button(app.box, text="Menu", command=app.menu).pack(anchor="w")

    @staticmethod
    def _attempts_table(parent, runs):
        """One row per attempt, newest first."""
        table = ttk.Treeview(parent, columns=("score", "pct"), height=12)
        table.heading("#0", text="When")
        table.heading("score", text="Score")
        table.heading("pct", text="%")
        for run in reversed(runs):
            pct = 100 * run["score"] // max(run["total"], 1)
            table.insert("", "end", text=run["ts"].replace("T", " "),
                         values=(f"{run['score']}/{run['total']}", f"{pct}%"))
        return table

    def _trend_page(self, parent, runs):
        """Line chart of the score of every attempt."""
        page = ttk.Frame(parent, padding=8)
        if len(runs) < 2:
            ttk.Label(page, text="Take at least two rounds to see a trend.").pack(anchor="w")
            return page
        points = [
            (run["ts"][5:10], 100 * run["score"] / max(run["total"], 1)) for run in runs
        ]
        ttk.Label(page, text="Score of each attempt, oldest to newest",
                  foreground=self.app.pal["muted"]).pack(anchor="w")
        chart = LineChart(page, self.app.pal)
        chart.canvas.pack(fill="both", expand=True, pady=6)
        chart.plot(points)
        return page

    def _mistakes_page(self, parent, quiz_id=None):
        """Table of the wrong answers that were typed most often."""
        page = ttk.Frame(parent, padding=4)
        rows = self.app.hist.mistakes(self.app.cfg.lang, quiz_id)
        if not rows:
            ttk.Label(page, text="No mistakes recorded yet.").pack(anchor="w", padx=6, pady=6)
            return page
        table = ttk.Treeview(page, columns=("n", "typed", "correct"), height=12)
        for col, heading, width in (
            ("#0", "Example question", 330),
            ("n", "Times", 60),
            ("typed", "You typed", 150),
            ("correct", "Correct", 150),
        ):
            table.heading(col, text=heading)
            table.column(col, width=width, anchor="w" if col == "#0" else "center")
        for row in rows:
            table.insert("", "end", text=row["example"],
                         values=(row["count"], row["given"], row["answer"]))
        table.pack(fill="both", expand=True)
        return page

    def mistakes_all(self):
        """Screen: the slips you repeat most, over every quiz."""
        app = self.app
        app.clear()
        ttk.Label(app.box, text="Common mistakes (all quizzes)", font=app.big).pack(anchor="w")
        ttk.Label(
            app.box,
            text="Wrong answers you gave more than once point to a rule worth studying. "
            "Skipped questions show as (nothing).",
            foreground=app.pal["muted"], font=app.hint_font, wraplength=740,
        ).pack(anchor="w", pady=(0, 6))
        self._mistakes_page(app.box).pack(fill="both", expand=True)
        ttk.Button(app.box, text="Menu", command=app.menu).pack(anchor="w", pady=(8, 0))

    def progress(self):
        """Screen: accuracy per day over the last 30 days."""
        app = self.app
        app.clear()
        ttk.Label(app.box, text="Progress over time", font=app.big).pack(anchor="w")
        days = app.hist.daily_accuracy(app.cfg.lang, 30)
        if len(days) < 2:
            ttk.Label(app.box, text="Practice on at least two different days to see a trend.").pack(
                anchor="w", pady=10
            )
        else:
            answers = sum(total for _day, _pct, total in days)
            ttk.Label(
                app.box,
                text=f"Percent right per day, last 30 days: {answers} answers on {len(days)} days.",
                foreground=app.pal["muted"], font=app.hint_font,
            ).pack(anchor="w", pady=(0, 6))
            chart = LineChart(app.box, app.pal, height=300)
            chart.canvas.pack(fill="both", expand=True)
            chart.plot([(day.strftime("%m-%d"), pct) for day, pct, _total in days])
        ttk.Button(app.box, text="Menu", command=app.menu).pack(anchor="w", pady=(8, 0))
