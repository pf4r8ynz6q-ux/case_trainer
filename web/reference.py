"""Reference tables (with example sentences) and the grammar guide."""
from flask import (Blueprint, Response, abort, current_app, redirect, render_template,
                   request, url_for)
from markupsafe import Markup, escape

from casetrainer import core
from casetrainer import palettes
from casetrainer import refdata
from web.auth import login_required

bp = Blueprint("ref", __name__)


class ReferenceData:  # pylint: disable=too-few-public-methods
    """cases.ini and guide.txt of the configured language, read once at start-up."""

    def __init__(self, cfg):
        """Load the tables, quick rules and guide topics (missing files give empty pages)."""
        folder = core.BASE / cfg.content_dir / cfg.lang
        ini = folder / "cases.ini"
        self.title, self.tables, self.tips = (
            refdata.load_reference(core.read_ini(ini)) if ini.exists()
            else ("Reference", [], []))
        guide_file = folder / "guide.txt"
        self.topics = (refdata.parse_guide(guide_file.read_text("utf-8"))
                       if guide_file.exists() else [])
        self.tab_titles = [table["title"] for table in self.tables]
        if self.tips:
            self.tab_titles.append("Quick rules")


def data():
    """The site's reference data."""
    return current_app.extensions["reference"]


# ---------- text helpers ----------
def bold_html(text):
    """Escape ``text`` and turn ``**word**`` into <strong>."""
    return Markup("").join(
        Markup("<strong>{}</strong>").format(piece) if strong else escape(piece)
        for piece, strong in refdata.split_bold(text))


def marked_html(text):
    """Escape ``text`` and turn ``[word]`` into a highlighted <mark>."""
    return Markup("").join(
        Markup("<mark>{}</mark>").format(piece) if marked else escape(piece)
        for piece, marked in refdata.split_marked(text))


@bp.app_template_filter("bold")
def bold_filter(text):
    """Template filter: **bold** markup."""
    return bold_html(text)


@bp.app_template_filter("marked")
def marked_filter(text):
    """Template filter: [highlight] markup."""
    return marked_html(text)


# ---------- tables ----------
def table_rows(table):
    """Rows ready for the template: cells, colour class, and the example sentences."""
    rows, plain = [], 0
    for key, cells in zip(table["keys"], table["rows"]):
        case = refdata.case_tag(cells[0])
        if case == "plain":
            klass, plain = f"band{plain % len(palettes.LIGHT['bands'])}", plain + 1
        else:
            klass = f"case-{case}"
        rows.append({
            "cells": cells, "klass": klass, "case": case,
            "label": "  \u00b7  ".join(cells[: table["label_cols"]]),
            "examples": table["examples"].get(key, []),
        })
    return rows


def focus_index(table, row):
    """Index of the first row that matches ``row`` (as the desktop 'See in reference'), or None."""
    if not row:
        return None
    return next((idx for idx, cells in enumerate(table["rows"])
                 if refdata.row_matches(cells, row)), None)


def is_fragment():
    """True when only the page body is wanted (the quiz page loads it into its side panel)."""
    return request.args.get("fragment") == "1"


@bp.get("/reference")
@login_required
def index():
    """The first reference tab."""
    return redirect(url_for("ref.show_tab", tab=0))


@bp.get("/reference/<int:tab>")
@login_required
def show_tab(tab):
    """One table (or the quick rules); ``?row=`` opens and highlights a row."""
    ref = data()
    if tab >= len(ref.tab_titles):
        abort(404)
    if tab < len(ref.tables):
        table = ref.tables[tab]
        return render_template(
            "reference.html", ref=ref, current=tab, table=table, rows=table_rows(table),
            focus=focus_index(table, request.args.get("row", "")), tips=None,
            fragment=is_fragment())
    return render_template("reference.html", ref=ref, current=tab, table=None, rows=[],
                           focus=None, tips=ref.tips, fragment=is_fragment())


# ---------- guide ----------
def topic_index(name):
    """Index of the first guide topic whose title starts with ``name`` (default 0)."""
    for idx, item in enumerate(data().topics):
        if name and item["title"].lower().startswith(name.lower()):
            return idx
    return 0


def render_blocks(blocks):
    """Group consecutive bullets and examples so the template can make lists of them."""
    grouped = []
    for kind, content in blocks:
        if kind in ("bullet", "ex") and grouped and grouped[-1][0] == kind + "s":
            grouped[-1][1].append(content)
        elif kind in ("bullet", "ex"):
            grouped.append((kind + "s", [content]))
        elif kind == "table":
            head, *body = content
            grouped.append(("table", {"head": head, "body": [
                {"cells": row, "case": refdata.case_tag(row[0])} for row in body]}))
        else:
            grouped.append((kind, content))
    return grouped


@bp.get("/guide")
@login_required
def guide():
    """Open the guide; ``?topic=`` picks the first topic starting with that name."""
    return redirect(url_for("ref.topic", idx=topic_index(request.args.get("topic", "")),
                            fragment=request.args.get("fragment")))


@bp.get("/guide/<int:idx>")
@login_required
def topic(idx):
    """One guide topic with the topic list beside it."""
    ref = data()
    if idx >= len(ref.topics):
        abort(404)
    page = ref.topics[idx]
    return render_template("guide.html", ref=ref, current=idx, topic=page,
                           blocks=render_blocks(page["blocks"]), fragment=is_fragment())


# ---------- links from the quiz and the stylesheet with the shared colours ----------
def link_for(quiz, question):
    """URL of the reference row or guide topic that explains a question, or None."""
    target = refdata.reference_target(quiz, question)
    if target is None:
        return None
    title, row = target
    ref = data()
    if title == refdata.GUIDE_TITLE:
        return url_for("ref.guide", topic=row) if ref.topics else None
    if title in ref.tab_titles:
        return url_for("ref.show_tab", tab=ref.tab_titles.index(title), row=row or None)
    return None


def _css_block(selector, pal):
    """CSS custom properties for one palette."""
    lines = [f"  --accent-text: {pal['accent']};", f"  --tab-hover: {pal['tab_hover']};",
             f"  --mark-fg: {pal['mark_fg']};", f"  --mark-default: {pal['marks']['default']};",
             f"  --tab-on: {pal['tab_on']};", f"  --tab-off: {pal['tab_off']};",
             f"  --tab-fg: {pal['tab_fg']};", f"  --box: {pal['box']};", f"  --dim: {pal['dim']};"]
    lines += [f"  --case-{name}: {colour};" for name, colour in pal["cases"].items()]
    lines += [f"  --mark-{name}: {colour};" for name, colour in pal["marks"].items()
              if name != "default"]
    lines += [f"  --band{idx}: {colour};" for idx, colour in enumerate(pal["bands"])]
    lines.append(f"  --zebra: {pal['zebra']};")
    return f"{selector} {{\n" + "\n".join(lines) + "\n}\n"


@bp.app_context_processor
def inject_links():
    """Make ``reference_link`` available to every template."""
    return {"reference_link": link_for}


def palette_text():
    """The colours of casetrainer/palettes.py as CSS variables (site and desktop stay alike)."""
    return (_css_block(":root", palettes.palette(False))
            + _css_block('[data-theme="dark"]', palettes.palette(True))
            + _css_block('[data-cb="1"]', palettes.palette(False, True))
            + _css_block('[data-theme="dark"][data-cb="1"]', palettes.palette(True, True)))


def palette_css():
    """The palette as a style sheet."""
    return Response(palette_text(), mimetype="text/css")
