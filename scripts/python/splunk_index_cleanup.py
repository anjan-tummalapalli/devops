#!/usr/bin/env python3
"""splunk_index_cleanup.py — audit and clean up Splunk indexes.

Connects to the Splunk management REST API (default port 8089), lists all
indexes, and reports:
  * Indexes whose current DB size exceeds --max-size-mb
  * Indexes with no frozenTimePeriodInSecs (data never ages out)
  * Indexes disabled or empty

With --apply it can:
  * Delete events older than --older-than DAYS via a `| delete` search
  * Disable indexes matching --disable-pattern (never deletes data)

Designed to run periodically from cron. Dry-run by default; --apply is
required for any change.

Usage:
    python3 scripts/python/splunk_index_cleanup.py \
        --url https://splunk.example.com:8089 --user admin

    python3 scripts/python/splunk_index_cleanup.py \
        --url https://splunk:8089 --user admin \
        --older-than 90 --apply          # purge events >90d old

    python3 scripts/python/splunk_index_cleanup.py \
        --url https://splunk:8089 --user admin \
        --max-size-mb 50000 --json       # audit only, JSON output

Env fallbacks: SPLUNK_URL, SPLUNK_USER, SPLUNK_PASS (password or token).
For token auth use --user with value 'Bearer' isn't needed; pass the HEC/
REST token via SPLUNK_PASS and set --auth-token.

Cron example (daily 03:15, audit + purge >180d, alert on findings):
    15 3 * * * /usr/bin/python3 /opt/scripts/splunk_index_cleanup.py \
        --url https://splunk:8089 --user admin --older-than 180 \
        --apply --fail-on-findings >> /var/log/splunk-cleanup.log 2>&1
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import ssl
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import base64

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
log = logging.getLogger("splunk-cleanup")

SEARCH_POLL_SECONDS = 2
SEARCH_TIMEOUT_SECONDS = 600


def _request(
    base: str,
    path: str,
    user: str,
    password: str,
    auth_token: bool = False,
    method: str = "GET",
    data: bytes | None = None,
    params: dict | None = None,
) -> tuple[int, bytes]:
    """Authenticated REST call; returns (status, body)."""
    url = base.rstrip("/") + path
    if params:
        url += "?" + urllib.parse.urlencode(params)
    if auth_token:
        auth = "Splunk " + password
    else:
        auth = base64.b64encode(f"{user}:{password}".encode()).decode()
    req = urllib.request.Request(
        url,
        data=data,
        method=method,
        headers={
            "Authorization": f"Basic {auth}" if not auth_token else auth,
            "Content-Type": "application/x-www-form-urlencoded",
        },
    )
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE  # self-signed common on-prem
    try:
        with urllib.request.urlopen(req, context=ctx, timeout=60) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()


def list_indexes(base, user, password, auth_token) -> list[dict]:
    """Return index entries from /services/data/indexes."""
    status, body = _request(
        base,
        "/services/data/indexes",
        user,
        password,
        auth_token,
        params={"output_mode": "json", "count": 0},
    )
    if status != 200:
        log.error("list_indexes failed: HTTP %s — %s", status, body[:200])
        return []
    return json.loads(body).get("entry", [])


def index_stats(base, user, password, auth_token) -> list[dict]:
    """Normalize index entries into flat stat dicts."""
    stats = []
    for entry in list_indexes(base, user, password, auth_token):
        c = entry.get("content", {})
        stats.append(
            {
                "name": entry.get("name", "?"),
                "disabled": c.get("disabled", "0") == "1",
                "datatype": c.get("datatype", "event"),
                "size_mb": float(c.get("currentDBSizeMB", 0) or 0),
                "max_mb": float(c.get("maxDataSize", 0) or 0),
                "frozen_secs": int(c.get("frozenTimePeriodInSecs", 0) or 0),
                "events": int(c.get("totalEventCount", 0) or 0),
            }
        )
    return stats


def run_delete_search(
    base, user, password, auth_token, index: str, days: int
) -> bool:
    """Run `index=<name> earliest=-Nd | delete` and wait for completion."""
    query = f"search index={index} earliest=-{days}d | delete"
    status, body = _request(
        base,
        "/services/search/jobs",
        user,
        password,
        auth_token,
        method="POST",
        data=urllib.parse.urlencode(
            {"search": query, "exec_mode": "blocking"}
        ).encode(),
    )
    if status not in (200, 201):
        log.error(
            "delete search for %s failed: HTTP %s — %s",
            index,
            status,
            body[:200],
        )
        return False
    try:
        sid = json.loads(body)["sid"]
    except (json.JSONDecodeError, KeyError):
        log.error("Could not parse search sid for %s", index)
        return False

    deadline = time.time() + SEARCH_TIMEOUT_SECONDS
    while time.time() < deadline:
        s2, b2 = _request(
            base,
            f"/services/search/jobs/{sid}",
            user,
            password,
            auth_token,
        )
        if s2 == 200:
            entry = json.loads(b2).get("entry", [{}])[0]
            if entry.get("content", {}).get("isDone") == "1":
                msgs = entry.get("content", {}).get("messages", [])
                log.info(
                    "delete on %s finished (%d msgs)", index, len(msgs)
                )
                return True
        time.sleep(SEARCH_POLL_SECONDS)
    log.error("delete search for %s timed out", index)
    return False


def disable_index(
    base, user, password, auth_token, name: str
) -> bool:
    """Set disabled=1 on an index via REST POST (data retained)."""
    status, body = _request(
        base,
        f"/services/data/indexes/{urllib.parse.quote(name)}",
        user,
        password,
        auth_token,
        method="POST",
        data=b"disabled=1",
    )
    if status in (200, 201):
        log.info("disabled index %s", name)
        return True
    log.error("disable %s failed: HTTP %s — %s", name, status, body[:200])
    return False


def audit(
    stats: list[dict], max_size_mb: float, min_frozen_days: int
) -> dict:
    """Bucket indexes into findings."""
    findings = {
        "oversized": [],
        "no_retention": [],
        "disabled": [],
        "empty": [],
    }
    for s in stats:
        if s["disabled"]:
            findings["disabled"].append(s)
        if s["size_mb"] > max_size_mb > 0:
            findings["oversized"].append(s)
        if s["frozen_secs"] == 0 and s["datatype"] == "event":
            findings["no_retention"].append(s)
        if s["events"] == 0 and s["size_mb"] == 0:
            findings["empty"].append(s)
    return findings


def print_report(findings: dict, stats: list[dict]) -> None:
    total_mb = sum(s["size_mb"] for s in stats)
    print(f"\nIndexes: {len(stats)}  total size: {total_mb:,.0f} MB")
    labels = {
        "oversized": "Over size threshold",
        "no_retention": "No retention (frozenTimePeriod=0)",
        "disabled": "Disabled",
        "empty": "Empty",
    }
    for key, rows in findings.items():
        print(f"\n== {labels[key]}: {len(rows)} ==")
        for s in rows[:15]:
            print(
                f"  {s['name']}: {s['size_mb']:,.0f} MB, "
                f"{s['events']:,} events, "
                f"frozen={s['frozen_secs'] // 86400}d"
            )
        if len(rows) > 15:
            print(f"  ... {len(rows) - 15} more")


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--url", default=os.environ.get("SPLUNK_URL"))
    p.add_argument("--user", default=os.environ.get("SPLUNK_USER", "admin"))
    p.add_argument(
        "--password",
        default=os.environ.get("SPLUNK_PASS"),
        help="REST password or auth token (env SPLUNK_PASS)",
    )
    p.add_argument(
        "--auth-token",
        action="store_true",
        help="Treat --password as a Splunk auth token (Bearer-style)",
    )
    p.add_argument(
        "--max-size-mb",
        type=float,
        default=0,
        help="Flag indexes larger than this (0 = disabled)",
    )
    p.add_argument(
        "--older-than",
        type=int,
        default=0,
        help="With --apply: delete events older than N days",
    )
    p.add_argument(
        "--disable-pattern",
        default="",
        help="With --apply: disable indexes whose name contains this",
    )
    p.add_argument(
        "--apply", action="store_true", help="Make changes (default: dry-run)"
    )
    p.add_argument(
        "--fail-on-findings",
        action="store_true",
        help="Exit 1 if oversized/no-retention indexes found (cron alerting)",
    )
    p.add_argument("--json", action="store_true", help="JSON output")
    args = p.parse_args()

    if not args.url or not args.password:
        log.error("Need --url and --password (or SPLUNK_URL/SPLUNK_PASS)")
        return 2

    stats = index_stats(
        args.url, args.user, args.password, args.auth_token
    )
    if not stats:
        log.error("No indexes returned — check credentials/connectivity")
        return 2

    findings = audit(stats, args.max_size_mb, 0)

    if args.apply:
        if args.older_than > 0:
            for s in stats:
                if s["disabled"] or s["datatype"] != "event":
                    continue
                run_delete_search(
                    args.url,
                    args.user,
                    args.password,
                    args.auth_token,
                    s["name"],
                    args.older_than,
                )
        if args.disable_pattern:
            for s in stats:
                if (
                    args.disable_pattern in s["name"]
                    and not s["disabled"]
                ):
                    disable_index(
                        args.url,
                        args.user,
                        args.password,
                        args.auth_token,
                        s["name"],
                    )
    else:
        log.info("Dry-run — pass --apply to purge/disable")

    if args.json:
        print(json.dumps({"findings": findings, "indexes": stats}, indent=2))
    else:
        print_report(findings, stats)

    n_flagged = len(findings["oversized"]) + len(
        findings["no_retention"]
    )
    if args.fail_on_findings and n_flagged:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
