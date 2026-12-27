# N08 — Frozen fixed-model release `release-vectors-v1` (issue #24)

- **Issue:** [#24](https://github.com/2AMLogic/gf180-dx7/issues/24) · epic #2 ·
  planning ID N08
- **Preregistration:**
  [spec/release-vectors-v1.json](../spec/release-vectors-v1.json) ·
  **Freeze DR:**
  [DR-0007](decision-records/0007-release-freeze-v1.md) · **Re-freeze DR:**
  [DR-0016](decision-records/0016-release-refreeze-sysex-feedback-mask.md)
  (the `_FEEDBACK_MASK` codec revision, issue #342)
- **Bundle:** `reference/release/` —
  `manifest.json` (bundle sha256
  `1e8922660a24100c96443c341c5539a625c5970a325e9344d1fe9d9f3f2eab31`; DR-0007
  predecessor `81bcc43cd49a29f35b21370733bb9888dd5641862501b441136e122485f54f8c`) +
  `vectors/<case>.f32` (51 files, 15,456,000 bytes, byte-identical to DR-0007)
- **Tools:** [tools/n08_build_release.py](../tools/n08_build_release.py) ·
  [tools/n08_verify_release.py](../tools/n08_verify_release.py) ·
  [tools/n08_mutations.py](../tools/n08_mutations.py) ·
  [tools/n08_challenge.py](../tools/n08_challenge.py)
- **Tests:** [tests/test_n08_release.py](../tests/test_n08_release.py)
  (43 cases) · **Records:** `reference/release/challenge-results.json`
  (DR-0016: 21 rows NOT_RUN, the pinned oracle was absent on the re-freeze
  host), `reference/release/challenge-results-dr0007.json` (the DR-0007 run,
  retained verbatim: 21/21 AGREE_EXACT at `81bcc43c…`),
  `reference/release/mutation-results.json` (re-run at DR-0016, bound to
  the current bundle hash)
- **Result at DR-0007: the frozen fixed-model release is committed and
  verified — 51 frozen vectors (30 dev + 21 challenge), 21/21 challenge
  cases AGREE_EXACT at the frozen thresholds (zero bounded findings), 5/5
  mutations detected by the verifier, tamper and STALE negative controls
  live. This release authorizes exact RTL work (H03+).**
- **Result at DR-0016 (current bundle):** the vectors are byte-identical
  (51/51), 5/5 mutations are detected against the new bundle and the
  tamper/STALE controls are live, but **the challenge is NOT_RUN on this
  bundle** — no AGREE_EXACT verdict is claimed for it until it is re-run on
  an oracle-equipped host (#279) — and three archive-gated rows were
  retained from DR-0007 rather than re-rendered. Against this bundle the
  Icarus `rtl-exact` lane is **STALE** (not re-run); the H07
  Verilator battery is **STALE** until re-run. The release advances the
  RTL-oracle claim only — not
  original-DX7 fidelity, not RTL agreement itself, not a musical claim
  (DEC-001, DEC-024, plan §7).

## 1. What is in the release

| Item | Content |
|---|---|
| Model identity | sha256 of the 10 frozen modules (sysex + model/*, N06+N07 tree; the nine model/ modules byte-unchanged since N06/N07, `sysex.py` re-frozen at DR-0016); renderer = D00 `PolyManager` around the integrated single-note composition |
| Arithmetic profile pointer | `spec/numeric-profile-v1.json` by sha256; per-property error budgets DERIVED from its `decision_index` + float-gated spots (recorded, never tuned) |
| Vectors | 51 dry f32le renders: 30 dev (23 N06-exact single-note + 4 N07 wrapper-valid poly + dev32-03/06/30) + 21 preregistered challenge |
| Traces | per-case block-level event-application logs (138 events) + poly `alloc_log` entries |
| Thresholds | vector conformance = sha256-exact (claim 1); model-vs-oracle = byte-identical f32le (claim 2, challenge only); `thresholds_frozen_before_challenge: true` |
| Exclusions | lfo-keysync0 (F-4 indeterminate reference), ev-steal-17 (documented DEC-017 divergence), 3 registry-BLOCKED cases, 3 corpus-selector cases — each with its reason |
| Bundle hash | covers case records, thresholds, budgets, model identity, vector shas; provenance (`built_at_commit`) deliberately excluded so rebuilds stay byte-identical |

Build determinism: the full bundle was built twice at freeze time —
byte-identical (`diff -r` clean, same bundle hash). The unittest suite
additionally builds a subset twice and compares every byte.

## 2. Verification commands

```sh
# H-series conformance gate (exit 0/1/2; full integrity + full re-render):
python3 tools/n08_verify_release.py

# integrity only (fast), or a re-render subset:
python3 tools/n08_verify_release.py --no-rerender
python3 tools/n08_verify_release.py --only dir-base,ev-sum-15

# rebuild from the frozen tree (must be byte-identical):
python3 tools/n08_build_release.py

# frozen-threshold challenge run (requires the pinned oracle):
python3 tools/n08_challenge.py

# mutation battery (requires nothing but the bundle):
python3 tools/n08_mutations.py
```

Exit codes for the verifier: `0` intact (NOT_RUN rows reported loudly,
never as passes), `1` tamper/drift/threshold failure **naming the case**,
`2` bundle missing. Any model-module, numeric-profile, or preregistration
change fails the verifier and makes **all H-series conformance STALE**
(DR-0007). A re-freeze that changes a pinned module is a new decision
record plus a full re-freeze; DR-0016 is the first one, and its
`tools/n08_build_release.py --retain-from <predecessor manifest>` carries
archive-gated rows the build host cannot re-render (listed in the
manifest's uncovered `provenance.retained_rows`, re-verified wherever the
archive is present). The bundle id is the same with or without the archive.
The archive-less rebuild is:

```sh
python3 tools/n08_build_release.py \
  --retain-from reference/release/manifest-dr0007.json
```

## 3. Challenge run (frozen thresholds)

Preregistered before any challenge output was inspected; thresholds and
results are committed together and any threshold change is detectably a
preregistration edit (bundle hash + spec binding break). Had any row
failed, it would be recorded as a bounded finding here with no retuning and
no case swap.

**Status at the current bundle (`1e892266…`, DR-0016): NOT_RUN — 21/21
rows.** The pinned oracle binary was absent on the re-freeze host, so
`reference/release/challenge-results.json` records every case as NOT_RUN
with the diagnostic; each row's model render reproduces its frozen vector
and chains byte-identically to the DR-0007 observation below. No AGREE_EXACT
verdict is claimed for this bundle until the challenge is re-run on an
oracle-equipped host (#279). **The bundle is not qualified for release:**
`tests/test_n08_release.py::TestChallengeRecord` fails until that evaluated
record is committed.

**Status at the DR-0007 bundle (`81bcc43c…`), retained verbatim in
`reference/release/challenge-results-dr0007.json`:**

| Verdict | Count |
|---|---|
| AGREE_EXACT (byte-identical, max_abs_error 0.0) | **21 / 21** |
| FAIL (bounded finding at frozen thresholds) | 0 |
| MODEL_MISMATCH / NOT_RUN | 0 |

Notable rows: `ampmod-ams3` — the amp-mod-sensitivity path with a
non-inert LFO, the exact combination N06 declared NO_VERDICT — is
**byte-exact** against the pinned oracle; `osc-keysync0` reproduces the
registry's observed-identical pairing with `osc-keysync1` (second note on
a fresh rotation slot); `perf-transpose-12` reproduces the pinned-wrapper
transpose finding. Had any row failed, it would be recorded as a bounded
finding here with no retuning and no case swap — none did.

## 4. Mutation coverage (live negative controls)

Each mutation is applied to the frozen model at runtime; the release
verification must CATCH it (re-rendered sha256 diverges; verifier exits 1
naming the case). Committed results: `reference/release/mutation-results.json`
(re-run at DR-0016 against bundle `1e892266…`, 5/5 detected; the same five
were detected at the DR-0007 freeze).

| Mutation | Defect class | Seam | Detected on |
|---|---|---|---|
| `param_shuffle` | wrong operator→envelope mapping | envelope param derivation | dir-base, ev-repeated-note |
| `wrong_gain` | +6 dB datapath gain (`>>8` vs `>>9`) | output conversion | dir-base, ev-pitch-bend-up |
| `broken_feedback` | feedback history delayed one block | `AlgorithmRouter.render` fb_buf | dir-base, alg4-fb7 |
| `silent_stub` | dead/stale module renders silence | per-voice frame compute | dir-base, ev-sustain-pedal |
| `voice_sum_order_swap` | mix pipeline order swapped (sum-then-clip vs frozen clip-then-sum) | poly block mix | ev-sum-15 (the only preregistered case whose voices actually sum past the per-voice clip rails) |

**5/5 detected.** The tamper negative control is exercised live in the
unittest suite: one flipped byte in a copied vector fails verification
naming the case; a drifted model-module hash fails the STALE rule.

## 5. Known bounded findings and exclusions (with reasons)

- **`lfo-keysync0` excluded** — reference-side C++-indeterminate LFO phase
  (N06 finding F-4 / R05); no derivable oracle value exists, so the case is
  not freezable as oracle-comparable. Needs an owner ruling first.
- **`ev-steal-17` excluded** — documented DEC-017 (model steals) vs wrapper
  (drops the 17th note) divergence; no equality budget may be declared.
- **`ev-aftertouch`, `ev-volume-cc7`, `ev-patch-change-held` excluded** —
  registry BLOCKED (no executable oracle path; the D00 `patch` event is
  model grammar only).
- **Corpus-selector registry cases excluded from the challenge** —
  archive-gated voice bytes; the challenge stays reproducible everywhere.
  Their axes are covered by dev rows.
- **dev32-03/06/30 are archive-gated for re-rendering** — committed
  vectors are environment-independent; re-rendering those three rows
  requires the pinned archive (guarded NOT_RUN otherwise, never a pass). At
  DR-0016 they were retained unchanged from the DR-0007 bundle; their
  re-render through the re-frozen module bytes is NOT_RUN until an
  archive-equipped host verifies them.
- **No polyphonic challenge case** — the registry offers none beyond the
  dev set; poly coverage = dev set + N07 evidence. Recorded gap.
- **Inherited unproved:** keysync-0 LFO-active model-vs-reference agreement
  (F-4). **Not claimed:** RTL agreement (that is what H03+ must now
  establish against this release), original-DX7 fidelity, preset quality,
  musical usefulness (listening records only, plan §7).

## 6. Status

- **DR-0007 freeze (bundle `81bcc43c…`):** build, verify, challenge,
  mutations **PASS** (see §2–4); recorded here as the historical record.
- **DR-0016 re-freeze (bundle `1e892266…`, current):**
  - Build: **PASS** — 51 vectors, byte-identical to DR-0007 (48 re-rendered
    on the re-freeze host, 3 archive-gated rows retained).
  - Verification (`tools/n08_challenge.py --verify-release` on the re-freeze
    host): **PASS** with 3 guarded NOT_RUN (the retained rows; archive
    absent) — 99 checks passed, 0 FAILED.
  - Mutations: **PASS** — 5/5 detected live against the current bundle.
  - Challenge: **NOT_RUN** — 21/21 rows, pinned oracle absent; no claim 2
    verdict for this bundle.
  - Archive-equipped re-render of dev32-03/06/30: **NOT_RUN**.
  - Full unittest suite (`make test`) at this revision: **NOT_RUN** on the
    re-freeze host; the fast lane, `tests/test_n08_release.py` and
    `tests/test_capabilities.py` ran.
  - H-series conformance against this bundle: `rtl-exact` is **STALE** (last
    run at an earlier bundle id of this change with the same vector bytes;
    not re-run). `fixed-model` and `oracle-identity` are **NOT_RUN** (oracle
    absent). The H07 Verilator battery records still name the DR-0007 model
    identity: **STALE**.
- A release **tag** should be cut at merge by the owner (issue evidence
  names a release tag; tagging a pre-merge commit from a worktree branch
  would pin the wrong tree).
- The full-bundle rebuild determinism and full-bundle verify were run at
  the DR-0007 freeze time; CI re-runs the unittest suite (subset build
  determinism + integrity + live controls) without needing the oracle or
  the archive.
