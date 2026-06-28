#!/usr/bin/env python3
import argparse
import datetime as dt
import pathlib
import re
import sqlite3
from collections import defaultdict
from typing import Optional, Tuple

from ingest_reports_to_sqlite import DB_PATH, ensure_db, upsert_many


ROOT = pathlib.Path(__file__).resolve().parent


def clean_text(text: Optional[str]) -> str:
    return (text or "").replace("`", "").replace(",", "").strip()


def first_number(text: Optional[str]) -> Optional[float]:
    cleaned = clean_text(text)
    match = re.search(r"-?\d+(?:\.\d+)?", cleaned)
    return float(match.group(0)) if match else None


def infer_review_style(signal: sqlite3.Row) -> str:
    signal_label = clean_text(signal["signal_label"])
    direction = clean_text(signal["direction"])
    if signal_label == "回避" or direction == "回避":
        return "avoid"
    if signal_label == "止损触发":
        return "risk_exit"
    current = signal["current_price_num"]
    target_1 = first_number(signal["target_1"])
    invalidation = first_number(signal["invalidation_level"])
    if current is None or target_1 is None or invalidation is None:
        return "unknown"
    if target_1 > current and invalidation < current:
        return "long"
    if target_1 < current and invalidation > current:
        return "short"
    return "unknown"


def compute_window_return(start_price: Optional[float], observations: list[dict], days_after: int) -> Tuple[Optional[float], Optional[str]]:
    if start_price is None:
        return None, None
    for row in observations:
        delta = (dt.date.fromisoformat(row["market_date"]) - dt.date.fromisoformat(observations[0]["signal_date"])).days
        if delta >= days_after and row["current_price_num"] is not None:
            result = ((row["current_price_num"] / start_price) - 1.0) * 100.0
            return round(result, 2), row["market_date"]
    return None, None


def build_reviews(conn: sqlite3.Connection, only_latest: bool = False) -> list[dict]:
    conn.row_factory = sqlite3.Row
    signal_rows = conn.execute(
        """
        select signal_id, market_date, symbol, current_price_num, signal_label, direction,
               trigger_text, entry_zone, invalidation_level, target_1, target_2,
               risk_level, confidence
        from trading_signals
        where current_price_num is not null
        order by market_date, symbol
        """
    ).fetchall()
    if not signal_rows:
        return []

    grouped: dict[str, list[sqlite3.Row]] = defaultdict(list)
    for row in signal_rows:
        grouped[row["symbol"]].append(row)

    max_signal_date = max(row["market_date"] for row in signal_rows)
    reviews: list[dict] = []

    for signal in signal_rows:
        if only_latest and signal["market_date"] != max_signal_date:
            continue
        future = [row for row in grouped[signal["symbol"]] if row["market_date"] > signal["market_date"]]
        review_date = future[-1]["market_date"] if future else signal["market_date"]
        style = infer_review_style(signal)
        invalidation = first_number(signal["invalidation_level"])
        target_1 = first_number(signal["target_1"])
        target_2 = first_number(signal["target_2"])
        triggered = None
        hit_stop = None
        hit_t1 = None
        hit_t2 = None

        future_prices = [row["current_price_num"] for row in future if row["current_price_num"] is not None]

        if style in {"long", "short"} and future_prices:
            triggered = 1
            if style == "long":
                hit_stop = int(any(price <= invalidation for price in future_prices)) if invalidation is not None else None
                hit_t1 = int(any(price >= target_1 for price in future_prices)) if target_1 is not None else None
                hit_t2 = int(any(price >= target_2 for price in future_prices)) if target_2 is not None else None
            else:
                hit_stop = int(any(price >= invalidation for price in future_prices)) if invalidation is not None else None
                hit_t1 = int(any(price <= target_1 for price in future_prices)) if target_1 is not None else None
                hit_t2 = int(any(price <= target_2 for price in future_prices)) if target_2 is not None else None

        enriched_future = []
        for row in future:
            copy = dict(row)
            copy["signal_date"] = signal["market_date"]
            enriched_future.append(copy)

        day_1_return, day_1_date = compute_window_return(signal["current_price_num"], enriched_future, 1)
        day_3_return, day_3_date = compute_window_return(signal["current_price_num"], enriched_future, 3)
        day_5_return, day_5_date = compute_window_return(signal["current_price_num"], enriched_future, 5)
        latest_price_num = future[-1]["current_price_num"] if future else signal["current_price_num"]
        latest_price_date = future[-1]["market_date"] if future else signal["market_date"]

        notes = []
        if style == "unknown":
            notes.append("目标位与失效位关系不足以可靠推断多空方向")
        elif style == "avoid":
            notes.append("该信号以回避或观察为主，不按标准多空入场复盘")
        elif style == "risk_exit":
            notes.append("该信号以止损/风险退出为主，重点观察后续是否继续恶化")
        else:
            notes.append(f"按 {style} 风格复盘")
        notes.append(f"最新可用后续价格日期：{latest_price_date}")
        if day_1_return is None:
            notes.append("1日窗口未完成")
        else:
            notes.append(f"1日窗口取 {day_1_date}")
        if day_3_return is None:
            notes.append("3日窗口未完成")
        else:
            notes.append(f"3日窗口取 {day_3_date}")
        if day_5_return is None:
            notes.append("5日窗口未完成")
        else:
            notes.append(f"5日窗口取 {day_5_date}")

        reviews.append(
            {
                "review_id": f"review_{signal['signal_id']}",
                "signal_id": signal["signal_id"],
                "review_date": review_date,
                "triggered": triggered,
                "hit_stop": hit_stop,
                "hit_t1": hit_t1,
                "hit_t2": hit_t2,
                "day_1_return": day_1_return,
                "day_3_return": day_3_return,
                "day_5_return": day_5_return,
                "latest_price_num": latest_price_num,
                "latest_price_date": latest_price_date,
                "review_style": style,
                "review_note": "；".join(notes),
            }
        )

    return reviews


def main() -> int:
    parser = argparse.ArgumentParser(description="Build signal review records from stored trading signals.")
    parser.add_argument("--db", default=str(DB_PATH), help="SQLite database path.")
    parser.add_argument("--latest-only", action="store_true", help="Only rebuild reviews for the latest signal date.")
    args = parser.parse_args()

    db_path = pathlib.Path(args.db).expanduser().resolve()
    with sqlite3.connect(db_path) as conn:
        ensure_db(conn)
        reviews = build_reviews(conn, only_latest=args.latest_only)
        upsert_many(conn, "signal_reviews", reviews)
        conn.commit()

    print(f"DB: {db_path}")
    print(f"Rebuilt signal reviews: {len(reviews)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
