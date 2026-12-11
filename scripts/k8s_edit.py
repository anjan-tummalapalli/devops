#!/usr/bin/env python3
"""k8s_edit.py — read and modify live Kubernetes objects via kubectl.

Wraps `kubectl get -o json` + `kubectl patch --type=json` so you can
inspect and change fields on running resources without editing YAML
files or hand-writing patches.

Path syntax: dot-separated keys; numeric segments index into lists.
  spec.replicas
  spec.template.spec.containers.0.image

Commands:
  get <path>            print the live value at path
  set <path> <value>    JSON-patch the field (value type auto-detected)
  delete <path>         JSON-patch remove the field
  yaml                  print the full live manifest
  apply -f FILE.yaml    kubectl apply a manifest
  delete-resource       kubectl delete the resource

Usage:
    python3 scripts/k8s_edit.py deploy/my-app -n prod get spec.replicas
    python3 scripts/k8s_edit.py deploy/my-app -n prod \
        set spec.template.spec.containers.0.image nginx:1.25
    python3 scripts/k8s_edit.py deploy/my-app -n prod \
        set spec.replicas 5 --dry-run
    python3 scripts/k8s_edit.py deploy/my-app -n prod delete spec.oldField
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys

CTX: str | None = None


def kubectl(*args: str, check: bool = True) -> subprocess.CompletedProcess:
    """Run kubectl, returning the CompletedProcess (stdout captured)."""
    if shutil.which("kubectl") is None:
        print("error: kubectl not found on PATH", file=sys.stderr)
        sys.exit(2)
    base = ["kubectl"]
    if CTX:
        base += ["--context", CTX]
    return subprocess.run(
        [*base, *args], capture_output=True, text=True, check=check
    )


def parse_value(raw: str):
    """Coerce a CLI string to bool/int/float/null when it looks like one."""
    low = raw.lower()
    if low in ("true", "false"):
        return low == "true"
    if low in ("null", "~", "none"):
        return None
    try:
        return int(raw)
    except ValueError:
        pass
    try:
        return float(raw)
    except ValueError:
        return raw


def json_path(doc, parts: list[str]):
    """Walk doc by path parts; returns (parent, key) or raises."""
    node = doc
    for part in parts[:-1]:
        if isinstance(node, list):
            node = node[int(part)]
        elif isinstance(node, dict):
            node = node[part]
        else:
            raise TypeError(f"'{part}' is not an object/array")
    return node, parts[-1]


def path_exists(doc, parts: list[str]) -> bool:
    try:
        parent, key = json_path(doc, parts)
        if isinstance(parent, list):
            return 0 <= int(key) < len(parent)
        return key in parent
    except (KeyError, IndexError, TypeError, ValueError):
        return False


def json_pointer(parts: list[str]) -> str:
    """Convert ['spec','template',...] to '/spec/template/...'."""
    return "/" + "/".join(
        p.replace("~", "~0").replace("/", "~1") for p in parts
    )


def fetch_object(kind: str, name: str, namespace: str | None) -> dict:
    args = ["get", kind, "-o", "json"]
    if namespace:
        args += ["-n", namespace]
    args.append(name)
    proc = kubectl(*args)
    if proc.returncode != 0:
        print(f"error: {proc.stderr.strip()}", file=sys.stderr)
        sys.exit(1)
    return json.loads(proc.stdout)


def patch_object(
    kind: str, name: str, namespace: str | None, ops: list[dict], dry_run: bool
) -> None:
    patch = json.dumps(ops)
    args = ["patch", kind, name, "--type=json", "-p", patch]
    if namespace:
        args += ["-n", namespace]
    if dry_run:
        args.append("--dry-run=server")
    proc = kubectl(*args, check=False)
    if proc.returncode != 0:
        print(f"error: {proc.stderr.strip()}", file=sys.stderr)
        sys.exit(1)
    print(proc.stdout.strip() or "patched")


def cmd_get(args, doc: dict) -> int:
    if not args.path:
        print("error: 'get' requires a path", file=sys.stderr)
        return 1
    parts = args.path.split(".")
    parent, key = json_path(doc, parts)
    if isinstance(parent, list):
        print(parent[int(key)])
    else:
        print(parent[key])
    return 0


def main() -> int:
    p = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("resource", help="resource, e.g. deploy/my-app or pod/web-0")
    p.add_argument(
        "command",
        choices=["get", "set", "delete", "yaml", "apply", "delete-resource"],
    )
    p.add_argument(
        "path", nargs="?", default=None, help="dot-path for get/set/delete"
    )
    p.add_argument("value", nargs="?", default=None, help="value for 'set'")
    p.add_argument(
        "-f", "--file", default=None, help="manifest file for 'apply'"
    )
    p.add_argument("-n", "--namespace", default=None)
    p.add_argument("--context", default=None, help="kubectl context to use")
    p.add_argument(
        "--dry-run", action="store_true", help="server dry-run for set/delete"
    )
    args = p.parse_args()

    global CTX
    CTX = args.context
    kind, _, name = args.resource.partition("/")
    if not name:
        print("error: resource must be type/name", file=sys.stderr)
        return 1

    if args.command == "apply":
        if not args.file:
            print("error: 'apply' requires -f FILE", file=sys.stderr)
            return 1
        cmd = ["apply", "-f", args.file]
        if args.namespace:
            cmd += ["-n", args.namespace]
        proc = kubectl(*cmd, check=False)
        print(proc.stdout.strip() or proc.stderr.strip())
        return proc.returncode

    if args.command == "delete-resource":
        cmd = ["delete", args.resource]
        if args.namespace:
            cmd += ["-n", args.namespace]
        proc = kubectl(*cmd, check=False)
        print(proc.stdout.strip() or proc.stderr.strip())
        return proc.returncode

    doc = fetch_object(kind, name, args.namespace)

    if args.command == "yaml":
        proc = kubectl(
            *(
                ["get", args.resource, "-o", "yaml"]
                + (["-n", args.namespace] if args.namespace else [])
            )
        )
        print(proc.stdout, end="")
        return 0

    if args.command == "get":
        return cmd_get(args, doc)

    if not args.path:
        print(f"error: '{args.command}' requires a path", file=sys.stderr)
        return 1
    parts = args.path.split(".")
    ptr = json_pointer(parts)

    if args.command == "set":
        if args.value is None:
            print("error: 'set' requires a value", file=sys.stderr)
            return 1
        op = "replace" if path_exists(doc, parts) else "add"
        patch_object(
            kind,
            name,
            args.namespace,
            [{"op": op, "path": ptr, "value": parse_value(args.value)}],
            args.dry_run,
        )
        return 0

    if args.command == "delete":
        if not path_exists(doc, parts):
            print(f"error: path '{args.path}' does not exist", file=sys.stderr)
            return 1
        patch_object(
            kind,
            name,
            args.namespace,
            [{"op": "remove", "path": ptr}],
            args.dry_run,
        )
        return 0

    return 1


if __name__ == "__main__":
    sys.exit(main())
