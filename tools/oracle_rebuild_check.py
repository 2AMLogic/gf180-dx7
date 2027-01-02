#!/usr/bin/env python3
"""Compare an UNPINNED oracle rebuild with the frozen N08 vectors.

The pinned R02 binary (reference/oracle-identity.json) is unpublished. This
tool measures whether some other wrapper build, made outside this repository
from the R01-pinned Dexed tree, produces the same PCM. It is supporting
evidence for a future, reviewed R02 re-pin decision and nothing else:

  * it never reads or writes a capability stamp, and no capability node may
    cite it;
  * it refuses a binary whose sha256 IS the pin (use tools/n08_challenge.py);
  * it compares bytes at the frozen byte-identical threshold, and a row that
    could not run is NOT_RUN, never a pass.

Every N08 row, the R02 smoke render and the R05 trace gate are run. dev32
rows need --voice-archive; each extracted voice must match both the dev32
canonical hash and the release manifest's patch_sha256, so a re-zipped copy
of the collection is usable here even though it is not the pinned archive.

Exit codes: 0 every row that ran is identical and at least one ran; 1 any
difference; 2 could not run. Stdlib-only.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import tempfile
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "src"))
sys.path.insert(0, str(REPO / "tools"))

import capture_trace  # noqa: E402
from gf180_dx7 import compare  # noqa: E402
from n08_build_release import (  # noqa: E402
    DEFAULT_OUT, BuildFail, CaseSource, dev32_voice_bytes, sha256_file,
)

SCHEMA = "gf180-dx7.oracle-rebuild-check/1"


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def render(cmd: list[str], voice: bytes, events: str, seconds: float,
           extra: list[str] | None = None) -> bytes:
    with tempfile.TemporaryDirectory(prefix="oracle-rebuild-") as td:
        tmp = Path(td)
        (tmp / "v.syx").write_bytes(voice)
        (tmp / "e.txt").write_text(events, encoding="utf-8")
        proc = subprocess.run(
            [*cmd, "--voice", str(tmp / "v.syx"), "--events",
             str(tmp / "e.txt"), "--out", str(tmp / "o.f32"), "--rate",
             "48000", "--seconds", str(seconds), *(extra or [])],
            capture_output=True, text=True)
        if proc.returncode != 0:
            raise BuildFail(f"oracle exit {proc.returncode}: "
                            f"{proc.stderr.strip()}")
        return (tmp / "o.f32").read_bytes()


def check_case(cmd: list[str], source: CaseSource, case: dict,
               challenge: set[str], archive: Path | None) -> dict:
    row = {"id": case["id"],
           "set": "challenge" if case["id"] in challenge else "dev"}
    try:
        if case["origin"] == "dev32":
            if archive is None:
                raise BuildFail("no --voice-archive")
            entry = source.dev32_by_index[case["dev32_index"]]
            with zipfile.ZipFile(archive) as zf:
                voice = dev32_voice_bytes(zf, entry)
        else:
            voice = source.resolve(case["id"], case["origin"])["voice_bytes"]
        if sha(voice) != case["patch_sha256"]:
            raise BuildFail("voice bytes do not match patch_sha256")
        pcm = render(cmd, voice, "\n".join(case["events"]) + "\n",
                     case["render_seconds"])
    except (BuildFail, OSError, KeyError) as exc:
        return {**row, "verdict": "NOT_RUN", "detail": str(exc)}
    frozen = (DEFAULT_OUT / "vectors" / f"{case['id']}.f32").read_bytes()
    if sha(frozen) != case["expected_pcm_sha256"]:
        return {**row, "verdict": "DIFFERENT",
                "detail": "committed vector does not match the manifest"}
    report = compare.compare_streams(frozen, pcm)
    primary = report.primary or {}
    return {**row, "verdict": "IDENTICAL" if report.passed else "DIFFERENT",
            "pcm_sha256": sha(pcm), "frozen_sha256": sha(frozen),
            "max_abs_error": primary.get("max_abs_error"),
            "first_divergent_sample": primary.get("first_divergent_sample")}


def check_smoke(cmd: list[str]) -> dict:
    """R02 smoke render plus the R05 traced/untraced gate."""
    fixture = REPO / "reference" / "fixtures" / "smoke"
    meta = json.loads((REPO / "reference" / "traces" /
                       "smoke-meta.json").read_text(encoding="utf-8"))
    frozen = (REPO / "reference" / "evidence" / "smoke" /
              "render.f32").read_bytes()
    voice = (fixture / "voice.syx").read_bytes()
    events = (fixture / "events.txt").read_text(encoding="utf-8")
    with tempfile.TemporaryDirectory(prefix="oracle-rebuild-") as td:
        trace = Path(td) / "trace.jsonl"
        try:
            plain = render(cmd, voice, events, 4.0)
            traced = render(cmd, voice, events, 4.0, ["--trace", str(trace)])
            columns = capture_trace.deterministic_columns_sha256(
                capture_trace.parse_trace(trace, len(plain) // 256))
        except (BuildFail, capture_trace.CaptureFail) as exc:
            return {"id": "smoke", "set": "smoke", "verdict": "NOT_RUN",
                    "detail": str(exc)}
    same = {"pcm_matches_committed": plain == frozen,
            "traced_equals_untraced": plain == traced,
            "trace_columns_match_committed":
                columns in json.dumps(meta)}
    return {"id": "smoke", "set": "smoke", "pcm_sha256": sha(plain),
            "verdict": "IDENTICAL" if all(same.values()) else "DIFFERENT",
            **same}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--oracle", type=Path, required=True)
    parser.add_argument("--oracle-arg", action="append", default=[],
                        help="extra flag passed to the binary (controls)")
    parser.add_argument("--source", type=Path, action="append", default=[],
                        help="wrapper source file whose sha256 is recorded")
    parser.add_argument("--toolchain", default="unrecorded",
                        help="compiler version line used for the build")
    parser.add_argument("--voice-archive", type=Path)
    parser.add_argument("--jobs", type=int, default=4)
    parser.add_argument("--json", type=Path)
    args = parser.parse_args(argv)
    if not args.oracle.is_file():
        print(f"oracle_rebuild_check: NOT_RUN — no binary at {args.oracle}",
              file=sys.stderr)
        return 2
    pin = json.loads((REPO / "reference" / "oracle-identity.json").read_text(
        encoding="utf-8"))["binary"]["sha256"]
    binary = sha256_file(args.oracle)
    if binary == pin:
        print("oracle_rebuild_check: NOT_RUN — this IS the pinned binary; "
              "use tools/n08_challenge.py", file=sys.stderr)
        return 2
    cmd = [str(args.oracle.resolve()), *args.oracle_arg]
    manifest = json.loads((DEFAULT_OUT / "manifest.json").read_text(
        encoding="utf-8"))
    spec = json.loads((REPO / "spec" / "release-vectors-v1.json").read_text(
        encoding="utf-8"))
    challenge = {c["id"] for c in spec["challenge_set"]["registry_cases"]}
    source = CaseSource()
    with ThreadPoolExecutor(args.jobs) as pool:
        rows = [check_smoke(cmd), *pool.map(
            lambda c: check_case(cmd, source, c, challenge,
                                 args.voice_archive),
            manifest["covered"]["cases"])]
    counts = {v: sum(r["verdict"] == v for r in rows)
              for v in ("IDENTICAL", "DIFFERENT", "NOT_RUN")}
    record = {
        "schema": SCHEMA,
        "scope": "Unpinned rebuild vs committed vectors. Not a capability "
                 "stamp, not an R02 re-pin, not original-DX7 fidelity.",
        "binary_sha256": binary, "pinned_binary_sha256": pin,
        "binary_matches_pin": False, "oracle_args": args.oracle_arg,
        "toolchain": args.toolchain,
        "wrapper_sources": {p.name: sha256_file(p) for p in args.source},
        "voice_archive_sha256": sha256_file(args.voice_archive)
        if args.voice_archive else None,
        "bundle_sha256": manifest["bundle_sha256"],
        "summary": counts, "cases": rows,
    }
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(record, indent=2) + "\n",
                             encoding="utf-8")
    print(f"oracle_rebuild_check: binary {binary[:12]} (NOT the pin "
          f"{pin[:12]}): {counts}")
    for row in rows:
        if row["verdict"] != "IDENTICAL":
            print(f"  {row['verdict']} [{row['id']}] "
                  f"{row.get('detail') or ''} first divergence "
                  f"{row.get('first_divergent_sample')}")
    if counts["DIFFERENT"]:
        return 1
    return 0 if counts["IDENTICAL"] else 2


if __name__ == "__main__":
    sys.exit(main())
