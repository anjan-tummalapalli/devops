#!/usr/bin/env bash
# aws-oidc-setup.sh — bootstrap the AWS resources needed for GitHub Actions
# OIDC authentication (no long-lived AWS keys in GitHub secrets).
#
# Creates:
#   1. IAM OIDC identity provider for token.actions.githubusercontent.com
#   2. IAM role assumable only by this repo (scoped to main/development env)
#   3. ECR repository (optional, via --with-ecr)
#
# Usage:
#   ./scripts/aws-oidc-setup.sh --repo owner/repo [--region us-east-1]
#                               [--role-name github-actions-deploy]
#                               [--with-ecr my-app] [--apply]
#
# Without --apply it prints the plan only (dry-run).
set -euo pipefail

REGION="us-east-1"
REPO=""
ROLE_NAME="github-actions-deploy"
ECR_REPO=""
APPLY=false

while [ $# -gt 0 ]; do
  case "$1" in
    --repo)      REPO="$2"; shift 2 ;;
    --region)    REGION="$2"; shift 2 ;;
    --role-name) ROLE_NAME="$2"; shift 2 ;;
    --with-ecr)  ECR_REPO="$2"; shift 2 ;;
    --apply)     APPLY=true; shift ;;
    -h|--help)   sed -n '2,16p' "$0"; exit 0 ;;
    *) echo "Unknown option: $1" >&2; exit 1 ;;
  esac
done

[ -n "$REPO" ] || { echo "ERROR: --repo owner/name is required" >&2; exit 1; }

ACCOUNT_ID="$(aws sts get-caller-identity --query Account --output text)"
OIDC_HOST="token.actions.githubusercontent.com"
OIDC_ARN="arn:aws:iam::${ACCOUNT_ID}:oidc-provider/${OIDC_HOST}"
THUMBPRINT="$(openssl s_client -servername "$OIDC_HOST" \
  -showcerts </dev/null 2>/dev/null \
  | openssl x509 -fingerprint -noout -sha1 \
  | cut -d= -f2 | tr -d ':')"

echo "Account : $ACCOUNT_ID"
echo "Region  : $REGION"
echo "Repo    : $REPO"
echo "Role    : $ROLE_NAME"
echo "Mode    : $([ "$APPLY" = true ] && echo APPLY || echo DRY-RUN)"

# ---------- 1. OIDC provider ----------
if aws iam get-open-id-connect-provider \
    --open-id-connect-provider-arn "$OIDC_ARN" >/dev/null 2>&1; then
  echo "OIDC provider already exists: $OIDC_ARN"
else
  echo "Creating OIDC provider..."
  $APPLY && aws iam create-open-id-connect-provider \
    --url "https://${OIDC_HOST}" \
    --client-id-list sts.amazonaws.com \
    --thumbprint-list "$THUMBPRINT" || \
    echo "  (dry-run) aws iam create-open-id-connect-provider" \
      "--url https://${OIDC_HOST} ..."
fi

# ---------- 2. Trust policy + role ----------
TRUST_POLICY=$(cat <<EOF
{
  "Version": "2012-10-17",
  "Statement": [{
    "Effect": "Allow",
    "Principal": { "Federated": "$OIDC_ARN" },
    "Action": "sts:AssumeRoleWithWebIdentity",
    "Condition": {
      "StringEquals": { "${OIDC_HOST}:aud": "sts.amazonaws.com" },
      "StringLike": {
        "${OIDC_HOST}:sub": [
          "repo:${REPO}:ref:refs/heads/main",
          "repo:${REPO}:environment:development"
        ]
      }
    }
  }]
}
EOF
)

ROLE_POLICY=$(cat <<EOF
{
  "Version": "2012-10-17",
  "Statement": [
    { "Effect": "Allow",
      "Action": "ecr:GetAuthorizationToken",
      "Resource": "*" },
    { "Effect": "Allow",
      "Action": ["ecr:BatchCheckLayerAvailability","ecr:GetDownloadUrlForLayer",
                 "ecr:BatchGetImage","ecr:PutImage","ecr:InitiateLayerUpload",
                 "ecr:UploadLayerPart","ecr:CompleteLayerUpload"],
      "Resource": "arn:aws:ecr:${REGION}:${ACCOUNT_ID}:repository/*" },
    { "Effect": "Allow",
      "Action": ["s3:PutObject","s3:GetObject"],
      "Resource": "arn:aws:s3:::my-app-deploy-bucket/*" },
    { "Effect": "Allow",
      "Action": ["ssm:SendCommand","ssm:GetCommandInvocation"],
      "Resource": ["*"] }
  ]
}
EOF
)

if aws iam get-role --role-name "$ROLE_NAME" >/dev/null 2>&1; then
  echo "Role already exists: $ROLE_NAME (updating trust policy)"
  $APPLY && aws iam update-assume-role-policy \
    --role-name "$ROLE_NAME" --policy-document "$TRUST_POLICY" || true
else
  echo "Creating role $ROLE_NAME ..."
  $APPLY && aws iam create-role --role-name "$ROLE_NAME" \
    --assume-role-policy-document "$TRUST_POLICY" \
    --description "GitHub Actions OIDC deploy role for $REPO" || true
fi

$APPLY && aws iam put-role-policy --role-name "$ROLE_NAME" \
  --policy-name deploy-policy --policy-document "$ROLE_POLICY" || \
  echo "(dry-run) attach deploy-policy to $ROLE_NAME"

# ---------- 3. ECR repo (optional) ----------
if [ -n "$ECR_REPO" ]; then
  if aws ecr describe-repositories \
      --repository-names "$ECR_REPO" --region "$REGION" >/dev/null 2>&1; then
    echo "ECR repo exists: $ECR_REPO"
  else
    echo "Creating ECR repo $ECR_REPO ..."
    $APPLY && aws ecr create-repository --repository-name "$ECR_REPO" \
      --region "$REGION" --image-scanning-configuration scanOnPush=true || true
  fi
fi

cat <<EOF

---------------------------------------------------------------
Done. Set these GitHub secrets/vars to finish wiring:
  Secret/AWS role ARN : arn:aws:iam::${ACCOUNT_ID}:role/${ROLE_NAME}
  Repo var            : ENABLE_AWS_DEPLOY=true
---------------------------------------------------------------
EOF
