# Work Plan

This roadmap is generated from the current GitHub label state by the Loom Guide role.

<!-- guide:plan-body:start -->
_Generated: 2026-12-29T14:52:29Z (snapshot; compare against live labels)_
## Operator Attention: Merge-Risk-Hold Pileup

Judge-approved PRs under a hold (`loom:blocked` or `loom:operator`) — a human merge decision, or the prerequisite shown, is missing.

_None._

## Very Important

`loom:very-important` (one counts per workspace); every stage takes these first.

- **#281**: Re-stamp reference-pin on an R01-equipped host after the #273 registry edits land *(held)*

## Important

`loom:important`; taken before unlabelled work.

- **#2**: Epic: E2 — Verified core and physical feasibility
- **#3**: Epic: E3 — Curated instrument
- **#264**: Signoff item 6: declare the not_applicable outcome in the manifest once DR-0008 is ratified
- **#342**: Use one three-bit SysEx bank feedback mask to prevent key-sync corruption

## Ready

Human-approved issues (`loom:issue`) ready for implementation — excluding held (`loom:blocked`/`loom:operator`/`loom:frozen`), `loom:building`, and issues with an open linked PR (native admission `OPEN_PR`; listed under Issues with Open PRs).

_None._

## Issues with Open PRs (Not Dispatchable)

`loom:issue` issues an open linked PR already holds — native admission would refuse them (`OPEN_PR`); listed with the PR and its stage, not counted above.

_None._

## In Progress

Issues currently being built (`loom:building`).

- **#264**: Signoff item 6: declare the not_applicable outcome in the manifest once DR-0008 is ratified
- **#342**: Use one three-bit SysEx bank feedback mask to prevent key-sync corruption

## PRs Awaiting Review

PRs waiting on Judge (`loom:review-requested`).

- **#410**: signoff: bind item 6 as not_applicable (#264)
- **#411**: Correct the H03 event budgets in the item 6 coverage statement

## Approved (Awaiting Merge)

PRs that passed review (`loom:pr`); unmarked PRs are queued for Champion auto-merge, PRs marked `*(held …)*` are not (the hold decides), and PRs marked `*(draft: not queued)*` are drafts the Champion queue skips.

_None._

## Proposed

Issues carrying `loom:curated`.

- **#2**: Epic: E2 — Verified core and physical feasibility *(curated)*
- **#3**: Epic: E3 — Curated instrument *(curated)*
- **#31**: H09: FPGA digital capture *(curated)* *(held)*
- **#33**: H11: Physical integration evidence *(curated)* *(held)*
- **#35**: U02: Reviewed 32-patch listening bank *(curated)* *(held)*
- **#36**: U03: Curated 128-patch bank manifest *(curated)* *(held)*
- **#101**: H08: re-synthesize the chassis on the DR-0011 refrozen core on the heavy host (gate full_vs_h07 is NOT_RUN) *(curated)* *(held)*
- **#103**: Pinned ORFS mapped census + H10 re-run on the DR-0012 core pin (blocked on #98 and on a >=12 GB synthesis host) *(curated)* *(held)*
- **#151**: Track the gap to T1 (klayout-tools design-evidence-tiers.md) *(curated)*
- **#342**: Use one three-bit SysEx bank feedback mask to prevent key-sync corruption *(curated)*

## Proposed (Architect / Hermit)

- **#409**: Share the H07 and H08 heavy-host probe without changing stale evidence verdicts *(hermit)*
- **#409**: Share the H07 and H08 heavy-host probe without changing stale evidence verdicts *(hermit)*
- **#161**: Consolidate triplicated parse_events in model/{algorithm,integrated,poly}.py *(hermit)* *(held)*
- **#277**: Use one requirements file for FV pins and retire the Makefile parser *(hermit)* *(held)*
- **#284**: Remove FV request path rewriting so klt honors the declared testbench *(hermit)* *(held)*

## Epics

- **#2**: Epic: E2 — Verified core and physical feasibility
- **#3**: Epic: E3 — Curated instrument

## Backlog Balance

| Bucket | Count |
|------|-------|
| Operator merge-risk holds | 0 |
| Very important | 1 |
| Important | 4 |
| Ready (`loom:issue`, net of holds/building/open-linked-PRs) | 0 |
| In Progress (`loom:building`) | 2 |
| Held, no other bucket | 4 |
| PRs awaiting review | 2 |
| Approved PRs awaiting merge | 0 |
| Curated | 10 |
| Architect / Hermit proposals | 4 |
| Active epics | 2 |
<!-- guide:plan-body:end -->
