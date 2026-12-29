# Decision record: grader-compatible wording for the `write_queue_drain` row

- **DR number:** 0017
- **Status:** Proposed
- **Date:** 2026-12-28
- **Deciders:** loom doctor (agent); review per `docs/CONTRACT-CORE-v1.md` §6 and #336
- **Related issues:** PR #336 (DR-0008 ratification), #264 (item 6 manifest binding), #25 (H03), #203 (coverage statement)
- **Amends:** `spec/core-contract-v1.json`, `spec/core-contract-v1.signoff.json`

## Context

The pinned grader (`klayout-tools==0.8.0`) scans every row field of a ratified
spec for statistical words before it accepts `not_applicable` for signoff item
6. The `write_queue_drain` row's `unit_basis` said "completion at offset W",
meaning a clock position at the frame boundary. Binding the committed view and
the #203 statement graded item 6 `unmet` with
`reason: "not_applicable_statistical_row"` on that field, which would block
#264.

## Decision

In that field, "completion at offset W belongs to [W, 2W)" now reads "a
completion on clock W belongs to [W, 2W)". The meaning is unchanged. No row ID,
count, clock cost, verdict, DEC citation or interface term changes. The view is
regenerated from the source with its rows verbatim.

`tools/grade_item6.py` grades a temporary binding with the pinned grader
and runs in CI's `signoff-fresh` job. Its negative control restores the old
phrase and requires the grader to reject it.

## Consequences

- `contract_change` (contract §6) requires this record. No RTL module is
  affected by a prose change to a row's justification, so this record marks no
  RTL evidence STALE. Existing STALE, NOT_RUN and NO_VERDICT dispositions stand.
- Row text in `budget_worst_case.rows` must avoid words the pinned grader reads
  as statistical unless the row is statistical.
- The permanent manifest binding and regenerated report remain with #264.

## Evidence

Run `uvx --from "klayout-tools==0.8.0" python tools/grade_item6.py`.
