"""
Shared test fixtures.

Strategy: run the FastAPI app against an IN-MEMORY SQLite database so tests
are fast and never touch your real data. External services are faked:

    Postgres  -> SQLite (in-memory, one per test)
    Redis     -> FakePool that just records enqueue_job() calls
    Groq      -> monkeypatched in test_chat.py
    Worker    -> never started (we only test the HTTP surface)
"""
import io

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db import get_db
from app.main import app
from app.models import Base, Tenant, Documents

# ── tables we can build on SQLite ────────────────────────────────────────────
# `chunks` is excluded because its `embedding` column is pgvector's Vector(384)
# type, which SQLite cannot compile. We create a plain-SQL stand-in instead.
SQLITE_TABLES = [t for t in Base.metadata.sorted_tables if t.name != "chunks"]

CHUNKS_DDL = """
CREATE TABLE chunks (
    id           VARCHAR(36)  PRIMARY KEY,
    tenant_id    VARCHAR(36)  NOT NULL,
    document_id  VARCHAR(36)  NOT NULL,
    chunk_index  INTEGER      NOT NULL,
    text         TEXT         NOT NULL,
    page_no      INTEGER,
    embedding    VARCHAR(4000)          -- placeholder: real column is Vector(384)
)
"""


@pytest.fixture()
def engine():
    eng = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(eng, tables=SQLITE_TABLES)
    with eng.begin() as conn:
        conn.execute(text(CHUNKS_DDL))
    yield eng
    eng.dispose()


@pytest.fixture()
def db(engine):
    """A live session bound to the test database (for seeding/asserting)."""
    session = sessionmaker(bind=engine, autoflush=False, autocommit=False)()
    yield session
    session.close()


@pytest.fixture()
def client(db):
    def _override_get_db():
        yield db

    app.dependency_overrides[get_db] = _override_get_db
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


# ── helpers ─────────────────────────────────────────────────────────────────
def signup(client, name: str) -> str:
    """POST /auth/signup → returns the plaintext API key."""
    r = client.post("/auth/signup", json={"name": name})
    assert r.status_code == 200, r.text
    return r.json()["api_key"]


def headers(key: str) -> dict:
    return {"X-API-Key": key}


def file_part(name: str, content: bytes, mime: str = "text/plain"):
    """One multipart part shaped the way FastAPI expects `files=[...]`."""
    return ("files", (name, io.BytesIO(content), mime))


@pytest.fixture()
def api_key(client):
    return signup(client, "acme")


class FakePool:
    """Stands in for arq's Redis job pool — records jobs instead of sending."""

    def __init__(self):
        self.jobs = []

    async def enqueue_job(self, name, *args):
        self.jobs.append((name, args))


@pytest.fixture()
def fake_pool(monkeypatch):
    pool = FakePool()

    async def _get_pool():
        return pool

    monkeypatch.setattr("app.routes_document.get_pool", _get_pool)
    return pool


# ── fake RAG pipeline ───────────────────────────────────────────────────────
HITS = [
    {"id": "chunk-1", "document_id": "d1", "chunk_index": 0, "text": "My CGPA is 3.8", "page_no": 1},
    {"id": "chunk-2", "document_id": "d1", "chunk_index": 1, "text": "I know Python", "page_no": 2},
]


@pytest.fixture()
def pipeline(monkeypatch):
    """Replace retrieval + LLM with controllable fakes (free, instant, deterministic)."""
    state = {"answer": "Your CGPA is 3.8", "citations": [1], "source": "context"}

    monkeypatch.setattr("app.routes_chat.build_catalog", lambda db, tid: "TOTAL_DOCUMENTS: 1")
    monkeypatch.setattr("app.routes_chat.retrieve", lambda db, tid, q, top_k=20: list(HITS))
    monkeypatch.setattr("app.routes_chat.rerank", lambda q, hits, top_k=5: hits[:top_k])
    monkeypatch.setattr(
        "app.routes_chat.generate_answer",
        lambda q, chunks, catalog="": dict(state),
    )
    return state


def bearer(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def register(client, tenant="acme", email="owner@acme.com", password="password123"):
    """POST /auth/register → Response"""
    return client.post(
        "/auth/register",
        json={"tenant_name": tenant, "email": email, "password": password},
    )
