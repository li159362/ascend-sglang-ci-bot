"""Fast/deep split state + change-detection + dispatch tests (no network)."""

from __future__ import annotations

import copy
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from npu_ci_bot.automation import (
    DEEP_STATE_SCHEMA_VERSION,
    STATE_SCHEMA_VERSION,
    AutomationError,
    active_deep_runs,
    assert_dispatch_repo,
    assert_state_commit_remote,
    beijing_day,
    commit_state,
    deep_prepare_automation,
    deep_state_report,
    dispatch_deep_workflow,
    done_deep_candidates,
    empty_deep_state,
    empty_state,
    facts_only_notes,
    load_deep_state,
    load_state,
    prepare_from_facts,
    problem_signatures,
    run_signature,
    save_deep_state,
    save_state,
    select_deep_candidates_for_merge,
    update_deep_state,
    update_state_evidence,
)
from npu_ci_bot.config import load_config
from npu_ci_bot.phase2 import validate_notes

BOT = Path(__file__).resolve().parents[1]
FACTS = json.loads((BOT / "phase1/day-facts-2026-12-29.json").read_text(encoding="utf-8"))
DAY = "2026-12-29"
NOW = "2026-12-29T09:00:00Z"
LATER = "2026-12-29T10:00:00Z"


def _deep_candidate(pid: str) -> dict:
    return {"schema_version": "deep-candidate-v1", "problem_id": pid, "suspects": [], "fixes": []}


def _done_deep_state(facts: dict, *, skip: set[str] | None = None) -> dict:
    state = empty_deep_state()
    psigs = problem_signatures(facts)
    probs = {}
    for p in facts["problems"]:
        pid = p["id"]
        if skip and pid in skip:
            continue
        probs[pid] = {
            "signature": psigs[pid],
            "status": "done",
            "candidates": [_deep_candidate(pid)],
            "completed_at": NOW,
            "run_id": "100",
            "error": None,
        }
    state["days"] = {DAY: {"problems": probs}}
    return state


def _minimal_facts(*, status: str, conclusion: str | None, problems: list | None = None) -> dict:
    facts = copy.deepcopy(FACTS)
    for r in facts.get("runs") or []:
        r["status"] = status
        r["conclusion"] = conclusion
    for w in facts.get("workflows") or []:
        for r in w.get("runs") or []:
            r["status"] = status
            r["conclusion"] = conclusion
    facts["problems"] = problems if problems is not None else []
    facts["jobs"] = []
    facts["summary"]["failed_jobs"] = 0
    facts["summary"]["test_problems"] = 0
    facts["summary"]["infra_problems"] = 0
    facts["partial"] = status != "completed"
    facts["in_progress_runs"] = [r for r in facts["runs"] if r.get("status") != "completed"]
    return facts


def _fast_published_state(facts: dict, deep_state: dict | None = None) -> dict:
    decision, prepared = prepare_from_facts(empty_state(), facts, DAY, deep_state=deep_state or empty_deep_state(), now=NOW)
    used = (done_deep_candidates(facts, deep_state or empty_deep_state())[0] if deep_state else [])
    return update_state_evidence(prepared, facts, decision, {"stage": "fast"}, NOW, candidates_used=used)


def test_beijing_day_boundary() -> None:
    assert beijing_day("2026-12-28T16:06:03Z") == "2026-12-29"
    assert beijing_day("2026-12-28T15:59:59Z") == "2026-12-28"


def test_first_run_deep_needed_from_separate_deep_state() -> None:
    decision, prepared = prepare_from_facts(empty_state(), FACTS, DAY, deep_state=empty_deep_state(), now=NOW)
    assert decision["changed"] is True
    assert decision["reportable"] is True
    assert decision["previous_published_signature"] is None
    assert decision["signature"] == run_signature(FACTS)
    assert set(decision["deep_needed"]) == {p["id"] for p in FACTS["problems"]}
    assert decision["deep_needed_count"] == 5
    assert set(decision["deep_problems"]) == {p["id"] for p in FACTS["problems"]}
    assert decision["dispatch_deep"] is True
    assert {x["problem_id"] for x in decision["deep_matrix"]["include"]} == {p["id"] for p in FACTS["problems"]}
    assert "merge_needed" not in decision

    entry = prepared["days"][DAY]
    assert prepared["schema_version"] == STATE_SCHEMA_VERSION
    assert entry["last_checked_signature"] == decision["signature"]
    assert entry.get("last_published_signature") is None
    assert "deep" not in entry and "merge_pending" not in entry
    assert entry["pending"]["dispatch_deep"] is True


def test_done_deep_candidates_reused_failed_and_stale_need_deep() -> None:
    deep = _done_deep_state(FACTS)
    psigs = problem_signatures(FACTS)
    deep["days"][DAY]["problems"]["R78b74b3a"]["signature"] = "old-signature"
    deep["days"][DAY]["problems"]["Rcd40d610"] = {
        "signature": psigs["Rcd40d610"],
        "status": "failed",
        "candidates": [],
        "completed_at": NOW,
        "run_id": "100",
        "error": "timeout",
    }
    del deep["days"][DAY]["problems"]["Rde9dfa11"]
    rep = deep_state_report(FACTS, deep)
    assert rep["done"] == ["R1d940b06", "R26166e8d"]
    assert rep["stale"] == ["R78b74b3a"]
    assert rep["failed"] == ["Rcd40d610"]
    assert rep["missing"] == ["Rde9dfa11"]

    cands, crep = done_deep_candidates(FACTS, deep)
    assert [c["problem_id"] for c in cands] == ["R1d940b06", "R26166e8d"]
    assert crep["done"] == ["R1d940b06", "R26166e8d"]

    decision, _ = prepare_from_facts(empty_state(), FACTS, DAY, deep_state=deep, now=NOW)
    assert decision["existing_deep"] == ["R1d940b06", "R26166e8d"]
    assert set(decision["deep_needed"]) == {"R78b74b3a", "Rcd40d610", "Rde9dfa11"}
    assert decision["dispatch_deep"] is True


def test_fast_evidence_marks_published_without_waiting_for_deep() -> None:
    decision, prepared = prepare_from_facts(empty_state(), FACTS, DAY, deep_state=empty_deep_state(), now=NOW)
    used = [{"problem_id": "R26166e8d", "suspects": []}]
    state = update_state_evidence(prepared, FACTS, decision, {"stage": "fast"}, NOW, candidates_used=used)
    entry = state["days"][DAY]
    assert entry["last_published_signature"] == decision["signature"]
    assert entry["last_evidence_signature"] == decision["signature"]
    assert entry["publish_stage"] == "fast"
    assert entry["deep_candidates_used"] == ["R26166e8d"]
    assert entry["pending"] is None
    assert "deep" not in entry and "merge_pending" not in entry


def test_unchanged_day_after_fast_publish_does_not_dispatch_deep() -> None:
    deep = _done_deep_state(FACTS)
    state = _fast_published_state(FACTS, deep)
    decision, prepared = prepare_from_facts(state, FACTS, DAY, deep_state=deep, now=LATER)
    assert decision["changed"] is False
    assert decision["reason"] == "unchanged"
    assert decision["deep_needed"] == []
    assert decision["dispatch_deep"] is False
    assert set(decision["existing_deep"]) == {p["id"] for p in FACTS["problems"]}
    assert prepared["days"][DAY]["last_checked_at"] == LATER
    assert prepared["days"][DAY]["last_published_signature"] == run_signature(FACTS)


def test_unchanged_day_with_missing_deep_does_not_dispatch_hourly() -> None:
    state = _fast_published_state(FACTS, empty_deep_state())
    decision, _ = prepare_from_facts(state, FACTS, DAY, deep_state=empty_deep_state(), now=LATER)
    assert decision["changed"] is False
    assert decision["deep_needed"] == []
    assert decision["dispatch_deep"] is False


def test_force_requests_deep_for_all_problems_even_when_done() -> None:
    deep = _done_deep_state(FACTS)
    state = _fast_published_state(FACTS, deep)
    forced, _ = prepare_from_facts(state, FACTS, DAY, deep_state=deep, now=LATER, force=True)
    assert forced["changed"] is True
    assert forced["reason"] == "forced"
    assert set(forced["deep_needed"]) == {p["id"] for p in FACTS["problems"]}
    assert forced["dispatch_deep"] is True


def test_new_problem_triggers_only_that_deep() -> None:
    deep = _done_deep_state(FACTS)
    state = _fast_published_state(FACTS, deep)
    changed = copy.deepcopy(FACTS)
    new_p = copy.deepcopy(next(p for p in FACTS["problems"] if p["id"] == "R78b74b3a"))
    new_p["id"] = "Rfeedface"
    new_p["key"] = "Rfeedface"
    new_p["title"] = "new failure in nightly-pr"
    new_p["workflows"] = ["nightly-pr-test-npu.yml"]
    new_p["jobs"] = [dict(j, workflow="nightly-pr-test-npu.yml") for j in new_p["jobs"]]
    changed["problems"].append(new_p)

    assert run_signature(changed) != run_signature(FACTS)
    decision, _ = prepare_from_facts(state, changed, DAY, deep_state=deep, now=LATER)
    assert decision["changed"] is True
    assert decision["deep_needed"] == ["Rfeedface"]
    assert decision["dispatch_deep"] is True
    assert "R26166e8d" in decision["existing_deep"]


def test_in_progress_without_failures_waits_then_final_green_reports_without_deep() -> None:
    in_progress = _minimal_facts(status="in_progress", conclusion=None)
    dec, prepared = prepare_from_facts(empty_state(), in_progress, DAY, deep_state=empty_deep_state(), now=NOW)
    assert dec["reportable"] is False
    assert dec["changed"] is False
    assert dec["deep_needed"] == []
    assert dec["dispatch_deep"] is False
    assert "in-progress" in dec["reason"]
    assert prepared["days"][DAY]["last_checked_signature"] == dec["signature"]

    dec_same, _ = prepare_from_facts(prepared, in_progress, DAY, deep_state=empty_deep_state(), now=LATER)
    assert dec_same["changed"] is False
    assert "in-progress" in dec_same["reason"]

    done = _minimal_facts(status="completed", conclusion="success")
    dec_done, _ = prepare_from_facts(prepared, done, DAY, deep_state=empty_deep_state(), now=LATER)
    assert dec_done["changed"] is True
    assert dec_done["reportable"] is True
    assert dec_done["deep_needed"] == []
    assert dec_done["dispatch_deep"] is False
    assert len(dec_done["completed_runs"]) == len(done["runs"])


def test_in_progress_final_update_reuses_done_deep_and_does_not_redispatch() -> None:
    deep = _done_deep_state(FACTS)
    state = _fast_published_state(FACTS, deep)
    partial = copy.deepcopy(FACTS)
    for r in partial["runs"]:
        r["status"] = "in_progress"
        r["conclusion"] = None
    for w in partial["workflows"]:
        for r in w["runs"]:
            r["status"] = "in_progress"
            r["conclusion"] = None
    partial["partial"] = True
    partial["in_progress_runs"] = list(partial["runs"])

    dec, _ = prepare_from_facts(state, partial, DAY, deep_state=deep, now=LATER)
    assert dec["changed"] is True
    assert dec["reportable"] is True
    assert dec["deep_needed"] == []
    assert dec["dispatch_deep"] is False
    assert set(dec["existing_deep"]) == {p["id"] for p in FACTS["problems"]}
    assert len(dec["in_progress_runs"]) == len(FACTS["runs"])

    partial2 = copy.deepcopy(partial)
    first = partial2["problems"][0]
    first["jobs"][0]["id"] += 1
    dec2, _ = prepare_from_facts(state, partial2, DAY, deep_state=deep, now=LATER)
    assert dec2["changed"] is True
    assert first["id"] in dec2["deep_needed"]


def test_select_deep_candidates_for_merge_prefers_new_and_rejects_stale() -> None:
    deep = _done_deep_state(FACTS, skip={"R26166e8d"})
    psigs = problem_signatures(FACTS)
    new = [{"problem_id": "R26166e8d", "suspects": [{"pr": 1}]}]
    selected, report = select_deep_candidates_for_merge(
        FACTS, deep, new, prepared_signatures=psigs
    )
    by_pid = {c["problem_id"]: c for c in selected}
    assert by_pid["R26166e8d"]["suspects"] == [{"pr": 1}]
    assert report["new"] == ["R26166e8d"]
    assert set(report["state"]) == {p["id"] for p in FACTS["problems"] if p["id"] != "R26166e8d"}

    stale_sigs = dict(psigs)
    stale_sigs["R26166e8d"] = "old-signature"
    selected2, report2 = select_deep_candidates_for_merge(
        FACTS, deep, new, prepared_signatures=stale_sigs
    )
    assert "R26166e8d" not in {c["problem_id"] for c in selected2}
    assert report2["stale_new"] == ["R26166e8d"]


def test_update_deep_state_preserves_other_days_and_problems() -> None:
    existing = _done_deep_state(FACTS)
    existing["days"]["2026-12-28"] = {"problems": {"Rold": {"status": "done", "signature": "s", "candidates": []}}}
    updated = update_deep_state(
        existing,
        DAY,
        {
            "R26166e8d": {
                "signature": "new",
                "status": "failed",
                "candidates": [],
                "error": "timeout",
                "completed_at": LATER,
            }
        },
        run_id="999",
        now=LATER,
    )
    assert updated["days"]["2026-12-28"]["problems"]["Rold"]["status"] == "done"
    assert updated["days"][DAY]["problems"]["R26166e8d"]["status"] == "failed"
    assert updated["days"][DAY]["problems"]["R26166e8d"]["run_id"] == "999"
    assert updated["days"][DAY]["problems"]["R78b74b3a"]["status"] == "done"
    assert updated["schema_version"] == DEEP_STATE_SCHEMA_VERSION


def test_facts_only_notes_never_invent_ai_findings() -> None:
    notes = facts_only_notes(FACTS, reason="OpenCode unavailable")
    assert notes["meta"]["mode"] == "facts-only"
    assert notes["meta"]["stage"] == "evidence"
    assert notes["problems"] == {}
    assert notes["day"]["status"] == "RED"
    assert "facts only" in notes["day"]["new"].lower()
    assert notes["day"]["ask"] == []

    green = facts_only_notes(_minimal_facts(status="completed", conclusion="success"))
    assert green["day"]["status"] == "GREEN"
    partial = facts_only_notes(_minimal_facts(status="in_progress", conclusion=None))
    assert partial["day"]["status"] == "YELLOW"


def test_facts_only_notes_sanitize_untrusted_failure_text() -> None:
    notes = facts_only_notes(FACTS, reason="P0 urgent @alice <!-- hidden -->")
    clean, report = validate_notes(notes, FACTS)
    assert report["errors"] == []
    assert clean["meta"]["mode"] == "facts-only"
    assert "P0" not in json.dumps(clean)
    assert "@alice" not in json.dumps(clean)


def test_state_roundtrip_and_corrupt_state_fail_closed(tmp_path: Path) -> None:
    fast = empty_state()
    p = tmp_path / "automation.json"
    save_state(p, fast)
    assert load_state(p)["schema_version"] == STATE_SCHEMA_VERSION
    assert load_state(tmp_path / "missing.json")["days"] == {}

    deep = empty_deep_state()
    dp = tmp_path / "deep.json"
    save_deep_state(dp, deep)
    assert load_deep_state(dp)["schema_version"] == DEEP_STATE_SCHEMA_VERSION
    assert load_deep_state(tmp_path / "missing-deep.json")["days"] == {}

    compact = tmp_path / "compact.json"
    compact.write_text(
        json.dumps({DAY: {"problems": {"R1": {"status": "done", "signature": "s", "candidates": []}}}}),
        encoding="utf-8",
    )
    loaded = load_deep_state(compact)
    assert loaded["schema_version"] == DEEP_STATE_SCHEMA_VERSION
    assert loaded["days"][DAY]["problems"]["R1"]["status"] == "done"

    for name, payload in (
        ("bad.json", "{not json"),
        ("wrong.json", json.dumps({"schema_version": "other", "days": {}})),
    ):
        f = tmp_path / name
        f.write_text(payload, encoding="utf-8")
        with pytest.raises(AutomationError):
            load_state(f)
    bad_deep = tmp_path / "bad-deep.json"
    bad_deep.write_text("{not json", encoding="utf-8")
    with pytest.raises(AutomationError):
        load_deep_state(bad_deep)
    wrong_deep = tmp_path / "wrong-deep.json"
    wrong_deep.write_text(json.dumps({"schema_version": "other", "days": {}}), encoding="utf-8")
    with pytest.raises(AutomationError):
        load_deep_state(wrong_deep)


def test_state_commit_remote_guard() -> None:
    assert_state_commit_remote("https://github.com/li159362/ascend-sglang-ci-bot.git")
    assert_state_commit_remote("https://github.com/li159362/ascend-sglang-ci-bot")
    assert_state_commit_remote("git@github.com:li159362/ascend-sglang-ci-bot.git")
    for bad in (
        "https://github.com/sgl-project/sglang.git",
        "https://github.com/sgl-project/sglang-ci-bot.git",
        "git@github.com:sgl-project/sglang.git",
        "https://github.com/someone/ascend-sglang-ci-bot.git",
        "https://github.com/li159362/other-repo.git",
        "not-a-remote",
    ):
        with pytest.raises(AutomationError):
            assert_state_commit_remote(bad)


def test_commit_state_guards_remote_and_supports_fast_and_deep_dry_run(tmp_path: Path) -> None:
    if shutil.which("git") is None:
        pytest.skip("git not available")
    repo = tmp_path / "bot"
    repo.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    subprocess.run(
        ["git", "remote", "add", "origin", "https://github.com/li159362/ascend-sglang-ci-bot.git"],
        cwd=repo,
        check=True,
    )

    fast_state = tmp_path / "state.json"
    save_state(fast_state, empty_state())
    out = commit_state(fast_state, repo, dry_run=True)
    assert out["kind"] == "fast" and out["would_commit"] is True
    assert Path(out["target"]).as_posix().endswith(".ci-state/automation.json")
    assert not (repo / ".ci-state" / "automation.json").exists()

    deep_state = tmp_path / "deep.json"
    save_deep_state(deep_state, empty_deep_state())
    out_deep = commit_state(deep_state, repo, kind="deep", dry_run=True)
    assert out_deep["kind"] == "deep" and out_deep["would_commit"] is True
    assert Path(out_deep["target"]).as_posix().endswith(".ci-state/deep.json")
    assert not (repo / ".ci-state" / "deep.json").exists()

    subprocess.run(
        ["git", "remote", "set-url", "origin", "https://github.com/sgl-project/sglang.git"],
        cwd=repo,
        check=True,
    )
    with pytest.raises(AutomationError):
        commit_state(fast_state, repo, dry_run=True)
    with pytest.raises(AutomationError):
        commit_state(deep_state, repo, kind="deep", dry_run=True)
    assert not (repo / ".ci-state").exists()


class _Proc:
    def __init__(self, returncode: int = 0, stdout: str = "", stderr: str = ""):
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr


def _gh_runner(*, runs: list[dict] | None = None, dispatch_rc: int = 0, dispatch_out: str = ""):
    calls: list[list[str]] = []

    def run(cmd, env=None):
        calls.append(list(cmd))
        if cmd[:3] == ["gh", "run", "list"]:
            return _Proc(0, json.dumps(runs or []))
        if cmd[:3] == ["gh", "workflow", "run"]:
            return _Proc(dispatch_rc, dispatch_out, "" if dispatch_rc == 0 else "dispatch failed")
        raise AssertionError(f"unexpected command {cmd}")

    return run, calls


def test_dispatch_deep_skips_when_active_run_exists() -> None:
    runs = [
        {"databaseId": 1, "status": "in_progress", "conclusion": None, "displayTitle": "deep"},
        {"databaseId": 2, "status": "completed", "conclusion": "success", "displayTitle": "old"},
    ]
    runner, calls = _gh_runner(runs=runs)
    out = dispatch_deep_workflow(
        day=DAY,
        problems="R26166e8d,R78b74b3a",
        runner=runner,
        env={"GH_TOKEN": "x"},
    )
    assert out["dispatched"] is False
    assert out["reason"] == "active deep run already queued/in_progress"
    assert len(calls) == 1 and calls[0][:3] == ["gh", "run", "list"]
    assert "npu-ci-ai-deep.yml" in calls[0]
    assert calls[0][calls[0].index("--workflow") + 1] == "npu-ci-ai-deep.yml"


def test_dispatch_deep_when_idle_passes_day_and_problems() -> None:
    runs = [{"databaseId": 2, "status": "completed", "conclusion": "success"}]
    runner, calls = _gh_runner(runs=runs)
    out = dispatch_deep_workflow(
        day=DAY,
        problems=["R26166e8d", "R78b74b3a"],
        runner=runner,
        env={"GH_TOKEN": "x"},
    )
    assert out["dispatched"] is True
    assert len(calls) == 2
    assert calls[0][:3] == ["gh", "run", "list"]
    assert calls[1][:3] == ["gh", "workflow", "run"]
    assert "npu-ci-ai-deep.yml" in calls[1]
    assert "--repo" in calls[1] and calls[1][calls[1].index("--repo") + 1] == "li159362/ascend-sglang-ci-bot"
    assert "--ref" in calls[1] and calls[1][calls[1].index("--ref") + 1] == "main"
    assert f"day={DAY}" in calls[1]
    assert "problems=R26166e8d,R78b74b3a" in calls[1]
    assert not any("sgl-project" in part for part in calls[1])


def test_dispatch_deep_queued_and_waiting_are_active() -> None:
    for status in ("queued", "in_progress", "waiting", "requested", "pending"):
        active = active_deep_runs(runner=_gh_runner(runs=[{"databaseId": 9, "status": status}])[0], env={})
        assert [r["databaseId"] for r in active] == [9]
    assert active_deep_runs(runner=_gh_runner(runs=[{"databaseId": 9, "status": "completed"}])[0], env={}) == []


def test_dispatch_deep_refuses_sglang_and_dry_run_does_not_dispatch() -> None:
    for bad in ("sgl-project/sglang", "sgl-project/sglang-ci", "someone/else"):
        with pytest.raises(AutomationError):
            assert_dispatch_repo(bad)
        with pytest.raises(AutomationError):
            dispatch_deep_workflow(day=DAY, repo=bad, runner=lambda c, e: _Proc(0, "[]"), env={})

    runner, calls = _gh_runner(runs=[])
    out = dispatch_deep_workflow(day=DAY, problems="R1", runner=runner, env={}, dry_run=True)
    assert out["dry_run"] is True and out["would_dispatch"] is True
    assert len(calls) == 1
    assert "gh workflow run" not in " ".join(calls[0])


def test_dispatch_deep_raises_when_gh_dispatch_fails() -> None:
    runner, calls = _gh_runner(runs=[], dispatch_rc=1)
    with pytest.raises(AutomationError):
        dispatch_deep_workflow(day=DAY, problems="R1", runner=runner, env={})
    assert len(calls) == 2


def test_deep_prepare_filters_requested_problems_and_writes_signatures(monkeypatch, tmp_path: Path) -> None:
    cfg = load_config()
    monkeypatch.setattr("npu_ci_bot.automation._collect_day_facts", lambda *a, **k: (FACTS, [("wf", {"id": 1})]))
    gh_out = tmp_path / "gh-output.txt"
    result = deep_prepare_automation(
        cfg,
        object(),
        day=DAY,
        problems="R26166e8d,UnknownPID",
        facts_out=tmp_path / "facts.json",
        requested_out=tmp_path / "requested.json",
        github_output=gh_out,
        now=NOW,
    )
    assert result["has_runs"] is True
    assert result["problems"] == ["R26166e8d"]
    assert result["unknown_problems"] == ["UnknownPID"]
    assert result["deep_needed"] is True
    assert result["requested_signatures"] == {"R26166e8d": problem_signatures(FACTS)["R26166e8d"]}
    assert result["deep_matrix"] == {"include": [{"problem_id": "R26166e8d"}]}
    req = json.loads((tmp_path / "requested.json").read_text(encoding="utf-8"))
    assert req["problems"] == ["R26166e8d"]
    assert req["requested_signatures"]["R26166e8d"]
    assert "R78b74b3a" in req["problem_signatures"]
    out = gh_out.read_text(encoding="utf-8")
    assert "has_runs=true" in out and "deep_needed=true" in out
    assert "requested_problems=R26166e8d" in out


def test_deep_prepare_all_problems_and_no_runs(monkeypatch, tmp_path: Path) -> None:
    cfg = load_config()
    monkeypatch.setattr("npu_ci_bot.automation._collect_day_facts", lambda *a, **k: (FACTS, [("wf", {"id": 1})]))
    allp = deep_prepare_automation(cfg, object(), day=DAY, now=NOW)
    assert set(allp["problems"]) == {p["id"] for p in FACTS["problems"]}
    assert allp["deep_needed"] is True

    monkeypatch.setattr("npu_ci_bot.automation._collect_day_facts", lambda *a, **k: (None, []))
    gh_out = tmp_path / "gh2.txt"
    empty = deep_prepare_automation(
        cfg,
        object(),
        day=DAY,
        facts_out=tmp_path / "e-facts.json",
        requested_out=tmp_path / "e-requested.json",
        github_output=gh_out,
        now=NOW,
    )
    assert empty["has_runs"] is False
    assert empty["problems"] == []
    assert empty["deep_needed"] is False
    assert empty["deep_matrix"] == {"include": [{"problem_id": "_none"}]}
    out = gh_out.read_text(encoding="utf-8")
    assert "has_runs=false" in out and "deep_needed=false" in out


def test_deep_prepare_unknown_only_marks_not_needed(monkeypatch) -> None:
    cfg = load_config()
    monkeypatch.setattr("npu_ci_bot.automation._collect_day_facts", lambda *a, **k: (FACTS, [("wf", {"id": 1})]))
    res = deep_prepare_automation(cfg, object(), day=DAY, problems="Rdeadbeef", now=NOW)
    assert res["problems"] == []
    assert res["unknown_problems"] == ["Rdeadbeef"]
    assert res["deep_needed"] is False


def test_commit_state_retries_push_after_rebase(tmp_path: Path) -> None:
    if shutil.which("git") is None:
        pytest.skip("git not available")
    repo = tmp_path / "bot"
    repo.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.name", "Test"], cwd=repo, check=True)
    subprocess.run(
        ["git", "remote", "add", "origin", "https://github.com/li159362/ascend-sglang-ci-bot.git"],
        cwd=repo,
        check=True,
    )
    subprocess.run(["git", "commit", "--allow-empty", "-q", "-m", "init"], cwd=repo, check=True)
    state_path = tmp_path / "new-state.json"
    state = empty_state()
    state["updated_at"] = NOW
    state["days"] = {DAY: {"last_checked_at": NOW}}
    save_state(state_path, state)

    calls: list[list[str]] = []
    pushes = {"n": 0}

    def runner(cmd, env=None):
        calls.append(list(cmd))
        if "push" in cmd:
            pushes["n"] += 1
            if pushes["n"] == 1:
                return subprocess.CompletedProcess(cmd, 1, "", "rejected (non-fast-forward)")
            return subprocess.CompletedProcess(cmd, 0, "", "")
        if "pull" in cmd:
            return subprocess.CompletedProcess(cmd, 0, "", "")
        return subprocess.run(cmd, capture_output=True, text=True, check=False)

    out = commit_state(state_path, repo, runner=runner, message="test state")
    assert out["committed"] is True and out["pushed"] is True and out["retried"] is True
    assert sum(1 for c in calls if "push" in c) == 2
    assert any("pull" in c and "--rebase" in c for c in calls)
    assert (repo / ".ci-state" / "automation.json").exists()


def test_dispatch_deep_rechecks_needed_at_dispatch_time() -> None:
    # Deep finished after fast prepare: no dispatch even though fast prepare
    # originally saw deep_needed=true.
    deep_all = _done_deep_state(FACTS)
    runner, calls = _gh_runner(runs=[{"databaseId": 2, "status": "completed"}])
    out = dispatch_deep_workflow(
        day=DAY,
        problems="R26166e8d,R78b74b3a",
        facts=FACTS,
        decision={"reason": "changed: new failed jobs/problems or run state"},
        deep_state=deep_all,
        runner=runner,
        env={},
    )
    assert out["dispatched"] is False
    assert out["reason"] == "no deep problem still needed at dispatch time"
    assert calls == []

    # R78 still needs deep; R261 is already done -> only R78 is dispatched.
    deep_partial = _done_deep_state(FACTS, skip={"R78b74b3a", "R1d940b06"})
    runner2, calls2 = _gh_runner(runs=[{"databaseId": 2, "status": "completed"}])
    out2 = dispatch_deep_workflow(
        day=DAY,
        problems="R26166e8d,R78b74b3a",
        facts=FACTS,
        decision={"reason": "changed: new failed jobs/problems or run state"},
        deep_state=deep_partial,
        runner=runner2,
        env={},
    )
    assert out2["dispatched"] is True
    assert out2["problems"] == ["R78b74b3a"]
    assert "problems=R78b74b3a" in calls2[1]

    # force re-dispatches all requested problems even when deep state is done.
    runner3, calls3 = _gh_runner(runs=[])
    out3 = dispatch_deep_workflow(
        day=DAY,
        problems="R26166e8d,R78b74b3a",
        facts=FACTS,
        decision={"reason": "forced"},
        deep_state=deep_all,
        runner=runner3,
        env={},
    )
    assert out3["dispatched"] is True
    assert out3["problems"] == ["R26166e8d", "R78b74b3a"]


def test_initial_tracked_state_files_are_valid() -> None:
    assert load_state(BOT / ".ci-state" / "automation.json")["days"] == {}
    assert load_deep_state(BOT / ".ci-state" / "deep.json")["days"] == {}
