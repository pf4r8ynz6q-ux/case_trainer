"""Hints in two steps: first a nudge towards the rule, then a stronger one.

``steps(quiz, question)`` returns the texts, weakest first (none for richtig / falsch, where
any hint would be the answer). The nudge comes from ``hints.ini`` in the content folder of the
language, the stronger hint is worked out here from the right answer, without giving it away.
Words in ``**`` are shown in bold.
"""
import random
from functools import lru_cache

from casetrainer import core, german
from casetrainer.coach import blanks_of, needed

ARTICLES = ("der", "die", "das")
MORE = "…"
NBSP = "\u00a0"  # keeps "(1) gega… (8 letters)" on one line


# ---------- the texts in hints.ini ----------
@lru_cache(maxsize=8)
def _read(path, _changed):
    """hints.ini as a parser; read again when the file has changed."""
    return core.read_ini(path)


def _texts(cfg):
    """The hint texts of the language being learned, or None."""
    path = core.BASE / cfg.content_dir / cfg.lang / "hints.ini"
    return _read(path, path.stat().st_mtime_ns) if path.exists() else None


def _nudge(quiz, question):
    """The text for this question: by the value of one of its tags, or the general one."""
    parser = _texts(quiz.cfg)
    if parser is None:
        return ""
    own = parser[quiz.id] if parser.has_section(quiz.id) else {}
    tags = question["tags"]
    value = tags.get(own.get("tag", "case"), "").lower()
    text = own.get(value) or own.get("*")
    if not text and parser.has_section("case"):
        text = parser["case"].get(tags.get("case", "").lower())
    for name, found in tags.items():
        text = (text or "").replace(f"{{{name}}}", found)
    return text or ""


# ---------- small helpers ----------
def _count(word):
    """'1 letter', '8 letters'."""
    return f"{len(word)} letter{'' if len(word) == 1 else 's'}"


def _letters(word):
    """'It starts with gega… and has 8 letters', or the same for every word of the answer."""
    words = word.split()
    if len(words) == 1:
        return f"It starts with **{_start(word)}** and has {_count(word)}."
    parts = [_short(part) for part in words]
    return f"{len(words)} words: {', '.join(parts)}."


def _first(word):
    """'It starts with g and has 8 letters'."""
    count = len(word.split())
    size = f"has {_count(word)}" if count == 1 else f"has {count} words"
    return f"It starts with **{word[0]}** and {size}."


def _start(word, least=1):
    """The first half of a word (never the whole word)."""
    size = min(max(least, len(word) // 2), len(word) - 1)
    return word[:size] + MORE if size > 0 else MORE


def _short(word):
    """'gega… (8 letters)', for a row of several blanks."""
    first, _space, rest = word.partition(" ")
    text = f"**{first} {MORE}** ({len(word.split())} words)" if rest else \
        f"**{_start(word, 2)}** ({_count(word)})"
    return text.replace(" ", NBSP)


def _numbered(parts):
    """'(1) ...; (2) ...', one part per blank."""
    return "; ".join(f"({idx}){NBSP}{part}" for idx, part in enumerate(parts, 1))


def _beginning(words, count):
    """The first words of a sentence."""
    count = max(1, min(count, len(words) - 1))
    return f"It starts with **{' '.join(words[:count]).rstrip('.,;:!?')} {MORE}**"


def _capital(sentence):
    """A capital first letter."""
    return sentence[:1].upper() + sentence[1:]


def _cell(need):
    """'Dativ, for a feminine noun'."""
    case, genders = need
    kind = " or ".join(gender for gender in german.GENDERS if gender in genders)
    return f"**{case}**, for a noun in the plural" if kind == "plural" else \
        f"**{case}**, for a {kind} noun"


# ---------- one blank ----------
def _article(blank):
    """Case and gender, when the blank is an article, a possessive or a relative pronoun."""
    if blank.tags.get("quiz") == "320" and blank.right in german.RELATIVE:
        need = needed(german.RELATIVE[blank.right], blank.tags)
        return _cell(need).replace("noun", "noun before the comma", 1) if need else ""
    if blank.right in german.SHORT:
        return f"The preposition and **{german.SHORT[blank.right][1]}** become one word"
    found = german.determiner(blank.right)
    need = needed(found[1], blank.tags) if found else None
    return _cell(need) if need else ""


def _pronoun(blank):
    """The same case for other persons, or the case and the person of a reflexive pronoun."""
    case, person = blank.tags.get("case", ""), blank.tags.get("person", "")
    if blank.right == "sich":
        return "er, sie, es and Sie share one word, in the Akkusativ and in the Dativ"
    cases = [found for _person, found in german.pronoun(blank.right)]
    if case not in cases or case == "Nominativ":
        return ""
    if blank.tags.get("quiz") == "225":
        return f"You need the **{case}** of **{person}**"
    column = german.CASES.index(case)
    rows = [f"{who} → **{german.PRONOUNS[who][column]}**" for who in ("ich", "du", "wir")
            if german.PRONOUNS[who][column] != blank.right.lower()]
    return f"{case}: {', '.join(rows)}. Yours starts with **{blank.right[0]}**"


def _strong(quiz, blank):
    """What one blank needs, as far as the tables know it ('' = only its letters can help)."""
    if quiz.cfg.lang != "de":
        return ""
    if quiz.type_id == "adj_ending":
        return _cell((blank.tags["case"], {blank.tags["gender"]}))
    if blank.tags["quiz"] in ("132", "225"):
        return _pronoun(blank)
    return _article(blank)


def _fill(quiz, question):
    """Sentences with one or more blanks."""
    blanks = blanks_of(quiz, question, [""] * quiz.n_inputs(question))
    known = [_strong(quiz, blank) for blank in blanks]
    if len(blanks) == 1:
        strong = f"{known[0]}." if known[0] else ""
        return _nudge(quiz, question), strong or _rule_out(quiz, question) or \
            _letters(blanks[0].right)
    parts = [text or _short(blank.right) for text, blank in zip(known, blanks)]
    return _nudge(quiz, question), _numbered(parts)


def _cloze(quiz, question):
    """A text with gaps: the first letters, then more of them."""
    words = [blank.right for blank in blanks_of(quiz, question,
                                               [""] * quiz.n_inputs(question))]
    return (f"The first letters: {_numbered([f'**{word[0]}{MORE}**' for word in words])}",
            _numbered([_short(word) for word in words]))


# ---------- answer buttons ----------
def _rule_out(quiz, question):
    """Some of the wrong buttons ('' without buttons, or when only two are there)."""
    options = [value for value, _label in quiz.choices(question) or ()]
    wrong = [value for value in options if not quiz.check(question, [value])]
    if len(options) < 3:
        return ""
    rnd = random.Random(question["prompt"])  # the same ones every time
    if len(options) > 4:
        kept = rnd.sample(wrong, 2)
        left = [f"**{value}**" for value in options if value in kept or value not in wrong]
        return f"It is one of these: {', '.join(left)}."
    out = rnd.sample(wrong, len(options) - 2)
    names = [f"**{value}**" for value in options if value in out]
    return f"It is not {' or '.join(names)}."


def _buttons(quiz, question):
    """Cases, prepositions and verbs with their case."""
    return _nudge(quiz, question), _rule_out(quiz, question)


def _reading(quiz, question):
    """Three answers: one of them is ruled out. richtig / falsch: no hint."""
    return (_rule_out(quiz, question).replace("It is not ", "Not this one: ").rstrip("."),)


# ---------- whole sentences ----------
def _sentence(quiz, question):
    """The rule, then the first half of the sentence or, when it has two parts, the first part
    and the start of the second one."""
    words = _capital(question["answer"].split("~~")[0].strip()).split()
    comma = next((idx for idx, word in enumerate(words, 1) if word.endswith(",")), 0)
    count = min(comma + 2, len(words) - 2) if comma else len(words) // 2
    return _nudge(quiz, question), _beginning(words, count)


def _dictation(quiz, question):
    """The first word, then the first half."""
    words = quiz.spoken(question).split()
    return _beginning(words, 1), _beginning(words, len(words) // 2)


# ---------- vocabulary and matching ----------
def _vocab(_quiz, question):
    """First letter and length, then the article and the first letters."""
    first, _space, rest = question["answer"].partition(" ")
    if first in ARTICLES and rest:
        return f"A noun. {_first(rest)}", f"**{first} {_start(rest)}**"
    if first == "sich" and rest:
        return f"A verb with **sich**. {_first(rest)}", f"**sich {_start(rest, 2)}**"
    word = question["answer"]
    return _first(word), f"**{_start(word, 2)}**" if len(word) > 3 else ""


def _pairs(_quiz, question):
    """One pair, then another one, as long as two are left to find."""
    letters = question["answer"].split(",")
    pairs = [f"**{word}** = {question['meanings'][ord(letter) - ord('A')]}"
             for word, letter in zip(question["words"], letters)]
    return random.Random(question["prompt"]).sample(pairs, min(2, len(pairs) - 2))


STEPS = {"cloze": _cloze, "case_id": _buttons, "prep_case": _buttons, "verb_case": _buttons,
         "reading": _reading, "word_order": _sentence, "combine": _sentence,
         "dictation": _dictation, "vocab": _vocab, "pairs": _pairs, "fill_blank": _fill,
         "adj_ending": _fill}


def steps(quiz, question):
    """The hints of a question, weakest first."""
    quiz = question.get("_quiz", quiz)  # a mix: the quiz the question came from
    make = STEPS.get(quiz.type_id)
    return [text for text in make(quiz, question) if text] if make else []
