def chunk_text(text: str, size: int = 800, overlap: int = 200) -> list[str]:
    text = text.strip()
    if not text:
        return []
    return [text[i:i + size] for i in range(0, len(text), size - overlap)]
    