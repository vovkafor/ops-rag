"""Produce cited extracts and abstain when the first result lacks evidence."""

from dataclasses import dataclass
from datetime import date
from time import perf_counter
from typing import Final, Literal

from .corpus import Passage
from .retrieval import Mode, Ranking, Search, tokens
from .selector import LocalSelector

MIN_RELEVANCE: Final = 0.0
STOP: Final = frozenset(
    "a an and are as at be by can could do does did for from has have how i in is it "
    "me of on or should the to was were what when where which who will with we our".split()
)
Status = Literal["answered", "insufficient_evidence"]


@dataclass(frozen=True)
class Answer:
    status: Status
    evidence: Passage | None
    reason: str
    ranking: Ranking
    reader_ms: float
    input_tokens: int = 0
    output_tokens: int = 0

    @property
    def elapsed_ms(self) -> float:
        return self.ranking.elapsed_ms + self.reader_ms


class Engine:
    def __init__(self, search: Search, selector: LocalSelector | None = None) -> None:
        self.search = search
        self.selector = selector

    @property
    def reader(self) -> str:
        if self.selector:
            return f"local LLM · {self.selector.model}"
        return "cross-encoder top-1 gate" if self.search.neural else "lexical top-1 gate"

    @property
    def default_mode(self) -> Mode:
        if self.selector is not None and "hybrid" in self.search.modes:
            return "hybrid"
        return self.search.modes[-1]

    def ask(self, question: str, as_of: date, mode: Mode) -> Answer:
        question = question.strip()
        if not question or len(question) > 400:
            raise ValueError("Enter a question between 1 and 400 characters.")
        ranking = self.search.rank(question, as_of, mode)
        start = perf_counter()
        usage = (0, 0)
        if self.selector and ranking.hits:
            selection = self.selector.select(question, [hit.passage for hit in ranking.hits])
            evidence = selection.passage
            usage = (selection.input_tokens, selection.output_tokens)
            reason = "The selector found a supporting passage." if evidence else "No passage directly answered the question."
        else:
            evidence, reason = self._select(question, ranking)
        return Answer(
            "answered" if evidence else "insufficient_evidence",
            evidence, reason, ranking, (perf_counter() - start) * 1000, *usage,
        )

    def _select(self, question: str, ranking: Ranking) -> tuple[Passage | None, str]:
        if not ranking.hits:
            return None, "No matching passage was found in the selected versions."
        first = ranking.hits[0].passage
        if self.search.neural is not None:
            (score,) = self.search.neural.relevance(question, [first])
            enough_evidence = score >= MIN_RELEVANCE
        else:
            terms = set(tokens(question)) - STOP
            overlap = terms.intersection(tokens(first.search_text))
            enough_evidence = len(overlap) >= 2 and len(overlap) / len(terms) >= 0.30
        if not enough_evidence:
            return None, "The top passage did not clear the evidence threshold."
        return first, "The answer is a verbatim excerpt from the selected runbook."
