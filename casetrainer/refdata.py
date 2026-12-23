"""Reference tables and grammar guide as data: parsing and lookups, no GUI code.

Used by the desktop windows (desktop/reference.py, desktop/guide.py) and by the website.
"""
import re

from casetrainer.palettes import CASE_NAMES

GUIDE_TITLE = "Grammar guide"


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
        if not line or line.startswith(("## ", "- ", "! ", "> ")):
            _flush(paragraph, "p", blocks)  # first the text above it, then the example
        if line and not _line_block(line, blocks):
            paragraph.append(line)
    if topics:
        _flush(paragraph, "p", topics[-1]["blocks"])
        _flush(table, "table", topics[-1]["blocks"])
    return topics


REFERENCE_TABS = {
    "205_dieser_ein_mein": "Dieser / kein",
    "300_adjective_endings": "Adjective endings",
    "207_a2_adjective_endings": "Adjective endings",
    "225_a2_reflexive_pronouns": "Pronouns",
    "320_b1_relative_pronouns": "Relative pronouns",
    "217_a2_contractions": "Contractions",
    "132_a1_personal_pronouns": "Pronouns",
    "135_a1_possessives": "Possessives",
    "206_a2_possessives_all_cases": "Possessives",
    "102_a1_articles_accusative": "Articles",
    "245_a2_two_way_prepositions": "Prepositions",
}
GUIDE_TOPICS = {  # quiz file name -> topic of the Grammar guide tab (when no table fits)
    "100_a1_present_tense": "Present tense", "105_a1_modal_verbs": "Modal verbs",
    "110_a1_negation_imperative": "Negation", "115_a1_a2_word_order": "Word order",
    "125_a1_noun_gender": "Gender", "130_a1_noun_plurals": "Plurals",
    "220_a2_separable_verbs": "Separable", "230_a2_comparatives": "Comparatives",
    "235_a2_haben_sein_perfekt": "Perfekt", "240_verb_government": "The four cases",
    "305_verb_forms": "Strong verbs", "310_word_order": "Word order",
    "315_b1_genitive": "Genitive", "325_b1_verb_prepositions": "Verbs with prepositions",
    "330_b1_da_wo_compounds": "Verbs with prepositions", "335_b1_konjunktiv_ii": "Konjunktiv II",
    "340_b1_passive": "Passive", "345_b1_combine_sentences": "Subordinate clauses",
    "250_a2_praeteritum": "Präteritum", "255_a2_subordinate_clauses": "Subordinate clauses",
    "355_b1_wenn_als_wann": "Subordinate clauses", "360_b1_time_prepositions": "Time prepositions",
    "260_a2_futur": "Future", "365_b1_zu_infinitive": "zu + infinitive",
    "370_b1_n_declination": "n-declension", "375_b1_indirect_questions": "Indirect questions",
    "380_b1_plusquamperfekt": "Plusquamperfekt", "107_a1_question_words": "Question words",
    "237_a2_partizip": "Perfekt", "357_b1_two_part_connectors": "Two-part connectors",
    "367_b1_lassen_brauchen": "lassen, brauchen",
    "400_b2_passive_forms": "Passive", "402_b2_passive_alternatives": "Passive",
    "405_b2_konjunktiv_i": "Konjunktiv I (", "410_b2_konjunktiv_ii_past": "Konjunktiv II",
    "415_b2_participle_attributes": "Participles", "420_b2_connectors": "Connectors",
    "425_b2_prepositions_formal": "Genitive",
    "430_b2_adjectives_nouns_prepositions": "Adjectives and nouns",
    "435_b2_noun_verb_phrases": "Noun and verb", "440_b2_modal_verbs_guessing": "Guesses",
    "445_b2_two_kinds_of_prefix": "Separable", "450_b2_noun_style": "Noun style",
    "455_b2_relative_clauses": "Relative clauses", "460_b2_word_order": "Word order",
}
PREP_CASES = {"akk": "Akkusativ", "dat": "Dativ", "gen": "Genitiv", "wechsel": "Wechsel"}
TABLE_META_KEYS = ("title", "columns", "note", "label_cols")


def _table_row(tab, quiz, question, case):
    """Row of a quiz's own reference table, for the tables that are not keyed by case."""
    if tab == "Contractions":  # jump to the row of the contraction that was asked for
        word = question["answer"].split("/")[0].strip().lower()
        return case if " " in word else word  # "in der" is no contraction: show the case
    if tab == "Pronouns" and quiz.id == "225_a2_reflexive_pronouns":
        return "Reflexiv (Akk)" if case.startswith("Akk") else "Reflexiv (Dat)"
    if tab == "Possessives":  # the row of the owner word: mein, dein, sein ...
        return question["tags"].get("owner")
    if tab == "Prepositions":  # two-way prepositions
        return "Wechsel"
    return case


def reference_target(quiz, question):
    """(tab title, row start) of the reference window that explains a question, or None."""
    if quiz.type_id == "prep_case":
        return "Prepositions", PREP_CASES.get(question["answer"].split("/")[0].strip().lower())
    case = re.split(r"[+,]", question["tags"].get("case", ""))[0].strip()  # "Dativ+Akkusativ"
    tab = REFERENCE_TABS.get(quiz.id)
    if tab:
        return tab, _table_row(tab, quiz, question, case)
    if quiz.id in GUIDE_TOPICS:
        return GUIDE_TITLE, GUIDE_TOPICS[quiz.id]
    return ("Articles", case) if case else None


def row_matches(cells, row):
    """True if a table row starts with ``row`` or lists it as its short form (second cell)."""
    if cells[0].startswith(row):
        return True
    return len(cells) > 1 and row in [part.strip() for part in cells[1].split(",")]


def case_tag(first_cell):
    """Return the colour tag for a row whose first cell starts with a case name."""
    for name in CASE_NAMES:
        if first_cell.startswith(name):
            return name
    return "plain"


def split_row(line, width):
    """Split a ``a | b | c`` row and pad it to the number of columns."""
    cells = [cell.strip() for cell in line.split("|")]
    return (cells + [""] * width)[:width]


def read_examples(parser, section):
    """Return {row key: [(german, english), ...]} from [examples.<section>]."""
    name = f"examples.{section}"
    if not parser.has_section(name):
        return {}
    found = {}
    for key, val in parser.items(name):
        pairs = []
        for sentence in val.split(" | "):
            german, _sep, english = sentence.strip().partition(" :: ")
            if german:
                pairs.append((german, english))
        found[key] = pairs
    return found


def load_reference(parser):
    """Read cases.ini into (title, tables, tips); old files with only [rows] still work."""
    title = parser.get("reference", "title", fallback="German Grammar Reference")
    tables = []
    for section in parser.sections():
        if not section.startswith("table"):
            continue
        columns = [col.strip() for col in parser.get(section, "columns", fallback="").split(",")]
        keys = [
            key for key, val in parser.items(section)
            if key not in TABLE_META_KEYS and val.strip()
        ]
        tables.append({
            "title": parser.get(section, "title", fallback=section),
            "columns": columns,
            "note": parser.get(section, "note", fallback=""),
            "label_cols": parser.getint(section, "label_cols", fallback=1),
            "keys": keys,
            "rows": [split_row(parser.get(section, key), len(columns)) for key in keys],
            "examples": read_examples(parser, section),
        })
    if not tables and parser.has_section("rows"):  # legacy single-table format
        raw = parser.get("reference", "columns", fallback="Case, Question, Role")
        columns = [col.strip() for col in raw.split(",")]
        rows = [split_row(val, len(columns)) for val in parser["rows"].values()]
        tables.append({"title": "Cases", "columns": columns, "note": "", "label_cols": 1,
                       "keys": [str(idx + 1) for idx in range(len(rows))], "rows": rows,
                       "examples": {}})
    tips = [val.strip() for val in parser["tips"].values()] if parser.has_section("tips") else []
    return title, tables, tips
