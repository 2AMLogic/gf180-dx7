#!/usr/bin/env python3
"""H08 pin-level integration tests (issue #30).

Covers, per the issue's acceptance:
  - the core is byte-identical to the H07-benched commit (H08 changed no
    core lines — all deviations recorded as findings, never fixes):
    frozen sha256 pins on rtl/dx7_core.v, rtl/env_unit.v,
    rtl/alg_router.v, rtl/tb_dx7_core.v;
  - the committed pin evidence reproduces at the byte level: for every
    committed H07 case the evidence dir carries the committed vector
    (hash-pinned), the committed H07 golden (hash-pinned copy), the
    rerun flat stream, and the pin stream; the runner's summary verdicts
    are all PASS and this test **recomputes** the comparisons itself
    (pin vs flat byte-exact; meta parity; the injection-suite stream and
    status checks, including the truncated-frame control pair and the
    FRESH/OVERFLOW lifecycles);
  - the as-built I2S law is recorded in every run meta (BCLK period 8,
    LRCLK period 512, first-bit delay 6 — findings F-I2S-1/2, deviations
    from the contracted 4/256 reported, not fixed);
  - the Icarus shadow is recorded as NOT_RUN with a reason (a test that
    cannot run is never a pass);
  - LIVE negative controls (wall-heavy, logic-local — the H07 pattern):
    when a locally-built pin bench is present (built on demand, git-
    ignored), the small injection vectors (f0 / freshctl / ovf /
    trunc47) are rerun **live** and must reproduce the committed
    verdicts — the undersized-frame control included;
  - provenance: the pin bench and runner are cataloged
    (local_originals, re-pinned) and the chassis `synth-top-chassis`
    component carries the adapted hash + a PASS requalification result.

Stdlib only.
"""

from contextlib import redirect_stderr
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import unittest
from unittest import mock
import tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import vlt_toolchain as VT  # noqa: E402

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUNS = os.path.join(REPO, "evidence", "h08-pin", "runs")
H07 = os.path.join(REPO, "evidence", "h07-core", "runs")
SUMMARY = os.path.join(REPO, "results", "h08", "summary.json")
REPORT = os.path.join(REPO, "docs", "H08-PIN.md")
CATALOG = os.path.join(REPO, "docs", "reuse", "catalog.json")
BIN = os.path.join(REPO, "build", "h08", "simtbA.obj", "simtbA")

# H07-pinned core: sha256 of the frozen dx7-core revision. Re-freezed three
# times since the H08 evidence below was produced -- by DR-0011 (2026-09-24,
# H10 single-driver control merge), by DR-0012 (2026-09-25, issue #98, the
# exp_t3/t4/t5 term widths) and by DR-0016 (2026-12-27, issue #350, the
# DEC-014 commit set and clear-on-read OVERFLOW). The pre-#350 matrix
# evidence stays as its historical record (marked NOT re-run in
# results/h08/summary.json); the pin here tracks the current revision.
CORE_SHA = {
    "rtl/dx7_core.v":
        "d26e8bad3efbb493e3494e15e86cf33492c75b478336f51cb62b68d132802876",
    "rtl/env_unit.v":
        "d91090cd473a4764179b87331b028dc2622e7677145e7519200fffca91f2aa28",
    "rtl/alg_router.v":
        "dda373aa918c0d6b5248b27902b8a127143daea28e69b7b63739779a7b2c467d",
    "rtl/tb_dx7_core.v":
        "e2f363f3c21f3c95caa1e73c95d066453f348ea48b263f5732c26628ea9c8fea",
}

CASES = ["dir-base", "alg4-fb0", "alg4-fb3", "alg4-fb7",
         "alg6-fb0", "alg6-fb3", "alg6-fb7",
         "bd-coarse0", "bd-coarse31", "bd-detune0", "bd-detune14"]
INJ = ["inj-trunc47", "inj-f0", "inj-freshctl", "inj-ovf", "inj-ovf-combined",
       "inj-partial"]

def sha(path):
    return hashlib.sha256(open(path, "rb").read()).hexdigest()

TRACE_KEYS = ("snap", "ovfrej", "evpop", "kinject", "uread", "uack", "qextended")


def meta(path):
    m = {"qreads": []}
    for k in TRACE_KEYS:
        m[k + "s"] = []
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

def bits(q):
    v = int(q, 16)
    return {"stun": (v >> 19) & 1, "queue": (v >> 18) & 1,
            "ovf": (v >> 17) & 1, "fresh": (v >> 16) & 1,
            "frame": v & 0xFFFF}

def cmp16(a, b):
    la = open(a, "rb").read()
    lb = open(b, "rb").read()
    assert len(la) == len(lb), (a, b, len(la), len(lb))
    for i in range(len(la)):
        if la[i] != lb[i]:
            return i
    return -1  # identical


class TestH08CorePin(unittest.TestCase):
    def test_core_sha_pin(self):
        for path, want in CORE_SHA.items():
            got = sha(os.path.join(REPO, path))
            if want is not None:
                self.assertEqual(got, want, path)


class TestH08Evidence(unittest.TestCase):
    def summary(self):
        return json.load(open(SUMMARY))

    def test_evidence_layout(self):
        for case in CASES:
            d = os.path.join(RUNS, case)
            self.assertTrue(os.path.isdir(d), "missing runs dir: " + case)
            for f in ("vector.txt", "golden-committed.i32", "flat.i32",
                      "flat.meta", "pin.i32", "pin.meta", "log-flat.txt",
                      "log-pin.txt"):
                self.assertTrue(os.path.exists(os.path.join(d, f)),
                                "%s missing %s" % (case, f))
            # vector byte-identical to the committed H07 vector
            self.assertEqual(
                sha(os.path.join(d, "vector.txt")),
                sha(os.path.join(H07, "verilog-accept-dev-" + case,
                                 "vector.txt")),
                "vector copy drifted for " + case)
            # golden copy byte-identical to the committed H07 golden
            self.assertEqual(
                sha(os.path.join(d, "golden-committed.i32")),
                sha(os.path.join(H07, "verilog-accept-dev-" + case,
                                 "actual.i32")),
                "golden copy drifted for " + case)

    def test_pin_equals_flat_recomputed(self):
        for case in CASES:
            d = os.path.join(RUNS, case)
            self.assertEqual(cmp16(os.path.join(d, "pin.i32"),
                                   os.path.join(d, "flat.i32")), -1, case)
            pm = meta(os.path.join(d, "pin.meta"))
            fm = meta(os.path.join(d, "flat.meta"))
            self.assertEqual(pm.get("samples"), fm.get("samples"), case)
            self.assertEqual(pm.get("overrun"), "0", case)
            self.assertEqual(pm.get("overflow"), "0", case)
            self.assertEqual(pm.get("bclk_period"), "8", case)
            self.assertEqual(pm.get("lr_period"), "512", case)
            self.assertEqual(pm.get("first_bit_delay"), "6", case)
            self.assertGreater(int(pm.get("samples", "-1")), 1000, case)

    def test_injection_evidence_recomputed(self):
        # trunc47: pinned streams equal control and flat; latch counts ok
        d = os.path.join(RUNS, "inj-trunc47")
        for pair in (("pin.i32", "pin-ctrl.i32"), ("pin.i32", "flat.i32"),
                     ("pin-ctrl.i32", "flat.i32")):
            self.assertEqual(cmp16(os.path.join(d, pair[0]),
                                   os.path.join(d, pair[1])), -1, pair)
        # f0: no-op
        d = os.path.join(RUNS, "inj-f0")
        self.assertEqual(cmp16(os.path.join(d, "pin.i32"),
                               os.path.join(d, "pin-ctrl.i32")), -1)
        # freshctl: FRESH 1 after F=0-only, 0 after accepted write
        d = os.path.join(RUNS, "inj-freshctl")
        mf = meta(os.path.join(d, "pin-f0.meta"))
        mw = meta(os.path.join(d, "pin-wr.meta"))
        self.assertEqual(bits(mf["qreads"][-1])["fresh"], 1)
        self.assertEqual(bits(mw["qreads"][-1])["fresh"], 0)
        self.assertEqual(mf.get("overrun"), "0")
        # ovf: DEC-014 lifecycle (issue #350) -- explicit rejection of an
        # identifiable write, clear-on-read, second drop, retry applied
        # exactly once, coincident drop visible next, pad-reset canary
        d = os.path.join(RUNS, "inj-ovf")
        mo = meta(os.path.join(d, "pin.meta"))
        st = [bits(q) for q in mo["qreads"]]
        self.assertGreaterEqual(len(st), 13)
        self.assertEqual(st[1]["fresh"], 1)
        self.assertEqual(mo["qextendeds"], ["40 " + mo["qreads"][2]])
        self.assertEqual(st[2]["ovf"], 1, "40-clock F=0 poll must preserve the forced drop")
        self.assertEqual(st[3]["ovf"], 0, "OVERFLOW must clear on read")
        self.assertEqual([s["ovf"] for s in st[4:6]], [0, 0])
        self.assertEqual((st[6]["ovf"], st[7]["ovf"]), (1, 0), "second drop")
        self.assertEqual([s["ovf"] for s in st[7:11]], [0, 0, 1, 0],
                         "coincident drop visible in the next response")
        self.assertEqual(mo["qreads"][11], "0x00000000",
                         "post-pad-reset canary (F-STA-1)")
        self.assertEqual(st[12]["fresh"], 1)
        self.assertEqual(st[12]["ovf"], 0)
        self.assertEqual(mo.get("overrun"), "0")
        self.assertEqual(len(mo["kinjects"]), 1)
        self.assertEqual([t.split()[0:2] for t in mo["ovfrejs"]
                          if t.startswith("00 00006464")], [["00", "00006464"]])
        self.assertEqual([t.split()[0:2] for t in mo["evpops"]
                          if t.startswith("00 00006464")], [["00", "00006464"]],
                         "the retried write applies exactly once")
        snaps = [[int(x) for x in t.split()[1:5]] for t in mo["snaps"]]
        self.assertTrue([x for x in snaps if x == [1, 0, 1, 0]],
                        "a consume snapshot (set -> consumed at a read end)")
        self.assertTrue([x for x in snaps if x == [0, 1, 1, 1]],
                        "the coincident set+consume snapshot")
        self.assertFalse([x for x in snaps if x[0] == 1 and x[1] == 0 and x[2] == 0],
                         "no write transaction consumes OVERFLOW")
        # the reset-only control must fail the clear-on-read assertion
        mc = meta(os.path.join(d, "control-reset-only", "pin.meta"))
        self.assertEqual(bits(mc["qreads"][3])["ovf"], 1)
        # ovf-combined: a drop inside the consuming window survives it
        d = os.path.join(RUNS, "inj-ovf-combined")
        mu = meta(os.path.join(d, "pin.meta"))
        self.assertEqual(mu["ureads"], ["0xd7140001", "0xd7160001"],
                         "write clocks 1–32 report the prior snapshot")
        self.assertEqual(mu["uacks"], ["0x00000000", "0x00000000"],
                         "acknowledgement clocks 49–80 shift zero")
        self.assertEqual(mu["qreads"][2:5], ["0xd7120001", "0xd7100001", "0xd7100001"])
        self.assertEqual([t.split()[:2] for t in mu["ovfrejs"]],
                         [["00", "00006465"], ["00", "00006466"]])
        # partial: pin==flat for the partial vector, != full stream
        d = os.path.join(RUNS, "inj-partial")
        self.assertEqual(cmp16(os.path.join(d, "pin.i32"),
                               os.path.join(d, "flat.i32")), -1)
        self.assertNotEqual(cmp16(os.path.join(d, "pin.i32"),
                                  os.path.join(d, "full-pin.i32")), -1)

    def test_omitted_case_with_previous_overrun_is_not_run(self):
        from tools import h08_pin_check as runner
        prior = self.summary()
        prior["runs"]["dir-base"]["pin_overrun"] = "1"
        prior["runs"]["dir-base"]["refreshed_on_current_core"] = True
        prior["runs"]["dir-base"]["core_sha256"] = runner.core_sha()
        with tempfile.TemporaryDirectory() as tmp, (
            mock.patch.multiple(runner, RES=tmp, OUT=os.path.join(tmp, "runs"),
                                BLD=os.path.join(tmp, "build"))
        ), mock.patch.object(sys, "argv", ["probe", "--cases", "", "--skip-inj", "--skip-build"]), (
            mock.patch.object(subprocess, "run", return_value=mock.Mock(stdout="Verilator test"))
        ):
            path = os.path.join(tmp, "summary.json")
            with open(path, "w") as f:
                json.dump(prior, f)
            self.assertEqual(runner.main(), 0)
            with open(path) as f:
                result = json.load(f)
        row = next(v for v in result["verdicts"] if v["name"] == "case:dir-base")
        self.assertEqual(row["status"], "NOT_RUN")
        self.assertEqual(result["runs"]["dir-base"]["pin_overrun"], "1")

    def test_summary_verdicts(self):
        summ = self.summary()
        vs = summ["verdicts"]
        self.assertTrue(vs, "empty verdict list")
        for v in vs:
            self.assertIn(v["status"], ("PASS", "NOT_RUN"), v)
            if v["status"] == "FAIL":
                self.fail(v)
        names = [v["name"] for v in vs]
        for want in CASES:
            self.assertIn("case:%s" % want, names)
        for want in INJ:
            self.assertIn("inj:%s" % want[4:], names)
        self.assertEqual(summ["iverilog_shadow"], "NOT_RUN")
        self.assertTrue(summ["iverilog_reason"], "NOT_RUN needs a reason")

    def test_retained_injection_provenance(self):
        summ = self.summary()
        status = {v["name"]: v["status"] for v in summ["verdicts"]}
        # ec4c406a is the producing revision for these retained artifacts.
        original = "335599eae6aada90f45c5738cf79d70098bb3a6cf97437927fcbdec10abfc917"
        for name in ("trunc47", "f0", "partial"):
            row = summ["runs"]["inj-" + name]
            if row["refreshed_on_current_core"]:
                self.assertEqual(row["core_sha256"], summ["core_sha256"]["rtl/dx7_core.v"])
            else:
                self.assertEqual(status["inj:" + name], "NOT_RUN")
                self.assertRegex(row["core_sha256"], r"^[0-9a-f]{64}$")
                if row.get("source_commit") == "ec4c406ade89318597a0a13fad076f802d307898":
                    self.assertEqual(row["core_sha256"], original)

    def test_report_anchors(self):
        txt = open(REPORT).read()
        for anchor in ("F-I2S-1", "F-I2S-2", "F-OVF-1", "F-STA-1",
                       "F-H07-STALE", "F-I2S-3",
                       "byte-identical", "NOT_RUN"):
            self.assertIn(anchor, txt, "missing report anchor: " + anchor)


class TestH08Runner(unittest.TestCase):
    def setUp(self):
        from tools import h08_pin_check as runner
        self.runner = runner
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.out = root / "runs"
        self.res = root / "results"
        # Historical PASS evidence intentionally exists at every published path.
        shutil.copytree(RUNS, self.out)
        self.res.mkdir()
        self.summary = self.res / "summary.json"
        shutil.copyfile(SUMMARY, self.summary)
        self.enterContext(mock.patch.multiple(runner, OUT=str(self.out),
                                              RES=str(self.res), BLD=str(root / "build")))

    def run_with(self, *args):
        with mock.patch.object(sys, "argv", ["probe", "--skip-build", *args]):
            return self.runner.main()

    def test_silent_clean_binaries_cannot_credit_a_previous_dir_base(self):
        err = io.StringIO()
        with mock.patch.multiple(self.runner, FLAT="/usr/bin/true", PIN="/usr/bin/true"), redirect_stderr(err):
            self.assertEqual(self.run_with("--cases", "dir-base", "--skip-inj"), 1)
        self.assertIn("dir-base/flat.i32: bench did not complete", err.getvalue())
        self.assertEqual(self.summary.read_bytes(), Path(SUMMARY).read_bytes())

    def test_failed_control_cannot_reuse_a_passing_trace(self):
        runner = self.runner
        real_run = subprocess.run

        def simulate(cmd, **kwargs):
            control = cmd[0] == runner.PIN_CTL
            if control and not writes_before_exit:
                return real_run(cmd, **kwargs)
            # Supply completed clean runs so execution reaches the failed mutant.
            args = dict(arg[1:].split("=", 1) for arg in cmd[1:])
            for key in ("actual", "meta"):
                dest = Path(kwargs["cwd"]) / args[key]
                self.assertFalse(dest.exists())
                source = self.out / ("inj-ovf/control-reset-only" if control else dest.parent.name)
                shutil.copyfile(source / dest.name, dest)
            samples = (Path(kwargs["cwd"]) / args["actual"]).stat().st_size // 4
            return subprocess.CompletedProcess(cmd, 1 if control else 0, f"DONE samples={samples}\n")

        for writes_before_exit in (False, True):
            with self.subTest(control_wrote_complete_files=writes_before_exit):
                err = io.StringIO()
                with mock.patch.object(runner, "PIN_CTL", "/usr/bin/false"), (
                    mock.patch.object(subprocess, "run", side_effect=simulate)
                ), redirect_stderr(err):
                    self.assertEqual(self.run_with("--cases", "", "--skip-long-inj"), 1)
                self.assertIn("control-reset-only/pin.i32: bench did not complete (exit 1)", err.getvalue())
                self.assertEqual(self.summary.read_bytes(), Path(SUMMARY).read_bytes())

    def test_done_without_a_complete_sample_file_is_rejected(self):
        def truncated_output(cmd, **kwargs):
            args = dict(arg[1:].split("=", 1) for arg in cmd[1:])
            root = Path(kwargs["cwd"])
            (root / args["meta"]).write_text("samples 2\n")
            (root / args["actual"]).write_bytes(bytes(4))
            return subprocess.CompletedProcess(cmd, 0, "DONE samples=2\n")

        err = io.StringIO()
        with mock.patch.object(subprocess, "run", side_effect=truncated_output), redirect_stderr(err):
            self.assertEqual(self.run_with("--cases", "dir-base", "--skip-inj"), 1)
        self.assertIn("expected fresh metadata and 2 i32 samples", err.getvalue())
        self.assertEqual(self.summary.read_bytes(), Path(SUMMARY).read_bytes())

    def test_skipping_injections_preserves_the_actual_producing_pin(self):
        prior = json.loads(self.summary.read_text())
        # Model a later successful rerun of just f0 on a new pin.
        prior["runs"]["inj-f0"] = {"core_sha256": self.runner.core_sha(),
                                   "refreshed_on_current_core": True}
        self.summary.write_text(json.dumps(prior))
        with mock.patch.object(subprocess, "run", return_value=mock.Mock(stdout="Verilator test")):
            self.assertEqual(self.run_with("--cases", "", "--skip-inj"), 0)
        summ = json.loads(self.summary.read_text())
        statuses = {v["name"]: v["status"] for v in summ["verdicts"]}
        for name in ("trunc47", "f0", "partial"):
            row = summ["runs"]["inj-" + name]
            self.assertEqual(row["core_sha256"], prior["runs"]["inj-" + name]["core_sha256"])
            self.assertFalse(row["refreshed_on_current_core"])
            self.assertEqual(statuses["inj:" + name], "NOT_RUN")


class TestH08Catalog(unittest.TestCase):
    def test_catalog_pins(self):
        c = json.load(open(CATALOG))
        lo = {e["path"]: e for e in c["local_originals"]}
        for path in ("rtl/tb_synth_top.v", "tools/h08_pin_check.py",
                     "tests/test_h08.py", "docs/H08-PIN.md"):
            self.assertIn(path, lo, path)
            self.assertEqual(lo[path]["sha256"],
                             sha(os.path.join(REPO, path)), path)
        comp = {x["component"]: x for x in c["components"]}
        ch = comp["synth-top-chassis"]
        self.assertEqual(ch["requalification"]["result"].startswith("PASS"),
                         True)
        self.assertEqual(ch["adapted_sha256"]["rtl/synth_top.v"],
                         sha(os.path.join(REPO, "rtl/synth_top.v")))


class TestH08LiveControls(unittest.TestCase):
    """Live rerun of the small injection vectors (H07 wall-heavy pattern).

    Builds the pin bench on demand into the git-ignored build/ tree
    (~30 s cold, cached warm) and executes the undersized-frame
    trunc47 vector plus the f0/freshctl/ovf vectors, reproducing the
    committed verdicts on THIS machine.
    """

    def setUp(self):
        if not shutil.which("verilator"):
            self.skipTest("verilator not installed on this runner; the "
                          "executing-tool gate runs on hosts with Verilator "
                          "(NOT_RUN here, never a red error)")
        if not os.path.exists(BIN):
            # Verilator does not create nested Mdir paths; a fresh checkout
            # (CI runner, clean sync) has no build/ at all, so create it or
            # the build dies with the misleading "Can't write file".
            os.makedirs(os.path.dirname(BIN), exist_ok=True)
            cmd = ["verilator", "--binary", "--timing", "-j", "4",
                   "--Wno-fatal", "--timescale-override", "1ns/1ps",
                   "--x-initial", "0", "--x-assign", "unique",
                   "-Mdir", os.path.dirname(BIN), "-o",
                   os.path.basename(BIN), "--top-module", "tb_synth_top"]
            cmd += [os.path.join(REPO, "rtl", f) for f in
                    ("dx7_core.v", "env_unit.v", "alg_router.v",
                     "synth_top.v", "tb_synth_top.v")]
            r = subprocess.run(cmd, cwd=REPO, capture_output=True,
                               text=True)
            if r.returncode != 0 or not os.path.exists(BIN):
                # Verilator reports to stderr; surface the real cause.
                diag = (r.stderr or r.stdout)[-2000:]
                verdict, why = VT.diagnose("verilator")
                if verdict == VT.TOOLCHAIN:
                    self.skipTest("NOT_RUN (toolchain): " + why
                                  + "\nproject build diagnostic: " + diag)
                self.fail("verilator bench build failed [%s: %s]: %s"
                          % (verdict, why, diag))

    def runvec(self, vecfile, outdir, tag):
        # keep every plusarg short and relative (absolute long paths get
        # mangled through the Verilator plusarg layer on this toolchain)
        os.makedirs(outdir, exist_ok=True)
        vf = os.path.join(outdir, tag + ".txt")
        shutil.copy(vecfile, vf)
        a = os.path.join(outdir, tag + ".i32")
        m = os.path.join(outdir, tag + ".meta")
        p = subprocess.run([BIN, "+vectors=" + os.path.relpath(vf, REPO),
                            "+actual=" + os.path.relpath(a, REPO), "+meta=" + os.path.relpath(m, REPO)],
                           capture_output=True, text=True, timeout=1800,
                           cwd=REPO)
        self.assertEqual(p.returncode, 0, tag)
        self.assertNotRegex(p.stdout, r"FAIL tb_")
        return a, m, p.stdout

    def test_live_trunc47(self):
        # live undersized-frame negative control (compact, self-built):
        # a small patch block whose LAST patch write is sent as a 47-bit
        # frame (48th bit — the F latch bit — missing). A clean DUT
        # latches nothing for it: stream == control (frame absent), and
        # the forensic frame_latch count is unchanged.
        import tempfile
        base = [l for l in open(os.path.join(H07, "verilog-accept-dev-dir-base",
                                             "vector.txt")).read().splitlines() if l]
        pidx = [i for i, l in enumerate(base) if l.startswith("P ")]
        ti = min(11, len(pidx) - 1)
        ci = next(i for i, l in enumerate(base) if l == "C" or l.startswith("C "))
        assert ti < ci
        addr, data = base[ti][2:4], base[ti][5:13]
        head = [l for i, l in enumerate(base)
                if i < ti and l.startswith("P ")]
        v_trunc = head + ["X 1 %s %s 47" % (addr, data)] + ["C "] + ["W 512"]
        v_ctrl = head + ["C "] + ["W 512"]
        tmp = tempfile.mkdtemp(prefix="h08trunc")
        vt = os.path.join(tmp, "trunc.txt"); vc = os.path.join(tmp, "ctrl.txt")
        open(vt, "w").write("\n".join(v_trunc) + "\n")
        open(vc, "w").write("\n".join(v_ctrl) + "\n")
        out = os.path.join(REPO, "build", "h08", "live")
        a, m, so = self.runvec(vt, out, "trunc-q")
        ac, mc, sco = self.runvec(vc, out, "ctrl-q")
        self.assertEqual(cmp16(a, ac), -1, "live trunc47 stream drift")
        lt = re.search(r"frame_latches=(\d+)", so)
        lc = re.search(r"frame_latches=(\d+)", sco)
        self.assertIsNotNone(lt, "no forensic latch count")
        self.assertEqual(int(lt.group(1)), int(lc.group(1)),
                         "truncated frame changed the latch count")
        self.assertNotEqual(int(lc.group(1)), 0,
                            "control frames never latched (bench broken)")

    def test_live_f0_and_freshctl(self):
        # Live F=0 no-op + FRESH lifecycle (compact, self-built).
        #  f0q: a single full 48-bit F=0 frame (V) at a valid write
        #       address, no accepted writes. A clean DUT ignores the
        #       F=0 frame: stream == control (frame absent) and FRESH
        #       stays 1.
        #  wrq: the full dir-base patch (all 41 P words) + commit + the
        #       7 E note events (the actuated event path — a static
        #       patch+commit alone voices nothing), then 3000 wired
        #       samples; the first voiced sample lands at index 2508.
        #       FRESH must clear to 0 and the stream must show audio
        #       (unlike the silent ctrl/f0q baselines).
        import tempfile
        base = [l for l in open(os.path.join(H07, "verilog-accept-dev-dir-base",
                                             "vector.txt")).read().splitlines() if l]
        allp = [l for l in base if l.startswith("P ")]
        alles = [l for l in base if l.startswith("E ")]
        v_f0 = ["V 10 00000001", "W 512"]
        v_ctrl = ["W 512"]
        v_wr = allp + ["C "] + alles + ["W 3000"]
        tmp = tempfile.mkdtemp(prefix="h08f0")
        for nm, v in (("f0q", v_f0), ("f0c", v_ctrl), ("wrq", v_wr)):
            open(os.path.join(tmp, nm + ".txt"), "w").write(
                "\n".join(v) + "\n")
        out = os.path.join(REPO, "build", "h08", "live")
        a, m, _ = self.runvec(os.path.join(tmp, "f0q.txt"), out, "f0q")
        ac, mc, _ = self.runvec(os.path.join(tmp, "f0c.txt"), out, "f0c")
        aw, mw, _ = self.runvec(os.path.join(tmp, "wrq.txt"), out, "wrq")
        self.assertEqual(cmp16(a, ac), -1,
                         "F=0 frame was not ignored (stream drift)")
        self.assertEqual(meta(m)["fresh"], "1",
                         "FRESH cleared by non-accepted F=0 frame")
        self.assertEqual(meta(mw)["fresh"], "0",
                         "FRESH not cleared by accepted write")
        self.assertNotEqual(open(aw, "rb").read(), open(ac, "rb").read(),
                            "full patch + commit + events voiced nothing")

    def test_live_ovf(self):
        d = os.path.join(RUNS, "inj-ovf")
        out = os.path.join(REPO, "build", "h08", "live")
        a, m, _ = self.runvec(os.path.join(d, "vec.txt"), out, "ovf")
        mm = meta(os.path.join(out, "ovf.meta"))
        st = [bits(q) for q in mm["qreads"]]
        self.assertEqual(mm["qextendeds"], ["40 " + mm["qreads"][2]])
        self.assertEqual(st[2]["ovf"], 1, "live: 40-clock F=0 poll must preserve overflow")
        self.assertEqual(st[3]["ovf"], 0, "live: clear-on-read")
        self.assertEqual(st[9]["ovf"], 1, "live: coincident drop visible next")
        self.assertEqual(st[12]["ovf"], 0, "live: pad reset must clear")
        self.assertEqual(mm["qreads"], meta(os.path.join(d, "pin.meta"))["qreads"],
                         "live qread map must reproduce the committed one")
        self.assertEqual(mm.get("overrun"), "0")


SYNTH_EVIDENCE = os.path.join(REPO, "evidence", "h08-chassis")
H07_SYNTH_REPORT = os.path.join(REPO, "evidence", "h07-core",
                                "synth_report.json")
REMOTE_ALIAS = "repo-remote-gf180-dx7"


def _h08_synth():
    tools = os.path.join(REPO, "tools")
    if tools not in sys.path:
        sys.path.insert(0, tools)
    import h08_synth
    return h08_synth


def remote_reachable():
    """True when the heavy-execution host answers ssh (2 s budget)."""
    try:
        proc = subprocess.run(["ssh", "-o", "ConnectTimeout=2",
                               "-o", "BatchMode=yes", REMOTE_ALIAS,
                               "true"], capture_output=True, timeout=10)
        return proc.returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


class TestH08SynthStatParser(unittest.TestCase):
    """tools/h08_synth.py parse_stat: the reported area/cell/flop numbers
    must be the WHOLE-CHASSIS hierarchy totals, never a per-module block
    (issue #94; same bug and fix as H07's #82). These cases replay the
    already-committed yosys transcripts -- no synthesis, no heavy host.

    Hierarchy totals of the committed evidence/h08-chassis/yosys_full.log
    (`=== design hierarchy ===`, closed by `Chip area for top module
    '\\synth_top'` at line 132777): 23,297,622.476804 um^2, 1,014,491
    cells, 92,045 dffq_1, 5,859,658.336 um^2 sequential."""

    FULL_LOG = os.path.join(SYNTH_EVIDENCE, "yosys_full.log")
    STRIP_LOG = os.path.join(SYNTH_EVIDENCE, "yosys_strip.log")
    HIER = {"chip_area_um2": 23297622.476804,
            "cell_total": 1014491,
            "flop_total": 92045,
            "seq_area_um2": 5859658.336}
    # the pre-fix (wrong) numbers the committed report recorded:
    # alg_router's LOCAL block, the first `Chip area for module` match
    ALG_ROUTER_LOCAL_AREA = 1158154.592
    ALG_ROUTER_LOCAL_CELLS = 36803
    ALG_ROUTER_LOCAL_SEQ = 473572.6912
    # synth_top's own local block (0.0) -- the trap for a fix that
    # matches the top module's name instead of the hierarchy total
    SYNTH_TOP_LOCAL_AREA = 0.0

    def _full(self):
        if not os.path.exists(self.FULL_LOG):
            self.skipTest(f"NOT_RUN: {self.FULL_LOG} absent")
        with open(self.FULL_LOG) as f:
            return f.read()

    def test_synthparse_h08_committed_log_yields_hierarchy_totals(self):
        h = _h08_synth()
        st = h.parse_stat(self._full())
        for key, want in self.HIER.items():
            self.assertEqual(st[key], want,
                             f"{key} must be the design-hierarchy total")
        self.assertEqual(st["top_module"], "synth_top")
        self.assertEqual(
            st["cells_by_name"]["gf180mcu_fd_sc_mcu7t5v0__dffq_1"], 92045)
        self.assertEqual(st["dff_cells"],
                         {"gf180mcu_fd_sc_mcu7t5v0__dffq_1": 92045})
        self.assertEqual(sum(st["cells_by_name"].values()),
                         st["cell_total"],
                         "hierarchy cell-type lines must sum to the "
                         "hierarchy cells total (no per-module blocks "
                         "counted in)")
        self.assertIn("design hierarchy", st["totals_basis"])

    def test_synthparse_h08_does_not_report_a_per_module_block(self):
        h = _h08_synth()
        st = h.parse_stat(self._full())
        self.assertNotEqual(st["chip_area_um2"], self.ALG_ROUTER_LOCAL_AREA)
        self.assertNotEqual(st["chip_area_um2"], self.SYNTH_TOP_LOCAL_AREA)
        self.assertNotEqual(st["cell_total"], self.ALG_ROUTER_LOCAL_CELLS)
        self.assertNotEqual(st["seq_area_um2"], self.ALG_ROUTER_LOCAL_SEQ)

    def test_synthparse_h08_refuses_a_transcript_without_hierarchy(self):
        """NEGATIVE CONTROL: per-module blocks present, hierarchy section
        absent -> the parser must FAIL, not return a module number (the
        pre-fix parser returned alg_router's 1,158,154.592 here)."""
        h = _h08_synth()
        transcript = (
            "=== alg_router ===\n\n"
            "    36803 1.16E+06 cells\n"
            "     7439 4.74E+05   gf180mcu_fd_sc_mcu7t5v0__dffq_1\n\n"
            "   Chip area for module '\\alg_router': 1158154.592000\n"
            "     of which used for sequential elements: 473572.691200\n\n"
            "=== synth_top ===\n\n"
            "   Chip area for module '\\synth_top': 0.000000\n"
            "     of which used for sequential elements: 0.000000\n")
        with self.assertRaises(h.CheckFailure) as ctx:
            h.parse_stat(transcript)
        self.assertIn("top module", str(ctx.exception))

    def test_synthparse_h08_refuses_cells_without_any_chip_area(self):
        """NEGATIVE CONTROL: mapped cells but no area anchor at all."""
        h = _h08_synth()
        transcript = ("=== dx7_core ===\n\n"
                      "   170035 4.83E+06 cells\n"
                      "    49676 3.16E+06   "
                      "gf180mcu_fd_sc_mcu7t5v0__dffq_1\n")
        with self.assertRaises(h.CheckFailure):
            h.parse_stat(transcript)

    def test_synthparse_h08_refuses_top_total_without_section(self):
        """NEGATIVE CONTROL: a top-module area line with no preceding
        `=== design hierarchy ===` section must FAIL."""
        h = _h08_synth()
        transcript = ("   Chip area for module '\\alg_router': 1158154.59\n"
                      "   Chip area for top module '\\synth_top': "
                      "23297622.476804\n")
        with self.assertRaises(h.CheckFailure):
            h.parse_stat(transcript)

    def test_synthparse_h08_refuses_section_without_cells_total(self):
        """NEGATIVE CONTROL: a hierarchy section closed by a top-module
        area but missing its `cells` total line must FAIL with H08's own
        CheckFailure and #94 diagnostic (the parsing is shared with H07
        in tools/hierarchy_stat.py since issue #124)."""
        h = _h08_synth()
        transcript = ("=== design hierarchy ===\n\n"
                      "    49676 3.16E+06   "
                      "gf180mcu_fd_sc_mcu7t5v0__dffq_1\n\n"
                      "   Chip area for top module '\\synth_top': 1.0\n")
        with self.assertRaises(h.CheckFailure) as ctx:
            h.parse_stat(transcript)
        self.assertIn("'cells' total", str(ctx.exception))
        self.assertIn("(issue #94)", str(ctx.exception))

    def test_synthparse_h08_strip_log_is_empty_design(self):
        """The strip control maps NOTHING; it must stay parseable (zeros)
        or the negative control cannot be evaluated."""
        h = _h08_synth()
        if not os.path.exists(self.STRIP_LOG):
            self.skipTest(f"NOT_RUN: {self.STRIP_LOG} absent")
        with open(self.STRIP_LOG) as f:
            st = h.parse_stat(f.read())
        self.assertEqual(st["cell_total"], 0)
        self.assertEqual(st["flop_total"], 0)
        self.assertIsNone(st["chip_area_um2"])
        self.assertIn("empty design", st["totals_basis"])


class TestH08RelativeGate(unittest.TestCase):
    """gates.full_vs_h07: evaluated only on hierarchy totals of the same
    core RTL on both sides; otherwise NOT_RUN (never smoothed over)."""

    RTL = {"rtl/dx7_core.v": "a" * 64, "rtl/env_unit.v": "b" * 64,
           "rtl/alg_router.v": "c" * 64}

    def _st(self, flops, cells):
        h = _h08_synth()
        return {"flop_total": flops, "cell_total": cells,
                "chip_area_um2": 2.0e7, "totals_basis": h.HIER_BASIS}

    def _h07(self, flops, cells, tagged=True, rtl=None):
        h = _h08_synth()
        full = {"flop_total": flops, "cell_total": cells,
                "chip_area_um2": 2.4e7}
        if tagged:
            full["totals_basis"] = h.HIER_BASIS
        return {"runs": {"full": full}, "rtl": dict(rtl or self.RTL)}

    def test_h08_relative_gate_pass_and_culled(self):
        h = _h08_synth()
        g = h.relative_gate(self._st(90000, 1000000),
                            self._h07(90427, 1063163), self.RTL)
        self.assertEqual(g["status"], "PASS")
        self.assertEqual(g["flops_culled_vs_h07_top_build"], 427)
        self.assertEqual(g["cells_culled_vs_h07_top_build"], 63163)

    def test_h08_relative_gate_fails_when_chassis_exceeds_core(self):
        """NEGATIVE CONTROL: a wrapper that adds state must FAIL (b)."""
        h = _h08_synth()
        g = h.relative_gate(self._st(92045, 1000000),
                            self._h07(90427, 1063163), self.RTL)
        self.assertEqual(g["status"], "FAIL")

    def test_h08_relative_gate_not_run_on_stale_h07(self):
        """A pre-#82 (untagged) H07 report is STALE: NOT_RUN, never a
        comparison against its per-module numbers."""
        h = _h08_synth()
        g = h.relative_gate(self._st(92045, 1014491),
                            self._h07(147889, 36919, tagged=False),
                            self.RTL)
        self.assertEqual(g["status"], "NOT_RUN")
        self.assertIsNone(g["flops_culled_vs_h07_top_build"])
        self.assertTrue(any("#93" in r for r in g["not_run_reason"]))

    def test_h08_relative_gate_not_run_across_rtl(self):
        h = _h08_synth()
        other = dict(self.RTL, **{"rtl/dx7_core.v": "d" * 64})
        g = h.relative_gate(self._st(90000, 1000000),
                            self._h07(90427, 1063163, rtl=other), self.RTL)
        self.assertEqual(g["status"], "NOT_RUN")
        g = h.relative_gate(self._st(90000, 1000000),
                            self._h07(90427, 1063163), None)
        self.assertEqual(g["status"], "NOT_RUN")

    def test_h08_relative_gate_on_committed_evidence(self):
        """The H08-side recompute from the committed log, against the
        committed H07 report: NOT_RUN today (H07 STALE until #93; the two
        builds are of different core RTL since the DR-0011 refreeze)."""
        h = _h08_synth()
        log = os.path.join(SYNTH_EVIDENCE, "yosys_full.log")
        if not (os.path.exists(log) and os.path.exists(H07_SYNTH_REPORT)):
            self.skipTest("NOT_RUN: committed H08 log / H07 report absent")
        with open(log) as f:
            st = h.parse_stat(f.read())
        with open(H07_SYNTH_REPORT) as f:
            h07 = json.load(f)
        g = h.relative_gate(st, h07, h.logged_core_rtl(SYNTH_EVIDENCE, log))
        self.assertEqual(g["mapped_flops"], 92045)
        self.assertEqual(g["cell_total"], 1014491)
        if g["status"] == "NOT_RUN":
            self.assertTrue(g["not_run_reason"])
        else:
            self.assertIn(g["status"], ("PASS", "FAIL"))


class TestH08CommittedSynthReport(unittest.TestCase):
    def test_h08_committed_synth_report_is_the_hierarchy_total(self):
        """The committed report's numeric fields must be the hierarchy
        totals of its own committed transcript (issue #94). Until it is
        regenerated with the fixed parser on the heavy host it still
        carries alg_router's per-module numbers: reported as STALE /
        NOT_RUN (guarded skip naming the host), never as a pass."""
        h = _h08_synth()
        path = os.path.join(SYNTH_EVIDENCE, "synth_report.json")
        log = os.path.join(SYNTH_EVIDENCE, "yosys_full.log")
        if not (os.path.exists(path) and os.path.exists(log)):
            self.skipTest("NOT_RUN (guarded skip): no committed H08 synth "
                          f"report/log; yosys lives on {REMOTE_ALIAS}")
        with open(path) as f:
            got = json.load(f)["runs"]["full"]
        with open(log) as f:
            want = h.parse_stat(f.read())
        drift = {k: (got.get(k), want[k])
                 for k in ("chip_area_um2", "cell_total", "flop_total",
                           "seq_area_um2") if got.get(k) != want[k]}
        if drift:
            msg = ("STALE: evidence/h08-chassis/synth_report.json carries "
                   "pre-#94 parser output (recorded, hierarchy total): "
                   f"{drift}. Re-run tools/h08_synth.py on {REMOTE_ALIAS} "
                   "and commit the regenerated report.")
            if remote_reachable():
                self.fail(msg)
            self.skipTest(f"NOT_RUN (guarded skip): heavy host "
                          f"{REMOTE_ALIAS} unreachable. {msg}")


if __name__ == "__main__":
    unittest.main()