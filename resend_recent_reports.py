#!/usr/bin/env python3
import pathlib
import subprocess
import sys


ROOT = pathlib.Path(__file__).resolve().parent
REPORT_PREFIX = "美股收盘日报-"


def list_recent_reports(limit: int = 2) -> list[pathlib.Path]:
    reports = []
    for report in ROOT.glob(f"{REPORT_PREFIX}*.md"):
        reports.append((report.stat().st_mtime, report))
    reports.sort(reverse=True)
    return [report for _, report in reports[:limit]]


def main() -> int:
    reports = sorted(list_recent_reports(2))
    if not reports:
        print("No reports found.", file=sys.stderr)
        return 1

    for report in reports:
        subject = f"补发｜{report.stem.replace(REPORT_PREFIX, '美股收盘日报｜')}"
        result = subprocess.run(
            [
                sys.executable,
                str(ROOT / "send_email.py"),
                "--file",
                str(report),
                "--subject",
                subject,
            ],
            cwd=ROOT,
            text=True,
        )
        if result.returncode != 0:
            return result.returncode

    print("Recent reports resent.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
