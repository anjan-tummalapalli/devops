#!/usr/bin/env python3
"""notify_failure.py — send a CI/CD failure email via SMTP.

Standalone version of the notify-failure GitHub Action; usable locally or
from cron/other CI systems. Credentials come from env vars or a .env file:

    SMTP_SERVER, SMTP_PORT (default 587), SMTP_USERNAME, SMTP_PASSWORD,
    ALERT_EMAIL_TO

Usage:
    python3 scripts/notify_failure.py --repo owner/repo --branch main \
        --commit deadbeef --status "build=success deploy=failure" \
        --run-url https://github.com/owner/repo/actions/runs/123
"""

from __future__ import annotations

import argparse
import logging
import os
import smtplib
import sys
from email.message import EmailMessage
from pathlib import Path

log = logging.getLogger("notify-failure")


def load_dotenv(path: Path = Path(".env")) -> None:
    """Minimal .env loader — sets vars only if not already in environ."""
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def build_body(args: argparse.Namespace) -> str:
    lines = [
        "A build or deployment job failed.",
        "",
        f"Repository : {args.repo}",
        f"Branch     : {args.branch}",
        f"Commit     : {args.commit}",
        f"Actor      : {args.actor or 'unknown'}",
        f"Run URL    : {args.run_url or 'n/a'}",
        "",
        "Job Statuses:",
    ]
    for item in args.status:
        job, _, result = item.partition("=")
        lines.append(f"- {job}: {result or 'unknown'}")
    return "\n".join(lines)


def send_mail(args: argparse.Namespace) -> None:
    server = os.environ.get("SMTP_SERVER")
    username = os.environ.get("SMTP_USERNAME")
    password = os.environ.get("SMTP_PASSWORD")
    to_addr = args.to or os.environ.get("ALERT_EMAIL_TO")
    port = int(os.environ.get("SMTP_PORT", "587"))

    missing = [
        k
        for k, v in {
            "SMTP_SERVER": server,
            "SMTP_USERNAME": username,
            "SMTP_PASSWORD": password,
            "ALERT_EMAIL_TO/to": to_addr,
        }.items()
        if not v
    ]
    if missing:
        log.error("Missing required config: %s", ", ".join(missing))
        sys.exit(2)

    msg = EmailMessage()
    msg["Subject"] = (
        args.subject or f"CI/CD Pipeline Failed: {args.repo} ({args.branch})"
    )
    msg["From"] = f"GitHub Actions <{username}>"
    msg["To"] = to_addr
    msg.set_content(build_body(args))

    with smtplib.SMTP(server, port, timeout=30) as smtp:
        smtp.starttls()
        smtp.login(username, password)
        smtp.send_message(msg)
    log.info("Failure notification sent to %s", to_addr)


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    load_dotenv()

    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--repo", required=True)
    p.add_argument("--branch", required=True)
    p.add_argument("--commit", required=True)
    p.add_argument("--actor", default="")
    p.add_argument("--run-url", default="")
    p.add_argument("--to", default="", help="override ALERT_EMAIL_TO")
    p.add_argument("--subject", default="")
    p.add_argument(
        "--status",
        action="append",
        default=[],
        help="job=result pair, repeatable (e.g. --status build=success)",
    )
    args = p.parse_args()

    send_mail(args)
    return 0


if __name__ == "__main__":
    sys.exit(main())
