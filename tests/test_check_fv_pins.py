"""FV installer and provenance gate (#226, #277).

Pin changes run against untouched copies of the three committed reports
and the request. Only the report error controls edit those copies.
"""

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
CHECKER = REPO_ROOT / "tools/check_fv_pins.py"
REQUIREMENTS = "requirements-fv.txt"
EVIDENCE = Path("evidence/t1-functional")
REPORTS = ("report.json", "control-H07_MUTATE_GLITCH.json",
           "control-H07_MUTATE_SUM_ORDER.json")


class CheckFvPinsTestCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="fv-pins-check-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.pins = self.root / REQUIREMENTS
        self.evidence = self.root / EVIDENCE
        shutil.copyfile(REPO_ROOT / REQUIREMENTS, self.pins)
        shutil.copytree(REPO_ROOT / EVIDENCE, self.evidence)

    def run_check(self, expected, *, real_tree=False):
        cmd = [sys.executable, CHECKER]
        if not real_tree:
            cmd += ["--repo-root", self.root]
        proc = subprocess.run(cmd, capture_output=True, text=True)
        self.assertEqual(proc.returncode, expected, proc.stdout + proc.stderr)
        if expected == 0:
            self.assertIn("PASS", proc.stdout)
            self.assertIn("2 FV pin(s) x 3 committed report(s)", proc.stdout)
            self.assertIn("1 skipped without provenance: "
                          "evidence/t1-functional/request.json", proc.stdout)
        else:
            self.assertNotIn("PASS", proc.stdout + proc.stderr)
            self.assertIn("NOT_RUN" if expected == 2 else "FAIL", proc.stderr)
        return proc

    def test_make_targets_share_requirements(self):
        proc = subprocess.run(
            ["make", "-Bn", "functional-verification",
             "functional-verification-controls"],
            cwd=REPO_ROOT, check=True, capture_output=True, text=True)
        installs = [line.split() for line in proc.stdout.splitlines()
                    if line.startswith("uv pip install ")]
        self.assertEqual(len(installs), 1, proc.stdout)
        self.assertIn(installs[0][-2], ("-r", "--requirements"))
        self.assertEqual(installs[0][-1], REQUIREMENTS)
        self.assertFalse(any("==" in arg for arg in installs[0]))

    def test_real_tree_agrees(self):
        self.run_check(0, real_tree=True)

    def test_matching_pins_without_makefile_skip_request(self):
        self.run_check(0)

    def test_reordered_pins_with_comments_have_identical_counts(self):
        baseline = self.run_check(0)
        lines = self.pins.read_text(encoding="utf-8").splitlines()
        reordered = "\n\n# FV tools\n".join(reversed(lines))
        self.pins.write_text(
            f'\n  # "cocotb==9.9.9"\n  {reordered}  \n', encoding="utf-8")
        self.assertEqual(self.run_check(0).stdout, baseline.stdout)

    def test_commented_pins_cannot_pass_even_with_legacy_makefile(self):
        (self.root / "Makefile").write_text(
            'FV_PINS = "klayout-tools==0.8.0" "cocotb==2.1.0"\n',
            encoding="utf-8")
        for comments in ('# klayout-tools==0.8.0\n# cocotb==2.1.0\n',
                         '# "klayout-tools==0.8.0" "cocotb==2.1.0"\n'):
            with self.subTest(comments=comments):
                self.pins.write_text(comments, encoding="utf-8")
                self.assertIn(REQUIREMENTS, self.run_check(2).stderr)

    def assert_bump_fails(self, old, new, field, recorded):
        pins = self.pins.read_text(encoding="utf-8")
        self.pins.write_text(pins.replace(old, new), encoding="utf-8")
        errors = self.run_check(1).stderr
        for name in REPORTS:
            with self.subTest(report=name):
                line = next((s for s in errors.splitlines() if name in s), "")
                self.assertIn(field, line)
                self.assertIn(recorded, line)
                self.assertIn(new, line)
        self.assertNotIn("request.json", errors)
        self.assertIn("make functional-verification", errors)
        self.assertIn("functional_verification.py --venv .venv-fv --write",
                      errors)
        self.assertIn("--control H07_MUTATE_GLITCH --write", errors)
        self.assertIn("--control H07_MUTATE_SUM_ORDER --write", errors)

    def test_bumped_klayout_pin_fails(self):
        self.assert_bump_fails("klayout-tools==0.8.0", "klayout-tools==0.9.0",
                               "provenance.klt_version", "klt 0.8.0")

    def test_bumped_cocotb_pin_fails(self):
        self.assert_bump_fails("cocotb==2.1.0", "cocotb==2.2.0",
                               "environment.cocotb_version", "2.1.0")

    def test_missing_requirements_could_not_run(self):
        self.pins.unlink()
        self.assertIn(REQUIREMENTS, self.run_check(2).stderr)

    def test_quoted_makefile_comment_cannot_supply_missing_pins(self):
        # The original false PASS from #277.
        (self.root / "Makefile").write_text(
            'FV_PINS = # "klayout-tools==0.8.0" "cocotb==2.1.0"\n',
            encoding="utf-8")
        self.pins.unlink()
        self.assertIn(REQUIREMENTS, self.run_check(2).stderr)

    def test_empty_or_incomplete_requirements_could_not_run(self):
        for pins in ("", "\n  \n", "klayout-tools==0.8.0\n"):
            with self.subTest(pins=pins):
                self.pins.write_text(pins, encoding="utf-8")
                self.assertIn(REQUIREMENTS, self.run_check(2).stderr)

    def test_bad_active_line_prevents_partial_success(self):
        pins = self.pins.read_text(encoding="utf-8")
        for line in ("cocotb-garbage", '"cocotb==2.1.0"', "cocotb>=2.1.0",
                     "klayout-tools==0.8.0 cocotb==2.1.0", "iverilog==13.0",
                     "cocotb==2.2.0"):
            with self.subTest(line=line):
                self.pins.write_text(f"{pins}\n{line}\n", encoding="utf-8")
                errors = self.run_check(2).stderr
                self.assertIn(REQUIREMENTS, errors)
                self.assertIn(line, errors)

    def test_no_provenance_bearing_report_could_not_run(self):
        for name in REPORTS:
            (self.evidence / name).unlink()
        self.assertIn("provenance", self.run_check(2).stderr)

    def test_missing_evidence_dir_could_not_run(self):
        shutil.rmtree(self.evidence)
        self.assertIn(str(EVIDENCE), self.run_check(2).stderr)

    def test_report_errors_fail_alongside_valid_controls(self):
        path = self.evidence / "report.json"
        report = json.loads(path.read_text(encoding="utf-8"))
        for data, reason in (
            ("{not json", "not readable JSON"),
            ("[]", "not a JSON object"),
            (json.dumps(dict(report, provenance={})), "provenance.klt_version"),
            (json.dumps(dict(report, provenance={"klt_version": "0.8.0"})),
             '"klt <version>"'),
            (json.dumps({"provenance": report["provenance"]}),
             "no environment"),
            (json.dumps(dict(report, environment={})),
             "environment.cocotb_version"),
        ):
            with self.subTest(reason=reason):
                path.write_text(data, encoding="utf-8")
                errors = self.run_check(1).stderr
                self.assertIn("report.json", errors)
                self.assertIn(reason, errors)


if __name__ == "__main__":
    unittest.main()
