"""Classify a retrieval miss by cause, so the next change is chosen from evidence.

A question is a miss at k when some clause that answers it is not held by the top k chunks.
Its cause is the first of these that applies:

1. ``wrong_version``: a top-k chunk holds the same clause number from a wording version or
   endorsement that was not in force.
2. ``chunk_boundary``: a top-k chunk holds part of a missing clause but less than half of it;
   the boundary cut the clause.
3. ``vocabulary_mismatch``: a missing clause shares no content word with the question (its
   BM25 score is 0), so only the meaning can find it: an abbreviation (ICU for intensive care
   unit), a code, a paraphrase. Checked before the rank, because a clause that dense search
   pulls in low is still a word problem, not a ranking one. Needs the clause texts.
4. ``needs_more_than_one_clause``: the answer needs several clauses, some are in the top k and
   the rest are not (ranked below k or not retrieved): the question asks two things and the
   top k went to one of them. Splitting the question fixes it; reranking does not.
5. ``ranked_too_low``: every missing clause was retrieved (it is in the candidate list), just
   below k.
6. ``vocabulary_mismatch`` as well when the missing clause was not retrieved at all.

``chunk_boundary`` cannot happen with clause-aware chunks (each clause is held whole); it
shows on fixed-size chunks. ``wrong_version`` cannot happen with the pre-filter on.

The labels are a helper's guess from the trace. Read a few against the retrieved chunks before
trusting the counts.
"""

from __future__ import annotations

import re
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass

from policy_advisor.retrieval.chunking import Chunk
from policy_advisor.retrieval.corpus import ClauseKey, Scope
from policy_advisor.retrieval.filters import in_force
from policy_advisor.retrieval.metrics import held

CAUSES = (
    "chunk_boundary",
    "vocabulary_mismatch",
    "wrong_version",
    "ranked_too_low",
    "needs_more_than_one_clause",
)

LABELS = {
    "chunk_boundary": "Chunk boundary",
    "vocabulary_mismatch": "Vocabulary mismatch (codes, abbreviations)",
    "wrong_version": "Wrong version",
    "ranked_too_low": "Ranked too low (below k)",
    "needs_more_than_one_clause": "Needs more than one clause",
}


#: Words that carry no topic: stop words and the words every advisor question uses.
GENERIC_WORDS = frozenset(
    [
        "a", "about", "after", "an", "and", "any", "are", "as", "at", "be", "before", "by",
        "can", "could", "do", "does", "for", "from", "has", "have", "how", "i", "if", "in",
        "is", "it", "its", "me", "my", "no", "not", "of", "on", "or", "our", "should", "so",
        "than", "that", "the", "their", "there", "these", "this", "to", "under", "was", "we",
        "what", "when", "where", "which", "who", "will", "with", "would", "you", "your",
    ]
)  # fmt: skip
_TOKEN = re.compile(r"[a-z0-9]+")


def content_words(text: str) -> frozenset[str]:
    return frozenset(t for t in _TOKEN.findall(text.lower()) if t not in GENERIC_WORDS)


@dataclass(frozen=True)
class Miss:
    question_id: str
    cause: str
    missing: tuple[ClauseKey, ...]
    evidence: str


def classify_miss(
    question_id: str,
    relevant: Collection[ClauseKey],
    candidates: Sequence[Chunk],
    k: int,
    scope: Scope,
    *,
    question: str | None = None,
    clause_text: Mapping[ClauseKey, str] | None = None,
) -> Miss | None:
    """``candidates`` is the ranked list before the cut to k. Returns ``None`` for a hit.

    ``question`` and ``clause_text`` (title and text of each clause) turn on the word check.
    """
    relevant = set(relevant)
    top = candidates[:k]
    found = held(c for c in top if in_force(c, scope))
    missing = sorted(relevant - found, key=str)
    if not missing:
        return None
    missing_ids = {key[0] for key in missing}

    for chunk in top:
        for key in chunk.holds:
            if key[0] in missing_ids and not scope.allows(key):
                return Miss(
                    question_id,
                    "wrong_version",
                    tuple(missing),
                    f"{chunk.chunk_id} holds {key[0]} from {key[1]} ({key[2] or 'base'}), "
                    "not in force",
                )
    for chunk in top:
        for segment in chunk.segments:
            if segment.key in missing and segment.fraction < 0.5:
                return Miss(
                    question_id,
                    "chunk_boundary",
                    tuple(missing),
                    f"{chunk.chunk_id} holds {segment.fraction:.0%} of {segment.key[0]}",
                )
    if question is not None and clause_text is not None:
        words = content_words(question)
        unmatched = [key for key in missing if not words & content_words(clause_text.get(key, ""))]
        if unmatched:
            ids = ", ".join(sorted({key[0] for key in unmatched}))
            return Miss(
                question_id,
                "vocabulary_mismatch",
                tuple(missing),
                f"{ids} shares no content word with the question",
            )
    retrieved = held(c for c in candidates if in_force(c, scope))
    ranks = {
        key[0]: next(i for i, c in enumerate(candidates, start=1) if key in c.holds)
        for key in missing
        if key in retrieved
    }
    detail = ", ".join(
        f"{cid} at rank {ranks[cid]}" if cid in ranks else f"{cid} not retrieved"
        for cid in sorted(missing_ids)
    )
    if len(relevant) > 1 and found & relevant:
        return Miss(
            question_id,
            "needs_more_than_one_clause",
            tuple(missing),
            f"found {len(found & relevant)} of {len(relevant)} clauses in the top {k}; {detail}",
        )
    if all(key in retrieved for key in missing):
        return Miss(question_id, "ranked_too_low", tuple(missing), detail)
    return Miss(
        question_id,
        "vocabulary_mismatch",
        tuple(missing),
        f"{', '.join(sorted(missing_ids))} not in the top {len(candidates)} candidates",
    )
