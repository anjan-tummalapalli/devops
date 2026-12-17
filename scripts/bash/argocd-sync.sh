#!/usr/bin/env bash
# argocd-sync.sh — trigger an Argo CD application sync and wait for health.
#
# Usage:
#   ./scripts/argocd-sync.sh my-app                      # sync + wait
#   ./scripts/argocd-sync.sh my-app --namespace argocd   # explicit namespace
#   ./scripts/argocd-sync.sh my-app --no-wait            # fire and forget
#   ./scripts/argocd-sync.sh my-app --prune --self-heal  # sync options
#
# Requires: argocd CLI logged in (argocd login / SSO).
# Exit code: 0 synced+healthy, 1 sync/health failure, 2 usage/tooling.
set -euo pipefail

APP=""; NAMESPACE="argocd"; WAIT=true; SYNC_OPTS=()

usage() { sed -n '2,13p' "$0"; exit "${1:-0}"; }

[ $# -ge 1 ] || usage 1
APP="$1"; shift
while [ $# -gt 0 ]; do
  case "$1" in
    -n|--namespace) NAMESPACE="$2"; shift 2 ;;
    --no-wait)      WAIT=false; shift ;;
    --prune)        SYNC_OPTS+=(--prune); shift ;;
    --self-heal)    SYNC_OPTS+=(--self-heal); shift ;;
    *) usage 1 ;;
  esac
done

command -v argocd >/dev/null || { echo "argocd CLI not found" >&2; exit 2; }

echo "syncing argocd app '$APP' in namespace '$NAMESPACE'"
argocd app sync "$APP" -n "$NAMESPACE" "${SYNC_OPTS[@]}"

$WAIT || exit 0

echo "waiting for '$APP' to become Healthy..."
deadline=$(( $(date +%s) + 300 ))
while [ "$(date +%s)" -lt "$deadline" ]; do
  health=$(argocd app get "$APP" -n "$NAMESPACE" \
    -o jsonpath='{.status.health.status}' 2>/dev/null || echo "Unknown")
  sync=$(argocd app get "$APP" -n "$NAMESPACE" \
    -o jsonpath='{.status.sync.status}' 2>/dev/null || echo "Unknown")
  echo "  sync=$sync health=$health"
  if [ "$sync" = "Synced" ] && [ "$health" = "Healthy" ]; then
    echo "app healthy"; exit 0
  fi
  if [ "$health" = "Degraded" ]; then
    echo "app degraded — check logs" >&2; exit 1
  fi
  sleep 5
done
echo "TIMEOUT waiting for app health" >&2
exit 1
