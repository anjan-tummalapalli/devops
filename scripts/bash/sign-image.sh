#!/usr/bin/env bash
# sign-image.sh — sign and verify container images with cosign.
#
# Supports:
#   * Key-based signing (COSIGN_PRIVATE_KEY / --key, for air-gapped or
#     CI without Fulcio access)
#   * Keyless signing via Sigstore Fulcio (default; uses OIDC identity —
#     in GitHub Actions it picks up the workflow's OIDC token)
#
# Usage:
#   ./sign-image.sh sign   123456789012.dkr.ecr.us-east-1.amazonaws.com/app:v1
#   ./sign-image.sh verify 123456789012.dkr.ecr.us-east-1.amazonaws.com/app:v1
#
# Options:
#   -k, --key FILE        cosign private key (sign) / public key/cert (verify)
#   -c, --cert FILE       certificate for keyless verify (optional)
#   -i, --identity RE     expected OIDC identity for keyless verify
#   --allow-insecure-registry   skip registry TLS verification (testing only)
#
# Env: COSIGN_PRIVATE_KEY, COSIGN_PASSWORD (key passphrase),
#      COSIGN_IDENTITY (default: github workflow identity regex),
#      COSIGN_YES=1 to skip confirmation prompts.

set -euo pipefail

COSIGN="${COSIGN:-cosign}"
IDENTITY="${COSIGN_IDENTITY:-https://github.com/*}"
ACTION="${1:-}"
shift || true

usage() { sed -n '2,25p' "$0"; exit "${1:-1}"; }

command -v "$COSIGN" >/dev/null 2>&1 || {
    echo "error: cosign not found — install: brew install cosign" >&2
    exit 2
}

KEY="" CERT="" INSECURE=0
while [[ $# -gt 0 ]]; do
    case "$1" in
        -k|--key)   KEY="$2"; shift 2 ;;
        -c|--cert)  CERT="$2"; shift 2 ;;
        -i|--identity) IDENTITY="$2"; shift 2 ;;
        --allow-insecure-registry) INSECURE=1; shift ;;
        -h|--help)  usage 0 ;;
        *)          IMAGE="$1"; shift ;;
    esac
done
IMAGE="${IMAGE:-}"
[[ -n "$IMAGE" && -n "$ACTION" ]] || usage
[[ "$ACTION" =~ ^(sign|verify)$ ]] || { echo "action must be sign|verify" >&2; exit 2; }

COSIGN_ARGS=()
[[ $INSECURE -eq 1 ]] && COSIGN_ARGS+=(--allow-insecure-registry)
export COSIGN_YES="${COSIGN_YES:-1}"

if [[ "$ACTION" == "sign" ]]; then
    if [[ -n "$KEY" ]]; then
        echo ">> signing $IMAGE with key $KEY"
        "$COSIGN" sign --key "$KEY" "${COSIGN_ARGS[@]}" "$IMAGE"
    else
        echo ">> keyless-signing $IMAGE (Fulcio/Sigstore)"
        "$COSIGN" sign "${COSIGN_ARGS[@]}" "$IMAGE"
    fi
else
    echo ">> verifying $IMAGE (identity: $IDENTITY)"
    VERIFY_ARGS=(--certificate-identity-regexp "$IDENTITY")
    [[ -n "$CERT" ]] && VERIFY_ARGS+=(--certificate "$CERT")
    if [[ -n "$KEY" ]]; then
        "$COSIGN" verify --key "$KEY" "${COSIGN_ARGS[@]}" "$IMAGE"
    else
        "$COSIGN" verify "${COSIGN_ARGS[@]}" "${VERIFY_ARGS[@]}" "$IMAGE"
    fi
    echo ">> signature OK"
fi
