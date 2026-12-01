"""Evaluate ranking and answer selection on the same frozen case set."""

import argparse
import hashlib
import json
import math
import platform
from collections.abc import Iterable
from dataclasses import asdict, dataclass
from datetime import date
from importlib.metadata import version
from pathlib import Path
from statistics import mean
from typing import cast

from opsrag.answer import MIN_RELEVANCE, Engine
from opsrag.corpus import LATEST, ROOT, Corpus
from opsrag.neural import EMBEDDER, EMBEDDER_REV, RERANKER, RERANKER_REV, MiniLM
from opsrag.retrieval import CANDIDATES, K, RRF_CONSTANT, Search
from opsrag.selector import LocalSelector

HERE = Path(__file__).resolve().parent


@dataclass(frozen=True)
class Case:
    id: str
    group: str
    question: str
    as_of: str | None
    relevant: list[str]


@dataclass(frozen=True)
class Outcome:
    case: Case
    rankings: list[str]
    chosen: str | None
    exact_citation: bool
    wrong_version: bool
    retrieval_ms: float
    total_ms: float
    input_tokens: int
    output_tokens: int


def score(engine: Engine, cases: list[Case]) -> dict[str, list[Outcome]]:
    modes = engine.search.modes
    output: dict[str, list[Outcome]] = {mode: [] for mode in modes}
    for mode in modes:
        engine.ask("What should I do when billing returns HTTP 429?", LATEST, mode)
    for index, case in enumerate(cases):
        as_of = date.fromisoformat(case.as_of) if case.as_of else LATEST
        active = {p.id for p in engine.search.corpus.active(as_of)}
        if not set(case.relevant).issubset(active):
            raise ValueError(f"{case.id} refers to a non-active passage")
        offset = index % len(modes)
        for mode in modes[offset:] + modes[:offset]:
            answer = engine.ask(case.question, as_of, mode)
            evidence = answer.evidence
            if evidence:
                lines = engine.search.corpus.sources[evidence.source].splitlines()
                exact = evidence.quote == "\n".join(lines[evidence.first_line - 1:evidence.last_line])
            else:
                exact = False
            output[mode].append(Outcome(
                case, [hit.passage.id for hit in answer.ranking.hits],
                evidence.id if evidence else None, exact, bool(evidence and evidence.id not in active),
                answer.ranking.elapsed_ms, answer.elapsed_ms, answer.input_tokens, answer.output_tokens,
            ))
    return output


def rate(items: Iterable[float]) -> float | None:
    values = list(items)
    return round(mean(values), 6) if values else None


def percentile(items: Iterable[float], fraction: float) -> float:
    ordered = sorted(items)
    return round(ordered[math.ceil(fraction * len(ordered)) - 1], 3)


def summarize(rows: list[Outcome]) -> dict[str, float | None]:
    positive = [row for row in rows if row.case.relevant]
    negative = [row for row in rows if not row.case.relevant]
    emitted = [row for row in rows if row.chosen]
    return {
        "hit_at_1": rate(float(bool(r.rankings and r.rankings[0] in r.case.relevant)) for r in positive),
        "recall_at_5": rate(len(set(r.rankings) & set(r.case.relevant)) / len(r.case.relevant) for r in positive),
        "mrr_at_5": rate(max((1/i for i, p in enumerate(r.rankings, 1) if p in r.case.relevant), default=0.0) for r in positive),
        "citation_integrity": rate(float(r.exact_citation and not r.wrong_version) for r in emitted),
        "citation_precision": rate(float(r.chosen in r.case.relevant) for r in emitted),
        "answer_accuracy": rate(float(r.chosen in r.case.relevant) for r in positive),
        "unsupported_abstention": rate(float(r.chosen is None) for r in negative),
        "wrong_version_count": sum(r.wrong_version for r in rows),
        "answered": len(emitted),
        "retrieval_p50_ms": percentile((r.retrieval_ms for r in rows), .50),
        "retrieval_p95_ms": percentile((r.retrieval_ms for r in rows), .95),
        "total_p50_ms": percentile((r.total_ms for r in rows), .50),
        "total_p95_ms": percentile((r.total_ms for r in rows), .95),
        "input_tokens": sum(r.input_tokens for r in rows),
        "output_tokens": sum(r.output_tokens for r in rows),
        "provider_fees_usd": 0,
    }


def digest_files(paths: list[Path]) -> str:
    digest = hashlib.sha256()
    for path in sorted(paths):
        digest.update(str(path.relative_to(ROOT)).encode() + b"\0")
        digest.update(path.read_bytes() + b"\0")
    return digest.hexdigest()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split", choices=["dev", "holdout"], default="holdout")
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--llm-url")
    parser.add_argument("--llm-model", default="ops-local")
    parser.add_argument("--llm-build", help="Record the local checkpoint and server build for the report.")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--enforce", action="store_true")
    args = parser.parse_args()
    if args.enforce and (args.offline or args.split != "holdout"):
        parser.error("--enforce requires the four-mode holdout benchmark.")
    protocol = json.loads((HERE / "protocol.json").read_text())
    if protocol["top_k"] != K:
        raise ValueError("Protocol top_k does not match retrieval configuration.")
    data = HERE / f"{args.split}.json"
    cases = [Case(**obj) for obj in json.loads(data.read_text())]
    if not cases or len({c.id for c in cases}) != len(cases):
        raise ValueError("Empty suite or duplicate case IDs.")
    corpus = Corpus.load()
    selector = LocalSelector(args.llm_url, args.llm_model) if args.llm_url else None
    engine = Engine(Search(corpus, None if args.offline else MiniLM(corpus)), selector)
    outcomes = score(engine, cases)
    metrics = {mode: summarize(rows) for mode, rows in outcomes.items()}
    acceptance = metrics.get(protocol["acceptance_mode"])
    checks = {
        key: (
            cast(float, acceptance[key]) <= target if key == "wrong_version_count"
            else cast(float, acceptance[key]) >= target
        )
        for key, target in protocol["thresholds"].items()
        if acceptance is not None and acceptance.get(key) is not None
    }
    passed = len(checks) == len(protocol["thresholds"]) and all(checks.values())
    groups = sorted({case.group for case in cases})
    report = {
        "split": args.split,
        "case_count": len(cases),
        "answerable": sum(bool(c.relevant) for c in cases),
        "documents": len({p.document for p in corpus.passages}),
        "versions": len(corpus.sources),
        "indexed_passages": len(corpus.passages),
        "reader": engine.reader,
        "llm_build": args.llm_build,
        "runtime": {"python": platform.python_version(), "system": platform.platform(), "model_device": "CPU"},
        "configuration": {
            "k": K, "candidate_depth": CANDIDATES, "rrf_constant": RRF_CONSTANT,
            "gate_logit": MIN_RELEVANCE,
            "models": None if args.offline else {
                EMBEDDER: EMBEDDER_REV, RERANKER: RERANKER_REV,
            },
            "packages": {} if args.offline else {
                name: version(name) for name in ("numpy", "torch", "transformers", "sentence-transformers", "huggingface-hub")
            },
        },
        "corpus_sha256": digest_files(list((ROOT / "data" / "runbooks").glob("*.md"))),
        "cases_sha256": hashlib.sha256(data.read_bytes()).hexdigest(),
        "protocol_sha256": hashlib.sha256((HERE / "protocol.json").read_bytes()).hexdigest(),
        "metrics": metrics,
        "by_group": {mode: {
            group: summarize([row for row in rows if row.case.group == group]) for group in groups
        } for mode, rows in outcomes.items()},
        "acceptance": {"mode": protocol["acceptance_mode"], "thresholds": protocol["thresholds"],
                       "checks": checks, "passed": passed if args.split == "holdout" else None},
        "outcomes": {mode: [asdict(row) for row in rows] for mode, rows in outcomes.items()},
    }
    if args.output:
        args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({"split": args.split, "reader": engine.reader, "cases": len(cases), "metrics": metrics, "checks": checks}, indent=2))
    if args.enforce and not passed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
