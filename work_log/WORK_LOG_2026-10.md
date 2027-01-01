# Work Log Archive — 2026-10

Sections moved byte-for-byte from [WORK_LOG.md](../WORK_LOG.md) by `loom-daemon work-docs archive`.

### 2026-10-31

- **PR #193**: Bump Repo Skills 0.24.7 -> 0.25.1
### 2026-10-27

- **PR #190**: docs: name operator as U05 maintainer of record in reuse catalog
- **Issue #189** (closed): catalog: U05 maintainer of record is the operator (turian departed)
- **Issue #156** (closed): Complete #141 acceptance: maintainer review and missing demo/wave qualification
- **PR #186**: chore(deps): pin klayout-tools 0.8.0 and regenerate signoff records
- **Issue #185** (closed): Bump klayout-tools pin 0.7.0, 7ee09483b748 → 0.8.0

### 2026-10-26

- **PR #183**: chore(deps): bump the github-actions group across 1 directory with 2 updates

### 2026-10-23

- **PR #181**: refactor: share rom_representation across the H01/H05/H06/H07 synth tools
- **Issue #179** (closed): Share rom_representation across h01/h05/h06/h07 synth tools (4 near-identical copies)
- **PR #180**: feat: store bulky run evidence in the artifact store behind public manifests
- **Issue #178** (closed): Adopt the common artifact store for sim evidence (manifests in git, bytes via klt artifact)
- **PR #177**: refactor: share CheckFailure/CouldNotRun across tool scripts
- **Issue #176** (closed): Share CheckFailure/CouldNotRun across 12 tool scripts (byte-identical copies)
- **PR #174**: ci: pin Node to 22.23.4 (Node 20 is end-of-life)
- **Issue #173** (closed): security: pin CI Node to 22.23.4 (node-version 20 is end-of-life)
### 2026-10-21

- **PR #171**: fix: resolve PDK, Dexed, oracle and archive defaults without operator-specific paths
- **Issue #170** (closed): Remove hard-coded /Users/joseph paths: build or resolve the PDK, dexed, dx7-oracle-marki and the DX7_AllTheWeb archive in-repo
- **PR #167**: Bump Repo Skills 0.24.3 -> 0.24.7

### 2026-10-20

- **PR #153**: feat: add klt signoff manifest and attest T1 items 9 and 10
- **Issue #149** (closed): Commit a klt signoff block manifest (kind: digital) and attest T1 items 9 and 10
- **PR #160**: refactor: share host-side frozen-integer helpers between h06 and h07 compare tools
- **Issue #158** (closed): Consolidate duplicated host-side float helpers in h06/h07 compare tools
- **PR #159**: docs: record full-suite run and independent digest re-derivation for #141
- **PR #157**: docs: record #141 completion review, maintainer review BLOCKED

### 2026-10-18

- **PR #155**: feat: add klt functional-verification report for the dx7_core bit-exact suite
- **Issue #150** (closed): T1 item 5 (functional half): emit a klt functional-verification report for the bit-exact RTL-vs-model suite

### 2026-10-17

- **PR #154**: refactor: share iverilog probe and compile/run skeleton across h01/h04/h05/h06
- **PR #148**: refactor: share yosys version probe and run tail across synth tools
- **Issue #152** (closed): Consolidate duplicated iverilog tool_identity/run_sim across h01/h04/h05/h06 compare tools
- **Issue #146** (closed): Share byte-identical yosys_version and run_yosys subprocess tail across the H01–H10/storage-probe synth tools
- **PR #145**: refactor: share sha256 helpers in demo fixtures_dx7 and re-pin adapt record
- **PR #144**: refactor: use shared sha256_file in 19 catalog-only tool and test scripts
- **PR #142**: refactor: share sha256_file helper across five unpinned test suites

### 2026-10-16

- **PR #138**: Bump Repo Skills 0.24.1 -> 0.24.3

### 2026-10-15

- **PR #135**: docs: state Dependabot owns dependency updates in README
- **PR #133**: Bump Repo Skills 0.19.5 -> 0.24.1
- **Issue #134** (closed): Two dependency bots (Renovate and Dependabot) both manage GitHub Actions versions

### 2026-10-13

- **PR #132**: chore(deps): bump the github-actions group across 1 directory with 3 updates
- **PR #131**: Remove Renovate config: Dependabot takes over
- **PR #130**: Dependabot: render dependabot.yml from the org policy

### 2026-10-10

- **PR #128**: renovate: move onto the 2AMLogic org preset

### 2026-10-08

- **Issue #116** (closed): H08: regenerate evidence/h08-chassis/synth_report.json with the #94 hierarchy-total parser (heavy host)

### 2026-10-05

- **PR #125**: refactor: share H07/H08 hierarchy-total Yosys stat parser
- **PR #121**: Deduplicate single-module Yosys stat guards in H01/H04/H05/H06 (#119)
- **Issue #124** (closed): Consolidate H07 and H08 hierarchy-total stat parsers
- **Issue #119** (closed): Deduplicate single-module Yosys stat guards in H01/H04/H05/H06

### 2026-10-04

- **PR #120**: docs(i2s): correct stale I2S timing comments to measured geometry (#118)
- **Issue #118** (closed): Stale I2S timing comments in tb_synth_top.v and dx7_core.v (clk/4, clk/256, '5 clk')

### 2026-10-03

- **PR #117**: docs: amend I2S TX front-end contract to as-built 8/512 22-bit left-justified (#78)
- **PR #115**: evidence(h07): regenerate synth_report.json on the heavy host (#93)
- **Issue #78** (closed): H07/I2S: TX slot geometry deviates from the frozen front-end contract (decision: core fix vs contract amendment)
- **Issue #93** (closed): H07: regenerate synth_report.json on the heavy host with the #82 hierarchy-total parser

### 2026-10-02

- **Issue #91** (closed): H08 (and sibling synth tools) repeat the #82 parse_stat hierarchy bug: chassis report records alg_router's area as the total
