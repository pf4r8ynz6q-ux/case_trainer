"""Quiz pages: menu, a round question by question, results and statistics."""
import json
import re
from datetime import datetime

from flask import (Blueprint, abort, current_app, flash, g, make_response, redirect,
                   render_template, request, session, url_for)

from casetrainer import engine
from casetrainer.engine import Round
from web import store, welcome
from web.auth import login_required
from web.db import get_repo

bp = Blueprint("quiz", __name__)
MAX_ANSWER_LENGTH = 200
# the retype request; the older wording may still sit in a round saved before an update
LIVE_HEADER = "X-Quiz-Card"  # sent by app.js: answer with the quiz card only (see _page, _go)
RETYPE_NOTES = (engine.RETYPE_NOTE, "Now type the correct answer to lock it in.")
ABBREVIATIONS = re.compile(r"\s*\([^)]*/[^)]*\)\s*$")  # "(akk / dat / gen)" after a question
TYPE_WORD = re.compile(r"^((?:\[[^\]]*\]\s+)?)Type\b")  # "Type the missing word" -> "Pick ..."


def catalog():
    """The site's quiz catalog."""
    return current_app.extensions["catalog"]


def user_history():
    """The logged-in user's history, loaded from the database."""
    return store.UserHistory(get_repo().learning, g.user["id"])


# ---------- menu ----------
def _status_text(info):
    """'12 of 31 seen · 75% right', or what is missing to complete the quiz."""
    status = engine.quiz_status(info)
    if status == engine.NEW:
        return f"{info['total']} questions"
    right = f"{100 * info['right'] // info['seen']}% right"
    if status == engine.DONE:
        return f"✓ Completed · {right}"
    if info["seen"] == info["total"]:
        return f"All seen · {right}, {engine.DONE_PERCENT}% needed"
    return f"{info['seen']} of {info['total']} seen · {right}"


def _quiz_row(quiz, history, info):
    """One tile of the menu: status, best and average score, and whether weak spots exist.
    ``info`` is the quiz's row of ``History.progress`` (None for a mix)."""
    lang = quiz.cfg.lang
    runs = history.rounds(quiz.id, lang)
    pct = [100 * run["score"] / run["total"] for run in runs if run["total"]]
    return {
        "status": engine.quiz_status(info) if info else "",
        "status_text": _status_text(info) if info else "",
        "info": info, "rank": engine.status_rank(info) if info else (0, 0),
        "id": quiz.id, "title": quiz.title, "description": quiz.description,
        "tries": len(runs),
        "best": f"{max(pct):.0f}%" if pct else "-",
        "avg": f"{sum(pct) / len(pct):.0f}%" if pct else "-",
        "weak": bool(history.weak(quiz.id, lang)),
        "is_mix": quiz.type_id == "mix",
    }


def _level_caption(level, cover):
    """'A1 - Beginner' plus how much of the level was seen and answered right."""
    info = cover.get(level)
    seen = right = None
    if info and info["total"]:
        seen = 100 * info["seen"] // info["total"]
        right = 100 * info["right"] // info["seen"] if info["seen"] else None
    return {"name": engine.LEVEL_NAMES.get(level, level), "seen": seen, "right": right}


def _section(level, kind=""):
    """Name of a part of the menu that opens and closes: 'a1', 'a1/vocabulary'."""
    return "/".join(part.lower().replace(" ", "-") for part in (level, kind) if part)


def _sections(cat):
    """Every such part of the menu and whether it is open until the user changes it."""
    found = {}
    for level, kind in {engine.menu_group(quiz) for quiz in cat.quizzes}:
        found[_section(level)] = True
        if kind:
            found[_section(level, kind)] = kind != "Vocabulary"
    return found


def _open_sections(cat, saved):
    """The parts of the menu as this user left them (``saved`` = users.menu_open)."""
    changed = json.loads(saved or "{}")
    return {name: bool(changed.get(name, is_open)) for name, is_open in _sections(cat).items()}


def build_shelves(cat, history, saved=""):
    """Menu structure: levels (Daily practice first), each with its kinds of quiz. Inside a kind
    the quizzes to work on come first and the completed ones last."""
    lang = cat.cfg.lang
    cover, progress = history.coverage(lang, cat.quizzes), history.progress(lang, cat.quizzes)
    is_open, grouped = _open_sections(cat, saved), {}
    for quiz in cat.quizzes:
        level, kind = engine.menu_group(quiz)
        grouped.setdefault(level, {}).setdefault(kind, []).append(
            _quiz_row(quiz, history, progress.get(quiz.id)))
    shelves = []
    for level in sorted(grouped, key=engine.level_rank):
        kinds = [{"name": kind, "rows": sorted(rows, key=lambda row: row["rank"]),
                  "done": sum(row["status"] == engine.DONE for row in rows),
                  "key": _section(level, kind), "open": is_open[_section(level, kind)]}
                 for kind, rows in sorted(grouped[level].items())]
        shelves.append({"level": level, "kinds": kinds, "key": _section(level),
                        "open": is_open[_section(level)], **_level_caption(level, cover)})
    return shelves


@bp.get("/quizzes")
@login_required
def menu():
    """The quiz list, grouped by level, with the 'due for review' banner."""
    if welcome.due(g.user):
        return redirect(url_for("welcome.page"))
    cat, history = catalog(), user_history()
    review = cat.review_quiz()
    due = engine.due_count(cat.quizzes, history, cat.cfg.lang)
    return render_template("menu.html", shelves=build_shelves(cat, history, g.user["menu_open"]),
                           due=due, review=review, daily=engine.DAILY,
                           offer_passkey=session.pop("offer_passkey", False))


@bp.post("/quizzes/open")
@login_required
def save_open():
    """Remember which parts of the menu are open. The page's script sends the names of all open
    ones; only what differs from the start is stored, so new parts keep their own default."""
    now_open = set(request.form.getlist("open"))
    changed = {name: int(name in now_open) for name, is_open in _sections(catalog()).items()
               if (name in now_open) != is_open}
    get_repo().users.set_menu_open(g.user["id"], json.dumps(changed) if changed else "")
    return "", 204


# ---------- starting and playing a round ----------
def _missed_indices(quiz, history, run_id):
    """Indices of the questions a finished run got wrong (for 'Retry missed')."""
    run = next((run for run in history.data if run.get("id") == run_id
                and run["quiz"] == quiz.id), None)
    if run is None:
        return []
    missed = {item["q"] for item in run["items"] if not item["ok"]}
    return [idx for idx, question in enumerate(quiz.questions) if question["prompt"] in missed]


@bp.post("/start/<quiz_id>")
@login_required
def start(quiz_id):
    """Begin a round: a normal draw, a review of weak spots, or a retry of missed questions."""
    cat = catalog()
    quiz = cat.load(quiz_id)
    if quiz is None:
        abort(404)
    if getattr(quiz, "vocab_setting", False):
        quiz.use_vocab(bool(g.user["mix_vocab"]))
    history, mode, only = user_history(), request.form.get("mode", "normal"), None
    if mode == "review":
        only = engine.weak_indices(quiz, history, cat.cfg.lang)
    elif mode == "missed" and quiz.type_id != "mix":
        only = _missed_indices(quiz, history, request.form.get("run", type=int))
    if only is not None and not only:
        flash("No weak spots yet. Take a round first.", "info")
        return redirect(url_for("quiz.menu"))
    rnd = Round.begin(quiz, cat.cfg, history, only)
    if rnd is None:
        flash(getattr(quiz, "empty_message", "This quiz has no questions to draw from."), "info")
        return redirect(url_for("quiz.menu"))
    _save(rnd, {"given": [], "ok": None, "headline": "", "detail": ""}, 0)
    return redirect(url_for("quiz.play"))


def _save(rnd, ui, step):
    """Persist the round together with what the page shows and a step counter."""
    get_repo().learning.save_round(
        g.user["id"], {"engine": rnd.to_state(), "ui": ui, "step": step},
        datetime.now().isoformat())


def _resume():
    """Load the user's round in progress: (round, ui, step), or None."""
    saved = get_repo().learning.load_round(g.user["id"])
    if saved is None:
        return None
    cat = catalog()
    quiz = cat.load(saved["engine"]["quiz"])
    rnd = Round.from_state(saved["engine"], quiz, cat.cfg) if quiz else None
    if rnd is None:
        get_repo().learning.drop_round(g.user["id"])
        return None
    return rnd, saved["ui"], saved["step"]


@bp.get("/quiz")
@login_required
def play():
    """Show the current question, or its feedback."""
    resumed = _resume()
    if resumed is None:
        flash("There is no round in progress. Pick a quiz.", "info")
        return redirect(url_for("quiz.menu"))
    return _page(*resumed)


def _choice_marks(rnd, view, ui):
    """Answer buttons as (value, label, mark): after a check the right ones are 'ok' and a
    wrong pick is 'bad'; before, every mark is ''."""
    if not view["choices"]:
        return None
    done = rnd.phase == engine.NEXT
    picked = ui["given"][0] if ui.get("given") else None
    marks = []
    for value, label in view["choices"]:
        right = done and rnd.quiz.check(rnd.question, [value])
        mark = "ok" if right else "bad" if done and value == picked else ""
        marks.append((value, label, mark))
    return marks


def _live():
    """True when the page's own script sent the form (it swaps in the quiz card itself)."""
    return request.headers.get(LIVE_HEADER) == "1"


def _go(target):
    """Send the browser to ``target``: a redirect, or for the page's script a 200 with X-Go
    (a followed redirect would render the next page once for nothing)."""
    if not _live():
        return redirect(target)
    response = make_response("", 200)
    response.headers["X-Go"] = target
    return response


def _page(rnd, ui, step):
    """The question page for a round in this state (only its quiz card for the script)."""
    question, view = rnd.question, rnd.view()
    if view["choices"]:  # buttons say it all: drop "(akk / dat / gen)" from the instructions
        view["instructions"] = TYPE_WORD.sub(r"\1Pick", ABBREVIATIONS.sub("", view["instructions"]))
    template = "_quiz_card.html" if _live() else "question.html"
    return render_template(template, view=view, phase=rnd.phase, ui=ui, step=step,
                           next_label=rnd.next_label(), special=catalog().cfg.special,
                           choices=_choice_marks(rnd, view, ui),
                           source=question.get("_quiz", rnd.quiz), question=question)


@bp.get("/quiz/say")
@login_required
def say():
    """The sentence of the current listening question, for the browser to read aloud. It is
    fetched only when the play button is pressed, so the page itself never contains it."""
    resumed = _resume()
    text = resumed[0].quiz.spoken(resumed[0].question) if resumed else None
    if text is None:
        abort(404)
    return {"text": text}


def _given(count):
    """The answers of the form, one per box (or the tapped button), with a length limit."""
    if "choice" in request.form:
        return [request.form["choice"][:MAX_ANSWER_LENGTH]] + [""] * (count - 1)
    return [request.form.get(f"a{idx}", "")[:MAX_ANSWER_LENGTH] for idx in range(count)]


def _apply_check(rnd, ui, count, skipped):
    """Grade or re-grade the current question and update what the page shows."""
    if rnd.phase == engine.ANSWER:
        given = [""] * count if skipped else _given(count)
        feedback = rnd.grade(given, skipped)
    elif skipped:
        rnd.skip_retype()
        lines = [line for line in ui["detail"].split("\n") if line not in RETYPE_NOTES]
        return {**ui, "given": [], "detail": "\n".join(lines)}
    else:
        given = _given(count)
        feedback = rnd.grade_retype(given)
        if not feedback.ok:
            return {**ui, "detail": feedback.detail}
    shown = given if feedback.phase == engine.NEXT else []
    return {"given": shown, "ok": feedback.ok, "headline": feedback.headline,
            "why": feedback.why, "detail": feedback.detail}


def _hint(rnd, ui, step, count):
    """Show the next hint and keep what was typed so far. The step number stays the same: the
    question is not answered yet. The page's script gets only the hints, not a new card."""
    rnd.take_hint()
    if "choice" not in request.form:
        ui = {**ui, "given": _given(count)}
    _save(rnd, ui, step)
    return render_template("_hints.html", view=rnd.view()) if _live() else _page(rnd, ui, step)


@bp.post("/quiz")
@login_required
def answer():
    """Handle Check / Hint / I don't know / Next / Exit; stale submits are ignored."""
    resumed = _resume()
    if resumed is None:
        return _go(url_for("quiz.menu"))
    rnd, ui, step = resumed
    action = request.form.get("action") or ("check" if "choice" in request.form else "")
    if action == "exit":
        get_repo().learning.drop_round(g.user["id"])
        flash("Round abandoned. Nothing was saved.", "info")
        return redirect(url_for("quiz.menu"))
    if request.form.get("step", type=int) != step:
        return _page(rnd, ui, step) if _live() else redirect(url_for("quiz.play"))
    count = rnd.quiz.n_inputs(rnd.question)
    if action == "hint" and rnd.phase == engine.ANSWER:
        return _hint(rnd, ui, step, count)
    if action in ("check", "skip") and rnd.phase != engine.NEXT:
        ui = _apply_check(rnd, ui, count, skipped=action == "skip")
    elif action == "next" and rnd.phase == engine.NEXT:
        if not rnd.advance():
            return _finish(rnd)
        ui = {"given": [], "ok": None, "headline": "", "detail": ""}
    _save(rnd, ui, step + 1)
    # The page is sent straight away instead of redirecting to GET /quiz: that would cost
    # another request through the Worker and another round trip to D1 for the same page.
    # A reload asks to resend the form; its step number is then stale and is ignored above.
    return _page(rnd, ui, step + 1)


def _finish(rnd):
    """Store the scored answers, drop the round and show the results."""
    history = user_history()
    rnd.record(history)
    get_repo().learning.drop_round(g.user["id"])
    return _go(url_for("quiz.results", run_id=history.inserted[0]))


# ---------- results and statistics ----------
@bp.get("/results/<int:run_id>")
@login_required
def results(run_id):
    """Score, every answer and the KPIs of one finished round."""
    row = get_repo().learning.run_of(g.user["id"], run_id)
    if row is None:
        abort(404)
    items = json.loads(row["items"])
    quiz = catalog().load(row["quiz"])
    kpis = quiz.kpis(items, user_history()) if quiz else {}
    return render_template(
        "results.html", run=row, items=items, quiz=quiz, missed=any(not i["ok"] for i in items),
        kpis=[(name, ok, total, 100 * ok // total) for name, (ok, total) in kpis.items()],
        percent=100 * row["score"] // row["total"] if row["total"] else 0,
        spoken=_spoken(quiz, items),
    )


def _spoken(quiz, items):
    """What the speaker button reads for each stored answer ('' = the question is gone)."""
    labels = {}  # an answer in a mix names the quiz it came from
    for one in catalog().quizzes:
        labels[f"{one.title} ({one.id})"] = one
        labels.setdefault(one.title, one)
    texts = []
    for item in items:
        source = labels.get(item["tags"].get("source"), quiz)
        question = next((entry for entry in source.questions if entry["prompt"] == item["q"]),
                        None) if source else None
        texts.append(source.say(question) if question else "")
    return texts


@bp.get("/stats")
@login_required
def stats():
    """Weakest areas, most repeated mistakes, accuracy per day and the latest rounds."""
    cat, history = catalog(), user_history()
    lang = cat.cfg.lang
    recent = [
        {"id": run["id"], "ts": run["ts"][:16].replace("T", " "),
         "title": getattr(cat.find(run["quiz"]), "title", run["quiz"]),
         "score": run["score"], "total": run["total"]}
        for run in reversed(history.data) if run["lang"] == lang
    ][:15]
    return render_template(
        "stats.html", areas=history.tag_stats(lang), mistakes=history.mistakes(lang),
        days=history.daily_accuracy(lang, 30), recent=recent,
    )
