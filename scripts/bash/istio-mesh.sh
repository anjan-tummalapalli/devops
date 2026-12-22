#!/usr/bin/env bash
# istio-mesh.sh — Istio service mesh lifecycle helper.
#
# Wraps istioctl/kubectl for the common mesh operations used with the
# manifests in k8s/addons/istio/ (Gateway, VirtualService,
# DestinationRule, AuthorizationPolicy).
#
# Usage:
#   ./istio-mesh.sh install [--profile demo|default|ambient] [--revision REV]
#   ./istio-mesh.sh status
#   ./istio-mesh.sh inject <namespace> [--revision REV]
#   ./istio-mesh.sh uninject <namespace>
#   ./istio-mesh.sh analyze [path]           # istioctl analyze manifests
#   ./istio-mesh.sh verify <namespace>       # proxy status + config dump
#   ./istio-mesh.sh dashboard [--address HOST:PORT]
#   ./istio-mesh.sh uninstall [--revision REV]
#
# Requires: istioctl, kubectl. Colors match other scripts/bash helpers.

set -euo pipefail

RED='\033[0;31m'; GREEN='\033[0;32m'; YELLOW='\033[1;33m'; NC='\033[0m'
info()  { echo -e "${GREEN}[istio]${NC} $*"; }
warn()  { echo -e "${YELLOW}[istio]${NC} $*"; }
error() { echo -e "${RED}[istio]${NC} $*" >&2; }

require() {
    command -v "$1" >/dev/null 2>&1 || { error "$1 not found"; exit 2; }
}

ACTION="${1:-}"
[[ -n "$ACTION" ]] || { sed -n '2,20p' "$0"; exit 1; }
shift

PROFILE="demo"; REVISION=""; ADDRESS="localhost:8080"; TARGET=""
while [[ $# -gt 0 ]]; do
    case "$1" in
        --profile)   PROFILE="$2"; shift 2 ;;
        --revision)  REVISION="$2"; shift 2 ;;
        --address)   ADDRESS="$2"; shift 2 ;;
        -h|--help)   sed -n '2,20p' "$0"; exit 0 ;;
        *)           TARGET="$1"; shift ;;
    esac
done

REV_ARGS=()
[[ -n "$REVISION" ]] && REV_ARGS+=(--revision "$REVISION")

case "$ACTION" in
    install)
        require istioctl
        local rev="${REVISION:+, revision: $REVISION}"
        info "installing Istio (profile: $PROFILE$rev)"
        istioctl install --set profile="$PROFILE" "${REV_ARGS[@]}" -y
        info "done — enable injection per namespace:"
        echo "  ./istio-mesh.sh inject <namespace>"
        ;;
    status)
        require istioctl
        kubectl get pods -n istio-system 2>/dev/null || \
            warn "no istio-system namespace — mesh not installed?"
        istioctl proxy-status 2>/dev/null || true
        ;;
    inject)
        require kubectl
        [[ -n "$TARGET" ]] || { error "usage: inject <namespace>"; exit 2; }
        kubectl label namespace "$TARGET" istio-injection=enabled \
            --overwrite
        warn "existing pods need restart to pick up the sidecar:"
        echo "  kubectl rollout restart deployment -n $TARGET"
        ;;
    uninject)
        require kubectl
        [[ -n "$TARGET" ]] || { error "usage: uninject <namespace>"; exit 2; }
        kubectl label namespace "$TARGET" istio-injection- || true
        info "namespace $TARGET un-injected"
        warn "existing pods keep sidecars until restarted"
        ;;
    analyze)
        require istioctl
        if [[ -n "$TARGET" ]]; then
            istioctl analyze "$TARGET"
        else
            istioctl analyze ./k8s/... ./gitops/... 2>/dev/null || \
                istioctl analyze ./k8s/
        fi
        ;;
    verify)
        require kubectl
        [[ -n "$TARGET" ]] || { error "usage: verify <namespace>"; exit 2; }
        info "pods in $TARGET:"
        kubectl get pods -n "$TARGET" -o wide
        info "proxy status:"
        istioctl proxy-status -n "$TARGET" 2>/dev/null || \
            warn "istioctl proxy-status failed — is istiod running?"
        ;;
    dashboard)
        require istioctl
        info "opening Istio dashboard at http://$ADDRESS"
        istioctl dashboard --address="$ADDRESS"
        ;;
    uninstall)
        require istioctl
        warn "uninstalling Istio — removes mesh + all sidecar config"
        read -r -p "Type 'yes' to continue: " confirm
        [[ "$confirm" == "yes" ]] || { info "aborted"; exit 1; }
        istioctl uninstall "${REV_ARGS[@]}" -y
        kubectl delete namespace istio-system --ignore-not-found
        ;;
    *)
        error "unknown action: $ACTION"
        sed -n '2,20p' "$0"
        exit 2
        ;;
esac
