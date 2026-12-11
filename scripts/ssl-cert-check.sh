#!/usr/bin/env bash
# ssl-cert-check.sh — check TLS certificate expiry for one or more hosts.
#
# Usage:
#   ./scripts/ssl-cert-check.sh example.com api.example.com
#   ./scripts/ssl-cert-check.sh -p 8443 -w 30 host1 host2   # warn <30 days
#
# Exit code: 0 if all certs valid beyond warning window, 1 otherwise.
set -euo pipefail

PORT=443
WARN_DAYS=14
HOSTS=()

while getopts "p:w:h" opt; do
  case "$opt" in
    p) PORT="$OPTARG" ;;
    w) WARN_DAYS="$OPTARG" ;;
    h) sed -n '2,9p' "$0"; exit 0 ;;
    *) exit 1 ;;
  esac
done
shift $((OPTIND - 1))
HOSTS=("$@")
[ "${#HOSTS[@]}" -eq 0 ] && {
  echo "Usage: $0 [-p port] [-w warn_days] host..." >&2
  exit 1
}

if [ -t 1 ]; then
  C_RED=$'\033[31m'; C_GRN=$'\033[32m'
  C_YLW=$'\033[33m'; C_RST=$'\033[0m'
else
  C_RED=""; C_GRN=""; C_YLW=""; C_RST=""
fi

OVERALL=0
for host in "${HOSTS[@]}"; do
  cert="$(echo | openssl s_client -servername "$host" \
    -connect "${host}:${PORT}" 2>/dev/null \
    | openssl x509 2>/dev/null)" || true
  if [ -z "$cert" ]; then
    printf '%sFAIL%s %s:%s — no TLS cert / conn failed\n' \
      "$C_RED" "$C_RST" "$host" "$PORT"
    OVERALL=1
    continue
  fi

  subject="$(echo "$cert" | openssl x509 -noout -subject | sed 's/subject=//')"
  enddate="$(echo "$cert" | openssl x509 -noout -enddate | cut -d= -f2)"
  issuer="$(echo "$cert" | openssl x509 -noout -issuer | sed 's/issuer=//')"

  # -checkend: exit 0 if cert remains valid for at least N seconds
  if echo "$cert" | openssl x509 \
      -checkend "$((WARN_DAYS * 86400))" -noout 2>/dev/null; then
    printf '%sOK  %s%s %s:%s\n       expires: %s\n       issuer : %s\n' \
      "$C_GRN" "$C_RST" "$host" "$PORT" "$enddate" "$issuer"
  else
    end_epoch=$(date -jf "%b %d %T %Y %Z" "$enddate" +%s \
      2>/dev/null || date -d "$enddate" +%s 2>/dev/null || echo 0)
    days_left=$(( (end_epoch - $(date +%s)) / 86400 ))
    printf '%sWARN%s %s:%s — expires in ~%sd (< %dd)\n       expires: %s\n' \
      "$C_YLW" "$C_RST" "$host" "$PORT" "$days_left" "$WARN_DAYS" "$enddate"
    OVERALL=1
  fi
done
exit "$OVERALL"
