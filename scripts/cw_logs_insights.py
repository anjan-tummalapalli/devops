#!/usr/bin/env python3
"""cw_logs_insights.py — run CloudWatch Logs Insights queries.

SRE log-analysis helper: starts a Logs Insights query, polls until complete,
and renders results as a table or JSON.

Usage:
    python3 scripts/cw_logs_insights.py \
        --log-group /aws/lambda/my-function \
        --query 'fields @timestamp, @message | filter @message like /ERROR/ \
            | sort @timestamp desc | limit 20' \
        --hours 24

    # multiple groups + JSON output
    python3 scripts/cw_logs_insights.py --log-group /app/logs /var/log/nginx \
        --query 'stats count(*) by bin(5m)' --hours 6 --format json
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
import time

import boto3
from botocore.exceptions import BotoCoreError, ClientError, NoCredentialsError

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
log = logging.getLogger("cw-insights")

POLL_INTERVAL = 2
MAX_WAIT = 120  # seconds


def run_query(
    logs, log_groups: list[str], query: str, hours: int
) -> list[dict]:
    end = int(time.time())
    start = end - hours * 3600
    resp = logs.start_query(
        logGroupNames=log_groups,
        startTime=start,
        endTime=end,
        queryString=query,
    )
    qid = resp["queryId"]
    log.info("Started query %s — polling...", qid)

    deadline = time.time() + MAX_WAIT
    while time.time() < deadline:
        status = logs.get_query_results(queryId=qid)
        state = status["status"]
        if state in ("Complete", "Failed", "Cancelled", "Timeout"):
            break
        time.sleep(POLL_INTERVAL)
    else:
        log.error("Query did not complete within %ds", MAX_WAIT)
        return []

    if state != "Complete":
        log.error("Query ended with status: %s", state)
        return []

    results = status.get("results", [])
    log.info("Query complete: %d row(s)", len(results))
    return [{f["field"]: f["value"] for f in row} for row in results]


def print_table(rows: list[dict]) -> None:
    if not rows:
        print("No results.")
        return
    fields = list(rows[0].keys())
    widths = {
        f: max(len(f), *(len(str(r.get(f, ""))) for r in rows[:50]))
        for f in fields
    }
    print("  ".join(f"{f:<{widths[f]}}" for f in fields))
    print("-" * (sum(widths.values()) + 2 * len(fields)))
    for row in rows[:50]:
        print("  ".join(f"{str(row.get(f, '')):<{widths[f]}}" for f in fields))
    if len(rows) > 50:
        print(f"... {len(rows) - 50} more row(s) truncated")


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--log-group",
        nargs="+",
        required=True,
        help="one or more CloudWatch log group names",
    )
    p.add_argument("--query", required=True, help="Logs Insights query string")
    p.add_argument(
        "--hours",
        type=int,
        default=24,
        help="lookback window in hours (default 24)",
    )
    p.add_argument("--region", default=None)
    p.add_argument("--format", choices=["table", "json"], default="table")
    args = p.parse_args()

    session = boto3.session.Session(region_name=args.region)
    logs = session.client("logs")

    try:
        rows = run_query(logs, args.log_group, args.query, args.hours)
    except (ClientError, BotoCoreError) as exc:
        log.error("Logs Insights failed: %s", exc)
        return 1

    if args.format == "json":
        print(json.dumps(rows, indent=2, default=str))
    else:
        print_table(rows)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except NoCredentialsError:
        log.error("No AWS credentials found")
        sys.exit(2)
