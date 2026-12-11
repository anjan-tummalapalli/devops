#!/usr/bin/env python3
"""ec2_ssm_run.py — run shell commands on EC2 instances via SSM (boto3).

Python equivalent of scripts/ec2-deploy.sh's remote-exec step — useful for
ad-hoc ops: patching, log grabs, restarts, inventory commands.

Usage:
    python3 scripts/ec2_ssm_run.py --instance i-0123456789abcdef0 \
        --commands "uptime" "df -h" "systemctl status my-app"

    python3 scripts/ec2_ssm_run.py --instance i-xxx --script-file deploy.sh \
        --region us-east-1 --timeout 600
"""

from __future__ import annotations

import argparse
import logging
import sys
import time
from pathlib import Path

import boto3
from botocore.exceptions import BotoCoreError, ClientError, NoCredentialsError

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
log = logging.getLogger("ec2-ssm")

POLL_INTERVAL = 5


def wait_for_command(
    ssm, command_id: str, instance_id: str, timeout: int
) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            inv = ssm.get_command_invocation(
                CommandId=command_id, InstanceId=instance_id
            )
            status = inv["Status"]
            if status in ("Success", "Failed", "TimedOut", "Cancelled"):
                return inv
        except ClientError:
            pass  # invocation not yet registered
        time.sleep(POLL_INTERVAL)
    raise TimeoutError(f"SSM command {command_id} did not finish in {timeout}s")


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--instance",
        required=True,
        help="EC2 instance ID (comma-separated for several)",
    )
    p.add_argument(
        "--commands",
        nargs="*",
        default=[],
        help="shell commands to run sequentially",
    )
    p.add_argument(
        "--script-file",
        type=Path,
        default=None,
        help="file whose contents run as a single script",
    )
    p.add_argument("--region", default=None)
    p.add_argument(
        "--timeout",
        type=int,
        default=600,
        help="max seconds to wait per instance (default 600)",
    )
    args = p.parse_args()

    if args.script_file:
        commands = [args.script_file.read_text()]
    elif args.commands:
        commands = args.commands
    else:
        log.error("Provide --commands or --script-file")
        return 2

    instance_ids = [i.strip() for i in args.instance.split(",")]
    session = boto3.session.Session(region_name=args.region)
    ssm = session.client("ssm")

    for iid in instance_ids:
        try:
            resp = ssm.send_command(
                InstanceIds=[iid],
                DocumentName="AWS-RunShellScript",
                Parameters={"commands": commands},
                TimeoutSeconds=args.timeout,
                Comment="ec2_ssm_run.py",
            )
        except (ClientError, BotoCoreError) as exc:
            log.error("[%s] send_command failed: %s", iid, exc)
            return 1

        cmd_id = resp["Command"]["CommandId"]
        log.info("[%s] command %s sent — polling", iid, cmd_id)
        try:
            inv = wait_for_command(ssm, cmd_id, iid, args.timeout)
        except TimeoutError as exc:
            log.error("[%s] %s", iid, exc)
            return 1

        status = inv["Status"]
        print(f"\n===== {iid} : {status} =====")
        if inv.get("StandardOutputContent"):
            print(inv["StandardOutputContent"])
        if inv.get("StandardErrorContent"):
            print("--- stderr ---", file=sys.stderr)
            print(inv["StandardErrorContent"], file=sys.stderr)
        if status != "Success":
            return 1
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except NoCredentialsError:
        log.error("No AWS credentials found")
        sys.exit(2)
