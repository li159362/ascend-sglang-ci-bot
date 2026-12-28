import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from npu_ci_bot.facts import (
    base_job_name,
    job_hardware,
    normalize_error,
    problem_key,
    FactsBuilder,
)


def test_job_helpers() -> None:
    name = "nightly-test-8-npu-a3 / nightly-test-8-npu-a3 (0)"
    assert base_job_name(name) == "nightly-test-8-npu-a3"
    assert job_hardware(name) == "a3"
    multi = "multi-node-poc (x, 2, 2, 1, test/registered/npu/a.py) / x"
    assert job_hardware(multi) == "a3"
    assert job_hardware("nightly-acc-test-4-npu-a5 / nightly-acc-test-4-npu-a5 (0)") == "a5"


def test_problem_key_stable_and_normalized() -> None:
    k1 = problem_key("R", 8, "test", "test/a.py", "test_x", normalize_error("Accuracy 0.85 < 0.86"))
    k2 = problem_key("R", 8, "test", "test/a.py", "test_x", normalize_error("Accuracy 0.82 < 0.86"))
    assert k1 == k2
    assert k1.startswith("R") and len(k1) == 9


def test_episode_new_vs_continuing() -> None:
    b = FactsBuilder.__new__(FactsBuilder)
    hist = [
        {"run_id": 1, "status": "pass"},
        {"run_id": 2, "status": "fail"},
        {"run_id": 3, "status": "fail"},
    ]
    ep = b.episode(hist, 3)
    assert ep["status"] == "continuing"
    assert ep["last_pass"]["run_id"] == 1
    assert ep["first_fail"]["run_id"] == 2
    assert ep["occurrences"] == 2

    hist2 = [
        {"run_id": 1, "status": "pass"},
        {"run_id": 2, "status": "fail"},
    ]
    ep2 = b.episode(hist2, 2)
    assert ep2["status"] == "new"
    assert ep2["last_pass"]["run_id"] == 1
    assert ep2["first_fail"]["run_id"] == 2
    assert ep2["occurrences"] == 1
