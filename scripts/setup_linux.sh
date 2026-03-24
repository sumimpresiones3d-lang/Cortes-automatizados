#!/usr/bin/env bash
set -euo pipefail

# Linux setup script for CORTES_AUTOMATIZADOS
# - Installs system deps (Chrome, wkhtmltopdf), Python venv, pip deps
# - Creates .env sample and directories

project_root="$(cd "$(dirname "$0")/.." && pwd)"
cd "$project_root"

echo "==> Project root: $project_root"

# 1) System dependencies
if command -v apt-get >/dev/null 2>&1; then
  echo "==> Installing system packages (Debian/Ubuntu)"
  sudo apt-get update -y
  sudo apt-get install -y wget curl unzip xvfb fonts-liberation libnss3 libxss1 libasound2 libatk1.0-0 libatk-bridge2.0-0 libgtk-3-0 ca-certificates

  # Google Chrome
  if ! command -v google-chrome >/dev/null 2>&1 && ! command -v google-chrome-stable >/dev/null 2>&1; then
    echo "==> Installing Google Chrome"
    wget -qO /tmp/chrome.deb https://dl.google.com/linux/direct/google-chrome-stable_current_amd64.deb
    sudo apt-get install -y /tmp/chrome.deb || sudo apt --fix-broken install -y
  else
    echo "==> Chrome already installed"
  fi

  # wkhtmltopdf
  if ! command -v wkhtmltopdf >/dev/null 2>&1; then
    echo "==> Installing wkhtmltopdf"
    sudo apt-get install -y wkhtmltopdf || true
  fi
else
  echo "WARN: Non-Debian system. Please install Google Chrome and wkhtmltopdf manually."
fi

# 2) Python venv
if [ ! -d ".venv" ]; then
  echo "==> Creating Python virtualenv"
  python3 -m venv .venv
fi
source .venv/bin/activate

# 3) Python dependencies
python -m pip install --upgrade pip
pip install -r requirements.txt

# Extra requirements for Gmail API and pdfkit backend
pip install google-api-python-client google-auth-httplib2 google-auth-oauthlib pdfkit

# 4) Create directories
mkdir -p downloads app/src/data

# 5) Create .env sample if missing
if [ ! -f .env ]; then
  cat > .env << 'EOF'
ESUM_USER=72444207
ESUM_PASS=72444207
ESUM_BASE_URL=https://esum.red.pe/index.php
SCHEDULE_HOURS=3
TZ=America/Lima
ESUM_TALLER_TEXT=VARI OVALO
ESUM_TALLER_VALUES=3,50
SOLICITADOS_CSV_URL=https://docs.google.com/spreadsheets/d/1CyiXHJKoJKLx0l0X2mHYWSeFzff3uIXNy78KQGb5fSQ/export?format=csv&gid=1456947512
SOLICITADOS_DEBUG=1

MAX_RETRIES=3
SAVE_HTML_ON_ERROR=true
DEBUG_MODE=false

PAGE_TIMEOUT=60
DOWNLOAD_TIMEOUT=180
HEADLESS=0

PLANIFICACION_SHEET_URL=https://docs.google.com/spreadsheets/d/19nE1H1j0-tx7GEYhyM4HCnrIGtox36l5qdTIV83tI2A/export?format=csv&gid=0
SOLICITADOS_PLANIF_URL=https://docs.google.com/spreadsheets/d/1CyiXHJKoJKLx0l0X2mHYWSeFzff3uIXNy78KQGb5fSQ/export?format=csv&gid=1456947512
SMTP_USERNAME=MS_Ti7pXL@test-zkq340ewe1xgd796.mlsender.net
SMTP_PASSWORD=mssp.o1LU18h.pq3enl69xy5l2vwr.SudVTPk
SMTP_FROM_EMAIL=MS_Ti7pXL@test-zkq340ewe1xgd796.mlsender.net
SMTP_HOST=smtp.mailersend.net
SMTP_PORT=587
SMTP_USE_TLS=1
EOF
  echo "==> Wrote .env"
fi

# 6) Guidance
cat <<'MSG'

Setup complete.

Common commands:
  # Start API
  source .venv/bin/activate; uvicorn app.src.api:api --host 0.0.0.0 --port 8000

  # Run a manual run_all (all kinds)
  python -c "from app.src.selenium_runner import run_all; from zoneinfo import ZoneInfo; run_all('all', ZoneInfo('America/Lima'))"

  # Run integration test (uses ./downloads)
  python test_integration.py

MSG
