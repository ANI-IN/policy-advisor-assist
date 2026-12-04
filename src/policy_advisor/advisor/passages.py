"""Turn retrieved chunks into the numbered passages an answer model reads.

A passage is one clause a retrieved chunk holds (at least half of its text is in the chunk),
so every passage maps to exactly one citation. A clause-aware chunk with an exception gives
two passages; a fixed-size chunk gives one passage per clause it holds and none for the
fragments it cuts.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING

from policy_advisor.advisor.llm import Passage
from policy_advisor.domain.decision import Citation
from policy_advisor.retrieval.chunking import HOLD_FRACTION, Chunk
from policy_advisor.retrieval.corpus import ClauseKey

if TYPE_CHECKING:
    from policy_advisor.retrieval.pipeline import Hit


def citation_for(key: ClauseKey) -> Citation:
    clause_id, wording_id, endorsement_id = key
    return Citation(
        clause_id=clause_id,
        version=wording_id.rsplit("@", 1)[-1],
        wording_id=wording_id,
        endorsement_id=endorsement_id,
    )


def _split(segment_text: str, clause_id: str) -> tuple[str, str]:
    """``"4.5 Title\\ntext"`` -> ``("Title", "text")``. A cut fragment keeps all its text."""
    first, _, rest = segment_text.partition("\n")
    number = clause_id.rsplit("-", 1)[-1]
    if rest and first.startswith(number + " "):
        return first[len(number) + 1 :].strip(), rest.strip()
    return "", segment_text.strip()


def passages_from_chunks(chunks: Sequence[tuple[Chunk, int]]) -> list[Passage]:
    """``chunks`` are (chunk, rank) pairs in retrieval order. Each clause appears once."""
    passages: list[Passage] = []
    seen: set[ClauseKey] = set()
    for chunk, rank in chunks:
        for segment in chunk.segments:
            if segment.fraction < HOLD_FRACTION or segment.key in seen:
                continue
            seen.add(segment.key)
            title, text = _split(chunk.segment_text(segment), segment.key[0])
            passages.append(
                Passage(len(passages) + 1, citation_for(segment.key), title, text, rank)
            )
    return passages


def passages_from_hits(hits: Sequence[Hit]) -> list[Passage]:
    return passages_from_chunks([(h.chunk, h.rank) for h in hits])
