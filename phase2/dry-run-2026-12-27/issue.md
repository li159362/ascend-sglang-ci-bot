# Daily Cross-Workflow Summary — 2026-12-27

**Snapshot**: facts from `nightly-test-npu.yml` run 52134850847 (commit `699b344fc7`) · notes from OpenCode · only completed scheduled/main runs · no auto-rerun

## TL;DR
🔴 RED · **4 problems** · notes cover **4**
- **New**: First dry-run: 4 NPU failures in run 52134850847 at commit 699b344fc7, all previously passing (last pass 51972598113).
- All 4 failures are on hardware a3 and first appeared in the same run.
- Three of four are accuracy/performance regressions; one (kimi_k3 gpqa) reports only a generic test failure with no assertion.

👉 **Today's ask**:
1. Inspect the failing job logs to get the real assertion/stack for the kimi_k3 gpqa failure.
2. Bisect the 101-commit range between 5e7e60ed1a and 699b344fc7 for each regression.
3. Confirm the deepseek_v4_pro gpqa 0.0 score is an eval/model-load issue, not a code regression.

## Workflow status

| Workflow | Run | Failed jobs | Excluded | Result |
|---|---|---:|---:|---|
| `nightly-test-npu.yml` | [52134850847](https://github.com/sgl-project/sglang/actions/runs/52134850847) | 4 | 1 | `failure` |

## Failures by problem

### <!-- R26166e8d --> kimi_k3 w4a8 decode prefix latency regressed to 74.2 vs 31.0 threshold — `test` · new

- **Status** `[FACT]`: new; errors: `AssertionError: 74.2 not less than or equal to 31.0`
- **Job**: [multi-node-mix-poc (kimi_k3_w4a8_32p_mix_in128k_out1k_decode_prefix, 4, test/registered/npu/perfo... / kimi_k3_w4a8_32p_mix_in128k_out1k_decode_prefix](https://github.com/sgl-project/sglang/actions/runs/52134850847/job/161365501311) (hardware=a3)
- **History**: last pass 51972598113 → first fail 52134850847; occurrences=1
- **Commit range**: [5e7e60ed1a...699b344fc7](https://github.com/sgl-project/sglang/compare/5e7e60ed1ad2eb6bd01f959ffd6b85239544dac3...699b344fc796b024ac3a96d2e6a167d23645d96d) (101 commits; candidates not causal)
- **Top hypothesis** `[LOW]`: Decode-prefix latency nearly doubled above threshold; a scheduler/attention change in the 101-commit range is the likely cause, but none of the in-range commits listed obviously touch the NPU decode path.
  - **Disconfirming**: none of the 20 in-range commits listed are NPU-tagged; they are AMD/scheduler/spec/mem_cache changes with no obvious decode-prefix link.
- **Suggested triage**: Open the job log to confirm the measured metric and whether the slowdown is prefill vs decode; bisect the commit range and rerun this single perf test at a midpoint commit.
- **AI evidence**: https://github.com/sgl-project/sglang/actions/runs/52134850847/job/161365501311 · https://github.com/sgl-project/sglang/compare/5e7e60ed1ad2eb6bd01f959ffd6b85239544dac3...699b344fc796b024ac3a96d2e6a167d23645d96d · https://github.com/sgl-project/sglang/blob/699b344fc796b024ac3a96d2e6a167d23645d96d/test/registered/npu/performance/kimi_k3/test_npu_kimi_k3_w4a8_32p_mix_in128k_out1k_decode_prefix.py

| Job | Test file | Test function | Error (one line) |
|---|---|---|---|
| [multi-node-mix-poc (kimi_k3_w4a8_32p_mix_in128k_out1k_decode_prefix, 4, test/registered/npu/perfo... / kimi_k3_w4a8_32p_mix_in128k_out1k_decode_prefix](https://github.com/sgl-project/sglang/actions/runs/52134850847/job/161365501311) | `test/registered/npu/performance/kimi_k3/test_npu_kimi_k3_w4a8_32p_mix_in128k_out1k_decode_prefix.py` | `test_npu_kimi_k3_w4a8_32p_mix_in128k_out1k_decode_prefix` | `AssertionError: 74.2 not less than or equal to 31.0` |

### <!-- R6b87cc72 --> EPLB min-rebalancing gsm8k accuracy drops to 0.82 vs 0.86 threshold (Qwen3-30B-A3B-w8a8) — `test` · new

- **Status** `[FACT]`: new; errors: `AssertionError: np.float64(0.82) not greater than or equal to 0.86 : Accuracy of /root/.cache/modelscope/hub/models/Qwen/Qwen3-30B-A3B-w8a8 is 0.82, is lower than 0.86`
- **Job**: [nightly-test-8-npu-a3 / nightly-test-8-npu-a3 (0)](https://github.com/sgl-project/sglang/actions/runs/52134850847/job/161209963211) (hardware=a3)
- **History**: last pass 51972598113 → first fail 52134850847; occurrences=1
- **Commit range**: [5e7e60ed1a...699b344fc7](https://github.com/sgl-project/sglang/compare/5e7e60ed1ad2eb6bd01f959ffd6b85239544dac3...699b344fc796b024ac3a96d2e6a167d23645d96d) (101 commits; candidates not causal)
- **Top hypothesis** `[LOW]`: Accuracy fell below the 0.86 threshold; a change to expert-parallel load-balancing (EPLB) rebalancing behavior or the w8a8 quantization path in the 101-commit range may have reduced model accuracy.
  - **Disconfirming**: the in-range commits listed do not mention EPLB or Qwen3 quantization, so the offending change is not yet identified.
- **Suggested triage**: Check the test's rebalancing threshold configuration and whether the w8a8 weights changed; bisect the commit range on this gsm8k accuracy test.
- **AI evidence**: https://github.com/sgl-project/sglang/actions/runs/52134850847/job/161209963211 · https://github.com/sgl-project/sglang/compare/5e7e60ed1ad2eb6bd01f959ffd6b85239544dac3...699b344fc796b024ac3a96d2e6a167d23645d96d · https://github.com/sgl-project/sglang/blob/699b344fc796b024ac3a96d2e6a167d23645d96d/test/registered/npu/basic_function/parallel_strategy/expert_parallelism/test_npu_eplb_min_rebalancing_utilization_threshold.py

| Job | Test file | Test function | Error (one line) |
|---|---|---|---|
| [nightly-test-8-npu-a3 / nightly-test-8-npu-a3 (0)](https://github.com/sgl-project/sglang/actions/runs/52134850847/job/161209963211) | `test/registered/npu/basic_function/parallel_strategy/expert_parallelism/test_npu_eplb_min_rebalancing_utilization_threshold.py` | `test_gsm8k` | `AssertionError: np.float64(0.82) not greater than or equal to 0.86 : Accuracy of /root/.cache/modelscope/hub/models/Qwen/Qwen3-30B-A3B-w8a8 is 0.82, is lower th` |

### <!-- R9bfccee5 --> kimi_k3 w4a8 gpqa accuracy test fails (generic script/test failure) — `test` · new

- **Status** `[FACT]`: new; errors: `script/test failed: The test result was FAILED!`
- **Job**: [multi-node-mix-poc (kimi_k3_w4a8_32p_gpqa, 4, test/registered/npu/accuracy/kimi_k3/test_npu_kimi_... / kimi_k3_w4a8_32p_gpqa](https://github.com/sgl-project/sglang/actions/runs/52134850847/job/161336051410) (hardware=a3)
- **History**: last pass 51972598113 → first fail 52134850847; occurrences=1
- **Commit range**: [5e7e60ed1a...699b344fc7](https://github.com/sgl-project/sglang/compare/5e7e60ed1ad2eb6bd01f959ffd6b85239544dac3...699b344fc796b024ac3a96d2e6a167d23645d96d) (101 commits; candidates not causal)
- **Top hypothesis** `[LOW]`: Only a generic 'test result FAILED' is captured with no assertion, so the actual failure mode is unknown; needs the full job log to determine whether it is an accuracy drop, a crash, or an infra/eval harness error.
  - **Disconfirming**: none found
- **Suggested triage**: Open the job log to extract the real assertion or stack trace; compare against the passing run 51972598113 for the same test.
- **AI evidence**: https://github.com/sgl-project/sglang/actions/runs/52134850847/job/161336051410 · https://github.com/sgl-project/sglang/actions/runs/51972598113 · https://github.com/sgl-project/sglang/blob/699b344fc796b024ac3a96d2e6a167d23645d96d/test/registered/npu/accuracy/kimi_k3/test_npu_kimi_k3_w4a8_32p_gpqa.py

| Job | Test file | Test function | Error (one line) |
|---|---|---|---|
| [multi-node-mix-poc (kimi_k3_w4a8_32p_gpqa, 4, test/registered/npu/accuracy/kimi_k3/test_npu_kimi_... / kimi_k3_w4a8_32p_gpqa](https://github.com/sgl-project/sglang/actions/runs/52134850847/job/161336051410) | `test/registered/npu/accuracy/kimi_k3/test_npu_kimi_k3_w4a8_32p_gpqa.py` | `—` | `script/test failed: The test result was FAILED!` |

### <!-- Rcd40d610 --> deepseek_v4_pro w4a8 pd gpqa accuracy 0.0 vs 0.9108 threshold — `test` · new

- **Status** `[FACT]`: new; errors: `AssertionError: 0.0 not greater than or equal to 0.9108 : Accuracy check failed. Expected >= 0.9108, Got: 0.0`
- **Job**: [multi-node-poc (deepseek_v4_pro_0813_w4a8_1p1d_32p_gpqa, 2, 2, 1, test/registered/npu/accuracy/de... / deepseek_v4_pro_0813_w4a8_1p1d_32p_gpqa](https://github.com/sgl-project/sglang/actions/runs/52134850847/job/161268437350) (hardware=a3)
- **History**: last pass 51972598113 → first fail 52134850847; occurrences=1
- **Commit range**: [5e7e60ed1a...699b344fc7](https://github.com/sgl-project/sglang/compare/5e7e60ed1ad2eb6bd01f959ffd6b85239544dac3...699b344fc796b024ac3a96d2e6a167d23645d96d) (101 commits; candidates not causal)
- **Top hypothesis** `[MEDIUM]`: A 0.0 score suggests the eval produced no valid predictions rather than a small accuracy drop, pointing to a model/eval setup or load failure more than a subtle regression.
  - **Disconfirming**: none found
- **Suggested triage**: Open the job log to check whether the model loaded and eval ran (vs empty predictions); rerun against the last-pass commit to isolate environment vs code.
- **AI evidence**: https://github.com/sgl-project/sglang/actions/runs/52134850847/job/161268437350 · https://github.com/sgl-project/sglang/actions/runs/51972598113 · https://github.com/sgl-project/sglang/blob/699b344fc796b024ac3a96d2e6a167d23645d96d/test/registered/npu/accuracy/deepseek_v4_pro/test_npu_deepseek_v4_pro_0813_w4a8_1p1d_32p_gpqa.py

| Job | Test file | Test function | Error (one line) |
|---|---|---|---|
| [multi-node-poc (deepseek_v4_pro_0813_w4a8_1p1d_32p_gpqa, 2, 2, 1, test/registered/npu/accuracy/de... / deepseek_v4_pro_0813_w4a8_1p1d_32p_gpqa](https://github.com/sgl-project/sglang/actions/runs/52134850847/job/161268437350) | `test/registered/npu/accuracy/deepseek_v4_pro/test_npu_deepseek_v4_pro_0813_w4a8_1p1d_32p_gpqa.py` | `test_npu_deepseek_v4_pro_w4a8_pd_sep_gpqa_high` | `AssertionError: 0.0 not greater than or equal to 0.9108 : Accuracy check failed. Expected >= 0.9108, Got: 0.0` |

## How this report is generated

- **Facts** are parsed from job logs by code (`npu_ci_bot`); tests are at test file + function level; only completed scheduled/main runs count.
- **Notes** are written by an OpenCode agent from facts/evidence, then validated by code: confidence downgraded without evidence; suspect PR requires hypothesis + evidence; no priority words.
- **Bot does not assign priority, approve, merge, rerun, or dispatch workflows.** No auto-rerun in v1.
- **This is a local dry-run.** No GitHub issue was created or edited; no PR comments were posted.

<!-- ci-monitor-job-clusters:v1 {"clusters": {"R26166e8d": [161365501311], "R6b87cc72": [161209963211], "R9bfccee5": [161336051410], "Rcd40d610": [161268437350]}} -->
<!-- ci-monitor-suspect-prs:v1 [] -->

*Dry-run generated by npu-ci-bot Phase 2; no issue was posted.*
