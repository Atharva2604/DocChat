from fastapi import FastAPI

app = FastAPI(title="DocChat API")


@app.get("/health")
def health_check():
    return {"status": "ok"}

from app.db import test_connection

@app.get("/health/db")
def health_db():
    return {"db": test_connection()}   # ← add ()