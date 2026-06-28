from __future__ import annotations

import pathlib
import sys
from typing import Any

from .config import PROJECT_ROOT
from .db import fetch_all, fetch_one, from_json_text, to_json_text, execute

if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from report_site import load_report, markdown_to_html  # type: ignore  # noqa: E402


def latest_report_record() -> dict[str, Any] | None:
    return fetch_one(
        """
        select report_id, report_date, market_date, market_status, title, summary, markdown_path, generated_at
        from reports
        order by report_date desc
        limit 1
        """
    )


def latest_market_overview() -> dict[str, Any]:
    latest_report = latest_report_record()
    latest_snapshot = fetch_one(
        """
        select market_date, status, traffic_light, risk_level, style_summary, confidence
        from market_snapshots
        order by market_date desc
        limit 1
        """
    )
    latest_macro = fetch_one(
        """
        select market_date, treasury_2y, treasury_10y, treasury_30y, dxy, gold, wti, brent, pce_yoy, core_pce_yoy, gdp_value
        from macro_snapshots
        order by market_date desc
        limit 1
        """
    )
    focus = {"three_points": [], "watchlist": []}
    if latest_report and latest_report.get("markdown_path"):
        parsed = load_report(pathlib.Path(str(latest_report["markdown_path"])))
        focus = {
            "three_points": parsed.get("three_points", []),
            "watchlist": parsed.get("watchlist", [])[:3],
        }
    assets = fetch_all(
        """
        with latest_date as (
            select max(market_date) as market_date from asset_snapshots
        )
        select symbol, asset_type, close_price, day_change_pct
        from asset_snapshots
        where market_date = (select market_date from latest_date)
          and symbol in ('S&P 500', 'Nasdaq Composite', 'Dow Jones', 'QQQ', 'Russell 2000', 'IWM', 'SMH')
        order by symbol
        """
    )
    return {
        "report": latest_report,
        "snapshot": latest_snapshot,
        "macro": latest_macro,
        "assets": assets,
        "focus": focus,
    }


def chart_payload() -> dict[str, Any]:
    dates = [
        row["report_date"]
        for row in fetch_all("select report_date from reports where report_date <> '' order by report_date")
    ]
    aliases = {
        "S&P 500": ("S&P 500",),
        "Nasdaq": ("Nasdaq Composite",),
        "QQQ": ("Nasdaq 100 / QQQ", "QQQ"),
        "IWM": ("Russell 2000 / IWM", "Russell 2000", "IWM"),
        "Dow": ("Dow Jones",),
        "INTC": ("INTC",),
        "FFAI": ("FFIE / FFAI",),
        "GOOGL": ("GOOGL / GOOG",),
        "BABA": ("BABA",),
    }
    rows = fetch_all(
        """
        select market_date, symbol, close_price
        from asset_snapshots
        where close_price is not null
        order by market_date, symbol
        """
    )
    price_map: dict[str, dict[str, float]] = {}
    for row in rows:
        price_map.setdefault(str(row["market_date"]), {})[str(row["symbol"])] = float(row["close_price"])

    def build_series(label: str, color: str, alias_keys: tuple[str, ...]) -> dict[str, Any]:
        values = []
        for date in dates:
            value = None
            for alias in alias_keys:
                candidate = price_map.get(date, {}).get(alias)
                if candidate is not None:
                    value = candidate
                    break
            values.append(value)
        return {"label": label, "color": color, "values": values}

    return {
        "dates": dates,
        "indices": [
            build_series("S&P 500", "#b7472a", aliases["S&P 500"]),
            build_series("Nasdaq", "#213b75", aliases["Nasdaq"]),
            build_series("QQQ", "#146356", aliases["QQQ"]),
            build_series("IWM", "#d89b2b", aliases["IWM"]),
            build_series("Dow", "#7c5cff", aliases["Dow"]),
        ],
        "holdings": [
            build_series("INTC", "#b7472a", aliases["INTC"]),
            build_series("FFAI", "#5b5148", aliases["FFAI"]),
            build_series("GOOGL", "#146356", aliases["GOOGL"]),
            build_series("BABA", "#213b75", aliases["BABA"]),
        ],
    }


def market_modules() -> list[dict[str, Any]]:
    return fetch_all(
        """
        select module_key, title, category, enabled, sort_order, description
        from module_registry
        where category = 'market'
        order by sort_order
        """
    )


def latest_portfolio() -> dict[str, Any]:
    latest_date_row = fetch_one("select max(market_date) as market_date from holding_snapshots")
    latest_date = latest_date_row["market_date"] if latest_date_row else None
    holdings = fetch_all(
        """
        select market_date, symbol, close_price, action_label, key_level, do_first, avoid_first, risk_level
        from holding_snapshots
        where market_date = %s
        order by symbol
        """,
        (latest_date,),
    ) if latest_date else []
    push_history = fetch_all(
        """
        select event_key, status, title, report_date, sent_at, error_message
        from push_events
        order by sent_at desc
        limit 10
        """
    )
    return {"market_date": latest_date, "holdings": holdings, "push_history": push_history}


def latest_signals() -> dict[str, Any]:
    latest_date_row = fetch_one("select max(market_date) as market_date from trading_signals")
    latest_date = latest_date_row["market_date"] if latest_date_row else None
    signals = fetch_all(
        """
        select market_date, symbol, current_price_text, current_price_num, signal_label, strength, direction,
               trigger_text, entry_zone, invalidation_level, target_1, target_2,
               risk_reward_text, position_sizing_text, risk_level, confidence
        from trading_signals
        where market_date = %s
        order by symbol
        """,
        (latest_date,),
    ) if latest_date else []
    return {"market_date": latest_date, "signals": signals}


def archive_reports(search: str = "", symbol: str = "", signal_label: str = "") -> list[dict[str, Any]]:
    rows = fetch_all(
        """
        select report_date, market_status, title, summary, markdown_path
        from reports
        where report_date <> ''
        order by report_date desc
        """
    )
    search_term = search.strip().lower()
    symbol_term = symbol.strip().lower()
    label_term = signal_label.strip().lower()
    filtered = []
    for row in rows:
        include = True
        if search_term and search_term not in str(row["title"]).lower() and search_term not in str(row["summary"]).lower() and search_term not in str(row["report_date"]).lower():
            include = False
        if include and (symbol_term or label_term) and row.get("markdown_path"):
            parsed = load_report(pathlib.Path(str(row["markdown_path"])))
            signal_rows = parsed.get("signals", [])
            if symbol_term and not any(symbol_term in str(signal[0]).lower() for signal in signal_rows if signal):
                include = False
            if label_term and not any(label_term in str(signal[2]).lower() for signal in signal_rows if len(signal) > 2):
                include = False
        if include:
            filtered.append(row)
    return filtered


def archive_report_detail(report_date: str) -> dict[str, Any] | None:
    row = fetch_one(
        """
        select report_date, market_status, title, summary, markdown_path, generated_at
        from reports
        where report_date = %s
        """,
        (report_date,),
    )
    if not row or not row.get("markdown_path"):
        return None
    parsed = load_report(pathlib.Path(str(row["markdown_path"])))
    toc: list[dict[str, Any]] = []
    html = markdown_to_html(parsed["text"], toc)
    return {
        "metadata": row,
        "traffic_light": parsed.get("traffic_light"),
        "risk_level": parsed.get("risk_level"),
        "style_summary": parsed.get("style_summary"),
        "action_cards": parsed.get("action_cards", []),
        "signals": parsed.get("signals", []),
        "watchlist": parsed.get("watchlist", []),
        "toc": toc,
        "html": html,
    }


def push_config() -> dict[str, Any]:
    rules = fetch_all(
        """
        select rule_id, event_key, display_name, enabled, channels_json, summary_sections_json, created_at, updated_at
        from push_rules
        order by event_key
        """
    )
    recipients = fetch_all(
        """
        select recipient_id, channel, label, target, enabled, config_json, created_at, updated_at
        from push_recipients
        order by channel, label
        """
    )
    for rule in rules:
        rule["channels"] = from_json_text(rule.pop("channels_json", None), [])
        rule["summary_sections"] = from_json_text(rule.pop("summary_sections_json", None), [])
    for recipient in recipients:
        recipient["config"] = from_json_text(recipient.pop("config_json", None), {})
    return {"rules": rules, "recipients": recipients}


def update_push_config(payload: dict[str, Any]) -> dict[str, Any]:
    rules = payload.get("rules", [])
    recipients = payload.get("recipients", [])
    for rule in rules:
        execute(
            """
            update push_rules
            set enabled = %s,
                channels_json = %s,
                summary_sections_json = %s,
                updated_at = now()::text
            where rule_id = %s
            """,
            (
                bool(rule.get("enabled", True)),
                to_json_text(rule.get("channels", [])),
                to_json_text(rule.get("summary_sections", [])),
                rule["rule_id"],
            ),
        )
    for recipient in recipients:
        execute(
            """
            update push_recipients
            set enabled = %s,
                label = %s,
                target = %s,
                config_json = %s,
                updated_at = now()::text
            where recipient_id = %s
            """,
            (
                bool(recipient.get("enabled", True)),
                recipient.get("label", ""),
                recipient.get("target", ""),
                to_json_text(recipient.get("config", {})),
                recipient["recipient_id"],
            ),
        )
    return push_config()


def push_history() -> list[dict[str, Any]]:
    rows = fetch_all(
        """
        select event_id, event_key, status, title, body, channels_json, report_date, sent_at, error_message
        from push_events
        order by sent_at desc nulls last, report_date desc
        limit 50
        """
    )
    for row in rows:
        row["channels"] = from_json_text(row.pop("channels_json", None), [])
    return rows


def system_jobs() -> list[dict[str, Any]]:
    rows = fetch_all(
        """
        select job_key, status, last_run_at, last_error, last_duration_ms, metadata_json, updated_at
        from system_jobs
        order by job_key
        """
    )
    for row in rows:
        row["metadata"] = from_json_text(row.pop("metadata_json", None), {})
    return rows
