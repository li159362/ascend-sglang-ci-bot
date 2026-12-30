"""Fast/deep workflow orchestration tests with fakes (no network/OpenCode/publish)."""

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

LAST_PASS = "6512f42f98969fc425e662618e0898a4554a1ac6"
FIRST_FAIL = "29b0d26f62815a5d2e51cdc7ac3a78ddc9c7db8c"
SHA_53224 = "15875e035f63387ba17d02f4787c601e7b837506"
SHA_54400 = "28bf1376b2c91ac00286b2c2a168d49bb22c3bcc"

CHAINS = {
    LAST_PASS: [LAST_PASS],
    FIRST_FAIL: [LAST_PASS, "1111111111111111111111111111111111111111", SHA_54400, FIRST_FAIL],
    SHA_54400: [LAST_PASS, SHA_54400],
    SHA_53224: [LAST_PASS, FIRST_FAIL, SHA_53224],
}
PR_META = {
    (REPO, 53224): {"number": 53224, "merged_at": "2026-12-26T01:17:18Z", "merge_commit_sha": SHA_53224},
    (REPO, 54400): {"number": 54400, "merged_at": "2026-12-25T01:24:38Z", "merge_commit_sha": SHA_54400},
}


def _compare(base: str, head: str):
    if base == head:
        return {"status": "identical", "merge_base_commit": {"sha": base}}
    bc, hc = CHAINS.get(base), CHAINS.get(head)
    if not bc or not hc:
        return None
    if base in hc:
        return {"status": "ahead", "merge_base_commit": {"sha": base}}
    if head in bc:
        return {"status": "behind", "merge_base_commit": {"sha": head}}
    common = [s for s in bc if s in hc]
    return {"status": "diverged", "merge_base_commit": {"sha": common[-1] if common else ""}}


def _verifier() -> TimelineVerifier:
    return TimelineVerifier(REPO, compare_fn=_compare, pr_meta=PR_META)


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


def _deep_state_for(pid: str, candidate: dict, sig: str) -> dict:
    state = auto.empty_deep_state()
    state["days"] = {
        DAY: {
            "problems": {
                pid: {
                    "signature": sig,
                    "status": "done",
                    "candidates": [candidate],
                    "completed_at": NOW,
                    "run_id": "55",
                    "error": None,
                }
            }
        }
    }
    return state


def _suspect(pr: int, sha: str, confidence: str = "LOW") -> dict:
    return {
        "repo": REPO,
        "pr": pr,
        "sha": sha,
        "confidence": confidence,
        "evidence": "Touches the decode path; merged between last pass and first fail.",
    }


def test_fast_evidence_merges_done_deep_candidates_before_publish(monkeypatch, tmp_path: Path) -> None:
    psigs = auto.problem_signatures(FACTS)
    candidate = {
        "schema_version": "deep-candidate-v1",
        "problem_id": "R26166e8d",
        "suspects": [_suspect(54400, SHA_54400, "LOW")],
        "fixes": [],
    }
    deep = _deep_state_for("R26166e8d", candidate, psigs["R26166e8d"])
    decision, prepared = auto.prepare_from_facts(
        auto.empty_state(), FACTS, DAY, deep_state=deep, now=NOW
    )
    assert decision["deep_needed"] == ["R1d940b06", "R78b74b3a", "Rcd40d610", "Rde9dfa11"]
    calls: list = []
    monkeypatch.setattr(auto, "_evidence_notes", lambda facts, out, **kw: (copy.deepcopy(EVIDENCE_NOTES), {"generated": True, "fallback": False, "reason": None}))
    monkeypatch.setattr(auto, "publish_report", _fake_publish(calls))
    state_out = tmp_path / "state-evidence.json"
    result = auto.evidence_automation(
        FACTS,
        prepared,
        deep_state=deep,
        out_dir=tmp_path / "evidence",
        export_dir=tmp_path / "export",
        decision=decision,
        state_out=state_out,
        now=NOW,
        timeline=_verifier(),
    )
    assert result["deep_candidates_used"] == ["R26166e8d"]
    sent = calls[0]["notes"]
    # Deep candidate merged into evidence notes; evidence-only known fix #62322 kept.
    assert [s["pr"] for s in sent["problems"]["R26166e8d"]["suspects"]] == [54400]
    assert sent["problems"]["R78b74b3a"]["fix"] == {"repo": REPO, "pr": 62322}
    assert sent["meta"]["stage"] == "merged"
    assert calls[0]["kwargs"]["model"] == auto.DEFAULT_MODEL  # deep candidates are AI analysis

    state = json.loads(state_out.read_text(encoding="utf-8"))
    entry = state["days"][DAY]
    assert entry["last_published_signature"] == decision["signature"]
    assert entry["publish_stage"] == "fast"
    assert entry["deep_candidates_used"] == ["R26166e8d"]
    assert entry["pending"] is None
    assert "deep" not in entry and "merge_pending" not in entry


def test_fast_evidence_green_day_skips_opencode_and_marks_published(monkeypatch, tmp_path: Path) -> None:
    facts = _green_facts()
    decision, prepared = auto.prepare_from_facts(auto.empty_state(), facts, DAY, now=NOW)
    assert decision["deep_needed"] == []
    assert decision["dispatch_deep"] is False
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
    sent = calls[0]["notes"]
    assert sent["meta"]["mode"] == "facts-only"
    assert sent["problems"] == {}
    assert calls[0]["kwargs"]["model"] is None
    state = json.loads(state_out.read_text(encoding="utf-8"))
    entry = state["days"][DAY]
    assert entry["last_published_signature"] == decision["signature"]
    assert entry["publish_stage"] == "fast"
    assert entry["deep_candidates_used"] == []


def test_fast_evidence_falls_back_to_facts_only_and_still_publishes(monkeypatch, tmp_path: Path) -> None:
    decision, prepared = auto.prepare_from_facts(auto.empty_state(), FACTS, DAY, now=NOW)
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
    # Fast publishes without waiting for deep; deep_needed is handled by dispatch.
    assert entry["last_published_signature"] == decision["signature"]
    assert entry["pending"] is None
    assert "merge_pending" not in entry


def test_deep_merge_recomputes_fresh_facts_evidence_and_timeline_gate(monkeypatch, tmp_path: Path) -> None:
    cfg = load_config()
    psigs = auto.problem_signatures(FACTS)
    # Existing deep state: done for three problems; no entry for R78 (will fail) / Rmissing.
    existing = auto.empty_deep_state()
    existing["days"] = {
        DAY: {
            "problems": {
                pid: {
                    "signature": psigs[pid],
                    "status": "done",
                    "candidates": [{"schema_version": "deep-candidate-v1", "problem_id": pid, "suspects": [], "fixes": []}],
                    "completed_at": NOW,
                    "run_id": "40",
                    "error": None,
                }
                for pid in ("R1d940b06", "Rcd40d610", "Rde9dfa11")
            }
        }
    }
    deep_state_path = tmp_path / "deep.json"
    auto.save_deep_state(deep_state_path, existing)

    deep_dir = tmp_path / "deep"
    deep_dir.mkdir()
    candidate = {
        "schema_version": "deep-candidate-v1",
        "problem_id": "R26166e8d",
        "hypothesis": {"confidence": "LOW", "text": "Deep candidate", "disconfirming": "none found"},
        "suspects": [_suspect(53224, SHA_53224, "MEDIUM"), _suspect(54400, SHA_54400, "LOW")],
        "fixes": [],
    }
    (deep_dir / "deep-R26166e8d.json").write_text(json.dumps(candidate), encoding="utf-8")
    (deep_dir / "deep-R78b74b3a.failed.json").write_text(
        json.dumps({"problem_id": "R78b74b3a", "status": "failed", "error": "deep job timed out"}), encoding="utf-8"
    )
    prepared = {
        "problems": ["R26166e8d", "R78b74b3a", "Rmissing"],
        "requested_signatures": {
            "R26166e8d": psigs["R26166e8d"],
            "R78b74b3a": psigs["R78b74b3a"],
        },
        "problem_signatures": psigs,
    }
    evidence_calls: list = []
    monkeypatch.setattr("npu_ci_bot.automation._collect_day_facts", lambda *a, **k: (FACTS, [("wf", {"id": 1})]))
    monkeypatch.setattr(
        "npu_ci_bot.automation._evidence_notes",
        lambda facts, out, **kw: (evidence_calls.append(facts) or copy.deepcopy(EVIDENCE_NOTES), {"generated": True, "fallback": False, "reason": None}),
    )
    out = tmp_path / "merge"
    result = auto.deep_merge_automation(
        cfg,
        object(),
        day=DAY,
        deep_state_path=deep_state_path,
        state_out=tmp_path / "state-deep.json",
        prepared=prepared,
        deep_dir=deep_dir,
        out_dir=out,
        now=NOW,
        run_id="12345",
        timeline=_verifier(),
    )
    # Fresh facts + fresh evidence were recomputed at merge time.
    assert len(evidence_calls) == 1
    assert (out / "fresh-facts.json").exists()
    assert (out / "notes.merged.raw.json").exists()

    raw = json.loads((out / "notes.merged.raw.json").read_text(encoding="utf-8"))
    # Evidence-only fix retained; R261 candidate merged for raw; timeline gate drops #53224.
    assert raw["problems"]["R78b74b3a"]["fix"] == {"repo": REPO, "pr": 62322}
    assert {s["pr"] for s in raw["problems"]["R26166e8d"]["suspects"]} == {53224, 54400}
    clean = json.loads((out / "notes.merged.json").read_text(encoding="utf-8"))
    assert [s["pr"] for s in clean["problems"]["R26166e8d"]["suspects"]] == [54400]
    assert clean["problems"]["R26166e8d"]["suspect"]["confidence"] == "LOW"
    assert clean["problems"]["R78b74b3a"]["fix"] == {"repo": REPO, "pr": 62322}
    validation = json.loads((out / "validation.json").read_text(encoding="utf-8"))
    tl = {e["pr"]: e for e in validation["timeline"]}
    assert tl[53224]["status"] == "rejected" and "after first failure" in tl[53224]["reason"]
    assert tl[54400]["status"] == "accepted"

    state = json.loads((tmp_path / "state-deep.json").read_text(encoding="utf-8"))
    probs = state["days"][DAY]["problems"]
    assert probs["R26166e8d"]["status"] == "done"
    assert probs["R26166e8d"]["run_id"] == "12345"
    assert probs["R26166e8d"]["signature"] == psigs["R26166e8d"]
    assert [c["problem_id"] for c in probs["R26166e8d"]["candidates"]] == ["R26166e8d"]
    assert probs["R78b74b3a"]["status"] == "failed"
    assert "timed out" in probs["R78b74b3a"]["error"]
    assert probs["Rmissing"]["status"] == "failed"
    assert "not present" in probs["Rmissing"]["error"]
    assert probs["R1d940b06"]["status"] == "done" and probs["R1d940b06"]["run_id"] == "40"
    assert result["deep_state_updates"]["R26166e8d"]["status"] == "done"
    # Deep workflow never writes fast automation state.
    assert not (tmp_path / "automation.json").exists()


def test_deep_merge_stale_candidate_is_failed_not_merged(monkeypatch, tmp_path: Path) -> None:
    cfg = load_config()
    psigs = auto.problem_signatures(FACTS)
    deep_dir = tmp_path / "deep"
    deep_dir.mkdir()
    candidate = {
        "schema_version": "deep-candidate-v1",
        "problem_id": "R26166e8d",
        "suspects": [_suspect(54400, SHA_54400, "LOW")],
    }
    (deep_dir / "deep-R26166e8d.json").write_text(json.dumps(candidate), encoding="utf-8")
    prepared = {
        "problems": ["R26166e8d"],
        "requested_signatures": {"R26166e8d": "old-signature"},
        "problem_signatures": psigs,
    }
    monkeypatch.setattr("npu_ci_bot.automation._collect_day_facts", lambda *a, **k: (FACTS, [("wf", {"id": 1})]))
    monkeypatch.setattr(
        "npu_ci_bot.automation._evidence_notes",
        lambda facts, out, **kw: (copy.deepcopy(EVIDENCE_NOTES), {"generated": True, "fallback": False, "reason": None}),
    )
    out = tmp_path / "merge"
    auto.deep_merge_automation(
        cfg,
        object(),
        day=DAY,
        deep_state_path=tmp_path / "missing-deep.json",
        state_out=tmp_path / "state-deep.json",
        prepared=prepared,
        deep_dir=deep_dir,
        out_dir=out,
        now=NOW,
        run_id="9",
        timeline=_verifier(),
    )
    merged = json.loads((out / "notes.merged.raw.json").read_text(encoding="utf-8"))
    assert "54400" not in json.dumps(merged["problems"]["R26166e8d"])
    state = json.loads((tmp_path / "state-deep.json").read_text(encoding="utf-8"))
    entry = state["days"][DAY]["problems"]["R26166e8d"]
    assert entry["status"] == "failed"
    assert entry["candidates"] == []
    assert "older problem signature" in entry["error"]
    report = json.loads((out / "merge-report.json").read_text(encoding="utf-8"))
    assert "R26166e8d" in report["selection"]["stale_new"]


def test_deep_baseline_writes_notes_without_publish(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(
        "npu_ci_bot.automation._evidence_notes",
        lambda facts, out, **kw: (copy.deepcopy(EVIDENCE_NOTES), {"generated": True, "fallback": False, "reason": None}),
    )
    result = auto.deep_baseline_automation(FACTS, tmp_path / "baseline", timeline=_verifier())
    assert result["generated"] is True
    assert (tmp_path / "baseline" / "notes.baseline.json").exists()
    assert (tmp_path / "baseline" / "baseline-result.json").exists()


class _FakeGH:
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


def test_prepare_automation_in_progress_then_completed_with_deep_state_path(tmp_path: Path) -> None:
    cfg = load_config()
    state_path = tmp_path / "state.json"
    gh_output = tmp_path / "github-output.txt"

    dec1 = auto.prepare_automation(
        cfg,
        _FakeGH(status="in_progress", conclusion=None),
        state_path=state_path,
        deep_state_path=tmp_path / "missing-deep.json",
        state_out=tmp_path / "state-prepared.json",
        facts_out=tmp_path / "facts-inprogress.json",
        decision_out=tmp_path / "decision-inprogress.json",
        github_output=gh_output,
        day=DAY,
        now="2026-12-29T02:00:00Z",
    )
    assert dec1["changed"] is False
    assert dec1["reportable"] is False
    assert dec1["dispatch_deep"] is False
    assert "in-progress" in dec1["reason"]
    facts1 = json.loads((tmp_path / "facts-inprogress.json").read_text(encoding="utf-8"))
    assert facts1["partial"] is True
    assert len(facts1["in_progress_runs"]) == 2
    assert facts1["problems"] == []
    state1 = json.loads((tmp_path / "state-prepared.json").read_text(encoding="utf-8"))
    assert state1["days"][DAY]["last_checked_signature"] == dec1["signature"]
    assert "deep" not in state1["days"][DAY]
    out1 = gh_output.read_text(encoding="utf-8")
    assert "changed=false" in out1 and "dispatch_deep=false" in out1

    dec2 = auto.prepare_automation(
        cfg,
        _FakeGH(status="completed", conclusion="success"),
        state_path=tmp_path / "state-prepared.json",
        deep_state_path=tmp_path / "missing-deep.json",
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
    assert dec2["dispatch_deep"] is False
    assert dec2["completed_runs"] == [101, 102]
    facts2 = json.loads((tmp_path / "facts-done.json").read_text(encoding="utf-8"))
    assert facts2["partial"] is False
    assert facts2["problems"] == []
