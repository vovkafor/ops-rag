"""The two fixed MiniLM checkpoints run locally on CPU."""

import os
from typing import Final

from .corpus import Corpus, Passage

EMBEDDER: Final = "sentence-transformers/all-MiniLM-L6-v2"
EMBEDDER_REV: Final = "1110a243fdf4706b3f48f1d95db1a4f5529b4d41"
RERANKER: Final = "cross-encoder/ms-marco-MiniLM-L6-v2"
RERANKER_REV: Final = "233902d25c440f23af6f7d6e94d2946bac0bee0a"


class MiniLM:
    def __init__(self, corpus: Corpus) -> None:
        import torch
        from sentence_transformers import CrossEncoder, SentenceTransformer

        torch.set_num_threads(2)
        self.encoder = SentenceTransformer(
            os.environ.get("OPSRAG_EMBEDDER_PATH", EMBEDDER), revision=EMBEDDER_REV, device="cpu",
        )
        self.ranker = CrossEncoder(
            os.environ.get("OPSRAG_RERANKER_PATH", RERANKER), revision=RERANKER_REV,
            device="cpu", max_length=256,
            default_activation_function=torch.nn.Identity(),
        )
        self.rows = {p.id: i for i, p in enumerate(corpus.passages)}
        self.vectors = self.encoder.encode(
            [p.search_text for p in corpus.passages], normalize_embeddings=True, show_progress_bar=False,
        )

    def dense(self, query: str, active: tuple[Passage, ...]) -> list[float]:
        vector = self.encoder.encode(query, normalize_embeddings=True, show_progress_bar=False)
        scores = self.vectors[[self.rows[p.id] for p in active]] @ vector
        return [float(score) for score in scores]

    def relevance(self, query: str, candidates: list[Passage]) -> list[float]:
        if not candidates:
            return []
        scores = self.ranker.predict(
            [(query, p.search_text) for p in candidates], batch_size=12, show_progress_bar=False,
        )
        return [float(score) for score in scores]
