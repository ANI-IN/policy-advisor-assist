# Section 3 offline evaluation

Generated 2026-12-03T23:49:28+00:00 by `python -m evals.run` on Windows AMD64, Python 3.12.10.
Offline: cached embeddings and reranker scores, the extractive answerer, no key.

## Slide entries (facilitator reference)

| # | Metric | Value | Source |
|---|---|---|---|
| 13 | Recall at 5, gold, fixed-size chunks | 0.9127 | build |
| 14 | Recall at 5, gold, clause-aware chunks | 0.9147 | build |
| 15 | MRR, gold, Dense only | 0.7953 | build |
| 16 | p95 retrieval latency (ms), Dense only | 117.68 | build machine; the deck cell is measured at the dry-run |
| 17 | MRR, gold, BM25 only | 0.8007 | build |
| 18 | p95 retrieval latency (ms), BM25 only | 10.68 | build machine; the deck cell is measured at the dry-run |
| 19 | MRR, gold, Hybrid (RRF) | 0.7931 | build |
| 20 | p95 retrieval latency (ms), Hybrid (RRF) | 144.18 | build machine; the deck cell is measured at the dry-run |
| 21 | MRR, gold, Rerank top 20 | 0.9024 | build |
| 22 | p95 retrieval latency (ms), Rerank top 20 | 3421.04 | build machine; the deck cell is measured at the dry-run |
| 23 | MRR, gold, Rerank top 50 | 0.9002 | build |
| 24 | p95 retrieval latency (ms), Rerank top 50 | 7942.2 | build machine; the deck cell is measured at the dry-run |
| 25 | Citation validity, version set, No filter | 0.2833 | build |
| 26 | Recall at 5, version set, No filter | 1.0 | build |
| 27 | Citation validity, version set, Post-filter the top 5 | 1.0 | build |
| 28 | Recall at 5, version set, Post-filter the top 5 | 1.0 | build |
| 29 | Citation validity, version set, Pre-filter in the vector query | 1.0 | build |
| 30 | Recall at 5, version set, Pre-filter in the vector query | 1.0 | build |
| 31 | Recall at 1, gold, final | 0.7857 | build |
| 32 | Recall at 3, gold, final | 0.9464 | build |
| 33 | Recall at 5, gold, final | 0.9821 | build |
| 34 | Recall at 10, gold, final | 1.0 | build |
| 35 | Precision at 1, gold, final | 0.8571 | build |
| 36 | Precision at 3, gold, final | 0.3571 | build |
| 37 | Precision at 5, gold, final | 0.2262 | build |
| 38 | Precision at 10, gold, final | 0.1179 | build |
| 39 | MRR, gold, final | 0.9131 | build |
| 40 | Citation validity, gold, final | 1.0 | build |
| 41 | Misses: Chunk boundary | 0 | build |
| 42 | Misses: Vocabulary mismatch (codes, abbreviations) | 1 | build |
| 43 | Misses: Wrong version | 0 | build |
| 44 | Misses: Ranked too low (below k) | 0 | build |
| 45 | Misses: Needs more than one clause | 3 | build |
| 46 | Recall at 5, gold, final | 0.9821 | build |
| 47 | MRR, gold, final | 0.9131 | build |
| 48 | Recall at 5, holdout, single run | 1.0 | build |
| 49 | MRR, holdout, single run | 1.0 | build |
| 50 | Recall at 5 bootstrap interval, 15-question sample | {"sample_size": 15, "recall@5": 1.0, "interval_95": [1.0, 1.0], "width": 0.0} | build |
| 51 | Recall at 5 bootstrap interval, 60-question sample | {"sample_size": 60, "recall@5": 0.9806, "interval_95": [0.9556, 1.0], "width": 0.0444} | build |
| 78 | ADR 0005: recall at 5 and citation validity, post-filter against pre-filter | {"post": {"recall@5": 1.0, "validity": 1.0}, "pre": {"recall@5": 1.0, "validity": 1.0}} | build |
| 79 | ADR 0006: MRR gain of rerank top 20 over hybrid, and the reranker stage's own p95 | {"mrr_gain": 0.1093, "rerank_stage_p50_ms": 1344.5, "rerank_stage_p95_ms": 3312.62} | MRR: build. Stage latency: build machine, ONNX Runtime on CPU; the deck cell is measured at the dry-run |

## Every configuration

| Set | Config | R@1 | R@3 | R@5 | R@10 | P@5 | MRR | Citation validity | Answered | Faithfulness (offline) | Misses |
|---|---|---|---|---|---|---|---|---|---|---|---|
| gold | chunk-fixed | 0.4226 | 0.7321 | 0.9127 | 0.9841 | 0.2071 | 0.6361 | 1.0 | 81/84 | 1.0 | chunk_boundary 5, needs_more_than_one_clause 3, ranked_too_low 3 |
| gold | chunk-clause | 0.631 | 0.8571 | 0.9147 | 0.9742 | 0.2095 | 0.7953 | 1.0 | 80/84 | 1.0 | needs_more_than_one_clause 4, ranked_too_low 5 |
| gold | dense | 0.631 | 0.8571 | 0.9147 | 0.9742 | 0.2095 | 0.7953 | 1.0 | 80/84 | 1.0 | needs_more_than_one_clause 4, ranked_too_low 5 |
| gold | bm25 | 0.6607 | 0.8155 | 0.8512 | 0.9286 | 0.2 | 0.8007 | 1.0 | 79/84 | 1.0 | needs_more_than_one_clause 3, ranked_too_low 3, vocabulary_mismatch 9 |
| gold | hybrid | 0.6369 | 0.8552 | 0.9107 | 0.9762 | 0.2143 | 0.7931 | 1.0 | 81/84 | 1.0 | needs_more_than_one_clause 4, vocabulary_mismatch 5 |
| gold | rerank-20 | 0.7857 | 0.9107 | 0.9464 | 0.9762 | 0.219 | 0.9024 | 1.0 | 79/84 | 1.0 | needs_more_than_one_clause 3, vocabulary_mismatch 4 |
| gold | rerank-50 | 0.7857 | 0.8988 | 0.9464 | 0.9643 | 0.219 | 0.9002 | 1.0 | 79/84 | 1.0 | needs_more_than_one_clause 3, vocabulary_mismatch 4 |
| gold | final | 0.7857 | 0.9464 | 0.9821 | 1.0 | 0.2262 | 0.9131 | 1.0 | 79/84 | 1.0 | needs_more_than_one_clause 3, vocabulary_mismatch 1 |
| gold | dense+qt | 0.6786 | 0.875 | 0.9147 | 0.9742 | 0.2095 | 0.8211 | 1.0 | 80/84 | 1.0 | needs_more_than_one_clause 4, ranked_too_low 5 |
| gold | bm25+qt | 0.7202 | 0.8869 | 0.9226 | 0.9643 | 0.2143 | 0.8631 | 1.0 | 79/84 | 1.0 | needs_more_than_one_clause 3, vocabulary_mismatch 6 |
| gold | hybrid+qt | 0.7202 | 0.9028 | 0.9345 | 1.0 | 0.219 | 0.8591 | 1.0 | 82/84 | 1.0 | needs_more_than_one_clause 4, vocabulary_mismatch 3 |
| gold | final-no-qt | 0.7857 | 0.9107 | 0.9464 | 0.9762 | 0.219 | 0.9024 | 1.0 | 79/84 | 1.0 | needs_more_than_one_clause 3, vocabulary_mismatch 4 |
| version | filter-none | 0.3 | 0.6 | 1.0 | 1.0 | 0.2 | 0.525 | 0.2833 | 20/20 | 1.0 | none |
| version | filter-post | 1.0 | 1.0 | 1.0 | 1.0 | 0.2 | 1.0 | 1.0 | 20/20 | 1.0 | none |
| version | filter-pre | 1.0 | 1.0 | 1.0 | 1.0 | 0.2 | 1.0 | 1.0 | 20/20 | 1.0 | none |
| holdout | final | 0.9048 | 1.0 | 1.0 | 1.0 | 0.2571 | 1.0 | 1.0 | 21/21 | 1.0 | none |

## Version filter by k (version set, final pipeline)

| Filter | k | Recall at k | Citation validity |
|---|---|---|---|
| none | 1 | 0.3 | 0.3 |
| none | 3 | 0.6 | 0.2586 |
| none | 5 | 1.0 | 0.2833 |
| post | 1 | 0.3 | 1.0 |
| post | 3 | 0.6 | 1.0 |
| post | 5 | 1.0 | 1.0 |
| pre | 1 | 1.0 | 1.0 |
| pre | 3 | 1.0 | 1.0 |
| pre | 5 | 1.0 | 1.0 |

## Latency (build machine, caches bypassed)

Runtime: fastembed on ONNX Runtime, CPU only (CPUExecutionProvider), one process.

| Config | Stage | p50 ms | p95 ms | n |
|---|---|---|---|---|
| dense | total | 53.47 | 117.68 | 420 |
| dense | embed_query | 18.86 | 87.1 | 420 |
| dense | dense | 23.83 | 73.33 | 420 |
| bm25 | total | 1.9 | 10.68 | 420 |
| bm25 | bm25 | 1.43 | 6.05 | 420 |
| hybrid | total | 63.77 | 144.18 | 420 |
| hybrid | embed_query | 23.88 | 95.79 | 420 |
| hybrid | dense | 22.45 | 78.07 | 420 |
| hybrid | bm25 | 1.44 | 5.57 | 420 |
| hybrid | fuse | 0.17 | 0.33 | 420 |
| rerank-20 | total | 1401.38 | 3421.04 | 420 |
| rerank-20 | embed_query | 23.94 | 79.03 | 420 |
| rerank-20 | dense | 20.69 | 77.3 | 420 |
| rerank-20 | bm25 | 1.49 | 7.6 | 420 |
| rerank-20 | fuse | 0.17 | 0.38 | 420 |
| rerank-20 | rerank | 1344.5 | 3312.62 | 420 |
| rerank-50 | total | 4004.56 | 7942.2 | 420 |
| rerank-50 | embed_query | 19.18 | 77.75 | 420 |
| rerank-50 | dense | 25.79 | 78.33 | 420 |
| rerank-50 | bm25 | 1.44 | 11.41 | 420 |
| rerank-50 | fuse | 0.31 | 0.77 | 420 |
| rerank-50 | rerank | 3942.09 | 7888.75 | 420 |

## Bootstrap (recall at 5, final, gold)

| Sample | Recall at 5 | 95% interval | Width |
|---|---|---|---|
| 15 | 1.0 | [1.0, 1.0] | 0.0 |
| 60 | 0.9806 | [0.9556, 1.0] | 0.0444 |
| 84 | 0.9821 | [0.9623, 0.996] | 0.0337 |

## Remaining gold misses, final pipeline

| Question | Cause | Evidence |
|---|---|---|
| G-074 | Needs more than one clause | found 2 of 3 clauses in the top 5; ALD-BAS-5.2 at rank 8 |
| G-078 | Needs more than one clause | found 2 of 3 clauses in the top 5; ALD-PLS-5.2 at rank 8 |
| G-082 | Needs more than one clause | found 2 of 3 clauses in the top 5; TEK-FAM-5.2 at rank 7 |
| G-083 | Vocabulary mismatch (codes, abbreviations) | TEK-FAM-2.3 shares no content word with the question |

## Timings

- index_build_s: 0.41
- embedding_cache: 514 hits, 0 computed
- eval_gold_chunk-fixed_s: 1.36
- eval_gold_chunk-clause_s: 1.48
- eval_gold_dense_s: 1.59
- eval_gold_bm25_s: 0.36
- eval_gold_hybrid_s: 1.74
- eval_gold_rerank-20_s: 2.33
- eval_gold_rerank-50_s: 2.6
- eval_gold_final_s: 2.22
- eval_gold_dense+qt_s: 1.84
- eval_gold_bm25+qt_s: 0.34
- eval_gold_hybrid+qt_s: 2.14
- eval_gold_final-no-qt_s: 2.16
- eval_version_filter-none_s: 0.52
- eval_version_filter-post_s: 0.51
- eval_version_filter-pre_s: 0.56
- eval_holdout_final_s: 0.55
- total_s: 2737.72

## Faithfulness

- offline support check: 1.0
- model judge: not run: needs OPENAI_API_KEY or ANTHROPIC_API_KEY and --judge

## Hybrid by query type (gold set)

Rule: identifier: the question contains a clause or exclusion code (Excl<n>, Code <n>, Clause <n>, a clause number such as 5.2, or a clause id such as ALD-BAS-3.2); abbreviation: otherwise, it contains a capitalised abbreviation of 2 to 5 letters (ICU, IVF); paraphrase: everything else.

| Query type | Questions | Config | Recall at 5 | MRR |
|---|---|---|---|---|
| identifier | 3 | dense | 0.6667 | 0.181 |
| identifier | 3 | bm25 | 1.0 | 1.0 |
| identifier | 3 | hybrid | 1.0 | 0.7778 |
| abbreviation | 6 | dense | 1.0 | 1.0 |
| abbreviation | 6 | bm25 | 0.0 | 0.0 |
| abbreviation | 6 | hybrid | 0.1667 | 0.1167 |
| paraphrase | 75 | dense | 0.9178 | 0.8035 |
| paraphrase | 75 | bm25 | 0.9133 | 0.8568 |
| paraphrase | 75 | hybrid | 0.9667 | 0.8478 |

| Query type | RRF MRR minus best single | RRF R@5 minus best single | RRF helps |
|---|---|---|---|
| identifier | -0.2222 | 0.0 | no |
| abbreviation | -0.8833 | -0.8333 | no |
| paraphrase | -0.009 | 0.0489 | yes |

## Miss taxonomy across configurations

| Config | Set | k | Misses | Chunk boundary | Vocabulary mismatch (codes, abbreviations) | Wrong version | Ranked too low (below k) | Needs more than one clause |
|---|---|---|---|---|---|---|---|---|
| chunk-fixed (dense, fixed-size chunks) | gold | 5 | 11 | 5 (G-036) | 0 | 0 | 3 (G-022) | 3 (G-010) |
| dense | gold | 5 | 9 | 0 | 0 | 0 | 5 (G-013) | 4 (G-010) |
| bm25 | gold | 5 | 15 | 0 | 9 (G-007) | 0 | 3 (G-016) | 3 (G-074) |
| hybrid | gold | 5 | 9 | 0 | 5 (G-007) | 0 | 0 | 4 (G-058) |
| final without query expansion | gold | 5 | 7 | 0 | 4 (G-007) | 0 | 0 | 3 (G-074) |
| final | gold | 5 | 4 | 0 | 1 (G-083) | 0 | 0 | 3 (G-074) |
| filter-none (unfiltered, final pipeline) | version | 1 | 14 | 0 | 0 | 11 (V-001) | 3 (V-003) | 0 |
| filter-none (unfiltered, final pipeline) | version | 3 | 8 | 0 | 0 | 8 (V-001) | 0 | 0 |
| filter-none (unfiltered, final pipeline) | version | 5 | 0 | 0 | 0 | 0 | 0 | 0 |
| filter-pre (final) | version | 1 | 0 | 0 | 0 | 0 | 0 | 0 |

Example evidence, first question per cause:

- chunk-fixed (dense, fixed-size chunks) (k=5), Chunk boundary: G-036, fixed-500/ALD-PLS@v2/base/011 holds 33% of ALD-PLS-4.5
- chunk-fixed (dense, fixed-size chunks) (k=5), Ranked too low (below k): G-022, ALD-BAS-6.1 at rank 6
- chunk-fixed (dense, fixed-size chunks) (k=5), Needs more than one clause: G-010, found 1 of 2 clauses in the top 5; ALD-BAS-1.2 at rank 8
- dense (k=5), Ranked too low (below k): G-013, ALD-BAS-4.12 at rank 7
- dense (k=5), Needs more than one clause: G-010, found 1 of 2 clauses in the top 5; ALD-BAS-1.2 at rank 8
- bm25 (k=5), Vocabulary mismatch (codes, abbreviations): G-007, ALD-BAS-5.2 shares no content word with the question
- bm25 (k=5), Ranked too low (below k): G-016, ALD-BAS-6.4 at rank 7
- bm25 (k=5), Needs more than one clause: G-074, found 1 of 3 clauses in the top 5; ALD-BAS-3.1 at rank 8, ALD-BAS-3.1.1 at rank 8
- hybrid (k=5), Vocabulary mismatch (codes, abbreviations): G-007, ALD-BAS-5.2 shares no content word with the question
- hybrid (k=5), Needs more than one clause: G-058, found 1 of 2 clauses in the top 5; TEK-FAM-1.2 at rank 8
- final without query expansion (k=5), Vocabulary mismatch (codes, abbreviations): G-007, ALD-BAS-5.2 shares no content word with the question
- final without query expansion (k=5), Needs more than one clause: G-074, found 2 of 3 clauses in the top 5; ALD-BAS-5.2 at rank 8
- final (k=5), Vocabulary mismatch (codes, abbreviations): G-083, TEK-FAM-2.3 shares no content word with the question
- final (k=5), Needs more than one clause: G-074, found 2 of 3 clauses in the top 5; ALD-BAS-5.2 at rank 8
- filter-none (unfiltered, final pipeline) (k=1), Wrong version: V-001, clause-aware/ALD-BAS@v2/END-ALD-BAS-2024-02/5.4 holds ALD-BAS-5.4 from ALD-BAS@v2 (END-ALD-BAS-2024-02), not in force
- filter-none (unfiltered, final pipeline) (k=1), Ranked too low (below k): V-003, TEK-FAM-5.5 at rank 3
- filter-none (unfiltered, final pipeline) (k=3), Wrong version: V-001, clause-aware/ALD-BAS@v2/END-ALD-BAS-2024-02/5.4 holds ALD-BAS-5.4 from ALD-BAS@v2 (END-ALD-BAS-2024-02), not in force

## Query transformation: expansion off and on (gold set)

| Config | Query type | Questions | R@5 off | R@5 on | MRR off | MRR on |
|---|---|---|---|---|---|---|
| dense | all | 84 | 0.9147 | 0.9147 | 0.7953 | 0.8211 |
| dense | identifier | 3 | 0.6667 | 0.6667 | 0.181 | 0.181 |
| dense | abbreviation | 6 | 1.0 | 1.0 | 1.0 | 1.0 |
| dense | paraphrase | 75 | 0.9178 | 0.9178 | 0.8035 | 0.8323 |
| bm25 | all | 84 | 0.8512 | 0.9226 | 0.8007 | 0.8631 |
| bm25 | identifier | 3 | 1.0 | 1.0 | 1.0 | 1.0 |
| bm25 | abbreviation | 6 | 0.0 | 0.5 | 0.0 | 0.5 |
| bm25 | paraphrase | 75 | 0.9133 | 0.9533 | 0.8568 | 0.8867 |
| hybrid | all | 84 | 0.9107 | 0.9345 | 0.7931 | 0.8591 |
| hybrid | identifier | 3 | 1.0 | 1.0 | 0.7778 | 0.7778 |
| hybrid | abbreviation | 6 | 0.1667 | 0.5 | 0.1167 | 0.5833 |
| hybrid | paraphrase | 75 | 0.9667 | 0.9667 | 0.8478 | 0.8844 |
| final | all | 84 | 0.9464 | 0.9821 | 0.9024 | 0.9131 |
| final | identifier | 3 | 1.0 | 1.0 | 1.0 | 1.0 |
| final | abbreviation | 6 | 0.5 | 1.0 | 0.1611 | 0.3111 |
| final | paraphrase | 75 | 0.98 | 0.98 | 0.9578 | 0.9578 |

## Query extraction (policy id, date, plan) against the question fields

| Set | Questions | Policy id | Date | Plan | Expanded |
|---|---|---|---|---|---|
| gold | 84 | 84 | 84 | 84 | 12 |
| holdout | 21 | 21 | 21 | 21 | 0 |
| version | 20 | 20 | 20 | 20 | 0 |

## Paired bootstrap of per-question differences (gold set)

| Baseline | Candidate | Metric | Mean difference | 95% interval | Excludes 0 | Better / worse |
|---|---|---|---|---|---|---|
| hybrid | rerank-20 | MRR | 0.1093 | [0.0645, 0.1595] | yes | 20 / 1 |
| hybrid | rerank-20 | recall@5 | 0.0357 | [-0.0139, 0.0873] | no | 7 / 2 |
| final-no-qt | final | MRR | 0.0107 | [0.0, 0.0242] | no | 3 / 0 |
| final-no-qt | final | recall@5 | 0.0357 | [0.0, 0.0833] | no | 3 / 0 |

## ADR 0005: recall at k by filter (version set)

| Filter | Recall at 1 | Recall at 3 | Recall at 5 |
|---|---|---|---|
| none | 0.3 | 0.6 | 1.0 |
| post | 0.3 | 0.6 | 1.0 |
| pre | 1.0 | 1.0 | 1.0 |
