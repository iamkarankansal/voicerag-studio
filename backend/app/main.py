import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import update

from .config import get_settings
from .db import SessionLocal, init_db
from .models import Source
from .routes import calls, kbs, livekit_token, sources

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    # Background tasks don't survive restarts: surface interrupted jobs so users can re-index.
    with SessionLocal() as db:
        db.execute(
            update(Source)
            .where(Source.status.in_(["pending", "processing"]))
            .values(status="failed", error="Interrupted by a server restart. Click re-index.")
        )
        db.commit()
    yield


settings = get_settings()
app = FastAPI(title="VoiceRAG Studio API", version="1.0.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(kbs.router)
app.include_router(sources.router)
app.include_router(livekit_token.router)
app.include_router(calls.router)


@app.get("/api/health")
def health():
    return {"ok": True}


@app.get("/api/config")
def public_config():
    s = get_settings()
    return {
        "models": s.available_models,
        "embedding_provider": s.embedding_provider,
        "livekit_configured": bool(s.livekit_url and s.livekit_api_key and s.livekit_api_secret),
    }
