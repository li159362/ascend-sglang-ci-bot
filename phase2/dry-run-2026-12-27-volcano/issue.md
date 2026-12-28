# Daily Cross-Workflow Summary — 2026-12-27

**Snapshot**: facts from `nightly-test-npu.yml` run 52134850847 (commit `699b344fc7`) · notes from OpenCode · only completed scheduled/main runs · no auto-rerun

## TL;DR
🔴 RED · **4 problems** · notes cover **4**
- **Since the last update**: First dry-run; no previous summary.
- **New**: Four A3 tests failed for the first time in run 52134850847: Qwen3-30B-A3B EPLB gsm8k accuracy 0.82 vs 0.86, DeepSeek-V4-Pro 1P1D GPQA-high accuracy 0.0 vs 0.9108, and two Kimi-K3 multi-node cases (perf TPOT 74.2 ms vs 31 ms gate; GPQA script failure).
- All four failing jobs ran on A3 with modelslim-quantized models against commit 699b344f.
- Two Kimi-K3 failures and the DeepSeek-V4-Pro failure share the 101-commit range 5e7e60ed1a...699b344fc7 after five passing nightly runs.

👉 **Today's ask**:
1. Rerun the four failed jobs in run 52134850847 to separate reproducible failures from transient environment issues: https://github.com/sgl-project/sglang/actions/runs/52134850847
2. Retrieve the pod logs for DeepSeek-V4-Pro job 161268437350 and Kimi-K3 job 161336051410 to capture the inner assertion and any request/generation errors: https://github.com/sgl-project/sglang/actions/runs/52134850847/job/161268437350 and https://github.com/sgl-project/sglang/actions/runs/52134850847/job/161336051410
3. Inspect the 101 commits between last pass 51972598913-era commit 5e7e60ed1a and first fail 699b344fc7, prioritizing NPU attention/KV-pool/spec-decode changes if failures reproduce: https://github.com/sgl-project/sglang/compare/5e7e60ed1ad2eb6bd01f959ffd6b85239544dac3...699b344fc796b024ac3a96d2e6a167d23645d96d
4. Check the EPLB gsm8k eval output in job 161209963211 for request errors before treating 0.82 as a real accuracy regression: https://github.com/sgl-project/sglang/actions/runs/52134850847/job/161209963211

## Workflow status

| Workflow | Run | Failed jobs | Excluded | Result |
|---|---|---:|---:|---|
| `nightly-test-npu.yml` | [52134850847](https://github.com/sgl-project/sglang/actions/runs/52134850847) | 4 | 1 | `failure` |

## Failures by problem

### <!-- R26166e8d --> Kimi-K3 W4A8 32p 128k decode-prefix perf test misses TPOT gate (74.2 ms vs 31 ms) — `test` · new

- **Status** `[FACT]`: new; errors: `AssertionError: 74.2 not less than or equal to 31.0`
- **Job**: [multi-node-mix-poc (kimi_k3_w4a8_32p_mix_in128k_out1k_decode_prefix, 4, test/registered/npu/perfo... / kimi_k3_w4a8_32p_mix_in128k_out1k_decode_prefix](https://github.com/sgl-project/sglang/actions/runs/52134850847/job/161365501311) (hardware=a3)
- **History**: last pass 51972598113 → first fail 52134850847; occurrences=1
- **Commit range**: [5e7e60ed1a...699b344fc7](https://github.com/sgl-project/sglang/compare/5e7e60ed1ad2eb6bd01f959ffd6b85239544dac3...699b344fc796b024ac3a96d2e6a167d23645d96d) (101 commits; candidates not causal)
- **Top hypothesis** `[LOW]`: Mean TPOT was 74.2 ms against a 31.0 ms gate (30 ms + 1 ms tolerance), a 2.4x miss, while the previous five nightly runs passed. A uniform slowdown that large is more consistent with a decode-path or environment regression than measurement drift, but the context has no per-step timing or pod log to separate draft/target graph, cache hit rate, or node issue.
  - **Disconfirming**: No step-level timing or pod log is available to attribute the slowdown to code rather than an A3 node/resource issue, and no single commit in the range is tied to this test by the provided evidence.
- **Suggested triage**: Rerun job 161365501311 to check reproducibility; if it repeats, compare pod logs for CUDA-graph capture, DSPARK draft timing, prefix-cache hit rate and per-step latency, then bisect the 101-commit range from 51972598113 to 52134850847.
- **AI evidence**: https://github.com/sgl-project/sglang/actions/runs/52134850847/job/161365501311 · https://github.com/sgl-project/sglang/actions/runs/52134850847 · https://github.com/sgl-project/sglang/actions/runs/51972598113 · https://github.com/sgl-project/sglang/compare/5e7e60ed1ad2eb6bd01f959ffd6b85239544dac3...699b344fc796b024ac3a96d2e6a167d23645d96d · https://github.com/sgl-project/sglang/blob/699b344fc796b024ac3a96d2e6a167d23645d96d/test/registered/npu/performance/kimi_k3/test_npu_kimi_k3_w4a8_32p_mix_in128k_out1k_decode_prefix.py

| Job | Test file | Test function | Error (one line) |
|---|---|---|---|
| [multi-node-mix-poc (kimi_k3_w4a8_32p_mix_in128k_out1k_decode_prefix, 4, test/registered/npu/perfo... / kimi_k3_w4a8_32p_mix_in128k_out1k_decode_prefix](https://github.com/sgl-project/sglang/actions/runs/52134850847/job/161365501311) | `test/registered/npu/performance/kimi_k3/test_npu_kimi_k3_w4a8_32p_mix_in128k_out1k_decode_prefix.py` | `test_npu_kimi_k3_w4a8_32p_mix_in128k_out1k_decode_prefix` | `AssertionError: 74.2 not less than or equal to 31.0` |

### <!-- R6b87cc72 --> Qwen3-30B-A3B-w8a8 EPLB gsm8k accuracy 0.82 falls below 0.86 threshold — `test` · new

- **Status** `[FACT]`: new; errors: `AssertionError: np.float64(0.82) not greater than or equal to 0.86 : Accuracy of /root/.cache/modelscope/hub/models/Qwen/Qwen3-30B-A3B-w8a8 is 0.82, is lower than 0.86`
- **Job**: [nightly-test-8-npu-a3 / nightly-test-8-npu-a3 (0)](https://github.com/sgl-project/sglang/actions/runs/52134850847/job/161209963211) (hardware=a3)
- **History**: last pass 51972598113 → first fail 52134850847; occurrences=1
- **Commit range**: [5e7e60ed1a...699b344fc7](https://github.com/sgl-project/sglang/compare/5e7e60ed1ad2eb6bd01f959ffd6b85239544dac3...699b344fc796b024ac3a96d2e6a167d23645d96d) (101 commits; candidates not causal)
- **Top hypothesis** `[LOW]`: The gsm8k score was 0.82 against the 0.86 threshold, a 4-point shortfall that failed on both attempts, while the other two tests in the same job passed. This is consistent with either a real accuracy regression or systematic eval/request failures, but the context has no per-example output or server log to distinguish them.
  - **Disconfirming**: Five previous nightly runs passed this test and the other two tests in job 161209963211 passed in this run, which argues against a broad runner outage; no code path in the commit range is tied to this test by evidence.
- **Suggested triage**: Inspect the failed attempt's gsm8k report and server logs for request errors or malformed completions; rerun the EPLB test to check whether 0.82 repeats before bisecting the commit range.
- **AI evidence**: https://github.com/sgl-project/sglang/actions/runs/52134850847/job/161209963211 · https://github.com/sgl-project/sglang/actions/runs/52134850847 · https://github.com/sgl-project/sglang/actions/runs/51972598113 · https://github.com/sgl-project/sglang/compare/5e7e60ed1ad2eb6bd01f959ffd6b85239544dac3...699b344fc796b024ac3a96d2e6a167d23645d96d · https://github.com/sgl-project/sglang/blob/699b344fc796b024ac3a96d2e6a167d23645d96d/test/registered/npu/basic_function/parallel_strategy/expert_parallelism/test_npu_eplb_min_rebalancing_utilization_threshold.py

| Job | Test file | Test function | Error (one line) |
|---|---|---|---|
| [nightly-test-8-npu-a3 / nightly-test-8-npu-a3 (0)](https://github.com/sgl-project/sglang/actions/runs/52134850847/job/161209963211) | `test/registered/npu/basic_function/parallel_strategy/expert_parallelism/test_npu_eplb_min_rebalancing_utilization_threshold.py` | `test_gsm8k` | `AssertionError: np.float64(0.82) not greater than or equal to 0.86 : Accuracy of /root/.cache/modelscope/hub/models/Qwen/Qwen3-30B-A3B-w8a8 is 0.82, is lower th` |

### <!-- R9bfccee5 --> Kimi-K3 W4A8 32p GPQA multi-node script fails without assertion detail — `test` · new

- **Status** `[FACT]`: new; errors: `script/test failed: The test result was FAILED!`
- **Job**: [multi-node-mix-poc (kimi_k3_w4a8_32p_gpqa, 4, test/registered/npu/accuracy/kimi_k3/test_npu_kimi_... / kimi_k3_w4a8_32p_gpqa](https://github.com/sgl-project/sglang/actions/runs/52134850847/job/161336051410) (hardware=a3)
- **History**: last pass 51972598113 → first fail 52134850847; occurrences=1
- **Commit range**: [5e7e60ed1a...699b344fc7](https://github.com/sgl-project/sglang/compare/5e7e60ed1ad2eb6bd01f959ffd6b85239544dac3...699b344fc796b024ac3a96d2e6a167d23645d96d) (101 commits; candidates not causal)
- **Top hypothesis** `[LOW]`: Job 161336051410 failed through the E2E harness raising 'The test result was FAILED!', and neither the context nor the job annotations identify which test in the file failed (the file also defines an L2/L3 hit-rate bench). The Kimi-K3 W4A8 path uses hybrid linear attention and HiCache L2/L3, and the commit range contains changes in mamba/KDA and draft/HiCache areas, but no link to this failure is established.
  - **Disconfirming**: No inner pod log or assertion line is available, and the same harness wording is used for unrelated failures, so neither the failing test function nor a cause is confirmed.
- **Suggested triage**: Retrieve the pod logs referenced in job 161336051410 to identify the failing test function and assertion; if generation/accuracy is affected, check the mamba/KDA commits in range (e.g. 82e470d86b) and if cache metrics are affected, check the draft/HiCache pool refactors (e.g. 05de8d791e).
- **AI evidence**: https://github.com/sgl-project/sglang/actions/runs/52134850847/job/161336051410 · https://github.com/sgl-project/sglang/actions/runs/52134850847 · https://github.com/sgl-project/sglang/actions/runs/51972598113 · https://github.com/sgl-project/sglang/compare/5e7e60ed1ad2eb6bd01f959ffd6b85239544dac3...699b344fc796b024ac3a96d2e6a167d23645d96d · https://github.com/sgl-project/sglang/blob/699b344fc796b024ac3a96d2e6a167d23645d96d/test/registered/npu/accuracy/kimi_k3/test_npu_kimi_k3_w4a8_32p_gpqa.py

| Job | Test file | Test function | Error (one line) |
|---|---|---|---|
| [multi-node-mix-poc (kimi_k3_w4a8_32p_gpqa, 4, test/registered/npu/accuracy/kimi_k3/test_npu_kimi_... / kimi_k3_w4a8_32p_gpqa](https://github.com/sgl-project/sglang/actions/runs/52134850847/job/161336051410) | `test/registered/npu/accuracy/kimi_k3/test_npu_kimi_k3_w4a8_32p_gpqa.py` | `—` | `script/test failed: The test result was FAILED!` |

### <!-- Rcd40d610 --> DeepSeek-V4-Pro W4A8 1P1D GPQA-high accuracy drops to 0.0 (expected >= 0.9108) — `test` · new

- **Status** `[FACT]`: new; errors: `AssertionError: 0.0 not greater than or equal to 0.9108 : Accuracy check failed. Expected >= 0.9108, Got: 0.0`
- **Job**: [multi-node-poc (deepseek_v4_pro_0813_w4a8_1p1d_32p_gpqa, 2, 2, 1, test/registered/npu/accuracy/de... / deepseek_v4_pro_0813_w4a8_1p1d_32p_gpqa](https://github.com/sgl-project/sglang/actions/runs/52134850847/job/161268437350) (hardware=a3)
- **History**: last pass 51972598113 → first fail 52134850847; occurrences=1
- **Commit range**: [5e7e60ed1a...699b344fc7](https://github.com/sgl-project/sglang/compare/5e7e60ed1ad2eb6bd01f959ffd6b85239544dac3...699b344fc796b024ac3a96d2e6a167d23645d96d) (101 commits; candidates not causal)
- **Top hypothesis** `[LOW]`: Accuracy was exactly 0.0 against the 0.9108 check, which points to empty or failed generations rather than a marginal quality drop, but the inner pod logs are not in the context. dce7d11ff7 (PR #59149) changes the NPU DeepSeek-V4 attention/multi-stream prepare path and enables decoder SWA replay for low-ratio layers on A3 shortly before this run, a plausible way to corrupt decode output, but this is not confirmed.
  - **Disconfirming**: The commit is titled for DeepSeek-V4.1 while this test runs DeepSeek-V4-Pro-0813, and for non-V4.1 layers the code retains the previous multi-stream condition; no pod log shows request errors or corrupted output.
- **Suggested triage**: Retrieve the pod logs for job 161268437350 (prefill/decode/server logs) to confirm whether generations were empty, timed out, or produced corrupted answers; if corrupted, check whether dce7d11ff7 is present in a rerun of the same test at 5e7e60ed1a versus 699b344fc7.
- **AI evidence**: https://github.com/sgl-project/sglang/actions/runs/52134850847/job/161268437350 · https://github.com/sgl-project/sglang/actions/runs/52134850847 · https://github.com/sgl-project/sglang/actions/runs/51972598113 · https://github.com/sgl-project/sglang/commit/dce7d11ff7638b62551a0adc62c8622ad0344a51 · https://github.com/sgl-project/sglang/compare/5e7e60ed1ad2eb6bd01f959ffd6b85239544dac3...699b344fc796b024ac3a96d2e6a167d23645d96d · https://github.com/sgl-project/sglang/blob/699b344fc796b024ac3a96d2e6a167d23645d96d/test/registered/npu/accuracy/deepseek_v4_pro/test_npu_deepseek_v4_pro_0813_w4a8_1p1d_32p_gpqa.py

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
