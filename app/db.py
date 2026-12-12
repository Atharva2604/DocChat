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

from sqlalchemy.orm import sessionmaker, Session

SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)

def get_db():
    db = SessionLocal()
    try:
        yield db          # hand the session to the route
    finally:
        db.close()        # always close, even if route crashes