"""Orchestration tests for automation evidence/merge wrappers (no network/OpenCode)."""

from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from npu_ci_bot import automation as auto
from npu_ci_bot.config import load_config
from npu_ci_bot.timeline import TimelineVerifier

BOT = Path(__file__).resolve().parents[1]
FACTS = json.loads((BOT / "phase1/day-facts-2026-12-29.json").read_text(encoding="utf-8"))
EVIDENCE_NOTES = json.loads((BOT / "phase3/issue-2026-12-29/notes.day.json").read_text(encoding="utf-8"))
DAY = "2026-12-29"
NOW = "2026-12-29T09:00:00Z"
REPO = "sgl-project/sglang"


def _green_facts() -> dict:
    facts = copy.deepcopy(FACTS)
    for r in facts.get("runs") or []:
        r["status"] = "completed"
        r["conclusion"] = "success"
    for w in facts.get("workflows") or []:
        for r in w.get("runs") or []:
            r["status"] = "completed"
            r["conclusion"] = "success"
    facts["problems"] = []
    facts["jobs"] = []
    facts["summary"]["failed_jobs"] = 0
    facts["summary"]["test_problems"] = 0
    facts["summary"]["infra_problems"] = 0
    facts["partial"] = False
    facts["in_progress_runs"] = []
    return facts


def _fake_publish(calls: list):
    def _publish(facts, raw_notes, **kwargs):
        calls.append({"facts": facts, "notes": raw_notes, "kwargs": kwargs})
        return {
            "title": "[CI Monitor] NPU Daily Report - " + DAY,
            "issue": {"number": 7, "url": "https://github.com/li159362/ascend-sglang-ci-bot/issues/7", "state": "open", "updated_at": NOW},
            "export": str(Path(kwargs["export_dir"]) / f"ai-report-{DAY}.json"),
            "validation": {"errors": [], "warnings": [], "downgraded": [], "dropped": [], "timeline": [], "later_candidates": []},
            "issue_comments": [],
            "issue_comments_meta": {},
            "no_publish": kwargs.get("no_publish", False),
        }
    return _publish


def test_evidence_wrapper_green_day_skips_opencode_and_marks_published(monkeypatch, tmp_path: Path) -> None:
    facts = _green_facts()
    decision, prepared = auto.prepare_from_facts(auto.empty_state(), facts, DAY, now=NOW)
    assert decision["merge_needed"] is False
    calls: list = []
    monkeypatch.setattr(auto, "publish_report", _fake_publish(calls))
    state_out = tmp_path / "state-evidence.json"
    result = auto.evidence_automation(
        facts,
        prepared,
        out_dir=tmp_path / "evidence",
        export_dir=tmp_path / "export",
        decision=decision,
        state_out=state_out,
        now=NOW,
        timeline=TimelineVerifier(),
    )
    assert result["fallback"] is False
    assert result["generated"] is False
    assert len(calls) == 1
    sent_notes = calls[0]["notes"]
    assert sent_notes["meta"]["mode"] == "facts-only"
    assert sent_notes["problems"] == {}
    assert calls[0]["kwargs"]["model"] is None  # no AI model claimed for facts-only
    state = json.loads(state_out.read_text(encoding="utf-8"))
    entry = state["days"][DAY]
    assert entry["last_published_signature"] == decision["signature"]
    assert entry["merge_pending"] is False
    assert entry["publish_stage"] == "evidence"
    assert result["issue"]["number"] == 7


def test_evidence_wrapper_falls_back_to_facts_only_when_opencode_fails(monkeypatch, tmp_path: Path) -> None:
    decision, prepared = auto.prepare_from_facts(auto.empty_state(), FACTS, DAY, now=NOW)
    assert decision["changed"] is True and decision["merge_needed"] is True
    calls: list = []
    monkeypatch.setattr(auto, "publish_report", _fake_publish(calls))
    monkeypatch.setenv("VOLC_API_KEY", "sk-test-only")
    monkeypatch.setenv("VOLC_BASE_URL", "https://volc-test.example/v1")
    state_out = tmp_path / "state-evidence.json"
    result = auto.evidence_automation(
        FACTS,
        prepared,
        out_dir=tmp_path / "evidence",
        export_dir=tmp_path / "export",
        decision=decision,
        state_out=state_out,
        opencode_cmd=[sys.executable, "-c", "import sys; sys.exit(1)"],
        timeout=20,
        now=NOW,
        timeline=TimelineVerifier(),
    )
    assert result["fallback"] is True
    assert result["generated"] is False
    assert result["fallback_reason"]
    notes = calls[0]["notes"]
    assert notes["meta"]["mode"] == "facts-only"
    assert notes["problems"] == {}
    assert calls[0]["kwargs"]["model"] is None
    state = json.loads(state_out.read_text(encoding="utf-8"))
    entry = state["days"][DAY]
    # merge is pending, so evidence alone must not mark the signature published.
    assert entry["merge_pending"] is True
    assert entry["last_evidence_signature"] == decision["signature"]
    assert entry.get("last_published_signature") is None
    assert entry["evidence_meta"]["mode"] == "facts-only"


def test_merge_wrapper_merges_candidates_into_evidence_and_updates_state(monkeypatch, tmp_path: Path) -> None:
    decision, prepared = auto.prepare_from_facts(auto.empty_state(), FACTS, DAY, now=NOW)
    deep_dir = tmp_path / "deep"
    deep_dir.mkdir()
    candidate = {
        "schema_version": "deep-candidate-v1",
        "problem_id": "R26166e8d",
        "hypothesis": {"confidence": "LOW", "text": "candidate", "disconfirming": "none found"},
        "suspects": [
            {
                "repo": REPO,
                "pr": 54400,
                "sha": "28bf1376b2c91ac00286b2c2a168d49bb22c3bcc",
                "confidence": "LOW",
                "evidence": "Touches decode path.",
            }
        ],
        "fixes": [],
        "evidence": ["https://github.com/sgl-project/sglang/pull/54400"],
    }
    (deep_dir / "deep-R26166e8d.json").write_text(json.dumps(candidate), encoding="utf-8")
    calls: list = []
    monkeypatch.setattr(auto, "publish_report", _fake_publish(calls))
    state_out = tmp_path / "state-final.json"
    result = auto.merge_automation(
        FACTS,
        prepared,
        evidence_notes=EVIDENCE_NOTES,
        deep_dir=deep_dir,
        out_dir=tmp_path / "merge",
        export_dir=tmp_path / "export",
        decision=decision,
        state_out=state_out,
        now=NOW,
        timeline=TimelineVerifier(),
    )
    raw = json.loads((tmp_path / "merge" / "notes.merged.raw.json").read_text(encoding="utf-8"))
    # Evidence-only findings are preserved; deep candidate is appended.
    assert raw["problems"]["R78b74b3a"]["fix"] == {"repo": REPO, "pr": 62322}
    assert raw["problems"]["R26166e8d"]["title"] == EVIDENCE_NOTES["problems"]["R26166e8d"]["title"]
    assert raw["problems"]["R26166e8d"]["triage"] == EVIDENCE_NOTES["problems"]["R26166e8d"]["triage"]
    assert [s["pr"] for s in raw["problems"]["R26166e8d"]["suspects"]] == [54400]
    assert raw["meta"]["stage"] == "merged"

    state = json.loads(state_out.read_text(encoding="utf-8"))
    entry = state["days"][DAY]
    assert entry["last_published_signature"] == decision["signature"]
    assert entry["merge_pending"] is False
    assert entry["publish_stage"] == "merged"
    assert entry["deep"]["R26166e8d"]["candidate"]["suspects"][0]["pr"] == 54400
    assert result["candidates"] == 1
    merge_report = json.loads((tmp_path / "merge" / "merge-report.json").read_text(encoding="utf-8"))
    assert merge_report["candidates_selected"] == 1
    assert merge_report["selection"]["new"] == ["R26166e8d"]
    assert calls and calls[0]["notes"]["meta"]["stage"] == "merged"


def test_merge_wrapper_no_publish_does_not_advance_state(monkeypatch, tmp_path: Path) -> None:
    decision, prepared = auto.prepare_from_facts(auto.empty_state(), FACTS, DAY, now=NOW)
    calls: list = []
    monkeypatch.setattr(auto, "publish_report", _fake_publish(calls))
    state_out = tmp_path / "state-final.json"
    auto.merge_automation(
        FACTS,
        prepared,
        evidence_notes=EVIDENCE_NOTES,
        deep_dir=None,
        out_dir=tmp_path / "merge",
        export_dir=tmp_path / "export",
        decision=decision,
        state_out=state_out,
        no_publish=True,
        now=NOW,
        timeline=TimelineVerifier(),
    )
    state = json.loads(state_out.read_text(encoding="utf-8"))
    assert state["days"][DAY].get("last_published_signature") is None
    assert state["days"][DAY]["merge_pending"] is False
    assert calls[0]["kwargs"]["no_publish"] is True


class _FakeGH:
    """Minimal read-only GitHub fake for prepare_automation (one run per workflow)."""

    def __init__(self, *, status: str, conclusion: str | None):
        self.status = status
        self.conclusion = conclusion
        self.runs = {
            "nightly-test-npu.yml": [
                {
                    "id": 101,
                    "event": "schedule",
                    "head_branch": "main",
                    "head_sha": "a" * 40,
                    "created_at": "2026-12-28T16:06:03Z",
                    "status": status,
                    "conclusion": conclusion,
                    "html_url": "https://github.com/sgl-project/sglang/actions/runs/101",
                    "run_attempt": 1,
                    "updated_at": "2026-12-29T02:00:00Z",
                }
            ],
            "nightly-pr-test-npu.yml": [
                {
                    "id": 102,
                    "event": "schedule",
                    "head_branch": "main",
                    "head_sha": "b" * 40,
                    "created_at": "2026-12-28T20:07:55Z",
                    "status": status,
                    "conclusion": conclusion,
                    "html_url": "https://github.com/sgl-project/sglang/actions/runs/102",
                    "run_attempt": 1,
                    "updated_at": "2026-12-29T02:00:00Z",
                }
            ],
        }

    def workflow_runs(self, api_name, *, event=None, branch=None, per_page=30):
        return list(self.runs.get(api_name, []))

    def run(self, run_id):
        for runs in self.runs.values():
            for r in runs:
                if r["id"] == run_id:
                    return dict(r)
        raise AssertionError(f"unknown run {run_id}")

    def run_jobs(self, run_id):
        return []

    def compare(self, base, head):
        return {"status": "identical", "total_commits": 0, "commits": [], "html_url": "https://github.com/sgl-project/sglang/compare/x...y"}


def test_prepare_automation_in_progress_then_completed_with_fake_github(tmp_path: Path) -> None:
    cfg = load_config()
    state_path = tmp_path / "state.json"
    gh_output = tmp_path / "github-output.txt"

    # First hourly check: both runs still in progress, no failed jobs -> wait/state only.
    dec1 = auto.prepare_automation(
        cfg,
        _FakeGH(status="in_progress", conclusion=None),
        state_path=state_path,
        state_out=tmp_path / "state-prepared.json",
        facts_out=tmp_path / "facts-inprogress.json",
        decision_out=tmp_path / "decision-inprogress.json",
        github_output=gh_output,
        day=DAY,
        now="2026-12-29T02:00:00Z",
    )
    assert dec1["changed"] is False
    assert dec1["reportable"] is False
    assert "in-progress" in dec1["reason"]
    facts1 = json.loads((tmp_path / "facts-inprogress.json").read_text(encoding="utf-8"))
    assert facts1["partial"] is True
    assert len(facts1["in_progress_runs"]) == 2
    assert facts1["problems"] == []
    state1 = json.loads((tmp_path / "state-prepared.json").read_text(encoding="utf-8"))
    assert state1["days"][DAY]["last_checked_signature"] == dec1["signature"]
    out1 = gh_output.read_text(encoding="utf-8")
    assert "changed=false" in out1

    # Run completes green -> final report is due (no deep, no problems).
    dec2 = auto.prepare_automation(
        cfg,
        _FakeGH(status="completed", conclusion="success"),
        state_path=tmp_path / "state-prepared.json",
        state_out=tmp_path / "state-final-prepared.json",
        facts_out=tmp_path / "facts-done.json",
        decision_out=tmp_path / "decision-done.json",
        github_output=gh_output,
        day=DAY,
        now="2026-12-29T03:00:00Z",
    )
    assert dec2["changed"] is True
    assert dec2["reportable"] is True
    assert dec2["deep_needed"] == []
    assert dec2["merge_needed"] is False
    assert dec2["completed_runs"] == [101, 102]
    facts2 = json.loads((tmp_path / "facts-done.json").read_text(encoding="utf-8"))
    assert facts2["partial"] is False
    assert facts2["problems"] == []
