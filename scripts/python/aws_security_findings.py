#!/usr/bin/env python3
"""aws_security_findings.py — summarize AWS Security Hub findings.

Aggregates open findings by severity and product, with optional
resource-type breakdown. Read-only; uses default AWS credential chain.

Usage:
    python3 scripts/aws_security_findings.py
    python3 scripts/aws_security_findings.py --severity critical high
    python3 scripts/aws_security_findings.py --format json --region us-east-1
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from collections import Counter

import boto3
from botocore.exceptions import BotoCoreError, ClientError

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
log = logging.getLogger("security-findings")

SEVERITIES = ["CRITICAL", "HIGH", "MEDIUM", "LOW", "INFORMATIONAL"]


def fetch_findings(session, region: str, severities: list[str]) -> list[dict]:
    client = session.client("securityhub", region_name=region)
    findings: list[dict] = []
    paginator = client.get_paginator("get_findings")
    filt = {
        "RecordState": [{"Value": "ACTIVE", "Comparison": "EQUALS"}],
        "WorkflowStatus": [{"Value": "NEW", "Comparison": "EQUALS"}],
    }
    if severities:
        filt["SeverityLabel"] = [
            {"Value": s, "Comparison": "EQUALS"} for s in severities
        ]
    try:
        for page in paginator.paginate(Filters=filt):
            findings.extend(page.get("Findings", []))
    except ClientError as exc:
        code = exc.response.get("Error", {}).get("Code", "")
        if code in {"InvalidAccessException", "AccessDeniedException"}:
            log.error("Security Hub access denied — enable Security Hub "
                      "or grant securityhub:GetFindings")
        else:
            log.error("Security Hub error: %s", exc)
        sys.exit(1)
    return findings


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--severity", nargs="+", choices=SEVERITIES,
                    default=["CRITICAL", "HIGH", "MEDIUM"])
    ap.add_argument("--region", default=None)
    ap.add_argument("--format", choices=["table", "json"], default="table")
    args = ap.parse_args()

    session = boto3.Session(region_name=args.region)
    findings = fetch_findings(session, args.region or
                              session.region_name or "us-east-1",
                              [s.lower() for s in args.severity])

    if args.format == "json":
        print(json.dumps(findings, indent=2, default=str))
        return 0

    if not findings:
        print("No active findings in selected severities.")
        return 0

    by_sev = Counter(f.get("Severity", {}).get("Label", "?") for f in findings)
    by_product = Counter(
        f.get("ProductName") or f.get("ProductArn", "?").split("/")[-1]
        for f in findings
    )
    by_type = Counter(
        f.get("Resources", [{}])[0].get("Type", "?") for f in findings
    )

    print(f"{'SEVERITY':<14}{'COUNT':>6}")
    print("-" * 20)
    for sev in SEVERITIES:
        if by_sev.get(sev):
            print(f"{sev:<14}{by_sev[sev]:>6}")
    print(f"\n{'PRODUCT':<40}{'COUNT':>6}")
    print("-" * 46)
    for prod, n in by_product.most_common(10):
        print(f"{prod:<40}{n:>6}")
    print(f"\n{'RESOURCE TYPE':<40}{'COUNT':>6}")
    print("-" * 46)
    for rtype, n in by_type.most_common(10):
        print(f"{rtype:<40}{n:>6}")
    print(f"\nTotal: {len(findings)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
