"""Sentence-combining plugin: join two sentences with the given connector."""
from casetrainer.core import register
from casetrainer.sentences import MARK, SentenceQuiz, orders


@register
class SentenceCombine(SentenceQuiz):
    """Type the combined sentence; every accepted word order is listed after ``~~``.

    Line format: ``Sentence one. Sentence two. (connector) | accepted ~~ accepted | topic |
    level | English | note``. A sentence after ``~~ +`` counts but is not shown in the solution.
    """

    type_id = "combine"
    type_name = "Combine sentences"
    instructions = "Join the sentences with the word in brackets and type the new sentence:"
    default_fields = "prompt,answer,connector,level,hint,note"

    def parse(self, line):
        """Keep the accepted sentences that the solution does not show apart."""
        question = super().parse(line)
        shown, question["also"] = orders(question["answer"])
        question["answer"] = f" {MARK} ".join(shown)
        return question
