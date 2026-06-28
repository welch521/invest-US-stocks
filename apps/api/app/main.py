from __future__ import annotations

from typing import Any

from fastapi import Depends, FastAPI, HTTPException, Request, Response, status
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from .bootstrap import bootstrap_application
from .config import settings
from .db import fetch_one
from .queries import (
    archive_report_detail,
    archive_reports,
    chart_payload,
    latest_market_overview,
    latest_portfolio,
    latest_signals,
    market_modules,
    push_config,
    push_history,
    system_jobs,
    update_push_config,
)
from .security import create_session_token, decode_session_token, verify_password


class LoginPayload(BaseModel):
    username: str
    password: str


class PushRulePayload(BaseModel):
    rule_id: str
    enabled: bool = True
    channels: list[str] = Field(default_factory=list)
    summary_sections: list[str] = Field(default_factory=list)


class PushRecipientPayload(BaseModel):
    recipient_id: str
    label: str
    target: str
    enabled: bool = True
    config: dict[str, Any] = Field(default_factory=dict)


class PushConfigPayload(BaseModel):
    rules: list[PushRulePayload] = Field(default_factory=list)
    recipients: list[PushRecipientPayload] = Field(default_factory=list)


app = FastAPI(title=settings.app_name, version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.frontend_origin, "http://localhost:3000", "http://127.0.0.1:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
def startup() -> None:
    bootstrap_application()


def current_user(request: Request) -> dict[str, Any]:
    token = request.cookies.get(settings.session_cookie_name)
    if not token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="not authenticated")
    payload = decode_session_token(token)
    if not payload:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="invalid session")
    row = fetch_one(
        """
        select user_id, username, display_name, created_at, updated_at
        from app_users
        where username = %s
        """,
        (payload["sub"],),
    )
    if not row:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="user not found")
    return row


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/auth/session")
def auth_session(user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    return {"authenticated": True, "user": user}


@app.post("/auth/login")
def login(payload: LoginPayload, response: Response) -> dict[str, Any]:
    row = fetch_one(
        """
        select user_id, username, display_name, password_hash
        from app_users
        where username = %s
        """,
        (payload.username,),
    )
    if not row or not verify_password(payload.password, str(row["password_hash"])):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="invalid credentials")
    token = create_session_token(payload.username)
    response.set_cookie(
        settings.session_cookie_name,
        token,
        httponly=True,
        samesite="lax",
        secure=False,
        max_age=settings.session_days * 24 * 60 * 60,
        path="/",
    )
    return {"ok": True, "user": {"username": row["username"], "display_name": row["display_name"]}}


@app.post("/auth/logout")
def logout(response: Response) -> dict[str, bool]:
    response.delete_cookie(settings.session_cookie_name, path="/")
    return {"ok": True}


@app.get("/api/market/overview")
def market_overview(user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    return latest_market_overview()


@app.get("/api/market/charts")
def market_charts(user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    return chart_payload()


@app.get("/api/market/modules")
def market_module_list(user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    return {"modules": market_modules()}


@app.get("/api/personal/portfolio")
def personal_portfolio(user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    return latest_portfolio()


@app.get("/api/personal/signals")
def personal_signals(user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    return latest_signals()


@app.get("/api/reports")
def reports(search: str = "", symbol: str = "", signal: str = "", user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    return {"reports": archive_reports(search=search, symbol=symbol, signal_label=signal)}


@app.get("/api/reports/{report_date}")
def report_detail(report_date: str, user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    payload = archive_report_detail(report_date)
    if not payload:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="report not found")
    return payload


@app.get("/api/push/config")
def get_push_config(user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    return push_config()


@app.put("/api/push/config")
def put_push_config(payload: PushConfigPayload, user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    return update_push_config(payload.model_dump())


@app.get("/api/push/history")
def get_push_history(user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    return {"events": push_history()}


@app.get("/api/system/jobs")
def get_system_jobs(user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    return {"jobs": system_jobs()}
