"""End-to-end API tests with SQLite + in-memory Qdrant + offline fake embedder."""

import io
import os
import tempfile

_tmp = tempfile.mkdtemp()
os.environ.update(
    DATABASE_URL=f"sqlite:///{_tmp}/test.db",
    QDRANT_URL=":memory:",
    EMBEDDING_PROVIDER="fake",
    UPLOAD_DIR=f"{_tmp}/uploads",
    AGENT_SHARED_SECRET="s3cret",
    LIVEKIT_URL="wss://example.livekit.cloud",
    LIVEKIT_API_KEY="devkey",
    LIVEKIT_API_SECRET="devsecret_devsecret_devsecret_devsecret",
)

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def _kb(client, name="JEE Physics Notes"):
    r = client.post("/api/kbs", json={"name": name, "persona": "A patient physics tutor"})
    assert r.status_code == 201, r.text
    return r.json()


def test_kb_crud(client):
    kb = _kb(client)
    assert kb["persona"] == "A patient physics tutor"
    assert "search_knowledge_base" in kb["system_prompt"]
    r = client.patch(f"/api/kbs/{kb['id']}", json={"greeting": "Namaste!"})
    assert r.json()["greeting"] == "Namaste!"
    assert any(k["id"] == kb["id"] for k in client.get("/api/kbs").json())
    assert client.delete(f"/api/kbs/{kb['id']}").status_code == 204
    assert client.get(f"/api/kbs/{kb['id']}").status_code == 404


def test_text_source_ingest_and_search(client):
    kb = _kb(client)
    text = (
        "Newton's second law states that force equals mass times acceleration. "
        "The unit of force is the newton.\n\n"
        "Ohm's law relates voltage, current and resistance: V equals I times R. "
        "Resistance is measured in ohms."
    )
    r = client.post(f"/api/kbs/{kb['id']}/sources/text", json={"title": "Laws", "text": text})
    assert r.status_code == 202
    src_id = r.json()["id"]

    # TestClient runs background tasks before returning
    srcs = client.get(f"/api/kbs/{kb['id']}/sources").json()
    src = next(s for s in srcs if s["id"] == src_id)
    assert src["status"] == "ready", src
    assert src["chunk_count"] >= 1

    r = client.post(f"/api/kbs/{kb['id']}/search", json={"query": "what is ohm's law resistance", "top_k": 2})
    hits = r.json()["results"]
    assert hits and "Ohm" in hits[0]["text"]
    assert hits[0]["source_title"] == "Laws"

    # other KBs must not see this content
    other = _kb(client, "Company HR Policy")
    assert client.post(f"/api/kbs/{other['id']}/search", json={"query": "ohm"}).json()["results"] == []

    # re-index keeps it ready, delete removes vectors
    assert client.post(f"/api/sources/{src_id}/reindex").status_code == 202
    assert client.delete(f"/api/sources/{src_id}").status_code == 204
    assert client.post(f"/api/kbs/{kb['id']}/search", json={"query": "ohm"}).json()["results"] == []


def test_upload_docx_and_reject_bad_type(client):
    import docx

    kb = _kb(client)
    d = docx.Document()
    d.add_paragraph("Employees get twenty four days of paid leave every calendar year.")
    buf = io.BytesIO()
    d.save(buf)
    r = client.post(
        f"/api/kbs/{kb['id']}/sources/upload",
        files=[("files", ("hr-policy.docx", buf.getvalue(), "application/octet-stream"))],
    )
    assert r.status_code == 202, r.text
    src = client.get(f"/api/kbs/{kb['id']}/sources").json()[0]
    assert src["status"] == "ready" and src["title"] == "hr-policy"
    hits = client.post(f"/api/kbs/{kb['id']}/search", json={"query": "paid leave days"}).json()["results"]
    assert "leave" in hits[0]["text"]

    bad = client.post(
        f"/api/kbs/{kb['id']}/sources/upload", files=[("files", ("x.exe", b"MZ", "application/octet-stream"))]
    )
    assert bad.status_code == 400


def test_token_and_calls(client):
    kb = _kb(client)
    r = client.post("/api/livekit/token", json={"kb_id": kb["id"], "model": "gemini"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["room"].startswith("kb-") and body["token"].count(".") == 2

    payload = {
        "kb_id": kb["id"],
        "room_name": body["room"],
        "model": "gemini",
        "started_at": "2026-12-01T10:00:00Z",
        "ended_at": "2026-12-01T10:02:00Z",
        "transcript": [{"role": "user", "text": "hi"}, {"role": "assistant", "text": "hello"}],
        "turns": [
            {"query": "a", "ttfa_ms": 400, "tool_latency_ms": 120, "top_score": 0.8},
            {"ttfa_ms": 600},
        ],
    }
    assert client.post("/api/calls", json=payload).status_code == 401
    r = client.post("/api/calls", json=payload, headers={"X-Agent-Secret": "s3cret"})
    assert r.status_code == 201, r.text
    c = r.json()
    assert c["avg_ttfa_ms"] == 500 and c["tool_calls"] == 1 and c["avg_score"] == 0.8
    assert len(client.get(f"/api/kbs/{kb['id']}/calls").json()) == 1
    assert client.get(f"/api/kbs/{kb['id']}").json()["call_count"] == 1


def test_get_store_is_thread_safe(client):
    """Concurrent ingestion threads must share one store (regression: Qdrant 409 on create)."""
    import threading

    from app.rag import store as store_mod

    saved = store_mod._store
    store_mod._store = None
    try:
        got, barrier = [], threading.Barrier(8)

        def worker():
            barrier.wait()
            got.append(store_mod.get_store())

        threads = [threading.Thread(target=worker) for _ in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        assert len(got) == 8 and all(s is got[0] for s in got)
    finally:
        store_mod._store = saved
