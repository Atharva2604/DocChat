import os
from sqlalchemy import create_engine, text

DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "postgresql://docchat:docchat@localhost:5432/docchat"  # native-run fallback
)
engine = create_engine(DATABASE_URL)

def test_connection():
    with engine.connect() as conn:
        return conn.execute(text("SELECT 1")).scalar()