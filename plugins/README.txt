Drop a .py file here to add a new quiz type (no rebuild needed). Minimal example:

    from core import Quiz, register

    @register
    class Prepositions(Quiz):
        type_id = "prep_case"            # use as: type = prep_case  in a quiz .ini
        type_name = "Preposition -> case"
        instructions = "Which case does this preposition take?"
        default_fields = "prompt,answer,note"

Override parse / check / display / kpis for custom behaviour. See quizzes/case_id.py.

An exampple inside this folder adds a Prepositions quiz