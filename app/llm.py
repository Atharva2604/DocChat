import os, json
from dotenv import load_dotenv
from openai import OpenAI

load_dotenv()

# Groq = OpenAI-compatible: same library, different address
client = OpenAI(
    api_key=os.getenv("GROQ_API_KEY"),
    base_url="https://api.groq.com/openai/v1",
)

def generate_answer(query: str, chunks: list[dict]) -> dict:
    context = "\n\n".join(f"[{i+1}] {c['text']}" for i, c in enumerate(chunks))

    response = client.chat.completions.create(
        model="openai/gpt-oss-120b",
        temperature=0,
        response_format={"type": "json_object"},   # forces JSON — no rambling
        messages=[{
            "role": "system",
            "content": (
                "Answer ONLY from the numbered context. "
                "If not present, say 'Not found in your documents'. "
                'Output JSON: {"answer": "...", "citations": [numbers used]}'
            ),
        }, {
            "role": "user",
            "content": f"Context:\n{context}\n\nQuestion: {query}",
        }],
    )
    return json.loads(response.choices[0].message.content)   # {"answer":..., "citations":[...]}