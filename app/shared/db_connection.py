"""Pooled PostgreSQL access using the same managed-cursor pattern as IntelliCare."""
import logging
from contextlib import contextmanager
from typing import Generator
from psycopg import Cursor
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool
from app.config import get_settings

logger = logging.getLogger(__name__)
settings = get_settings()


class DBConnection:
    _pool: ConnectionPool | None = None

    def __init__(self):
        if DBConnection._pool is None:
            logger.info("Starting PostgreSQL pool min=%s max=%s", settings.DB_POOL_MIN, settings.DB_POOL_MAX)
            DBConnection._pool = ConnectionPool(
                conninfo=settings.DATABASE_URL,
                min_size=settings.DB_POOL_MIN,
                max_size=settings.DB_POOL_MAX,
                timeout=5.0,
                open=True,
            )
            DBConnection._pool.wait(timeout=10)

    @contextmanager
    def managed_cursor(self, row_factory=dict_row) -> Generator[Cursor, None, None]:
        if DBConnection._pool is None:
            raise RuntimeError("Database pool is not initialized")
        with DBConnection._pool.connection() as conn:
            with conn.cursor(row_factory=row_factory) as cur:
                yield cur

    @classmethod
    def close_pool(cls) -> None:
        if cls._pool is not None:
            cls._pool.close()
            cls._pool = None

    @classmethod
    def get_pool_status(cls) -> dict:
        if cls._pool is None:
            return {"status": "not_initialized"}
        stats = cls._pool.get_stats()
        return {"status": "active", **stats}
