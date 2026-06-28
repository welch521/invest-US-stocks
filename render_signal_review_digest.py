#!/usr/bin/env python3
import argparse
import pathlib
import sqlite3
import sys


ROOT = pathlib.Path(__file__).resolve().parent
DB_PATH = ROOT / "investment_agent.db"


def load_rows(conn: sqlite3.Connection, limit: int) -> tuple[list[sqlite3.Row], list[sqlite3.Row]]:
    conn.row_factory = sqlite3.Row
    stats = conn.execute(
        """
        select
            ts.symbol,
            count(*) as signal_count,
            sum(case when sr.day_3_return is not null then 1 else 0 end) as completed_3d,
            round(avg(case when sr.review_style = 'long' then sr.day_3_return end), 2) as avg_3d_return_pct,
            round(avg(case when sr.review_style = 'long' then sr.day_5_return end), 2) as avg_5d_return_pct,
            round(100.0 * avg(case when sr.review_style = 'long' and sr.hit_t1 is not null then sr.hit_t1 end), 1) as t1_hit_rate_pct,
            round(100.0 * avg(case when sr.review_style = 'long' and sr.hit_stop is not null then sr.hit_stop end), 1) as stop_hit_rate_pct,
            max(ts.market_date) as latest_signal_date
        from signal_reviews sr
        join trading_signals ts on ts.signal_id = sr.signal_id
        group by ts.symbol
        order by latest_signal_date desc, ts.symbol
        limit ?
        """,
        (limit,),
    ).fetchall()

    latest = conn.execute(
        """
        select
            ts.market_date,
            ts.symbol,
            ts.signal_label,
            sr.review_style,
            sr.day_3_return,
            sr.day_5_return,
            sr.hit_t1,
            sr.hit_stop,
            sr.latest_price_date
        from signal_reviews sr
        join trading_signals ts on ts.signal_id = sr.signal_id
        where ts.market_date = (select max(market_date) from trading_signals)
        order by ts.symbol
        """
    ).fetchall()
    return stats, latest


def fmt_pct(value) -> str:
    if value is None:
        return "n/a"
    return f"{value}%"


def build_digest(stats: list[sqlite3.Row], latest: list[sqlite3.Row]) -> str:
    lines = []
    lines.append("## 信号复盘摘要卡")
    lines.append("")
    lines.append("### 持仓级统计")
    lines.append("")
    for row in stats:
        lines.append(
            f"- {row['symbol']}：样本 {row['signal_count']}，3日窗口完成 {row['completed_3d']}，"
            f"平均3日收益 {fmt_pct(row['avg_3d_return_pct'])}，平均5日收益 {fmt_pct(row['avg_5d_return_pct'])}，"
            f"T1 命中率 {fmt_pct(row['t1_hit_rate_pct'])}，止损触发率 {fmt_pct(row['stop_hit_rate_pct'])}"
        )
    lines.append("")
    lines.append("### 最新信号状态")
    lines.append("")
    for row in latest:
        lines.append(
            f"- {row['symbol']}｜{row['signal_label']}｜复盘风格 {row['review_style']}｜"
            f"3日 {fmt_pct(row['day_3_return'])}｜5日 {fmt_pct(row['day_5_return'])}｜"
            f"T1 {row['hit_t1'] if row['hit_t1'] is not None else 'n/a'}｜"
            f"止损 {row['hit_stop'] if row['hit_stop'] is not None else 'n/a'}｜"
            f"最新价格日期 {row['latest_price_date']}"
        )
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="Render a Markdown digest from signal review data.")
    parser.add_argument("--db", default=str(DB_PATH), help="SQLite database path.")
    parser.add_argument("--limit", type=int, default=20, help="Symbol limit for stats section.")
    args = parser.parse_args()

    db_path = pathlib.Path(args.db).expanduser().resolve()
    if not db_path.exists():
        print(f"Database not found: {db_path}", file=sys.stderr)
        return 1

    with sqlite3.connect(db_path) as conn:
        stats, latest = load_rows(conn, args.limit)

    print(build_digest(stats, latest))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
