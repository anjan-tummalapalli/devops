#!/usr/bin/env bash
# Manage the local kind cluster used for k8s development.
# Usage: scripts/kind-cluster.sh [create|delete|status]
set -euo pipefail

CLUSTER_NAME="${CLUSTER_NAME:-devops}"
KIND_CONFIG="$(dirname "$0")/../kind/cluster.yaml"

action="${1:-status}"

case "$action" in
  create)
    if kind get clusters 2>/dev/null | grep -qx "$CLUSTER_NAME"; then
      echo "Cluster '$CLUSTER_NAME' already exists"
    else
      kind create cluster --name "$CLUSTER_NAME" --config "$KIND_CONFIG"
    fi
    kubectl cluster-info --context "kind-$CLUSTER_NAME"
    echo "Cluster ready. Deploy with: make k8s-apply  (or skaffold dev)"
    ;;
  delete)
    kind delete cluster --name "$CLUSTER_NAME"
    ;;
  status)
    kind get clusters
    kubectl config current-context || true
    ;;
  *)
    echo "Usage: $0 [create|delete|status]" >&2
    exit 1
    ;;
esac
