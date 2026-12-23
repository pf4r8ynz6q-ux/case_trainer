"""German forms as data: article, pronoun and adjective tables, and the forms of verbs.

``coach.py`` looks a wrong answer up here to say what it would have been right for. Everything is
plain tables and rules without any quiz knowledge; tests check them against the quiz answers.
"""
import re

CASES = ("Nominativ", "Akkusativ", "Dativ", "Genitiv")
GENDERS = ("masculine", "feminine", "neuter", "plural")
PERSONS = ("ich", "du", "er/sie/es", "wir", "ihr", "sie/Sie")


def _grid(text):
    """{form: {(case, gender), ...}} from rows 'm f n pl' in the order of CASES ('-' = nothing)."""
    found = {}
    for case, row in zip(CASES, text.split("|")):
        for gender, form in zip(GENDERS, row.split()):
            found.setdefault("" if form == "-" else form, set()).add((case, gender))
    return found


# ---------- articles and words that work like them ----------
DEFINITE = _grid("der die das die|den die das die|dem der dem den|des der des der")
RELATIVE = _grid("der die das die|den die das die|dem der dem denen|dessen deren dessen deren")
DER_ENDINGS = _grid("er e es e|en e es e|em er em en|es er es er")
EIN_ENDINGS = _grid("- e - e|en e - e|em er em en|es er es er")
ADJECTIVES = {
    "weak": _grid("e e e en|en e e en|en en en en|en en en en"),
    "mixed": _grid("er e es en|en e es en|en en en en|en en en en"),
    "strong": _grid("er e es e|en e es e|em er em en|en er en er"),
}
AFTER = {"weak": "after a word like der", "mixed": "after a word like ein",
         "strong": "without an article"}
MEANS = {  # stem: (which endings, what it means)
    "der": (DEFINITE, "the"), "dies": (DER_ENDINGS, "this"), "jed": (DER_ENDINGS, "every"),
    "welch": (DER_ENDINGS, "which"), "manch": (DER_ENDINGS, "some"), "all": (DER_ENDINGS, "all"),
    "ein": (EIN_ENDINGS, "a"), "kein": (EIN_ENDINGS, "no, not a"), "mein": (EIN_ENDINGS, "my"),
    "dein": (EIN_ENDINGS, "your (du)"), "sein": (EIN_ENDINGS, "his or its"),
    "ihr": (EIN_ENDINGS, "her, their or your (Sie)"),
    "unser": (EIN_ENDINGS, "our"), "euer": (EIN_ENDINGS, "your (ihr)"),
}
SHORT = {  # contraction: (preposition, article)
    "am": ("an", "dem"), "ans": ("an", "das"), "im": ("in", "dem"), "ins": ("in", "das"),
    "zum": ("zu", "dem"), "zur": ("zu", "der"), "beim": ("bei", "dem"), "vom": ("von", "dem"),
    "aufs": ("auf", "das"), "durchs": ("durch", "das"), "fürs": ("für", "das"),
    "ums": ("um", "das"), "übers": ("über", "das"),
}


def determiner(word):
    """(stem, {(case, gender), ...}) of an article, dieser- or ein-word, or None."""
    word = word.lower()
    if word in DEFINITE:
        return "der", DEFINITE[word]
    if word.startswith("eur"):
        word = "euer" + word[3:]
    for stem, (endings, _meaning) in MEANS.items():
        if stem != "der" and word.startswith(stem) and word[len(stem):] in endings:
            cells = endings[word[len(stem):]]
            if stem == "ein":  # there is no "einen Kinder": ein has no plural
                cells = {cell for cell in cells if cell[1] != "plural"}
            return stem, cells
    return None


def shown_stem(stem):
    """The stem the way a learner knows it: dies -> dieser, mein -> mein."""
    return stem + "er" if MEANS[stem][0] is DER_ENDINGS else stem


# ---------- pronouns ----------
PRONOUNS = {  # person: Nominativ, Akkusativ, Dativ
    "ich": ("ich", "mich", "mir"), "du": ("du", "dich", "dir"), "er": ("er", "ihn", "ihm"),
    "sie (she)": ("sie", "sie", "ihr"), "es": ("es", "es", "ihm"), "wir": ("wir", "uns", "uns"),
    "ihr": ("ihr", "euch", "euch"), "sie (they)": ("sie", "sie", "ihnen"),
    "Sie (formal)": ("sie", "sie", "ihnen"),
}


def pronoun(word):
    """[(person, case), ...] a personal pronoun stands for."""
    return [(person, case) for person, forms in PRONOUNS.items()
            for case, form in zip(CASES, forms) if form == word.lower()]


# ---------- verbs ----------
SEPARABLE = ("zurück", "kennen", "weiter", "fern", "fort", "auf", "aus", "vor", "nach", "mit",
             "los", "her", "hin", "weg", "ein", "an", "ab", "zu", "um", "bei")
NOT_SEPARABLE = ("antworten", "umarmen", "kennen")
INSEPARABLE = ("umarmen", "wiederholen", "durchsuchen")  # um-, wieder- and durch- can also split
WITHOUT_GE = ("be", "ge", "er", "ver", "zer", "ent", "emp", "miss", "über", "unter", "wider")
FULL = {  # verb: tense: ich du er wir ihr sie
    "sein": {"Präsens": "bin bist ist sind seid sind",
             "Präteritum": "war warst war waren wart waren",
             "Konjunktiv II": "wäre wärst wäre wären wärt wären"},
    "haben": {"Präsens": "habe hast hat haben habt haben",
              "Präteritum": "hatte hattest hatte hatten hattet hatten",
              "Konjunktiv II": "hätte hättest hätte hätten hättet hätten"},
    "werden": {"Präsens": "werde wirst wird werden werdet werden",
               "Präteritum": "wurde wurdest wurde wurden wurdet wurden",
               "Konjunktiv II": "würde würdest würde würden würdet würden"},
    "können": {"Präsens": "kann kannst kann können könnt können",
               "Präteritum": "konnte konntest konnte konnten konntet konnten",
               "Konjunktiv II": "könnte könntest könnte könnten könntet könnten"},
    "müssen": {"Präsens": "muss musst muss müssen müsst müssen",
               "Präteritum": "musste musstest musste mussten musstet mussten",
               "Konjunktiv II": "müsste müsstest müsste müssten müsstet müssten"},
    "dürfen": {"Präsens": "darf darfst darf dürfen dürft dürfen",
               "Präteritum": "durfte durftest durfte durften durftet durften",
               "Konjunktiv II": "dürfte dürftest dürfte dürften dürftet dürften"},
    "wollen": {"Präsens": "will willst will wollen wollt wollen",
               "Präteritum": "wollte wolltest wollte wollten wolltet wollten"},
    "sollen": {"Präsens": "soll sollst soll sollen sollt sollen",
               "Präteritum": "sollte solltest sollte sollten solltet sollten"},
    "möchten": {"Präsens": "möchte möchtest möchte möchten möchtet möchten"},
    "mögen": {"Präsens": "mag magst mag mögen mögt mögen",
              "Präteritum": "mochte mochtest mochte mochten mochtet mochten"},
    "wissen": {"Präsens": "weiß weißt weiß wissen wisst wissen",
               "Präteritum": "wusste wusstest wusste wussten wusstet wussten",
               "Konjunktiv II": "wüsste wüsstest wüsste wüssten wüsstet wüssten"},
    "tun": {"Präsens": "tue tust tut tun tut tun", "Präteritum": "tat tatst tat taten tatet taten"},
}
FULL_PARTICIPLES = {"sein": "gewesen", "haben": "gehabt", "werden": "geworden",
                    "können": "gekonnt", "müssen": "gemusst", "dürfen": "gedurft",
                    "wollen": "gewollt", "sollen": "gesollt", "mögen": "gemocht",
                    "wissen": "gewusst", "tun": "getan"}
STRONG = {verb: tuple(forms.split()) for verb, forms in (  # er-form, Präteritum, Partizip II
    row.split(": ") for row in """
beginnen: beginnt begann begonnen
beißen: beißt biss gebissen
bieten: bietet bot geboten
bitten: bittet bat gebeten
bleiben: bleibt blieb geblieben
brechen: bricht brach gebrochen
brennen: brennt brannte gebrannt
bringen: bringt brachte gebracht
denken: denkt dachte gedacht
empfehlen: empfiehlt empfahl empfohlen
essen: isst aß gegessen
fahren: fährt fuhr gefahren
fallen: fällt fiel gefallen
fangen: fängt fing gefangen
finden: findet fand gefunden
fliegen: fliegt flog geflogen
geben: gibt gab gegeben
gehen: geht ging gegangen
gelingen: gelingt gelang gelungen
gewinnen: gewinnt gewann gewonnen
halten: hält hielt gehalten
hängen: hängt hing gehangen
heißen: heißt hieß geheißen
helfen: hilft half geholfen
kennen: kennt kannte gekannt
kommen: kommt kam gekommen
laden: lädt lud geladen
lassen: lässt ließ gelassen
laufen: läuft lief gelaufen
leihen: leiht lieh geliehen
lesen: liest las gelesen
liegen: liegt lag gelegen
nehmen: nimmt nahm genommen
nennen: nennt nannte genannt
rufen: ruft rief gerufen
scheinen: scheint schien geschienen
schlafen: schläft schlief geschlafen
schließen: schließt schloss geschlossen
schneiden: schneidet schnitt geschnitten
schreiben: schreibt schrieb geschrieben
schwimmen: schwimmt schwamm geschwommen
sehen: sieht sah gesehen
singen: singt sang gesungen
sitzen: sitzt saß gesessen
sprechen: spricht sprach gesprochen
springen: springt sprang gesprungen
stehen: steht stand gestanden
stehlen: stiehlt stahl gestohlen
steigen: steigt stieg gestiegen
sterben: stirbt starb gestorben
streiten: streitet stritt gestritten
tragen: trägt trug getragen
treffen: trifft traf getroffen
trinken: trinkt trank getrunken
vergessen: vergisst vergaß vergessen
verlieren: verliert verlor verloren
wachsen: wächst wuchs gewachsen
waschen: wäscht wusch gewaschen
werfen: wirft warf geworfen
ziehen: zieht zog gezogen
entscheiden: entscheidet entschied entschieden
""".strip().splitlines())}
REGULAR = tuple("""
abholen absagen antworten anmachen arbeiten aufhören aufmachen aufräumen ausmachen baden bauen
begrüßen benutzen besichtigen besuchen bezahlen brauchen buchen danken dauern duschen einkaufen
erklären erzählen feiern fragen freuen frühstücken fühlen führen gehören glauben gratulieren
hoffen holen hören interessieren kaufen kochen kontrollieren kosten lachen landen leben legen
lernen lieben machen malen öffnen passieren putzen rauchen regnen reisen reparieren sagen schaffen
schauen schenken schicken schmecken spielen stellen studieren suchen tanzen telefonieren träumen
üben verdienen verkaufen versuchen vorstellen wandern warten wohnen zeigen zumachen
""".split())
NEEDS_E = re.compile(r"(?:[td]|(?:ch|[^aeiouäöülrhmn])[mn])$")  # arbeit-e-t, öffn-e-t
HISSING = re.compile(r"[sßzx]$")  # du heißt, du liest: only -t


def split_verb(verb):
    """('auf', 'stehen') for a separable verb, else ('', verb)."""
    if verb not in NOT_SEPARABLE:
        for prefix in SEPARABLE:
            rest = verb[len(prefix):]
            if verb.startswith(prefix) and len(rest) >= 5 and rest[-1] == "n":
                return prefix, rest
            if verb.startswith(prefix) and rest in FULL:
                return prefix, rest
    return "", verb


def known(verb):
    """The entry of STRONG a verb follows (verstehen like stehen) and its inseparable prefix."""
    if verb in STRONG:
        return "", STRONG[verb]
    for prefix in WITHOUT_GE:
        if verb.startswith(prefix) and verb[len(prefix):] in STRONG:
            return prefix, STRONG[verb[len(prefix):]]
    return "", None


def _stem(verb):
    """machen -> mach, wandern -> wander."""
    return verb[:-2] if verb.endswith("en") else verb[:-1]


def regular_present(verb):
    """The six forms of the present tense without any vowel change."""
    stem = _stem(verb)
    glue = "e" if NEEDS_E.search(stem) else ""
    second = stem + "t" if HISSING.search(stem) else stem + glue + "st"
    return [stem + "e", second, stem + glue + "t", verb, stem + glue + "t", verb]


def present(verb):
    """The six forms of the present tense."""
    if verb in FULL:
        return FULL[verb]["Präsens"].split()
    forms = regular_present(verb)
    prefix, strong = known(verb)
    if strong and prefix + strong[0] != forms[2]:  # the vowel changes with du and er/sie/es
        third = prefix + strong[0]
        changed = third[:-1]
        if third.endswith("ält"):
            forms[1] = third + "st"
        else:
            forms[1] = changed + ("t" if HISSING.search(changed) else "st")
        forms[2] = third
    return forms


def past_forms(first):
    """The six forms of a past tense from its ich-form."""
    if first.endswith("e"):
        return [first, first + "st", first, first + "n", first + "t", first + "n"]
    glue = "e" if re.search(r"[tdsßz]$", first) else ""
    ihr = first + ("e" if re.search(r"[td]$", first) else "") + "t"
    return [first, first + glue + "st", first, first + "en", ihr, first + "en"]


def regular_past(verb):
    """The ich-form a regular verb has in the past: machte, arbeitete."""
    stem = _stem(verb)
    return stem + ("e" if NEEDS_E.search(stem) else "") + "te"


def past(verb):
    """The six forms of the Präteritum."""
    if verb in FULL:
        return FULL[verb].get("Präteritum", "").split()
    prefix, strong = known(verb)
    return past_forms(prefix + strong[1] if strong else regular_past(verb))


def takes_ge(verb):
    """False for besuchen, verstehen, studieren."""
    if verb in INSEPARABLE or verb.endswith("ieren") and verb not in STRONG and len(verb) > 7:
        return False
    return verb in ("geben", "gehen", "essen", "erben") or not any(
        verb.startswith(prefix) and len(verb) - len(prefix) >= 4 for prefix in WITHOUT_GE)


def regular_participle(verb):
    """gemacht, besucht, studiert: the participle by the regular rule."""
    stem = _stem(verb)
    return ("ge" if takes_ge(verb) else "") + stem + ("e" if NEEDS_E.search(stem) else "") + "t"


def participle(verb):
    """The Partizip II (angerufen, besucht, gegangen)."""
    first, base = split_verb(verb)
    if first:
        return first + participle(base)
    if verb in FULL:
        return FULL_PARTICIPLES.get(verb, "")
    prefix, strong = known(verb)
    if strong is None:
        return regular_participle(verb)
    if not prefix:
        return strong[2]
    return prefix + (strong[2][2:] if strong[2].startswith("ge") else strong[2])


def with_zu(verb):
    """aufzustehen, zu kochen."""
    prefix, base = split_verb(verb)
    return f"{prefix}zu{base}" if prefix else f"zu {verb}"


def imperatives(verb):
    """The du form of the imperative: mach / mache, sprich, fahr."""
    if verb in FULL:
        return {"sein": ("sei",), "haben": ("hab", "habe"), "werden": ("werde",)}.get(verb, ())
    stem, changed = _stem(verb), present(verb)[2][:-1]
    if "e" in stem and "i" in changed and "i" not in stem:  # sprechen -> sprich, not spreche
        return (changed,)
    return (stem, stem + "e")


def verb_forms(verb):
    """{form: {(tense, person), ...}} of a verb. A separable verb is listed split (stehe) and,
    for subordinate clauses, in one piece (aufstehe)."""
    prefix, base = split_verb(verb)
    found = {}
    tenses = {"Präsens": present(base), "Präteritum": past(base)}
    if "Konjunktiv II" in FULL.get(base, {}):
        tenses["Konjunktiv II"] = FULL[base]["Konjunktiv II"].split()
    for tense, forms in tenses.items():
        for person, form in zip(PERSONS, forms):
            found.setdefault(form, set()).add((tense, person))
            if prefix:
                found.setdefault(prefix + form, set()).add((tense, person))
    for form in imperatives(base):
        found.setdefault(form, set()).add(("imperative", "du"))
    found[present(base)[4]].add(("imperative", "ihr"))
    if participle(verb):
        found.setdefault(participle(verb), set()).add(("Partizip II", ""))
    found.setdefault(verb, set()).add(("infinitive", ""))
    found.setdefault(with_zu(verb), set()).add(("infinitive with zu", ""))
    return found


def irregular_guesses(verb):
    """Forms a learner builds by the regular rules although the verb is irregular: {form: tense}."""
    prefix, base = split_verb(verb)
    if base in FULL or known(base)[1] is None:
        return {}
    guesses = {}
    for form in regular_present(base)[1:3]:
        guesses[form] = "Präsens"
    for form in past_forms(regular_past(base)):
        guesses[form] = "Präteritum"
    guesses[prefix + regular_participle(base)] = "Partizip II"
    guesses[prefix + regular_participle(base)[:-1].removesuffix("e") + "en"] = "Partizip II"
    real = verb_forms(verb)
    return {form: tense for form, tense in guesses.items() if form not in real}


def _index():
    """{form: {verb, ...}} of the common verbs, for sentences that do not name the verb."""
    found = {}
    for verb in {*REGULAR, *STRONG, *FULL}:
        for form in verb_forms(verb):
            found.setdefault(form, set()).add(verb)
    return found


VERB_OF = _index()
VERBS = tuple(sorted({*REGULAR, *STRONG, *FULL}))
COMPARED = {"gut": "besser", "viel": "mehr", "gern": "lieber", "hoch": "höher", "nah": "näher"}


# ---------- small words ----------
PAIRS = {
    "entweder": ("oder", "either ... or"), "weder": ("noch", "neither ... nor"),
    "sowohl": ("als auch", "both ... and"),
    "nicht nur": ("sondern auch", "not only ... but also"),
    "zwar": ("aber", "it is true that ... but"), "je": ("desto", "the more ... the more"),
}
SMALL_WORDS = {
    "ab": "from ... on", "aber": "but", "allerdings": "however",
    "als": "when (one time in the past), as or than", "am": "an + dem",
    "an": "at or on (the side of)", "andernfalls": "otherwise", "anstatt": "instead of",
    "anstelle": "in place of", "auf": "on top of", "aufgrund": "because of (formal)",
    "aus": "out of, from", "außer": "except", "außerdem": "besides", "bei": "at, near, with",
    "bevor": "before", "bezüglich": "regarding", "bis": "until", "da": "there, since",
    "dagegen": "against it, by contrast", "damit": "so that", "dann": "then",
    "das": "the, this (article or pronoun, one s)", "dass": "that (starts a clause, two s)",
    "denn": "because (normal word order)", "dennoch": "nevertheless (formal)",
    "deshalb": "that is why", "doch": "but, still", "durch": "through", "entweder": "either",
    "falls": "in case", "folglich": "consequently", "für": "for", "gegen": "against",
    "hingegen": "by contrast", "hinter": "behind", "in": "in, into",
    "indem": "by doing something", "innerhalb": "within, inside", "je": "the (more)",
    "kaum": "hardly", "laut": "according to", "mit": "with", "mithilfe": "with the help of",
    "nach": "after, to (a city or country)", "nachdem": "after (+ clause)", "neben": "next to",
    "nicht": "not", "noch": "still, yet (after weder: nor)", "ob": "whether", "obwohl": "although",
    "oder": "or", "ohne": "without", "seit": "since, for (still going on)", "sobald": "as soon as",
    "sodass": "so that (a result)", "sofern": "provided that", "solange": "as long as",
    "sondern": "but rather", "sonst": "otherwise", "soviel": "as far as (ich weiß)",
    "statt": "instead of", "stattdessen": "instead (with a main clause)", "trotz": "despite",
    "trotzdem": "nevertheless", "über": "over, about", "um": "around, at (a time)", "und": "and",
    "unter": "under", "von": "from, of, by", "vor": "ago, before, in front of",
    "während": "during, while", "wann": "when (in a question)", "warum": "why", "was": "what",
    "weder": "neither", "wegen": "because of", "weil": "because (verb at the end)",
    "welcher": "which", "wem": "to whom", "wen": "whom", "wenn": "if, whenever", "wer": "who",
    "wie": "how, or as in so ... wie", "wie lange": "how long", "wie viel": "how much",
    "wie viele": "how many", "wo": "where", "woher": "where from", "wohin": "where to", "zu": "to",
    "zugunsten": "in favor of", "zwar": "it is true that", "zwischen": "between",
}
