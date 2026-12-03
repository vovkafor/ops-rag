# Ops RAG

**English** · [Українська](README.uk.md) · [Русский](README.ru.md)

**Ask what the runbook said when an incident happened. Get the exact revision and quote.**

[**Interactive demo →**](https://vovkafor.github.io/routine-studio/showcase/?project=ops-rag&lang=en) · [Video walkthrough](docs/media/walkthrough.webm) · [Run locally](#run-locally)

## Why I built it

I wanted to answer an incident question using the instructions that applied on the day it happened. Searching the latest runbook can return a plausible answer from the wrong revision. I built the workbench to make the date and cited passage visible, then measured when ranking improvements carry through to the answer.

| **84.1% → 93.2%** | **43/44** | **9/9** |
| --- | --- | --- |
| Hit@1 with reranking | Correct answers with hybrid | Unsupported queries declined by hybrid |

[![Workstation showing a checkout queue answer, its runbook citation, and four retrieval modes](docs/screens/desk.png)](https://vovkafor.github.io/routine-studio/showcase/?project=ops-rag&lang=en)

[Measurement evidence](docs/screens/benchmark.png)

## Results at a glance

![Hit@1 by search strategy](docs/portfolio-evidence.en.svg)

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

## Project walkthrough

[Video walkthrough](docs/media/walkthrough.webm) · [Interactive demo](https://vovkafor.github.io/routine-studio/showcase/?project=ops-rag&lang=en)

## Run locally

Python 3.11+. Open http://127.0.0.1:8080. Offline mode runs BM25 and displays the recorded four-way comparison. For live dense and reranked retrieval, use Python 3.12, install requirements.txt, and run without --offline. A local chat-completions endpoint is optional.

```sh
python3 -m opsrag --offline serve
```

## Reproduce the checks

```sh
python3 -m unittest discover -s tests -v
python3 -m evals.run --split dev --offline
```

## How to interpret the results

The benchmark separates retrieval rank, answer correctness, abstention and quote integrity. In the recorded run, one verbatim quote was irrelevant to the question. The evaluation uses synthetic runbooks rather than historical incident data.

[Technical guide](docs/engineering.md)
