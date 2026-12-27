# DR-0016: release re-freeze for the SysEx bank feedback mask — the frozen model becomes the `_FEEDBACK_MASK` revision

- **DR number:** 0016
- **Status:** Proposed
- **Date:** 2026-12-27
- **Deciders:** loom-builder (agent); re-freeze authorized by operator ruling
  (@rjwalters, 2026-12-12, `/fleet:decide` round `20261212-r38`, `r38-f41`,
  option `a` "Approve the re-freeze and fix now"); operator ratification is a
  merge gate for this PR — see Decision 7
- **Related issues:** #342 (this fix and re-freeze), #24 (N08, the release),
  #8 (P01, the codec), #279 (live pinned-oracle challenge on an
  oracle-equipped host), #29 (H07), #30 (H08), #25 (H03)
- **Amends:** the model identity, spec binding and bundle of
  `release-vectors-v1` (DR-0007). Case selection, thresholds, exclusions,
  numeric profile, registry and dev32 bindings are untouched.
- **Supersedes in part:** DR-0007's bundle hash and model identity. Every
  other decision of DR-0007 stands.

## Context

1. **The defect (issue #342).** In the packed 128-byte voice, byte 111
   carries feedback in bits 0–2 and oscillator key sync in bit 3. The
   decoder read feedback with `& 0x07`; `encode_bank` validated it against
   `0x0F` (`src/gf180_dx7/sysex.py`, `_pack_common`) and then
   packed `(osc_key_sync << 3) | feedback`. A decoded voice with feedback
   8–15 (an out-of-range value the single-voice form carries losslessly and
   flags as an anomaly) therefore exported to a bank with bit 3 silently
   written into key sync; re-import returned feedback `n - 8` and key sync
   1. The module docstring promises the opposite ("reject values that cannot
   be represented in the target form instead of silently truncating them").
   The boundary tests fail on the base revision `54f4161a` with
   `SysexError not raised` for every feedback value 8–15
   (`evidence/issue-342-feedback-mask/sysex-before.txt`).

2. **Why this is a re-freeze and not a bug fix.** `src/gf180_dx7/sysex.py`
   is one of the ten frozen model modules DR-0007 pins by sha256 in the
   preregistration (`spec/release-vectors-v1.json`) and in the bundle
   manifest. Any byte change to it fails `tools/n08_verify_release.py`
   (model identity) and makes every H-series conformance status derived
   from the release STALE until a full re-freeze (DR-0007 STALE rules). The
   issue's stop condition required an operator decision first; it was given
   (option `a`).

3. **The change is encode-side only.** The fix adds one private constant,
   `_FEEDBACK_MASK = 0x07`, read by `_decode_packed` and validated by
   `_pack_common`. No bundle case renders through `encode_bank`: the build
   and the verifier decode a single-voice message and render through
   `PolyManager`/`render_integrated`. `encode_voice` is unchanged, so the
   anomalous single voice still re-exports byte-identically. That the
   renders did not move is measured, not assumed: with the fix applied and
   the DR-0007 manifest still in place, the verifier re-rendered all 48
   cases the pinned archive lets a host render — 99 checks passed, 0
   re-render mismatches, the single FAIL being the model-identity STALE rule
   itself (`evidence/issue-342-feedback-mask/rerender-on-fixed-tree.txt`).

4. **The re-freeze host lacks the pinned oracle and the pinned archive.**
   The oracle binary is pinned at `/Users/joseph/dx7-oracle-marki/dx7-oracle`
   (`reference/oracle-identity.json`); it is absent on every dispatch
   worker and has been since #279 was opened. The `DX7_AllTheWeb` archive is
   likewise absent (`tools/fetch_alltheweb.sh` takes its URL from a caller;
   none is recorded). So two of DR-0007's full-re-freeze steps cannot run
   here: the 21-case oracle comparison, and the re-render of the three
   archive-gated rows `dev32-03/06/30`. They are reported NOT_RUN, never as
   passes, and this record says exactly what was and was not measured.

5. **Oscillator key sync was left as it was.** `_pack_common` also accepts
   `osc_key_sync` 2–15 (`& ~0x0F`). Those values land in bits 4–6 of byte
   111, which belong to no other field, and they round-trip losslessly as
   flagged anomalies — the same reserved-bit policy the codec applies to the
   other packed fields. No adjacent field is overwritten. It is recorded as
   an observation, not changed.

## Decision

1. **The codec fix is adopted.** `src/gf180_dx7/sysex.py` becomes
   `55907a02d7874e1591092ed7e156ba2adf8d5d1f4108b6be57f7f4f3337678e2`.
   `encode_bank` rejects feedback 8–15 with a `SysexError` naming feedback;
   feedback 0–7 with either key-sync value survives a bank round trip
   exactly; the valid bank fixture and the anomalous single voice re-export
   byte-identically (`tests/test_sysex.py`, `PackedFeedbackBoundaryTests`,
   37 cases green: `evidence/issue-342-feedback-mask/sysex-after.txt`).

2. **The release is re-frozen to the `_FEEDBACK_MASK` revision.**

   | item | DR-0007 | DR-0016 |
   |---|---|---|
   | `src/gf180_dx7/sysex.py` | `4c373c7fb9ef5099fa20a7c1daf01685a85868c155c857a1271a0a8b1245ec4e` | `55907a02d7874e1591092ed7e156ba2adf8d5d1f4108b6be57f7f4f3337678e2` |
   | `spec/release-vectors-v1.json` | `5848fbfd031521599ab001dec325d1a1d8b6bdb08102475a53a95ef26474230d` | `15611a795983fdc51069bb25f497e74ce834d9079336fa660426b76c6fd49f78` |
   | bundle sha256 | `81bcc43cd49a29f35b21370733bb9888dd5641862501b441136e122485f54f8c` | `14b2ab797bc045061da03ad51ef97019340b256dd14a077cc3a46de606104c71` |

   The nine `src/gf180_dx7/model/*.py` modules are byte-unchanged. The
   preregistration gains a `refreeze` record (decision record, predecessor
   bundle, what changed, what was retained, the challenge status); the
   builder copies it verbatim into the manifest's covered content, so it is
   under the bundle hash. Case selection, thresholds, exclusions, error
   budgets and the numeric-profile pointer are byte-identical to DR-0007.

3. **The vectors are byte-identical: 51/51.** The rebuilt bundle's 51
   vector files `diff -r` clean against the DR-0007 bundle and the vectors
   table is unchanged (`evidence/issue-342-feedback-mask/refreeze-vectors-byte-identity.txt`).
   48 rows were re-rendered through the new module bytes on the re-freeze
   host. The three archive-gated rows were **retained, not re-rendered**:
   `tools/n08_build_release.py --retain-from <DR-0007 manifest>` carries a
   row the archive cannot supply unchanged when the predecessor manifest is
   intact, its row's inputs equal this tree's, and its vector bytes hash to
   the recorded sha256; the row is tagged `retained_from_bundle` with the
   bundle its vector was rendered at. The verifier still re-renders retained
   rows wherever the archive is present and reports them NOT_RUN where it is
   not. That these three renders are unchanged by the fix is an inference
   from Context 3 plus the 48 measured rows, not a measurement; it becomes a
   measurement on the first archive-equipped verification.

4. **The challenge is NOT_RUN on this bundle, and no AGREE_EXACT verdict is
   claimed for it.** `reference/release/challenge-results.json` now holds
   the oracle-less run (`tools/n08_challenge.py --verify-release
   --record-not-run --results reference/release/challenge-results.json`):
   21 rows, every one `NOT_RUN` with the oracle diagnostic, each row's
   model render reproducing its frozen vector (`model_mismatch: 0`), bound
   to the new bundle hash. Without `--record-not-run` an absent oracle
   still exits 2 and writes nothing, so the committed record can never be
   replaced by an environment skip. The DR-0007 record is retained
   byte-for-byte as `reference/release/challenge-results-dr0007.json`
   (21/21 AGREE_EXACT at bundle `81bcc43c…`). Every new row chains to it:
   model render == frozen vector == the DR-0007 oracle PCM, 21/21. That
   chain is why the fix is believed not to move claim 2; it is a derivation,
   and the release says so. The challenge must be re-run on an
   oracle-equipped host against this bundle before claim 2 is stated for it
   (#279's live step now targets bundle `14b2ab79…`).

5. **The mutation battery is re-run and bound to the new bundle.**
   `tools/n08_mutations.py` applied all five runtime mutations on the
   re-freeze host and the verifier caught each one by name
   (`param_shuffle`, `wrong_gain`, `broken_feedback`, `silent_stub`,
   `voice_sum_order_swap`): 5/5 detected
   (`evidence/issue-342-feedback-mask/refreeze-mutations.txt`).

6. **H-series conformance against this bundle: re-run where this host
   could run it, STALE everywhere else.** The three capability stamps whose
   covered inputs changed were re-stamped on the re-freeze host, each with
   its required controls executed and detected:
   - `rtl-exact` — the Icarus lane against the re-frozen vectors:
     **23/23 graded cases PASS bit-exact** (85,952 samples checked: 19 dev
     cases + `stress-sum16/burst/reset/patchcommit`); both mutant controls
     detected at the recorded divergences (`H07_MUTATE_GLITCH` index 849,
     golden 23300, actual 23316; `H07_MUTATE_SUM_ORDER` index 397, golden
     2, actual 1024). The node stays **NOT_RUN**: 11 cases are never graded
     in this lane (events past block 75), as in the committed record.
   - `fixed-model` — verification 99 PASS / 3 guarded NOT_RUN / 0 FAILED,
     challenge exit 2 (oracle absent): **NOT_RUN**.
   - `oracle-identity` — oracle absent: **NOT_RUN**.
   The four H07 stress goldens were re-rendered through the new module
   bytes during that run and are byte-identical; `evidence/h07-core/stress/
   manifest.json` now pins the DR-0016 model identity (its segment files
   are unchanged). **Not re-run here, not claimed:** the H07 Verilator
   battery (`evidence/h07-core/results-*.json`) and `cases.json`, which
   still name the DR-0007 model identity and stay STALE. Since the vectors
   are byte-identical, re-running them is expected to reproduce their
   recorded results; an expectation is not a run. No evidence file was
   re-pinned without a run behind it.

7. **Ratification gate.** This DR is *Proposed* by the builder. For the
   first time the committed release carries a challenge record with no
   `AGREE_EXACT` row, three of its rows were retained rather than
   re-rendered, and `tests/test_n08_release.py::TestChallengeRecord` gained
   a NOT_RUN state alongside its unchanged AGREE_EXACT assertions. Each of
   those changes what "the frozen release" means repository-wide, so
   **operator ratification is required before merge**; until then this PR
   holds at judge approval. This is the mechanism DR-0011 and DR-0012 used.

## Consequences

- **Enables:** bank export that refuses what it cannot represent, so a
  decoded voice with feedback 8–15 can no longer damage key sync on the way
  into a bank.
- **Forbids:** (a) citing bundle `81bcc43c…` as the current release after
  merge; (b) stating claim 2 for bundle `14b2ab79…` until the challenge is
  re-run on an oracle-equipped host; (c) citing the H07 Verilator battery or
  any H-series result not named in Decision 6 as current against this
  bundle; (d) treating the 21/21 byte-identity chain as an oracle comparison.
- **Requires:** an archive-equipped verification of `dev32-03/06/30` and an
  oracle-equipped challenge run against `14b2ab79…`, both recorded, to
  complete the re-freeze (#279). If either reports a FAIL or
  MODEL_MISMATCH, that is a bounded finding: record it, do not retune, do
  not swap cases, and escalate.
- **Tooling:** `tools/n08_build_release.py --retain-from` and the
  `--record-not-run` path of `tools/n08_challenge.py` (opt-in: the default
  absent-oracle behavior — exit 2, no record, no skip token — is unchanged).
  Both carry live negative controls in `tests/test_n08_release.py`.
- **STALE when this changes:** any further byte change to a pinned model
  module, to the preregistration or to the numeric profile invalidates this
  bundle again (DR-0007 STALE rules, unchanged).
- **Not changed on purpose:** `corpus/archive-catalogs/alltheweb-catalog.json`
  records `run.codec_sha256 = 4c373c7f…` — the codec that produced the
  catalog. It is provenance of a past run and stays as recorded.

## Evidence

Retained under `evidence/issue-342-feedback-mask/`; all runs on the Linux
dispatch worker (python 3.12.3) at base revision `54f4161a`, 2026-12-27.

| file | what it shows |
|---|---|
| `sysex-before.txt` | the 5 new boundary cases against the unmodified codec: 17 failures, every one `SysexError not raised` (export succeeds) |
| `sysex-after.txt` | the same suite with the fix: `Ran 37 tests … OK` |
| `rerender-on-fixed-tree.txt` | fixed tree vs the DR-0007 manifest: 99 passed, 3 NOT_RUN (archive), 1 FAIL = the model-identity STALE rule; no re-render mismatch |
| `refreeze-build.txt` | `n08_build_release.py --retain-from …`: 51 vectors, 3 retained, bundle `14b2ab79…` |
| `refreeze-vectors-byte-identity.txt` | 51/51 vectors `diff -r` clean; manifest field comparison; 21/21 challenge chain |
| `refreeze-mutations.txt` | 5/5 mutations detected, bound to the new bundle |
| `refreeze-challenge.txt` | verification 99 PASS / 3 NOT_RUN / 0 FAIL; challenge 21 NOT_RUN, exit 2 |
| `stamp-fixed-model-oracle-identity.txt` | the two cheap capability re-stamps on this tree: both NOT_RUN with fresh coverage (oracle absent) |
| `stamp-rtl-exact.txt` | the `rtl-exact` capability re-stamp on this tree: 23/23 graded Icarus cases PASS bit-exact against the re-frozen vectors (85,952 samples), both mutant controls detected at the recorded divergences, node NOT_RUN (11 cases never graded in this lane) |
| `test-fast.txt` | the DR-0009 fast lane at this revision |

Claim boundary: this record re-establishes claim-1 material (the vectors
are the RTL oracle) byte-for-byte and shows the Icarus lane bit-exact
against it; it leaves claim 2 unevaluated on the new bundle. It makes no
synthesis, fit, original-DX7 fidelity or musical claim.
