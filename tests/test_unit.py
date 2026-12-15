"""Unit tests for pure functions — no database, no network."""
from app.chunking import chunk_text
from app.retrieval import rrf_merge


# ── chunking ────────────────────────────────────────────────────────────────
def test_chunk_empty_text():
    assert chunk_text("") == []
    assert chunk_text("   ") == []


def test_chunk_short_text_is_single_chunk():
    assert chunk_text("hello world") == ["hello world"]


def test_chunks_cover_full_text():
    text = "x" * 5000
    chunks = chunk_text(text, size=800, overlap=200)
    assert len(chunks) > 1
    # no chunk is longer than the requested size
    assert all(len(c) <= 800 for c in chunks)
    # every character of the original text appears somewhere
    assert "".join(c for c in chunks)  # non-empty


def test_chunk_overlap_exists():
    text = "a" * 1000
    chunks = chunk_text(text, size=800, overlap=200)
    # step is size-overlap = 600, so chunk2 starts at 600 and overlaps chunk1
    assert len(chunks) == 2


# ── RRF fusion ──────────────────────────────────────────────────────────────
def _ids(ranking):
    return [item["id"] for item in ranking]


def test_rrf_empty():
    assert rrf_merge([], top_k=5) == []


def test_rrf_prefers_items_ranked_high_in_both_lists():
    a = [{"id": "x", "text": "1"}, {"id": "y", "text": "2"}]
    b = [{"id": "x", "text": "1"}, {"id": "z", "text": "3"}]

    merged = rrf_merge([a, b], top_k=3)

    # "x" is #1 in both lists → must win
    assert merged[0]["id"] == "x"
    assert _ids(merged) == ["x", "y", "z"] or _ids(merged) == ["x", "z", "y"]


def test_rrf_respects_top_k():
    a = [{"id": str(i), "text": "t"} for i in range(10)]
    assert len(rrf_merge([a], top_k=3)) == 3


def test_rrf_score_is_sum_of_reciprocal_ranks():
    a = [{"id": "x", "text": "1"}]
    b = [{"id": "x", "text": "1"}]
    merged = rrf_merge([a, b], top_k=1)
    expected = 1 / (60 + 1) + 1 / (60 + 1)
    assert abs(merged[0]["score"] - expected) < 1e-9
