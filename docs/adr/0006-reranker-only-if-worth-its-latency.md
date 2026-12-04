# ADR 0006: A reranker is used only if its quality gain is worth its latency

- Status: accepted
- Section: 3, RAG and vector databases
- Code: `src/policy_advisor/retrieval/rerank.py`, settings `PA_RERANKER_MODEL`

## Context

Hybrid retrieval (dense plus BM25, fused with reciprocal rank fusion) returns a ranked list. A cross-encoder reranker reads each query and candidate pair and can reorder the list, which mainly moves MRR (how high the first relevant clause sits). It runs locally (`Xenova/ms-marco-MiniLM-L-6-v2` through fastembed), so it adds CPU time per request but no API key or network call.

## Options

| Option | What it gives | What it costs |
|---|---|---|
| No reranker | Lowest latency; fewer moving parts. | Ranking quality is whatever fusion gives. |
| Cross-encoder on the top 20 | Most of the ordering gain for a bounded cost. | Added latency on every question, roughly in proportion to the candidates scored. |
| Cross-encoder on the top 50 | Can recover relevant clauses ranked 21 to 50. | More latency again; the gain over the top 20 may be small. |

## Decision

Measure before choosing. The rule written for this service: use the reranker only when its MRR gain on the gold set is clear and the added p95 latency keeps `POST /advisor/ask` inside its budget. Each learner records MRR and p95 for every setup in the notebook and writes their own decision with the numbers.

## Consequences

- The reranker is a setting, not a code change, so the decision can be revisited when the corpus or the hardware changes.
- Precision at k is reported, not gated: most questions have one or two relevant clauses, so precision at 5 cannot exceed 0.2 or 0.4.

## Evidence in the lab

MRR on the gold set and p95 retrieval latency for dense only, BM25 only, hybrid, rerank top 20 and rerank top 50, from `rag_lab.ipynb` section 2 and `make evals`. The build run (`evals/results/offline.md`) gives MRR 0.7931 for hybrid, 0.9024 for rerank top 20 and 0.9002 for rerank top 50. On the build machine (CPU, caches bypassed) the reranker stage's p95 was 3,313 ms for the top 20 and 7,889 ms for the top 50, against a hybrid p95 of 144 ms for the whole retrieval. The latency figures for the deck are measured at the dry-run on the hardware the class uses.
