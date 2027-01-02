"""tools/oracle_rebuild_check.py: supporting comparison, never a stamp."""
import json
import stat
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools"))
import oracle_rebuild_check as orc  # noqa: E402

MANIFEST = json.loads((REPO / "reference/release/manifest.json").read_text())
CASE = next(c for c in MANIFEST["covered"]["cases"] if c["id"] == "alg-05")
VECTOR = REPO / "reference/release/vectors/alg-05.f32"

# Replays the committed vector, optionally with one sample changed.
STUB = """#!{python}
import sys
args = dict(zip(sys.argv[1::2], sys.argv[2::2]))
data = bytearray(open({vector!r}, "rb").read())
if {mutate}:
    data[4 * 1000] ^= 1
open(args["--out"], "wb").write(data)
"""


class TestOracleRebuild(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.source = orc.CaseSource()

    def stub(self, mutate):
        path = self.tmp / "oracle"
        path.write_text(STUB.format(python=sys.executable,
                                    vector=str(VECTOR), mutate=mutate))
        path.chmod(path.stat().st_mode | stat.S_IXUSR)
        return path

    def check(self, oracle, case=CASE):
        return orc.check_case([str(oracle)], self.source, case, {"alg-05"},
                              None)

    def test_identical_bytes_are_identical(self):
        self.assertEqual(self.check(self.stub(False))["verdict"], "IDENTICAL")

    def test_control_one_changed_sample_is_different(self):
        row = self.check(self.stub(True))
        self.assertEqual(row["verdict"], "DIFFERENT")
        self.assertEqual(row["first_divergent_sample"], 1000)

    def test_voice_not_matching_the_manifest_is_not_run(self):
        row = self.check(self.stub(False), {**CASE, "patch_sha256": "0" * 64})
        self.assertEqual(row["verdict"], "NOT_RUN")

    def test_archive_row_without_an_archive_is_not_run(self):
        case = next(c for c in MANIFEST["covered"]["cases"]
                    if c["origin"] == "dev32")
        self.assertEqual(self.check(self.stub(False), case)["verdict"],
                         "NOT_RUN")

    def test_missing_binary_exits_2(self):
        with mock.patch("sys.stderr"):
            self.assertEqual(
                orc.main(["--oracle", str(self.tmp / "absent")]), 2)

    def test_pinned_binary_is_refused(self):
        pin = json.loads((REPO / "reference/oracle-identity.json")
                         .read_text())["binary"]["sha256"]
        with mock.patch.object(orc, "sha256_file", return_value=pin), \
                mock.patch("sys.stderr"):
            self.assertEqual(orc.main(["--oracle", str(self.stub(False))]), 2)

    def test_no_capability_cites_the_tool(self):
        for path in ("spec/capabilities-v1.json",
                     "src/gf180_dx7/capabilities.py"):
            self.assertNotIn("oracle_rebuild", (REPO / path).read_text())


if __name__ == "__main__":
    unittest.main()
