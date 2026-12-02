from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=(".env", "../.env"), extra="ignore")

    # Storage
    database_url: str = "sqlite:///./voicerag.db"
    qdrant_url: str = ":memory:"  # e.g. http://localhost:6333 or a Qdrant Cloud URL
    qdrant_api_key: str | None = None
    qdrant_collection: str = "voicerag_chunks"
    upload_dir: str = "./uploads"

    # Embeddings
    embedding_provider: Literal["openai", "gemini", "fake"] = "openai"
    openai_api_key: str | None = None
    google_api_key: str | None = None
    openai_embedding_model: str = "text-embedding-3-small"
    gemini_embedding_model: str = "gemini-embedding-001"
    gemini_embedding_dim: int = 768

    # Chunking / crawling
    chunk_size: int = 900
    chunk_overlap: int = 150
    crawl_max_pages: int = 25
    crawl_timeout_s: float = 15.0

    # LiveKit
    livekit_url: str | None = None
    livekit_api_key: str | None = None
    livekit_api_secret: str | None = None
    livekit_agent_name: str = "voicerag-agent"

    # Misc
    cors_origins: str = "http://localhost:5173"
    agent_shared_secret: str | None = None  # agent -> backend auth for call logs

    @property
    def cors_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def available_models(self) -> list[str]:
        models = []
        if self.openai_api_key:
            models.append("openai")
        if self.google_api_key:
            models.append("gemini")
        return models or ["openai", "gemini"]


@lru_cache
def get_settings() -> Settings:
    return Settings()
