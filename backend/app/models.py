import uuid
from datetime import datetime, timezone

from sqlalchemy import JSON, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base


def _uuid() -> str:
    return str(uuid.uuid4())


def _now() -> datetime:
    return datetime.now(timezone.utc)


DEFAULT_SYSTEM_PROMPT = (
    "You are a helpful voice assistant. Answer ONLY using information returned by the "
    "search_knowledge_base tool. Always call the tool before answering a factual question. "
    "If the tool returns nothing relevant, say: \"This isn't in my sources.\" "
    "For questions outside the knowledge base (news, weather, general trivia), do not answer from "
    "general knowledge; say that it isn't in your sources. "
    "Keep answers short and conversational, since they are spoken aloud. "
    "Mention which source you used in a natural way."
)


class KnowledgeBase(Base):
    __tablename__ = "knowledge_bases"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default="")
    persona: Mapped[str] = mapped_column(Text, default="A friendly, concise expert.")
    system_prompt: Mapped[str] = mapped_column(Text, default=DEFAULT_SYSTEM_PROMPT)
    greeting: Mapped[str] = mapped_column(Text, default="Hi! Ask me anything about my sources.")
    default_model: Mapped[str] = mapped_column(String(20), default="openai")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, onupdate=_now)

    sources: Mapped[list["Source"]] = relationship(
        back_populates="kb", cascade="all, delete-orphan", order_by="Source.created_at.desc()"
    )
    calls: Mapped[list["CallLog"]] = relationship(back_populates="kb", cascade="all, delete-orphan")


class Source(Base):
    __tablename__ = "sources"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    kb_id: Mapped[str] = mapped_column(ForeignKey("knowledge_bases.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(10))  # link | text | doc
    title: Mapped[str] = mapped_column(String(500), default="")
    uri: Mapped[str] = mapped_column(Text, default="")  # url or original filename
    crawl_depth: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(20), default="pending")  # pending|processing|ready|failed
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    chunk_count: Mapped[int] = mapped_column(Integer, default=0)
    page_count: Mapped[int] = mapped_column(Integer, default=0)
    content: Mapped[str | None] = mapped_column(Text, nullable=True)  # raw text for text sources
    file_path: Mapped[str | None] = mapped_column(Text, nullable=True)  # stored upload
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, onupdate=_now)

    kb: Mapped[KnowledgeBase] = relationship(back_populates="sources")


class CallLog(Base):
    __tablename__ = "call_logs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    kb_id: Mapped[str] = mapped_column(ForeignKey("knowledge_bases.id", ondelete="CASCADE"), index=True)
    room_name: Mapped[str] = mapped_column(String(200))
    model: Mapped[str] = mapped_column(String(20))
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    transcript: Mapped[list] = mapped_column(JSON, default=list)
    turns: Mapped[list] = mapped_column(JSON, default=list)
    tool_calls: Mapped[int] = mapped_column(Integer, default=0)
    avg_ttfa_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    avg_tool_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    avg_score: Mapped[float | None] = mapped_column(Float, nullable=True)

    kb: Mapped[KnowledgeBase] = relationship(back_populates="calls")
