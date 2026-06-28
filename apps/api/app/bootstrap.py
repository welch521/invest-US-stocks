from __future__ import annotations

import datetime as dt
import uuid
from pathlib import Path

from .config import APP_ROOT, settings
from .db import execute, fetch_all, fetch_one, get_conn, to_json_text
from .security import hash_password


SCHEMA_PATH = APP_ROOT / "schema.sql"


def ensure_schema() -> None:
    schema_sql = SCHEMA_PATH.read_text(encoding="utf-8")
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(schema_sql)
        conn.commit()


def ensure_admin_user() -> None:
    now = dt.datetime.now(dt.timezone.utc).isoformat()
    password_hash = hash_password(settings.admin_password)
    row = fetch_one("select user_id, username from app_users where username = %s", (settings.admin_username,))
    if row:
        execute(
            """
            update app_users
            set display_name = %s,
                password_hash = %s,
                updated_at = %s
            where username = %s
            """,
            (
                settings.admin_display_name,
                password_hash,
                now,
                settings.admin_username,
            ),
        )
        return
    execute(
        """
        insert into app_users (user_id, username, display_name, password_hash, created_at, updated_at)
        values (%s, %s, %s, %s, %s, %s)
        """,
        (
            f"user_{uuid.uuid4().hex}",
            settings.admin_username,
            settings.admin_display_name,
            password_hash,
            now,
            now,
        ),
    )


def ensure_module_registry() -> None:
    now = dt.datetime.now(dt.timezone.utc).isoformat()
    modules = [
        ("market-overview", "市场总览", "market", True, 10, "指数、风格、风险灯号与宏观摘要"),
        ("market-charts", "图表中心", "market", True, 20, "主要指数与持仓走势"),
        ("market-expansion", "扩展模块预留", "market", True, 30, "板块热力、主题跟踪与宽度扩展"),
        ("personal-portfolio", "持仓总览", "personal", True, 10, "当前持仓动作、关键位和风险"),
        ("personal-signals", "买卖建议", "personal", True, 20, "交易信号、目标位和复盘标准"),
        ("archive-center", "历史归档", "archive", True, 10, "历史日报搜索、筛选与深读"),
        ("push-settings", "推送设置", "settings", True, 10, "推送规则、接收目标与发送模板"),
    ]
    for module_key, title, category, enabled, sort_order, description in modules:
        execute(
            """
            insert into module_registry (
                module_id, module_key, title, category, enabled, sort_order, description, created_at, updated_at
            )
            values (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            on conflict (module_key) do update set
                title = excluded.title,
                category = excluded.category,
                enabled = excluded.enabled,
                sort_order = excluded.sort_order,
                description = excluded.description,
                updated_at = excluded.updated_at
            """,
            (
                f"module_{module_key}",
                module_key,
                title,
                category,
                enabled,
                sort_order,
                description,
                now,
                now,
            ),
        )


def ensure_push_defaults() -> None:
    now = dt.datetime.now(dt.timezone.utc).isoformat()
    rules = [
        ("daily_report_ready", "日报完成推送", True, ["email", "feishu"], ["market_summary", "portfolio_summary", "signals_summary", "archive_link"]),
        ("market_traffic_change", "市场灯号变化提醒", True, ["feishu"], ["market_summary", "signals_summary"]),
        ("signal_downgrade", "持仓信号降级提醒", True, ["email", "feishu"], ["portfolio_summary", "signals_summary"]),
        ("high_risk_holding", "高风险持仓提醒", True, ["email", "feishu"], ["portfolio_summary", "signals_summary"]),
    ]
    for event_key, display_name, enabled, channels, sections in rules:
        execute(
            """
            insert into push_rules (
                rule_id, event_key, display_name, enabled, channels_json, summary_sections_json, created_at, updated_at
            )
            values (%s, %s, %s, %s, %s, %s, %s, %s)
            on conflict (event_key) do update set
                display_name = excluded.display_name,
                enabled = excluded.enabled,
                channels_json = excluded.channels_json,
                summary_sections_json = excluded.summary_sections_json,
                updated_at = excluded.updated_at
            """,
            (
                f"rule_{event_key}",
                event_key,
                display_name,
                enabled,
                to_json_text(channels),
                to_json_text(sections),
                now,
                now,
            ),
        )

    default_recipients = [
        ("email", "默认邮箱", settings.admin_username if "@" in settings.admin_username else "", {"source": "env"}),
        ("feishu", "默认飞书", "", {"source": "env"}),
    ]
    if fetch_all("select recipient_id from push_recipients limit 1"):
        return
    for channel, label, target, config in default_recipients:
        execute(
            """
            insert into push_recipients (
                recipient_id, channel, label, target, enabled, config_json, created_at, updated_at
            )
            values (%s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                f"recipient_{uuid.uuid4().hex}",
                channel,
                label,
                target,
                bool(target),
                to_json_text(config),
                now,
                now,
            ),
        )


def ensure_system_jobs() -> None:
    now = dt.datetime.now(dt.timezone.utc).isoformat()
    jobs = [
        ("daily_pipeline", "idle", None, None, None, {"kind": "scheduler"}),
        ("archive_import", "idle", None, None, None, {"kind": "bootstrap"}),
    ]
    for job_key, status, last_run_at, last_error, duration, metadata in jobs:
        execute(
            """
            insert into system_jobs (
                job_key, status, last_run_at, last_error, last_duration_ms, metadata_json, updated_at
            )
            values (%s, %s, %s, %s, %s, %s, %s)
            on conflict (job_key) do nothing
            """,
            (job_key, status, last_run_at, last_error, duration, to_json_text(metadata), now),
        )


def bootstrap_application() -> None:
    ensure_schema()
    ensure_admin_user()
    ensure_module_registry()
    ensure_push_defaults()
    ensure_system_jobs()
