"""Says why an answer is wrong: 'den is the Akkusativ. This sentence needs the Dativ.'

``why(quiz, question, given)`` compares the typed answer with the right one and returns a
``Reason`` (or None when nothing certain can be said: the quiz's own note then stands alone).
Words in ``**`` are shown in bold. The rules are for German; other languages get only the
messages about spelling, order and missing words.
"""
import re
from collections import Counter
from difflib import SequenceMatcher

from casetrainer import coach_b2, core, german
from casetrainer.coach_parts import FOLD, Blank, Reason, distance, join, plain, words_of
from casetrainer.sentences import MARK

TENSES = {"Präsens": "the Präsens", "Präteritum": "the Präteritum",
          "Konjunktiv II": "the Konjunktiv II", "Partizip II": "the Partizip II",
          "infinitive": "the infinitive", "infinitive with zu": "the infinitive with zu",
          "imperative": "the imperative"}
FINITE = ("Präsens", "Präteritum", "Konjunktiv II", "imperative")
CASE_QUESTIONS = {"Nominativ": "**wer?** (who or what does it)",
                  "Akkusativ": "**wen?** (who or what it is done to)",
                  "Dativ": "**wem?** (to whom)", "Genitiv": "**wessen?** (whose)"}
PREPOSITIONS = {
    "Akkusativ": "bis, durch, für, gegen, ohne, um",
    "Dativ": "aus, außer, bei, gegenüber, mit, nach, seit, von, zu",
    "Genitiv": "wegen, während, trotz, statt, innerhalb, außerhalb",
    "Wechsel": "an, auf, hinter, in, neben, über, unter, vor, zwischen",
}
TWO_WAY = ("Akkusativ", "Dativ")
PREP_NAMES = {"akk": "Akkusativ", "dat": "Dativ", "gen": "Genitiv", "wechsel": "Wechsel"}

# Which form a quiz asks for, where the word itself leaves it open (besucht: Präsens or Partizip?)
EXPECTED = {"100": "Präsens", "105": "Präsens", "110": "imperative", "250": "Präteritum",
            "260": "infinitive", "305": ("Präsens", "Präteritum", "Partizip II"),
            **dict.fromkeys(("237", "340", "380", "400", "410", "445"), "Partizip II")}
EXPECTED_FORM = {"Perfekt": "Partizip II", "Präteritum": "Präteritum", "modal verb": "infinitive",
                 "imperative": "imperative"}
IN_ORDER_TO = {"um ... zu": "in order to", "ohne ... zu": "without doing something",
               "statt ... zu": "instead of doing something"}


def _cells(cells):
    """{(case, gender)} in words: 'Akkusativ for masculine nouns and Dativ in the plural'."""
    by_gender = {}
    for gender in german.GENDERS:
        cases = tuple(case for case in german.CASES if (case, gender) in cells)
        if cases:
            by_gender[gender] = cases
    grouped = {}
    for gender, cases in by_gender.items():
        grouped.setdefault(cases, []).append(gender)
    parts = []
    for cases, genders in grouped.items():
        singular = [gender for gender in genders if gender != "plural"]
        where = [f"for {join(singular)} nouns"] if singular else []
        if "plural" in genders:
            where.append("in the plural")
        parts.append(f"{join(cases)} {join(where)}")
    return join(parts)


def _kind(genders):
    """'feminine', 'masculine or neuter', 'plural'."""
    return join([gender for gender in german.GENDERS if gender in genders], "or")


# ---------- spelling ----------
def _capitals(blank):
    """Only the capital letters differ (they count when Case_Sensitive is on)."""
    if plain(blank.typed) in {plain(option) for option in blank.options}:
        return Reason(f"The right word. Check the capital letters: **{blank.right}**.", True)
    return None


def _umlaut(blank):
    """Only the dots are missing, or there are too many."""
    typed, right = plain(blank.typed), plain(blank.right)
    if typed == right or typed.translate(FOLD) != right.translate(FOLD):
        return None
    dots = [sum(char in "äöü" for char in word) for word in (typed, right)]
    text = ("Only the umlaut is missing: " if dots[0] < dots[1] else
            "No umlaut here: " if dots[0] > dots[1] else "Check the umlauts: ")
    return Reason(f"{text}**{blank.right}**.", True)


def _exists(word):
    """A word or form that means something else is no spelling mistake."""
    return (word == "sich" or word in german.VERB_OF or word in german.SMALL_WORDS
            or word in german.SHORT or bool(german.determiner(word)) or bool(german.pronoun(word)))


def _is_an_answer(quiz, text):
    """Another answer of the same quiz is a word of its own: Hunde is not a misspelled Hände."""
    return any(text == plain(option) for question in quiz.questions
               for part in question["answer"].split(",") for option in part.split("/"))


def _typo(blank):
    """One or two letters differ in a longer word."""
    typed = plain(blank.typed)
    if _exists(typed):
        return None
    for option in blank.options:
        right = plain(option)
        limit = 0 if len(right) < 4 else 1 if len(right) < 8 else 2
        if typed and 0 < distance(typed, right) <= limit:
            return Reason(f"Only the spelling is off: **{option}**.", True)
    return None


def _too_much(blank):
    """The right word is there, with words around it."""
    typed, right = plain(blank.typed).split(), plain(blank.right).split()
    extra = len(typed) - len(right)
    if extra > 0 and any(typed[i:i + len(right)] == right for i in range(extra + 1)):
        return Reason(f"The right word is in there. Type only what is missing: **{blank.right}**.",
                      True)
    return None


# ---------- articles, possessives, dieser ----------
def needed(cells, tags):
    """(case, genders) this blank asks for, from the tags and the right word; None if unclear."""
    cases = {found for found, _gender in cells}
    case = tags.get("case", "Genitiv" if tags.get("quiz") == "315" and "Genitiv" in cases else "")
    if case not in cases:
        if case or len(cases) != 1:
            return None
        case = next(iter(cases))
    genders = {gender for found, gender in cells if found == case}
    if tags.get("gender") in genders:
        genders = {tags["gender"]}
    return case, genders


def _wrong_cell(shown, typed, need):
    """Why a form of the right word does not fit: wrong case, wrong gender, or both."""
    case, genders = need
    here = {cell for cell in typed if cell[1] in genders and cell[0] != case}
    other = {cell for cell in typed if cell[0] == case and cell[1] not in genders}
    if other == {(case, "plural")} != typed:
        here = typed  # "mit meinen Kind": was it the plural, or the wrong case?
    if other and not here:
        return (f"{shown} is {_cells(other)}. The case is right, but this noun is "
                f"{_kind(genders)}.")
    if here and not other and (len(genders) == 1 or here == typed):
        names = join([name for name in german.CASES if name in {c for c, _g in here}], "or")
        return f"{shown} is the {names}. This sentence needs the {case}."
    kind = _kind(genders)
    wanted = f"the {case} in the plural" if kind == "plural" else f"the {case} for a {kind} noun"
    found = here | other if len(genders) == 1 else typed
    return f"{shown} is {_cells(found or typed)}. Here you need {wanted}."


def _determiner(blank):
    """den / dem, meine / meiner, dieser / jeder."""
    typed, right = german.determiner(blank.typed), german.determiner(blank.right)
    if typed is None or right is None:
        return None
    shown, need = f"**{blank.typed.lower()}**", needed(right[1], blank.tags)
    if blank.tags.get("quiz") == "245":  # after a two-way preposition only two cases matter
        typed = typed[0], {cell for cell in typed[1] if cell[0] in TWO_WAY} or typed[1]
    fits = need is not None and any((need[0], gender) in typed[1] for gender in need[1])
    if typed[0] != right[0]:
        names = [german.shown_stem(stem) for stem in (typed[0], right[0])]
        text = (f"**{names[0]}** means {german.MEANS[typed[0]][1]}. Here you need a form of "
                f"**{names[1]}** ({german.MEANS[right[0]][1]})")
        if fits or typed[1] == right[1]:
            return Reason(f"{text}. The ending is right.")
        return Reason(f"{text}, in the {need[0]}." if need else f"{text}.")
    if need is None:
        return Reason(f"{shown} is {_cells(typed[1])}. Here you need **{blank.right}**.")
    return None if fits else Reason(_wrong_cell(shown, typed[1], need))


def _nicht_or_kein(blank):
    """nicht and kein- mixed up."""
    typed, right = plain(blank.typed), plain(blank.right)
    if typed == "nicht" and right.startswith("kein"):
        return Reason("**nicht** cannot replace an article. A noun with ein, or without any "
                      "article, takes **kein-**.")
    if typed.startswith("kein") and right == "nicht":
        return Reason("**kein-** only stands in front of a noun, and never together with der, "
                      "die, das or a word like mein. Everything else takes **nicht**.")
    return None


def _with_article(text):
    """zum or zu dem -> ('zu', 'dem'); ('', '') for anything else."""
    word = plain(text)
    prep, _space, article = " ".join(german.SHORT.get(word, (word,))).partition(" ")
    return (prep, article) if article in german.DEFINITE else ("", "")


def _contraction(blank):
    """zum / zur, im / ins, and the long forms."""
    prep, article = _with_article(blank.typed)
    right = next((option for option in blank.options if _with_article(option)[0] == prep),
                 blank.right)  # zur Schule or in die Schule: compare in der with in die
    wanted, target = _with_article(right)
    if not prep or not wanted:
        return None
    if (prep, article) == (wanted, target):
        return Reason(f"Not wrong, but German normally shortens **{prep} {article}** to "
                      f"**{right}**.", True)
    shown = ""
    if plain(blank.typed) in german.SHORT:
        shown = f"**{blank.typed.lower()}** = {prep} + {article}. "
    if prep != wanted:
        return Reason(f"{shown}This phrase takes **{wanted}**, not {prep}.")
    tags = blank.tags if right == blank.right else \
        {**blank.tags, "case": "Akkusativ" if target in ("die", "das", "den") else "Dativ"}
    need = needed(german.DEFINITE[target], tags)
    if need is None or article == target:
        return None
    cells = {cell for cell in german.DEFINITE[article] if cell[0] in TWO_WAY}
    return Reason(shown + _wrong_cell(f"**{article}**", cells, need)) if cells else None


def _relative(blank):
    """den / denen, der / dessen in a relative clause."""
    typed, right = plain(blank.typed), plain(blank.right)
    if right not in german.RELATIVE:
        return None
    if typed in german.RELATIVE:
        need = needed(german.RELATIVE[right], blank.tags)
        if need is None or any((need[0], gender) in german.RELATIVE[typed] for gender in need[1]):
            return None
        text = _wrong_cell(f"**{typed}**", german.RELATIVE[typed], need)
        return Reason(text.replace("This sentence needs", "The relative clause needs")
                      .replace("but this noun is", "but the noun before the comma is"))
    if typed in ("des", "den") or right in ("denen", "dessen", "deren"):
        return Reason("Relative pronouns look like der, die, das, except for **denen** (Dativ "
                      "plural) and **dessen, deren** (Genitiv).")
    return None


# ---------- adjective endings ----------
DECLENSIONS = {"comparative": ("mixed",), "superlative": ("weak",), "after alle": ("weak",),
               "adjective as a noun": ("strong", "mixed", "weak")}


def _adjective(blank):
    """-e / -en / -er after der, ein or nothing."""
    stem = re.search(r"(\w+)___", blank.prompt)
    typed = plain(blank.typed)
    if stem and typed.startswith(stem.group(1).lower()):
        typed = typed[len(stem.group(1)):]
    case, gender = blank.tags.get("case", ""), blank.tags.get("gender", "")
    cell, name = (case, gender), blank.tags.get("declension", "strong")
    rows = [row for row in DECLENSIONS.get(name, (name if name in german.ADJECTIVES else "strong",))
            if cell in german.ADJECTIVES[row].get(blank.right, ())]
    if typed not in german.ADJECTIVES["strong"] or not rows:
        return None
    row = rows[0]
    fits = [other for other, table in german.ADJECTIVES.items()
            if other != row and cell in table.get(typed, ())]
    if fits:
        where = join([german.AFTER[other] for other in fits], "or")
        return Reason(f"**-{typed}** would be right {where}. Here the adjective stands "
                      f"{german.AFTER[row]}: **-{blank.right}**.")
    if typed not in german.ADJECTIVES[row]:
        return Reason(f"**-{typed}** is never used {german.AFTER[row]}.")
    return Reason(_wrong_cell(f"**-{typed}** ({german.AFTER[row]})", german.ADJECTIVES[row][typed],
                              (case, {gender})))


# ---------- pronouns ----------
def person_asked(blank, fitting):
    """The person a pronoun question asks for: '(er)' in the prompt, a tag, or the only fit."""
    found = re.search(r"\(([^)]*)\)\s*$|\(([^)]*)\)", blank.prompt)
    text = (found.group(1) or found.group(2)) if found else blank.tags.get("person", "")
    text = {"sie, she": "sie (she)", "sie (sg.)": "sie (she)", "sie, they": "sie (they)",
            "sie (pl.)": "sie (they)", "Sie": "Sie (formal)"}.get(text, text)
    if text in german.PRONOUNS:
        return text
    return fitting[0] if len(fitting) == 1 else ""


def _pronoun_cases(rows):
    """'the Dativ of er or es', 'the Dativ of sie (she) or the Nominativ of ihr'."""
    cases, groups = {}, {}
    for person, case in rows:
        cases.setdefault(person, []).append(case)
    for person, found in cases.items():
        groups.setdefault(tuple(found), []).append(person)
    return join([f"the {join(found, 'or')} of {join(persons, 'or')}"
                  for found, persons in groups.items()], "or")


def _pronoun(blank):
    """ihn / ihm, ihr / ihnen."""
    typed, right = german.pronoun(blank.typed), german.pronoun(blank.right)
    cases = {found for _person, found in right}
    case = blank.tags.get("case") or (next(iter(cases)) if len(cases) == 1 else "")
    who = person_asked(blank, [person for person, found in right if found == case])
    if case in cases and plain(blank.typed) == "sich":
        return Reason("**sich** only goes with er, sie, es and Sie.")
    if case not in cases or not who or not typed:
        return None
    return _wrong_pronoun(blank, typed, case, who)


def _wrong_pronoun(blank, typed, case, who):
    """The case is wrong, the person is wrong, or both."""
    shown = f"**{blank.typed}**"
    same = [found for person, found in typed if person == who]
    if case in same:
        return None
    if same:
        return Reason(f"{shown} is the {join(same, 'or')}. This sentence needs the {case}.")
    others = [person for person, found in typed if found == case]
    if others:
        owner = "" if blank.typed.lower() in others else \
            f": {shown} belongs to {join(others, 'or')}"
        return Reason(f"The case is right, but not the person{owner}. Here you need **{who}** in "
                      f"the {case}.")
    return Reason(f"{shown} is {_pronoun_cases(typed)}. Here you need the {case} of {who}.")


def _reflexive(blank):
    """mich / mir / sich."""
    typed, right, who = plain(blank.typed), plain(blank.right), blank.tags.get("person", "")
    if right == "sich":
        if typed in ("ihn", "ihm", "ihr", "sie", "ihnen", "es"):
            return Reason("With er, sie, es and Sie the reflexive pronoun is always **sich**.")
        if german.pronoun(typed):
            return Reason(f"**{typed}** does not go with this subject. With er, sie, es and Sie it "
                          "is always **sich**.")
        return None
    if typed == "sich":
        return Reason(f"**sich** only goes with er, sie, es and Sie. The subject here is {who}.")
    return _pronoun(Blank(blank.typed, blank.options, blank.tags, ""))


# ---------- verbs ----------
def _helper_forms():
    """{form: [(verb, tense, person), ...]} of sein, haben, werden, the modal verbs and wissen."""
    found = {}
    for verb, tenses in german.FULL.items():
        for tense, forms in tenses.items():
            for person, form in zip(german.PERSONS, forms.split()):
                found.setdefault(form, []).append((verb, tense, person))
    return found


HELPERS = _helper_forms()


def _expected(tags, right):
    """The part of {(tense, person)} the quiz asks for; None if the sentence decides."""
    wanted = EXPECTED.get(tags.get("quiz"))
    if isinstance(wanted, tuple):
        wanted = wanted[tags["blank"]]
    form = tags.get("form", "")
    if tags.get("quiz") == "220":
        wanted = next((value for name, value in EXPECTED_FORM.items() if form.startswith(name)),
                      "Präsens")
    picked = {cell for cell in right if cell[0] == wanted}
    if picked:
        return picked
    left = {cell for cell in right if cell[0] != "imperative"}
    return left if len({tense for tense, _p in left}) == 1 else None


def _tense_or_person(shown, typed, right):
    """Compare {(tense, person)} of the typed and of the right form of one verb."""
    shared = {tense for tense, _p in typed} & {tense for tense, _p in right}
    finite = [tense for tense in shared if tense in FINITE]
    if finite:
        mine, wanted = ([person for person in german.PERSONS
                         if any((tense, person) in side for tense in finite)]
                        for side in (typed, right))
        if set(mine) & set(wanted):
            return None
        return f"{shown[0]} goes with {join(mine)}, {shown[1]} with {join(wanted)}."
    if shared:
        return None
    order = list(TENSES)
    mine = sorted({tense for tense, _p in typed if tense != "imperative"} or {"imperative"},
                  key=order.index)
    wanted = sorted({tense for tense, _p in right}, key=order.index)
    return (f"{shown[0]} is {join([TENSES[t] for t in mine], 'or')}. Here you need "
            f"{join([TENSES[t] for t in wanted[:1]])}.")


def _helper(blank):
    """bin / habe, wurde / würde, kann / könnt."""
    typed, right = plain(blank.typed), plain(blank.right)
    if typed not in HELPERS or right not in HELPERS or blank.tags.get("quiz") == "110":
        return None
    if right in german.FULL and not blank.tags.get("person") and typed != right:
        return Reason("After a modal verb the infinitive stands at the end.") \
            if blank.tags.get("tense") == "with modal" else None
    verbs = [verb for verb, _t, _p in HELPERS[right]]
    same = [row for row in HELPERS[typed] if row[0] in verbs]
    if not same:
        other = HELPERS[typed][0][0]
        if typed == other:
            return Reason(f"This sentence needs a form of **{verbs[0]}**, not of {other}.")
        return Reason(f"**{typed}** is a form of {other}. This sentence needs a form of "
                      f"**{verbs[0]}**.")
    verb = same[0][0]
    text = _tense_or_person((f"**{typed}**", f"**{right}**"),
                            {row[1:] for row in same if row[0] == verb},
                            {row[1:] for row in HELPERS[right] if row[0] == verb})
    return Reason(text) if text else None


def _infinitive_of(prompt):
    """The verb a question names: '(aufstehen)', '(anfangen, Präteritum)', 'gehen: heute ...'."""
    found = (re.search(r"\((?:\w+, )?([a-zäöüß]+n)(?:, [^)]*)?\)", prompt)
             or re.match(r"([a-zäöüß]+n): heute", prompt))
    name = found.group(1) if found else ""
    return "" if german.determiner(name) and name != "sein" else name


def _principal_parts(verb):
    """'gehen, ging, gegangen' (with er/sie/es when the present changes too)."""
    prefix, base = german.split_verb(verb)
    third = german.present(base)[2]
    changed = [third] if third != german.regular_present(base)[2] else []
    return ", ".join([base, *changed, german.past(base)[0],
                      german.participle(verb).removeprefix(prefix)])


def _participle(verb, typed):
    """ge- forgotten, not needed, or in the wrong place; -t or -en."""
    prefix, base = german.split_verb(verb)
    right = german.participle(verb)
    if prefix and typed in ("ge" + right.replace("ge", "", 1), "ge" + verb, "ge" + prefix + base):
        return f"With separable verbs **ge** goes after the prefix: **{right}**."
    if "ge" + right.replace("ge", "", 1) == right and typed == right[2:]:
        return f"The **ge-** is missing: **{right}**."
    if not german.takes_ge(base) and typed == "ge" + right:
        kind = "end in -ieren" if base.endswith("ieren") else "start with be-, ge-, er-, ver- ..."
        return f"No **ge-** here: verbs that {kind} do not take it."
    if right.endswith("t") and typed == right[:-1].removesuffix("e") + "en":
        return f"**{verb}** is a regular verb, so its participle ends in **-t**."
    return ""


def _verb(blank):
    """Another form of the right verb, or one that does not exist."""
    typed, right = plain(blank.typed), plain(blank.right)
    verb = _infinitive_of(blank.prompt)
    if not verb:  # a gap text does not name the verb: the only one that has both forms
        verbs = [name for name in german.VERB_OF.get(right, ())
                 if typed in german.verb_forms(name) or typed in german.irregular_guesses(name)]
        verb = verbs[0] if len(verbs) == 1 else ""
    forms = german.verb_forms(verb) if verb else {}
    if right not in forms or not typed:
        return None
    if "infinitive with zu" in {tense for tense, _p in forms.get(right, ())}:
        return _zu_missing(verb, typed)
    prefix = german.split_verb(verb)[0]
    if prefix and typed == prefix + right and re.search(rf"\b{prefix}\b", blank.prompt):
        return Reason(f"The prefix **{prefix}** already stands at the end. Type only "
                      f"**{blank.right}**.", True)
    wanted = _expected(blank.tags, forms[right])
    if right == verb != "lassen" and blank.tags.get("quiz") in ("365", "367", "400", "410"):
        wanted = {("infinitive", "")}
    if typed in (f"zu {verb}", german.with_zu(verb)) and right == verb and (
            wanted is None or ("infinitive", "") in wanted):
        return Reason("No **zu** here: this construction takes the plain infinitive.")
    if typed in forms and wanted is None:
        return _other_form(typed, right, forms)
    text = (_tense_or_person((f"**{typed}**", f"**{right}**"), forms[typed], wanted)
            if typed in forms else _no_such_form(verb, typed, wanted or forms[right]))
    return Reason(text) if text else None


def _no_such_form(verb, typed, wanted):
    """A participle put together wrongly, or an irregular verb treated as a regular one."""
    text = _participle(verb, typed) if "Partizip II" in {tense for tense, _p in wanted} else ""
    guesses = german.irregular_guesses(verb)
    if not text and typed in guesses:
        start = "is not the participle:" \
            if guesses[typed] == "Partizip II" and typed.endswith("en") else \
            "follows the regular rule, but"
        text = f"**{typed}** {start} {verb} is irregular: **{_principal_parts(verb)}**."
    return text


def _other_form(typed, right, forms):
    """The right form could be two things: say only what the typed one is."""
    mine = {tense for tense, _p in forms[typed]}
    if (mine & {tense for tense, _p in forms[right]}) - {"imperative"}:
        return None
    names = join([name for tense, name in TENSES.items() if tense in mine], "or")
    return Reason(f"**{typed}** is {names}. Here you need **{right}**.")


def _zu_missing(verb, typed):
    """kochen instead of zu kochen, zu aufstehen instead of aufzustehen."""
    right = german.with_zu(verb)
    if typed == verb:
        return Reason("The **zu** is missing.")
    if " " not in right and typed in (f"zu {verb}", right.replace("zu", " zu ", 1),
                                      right.replace("zu", "zu ", 1)):
        return Reason(f"With separable verbs **zu** goes inside the verb, in one word: "
                      f"**{right}**.")
    kinds = {tense for tense, _p in german.verb_forms(verb).get(typed, ())}
    names = [name for tense, name in TENSES.items() if tense in kinds]
    return Reason(f"**{typed}** is {join(names, 'or')}. Here you need the infinitive with **zu**: "
                  f"**{right}**.") if names else None


# ---------- nouns, adjectives, numbers ----------
def _named(prompt):
    """The word in brackets at the end of a question: '(Student)', '(alt)'."""
    found = re.search(r"\(([\wäöüÄÖÜß]+)\)\s*$", prompt)
    return found.group(1) if found else ""


PLURAL_ENDINGS = ("", "e", "n", "en", "er", "nen", "s", "se")


def _plural(blank):
    """das Kind -> die ___."""
    found = re.match(r"(?:der|die|das) (\S+) -> die ___", blank.prompt)
    if not found:
        return None
    one, typed, right = found.group(1), plain(blank.typed), plain(blank.right)
    typed = typed.removeprefix("die ")
    if typed == one.lower() != right:
        return Reason(f"**{one}** is the singular.")
    stem = one.lower().translate(FOLD)
    ends = [word.translate(FOLD)[len(stem):] for word in (typed, right)]
    if ends[0] != ends[1] and ends[0] in PLURAL_ENDINGS and all(
            word.translate(FOLD).startswith(stem) for word in (typed, right)):
        shown = [f"**-{end}**" if end else "no ending" for end in ends]
        return Reason(f"The plural of {one} has {shown[1]}, not {shown[0]}."
                      if ends[0] else f"The ending is missing: {shown[1]}.")
    return None


def _weak_noun(blank):
    """den Studenten, dem Kollegen."""
    noun, form = _named(blank.prompt), blank.tags.get("form", "")
    typed, right = plain(blank.typed), plain(blank.right)
    if form not in german.CASES or not noun or german.determiner(noun):
        return None
    if typed == noun.lower() != right:
        return Reason(f"**{noun}** without an ending is only the Nominativ. This sentence needs "
                      f"the {form}.")
    if right == noun.lower() and typed in (right + "n", right + "en"):
        return Reason("This is the subject (Nominativ), the only form without **-n** or **-en**.")
    if typed.endswith("s") and typed.rstrip("s").removesuffix("e") in (noun.lower(), right):
        return Reason("These nouns take **-n** or **-en** in the Genitiv, not -s.")
    return None


def _comparison(blank):
    """alt, älter, am ältesten."""
    base, form = _named(blank.prompt).lower(), blank.tags.get("form", "")
    typed, right = plain(blank.typed), plain(blank.right)
    if not base or blank.tags.get("quiz") != "230" or not form:
        return None
    top = right.endswith(("ste", "sten", "ßte", "ßten"))
    more = german.COMPARED.get(base, "")
    if typed.startswith("mehr ") and not top:
        return Reason("German does not compare with **mehr**: the adjective takes **-er**.")
    if typed == base != right:
        wanted = "the superlative (-ste, am -sten)" if top else "the comparative (-er)"
        return Reason(f"**{base}** is the basic form. This sentence needs {wanted}.")
    if top and (typed == more or typed.endswith("er")
                and typed.translate(FOLD).startswith(base.translate(FOLD))):
        return Reason(f"**{typed}** is the comparative. This sentence needs the superlative.")
    if right == base and (typed == more or typed.endswith("er")):
        return Reason("**so ... wie** compares equal things: the adjective stays in its basic "
                      "form.")
    return None


def _number(blank):
    """Digits, or drei for the third."""
    typed = plain(blank.typed)
    if typed.rstrip(".").isdigit() and not blank.right.isdigit():
        return Reason("Write the number as a word.")
    counting = ("eins", "zwei", "drei", "vier", "fünf", "sechs", "sieben", "acht", "neun", "zehn",
                "elf", "zwölf", "zwanzig", "dreißig")
    if blank.tags.get("topic") == "ordinal" and typed in counting:
        return Reason(f"**{typed}** is for counting. A date or an order takes **-te** or **-ten** "
                      "(first, second, third).")
    return None


# ---------- da / wo, small words ----------
COMPOUND = re.compile(r"(da|wo)(r?)(an|auf|aus|bei|durch|für|gegen|in|mit|nach|über|um|unter|von|"
                      r"vor|zu)$")


def _people_or_things(blank):
    """auf wen, but worauf and darauf."""
    typed, right, kind = plain(blank.typed), plain(blank.right), blank.tags.get("kind", "")
    found = COMPOUND.match(right)
    if kind not in ("people", "wo-compound", "da-compound"):
        return None
    if found and typed == found.group(3):
        return Reason(f"The preposition is right, but for a thing it needs **{found.group(1)}** in "
                      f"front of it: **{right}**.")
    if kind == "people" and COMPOUND.match(typed):
        return Reason("Words with **wo** and **da** are only for things. For a person the "
                      f"preposition stays on its own: **{right}**.")
    if typed in german.SMALL_WORDS and not COMPOUND.match(typed):
        return Reason(f"**{typed}** does not fit here. The verb in brackets takes "
                      f"**{found.group(3) if found else right}**."
                      if kind != "da-compound" else f"**{typed}** does not fit here. The word in "
                      f"brackets is **{found.group(3)}**, so you need **{right}**.")
    return None


def _da_wo(blank):
    """darauf / worauf, auf was."""
    typed, right = plain(blank.typed), plain(blank.right)
    kinds = {"wo": "asks a question", "da": "points back to something already named"}
    found = COMPOUND.match(right)
    if not found:
        return None
    head = found.group(1)
    if typed.endswith(" was") and right.endswith(typed.split()[0]):
        return Reason(f"**{typed}** is spoken German. The standard word is **{right}**.")
    if typed[:2] in kinds and typed[:2] != head and typed[2:] == right[2:]:
        return Reason(f"**{typed}** {kinds[typed[:2]]}, **{right}** {kinds[head]}.")
    if found.group(2) and typed == head + found.group(3):
        return Reason(f"Before a vowel an **r** is added: **{right}**.")
    if COMPOUND.match(typed) and typed[:2] == head:
        return Reason(f"Right beginning, wrong preposition: here it is **{found.group(3)}**.")
    return None


def _split_prefix(blank):
    """The second blank of a separable verb: an, auf and zu are prefixes here, not prepositions."""
    verb = _infinitive_of(blank.prompt)
    if blank.tags.get("quiz") != "220" or not blank.tags["blank"] or \
            not verb.startswith(plain(blank.right)):
        return None
    return Reason(f"The verb is **{verb}**, so its prefix is **{blank.right}**.")


def _small_word(blank):
    """wenn / als / wann, seit / vor, wo / wohin: what both words mean."""
    typed, right = plain(blank.typed), plain(blank.right)
    words = german.SMALL_WORDS
    if typed == right or typed not in words or right not in words:
        return None
    pair = blank.tags.get("verb") or blank.tags.get("expression")
    if pair:  # warten auf, stolz auf: the preposition is part of a fixed pair
        return Reason(f"**{typed}** does not fit here. Learn the preposition together with its "
                      f"word: **{pair}**.")
    phrase = blank.tags.get("structure", "")
    if phrase.startswith(right) and phrase in IN_ORDER_TO:
        mine = f"{typed.removeprefix('an')} ... zu"
        mine = f"**{mine}** = {IN_ORDER_TO[mine]}" if mine in IN_ORDER_TO else \
            f"**{typed}** = {words[typed]}"
        return Reason(f"{mine}. Here you need **{phrase}** ({IN_ORDER_TO[phrase]}).")
    return Reason(f"**{typed}** = {words[typed]}. **{right}** = {words[right]}.")


# ---------- one blank ----------
RULES = (_split_prefix, _nicht_or_kein, _number, _contraction, _helper, _verb, _people_or_things,
         _da_wo, _plural, _weak_noun, _comparison, _pronoun)


def _special_rules(quiz):
    """Rules for quizzes whose words also exist as something else (der = article or pronoun)."""
    if quiz.type_id == "adj_ending":
        return (_adjective,)
    names = {"132": _pronoun, "225": _reflexive, "320": _relative, "135": _determiner,
             "206": _determiner}
    first = names.get(quiz.id[:3])
    return (first,) if first else (*coach_b2.rules_for(quiz.id[:3]), *RULES, _determiner)


def _blank_reason(quiz, blank):
    """The first rule that has something certain to say about one blank."""
    spelling = () if _is_an_answer(quiz, plain(blank.typed)) else (_typo,)
    rules = (_capitals, *_special_rules(quiz), _umlaut, _too_much, _small_word, *spelling)
    if quiz.cfg.lang != "de":
        rules = (_capitals, _umlaut, _too_much, *spelling)
    return next((found for found in (rule(blank) for rule in rules) if found), None)


def _tags_of(question, idx, count):
    """The tags of one blank ('Dativ+Akkusativ' names both blanks in order)."""
    tags = dict(question["tags"])
    for name in ("case", "gender"):
        parts = tags.get(name, "").split("+")
        if len(parts) == count > 1:
            tags[name] = parts[idx]
        elif len(parts) > 1:
            tags.pop(name)
    return {**tags, "blank": idx}


def _connector(question, given):
    """entweder ... oder instead of weder ... noch."""
    first, second = (plain(text) for text in given)
    right = plain(question["answer"].split(",")[0].split("/")[0])
    if first not in german.PAIRS or right not in german.PAIRS:
        return None
    (mate, meaning), (_other, wanted) = german.PAIRS[first], german.PAIRS[right]
    if first == right:
        return Reason(f"**{first}** always goes with **{mate}**.") if second != mate else None
    return Reason(f"**{first} ... {mate}** = {meaning}. Here you need: {wanted}.")


def blanks_of(quiz, question, given):
    """Every blank as a Blank."""
    parts = question["answer"].split(",")
    return [Blank(" ".join(typed.split()), tuple(opt.strip() for opt in part.split("/")),
                  {**_tags_of(question, idx, len(parts)), "quiz": quiz.id[:3]},
                  question["prompt"])
            for idx, (typed, part) in enumerate(zip(given, parts))]


def _is_right(quiz, blank):
    """Whether this blank alone is right."""
    return quiz.norm(blank.typed) in {quiz.norm(option) for option in blank.options}


def _fill(quiz, question, given):
    """Sentences with one or more blanks."""
    blanks = blanks_of(quiz, question, given)
    if question["tags"].get("connector") and len(blanks) == 2:
        return _connector(question, given)
    if len(blanks) == 1:
        return _blank_reason(quiz, blanks[0]) if blanks[0].typed else None
    wrong = [idx for idx, blank in enumerate(blanks) if not _is_right(quiz, blank)]
    wanted = [quiz.norm(blank.right) for blank in blanks]
    typed = [quiz.norm(blank.typed) for blank in blanks]
    if sorted(typed) == sorted(wanted):
        return Reason("The right words, in the wrong boxes.", True)
    if " ".join(word for word in typed if word) == " ".join(wanted):
        return Reason("All right, but each box takes one part.", True)
    if len(wanted) == 2 and typed[0] == wanted[1] + wanted[0]:
        return Reason(f"This verb splits: **{blanks[0].right} ... {blanks[1].right}**.", True)
    lines, close = [], True
    for idx in wrong:
        found = _blank_reason(quiz, blanks[idx]) if blanks[idx].typed else None
        close = close and bool(found and found.close)
        if found:
            lines.append(f"({idx + 1}) {found.text}")
    right = [f"({idx + 1})" for idx in range(len(blanks)) if idx not in wrong]
    if right:
        lines.insert(0, f"{join(right)} {'is' if len(right) == 1 else 'are'} right.")
    return Reason("\n".join(lines), close and bool(wrong)) if lines else None


# ---------- sentences ----------
def _closest(quiz, question, given):
    """The accepted sentence that is most like the typed one, as words."""
    mark = " / " if quiz.type_id == "dictation" else MARK
    variants = [words_of(text)
                for text in (*question["answer"].split(mark), *question.get("also", ()))]
    typed = [quiz.norm(word) for word in words_of(given)]
    return max(variants, key=lambda words: (
        Counter(typed) == Counter(quiz.norm(word) for word in words),
        _shared_start(typed, [quiz.norm(word) for word in words]),
        SequenceMatcher(None, typed, [quiz.norm(word) for word in words]).ratio()))


def _shared_start(first, second):
    """How many words are the same from the start."""
    count = 0
    while count < min(len(first), len(second)) and first[count] == second[count]:
        count += 1
    return count


def _order(typed, words, bare):
    """All the words are there, but in another order."""
    count = _shared_start(typed, bare)
    if not count:
        return Reason(f"All the words are right, only the order is not. Start with "
                      f"**{words[0]}**.")
    start = " ".join(words[:count])
    return Reason(f"All the words are right, only the order is not. It is right up to "
                  f"**{start}**, then comes **{words[count]}**.")


def _sentence(quiz, question, given):
    """Word order, combined sentences and dictation."""
    typed, words = words_of(given[0]), _closest(quiz, question, given[0])
    sides = [[quiz.norm(word) for word in side] for side in (typed, words)]
    if not typed:
        return None
    if Counter(sides[0]) == Counter(sides[1]):
        return _order(sides[0], words, sides[1])
    return _differences(quiz, typed, words, SequenceMatcher(None, *sides, False))


def _differences(quiz, typed, words, matcher):
    """Missing, wrong and extra words, when most of the sentence is there."""
    if len(typed) > 3 and matcher.ratio() < .5:
        return None
    lines, close = [], True
    for kind, i, j, k, end in matcher.get_opcodes():
        mine, wanted = " ".join(typed[i:j]), " ".join(words[k:end])
        if kind == "delete":
            lines.append(f"**{mine}** is too much.")
        elif kind == "insert":
            lines.append(f"**{wanted}** is missing.")
        elif kind == "replace":
            lines.append(f"**{mine}** should be **{wanted}**.")
            close = close and distance(quiz.norm(mine), quiz.norm(wanted)) <= 2
            continue
        close = close and kind == "equal"
    if len(lines) > 3:
        return None
    return Reason(" ".join(lines), close)


# ---------- cases and buttons ----------
def _case_name(text):
    """akk -> Akkusativ (also the full names)."""
    return next((case for case in german.CASES
                 if text and case.lower().startswith(text.strip().lower()[:3])), "")


def _asked_case(prompt, typed, right):
    """[den Hund]: the preposition decides, or the question the phrase answers."""
    found = re.search(r"(\w+) \[", prompt)
    word = found.group(1).lower() if found else ""
    group = next((case for case, names in PREPOSITIONS.items()
                  if word in names.split(", ")), "")
    if group == "Wechsel" and right in TWO_WAY:
        where = "a place (wo?)" if right == "Dativ" else "a direction (wohin?)"
        return Reason(f"**{word}** is a two-way preposition. This is {where}, so {right}.")
    if group == right:
        return Reason(f"**{word}** takes the {right}.")
    if right == "Nominativ" and prompt[0] != "[" and word in ("ist", "sind", "war", "waren"):
        return Reason("After **sein** the second noun is Nominativ too: both are the same thing.")
    return Reason(f"The {typed} answers {CASE_QUESTIONS[typed]}. Here the question is "
                  f"{CASE_QUESTIONS[right]}.")


def _which_case(quiz, question, given):
    """Identify the case, and verbs with their case."""
    typed = _case_name(given[0])
    right = [_case_name(part) for part in question["answer"].split("/")]
    if not typed or not right[0]:
        return None
    if quiz.type_id == "case_id":
        return _asked_case(question["prompt"], typed, right[0])
    if right[0] == "Nominativ":
        return Reason("After sein, werden and bleiben both sides are the same thing: Nominativ "
                      "twice.")
    if typed == "Nominativ":
        return Reason("The Nominativ is the subject. This is about the person or thing the verb "
                      "acts on.")
    verb, _space, asked = question["prompt"].partition(" (")
    text = f"Most verbs take the Akkusativ. **{verb}** is one of the exceptions with the Dativ."
    if right[0] == "Akkusativ":
        text = f"**{verb}** is an ordinary verb: its object is Akkusativ."
    elif asked:
        text = ("The question is about the person who gets something: Dativ. The thing itself is "
                "Akkusativ.")
    return Reason(text)


def _which_preposition(_quiz, question, given):
    """The groups of prepositions."""
    typed = PREP_NAMES.get(given[0].strip().lower()[:3].replace("wec", "wechsel"), "")
    right = PREP_NAMES.get(question["answer"].split("/")[0].strip(), "")
    if not typed or not right:
        return None
    name = "two-way prepositions" if right == "Wechsel" else f"prepositions with the {right}"
    return Reason(f"It belongs to the {name}: {PREPOSITIONS[right]}.")


# ---------- vocabulary and matching ----------
def _noun(typed, right):
    """The article is missing or wrong, for one accepted noun."""
    article, _space, noun = right.partition(" ")
    if article not in ("der", "die", "das") or not noun:
        return None
    if typed == noun.lower():
        return Reason(f"The article is missing. Learn it with the word: **{right}**.", True)
    first, _space, rest = typed.partition(" ")
    if rest == noun.lower() and first in ("der", "die", "das"):
        return Reason(f"Right word, wrong article: **{right}**.", True)
    return None


def _cards(cfg):
    """{word in lower case: (word, English)} of every vocabulary card."""
    found = {}
    for quiz in core.shared_quizzes(cfg)[0]:
        if quiz.type_id == "vocab":
            for card in quiz.questions:
                found.setdefault(card["answer"].lower(), (card["answer"], card["prompt"]))
    return found


def _vocab(quiz, question, given):
    """A word of the vocabulary decks."""
    typed = plain(given[0])
    options = [question["answer"], *question.get("also", [])]
    blank = Blank(given[0], tuple(options), {}, "")
    if not typed:
        return None
    found = next((found for found in (_noun(typed, option) for option in options) if found), None)
    found = found or _capitals(blank) or _other_form_of_word(question, typed, options[0])
    if found:
        return found
    other = _cards(quiz.cfg).get(typed)
    if other:
        return Reason(f"**{other[0]}** means {other[1]}.")
    return _umlaut(blank) or _typo(blank)


def _other_form_of_word(question, typed, right):
    """The verb without sich, a verb form, or the plural of the noun."""
    plural = re.search(r"Plural: (die [\wäöüÄÖÜß -]+)", question["note"])
    text = ""
    if right.startswith("sich ") and typed == plain(right)[5:]:
        text = f"The **sich** is missing: **{right}**."
    elif right in german.VERB_OF.get(typed, ()):
        text = f"The right verb, but the card asks for the infinitive: **{right}**."
    elif plural and typed in (plural.group(1).lower(), plural.group(1).lower()[4:]):
        text = f"**{plural.group(1)}** is the plural."
    return Reason(text, True) if text else None


def _pairs(_quiz, question, given):
    """How many pairs are right."""
    right = question["answer"].split(",")
    count = sum(typed.strip().upper() == letter for typed, letter in zip(given, right))
    return Reason(f"{count} of {len(right)} {'is' if count == 1 else 'are'} right.") \
        if count else None


# ---------- entry point ----------
COACHES = {"word_order": _sentence, "combine": _sentence, "dictation": _sentence,
           "case_id": _which_case, "verb_case": _which_case, "prep_case": _which_preposition,
           "vocab": _vocab, "pairs": _pairs, "fill_blank": _fill, "cloze": _fill,
           "adj_ending": _fill}


def why(quiz, question, given):
    """Why ``given`` is wrong, as a Reason, or None."""
    coach = COACHES.get(quiz.type_id)
    if coach is None or not any(text.strip() for text in given):
        return None
    return coach(quiz, question, given)
