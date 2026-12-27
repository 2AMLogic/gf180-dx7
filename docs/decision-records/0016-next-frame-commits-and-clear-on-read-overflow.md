# DR-0016: Next-frame event commits and clear-on-read OVERFLOW restored in the RTL

- **DR number:** 0016
- **Status:** Proposed
- **Date:** 2026-12-27
- **Deciders:** loom-builder (agent) under the auto-selected option `a` of issue #350 (`--yolo`, confidence 91%, not an operator ruling, round `20261212-r38` / `r38-q22`, cleared by a maintainer comment); review and ratification per `docs/CONTRACT-CORE-v1.md` §6
- **Related issues:** #350 (this record), #339 / DR-0015 (which recorded both conformance FAILs and reserved the policy), #336 (DR-0008 ratification), #264 (item 6 manifest binding), #98 / DR-0012 (the standing core-refreeze rule)
- **Amends:** `rtl/dx7_core.v`, `rtl/tb_synth_top.v`, `evidence/h03-event-admission/*`, `tools/h08_pin_check.py`, `docs/CONTRACT-CORE-v1.md`, `spec/core-contract-v1.json`, `tools/h03_budget_check.py`, `docs/H08-PIN.md`
- **Core pin:** `f33cecbd138aea2a869cb502dca9273b342c8f97be51c9a1e587f2eb4aba89fa` → `72a46628…` (commit boundary) → `d26e8bad3efbb493e3494e15e86cf33492c75b478336f51cb62b68d132802876` (mode-0 pad timing)

## Context

1. **Two published interface rules were not implemented.** DR-0015 §5 recorded, for the core `f33cecbd…`, a conformance **FAIL** against each of two normative DEC-014 rules and reserved the policy choice:
   - **Commit boundary (DEC-014 / NUM-011):** an event received in frame *N* must first affect sample 0 of frame *N+1*. As built, `F_EVPOP` drained the 168-entry event queue until empty, so arrivals during a drain were applied one frame early: frame 4 of `carry_replenish_337` popped 194 events from an opening queue of 168 (26 same-frame admissions).
   - **Overflow policy (DEC-014):** the sticky `OVERFLOW` status bit is cleared on read and the host retries the dropped write. As built, the bit survived every status read and cleared only on pad reset (H08 finding F-OVF-1).

2. **Decision input.** Issue #350 put the choice to the operator (fix the RTL, or ratify the measured behavior in a new record). Option `a` — preserve both rules and correct the RTL — was auto-selected under `--yolo` and cleared by a maintainer; it is **not an operator ruling**. This record executes option `a` and keeps the published guarantees, the 168-entry queue and the 16-note target unchanged.

3. **As-built SPI status mechanics that bound the fix** (`rtl/dx7_core.v`): the status word is captured into the MISO shift register at the **end** of every transaction (the synchronizer's `cs_fall` fires on the CS_N rise), so a read returns the word latched at the previous transaction end (F-STA-1); `bit_cnt` counts SCK rising edges since the last 48-bit frame and is reset at that same transaction end; a SEC=0 drain is rejected when `evq_cnt == 168`, even on a cycle that pops (DR-0015).

## Decision

1. **Commit set (DEC-014).** Receipt occurs on the synchronized rising SCK edge that samples bit 48. If that edge coincides with `frame_tick`, the closing frame owns the event. The next clock pushes the registered word into skid. At that clock (`F_COMMIT`), the pop budget includes the EVQ's post-drain occupancy and an on-tick SEC=0 write if there will be room to admit it. Admission at offset 1 still rejects a full queue even alongside a pop. When the on-tick write is the sole entry, it pops at offset 2. Every accepted member applies once, in FIFO order, before computing sample 0. Arrivals after the tick wait until the next frame boundary.

2. **Clear-on-read OVERFLOW (DEC-014).** CS release consumes the reported bit when exactly 32 clocks have elapsed since CS assertion or the last complete 48-bit word and the first of those 32 bits was F=0. A 32- or 47-bit interrupted F=1 write preserves a pending retry notification. A 40-clock F=0 poll shifts out the status word and leaves the notification set for the next 32-clock read. The MISO word comes from the previous CS release. A drop during or coincident with acknowledgement remains visible in the next word.

   At the maximum SCK rate each half-period spans two core clocks. The host samples MISO on physical rising SCK edges. The transmitter prepares the following bit while synchronized SCK is high. The falling edge of the reference clock samples the first SCK synchronizer stage and the resulting level selects the prepared bit at the pad. The receive path retimes that level on the rising reference edge for the existing write and acknowledgement decoder. Both paths use the same free-running reference clock.

3. **Negative controls (live, source-level).** `-DH03_MUTATE_DRAIN_UNTIL_EMPTY` restores the pre-#350 schedule and `-DH08_MUTATE_OVF_RESET_ONLY` the reset-only flag; both builds must fail the new assertions and their failing assertion and trace are retained as evidence.

4. **Budget reconciliation (`spec/core-contract-v1.json`, `tools/h03_budget_check.py`, `docs/CONTRACT-CORE-v1.md`).** The reachable per-frame note-on pops are the commit set: **85** at 12.288 MHz and **168** at 24.576 MHz (DR-0015's 98 / 194 priced the removed mid-pop replenishment). Worst-case planning totals become **31,437 / 16,384** clocks (margin −15,053) and **50,113 / 32,768** (margin −17,345): **FAIL at both clocks**, as before. The costliest 168-entry set is all note-ons (a controller pop costs 32 clk against 224), so the mixed `carry_cc123_337` frame (167 note-ons + CC123 = 37,440 event clocks) is now a second, cheaper witness. The paper conservation bound collapses to the commit set (168 / 85) because a frame no longer admits anything into its own application. Under consecutive translated host frames the previous frame supplies 83 or 167 note-offs. Their demands are 16,381 or 20,497 clocks (margins +3 and +12,271). The direct supplied-host verdict stays NO_VERDICT.

5. **Coverage, reported separately.** Exercised 24.576 MHz SPI probes: **PASS** on 13 cases, commit boundary **PASS** on every recorded frame, negative control detected **PASS**. Exercised RTL deadline: `OVERRUN = 0` on every run (peak 7,588 busy clocks of 32,768). All-input RTL deadline: **NO_VERDICT** at both clocks. 12.288 MHz RTL execution: **NOT_RUN**. H08: clear-on-read lifecycle **PASS** on `inj-ovf` and `inj-ovf-combined`, reset-only control detected **PASS**. Per-case matrix and injection coverage is recorded in `results/h08/summary.json`. Skipped cases report **NOT_RUN**.

6. **Core refreeze.** Only evidence naming this source revision can establish agreement. The H10 runs, cone LEC, mapped census and H07 synthesis report remain STALE for this core. Current functional coverage is reported separately in the PR resolution and the pinned functional report.

## Consequences

- **Enables:** the published latency guarantee (sample 0 of frame *N+1* is the first affected sample for an event received in frame *N*) and the published host error-recovery contract (read `OVERFLOW`, retry the dropped write) on the RTL itself; the DR-0008 / item 6 bindings (#336, #264) can cite a contract whose two interface rules are met rather than recorded as FAILs.
- **Forbids:** re-introducing a drain-until-empty or reset-only schedule without a new decision record; reading a 194-strike or 337-event frame as reachable (the commit set bounds a frame at 168 applications); treating the `dir-base` re-render as a re-run of the H07 battery; and citing any `f33cecbd`-produced artifact as evidence about the current core.
- **Behavioral change for hosts:** a sustained burst of 169 SEC=0 writes per frame now loses (explicitly, with `OVERFLOW`) the writes that arrive while the queue is still full — the host retries them; the 168-write frame is unaffected. The consuming read is defined in Decision 2.
- **Costs:** the core hash moved, so each verification lane needs current-pin evidence before its result can be cited for DR-0016; the LEC/census need a ≥ 12 GB synthesis host (issue #103's standing blocker).
- **STALE when this changes:** any edit to the commit-set capture, the pop condition, or the status-read/consume terms re-opens both conformance entries and requires re-running the H03 and H08 probes and their controls.

## Evidence

Probe host: Linux x86_64, Verilator `5.050 2026-07-01 rev vUNKNOWN-built20261222`, core `d26e8bad…`. H03 was reproduced with `python3 evidence/h03-event-admission/run_probe.py --check`. The H08 pin runner uses `python3 tools/h08_pin_check.py --cases dir-base --skip-long-inj` for the focused matrix and injection coverage.

| Core source | SHA-256 | Purpose |
|---|---|---|
| `rtl/dx7_core.v` | `d26e8bad3efbb493e3494e15e86cf33492c75b478336f51cb62b68d132802876` | Frame scheduler and SPI interface |
| `rtl/alg_router.v` | `dda373aa918c0d6b5248b27902b8a127143daea28e69b7b63739779a7b2c467d` | Algorithm router |
| `rtl/env_unit.v` | `d91090cd473a4764179b87331b028dc2622e7677145e7519200fffca91f2aa28` | Envelope unit |

| Probe or artifact | SHA-256 | Purpose |
|---|---|---|
| `rtl/tb_synth_top.v` | `82d2b32752a66d56816f262f464513b317f98b6b4326d358f82169c5b4b928bb` | `G` / `U` / `K` directives, `snap` / `ovfrej` / `evpop` status trace |
| `evidence/h03-event-admission/tb_event_admission.sv` | `fe0c72fc4365f014ceaf4d9f8544ac4ebf82fda51e245961734df35f4314d30f` | commit-boundary invariants, `tick_edge` dual-core witness, retry trace |
| `evidence/h03-event-admission/run_probe.py` | `8d04ce2aa1cbee36a64d65aed983abe9eaca39d17427c59101060aab62915179` | 13 cases + control build/run, `--check` compares controls too |
| `evidence/h03-event-admission/results.json` | `b1de961348fb3c5dc03364aca23d231e2105dc04f0e3492b0bb5ba57c7566c4e` | per-frame `budget` / `carry_admits` / `pops_early` / `rp_lost`, `edge`, `retry`, `negative_controls` |
| `tools/h08_pin_check.py` | `c5dc4c27c876bf9fd529d7255a7756ed36319d83a4eb33a3848b69ace64ec875` | `ovf` lifecycle, `ovf-combined`, reset-only control, carry-over of non-re-run cases |
| `results/h08/summary.json` | `99b05e458be34ff9e4d3b14bac65e70a0b82a9d307fe4ee9c7e6d97e000b8ef8` | qread maps, traces, core SHA and per-matrix-case freshness |

**H03 probe (24.576 MHz, `OVERRUN = 0` everywhere).**

| Case | Frame 4 (or the edge frame): `evq_open` / admits / rej | commit set = pops | `evq_close` | busy clks | sticky `OVERFLOW` |
|---|---:|---:|---:|---:|---:|
| `burst_100_sustained`, `burst_168_sustained`, `burst_100_reset_patch` | unchanged from DR-0015 | 100 / 168 / 100 | 0 | 5,813 / 7,581 / 2,384 | 0 |
| `burst_169_sustained` | 168 / 0 / 0 (rejection in frame 3) | 168 | 0 | 7,581 | 1 |
| `phase_max_170` | 168 / 1 / 0 | 168 (frame 5: 1) | 1 | 7,581 | 0 |
| `skid_straddle_169` | frame 3: 1 / 169 / 0 | frame 3: 1, frame 4: 168 | 168 → 0 | 7,581 | 0 |
| `sim_pop_reject_170` | 168 / 2 / 1 (`sim_pop_rej = 1`) | 168 (frame 5: 2; retry popped once at frame 5 off 27) | 2 | 7,581 | 1 |
| `carry_replenish_337` | 168 / 168 / 1 | **168** (was 194) | 168 (frame 5: 168) | 7,581 | 1 |
| `carry_cc123_337` | 168 / 168 / 1 | 167 + CC123 (was 194 + CC123) | 168 | 7,588 | 1 |

| Directed case | Wire receipt | Skid push | EVQ admission | Pop | First changed sample |
|---|---|---|---|---|---|
| Before tick | 3/32766 | 3/32767 | 4/0 | 4/1 | frame 4, sample 0 |
| On tick | 3/32767 | 4/0 | 4/1 | 4/2 | frame 4, sample 0 |
| After tick | 4/0 | 4/1 | 4/2 | 5/1 | frame 5, sample 0 |
| During drain | 4/492 | 4/493 | 4/494 | 5/1 | frame 5, sample 0 |

**H03 negative control (`-DH03_MUTATE_DRAIN_UNTIL_EMPTY`, same vectors):** `carry_replenish_337` → `%Fatal … DEC-014 commit boundary violated: 26 pop(s) in frame 4 applied events admitted in frame 4 (drain-until-empty schedule; commit set 168, pops 194)`; `sim_pop_reject_170` → `2 pop(s) … pops 170`; `tick_edge_drain` → `1 pop(s) … pops 169`, trace `EV admit frame=4 off=494 … EV pop frame=4 off=4369` (applied one frame early). All three fail as required.

**H08 `inj-ovf` qread map** (`Q` = 32-clock status read; words are `{0xD7,1,OVERRUN,QUEUE,OVERFLOW,FRESH,FRAME}`): `[0]` `0x00000000` canary, `[1]` `0xd7110000` fresh, `[2]` **`0xd7120001` OVERFLOW=1** (write `00/00006464` rejected at `evq_cnt = 168`), `[3]` **`0xd7100001` OVERFLOW=0** (consumed at read [2]'s end), `[4]`/`[5]` `0` after the retry (`evpop 00 00006464 3`, exactly once), `[6]` **`0xd7160004` = 1** (second drop), `[7]` `0`, `[8]` `0xd7100004` (the read whose consume the `K` drop lands on), `[9]` **`0xd7120004` = 1** (coincident drop visible next), `[10]` `0`, `[11]` `0x00000000` post-reset canary, `[12]` `0xd7110000` FRESH=1 / OVERFLOW=0. Snapshot trace: 3 consume snapshots (`ovf_before 1 → ovf_nxt 0`, `st_read 1`, `ovf_set 0`), 2 set snapshots on write transactions, 1 coincident `st_read 1 / ovf_set 1 / 0 → 1`. A 40-clock F=0 poll before read [2] shifts out the same OVERFLOW=1 word and retains the flag at CS release (`bit_cnt 40 / st_read 0 / 1 → 1`). An independent Icarus control admitted a 40-clock acknowledgement alongside the legal 32-clock one. The 40-clock release then produced `st_read 1 / 1 → 0` and the next 32-clock read returned `0xd7100001`, failing the retention assertion. **Control** `-DH08_MUTATE_OVF_RESET_ONLY`: qread `[3] = 0xd7120001` (still set) — the clear-on-read assertion fails as required.

**H08 `dir-base`** matched all 72,319 samples across the pin bench, flat bench and committed golden on core `d26e8bad…`. The focused H08 run records five PASS and thirteen NOT_RUN.

**H08 `inj-ovf-combined`:** `uread 0xd7140001` (stale word, OVERFLOW=0) for the write rejected inside the window, then qread `[2] = 0xd7120001` (the drop survived that consume), `[3] = 0xd7100001`. A second combined transfer with a pre-existing drop returned `0xd7160001` during the write and zero during its trailing acknowledgement.

**Functional evidence.** The clean Icarus report on core `d26e8bad…`
records **PASS** across 23 selected windows (85,952 bit-exact sample
comparisons). Its SHA-256 is `b22f0264f1b9fd2cf35ef627defc9c3d33304062f01493c9f53a9e6ca1f9aa0d`.
The eleven ungraded dev cases remain **NOT_RUN**, and `stress-burst`
compares only silence. Both four-state controls on `stress-sum16` detect
the intended sample divergence on the same core. The glitch first diverged
at index 849 (expected 23300, actual 23316), and the sum-order control at
index 397 (expected 2, actual 1024). For provenance and coverage, inspect
`rtl_sha256`, `cases` and `not_graded` in
`evidence/t1-functional/report.json` and the independent registered check
and control outputs in `evidence/capabilities/rtl-exact.json`. The report
and controls at commit `abdb6e9` remain historical evidence for core
`72a46628…`. A source-hash mismatch makes the corresponding result STALE.

Reproduce the graded windows and controls with the pinned Icarus 13.0,
cocotb 2.1.0 and klt 0.8.0 environment:

```sh
python3 tools/functional_verification.py
python3 tools/functional_verification.py --control H07_MUTATE_GLITCH
python3 tools/functional_verification.py --control H07_MUTATE_SUM_ORDER
```

The current H07 Verilator stress report records four passing cases. The
full two-run H07 battery remains STALE. Eleven dev cases remain ungraded
in the Icarus lane.
