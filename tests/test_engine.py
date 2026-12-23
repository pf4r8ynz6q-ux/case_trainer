"""The window-free engine: rounds, second chance, resuming, and no GUI imports."""
import re
import subprocess
import sys

import pytest  # pylint: disable=import-error

from casetrainer import aloud
from casetrainer import core
from casetrainer import engine
from casetrainer.engine import Round


@pytest.fixture(name="env")
def env_fixture():
    """Plugins, config and all quizzes (shared read-only by the tests)."""
    core.load_plugins()
    cfg = core.Config()
    quizzes, errors = core.discover(cfg)
    assert not errors
    return cfg, {quiz.id: quiz for quiz in quizzes}


def typed(quiz, question):
    """What a perfect learner types for a question."""
    count = quiz.n_inputs(question)
    answer = question["answer"]
    if quiz.type_id in ("combine", "word_order"):
        return [answer.split("~~")[0].strip()]
    return [part.split("/")[0] for part in answer.split(",")] if count > 1 \
        else [answer.split("/")[0]]


def play(rnd, plan):
    """Drive a round to the end; ``plan(i)`` says 'ok', 'wrong' or 'skip' for scored question i."""
    scored = 0
    while not rnd.finished:
        quiz, question = rnd.quiz, rnd.question
        source = question.get("_quiz", quiz)
        right = typed(source, question)
        what = plan(scored) if not rnd.second_chance else "ok"
        scored += 0 if rnd.second_chance else 1
        if what == "skip":
            rnd.grade([""] * len(right), skipped=True)
        else:
            rnd.grade(["zzz"] * len(right) if what == "wrong" else right)
        if rnd.phase == engine.RETYPE:
            assert not rnd.grade_retype(["zzz"] * len(right)).ok
            assert rnd.phase == engine.RETYPE
            assert rnd.grade_retype(right).ok
        assert rnd.phase == engine.NEXT
        rnd.advance()
    return rnd


def test_engine_has_no_gui_imports():
    """casetrainer.engine and casetrainer.core must work on a server without Tkinter."""
    code = (f"import sys; sys.path.insert(0, {str(core.BASE)!r}); "
            "from casetrainer import engine, core; core.load_plugins(); "
            "assert 'tkinter' not in sys.modules, 'tkinter was imported'")
    done = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True,
                          check=False)
    assert done.returncode == 0, done.stderr


def test_perfect_round_has_no_second_chance(env):
    """Everything right: scored once, no replay."""
    cfg, quizzes = env
    rnd = play(Round.begin(quizzes["200_cases_mixed"], cfg), lambda i: "ok")
    assert len(rnd.items) == rnd.main_len == len(rnd.order)
    assert all(item["ok"] for item in rnd.items)


def test_misses_are_replayed_unscored(env):
    """Wrong and skipped answers count against the score and come back once, unscored."""
    cfg, quizzes = env
    rnd = play(Round.begin(quizzes["200_cases_mixed"], cfg),
               lambda i: "wrong" if i % 3 == 0 else "skip" if i % 5 == 1 else "ok")
    misses = [item for item in rnd.items if not item["ok"]]
    assert misses and len(rnd.items) == rnd.main_len
    assert len(rnd.order) == rnd.main_len + len(set(rnd.missed))
    assert any(item["given"] == "" for item in rnd.items)  # skipped answers are recorded empty


def test_view_never_contains_the_answer(env):
    """The question view is safe to send to a browser."""
    cfg, quizzes = env
    rnd = Round.begin(quizzes["500_a1_vocab_starter"] if "500_a1_vocab_starter" in quizzes
                      else next(q for q in quizzes.values() if q.type_id == "vocab"), cfg)
    view, answer = rnd.view(), rnd.question["answer"]
    assert answer not in " ".join(str(value) for value in view.values())


def test_state_roundtrip_in_every_phase(env):
    """A saved round resumes exactly where it stopped (this is what the website relies on)."""
    cfg, quizzes = env
    rnd = Round.begin(quizzes["200_cases_mixed"], cfg)
    for _ in range(3):
        rnd.grade(["zzz"])
        copy = Round.from_state(rnd.to_state(), quizzes["200_cases_mixed"], cfg)
        assert copy.phase == engine.RETYPE and copy.order == rnd.order and copy.items == rnd.items
        rnd.grade_retype(typed(rnd.quiz, rnd.question))
        rnd.advance()
    assert Round.from_state(rnd.to_state(), quizzes["200_cases_mixed"], cfg).pos == rnd.pos


def test_mix_round_can_be_resumed(env):
    """A daily mix draws random questions; resuming must rebuild the same ones."""
    cfg, quizzes = env
    path = core.BASE / cfg.content_dir / cfg.lang / "950_mix_daily.ini"
    mix = type(quizzes["950_mix_daily"])(path, cfg)
    rnd = Round.begin(mix, cfg, core.History(core.BASE / "does-not-exist.json"))
    assert rnd and len(rnd.order) > 0
    back = Round.from_state(rnd.to_state(), type(mix)(path, cfg), cfg)
    assert [q["prompt"] for q in back.quiz.questions] == [q["prompt"] for q in mix.questions]
    used = {q["tags"]["source"] for q in mix.questions}
    assert used <= back.quiz.sources.keys()  # everything record() needs to credit is there


def test_plugins_use_the_history_they_are_given(env, tmp_path):
    """Vocabulary and mixes must not read history.json behind the caller's back."""
    cfg, quizzes = env
    vocab = next(quiz for quiz in quizzes.values() if quiz.type_id == "vocab")
    history = core.History(tmp_path / "h.json")
    prompt = vocab.questions[0]["prompt"]
    history.data = [{"quiz": vocab.id, "lang": cfg.lang, "ts": "2026-12-15T10:00:00", "score": 1,
                     "total": 1, "items": [{"q": prompt, "ok": True, "tags": {}}]}]
    states = vocab._states(history)  # pylint: disable=protected-access
    assert states[prompt][0] == 2


def test_every_question_can_be_read_aloud(env):
    """Whole German sentences without signs a voice would stumble over."""
    _cfg, quizzes = env
    for quiz in quizzes.values():
        for question in quiz.questions:
            text = quiz.say(question)
            assert text and not re.search(r"_|\[|\]|->|\*|~|\(", text), (quiz.id, text)
    assert aloud.filled("Ich ___ ___. (anrufen)", "rufe,an/x") == "Ich rufe an."
    assert aloud.filled("das Kind -> die ___", "Kinder") == "das Kind, die Kinder"


def test_nothing_to_hear_before_the_answer(env):
    """Unless the text gives nothing away: the sentence or word whose case is asked, a text."""
    cfg, quizzes = env
    for quiz in quizzes.values():
        if not quiz.questions:
            continue
        rnd = Round(quiz, cfg, [0])
        assert bool(rnd.view()["say"]) == quiz.say_early, quiz.id
        if quiz.say_early:
            assert quiz.type_id == "reading" or quiz.questions[0]["answer"] not in rnd.view()["say"]
        rnd.grade([""] * quiz.n_inputs(rnd.question), skipped=True)
        assert rnd.view()["say"] == quiz.say(rnd.question), quiz.id


def answered(quiz, right, wrong=0, mix=False):
    """A stored round on the first questions of ``quiz``: some right, then some wrong ones."""
    items = [{"q": question["prompt"], "ok": idx < right, "tags": {}, **({"mix": True} if mix
                                                                         else {})}
             for idx, question in enumerate(quiz.questions[:right + wrong])]
    return {"quiz": quiz.id, "lang": "de", "ts": "2026-12-01T10:00:00", "score": right,
            "total": right + wrong, "items": items}


def test_status_of_a_quiz(env, tmp_path):
    """Completed: every question seen and at least 80% right the last time."""
    cfg, quizzes = env
    quiz = quizzes["200_cases_mixed"]
    total = len(quiz.questions)
    needed = -(-80 * total // 100)
    history = core.History(tmp_path / "h.json")

    def status(*runs):
        history.data = list(runs)
        return engine.quiz_status(history.progress(cfg.lang, [quiz])[quiz.id])

    assert status() == engine.NEW
    assert status(answered(quiz, 1)) == engine.STARTED
    assert status(answered(quiz, total - 1)) == engine.STARTED  # one was never asked
    assert status(answered(quiz, needed, total - needed)) == engine.DONE
    assert status(answered(quiz, needed - 1, total - needed + 1)) == engine.STARTED
    assert status(answered(quiz, total), answered(quiz, 0, total)) == engine.STARTED  # last counts


def test_the_menu_puts_work_first_and_completed_last():
    """Started (weakest on top), new in course order, completed (best at the bottom)."""
    rows = {"new": (30, 0, 0), "best": (30, 30, 30), "strong": (30, 10, 9), "weak": (30, 10, 2),
            "done": (30, 30, 24), "new too": (12, 0, 0)}
    order = sorted(rows, key=lambda name: engine.status_rank(
        dict(zip(("total", "seen", "right"), rows[name]))))
    assert order == ["weak", "strong", "new", "new too", "done", "best"]


def test_words_count_in_every_deck(env, tmp_path):
    """A word learned in a starter deck is seen in the bigger deck that has it too."""
    cfg, quizzes = env
    small = quizzes["502_vocab_starter_people"]
    big = next(quiz for quiz in quizzes.values() if getattr(quiz, "cumulative", False)
               and {q["prompt"] for q in small.questions} <= {q["prompt"] for q in quiz.questions})
    history = core.History(tmp_path / "h.json")
    history.data = [answered(small, len(small.questions))]
    progress = history.progress(cfg.lang, list(quizzes.values()))
    assert engine.quiz_status(progress[small.id]) == engine.DONE
    assert progress[big.id]["seen"] == len(small.questions) < progress[big.id]["total"]


def test_questions_of_a_mix_are_no_round_of_their_quiz(env, tmp_path):
    """They count as seen, but one right answer in the daily mix is not 'best 100%'."""
    cfg, quizzes = env
    history = core.History(tmp_path / "h.json")
    mix = next(quiz for quiz in quizzes.values() if quiz.type_id == "mix" and not quiz.due_only)
    play(Round.begin(mix, cfg, history), lambda i: "ok").record(history)
    used = {run["quiz"] for run in history.data} - {mix.id}
    assert used and history.rounds(mix.id, cfg.lang)
    for name in used:
        assert not history.rounds(name, cfg.lang) and history.runs(name, cfg.lang)
        assert history.progress(cfg.lang, [quizzes[name]])[name]["seen"] > 0


def test_due_count_and_weak_indices(env, tmp_path):
    """Helpers shared by the menus."""
    cfg, quizzes = env
    quiz = quizzes["200_cases_mixed"]
    history = core.History(tmp_path / "h.json")
    prompts = [quiz.questions[0]["prompt"], quiz.questions[1]["prompt"]]
    history.data = [{"quiz": quiz.id, "lang": cfg.lang, "ts": "2026-12-01T10:00:00", "score": 0,
                     "total": 2, "items": [{"q": p, "ok": False, "tags": {}} for p in prompts]}]
    assert engine.weak_indices(quiz, history, cfg.lang) == [0, 1]
    assert engine.due_count(list(quizzes.values()), history, cfg.lang) == 2


def test_project_folder_and_old_style_plugin_imports():
    """BASE is the project folder, and plugins that say 'from core import ...' still load."""
    assert (core.BASE / "cfg.ini").exists() and (core.BASE / "plugins").is_dir()
    core.load_plugins()
    namespace = {}
    exec("from core import Quiz, register", namespace)  # pylint: disable=exec-used
    assert namespace["Quiz"] is core.Quiz and namespace["register"] is core.register


def test_every_question_accepts_its_own_answer(env):
    """Content check: blanks match the answers, the stored answer is accepted, prompts are
    unique within a quiz (history is keyed by prompt), and answer buttons include the answer."""
    _cfg, quizzes = env
    for quiz in quizzes.values():
        if quiz.type_id == "mix":
            continue
        prompts = [question["prompt"] for question in quiz.questions]
        assert len(prompts) == len(set(prompts)), quiz.id
        for question in quiz.questions:
            if quiz.type_id in ("fill_blank", "cloze"):
                assert quiz.n_inputs(question) == len(question["answer"].split(",")), \
                    (quiz.id, question["prompt"])
            assert quiz.check(question, typed(quiz, question)), (quiz.id, question["prompt"])
            choices = quiz.choices(question)
            if choices:
                assert any(quiz.check(question, [value]) for value, _label in choices), \
                    (quiz.id, question["prompt"])


def test_word_order_alternatives_use_the_same_pieces(env):
    """Every accepted order of a word-order question is built from the same pieces."""
    _cfg, quizzes = env
    for quiz in quizzes.values():
        if quiz.type_id != "word_order":
            continue
        for question in quiz.questions:
            variants = [sorted(quiz.norm(variant).split())
                        for variant in (*question["answer"].split("~~"), *question["also"])]
            assert all(words == variants[0] for words in variants), (quiz.id, question["answer"])


def test_unusual_word_orders_count_but_are_not_shown(env):
    """'Fußball spielen wir am Samstag' is right; the solution teaches the usual orders. Each
    extra order is accepted, listed once, and never part of the solution."""
    cfg, quizzes = env
    quiz = quizzes["115_a1_a2_word_order"]
    idx = next(i for i, q in enumerate(quiz.questions) if q["prompt"].startswith("wir spielen"))
    feedback = Round(quiz, cfg, [idx]).grade(["Fußball spielen wir am Samstag."])
    assert feedback.ok and "Fußball spielen" not in quiz.answer_text(quiz.questions[idx])
    found = 0
    for quiz in quizzes.values():
        if quiz.type_id not in ("word_order", "combine"):
            continue
        for question in quiz.questions:
            every = [quiz.norm(text) for text in (*question["answer"].split("~~"),
                                                  *question["also"])]
            assert len(every) == len(set(every)) and not any("+" in text for text in every)
            assert all(quiz.check(question, [text]) for text in question["also"])
            found += len(question["also"])
    assert found > 50


def test_listening_needs_the_website(env):
    """Listening and reading are web-only (the desktop app has no voice and no answer
    buttons); every other quiz works in both."""
    _cfg, quizzes = env
    assert quizzes["145_a1_listening"].web_only and quizzes["150_a1_reading"].web_only
    assert not any(quiz.web_only for quiz in quizzes.values()
                   if quiz.type_id not in ("dictation", "reading"))


def test_reading_options_are_shuffled_but_stay_put(env):
    """The right option is not always in the same place; within a round it does not move, also
    after the round was saved and resumed; richtig / falsch keep their order."""
    cfg, quizzes = env
    quiz = quizzes["275_a2_reading"]
    idx = next(i for i, q in enumerate(quiz.questions) if len(q["options"]) == 3)
    places = set()
    for _ in range(60):
        rnd = Round(quiz, cfg, [idx])
        shown = rnd.view()["choices"]
        assert shown == rnd.view()["choices"]
        assert shown == Round.from_state(rnd.to_state(), quiz, cfg).view()["choices"]
        assert sorted(value for value, _label in shown) == sorted(quiz.questions[idx]["options"])
        places.add([value for value, _label in shown].index(quiz.questions[idx]["answer"]))
    assert places == {0, 1, 2}
    first = next(i for i, q in enumerate(quiz.questions) if q["answer"] == "richtig")
    assert [value for value, _ in Round(quiz, cfg, [first]).view()["choices"]] \
        == ["richtig", "falsch"]


def test_reading_starts_with_texts_that_were_not_read_yet(env, tmp_path):
    """Three rounds of three texts show all nine texts."""
    cfg, quizzes = env
    quiz, seen = quizzes["150_a1_reading"], set()
    history = core.History(tmp_path / "h.json")
    for hour in range(3):
        picked = quiz.pick(history=history)
        seen |= {quiz.questions[idx]["text"] for idx in picked}
        history.data.append({"quiz": quiz.id, "lang": cfg.lang, "score": 0, "total": len(picked),
                             "ts": f"2026-12-22T1{hour}:00:00",
                             "items": [{"q": quiz.questions[idx]["prompt"], "ok": True, "tags": {}}
                                       for idx in picked]})
    assert len(seen) == len(quiz.texts) == 9


def test_other_correct_words_count_and_show_the_usual_one(env):
    """'das Ticket' is right for 'the ticket'; the explanation still teaches die Fahrkarte."""
    cfg, quizzes = env
    deck = quizzes["500_vocab_a1_basics"]
    idx = next(i for i, q in enumerate(deck.questions) if q["prompt"] == "the ticket")
    for word, right in (("die Fahrkarte", True), ("das Ticket", True), ("der Ticket", False)):
        feedback = Round(deck, cfg, [idx]).grade([word])
        assert feedback.ok is right and "die Fahrkarte, also: das Ticket" in feedback.detail


def test_complete_decks_hold_every_word_up_to_their_level(env):
    """Each complete deck has all cards of its level and of the levels below, and a word is the
    same card in every deck (progress is matched by the English prompt)."""
    _cfg, quizzes = env
    decks = [quiz for quiz in quizzes.values() if quiz.type_id == "vocab"]
    cards = {}
    for deck in decks:
        for question in deck.questions:
            assert cards.setdefault(question["prompt"], question["answer"]) == question["answer"]
    levels = ["A1", "A2", "B1", "B2"]
    for complete in (deck for deck in decks if deck.cumulative):
        below = levels[:levels.index(complete.level) + 1]
        words = {question["prompt"] for deck in decks for question in deck.questions
                 if not deck.cumulative and deck.level in below}
        assert {question["prompt"] for question in complete.questions} == words, complete.id


def test_vocabulary_in_the_daily_mix_is_a_setting(env):
    """One daily mix; the setting decides about vocabulary, also while a round is resumed."""
    cfg, quizzes = env
    path = core.BASE / cfg.content_dir / cfg.lang / "950_mix_daily.ini"
    history = core.History(core.BASE / "does-not-exist.json")
    mix = type(quizzes["950_mix_daily"])(path, cfg)
    assert "vocab" in mix.excluded
    mix.use_vocab(True)
    mix.size = 400
    mix.pick(history=history)
    assert "vocab" in {q["_quiz"].type_id for q in mix.questions}
    assert type(mix)(path, cfg).restore_round(mix.round_state())  # the switch is off again here


@pytest.mark.parametrize("tried, highest", [(None, "A1"), ("102_a1_articles_accusative", "A1"),
                                            ("315_b1_genitive", "B1")])
def test_the_daily_mix_brings_new_quizzes_from_the_own_level(env, tmp_path, tried, highest):
    """Nobody meets B2 before having practiced it, or everything below is used up."""
    cfg, quizzes = env
    history = core.History(tmp_path / "h.json")
    if tried:
        history.data = [{"quiz": tried, "lang": cfg.lang, "ts": "2026-12-01T10:00:00", "score": 1,
                         "total": 1, "items": [{"q": quizzes[tried].questions[0]["prompt"],
                                                "ok": True, "tags": {}}]}]
    mix = type(quizzes["950_mix_daily"])(
        core.BASE / cfg.content_dir / cfg.lang / "950_mix_daily.ini", cfg)
    for _ in range(5):
        mix.pick(history=history)
        levels = {q["_quiz"].level for q in mix.questions}
        assert len(mix.questions) == cfg.questions_per_round and max(levels) <= highest
    mix.size = 4000
    mix.pick(history=history)
    assert max(q["_quiz"].level for q in mix.questions) == "B2"


def test_a_replaced_file_left_behind_is_ignored(env, tmp_path, monkeypatch):
    """Unzipping an update keeps old files: one that renames.json replaces must not show up."""
    cfg, _quizzes = env
    folder = tmp_path / cfg.content_dir / cfg.lang
    folder.mkdir(parents=True)
    text = "[quiz]\ntitle = {}\n[questions]\n1 = a ___ | b\n"
    for name in ("old_one", "new_one", "other"):
        (folder / f"{name}.ini").write_text(text.format(name), "utf-8")
    (folder / "renames.json").write_text('{"old_one": "new_one", "other": "gone"}', "utf-8")
    monkeypatch.setattr(core, "BASE", tmp_path)
    assert [quiz.id for quiz in core.discover(cfg)[0]] == ["new_one", "other"]
