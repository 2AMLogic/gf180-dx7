"""Tests for the U02 candidate pre-selection / listening kit (issue #35).

Fast, zip-free tests run everywhere: schema + coverage of the committed
candidates.json (all 8 plan-section-6 families present, no dev32 or
favorite overlap, every entry resolves in the committed catalog at its own
path/slot, kit regenerates byte-identically minus the timestamp line) plus
negative controls (a mutated manifest must fail validation).

render-kit resume (issue #348, operator ruling r38-f42 option a) is also
covered zip- and oracle-free: REPO_ROOT is pointed at a temporary tree and
the renderer is stubbed, so the cache-verification rule and its
presence-only negative control run everywhere.

Environment-gated tests skip WITH REASON naming exactly what is missing:
the full re-selection determinism check needs the pinned archive zip (the
only clock-free re-run of selection), and the render-kit preflight needs
the pinned oracle binary. A skipped test is never reported as a pass.
"""

from __future__ import annotations

import contextlib
import copy
import importlib.util
import io
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
import wave
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[1]
if str(REPO / "tools") not in sys.path:
    sys.path.insert(0, str(REPO / "tools"))

from sha256_helpers import sha256_file  # noqa: E402
TOOL = REPO / "tools" / "u02_candidates.py"
CANDIDATES_PATH = REPO / "corpus" / "u02-candidates" / "candidates.json"
KIT_PATH = REPO / "corpus" / "u02-candidates" / "LISTENING-KIT.md"
CATALOG_PATH = REPO / "corpus" / "archive-catalogs" / "alltheweb-catalog.json"
DEV32_PATH = REPO / "corpus" / "dev32.json"
FAVORITES_PATH = REPO / "corpus" / "favorites.json"
PHRASES_PATH = REPO / "spec" / "audition-phrases-v1.json"
IDENTITY_PATH = REPO / "reference" / "oracle-identity.json"

with open(CANDIDATES_PATH, "r", encoding="utf-8") as fh:
    CAND = json.load(fh)
with open(CATALOG_PATH, "r", encoding="utf-8") as fh:
    CAT = json.load(fh)
with open(IDENTITY_PATH, "r", encoding="utf-8") as fh:
    _IDENTITY = json.load(fh)
ORACLE = Path(_IDENTITY["binary"]["path"])
ORACLE_PIN = _IDENTITY["binary"]["sha256"]
ZIP_NAME = CAT["archive"]["filename"]
ZIP_DEFAULT = Path.home() / "Downloads" / ZIP_NAME
ZIP_ENV = "DX7_ALLTHEWEB_ZIP"


def load_tool():
    spec = importlib.util.spec_from_file_location("u02_candidates", TOOL)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["u02_candidates"] = mod
    spec.loader.exec_module(mod)
    return mod


def zip_ready() -> tuple[bool, str]:
    paths = []
    import os
    if os.environ.get(ZIP_ENV):
        paths.append(Path(os.environ[ZIP_ENV]).expanduser())
    paths.append(ZIP_DEFAULT)
    for p in paths:
        if p.is_file():
            if sha256_file(p) == CAT["archive"]["sha256"]:
                return True, str(p)
            return False, (f"{p} present but its sha256 does not match the "
                           f"catalog archive pin")
    return False, (f"pinned archive zip {ZIP_NAME} not found (tried: "
                   f"{', '.join(str(p) for p in paths)}); selection must "
                   f"decode voice parameters from the archive")


def oracle_ready() -> tuple[bool, str]:
    if ORACLE.is_file() and sha256_file(ORACLE) == ORACLE_PIN:
        return True, str(ORACLE)
    return False, (f"pinned oracle binary missing or drifted at {ORACLE} "
                   f"(pin sha256 {ORACLE_PIN[:16]}…)")


def excluded_hashes() -> set[str]:
    out = set()
    with open(DEV32_PATH, "r", encoding="utf-8") as fh:
        out |= {e["canonical_hash"] for e in json.load(fh)["entries"]}
    with open(FAVORITES_PATH, "r", encoding="utf-8") as fh:
        out |= set(json.load(fh)["favorites"].keys())
    return out


def catalog_resolution(candidates_mod) -> dict:
    return candidates_mod.resolution_index(CAT)


# ---------------------------------------------------------------------------
# Committed manifest: schema + coverage (fast, zip-free)


class TestCandidatesManifest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mod = load_tool()
        cls.cands = CAND["candidates"]

    def test_schema_and_counts(self):
        self.assertEqual(CAND["schema"], "gf180-dx7.u02-candidates/1")
        self.assertEqual(CAND["counts"]["candidates"], len(self.cands))
        self.assertEqual(CAND["counts"]["candidates"], 24)
        self.assertEqual(CAND["counts"]["families"], 8)
        self.assertEqual(CAND["counts"]["per_family"], 3)

    def test_all_eight_families_present_three_each(self):
        per = {}
        for c in self.cands:
            per[c["family"]] = per.get(c["family"], 0) + 1
        self.assertEqual(sorted(per), sorted(self.mod.FAMILY_ORDER))
        for fam, n in per.items():
            self.assertEqual(n, 3, f"family {fam} has {n} candidates")
        self.assertEqual(CAND["coverage"]["families_missing"], [])

    def test_hashes_unique_hex_and_excluded_sets(self):
        hashes = [c["canonical_hash"] for c in self.cands]
        self.assertEqual(len(hashes), len(set(hashes)), "duplicate hashes")
        banned = excluded_hashes()
        for c in self.cands:
            self.assertTrue(re.fullmatch(r"[0-9a-f]{64}",
                                         c["canonical_hash"]))
            self.assertNotIn(c["canonical_hash"], banned,
                             f"{c['canonical_hash'][:12]}… must be excluded "
                             f"(dev32/favorite)")

    def test_every_entry_resolves_in_catalog_with_provenance(self):
        res = catalog_resolution(self.mod)
        for c in self.cands:
            key = (c["catalog"]["path"], c["catalog"]["slot"])
            self.assertIn(key, res,
                          f"candidate {c['index']}: {key!r} not in catalog")
            self.assertEqual(res[key][0], c["canonical_hash"],
                             f"candidate {c['index']}: hash mismatch at "
                             f"{key!r}")
            self.assertTrue(c["name"].strip(), "empty display name")
            for field in ("heuristics", "voice_summary", "render_dir"):
                self.assertIn(field, c)

    def test_why_shortlist_present_and_render_dir_shape(self):
        for c in self.cands:
            self.assertTrue(c["heuristics"]["matched"],
                            "why-shortlist reasons missing")
            self.assertIsInstance(c["heuristics"]["score"], int)
            self.assertEqual(
                c["render_dir"],
                "corpus/u02-candidates/renders/"
                f"{c['canonical_hash'][:12]}-{self.mod.slugify(c['name'])}")

    def test_coverage_summary_matches_entries(self):
        cov = CAND["coverage"]["families"]
        for fam in self.mod.FAMILY_ORDER:
            self.assertIn(fam, cov)
            self.assertEqual(cov[fam]["selected"], 3)
            self.assertFalse(cov[fam]["hole"])
        self.assertEqual(
            CAND["selection"]["catalog"]["snapshot_sha256"],
            sha256_file(CATALOG_PATH),
            "catalog snapshot pin drifted; candidates.json is STALE")

    def test_heuristic_spec_is_self_describing(self):
        heur = CAND["selection"]["heuristics"]
        for spec in self.mod.FAMILY_SPECS:
            self.assertEqual(heur[spec.key]["hard"],
                             [t for t, _ in spec.hard])
            self.assertEqual([s["desc"] for s in heur[spec.key]["scored"]],
                             [t for t, _, _ in spec.items])


# ---------------------------------------------------------------------------
# Kit regeneration (fast: pure function of the committed manifest)


class TestKitRegeneration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mod = load_tool()

    def test_kit_matches_deterministic_regeneration(self):
        committed = KIT_PATH.read_text(encoding="utf-8")
        regenerated = self.mod.emit_kit(CAND)
        strip = self.mod._strip_timestamps
        self.assertEqual(strip(committed), strip(regenerated),
                         "committed LISTENING-KIT.md does not match a "
                         "regeneration from candidates.json (minus "
                         "timestamp lines)")

    def test_kit_has_blank_verdict_columns_and_protocol(self):
        text = KIT_PATH.read_text(encoding="utf-8")
        self.assertIn("render-kit", text)
        self.assertIn("audition.py favorite", text)
        self.assertIn("Heuristics select; humans decide", text)
        for label in ("EPs/tines", "basses", "bells/mallets", "organs",
                      "brass/reeds", "plucks", "pads/strings",
                      "percussion/textures"):
            self.assertIn(label, text)
        # every candidate row leaves the verdict columns blank
        rows = [ln for ln in text.splitlines()
                if ln.startswith("| ") and "`corpus/u02-candidates/renders/"
                in ln]
        self.assertEqual(len(rows), 24)
        for row in rows:
            self.assertTrue(row.rstrip().endswith("|  |  |  |  |  |"),
                            f"verdict columns not blank: {row[:60]}…")

    def test_kit_timestamp_line_is_the_only_strippable_line(self):
        text = KIT_PATH.read_text(encoding="utf-8").splitlines()
        stamps = [ln for ln in text
                  if ln.startswith(self.mod.KIT_TIMESTAMP_PREFIX)]
        self.assertEqual(len(stamps), 1)
        self.assertTrue(re.fullmatch(
            r"Generated: \d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z  ", stamps[0]))


# ---------------------------------------------------------------------------
# validate subcommand + negative controls


class TestValidationAndControls(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mod = load_tool()

    def test_validate_subcommand_passes(self):
        proc = subprocess.run(
            ["python3", str(TOOL), "validate"],
            capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)

    def test_mutated_entry_fails_validation(self):
        res = catalog_resolution(self.mod)
        snapshot_sha = sha256_file(CATALOG_PATH)
        # control 1: point an entry at a slot that resolves elsewhere
        bad = copy.deepcopy(CAND)
        some = bad["candidates"][0]
        for (path, slot), (h, _n) in res.items():
            if slot is not None and h != some["canonical_hash"]:
                some["catalog"] = {"path": path, "slot": slot}
                break
        problems = self.mod.validate_candidates(bad, CAT, snapshot_sha)
        self.assertTrue(any("does not resolve" in p or "hash mismatch"
                            in p.lower() or "!=" in p for p in problems),
                        problems)
        # control 2: a dev32 hash must be rejected
        with open(DEV32_PATH, "r", encoding="utf-8") as fh:
            dev_hash = json.load(fh)["entries"][0]["canonical_hash"]
        bad2 = copy.deepcopy(CAND)
        bad2["candidates"][0]["canonical_hash"] = dev_hash
        problems = self.mod.validate_candidates(bad2, CAT, snapshot_sha)
        self.assertTrue(any("dev32" in p for p in problems), problems)
        # control 3: dropping a family must break coverage
        bad3 = copy.deepcopy(CAND)
        bad3["candidates"] = [c for c in bad3["candidates"]
                              if c["family"] != "organ"]
        problems = self.mod.validate_candidates(bad3, CAT, snapshot_sha)
        self.assertTrue(any("organ" in p for p in problems), problems)
        # control 4: catalog drift must mark the manifest STALE
        problems = self.mod.validate_candidates(CAND, CAT, "0" * 64)
        self.assertTrue(any("STALE" in p for p in problems), problems)

    def test_kit_mismatch_is_detected(self):
        tampered = copy.deepcopy(CAND)
        tampered["candidates"][0]["name"] = "DRIFTED NAME"
        self.assertIsNotNone(
            self.mod.check_kit_matches(tampered, KIT_PATH))


# ---------------------------------------------------------------------------


def wav_bytes(frames: int, channels: int = 1, width: int = 2,
              rate: int = 48000) -> bytes:
    """A WAV with the shape write_wav16 writes (default mono 16-bit
    48 kHz) holding `frames` frames."""
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(channels)
        wf.setsampwidth(width)
        wf.setframerate(rate)
        wf.writeframes(b"\0\1" * frames)
    return buf.getvalue()


def riff_chunk(kind: bytes, payload: bytes) -> bytes:
    return (kind + struct.pack("<I", len(payload)) + payload
            + b"\0" * (len(payload) % 2))


class TestRenderKitResume(unittest.TestCase):
    """render-kit resume (issue #348, operator ruling r38-f42 option a): a
    cached render dir is complete only when its summary parses as a JSON
    object and every phrase WAV is a non-empty, valid file. REPO_ROOT is a
    temp tree and the renderer is a stub, so no oracle or archive is
    needed."""

    @classmethod
    def setUpClass(cls):
        cls.mod = load_tool()
        cls.audition = cls.mod.load_audition_module()
        cls.phrase_ids = [p["id"] for p in
                          cls.audition.load_phrases(PHRASES_PATH)]

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "spec").mkdir()
        shutil.copy(PHRASES_PATH, self.root / "spec" / PHRASES_PATH.name)
        self.cand = {"candidates": [copy.deepcopy(CAND["candidates"][0])]}
        self.out_dir = self.root / self.cand["candidates"][0]["render_dir"]
        self.enterContext(mock.patch.object(self.mod, "REPO_ROOT", self.root))
        self.enterContext(mock.patch.object(
            self.mod, "load_audition_module", return_value=self.audition))
        self.renderer = self.enterContext(
            mock.patch.object(self.mod, "subprocess"))

    def phrase_wav(self, index: int) -> Path:
        return self.out_dir / self.phrase_ids[index] / "render.wav"

    def seed_cache(self, summary: bytes = b"{}\n",
                   wav: bytes | None = None) -> None:
        """Write a cached render: the summary bytes plus one `wav` blob per
        phrase (a valid 64-frame WAV when None)."""
        wav = wav_bytes(64) if wav is None else wav
        self.out_dir.mkdir(parents=True)
        (self.out_dir / "render-summary.json").write_bytes(summary)
        for path in map(self.phrase_wav, range(len(self.phrase_ids))):
            path.parent.mkdir()
            path.write_bytes(wav)

    def forbid_fifo_reads(self):
        """Fail, rather than block forever, if a FIFO is ever read."""
        real_open = Path.open

        def checked_open(path, *args, **kwargs):
            if path.is_fifo():
                raise AssertionError(f"open of FIFO {path}")
            return real_open(path, *args, **kwargs)

        return mock.patch.object(Path, "open", checked_open)

    def run_kit(self, exit_code: int = 0):
        """render_kit with the stubbed renderer returning `exit_code`;
        returns (exit code or raised Fail/NotRun, stdout, renderer calls)."""
        self.renderer.run.reset_mock()
        self.renderer.run.return_value = subprocess.CompletedProcess(
            [], exit_code)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            try:
                result = self.mod.render_kit(self.cand, None)
            except (self.mod.Fail, self.mod.NotRun) as exc:
                result = exc
        return result, out.getvalue(), self.renderer.run.call_count

    def test_zero_byte_cache_is_rendered_and_exit_two_is_not_run(self):
        """The original report's fixture: empty summary, 12 zero-byte
        WAVs, renderer exit 2 -> exactly one renderer call, NotRun."""
        self.seed_cache(summary=b"", wav=b"")
        result, _out, calls = self.run_kit(exit_code=2)
        self.assertIsInstance(result, self.mod.NotRun)
        self.assertEqual(calls, 1)

    def test_renderer_exit_one_after_incomplete_cache_is_fail(self):
        self.seed_cache(summary=b"", wav=b"")
        result, _out, calls = self.run_kit(exit_code=1)
        self.assertIsInstance(result, self.mod.Fail)
        self.assertEqual(calls, 1)

    def test_each_defect_alone_causes_exactly_one_render(self):
        self.assertEqual(len(self.phrase_ids), 12)
        full = wav_bytes(64)
        summary = self.out_dir / "render-summary.json"

        def replace_with_dir(path: Path):
            path.unlink()
            path.mkdir()

        def replace_with_fifo(path: Path):
            path.unlink()
            os.mkfifo(path)

        def patch_wav(index: int, offset: int, fmt: str, value: int):
            blob = bytearray(full)
            struct.pack_into(fmt, blob, offset, value)
            self.phrase_wav(index).write_bytes(bytes(blob))

        fmt_chunk, data_chunk = full[12:36], full[36:]

        def replace_chunks(*chunks: bytes):
            wave_form = riff_chunk(b"RIFF", b"WAVE" + b"".join(chunks))
            self.phrase_wav(0).write_bytes(wave_form)

        defects = {
            "fmt chunk extends beyond the RIFF container":
                lambda: patch_wav(9, 16, "<I", 1000),
            "data length one byte over the bytes present":
                lambda: patch_wav(10, 40, "<I", 129),
            "odd data length, all declared bytes present":
                lambda: replace_chunks(fmt_chunk, riff_chunk(b"data", b"x")),
            "ancillary chunk after data extends beyond RIFF":
                lambda: replace_chunks(fmt_chunk, data_chunk,
                                       b"JUNK" + struct.pack("<I", 2)),
            "partial trailing chunk header":
                lambda: replace_chunks(fmt_chunk, data_chunk, b"JUNK"),
            "data before format": lambda: replace_chunks(data_chunk, fmt_chunk),
            "duplicate data":
                lambda: replace_chunks(fmt_chunk, data_chunk, data_chunk),
            "truncated fmt extension":
                lambda: replace_chunks(riff_chunk(b"fmt ", full[20:36] + b"\2\0"),
                                       data_chunk),
            "12-bit WAV":
                lambda: patch_wav(11, 34, "<H", 12),
            "summary holds NaN":
                lambda: summary.write_bytes(b'{"peak":NaN}'),
            "summary holds Infinity":
                lambda: summary.write_bytes(b'{"peak":-Infinity}'),
            "summary nested too deeply to parse":
                lambda: summary.write_bytes(b"[" * 100000),
            "summary is a FIFO":
                lambda: replace_with_fifo(summary),
            "WAV is a FIFO":
                lambda: replace_with_fifo(self.phrase_wav(0)),
            "unparseable summary":
                lambda: summary.write_bytes(b"{not json"),
            "summary is a JSON array":
                lambda: summary.write_bytes(b"[]\n"),
            "missing summary": summary.unlink,
            "summary is a directory":
                lambda: replace_with_dir(summary),
            "zero-byte WAV":
                lambda: self.phrase_wav(0).write_bytes(b""),
            "header-only WAV (0 frames)":
                lambda: self.phrase_wav(1).write_bytes(wav_bytes(0)),
            "truncated WAV":
                lambda: self.phrase_wav(2).write_bytes(full[:-37]),
            "non-WAV file":
                lambda: self.phrase_wav(3).write_bytes(b"not audio\n"),
            "missing WAV": self.phrase_wav(4).unlink,
            "WAV path is a directory":
                lambda: replace_with_dir(self.phrase_wav(5)),
            "stereo WAV":
                lambda: self.phrase_wav(6).write_bytes(
                    wav_bytes(64, channels=2)),
            "8-bit WAV":
                lambda: self.phrase_wav(7).write_bytes(wav_bytes(64, width=1)),
            "44.1 kHz WAV":
                lambda: self.phrase_wav(8).write_bytes(wav_bytes(64,
                                                                 rate=44100)),
        }
        for label, defect in defects.items():
            with self.subTest(label):
                shutil.rmtree(self.out_dir, ignore_errors=True)
                self.seed_cache()
                defect()
                with self.forbid_fifo_reads():
                    result, out, calls = self.run_kit(exit_code=0)
                self.assertEqual(result, 0)
                self.assertEqual(calls, 1)
                self.assertIn("1 rendered, 0 already complete", out)

    def test_verified_cache_is_skipped_without_rendering(self):
        """A valid summary and 12 valid WAVs: 0 calls, already complete.
        The stub returns exit 2, so any renderer call would be NotRun."""
        self.seed_cache()
        result, out, calls = self.run_kit(exit_code=2)
        self.assertEqual((result, calls), (0, 0), out)
        self.assertIn("0 rendered, 1 already complete", out)

    def test_tagged_wav_is_skipped_without_rendering(self):
        self.seed_cache()
        path = self.phrase_wav(0)
        original = path.read_bytes()
        title = riff_chunk(b"LIST", b"INFO" + riff_chunk(b"INAM", b"Take one\0"))
        fmt, data = original[12:36], original[36:]
        formats = (fmt, riff_chunk(b"fmt ", original[20:36] + b"\0\0"))
        for fmt_chunk in formats:
            with self.subTest(fmt_size=len(fmt_chunk) - 8):
                chunks = riff_chunk(b"JUNK", b"x") + fmt_chunk + title + data
                path.write_bytes(riff_chunk(b"RIFF", b"WAVE" + chunks))
                with wave.open(str(path), "rb") as wav:
                    self.assertEqual(wav.readframes(wav.getnframes()), original[44:])
                result, out, calls = self.run_kit(exit_code=2)
                self.assertEqual((result, calls), (0, 0), out)
                self.assertIn("0 rendered, 1 already complete", out)

    def test_wav_too_large_for_riff_renders_once(self):
        self.seed_cache()
        # The first file's length minus the 8-byte RIFF header exceeds uint32.
        oversized = mock.Mock(st_size=2**32 + 8)
        with mock.patch.object(os, "fstat", return_value=oversized):
            result, _out, calls = self.run_kit(exit_code=2)
        self.assertIsInstance(result, self.mod.NotRun)
        self.assertEqual(calls, 1)

    def test_renderer_leaving_no_output_is_called_again_each_run(self):
        self.renderer.run.return_value = subprocess.CompletedProcess([], 0)
        for _ in range(2):
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(self.mod.render_kit(self.cand, None), 0)
        self.assertEqual(self.renderer.run.call_count, 2)

    def test_control_presence_only_check_reports_false_pass(self):
        """Negative control: with the pre-#348 presence-only check restored,
        the zero-byte fixture looks complete -- PASS with 0 renderer calls,
        the false result the zero-byte test forbids. If this stops
        reproducing, that test no longer targets the check."""
        self.seed_cache(summary=b"", wav=b"")

        def presence_only(out_dir, phrase_ids, _rate):
            return (out_dir / "render-summary.json").is_file() and all(
                (out_dir / pid / "render.wav").is_file() for pid in phrase_ids)

        with mock.patch.object(self.mod, "render_dir_complete",
                               presence_only):
            result, out, calls = self.run_kit(exit_code=2)
        self.assertEqual((result, calls), (0, 0), out)
        self.assertIn("0 rendered, 1 already complete", out)

    def test_docstring_and_help_state_the_completion_rule(self):
        proc = subprocess.run(
            [sys.executable, str(TOOL), "render-kit", "--help"],
            capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        for text in (self.mod.__doc__, proc.stdout):
            self.assertIn("render-summary.json parses as a JSON object", text)
            self.assertIn("non-empty", text)


# ---------------------------------------------------------------------------
# Environment-gated: full determinism re-selection (zip) and render-kit
# preflight (oracle). Skip WITH REASON; never counted as a pass.


class TestEnvironmentGated(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mod = load_tool()

    def test_full_reselection_is_deterministic(self):
        ok, why = zip_ready()
        if not ok:
            self.skipTest(why)
        cand = self.mod.select_candidates(CAT, Path(why))
        strip = self.mod._strip_timestamps
        a = strip(json.dumps(cand, indent=2, ensure_ascii=False) + "\n")
        b = strip(json.dumps(CAND, indent=2, ensure_ascii=False) + "\n")
        self.assertEqual(a, b, "re-selection differs from the committed "
                               "manifest (minus timestamps)")

    def test_render_kit_preflight_verifies_pinned_oracle(self):
        ok, why = oracle_ready()
        if not ok:
            self.skipTest(why)
        self.mod.preflight_oracle()  # must not raise


if __name__ == "__main__":
    unittest.main()
