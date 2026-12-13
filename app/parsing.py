def parse_file(path: str) -> str:
    ext = path.rsplit(".", 1)[-1].lower()

    if ext == "txt":
        return open(path, encoding="utf-8").read()

    if ext == "pdf":
        from pypdf import PdfReader
        reader = PdfReader(path)
        return "\n".join(page.extract_text() or "" for page in reader.pages)

    if ext == "docx":
        from docx import Document
        doc = Document(path)
        return "\n".join(p.text for p in doc.paragraphs)

    raise ValueError(f"Unsupported extension: {ext}")