from __future__ import annotations

import json
from contextlib import contextmanager
from typing import Any, Iterable
from urllib.parse import urlparse

import psycopg
from psycopg.rows import dict_row

from .config import settings


@contextmanager
def get_conn():
    parsed = urlparse(settings.database_url)
    if parsed.hostname == "postgres":
        raise RuntimeError(
            "DATABASE_URL is using host 'postgres'. That host only works inside docker-compose. "
            "For local startup, set DATABASE_URL to 127.0.0.1 or localhost."
        )
    conn = psycopg.connect(settings.database_url, row_factory=dict_row)
    try:
        yield conn
    finally:
        conn.close()


def fetch_all(sql: str, params: Iterable[Any] | None = None) -> list[dict[str, Any]]:
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, params or ())
            return list(cur.fetchall())


def fetch_one(sql: str, params: Iterable[Any] | None = None) -> dict[str, Any] | None:
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, params or ())
            row = cur.fetchone()
            return dict(row) if row else None


def execute(sql: str, params: Iterable[Any] | None = None) -> None:
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, params or ())
        conn.commit()


def execute_many(sql: str, rows: list[tuple[Any, ...]]) -> None:
    if not rows:
        return
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.executemany(sql, rows)
        conn.commit()


def to_json_text(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False)


def from_json_text(value: str | None, default: Any) -> Any:
    if not value:
        return default
    try:
        return json.loads(value)
    except json.JSONDecodeError:
        return default
