from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, HttpUrl

ModelName = Literal["openai", "gemini"]


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# ---------- Knowledge bases ----------
class KBCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str = ""
    persona: str | None = None
    system_prompt: str | None = None
    greeting: str | None = None
    default_model: ModelName = "openai"


class KBUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = None
    persona: str | None = None
    system_prompt: str | None = None
    greeting: str | None = None
    default_model: ModelName | None = None


class KBOut(ORM):
    id: str
    name: str
    description: str
    persona: str
    system_prompt: str
    greeting: str
    default_model: str
    created_at: datetime
    updated_at: datetime
    source_count: int = 0
    chunk_count: int = 0
    call_count: int = 0


# ---------- Sources ----------
class LinkSourceIn(BaseModel):
    url: HttpUrl
    depth: int = Field(default=0, ge=0, le=2)


class TextSourceIn(BaseModel):
    title: str = Field(default="Pasted text", max_length=500)
    text: str = Field(min_length=1)


class SourceOut(ORM):
    id: str
    kb_id: str
    kind: str
    title: str
    uri: str
    crawl_depth: int
    status: str
    error: str | None
    chunk_count: int
    page_count: int
    created_at: datetime
    updated_at: datetime


# ---------- Search ----------
class SearchIn(BaseModel):
    query: str = Field(min_length=1)
    top_k: int = Field(default=4, ge=1, le=20)


class SearchHit(BaseModel):
    text: str
    score: float
    source_id: str
    source_title: str
    source_kind: str
    url: str | None = None
    page: int | None = None
    chunk_index: int


class SearchOut(BaseModel):
    query: str
    results: list[SearchHit]
    latency_ms: float


# ---------- LiveKit ----------
class TokenIn(BaseModel):
    kb_id: str
    model: ModelName = "openai"
    participant_name: str = "Guest"


class TokenOut(BaseModel):
    token: str
    url: str
    room: str


# ---------- Calls ----------
class TranscriptLine(BaseModel):
    role: Literal["user", "assistant"]
    text: str
    ts: float | None = None
    citations: list[dict] = []


class TurnMetric(BaseModel):
    query: str | None = None
    ttfa_ms: float | None = None
    tool_latency_ms: float | None = None
    top_score: float | None = None
    ts: float | None = None


class CallIn(BaseModel):
    kb_id: str
    room_name: str
    model: str
    started_at: datetime
    ended_at: datetime | None = None
    transcript: list[TranscriptLine] = []
    turns: list[TurnMetric] = []


class CallOut(ORM):
    id: str
    kb_id: str
    room_name: str
    model: str
    started_at: datetime
    ended_at: datetime | None
    transcript: list
    turns: list
    tool_calls: int
    avg_ttfa_ms: float | None
    avg_tool_ms: float | None
    avg_score: float | None
