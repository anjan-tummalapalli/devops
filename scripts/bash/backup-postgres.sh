#!/usr/bin/env bash
# backup-postgres.sh — dump PostgreSQL and upload to S3 with retention.
#
# Usage:
#   ./scripts/backup-postgres.sh --host localhost --db myapp \
#       --user postgres [--s3-bucket my-backups] [--keep 14] [--dry-run]
set -euo pipefail

HOST="localhost"
PORT="5432"
DB="myapp"
USER="postgres"
S3_BUCKET=""
KEEP=14
DRY_RUN=false

while [ $# -gt 0 ]; do
  case "$1" in
    --host)      HOST="$2"; shift 2 ;;
    --port)      PORT="$2"; shift 2 ;;
    --db)        DB="$2"; shift 2 ;;
    --user)      USER="$2"; shift 2 ;;
    --s3-bucket) S3_BUCKET="$2"; shift 2 ;;
    --keep)      KEEP="$2"; shift 2 ;;
    --dry-run)   DRY_RUN=true; shift ;;
    -h|--help)   sed -n '2,8p' "$0"; exit 0 ;;
    *) echo "Unknown option: $1" >&2; exit 1 ;;
  esac
done

command -v pg_dump >/dev/null || { echo "pg_dump not found" >&2; exit 1; }

TS="$(date +%Y%m%d-%H%M%S)"
OUT="/tmp/${DB}-${TS}.dump"
S3_PREFIX="postgres-backups/${DB}"

echo "Dumping $DB@$HOST:$PORT -> $OUT"
if [ "$DRY_RUN" = true ]; then
  echo "(dry-run) pg_dump + optional s3 cp + retention prune (keep=$KEEP)"
  exit 0
fi

pg_dump -h "$HOST" -p "$PORT" -U "$USER" -Fc -f "$OUT" "$DB"
ls -lh "$OUT"

if [ -n "$S3_BUCKET" ]; then
  command -v aws >/dev/null || {
    echo "aws cli required for S3 upload" >&2
    exit 1
  }
  aws s3 cp "$OUT" "s3://${S3_BUCKET}/${S3_PREFIX}/$(basename "$OUT")"

  # Retention: delete objects older than KEEP newest
  echo "Pruning backups older than newest $KEEP..."
  mapfile -t KEYS < <(aws s3 ls "s3://${S3_BUCKET}/${S3_PREFIX}/" \
    | awk '{print $4}' | sort -r)
  if [ "${#KEYS[@]}" -gt "$KEEP" ]; then
    for key in "${KEYS[@]:$KEEP}"; do
      aws s3 rm "s3://${S3_BUCKET}/${S3_PREFIX}/${key}"
      echo "  deleted $key"
    done
  fi
else
  echo "No --s3-bucket given; local dump kept at $OUT"
fi
