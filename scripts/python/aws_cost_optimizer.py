#!/usr/bin/env python3
"""aws_cost_optimizer.py — AWS cost-waste findings via boto3.

Checks (all read-only):
  * EC2 instances with low CPU utilization (<5% avg over --days)
  * Stopped EC2 instances (still bill EBS + any Elastic IPs)
  * EKS clusters with low CPU utilization or oversized node groups
  * gp2 EBS volumes (gp3 is ~20% cheaper for same performance)
  * Unattached EBS volumes
  * Unassociated Elastic IPs (billed when unattached)
  * Old EBS snapshots (> --snapshot-days)
  * RDS instances with low CPU or stopped status
  * Lambda functions with zero invocations in --days
  * S3 buckets with incomplete multipart uploads (billed storage)
  * CloudWatch log groups with no retention set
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

CHECKS = [
    "ec2-cpu",
    "ec2-stopped",
    "eks",
    "gp2",
    "ebs",
    "eip",
    "snapshots",
    "rds",
    "lambda",
    "s3-mpu",
    "log-retention",
    "rightsizing",
]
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


def check_ec2_stopped(session) -> list[dict]:
    """Flag stopped instances — compute stops billing but EBS/IPs don't."""
    ec2 = session.client("ec2")
    reservations = _safe(
        lambda: ec2.describe_instances(
            Filters=[
                {"Name": "instance-state-name", "Values": ["stopped"]}
            ]
        ).get("Reservations", []),
        [],
    )
    instances = [i for r in reservations for i in r.get("Instances", [])]
    return [
        {
            "id": i["InstanceId"],
            "type": i["InstanceType"],
            "launch": str(i.get("LaunchTime", "?"))[:10],
            "recommendation": (
                "Stopped instances still bill EBS + EIPs — "
                "snapshot and terminate if unused"
            ),
        }
        for i in instances
    ]


def check_eks(session, days: int) -> list[dict]:
    """Flag EKS clusters with low CPU or oversized node groups."""
    eks = session.client("eks")
    cw = session.client("cloudwatch")
    clusters = _safe(lambda: eks.list_clusters().get("clusters", []), [])

    end = dt.datetime.now(dt.timezone.utc)
    start = end - dt.timedelta(days=days)
    findings = []
    for name in clusters:
        detail = _safe(lambda n=name: eks.describe_cluster(name=n), {})
        cluster = detail.get("cluster", {})
        status = cluster.get("status", "?")
        nodegroups = _safe(
            lambda n=name: eks.list_nodegroups(clusterName=n).get(
                "nodegroups", []
            ),
            [],
        )
        nodes = 0
        for ng in nodegroups:
            d = _safe(
                lambda n=name, g=ng: eks.describe_nodegroup(
                    clusterName=n, nodegroupName=g
                ),
                {},
            )
            spec = d.get("nodegroup", {}).get("scalingConfig", {})
            nodes += spec.get("desiredSize", 0)

        stats = _safe(
            lambda n=name: cw.get_metric_statistics(
                Namespace="AWS/EKS",
                MetricName="cluster_cpu_utilization",
                Dimensions=[{"Name": "ClusterName", "Value": n}],
                StartTime=start,
                EndTime=end,
                Period=3600,
                Statistics=["Average"],
            ).get("Datapoints", []),
            [],
        )
        avg = (
            round(sum(s["Average"] for s in stats) / len(stats), 2)
            if stats
            else None
        )

        if status != "ACTIVE":
            rec = "Cluster not ACTIVE — investigate or delete"
        elif avg is not None and avg < CPU_THRESHOLD:
            rec = (
                f"Avg CPU {avg}% < {CPU_THRESHOLD}% with {nodes} "
                "nodes — consider consolidating node groups or "
                "enabling cluster autoscaler"
            )
        else:
            continue
        findings.append(
            {
                "id": name,
                "status": status,
                "version": cluster.get("version", "?"),
                "nodes": nodes,
                "avg_cpu_pct": avg if avg is not None else "no-data",
                "recommendation": rec,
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


def check_gp2(session) -> list[dict]:
    """Flag gp2 volumes — gp3 offers ~20% savings at equal performance."""
    ec2 = session.client("ec2")
    vols = _safe(
        lambda: ec2.describe_volumes(
            Filters=[{"Name": "volume-type", "Values": ["gp2"]}]
        ).get("Volumes", []),
        [],
    )
    return [
        {
            "id": v["VolumeId"],
            "size_gb": v["Size"],
            "state": v["State"],
            "recommendation": (
                "Migrate to gp3 (~20% cheaper, 3000 IOPS baseline)"
            ),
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


def check_rds(session, days: int) -> list[dict]:
    """Flag RDS instances that are stopped or have low avg CPU."""
    rds = session.client("rds")
    cw = session.client("cloudwatch")
    dbs = _safe(
        lambda: rds.describe_db_instances().get("DBInstances", []), []
    )

    end = dt.datetime.now(dt.timezone.utc)
    start = end - dt.timedelta(days=days)
    findings = []
    for db in dbs:
        name = db["DBInstanceIdentifier"]
        status = db.get("DBInstanceStatus", "?")
        if status == "stopped":
            findings.append(
                {
                    "id": name,
                    "class": db.get("DBInstanceClass", "?"),
                    "status": status,
                    "recommendation": (
                        "Stopped >7 days still bills storage — "
                        "snapshot and delete, or restart"
                    ),
                }
            )
            continue
        stats = _safe(
            lambda n=name: cw.get_metric_statistics(
                Namespace="AWS/RDS",
                MetricName="CPUUtilization",
                Dimensions=[{"Name": "DBInstanceIdentifier", "Value": n}],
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
                    "id": name,
                    "class": db.get("DBInstanceClass", "?"),
                    "avg_cpu_pct": round(avg, 2),
                    "recommendation": "Consider stopping or rightsizing",
                }
            )
    return findings


def check_lambda(session, days: int) -> list[dict]:
    """Flag Lambda functions with zero invocations over --days."""
    lam = session.client("lambda")
    cw = session.client("cloudwatch")

    functions = []
    try:
        marker = None
        while True:
            kwargs = {"Marker": marker} if marker else {}
            resp = lam.list_functions(**kwargs)
            functions.extend(resp.get("Functions", []))
            marker = resp.get("NextMarker")
            if not marker:
                break
    except (ClientError, BotoCoreError) as exc:
        log.warning("lambda list_functions failed: %s", exc)
        return []

    end = dt.datetime.now(dt.timezone.utc)
    start = end - dt.timedelta(days=days)
    findings = []
    for fn in functions:
        name = fn["FunctionName"]
        stats = _safe(
            lambda n=name: cw.get_metric_statistics(
                Namespace="AWS/Lambda",
                MetricName="Invocations",
                Dimensions=[{"Name": "FunctionName", "Value": n}],
                StartTime=start,
                EndTime=end,
                Period=86400,
                Statistics=["Sum"],
            ).get("Datapoints", []),
            [],
        )
        total = sum(d["Sum"] for d in stats)
        if total == 0:
            findings.append(
                {
                    "id": name,
                    "runtime": fn.get("Runtime", "?"),
                    "memory_mb": fn.get("MemorySize", "?"),
                    "recommendation": (
                        "Zero invocations in "
                        f"{days}d — delete or archive"
                    ),
                }
            )
    return findings


def check_s3_mpu(session) -> list[dict]:
    """Flag incomplete multipart uploads (parts billed as storage)."""
    s3 = session.client("s3")
    buckets = _safe(lambda: s3.list_buckets().get("Buckets", []), [])
    findings = []
    for b in buckets:
        name = b["Name"]
        resp = _safe(lambda n=name: s3.list_multipart_uploads(Bucket=n), {})
        for up in resp.get("Uploads", []):
            findings.append(
                {
                    "bucket": name,
                    "key": up["Key"],
                    "initiated": str(up.get("Initiated", "?"))[:10],
                    "recommendation": (
                        "Abort multipart upload — parts billed as storage"
                    ),
                }
            )
    return findings


def check_log_retention(session) -> list[dict]:
    """Flag CloudWatch log groups with no retention (never expire)."""
    logs = session.client("logs")
    groups = []
    try:
        marker = None
        while True:
            kwargs = {"limit": 50}
            if marker:
                kwargs["nextToken"] = marker
            resp = logs.describe_log_groups(**kwargs)
            groups.extend(resp.get("logGroups", []))
            marker = resp.get("nextToken")
            if not marker:
                break
    except (ClientError, BotoCoreError) as exc:
        log.warning("logs describe_log_groups failed: %s", exc)
        return []

    return [
        {
            "id": g["logGroupName"],
            "stored_mb": round(g.get("storedBytes", 0) / 1e6, 1),
            "retention_days": g.get("retentionInDays", "never"),
            "recommendation": (
                "Set retentionInDays — unbounded logs grow forever"
            ),
        }
        for g in groups
        if not g.get("retentionInDays")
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
    "ec2-stopped": lambda s, d, sd: check_ec2_stopped(s),
    "eks": lambda s, d, sd: check_eks(s, d),
    "gp2": lambda s, d, sd: check_gp2(s),
    "ebs": lambda s, d, sd: check_ebs(s),
    "eip": lambda s, d, sd: check_eip(s),
    "snapshots": lambda s, d, sd: check_snapshots(s, sd),
    "rds": lambda s, d, sd: check_rds(s, d),
    "lambda": lambda s, d, sd: check_lambda(s, d),
    "s3-mpu": lambda s, d, sd: check_s3_mpu(s),
    "log-retention": lambda s, d, sd: check_log_retention(s),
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
