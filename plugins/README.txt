Drop a .py file here to add a new quiz type (no rebuild needed). Minimal example:

    from casetrainer.core import Quiz, register

    @register
    class Prepositions(Quiz):
        type_id = "prep_case"            # use as: type = prep_case  in a quiz .ini
        type_name = "Preposition -> case"
        instructions = "Which case does this preposition take?"
        default_fields = "prompt,answer,note"

Older plugins that say "from core import Quiz, register" keep working.
Override parse / check / display / kpis for custom behaviour. See case_id.py and fill_blank.py (the two core types) in this folder.

An exampple inside this folder adds a Prepositions quiz
Optional hooks for the website (the desktop app ignores them and keeps typing):
  choices(question)   -> [(value, label), ...]  answer buttons instead of a text box
                         (or simply put  choices = der, die, das  under [quiz] in a content file)
  tiles(question, shown) -> pieces to tap into the answer box (word order)
  pairs(question)     -> (words, [(letter, meaning), ...])  a tap-to-match board (pairs.py)
  spoken(question)    -> text the browser reads aloud (dictation.py)
  web_only = True     -> the desktop app leaves the quiz out (listening, reading)
