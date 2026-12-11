#!/usr/bin/env python3
"""yaml_edit.py — get/set/delete values in YAML files via dot-paths.

Uses ruamel.yaml round-trip mode so comments, quotes, and formatting
are preserved when writing back (unlike PyYAML's safe_dump).

Path syntax: dot-separated keys; numeric segments index into lists.
  spec.replicas                     -> top-level 'spec' -> 'replicas'
  spec.template.spec.containers.0.image
  -d/--doc N                        -> operate on document N (0-based)

Usage:
    python3 scripts/yaml_edit.py deploy.yaml get spec.replicas
    python3 scripts/yaml_edit.py deploy.yaml set spec.replicas 3
    python3 scripts/yaml_edit.py deploy.yaml set -d 1 metadata.name web
    python3 scripts/yaml_edit.py deploy.yaml delete spec.oldField
    python3 scripts/yaml_edit.py deploy.yaml keys [-d 0]
    python3 scripts/yaml_edit.py deploy.yaml docs          # doc count
    cat deploy.yaml | yaml_edit.py - set spec.replicas 5  # stdin->stdout
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from ruamel.yaml import YAML
from ruamel.yaml.comments import CommentedMap, CommentedSeq


def make_yaml() -> YAML:
    y = YAML()
    y.preserve_quotes = True
    y.width = 80
    y.indent(mapping=2, sequence=4, offset=2)
    return y


def load_docs(path: str) -> tuple[YAML, list]:
    """Load all YAML documents from a file path or '-' (stdin)."""
    y = make_yaml()
    if path == "-":
        docs = list(y.load_all(sys.stdin))
    else:
        with open(path, encoding="utf-8") as fh:
            docs = list(y.load_all(fh))
    docs = [d for d in docs if d is not None]
    return y, docs


def save_docs(y: YAML, path: str, docs: list) -> None:
    if path == "-":
        y.dump_all(docs, sys.stdout)
    else:
        with open(path, "w", encoding="utf-8") as fh:
            y.dump_all(docs, fh)


def resolve(doc, path: str, create: bool = False):
    """Walk a dot-path. Returns (parent, key) of the final segment.

    With create=True, missing mappings/sequences are created.
    Raises KeyError/IndexError/TypeError on missing or bad paths.
    """
    parts = path.split(".")
    node = doc
    for i, part in enumerate(parts[:-1]):
        nxt = parts[i + 1]
        if isinstance(node, CommentedSeq):
            node = node[int(part)]
        elif isinstance(node, CommentedMap):
            if part not in node:
                if not create:
                    raise KeyError(f"missing key '{part}'")
                node[part] = CommentedSeq() if nxt.isdigit() else CommentedMap()
            node = node[part]
        else:
            raise TypeError(f"'{part}' is not a mapping/sequence")
    return node, parts[-1]


def cmd_get(doc, path: str) -> int:
    parent, key = resolve(doc, path)
    if isinstance(parent, CommentedSeq):
        print(parent[int(key)])
    else:
        print(parent[key])
    return 0


def cmd_keys(doc, path: str | None) -> int:
    node = doc
    if path:
        parent, key = resolve(doc, path)
        node = (
            parent[int(key)]
            if isinstance(parent, CommentedSeq)
            else parent[key]
        )
    if isinstance(node, CommentedMap):
        for k in node:
            print(k)
    elif isinstance(node, CommentedSeq):
        for i, _ in enumerate(node):
            print(i)
    else:
        print(repr(node))
    return 0


def cmd_set(doc, path: str, value: str) -> int:
    parent, key = resolve(doc, path, create=True)
    # Coerce scalar types to match YAML semantics
    lowered = value.lower()
    if lowered in ("true", "false"):
        parsed = lowered == "true"
    elif lowered in ("null", "~", "none"):
        parsed = None
    elif value.lstrip("-").isdigit():
        parsed = int(value)
    else:
        try:
            parsed = float(value)
        except ValueError:
            parsed = value
    if isinstance(parent, CommentedSeq):
        idx = int(key)
        while len(parent) <= idx:
            parent.append(CommentedMap())
        parent[idx] = parsed
    else:
        parent[key] = parsed
    return 0


def cmd_delete(doc, path: str) -> int:
    parent, key = resolve(doc, path)
    if isinstance(parent, CommentedSeq):
        del parent[int(key)]
    else:
        del parent[key]
    return 0


def main() -> int:
    p = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("file", help="YAML file path, or '-' for stdin/stdout")
    p.add_argument("command", choices=["get", "set", "delete", "keys", "docs"])
    p.add_argument(
        "path",
        nargs="?",
        default=None,
        help="dot-path (omit for 'docs'; optional prefix for 'keys')",
    )
    p.add_argument(
        "value", nargs="?", default=None, help="value for 'set' command"
    )
    p.add_argument(
        "-d",
        "--doc",
        type=int,
        default=0,
        help="document index for multi-doc files (default 0)",
    )
    args = p.parse_args()

    y, docs = load_docs(args.file)
    if not docs:
        print("error: no YAML documents found", file=sys.stderr)
        return 1
    if args.doc >= len(docs):
        print(
            f"error: doc index {args.doc} out of range " f"({len(docs)} docs)",
            file=sys.stderr,
        )
        return 1

    if args.command == "docs":
        print(len(docs))
        return 0

    doc = docs[args.doc]
    if doc is None:
        print("error: selected document is empty", file=sys.stderr)
        return 1

    try:
        if args.command == "get":
            if not args.path:
                print("error: 'get' requires a path", file=sys.stderr)
                return 1
            rc = cmd_get(doc, args.path)
        elif args.command == "keys":
            rc = cmd_keys(doc, args.path)
        elif args.command == "set":
            if not args.path or args.value is None:
                print("error: 'set' requires <path> <value>", file=sys.stderr)
                return 1
            rc = cmd_set(doc, args.path, args.value)
        elif args.command == "delete":
            if not args.path:
                print("error: 'delete' requires a path", file=sys.stderr)
                return 1
            rc = cmd_delete(doc, args.path)
    except (KeyError, IndexError, TypeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    # Only mutating commands write back
    if args.command in ("set", "delete") and args.file != "-":
        save_docs(y, args.file, docs)
    elif args.command in ("set", "delete"):
        save_docs(y, args.file, docs)
    return rc


if __name__ == "__main__":
    sys.exit(main())
