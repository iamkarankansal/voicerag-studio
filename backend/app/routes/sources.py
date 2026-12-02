import re
import uuid
from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import get_db
from ..ingest.extractors import SUPPORTED_UPLOADS
from ..ingest.pipeline import ingest_source
from ..models import Source
from ..rag.store import get_store
from ..schemas import LinkSourceIn, SourceOut, TextSourceIn
from .kbs import get_kb_or_404

router = APIRouter(prefix="/api", tags=["sources"])

MAX_UPLOAD_BYTES = 25 * 1024 * 1024


def _queue(db: Session, bg: BackgroundTasks, src: Source) -> Source:
    db.add(src)
    db.commit()
    db.refresh(src)
    bg.add_task(ingest_source, src.id)
    return src


@router.get("/kbs/{kb_id}/sources", response_model=list[SourceOut])
def list_sources(kb_id: str, db: Session = Depends(get_db)):
    get_kb_or_404(db, kb_id)
    return db.scalars(select(Source).where(Source.kb_id == kb_id).order_by(Source.created_at.desc())).all()


@router.post("/kbs/{kb_id}/sources/link", response_model=SourceOut, status_code=202)
def add_link(kb_id: str, body: LinkSourceIn, bg: BackgroundTasks, db: Session = Depends(get_db)):
    get_kb_or_404(db, kb_id)
    url = str(body.url)
    return _queue(db, bg, Source(kb_id=kb_id, kind="link", title=url, uri=url, crawl_depth=body.depth))


@router.post("/kbs/{kb_id}/sources/text", response_model=SourceOut, status_code=202)
def add_text(kb_id: str, body: TextSourceIn, bg: BackgroundTasks, db: Session = Depends(get_db)):
    get_kb_or_404(db, kb_id)
    return _queue(db, bg, Source(kb_id=kb_id, kind="text", title=body.title or "Pasted text", content=body.text))


@router.post("/kbs/{kb_id}/sources/upload", response_model=list[SourceOut], status_code=202)
async def upload_docs(
    kb_id: str, bg: BackgroundTasks, files: list[UploadFile] = File(...), db: Session = Depends(get_db)
):
    get_kb_or_404(db, kb_id)
    upload_dir = Path(get_settings().upload_dir) / kb_id
    upload_dir.mkdir(parents=True, exist_ok=True)
    created = []
    for f in files:
        name = f.filename or "upload"
        ext = Path(name).suffix.lower()
        if ext not in SUPPORTED_UPLOADS:
            raise HTTPException(400, f"{name}: unsupported type. Use PDF, DOCX, TXT or MD.")
        data = await f.read()
        if len(data) > MAX_UPLOAD_BYTES:
            raise HTTPException(413, f"{name}: larger than 25 MB")
        safe = re.sub(r"[^A-Za-z0-9._-]+", "_", Path(name).name)
        path = upload_dir / f"{uuid.uuid4().hex[:8]}_{safe}"
        path.write_bytes(data)
        created.append(
            _queue(db, bg, Source(kb_id=kb_id, kind="doc", title=Path(name).stem, uri=name, file_path=str(path)))
        )
    return created


def _get_source(db: Session, source_id: str) -> Source:
    src = db.get(Source, source_id)
    if not src:
        raise HTTPException(404, "Source not found")
    return src


@router.post("/sources/{source_id}/reindex", response_model=SourceOut, status_code=202)
def reindex(source_id: str, bg: BackgroundTasks, db: Session = Depends(get_db)):
    src = _get_source(db, source_id)
    src.status, src.error = "pending", None
    db.commit()
    bg.add_task(ingest_source, src.id)
    return src


@router.delete("/sources/{source_id}", status_code=204)
def delete_source(source_id: str, db: Session = Depends(get_db)):
    src = _get_source(db, source_id)
    get_store().delete_source(src.id)
    if src.file_path:
        Path(src.file_path).unlink(missing_ok=True)
    db.delete(src)
    db.commit()
