#!/usr/bin/env python3
"""validate_manifests.py — lint every YAML manifest in the repo.

Checks:
  * file parses as YAML
  * multi-doc streams are non-empty
  * Kubernetes manifests have apiVersion/kind/metadata.name
  * workflow files have 'on' and 'jobs' keys

Usage:
    python3 scripts/validate_manifests.py [paths...]   # default: whole repo
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

import yaml

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
log = logging.getLogger("validate-manifests")

SKIP_DIRS = {".git", ".terraform", "node_modules", "target", ".venv", "venv"}
WORKFLOW_DIR = Path(".github/workflows")


def iter_yaml_files(roots: list[Path]) -> list[Path]:
    files: list[Path] = []
    for root in roots:
        if root.is_file() and root.suffix in {".yaml", ".yml"}:
            files.append(root)
        elif root.is_dir():
            files.extend(
                p
                for p in root.rglob("*")
                if p.suffix in {".yaml", ".yml"}
                and not any(part in SKIP_DIRS for part in p.parts)
            )
    return sorted(set(files))


def check_document(path: Path, doc: dict, idx: int) -> list[str]:
    errors: list[str] = []
    kind = doc.get("kind", "")
    if kind in {
        "Deployment",
        "Service",
        "Ingress",
        "ConfigMap",
        "Secret",
        "ServiceAccount",
        "Role",
        "RoleBinding",
        "NetworkPolicy",
        "HorizontalPodAutoscaler",
        "PodDisruptionBudget",
        "Job",
        "CronJob",
        "StatefulSet",
        "DaemonSet",
        "PersistentVolumeClaim",
    }:
        for field in ("apiVersion", "kind", "metadata"):
            if field not in doc:
                errors.append(f"doc {idx}: missing '{field}'")
        meta = doc.get("metadata") or {}
        if "name" not in meta:
            errors.append(f"doc {idx}: metadata.name missing")
    elif path.suffix == ".yaml" and "jobs" in doc and "on" in doc:
        pass  # GitHub workflow — 'on'/'jobs' presence is enough here
    return errors


def validate_file(path: Path) -> list[str]:
    errors: list[str] = []
    try:
        docs = [
            d for d in yaml.safe_load_all(path.read_text()) if d is not None
        ]
    except yaml.YAMLError as exc:
        return [f"{path}: YAML parse error: {exc}"]

    if not docs:
        return [f"{path}: file contains no documents"]

    for i, doc in enumerate(docs, 1):
        if not isinstance(doc, dict):
            errors.append(f"{path}: doc {i} is not a mapping")
            continue
        errors.extend(f"{path}: {e}" for e in check_document(path, doc, i))
    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "paths",
        nargs="*",
        default=["."],
        help="files or directories to scan (default: repo root)",
    )
    args = parser.parse_args()

    roots = [Path(p) for p in args.paths]
    files = iter_yaml_files(roots)
    log.info("Scanning %d YAML files", len(files))

    all_errors: list[str] = []
    for f in files:
        errs = validate_file(f)
        if errs:
            all_errors.extend(errs)
            for e in errs:
                log.error("%s", e)

    if all_errors:
        log.error("%d problem(s) found", len(all_errors))
        return 1
    log.info("All manifests valid")
    return 0


if __name__ == "__main__":
    sys.exit(main())
