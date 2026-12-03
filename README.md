# Ops RAG

**English** · [Українська](README.uk.md) · [Русский](README.ru.md)

**Ask what the runbook said when an incident happened. Get the exact revision and quote.**

[**See the historical search example →**](docs/screens/historical.png) · [Run locally](#run-the-workbench) · [Evidence and limits](docs/engineering.md)

[![Workstation showing a checkout queue answer, its runbook citation, and four retrieval modes](docs/screens/desk.png)](docs/screens/historical.png)

## What to look for

Ask how to handle checkout queue lag. In March, the instructions say to add **two workers** above 120 seconds. In June, they say to pause bulk imports and add **one worker** above 90 seconds. Change the incident date and see the selected revision change.

## How it works

Question + date → eligible runbook versions → BM25, dense, hybrid or rerank → answer with source or abstention.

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

## Where it helps

Reconstruct an incident using the procedures in force at the time. Inspect the cited passage before acting on advice.

## What I verified

On **53 held-out synthetic questions**, reranking lifted Hit@1 from **84.1% to 93.2%** versus hybrid. Hybrid still answered one more question correctly and abstained on all nine unsupported questions, so it became the local LLM default.

[Search benchmark](docs/screens/benchmark.png) · [Raw evaluation](evals/results.json)

## Compare the source revisions

**Try the example on GitHub.** What threshold and worker count apply when the oldest checkout message stays behind for five minutes?

| Date of the incident | What the runbook says | Source |
| --- | --- | --- |
| March 3, 2026 | Over 120 seconds: add two workers. | [January revision, line 6](data/runbooks/checkout--2026-01-01.md?plain=1#L6) |
| June 1, 2026 | Over 90 seconds: pause bulk imports and add one worker. | [June revision, line 6](data/runbooks/checkout--2026-06-01.md?plain=1#L6) |

## Run the workbench

With Python 3.11+, the offline demo runs live BM25 search and shows the recorded four-mode benchmark. It needs no packages or models. Open [localhost:8080](http://127.0.0.1:8080) after starting it.

```sh
git clone https://github.com/vovkafor/ops-rag.git
cd ops-rag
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
3. Choose **Missing evidence**. In the offline demo it asks an out-of-scope question. With the local LLM it asks for a provider's escalation phone number, a detail absent even from the relevant 429 runbook.
4. Open **Benchmark** to compare the recorded results. With the neural app running, select **Compare all** to run the four searches live on the same question.

## Measured results

All modes used the same local LLM selector on 53 held-out synthetic questions (44 answerable, 9 unsupported).

| Retrieval | Hit@1 | Recall@5 | MRR@5 | Correct answers | Unsupported abstention | Search p95 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| BM25 | 72.7% | 95.5% | 0.820 | 41/44 | 9/9 | 0.30 ms |
| Dense | 88.6% | 100% | 0.934 | 42/44 | 9/9 | 5.72 ms |
| Hybrid | 84.1% | 100% | 0.904 | **43/44** | **9/9** | 6.63 ms |
| Hybrid + rerank | **93.2%** | 100% | **0.966** | 42/44 | 8/9 | 161.20 ms |

Reranking lifted Hit@1 by 9.1 percentage points over hybrid. Hybrid produced one more correct answer and abstained on all nine unsupported questions. I made it the default with the local LLM for this demo. Hybrid end-to-end p95 was 1.17 s. Across all modes, every emitted citation matched its source text and selected version, with one irrelevant citation. All model calls stayed local. The questions and runbooks are synthetic. The scores describe this corpus and reader.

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
