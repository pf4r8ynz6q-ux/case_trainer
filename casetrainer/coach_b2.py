"""Explanations for the B2 grammar quizzes: passive, reported speech, participles, prefixes.

``rules_for(number)`` gives ``coach.py`` the extra rules of a quiz (by the number in its file
name). Each rule looks at one blank and returns a ``Reason``, or None when it has nothing certain
to say; then the general rules take over.
"""
from casetrainer import german
from casetrainer.coach_parts import Reason, join, plain

ENDINGS = ("en", "em", "er", "es", "e", "")
MORE_VERBS = (  # in the quiz about participles, but not in the tables of german.py
    "abfahren", "ankommen", "anstellen", "beantworten", "beschädigen", "bezahlen", "diskutieren",
    "lösen", "verletzen", "veröffentlichen", "wachsen", "zittern")
PREFIXES = ("wieder", "durch", "unter", "über", "um")
INSTEAD = {"nachdem": "nach", "bevor": "vor", "während": "während", "seitdem": "seit",
           "weil": "wegen", "obwohl": "trotz", "wenn": "bei", "indem": "durch", "um": "zur",
           "da": "wegen"}
CERTAIN = {"muss": "the speaker is sure", "dürfte": "probably", "könnte": "maybe",
           "soll": "people say so", "will": "he or she claims it"}


# ---------- passive ----------
def passive_werden(blank):
    """worden, geworden and werden are different forms, not a matter of spelling."""
    typed, right = plain(blank.typed), plain(blank.right)
    forms = ("worden", "geworden", "werden")
    if typed not in forms or right not in forms or typed == right:
        return None
    if right == "werden":
        return Reason(f"**{typed}** is a participle. Here you need the infinitive **werden**.")
    if typed == "geworden" and right == "worden":
        return Reason("**geworden** goes with werden on its own (Er ist krank geworden). In the "
                      "passive the participle is short: **worden**.")
    return Reason(f"**werden** is the infinitive. Here you need the participle **{right}**.") \
        if typed == "werden" else None


def _without_passive(blank):
    """man in the wrong case, -bar, and werden where bekommen is needed."""
    typed, right, form = plain(blank.typed), plain(blank.right), blank.tags.get("form")
    if form == "man" and (typed == "man" or typed.startswith("ein")):
        case = {"man": "Nominativ", "einen": "Akkusativ", "einem": "Dativ"}[right]
        return Reason("**man** has only two other forms: **einen** (Akkusativ) and **einem** "
                      f"(Dativ). This sentence needs the {case}.")
    if form == "-bar" and not typed.endswith("bar"):
        return Reason("The ending is **-bar**, right after the stem of the verb.")
    if form == "bekommen" and typed in ("wird", "werden", "wurde", "wurden"):
        return Reason("With werden the person would stand in the Dativ (ihm, den Kindern). Here "
                      f"the person is the subject, so it is **{right}**.")
    if typed.startswith("zu ") and right == german.with_zu(typed[3:]) != typed:
        return Reason("With separable verbs **zu** goes inside the verb, in one word: "
                      f"**{right}**.")
    if right == "ließe" and typed in ("lässt", "ließ"):
        return Reason(f"**{typed}** is not the Konjunktiv II. This is only imagined: **ließe**.")
    return None


# ---------- reported speech ----------
def reported(verb):
    """The Konjunktiv I for er/sie/es: habe, wisse, abfahre, sei."""
    if verb == "sein":
        return "sei"
    return (verb[:-2] if verb.endswith("en") else verb[:-1]) + "e"


def _reported_verb(right):
    """The verb a form of the Konjunktiv I or II belongs to, or ''."""
    if right in ("sei", "seien"):
        return "sein"
    verbs = [verb for verb in (*german.FULL, *german.STRONG, "leben", "abfahren")
             if right == reported(verb) or right in german.verb_forms(verb)]
    return verbs[0] if verbs else {"kämen": "kommen"}.get(right, "")


def _konjunktiv(blank):
    """ist / wäre instead of sei, haben instead of hätten."""
    typed, right, form = plain(blank.typed), plain(blank.right), blank.tags.get("form", "")
    verb = _reported_verb(right)
    if not verb or typed == right or blank.tags.get("blank"):
        return None
    kinds = {tense for tense, _person in german.verb_forms(verb).get(typed, ())}
    kinds |= {"Konjunktiv II"} if verb == "kommen" and typed in ("käme", "kämen") else set()
    if verb == "sein" and typed in ("seie", "sei", "seien"):
        return Reason("**sei** is singular and has no ending. **seien** is plural.")
    if form == "use Konjunktiv II":
        text = _second_kind(typed, right, reported(verb), kinds)
    elif kinds & {"Präsens", "Präteritum"}:
        text = (f"**{typed}** is the normal form (Indikativ). Here you need the Konjunktiv I: "
                f"**{right}**.")
    elif "Konjunktiv II" in kinds:
        text = (f"**{typed}** is the Konjunktiv II. Written German uses it only where the "
                f"Konjunktiv I looks like the normal form. Here it does not: **{right}**.")
    else:
        text = _no_reported_form(typed, right, kinds, "Konjunktiv I")
    return Reason(text) if text else None


def _second_kind(typed, right, first_kind, kinds):
    """Reported speech where the Konjunktiv I looks like the normal form: hätten, kämen."""
    if right.endswith("n") and typed in (first_kind, "käme"):
        return (f"**{typed}** is singular (er, sie or es). Here somebody reports about several "
                f"people: **{right}**.")
    if "Präsens" in kinds:
        return (f"**{typed}** would look like the normal form. Then reported speech takes the "
                f"Konjunktiv II: **{right}**.")
    if "Konjunktiv II" in kinds:
        return ""  # only the person is wrong: hätte / hätten
    return _no_reported_form(typed, right, kinds, "Konjunktiv II")


def _no_reported_form(typed, right, kinds, wanted):
    """The Präteritum, a participle or an infinitive in reported speech."""
    names = join([f"the {kind}" for kind in sorted(kinds)], "or") if kinds else ""
    return f"**{typed}** is {names}. Here you need the {wanted}: **{right}**." if names else ""


def _split_at_the_end(blank):
    """fährt ab instead of abfahre."""
    typed, right = plain(blank.typed).split(), plain(blank.right)
    if len(typed) == 2 and right.startswith(typed[1]) and " " not in right:
        return Reason("At the end of a clause the verb stands in one word.")
    return None


# ---------- Konjunktiv II ----------
def _no_wenn(blank):
    """Wenn ich das gewusst, ... needs its verb."""
    if blank.tags.get("use") == "wenn left out" and plain(blank.typed) == "wenn":
        return Reason("With wenn the verb would have to stand at the end. Here **wenn** is left "
                      f"out, so the verb comes first: **{blank.right}**.")
    return None


def _needs_haben_or_sein(blank):
    """Du konntest ... fragen können: the first part has to be hätte or wäre."""
    typed, right = plain(blank.typed), plain(blank.right)
    helpers = {form for verb in ("haben", "sein")
               for form in german.FULL[verb]["Konjunktiv II"].split()}
    verb = blank.prompt.rpartition("(")[2].rstrip(")")
    if right in helpers and verb in german.VERBS and typed in german.verb_forms(verb):
        return Reason("The Konjunktiv II of the past starts with a form of **hätte** or **wäre**: "
                      f"here **{right}**. The form of {verb} stands at the end.")
    return None


# ---------- participles before a noun ----------
def _bare(word, stems):
    """The participle a form belongs to, without the ending of an adjective, or ''."""
    return next((word.removesuffix(end) for end in ENDINGS
                 if word.endswith(end) and word.removesuffix(end) in stems), "")


def _participles(right):
    """(Partizip I, Partizip II) of the verb the right answer comes from, or None."""
    for verb in (*german.VERBS, *MORE_VERBS):
        pair = f"{verb}d", german.participle(verb)
        if pair[1] and _bare(right, pair):
            return pair
    return None


def _participle(blank):
    """gekochte / kochende, and right participles with the wrong ending."""
    typed, right = plain(blank.typed), plain(blank.right)
    pair = _participles(right)
    if pair is None or typed == right:
        return None
    mine, wanted = _bare(typed, pair), _bare(right, pair)
    if not mine:
        return Reason(f"This is the infinitive. The participle is **{wanted}**, plus an ending.") \
            if typed == pair[0][:-1] and wanted == pair[0] else _too_many_ge(typed, wanted)
    if mine == wanted:
        ending = right[len(wanted):]
        return Reason(f"The participle is right. Here it takes the ending **-{ending}**."
                      if ending else "The participle is right. It belongs to the verb here, not to "
                      "a noun, so it takes no ending.")
    if blank.tags.get("participle") == "zu + Partizip I":
        return Reason(f"After **zu** comes the Partizip I: **{wanted}**. Together they mean that "
                      "it can or must be done.")
    if wanted == pair[0]:
        return Reason(f"**{mine}** is the Partizip II: it is over, or it was done to the noun. "
                      f"Here the noun is doing it: Partizip I, **{wanted}**.")
    return Reason(f"**{mine}** is the Partizip I: the noun is doing it. Here it was done to the "
                  f"noun, or it is over: Partizip II, **{wanted}**.")


def _too_many_ge(typed, wanted):
    """gebeschädigt, gediskutiert."""
    if typed.startswith("ge" + wanted) and not wanted.endswith("nd"):
        return Reason(f"No **ge-** here: the participle is **{wanted}**.")
    return None


# ---------- separable or not ----------
def _prefix(blank):
    """untergeschrieben, überkocht, fährt um, wiederzuholen."""
    typed, right = plain(blank.typed), plain(blank.right)
    word = right.removeprefix("zu ")
    prefix = next((found for found in PREFIXES if word.startswith(found)), "")
    if not prefix or typed == right:
        return None
    if blank.tags.get("kind") == "separable":
        missing = right.startswith(prefix + "ge") and typed.startswith(prefix) and \
            not typed.startswith(prefix + "ge")
        return Reason("This verb is separable here, so **ge** goes between the prefix and the "
                      f"verb: **{right}**.") if missing else None
    why = ""
    if typed == "ge" + right:
        why = "so its participle has no **ge-**"
    elif typed.startswith((prefix + "ge", prefix + "zu")):
        why = "so nothing goes between the prefix and the verb"
    elif typed.endswith(" " + prefix):
        why = "so the prefix stays in front"
    return Reason(f"This verb is inseparable here, {why}: **{right}**.") if why else None


def _participle_like_infinitive(blank):
    """umfahren, unterhalten: no ge- and the vowel of the infinitive."""
    typed, right = plain(blank.typed), plain(blank.right)
    if typed == right or f"({right})" not in blank.prompt:
        return None
    return Reason("This verb is inseparable here, so its participle has no ge-. It looks just like "
                  f"the infinitive: **{right}**.")


# ---------- fixed pairs, guesses, noun style ----------
def _guess(blank):
    """What the typed modal verb would mean."""
    typed, right = plain(blank.typed), plain(blank.right)
    if typed not in CERTAIN or typed == right:
        return None
    return Reason(f"**{typed}** = {CERTAIN[typed]}. Here you need: {CERTAIN[right]}.")


def _noun_style(blank):
    """weil in front of a noun."""
    typed, right = plain(blank.typed), plain(blank.right)
    if typed in INSTEAD and typed != right and right[:3] == INSTEAD[typed][:3]:
        return Reason(f"After **{typed}** comes a clause with a verb. In front of a noun you need "
                      f"a preposition: **{right}**.")
    return None


# ---------- relative clauses ----------
def _which_relative(blank):
    """was instead of wofür, dessen instead of deren, den instead of denen."""
    typed, right = plain(blank.typed), plain(blank.right)
    if right[:2] == "wo" and right not in ("wo", "wohin") and typed.split()[-1:] in (["was"],
                                                                                      ["das"]):
        return Reason("The verb of this part needs a preposition. With was it becomes one word: "
                      f"**{right}**.")
    if {typed, right} == {"dessen", "deren"}:
        return Reason("**dessen** goes with a masculine or neuter noun before the comma, **deren** "
                      "with a feminine noun or a plural.")
    if right in ("dessen", "deren"):
        return Reason(f"It means **whose**: {right}.")
    if (typed, right) == ("den", "denen"):
        return Reason("In the Dativ plural the relative pronoun is **denen**. den is the article.")
    if typed == "der" and right == "wer":
        return Reason("There is no noun before it. It means **anyone who**: wer.")
    return None


def _case_and_gender(blank):
    """Another form of der, die, das after the comma."""
    typed, right = plain(blank.typed), plain(blank.right)
    if typed == right or typed not in german.DEFINITE or right not in german.DEFINITE:
        return None
    if blank.tags.get("kind") == "nobody in particular":
        return Reason(f"It points back to **wer**, the subject, so it is Nominativ: **{right}**.")
    return Reason("The preposition decides the case, the noun before the comma decides the gender. "
                  f"Together that is **{right}** here.")


RULES = {"402": (_without_passive,), "405": (_split_at_the_end, _konjunktiv),
         "410": (_no_wenn, _needs_haben_or_sein), "415": (_participle,), "440": (_guess,),
         "445": (_participle_like_infinitive, _prefix), "450": (_noun_style,),
         "455": (_which_relative, _case_and_gender)}


def rules_for(number):
    """The extra rules of a quiz, first the ones that every quiz has."""
    return (passive_werden, *RULES.get(number, ()))
