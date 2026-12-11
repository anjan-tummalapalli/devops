#!/usr/bin/env bash
# aws-cost-report.sh — pull AWS Cost Explorer spend via the AWS CLI.
#
# Usage:
#   ./scripts/aws-cost-report.sh                    # last 30 days, daily
#   ./scripts/aws-cost-report.sh --days 7 --granularity MONTHLY
#   ./scripts/aws-cost-report.sh --service AmazonEC2 --format table
set -euo pipefail

DAYS=30
GRANULARITY="DAILY"
SERVICE=""
FORMAT="json"
REGION="${AWS_REGION:-us-east-1}"

while [ $# -gt 0 ]; do
  case "$1" in
    --days)        DAYS="$2"; shift 2 ;;
    --granularity) GRANULARITY="$2"; shift 2 ;;
    --service)     SERVICE="$2"; shift 2 ;;
    --format)      FORMAT="$2"; shift 2 ;;
    --region)      REGION="$2"; shift 2 ;;
    -h|--help)     sed -n '2,10p' "$0"; exit 0 ;;
    *) echo "Unknown option: $1" >&2; exit 1 ;;
  esac
done

command -v aws >/dev/null || { echo "aws cli not found" >&2; exit 1; }
command -v jq  >/dev/null || { echo "jq not found" >&2; exit 1; }

END="$(date -u +%Y-%m-%d)"
START="$(date -u -v-"${DAYS}"d +%Y-%m-%d 2>/dev/null \
  || date -u -d "${DAYS} days ago" +%Y-%m-%d)"

RESP="$(aws ce get-cost-and-usage \
  --time-period "Start=${START},End=${END}" \
  --granularity "$GRANULARITY" \
  --metrics UnblendedCost \
  --group-by Type=DIMENSION,Key=SERVICE \
  --region "$REGION" 2>/dev/null)" || {
    echo "Cost Explorer call failed — ensure the account has" \
      "CE access and the CLI is configured." >&2
    exit 1
  }

if [ "$FORMAT" = "table" ]; then
  echo "$RESP" | jq -r --arg svc "$SERVICE" '
    .ResultsByTime[] |
    .Groups[] | select($svc == "" or .Keys[0] == $svc) |
    [.Keys[0], .Metrics.UnblendedCost.Amount,
     .Metrics.UnblendedCost.Unit] | @tsv' \
    | column -t -s $'\t'
else
  echo "$RESP" | jq --arg svc "$SERVICE" '
    {period: .ResultsByTime[0].TimePeriod,
     results: [.ResultsByTime[].Groups[]
       | select($svc == "" or .Keys[0] == $svc)
       | {service: .Keys[0],
          cost: .Metrics.UnblendedCost.Amount,
          unit: .Metrics.UnblendedCost.Unit}]}
    | .results |= sort_by(-(.cost | tonumber))'
fi
