# Evidence — 2026-12-27

## R26166e8d — test_npu_kimi_k3_w4a8_32p_mix_in128k_out1k_decode_prefix.py::test_npu_kimi_k3_w4a8_32p_mix_in128k_out1k_decode_prefix

- Error: `AssertionError: 74.2 not less than or equal to 31.0`
- Evidence: https://github.com/sgl-project/sglang/actions/runs/52134850847/job/161365501311
- Evidence: https://github.com/sgl-project/sglang/compare/5e7e60ed1ad2eb6bd01f959ffd6b85239544dac3...699b344fc796b024ac3a96d2e6a167d23645d96d
- Evidence: https://github.com/sgl-project/sglang/blob/699b344fc796b024ac3a96d2e6a167d23645d96d/test/registered/npu/performance/kimi_k3/test_npu_kimi_k3_w4a8_32p_mix_in128k_out1k_decode_prefix.py
- Evidence: https://github.com/sgl-project/sglang/actions/runs/51972598113
- Commit 46040a311c: [Test] processor: Cover DeepSeek-V4-Flash-0731 forced and strict tool calls in its OpenAI parity fixture (#58072) (https://github.com/sgl-project/sglang/commit/46040a311cb2975fd32dbc29e646e957911b3cbb)
- Commit 0f4cc0e74e: [Fix] disaggregation: Slice appended hybrid draft KV across heterogeneous TP (#41992) (https://github.com/sgl-project/sglang/commit/0f4cc0e74e5465f4e8b4def071c5fbd2e00fcd12)
- Commit 29e2d6e589: [Fix] spec: DSpark simulated acceptance corrects the stop token for the forced draft tokens (#51752) (https://github.com/sgl-project/sglang/commit/29e2d6e5890cea8c204652514aa95d871b261d7f)
- Commit a06289d766: [Feat] attention: Support DCP decode in TRTLLM MHA (#32795) (https://github.com/sgl-project/sglang/commit/a06289d766289a73499e1fb1a20f574d7c23fc1b)
- Commit 814d04f2be: [Perf] scheduler: Order the merged decode batch longest KV first on SM103 trtllm_mha (#37208) (https://github.com/sgl-project/sglang/commit/814d04f2be9a7ab45f93ef62596cda8022ff748b)
- Commit f8a0332b81: [Feat] rust-server: Apply /configure_logging at runtime and write replayable request dumps that keep their media (#61698) (https://github.com/sgl-project/sglang/commit/f8a0332b81c4d92ecf07fe5b6fbfe40a1fff12ae)
- Commit f8c38fe550: [Refactor] spec: Remove `EagleDraftWorkerBase` and unify draft runner metrics (#61825) (https://github.com/sgl-project/sglang/commit/f8c38fe550a31c15e00e35242bfedafbce18edc1)
- Commit 7f8bebf0ea: [Feat] mem_cache: Keep SWA interior resume points across chunks and optimistic prefill (#60652) (https://github.com/sgl-project/sglang/commit/7f8bebf0ea9da10adfd508ef1934f1d855c271a3)
- Commit c6abc067b8: [Feat] mem_cache: Keep SWA interior resume points device-only (L1) during L3 backups (#60653) (https://github.com/sgl-project/sglang/commit/c6abc067b8fd24b7cc98830796e0c45d539c2139)
- Commit 75665bacb0: [Feat] mem_cache: Keep mid-prompt chunk checkpoints' SWA windows device-only under L1-only interior points (#60828) (https://github.com/sgl-project/sglang/commit/75665bacb0fb32edba2e6a48ffc103b55a0b5402)
- Commit 761b19348f: [Fix] [AMD] mooncake: Cap free GPU memory to guard against KFD PeerDirect accounting corruption (#34641) (https://github.com/sgl-project/sglang/commit/761b19348f6dac59070ef961d126497c2da3ef66)
- Commit 2ebf8036bc: [Fix] [AMD] tilelang: Zero masked KV loads in the BF16 sparse MLA decode kernel (#44541) (https://github.com/sgl-project/sglang/commit/2ebf8036bc3804ea1adaca3f5a32bd83b8a5321d)
- Commit b6d3af7c5f: [Refactor] sglang-processor: Extract shared chat protocol and model-Jinja render helpers (#59018) (https://github.com/sgl-project/sglang/commit/b6d3af7c5f3e3b32adb388ced051d791e7ee3716)
- Commit 77e06aadf7: [Feat] scheduler: Prefill chunk sharing, and a small class and age caps for shortest-prefill-first (#54949) (https://github.com/sgl-project/sglang/commit/77e06aadf777de676be7cc2769d6c3c0ba623552)
- Commit c0394033a3: [Fix] [AMD] kernels: Fix ROCm 7.0 mHC compilation and FP32 GEMM (#47719) (https://github.com/sgl-project/sglang/commit/c0394033a3451cc1ae16fc2bf108514527a093fc)
- Commit 7a449f7e6d: [Perf] [AMD] dsv4: Cut HIP prefill and verify host overhead (#48093) (https://github.com/sgl-project/sglang/commit/7a449f7e6d852a0308b689a9945c0808fdf17784)
- Commit eb99549fff: [Fix] MMMU: Fail when a subject fails to load; parse options without eval (#50333) (https://github.com/sgl-project/sglang/commit/eb99549ffff8ff551501d4755ca20bf324f7b87f)
- Commit f40cdd99eb: [Fix] [AMD] moe: Fix wrong output of GLM Gluon EP>1 MoE on 32K prefill (#51015) (https://github.com/sgl-project/sglang/commit/f40cdd99eb14733b0b65590749e1bb29c13fdd84)
- Commit 9522505088: [Perf] [AMD] dsa: Read a DCP local top-k row once and finish the select in LDS (#55954) (https://github.com/sgl-project/sglang/commit/952250508804cc1f99ac65b8d6e52b5f037f3162)
- Commit b0ddf6608f: [Test] [AMD] quark: Import the token dispatcher before the test stubs aiter modules (#61788) (https://github.com/sgl-project/sglang/commit/b0ddf6608fa344e564f93575eac0479f3645febf)

## R6b87cc72 — test_npu_eplb_min_rebalancing_utilization_threshold.py::test_gsm8k

- Error: `AssertionError: np.float64(0.82) not greater than or equal to 0.86 : Accuracy of /root/.cache/modelscope/hub/models/Qwen/Qwen3-30B-A3B-w8a8 is 0.82, is lower than 0.86`
- Evidence: https://github.com/sgl-project/sglang/actions/runs/52134850847/job/161209963211
- Evidence: https://github.com/sgl-project/sglang/compare/5e7e60ed1ad2eb6bd01f959ffd6b85239544dac3...699b344fc796b024ac3a96d2e6a167d23645d96d
- Evidence: https://github.com/sgl-project/sglang/blob/699b344fc796b024ac3a96d2e6a167d23645d96d/test/registered/npu/basic_function/parallel_strategy/expert_parallelism/test_npu_eplb_min_rebalancing_utilization_threshold.py
- Evidence: https://github.com/sgl-project/sglang/actions/runs/51972598113
- Commit 46040a311c: [Test] processor: Cover DeepSeek-V4-Flash-0731 forced and strict tool calls in its OpenAI parity fixture (#58072) (https://github.com/sgl-project/sglang/commit/46040a311cb2975fd32dbc29e646e957911b3cbb)
- Commit 0f4cc0e74e: [Fix] disaggregation: Slice appended hybrid draft KV across heterogeneous TP (#41992) (https://github.com/sgl-project/sglang/commit/0f4cc0e74e5465f4e8b4def071c5fbd2e00fcd12)
- Commit 29e2d6e589: [Fix] spec: DSpark simulated acceptance corrects the stop token for the forced draft tokens (#51752) (https://github.com/sgl-project/sglang/commit/29e2d6e5890cea8c204652514aa95d871b261d7f)
- Commit a06289d766: [Feat] attention: Support DCP decode in TRTLLM MHA (#32795) (https://github.com/sgl-project/sglang/commit/a06289d766289a73499e1fb1a20f574d7c23fc1b)
- Commit 814d04f2be: [Perf] scheduler: Order the merged decode batch longest KV first on SM103 trtllm_mha (#37208) (https://github.com/sgl-project/sglang/commit/814d04f2be9a7ab45f93ef62596cda8022ff748b)
- Commit f8a0332b81: [Feat] rust-server: Apply /configure_logging at runtime and write replayable request dumps that keep their media (#61698) (https://github.com/sgl-project/sglang/commit/f8a0332b81c4d92ecf07fe5b6fbfe40a1fff12ae)
- Commit f8c38fe550: [Refactor] spec: Remove `EagleDraftWorkerBase` and unify draft runner metrics (#61825) (https://github.com/sgl-project/sglang/commit/f8c38fe550a31c15e00e35242bfedafbce18edc1)
- Commit 7f8bebf0ea: [Feat] mem_cache: Keep SWA interior resume points across chunks and optimistic prefill (#60652) (https://github.com/sgl-project/sglang/commit/7f8bebf0ea9da10adfd508ef1934f1d855c271a3)
- Commit c6abc067b8: [Feat] mem_cache: Keep SWA interior resume points device-only (L1) during L3 backups (#60653) (https://github.com/sgl-project/sglang/commit/c6abc067b8fd24b7cc98830796e0c45d539c2139)
- Commit 75665bacb0: [Feat] mem_cache: Keep mid-prompt chunk checkpoints' SWA windows device-only under L1-only interior points (#60828) (https://github.com/sgl-project/sglang/commit/75665bacb0fb32edba2e6a48ffc103b55a0b5402)
- Commit 761b19348f: [Fix] [AMD] mooncake: Cap free GPU memory to guard against KFD PeerDirect accounting corruption (#34641) (https://github.com/sgl-project/sglang/commit/761b19348f6dac59070ef961d126497c2da3ef66)
- Commit 2ebf8036bc: [Fix] [AMD] tilelang: Zero masked KV loads in the BF16 sparse MLA decode kernel (#44541) (https://github.com/sgl-project/sglang/commit/2ebf8036bc3804ea1adaca3f5a32bd83b8a5321d)
- Commit b6d3af7c5f: [Refactor] sglang-processor: Extract shared chat protocol and model-Jinja render helpers (#59018) (https://github.com/sgl-project/sglang/commit/b6d3af7c5f3e3b32adb388ced051d791e7ee3716)
- Commit 77e06aadf7: [Feat] scheduler: Prefill chunk sharing, and a small class and age caps for shortest-prefill-first (#54949) (https://github.com/sgl-project/sglang/commit/77e06aadf777de676be7cc2769d6c3c0ba623552)
- Commit c0394033a3: [Fix] [AMD] kernels: Fix ROCm 7.0 mHC compilation and FP32 GEMM (#47719) (https://github.com/sgl-project/sglang/commit/c0394033a3451cc1ae16fc2bf108514527a093fc)
- Commit 7a449f7e6d: [Perf] [AMD] dsv4: Cut HIP prefill and verify host overhead (#48093) (https://github.com/sgl-project/sglang/commit/7a449f7e6d852a0308b689a9945c0808fdf17784)
- Commit eb99549fff: [Fix] MMMU: Fail when a subject fails to load; parse options without eval (#50333) (https://github.com/sgl-project/sglang/commit/eb99549ffff8ff551501d4755ca20bf324f7b87f)
- Commit f40cdd99eb: [Fix] [AMD] moe: Fix wrong output of GLM Gluon EP>1 MoE on 32K prefill (#51015) (https://github.com/sgl-project/sglang/commit/f40cdd99eb14733b0b65590749e1bb29c13fdd84)
- Commit 9522505088: [Perf] [AMD] dsa: Read a DCP local top-k row once and finish the select in LDS (#55954) (https://github.com/sgl-project/sglang/commit/952250508804cc1f99ac65b8d6e52b5f037f3162)
- Commit b0ddf6608f: [Test] [AMD] quark: Import the token dispatcher before the test stubs aiter modules (#61788) (https://github.com/sgl-project/sglang/commit/b0ddf6608fa344e564f93575eac0479f3645febf)

## R9bfccee5 — test_npu_kimi_k3_w4a8_32p_gpqa.py

- Error: `script/test failed: The test result was FAILED!`
- Evidence: https://github.com/sgl-project/sglang/actions/runs/52134850847/job/161336051410
- Evidence: https://github.com/sgl-project/sglang/compare/5e7e60ed1ad2eb6bd01f959ffd6b85239544dac3...699b344fc796b024ac3a96d2e6a167d23645d96d
- Evidence: https://github.com/sgl-project/sglang/blob/699b344fc796b024ac3a96d2e6a167d23645d96d/test/registered/npu/accuracy/kimi_k3/test_npu_kimi_k3_w4a8_32p_gpqa.py
- Evidence: https://github.com/sgl-project/sglang/actions/runs/51972598113
- Commit 46040a311c: [Test] processor: Cover DeepSeek-V4-Flash-0731 forced and strict tool calls in its OpenAI parity fixture (#58072) (https://github.com/sgl-project/sglang/commit/46040a311cb2975fd32dbc29e646e957911b3cbb)
- Commit 0f4cc0e74e: [Fix] disaggregation: Slice appended hybrid draft KV across heterogeneous TP (#41992) (https://github.com/sgl-project/sglang/commit/0f4cc0e74e5465f4e8b4def071c5fbd2e00fcd12)
- Commit 29e2d6e589: [Fix] spec: DSpark simulated acceptance corrects the stop token for the forced draft tokens (#51752) (https://github.com/sgl-project/sglang/commit/29e2d6e5890cea8c204652514aa95d871b261d7f)
- Commit a06289d766: [Feat] attention: Support DCP decode in TRTLLM MHA (#32795) (https://github.com/sgl-project/sglang/commit/a06289d766289a73499e1fb1a20f574d7c23fc1b)
- Commit 814d04f2be: [Perf] scheduler: Order the merged decode batch longest KV first on SM103 trtllm_mha (#37208) (https://github.com/sgl-project/sglang/commit/814d04f2be9a7ab45f93ef62596cda8022ff748b)
- Commit f8a0332b81: [Feat] rust-server: Apply /configure_logging at runtime and write replayable request dumps that keep their media (#61698) (https://github.com/sgl-project/sglang/commit/f8a0332b81c4d92ecf07fe5b6fbfe40a1fff12ae)
- Commit f8c38fe550: [Refactor] spec: Remove `EagleDraftWorkerBase` and unify draft runner metrics (#61825) (https://github.com/sgl-project/sglang/commit/f8c38fe550a31c15e00e35242bfedafbce18edc1)
- Commit 7f8bebf0ea: [Feat] mem_cache: Keep SWA interior resume points across chunks and optimistic prefill (#60652) (https://github.com/sgl-project/sglang/commit/7f8bebf0ea9da10adfd508ef1934f1d855c271a3)
- Commit c6abc067b8: [Feat] mem_cache: Keep SWA interior resume points device-only (L1) during L3 backups (#60653) (https://github.com/sgl-project/sglang/commit/c6abc067b8fd24b7cc98830796e0c45d539c2139)
- Commit 75665bacb0: [Feat] mem_cache: Keep mid-prompt chunk checkpoints' SWA windows device-only under L1-only interior points (#60828) (https://github.com/sgl-project/sglang/commit/75665bacb0fb32edba2e6a48ffc103b55a0b5402)
- Commit 761b19348f: [Fix] [AMD] mooncake: Cap free GPU memory to guard against KFD PeerDirect accounting corruption (#34641) (https://github.com/sgl-project/sglang/commit/761b19348f6dac59070ef961d126497c2da3ef66)
- Commit 2ebf8036bc: [Fix] [AMD] tilelang: Zero masked KV loads in the BF16 sparse MLA decode kernel (#44541) (https://github.com/sgl-project/sglang/commit/2ebf8036bc3804ea1adaca3f5a32bd83b8a5321d)
- Commit b6d3af7c5f: [Refactor] sglang-processor: Extract shared chat protocol and model-Jinja render helpers (#59018) (https://github.com/sgl-project/sglang/commit/b6d3af7c5f3e3b32adb388ced051d791e7ee3716)
- Commit 77e06aadf7: [Feat] scheduler: Prefill chunk sharing, and a small class and age caps for shortest-prefill-first (#54949) (https://github.com/sgl-project/sglang/commit/77e06aadf777de676be7cc2769d6c3c0ba623552)
- Commit c0394033a3: [Fix] [AMD] kernels: Fix ROCm 7.0 mHC compilation and FP32 GEMM (#47719) (https://github.com/sgl-project/sglang/commit/c0394033a3451cc1ae16fc2bf108514527a093fc)
- Commit 7a449f7e6d: [Perf] [AMD] dsv4: Cut HIP prefill and verify host overhead (#48093) (https://github.com/sgl-project/sglang/commit/7a449f7e6d852a0308b689a9945c0808fdf17784)
- Commit eb99549fff: [Fix] MMMU: Fail when a subject fails to load; parse options without eval (#50333) (https://github.com/sgl-project/sglang/commit/eb99549ffff8ff551501d4755ca20bf324f7b87f)
- Commit f40cdd99eb: [Fix] [AMD] moe: Fix wrong output of GLM Gluon EP>1 MoE on 32K prefill (#51015) (https://github.com/sgl-project/sglang/commit/f40cdd99eb14733b0b65590749e1bb29c13fdd84)
- Commit 9522505088: [Perf] [AMD] dsa: Read a DCP local top-k row once and finish the select in LDS (#55954) (https://github.com/sgl-project/sglang/commit/952250508804cc1f99ac65b8d6e52b5f037f3162)
- Commit b0ddf6608f: [Test] [AMD] quark: Import the token dispatcher before the test stubs aiter modules (#61788) (https://github.com/sgl-project/sglang/commit/b0ddf6608fa344e564f93575eac0479f3645febf)

## Rcd40d610 — test_npu_deepseek_v4_pro_0813_w4a8_1p1d_32p_gpqa.py::test_npu_deepseek_v4_pro_w4a8_pd_sep_gpqa_high

- Error: `AssertionError: 0.0 not greater than or equal to 0.9108 : Accuracy check failed. Expected >= 0.9108, Got: 0.0`
- Evidence: https://github.com/sgl-project/sglang/actions/runs/52134850847/job/161268437350
- Evidence: https://github.com/sgl-project/sglang/compare/5e7e60ed1ad2eb6bd01f959ffd6b85239544dac3...699b344fc796b024ac3a96d2e6a167d23645d96d
- Evidence: https://github.com/sgl-project/sglang/blob/699b344fc796b024ac3a96d2e6a167d23645d96d/test/registered/npu/accuracy/deepseek_v4_pro/test_npu_deepseek_v4_pro_0813_w4a8_1p1d_32p_gpqa.py
- Evidence: https://github.com/sgl-project/sglang/actions/runs/51972598113
- Commit 46040a311c: [Test] processor: Cover DeepSeek-V4-Flash-0731 forced and strict tool calls in its OpenAI parity fixture (#58072) (https://github.com/sgl-project/sglang/commit/46040a311cb2975fd32dbc29e646e957911b3cbb)
- Commit 0f4cc0e74e: [Fix] disaggregation: Slice appended hybrid draft KV across heterogeneous TP (#41992) (https://github.com/sgl-project/sglang/commit/0f4cc0e74e5465f4e8b4def071c5fbd2e00fcd12)
- Commit 29e2d6e589: [Fix] spec: DSpark simulated acceptance corrects the stop token for the forced draft tokens (#51752) (https://github.com/sgl-project/sglang/commit/29e2d6e5890cea8c204652514aa95d871b261d7f)
- Commit a06289d766: [Feat] attention: Support DCP decode in TRTLLM MHA (#32795) (https://github.com/sgl-project/sglang/commit/a06289d766289a73499e1fb1a20f574d7c23fc1b)
- Commit 814d04f2be: [Perf] scheduler: Order the merged decode batch longest KV first on SM103 trtllm_mha (#37208) (https://github.com/sgl-project/sglang/commit/814d04f2be9a7ab45f93ef62596cda8022ff748b)
- Commit f8a0332b81: [Feat] rust-server: Apply /configure_logging at runtime and write replayable request dumps that keep their media (#61698) (https://github.com/sgl-project/sglang/commit/f8a0332b81c4d92ecf07fe5b6fbfe40a1fff12ae)
- Commit f8c38fe550: [Refactor] spec: Remove `EagleDraftWorkerBase` and unify draft runner metrics (#61825) (https://github.com/sgl-project/sglang/commit/f8c38fe550a31c15e00e35242bfedafbce18edc1)
- Commit 7f8bebf0ea: [Feat] mem_cache: Keep SWA interior resume points across chunks and optimistic prefill (#60652) (https://github.com/sgl-project/sglang/commit/7f8bebf0ea9da10adfd508ef1934f1d855c271a3)
- Commit c6abc067b8: [Feat] mem_cache: Keep SWA interior resume points device-only (L1) during L3 backups (#60653) (https://github.com/sgl-project/sglang/commit/c6abc067b8fd24b7cc98830796e0c45d539c2139)
- Commit 75665bacb0: [Feat] mem_cache: Keep mid-prompt chunk checkpoints' SWA windows device-only under L1-only interior points (#60828) (https://github.com/sgl-project/sglang/commit/75665bacb0fb32edba2e6a48ffc103b55a0b5402)
- Commit 761b19348f: [Fix] [AMD] mooncake: Cap free GPU memory to guard against KFD PeerDirect accounting corruption (#34641) (https://github.com/sgl-project/sglang/commit/761b19348f6dac59070ef961d126497c2da3ef66)
- Commit 2ebf8036bc: [Fix] [AMD] tilelang: Zero masked KV loads in the BF16 sparse MLA decode kernel (#44541) (https://github.com/sgl-project/sglang/commit/2ebf8036bc3804ea1adaca3f5a32bd83b8a5321d)
- Commit b6d3af7c5f: [Refactor] sglang-processor: Extract shared chat protocol and model-Jinja render helpers (#59018) (https://github.com/sgl-project/sglang/commit/b6d3af7c5f3e3b32adb388ced051d791e7ee3716)
- Commit 77e06aadf7: [Feat] scheduler: Prefill chunk sharing, and a small class and age caps for shortest-prefill-first (#54949) (https://github.com/sgl-project/sglang/commit/77e06aadf777de676be7cc2769d6c3c0ba623552)
- Commit c0394033a3: [Fix] [AMD] kernels: Fix ROCm 7.0 mHC compilation and FP32 GEMM (#47719) (https://github.com/sgl-project/sglang/commit/c0394033a3451cc1ae16fc2bf108514527a093fc)
- Commit 7a449f7e6d: [Perf] [AMD] dsv4: Cut HIP prefill and verify host overhead (#48093) (https://github.com/sgl-project/sglang/commit/7a449f7e6d852a0308b689a9945c0808fdf17784)
- Commit eb99549fff: [Fix] MMMU: Fail when a subject fails to load; parse options without eval (#50333) (https://github.com/sgl-project/sglang/commit/eb99549ffff8ff551501d4755ca20bf324f7b87f)
- Commit f40cdd99eb: [Fix] [AMD] moe: Fix wrong output of GLM Gluon EP>1 MoE on 32K prefill (#51015) (https://github.com/sgl-project/sglang/commit/f40cdd99eb14733b0b65590749e1bb29c13fdd84)
- Commit 9522505088: [Perf] [AMD] dsa: Read a DCP local top-k row once and finish the select in LDS (#55954) (https://github.com/sgl-project/sglang/commit/952250508804cc1f99ac65b8d6e52b5f037f3162)
- Commit b0ddf6608f: [Test] [AMD] quark: Import the token dispatcher before the test stubs aiter modules (#61788) (https://github.com/sgl-project/sglang/commit/b0ddf6608fa344e564f93575eac0479f3645febf)
