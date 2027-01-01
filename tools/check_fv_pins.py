#!/usr/bin/env python3
"""Check the FV requirements against committed report provenance (#226, #277).

The installer reads requirements-fv.txt. Check both pins in the fast lane
so a bump without regenerated evidence fails before the next wave gate.
Compare the version token in provenance.klt_version (from `klt --version`)
and the value of environment.cocotb_version. Skip files without provenance,
including the request, without a verdict.

REMEDY rebuilds the cached venv before regenerating the report and both
controls. See docs/FUNCTIONAL-VERIFICATION.md for the bump procedure.

Exit codes: 0 pass, 1 check failure, 2 could-not-run
(tools/verdict_errors.py). Stdlib only.
"""

import argparse
import json
import os
import re
import sys

_TOOLS_DIR = os.path.dirname(os.path.abspath(__file__))
if _TOOLS_DIR not in sys.path:
    sys.path.insert(0, _TOOLS_DIR)
from verdict_errors import CheckFailure, CouldNotRun  # noqa: E402

REPO_ROOT = os.path.dirname(_TOOLS_DIR)
REQUIREMENTS = "requirements-fv.txt"
EVIDENCE_DIR = os.path.join("evidence", "t1-functional")

# Each required distribution must have a comparison rule.
PIN_RULES = {
    "klayout-tools": "klt_version",
    "cocotb": "cocotb_version",
}

KLT_VERSION_RE = re.compile(r"klt\s+(\S+)")
PIN_RE = re.compile(r"([A-Za-z0-9][A-Za-z0-9._-]*)==([0-9][A-Za-z0-9._+-]*)")

REMEDY = (
    "rm -rf .venv-fv; make functional-verification; "
    "python3 tools/functional_verification.py --venv .venv-fv --write; "
    "python3 tools/functional_verification.py --venv .venv-fv "
    "--control H07_MUTATE_GLITCH --write; "
    "python3 tools/functional_verification.py --venv .venv-fv "
    "--control H07_MUTATE_SUM_ORDER --write"
)


def parse_fv_pins(repo_root):
    """Read one unquoted distribution==version per active line."""
    path = os.path.join(repo_root, REQUIREMENTS)
    try:
        with open(path, encoding="utf-8") as fh:
            lines = fh.readlines()
    except (OSError, UnicodeError) as exc:
        raise CouldNotRun(f"cannot read {path}: {exc}") from exc

    pins = {}
    for number, line in enumerate(lines, 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        match = PIN_RE.fullmatch(line)
        if not match:
            raise CouldNotRun(
                f"{REQUIREMENTS}:{number}: expected distribution==version, "
                f"got {line!r}")
        dist, version = match.groups()
        if dist not in PIN_RULES:
            raise CouldNotRun(
                f"{REQUIREMENTS}:{number}: no comparison rule for {line} "
                "(extend tools/check_fv_pins.py)")
        if dist in pins and pins[dist] != version:
            raise CouldNotRun(
                f"{REQUIREMENTS}:{number}: {line} conflicts with "
                f"{dist}=={pins[dist]}")
        pins[dist] = version

    missing = PIN_RULES.keys() - pins.keys()
    if missing:
        raise CouldNotRun(
            f"{REQUIREMENTS}: missing pins for {', '.join(sorted(missing))}")
    return pins


def check_report(label, report, pins):
    """-> [reasons] for one committed report dict. Every FV pin is
    compared; a malformed or missing recorded version is a stated
    failure, never a silent pass."""
    reasons = []
    for dist, field in PIN_RULES.items():
        pinned = pins[dist]
        where = f"{label}"
        if dist == "klayout-tools":
            provenance = report.get("provenance")
            if not isinstance(provenance, dict):
                reasons.append(
                    f"{where}: no provenance block; cannot compare the "
                    f"klayout-tools pin {pinned} "
                    f"(regenerate: {REMEDY})")
                continue
            recorded = provenance.get("klt_version")
            if not isinstance(recorded, str) or not recorded.strip():
                reasons.append(
                    f"{where}: provenance.klt_version is missing or not a "
                    f"string; {REQUIREMENTS} pins klayout-tools=={pinned} "
                    f"(regenerate: {REMEDY})")
                continue
            m = KLT_VERSION_RE.fullmatch(recorded.strip())
            if not m:
                reasons.append(
                    f"{where}: provenance.klt_version {recorded!r} is not "
                    f'"klt <version>"; {REQUIREMENTS} pins klayout-tools=='
                    f"{pinned} "
                    f"(regenerate: {REMEDY})")
                continue
            token = m.group(1)
            if token != pinned:
                reasons.append(
                    f"{where}: provenance.klt_version records klt "
                    f"{token}, but {REQUIREMENTS} pins klayout-tools=={pinned}; "
                    "the committed evidence no longer names the pinned "
                    f"toolchain (regenerate: {REMEDY})")
        elif field == "cocotb_version":
            environment = report.get("environment")
            if not isinstance(environment, dict):
                reasons.append(
                    f"{where}: no environment block; cannot compare the "
                    f"cocotb pin {pinned} "
                    f"(regenerate: {REMEDY})")
                continue
            recorded = environment.get("cocotb_version")
            if not isinstance(recorded, str) or not recorded.strip():
                reasons.append(
                    f"{where}: environment.cocotb_version is missing or "
                    f"not a string; {REQUIREMENTS} pins cocotb=={pinned} "
                    f"(regenerate: {REMEDY})")
            elif recorded.strip() != pinned:
                reasons.append(
                    f"{where}: environment.cocotb_version records "
                    f"{recorded.strip()}, but {REQUIREMENTS} pins "
                    f"cocotb=={pinned}; the committed evidence no longer "
                    f"names the pinned toolchain (regenerate: {REMEDY})")
        else:
            raise CouldNotRun(
                f"no comparison rule implemented for FV pin {dist} "
                f"-> {field}; extend tools/check_fv_pins.py")
    return reasons


def run_check(repo_root):
    pins = parse_fv_pins(repo_root)
    evdir = os.path.join(repo_root, EVIDENCE_DIR)
    if not os.path.isdir(evdir):
        raise CouldNotRun(
            f"{EVIDENCE_DIR}/ not found under {repo_root}; no FV evidence "
            "to check")
    names = sorted(n for n in os.listdir(evdir) if n.endswith(".json"))
    reasons = []
    checked = 0
    skipped = []
    for name in names:
        path = os.path.join(evdir, name)
        label = f"{EVIDENCE_DIR}/{name}"
        try:
            with open(path, "r", encoding="utf-8") as fh:
                report = json.load(fh)
        except (OSError, json.JSONDecodeError) as exc:
            reasons.append(f"{label}: not readable JSON: {exc}")
            continue
        if not isinstance(report, dict):
            reasons.append(f"{label}: top level is not a JSON object")
            continue
        provenance = report.get("provenance")
        if not isinstance(provenance, dict):
            # e.g. request.json: no recorded toolchain, no verdict of its
            # own -- the pin gate is about committed *reports*.
            skipped.append(label)
            continue
        checked += 1
        reasons += check_report(label, report, pins)
    if reasons:
        raise CheckFailure("\n  ".join(reasons))
    if checked == 0:
        raise CouldNotRun(
            f"no report under {EVIDENCE_DIR}/ carries a provenance block; "
            f"nothing to compare {REQUIREMENTS} against")
    print(f"check_fv_pins: PASS ({len(pins)} FV pin(s) x {checked} "
          f"committed report(s) with provenance; {len(skipped)} skipped "
          f"without provenance: {', '.join(skipped)})")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--repo-root", default=REPO_ROOT,
                        help="repo root (default: the checkout holding "
                        "this script)")
    args = parser.parse_args(argv)
    repo_root = os.path.abspath(args.repo_root)
    try:
        run_check(repo_root)
    except CheckFailure as exc:
        print(f"check_fv_pins: FAIL: {exc}", file=sys.stderr)
        return 1
    except CouldNotRun as exc:
        print(f"check_fv_pins: NOT_RUN: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
