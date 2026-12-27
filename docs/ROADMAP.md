# Roadmap

gf180-dx7 is a hardware canary for a DX7-compatible six-operator,
32-algorithm FM synthesis engine on the gf180mcu open PDK. The proposed first
product is a 16-note engine that plays imported DX7 patches, recalls a
curated sound bank and produces verified digital audio at 48 kHz
([README](../README.md)). It is driving toward three separately evidenced
claims: the RTL matches a frozen integer model exactly, the model reproduces
a pinned Dexed Mark I reference within declared budgets, and the instrument
sounds good. Passing one never establishes another.

Status as of 2026-12-21, `main` @ `2bbc817`.

This is the hand-written plan; it orders the work. `WORK_PLAN.md` and the
README's issue-DAG and capability blocks are generated views, and the
evidence of record lives in `docs/CAPABILITIES.md`, `signoff/signoff.json`,
`evidence/` and `docs/decision-records/`.

## Where it stands

**Issue DAG (`spec/issue-dag-v1.json`): 32 of 36 tasks closed.** Open: H09
(#31), H11 (#33), U02 (#35), U03 (#36), under epics E2 (#2) and E3 (#3).
Done and evidenced in the tree:

- Reference stack, codec, catalog, comparator, traces, registry (E1;
  `reference/`, `corpus/`, `docs/COMPARE-CONTRACT.md`).
- Integer models N01 to N08 and the frozen release (`docs/N08-RELEASE.md`,
  `spec/release-vectors-v1.json`, DR-0007; re-frozen by DR-0016 for the
  #342 codec fix with byte-identical vectors — its oracle challenge is
  NOT_RUN until #279 runs on an oracle-equipped host).
- RTL H01 to H08: module benches, the integrated core and the pin-level
  chassis (`rtl/`, `docs/H07-CORE.md`, `docs/H08-PIN.md`). The core was
  refrozen twice (DR-0011, DR-0012); DR-0012 is the current pin.
- A `klt functional-verification` report for the bit-exact RTL-vs-model
  suite on the DR-0012 pin (`evidence/t1-functional/`): 23 cases graded and
  passing, 11 recorded NOT_RUN (`signoff/README.md` §Item 5).
- Host mock and end-to-end demo tooling (U04, U05; `docs/U05-DEMO.md`).
- H10 mapped synthesis on the DR-0011 core (`docs/H10-GF180-FEASIBILITY.md`),
  closed as completed for the mapped-feasibility deliverable (#32): the
  smallest measured cell area is 14.3x the quarter-slot core, and
  synthesis-stage static timing on DR-0011 has −92.937 ns worst setup slack.
  The report is marked STALE since DR-0012; its area, instance count and
  utilisation figures are lower bounds for the current pin. It gives no slack
  bound for DR-0012.

Not done: no FPGA capture, no placement, CTS, routing or layout, no
post-route timing, no STA evidence for signoff item 5, no listening records.
Two published interface rules have a recorded conformance verdict of FAIL
against the RTL (#350).

**Design-evidence checklist (`signoff/signoff.json`, klt 0.8.0): not T1,
2 of 11 items met.** Tracker: #151.

| Item | State | Waits on |
| --- | --- | --- |
| 1 Design sources | unmet | mapped netlist on the DR-0012 pin: #103 |
| 2 Layout, 3 DRC, 4 LVS | unmet | #33 |
| 5 Full corner verification | unmet, partial coverage | functional half cited; STA half needs #103 and place-and-route |
| 6 Statistical claims | unmet | statement committed; manifest binding (#264) waits on DR-0008 ratification (PR #336) |
| 7 Post-layout verification | unmet | #33, #103 |
| 8 Characterization, 11 Power delivery | unmet | place-and-route and layout: #33 |
| 9 Testbenches, 10 Repo hygiene | met | `signoff/evidence/item9.json`, `item10.json` |

**Capability DAG (`docs/CAPABILITIES.md`): 1 PASS, 1 STALE, 13 BLOCKED.**
This understates the work above for two mechanical reasons. `reference-pin`
is STALE because the registry files it covers changed, and its check cannot
run on a host without the pinned Dexed tree (#281); every node downstream
is BLOCKED through `oracle-identity`. And four nodes (`registry`, `fpga`,
`gf180`, `instrument`) still declare a `planned:` check with nothing
registered in `src/gf180_dx7/capabilities.py`. `numeric-profile`,
`fixed-model`, `rtl-core` and `rtl-exact` are now registered and all display
BLOCKED on prerequisites. Their local verdicts are STALE, NOT_RUN, PASS and
STALE respectively (`rtl-exact` until it is re-stamped against the DR-0016
bundle); neither a stale nor a NOT_RUN result is a pass.

**Governing decisions.** DR-0013 (fidelity first, area second): the 16-note
core stays the reference design, and place, CTS and route wait for an
owner-opened optimization-phase decision record. DR-0008 (core schedule
contract) and its amendment DR-0015 are both still `Proposed`.

## Now

1. **Restore the two published interface rules in the RTL (#350).** The
   frame commit boundary and clear-on-read `OVERFLOW` both have a recorded
   FAIL. Option (a), keep the rules and correct the RTL, was auto-selected
   and is explicitly not an operator ruling (see the open questions). Done
   when both rules have fresh boundary and status-read evidence.
2. **Fix the SysEx bank feedback mask (#342).** The operator approved the
   DR-0007 re-freeze this needs. Done when encode and decode use one
   three-bit mask and the derived H-series evidence is requalified.
3. **Verify cached U02 renders instead of trusting file presence (#348).**
   Ruled: keep resume, verify the cached output.
4. **Share the Icarus and Yosys prerequisite checks across four RTL test
   suites (#354).** The one issue ready to build today.
5. **Correct the README Status section.** It still says "Planning"; the
   generated DAG block says 32 of 36 closed. No issue yet. Done when it
   matches the generated blocks and item 10 is re-attested (the edit drifts
   it).

## Next

- **Ratify DR-0008, then bind item 6 (#264).** PR #336 records the ruling to
  ratify at the 24.576 MHz design point; it conflicts with DR-0015 on
  `main` and has changes requested. Done when `klt signoff` reports item 6
  `not_applicable`, never `met`.
- **Re-stamp the oracle chain on an equipped host:** `reference-pin` (#281),
  then `oracle-identity`, `renderer`, `comparator`, `traces`, and the live
  `fixed-model` challenge (#279). Stop if a required input is missing: #281
  needs a verified R01 Dexed clone (otherwise keep the STALE record), and #279
  needs the pinned oracle binary and patch archive. #279 is done only with all
  21 cases compared, zero skips and a local PASS; the other nodes are done
  when each records a local PASS. Any registry edit stales every stamp, so
  re-stamp once after such edits land, not per edit.
- **Re-stamp `corpus-dev32` and the U02 manifest generator digests (#290)**
  on a host holding the pinned archive.
- **Register a check for the `registry` node.** Candidate in the tree:
  `tools/check_registry.py`. No issue yet; it waits on `traces`.
- **#103, then #101 and the H10 re-run**, once a host with at least 12 GB
  for the pinned ORFS image is available. Done when
  `tools/exp_netlist_census.py` reports a nonzero exp() datapath on the
  DR-0012 pin, the STALE banner leaves `docs/H10-GF180-FEASIBILITY.md`, and
  `gates.full_vs_h07` reads PASS or FAIL, not NOT_RUN. This also
  supplies checklist item 1.
- **#161 (shared `parse_events`)** rides with the next `model/` change, so
  H07 evidence is re-qualified once.

## Later

- **Optimization phase (H10's physical rows, then H11 #33).** It opens with
  a new decision record once the owner judges golden functionality locked
  (DR-0013 Decision 5), choosing among #85's five directions or others.
  Checklist items 2 to 4, 7, 8 and 11 follow from it.
- **`fpga`, `gf180` and `instrument` capability checks.** Each needs an
  evidence format first: H09's capture, the re-run H10, U02's listening
  records. U03 (#36) follows U02's verdicts.

## Blocked and waiting

- **#31 H09 FPGA capture:** needs a ULX3S-class board on a named, reachable
  bench host. Simulation is not a substitute.
- **#33 H11:** deferred by DR-0013 until the optimization-phase decision
  record.
- **#103, #101:** need the heavy synthesis host in an attended session; a
  7.75 GB run was killed in `techmap` (`evidence/issue-98-exp-refreeze/`).
- **#281, #279, #290:** operator-held, on inputs the repo does not
  redistribute. #281 needs the pinned Dexed tree, #279 both the oracle binary
  and the patch archive, #290 the patch archive.
- **#264:** waits on PR #336.
- **#35 U02, then #36 U03:** need a human listener to run the protocol in
  `corpus/u02-candidates/LISTENING-KIT.md` and commit the records.
- **#277, #284:** rulings are recorded on the issues, but the installed
  premise check still reports an operator decision outstanding.
- **#141:** maintainer review and the real-dev32 archive run remain.

## Not planned

- Area-motivated architecture or polyphony changes before DR-0013 is
  superseded. DR-0001's 16-note goal stands.
- Copying code from the GPL comparison oracles (Dexed, VDX7, Hexter).
- Any claim of tapeout readiness, silicon or hardware playback without a
  committed evidence record; no shuttle or tapeout date is adopted
  (DR-0013 §Consequences).

## Open direction questions

1. #350: option (a), preserve both published interface rules and correct
   the RTL, was auto-selected and is recorded as not an operator ruling.
   Does the operator confirm it, or should a new decision record adopt the
   measured RTL behaviour?
2. DR-0015 is `Proposed` and rewrote parts of DR-0008 after the ratification
   ruling on #264. Is DR-0015 ratified together with DR-0008 in PR #336, or
   by its own path?
3. DR-0013 opens the optimization phase "once golden functionality is
   locked". What evidence declares that: every node through `rtl-exact`
   reading PASS, full coverage of the 11 ungraded functional cases, or
   something else?
4. Does H09 (#31) wait for a bench host indefinitely, or is there a point at
   which the FPGA capture is re-scoped or dropped from the first product's
   evidence?
