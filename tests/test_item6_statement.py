"""Check the item 6 statement's row coverage and H03 event and drain budgets.

Live controls (each asserted to fail the check it targets): a dropped row,
an unknown row, a duplicate id, an empty class/reason, and prefixed quantities.
"""

import copy
import json
import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
SPEC = ROOT / "spec" / "core-contract-v1.json"
STATEMENT = ROOT / "signoff" / "item6-not-applicable-statement.json"


def spec_ids(spec):
    return [r["id"] for r in spec["budget_worst_case"]["rows"]]


def coverage_problems(spec_row_ids, statement):
    """Return a list of problems; empty means the statement covers the spec exactly."""
    problems = []
    rows = statement.get("rows")
    if not isinstance(rows, list) or not rows:
        return ["statement has no rows list"]
    ids = []
    for row in rows:
        for key in ("id", "class", "reason"):
            v = row.get(key)
            if not isinstance(v, str) or not v.strip():
                problems.append(f"row {row.get('id')!r}: empty or missing {key}")
        ids.append(row.get("id"))
    dupes = sorted({i for i in ids if ids.count(i) > 1}, key=str)
    if dupes:
        problems.append(f"duplicate ids: {dupes}")
    uncovered = sorted(set(spec_row_ids) - set(ids))
    unknown = sorted(set(ids) - set(spec_row_ids), key=str)
    if uncovered:
        problems.append(f"uncovered_row_ids: {uncovered}")
    if unknown:
        problems.append(f"unknown_row_ids: {unknown}")
    return problems


class Item6StatementTest(unittest.TestCase):
    def setUp(self):
        self.spec = json.loads(SPEC.read_text())
        self.ids = spec_ids(self.spec)
        self.statement = json.loads(STATEMENT.read_text())

    def test_spec_row_set_is_the_required_set(self):
        self.assertEqual(self.ids, self.spec["budget_worst_case"]["required_row_ids"])
        self.assertTrue(self.ids)

    def test_committed_statement_covers_spec_exactly(self):
        self.assertEqual(coverage_problems(self.ids, self.statement), [])

    def assert_quantity(self, reason, unit, expected):
        # Match a whole integer so "queued note-offs" is ignored and 1167 stays 1167.
        matches = re.findall(rf"(?:^|\s)(\d+) {re.escape(unit)}\b", reason)
        self.assertEqual([int(value) for value in matches], [expected], unit)

    def event_quantities(self):
        budget = self.spec["budget_worst_case"]
        costs = {row["id"]: row["unit_clks"] for row in budget["rows"]}
        reasons = {row["id"]: row["reason"] for row in self.statement["rows"]}
        host_frame = budget["supplied_host_pricing"]["single_frame_cost_maximizing"]
        for row_id, unit in (("note_off_application", "note-off"),
                             ("controller_events", "controller event")):
            yield reasons[row_id], f"clocks per {unit}", costs[row_id]
        yield reasons["note_off_application"], "note-offs", host_frame["note_off_24m576"]

    def test_event_budgets_match_h03_contract(self):
        for reason, unit, expected in self.event_quantities():
            with self.subTest(unit=unit):
                self.assert_quantity(reason, unit, expected)

    def test_control_prefixed_event_quantities_fail(self):
        for reason, unit, expected in self.event_quantities():
            claim = f"{expected} {unit}"
            with self.subTest(claim=claim):
                mutated = reason.replace(claim, "1" + claim)
                with self.assertRaisesRegex(AssertionError, unit):
                    self.assert_quantity(mutated, unit, expected)

    def test_spi_drain_matches_h03_contract(self):
        budget = self.spec["budget_worst_case"]
        drain = next(row for row in budget["rows"] if row["id"] == "write_queue_drain")
        reason = next(row["reason"] for row in self.statement["rows"]
                      if row["id"] == "write_queue_drain")
        self.assertIn("one write per clock", reason)
        self.assertIn("patch shadow", reason)
        self.assertIn("event queue", reason)
        self.assertIn("[0, W)", reason)
        period = self.spec["event_interface"]["min_transaction_period_clks"]
        self.assertIn(f"1 + floor((W - 1) / {period})", reason)
        self.assert_quantity(reason, "drains at 12.288 MHz", drain["count_12m288"])
        self.assert_quantity(reason, "drains at 24.576 MHz", drain["count_24m576"])

    def test_control_dropped_row_fails(self):
        s = copy.deepcopy(self.statement)
        dropped = s["rows"].pop(0)["id"]
        problems = coverage_problems(self.ids, s)
        self.assertTrue(any("uncovered_row_ids" in p and dropped in p for p in problems))

    def test_control_unknown_row_fails(self):
        s = copy.deepcopy(self.statement)
        s["rows"].append({"id": "not_a_spec_row", "class": "structural", "reason": "x"})
        problems = coverage_problems(self.ids, s)
        self.assertTrue(any("unknown_row_ids" in p and "not_a_spec_row" in p for p in problems))

    def test_control_duplicate_id_fails(self):
        s = copy.deepcopy(self.statement)
        s["rows"].append(copy.deepcopy(s["rows"][0]))
        self.assertTrue(any("duplicate" in p for p in coverage_problems(self.ids, s)))

    def test_control_empty_fields_fail(self):
        for key in ("class", "reason"):
            s = copy.deepcopy(self.statement)
            s["rows"][0][key] = "  "
            self.assertTrue(
                any(f"empty or missing {key}" in p for p in coverage_problems(self.ids, s)),
                key,
            )


if __name__ == "__main__":
    unittest.main()
