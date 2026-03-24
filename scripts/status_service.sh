#!/usr/bin/env bash
set -euo pipefail

project_root="$(cd "$(dirname "$0")/.." && pwd)"
cd "$project_root"

if [ -f run/api.pid ]; then
  PID=$(cat run/api.pid)
  if kill -0 "$PID" 2>/dev/null; then
    echo "API running (PID $PID). Log tail:"
    tail -n 30 logs/api.log || true
    exit 0
  fi
fi

echo "API not running."
exit 1
