#!/usr/bin/env python3
"""aws_cost_optimizer.py — AWS cost-waste findings via boto3.

Checks (all read-only):
  * EC2 instances with low CPU utilization (<5% avg over --days)
  * Unattached EBS volumes
  * Unassociated Elastic IPs (billed when unattached)
  * Old EBS snapshots (> --snapshot-days)
  * Cost Explorer rightsizing recommendations (if CE access exists)

Usage:
    python3 scripts/aws_cost_optimizer.py                    # all checks
    python3 scripts/aws_cost_optimizer.py --checks ebs eip   # subset
    python3 scripts/aws_cost_optimizer.py --format json --days 14
    python3 scripts/aws_cost_optimizer.py --region us-west-2
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import logging
import sys

import boto3
from botocore.exceptions import BotoCoreError, ClientError, NoCredentialsError

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
log = logging.getLogger("cost-opt")

CHECKS = ["ec2-cpu", "ebs", "eip", "snapshots", "rightsizing"]
CPU_THRESHOLD = 5.0  # percent average CPU to flag as underutilized


def _safe(call, default=None):
    try:
        return call()
    except (ClientError, BotoCoreError) as exc:
        log.warning("AWS call failed: %s", exc)
        return default


def check_ec2_cpu(session, days: int) -> list[dict]:
    """Flag running instances whose avg CPU < threshold over N days."""
    ec2 = session.client("ec2")
    cw = session.client("cloudwatch")
    reservations = _safe(
        lambda: ec2.describe_instances(
            Filters=[{"Name": "instance-state-name", "Values": ["running"]}]
        ).get("Reservations", []),
        [],
    )
    instances = [i for r in reservations for i in r.get("Instances", [])]

    end = dt.datetime.now(dt.timezone.utc)
    start = end - dt.timedelta(days=days)
    findings = []
    for inst in instances:
        iid = inst["InstanceId"]
        stats = _safe(
            lambda i=iid: cw.get_metric_statistics(
                Namespace="AWS/EC2",
                MetricName="CPUUtilization",
                Dimensions=[{"Name": "InstanceId", "Value": i}],
                StartTime=start,
                EndTime=end,
                Period=3600,
                Statistics=["Average"],
            ).get("Datapoints", []),
            [],
        )
        if not stats:
            continue
        avg = sum(d["Average"] for d in stats) / len(stats)
        if avg < CPU_THRESHOLD:
            findings.append(
                {
                    "id": iid,
                    "type": inst["InstanceType"],
                    "avg_cpu_pct": round(avg, 2),
                    "recommendation": "Consider stopping or rightsizing",
                }
            )
    return findings


def check_ebs(session) -> list[dict]:
    ec2 = session.client("ec2")
    vols = _safe(
        lambda: ec2.describe_volumes(
            Filters=[{"Name": "status", "Values": ["available"]}]
        ).get("Volumes", []),
        [],
    )
    return [
        {
            "id": v["VolumeId"],
            "size_gb": v["Size"],
            "type": v["VolumeType"],
            "recommendation": "Delete or attach — billed per GB-month",
        }
        for v in vols
    ]


def check_eip(session) -> list[dict]:
    ec2 = session.client("ec2")
    addrs = _safe(lambda: ec2.describe_addresses().get("Addresses", []), [])
    return [
        {
            "ip": a.get("PublicIp", "-"),
            "alloc": a["AllocationId"],
            "recommendation": "Release — unassociated EIPs are billed",
        }
        for a in addrs
        if not a.get("AssociationId")
    ]


def check_snapshots(session, days: int) -> list[dict]:
    ec2 = session.client("ec2")
    cutoff = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=days)
    snaps = _safe(
        lambda: ec2.describe_snapshots(OwnerIds=["self"]).get("Snapshots", []),
        [],
    )
    return [
        {
            "id": s["SnapshotId"],
            "size_gb": s["VolumeSize"],
            "started": str(s["StartTime"])[:10],
            "recommendation": "Delete or move to Glacier archive",
        }
        for s in snaps
        if s["StartTime"] < cutoff
    ]


def check_rightsizing(session) -> list[dict]:
    ce = session.client("ce")
    resp = _safe(
        lambda: ce.get_rightsizing_recommendation(Service="AmazonEC2").get(
            "RightsizingRecommendations", []
        ),
        [],
    )
    return [
        {
            "id": r.get("ResourceId", "?"),
            "current": r.get("CurrentInstanceType", "?"),
            "target": r.get("TargetInstanceType", "?"),
            "savings": r.get(
                "EstimatedMonthlySavings", r.get("EstimatedMonthlyCost", "?")
            ),
            "recommendation": "Rightsize per CE recommendation",
        }
        for r in (resp or [])[:25]
    ]


CHECK_FUNCS = {
    "ec2-cpu": lambda s, d, sd: check_ec2_cpu(s, d),
    "ebs": lambda s, d, sd: check_ebs(s),
    "eip": lambda s, d, sd: check_eip(s),
    "snapshots": lambda s, d, sd: check_snapshots(s, sd),
    "rightsizing": lambda s, d, sd: check_rightsizing(s),
}


def print_report(results: dict) -> None:
    total = 0
    for name, findings in results.items():
        total += len(findings)
        print(f"\n== {name}: {len(findings)} finding(s) ==")
        for f in findings[:15]:
            detail = "; ".join(
                f"{k}={v}" for k, v in f.items() if k != "recommendation"
            )
            print(f"  {detail}")
            print(f"    -> {f['recommendation']}")
        if len(findings) > 15:
            print(f"  ... {len(findings) - 15} more")
    print(f"\nTotal findings: {total}")


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--checks", nargs="+", choices=CHECKS, default=CHECKS)
    p.add_argument("--region", default=None)
    p.add_argument(
        "--days", type=int, default=7, help="CPU lookback days (default 7)"
    )
    p.add_argument("--snapshot-days", type=int, default=90)
    p.add_argument("--format", choices=["table", "json"], default="table")
    args = p.parse_args()

    session = boto3.session.Session(region_name=args.region)
    results = {
        name: CHECK_FUNCS[name](session, args.days, args.snapshot_days)
        for name in args.checks
    }

    if args.format == "json":
        print(json.dumps(results, indent=2, default=str))
    else:
        print_report(results)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except NoCredentialsError:
        log.error("No AWS credentials found")
        sys.exit(2)
