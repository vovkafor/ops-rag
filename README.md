# Ops RAG

Ops RAG is an incident investigation desk for versioned runbooks. Ask a question, change the effective date, and open the exact line behind the answer. Compare four retrieval pipelines on the same annotated questions.

```mermaid
flowchart LR
    Q["Question + effective date"] --> V["Select one version per runbook"]
    V --> B["BM25"]
    V --> D["Dense cosine search"]
    B --> H["Hybrid · RRF"]
    D --> H
    H --> R["Cross-encoder rerank"]
    B --> A["Fixed reader · top 5 context"]
    D --> A
    H --> A
    R --> A
    A --> E["Verbatim citation or abstention"]
```

![Ops RAG showing a checkout policy, exact citation, and four retrieval modes](docs/screens/desk.png)

[Historical version screenshot](docs/screens/historical.png) · [Benchmark screenshot](docs/screens/benchmark.png)

## Run the workbench

For the fastest walkthrough, use Python 3.11+ and open [localhost:8080](http://127.0.0.1:8080). This mode provides live BM25 search and the recorded four-mode benchmark.

```sh
python3 -m opsrag --offline serve
```

To compare all four modes live, install the neural dependencies with Python 3.12. On the first start the app fetches the two pinned MiniLM checkpoints, about 175 MiB total. Search and inference then run locally on CPU.

```sh
python3.12 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
python -m opsrag serve
```

An optional local LLM selects evidence from the top five passages. The app validates the selected ID and renders the original text with version and line references. See [local LLM setup and reproduction](docs/engineering.md).

## 90-second walkthrough

1. In **Investigation desk**, choose **Checkout backlog**. The current version says to pause bulk imports and add one worker after the 90-second threshold. Open the citation.
2. Choose **Historical policy**. The same question now points to the March procedure with a 120-second threshold and two workers.
3. With the neural app, select **Compare all** and rerun the question. Switch among the four rankings and inspect which passage each mode surfaced first.
4. With the local LLM, choose **Missing evidence**. The 429 runbook is relevant to the incident, but it contains no escalation phone number. The reader can abstain. Open **Benchmark** to inspect where that distinction helped and where it failed.

## Measured results

All modes used the same local LLM selector on 53 held-out synthetic questions (44 answerable, 9 unsupported).

| Retrieval | Hit@1 | Recall@5 | MRR@5 | Correct answers | Unsupported abstention | Search p95 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| BM25 | 72.7% | 95.5% | 0.820 | 41/44 | 9/9 | 0.30 ms |
| Dense | 88.6% | 100% | 0.934 | 42/44 | 9/9 | 5.72 ms |
| Hybrid | 84.1% | 100% | 0.904 | **43/44** | **9/9** | 6.63 ms |
| Hybrid + rerank | **93.2%** | 100% | **0.966** | 42/44 | 8/9 | 161.20 ms |

Reranking lifted Hit@1 by 9.1 percentage points over hybrid. Hybrid produced one more correct answer and abstained on all nine unsupported questions, so it is the default with the local LLM. Hybrid end-to-end p95 was 1.17 s. Across all modes, every emitted citation matched its source text and selected version, with one irrelevant citation. All model calls stayed local and incurred no provider fees.

[Raw report and per-question decisions](evals/results.json) · [Protocol and failure analysis](docs/engineering.md)

## Verification

```sh
python -m unittest discover -s tests -v
pip install -r requirements-dev.txt
python -m mypy opsrag evals tests
python -m evals.run --split dev --offline
```

```sh
docker build --target offline -t ops-rag .
docker run --rm -p 127.0.0.1:8080:8080 ops-rag
```

[Engineering decisions and evaluation protocol](docs/engineering.md) · [Interview walkthrough and CV copy](docs/interview.md)
