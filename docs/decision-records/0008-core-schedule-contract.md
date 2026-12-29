# DR-0008: The core interface/schedule contract v1 — worst-case budget verdict, design point, and H03 STALE rules

- **DR number:** 0008
- **Status:** Ratified on merge of PR #336, with the operator's clock ruling
  of 2026-11-26 (attended `/fleet:decide` r20, on #264), reaffirmed on
  2026-12-28: the 24.576 MHz design point, with the 12.288 MHz fallback
  recorded as worst-case-infeasible under the H03 planning costs. H10 owns
  timing, and DR-0013 defers the physical rows.
- **Prior disposition:** before ratification, the contract terms other than
  the clock target were in force under D00 section 0's default acceptance.
- **Date:** 2026-09-20 (clock ruling 2026-11-26, reaffirmed 2026-12-28;
  contract amended by DR-0015, DR-0016 and DR-0017)
- **Deciders:** loom-builder (agent); clock ruling by the operator (rjwalters)
- **Related issues:** #25 (H03), #339 (DR-0015 schedule-budget amendment),
  #350 (DR-0016 commit boundary and overflow), #264 (ratification and item
  6 binding); grounds #2 epic H-series RTL (H04–H07); builds on #24 (N08 freeze, DR-0007), #20 (H01), #21 (H02),
  #15 (N01), #4 (D00)

The clock decision is ratified when PR #336 merges, after Judge review and
after the ratification hold on its current head clears. That hold clears
when the EE and market keys pass the head, leaving the operator a 24-hour
post-merge veto, or when the operator releases it explicitly
([ratification hold](../../.loom/docs/ratification-hold.md)).

## Context

Issue #25 requires a proven bounded per-frame schedule — worst case, never
average — before RTL modules are written. The measured inputs:

- **H01** (issue #20): the Mark I operator kernel sustains **1 clk/eval**
  (3-stage pipeline, 4,794/4,794 bit-exact), removing the arithmetic-kernel
  risk N01 §7 carried at 2–3 clk/eval.
- **H02** (issue #21): the 38,336-bit replicated state maps to 38,781 flops
  / 4.115 mm² on a probe structure with the **2R+1W per eval slot** port
  pattern; 1RW SRAM macros cannot serve that schedule (flop verdict); the
  quarter-slot area finding remains an open owner architecture decision.
- **N08** (issue #24, DR-0007): the frozen vector release is the conformance
  oracle for every module.
- **D01** (issue #5): 24.576 MHz ss-corner closure is unproven (the sibling
  design implies 14.0 MHz ss); timing is H10's measurement.

## Decision

`docs/CONTRACT-CORE-v1.md` + `spec/core-contract-v1.json` are adopted as the
normative core interface/schedule contract, as amended post-implementation by
[DR-0015](0015-h03-admission-budget-reconciliation.md) (#339) and
[DR-0016](0016-next-frame-commits-and-clear-on-read-overflow.md) (#350):

1. **Schedule budget (as amended by DR-0015 and DR-0016).** At 16 active voices, the original
   H03 regression vector (`16` note-ons, `16` note-offs, `16` controller
   events) sums to **17,260 of 16,384 clocks at 12.288 MHz** (105.35%,
   shortfall 876 under whole-period drain; **17,261** / shortfall **877**
   under DR-0015's arbitrary-phase 85-completion bound) and **17,344 of
   32,768 clocks at 24.576 MHz** (52.93%, margin 15,424 under whole-period
   drain; **17,345** / margin **15,423** under the 169-completion bound). The
   12.288 MHz fallback therefore fails the planning budget on that vector
   alone, and an idle frame (12,332 whole-period / 12,333 arbitrary-phase
   clocks) remains the forbidden average-case framing. The +15,424 / +15,423
   margin at 24.576 MHz prices the historical vector. DR-0016 supersedes
   DR-0015's 98/194-strike witnesses: the frame now applies its commit set,
   bounded by 85 note-ons at 12.288 MHz from a clean prior frame and by
   168 at 24.576 MHz. With H03 reserves the respective planning demands
   are 31,437 and 50,113 clocks. **All-admissible-frame planning is FAIL at
   both clocks**, and the all-input RTL deadline is **NO_VERDICT**.
   DR-0016's translated host note-off carry scenario has margins of +3
   and +12,271 clocks, assuming translation to RTL commands. Direct
   supplied-host timing has **NO_VERDICT**.
2. **Clock target:** **24.576 MHz design point** (the scope of the operator's
   ruling on #264 / #336). The 12.288 MHz fallback is
   recorded as worst-case-infeasible; reopening it requires an architecture
   change or an explicit owner polyphony ruling — never a silent weakening
   (DEC-003). No timing claim is made for either clock (H10 owns ss-corner
   closure; DR-0013 defers physical rows).
3. **Interface terms** (each cites its D00 decision id in the contract):
   a depth-8 skid FIFO continuously drains writes into a shadow image
   (`SEC=1`) and a 168-entry event queue (`SEC=0`). DEC-014 and NUM-011
   require application at the next 64-sample frame boundary. DEC-014
   requires explicit rejection, clear-on-read overflow and host retry.
   DR-0015 records compliant SPI bursts that fill the queue and set
   `OVERFLOW` on the next write, including a rejection on a simultaneous
   pop. DR-0016 restores the next-frame commit boundary and clear-on-read
   overflow; the conformance checks are PASS for the exercised cases.
   Patch load commits atomically into a 4-entry generation ring with held
   notes keeping their starting patch
   (DEC-019 — with the declared >3-commits bound recorded for owner ruling);
   the DR-0007-pattern status word carries OVERRUN/QUEUE/OVERFLOW/FRESH/FRAME;
   reset → fresh → image boot with two-flop pad sync (DEC-011/DEC-020);
   event-sample → SDATA latency defined measurably (≤ 2 frames = 128 samples)
   for H07/H09; H02-style load-bearing observability plus optional
   non-invasive block taps; no per-sample host dependency (DEC-010).
4. **Module boundaries** for H04–H07 (frame_controller, op_core,
   state_banks, env_unit, pitch_mod_unit, algorithm_router, mixer, spi_ctl,
   i2s_tx), each with clocking, reset, handshake, and its N08 conformance
   vector subset.

### Item 6 disposition

```json
{
  "ratification_scope": {
    "decision": "clock_target",
    "design_point_hz": 24576000,
    "fallback_hz": 12288000,
    "fallback_planning_verdict": "FAIL"
  }
}
```

The generated signoff view pairs the DR-0008 clock ruling with the
16 amended H03 rows and their source hash. Its schedule assessment comes
from the amended contract, including the historical vector's margin
under the arbitrary-phase drain allowance. The amended budget rows
price the DR-0016 commit-set witnesses. The 16/16/16 vector remains a
regression.

## Consequences and STALE rules

- Any change to the contract **after H04–H07 implementation starts** needs a
  new DR and marks the affected RTL evidence **STALE** (DR-0015 for
  H07/H08 burst completeness, DR-0016 for the ensuing core refreeze).
- Drift of any pinned artifact (N08 bundle, numeric profile, H01/H02
  evidence, H03 SPI admission probe) fails the budget checker and marks every
  H03-derived budget STALE (DR-0007's rules cascade).
- The `derived_estimate` unit costs are planning upper bounds: H04–H06 must
  measure them and the budget must be re-run against measured values before
  an all-admissible-frame schedule guarantee is claimed.
- This DR makes **no** synthesis/timing/fit/fidelity/audibility claim
  (DEC-013, DEC-024); the H02 area finding stays open for owner decision.

## Evidence

### Event admission at the design point

In the sustained 100- and 168-note-on probes, frame 3 drains the writes
and frame 4 completes the strikes. Frame 4 has zero drains and zero
patch commits. With the other H03 rows fixed at 12,248 clocks, the
application-frame estimates are 34,648 clocks (margin −1,880) and
49,880 clocks (margin −17,112). The silent-reset control pops 100
entries and completes zero strikes. DR-0016 retains these witnesses and
adds the commit-set boundary checks. See DR-0016 for the current burst,
arbitrary-phase, carry-over and overflow cases. Reproduce all 13
committed runs and the commit-boundary negative control with

```sh
python3 evidence/h03-event-admission/run_probe.py --check
```

### Board integration

A board supplying only 12.288 MHz needs an additional clock source or a
multiplier for this core's 24.576 MHz design point. The VS1053b, a MIDI
synthesizer and audio codec, accepts 12.288 MHz at XTALI for 48 kHz
playback in its standard clock range. That gives the VS1053b a clocking
advantage on such a board. The operator reaffirmed the 24.576 MHz choice
on 2026-12-28 and accepted the multiplier requirement for a board with
only a 12.288 MHz clock. A like-for-like comparison of the 16-voice,
six-operator workload remains unestablished.
[Operator ruling](https://github.com/2AMLogic/gf180-dx7/pull/336#issuecomment-8159338698)
[VS1053b datasheet, pp. 1 and 7](https://www.vlsi.fi/fileadmin/datasheets/vs1053.pdf)

TI lists both system clocks for the PCM5102A at 48 kHz. That DAC samples
serial data on rising BCK edges. The core emits successive payload bits
in half-BCLK cells, so a direct connection loses alternate bits. An
adapter must recover the 22-bit word and serialize it in a format the
DAC accepts. [H08 pin evidence](../H08-PIN.md#i2s-format-contract-vs-as-built-the-finding-record) · [TI PCM5102A datasheet, pp. 14 and 24](https://www.ti.com/lit/ds/symlink/pcm5102a.pdf)

### H03 inputs and checks

- `docs/CONTRACT-CORE-v1.md` (§2 reconciled budget, §3 port schedule,
  §4 interface, §5 modules, §6 STALE rules and disposition)
- `spec/core-contract-v1.json` (machine-readable rows, regression vectors,
  raw-wire vs supplied-host pricing, STALE disposition)
- `docs/decision-records/0015-h03-admission-budget-reconciliation.md`,
  `docs/decision-records/0016-next-frame-commits-and-clear-on-read-overflow.md`
  + `evidence/h03-event-admission/` (SPI admission probe, Verilator 5.050)
- `tools/h03_budget_check.py` (independent recomputation + hash and negative-control gates)
- `tests/test_h03_contract.py` (independent arithmetic, conservation, and negative controls)
- Measured anchors: `evidence/h01-operator-probe/` (1 clk/eval),
  `evidence/h02-storage-probe/` (38,781 flops, 2R+1W),
  `reference/release/manifest.json` (bundle `81bcc43c…`)
