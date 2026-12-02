"""Embedding providers: OpenAI text-embedding-3-small, Gemini (free tier), or a
deterministic offline 'fake' embedder for tests / local demos without keys."""

from __future__ import annotations

import hashlib
import math
import re
from functools import lru_cache
from typing import Protocol

from ..config import get_settings


class Embedder(Protocol):
    name: str
    dim: int

    def embed(self, texts: list[str]) -> list[list[float]]: ...


class OpenAIEmbedder:
    def __init__(self, api_key: str, model: str):
        from openai import OpenAI

        self._client = OpenAI(api_key=api_key)
        self.model = model
        self.name = f"openai:{model}"
        self.dim = 3072 if "large" in model else 1536

    def embed(self, texts: list[str]) -> list[list[float]]:
        out: list[list[float]] = []
        for i in range(0, len(texts), 96):
            resp = self._client.embeddings.create(model=self.model, input=texts[i : i + 96])
            out.extend(d.embedding for d in resp.data)
        return out


class GeminiEmbedder:
    def __init__(self, api_key: str, model: str, dim: int):
        from google import genai

        self._client = genai.Client(api_key=api_key)
        self.model = model
        self.dim = dim
        self.name = f"gemini:{model}:{dim}"

    def embed(self, texts: list[str]) -> list[list[float]]:
        from google.genai import types

        out: list[list[float]] = []
        for i in range(0, len(texts), 64):
            resp = self._client.models.embed_content(
                model=self.model,
                contents=texts[i : i + 64],
                config=types.EmbedContentConfig(output_dimensionality=self.dim),
            )
            for e in resp.embeddings:
                v = list(e.values)
                n = math.sqrt(sum(x * x for x in v)) or 1.0  # truncated dims need re-normalising
                out.append([x / n for x in v])
        return out


class FakeEmbedder:
    """Hashed bag-of-words. No network, stable, good enough for keyword-ish matching."""

    name = "fake:hash"
    dim = 256

    def embed(self, texts: list[str]) -> list[list[float]]:
        vecs = []
        for t in texts:
            v = [0.0] * self.dim
            for tok in re.findall(r"[a-z0-9]+", t.lower()):
                h = int(hashlib.md5(tok.encode()).hexdigest(), 16)
                v[h % self.dim] += 1.0
            n = math.sqrt(sum(x * x for x in v)) or 1.0
            vecs.append([x / n for x in v])
        return vecs


@lru_cache
def get_embedder() -> Embedder:
    s = get_settings()
    if s.embedding_provider == "openai":
        if not s.openai_api_key:
            raise RuntimeError("EMBEDDING_PROVIDER=openai but OPENAI_API_KEY is not set")
        return OpenAIEmbedder(s.openai_api_key, s.openai_embedding_model)
    if s.embedding_provider == "gemini":
        if not s.google_api_key:
            raise RuntimeError("EMBEDDING_PROVIDER=gemini but GOOGLE_API_KEY is not set")
        return GeminiEmbedder(s.google_api_key, s.gemini_embedding_model, s.gemini_embedding_dim)
    return FakeEmbedder()
