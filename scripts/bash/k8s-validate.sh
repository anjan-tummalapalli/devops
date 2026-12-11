#!/usr/bin/env bash
# k8s-validate.sh — dry-run validate all Kubernetes manifests before apply.
#
# Usage:
#   ./scripts/k8s-validate.sh           # kubectl client dry-run (no cluster)
#   ./scripts/k8s-validate.sh --server       # server dry-run (needs cluster)
#   ./scripts/k8s-validate.sh --kubeconform  # static schema validation
set -euo pipefail

K8S_DIR="${K8S_DIR:-k8s}"
NAMESPACE="${NAMESPACE:-default}"
MODE="client"

while [ $# -gt 0 ]; do
  case "$1" in
    --server)      MODE="server" ;;
    --kubeconform) MODE="kubeconform" ;;
    -h|--help)     sed -n '2,8p' "$0"; exit 0 ;;
    *) echo "Unknown option: $1" >&2; exit 1 ;;
  esac
  shift
done

mapfile -t FILES < <(find "$K8S_DIR" -name '*.yaml' \
  -not -path '*/addons/*' | sort)
echo "Validating ${#FILES[@]} manifests in $K8S_DIR (mode=$MODE, ns=$NAMESPACE)"

FAILED=0
for f in "${FILES[@]}"; do
  case "$MODE" in
    server)
      if kubectl apply --dry-run=server -n "$NAMESPACE" \
          -f "$f" >/dev/null 2>&1; then
        echo "  OK   $f"
      else
        echo "  FAIL $f"; FAILED=1
        kubectl apply --dry-run=server -n "$NAMESPACE" -f "$f" 2>&1 | head -5
      fi
      ;;
    kubeconform)
      if command -v kubeconform >/dev/null; then
        kubeconform -summary -namespace "$NAMESPACE" "$f" || FAILED=1
      else
        echo "kubeconform missing: github.com/yannh/kubeconform" >&2
        exit 2
      fi
      ;;
    *)
      if kubectl apply --dry-run=client -f "$f" >/dev/null 2>&1; then
        echo "  OK   $f"
      else
        echo "  FAIL $f"; FAILED=1
        kubectl apply --dry-run=client -f "$f" 2>&1 | head -5
      fi
      ;;
  esac
done

if [ "$FAILED" -eq 0 ]; then
  echo "All manifests valid"
else
  echo "Validation failures found"
  exit 1
fi
