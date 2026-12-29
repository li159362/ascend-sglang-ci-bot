# Daily Cross-Workflow Summary — 2026-12-28

**Snapshot**: facts from 2 workflows (3 runs): `nightly-test-npu.yml`, `nightly-pr-test-npu.yml` · notes from OpenCode (`火山AI网关/dashscope/deepseek-v4.1-flash`) · only completed scheduled/main runs · no auto-rerun · times/dates: Asia/Shanghai (UTC+8)

## TL;DR
🔴 RED · **5 problems** · notes cover **5**
- **New**: Two new failures appeared: the Ascend backend unit test for FIA with sliding window/context parallelism and the EPLB Qwen3-30B-A3B-w8a8 accuracy test.
- The two continuing multi-node failures (Kimi K3 decode performance and DeepSeek-V4-Pro PD-separation accuracy) failed again, extending their streak to 3 consecutive nightly runs.
- The Kimi K3 32p GPQA accuracy test newly failed in the same nightly run as the Qwen3-30B-A3B accuracy test.

👉 **Today's ask**:
1. Inspect the extra-a-test-npu failure in https://github.com/sgl-project/sglang/actions/runs/52254540360/job/161593614536 for the missing SimpleNamespace attribute in the test fixture.
2. Check the multi-node failure logs from https://github.com/sgl-project/sglang/actions/runs/52134850847 for shared infrastructure or model-serving issues behind the accuracy 0.0 and performance regressions.
3. Triage the Qwen3-30B-A3B-w8a8 accuracy drop in https://github.com/sgl-project/sglang/actions/runs/52134850847/job/161209963211 using the commit range between the last pass and first fail.

## Workflow status

| Workflow | Run | Failed jobs | Excluded | Result |
|---|---|---:|---:|---|
| `nightly-test-npu.yml` | [52134850847](https://github.com/sgl-project/sglang/actions/runs/52134850847) | 4 | 1 | `failure` |
| `nightly-pr-test-npu.yml` | [52164543901](https://github.com/sgl-project/sglang/actions/runs/52164543901) | 0 | 5 | `success` |
| `nightly-pr-test-npu.yml` | [52254540360](https://github.com/sgl-project/sglang/actions/runs/52254540360) | 1 | 5 | `failure` |

## Failures by problem

### <!-- R26166e8d --> Kimi K3 32p 128k/1k decode performance assertion remains above threshold — `test` · continuing

- **Status** `[FACT]`: continuing; errors: `AssertionError: 74.2 not less than or equal to 31.0`
- **Job**: [multi-node-mix-poc (kimi_k3_w4a8_32p_mix_in128k_out1k_decode_prefix, 4, test/registered/npu/perfo... / kimi_k3_w4a8_32p_mix_in128k_out1k_decode_prefix](https://github.com/sgl-project/sglang/actions/runs/52134850847/job/161365501311) (hardware=a3)
- **History**: last pass 51621171189 → first fail 51811787384; occurrences=3
- **Commit range**: [6512f42f98...29b0d26f62](https://github.com/sgl-project/sglang/compare/6512f42f98969fc425e662618e0898a4554a1ac6...29b0d26f62815a5d2e51cdc7ac3a78ddc9c7db8c) (92 commits; candidates not causal)
- **Top hypothesis** `[LOW]`: Decode latency is 74.2 versus a 31.0 threshold, suggesting either a performance regression introduced between 6512f42f98 and 29b0d26f62 or degraded multi-node test conditions; the evidence does not isolate a specific change.
  - **Disconfirming**: The test passed in runs 51377200404 and 51621171189, but no single commit in the 92-commit range is identified as causing the regression.
- **Suggested triage**: Compare the server logs and profiling metrics in https://github.com/sgl-project/sglang/actions/runs/52134850847/job/161365501311 against the last passing run, and bisect the commit range for multi-node or Kimi decode changes.
- **AI evidence**: https://github.com/sgl-project/sglang/actions/runs/52134850847/job/161365501311 · https://github.com/sgl-project/sglang/compare/6512f42f98969fc425e662618e0898a4554a1ac6...29b0d26f62815a5d2e51cdc7ac3a78ddc9c7db8c · https://github.com/sgl-project/sglang/blob/29b0d26f62815a5d2e51cdc7ac3a78ddc9c7db8c/test/registered/npu/performance/kimi_k3/test_npu_kimi_k3_w4a8_32p_mix_in128k_out1k_decode_prefix.py · https://github.com/sgl-project/sglang/actions/runs/51621171189

| Job | Test file | Test function | Error (one line) |
|---|---|---|---|
| [multi-node-mix-poc (kimi_k3_w4a8_32p_mix_in128k_out1k_decode_prefix, 4, test/registered/npu/perfo... / kimi_k3_w4a8_32p_mix_in128k_out1k_decode_prefix](https://github.com/sgl-project/sglang/actions/runs/52134850847/job/161365501311) | `test/registered/npu/performance/kimi_k3/test_npu_kimi_k3_w4a8_32p_mix_in128k_out1k_decode_prefix.py` | `test_npu_kimi_k3_w4a8_32p_mix_in128k_out1k_decode_prefix` | `AssertionError: 74.2 not less than or equal to 31.0` |

### <!-- R645ef31d --> Ascend backend FIA test fails with missing SimpleNamespace attribute — `test` · new

- **Status** `[FACT]`: new; errors: `AttributeError: 'types.SimpleNamespace' object has no attribute 'modelslim_cache_layout'`
- **Job**: [pr-test-npu / extra-a-test-npu](https://github.com/sgl-project/sglang/actions/runs/52254540360/job/161593614536) (hardware=None)
- **History**: last pass 52164543901 → first fail 52254540360; occurrences=1
- **Commit range**: [bc47ea1aa1...87c3d9103c](https://github.com/sgl-project/sglang/compare/bc47ea1aa125e400342095b3cf0e6f550b9614f2...87c3d9103ca9e90efd28232bd8c1bda038586404) (59 commits; candidates not causal)
- **Top hypothesis** `[LOW]`: The test fixture builds a SimpleNamespace without modelslim_cache_layout, while the code path exercised by the test now reads that attribute, indicating a test/code mismatch introduced in the range bc47ea1aa1...87c3d9103c.
  - **Disconfirming**: No specific commit in the 59-commit range is identified as touching the attribute access or fixture.
- **Suggested triage**: Inspect https://github.com/sgl-project/sglang/actions/runs/52254540360/job/161593614536 and compare the test fixture at commit 87c3d9103c with the backend code that evaluates modelslim_cache_layout.
- **AI evidence**: https://github.com/sgl-project/sglang/actions/runs/52254540360/job/161593614536 · https://github.com/sgl-project/sglang/compare/bc47ea1aa125e400342095b3cf0e6f550b9614f2...87c3d9103ca9e90efd28232bd8c1bda038586404 · https://github.com/sgl-project/sglang/blob/87c3d9103ca9e90efd28232bd8c1bda038586404/test/registered/unit/npu/attention/test_npu_ascend_backend.py · https://github.com/sgl-project/sglang/actions/runs/52164543901

| Job | Test file | Test function | Error (one line) |
|---|---|---|---|
| [pr-test-npu / extra-a-test-npu](https://github.com/sgl-project/sglang/actions/runs/52254540360/job/161593614536) | `test/registered/unit/npu/attention/test_npu_ascend_backend.py` | `test_sliding_window_and_context_parallelism_keep_fia` | `AttributeError: 'types.SimpleNamespace' object has no attribute 'modelslim_cache_layout'` |

### <!-- R6b87cc72 --> EPLB Qwen3-30B-A3B-w8a8 GSM8K accuracy below threshold — `test` · new

- **Status** `[FACT]`: new; errors: `AssertionError: np.float64(0.82) not greater than or equal to 0.86 : Accuracy of /root/.cache/modelscope/hub/models/Qwen/Qwen3-30B-A3B-w8a8 is 0.82, is lower than 0.86`
- **Job**: [nightly-test-8-npu-a3 / nightly-test-8-npu-a3 (0)](https://github.com/sgl-project/sglang/actions/runs/52134850847/job/161209963211) (hardware=a3)
- **History**: last pass 51972598113 → first fail 52134850847; occurrences=1
- **Commit range**: [5e7e60ed1a...699b344fc7](https://github.com/sgl-project/sglang/compare/5e7e60ed1ad2eb6bd01f959ffd6b85239544dac3...699b344fc796b024ac3a96d2e6a167d23645d96d) (101 commits; candidates not causal)
- **Top hypothesis** `[LOW]`: GSM8K accuracy dropped from the expected 0.86 to 0.82 on Qwen3-30B-A3B-w8a8, potentially from a model-path, quantization, or rebalancing change in the 101-commit range 5e7e60ed1a...699b344fc7, or from flaky evaluation conditions.
  - **Disconfirming**: No commit in the range is linked to this test, and a single accuracy measurement does not distinguish a code regression from evaluation noise.
- **Suggested triage**: Recheck the job log in https://github.com/sgl-project/sglang/actions/runs/52134850847/job/161209963211 for evaluation warnings or retries, and inspect NPU/model changes in the range for Qwen3 or EPLB behavior.
- **AI evidence**: https://github.com/sgl-project/sglang/actions/runs/52134850847/job/161209963211 · https://github.com/sgl-project/sglang/compare/5e7e60ed1ad2eb6bd01f959ffd6b85239544dac3...699b344fc796b024ac3a96d2e6a167d23645d96d · https://github.com/sgl-project/sglang/blob/699b344fc796b024ac3a96d2e6a167d23645d96d/test/registered/npu/basic_function/parallel_strategy/expert_parallelism/test_npu_eplb_min_rebalancing_utilization_threshold.py · https://github.com/sgl-project/sglang/actions/runs/51972598113

| Job | Test file | Test function | Error (one line) |
|---|---|---|---|
| [nightly-test-8-npu-a3 / nightly-test-8-npu-a3 (0)](https://github.com/sgl-project/sglang/actions/runs/52134850847/job/161209963211) | `test/registered/npu/basic_function/parallel_strategy/expert_parallelism/test_npu_eplb_min_rebalancing_utilization_threshold.py` | `test_gsm8k` | `AssertionError: np.float64(0.82) not greater than or equal to 0.86 : Accuracy of /root/.cache/modelscope/hub/models/Qwen/Qwen3-30B-A3B-w8a8 is 0.82, is lower th` |

### <!-- R9bfccee5 --> Kimi K3 32p GPQA accuracy test fails without detailed error — `test` · new

- **Status** `[FACT]`: new; errors: `script/test failed: The test result was FAILED!`
- **Job**: [multi-node-mix-poc (kimi_k3_w4a8_32p_gpqa, 4, test/registered/npu/accuracy/kimi_k3/test_npu_kimi_... / kimi_k3_w4a8_32p_gpqa](https://github.com/sgl-project/sglang/actions/runs/52134850847/job/161336051410) (hardware=a3)
- **History**: last pass 51972598113 → first fail 52134850847; occurrences=1
- **Commit range**: [5e7e60ed1a...699b344fc7](https://github.com/sgl-project/sglang/compare/5e7e60ed1ad2eb6bd01f959ffd6b85239544dac3...699b344fc796b024ac3a96d2e6a167d23645d96d) (101 commits; candidates not causal)
- **Top hypothesis** `[LOW]`: The test reported a generic script failure, so the underlying assertion or serving error is unknown; it occurred in the same nightly run and commit range as several other multi-node failures.
  - **Disconfirming**: No specific error message is available in the provided evidence to distinguish an accuracy regression from a launch or infrastructure failure.
- **Suggested triage**: Extract the full test and server logs from https://github.com/sgl-project/sglang/actions/runs/52134850847/job/161336051410 to determine whether accuracy, server startup, or request execution failed.
- **AI evidence**: https://github.com/sgl-project/sglang/actions/runs/52134850847/job/161336051410 · https://github.com/sgl-project/sglang/compare/5e7e60ed1ad2eb6bd01f959ffd6b85239544dac3...699b344fc796b024ac3a96d2e6a167d23645d96d · https://github.com/sgl-project/sglang/blob/699b344fc796b024ac3a96d2e6a167d23645d96d/test/registered/npu/accuracy/kimi_k3/test_npu_kimi_k3_w4a8_32p_gpqa.py · https://github.com/sgl-project/sglang/actions/runs/51972598113

| Job | Test file | Test function | Error (one line) |
|---|---|---|---|
| [multi-node-mix-poc (kimi_k3_w4a8_32p_gpqa, 4, test/registered/npu/accuracy/kimi_k3/test_npu_kimi_... / kimi_k3_w4a8_32p_gpqa](https://github.com/sgl-project/sglang/actions/runs/52134850847/job/161336051410) | `test/registered/npu/accuracy/kimi_k3/test_npu_kimi_k3_w4a8_32p_gpqa.py` | `—` | `script/test failed: The test result was FAILED!` |

### <!-- Rcd40d610 --> DeepSeek-V4-Pro PD-separated GPQA accuracy is zero — `test` · continuing

- **Status** `[FACT]`: continuing; errors: `AssertionError: 0.0 not greater than or equal to 0.9108 : Accuracy check failed. Expected >= 0.9108, Got: 0.0`
- **Job**: [multi-node-poc (deepseek_v4_pro_0813_w4a8_1p1d_32p_gpqa, 2, 2, 1, test/registered/npu/accuracy/de... / deepseek_v4_pro_0813_w4a8_1p1d_32p_gpqa](https://github.com/sgl-project/sglang/actions/runs/52134850847/job/161268437350) (hardware=a3)
- **History**: last pass 51621171189 → first fail 51811787384; occurrences=3
- **Commit range**: [6512f42f98...29b0d26f62](https://github.com/sgl-project/sglang/compare/6512f42f98969fc425e662618e0898a4554a1ac6...29b0d26f62815a5d2e51cdc7ac3a78ddc9c7db8c) (92 commits; candidates not causal)
- **Top hypothesis** `[LOW]`: The zero accuracy suggests the PD-separated serving or request path produced no valid answers, possible due to a regression in PD separation or deployment changes between 6512f42f98 and 29b0d26f62 rather than a small accuracy drift.
  - **Disconfirming**: The provided evidence contains no server or request error details, and the commit range also contains many unrelated changes.
- **Suggested triage**: Inspect the job log in https://github.com/sgl-project/sglang/actions/runs/52134850847/job/161268437350 for prefill/decode startup or request failures, and compare with the last passing run 51621171189.
- **AI evidence**: https://github.com/sgl-project/sglang/actions/runs/52134850847/job/161268437350 · https://github.com/sgl-project/sglang/compare/6512f42f98969fc425e662618e0898a4554a1ac6...29b0d26f62815a5d2e51cdc7ac3a78ddc9c7db8c · https://github.com/sgl-project/sglang/blob/29b0d26f62815a5d2e51cdc7ac3a78ddc9c7db8c/test/registered/npu/accuracy/deepseek_v4_pro/test_npu_deepseek_v4_pro_0813_w4a8_1p1d_32p_gpqa.py · https://github.com/sgl-project/sglang/actions/runs/51621171189

| Job | Test file | Test function | Error (one line) |
|---|---|---|---|
| [multi-node-poc (deepseek_v4_pro_0813_w4a8_1p1d_32p_gpqa, 2, 2, 1, test/registered/npu/accuracy/de... / deepseek_v4_pro_0813_w4a8_1p1d_32p_gpqa](https://github.com/sgl-project/sglang/actions/runs/52134850847/job/161268437350) | `test/registered/npu/accuracy/deepseek_v4_pro/test_npu_deepseek_v4_pro_0813_w4a8_1p1d_32p_gpqa.py` | `test_npu_deepseek_v4_pro_w4a8_pd_sep_gpqa_high` | `AssertionError: 0.0 not greater than or equal to 0.9108 : Accuracy check failed. Expected >= 0.9108, Got: 0.0` |

## How this report is generated

- **Facts** are parsed from job logs by code (`npu_ci_bot`); tests are at test file + function level; only completed scheduled/main runs count (in-progress runs are included as an explicitly marked partial snapshot).
- **Time**: report/issue dates and all displayed times use **Asia/Shanghai (UTC+8)**; raw GitHub Actions log timestamps are UTC and are not copied into the report.
- **Notes** are written by an OpenCode agent from facts/evidence, then validated by code: confidence downgraded without evidence; suspect PR requires hypothesis + evidence; no priority words.
- **Timeline gate**: a suspect PR is kept only when its merge commit can explain the first failure (ancestor of the first-failing run's commit, not already in the last pass, and not merged after the first failure); otherwise it is dropped and recorded in validation.
- **Bot does not assign priority, approve, merge, rerun, or dispatch workflows.** No auto-rerun in v1.
- **State**: this issue is the state for the day; comments/edits are idempotent. No PR comments were posted; no rerun/dispatch.

<!-- ci-monitor-job-clusters:v1 {"clusters": {"R26166e8d": [161365501311], "R645ef31d": [161593614536], "R6b87cc72": [161209963211], "R9bfccee5": [161336051410], "Rcd40d610": [161268437350]}} -->
<!-- ci-monitor-suspect-prs:v1 [] -->

*Generated by npu-ci-bot; facts by code, notes by OpenCode, validated by code. No auto-rerun.*
