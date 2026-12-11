# DocChat

FastAPI application with PostgreSQL and Redis.

## Getting Started

1. Update `.env` with your secrets (e.g., `OPENAI_API_KEY`).
2. Start the services:
   ```bash
   docker compose up --build
   ```
3. Visit `http://localhost:8000/health` or `http://localhost:8000/docs`.
