from sentence_transformers import CrossEncoder

_cross_encoder = CrossEncoder("cross-encoder/ms-marco-MiniLM-L-6-v2")

def rerank(query: str, hits: list[dict], top_k: int = 5) -> list[dict]:
    pairs = [(query, h["text"]) for h in hits]
    scores = _cross_encoder.predict(pairs)          # scores HOW relevant each is TO THIS QUESTION
    ranked = sorted(zip(hits, scores), key=lambda x: x[1], reverse=True)
    return [h for h, _ in ranked[:top_k]]