# Case Trainer

A lightweight, desktop-based language trainer built with Python and Tkinter, designed to practice grammatical cases, articles, and sentence completions
(such as German demonstratives, prepositions, and noun endings).

---

## Features

- **Configurable Practice Rounds:** Select question limits, shuffle questions, and toggle case-sensitivity or lenient spelling (e.g., accepting `ae` for `ä`).
- **Targeted Weak-Spot Review:** Quickly drill questions that were missed in recent rounds.
- **Detailed KPIs:** Track performance grouped by grammatical dimensions (case, gender, tense).
- **English Hints & Guidance:** Display English guidance to clarify ambiguous pronouns, determiners (*"this"*, *"my"*, *"our"*), and syntactic roles.
- **Interactive Case Reference Table:** Modeless grammar overview covering articles, personal pronouns, possessive pronouns, and governing prepositions that can stay open side-by-side during quizzes.
- **Accented / Special Character Bar:** Clickable on-screen buttons for characters not easily accessible on standard keyboards.
- **Menu Bar Navigation & Safe Exit:** Top menu bar with File operations (reload quizzes, clear history), Review options (weak spots, stats), and an in-round Back button with confirmation.
- **Plugin Architecture:** Extend with custom quiz formats and evaluation logic by dropping `.py` files into `plugins/`.
- **Portable Packaging:** Includes a batch script to package into a standalone Windows executable.

---

## Project Structure

```text
case_trainer/
├── app.py             # Tkinter GUI application
├── core.py            # Core engine, config parsing, plugin loader, history tracking
├── cfg.ini            # User configuration (language, round size, window settings)
├── build_exe.bat      # Windows batch file to bundle using PyInstaller
├── content/           # Quiz content organized by language code
│   └── de/            # German quiz files and cases.ini reference table
├── quizzes/           # Built-in quiz types (fill_blank, case_id)
├── plugins/           # Drop-in custom Quiz subclasses
└── history.json       # User attempt history and scores (created at runtime)
```

---

## Getting Started

### Prerequisites

- Python 3.9 or higher
- Tkinter (included with standard Windows Python installers)

### Running from Source

1. Clone the repository and navigate into the folder:
   ```bash
   git clone <repo-url>
   cd case_trainer
   ```
2. Start the application:
   ```bash
   python app.py
   ```

---

## Configuration (`cfg.ini`)

Adjust settings without modifying source code:

| Setting | Description | Default |
|---|---|---|
| `Lang_Code` | Language subfolder in `content/` to load | `de` |
| `Questions_Per_Round` | Number of questions per quiz session | `12` |
| `Shuffle` | Randomize question order each round | `true` |
| `Case_Sensitive` | Distinguish lowercase and uppercase answers | `false` |
| `Lenient_Umlauts` | Accept replacements like `ae` for `ä` | `true` |
| `Show_Note` | Display explanation note after submitting answer | `true` |
| `Show_Hint` | Display English translation/hint if available | `true` |
| `Special_Chars` | Quick-insert buttons under input field | `äöüß` |
| `Window_Size` | Default Tkinter window dimensions | `820x620` |
| `Font_Size` | Base font size for GUI labels and inputs | `13` |
| `Content_Dir` | Base folder containing language quiz directories | `content` |
| `History_File` | Path to JSON file tracking attempt history | `history.json` |

---

## Adding Quizzes

Add a new `.ini` file under `content/<Lang_Code>/`:

```ini
[quiz]
title = Accusative Prepositions
type = fill_blank
description = Fill in the correct pronoun or article
fields = prompt,answer,hint,case,gender,note

[questions]
1 = Wir gehen durch ___ Park. | den | the | Akkusativ | masculine | durch + Akkusativ
2 = Das Geschenk ist für ___ Schwester. | meine | my | Akkusativ | feminine | für + Akkusativ
```

Hints can also be placed inline in question prompts using `[en: ...]` or `(hint: ...)` without altering the `fields` schema:
```ini
1 = Das Geschenk ist für ___ Schwester. [en: my] | meine | Akkusativ | feminine | für + Akkusativ
```

---

## Custom Quiz Plugins (`plugins/`)

Case Trainer supports runtime extensibility through drop-in Python plugins. Any `.py` file placed inside the `plugins/` directory is automatically discovered and loaded when the application launches—even when running from the compiled standalone `.exe`, without needing to recompile or modify source code.

### How It Works

1. **Subclass `core.Quiz`**: Create a class inheriting from `Quiz`.
2. **Register with `@register`**: Decorate your class with `@register` imported from `core`.
3. **Set `type_id`**: Specify a unique identifier that matches the `type = <type_id>` line in your quiz `.ini` file.
4. **Override Hook Methods**: Customize parsing, validation, prompt rendering, or KPI categorization.

### Overridable Attributes & Hook Methods

| Attribute / Hook | Purpose | Default Behavior |
|---|---|---|
| `type_id` | Key matching `type = ...` in `.ini` files | `"base"` |
| `type_name` | Category header displayed in the menu tree | `"Base"` |
| `instructions` | Instructions shown above the question prompt | `""` |
| `default_fields` | Column names when `fields` is omitted from `.ini` | `"prompt,answer,note"` |
| `n_inputs(question)` | Number of entry fields Tkinter renders | Counts `___` in prompt (min. 1) |
| `display(question)` | Formats prompt text for presentation | Numbers blanks: `(1)___`, `(2)___` |
| `norm(text)` | Normalizes user input and expected answers | Handles whitespace, case, and lenient umlauts |
| `check(question, given)` | Validates user input against expected answer(s) | Splits `/` alternatives, calls `norm` |
| `answer_text(question)` | Text displayed when an answer is wrong | Returns `question["answer"]` |
| `kpis(items)` | Aggregates round statistics by category/tag | Calculates overall & tag-based accuracy |

### Step-by-Step Example: Preposition Case Quiz

To support quizzes testing preposition cases (such as `content/de/04_prepositions.ini` with `type = prep_case`):

1. Create `plugins/prepositions.py`:
   ```python
   """Custom quiz plugin testing grammatical cases governed by prepositions."""
   from core import Quiz, register

   CASE_ALIASES = {
       "akk": "Akkusativ", "akkusativ": "Akkusativ", "a": "Akkusativ",
       "dat": "Dativ", "dativ": "Dativ", "d": "Dativ",
       "gen": "Genitiv", "genitiv": "Genitiv", "g": "Genitiv",
       "wechsel": "Wechselpräposition", "w": "Wechselpräposition",
       "nom": "Nominativ", "nominativ": "Nominativ", "n": "Nominativ",
   }


   @register
   class PrepositionQuiz(Quiz):
       """Quiz testing the case governed by a preposition."""

       type_id = "prep_case"
       type_name = "Preposition -> Case"
       instructions = "Which case does this preposition take? (akk / dat / gen / wechsel)"
       default_fields = "prompt,answer,hint,note"

       def n_inputs(self, _question):
           # Always require exactly 1 entry field, even without '___' in prompt
           return 1

       def check(self, question, given):
           # Map abbreviations to canonical names before validating
           expected_cases = [
               CASE_ALIASES.get(opt.strip().lower(), opt.strip())
               for opt in question["answer"].split("/")
           ]
           user_case = CASE_ALIASES.get(given[0].strip().lower(), given[0].strip())
           return user_case in expected_cases
   ```

2. Reference the plugin type in `content/de/04_prepositions.ini`:
   ```ini
   [quiz]
   title = Preposition Cases
   type = prep_case
   ```

When launching the application, `core.load_plugins()` imports `plugins/prepositions.py`, and the quiz will automatically appear in the tree under `"Preposition -> Case"`.

---

## Building Standalone Executable

Run the build script on Windows:

```cmd
build_exe.bat
```

This compiles `app.py` using PyInstaller into `dist\CaseTrainer.exe` alongside the required `content\`, `plugins\`, and `cfg.ini` files.

---

## About

Author:           Jason Senecal
Last Update:      10.12.26
Version:          1.0
