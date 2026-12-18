---
title: DocChat
emoji: 📄
colorFrom: green
colorTo: purple
sdk: docker
app_port: 7860
pinned: false
---

# DocChat

**Multi-tenant AI document intelligence.** Upload your files, watch them get processed live, then ask questions in plain English and get answers **with citations back to the exact source text** — never a hallucination.

Built with FastAPI + React, a hybrid RAG pipeline (pgvector + Postgres full-text search), and a background worker for document processing.


Website Link - https://docchat-9hkw.onrender.com

---

## Table of contents

- [How it works](#how-it-works)
- [Architecture](#architecture)
- [Tech stack](#tech-stack)
- [Project structure](#project-structure)
- [Setup](#setup)
- [API reference](#api-reference)
- [WebSocket protocol](#websocket-protocol)
- [The RAG pipeline](#the-rag-pipeline)
- [Limits & quotas](#limits--quotas)
- [Testing](#testing)
- [Roadmap](#roadmap)

---

## How it works

| Step | What happens |
|---|---|
| 1 | Tenant signs up → receives a **one-time API key** (stored only as a SHA-256 hash) |
| 2 | Upload 1–5 files (`.pdf` `.docx` `.txt`, ≤10 MB each) |
| 3 | ARQ worker picks the job: **parse → chunk → embed** |
| 4 | Browser receives **live progress over WebSocket** (`parsing` → `chunking` → `embedding: 0/N` → `ready`) |
| 5 | Ask a question → hybrid retrieval → RRF fusion → cross-encoder rerank → LLM |
| 6 | Answer comes back with **`[1] [2]` citations** pointing at real chunks |
| 7 | Conversations are persisted per tenant and reloadable |

---

## Architecture

```mermaid
flowchart LR
    B[React SPA<br/>:5173] -->|X-API-Key| A[FastAPI<br/>:8000]

    subgraph Worker [ARQ Worker]
        P[parse_file] --> C[chunk 800/200] --> E[MiniLM-L6-v2<br/>384-dim embed]
    end

    A -->|enqueue job| R[(Redis)]
    R --> Worker
    Worker -->|publish stage| R
    A -->|subscribe| R
    A -->|WS frames| B

    A --> P1[(PostgreSQL + pgvector<br/>:5432)]
    Worker --> P1

    A -->|Groq openai/gpt-oss-120b| G[(Groq API)]
```

**Why these pieces**

| Component | Role |
|---|---|
| **FastAPI** | HTTP API + WebSocket server, dependency injection for auth |
| **ARQ + Redis** | async job queue; also the pub/sub bus for live progress |
| **PostgreSQL + pgvector** | one store for documents, chunks, vectors, FTS, usage — tenant filtering is free |
| **React (Vite)** | SPA: setup → documents → chat |
| **Groq** | free-tier OpenAI-compatible LLM |
| **sentence-transformers** | local, offline embeddings — no API cost |

---

## Tech stack

| Layer | Choice |
|---|---|
| Language | Python 3.14, JavaScript (React 18) |
| Web | FastAPI, Uvicorn |
| Queue | ARQ, Redis 7 |
| Database | PostgreSQL 16 + pgvector, SQLAlchemy 2, Alembic |
| Embeddings | `all-MiniLM-L6-v2` (384-dim, local) |
| Reranker | `cross-encoder/ms-marco-MiniLM-L-6-v2` (local) |
| LLM | `openai/gpt-oss-120b` via Groq |
| Frontend | Vite + React, plain CSS (soft-clay neumorphism) |
| Tests | pytest + FastAPI TestClient |

---

## Project structure

```
docchat/
├── app/
│   ├── main.py              FastAPI app, CORS, routers
│   ├── auth.py              API-key signup + get_current_tenant guard
│   ├── db.py                engine, SessionLocal, get_db
│   ├── models.py            tenants, users, documents, chunks, chats, messages, usage
│   ├── routes_document.py   upload (1-5 files), list, delete
│   ├── routes_chat.py       /chat/query + chat history endpoints
│   ├── routes_ws.py         WebSocket live progress
│   ├── worker.py            ARQ: parse → chunk → embed → publish
│   ├── parsing.py           pdf / docx / txt extraction
│   ├── chunking.py          800-char chunks, 200 overlap
│   ├── retrieval.py         vector search + FTS + RRF fusion
│   ├── reranker.py          cross-encoder rerank to top 5
│   ├── llm.py               Groq client, JSON answer + citations
│   ├── catalog.py           document metadata as a second LLM context
│   └── quota.py             100 queries/day per tenant
├── alembic/                 schema migrations
├── tests/                   58 tests
├── frontend/                React SPA
├── uploads/                 stored files (sha256.ext)
├── docker-compose.yml
└── pytest.ini
```

---

## Setup

### Prerequisites
- Docker Desktop
- Python 3.11+
- Node 18+

### 1. Infrastructure
```powershell
docker compose up -d postgres redis
docker compose ps            # wait for postgres: healthy
```

### 2. Backend
```powershell
python -m venv venv
venv\Scripts\activate        # PowerShell: .\venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

Create `.env`:
```
DATABASE_URL=postgresql+psycopg2://docchat:docchat@localhost:5432/docchat
REDIS_URL=redis://localhost:6379/0
GROQ_API_KEY=gsk_your_key_here
```
> **Rule:** native processes use `localhost`; containers override to the Docker
> service name (`postgres`, `redis`) via `docker-compose.yml`.

### 3. Database
```powershell
python -m alembic upgrade head
python -m alembic heads       # should report the latest revision
```

### 4. Run (two terminals)
```powershell
# terminal 1 — API
python -m uvicorn app.main:app --reload

# terminal 2 — worker
python -m arq app.worker.WorkerSettings
```
> ARQ workers do **not** hot-reload. Restart this one after editing `worker.py`.

### 5. Frontend
```powershell
cd frontend
npm install
npm run dev                   # http://localhost:5173
```

### 6. Smoke check
```powershell
curl.exe http://localhost:8000/health
curl.exe http://localhost:8000/health/db
```

---

## API reference

Base URL: `http://localhost:8000`
Auth header: `X-API-Key: dc_live_...` (all routes except signup and health)
Errors: `{ "detail": "message" }`

| Method | Path | Auth | Body | Success | Errors |
|---|---|---|---|---|---|
| `POST` | `/auth/signup` | — | `{ "name" }` | `{ api_key }` | — |
| `GET` | `/whoami` | ✅ | — | `{ tenant }` | 401, 422 |
| `GET` | `/health` | — | — | `{ status }` | — |
| `GET` | `/health/db` | — | — | `{ db }` | — |
| `POST` | `/documents` | ✅ | `multipart/form-data`, field `files`, 1–5 files | `{ results[], uploaded, duplicates, remaining_slots }` | 400, 413, 415, 429 |
| `GET` | `/documents` | ✅ | — | `[{ id, file_name, size_bytes, status, error, created_at }]` | 401 |
| `DELETE` | `/documents/{id}` | ✅ | — | `{ deleted }` | 404 |
| `POST` | `/chat/query` | ✅ | `{ query, chat_id? }` | `{ chat_id, answer, citations[], source }` | 429 |
| `GET` | `/chats` | ✅ | — | `[{ id, title, created_at, message_count }]` | 401 |
| `GET` | `/chats/{id}/messages` | ✅ | — | `[{ role, content, citations, created_at }]` | 404 |
| `DELETE` | `/chats/{id}` | ✅ | — | `{ deleted }` | 404 |

### `POST /documents` result shape
```json
{
  "results": [
    { "file_name": "a.pdf", "document_id": "…", "status": "pending", "warning": null },
    { "file_name": "b.pdf", "document_id": "…", "status": "ready",
      "warning": "Duplicate content — already uploaded as 'resume.pdf'" }
  ],
  "uploaded": 1,
  "duplicates": 1,
  "remaining_slots": 99
}
```

### `POST /chat/query` responses
```json
{ "chat_id": "…", "answer": "Your CGPA is 3.8",
  "citations": [{ "chunk_id": "…", "text": "…" }], "source": "context" }

{ "chat_id": "…", "answer": "You have uploaded 4 documents",
  "citations": [], "source": "catalog" }
```

`source: "context"` = answered from document text (citations required).
`source: "catalog"` = answered from file metadata (names, counts, sizes).

---

## WebSocket protocol

```
ws://localhost:8000/ws/documents/{document_id}?api_key=dc_live_...
```
The key must be a **query parameter** — browsers cannot set WebSocket headers.

Plain-text frames, in order:

| Frame | Meaning |
|---|---|
| `processing` | job picked up by the worker |
| `parsing` | extracting text from pdf/docx/txt |
| `chunking` | splitting into 800-char pieces |
| `embedding: 0/12` | vectorising; `0/12` = done/total |
| `ready` | finished — socket closes |
| `failed: <error>` | something broke — socket closes |

Close codes:

| Code | Meaning |
|---|---|
| `4401` | missing or invalid API key |
| `4403` | document belongs to another tenant |
| `4404` | document not found |
| `4500` | server error (see uvicorn logs) |

> Connect **immediately** after upload returns — the worker can finish fast.
> If `ready`/`failed` arrives instantly, the job beat you to it (handled).

---

## The RAG pipeline

```
question
   │
   ├─► pgvector cosine search  ── top 20 ──┐
   │                                       ├─► RRF fusion (1/(60+rank)) ─► top 20
   └─► Postgres FTS (ts_rank_cd) ─ top 20 ─┘            │
                                                         ▼
                                        cross-encoder rerank ─► top 5
                                                         │
   document catalog (file names, counts, sizes) ─────────┤
                                                         ▼
                                        Groq openai/gpt-oss-120b
                                                         │
                                          { answer, citations, source }
                                                         │
                                          citation range check (gating)
```

| Stage | Detail |
|---|---|
| **Chunking** | 800 chars, 200 overlap |
| **Embeddings** | `all-MiniLM-L6-v2`, 384-dim, `normalize_embeddings=True` |
| **Vector score** | `1 - (embedding <=> query)` cosine distance |
| **Keyword score** | `ts_rank_cd(to_tsvector('english', …), plainto_tsquery(…))` |
| **Fusion** | Reciprocal Rank Fusion, constant `k = 60` |
| **Rerank** | `ms-marco-MiniLM-L-6-v2`, top 5 |
| **Gating** | a citation outside `1..len(top)` is dropped; an answer with no valid citation is replaced with *"Could not verify answer — try rephrasing."* |
| **Isolation** | every query filters `tenant_id = :tenant` |

**Why two retrievers?** Vectors catch paraphrase ("salary" ~ "pay"), FTS catches exact tokens ("CGPA", "3.8", product codes). RRF merges them without needing comparable score scales.

---

## Limits & quotas

| Limit | Value | Response |
|---|---|---|
| Files per upload | 1 – 5 | `400` |
| File size | 10 MB | `413` |
| File types | `.pdf` `.docx` `.txt` | `415` |
| Empty file | rejected | `400` |
| Documents per tenant | 100 | `429` |
| Duplicate content | allowed, warned, not re-uploaded | `warning` field |
| Queries per tenant | 100 / day | `429` |
| Tokens | tracked, not blocking | — |

**Multi-tenancy:** every row carries `tenant_id`; every query filters on it.
Cross-tenant access returns **404, never 403** — existence is never leaked.

---

## Testing

```powershell
python -m pytest              # all
python -m pytest -v           # verbose
python -m pytest -k delete    # filter
python -m pytest tests/test_chat.py
```

**58 tests, ~2 seconds.** They run against in-memory SQLite with Redis, Groq and
the retriever mocked — no external services, no cost, no flakiness.

| File | Covers |
|---|---|
| `test_auth.py` | key issuance, hash-only storage, 401/422, tenant identity |
| `test_documents.py` | upload, 5-file cap, 100-doc cap, validation, duplicates, list, delete, cross-tenant 404 |
| `test_chat.py` | citations, catalog answers, citation gating, history CRUD, tenant isolation, 429 |
| `test_quota.py` | per-tenant and per-day accounting |
| `test_unit.py` | chunking overlap, RRF math |
| `test_ws.py` | handshake close codes |

---

## Roadmap

- [x] Multi-tenant API-key auth
- [x] Upload + background processing with live progress
- [x] Hybrid retrieval (vector + FTS) with RRF and reranking
- [x] Grounded answers with citations
- [x] Document catalog questions ("how many files?")
- [x] Chat history persistence
- [x] Delete with cascade
- [x] pytest suite
- [ ] JWT login (per-user history instead of per-key)
- [ ] Dockerized frontend + nginx
- [ ] Structured logging, `/metrics`, rate limiting
- [ ] Deployment
- [ ] Streaming answers (SSE)

---

## License

MIT
