#!/bin/zsh
set -euo pipefail

SRC_ROOT="/Users/renxiangjun/Documents/Codex/2026-05-25/8-00-cnbc-reuters-bloomberg-marketwatch"
DST_ROOT="$HOME/.codex-mailer"
PLIST_PATH="$HOME/Library/LaunchAgents/com.codex.us-market-report-feishu.plist"

mkdir -p "$DST_ROOT"
cp "$SRC_ROOT/send_email.py" "$DST_ROOT/send_email.py"
cp "$SRC_ROOT/push_latest_report.py" "$DST_ROOT/push_latest_report.py"
cp "$SRC_ROOT/.env" "$DST_ROOT/.env"

cat > "$PLIST_PATH" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key>
  <string>com.codex.us-market-report-feishu</string>
  <key>ProgramArguments</key>
  <array>
    <string>/usr/bin/python3</string>
    <string>$DST_ROOT/push_latest_report.py</string>
  </array>
  <key>WorkingDirectory</key>
  <string>$DST_ROOT</string>
  <key>EnvironmentVariables</key>
  <dict>
    <key>CODEX_REPORT_ROOT</key>
    <string>$SRC_ROOT</string>
  </dict>
  <key>StartInterval</key>
  <integer>1800</integer>
  <key>StandardOutPath</key>
  <string>$DST_ROOT/launchd_stdout.log</string>
  <key>StandardErrorPath</key>
  <string>$DST_ROOT/launchd_stderr.log</string>
  <key>RunAtLoad</key>
  <true/>
</dict>
</plist>
PLIST

launchctl unload "$PLIST_PATH" 2>/dev/null || true
launchctl load "$PLIST_PATH"

echo "已同步到：$DST_ROOT"
ls -l "$DST_ROOT/send_email.py" "$DST_ROOT/push_latest_report.py" "$DST_ROOT/.env"
echo "已重载：$PLIST_PATH"
launchctl list | grep com.codex.us-market-report-feishu || true
