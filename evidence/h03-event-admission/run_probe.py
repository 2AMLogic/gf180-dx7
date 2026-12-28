"""Build and run the H03 SPI event-admission Verilator probe (issues #339,
#350; DR-0015 / DR-0016).

Modes:
  --write   compile tb_event_admission.sv, run all probe scenarios, and write
            evidence/h03-event-admission/results.json
  --check   compile and re-run all probe scenarios, comparing the build
            options, source hashes and frame-by-frame results. Build parallelism
            (-j) may vary by host. The recorded Verilator version describes the
            original capture so other versions can also check the same results.
            Exits 2 on missing verilator and 3 on a failed bench build (before
            any probe case runs), so the caller can tell a bench that could
            not run from one that ran and disagreed.

Since #350 every case also asserts the DEC-014 commit boundary (no pop in
frame N of an event admitted in frame N; the read pointer never moves without
a pop; the commit set is spent exactly), and four `tick_edge` cases land one
identifiable event whose SPI completion falls one clock before / on / one
clock after frame_tick or during the drain of a full commit set, against a
second core that receives everything but that write: the first compute sample
the two cores differ on must be sample 0 of the frame after the one the event
was received in.  A negative-control build (-DH03_MUTATE_DRAIN_UNTIL_EMPTY,
the pre-#350 schedule) is compiled and run as well; its failing assertion and
trace are retained under `negative_controls` and the probe FAILS if the
control does not fail.

Stdlib only.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
EVIDENCE_DIR = Path(__file__).resolve().parent
TB_PATH = EVIDENCE_DIR / "tb_event_admission.sv"
RESULTS_PATH = EVIDENCE_DIR / "results.json"
BUILD_DIR = Path("build/h03-admission")
CONTROL_DEFINE = "H03_MUTATE_DRAIN_UNTIL_EMPTY"
CONTROL_BUILD_DIR = Path("build/h03-admission-ctl")
CONTROL_CASES = ("carry_replenish_337", "tick_edge_drain", "sim_pop_reject_170")


class BuildFailure(RuntimeError):
    """The Verilator bench build failed, so no probe case has run."""

    EXIT_CODE = 3


SOURCES = (
    "rtl/dx7_core.v",
    "rtl/env_unit.v",
    "rtl/alg_router.v",
    "src/gf180_dx7/host.py",
    "evidence/h03-event-admission/tb_event_admission.sv",
)

CASES = (
    {
        "id": "burst_100_sustained",
        "plusargs": ["+burst=100"],
        "patch": "sustained_op6_l99",
        "stimulus": "16 voices pre-occupied (notes 40..55), then 100 back-to-back raw SEC=0 EA_NOTEON writes at 194-clk spacing starting at Frame 2 offset 32671 (straddling Frame 2 -> Frame 3)",
    },
    {
        "id": "burst_168_sustained",
        "plusargs": ["+burst=168"],
        "patch": "sustained_op6_l99",
        "stimulus": "16 voices pre-occupied (notes 40..55), then 168 back-to-back raw SEC=0 EA_NOTEON writes at 194-clk spacing starting at Frame 2 offset 32671 (exact EVQ_DEPTH fill)",
    },
    {
        "id": "burst_169_sustained",
        "plusargs": ["+burst=169"],
        "patch": "sustained_op6_l99",
        "stimulus": "16 voices pre-occupied (notes 40..55), then 169 back-to-back raw SEC=0 EA_NOTEON writes at 194-clk spacing starting at Frame 2 offset 32671 (168 admitted, 169th rejected at evq_full)",
    },
    {
        "id": "burst_100_reset_patch",
        "plusargs": ["+burst=100", "+reset_patch"],
        "patch": "silent_reset_patch",
        "stimulus": "16 voices pre-occupied under silent reset patch (note_silent=0xffff), then 100 raw SEC=0 EA_NOTEON writes; allocator rejects steals in 2 clk without completing strikes",
    },
    {
        "id": "phase_max_170",
        "plusargs": ["+mode=phase_max"],
        "patch": "sustained_op6_l99",
        "stimulus": "170 back-to-back raw EA_NOTEON writes starting at Frame 2 offset 32575: 169 skid pushes land in Frame 3 at offsets 0, 194, ..., 32592 (all admitted; the first completed on the Frame 2 tick and is applied in Frame 3), and the 170th lands across the boundary at Frame 4 offset 18 and is carried to Frame 5 (not applied in Frame 4)",
    },
    {
        "id": "skid_straddle_169",
        "plusargs": ["+mode=skid_straddle"],
        "patch": "sustained_op6_l99",
        "stimulus": "169 back-to-back raw EA_NOTEON writes starting at Frame 2 offset 32574: completion #0 lands at Frame 2 offset 32767 (skid_close=1 across boundary), drains at Frame 3 offset 0 before F_EVPOP (popped in Frame 3), followed by 168 completions/drains in Frame 3 with zero overflow",
    },
    {
        "id": "sim_pop_reject_170",
        "plusargs": ["+mode=sim_pop_reject"],
        "patch": "sustained_op6_l99",
        "stimulus": "170 back-to-back raw EA_NOTEON writes starting at Frame 2 offset 32751: 168 writes fill EVQ in Frame 3 (offsets 176..32574); write #169 completes at Frame 4 offset 0 (= 32768 from Frame 3 start) and drains at Frame 4 offset 1 simultaneously with wc_pop_fire, where evq_full rejects it (DR-0015); write #170 at offset 194 drains at 195 after the pop freed a slot and is admitted; the host retries the rejected note 100 at Frame 4 offset 1000; both frame-4 admissions are applied in Frame 5 and the retry exactly once",
    },
    {
        "id": "carry_replenish_337",
        "plusargs": ["+mode=carry_replenish"],
        "patch": "sustained_op6_l99",
        "stimulus": "337 back-to-back raw EA_NOTEON writes starting at Frame 2 offset 32752: 168 writes fill EVQ in Frame 3; 169 writes complete in Frame 4 (offsets 1..32593, drains 2..32594); Frame 4 spends exactly its 168-entry commit set (no accepted frame-4 arrival is applied in frame 4) and, since nothing is popped before the frame ends, the 169th arrival meets the still-full queue and is rejected at evq_full (DR-0015); Frame 5 applies the 168 carried entries",
    },
    {
        "id": "carry_cc123_337",
        "plusargs": ["+mode=carry_cc123"],
        "patch": "sustained_op6_l99",
        "stimulus": "Same 337-write carry_replenish sequence and timing, with the first raw note-on replaced by CC123 (all notes off). Frame 4 spends its 168-entry commit set (167 note-ons + the CC123) and rejects the 169th same-frame arrival; Frame 5 applies the 168 carried note-ons.",
    },
    {
        "id": "tick_edge_before",
        "plusargs": ["+mode=tick_edge", "+edge=before"],
        "patch": "sustained_op6_l99",
        "stimulus": "One CC120 (all sound off) write whose synchronized 48th SCK rise falls at Frame 3 offset 32766, one core clock before frame_tick, so skid push is on the tick and EVQ admission at 4/0; a second core receives the same stimulus without that write",
    },
    {
        "id": "tick_edge_on",
        "plusargs": ["+mode=tick_edge", "+edge=on"],
        "patch": "sustained_op6_l99",
        "stimulus": "One CC120 write completing on the frame_tick cycle (Frame 3 offset 32767): skid push follows at 4/0, EVQ admission at 4/1 and application at 4/2; control core without the write",
    },
    {
        "id": "tick_edge_after",
        "plusargs": ["+mode=tick_edge", "+edge=after"],
        "patch": "sustained_op6_l99",
        "stimulus": "One CC120 write completing one core clock after frame_tick (Frame 4 offset 0): it drains into evq at offset 2, after the commit set was captured, so it must wait for the next frame tick; control core without the write",
    },
    {
        "id": "tick_edge_drain",
        "plusargs": ["+mode=tick_edge", "+edge=drain"],
        "patch": "sustained_op6_l99",
        "stimulus": "168 note-ons fill the queue in Frame 3 (Frame 4 commit set 168) and one CC120 completes at Frame 4 offset 492 while F_EVPOP is spending that set: it is admitted at offset 494 and must not be applied until Frame 5; control core receives the 168 note-ons but not the CC120",
    },
)

NOT_RUN_CASES = (
    {
        "id": "clk_12m288_rtl_probe",
        "clock_hz": 12288000,
        "status": "NOT_RUN",
        "reason": "rtl/dx7_core.v hardcodes sample_clk to 0..511 (512 core clocks/sample = 32,768 clocks/frame, the 24.576 MHz @ 48 kHz design point); no 256-clock/sample 12.288 MHz @ 48 kHz RTL configuration exists, and changing RTL scheduling is out of scope for issue #339.",
    },
    {
        "id": "skid_fifo_stage_overflow_compliant_sck",
        "clock_hz": 24576000,
        "status": "NOT_RUN",
        "reason": "Under compliant SPI timing (>= 194 core clocks/transaction) and unconditional 1-write/clock skid drain, skid_cnt never exceeds 1 (depth 8), so skid_full rejection is unreachable without violating SCK <= f_core/4 (rate-violating injection is covered separately by H08).",
    },
    {
        "id": "all_patch_and_event_mix_rtl_wcet_24m576",
        "clock_hz": 24576000,
        "status": "NOT_RUN",
        "reason": "The probe exercises sustained and silent-reset patches up to 168 occupied strikes/frame; an exhaustive worst-case RTL cycle proof across all 32 algorithms, 96-op AM-sensitivity exp() paths, refresh_pending, and controller/note-off interleavings was not run, so all_admissible_frames_rtl_deadline remains NO_VERDICT.",
    },
)

FRAME_RE = re.compile(r"^FRAME\s+(\d+)\s+(.*)$")
EDGE_RE = re.compile(r"^EDGE\s+(.*)$")
RETRY_RE = re.compile(r"^RETRY\s+(.*)$")


def parse_kv(line: str) -> dict[str, int | str]:
    out: dict[str, int | str] = {}
    for tok in line.split():
        k, _, v = tok.partition("=")
        out[k] = int(v) if re.fullmatch(r"-?\d+", v) else v
    return out


def parse_edge(stdout: str) -> dict | None:
    for line in stdout.splitlines():
        m = EDGE_RE.match(line.strip())
        if m:
            return parse_kv(m.group(1))
    return None


def parse_retry(stdout: str) -> dict | None:
    for line in stdout.splitlines():
        m = RETRY_RE.match(line.strip())
        if m:
            return parse_kv(m.group(1))
    return None


def boundary_verdict(run: dict) -> str:
    """DEC-014 commit boundary over the recorded frames: PASS only when
    every frame with a captured commit set spent exactly that set and
    applied nothing admitted in the same frame."""
    for fr in run["frames"]:
        if fr.get("budget", -1) < 0:
            continue
        if fr.get("pops_early", 0) != 0 or fr.get("rp_lost", 0) != 0:
            return "FAIL"
        if fr["pops_noteon"] + fr["pops_other"] != fr["budget"]:
            return "FAIL"
    edge = run.get("edge")
    if edge is not None:
        if not (edge["pop_frame"] == edge["wire_frame"] + 1
                and edge["pop_off"] == (2 if edge["case"] == "on" else 1) and edge["pops"] == 1
                and edge["diff_frame"] == edge["pop_frame"]
                and edge["diff_sample"] == 0):
            return "FAIL"
    return "PASS"


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def parse_frames(stdout: str) -> list[dict]:
    frames = []
    for line in stdout.splitlines():
        m = FRAME_RE.match(line.strip())
        if not m:
            continue
        frame_rec: dict[str, int | str | None] = {"frame": int(m.group(1))}
        for tok in m.group(2).split():
            k, v = tok.split("=", 1)
            frame_rec[k] = int(v)
        # Identify rejection stage explicitly per frame
        if frame_rec["skid_rej"] and frame_rec["evq_rej"]:
            stage = "skid_and_evq"
        elif frame_rec["skid_rej"]:
            stage = "skid_fifo"
        elif frame_rec["evq_rej"]:
            stage = "event_queue"
        else:
            stage = "none"
        frame_rec["rejection_stage"] = stage
        frames.append(frame_rec)
    if not frames:
        raise RuntimeError(f"no FRAME lines parsed from simulator output:\n{stdout}")
    return frames


def verilator_build(mdir: Path, tb: Path, jobs: int, defines: tuple[str, ...] = ()) -> str:
    build_cmd = [
        "verilator",
        "--binary",
        "--timing",
        "-j",
        str(jobs),
        "-Wno-fatal",
        "--timescale-override",
        "1ns/1ps",
        "--Mdir",
        str(mdir),
        "--top-module",
        "tb_event_admission",
        *defines,
        "rtl/dx7_core.v",
        "rtl/env_unit.v",
        "rtl/alg_router.v",
        str(tb.relative_to(REPO_ROOT)),
    ]
    proc = subprocess.run(
        build_cmd, cwd=str(REPO_ROOT), capture_output=True, text=True, check=False
    )
    if proc.returncode != 0:
        raise BuildFailure(
            f"verilator build failed (exit {proc.returncode}):\n"
            f"{proc.stdout[-2000:]}\n{proc.stderr[-2000:]}"
        )
    return shlex.join(build_cmd)


def failing_assertion(stdout: str) -> str:
    for line in stdout.splitlines():
        if "Assertion failed" in line or "%Fatal" in line or "%Error" in line:
            return line.strip()
    return "no failing assertion found in the control output"


def build_and_run(jobs: int = 2) -> dict:
    ver_out = (
        subprocess.run(
            ["verilator", "--version"], capture_output=True, text=True, check=True
        )
        .stdout.strip()
        .splitlines()[0]
    )

    (REPO_ROOT / BUILD_DIR).mkdir(parents=True, exist_ok=True)
    build_cmd = verilator_build(BUILD_DIR, TB_PATH, jobs)
    (REPO_ROOT / CONTROL_BUILD_DIR).mkdir(parents=True, exist_ok=True)
    control_build_cmd = verilator_build(
        CONTROL_BUILD_DIR, TB_PATH, jobs, (f"-D{CONTROL_DEFINE}",)
    )
    binary = BUILD_DIR / "Vtb_event_admission"
    control_binary = CONTROL_BUILD_DIR / "Vtb_event_admission"
    runs = []
    for case in CASES:
        cmd = [str(binary), *case["plusargs"]]
        r = subprocess.run(
            cmd, cwd=str(REPO_ROOT), capture_output=True, text=True, check=False
        )
        if r.returncode != 0:
            raise RuntimeError(
                f"case {case['id']} failed (exit {r.returncode}):\n"
                f"{r.stdout}\n{r.stderr}"
            )
        frames = parse_frames(r.stdout)
        edge = parse_edge(r.stdout)
        retry = parse_retry(r.stdout)
        run = {
            "id": case["id"],
            "status": "PASS",
            "clock_hz": 24576000,
            "frame_clks": 32768,
            "patch": case["patch"],
            "plusargs": case["plusargs"],
            "reproduce_cmd": shlex.join(cmd),
            "stimulus": case["stimulus"],
            "max_busy_clks": max(int(f["busy_clks"]) for f in frames),
            "min_deadline_slack_clks": min(
                32768 - int(f["busy_clks"]) for f in frames
            ),
            "final_sticky_overflow": int(frames[-1]["overflow"]),
            "final_sticky_overrun": int(frames[-1]["overrun"]),
            "evq_rejections_exercised": sum(int(f["evq_rej"]) for f in frames),
            "simultaneous_pop_rejections_exercised": sum(
                int(f["sim_pop_rej"]) for f in frames
            ),
            "commit_boundary": boundary_verdict({"frames": frames, "edge": edge}),
            "edge": edge,
            "retry": retry,
            "frames": frames,
        }
        runs.append(run)

    # negative control: the pre-#350 drain-until-empty schedule must fail
    # the commit-boundary assertions; retain the failing assertion + trace
    controls = []
    for case in CASES:
        if case["id"] not in CONTROL_CASES:
            continue
        cmd = [str(control_binary), *case["plusargs"]]
        r = subprocess.run(
            cmd, cwd=str(REPO_ROOT), capture_output=True, text=True, check=False
        )
        trace = [
            line.strip()
            for line in r.stdout.splitlines()
            if line.startswith(("EV ", "RETRY", "EDGE"))
        ]
        frames = [line.strip() for line in r.stdout.splitlines() if line.startswith("FRAME ")]
        assertion = failing_assertion(r.stdout)
        failed = r.returncode != 0 and "DEC-014 commit boundary violated" in assertion
        controls.append(
            {
                "id": case["id"],
                "define": CONTROL_DEFINE,
                "reproduce_cmd": shlex.join(cmd),
                "exit_code": r.returncode,
                "status": "PASS" if failed else "FAIL",
                "expected": "the drain-until-empty schedule fails the DEC-014 commit-boundary assertion",
                "failing_assertion": assertion,
                "frame_lines": frames,
                "trace": trace,
            }
        )

    return {
        "schema": "gf180-dx7.h03-event-admission-probe/2",
        "issue": 350,
        "supersedes_issue": 339,
        "decision_record": "docs/decision-records/0016-next-frame-commits-and-clear-on-read-overflow.md",
        "simulator": {
            "tool": "verilator",
            "version": ver_out,
            "build_command": build_cmd,
            "control_build_command": control_build_cmd,
        },
        "source_sha256": {rel: sha256_file(REPO_ROOT / rel) for rel in SOURCES},
        "verdicts": {
            "exercised_cases_24m576": "PASS",
            "commit_boundary_exercised_24m576": "PASS"
            if all(r["commit_boundary"] == "PASS" for r in runs)
            else "FAIL",
            "commit_boundary_negative_control_detected": "PASS"
            if all(c["status"] == "PASS" for c in controls)
            else "FAIL",
            "all_admissible_frames_rtl_deadline_24m576": "NO_VERDICT",
            "all_admissible_frames_rtl_deadline_12m288": "NO_VERDICT",
            "clk_12m288_rtl_execution": "NOT_RUN",
        },
        "exercised_runs": runs,
        "negative_controls": controls,
        "not_run_cases": list(NOT_RUN_CASES),
    }


def build_options(command: str) -> list[str]:
    """Keep the command fragments on either side of the numeric job count."""
    return re.split(r" -j [0-9]+ ", command, maxsplit=1)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    grp = ap.add_mutually_exclusive_group(required=True)
    grp.add_argument("--write", action="store_true", help="write results.json")
    grp.add_argument("--check", action="store_true", help="verify results.json")
    ap.add_argument("-j", "--jobs", type=int, default=2)
    args = ap.parse_args(argv)

    if not shutil.which("verilator"):
        print("NOT_RUN: verilator not found on PATH", file=sys.stderr)
        return 2

    try:
        fresh = build_and_run(jobs=args.jobs)
    except BuildFailure as exc:
        print(f"BUILD FAILURE: {exc}", file=sys.stderr)
        print(
            "no probe case ran; the toolchain-vs-project diagnosis is in "
            "tests/test_h03_admission_probe.py",
            file=sys.stderr,
        )
        return BuildFailure.EXIT_CODE
    rendered = json.dumps(fresh, indent=2) + "\n"
    if args.write:
        RESULTS_PATH.write_text(rendered, encoding="utf-8")
        print(f"wrote {RESULTS_PATH} ({len(fresh['exercised_runs'])} runs)")
    required = ("exercised_cases_24m576", "commit_boundary_exercised_24m576",
                "commit_boundary_negative_control_detected")
    for key in required:
        if fresh["verdicts"].get(key) != "PASS":
            print(f"FAIL: {key} did not pass", file=sys.stderr)
            return 1
    if args.write:
        return 0

    if not RESULTS_PATH.is_file():
        print(f"FAIL: missing {RESULTS_PATH}", file=sys.stderr)
        return 1
    committed = json.loads(RESULTS_PATH.read_text(encoding="utf-8"))
    for key in (
        "source_sha256",
        "verdicts",
        "exercised_runs",
        "negative_controls",
        "not_run_cases",
    ):
        if committed.get(key) != fresh.get(key):
            print(f"FAIL: results.json mismatch in {key}", file=sys.stderr)
            return 1
    simulator = committed.get("simulator", {})
    if simulator.get("tool") != "verilator":
        print("FAIL: simulator.tool mismatch", file=sys.stderr)
        return 1
    for key in ("build_command", "control_build_command"):
        if build_options(simulator.get(key, "")) != build_options(fresh["simulator"][key]):
            print(f"FAIL: simulator.{key} mismatch", file=sys.stderr)
            return 1
    print(
        f"h03 admission probe check PASS ({len(fresh['exercised_runs'])} runs reproduced)"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
