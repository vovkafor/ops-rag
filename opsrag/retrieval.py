"""BM25, dense cosine retrieval, reciprocal rank fusion and cross-encoder reranking."""

import math
import re
from collections import Counter
from dataclasses import dataclass
from datetime import date
from statistics import mean
from time import perf_counter
from typing import Final, Literal, Protocol

from .corpus import Corpus, Passage

Mode = Literal["bm25", "dense", "hybrid", "rerank"]
MODES: Final[tuple[Mode, ...]] = ("bm25", "dense", "hybrid", "rerank")
K: Final = 5
CANDIDATES: Final = 12
RRF_CONSTANT: Final = 60


def tokens(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.lower())


class BM25:
    def __init__(self, passages: tuple[Passage, ...]) -> None:
        self.counts = {p.id: Counter(tokens(p.search_text)) for p in passages}
        self.lengths = {key: sum(count.values()) for key, count in self.counts.items()}
        self.average = mean(self.lengths.values()) if self.lengths else 1.0
        self.df: Counter[str] = Counter()
        for count in self.counts.values():
            self.df.update(count.keys())

    def rank(self, query: str, active: tuple[Passage, ...]) -> list["Hit"]:
        terms = set(tokens(query))
        idf = {
            term: math.log1p((len(self.counts) - self.df[term] + 0.5) / (self.df[term] + 0.5))
            for term in terms
        }
        results = []
        for passage in active:
            counts = self.counts[passage.id]
            length_penalty = 1.5 * (0.25 + 0.75 * self.lengths[passage.id] / self.average)
            score = sum(idf[t] * counts[t] * 2.5 / (counts[t] + length_penalty) for t in sorted(terms))
            if score > 0:
                results.append(Hit(passage, score))
        return ordered(results)


class Neural(Protocol):
    def dense(self, query: str, active: tuple[Passage, ...]) -> list[float]: ...
    def relevance(self, query: str, candidates: list[Passage]) -> list[float]: ...


@dataclass(frozen=True)
class Hit:
    passage: Passage
    score: float


@dataclass(frozen=True)
class Ranking:
    hits: list[Hit]
    elapsed_ms: float


def ordered(hits: list[Hit]) -> list[Hit]:
    return sorted(hits, key=lambda hit: (-hit.score, hit.passage.id))


def fuse(sparse: list[Hit], dense: list[Hit]) -> list[Hit]:
    scores: dict[str, float] = {}
    passages: dict[str, Passage] = {}
    for ranking in (sparse, dense):
        for rank, hit in enumerate(ranking[:CANDIDATES], start=1):
            key = hit.passage.id
            passages[key] = hit.passage
            scores[key] = scores.get(key, 0.0) + 1 / (RRF_CONSTANT + rank)
    return ordered([Hit(passages[key], score) for key, score in scores.items()])


class Search:
    def __init__(self, corpus: Corpus, neural: Neural | None = None) -> None:
        self.corpus = corpus
        self.neural = neural
        self.sparse = BM25(corpus.passages)

    @property
    def modes(self) -> tuple[Mode, ...]:
        return MODES if self.neural is not None else ("bm25",)

    def rank(self, question: str, as_of: date, mode: Mode) -> Ranking:
        start = perf_counter()
        if mode not in self.modes:
            raise ValueError(f"{mode} requires the neural backend")
        active = self.corpus.active(as_of)
        hits = self._rank(question, active, mode) if active else []
        return Ranking(hits[:K], (perf_counter() - start) * 1000)

    def _rank(self, question: str, active: tuple[Passage, ...], mode: Mode) -> list[Hit]:
        sparse = self.sparse.rank(question, active) if mode != "dense" else []
        if mode == "bm25":
            return sparse
        assert self.neural is not None
        dense = ordered([Hit(p, s) for p, s in zip(active, self.neural.dense(question, active), strict=True)])
        if mode == "dense":
            return dense
        hybrid = fuse(sparse, dense)
        if mode == "hybrid":
            return hybrid
        candidates = [hit.passage for hit in hybrid[:CANDIDATES]]
        scores = self.neural.relevance(question, candidates)
        return ordered([Hit(p, s) for p, s in zip(candidates, scores, strict=True)])
