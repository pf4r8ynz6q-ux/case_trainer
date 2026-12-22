"""German text for reading aloud: sentences with their blanks filled in, without extra signs."""
import re

BLANK = "___"
IN_BRACKETS = re.compile(r"\s*\([^)]*\)")  # (wohnen), (to whom?): for the eye only


def plain(text):
    """Without the marks a voice would stumble over: brackets, arrows, highlights."""
    text = IN_BRACKETS.sub("", text).replace("[", "").replace("]", "").replace("**", "")
    text = re.sub(r"\s*(?:->|→|·)\s*", ", ", text)
    return " ".join(text.split())


def filled(prompt, answer):
    """The prompt with the first right answer in every blank, or '' when it has no blank."""
    if BLANK not in prompt:
        return ""
    for part in answer.split(","):
        prompt = prompt.replace(BLANK, part.split("/")[0].strip(), 1)
    return plain(prompt)


def sentence(answer):
    """The first accepted sentence, with a capital letter."""
    text = plain(answer.split("~~")[0])
    return text[:1].upper() + text[1:]
