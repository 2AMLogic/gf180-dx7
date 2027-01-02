# Independent oracle rebuild (supporting evidence)

The R02 binary (`6e17a540…`) is unpublished. Neither it nor its source
repository was found on the operator Mac used here or on GitHub. An independent wrapper was
therefore written outside this repository from the published oracle protocol,
the documented wrapper behaviours (N06, N07, R06) and the R01-pinned Dexed
source. It is GPL-3.0-or-later and is not committed here; the JSON files record
its source hashes.

**The rebuilt binary does not match the R02 pin, so it stamps nothing.** The
pin is unchanged, and `tools/oracle_rebuild_check.py` is not a capability
check. `oracle-identity`, `renderer`, `traces`, `corpus-dev32` and
`fixed-model` still need either the original binary or a reviewed R02 re-pin.

| Record | Build | Result |
| --- | --- | --- |
| `linux-clang18.json` | Ubuntu clang 18.1.3, the R01 toolchain, amd64 container | 52 of 52 byte-identical |
| `macos-appleclang.json` | Apple clang 21.0.0, arm64 | 52 of 52 byte-identical |
| `control-upstream-transpose.json` | Linux build with upstream patch transpose restored | `perf-transpose-12` differs at sample 2384, as R06 predicts |

The 52 rows are the 21 preregistered challenge cases, the 30 development cases
and the R02 smoke render. The smoke row also runs the R05 traced-versus-untraced
gate and matches the committed deterministic trace columns. Building twice with
the pinned compiler gave the same binary.

Limits:

- The comparison is against committed vectors. The model was re-rendered
  separately by `tools/n08_challenge.py --verify-release`.
- The wrapper was not blind. Its first version misread the `pb <lsb> <msb>`
  event and differed on two pitch-bend cases; it was corrected to the documented
  grammar, and the vectors were not touched.
- The historical wrapper's two known departures from Dexed (no patch transpose,
  no sine-table initialisation) are reproduced on purpose, so agreement here is
  agreement with that wrapper's behaviour.
- The dev32 voices came from a later public copy of the collection (sha256
  `8ae6007e…`), not the pinned archive. Each voice matched its dev32 canonical
  hash and the release manifest's `patch_sha256`. The copy is not used for #290.
- Dexed agreement is not original-DX7 fidelity.

```sh
python3 tools/oracle_rebuild_check.py --oracle <binary> --source <wrapper.cpp> \
    --voice-archive <zip> --json <record.json>
```
