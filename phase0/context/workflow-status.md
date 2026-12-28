# Workflow status — 2026-12-27 (Phase 0 PoC)

## Run 52134850847 — nightly-test-npu.yml

- Event: schedule; branch: main; commit: `699b344fc796b024ac3a96d2e6a167d23645d96d`
- Created: 2026-12-27T16:05:34Z; completed: failure
- Failed jobs:
  - `nightly-test-8-npu-a3 / nightly-test-8-npu-a3 (0)` — job 161209963211 (P1: Qwen3-30B-A3B GSM8K accuracy)
  - multi-node-poc (`deepseek_v4_pro_0813_w4a8_1p1d_32p_gpqa`) — job 161268437350
  - multi-node-mix-poc (`kimi_k3_w4a8_32p_gpqa`, `kimi_k3_w4a8_32p_mix_in128k_out1k_decode_prefix`) — jobs 161336051410, 161365501311
  - `check-all-jobs` (aggregator; not a root-cause job)
- Scope note: this PoC only analyzes P1. Other failures are not included in this evidence pack.
- Last passing run of `nightly-test-8-npu-a3` on scheduled main: run 51972598113 (2026-12-26 16:05 UTC, commit `5e7e60ed1a`).
