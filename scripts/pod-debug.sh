#!/usr/bin/env bash
# pod-debug.sh — collect diagnostics for a Kubernetes pod/deployment into a tarball.
#
# Usage:
#   ./scripts/pod-debug.sh my-deployment -n my-app
#   ./scripts/pod-debug.sh my-pod -n my-app --previous   # also grab previous container logs
set -euo pipefail

TARGET=""
NS="default"
PREVIOUS=false
OUT_DIR="pod-debug-$(date +%Y%m%d-%H%M%S)"

while [ $# -gt 0 ]; do
  case "$1" in
    -n|--namespace) NS="$2"; shift 2 ;;
    --previous)     PREVIOUS=true; shift ;;
    -o|--output)    OUT_DIR="$2"; shift 2 ;;
    -h|--help)      sed -n '2,9p' "$0"; exit 0 ;;
    -*)             echo "Unknown option: $1" >&2; exit 1 ;;
    *)              TARGET="$1"; shift ;;
  esac
done

[ -n "$TARGET" ] || { echo "Usage: $0 <pod-or-deployment> -n <namespace> [--previous]" >&2; exit 1; }
command -v kubectl >/dev/null || { echo "kubectl not found" >&2; exit 1; }

mkdir -p "$OUT_DIR"
echo "Collecting diagnostics for '$TARGET' in namespace '$NS' -> $OUT_DIR/"

# Resolve pods belonging to the target (deployment -> pods, or the pod itself)
PODS="$(kubectl get pods -n "$NS" -o name 2>/dev/null | grep "$TARGET" || true)"
if [ -z "$PODS" ]; then
  PODS="$(kubectl get pods -n "$NS" -o name | grep "${TARGET}-" || true)"
fi
[ -z "$PODS" ] && { echo "No pods matched '$TARGET' in ns '$NS'" >&2; exit 1; }

{
  echo "=== kubectl get all -n $NS ==="
  kubectl get all -n "$NS"
  echo "=== kubectl describe $TARGET ==="
  kubectl describe "$TARGET" -n "$NS" 2>/dev/null || kubectl describe pod "$TARGET" -n "$NS"
  echo "=== events ==="
  kubectl get events -n "$NS" --sort-by=.lastTimestamp | tail -30
  for pod in $PODS; do
    name="${pod#pod/}"
    echo "=== logs $name (current) ==="
    kubectl logs "$name" -n "$NS" --tail=500 2>&1 || true
    if $PREVIOUS; then
      echo "=== logs $name (--previous) ==="
      kubectl logs "$name" -n "$NS" --previous --tail=500 2>&1 || true
    fi
    echo "=== describe pod/$name ==="
    kubectl describe pod "$name" -n "$NS" 2>&1 || true
  done
} > "$OUT_DIR/diagnostics.txt" 2>&1

# Cluster context info
{
  kubectl config current-context
  kubectl version --short 2>/dev/null || kubectl version
  kubectl get nodes -o wide
} > "$OUT_DIR/cluster-info.txt" 2>&1 || true

tar -czf "${OUT_DIR}.tar.gz" "$OUT_DIR"
echo "Diagnostics written to ${OUT_DIR}.tar.gz"
