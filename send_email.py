#!/usr/bin/env python3
import argparse
import datetime as dt
import mimetypes
import os
import pathlib
import re
import smtplib
import subprocess
import sys
from email.message import EmailMessage
from typing import Optional


ROOT = pathlib.Path(__file__).resolve().parent
LOG_FILE = ROOT / "email_push.log"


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
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def today_report_path() -> Optional[pathlib.Path]:
    reports = []
    for report in ROOT.glob("美股收盘日报-*.md"):
        reports.append((report.stat().st_mtime, report))
    if not reports:
        return None
    reports.sort(reverse=True)
    return reports[0][1]


def extract_section(text: str, heading: str, max_chars: int = 2400) -> str:
    lines = text.splitlines()
    start_idx = None
    heading_level = None

    for idx, line in enumerate(lines):
        stripped = line.strip()
        if not stripped.startswith("#"):
            continue
        match = re.match(r"^(#+)\s+(.*)$", stripped)
        if not match:
            continue
        level = len(match.group(1))
        title = match.group(2).strip()
        if title == heading:
            start_idx = idx
            heading_level = level
            break

    if start_idx is None or heading_level is None:
        return ""

    collected = [lines[start_idx]]
    for line in lines[start_idx + 1 :]:
        stripped = line.strip()
        match = re.match(r"^(#+)\s+(.*)$", stripped)
        if match and len(match.group(1)) <= heading_level:
            break
        collected.append(line)

    section = "\n".join(collected).strip()
    return section[:max_chars].rstrip()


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


def clean_cell(text: str) -> str:
    return normalize_text(text).strip("| ").strip()


def first_inline_code(section: str) -> str:
    match = re.search(r"`([^`]+)`", section)
    return match.group(1).strip() if match else ""


def bullet_lines(section: str, limit: int = 5) -> list[str]:
    bullets = []
    for line in section.splitlines():
        stripped = line.strip()
        if re.match(r"^[-*]\s+", stripped):
            bullets.append(re.sub(r"^[-*]\s+", "", stripped))
        elif re.match(r"^\d+\.\s+", stripped):
            bullets.append(re.sub(r"^\d+\.\s+", "", stripped))
        if len(bullets) >= limit:
            break
    return bullets


def compact_score_lines(section: str) -> list[str]:
    rows = parse_markdown_table(section)
    if len(rows) < 2:
        return []
    scores = []
    for row in rows[1:]:
        if len(row) < 3:
            continue
        scores.append(f"{row[0]} {row[2]} {row[1]}")
    return scores[:6]


def holdings_card_lines(report_text: str) -> list[str]:
    action_card = extract_section(report_text, "A6.1 我的持仓行动卡", max_chars=1600)
    rows = parse_markdown_table(action_card)
    cards = []
    if len(rows) >= 2:
        for row in rows[1:]:
            if len(row) < 5:
                continue
            cards.append(f"{row[0]}｜{row[1]}｜关键位 {row[2]}｜先做 {row[3]}｜别做 {row[4]}")
        if cards:
            return cards[:4]

    signal_lights = extract_section(report_text, "A6. 重点个股信号灯", max_chars=1800)
    rows = parse_markdown_table(signal_lights)
    for row in rows[1:]:
        if len(row) < 4:
            continue
        symbol = row[0]
        if not any(key in symbol for key in ["INTC", "FF", "GOOG", "BABA"]):
            continue
        cards.append(f"{symbol}｜{row[2]}｜原因 {row[3]}")
    return cards[:4]


def top_watch_lines(report_text: str) -> list[str]:
    watch = extract_section(report_text, "A7. 明日观察 Top 10", max_chars=2200)
    rows = parse_markdown_table(watch)
    lines = []
    for row in rows[1:]:
        if len(row) < 3:
            continue
        lines.append(f"{row[0]}｜{row[1]}｜{row[2]}")
    return lines[:3]


def normalize_text(text: str) -> str:
    text = text.replace("`", "")
    text = re.sub(r"\[S\d+\]", "", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def one_line_from_panel(report_text: str, prefix: str) -> str:
    panel = extract_section(report_text, "A0. 30 秒决策面板", max_chars=1800)
    for line in panel.splitlines():
        stripped = line.strip()
        if stripped.startswith(prefix):
            return normalize_text(stripped.split("：", 1)[1] if "：" in stripped else stripped)
    return ""


def action_summary(cards: list[str]) -> tuple[list[str], list[str]]:
    dos, donts = [], []
    for card in cards:
        parts = [p.strip() for p in card.split("｜")]
        if len(parts) < 5:
            continue
        symbol = parts[0]
        advice = parts[1]
        key = parts[2].replace("关键位 ", "")
        do_text = parts[3].replace("先做 ", "")
        dont_text = parts[4].replace("别做 ", "")
        dos.append(f"{symbol}：{advice}，盯 {key}，{do_text}")
        donts.append(f"{symbol}：{dont_text}")
    return dos[:3], donts[:3]


def traffic_light_only(section: str) -> str:
    code = first_inline_code(section)
    if "：" in code:
        return code.split("：", 1)[0].strip()
    return code


def ascii_bar(score_text: str) -> str:
    match = re.search(r"(\d)/5", score_text)
    if not match:
        return score_text
    value = int(match.group(1))
    return "[" + "#" * value + "-" * (5 - value) + f"] {value}/5"


def pad(text: str, width: int) -> str:
    return text[:width].ljust(width)


def boxed_title(title: str) -> str:
    core = f" {title} "
    return "=" * max(8, 60 - len(core) // 2) + core + "=" * max(8, 60 - len(core) // 2)


def signal_rows(report_text: str) -> list[dict[str, str]]:
    section = extract_section(report_text, "15.2 我的持仓交易信号", max_chars=4000)
    rows = parse_markdown_table(section)
    if len(rows) < 2:
        return []

    signals = []
    for row in rows[1:]:
        if len(row) < 15:
            continue
        signals.append(
            {
                "symbol": clean_cell(row[0]),
                "price": clean_cell(row[1]),
                "signal": clean_cell(row[2]),
                "strength": clean_cell(row[3]),
                "direction": clean_cell(row[4]),
                "trigger": clean_cell(row[5]),
                "entry": clean_cell(row[6]),
                "stop": clean_cell(row[7]),
                "t1": clean_cell(row[8]),
                "t2": clean_cell(row[9]),
                "rr": clean_cell(row[10]),
                "position": clean_cell(row[11]),
                "risk": clean_cell(row[12]),
                "period": clean_cell(row[13]),
                "confidence": clean_cell(row[14]),
            }
        )
    return signals[:4]


def risk_radar_lines(report_text: str, limit: int = 4) -> list[str]:
    section = extract_section(report_text, "16. 风险提示", max_chars=2200)
    rows = parse_markdown_table(section)
    items = []
    for row in rows[1:]:
        if len(row) < 3:
            continue
        items.append(f"{clean_cell(row[0])}｜{clean_cell(row[1])}｜{clean_cell(row[2])}")
    return items[:limit]


def final_focus_lines(report_text: str, limit: int = 5) -> list[str]:
    section = extract_section(report_text, "17. 最终结论", max_chars=2200)
    bullets = bullet_lines(section, limit=limit)
    if bullets:
        return [clean_cell(item) for item in bullets[:limit]]
    lines = []
    for raw in section.splitlines():
        text = clean_cell(raw)
        if not text or text.startswith("###"):
            continue
        if len(text) < 8:
            continue
        lines.append(text)
        if len(lines) >= limit:
            break
    return lines


def render_signal_cards(rows: list[dict[str, str]]) -> list[str]:
    lines = []
    for row in rows:
        lines.extend(
            [
                f"{row['symbol']} | {row['signal']} | {row['strength']} | {row['direction']} | 当前价 {row['price']}",
                f"  触发: {row['trigger']}",
                f"  区间: {row['entry']} | 失效: {row['stop']}",
                f"  目标: T1 {row['t1']} / T2 {row['t2']} | 风报比: {row['rr']}",
                f"  仓位: {row['position']} | 风险: {row['risk']} | 周期: {row['period']} | 置信度: {row['confidence']}",
            ]
        )
    return lines


def render_holdings_table(cards: list[str]) -> list[str]:
    rows = []
    for card in cards:
        parts = [p.strip() for p in card.split("｜")]
        if len(parts) < 5:
            continue
        symbol = parts[0]
        advice = parts[1]
        key = parts[2].replace("关键位 ", "")
        do_text = parts[3].replace("先做 ", "")
        dont_text = parts[4].replace("别做 ", "")
        rows.append((symbol, advice, key, do_text, dont_text))

    if not rows:
        return []

    lines = [
        pad("股票", 16) + pad("建议", 14) + pad("关键位", 12) + pad("先做", 18) + "先别做",
        "-" * 72,
    ]
    for symbol, advice, key, do_text, dont_text in rows:
        lines.append(
            pad(symbol, 16)
            + pad(advice, 14)
            + pad(key, 12)
            + pad(do_text, 18)
            + dont_text
        )
    return lines


def build_email_body(report: pathlib.Path) -> str:
    content = report.read_text(encoding="utf-8", errors="replace")
    status_match = re.search(r"市场状态：(.+)", content)
    status = status_match.group(1).strip() if status_match else "暂无可靠数据"
    insufficiency = "个性化精度不足" if "个性化精度不足" in content else ""

    a1 = extract_section(content, "A1. 市场红绿灯", max_chars=600)
    a2 = extract_section(content, "A2. 六维评分", max_chars=2200)
    a3 = extract_section(content, "A3. 今日最重要的 5 个结论", max_chars=1200)
    a8 = extract_section(content, "A8. 综合风险等级", max_chars=500)
    risk_level = first_inline_code(a8) or "暂无可靠数据"
    style_line = one_line_from_panel(content, "风格判断")
    watch_first = one_line_from_panel(content, "先看")
    avoid_first = one_line_from_panel(content, "先别做")
    signal_summaries = signal_rows(content)
    radar = risk_radar_lines(content)
    closing_focus = final_focus_lines(content)

    lines = [f"美股收盘日报｜{report.stem.removeprefix('美股收盘日报-')}"]
    if insufficiency:
        lines.append("个性化精度：不足（默认风险模型）")
    lines.extend(
        [
            "",
            boxed_title("30 秒决策面板"),
            f"市场状态  {status}",
            f"市场灯号  {traffic_light_only(a1) or '暂无可靠数据'}",
            f"综合风险  {risk_level}",
            f"风格判断  {style_line or '暂无可靠数据'}",
        ]
    )
    if watch_first:
        lines.append(f"先看      {watch_first}")
    if avoid_first:
        lines.append(f"先别做    {avoid_first}")

    scores = compact_score_lines(a2)
    if scores:
        lines.append("")
        lines.append(boxed_title("市场温度"))
        for item in scores:
            label = item.split(" ", 1)[0]
            lines.append(f"{pad(label, 10)} {ascii_bar(item)}")

    conclusions = bullet_lines(a3, limit=5)
    if conclusions:
        lines.append("")
        lines.append(boxed_title("5 个核心结论"))
        lines.extend(f"{idx}. {item}" for idx, item in enumerate(conclusions, start=1))

    cards = holdings_card_lines(content)
    if cards:
        dos, donts = action_summary(cards)
        if dos:
            lines.append("")
            lines.append(boxed_title("今天先做"))
            lines.extend(f"- {item}" for item in dos)
        if donts:
            lines.append("")
            lines.append(boxed_title("今天先别做"))
            lines.extend(f"- {item}" for item in donts)
        lines.append("")
        lines.append(boxed_title("我的持仓行动卡"))
        lines.extend(render_holdings_table(cards))

    if signal_summaries:
        lines.append("")
        lines.append(boxed_title("精确信号摘要"))
        lines.extend(render_signal_cards(signal_summaries))

    watches = top_watch_lines(content)
    if watches:
        lines.append("")
        lines.append(boxed_title("3 个关键观察点"))
        lines.extend(f"{idx}. {item}" for idx, item in enumerate(watches, start=1))

    if radar:
        lines.append("")
        lines.append(boxed_title("风险雷达"))
        lines.extend(f"- {item}" for item in radar)

    if closing_focus:
        lines.append("")
        lines.append(boxed_title("收尾判断"))
        lines.extend(f"- {item}" for item in closing_focus)

    lines.extend(["", boxed_title("完整报告"), str(report)])
    return "\n".join(lines)


def build_missing_report_body(report_root: pathlib.Path) -> str:
    today = dt.datetime.now().strftime("%Y-%m-%d")
    return "\n".join(
        [
            f"美股收盘日报缺失提醒｜{today}",
            "",
            "今天的自动邮件未能发送正式日报，因为截至当前时间仍未发现新的日报 Markdown 文件。",
            "",
            f"检查目录：{report_root}",
            "",
            "你现在最需要关注：",
            "- 日报生成自动化今天可能没有成功运行",
            "- 邮件链路本身不一定有问题，当前更像是上游没有产出",
            "- 建议回到 Codex 检查当日《美股收盘日报》是否已生成",
        ]
    )


def send_via_mail_app(to_email: str, subject: str, body: str) -> None:
    script = """
on run argv
    set recipientAddress to item 1 of argv
    set subjectLine to item 2 of argv
    set bodyText to item 3 of argv

    tell application "Mail"
        set newMessage to make new outgoing message with properties {subject:subjectLine, content:bodyText & return & return, visible:false}
        tell newMessage
            make new to recipient at end of to recipients with properties {address:recipientAddress}
            send
        end tell
    end tell
end run
"""
    result = subprocess.run(
        ["osascript", "-", to_email, subject, body],
        input=script,
        text=True,
        capture_output=True,
    )
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or result.stdout.strip() or "osascript failed")


def env_flag(name: str) -> bool:
    return os.environ.get(name, "").strip().lower() in {"1", "true", "yes", "on"}


def smtp_configured() -> bool:
    required = ("SMTP_HOST", "SMTP_USER", "SMTP_PASS", "EMAIL_FROM")
    return all(os.environ.get(name, "").strip() for name in required)


def smtp_port() -> int:
    raw_port = os.environ.get("SMTP_PORT", "587").strip()
    try:
        return int(raw_port)
    except ValueError as exc:
        raise RuntimeError(f"Invalid SMTP_PORT: {raw_port}") from exc


def build_email_message(from_email: str, to_email: str, subject: str, body: str, report: Optional[pathlib.Path]) -> EmailMessage:
    message = EmailMessage()
    message["From"] = from_email
    message["To"] = to_email
    message["Subject"] = subject
    message.set_content(body)

    if report and report.exists():
        mime_type, _ = mimetypes.guess_type(report.name)
        if mime_type:
            maintype, subtype = mime_type.split("/", 1)
        else:
            maintype, subtype = "text", "markdown"
        message.add_attachment(
            report.read_bytes(),
            maintype=maintype,
            subtype=subtype,
            filename=report.name,
        )
    return message


def send_via_smtp(from_email: str, to_email: str, subject: str, body: str, report: Optional[pathlib.Path]) -> None:
    host = os.environ["SMTP_HOST"].strip()
    user = os.environ["SMTP_USER"].strip()
    password = os.environ["SMTP_PASS"].strip()
    port = smtp_port()
    use_ssl = env_flag("SMTP_USE_SSL")
    use_starttls = os.environ.get("SMTP_USE_STARTTLS", "").strip()
    if not use_starttls:
        use_starttls = "0" if use_ssl else "1"
    starttls = use_starttls.lower() in {"1", "true", "yes", "on"}

    message = build_email_message(from_email, to_email, subject, body, report)

    if use_ssl:
        with smtplib.SMTP_SSL(host, port, timeout=30) as server:
            server.login(user, password)
            server.send_message(message)
        return

    with smtplib.SMTP(host, port, timeout=30) as server:
        server.ehlo()
        if starttls:
            server.starttls()
            server.ehlo()
        server.login(user, password)
        server.send_message(message)


def main() -> int:
    parser = argparse.ArgumentParser(description="Send the latest market report summary by email.")
    parser.add_argument("--file", help="Markdown report path. Defaults to latest report.")
    parser.add_argument("--to", help="Recipient email. Defaults to EMAIL_TO in .env.")
    parser.add_argument("--subject", help="Custom email subject.")
    parser.add_argument("--body", help="Direct email body. If provided, skip report parsing.")
    parser.add_argument(
        "--transport",
        choices=("auto", "smtp", "mail"),
        help="Email transport. Defaults to EMAIL_TRANSPORT in .env, otherwise auto.",
    )
    args = parser.parse_args()

    load_env_file(ROOT / ".env")
    to_email = (args.to or os.environ.get("EMAIL_TO", "")).strip()
    if not to_email:
        message = "EMAIL_TO is not configured."
        append_log(message)
        print(message, file=sys.stderr)
        return 1

    report = pathlib.Path(args.file).expanduser().resolve() if args.file else today_report_path()
    if args.body:
        subject = args.subject or "美股收盘日报提醒"
        body = args.body
    else:
        if not report or not report.exists():
            message = "No report file found for email sending."
            append_log(message)
            print(message, file=sys.stderr)
            return 1
        subject = args.subject or f"美股收盘日报｜{report.stem.removeprefix('美股收盘日报-')}"
        body = build_email_body(report)

    transport = (args.transport or os.environ.get("EMAIL_TRANSPORT", "auto")).strip().lower() or "auto"
    from_email = os.environ.get("EMAIL_FROM", "").strip()

    try:
        if transport == "smtp":
            if not smtp_configured():
                raise RuntimeError("SMTP transport requested but SMTP_HOST/SMTP_USER/SMTP_PASS/EMAIL_FROM are not fully configured.")
            send_via_smtp(from_email, to_email, subject, body, report)
            used_transport = "smtp"
        elif transport == "mail":
            send_via_mail_app(to_email, subject, body)
            used_transport = "mail"
        else:
            if smtp_configured():
                send_via_smtp(from_email, to_email, subject, body, report)
                used_transport = "smtp"
            else:
                send_via_mail_app(to_email, subject, body)
                used_transport = "mail"
    except Exception as exc:
        message = f"Email send failed via {transport}: {exc}"
        append_log(message)
        print(message, file=sys.stderr)
        return 1

    detail = report.name if report and report.exists() else "custom body"
    append_log(f"Email sent successfully via {used_transport} to {to_email} with attachment {detail}.")
    print("Email sent.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
