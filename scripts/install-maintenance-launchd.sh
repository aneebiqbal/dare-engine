#!/usr/bin/env bash
# Install the daily device-maintenance LaunchAgent (macOS).
#
#   make maintenance-install
#
# The agent runs scripts/runtime_maintenance.py --apply once a day. It removes
# only regenerable or abandoned files; see the script's docstring for the exact
# list. Re-running this script replaces the agent cleanly.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
if [[ "$(uname -s)" != "Darwin" ]]; then
  echo "LaunchAgents are macOS-only." >&2
  exit 1
fi

PLIST="$HOME/Library/LaunchAgents/com.clipdesk.maintenance.plist"
mkdir -p "$HOME/Library/LaunchAgents" "$HOME/Library/Logs/Clipdesk"
sed -e "s|REPLACE_ROOT|$ROOT|g" -e "s|REPLACE_HOME|$HOME|g" \
  "$ROOT/local/com.clipdesk.maintenance.plist.example" > "$PLIST"
launchctl bootout "gui/$(id -u)/com.clipdesk.maintenance" 2>/dev/null || true
launchctl bootstrap "gui/$(id -u)" "$PLIST"
echo "installed $PLIST"
