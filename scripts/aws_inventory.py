#!/usr/bin/env python3
"""aws_inventory.py — inventory AWS resources across services via boto3.

Reports counts and key attributes for EC2, ECS, EKS, Lambda, RDS, S3.
Read-only; requires credentials via env vars, ~/.aws, or instance role.

Usage:
    python3 scripts/aws_inventory.py                      # all services, table
    python3 scripts/aws_inventory.py --service ec2 rds    # subset
    python3 scripts/aws_inventory.py --format json        # machine-readable
    python3 scripts/aws_inventory.py --region us-west-2
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from collections import Counter

import boto3
from botocore.exceptions import BotoCoreError, ClientError, NoCredentialsError

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
log = logging.getLogger("aws-inventory")

SERVICES = ["ec2", "ecs", "eks", "lambda", "rds", "s3"]


def _safe(call, default=None):
    """Run a boto3 call, returning default on auth/region errors."""
    try:
        return call()
    except (ClientError, BotoCoreError) as exc:
        log.warning("boto3 call failed: %s", exc)
        return default


def collect(session, service: str) -> dict:
    """Return {service: {count, items:[...], notes}} for one service."""
    out: dict = {"count": 0, "items": [], "notes": []}
    try:
        if service == "ec2":
            ec2 = session.client("ec2")
            reservations = _safe(
                lambda: ec2.describe_instances(
                    Filters=[
                        {
                            "Name": "instance-state-name",
                            "Values": [
                                "pending",
                                "running",
                                "stopping",
                                "stopped",
                            ],
                        }
                    ]
                ).get("Reservations", []),
                [],
            )
            inst = [i for r in reservations for i in r.get("Instances", [])]
            states = Counter(i["State"]["Name"] for i in inst)
            out["count"] = len(inst)
            out["notes"] = [f"{k}={v}" for k, v in states.most_common()]
            out["items"] = [
                {
                    "id": i["InstanceId"],
                    "type": i["InstanceType"],
                    "state": i["State"]["Name"],
                    "name": next(
                        (
                            t["Value"]
                            for t in i.get("Tags", [])
                            if t["Key"] == "Name"
                        ),
                        "-",
                    ),
                }
                for i in inst[:50]
            ]
        elif service == "ecs":
            ecs = session.client("ecs")
            clusters = _safe(
                lambda: ecs.list_clusters().get("clusterArns", []), []
            )
            total = 0
            for arn in clusters:
                svcs = _safe(
                    lambda a=arn: ecs.list_services(cluster=a).get(
                        "serviceArns", []
                    ),
                    [],
                )
                total += len(svcs)
            out["count"] = total
            out["notes"] = [f"{len(clusters)} cluster(s)"]
        elif service == "eks":
            eks = session.client("eks")
            clusters = _safe(
                lambda: eks.list_clusters().get("clusters", []), []
            )
            out["count"] = len(clusters)
            out["items"] = clusters
        elif service == "lambda":
            lam = session.client("lambda")
            fns = _safe(lambda: lam.list_functions().get("Functions", []), [])
            out["count"] = len(fns)
            out["items"] = [
                {
                    "name": f["FunctionName"],
                    "runtime": f.get("Runtime", "-"),
                    "memory": f.get("MemorySize", "-"),
                }
                for f in fns[:50]
            ]
        elif service == "rds":
            rds = session.client("rds")
            dbs = _safe(
                lambda: rds.describe_db_instances().get("DBInstances", []), []
            )
            out["count"] = len(dbs)
            out["items"] = [
                {
                    "id": d["DBInstanceIdentifier"],
                    "engine": d["Engine"],
                    "class": d["DBInstanceClass"],
                    "status": d["DBInstanceStatus"],
                }
                for d in dbs
            ]
        elif service == "s3":
            s3 = session.client("s3")
            buckets = _safe(
                lambda: [
                    b["Name"] for b in s3.list_buckets().get("Buckets", [])
                ],
                [],
            )
            out["count"] = len(buckets)
            out["items"] = [{"bucket": b} for b in buckets[:100]]
    except NoCredentialsError:
        log.error("No AWS credentials found — configure env vars or ~/.aws")
        raise
    return out


def print_table(results: dict) -> None:
    print(f"\n{'SERVICE':<10} {'COUNT':>6}  NOTES / ITEMS")
    print("-" * 70)
    for svc, data in results.items():
        notes = ", ".join(data["notes"]) or "; ".join(
            str(i) for i in data["items"][:3]
        )
        print(f"{svc.upper():<10} {data['count']:>6}  {notes[:60]}")


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--service", nargs="+", choices=SERVICES, default=SERVICES)
    p.add_argument("--region", default=None)
    p.add_argument("--format", choices=["table", "json"], default="table")
    args = p.parse_args()

    session = boto3.session.Session(region_name=args.region)
    results = {svc: collect(session, svc) for svc in args.service}

    if args.format == "json":
        print(json.dumps(results, indent=2, default=str))
    else:
        print_table(results)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except NoCredentialsError:
        sys.exit(2)
