# Work Log

Chronological record of merged pull requests and closed issues. Newest entries appear first.

## Archives

- [2026-10](work_log/WORK_LOG_2026-10.md)
- [2026-09](work_log/WORK_LOG_2026-09.md)

## Entries

### 2027-01-01

- **PR #419**: fix: share FV requirements between Make and the provenance checker
- **Issue #277** (closed): Use one requirements file for FV pins and retire the Makefile parser

### 2026-12-30

- **PR #416**: Share the H07/H08 heavy-host probe
- **Issue #409** (closed): Share the H07 and H08 heavy-host probe without changing stale evidence verdicts

### 2026-12-29

- **PR #410**: signoff: bind item 6 as not_applicable (#264)
- **PR #413**: chore(loom): resync installed Loom to v0.20.203
- **PR #411**: Correct the H03 event budgets in the item 6 coverage statement
- **PR #336**: DR-0008: ratify the core contract v1 at the 24.576 MHz design point (#264)
- **Issue #264** (closed): Signoff item 6: declare the not_applicable outcome in the manifest once DR-0008 is ratified
- **PR #408**: chore(loom): resync installed Loom to v0.20.200
- **PR #407**: chore(loom): resync installed Loom to v0.20.199

### 2026-12-28

- **PR #406**: docs: Guide document maintenance update

- **PR #405**: chore(loom): resync installed Loom to v0.20.196
- **PR #399**: Enforce next-frame event commits and clear OVERFLOW on status read (#350)
- **Issue #350** (closed): Enforce next-frame event commits and clear OVERFLOW on status read

### 2026-12-27

- **PR #403**: tools: launch N01 once in the repo gate via check_*.py discovery
- **PR #402**: tools: align the WORK_PLAN region lint with the Loom v0.20.192 renderer
- **PR #396**: fix(u02): verify cached render-kit output instead of trusting file presence (#348)
- **PR #398**: refactor: share Icarus and Yosys prerequisite checks across four RTL test suites
- **PR #397**: chore(loom): resync installed Loom to v0.20.192
- **PR #387**: docs: refresh the roadmap to 2026-12-21
- **PR #394**: chore(loom): resync installed Loom to v0.20.187
- **Issue #401** (closed): Run the numeric-profile checker only once in the repository gate
- **Issue #395** (closed): WORK_PLAN shape check rejects the current Guide renderer output
- **Issue #348** (closed): Remove the U02 render-kit shortcut that accepts empty WAVs as complete
- **Issue #354** (closed): Share Icarus and Yosys prerequisite checks across four RTL test suites

### 2026-12-21

- **PR #384**: chore(loom): resync installed Loom to v0.20.144

### 2026-12-13

- **Issue #208** (closed): Consolidate the two Freqlut implementations: operator.py vs pitch.py

### 2026-12-11

- **PR #381**: chore(loom): resync installed Loom to v0.20.112

### 2026-11-29

- **PR #341**: test: consolidate four synth stat-guard test copies into one suite
- **PR #359**: chore: resync installed Loom surfaces
- **Issue #337** (closed): Consolidate 4x duplicated TestSynthStatSingleModuleGuard across tests/test_h0{1,4,5,6}.py

### 2026-11-26

- **PR #358**: refactor: share the single-module stat guard with the H02 probe
- **PR #356**: fix: skip the H03 probe as NOT_RUN only for an unusable toolchain
- **PR #346**: test: share the pinned oracle renderer across model suites
- **PR #355**: refactor: drop unused Verilator diagnosis input and pin the helper
- **PR #353**: fix: reject bad N08 mutation selectors and unify the battery verdict
- **PR #347**: fix: amend H03 schedule budget for arbitrary-phase SPI admission
- **PR #345**: test: separate Verilator toolchain failures from H07/H08 bench failures
- **PR #340**: docs: refresh the issue graph and its hygiene attestation
- **Issue #357** (closed): Reuse the single-module area guard in the H02 storage probe
- **Issue #349** (closed): Distinguish H03 admission probe toolchain failures from bench regressions
- **Issue #344** (closed): Consolidate 6x duplicated pinned-oracle test harnesses across tests/test_{operator,envelope,algorithm,pitch,integrated,poly}.py
- **Issue #352** (closed): Clean up tests/vlt_toolchain.py: dead diagnose() parameter and missing byte-pin
- **Issue #351** (closed): Unify N08 mutation verdicts and reject unknown selectors before rendering
- **Issue #339** (closed): Reconcile the H03 frame budget with SPI event admission
- **Issue #343** (closed): Distinguish Verilator toolchain failures from H07 and H08 bench regressions
- **Issue #338** (closed): Refresh the README issue DAG after H10 issue #32 closed
- **Issue #32** (closed): H10: gf180 mapped feasibility report

### 2026-11-25

- **Issue #81** (closed): Dependency Dashboard

### 2026-11-24

- **PR #335**: fix: reject duplicate local_originals paths; merge model __init__ pin
- **PR #334**: test: guard committed reuse catalog serialization at indent=1
- **PR #332**: fix: report absent rtl-core stamp record as NOT_RUN; lock adapted_sha256 repin path
- **PR #331**: fix: write --union-merge catalog output in the committed indent=1 format
- **PR #320**: docs: record Freqlut divergence as deliberate in test docstring and N02 note
- **PR #327**: feat: add repin helper to recompute catalog pins and delegate rtl-core stamp
- **PR #306**: refactor: share hex result parser and CLI/report skeleton across h01/h04/h05/h06 compare tools
- **PR #325**: Dedupe check_reuse.py verdict exceptions onto tools/verdict_errors.py
- **PR #319**: fix: fail h04 mutants-only survivors and reject h05 mode conflict
- **Issue #328** (closed): docs/reuse/catalog.json lists src/gf180_dx7/model/__init__.py twice in local_originals
- **Issue #333** (closed): No check pins the committed catalog.json to its canonical indent=1 form
- **Issue #330** (closed): repin.py: adapted_sha256 branch has no automated test, and an absent rtl-core record reports '0 stale entries'
- **Issue #329** (closed): Pin-conflict recipe sends Doctors into union_merge's whole-file reformat and silent reason rewrite
- **Issue #303** (closed): Record the deliberate Freqlut divergence at both definition sites (blocked on N08 frozen-tree pin; needs re-freeze or relocation decision)
- **Issue #326** (closed): tools/ PRs serialize on catalog.json + rtl-core.json pin conflicts (3 base conflicts on one PR, ~2 min live re-stamp each)
- **Issue #318** (closed): Drop the dead `import argparse` from tools/iverilog_run.py
- **Issue #300** (closed): Share the result-file parser and CLI/report skeleton across h01/h04/h05/h06 compare tools
- **Issue #324** (closed): Dedupe check_reuse.py local CheckFailure/CouldNotRun onto tools/verdict_errors.py
- **Issue #315** (closed): h04 --mutants-only can report PASS with a NOT-MET control; h05 --mutate-only + --skip-mutants crashes

### 2026-11-23

- **PR #323**: test: pin rc==2 assertion with COULD-NOT-RUN rc=1 control stub
- **PR #321**: test: pin COULD-NOT-RUN and Traceback assertions with rc=2 control stubs
- **PR #316**: test: pin did-not-run contract for missing iverilog in compare drivers
- **PR #313**: fix: reject contradictory mode-flag pairs in compare drivers
- **PR #314**: feat: register rtl-exact-v1 and stamp the integrated DR-0012 comparison
- **PR #301**: fix: print n/a for absent storage-probe areas so degenerate full runs exit 1
- **PR #286**: feat: register rtl-core-v1 and stamp the four-bench RTL module check
- **PR #309**: fix: report NOT_RUN for empty artifact verify instead of PASS
- **PR #305**: Pin under-reported status for leading-word-only DR-0008 ratification
- **PR #310**: chore: ignore loom-daemon account-ranking state in .gitignore
- **PR #304**: test: pin the two Freqlut implementations to each other (frozen_int fast lane)
- **PR #283**: fix: derive non-ratified status for by-default-qualified DR bullets
- **PR #294**: tests: pin the full gate's area/cell conjuncts and the strict flop-floor boundary
- **PR #298**: fix: print n/a for absent probe areas so degenerate full runs exit 1
- **PR #297**: refactor: route storage_probe run_yosys through yosys_run.run_yosys_script
- **Issue #322** (closed): Strengthen missing-iverilog control: the rc==2 assertion itself is unexercised by any control
- **Issue #317** (closed): Strengthen missing-iverilog control: stderr assertions are unexercised (rc check trips first)
- **Issue #311** (closed): Add direct missing-iverilog rc=2 regression tests for h01/h04/h05/h06 drivers (h06 fix landed in #286)
- **Issue #312** (closed): h06_compare: --mutant with --skip-mutants writes status PASS having compared zero frames
- **Issue #273** (closed): Register capability checks for fixed-model, rtl-core and rtl-exact (ROADMAP Next; the evidence behind 'golden functionality locked')
- **Issue #276** (closed): Stamp rtl-exact from the integrated DR-0012 simulation and its case coverage
- **Issue #299** (closed): tools/storage_probe_synth.py: same None-area :.1f crash #295 fixed in h01/h04/h05/h06
- **Issue #275** (closed): Exercise four module benches for the rtl-core capability stamp
- **Issue #307** (closed): Reuse the checked manifest list so empty artifact verification returns NOT_RUN
- **Issue #302** (closed): Item 6 view: a leading-word-only ratification of DR-0008 derives accepted-by-default, never ratified
- **Issue #308** (closed): check-main-clean.sh flags daemon-written .loom/account-ranking.codex as builder contamination
- **Issue #282** (closed): derive_status: an unhyphenated leading "Accepted by default" would derive ratified for an unratified DR-0008
- **Issue #293** (closed): tests/test_probe_synth.py: pin the full gate's area/cell terms and the flop-floor boundary (3 of 4 conjuncts survive mutation)
- **Issue #295** (closed): tools/h0{1,4,5,6}_synth.py: _print_summary raises TypeError instead of returning exit 1 when a full run has no chip-area or seq-area line
- **Issue #296** (closed): Finish #146: route storage_probe_synth.run_yosys through yosys_run.run_yosys_script

### 2026-11-22

- **PR #292**: tools: consolidate h01/h04/h05/h06 probe synthesis CLI and gates into probe_synth.py
- **PR #288**: refactor: share clean catalog instance enumeration between dev32 and U02 selectors
- **PR #289**: fix: key the U04 mock patch ring by generation for lookup and eviction
- **Issue #291** (closed): Consolidate duplicated probe synthesis CLI and gate/report runner across h01/h04/h05/h06_synth.py
- **Issue #285** (closed): Share clean catalog instance enumeration between dev32 and U02
- **Issue #287** (closed): Key the U04 mock patch ring by generation so the fourth load succeeds

### 2026-11-17

- **PR #245**: chore(loom): resync installed Loom to v0.19.1306

### 2026-11-16

- **PR #241**: chore(loom): resync installed Loom to v0.19.1302
- **PR #239**: test: add fast-lane smoke test for tools/sysex_probe.py
- **Issue #219** (closed): Add a fast-lane smoke test for `tools/sysex_probe.py`

### 2026-11-15

- **PR #237**: consolidate detune/fine frozen-integer math onto src/gf180_dx7/host.py
- **Issue #234** (closed): Consolidate duplicated detune_delta/fine_term: host.py vs tools/host_frozen_int.py
- **PR #233**: fix: declare guarded-skip tokens in the CHECKS registry; anchor skipped= regex; fix dev32 HarnessNotRun leak
- **Issue #232** (closed): Guarded-skip detection depends on an undeclared stdout contract (bare "NOT_RUN" substring)
- **PR #230**: check: gate FV_PINS bumps against committed FV evidence provenance
- **Issue #226** (closed): FV lane re-breaks on every klayout-tools pin bump: provenance.klt_version is compared verbatim and nothing gates the bump
- **PR #229**: fix: N01 checker pins prose restatements of recomputed values; guard closes the class
- **Issue #222** (closed): N01 checker: five prose strings restate checked numbers the checker never re-derives (#212's class, fully enumerated)
- **PR #228**: feat: capture guarded-skip output and skip counts in capability evidence
- **Issue #206** (closed): Capability evidence records cannot distinguish a full check run from a guarded skip
- **PR #224**: fix: regenerate T1 functional-verification report under the klt 0.8.0 pin
- **Issue #209** (closed): FV re-run lane: committed report records klt 0.7.0 while the lane pins 0.8.0, so a fresh run would report FAIL on provenance
- **PR #225**: fix: empty-design stat path reports the labelled latch/clock-gate counts
- **Issue #220** (closed): hierarchy_stat: the empty-design dict omits the new latch_/clockgate_ labelled counts, so the two success paths have different shapes
- **PR #221**: fix: N01 checker validates sr_multiplier_derivation against regeneration
- **Issue #212** (closed): numeric-profile: sr_multiplier_derivation prose is a restated literal the N01 checker never validates
- **PR #217**: tools: fold h10_synth's hierarchy parser into hierarchy_stat.py, decide one flop predicate
- **Issue #211** (closed): Consolidate the third hierarchy-total stat parser: tools/h10_synth.py duplicates tools/hierarchy_stat.py (and already diverges on what counts as a flop)

### 2026-11-14

- **PR #215**: docs: correct stale README task count and re-attest T1 item 10
- **Issue #207** (closed): README Status section is stale against the generated issue-DAG block (needs item 10 re-attestation in the same change)
- **PR #214**: chore: drop the false-pass npm script stubs from root package.json
- **Issue #213** (closed): Remove the false-pass npm script stubs from root package.json (npm test exits 0 having run nothing)
- **PR #210**: signoff: cite the committed functional-verification report under item 5
- **Issue #202** (closed): Signoff record: correct the stale item 5 row and cite the committed functional-verification report
- **PR #205**: feat: register numeric-profile-v1 check and stamp the N01 node
- **Issue #201** (closed): Register a capability check for the numeric-profile node
- **PR #199**: docs: roadmap as of 2026-11-13

### 2026-11-12

- **PR #197**: Bump Repo Skills 0.25.10 -> 0.26.1

### 2026-11-07

- **PR #195**: Bump Repo Skills 0.25.1 -> 0.25.10

