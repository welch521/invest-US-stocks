#!/usr/bin/env python3
import datetime as dt
import argparse
import json
import os
import pathlib
import subprocess
import sys
from typing import Optional


ROOT = pathlib.Path(__file__).resolve().parent
REPORT_ROOT = pathlib.Path(os.environ.get("CODEX_REPORT_ROOT", str(ROOT))).expanduser()
DB_SCRIPT_PATH = REPORT_ROOT / "ingest_reports_to_sqlite.py"
REVIEW_SCRIPT_PATH = REPORT_ROOT / "review_signals.py"
DB_PATH = REPORT_ROOT / "investment_agent.db"
STATE_FILE = ROOT / ".feishu_push_state.json"
LOG_FILE = ROOT / "feishu_push_scheduler.log"
REPORT_PREFIX = "美股收盘日报-"


def log(message: str) -> None:
    timestamp = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with LOG_FILE.open("a", encoding="utf-8") as fh:
        fh.write(f"[{timestamp}] {message}\n")


def load_state() -> dict:
    if not STATE_FILE.exists():
        return {}
    try:
        return json.loads(STATE_FILE.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}


def save_state(state: dict) -> None:
    STATE_FILE.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")


def parse_report_date(report: pathlib.Path) -> Optional[dt.date]:
    stem = report.stem
    if not stem.startswith(REPORT_PREFIX):
        return None
    raw_date = stem.removeprefix(REPORT_PREFIX)
    try:
        return dt.datetime.strptime(raw_date, "%Y-%m-%d").date()
    except ValueError:
        return None


def find_latest_report() -> Optional[pathlib.Path]:
    candidates = []
    for report in REPORT_ROOT.glob(f"{REPORT_PREFIX}*.md"):
        report_date = parse_report_date(report)
        if report_date is None:
            continue
        candidates.append((report_date, report.stat().st_mtime, report))

    if not candidates:
        return None

    candidates.sort(key=lambda item: (item[0], item[1]), reverse=True)
    return candidates[0][2]


def already_sent_report(report: pathlib.Path, state: dict) -> bool:
    return state.get("last_sent_report") == report.name


def already_sent_missing_alert(state: dict) -> bool:
    today = dt.datetime.now().strftime("%Y-%m-%d")
    return state.get("last_missing_alert_date") == today


def send_report(report: pathlib.Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            sys.executable,
            str(ROOT / "send_email.py"),
            "--file",
            str(report),
            "--subject",
            f"美股收盘日报｜{report.stem.removeprefix(REPORT_PREFIX)}",
        ],
        cwd=ROOT,
        text=True,
        capture_output=True,
    )


def send_missing_report_alert() -> subprocess.CompletedProcess[str]:
    body = "\n".join(
        [
            f"美股收盘日报缺失提醒｜{dt.datetime.now().strftime('%Y-%m-%d')}",
            "",
            "今早自动发送未找到新的日报文件，因此无法发送正式收盘日报。",
            f"报告目录：{REPORT_ROOT}",
            "",
            "建议检查：",
            "1. Codex 的日报生成自动化今天是否成功运行",
            "2. 当前目录下是否已经生成新的 美股收盘日报-YYYY-MM-DD.md 文件",
            "3. 若文件稍后生成，自动任务将在下一个时间点再次尝试发送",
        ]
    )
    return subprocess.run(
        [
            sys.executable,
            str(ROOT / "send_email.py"),
            "--subject",
            f"缺报提醒｜美股收盘日报｜{dt.datetime.now().strftime('%Y-%m-%d')}",
            "--body",
            body,
        ],
        cwd=ROOT,
        text=True,
        capture_output=True,
    )


def sync_report_database(limit: Optional[int] = None) -> subprocess.CompletedProcess[str]:
    if not DB_SCRIPT_PATH.exists():
        return subprocess.CompletedProcess(
            args=[str(DB_SCRIPT_PATH)],
            returncode=1,
            stdout="",
            stderr=f"Ingest script not found: {DB_SCRIPT_PATH}",
        )

    cmd = [
        sys.executable,
        str(DB_SCRIPT_PATH),
        "--db",
        str(DB_PATH),
    ]
    if limit:
        cmd.extend(["--limit", str(limit)])
    return subprocess.run(
        cmd,
        cwd=REPORT_ROOT,
        text=True,
        capture_output=True,
    )


def sync_signal_reviews(latest_only: bool = False) -> subprocess.CompletedProcess[str]:
    if not REVIEW_SCRIPT_PATH.exists():
        return subprocess.CompletedProcess(
            args=[str(REVIEW_SCRIPT_PATH)],
            returncode=1,
            stdout="",
            stderr=f"Review script not found: {REVIEW_SCRIPT_PATH}",
        )

    cmd = [
        sys.executable,
        str(REVIEW_SCRIPT_PATH),
        "--db",
        str(DB_PATH),
    ]
    if latest_only:
        cmd.append("--latest-only")
    return subprocess.run(
        cmd,
        cwd=REPORT_ROOT,
        text=True,
        capture_output=True,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Push latest report email, with dedupe and missing-report alert.")
    parser.add_argument("--force", action="store_true", help="Force resend latest report even if already sent.")
    args = parser.parse_args()

    state = load_state()
    report = find_latest_report()
    if report is None:
        if already_sent_missing_alert(state):
            log("No report found yet. Missing-report alert already sent today.")
            return 0
        result = send_missing_report_alert()
        stdout = result.stdout.strip()
        stderr = result.stderr.strip()
        if result.returncode == 0:
            state["last_missing_alert_date"] = dt.datetime.now().strftime("%Y-%m-%d")
            save_state(state)
            sync_report_database()
            log(f"No report found yet. Missing-report alert sent. {stdout or 'No stdout.'}")
            return 0
        log(
            "No report found yet. Missing-report alert failed. "
            f"returncode={result.returncode} "
            f"stdout={stdout or '<empty>'} "
            f"stderr={stderr or '<empty>'}"
        )
        return result.returncode

    if already_sent_report(report, state) and not args.force:
        log(f"Latest report already sent: {report.name}")
        return 0

    result = send_report(report)
    stdout = result.stdout.strip()
    stderr = result.stderr.strip()

    if result.returncode == 0:
        state.pop("last_missing_alert_date", None)
        save_state(
            {
                **state,
                "last_sent_date": dt.datetime.now().strftime("%Y-%m-%d"),
                "last_sent_report": report.name,
                "last_sent_at": dt.datetime.now().isoformat(timespec="seconds"),
            }
        )
        ingest_result = sync_report_database(limit=1)
        if ingest_result.returncode != 0:
            log(
                f"Push succeeded for {report.name}, but DB sync failed. "
                f"stdout={ingest_result.stdout.strip() or '<empty>'} "
                f"stderr={ingest_result.stderr.strip() or '<empty>'}"
            )
            return 0
        review_result = sync_signal_reviews(latest_only=True)
        if review_result.returncode != 0:
            log(
                f"Push succeeded for {report.name}, DB sync ok, but signal review sync failed. "
                f"stdout={review_result.stdout.strip() or '<empty>'} "
                f"stderr={review_result.stderr.strip() or '<empty>'}"
            )
            return 0
        log(f"Push succeeded for {report.name}. {stdout or 'No stdout.'}")
        return 0

    log(
        f"Push failed for {report.name}. "
        f"returncode={result.returncode} "
        f"stdout={stdout or '<empty>'} "
        f"stderr={stderr or '<empty>'}"
    )
    return result.returncode


if __name__ == "__main__":
    raise SystemExit(main())
