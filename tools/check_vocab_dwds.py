"""Check the vocabulary decks against DWDS (https://www.dwds.de).

For every noun card (``der Bahnhof | die Bahnhöfe``) the script opens the DWDS entry page
and compares the article and the plural. Differences are written to ``dwds_report.csv``.
Plural column markers: ``-`` no plural, ``~`` hardly ever plural (any DWDS plural is fine),
``pl`` the card is itself a plural (not compared). Hand-checked exceptions: ``REVIEWED``.

Run it on your own computer (it needs internet access). Python 3.9+, standard library only.

    python tools/check_vocab_dwds.py --word Kassenbon     # first test: shows what was parsed
    python tools/check_vocab_dwds.py --selftest           # parser self-test (no internet)
    python tools/check_vocab_dwds.py                      # check every noun in content/<lang>/
    python tools/check_vocab_dwds.py --deck vocab_b1 --limit 20   # only decks named like that

Be polite to the DWDS server: the default is one request per second, results are cached in
``tools/dwds_cache.json`` (so a second run is fast and an interrupted run can be resumed).
Check the DWDS terms of use before running it on a large scale.
"""
import argparse
import configparser
import csv
import html
import json
import re
import ssl
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CACHE_FILE = Path(__file__).resolve().parent / "dwds_cache.json"
REPORT_FILE = Path(__file__).resolve().parent / "dwds_report.csv"
USER_AGENT = "CaseTrainer-vocab-check/1.0 (personal language-learning project)"
ARTICLES = {"der", "die", "das"}
GENDER = {"Maskulinum": "der", "Femininum": "die", "Neutrum": "das"}
NO_PLURAL = {"", "-", "–", "—", "−"}
RARE_PLURAL = "~"  # card: a plural exists but is hardly used (any DWDS answer is fine)
PLURAL_FORM = "pl"  # card: the word is entered in the plural (die Eltern): plural not compared
PARSER_VERSION = 4  # cached results from an older parser are looked up again
REVIEWED = {  # checked by hand: card -> why the DWDS result is not a mistake on the card
    "das Praktikum": "die Praktika is the standard plural (Duden); DWDS shows Praktiken too",
    "der Handel": "no plural for trade; die Händel (quarrels) is a different word",
    "die Beförderung": "die Beförderungen is normal for promotions at work",
    "der Abgeordnete": "endings like an adjective: die Abgeordneten, but viele Abgeordnete",
    "die künstliche Intelligenz": "adjective + noun, no entry of its own; it is die Intelligenz",
}
USAGE_LABELS = {"selten", "ch", "a", "d", "österr", "österreichisch", "schweiz", "schweizerisch",
                "veraltet", "veraltend", "landschaftlich", "umgangssprachlich", "regional",
                "auch", "oder", "und", "besonders", "fachsprachlich", "süddeutsch", "norddeutsch"}
SENSE_NUMBER = re.compile(r"^[\d.,¹²³⁴⁵⁶⁷⁸⁹⁰ ]+$")  # "2", "1.", superscript homonym numbers
DEFAULT_FIELDS = "prompt,answer,plural,theme,level,note"
BLOCK_WORDS = ("Substantiv", "Verb", "Adjektiv", "Adverb", "Pronomen", "Präposition",
               "Konjunktion", "Interjektion", "Partikel", "Artikel", "Numerale")


# ---------------------------------------------------------------- reading the decks
def read_cards(lang, deck_filter=""):
    """Return the vocabulary cards of all content/<lang>/*.ini decks that have cards."""
    cards, seen = [], set()
    for path in sorted((ROOT / "content" / lang).glob("*.ini")):
        if deck_filter and deck_filter not in path.name:
            continue
        parser = configparser.ConfigParser(interpolation=None, delimiters=("=",))
        parser.read(path, encoding="utf-8")
        if parser.get("quiz", "type", fallback="") != "vocab":
            continue
        if not parser.has_section("questions"):
            continue
        raw_fields = parser.get("quiz", "fields", fallback=DEFAULT_FIELDS)
        fields = [field.strip() for field in raw_fields.split(",")]
        for line in parser["questions"].values():
            if not line.strip():
                continue
            parts = [p.strip() for p in line.split("|")]
            parts += [""] * (len(fields) - len(parts))
            row = dict(zip(fields, parts))
            card = {"deck": path.stem, "english": row["prompt"], "answer": row["answer"],
                    "plural": row.get("plural", ""), "note": row.get("note", "")}
            if card["answer"] not in seen:
                seen.add(card["answer"])
                cards.append(card)
    return cards


def split_article(answer):
    """'der Bahnhof' -> ('der', 'Bahnhof'); a word without an article -> (None, word)."""
    words = answer.split(None, 1)
    if len(words) == 2 and words[0].lower() in ARTICLES:
        return words[0].lower(), words[1]
    return None, answer


# ---------------------------------------------------------------- parsing a DWDS page
def page_lines(page):
    """Turn a DWDS HTML page into a list of short text lines (one per HTML element)."""
    page = re.sub(r"(?is)<(script|style|noscript)\b.*?</\1>", " ", page)
    page = re.sub(r"<[^>]+>", "\n", page)
    lines = []
    for raw in page.split("\n"):
        line = " ".join(html.unescape(raw).replace("\xa0", " ").split())
        if line:
            lines.append(line)
    return lines


def value_after(lines, index, label, lemma=""):
    """Value of 'Label: value', on the same line and/or the following ones, up to the next "·"
    or label. Several parts are joined: "Betten · selten Bette" style fields keep every form
    (sense numbers are dropped; usage labels such as "selten" or "CH" are dropped later)."""
    parts = []
    rest = lines[index].split(label, 1)[1].strip(" :")
    if rest and rest != "·":
        parts.append(rest)
    for later in lines[index + 1:index + 8]:
        if later == "·" or later.endswith(":") or (is_part_of_speech(later) and later != lemma):
            break
        parts.append(later.strip(" :"))
    return " ".join(part for part in parts if not SENSE_NUMBER.match(part)).strip()


def is_part_of_speech(line):
    """'Verb' or 'Substantiv (Femininum)' start a new entry; 'Artikels' (a word form) does not."""
    return any(line == word or line.startswith(word + " (") for word in BLOCK_WORDS)


def parse_entries(page, lemma=""):
    """Extract the noun entries (gender, genitive, plural) from a DWDS page. ``lemma`` is the
    word itself: a line with just that word (der Artikel!) does not end an entry."""
    lines = page_lines(page)
    entries = []
    for idx, line in enumerate(lines):
        if not line.startswith("Substantiv"):
            continue
        window = " ".join(lines[idx:idx + 3])
        found = re.search(r"\(([^)]*)\)", window)
        names = re.findall(r"Maskulinum|Femininum|Neutrum", found.group(1)) if found else []
        genders = [GENDER[name] for name in names]
        entry = {"genders": genders, "genitive": "", "plural": ""}
        for pos in range(idx, min(idx + 14, len(lines))):
            if pos > idx and is_part_of_speech(lines[pos]) and lines[pos] != lemma:
                break
            if "Genitiv Singular" in lines[pos]:
                entry["genitive"] = value_after(lines, pos, "Genitiv Singular", lemma)
            if "Nominativ Plural" in lines[pos]:  # can appear twice: Betten, then "selten Bette"
                found_plural = value_after(lines, pos, "Nominativ Plural", lemma)
                entry["plural"] = " / ".join(p for p in (entry["plural"], found_plural) if p)
        if genders:
            entries.append(entry)
    return entries


# ---------------------------------------------------------------- fetching
SSL_CONTEXT = None  # set by make_ssl_context(); None means the Python default


def make_ssl_context(cafile="", insecure=False):
    """Build the TLS context: --insecure, --cafile, the certifi bundle, else the default."""
    if insecure:
        context = ssl.create_default_context()
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE
        return context
    if cafile:
        return ssl.create_default_context(cafile=cafile)
    try:
        import certifi  # pylint: disable=import-outside-toplevel
        return ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        return ssl.create_default_context()


def fetch_page(lemma, timeout=20):
    """Download https://www.dwds.de/wb/<lemma>; return (status, html or '')."""
    url = "https://www.dwds.de/wb/" + urllib.parse.quote(lemma)
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(request, timeout=timeout, context=SSL_CONTEXT) as response:
                return "ok", response.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as err:
            if err.code == 404:
                return "not_found", ""
            if err.code in (429, 500, 502, 503, 504) and attempt < 2:
                time.sleep(5 * (attempt + 1))
                continue
            return f"error {err.code}", ""
        except (urllib.error.URLError, TimeoutError) as err:
            if isinstance(getattr(err, "reason", None), ssl.SSLError):
                return f"error {err}  (certificate problem: see --cafile / --insecure)", ""
            if attempt == 2:
                return f"error {err}", ""
            time.sleep(3)
    return "error", ""


def lookup(lemma, cache, fetcher, delay):
    """Cached DWDS lookup of one lemma; only successful and 404 results are cached."""
    if lemma in cache and cache[lemma].get("parser") == PARSER_VERSION:
        return cache[lemma]
    status, page = fetcher(lemma)
    result = {"status": status, "parser": PARSER_VERSION,
              "entries": parse_entries(page, lemma) if status == "ok" else []}
    if status in ("ok", "not_found"):
        cache[lemma] = result
        CACHE_FILE.write_text(json.dumps(cache, ensure_ascii=False, indent=1), encoding="utf-8")
    time.sleep(delay)
    return result


# ---------------------------------------------------------------- comparing
def plural_set(text):
    """'Streits/Streite' -> {'streits', 'streite'}; 'Parks, CH Pärke' -> {'parks', 'pärke'}.
    Dashes mean no plural; usage labels (selten, CH, österr. ...) are not forms."""
    if text.strip() in NO_PLURAL:
        return set()
    words = re.findall(r"[A-Za-zÄÖÜäöüß()]+(?:-[A-Za-zÄÖÜäöüß()]+)*", text)
    return {word.lower() for word in words if word.lower().strip("()") not in USAGE_LABELS}


def skip_reason(card):
    """'OK (...)' for cards that are not compared (reviewed by hand, or entered as a plural)."""
    if card["answer"] in REVIEWED:
        return "OK (reviewed: " + REVIEWED[card["answer"]] + ")"
    if card["plural"].strip() == PLURAL_FORM:
        return "OK (plural form, not compared)"
    return ""


def compare(card, result):
    """Return (status, dwds_gender, dwds_plural) for one noun card."""
    article, _lemma = split_article(card["answer"])
    skipped = skip_reason(card)
    if skipped:
        return skipped, "", ""
    if result["status"] == "not_found":
        return "NOT_FOUND", "", ""
    if result["status"] != "ok":
        return "ERROR " + result["status"], "", ""
    entries = result["entries"]
    if not entries:
        return "NO_NOUN_ENTRY (page has no noun entry, or the parser missed it)", "", ""
    shown_gender = " | ".join("/".join(e["genders"]) for e in entries)
    shown_plural = " | ".join(e["plural"] or "-" for e in entries)
    matching = [e for e in entries if article in e["genders"]]
    if not matching:
        return "GENDER_DIFFERS", shown_gender, shown_plural
    return _plural_status(card["plural"].strip(), matching), shown_gender, shown_plural


def _plural_status(expected, matching):
    """Compare the plural written on the card with the plurals DWDS lists for the noun."""
    if expected == RARE_PLURAL:
        return "OK"
    if expected in NO_PLURAL:
        listed = any(plural_set(e["plural"]) for e in matching)
        return "PLURAL_LISTED_BY_DWDS" if listed else "OK"
    wanted = expected.lower()
    if wanted.startswith("die "):
        wanted = wanted[4:]
    if any(wanted in plural_set(e["plural"]) for e in matching):
        return "OK"
    return "PLURAL_DIFFERS"


# ---------------------------------------------------------------- command line
SAMPLE_INLINE = ("<div><span>Kassenbon</span> · <span>Substantiv</span> <span>(Maskulinum)</span> "
                 "· <span>Genitiv Singular:</span> <b>Kassenbons</b> · "
                 "<span>Nominativ Plural:</span> <b>Kassenbons</b></div>")
SAMPLE_SPLIT = ("<div><span>Streit</span><span> · </span><span>Substantiv (Maskulinum)</span>"
                "<span> · </span><span>Genitiv Singular:</span><span>Streit(e)s</span>"
                "<span> · </span><span>Nominativ Plural:</span><span>Streits/Streite</span></div>")
SAMPLE_NUMBERED = ("<div><span>Bett</span> · <span>Substantiv (Neutrum)</span> · "
                   "<span>Genitiv Singular:</span> <b>Bett(e)s</b> · <span>Nominativ Plural:</span>"
                   "<sup>2</sup><b>Betten</b></div>")
SAMPLE_ARTIKEL = ("<div><span>Artikel</span> · <span>Substantiv (Maskulinum)</span> · "
                  "<span>Genitiv Singular:</span><span>Artikels</span> · "
                  "<span>Nominativ Plural:</span><span>Artikel</span></div>")
SAMPLE_LABELLED = ("<div><span>Park</span> · <span>Substantiv (Maskulinum)</span> · "
                   "<span>Genitiv Singular:</span><span>Parks</span> · "
                   "<span>Nominativ Plural:</span><span>Parks</span>, <span>CH</span> "
                   "<span>Pärke</span></div>")
SAMPLE_RARE = ("<div><span>Bett</span> · <span>Substantiv (Neutrum)</span> · "
                   "<span>Nominativ Plural:</span><sup>1</sup><span>selten</span><span>Bette</span>"
                   ", <sup>2</sup><span>Betten</span></div>")
SAMPLE_TWICE = ("<div><span>Bett</span> · <span>Substantiv (Neutrum)</span> · "
                "<span>Genitiv Singular:</span><span>Bett(e)s</span> · "
                "<span>Nominativ Plural:</span><span>Betten</span> · "
                "<span>Nominativ Plural:</span><span>selten</span> <span>Bette</span></div>")
SAMPLE_TWO = ("<p>Substantiv (Maskulinum) · Genitiv Singular: Sees · Nominativ Plural: Seen</p>"
              "<p>Substantiv (Femininum) · Genitiv Singular: See · Nominativ Plural: -</p>")


def _verdict(answer, plural, entries):
    """Status string of compare() for an invented card and parsed entries."""
    return compare({"answer": answer, "plural": plural}, {"status": "ok", "entries": entries})[0]


def selftest():
    """Check the parser and the comparison on invented HTML shapes (no internet)."""
    one = parse_entries(SAMPLE_INLINE)
    two = parse_entries(SAMPLE_SPLIT)
    both = parse_entries(SAMPLE_TWO)
    checks = [
        one == [{"genders": ["der"], "genitive": "Kassenbons", "plural": "Kassenbons"}],
        two == [{"genders": ["der"], "genitive": "Streit(e)s", "plural": "Streits/Streite"}],
        [entry["genders"] for entry in both] == [["der"], ["die"]],
        _verdict("der Streit", "die Streite", two) == "OK",
        _verdict("der Streit", "-", two) == "PLURAL_LISTED_BY_DWDS",
        _verdict("das Streit", "-", two) == "GENDER_DIFFERS",
        _verdict("die See", "-", both) == "OK",
        _verdict("der See", "die Seen", both) == "OK",
        _verdict("der See", "die Seeen", both) == "PLURAL_DIFFERS",
        parse_entries(SAMPLE_NUMBERED, "Bett")[0]["plural"] == "Betten",
        parse_entries(SAMPLE_ARTIKEL, "Artikel")[0]["plural"] == "Artikel",
        _verdict("die See", RARE_PLURAL, both) == "OK",
        _verdict("der Park", "die Parks", parse_entries(SAMPLE_LABELLED, "Park")) == "OK",
        _verdict("das Bett", "die Betten", parse_entries(SAMPLE_RARE, "Bett")) == "OK",
        plural_set("Parks, CH Pärke") == {"parks", "pärke"},
        parse_entries(SAMPLE_TWICE, "Bett")[0]["plural"] == "Betten / selten Bette",
        _verdict("das Bett", "die Betten", parse_entries(SAMPLE_TWICE, "Bett")) == "OK",
        _verdict("die Eltern", PLURAL_FORM, []).startswith("OK"),
    ]
    print("selftest:", "all passed" if all(checks) else f"FAILED {checks}")
    return all(checks)


def run(args, fetcher=fetch_page):
    """Check all noun cards and write the CSV report; returns the list of report rows."""
    cache = {}
    if CACHE_FILE.exists() and not args.refresh:
        cache = json.loads(CACHE_FILE.read_text("utf-8"))
    cards = [c for c in read_cards(args.lang, args.deck) if split_article(c["answer"])[0]]
    if args.limit:
        cards = cards[:args.limit]
    rows, failures = [], 0
    for number, card in enumerate(cards, 1):
        lemma = split_article(card["answer"])[1]
        result = lookup(lemma, cache, fetcher, args.delay)
        status, gender, plural = compare(card, result)
        failures = failures + 1 if status.startswith("ERROR") else 0
        rows.append([card["deck"], card["english"], card["answer"], card["plural"],
                     gender, plural, status])
        if not status.startswith("OK") or args.show_ok:
            print(f"[{number}/{len(cards)}] {card['answer']:28} {status}  "
                  f"(DWDS: {gender}; plural {plural})")
        if failures >= 5:
            print("Stopping: 5 failed requests in a row (blocked, offline or rate-limited).")
            break
    write_report(rows)
    return rows


def write_report(rows):
    """Write the CSV report and print the summary line."""
    with open(REPORT_FILE, "w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.writer(handle)
        writer.writerow(["deck", "english", "card", "card_plural", "dwds_gender",
                         "dwds_plural", "status"])
        writer.writerows(rows)
    problems = sum(1 for row in rows if not row[-1].startswith("OK"))
    print(f"Checked {len(rows)} nouns, {problems} to look at. Report: {REPORT_FILE}")


def main():
    """Parse the command line and run."""
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(
        description="Check vocabulary articles and plurals against DWDS.")
    parser.add_argument("--lang", default="de", help="content/<lang> folder (default de)")
    parser.add_argument("--deck", default="", help="only decks whose file name contains this text")
    parser.add_argument("--limit", type=int, default=0, help="check only the first N nouns")
    parser.add_argument("--delay", type=float, default=1.0,
                        help="seconds between requests (default 1)")
    parser.add_argument("--refresh", action="store_true", help="ignore the cache")
    parser.add_argument("--show-ok", action="store_true", help="also print nouns that match")
    parser.add_argument("--word", help="look up one word and show what was parsed")
    parser.add_argument("--debug", action="store_true",
                        help="with --word: print the page text lines")
    parser.add_argument("--selftest", action="store_true", help="run the parser self-test and exit")
    parser.add_argument("--cafile", default="",
                        help="PEM file with the certificates to trust (e.g. your company's)")
    parser.add_argument("--insecure", action="store_true",
                        help="skip certificate checks (public read-only pages; last resort)")
    args = parser.parse_args()
    global SSL_CONTEXT  # pylint: disable=global-statement
    SSL_CONTEXT = make_ssl_context(args.cafile, args.insecure)
    if args.selftest:
        sys.exit(0 if selftest() else 1)
    if args.word:
        status, page = fetch_page(args.word)
        print("status:", status)
        if args.debug:
            print("\n".join(page_lines(page)[:80]))
        print("parsed noun entries:",
              json.dumps(parse_entries(page, args.word), ensure_ascii=False, indent=1))
        return
    run(args)


if __name__ == "__main__":
    main()
