#!/usr/bin/env python3
"""cert_expiry.py — report TLS certificate expiry for hostnames.

Connects to each host:port over TLS and prints days remaining until the
leaf certificate expires. Warns (exit 1) below --warn-days threshold.

Usage:
    python3 scripts/cert_expiry.py app.example.com api.example.com:8443
    python3 scripts/cert_expiry.py --warn-days 14 --format json example.com
"""

from __future__ import annotations

import argparse
import json
import socket
import ssl
import sys
from datetime import datetime, timezone


def check(host_port: str, timeout: float) -> dict:
    if ":" in host_port:
        host, port = host_port.rsplit(":", 1)
        port = int(port)
    else:
        host, port = host_port, 443
    ctx = ssl.create_default_context()
    with socket.create_connection((host, port), timeout=timeout) as sock:
        with ctx.wrap_socket(sock, server_hostname=host) as tls:
            cert = tls.getpeercert()
    not_after = ssl.cert_time_to_seconds(cert["notAfter"])
    expiry = datetime.fromtimestamp(not_after, tz=timezone.utc)
    days = (expiry - datetime.now(timezone.utc)).days
    return {
        "host": host_port,
        "subject": dict(x[0] for x in cert.get("subject", [])),
        "issuer": dict(x[0] for x in cert.get("issuer", [])),
        "not_after": expiry.isoformat(),
        "days_remaining": days,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("hosts", nargs="+", help="host[:port] to check")
    ap.add_argument("--warn-days", type=int, default=14)
    ap.add_argument("--timeout", type=float, default=10.0)
    ap.add_argument("--format", choices=["table", "json"], default="table")
    args = ap.parse_args()

    results, failed = [], False
    for hp in args.hosts:
        try:
            results.append(check(hp, args.timeout))
        except (ssl.SSLError, socket.error, OSError) as exc:
            failed = True
            results.append({"host": hp, "error": str(exc)})

    if args.format == "json":
        print(json.dumps(results, indent=2))
    else:
        print(f"{'HOST':<40}{'EXPIRES':<22}{'DAYS':>6}")
        print("-" * 68)
        for r in results:
            if "error" in r:
                print(f"{r['host']:<40}{'ERROR':<22}{'':>6} {r['error']}")
                continue
            warn_days = args.warn_days
            flag = " <-- EXPIRING" if r["days_remaining"] < warn_days else ""
            print(f"{r['host']:<40}{r['not_after'][:10]:<22}"
                  f"{r['days_remaining']:>6}{flag}")

    bad = any(r.get("days_remaining", 999) < args.warn_days or "error" in r
              for r in results)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
