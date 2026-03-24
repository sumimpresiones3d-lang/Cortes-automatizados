#!/usr/bin/env bash
set -euo pipefail

# Instala herramientas necesarias para HTML→PDF en Linux (Debian/Ubuntu)
# - wkhtmltopdf (backend para pdfkit)
# - python paquete pdfkit en el venv si existe

project_root="$(cd "$(dirname "$0")/.." && pwd)"
cd "$project_root"

if command -v apt-get >/dev/null 2>&1; then
  echo "==> Installing wkhtmltopdf via apt"
  sudo apt-get update -y
  sudo apt-get install -y wkhtmltopdf
else
  echo "WARN: apt-get not found. Please install wkhtmltopdf manually for your distro."
  echo "      See: https://wkhtmltopdf.org/downloads.html"
fi

if [ -d .venv ]; then
  echo "==> Installing pdfkit into existing venv"
  source .venv/bin/activate
  python -m pip install --upgrade pip
  pip install pdfkit
else
  echo "NOTE: No .venv found. Install pdfkit later with:"
  echo "      python -m venv .venv && source .venv/bin/activate && pip install pdfkit"
fi

# Quick verification
if command -v wkhtmltopdf >/dev/null 2>&1; then
  echo " wkhtmltopdf installed: $(command -v wkhtmltopdf)"
  wkhtmltopdf --version || true
else
  echo " wkhtmltopdf not found in PATH"
fi
