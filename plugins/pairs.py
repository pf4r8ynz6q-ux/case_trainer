"""Matching pairs: five German words and their English meanings, matched up."""
import random

from casetrainer import core
from casetrainer.core import Quiz, register

GROUP = 5  # pairs per question
LETTERS = "ABCDEFGH"


@register
class PairsQuiz(Quiz):
    """Match each German word to its meaning.

    The words come from a vocabulary deck: ``source = 500_vocab_a1_basics`` under ``[quiz]``
    (a stem of an .ini file in the same folder). The deck is cut into groups of five in file
    order, so every question stays the same between visits. The meanings are listed in a fixed
    shuffled order with letters A to E; the answer is one letter per German word (the website
    lets you tap the pairs instead of typing letters).
    """

    type_id = "pairs"
    type_name = "Matching pairs"
    instructions = "Match each word with its meaning (type the letter of the meaning):"
    entry_width = 3
    prompt_big = False

    def __init__(self, path, cfg):
        """Read the options, then build the groups from the source deck."""
        super().__init__(path, cfg)
        stem = core.read_ini(path).get("quiz", "source", fallback="").strip()
        cards = self._cards(core.BASE / cfg.content_dir / cfg.lang / f"{stem}.ini")
        groups = [cards[start:start + GROUP] for start in range(0, len(cards), GROUP)]
        self.questions = [self._question(group) for group in groups if len(group) >= 3]

    def _cards(self, deck):
        """(german, english) of every card of a vocabulary deck, in file order."""
        parser = core.read_ini(deck)
        cards = []
        for line in parser["questions"].values():
            parts = [part.strip() for part in line.split("|")]
            if len(parts) >= 2 and parts[0] and parts[1]:
                cards.append((parts[1].split("/")[0].strip(), parts[0].split("/")[0].strip()))
        return cards

    def _question(self, group):
        """One question: the German words in order, the meanings in a fixed shuffled order."""
        words = [german for german, _english in group]
        meanings = [english for _german, english in group]
        prompt = " · ".join(words)
        shown = sorted(meanings, key=lambda m: random.Random(prompt + m).random())
        return {
            "prompt": prompt,
            "answer": ",".join(LETTERS[shown.index(meaning)] for meaning in meanings),
            "hint": "", "note": "",
            "tags": {"level": self.level} if self.level else {},
            "words": words, "meanings": shown,
        }

    def n_inputs(self, question):
        """One letter box per German word."""
        return len(question["words"])

    def display(self, question):
        """The numbered words and the lettered meanings."""
        left = "   ".join(f"({idx + 1}) {word}" for idx, word in enumerate(question["words"]))
        right = "   ".join(f"{LETTERS[idx]} = {meaning}"
                           for idx, meaning in enumerate(question["meanings"]))
        return f"{left}\n{right}"

    def pairs(self, question):
        """(words, [(letter, meaning), ...]) for the tap-to-match board of the website."""
        return question["words"], [(LETTERS[idx], meaning)
                                   for idx, meaning in enumerate(question["meanings"])]

    def norm(self, text):
        """A letter, upper case, without spaces."""
        return text.strip().upper()

    def say(self, question):
        """The German words, one after the other."""
        return ". ".join(question["words"])

    def answer_text(self, question):
        """'der Hund = dog, die Katze = cat, ...'."""
        letters = question["answer"].split(",")
        return ",  ".join(f"{word} = {question['meanings'][LETTERS.index(letter)]}"
                          for word, letter in zip(question["words"], letters))
