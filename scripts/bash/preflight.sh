#!/usr/bin/env bash
# preflight.sh — verify the local toolchain before running devops tasks.
#
# Checks required CLI tools, their versions, AWS credential validity,
# and Kubernetes API reachability. Read-only; never mutates anything.
#
# Usage:
#   ./scripts/preflight.sh                 # all checks
#   ./scripts/preflight.sh --tools-only    # skip AWS/k8s checks
#   ./scripts/preflight.sh -n my-namespace # also check a k8s namespace
#
# Exit code: 0 all checks passed, 1 one or more failed.
set -euo pipefail

TOOLS_ONLY=false
NAMESPACE=""

usage() { sed -n '2,11p' "$0"; exit "${1:-0}"; }

while getopts "nt:" opt; do
  case "$opt" in
    n) NAMESPACE="$OPTARG" ;;
    t) TOOLS_ONLY=true ;;
    *) usage 1 ;;
  esac
done

if [ -t 1 ]; then
  C_RED=$'\033[31m'; C_GRN=$'\033[32m'; C_YLW=$'\033[33m'; C_RST=$'\033[0m'
else
  C_RED=""; C_GRN=""; C_YLW=""; C_RST=""
fi

PASS=0; FAIL=0
ok()   { printf '%s  PASS%s %s\n' "$C_GRN" "$C_RST" "$*"; PASS=$((PASS + 1)); }
bad()  { printf '%s  FAIL%s %s\n' "$C_RED" "$C_RST" "$*"; FAIL=$((FAIL + 1)); }
warn() { printf '%s  WARN%s %s\n' "$C_YLW" "$C_RST" "$*"; }

echo "== Tools =="
for tool in git docker kubectl aws terraform helm; do
  if command -v "$tool" >/dev/null 2>&1; then
    ver=$("$tool" version --client 2>/dev/null \
      | head -1 | grep -oE '[0-9]+\.[0-9]+(\.[0-9]+)?' | head -1 || true)
    ok "$tool ${ver:-installed}"
  else
    warn "$tool not installed (optional unless needed)"
  fi
done
if command -v tofu >/dev/null 2>&1; then
  ok "tofu $(tofu version | head -1 | awk '{print $2}')"
fi
command -v argocd >/dev/null 2>&1 && ok "argocd installed" || true
command -v k6 >/dev/null 2>&1 && ok "k6 installed" || true

$TOOLS_ONLY && { echo; echo "tools-only: skipping AWS/k8s checks"; exit 0; }

echo "== AWS credentials =="
if command -v aws >/dev/null 2>&1; then
  if identity=$(aws sts get-caller-identity \
      --query 'Arn' --output text 2>/dev/null); then
    ok "AWS identity: $identity"
  else
    bad "AWS credentials invalid or expired (sts check failed)"
  fi
else
  warn "aws CLI missing — skipping credential check"
fi

echo "== Kubernetes =="
if command -v kubectl >/dev/null 2>&1; then
  ctx=$(kubectl config current-context 2>/dev/null || true)
  if [ -z "$ctx" ]; then
    bad "no kubectl context configured"
  elif ! kubectl cluster-info >/dev/null 2>&1; then
    bad "cluster unreachable (context: $ctx)"
  else
    ok "cluster reachable (context: $ctx)"
    if [ -n "$NAMESPACE" ]; then
      if kubectl get namespace "$NAMESPACE" >/dev/null 2>&1; then
        ok "namespace $NAMESPACE exists"
      else
        bad "namespace $NAMESPACE not found"
      fi
    fi
  fi
else
  warn "kubectl missing — skipping cluster check"
fi

echo
echo "preflight: $PASS passed, $FAIL failed"
[ "$FAIL" -eq 0 ]
