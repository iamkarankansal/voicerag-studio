import time

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import CallLog, KnowledgeBase, Source
from ..rag.store import get_store
from ..schemas import KBCreate, KBOut, KBUpdate, SearchHit, SearchIn, SearchOut

router = APIRouter(prefix="/api/kbs", tags=["knowledge-bases"])


def _kb_out(db: Session, kb: KnowledgeBase) -> KBOut:
    src_count, chunks = db.execute(
        select(func.count(Source.id), func.coalesce(func.sum(Source.chunk_count), 0)).where(Source.kb_id == kb.id)
    ).one()
    calls = db.scalar(select(func.count(CallLog.id)).where(CallLog.kb_id == kb.id)) or 0
    out = KBOut.model_validate(kb)
    out.source_count, out.chunk_count, out.call_count = src_count, int(chunks), calls
    return out


def get_kb_or_404(db: Session, kb_id: str) -> KnowledgeBase:
    kb = db.get(KnowledgeBase, kb_id)
    if not kb:
        raise HTTPException(404, "Knowledge base not found")
    return kb


@router.get("", response_model=list[KBOut])
def list_kbs(db: Session = Depends(get_db)):
    kbs = db.scalars(select(KnowledgeBase).order_by(KnowledgeBase.created_at.desc())).all()
    return [_kb_out(db, kb) for kb in kbs]


@router.post("", response_model=KBOut, status_code=201)
def create_kb(body: KBCreate, db: Session = Depends(get_db)):
    data = {k: v for k, v in body.model_dump().items() if v is not None}
    kb = KnowledgeBase(**data)
    db.add(kb)
    db.commit()
    db.refresh(kb)
    return _kb_out(db, kb)


@router.get("/{kb_id}", response_model=KBOut)
def get_kb(kb_id: str, db: Session = Depends(get_db)):
    return _kb_out(db, get_kb_or_404(db, kb_id))


@router.patch("/{kb_id}", response_model=KBOut)
def update_kb(kb_id: str, body: KBUpdate, db: Session = Depends(get_db)):
    kb = get_kb_or_404(db, kb_id)
    for k, v in body.model_dump(exclude_unset=True).items():
        if v is not None:
            setattr(kb, k, v)
    db.commit()
    db.refresh(kb)
    return _kb_out(db, kb)


@router.delete("/{kb_id}", status_code=204)
def delete_kb(kb_id: str, db: Session = Depends(get_db)):
    kb = get_kb_or_404(db, kb_id)
    get_store().delete_kb(kb.id)
    db.delete(kb)
    db.commit()


@router.post("/{kb_id}/search", response_model=SearchOut)
def search_kb(kb_id: str, body: SearchIn, db: Session = Depends(get_db)):
    get_kb_or_404(db, kb_id)
    t0 = time.perf_counter()
    hits = get_store().search(kb_id, body.query, body.top_k)
    latency = (time.perf_counter() - t0) * 1000
    return SearchOut(
        query=body.query,
        latency_ms=round(latency, 1),
        results=[
            SearchHit(
                text=h.get("text", ""),
                score=round(h["score"], 4),
                source_id=h.get("source_id", ""),
                source_title=h.get("source_title") or "Untitled",
                source_kind=h.get("source_kind", ""),
                url=h.get("url"),
                page=h.get("page"),
                chunk_index=h.get("chunk_index", 0),
            )
            for h in hits
        ],
    )
