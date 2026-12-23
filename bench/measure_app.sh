#!/usr/bin/env bash
# Time until the app's window appears and its memory after 10 s idle.
# Usage: bench/measure_app.sh /usr/bin/odoo-dev-specs   (run in a desktop session)
set -euo pipefail
app=${1:?path to the app binary}
start=$(date +%s.%N)
"$app" >/dev/null 2>&1 &
pid=$!
until wmctrl -lp | awk '{print $3}' | grep -qx "$pid"; do sleep 0.05; done
echo "window_seconds=$(echo "$(date +%s.%N) - $start" | bc)"
sleep 10
pids=$(pstree -p "$pid" | grep -oE '\([0-9]+\)' | tr -d '()' | paste -sd,)
echo "own_process_mb=$(ps -o rss= -p "$pid" | awk '{print int($1/1024)}')"
echo "with_webview_mb=$(ps -o rss= -p "$pids" | awk '{s+=$1} END {print int(s/1024)}')"
kill "$pid"
