import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from npu_ci_bot.logs import parse_job_log, strip_prefix, normalize_test_path


def test_strip_prefix_and_path() -> None:
    line = "job\tUNKNOWN STEP\t2026-12-27T16:18:55.6541293Z AssertionError: x"
    assert strip_prefix(line) == "AssertionError: x"
    assert normalize_test_path("/__w/sglang/sglang/test/registered/npu/a/test_x.py") == "test/registered/npu/a/test_x.py"


def test_accuracy_failure_helper_frames_ignored() -> None:
    log = """
job\tUNKNOWN STEP\t2026-12-27T16:15:43.866Z File "/__w/sglang/sglang/test/registered/npu/basic_function/parallel_strategy/expert_parallelism/test_npu_eplb_min_rebalancing_utilization_threshold.py", line 113, in test_gsm8k
job\tUNKNOWN STEP\t2026-12-27T16:15:43.866Z AssertionError: np.float64(0.85) not greater than or equal to 0.86 : Accuracy of Qwen is 0.85
job\tUNKNOWN STEP\t2026-12-27T16:15:44.000Z File "/usr/local/python3.12.15/lib/python3.12/unittest/case.py", line 500, in fail
job\tUNKNOWN STEP\t2026-12-27T16:18:55.464Z File "/__w/sglang/sglang/test/registered/npu/basic_function/parallel_strategy/expert_parallelism/test_npu_eplb_min_rebalancing_utilization_threshold.py", line 113, in test_gsm8k
job\tUNKNOWN STEP\t2026-12-27T16:18:55.464Z AssertionError: np.float64(0.82) not greater than or equal to 0.86 : Accuracy of Qwen is 0.82
job\tUNKNOWN STEP\t2026-12-27T16:18:55.654Z ERROR: test_gsm8k (__main__.TestEplbMinRebalancingUtilizationThreshold095.test_gsm8k)
job\tUNKNOWN STEP\t2026-12-27T16:18:55.654Z AssertionError: np.float64(0.82) not greater than or equal to 0.86 : Accuracy of Qwen is 0.82
"""
    r = parse_job_log(log, job_name="nightly-test-8-npu-a3")
    assert len(r.tests) == 1
    t = r.tests[0]
    assert t.file.endswith("test_npu_eplb_min_rebalancing_utilization_threshold.py")
    assert t.function == "test_gsm8k"
    assert "0.82" in t.error
    assert t.attempts == 2


def test_404_helpers_not_tests() -> None:
    log = """
job\tSTEP\t2026-12-28T07:28:24.757Z   File "/__w/sglang/sglang/test/registered/npu/basic_function/parameter/test_npu_token_space_processor.py", line 86, in test_token_space_matches_legacy_processor
job\tSTEP\t2026-12-28T07:28:24.757Z   File "/__w/sglang/sglang/test/registered/npu/basic_function/parameter/test_npu_token_space_processor.py", line 64, in _server_info
job\tSTEP\t2026-12-28T07:28:24.757Z AssertionError: 404 != 200 : {"detail":"Not Found"}
job\tSTEP\t2026-12-28T07:28:24.758 Z ERROR: test_token_space_matches_legacy_processor (__main__.TestNpuTokenSpaceProcessor.test_token_space_matches_legacy_processor)
job\tSTEP\t2026-12-28T07:28:24.758 Z AssertionError: 404 != 200 : {"detail":"Not Found"}
"""
    r = parse_job_log(log)
    assert [(t.file.split("/")[-1], t.function, t.attempts) for t in r.tests] == [
        ("test_npu_token_space_processor.py", "test_token_space_matches_legacy_processor", 1)
    ]
    assert "404 != 200" in r.tests[0].error


def test_infra_without_tests() -> None:
    log = """
job\tSTEP\t2026-12-28T07:31:27.672Z ##[error]Executing the custom container implementation failed. Please contact your self hosted runner administrator.
job\tSTEP\t2026-12-28T07:31:27.672Z ##[error]Process completed with exit code 1.
"""
    r = parse_job_log(log, job_name="nightly-acc-test-4-npu-a5")
    assert r.tests == []
    assert r.infra
    assert "custom container" in r.infra[0]


def test_script_fallback_uses_job_case() -> None:
    log = """
job\tSTEP\t2026-12-27T18:58:20.776Z   File "/usr/local/python3.12.15/lib/python3.12/unittest/case.py", line 500, in fail
job\tSTEP\t2026-12-27T18:58:20.776Z AssertionError: 0.0 not greater than or equal to 0.9108 : Accuracy check failed.
job\tSTEP\t2026-12-27T18:58:20.777Z Exception: The test result was FAILED!
"""
    job = (
        "multi-node-poc (deepseek_v4_pro_0813_w4a8_1p1d_32p_gpqa, 2, 2, 1, "
        "test/registered/npu/accuracy/deepseek_v4_pro/test_npu_deepseek_v4_pro_0813_w4a8_1p1d_32p_gpqa.py) "
        "/ deepseek_v4_pro_0813_w4a8_1p1d_32p_gpqa"
    )
    r = parse_job_log(log, job_name=job)
    assert len(r.tests) == 1
    t = r.tests[0]
    assert t.file.endswith("test_npu_deepseek_v4_pro_0813_w4a8_1p1d_32p_gpqa.py")
    assert t.function is None
    assert "0.0" in t.error

