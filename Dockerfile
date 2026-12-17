# ── stage 1: build the React app ────────────────────────────────────────────
FROM node:20-slim AS frontend
WORKDIR /build

COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund

COPY frontend/ ./
RUN npm run build


# ── stage 2: runtime ────────────────────────────────────────────────────────
FROM python:3.12-slim
WORKDIR /app

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    HF_HOME=/app/.cache/huggingface \
    FASTEMBED_CACHE_PATH=/app/.cache/fastembed \
    RERANK_ENABLED=false

# libpq → psycopg2, curl → healthcheck, build-essential → compiled deps
RUN apt-get update && apt-get install -y --no-install-recommends \
        build-essential libpq-dev curl \
    && rm -rf /var/lib/apt/lists/*

# heavy layer first so it stays cached while app code changes
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# bake the ONNX models into the image — the container never downloads at runtime
RUN python -c "from fastembed import TextEmbedding; from fastembed.rerank.cross_encoder import TextCrossEncoder; TextEmbedding(model_name='sentence-transformers/all-MiniLM-L6-v2'); TextCrossEncoder(model_name='Xenova/ms-marco-MiniLM-L-6-v2')"

COPY alembic.ini ./
COPY alembic ./alembic
COPY app ./app
COPY entrypoint.sh ./

# the built SPA — served by FastAPI, so one origin, no CORS in production
COPY --from=frontend /build/dist ./static

RUN chmod +x entrypoint.sh

# Hugging Face Spaces expects the app on 7860; Render/other hosts set $PORT
ENV PORT=7860
EXPOSE 7860

ENTRYPOINT ["./entrypoint.sh"]
