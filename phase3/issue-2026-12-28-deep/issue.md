# Daily Cross-Workflow Summary — 2026-12-28

**Snapshot**: facts from 2 workflows (3 runs): `nightly-test-npu.yml`, `nightly-pr-test-npu.yml` · notes from OpenCode (`火山AI网关/dashscope/deepseek-v4.1-flash`) + per-problem deep analysis · only completed scheduled/main runs · no auto-rerun · times/dates: Asia/Shanghai (UTC+8)

## TL;DR
🔴 RED · **5 problems** · notes cover **4**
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
| `nightly-pr-test-npu.yml` | [52164543901](https://github.com/sgl-project/sglang/actions/runs/52164543901) | 0 | 5 | `success` |
| `nightly-pr-test-npu.yml` | [52254540360](https://github.com/sgl-project/sglang/actions/runs/52254540360) | 1 | 5 | `failure` |

## Failures by problem

### <!-- R26166e8d --> kimi_k3 w4a8 decode prefix latency regressed to 74.2 vs 31.0 threshold — `test` · continuing

- **Status** `[FACT]`: continuing; errors: `AssertionError: 74.2 not less than or equal to 31.0`
- **Job**: [multi-node-mix-poc (kimi_k3_w4a8_32p_mix_in128k_out1k_decode_prefix, 4, test/registered/npu/perfo... / kimi_k3_w4a8_32p_mix_in128k_out1k_decode_prefix](https://github.com/sgl-project/sglang/actions/runs/52134850847/job/161365501311) (hardware=a3)
- **History**: last pass 51621171189 → first fail 51811787384; occurrences=3
- **Commit range**: [6512f42f98...29b0d26f62](https://github.com/sgl-project/sglang/compare/6512f42f98969fc425e662618e0898a4554a1ac6...29b0d26f62815a5d2e51cdc7ac3a78ddc9c7db8c) (92 commits; candidates not causal)
- **Top hypothesis** `[LOW]`: Decode-prefix latency nearly doubled above threshold; a scheduler/attention change in the 101-commit range is the likely cause, but none of the in-range commits listed obviously touch the NPU decode path.
  - **Disconfirming**: none of the 20 in-range commits listed are NPU-tagged; they are AMD/scheduler/spec/mem_cache changes with no obvious decode-prefix link.
- **Suspect PR**: [#50376](https://github.com/sgl-project/sglang/pull/50376) @ `cc617d8638` `[LOW]` — Merged after the last pass and before the first fail. #62440's analysis at commit 29b0d26f shows #50376's per-module NPU empty_cache reduced KV capacity (12,032 vs 139,904 tokens on DeepSeek V4 Pro) in the same first-failing run; this 128k shared-prefix test uses a fixed --mem-fraction-static 0.75 and can lose cache headroom. Disconfirming: #62440 did not test Kimi K3 and no first-fail metric is available.
- **Suspect PR**: [#58280](https://github.com/sgl-project/sglang/pull/58280) @ `c05a797730` `[LOW]` — In range and changes Kimi-K3 mamba/KDA checkpoint tracking and speculative decode-tracking defaults, keeping two checkpoints per path and increasing state/write work. Disconfirming: the test measures decode TPOT and the new policy mainly publishes prompt/finish checkpoints; no Kimi log ties it to 74.2 ms.
- **In-flight fix**: [#62440](https://github.com/sgl-project/sglang/pull/62440)
- **Later fix candidate**: [#62653](https://github.com/sgl-project/sglang/pull/62653) — depends on suspect #53224, which was not accepted/verified
- **Suggested triage**: Open the job log to confirm the measured metric and whether the slowdown is prefill vs decode; bisect the commit range and rerun this single perf test at a midpoint commit.
- **AI evidence**: https://github.com/sgl-project/sglang/actions/runs/52134850847/job/161365501311 · https://github.com/sgl-project/sglang/compare/5e7e60ed1ad2eb6bd01f959ffd6b85239544dac3...699b344fc796b024ac3a96d2e6a167d23645d96d · https://github.com/sgl-project/sglang/blob/699b344fc796b024ac3a96d2e6a167d23645d96d/test/registered/npu/performance/kimi_k3/test_npu_kimi_k3_w4a8_32p_mix_in128k_out1k_decode_prefix.py · https://github.com/sgl-project/sglang/actions/runs/51811787384/job/160389374318 · https://github.com/sgl-project/sglang/actions/runs/51811787384/job/160228230223 · https://github.com/sgl-project/sglang/compare/6512f42f98969fc425e662618e0898a4554a1ac6...29b0d26f62815a5d2e51cdc7ac3a78ddc9c7db8c · https://github.com/sgl-project/sglang/blob/29b0d26f62815a5d2e51cdc7ac3a78ddc9c7db8c/test/registered/npu/performance/kimi_k3/test_npu_kimi_k3_w4a8_32p_mix_in128k_out1k_decode_prefix.py · https://github.com/sgl-project/sglang/pull/50376 · https://github.com/sgl-project/sglang/pull/62440 · https://github.com/sgl-project/sglang/pull/58280 · https://github.com/sgl-project/sglang/pull/53224 · https://github.com/sgl-project/sglang/pull/62653 · https://github.com/sgl-project/sglang/pull/62322 · https://github.com/sgl-project/sglang/pull/63085

| Job | Test file | Test function | Error (one line) |
|---|---|---|---|
| [multi-node-mix-poc (kimi_k3_w4a8_32p_mix_in128k_out1k_decode_prefix, 4, test/registered/npu/perfo... / kimi_k3_w4a8_32p_mix_in128k_out1k_decode_prefix](https://github.com/sgl-project/sglang/actions/runs/52134850847/job/161365501311) | `test/registered/npu/performance/kimi_k3/test_npu_kimi_k3_w4a8_32p_mix_in128k_out1k_decode_prefix.py` | `test_npu_kimi_k3_w4a8_32p_mix_in128k_out1k_decode_prefix` | `AssertionError: 74.2 not less than or equal to 31.0` |

### <!-- R645ef31d --> test_npu_ascend_backend.py::test_sliding_window_and_context_parallelism_keep_fia — `test` · new

- **Status** `[FACT]`: new; errors: `AttributeError: 'types.SimpleNamespace' object has no attribute 'modelslim_cache_layout'`
- **Job**: [pr-test-npu / extra-a-test-npu](https://github.com/sgl-project/sglang/actions/runs/52254540360/job/161593614536) (hardware=None)
- **History**: last pass 52164543901 → first fail 52254540360; occurrences=1
- **Commit range**: [bc47ea1aa1...87c3d9103c](https://github.com/sgl-project/sglang/compare/bc47ea1aa125e400342095b3cf0e6f550b9614f2...87c3d9103ca9e90efd28232bd8c1bda038586404) (59 commits; candidates not causal)
- **AI notes**: not provided for this problem (facts only).

| Job | Test file | Test function | Error (one line) |
|---|---|---|---|
| [pr-test-npu / extra-a-test-npu](https://github.com/sgl-project/sglang/actions/runs/52254540360/job/161593614536) | `test/registered/unit/npu/attention/test_npu_ascend_backend.py` | `test_sliding_window_and_context_parallelism_keep_fia` | `AttributeError: 'types.SimpleNamespace' object has no attribute 'modelslim_cache_layout'` |

### <!-- R6b87cc72 --> EPLB min-rebalancing gsm8k accuracy drops to 0.82 vs 0.86 threshold (Qwen3-30B-A3B-w8a8) — `test` · new

- **Status** `[FACT]`: new; errors: `AssertionError: np.float64(0.82) not greater than or equal to 0.86 : Accuracy of /root/.cache/modelscope/hub/models/Qwen/Qwen3-30B-A3B-w8a8 is 0.82, is lower than 0.86`
- **Job**: [nightly-test-8-npu-a3 / nightly-test-8-npu-a3 (0)](https://github.com/sgl-project/sglang/actions/runs/52134850847/job/161209963211) (hardware=a3)
- **History**: last pass 51972598113 → first fail 52134850847; occurrences=1
- **Commit range**: [5e7e60ed1a...699b344fc7](https://github.com/sgl-project/sglang/compare/5e7e60ed1ad2eb6bd01f959ffd6b85239544dac3...699b344fc796b024ac3a96d2e6a167d23645d96d) (101 commits; candidates not causal)
- **Top hypothesis** `[LOW]`: Accuracy fell below the 0.86 threshold; a change to expert-parallel load-balancing (EPLB) rebalancing behavior or the w8a8 quantization path in the 101-commit range may have reduced model accuracy.
  - **Disconfirming**: the in-range commits listed do not mention EPLB or Qwen3 quantization, so the offending change is not yet identified.
- **Suggested triage**: Check the test's rebalancing threshold configuration and whether the w8a8 weights changed; bisect the commit range on this gsm8k accuracy test.
- **AI evidence**: https://github.com/sgl-project/sglang/actions/runs/52134850847/job/161209963211 · https://github.com/sgl-project/sglang/compare/5e7e60ed1ad2eb6bd01f959ffd6b85239544dac3...699b344fc796b024ac3a96d2e6a167d23645d96d · https://github.com/sgl-project/sglang/blob/699b344fc796b024ac3a96d2e6a167d23645d96d/test/registered/npu/basic_function/parallel_strategy/expert_parallelism/test_npu_eplb_min_rebalancing_utilization_threshold.py · https://github.com/sgl-project/sglang/actions/runs/52134850847 · https://github.com/sgl-project/sglang/actions/runs/51972598113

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
- **In-flight fix**: [#62653](https://github.com/sgl-project/sglang/pull/62653)
- **Suggested triage**: Open the job log to extract the real assertion or stack trace; compare against the passing run 51972598113 for the same test.
- **AI evidence**: https://github.com/sgl-project/sglang/actions/runs/52134850847/job/161336051410 · https://github.com/sgl-project/sglang/actions/runs/51972598113 · https://github.com/sgl-project/sglang/blob/699b344fc796b024ac3a96d2e6a167d23645d96d/test/registered/npu/accuracy/kimi_k3/test_npu_kimi_k3_w4a8_32p_gpqa.py · https://github.com/sgl-project/sglang/actions/runs/52134850847 · https://github.com/sgl-project/sglang/compare/5e7e60ed1ad2eb6bd01f959ffd6b85239544dac3...699b344fc796b024ac3a96d2e6a167d23645d96d · https://github.com/sgl-project/sglang/pull/62653 · https://github.com/sgl-project/sglang/commit/235fa4ea2b9c22f06292704ef0cd85c42dc19853 · https://github.com/sgl-project/sglang/pull/62487

| Job | Test file | Test function | Error (one line) |
|---|---|---|---|
| [multi-node-mix-poc (kimi_k3_w4a8_32p_gpqa, 4, test/registered/npu/accuracy/kimi_k3/test_npu_kimi_... / kimi_k3_w4a8_32p_gpqa](https://github.com/sgl-project/sglang/actions/runs/52134850847/job/161336051410) | `test/registered/npu/accuracy/kimi_k3/test_npu_kimi_k3_w4a8_32p_gpqa.py` | `—` | `script/test failed: The test result was FAILED!` |

### <!-- Rcd40d610 --> deepseek_v4_pro w4a8 pd gpqa accuracy 0.0 vs 0.9108 threshold — `test` · continuing

- **Status** `[FACT]`: continuing; errors: `AssertionError: 0.0 not greater than or equal to 0.9108 : Accuracy check failed. Expected >= 0.9108, Got: 0.0`
- **Job**: [multi-node-poc (deepseek_v4_pro_0813_w4a8_1p1d_32p_gpqa, 2, 2, 1, test/registered/npu/accuracy/de... / deepseek_v4_pro_0813_w4a8_1p1d_32p_gpqa](https://github.com/sgl-project/sglang/actions/runs/52134850847/job/161268437350) (hardware=a3)
- **History**: last pass 51621171189 → first fail 51811787384; occurrences=3
- **Commit range**: [6512f42f98...29b0d26f62](https://github.com/sgl-project/sglang/compare/6512f42f98969fc425e662618e0898a4554a1ac6...29b0d26f62815a5d2e51cdc7ac3a78ddc9c7db8c) (92 commits; candidates not causal)
- **Top hypothesis** `[MEDIUM]`: A 0.0 score suggests the eval produced no valid predictions rather than a small accuracy drop, pointing to a model/eval setup or load failure more than a subtle regression.
  - **Disconfirming**: none found
- **Suspect PR**: [#50376](https://github.com/sgl-project/sglang/pull/50376) @ `cc617d8638` `[MEDIUM]` — The change adds current_platform.empty_cache() after each module post-load hook in device_loading_context. PR #62440 states that after #50376 the DeepSeek V4 Pro W4A8 nightly on Ascend A3 reported zero accuracy and that the failing job 51811787384/job/160228230223 had only a 10,112-token KV limit, rejecting all 200 requests before generation.
- **In-flight fix**: [#62440](https://github.com/sgl-project/sglang/pull/62440)
- **Suggested triage**: Open the job log to check whether the model loaded and eval ran (vs empty predictions); rerun against the last-pass commit to isolate environment vs code.
- **AI evidence**: https://github.com/sgl-project/sglang/actions/runs/52134850847/job/161268437350 · https://github.com/sgl-project/sglang/actions/runs/51972598113 · https://github.com/sgl-project/sglang/blob/699b344fc796b024ac3a96d2e6a167d23645d96d/test/registered/npu/accuracy/deepseek_v4_pro/test_npu_deepseek_v4_pro_0813_w4a8_1p1d_32p_gpqa.py · https://github.com/sgl-project/sglang/pull/50376 · https://github.com/sgl-project/sglang/commit/cc617d86386d4a40fd541b169e4f9fda1c4b0a8f · https://github.com/sgl-project/sglang/pull/62440 · https://github.com/sgl-project/sglang/commit/ead3da436f5a4e357ba84202834954d4e97b230d · https://github.com/sgl-project/sglang/actions/runs/51811787384/job/160228230223

| Job | Test file | Test function | Error (one line) |
|---|---|---|---|
| [multi-node-poc (deepseek_v4_pro_0813_w4a8_1p1d_32p_gpqa, 2, 2, 1, test/registered/npu/accuracy/de... / deepseek_v4_pro_0813_w4a8_1p1d_32p_gpqa](https://github.com/sgl-project/sglang/actions/runs/52134850847/job/161268437350) | `test/registered/npu/accuracy/deepseek_v4_pro/test_npu_deepseek_v4_pro_0813_w4a8_1p1d_32p_gpqa.py` | `test_npu_deepseek_v4_pro_w4a8_pd_sep_gpqa_high` | `AssertionError: 0.0 not greater than or equal to 0.9108 : Accuracy check failed. Expected >= 0.9108, Got: 0.0` |

## How this report is generated

- **Facts** are parsed from job logs by code (`npu_ci_bot`); tests are at test file + function level; only completed scheduled/main runs count (in-progress runs are included as an explicitly marked partial snapshot).
- **Time**: report/issue dates and all displayed times use **Asia/Shanghai (UTC+8)**; raw GitHub Actions log timestamps are UTC and are not copied into the report.
- **Notes** are written by an OpenCode agent from facts/evidence, then validated by code: confidence downgraded without evidence; suspect PR requires hypothesis + evidence; no priority words.
- **Timeline gate**: a suspect PR is kept only when its merge commit can explain the first failure (ancestor of the first-failing run's commit, not already in the last pass, and not merged after the first failure); otherwise it is dropped and recorded in validation.
- **Deep supplement**: per-problem deep-analysis candidates were merged into the evidence-only notes and passed through the same timeline/PR validation; evidence-only findings (including known fixes) were preserved.
- **Bot does not assign priority, approve, merge, rerun, or dispatch workflows.** No auto-rerun in v1.
- **State**: this issue is the state for the day; comments/edits are idempotent. No PR comments were posted; no rerun/dispatch.

<!-- ci-monitor-job-clusters:v1 {"clusters": {"R26166e8d": [161365501311], "R645ef31d": [161593614536], "R6b87cc72": [161209963211], "R9bfccee5": [161336051410], "Rcd40d610": [161268437350]}} -->
<!-- ci-monitor-suspect-prs:v1 [{"cluster": "R26166e8d", "repo": "sgl-project/sglang", "pr": 50376, "sha": "cc617d86386d4a40fd541b169e4f9fda1c4b0a8f", "confidence": "LOW", "evidence": "Merged after the last pass and before the first fail. #62440's analysis at commit 29b0d26f shows #50376's per-module NPU empty_cache reduced KV capacity (12,032 vs 139,904 tokens on DeepSeek V4 Pro) in the same first-failing run; this 128k shared-prefix test uses a fixed --mem-fraction-static 0.75 and can lose cache headroom. Disconfirming: #62440 did not test Kimi K3 and no first-fail metric is available.", "last_pass_sha": "6512f42f98969fc425e662618e0898a4554a1ac6", "first_fail_sha": "29b0d26f62815a5d2e51cdc7ac3a78ddc9c7db8c", "related_prs": [62440]}, {"cluster": "R26166e8d", "repo": "sgl-project/sglang", "pr": 58280, "sha": "c05a797730205961c3becaf05358ccc6f7606906", "confidence": "LOW", "evidence": "In range and changes Kimi-K3 mamba/KDA checkpoint tracking and speculative decode-tracking defaults, keeping two checkpoints per path and increasing state/write work. Disconfirming: the test measures decode TPOT and the new policy mainly publishes prompt/finish checkpoints; no Kimi log ties it to 74.2 ms.", "last_pass_sha": "6512f42f98969fc425e662618e0898a4554a1ac6", "first_fail_sha": "29b0d26f62815a5d2e51cdc7ac3a78ddc9c7db8c", "related_prs": []}, {"cluster": "Rcd40d610", "repo": "sgl-project/sglang", "pr": 50376, "sha": "cc617d86386d4a40fd541b169e4f9fda1c4b0a8f", "confidence": "MEDIUM", "evidence": "The change adds current_platform.empty_cache() after each module post-load hook in device_loading_context. PR #62440 states that after #50376 the DeepSeek V4 Pro W4A8 nightly on Ascend A3 reported zero accuracy and that the failing job 51811787384/job/160228230223 had only a 10,112-token KV limit, rejecting all 200 requests before generation.", "last_pass_sha": "6512f42f98969fc425e662618e0898a4554a1ac6", "first_fail_sha": "29b0d26f62815a5d2e51cdc7ac3a78ddc9c7db8c", "related_prs": []}] -->

> Validation downgrades: R26166e8d: suspect confidence MEDIUM lowered to hypothesis LOW; Rcd40d610: suspect confidence HIGH lowered to hypothesis MEDIUM

*Generated by npu-ci-bot; facts by code, notes by OpenCode, validated by code. No auto-rerun.*
