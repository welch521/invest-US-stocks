#!/usr/bin/env python3
import argparse
import pathlib
import sqlite3
import sys


ROOT = pathlib.Path(__file__).resolve().parent
DB_PATH = ROOT / "investment_agent.db"


def fetch_all(conn: sqlite3.Connection, sql: str, params: tuple = ()) -> tuple[list[str], list[tuple]]:
    cur = conn.execute(sql, params)
    columns = [desc[0] for desc in cur.description]
    rows = cur.fetchall()
    return columns, rows


def print_table(columns: list[str], rows: list[tuple]) -> None:
    if not rows:
        print("No rows.")
        return
    widths = [len(col) for col in columns]
    for row in rows:
        for i, value in enumerate(row):
            widths[i] = max(widths[i], len("" if value is None else str(value)))
    header = " | ".join(col.ljust(widths[i]) for i, col in enumerate(columns))
    divider = "-+-".join("-" * widths[i] for i in range(len(columns)))
    print(header)
    print(divider)
    for row in rows:
        print(" | ".join(("" if value is None else str(value)).ljust(widths[i]) for i, value in enumerate(row)))


def main() -> int:
    parser = argparse.ArgumentParser(description="Query the investment agent SQLite database.")
    parser.add_argument("--db", default=str(DB_PATH), help="SQLite database path.")
    parser.add_argument(
        "--view",
        choices=["reports", "holdings", "signals", "reviews", "review_stats", "deliveries", "summary"],
        default="summary",
        help="Which view to print.",
    )
    parser.add_argument("--limit", type=int, default=10, help="Row limit for list views.")
    parser.add_argument("--date", help="Optional market date filter, e.g. 2026-06-13.")
    args = parser.parse_args()

    db_path = pathlib.Path(args.db).expanduser().resolve()
    if not db_path.exists():
        print(f"Database not found: {db_path}", file=sys.stderr)
        return 1

    with sqlite3.connect(db_path) as conn:
        if args.view == "summary":
            columns, rows = fetch_all(
                conn,
                """
                select 'reports' as table_name, count(*) as row_count from reports
                union all
                select 'market_snapshots', count(*) from market_snapshots
                union all
                select 'holding_snapshots', count(*) from holding_snapshots
                union all
                select 'trading_signals', count(*) from trading_signals
                union all
                select 'signal_reviews', count(*) from signal_reviews
                union all
                select 'delivery_logs', count(*) from delivery_logs
                """,
            )
        elif args.view == "reports":
            sql = """
                select report_date, title, market_status, generated_at
                from reports
            """
            params = ()
            if args.date:
                sql += " where report_date = ?"
                params = (args.date,)
            sql += " order by report_date desc limit ?"
            columns, rows = fetch_all(conn, sql, params + (args.limit,))
        elif args.view == "holdings":
            sql = """
                select market_date, symbol, action_label, key_level, do_first, avoid_first
                from holding_snapshots
            """
            params = ()
            if args.date:
                sql += " where market_date = ?"
                params = (args.date,)
            sql += " order by market_date desc, symbol limit ?"
            columns, rows = fetch_all(conn, sql, params + (args.limit,))
        elif args.view == "signals":
            sql = """
                select market_date, symbol, current_price_num, signal_label, strength, direction, target_1, target_2
                from trading_signals
            """
            params = ()
            if args.date:
                sql += " where market_date = ?"
                params = (args.date,)
            sql += " order by market_date desc, symbol limit ?"
            columns, rows = fetch_all(conn, sql, params + (args.limit,))
        elif args.view == "reviews":
            sql = """
                select ts.market_date, ts.symbol, sr.review_style, sr.hit_stop, sr.hit_t1, sr.hit_t2,
                       sr.day_1_return, sr.day_3_return, sr.day_5_return, sr.latest_price_date, sr.latest_price_num
                from signal_reviews sr
                join trading_signals ts on ts.signal_id = sr.signal_id
            """
            params = ()
            if args.date:
                sql += " where ts.market_date = ?"
                params = (args.date,)
            sql += " order by ts.market_date desc, ts.symbol limit ?"
            columns, rows = fetch_all(conn, sql, params + (args.limit,))
        elif args.view == "review_stats":
            sql = """
                select
                    ts.symbol,
                    count(*) as signal_count,
                    sum(case when sr.day_3_return is not null then 1 else 0 end) as completed_3d,
                    round(avg(case when sr.review_style = 'long' then sr.day_3_return end), 2) as avg_3d_return_pct,
                    round(avg(case when sr.review_style = 'long' then sr.day_5_return end), 2) as avg_5d_return_pct,
                    round(100.0 * avg(case when sr.review_style = 'long' and sr.hit_t1 is not null then sr.hit_t1 end), 1) as t1_hit_rate_pct,
                    round(100.0 * avg(case when sr.review_style = 'long' and sr.hit_stop is not null then sr.hit_stop end), 1) as stop_hit_rate_pct,
                    max(ts.market_date) as latest_signal_date,
                    max(sr.latest_price_date) as latest_review_price_date
                from signal_reviews sr
                join trading_signals ts on ts.signal_id = sr.signal_id
            """
            params = ()
            if args.date:
                sql += " where ts.market_date = ?"
                params = (args.date,)
            sql += " group by ts.symbol order by latest_signal_date desc, ts.symbol limit ?"
            columns, rows = fetch_all(conn, sql, params + (args.limit,))
        else:
            sql = """
                select sent_at, channel, delivery_type, success, report_id, recipient, error_message
                from delivery_logs
            """
            params = ()
            sql += " order by sent_at desc limit ?"
            columns, rows = fetch_all(conn, sql, (args.limit,))

    print_table(columns, rows)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
