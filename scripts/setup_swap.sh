#!/usr/bin/env bash
# Idempotent swap setup helper. Usage: sudo bash scripts/setup_swap.sh 2G
set -euo pipefail

SIZE=${1:-2G}
SWAPFILE=${SWAPFILE:-/swapfile}

if [ "${EUID}" -ne 0 ]; then
  echo "Please run as root: sudo bash $0 <SIZE>" >&2
  exit 1
fi

if swapon --show | grep -q "^"; then
  echo "Swap already active:"; swapon --show
  exit 0
fi

if [ -f "$SWAPFILE" ]; then
  echo "Swapfile exists at $SWAPFILE. Activating..."
else
  echo "Creating $SIZE swapfile at $SWAPFILE..."
  fallocate -l "$SIZE" "$SWAPFILE" || dd if=/dev/zero of="$SWAPFILE" bs=1M count=$(echo $SIZE | sed 's/G/*1024/;s/M//;s/K//;s/ //g' | bc)
  chmod 600 "$SWAPFILE"
  mkswap "$SWAPFILE"
fi

swapon "$SWAPFILE"

if ! grep -q "^$SWAPFILE" /etc/fstab; then
  echo "Persisting swapfile in /etc/fstab"
  echo "$SWAPFILE none swap sw 0 0" >> /etc/fstab
fi

sysctl -w vm.swappiness=60 >/dev/null
if ! grep -q '^vm.swappiness' /etc/sysctl.conf; then
  echo 'vm.swappiness=60' >> /etc/sysctl.conf
fi

echo "Swap configured. Current status:"
swapon --show
free -h
