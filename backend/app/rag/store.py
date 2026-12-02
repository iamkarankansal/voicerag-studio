"""Qdrant vector store. One collection per embedding model; every point carries
kb_id + source_id in its payload so we can filter / delete per knowledge base."""

from __future__ import annotations

import logging
import re
import threading
import uuid

from qdrant_client import QdrantClient
from qdrant_client.http import models as qm

from ..config import get_settings
from .chunking import Chunk
from .embeddings import Embedder, get_embedder

log = logging.getLogger(__name__)


class VectorStore:
    def __init__(self, client: QdrantClient, base_name: str, embedder: Embedder):
        self.client = client
        self.embedder = embedder
        suffix = re.sub(r"[^a-z0-9]+", "_", embedder.name.lower()).strip("_")
        self.collection = f"{base_name}__{suffix}"
        self._ensure()

    def _ensure(self) -> None:
        if not self.client.collection_exists(self.collection):
            try:
                self.client.create_collection(
                    self.collection,
                    vectors_config=qm.VectorParams(size=self.embedder.dim, distance=qm.Distance.COSINE),
                )
            except Exception:
                # another worker created it between our check and create (HTTP 409)
                if not self.client.collection_exists(self.collection):
                    raise
            for key in ("kb_id", "source_id"):
                try:
                    self.client.create_payload_index(self.collection, key, qm.PayloadSchemaType.KEYWORD)
                except Exception:  # local/in-memory mode doesn't support indexes
                    pass

    # ---- writes ----
    def upsert_chunks(self, kb_id: str, source_id: str, source_title: str, source_kind: str, chunks: list[Chunk]) -> int:
        if not chunks:
            return 0
        vectors = self.embedder.embed([c.text for c in chunks])
        points = [
            qm.PointStruct(
                id=str(uuid.uuid5(uuid.NAMESPACE_URL, f"{source_id}:{c.index}")),
                vector=v,
                payload={
                    "kb_id": kb_id,
                    "source_id": source_id,
                    "source_title": c.meta.get("title") or source_title,
                    "source_kind": source_kind,
                    "url": c.meta.get("url"),
                    "page": c.meta.get("page"),
                    "chunk_index": c.index,
                    "text": c.text,
                },
            )
            for c, v in zip(chunks, vectors)
        ]
        for i in range(0, len(points), 128):
            self.client.upsert(self.collection, points=points[i : i + 128], wait=True)
        return len(points)

    def _delete(self, key: str, value: str) -> None:
        self.client.delete(
            self.collection,
            points_selector=qm.FilterSelector(
                filter=qm.Filter(must=[qm.FieldCondition(key=key, match=qm.MatchValue(value=value))])
            ),
            wait=True,
        )

    def delete_source(self, source_id: str) -> None:
        self._delete("source_id", source_id)

    def delete_kb(self, kb_id: str) -> None:
        self._delete("kb_id", kb_id)

    # ---- reads ----
    def search(self, kb_id: str, query: str, top_k: int = 4) -> list[dict]:
        [vec] = self.embedder.embed([query])
        res = self.client.query_points(
            self.collection,
            query=vec,
            query_filter=qm.Filter(must=[qm.FieldCondition(key="kb_id", match=qm.MatchValue(value=kb_id))]),
            limit=top_k,
            with_payload=True,
        )
        return [{**(p.payload or {}), "score": float(p.score)} for p in res.points]


_store: VectorStore | None = None
_store_lock = threading.Lock()


def get_store() -> VectorStore:
    """Process-wide store. Locked so concurrent ingestion threads don't race to create it."""
    global _store
    if _store is None:
        with _store_lock:
            if _store is None:
                _store = _build_store()
    return _store


def _build_store() -> VectorStore:
    s = get_settings()
    if s.qdrant_url == ":memory:":
        client = QdrantClient(location=":memory:")
    elif s.qdrant_url.startswith(("http://", "https://")):
        client = QdrantClient(url=s.qdrant_url, api_key=s.qdrant_api_key or None, timeout=30)
    else:  # local on-disk path
        client = QdrantClient(path=s.qdrant_url)
    return VectorStore(client, s.qdrant_collection, get_embedder())
