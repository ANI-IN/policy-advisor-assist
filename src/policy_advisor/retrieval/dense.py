"""Dense retrieval in Qdrant: in memory, local mode on disk, or a Qdrant server.

The collection stores one point per chunk with the chunk's payload (insurer, plan, version,
effective dates, endorsement id, superseded_by). Filters passed to ``search`` run inside the
vector query, so the top ``limit`` is taken only from points that match.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence

import numpy as np
from qdrant_client import QdrantClient, models

from policy_advisor.retrieval.chunking import Chunk

FILTER_FIELDS = ("insurer", "plan", "version", "endorsement_id", "superseded_by", "chunker")
_NAMESPACE = uuid.UUID("6f1d3c52-9a4e-4b7e-8d55-3c1b0f6e2a10")


def make_client(url: str | None = None, path: str | None = None) -> QdrantClient:
    """A server client when ``url`` is set, else local mode at ``path`` (``:memory:`` too)."""
    if url:
        return QdrantClient(url=url)
    if path is None or path == ":memory:":
        return QdrantClient(location=":memory:")
    return QdrantClient(path=path)


def point_id(chunk_id: str) -> str:
    return str(uuid.uuid5(_NAMESPACE, chunk_id))


class DenseIndex:
    """One Qdrant collection over a list of chunks and their vectors.

    ``payload_indexes`` creates keyword indexes on the filter fields. A Qdrant server needs
    them for the filter to run inside the search efficiently; local mode ignores them.
    """

    def __init__(
        self,
        client: QdrantClient,
        collection: str,
        chunks: Sequence[Chunk],
        vectors: np.ndarray,
        *,
        payload_indexes: bool = False,
    ) -> None:
        self.client = client
        self.collection = collection
        self.by_id = {c.chunk_id: c for c in chunks}
        if client.collection_exists(collection):
            client.delete_collection(collection)
        client.create_collection(
            collection,
            vectors_config=models.VectorParams(
                size=int(vectors.shape[1]), distance=models.Distance.COSINE
            ),
        )
        if payload_indexes:
            for name in FILTER_FIELDS:
                client.create_payload_index(collection, name, models.PayloadSchemaType.KEYWORD)
        client.upsert(
            collection,
            points=[
                models.PointStruct(
                    id=point_id(chunk.chunk_id), vector=vector.tolist(), payload=chunk.payload()
                )
                for chunk, vector in zip(chunks, vectors, strict=True)
            ],
            wait=True,
        )

    def search(
        self, vector: np.ndarray, limit: int, query_filter: models.Filter | None = None
    ) -> list[tuple[Chunk, float]]:
        response = self.client.query_points(
            self.collection,
            query=vector.tolist(),
            query_filter=query_filter,
            limit=limit,
            with_payload=["chunk_id"],
        )
        return [
            (self.by_id[str(point.payload["chunk_id"])], float(point.score))
            for point in response.points
            if point.payload is not None
        ]

    def matching_ids(self, query_filter: models.Filter) -> set[str]:
        """Chunk ids that pass a filter; BM25 uses this so both retrievers share one filter."""
        ids: set[str] = set()
        offset = None
        while True:
            points, offset = self.client.scroll(
                self.collection,
                scroll_filter=query_filter,
                limit=256,
                offset=offset,
                with_payload=["chunk_id"],
                with_vectors=False,
            )
            ids.update(str(p.payload["chunk_id"]) for p in points if p.payload is not None)
            if offset is None:
                return ids
