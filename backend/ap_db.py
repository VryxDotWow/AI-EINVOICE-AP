from __future__ import annotations
from contextlib import contextmanager
from typing import Iterator
import psycopg
from psycopg.rows import dict_row
from backend.ap_config import settings

@contextmanager
def get_connection() -> Iterator[psycopg.Connection]:
    if not settings.DATABASE_URL:
        raise RuntimeError("DATABASE_URL is not configured. Copy .env.example to .env and set your PostgreSQL credentials.")
    conn = psycopg.connect(settings.DATABASE_URL, row_factory=dict_row)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

def database_ready() -> bool:
    try:
        with get_connection() as conn:
            conn.execute("SELECT 1")
        return True
    except Exception:
        return False
