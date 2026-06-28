#!/usr/bin/env python3
import argparse
import datetime as dt
import pathlib
import re
import sqlite3
from typing import Iterable, Optional


ROOT = pathlib.Path(__file__).resolve().parent
SCHEMA_PATH = ROOT / "investment_agent_schema.sql"
DB_PATH = ROOT / "investment_agent.db"
REPORT_GLOB = "美股收盘日报-*.md"
MAILER_ROOT = pathlib.Path.home() / ".codex-mailer"


def read_text(path: pathlib.Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def normalize_text(text: str) -> str:
    text = text.replace("`", "")
    text = re.sub(r"\[S\d+\]", "", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def extract_section(text: str, heading: str) -> str:
    pattern = re.compile(rf"(^###+?\s+{re.escape(heading)}.*?)(?=^##+\s+|\Z)", re.M | re.S)
    match = pattern.search(text)
    return match.group(1).strip() if match else ""


def extract_section_startswith(text: str, heading_prefix: str) -> str:
    pattern = re.compile(r"^(###+?)\s+(.+)$", re.M)
    matches = list(pattern.finditer(text))
    for i, match in enumerate(matches):
        title = match.group(2).strip()
        if not title.startswith(heading_prefix):
            continue
        start = match.start()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        return text[start:end].strip()
    return ""


def extract_after_label(text: str, label: str) -> str:
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith(label):
            return normalize_text(stripped.split("：", 1)[1] if "：" in stripped else stripped)
    return ""


def parse_markdown_table(section: str) -> list[list[str]]:
    rows = []
    for line in section.splitlines():
        stripped = line.strip()
        if not stripped.startswith("|"):
            continue
        parts = [part.strip() for part in stripped.strip("|").split("|")]
        if not parts or all(set(part) <= {"-", " "} for part in parts):
            continue
        rows.append(parts)
    return rows


def first_inline_code(text: str) -> str:
    match = re.search(r"`([^`]+)`", text)
    return normalize_text(match.group(1)) if match else ""


def first_number(text: str) -> Optional[float]:
    if not text:
        return None
    cleaned = text.replace(",", "").replace("`", "")
    match = re.search(r"-?\d+(?:\.\d+)?", cleaned)
    return float(match.group(0)) if match else None


def first_percent(text: str) -> Optional[float]:
    if not text:
        return None
    cleaned = text.replace(",", "").replace("`", "").replace("%", "")
    match = re.search(r"[-+]?\d+(?:\.\d+)?", cleaned)
    return float(match.group(0)) if match else None


def extract_report_meta(text: str, path: pathlib.Path) -> dict:
    title = next((line.strip("# ").strip() for line in text.splitlines() if line.startswith("# ")), path.stem)
    report_date_match = re.search(r"(\d{4}-\d{2}-\d{2})", path.stem)
    market_date_match = re.search(r"美东时间\s+(\d{4}-\d{2}-\d{2})", text)
    market_status_match = re.search(r"市场状态：(.+)", text)
    confidence_match = re.search(r"核心判断置信度：(.+)", text)
    summary_section = extract_section(text, "0. 今日一句话总结")
    summary_body = normalize_text("\n".join(summary_section.splitlines()[1:6])) if summary_section else ""
    return {
        "report_id": f"report_{report_date_match.group(1).replace('-', '')}_close" if report_date_match else f"report_{path.stem}",
        "report_type": "close_report",
        "report_date": report_date_match.group(1) if report_date_match else "",
        "market_date": market_date_match.group(1) if market_date_match else "",
        "market_status": market_status_match.group(1).strip() if market_status_match else "",
        "title": title,
        "summary": summary_body,
        "markdown_path": str(path.resolve()),
        "generated_at": dt.datetime.fromtimestamp(path.stat().st_mtime).isoformat(timespec="seconds"),
    }


def extract_market_snapshot(text: str, report_date: str) -> dict:
    panel = extract_section(text, "A0. 30 秒决策面板")
    a1 = extract_section(text, "A1. 市场红绿灯")
    a8 = extract_section(text, "A8. 综合风险等级")
    return {
        "snapshot_id": f"market_{report_date.replace('-', '')}",
        "market_date": report_date,
        "status": extract_after_label(text, "市场状态"),
        "traffic_light": (first_inline_code(a1).split("：", 1)[0] if first_inline_code(a1) else ""),
        "risk_level": first_inline_code(a8),
        "style_summary": extract_after_label(panel, "风格判断") if panel else "",
        "confidence": extract_after_label(text, "核心判断置信度"),
    }


def iter_holding_snapshots(text: str, report_date: str, close_map: Optional[dict[str, Optional[float]]] = None) -> Iterable[dict]:
    section = extract_section(text, "A6.1 我的持仓行动卡")
    rows = parse_markdown_table(section)
    if len(rows) < 2:
        return []
    results = []
    for row in rows[1:]:
        if len(row) < 5:
            continue
        symbol = row[0]
        results.append(
            {
                "holding_snapshot_id": f"holding_{report_date.replace('-', '')}_{symbol}",
                "market_date": report_date,
                "symbol": symbol,
                "close_price": close_map.get(symbol) if close_map else None,
                "relative_strength_text": None,
                "trend_label": None,
                "risk_level": None,
                "action_label": row[1],
                "key_level": row[2],
                "do_first": row[3],
                "avoid_first": row[4],
            }
        )
    return results


def iter_asset_snapshots(text: str, report_date: str) -> Iterable[dict]:
    results: list[dict] = []
    market_section = extract_section_startswith(text, "1.")
    market_rows = parse_markdown_table(market_section)
    if len(market_rows) >= 2:
        for row in market_rows[1:]:
            if len(row) < 3:
                continue
            symbol = row[0].strip()
            results.append(
                {
                    "asset_snapshot_id": f"asset_{report_date.replace('-', '')}_{symbol}",
                    "market_date": report_date,
                    "symbol": symbol,
                    "asset_type": infer_asset_type(symbol),
                    "close_price": first_number(row[1]),
                    "day_change_pct": first_percent(row[2]),
                    "high_price": first_number(row[3]) if len(row) > 3 else None,
                    "low_price": first_number(row[3].split("-", 1)[1]) if len(row) > 3 and "-" in row[3] else (first_number(row[4]) if len(row) > 4 else None),
                    "volume": None,
                    "ma20": None,
                    "ma50": None,
                    "ma100": None,
                    "ma200": None,
                    "rsi": None,
                }
            )

    signal_rows = parse_markdown_table(extract_section(text, "15.2 我的持仓交易信号"))
    if len(signal_rows) >= 2:
        header = signal_rows[0]
        index = {name: i for i, name in enumerate(header)}
        for row in signal_rows[1:]:
            if len(row) < len(header):
                continue
            symbol = row[index["股票"]].strip()
            results.append(
                {
                    "asset_snapshot_id": f"asset_{report_date.replace('-', '')}_{symbol}",
                    "market_date": report_date,
                    "symbol": symbol,
                    "asset_type": infer_asset_type(symbol),
                    "close_price": first_number(row[index["当前价"]]),
                    "day_change_pct": None,
                    "high_price": None,
                    "low_price": None,
                    "volume": None,
                    "ma20": None,
                    "ma50": None,
                    "ma100": None,
                    "ma200": None,
                    "rsi": None,
                }
            )

    deduped: dict[str, dict] = {}
    for row in results:
        deduped[row["asset_snapshot_id"]] = row
    return list(deduped.values())


def infer_asset_type(symbol: str) -> str:
    if symbol in {"Dow Jones", "S&P 500", "Nasdaq Composite", "VIX"}:
        return "index"
    if "/" in symbol or symbol in {"QQQ", "IWM", "SMH", "SPY", "XLF", "XLI", "XLV", "XLC", "IGV", "XLK", "XLY"}:
        return "etf"
    return "equity"


def extract_macro_snapshot(text: str, report_date: str) -> dict:
    treasury_rows = parse_markdown_table(extract_section(text, "3.1 美债收益率"))
    treasury_map = {row[0]: row[1] for row in treasury_rows[1:] if len(row) >= 2}
    cross_rows = parse_markdown_table(extract_section(text, "3.3 美元、黄金、原油、加密货币"))
    cross_map = {row[0]: row[1] for row in cross_rows[1:] if len(row) >= 2}
    data_rows = parse_markdown_table(extract_section(text, "3.4 当日重要经济数据"))

    macro = {
        "macro_id": f"macro_{report_date.replace('-', '')}",
        "market_date": report_date,
        "pce_yoy": None,
        "core_pce_yoy": None,
        "gdp_value": None,
        "treasury_2y": first_number(treasury_map.get("2Y 美债收益率", "")),
        "treasury_10y": first_number(treasury_map.get("10Y 美债收益率", "")),
        "treasury_30y": first_number(treasury_map.get("30Y 美债收益率", "")),
        "dxy": first_number(cross_map.get("DXY 美元指数", "")),
        "gold": first_number(cross_map.get("黄金", "")),
        "wti": first_number(cross_map.get("WTI 原油", "")),
        "brent": first_number(cross_map.get("Brent 原油", "")),
    }

    for row in data_rows[1:]:
        if len(row) < 2:
            continue
        key = row[0]
        value = row[1]
        if "PCE" in key and "核心" not in key:
            macro["pce_yoy"] = first_percent(value)
        elif "核心" in key and "PCE" in key:
            macro["core_pce_yoy"] = first_percent(value)
        elif "GDP" in key:
            macro["gdp_value"] = first_percent(value) or first_number(value)
    return macro


def iter_trading_signals(text: str, report_date: str) -> Iterable[dict]:
    section = extract_section(text, "15.2 我的持仓交易信号")
    rows = parse_markdown_table(section)
    if len(rows) < 2:
        return []
    header = rows[0]
    index = {name: i for i, name in enumerate(header)}
    required = ["股票", "当前价", "信号", "强度", "方向", "入场触发", "入场区间", "止损 / 失效", "T1", "T2", "风险收益比", "仓位建议", "风险等级", "周期", "置信度"]
    results = []
    for row in rows[1:]:
        if len(row) < len(header):
            continue
        symbol = row[index["股票"]]
        def value(name: str) -> str:
            return row[index[name]].strip() if name in index and index[name] < len(row) else ""
        results.append(
            {
                "signal_id": f"signal_{report_date.replace('-', '')}_{symbol}",
                "market_date": report_date,
                "symbol": symbol,
                "current_price_text": value("当前价"),
                "current_price_num": first_number(value("当前价")),
                "signal_label": value("信号"),
                "strength": value("强度"),
                "direction": value("方向"),
                "trigger_text": value("入场触发"),
                "entry_zone": value("入场区间"),
                "invalidation_level": value("止损 / 失效"),
                "target_1": value("T1"),
                "target_2": value("T2"),
                "risk_reward_text": value("风险收益比"),
                "position_sizing_text": value("仓位建议"),
                "risk_level": value("风险等级"),
                "confidence": value("置信度"),
            }
        )
    return results


def parse_delivery_logs() -> list[dict]:
    logs = []
    paths = [ROOT / "email_push.log", MAILER_ROOT / "email_push.log"]
    seen = set()
    pattern = re.compile(r"^\[(?P<ts>[^\]]+)\]\s+Email sent successfully to (?P<recipient>.+?) with attachment (?P<detail>.+)\.$")
    fail_pattern = re.compile(r"^\[(?P<ts>[^\]]+)\]\s+Email send failed:\s+(?P<err>.+)$")
    for path in paths:
        if not path.exists():
            continue
        for line in read_text(path).splitlines():
            m = pattern.match(line)
            if m:
                ts = m.group("ts")
                detail = m.group("detail")
                report_id = None
                delivery_type = "custom_body"
                if detail.startswith("美股收盘日报-") and detail.endswith(".md"):
                    date_match = re.search(r"(\d{4}-\d{2}-\d{2})", detail)
                    if date_match:
                        report_id = f"report_{date_match.group(1).replace('-', '')}_close"
                        delivery_type = "report_email"
                key = ("ok", ts, detail)
                if key in seen:
                    continue
                seen.add(key)
                logs.append(
                    {
                        "delivery_id": f"delivery_{ts.replace(':', '').replace(' ', '_')}_{len(logs)}",
                        "report_id": report_id,
                        "channel": "email",
                        "recipient": m.group("recipient"),
                        "delivery_type": delivery_type,
                        "success": 1,
                        "sent_at": ts,
                        "error_message": None,
                    }
                )
                continue
            mf = fail_pattern.match(line)
            if mf:
                ts = mf.group("ts")
                err = mf.group("err")
                key = ("fail", ts, err)
                if key in seen:
                    continue
                seen.add(key)
                logs.append(
                    {
                        "delivery_id": f"delivery_{ts.replace(':', '').replace(' ', '_')}_{len(logs)}",
                        "report_id": None,
                        "channel": "email",
                        "recipient": None,
                        "delivery_type": "send_failure",
                        "success": 0,
                        "sent_at": ts,
                        "error_message": err,
                    }
                )
    return logs


def upsert_many(conn: sqlite3.Connection, table: str, rows: list[dict]) -> None:
    if not rows:
        return
    columns = list(rows[0].keys())
    placeholders = ", ".join("?" for _ in columns)
    sql = f"INSERT OR REPLACE INTO {table} ({', '.join(columns)}) VALUES ({placeholders})"
    values = [tuple(row.get(column) for column in columns) for row in rows]
    conn.executemany(sql, values)


def ensure_db(conn: sqlite3.Connection) -> None:
    conn.executescript(read_text(SCHEMA_PATH))
    ensure_column(conn, "trading_signals", "current_price_text", "TEXT")
    ensure_column(conn, "trading_signals", "current_price_num", "REAL")
    ensure_column(conn, "signal_reviews", "latest_price_num", "REAL")
    ensure_column(conn, "signal_reviews", "latest_price_date", "TEXT")
    ensure_column(conn, "signal_reviews", "review_style", "TEXT")


def ensure_column(conn: sqlite3.Connection, table: str, column: str, definition: str) -> None:
    existing = {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}
    if column in existing:
        return
    try:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")
    except sqlite3.OperationalError as exc:
        if "duplicate column name" not in str(exc).lower():
            raise


def ingest_reports(conn: sqlite3.Connection, report_paths: list[pathlib.Path]) -> dict:
    counts = {
        "reports": 0,
        "market_snapshots": 0,
        "macro_snapshots": 0,
        "asset_snapshots": 0,
        "holding_snapshots": 0,
        "trading_signals": 0,
    }
    for path in report_paths:
        text = read_text(path)
        meta = extract_report_meta(text, path)
        upsert_many(conn, "reports", [meta])
        counts["reports"] += 1

        if meta["report_date"]:
            market_snapshot = extract_market_snapshot(text, meta["report_date"])
            upsert_many(conn, "market_snapshots", [market_snapshot])
            counts["market_snapshots"] += 1

            signals = list(iter_trading_signals(text, meta["report_date"]))
            upsert_many(conn, "trading_signals", signals)
            counts["trading_signals"] += len(signals)

            close_map = {row["symbol"]: row["current_price_num"] for row in signals}
            holdings = list(iter_holding_snapshots(text, meta["report_date"], close_map))
            upsert_many(conn, "holding_snapshots", holdings)
            counts["holding_snapshots"] += len(holdings)

            macro_snapshot = extract_macro_snapshot(text, meta["report_date"])
            upsert_many(conn, "macro_snapshots", [macro_snapshot])
            counts["macro_snapshots"] += 1

            assets = list(iter_asset_snapshots(text, meta["report_date"]))
            upsert_many(conn, "asset_snapshots", assets)
            counts["asset_snapshots"] += len(assets)
    return counts


def ingest_delivery_logs(conn: sqlite3.Connection) -> int:
    logs = parse_delivery_logs()
    upsert_many(conn, "delivery_logs", logs)
    return len(logs)


def main() -> int:
    parser = argparse.ArgumentParser(description="Ingest market reports into SQLite.")
    parser.add_argument("--db", default=str(DB_PATH), help="SQLite database path.")
    parser.add_argument("--limit", type=int, help="Only ingest the latest N reports.")
    args = parser.parse_args()

    db_path = pathlib.Path(args.db).expanduser().resolve()
    report_paths = sorted(ROOT.glob(REPORT_GLOB))
    if args.limit:
        report_paths = report_paths[-args.limit :]

    with sqlite3.connect(db_path) as conn:
        ensure_db(conn)
        counts = ingest_reports(conn, report_paths)
        delivery_count = ingest_delivery_logs(conn)
        conn.commit()

    print(f"DB: {db_path}")
    print(f"Imported reports: {counts['reports']}")
    print(f"Imported market snapshots: {counts['market_snapshots']}")
    print(f"Imported macro snapshots: {counts['macro_snapshots']}")
    print(f"Imported asset snapshots: {counts['asset_snapshots']}")
    print(f"Imported holding snapshots: {counts['holding_snapshots']}")
    print(f"Imported trading signals: {counts['trading_signals']}")
    print(f"Imported delivery logs: {delivery_count}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
