#!/usr/bin/env python3
import argparse
import datetime as dt
import html
import json
import os
import pathlib
import re
import shutil
import sqlite3
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Dict, List, Optional
from urllib.parse import urlparse


ROOT = pathlib.Path(__file__).resolve().parent
DB_PATH = ROOT / "investment_agent.db"
REPORT_GLOB = "美股收盘日报-*.md"
STATIC_DIR = ROOT / "site_static"
TITLE = "Pulse Deck | 美股投研报告"

TRAFFIC_SCORES = {"绿": 3, "黄绿": 2.5, "黄": 2, "橙": 1.5, "红": 1}
RISK_SCORES = {"低": 1, "中": 2, "中高": 3, "高": 4}
ACTION_SCORES = {
    "加仓候选": 5,
    "买入候选": 5,
    "持有": 4,
    "等确认": 3,
    "持有 / 等确认": 3,
    "减仓观察": 2,
    "止损触发": 1,
    "回避": 0,
}
ACTION_COLORS = {
    "加仓候选": "#167c67",
    "买入候选": "#167c67",
    "持有": "#2d8f78",
    "等确认": "#d89b2b",
    "持有 / 等确认": "#d89b2b",
    "减仓观察": "#c05d2c",
    "止损触发": "#983628",
    "回避": "#5b5148",
}


def read_text(path: pathlib.Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def normalize_text(text: str) -> str:
    text = text.replace("`", "")
    text = re.sub(r"\[S\d+\]", "", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def discover_report_files() -> List[pathlib.Path]:
    def sort_key(path: pathlib.Path) -> str:
        match = re.search(r"(\d{4}-\d{2}-\d{2})", path.stem)
        return match.group(1) if match else path.stem

    return sorted(ROOT.glob(REPORT_GLOB), key=sort_key, reverse=True)


def parse_report_date(path: pathlib.Path) -> str:
    match = re.search(r"(\d{4}-\d{2}-\d{2})", path.stem)
    return match.group(1) if match else path.stem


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


def parse_markdown_table(section: str) -> List[List[str]]:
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


def parse_bullets(section: str) -> List[str]:
    items = []
    for line in section.splitlines():
        stripped = line.strip()
        if re.match(r"^[-*]\s+", stripped):
            items.append(re.sub(r"^[-*]\s+", "", stripped))
        elif re.match(r"^\d+\.\s+", stripped):
            items.append(re.sub(r"^\d+\.\s+", "", stripped))
    return items


def parse_report_metadata(path: pathlib.Path) -> Dict[str, str]:
    text = read_text(path)
    title = next((line.strip("# ").strip() for line in text.splitlines() if line.startswith("# ")), path.stem)
    cutoff_line = next((line.strip() for line in text.splitlines() if line.startswith("数据截至：")), "")
    market_status = extract_after_label(text, "市场状态")
    summary = normalize_text("\n".join(extract_section(text, "0. 今日一句话总结").splitlines()[1:4]))
    return {
        "date": parse_report_date(path),
        "title": title,
        "market_status": market_status,
        "cutoff": cutoff_line.replace("数据截至：", "").strip(),
        "summary": summary,
        "path": str(path),
    }


def first_number(text: str) -> Optional[float]:
    if not text:
        return None
    cleaned = text.replace(",", "").replace("`", "")
    match = re.search(r"-?\d+(?:\.\d+)?", cleaned)
    return float(match.group(0)) if match else None


def traffic_score(value: str) -> float:
    return TRAFFIC_SCORES.get((value or "").strip(), 0)


def risk_score(value: str) -> float:
    return RISK_SCORES.get((value or "").strip(), 0)


def action_score(value: str) -> float:
    return ACTION_SCORES.get((value or "").strip(), 0)


def action_color(value: str) -> str:
    return ACTION_COLORS.get((value or "").strip(), "#7b6b5c")


def slugify_token(value: str) -> str:
    token = re.sub(r"[^a-zA-Z0-9\u4e00-\u9fff]+", "-", value.strip().lower())
    return token.strip("-") or "na"


def load_report(path: pathlib.Path) -> Dict[str, object]:
    text = read_text(path)
    metadata = parse_report_metadata(path)

    panel = extract_section(text, "A0. 30 秒决策面板")
    holdings = parse_bullets(panel)
    holdings = [item for item in holdings if any(symbol in item for symbol in ["INTC", "FF", "GOOG", "BABA"])]
    three_points = []
    in_three_points = False
    for line in panel.splitlines():
        stripped = line.strip()
        if stripped.startswith("三大观察点"):
            in_three_points = True
            continue
        if in_three_points:
            if re.match(r"^\d+\.\s+", stripped):
                three_points.append(re.sub(r"^\d+\.\s+", "", stripped))
            elif stripped.startswith("### "):
                break

    action_card_rows = parse_markdown_table(extract_section(text, "A6.1 我的持仓行动卡"))
    signal_rows = parse_markdown_table(extract_section(text, "15.2 我的持仓交易信号"))
    watch_rows = parse_markdown_table(extract_section(text, "A7. 明日观察 Top 10"))

    return {
        "metadata": metadata,
        "text": text,
        "traffic_light": extract_after_label(panel, "市场灯号") or extract_after_label(text, "市场灯号"),
        "risk_level": extract_after_label(panel, "综合风险") or extract_after_label(text, "综合风险"),
        "style_summary": extract_after_label(panel, "风格判断"),
        "action_cards": action_card_rows[1:] if len(action_card_rows) > 1 else [],
        "signals": signal_rows[1:] if len(signal_rows) > 1 else [],
        "watchlist": watch_rows[1:] if len(watch_rows) > 1 else [],
        "holdings": holdings,
        "three_points": three_points[:3],
    }


def action_cards_as_objects(rows: List[List[str]], market_date: str) -> List[Dict[str, object]]:
    items = []
    for row in rows:
        if len(row) < 5:
            continue
        items.append(
            {
                "market_date": market_date,
                "symbol": row[0],
                "action_label": row[1],
                "key_level": row[2],
                "do_first": row[3],
                "avoid_first": row[4],
            }
        )
    return items


def signal_rows_as_objects(rows: List[List[str]], market_date: str) -> List[Dict[str, object]]:
    items = []
    for row in rows:
        if len(row) < 15:
            continue
        items.append(
            {
                "market_date": market_date,
                "symbol": row[0],
                "current_price_text": row[1],
                "signal_label": row[2],
                "strength": row[3],
                "direction": row[4],
                "trigger_text": row[5],
                "entry_zone": row[6],
                "invalidation_level": row[7],
                "target_1": row[8],
                "target_2": row[9],
                "risk_reward_text": row[10],
                "position_sizing_text": row[11],
                "risk_level": row[12],
                "cycle": row[13],
                "confidence": row[14],
            }
        )
    return items


def markdown_inline(text: str) -> str:
    escaped = html.escape(text)
    escaped = re.sub(r"`([^`]+)`", r"<code>\1</code>", escaped)
    escaped = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r'<a href="\2" target="_blank" rel="noreferrer">\1</a>', escaped)
    escaped = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", escaped)
    return escaped


def heading_slug(text: str, seen: Dict[str, int]) -> str:
    base = normalize_text(text)
    base = re.sub(r"[^0-9A-Za-z\u4e00-\u9fff]+", "-", base).strip("-").lower()
    if not base:
        base = "section"
    seen[base] = seen.get(base, 0) + 1
    if seen[base] > 1:
        return f"{base}-{seen[base]}"
    return base


def markdown_to_html(markdown_text: str, toc: Optional[List[Dict[str, object]]] = None) -> str:
    lines = markdown_text.splitlines()
    parts: List[str] = []
    paragraph: List[str] = []
    list_items: List[str] = []
    table_lines: List[str] = []
    heading_seen: Dict[str, int] = {}

    def flush_paragraph() -> None:
        if paragraph:
            text = " ".join(item.strip() for item in paragraph if item.strip())
            if text:
                parts.append(f"<p>{markdown_inline(text)}</p>")
            paragraph.clear()

    def flush_list() -> None:
        if list_items:
            items = "".join(f"<li>{markdown_inline(item)}</li>" for item in list_items)
            parts.append(f"<ul>{items}</ul>")
            list_items.clear()

    def flush_table() -> None:
        if not table_lines:
            return
        rows = parse_markdown_table("\n".join(table_lines))
        if len(rows) >= 2:
            header = "".join(f"<th>{markdown_inline(cell)}</th>" for cell in rows[0])
            body_rows = []
            for row in rows[1:]:
                cells = "".join(f"<td>{markdown_inline(cell)}</td>" for cell in row)
                body_rows.append(f"<tr>{cells}</tr>")
            parts.append(
                "<div class=\"md-table-wrap\"><table class=\"md-table\">"
                f"<thead><tr>{header}</tr></thead><tbody>{''.join(body_rows)}</tbody></table></div>"
            )
        table_lines.clear()

    for raw in lines:
        line = raw.rstrip()
        stripped = line.strip()

        if stripped.startswith("|"):
            flush_paragraph()
            flush_list()
            table_lines.append(stripped)
            continue
        flush_table()

        if not stripped:
            flush_paragraph()
            flush_list()
            continue

        match = re.match(r"^(#{1,6})\s+(.*)$", stripped)
        if match:
            flush_paragraph()
            flush_list()
            level = min(6, len(match.group(1)))
            title = match.group(2).strip()
            slug = heading_slug(title, heading_seen)
            parts.append(f"<h{level} id=\"{html.escape(slug)}\">{markdown_inline(title)}</h{level}>")
            if toc is not None and level <= 3:
                toc.append({"level": level, "title": normalize_text(title), "slug": slug})
            continue

        if re.match(r"^[-*]\s+", stripped):
            flush_paragraph()
            list_items.append(re.sub(r"^[-*]\s+", "", stripped))
            continue

        if re.match(r"^\d+\.\s+", stripped):
            flush_paragraph()
            list_items.append(re.sub(r"^\d+\.\s+", "", stripped))
            continue

        paragraph.append(stripped)

    flush_table()
    flush_paragraph()
    flush_list()
    return "\n".join(parts)


def latest_report_path() -> Optional[pathlib.Path]:
    files = discover_report_files()
    return files[0] if files else None


def db_connection() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def fetch_latest_market_snapshot() -> Optional[Dict[str, object]]:
    if not DB_PATH.exists():
        return None
    with db_connection() as conn:
        row = conn.execute(
            """
            select market_date, traffic_light, risk_level, style_summary, confidence
            from market_snapshots
            order by market_date desc
            limit 1
            """
        ).fetchone()
    return dict(row) if row else None


def fetch_latest_holdings() -> List[Dict[str, object]]:
    if not DB_PATH.exists():
        return []
    with db_connection() as conn:
        latest_date_row = conn.execute("select max(market_date) as market_date from holding_snapshots").fetchone()
        latest_date = latest_date_row["market_date"] if latest_date_row else None
        if not latest_date:
            return []
        rows = conn.execute(
            """
            select market_date, symbol, action_label, key_level, do_first, avoid_first
            from holding_snapshots
            where market_date = ?
            order by case symbol
                when 'INTC' then 1
                when 'FFIE / FFAI' then 2
                when 'GOOGL / GOOG' then 3
                when 'BABA' then 4
                else 99
            end, symbol
            """,
            (latest_date,),
        ).fetchall()
    return [dict(row) for row in rows]


def fetch_latest_signals() -> List[Dict[str, object]]:
    if not DB_PATH.exists():
        return []
    with db_connection() as conn:
        latest_date_row = conn.execute("select max(market_date) as market_date from trading_signals").fetchone()
        latest_date = latest_date_row["market_date"] if latest_date_row else None
        if not latest_date:
            return []
        rows = conn.execute(
            """
            select market_date, symbol, current_price_text, signal_label, strength, direction,
                   trigger_text, entry_zone, invalidation_level, target_1, target_2,
                   risk_reward_text, position_sizing_text, risk_level, confidence
            from trading_signals
            where market_date = ?
            order by case symbol
                when 'INTC' then 1
                when 'FFIE / FFAI' then 2
                when 'GOOGL / GOOG' then 3
                when 'BABA' then 4
                else 99
            end, symbol
            """,
            (latest_date,),
        ).fetchall()
    return [dict(row) for row in rows]


def fetch_review_stats() -> List[Dict[str, object]]:
    if not DB_PATH.exists():
        return []
    with db_connection() as conn:
        rows = conn.execute(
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
            """
        ).fetchall()
    return [dict(row) for row in rows]


def fetch_db_report_history() -> List[Dict[str, object]]:
    if not DB_PATH.exists():
        return []
    with db_connection() as conn:
        rows = conn.execute(
            """
            select
                r.report_date as date,
                coalesce(ms.traffic_light, '') as traffic_light,
                coalesce(ms.risk_level, '') as risk_level,
                r.title
            from reports r
            left join market_snapshots ms on ms.market_date = r.report_date
            where r.report_date <> ''
            order by r.report_date
            """
        ).fetchall()
    return [
        {
            "date": row["date"],
            "traffic_light": row["traffic_light"],
            "traffic_score": traffic_score(str(row["traffic_light"] or "")),
            "risk_level": row["risk_level"],
            "risk_score": risk_score(str(row["risk_level"] or "")),
            "title": row["title"],
        }
        for row in rows
        if row["date"]
    ]


def fetch_db_holdings_history() -> List[Dict[str, object]]:
    if not DB_PATH.exists():
        return []
    symbols = ["INTC", "FFIE / FFAI", "GOOGL / GOOG", "BABA"]
    with db_connection() as conn:
        rows = conn.execute(
            """
            select market_date, symbol, action_label
            from holding_snapshots
            where symbol in ('INTC', 'FFIE / FFAI', 'GOOGL / GOOG', 'BABA')
            order by market_date, symbol
            """
        ).fetchall()
    if not rows:
        return []
    by_date: Dict[str, Dict[str, str]] = {}
    for row in rows:
        market_date = str(row["market_date"])
        by_date.setdefault(market_date, {})[str(row["symbol"])] = str(row["action_label"] or "暂无")
    return [
        {"date": market_date, "actions": {symbol: mapping.get(symbol, "暂无") for symbol in symbols}}
        for market_date, mapping in sorted(by_date.items())
    ]


def fetch_db_chart_series_payload() -> Optional[Dict[str, object]]:
    if not DB_PATH.exists():
        return None
    index_keys = [
        (["S&P 500"], "S&P 500", "#b7472a"),
        (["Nasdaq Composite"], "Nasdaq", "#213b75"),
        (["Nasdaq 100 / QQQ", "QQQ"], "QQQ", "#146356"),
        (["Russell 2000 / IWM", "Russell 2000", "IWM"], "IWM", "#d89b2b"),
        (["Dow Jones"], "Dow", "#7c5cff"),
    ]
    holding_keys = [
        (["INTC"], "INTC", "#b7472a"),
        (["FFIE / FFAI"], "FFAI", "#5b5148"),
        (["GOOGL / GOOG"], "GOOGL", "#146356"),
        (["BABA"], "BABA", "#213b75"),
    ]
    symbols = sorted({alias for aliases, _, _ in index_keys + holding_keys for alias in aliases})
    placeholders = ", ".join("?" for _ in symbols)
    with db_connection() as conn:
        date_rows = conn.execute(
            """
            select report_date
            from reports
            where report_date <> ''
            order by report_date
            """
        ).fetchall()
        rows = conn.execute(
            f"""
            select market_date, symbol, close_price
            from asset_snapshots
            where symbol in ({placeholders}) and close_price is not null
            order by market_date, symbol
            """,
            symbols,
        ).fetchall()
    if not rows:
        return None
    dates = [str(row["report_date"]) for row in date_rows if row["report_date"]]
    if not dates:
        dates = sorted({str(row["market_date"]) for row in rows})
    if not dates:
        return None
    price_map: Dict[str, Dict[str, Optional[float]]] = {date: {} for date in dates}
    for row in rows:
        price_map[str(row["market_date"])][str(row["symbol"])] = row["close_price"]
    payload = {
        "dates": dates,
        "indices": [
            {
                "key": aliases[0],
                "label": label,
                "color": color,
                "values": [next((price_map[date].get(alias) for alias in aliases if price_map[date].get(alias) is not None), None) for date in dates],
            }
            for aliases, label, color in index_keys
        ],
        "holdings": [
            {
                "key": aliases[0],
                "label": label,
                "color": color,
                "values": [next((price_map[date].get(alias) for alias in aliases if price_map[date].get(alias) is not None), None) for date in dates],
            }
            for aliases, label, color in holding_keys
        ],
    }
    has_enough_data = any(
        sum(1 for value in series["values"] if value is not None) >= 2
        for series in payload["indices"] + payload["holdings"]
    )
    return payload if has_enough_data else None


def reports_index() -> List[Dict[str, str]]:
    items = []
    for path in discover_report_files():
        items.append(parse_report_metadata(path))
    return items


def load_report_by_date(report_date: str) -> Optional[Dict[str, object]]:
    path = ROOT / f"美股收盘日报-{report_date}.md"
    if not path.exists():
        return None
    return load_report(path)


def build_dashboard_payload() -> Dict[str, object]:
    latest_path = latest_report_path()
    latest = load_report(latest_path) if latest_path else None
    latest_date = latest["metadata"]["date"] if latest else ""
    holdings = action_cards_as_objects(latest["action_cards"], latest_date) if latest else fetch_latest_holdings()
    signals = signal_rows_as_objects(latest["signals"], latest_date) if latest else fetch_latest_signals()
    history = build_report_history()
    holdings_history = build_holdings_history()
    return {
        "generated_at": dt.datetime.now().isoformat(timespec="seconds"),
        "latest_market_snapshot": fetch_latest_market_snapshot(),
        "latest_report": latest["metadata"] if latest else None,
        "latest_report_panel": {
            "traffic_light": latest["traffic_light"] if latest else "",
            "risk_level": latest["risk_level"] if latest else "",
            "style_summary": latest["style_summary"] if latest else "",
            "three_points": latest["three_points"] if latest else [],
        } if latest else None,
        "holdings": holdings,
        "signals": signals,
        "review_stats": fetch_review_stats(),
        "reports": reports_index(),
        "history": history,
        "holdings_history": holdings_history,
        "signal_distribution": summarize_signal_distribution(signals),
    }


def build_report_history() -> List[Dict[str, object]]:
    db_history = fetch_db_report_history()
    if db_history:
        return db_history
    history = []
    for path in sorted(discover_report_files(), key=lambda item: parse_report_date(item)):
        report = load_report(path)
        history.append(
            {
                "date": report["metadata"]["date"],
                "traffic_light": report["traffic_light"],
                "traffic_score": traffic_score(str(report["traffic_light"] or "")),
                "risk_level": report["risk_level"],
                "risk_score": risk_score(str(report["risk_level"] or "")),
                "title": report["metadata"]["title"],
            }
        )
    return history


def build_holdings_history() -> List[Dict[str, object]]:
    db_rows = fetch_db_holdings_history()
    if db_rows:
        return db_rows
    symbols = ["INTC", "FFIE / FFAI", "GOOGL / GOOG", "BABA"]
    rows = []
    for path in sorted(discover_report_files(), key=lambda item: parse_report_date(item)):
        report = load_report(path)
        mapping = {}
        for row in report["action_cards"]:
            if len(row) >= 2:
                mapping[row[0]] = row[1]
        rows.append(
            {
                "date": report["metadata"]["date"],
                "actions": {symbol: mapping.get(symbol, "暂无") for symbol in symbols},
            }
        )
    return rows


def summarize_signal_distribution(signals: List[Dict[str, object]]) -> List[Dict[str, object]]:
    counts: Dict[str, int] = {}
    for row in signals:
        label = str(row.get("signal_label") or "未分类")
        counts[label] = counts.get(label, 0) + 1
    return [{"label": label, "count": count, "color": action_color(label)} for label, count in counts.items()]


def build_chart_series_payload() -> Dict[str, object]:
    db_payload = fetch_db_chart_series_payload()
    if db_payload:
        return db_payload
    index_keys = [
        ("S&P 500", "S&P 500", "#b7472a"),
        ("Nasdaq Composite", "Nasdaq", "#213b75"),
        ("QQQ", "QQQ", "#146356"),
        ("Russell 2000 / IWM", "IWM", "#d89b2b"),
        ("Dow Jones", "Dow", "#7c5cff"),
    ]
    holding_keys = [
        ("INTC", "INTC", "#b7472a"),
        ("FFIE / FFAI", "FFAI", "#5b5148"),
        ("GOOGL / GOOG", "GOOGL", "#146356"),
        ("BABA", "BABA", "#213b75"),
    ]

    index_series = {key: [] for key, _, _ in index_keys}
    holding_series = {key: [] for key, _, _ in holding_keys}
    dates = []

    for path in sorted(discover_report_files(), key=lambda item: parse_report_date(item)):
        report = load_report(path)
        dates.append(report["metadata"]["date"])

        market_section = extract_section_startswith(report["text"], "1.")
        market_rows = parse_markdown_table(market_section)
        market_map = {}
        for row in market_rows[1:]:
            if len(row) >= 2:
                market_map[row[0]] = first_number(row[1])

        signal_map = {}
        for row in report["signals"]:
            if len(row) >= 2:
                signal_map[row[0]] = first_number(row[1])

        for key, _, _ in index_keys:
            value = None
            for row_key, price in market_map.items():
                if key in row_key or (key == "QQQ" and "QQQ" in row_key):
                    value = price
                    break
            index_series[key].append(value)

        for key, _, _ in holding_keys:
            value = None
            for row_key, price in signal_map.items():
                if row_key == key:
                    value = price
                    break
            holding_series[key].append(value)

    return {
        "dates": dates,
        "indices": [
            {"key": key, "label": label, "color": color, "values": index_series[key]}
            for key, label, color in index_keys
        ],
        "holdings": [
            {"key": key, "label": label, "color": color, "values": holding_series[key]}
            for key, label, color in holding_keys
        ],
    }


def normalized_series(values: List[Optional[float]]) -> List[Optional[float]]:
    base = next((value for value in values if value and value > 0), None)
    if not base:
        return [None for _ in values]
    normalized = []
    for value in values:
        if value and value > 0:
            normalized.append(round((value / base) * 100, 2))
        else:
            normalized.append(None)
    return normalized


def latest_valid(values: List[Optional[float]]) -> Optional[float]:
    for value in reversed(values):
        if value is not None:
            return value
    return None


def render_multi_series_chart(title: str, dates: List[str], series_list: List[Dict[str, object]], y_label: str) -> str:
    available = []
    for series in series_list:
        normalized = normalized_series(series["values"])
        if any(value is not None for value in normalized):
            available.append({**series, "normalized": normalized})
    if not available:
        return "<div class='chart-empty'>暂无可用走势数据</div>"

    values = [value for series in available for value in series["normalized"] if value is not None]
    min_y = min(values)
    max_y = max(values)
    if min_y == max_y:
        min_y -= 1
        max_y += 1
    pad_y_value = max(2.0, (max_y - min_y) * 0.12)
    min_y -= pad_y_value
    max_y += pad_y_value

    width = 920
    height = 320
    left = 54
    top = 26
    right = 24
    bottom = 42
    inner_w = width - left - right
    inner_h = height - top - bottom

    def point(index: int, value: float) -> str:
        x = left + (inner_w * index / max(1, len(dates) - 1))
        y = top + inner_h - ((value - min_y) / (max_y - min_y)) * inner_h
        return f"{x:.1f},{y:.1f}"

    grid = []
    label_count = 5
    for i in range(label_count):
        ratio = i / max(1, label_count - 1)
        y_value = max_y - (max_y - min_y) * ratio
        y = top + inner_h * ratio
        grid.append(f"<line x1='{left}' y1='{y:.1f}' x2='{width-right}' y2='{y:.1f}' class='chart-grid' />")
        grid.append(f"<text x='6' y='{y+4:.1f}' class='chart-value'>{y_value:.1f}</text>")

    date_labels = []
    step = max(1, len(dates) // 6)
    for i, date in enumerate(dates):
        if i % step != 0 and i != len(dates) - 1:
            continue
        x = left + (inner_w * i / max(1, len(dates) - 1))
        date_labels.append(f"<text x='{x:.1f}' y='{height - 10}' class='chart-label'>{html.escape(date[5:])}</text>")

    polylines = []
    legend = []
    for series in available:
        points = []
        for i, value in enumerate(series["normalized"]):
            if value is None:
                continue
            points.append(point(i, value))
        if not points:
            continue
        polylines.append(
            f"<polyline fill='none' stroke='{series['color']}' stroke-width='3.5' points='{' '.join(points)}' />"
        )
        last = latest_valid(series["normalized"])
        legend.append(
            f"<div class='legend-row'><span class='legend-dot custom' style='background:{series['color']}'></span><span>{html.escape(str(series['label']))}</span><strong>{last:.1f}</strong></div>"
        )

    return f"""
    <div class="chart-panel">
      <div class="chart-panel-head">
        <div>
          <p class="eyebrow">Trend Lines</p>
          <h2>{html.escape(title)}</h2>
        </div>
        <span class="chart-unit">{html.escape(y_label)}</span>
      </div>
      <svg viewBox="0 0 {width} {height}" class="chart-svg large" role="img" aria-label="{html.escape(title)}">
        <rect x="0" y="0" width="{width}" height="{height}" rx="26" class="chart-bg"></rect>
        {''.join(grid)}
        {''.join(polylines)}
        {''.join(date_labels)}
      </svg>
      <div class="chart-legend-grid">
        {''.join(legend)}
      </div>
    </div>
    """


def render_chart_summary(series_list: List[Dict[str, object]]) -> str:
    cards = []
    for series in series_list:
        normalized = normalized_series(series["values"])
        first = next((value for value in normalized if value is not None), None)
        last = latest_valid(normalized)
        raw_last = latest_valid(series["values"])
        if first is None or last is None or raw_last is None:
            continue
        delta = last - 100
        cards.append(
            f"""
            <article class="chart-summary-card">
              <span class="legend-dot custom" style="background:{series['color']}"></span>
              <h3>{html.escape(str(series['label']))}</h3>
              <strong>{raw_last:.2f}</strong>
              <p>相对序列起点 {delta:+.1f}%</p>
            </article>
            """
        )
    return "".join(cards)


def render_line_chart(history: List[Dict[str, object]]) -> str:
    if not history:
        return "<div class='chart-empty'>暂无历史序列</div>"

    width = 760
    height = 240
    pad_x = 28
    pad_y = 24
    inner_w = width - pad_x * 2
    inner_h = height - pad_y * 2
    dates = [row["date"][5:] for row in history]
    traffic = [float(row["traffic_score"]) for row in history]
    risks = [float(row["risk_score"]) for row in history]
    max_y = 4.0
    min_y = 0.0

    def point(index: int, value: float) -> str:
        x = pad_x + (inner_w * index / max(1, len(history) - 1))
        y = pad_y + inner_h - ((value - min_y) / (max_y - min_y)) * inner_h
        return f"{x:.1f},{y:.1f}"

    traffic_points = " ".join(point(i, val) for i, val in enumerate(traffic))
    risk_points = " ".join(point(i, val) for i, val in enumerate(risks))
    labels = []
    for i, date in enumerate(dates):
        x = pad_x + (inner_w * i / max(1, len(dates) - 1))
        labels.append(f"<text x='{x:.1f}' y='{height - 4}' class='chart-label'>{html.escape(date)}</text>")

    horizontal = []
    for marker in range(1, 5):
        y = pad_y + inner_h - ((marker - min_y) / (max_y - min_y)) * inner_h
        horizontal.append(f"<line x1='{pad_x}' y1='{y:.1f}' x2='{width-pad_x}' y2='{y:.1f}' class='chart-grid' />")
        horizontal.append(f"<text x='4' y='{y+4:.1f}' class='chart-value'>{marker}</text>")

    return f"""
    <svg viewBox="0 0 {width} {height}" class="chart-svg" role="img" aria-label="市场状态历史曲线">
      <defs>
        <linearGradient id="trafficGrad" x1="0" x2="0" y1="0" y2="1">
          <stop offset="0%" stop-color="#f08c34" stop-opacity="0.34" />
          <stop offset="100%" stop-color="#f08c34" stop-opacity="0.03" />
        </linearGradient>
      </defs>
      <rect x="0" y="0" width="{width}" height="{height}" rx="24" class="chart-bg"></rect>
      {''.join(horizontal)}
      <polyline fill="none" stroke="#f08c34" stroke-width="4" points="{traffic_points}" />
      <polyline fill="none" stroke="#146356" stroke-width="4" points="{risk_points}" />
      {''.join(f"<circle cx='{pt.split(',')[0]}' cy='{pt.split(',')[1]}' r='4.5' fill='#f08c34' />" for pt in traffic_points.split())}
      {''.join(f"<circle cx='{pt.split(',')[0]}' cy='{pt.split(',')[1]}' r='4.5' fill='#146356' />" for pt in risk_points.split())}
      {''.join(labels)}
    </svg>
    """


def render_holdings_heatmap(history_rows: List[Dict[str, object]]) -> str:
    if not history_rows:
        return "<div class='chart-empty'>暂无持仓动作历史</div>"

    symbols = ["INTC", "FFIE / FFAI", "GOOGL / GOOG", "BABA"]
    cell_w = 62
    cell_h = 36
    left = 118
    top = 30
    width = left + cell_w * len(history_rows) + 12
    height = top + cell_h * len(symbols) + 20

    date_labels = []
    cells = []
    for col, row in enumerate(history_rows):
        x = left + col * cell_w + cell_w / 2
        date_labels.append(f"<text x='{x:.1f}' y='18' class='chart-label small'>{html.escape(row['date'][5:])}</text>")
        for idx, symbol in enumerate(symbols):
            value = row["actions"].get(symbol, "暂无")
            color = action_color(value)
            y = top + idx * cell_h
            rect_x = left + col * cell_w
            cells.append(
                f"<rect x='{rect_x}' y='{y}' width='{cell_w-6}' height='{cell_h-6}' rx='10' fill='{color}' fill-opacity='0.88'></rect>"
            )
    symbol_labels = [
        f"<text x='0' y='{top + i * cell_h + 20}' class='chart-label left'>{html.escape(symbol)}</text>"
        for i, symbol in enumerate(symbols)
    ]
    return f"""
    <svg viewBox="0 0 {width} {height}" class="chart-svg chart-heatmap" role="img" aria-label="持仓动作热力矩阵">
      <rect x="0" y="0" width="{width}" height="{height}" rx="24" class="chart-bg"></rect>
      {''.join(date_labels)}
      {''.join(symbol_labels)}
      {''.join(cells)}
    </svg>
    """


def render_signal_distribution(distribution: List[Dict[str, object]]) -> str:
    if not distribution:
        return "<div class='chart-empty'>暂无信号分布</div>"
    max_count = max(item["count"] for item in distribution) or 1
    bars = []
    for item in distribution:
        width_pct = 18 + (item["count"] / max_count) * 82
        bars.append(
            f"""
            <div class="dist-row">
              <span class="dist-label">{html.escape(item['label'])}</span>
              <div class="dist-track">
                <span class="dist-fill" style="width:{width_pct:.1f}%; background:{html.escape(item['color'])};"></span>
              </div>
              <strong class="dist-count">{item['count']}</strong>
            </div>
            """
        )
    return "".join(bars)


def json_response(handler: BaseHTTPRequestHandler, payload: Dict[str, object], status: int = 200) -> None:
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json; charset=utf-8")
    handler.send_header("Content-Length", str(len(body)))
    handler.end_headers()
    handler.wfile.write(body)


def html_page(title: str, body: str, asset_prefix: str = "/static/") -> bytes:
    page = f"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{html.escape(title)}</title>
  <link rel="stylesheet" href="{html.escape(asset_prefix)}app.css">
</head>
<body>
  {body}
  <script src="{html.escape(asset_prefix)}app.js"></script>
</body>
</html>"""
    return page.encode("utf-8")


def render_home(static_mode: bool = False) -> bytes:
    payload = build_dashboard_payload()
    latest = payload.get("latest_report") or {}
    panel = payload.get("latest_report_panel") or {}
    holdings = payload.get("holdings") or []
    signals = payload.get("signals") or []
    review_stats = payload.get("review_stats") or []
    reports = payload.get("reports") or []
    history = payload.get("history") or []
    holdings_history = payload.get("holdings_history") or []
    signal_distribution = payload.get("signal_distribution") or []

    latest_signal_count = len(signals)
    latest_report_count = len(reports)
    traffic_val = str(panel.get("traffic_light") or "暂无")
    risk_val = str(panel.get("risk_level") or "暂无")
    visual_history = render_line_chart(history)
    holdings_map = render_holdings_heatmap(holdings_history)
    signal_mix = render_signal_distribution(signal_distribution)
    signal_filters = []
    for item in signal_distribution:
        signal_filters.append(
            f"<button class='filter-chip' data-signal-filter='{html.escape(item['label'])}'>{html.escape(item['label'])} <span>{item['count']}</span></button>"
        )
    signal_filters_markup = "".join(signal_filters)
    tape_items = [
        f"最新报告 {html.escape(latest.get('date', '暂无'))}",
        f"市场状态 {html.escape(latest.get('market_status', '暂无可靠数据'))}",
        f"市场灯号 {html.escape(traffic_val)}",
        f"综合风险 {html.escape(risk_val)}",
        f"风格摘要 {markdown_inline(str(panel.get('style_summary') or '暂无可靠数据'))}",
    ]
    for item in panel.get("three_points", [])[:3]:
        tape_items.append(markdown_inline(item))
    tape_markup = "".join(
        f"<span class=\"tape-pill\">{item}</span>" for item in tape_items
    )
    holdings_spotlight = "".join(
        f"<li><strong>{html.escape(str(row['symbol']))}</strong><span>{html.escape(str(row['action_label'] or '观察'))}</span></li>"
        for row in holdings[:4]
    )
    signals_spotlight = "".join(
        f"<li><strong>{html.escape(str(row['symbol']))}</strong><span>{html.escape(str(row['signal_label'] or '待分类'))}</span><em>{html.escape(str(row['strength'] or ''))}</em></li>"
        for row in signals[:4]
    )
    spotlight_cards = [
        f"""
        <article class="spotlight-card is-active" data-carousel-slide>
          <p class="eyebrow">Market Pulse</p>
          <h3>一屏抓住当期市场主线</h3>
          <p>{html.escape(str(panel.get('style_summary') or '暂无可靠数据'))}</p>
          <div class="spotlight-metrics">
            <span>最新报告 <strong>{html.escape(latest.get('date', '暂无'))}</strong></span>
            <span>市场灯号 <strong>{html.escape(traffic_val)}</strong></span>
            <span>综合风险 <strong>{html.escape(risk_val)}</strong></span>
          </div>
        </article>
        """,
        f"""
        <article class="spotlight-card" data-carousel-slide>
          <p class="eyebrow">Portfolio Flow</p>
          <h3>持仓动作当前排布</h3>
          <p>把当前组合最需要先处理的动作压缩成一个连续阅读块，减少在卡片之间来回扫视。</p>
          <ul class="spotlight-list">
            {holdings_spotlight}
          </ul>
        </article>
        """,
        f"""
        <article class="spotlight-card" data-carousel-slide>
          <p class="eyebrow">Signal Focus</p>
          <h3>交易信号焦点轮播</h3>
          <p>当前最值得盯的信号和强度会自动轮播，适合你快速做盘后检查或盘前预读。</p>
          <ul class="spotlight-list signal">
            {signals_spotlight}
          </ul>
        </article>
        """,
        f"""
        <article class="spotlight-card" data-carousel-slide>
          <p class="eyebrow">Archive Coverage</p>
          <h3>日报资产正在积累成研究库</h3>
          <p>当前已沉淀 <strong>{latest_report_count}</strong> 期日报和 <strong>{latest_signal_count}</strong> 条最新信号，首页筛选、图表页和单日报深读已经打通。</p>
          <div class="spotlight-metrics">
            <span>图表入口 <strong>{'charts.html' if static_mode else '/charts'}</strong></span>
            <span>报告覆盖 <strong>{latest_report_count}</strong></span>
            <span>信号数量 <strong>{latest_signal_count}</strong></span>
          </div>
        </article>
        """,
    ]
    spotlight_markup = "".join(spotlight_cards)
    spotlight_dots = "".join(
        f"<button class=\"carousel-dot{' is-active' if index == 0 else ''}\" data-carousel-dot=\"{index}\" aria-label=\"查看第 {index + 1} 张\"></button>"
        for index in range(len(spotlight_cards))
    )
    chapter_rail = """
    <aside class="chapter-rail" aria-label="章节轨道">
      <a href="#market-visuals" data-rail-link>市场</a>
      <a href="#research-controls" data-rail-link>筛选</a>
      <a href="#holdings" data-rail-link>持仓</a>
      <a href="#signals" data-rail-link>信号</a>
      <a href="#archive" data-rail-link>归档</a>
    </aside>
    """

    hero = f"""
    <div class="scroll-progress" aria-hidden="true"><span data-scroll-progress></span></div>
    <header class="hero shell">
      <div class="hero-copy">
        <p class="eyebrow">Live Investment Product</p>
        <h1>美股投研报告站</h1>
        <p class="hero-text">把日报、持仓信号、风险偏好和复盘轨迹，折叠成一个可以连续浏览的研究终端。它既保留日报深度，也让你在 30 秒内抓住风格切换和组合风险。</p>
        <div class="hero-meta">
          <span>最新报告：<strong>{html.escape(latest.get('date', '暂无'))}</strong></span>
          <span>市场状态：<strong>{html.escape(latest.get('market_status', '暂无可靠数据'))}</strong></span>
          <span>已归档日报：<strong>{latest_report_count}</strong></span>
        </div>
      </div>
      <div class="hero-card pulse">
        <div class="metric-block">
          <span class="metric-label">市场灯号</span>
          <strong class="metric-value">{html.escape(traffic_val)}</strong>
        </div>
        <div class="metric-block">
          <span class="metric-label">综合风险</span>
          <strong class="metric-value">{html.escape(risk_val)}</strong>
        </div>
        <p class="metric-summary">{html.escape(str(panel.get('style_summary') or '暂无可靠数据'))}</p>
      </div>
    </header>
    <section class="market-tape shell" aria-label="市场快讯">
      <div class="tape-window">
        <div class="tape-track">
          {tape_markup}
        </div>
        <div class="tape-track" aria-hidden="true">
          {tape_markup}
        </div>
      </div>
    </section>
    """

    quick_nav = """
    <nav class="product-nav shell">
      <a href="#market-visuals" data-nav-link>市场可视化</a>
      <a href="charts.html" class="nav-strong">行情图表页</a>
      <a href="#research-controls" data-nav-link>研究筛选</a>
      <a href="#holdings" data-nav-link>持仓行动</a>
      <a href="#signals" data-nav-link>交易信号</a>
      <a href="#archive" data-nav-link>历史日报</a>
    </nav>
    """
    if not static_mode:
        quick_nav = """
    <nav class="product-nav shell">
      <a href="#market-visuals" data-nav-link>市场可视化</a>
      <a href="/charts" class="nav-strong">行情图表页</a>
      <a href="#research-controls" data-nav-link>研究筛选</a>
      <a href="#holdings" data-nav-link>持仓行动</a>
      <a href="#signals" data-nav-link>交易信号</a>
      <a href="#archive" data-nav-link>历史日报</a>
    </nav>
    """

    point_cards = "".join(
        f"<article class=\"mini-card\"><span class=\"mini-index\">0{i + 1}</span><p>{markdown_inline(item)}</p></article>"
        for i, item in enumerate(panel.get("three_points", []))
    )

    holdings_cards = "".join(
        f"""
        <article class="action-card" data-symbol="{html.escape(row['symbol'])}" data-action="{html.escape(row['action_label'] or '')}">
          <div class="action-head">
            <h3>{html.escape(row['symbol'])}</h3>
            <span class="pill">{html.escape(row['action_label'] or '观察')}</span>
          </div>
          <p><strong>关键位</strong> {markdown_inline(row['key_level'] or '暂无可靠数据')}</p>
          <p><strong>先做</strong> {markdown_inline(row['do_first'] or '暂无可靠数据')}</p>
          <p><strong>别做</strong> {markdown_inline(row['avoid_first'] or '暂无可靠数据')}</p>
        </article>
        """
        for row in holdings
    )

    signals_rows = "".join(
        f"""
        <tr data-signal-row data-symbol="{html.escape(row['symbol'])}" data-label="{html.escape(row['signal_label'] or '')}">
          <td>{html.escape(row['symbol'])}</td>
          <td>{markdown_inline(row['current_price_text'] or '暂无可靠数据')}</td>
          <td>{html.escape(row['signal_label'] or '')}</td>
          <td>{html.escape(row['strength'] or '')}</td>
          <td>{html.escape(row['risk_level'] or '')}</td>
          <td>{markdown_inline(row['entry_zone'] or '')}</td>
          <td>{markdown_inline(row['invalidation_level'] or '')}</td>
        </tr>
        """
        for row in signals
    )

    review_rows = "".join(
        f"""
        <tr>
          <td>{html.escape(row['symbol'])}</td>
          <td>{row['signal_count'] or 0}</td>
          <td>{row['completed_3d'] or 0}</td>
          <td>{row['avg_3d_return_pct'] if row['avg_3d_return_pct'] is not None else '暂无'}</td>
          <td>{row['t1_hit_rate_pct'] if row['t1_hit_rate_pct'] is not None else '暂无'}</td>
          <td>{row['stop_hit_rate_pct'] if row['stop_hit_rate_pct'] is not None else '暂无'}</td>
        </tr>
        """
        for row in review_stats
    )

    report_cards = "".join(
        f"""
        <a class="report-card" data-report-card data-report-date="{html.escape(row['date'])}" data-report-title="{html.escape(row['title'])}" href="{html.escape(f'report/{row["date"]}.html' if static_mode else f'/report/{row["date"]}')}">
          <div class="report-card-top">
            <span>{html.escape(row['date'])}</span>
            <span>{html.escape(row['market_status'] or '状态待补')}</span>
          </div>
          <h3>{html.escape(row['title'])}</h3>
          <p>{html.escape(row['summary'] or '暂无摘要')}</p>
        </a>
        """
        for row in reports[:10]
    )

    stage_cards = f"""
    <section class="stage-grid">
      <article class="stage-card">
        <span class="stage-kicker">Reports</span>
        <strong class="stage-number">{latest_report_count}</strong>
        <p>完整归档的日报期数</p>
      </article>
      <article class="stage-card">
        <span class="stage-kicker">Signals</span>
        <strong class="stage-number">{latest_signal_count}</strong>
        <p>最新一期持仓信号数量</p>
      </article>
      <article class="stage-card">
        <span class="stage-kicker">Pulse</span>
        <strong class="stage-number">{html.escape(traffic_val)}</strong>
        <p>当前市场灯号</p>
      </article>
      <article class="stage-card">
        <span class="stage-kicker">Risk</span>
        <strong class="stage-number">{html.escape(risk_val)}</strong>
        <p>当前组合环境温度</p>
      </article>
    </section>
    """

    body = f"""
    {hero}
    {quick_nav}
    {chapter_rail}
    <main class="shell layout">
      {stage_cards}
      <section class="spotlight-shell" data-scroll-section="spotlight">
        <div class="section-header tight">
          <div>
            <p class="eyebrow">Reader Mode</p>
            <h2>滚动聚焦模块</h2>
          </div>
        </div>
        <div class="spotlight-carousel" data-carousel>
          <div class="spotlight-track">
            {spotlight_markup}
          </div>
          <div class="carousel-controls">
            <div class="carousel-dots">
              {spotlight_dots}
            </div>
            <div class="carousel-arrows">
              <button class="ghost-button" data-carousel-prev>上一屏</button>
              <button class="ghost-button" data-carousel-next>下一屏</button>
            </div>
          </div>
        </div>
      </section>
      <section class="feature-grid" data-scroll-section="overview">
        {point_cards}
      </section>
      <section id="market-visuals" class="visual-board" data-scroll-section="market-visuals">
        <article class="visual-card visual-wide">
          <div class="section-header tight">
            <div>
              <p class="eyebrow">Market Regime</p>
              <h2>市场状态历史曲线</h2>
            </div>
            <div class="legend-pack">
              <span class="legend-dot amber"></span><span>灯号</span>
              <span class="legend-dot green"></span><span>风险</span>
            </div>
          </div>
          <p class="visual-copy">把每期日报的灯号和风险等级数值化后，快速看出从 `risk-off` 到修复、再到高位分化的切换轨迹。</p>
          {visual_history}
        </article>
        <article class="visual-card">
          <div class="section-header tight">
            <div>
              <p class="eyebrow">Signal Mix</p>
              <h2>最新信号分布</h2>
            </div>
          </div>
          <p class="visual-copy">一眼判断当前组合处于偏进攻、偏确认还是偏防守。</p>
          <div class="dist-stack">
            {signal_mix}
          </div>
        </article>
      </section>
      <section class="visual-board second" data-scroll-section="portfolio-theatre">
        <article class="visual-card visual-wide">
          <div class="section-header tight">
            <div>
              <p class="eyebrow">Portfolio Theatre</p>
              <h2>持仓动作热力矩阵</h2>
            </div>
          </div>
          <p class="visual-copy">按时间维度看 `INTC / FFAI / GOOGL / BABA` 的动作标签变化，能更快发现哪只股票持续拖累、哪只正在升级。</p>
          {holdings_map}
        </article>
        <article class="visual-card">
          <div class="section-header tight">
            <div>
              <p class="eyebrow">Research Library</p>
              <h2>产品说明</h2>
            </div>
          </div>
          <div class="story-list">
            <article>
              <strong>实时阅读</strong>
              <p>服务版读取最新 Markdown 和 SQLite，适合日常研究台使用。</p>
            </article>
            <article>
              <strong>静态快照</strong>
              <p>导出版可直接双击打开，适合无端口环境或归档分享。</p>
            </article>
            <article>
              <strong>结构化 API</strong>
              <p>首页、单日报和时间序列都已能输出 JSON，后续接图表或部署无需重写后端。</p>
            </article>
          </div>
        </article>
      </section>
      <section id="research-controls" class="control-panel" data-scroll-section="research-controls">
        <div class="control-copy">
          <p class="eyebrow">Research Controls</p>
          <h2>研究筛选台</h2>
          <p>按标的、信号标签或报告日期快速缩小视野。适合在同一页面里做“先筛，再读，再复盘”。</p>
        </div>
        <div class="control-tools">
          <label class="control-field">
            <span>搜索标的 / 报告</span>
            <input type="search" placeholder="例如 INTC、GOOGL、2026-06-23" data-report-search>
          </label>
          <div class="chip-row">
            <button class="filter-chip active" data-signal-filter="all">全部 <span>{latest_signal_count}</span></button>
            {signal_filters_markup}
          </div>
        </div>
      </section>
      <section id="holdings" class="section-header" data-scroll-section="holdings">
        <div>
          <p class="eyebrow">Live Holdings</p>
          <h2>持仓行动卡</h2>
        </div>
        <a class="ghost-link" href="{html.escape('api/dashboard.json' if static_mode else '/api/dashboard')}">查看 JSON</a>
      </section>
      <section class="cards-grid" data-holdings-grid>
        {holdings_cards}
      </section>
      <section id="signals" class="section-header" data-scroll-section="signals">
        <div>
          <p class="eyebrow">Signal Matrix</p>
          <h2>最新交易信号</h2>
        </div>
        {"<span class='ghost-link static-note'>静态快照版</span>" if static_mode else '<button class="ghost-button" data-refresh-dashboard>刷新面板</button>'}
      </section>
      <p class="filter-state" data-filter-state>当前显示全部信号与报告。</p>
      <section class="table-panel">
        <div class="table-wrap">
          <table>
            <thead>
              <tr>
                <th>标的</th>
                <th>当前价</th>
                <th>信号</th>
                <th>强度</th>
                <th>风险</th>
                <th>入场区间</th>
                <th>止损 / 失效</th>
              </tr>
            </thead>
            <tbody data-signals-body>
              {signals_rows}
            </tbody>
          </table>
        </div>
      </section>
      <section class="split">
        <div class="table-panel">
          <div class="section-header tight">
            <div>
              <p class="eyebrow">Review Stats</p>
              <h2>信号复盘</h2>
            </div>
          </div>
          <div class="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>标的</th>
                  <th>样本</th>
                  <th>完成 3D</th>
                  <th>平均 3D</th>
                  <th>T1 命中率</th>
                  <th>止损率</th>
                </tr>
              </thead>
              <tbody>
                {review_rows}
              </tbody>
            </table>
          </div>
        </div>
        <div id="archive" class="timeline-panel" data-scroll-section="archive">
          <div class="section-header tight">
            <div>
              <p class="eyebrow">Archive</p>
              <h2>历史日报</h2>
            </div>
          </div>
          <div class="report-grid" data-report-grid>
            {report_cards}
          </div>
        </div>
      </section>
    </main>
    """
    return html_page(TITLE, body, asset_prefix="static/" if static_mode else "/static/")


def render_report(report_date: str, static_mode: bool = False) -> bytes:
    report = load_report_by_date(report_date)
    if not report:
        return html_page("未找到报告", "<main class='shell'><h1>未找到报告</h1><p>请检查日期或先生成日报文件。</p></main>", asset_prefix="../static/" if static_mode else "/static/")

    metadata = report["metadata"]
    action_cards = report["action_cards"]
    signal_rows = report["signals"]
    watch_rows = report["watchlist"]

    actions = "".join(
        f"""
        <article class="mini-action">
          <h3>{markdown_inline(row[0])}</h3>
          <p><strong>{markdown_inline(row[1])}</strong></p>
          <p>关键位 {markdown_inline(row[2])}</p>
          <p>{markdown_inline(row[3])}</p>
        </article>
        """
        for row in action_cards if len(row) >= 4
    )

    signals = "".join(
        f"""
        <article class="signal-card">
          <div class="signal-top">
            <h3>{markdown_inline(row[0])}</h3>
            <span class="pill">{markdown_inline(row[2])} / {markdown_inline(row[3])}</span>
          </div>
          <p class="signal-price">{markdown_inline(row[1])}</p>
          <dl>
            <div><dt>方向</dt><dd>{markdown_inline(row[4])}</dd></div>
            <div><dt>触发</dt><dd>{markdown_inline(row[5])}</dd></div>
            <div><dt>入场</dt><dd>{markdown_inline(row[6])}</dd></div>
            <div><dt>失效</dt><dd>{markdown_inline(row[7])}</dd></div>
            <div><dt>T1 / T2</dt><dd>{markdown_inline(row[8])} / {markdown_inline(row[9])}</dd></div>
          </dl>
        </article>
        """
        for row in signal_rows if len(row) >= 10
    )

    watchlist = "".join(
        f"<li><strong>{markdown_inline(row[0])}</strong><span>{markdown_inline(row[1])}</span><em>{markdown_inline(row[2])}</em></li>"
        for row in watch_rows if len(row) >= 3
    )

    toc: List[Dict[str, object]] = []
    article_html = markdown_to_html(report["text"], toc)
    toc_links = "".join(
        f"<a href=\"#{html.escape(str(item['slug']))}\" class=\"toc-link level-{item['level']}\" data-detail-nav-link>{html.escape(str(item['title']))}</a>"
        for item in toc
        if int(item["level"]) in (2, 3)
    )
    body = f"""
    <div class="scroll-progress" aria-hidden="true"><span data-scroll-progress></span></div>
    <main class="shell report-layout">
      <nav class="top-nav">
        <a href="{html.escape('../index.html' if static_mode else '/')}" class="ghost-link">返回首页</a>
        <a href="{html.escape(f'../api/report/{report_date}.json' if static_mode else f'/api/report/{report_date}')}" class="ghost-link">查看 JSON</a>
      </nav>
      <header class="report-hero">
        <div>
          <p class="eyebrow">Research Issue</p>
          <h1>{html.escape(metadata['title'])}</h1>
          <p class="hero-text">{html.escape(metadata['cutoff'] or '暂无截止时间')}</p>
        </div>
        <div class="hero-card compact">
          <div class="metric-block">
            <span class="metric-label">市场灯号</span>
            <strong class="metric-value">{html.escape(str(report['traffic_light'] or '暂无'))}</strong>
          </div>
          <div class="metric-block">
            <span class="metric-label">综合风险</span>
            <strong class="metric-value">{html.escape(str(report['risk_level'] or '暂无'))}</strong>
          </div>
        </div>
      </header>
      <section class="detail-grid">
        <div class="detail-main">
          <article class="reader-card">
            {article_html}
          </article>
        </div>
        <aside class="detail-side">
          <section class="sticky-panel detail-toc">
            <div class="section-header tight">
              <div>
                <p class="eyebrow">Article Map</p>
                <h2>目录导航</h2>
              </div>
            </div>
            <nav class="toc-list">
              {toc_links or "<span class='toc-empty'>本期报告暂无结构化目录</span>"}
            </nav>
          </section>
          <section class="sticky-panel">
            <div class="section-header tight">
              <div>
                <p class="eyebrow">Action Cards</p>
                <h2>持仓速览</h2>
              </div>
            </div>
            <div class="mini-action-grid">
              {actions}
            </div>
          </section>
          <section class="sticky-panel">
            <div class="section-header tight">
              <div>
                <p class="eyebrow">Signal Pack</p>
                <h2>精确交易信号</h2>
              </div>
            </div>
            <div class="signal-stack">
              {signals}
            </div>
          </section>
          <section class="sticky-panel">
            <div class="section-header tight">
              <div>
                <p class="eyebrow">Next Session</p>
                <h2>明日观察</h2>
              </div>
            </div>
            <ul class="watch-list">
              {watchlist}
            </ul>
          </section>
        </aside>
      </section>
    </main>
    """
    return html_page("%s | %s" % (metadata["title"], TITLE), body, asset_prefix="../static/" if static_mode else "/static/")


def render_charts_page(static_mode: bool = False) -> bytes:
    payload = build_chart_series_payload()
    index_chart = render_multi_series_chart("主要指数相对表现", payload["dates"], payload["indices"], "起点=100")
    holding_chart = render_multi_series_chart("持仓标的相对表现", payload["dates"], payload["holdings"], "起点=100")
    index_summary = render_chart_summary(payload["indices"])
    holding_summary = render_chart_summary(payload["holdings"])

    body = f"""
    <main class="shell report-layout chart-page">
      <nav class="top-nav">
        <a href="{html.escape('index.html' if static_mode else '/')}" class="ghost-link">返回首页</a>
        <a href="{html.escape('api/charts.json' if static_mode else '/api/charts')}" class="ghost-link">查看图表 JSON</a>
      </nav>
      <header class="report-hero chart-hero">
        <div>
          <p class="eyebrow">Chart Lab</p>
          <h1>行情图表页</h1>
          <p class="hero-text">把散落在日报里的指数、持仓和风险轨迹抽成连续时间序列。这里更适合做趋势比较、相对强弱观察和持仓阶段复盘。</p>
        </div>
        <div class="hero-card compact">
          <div class="metric-block">
            <span class="metric-label">样本周期</span>
            <strong class="metric-value">{html.escape(payload['dates'][0] if payload['dates'] else '暂无')} → {html.escape(payload['dates'][-1] if payload['dates'] else '暂无')}</strong>
          </div>
          <p class="metric-summary">图表数值按各序列首个可用点归一化到 100，方便横向比较趋势强弱，而不是绝对价格高低。</p>
        </div>
      </header>
      <section class="chart-summary-grid">
        {index_summary}
      </section>
      {index_chart}
      <section class="chart-summary-grid second">
        {holding_summary}
      </section>
      {holding_chart}
    </main>
    """
    return html_page("行情图表 | %s" % TITLE, body, asset_prefix="static/" if static_mode else "/static/")


def export_static_site(output_dir: pathlib.Path) -> pathlib.Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    static_out = output_dir / "static"
    report_out = output_dir / "report"
    api_out = output_dir / "api" / "report"
    charts_json = output_dir / "api" / "charts.json"

    static_out.mkdir(parents=True, exist_ok=True)
    report_out.mkdir(parents=True, exist_ok=True)
    api_out.mkdir(parents=True, exist_ok=True)

    for asset in STATIC_DIR.iterdir():
      if asset.is_file():
        shutil.copy2(asset, static_out / asset.name)

    (output_dir / "index.html").write_bytes(render_home(static_mode=True))
    (output_dir / "charts.html").write_bytes(render_charts_page(static_mode=True))
    (output_dir / "api" / "dashboard.json").parent.mkdir(parents=True, exist_ok=True)
    (output_dir / "api" / "dashboard.json").write_text(
        json.dumps(build_dashboard_payload(), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    (output_dir / "api" / "reports.json").write_text(
        json.dumps({"reports": reports_index()}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    charts_json.write_text(
        json.dumps(build_chart_series_payload(), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    (output_dir / ".nojekyll").write_text("", encoding="utf-8")
    (output_dir / "404.html").write_bytes(render_home(static_mode=True))
    site_cname = os.environ.get("SITE_CNAME", "").strip()
    if site_cname:
        (output_dir / "CNAME").write_text(site_cname + "\n", encoding="utf-8")

    for report_meta in reports_index():
        report_date = report_meta["date"]
        report_data = load_report_by_date(report_date)
        if not report_data:
            continue
        (report_out / f"{report_date}.html").write_bytes(render_report(report_date, static_mode=True))
        payload = {
            "metadata": report_data["metadata"],
            "traffic_light": report_data["traffic_light"],
            "risk_level": report_data["risk_level"],
            "style_summary": report_data["style_summary"],
            "signals": report_data["signals"],
            "action_cards": report_data["action_cards"],
            "watchlist": report_data["watchlist"],
            "html": markdown_to_html(report_data["text"]),
        }
        (api_out / f"{report_date}.json").write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    return output_dir


class ReportHandler(BaseHTTPRequestHandler):
    server_version = "ReportSite/0.1"

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path

        if path == "/":
            body = render_home()
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        if path == "/charts":
            body = render_charts_page()
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        if path.startswith("/static/"):
            self.serve_static(path)
            return

        if path == "/api/dashboard":
            json_response(self, build_dashboard_payload())
            return

        if path == "/api/charts":
            json_response(self, build_chart_series_payload())
            return

        if path == "/api/reports":
            json_response(self, {"reports": reports_index()})
            return

        if path.startswith("/api/report/"):
            report_date = path.split("/api/report/", 1)[1]
            report = load_report_by_date(report_date)
            if not report:
                json_response(self, {"error": "report not found"}, status=404)
                return
            payload = {
                "metadata": report["metadata"],
                "traffic_light": report["traffic_light"],
                "risk_level": report["risk_level"],
                "style_summary": report["style_summary"],
                "signals": report["signals"],
                "action_cards": report["action_cards"],
                "watchlist": report["watchlist"],
                "html": markdown_to_html(report["text"]),
            }
            json_response(self, payload)
            return

        if path.startswith("/report/"):
            report_date = path.split("/report/", 1)[1]
            body = render_report(report_date)
            status = HTTPStatus.OK if load_report_by_date(report_date) else HTTPStatus.NOT_FOUND
            self.send_response(status)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        self.send_error(HTTPStatus.NOT_FOUND, "Not Found")

    def serve_static(self, path: str) -> None:
        target = STATIC_DIR / path.replace("/static/", "", 1)
        if not target.exists() or not target.is_file():
            self.send_error(HTTPStatus.NOT_FOUND, "Static asset not found")
            return
        data = target.read_bytes()
        if target.suffix == ".css":
            content_type = "text/css; charset=utf-8"
        elif target.suffix == ".js":
            content_type = "application/javascript; charset=utf-8"
        else:
            content_type = "application/octet-stream"
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, fmt: str, *args: object) -> None:
        return


def main() -> int:
    parser = argparse.ArgumentParser(description="Serve the U.S. market research report site.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--build-static", action="store_true", help="Export a static HTML version instead of starting a server.")
    parser.add_argument("--output-dir", default="site_dist", help="Output directory for --build-static.")
    args = parser.parse_args()

    if args.build_static:
        out_dir = export_static_site((ROOT / args.output_dir).resolve())
        print(f"Static site exported to {out_dir}")
        return 0

    server = ThreadingHTTPServer((args.host, args.port), ReportHandler)
    print(f"Serving report site at http://{args.host}:{args.port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
