"""H03 core-contract tests (issues #25, #339, #350; DR-0008 / DR-0015 / DR-0016).

Covers, per issue #25 and issue #339 acceptance:
  - independent first-principles recomputation of:
      * half-open frame SPI completions 1 + floor((W - 1) / 194) -> 85 and 169
        (a completion at offset W belongs to the next frame);
      * reachable raw-wire event-application witnesses across adjacent frames
        under the DEC-014 commit set (opening occupancy = pops, admissions,
        closing occupancy, simultaneous pop+push rejection at full occupancy,
        skid stage in-flight); no mid-pop replenishment since DR-0016;
      * separate pricing of raw wire commands vs supplied host (host.py: 8
        writes per note-on, 1 per note-off/controller -> 160 writes for 16/16/16);
      * historical 16/16/16 regression vector under both original whole-period
        (17,260 / 17,344) and corrected arbitrary-phase (17,261 / 17,345) drain;
      * unresolved paper conservation upper bound (when service > 194 clk);
      * STALE evidence disposition (§6) and measured RTL deadline/overflow vs
        NOT_RUN / NO_VERDICT coverage over evidence/h03-event-admission/results.json;
  - every interface decision cites a DEC id in spec/contract-v1.json;
  - tools/h03_budget_check.py passes live (accepting negative planning margins);
  - negative controls:
      1. mutated op_evals unit (2 clk/eval) fails the checker;
      2. burst-stripped average-case budget fails the checker;
      3. restored whole-period drain bound (84 / 168) fails the checker;
      4. restored all-mixes PASS at 24.576 MHz (both bare verdict flip and
         restored 16/16/16 rows + PASS, refuted by the 100-note-on EE witness
         17,344 - 4,864 + 100 * 224 = 34,880, margin -2,112) fails the checker;
      5. fake PASS verdict at 12.288 MHz fails the checker;
      6. drifted evidence hash (H01 and H03 admission probe) fails the checker;
  - lockstep with docs/CONTRACT-CORE-v1.md, DR-0015, and N08 vectors.

Stdlib only (runs in make test-fast under DR-0009).
"""

import copy
import hashlib
import json
import os
import subprocess
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SPEC_PATH = os.path.join(REPO, "spec", "core-contract-v1.json")
CONTRACT_PATH = os.path.join(REPO, "spec", "contract-v1.json")
DOC_PATH = os.path.join(REPO, "docs", "CONTRACT-CORE-v1.md")
DR0015_PATH = os.path.join(
    REPO, "docs", "decision-records", "0015-h03-admission-budget-reconciliation.md"
)
DR0016_PATH = os.path.join(
    REPO,
    "docs",
    "decision-records",
    "0016-next-frame-commits-and-clear-on-read-overflow.md",
)
PROBE_RESULTS_PATH = os.path.join(
    REPO, "evidence", "h03-event-admission", "results.json"
)
TOOL = os.path.join(REPO, "tools", "h03_budget_check.py")
VECTORS_DIR = os.path.join(REPO, "reference", "release", "vectors")

sys_path = os.path.join(REPO, "tools")
if sys_path not in __import__("sys").path:
    __import__("sys").path.insert(0, sys_path)
import h03_budget_check


def load(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def sha256_path(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def max_completions_half_open(window_clks, period_clks):
    """Maximum completions in half-open [0, W) at arbitrary phase:
    offsets 0, P, ..., P * floor((W - 1) / P); offset W is in [W, 2W)."""
    assert window_clks >= 1 and period_clks >= 1
    return 1 + (window_clks - 1) // period_clks


def recompute(spec):
    """Independent recomputation from first principles (test-local)."""
    p = spec["premises"]
    evals_frame = p["polyphony"] * p["operators_per_note"] * p["frame_samples"]
    frames = p["sample_rate_hz"] // p["frame_samples"]
    frame_clks = {
        "12m288": 12288000 // frames,
        "24m576": 24576000 // frames,
    }
    totals = {}
    for key in ("12m288", "24m576"):
        total = 0
        for r in spec["budget_worst_case"]["rows"]:
            cnt = r[f"count_{key}"] if f"count_{key}" in r else r["count"]
            clk = r.get(f"clocks_{key}", r.get("clocks"))
            assert clk == r["unit_clks"] * cnt, f"row {r['id']} {key} arith"
            total += r["unit_clks"] * cnt
        totals[key] = total
    return {
        "evals_frame": evals_frame,
        "evals_second": evals_frame * frames,
        "frames": frames,
        "frame_clks": frame_clks,
        "totals": totals,
        "util": {k: totals[k] / frame_clks[k] for k in totals},
        "margin": {k: frame_clks[k] - totals[k] for k in totals},
    }


class TestBudgetArithmetic(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.spec = load(SPEC_PATH)
        cls.d00 = load(CONTRACT_PATH)

    def test_frame_facts(self):
        rc = recompute(self.spec)
        self.assertEqual(rc["evals_frame"], 6144)
        self.assertEqual(rc["evals_second"], 4608000)
        self.assertEqual(rc["frames"], 750)
        self.assertEqual(rc["frame_clks"]["12m288"], 16384)
        self.assertEqual(rc["frame_clks"]["24m576"], 32768)

    def test_arbitrary_phase_spi_completion_bounds(self):
        period = self.spec["event_interface"]["min_transaction_period_clks"]
        self.assertEqual(period, 194)
        self.assertEqual(max_completions_half_open(16384, period), 85)
        self.assertEqual(max_completions_half_open(32768, period), 169)
        # Offset W belongs to [W, 2W), never [0, W): 168 * 194 = 32592 < 32768 < 32786.
        self.assertEqual(168 * period, 32592)
        self.assertGreaterEqual(169 * period, 32768)
        self.assertEqual(84 * period, 16296)
        self.assertGreaterEqual(85 * period, 16384)

        rows = {r["id"]: r for r in self.spec["budget_worst_case"]["rows"]}
        drain = rows["write_queue_drain"]
        self.assertEqual(drain["count_12m288"], 85)
        self.assertEqual(drain["count_24m576"], 169)
        self.assertEqual(drain["clocks_12m288"], 85)
        self.assertEqual(drain["clocks_24m576"], 169)

    def test_reachable_all_note_on_witnesses(self):
        ev = self.spec["event_interface"]
        self.assertEqual(ev["queue_depth_evq"], 168)
        self.assertEqual(ev["rtl_occupied_strike_clks"], 26)
        self.assertTrue(ev["simultaneous_pop_on_full_evq_rejected"])
        self.assertEqual(ev["skid_max_in_flight_compliant"], 1)

        # Construct one continuous wire phase over two adjacent 12.288 MHz
        # frames. The registered skid push and EVQ admit trail receipt by
        # one and two clocks; none straddles either boundary in this phase.
        window = 16384
        receipt = range(1, 2 * window, ev["min_transaction_period_clks"])
        prior = [t for t in receipt if t < window]
        current = [t - window for t in receipt if t >= window]
        self.assertEqual((prior[0], prior[-1], len(prior)), (1, 16297, 85))
        self.assertEqual((current[0], current[-1], len(current)), (107, 16209, 84))
        self.assertLess(max(prior[-1], current[-1]) + 2, window)
        raw = self.spec["budget_worst_case"]["raw_wire_witnesses"]
        witness = raw["all_note_on_commit_set_witness"]["12m288"]
        self.assertEqual(witness["evq_open"], len(prior))
        self.assertEqual(witness["pops_noteon"], len(prior))
        for field in ("completions", "evq_admitted", "evq_close"):
            self.assertEqual(witness[field], len(current), field)
        self.assertEqual(witness["evq_rejected"], 0)
        self.assertEqual(witness["clocks"], 12312 + len(current) + 224 * len(prior))
        self.assertEqual(witness["margin"], window - witness["clocks"])

        rows = {r["id"]: r for r in self.spec["budget_worst_case"]["rows"]}
        self.assertEqual(rows["note_on_application"]["unit_clks"], 224)
        self.assertEqual(rows["note_off_application"]["unit_clks"], 48)
        self.assertEqual(rows["controller_events"]["unit_clks"], 32)
        self.assertEqual(rows["note_on_application"]["count_12m288"], 85)
        self.assertEqual(rows["note_on_application"]["count_24m576"], 168)
        self.assertEqual(rows["note_off_application"]["count"], 0)
        self.assertEqual(rows["controller_events"]["count_12m288"], 0)
        # the costliest 168-entry commit set is all note-ons (DR-0016)
        self.assertEqual(rows["controller_events"]["count_24m576"], 0)

    def test_row_arithmetic_totals_and_planning_verdicts(self):
        rc = recompute(self.spec)
        t = self.spec["budget_worst_case"]["totals"]
        self.assertEqual(t["clocks_12m288"], rc["totals"]["12m288"])
        self.assertEqual(t["clocks_24m576"], rc["totals"]["24m576"])
        self.assertEqual(t["clocks_12m288"], 31437)
        self.assertEqual(t["clocks_24m576"], 50113)
        self.assertAlmostEqual(t["utilization_12m288"], 31437 / 16384)
        self.assertAlmostEqual(t["utilization_24m576"], 50113 / 32768)
        self.assertEqual(t["margin_12m288"], -15053)
        self.assertEqual(t["margin_24m576"], -17345)
        self.assertEqual(t["verdict_12m288"], "FAIL")
        self.assertEqual(t["verdict_24m576"], "FAIL")

    def test_historical_16_16_16_regression_preserved(self):
        rows = {r["id"]: r for r in self.spec["budget_worst_case"]["rows"]}
        event_ids = {"note_on_application", "note_off_application", "controller_events"}
        non_ev_non_drain = sum(
            r["clocks"]
            for r in rows.values()
            if r["id"] not in event_ids and r["id"] != "write_queue_drain"
        )
        self.assertEqual(non_ev_non_drain, 12312)
        hist_ev = (
            16 * rows["note_on_application"]["unit_clks"]
            + 16 * rows["note_off_application"]["unit_clks"]
            + 16 * rows["controller_events"]["unit_clks"]
        )
        self.assertEqual(hist_ev, 4864)

        reg = self.spec["budget_worst_case"]["historical_regression_vector"]
        self.assertEqual(reg["raw_wire_writes"], 48)
        self.assertEqual(reg["supplied_host_writes"], 160)

        orig = reg["original_whole_period_drain"]
        self.assertEqual(orig["clocks_12m288"], non_ev_non_drain + 84 + hist_ev)
        self.assertEqual(orig["clocks_24m576"], non_ev_non_drain + 168 + hist_ev)
        self.assertEqual(orig["clocks_12m288"], 17260)
        self.assertEqual(orig["clocks_24m576"], 17344)
        self.assertEqual(orig["margin_12m288"], -876)
        self.assertEqual(orig["margin_24m576"], 15424)
        self.assertEqual(orig["verdict_12m288"], "FAIL")
        self.assertEqual(orig["verdict_24m576"], "PASS")

        arb = reg["arbitrary_phase_drain"]
        self.assertEqual(arb["clocks_12m288"], non_ev_non_drain + 85 + hist_ev)
        self.assertEqual(arb["clocks_24m576"], non_ev_non_drain + 169 + hist_ev)
        self.assertEqual(arb["clocks_12m288"], 17261)
        self.assertEqual(arb["clocks_24m576"], 17345)
        self.assertEqual(arb["margin_12m288"], -877)
        self.assertEqual(arb["margin_24m576"], 15423)
        self.assertEqual(arb["verdict_12m288"], "FAIL")
        self.assertEqual(arb["verdict_24m576"], "PASS")

    def test_raw_wire_vs_supplied_host_pricing_and_unresolved_bound(self):
        bw = self.spec["budget_worst_case"]
        raw = bw["raw_wire_witnesses"]
        # EE 100-note-on witness with original non-event rows: 17344 - 4864 + 22400 = 34880 (-2112)
        ee = raw["ee_100_note_on_original_non_event"]
        self.assertEqual(ee["clocks_24m576"], 17344 - 4864 + 100 * 224)
        self.assertEqual(ee["clocks_24m576"], 34880)
        self.assertEqual(ee["margin_24m576"], -2112)
        self.assertEqual(ee["verdict_24m576"], "FAIL")

        # Probe Frame 4 isolated application witnesses (0 drains, 0 patch commit):
        self.assertEqual(
            raw["probe_100_note_on_application_frame"]["clocks_24m576"], 34648
        )
        self.assertEqual(
            raw["probe_100_note_on_application_frame"]["margin_24m576"], -1880
        )
        self.assertEqual(
            raw["probe_168_note_on_application_frame"]["clocks_24m576"], 49880
        )
        self.assertEqual(
            raw["probe_168_note_on_application_frame"]["margin_24m576"], -17112
        )

        # Paper conservation bound under the commit set (DR-0016): the set is
        # the occupancy at the tick, bounded by the 168-entry evq and, from a
        # clean prior frame, by that frame's 85 admissions at 12.288 MHz.
        ub = raw["unresolved_paper_conservation_upper_bound"]
        self.assertEqual(ub["max_queued_note_ons_24m576"], 168)
        self.assertEqual(ub["clocks_24m576"], 12312 + 169 + 168 * 224)
        self.assertEqual(ub["margin_24m576"], 32768 - 50113)
        self.assertEqual(ub["max_queued_note_ons_12m288_clean_prior"], 85)
        self.assertEqual(ub["clocks_12m288_clean_prior"], 12312 + 85 + 85 * 224)
        self.assertEqual(ub["margin_12m288_clean_prior"], 16384 - 31437)
        cs = raw["all_note_on_commit_set_witness"]
        self.assertEqual(cs["24m576"], {
            "skid_open": 0, "evq_open": 168, "completions": 169, "evq_admitted": 168,
            "evq_rejected": 1, "pops_noteon": 168, "evq_close": 168, "skid_close": 0,
            "clocks": 50113, "margin": -17345, "verdict": "FAIL"})
        self.assertEqual(cs["12m288"]["pops_noteon"], 85)
        self.assertEqual(raw["mixed_cc123_frame_4"]["event_clks"], 167 * 224 + 32)
        self.assertEqual(raw["mixed_cc123_frame_4"]["clocks_24m576"], 12248 + 169 + 167 * 224 + 32)

        # Supplied host (src/gf180_dx7/host.py): 8 writes/note-on, 1/note-off, 1/controller, 1 poll
        host = bw["supplied_host_pricing"]
        self.assertEqual(host["note_on_writes"], 8)
        self.assertEqual(host["note_off_writes"], 1)
        self.assertEqual(host["controller_writes"], 1)
        self.assertEqual(host["status_poll_windows"], 1)
        self.assertEqual(host["write_cap_12m288"], 83)
        self.assertEqual(host["write_cap_24m576"], 167)
        self.assertEqual(
            16 * host["note_on_writes"]
            + 16 * host["note_off_writes"]
            + 16 * host["controller_writes"],
            160,
        )
        self.assertFalse(host["historical_16_16_16_admitted_12m288"])
        self.assertTrue(host["historical_16_16_16_admitted_24m576"])
        # Single-frame host note-off burst (48 clk/write > 224/8 = 28 clk/write):
        self.assertEqual(
            host["single_frame_cost_maximizing"]["clocks_12m288"], 12312 + 85 + 83 * 48
        )
        self.assertEqual(host["single_frame_cost_maximizing"]["margin_12m288"], 3)
        self.assertEqual(
            host["single_frame_cost_maximizing"]["clocks_24m576"],
            12312 + 169 + 167 * 48,
        )
        self.assertEqual(host["single_frame_cost_maximizing"]["margin_24m576"], 12271)
        # Consecutive translated frames apply the prior host frame’s write cap:
        self.assertEqual(
            host["translated_note_off_carry_scenario"]["clocks_12m288"],
            12312 + 85 + 83 * 48,
        )
        self.assertEqual(
            host["translated_note_off_carry_scenario"]["margin_12m288"], 3
        )
        self.assertEqual(
            host["translated_note_off_carry_scenario"]["clocks_24m576"],
            12312 + 169 + 167 * 48,
        )
        self.assertEqual(
            host["translated_note_off_carry_scenario"]["margin_24m576"], 12271
        )
        self.assertEqual(host["translated_note_off_verdict_12m288"], "PASS")
        self.assertEqual(host["translated_note_off_verdict_24m576"], "PASS")
        self.assertEqual(host["verdict_12m288"], "NO_VERDICT")
        self.assertEqual(host["verdict_24m576"], "NO_VERDICT")

    def test_measured_anchor_h01(self):
        rows = {r["id"]: r for r in self.spec["budget_worst_case"]["rows"]}
        self.assertEqual(rows["op_evals"]["unit_class"], "measured")
        self.assertEqual(rows["op_evals"]["unit_clks"], 1)
        report = load(
            os.path.join(REPO, "evidence", "h01-operator-probe", "synth_report.json")
        )
        self.assertEqual(report["cycles_per_operator"]["throughput_clks_per_eval"], 1)


class TestAdmissionProbeEvidenceAndStaleDisposition(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.spec = load(SPEC_PATH)
        cls.probe = load(PROBE_RESULTS_PATH)

    def test_probe_source_hashes_and_conservation(self):
        for rel, digest in self.probe["source_sha256"].items():
            self.assertEqual(sha256_path(os.path.join(REPO, rel)), digest, rel)

        runs = {r["id"]: r for r in self.probe["exercised_runs"]}
        for required_id in (
            "burst_100_sustained",
            "burst_168_sustained",
            "burst_169_sustained",
            "burst_100_reset_patch",
            "phase_max_170",
            "skid_straddle_169",
            "sim_pop_reject_170",
            "carry_replenish_337",
            "carry_cc123_337",
            "tick_edge_before",
            "tick_edge_on",
            "tick_edge_after",
            "tick_edge_drain",
        ):
            self.assertIn(required_id, runs)
            run = runs[required_id]
            self.assertEqual(run["final_sticky_overrun"], 0)
            self.assertEqual(run["commit_boundary"], "PASS", required_id)
            for fr in run["frames"]:
                # DEC-014 commit boundary: the set is the opening occupancy
                # plus the F_COMMIT-cycle admission, spent exactly, with no
                # same-frame application and no pop-less pointer advance
                self.assertEqual(fr["pops_early"], 0, (required_id, fr["frame"]))
                self.assertEqual(fr["rp_lost"], 0, (required_id, fr["frame"]))
                if fr["budget"] >= 0:
                    self.assertEqual(fr["budget"], fr["evq_open"] + fr["carry_admits"])
                    self.assertEqual(fr["pops_noteon"] + fr["pops_other"], fr["budget"])
                # Skid conservation
                drains = fr["drains_sec0"] + fr["drains_sec1"]
                self.assertEqual(
                    fr["skid_open"] + (fr["skid_pushes"] - fr["skid_rej"]) - drains,
                    fr["skid_close"],
                )
                # SEC=0 split
                self.assertEqual(fr["drains_sec0"], fr["evq_admit"] + fr["evq_rej"])
                # EVQ conservation
                pops = fr["pops_noteon"] + fr["pops_other"]
                self.assertEqual(
                    fr["evq_open"] + fr["evq_admit"] - pops, fr["evq_close"]
                )
                self.assertEqual(fr["skid_rej"], 0)
                if fr["evq_rej"] > 0:
                    self.assertEqual(fr["rejection_stage"], "event_queue")

        # Specific boundary & rejection checks:
        b169 = {f["frame"]: f for f in runs["burst_169_sustained"]["frames"]}
        self.assertEqual(b169[3]["evq_rej"], 1)
        self.assertEqual(b169[3]["rejection_stage"], "event_queue")
        self.assertEqual(b169[4]["strikes"], 168)
        self.assertEqual(runs["burst_169_sustained"]["final_sticky_overflow"], 1)

        pmax = {f["frame"]: f for f in runs["phase_max_170"]["frames"]}
        self.assertEqual((pmax[3]["first_push"], pmax[3]["last_push"]), (0, 32592))
        self.assertEqual(pmax[3]["skid_pushes"], 169)
        self.assertEqual(pmax[3]["completions"], 168)
        self.assertEqual(pmax[3]["evq_rej"], 0)
        self.assertEqual(pmax[4]["first_push"], 18)
        # the frame-4 arrival at offset 18 is not applied in frame 4
        self.assertEqual((pmax[4]["pops_noteon"], pmax[4]["evq_close"]), (168, 1))
        self.assertEqual((pmax[5]["pops_noteon"], pmax[5]["evq_close"]), (1, 0))

        sstr = {f["frame"]: f for f in runs["skid_straddle_169"]["frames"]}
        self.assertEqual(sstr[2]["first_push"], 32767)
        self.assertEqual(sstr[2]["skid_close"], 1)
        self.assertEqual(sstr[3]["skid_open"], 1)
        self.assertEqual(sstr[3]["drains_sec0"], 169)

        simr = {f["frame"]: f for f in runs["sim_pop_reject_170"]["frames"]}
        self.assertEqual(simr[4]["first_push"], 0)  # offset 32768 of Frame 3 -> Frame 4
        self.assertEqual(simr[4]["sim_pop_rej"], 1)  # DR-0015: rejected despite the pop
        self.assertEqual(simr[4]["strikes"], 168)   # nothing admitted in frame 4 applies there
        self.assertEqual(simr[4]["evq_close"], 2)
        self.assertEqual((simr[5]["pops_noteon"], simr[5]["evq_close"]), (2, 0))
        retry = runs["sim_pop_reject_170"]["retry"]
        self.assertEqual((retry["reject_frame"], retry["retry_admit_frame"],
                          retry["retry_pop_frame"], retry["pops"]), (4, 4, 5, 1))

        # the historical frame 4: 168 opening entries, 169 same-frame arrivals,
        # none applied early; the 169th meets the still-full queue (DR-0015)
        crep = {f["frame"]: f for f in runs["carry_replenish_337"]["frames"]}
        self.assertEqual(crep[4]["evq_open"], 168)
        self.assertEqual(crep[4]["evq_admit"], 168)
        self.assertEqual(crep[4]["evq_rej"], 1)
        self.assertEqual(crep[4]["pops_noteon"], 168)
        self.assertEqual(crep[4]["strikes"], 168)
        self.assertEqual(crep[4]["evq_close"], 168)
        self.assertEqual(crep[5]["pops_noteon"], 168)
        self.assertEqual(runs["carry_replenish_337"]["final_sticky_overflow"], 1)

        # The actual final synchronized SPI edge owns the frame. Track both
        # pipeline stages and compare the first affected sample.
        expected = {
            # wire, skid push, EVQ admission, pop (frame, offset)
            "tick_edge_before": (3, 32766, 3, 32767, 4, 0, 4, 1),
            "tick_edge_on": (3, 32767, 4, 0, 4, 1, 4, 2),
            "tick_edge_after": (4, 0, 4, 1, 4, 2, 5, 1),
            "tick_edge_drain": (4, 492, 4, 493, 4, 494, 5, 1),
        }
        for rid, placement in expected.items():
            e = runs[rid]["edge"]
            fields = ("wire_frame", "wire_off", "push_frame", "push_off",
                      "admit_frame", "admit_off", "pop_frame", "pop_off")
            self.assertEqual(tuple(e[k] for k in fields), placement, rid)
            self.assertEqual((e["pops"], e["diff_frame"], e["diff_sample"]),
                             (1, e["wire_frame"] + 1, 0), rid)
            self.assertNotEqual(e["ctl_sample0"], 0, rid)
        self.assertEqual(runs["tick_edge_drain"]["frames"][1]["pops_noteon"], 168)

    def test_mixed_frame_exceeds_all_note_on_event_cost(self):
        runs = {r["id"]: r for r in self.probe["exercised_runs"]}
        pure, mixed = (
            next(f for f in runs[name]["frames"] if f["frame"] == 4)
            for name in ("carry_replenish_337", "carry_cc123_337")
        )
        for fr in (pure, mixed):
            self.assertEqual((fr["evq_open"], fr["evq_admit"], fr["evq_rej"]), (168, 168, 1))
            self.assertEqual((fr["commits"], fr["overrun"], fr["overflow"]), (0, 0, 1))
            self.assertEqual(fr["budget"], 168)
        self.assertEqual((mixed["pops_cc123"], mixed["evq_close"], mixed["busy_clks"]),
                         (1, 168, 7588))
        self.assertEqual((pure["strikes"], mixed["strikes"]), (168, 167))
        rows = {r["id"]: r["unit_clks"] for r in self.spec["budget_worst_case"]["rows"]}

        def event_cost(fr):
            return (
                fr["strikes"] * rows["note_on_application"]
                + fr["pops_cc123"] * rows["controller_events"]
            )

        self.assertEqual(event_cost(pure), 37632)
        self.assertEqual(event_cost(mixed), 37440)
        # DR-0016: the all-note-on commit set is the costliest measured mix
        self.assertGreater(event_cost(pure), event_cost(mixed))

    def test_stale_and_not_run_dispositions_recorded(self):
        disp = self.spec["evidence_disposition"]
        self.assertEqual(
            disp["amendment_record"],
            "docs/decision-records/0016-next-frame-commits-and-clear-on-read-overflow.md",
        )
        self.assertTrue(os.path.isfile(DR0015_PATH))
        self.assertTrue(os.path.isfile(DR0016_PATH))
        self.assertEqual(
            disp["rtl_measured"]["24m576_all_admissible_deadline"], "NO_VERDICT"
        )
        self.assertEqual(disp["rtl_measured"]["24m576_commit_boundary_exercised"], "PASS")
        self.assertEqual(disp["rtl_measured"]["24m576_commit_boundary_negative_control"], "PASS")
        self.assertEqual(disp["rtl_measured"]["24m576_probes_exercised"], 13)
        self.assertEqual(self.spec["amendment_issue"], 350)
        ev = self.spec["event_interface"]
        self.assertTrue(ev["rtl_conformance"]["commit_boundary"].startswith("PASS"))
        self.assertTrue(ev["rtl_conformance"]["overflow_policy"].startswith("PASS"))
        self.assertNotIn("rtl_conformance_gaps", ev)
        # the negative control must demonstrably fail the boundary assertion
        controls = self.probe["negative_controls"]
        self.assertEqual({c["id"] for c in controls},
                         {"carry_replenish_337", "tick_edge_drain", "sim_pop_reject_170"})
        for c in controls:
            self.assertEqual(c["status"], "PASS")
            self.assertNotEqual(c["exit_code"], 0)
            self.assertIn("DEC-014 commit boundary violated", c["failing_assertion"])
            self.assertTrue(c["frame_lines"] or c["trace"])
        crep_ctl = next(c for c in controls if c["id"] == "carry_replenish_337")
        self.assertIn("26 pop(s) in frame 4", crep_ctl["failing_assertion"])
        drain_ctl = next(c for c in controls if c["id"] == "tick_edge_drain")
        self.assertTrue(any("pop frame=4" in t for t in drain_ctl["trace"]))
        self.assertEqual(self.probe["verdicts"]["commit_boundary_exercised_24m576"], "PASS")
        self.assertEqual(self.probe["verdicts"]["commit_boundary_negative_control_detected"], "PASS")

        self.assertEqual(
            disp["rtl_measured"]["12m288_rtl_deadline_and_overflow"], "NOT_RUN"
        )
        stale = {s["id"]: s for s in disp["stale_evidence"]}
        self.assertIn("h07_schedule_and_burst", stale)
        self.assertIn("core_refreeze_f33cecbd_evidence", stale)
        self.assertIn("h08_pin_burst_bound", stale)
        for item in stale.values():
            self.assertEqual(item["status"], "STALE")

        not_run = {c["id"]: c for c in self.probe["not_run_cases"]}
        self.assertIn("clk_12m288_rtl_probe", not_run)
        for item in not_run.values():
            self.assertEqual(item["status"], "NOT_RUN")


class TestInterfaceCitations(unittest.TestCase):
    def test_every_cited_dec_id_exists(self):
        spec = load(SPEC_PATH)
        d00 = load(CONTRACT_PATH)
        known = set(d00["decisions"])
        cites = []
        for row in spec["budget_worst_case"]["rows"]:
            cites += [(row["id"], d) for d in row.get("dec_ids", [])]
        for section in (
            "patch_interface",
            "event_interface",
            "status_word",
            "reset_boot",
        ):
            cites += [(section, d) for d in spec[section].get("dec_ids", [])]
        for mod in spec["modules"]:
            cites += [(mod["name"], d) for d in mod.get("dec_ids", [])]
        self.assertTrue(cites)
        for label, dec in cites:
            self.assertIn(dec, known, f"{label} cites unknown {dec}")

    def test_no_per_sample_host_dependency(self):
        spec = load(SPEC_PATH)
        self.assertIn("DEC-010", spec["event_interface"]["dec_ids"])
        with open(DOC_PATH, "r", encoding="utf-8") as f:
            doc = f.read()
        self.assertIn("No per-sample host dependency", doc)


class TestQueueLatencyConstants(unittest.TestCase):
    def test_queue_and_latency_constants_present(self):
        spec = load(SPEC_PATH)
        ev = spec["event_interface"]
        self.assertEqual(ev["queue_depth_skid"], 8)
        self.assertEqual(ev["queue_entry_bits"], 49)
        self.assertEqual(ev["queue_depth_evq"], 168)
        self.assertEqual(ev["drain_rate_writes_per_clk"], 1)
        self.assertEqual(ev["min_transaction_period_clks"], 194)
        self.assertIn("before the first sample of frame N+1", ev["commit_boundary"])
        self.assertIn("cleared on read", ev["overflow_policy"])
        self.assertIn("host retries", ev["overflow_policy"])
        lat = spec["latency"]
        self.assertEqual(lat["commit_bound_frames"], 1)
        self.assertEqual(lat["worst_case_to_sdata_samples"], 128)


class TestToolAndControls(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.spec = load(SPEC_PATH)

    def test_budget_check_tool_passes_with_negative_planning_margin(self):
        proc = subprocess.run(
            ["python3", TOOL],
            capture_output=True,
            text=True,
            cwd=REPO,
            timeout=300,
            check=False,
        )
        self.assertEqual(
            proc.returncode, 0, f"tool failed:\n{proc.stdout}\n{proc.stderr}"
        )
        self.assertIn("PASS", proc.stdout)
        self.assertIn("FAIL", proc.stdout)  # both planning verdicts are FAIL

    def test_negative_control_mutated_unit_fails(self):
        bad = copy.deepcopy(self.spec)
        for row in bad["budget_worst_case"]["rows"]:
            if row["id"] == "op_evals":
                row["unit_clks"] = 2
                row["clocks"] = 2 * row["count"]
        fails = h03_budget_check.check_spec(bad)
        self.assertTrue(fails)
        self.assertTrue(any("op_evals" in f for f in fails), fails)

    def test_negative_control_average_case_budget_fails(self):
        bad = copy.deepcopy(self.spec)
        burst = {"note_on_application", "note_off_application", "controller_events"}
        bad["budget_worst_case"]["rows"] = [
            r for r in bad["budget_worst_case"]["rows"] if r["id"] not in burst
        ]
        fails = h03_budget_check.check_spec(bad)
        self.assertTrue(fails)
        self.assertTrue(
            any("required worst-case budget row missing" in f for f in fails), fails
        )

    def test_impossible_two_frame_wire_phase_fails(self):
        bad = copy.deepcopy(self.spec)
        row = bad["budget_worst_case"]["raw_wire_witnesses"]["all_note_on_commit_set_witness"]["12m288"]
        row.update(completions=85, evq_admitted=85, evq_close=85, clocks=31437, margin=-15053)
        fails = h03_budget_check.check_spec(bad)
        self.assertTrue(any("12m288.completions" in error for error in fails), fails)

    def test_negative_control_restored_whole_period_drain_bound_fails(self):
        """Restoring floor(W / 194) = 84 / 168 must be rejected."""
        bad = copy.deepcopy(self.spec)
        for row in bad["budget_worst_case"]["rows"]:
            if row["id"] == "write_queue_drain":
                row["count_12m288"] = 84
                row["clocks_12m288"] = 84
                row["count_24m576"] = 168
                row["clocks_24m576"] = 168
        bad["budget_worst_case"]["totals"]["clocks_12m288"] -= 1
        bad["budget_worst_case"]["totals"]["margin_12m288"] += 1
        bad["budget_worst_case"]["totals"]["utilization_12m288"] = (
            bad["budget_worst_case"]["totals"]["clocks_12m288"] / 16384.0
        )
        bad["budget_worst_case"]["totals"]["clocks_24m576"] -= 1
        bad["budget_worst_case"]["totals"]["margin_24m576"] += 1
        bad["budget_worst_case"]["totals"]["utilization_24m576"] = (
            bad["budget_worst_case"]["totals"]["clocks_24m576"] / 32768.0
        )
        fails = h03_budget_check.check_spec(bad)
        self.assertTrue(fails, "whole-period 84/168 drain bound must fail")
        self.assertTrue(
            any("write_queue_drain" in f and "85/169" in f for f in fails), fails
        )

    def test_negative_control_restored_all_mixes_pass_24m576_fails(self):
        """Restoring an all-mixes PASS at 24.576 MHz must fail both when flipping
        verdict_24m576 alone and when restoring 16/16/16 counts + PASS."""
        # Case A: flip verdict_24m576 directly
        bad_verdict = copy.deepcopy(self.spec)
        bad_verdict["budget_worst_case"]["totals"]["verdict_24m576"] = "PASS"
        fails_a = h03_budget_check.check_spec(bad_verdict)
        self.assertTrue(fails_a)
        self.assertTrue(any("verdict_24m576" in f for f in fails_a), fails_a)

        # Case B: restore historical 16/16/16 rows and recompute totals as PASS
        bad_rows = copy.deepcopy(self.spec)
        for row in bad_rows["budget_worst_case"]["rows"]:
            if row["id"] == "note_on_application":
                row.pop("count_12m288", None)
                row.pop("clocks_12m288", None)
                row.pop("count_24m576", None)
                row.pop("clocks_24m576", None)
                row["count"] = 16
                row["clocks"] = 16 * 224
            elif row["id"] == "note_off_application":
                row["count"] = 16
                row["clocks"] = 16 * 48
            elif row["id"] == "controller_events":
                for key in ("12m288", "24m576"):
                    row.pop(f"count_{key}")
                    row.pop(f"clocks_{key}")
                row["count"] = 16
                row["clocks"] = 16 * 32
        bad_rows["budget_worst_case"]["totals"].update(
            {
                "clocks_12m288": 17261,
                "utilization_12m288": 17261 / 16384.0,
                "margin_12m288": 16384 - 17261,
                "verdict_12m288": "FAIL",
                "clocks_24m576": 17345,
                "utilization_24m576": 17345 / 32768.0,
                "margin_24m576": 32768 - 17345,
                "verdict_24m576": "PASS",
            }
        )
        fails_b = h03_budget_check.check_spec(bad_rows)
        self.assertTrue(fails_b, "restored 16/16/16 all-mixes PASS must fail")
        self.assertTrue(
            any(
                "34880" in f or "194" in f or "note_on_application" in f
                for f in fails_b
            ),
            fails_b,
        )

    def test_disposition_rejects_false_planning_and_measurement_claims(self):
        for section, key, value in (
            ("planning_verdicts", "24m576_all_admissible_raw_wire", "PASS"),
            ("planning_verdicts", "24m576_supplied_host", "PASS"),
            ("planning_verdicts", "12m288_translated_note_off_scenario", "FAIL"),
            ("planning_verdicts", "12m288_historical_16_16_16", "PASS"),
            ("rtl_measured", "12m288_all_admissible_deadline", "PASS"),
            ("rtl_measured", "24m576_overrun_exercised", 1),
            ("rtl_measured", "24m576_max_busy_clks_exercised", 0),
            ("rtl_measured", "24m576_overflow_stage", "none"),
            ("rtl_measured", "24m576_commit_boundary_exercised", "FAIL"),
            ("rtl_measured", "24m576_commit_boundary_negative_control", "FAIL"),
            ("rtl_measured", "24m576_probes_exercised", 9),
        ):
            with self.subTest(field=key):
                bad = copy.deepcopy(self.spec)
                bad["evidence_disposition"][section][key] = value
                fails = h03_budget_check.check_spec(bad)
                self.assertTrue(
                    any(f"evidence_disposition.{section}.{key}" in f for f in fails),
                    fails,
                )

    def test_negative_control_fake_pass_verdict_12m288_fails(self):
        bad = copy.deepcopy(self.spec)
        bad["budget_worst_case"]["totals"]["verdict_12m288"] = "PASS"
        fails = h03_budget_check.check_spec(bad)
        self.assertTrue(fails)
        self.assertTrue(any("verdict_12m288" in f for f in fails), fails)

    def test_negative_control_hash_drift_fails(self):
        bad = copy.deepcopy(self.spec)
        bad["depends_on"]["h01_evidence"]["synth_report"]["sha256"] = "0" * 64
        fails = h03_budget_check.check_spec(bad)
        self.assertTrue(fails)
        self.assertTrue(any("drifted" in f for f in fails), fails)

        bad_probe = copy.deepcopy(self.spec)
        bad_probe["depends_on"]["h03_admission_probe"]["probe_results"]["sha256"] = (
            "0" * 64
        )
        fails_p = h03_budget_check.check_spec(bad_probe)
        self.assertTrue(fails_p)
        self.assertTrue(any("drifted" in f for f in fails_p), fails_p)


class TestDocLockstep(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.spec = load(SPEC_PATH)
        with open(DOC_PATH, "r", encoding="utf-8") as f:
            cls.doc = f.read()

    def test_headline_and_amended_figures_present(self):
        rc = recompute(self.spec)
        self.assertIn("12.288 MHz does NOT close", self.doc)
        self.assertIn(f"{rc['totals']['12m288']:,}", self.doc)
        self.assertIn(f"{rc['totals']['24m576']:,}", self.doc)
        self.assertIn("17,260", self.doc)
        self.assertIn("17,344", self.doc)
        self.assertIn("17,261", self.doc)
        self.assertIn("17,345", self.doc)
        self.assertIn("34,880", self.doc)
        self.assertIn("169", self.doc)
        self.assertIn("85", self.doc)
        self.assertIn("DR-0015", self.doc)
        self.assertIn("DR-0016", self.doc)
        self.assertIn("STALE", self.doc)
        self.assertIn("NO_VERDICT", self.doc)
        self.assertIn("NOT_RUN", self.doc)

    def test_clock_target_table_reports_direct_host_verdicts(self):
        table = self.doc.split("## 1. Frame and clock targets", 1)[1].split("## 2.", 1)[0]
        verdicts = self.spec["evidence_disposition"]["planning_verdicts"]
        for mhz, key in (("12.288", "12m288"), ("24.576", "24m576")):
            row, = (line for line in table.splitlines() if line.startswith(f"| {mhz} MHz"))
            self.assertIn(f"Direct supplied host **{verdicts[key + '_supplied_host']}**", row)

    def test_modules_and_n08_conformance_cases_exist(self):
        bundled = {
            name[:-4] for name in os.listdir(VECTORS_DIR) if name.endswith(".f32")
        }
        self.assertGreaterEqual(len(bundled), 51)
        for mod in self.spec["modules"]:
            self.assertIn(mod["name"], self.doc)
            for case in mod.get("conformance_vectors", []):
                self.assertIn(case, bundled)


if __name__ == "__main__":
    unittest.main()
