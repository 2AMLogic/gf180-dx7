# Work Plan

This roadmap is generated from the current GitHub label state by the Loom Guide role.

<!-- guide:plan-body:start -->
_Generated: 2026-12-27T19:10:11Z (snapshot; compare against live labels)_
## Operator Attention: Merge-Risk-Hold Pileup

Judge-approved PRs under a hold (`loom:blocked` or `loom:operator`) — a human merge decision, or the prerequisite shown, is missing.

- **#336**: DR-0008: ratify the core contract v1 at the 24.576 MHz design point (#264) *(held: champion ratification hold)*

## Very Important

`loom:very-important` (one counts per workspace); every stage takes these first.

- **#281**: Re-stamp reference-pin on an R01-equipped host after the #273 registry edits land *(held)*

## Important

`loom:important`; taken before unlabelled work.

- **#2**: Epic: E2 — Verified core and physical feasibility
- **#3**: Epic: E3 — Curated instrument
- **#264**: Signoff item 6: declare the not_applicable outcome in the manifest once DR-0008 is ratified *(held)*
- **#342**: Use one three-bit SysEx bank feedback mask to prevent key-sync corruption
- **#348**: Remove the U02 render-kit shortcut that accepts empty WAVs as complete
- **#350**: Enforce next-frame event commits and clear OVERFLOW on status read

## Ready

Human-approved issues (`loom:issue`) ready for implementation — excluding held (`loom:blocked`/`loom:operator`/`loom:frozen`), `loom:building`, and issues with an open linked PR (native admission `OPEN_PR`; listed under Issues with Open PRs).

_None._

## Issues with Open PRs (Not Dispatchable)

`loom:issue` issues an open linked PR already holds — native admission would refuse them (`OPEN_PR`); listed with the PR and its stage, not counted above.

_None._

## In Progress

Issues currently being built (`loom:building`).

- **#342**: Use one three-bit SysEx bank feedback mask to prevent key-sync corruption
- **#348**: Remove the U02 render-kit shortcut that accepts empty WAVs as complete
- **#350**: Enforce next-frame event commits and clear OVERFLOW on status read
- **#395**: WORK_PLAN shape check rejects the current Guide renderer output

## PRs Awaiting Review

PRs waiting on Judge (`loom:review-requested`).

- **#399**: Enforce next-frame event commits and clear OVERFLOW on status read (#350)
- **#400**: fix: encode_bank validates feedback with the packed three-bit mask; DR-0016 re-freezes the N08 release

## Approved (Awaiting Merge)

PRs that passed review (`loom:pr`); unmarked PRs are queued for Champion auto-merge, PRs marked `*(held …)*` are not (the hold decides), and PRs marked `*(draft: not queued)*` are drafts the Champion queue skips.

- **#336**: DR-0008: ratify the core contract v1 at the 24.576 MHz design point (#264) *(held: champion ratification hold)*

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
- **#348**: Remove the U02 render-kit shortcut that accepts empty WAVs as complete *(curated)*
- **#350**: Enforce next-frame event commits and clear OVERFLOW on status read *(curated)*
- **#395**: WORK_PLAN shape check rejects the current Guide renderer output *(curated)*

## Proposed (Architect / Hermit)

- **#161**: Consolidate triplicated parse_events in model/{algorithm,integrated,poly}.py *(hermit)* *(held)*
- **#277**: Use one requirements file for FV pins and retire the Makefile parser *(hermit)* *(held)*
- **#284**: Remove FV request path rewriting so klt honors the declared testbench *(hermit)* *(held)*
- **#401**: Run the numeric-profile checker only once in the repository gate *(hermit)*

## Epics

- **#2**: Epic: E2 — Verified core and physical feasibility
- **#3**: Epic: E3 — Curated instrument

## Backlog Balance

| Bucket | Count |
|------|-------|
| Operator merge-risk holds | 1 |
| Very important | 1 |
| Important | 6 |
| Ready (`loom:issue`, net of holds/building/open-linked-PRs) | 0 |
| In Progress (`loom:building`) | 4 |
| Held, no other bucket | 4 |
| PRs awaiting review | 2 |
| Approved PRs awaiting merge | 1 |
| Curated | 13 |
| Architect / Hermit proposals | 4 |
| Active epics | 2 |
<!-- guide:plan-body:end -->
