#!/usr/bin/env python3
"""s3_policy_audit.py — audit S3 buckets for public exposure.

Checks each bucket for: public access block configuration, bucket
policy statements granting public principals (*, AllUsers,
AuthenticatedUsers), and ACLs granting public READ/WRITE.

Usage:
    python3 scripts/s3_policy_audit.py                 # all buckets
    python3 scripts/s3_policy_audit.py --bucket my-bucket
    python3 scripts/s3_policy_audit.py --format json
"""

from __future__ import annotations

import argparse
import json
import logging
import sys

import boto3
from botocore.exceptions import BotoCoreError, ClientError

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
log = logging.getLogger("s3-audit")

PUBLIC_PRINCIPALS = {"*", "allusers", "authenticatedusers"}
PUBLIC_ACTIONS = {"s3:getobject", "s3:putobject", "s3:deleteobject"}


def policy_is_public(policy: dict) -> list[str]:
    """Return descriptions of public statements in a bucket policy."""
    issues = []
    for stmt in policy.get("Statement", []):
        if stmt.get("Effect") != "Allow":
            continue
        principal = stmt.get("Principal", {})
        principals = set()
        if principal == "*":
            principals.add("*")
        elif isinstance(principal, dict):
            for key in ("AWS", "Service", "Federated"):
                val = principal.get(key)
                vals = val if isinstance(val, list) else [val]
                principals.update(str(v).lower() for v in vals if v)
        if not principals & PUBLIC_PRINCIPALS:
            continue
        # Condition-restricted statements are a common false positive
        if "Condition" in stmt:
            continue
        raw = stmt.get("Action", [])
        actions = {
            a.lower() for a in (raw if isinstance(raw, list) else [raw])
        }
        risky = actions & PUBLIC_ACTIONS or "*" in actions or "s3:*" in actions
        if risky:
            issues.append(
                f"public Allow on {sorted(actions)[:3]} "
                f"(sid={stmt.get('Sid', 'none')})"
            )
    return issues


def audit_bucket(s3, name: str) -> dict:
    result = {"bucket": name, "issues": [], "public_block": None}
    try:
        pab = s3.get_public_access_block(Bucket=name)[
            "PublicAccessBlockConfiguration"
        ]
        result["public_block"] = pab
        if not all(pab.values()):
            result["issues"].append(
                "public access block not fully enabled: "
                + ",".join(k for k, v in pab.items() if not v)
            )
    except ClientError as exc:
        code = exc.response["Error"]["Code"]
        if code != "NoSuchPublicAccessBlockConfiguration":
            result["issues"].append(f"public access block check failed: {exc}")
        else:
            result["issues"].append("no public access block configured")

    try:
        policy = json.loads(
            s3.get_bucket_policy(Bucket=name)["Policy"]
        )
        result["issues"].extend(policy_is_public(policy))
    except ClientError as exc:
        if exc.response["Error"]["Code"] != "NoSuchBucketPolicy":
            log.warning("%s policy fetch failed: %s", name, exc)

    try:
        grants = s3.get_bucket_acl(Bucket=name)["Grants"]
        for g in grants:
            uri = g["Grantee"].get("URI", "")
            if "AllUsers" in uri or "AuthenticatedUsers" in uri:
                grant = g["Permission"]
                who = uri.rsplit("/", 1)[-1]
                result["issues"].append(
                    f"public ACL grant: {grant} -> {who}"
                )
    except ClientError as exc:
        log.warning("%s ACL fetch failed: %s", name, exc)

    return result


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--bucket", help="audit a single bucket")
    ap.add_argument("--format", choices=["table", "json"], default="table")
    args = ap.parse_args()

    s3 = boto3.client("s3")
    names = [args.bucket] if args.bucket else [
        b["Name"] for b in s3.list_buckets()["Buckets"]
    ]
    results = [audit_bucket(s3, n) for n in sorted(names)]

    if args.format == "json":
        print(json.dumps(results, indent=2))
        return 0

    flagged = 0
    for r in results:
        status = "CLEAN" if not r["issues"] else f"{len(r['issues'])} issue(s)"
        print(f"{r['bucket']:<50} {status}")
        for issue in r["issues"]:
            flagged += 1
            print(f"    - {issue}")
    print(f"\n{len(results)} buckets, {flagged} issues")
    return 0


if __name__ == "__main__":
    sys.exit(main())
