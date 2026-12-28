# Evidence — P1

## 1. Job log excerpts

Job: https://github.com/sgl-project/sglang/actions/runs/52134850847/job/161209963211  
Run: https://github.com/sgl-project/sglang/actions/runs/52134850847  
Commit: https://github.com/sgl-project/sglang/commit/699b344fc796b024ac3a96d2e6a167d23645d96d

The job ran `test_npu_eplb_min_rebalancing_utilization_threshold.py` (listed once in the suite, executed at 16:09 UTC). The test launches `Qwen3-30B-A3B-w8a8` on A3 with `--enable-eplb` and evaluates GSM8K.

First attempt (16:15:43 UTC):

```text
2026-12-27T16:15:43.8658613Z Traceback (most recent call last):
2026-12-27T16:15:43.8669046Z AssertionError: np.float64(0.85) not greater than or equal to 0.86 : Accuracy of /root/.cache/modelscope/hub/models/Qwen/Qwen3-30B-A3B-w8a8 is 0.85, is lower than 0.86
2026-12-27T16:15:43.8670558Z [2026-12-27 16:15:43] retry() failed once (0th try, maximum 1 retries). Will delay 1.52s and retry. Error: np.float64(0.85) not greater than or equal to 0.86 ...
```

Retry (16:18:55 UTC):

```text
2026-12-27T16:18:55.4632555Z Traceback (most recent call last):
2026-12-27T16:18:55.4643754Z AssertionError: np.float64(0.82) not greater than or equal to 0.86 : Accuracy of /root/.cache/modelscope/hub/models/Qwen/Qwen3-30B-A3B-w8a8 is 0.82, is lower than 0.86
2026-12-27T16:18:55.6536336Z ERROR: test_gsm8k (__main__.TestEplbMinRebalancingUtilizationThreshold095.test_gsm8k)
2026-12-27T16:18:55.6541293Z AssertionError: np.float64(0.82) not greater than or equal to 0.86 : Accuracy of /root/.cache/modelscope/hub/models/Qwen/Qwen3-30B-A3B-w8a8 is 0.82, is lower than 0.86
2026-12-27T16:18:55.6545965Z FAILED (errors=1)
2026-12-27T16:18:59.0987183Z ✗ FAILED: /__w/sglang/sglang/test/registered/npu/basic_function/parallel_strategy/expert_parallelism/test_npu_eplb_min_rebalancing_utilization_threshold.py returned exit code 1
2026-12-27T16:20:50.0076000Z ##[error]Executing the custom container implementation failed. Please contact your self hosted runner administrator.
```

Note: the final runner error occurs after the test failed; the root failure recorded for the job is the test assertion. The EPLB `rebalance end`/`rebalance start` logs appear before the test result (16:18:24–16:18:38 UTC), so the server ran and served `/v1/completions`; this was not a launch failure.

## 2. Test source at the tested commit

File: https://github.com/sgl-project/sglang/blob/699b344fc796b024ac3a96d2e6a167d23645d96d/test/registered/npu/basic_function/parallel_strategy/expert_parallelism/test_npu_eplb_min_rebalancing_utilization_threshold.py

Key facts:

```python
register_npu_ci(est_time=400, suite="extra-b-test-8-npu-a3", nightly=True)
register_npu_ci(est_time=400, suite="nightly-test-8-npu-a3", nightly=True)

class TestEplbMinRebalancingUtilizationThresholdBase(CustomTestCase):
    model = QWEN3_30B_A3B_W8A8_WEIGHTS_PATH
    accuracy = 0.86
    common_args = [
        "--attention-backend", "ascend",
        "--disable-decode-cuda-graph", "--disable-prefill-cuda-graph",
        "--trust-remote-code", "--chunked-prefill-size", "1024",
        "--tp-size", "8", "--quantization", "modelslim",
        "--moe-a2a-backend", "ascend_ops",
        "--moe-ascend-ops-config", '{"prefill": "alltoallv", "decode": "low_latency"}',
        "--enable-eplb", "--ep-num-redundant-experts", 16,
        "--eplb-rebalance-num-iterations", 50,
        "--expert-distribution-recorder-buffer-size", 50,
        "--expert-balancedness-report-mode", "server_log",
        "--eplb-rebalance-layers-per-chunk", "1",
    ]

    def test_gsm8k(self):
        if _is_pr_pipeline:
            run_npu_pr_smoke(self.base_url)
            return
        args = SimpleNamespace(max_tokens=512, base_url=DEFAULT_URL_FOR_TEST,
                               model=self.model, eval_name="gsm8k", api="completion",
                               num_examples=200, num_threads=128, num_shots=5)
        metrics = run_eval(args)
        self.assertGreaterEqual(metrics["score"], self.accuracy, ...)
```

- Test file history: last modified 2026-12-24 (`2bc4165345`), before the 12/26 pass and 12/27 fail.
- `TestEplbMinRebalancingUtilizationThreshold095` uses `test_args = ["--eplb-min-rebalancing-utilization-threshold", 0.95]`.

## 3. History / range

- Last scheduled pass: run https://github.com/sgl-project/sglang/actions/runs/51972598113 (2026-12-26 16:05 UTC, commit `5e7e60ed1a`), job `nightly-test-8-npu-a3` success.
- First scheduled failure: run https://github.com/sgl-project/sglang/actions/runs/52134850847 (2026-12-27 16:05 UTC, commit `699b344fc7`), same job failure.
- Range: 101 commits, https://github.com/sgl-project/sglang/compare/5e7e60ed1a...699b344fc7
- Recent commits in range whose messages mention Qwen/MoE/EPLB/accuracy/NPU (not proof of cause; candidates to inspect):
  - `dce7d11ff7` [Perf] [NPU] attention: Overlap DeepSeek V4.1 attention preparation during target verification (#59149)
  - No commit message in the range directly names this test or Qwen3-30B-A3B-w8a8 accuracy; most changes are AMD/NVIDIA/other backends.
- Test passed on 12/25 and 12/26 scheduled main; failed on 12/27 scheduled main.
- PR-branch runs on 12/27–12/28 are not comparable (different branches); do not mix them into main history.

## 4. Fix candidates

- No open/merged fix PR found in the evidence provided for this test.
- The test's retry used the same model/args and scored 0.82; rerunning the job would tell whether this is flaky accuracy variance.
