#!/usr/bin/env bash
# ec2-deploy.sh — manual EC2 deployment helper (mirrors the CI/CD SSM flow).
# Uploads a build artifact to S3 and runs the remote deploy via SSM.
#
# Usage:
#   ./scripts/ec2-deploy.sh --instance i-0123456789abcdef0 \
#       --artifact ./app.tar.gz --service my-app
#       [--region us-east-1] [--dry-run]
set -euo pipefail

INSTANCE=""
ARTIFACT=""
SERVICE="my-app"
APP_DIR="/opt/my-app"
REGION="us-east-1"
BUCKET="my-app-deploy-bucket"
DRY_RUN=false

while [ $# -gt 0 ]; do
  case "$1" in
    --instance)  INSTANCE="$2"; shift 2 ;;
    --artifact)  ARTIFACT="$2"; shift 2 ;;
    --service)   SERVICE="$2"; shift 2 ;;
    --app-dir)   APP_DIR="$2"; shift 2 ;;
    --region)    REGION="$2"; shift 2 ;;
    --bucket)    BUCKET="$2"; shift 2 ;;
    --dry-run)   DRY_RUN=true; shift ;;
    -h|--help)   sed -n '2,9p' "$0"; exit 0 ;;
    *) echo "Unknown option: $1" >&2; exit 1 ;;
  esac
done

[ -n "$INSTANCE" ] || { echo "ERROR: --instance is required" >&2; exit 1; }
[ -n "$ARTIFACT" ] || { echo "ERROR: --artifact is required" >&2; exit 1; }
[ -f "$ARTIFACT" ] || {
  echo "ERROR: artifact not found: $ARTIFACT" >&2
  exit 1
}

SHA="$(date +%s)-$(git rev-parse --short HEAD 2>/dev/null || echo local)"
S3_KEY="${SHA}/$(basename "$ARTIFACT")"
S3_URI="s3://${BUCKET}/${S3_KEY}"

echo "Instance : $INSTANCE"
echo "Artifact : $ARTIFACT"
echo "Target   : s3://${BUCKET}/${S3_KEY} -> ${APP_DIR} (service: $SERVICE)"

if [ "$DRY_RUN" = true ]; then
  echo "(dry-run) would upload and send SSM command"
  exit 0
fi

aws s3 cp "$ARTIFACT" "$S3_URI" --region "$REGION"

REMOTE=$(cat <<EOF
set -euo pipefail
aws s3 cp "$S3_URI" /tmp/deploy-artifact
mkdir -p "$APP_DIR"
tar -xzf /tmp/deploy-artifact -C "$APP_DIR" || \
  cp /tmp/deploy-artifact "$APP_DIR/"
rm -f /tmp/deploy-artifact
chown -R appuser:appuser "$APP_DIR" 2>/dev/null || true
systemctl restart "$SERVICE" || true
systemctl --no-pager status "$SERVICE" --lines=0 || true
EOF
)

B64=$(echo "$REMOTE" | base64 | tr -d '\n')

CMD_ID=$(aws ssm send-command \
  --document-name "AWS-RunShellScript" \
  --targets "Key=instanceids,Values=${INSTANCE}" \
  --region "$REGION" \
  --parameters "{\"commands\":[\"echo ${B64} | base64 -d | bash\"]}" \
  --comment "Manual deploy $SHA" \
  --query 'Command.CommandId' --output text)

echo "SSM command: $CMD_ID — polling..."
for i in $(seq 1 60); do
  STATUS=$(aws ssm get-command-invocation \
    --command-id "$CMD_ID" --instance-id "$INSTANCE" --region "$REGION" \
    --query 'Status' --output text 2>/dev/null || echo Pending)
  case "$STATUS" in
    Success) echo "Deploy succeeded"; exit 0 ;;
    Failed|TimedOut|Cancelled)
      aws ssm get-command-invocation --command-id "$CMD_ID" \
        --instance-id "$INSTANCE" --region "$REGION" \
        --query '{S:Status,O:StandardOutputContent,E:StandardErrorContent}' \
        --output json
      exit 1 ;;
  esac
  sleep 10
done
echo "Timed out waiting for SSM command" >&2
exit 1
