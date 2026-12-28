# H08 — SPI/I2S pin-level integration

> **Supersession note (2026-09-24, DR-0011; updated 2026-09-25, DR-0012):**
> the frozen core this document pins (`335599ea…`) was re-freezed to the
> single-driver merged revision `34f93d2d…` (H10, see
> `docs/decision-records/0011-*`), and again to the widened-`exp_t*`
> revision `f33cecbd…` (issue #98, see `docs/decision-records/0012-*`),
> and on 2026-12-27 to the DEC-014 commit-set / clear-on-read revision
> `d26e8bad…` (issue #350, see `docs/decision-records/0016-*`). The H08
> evidence below remains the historical record of the chassis on the
> pre-refreeze core except where marked "refreshed on #350". The
> [run summary](../results/h08/summary.json) lists which matrix cases and
> injections ran on the DR-0016 core. `tests/test_h08.py` CORE_SHA
> tracks the current pin. The ten omitted matrix cases and the
> `trunc47`, `f0` and `partial` injections retain their traces from
> commit `ec4c406a` (core `335599ea…`). Each retained row records its
> producing pin and reports NOT_RUN for this refresh.

Issue #30, branch `loom/h08-spi` (rebases onto `origin/main`; core
lineage is the H07 record, PRs #73/#75/#76 — the hash-pinned core is the
same bytes H07 benched).

## DR-0016 pin replay

Run `python3 tools/h08_pin_check.py --cases dir-base --skip-long-inj` with
Verilator 5.050. The runner stages each invocation in an empty directory.
It requires a successful exit, the bench's completion line, matching metadata
and four bytes per reported sample before comparing streams or grading a
control. A failed simulation exits nonzero and preserves the published run.

The reference point for the original decision and its probe hashes is
[DR-0016 at b2a4efa](https://github.com/2AMLogic/gf180-dx7/blob/b2a4efa641b0dfecc3196fa9cbaddda7d19cde6c/docs/decision-records/0016-next-frame-commits-and-clear-on-read-overflow.md).
The following files identify the replay at physical rising SCK edges. The
standalone poll and both phases of the combined transfer use 50% duty
cycle at the maximum SCK rate. The summary identifies every omitted run.

Run `python3 -m unittest tests.test_spi_mode0` for the four-state Icarus
13.0 replay. The standalone host captured `0xd7120001` on the first
32-clock poll after the drop and `0xd7100001` on the next. The combined
host captured `0xd7160001` during a write with OVERFLOW pending, then
zero during its trailing acknowledgement. The rejected note-on and its
single later pop both decoded to address `00`, payload `00006464`.
Restoring the reviewed shifter alone yielded `0xeb890000` on the first
poll. Restoring the reviewed address select alone yielded rejection
address `xx` and pop address `Xx`.

The pad-only phase probe checks each MISO bit 1 ns before and on the
physical SCK rising edge. It exercises standalone and combined transfers
at ten offsets across a 10 ns reference period, at both `f_core/4` and
`f_core/8`. Physical setup and hold timing on silicon remains unmeasured.

| Replay input or output | SHA-256 |
|---|---|
| `rtl/tb_synth_top.v` | `82d2b32752a66d56816f262f464513b317f98b6b4326d358f82169c5b4b928bb` |
| `tools/h08_pin_check.py` | `c5dc4c27c876bf9fd529d7255a7756ed36319d83a4eb33a3848b69ace64ec875` |
| `evidence/h08-pin/runs/inj-ovf-combined/vec.txt` | `4c9b77b2637ff8162c1c4e1b2f12d3eb30f0f00d9e5af15edfc0d9044f62a572` |
| `evidence/h08-pin/runs/inj-ovf-combined/pin.meta` | `a20ca75ac9966d99a2eced4234cfbba315881dc849e09210142e5b5024b1fd43` |
| `results/h08/summary.json` | `99b05e458be34ff9e4d3b14bac65e70a0b82a9d307fe4ee9c7e6d97e000b8ef8` |

## Scope and shape of the change

H07 delivered the six-operator engine behind a **flat** interface
(`spi_frame`/`spi_frame_v` driven directly from the bench). The core
(`rtl/dx7_core.v`, sha `335599ea…`, byte-identical to the H07-benched
commit — **no core lines changed by H08**) already contained the full pin
front-end: an SPI slave (CS/SCK/MOSI/MISO, 48-bit frame
`{F,6'b0,SEC,ADDR,DATA}`, MSB-first, latched on the 48th SCK rising edge,
one `cs_fall` → `miso_sh <= status` per transaction) and an I2S master
(BCLK/LRCLK/D). H08 therefore adds **no protocol logic of its own**: it
adds a passive two-line chassis and the pin-level verification that
proves the flat-interface conformance record of H07 survives
serialization through the real pads.

New files (all H08-owned):

| File | Role |
|---|---|
| `rtl/synth_top.v` | 9-pad chassis: `clk`/`rst` (pad reset, active-high, active from t=100 ps), SPI slave pads `cs_n`/`sck`/`mosi`/`miso`, I2S master pads `bclk`/`lrclk`/`d`. One `u_core` instance; every DUT port tied to a pad; tap, status and debug/internal ports left unconnected. |
| `rtl/tb_synth_top.v` | Pin-level bench. Drives SPI transactions with timing, decodes I2S back to the 32-bit sample stream, reports structural BCLK/LRCLK measures, and asserts live negative controls (see below). Same vector protocol as the H07 bench plus injection directives (`X` truncated frame, `V` F=0 frame, `Y` rate-violating burst, `Z` pad reset, `Q` status read). |
| `tools/h08_synth.py` | Chassis synthesis gate: yosys (0.69 + abc) over the chassis top (`synth_top`) against the named ciel `gf180mcu` 7t liberty, same script shape as `tools/h07_synth.py`, plus the `-DH07_STRIP_OBSERVABILITY` strip build as the resolution-proving negative control. Writes `evidence/h08-chassis/` (report + yosys log). No PnR, no timing closure, no fit claim (that is H10). |
| `tests/test_h08.py` | Evidence recompute (byte-level, recomputed *in the test*, not read from the summary) + live negative controls built on demand into the git-ignored `build/` tree. |
| `docs/reuse/catalog.json` | + `tools/h08_synth.py` and the re-pinned H08 report (local originals); the `synth-top-chassis` component carries the adapted `rtl/synth_top.v` hash and its requalification result. |

The H07 evidence tree (`evidence/h07-core/`) is **untouched** — the
runner only reads from it (committed vectors and goldens).

## The three claims, kept separate per repo doctrine

1. **RTL == frozen integer model (exact).** Not re-proven here; it is the
   H07 record, and H08 changes none of the hash-pinned core.
2. **Model == pinned software reference (within budget).** Not re-proven
   here; same reason. H08 pins to the H07 golden files as the reference
   record for *behavior*; batch-4 evidence shows the committed goldens
   byte-match fresh flat-bench reruns of the pinned core on all 11
   vectors (see the retracted F-H07-STALE note below for the early
   false-positive that this supersedes).
3. **Musical usefulness.** No claim. Renders are still dry.

The H08-specific acceptances and their status (final numbers in
`results/h08/summary.json`):

- **A1 — pin path reproduces flat-path behavior exactly.** For each
  committed H07 case, `pin.i32` (decoded from the three I2S pads) is
  byte-identical to `flat.i32` (H07 flat-interface tap stream) at
  `cmp` level, and run metadata agrees (sample count, overrun/overflow,
  frame counts).
- **A2 — corrupted/invalid SPI transactions are handled without partial
  commit, and the partial state is observable.** Injection suite
  (trunc47 f0 freshctl ovf partial; see below).
- **A3 — I2S frame order/format matches the contract as closely as the
  as-built core allows.** Measured, with two deviations recorded as
  findings (F-I2S-1, F-I2S-2) rather than silently absorbed.
- **A4 — underrun/overflow signaling verified.** OVERFLOW demonstrably
  sets on an explicit rejection and — since #350 / DR-0016 — clears on a
  status read (it cleared only on pad reset before); OVERRUN provably never
  sets; FRESH lifecycle verified via status readbacks.
- **A5 — live negative controls.** The bench asserts, on every run:
  BCLK toggles only on `clk` posedges with exact period 8; LRCLK period
  exactly 512 and phase-locked; `i2s_d` may only change on a `bclk`
  posedge; the per-frame decode window is exactly 24 data bits followed
  by zeros; the 22 MSB-carry bits are zero for every dumped sample
  (`w24[1:0] == 0` for the LSB padding and the duplicate-MSB pairing
  checks); truncated frames are counted against a forensic
  `frame_reg_v` latch counter and must not change the stream. Each
  control demonstrably fails when the DUT misbehaves (the D-transition
  control alone trips on a single-cycle glitch). The `trunc47` control
  also runs live in the fast lane (self-built bench, compact vector).
- **A6 — note-on latency stays inside the H03 §4.5 window `[(64-p),
  (64-p)+65]` (p = 32 → [32, 97] samples after the event).** Reported
  by carry, not re-measured: H08 changes no core logic (the event
  application timing is the H07 record), and the pin stream is
  byte-identical to the flat stream on all 11 committed vectors, so the
  first-voiced-sample index per event — the latency — is identical. The
  per-event H07 records (`evidence/h07-core/results-verilog-accept*.json`,
  `latency[].in_window = true` for every event on every case) therefore
  carry over to the pin path unmodified.
- **A7 — the synthesized chassis meets the resource target (chassis
  overhead vs the core evidenced, not estimated).** A passive pin map
  adds *zero* state and *zero* logic: `tools/h08_synth.py`
  synthesizes the chassis top with H07's pass shape (read; hierarchy;
  synth; dfflibmap; abc; stat -- liberty file sha-identical to H07's,
  `330aa943...`; but local yosys is 0.69+post vs H07's 0.57+72, so the
  numeric comparison is a cross-version bound, while the zero-addition
  property is tool-independent) and gates on (a) mapped flops above
  H02's
  38,781 floor (state present, not optimized away), (b) mapped flops
  and cell total **not exceeding** H07's core full build (138,490
  flops / 36,803 cells; any shortfall is reported as *connection-state
  pruning of the unconnected tap/status/debug outputs* — the H08 top
  exposes fewer ports than the H07 core-top build — never as overhead),
  and (c) the committed wrapper source being structurally a pin map
  (one core instance, no procedural logic, all nine pads mapped). The
  strip build (`-DH07_STRIP_OBSERVABILITY`) must collapse the flop
  count — the negative control proving this measurement has
  resolution. Mapped area/cell numbers only: **no PnR, no timing
  closure, no fit, no board claim** (H10).

  **Status on this host (2026-09-23): the yosys+abc run is NOT_RUN, not
  a pass.** The shared host was ~100x CPU-oversubscribed (load ~100 on
  10 cores, 64 users, parallel H10 wave); the job accumulated ~5.5
  CPU-minutes in ~61 wall-minutes (~9% of one core) and was still
  inside the internal `synth` pass, so the full+strip pipeline was
  infeasible in session budget and was killed to release host CPU.
  Machine-readable record with host diagnostics and the exact re-check
  command: `evidence/h08-chassis/NOT_RUN-note.json`. What IS directly
  established this session (and stands regardless of the run): (i) the
  structural no-logic wrapper check PASS with live negative controls —
  injecting a `reg` or an `always` block makes the checker FAIL (run
  and recorded in the note); (ii) the local 7t liberty file is
  sha-identical to H07's (`330aa943...`); (iii) all four RTL files are
  sha-pinned (core trio via the H07 pins, the wrapper via this PR's
  catalog pin). From (i)+(ii)+(iii) the zero-addition property follows
  as a documented inference with its warrants — never reported as a
  measured gate result. The full gate is re-checkable with one command:
  `python3 tools/h08_synth.py` (and `--from-logs` once committed logs
  exist).

  **Gate result (2026-09-23, wave-gate re-check on `repo-remote`):**
  the re-check command ran on `repo-remote-gf180-dx7`
  (i-0c0a073ffb9db41d5, m5.2xlarge, 8 vCPU) with **yosys 0.57+72
  (git sha1 fa02d71f6)** — the same build H07's committed report used,
  so no cross-version qualification survives — and the pinned 7t
  liberty (`330aa943...`, byte-identical, recorded in the report), over
  the RTL synced byte-identical by `git archive` (file sha256 verified
  on the box). `evidence/h08-chassis/synth_report.json` carries the
  full+strip Yosys logs with their sha256s. **Full build = PASS:**
  138,490 mapped flops, 36,803 mapped cells, 1,158,154.592 um² chip
  area — exactly the committed H07 core full build (0 flops culled, 0
  cells culled, 0 overhead: the pin map adds nothing, as required). The
  **strip negative control = MET**: with
  `-DH07_STRIP_OBSERVABILITY` the mapped flop count falls to 0, proving
  the measurement has resolution. Wrapper structural check PASS (one
  core instance, no procedural logic, all nine pads mapped). Chassis
  overhead vs the H07 core is now **measured at zero, not inferred.**

  **Correction (2026-09-25, issue #94): the numbers above are STALE and
  the "0 culled / 0 overhead" result is withdrawn.** The pre-#94
  `tools/h08_synth.py::parse_stat()` took the FIRST `Chip area for
  module` match, so 1,158,154.592 um² / 36,803 cells are `alg_router`'s
  *module-local* block, not the chassis total — and the H07 side it was
  compared against carried the same bug (#82), which is why the two
  matched exactly. Replaying the committed `yosys_full.log` through the
  fixed parser (hierarchy section closed by `Chip area for top module
  '\synth_top'`) gives **23,297,622.476804 um², 1,014,491 cells, 92,045
  flops (dffq_1), 5,859,658.336 um² sequential** — gate (a) still holds
  (92,045 > 38,781). Gate (b) (`gates.full_vs_h07`) is **NOT_RUN**:
  `evidence/h07-core/synth_report.json` is still pre-#82 output (STALE
  until #93), and the committed H08 log was synthesized from the
  pre-DR-0011 core (`dx7_core.v` `335599ea…`) while the H07 report is of
  the refrozen core, so no same-RTL hierarchy-total comparison exists
  yet. `evidence/h08-chassis/synth_report.json` itself is not
  regenerated (heavy host unreachable; not hand-edited) and remains
  STALE; `tests/test_h08.py` reports that as a guarded NOT_RUN skip.

## I2S format: contract vs as-built (the finding record)

**Amended by issue #78 (operator ruling, Joseph Turian, 2026-09-26).**
The as-built geometry below is now the **binding** front-end contract
(`docs/CONTRACT-CORE-v1.md` §5): BCLK period 8 `clk`, LRCLK period 512
`clk`, 22-bit left-justified payload (`{mix[21:0], 2'b00}` in the 24-bit
field), one sample per LRCLK period in the LRCLK-high half (low half all
zeros), MSB valid from the LRCLK-rise load, 4-`clk` bit cells (two data changes
per BCLK period; the first BCLK rise is 4 `clk` after the LRCLK pad rise;
bench `first_bit_delay = 6` is in bench `clk` ticks, not BCLKs), read by the
frame-aligned 22-bit recovery reader (the `w24` decode in
`rtl/tb_synth_top.v`). F-I2S-1/F-I2S-2 are therefore **resolved by contract
amendment, not by an RTL fix**: the "contract" figures quoted in the
findings below are the *superseded* (never-realized) clk/4 / clk/256 / 24-bit
right-justified wording. H10 and H11 must consume this shape; the H11
wrapper must not assume 4/256 or a right-justified 24-bit reader. F-I2S-3
is unaffected.

What this does not establish: the H07 core and its hash pin are untouched
and no RTL was re-verified by this amendment (the evidence for the geometry
remains the H08 pin-capture measurements recorded here). No synthesis,
timing, DAC/hardware playback, or audio-quality claim is made.

**Known-stale comments in the pinned core (issue #118).** `rtl/dx7_core.v`
is hash-pinned (sha256 `d26e8bad…`, DR-0016; `f33cecbd…` at DR-0012) and its
I2S comments were deliberately left untouched through the #350 interface
change, so they still describe the superseded geometry.
They are known to be wrong; this section and §5 of
`docs/CONTRACT-CORE-v1.md` are authoritative. Correcting them in place would
invalidate the pin and the synthesis evidence attributed to it, so it needs
a deliberate decision-record re-pin, not a drive-by edit.

| `dx7_core.v` site | Stale comment | Measured (pad-level VCD, issue #118) |
|---|---|---|
| header, lines 54-55 (FRAME SCHEDULE) | "BCLK = clk/4 and LRCLK = clk/256" | BCLK period **8** `clk` (clk/8); LRCLK period **512** `clk` (LR half = 256 `clk`) |
| header, lines 77-78 (I2S OUTPUT) | "BCLK = clk/4, LRCLK = clk/256, data delayed 1 BCLK after each LRCLK edge, … the same sample duplicated on both slots" | as above; no 1-BCLK delay: s21 is on D from the LRCLK-rise tick itself (BCLK falls on that tick; first BCLK rise 4 `clk` later; first shift at +8 `clk`, then a shift on every BCLK edge, 4-`clk` bit cells); one sample per LRCLK period in the high half, the low half is all zeros (not a duplicate) |
| I2S TX block banner, lines 2300-2303 | "BCLK = clk/4, LRCLK = clk/256, data delayed 1 BCLK after each LRCLK edge, … duplicated on both slots" | same as the header row |

Measurement (issue #118, one local Icarus Verilog run of the
`rtl/tb_synth_top.v` pin bench with a throwaway VCD-dump module, no bench
or core edit): LRCLK-rise → first-BCLK-rise gap **4** `clk` on every frame;
BCLK rise interval **8** `clk`; LRCLK rise interval **512** `clk`; every D
transition coincides with a BCLK edge; the bench recorded
`first_bit_delay = 6` (bench ticks: `brise` is seen 2 ticks after the pad
BCLK rise). The data-cell mapping was confirmed in the same way with a
forensic-only probe that injected known non-zero samples into `mixbuf`
(the default iverilog run renders silence): all 61 complete high halves
showed `[s21, s21, s20 … s0, 0 …]` per 4-`clk` window and all-zero low
halves. This establishes comment fidelity only; it is not a re-verification
of the core and makes no synthesis, hardware, or audio claim.

Original finding record (measured against the previously stated contract:
48 kHz audio, 4× oversample, MSB first, 24-bit data):

- **F-I2S-1 (deviation, as-built):** BCLK period is **8** `clk` (not 4)
  and LRCLK period is **512** `clk` (not 256). Data is MSB-first
  in 4-`clk` bit cells (half a BCLK period), loaded at the LRCLK rise; the
  first BCLK rise is 4 `clk` after the LRCLK pad edge, and a reader
  sampling D on BCLK rises recovers only alternate bits (measured `first_bit_delay = 6` is in bench `clk` ticks, not BCLKs; an
  earlier revision of this sentence misstated it as 6 BCLKs). The bench
  asserts the as-built constants and records them in every run's meta;
  the contract violation is recorded, not fixed (core is H07-pinned).
- **F-I2S-2 (deviation, as-built):** the register is loaded on the LRclk
  **rise** and the 24-bit word runs over 24 BCLK cycles with the slot
  window `w24[23:0] = {msb, b23..b1-MSB-dup excluded…}` — concretely the
  bench extracts `w24 = {slot0, slot24, slot23, …, slot2}` where slot0
  is the duplicate of the MSB across the BCLK edge and slots 2..24 are
  `W0[23]…W0[0]`. The as-built stream is what it is; the bench decodes
  exactly that and byte-matches the H07 golden on the flat interface,
  which is the proof the pin path introduces **no further** divergence.
- **F-OVF-1 (deviation, as-built — RESOLVED by #350 / DR-0016):** until
  2026-12-27 the `st_overflow` flag was sticky until a **pad reset** and the
  contract's DEC-014 "cleared on read" policy was not the as-built behavior
  (the pre-#350 `ovf` qread map showed `OVERFLOW=1` on two consecutive
  reads, then the pad-reset canary, then `OVERFLOW=0` with FRESH restored;
  that build is retained as the `-DH08_MUTATE_OVF_RESET_ONLY` negative
  control and still fails the clear-on-read assertion). On the current
  core a status read consumes the flag: the `ovf` qread map reads `1` then
  `0` without pad reset, `1` again after a second forced drop, a rejected
  write's retry is applied exactly once (`evpop` trace), and a drop made
  coincident with a read's consume cycle (`K` injection) reads `1` in the
  next response. The depth-7 skid FIFO overflow is unreachable at any SCK
  rate (it is drained every `clk`, pushed at ≥ 194 clk/tx) — overflow can
  only occur via the event queue overfill (`Y` burst), which the injection
  suite exercises.
- **F-I2S-3 (deviation, as-built):** the H07 bench's own I2S decoder is
  dead code (it never ran; the flat-interface golden was produced from
  the direct tap port). H08's decoder is the **first** decoder that
  actually ran against the wire; it is pin-derived (BCLK/LRCLK edges
  only, no hierarchical reads expected from the DUT internals for the
  value stream — the `frame_reg_v`/`st_overrun` reads are forensic
  witnesses for the injection suite, not expectations).
- **F-STA-1 (deviation, as-built, reported not fixed):** status reads
  are stable-by-one: a Q transaction returns the word latched at the
  **previous** transaction's end (the DUT reloads `miso_sh` from
  `status_real` at transaction end — `dx7_core.v` MISO FSM, the reload
  arm is its named `cs_fall` condition). Additionally, the FSM's reset
  arm zeros `miso_sh`, so the first read after **any** (pad) reset is
  `0x00000000` (a canary, not a status word) and the real post-reset
  word arrives one read later. Empirically fitted on three full runs
  (batch 2/3 + standalone ovf) and enforced by the runner's qread index
  map; the fix would require a core change and is out of H08 scope.
- **F-H07-STALE (RETRACTED):** early batches (1–2) of this work showed
  the flat bench's stream diverging from the committed dir-base golden
  (first diff at byte 10033; one length mismatch). Investigation after
  the harness stabilized: the committed golden files are unchanged
  (sha256 `2df385e2…`, committed with H07 PR #73, mtimes intact, git
  clean), and batch 4 — a single coherent run with the final harness —
  shows the committed golden byte-matches both the flat bench rerun and
  the pin bench stream on **all 11 vectors**. The early divergence was
  an artifact of the in-development harness (stale/mid-write `flat.i32`
  files from superseded builds), not an H07 discrepancy. No H07
  escalation is required; the note is retained for audit trail.

## Injection suite (A2)

Vectors are built from the committed `dir-base` vector by surgical edit
in `tools/h08_pin_check.py`; each run is paired with a control that
performs the same vector with the corrupted transaction **removed**, so
a clean DUT must produce byte-identical streams.

| Case | What it does | Expected (clean DUT) | Check that fires on a broken DUT |
|---|---|---|---|
| `trunc47` | 47-bit (undersized) frame: only 47 SCK rising edges, CS releases. The 48th edge is never seen, so the DUT's `bit_cnt` is reset by the next `cs_fall` and `frame_reg_v` never pulses for it. | stream == control == flat; `frame_latches` count unchanged | a DUT that "helpfully" latches a partial frame changes the stream and the latch count |
| `f0` | Full 48-bit frame with F=0 in a write slot. `wr_wr = frame_reg_v & wr_f` → no-op. | stream == control; FRESH stays 1 | a DUT that commits on any frame drops FRESH and changes state |
| `freshctl` | FRESH lifecycle: only-no-op frames vs one accepted write. | FRESH stays 1 after F=0-only, drops to 0 after the first accepted write, with OVERRUN/OVERFLOW both 0 | a DUT that clears FRESH for non-accepted frames, or never clears it, fails |
| `ovf` (refreshed on #350) | `G 1` then `Y 0 168 30 00000001` fills the depth-168 event queue and `Y 0 1 00 00006464` (an identifiable note-on) is **rejected at `evq_full`**; interrupted 47- and 32-bit F=1 writes and a 40-clock F=0 poll preserve the flag until `Q Q` read it; `G 1` applies the queued entries, `E 0 00 00006464` retries the rejected write at compliant speed, `G 1` applies it; `Q Q`; a second forced drop (`Y 0 169 …`) and `Q Q`; `K` arms a drop coincident with the next read's consume cycle, `Q Q Q`; `Z 60` pad-reset; `Q Q` | qread map (13 reads + end read): [0] canary 0, [1] post-reset fresh=1, [2] **OVERFLOW=1**, [3] **OVERFLOW=0** (clear-on-read), [4]/[5] 0 after the retry, [6] **1** (second drop), [7] 0, [8] 0 (the read whose consume the coincident drop lands on), [9] **1** (visible next), [10] 0, [11] post-pad-reset **canary 0x00000000** (F-STA-1), [12] **FRESH=1, OVERFLOW=0**; trace: `ovfrej 00 00006464` once, `evpop 00 00006464` once (frame 3), one `kinject`, 3 consume / 2 set / 1 coincident `snap` lines; OVERRUN (forensic) never sets | a DUT that keeps OVERFLOW through the consuming read (the `-DH08_MUTATE_OVF_RESET_ONLY` control: qread [3] = 1), that applies the retry twice or never, that loses a coincident drop, that does not re-arm FRESH at pad reset, or that sets OVERRUN, fails |
| `ovf-combined` (refreshed on #350) | Fill the queue and reject a write inside a combined transfer. Poll twice. Force a separate rejection, then send a harmless patch write with a trailing acknowledgement. | Write-phase `uread` reports OVERFLOW **0** for the in-window drop and **1** for the pre-existing drop. Both trailing `uack` words are zero. Standalone polls after the first transfer report **1**, then **0**. The poll after the second transfer reports **0**. | Losing the first drop, shifting a second status word, or failing to consume the previously reported drop fails the probe. |
| `ovf` control (refreshed on #350) | the `ovf` vector on a `-DH08_MUTATE_OVF_RESET_ONLY` build | qread [3] = **1** (reset-only OVERFLOW) — the clear-on-read assertion FAILS on the control as required; trace retained under `inj-ovf/control-reset-only/` | a control that passes the clear-on-read assertion is a defect |
| `partial` | Drop the first half of the patch block, keep the commit. | stream == flat (for that vector), and ≠ full-dir-base stream | a DUT that "helpfully" back-fills missing patch words would match the full stream and fail the ≠ check |

## Status / FRESH protocol (A4)

`results/h08/summary.json` carries, for every run, the full qread
sequence (the as-built stale-first behavior — F-STA-1 — is visible in
the data, not just claimed), the decoded bit fields, the per-run
`core_sha256` / `refreshed_on_current_core` marks, and for
`inj-ovf` the status snapshot / rejection / pop trace. The FRESH boot
protocol is: after pad reset FRESH=1; the first *accepted* write (F=1,
any SEC) drops it to 0; it is restored to 1 by the next pad reset. A
write with F=0 never changes it (that is the `f0`/`freshctl` proof).
Protocol note (validated in H08 probes): the FRESH flag tracks
`wr_wr` (latched frame with F=1) only — any accepted F=1 frame
(patch, commit, or event-slot) unfreshes it, and only a pad reset
restores it (the `ovf` qread map shows fresh=0 after the accepted
burst and fresh=1 after `Z`). Event frames (SEC=0 opcodes) are
actuated on the event path **independently of the F bit**: `E`
note events voice audio with F=0 (a static patch + commit alone
voices nothing — an H08 compact probe lands the first voiced sample
at index 2508 with the dir-base P+C+E block, matching the committed
stream), and the same event path is the one the `ovf` burst
overfills.

## Transport spec (DR-0007 / contract §4.2–4.3) mapping

The transport H08 verifies is the contract's DR-0007-adapted SPI/I2S
front end (gf180-parasynth DR-0007 is the transport spec; its register
semantics are sibling-specific and were **not** imported — catalog
note on the `synth-top-chassis` component):

- **Frame:** 48-bit `{F, 6'b0, SEC, ADDR[7:0], DATA[31:0]}`, MSB-first,
  latched on the 48th SCK rising edge. The preceding CS release saves the
  status word returned by the next transaction. Mode-0 shape (SCK idle-low,
  sample on the rising edge), matching the spec-0007 transport; the
  bench drives it timing-true so the phase law is exercised, not
  assumed.
- **SCK bound:** contract §4.2 says SCK ≤ f_core/4 (6.144 MHz at the
  24.576 MHz design point), i.e. ≥4 core clocks per SCK bit. The bench's
  normal transactions run at exactly the compliant edge (1 write per
  194 core clocks: 48 bits × 4 + 2-cycle CS gap); the `Y` burst is the
  deliberate rate violation that demonstrates the explicit-rejection
  policy instead of a silent drop.
- **Event application timing (DEC-014):** an event received during frame
  *N* applies before the first sample of frame *N+1* — worst-case core
  commit latency one frame. Directly observed through the pads: the
  compact H08 probe (static patch + commit + the dir-base `E` block
  only) lands the first voiced sample at pin-derived index 2508, and
  the same event path is the one the `Y` burst overfills.
- **Status word (contract §4.3, adapted from the sibling §4 word
  `{0x4D, VERSION, overrun, queue_nonempty, overflow, fresh, frame}`):**
  `{MAGIC=0xD7, VERSION=0x1, OVERRUN, QUEUE, OVERFLOW, FRESH,
  FRAME[15:0]}`, 32 bits on MISO from CS assertion. The bench's `Q`
  readbacks decode exactly this map (field positions asserted in
  `tests/test_h08.py`). Two as-built deviations from the contractual
  assumptions are recorded, not absorbed: F-STA-1 (reads are
  stale-by-one — the contract's *first read after reset returns a
  `0xD711_0001`-shaped word* is not the as-built behavior; the canary
  `0x00000000` comes first) and F-OVF-1 (OVERFLOW did not clear on
  read; pad reset only — corrected by #350 / DR-0016, which changed the
  pinned core). CS release acknowledges a status read after exactly 32 SCK
  rising edges with F=0 since the last complete word or CS assertion. A
  40-clock F=0 poll shifts out the latched word and leaves `OVERFLOW` set
  for the next 32-clock read. The word a read returns was captured at the
  previous transaction end, so a drop during the consuming transaction
  is kept set for the next response. For a combined write and acknowledgement
  under one CS assertion, save the 32-bit MISO response on write clocks 1–32.
  A pre-existing drop returns `0xd7160001` in that phase of the harmless
  `U 1 10 00000000` write. The trailing acknowledgement clocks 49–80 shift
  `0x00000000`. After CS release the next standalone poll returns `0xd7100001`.
- **FRESH/FRAME brown-out protocol (sibling ARCHITECTURE §7):** boot on
  `fresh = 1`, re-send the image whenever `fresh` later reads 1. The
  `freshctl`/`ovf` injections verify the lifecycle end-to-end through
  the pad (see the Status/FRESH section).

## Tooling / environment

- The historical full matrix used Verilator 5.052. The DR-0016 replay
  uses Verilator 5.050 and the focused four-state tests use Icarus 13.0.
  The earlier
  session record claimed iverilog (13.0 stable and 14.0-devel) crashed
  in codegen on `dx7_core` elaboration; **that did not reproduce on
  this host (2026-09-23 re-check)** — `iverilog -g2012 -o x.vvp
  rtl/dx7_core.v rtl/env_unit.v rtl/alg_router.v rtl/synth_top.v
  rtl/tb_synth_top.v` completes at rc=0 to a valid ~7.2 MB `vvp`
  binary, with only the known sized hex-constant warnings from the core.
  Icarus therefore serves as a second **elaboration** check: PASS (the
  command above is the re-check; it is fast and does not render audio).
  It is not viable as the *shadow execution* tool for the 16-case
  matrix: measured `vvp` throughput — a 2,688-sample (42-frame) prefix
  of one case was still incomplete after 25 minutes (killed; the same
  prefix runs in seconds under Verilator), so the full matrix under vvp
  would take days, not hours. The Icarus shadow is therefore still
  reported as `NOT_RUN` with a reason in `results/h08/summary.json` (a
  test that cannot run is never a pass), and the reason text was
  updated to the measured, reproducible shape: elaboration PASS,
  execution infeasible in budget. The prior "codegen crash" note is
  retained here as the superseded observation with its re-check record.
- Fast lane (`tools/test_fast.sh`): H08 found the script's
  `discover | tail` pipeline (POSIX sh, no pipefail) masked unittest
  failures — the gate exited 0 on a red suite. It now captures
  discover's rc explicitly and fails with it. On this machine the
  audition tamper test needs the pinned archive zip in `~/Downloads`,
  where macOS TCC denies content reads (EPERM even to `shasum`); the
  test now records that as a reason-carrying SKIP (NOT_RUN) instead of
  an ERROR — an unreadable pinned asset is never a pass and never an
  environment-shaped error. Every other fast-lane test is green.
- Build: `verilator --binary --timing -j 4 --Wno-fatal
  --timescale-override 1ns/1ps --x-initial 0 --x-assign unique`.
- The bench's plusarg strings are declared 128 bytes wide
  (`reg [1023:0]`), matching the H07 bench: `$value$plusargs` right-fills
  fixed-width registers, so a narrow declaration silently
  left-truncates long absolute paths (a path "mangling" trap that
  cost one evidence pass — see the H07 bench for the same pin).
- The runner builds both benches from the repo sources into
  `build/h08/` (gitignored) and reuses them when the sources are
  unchanged, so a rerun is cheap.

## Anti-circularity

- Golden expectations come from the **committed** H07 evidence and the
  **pinned** core sha; the bench never reads DUT internals to set an
  expectation. The two hierarchical reads in the pin bench
  (`frame_reg_v` latch count, `st_overrun` invariant) are forensic
  witnesses for the injection suite and the DUT's own never-set
  invariant; they are never used to define a pass for the value stream.
- The flat-to-pin comparison is against a **live rerun** of the flat
  bench, not against a stored file, so a stale golden cannot mask a
  pin-path bug and vice versa. Batch-4 additionally confirms the
  committed H07 goldens are byte-identical to fresh flat reruns on all
  11 vectors, so the rerun and the committed record agree.

## Reuse rulings (provenance)

| Artifact | Source | License | Destination | Adaptation | Requalification |
|---|---|---|---|---|---|
| `rtl/dx7_core.v` (SPI slave, I2S master) | H07, this repo, sha `335599ea…` | Apache-2.0 | unchanged | none | untouched by H08 (byte-identical to H07 commit) |
| Pin bench `rtl/tb_synth_top.v` | Adapted from `rtl/tb_dx7_core.v` (H07, this repo) + structural measures from the plan's I2S section | Apache-2.0 | new file | flat-interface stimulus replaced by timed SPI transactions; tap-port golden replaced by BCLK/LRCLK/D wire decode; injection directives added | live-ran on every committed H07 vector + injection suite; byte-matches the flat bench, so the adaptation is behavior-preserving |
| `tools/h08_pin_check.py` | New (runner pattern follows `tools/h07_compare.py`, this repo) | Apache-2.0 | new file | — | ran to completion on the full matrix |
| `tools/h08_synth.py` | New (pattern follows `tools/h07_synth.py`, this repo; same ciel gf180mcu 7t liberty and script shape) | Apache-2.0 | new file | — | ran to completion on `synth_top` (full + strip negative control); evidence in `evidence/h08-chassis/` |
| `rtl/synth_top.v` | Adapted from the sibling `synth-top-chassis` (gf180-parasynth, Apache-2.0, commit + path in `docs/reuse/catalog.json`) | Apache-2.0 | `rtl/synth_top.v` | sibling bench/test files reference-only; chassis reduced to the 9-pad map + reset (no DSP, no tick/go — the pinned core owns all timing) | `check_reuse.py` PASS incl. adapted-hash pin; pin co-sim byte-exact (this report) |

No GPL-3.0/GPL-2.0 material is introduced (Dexed/VDX7/Hexter remain
external oracles only). No per-file license headers (repo convention),
repo-level Apache-2.0.

## Evidence

- `evidence/h08-pin/runs/<case>/`: `vector.txt` (copy of the committed
  vector), `golden-committed.i32` (copy of the committed H07 golden, for
  the record), `flat.i32`/`flat.meta` (this run's flat bench),
  `pin.i32`/`pin.meta` (this run's pin bench), `log-flat.txt`,
  `log-pin.txt`. For injections the corruption and control vectors are
  committed alongside (`vec-trunc.txt`, `vec-ctrl.txt`, etc.).
- `results/h08/summary.json`: verdict per case/injection, the meta
  cross-check fields, qread sequences, and the Icarus record (elaboration
  PASS + shadow `NOT_RUN` with reason).
- `evidence/h08-chassis/`: `NOT_RUN-note.json` (this session: the
  yosys+abc gate run did not complete under ~100x host oversubscription;
  the note carries the host diagnostics, the liberty/RTL identity
  checks, the passing structural check with its negative controls, and
  the exact re-check command). A completed gate run drops into the same
  directory as `synth_report.json` + `yosys_full.log` /
  `yosys_strip.log` and is re-checkable via
  `tools/h08_synth.py --from-logs`. **No PnR, no timing, no fit, no
  board claim (H10).**
- **Freshness re-verification (2026-09-23, this host, identical
  toolchain):** the committed batch was produced on this host by the
  first two H08 sessions (2026-09-23 morning). The full longest matrix
  case (`dir-base`, 72,319 samples) was re-run end to end today in both
  bench modes and reproduces the committed `flat.i32` **and** `pin.i32`
  byte-identically (zero diff, so the committed batch stands as the
  record); the injection/forensic vectors are additionally re-run live
  by `tests/test_h08.py` in the fast lane. The remaining ten matrix
  cases' completeness is re-exercised at the judge wave gate
  (`make test`,
  [DR-0009](decision-records/0009-test-tiering-fast-lane-budget.md)), not
  assumed — a test that was not re-run is a
  committed batch on the same host/toolchain, and it is reported as
  such, not as freshly re-generated.
- `tools/test_fast.sh` re-pinned to run the H08 harness on the
  `dir-base` fast subset with `--skip-inj` and to check the summary
  file; the full matrix + injections run at judge-approval wave.

## Stop / escalate

- **Stop condition invoked:** if any pin-path change would alter
  core-observable behavior vs the H07 vectors, stop and block. Not
  triggered (the pin path is passive; the core is untouched; A1 is
  byte-exact on every committed vector).
- **Escalated (not fixed, by scope):** none. (The early
  F-H07-STALE escalation is retracted — see the findings list; it was
  an in-development harness artifact, not an H07 defect.)