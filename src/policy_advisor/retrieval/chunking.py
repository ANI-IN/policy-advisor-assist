"""Chunking a wording for retrieval: fixed-size windows against the clause tree.

Two chunkers, compared in notebook step 1.2:

- ``fixed-500`` cuts the rendered wording into windows of 500 characters, whatever the text
  says. A long exclusion can end in one chunk while its exception starts the next.
- ``clause-aware`` follows the clause tree from ``POST /wordings``: one chunk per clause, with
  its number, parent heading and version, and every exception indexed inside the chunk of the
  clause it qualifies.

Every chunk records which clauses it holds (``segments``), so a retrieved chunk can be scored
and cited at clause level. A chunk *holds* a clause when it contains at least half of that
clause's rendered text; a clause cut by a fixed-size boundary may be held by neither half.

Endorsements are chunked separately from the base wording and carry their own
``endorsement_id``. A clause-aware chunk that an endorsement replaces lists that endorsement in
``superseded_by``, so the version filter can drop it for terms the endorsement applies to.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any

from policy_advisor.domain.clauses import Clause, Endorsement, WordingVersion
from policy_advisor.retrieval.corpus import ClauseKey

#: A chunk holds a clause when at least this share of the clause's text is inside it.
HOLD_FRACTION = 0.5
FIXED_SIZE = 500
FIXED_OVERLAP = 0


@dataclass(frozen=True)
class Segment:
    """Where one clause sits in a chunk's text, and how much of the clause is there."""

    key: ClauseKey
    start: int
    end: int
    fraction: float


@dataclass(frozen=True)
class Chunk:
    chunk_id: str
    chunker: str
    text: str
    insurer: str
    plan: str
    plan_name: str
    version: str
    wording_id: str
    effective_from: date
    effective_to: date | None
    endorsement_id: str | None
    #: The clause the chunk is about (clause-aware), or the clause with most text in it (fixed).
    clause_id: str | None
    title: str
    segments: tuple[Segment, ...]
    superseded_by: tuple[str, ...] = ()

    @property
    def holds(self) -> frozenset[ClauseKey]:
        """Clauses this chunk holds, and can therefore be cited for."""
        return frozenset(s.key for s in self.segments if s.fraction >= HOLD_FRACTION)

    @property
    def cut(self) -> frozenset[ClauseKey]:
        """Clauses only partly inside this chunk."""
        return frozenset(s.key for s in self.segments if s.fraction < 1.0)

    def segment_text(self, segment: Segment) -> str:
        return self.text[segment.start : segment.end]

    def payload(self) -> dict[str, Any]:
        """The Qdrant payload. The filter fields are keywords; dates are ISO strings."""
        return {
            "chunk_id": self.chunk_id,
            "chunker": self.chunker,
            "insurer": self.insurer,
            "plan": self.plan,
            "version": self.version,
            "wording_id": self.wording_id,
            "effective_from": self.effective_from.isoformat(),
            "effective_to": self.effective_to.isoformat() if self.effective_to else None,
            "endorsement_id": self.endorsement_id or BASE,
            "superseded_by": list(self.superseded_by),
            "clause_id": self.clause_id,
        }


#: ``endorsement_id`` payload value for chunks of the base wording.
BASE = "base"

Chunker = Callable[[WordingVersion], list[Chunk]]


# Rendering -----------------------------------------------------------------------------------


def clause_number(clause_id: str, plan_code: str) -> str:
    """``ALD-BAS-4.5`` -> ``4.5``."""
    return clause_id.removeprefix(plan_code + "-")


def render_clause(clause: Clause, plan_code: str) -> str:
    return f"{clause_number(clause.clause_id, plan_code)} {clause.title}\n{clause.text}"


def chunk_header(
    version: WordingVersion, parent: Clause | None = None, endorsement: Endorsement | None = None
) -> str:
    header = f"{version.plan_name}, wording {version.version}."
    if endorsement is not None:
        header += (
            f" Endorsement {endorsement.endorsement_id}, effective "
            f"{endorsement.effective_from.isoformat()}: {endorsement.title}."
        )
    if parent is not None:
        header += f" Section {clause_number(parent.clause_id, version.plan_code)} {parent.title}."
    return header


def clause_key(
    clause: Clause, version: WordingVersion, endorsement: Endorsement | None = None
) -> ClauseKey:
    return (
        clause.clause_id,
        version.wording_id,
        endorsement.endorsement_id if endorsement else None,
    )


def make_clause_chunk(
    version: WordingVersion,
    clause: Clause,
    attached: Sequence[Clause] = (),
    *,
    endorsement: Endorsement | None = None,
    attached_endorsement: Endorsement | None = None,
    chunker: str = "clause-aware",
) -> Chunk:
    """One chunk for ``clause`` with the clauses in ``attached`` (its exceptions) after it.

    The text starts with the plan, the wording version and the parent's heading, so the chunk
    carries its context into the embedding and into BM25.
    """
    by_id = {c.clause_id: c for c in version.clauses}
    parent = by_id.get(clause.parent_id) if clause.parent_id else None
    parts = [chunk_header(version, parent, endorsement)]
    segments: list[Segment] = []
    offset = len(parts[0]) + 1
    members = [(clause, endorsement), *((c, attached_endorsement) for c in attached)]
    for member, source in members:
        rendered = render_clause(member, version.plan_code)
        segments.append(
            Segment(clause_key(member, version, source), offset, offset + len(rendered), 1.0)
        )
        parts.append(rendered)
        offset += len(rendered) + 1
    number = clause_number(clause.clause_id, version.plan_code)
    source = endorsement or attached_endorsement
    source_id = source.endorsement_id if source else None
    chunk_id = f"{chunker}/{version.wording_id}/{source_id or BASE}/{number}"
    return Chunk(
        chunk_id=chunk_id,
        chunker=chunker,
        text="\n".join(parts),
        insurer=version.insurer_code,
        plan=version.plan_code,
        plan_name=version.plan_name,
        version=version.version,
        wording_id=version.wording_id,
        effective_from=source.effective_from if source else version.effective_from,
        effective_to=version.effective_to,
        endorsement_id=source_id,
        clause_id=clause.clause_id,
        title=clause.title,
        segments=tuple(segments),
    )


# Clause-aware --------------------------------------------------------------------------------


def clause_aware_chunks(version: WordingVersion) -> list[Chunk]:
    """One chunk per clause of the base wording, each exception inside its parent's chunk.

    Notebook step 1.2. Walk ``version.clauses`` in document order. An exception (``kind ==
    "exception"``) is not a chunk of its own: it goes into the chunk of the clause named by its
    ``parent_id``, after the parent's text. Every other clause becomes one chunk built with
    ``make_clause_chunk(version, clause, attached=<its exceptions>)``.
    """
    exceptions: dict[str, list[Clause]] = {}
    for clause in version.clauses:
        if clause.kind == "exception" and clause.parent_id is not None:
            exceptions.setdefault(clause.parent_id, []).append(clause)
    return [
        make_clause_chunk(version, clause, exceptions.get(clause.clause_id, []))
        for clause in version.clauses
        if not (clause.kind == "exception" and clause.parent_id is not None)
    ]


def clause_aware_endorsement_chunks(version: WordingVersion) -> list[Chunk]:
    """Endorsement clauses, chunked the same way as the base wording.

    An endorsed exception is indexed with the clause it qualifies, as in the base wording. An
    endorsement that replaces a clause carries that clause's base exceptions along with it.
    """
    by_id = {c.clause_id: c for c in version.clauses}
    base_exceptions: dict[str, list[Clause]] = {}
    for clause in version.clauses:
        if clause.kind == "exception" and clause.parent_id is not None:
            base_exceptions.setdefault(clause.parent_id, []).append(clause)
    chunks: list[Chunk] = []
    for endorsement in version.endorsements:
        new = list(endorsement.clauses)
        if endorsement.operation == "replace_exception":
            parent = by_id[endorsement.target_clause_id]
            chunks.append(make_clause_chunk(version, parent, new, attached_endorsement=endorsement))
            continue
        for clause in new:
            if clause.kind == "exception" and clause.parent_id in by_id:
                parent = by_id[clause.parent_id]
                siblings = [
                    c
                    for c in base_exceptions.get(parent.clause_id, [])
                    if c.clause_id != clause.clause_id
                ]
                chunk = make_clause_chunk(version, parent, siblings)
                chunks.append(_with_member(chunk, version, clause, endorsement))
                continue
            attached = (
                base_exceptions.get(clause.clause_id, [])
                if endorsement.operation == "replace"
                else []
            )
            chunks.append(make_clause_chunk(version, clause, attached, endorsement=endorsement))
    return chunks


def _with_member(
    chunk: Chunk, version: WordingVersion, clause: Clause, endorsement: Endorsement
) -> Chunk:
    rendered = render_clause(clause, version.plan_code)
    start = len(chunk.text) + 1
    segment = Segment(clause_key(clause, version, endorsement), start, start + len(rendered), 1.0)
    number = clause_number(clause.clause_id, version.plan_code)
    return Chunk(
        **{
            **chunk.__dict__,
            "chunk_id": (
                f"{chunk.chunker}/{version.wording_id}/{endorsement.endorsement_id}/{number}"
            ),
            "text": chunk.text + "\n" + rendered,
            "segments": (*chunk.segments, segment),
            "endorsement_id": endorsement.endorsement_id,
            "effective_from": endorsement.effective_from,
        }
    )


# Fixed-size ----------------------------------------------------------------------------------


def render_document(
    version: WordingVersion, endorsement: Endorsement | None = None
) -> tuple[str, list[tuple[ClauseKey, int, int]]]:
    """The wording (or one endorsement) as one text, with each clause's character span."""
    if endorsement is None:
        text = f"{version.plan_name}, policy wording {version.version}, effective "
        text += f"{version.effective_from.isoformat()}.\n\n"
        clauses: Iterable[Clause] = version.clauses
    else:
        text = (
            f"{version.plan_name}, wording {version.version}. Endorsement "
            f"{endorsement.endorsement_id}, effective {endorsement.effective_from.isoformat()}: "
            f"{endorsement.title}. {endorsement.text}\n\n"
        )
        clauses = endorsement.clauses
    spans: list[tuple[ClauseKey, int, int]] = []
    for clause in clauses:
        rendered = render_clause(clause, version.plan_code)
        spans.append(
            (clause_key(clause, version, endorsement), len(text), len(text) + len(rendered))
        )
        text += rendered + "\n\n"
    return text, spans


def _windows(
    version: WordingVersion,
    endorsement: Endorsement | None,
    size: int,
    overlap: int,
    chunker: str,
) -> list[Chunk]:
    text, spans = render_document(version, endorsement)
    step = size - overlap
    chunks: list[Chunk] = []
    source = endorsement.endorsement_id if endorsement else BASE
    for index, start in enumerate(range(0, len(text), step)):
        end = min(start + size, len(text))
        window = text[start:end]
        if not window.strip():
            continue
        segments = []
        for key, span_start, span_end in spans:
            lo, hi = max(start, span_start), min(end, span_end)
            if lo < hi:
                fraction = (hi - lo) / (span_end - span_start)
                segments.append(Segment(key, lo - start, hi - start, round(fraction, 4)))
        main = max(segments, key=lambda s: s.end - s.start, default=None)
        chunks.append(
            Chunk(
                chunk_id=f"{chunker}/{version.wording_id}/{source}/{index:03d}",
                chunker=chunker,
                text=window,
                insurer=version.insurer_code,
                plan=version.plan_code,
                plan_name=version.plan_name,
                version=version.version,
                wording_id=version.wording_id,
                effective_from=endorsement.effective_from
                if endorsement
                else version.effective_from,
                effective_to=version.effective_to,
                endorsement_id=endorsement.endorsement_id if endorsement else None,
                clause_id=main.key[0] if main else None,
                title=window.split("\n", 1)[0][:80],
                segments=tuple(segments),
            )
        )
        if end == len(text):
            break
    return chunks


def fixed_size_chunks(
    version: WordingVersion, size: int = FIXED_SIZE, overlap: int = FIXED_OVERLAP
) -> list[Chunk]:
    """Windows of ``size`` characters over the rendered base wording."""
    return _windows(version, None, size, overlap, f"fixed-{size}")


def fixed_size_endorsement_chunks(
    version: WordingVersion, size: int = FIXED_SIZE, overlap: int = FIXED_OVERLAP
) -> list[Chunk]:
    return [
        chunk
        for endorsement in version.endorsements
        for chunk in _windows(version, endorsement, size, overlap, f"fixed-{size}")
    ]


# Building the chunk set ----------------------------------------------------------------------

#: name -> (base chunker, endorsement chunker)
CHUNKERS: dict[str, tuple[Chunker, Chunker]] = {
    "clause-aware": (clause_aware_chunks, clause_aware_endorsement_chunks),
    "fixed-500": (fixed_size_chunks, fixed_size_endorsement_chunks),
}


def build_chunks(
    versions: Iterable[WordingVersion], chunker: str, base: Chunker | None = None
) -> list[Chunk]:
    """Chunk every version and its endorsements with the named chunker.

    ``base`` replaces the base-wording chunker, which is how the notebook plugs in the
    learner's own ``clause_aware_chunks``.
    """
    base_fn, endorsement_fn = CHUNKERS[chunker]
    base_fn = base or base_fn
    chunks: list[Chunk] = []
    for version in versions:
        version_chunks = [*base_fn(version), *endorsement_fn(version)]
        if chunker == "clause-aware":
            version_chunks = [_supersede(c, version) for c in version_chunks]
        chunks.extend(version_chunks)
    ids = [c.chunk_id for c in chunks]
    if len(set(ids)) != len(ids):
        raise ValueError("chunk ids are not unique")
    return chunks


def _order(version: WordingVersion) -> list[Endorsement]:
    return sorted(version.endorsements, key=lambda e: (e.effective_from, e.endorsement_id))


def _removes(endorsement: Endorsement, clause_id: str, version: WordingVersion) -> bool:
    """Whether applying ``endorsement`` takes the current text of ``clause_id`` out of force."""
    if endorsement.operation == "replace":
        return endorsement.target_clause_id == clause_id
    if endorsement.operation == "replace_exception":
        kinds = {c.clause_id: c for c in version.clauses}
        for e in version.endorsements:
            for c in e.clauses:
                kinds.setdefault(c.clause_id, c)
        clause = kinds.get(clause_id)
        return (
            clause is not None
            and clause.kind == "exception"
            and clause.parent_id == endorsement.target_clause_id
        )
    return False


def _supersede(chunk: Chunk, version: WordingVersion) -> Chunk:
    """List the endorsements that take any clause this chunk holds out of force.

    Endorsements apply in effective-date order, so an endorsement can only supersede text
    that was in force before it: the base wording, or an earlier endorsement.
    """
    order = _order(version)
    position = {e.endorsement_id: i for i, e in enumerate(order)}
    superseded: list[str] = []
    for key in chunk.holds:
        clause_id, _, source = key
        since = position[source] if source is not None else -1
        for later in order[since + 1 :]:
            if later.endorsement_id == source:
                continue
            if _removes(later, clause_id, version) and later.endorsement_id not in superseded:
                superseded.append(later.endorsement_id)
    if not superseded:
        return chunk
    return Chunk(**{**chunk.__dict__, "superseded_by": tuple(sorted(superseded))})
