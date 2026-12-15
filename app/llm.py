import os, json
from dotenv import load_dotenv
from openai import OpenAI

load_dotenv()

client = OpenAI(
    api_key=os.getenv("GROQ_API_KEY"),
    base_url="https://api.groq.com/openai/v1",
)


def generate_answer(query: str, chunks: list[dict], catalog: str = "") -> dict:
    context = "\n\n".join(f"[{i+1}] {c['text']}" for i, c in enumerate(chunks)) or "(no relevant excerpts)"

    system = (
        "You have exactly two sources:\n\n"
        "1) NUMBERED CONTEXT — excerpts from the user's own documents.\n"
        "   Use for questions about document CONTENT (facts, numbers, text).\n"
        "   Set citations = the numbers you used.\n\n"
        "2) DOCUMENT CATALOG — metadata: file names, counts, sizes, status.\n"
        "   Use ONLY for questions about WHICH / HOW MANY / WHAT FILES exist.\n"
        "   For these, citations MUST be an empty list [] and source='catalog'.\n\n"
        "Rules:\n"
        "- Answer ONLY from these two sources. Never guess.\n"
        "- If the answer is in neither, reply exactly: 'Not found in your documents'.\n"
        "- Keep the answer short and direct.\n\n"
        'Output JSON only: {"answer": "...", "citations": [numbers], "source": "context"|"catalog"}'
    )

    user = f"Context:\n{context}\n\n{catalog}\n\nQuestion: {query}"

    response = client.chat.completions.create(
        model="openai/gpt-oss-120b",
        temperature=0,
        response_format={"type": "json_object"},
        messages=[
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
    )
    return json.loads(response.choices[0].message.content)