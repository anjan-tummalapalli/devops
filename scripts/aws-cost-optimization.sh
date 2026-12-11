#!/usr/bin/env bash
# aws-cost-optimization.sh — find common AWS waste via the AWS CLI.
#
# Checks:
#   1. Unattached EBS volumes
#   2. Unassociated Elastic IPs (these cost money when unattached)
#   3. Old EBS snapshots (older than --snapshot-days, default 90)
#   4. Stopped EC2 instances (still incur EBS costs)
#
# Usage:
#   ./scripts/aws-cost-optimization.sh [--region us-east-1] [--snapshot-days 90]
#   ./scripts/aws-cost-optimization.sh --json    # machine-readable output
set -euo pipefail

REGION="${AWS_REGION:-us-east-1}"
SNAPSHOT_DAYS=90
JSON=false

while [ $# -gt 0 ]; do
  case "$1" in
    --region)        REGION="$2"; shift 2 ;;
    --snapshot-days) SNAPSHOT_DAYS="$2"; shift 2 ;;
    --json)          JSON=true; shift ;;
    -h|--help)       sed -n '2,15p' "$0"; exit 0 ;;
    *) echo "Unknown option: $1" >&2; exit 1 ;;
  esac
done

command -v aws >/dev/null || { echo "aws cli not found" >&2; exit 1; }
command -v jq  >/dev/null || { echo "jq not found" >&2; exit 1; }

CUTOFF="$(date -u -d "-${SNAPSHOT_DAYS} days" +%Y-%m-%dT%H:%M:%S 2>/dev/null \
  || date -u -v-"${SNAPSHOT_DAYS}"d +%Y-%m-%dT%H:%M:%S)"

# ---------- collect findings ----------
UNATTACHED_EBS="$(aws ec2 describe-volumes --region "$REGION" \
  --filters Name=status,Values=available \
  --query 'Volumes[].{id:VolumeId,size:Size,type:VolumeType}' \
  --output json)"

UNASSOCIATED_EIPS="$(aws ec2 describe-addresses --region "$REGION" \
  --query 'Addresses[?AssociationId==`null`].{ip:PublicIp,alloc:AllocationId}' \
  --output json)"

SNAP_QUERY="Snapshots[?StartTime<'${CUTOFF}']."\
  "{id:SnapshotId,size:VolumeSize,started:StartTime}"
OLD_SNAPSHOTS="$(aws ec2 describe-snapshots --region "$REGION" \
  --owner-ids self --query "$SNAP_QUERY" --output json)"

STOPPED_EC2="$(aws ec2 describe-instances --region "$REGION" \
  --filters Name=instance-state-name,Values=stopped \
  --query 'Reservations[].Instances[].{id:InstanceId,type:InstanceType}' \
  --output json)"

# ---------- report ----------
if $JSON; then
  jq -n \
    --argjson ebs "$UNATTACHED_EBS" \
    --argjson eip "$UNASSOCIATED_EIPS" \
    --argjson snaps "$OLD_SNAPSHOTS" \
    --argjson ec2 "$STOPPED_EC2" \
    '{unattached_ebs:$ebs, unassociated_eips:$eip,
      old_snapshots:$snaps, stopped_ec2:$ec2}'
  exit 0
fi

report() {
  local title="$1" items="$2" unit="$3"
  local count
  count=$(echo "$items" | jq 'length')
  echo ""
  echo "== $title: $count found =="
  if [ "$count" -gt 0 ]; then
    echo "$items" | jq -r --arg u "$unit" \
      '.[] | "  \(.id // .ip // .alloc)  \(.size // .type // "") \($u)"'
  fi
}

echo "AWS cost findings (region: $REGION, snapshots >${SNAPSHOT_DAYS}d)"
report "Unattached EBS volumes"  "$UNATTACHED_EBS"  "GB"
report "Unassociated Elastic IPs" "$UNASSOCIATED_EIPS" ""
report "Old EBS snapshots"        "$OLD_SNAPSHOTS"   "GB"
report "Stopped EC2 instances"    "$STOPPED_EC2"     ""

echo ""
echo "Recommendations:"
echo "  - Delete or reattach unattached EBS volumes (billed per GB-month)"
echo "  - Release unassociated Elastic IPs (billed hourly when unused)"
echo "  - Prune snapshots older than ${SNAPSHOT_DAYS} days or copy to Glacier"
echo "  - Terminate or restart stopped instances (EBS still billed)"
