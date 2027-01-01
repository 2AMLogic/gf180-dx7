"""Tests for the U03 bank manifest validator (issue #36).

Everything here is SYNTHETIC TEST FIXTURE DATA: a four-bank fake catalog and
a 128-entry fake manifest generated in code, with names like FIXTURE-000 and
hashes derived from fixed strings. None of it is curated content, none of it
was auditioned, and none of it is a claim about any real patch. The real
bank manifest is produced from U02 listening records (issue #35); these
tests only prove the validator accepts a well-formed manifest and that each
negative control fails the check it targets.

The catalog-scan tests (issue #422) add a fake unselected bank, standalone
voice and stream to that catalog. The one test that reads the committed
catalog compares lookups only and builds no manifest from it.

Stdlib-only (unittest); zip-free and oracle-free, so it runs in the fast lane.
"""

from __future__ import annotations

import copy
import functools
import hashlib
import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[1]
TOOL = REPO / "tools" / "validate_bank128.py"
U02_TOOL = REPO / "tools" / "u02_candidates.py"
REAL_CATALOG = REPO / "corpus" / "archive-catalogs" / "alltheweb-catalog.json"


def load_tool(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)  # type: ignore[union-attr]
    return mod


vb = load_tool(TOOL, "validate_bank128_test")

FIXTURE_ARCHIVE = {"filename": "FIXTURE.zip", "size_bytes": 1,
                   "sha256": "0" * 64, "entry_count": 4}
FIXTURE_CATALOG_SHA = "f" * 64


def fx_hash(k: int) -> str:
    return hashlib.sha256(f"synthetic-fixture-{k}".encode()).hexdigest()


def fixture_catalog() -> dict:
    """Synthetic catalog: 4 banks x 32 slots, one distinct hash per slot."""
    hashes = [fx_hash(k) for k in range(128)]
    names = [f"FIXTURE-{k:03d}" for k in range(128)]
    entries = []
    for b in range(4):
        w = []
        for slot in range(32):
            k = b * 32 + slot
            w += [slot, k, k, 0]
        entries.append({"p": f"FIXTURE/bank{b}.syx", "s": 4104, "c": "bank",
                        "v": "decoded", "w": w})
    return {"schema": "gf180-dx7.archive-catalog/1",
            "archive": dict(FIXTURE_ARCHIVE),
            "hashes": hashes, "names": names, "entries": entries}


UNSELECTED_BANK = "FIXTURE/unselected.syx"
ALIAS_VOICE = "FIXTURE/alias-voice.syx"
ALIAS_STREAM = "FIXTURE/alias-stream.syx"
# In the catalog, in no manifest. Last in `hashes`, where index -1 would land.
OTHER_HASH = fx_hash(1000)
# Every name alias_catalog() records for fx_hash(4), sorted and distinct.
ALIAS_NAMES = ["FIXTURE-004", "STANDALONE", "STREAM ONLY", "UNSELECTED"]


def alias_catalog() -> dict:
    """fixture_catalog() plus three more homes for fx_hash(4).

    An unselected bank, a standalone voice and a stream each record that
    hash again. Only the stream carries the name STREAM ONLY. Two rows
    repeat a name seen earlier, and first-seen order is not sorted order.
    One bank slot and one stream row have hash index -1 (hash could not be
    computed) and point at the name NEVER-HASHED.
    """
    catalog = fixture_catalog()
    catalog["hashes"].append(OTHER_HASH)  # index 128
    catalog["names"] += ["UNSELECTED", "STREAM ONLY", "OTHER",
                         "NEVER-HASHED"]  # indices 128..131
    catalog["entries"] += [
        {"p": "FIXTURE/rejected.syx", "s": 4104, "c": "malformed",
         "v": "rejected", "r": "bad_framing", "rd": None},
        # rows: slot, hash_idx, name_idx, anomaly_count
        {"p": UNSELECTED_BANK, "s": 4104, "c": "bank", "v": "decoded",
         "w": [0, 4, 128, 0,
               1, 128, 130, 0,
               2, 4, 4, 0,
               3, -1, 131, 1]},
        {"p": ALIAS_VOICE, "s": 163, "c": "voice", "v": "decoded",
         "h": fx_hash(4), "n": "STANDALONE", "a": 0},
        # rows: msg, sub, hash_idx, name_idx, anomaly_count
        {"p": ALIAS_STREAM, "s": 8208, "c": "stream", "v": "decoded",
         "w": [0, -1, 4, 129, 0,
               1, 0, 4, 128, 0,
               1, 1, -1, 131, 1]},
    ]
    return catalog


def reference_indexes(catalog: dict) -> tuple[dict, dict]:
    """Complete (resolution, names_by_hash) maps, one walk per map.

    Independent recount for vb.scan_catalog: every decoded source and every
    hash, with no request filter. This is the two-walk form the validator
    used before issue #422.
    """
    hashes, names = catalog["hashes"], catalog["names"]
    resolution: dict = {}
    for e in catalog["entries"]:
        if e.get("v") != "decoded":
            continue
        if e["c"] == "voice":
            resolution[(e["p"], None)] = e["h"]
        elif e["c"] == "bank":
            w = e["w"]
            for k in range(0, len(w), 4):
                slot, hidx = w[k], w[k + 1]
                if hidx >= 0:
                    resolution[(e["p"], slot)] = hashes[hidx]
    names_by_hash: dict = {}
    for e in catalog["entries"]:
        if e.get("v") != "decoded":
            continue
        if e["c"] == "voice":
            names_by_hash.setdefault(e["h"], set()).add(e["n"])
            continue
        w = e.get("w") or []
        width = 4 if e["c"] == "bank" else 5
        for k in range(0, len(w), width):
            row = w[k:k + width]
            hidx, nidx = row[-3], row[-2]
            if hidx >= 0:
                names_by_hash.setdefault(hashes[hidx], set()).add(names[nidx])
    return resolution, names_by_hash


@functools.lru_cache(maxsize=1)
def real_catalog() -> dict | None:
    """The committed P02 catalog, or None when it is absent. Read-only."""
    if not REAL_CATALOG.is_file():
        return None
    return json.loads(REAL_CATALOG.read_text(encoding="utf-8"))


class CountingEntries(list):
    """A catalog entry list that counts how many times it is walked."""

    walks = 0

    def __iter__(self):
        self.walks += 1
        return super().__iter__()


def fx_performance() -> dict:
    ctl = {"range": 50, "assign": ["pitch"]}
    return {"poly_mono": "poly", "pitch_bend_range": 2, "pitch_bend_step": 0,
            "portamento_mode": "retain", "portamento_glissando": False,
            "portamento_time": 0,
            "mod_wheel": dict(ctl), "foot_control": dict(ctl),
            "breath_control": dict(ctl), "aftertouch": dict(ctl)}


def fixture_manifest() -> dict:
    entries = []
    for k in range(128):
        entries.append({
            "index": k,
            "name": f"FIXTURE-{k:03d}",
            "canonical_hash": fx_hash(k),
            "category": vb.CATEGORIES[k % len(vb.CATEGORIES)],
            "source": {"kind": "archive",
                       "authorship": "synthetic test fixture (no author)",
                       "catalog_path": f"FIXTURE/bank{k // 32}.syx",
                       "catalog_slot": k % 32},
            "audition": {"notes": "synthetic fixture: not auditioned",
                         "listening_record": "tests/test_bank128.py",
                         "verdict": "selected"},
            "performance": fx_performance(),
            "distribution": {"status": "restricted",
                             "basis": "synthetic fixture: not distributed"},
        })
    m = {"schema": vb.SCHEMA, "revision": 1,
         "catalog": {"snapshot_sha256": FIXTURE_CATALOG_SHA,
                     "archive": dict(FIXTURE_ARCHIVE)},
         "exclusions": [],
         "entries": entries}
    m["coverage"] = vb.compute_coverage(entries)
    return m


def alias_manifest() -> dict:
    """fixture_manifest() with entry 5 declared an alias of entry 4."""
    m = fixture_manifest()
    e = m["entries"][5]
    e["canonical_hash"] = m["entries"][4]["canonical_hash"]
    e["source"]["catalog_slot"] = 4  # resolves to the same catalog hash
    e["duplicate_of"] = 4
    e["alias_note"] = "same parameters as entry 4, kept under a second" \
                      " performance setup"
    return m


def alias_names(info: dict) -> list[str]:
    (group,) = info["duplicate_groups"]
    return group["catalog_alias_names"]


def run(manifest: dict, catalog: dict | None = None):
    return vb.validate_manifest(manifest, catalog or fixture_catalog(),
                                FIXTURE_CATALOG_SHA)


def recount(m: dict) -> dict:
    m["coverage"] = vb.compute_coverage(m["entries"])
    return m


class TestPositive(unittest.TestCase):
    def test_fixture_passes(self):
        problems, stale, info = run(fixture_manifest())
        self.assertEqual(problems, [])
        self.assertEqual(stale, [])
        self.assertEqual(vb.verdict(problems, stale), "PASS")
        self.assertEqual(sum(info["coverage"]["by_category"].values()), 128)

    def test_categories_match_u02_families(self):
        u02 = load_tool(U02_TOOL, "u02_candidates_bank128_test")
        self.assertEqual(vb.CATEGORIES,
                         tuple(f.key for f in u02.FAMILY_SPECS))

    def test_declared_alias_passes(self):
        """Control specificity: the duplicate check accepts a declared alias."""
        m = fixture_manifest()
        e = m["entries"][5]
        e["canonical_hash"] = m["entries"][4]["canonical_hash"]
        e["source"]["catalog_slot"] = 4  # resolves to the same catalog hash
        e["duplicate_of"] = 4
        e["alias_note"] = "same parameters as entry 4, kept under a second" \
                          " performance setup"
        problems, stale, info = run(m)
        self.assertEqual(problems, [])
        self.assertEqual(info["duplicate_groups"][0]["indices"], [4, 5])
        self.assertEqual(info["duplicate_groups"][0]["catalog_alias_names"],
                         ["FIXTURE-004"])

    def test_declared_alias_lists_every_catalog_name(self):
        """Names come from any path: unselected bank, voice and stream."""
        problems, stale, info = run(alias_manifest(), alias_catalog())
        self.assertEqual(problems, [])
        self.assertEqual(stale, [])
        self.assertEqual(info["duplicate_groups"], [
            {"canonical_hash": fx_hash(4), "indices": [4, 5],
             "catalog_alias_names": ALIAS_NAMES}])

    def test_dropping_stream_names_breaks_the_alias_list(self):
        """Failure control: a scan that skips stream rows loses a name."""
        real_scan = vb.scan_catalog

        def stream_blind_scan(catalog, sources, hashes):
            kept = [e for e in catalog["entries"] if e.get("c") != "stream"]
            return real_scan({**catalog, "entries": kept}, sources, hashes)

        with mock.patch.object(vb, "scan_catalog", stream_blind_scan):
            problems, _, info = run(alias_manifest(), alias_catalog())
        self.assertEqual(problems, [])
        self.assertNotEqual(alias_names(info), ALIAS_NAMES)
        self.assertEqual(alias_names(info),
                         ["FIXTURE-004", "STANDALONE", "UNSELECTED"])

    def test_standalone_voice_resolves_at_null_slot(self):
        m = alias_manifest()
        m["entries"][5]["source"].update(catalog_path=ALIAS_VOICE,
                                         catalog_slot=None)
        problems, stale, info = run(m, alias_catalog())
        self.assertEqual(problems, [])
        self.assertEqual(alias_names(info), ALIAS_NAMES)


class TestNegativeControls(unittest.TestCase):
    def assertFails(self, m: dict, needle: str, catalog: dict | None = None):
        problems, stale, _ = run(m, catalog)
        self.assertEqual(vb.verdict(problems, stale), "FAIL")
        self.assertTrue(any(needle in p for p in problems),
                        f"{needle!r} not in {problems}")

    def test_identical_hash_without_alias_note_fails(self):
        """Issue #36 named negative control."""
        m = fixture_manifest()
        e = m["entries"][5]
        e["canonical_hash"] = m["entries"][4]["canonical_hash"]
        e["source"]["catalog_slot"] = 4
        self.assertFails(m, "without a declared alias")

    def test_duplicate_of_without_note_fails(self):
        m = fixture_manifest()
        e = m["entries"][5]
        e["canonical_hash"] = m["entries"][4]["canonical_hash"]
        e["source"]["catalog_slot"] = 4
        e["duplicate_of"] = 4
        self.assertFails(m, "without a declared alias")

    def test_false_alias_declaration_fails(self):
        m = fixture_manifest()
        m["entries"][5]["duplicate_of"] = 4
        m["entries"][5]["alias_note"] = "claims alias but hashes differ"
        self.assertFails(m, "false alias declaration")

    def test_unhashable_entry_fails(self):
        m = fixture_manifest()
        m["entries"][7]["canonical_hash"] = "not-a-hash"
        self.assertFails(m, "unhashable")

    def test_unprovenanced_entry_fails(self):
        m = fixture_manifest()
        del m["entries"][7]["source"]
        self.assertFails(m, "unprovenanced")

    def test_source_not_in_catalog_fails(self):
        m = fixture_manifest()
        m["entries"][7]["source"]["catalog_path"] = "FIXTURE/nowhere.syx"
        self.assertFails(m, "does not resolve")

    def test_source_hash_mismatch_fails(self):
        m = fixture_manifest()
        m["entries"][7]["source"]["catalog_slot"] = 8
        self.assertFails(m, "catalog hash at")

    def test_wrong_slot_reports_the_catalog_hash(self):
        """A requested slot keeps its own hash, in the manifest or not."""
        m = fixture_manifest()
        m["entries"][7]["source"]["catalog_slot"] = 8
        problems, _, _ = run(m, alias_catalog())
        self.assertEqual(problems, [
            "entry 7: catalog hash at ('FIXTURE/bank0.syx', 8) is"
            f" {fx_hash(8)} != manifest {fx_hash(7)}"])

        m = fixture_manifest()
        m["entries"][7]["source"].update(catalog_path=UNSELECTED_BANK,
                                         catalog_slot=1)
        problems, _, _ = run(m, alias_catalog())
        self.assertEqual(problems, [
            f"entry 7: catalog hash at ({UNSELECTED_BANK!r}, 1) is"
            f" {OTHER_HASH} != manifest {fx_hash(7)}"])

    def test_stream_is_not_a_source(self):
        """A stream adds its name to the alias list but resolves nothing."""
        for slot in (0, 1, None):
            with self.subTest(slot=slot):
                m = alias_manifest()
                m["entries"][5]["source"].update(catalog_path=ALIAS_STREAM,
                                                 catalog_slot=slot)
                problems, _, info = run(m, alias_catalog())
                self.assertEqual(problems, [
                    f"entry 5: source ({ALIAS_STREAM!r}, {slot!r}) does not"
                    " resolve to a decoded catalog voice (unprovenanced)"])
                self.assertEqual(alias_names(info), ALIAS_NAMES)

    def test_null_slot_is_not_a_bank_slot(self):
        """A voice has no slot 0, and a bank has no null slot."""
        for path, slot in ((ALIAS_VOICE, 0), ("FIXTURE/bank0.syx", None)):
            with self.subTest(path=path, slot=slot):
                m = alias_manifest()
                m["entries"][5]["source"].update(catalog_path=path,
                                                 catalog_slot=slot)
                self.assertFails(m, f"entry 5: source ({path!r}, {slot!r})"
                                    " does not resolve", alias_catalog())

    def test_uncomputed_hash_slot_does_not_resolve(self):
        """Hash index -1 is no source; it is not the last catalog hash."""
        m = fixture_manifest()
        m["entries"][7]["source"].update(catalog_path=UNSELECTED_BANK,
                                         catalog_slot=3)
        problems, _, _ = run(m, alias_catalog())
        self.assertEqual(problems, [
            f"entry 7: source ({UNSELECTED_BANK!r}, 3) does not resolve to"
            " a decoded catalog voice (unprovenanced)"])

    def test_missing_authorship_fails(self):
        m = fixture_manifest()
        m["entries"][7]["source"]["authorship"] = "TBD"
        self.assertFails(m, "authorship")

    def test_unclear_distribution_fails(self):
        m = recount(fixture_manifest())
        m["entries"][7]["distribution"]["status"] = "unknown"
        recount(m)
        self.assertFails(m, "is not established")

    def test_missing_distribution_fails(self):
        m = fixture_manifest()
        del m["entries"][7]["distribution"]
        recount(m)
        self.assertFails(m, "distribution status missing")

    def test_missing_audition_notes_fails(self):
        m = fixture_manifest()
        m["entries"][7]["audition"]["notes"] = ""
        self.assertFails(m, "audition.notes")

    def test_rejected_verdict_fails(self):
        m = fixture_manifest()
        m["entries"][7]["audition"]["verdict"] = "rejected"
        self.assertFails(m, "audition.verdict")

    def test_missing_performance_fails(self):
        m = fixture_manifest()
        del m["entries"][7]["performance"]
        self.assertFails(m, "performance settings missing")

    def test_performance_out_of_range_fails(self):
        m = fixture_manifest()
        m["entries"][7]["performance"]["pitch_bend_range"] = 13
        self.assertFails(m, "pitch_bend_range")

    def test_bad_category_fails(self):
        m = fixture_manifest()
        m["entries"][7]["category"] = "misc"
        recount(m)
        self.assertFails(m, "category 'misc'")

    def test_short_bank_fails(self):
        m = fixture_manifest()
        m["entries"].pop()
        recount(m)
        self.assertFails(m, "exactly 128 entries")

    def test_missing_family_fails(self):
        m = fixture_manifest()
        for e in m["entries"]:
            if e["category"] == "organ":
                e["category"] = "bass"
        recount(m)
        self.assertFails(m, "categories with no entry")

    def test_coverage_mismatch_fails(self):
        m = fixture_manifest()
        m["coverage"]["by_category"]["bass"] += 1
        self.assertFails(m, "coverage mismatch")

    def test_exclusion_without_reason_fails(self):
        m = fixture_manifest()
        m["exclusions"] = [{"name": "WANTED", "reason": ""}]
        self.assertFails(m, "exclusion 0")

    def test_catalog_drift_is_stale(self):
        m = fixture_manifest()
        m["catalog"]["snapshot_sha256"] = "e" * 64
        problems, stale, _ = run(m)
        self.assertEqual(problems, [])
        self.assertEqual(vb.verdict(problems, stale), "STALE")

    def test_fixture_cannot_pass_against_real_catalog(self):
        """Synthetic fixtures never resolve in the committed P02 catalog."""
        catalog = real_catalog()
        if catalog is None:
            self.skipTest("committed catalog absent")
        problems, stale, _ = vb.validate_manifest(
            fixture_manifest(), catalog, vb.sha256_file(REAL_CATALOG))
        self.assertEqual(vb.verdict(problems, stale), "FAIL")
        self.assertTrue(any("does not resolve" in p for p in problems))


class TestCatalogScan(unittest.TestCase):
    """One catalog walk that keeps only the requested keys (issue #422)."""

    def test_keeps_only_requested_keys(self):
        sources = {
            ("FIXTURE/bank0.syx", 4), (UNSELECTED_BANK, 1), (ALIAS_VOICE, None),
            # requested, but the catalog holds no voice there:
            (ALIAS_STREAM, 0), (ALIAS_STREAM, None), (ALIAS_VOICE, 0),
            ("FIXTURE/bank0.syx", None), (UNSELECTED_BANK, 3),
            ("FIXTURE/nowhere.syx", 0)}
        hashes = {fx_hash(4), fx_hash(9999)}
        resolution, names = vb.scan_catalog(alias_catalog(), sources, hashes)
        # OTHER_HASH is kept as a slot's hash although no one requested it
        # as a hash, and it gets no name set.
        self.assertEqual(resolution, {
            ("FIXTURE/bank0.syx", 4): fx_hash(4),
            (UNSELECTED_BANK, 1): OTHER_HASH,
            (ALIAS_VOICE, None): fx_hash(4)})
        # fx_hash(4) keeps names from paths that no one requested.
        self.assertEqual(names, {fx_hash(4): set(ALIAS_NAMES)})

    def test_manifest_requests_are_independent(self):
        m = fixture_manifest()
        m["entries"][7]["source"]["catalog_slot"] = 8        # wrong slot
        m["entries"][9]["canonical_hash"] = "not-a-hash"     # source only
        m["entries"][10]["source"] = {"kind": "original",    # hash only
                                      "authorship": "fixture",
                                      "record": "tests/test_bank128.py"}
        del m["entries"][11]["source"]["catalog_slot"]       # hash only
        sources, hashes = vb.requested_lookups(m["entries"])
        bank0 = {("FIXTURE/bank0.syx", slot) for slot in range(32)}
        self.assertEqual(
            {key for key in sources if key[0] == "FIXTURE/bank0.syx"},
            bank0 - {("FIXTURE/bank0.syx", slot) for slot in (7, 10, 11)})
        self.assertEqual(len(sources), 125)
        self.assertEqual(hashes,
                         {fx_hash(k) for k in range(128)} - {fx_hash(9)})

    def test_fixture_manifest_keeps_one_key_per_entry(self):
        catalog = alias_catalog()
        sources, hashes = vb.requested_lookups(alias_manifest()["entries"])
        resolution, names = vb.scan_catalog(catalog, sources, hashes)
        ref_resolution, ref_names = reference_indexes(catalog)
        self.assertEqual((len(resolution), len(names)), (127, 127))
        self.assertEqual((len(ref_resolution), len(ref_names)), (132, 129))
        self.assertEqual(resolution, {k: ref_resolution[k] for k in sources})
        self.assertEqual(names, {h: ref_names[h] for h in hashes})

    def test_all_keys_reproduce_the_complete_indexes(self):
        catalog = alias_catalog()
        ref_resolution, ref_names = reference_indexes(catalog)
        self.assertEqual(
            vb.scan_catalog(catalog, set(ref_resolution), set(ref_names)),
            (ref_resolution, ref_names))

    def test_negative_hash_index_is_ignored(self):
        catalog = alias_catalog()
        self.assertEqual(catalog["hashes"][-1], OTHER_HASH)
        resolution, names = vb.scan_catalog(
            catalog, {(UNSELECTED_BANK, 3)}, set(catalog["hashes"]))
        self.assertEqual(resolution, {})
        self.assertEqual(names[OTHER_HASH], {"OTHER"})
        self.assertNotIn("NEVER-HASHED", set().union(*names.values()))

    def test_validation_walks_the_catalog_once(self):
        catalog = alias_catalog()
        catalog["entries"] = CountingEntries(catalog["entries"])
        problems, _, info = run(alias_manifest(), catalog)
        self.assertEqual(problems, [])
        self.assertEqual(alias_names(info), ALIAS_NAMES)
        self.assertEqual(catalog["entries"].walks, 1)

    def test_real_catalog_matches_the_complete_indexes(self):
        """Committed catalog: a bank-sized request, then every key.

        This does not cover the stream-name or negative-index rules. At
        snapshot 9bfe25ca the catalog has no name that only a stream
        records and no negative hash index, so a scan that skipped either
        would still match here. The synthetic alias_catalog() tests cover
        both.
        """
        catalog = real_catalog()
        if catalog is None:
            self.skipTest("committed catalog absent")
        ref_resolution, ref_names = reference_indexes(catalog)
        # The first 128 sources with distinct hashes, in catalog order.
        wanted: dict = {}
        for key, h in ref_resolution.items():
            wanted.setdefault(h, key)
            if len(wanted) == vb.BANK_SIZE:
                break
        self.assertEqual(len(wanted), vb.BANK_SIZE)
        resolution, names = vb.scan_catalog(catalog, set(wanted.values()),
                                            set(wanted))
        self.assertEqual(resolution, {k: h for h, k in wanted.items()})
        self.assertEqual(names, {h: ref_names[h] for h in wanted})
        self.assertLess(len(resolution), len(ref_resolution))
        self.assertLess(len(names), len(ref_names))

        self.assertEqual(
            vb.scan_catalog(catalog, set(ref_resolution), set(ref_names)),
            (ref_resolution, ref_names))


class TestCli(unittest.TestCase):
    def _run(self, *args):
        return subprocess.run([sys.executable, str(TOOL), *args],
                              capture_output=True, text=True)

    def test_missing_manifest_is_not_run(self):
        with tempfile.TemporaryDirectory() as td:
            r = self._run("--manifest", str(Path(td) / "absent.json"))
        self.assertEqual(r.returncode, 2)
        self.assertIn("NOT_RUN", r.stderr)

    def test_cli_pass_and_fail_with_report(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            cat_path = td / "catalog.json"
            cat_path.write_text(json.dumps(fixture_catalog()))
            m = fixture_manifest()
            m["catalog"]["snapshot_sha256"] = vb.sha256_file(cat_path)
            good = td / "good.json"
            good.write_text(json.dumps(m))
            report = td / "log.json"
            r = self._run("--manifest", str(good), "--catalog", str(cat_path),
                          "--report", str(report))
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("PASS", r.stdout)
            self.assertEqual(json.loads(report.read_text())["status"], "PASS")

            bad_m = copy.deepcopy(m)
            bad_m["entries"][5]["canonical_hash"] = \
                bad_m["entries"][4]["canonical_hash"]
            bad_m["entries"][5]["source"]["catalog_slot"] = 4
            bad = td / "bad.json"
            bad.write_text(json.dumps(bad_m))
            r = self._run("--manifest", str(bad), "--catalog", str(cat_path),
                          "--report", str(report))
            self.assertEqual(r.returncode, 1)
            self.assertIn("without a declared alias", r.stderr)
            self.assertEqual(json.loads(report.read_text())["status"], "FAIL")

    def test_cli_report_lists_alias_names(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            cat_path = td / "catalog.json"
            cat_path.write_text(json.dumps(alias_catalog()))
            m = alias_manifest()
            m["catalog"]["snapshot_sha256"] = vb.sha256_file(cat_path)
            manifest = td / "alias.json"
            manifest.write_text(json.dumps(m))
            report = td / "log.json"
            r = self._run("--manifest", str(manifest), "--catalog",
                          str(cat_path), "--report", str(report))
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("declared alias groups 1", r.stdout)
            log = json.loads(report.read_text())
            self.assertEqual(log["status"], "PASS")
            self.assertEqual(log["info"]["duplicate_groups"], [
                {"canonical_hash": fx_hash(4), "indices": [4, 5],
                 "catalog_alias_names": ALIAS_NAMES}])


if __name__ == "__main__":
    unittest.main()
