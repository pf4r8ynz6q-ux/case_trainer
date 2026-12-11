"""The "Grammar guide" tab: a readable English reference (topics, tips, examples, tables)."""
import re
import tkinter as tk
from tkinter import ttk
import tkinter.font as tkf

GUIDE_TITLE = "Grammar guide"
CASE_START = ("Nominativ", "Akkusativ", "Dativ", "Genitiv", "Wechsel")


def split_marked(text):
    """Split ``Ich sehe [den] Mann`` into [(text, is_marked), ...] for highlighting."""
    parts = []
    for idx, piece in enumerate(re.split(r"\[([^\]]*)\]", text)):
        if piece:
            parts.append((piece, idx % 2 == 1))
    return parts


def split_bold(text):
    """Split ``a **b** c`` into [(a, False), (b, True), (c, False)]."""
    parts = []
    for idx, piece in enumerate(text.split("**")):
        if piece:
            parts.append((piece, idx % 2 == 1))
    return parts


def _flush(block, kind, blocks):
    """Move the collected lines of a paragraph or table into ``blocks``."""
    if block:
        blocks.append((kind, list(block) if kind == "table" else " ".join(block)))
        block.clear()


def _line_block(line, blocks):
    """Add a one-line block (heading, bullet, example, tip); False if the line is not one."""
    for prefix, kind in (("## ", "h2"), ("- ", "bullet"), ("! ", "note")):
        if line.startswith(prefix):
            blocks.append((kind, line[len(prefix):].strip()))
            return True
    if line.startswith("> "):
        german, _sep, english = line[2:].partition(" :: ")
        blocks.append(("ex", (german.strip(), english.strip())))
        return True
    return False


def parse_guide(text):
    """Turn guide.txt into [{"title": ..., "blocks": [(kind, data), ...]}, ...]."""
    topics, paragraph, table = [], [], []
    for raw in text.splitlines():
        line = raw.strip()
        if line.startswith(";"):
            continue
        if line.startswith("# "):
            _flush(paragraph, "p", topics[-1]["blocks"] if topics else [])
            _flush(table, "table", topics[-1]["blocks"] if topics else [])
            topics.append({"title": line[2:].strip(), "blocks": []})
            continue
        if not topics:
            continue
        blocks = topics[-1]["blocks"]
        if line.startswith("|"):
            _flush(paragraph, "p", blocks)
            table.append([cell.strip() for cell in line.strip("|").split("|")])
            continue
        _flush(table, "table", blocks)
        if not line:
            _flush(paragraph, "p", blocks)
        elif _line_block(line, blocks):
            _flush(paragraph, "p", blocks)
        else:
            paragraph.append(line)
    if topics:
        _flush(paragraph, "p", topics[-1]["blocks"])
        _flush(table, "table", topics[-1]["blocks"])
    return topics


class GuidePage:  # pylint: disable=too-few-public-methods
    """A topic list on the left and the formatted text of the chosen topic on the right."""

    def __init__(self, app, parent, topics):
        """Build the page inside ``parent`` (a frame of the reference window)."""
        self.app = app
        self.topics = topics
        self.fonts = None
        self.frame = ttk.Frame(parent, padding=(0, 8))
        pal = app.pal
        panes = ttk.PanedWindow(self.frame, orient="horizontal")  # drag the bar to resize
        panes.pack(fill="both", expand=True)
        side = ttk.Frame(panes)
        right = ttk.Frame(panes)
        panes.add(side, weight=0)
        panes.add(right, weight=1)
        widest = max(len(topic["title"]) for topic in topics) + 4
        side_scroll = ttk.Scrollbar(side, orient="vertical")
        side_scroll.pack(side="right", fill="y")
        self.listing = tk.Listbox(
            side, width=widest, exportselection=False, activestyle="none", relief="flat",
            borderwidth=0, highlightthickness=1, highlightbackground=pal["edge"],
            background=pal["field"] or "#ffffff", foreground=pal["fg"],
            selectbackground=pal["tab_on"], selectforeground="#ffffff", font=app.normal_font,
            yscrollcommand=side_scroll.set)
        side_scroll.configure(command=self.listing.yview)
        self.listing.pack(side="left", fill="both", expand=True)
        for topic in topics:
            self.listing.insert("end", "  " + topic["title"])
        self.view = tk.Text(
            right, wrap="word", relief="flat", padx=18, pady=12, cursor="arrow",
            background=pal["box"], foreground=pal["fg"], font=app.normal_font,
            highlightthickness=1, highlightbackground=pal["edge"], spacing3=4)
        scroll = ttk.Scrollbar(right, orient="vertical", command=self.view.yview)
        self.view.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.view.pack(side="left", fill="both", expand=True)
        self._configure_tags()
        self.listing.bind("<<ListboxSelect>>", self._on_pick)
        self.select_topic("")

    def _configure_tags(self):
        """Create the text styles (headings, examples, tips, table rows)."""
        app, pal, view = self.app, self.app.pal, self.view
        base = tkf.Font(font=app.normal_font)
        bold = tkf.Font(font=app.normal_font, weight="bold")
        title = tkf.Font(font=app.big, weight="bold")
        view.tag_configure("h1", font=title, foreground=pal["accent"], spacing1=0, spacing3=10)
        view.tag_configure("h2", font=bold, foreground=pal["accent"], spacing1=14, spacing3=6)
        view.tag_configure("bold", font=bold)
        view.tag_configure("bullet", lmargin1=14, lmargin2=30, spacing3=4)
        view.tag_configure("ex", lmargin1=22, lmargin2=38, spacing3=3)
        view.tag_configure("english", foreground=pal["muted"])
        view.tag_configure("mark", font=bold, background=pal["marks"]["default"],
                           foreground=pal["mark_fg"])
        view.tag_configure("note", background=pal["card"], lmargin1=12, lmargin2=12,
                           rmargin=12, spacing1=8, spacing3=8, borderwidth=0)
        view.tag_configure("head", font=bold, background=pal["card"])
        for name, colour in pal["cases"].items():
            view.tag_configure("case_" + name, background=colour)
        self.fonts = (base, bold)  # keep references so Tk does not drop the fonts

    def _on_pick(self, _event=None):
        """Show the topic that was clicked in the list."""
        chosen = self.listing.curselection()
        if chosen:
            self._render(self.topics[chosen[0]])

    def select_topic(self, name):
        """Show the first topic whose title starts with ``name`` (default: the first)."""
        index = 0
        for idx, topic in enumerate(self.topics):
            if name and topic["title"].lower().startswith(name.lower()):
                index = idx
                break
        self.listing.selection_clear(0, "end")
        self.listing.selection_set(index)
        self.listing.see(index)
        self._render(self.topics[index])

    def _render(self, topic):
        """Write one topic into the text widget."""
        view = self.view
        view.configure(state="normal")
        view.delete("1.0", "end")
        view.insert("end", topic["title"] + "\n", "h1")
        for kind, data in topic["blocks"]:
            if kind == "h2":
                view.insert("end", data + "\n", "h2")
            elif kind == "p":
                self._rich(data, ())
                view.insert("end", "\n")
            elif kind == "bullet":
                view.insert("end", "•  ", "bullet")
                self._rich(data, ("bullet",))
                view.insert("end", "\n")
            elif kind == "ex":
                self._example(*data)
            elif kind == "note":
                self._rich(data, ("note",))
                view.insert("end", "\n", "note")
            elif kind == "table":
                self._table(data)
        view.configure(state="disabled")
        view.yview_moveto(0)

    def _rich(self, text, tags):
        """Insert text where **word** is bold."""
        for piece, strong in split_bold(text):
            self.view.insert("end", piece, tags + (("bold",) if strong else ()))

    def _example(self, german, english):
        """Insert one example sentence with its highlighted word and English translation."""
        self.view.insert("end", "▸  ", "ex")
        for piece, marked in split_marked(german):
            self.view.insert("end", piece, ("ex", "mark") if marked else ("ex",))
        if english:
            self.view.insert("end", "   — " + english, ("ex", "english"))
        self.view.insert("end", "\n")

    def _table(self, rows):
        """Insert a table: tab stops from the widest cell, header row in bold."""
        base, bold = self.fonts
        count = max(len(row) for row in rows)
        rows = [row + [""] * (count - len(row)) for row in rows]
        widths = []
        for col in range(count):
            widest = max(
                (bold if idx == 0 else base).measure(row[col]) for idx, row in enumerate(rows))
            widths.append(min(widest, 380) + 26)
        stops, position = [], 8
        for width in widths[:-1]:
            position += width
            stops.append(position)
        name = f"table{self.view.index('end-1c').split('.', maxsplit=1)[0]}"
        self.view.tag_configure(name, tabs=tuple(stops), lmargin1=8, lmargin2=8, spacing1=3,
                                spacing3=3)
        for idx, row in enumerate(rows):
            tags = [name]
            if idx == 0:
                tags.append("head")
            elif row[0].startswith(CASE_START):
                tags.append("case_" + next(c for c in CASE_START if row[0].startswith(c)))
            self.view.insert("end", "\t".join(row) + "\n", tuple(tags))
        self.view.insert("end", "\n")
