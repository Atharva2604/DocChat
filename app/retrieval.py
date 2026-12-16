from sqlalchemy import text

# Loaded on first use, not at import time — otherwise booting the API blocks
# on a ~1 GB model download before uvicorn can even bind its port.
_embedder = None


def _get_embedder():
    global _embedder
    if _embedder is None:
        from sentence_transformers import SentenceTransformer
        _embedder = SentenceTransformer("all-MiniLM-L6-v2", device="cpu")
    return _embedder


def retrieve(db, tenant_id: str, query: str, top_k: int = 5) -> list[dict]:
    query_vec = _get_embedder().encode(query, normalize_embeddings=True).tolist()

    vec_rows = db.execute(
        text("""
            SELECT id, document_id, chunk_index, text, page_no,
                   1 - (embedding <=> CAST(:vec AS vector)) AS score
            FROM chunks
            WHERE tenant_id = :tenant_id
            ORDER BY embedding <=> CAST(:vec AS vector)
            LIMIT 20
        """),
        {"vec": str(query_vec), "tenant_id": tenant_id},
    ).mappings().all()

    vec_hits = [dict(r) for r in vec_rows]
    kw_hits = keyword_search(db, tenant_id, query, top_k=20)

    return rrf_merge([vec_hits, kw_hits], top_k=top_k)


def keyword_search(db, tenant_id: str, query: str, top_k: int = 20) -> list[dict]:
    rows = db.execute(
        text("""
            SELECT id, document_id, chunk_index, text, page_no,
                   ts_rank_cd(to_tsvector('english', text), plainto_tsquery('english', :q)) AS score
            FROM chunks
            WHERE tenant_id = :tenant_id
              AND to_tsvector('english', text) @@ plainto_tsquery('english', :q)
            ORDER BY score DESC
            LIMIT :k
        """),
        {"q": query, "tenant_id": tenant_id, "k": top_k},
    ).mappings().all()
    return [dict(r) for r in rows]


def rrf_merge(rankings: list[list[dict]], top_k: int = 5) -> list[dict]:
    # Reciprocal Rank Fusion: score = Σ 1/(60 + rank)  per list
    scores: dict[str, float] = {}
    payloads: dict[str, dict] = {}
    for ranking in rankings:
        for rank, item in enumerate(ranking, start=1):
            scores[item["id"]] = scores.get(item["id"], 0.0) + 1.0 / (60 + rank)
            payloads[item["id"]] = item
    merged = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)[:top_k]
    return [{**payloads[cid], "score": s} for cid, s in merged]
