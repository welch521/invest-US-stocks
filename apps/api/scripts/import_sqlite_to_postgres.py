#!/usr/bin/env python3
from __future__ import annotations

import argparse
import sqlite3
from pathlib import Path
import sys
from typing import Iterable

import psycopg
from psycopg.rows import dict_row

PROJECT_ROOT = Path(__file__).resolve().parents[3]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from apps.api.app.bootstrap import bootstrap_application
from apps.api.app.config import settings


TABLES = [
    ("reports", "report_id"),
    ("market_snapshots", "snapshot_id"),
    ("macro_snapshots", "macro_id"),
    ("asset_snapshots", "asset_snapshot_id"),
    ("holding_snapshots", "holding_snapshot_id"),
    ("news_events", "event_id"),
    ("trading_signals", "signal_id"),
    ("signal_reviews", "review_id"),
    ("delivery_logs", "delivery_id"),
]


def sqlite_rows(sqlite_path: Path, table: str) -> tuple[list[str], list[sqlite3.Row]]:
    conn = sqlite3.connect(sqlite_path)
    conn.row_factory = sqlite3.Row
    try:
        columns = [row[1] for row in conn.execute(f"PRAGMA table_info({table})")]
        rows = conn.execute(f"select * from {table}").fetchall()
        return columns, rows
    finally:
        conn.close()


def copy_table(pg_conn: psycopg.Connection, sqlite_path: Path, table: str, primary_key: str) -> int:
    columns, rows = sqlite_rows(sqlite_path, table)
    if not columns or not rows:
        return 0
    placeholders = ", ".join(["%s"] * len(columns))
    updates = ", ".join(f"{col} = excluded.{col}" for col in columns if col != primary_key)
    sql = (
        f"insert into {table} ({', '.join(columns)}) values ({placeholders}) "
        f"on conflict ({primary_key}) do update set {updates}"
    )
    values = [tuple(row[col] for col in columns) for row in rows]
    with pg_conn.cursor() as cur:
        cur.executemany(sql, values)
    return len(rows)


def main() -> int:
    parser = argparse.ArgumentParser(description="Import the local SQLite investment data into PostgreSQL.")
    parser.add_argument("--sqlite", default=str(PROJECT_ROOT / "investment_agent.db"))
    parser.add_argument("--database-url", default=settings.database_url)
    args = parser.parse_args()

    sqlite_path = Path(args.sqlite).expanduser().resolve()
    bootstrap_application()
    copied: dict[str, int] = {}
    with psycopg.connect(args.database_url, row_factory=dict_row) as pg_conn:
        for table, primary_key in TABLES:
            copied[table] = copy_table(pg_conn, sqlite_path, table, primary_key)
        pg_conn.commit()

    for table, count in copied.items():
        print(f"{table}: {count}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
