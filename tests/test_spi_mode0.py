"""Four-state SPI regressions on the DR-0016 core and pin bench."""

import os
import shutil
import subprocess
import tempfile
import unittest

from tools import h08_pin_check as runner


@unittest.skipUnless(shutil.which("iverilog") and shutil.which("vvp"),
                     "NOT_RUN: four-state H08 pin replay requires Icarus")
class TestSpiMode0(unittest.TestCase):
    def test_rising_edge_across_core_clock_phases(self):
        with tempfile.TemporaryDirectory() as tmp:
            exe = os.path.join(tmp, "phase.vvp")
            subprocess.run(["iverilog", "-g2012", "-s", "tb_mode0_phase", "-o", exe,
                            *runner.RTL, "rtl/synth_top.v",
                            "evidence/h08-pin/tb_mode0_phase.sv"], cwd=runner.ROOT, check=True)
            run = subprocess.run(["vvp", exe], cwd=runner.ROOT, capture_output=True,
                                 text=True, timeout=60)
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
            self.assertIn("PASS mode-0 phase sweep", run.stdout)

    def test_status_and_retry_at_the_pads(self):
        with tempfile.TemporaryDirectory() as tmp:
            exe = os.path.join(tmp, "pin.vvp")
            subprocess.run(["iverilog", "-g2012", "-s", "tb_synth_top", "-o", exe,
                            *runner.RTL, "rtl/synth_top.v", "rtl/tb_synth_top.v"],
                           cwd=runner.ROOT, check=True)
            traces = {}
            for case in ("inj-ovf", "inj-ovf-combined"):
                path = os.path.join(tmp, case)
                runner.run_sim(exe, os.path.join(runner.OUT, case, "vec.txt"),
                               path + ".i32", path + ".meta")
                traces[case] = runner.parse_meta(path + ".meta")

        ovf = traces["inj-ovf"]
        self.assertEqual(ovf["qextendeds"], ["40 0xd7120001"])
        self.assertEqual(ovf["qreads"][2:4], ["0xd7120001", "0xd7100001"])
        # Icarus preserves unknown address bits from an out-of-range select.
        # Inspect every occurrence of the retry payload, including a wrong address.
        self.assertEqual([r for r in ovf["ovfrejs"] if r.split()[1] == "00006464"],
                         ["00 00006464 168 1"])
        self.assertEqual([r for r in ovf["evpops"] if r.split()[1] == "00006464"],
                         ["00 00006464 3"])
        combined = traces["inj-ovf-combined"]
        self.assertEqual(combined["ureads"], ["0xd7140001", "0xd7160001"])
        self.assertEqual(combined["uacks"], ["0x00000000", "0x00000000"])
        self.assertEqual(combined["qreads"][2:5],
                         ["0xd7120001", "0xd7100001", "0xd7100001"])
