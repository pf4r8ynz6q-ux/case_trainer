"""The window-free engine: rounds, second chance, resuming, and no GUI imports."""
import subprocess
import sys

import pytest  # pylint: disable=import-error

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
                        for variant in question["answer"].split("~~")]
            assert all(words == variants[0] for words in variants), (quiz.id, question["answer"])


def test_listening_needs_the_website(env):
    """Listening and reading are web-only (the desktop app has no voice and no answer
    buttons); every other quiz works in both."""
    _cfg, quizzes = env
    assert quizzes["145_a1_listening"].web_only and quizzes["150_a1_reading"].web_only
    assert not any(quiz.web_only for quiz in quizzes.values()
                   if quiz.type_id not in ("dictation", "reading"))
