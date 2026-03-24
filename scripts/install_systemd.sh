#!/usr/bin/env bash
set -euo pipefail

# Install a systemd service for uvicorn API
# Usage: sudo bash scripts/install_systemd.sh [USER] [PORT]

USER=${1:-$SUDO_USER}
PORT=${2:-8000}
MEMORY_MAX=${MEMORY_MAX:-512M}
MEMORY_SWAP_MAX=${MEMORY_SWAP_MAX:-1G}
PROJECT_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
VENV_BIN="$PROJECT_ROOT/.venv/bin"
SERVICE_NAME="cortes_automatizados"

if [ -z "$USER" ]; then
  echo "USER not detected. Usage: sudo bash scripts/install_systemd.sh <user> [port]"
  exit 1
fi

sudo mkdir -p "$PROJECT_ROOT/logs"

cat <<EOF | sudo tee /etc/systemd/system/${SERVICE_NAME}.service
[Unit]
Description=CORTES_AUTOMATIZADOS FastAPI service
After=network.target

[Service]
Type=simple
User=${USER}
WorkingDirectory=${PROJECT_ROOT}
Environment=TZ=America/Lima
EnvironmentFile=-${PROJECT_ROOT}/.env
ExecStart=${VENV_BIN}/uvicorn app.src.api:api --host 0.0.0.0 --port ${PORT}
Restart=always
RestartSec=5
StandardOutput=append:${PROJECT_ROOT}/logs/api.log
StandardError=append:${PROJECT_ROOT}/logs/api.log
MemoryAccounting=true
MemoryMax=${MEMORY_MAX}
MemoryHigh=${MEMORY_MAX}
MemorySwapMax=${MEMORY_SWAP_MAX}
NoNewPrivileges=true
ProtectSystem=full
PrivateTmp=true

[Install]
WantedBy=multi-user.target
EOF

sudo systemctl daemon-reload
sudo systemctl enable ${SERVICE_NAME}
sudo systemctl start ${SERVICE_NAME}

echo "Service installed and started: ${SERVICE_NAME} (port ${PORT})"
echo "Logs: ${PROJECT_ROOT}/logs/api.log"
