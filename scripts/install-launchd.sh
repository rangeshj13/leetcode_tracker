#!/bin/sh
# Schedule the tracker on macOS with launchd (no Full Disk Access needed, unlike crontab).
# Times are the Mac's local time. Usage:  scripts/install-launchd.sh        install / update
#                                         scripts/install-launchd.sh remove remove all jobs
set -eu

PROJECT=$(cd "$(dirname "$0")/.." && pwd)
PYTHON="$PROJECT/.venv/bin/python"
AGENTS="$HOME/Library/LaunchAgents"
DOMAIN="gui/$(id -u)"
JOBS="sync plans remind"

unload() { launchctl bootout "$DOMAIN/com.leetcode-tracker.$1" 2>/dev/null || true; }

if [ "${1:-}" = "remove" ]; then
    for job in $JOBS; do unload "$job"; rm -f "$AGENTS/com.leetcode-tracker.$job.plist"; done
    echo "Removed LeetCode tracker jobs."
    exit 0
fi

[ -x "$PYTHON" ] || { echo "Missing $PYTHON; create the virtualenv first." >&2; exit 1; }
mkdir -p "$AGENTS" "$PROJECT/logs"

at() { printf '<dict><key>Hour</key><integer>%s</integer><key>Minute</key><integer>0</integer></dict>' "$1"; }

write() {  # job, tracker command, schedule XML
    plist="$AGENTS/com.leetcode-tracker.$1.plist"
    cat > "$plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>com.leetcode-tracker.$1</string>
  <key>ProgramArguments</key><array>
    <string>$PYTHON</string><string>-m</string><string>tracker</string><string>$2</string>
  </array>
  <key>WorkingDirectory</key><string>$PROJECT</string>
  <key>StandardOutPath</key><string>$PROJECT/logs/$1.log</string>
  <key>StandardErrorPath</key><string>$PROJECT/logs/$1.log</string>
  $3
</dict></plist>
EOF
    plutil -lint -s "$plist"
    unload "$1"
    launchctl bootstrap "$DOMAIN" "$plist"
}

write sync   sync       '<key>StartInterval</key><integer>10800</integer>'
write plans  send-plans "<key>StartCalendarInterval</key><array>$(at 8)$(at 12)</array>"
write remind remind     "<key>StartCalendarInterval</key><array>$(at 20)$(at 23)</array>"
echo "Installed: sync every 3h, plans at 08:00 (retry 12:00), reminders at 20:00 (retry 23:00), local time."
echo "Logs: $PROJECT/logs/"
