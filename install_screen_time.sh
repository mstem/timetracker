#!/bin/bash
# Installs the launchd agent that runs screen_time.py at :05 and :35.
# Needs a "screen_time" section in config.json. Safe to run again.
set -euo pipefail
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
NAME="com.terminaltracker.screen-time"
DST="$HOME/Library/LaunchAgents/$NAME.plist"

cat > "$DIR/$NAME.plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>$NAME</string>
    <key>ProgramArguments</key>
    <array>
        <string>/usr/bin/python3</string>
        <string>$DIR/screen_time.py</string>
    </array>
    <key>StartCalendarInterval</key>
    <array>
        <dict><key>Minute</key><integer>5</integer></dict>
        <dict><key>Minute</key><integer>35</integer></dict>
    </array>
    <key>RunAtLoad</key>
    <false/>
    <key>StandardErrorPath</key>
    <string>$DIR/screen_time.log</string>
</dict>
</plist>
EOF
cp "$DIR/$NAME.plist" "$DST"
touch "$DIR/screen_time.log"
chmod 600 "$DIR/screen_time.log"
launchctl unload "$DST" 2>/dev/null || true
launchctl load "$DST"
echo "==> $NAME runs at :05 and :35. Log: $DIR/screen_time.log"
