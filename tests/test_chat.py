"""Chat pipeline: answering, citation gating, history persistence, isolation.

The LLM and the retriever are mocked so these tests are fast, free and
deterministic — we are testing OUR logic, not Groq's output.
"""
import json

import pytest

from app.models import Chats, Messages
from tests.conftest import headers

HITS = [
    {"id": "chunk-1", "document_id": "d1", "chunk_index": 0, "text": "My CGPA is 3.8", "page_no": 1},
    {"id": "chunk-2", "document_id": "d1", "chunk_index": 1, "text": "I know Python", "page_no": 2},
]


@pytest.fixture()
def pipeline(monkeypatch):
    """Replace retrieval + LLM with controllable fakes."""
    state = {"answer": "Your CGPA is 3.8", "citations": [1], "source": "context"}

    monkeypatch.setattr("app.routes_chat.build_catalog", lambda db, tid: "TOTAL_DOCUMENTS: 1")
    monkeypatch.setattr("app.routes_chat.retrieve", lambda db, tid, q, top_k=20: list(HITS))
    monkeypatch.setattr("app.routes_chat.rerank", lambda q, hits, top_k=5: hits[:top_k])
    monkeypatch.setattr(
        "app.routes_chat.generate_answer",
        lambda q, chunks, catalog="": dict(state),
    )
    return state


def ask(client, key, query, chat_id=None):
    return client.post(
        "/chat/query",
        headers=headers(key),
        json={"query": query, "chat_id": chat_id},
    )


# ── answering ───────────────────────────────────────────────────────────────
def test_context_answer_returns_citations(client, api_key, pipeline):
    r = ask(client, api_key, "what is my CGPA?")
    assert r.status_code == 200
    body = r.json()

    assert body["source"] == "context"
    assert body["answer"] == "Your CGPA is 3.8"
    assert body["citations"][0]["chunk_id"] == "chunk-1"
    assert body["citations"][0]["text"].startswith("My CGPA")
    assert body["chat_id"]


def test_catalog_answer_has_no_citations(client, api_key, pipeline):
    pipeline.update(answer="You have uploaded 3 documents", citations=[], source="catalog")

    body = ask(client, api_key, "how many documents do I have?").json()
    assert body["source"] == "catalog"
    assert body["citations"] == []
    assert "3 documents" in body["answer"]


def test_uncited_answer_is_blocked(client, api_key, pipeline):
    """An answer we cannot trace to a chunk must not be shown as fact."""
    pipeline.update(answer="Something invented", citations=[])

    body = ask(client, api_key, "who is the CEO?").json()
    assert body["answer"] == "Could not verify answer — try rephrasing."
    assert body["citations"] == []


def test_honest_not_found_is_passed_through(client, api_key, pipeline):
    pipeline.update(answer="Not found in your documents", citations=[])

    body = ask(client, api_key, "what is my blood type?").json()
    assert body["answer"] == "Not found in your documents"
    assert body["citations"] == []


def test_out_of_range_citation_is_ignored(client, api_key, pipeline):
    pipeline.update(citations=[1, 99])          # 99 does not exist
    body = ask(client, api_key, "q").json()
    assert [c["chunk_id"] for c in body["citations"]] == ["chunk-1"]


def test_no_retrieval_hits_still_answers_from_catalog(client, api_key, pipeline, monkeypatch):
    monkeypatch.setattr("app.routes_chat.retrieve", lambda db, tid, q, top_k=20: [])
    pipeline.update(answer="You have uploaded 1 document", citations=[], source="catalog")

    body = ask(client, api_key, "list my files").json()
    assert body["answer"] == "You have uploaded 1 document"


# ── history ─────────────────────────────────────────────────────────────────
def test_first_message_creates_a_chat(client, api_key, pipeline, db):
    chat_id = ask(client, api_key, "hello").json()["chat_id"]

    assert db.query(Chats).count() == 1
    assert db.query(Messages).count() == 2          # user + assistant
    assert db.query(Chats).first().title.startswith("hello")


def test_same_chat_id_appends_messages(client, api_key, pipeline, db):
    chat_id = ask(client, api_key, "first").json()["chat_id"]
    ask(client, api_key, "second", chat_id=chat_id)

    assert db.query(Chats).count() == 1
    assert db.query(Messages).count() == 4


def test_null_chat_id_starts_a_new_chat(client, api_key, pipeline, db):
    ask(client, api_key, "one")
    ask(client, api_key, "two", chat_id=None)
    assert db.query(Chats).count() == 2


def test_messages_are_stored_in_order_with_roles(client, api_key, pipeline, db):
    ask(client, api_key, "what is my CGPA?")

    msgs = db.query(Messages).order_by(Messages.created_at.asc()).all()
    assert [m.role for m in msgs] == ["user", "assistant"]
    assert msgs[0].content == "what is my CGPA?"
    stored = json.loads(msgs[1].citations)
    assert stored[0]["chunk_id"] == "chunk-1"


def test_list_chats(client, api_key, pipeline):
    ask(client, api_key, "alpha question")
    r = client.get("/chats", headers=headers(api_key))
    assert r.status_code == 200
    items = r.json()
    assert len(items) == 1
    assert items[0]["message_count"] == 2
    assert items[0]["title"] == "alpha question"


def test_get_messages_restores_the_transcript(client, api_key, pipeline):
    chat_id = ask(client, api_key, "restore me").json()["chat_id"]
    r = client.get(f"/chats/{chat_id}/messages", headers=headers(api_key))

    msgs = r.json()
    assert [m["role"] for m in msgs] == ["user", "assistant"]
    assert msgs[1]["citations"][0]["chunk_id"] == "chunk-1"


def test_delete_chat(client, api_key, pipeline, db):
    chat_id = ask(client, api_key, "delete me").json()["chat_id"]
    r = client.delete(f"/chats/{chat_id}", headers=headers(api_key))

    assert r.status_code == 200
    assert r.json()["deleted"] == chat_id
    assert db.query(Chats).count() == 0


# ── tenant isolation ────────────────────────────────────────────────────────
def test_cannot_read_another_tenants_chat(client, api_key, pipeline):
    from tests.conftest import signup
    other_key = signup(client, "other-co")

    chat_id = ask(client, api_key, "secret stuff").json()["chat_id"]

    assert client.get(f"/chats/{chat_id}/messages", headers=headers(other_key)).status_code == 404
    assert client.delete(f"/chats/{chat_id}", headers=headers(other_key)).status_code == 404


def test_chats_are_scoped_to_the_tenant(client, api_key, pipeline):
    from tests.conftest import signup
    other_key = signup(client, "other-co")

    ask(client, api_key, "mine")
    ask(client, other_key, "theirs")

    assert len(client.get("/chats", headers=headers(api_key)).json()) == 1
    assert len(client.get("/chats", headers=headers(other_key)).json()) == 1


# ── quota ───────────────────────────────────────────────────────────────────
def test_over_quota_returns_429(client, api_key, pipeline, monkeypatch):
    monkeypatch.setattr("app.routes_chat.check_quota", lambda *a, **k: False)

    r = ask(client, api_key, "too many")
    assert r.status_code == 429
    assert "100/day" in r.json()["detail"]


def test_over_quota_does_not_persist_anything(client, api_key, pipeline, monkeypatch, db):
    monkeypatch.setattr("app.routes_chat.check_quota", lambda *a, **k: False)

    ask(client, api_key, "blocked")
    assert db.query(Chats).count() == 0
    assert db.query(Messages).count() == 0
