"""VoiceRAG Studio voice agent.

Joins a LiveKit room, reads {kb_id, model} from the dispatch/room metadata, loads the
knowledge base persona from the backend, and runs a speech-to-speech session with
either OpenAI Realtime or Gemini Live. The model answers via the
`search_knowledge_base` tool; citations + per-turn metrics stream to the React app
over the LiveKit data channel, and the full call log is saved to the backend.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import time
import uuid
from datetime import datetime, timezone

import httpx
from dotenv import load_dotenv
from livekit.agents import (
    Agent,
    AgentSession,
    JobContext,
    JobProcess,
    RunContext,
    WorkerOptions,
    cli,
    function_tool,
)
from livekit.plugins import google, openai, silero

load_dotenv()
load_dotenv("../.env")

log = logging.getLogger("voicerag-agent")
log.setLevel(logging.INFO)

BACKEND_URL = os.getenv("BACKEND_URL", "http://localhost:8000").rstrip("/")
AGENT_SECRET = os.getenv("AGENT_SHARED_SECRET", "")
AGENT_NAME = os.getenv("LIVEKIT_AGENT_NAME", "voicerag-agent")
MIN_SCORE = float(os.getenv("RAG_MIN_SCORE", "0.25"))
TOP_K = int(os.getenv("RAG_TOP_K", "4"))


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


# --------------------------------------------------------------------------- tracking
class CallTracker:
    """Collects transcript + per-turn metrics and streams them to the frontend."""

    def __init__(self, ctx: JobContext, kb_id: str, model: str):
        self.ctx = ctx
        self.kb_id = kb_id
        self.model = model
        self.started_at = _now_iso()
        self.transcript: list[dict] = []
        self.turns: list[dict] = []
        self._turn: dict | None = None
        self._user_stopped_at: float | None = None
        self._pending_citations: list[dict] = []

    async def publish(self, topic: str, payload: dict) -> None:
        try:
            await self.ctx.room.local_participant.publish_data(
                json.dumps(payload).encode(), reliable=True, topic=topic
            )
        except Exception as e:  # never break the call because of telemetry
            log.warning("publish_data(%s) failed: %s", topic, e)

    # user finished speaking -> a new turn starts
    def user_stopped(self) -> None:
        self._user_stopped_at = time.perf_counter()
        self._turn = {"id": uuid.uuid4().hex[:8], "query": None, "ttfa_ms": None,
                      "tool_latency_ms": None, "top_score": None, "ts": time.time()}

    def tool_called(self, query: str, latency_ms: float, top_score: float | None, hits: list[dict]) -> None:
        if self._turn is None:
            self.user_stopped()
        assert self._turn is not None
        prev = self._turn.get("tool_latency_ms") or 0.0
        self._turn.update(query=query, tool_latency_ms=round(prev + latency_ms, 1),
                          top_score=None if top_score is None else round(top_score, 4))
        self._pending_citations = hits

    # agent started speaking -> time-to-first-audio known, turn complete
    def agent_speaking(self) -> None:
        if self._turn is None or self._user_stopped_at is None:
            return
        self._turn["ttfa_ms"] = round((time.perf_counter() - self._user_stopped_at) * 1000, 1)
        turn, self._turn, self._user_stopped_at = self._turn, None, None
        self.turns.append(turn)
        asyncio.create_task(self.publish("metrics", {"type": "turn", **turn}))

    def add_message(self, role: str, text: str) -> None:
        if not text.strip() or role not in ("user", "assistant"):
            return
        line = {"role": role, "text": text, "ts": time.time(), "citations": []}
        if role == "assistant" and self._pending_citations:
            line["citations"] = self._pending_citations
            self._pending_citations = []
        self.transcript.append(line)

    async def save(self) -> None:
        body = {
            "kb_id": self.kb_id,
            "room_name": self.ctx.room.name,
            "model": self.model,
            "started_at": self.started_at,
            "ended_at": _now_iso(),
            "transcript": self.transcript,
            "turns": [{k: v for k, v in t.items() if k != "id"} for t in self.turns],
        }
        try:
            async with httpx.AsyncClient(timeout=10) as http:
                r = await http.post(f"{BACKEND_URL}/api/calls", json=body,
                                    headers={"X-Agent-Secret": AGENT_SECRET} if AGENT_SECRET else {})
                r.raise_for_status()
            log.info("call log saved (%d turns)", len(self.turns))
        except Exception as e:
            log.error("failed to save call log: %s", e)


# --------------------------------------------------------------------------- agent
class KnowledgeAgent(Agent):
    def __init__(self, kb: dict, tracker: CallTracker, http: httpx.AsyncClient):
        self.kb = kb
        self.tracker = tracker
        self.http = http
        instructions = (
            f"{kb['system_prompt']}\n\n"
            f"Your persona: {kb['persona']}\n"
            f"Knowledge base name: {kb['name']}. {kb.get('description') or ''}\n"
            "Reply in the same language the user speaks (English, Hindi or Hinglish)."
        )
        super().__init__(instructions=instructions)

    @function_tool()
    async def search_knowledge_base(self, context: RunContext, query: str) -> str:
        """Search the user's knowledge base for passages relevant to their question.
        Call this before answering any factual question.

        Args:
            query: A short, specific search query describing what information is needed.
        """
        t0 = time.perf_counter()
        try:
            r = await self.http.post(f"/api/kbs/{self.kb['id']}/search", json={"query": query, "top_k": TOP_K})
            r.raise_for_status()
            hits = r.json()["results"]
        except Exception as e:
            log.exception("search failed")
            self.tracker.tool_called(query, (time.perf_counter() - t0) * 1000, None, [])
            return f"SEARCH_ERROR: {e}. Tell the user the knowledge base is temporarily unavailable."
        latency = (time.perf_counter() - t0) * 1000

        relevant = [h for h in hits if h["score"] >= MIN_SCORE]
        top = hits[0]["score"] if hits else None
        citations = [
            {"n": i + 1, "title": h["source_title"], "url": h.get("url"), "page": h.get("page"),
             "score": h["score"], "snippet": h["text"][:280], "source_id": h["source_id"]}
            for i, h in enumerate(relevant)
        ]
        self.tracker.tool_called(query, latency, top, citations)
        await self.tracker.publish("citations", {"type": "citations", "query": query,
                                                 "latency_ms": round(latency, 1), "citations": citations})

        if not relevant:
            return ("NO_RELEVANT_RESULTS. The knowledge base has nothing on this. "
                    "Tell the user: this isn't in my sources.")
        parts = []
        for c, h in zip(citations, relevant):
            loc = f", page {c['page']}" if c["page"] else ""
            parts.append(f"[{c['n']}] Source: {c['title']}{loc}\n{h['text']}")
        return "Answer using only these passages and mention the source name:\n\n" + "\n\n".join(parts)


# --------------------------------------------------------------------------- models
def build_llm(model: str):
    if model == "gemini":
        rt = getattr(google, "realtime", None) or google.beta.realtime
        # Without an explicit API version the google-genai default Live endpoint returns HTTP 404.
        kwargs = {
            "voice": os.getenv("GEMINI_VOICE", "Puck"),
            "api_version": os.getenv("GEMINI_API_VERSION") or "v1beta",
        }
        if os.getenv("GEMINI_LIVE_MODEL"):
            kwargs["model"] = os.environ["GEMINI_LIVE_MODEL"]
        return rt.RealtimeModel(**kwargs)
    kwargs = {"voice": os.getenv("OPENAI_VOICE", "alloy")}
    if os.getenv("OPENAI_REALTIME_MODEL"):
        kwargs["model"] = os.environ["OPENAI_REALTIME_MODEL"]
    return openai.realtime.RealtimeModel(**kwargs)


def _parse_meta(*candidates: str | None) -> dict:
    for raw in candidates:
        if raw:
            try:
                data = json.loads(raw)
                if data.get("kb_id"):
                    return data
            except json.JSONDecodeError:
                continue
    return {}


def prewarm(proc: JobProcess) -> None:
    proc.userdata["vad"] = silero.VAD.load()


async def entrypoint(ctx: JobContext) -> None:
    await ctx.connect()

    meta = _parse_meta(ctx.job.metadata, ctx.room.metadata)
    if not meta:
        participant = await ctx.wait_for_participant()
        meta = _parse_meta(participant.metadata)
    kb_id, model = meta.get("kb_id"), meta.get("model", "openai")
    if not kb_id:
        log.error("no kb_id in metadata; leaving room %s", ctx.room.name)
        return

    http = httpx.AsyncClient(base_url=BACKEND_URL, timeout=15)
    kb = (await http.get(f"/api/kbs/{kb_id}")).raise_for_status().json()
    log.info("room=%s kb=%s model=%s", ctx.room.name, kb["name"], model)

    tracker = CallTracker(ctx, kb_id, model)
    session = AgentSession(llm=build_llm(model), vad=ctx.proc.userdata.get("vad"))

    @session.on("user_state_changed")
    def _on_user_state(ev):
        if ev.old_state == "speaking" and ev.new_state != "speaking":
            tracker.user_stopped()

    @session.on("agent_state_changed")
    def _on_agent_state(ev):
        if ev.new_state == "speaking":
            tracker.agent_speaking()

    @session.on("conversation_item_added")
    def _on_item(ev):
        item = ev.item
        text = getattr(item, "text_content", None) or ""
        tracker.add_message(getattr(item, "role", ""), text)

    async def _shutdown():
        await tracker.save()
        await http.aclose()

    ctx.add_shutdown_callback(_shutdown)

    await session.start(room=ctx.room, agent=KnowledgeAgent(kb, tracker, http))
    await tracker.publish("metrics", {"type": "ready", "model": model, "kb": kb["name"]})
    try:
        await session.generate_reply(instructions=f"Greet the user briefly, saying: {kb['greeting']}")
    except Exception as e:  # some realtime models can't speak first
        log.info("initial greeting skipped: %s", e)


if __name__ == "__main__":
    cli.run_app(WorkerOptions(entrypoint_fnc=entrypoint, prewarm_fnc=prewarm, agent_name=AGENT_NAME))
