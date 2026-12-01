import json
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

from evals.run import Case, Outcome, summarize
from opsrag.answer import Engine
from opsrag.corpus import LATEST, Corpus, Passage
from opsrag.retrieval import MODES, Search
from opsrag.selector import LocalSelector, ModelError
from opsrag.web import answer_json, source_page


class CorpusTests(unittest.TestCase):
    def test_effective_date_and_verbatim_quote(self) -> None:
        engine = Engine(Search(Corpus.load()))
        question = "When checkout queue age stays high, what threshold and replica count apply?"
        old = engine.ask(question, date(2026, 5, 31), "bm25").evidence
        new = engine.ask(question, date(2026, 6, 1), "bm25").evidence
        self.assertIsNotNone(old)
        self.assertIsNotNone(new)
        assert old and new
        self.assertIn("120 seconds", old.quote)
        self.assertIn("90 seconds", new.quote)
        for evidence in (old, new):
            lines = engine.search.corpus.sources[evidence.source].splitlines()
            self.assertEqual(evidence.quote, "\n".join(lines[evidence.first_line - 1:evidence.last_line]))
        self.assertIn("#L6", str(answer_json(engine.ask(question, LATEST, "bm25"))["evidence"]))

    def test_deleted_section_does_not_leak_from_archived_document(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            for year, section in [(2024, "removed"), (2025, "current")]:
                (directory / f"sample-{year}.md").write_text(
                    f"# Sample\nid: sample\neffective: {year}-01-01\n\n"
                    f"## Procedure [{section}]\nContent of the procedure.\n", encoding="utf-8",
                )
            corpus = Corpus.load(directory)
        self.assertEqual([p.section for p in corpus.active(LATEST)], ["current"])
        self.assertFalse(corpus.active(date(2023, 12, 31)))

    def test_source_view_escapes_markdown_and_has_anchor(self) -> None:
        page = source_page("fake.md", '# Test\n<script>alert(1)</script>')
        self.assertIn('id="L2"', page)
        self.assertIn("&lt;script&gt;", page)
        self.assertNotIn("<script>alert", page)


class StubNeural:
    def dense(self, query: str, active: tuple[Passage, ...]) -> list[float]:
        return [float(item.id.startswith("reports@") and item.section == "late") for item in active]

    def relevance(self, query: str, candidates: list[Passage]) -> list[float]:
        return [4.0 if item.id.startswith("payments@") and item.section == "rate-limit" else -3.0
                for item in candidates]


class RetrievalTests(unittest.TestCase):
    def test_modes_share_temporal_filter_and_can_rank_differently(self) -> None:
        search = Search(Corpus.load(), StubNeural())
        as_of = date(2026, 5, 1)
        question = "What do I do after HTTP 429 provider throttling?"
        for mode in MODES:
            with self.subTest(mode=mode):
                hits = search.rank(question, as_of, mode).hits
                self.assertEqual(len(hits), 5)
                self.assertTrue(all(hit.passage.effective <= as_of for hit in hits))
        self.assertEqual(search.rank(question, as_of, "dense").hits[0].passage.document, "reports")
        result = Engine(search).ask(question, as_of, "rerank")
        self.assertIsNotNone(result.evidence)
        assert result.evidence
        self.assertEqual(result.evidence.id, "payments@2026-01-01#rate-limit")

    def test_insufficient_evidence_has_no_citation(self) -> None:
        engine = Engine(Search(Corpus.load()))
        self.assertIsNone(engine.ask("How do I book a company holiday?", LATEST, "bm25").evidence)
        case = engine.ask("How do I handle provider HTTP 429?", date(2025, 12, 31), "bm25")
        self.assertIsNone(case.evidence)
        self.assertEqual(case.ranking.hits, [])
        with self.assertRaises(ValueError):
            engine.ask("    ", LATEST, "bm25")


class SelectorTests(unittest.TestCase):
    def test_only_selects_a_passage_supplied_by_the_server(self) -> None:
        selector = LocalSelector("http://127.0.0.1:8097/v1", "test-model")
        passages = list(Corpus.load().active(LATEST)[:2])
        for value in [True, 0, 3, "1", 1, None]:
            with self.subTest(value=value), patch("opsrag.selector.http.client.HTTPConnection") as factory:
                response = factory.return_value.getresponse.return_value
                response.status = 200
                response.read.return_value = json.dumps({
                    "choices": [{"message": {"content": json.dumps({"source": value})}}],
                    "usage": {"prompt_tokens": 10, "completion_tokens": 2},
                }).encode()
                if value is None or (type(value) is int and value == 1):
                    selection = selector.select("question", passages)
                    self.assertEqual(selection.passage, passages[0] if value == 1 else None)
                    self.assertEqual(selection.input_tokens, 10)
                else:
                    with self.assertRaises(ModelError):
                        selector.select("question", passages)


class MetricsTests(unittest.TestCase):
    def test_exact_but_irrelevant_citation_is_not_a_correct_answer(self) -> None:
        positive = Case("example", "contrast", "question", None, ["a", "b"])
        negative = Case("negative", "near-miss", "question", None, [])
        metrics = summarize([
            Outcome(positive, ["c", "b"], "c", True, False, 1, 3, 10, 3),
            Outcome(negative, ["f"], None, False, False, 2, 4, 10, 3),
        ])
        self.assertEqual(metrics["recall_at_5"], 0.5)
        self.assertEqual(metrics["mrr_at_5"], 0.5)
        self.assertEqual(metrics["citation_integrity"], 1.0)
        self.assertEqual(metrics["citation_precision"], 0.0)
        self.assertEqual(metrics["answer_accuracy"], 0.0)
        self.assertEqual(metrics["unsupported_abstention"], 1.0)


if __name__ == "__main__":
    unittest.main()
