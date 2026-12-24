# Case Trainer

A lightweight, desktop-based language trainer built with Python and Tkinter, designed to practice grammatical cases, articles, and sentence completions
(such as German demonstratives, prepositions, and noun endings).

---

## Features

- **Configurable Practice Rounds:** Select question limits, shuffle questions, and toggle case-sensitivity or lenient spelling (e.g., accepting `ae` for `ä`).
- **Targeted Weak-Spot Review:** Quickly drill questions that were missed in recent rounds.
- **Detailed KPIs:** Track performance grouped by grammatical dimensions (case, gender, tense).
- **English line:** Every question shows its meaning in English, to clarify ambiguous pronouns, determiners (*"this"*, *"my"*, *"our"*), and syntactic roles.
- **Hints in two steps:** The *Hint* button first points to the rule, a second press gives a stronger hint (case and gender, the first letters, or fewer choices), never the answer. Solved with a hint counts as correct, but the question comes back the next day.
- **Answers that explain:** A wrong answer is compared with the right one (*"den is the Akkusativ. This sentence needs the Dativ."*). A typo, a missing umlaut or a wrong article of the right word says *Almost!*.
- **Interactive Case Reference Table:** Modeless grammar overview covering articles, personal pronouns, possessive pronouns, and governing prepositions that can stay open side-by-side during quizzes.
- **Accented / Special Character Bar:** Clickable on-screen buttons for characters not easily accessible on standard keyboards.
- **Menu Bar Navigation & Safe Exit:** Top menu bar with File operations (reload quizzes, clear history), Review options (weak spots, stats), and an in-round Back button with confirmation.
- **Spaced repetition for every quiz:** each answered question has a Leitner box (1-5). Wrong answers come back at once, right ones after 1, 3, 7 and 14 days. The menu shows how many are due today, and *Due for review* plays only those.
- **Learning loop on the question screen:** *I don't know* (counts as wrong, no guessing), retype the correct answer after a miss, a scored-free *second chance* for missed questions at the end of the round, and *See in reference* to jump to the matching row of the case reference.
- **Find and organise quizzes:** grouped by level (A1/A2/B1/B2) with progress per level, search box, level check boxes, sortable columns, right-click menu (take, weak spots, stats), and the app remembers your choices between runs.
- **Hear it (website):** a speaker button reads the whole German sentence once a question is answered, also in the results, the reference and the guide. Settings has a switch to hear every answer without a tap.
- **Notifications (website):** admins can write news or an important message for all users, with a time limit. It shows at the top of the page until it is closed; the bell keeps the list, with *mark as read*, *mark as unread* and *delete*.
- **Welcome message (website):** new users get a short tour of the pages once: as an e-mail when their address is confirmed, else as a page before the first quiz. It stays under Settings, *How the app works*. The text is in `web/welcome.ini`.
- **Where you stand (website):** every tile shows its status: *new*, *in progress* with a bar, or *✓ Completed* (every question seen and at least 80% right the last time; `DONE_PERCENT` in `casetrainer/engine.py`). In each section the quizzes to work on come first, the weakest on top, then the new ones in course order, then the completed ones. Open and closed sections are remembered with the account.
- **Insight:** common-mistakes lists (what you typed instead of what was right), trend charts per quiz and over the last 30 days, and the readiness heat-map.
- **Settings and dark mode:** File > Settings edits `cfg.ini`; View > Dark mode switches the look.
- **Plugin Architecture:** Extend with custom quiz formats and evaluation logic by dropping `.py` files into `plugins/`.
- **Portable Packaging:** Includes a batch script to package into a standalone Windows executable.

---

## Project Structure

```text
case_trainer/
├── app.py             # Starts the desktop app (python app.py); the .exe is built from it
├── cfg.ini            # User configuration (language, round size, window settings)
├── casetrainer/       # Shared logic, no window code (used by the desktop app and the website)
│   ├── core.py        #   Config, quiz base class, plugin loader, history, spaced repetition
│   ├── engine.py      #   One quiz round: questions, grading, retype, second chance
│   ├── refdata.py     #   Reference tables and grammar-guide parser
│   └── palettes.py    #   Light / dark colour palettes and case colours
├── desktop/           # The Tkinter app
│   ├── app.py         #   Main window: menu, question screen
│   ├── reference.py   #   Case reference window (tabs, colour coding, examples)
│   ├── guide.py       #   The "Grammar guide" tab (topic list, formatted text)
│   ├── results.py     #   Round summary, stats, mistakes, trends, readiness
│   ├── settings.py    #   Settings dialog (writes cfg.ini)
│   ├── theme.py       #   Applies the palettes to the widgets
│   └── charts.py      #   Small line chart on a Tk canvas
├── web/               # The website: start page, quizzes, accounts, e-mail, D1 backend (docs/WEB.md)
├── content/           # Quiz content organized by language code
│   └── de/            #   German quiz files, cases.ini reference table, guide.txt grammar guide
├── plugins/           # Every quiz type (fill_blank, case_id, ...) plus your own drop-ins
├── tools/             # check_vocab_dwds.py (optional vocabulary check)
├── worker/            # Cloudflare Worker that runs the website container (index.js)
├── tests/             # pytest suite (python -m pytest tests)
├── packaging/         # build_exe.bat (Windows .exe with PyInstaller)
├── scripts/           # run_desktop.bat, run_web.bat, run_tests.bat (Windows shortcuts)
├── docs/              # WEB.md (website: setup, e-mail, two-factor, Cloudflare, D1)
├── Dockerfile         # Image for the website
├── wrangler.jsonc     # Cloudflare deployment settings (with package.json; see docs/WEB.md)
├── history.json       # User attempt history and scores (created at runtime)
└── state.json         # Remembered window size, hidden levels, last quiz (created at runtime)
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
| `Show_Note` | Show the explanations after an answer | `true` |
| `Show_Hint` | Show the English line under a question (the *Hint* button is always there) | `true` |
| `Special_Chars` | Quick-insert buttons under input field | `äöüß` |
| `Window_Size` | Default Tkinter window dimensions | `820x620` |
| `Font_Size` | Base font size for GUI labels and inputs | `13` |
| `Content_Dir` | Base folder containing language quiz directories | `content` |
| `History_File` | Path to JSON file tracking attempt history | `history.json` |
| `State_File` | Path to the file that remembers window size, hidden levels, last quiz | `state.json` |
| `Theme` | `light` (system look) or `dark` | `light` |
| `Retype_After_Miss` | After a wrong answer, type the correct one before moving on | `true` |
| `Second_Chance` | Replay missed questions once at the end of a round (not scored) | `true` |

Most of these can be changed from **File > Settings** without editing the file.

---

## Adding Quizzes (Desktop App only)

For the Desktop executable, one can add a new `.ini` file under `content/<Lang_Code>/`:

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

The English line can also be placed inline in question prompts using `[en: ...]` or `(hint: ...)` without altering the `fields` schema:
```ini
1 = Das Geschenk ist für ___ Schwester. [en: my] | meine | Akkusativ | feminine | für + Akkusativ
```

---

## Hints and Explanations

- **First hint:** texts in `content/<Lang_Code>/hints.ini`, one section per quiz file. `tag` names a column of the quiz, and every line below is the text for one value of that column (`*` = all others). A new quiz without a section still gets the second hint, and with a `case` column also the general texts under `[case]`.
- **Second hint:** worked out from the answer by `casetrainer/hints.py`.
- **Explanations:** `casetrainer/coach.py` has the rules, `casetrainer/coach_b2.py` the ones for the B2 quizzes, `casetrainer/german.py` the tables behind them (articles, endings, pronouns, verb forms). When no rule is certain, only the note of the question is shown. Other languages get the messages about spelling, order and missing words.
- `tests/test_help.py` checks that every question has hints, that no hint contains the answer, and that every text in `hints.ini` is used.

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
| `entry_width` | Width (characters) of the answer box; raise it for full-sentence answers | `14` |
| `prompt_big` | `False` shows the prompt in the normal font (long texts) | `True` |
| `instructions_for(question)`, `entry_width_for(question)` | Per-question versions of the two settings above (mixed quizzes delegate them) | Return the class attributes |
| `record(history, lang, items)` | Saves a finished round | `history.add(...)` |
| `n_inputs(question)` | Number of entry fields Tkinter renders | Counts `___` in prompt (min. 1) |
| `display(question)` | Formats prompt text for presentation | Numbers blanks: `(1)___`, `(2)___` |
| `norm(text)` | Normalizes user input and expected answers | Handles whitespace, case, and lenient umlauts |
| `check(question, given)` | Validates user input against expected answer(s) | Splits `/` alternatives, calls `norm` |
| `answer_text(question)` | Text displayed when an answer is wrong | Returns `question["answer"]` |
| `kpis(items)` | Aggregates round statistics by category/tag | Calculates overall & tag-based accuracy |

### Step-by-Step Example: Preposition Case Quiz

To support quizzes testing preposition cases (such as `content/de/215_prepositions.ini` with `type = prep_case`):

1. Create `plugins/prepositions.py`:
   ```python
   """Custom quiz plugin testing grammatical cases governed by prepositions."""
   from casetrainer.core import Quiz, register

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

2. Reference the plugin type in `content/de/215_prepositions.ini`:
   ```ini
   [quiz]
   title = Preposition Cases
   type = prep_case
   ```

When launching the application, `casetrainer.core.load_plugins()` imports `plugins/prepositions.py`, and the quiz will automatically appear in the tree under `"Preposition -> Case"`.

---

## Included Quizzes (content/de)

The file name starts with a number, and the number decides the order inside each menu group. Numbers are spaced in steps of 5 so you can add a quiz between two others without renaming anything (`112_a1_articles.ini` goes between `110` and `115`). Quizzes are grouped in the menu by their `level =` line, not by the number, so the number only needs to sort sensibly.

| Numbers | What | In use |
|---|---|---|
| `100`-`199` | A1 grammar | `100`-`150`: present tense, articles in Nominativ and Akkusativ, modal verbs, question words, negation and imperative, word order basics, numbers/dates/time, noun gender, plurals, pronouns, possessives, gap texts, listening, reading |
| `200`-`299` | A2 grammar | `200`-`275`: articles in all cases, dieser/jeder/welcher, possessives in all cases, adjective endings after der and ein, identify the case, prepositions, contractions (am, im, zum, ins ...), separable verbs, reflexive pronouns, comparatives, haben/sein, Partizip II, verb government, two-way prepositions, Präteritum, subordinate clauses, Futur, gap texts, listening, reading |
| `300`-`399` | B1 grammar | `300`-`390`: adjective endings without an article, strong verbs (three forms), longer word order, genitive, relative pronouns, verb prepositions, da-/wo- compounds, Konjunktiv II, passive, combining sentences, cloze texts, wenn/als/wann, two-part connectors, time prepositions (listed under A2), zu + infinitive, lassen/brauchen, n-declension, indirect questions, Plusquamperfekt, listening, reading |
| `400`-`499` | B2 grammar | `400`-`480`: passive and its alternatives, Konjunktiv I, Konjunktiv II of the past, participles before the noun, connectors, formal prepositions, adjectives and nouns with prepositions, noun-verb phrases, modal verbs for guessing, prefixes of both kinds, noun style, relative clauses, word order, cloze texts, listening, reading |
| `500`-`599` | A1 vocabulary | `500`-`540`: basics, twelve starter decks, matching pairs |
| `600`-`699` | A2 vocabulary | `600`-`640`: daily life, food, shopping, hobbies, travel, weather, verbs, small words, matching pairs |
| `700`-`799` | B1 vocabulary | `700`-`720`: work, society and media, feelings, connectors, verbs |
| `800`-`899` | B2 vocabulary | `800`-`840`: business and work, politics and society, science and technology, health, opinions and character, connectors and phrases, verbs, matching pairs |
| `900`-`949` | Cumulative "complete" vocabulary decks | `900` A1, `910` A2, `920` B1, `930` B2 |
| `950`-`998` | Mixed practice | `950` daily mix (vocabulary is a setting), `960` B1 grammar mix, `965` B2 grammar mix |
| `999` | Due for review (spaced repetition mix) | `999` |

A "complete" deck includes other decks by file name (`include = ...`), so if you rename a deck, update the `include` lines too. Results are stored under the file name. If you do rename a quiz, add `"old_name": "new_name"` to `content/<lang>/renames.json` and the history is carried over the next time the app starts. That is how the move from the old two-digit numbers was done, and an old file left next to its renamed copy is ignored (the desktop app moves it to `content/<lang>/_replaced/`).


The sentences and word lists were written and proof-read by an AI model, not a native-speaker teacher. A review pass checked every article, ending and verb form against the standard paradigms, but for anything you rely on (an exam, a document) confirm doubtful items in a dictionary such as Duden or DWDS, or with a teacher. If you spot a mistake, fix the line in the `.ini` file; no rebuild is needed.

---

## Included B1 Plugins

| Plugin file | `type =` | What you do | KPI tags |
|---|---|---|---|
| `fill_blank.py` | `fill_blank` | The standard type: type the missing word(s) in a sentence (`___`), several blanks separated by commas | case, gender, tense, level |
| `case_id.py` | `case_id` | Name the case (Nominativ / Akkusativ / Dativ / Genitiv) of the marked phrase | case, level |
| `adjective_endings.py` | `adj_ending` | Type the missing ending (`alt___` -> `e`); typing the whole adjective also works | declension, case, gender, ending |
| `verb_forms.py` | `verb_forms` | Conjugate `gehen - er - Perfekt` -> `ist gegangen`; a leading pronoun is ignored | tense, kind |
| `word_order.py` | `word_order` | Pieces are shown scrambled; type the sentence in the right order | structure |
| `vocabulary.py` | `vocab` | English prompt, type the German word with its article. Leitner boxes (1-5) decide what comes back: due reviews first, then new words | theme, gender, level, words well known |
| `sentence_combine.py` | `combine` | Join two sentences with the connector in brackets; punctuation ignored, several orders via `~~` | connector, level |
| `verb_case.py` | `verb_case` | Type the case a verb takes (akk / dat / nom) | case, level |
| `cloze.py` | `cloze` | One paragraph with 5-6 numbered blanks; at most 3 paragraphs per round; never used in mixes | topic, level |
| `daily_mix.py` | `mix` | Mixed round built from all quizzes: your weak spots first, then practised and untried quizzes (`size`, `max_per_quiz`, `exclude_types` options) | source quiz tags |

Quiz files can carry a CEFR tag with `level = A1` under `[quiz]` (or a `level` column per question). It decides where the quiz sits in the menu and becomes a KPI row, so every quiz reports accuracy by level. Vocabulary lines are `english | german | plural | theme | level | note | also correct` (other words that count as right, split by `/`); write nouns with their article and use `-` for "no plural", `~` for "hardly ever plural" and `pl` for a word entered in the plural (see "Checking Vocabulary Against DWDS"). Box state is rebuilt from `history.json`, so clearing history resets it.

### Vocabulary decks (small to large)

Words are grouped into small themed decks. Progress is shared by all vocabulary decks (cards are matched by their English prompt), so a word learned in a starter deck also counts in the bigger ones.

| Tier | Decks | Words |
|---|---|---|
| Starter (A1) | people and family, the body, rooms and furniture, greetings, colors, describing things, time, first verbs, question words and small words, clothes, animals and nature, classroom and office | 12-35 each |
| A1 / A2 | everyday basics (`500`), work/health/daily life (`600`), food, shopping, hobbies, travel, weather, more verbs, small words (`605`-`635`) | 21-67 each |
| B1 | work, society and media, feelings, connectors and adverbs, verbs (`700`-`720`) | 31-47 each |
| B2 | business and work, politics and society, science and technology, health, opinions and character, connectors and phrases, verbs (`800`-`830`) | 39-46 each |
| Complete | `900` A1 complete, `910` A2 complete (A1 + A2), `920` B1 complete (A1 to B1), `930` B2 complete (everything) | 300 / 544 / 746 / 1,049 |

A "complete" deck has no cards of its own. It lists other decks with `include = stem, stem` under `[quiz]` (file names without `.ini`; nesting works) and the plugin merges their cards without duplicates. Use the same trick to build your own mixed decks, for example only the verb decks. Keep an English prompt mapped to the same German answer in every deck.

Word-order lines look like `chunk / chunk / chunk | structure | English | note`. Chunk marks (`/`) are removed to build the sentence, punctuation and capitals are not checked, and alternative correct orders can be added with `~~` (`a b c ~~ a c b`). An order after `~~ +` is correct but unusual: it counts when somebody types it, but the solution does not show it (`a b c ~~ + c a b`). Plugins loaded from `plugins/` can only import modules that `casetrainer/core.py` already imports (such as `re` and `random`), because the packaged exe bundles just those.

---

## The Quiz Menu

Quizzes are grouped by `level`: **Daily practice** (mixed rounds) first, then **A1**, **A2**, **B1**, **B2**, each split into *Grammar and practice* and *Vocabulary* (vocabulary starts collapsed). Quizzes without a level go to **Other**. Use the "Show levels" check boxes to hide whole levels, click a heading (Quiz, Questions, Attempts, Best, Avg) to sort inside every group, and click again to reverse. Expanded/collapsed groups and hidden levels are remembered while the app is running.

## Spaced Repetition and Due Review

Every answered question (in any quiz except vocabulary, which keeps its own scheduler) gets a Leitner box that is replayed from `history.json`: a right answer moves it up one box, a wrong answer or *I don't know* sends it back to box 1. Boxes 1-5 come due after 0, 1, 3, 7 and 14 days. The menu shows the number due today. The mix `999_mix_due.ini` (`due_only = true`) plays only due questions; the other mixes take due questions first. Mix options in `[quiz]`: `vocab_setting` (vocabulary only when the learner switched it on), `exclude_types`, `levels` (for example `B1`), `due_only`, `max_per_quiz`, `size`.

## Mixed Practice and Readiness

* **Mixed practice** (`950_mix_daily.ini`): every round is built from the questions you missed most recently, then from quizzes you have practised, then from untried quizzes. `max_per_quiz` caps how many questions one quiz contributes. Each answer is also credited to its source quiz, so the statistics stay accurate. Vocabulary takes part when *Vocabulary in the daily mix* is on (website: Settings, Account; desktop: Settings, or `Mix_Vocabulary = true` in `cfg.ini`).
* **Review -> Readiness (all quizzes):** a heat-map of accuracy by tag (case, gender, tense, connector, level ...) across every quiz, weakest first, with an "all time" and a "recent" column. Red is under 50 %, yellow 50-74 %, green 75 % and above. Tags need at least 3 answers to appear. Mixed rounds are not counted twice.

## Case Reference Window (`content/<lang>/cases.ini`)

The menu entry "Case reference" opens a tabbed grammar reference (articles, dieser/kein, adjective endings, pronouns, possessives, relative pronouns, prepositions, contractions such as im / ins / zur, quick rules). Rows are colour-coded by case; rows without a case (possessives, reflexive pronouns, the spoken forms) cycle through a second set of colours so neighbouring rows are easy to tell apart. The colours live in `casetrainer/palettes.py` (`bands`). In the quiz, "See in reference" on a contractions question jumps straight to the row of that contraction. **Click a row** to see example sentences with the relevant word highlighted and an English translation.

Each `[tableN]` section is a tab (`title`, `columns`, optional `note` and `label_cols`, then rows `1 = cell | cell | ...`). Examples live in `[examples.tableN]`, where the key is the row number and the value is `German :: English | German :: English | ...`; `[word]` marks the form to highlight. A file with only `[rows]` (the old format) still works as a single table.

### Grammar guide (`content/<lang>/guide.txt`)

The last tab of the same window, also available from the menu bar ("Grammar guide"), is a readable English guide to German grammar: the four cases, gender and articles, pronouns and possessives, prepositions, contractions (am, im, zum, ins ...), adjective endings, present tense, modal verbs, separable verbs, Perfekt and participles, participles as adjectives, word order, subordinate clauses, relative clauses, passive, Konjunktiv II, comparatives, reflexive verbs, genitive, verbs with prepositions (da-/wo-), negation, imperative, plurals, Präteritum, question words, two-part connectors, lassen/brauchen and strong verbs. Pick a topic in the list on the left. Each topic has short explanations, tables and example sentences with the key word highlighted. During a quiz, "See in reference" opens the matching topic for quizzes that have no table of their own (for example Konjunktiv II or the passive).

The guide is plain text, so you can add or edit topics without touching the code. Lines starting with `;` are comments.

| Line | Result |
|---|---|
| `# Title` | A new topic (appears in the list) |
| `## Heading` | A heading inside the topic |
| plain text | A paragraph; `**word**` makes bold text |
| `- text` | A bullet |
| `> German [word] :: English` | An example; `[word]` is highlighted |
| `! text` | A tip box |
| `\| a \| b \| c \|` | A table row (the first row is the header; a row starting with Nominativ/Akkusativ/Dativ/Genitiv is colour-coded; bold markup does not work inside table cells) |

The guide was written by an AI model and is a study aid, not a textbook. Check anything important against a grammar book or the Duden.

---

## Checking Vocabulary Against DWDS (`tools/check_vocab_dwds.py`)

**Last DWDS check:** 22.12.26. All 380 nouns were checked; every finding was fixed or marked as reviewed (see below). Update this date after each full run.

Run it on your own computer (it needs internet access and only the Python standard library). It compares the article and plural of every noun card with the entry on dwds.de:

```
python tools/check_vocab_dwds.py --word Kassenbon     # try one word first (add --debug to see the parsing)
python tools/check_vocab_dwds.py --selftest           # offline parser test
python tools/check_vocab_dwds.py --limit 30           # first 30 nouns only
python tools/check_vocab_dwds.py                      # everything (about 1 request per second)
```

Results go to `tools/dwds_report.csv`; answers are cached in `tools/dwds_cache.json` (results from an older version of the parser are fetched again automatically). Statuses: `OK`, `GENDER_DIFFERS`, `PLURAL_DIFFERS`, `PLURAL_LISTED_BY_DWDS`, `NOT_FOUND`, `NO_NOUN_ENTRY`, `ERROR`.

Two markers in the plural column of a vocabulary card tell the check (and the quiz) more than `-`:

| Plural column | Meaning | Shown in the quiz |
| `-` | no plural | "No plural" |
| `~` | a plural exists but is hardly ever used (die Milch, das Wetter) | "Hardly ever used in the plural" |
| `pl` | the card itself is a plural (die Eltern, die Nachrichten); the plural is not compared | the card's note |

Words checked by hand, where a DWDS result is not a mistake on the card, are listed in `REVIEWED` at the top of the script (for example das Praktikum: die Praktika). Please respect the DWDS terms of use and keep the delay. The page parser was written without access to the live site, so test it on one word first.

---

## Building Standalone Executable

Run the build script on Windows:

```cmd
packaging\build_exe.bat
```

This compiles `app.py` using PyInstaller into `dist\CaseTrainer.exe` alongside the required `content\`, `plugins\`, and `cfg.ini` files.

---

## About

Author:             Jason Senecal
Last Update:        11.12.26
Version:            2.12
Latest Change:      Heavy refactor with Opus to optimize performance, mobile experience, and grammar guide.

## Website

The quizzes also run in a browser with user accounts: see `docs/WEB.md`. The desktop app and
the website share the `casetrainer/` package (config and history, quiz rounds, reference tables, colours), `plugins/` and `content/`; run `python -m pytest tests` after changing any of them.
