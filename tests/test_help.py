"""Hints and explanations: true for every question, and never the answer itself."""
import re
from datetime import datetime, timedelta

import pytest  # pylint: disable=import-error

from casetrainer import coach, coach_b2, core, engine, german, hints

SENTENCES = ("word_order", "combine", "dictation")


@pytest.fixture(name="quizzes", scope="module")
def quizzes_fixture():
    """All quizzes by their number: '200' -> Articles in all four cases."""
    core.load_plugins()
    found, errors = core.discover(core.Config())
    assert not errors
    return {quiz.id[:3]: quiz for quiz in found if quiz.type_id != "mix"}


def ask(quiz, prompt):
    """The question that starts with ``prompt``."""
    return next(question for question in quiz.questions if question["prompt"].startswith(prompt))


def why(quizzes, number, prompt, *given):
    """The explanation for an answer, as plain text (without the marks for bold)."""
    quiz = quizzes[number]
    reason = coach.why(quiz, ask(quiz, prompt), list(given))
    return reason.text.replace("**", "") if reason else None


# ---------- hints ----------
def given_away(quiz, question, steps):
    """True when the hints contain the answer."""
    if quiz.type_id == "reading":
        return question["answer"] in "".join(steps)
    if quiz.choices(question):  # wrong ones are ruled out, never the right one
        return any(f"It is not **{value}" in steps[-1] or f"or **{value}**." in steps[-1]
                   for value, _label in quiz.choices(question) if quiz.check(question, [value])
                   ) and steps[-1].startswith("It is not")
    if quiz.type_id in SENTENCES:
        said = quiz.norm(" ".join(steps).replace("…", ""))
        return any(quiz.norm(alt) in said for alt in question["answer"].split("~~"))
    if quiz.type_id == "pairs":
        return len(steps) >= len(question["words"]) - 1
    bold = {word.lower() for text in steps for word in re.findall(r"\*\*(.+?)\*\*", text)}
    answers = {part.split("/")[0].lower() for part in question["answer"].split(",")}
    found = {word for word in answers & bold if word not in question["prompt"].lower()}
    return bool(found - {"werden"})  # "take werden in the present tense" names the verb


def test_every_question_has_hints_that_do_not_give_the_answer_away(quizzes):
    """Two steps (one or none where only two or three answers are possible)."""
    for quiz in quizzes.values():
        for question in quiz.questions:
            steps = hints.steps(quiz, question)
            where = f"{quiz.id}: {question['prompt']}: {steps}"
            if quiz.type_id == "reading":
                assert len(steps) == (len(question["options"]) > 2), where
            else:
                assert 1 <= len(steps) <= 2 and all(steps), where
            assert not any(re.search(r"[{}]|None|\b1 letters", text) for text in steps), where
            assert not given_away(quiz, question, steps), where


def test_hint_texts_belong_to_a_quiz_and_a_value(quizzes):
    """No section or value in hints.ini that nothing uses (a typo would hide a text)."""
    parser = core.read_ini(core.BASE / "content" / "de" / "hints.ini")
    by_id = {quiz.id: quiz for quiz in quizzes.values()}
    for name in parser.sections():
        if name == "case":
            assert set(parser[name]) == {case.lower() for case in german.CASES}
            continue
        section, quiz = parser[name], by_id[name]
        values = {question["tags"].get(section.get("tag", "case"), "").lower()
                  for question in quiz.questions}
        assert set(section) - {"tag", "*"} <= values, name
        general = set(parser["case"]) if "tag" not in section else set()
        assert "*" in section or values <= set(section) | general, name


def test_a_mix_gives_the_hints_of_the_source_quiz(quizzes):
    """A drawn question remembers its quiz."""
    question = quizzes["200"].questions[0]
    drawn = dict(question, _quiz=quizzes["200"])
    assert hints.steps(quizzes["300"], drawn) == hints.steps(quizzes["200"], question)


def test_a_round_counts_and_keeps_hints(quizzes):
    """Taken one by one, saved with the round, gone with the next question."""
    quiz = quizzes["200"]
    rnd = engine.Round(quiz, quiz.cfg, [0, 1])
    assert rnd.view()["hints"] == [] and rnd.more_hints
    assert len(rnd.take_hint()) == 1 and rnd.more_hints
    back = engine.Round.from_state(rnd.to_state(), quiz, quiz.cfg)
    assert back.view()["hints"] == rnd.view()["hints"] != []
    assert len(back.take_hint()) == 2 and len(back.take_hint()) == 2 and not back.more_hints
    answer = [quiz.questions[0]["answer"]]
    assert back.grade(answer).headline == "✓  Correct, with a hint"
    assert back.items[0]["ok"] and back.items[0]["hint"] == 2
    assert back.view()["hints"] == [] and not back.more_hints  # nothing to help with any more
    back.advance()
    assert back.view()["hints"] == [] and back.more_hints
    back.grade([quiz.questions[1]["answer"]])
    assert "hint" not in back.items[1]


# ---------- when a question comes back ----------
def history_of(tmp_path, quiz, *results):
    """A history with one answer a day for the first question: 'ok', 'hint' or 'wrong'."""
    history = core.History(tmp_path / "h.json")
    start = datetime(2026, 12, 1, 10)
    prompt = quiz.questions[0]["prompt"]
    for day, result in enumerate(results):
        item = {"q": prompt, "ok": result != "wrong", "tags": {}}
        if result == "hint":
            item["hint"] = 1
        history.data.append({"quiz": quiz.id, "lang": "de", "score": 1, "total": 1, "items": [item],
                             "ts": (start + timedelta(days=day)).isoformat()})
    return history, prompt, (start + timedelta(days=len(results) - 1)).date()


@pytest.mark.parametrize("results, days", [
    (["ok"], 1), (["ok", "ok"], 3), (["hint"], 1), (["hint", "ok"], 1), (["hint", "ok", "ok"], 3),
    (["ok", "ok", "ok", "ok", "hint"], 1), (["ok", "ok", "wrong"], 0)])
def test_right_with_a_hint_comes_back_sooner(tmp_path, quizzes, results, days):
    """The next day, and then through the short waits again; the same for words."""
    for number in ("200", "500"):
        quiz = quizzes[number]
        history, prompt, last = history_of(tmp_path, quiz, *results)
        entry = history.srs("de")[(quiz.id, prompt)]
        assert (entry["due"] - last).days == days
        assert entry["last_ok"] == (results[-1] != "wrong")
        if number == "500":
            _box, due = quiz._states(history)[prompt]  # pylint: disable=protected-access
            assert (due.date() - last).days == days


# ---------- explanations ----------
def test_right_answers_need_no_explanation(quizzes):
    """What is accepted is never explained as a mistake, only as a matter of capitals (which
    count when Case_Sensitive is on)."""
    for quiz in quizzes.values():
        if quiz.type_id not in ("fill_blank", "adj_ending"):
            continue
        for question in quiz.questions:
            parts = question["answer"].split(",")
            if len(parts) > 1:
                continue
            for option in parts[0].split("/"):
                reason = coach.why(quiz, question, [option])
                assert "capital letters" in reason.text, (question["prompt"], option, reason)


@pytest.mark.parametrize("number, prompt, given, text", [
    ("200", "Ich sehe ___ Bahnhof", ["der"],
     "der is the Nominativ. This sentence needs the Akkusativ."),
    ("200", "Ich sehe ___ Bahnhof", ["das"],
     "das is Akkusativ for neuter nouns. The case is right, but this noun is masculine."),
    ("137", "Das Kind spielt mit ___ Hund", ["einen"],  # ein has no plural
     "einen is the Akkusativ. This sentence needs the Dativ."),
    ("137", "Kommst du mit ___ Fahrrad", ["deinen"],
     "deinen is Akkusativ for masculine nouns and Dativ in the plural. Here you need the Dativ "
     "for a neuter noun."),
    ("207", "Der alt___ Mann", ["er"],
     "-er would be right after a word like ein or without an article. Here the adjective stands "
     "after a word like der: -e."),
    ("132", "Ich sehe ___. (er)", ["ihm"], "ihm is the Dativ. This sentence needs the Akkusativ."),
    ("235", "Ich ___ gestern ins Kino gegangen", ["habe"],
     "habe is a form of haben. This sentence needs a form of sein."),
    ("237", "Wir haben nur Wasser", ["getrinkt"],
     "getrinkt follows the regular rule, but trinken is irregular: trinken, trank, getrunken."),
    ("210", "Sie fährt mit [dem Bus]", ["Akkusativ"], "mit takes the Dativ."),
    ("365", "Ich habe keine Lust, heute", ["kochen"], "The zu is missing."),
    ("365", "Er will nicht", ["aufstehst"],
     "aufstehst is the Präsens. Here you need the infinitive."),
    ("365", "Es ist schwer, das Rauchen", ["aufgegeben"],
     "aufgegeben is the Partizip II. Here you need the infinitive with zu: aufzugeben."),
    ("365", "Er ging, ___ ein Wort", ["um", "zu"],
     "(2) is right.\n(1) um ... zu = in order to. Here you need ohne ... zu (without doing "
     "something)."),
    ("135", "Wo ist ___ Freundin", ["seinen"],
     "seinen is Akkusativ for masculine nouns and Dativ in the plural. Here you need the "
     "Nominativ for a feminine or plural noun."),
    ("217", "Ich gehe ___ Arzt", ["zur"],
     "zur = zu + der. der is Dativ for feminine nouns. The case is right, but this noun is "
     "masculine or neuter."),
    ("217", "Sie geht ___ Schule", ["in der"],  # in die Schule counts, too
     "der is the Dativ. This sentence needs the Akkusativ."),
    ("220", "Ich ___ jeden Morgen um sechs", ["stehe", "an"],
     "(1) is right.\n(2) The verb is aufstehen, so its prefix is auf."),
    ("230", "Mein Bruder ist am", ["groß"],
     "groß is the basic form. This sentence needs the superlative (-ste, am -sten)."),
    ("330", "___ wem sprichst du", ["Damit"],
     "Words with wo and da are only for things. For a person the preposition stays on its own: "
     "mit."),
    ("330", "Ich bin ___ einverstanden", ["mit"],
     "The preposition is right, but for a thing it needs da in front of it: damit."),
    ("115", "ich komme aus Kanada", ["ich aus Kanada komme"],
     "All the words are right, only the order is not. It is right up to ich, then comes komme."),
])
def test_explanations_name_the_mistake(quizzes, number, prompt, given, text):
    """One example of each family of messages."""
    assert why(quizzes, number, prompt, *given) == text


@pytest.mark.parametrize("number, prompt, given, text", [
    ("340", "Das Fenster ___ schon", ["ist", "geöffnet", "geworden"], "In the passive"),
    ("400", "Kinder wollen", ["worden"], "worden is a participle. Here you need the infinitive"),
    ("402", "So viel Lärm", ["man"], "(Dativ). This sentence needs the Akkusativ."),
    ("402", "Die Formulare", ["sind", "zu abgeben"], "in one word: abzugeben."),
    ("402", "Zum Glück", ["lösig"], "The ending is -bar"),
    ("405", "„Ich bin krank", ["ist"], "Here you need the Konjunktiv I: sei."),
    ("405", "„Ich komme später", ["käme"], "käme is the Konjunktiv II. Written German uses it"),
    ("405", "„Wir haben keine Zeit", ["hatten"], "Here you need the Konjunktiv II: hätten."),
    ("405", "Es ___ die Königin", ["gelebt"], "Here you need the Konjunktiv I: lebe."),
    ("410", "Ihr ___ uns doch fragen", ["konntet", "können"], "hätte or wäre: here hättet."),
    ("405", "„Wir haben keine Zeit", ["haben"], "haben would look like the normal form."),
    ("405", "„Wir haben keine Zeit", ["habe"], "habe is singular"),
    ("405", "„Wann fährt", ["fährt ab"], "the verb stands in one word"),
    ("410", "___ ich das gewusst", ["Wenn"], "Here wenn is left out, so the verb comes first"),
    ("415", "Gib die Nudeln", ["gekochte"], "Here the noun is doing it: Partizip I, kochend."),
    ("415", "Zum Fisch", ["kochende"], "Partizip II, gekocht."),
    ("415", "Er verließ", ["lachende"], "so it takes no ending."),
    ("415", "Der vom Sturm", ["gebeschädigte"], "No ge- here: the participle is beschädigt."),
    ("430", "Sie ist sehr stolz", ["über"], "together with its word: stolz auf."),
    ("440", "Sein Auto steht", ["soll"], "people say so. Here you need: the speaker is sure."),
    ("445", "Der Autofahrer", ["umfahren"], "This verb is separable here"),
    ("445", "Er hat den Vertrag", ["untergeschrieben"], "This verb is inseparable here"),
    ("445", "Die Lehrerin", ["wiederholen"], "Here you need the Partizip II."),
    ("445", "Wir haben die Baustelle", ["umfahrt"], "just like the infinitive: umfahren."),
    ("455", "Die Firma, für", ["das"], "The preposition decides the case, the noun before"),
    ("450", "___ seiner Krankheit", ["Weil"], "In front of a noun you need a preposition: wegen."),
    ("455", "Er hat mir geholfen", ["was"], "With was it becomes one word: wofür."),
    ("455", "Die Frau, ___ Sohn", ["dessen"], "deren with a feminine noun or a plural."),
])
def test_explanations_for_b2(quizzes, number, prompt, given, text):
    """The rules of coach_b2.py, one example each."""
    assert text in why(quizzes, number, prompt, *given)


@pytest.mark.parametrize("number, prompt, given", [
    ("130", "die Hand", "Hunde"), ("230", "Im Winter ist es", "älter"),
    ("402", "Seine Handschrift", "lösbar"), ("120", "Die Woche hat", "siebten")])
def test_another_word_is_no_spelling_mistake(quizzes, number, prompt, given):
    """Hunde is not a misspelled Hände: no 'Only the spelling is off', and not 'Almost!'."""
    reason = coach.why(quizzes[number], ask(quizzes[number], prompt), [given])
    assert reason is None or not reason.close and "spelling" not in reason.text


def test_b2_rules_know_every_verb_of_their_quizzes(quizzes):
    """Reported speech and participles: the normal form and the other participle are explained."""
    for question in quizzes["405"].questions:
        first = question["answer"].split(",")[0].split("/")[0]
        assert coach_b2._reported_verb(first), question["prompt"]  # pylint: disable=W0212
    for question in quizzes["415"].questions:
        last = question["answer"].split(",")[-1].lower()
        assert coach_b2._participles(last), question["prompt"]  # pylint: disable=W0212


@pytest.mark.parametrize("number, prompt, given, close", [
    ("500", "the mother", "der Mutter", True), ("500", "the mother", "Mutter", True),
    ("500", "the mother", "die Muter", True), ("500", "the key", "der Schlussel", True),
    ("500", "the mother", "der Vater", False), ("200", "Ich sehe ___ Bahnhof", "dem", False),
    ("230", "Mein Bruder ist ___ als ich", "alter", True)])
def test_near_misses_are_told_apart(quizzes, number, prompt, given, close):
    """A typo, a missing umlaut or a wrong article of the right word: 'Almost!'."""
    quiz = quizzes[number]
    question = ask(quiz, prompt)
    assert coach.why(quiz, question, [given]).close is close
    rnd = engine.Round(quiz, quiz.cfg, [quiz.questions.index(question)])
    feedback = rnd.grade([given])
    assert ("Almost!" in feedback.headline) is close and not feedback.ok


def test_nothing_is_said_when_nothing_is_certain(quizzes):
    """No guess about gibberish, about an empty answer or after 'I don't know'."""
    quiz = quizzes["200"]
    assert coach.why(quiz, quiz.questions[0], ["qqqq"]) is None
    assert coach.why(quiz, quiz.questions[0], [""]) is None
    rnd = engine.Round(quiz, quiz.cfg, [0])
    assert rnd.grade([""], skipped=True).why == ""


def test_verb_tables_know_the_forms_in_the_quizzes(quizzes):
    """Every verb form the quizzes ask for is a form the tables make from its infinitive."""
    checked = 0
    for number in ("100", "237", "250", "305"):
        for question in quizzes[number].questions:
            named = re.search(r"\((?:\w+, )?([a-zäöüß]+n)\)|^([a-zäöüß]+n): heute",
                              question["prompt"])
            verb = named and (named.group(1) or named.group(2))
            forms = german.verb_forms(verb) if verb else {}
            for part in question["answer"].split(",") if forms else ():
                checked += 1
                assert part.split("/")[0].lower() in forms, (number, question["prompt"], part)
    assert checked > 200
