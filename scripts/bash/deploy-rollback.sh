#!/usr/bin/env bash
# deploy-rollback.sh — Kubernetes deployment rollback helper.
#
# Usage:
#   ./scripts/deploy-rollback.sh status my-app -n prod
#   ./scripts/deploy-rollback.sh undo   my-app -n prod [--to-revision N]
#   ./scripts/deploy-rollback.sh restart my-app -n prod
#   ./scripts/deploy-rollback.sh history my-app -n prod
set -euo pipefail

ACTION=""
TARGET=""
NS="default"
REVISION=""

while [ $# -gt 0 ]; do
  case "$1" in
    status|undo|restart|history) ACTION="$1"; shift ;;
    -n|--namespace) NS="$2"; shift 2 ;;
    --to-revision)  REVISION="$2"; shift 2 ;;
    -h|--help)      sed -n '2,11p' "$0"; exit 0 ;;
    -*)             echo "Unknown option: $1" >&2; exit 1 ;;
    *)              TARGET="$1"; shift ;;
  esac
done

[ -n "$ACTION" ] && [ -n "$TARGET" ] || {
  echo "Usage: $0 <status|undo|restart|history> <deploy>" \
    "-n <ns> [--to-revision N]" >&2
  exit 1
}
command -v kubectl >/dev/null || { echo "kubectl not found" >&2; exit 1; }

case "$ACTION" in
  status)
    kubectl rollout status "deployment/$TARGET" -n "$NS" --timeout=120s
    ;;
  undo)
    if [ -n "$REVISION" ]; then
      kubectl rollout undo "deployment/$TARGET" -n "$NS" \
        --to-revision="$REVISION"
    else
      kubectl rollout undo "deployment/$TARGET" -n "$NS"
    fi
    kubectl rollout status "deployment/$TARGET" -n "$NS" --timeout=120s
    ;;
  restart)
    kubectl rollout restart "deployment/$TARGET" -n "$NS"
    kubectl rollout status "deployment/$TARGET" -n "$NS" --timeout=120s
    ;;
  history)
    kubectl rollout history "deployment/$TARGET" -n "$NS"
    ;;
esac
