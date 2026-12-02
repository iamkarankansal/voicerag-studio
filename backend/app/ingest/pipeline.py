"""Background ingestion: extract -> chunk -> embed -> upsert into Qdrant."""

from __future__ import annotations

import logging

from ..db import SessionLocal
from ..models import Source
from ..rag.chunking import Document, chunk_documents
from ..rag.store import get_store
from .extractors import crawl, extract_file

log = logging.getLogger(__name__)


def _extract(src: Source) -> list[Document]:
    if src.kind == "link":
        return crawl(src.uri, depth=src.crawl_depth)
    if src.kind == "text":
        return [Document(text=src.content or "", title=src.title)]
    if src.kind == "doc":
        if not src.file_path:
            raise RuntimeError("Uploaded file is missing")
        return extract_file(src.file_path, src.title)
    raise ValueError(f"Unknown source kind {src.kind}")


def ingest_source(source_id: str) -> None:
    with SessionLocal() as db:
        src = db.get(Source, source_id)
        if not src:
            return
        src.status, src.error = "processing", None
        db.commit()

        try:
            docs = _extract(src)
            chunks = chunk_documents(docs)
            if not chunks:
                raise RuntimeError("No text found to index")
            store = get_store()
            store.delete_source(src.id)  # idempotent re-index
            n = store.upsert_chunks(src.kb_id, src.id, src.title, src.kind, chunks)
            if src.kind == "link" and src.title == src.uri and docs[0].title:
                src.title = docs[0].title
            src.chunk_count = n
            src.page_count = len(docs)
            src.status = "ready"
        except Exception as e:
            log.exception("Ingestion failed for source %s", source_id)
            src.status = "failed"
            src.error = str(e)[:2000]
            src.chunk_count = 0
        db.commit()
