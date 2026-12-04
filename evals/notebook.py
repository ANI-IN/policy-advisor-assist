# ruff: noqa: E501 (the cell sources below are notebook code, kept as written)
"""Generate the RAG lab notebooks (``make notebooks``).

    uv run --frozen python -m evals.notebook [--colab-dir ../colab]

Writes ``sections/03-rag-and-vector-databases/rag_lab.ipynb`` (learner: the four exercise cells
are stubs) and ``rag_lab_completed.ipynb`` next to it (the repository's own implementations), and the same two
files to ``--colab-dir`` when given. Both notebooks run in the repository (they find it from
the working directory) or in Colab from the data bundle, so the repository copies and the
Colab copies are the same files. The exercise cells are cut from the source modules by
``evals/stubs.py``, so the notebook and the package cannot drift apart.

Two phases with numbered steps. Phase 1, offline indexing: 1.1 load the corpus, 1.2 chunking,
1.3 metadata, 1.4 embedding, 1.5 the vector database, 1.6 the lexical index, 1.7 measure the
chunkers. Phase 2, online retrieval and generation: 2.1 query understanding, 2.2 query
embedding, 2.3 retrieval, 2.4 the version filter, 2.5 reranking, 2.6 context assembly,
2.7 generation with citations, 2.8 evaluation.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

import nbformat
from nbformat.v4 import new_code_cell, new_markdown_cell, new_notebook

from evals.bundle import NAME as BUNDLE_NAME
from evals.bundle import REQUIREMENTS
from evals.stubs import EXERCISES, exercise_source, function_source

ROOT = Path(".")


def md(text: str) -> nbformat.NotebookNode:
    return new_markdown_cell(text.strip())


def code(text: str) -> nbformat.NotebookNode:
    return new_code_cell(text.strip())


def _exercise(step: str, completed: bool) -> nbformat.NotebookNode:
    exercise = next(e for e in EXERCISES if e.step == step)
    source = function_source(ROOT, exercise) if completed else exercise_source(ROOT, exercise)
    head = "# Completed version." if completed else "# Exercise: replace the raise with your code."
    return code(f"{head}\n{source}")


#: The course repository's release assets and Colab links (published by the course owner).
RELEASE_BASE = "https://github.com/ANI-IN/policy-advisor-assist/releases/download/day1-v1"
NOTEBOOK_DIR = "sections/03-rag-and-vector-databases"
COLAB_BASE = (
    "https://colab.research.google.com/github/ANI-IN/policy-advisor-assist/blob/main/"
    + NOTEBOOK_DIR
)
CODE_REPOSITORY = "https://github.com/ANI-IN/policy-advisor-assist"

SETUP_FETCH = r"""
# Setup 1 of 2: find the repository or the data bundle, then install the pinned packages.
import os
import zipfile
from pathlib import Path

BUNDLE = "__BUNDLE__"
# Where the bundle is published. RAG_LAB_BUNDLE_URL (environment or Colab secret) overrides it;
# a bundle file already next to the notebook is used as it is.
BUNDLE_URL = "__BUNDLE_URL__"
PINNED = __PINNED__


def find_repository():
    for folder in [Path.cwd(), *Path.cwd().parents]:
        if (folder / "src" / "policy_advisor").is_dir() and (folder / "corpus" / "out").is_dir():
            return folder
    return None


def secret(name):
    # An environment variable, or the Colab secret of that name (Secrets panel, notebook
    # access on). Keys are read here and never typed into a cell or printed.
    if os.environ.get(name):
        return os.environ[name]
    try:
        from google.colab import userdata

        value = userdata.get(name)
    except Exception:
        return None
    if value:
        os.environ[name] = value
    return value


SECRETS = (
    "OPENAI_API_KEY",
    "ANTHROPIC_API_KEY",
    "PA_LLM_PROVIDER",
    "PA_LLM_MODEL",
    "LANGSMITH_API_KEY",
    "LANGSMITH_PROJECT",
)
for name in SECRETS:
    secret(name)
found = [n for n in SECRETS if n.endswith("_KEY") and os.environ.get(n)]
print("keys found in Secrets or the environment:", found or "none yet (setup 2 asks for one)")


REPOSITORY = find_repository()
if REPOSITORY is not None:
    os.chdir(REPOSITORY)
    DATA = {
        "corpus": REPOSITORY / "corpus" / "out",
        "cache": REPOSITORY / "evals" / "cache",
        "chunks": None,
        "models": REPOSITORY / "var" / "models",
        "thresholds": REPOSITORY / "evals" / "thresholds.toml",
    }
    print(f"Repository mode: {REPOSITORY}. Packages come from the repository's .venv.")
else:
    if not Path(BUNDLE).exists():
        url = secret("RAG_LAB_BUNDLE_URL") or BUNDLE_URL
        if not url.startswith("https://"):
            raise ValueError("RAG_LAB_BUNDLE_URL must be an https:// link")
        print(f"Downloading the data bundle from {url} ...")
        !curl -fsSL -o {BUNDLE} "{url}"
        if not (Path(BUNDLE).exists() and zipfile.is_zipfile(BUNDLE)):
            print(f"The download failed; choose {BUNDLE} from your computer instead.")
            Path(BUNDLE).unlink(missing_ok=True)
            from google.colab import files  # choose rag_lab_bundle.zip from your computer

            uploaded = files.upload()
            name = next(n for n in uploaded if n.endswith(".zip"))
            Path(BUNDLE).write_bytes(uploaded[name])
    with zipfile.ZipFile(BUNDLE) as archive:
        archive.extractall(".")
    lab = Path("rag_lab")
    wheel = next((lab / "wheel").glob("*.whl"))
    %pip install -q {" ".join(PINNED)} openai==3.63.0 anthropic==2.17.0
    %pip install -q --no-deps --force-reinstall {wheel}
    DATA = {
        "corpus": lab / "corpus",
        "cache": lab / "cache",
        "chunks": lab / "chunks",
        "models": Path(os.environ.get("RAG_LAB_MODELS_DIR", str(lab / "models"))),
        "thresholds": lab / "thresholds.toml",
    }
    print(f"Bundle mode: data in {lab.resolve()}; installed {wheel.name} and {len(PINNED)} pins.")
"""

SETUP_LOAD = r'''
# Setup 2 of 2: imports, the corpus, the three question sets and a few helpers.
import json
import re
import time
from collections.abc import Hashable, Sequence
from dataclasses import replace__NOQA_2.5__
from datetime import date

from qdrant_client import models

from policy_advisor.advisor.evaluation import (
    bootstrap_samples,
    evaluate,
    latency_p95,
    paired_bootstrap,
)
from policy_advisor.advisor.gate import release_gate
from policy_advisor.advisor.llm import OfflineAnswerer, live_text_model
from policy_advisor.advisor.passages import passages_from_hits
from policy_advisor.advisor.prompts import ANSWER_SYSTEM_PROMPT, render_passages
from policy_advisor.domain.clauses import Clause, WordingVersion__NOQA_1.2__
from policy_advisor.retrieval.chunking import (
    BASE,
    Chunk,
    Segment,
    fixed_size_chunks,
    make_clause_chunk,__NOQA_1.2__
)
from policy_advisor.retrieval.config import CONFIGS, FINAL
from policy_advisor.retrieval.corpus import Corpus, Scope, load_questions
from policy_advisor.retrieval.dense import FILTER_FIELDS, point_id
from policy_advisor.retrieval.embeddings import QUERY
from policy_advisor.retrieval.failures import LABELS
from policy_advisor.retrieval.filters import _match, in_force__NOQA_2.4__
from policy_advisor.retrieval.lexical import tokenize
from policy_advisor.retrieval.metrics import held
from policy_advisor.retrieval.pipeline import BuildOptions, Components, Hit, build_retriever
from policy_advisor.retrieval.query import QueryTransformer
from policy_advisor.retrieval.rerank import Reranker
from policy_advisor.settings import Settings

corpus = Corpus.load(DATA["corpus"])
gold = load_questions(DATA["corpus"], "gold")
holdout = load_questions(DATA["corpus"], "holdout")
version_set = load_questions(DATA["corpus"], "version")
OPTIONS = BuildOptions(cache_dir=DATA["cache"], models_dir=DATA["models"], qdrant_path=":memory:")
RESULTS = {}  # every number this notebook measures, for the summary at the end


def attempt(label, fn):
    """Run ``fn``; if an exercise it needs is not written yet, say so and skip."""
    try:
        return fn()
    except NotImplementedError as error:
        print(f"{label}: skipped. {error} first.")
        return None


def expect(condition, message):
    """A lab check: stop with ``message`` when ``condition`` is false."""
    if not condition:
        raise AssertionError(message)


def show(rows, columns):
    widths = [max([len(str(c))] + [len(str(r.get(c, ""))) for r in rows]) for c in columns]
    print("  ".join(str(c).ljust(w) for c, w in zip(columns, widths, strict=True)))
    for row in rows:
        print("  ".join(str(row.get(c, "")).ljust(w) for c, w in zip(columns, widths, strict=True)))


def scored(result):
    return {
        "config": result.config.name,
        "R@5": round(result.recall(5), 4),
        "MRR": round(result.mrr, 4),
        "citation validity": (
            None if result.citation_validity is None else round(result.citation_validity, 4)
        ),
    }


print(f"{len(corpus.all_versions())} wording versions, {len(corpus.policies)} policies")
print(f"questions: gold {len(gold)}, holdout {len(holdout)}, version {len(version_set)}")

# The live model every answer and the faithfulness judge use. Keys come from Colab Secrets or
# the environment (setup 1), or from .env in the repository; without one, a hidden prompt asks.

def ask_for_key():
    """Ask once for a key in a hidden prompt; it stays in this session's memory only."""
    from getpass import getpass

    try:
        value = getpass("OpenAI or Anthropic API key (Enter to skip): ").strip()
    except Exception:  # no interactive prompt, for example a scheduled run
        return
    if value.startswith("sk-ant-"):
        os.environ["ANTHROPIC_API_KEY"] = value
    elif value:
        os.environ["OPENAI_API_KEY"] = value


def openai_models():
    """The chat model ids this OpenAI key can use, to choose a PA_LLM_MODEL from."""
    try:
        from openai import OpenAI

        ids = sorted(m.id for m in OpenAI().models.list() if m.id.startswith("gpt-"))
    except Exception:
        return []
    return ids


def checked_model(model):
    """One short real call, so a key that cannot use the model fails here, not in step 2.4."""
    started = time.perf_counter()
    try:
        reply = model.complete(
            'Reply with the JSON object {"ok": true} and nothing else.', "Return the JSON."
        )
    except Exception as error:
        kind = type(error).__name__
        print(f"The {model.provider} model {model.model} did not answer: {kind}.")
        print(str(error)[:300])
        if kind == "AuthenticationError":
            print("The provider rejected the key: check the value of the secret, then run setup 1")
            print("and 2 again.")
        elif kind in ("PermissionDeniedError", "NotFoundError"):
            available = openai_models() if model.provider == "openai" else []
            if available:
                print("Models this key can use:", ", ".join(available[:12]))
            print("Add the secret PA_LLM_MODEL with a model id your key can use, then run setup 1")
            print("and 2 again.")
        else:
            print("Run setup 2 again in a minute; if it fails again, check the provider's status.")
        print("Until then the answers use the offline fallback and the judge does not run.")
        return None
    seconds = time.perf_counter() - started
    print(f"Live model: {model.provider} {model.model} answered a test call in {seconds:.1f} s")
    print(f"(reply {reply.strip()[:40]!r}). Steps 2.4, 2.7 and 2.8 call it.")
    return model


if not Settings().configured_providers():
    ask_for_key()
LIVE = live_text_model(settings=Settings())
if LIVE is not None:
    LIVE = checked_model(LIVE)
else:
    print(
        "No model key. Click the key icon (Secrets) in the left sidebar, add OPENAI_API_KEY or\n"
        "ANTHROPIC_API_KEY with notebook access on, then run setup 1 and 2 again. Until then the\n"
        "answers use the offline fallback and the faithfulness judge does not run."
    )
'''

SHIPPED = r"""
# If step 1.2 is not done yet, the lab carries on with the clause-aware chunks shipped in the
# bundle, so every later step still runs. Your own chunker replaces them once it works.
def load_shipped_chunks():
    if DATA["chunks"] is None:
        return None
    shipped = {}
    for line in (DATA["chunks"] / "clause-aware.jsonl").read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        if row["endorsement_id"] != BASE:
            continue
        chunk = Chunk(
            chunk_id=row["chunk_id"],
            chunker=row["chunker"],
            text=row["text"],
            insurer=row["insurer"],
            plan=row["plan"],
            plan_name=row["plan_name"],
            version=row["version"],
            wording_id=row["wording_id"],
            effective_from=date.fromisoformat(row["effective_from"]),
            effective_to=date.fromisoformat(row["effective_to"]) if row["effective_to"] else None,
            endorsement_id=None,
            clause_id=row["clause_id"],
            title=row["title"],
            segments=tuple(Segment((s[0], s[1], s[2]), s[3], s[4], s[5]) for s in row["segments"]),
        )
        shipped.setdefault(chunk.wording_id, []).append(chunk)
    return shipped


SHIPPED_CHUNKS = load_shipped_chunks()


def shipped_clause_chunks(version):
    return list(SHIPPED_CHUNKS[version.wording_id])
"""

#: Imports the learner's exercise cells use before the learner has written them.
_EXERCISE_IMPORTS = ("1.2", "2.4", "2.5")


def setup_load(completed: bool) -> str:
    """The learner's exercise cells do not use some imports yet; say so instead of failing lint."""
    source = SETUP_LOAD
    for step in _EXERCISE_IMPORTS:
        marker = f"__NOQA_{step}__"
        note = "" if completed else f"  # noqa: F401 (your step {step} exercise uses it)"
        source = source.replace(marker, note)
    return source


def _intro(completed: bool) -> str:
    title = "RAG lab: completed version" if completed else "RAG lab"
    name = "rag_lab_completed" if completed else "rag_lab"
    text = f"""
[Open in Colab]({COLAB_BASE}/{name}.ipynb)

# {title}: retrieval an advisor can cite

acceler Day 1, section 3: RAG and vector databases. Every insurer, plan, policy and customer here is synthetic: Alder Health
(synthetic) and Teak General (synthetic).

**Before you run: add your model key.** The answers in steps 2.4 and 2.7 and the faithfulness
judge in step 2.8 call a live model, OpenAI or Anthropic. In Colab, click the key icon
(Secrets) in the left sidebar, choose **Add new secret**, name it `OPENAI_API_KEY` (or
`ANTHROPIC_API_KEY`), paste your key as the value and turn on **Notebook access**. If no
secret is found, setup 2 asks for the key in a hidden prompt; it stays in this session's
memory and is never written to the notebook. Optional secrets: `PA_LLM_PROVIDER` (`openai` or
`anthropic`, when you have both keys), `PA_LLM_MODEL` (another model id) and
`LANGSMITH_API_KEY` with `LANGSMITH_PROJECT` (traces in LangSmith, step 2.4). In the repository, the same keys come from `.env`. Embeddings
and the reranker always run locally on CPU and need no key.

**Run it.** In Colab: run the first cell, which downloads `{BUNDLE_NAME}` from the course
release. To use another copy, put the file next to this notebook (upload it with the file
panel) or set the Colab secret or environment variable `RAG_LAB_BUNDLE_URL` to its link; if
the download fails, the cell asks you to pick the file. In the code repository
([policy-advisor-assist]({CODE_REPOSITORY})): open it from `sections/03-rag-and-vector-databases/` with the repository's
`.venv` as the kernel. Then run the cells in order.

**What the bundle holds.** The wordings, policies and question sets; both chunkings; the
cached embeddings and reranker scores, so nothing is embedded again; and the `policy_advisor`
package with the four functions you write stubbed out. Measuring latency (step 2.5) and any
question of your own run the models, which Colab downloads on first use.

The lab follows a RAG system in the order it runs. **Phase 1** builds the indexes once,
offline, whenever a wording changes. **Phase 2** runs for every question an advisor asks.

| Step | What it does | You write | You measure |
|---|---|---|---|
| **Phase 1** | **Offline indexing** | | |
| 1.1 | Load the wordings, versions and endorsements | | |
| 1.2 | Chunking: fixed-size against clause-aware | `clause_aware_chunks` | |
| 1.3 | Metadata on every chunk | | |
| 1.4 | Embedding, with the cache | | |
| 1.5 | The vector database (Qdrant) | | |
| 1.6 | The lexical index (BM25) | | |
| 1.7 | Measure the two chunkers | | Recall at 5, fixed-size against clause-aware |
| **Phase 2** | **Online retrieval and generation** | | |
| 2.1 | Query understanding: expand short forms, extract the filters | | Expansion off and on |
| 2.2 | Query embedding | | |
| 2.3 | Retrieval: dense, BM25, hybrid with RRF | `reciprocal_rank_fusion` | MRR by method and query type |
| 2.4 | The version filter: post-filter against pre-filter | `version_filter` | Citation validity and recall at 1, 3, 5 |
| 2.5 | Reranking with a cross-encoder | `rerank_top_n` | MRR, and the reranker's own latency |
| 2.6 | Context assembly | | |
| 2.7 | Generation with citations | | Citations checked against the scope |
| 2.8 | Evaluation | one proposed change, the gate thresholds | Recall, MRR, failure buckets, holdout, bootstrap |

A cell that needs an exercise you have not written yet says so and skips; nothing else breaks.
"""
    if completed:
        text += (
            "\nThis is the completed version: the exercise cells hold the repository's own "
            "code, and the numbers printed here are the ones the deck reports.\n"
        )
    return text


def _setup(completed: bool) -> list[nbformat.NotebookNode]:
    pinned = "[\n" + "".join(f'    "{r}",\n' for r in REQUIREMENTS) + "]"
    return [
        md(_intro(completed)),
        code(
            SETUP_FETCH.replace("__BUNDLE__", BUNDLE_NAME)
            .replace("__BUNDLE_URL__", f"{RELEASE_BASE}/{BUNDLE_NAME}")
            .replace("__PINNED__", pinned)
        ),
        code(setup_load(completed)),
        code(SHIPPED),
    ]


def _phase1(completed: bool) -> list[nbformat.NotebookNode]:
    return [
        md("""
# Phase 1: Offline indexing

Everything in this phase runs once, before any question, and again only when a wording or an
endorsement is filed. Its output is two searchable indexes per chunker: vectors in Qdrant for
meaning, and BM25 statistics for exact words. Each chunk carries the metadata the version
filter needs in Phase 2.
"""),
        md("""
## 1.1 Load the corpus

**What.** Every wording version of every plan, with its effective dates and the endorsements
filed against it. **Why.** An advisor must cite the version that governed the policy's term,
not the latest one, so the index keeps every version side by side.
"""),
        code(r"""
rows = []
for v in corpus.all_versions():
    rows.append(
        {
            "wording": v.wording_id,
            "plan": v.plan_name,
            "in force": f"{v.effective_from} to {v.effective_to or 'open'}",
            "clauses": len(v.clauses),
            "endorsements": ", ".join(e.endorsement_id for e in v.endorsements) or "none",
        }
    )
show(rows, ["wording", "plan", "in force", "clauses", "endorsements"])
"""),
        md("""
## 1.2 Chunking

**What.** Cut each wording into the pieces that are embedded and retrieved. **Why.** A wording
is a tree: sections, clauses, and exceptions under the exclusions they qualify. Fixed-size
chunking ignores the tree. Look at what a 500-character window does to the long exclusion
`4.5` of Alder Basic v3 and its exception `4.5.1`. A chunk *holds* a clause when at least half
of the clause's text is inside it; only held clauses count as retrieved.
"""),
        code(r"""
v3 = next(v for v in corpus.all_versions() if v.wording_id == "ALD-BAS@v3")
fixed = fixed_size_chunks(v3)
for chunk in fixed:
    for segment in chunk.segments:
        if segment.key[0] in ("ALD-BAS-4.5", "ALD-BAS-4.5.1"):
            state = "held" if segment.fraction >= 0.5 else "cut"
            print(
                f"{chunk.chunk_id}: {segment.key[0]} {segment.fraction:.0%} of the clause ({state})"
            )
holder = next(c for c in fixed if ("ALD-BAS-4.5", "ALD-BAS@v3", None) in c.holds)
print("\nThe chunk that holds 4.5 ends with:\n...", holder.text[-260:])
"""),
        md("""
The exclusion's chunk ends partway into its exception. A question about reconstruction after
an accident (gold question G-012) retrieves the exclusion and a fragment of the exception:
the answer reads as "excluded" when the exception says it is covered.

**Exercise.** Write the clause-aware chunker: one chunk per clause, and each exception inside
the chunk of the clause it qualifies. `make_clause_chunk(version, clause, attached)` builds a
chunk with the plan, version and section heading in front of the text.
"""),
        _exercise("1.2", completed),
        code(r"""
def check_chunker():
    mine = clause_aware_chunks(v3)
    owner = {key[0]: c.chunk_id for c in mine for key in c.holds}
    expect(owner["ALD-BAS-4.5"] == owner["ALD-BAS-4.5.1"], "4.5.1 must sit with 4.5")
    expect(len({k for c in mine for k in c.holds}) == len(v3.clauses), "every clause, once")
    print(f"{len(mine)} chunks for ALD-BAS v3; 4.5 and 4.5.1 share {owner['ALD-BAS-4.5']}")
    return clause_aware_chunks


CHUNKER = attempt("Clause-aware chunker", check_chunker)
if CHUNKER is None and SHIPPED_CHUNKS is not None:
    CHUNKER = shipped_clause_chunks
    print("Using the shipped clause-aware chunks for now.")
"""),
        md("""
## 1.3 Metadata on every chunk

**What.** Each chunk carries its insurer, plan, version, effective dates, endorsement and
clause id. **Why.** Retrieval in Phase 2 may only return chunks of the version in force for
the policy's term. That is decided from this metadata, never from the text: the same clause
reads almost the same in v1, v2 and v3.
"""),
        code(r"""
if CHUNKER is not None:
    sample = next(c for c in CHUNKER(v3) if c.clause_id == "ALD-BAS-4.5")
    print(json.dumps(sample.payload(), indent=1))
    print("holds:", sorted(key[0] for key in sample.holds))
"""),
        md("""
`endorsement_id` is `"base"` for the base wording; an endorsement's chunk names its
endorsement, and `superseded_by` lists the endorsements that replace a base clause. These are
the fields the version filter reads in step 2.4.

## 1.4 Embedding, with the cache

**What.** Every chunk becomes a 384-number vector from `BAAI/bge-small-en-v1.5`, run locally by
fastembed (ONNX Runtime on the CPU). **Why a cache.** Embedding every version of every plan
takes minutes; the cache stores each vector under its model and a key of the chunker and the
SHA-256 of the chunk's text. A chunk whose text changes gets a new key, so a stale vector is
never reused. This cell indexes every version with both chunkers.
"""),
        code(r'''
retriever = None
if CHUNKER is not None:
    started = time.perf_counter()
    retriever = build_retriever(
        corpus.all_versions(), OPTIONS, base_chunkers={"clause-aware": CHUNKER}
    )
    print(
        f"Indexed in {time.perf_counter() - started:.1f} s: "
        + ", ".join(f"{name} {len(i.chunks)} chunks" for name, i in retriever.indexes.items())
        + f"; embeddings {retriever.embedder.cache.hits} from the cache, "
        f"{retriever.embedder.computed} computed"
    )
    first = retriever.indexes["clause-aware"].chunks[0]
    print("cache key of the first chunk:", retriever.embedder.cache.key("clause-aware", first.text))


def given_filter(scope):
    """The version filter for steps 1.7 to 2.3, given to you: the ids of the chunks in force,
    worked out in Python. Step 2.4 replaces it with a filter Qdrant applies itself."""
    ids = [
        point_id(c.chunk_id)
        for index in retriever.indexes.values()
        for c in index.chunks
        if in_force(c, scope)
    ]
    return models.Filter(must=[models.HasIdCondition(has_id=ids)])
'''),
        md("""
## 1.5 The vector database

**What.** One Qdrant collection per chunker: one point per chunk, its vector and its metadata
as the payload. The lab runs Qdrant in memory; the service runs the same code against a local
folder or a Qdrant server. **Why the payload.** A filter on payload fields runs inside the
vector search, so the top k is taken only from chunks that pass it. On a server, a keyword
payload index on each filter field keeps that fast; the service creates them when it talks to
a server (in memory and on a local folder, Qdrant scans the payload instead).
"""),
        code(r"""
if retriever is not None:
    dense = retriever.indexes["clause-aware"].dense
    info = dense.client.get_collection(dense.collection)
    print(f"collection {dense.collection}: {dense.client.count(dense.collection).count} points")
    print("vectors:", info.config.params.vectors)
    print("payload fields the filter reads (keyword indexes on a server):", FILTER_FIELDS)
"""),
        md("""
## 1.6 The lexical index (BM25)

**What.** BM25 scores a chunk by the query words it contains, weighted by how rare each word
is. **Why.** Dense search matches meaning but can miss an exact token: an exclusion code such
as `Excl15`. BM25 finds it, and finds nothing for a word no clause uses, such as `ICU`
(the wordings write "intensive care unit").
"""),
        code(r"""
if retriever is not None:
    bm25 = retriever.indexes["clause-aware"].bm25
    for query in ("What does Excl15 exclude?", "Is ICU covered?"):
        print(query, "->", tokenize(query))
        found = bm25.search(query, 3)
        for chunk, score in found:
            print(f"   {score:6.2f}  {chunk.chunk_id}")
        if not found:
            print("   no chunk contains these words")
"""),
        md("""
## 1.7 Measure the two chunkers

**What.** Recall at 5 on the gold set, dense retrieval only, once per chunker. **Why.** The
chunker is a choice the rest of the pipeline inherits; measure it before building on it.
"""),
        code(r"""
def chunking_table():
    pipeline = retriever.with_components(Components(version_filter=given_filter))
    rows = []
    for name in ("chunk-fixed", "chunk-clause"):
        result = evaluate(pipeline, corpus, gold, CONFIGS[name])
        RESULTS[name] = result
        rows.append({"chunker": CONFIGS[name].chunker, **scored(result)})
    show(rows, ["chunker", "R@5", "MRR"])


if retriever is not None:
    chunking_table()
"""),
    ]


def _phase2_retrieval(completed: bool) -> list[nbformat.NotebookNode]:
    return [
        md("""
# Phase 2: Online retrieval and generation

Everything in this phase runs for each question: understand it, search both indexes inside
the version in force, rerank, assemble the context, answer with citations, and check them.
"""),
        md("""
## 2.1 Query understanding and transformation

**What.** Two deterministic steps before any search. *Expansion*: a short form the wordings
never print is spelled out from the wordings' own words, so "ICU" becomes "ICU (intensive
care unit)" and "port" becomes "port (portability)"; a short form no wording spells out
("IVF") is left alone. *Extraction*: the policy id and the date in the question; the section 1
resolver turns them into the scope (insurer, plan, version, endorsements in force) that the
filter uses in step 2.4. **Why.** BM25 cannot match a word no clause contains, and the version
filter needs a policy and a date. In the advisor service both also arrive as request fields;
extraction covers a question typed as free text.
"""),
        code(r"""
transformer = QueryTransformer.from_versions(corpus.all_versions())
mined = transformer.initialisms
print(f"{len(mined)} initialisms mined from the wordings;", end=" ")
print("ICU ->", mined.get("ICU"), "| IVF ->", mined.get("IVF"))
examples = [
    next(q for q in gold if "ICU" in q["question"]),
    next(q for q in gold if re.search(r"\bport\b", q["question"])),
    version_set[0],
]
for q in examples:
    t = transformer.expand(q["question"])
    print("\n" + t.original)
    print("  ->", t.text)
    print("  extracted:", t.filters)
    if t.filters.policy_id and t.filters.as_of:
        s = corpus.scope(as_of=t.filters.as_of, policy_id=t.filters.policy_id)
        print(
            f"  scope: {s.wording_id}, term from {s.governed_from}, "
            f"endorsements {list(s.endorsements)}"
        )
"""),
        md("""
## 2.2 Query embedding

**What.** The question goes through the same embedding model as the chunks; the vector is
compared with every chunk vector in the collection. **Why the same model.** Vectors from
different models do not share a space. The committed questions, with and without expansion,
are in the cache; a question of your own is embedded live (the model downloads on first use).
"""),
        code(r"""
if retriever is not None:
    question = examples[0]["question"]
    for text in (question, transformer.expand(question).text):
        vector = retriever.embedder.embed_query(text)
        key = retriever.embedder.cache.key(QUERY, text)
        head = [round(float(x), 4) for x in vector[:3]]
        print(f"{text[:70]!r}: {len(vector)} numbers, first three {head}")
        print(f"   cache key {key}")
"""),
        md("""
## 2.3 Retrieval: dense, BM25 and hybrid

**What.** Dense search ranks by meaning, BM25 by words; hybrid fuses the two lists. **Why.** A
question by exclusion code (G-013 asks what `Excl15` says) depends on the exact token. Compare
where each method ranks the clause that answers it.
"""),
        code(r"""
def rank_of_answer(question, method):
    pipeline = retriever.with_components(Components(version_filter=given_filter))
    config = FINAL.with_(name=method, method=method, rerank_top=0, k=20, transform_query=False)
    result = pipeline.search(question["question"], corpus.scope_for_question(question), config)
    wanted = {(a["clause_id"], a["wording_id"], a["endorsement_id"]) for a in question["answers"]}
    return next((h.rank for h in result.hits if h.chunk.holds & wanted), None)


if retriever is not None:
    for question in gold:
        if "Excl" in question["question"] or question["question_id"] in ("G-001", "G-009"):
            print(
                f"{question['question_id']} {question['question'][:60]:<60} "
                f"dense rank {rank_of_answer(question, 'dense')}, "
                f"BM25 rank {rank_of_answer(question, 'bm25')}"
            )
"""),
        md("""
Raw scores do not compare across methods: cosine similarity and a BM25 sum live on different
scales. Reciprocal rank fusion uses ranks only: each list adds `1 / (k + rank)` for every item
it ranks, ranks starting at 1, and `k = 60` is a common starting value to tune on the gold set.

**Exercise.** Write `reciprocal_rank_fusion`, then run its test: the deck's worked example.
"""),
        _exercise("2.3", completed),
        code(r"""
def test_rrf():
    fused = reciprocal_rank_fusion([["c1", "c2", "c3"], ["c3", "c4", "x", "y", "c2"]], k=60)
    order = [item for item, _ in fused]
    scores = dict(fused)
    expect(order[:4] == ["c3", "c2", "c1", "c4"], f"order {order}")
    expect(round(scores["c3"] * 1000, 1) == 32.3, f"c3 scores {scores['c3']}")
    swapped = reciprocal_rank_fusion([["b", "a"], ["a", "b"]])
    expect(reciprocal_rank_fusion([["a", "b"], ["b", "a"]]) == swapped, "ties break by id")
    print("RRF test passed: c3 32.3, c2 31.5, c1 16.4, c4 16.1 (x 1,000)")
    return True


RRF_OK = attempt("RRF test", test_rrf)
"""),
        code(r"""
# MRR on the gold set: dense only, BM25 only, and the two fused; expansion off, then on.
def hybrid_table():
    pipeline = retriever.with_components(
        Components(fuse=reciprocal_rank_fusion, version_filter=given_filter)
    )
    rows = []
    for name in ("dense", "bm25", "hybrid"):
        for expand in (False, True):
            label = f"{name}+qt" if expand else name
            config = CONFIGS[name].with_(name=label, transform_query=expand)
            result = attempt(label, lambda config=config: evaluate(pipeline, corpus, gold, config))
            if result is not None:
                RESULTS[label] = result
                rows.append(scored(result))
    show(rows, ["config", "MRR", "R@5"])


if retriever is not None:
    hybrid_table()
"""),
        code(r"""
# The same, split by query type. The questions carry no category, so the rule reads the
# text: identifier = a clause or exclusion code (Excl15, 5.2, ALD-BAS-3.2); abbreviation = a
# capitalised abbreviation of 2 to 5 letters (ICU, IVF); paraphrase = everything else.
IDENTIFIER = (
    r"\b(?:Excl|Code|Clause)\s?\d+\b|\b\d+\.\d+\b|\b[A-Z]{2,}-[A-Z]{2,}(?:-\d+(?:\.\d+)*)?\b"
)


def query_type(text):
    if re.search(IDENTIFIER, text):
        return "identifier"
    if re.search(r"\b[A-Z]{2,5}\b", text):
        return "abbreviation"
    return "paraphrase"


names = ("dense", "bm25", "hybrid", "dense+qt", "bm25+qt", "hybrid+qt")
if all(name in RESULTS for name in names):
    rows = []
    for kind in ("identifier", "abbreviation", "paraphrase"):
        for name in names:
            qs = [q for q in RESULTS[name].questions if query_type(q.question) == kind]
            rows.append(
                {
                    "type": kind,
                    "n": len(qs),
                    "config": name,
                    "R@5": round(sum(q.recall[5] for q in qs) / len(qs), 4),
                    "MRR": round(sum(q.reciprocal_rank for q in qs) / len(qs), 4),
                }
            )
    show(rows, ["type", "n", "config", "R@5", "MRR"])
"""),
        md("""
Read the abbreviation rows. Without expansion BM25 finds none of them, and RRF ranks chunks
both lists agree on above the one dense found. With expansion BM25 can match the spelled-out
words. Where does RRF help, and where does it hurt?
"""),
    ]


def _phase2_filter(completed: bool) -> list[nbformat.NotebookNode]:
    return [
        md("""
## 2.4 The version filter: post-filter against pre-filter

**What.** Keep only the chunks of the version in force for the policy's term. **Why.** Policy
P-2207 (Alder Basic) was admitted on 2024-06-13. Its term started on 2024-03-15, when wording
v2 governed; v3 is the latest version. Ask the planted question with no version filter and
read the citations. (This step runs the hybrid pipeline without the reranker, which you add
in step 2.5; step 2.8 reruns these tables on the final pipeline.)
"""),
        code(r"""
planted = version_set[0]
scope = corpus.scope_for_question(planted)
print(planted["question"])
print(
    f"resolver: {scope.wording_id}, term from {scope.governed_from}, "
    f"endorsements {list(scope.endorsements)}"
)
HYBRID = FINAL.with_(name="hybrid-filtered", rerank_top=0)

def ask(config, components):
    pipeline = retriever.with_components(components)
    result = pipeline.search(planted["question"], scope, config)
    for step in result.trace:
        if step["step"] == "filter":
            print("filter inside the query:", json.dumps(step["inside_query"])[:200])
    for hit in result.top():
        c = hit.chunk
        print(
            f"  {hit.rank}. {c.clause_id} {c.version} {c.endorsement_id or 'base'} "
            f"from {c.effective_from} to {c.effective_to}  in force: {in_force(c, scope)}"
        )
    passages = passages_from_hits(result.top())
    if LIVE is not None:
        answer = LIVE.answer(planted["question"], passages)
        print(f"model answer ({LIVE.provider} {LIVE.model}):", answer.text[:400])
    else:
        draft = OfflineAnswerer().answer(planted["question"], passages)
        print("offline fallback answer (no key):", draft.text[:400])
    return result


if retriever is not None:
    attempt(
        "No filter",
        lambda: ask(
            HYBRID.with_(name="filter-none", filter_mode="none"),
            Components(fuse=reciprocal_rank_fusion, version_filter=given_filter),
        ),
    )
"""),
        code(r"""
# The trace in LangSmith when LANGSMITH_API_KEY is set (Colab Secrets or .env); otherwise the
# printout above is the trace.
if os.environ.get("LANGSMITH_API_KEY") and retriever is not None:
    %pip install -q langsmith==0.16.6
    import asyncio
    import uuid

    from langsmith import Client, traceable

    os.environ.setdefault("LANGSMITH_PROJECT", "acceler-day1-rag-lab")
    os.environ["LANGSMITH_TRACING"] = "true"
    tracer = Client()

    def unfiltered_search(question):
        components = Components(fuse=reciprocal_rank_fusion, version_filter=given_filter)
        config = HYBRID.with_(name="filter-none", filter_mode="none")
        return retriever.with_components(components).search(question, scope, config)

    @traceable(name="retrieve", run_type="retriever", client=tracer)
    def traced_retrieve(question):
        hits = unfiltered_search(question).top()
        return [{"page_content": h.chunk.text, "metadata": h.chunk.payload()} for h in hits]

    # The model call is its own LLM run, with the token counts the provider returned, so the
    # LangSmith project shows tokens per trace (and a cost, for models LangSmith has a price for).
    model_tags = {"ls_provider": getattr(LIVE, "provider", None)}
    model_tags["ls_model_name"] = getattr(LIVE, "model", None)

    @traceable(name="answer", run_type="llm", client=tracer, metadata=model_tags)
    def traced_answer(question, passages):
        draft = LIVE.answer(question, passages)
        output = {"choices": [{"message": {"role": "assistant", "content": draft.text}}]}
        call = draft.usage
        if call is not None and call.input_tokens is not None and call.output_tokens is not None:
            output["usage_metadata"] = {
                "input_tokens": call.input_tokens,
                "output_tokens": call.output_tokens,
                "total_tokens": call.input_tokens + call.output_tokens,
            }
        return output

    @traceable(name="planted-question", run_type="chain", client=tracer)
    def traced_question(question):
        traced_retrieve(question)
        if LIVE is None:
            return {"answer": None, "note": "no model key"}
        passages = passages_from_hits(unfiltered_search(question).top())
        answer = traced_answer(question, passages)
        text = answer["choices"][0]["message"]["content"]
        return {"answer": text, "provider": LIVE.provider, "model": LIVE.model}

    run_id = str(uuid.uuid4())
    traced = attempt(
        "LangSmith trace",
        lambda: traced_question(planted["question"], langsmith_extra={"run_id": run_id}),
    )
    tracer.flush()
    # Read the run back from LangSmith: a printed "sent" proves nothing about what was stored.
    project = os.environ["LANGSMITH_PROJECT"]
    stored = rejected = None
    for _ in range(12):  # the API stores a run a few seconds after it arrives
        try:
            project_id = str(tracer.read_project(project_name=project).id)
            stored = await tracer.runs.retrieve(
                run_id, project_id=project_id, selects=["ID", "NAME"]
            )
            break
        except Exception as error:
            if any(code in str(error) for code in ("401", "403", "Unauthorized", "Forbidden")):
                rejected = error
                break
            await asyncio.sleep(5)
    if rejected is not None:
        print(f"LangSmith rejected the key ({type(rejected).__name__}).")
        print("Check LANGSMITH_API_KEY in Secrets, run setup 1 again, then this cell.")
        print("EU workspaces also need LANGSMITH_ENDPOINT.")
    elif stored is None:
        print(f"No run {run_id} in LangSmith project {project} after a minute.")
        print("Check LANGSMITH_API_KEY and LANGSMITH_PROJECT (and LANGSMITH_ENDPOINT for the EU).")
    else:
        link = await tracer.runs.get_url(run_id, project_id=project_id, trace_id=run_id)
        print(f"Trace stored in LangSmith project {project}, run {stored.name}:")
        print(link.url)
        if traced is None:
            print("This run records the error from the unfinished step. Finish it, then run this")
            print("cell again for the full trace: retrieval, then the model answer.")
else:
    print(
        "No LANGSMITH_API_KEY: read the printout above. To trace, add\n"
        "LANGSMITH_API_KEY in Secrets (key icon, left sidebar), run setup 1 again, then this cell."
    )
"""),
        md("""
The first fix most teams try: retrieve the top k, then drop what was not in force
(post-filter). Run it on the version test set and note citation validity and recall.
"""),
        code(r"""
def filter_table(modes, ks=(5,), config=HYBRID, rerank=None, prefix="2.4"):
    parts = {"fuse": reciprocal_rank_fusion, "version_filter": version_filter_for_table}
    if rerank is not None:
        parts["rerank"] = rerank
    pipeline = retriever.with_components(Components(**parts))
    rows = []
    for mode in modes:
        for k in ks:
            cfg = config.with_(name=f"filter-{mode}", filter_mode=mode, k=k)
            result = attempt(
                cfg.name,
                lambda cfg=cfg: evaluate(
                    pipeline, corpus, version_set, cfg, question_set="version"
                ),
            )
            if result is None:
                continue
            RESULTS[f"{prefix}:{cfg.name}@k{k}"] = result
            rows.append(
                {
                    "filter": mode,
                    "k": k,
                    "recall at k": round(result.recall(k), 4),
                    "citation validity": scored(result)["citation validity"],
                }
            )
    show(rows, ["filter", "k", "recall at k", "citation validity"])


version_filter_for_table = given_filter
if retriever is not None:
    filter_table(["none", "post"], ks=(1, 3, 5))
"""),
        md("""
Look at the top 10 before filtering: copies of the same clause from other versions fill the
top k, and the post-filter can only remove them, so fewer than k chunks are left. The fix is
to filter inside the query, on the version the section 1 resolver chose for the term (never the
latest version, never the version in force on the admission date).

**Exercise.** Write `version_filter(scope)`: a Qdrant filter on the payload fields `insurer`,
`plan`, `version`, `endorsement_id` (`"base"` for the base wording) and `superseded_by`.
`_match(key, value)` builds one equality condition.
"""),
        _exercise("2.4", completed),
        code(r"""
def check_version_filter():
    index = retriever.indexes["clause-aware"]
    for question in version_set:
        s = corpus.scope_for_question(question)
        inside = index.dense.matching_ids(version_filter(s))
        expected = {c.chunk_id for c in index.chunks if in_force(c, s)}
        counts = f"{len(inside)} kept, {len(expected)} in force"
        expect(inside == expected, f"{question['question_id']}: {counts}")
    print("version_filter keeps exactly the chunks in force for all", len(version_set), "questions")
    return True


if retriever is not None and attempt("Version filter check", check_version_filter):
    version_filter_for_table = version_filter
    filter_table(["none", "post", "pre"], ks=(1, 3, 5))
"""),
        md("""
From here on the pipeline uses your `version_filter`. Write ADR 0005 in one line: where the
filter runs, and the two numbers that decided it.
"""),
    ]


def _phase2_rerank(completed: bool) -> list[nbformat.NotebookNode]:
    return [
        md("""
## 2.5 Reranking with a cross-encoder

**What.** The cross-encoder reads the question and one chunk together and scores the pair.
**Why.** It is more accurate than comparing two vectors and much slower, so it reorders only
the top N of the fused list.

**Exercise.** Write `rerank_top_n`. Then measure MRR, and latency stage by stage. The latency
pass bypasses every cache, so it runs both models (fastembed on ONNX Runtime, on the CPU; a
download on first use in Colab). It times the first 20 gold questions once each.
"""),
        _exercise("2.5", completed),
        code(r"""
def current_filter():
    return version_filter if version_filter_for_table is version_filter else given_filter


def rerank_table():
    pipeline = retriever.with_components(
        Components(
            fuse=reciprocal_rank_fusion, rerank=rerank_top_n, version_filter=current_filter()
        )
    )
    for name in ("rerank-20", "rerank-50"):
        result = attempt(name, lambda name=name: evaluate(pipeline, corpus, gold, CONFIGS[name]))
        if result is not None:
            RESULTS[name] = result
    names = [n for n in ("dense", "bm25", "hybrid", "rerank-20", "rerank-50") if n in RESULTS]
    timings = latency_p95(pipeline, corpus, gold[:20], [CONFIGS[n] for n in names], repeats=1)
    rows = []
    for name in names:
        RESULTS[f"latency:{name}"] = timings[name]
        stage = timings[name]["stages"].get("rerank", {})
        rows.append(
            {
                **scored(RESULTS[name]),
                "total p50_ms": timings[name]["p50_ms"],
                "total p95_ms": timings[name]["p95_ms"],
                "rerank p50_ms": stage.get("p50_ms", ""),
                "rerank p95_ms": stage.get("p95_ms", ""),
            }
        )
    columns = ["config", "MRR", "R@5", "total p50_ms", "total p95_ms"]
    show(rows, [*columns, "rerank p50_ms", "rerank p95_ms"])
    if "rerank-20" in RESULTS and "hybrid" in RESULTS:
        gain = paired_bootstrap(RESULTS["hybrid"], RESULTS["rerank-20"])
        RESULTS["paired:hybrid->rerank-20"] = gain
        print(
            f"\nADR 0006: rerank top 20 changes MRR by {gain['mean_difference']:+.4f} "
            f"(paired 95% interval {gain['interval_95']}); its own stage costs the p95 above "
            "on this machine."
        )


if retriever is not None:
    rerank_table()
"""),
        md("""
The interval comes from a paired bootstrap: each question is compared with itself under both
setups, so the question-to-question spread cancels. Write your ADR 0006 decision rule in one
sentence: the MRR gain that would justify the reranker's latency. Latency depends on the
machine; the deck's latency cells are measured at the dry-run.
"""),
    ]


def _phase2_generation(completed: bool) -> list[nbformat.NotebookNode]:
    return [
        md("""
## 2.6 Context assembly

**What.** The top k chunks become numbered passages: one per clause held, each clause once,
in retrieval order, with its clause id and wording id. **Why.** The answer model cites by
passage number, and every number maps back to one clause of one version, so a citation can
be checked afterwards. Every passage adds tokens and cost to every answer, which is why k is
small.
"""),
        code(r"""
def final_components():
    return Components(
        fuse=reciprocal_rank_fusion, rerank=rerank_top_n, version_filter=version_filter
    )


def final_search(question, s):
    return retriever.with_components(final_components()).search(question, s, FINAL)


answer_result = None
if retriever is not None:
    answer_result = attempt("Final search", lambda: final_search(planted["question"], scope))
if answer_result is not None:
    passages = passages_from_hits(answer_result.top())
    context = render_passages(passages)
    print(context[:1200])
    print(f"\n{len(passages)} passages, {len(context)} characters of context")
"""),
        md("""
## 2.7 Generation with citations

**What.** The answer is written from the passages only, each statement citing passage
numbers. The live model from setup 2 answers under `ANSWER_SYSTEM_PROMPT`. Without a key the
notebook falls back to an extractive answerer that quotes the passages sharing the most words
with the question; that is the CI fallback, not the advisor. **Why check the citations.** A model can cite a clause that was not
retrieved or not in force. The advisor keeps a citation only when its clause was retrieved
and is in force for the scope, and drops a statement left with none. In the service, the
model input first passes through the security section's `before_model` hook, which redacts
personal data; the lab's text is synthetic and has none.
"""),
        code(r"""
def checked(draft, hits, s):
    retrieved = held(h.chunk for h in hits)
    for statement in draft.statements:
        for c in statement.citations:
            key = (c.clause_id, c.wording_id, c.endorsement_id)
            if key not in retrieved:
                verdict = "dropped: not retrieved"
            elif not s.allows(key):
                verdict = "dropped: not in force"
            else:
                verdict = "kept"
            print(f"  [{c.clause_id} {c.wording_id}] {verdict}")


if answer_result is not None:
    if LIVE is not None:
        draft = LIVE.answer(planted["question"], passages)
        print(f"model ({LIVE.provider} {LIVE.model}):", draft.text[:500])
        if draft.usage is not None:
            u = draft.usage
            print(f"{u.latency_ms:.0f} ms, tokens {u.input_tokens} in, {u.output_tokens} out")
    else:
        draft = OfflineAnswerer().answer(planted["question"], passages)
        print("offline fallback (no key; add one in Secrets, rerun setup 2):", draft.text[:500])
    checked(draft, answer_result.top(), scope)
    print("\nThe system prompt a live model gets:\n" + ANSWER_SYSTEM_PROMPT)
"""),
    ]


def _phase2_evaluation(completed: bool) -> list[nbformat.NotebookNode]:
    return [
        md("""
## 2.8 Evaluation

**What.** The final pipeline: clause-aware chunks, query expansion, BM25 and dense fused with
RRF, the reranker on the top 20, the version filter inside the query. Recall and precision at
k = 1, 3, 5 and 10, MRR and citation validity on the gold set. **Why.** Each number answers a
different question: did the right clause come back (recall), how high (MRR), could the
answer cite only what was in force (citation validity). With one to three relevant clauses
per question, precision at 5 cannot exceed 0.6: it is reported, not gated.
"""),
        code(r"""
def final_table():
    final = evaluate(retriever.with_components(final_components()), corpus, gold, FINAL)
    RESULTS["final"] = final
    show(
        [
            {"k": k, "recall": round(final.recall(k), 4), "precision": round(final.precision(k), 4)}
            for k in (1, 3, 5, 10)
        ],
        ["k", "recall", "precision"],
    )
    print(
        f"\nMRR {final.mrr:.4f}; citation validity {final.citation_validity}; "
        f"faithfulness (offline support check) {final.faithfulness('offline')}"
    )
    return final


final = attempt("Final pipeline", final_table) if retriever is not None else None
"""),
        code(r"""
# The version tables again, on the final pipeline (the deck's numbers).
if final is not None:
    modes = ["none", "post", "pre"]
    filter_table(modes, ks=(1, 3, 5), config=FINAL, rerank=rerank_top_n, prefix="final")
"""),
        code(r"""
# The failure classifier on every remaining miss at k = 5. The labels are a helper's guess
# from the trace: read two or three against the retrieved chunks before trusting the counts.
if final is not None:
    counts = final.failures()
    show([{"cause": LABELS[c], "misses": counts.get(c, 0)} for c in LABELS], ["cause", "misses"])
    print()
    for q in final.questions:
        if q.miss is not None:
            print(f"{q.question_id} {LABELS[q.miss.cause]}: {q.miss.evidence}. {q.question}")
"""),
        md("""
**Your turn.** The largest bucket says what to change next. Write the change as one
configuration (fields: `chunker`, `method`, `rerank_top`, `candidates`, `rrf_k`, `k`,
`transform_query`) and compare it with the final pipeline on the gold set. Tune on the gold
set only.
"""),
        code(
            "# Completed version: needs more than one clause means the question asks two things\n"
            "# and the top 5 went to one of them; the missing clause sits at rank 7 or 8. A larger\n"
            "# k holds it, at the cost of more passages in every answer's context (step 2.6).\n"
            "# Splitting the question in two is the other fix.\n"
            'PROPOSED = FINAL.with_(name="proposed", k=8)'
            if completed
            else '# Your turn: change one or two fields.\nPROPOSED = FINAL.with_(name="proposed")'
        ),
        code(r"""
if final is not None:
    proposed = evaluate(retriever.with_components(final_components()), corpus, gold, PROPOSED)
    RESULTS["proposed"] = proposed
    show([scored(final), scored(proposed)], ["config", "R@5", "MRR", "citation validity"])
    print(f"misses at k={FINAL.k}:", final.failures())
    print(f"misses at k={PROPOSED.k}:", proposed.failures())
"""),
        md("""
The holdout set was never used for tuning. Run it once, and put it next to the gold set.
"""),
        code(r"""
if final is not None:
    pipeline = retriever.with_components(final_components())
    held_out = evaluate(pipeline, corpus, holdout, FINAL, question_set="holdout")
    RESULTS["holdout"] = held_out
    show(
        [{"set": "gold", **scored(final)}, {"set": "holdout (run once)", **scored(held_out)}],
        ["set", "R@5", "MRR"],
    )
"""),
        code(r"""
# How much could recall at 5 move with a different draw of questions? A percentile bootstrap
# (2,000 resamples, seed 7) on a 15-question sample, a 60-question sample and the full gold set.
# Then a paired bootstrap: the final pipeline against the same pipeline without expansion.
if final is not None:
    RESULTS["bootstrap"] = bootstrap_samples(final, (15, 60, len(gold)))
    show(RESULTS["bootstrap"], ["sample_size", "recall@5", "interval_95", "width"])
    without = evaluate(
        retriever.with_components(final_components()),
        corpus,
        gold,
        FINAL.with_(name="final-no-qt", transform_query=False),
    )
    rows = [paired_bootstrap(without, final, metric=m) for m in ("rr", "recall")]
    print()
    columns = ["baseline", "candidate", "metric", "mean_difference", "interval_95"]
    show(rows, [*columns, "improved", "worsened"])
"""),
        md("""
**Your turn.** Set the release gate. Below `block_below` a change is blocked; below
`review_below` a person reviews it; otherwise it passes. The thresholds the scorecard uses are
in `evals/thresholds.toml`, written from the build baseline and replaced at the dry-run.
"""),
        code(
            "# Completed version: the committed thresholds.\n"
            "import tomllib\n\n"
            'THRESHOLDS = tomllib.loads(DATA["thresholds"].read_text(encoding="utf-8"))["retrieval"]'
            if completed
            else "# Your turn: fill in the four numbers.\n"
            "THRESHOLDS = {\n"
            '    "recall@5": {"review_below": None, "block_below": None},\n'
            '    "mrr": {"review_below": None, "block_below": None},\n'
            "}"
        ),
        code(r"""
if final is not None:
    if any(v is None for rule in THRESHOLDS.values() for v in rule.values()):
        print("Fill in THRESHOLDS above first.")
    else:
        for name, result in (("final", final), ("proposed", RESULTS.get("proposed"))):
            if result is None:
                continue
            metrics = {"recall@5": result.recall(5), "mrr": result.mrr}
            verdict, checks = release_gate(metrics, THRESHOLDS)
            details = "; ".join(f"{c.metric} {c.value:.4f} {c.verdict}" for c in checks)
            print(f"{name}: {verdict}  {details}")
"""),
        md("""
Faithfulness: is every statement supported by the clause it cites? The deterministic check
needs no key: every content word of a statement must appear in its cited clauses. The LLM
judge reads the statement with its clauses and decides; it runs only with `OPENAI_API_KEY` or
`ANTHROPIC_API_KEY` in Secrets, on the first 12 gold questions to keep the cost small. The two
are reported side by side, never mixed.
"""),
        code(r"""
if final is not None:
    print(f"deterministic support check, gold set: {final.faithfulness('offline')}")
    if LIVE is not None:
        pipeline = retriever.with_components(final_components())
        judged = evaluate(pipeline, corpus, gold[:12], FINAL, judge=LIVE)
        print(f"LLM judge, first 12 gold questions: {judged.faithfulness('judge')}")
        print(f"deterministic check, same 12:        {judged.faithfulness('offline')}")
    else:
        print("LLM judge: not run. Add a model key in Secrets, then run setup 2 again.")
"""),
        md("""
Discuss: which metric would you gate on, and which k would you choose, given the tokens and
cost each extra chunk adds to every answer?
"""),
        code(r"""
# Every number above in one place, one row per measurement from this notebook.
def summary():
    r = RESULTS
    rows = []

    def add(entry, metric, value):
        rows.append({"entry": entry, "metric": metric, "value": value})

    if "chunk-fixed" in r:
        add(13, "R@5 gold, fixed-size", round(r["chunk-fixed"].recall(5), 4))
        add(14, "R@5 gold, clause-aware", round(r["chunk-clause"].recall(5), 4))
    named = ((15, "dense"), (17, "bm25"), (19, "hybrid"), (21, "rerank-20"), (23, "rerank-50"))
    for entry, name in named:
        if name in r:
            add(entry, f"MRR gold, {name}", round(r[name].mrr, 4))
            p95 = r.get(f"latency:{name}", {}).get("p95_ms")
            add(entry + 1, f"p95 ms, {name} (this machine, 20 questions)", p95)
    for entry, mode in ((25, "none"), (27, "post"), (29, "pre")):
        result = r.get(f"final:filter-{mode}@k5")
        if result is not None:
            validity = scored(result)["citation validity"]
            add(entry, f"citation validity, version set, {mode}", validity)
            add(entry + 1, f"R@5 version set, {mode}", round(result.recall(5), 4))
    if "final" in r:
        f = r["final"]
        for i, k in enumerate((1, 3, 5, 10)):
            add(31 + i, f"R@{k} gold, final", round(f.recall(k), 4))
            add(35 + i, f"P@{k} gold, final", round(f.precision(k), 4))
        add(39, "MRR gold, final", round(f.mrr, 4))
        add(40, "citation validity gold, final", f.citation_validity)
        counts = f.failures()
        causes = (
            "chunk_boundary",
            "vocabulary_mismatch",
            "wrong_version",
            "ranked_too_low",
            "needs_more_than_one_clause",
        )
        for entry, cause in zip(range(41, 46), causes, strict=True):
            add(entry, f"misses: {LABELS[cause]}", counts.get(cause, 0))
        add(46, "R@5 gold, final", round(f.recall(5), 4))
        add(47, "MRR gold, final", round(f.mrr, 4))
    if "holdout" in r:
        add(48, "R@5 holdout, single run", round(r["holdout"].recall(5), 4))
        add(49, "MRR holdout, single run", round(r["holdout"].mrr, 4))
    for row in r.get("bootstrap", []):
        if row["sample_size"] in (15, 60):
            entry = 50 if row["sample_size"] == 15 else 51
            add(entry, f"bootstrap R@5, {row['sample_size']} questions", row["interval_95"])
    gain = r.get("paired:hybrid->rerank-20")
    stage = r.get("latency:rerank-20", {}).get("stages", {}).get("rerank", {})
    if gain is not None:
        interval = f"{gain['mean_difference']} {gain['interval_95']}"
        add(79, "MRR gain, rerank-20 over hybrid (paired 95% interval)", interval)
        add(79, "rerank stage p95 ms (this machine, 20 questions)", stage.get("p95_ms"))
    show(rows, ["entry", "metric", "value"])


summary()
"""),
    ]


def cells(completed: bool) -> list[nbformat.NotebookNode]:
    return [
        *_setup(completed),
        *_phase1(completed),
        *_phase2_retrieval(completed),
        *_phase2_filter(completed),
        *_phase2_rerank(completed),
        *_phase2_generation(completed),
        *_phase2_evaluation(completed),
    ]


def notebook(completed: bool) -> nbformat.NotebookNode:
    nb = new_notebook(cells=cells(completed))
    nb.metadata = {
        "kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
        "language_info": {"name": "python"},
        "colab": {"provenance": []},
    }
    return nb


def write(folder: Path) -> list[Path]:
    folder.mkdir(parents=True, exist_ok=True)
    written = []
    for completed, name in ((False, "rag_lab.ipynb"), (True, "rag_lab_completed.ipynb")):
        path = folder / name
        nbformat.write(notebook(completed), str(path))
        written.append(path)
    # The cells follow the repository's ruff format, so `ruff format --check` passes on them.
    paths = [str(p) for p in written]
    subprocess.run([sys.executable, "-m", "ruff", "format", "--quiet", *paths], check=True)  # noqa: S603
    return written


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--out", type=Path, default=Path(NOTEBOOK_DIR))
    parser.add_argument("--colab-dir", type=Path, default=None)
    args = parser.parse_args(argv)
    paths = write(args.out)
    if args.colab_dir is not None:
        paths += write(args.colab_dir)
    for path in paths:
        print(f"wrote {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
