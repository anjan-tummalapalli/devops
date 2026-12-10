#!/usr/bin/env bash
# health-check.sh — probe app health endpoints with retries and colored output.
#
# Usage:
#   ./scripts/health-check.sh                     # defaults: localhost:8080
#   ./scripts/health-check.sh -h app.example.com -p 443 -t 10 -r 3
#
# Exit code: 0 if all endpoints healthy, 1 otherwise.
set -euo pipefail

# ---------- config / args ----------
HOST="localhost"
PORT="8080"
SCHEME="http"
TIMEOUT=5
RETRIES=3
PATHS=("/healthz" "/readyz")
VERBOSE=false

usage() {
  sed -n '2,10p' "$0"
  exit "${1:-0}"
}

while getopts "h:p:s:t:r:vk" opt; do
  case "$opt" in
    h) HOST="$OPTARG" ;;
    p) PORT="$OPTARG" ;;
    s) SCHEME="$OPTARG" ;;
    t) TIMEOUT="$OPTARG" ;;
    r) RETRIES="$OPTARG" ;;
    v) VERBOSE=true ;;
    k) PATHS=("/healthz") ;;   # k8s-style: only liveness
    *) usage 1 ;;
  esac
done
shift $((OPTIND - 1))
[ $# -gt 0 ] && PATHS=("$@")

# ---------- helpers ----------
if [ -t 1 ]; then
  C_RED=$'\033[31m'; C_GRN=$'\033[32m'; C_YLW=$'\033[33m'; C_RST=$'\033[0m'
else
  C_RED=""; C_GRN=""; C_YLW=""; C_RST=""
fi

log()  { printf '%s[health]%s %s\n' "$C_YLW" "$C_RST" "$*"; }
pass() { printf '%s  PASS%s %s\n' "$C_GRN" "$C_RST" "$*"; }
fail() { printf '%s  FAIL%s %s\n' "$C_RED" "$C_RST" "$*"; }

# curl wrapper: returns 0 on 2xx/3xx
probe() {
  local url="$1" attempt body code
  for ((attempt = 1; attempt <= RETRIES; attempt++)); do
    body=$(curl -fsS -o /dev/null -w '%{http_code}' \
      --connect-timeout "$TIMEOUT" --max-time "$((TIMEOUT * 2))" \
      "$url" 2>/dev/null) || body="000"
    code="${body:-000}"
    [ "${code#2}" != "$code" ] || [ "${code#3}" != "$code" ] && return 0
    $VERBOSE && log "attempt $attempt/$RETRIES -> HTTP $code"
    sleep 1
  done
  return 1
}

# ---------- run ----------
overall=0
for path in "${PATHS[@]}"; do
  url="${SCHEME}://${HOST}:${PORT}${path}"
  log "GET $url (timeout=${TIMEOUT}s retries=${RETRIES})"
  if probe "$url"; then
    pass "$path"
  else
    fail "$path"
    overall=1
  fi
done

[ "$overall" -eq 0 ] && log "All checks passed" || log "One or more checks failed"
exit "$overall"
