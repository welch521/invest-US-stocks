#!/usr/bin/env python3
import argparse
import base64
import datetime as dt
import hashlib
import hmac
import json
import os
import pathlib
import re
import socket
import sys
import urllib.error
import urllib.request
import urllib.parse
from typing import Optional


ROOT = pathlib.Path(__file__).resolve().parent
LOG_FILE = ROOT / "feishu_push.log"


def append_log(message: str) -> None:
    timestamp = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with LOG_FILE.open("a", encoding="utf-8") as fh:
        fh.write(f"[{timestamp}] {message}\n")


def load_env_file(path: pathlib.Path) -> None:
    if not path.exists():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        os.environ.setdefault(key, value)


def feishu_sign(timestamp: str, secret: str) -> str:
    string_to_sign = f"{timestamp}\n{secret}"
    digest = hmac.new(
        string_to_sign.encode("utf-8"),
        digestmod=hashlib.sha256,
    ).digest()
    return base64.b64encode(digest).decode("utf-8")


def today_report_path() -> Optional[pathlib.Path]:
    today = dt.datetime.now().strftime("%Y-%m-%d")
    exact = ROOT / f"美股收盘日报-{today}.md"
    if exact.exists():
        return exact
    reports = sorted(ROOT.glob("美股收盘日报-*.md"), key=lambda p: p.stat().st_mtime, reverse=True)
    return reports[0] if reports else None


def extract_section(text: str, heading: str, max_chars: int = 2400) -> str:
    pattern = re.compile(rf"(^##+\s+{re.escape(heading)}.*?)(?=^##\s+|\Z)", re.M | re.S)
    match = pattern.search(text)
    if not match:
        return ""
    section = match.group(1).strip()
    return section[:max_chars].rstrip()


def markdown_to_compact_text(markdown: str, max_chars: int = 3600) -> str:
    text = markdown
    text = re.sub(r"^#+\s*", "", text, flags=re.M)
    text = text.replace("`", "")
    text = re.sub(r"\n{3,}", "\n\n", text)
    text = text.strip()
    if len(text) <= max_chars:
        return text
    return text[:max_chars].rstrip() + "\n\n...内容较长，已截断。"


def build_message(args: argparse.Namespace) -> dict:
    if args.text:
        body = args.text.strip()
    else:
        report = pathlib.Path(args.file).expanduser().resolve() if args.file else today_report_path()
        if report and report.exists():
            content = report.read_text(encoding="utf-8", errors="replace")
            dashboard = extract_section(content, "A. 一页晨报仪表盘")
            signals = extract_section(content, "15. 今日交易信号与复盘跟踪", max_chars=1600)
            body = markdown_to_compact_text("\n\n".join(part for part in [dashboard, signals] if part))
            body += f"\n\n本地报告：{report}"
        else:
            body = "今日日报文件暂未生成，请检查自动化任务运行状态。"

    title = args.title or "美股自动化推送"
    template = args.template
    return {
        "msg_type": "interactive",
        "card": {
            "schema": "2.0",
            "config": {"update_multi": True},
            "header": {
                "title": {"tag": "plain_text", "content": title},
                "template": template,
            },
            "body": {
                "direction": "vertical",
                "padding": "12px 12px 12px 12px",
                "elements": [
                    {
                        "tag": "markdown",
                        "content": body,
                        "text_align": "left",
                        "text_size": "normal_v2",
                    }
                ],
            },
        },
    }


def post_to_feishu(payload: dict) -> None:
    load_env_file(ROOT / ".env")
    webhook = os.environ.get("FEISHU_WEBHOOK_URL", "").strip()
    secret = os.environ.get("FEISHU_SECRET", "").strip()
    if not webhook:
        message = "FEISHU_WEBHOOK_URL is not configured. Create .env from .env.example."
        append_log(message)
        raise SystemExit(message)

    parsed = urllib.parse.urlparse(webhook)
    host = parsed.hostname
    if not host:
        message = f"Invalid FEISHU_WEBHOOK_URL: {webhook}"
        append_log(message)
        raise SystemExit(message)

    try:
        socket.getaddrinfo(host, parsed.port or 443, 0, socket.SOCK_STREAM)
    except socket.gaierror as exc:
        message = (
            f"DNS resolution failed for host '{host}'. "
            f"Check network access or webhook domain. Original error: {exc}"
        )
        append_log(message)
        raise SystemExit(message) from exc

    if secret:
        timestamp = str(int(dt.datetime.now().timestamp()))
        payload["timestamp"] = timestamp
        payload["sign"] = feishu_sign(timestamp, secret)

    request = urllib.request.Request(
        webhook,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            result = response.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        message = f"Feishu webhook returned HTTP {exc.code}: {detail}"
        append_log(message)
        raise SystemExit(message) from exc
    except urllib.error.URLError as exc:
        message = f"Feishu webhook network error: {exc}"
        append_log(message)
        raise SystemExit(message) from exc

    try:
        data = json.loads(result)
    except json.JSONDecodeError:
        append_log(f"Feishu webhook returned non-JSON response: {result[:300]}")
        print(result)
        return

    if data.get("code") not in (0, None):
        message = f"Feishu webhook error: {result}"
        append_log(message)
        raise SystemExit(message)
    append_log("Feishu message sent successfully.")
    print("Feishu message sent.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Send the US market report summary to Feishu.")
    parser.add_argument("--file", help="Markdown report path. Defaults to today's latest report.")
    parser.add_argument("--text", help="Direct message text. Overrides --file.")
    parser.add_argument("--title", help="Feishu card title.")
    parser.add_argument("--template", default="blue", help="Feishu card header color template.")
    args = parser.parse_args()
    post_to_feishu(build_message(args))


if __name__ == "__main__":
    main()
