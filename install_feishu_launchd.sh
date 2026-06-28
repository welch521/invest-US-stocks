#!/bin/zsh
set -euo pipefail

ROOT="/Users/renxiangjun/Documents/Codex/2026-05-25/8-00-cnbc-reuters-bloomberg-marketwatch"
PLIST_SRC="$ROOT/com.codex.us-market-report-feishu.plist"
PLIST_DST="$HOME/Library/LaunchAgents/com.codex.us-market-report-feishu.plist"

mkdir -p "$HOME/Library/LaunchAgents"
cp "$PLIST_SRC" "$PLIST_DST"
launchctl unload "$PLIST_DST" 2>/dev/null || true
launchctl load "$PLIST_DST"

echo "已安装并加载：$PLIST_DST"
echo "当前状态："
launchctl list | grep com.codex.us-market-report-feishu || true
