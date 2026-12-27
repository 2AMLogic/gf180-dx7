"""N08 frozen-release tests (issue #24).

Sections:
1. Preregistration spec: thresholds frozen before challenge, binding hashes
   match the current tree (model modules, registry, numeric profile, dev32).
2. Committed bundle: manifest integrity, bundle hash recomputation, vector
   file integrity, model identity, threshold/spec binding.
3. Verification: `tools/n08_verify_release.py` PASSES on the committed
   bundle (integrity in full + a fast re-render subset); exit 2 when the
   bundle is absent.
4. Determinism: building the bundle twice produces byte-identical outputs
   (subset build; the committed full bundle was additionally rebuilt and
   diffed byte-for-byte at freeze time — recorded in docs/N08-RELEASE.md).
5. TAMPER negative control: one flipped byte in a copied vector file must
   break verification loudly, naming the case (exit 1).
6. STALE rule: a drifted model-module hash in the manifest must FAIL the
   model-identity check (bundle invalid for the changed tree).
7. Mutation battery: the committed results are bound to this bundle and
   every mutation is detected; the fast mutations are re-run LIVE and must
   be caught by the verifier naming the cases. The battery CLI resolves its
   --mutations selector against the registry before anything renders or is
   written (unknown ids and an explicitly empty selection are rejected with
   exit 2 and no report), and its exit status, console verdict and report
   share one result (issue #351).
8. Challenge record: bound to the bundle, evaluated at the frozen
   thresholds (byte-identical), every preregistered challenge case present
   with AGREE_EXACT. A NOT_RUN record does not qualify a release. An
   oracle-less challenge run writes nothing unless --record-not-run is
   given.
9. Exclusions: the indeterminate/divergent/blocked cases are recorded with
   reasons and absent from the bundle.
10. Retained archive-gated rows: without the pinned archive a dev32 row is
    guarded NOT_RUN; --retain-from carries it unchanged from a predecessor
    bundle (recorded in provenance, not in the bundle identity).

No fidelity claim: software-reference agreement only (DEC-001, plan
section 7). Stdlib-only.
"""

from __future__ import annotations

import contextlib
import hashlib
import io
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "src"))
sys.path.insert(0, str(REPO / "tools"))

import n08_build_release  # noqa: E402
import n08_challenge  # noqa: E402
import n08_verify_release  # noqa: E402
from n08_build_release import (  # noqa: E402
    DEFAULT_OUT, MODEL_MODULES, SPEC_PATH, BuildFail, CaseSource,
    build_bundle, bundle_hash, sha256_file,
)
from n08_mutations import MUTATIONS, run_battery  # noqa: E402
from n08_verify_release import verify_release  # noqa: E402

RELEASE = DEFAULT_OUT
MANIFEST = RELEASE / "manifest.json"
CHALLENGE = RELEASE / "challenge-results.json"
MUTATION_RESULTS = RELEASE / "mutation-results.json"
ARCHIVE_GATED = "dev32-03"

# Cheap preregistered cases for subset builds / re-renders in tests.
FAST_CASES = ["dir-base", "ev-repeated-note", "alg4-fb3"]
# Mutations that avoid the slow ev-sum-15 render (the committed full
# battery covers it; the live control here keeps the fast seams live).
FAST_MUTATIONS = ["param_shuffle", "wrong_gain", "broken_feedback",
                  "silent_stub"]
MUTATION_TOOL = REPO / "tools" / "n08_mutations.py"

# --mutations selectors the battery CLI must reject before anything renders
# (issue #351), each with the fragments its diagnostic must carry: the bad
# selection is named, and a known id beside a typo is not reported as bad.
REJECTED_SELECTORS = {
    "typo_alone": ("silent_stbu", ["'silent_stbu'"]),
    "typo_beside_known": ("silent_stub,silent_stbu", ["['silent_stbu']"]),
    "trailing_comma": ("silent_stub,", ["['']"]),
    "explicitly_empty": ("", ["empty"]),
    "whitespace_only": (" ", ["empty"]),
}


def _load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


@unittest.skipUnless(MANIFEST.is_file(),
                     "reference/release/manifest.json not committed")
class TestPreregistration(unittest.TestCase):
    def setUp(self):
        self.spec = _load(SPEC_PATH)
        self.manifest = _load(MANIFEST)

    def test_thresholds_frozen_before_challenge(self):
        self.assertTrue(self.spec["thresholds_frozen_before_challenge"])
        self.assertTrue(
            self.manifest["covered"]["thresholds_frozen_before_challenge"])

    def test_spec_thresholds_copied_verbatim_into_manifest(self):
        self.assertEqual(self.spec["thresholds"],
                         self.manifest["covered"]["thresholds"])

    def test_frozen_threshold_is_exact(self):
        thresholds = self.spec["thresholds"]
        self.assertEqual(thresholds["vector_conformance"]["kind"],
                         "sha256_exact")
        oracle = thresholds["model_vs_oracle"]
        self.assertEqual(oracle["kind"], "byte_identical_f32le")
        self.assertEqual(oracle["max_abs_error"], 0.0)

    def test_binding_hashes_match_current_tree(self):
        binding = self.spec["binding"]
        self.assertEqual(sha256_file(REPO / binding["registry_path"]),
                         binding["registry_sha256"])
        self.assertEqual(
            sha256_file(REPO / binding["numeric_profile_path"]),
            binding["numeric_profile_sha256"])
        self.assertEqual(sha256_file(REPO / binding["dev32_path"]),
                         binding["dev32_sha256"])
        for mod, want in binding["model_modules"].items():
            self.assertEqual(sha256_file(REPO / mod), want,
                             f"{mod} drifted from the frozen preregistration")

    def test_manifest_model_identity_matches_tree_and_spec(self):
        covered = self.manifest["covered"]
        for mod in MODEL_MODULES:
            self.assertIn(mod, covered["model_identity"]["modules"])
        self.assertEqual(covered["model_identity"]["modules"],
                         self.spec["binding"]["model_modules"])

    def test_refreeze_record_copied_verbatim_into_manifest(self):
        refreeze = self.spec.get("refreeze")
        if refreeze is None:
            self.assertNotIn("refreeze", self.manifest["covered"])
        else:
            self.assertEqual(self.manifest["covered"]["refreeze"], refreeze)


@unittest.skipUnless(MANIFEST.is_file(),
                     "reference/release/manifest.json not committed")
class TestCommittedBundle(unittest.TestCase):
    def setUp(self):
        self.manifest = _load(MANIFEST)

    def test_bundle_hash_recomputes(self):
        self.assertEqual(self.manifest["bundle_sha256"],
                         bundle_hash(self.manifest["covered"]))

    def test_vector_files_match_recorded_shas(self):
        vectors = self.manifest["covered"]["vectors"]
        self.assertTrue(vectors)
        for case_id, entry in vectors.items():
            path = RELEASE / entry["file"]
            self.assertTrue(path.is_file(), f"missing vector {entry['file']}")
            self.assertEqual(sha256_file(path), entry["sha256"], case_id)

    def test_every_case_has_a_vector_and_expected_sha(self):
        covered = self.manifest["covered"]
        for case in covered["cases"]:
            entry = covered["vectors"].get(case["id"])
            self.assertIsNotNone(entry, case["id"])
            self.assertEqual(entry["sha256"], case["expected_pcm_sha256"])

    def test_event_trace_present_and_block_aligned(self):
        for case in self.manifest["covered"]["cases"]:
            trace = case["event_trace"]
            self.assertEqual(len(trace), case["events_applied"], case["id"])
            for entry in trace:
                self.assertGreaterEqual(entry["block"], 0)
            blocks = [e["block"] for e in trace]
            self.assertEqual(blocks, sorted(blocks), case["id"])

    def test_dev_single_note_cases_record_layer_equality(self):
        spec = _load(SPEC_PATH)
        by_id = {c["id"]: c for c in self.manifest["covered"]["cases"]}
        for case_id in spec["dev_set"]["registry_single_note"]:
            self.assertTrue(by_id[case_id].get("integrated_equal"), case_id)

    def test_selection_matches_preregistration(self):
        spec = _load(SPEC_PATH)
        covered = self.manifest["covered"]
        bundled = {c["id"] for c in covered["cases"]}
        dev_ids = set(spec["dev_set"]["registry_single_note"]) \
            | set(spec["dev_set"]["registry_poly"]) \
            | {f"dev32-{i:02d}" for i in spec["dev_set"]["dev32_indices"]}
        challenge_ids = {e["id"]
                         for e in spec["challenge_set"]["registry_cases"]}
        self.assertEqual(bundled, dev_ids | challenge_ids)
        for case in covered["cases"]:
            want = "challenge" if case["id"] in challenge_ids else "dev"
            self.assertEqual(case["set"], want, case["id"])

    def test_retention_is_provenance_not_identity(self):
        covered = self.manifest["covered"]
        for case in covered["cases"]:
            self.assertNotIn("retained_from_bundle", case, case["id"])
        retained = self.manifest["provenance"].get("retained_rows", {})
        declared = (covered.get("refreeze") or {}).get(
            "predecessor_bundle_sha256")
        for case_id, bundle in retained.items():
            self.assertIn(case_id, ("dev32-03", "dev32-06", "dev32-30"))
            self.assertEqual(bundle, declared, case_id)

    def test_documented_rebuild_reproduces_the_committed_bundle_id(self):
        with tempfile.TemporaryDirectory() as raw:
            td = Path(raw)
            with mock.patch.object(n08_build_release, "DEFAULT_ARCHIVE",
                                   td / "absent.zip"):
                summary = build_bundle(
                    td / "out", retain_from=RELEASE / "manifest-dr0007.json")
            self.assertEqual(summary["n_not_run"], 0)
            self.assertEqual(summary["bundle_sha256"],
                             self.manifest["bundle_sha256"])


@unittest.skipUnless(MANIFEST.is_file(),
                     "reference/release/manifest.json not committed")
class TestVerification(unittest.TestCase):
    def test_verify_passes_on_committed_bundle(self):
        code, rows = verify_release(RELEASE, only=FAST_CASES, rerender=True)
        self.assertEqual(code, 0, [r for r in rows if r["status"] == "FAIL"])
        checks = {(r["check"], r.get("case")) for r in rows}
        for case_id in FAST_CASES:
            self.assertIn(("rerender", case_id), checks)

    def test_verify_names_missing_bundle_not_run(self):
        with tempfile.TemporaryDirectory() as td:
            code, _ = verify_release(Path(td) / "absent", rerender=False)
        self.assertEqual(code, 2)

    def test_tampered_vector_breaks_verification_naming_the_case(self):
        """Negative control: flip one byte in a copied vector; verification
        must fail loudly naming the case (issue #24 negative control)."""
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "bundle"
            build_bundle(out, only=["dir-base", "alg4-fb3"])
            tampered = Path(td) / "tampered"
            shutil.copytree(out, tampered)
            vec = tampered / "vectors" / "dir-base.f32"
            data = bytearray(vec.read_bytes())
            data[len(data) // 2] ^= 0x01
            vec.write_bytes(bytes(data))
            code, rows = verify_release(tampered, rerender=False)
            self.assertEqual(code, 1)
            fails = [r for r in rows if r["status"] == "FAIL"]
            self.assertTrue(any(r.get("case") == "dir-base"
                                and r["check"] == "vector_file"
                                for r in fails),
                            f"tamper not named: {fails}")

    def test_drifted_model_module_fails_stale(self):
        """STALE rule: any model-module change invalidates the bundle."""
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "bundle"
            build_bundle(out, only=["dir-base"])
            manifest = _load(out / "manifest.json")
            covered = manifest["covered"]
            mod = "src/gf180_dx7/model/poly.py"
            covered["model_identity"]["modules"][mod] = "0" * 64
            manifest["bundle_sha256"] = bundle_hash(covered)
            drift = Path(td) / "drift"
            drift.mkdir()
            (drift / "manifest.json").write_text(json.dumps(manifest))
            shutil.copytree(out / "vectors", drift / "vectors")
            code, rows = verify_release(drift, rerender=False)
            self.assertEqual(code, 1)
            stale = [r for r in rows if r["status"] == "FAIL"
                     and r["check"] == "model_identity"]
            self.assertTrue(stale and "STALE" in stale[0]["detail"])


def _write_predecessor(pred: Path, row: dict, vector: bytes) -> str:
    """Write a self-consistent predecessor bundle holding `row` and its
    vector; returns its bundle hash."""
    (pred / "vectors").mkdir(parents=True)
    (pred / "vectors" / f"{ARCHIVE_GATED}.f32").write_bytes(vector)
    covered = {"cases": [row], "vectors": {ARCHIVE_GATED: {
        "file": f"vectors/{ARCHIVE_GATED}.f32",
        "sha256": hashlib.sha256(vector).hexdigest(),
        "samples": len(vector) // 4, "bytes": len(vector)}}}
    manifest = {"bundle_sha256": bundle_hash(covered), "covered": covered}
    (pred / "manifest.json").write_text(json.dumps(manifest))
    return manifest["bundle_sha256"]


def _gated_row() -> dict:
    """The dev32-03 case row as this tree defines its inputs."""
    _, events, seconds, patch = CaseSource().dev32_inputs(3)
    return {"id": ARCHIVE_GATED, "set": "dev", "origin": "dev32",
            "dev32_index": 3, "patch": patch, "events": events,
            "events_sha256": hashlib.sha256(
                ("\n".join(events) + "\n").encode("utf-8")).hexdigest(),
            "render_seconds": seconds,
            "expected_pcm_sha256": hashlib.sha256(
                b"predecessor-vector").hexdigest()}


def _spec_declaring(td: Path, predecessor: str) -> Path:
    """A copy of the preregistration whose refreeze record names
    `predecessor`; every binding hash is the committed one."""
    spec = _load(SPEC_PATH)
    spec["refreeze"]["predecessor_bundle_sha256"] = predecessor
    path = td / "release-vectors-v1.json"
    path.write_text(json.dumps(spec))
    return path


class TestRetainedArchiveGatedRows(unittest.TestCase):
    """Archive-gated rows at a re-freeze (DR-0016): guarded NOT_RUN without
    the pinned archive, or carried unchanged from a named predecessor."""

    def _build(self, td: Path, *, retain_from: Path | None = None,
               spec_path: Path | None = None) -> dict:
        absent = td / "absent" / "DX7_AllTheWeb.zip"
        with mock.patch.object(n08_build_release, "DEFAULT_ARCHIVE", absent), \
                mock.patch.object(n08_build_release, "SPEC_PATH",
                                  spec_path or SPEC_PATH):
            return build_bundle(td / "out", only=[ARCHIVE_GATED],
                                retain_from=retain_from)

    def _predecessor(self, td: Path, *, mutate_row=None,
                     vector: bytes = b"predecessor-vector") -> tuple[Path, Path]:
        """(predecessor manifest, spec copy declaring it)."""
        row = _gated_row()
        if mutate_row:
            mutate_row(row)
        pred = td / "pred"
        bundle = _write_predecessor(pred, row, vector)
        return pred / "manifest.json", _spec_declaring(td, bundle)

    def _verify(self, out: Path, spec: Path):
        """Integrity-only verification against the spec copy the subset
        bundle was built from (the verifier binds the spec by path)."""
        with mock.patch.object(n08_verify_release, "SPEC_PATH", spec):
            return verify_release(out, rerender=False)

    def test_without_a_predecessor_the_row_stays_guarded_not_run(self):
        with tempfile.TemporaryDirectory() as raw:
            td = Path(raw)
            summary = self._build(td)
            covered = _load(td / "out" / "manifest.json")["covered"]
            row = covered["cases"][0]
            self.assertEqual((summary["n_not_run"], summary["n_retained"]),
                             (1, 0))
            self.assertEqual(row["status"], "NOT_RUN")
            self.assertTrue(row["archive_gated"])
            self.assertIn("--retain-from", row["retention_refused"])
            self.assertNotIn("expected_pcm_sha256", row)
            self.assertNotIn(ARCHIVE_GATED, covered["vectors"])

    def test_retain_from_carries_the_row_and_vector_unchanged(self):
        with tempfile.TemporaryDirectory() as raw:
            td = Path(raw)
            pred, spec = self._predecessor(td)
            summary = self._build(td, retain_from=pred, spec_path=spec)
            out = td / "out"
            covered = _load(out / "manifest.json")["covered"]
            row = covered["cases"][0]
            pred_row = _load(pred)["covered"]["cases"][0]
            self.assertEqual((summary["n_not_run"], summary["n_retained"]),
                             (0, 1))
            self.assertNotIn("status", row)
            self.assertEqual(row, pred_row)
            self.assertEqual(
                _load(out / "manifest.json")["provenance"]["retained_rows"],
                {ARCHIVE_GATED: _load(pred)["bundle_sha256"]})
            self.assertEqual(covered["refreeze"]["predecessor_bundle_sha256"],
                             _load(pred)["bundle_sha256"])
            self.assertEqual(
                (out / "vectors" / f"{ARCHIVE_GATED}.f32").read_bytes(),
                b"predecessor-vector")
            code, rows = self._verify(out, spec)
            self.assertEqual(code, 0,
                             [r for r in rows if r["status"] == "FAIL"])

    def test_a_tag_on_the_row_cannot_stand_in_for_the_predecessor(self):
        with tempfile.TemporaryDirectory() as raw:
            td = Path(raw)
            pred, _ = self._predecessor(
                td, mutate_row=lambda row: row.update(
                    retained_from_bundle="1" * 64))
            with self.assertRaises(BuildFail):
                self._build(td, retain_from=pred,
                            spec_path=_spec_declaring(td, "1" * 64))

    def test_retention_takes_the_vector_path_from_the_case_id(self):
        with tempfile.TemporaryDirectory() as raw:
            td = Path(raw)
            pred, _ = self._predecessor(td)
            manifest = _load(pred)
            manifest["covered"]["vectors"][ARCHIVE_GATED]["file"] = \
                "../escape.f32"
            manifest["bundle_sha256"] = bundle_hash(manifest["covered"])
            pred.write_text(json.dumps(manifest))
            with self.assertRaises(BuildFail) as ctx:
                self._build(td, retain_from=pred, spec_path=_spec_declaring(
                    td, manifest["bundle_sha256"]))
            self.assertIn("vector path", str(ctx.exception))

    def test_a_refused_row_is_reported_by_verification(self):
        with tempfile.TemporaryDirectory() as raw:
            td = Path(raw)
            self._build(td)
            code, rows = self._verify(td / "out", SPEC_PATH)
            self.assertEqual(code, 2, rows)
            self.assertEqual([(r["case"], r["status"]) for r in rows],
                             [(ARCHIVE_GATED, "NOT_RUN")])

    def test_retention_is_refused_when_the_predecessor_inputs_differ(self):
        def drift(row):
            row["events_sha256"] = "0" * 64
        with tempfile.TemporaryDirectory() as raw:
            td = Path(raw)
            pred, spec = self._predecessor(td, mutate_row=drift)
            summary = self._build(td, retain_from=pred, spec_path=spec)
            covered = _load(td / "out" / "manifest.json")["covered"]
            self.assertEqual(summary["n_retained"], 0)
            self.assertEqual(covered["cases"][0]["status"], "NOT_RUN")
            self.assertIn("different events_sha256",
                          covered["cases"][0]["retention_refused"])
            self.assertNotIn(ARCHIVE_GATED, covered["vectors"])

    def test_retain_from_must_name_the_declared_predecessor(self):
        with tempfile.TemporaryDirectory() as raw:
            td = Path(raw)
            pred, _ = self._predecessor(td)
            spec = _spec_declaring(td, "1" * 64)
            with self.assertRaises(BuildFail) as ctx:
                self._build(td, retain_from=pred, spec_path=spec)
            self.assertIn("declared by the refreeze record", str(ctx.exception))

    def test_wrong_predecessor_fails_even_when_its_row_is_incomplete(self):
        with tempfile.TemporaryDirectory() as raw:
            td = Path(raw)
            self._build(td / "first")
            with self.assertRaises(BuildFail) as ctx:
                self._build(td / "second",
                            retain_from=td / "first" / "out" / "manifest.json")
            self.assertIn("declared by the refreeze record",
                          str(ctx.exception))
            self.assertFalse(
                (td / "second" / "out" / "manifest.json").exists())

    def _cli(self, td: Path, *extra: str) -> tuple[int, str]:
        absent = td / "absent" / "DX7_AllTheWeb.zip"
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(n08_build_release, "DEFAULT_ARCHIVE", absent), \
                contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(err):
            code = n08_build_release.main(
                ["--out", str(td / "out"), "--only", ARCHIVE_GATED, *extra])
        return code, out.getvalue() + err.getvalue()

    def test_cli_reports_not_run_when_no_vector_is_produced(self):
        with tempfile.TemporaryDirectory() as raw:
            code, console = self._cli(Path(raw))
            self.assertEqual(code, 2, console)
            self.assertIn("n08_build_release: NOT_RUN", console)
            self.assertNotIn("PASS", console)

    def test_cli_fails_on_a_wrong_predecessor_before_publishing(self):
        with tempfile.TemporaryDirectory() as raw:
            td = Path(raw)
            pred, _ = self._predecessor(td)
            code, console = self._cli(td, "--retain-from", str(pred))
            self.assertEqual(code, 1, console)
            self.assertIn("declared by the refreeze record", console)
            self.assertFalse((td / "out" / "manifest.json").exists())

    def test_retention_requires_an_intact_predecessor_manifest(self):
        with tempfile.TemporaryDirectory() as raw:
            td = Path(raw)
            pred, spec = self._predecessor(td)
            manifest = _load(pred)
            manifest["covered"]["cases"][0]["render_seconds"] = 9.0
            pred.write_text(json.dumps(manifest))
            with self.assertRaises(BuildFail) as ctx:
                self._build(td, retain_from=pred, spec_path=spec)
            self.assertIn("not intact", str(ctx.exception))

    def test_retention_requires_the_predecessor_vector_bytes(self):
        with tempfile.TemporaryDirectory() as raw:
            td = Path(raw)
            pred, spec = self._predecessor(td)
            (td / "pred" / "vectors" / f"{ARCHIVE_GATED}.f32").write_bytes(
                b"predecessor-vectoR")
            with self.assertRaises(BuildFail) as ctx:
                self._build(td, retain_from=pred, spec_path=spec)
            self.assertIn("does not hash to the predecessor's recorded "
                          "sha256", str(ctx.exception))
            self.assertFalse((td / "out" / "manifest.json").exists())

    def test_tampered_retained_vector_fails_verification_naming_the_case(self):
        with tempfile.TemporaryDirectory() as raw:
            td = Path(raw)
            pred, spec = self._predecessor(td)
            self._build(td, retain_from=pred, spec_path=spec)
            vector = td / "out" / "vectors" / f"{ARCHIVE_GATED}.f32"
            vector.write_bytes(b"X" * len(b"predecessor-vector"))
            code, rows = self._verify(td / "out", spec)
            self.assertEqual(code, 1)
            self.assertTrue(any(r["check"] == "vector_file"
                                and r.get("case") == ARCHIVE_GATED
                                and r["status"] == "FAIL" for r in rows))


class TestDeterminism(unittest.TestCase):
    def test_build_twice_byte_identical(self):
        with tempfile.TemporaryDirectory() as td:
            outs = []
            for i in range(2):
                out = Path(td) / f"run{i}"
                build_bundle(out, only=FAST_CASES)
                outs.append(out)
            files = sorted(p.relative_to(outs[0])
                           for p in outs[0].rglob("*") if p.is_file())
            for rel in files:
                self.assertEqual(
                    (outs[0] / rel).read_bytes(), (outs[1] / rel).read_bytes(),
                    f"non-deterministic output: {rel}")


@unittest.skipUnless(MANIFEST.is_file(),
                     "reference/release/manifest.json not committed")
class TestMutationBattery(unittest.TestCase):
    def test_committed_results_bound_and_all_detected(self):
        self.assertTrue(MUTATION_RESULTS.is_file(),
                        "mutation-results.json not committed")
        record = _load(MUTATION_RESULTS)
        manifest = _load(MANIFEST)
        self.assertEqual(record["bundle_sha256"],
                         manifest["bundle_sha256"])
        self.assertTrue(record["all_detected"])
        committed = {m["id"] for m in MUTATIONS}
        for row in record["results"]:
            self.assertIn(row["id"], committed)
            self.assertTrue(row["detected"], row["id"])
            self.assertEqual(row["verify_exit"], 1, row["id"])
            self.assertTrue(row["mismatching_cases"], row["id"])

    def test_every_battery_mutation_is_committed(self):
        record = _load(MUTATION_RESULTS)
        self.assertEqual({m["id"] for m in MUTATIONS},
                         {r["id"] for r in record["results"]})

    def test_fast_mutations_detected_live(self):
        """Live negative controls: the fast seams must demonstrably fail
        the release verification right now, naming the cases."""
        results, problems = run_battery(RELEASE, FAST_MUTATIONS)
        self.assertEqual(problems, [])
        self.assertEqual(len(results), len(FAST_MUTATIONS))
        for row in results:
            self.assertTrue(row["detected"], row["id"])
            self.assertEqual(sorted(row["mismatching_cases"]),
                             sorted(row["cases_rendered"]), row["id"])


@unittest.skipUnless(MANIFEST.is_file(),
                     "reference/release/manifest.json not committed")
class TestMutationCliSelection(unittest.TestCase):
    """Battery CLI regression (issue #351): the --mutations selector is
    resolved against the registry before anything renders or is written,
    and the exit status, console verdict and report share one result."""

    def _run_cli(self, *argv: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, str(MUTATION_TOOL), *argv],
            capture_output=True, text=True)

    def _write_valid_report(self, out: Path) -> bytes:
        """Run the known-only control into `out`; return the valid report."""
        proc = self._run_cli("--mutations", "silent_stub", "--out", str(out))
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        return out.read_bytes()

    def _assert_rejected(self, selector: str, fragments: list[str],
                         out: Path) -> None:
        proc = self._run_cli("--mutations", selector, "--out", str(out))
        console = proc.stdout + proc.stderr
        self.assertEqual(proc.returncode, 2, console)
        self.assertIn("n08_mutations: NOT_RUN", proc.stderr, console)
        self.assertIn(repr(selector), proc.stderr, console)
        for fragment in fragments:
            self.assertIn(fragment, proc.stderr, console)
        self.assertNotIn("n08_mutations: PASS", console)
        self.assertNotIn("n08_mutations: FAIL", console)

    def test_rejected_selector_writes_no_report(self):
        for label, (selector, fragments) in REJECTED_SELECTORS.items():
            with self.subTest(label), tempfile.TemporaryDirectory() as td:
                out = Path(td) / "report.json"
                self._assert_rejected(selector, fragments, out)
                self.assertFalse(out.exists())

    def test_rejected_selector_leaves_a_prior_valid_report_untouched(self):
        for label, (selector, fragments) in REJECTED_SELECTORS.items():
            with self.subTest(label), tempfile.TemporaryDirectory() as td:
                out = Path(td) / "report.json"
                valid = self._write_valid_report(out)
                self._assert_rejected(selector, fragments, out)
                self.assertEqual(out.read_bytes(), valid)

    def test_known_only_control_records_both_cases_and_exits_zero(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "known.json"
            proc = self._run_cli("--mutations", "silent_stub",
                                 "--out", str(out))
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            self.assertIn("n08_mutations: PASS — 1/1 mutation(s) detected",
                          proc.stdout)
            record = _load(out)
            self.assertTrue(record["all_detected"])
            self.assertEqual([r["id"] for r in record["results"]],
                             ["silent_stub"])
            self.assertEqual(record["results"][0]["mismatching_cases"],
                             ["dir-base", "ev-sustain-pedal"])
            self.assertEqual(record["bundle_sha256"],
                             _load(MANIFEST)["bundle_sha256"])

    def test_omitted_selector_runs_the_whole_battery(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "all.json"
            proc = self._run_cli("--out", str(out))
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            total = len(MUTATIONS)
            self.assertIn(f"n08_mutations: PASS — {total}/{total} mutation(s) "
                          "detected", proc.stdout)
            record = _load(out)
            self.assertTrue(record["all_detected"])
            self.assertEqual([r["id"] for r in record["results"]],
                             [m["id"] for m in MUTATIONS])

    def test_mutation_not_detected_fails_every_verdict_together(self):
        """A requested mutation that is not shown detected fails the exit
        status, the console and the report alike. Vehicle: a bundle whose
        cases exclude the requested mutation's cases, so nothing renders."""
        with tempfile.TemporaryDirectory() as td:
            bundle = Path(td) / "bundle"
            bundle.mkdir()
            (bundle / "manifest.json").write_text(json.dumps(
                {"bundle_sha256": "0" * 64, "covered": {"cases": []}}),
                encoding="utf-8")
            out = Path(td) / "report.json"
            proc = self._run_cli("--release-dir", str(bundle),
                                 "--mutations", "silent_stub",
                                 "--out", str(out))
            console = proc.stdout + proc.stderr
            self.assertEqual(proc.returncode, 1, console)
            self.assertIn("n08_mutations: FAIL — silent_stub: cases outside "
                          "the bundle", proc.stdout)
            self.assertIn("n08_mutations: FAIL — 1 of 1 requested "
                          "mutation(s) not detected", proc.stdout)
            self.assertNotIn("n08_mutations: PASS", console)
            record = _load(out)
            self.assertEqual(record["results"], [])
            self.assertFalse(record["all_detected"])


class TestChallengeRecord(unittest.TestCase):
    """The release qualification gate: the published bundle carries an
    evaluated challenge. A NOT_RUN record is evidence of a skip and fails."""

    def setUp(self):
        self.results = _load(CHALLENGE)
        self.manifest = _load(MANIFEST)
        self.spec = _load(SPEC_PATH)

    def _assert_qualified(self, results: dict) -> None:
        self.assertEqual(results["bundle_sha256"],
                         self.manifest["bundle_sha256"])
        challenge_ids = [e["id"] for e in
                         self.spec["challenge_set"]["registry_cases"]]
        by_id = {c["id"]: c for c in results["cases"]}
        self.assertEqual(sorted(by_id), sorted(challenge_ids))
        for case_id in challenge_ids:
            row = by_id[case_id]
            self.assertEqual(row["verdict"], "AGREE_EXACT",
                             f"{case_id}: {row.get('detail', '')}")
            self.assertEqual(row["model_pcm_sha256"],
                             row["frozen_vector_sha256"], case_id)
            self.assertTrue(row["oracle_pcm_sha256"], case_id)

    def test_gate_accepts_evaluated_and_rejects_not_run(self):
        rows = [{"id": e["id"], "verdict": "AGREE_EXACT",
                 "model_pcm_sha256": "a", "frozen_vector_sha256": "a",
                 "oracle_pcm_sha256": "a"}
                for e in self.spec["challenge_set"]["registry_cases"]]
        record = {"bundle_sha256": self.manifest["bundle_sha256"],
                  "cases": rows}
        self._assert_qualified(record)
        rows[0]["verdict"] = "NOT_RUN"
        with self.assertRaises(AssertionError):
            self._assert_qualified(record)

    def test_bound_to_bundle_and_frozen_thresholds(self):
        self.assertEqual(self.results["bundle_sha256"],
                         self.manifest["bundle_sha256"])
        self.assertTrue(self.results["thresholds_frozen_before_challenge"])
        self.assertEqual(self.results["thresholds_source"],
                         self.manifest["covered"]["spec"])

    def test_protocol_ordering_documented(self):
        note = self.results["protocol_note"]
        self.assertIn("BEFORE any challenge render was inspected", note)
        self.assertIn("frozen", note)
        self.assertIn("never", note)
        summary = self.results["summary"]
        if summary["agree_exact"] + summary["fail_bounded_findings"] == 0:
            self.assertNotIn("this run evaluated", note.lower())
            self.assertIn("did NOT evaluate", note)

    def test_every_preregistered_case_present_and_exact(self):
        self._assert_qualified(self.results)

    def test_summary_matches_rows(self):
        rows = self.results["cases"]
        summary = self.results["summary"]
        self.assertEqual(summary["challenge_cases"], len(rows))
        self.assertEqual(
            summary["agree_exact"],
            sum(1 for r in rows if r["verdict"] == "AGREE_EXACT"))
        self.assertEqual(
            summary["not_run"],
            sum(1 for r in rows if r["verdict"] == "NOT_RUN"))
        self.assertEqual(summary["model_mismatch"], 0)
        self.assertEqual(summary["fail_bounded_findings"], 0)


@unittest.skipUnless(CHALLENGE.is_file(),
                     "challenge-results.json not committed")
class TestChallengeWithoutOracle(unittest.TestCase):
    """An oracle-less challenge run: nothing is written unless
    --record-not-run is given; with it the rows are NOT_RUN with the
    diagnostic and the model-reproduction half stays live."""

    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.root = Path(td.name)
        self.release = self.root / "release"
        self.release.mkdir()
        shutil.copy(MANIFEST, self.release / "manifest.json")
        shutil.copy(CHALLENGE, self.release / CHALLENGE.name)
        self.committed = (self.release / CHALLENGE.name).read_bytes()
        self.manifest = _load(MANIFEST)

    def _frozen_render(self, source, case_id, origin, dev32_index):
        """The frozen vector in place of a model render: this suite tests
        the oracle-less branch, not the model (that is TestVerification)."""
        case = next(c for c in self.manifest["covered"]["cases"]
                    if c["id"] == case_id)
        return {"pcm": (RELEASE / "vectors" / f"{case_id}.f32").read_bytes(),
                "trace": case["event_trace"]}

    def _main(self, *argv, render=None):
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(n08_challenge, "render_case",
                               render or self._frozen_render), \
                contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(err):
            code = n08_challenge.main([
                "--release-dir", str(self.release),
                "--oracle", str(self.root / "no-such-oracle"), *argv])
        return code, out.getvalue() + err.getvalue()

    def test_record_not_run_writes_a_bound_not_run_record(self):
        results = self.root / "not-run.json"
        code, console = self._main("--record-not-run", "--results",
                                   str(results))
        self.assertEqual(code, 2, console)
        self.assertIn("GUARDED_SKIP: 21 challenge row(s)", console)
        record = _load(results)
        self.assertEqual(record["bundle_sha256"],
                         self.manifest["bundle_sha256"])
        self.assertFalse(record["oracle"]["available"])
        self.assertIn("oracle binary not found", record["oracle"]["detail"])
        self.assertEqual(len(record["cases"]), 21)
        for row in record["cases"]:
            self.assertEqual(row["verdict"], "NOT_RUN", row["id"])
            self.assertIn("pinned oracle binary unavailable",
                          row["detail"])
            self.assertEqual(row["model_pcm_sha256"],
                             row["frozen_vector_sha256"], row["id"])
            self.assertNotIn("oracle_pcm_sha256", row)
        self.assertEqual(record["summary"]["not_run"], 21)
        self.assertEqual(record["summary"]["agree_exact"], 0)
        self.assertIn("did NOT evaluate", record["protocol_note"])
        self.assertEqual((self.release / CHALLENGE.name).read_bytes(),
                         self.committed)

    def test_absent_oracle_writes_nothing_without_the_flag(self):
        results = self.root / "not-run.json"
        code, console = self._main("--results", str(results))
        self.assertEqual(code, 2, console)
        self.assertIn("oracle binary not found", console)
        self.assertNotIn("GUARDED_SKIP", console)
        self.assertFalse(results.exists())
        self.assertEqual((self.release / CHALLENGE.name).read_bytes(),
                         self.committed)

    def test_model_mismatch_fails_even_without_the_oracle(self):
        def drifting(source, case_id, origin, dev32_index):
            rendered = self._frozen_render(source, case_id, origin,
                                           dev32_index)
            if case_id == "alg-05":
                rendered["pcm"] = b"\x00" * len(rendered["pcm"])
            return rendered
        results = self.root / "not-run.json"
        code, console = self._main("--record-not-run", "--results",
                                   str(results), render=drifting)
        self.assertEqual(code, 1, console)
        rows = {r["id"]: r for r in _load(results)["cases"]}
        self.assertEqual(rows["alg-05"]["verdict"], "MODEL_MISMATCH")
        self.assertEqual(sum(r["verdict"] == "NOT_RUN"
                             for r in rows.values()), 20)

    def test_broken_model_trace_fails_before_oracle_comparison(self):
        results = self.root / "broken-trace.json"
        with mock.patch.object(
                n08_build_release.TracedPolyManager, "apply_event",
                n08_build_release.PolyManager.apply_event), \
                mock.patch.object(n08_challenge, "check_oracle_binary"), \
                mock.patch.object(n08_challenge._Oracle, "render") as oracle:
            code, console = self._main(
                "--results", str(results), render=n08_build_release.render_case)

        oracle.assert_not_called()
        self.assertEqual(code, 1, console)
        self.assertIn("n08_challenge: FAIL", console)
        self.assertNotIn("GUARDED_SKIP", console)
        record = _load(results)
        self.assertEqual(record["summary"]["model_mismatch"], 21)
        self.assertEqual(record["summary"]["not_run"], 0)
        for row in record["cases"]:
            self.assertEqual(row["verdict"], "MODEL_MISMATCH")
            self.assertEqual(row["status"], "FAIL")
            self.assertIn("trace/event count mismatch", row["detail"])

    def test_zero_comparable_rows_cannot_pass(self):
        for case in self.manifest["covered"]["cases"]:
            case["oracle_comparable"] = False
            case["oracle_note"] = "test fixture skips oracle comparison"
        self.manifest["bundle_sha256"] = bundle_hash(self.manifest["covered"])
        (self.release / "manifest.json").write_text(
            json.dumps(self.manifest), encoding="utf-8")
        results = self.root / "zero-comparisons.json"
        with mock.patch.object(n08_challenge, "check_oracle_binary"), \
                mock.patch.object(n08_challenge._Oracle, "render") as oracle:
            code, console = self._main("--results", str(results))

        oracle.assert_not_called()
        self.assertEqual(code, 2, console)
        self.assertIn("n08_challenge: NOT_RUN", console)
        self.assertIn("GUARDED_SKIP: 21 challenge row(s)", console)
        record = _load(results)
        self.assertEqual(record["summary"]["agree_exact"], 0)
        self.assertEqual(record["summary"]["not_run"], 21)


@unittest.skipUnless(MANIFEST.is_file(),
                     "reference/release/manifest.json not committed")
class TestExclusions(unittest.TestCase):
    def test_known_exclusions_recorded_with_reasons(self):
        spec = _load(SPEC_PATH)
        manifest = _load(MANIFEST)
        excluded = {e["id"]: e["reason"]
                    for e in manifest["covered"]["excluded_cases"]}
        self.assertEqual(excluded, {e["id"]: e["reason"]
                                    for e in spec["excluded_cases"]})
        for case_id in ("lfo-keysync0", "ev-steal-17", "ev-aftertouch",
                        "ev-volume-cc7", "ev-patch-change-held"):
            self.assertIn(case_id, excluded)
            self.assertTrue(excluded[case_id].strip(), case_id)

    def test_excluded_cases_absent_from_bundle(self):
        manifest = _load(MANIFEST)
        bundled = {c["id"] for c in manifest["covered"]["cases"]}
        for case_id in ("lfo-keysync0", "ev-steal-17", "ev-aftertouch",
                        "ev-volume-cc7", "ev-patch-change-held"):
            self.assertNotIn(case_id, bundled)


if __name__ == "__main__":
    unittest.main()
