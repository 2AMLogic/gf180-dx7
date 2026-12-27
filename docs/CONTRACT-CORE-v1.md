# CONTRACT-CORE-v1 — core interface and per-frame schedule contract (H03)

- **Issue:** [#25](https://github.com/2AMLogic/gf180-dx7/issues/25) · amended by
  [#339](https://github.com/2AMLogic/gf180-dx7/issues/339) and
  [#350](https://github.com/2AMLogic/gf180-dx7/issues/350) · epic #2 · planning ID H03
- **Frozen:** 2026-09-20 · **Amended:** 2026-12-27 · **Status:** see
  [DR-0008](decision-records/0008-core-schedule-contract.md),
  [DR-0015](decision-records/0015-h03-admission-budget-reconciliation.md) and
  [DR-0016](decision-records/0016-next-frame-commits-and-clear-on-read-overflow.md)
- **Machine-readable companion:**
  [`spec/core-contract-v1.json`](../spec/core-contract-v1.json) — kept in
  lockstep by `tests/test_h03_contract.py` and recomputed by
  `tools/h03_budget_check.py`; item 6 view regenerated into
  [`spec/core-contract-v1.signoff.json`](../spec/core-contract-v1.signoff.json)
  by `tools/gen_item6_view.py`.
- **Inputs:** N08 frozen release (`reference/release/`, bundle `81bcc43c…`);
  H01 operator probe (1 clk/eval measured, `evidence/h01-operator-probe/`);
  H02 storage probe (38,781 mapped flops, 2R+1W port structure,
  `evidence/h02-storage-probe/`); N01 §6/§7 schedule and storage facts; N03
  envelope cadence facts; D01 clock/board constraints; D00 decisions
  (`docs/DECISIONS-v1.md`); as-built SPI/skid/event-queue/allocator RTL
  (`rtl/dx7_core.v`, `d26e8bad3efb…`), supplied host (`src/gf180_dx7/host.py`,
  `4e7457a8…`), and SPI admission probe (`evidence/h03-event-admission/`).
- **Claim boundary:** planning verdicts, STALE dispositions, and measured RTL
  probe coverage are reported separately. All-input RTL deadline has
  **NO_VERDICT**, 12.288 MHz RTL execution is **NOT_RUN**, and no
  synthesis/timing/fit claim (H10/H11), original-DX7 fidelity claim, or
  audibility claim is made or implied (plan §7, DEC-001, DEC-013, DEC-024).

---

## HEADLINE FINDING (reconciled worst-case planning verdict, DR-0015 / DR-0016)

> **12.288 MHz does NOT close the planning budget.** The 85-strike commit-set
> witness costs 31,436 clocks with 84 drains and one reserved patch commit
> against 16,384 available (margin −15,052). Reserving 85 drains costs 31,437
> clocks. The historical 16/16/16 vector exceeds the budget by 877 clocks
> with arbitrary-phase drain, or 876 with whole-period drain.
>
> **24.576 MHz remains the design point. All-admissible raw-wire planning is
> FAIL.** Since DR-0016 a frame applies exactly its commit set (the 168-entry
> event queue's occupancy at the tick); the costliest set, 168 occupied
> strikes, costs 37,632 event clocks alone, exceeding the 32,768-clock
> window. With all H03 rows and a reserved patch commit the demand is 50,113
> (margin −17,345). The exhaustive all-input WCET is NO_VERDICT at both
> clocks. The historical 16/16/16 vector fits at 24.576 MHz (+15,423).
>
> The idle-frame arithmetic (12,333 clocks at arbitrary phase / 12,332
> whole-period = 75.27%) would "close" 12.288 MHz only by dropping the event
> rows — the forbidden average-case argument issue #25's negative control
> rejects. Polyphony (16 voices, DEC-003), six operators (DEC-002), and 48 kHz
> (DEC-009) remain fixed. Measured RTL probes on `rtl/dx7_core.v` at 24.576 MHz
> observe `OVERRUN = 0` across all 13 exercised boundary/burst cases (peak
> 7,588 busy clocks on the mixed CC123 frame), while the all-input RTL deadline
> remains **NO_VERDICT** and ss-corner physical timing closure belongs to H10
> (deferred under DR-0013).

---

## 0. Scope, evidence rules, change control

This contract fixes, for H04–H08 RTL and U04 host work:

1. the **per-frame worst-case budget** (§2) — every consumer, line by line,
   reconciled with arbitrary-phase SPI completions, queue carry-over, and
   separate raw-wire vs supplied-host pricing (DR-0015);
2. the **storage port schedule** (§3) — how 2R+1W per eval slot resolves the
   H02 conflicts;
3. the **interface contract** (§4) — patch load/commit, events, skid + event
   queue and overflow, backpressure/status, reset/boot, latency, trace;
4. the **module boundaries** for RTL (§5), each with clocking, reset,
   handshake, and its conformance oracle;
5. the **STALE rules and §6 evidence disposition** (§6).

Evidence rules: costs are labeled `measured` (an artifact in this repo
establishes them), `structural` (a count fixed by frame/polyphony/link
arithmetic or a one-register-write operation), or `derived_estimate` (an
upper-bound arithmetic estimate with its basis cited; H04–H06 must measure
them and re-run the budget tool). Worst case never average: planning requires
every admissible frame to close; where a reachable wire witness exceeds the
frame under the H03 unit costs, planning reports **FAIL** — never **PASS**
(issues #25, #339; AGENTS.md).

Change control is §6 (STALE rules). Nothing in this contract weakens a
product goal: 16-note polyphony (DEC-003), all 32 algorithms (DEC-002),
48 kHz (DEC-009), dry mono I2S (DEC-008/DEC-012) are premises, not knobs.
Any change to queue depth, admission, latency, host protocol, or overflow
semantics requires operator escalation.

## 1. Frame and clock targets

Frozen by NUM-002 and DEC-009: 48,000 samples/s in 64-sample frames =
**750 frames/s**; 16 notes × 6 operators = 96 operator evaluations per
sample = **6,144 operator evaluations per frame** =
**4,608,000 operator evaluations/s**.

| Clock | clk/sample | clk/frame | op-loop floor share | all-in clk/eval | planning disposition (§2) |
|---|---:|---:|---:|---:|---|
| 12.288 MHz (fallback) | 256 | 16,384 | 6,144/16,384 = 37.5% | 2.667 | **FAIL** 16/16/16 and raw wire. Direct supplied host **NO_VERDICT** |
| 24.576 MHz (**design point**) | 512 | 32,768 | 6,144/32,768 = 18.75% | 5.333 | **FAIL** all-admissible raw wire. **PASS** 16/16/16. Direct supplied host **NO_VERDICT** |

The op-loop-only minimum clock is 4.608 MHz (1 clk/eval measured by H01).
24.576 MHz remains the selected design point (DR-0008); no physical timing
claim is made for either clock (H10 / DR-0013).

## 2. Per-frame worst-case budget (reconciled, DR-0015)

### 2.1 Arbitrary-phase SPI completion and drain bound

Each 48-bit SPI write at `SCK <= f_core/4` occupies `48 × 4 = 192` core clocks
plus a `2`-clock `CS_N` high gap = **194 core clocks** minimum spacing. For a
half-open frame `[0, W)` (where a completion at offset `W` belongs to the next
frame `[W, 2W)`), a transaction already in flight across the opening boundary
can complete at offset `0`, followed by completions at `194, 388, ..., 194 ×
floor((W − 1) / 194)`. The maximum number of SPI completions (and likewise
1-write/clk skid drains `skid_pop`) in `[0, W)` is therefore:

`C_max(W) = 1 + floor((W − 1) / 194)` → **85** for `W = 16,384` (`84 × 194 = 16,296 < 16,384 ≤ 16,490`) and **169** for `W = 32,768` (`168 × 194 = 32,592 < 32,768 ≤ 32,786`).

The original H03 floor divisions (`84` and `168`) counted whole periods only
and undercounted arbitrary-phase traffic by 1 completion per frame.

### 2.2 Skid stage, 168-entry event queue, carry-over, and allocator states

In `rtl/dx7_core.v`:
- **Skid FIFO (`skid[0:7]`):** `skid_push` (`wr_wr`) fires one clock after the
  48th synchronized `sck_rise`; `skid_pop = (skid_cnt != 0)` drains 1 write/clk
  into `SEC=1` shadow registers or the `SEC=0` event queue (`evq`). At `>= 194`
  clocks/write, `skid_cnt <= 1` on every reachable cycle (`skid_full` is
  unreachable; `skid_rej = 0`), carrying at most **1** write in flight across a
  frame boundary (`skid_push` at offset `W − 1` drains at offset `0` of the next
  frame).
- **Event queue (`evq[0:167]`, `EVQ_DEPTH = 168`):** `SEC=0` drains are admitted
  when `evq_cnt < 168`. When `evq_cnt == 168` (`evq_full == 1`), a `SEC=0` drain
  sets sticky `st_overflow <= 1` and is **rejected at `evq` even on a
  simultaneous `wc_pop_fire`** (`dx7_core.v:1445,1566,1580`), while that cycle's
  pop decrements `evq_cnt` to `167` and frees space for *later* cycles.
- **Commit-set pop loop (`F_EVPOP`, DR-0016) and occupied allocator:** `F_COMMIT`
  runs at offset `0` (`SEC=1, A=0x42` bypasses `evq`, so `shd_commit = 1` can
  coincide with `evq_open = 168`) and captures the frame's **commit set**:
  `evq_pop_budget` includes the occupancy after that cycle's drain and an
  admissible SEC=0 write received on the tick. Receipt is the synchronized
  rising edge that samples bit 48. A before-tick completion drains at offset
  0. An on-tick completion drains at offset 1 and, if it is the only entry,
  pops at offset 2. A completion after the tick waits for the next
  frame tick, and `evq_rp` never advances without an applying pop. With all
  16 voices occupied and sounding,
  each raw `EA_NOTEON` enters `F_ALLOC` (`!free_found`, `match_found ||
  steal_found`, `kind = 1`) and completes a strike in **26 core clocks** (under
  a completely silent patch where `sounding == 0 && in_rel == 0`, `F_ALLOC`
  exits in 2 clocks with 0 strikes). Because nothing received after the tick
  is popped in the same frame, the pops in a frame are exactly its commit
  set, bounded by `EVQ_DEPTH = 168` and, from a non-overrunning prior frame,
  by that frame's admissions (`85` at 12.288 MHz). The 26-clock strike
  derivation applies to the all-note-on sequences below.

| Clock (`W`) | Frame `N−1` (`evq_open` → admits → pops → `evq_close`) | Frame `N` `skid_open` / `evq_open` | Frame `N` completions / `evq` admits / `evq` rej | Frame `N` commit set = pops (`note_on` / `note_off` / `ctrl`) | Frame `N` `evq_close` / `skid_close` |
|---|---|---|---:|---:|---:|
| 12.288 MHz (`16,384`, clean prior) | `0 → 85 → 0 → 85` | `0 / 85` | `84 / 84 / 0` | **`85` (`85 / 0 / 0`)** | `84 / 0` |
| 24.576 MHz (`32,768`, clean prior) | `0 → 168 → 0 → 168` | `0 / 168` | `169 / 168 / 1` | **`168` (`168 / 0 / 0`)** | `168 / 0` |

At 12.288 MHz, start the wire completions at offset 1 and space them 194 clocks
apart. The first frame receives 85 (offsets 1 through 16,297) and the second
receives 84 (107 through 16,209). In each frame the last arrival reaches the EVQ two clocks later,
well before the boundary. The two frames together fit at most
`1 + floor(32,767 / 194) = 169` completions.

The 24.576 MHz row is the measured `carry_replenish_337` frame 4: the
opening 168 entries are the whole commit set, the 169 same-frame arrivals
are admitted only as pops free slots, and the 169th meets the refilled
queue and is **rejected at `evq_full`** (DR-0015, `OVERFLOW` set) — nothing
accepted in frame 4 is applied in frame 4. (Before #350 the drain-until-empty
loop popped `194` = `168 + 26` same-frame arrivals one frame early; that
schedule is retained only as the `-DH03_MUTATE_DRAIN_UNTIL_EMPTY` negative
control.) In the mixed `carry_cc123_337` run only the first write is CC123
(all notes off): frame 4 spends its set of 167 strikes + one controller
(`37,440` event clocks, below the 168-strike set), rejects the 169th arrival
and closes with 168; frame 5 applies those 168. Both carry runs record zero
patch commits in frame 4.

**Paper conservation bound (DR-0016):** the commit set is the occupancy at
the tick, so without any assumption about the RTL's 26-clock strike time a
frame applies at most **`168`** queued note-ons at 24.576 MHz (`50,113`
clocks with reserves, margin **`−17,345`**) and at most **`85`** from a
clean prior frame at 12.288 MHz (`31,437` clocks, margin **`−15,053`**; a
full `evq` is unreachable there under compliant SCK). The pre-#350
`168 + 169 = 337` bound assumed mid-frame replenishment and is superseded.

### 2.3 Planning rows for the raw-wire witnesses

| # | Consumer | Unit clk (class) | × Count | Clk/frame | Basis |
|---:|---|---|---:|---:|---|
| 1 | Operator evals (`op_evals`) | 1 (`measured`, H01) | 6,144 | **6,144** | H01 probe: sustained 1 eval/clk, 4,794/4,794 bit-exact |
| 2 | Operator-envelope steps (`env_steps`) | 24 (`derived_estimate`) | 96 | **2,304** | one step per op per frame incl. advance (NUM-005) |
| 3 | Frequency updates (`freq_updates`) | 8 (`derived_estimate`) | 96 | **768** | 1025-entry interpolated Freqlut per op (NUM-003) |
| 4 | Pitch-EG steps (`pitch_eg_steps`) | 12 (`derived_estimate`) | 16 | **192** | one per note per frame (NUM-008) |
| 5 | LFO `getsample` + `getdelay` (`lfo_frame`) | 100 (`derived_estimate`) | 1 | **100** | once per frame, shared per timbre (NUM-007) |
| 6 | Pitch-mod application (`pitch_mod_application`) | 8 (`derived_estimate`) | 16 | **128** | log-domain add, all notes |
| 7 | Amp-mod application (`amp_mod_application`) | 4 (`derived_estimate`) | 96 | **384** | per-op gain modification once per frame |
| 8 | Control-tail state commits (`control_tail_commits`) | 1 (`structural`) | 112 | **112** | 96 env + 16 pitch-EG register writes |
| 9 | Note-on application (`note_on_application`) | 224 (`derived_estimate`) | 85 @12.288 / 168 @24.576 | **19,040 / 37,632** | the frame's commit set, bounded by the 168-entry `evq` and the prior frame's 85 admissions (§2.2, DR-0016) |
| 10 | Note-off application (`note_off_application`) | 48 (`derived_estimate`) | 0 | **0** | Both selected witnesses contain zero note-offs. |
| 11 | Controller events (`controller_events`) | 32 (`derived_estimate`) | 0 | **0** | a controller pop costs less than a note-on, so the costliest 168-entry set is all note-ons; the mixed frame is a second witness |
| 12 | Patch-commit bookkeeping (`patch_commit`) | 64 (`derived_estimate`) | 1 | **64** | atomic generation swap (`SEC=1` `0x42` bypasses `evq`, DEC-019) |
| 13 | Per-note convert + mix (`mix_convert`) | 2 (`derived_estimate`) | 1,024 | **2,048** | 16 notes × 64 samples, serialized (NUM-010) |
| 14 | I2S sample loads (`i2s_loads`) | 1 (`structural`) | 64 | **64** | one registered load per sample |
| 15 | SPI write-queue drain (`write_queue_drain`) | 1 (`structural`) | 85 @12.288 / 169 @24.576 | **85 / 169** | `1 + floor((W − 1) / 194)` arbitrary-phase half-open bound (§2.1) |
| 16 | Frame controller overhead (`frame_controller_overhead`) | 4 (`structural`) | 1 | **4** | 1 tick + 3-stage H01 latency, once per frame |
| | **Total including one reserved commit and maximum drains** | | | **31,437 @12.288 / 50,113 @24.576** | |

### 2.4 Separate pricing: raw wire witnesses, supplied host (`host.py`), and 16/16/16 regression

The supplied host (`src/gf180_dx7/host.py`) reserves `STATUS_POLL_WINDOWS = 1`
out of `floor(W / 194)` (`write_cap = 83` @12.288 MHz, `167` @24.576 MHz) and
emits **8** writes per note-on (`1` velocity + `6` detune deltas + `1` command =
`28` planning clk/write) and **1** write per note-off (`48` clk/write) or
controller (`32` clk/write), giving **160** writes (`161` windows incl. poll)
for the historical 16/16/16 vector.

The host figures below assume translation of U04 commands into RTL writes
with the same transaction counts. U04 serializes note-off 60 as
`00000002003c` and the status poll as `800000000000`. The RTL accepts a
write when bit 47 is set and selects note-off by address 1. On the RTL the
host note-off word therefore produces no write, and the poll has the note-on
address. The 83/167 pops assume translated, unmatched RTL note-offs with
17-clock service. Direct supplied-host timing has **NO_VERDICT** at both clocks.

| Workload / witness | Clock | Frame clocks | Demand | Utilization | Signed margin | Planning verdict |
|---|---|---:|---:|---:|---:|---|
| Historical 16/16/16 (original 84-drain, 48 raw writes) | 12.288 MHz | 16,384 | 17,260 | 105.35% | **−876** | **FAIL** |
| Historical 16/16/16 (arbitrary-phase 85-drain, 48 raw writes; host 160 > 83 refused) | 12.288 MHz | 16,384 | 17,261 | 105.35% | **−877** | **FAIL** |
| Historical 16/16/16 (original 168-drain, 48 raw / 160 host writes) | 24.576 MHz | 32,768 | 17,344 | 52.93% | **+15,424** | **PASS** (vector only) |
| Historical 16/16/16 (arbitrary-phase 169-drain, 48 raw / 160 host writes) | 24.576 MHz | 32,768 | 17,345 | 52.93% | **+15,423** | **PASS** (vector only) |
| Translated host single-frame note-on mix (`10` on + `3` off = `83` writes) | 12.288 MHz | 16,384 | 14,781 | 90.22% | +1,603 | single-frame subset |
| Translated host single-frame max (`83` note-offs = `83` writes) | 12.288 MHz | 16,384 | 16,381 | 99.98% | +3 | single-frame subset |
| Translated host note-off carry scenario (`83` note-offs, `evq_close = 83`) | 12.288 MHz | 16,384 | 16,381 | 99.98% | **+3** | **PASS** (translated scenario) |
| Translated host single-frame note-on mix (`20` on + `7` off = `167` writes) | 24.576 MHz | 32,768 | 17,297 | 52.79% | +15,471 | **PASS** (translated scenario) |
| Translated host single-frame max (`167` note-offs = `167` writes) | 24.576 MHz | 32,768 | 20,497 | 62.55% | +12,271 | **PASS** (translated scenario) |
| Translated host note-off carry scenario (`167` note-offs, `evq_close = 167`) | 24.576 MHz | 32,768 | 20,497 | 62.55% | **+12,271** | **PASS** (translated scenario) |
| EE 100 raw note-ons + original non-event rows (`17,344 − 4,864 + 100 × 224`) | 24.576 MHz | 32,768 | 34,880 | 106.45% | **−2,112** | **FAIL** |
| Probe Frame 4 isolated 100 raw note-ons (`0` drains, `0` commit) | 24.576 MHz | 32,768 | 34,648 | 105.74% | **−1,880** | **FAIL** |
| Probe Frame 4 isolated 168 raw note-ons (`0` drains, `0` commit) | 24.576 MHz | 32,768 | 49,880 | 152.22% | **−17,112** | **FAIL** |
| Raw wire commit-set witness (`85` / `168` note-ons + reserved commit + witness drains) | 12.288 / 24.576 | 16,384 / 32,768 | 31,436 / 50,113 | 191.87% / 152.93% | **−15,052 / −17,345** | **FAIL** |
| Raw wire paper conservation bound = commit set (`85` clean / `168` note-ons, no strike-time assumption) | 12.288 / 24.576 | 16,384 / 32,768 | 31,437 / 50,113 | 191.88% / 152.93% | **−15,053 / −17,345** | **FAIL** |
| Mixed CC123 frame 4 (167 strikes, 1 controller, 169 drains, 0 commits) | 24.576 MHz | 32,768 | 49,857 | 152.12% | **−17,089** | **FAIL** |
| Mixed CC123 frame with the §2.3 patch-commit reserve | 24.576 MHz | 32,768 | 49,921 | 152.32% | **−17,153** | **FAIL** |

**Family calibration (issue #25 acceptance):** the sibling parasynth monosynth
spends ~154/256 clk/frame (~60%) *on average* for one paraphonic voice + drums,
and its ladder filter measures 24 cycles/channel (8 channels = 192/256 = 75%,
practical ceiling datapoint) — quoted from D01 §2 as family calibration only,
never transferred as a budget.

## 3. Storage port schedule (H02 integration)

Structure (H02 verdict): **flop banks** — 96 operator banks × 325 bits +
16 note banks × 446 bits = 38,336 replicated runtime bits (N01 §6 rev 1.1),
plus the patch-shared store (§4.1). H02 measured the full image at 38,781
mapped flops / 4.115 mm² all-in on the probe structure; fit belongs to H10
(deferred under DR-0013).

Per eval slot the schedule needs **2R + 1W**: one 325-bit operator-bank read
and one 446-bit note-bank read (parallel), and one staged write. Conflict
resolutions:

1. **Same-slot read-modify-write (feedback history)** — resolved by **staged
   delayed writeback** (96-slot interleaving; note-bank writes in disjoint
   slots).
2. **1RW SRAM macros cannot serve 2R+1W per eval cycle** — resolved by the
   flop verdict (H02 §4.2/§5).
3. **Eval-read vs env-write** — **slot disjointness**: eval pass owns read
   ports during eval slots; control-tail writes (96 env + 16 pitch-EG) and
   event commits run in disjoint windows.
4. **No same-cycle dual write** — even at 168 strikes × 7 bank writes = 1,176
   event writes, `6,144 + 1,024 + 112 + 1,176 = 8,456` writes (7,328 on the
   historical 48-event vector) stay well below 16,384 / 32,768 available slots;
   this write count covers the all-note-on witness.

## 4. Interface contract

### 4.1 Patch load/commit (atomic; held notes keep the old patch)

Patch bytes arrive as SPI register writes (page SEC = 1) into a **shadow
image**, continuously drained at 1 write/clk — never live, and bypassing the
`SEC=0` event queue (`evq`). The commit is **atomic at a 64-sample frame
boundary** (DEC-019): the shadow swaps into the committed patch image (4-entry
ring in the contract; declared >3-commits bound recorded for owner ruling per
DEC-019). A full load (≤216 writes) absorbs across ≤2 frames at 24.576 MHz
(≤169 completions/frame).

### 4.2 Events: application timing, skid + event queue, overflow

Transport: **SPI slave**, 48-bit frames `{F, 6'b0, SEC, A[7:0], D[31:0]}`
adapted from gf180-parasynth `rtl-sketch/spi_ctl.v` (DR-0007; Apache-2.0,
provenance + requalification per DR-0002). **SCK ≤ f_core/4**: 6.144 MHz at
24.576 MHz, 3.072 MHz at 12.288 MHz.

- **Application timing (DEC-014, NUM-011).** An event received in frame *N*
  must first affect sample 0 of frame *N+1*, as specified in §4.5.
  **RTL conformance PASS (DR-0016, #350).** The frame's commit set is the
  EVQ occupancy at the end of `F_COMMIT` plus an admissible SEC=0 write
  whose synchronized 48th SCK edge occurred on the tick. That last write
  reaches skid at offset 0 and EVQ at offset 1;
  `F_EVPOP` applies exactly that set. Frame 4 of `carry_replenish_337` now
  pops its 168 opening entries and applies none of the 169 same-frame
  arrivals; four `tick_edge` probes (completion one clock before / on / one
  clock after `frame_tick`, and during the drain of a full set) place the
  first differing compute sample — against a control core without the event
  — at sample 0 of the following frame. Control:
  `-DH03_MUTATE_DRAIN_UNTIL_EMPTY` fails the boundary assertion.
- **Two-stage buffering (`skid` + `evq`):** writes land in a **skid FIFO
  (depth 8 × 49 bits)** and drain at 1 write/clk. At `>= 194` core clocks per
  transaction, `skid_cnt <= 1` (skid overflow is unreachable at compliant SCK).
  `SEC=0` writes drain into the **168-entry event queue (`evq`, 37 bits)**.
  Because up to **169** completions can fall in `[0, 32,768)` at arbitrary
  phase (or carry over from the previous frame), a `SEC=0` write presented when
  `evq_cnt == 168` is rejected at `evq` — including on a simultaneous
  `wc_pop_fire` cycle — setting sticky `OVERFLOW` (DR-0015).
- **Overflow policy (DEC-014).** Report explicit rejection in the sticky
  `OVERFLOW` status bit, clear it on read, and have the host retry the dropped
  write. Silent drops and deferral are forbidden. **RTL conformance PASS
  (DR-0016, #350).** A status read is exactly 32 clocks with F=0 since CS
  assertion or the last complete word. In a combined 48-bit write and
  32-clock acknowledgement under one CS assertion, the host must save MISO
  on physical SCK rising edges 1–32 of the write, including at the maximum
  clock rate with two core clocks per half-period. Clocks 49–80 shift zero. CS release
  acknowledges the status captured during the write. An interrupted F=1 write or a
  40-clock F=0 poll preserves the flag. Under the F-STA-1 snapshot rule,
  the read returning 1 keeps its captured word while the next snapshot shows
  the consumed state; a drop during (or coincident with) the consuming read
  is not in that word and stays set for the next response. H08 `inj-ovf`
  reads 1 then 0 without pad reset, re-reads 1 after a second drop, applies
  a rejected write's retry exactly once, and retains the pad-reset/FRESH
  canary; `-DH08_MUTATE_OVF_RESET_ONLY` fails the clear-on-read assertion.
- **Determinism & performance controls:** every accepted event appears in the
  ordered application trace (DEC-017); note on/off, velocity, sustain
  (DEC-018), pitch bend, mod wheel, aftertouch, volume, all-sound-off
  (DEC-006), with single transpose/scaling application (DEC-023; N08
  `perf-transpose-12`).

### 4.3 Backpressure/status registers (DR-0007 pattern, adapted)

The 32-bit status word on MISO at CS_N assertion is `{0xD7, 4'h1, OVERRUN,
QUEUE, OVERFLOW, FRESH, FRAME[15:0]}`. The DR-0016 RTL loads this snapshot
at the previous CS release (F-STA-1). See §4.2 for combined transfers.

| Field | Width | Meaning |
|---|---:|---|
| MAGIC | 8 | `0xD7` |
| VERSION | 4 | `0x1` (this contract's map) |
| OVERRUN | 1 | schedule window missed (`fc_state != F_IDLE` at `frame_tick`) — sticky defect detector, must never set |
| QUEUE | 1 | skid FIFO nonempty |
| OVERFLOW | 1 | a write was rejected (`skid_full` or `evq_full`) — sticky backpressure/defect detector (DEC-014) |
| FRESH | 1 | no write accepted since reset (`reset → fresh → image` boot protocol) |
| FRAME | 16 | frame counter |

### 4.4 Reset and boot protocol

`RST_N` (pad, active low) through a **two-flop synchronizer**; synchronous
reset; frame counter and link reset by the pad only. `SOFT_RESET` clears
voice/env/phase state without touching the link, queues, or frame counter.
Boot protocol: **reset → fresh → image** (DEC-011, DEC-020, DEC-022).

### 4.5 Latency definition (measured meaning for H07/H09)

**Event-sample → I2S-out latency** = distance from an event's sample position
*p* in frame *N* to the SDATA bit of the first audio sample its commit affects.
Declared bound: **≤ 2 frames = 128 samples = 2.667 ms** worst case (`[(64 − p),
(64 − p) + 65]` samples; NUM-011).

### 4.6 Trace access

- **State observability is load-bearing** (H01/H02 pattern; strip controls stay
  live per module).
- **Block taps (optional):** read-only and **non-invasive** (TRACE-PLAN rule).
- **Conformance use:** N08 bundle traces (138 applied events) are frozen.

### 4.7 No per-sample host dependency

The core advances audio-rate phase, envelopes, routing/feedback and mixing
autonomously (DEC-010). All float-gated reference math (bend scaling, amp-mod
sensitivity — NUM-008) runs host-side at event time; the chip consumes frozen
integer results.

## 5. Module boundaries for RTL (H04–H07)

Single clock domain, no derived clocks; BCLK and LRCLK are frame-counter bits
driven as registered outputs (no CDC except two-flop-synchronized SPI pins).

**I2S TX geometry (binding; amended by issue #78, operator ruling
2026-09-26).** The as-built geometry is the contract:

| Quantity | Binding value |
|---|---|
| BCLK period | **8** `clk` (3.072 MHz = 64 fs at the 24.576 MHz design point) |
| LRCLK period | **512** `clk` (one 48 kHz frame, DEC-009) |
| Payload | **22-bit**, MSB first, frame-aligned to the LRCLK rise, carried as `{mix[21:0], 2'b00}` in the LRCLK-high half only; the LRCLK-low half is all zeros |
| Alignment | 24-bit field loads at LRCLK-rise tick (BCLK falls on that tick); each bit cell is **4 `clk`** (`s21` in `[0, 8)`, `s20..s0` in 4-`clk` cells through `[88, 92)`). Binding reader: frame-aligned 22-bit recovery reader (`rtl/tb_synth_top.v`, `docs/H08-PIN.md`; issue #118 documents stale comments in `rtl/dx7_core.v`) |

| Module | Role | Clocking / reset | Handshake | Conformance vectors (N08 ids) + controls |
|---|---|---|---|---|
| `frame_controller` | cycle counter, tick/go, window enforcement (commit → control tail → eval pass → mix → I2S), OVERRUN | core clock; pad reset | tick/go pulses; busy collection at tick | `dir-base`, `ev-sum-15`, `ev-steal-16`; OVERRUN-never-sets over N08 suite; directed late-finish injection control |
| `op_core` | shared 96-state evaluation kernel (mkiSin + phase + convert), 1 eval/clk, 3-stage | core clock; sync (pad + soft scope) | `en`/`busy`/`out_valid` in acceptance order; `ld_phase` corners | H01 4,794-vector bit-exact equivalence retained; `dir-base`, `alg4-fb7`, `alg6-fb3`, `bd-rising-env`, `osc-fixed-carrier`; MUTATE_ADDRWIDTH control live |
| `state_banks` | 96×325 b + 16×446 b flop banks, 2R+1W staged writeback | core clock; sync; all state defined at reset | combinational bank reads per slot; writeback ack | H02 readback smoke + 38,781-flop gate + strip control; `dir-base`, `ev-sum-15`, `ev-steal-16`, `ev-repeated-note` |
| `env_unit` | 96 env steps + 16 pitch-EG steps per frame (N03 semantics) | core clock; control-tail window | `tail_start`/`tail_done` | `bd-fast-release`, `bd-slow-rate3`, `bd-delayed-attack`, `bd-nonzero-final`, `ev-sustain-pedal`, `ev-retrigger`; N03 sr_multiplier ±1 control |
| `pitch_mod_unit` | Freqlut, LFO, PM/AM application; DEC-023 single application | core clock; control-tail window; LFO init per DEC-020 | `params_valid` → freq/gain committed before `go` | `ev-pitch-bend-up/down/center`, `perf-transpose-12`, `lfo-pm-sens7`, `lfo-wave1`, `lfo-wave5`, `lfo-delay99`, `ampmod-ams3`, `peg-up`, `kbd-right-c3`, `bd-coarse0/31`, `bd-detune0/14`, `bd-fine99`, `bd-rs3`, `vel-kvs7-30`, `vel-kvs0-127`, `osc-keysync0` |
| `algorithm_router` | 32 algorithms, Mark I gate (16284), feedback incl. algo 4/6 serial (+2 shift) | core clock (wiring + compares) | per-eval in/out with op pipeline | `alg-05/16/31`, `alg4-fb0/3/7`, `alg6-fb0/3/7`; N08 `broken_feedback` mutation control |
| `mixer` | per-note convert + unclamped ≥20-bit mix (NUM-010 proof) | core clock; accumulator cleared per note-sample | note accumulator in; frame mix out | `ev-sum-15` (sums past per-note rails), `ev-all-sound-off`, `ev-all-notes-off`; `voice_sum_order_swap` mutation control |
| `spi_ctl` | SPI slave, 48-bit frames, skid queue, continuous drain, status word | core clock; pins through 2-flop syncs; pad reset only | `wr_valid`/`wr_addr`/`wr_data`; previous CS_N-release status sampled on rising SCK | pin-to-acceptance + drain-order bench; event traces reproduced in order (`dir-base`, `ev-repeated-note`, `perf-transpose-12`) |
| `i2s_tx` | I2S transmitter, BCLK/LRCLK from counter bits, 1 load/sample | core clock; pad reset | sample-load handshake | decoded-wire vs model bench; H07/H09 latency measurement |

## 6. STALE rules and DR-0015 / DR-0016 evidence disposition

- **Contract change:** any change to `docs/CONTRACT-CORE-v1.md` or
  `spec/core-contract-v1.json` **after H04–H07 implementation starts**
  requires a new decision record in `docs/decision-records/` and marks the
  affected modules' RTL evidence **STALE** (status vocabulary per AGENTS.md).
- **DR-0015 STALE disposition (#339):**
  - **H07 schedule/burst completeness (`docs/H07-CORE.md` §2,
    `evidence/h07-core/results-dr0012-p{1,2}.json`,
    `evidence/h07-core/stress/manifest.json` `stress-burst`) — `STALE`:**
    `stress-burst` exercises 167 host-encoded writes under the superseded 168
    whole-period bound and does not cover 169 arbitrary-phase completions or
    194 raw-wire `EA_NOTEON` strikes. H07's **RTL-vs-frozen-model PCM
    bit-exactness** across its 34 vectors is unaffected (`rtl/dx7_core.v`
    was unchanged at `f33cecbd…`; since #350 the core is `d26e8bad3efb…` and
    H07's bit-exactness evidence is STALE pending the DR-0016 refreeze).
  - **H08 pin burst-bound citations (`docs/H08-PIN.md`, `tests/test_h08.py`) —
    `STALE`:** citations treating H03 §4.2's 168-period bound as unoverflowable
    under compliant SPI rate are STALE (a 169th `SEC=0` write into an unpopped
    168-entry `evq` sets `OVERFLOW` at `evq_full`); H08's 11-vector pin-vs-flat
    equivalence and corrupted-frame controls stand on unchanged RTL bytes.
  - **H01, H02, H04, H05, H06 slice evidence — unaffected** (`sha256` anchors
    verified; standalone slice timings remain slice bounds, not an integrated
    all-input WCET proof).
- **DR-0016 STALE disposition (#350, core `d26e8bad3efb…`):**
  - **Both DR-0015 interface conformance FAILs are closed** by the RTL change
    (`rtl/dx7_core.v` is no longer `f33cecbd…`); the H03 probe (13 runs plus
    the three drain-until-empty control runs) and the H08 `ovf` /
    `ovf-combined` injections are refreshed on the new core, with the
    `-DH08_MUTATE_OVF_RESET_ONLY` control failing as required.
  - The regenerated Icarus functional report on `d26e8bad…` records
    **PASS** for 23 selected windows (85,952 sample comparisons) and
    **NOT_RUN** for 11 ungraded cases. The clean report and the separate
    `rtl-exact` capability stamp record their source hashes and coverage.
    The refreshed H07 stress report records four passing Verilator cases
    on `d26e8bad…`. The core contract binds the full H07 report to its
    DR-0012 fingerprint with a **STALE**
    disposition for the DR-0016 fingerprint. A current H07 PASS requires
    two clean runs of all 34 cases. H07 synthesis, cone equivalence, mapped
    census and H10 synthesis evidence also remain **STALE**. See the
    capability record and the H08 summary for their separate coverage.
- **Artifact drift:** drift of any hash in `depends_on` (N08 bundle, numeric
  profile, H01/H02 evidence, H03 SPI admission probe) fails
  `tools/h03_budget_check.py` and marks every H03-derived budget STALE.
- **Clock / policy change:** changing the design point, fallback verdict, queue
  depth, admission, latency, or overflow semantics requires a new DR and
  operator sign-off.
- **Negative controls:** restoring whole-period `84/168` drain counts,
  stripping worst-burst rows, or restoring an all-mixes `PASS` at 24.576 MHz
  fails `tools/h03_budget_check.py`.

## 7. What this does NOT say

- It does NOT claim an all-input RTL deadline guarantee (`NO_VERDICT` at both
  clocks; 12.288 MHz RTL execution is `NOT_RUN`).
- No synthesis, place-and-route, timing closure, utilization, or fit claim —
  including for the 24.576 MHz design point (H10 / DR-0013).
- No claim that the H02 area finding (16-note state > quarter slot) is
  resolved.
- No original-DX7 fidelity, preset-quality, or musical-usefulness claim;
  Dexed agreement is not original-DX7 fidelity (DEC-001, DEC-024, plan §7).

## 8. Evidence and reproduction

```sh
python3 tools/h03_budget_check.py
python3 -m unittest tests.test_h03_contract -v
python3 tools/gen_item6_view.py --check
python3 evidence/h03-event-admission/run_probe.py --check
```

| Artifact | Role |
|---|---|
| `spec/core-contract-v1.json` | machine-readable contract (rows, regression, raw/host pricing, STALE disposition) |
| `spec/core-contract-v1.signoff.json` | generated signoff item 6 view (`tools/gen_item6_view.py`) |
| `docs/decision-records/0008-core-schedule-contract.md` | original adoption record and clock-target scope |
| `docs/decision-records/0015-h03-admission-budget-reconciliation.md` | §6 post-implementation admission/budget amendment |
| `docs/decision-records/0016-next-frame-commits-and-clear-on-read-overflow.md` | DEC-014 commit set and clear-on-read OVERFLOW restored in the RTL; commit-set budget and core-refreeze STALE disposition |
| `evidence/h03-event-admission/tb_event_admission.sv` + `results.json` | Verilator 5.050 SPI admission/commit-boundary probe (13 exercised 24.576 MHz runs + 3 drain-until-empty control runs) |
| `evidence/h01-operator-probe/synth_report.json` | measured 1 clk/eval anchor (sha256-pinned) |
| `evidence/h02-storage-probe/storage_synth_report.json` | measured storage/port anchor (sha256-pinned) |
| `reference/release/manifest.json` | frozen conformance oracle binding (bundle sha256-pinned) |

Statuses: budget & conservation recomputation **PASS**; all-admissible raw-wire
planning **FAIL** at 12.288 MHz and **FAIL** at 24.576 MHz; historical 16/16/16
vector **FAIL** at 12.288 MHz / **PASS** at 24.576 MHz; translated host note-off scenario
**PASS** at both clocks, with direct supplied-host
planning **NO_VERDICT** at both clocks; exercised 24.576 MHz
SPI probes **PASS** (`OVERRUN = 0`, `OVERFLOW` at `evq` stage only when hit at
occupancy 168); all-input RTL deadline **NO_VERDICT**; 12.288 MHz RTL execution
**NOT_RUN**; H07/H08 worst-burst completeness claims **STALE**.
