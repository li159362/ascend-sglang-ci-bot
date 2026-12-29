# Daily Cross-Workflow Summary — 2026-12-29

**Snapshot**: facts from 2 workflows (2 runs): `nightly-test-npu.yml`, `nightly-pr-test-npu.yml` · notes from OpenCode (`火山AI网关/dashscope/deepseek-v4.1-flash`) · only completed scheduled/main runs · no auto-rerun · times/dates: Asia/Shanghai (UTC+8)

## TL;DR
🔴 RED · **5 problems** · notes cover **5**
- **New**: 3 new nightly failures (HiCache mooncake hit-rate, kimi_k3 prefill, glm_5_3 DCP GPQA) plus 2 persistent failures (kimi_k3 decode-prefix latency and deepseek_v4_pro GPQA accuracy 0.0).
- **Better**: nightly-pr-test-npu.yml run 52375616178 succeeded with 0 failed jobs.
- deepseek_v4_pro GPQA reports 0.0 accuracy on 4 consecutive nights since 2026-12-26
- kimi_k3 decode-prefix latency is 72.3 vs threshold 31.0 on 4 consecutive nights since 2026-12-26

👉 **Today's ask**:
1. Inspect the deepseek_v4_pro GPQA job log to see why accuracy is exactly 0.0 (https://github.com/sgl-project/sglang/actions/runs/52332886488/job/161934431332).
2. Bisect the 92-commit range 6512f42f98...29b0d26f62 for the kimi_k3 decode-prefix latency regression (https://github.com/sgl-project/sglang/actions/runs/52332886488/job/162150092181).
3. Check the new kimi_k3 prefill and glm_5_3 DCP GPQA job logs for script-level errors and whether they rerun clean (https://github.com/sgl-project/sglang/actions/runs/52332886488/job/162134269286).

## Workflow status

| Workflow | Run | Failed jobs | Excluded | Result |
|---|---|---:|---:|---|
| `nightly-test-npu.yml` | [52332886488](https://github.com/sgl-project/sglang/actions/runs/52332886488) | 5 | 1 | `failure` |
| `nightly-pr-test-npu.yml` | [52375616178](https://github.com/sgl-project/sglang/actions/runs/52375616178) | 0 | 5 | `success` |

## Failures by problem

### <!-- R1d940b06 --> HiCache mooncake 16p benchmark only completed 95 of 96 requests — `test` · new

- **Status** `[FACT]`: new; errors: `AssertionError: 95 != 96 : only 95/96 benchmark requests succeeded`
- **Job**: [multi-node-poc-hicache (test_npu_glm_5_3_flash_w8a8_1p1d_16p_mooncake, test/registered/npu/basic_... / test_npu_glm_5_3_flash_w8a8_1p1d_16p_mooncake](https://github.com/sgl-project/sglang/actions/runs/52332886488/job/162174320313) (hardware=a3)
- **History**: last pass 52134850847 → first fail 52332886488; occurrences=1
- **Commit range**: [699b344fc7...c986253d15](https://github.com/sgl-project/sglang/compare/699b344fc796b024ac3a96d2e6a167d23645d96d...c986253d154ce5ef53346d18f13163242b45aa61) (105 commits; candidates not causal)
- **Top hypothesis** `[LOW]`: One of 96 benchmark requests failed in the multi-node HiCache mooncake run; the assertion fires on a single-request shortfall, which is consistent with a transient request error rather than a deterministic regression.
  - **Disconfirming**: All prior recorded runs passed, and the 105-commit range cannot be ruled out for a real change affecting one request.
- **Suggested triage**: Open the job log for the failed request and check for a timeout or server-side error; rerun to see if 95/96 reproduces.
- **AI evidence**: https://github.com/sgl-project/sglang/actions/runs/52332886488/job/162174320313 · https://github.com/sgl-project/sglang/compare/699b344fc796b024ac3a96d2e6a167d23645d96d...c986253d154ce5ef53346d18f13163242b45aa61 · https://github.com/sgl-project/sglang/blob/c986253d154ce5ef53346d18f13163242b45aa61/test/registered/npu/basic_function/HiCache/mooncake/test_npu_glm_5_3_flash_w8a8_1p1d_16p_mooncake.py · https://github.com/sgl-project/sglang/actions/runs/52134850847

| Job | Test file | Test function | Error (one line) |
|---|---|---|---|
| [multi-node-poc-hicache (test_npu_glm_5_3_flash_w8a8_1p1d_16p_mooncake, test/registered/npu/basic_... / test_npu_glm_5_3_flash_w8a8_1p1d_16p_mooncake](https://github.com/sgl-project/sglang/actions/runs/52332886488/job/162174320313) | `test/registered/npu/basic_function/HiCache/mooncake/test_npu_glm_5_3_flash_w8a8_1p1d_16p_mooncake.py` | `test_npu_glm_5_3_flash_w8a8_1p1d_16p_l2_l3_hit_rate` | `AssertionError: 95 != 96 : only 95/96 benchmark requests succeeded` |

### <!-- R26166e8d --> kimi_k3 32p decode-prefix latency above threshold on four consecutive nights — `test` · continuing

- **Status** `[FACT]`: continuing; errors: `AssertionError: 72.3 not less than or equal to 31.0`
- **Job**: [multi-node-mix-poc (kimi_k3_w4a8_32p_mix_in128k_out1k_decode_prefix, 4, test/registered/npu/perfo... / kimi_k3_w4a8_32p_mix_in128k_out1k_decode_prefix](https://github.com/sgl-project/sglang/actions/runs/52332886488/job/162150092181) (hardware=a3)
- **History**: last pass 51621171189 → first fail 51811787384; occurrences=4
- **Commit range**: [6512f42f98...29b0d26f62](https://github.com/sgl-project/sglang/compare/6512f42f98969fc425e662618e0898a4554a1ac6...29b0d26f62815a5d2e51cdc7ac3a78ddc9c7db8c) (92 commits; candidates not causal)
- **Top hypothesis** `[LOW]`: Latency is 72.3 against a 31.0 limit; the regression appeared between run 51621171189 and run 51811787384 across the 92-commit range 6512f42f98...29b0d26f62, which includes NPU attention changes (e.g. https://github.com/sgl-project/sglang/commit/c071695923e3a027270fa4c5f9a68468b473e215) but none verified to touch this test path.
  - **Disconfirming**: The persistence over 4 nights argues against pure flakiness, but no commit in the range has been shown to affect kimi_k3 decode-prefix performance.
- **Suggested triage**: Bisect the 6512f42f98...29b0d26f62 range against this benchmark and review NPU attention/quant changes in that window.
- **AI evidence**: https://github.com/sgl-project/sglang/actions/runs/52332886488/job/162150092181 · https://github.com/sgl-project/sglang/compare/6512f42f98969fc425e662618e0898a4554a1ac6...29b0d26f62815a5d2e51cdc7ac3a78ddc9c7db8c · https://github.com/sgl-project/sglang/blob/29b0d26f62815a5d2e51cdc7ac3a78ddc9c7db8c/test/registered/npu/performance/kimi_k3/test_npu_kimi_k3_w4a8_32p_mix_in128k_out1k_decode_prefix.py · https://github.com/sgl-project/sglang/actions/runs/51621171189

| Job | Test file | Test function | Error (one line) |
|---|---|---|---|
| [multi-node-mix-poc (kimi_k3_w4a8_32p_mix_in128k_out1k_decode_prefix, 4, test/registered/npu/perfo... / kimi_k3_w4a8_32p_mix_in128k_out1k_decode_prefix](https://github.com/sgl-project/sglang/actions/runs/52332886488/job/162150092181) | `test/registered/npu/performance/kimi_k3/test_npu_kimi_k3_w4a8_32p_mix_in128k_out1k_decode_prefix.py` | `test_npu_kimi_k3_w4a8_32p_mix_in128k_out1k_decode_prefix` | `AssertionError: 72.3 not less than or equal to 31.0` |

### <!-- R78b74b3a --> kimi_k3 32p prefill test script failed on first nightly run — `test` · new

- **Status** `[FACT]`: new; errors: `script/test failed: The test result was FAILED!`
- **Job**: [multi-node-mix-poc (kimi_k3_w4a8_32p_mix_in128k_out1_prefill, 4, test/registered/npu/performance/... / kimi_k3_w4a8_32p_mix_in128k_out1_prefill](https://github.com/sgl-project/sglang/actions/runs/52332886488/job/162134269286) (hardware=a3)
- **History**: last pass 52134850847 → first fail 52332886488; occurrences=1
- **Commit range**: [699b344fc7...c986253d15](https://github.com/sgl-project/sglang/compare/699b344fc796b024ac3a96d2e6a167d23645d96d...c986253d154ce5ef53346d18f13163242b45aa61) (105 commits; candidates not causal)
- **Top hypothesis** `[LOW]`: The job only reports a generic script/test FAILED; the quoted evidence does not include the underlying assertion, so the failing step inside the test is unknown.
  - **Disconfirming**: The 105-commit range between last pass and first fail has not been checked for changes affecting this test.
- **In-flight fix**: [#62322](https://github.com/sgl-project/sglang/pull/62322)
- **Suggested triage**: Read the full job log to find the concrete assertion or server error in test_npu_kimi_k3_w4a8_32p_mix_in128k_out1_prefill before attributing a cause.
- **AI evidence**: https://github.com/sgl-project/sglang/actions/runs/52332886488/job/162134269286 · https://github.com/sgl-project/sglang/compare/699b344fc796b024ac3a96d2e6a167d23645d96d...c986253d154ce5ef53346d18f13163242b45aa61 · https://github.com/sgl-project/sglang/blob/c986253d154ce5ef53346d18f13163242b45aa61/test/registered/npu/performance/kimi_k3/test_npu_kimi_k3_w4a8_32p_mix_in128k_out1_prefill.py · https://github.com/sgl-project/sglang/actions/runs/52134850847

| Job | Test file | Test function | Error (one line) |
|---|---|---|---|
| [multi-node-mix-poc (kimi_k3_w4a8_32p_mix_in128k_out1_prefill, 4, test/registered/npu/performance/... / kimi_k3_w4a8_32p_mix_in128k_out1_prefill](https://github.com/sgl-project/sglang/actions/runs/52332886488/job/162134269286) | `test/registered/npu/performance/kimi_k3/test_npu_kimi_k3_w4a8_32p_mix_in128k_out1_prefill.py` | `—` | `script/test failed: The test result was FAILED!` |

### <!-- Rcd40d610 --> deepseek_v4_pro GPQA accuracy reports 0.0 on four consecutive nights — `test` · continuing

- **Status** `[FACT]`: continuing; errors: `AssertionError: 0.0 not greater than or equal to 0.9108 : Accuracy check failed. Expected >= 0.9108, Got: 0.0`
- **Job**: [multi-node-poc (deepseek_v4_pro_0813_w4a8_1p1d_32p_gpqa, 2, 2, 1, test/registered/npu/accuracy/de... / deepseek_v4_pro_0813_w4a8_1p1d_32p_gpqa](https://github.com/sgl-project/sglang/actions/runs/52332886488/job/161934431332) (hardware=a3)
- **History**: last pass 51621171189 → first fail 51811787384; occurrences=4
- **Commit range**: [6512f42f98...29b0d26f62](https://github.com/sgl-project/sglang/compare/6512f42f98969fc425e662618e0898a4554a1ac6...29b0d26f62815a5d2e51cdc7ac3a78ddc9c7db8c) (92 commits; candidates not causal)
- **Top hypothesis** `[LOW]`: GPQA accuracy is exactly 0.0 against a >=0.9108 threshold, which suggests the evaluation produced no scored answers (e.g. request/server failure) rather than degraded accuracy; the first fail falls in the 92-commit range 6512f42f98...29b0d26f62.
  - **Disconfirming**: 0.0 could also reflect a broken answer parser or dataset path rather than the PD-disaggregated serving stack; the evidence quotes only the assertion, not the log.
- **Suggested triage**: Inspect the job log for request errors or empty model outputs and check whether the GPQA dataset/parser produced any scored samples.
- **AI evidence**: https://github.com/sgl-project/sglang/actions/runs/52332886488/job/161934431332 · https://github.com/sgl-project/sglang/compare/6512f42f98969fc425e662618e0898a4554a1ac6...29b0d26f62815a5d2e51cdc7ac3a78ddc9c7db8c · https://github.com/sgl-project/sglang/blob/29b0d26f62815a5d2e51cdc7ac3a78ddc9c7db8c/test/registered/npu/accuracy/deepseek_v4_pro/test_npu_deepseek_v4_pro_0813_w4a8_1p1d_32p_gpqa.py · https://github.com/sgl-project/sglang/actions/runs/51621171189

| Job | Test file | Test function | Error (one line) |
|---|---|---|---|
| [multi-node-poc (deepseek_v4_pro_0813_w4a8_1p1d_32p_gpqa, 2, 2, 1, test/registered/npu/accuracy/de... / deepseek_v4_pro_0813_w4a8_1p1d_32p_gpqa](https://github.com/sgl-project/sglang/actions/runs/52332886488/job/161934431332) | `test/registered/npu/accuracy/deepseek_v4_pro/test_npu_deepseek_v4_pro_0813_w4a8_1p1d_32p_gpqa.py` | `test_npu_deepseek_v4_pro_w4a8_pd_sep_gpqa_high` | `AssertionError: 0.0 not greater than or equal to 0.9108 : Accuracy check failed. Expected >= 0.9108, Got: 0.0` |

### <!-- Rde9dfa11 --> glm_5_3 32p DCP GPQA job failed on first run after last pass — `test` · new

- **Status** `[FACT]`: new; errors: `script/test failed: The test result was FAILED!`
- **Job**: [multi-node-poc-accuracy-odd-day (glm_5_3_w8a8_1p1d_32p_dcp_gpqa, 2, 2, 1, test/registered/npu/acc... / glm_5_3_w8a8_1p1d_32p_dcp_gpqa](https://github.com/sgl-project/sglang/actions/runs/52332886488/job/162013462477) (hardware=a3)
- **History**: last pass 51972598113 → first fail 52332886488; occurrences=1
- **Commit range**: [5e7e60ed1a...c986253d15](https://github.com/sgl-project/sglang/compare/5e7e60ed1ad2eb6bd01f959ffd6b85239544dac3...c986253d154ce5ef53346d18f13163242b45aa61) (206 commits; candidates not causal)
- **Top hypothesis** `[LOW]`: The job reports only a generic script/test FAILED; the underlying assertion is not in the quoted evidence, and the odd-day schedule gives sparse history.
  - **Disconfirming**: The 206-commit range 5e7e60ed1a...c986253d15 contains NPU changes but none verified against this test.
- **Suggested triage**: Open the job log to identify the actual failure inside test_npu_glm_5_3_w8a8_1p1d_32p_dcp_gpqa and confirm it is not an infrastructure error.
- **AI evidence**: https://github.com/sgl-project/sglang/actions/runs/52332886488/job/162013462477 · https://github.com/sgl-project/sglang/compare/5e7e60ed1ad2eb6bd01f959ffd6b85239544dac3...c986253d154ce5ef53346d18f13163242b45aa61 · https://github.com/sgl-project/sglang/blob/c986253d154ce5ef53346d18f13163242b45aa61/test/registered/npu/accuracy/glm5_3/test_npu_glm_5_3_w8a8_1p1d_32p_dcp_gpqa.py · https://github.com/sgl-project/sglang/actions/runs/51972598113

| Job | Test file | Test function | Error (one line) |
|---|---|---|---|
| [multi-node-poc-accuracy-odd-day (glm_5_3_w8a8_1p1d_32p_dcp_gpqa, 2, 2, 1, test/registered/npu/acc... / glm_5_3_w8a8_1p1d_32p_dcp_gpqa](https://github.com/sgl-project/sglang/actions/runs/52332886488/job/162013462477) | `test/registered/npu/accuracy/glm5_3/test_npu_glm_5_3_w8a8_1p1d_32p_dcp_gpqa.py` | `—` | `script/test failed: The test result was FAILED!` |

## How this report is generated

- **Facts** are parsed from job logs by code (`npu_ci_bot`); tests are at test file + function level; only completed scheduled/main runs count (in-progress runs are included as an explicitly marked partial snapshot).
- **Time**: report/issue dates and all displayed times use **Asia/Shanghai (UTC+8)**; raw GitHub Actions log timestamps are UTC and are not copied into the report.
- **Notes** are written by an OpenCode agent from facts/evidence, then validated by code: confidence downgraded without evidence; suspect PR requires hypothesis + evidence; no priority words.
- **Timeline gate**: a suspect PR is kept only when its merge commit can explain the first failure (ancestor of the first-failing run's commit, not already in the last pass, and not merged after the first failure); otherwise it is dropped and recorded in validation.
- **Bot does not assign priority, approve, merge, rerun, or dispatch workflows.** No auto-rerun in v1.
- **State**: this issue is the state for the day; comments/edits are idempotent. No PR comments were posted; no rerun/dispatch.

<!-- ci-monitor-job-clusters:v1 {"clusters": {"R1d940b06": [162174320313], "R26166e8d": [162150092181], "R78b74b3a": [162134269286], "Rcd40d610": [161934431332], "Rde9dfa11": [162013462477]}} -->
<!-- ci-monitor-suspect-prs:v1 [] -->

*Generated by npu-ci-bot; facts by code, notes by OpenCode, validated by code. No auto-rerun.*
