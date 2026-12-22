"""Core logic (no GUI): config, quiz base class, plugin registry, history."""
import configparser
from datetime import date, datetime, timedelta
import importlib
import importlib.util
import json
from pathlib import Path
import random
import re
import sys

from casetrainer import aloud

# Next to the .exe when packaged, the project folder (the parent of this package) otherwise
BASE = (
    Path(sys.executable).parent
    if getattr(sys, "frozen", False)
    else Path(__file__).resolve().parent.parent
)
REGISTRY = {}
BOX_DAYS = {1: 0, 2: 1, 3: 3, 4: 7, 5: 14}  # days until a question is due again, per box
MAX_BOX = 5


def next_box(box, item):
    """Leitner box of a question after this answer: one up when right, 1 when wrong. Right with
    a hint is right, but the question stays in (or drops to) the first two boxes, so that it
    comes back soon."""
    if not item["ok"]:
        return 1
    return min(box, 2) if item.get("hint") else min(box + 1, MAX_BOX)


def days_to_wait(box, item):
    """Days until the question is due again; after a right answer never on the same day."""
    return max(BOX_DAYS[box], int(bool(item["ok"])))


def register(cls):
    """Register a Quiz subclass in the global plugin registry."""
    REGISTRY[cls.type_id] = cls
    return cls


def read_ini(path):
    """Read and parse an INI configuration file."""
    parser = configparser.ConfigParser(interpolation=None, delimiters=("=",))
    parser.read(path, encoding="utf-8")
    return parser


def _to_bool(val):
    """Convert common string representations of truthy values to boolean."""
    return str(val).strip().lower() in ("1", "true", "yes", "on")


class Config:  # pylint: disable=too-few-public-methods,too-many-instance-attributes
    """Application configuration loaded from cfg.ini with default fallbacks."""

    DEFAULTS = {
        "lang_code": "de",
        "questions_per_round": "12",
        "shuffle": "true",
        "case_sensitive": "false",
        "lenient_umlauts": "true",
        "show_note": "true",
        "show_hint": "true",
        "special_chars": "äöüß",
        "window_size": "820x620",
        "font_size": "13",
        "content_dir": "content",
        "history_file": "history.json",
        "state_file": "state.json",
        "theme": "light",
        "colorblind": "false",
        "second_chance": "true",
        "retype_after_miss": "true",
        "mix_vocabulary": "false",
    }

    def __init__(self, path=None):
        """Initialize configuration from file or default settings."""
        parser = read_ini(path or BASE / "cfg.ini")
        general = dict(parser["general"]) if parser.has_section("general") else {}
        settings = {**self.DEFAULTS, **general}
        self.lang = settings["lang_code"].strip().lower()
        self.questions_per_round = int(settings["questions_per_round"])
        self.n = self.questions_per_round  # pylint: disable=invalid-name
        self.shuffle = _to_bool(settings["shuffle"])
        self.case_sensitive = _to_bool(settings["case_sensitive"])
        self.lenient = _to_bool(settings["lenient_umlauts"])
        self.show_note = _to_bool(settings["show_note"])
        self.show_hint = _to_bool(settings["show_hint"])
        self.special = settings["special_chars"].strip()
        self.size = settings["window_size"].strip()
        self.font = int(settings["font_size"])
        self.content_dir = settings["content_dir"].strip()
        self.history_file = settings["history_file"].strip()
        self.state_file = settings["state_file"].strip()
        self.theme = settings["theme"].strip().lower()
        self.colorblind = _to_bool(settings["colorblind"])
        self.second_chance = _to_bool(settings["second_chance"])
        self.retype = _to_bool(settings["retype_after_miss"])
        self.mix_vocab = _to_bool(settings["mix_vocabulary"])


class Quiz:  # pylint: disable=too-many-instance-attributes
    """Base quiz type. Subclass, set type_id/type_name, \
    override what you need, decorate with @register."""

    type_id = "base"
    type_name = "Base"
    instructions = ""
    default_fields = "prompt,answer,note"
    entry_width = 14  # width of the answer box(es); wide quizzes (full sentences) raise this
    say_early = False  # True = the speaker button gives nothing away, so it is there at once
    say_auto = True  # False = too long to be read without a tap
    hint_label = "English"  # in front of the line under the question (the `hint` column)
    prompt_big = True  # False = show the prompt in the normal font (long texts)
    web_only = False  # True = needs the website (for example a voice); the desktop skips it

    def __init__(self, path, cfg):
        """Load quiz definition from the given INI file."""
        parser = read_ini(path)
        self.cfg = cfg
        meta = dict(parser["quiz"]) if parser.has_section("quiz") else {}
        self.quiz_id = Path(path).stem
        self.id = self.quiz_id  # pylint: disable=invalid-name
        self.title = meta.get("title", self.quiz_id)
        self.description = meta.get("description", "")
        raw_fields = meta.get("fields", self.default_fields)
        self.fields = [field.strip() for field in raw_fields.split(",")]
        self.questions = [
            self.parse(val) for val in parser["questions"].values() if val.strip()
        ]
        # Optional quiz-level CEFR tag (level = A1/A2/B1 under [quiz]); a per-question
        # `level` column wins. The level becomes a KPI tag and shows in the menu.
        # Optional ``choices = der, die, das`` under [quiz]: one-blank questions are then
        # answered by tapping one of these (website), instead of typing.
        self.choice_list = [item.strip() for item in meta.get("choices", "").split(",")
                            if item.strip()]
        self.level = meta.get("level", "").strip()
        if self.level:
            for question in self.questions:
                question["tags"].setdefault("level", self.level)

    # --- parsing: "prompt | answer | tag1 | tag2 | ... | note" (columns set by `fields`) ---
    def parse(self, line):
        """Parse a single quiz question line using the configured field schema."""
        parts = [part.strip() for part in line.split("|")]
        parts += [""] * (len(self.fields) - len(parts))
        row = dict(zip(self.fields, parts))
        prompt = row.pop("prompt")
        answer = row.pop("answer")
        note = row.pop("note", "")
        hint = (
            row.pop("hint", "")
            or row.pop("en", "")
            or row.pop("english", "")
        )
        if not hint:
            match = re.search(r"\[(?:en|hint):\s*([^\]]+)\]|\((?:en|hint):\s*([^)]+)\)", prompt)
            if match:
                hint = (match.group(1) or match.group(2)).strip()
                extracted = f"{prompt[:match.start()].rstrip()} {prompt[match.end():].lstrip()}"
                prompt = extracted.strip()
        return {
            "prompt": prompt,
            "answer": answer,
            "hint": hint,
            "note": note,
            "tags": {key: val for key, val in row.items() if val},
        }

    # --- per-question hooks (mixed quizzes override these) ---
    def instructions_for(self, _question):
        """Instruction line shown above a question."""
        return self.instructions

    def entry_width_for(self, _question):
        """Width of the answer boxes for a question."""
        return self.entry_width

    def choices(self, question):
        """Answers offered as buttons, [(value, label), ...], or None to type the answer."""
        if self.choice_list and self.n_inputs(question) == 1:
            return [(item, item) for item in self.choice_list]
        return None

    def mixes_choices(self, _question):
        """True when the answer buttons should come in a new order in every round."""
        return False

    def tiles(self, _question, _shown):
        """Pieces the learner may tap to build the answer, in the order shown, or None."""
        return None

    def pairs(self, _question):
        """(words, [(letter, meaning), ...]) to match by tapping, or None."""
        return None

    def spoken(self, _question):
        """Text the website reads aloud for this question, or None."""
        return None

    def say(self, question):
        """What the speaker button reads once the question is answered ('' = no button)."""
        return aloud.filled(question["prompt"], question["answer"])

    def record(self, history, lang, items):
        """Store a finished round (mixed quizzes also credit their source quizzes)."""
        history.add(self, lang, items)

    # --- presenting / checking ---
    def n_inputs(self, question):
        """Return the number of input fields needed for the prompt."""
        return max(1, question["prompt"].count("___"))

    def display(self, question):
        """Format question prompt for display, numbering multiple blanks."""
        parts = question["prompt"].split("___")
        if len(parts) <= 2:
            return question["prompt"]
        return "".join(
            part + (f"({idx + 1})___" if idx < len(parts) - 1 else "")
            for idx, part in enumerate(parts)
        )

    def norm(self, text):
        """Normalize input text based on case-sensitivity and umlaut settings."""
        normalized = " ".join(text.split())
        if not self.cfg.case_sensitive:
            normalized = normalized.lower()
        if self.cfg.lenient:
            replacements = (
                ("ä", "ae"),
                ("ö", "oe"),
                ("ü", "ue"),
                ("ß", "ss"),
                ("Ä", "Ae"),
                ("Ö", "Oe"),
                ("Ü", "Ue"),
            )
            for char, replacement in replacements:
                normalized = normalized.replace(char, replacement)
        return normalized

    def check(self, question, given):
        """Check if given answers match expected answers."""
        expected_blanks = question["answer"].split(",")
        if len(given) != len(expected_blanks):
            return False
        for user_ans, exp_ans in zip(given, expected_blanks):
            valid_options = {self.norm(opt) for opt in exp_ans.split("/")}
            if self.norm(user_ans) not in valid_options:
                return False
        return True

    def answer_text(self, question):
        """Return the human-readable answer string for a question."""
        return question["answer"]

    def round_state(self):
        """Extra data needed to resume a round later (only quizzes that draw fresh questions)."""
        return None

    def restore_round(self, _state):
        """Rebuild what ``round_state`` saved; return False if that is no longer possible."""
        return True

    def pick(self, only=None, history=None):  # pylint: disable=unused-argument
        """Select question indices for a practice round (``history`` may steer the choice)."""
        indices = list(range(len(self.questions))) if only is None else list(only)
        if self.cfg.shuffle:
            random.shuffle(indices)
        limit = self.cfg.questions_per_round if only is None else None
        return indices[:limit] if limit is not None else indices

    # --- KPIs: override per quiz type if you want different metrics ---
    def kpis(self, items, history=None):  # pylint: disable=unused-argument
        """Aggregate performance KPIs grouped by question tags."""
        aggregated = {}
        for item in items:
            keys = ["Overall"] + [f"{tag}: {val}" for tag, val in item["tags"].items()]
            for key in keys:
                tally = aggregated.setdefault(key, [0, 0])
                tally[0] += int(item["ok"])
                tally[1] += 1
        return dict(sorted(aggregated.items(), key=lambda kv: (kv[0] != "Overall", kv[0])))


def save_settings(updates, path=None):
    """Write changed options into cfg.ini, keeping its comments and the keys' own spelling."""
    path = Path(path or BASE / "cfg.ini")
    text = path.read_text("utf-8") if path.exists() else "[general]\n"
    newline = "\r\n" if "\r\n" in text else "\n"
    lines = text.splitlines()
    for key, value in updates.items():
        pattern = re.compile(rf"^\s*{re.escape(key)}\s*=", re.IGNORECASE)
        for idx, line in enumerate(lines):
            if pattern.match(line):
                lines[idx] = f"{line.split('=', 1)[0].rstrip()} = {value}"
                break
        else:
            lines.append(f"{key} = {value}")
    path.write_text(newline.join(lines) + newline, encoding="utf-8")


class State:
    """Small JSON file for what the app remembers between runs (window, filters, ...)."""

    def __init__(self, path):
        """Load the remembered values; a missing or broken file simply means 'nothing yet'."""
        self.path = Path(path)
        try:
            self.data = json.loads(self.path.read_text("utf-8"))
        except (FileNotFoundError, json.JSONDecodeError, OSError):
            self.data = {}

    def get(self, key, default=None):
        """Return a remembered value."""
        return self.data.get(key, default)

    def set(self, key, value):
        """Remember a value and save at once (failures are ignored: it is only a convenience)."""
        self.update(**{key: value})

    def update(self, **values):
        """Remember several values with a single save."""
        self.data.update(values)
        try:
            self.path.write_text(json.dumps(self.data, ensure_ascii=False, indent=1), "utf-8")
        except OSError:
            pass


class History:
    """Track user quiz attempts, scores, and missed questions."""

    def __init__(self, path):
        """Load history records from JSON file."""
        self.path = Path(path)
        try:
            self.data = json.loads(self.path.read_text("utf-8"))
        except (FileNotFoundError, json.JSONDecodeError, OSError):
            self.data = []

    def add(self, quiz, lang, items, derived=False):
        """Record a completed quiz attempt (derived = a copy kept only for a mixed quiz)."""
        score = sum(int(item["ok"]) for item in items)
        run = {
            "quiz": quiz.id,
            "lang": lang,
            "ts": datetime.now().isoformat(timespec="seconds"),
            "score": score,
            "total": len(items),
            "items": items,
        }
        if derived:
            run["derived"] = True  # its answers are also stored under their source quizzes
        self.data.append(run)
        self.save()

    def clear(self):
        """Clear all recorded quiz history."""
        self.data = []
        self.save()

    def save(self):
        """Write the history file."""
        self.path.write_text(
            json.dumps(self.data, ensure_ascii=False, indent=1),
            encoding="utf-8",
        )

    def runs(self, quiz_id, lang):
        """Return all recorded attempts for a quiz ID and language."""
        return [
            entry
            for entry in self.data
            if entry["quiz"] == quiz_id and entry["lang"] == lang
        ]

    def rounds(self, quiz_id, lang):
        """The rounds played on this quiz itself, without the few questions a mix asked."""
        return [run for run in self.runs(quiz_id, lang)
                if not all(item.get("mix") for item in run["items"])]

    def progress(self, lang, quizzes):
        """{quiz id: {"total", "seen", "right"}}: questions, how many were answered at all, and
        how many were right the last time. Words count in every vocabulary deck that has them."""
        decks = {quiz.id for quiz in quizzes if quiz.type_id == "vocab"}
        last = {}
        for run, item in self._answers(lang):
            last["vocab" if run["quiz"] in decks else run["quiz"], item["q"]] = bool(item["ok"])
        found = {}
        for quiz in quizzes:
            if quiz.type_id == "mix":
                continue
            key = "vocab" if quiz.id in decks else quiz.id
            results = [last[key, question["prompt"]] for question in quiz.questions
                       if (key, question["prompt"]) in last]
            found[quiz.id] = {"total": len(quiz.questions), "seen": len(results),
                              "right": sum(results)}
        return found

    def tag_stats(self, lang, min_answers=3, recent=20):
        """Accuracy per tag (like 'case: Dativ') over all attempts, weakest first.

        Each row has tag, total, ok, pct (all answers) and recent_pct (last `recent`).
        Copies kept for mixed quizzes are skipped, so no answer is counted twice.
        """
        flags = {}
        for run in self.data:
            if run["lang"] != lang or run.get("derived"):
                continue
            for item in run["items"]:
                for key, value in item["tags"].items():
                    flags.setdefault(f"{key}: {value}", []).append(bool(item["ok"]))
        rows = []
        for tag, seen in flags.items():
            if len(seen) < min_answers:
                continue
            last = seen[-recent:]
            rows.append(
                {
                    "tag": tag,
                    "total": len(seen),
                    "ok": sum(seen),
                    "pct": 100 * sum(seen) / len(seen),
                    "recent_pct": 100 * sum(last) / len(last),
                }
            )
        return sorted(rows, key=lambda row: (row["pct"], -row["total"], row["tag"]))

    def _answers(self, lang, quiz_id=None):
        """Yield (run, item) for real attempts; copies kept for mixed quizzes are skipped."""
        for run in self.data:
            if run["lang"] != lang or run.get("derived"):
                continue
            if quiz_id is not None and run["quiz"] != quiz_id:
                continue
            for item in run["items"]:
                yield run, item

    def srs(self, lang):
        """Leitner box and due date of every answered question: {(quiz id, prompt): {...}}.

        A right answer moves the question up one box (due later), a wrong one sends it
        back to box 1 (due again at once). Boxes: 1 now, 2 one day, 3 three days,
        4 a week, 5 two weeks. A right answer with a hint is due the next day.
        """
        state = {}
        for run, item in self._answers(lang):
            entry = state.setdefault((run["quiz"], item["q"]), {"box": 1})
            entry["box"] = next_box(entry["box"], item)
            entry["last_ok"] = bool(item["ok"])
            entry["due"] = datetime.fromisoformat(run["ts"]).date() + timedelta(
                days=days_to_wait(entry["box"], item)
            )
        return state

    def due(self, lang, today=None):
        """Questions that are due for review today (or overdue): {(quiz id, prompt): entry}."""
        today = today or date.today()
        return {key: entry for key, entry in self.srs(lang).items() if entry["due"] <= today}

    def mistakes(self, lang, quiz_id=None, limit=15):
        """The most repeated wrong answers as (typed, expected) pairs, commonest first."""
        counts = {}
        for _run, item in self._answers(lang, quiz_id):
            if item["ok"]:
                continue
            given = " ".join(item.get("given", "").split()).lower() or "(nothing)"
            pair = (given, item.get("a", ""))
            entry = counts.setdefault(pair, {"count": 0, "example": item["q"]})
            entry["count"] += 1
        rows = [
            {"given": given, "answer": answer, "count": found["count"], "example": found["example"]}
            for (given, answer), found in counts.items()
        ]
        rows.sort(key=lambda row: (-row["count"], row["given"]))
        return rows[:limit]

    def daily_accuracy(self, lang, days=30):
        """[(date, percent right, answers)] for each day with answers in the last ``days`` days."""
        first = date.today() - timedelta(days=days - 1)
        per_day = {}
        for run, item in self._answers(lang):
            day = datetime.fromisoformat(run["ts"]).date()
            if day >= first:
                tally = per_day.setdefault(day, [0, 0])
                tally[0] += int(item["ok"])
                tally[1] += 1
        return [(day, 100 * ok / total, total) for day, (ok, total) in sorted(per_day.items())]

    def coverage(self, lang, quizzes):
        """Per level: how many questions exist, were seen, and were right last time."""
        state = self.srs(lang)
        out = {}
        for quiz in quizzes:
            if quiz.type_id == "mix" or getattr(quiz, "cumulative", False) or not quiz.level:
                continue
            row = out.setdefault(quiz.level, {"total": 0, "seen": 0, "right": 0})
            for question in quiz.questions:
                row["total"] += 1
                entry = state.get((quiz.id, question["prompt"]))
                if entry:
                    row["seen"] += 1
                    row["right"] += int(entry["last_ok"])
        return out

    def weak(self, quiz_id, lang):
        """Prompts whose most recent result was wrong."""
        last_result = {}
        for run in self.runs(quiz_id, lang):
            for item in run["items"]:
                last_result[item["q"]] = item["ok"]
        return {prompt for prompt, is_ok in last_result.items() if not is_ok}


def read_renames(cfg):
    """{old file name: new file name} from content/<lang>/renames.json (without ``.ini``)."""
    folder = BASE / cfg.content_dir / cfg.lang
    try:
        return json.loads((folder / "renames.json").read_text("utf-8"))
    except (OSError, ValueError):
        return {}


def apply_renames(cfg):
    """Carry results over when quiz files were renumbered (content/<lang>/renames.json).

    The file maps old file names (without ``.ini``) to new ones. History and the remembered
    quiz are rewritten once; an old file that sits next to its renamed copy (for example after
    unzipping an update over an old install) is moved to ``_replaced/`` so it is not listed twice.
    """
    folder = BASE / cfg.content_dir / cfg.lang
    renames = read_renames(cfg)
    for old, new in renames.items():
        old_file = folder / f"{old}.ini"
        if old_file.exists() and (folder / f"{new}.ini").exists():
            (folder / "_replaced").mkdir(exist_ok=True)
            old_file.replace(folder / "_replaced" / old_file.name)
    history = History(BASE / cfg.history_file)
    changed = False
    for run in history.data:
        if run.get("lang") == cfg.lang and run.get("quiz") in renames:
            run["quiz"] = renames[run["quiz"]]
            changed = True
    if changed:
        history.save()
    state = State(BASE / cfg.state_file)
    if state.get("last_quiz") in renames:
        state.set("last_quiz", renames[state.get("last_quiz")])


def load_plugins():
    """Load every quiz type: each .py file in the plugins folder registers its own types."""
    plugin_dir = BASE / "plugins"
    if not plugin_dir.is_dir():
        return
    # Plugins written before the move into packages say "from core import Quiz, register"
    sys.modules.setdefault("core", sys.modules[__name__])

    for plugin_file in sorted(plugin_dir.glob("*.py")):
        spec = importlib.util.spec_from_file_location(
            f"plugin_{plugin_file.stem}", plugin_file
        )
        if spec and spec.loader:
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)


_SHARED = {}  # content folder -> (signature, cfg, discover() result)


def shared_quizzes(cfg):
    """``discover(cfg)``, remembered while the content files stay unchanged.

    For read-only use (mixed practice draws its questions from these): parsing every content
    file again for each answer was the slowest part of a mixed round. The signature is the
    names and change times of the files, so an edited or added file is picked up.
    """
    folder = BASE / cfg.content_dir / cfg.lang
    signature = tuple((path.name, path.stat().st_mtime_ns) for path in sorted(folder.glob("*.ini")))
    cached = _SHARED.get(folder)
    if cached is None or cached[0] != signature or cached[1] is not cfg:
        cached = (signature, cfg, discover(cfg))
        _SHARED[folder] = cached
    return cached[2]


def discover(cfg):
    """Discover and instantiate all quiz files available for the configured language.

    A file that renames.json replaces is skipped when its new file is there: unzipping an update
    over an older copy leaves the old file behind.
    """
    found, errors = [], []
    target_dir = BASE / cfg.content_dir / cfg.lang
    renames = read_renames(cfg)
    for ini_file in sorted(target_dir.glob("*.ini")):
        if (target_dir / f"{renames.get(ini_file.stem, '')}.ini").exists():
            continue
        try:
            parser = read_ini(ini_file)
            if not parser.has_section("questions"):
                continue
            quiz_type = parser.get("quiz", "type", fallback="fill_blank")
            found.append(REGISTRY[quiz_type](ini_file, cfg))
        except Exception as exc:  # pylint: disable=broad-exception-caught
            errors.append(f"{ini_file.name}: {exc!r}")
    return found, errors
