from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


APP_ROOT = Path(__file__).resolve().parents[1]
PROJECT_ROOT = Path(__file__).resolve().parents[3]


def _bool_env(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    app_name: str = os.environ.get("APP_NAME", "US Market Research Terminal")
    app_env: str = os.environ.get("APP_ENV", "development")
    api_host: str = os.environ.get("API_HOST", "0.0.0.0")
    api_port: int = int(os.environ.get("API_PORT", "8000"))
    database_url: str = os.environ.get(
        "DATABASE_URL",
        "postgresql://market_user:market_password@127.0.0.1:5432/market_terminal",
    )
    sqlite_path: str = os.environ.get(
        "SQLITE_PATH",
        str(PROJECT_ROOT / "investment_agent.db"),
    )
    session_cookie_name: str = os.environ.get("SESSION_COOKIE_NAME", "market_terminal_session")
    session_secret: str = os.environ.get("SESSION_SECRET", "change-me-before-production")
    session_days: int = int(os.environ.get("SESSION_DAYS", "7"))
    admin_username: str = os.environ.get("ADMIN_USERNAME", "admin")
    admin_password: str = os.environ.get("ADMIN_PASSWORD", "change-me")
    admin_display_name: str = os.environ.get("ADMIN_DISPLAY_NAME", "Terminal Admin")
    frontend_origin: str = os.environ.get("FRONTEND_ORIGIN", "http://localhost")
    allow_public_market_routes: bool = _bool_env("ALLOW_PUBLIC_MARKET_ROUTES", False)
    report_root: str = os.environ.get("REPORT_ROOT", str(PROJECT_ROOT))


settings = Settings()
