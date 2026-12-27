"""Tests for tools/check_work_plan_region.py — the #249 generated-region lint.

The lint checks the static, state-independent shape of the
<!-- guide:plan-body:start --> ... end region of WORK_PLAN.md against a
literal table of render_plan_body()'s headings, blurbs, bullet format and
Backlog Balance row labels. These tests hold an INDEPENDENT hand-written
fixture (not generated from the lint's table), so drift on either side turns
a case red.

Cases:
  (a) a well-shaped region in the Loom v0.20.192 renderer's shape (with
      _None._ empty sections, the Issues with Open PRs section, every
      hold/draft/closes/open-PR suffix where the renderer emits it, titles
      containing * and |, the full eleven-row table) -> exit 0, also with
      the _Generated: stamp line update_work_plan() splices in;
  (b) the three PR #248 deviations, each failing for its own reason:
      a hand-added *(held)* bullet suffix, a reworded Backlog Balance row
      label, a rewritten ## Ready blurb (distinct messages);
  (c) a missing start / end marker reported as a failure, never a silent
      pass;
  (d) headings out of renderer order -> exit 1;
  (e) the real committed WORK_PLAN.md -> exit 0 (acceptance case);
  (f) annotation placement (#251): a second trailing annotation before a
      valid suffix fails in any order (reordered *(held)* *(curated)*,
      doubled-valid *(architect)* *(hermit)*); a mid-title *(word)* followed
      by one valid suffix stays allowed;
  (g) per-section suffix scoping (#253): *(curated)* in Important or in
      Epics, *(architect)* in Proposed and *(curated)* in the combined
      Proposed (Architect / Hermit) section fail; the fixture's
      renderer-placed suffixes stay allowed;
  (h) issue #395: the reason-bearing hold, the draft marker, the closes
      list and the open-PR annotation are accepted only where the renderer
      emits them and only in render order; a section that always carries a
      suffix fails without it; the old eleven-section shape fails; the
      blurb's 200-PR note passes while the never-written
      inventory-unreadable note fails.

Shape only: none of this establishes agreement with live forge label state.
"""

import os
import subprocess
import sys
import tempfile
import unittest

CHECKER = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "tools", "check_work_plan_region.py")

START_MARKER = "<!-- guide:plan-body:start -->"
END_MARKER = "<!-- guide:plan-body:end -->"

# Independent fixture mirroring render_plan_body()'s emitted shape
# (.loom/roles/guide-documents.md, Loom v0.20.192). Includes the listed edge
# cases: empty sections (_None._), every suffix the renderer emits, a reason
# with parentheses, and a title containing both * and |.
REGION = """## Operator Attention: Merge-Risk-Hold Pileup

Judge-approved PRs under a hold (`loom:blocked` or `loom:operator`) — a human merge decision, or the prerequisite shown, is missing.

- **#336**: Ratify the core contract (#264) *(held: champion ratification hold)*
- **#402**: Fix `a*b` routing | table edge case *(held)* *(draft: not queued)*
- **#403**: Plain held approval *(held)*
- **#404**: Nested reason *(held: waiting on ruling (2am#1004))*

## Very Important

`loom:very-important` (one counts per workspace); every stage takes these first.

- **#281**: Re-stamp the reference pin *(held)*

## Important

`loom:important`; taken before unlabelled work.

- **#2**: Epic: E2 — Verified core and physical feasibility *(held)*
- **#342**: Use one three-bit feedback mask

## Ready

Human-approved issues (`loom:issue`) ready for implementation — excluding held (`loom:blocked`/`loom:operator`/`loom:frozen`), `loom:building`, and issues with an open linked PR (native admission `OPEN_PR`; listed under Issues with Open PRs).

- **#7**: Fix `a*b` routing | table edge case

## Issues with Open PRs (Not Dispatchable)

`loom:issue` issues an open linked PR already holds — native admission would refuse them (`OPEN_PR`); listed with the PR and its stage, not counted above.

- **#348**: Remove the render-kit shortcut — open PR #396 (in review)
- **#350**: Enforce next-frame event commits — open PRs #405 (draft), #404 (approved)

## In Progress

Issues currently being built (`loom:building`).

- **#395**: WORK_PLAN shape check rejects the current Guide renderer output

## PRs Awaiting Review

PRs waiting on Judge (`loom:review-requested`).

- **#396**: fix(u02): verify cached render-kit output *(held)*

## Approved (Awaiting Merge)

PRs that passed review (`loom:pr`); unmarked PRs are queued for Champion auto-merge, PRs marked `*(held …)*` are not (the hold decides), and PRs marked `*(draft: not queued)*` are drafts the Champion queue skips.

- **#336**: Ratify the core contract (#264) — closes #264 *(held: champion ratification hold)*
- **#337**: Unmarked approval — closes #12, #34
- **#338**: Held approval *(held)*
- **#339**: Draft approval *(draft: not queued)*
- **#340**: Held draft — closes #5 *(held: blocked by 2AMLogic/loom#1234)* *(draft: not queued)*

## Proposed

Issues carrying `loom:curated`.

- **#2**: Epic: E2 — Verified core and physical feasibility *(curated)*
- **#31**: H09: FPGA digital capture *(curated)* *(held)*

## Proposed (Architect / Hermit)

- **#161**: Consolidate parse_events *(architect)* *(held)*
- **#208**: Consolidate Freqlut implementations *(hermit)*

## Epics

- **#2**: Epic: E2 — Verified core and physical feasibility *(held)*
- **#3**: Epic: E3 — Curated instrument

## Backlog Balance

| Bucket | Count |
|------|-------|
| Operator merge-risk holds | 4 |
| Very important | 1 |
| Important | 2 |
| Ready (`loom:issue`, net of holds/building/open-linked-PRs) | 1 |
| In Progress (`loom:building`) | 1 |
| Held, no other bucket | 4 |
| PRs awaiting review | 1 |
| Approved PRs awaiting merge | 5 |
| Curated | 2 |
| Architect / Hermit proposals | 2 |
| Active epics | 2 |"""

WORK_PLAN = f"""# Work Plan

This roadmap is generated from the current GitHub label state by the Loom Guide role.

{START_MARKER}
{REGION}
{END_MARKER}
"""

STAMP = ("_Generated: 2026-12-27T19:00:00Z (snapshot; compare against live "
         "labels)_")
OPEN_PR_BLURB = (
    "`loom:issue` issues an open linked PR already holds — native admission "
    "would refuse them (`OPEN_PR`); listed with the PR and its stage, not "
    "counted above.")
OPEN_PR_LIMIT_NOTE = (
    "_Open-PR inventory hit its 200-PR read limit — open-PR linkage below "
    "may be incomplete._")
OPEN_PR_UNREADABLE_NOTE = (
    "_Open-PR inventory unreadable — Ready is NOT net of open-PR admission "
    "this tick (native admission still applies at claim time)._ "
    "<!-- loom:inventory-unreadable -->")
OPEN_PR_SECTION = f"""## Issues with Open PRs (Not Dispatchable)

{OPEN_PR_BLURB}

- **#348**: Remove the render-kit shortcut — open PR #396 (in review)
- **#350**: Enforce next-frame event commits — open PRs #405 (draft), #404 (approved)

"""

# PR #248 deviation 1 (a hand-added *(held)* suffix) now anchors in Ready:
# the v0.20.192 renderer appends *(held)* to Epics bullets, so the control
# moved to a section that still renders the bare title (#395).
READY_ANCHOR = (
    "- **#7**: Fix `a*b` routing | table edge case\n\n"
    "## Issues with Open PRs (Not Dispatchable)")
HELD_SUFFIX_MUTATED = (
    "- **#7**: Fix `a*b` routing | table edge case *(held)*\n\n"
    "## Issues with Open PRs (Not Dispatchable)")
READY_ROW_MUTATION = (
    "| Ready (`loom:issue`, net of holds/building/open-linked-PRs) | 1 |")
READY_ROW_MUTATED = "| Ready for pickup | 1 |"
HELD_ROW_MUTATION = "| Held, no other bucket | 4 |"
HELD_ROW_MUTATED = "| Held | 4 |"
READY_BLURB_MUTATION = (
    "Human-approved issues (`loom:issue`) ready for implementation — "
    "excluding held")
READY_BLURB_MUTATED = "Issues that are good to go for building."
# Issue #251: a second trailing annotation before the renderer suffix is
# unrendered in any order; a mid-title *(word)* before one valid suffix is
# deliberately still allowed (documented boundary, failure control). The
# mid-title pin lives in Proposed — #253 made the *(curated)* suffix
# Proposed-only, so the original Epics anchor would contradict the
# per-section rule there.
PROPOSED_ANCHOR = (
    "- **#2**: Epic: E2 — Verified core and physical feasibility "
    "*(curated)*")
REORDERED_SUFFIX_MUTATED = (
    "- **#2**: Epic: E2 — Verified core and physical feasibility *(held)* "
    "*(curated)*")
ARCH_HERMIT_ANCHOR = (
    "- **#208**: Consolidate Freqlut implementations *(hermit)*")
DOUBLED_VALID_SUFFIX_MUTATED = (
    "- **#208**: Consolidate Freqlut implementations *(architect)* "
    "*(hermit)*")
MID_TITLE_IN_PROPOSED_MUTATED = (
    "- **#2**: Epic: E2 — *(held)* Verified core and physical feasibility "
    "*(curated)*")
# Issue #253: renderer suffixes are section-scoped — *(curated)* only in
# Proposed, *(architect)* / *(hermit)* only in the combined Proposed
# (Architect / Hermit) section; the same suffix elsewhere is unrendered.
# Anchors target the specific section's bullet.
IMPORTANT_ANCHOR = "- **#342**: Use one three-bit feedback mask\n\n## Ready"
IMPORTANT_CURATED_MUTATED = (
    "- **#342**: Use one three-bit feedback mask *(curated)*\n\n## Ready")
EPICS_ANCHOR = (
    "- **#3**: Epic: E3 — Curated instrument\n\n## Backlog Balance")
EPICS_CURATED_MUTATED = (
    "- **#3**: Epic: E3 — Curated instrument *(curated)*\n\n"
    "## Backlog Balance")
PROPOSED_ARCHITECT_MUTATED = (
    "- **#2**: Epic: E2 — Verified core and physical feasibility "
    "*(architect)*")
ARCH_HERMIT_CURATED_MUTATED = (
    "- **#161**: Consolidate parse_events *(curated)* *(held)*")
# Issue #395: section-scoped suffixes the v0.20.192 renderer added.
IN_PROGRESS_ANCHOR = (
    "- **#395**: WORK_PLAN shape check rejects the current Guide renderer "
    "output")
HELD_ON_IN_PROGRESS_MUTATED = IN_PROGRESS_ANCHOR + " *(held)*"
REASON_HOLD_ON_READY_MUTATED = (
    "- **#7**: Fix `a*b` routing | table edge case "
    "*(held: waiting on ruling)*\n\n## Issues with Open PRs (Not Dispatchable)")
DRAFT_ON_VERY_IMPORTANT_MUTATED = (
    "- **#281**: Re-stamp the reference pin *(held)* *(draft: not queued)*")
CLOSES_ON_OPERATOR_ATTENTION_MUTATED = (
    "- **#403**: Plain held approval *(held)* — closes #9")
CLOSES_ON_REVIEW_MUTATED = (
    "- **#396**: fix(u02): verify cached render-kit output *(held)* "
    "— closes #9")
HOLD_REASON_ON_REVIEW_MUTATED = (
    "- **#396**: fix(u02): verify cached render-kit output "
    "*(held: waiting on ruling)*")
HELD_AFTER_CLOSES_MUTATED = (
    "- **#338**: Held approval *(held)* — closes #9")
OPERATOR_ATTENTION_HELD = "- **#403**: Plain held approval *(held)*"
OPERATOR_ATTENTION_BARE_MUTATED = "- **#403**: Plain held approval"
DRAFT_WITHOUT_HOLD_MUTATED = (
    "- **#403**: Draft without a hold *(draft: not queued)*")
PROPOSED_HELD_CURATED = "- **#31**: H09: FPGA digital capture *(curated)* *(held)*"
PROPOSED_BARE_MUTATED = "- **#31**: H09: FPGA digital capture *(held)*"
OPEN_PR_REVIEW = (
    "- **#348**: Remove the render-kit shortcut — open PR #396 (in review)")
OPEN_PR_BARE_MUTATED = "- **#348**: Remove the render-kit shortcut"
OPEN_PR_BAD_STAGE_MUTATED = (
    "- **#348**: Remove the render-kit shortcut — open PR #396 (merged)")
REVIEW_HELD = "- **#396**: fix(u02): verify cached render-kit output *(held)*"
REVIEW_CURATED_MUTATED = REVIEW_HELD + " *(curated)*"


class CheckWorkPlanRegionTestCase(unittest.TestCase):
    def run_checker(self, text):
        with tempfile.NamedTemporaryFile(
                "w", suffix=".md", delete=False, encoding="utf-8") as f:
            f.write(text)
            path = f.name
        self.addCleanup(os.unlink, path)
        return subprocess.run(
            [sys.executable, CHECKER, path], capture_output=True, text=True)

    def assert_ok(self, proc):
        self.assertEqual(
            proc.returncode, 0,
            f"expected exit 0, got {proc.returncode}: "
            f"{proc.stdout}{proc.stderr}")
        return proc.stdout + proc.stderr

    def assert_fail(self, proc, needle):
        self.assertEqual(
            proc.returncode, 1,
            f"expected exit 1, got {proc.returncode}: "
            f"{proc.stdout}{proc.stderr}")
        output = proc.stdout + proc.stderr
        self.assertIn(needle, output)
        return output

    def mutated(self, old, new):
        text = WORK_PLAN.replace(old, new)
        self.assertNotEqual(text, WORK_PLAN, f"mutation did not apply: {old!r}")
        return text

    def test_pass_fixture(self):
        self.assert_ok(self.run_checker(WORK_PLAN))

    def test_generated_stamp_line_passes(self):
        """update_work_plan() splices a _Generated: stamp as the region's
        first line (issue #395: the committed plan carries it)."""
        self.assert_ok(self.run_checker(
            self.mutated(f"{START_MARKER}\n## Operator Attention",
                         f"{START_MARKER}\n{STAMP}\n## Operator Attention")))

    def test_real_work_plan_passes(self):
        """The committed WORK_PLAN.md in this checkout must be shape-ok."""
        proc = subprocess.run(
            [sys.executable, CHECKER], capture_output=True, text=True)
        self.assert_ok(proc)

    def test_held_suffix_fails(self):
        """PR #248 deviation 1: hand-added *(held)* bullet annotation, on a
        section that renders the bare title."""
        out = self.assert_fail(
            self.run_checker(self.mutated(READY_ANCHOR, HELD_SUFFIX_MUTATED)),
            "unrendered annotation")
        self.assertIn("*(held)*", out)
        self.assertIn("'Ready'", out)
        self.assertIn("no bullet suffix", out)

    def test_held_suffix_in_in_progress_fails(self):
        """In Progress renders the bare title too."""
        out = self.assert_fail(
            self.run_checker(self.mutated(IN_PROGRESS_ANCHOR,
                                          HELD_ON_IN_PROGRESS_MUTATED)),
            "unrendered annotation")
        self.assertIn("*(held)*", out)
        self.assertIn("'In Progress'", out)
        self.assertIn("no bullet suffix", out)

    def test_reworded_backlog_row_fails(self):
        """PR #248 deviation 2: reworded Backlog Balance row label."""
        self.assert_fail(
            self.run_checker(self.mutated(READY_ROW_MUTATION,
                                          READY_ROW_MUTATED)),
            "bucket label")

    def test_reworded_held_row_fails(self):
        """The new `Held, no other bucket` row label is pinned as well."""
        self.assert_fail(
            self.run_checker(self.mutated(HELD_ROW_MUTATION,
                                          HELD_ROW_MUTATED)),
            "bucket label")

    def test_reordered_held_before_curated_fails(self):
        """Issue #251: hand annotation placed before the renderer suffix."""
        out = self.assert_fail(
            self.run_checker(self.mutated(PROPOSED_ANCHOR,
                                          REORDERED_SUFFIX_MUTATED)),
            "unrendered annotation")
        self.assertIn("*(held)*", out)

    def test_doubled_valid_suffixes_fail(self):
        """Issue #251: two section-tag suffixes — only one is ever rendered."""
        out = self.assert_fail(
            self.run_checker(self.mutated(ARCH_HERMIT_ANCHOR,
                                          DOUBLED_VALID_SUFFIX_MUTATED)),
            "unrendered annotation")
        self.assertIn("*(architect)*", out)
        self.assertIn("'Proposed (Architect / Hermit)'", out)

    def test_mid_title_annotation_with_valid_suffix_passes(self):
        """Issue #251 failure control: mid-title *(word)* is not inspected."""
        self.assert_ok(
            self.run_checker(self.mutated(PROPOSED_ANCHOR,
                                          MID_TITLE_IN_PROPOSED_MUTATED)))

    def test_mid_title_hold_before_emphasis_passes(self):
        for hold in ("*(held)*", "*(held: waiting on ruling)*"):
            with self.subTest(hold=hold):
                self.assert_ok(self.run_checker(self.mutated(
                    PROPOSED_ANCHOR,
                    f"- **#71**: Document {hold} handling in "
                    "*render_plan_body()* *(curated)*")))

    def test_curated_suffix_in_important_fails(self):
        """Issue #253: *(curated)* renders only in Proposed."""
        out = self.assert_fail(
            self.run_checker(self.mutated(IMPORTANT_ANCHOR,
                                          IMPORTANT_CURATED_MUTATED)),
            "unrendered annotation")
        self.assertIn("*(curated)*", out)
        self.assertIn("'Important'", out)
        self.assertIn("only an optional *(held)*", out)

    def test_curated_suffix_in_epics_fails(self):
        """Issue #253: Epics bullets render with *(held)* only."""
        out = self.assert_fail(
            self.run_checker(self.mutated(EPICS_ANCHOR,
                                          EPICS_CURATED_MUTATED)),
            "unrendered annotation")
        self.assertIn("*(curated)*", out)
        self.assertIn("'Epics'", out)
        self.assertIn("only an optional *(held)*", out)

    def test_architect_suffix_in_proposed_fails(self):
        """Issue #253: *(architect)* renders only in the combined section."""
        out = self.assert_fail(
            self.run_checker(self.mutated(PROPOSED_ANCHOR,
                                          PROPOSED_ARCHITECT_MUTATED)),
            "unrendered annotation")
        self.assertIn("*(architect)*", out)
        self.assertIn("'Proposed'", out)
        self.assertIn("only *(curated)*", out)

    def test_curated_suffix_in_architect_hermit_fails(self):
        """Issue #253: the combined section takes only architect/hermit."""
        out = self.assert_fail(
            self.run_checker(self.mutated(ARCH_HERMIT_ANCHOR,
                                          ARCH_HERMIT_CURATED_MUTATED)),
            "unrendered annotation")
        self.assertIn("*(curated)*", out)
        self.assertIn("'Proposed (Architect / Hermit)'", out)
        self.assertIn("only *(architect)* or *(hermit)*", out)

    def test_renderer_suffixes_in_their_sections_pass(self):
        """Issue #253 positive pins: the fixture places each suffix exactly
        where render_plan_body() emits it — *(curated)* in Proposed and
        *(architect)* / *(hermit)* in Proposed (Architect / Hermit) — so the
        lint cannot be "reject everywhere"."""
        self.assert_ok(self.run_checker(WORK_PLAN))

    def test_rewritten_ready_blurb_fails(self):
        """PR #248 deviation 3: hand-rewritten ## Ready section blurb."""
        self.assert_fail(
            self.run_checker(self.mutated(READY_BLURB_MUTATION,
                                          READY_BLURB_MUTATED)),
            "blurb mismatch")

    def test_three_controls_fail_with_distinct_messages(self):
        held = self.hold_message(self.mutated(READY_ANCHOR,
                                              HELD_SUFFIX_MUTATED))
        row = self.hold_message(self.mutated(READY_ROW_MUTATION,
                                             READY_ROW_MUTATED))
        blurb = self.hold_message(self.mutated(READY_BLURB_MUTATION,
                                               READY_BLURB_MUTATED))
        self.assertNotEqual(held, row)
        self.assertNotEqual(row, blurb)
        self.assertNotEqual(held, blurb)

    def hold_message(self, text):
        proc = self.run_checker(text)
        self.assertEqual(
            proc.returncode, 1,
            f"control did not fail: {proc.stdout}{proc.stderr}")
        return proc.stdout + proc.stderr

    def test_reason_bearing_hold_on_ready_fails(self):
        """Issue #395: the same ` *(held: <reason>)*` the renderer emits in
        Approved is unrendered on a Ready bullet."""
        out = self.assert_fail(
            self.run_checker(self.mutated(READY_ANCHOR,
                                          REASON_HOLD_ON_READY_MUTATED)),
            "unrendered annotation")
        self.assertIn("*(held: waiting on ruling)*", out)
        self.assertIn("'Ready'", out)

    def test_hold_reason_on_review_fails(self):
        """The ` *(held)*` sections never carry a reason."""
        out = self.assert_fail(
            self.run_checker(self.mutated(REVIEW_HELD,
                                          HOLD_REASON_ON_REVIEW_MUTATED)),
            "unrendered annotation")
        self.assertIn("'PRs Awaiting Review'", out)

    def test_draft_suffix_outside_approved_fails(self):
        """` *(draft: not queued)*` renders in Approved and Operator
        Attention only."""
        out = self.assert_fail(
            self.run_checker(self.mutated(
                "- **#281**: Re-stamp the reference pin *(held)*",
                DRAFT_ON_VERY_IMPORTANT_MUTATED)),
            "unrendered annotation")
        self.assertIn("*(draft: not queued)*", out)
        self.assertIn("'Very Important'", out)

    def test_closes_annotation_outside_approved_fails(self):
        """` — closes #N` renders in Approved only."""
        for anchor, mutated, section in (
                (OPERATOR_ATTENTION_HELD,
                 CLOSES_ON_OPERATOR_ATTENTION_MUTATED, "'Operator Attention"),
                (REVIEW_HELD, CLOSES_ON_REVIEW_MUTATED,
                 "'PRs Awaiting Review'")):
            with self.subTest(section=section):
                out = self.assert_fail(
                    self.run_checker(self.mutated(anchor, mutated)),
                    "unrendered annotation")
                self.assertIn("— closes #9", out)
                self.assertIn(section, out)

    def test_suffixes_out_of_render_order_fail(self):
        """Approved appends closes, then the hold, then the draft marker."""
        out = self.assert_fail(
            self.run_checker(self.mutated(
                "- **#338**: Held approval *(held)*",
                HELD_AFTER_CLOSES_MUTATED)),
            "unrendered annotation")
        self.assertIn("*(held)*", out)
        self.assertIn("'Approved (Awaiting Merge)'", out)

    def test_second_curated_after_review_hold_fails(self):
        """Two suffixes where the renderer appends one."""
        out = self.assert_fail(
            self.run_checker(self.mutated(REVIEW_HELD,
                                          REVIEW_CURATED_MUTATED)),
            "unrendered annotation")
        self.assertIn("*(curated)*", out)

    def test_missing_required_suffix_fails(self):
        """Sections whose every bullet carries a suffix fail without it."""
        for anchor, mutated, section, label in (
                (PROPOSED_HELD_CURATED, PROPOSED_BARE_MUTATED,
                 "'Proposed'", "*(curated)*"),
                (OPERATOR_ATTENTION_HELD, OPERATOR_ATTENTION_BARE_MUTATED,
                 "'Operator Attention: Merge-Risk-Hold Pileup'",
                 "*(held)* or *(held: <reason>)*"),
                (OPEN_PR_REVIEW, OPEN_PR_BARE_MUTATED,
                 "'Issues with Open PRs (Not Dispatchable)'",
                 "— open PR #N (stage)")):
            with self.subTest(section=section):
                out = self.assert_fail(
                    self.run_checker(self.mutated(anchor, mutated)),
                    "missing renderer suffix")
                self.assertIn(section, out)
                self.assertIn(label, out)

    def test_draft_marker_without_hold_in_operator_attention_fails(self):
        """Operator Attention lists held PRs only, so its hold marker is
        never skipped for the draft marker."""
        out = self.assert_fail(
            self.run_checker(self.mutated(OPERATOR_ATTENTION_HELD,
                                          DRAFT_WITHOUT_HOLD_MUTATED)),
            "missing renderer suffix")
        self.assertIn("*(held)* or *(held: <reason>)*", out)

    def test_open_pr_annotation_must_carry_a_renderer_stage(self):
        out = self.assert_fail(
            self.run_checker(self.mutated(OPEN_PR_REVIEW,
                                          OPEN_PR_BAD_STAGE_MUTATED)),
            "unrendered annotation")
        self.assertIn("— open PR #396 (merged)", out)

    def test_annotation_like_prose_in_a_title_passes(self):
        """The renderer copies titles verbatim; only a trailing form is an
        annotation."""
        for title in (
                "Update the release notes — open PR #402 still needs a "
                "changelog",
                "Explain why — closes #12 is missing from the body"):
            with self.subTest(title=title):
                self.assert_ok(self.run_checker(self.mutated(
                    "- **#7**: Fix `a*b` routing | table edge case",
                    f"- **#7**: {title}")))

    def test_open_pr_noun_must_agree_with_the_pr_count(self):
        for anchor, mutated in (
                ("open PR #396 (in review)", "open PRs #396 (in review)"),
                ("open PRs #405 (draft)", "open PR #405 (draft)")):
            with self.subTest(mutated=mutated):
                self.assert_fail(
                    self.run_checker(self.mutated(anchor, mutated)),
                    "unrendered annotation")

    def test_untrimmed_hold_reason_fails(self):
        """The renderer trims the reason and emits bare *(held)* when there
        is none."""
        for reason in ("   ", " padded", "padded "):
            with self.subTest(reason=reason):
                self.assert_fail(
                    self.run_checker(self.mutated(
                        "*(held: waiting on ruling (2am#1004))*",
                        f"*(held: {reason})*")),
                    "unrendered annotation")

    def test_renderer_hold_reasons_pass(self):
        for reason in ("x", "waiting for owner(notes.md)",
                       "blocked by example-org/tool_repo#1234", "x" * 159 + "…"):
            with self.subTest(reason=reason):
                self.assert_ok(self.run_checker(self.mutated(
                    "*(held: champion ratification hold)*", f"*(held: {reason})*")))

    def test_hold_reasons_the_renderer_cleans_or_truncates_fail(self):
        for reason in ("waiting for [owner](notes.md)", "waiting for *owner*",
                       "waiting for <owner>", "waiting for `owner`",
                       "waiting for owner|team", r"waiting for owner\team",
                       "waiting  for owner", "x" * 161):
            with self.subTest(reason=reason):
                suffix = f"*(held: {reason})*"
                out = self.assert_fail(self.run_checker(self.mutated(
                    "*(held: champion ratification hold)*", suffix)),
                    "unrendered annotation")
                self.assertIn("'Operator Attention: Merge-Risk-Hold Pileup'", out)
                self.assertIn("'Approved (Awaiting Merge)'", out)
                self.assertIn(suffix, out)

    def test_open_pr_blurb_with_200_pr_note_passes(self):
        """The renderer appends the 200-PR read-limit note when its
        inventory hits the limit; that plan is still written."""
        self.assert_ok(self.run_checker(self.mutated(
            OPEN_PR_BLURB, OPEN_PR_BLURB + " " + OPEN_PR_LIMIT_NOTE)))

    def test_open_pr_blurb_unreadable_note_fails(self):
        """update_work_plan() refuses to write over an unreadable
        inventory, so that note never belongs in a committed plan."""
        self.assert_fail(
            self.run_checker(self.mutated(
                OPEN_PR_BLURB, OPEN_PR_BLURB + " " + OPEN_PR_UNREADABLE_NOTE)),
            "blurb mismatch")

    def test_reworded_open_pr_blurb_fails(self):
        self.assert_fail(
            self.run_checker(self.mutated(
                "listed with the PR and its stage, not counted above.",
                "listed with the PR and its stage.")),
            "blurb mismatch")

    def test_old_eleven_section_shape_fails(self):
        """Issue #395 reproduction: a region without the Issues with Open
        PRs section (the pre-#14785 shape) is not the renderer's."""
        out = self.assert_fail(
            self.run_checker(self.mutated(OPEN_PR_SECTION, "")),
            "found 11 '## ' headings in the generated region, "
            "render_plan_body() emits 12")
        self.assertIn("Issues with Open PRs (Not Dispatchable)", out)

    def test_missing_start_marker_fails(self):
        bad = WORK_PLAN.replace(f"{START_MARKER}\n", "")
        self.assertNotEqual(bad, WORK_PLAN)
        self.assert_fail(self.run_checker(bad),
                         "missing '<!-- guide:plan-body:start -->' marker")

    def test_missing_end_marker_fails(self):
        bad = WORK_PLAN.replace(f"{END_MARKER}\n", "")
        self.assertNotEqual(bad, WORK_PLAN)
        self.assert_fail(self.run_checker(bad),
                         "missing '<!-- guide:plan-body:end -->' marker")

    def test_both_markers_missing_fail(self):
        bad = WORK_PLAN.replace(f"{START_MARKER}\n", "").replace(
            f"{END_MARKER}\n", "")
        self.assertNotEqual(bad, WORK_PLAN)
        out = self.assert_fail(self.run_checker(bad), "missing")
        self.assertIn("guide:plan-body:start", out)
        self.assertIn("guide:plan-body:end", out)

    def test_headings_out_of_renderer_order_fails(self):
        bad = self.mutated(
            "## Very Important\n\n`loom:very-important`",
            "## Important (misplaced)\n\n`loom:very-important`")
        self.assert_fail(self.run_checker(bad),
                         "does not match the renderer heading")

    def test_missing_file_could_not_run(self):
        proc = subprocess.run(
            [sys.executable, CHECKER,
             os.path.join(tempfile.mkdtemp(), "absent.md")],
            capture_output=True, text=True)
        self.assertEqual(proc.returncode, 2)


if __name__ == "__main__":
    unittest.main()
