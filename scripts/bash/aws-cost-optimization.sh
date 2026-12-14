#!/usr/bin/env bash
# aws-cost-optimization.sh — find common AWS waste via the AWS CLI.
#
# Checks:
#   1. Unattached EBS volumes
#   2. gp2 EBS volumes (gp3 is ~20% cheaper)
#   3. Unassociated Elastic IPs (these cost money when unattached)
#   4. Old EBS snapshots (older than --snapshot-days, default 90)
#   5. Stopped EC2 instances (still incur EBS costs)
#   6. Stopped RDS instances (storage still billed)
#   7. S3 buckets with incomplete multipart uploads
#   8. CloudWatch log groups with no retention set
#
# Usage:
#   ./scripts/bash/aws-cost-optimization.sh [--region us-east-1] \
#       [--snapshot-days 90]
#   ./scripts/bash/aws-cost-optimization.sh --json    # machine-readable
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

GP2_VOLUMES="$(aws ec2 describe-volumes --region "$REGION" \
  --filters Name=volume-type,Values=gp2 \
  --query 'Volumes[].{id:VolumeId,size:Size,state:State}' \
  --output json)"

RDS_Q="DBInstances[?DBInstanceStatus==\`stopped\`].{"\
"id:DBInstanceIdentifier,class:DBInstanceClass}"
STOPPED_RDS="$(aws rds describe-db-instances --region "$REGION" \
  --query "$RDS_Q" --output json 2>/dev/null || echo '[]')"

# Incomplete multipart uploads across all buckets (parts bill as storage)
MPU_JSON="[]"
while IFS= read -r bucket; do
  [ -z "$bucket" ] && continue
  ups="$(aws s3api list-multipart-uploads --bucket "$bucket" \
    --query 'Uploads[].{bucket:"'$bucket'",key:Key,initiated:Initiated}' \
    --output json 2>/dev/null || echo '[]')"
  MPU_JSON="$(jq -s 'add' <(echo "$MPU_JSON") <(echo "$ups"))"
done < <(aws s3api list-buckets --query 'Buckets[].Name' --output json \
  | jq -r '.[]')

LOGS_Q="logGroups[?retentionInDays==\`null\` || retentionInDays==\`0\`].{"\
"id:logGroupName,stored_mb:storedBytes}"
NO_RETENTION_LOGS="$(aws logs describe-log-groups --region "$REGION" \
  --query "$LOGS_Q" --output json 2>/dev/null || echo '[]')"

# ---------- report ----------
if $JSON; then
  jq -n \
    --argjson ebs "$UNATTACHED_EBS" \
    --argjson gp2 "$GP2_VOLUMES" \
    --argjson eip "$UNASSOCIATED_EIPS" \
    --argjson snaps "$OLD_SNAPSHOTS" \
    --argjson ec2 "$STOPPED_EC2" \
    --argjson rds "$STOPPED_RDS" \
    --argjson mpu "$MPU_JSON" \
    --argjson logs "$NO_RETENTION_LOGS" \
    '{unattached_ebs:$ebs, gp2_volumes:$gp2,
      unassociated_eips:$eip, old_snapshots:$snaps,
      stopped_ec2:$ec2, stopped_rds:$rds,
      incomplete_multipart_uploads:$mpu,
      log_groups_no_retention:$logs}'
  exit 0
fi

report() {
  local title="$1" items="$2" unit="$3"
  local count
  count=$(echo "$items" | jq 'length')
  echo ""
  echo "== $title: $count found =="
  if [ "$count" -gt 0 ]; then
    echo "$items" | jq -r --arg u "$unit" '
      .[] | [
        (.id // .ip // .key // .bucket // "-"),
        (.size // .type // .class // .stored_mb // ""),
        $u
      ] | @tsv'
  fi
}

echo "AWS cost findings (region: $REGION, snapshots >${SNAPSHOT_DAYS}d)"
report "Unattached EBS volumes"   "$UNATTACHED_EBS"   "GB"
report "gp2 volumes (migrate->gp3)" "$GP2_VOLUMES"   "GB"
report "Unassociated Elastic IPs" "$UNASSOCIATED_EIPS" ""
report "Old EBS snapshots"        "$OLD_SNAPSHOTS"   "GB"
report "Stopped EC2 instances"    "$STOPPED_EC2"     ""
report "Stopped RDS instances"    "$STOPPED_RDS"     ""
report "Incomplete multipart uploads" "$MPU_JSON"   ""
report "Log groups w/o retention" "$NO_RETENTION_LOGS" "MB"

echo ""
echo "Recommendations:"
echo "  - Delete or reattach unattached EBS volumes (billed per GB-month)"
echo "  - Migrate gp2 volumes to gp3 (~20% cheaper at equal performance)"
echo "  - Release unassociated Elastic IPs (billed hourly when unused)"
echo "  - Prune snapshots older than ${SNAPSHOT_DAYS} days or copy to Glacier"
echo "  - Terminate or restart stopped instances (EBS still billed)"
echo "  - Snapshot+delete RDS instances stopped >7 days (storage still billed)"
echo "  - Abort incomplete multipart uploads (parts bill as storage)"
echo "  - Set retentionInDays on log groups (unbounded logs grow forever)"
