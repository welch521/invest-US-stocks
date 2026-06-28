#!/usr/bin/env python3
from __future__ import annotations

import datetime as dt
import json
import os
import pathlib
import sqlite3
import subprocess
import sys
import time
import uuid
from typing import Any

import psycopg
from psycopg.rows import dict_row

PROJECT_ROOT = pathlib.Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from apps.api.app.bootstrap import bootstrap_application  # noqa: E402
from apps.api.app.config import settings  # noqa: E402
from apps.api.app.queries import latest_market_overview, latest_portfolio, latest_signals, push_config  # noqa: E402
from report_site import load_report  # noqa: E402
from apps.worker.notifiers import send_email_notification, send_feishu_notification  # noqa: E402


def pg_conn() -> psycopg.Connection:
    return psycopg.connect(settings.database_url, row_factory=dict_row)


def record_job(status: str, started_at: float, error: str | None = None) -> None:
    finished_at = dt.datetime.now(dt.timezone.utc).isoformat()
    duration_ms = int((time.time() - started_at) * 1000)
    with pg_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                insert into system_jobs (job_key, status, last_run_at, last_error, last_duration_ms, metadata_json, updated_at)
                values (%s, %s, %s, %s, %s, %s, %s)
                on conflict (job_key) do update set
                    status = excluded.status,
                    last_run_at = excluded.last_run_at,
                    last_error = excluded.last_error,
                    last_duration_ms = excluded.last_duration_ms,
                    metadata_json = excluded.metadata_json,
                    updated_at = excluded.updated_at
                """,
                (
                    "daily_pipeline",
                    status,
                    finished_at,
                    error,
                    duration_ms,
                    json.dumps({"source": "worker"}, ensure_ascii=False),
                    finished_at,
                ),
            )
        conn.commit()


def run_command(args: list[str], cwd: pathlib.Path | None = None) -> None:
    result = subprocess.run(args, cwd=cwd or PROJECT_ROOT, text=True, capture_output=True)
    if result.returncode != 0:
        raise RuntimeError(
            f"Command failed: {' '.join(args)}\nstdout={result.stdout}\nstderr={result.stderr}"
        )


def maybe_generate_report() -> None:
    generator = os.environ.get("REPORT_GENERATOR_CMD", "").strip()
    if not generator:
        return
    result = subprocess.run(generator, cwd=PROJECT_ROOT, shell=True, text=True, capture_output=True)
    if result.returncode != 0:
        raise RuntimeError(f"Report generator failed:\nstdout={result.stdout}\nstderr={result.stderr}")


def latest_report_path() -> pathlib.Path | None:
    reports = sorted(PROJECT_ROOT.glob("美股收盘日报-*.md"), key=lambda path: path.stat().st_mtime, reverse=True)
    return reports[0] if reports else None


def load_recipients() -> list[dict[str, Any]]:
    with pg_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                select recipient_id, channel, label, target, enabled, config_json
                from push_recipients
                where enabled = true
                order by channel, label
                """
            )
            rows = list(cur.fetchall())
    recipients = []
    for row in rows:
        config = {}
        if row["config_json"]:
            try:
                config = json.loads(row["config_json"])
            except json.JSONDecodeError:
                config = {}
        recipients.append({**row, "config": config})
    return recipients


def load_existing_event(event_key: str, report_date: str) -> bool:
    with pg_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "select event_id from push_events where event_key = %s and report_date = %s",
                (event_key, report_date),
            )
            return cur.fetchone() is not None


def build_event_body(rule: dict[str, Any], report_path: pathlib.Path) -> str:
    parsed = load_report(report_path)
    overview = latest_market_overview()
    portfolio = latest_portfolio()
    signals = latest_signals()
    sections = rule.get("summary_sections", [])
    blocks: list[str] = []

    if "market_summary" in sections:
        snapshot = overview.get("snapshot") or {}
        blocks.append(
            "\n".join(
                [
                    f"市场灯号：{snapshot.get('traffic_light', '暂无')}",
                    f"综合风险：{snapshot.get('risk_level', '暂无')}",
                    f"风格摘要：{snapshot.get('style_summary', '暂无可靠数据')}",
                ]
            )
        )
    if "portfolio_summary" in sections:
        holdings = portfolio.get("holdings", [])[:4]
        lines = ["持仓摘要："]
        for row in holdings:
            lines.append(
                f"- {row['symbol']}｜{row.get('action_label') or '观察'}｜关键位 {row.get('key_level') or '暂无可靠数据'}"
            )
        blocks.append("\n".join(lines))
    if "signals_summary" in sections:
        signal_rows = signals.get("signals", [])[:4]
        lines = ["交易信号："]
        for row in signal_rows:
            lines.append(
                f"- {row['symbol']}｜{row.get('signal_label')}｜{row.get('strength') or ''}｜触发 {row.get('trigger_text') or '暂无可靠数据'}"
            )
        blocks.append("\n".join(lines))
    if "archive_link" in sections:
        report_date = parsed["metadata"]["date"]
        blocks.append(f"归档日期：{report_date}")
    if not blocks:
        blocks.append(parsed["metadata"]["summary"] or parsed["style_summary"] or "暂无摘要")
    return "\n\n".join(blocks)


def detect_events(report_path: pathlib.Path) -> list[dict[str, Any]]:
    config = push_config()
    rules = [rule for rule in config["rules"] if rule.get("enabled")]
    overview = latest_market_overview()
    portfolio = latest_portfolio()
    signals = latest_signals()
    report_date = overview.get("report", {}).get("report_date") or load_report(report_path)["metadata"]["date"]
    signal_rows = signals.get("signals", [])
    latest_snapshot = overview.get("snapshot") or {}

    with pg_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                select traffic_light
                from market_snapshots
                where market_date < %s
                order by market_date desc
                limit 1
                """,
                (report_date,),
            )
            previous_snapshot = cur.fetchone()
            cur.execute(
                """
                select symbol, signal_label
                from trading_signals
                where market_date < %s
                order by market_date desc
                """,
                (report_date,),
            )
            previous_signal_rows = list(cur.fetchall())

    previous_signal_map = {}
    for row in previous_signal_rows:
        previous_signal_map.setdefault(row["symbol"], row["signal_label"])

    events = []
    for rule in rules:
        event_key = rule["event_key"]
        if load_existing_event(event_key, report_date):
            continue
        if event_key == "daily_report_ready":
            events.append(rule)
        elif event_key == "market_traffic_change":
            previous = previous_snapshot["traffic_light"] if previous_snapshot else None
            current = latest_snapshot.get("traffic_light")
            if previous and current and previous != current:
                events.append(rule)
        elif event_key == "signal_downgrade":
            triggered = False
            for row in signal_rows:
                current = row.get("signal_label")
                previous = previous_signal_map.get(row["symbol"])
                if current in {"减仓观察", "止损触发", "回避"} and current != previous:
                    triggered = True
                    break
            if triggered:
                events.append(rule)
        elif event_key == "high_risk_holding":
            if any((row.get("risk_level") or "") in {"高", "中高"} for row in signal_rows):
                events.append(rule)
    return events


def send_event(rule: dict[str, Any], body: str, report_date: str) -> None:
    recipients = load_recipients()
    wanted_channels = set(rule.get("channels", []))
    matched = [recipient for recipient in recipients if recipient["channel"] in wanted_channels and recipient["target"]]
    status = "sent"
    error_message = None
    title = f"{rule['display_name']}｜{report_date}"
    sent_at = dt.datetime.now(dt.timezone.utc).isoformat()
    for recipient in matched:
        try:
            if recipient["channel"] == "email":
                send_email_notification(title, body, recipient["target"])
            elif recipient["channel"] == "feishu":
                send_feishu_notification(title, body, recipient["target"], recipient["config"].get("secret", ""))
            with pg_conn() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        insert into delivery_logs (
                            delivery_id, report_id, channel, recipient, delivery_type, success, sent_at, error_message
                        )
                        values (%s, %s, %s, %s, %s, %s, %s, %s)
                        """,
                        (
                            f"delivery_{uuid.uuid4().hex}",
                            f"report_{report_date.replace('-', '')}_close",
                            recipient["channel"],
                            recipient["target"],
                            rule["event_key"],
                            1,
                            sent_at,
                            None,
                        ),
                    )
                conn.commit()
        except Exception as exc:
            status = "partial_failed"
            error_message = str(exc)
            with pg_conn() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        insert into delivery_logs (
                            delivery_id, report_id, channel, recipient, delivery_type, success, sent_at, error_message
                        )
                        values (%s, %s, %s, %s, %s, %s, %s, %s)
                        """,
                        (
                            f"delivery_{uuid.uuid4().hex}",
                            f"report_{report_date.replace('-', '')}_close",
                            recipient["channel"],
                            recipient["target"],
                            rule["event_key"],
                            0,
                            sent_at,
                            str(exc),
                        ),
                    )
                conn.commit()

    with pg_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                insert into push_events (event_id, event_key, status, title, body, channels_json, report_date, sent_at, error_message)
                values (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    f"push_{uuid.uuid4().hex}",
                    rule["event_key"],
                    status,
                    title,
                    body,
                    json.dumps(rule.get("channels", []), ensure_ascii=False),
                    report_date,
                    sent_at,
                    error_message,
                ),
            )
        conn.commit()


def run_pipeline() -> None:
    started = time.time()
    bootstrap_application()
    try:
        maybe_generate_report()
        run_command([sys.executable, str(PROJECT_ROOT / "ingest_reports_to_sqlite.py"), "--db", str(PROJECT_ROOT / "investment_agent.db")])
        run_command([sys.executable, str(PROJECT_ROOT / "review_signals.py"), "--db", str(PROJECT_ROOT / "investment_agent.db"), "--latest-only"])
        run_command([sys.executable, str(PROJECT_ROOT / "apps/api/scripts/import_sqlite_to_postgres.py"), "--sqlite", str(PROJECT_ROOT / "investment_agent.db")])
        report_path = latest_report_path()
        if not report_path:
            raise RuntimeError("No generated report found after pipeline import.")
        overview = latest_market_overview()
        report_date = overview.get("report", {}).get("report_date") or load_report(report_path)["metadata"]["date"]
        for rule in detect_events(report_path):
            body = build_event_body(rule, report_path)
            send_event(rule, body, report_date)
        record_job("success", started)
    except Exception as exc:
        record_job("failed", started, str(exc))
        raise


if __name__ == "__main__":
    run_pipeline()
