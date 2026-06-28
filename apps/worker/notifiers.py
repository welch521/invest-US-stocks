from __future__ import annotations

import base64
import datetime as dt
import hashlib
import hmac
import json
import os
import pathlib
import smtplib
import ssl
import urllib.error
import urllib.request
from email.message import EmailMessage


PROJECT_ROOT = pathlib.Path(__file__).resolve().parents[2]


def send_email_notification(subject: str, body: str, recipient: str) -> None:
    smtp_host = os.environ.get("SMTP_HOST", "").strip()
    smtp_port = int(os.environ.get("SMTP_PORT", "465"))
    smtp_username = os.environ.get("SMTP_USERNAME", "").strip()
    smtp_password = os.environ.get("SMTP_PASSWORD", "").strip()
    sender = os.environ.get("SMTP_FROM", smtp_username).strip()
    if not (smtp_host and smtp_username and smtp_password and recipient):
        raise RuntimeError("SMTP environment is incomplete for email notification.")

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = sender
    msg["To"] = recipient
    msg.set_content(body)

    context = ssl.create_default_context()
    with smtplib.SMTP_SSL(smtp_host, smtp_port, context=context) as server:
        server.login(smtp_username, smtp_password)
        server.send_message(msg)


def _feishu_sign(timestamp: str, secret: str) -> str:
    digest = hmac.new(f"{timestamp}\n{secret}".encode("utf-8"), digestmod=hashlib.sha256).digest()
    return base64.b64encode(digest).decode("utf-8")


def send_feishu_notification(title: str, body: str, webhook_url: str, secret: str = "") -> None:
    payload = {
        "msg_type": "interactive",
        "card": {
            "schema": "2.0",
            "config": {"update_multi": True},
            "header": {
                "title": {"tag": "plain_text", "content": title},
                "template": "blue",
            },
            "body": {
                "direction": "vertical",
                "elements": [{"tag": "markdown", "content": body}],
            },
        },
    }
    if secret:
        timestamp = str(int(dt.datetime.now().timestamp()))
        payload["timestamp"] = timestamp
        payload["sign"] = _feishu_sign(timestamp, secret)

    request = urllib.request.Request(
        webhook_url,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            response.read()
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Feishu push failed: {exc}") from exc
