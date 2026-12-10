"""Core logic (no GUI): config, quiz base class, plugin registry, history."""
import configparser
from datetime import datetime
import importlib.util
import json
from pathlib import Path
import random
import re
import sys

# Next to the .exe when packaged, next to this file otherwise
BASE = (
    Path(sys.executable).parent
    if getattr(sys, "frozen", False)
    else Path(__file__).resolve().parent
)
REGISTRY = {}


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


class Quiz:
    """Base quiz type. Subclass, set type_id/type_name, \
    override what you need, decorate with @register."""

    type_id = "base"
    type_name = "Base"
    instructions = ""
    default_fields = "prompt,answer,note"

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

    def pick(self, only=None):
        """Select question indices for a practice round."""
        indices = list(range(len(self.questions))) if only is None else list(only)
        if self.cfg.shuffle:
            random.shuffle(indices)
        limit = self.cfg.questions_per_round if only is None else None
        return indices[:limit] if limit is not None else indices

    # --- KPIs: override per quiz type if you want different metrics ---
    def kpis(self, items):
        """Aggregate performance KPIs grouped by question tags."""
        aggregated = {}
        for item in items:
            keys = ["Overall"] + [f"{tag}: {val}" for tag, val in item["tags"].items()]
            for key in keys:
                tally = aggregated.setdefault(key, [0, 0])
                tally[0] += int(item["ok"])
                tally[1] += 1
        return dict(sorted(aggregated.items(), key=lambda kv: (kv[0] != "Overall", kv[0])))


class History:
    """Track user quiz attempts, scores, and missed questions."""

    def __init__(self, path):
        """Load history records from JSON file."""
        self.path = Path(path)
        try:
            self.data = json.loads(self.path.read_text("utf-8"))
        except (FileNotFoundError, json.JSONDecodeError, OSError):
            self.data = []

    def add(self, quiz, lang, items):
        """Record a completed quiz attempt."""
        score = sum(int(item["ok"]) for item in items)
        self.data.append(
            {
                "quiz": quiz.id,
                "lang": lang,
                "ts": datetime.now().isoformat(timespec="seconds"),
                "score": score,
                "total": len(items),
                "items": items,
            }
        )
        self.path.write_text(
            json.dumps(self.data, ensure_ascii=False, indent=1),
            encoding="utf-8",
        )

    def clear(self):
        """Clear all recorded quiz history."""
        self.data = []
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

    def weak(self, quiz_id, lang):
        """Prompts whose most recent result was wrong."""
        last_result = {}
        for run in self.runs(quiz_id, lang):
            for item in run["items"]:
                last_result[item["q"]] = item["ok"]
        return {prompt for prompt, is_ok in last_result.items() if not is_ok}


def load_plugins():
    """Load built-in and external quiz plugins from the plugins directory."""
    try:
        import quizzes  # pylint: disable=import-outside-toplevel,unused-import # noqa: F401
    except ImportError:
        pass

    plugin_dir = BASE / "plugins"
    if not plugin_dir.is_dir():
        return

    for plugin_file in sorted(plugin_dir.glob("*.py")):
        spec = importlib.util.spec_from_file_location(
            f"plugin_{plugin_file.stem}", plugin_file
        )
        if spec and spec.loader:
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)


def discover(cfg):
    """Discover and instantiate all quiz files available for the configured language."""
    found, errors = [], []
    target_dir = BASE / cfg.content_dir / cfg.lang
    for ini_file in sorted(target_dir.glob("*.ini")):
        try:
            parser = read_ini(ini_file)
            if not parser.has_section("questions"):
                continue
            quiz_type = parser.get("quiz", "type", fallback="fill_blank")
            found.append(REGISTRY[quiz_type](ini_file, cfg))
        except Exception as exc:  # pylint: disable=broad-exception-caught
            errors.append(f"{ini_file.name}: {exc!r}")
    return found, errors
