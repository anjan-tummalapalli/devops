#!/usr/bin/env python3
"""cloudwatch_alarms.py — list CloudWatch alarms by state; optionally notify.

SRE triage helper: shows which alarms are in ALARM / INSUFFICIENT_DATA and
can publish a summary to an SNS topic for alerting integrations.

Usage:
    python3 scripts/cloudwatch_alarms.py                    # all states
    python3 scripts/cloudwatch_alarms.py --state ALARM      # only firing
    python3 scripts/cloudwatch_alarms.py --state ALARM \
        --sns-topic arn:aws:sns:...
    python3 scripts/cloudwatch_alarms.py --region us-west-2
"""

from __future__ import annotations

import argparse
import json
import logging
import sys

import boto3
from botocore.exceptions import BotoCoreError, ClientError, NoCredentialsError

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
log = logging.getLogger("cw-alarms")

STATES = ["OK", "ALARM", "INSUFFICIENT_DATA"]


def describe_alarms(cw, state: str | None) -> list[dict]:
    kwargs = {"StateValue": state} if state else {}
    alarms: list[dict] = []
    paginator = cw.get_paginator("describe_alarms")
    for page in paginator.paginate(**kwargs):
        alarms.extend(page.get("MetricAlarms", []))
        alarms.extend(page.get("CompositeAlarms", []))
    return alarms


def print_table(alarms: list[dict]) -> None:
    if not alarms:
        print("No alarms found.")
        return
    print(f"\n{'ALARM':<45} {'STATE':<18} {'SINCE':<22} ACTION")
    print("-" * 110)
    for a in sorted(alarms, key=lambda x: x.get("StateUpdatedTimestamp", "")):
        name = a.get("AlarmName", "?")[:44]
        state = a.get("StateValue", "?")
        ts = a.get("StateUpdatedTimestamp", "")
        actions = ",".join(a.get("AlarmActions", [])[:1]) or "-"
        print(f"{name:<45} {state:<18} {str(ts):<22} {actions[:40]}")
    counts = {}
    for a in alarms:
        counts[a.get("StateValue", "?")] = (
            counts.get(a.get("StateValue", "?"), 0) + 1
        )
    print("-" * 110)
    print("Summary:", ", ".join(f"{k}={v}" for k, v in sorted(counts.items())))


def notify_sns(sns, topic_arn: str, alarms: list[dict]) -> None:
    firing = [a for a in alarms if a.get("StateValue") == "ALARM"]
    if not firing:
        log.info("No alarms in ALARM state — nothing to notify")
        return
    subject = f"CloudWatch: {len(firing)} alarm(s) firing"
    body_lines = [
        f"- {a['AlarmName']} (since {a.get('StateUpdatedTimestamp', '?')})"
        for a in firing
    ]
    try:
        sns.publish(
            TopicArn=topic_arn, Subject=subject, Message="\n".join(body_lines)
        )
        log.info("Published %d firing alarm(s) to %s", len(firing), topic_arn)
    except (ClientError, BotoCoreError) as exc:
        log.error("SNS publish failed: %s", exc)


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--state",
        choices=STATES,
        default=None,
        help="filter by alarm state (default: all)",
    )
    p.add_argument("--region", default=None)
    p.add_argument(
        "--sns-topic",
        default=None,
        help="SNS topic ARN to publish firing alarms to",
    )
    p.add_argument("--format", choices=["table", "json"], default="table")
    args = p.parse_args()

    session = boto3.session.Session(region_name=args.region)
    cw = session.client("cloudwatch")
    alarms = describe_alarms(cw, args.state)

    if args.format == "json":
        print(json.dumps(alarms, indent=2, default=str))
    else:
        print_table(alarms)

    if args.sns_topic:
        sns = session.client("sns")
        notify_sns(sns, args.sns_topic, alarms)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except NoCredentialsError:
        log.error("No AWS credentials found")
        sys.exit(2)
