#!/usr/bin/env python3
"""H08 pin-level integration evidence runner.

Model (per issue #30 acceptance + docs/H08-PIN.md):
  PRIMARY   pin-decoded I2S stream == flat-interface H07 tap stream,
            byte-exact, for each committed H07 case (same logical command
            sequence, same pinned core). This is the "behavior identical via
            serialized pins" acceptance.
  INFO      pin stream vs the COMMITTED H07 golden, reported separately:
            a committed golden that no longer matches a fresh rerun of the
            flat bench against the pinned core is an H07-side evidence
            staleness finding (recorded), not an H08 defect.
  STATUS    pin-run meta: overrun/overflow = 0 (matrix), structural BCLK
            period 8 / LRCLK period 512 (as-built findings F-I2S-1/2).
  INJ       corrupted / truncated / invalid SPI transactions
            (bench vector protocol: P/C/E/S/T/R/W/Q/X/V/Y/Z):
              trunc47    live 47-bit (undersized) frame: DUT latches no
                         frame (bit_cnt restarts at next cs_fall) -> run
                         must equal the control vector (frame absent) and
                         the forensic frame-latch count must match.
              f0         full 48-bit F=0 frame sent in patch-write shape:
                         must be a no-op (stream == control, FRESH kept).
              freshctl   FRESH status bit stays 1 after F=0-only traffic
                         and clears to 0 after one accepted write
                         (partial/incomplete state observable via status).
              ovf        DEC-014 overflow lifecycle (issue #350; was a
                          reset-only sticky check before): a rate-violating
                          Y burst (20 ps/bit < 194 boundary) fills the
                          depth-168 event queue and the next, identifiable
                          write is REJECTED at evq_full. Through complete
                          SPI status responses (Q): OVERFLOW reads 1 once,
                          then 0 without pad reset (clear-on-read); a
                          second forced drop reads 1 again then 0; the
                          rejected event's retry is admitted and applied
                          (event-queue pop trace) exactly once; a drop
                          made coincident with a status-read's consume
                          cycle (K: directed injection of the DUT's skid-
                          stage rejection terms) stays visible in the NEXT
                          status response; the pad reset (Z) canary and
                          FRESH re-arm are retained independently. The
                          bench traces every transaction-end MISO snapshot
                          (snap), rejection (ovfrej) and pop (evpop).
                          Control: the same vector on a
                          -DH08_MUTATE_OVF_RESET_ONLY build must FAIL the
                          clear-on-read assertion (reset-only OVERFLOW).
              ovf-combined
                          one CS window carrying a rejected 48-bit write
                          frame followed by 32 idle clocks (a status read
                          at its end): the word sampled during the write
                          clocks predates the drop (F-STA-1) and reads 0,
                          so the drop must survive that consume and read 1
                          in the next status response, then 0. A second
                          combined transfer starts with a pending drop:
                          clocks 1-32 report it during the harmless write,
                          clocks 49-80 shift zero and CS release clears it.
                          (The depth-7 skid overflow is unreachable at any
                          SCK rate: drained every tick, pushed at >= 194
                          clk/tx - finding F-OVF-1.)
              partial    first half of a patch block + commit: partial
                         image must be observable (stream differs from
                         full) and pin/flat must stay identical.
  Icarus shadow: NOT_RUN in this environment (iverilog 13.0 / 14.0-devel
  crash in codegen on dx7_core elaboration — documented in the summary;
  a test that cannot run is never a pass).

Usage:  python3 tools/h08_pin_check.py [--cases C1,C2] [--skip-inj]
"""
import argparse, json, os, re, shutil, subprocess, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
H07 = os.path.join(ROOT, "evidence", "h07-core", "runs")
OUT = os.path.join(ROOT, "evidence", "h08-pin", "runs")
RES = os.path.join(ROOT, "results", "h08")
BLD = os.path.join(ROOT, "build", "h08")
FLAT = os.path.join(BLD, "simtbH.obj", "simtbH")
PIN = os.path.join(BLD, "simtbA.obj", "simtbA")
PIN_CTL = os.path.join(BLD, "simtbA-ctl.obj", "simtbA")
RTL = [os.path.join(ROOT, "rtl", f) for f in
       ("dx7_core.v", "env_unit.v", "alg_router.v")]

def core_sha():
    import hashlib
    return hashlib.sha256(open(os.path.join(ROOT, "rtl", "dx7_core.v"), "rb")
                          .read()).hexdigest()


def build_if_stale(top, bench_rtls, exe, defines=()):
    srcs = RTL + bench_rtls
    new = max(os.path.getmtime(s) for s in srcs)
    if os.path.exists(exe) and os.path.getmtime(exe) >= new:
        return
    os.makedirs(os.path.dirname(exe), exist_ok=True)
    cmd = ["verilator", "--binary", "--timing", "-j", "2", "--Wno-fatal",
           "--timescale-override", "1ns/1ps", "--x-initial", "0",
           "--x-assign", "unique", "-Mdir", os.path.dirname(exe),
           "-o", os.path.basename(exe), "--top-module", top] + list(defines) + srcs
    r = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
    if r.returncode != 0 or not os.path.exists(exe):
        print("FATAL build (%s):\n%s" % (top, r.stdout[-3000:]),
              file=sys.stderr)
        sys.exit(2)

ALL_CASES = ["dir-base",
             "alg4-fb0", "alg4-fb3", "alg4-fb7",
             "alg6-fb0", "alg6-fb3", "alg6-fb7",
             "bd-coarse0", "bd-coarse31", "bd-detune0", "bd-detune14"]


class SimulationError(Exception):
    """A bench did not finish or did not produce a complete sample stream."""


def run_sim(exe, vec, actual, meta, timeout=2400):
    # Each invocation starts with an empty staging directory. A failed
    # simulation must never be graded against a previously published trace.
    cmd = [exe, "+vectors=" + os.path.relpath(vec, ROOT),
           "+actual=" + os.path.relpath(actual, ROOT),
           "+meta=" + os.path.relpath(meta, ROOT)]
    try:
        proc = subprocess.run(cmd, cwd=ROOT, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise SimulationError(f"{actual}: {exc}") from exc
    done = re.search(r"^DONE (?:tb_dx7_core [^\n]* )?samples=(\d+)\b",
                     proc.stdout, re.MULTILINE)
    if proc.returncode or "FAIL tb_" in proc.stdout or not done:
        raise SimulationError(f"{actual}: bench did not complete (exit {proc.returncode})"
                              f"\n{proc.stdout[-2000:]}")
    samples = int(done[1])
    if (samples <= 0 or parse_meta(meta).get("samples") != str(samples)
            or not os.path.isfile(actual) or os.path.getsize(actual) != 4 * samples):
        raise SimulationError(f"{actual}: expected fresh metadata and {samples} i32 samples")
    return proc.stdout


def h07_vector(case):
    d = os.path.join(H07, "verilog-accept-dev-" + case)
    v = os.path.join(d, "vector.txt")
    if not os.path.exists(v):
        print("FATAL missing committed H07 vector: %s" % v, file=sys.stderr)
        sys.exit(2)
    return v, d

TRACE_KEYS = ("snap", "ovfrej", "evpop", "kinject", "uread", "uack", "qextended")


def parse_meta(path):
    m = {"qreads": []}
    for k in TRACE_KEYS:
        m[k + "s"] = []
    if os.path.exists(path):
        for line in open(path):
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            k, _, v = line.partition(" ")
            if k == "qread":
                m["qreads"].append(v)
            elif k in TRACE_KEYS:
                m[k + "s"].append(v)
            else:
                m[k] = v
    return m


def snaps_of(m):
    """snap lines -> list of dicts (word, ovf_before, ovf_nxt, st_read,
    ovf_set, bit_cnt, frame, off)."""
    out = []
    for t in m.get("snaps", []):
        f = t.split()
        out.append({"word": f[0], "ovf_before": int(f[1]), "ovf_nxt": int(f[2]),
                    "st_read": int(f[3]), "ovf_set": int(f[4]),
                    "bit_cnt": int(f[5]), "frame": int(f[6]), "off": int(f[7])})
    return out

def cmp_bytes(a, b):
    if not (os.path.exists(a) and os.path.exists(b)):
        return None
    la = open(a, "rb").read()
    lb = open(b, "rb").read()
    if len(la) != len(lb):
        return ("len", len(la), len(lb))
    for i in range(len(la)):
        if la[i] != lb[i]:
            return ("diff", i)
    return ("identical", len(la))

def status_bits(q):
    """qread word -> dict of the decoded status bits (bit layout traced:
    {D7,1,stun[19],queue[18],ovf[17],fresh[16],frame[15:0]} — wait: per
    dx7_core source: {8'hD7, 4'h1, st_stun, st_queue, st_overflow,
    st_fresh, frame_ctr} so bits 19,18,17,16."""
    v = int(q, 16)
    return {"stun": (v >> 19) & 1, "queue": (v >> 18) & 1,
            "ovf": (v >> 17) & 1, "fresh": (v >> 16) & 1,
            "frame": v & 0xFFFF}

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cases", default=",".join(ALL_CASES))
    ap.add_argument("--skip-inj", action="store_true")
    ap.add_argument("--skip-build", action="store_true")
    ap.add_argument("--skip-control", action="store_true",
                    help="skip the -DH08_MUTATE_OVF_RESET_ONLY control build")
    ap.add_argument("--skip-long-inj", action="store_true",
                    help="carry the committed trunc47 / f0 / partial evidence over "
                         "instead of re-running those full-length renders; the "
                         "short injections (freshctl, ovf, ovf-combined, control) "
                         "still run")
    args = ap.parse_args()
    cases = list(dict.fromkeys(c for c in args.cases.split(",") if c))
    os.makedirs(OUT, exist_ok=True)
    os.makedirs(RES, exist_ok=True)
    prev = {}
    prev_path = os.path.join(RES, "summary.json")
    if os.path.exists(prev_path):
        prev = json.load(open(prev_path))
    cur_core = core_sha()
    if not args.skip_build:
        build_if_stale("tb_dx7_core",
                       [os.path.join(ROOT, "rtl", "tb_dx7_core.v")], FLAT)
        build_if_stale("tb_synth_top",
                       [os.path.join(ROOT, "rtl", "synth_top.v"),
                        os.path.join(ROOT, "rtl", "tb_synth_top.v")], PIN)
        if not args.skip_control:
            build_if_stale("tb_synth_top",
                           [os.path.join(ROOT, "rtl", "synth_top.v"),
                            os.path.join(ROOT, "rtl", "tb_synth_top.v")], PIN_CTL,
                           defines=["-DH08_MUTATE_OVF_RESET_ONLY"])

    os.makedirs(BLD, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=BLD, prefix="run-") as stage:
        try:
            summ = run_checks(args, cases, prev, cur_core, stage)
        except SimulationError as exc:
            print(f"FAIL {exc}\nPrevious evidence retained.", file=sys.stderr)
            return 1
        shutil.copytree(stage, OUT, dirs_exist_ok=True)
        with tempfile.NamedTemporaryFile(mode="w", dir=RES, delete=False) as f:
            json.dump(summ, f, indent=1)
        os.replace(f.name, prev_path)

    verdicts = summ["verdicts"]
    for v in verdicts:
        print("%-20s %-11s %s" % (v["name"], v["status"], v["detail"]))
    passed = sum(v["status"] == "PASS" for v in verdicts)
    failed = sum(v["status"] not in ("PASS", "NOT_RUN") for v in verdicts)
    print(f"TOTAL {len(verdicts)}  PASS {passed}  FAIL {failed}")
    return int(bool(failed))


def run_checks(args, cases, prev, cur_core, stage):
    results = {}
    verdicts = []

    # ---------------- committed H07 matrix ----------------
    # Cases not selected for this refresh are carried over from the committed
    # summary and reported NOT_RUN on the current core (never a pass).
    def carry(name, verdict, reason):
        row = dict(prev.get("runs", {}).get(name, {}))
        row.update(refreshed_on_current_core=False, note=reason)
        results[name] = row
        verdicts.append((verdict, "NOT_RUN", reason))

    for case in ALL_CASES:
        if case not in cases:
            carry(case, "case:" + case, "omitted from --cases")
    for case in cases:
        if case not in ALL_CASES:
            print("FATAL unknown case %s" % case, file=sys.stderr)
            sys.exit(2)
        r = os.path.join(stage, case)
        os.makedirs(r, exist_ok=True)
        hvec, hd = h07_vector(case)
        g = os.path.join(hd, "actual.i32")
        shutil.copy(hvec, os.path.join(r, "vector.txt"))
        shutil.copy(g, os.path.join(r, "golden-committed.i32"))

        fout = run_sim(FLAT, hvec, os.path.join(r, "flat.i32"),
                       os.path.join(r, "flat.meta"))
        pout = run_sim(PIN, hvec, os.path.join(r, "pin.i32"),
                       os.path.join(r, "pin.meta"))
        open(os.path.join(r, "log-flat.txt"), "w").write(fout)
        open(os.path.join(r, "log-pin.txt"), "w").write(pout)

        pm = parse_meta(os.path.join(r, "pin.meta"))
        fm = parse_meta(os.path.join(r, "flat.meta"))
        cf = cmp_bytes(os.path.join(r, "pin.i32"), os.path.join(r, "flat.i32"))
        cg = cmp_bytes(os.path.join(r, "pin.i32"), g)
        bad = []
        if cf is None or cf[0] != "identical":
            bad.append("pin != flat: %s" % (cf,))
        for k in ("samples", "overrun", "overflow"):
            if k not in fm or pm.get(k) != fm[k]:
                bad.append("pin meta %s=%s flat %s" %
                           (k, pm.get(k), fm.get(k)))
        if pm.get("overrun") != "0" or pm.get("overflow") != "0":
            bad.append("pin overrun/overflow set: %s / %s" %
                       (pm.get("overrun"), pm.get("overflow")))
        if pm.get("bclk_period") != "8" or pm.get("lr_period") != "512":
            bad.append("pin bclk/lr period %s/%s" %
                       (pm.get("bclk_period"), pm.get("lr_period")))
        status = "FAIL" if bad else "PASS"
        verdicts.append((
            "case:%s" % case, status,
            "; ".join(bad) if bad else
            "pin==flat byte-exact (%d samples); committed golden %s" %
            (int(pm["samples"]),
             "identical" if cg and cg[0] == "identical" else
             ("diff@%s" % (cg[1],) if cg and cg[0] == "diff" else str(cg)))))
        results[case] = {"pin_vs_flat": cf,
                         "pin_vs_committed_golden": cg,
                         "pin_samples": pm.get("samples"),
                         "flat_samples": fm.get("samples"),
                         "pin_overrun": pm.get("overrun"),
                         "pin_overflow": pm.get("overflow"),
                         "pin_qread_last": pm["qreads"][-1]
                         if pm["qreads"] else None,
                         "refreshed_on_current_core": True,
                         "core_sha256": cur_core}

    # ---------------- injections ----------------
    if args.skip_inj:
        for name in ("trunc47", "f0", "freshctl", "ovf", "ovf-combined", "partial"):
            carry("inj-" + name, "inj:" + name, "omitted by --skip-inj")
    if args.skip_inj or args.skip_control:
        carry("control-ovf-reset-only", "control:ovf-reset-only", "control omitted")

    if not args.skip_inj:
        base_vec, _ = h07_vector("dir-base")
        lines = [l for l in open(base_vec).read().splitlines() if l]
        pidx = [i for i, l in enumerate(lines) if l.startswith("P ")]
        ci = next(i for i, l in enumerate(lines) if l == "C" or l.startswith("C "))
        pblk = [i for i in pidx if i < ci]

        def pfields(line):
            # "P <addr:2> <data:8>"
            addr = line[2:4]; data = line[5:13]
            return addr, data

        # --- trunc47: the last P line becomes a 47-bit frame (X)
        if args.skip_long_inj:
            carry("inj-trunc47", "inj:trunc47", "omitted by --skip-long-inj")
        else:
            # --- trunc47: the last P line becomes a 47-bit frame (X)
            ti = pblk[-1]
            addr, data = pfields(lines[ti])
            v_trunc = lines[:ti] + ["X 1 %s %s 47" % (addr, data)] + \
                lines[ti+1:]
            v_ctrl = lines[:ti] + lines[ti+1:]
            r = os.path.join(stage, "inj-trunc47"); os.makedirs(r, exist_ok=True)
            vt = os.path.join(r, "vec-trunc.txt"); vc = os.path.join(r, "vec-ctrl.txt")
            open(vt, "w").write("\n".join(v_trunc) + "\n")
            open(vc, "w").write("\n".join(v_ctrl) + "\n")
            fout = run_sim(FLAT, vc, os.path.join(r, "flat.i32"),
                           os.path.join(r, "flat.meta"))
            pout = run_sim(PIN, vt, os.path.join(r, "pin.i32"),
                           os.path.join(r, "pin.meta"))
            poutc = run_sim(PIN, vc, os.path.join(r, "pin-ctrl.i32"),
                            os.path.join(r, "pin-ctrl.meta"))
            open(os.path.join(r, "log.txt"), "w").write(
                "== trunc ==\n" + pout + "== ctrl ==\n" + poutc)
            mtr = re.search(r"frame_latches=(\d+)", pout)
            mct = re.search(r"frame_latches=(\d+)", poutc)
            frc_t = int(mtr.group(1)) if mtr else None
            frc_c = int(mct.group(1)) if mct else None
            cf = cmp_bytes(os.path.join(r, "pin.i32"),
                           os.path.join(r, "pin-ctrl.i32"))
            cf2 = cmp_bytes(os.path.join(r, "pin.i32"), os.path.join(r, "flat.i32"))
            bad = []
            if cf is None or cf[0] != "identical":
                bad.append("trunc run != control: %s" % (cf,))
            if cf2 is None or cf2[0] != "identical":
                bad.append("trunc run != flat: %s" % (cf2,))
            if frc_t is None or frc_c is None or frc_t != frc_c:
                bad.append("frame-latch count %s vs %s (trunc must not latch)"
                           % (frc_t, frc_c))
            verdicts.append(("inj:trunc47", "FAIL" if bad else "PASS",
                             "; ".join(bad) if bad else
                             "47-bit frame latches nothing: stream==control"
                             "==flat, latches %s==%s" % (frc_t, frc_c)))
            results["inj-trunc47"] = {"pin_vs_ctrl": cf, "pin_vs_flat": cf2,
                                      "frc_trunc": frc_t, "frc_ctrl": frc_c}

        # --- f0: last P line becomes a full 48-bit F=0 frame (V)
        if args.skip_long_inj:
            carry("inj-f0", "inj:f0", "omitted by --skip-long-inj")
        else:
            # --- f0: last P line becomes a full 48-bit F=0 frame (V)
            v_f0 = lines[:ti] + ["V %s %s" % (addr, data)] + lines[ti+1:]
            r = os.path.join(stage, "inj-f0"); os.makedirs(r, exist_ok=True)
            open(os.path.join(r, "vec-f0.txt"), "w").write("\n".join(v_f0) + "\n")
            shutil.copy(vc, os.path.join(r, "vec-ctrl.txt"))
            pout = run_sim(PIN, os.path.join(r, "vec-f0.txt"),
                           os.path.join(r, "pin.i32"),
                           os.path.join(r, "pin.meta"))
            poutc = run_sim(PIN, os.path.join(r, "vec-ctrl.txt"),
                            os.path.join(r, "pin-ctrl.i32"),
                            os.path.join(r, "pin-ctrl.meta"))
            open(os.path.join(r, "log.txt"), "w").write(pout)
            cf = cmp_bytes(os.path.join(r, "pin.i32"),
                           os.path.join(r, "pin-ctrl.i32"))
            bad = []
            if cf is None or cf[0] != "identical":
                bad.append("F=0 frame altered stream: %s" % (cf,))
            verdicts.append(("inj:f0", "FAIL" if bad else "PASS",
                             "; ".join(bad) if bad else
                             "F=0 frame is a no-op (stream==control)"))
            results["inj-f0"] = {"pin_vs_ctrl": cf}

        # --- freshctl: FRESH bit observability (status bit 16)
        r = os.path.join(stage, "inj-freshctl"); os.makedirs(r, exist_ok=True)
        open(os.path.join(r, "vec-f0.txt"), "w").write(
            "Q\nQ\nV 10 00000001\nQ\nQ\nW 8\n")
        open(os.path.join(r, "vec-wr.txt"), "w").write(
            "Q\nQ\nP 10 00000001\nQ\nQ\nW 8\n")
        pout = run_sim(PIN, os.path.join(r, "vec-f0.txt"),
                       os.path.join(r, "pin-f0.i32"),
                       os.path.join(r, "pin-f0.meta"))
        poutc = run_sim(PIN, os.path.join(r, "vec-wr.txt"),
                        os.path.join(r, "pin-wr.i32"),
                        os.path.join(r, "pin-wr.meta"))
        mf = parse_meta(os.path.join(r, "pin-f0.meta"))
        mw = parse_meta(os.path.join(r, "pin-wr.meta"))
        sf = [status_bits(q) for q in mf["qreads"]]
        sw = [status_bits(q) for q in mw["qreads"]]
        # reads: 1: stale-0 (loaded at reset), 2: status after txn1 (post-Q1),
        # 3: after txn3 (post V/P), 4: after txn5 (final pre-loop), + end read
        q_f_last = sf[-1] if sf else None
        q_w_last = sw[-1] if sw else None
        bad = []
        if q_f_last is None or q_w_last is None:
            bad.append("qread missing (f0=%s wr=%s)" % (q_f_last, q_w_last))
        else:
            if q_f_last["fresh"] != 1:
                bad.append("FRESH not 1 after F=0-only traffic: %s"
                           % mf["qreads"][-1])
            if not (q_f_last["ovf"] == 0 and q_f_last["queue"] == 0):
                bad.append("unexpected bits after F=0-only: %s"
                           % mf["qreads"][-1])
            if q_w_last["fresh"] != 0:
                bad.append("FRESH not cleared by accepted write: %s"
                           % mw["qreads"][-1])
        verdicts.append(("inj:freshctl", "FAIL" if bad else "PASS",
                         "; ".join(bad) if bad else
                         "FRESH stays 1 (F=0-only), clears on accepted write"))
        results["inj-freshctl"] = {
            "qreads_f0": mf["qreads"], "qreads_wr": mw["qreads"]}

        # --- ovf: DEC-014 overflow lifecycle (issue #350): explicit
        # rejection of an identifiable write, clear-on-read, second drop,
        # retry applied exactly once, coincident drop, pad-reset canary
        r = os.path.join(stage, "inj-ovf"); os.makedirs(r, exist_ok=True)
        ov = os.path.join(r, "vec.txt")
        open(ov, "w").write(
            "Q\nQ\n"          # [0] canary, [1] post-reset fresh=1
            "G 1\n"           # next frame start: the burst cannot straddle a tick
            "Y 0 168 30 00000001\n"  # 168 rate-violating no-op events fill evq
            "Y 0 1 00 00006464\n"    # identifiable note-on (note 100): rejected
            "X 1 10 00000001 47\n"  # truncated write after the drop
            "X 1 10 00000001 32\n"  # status length, but write flag set
            "Q 40\n"          # F=0 with extra clocks shifts status without acknowledging
            "Q\nQ\n"          # [2] OVERFLOW=1, [3] OVERFLOW=0 (clear-on-read)
            "G 1\n"           # tick: the 168 queued entries are applied
            "E 0 00 00006464\n"      # host retry at compliant speed: admitted
            "G 1\n"           # tick: the retry is applied exactly once
            "Q\nQ\n"          # [4], [5] OVERFLOW=0
            "G 1\n"
            "Y 0 169 30 00000001\n"  # second forced drop (169th into a full queue)
            "Q\nQ\n"          # [6] OVERFLOW=1 again, [7] OVERFLOW=0
            "W 1\n"           # let the previous synchronized CS release finish
            "K\n"             # arm a drop coincident with the next read's consume
            "Q\nQ\nQ\n"       # [8] stale 0, [9] OVERFLOW=1 (coincident drop),
                             # [10] OVERFLOW=0 (consumed)
            "Z 60\n"          # pad reset clears sticky flags
            "Q\nQ\nW 8\n")    # [11] canary, [12] fresh=1 ovf=0
        pout = run_sim(PIN, ov, os.path.join(r, "pin.i32"),
                       os.path.join(r, "pin.meta"))
        open(os.path.join(r, "log.txt"), "w").write(pout)
        mo = parse_meta(os.path.join(r, "pin.meta"))
        st = [status_bits(q) for q in mo["qreads"]]
        snaps = snaps_of(mo)
        rej = [t.split() for t in mo["ovfrejs"]]
        pops = [t.split() for t in mo["evpops"]]
        bad = []
        if mo.get("overrun") != "0":
            bad.append("st_overrun forensic: %s" % mo.get("overrun"))
        if len(st) < 13:
            bad.append("need >=13 status reads, got %d" % len(st))
        else:
            if st[1]["fresh"] != 1 or st[1]["ovf"] != 0:
                bad.append("post-reset status not fresh/clean: %s" % mo["qreads"][1])
            # clear-on-read: 1 on the first read after the drop, 0 on the next
            if st[2]["ovf"] != 1:
                bad.append("OVERFLOW not set after the forced drop: %s" % mo["qreads"][2])
            if st[3]["ovf"] != 0:
                bad.append("OVERFLOW not cleared on read (reset-only behavior): %s"
                           % mo["qreads"][3])
            if [s["ovf"] for s in st[4:6]] != [0, 0]:
                bad.append("OVERFLOW re-set after the retry: %s"
                           % [mo["qreads"][i] for i in (4, 5)])
            # second drop
            if st[6]["ovf"] != 1 or st[7]["ovf"] != 0:
                bad.append("second drop not reported then cleared: %s"
                           % [mo["qreads"][i] for i in (6, 7)])
            # K is armed between transactions, after the prior CS release.
            # The drop on read 8 must be visible on read 9 and consumed there.
            if [s["ovf"] for s in st[8:11]] != [0, 1, 0]:
                bad.append("coincident drop not visible in the next status response: %s"
                           % [mo["qreads"][i] for i in (7, 8, 9, 10)])
            if len(mo["kinjects"]) != 1:
                bad.append("coincident-drop injection did not fire: %s" % (mo["kinjects"],))
            if mo["qreads"][11] != "0x00000000":
                bad.append("post-pad-reset canary not 0x00000000: %s" % mo["qreads"][11])
            if st[12]["fresh"] != 1 or st[12]["ovf"] != 0:
                bad.append("FRESH not restored / OVERFLOW not cleared by pad reset: %s"
                           % mo["qreads"][12])
        # the identifiable rejected write and its retry
        rej_id = [t for t in rej if t[0] == "00" and t[1] == "00006464"]
        pop_id = [t for t in pops if t[0] == "00" and t[1] == "00006464"]
        if len(rej_id) != 1:
            bad.append("identifiable write 00/00006464 rejected %d times (need 1)"
                       % len(rej_id))
        if len(pop_id) != 1:
            bad.append("retried write 00/00006464 applied %d times (exactly-once needs 1)"
                       % len(pop_id))
        elif rej_id and int(pop_id[0][2]) <= int(rej_id[0][3]):
            bad.append("retry applied in frame %s, not after the rejection in frame %s"
                       % (pop_id[0][2], rej_id[0][3]))
        # status snapshot / clear trace at the SPI interface: the read that
        # returned 1 captured it before the clear, and the clear happened at
        # that read's transaction end (st_read) with no drop that cycle
        consumed = [x for x in snaps if x["st_read"] == 1 and x["ovf_before"] == 1
                    and x["ovf_nxt"] == 0 and x["ovf_set"] == 0]
        coincident = [x for x in snaps if x["st_read"] == 1 and x["ovf_set"] == 1
                      and x["ovf_before"] == 0 and x["ovf_nxt"] == 1]
        set_snaps = [x for x in snaps if x["ovf_set"] == 1 and x["ovf_before"] == 0
                     and x["ovf_nxt"] == 1 and x["st_read"] == 0]
        for length in (32, 47):
            if not any(x["bit_cnt"] == length and x["st_read"] == 0
                       and x["ovf_before"] == x["ovf_nxt"] == 1 for x in snaps):
                bad.append("missing retained OVERFLOW after %d-bit write" % length)
        extended = [q.split() for q in mo["qextendeds"]]
        if (len(extended) != 1 or extended[0][0] != "40"
                or status_bits(extended[0][1])["ovf"] != 1
                or not any(x["bit_cnt"] == 40 and x["st_read"] == 0
                           and x["ovf_before"] == x["ovf_nxt"] == 1 for x in snaps)):
            bad.append("40-clock F=0 poll did not return and retain OVERFLOW")
        if len(consumed) < 3:
            bad.append("fewer than 3 traced consume snapshots: %d" % len(consumed))
        if len(set_snaps) < 2:
            bad.append("fewer than 2 traced set snapshots: %d" % len(set_snaps))
        if len(coincident) != 1:
            bad.append("coincident set+consume snapshot not traced exactly once: %s"
                       % (coincident,))
        if [x for x in snaps if x["st_read"] == 0 and x["ovf_before"] == 1 and x["ovf_nxt"] == 0]:
            bad.append("a non-read transaction consumed OVERFLOW: %s" % [x["word"] for x in snaps if x["st_read"] == 0 and x["ovf_before"] == 1 and x["ovf_nxt"] == 0])
        verdicts.append(("inj:ovf", "FAIL" if bad else "PASS",
                         "; ".join(bad) if bad else
                         "EVQ rejection of an identifiable write reads OVERFLOW=1 "
                         "then 0 without pad reset (qread2/3); second drop 1 then 0 "
                         "(qread6/7); retry admitted and applied exactly once "
                         "(evpop frame %s); coincident drop visible in the next "
                         "response (qread9=1, qread10=0); pad-reset canary and "
                         "FRESH re-arm retained (qread11/12); OVERRUN never"
                         % (pop_id[0][2] if pop_id else "?")))
        results["inj-ovf"] = {"qreads": mo["qreads"], "ureads": mo["ureads"],
                              "qextended": mo["qextendeds"],
                              "kinjects": mo["kinjects"],
                              "rejected": mo["ovfrejs"],
                              "pops_of_retried": pop_id,
                              "consume_snapshots": len(consumed),
                              "set_snapshots": len(set_snaps),
                              "coincident_snapshots": len(coincident),
                              "trace": [l.rstrip("\n") for l in
                                        open(os.path.join(r, "pin.meta"))
                                        if l.split(" ")[0] in TRACE_KEYS]}

        # --- ovf control: the same vector on the reset-only build must
        # FAIL the clear-on-read assertion (retained failing trace)
        if not args.skip_control:
            cdir = os.path.join(r, "control-reset-only")
            os.makedirs(cdir, exist_ok=True)
            cout = run_sim(PIN_CTL, ov, os.path.join(cdir, "pin.i32"),
                           os.path.join(cdir, "pin.meta"))
            open(os.path.join(cdir, "log.txt"), "w").write(cout)
            mc = parse_meta(os.path.join(cdir, "pin.meta"))
            sc = [status_bits(q) for q in mc["qreads"]]
            control_fails = (len(sc) > 3 and sc[2]["ovf"] == 1
                             and sc[3]["ovf"] == 1)
            cdetail = ("reset-only OVERFLOW holds through the consuming read "
                       "(qread3=%s): the clear-on-read assertion FAILS on the "
                       "control as required" % mc["qreads"][3] if control_fails
                       else "CONTROL DEFECT: the reset-only build did not fail the "
                       "clear-on-read assertion (qreads %s)" % (mc["qreads"],))
            verdicts.append(("control:ovf-reset-only",
                             "PASS" if control_fails else "FAIL", cdetail))
            results["control-ovf-reset-only"] = {"qreads": mc["qreads"],
                                                 "detail": cdetail}

        # --- ovf-combined: a rejected write frame + status clocks in one
        # CS window; the drop must survive that transaction's consume
        r = os.path.join(stage, "inj-ovf-combined"); os.makedirs(r, exist_ok=True)
        ov = os.path.join(r, "vec.txt")
        open(ov, "w").write(
            "Q\nQ\n"
            "G 1\n"
            "Y 0 168 30 00000001\n"
            "U 0 00 00006465\n"   # rejected during the window; uread is stale
            "Q\nQ\n"              # OVERFLOW=1 (drop survived), then 0
            "Y 0 1 00 00006466\n"  # pre-existing drop before the next U
            "U 1 10 00000000\n"   # harmless patch write and acknowledgement
            "Q\nW 8\n")
        pout = run_sim(PIN, ov, os.path.join(r, "pin.i32"),
                       os.path.join(r, "pin.meta"))
        open(os.path.join(r, "log.txt"), "w").write(pout)
        mu = parse_meta(os.path.join(r, "pin.meta"))
        su = [status_bits(q) for q in mu["qreads"]]
        uu = [status_bits(q) for q in mu["ureads"]]
        snapsu = snaps_of(mu)
        bad = []
        if mu.get("overrun") != "0":
            bad.append("st_overrun forensic: %s" % mu.get("overrun"))
        if [word["ovf"] for word in uu] != [0, 1]:
            bad.append("write clocks did not report the two pre-transaction OVERFLOW states: %s"
                       % (mu["ureads"],))
        if len(su) < 4 or su[2]["ovf"] != 1 or su[3]["ovf"] != 0:
            bad.append("drop during the consuming transaction not reported next then cleared: %s"
                       % [mu["qreads"][i] for i in range(2, min(4, len(su)))])
        if mu["uacks"] != ["0x00000000", "0x00000000"]:
            bad.append(f"combined acknowledgement clocks shifted {mu['uacks']}")
        if len(su) < 5 or su[4]["ovf"] != 0:
            bad.append("pre-existing OVERFLOW was not cleared by combined acknowledgement")
        if not any(t.startswith("00 00006466") for t in mu["ovfrejs"]):
            bad.append("missing rejection before the second combined transfer")
        held = [x for x in snapsu if x["st_read"] == 1 and x["ovf_set"] == 0
                and x["ovf_before"] == 1 and x["ovf_nxt"] == 1]
        if len(held) != 1:
            bad.append("the consume with an intra-transaction drop did not hold OVERFLOW in the snapshot trace: %s"
                       % (held,))
        if not [t for t in mu["ovfrejs"] if t.startswith("00 00006465")]:
            bad.append("combined write 00/00006465 was not rejected at evq_full")
        verdicts.append(("inj:ovf-combined", "FAIL" if bad else "PASS",
                         "; ".join(bad) if bad else
                         "rejected write inside a write+status window: the in-window "
                         "read returns the stale word (ovf=0), the drop survives that "
                         "consume and reads 1 next, then 0. A prior drop reads 1 during "
                         "the next write, 0 on the trailing clocks and 0 on the next poll"))
        results["inj-ovf-combined"] = {"qreads": mu["qreads"], "ureads": mu["ureads"],
                                       "rejected": mu["ovfrejs"],
                                       "uacks": mu["uacks"], "held_consume_snapshots": len(held)}

        # --- partial: drop the first half of the patch block, commit
        if args.skip_long_inj:
            carry("inj-partial", "inj:partial", "omitted by --skip-long-inj")
        else:
            half = len(pblk) // 2
            drop = set(pblk[:half])
            v_part = [l for i, l in enumerate(lines) if i not in drop]
            r = os.path.join(stage, "inj-partial"); os.makedirs(r, exist_ok=True)
            open(os.path.join(r, "vec.txt"), "w").write("\n".join(v_part) + "\n")
            full_pin = os.path.join(r, "full-pin.i32")
            if "dir-base" in cases:
                shutil.copy(os.path.join(stage, "dir-base", "pin.i32"), full_pin)
            else:
                run_sim(PIN, base_vec, full_pin, os.path.join(r, "full-pin.meta"))
            fout = run_sim(FLAT, os.path.join(r, "vec.txt"),
                           os.path.join(r, "flat.i32"),
                           os.path.join(r, "flat.meta"))
            pout = run_sim(PIN, os.path.join(r, "vec.txt"),
                           os.path.join(r, "pin.i32"),
                           os.path.join(r, "pin.meta"))
            open(os.path.join(r, "log.txt"), "w").write(pout)
            cf = cmp_bytes(os.path.join(r, "pin.i32"), os.path.join(r, "flat.i32"))
            cfull = cmp_bytes(os.path.join(r, "pin.i32"),
                              os.path.join(r, "full-pin.i32"))
            bad = []
            if cf is None or cf[0] != "identical":
                bad.append("pin != flat for partial patch: %s" % (cf,))
            if cfull is None or cfull[0] == "identical":
                bad.append("partial-commit stream identical to full (unobservable)")
            verdicts.append(("inj:partial", "FAIL" if bad else "PASS",
                             "; ".join(bad) if bad else
                             "partial image observable (diff@%s) and pin==flat"
                             % ((cfull[1],) if cfull
                                and cfull[0] == "diff" else "-")))
            results["inj-partial"] = {"pin_vs_flat": cf, "pin_vs_full": cfull}

    # ---------------- summary ----------------
    for row in results.values():
        if row.get("refreshed_on_current_core") is not False:
            row["core_sha256"] = cur_core
            row["refreshed_on_current_core"] = True
    summ = {"verdicts": [{"name": n, "status": s, "detail": d}
                         for (n, s, d) in verdicts],
            "core_sha256": {"rtl/dx7_core.v": cur_core},
            "simulator": {"tool": "verilator",
                          "version": (subprocess.run(["verilator", "--version"],
                                              capture_output=True, text=True)
                                       .stdout.strip().splitlines()[0])},
            "runs": results,
            "chassis_synth": prev.get("chassis_synth", "NOT_RUN"),
            "iverilog_elaboration": prev.get("iverilog_elaboration", "NOT_RUN"),
            "iverilog_shadow": "NOT_RUN",
            "iverilog_reason": ("Icarus shadow execution is not viable for the "
                                "16-case matrix in budget: measured vvp "
                                "throughput - a 2688-sample (42-frame) prefix of "
                                "one case was still incomplete after 25 minutes "
                                "(killed; the same prefix runs in seconds under "
                                "Verilator), so the full matrix under vvp would "
                                "take days. Elaboration passes; Verilator is the "
                                "sole executing tool. A test that cannot run is "
                                "never a pass.")}
    return summ

if __name__ == "__main__":
    sys.exit(main())