"""Lock the item 6 grader input to the core contract, DR-0008 and statement."""

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from gen_item6_view import derive_status, render_view
from sha256_helpers import sha256_file

CONTRACT = ROOT / "spec/core-contract-v1.json"
VIEW = ROOT / "spec/core-contract-v1.signoff.json"
DECISION = ROOT / "docs/decision-records/0008-core-schedule-contract.md"
STATEMENT = ROOT / "signoff/item6-not-applicable-statement.json"

# Preserve the owner's original wording even after a later ruling.
PROPOSED = """\
- **Status:** Proposed (owner sign-off requested on the clock-target choice:
  24.576 MHz design point with the 12.288 MHz fallback recorded as
  worst-case-infeasible); the remaining contract terms are
  Accepted-by-default per D00 section 0 unless the owner rules otherwise
- **Date:** 2026-09-20
"""

# The #302 measurement: ratifying the real wording by editing only the
# leading word leaves the by-default continuation inside the bullet, so the
# whole-bullet qualifier rule under-reports it. The ratification edit must
# reword the bullet itself, as REWORDED does.
LEADING_WORD_RATIFIED = PROPOSED.replace(
    "**Status:** Proposed (owner sign-off requested",
    "**Status:** Ratified (owner sign-off requested",
    1,
)

REWORDED = """\
- **Status:** Ratified (owner sign-off requested on the clock-target choice:
  24.576 MHz design point with the 12.288 MHz fallback recorded as
  worst-case-infeasible)
- **Remaining terms:** Accepted-by-default per D00 section 0 unless the
  owner rules otherwise
- **Date:** 2026-09-20
"""


class Item6ContractViewTest(unittest.TestCase):
    def assert_matches_sources(self, view, dr_text):
        budget = json.loads(CONTRACT.read_bytes())["budget_worst_case"]
        statement = json.loads(STATEMENT.read_bytes())
        ids = [row["id"] for row in view["rows"]]
        self.assertEqual(
            ids, budget["required_row_ids"], "contract row IDs or order differ"
        )
        self.assertCountEqual(
            ids, [row["id"] for row in statement["rows"]], "statement coverage differs"
        )
        self.assertEqual(view["rows"], budget["rows"], "contract row content differs")
        self.assertEqual(
            view["contract_sha256"], sha256_file(CONTRACT), "contract hash differs"
        )
        self.assertEqual(
            view["status"], derive_status(dr_text), "DR-0008 status differs"
        )

    def assert_ratification_scope(self, view):
        budget = json.loads(CONTRACT.read_bytes())["budget_worst_case"]
        self.assertEqual(
            view["ratification_scope"],
            {
                "decision": "clock_target",
                "design_point_hz": 24_576_000,
                "fallback_hz": 12_288_000,
                "fallback_planning_verdict": "FAIL",
            },
        )
        self.assertEqual(
            view["ratification_scope"]["fallback_planning_verdict"],
            budget["totals"]["verdict_12m288"],
        )
        assessment = view["schedule_assessment"]
        rows = {row["id"]: row for row in view["rows"]}
        events = ("note_on_application", "note_off_application", "controller_events")
        counts = budget["historical_regression_vector"]["event_counts"]
        self.assertEqual(list(counts.values()), [16, 16, 16])
        self.assertEqual(assessment["historical_vector_event_counts"], counts)
        design_frame = 32_768
        # Probe frame 4 completes 100 strikes after all drains in frame 3.
        # All other H03 costs stay fixed. Frame 4 has no patch commit.
        replaced = {*events, "write_queue_drain", "patch_commit"}
        fixed_clocks = sum(
            row["clocks"] for key, row in rows.items() if key not in replaced
        )
        historical_cost = (
            fixed_clocks + rows["write_queue_drain"]["clocks_24m576"]
            + rows["patch_commit"]["clocks"]
            + sum(counts[key] * rows[key]["unit_clks"] for key in events)
        )
        self.assertEqual(assessment["vector_margin_clocks_24m576"], 15_423)
        self.assertEqual(design_frame - historical_cost, 15_423)

        application_cost = fixed_clocks + 100 * rows["note_on_application"]["unit_clks"]
        self.assertEqual(design_frame - application_cost, -1_880)
        self.assertEqual(
            assessment["all_admissible_frames_planning_24m576"],
            "FAIL",
            "100 completed strikes exceed the planning budget",
        )
        self.assertEqual(assessment["all_admissible_frames_rtl_deadline"], "NO_VERDICT")

    def test_committed_ratification_scope(self):
        view = json.loads(VIEW.read_bytes())
        self.assertEqual(view["status"], "ratified")
        self.assert_ratification_scope(view)

    def test_pre_dr0016_commit_set_rows_are_rejected(self):
        view = json.loads(VIEW.read_bytes())
        note_on = next(row for row in view["rows"] if row["id"] == "note_on_application")
        self.assertEqual(note_on["count_12m288"], 85)
        self.assertEqual(note_on["count_24m576"], 168)
        # Retaining DR-0015's row during the merge must fail even if the
        # decision status and contract hash are updated correctly.
        note_on["count_12m288"] = 98
        note_on["count_24m576"] = 194
        with self.assertRaisesRegex(AssertionError, "contract row content differs"):
            self.assert_matches_sources(view, DECISION.read_text())

    def test_ratified_all_frame_planning_pass_is_rejected(self):
        contract = json.loads(CONTRACT.read_bytes())
        contract["budget_worst_case"]["totals"]["verdict_24m576"] = "PASS"
        view = json.loads(render_view(json.dumps(contract).encode(), DECISION.read_text()))
        with self.assertRaisesRegex(AssertionError, "100 completed strikes exceed"):
            self.assert_ratification_scope(view)

    def test_ratified_decision_without_scope_fails_closed(self):
        with self.assertRaisesRegex(ValueError, "requires one Item 6 disposition"):
            render_view(CONTRACT.read_bytes(), REWORDED)

    def test_committed_view_matches_sources(self):
        self.assert_matches_sources(json.loads(VIEW.read_bytes()), DECISION.read_text())

    def test_committed_bytes_reproduce(self):
        self.assertEqual(
            VIEW.read_bytes(), render_view(CONTRACT.read_bytes(), DECISION.read_text())
        )

    def test_dropped_row_is_rejected(self):
        view = json.loads(VIEW.read_bytes())
        view["rows"].pop()
        with self.assertRaisesRegex(AssertionError, "contract row IDs or order differ"):
            self.assert_matches_sources(view, DECISION.read_text())

    def test_one_byte_change_in_row_is_rejected(self):
        view = json.loads(VIEW.read_bytes())
        row = view["rows"][0]
        row["consumer"] = "!" + row["consumer"][1:]
        with self.assertRaisesRegex(AssertionError, "contract row content differs"):
            self.assert_matches_sources(view, DECISION.read_text())

    def test_hand_set_ratified_is_rejected_for_proposed_decision(self):
        view = json.loads(VIEW.read_bytes())
        view["status"] = "ratified"
        with self.assertRaisesRegex(AssertionError, "DR-0008 status differs"):
            self.assert_matches_sources(view, PROPOSED)

    def test_proposed_with_accepted_by_default(self):
        self.assertEqual(derive_status(PROPOSED), "proposed")

    def test_leading_word_ratification_of_real_dr0008_is_under_reported(self):
        self.assertEqual(derive_status(LEADING_WORD_RATIFIED), "accepted-by-default")
        self.assertEqual(derive_status(REWORDED), "ratified")

    def test_accepted_and_ratified_decisions(self):
        for word in ("Accepted", "Ratified"):
            with self.subTest(word=word):
                self.assertEqual(
                    derive_status(f"- **Status:** {word} (owner ruling)\n"), "ratified"
                )

    def test_leading_by_default_qualifier_cannot_ratify(self):
        for text in (
            "- **Status:** Accepted by default per D0\n",
            "- **Status:** ACCEPTED BY DEFAULT per D0\n",
            "- **Status:** Accepted by-default per D0\n",
            "- **Status:** Accepted (owner ruling)\n  unless overridden by default per D0\n",
            "- **Status:** Ratified by default per D0\n",
            "- **Status:** Accepted\nby default per D0\n- **Date:** today\n",
            "- **Status:** Accepted\n\n  by default per D0\n- **Date:** today\n",
            "- **Status:** Ratified\n  - terms apply\n    by default per D0\n",
        ):
            with self.subTest(text=text):
                self.assertNotEqual(derive_status(text), "ratified")

    def test_by_default_outside_status_does_not_qualify_it(self):
        for following in (
            "- **Date:** today by default\n",
            " * A sibling applies by default.\n",
            "# Terms applied by default\n",
            "\nA separate paragraph applies by default.\n",
        ):
            with self.subTest(following=following):
                text = "- **Status:** Accepted\n" + following
                self.assertEqual(derive_status(text), "ratified")

    def test_absent_empty_or_ambiguous_status_cannot_ratify(self):
        for text in (
            "Accepted",
            "- **Status:**\n- **Date:** today",
            "- **Status:**\nAccepted practice is to wait for the owner's ruling; nothing is ratified.\n- **Date:** 2026-11-23\n",
            "- **Status:**\nRatified only after the owner signs off, which has not happened.\n- **Date:** 2026-11-23\n",
            "- **Status:**\nAccepted\n",
            "- **Status:**\n  Accepted practice is to wait.\n",
            PROPOSED + "- **Status:** Ratified",
        ):
            with self.subTest(text=text), self.assertRaises(ValueError):
                derive_status(text)
