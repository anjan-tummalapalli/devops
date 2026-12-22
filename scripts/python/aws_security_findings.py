#!/usr/bin/env python3
"""aws_security_findings.py — summarize AWS security findings.

Aggregates findings from Security Hub, GuardDuty, Inspector, and/or
Trusted Advisor by severity, source, product, and resource type.
Read-only; uses the default AWS credential chain.

Usage:
    python3 scripts/aws_security_findings.py
    python3 scripts/aws_security_findings.py --sources guardduty inspector
    python3 scripts/aws_security_findings.py --severity critical high
    python3 scripts/aws_security_findings.py --format json --region us-east-1

Notes:
  * Security Hub must be enabled in the region for that source.
  * Trusted Advisor check results require a Business/Enterprise
    support plan; the source is skipped with a warning otherwise.
  * GuardDuty numeric severities are mapped: >=9 CRITICAL, >=7 HIGH,
    >=4 MEDIUM, else LOW.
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
SOURCES = ["securityhub", "guardduty", "inspector", "trusted-advisor"]


def _err_hint(exc: ClientError, service: str) -> None:
    code = exc.response.get("Error", {}).get("Code", "")
    if code in {"InvalidAccessException", "AccessDeniedException",
                "AccessDenied"}:
        log.error("%s access denied — check IAM permissions", service)
    else:
        log.error("%s error: %s", service, exc)


def _gd_severity(score: float) -> str:
    if score >= 9:
        return "CRITICAL"
    if score >= 7:
        return "HIGH"
    if score >= 4:
        return "MEDIUM"
    return "LOW"


def _norm(source: str, fid: str, severity: str, title: str,
          resource: str, product: str = "") -> dict:
    return {
        "source": source,
        "id": fid,
        "severity": severity.upper(),
        "title": title,
        "resource": resource,
        "product": product or source,
    }


def fetch_securityhub(session, region: str,
                      severities: list[str]) -> list[dict]:
    client = session.client("securityhub", region_name=region)
    paginator = client.get_paginator("get_findings")
    filt = {
        "RecordState": [{"Value": "ACTIVE", "Comparison": "EQUALS"}],
        "WorkflowStatus": [{"Value": "NEW", "Comparison": "EQUALS"}],
    }
    if severities:
        filt["SeverityLabel"] = [
            {"Value": s.upper(), "Comparison": "EQUALS"}
            for s in severities
        ]
    raw = []
    try:
        for page in paginator.paginate(Filters=filt):
            raw.extend(page.get("Findings", []))
    except (ClientError, BotoCoreError) as exc:
        _err_hint(exc, "Security Hub")
        return []
    out = []
    for f in raw:
        sev = f.get("Severity", {}).get("Label", "INFORMATIONAL")
        res = f.get("Resources", [{}])[0]
        out.append(_norm(
            "securityhub",
            f.get("Id", "?"),
            sev,
            f.get("Title") or f.get("Description", "?"),
            res.get("Id") or res.get("Type", "?"),
            f.get("ProductName")
            or f.get("ProductArn", "").split("/")[-1],
        ))
    return out


def fetch_guardduty(session, region: str) -> list[dict]:
    client = session.client("guardduty", region_name=region)
    try:
        detector_ids = client.list_detectors().get("DetectorIds", [])
    except (ClientError, BotoCoreError) as exc:
        _err_hint(exc, "GuardDuty")
        return []
    out = []
    for det in detector_ids:
        try:
            ids = client.list_findings(
                DetectorId=det, SortCriteria={"AttributeName": "severity",
                                              "OrderBy": "DESC"}
            ).get("FindingIds", [])
            for i in range(0, len(ids), 50):
                batch = ids[i:i + 50]
                resp = client.get_findings(
                    DetectorId=det, FindingIds=batch
                )
                for f in resp.get("Findings", []):
                    out.append(_norm(
                        "guardduty",
                        f.get("Id", "?"),
                        _gd_severity(f.get("Severity", 0)),
                        f.get("Title", "?"),
                        f.get("Resource", {}).get("ResourceType", "?"),
                        "GuardDuty",
                    ))
        except (ClientError, BotoCoreError) as exc:
            _err_hint(exc, "GuardDuty")
    return out


def fetch_inspector(session, region: str) -> list[dict]:
    client = session.client("inspector2", region_name=region)
    out = []
    try:
        paginator = client.get_paginator("list_findings")
        for page in paginator.paginate():
            for f in page.get("findings", []):
                res = f.get("resources", [{}])[0]
                out.append(_norm(
                    "inspector",
                    f.get("findingArn", "?").split("/")[-1],
                    f.get("severity", "INFORMATIONAL"),
                    f.get("title", "?"),
                    res.get("id", "?"),
                    "Inspector",
                ))
    except (ClientError, BotoCoreError) as exc:
        _err_hint(exc, "Inspector")
    return out


def fetch_trusted_advisor(session, region: str) -> list[dict]:
    client = session.client("support", region_name="us-east-1")
    out = []
    try:
        checks = client.describe_trusted_advisor_checks(
            language="en"
        ).get("checks", [])
        for c in checks:
            cid = c["id"]
            try:
                result = client.describe_trusted_advisor_check_result(
                    checkId=cid
                )
            except (ClientError, BotoCoreError):
                continue
            status = result.get("status", "ok")
            if status == "ok":
                continue
            out.append(_norm(
                "trusted-advisor",
                cid,
                "HIGH" if status == "error" else "MEDIUM",
                f"{c.get('name', cid)} ({c.get('category', '?')})",
                c.get("category", "?"),
                "TrustedAdvisor",
            ))
    except (ClientError, BotoCoreError) as exc:
        _err_hint(exc, "Trusted Advisor")
        log.warning("Trusted Advisor needs a Business/Enterprise "
                    "support plan — source skipped")
    return out


FETCHERS = {
    "securityhub": fetch_securityhub,
    "guardduty": fetch_guardduty,
    "inspector": fetch_inspector,
    "trusted-advisor": fetch_trusted_advisor,
}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--sources", nargs="+", choices=SOURCES,
                    default=["securityhub"])
    ap.add_argument("--severity", nargs="+", choices=SEVERITIES,
                    default=["CRITICAL", "HIGH", "MEDIUM"])
    ap.add_argument("--region", default=None)
    ap.add_argument("--format", choices=["table", "json"],
                    default="table")
    args = ap.parse_args()

    session = boto3.Session(region_name=args.region)
    region = args.region or session.region_name or "us-east-1"
    wanted = {s.lower() for s in args.severity}

    findings: list[dict] = []
    for src in args.sources:
        if src == "securityhub":
            got = FETCHERS[src](session, region,
                                [s.lower() for s in args.severity])
        elif src == "trusted-advisor":
            got = FETCHERS[src](session, region)
        else:
            got = FETCHERS[src](session, region)
        findings.extend(
            f for f in got if f["severity"] in wanted
        )

    if args.format == "json":
        print(json.dumps(findings, indent=2, default=str))
        return 0

    if not findings:
        print("No findings in selected severities/sources.")
        return 0

    by_sev = Counter(f["severity"] for f in findings)
    by_source = Counter(f["source"] for f in findings)
    by_product = Counter(f["product"] for f in findings)
    by_type = Counter(f["resource"] for f in findings)

    print(f"{'SEVERITY':<14}{'COUNT':>6}")
    print("-" * 20)
    for sev in SEVERITIES:
        if by_sev.get(sev):
            print(f"{sev:<14}{by_sev[sev]:>6}")
    print(f"\n{'SOURCE':<20}{'COUNT':>6}")
    print("-" * 26)
    for src, n in by_source.most_common():
        print(f"{src:<20}{n:>6}")
    print(f"\n{'PRODUCT':<40}{'COUNT':>6}")
    print("-" * 46)
    for prod, n in by_product.most_common(10):
        print(f"{prod:<40}{n:>6}")
    print(f"\n{'RESOURCE':<40}{'COUNT':>6}")
    print("-" * 46)
    for rtype, n in by_type.most_common(10):
        print(f"{rtype:<40}{n:>6}")
    print(f"\nTotal: {len(findings)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
