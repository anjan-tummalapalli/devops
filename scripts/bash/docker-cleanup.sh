#!/usr/bin/env bash
# docker-cleanup.sh — reclaim disk from Docker build artifacts.
#
# Removes (oldest-first, safe order):
#   1. stopped containers
#   2. dangling (<none>) images
#   3. build cache older than --older-than (default 168h)
#   4. unused volumes            (only with --volumes)
#   5. ALL unused images          (only with --all-images, dangerous)
#
# Usage:
#   ./scripts/docker-cleanup.sh                 # dry-run: show what would go
#   ./scripts/docker-cleanup.sh --apply         # actually prune
#   ./scripts/docker-cleanup.sh --apply --all-images --volumes
#   ./scripts/docker-cleanup.sh --older-than 72h --apply
#
# Exit code: 0 on success, 1 on docker errors.
set -euo pipefail

APPLY=false
ALL_IMAGES=false
VOLUMES=false
OLDER_THAN="168h"

usage() { sed -n '2,17p' "$0"; exit "${1:-0}"; }

while getopts "aovt:" opt; do
  case "$opt" in
    a) APPLY=true ;;
    o) OLDER_THAN="$OPTARG" ;;
    v) VOLUMES=true ;;
    *) usage 1 ;;
  esac
done
shift $((OPTIND - 1))
for arg in "$@"; do
  case "$arg" in
    --apply) APPLY=true ;;
    --all-images) ALL_IMAGES=true ;;
    --volumes) VOLUMES=true ;;
    *) usage 1 ;;
  esac
done

command -v docker >/dev/null || { echo "docker not found" >&2; exit 1; }
if ! docker info >/dev/null 2>&1; then
  echo "docker daemon not reachable" >&2; exit 1
fi

run() {
  if $APPLY; then
    docker "$@"
  else
    docker "$@" --dry-run 2>/dev/null || docker "$@"
  fi
}

space() { docker system df --format '{{.Type}} {{.Size}}' 2>/dev/null || true; }

echo "== Before =="
space

if $APPLY; then
  echo "== Applying cleanup =="
else
  echo "== Dry run (pass --apply to execute) =="
fi

# 1. stopped containers
stopped=$(docker ps -aq \
  --filter status=exited --filter status=created 2>/dev/null \
  | wc -l | tr -d ' ')
echo "stopped containers: $stopped"
$APPLY && [ "$stopped" != "0" ] && docker container prune -f >/dev/null

# 2. dangling images
dangling=$(docker images -f "dangling=true" -q 2>/dev/null | wc -l | tr -d ' ')
echo "dangling images: $dangling"
$APPLY && [ "$dangling" != "0" ] && docker image prune -f >/dev/null

# 3. build cache older than threshold
cache_before=$(docker buildx du 2>/dev/null \
  | tail -1 | awk '{print $1}' || echo "?")
echo "build cache: pruning entries older than $OLDER_THAN"
if $APPLY; then
  docker builder prune -af --filter "until=${OLDER_THAN}" \
    >/dev/null 2>&1 || true
fi

# 4. unused volumes (opt-in)
if $VOLUMES; then
  vols=$(docker volume ls -qf dangling=true 2>/dev/null | wc -l | tr -d ' ')
  echo "dangling volumes: $vols"
  $APPLY && [ "$vols" != "0" ] && docker volume prune -f >/dev/null
fi

# 5. all unused images (opt-in, destructive)
if $ALL_IMAGES; then
  echo "WARNING: removing ALL images not used by a container"
  $APPLY && docker image prune -af >/dev/null
fi

echo "== After =="
space
