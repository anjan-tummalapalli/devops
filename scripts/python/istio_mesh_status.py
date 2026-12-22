#!/usr/bin/env python3
"""istio_mesh_status.py — report Istio mesh coverage for a cluster.

Uses kubectl (read-only) to report:
  * Whether istiod is installed/running in istio-system
  * Per-namespace sidecar injection label state
  * Pod-level mesh coverage: how many pods have an istio-proxy sidecar
  * Pods missing sidecars in injected namespaces (likely need restart)

Usage:
    python3 scripts/python/istio_mesh_status.py
    python3 scripts/python/istio_mesh_status.py --namespace default
    python3 scripts/python/istio_mesh_status.py --format json
    python3 scripts/python/istio_mesh_status.py --context prod-eks
"""

from __future__ import annotations

import argparse
import json
import logging
import shutil
import subprocess
import sys

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
log = logging.getLogger("istio-status")


def kubectl(*args: str, context: str | None = None) -> dict | list | None:
    """Run kubectl -o json; return parsed body or None on failure."""
    if shutil.which("kubectl") is None:
        log.error("kubectl not found on PATH")
        sys.exit(2)
    cmd = ["kubectl"]
    if context:
        cmd += ["--context", context]
    cmd += list(args) + ["-o", "json"]
    try:
        out = subprocess.run(
            cmd, capture_output=True, text=True, timeout=60, check=True
        ).stdout
        return json.loads(out) if out.strip() else {}
    except (subprocess.CalledProcessError, json.JSONDecodeError) as exc:
        log.warning("kubectl %s failed: %s", " ".join(args[:3]), exc)
        return None


def istiod_status(context: str | None) -> dict:
    """Check istiod deployment health in istio-system."""
    dep = kubectl(
        "get", "deploy", "istiod", "-n", "istio-system", context=context
    )
    if not dep:
        return {"installed": False}
    items = dep.get("items", [])
    if not items:
        return {"installed": False}
    d = items[0]
    ready = d.get("status", {}).get("readyReplicas", 0)
    desired = d.get("spec", {}).get("replicas", 0)
    return {
        "installed": True,
        "ready": ready,
        "desired": desired,
        "healthy": ready == desired and desired > 0,
    }


def namespace_injection(context: str | None) -> dict[str, str]:
    """Map namespace -> 'enabled'|'disabled'|'ambient'|'-'."""
    ns = kubectl("get", "ns", context=context)
    result = {}
    for n in (ns or {}).get("items", []):
        labels = n.get("metadata", {}).get("labels", {})
        mode = labels.get("istio.io/dataplane-mode", "sidecar")
        if labels.get("istio-injection") == "enabled" or mode != "sidecar":
            result[n["metadata"]["name"]] = (
                "ambient" if mode == "ambient" else "enabled"
            )
        else:
            result[n["metadata"]["name"]] = "-"
    return result


def pod_coverage(
    context: str | None, namespace: str | None
) -> list[dict]:
    """List pods with/without istio-proxy sidecar."""
    args = ["get", "pods", "-A"]
    if namespace:
        args += ["-n", namespace]
    pods = kubectl(*args, context=context)
    rows = []
    for p in (pods or {}).get("items", []):
        meta = p.get("metadata", {})
        ns = meta.get("namespace", "?")
        name = meta.get("name", "?")
        containers = [
            c.get("name", "")
            for c in p.get("spec", {}).get("containers", [])
        ]
        has_proxy = "istio-proxy" in containers
        phase = p.get("status", {}).get("phase", "?")
        if phase in {"Succeeded", "Failed"}:
            continue
        rows.append(
            {
                "namespace": ns,
                "pod": name,
                "phase": phase,
                "mesh": "yes" if has_proxy else "NO",
                "containers": len(containers),
            }
        )
    return rows


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--namespace", "-n", default=None)
    ap.add_argument("--context", "-c", default=None)
    ap.add_argument("--format", choices=["table", "json"],
                    default="table")
    args = ap.parse_args()

    istiod = istiod_status(args.context)
    injection = namespace_injection(args.context)
    coverage = pod_coverage(args.context, args.namespace)
    meshed = sum(1 for r in coverage if r["mesh"] == "yes")

    report = {
        "istiod": istiod,
        "injection": injection,
        "pods": {
            "total": len(coverage),
            "meshed": meshed,
            "unmeshed": len(coverage) - meshed,
        },
        "coverage": coverage,
    }

    if args.format == "json":
        print(json.dumps(report, indent=2))
        return 0

    if not istiod["installed"]:
        print("Istio is NOT installed (no istiod in istio-system).")
        print("Install with: ./scripts/bash/istio-mesh.sh install")
        return 1

    print(f"istiod: {'healthy' if istiod['healthy'] else 'DEGRADED'} "
          f"({istiod['ready']}/{istiod['desired']} ready)")

    injected = {k: v for k, v in injection.items()
                if v in {"enabled", "ambient"}}
    print(f"\nNamespaces with injection ({len(injected)}):")
    for ns, mode in sorted(injected.items()):
        print(f"  {ns}: {mode}")

    print(f"\nPod mesh coverage: {meshed}/{len(coverage)} meshed")
    missing = [r for r in coverage if r["mesh"] == "NO"]
    if missing:
        print("Unmeshed pods (restart to pick up sidecar):")
        for r in missing[:15]:
            print(f"  {r['namespace']}/{r['pod']} ({r['phase']})")
        if len(missing) > 15:
            print(f"  ... {len(missing) - 15} more")
    return 0


if __name__ == "__main__":
    sys.exit(main())
