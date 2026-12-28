# Problems — 2026-12-27 (Phase 0 PoC)

## P1 — Qwen3-30B-A3B GSM8K accuracy below 0.86 in nightly-test-8

**notes asked this run** — new problem today (first failure of this job in the observed history).

- Workflow: `nightly-test-npu.yml`
- Event / branch: `schedule` / `main`
- Run: [52134850847](https://github.com/sgl-project/sglang/actions/runs/52134850847) — created 2026-12-27T16:05:34Z, completed failure
- Tested commit: [`699b344fc7`](https://github.com/sgl-project/sglang/commit/699b344fc796b024ac3a96d2e6a167d23645d96d) (2026-12-27)
- Job: [`nightly-test-8-npu-a3 / nightly-test-8-npu-a3 (0)`](https://github.com/sgl-project/sglang/actions/runs/52134850847/job/161209963211) — failure
- Hardware: A3

### Failed tests (facts)

| Test file | Test function | Result |
|---|---|---|
| `test/registered/npu/basic_function/parallel_strategy/expert_parallelism/test_npu_eplb_min_rebalancing_utilization_threshold.py` | `TestEplbMinRebalancingUtilizationThreshold095.test_gsm8k` | failed |

- Error: `AssertionError: np.float64(0.85) not greater than or equal to 0.86 : Accuracy of /root/.cache/modelscope/hub/models/Qwen/Qwen3-30B-A3B-w8a8 is 0.85, is lower than 0.86`
- Retry in the same job: `np.float64(0.82) ... is lower than 0.86`
- The test evaluates `gsm8k` with 200 examples, `num_shots=5`, model `Qwen3-30B-A3B-w8a8`, `--tp-size 8`, `--quantization modelslim`, EPLB enabled; threshold in the test is `accuracy = 0.86`.
- Test file last modified 2026-12-24 in commit [`2bc4165345`](https://github.com/sgl-project/sglang/commit/2bc4165345) — unchanged between the last passing and first failing runs.

### History (facts)

- Last scheduled run before this failure: [51972598113](https://github.com/sgl-project/sglang/actions/runs/51972598113) (2026-12-26 16:05 UTC, `main`, commit [`5e7e60ed1a`](https://github.com/sgl-project/sglang/commit/5e7e60ed1a)) — `nightly-test-8-npu-a3` **passed**.
- First failing scheduled run: [52134850847](https://github.com/sgl-project/sglang/actions/runs/52134850847) (2026-12-27 16:05 UTC, `main`, commit [`699b344fc7`](https://github.com/sgl-project/sglang/commit/699b344fc796b024ac3a96d2e6a167d23645d96d)) — `nightly-test-8-npu-a3` **failed**.
- Commits between last pass and first fail: **101** commits ([compare](https://github.com/sgl-project/sglang/compare/5e7e60ed1a...699b344fc7)).
- Job history observed: 12/25 schedule passed, 12/26 schedule passed, 12/27 schedule failed. Earlier runs on 12/27/12/28 from PR branches are not comparable (different branches).
- Same job in the 12/28 run was skipped/not applicable (PR branch); no second scheduled failure observed yet.

### What is not known

- No specific failing test code or EPLB logic change has been confirmed as the cause.
- Accuracy varied 0.85 then 0.82 on retry (below 0.86 both times); a flaky accuracy variance vs a regression from the 101-commit range is not yet distinguished.
