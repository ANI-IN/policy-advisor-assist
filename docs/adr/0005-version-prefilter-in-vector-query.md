# ADR 0005: Version filtering happens inside the vector query, not on the top-k results

- Status: accepted
- Section: 3, RAG and vector databases
- Code: `src/policy_advisor/retrieval/filters.py`, `src/policy_advisor/retrieval/pipeline.py`

## Context

Each plan has two or three wording versions, and most clauses change little between them. For a question about a policy on a date, only the version in force at the start of that policy term may be cited. Clauses are indexed with insurer, plan, version, `effective_from` and `effective_to` as payload, and the section 1 resolver gives the version in force for `as_of`.

## Options

| Option | What it gives | What it costs |
|---|---|---|
| No filter | The simplest query. | Near-identical clauses from other versions are retrieved and cited. The advisor can quote a clause that was not in force. |
| Post-filter the top k | Wrong-version citations stop. | Near-identical clauses from other versions fill the top k before the filter runs, so the right clause is often pushed out and dropped with them. Recall falls and some answers become "insufficient information". It looks like a fix. |
| Pre-filter inside the vector query | The search only ever sees the in-force version; citations are valid and recall is kept. | Retrieval depends on the resolver, and the payload must carry the version and dates for every chunk. |

## Decision

The in-force version is resolved first, and the filter on it is passed into the vector query, so ranking happens only among in-force clauses.

## Consequences

- Retrieval for a policy question always needs an `as_of` date; the MCP tool description says which date and why.
- A question about a plan rather than a policy carries the plan and a date; the filter uses the version of that plan in force on that date.

## Evidence in the lab

Citation validity and recall at 5 on the version test set for no filter, post-filter and pre-filter, side by side, computed in `rag_lab.ipynb` section 4 and by `make evals`. The figures come from the completed notebook on the data bundle and are filled in at the build sync.
