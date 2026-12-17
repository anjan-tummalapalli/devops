#!/usr/bin/env python3
"""k8s_top.py — show pod CPU/memory usage from metrics-server via kubectl.

Parses `kubectl top pods -o json` and prints a sorted table with an
optional threshold flag for pods nearing their limits.

Usage:
    python3 scripts/k8s_top.py                      # all namespaces
    python3 scripts/k8s_top.py -n prod              # one namespace
    python3 scripts/k8s_top.py --warn-mem 80        # flag pods >80% mem req
    python3 scripts/k8s_top.py --sort cpu           # sort by cpu (default)
"""

from __future__ import annotations

import argparse
import json
import logging
import subprocess
import sys

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
log = logging.getLogger("k8s-top")


def kubectl_top(namespace: str | None) -> list[dict]:
    if namespace is None:
        cmd = ["kubectl", "top", "pods", "-A", "-o", "json"]
    else:
        cmd = ["kubectl", "top", "pods", "-n", namespace, "-o", "json"]
    out = subprocess.run(cmd, capture_output=True, text=True)
    if out.returncode != 0:
        log.error("kubectl top failed: %s", out.stderr.strip())
        sys.exit(1)
    return json.loads(out.stdout)["items"]


def to_millicores(v: str) -> int:
    v = v.strip()
    if v.endswith("n"):
        return int(v[:-1]) // 1_000_000
    if v.endswith("m"):
        return int(v[:-1])
    return int(float(v) * 1000)


def to_mebibytes(v: str) -> int:
    v = v.strip()
    units = {"Ki": 1 / 1024, "Mi": 1, "Gi": 1024, "Ti": 1024 * 1024,
             "K": 1 / 1024, "M": 1, "G": 1024}
    for suffix, factor in sorted(units.items(), key=lambda x: -len(x[0])):
        if v.endswith(suffix):
            return int(float(v[: -len(suffix)]) * factor)
    return int(v) // (1024 * 1024)  # bare bytes


def pod_requests(pod_name: str, namespace: str) -> tuple[int, int]:
    """Fetch cpu/mem requests (millicores, MiB) for a pod via kubectl."""
    cmd = [
        "kubectl", "get", "pod", pod_name, "-n", namespace, "-o", "json",
    ]
    out = subprocess.run(cmd, capture_output=True, text=True)
    if out.returncode != 0:
        return 0, 0
    cpu_total, mem_total = 0, 0
    for container in json.loads(out.stdout).get("spec", {}).get(
            "containers", []):
        req = container.get("resources", {}).get("requests", {})
        cpu_total += to_millicores(req.get("cpu", "0"))
        mem_total += to_mebibytes(req.get("memory", "0"))
    return cpu_total, mem_total


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("-n", "--namespace", help="limit to one namespace")
    ap.add_argument("--sort", choices=["cpu", "mem"], default="cpu")
    ap.add_argument("--warn-mem", type=int, metavar="PCT",
                    help="warn when pod mem usage exceeds PCT of requests")
    args = ap.parse_args()

    pods = kubectl_top(args.namespace)
    rows = []
    for p in pods:
        meta = p["metadata"]
        ns, name = meta["namespace"], meta["name"]
        conts = p.get("containers", [])
        cpu = sum(to_millicores(c.get("cpu", "0")) for c in conts)
        mem = sum(to_mebibytes(c.get("memory", "0")) for c in conts)
        warn = ""
        if args.warn_mem:
            _, mem_req = pod_requests(name, ns)
            if mem_req and mem / mem_req * 100 >= args.warn_mem:
                warn = f"  <-- {mem / mem_req * 100:.0f}% of request"
        rows.append((ns, name, cpu, mem, warn))

    rows.sort(key=lambda r: r[2 if args.sort == "cpu" else 3], reverse=True)

    print(f"{'NAMESPACE':<20} {'POD':<40} {'CPU(m)':>8} {'MEM(Mi)':>9}")
    print("-" * 82)
    for ns, name, cpu, mem, warn in rows:
        print(f"{ns:<20} {name:<40} {cpu:>8} {mem:>9}{warn}")
    print(f"\n{len(rows)} pods")
    return 0


if __name__ == "__main__":
    sys.exit(main())
