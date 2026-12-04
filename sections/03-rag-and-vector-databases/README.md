# Section 3: RAG and vector databases

One question: did retrieval find the clause that was in force?

You build the retrieval behind the advisor in a Colab notebook: chunk the wordings by clause, fuse dense and keyword search, filter by the wording version in force, rerank, answer with citations, and measure each step on a gold question set.

## Demos

| Demo | Command | What to watch for |
|---|---|---|
| Without the version filter, out-of-force wordings get cited | `make demo SECTION=03 NAME=no-version-filter` | The version-filter gate prints `BLOCK`: the draft answers cite clauses from wording versions that were not in force on the date. The fix filters inside the vector query, by the version in force, before ranking. |

Run it from the repository root. Without make: `uv run --frozen python scripts/workspace.py demo 03 no-version-filter`.

## Your turn

The lab is the notebook [`rag_lab.ipynb`](rag_lab.ipynb). Open it in Colab:

`https://colab.research.google.com/github/ANI-IN/policy-advisor-assist/blob/main/sections/03-rag-and-vector-databases/rag_lab.ipynb`

It loads the data bundle `rag_lab_bundle.zip` from the repository's `day1-v1` release: the synthetic clause corpus, both chunkings, cached embeddings and reranker scores, the gold, holdout and version test sets, and the `policy_advisor` package as a small wheel. Qdrant runs in memory inside the notebook, so it needs no access to the repository.

Embeddings (`BAAI/bge-small-en-v1.5`) and the cross-encoder reranker run locally on CPU through fastembed and ONNX, with no key. The answer model and the faithfulness judge use the live provider when a key is set.

### Before you start

1. Open the notebook in Colab and save a copy to your Drive.
2. Click the key icon (Secrets) in the left sidebar and choose **Add new secret**. Add your model key (`OPENAI_API_KEY` or `ANTHROPIC_API_KEY`) and `LANGSMITH_API_KEY`, and switch on **Notebook access** for each. If setup 2 reports that your key cannot use the default model, add `PA_LLM_MODEL` with one of the models it lists. The notebook reads them with `google.colab.userdata.get`. Never paste a key into a cell. If no model key is found, setup 2 asks for one in a hidden prompt and keeps it in the session's memory only. Setup 2 prints the provider and model it will call; steps 2.4 and 2.7 answer with it and step 2.8 uses it as the faithfulness judge. With `LANGSMITH_API_KEY` set (and optionally `LANGSMITH_PROJECT`, default `acceler-day1-rag-lab`), step 2.4 sends a trace of the retrieval and the model answer to LangSmith.
3. Run the setup cells. Colab downloads the bundle and the models on the first run.

Without a model key, retrieval metrics are still computed locally and LangSmith logging is skipped; faithfulness shows "needs key".

The notebook follows the RAG pipeline in two phases, and its headings use the same step numbers. You write four functions: `clause_aware_chunks` (step 1.2), `reciprocal_rank_fusion` (step 2.3), `version_filter` (step 2.4) and `rerank_top_n` (step 2.5).

### The metrics

- Recall at k: of the clauses that answer the question, the share in the top k.
- Precision at k: of the top k, the share that are relevant. With one to three relevant clauses per question it has a low ceiling, so it is reported, not gated.
- MRR: the mean of 1 divided by the rank of the first relevant clause.
- Citation validity: every cited clause was retrieved and was in force on `as_of`.
- Faithfulness: an LLM judge checks each statement is supported by a cited clause.

### 1. Phase 1, steps 1.1 to 1.7: load, chunk, index, measure

1. Step 1.2: run the failure cell, fixed-size chunking on the clause corpus. Find the chunk that ends partway into an exception, and the answer it causes.
2. Complete `clause_aware_chunks`.
3. Steps 1.3 to 1.6: run the metadata, embedding, Qdrant and BM25 cells.
4. Step 1.7: measure recall at 5 and MRR for both chunkers.

Done when your notebook shows recall at 5 and MRR for both chunkers and the exception is in the same chunk as its exclusion. Look at which metric moved, and why.

<details>
<summary>Hints</summary>

- Clauses are a tree. An exception is a child of its exclusion; keep them together.

</details>

### 2. Phase 2, steps 2.1 to 2.3: query understanding, embedding, retrieval and fusion

1. Steps 2.1 and 2.2: read how the question is expanded from the wordings' own words and how the policy id and date are extracted, then embedded with the same local model as the index.
2. Step 2.3: run dense retrieval alone and BM25 alone. Note the query by exclusion code that dense search misses, and the abbreviation questions that BM25 misses without expansion.
3. Write `reciprocal_rank_fusion` (k = 60, the repository's value), then run its test.
4. Compare fusion with each single method per query type, not only overall. Fusion is not automatically better.

Done when the RRF test passes and you have MRR per query type for dense, BM25 and fusion.

<details>
<summary>Hints</summary>

- The RRF score for a document is the sum over result lists of 1 divided by (k plus its rank), with ranks starting at 1.

</details>

### 3. Phase 2, step 2.4: version filter, pre against post

1. Ask the planted question for policy P-2207. Look at the citations.
2. Open the LangSmith trace (without a key, the notebook prints the retrieved chunks). Read the chunks and their payload: insurer, plan, version, endorsement_id, superseded_by, effective dates, clause_id.
3. First fix: drop wrong-version results from the top k (post-filter). Rerun the version test set. Write down citation validity and recall at 1, 3 and 5.
4. Complete `version_filter`: resolve the in-force version for `as_of` with the Section 1 resolver and filter inside the vector query. Rerun.

Done when you have citation validity and recall at 1, 3 and 5 for no filter, post-filter and pre-filter side by side.

<details>
<summary>Hints</summary>

- Recall credits only clauses that could be cited, so the post-filter's recall equals no filter's. What the post-filter buys is citation validity.
- Look at the top 10 before filtering. What filled the top 3?
- Compare the setups at small k. Filter on the in-force version, not the latest version.

</details>

### 4. Phase 2, steps 2.5 to 2.7: reranking, context and generation with citations

1. Step 2.5: write `rerank_top_n`, then run it on the fused top 20 and the top 50. Record MRR for both, and the latency your runtime measures.
2. Read the paired bootstrap for the top 20 against hybrid: each question is compared with itself, so an interval that excludes zero is evidence.
3. Write your ADR 0006 decision rule in one sentence: the MRR gain that would justify the added latency.
4. Steps 2.6 and 2.7: the top chunks become numbered passages; the model answers from them, and a citation is kept only if its clause was retrieved and is in force.

Done when you have MRR for both rerank setups and your ADR 0006 rule.

### 5. Phase 2, step 2.8: evaluation, holdout and trade-offs

1. Run the experiments over the gold set on the final pipeline: recall and precision at k = 1, 3, 5 and 10, MRR and citation validity. Compare them side by side in LangSmith, or in the notebook table without a key.
2. Run the failure classifier on every remaining miss. The five causes: chunk boundary; vocabulary mismatch; wrong version; ranked too low; question needs more than one clause. Read three of its labels against the trace before you trust the counts.
3. Pick your largest bucket and write the next change you would make.
4. Run the holdout set once and put gold and holdout scores side by side. A perfect score on a small holdout says little on its own.
5. Decide which metric you would gate on, and which k you would choose given the tokens and cost each extra chunk adds.

Done when you have an experiment table, a failure table and your next change written down.

### If you fall behind or Colab is blocked

The completed notebook, [`rag_lab_completed.ipynb`](rag_lab_completed.ipynb), has every exercise filled in. Use it for the step you missed, then carry on.

If Colab is blocked, run the same notebook locally: open it in VS Code (or any Jupyter front end) with the repository's `.venv` as the kernel. It finds the repository and needs no bundle. `make lab SECTION=03` also builds a workspace where the four functions in `src/policy_advisor/retrieval/` are stubs and their tests skip until you write them.

## Recap

- Chunk by the structure of the document: an exception belongs with its exclusion.
- Dense and keyword search miss different questions; fusion combines them but is not automatically better.
- Filter by the version in force inside the vector query, before ranking (ADR 0005).
- A reranker earns its place only if its gain is worth its latency (ADR 0006).
- Measure on a gold set, classify the misses, and check a holdout before you trust a score.

The functions you completed are the same functions in `src/policy_advisor/retrieval/`, behind `/advisor/ask` and the MCP `search_clauses` tool.

## Next

[Section 4: AI-written code evaluation](../04-ai-written-code-evaluation/)
