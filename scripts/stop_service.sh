#!/usr/bin/env bash
set -euo pipefail

project_root="$(cd "$(dirname "$0")/.." && pwd)"
cd "$project_root"

if [ -f run/api.pid ]; then
  PID=$(cat run/api.pid)
  if kill -0 "$PID" 2>/dev/null; then
    echo "Stopping PID $PID"
    kill "$PID" || true
  fi
  rm -f run/api.pid
else
  echo "No PID file found."
fi
