#!/usr/bin/env python3
"""tf_plan_summary.py — summarize a Terraform/OpenTofu plan.

Accepts either `terraform plan -out=tfplan && terraform show -json tfplan`
output on stdin/file, or plain `terraform plan` text output.

Usage:
    terraform show -json tfplan | python3 scripts/tf_plan_summary.py
    python3 scripts/tf_plan_summary.py --file plan.txt
    terraform plan -no-color | python3 scripts/tf_plan_summary.py --text
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter

ACTIONS = {"no-op", "create", "read", "update", "delete", "delete_then_create",
           "create_then_delete", "forget"}


def summarize_json(doc: dict) -> dict:
    counts: Counter = Counter()
    resources = []
    for rc in doc.get("resource_changes", []):
        action = rc.get("change", {}).get("actions", ["?"])
        key = "->".join(action) if isinstance(action, list) else str(action)
        counts[key] += 1
        addr = rc.get("address", "?")
        if key != "no-op":
            resources.append((key, addr))
    return {
        "format_version": doc.get("format_version", "?"),
        "counts": dict(counts),
        "resources": resources,
        "errored": doc.get("errored", False),
    }


def summarize_text(text: str) -> dict:
    counts: Counter = Counter()
    for line in text.splitlines():
        m = re.match(r"\s*#\s+(\S+)\s+will be\s+(\w[\w-]*)", line)
        if m:
            counts[m.group(2).replace("-", "_")] += 1
    m = re.search(r"Plan:\s*(.+)", text)
    plan_line = m.group(1).strip() if m else ""
    return {"plan_line": plan_line, "counts": dict(counts),
            "resources": [], "errored": "Error:" in text}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--file", help="read plan output from file (default stdin)")
    ap.add_argument("--text", action="store_true",
                    help="parse plain-text plan instead of JSON")
    args = ap.parse_args()

    raw = open(args.file).read() if args.file else sys.stdin.read()
    if args.text or not raw.lstrip().startswith("{"):
        result = summarize_text(raw)
    else:
        try:
            result = summarize_json(json.loads(raw))
        except json.JSONDecodeError as exc:
            print(f"invalid JSON plan: {exc}", file=sys.stderr)
            return 2

    if result.get("errored"):
        print("PLAN ERRORED — review output before applying")
        return 1

    counts = result.get("counts", {})
    if "plan_line" in result:
        print(f"Plan: {result['plan_line']}")
    total_change = sum(v for k, v in counts.items() if k != "no-op")
    if not counts or total_change == 0:
        print("No changes.")
        return 0

    order = ["create", "update", "delete", "delete_then_create",
             "create_then_delete", "read", "forget", "no-op"]
    print(f"{'ACTION':<22}{'COUNT':>6}")
    print("-" * 28)
    for action in order + sorted(set(counts) - set(order)):
        if counts.get(action):
            print(f"{action:<22}{counts[action]:>6}")

    resources = result.get("resources", [])
    if resources:
        print(f"\n{'RESOURCE':<70}{'ACTION':<20}")
        print("-" * 90)
        for action, addr in resources[:50]:
            print(f"{addr:<70}{action:<20}")
        if len(resources) > 50:
            print(f"... and {len(resources) - 50} more")
    return 0


if __name__ == "__main__":
    sys.exit(main())
