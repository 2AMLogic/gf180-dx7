#!/usr/bin/env python3
"""Run the pinned grader on a temporary item 6 binding of the committed view.

The permanent manifest binding belongs to #264. This check only asserts that
`klayout-tools==0.8.0` accepts the committed view and #203 statement as
`not_applicable`, and that it still rejects a statistical word in a row (the
live negative control). A missing or unpinned grader is a failure, never a
skip. Run it with the pinned klt on PATH:

    uvx --from "klayout-tools==0.8.0" python tools/grade_item6.py
"""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from sha256_helpers import sha256_bytes

ROOT = Path(__file__).resolve().parents[1]
VIEW = "spec/core-contract-v1.signoff.json"
STATEMENT = "signoff/item6-not-applicable-statement.json"
PINNED = "klt 0.8.0"


def grade_item6(view_bytes: bytes) -> dict:
    """Bind the view and statement in a scratch manifest and grade item 6."""
    inputs = {"spec": (VIEW, view_bytes),
              "statement": (STATEMENT, (ROOT / STATEMENT).read_bytes())}
    with tempfile.TemporaryDirectory() as scratch:
        refs = {}
        for key, (name, data) in inputs.items():
            path = Path(scratch, name)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
            refs[key] = {"file": name, "content_hash": "sha256:" + sha256_bytes(data)}
        manifest = {"block": "gf180-dx7", "kind": "digital",
                    "evidence": {"6": {"not_applicable": refs}}}
        Path(scratch, "manifest.json").write_text(json.dumps(manifest))
        # An ambient KLT_TIERS_DOC must not select another checklist.
        run = subprocess.run(
            ["klt", "signoff", "--manifest", "manifest.json", "--format", "json"],
            cwd=scratch, env={**os.environ, "KLT_TIERS_DOC": ""},
            capture_output=True, text=True)
    try:
        report = json.loads(run.stdout)
        [item] = [entry for entry in _walk(report)
                  if entry.get("id", entry.get("item")) == 6]
    except ValueError:
        raise SystemExit(f"FAIL: no item 6 result (exit {run.returncode}):\n"
                         f"{run.stdout}{run.stderr}")
    return item


def _walk(node):
    if isinstance(node, dict):
        yield node
    for child in node.values() if isinstance(node, dict) else node:
        if isinstance(child, (dict, list)):
            yield from _walk(child)


def main() -> int:
    version = subprocess.run(["klt", "--version"], capture_output=True, text=True)
    if version.stdout.strip() != PINNED:
        print(f"FAIL: need {PINNED}, found {version.stdout.strip()!r}", file=sys.stderr)
        return 1

    view_bytes = (ROOT / VIEW).read_bytes()
    item = grade_item6(view_bytes)
    if item.get("status") != "not_applicable":
        print(f"FAIL: item 6 is not not_applicable: {json.dumps(item)}", file=sys.stderr)
        return 1

    control = json.loads(view_bytes)
    row = next(r for r in control["rows"] if r["id"] == "write_queue_drain")
    row["unit_basis"] += " (completion at offset W)"
    item = grade_item6(json.dumps(control).encode())
    if item.get("reason") != "not_applicable_statistical_row":
        print(f"FAIL: negative control not detected: {json.dumps(item)}", file=sys.stderr)
        return 1

    print("PASS: item 6 grades not_applicable; statistical-word control rejected")
    return 0


if __name__ == "__main__":
    sys.exit(main())
