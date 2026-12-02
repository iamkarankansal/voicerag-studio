# VoiceRAG Studio

A real-time voice AI agent built on LiveKit that answers from a custom knowledge base (URLs, text, PDFs, DOCX). You can switch between two speech-to-speech models (OpenAI Realtime and Gemini Live). Answers come through RAG tool-calling and cite their sources.

Create a knowledge base, add links, notes or files, then just **talk** to it. The agent answers out loud and tells you which source each answer came from.

## Demo

[![VoiceRAG Studio demo video](docs/demo-thumbnail.jpg)](https://drive.google.com/file/d/1SjUUNoD75BVn1010JVq590ojaN1M7_me/view?usp=sharing)

▶️ **[Watch the demo video (2:45)](https://drive.google.com/file/d/1SjUUNoD75BVn1010JVq590ojaN1M7_me/view?usp=sharing)**: creating a knowledge base, adding a link, notes and a PDF, testing retrieval, and a live voice call with citations, a "not in my sources" refusal and per-turn metrics.

## Features

- **Multiple knowledge bases**, each with its own name, persona, system prompt, greeting and default model.
- **Three kinds of source**
  - **Link**: the page is fetched and cleaned with trafilatura. You can also crawl 1–2 levels of same-site links.
  - **Text**: paste anything.
  - **Docs**: upload PDF, DOCX, TXT or MD (drag and drop).
  - Each source shows a live status (`processing → ready / failed`), its chunk and page counts, and buttons to delete or re-index it.
- **Voice call** in the browser: click *Start talking* and speak naturally, with no push-to-talk. Voice activity detection handles turn-taking, and you can interrupt the agent mid-answer.
- **Model switch**: pick OpenAI Realtime or Gemini Live before each call.
- **RAG through tool-calling**: the agent calls `search_knowledge_base(query)`. If nothing relevant comes back, it says "this isn't in my sources."
- **Live transcript and citations**: chat bubbles show citation chips, and a "Sources used" panel shows the retrieved chunks with their scores.
- **Metrics**: time to first audio, tool-call latency and top retrieval score for each turn, shown live during the call and kept in the call logs.
- **Retrieval tester**: run the same search the agent would, without starting a call.

## Architecture

```
React app ──(upload link/text/doc)──► FastAPI ──► parse → chunk → embed ──► Qdrant
    │                                    ▲  │
    └──(Start call)──► FastAPI /token ───┘  └─ Postgres (KBs, sources, call logs)
            │          (room + dispatch metadata: kb_id, model)
            ▼
     LiveKit Cloud room  ◄────────────►  Python agent worker (livekit-agents)
     (your voice, WebRTC)                 ├─ OpenAI Realtime  or  Gemini Live (speech-to-speech)
                                          ├─ Silero VAD
                                          ├─ tool: search_knowledge_base → FastAPI /search → Qdrant (kb_id filter)
                                          └─ data channel → React: citations + per-turn metrics
                                             on hang-up → POST /api/calls (transcript + metrics)
```

The agent searches through the backend's `/api/kbs/{id}/search` endpoint instead of calling Qdrant itself. That keeps a single source of truth for the embedding model and vector dimensions. The extra hop is a few milliseconds on localhost and is counted in the reported tool latency.

| Layer | Tech |
| --- | --- |
| Voice infra | LiveKit Cloud (free tier), WebRTC rooms, explicit agent dispatch |
| Voice agent | Python `livekit-agents` 1.x with the `openai` (Realtime), `google` (Gemini Live) and `silero` plugins |
| Backend API | FastAPI, Pydantic, BackgroundTasks for ingestion, LiveKit token minting |
| RAG | LangChain text splitters, OpenAI `text-embedding-3-small` or Gemini `gemini-embedding-001`, Qdrant |
| Ingestion | httpx + trafilatura (links and crawl), PyMuPDF (PDF), python-docx (DOCX) |
| Metadata DB | PostgreSQL via SQLAlchemy 2 (SQLite works for local development) |
| Frontend | React 19, Vite, TypeScript, Tailwind v4, `@livekit/components-react` |
| DevOps | Docker Compose (API, agent, Qdrant, Postgres, web), GitHub Actions CI |

## Project layout

```
backend/   FastAPI app (app/routes, app/rag, app/ingest) + pytest suite
agent/     LiveKit agent worker (agent.py)
frontend/  React + Vite app
docker-compose.yml, .env.example, .github/workflows/ci.yml
```

## Setup

### 1. Keys

1. Create a free project at **https://cloud.livekit.io**. Copy the URL, API key and secret.
2. Get an **OpenAI** key (Realtime + embeddings), a **Google AI Studio** key (Gemini Live, free tier), or both.
3. `cp .env.example .env` and fill in the values.

Set `EMBEDDING_PROVIDER=gemini` to use free Gemini embeddings. Use `fake` to try ingestion and search offline without any key.

> Changing the embedding provider switches to a separate Qdrant collection, so re-index your sources afterwards.

### 2a. Run everything with Docker

```bash
docker compose up --build
```

- Web app: http://localhost:8080
- API docs: http://localhost:8000/docs

### 2b. Run locally (hot reload)

```bash
# backend (SQLite + on-disk Qdrant by default, so Postgres/Qdrant are optional)
cd backend
python -m venv .venv && .venv/Scripts/activate   # Windows   (macOS/Linux: source .venv/bin/activate)
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000

# agent (new terminal)
cd agent
python -m venv .venv && .venv/Scripts/activate
pip install -r requirements.txt
python agent.py download-files      # one-time: Silero VAD weights
python agent.py dev

# frontend (new terminal). Vite proxies /api to :8000
cd frontend
npm install
npm run dev                         # http://localhost:5173
```

To use the Compose Postgres and Qdrant with local processes, run `docker compose up postgres qdrant -d` and set `DATABASE_URL` and `QDRANT_URL` as shown in the comments in `.env.example`.

## Tests and CI

```bash
cd backend && pytest -q      # SQLite + in-memory Qdrant + offline embedder, no keys needed
cd frontend && npm run build # typecheck + production build
```

GitHub Actions runs the backend tests, an import check on the agent, the frontend build and `docker compose build`.

## Deploy

- **Frontend → Vercel**: set the root directory to `frontend` and `VITE_API_URL=https://your-api.example.com`. `vercel.json` handles SPA routing.
- **API and agent → Render / Railway / Fly**: deploy `backend/Dockerfile` as a web service (it respects `$PORT`) and `agent/Dockerfile` as a background worker. Give both the same `.env` values, with `BACKEND_URL` pointing at the API. Add your Vercel domain to `CORS_ORIGINS`.
- **Qdrant → Qdrant Cloud** free cluster (`QDRANT_URL` + `QDRANT_API_KEY`). **Postgres →** Neon, Supabase or Render.

## API overview

| Method | Path | Purpose |
| --- | --- | --- |
| GET/POST | `/api/kbs` | list / create knowledge bases |
| GET/PATCH/DELETE | `/api/kbs/{id}` | read / update persona and prompt / delete (removes vectors too) |
| GET | `/api/kbs/{id}/sources` | sources with status and chunk count |
| POST | `/api/kbs/{id}/sources/link` | `{url, depth: 0-2}` |
| POST | `/api/kbs/{id}/sources/text` | `{title, text}` |
| POST | `/api/kbs/{id}/sources/upload` | multipart `files[]` |
| POST | `/api/sources/{id}/reindex` | re-run ingestion |
| DELETE | `/api/sources/{id}` | delete a source and its vectors |
| POST | `/api/kbs/{id}/search` | `{query, top_k}` → scored chunks (used by the agent's tool) |
| POST | `/api/livekit/token` | `{kb_id, model}` → `{token, url, room}` |
| POST | `/api/calls` | agent saves the call log (`X-Agent-Secret` header) |
| GET | `/api/kbs/{id}/calls` | call history with metrics |

## Metrics explained

- **Time to first audio (TTFA)**: from the moment you stop speaking to the moment the agent starts speaking. This includes any tool call.
- **Tool latency**: wall-clock time of `search_knowledge_base` for that turn (embedding the query plus the Qdrant search).
- **Top retrieval score**: cosine similarity of the best chunk. Below `RAG_MIN_SCORE` (default 0.25), results count as not relevant and the agent says the answer isn't in its sources.
