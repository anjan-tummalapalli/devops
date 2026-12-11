#!/usr/bin/env python3
"""splunk_hec_shipper.py — ship JSON log files to Splunk HTTP Event Collector.

Reads newline-delimited JSON events from a file (or stdin) and posts them to
a Splunk HEC endpoint with retry + backoff. Useful for shipping app logs to
Splunk Cloud or a local Splunk instance.

Usage:
    python3 scripts/splunk_hec_shipper.py --file app.log \
        --hec-url https://splunk.example.com:8088 \
        --hec-token <token> --index main --sourcetype myapp:json

Env fallbacks: SPLUNK_HEC_URL, SPLUNK_HEC_TOKEN, SPLUNK_INDEX, SPLUNK_SOURCETYPE
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
log = logging.getLogger("splunk-hec")

BATCH_SIZE = 100  # events per HEC request
MAX_RETRIES = 4
BACKOFF_BASE = 2.0  # seconds; doubles each retry


def read_events(path: Path | None) -> list[dict]:
    """Parse newline-delimited JSON; skip blanks and non-JSON lines."""
    stream = sys.stdin if path is None else path.open()
    events = []
    with stream:
        for line in stream:
            line = line.strip()
            if not line:
                continue
            try:
                events.append(json.loads(line))
            except json.JSONDecodeError:
                log.warning("Skipping non-JSON line: %.80s", line)
    return events


def post_batch(
    hec_url: str, token: str, batch: list[dict], index: str, sourcetype: str
) -> bool:
    """POST one batch to /services/collector/event; True on success."""
    url = hec_url.rstrip("/") + "/services/collector/event"
    for attempt in range(1, MAX_RETRIES + 1):
        payload = json.dumps(
            {
                "time": time.time(),
                "index": index,
                "sourcetype": sourcetype,
                "event": batch,
            }
        ).encode()
        req = urllib.request.Request(
            url,
            data=payload,
            method="POST",
            headers={
                "Authorization": f"Splunk {token}",
                "Content-Type": "application/json",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                body = json.loads(resp.read().decode())
                if body.get("code") == 0:
                    return True
                log.warning("HEC rejected batch: %s", body)
        except (
            urllib.error.URLError,
            TimeoutError,
            json.JSONDecodeError,
        ) as exc:
            wait = BACKOFF_BASE**attempt
            log.warning(
                "HEC post failed (attempt %d/%d): %s — retry in %.0fs",
                attempt,
                MAX_RETRIES,
                exc,
                wait,
            )
            time.sleep(wait)
    return False


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--file",
        type=Path,
        default=None,
        help="NDJSON log file (default: stdin)",
    )
    p.add_argument("--hec-url", default=os.environ.get("SPLUNK_HEC_URL", ""))
    p.add_argument(
        "--hec-token", default=os.environ.get("SPLUNK_HEC_TOKEN", "")
    )
    p.add_argument("--index", default=os.environ.get("SPLUNK_INDEX", "main"))
    p.add_argument(
        "--sourcetype",
        default=os.environ.get("SPLUNK_SOURCETYPE", "myapp:json"),
    )
    args = p.parse_args()

    if not args.hec_url or not args.hec_token:
        log.error("--hec-url and --hec-token are required (or set env vars)")
        return 2

    events = read_events(args.file)
    if not events:
        log.info("No events to ship")
        return 0
    log.info(
        "Shipping %d events to %s (index=%s)",
        len(events),
        args.hec_url,
        args.index,
    )

    failures = 0
    for i in range(0, len(events), BATCH_SIZE):
        batch = events[i : i + BATCH_SIZE]
        if not post_batch(
            args.hec_url, args.hec_token, batch, args.index, args.sourcetype
        ):
            failures += 1
            log.error("Batch %d-%d failed after retries", i, i + len(batch))
        else:
            log.info("Shipped batch %d-%d", i, i + len(batch) - 1)

    if failures:
        log.error("%d batch(es) failed", failures)
        return 1
    log.info("All events shipped")
    return 0


if __name__ == "__main__":
    sys.exit(main())
