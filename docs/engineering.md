# Engineering notes

## Evidence and time

The corpus contains 14 synthetic runbooks, 18 document revisions and 54 sections. A section has a stable logical slug plus its effective date. Markdown stays the source of truth. The loader records the line range once, the API returns an exact excerpt with a stable versioned URL, and the UI highlights the opening line. Before scoring, Ops RAG selects the latest eligible revision per document. A section deleted in the latest eligible revision stays deleted. Blank date selects the newest indexed version of each runbook.

BM25 uses corpus-wide term statistics and scores only active passages. Dense search compares normalized MiniLM vectors by dot product. Hybrid sums reciprocal ranks from each branch's first 12 results with constant 60. The cross-encoder rescores up to 12 hybrid candidates, then every mode passes at most five results to the reader. Exact search is adequate for this corpus. A larger index would need to preserve date filtering before candidate selection and account for the effect of approximate search on recall.

## Answer readers

| Reader | What it does | Used for |
| --- | --- | --- |
| Lexical gate | Applies minimum content-token overlap to the BM25 top result | Dependency-free walkthrough |
| Cross-encoder gate | Checks the top result with a fixed logit cutoff of zero | Four-mode CPU smoke and no-LLM operation |
| Local LLM | Chooses one of up to five numbered passages, or returns null | Full answer-quality comparison |

The LLM accepts the same system instructions, context length, temperature, seed and output schema in every retrieval mode. Python builds the answer from the selected passage, so the model has no path to invent a version or citation string. An exact quote can still be irrelevant to the question, which is why the evaluation measures both integrity and relevance. The system handles one evidence section per answer. Multi-source synthesis and access control are outside this demo.

Passages and questions are serialized as data. The model sees no tools, the client accepts a loopback endpoint, and malformed selection objects fail as upstream errors. Relevance is still probabilistic. Keep internal runbooks on an access-controlled service if you adapt this demo for team use.

## Evaluation and reproduction

The 12 dev cases are separate from the 53 final questions. The final set contains exact matches, paraphrases, neighboring procedures, historical requests, and both unrelated and same-topic unsupported questions. The questions were written for this project, and the holdout uses the same synthetic corpus as the dev split. It measures performance on separate questions over known documents. There is no production corpus or independent annotation in this evaluation.

The policy and acceptance thresholds live in [protocol.json](../evals/protocol.json). The check applies to hybrid + rerank. All four modes see each identical question, date and corpus. Order rotates per question. A warmup runs once per configuration. Each reported timing is from a single sequential request per case and mode, with nearest-rank p50 and p95. Search time includes active version selection and all model stages for that mode. Total adds answer selection. Timing excludes initialization, indexing, browser overhead and warmup.

- Recall@5 and MRR@5 are over answerable questions. Hit@1 measures whether the first passage is in the annotated set.
- Correct answer measures whether the reader selected an annotated passage on answerable questions. Abstention on an answerable question counts as an error.
- Citation precision tests relevance among emitted citations. Citation integrity checks exact source text plus the active version. Unsupported abstention is reported separately.
- Provider fees are zero for these local runs. Token usage comes from the LLM server. Timing, token counts and results can vary across hardware and local LLM builds. Hardware and electricity are outside provider fees.

The neural models are pinned to revisions in [neural.py](../opsrag/neural.py). The report includes dataset hashes, dependency versions, thresholds, per-group scores and per-question ranking and answer decisions.

### What changed across modes

The 53-question holdout passed all six thresholds set for the recorded run for hybrid + rerank. That configuration put a relevant passage first on 41 of 44 answerable questions. The same LLM selected the right answer more often with hybrid (43 of 44) and abstained on all nine unsupported questions. With the local LLM enabled, hybrid is the workbench default for this reason. The rerank gate was left in place as specified in the protocol.

- **Retrieval miss, `holdout-23`.** BM25 missed the export lease passage in its top five. Dense, hybrid and rerank surfaced it, enabling the reader to return the completion-manifest rule.
- **Reader miss, `holdout-07`.** Dense and rerank put the correct payment timeout passage first. The LLM still abstained. Inspecting the retrieval trace identifies the reader as the stage to investigate.
- **Irrelevant evidence, `holdout-47`.** The question asks for the exact Redis command to set `maxmemory` to 16 GiB. The reranked context elicited a verbatim eviction quote about inspecting key sizes. It contained no command. The other three modes abstained.

The recorded run used Python 3.12.16 on macOS arm64, two CPU threads for MiniLM, and Qwen2.5-VL-7B-Instruct-abliterated Q4_K_M in text mode via the LM Studio llama.cpp 2.73.0 backend with Apple Metal. The first pass ran before the release default was chosen. The comparison holds for this synthetic corpus and reader, and a deployment with a different corpus or LLM needs a new evaluation.

### Start a local selector

Use a local chat-completions server that supports JSON mode and reports token usage. To reproduce the recorded answer selection, use `Qwen2.5-VL-7B-Instruct-abliterated.Q4_K_M.gguf` from the `mradermacher/Qwen2.5-VL-7B-Instruct-abliterated-GGUF` model repository. The file used for the recorded run has SHA-256 `adc8b3a0478606fc1a5dd3b61bff9756f9f66ca9affd92e91ff4135e553621c9`. Other models can run the walkthrough and may make different choices.

For example, run [llama.cpp](https://github.com/ggml-org/llama.cpp/blob/master/tools/server/README.md) with a compatible instruction-tuned GGUF, then start Ops RAG from a second terminal.

```sh
llama-server -m /path/to/model.gguf --host 127.0.0.1 --port 8097 \
  --alias ops-local --ctx-size 4096 --parallel 1
```

```sh
python -m opsrag --llm-url http://127.0.0.1:8097/v1 serve
python -m evals.run --llm-url http://127.0.0.1:8097/v1 \
  --llm-build "checkpoint and server version" --enforce --output /tmp/ops-rag-reproduction.json
```

You can also run `python -m evals.run --output /tmp/ops-rag-extractive.json` to measure the four retrievers with the fixed cross-encoder gate in place of the LLM. Provider and reader differences are recorded in each report. To use predownloaded neural models, set `OPSRAG_EMBEDDER_PATH` and `OPSRAG_RERANKER_PATH` to directories containing the pinned checkpoints. Only use matching model files for comparable results.

### Container and API

The default Docker target provides all four live retrieval modes. The offline target bundles the corpus and recorded benchmark without ML dependencies. The full model cache is persisted by the named volume below.

```sh
docker build -t ops-rag-neural .
docker run --rm -p 127.0.0.1:8080:8080 \
  -v ops-rag-models:/home/ops/.cache/huggingface ops-rag-neural
```

```sh
curl -sS http://127.0.0.1:8080/api/ask -H 'Content-Type: application/json' \
  -d '{"question":"How do I handle provider HTTP 429?","mode":"bm25","as_of":"2026-03-01"}'
```

`GET /api/config` lists live modes. `GET /api/benchmark` returns the recorded report. A request in `compare` mode returns each enabled ranking and answer separately, because raw scores across modes have different meanings.
