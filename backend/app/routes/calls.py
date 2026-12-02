from statistics import mean

from fastapi import APIRouter, Depends, Header, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import get_db
from ..models import CallLog
from ..schemas import CallIn, CallOut
from .kbs import get_kb_or_404

router = APIRouter(prefix="/api", tags=["calls"])


def _avg(values) -> float | None:
    vals = [v for v in values if v is not None]
    return round(mean(vals), 1) if vals else None


def _check_agent(secret: str | None) -> None:
    expected = get_settings().agent_shared_secret
    if expected and secret != expected:
        raise HTTPException(401, "Invalid agent secret")


@router.post("/calls", response_model=CallOut, status_code=201)
def create_call(body: CallIn, db: Session = Depends(get_db), x_agent_secret: str | None = Header(default=None)):
    _check_agent(x_agent_secret)
    get_kb_or_404(db, body.kb_id)
    turns = [t.model_dump() for t in body.turns]
    call = CallLog(
        kb_id=body.kb_id,
        room_name=body.room_name,
        model=body.model,
        started_at=body.started_at,
        ended_at=body.ended_at,
        transcript=[t.model_dump() for t in body.transcript],
        turns=turns,
        tool_calls=sum(1 for t in turns if t.get("tool_latency_ms") is not None),
        avg_ttfa_ms=_avg(t.get("ttfa_ms") for t in turns),
        avg_tool_ms=_avg(t.get("tool_latency_ms") for t in turns),
        avg_score=_avg(t.get("top_score") for t in turns),
    )
    if call.avg_score is not None:
        call.avg_score = round(call.avg_score, 3)
    db.add(call)
    db.commit()
    db.refresh(call)
    return call


@router.get("/kbs/{kb_id}/calls", response_model=list[CallOut])
def list_calls(kb_id: str, db: Session = Depends(get_db)):
    get_kb_or_404(db, kb_id)
    return db.scalars(
        select(CallLog).where(CallLog.kb_id == kb_id).order_by(CallLog.started_at.desc()).limit(100)
    ).all()


@router.get("/calls/{call_id}", response_model=CallOut)
def get_call(call_id: str, db: Session = Depends(get_db)):
    call = db.get(CallLog, call_id)
    if not call:
        raise HTTPException(404, "Call not found")
    return call
