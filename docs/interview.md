# Ops RAG in an interview

**Opening:** “I built an investigation desk for on-call engineers. The same question can have different correct answers depending on which runbook was in force, so version selection happens before retrieval.”

Open the checkout example and follow its citation. Switch to March and show the changed threshold and worker count. Ask for the 429 escalation number to distinguish a closely related passage from evidence that actually answers the question. Then open the benchmark and inspect one disagreement between retrievers.

Expect three follow-ups:

- **How did you compare retrievers fairly?** Each mode saw the same document versions, query and final context budget. Only retrieval varied. The same local LLM selected one passage or abstained, and I measured ranking and answer quality separately.
- **What does reranking add?** The bi-encoder embeds each passage independently, which lets me search quickly. The cross-encoder reads a question and passage jointly on a bounded candidate set, trading latency for rank quality. If candidate generation misses a passage, reranking cannot recover it.
- **How do you know the answer is grounded?** The model can choose a supplied passage. The application reconstructs the exact citation and checks version eligibility. For evaluation, annotated passage IDs measure whether an exact quote also answers the question.

Explain one miss in the benchmark. The ability to read a failed example and decide whether the issue is retrieval or evidence selection is part of the demonstration.

## CV copy

> Built Ops RAG, a version-aware runbook assistant with exact line citations and a reproducible benchmark of BM25, dense, hybrid and cross-encoder reranking. Hybrid answered 43/44 answerable questions and abstained on 9/9 unsupported questions on a 53-case synthetic holdout.

## A result worth discussing

Reranking raised Hit@1 from 84.1% to 93.2% over hybrid, while retrieval p95 went from 6.63 ms to 161.20 ms. Hybrid with the same LLM answered 43 of 44 answerable questions. Rerank answered 42 and cited a Redis paragraph on one unsupported command question. Show that actual case and explain why ranking quality and answer quality are separate release signals.
