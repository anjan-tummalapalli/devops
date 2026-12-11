#!/usr/bin/env bash
# disk-cleanup.sh — reclaim disk space on EC2 instances / CI runners.
# Safe targets: stopped containers, dangling images, build cache, journal
# logs, package manager caches. Use --all for aggressive docker prune.
#
# Usage:
#   ./scripts/disk-cleanup.sh [--dry-run] [--all]
set -euo pipefail

DRY_RUN=false
AGGRESSIVE=false
for arg in "$@"; do
  case "$arg" in
    --dry-run) DRY_RUN=true ;;
    --all|-a)  AGGRESSIVE=true ;;
    -h|--help) sed -n '2,9p' "$0"; exit 0 ;;
    *) echo "Unknown option: $arg" >&2; exit 1 ;;
  esac
done

run() {
  echo "+ $*"
  $DRY_RUN || "$@"
}

echo "== Before =="
df -h / | tail -1

# Docker (if present)
if command -v docker >/dev/null 2>&1; then
  echo "== Docker =="
  run docker container prune -f
  if $AGGRESSIVE; then
    run docker system prune -af --volumes
  else
    run docker image prune -f
    run docker builder prune -f
  fi
fi

# Systemd journal logs (keep last 7 days)
if command -v journalctl >/dev/null 2>&1; then
  echo "== Journal =="
  run journalctl --vacuum-time=7d
fi

# Package caches
if command -v apt-get >/dev/null 2>&1; then
  echo "== apt =="
  run apt-get clean
  run apt-get autoremove -y
elif command -v yum >/dev/null 2>&1 || command -v dnf >/dev/null 2>&1; then
  PM=$(command -v dnf || command -v yum)
  echo "== $PM =="
  run "$PM" clean all
fi

# User caches (node/python)
if [ -d "$HOME/.npm" ]; then run npm cache clean --force 2>/dev/null || true; fi
if [ -d "$HOME/.cache/pip" ]; then rm -rf "$HOME/.cache/pip"; fi

echo "== After =="
df -h / | tail -1
