#!/usr/bin/env bash
# wait-for.sh — wait for a k8s rollout, pod condition, or HTTP endpoint.
#
# Usage:
#   ./scripts/wait-for.sh rollout deploy/my-app -n prod --timeout 300
#   ./scripts/wait-for.sh pod my-pod-abc -n prod --condition=Ready
#   ./scripts/wait-for.sh http https://app.example.com/healthz --timeout 60
#
# Exit code: 0 when the target reaches the desired state, 1 on timeout,
# 2 on bad usage / kubectl errors.
set -euo pipefail

MODE=""; TARGET=""; NAMESPACE="default"; CONDITION=""; TIMEOUT=300; INTERVAL=5
URL=""

usage() { sed -n '2,11p' "$0"; exit "${1:-0}"; }

while [ $# -gt 0 ]; do
  case "$1" in
    -n|--namespace) NAMESPACE="$2"; shift 2 ;;
    -t|--timeout)   TIMEOUT="$2"; shift 2 ;;
    -i|--interval)  INTERVAL="$2"; shift 2 ;;
    -c|--condition) CONDITION="$2"; shift 2 ;;
    rollout|pod|http)
      MODE="$1"; TARGET="$2"; shift 2 ;;
    *) usage 1 ;;
  esac
done

[ -n "$MODE" ] && [ -n "$TARGET" ] || usage 1
command -v kubectl >/dev/null || { echo "kubectl not found" >&2; exit 2; }

deadline=$(( $(date +%s) + TIMEOUT ))

case "$MODE" in
  rollout)
    # TARGET like deploy/name, sts/name, or ds/name
    kind=${TARGET%%/*}; name=${TARGET##*/}
    echo "waiting for $kind/$name rollout in $NAMESPACE (timeout ${TIMEOUT}s)"
    while [ "$(date +%s)" -lt "$deadline" ]; do
      if kubectl rollout status "$kind/$name" -n "$NAMESPACE" \
          --timeout=10s >/dev/null 2>&1; then
        echo "rollout complete"; exit 0
      fi
      sleep "$INTERVAL"
    done
    echo "TIMEOUT waiting for rollout" >&2
    kubectl get "$kind" "$name" -n "$NAMESPACE" -o wide >&2 || true
    exit 1
    ;;
  pod)
    cond="${CONDITION:-Ready}"
    echo "waiting for pod/$TARGET condition=$cond in $NAMESPACE"
    while [ "$(date +%s)" -lt "$deadline" ]; do
      phase=$(kubectl get pod "$TARGET" -n "$NAMESPACE" -o json \
        | python3 -c 'import json,sys
c=json.load(sys.stdin)["status"].get("conditions",[])
print(next((x["status"] for x in c if x["type"]==sys.argv[1]),""))' \
        "$cond" 2>/dev/null || true)
      if [ "$phase" = "True" ]; then echo "pod ready"; exit 0; fi
      sleep "$INTERVAL"
    done
    echo "TIMEOUT waiting for pod condition" >&2
    kubectl describe pod "$TARGET" -n "$NAMESPACE" >&2 | tail -20 || true
    exit 1
    ;;
  http)
    URL="$TARGET"
    echo "waiting for HTTP 200 from $URL (timeout ${TIMEOUT}s)"
    while [ "$(date +%s)" -lt "$deadline" ]; do
      code=$(curl -fsS -o /dev/null -w '%{http_code}' \
        --max-time 10 "$URL" 2>/dev/null || echo 000)
      [ "$code" = "200" ] && { echo "endpoint healthy"; exit 0; }
      sleep "$INTERVAL"
    done
    echo "TIMEOUT: last HTTP status $code" >&2
    exit 1
    ;;
esac
