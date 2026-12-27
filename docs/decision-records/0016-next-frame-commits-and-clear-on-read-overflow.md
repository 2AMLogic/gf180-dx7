# DR-0016: Next-frame event commits and clear-on-read OVERFLOW restored in the RTL

- **DR number:** 0016
- **Status:** Proposed
- **Date:** 2026-12-27
- **Deciders:** loom-builder (agent) under the auto-selected option `a` of issue #350 (`--yolo`, confidence 91%, not an operator ruling, round `20261212-r38` / `r38-q22`, cleared by a maintainer comment); review and ratification per `docs/CONTRACT-CORE-v1.md` §6
- **Related issues:** #350 (this record), #339 / DR-0015 (which recorded both conformance FAILs and reserved the policy), #336 (DR-0008 ratification), #264 (item 6 manifest binding), #98 / DR-0012 (the standing core-refreeze rule)
- **Amends:** `rtl/dx7_core.v`, `rtl/tb_synth_top.v`, `evidence/h03-event-admission/*`, `tools/h08_pin_check.py`, `docs/CONTRACT-CORE-v1.md`, `spec/core-contract-v1.json`, `tools/h03_budget_check.py`, `docs/H08-PIN.md`
- **Core pin:** `f33cecbd138aea2a869cb502dca9273b342c8f97be51c9a1e587f2eb4aba89fa` → `80cb5c3e6f0913844c5f01b7ed499a87841c8b0c3f5809cfb32bb32729e615be`

## Context

1. **Two published interface rules were not implemented.** DR-0015 §5 recorded, for the core `f33cecbd…`, a conformance **FAIL** against each of two normative DEC-014 rules and reserved the policy choice:
   - **Commit boundary (DEC-014 / NUM-011):** an event received in frame *N* must first affect sample 0 of frame *N+1*. As built, `F_EVPOP` drained the 168-entry event queue until empty, so arrivals during a drain were applied one frame early: frame 4 of `carry_replenish_337` popped 194 events from an opening queue of 168 (26 same-frame admissions).
   - **Overflow policy (DEC-014):** the sticky `OVERFLOW` status bit is cleared on read and the host retries the dropped write. As built, the bit survived every status read and cleared only on pad reset (H08 finding F-OVF-1).

2. **Decision input.** Issue #350 put the choice to the operator (fix the RTL, or ratify the measured behavior in a new record). Option `a` — preserve both rules and correct the RTL — was auto-selected under `--yolo` and cleared by a maintainer; it is **not an operator ruling**. This record executes option `a` and keeps the published guarantees, the 168-entry queue and the 16-note target unchanged.

3. **As-built SPI status mechanics that bound the fix** (`rtl/dx7_core.v`): the status word is captured into the MISO shift register at the **end** of every transaction (the synchronizer's `cs_fall` fires on the CS_N rise), so a read returns the word latched at the previous transaction end (F-STA-1); `bit_cnt` counts SCK rising edges since the last 48-bit frame and is reset at that same transaction end; a SEC=0 drain is rejected when `evq_cnt == 168`, even on a cycle that pops (DR-0015).

## Decision

1. **Commit set (DEC-014).** `F_COMMIT` captures `evq_pop_budget` = the event-queue occupancy when that cycle ends, i.e. every SEC=0 write whose SPI completion fell in the closing frame — including a completion still in the skid FIFO at `frame_tick` (it drains into `evq` during the tick cycle) and one *on* the tick cycle (it drains during `F_COMMIT`). `F_EVPOP` applies exactly that many entries, in FIFO order; a completion one clock after the tick or later waits for the next frame tick, and `evq_rp` never advances without an applying pop (`wc_pop_fire` carries the budget condition). Consequences that the contract already implied: the pops in a frame are bounded by `EVQ_DEPTH = 168` (and by the previous frame's admissions, 85 at 12.288 MHz), and a sustained 169-write frame whose queue is still full at an arrival is **rejected at `evq_full`** and reported through `OVERFLOW` — the DR-0015 rule, now reachable in the historical `carry_replenish_337` frame 4 (168 applied, 169th arrival rejected).

2. **Clear-on-read OVERFLOW (DEC-014).** `st_overflow` is set by either rejection term (`skid_full`, `evq_full`) and is **consumed when a status-read transaction ends**. A status read is a transaction that clocked at least 32 SCK rising edges after its last 48-bit frame (the whole status word); 48-bit write transactions never consume the flag. The snapshot taken at the same edge carries the next flag value, so the read that returns 1 keeps its captured word while the following response shows the consumed state; a set coincident with the consume wins. Because of F-STA-1 the word a read returns was captured one transaction earlier, so a drop that occurs **during** the consuming transaction (a rejected write frame followed by the status clocks in one CS window) is not in that word and is kept set for the next response.

3. **Negative controls (live, source-level).** `-DH03_MUTATE_DRAIN_UNTIL_EMPTY` restores the pre-#350 schedule and `-DH08_MUTATE_OVF_RESET_ONLY` the reset-only flag; both builds must fail the new assertions and their failing assertion and trace are retained as evidence.

4. **Budget reconciliation (`spec/core-contract-v1.json`, `tools/h03_budget_check.py`, `docs/CONTRACT-CORE-v1.md`).** The reachable per-frame note-on pops are the commit set: **85** at 12.288 MHz and **168** at 24.576 MHz (DR-0015's 98 / 194 priced the removed mid-pop replenishment). Worst-case planning totals become **31,437 / 16,384** clocks (margin −15,053) and **50,113 / 32,768** (margin −17,345): **FAIL at both clocks**, as before. The costliest 168-entry set is all note-ons (a controller pop costs 32 clk against 224), so the mixed `carry_cc123_337` frame (167 note-ons + CC123 = 37,440 event clocks) is now a second, cheaper witness. The paper conservation bound collapses to the commit set (168 / 85) because a frame no longer admits anything into its own application. The historical 16/16/16 vector, the supplied-host pricing and the DR-0008 dispositions are unchanged.

5. **Coverage, reported separately.** Exercised 24.576 MHz SPI probes: **PASS** on 13 cases, commit boundary **PASS** on every recorded frame, negative control detected **PASS**. Exercised RTL deadline: `OVERRUN = 0` on every run (peak 7,588 busy clocks of 32,768). All-input RTL deadline: **NO_VERDICT** at both clocks. 12.288 MHz RTL execution: **NOT_RUN**. H08: clear-on-read lifecycle **PASS** on `inj-ovf` and `inj-ovf-combined`, reset-only control detected **PASS**, `dir-base` pin-vs-flat byte-exact and identical to the committed golden on the new core; the other ten matrix vectors and the `trunc47` / `f0` / `partial` injections were **NOT_RUN** in this session (each is a 6.5-minute Verilator render; the committed `f33cecbd` evidence is retained and marked so in `results/h08/summary.json`).

6. **Core refreeze — STALE, not corrected here.** Under DR-0012's standing rule every artifact produced on `f33cecbd…` is **STALE** as evidence about the new pin and must be regenerated: the Icarus functional-verification report and the `rtl-exact` capability stamp (`evidence/t1-functional/report.json`, `evidence/capabilities/rtl-exact.json`, the generated capability views), the H07 battery and synthesis report, the exp-range refreeze evidence, the H10 bundle and report, and the item 9 signoff envelope (`signoff/evidence/item9.json` pins `rtl/tb_synth_top.v`, which this change edits; re-attest with `klt signoff --attest 9` after the cold-start bench run). They were **NOT_RUN** in this session (the FV lane alone is ~35 min of Icarus plus controls; the item 9 cold start runs the H07 negative controls) and must be regenerated on the new pin. `make test-fast` on this PR: 644 of 655 tests pass; the 11 failures and 0 errors are exactly the `rtl-exact` capability stamp (10 `tests/test_capabilities.py` cases reading `STALE`) and `tests/test_check_signoff_hashes.py` (item 9 envelope drift) — the refreeze items named here, not interface regressions. No synthesis, timing, fit or mapped-netlist claim is made for the new pin.

## Consequences

- **Enables:** the published latency guarantee (sample 0 of frame *N+1* is the first affected sample for an event received in frame *N*) and the published host error-recovery contract (read `OVERFLOW`, retry the dropped write) on the RTL itself; the DR-0008 / item 6 bindings (#336, #264) can cite a contract whose two interface rules are met rather than recorded as FAILs.
- **Forbids:** re-introducing a drain-until-empty or reset-only schedule without a new decision record; reading a 194-strike or 337-event frame as reachable (the commit set bounds a frame at 168 applications); treating the `dir-base` re-render as a re-run of the H07 battery; and citing any `f33cecbd`-produced artifact as evidence about `80cb5c3e…`.
- **Behavioral change for hosts:** a sustained burst of 169 SEC=0 writes per frame now loses (explicitly, with `OVERFLOW`) the writes that arrive while the queue is still full — the host retries them; the 168-write frame is unaffected. A status read is a ≥ 32-clock transaction without a 48-bit frame; a 48-clock read does not consume `OVERFLOW`.
- **Costs:** the core hash moved, so the refreeze battery (Icarus FV lane + controls + stamp, H07 Verilator battery, cone LEC, mapped census, H10) is owed before any evidence about the new pin may be cited; the LEC/census need a ≥ 12 GB synthesis host (issue #103's standing blocker).
- **STALE when this changes:** any edit to the commit-set capture, the pop condition, or the status-read/consume terms re-opens both conformance entries and requires re-running the H03 and H08 probes and their controls.

## Evidence

Host: AWS dispatch worker (Linux x86_64), Verilator `5.050 2026-07-01 rev vUNKNOWN-built20261226`, `-j 2`; core `80cb5c3e…`.

| Artifact | sha256 | Content |
|---|---|---|
| `rtl/dx7_core.v` | `80cb5c3e6f0913844c5f01b7ed499a87841c8b0c3f5809cfb32bb32729e615be` | commit set (`evq_pop_budget`, `ev_pop_go`), clear-on-read (`st_read`, `ovf_nxt`, `ovf_since_snap`), both control defines |
| `rtl/tb_synth_top.v` | `a8688e09484f83077913d750485d744f3514cf1b933c4606a3ce32d52ddb8765` | `G` / `U` / `K` directives, `snap` / `ovfrej` / `evpop` status trace |
| `evidence/h03-event-admission/tb_event_admission.sv` | `214058b749eb8063e545ebe6d752c4b6b01a6f04b1855053e6704d0d386a5e7a` | commit-boundary invariants, `tick_edge` dual-core witness, retry trace |
| `evidence/h03-event-admission/run_probe.py` | `2d90541876554ad1a870b1f2cfc171dd705b9779c60becd013eaed8cff62243b` | 13 cases + control build/run, `--check` compares controls too |
| `evidence/h03-event-admission/results.json` | `91a545e510984ae46c36ad97219fdcb69dce6bb0fc8ca7bc33f3049f1456a4c7` | per-frame `budget` / `admits_off0` / `pops_early` / `rp_lost`, `edge`, `retry`, `negative_controls` |
| `tools/h08_pin_check.py` | `c1e6259aa52086c82e24b731d1434437d043094e218ee06be17980935120e1c4` | `ovf` lifecycle, `ovf-combined`, reset-only control, carry-over of non-re-run cases |
| `results/h08/summary.json` | `5acccf2d442ba901a94d20bec036f800e41dde15ce4687721b043e4cbe2d59d2` | qread maps, traces, per-run `core_sha256` / `refreshed_on_current_core` |

**H03 probe (24.576 MHz, `OVERRUN = 0` everywhere).**

| Case | Frame 4 (or the edge frame): `evq_open` / admits / rej | commit set = pops | `evq_close` | busy clks | sticky `OVERFLOW` |
|---|---:|---:|---:|---:|---:|
| `burst_100_sustained`, `burst_168_sustained`, `burst_100_reset_patch` | unchanged from DR-0015 | 100 / 168 / 100 | 0 | 5,813 / 7,581 / 2,384 | 0 |
| `burst_169_sustained` | 168 / 0 / 0 (rejection in frame 3) | 168 | 0 | 7,581 | 1 |
| `phase_max_170` | 168 / 1 / 0 | 168 (frame 5: 1) | 1 | 7,581 | 1 |
| `skid_straddle_169` | frame 3: 1 / 169 / 0 | frame 3: 1, frame 4: 168 | 168 → 0 | 7,581 | 0 |
| `sim_pop_reject_170` | 168 / 2 / 1 (`sim_pop_rej = 1`) | 168 (frame 5: 2; retry popped once at frame 5 off 27) | 2 | 7,581 | 1 |
| `carry_replenish_337` | 168 / 168 / 1 | **168** (was 194) | 168 (frame 5: 168) | 7,581 | 1 |
| `carry_cc123_337` | 168 / 168 / 1 | 167 + CC123 (was 194 + CC123) | 168 | 7,588 | 1 |
| `tick_edge_before` | completion frame 3 off 32,766 → admit 3/32,767 | pop frame 4 off 1; first differing sample frame 4, 0 | 0 | 3,208 | 0 |
| `tick_edge_on` | completion 3/32,767 → admit 4/0 (F_COMMIT) | pop 4/1; first diff frame 4, sample 0 | 0 | 3,208 | 0 |
| `tick_edge_after` | completion 4/0 → admit 4/1 (after the capture) | pop 5/1; first diff frame 5, sample 0 | 0 | 3,208 | 0 |
| `tick_edge_drain` | 168-entry set draining; CC120 admitted 4/494 | pop 5/1 (not during the drain); first diff frame 5, sample 0 | 0 | 7,581 | 0 |

**H03 negative control (`-DH03_MUTATE_DRAIN_UNTIL_EMPTY`, same vectors):** `carry_replenish_337` → `%Fatal … DEC-014 commit boundary violated: 26 pop(s) in frame 4 applied events admitted in frame 4 (drain-until-empty schedule; commit set 168, pops 194)`; `sim_pop_reject_170` → `2 pop(s) … pops 170`; `tick_edge_drain` → `1 pop(s) … pops 169`, trace `EV admit frame=4 off=494 … EV pop frame=4 off=4369` (applied one frame early). All three fail as required.

**H08 `inj-ovf` qread map** (`Q` = 32-clock status read; words are `{0xD7,1,OVERRUN,QUEUE,OVERFLOW,FRESH,FRAME}`): `[0]` `0x00000000` canary, `[1]` `0xd7110000` fresh, `[2]` **`0xd7160001` OVERFLOW=1** (write `00/00006464` rejected at `evq_cnt = 168`), `[3]` **`0xd7100001` OVERFLOW=0** (consumed at read [2]'s end), `[4]`/`[5]` `0` after the retry (`evpop 00 00006464 3`, exactly once), `[6]` **`0xd7160004` = 1** (second drop), `[7]` `0`, `[8]` `0xd7100004` (the read whose consume the `K` drop lands on), `[9]` **`0xd7120004` = 1** (coincident drop visible next), `[10]` `0`, `[11]` `0x00000000` post-reset canary, `[12]` `0xd7110000` FRESH=1 / OVERFLOW=0. Snapshot trace: 3 consume snapshots (`ovf_before 1 → ovf_nxt 0`, `st_read 1`, `ovf_set 0`), 2 set snapshots on write transactions, 1 coincident `st_read 1 / ovf_set 1 / 0 → 1`. **Control** `-DH08_MUTATE_OVF_RESET_ONLY`: qread `[3] = 0xd7120001` (still set) — the clear-on-read assertion fails as required.

**H08 `inj-ovf-combined`:** `uread 0xd7140001` (stale word, OVERFLOW=0) for the write rejected inside the window, then qread `[2] = 0xd7120001` (the drop survived that consume), `[3] = 0xd7100001`.

**Regression witness on the new core:** `dir-base` flat and pin streams byte-identical (72,319 samples) and identical to the committed H07 golden; the committed `actual.i32` for `dir-base` reproduces bit-for-bit. H07 conformance is otherwise **NOT_RUN** on this pin (STALE, Decision 6).
