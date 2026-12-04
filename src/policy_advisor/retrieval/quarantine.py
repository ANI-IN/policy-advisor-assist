"""Quarantine for retrieved chunks.

A guard looks at one chunk and returns a reason when the chunk must not reach the answer
model, or ``None`` to let it through. Retrieval itself registers no guard; Section 5 adds the
ones that recognise instructions planted in a document. Quarantined chunks are kept in the
result and the trace, so a reviewer can see what was held back and why.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Protocol

from policy_advisor.retrieval.chunking import Chunk

ChunkGuard = Callable[[Chunk], str | None]


class _HasChunk(Protocol):
    @property
    def chunk(self) -> Chunk: ...


@dataclass(frozen=True)
class QuarantineResult[H: _HasChunk]:
    safe: list[H]
    quarantined: list[tuple[H, str]]


def quarantine[H: _HasChunk](
    hits: Sequence[H], guards: Sequence[ChunkGuard]
) -> QuarantineResult[H]:
    safe: list[H] = []
    held: list[tuple[H, str]] = []
    for hit in hits:
        reason = next((r for guard in guards if (r := guard(hit.chunk)) is not None), None)
        if reason is None:
            safe.append(hit)
        else:
            held.append((hit, reason))
    return QuarantineResult(safe, held)
