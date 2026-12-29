import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from npu_ci_bot.phase2 import build_context, extract_notes, render_issue, validate_notes

FACTS = {
    "target_run": {"id": 52134850847, "created_at": "2026-12-27T16:05:34Z", "html_url": "https://github.com/sgl-project/sglang/actions/runs/52134850847", "head_sha": "699b344fc796b024ac3a96d2e6a167d23645d96d", "conclusion": "failure"},
    "scope": {"workflow": "nightly-test-npu.yml"},
    "jobs": [{"id": 161209963211, "name": "nightly-test-8-npu-a3 / nightly-test-8-npu-a3 (0)", "html_url": "https://github.com/sgl-project/sglang/actions/runs/52134850847/job/161209963211", "conclusion": "failure", "hardware": "a3"}],
    "excluded_jobs": [],
    "summary": {"failed_jobs": 1, "test_problems": 1, "infra_problems": 0},
    "warnings": [],
    "problems": [
        {
            "id": "R6b87cc72", "kind": "test", "title": "test_npu_eplb_min_rebalancing_utilization_threshold.py::test_gsm8k",
            "status": "new", "occurrences": 1, "attempts": 2,
            "files": ["test/registered/npu/basic_function/parallel_strategy/expert_parallelism/test_npu_eplb_min_rebalancing_utilization_threshold.py"],
            "functions": ["test_gsm8k"],
            "errors": ["AssertionError: 0.82 < 0.86"],
            "jobs": [{"id": 161209963211, "name": "nightly-test-8-npu-a3 / nightly-test-8-npu-a3 (0)", "html_url": "https://github.com/sgl-project/sglang/actions/runs/52134850847/job/161209963211", "hardware": "a3"}],
            "last_pass": {"run_id": 51972598113, "created_at": "2026-12-26T16:05:29Z", "html_url": "https://github.com/sgl-project/sglang/actions/runs/51972598113"},
            "first_seen": {"run_id": 52134850847, "created_at": "2026-12-27T16:05:34Z", "html_url": "https://github.com/sgl-project/sglang/actions/runs/52134850847"},
            "compare": {"base": "5e7e60ed1ad2eb6bd01f959ffd6b85239544dac3", "head": "699b344fc796b024ac3a96d2e6a167d23645d96d", "total_commits": 101, "compare_url": "https://github.com/sgl-project/sglang/compare/5e7e60ed1ad2...699b344fc7", "commits": []},
            "history": [{"run_id": 51972598113, "status": "pass"}, {"run_id": 52134850847, "status": "fail"}],
            "evidence": ["https://github.com/sgl-project/sglang/actions/runs/52134850847/job/161209963211"],
        }
    ],
}

GOOD = {
    "day": {"status": "YELLOW", "new": "one accuracy regression", "ask": ["rerun the job on main"]},
    "problems": {
        "R6b87cc72": {
            "title": "Qwen3-30B-A3B GSM8K below 0.86",
            "status": "failed twice",
            "hypothesis": {"confidence": "LOW", "text": "unclear; may be variance", "disconfirming": "retry also below threshold"},
            "triage": "rerun; if persistent inspect range",
            "evidence": ["https://github.com/sgl-project/sglang/actions/runs/52134850847/job/161209963211"],
        }
    },
}


def test_context_contains_problem_and_evidence() -> None:
    ctx = build_context(FACTS)
    assert "R6b87cc72" in ctx["problems.md"]
    assert "Last pass" in ctx["problems.md"]
    assert "101 commits" in ctx["problems.md"]
    assert "previous-summary.md" in ctx
    assert "Workflow: `nightly-test-npu.yml`" in ctx["workflow-status.md"]


def test_extract_notes_fenced() -> None:
    raw = "noise\n```json daily-notes\n" + json.dumps(GOOD) + "\n```\n"
    notes = extract_notes(raw)
    assert notes["day"]["status"] == "YELLOW"


def test_validate_good() -> None:
    clean, report = validate_notes(GOOD, FACTS)
    assert report["errors"] == []
    assert clean["problems"]["R6b87cc72"]["hypothesis"]["confidence"] == "LOW"


def test_high_without_evidence_downgraded() -> None:
    bad = json.loads(json.dumps(GOOD))
    bad["problems"]["R6b87cc72"]["hypothesis"]["confidence"] = "HIGH"
    bad["problems"]["R6b87cc72"]["evidence"] = []
    clean, report = validate_notes(bad, FACTS)
    assert clean["problems"]["R6b87cc72"]["hypothesis"]["confidence"] == "MEDIUM"
    assert report["downgraded"]


def test_priority_and_at_rejected() -> None:
    bad = json.loads(json.dumps(GOOD))
    bad["problems"]["R6b87cc72"]["triage"] = "P0 urgent fix, ask @alice"
    clean, report = validate_notes(bad, FACTS)
    assert any("priority" in e for e in report["errors"])
    assert any("@-mentions" in e for e in report["errors"])


def test_suspect_requires_repo_and_sha() -> None:
    bad = json.loads(json.dumps(GOOD))
    bad["problems"]["R6b87cc72"]["suspect"] = {"repo": "radixark/miles", "pr": 1, "sha": "abc", "confidence": "LOW", "evidence": "https://github.com/x"}
    clean, report = validate_notes(bad, FACTS)
    assert "suspect" not in clean["problems"]["R6b87cc72"]
    assert report["dropped"]


def test_unknown_problem_dropped() -> None:
    bad = json.loads(json.dumps(GOOD))
    bad["problems"]["Rdeadbeef"] = {"title": "x"}
    clean, report = validate_notes(bad, FACTS)
    assert "Rdeadbeef" not in clean["problems"]
    assert any("unknown" in d for d in report["dropped"])


def test_render_issue() -> None:
    clean, report = validate_notes(GOOD, FACTS)
    md = render_issue(FACTS, clean, report)
    assert "# Daily Cross-Workflow Summary — 2026-12-28" in md
    assert "<!-- R6b87cc72 -->" in md
    assert "ci-monitor-job-clusters:v1" in md
    assert "No auto-rerun" in md
    assert "Dry-run" in md

def test_suspect_prose_evidence_accepted() -> None:
    good = json.loads(json.dumps(GOOD))
    good["problems"]["R6b87cc72"]["suspect"] = {
        "repo": "sgl-project/sglang",
        "pr": 59149,
        "sha": "dce7d11ff7638b62551a0adc62c8622ad0344a51",
        "confidence": "LOW",
        "evidence": "Touches NPU DeepSeek attention and enables SWR replay; merged between last pass and first fail.",
    }
    clean, report = validate_notes(good, FACTS)
    assert "suspect" in clean["problems"]["R6b87cc72"]
    assert report["dropped"] == []
    assert clean["problems"]["R6b87cc72"]["suspect"]["evidence"].startswith("Touches NPU")

