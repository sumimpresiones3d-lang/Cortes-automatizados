#!/usr/bin/env bash
set -euo pipefail

# Start FastAPI with uvicorn in background using nohup (user-level)
# Logs go to logs/api.log

project_root="$(cd "$(dirname "$0")/.." && pwd)"
cd "$project_root"
mkdir -p logs run

source .venv/bin/activate

PORT=${PORT:-${1:-8001}}
CMD="uvicorn app.src.api:api --host 0.0.0.0 --port ${PORT}"

# If already running, stop it
if [ -f run/api.pid ] && kill -0 "$(cat run/api.pid)" 2>/dev/null; then
  echo "Process already running (PID $(cat run/api.pid)). Stopping..."
  kill "$(cat run/api.pid)" || true
  sleep 1
fi

echo "Iniciando API en puerto ${PORT}..." | tee -a logs/api.log
nohup bash -c "$CMD" >> logs/api.log 2>&1 &
PID=$!
echo $PID > run/api.pid

echo "API started (PID $PID) on port ${PORT}. Logs: logs/api.log"
