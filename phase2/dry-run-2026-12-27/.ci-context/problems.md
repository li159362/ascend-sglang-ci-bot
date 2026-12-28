# Problems — 2026-12-27

Target run: 52134850847 (https://github.com/sgl-project/sglang/actions/runs/52134850847)
Commit: 699b344fc796b024ac3a96d2e6a167d23645d96d

## R26166e8d — test_npu_kimi_k3_w4a8_32p_mix_in128k_out1k_decode_prefix.py::test_npu_kimi_k3_w4a8_32p_mix_in128k_out1k_decode_prefix

**notes asked this run**

- Kind: `test`; status: `new`; occurrences: 1; attempts: 1
- Test file: `test/registered/npu/performance/kimi_k3/test_npu_kimi_k3_w4a8_32p_mix_in128k_out1k_decode_prefix.py`
- Test function: `test_npu_kimi_k3_w4a8_32p_mix_in128k_out1k_decode_prefix`
- Error: `AssertionError: 74.2 not less than or equal to 31.0`
- Job: [multi-node-mix-poc (kimi_k3_w4a8_32p_mix_in128k_out1k_decode_prefix, 4, test/registered/npu/perfo... / kimi_k3_w4a8_32p_mix_in128k_out1k_decode_prefix](https://github.com/sgl-project/sglang/actions/runs/52134850847/job/161365501311) (hardware=a3)
- Last pass: run 51972598113 at 2026-12-26T16:05:29Z (https://github.com/sgl-project/sglang/actions/runs/51972598113)
- First fail: run 52134850847 at 2026-12-27T16:05:34Z (https://github.com/sgl-project/sglang/actions/runs/52134850847)
- Commit range: 5e7e60ed1a...699b344fc7 — 101 commits (https://github.com/sgl-project/sglang/compare/5e7e60ed1ad2eb6bd01f959ffd6b85239544dac3...699b344fc796b024ac3a96d2e6a167d23645d96d)
- History (oldest → newest): 51104596975:pass · 51377200404:pass · 51621171189:pass · 51811787384:pass · 51972598113:pass · 52134850847:fail

## R6b87cc72 — test_npu_eplb_min_rebalancing_utilization_threshold.py::test_gsm8k

**notes asked this run**

- Kind: `test`; status: `new`; occurrences: 1; attempts: 2
- Test file: `test/registered/npu/basic_function/parallel_strategy/expert_parallelism/test_npu_eplb_min_rebalancing_utilization_threshold.py`
- Test function: `test_gsm8k`
- Error: `AssertionError: np.float64(0.82) not greater than or equal to 0.86 : Accuracy of /root/.cache/modelscope/hub/models/Qwen/Qwen3-30B-A3B-w8a8 is 0.82, is lower than 0.86`
- Job: [nightly-test-8-npu-a3 / nightly-test-8-npu-a3 (0)](https://github.com/sgl-project/sglang/actions/runs/52134850847/job/161209963211) (hardware=a3)
- Last pass: run 51972598113 at 2026-12-26T16:05:29Z (https://github.com/sgl-project/sglang/actions/runs/51972598113)
- First fail: run 52134850847 at 2026-12-27T16:05:34Z (https://github.com/sgl-project/sglang/actions/runs/52134850847)
- Commit range: 5e7e60ed1a...699b344fc7 — 101 commits (https://github.com/sgl-project/sglang/compare/5e7e60ed1ad2eb6bd01f959ffd6b85239544dac3...699b344fc796b024ac3a96d2e6a167d23645d96d)
- History (oldest → newest): 51104596975:pass · 51377200404:pass · 51621171189:pass · 51811787384:pass · 51972598113:pass · 52134850847:fail

## R9bfccee5 — test_npu_kimi_k3_w4a8_32p_gpqa.py

**notes asked this run**

- Kind: `test`; status: `new`; occurrences: 1; attempts: 1
- Test file: `test/registered/npu/accuracy/kimi_k3/test_npu_kimi_k3_w4a8_32p_gpqa.py`
- Error: `script/test failed: The test result was FAILED!`
- Job: [multi-node-mix-poc (kimi_k3_w4a8_32p_gpqa, 4, test/registered/npu/accuracy/kimi_k3/test_npu_kimi_... / kimi_k3_w4a8_32p_gpqa](https://github.com/sgl-project/sglang/actions/runs/52134850847/job/161336051410) (hardware=a3)
- Last pass: run 51972598113 at 2026-12-26T16:05:29Z (https://github.com/sgl-project/sglang/actions/runs/51972598113)
- First fail: run 52134850847 at 2026-12-27T16:05:34Z (https://github.com/sgl-project/sglang/actions/runs/52134850847)
- Commit range: 5e7e60ed1a...699b344fc7 — 101 commits (https://github.com/sgl-project/sglang/compare/5e7e60ed1ad2eb6bd01f959ffd6b85239544dac3...699b344fc796b024ac3a96d2e6a167d23645d96d)
- History (oldest → newest): 51104596975:pass · 51377200404:pass · 51621171189:pass · 51811787384:pass · 51972598113:pass · 52134850847:fail

## Rcd40d610 — test_npu_deepseek_v4_pro_0813_w4a8_1p1d_32p_gpqa.py::test_npu_deepseek_v4_pro_w4a8_pd_sep_gpqa_high

**notes asked this run**

- Kind: `test`; status: `new`; occurrences: 1; attempts: 1
- Test file: `test/registered/npu/accuracy/deepseek_v4_pro/test_npu_deepseek_v4_pro_0813_w4a8_1p1d_32p_gpqa.py`
- Test function: `test_npu_deepseek_v4_pro_w4a8_pd_sep_gpqa_high`
- Error: `AssertionError: 0.0 not greater than or equal to 0.9108 : Accuracy check failed. Expected >= 0.9108, Got: 0.0`
- Job: [multi-node-poc (deepseek_v4_pro_0813_w4a8_1p1d_32p_gpqa, 2, 2, 1, test/registered/npu/accuracy/de... / deepseek_v4_pro_0813_w4a8_1p1d_32p_gpqa](https://github.com/sgl-project/sglang/actions/runs/52134850847/job/161268437350) (hardware=a3)
- Last pass: run 51972598113 at 2026-12-26T16:05:29Z (https://github.com/sgl-project/sglang/actions/runs/51972598113)
- First fail: run 52134850847 at 2026-12-27T16:05:34Z (https://github.com/sgl-project/sglang/actions/runs/52134850847)
- Commit range: 5e7e60ed1a...699b344fc7 — 101 commits (https://github.com/sgl-project/sglang/compare/5e7e60ed1ad2eb6bd01f959ffd6b85239544dac3...699b344fc796b024ac3a96d2e6a167d23645d96d)
- History (oldest → newest): 51104596975:pass · 51377200404:pass · 51621171189:pass · 51811787384:pass · 51972598113:pass · 52134850847:fail
