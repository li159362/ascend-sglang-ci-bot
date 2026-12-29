"""Automation change-detection / state tests (no GitHub network calls)."""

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
    STATE_SCHEMA_VERSION,
    AutomationError,
    commit_state,
    assert_state_commit_remote,
    beijing_day,
    empty_state,
    facts_only_notes,
    load_state,
    prepare_from_facts,
    problem_signatures,
    run_signature,
    save_state,
    select_deep_candidates,
    update_state_evidence,
    update_state_merged,
)

BOT = Path(__file__).resolve().parents[1]
FACTS = json.loads((BOT / "phase1/day-facts-2026-12-29.json").read_text(encoding="utf-8"))
DAY = "2026-12-29"
NOW = "2026-12-29T09:00:00Z"
LATER = "2026-12-29T10:00:00Z"


def _candidates(facts: dict) -> list[dict]:
    return [
        {"schema_version": "deep-candidate-v1", "problem_id": p["id"], "suspects": [], "fixes": []}
        for p in facts["problems"]
    ]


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


def test_beijing_day_boundary() -> None:
    assert beijing_day("2026-12-28T16:06:03Z") == "2026-12-29"
    assert beijing_day("2026-12-28T15:59:59Z") == "2026-12-28"


def test_first_run_changed_and_deep_matrix_covers_all_problems() -> None:
    decision, prepared = prepare_from_facts(empty_state(), FACTS, DAY, now=NOW)
    assert decision["changed"] is True
    assert decision["reportable"] is True
    assert decision["previous_published_signature"] is None
    assert decision["signature"] == run_signature(FACTS)
    assert set(decision["deep_needed"]) == {p["id"] for p in FACTS["problems"]}
    assert decision["deep_needed_count"] == 5
    assert {x["problem_id"] for x in decision["deep_matrix"]["include"]} == {p["id"] for p in FACTS["problems"]}
    assert decision["merge_needed"] is True

    entry = prepared["days"][DAY]
    assert entry["last_checked_signature"] == decision["signature"]
    assert entry["last_checked_at"] == NOW
    assert entry.get("last_published_signature") is None
    assert prepared["schema_version"] == STATE_SCHEMA_VERSION


def test_unchanged_day_marks_checked_only_not_changed() -> None:
    decision, prepared = prepare_from_facts(empty_state(), FACTS, DAY, now=NOW)
    # Until a report has been published, the same facts are intentionally still
    # "changed" so a failed evidence/merge job is retried on the next hourly run.
    retry, _ = prepare_from_facts(prepared, FACTS, DAY, now=LATER)
    assert retry["changed"] is True
    assert retry["previous_published_signature"] is None

    # Simulate a successful publish, then the same facts become unchanged.
    state_merged = update_state_merged(
        update_state_evidence(prepared, FACTS, decision, {"stage": "evidence"}, NOW),
        FACTS,
        decision,
        _candidates(FACTS),
        {"stage": "merged"},
        now=NOW,
    )
    again, prepared2 = prepare_from_facts(state_merged, FACTS, DAY, now=LATER)
    assert again["changed"] is False
    assert again["deep_needed"] == []
    assert again["merge_needed"] is False
    assert again["reason"] == "unchanged"
    assert prepared2["days"][DAY]["last_checked_at"] == LATER
    assert prepared2["days"][DAY]["last_published_signature"] == decision["signature"]


def test_evidence_then_merged_state_marks_published() -> None:
    decision, prepared = prepare_from_facts(empty_state(), FACTS, DAY, now=NOW)
    state_ev = update_state_evidence(prepared, FACTS, decision, {"stage": "evidence"}, NOW)
    entry_ev = state_ev["days"][DAY]
    assert entry_ev["last_evidence_signature"] == decision["signature"]
    assert entry_ev["merge_pending"] is True
    assert entry_ev.get("last_published_signature") is None

    cands = _candidates(FACTS)
    state_merged = update_state_merged(state_ev, FACTS, decision, cands, {"stage": "merged"}, LATER)
    entry = state_merged["days"][DAY]
    assert entry["last_published_signature"] == decision["signature"]
    assert entry["merge_pending"] is False
    assert entry["last_merged_at"] == LATER
    assert set(entry["deep"]) == {p["id"] for p in FACTS["problems"]}
    for pid, item in entry["deep"].items():
        assert item["signature"] == problem_signatures(FACTS)[pid]
        assert item["candidate"]["problem_id"] == pid

    again, _ = prepare_from_facts(state_merged, FACTS, DAY, now=LATER)
    assert again["changed"] is False
    assert again["deep_needed"] == []
    assert again["merge_needed"] is False


def test_evidence_without_merge_marks_published_directly() -> None:
    # All-green completed day: no problems, so no deep/merge stage.
    facts = _minimal_facts(status="completed", conclusion="success")
    decision, prepared = prepare_from_facts(empty_state(), facts, DAY, now=NOW)
    assert decision["changed"] is True
    assert decision["merge_needed"] is False
    assert decision["deep_needed"] == []
    state_ev = update_state_evidence(prepared, facts, decision, {"stage": "evidence"}, NOW)
    entry = state_ev["days"][DAY]
    assert entry["last_published_signature"] == decision["signature"]
    assert entry["merge_pending"] is False
    assert entry["last_published_at"] == NOW
    again, _ = prepare_from_facts(state_ev, facts, DAY, now=LATER)
    assert again["changed"] is False


def test_new_failed_problem_changes_signature_and_only_reruns_that_deep() -> None:
    decision, prepared = prepare_from_facts(empty_state(), FACTS, DAY, now=NOW)
    state_merged = update_state_merged(
        update_state_evidence(prepared, FACTS, decision, {"stage": "evidence"}, NOW),
        FACTS,
        decision,
        _candidates(FACTS),
        {"stage": "merged"},
        NOW,
    )
    changed = copy.deepcopy(FACTS)
    new_p = copy.deepcopy(next(p for p in FACTS["problems"] if p["id"] == "R78b74b3a"))
    new_p["id"] = "Rfeedface"
    new_p["key"] = "Rfeedface"
    new_p["title"] = "new failure in nightly-pr"
    new_p["workflows"] = ["nightly-pr-test-npu.yml"]
    new_p["jobs"] = [dict(j, workflow="nightly-pr-test-npu.yml") for j in new_p["jobs"]]
    changed["problems"].append(new_p)

    assert run_signature(changed) != run_signature(FACTS)
    dec, _ = prepare_from_facts(state_merged, changed, DAY, now=LATER)
    assert dec["changed"] is True
    assert dec["deep_needed"] == ["Rfeedface"]
    assert dec["merge_needed"] is True
    # unchanged problems keep their persisted deep candidates
    assert "R26166e8d" in dec["existing_deep"]


def test_in_progress_final_update_reuses_deep_and_reports() -> None:
    decision, prepared = prepare_from_facts(empty_state(), FACTS, DAY, now=NOW)
    state_merged = update_state_merged(
        update_state_evidence(prepared, FACTS, decision, {"stage": "evidence"}, NOW),
        FACTS,
        decision,
        _candidates(FACTS),
        {"stage": "merged"},
        NOW,
    )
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

    dec, _ = prepare_from_facts(state_merged, partial, DAY, now=LATER)
    assert dec["changed"] is True
    assert dec["reportable"] is True
    assert dec["deep_needed"] == []  # problem facts unchanged; deep not rerun
    assert dec["merge_needed"] is True  # persisted deep candidates are re-merged
    assert len(dec["in_progress_runs"]) == len(FACTS["runs"])

    # Newly failed job in an in-progress run changes that problem and triggers deep.
    partial2 = copy.deepcopy(partial)
    first = partial2["problems"][0]
    first["jobs"][0]["id"] = first["jobs"][0]["id"] + 1
    dec2, _ = prepare_from_facts(state_merged, partial2, DAY, now=LATER)
    assert dec2["changed"] is True
    assert first["id"] in dec2["deep_needed"]


def test_in_progress_without_failures_waits_then_final_green_reports() -> None:
    in_progress = _minimal_facts(status="in_progress", conclusion=None)
    dec, prepared = prepare_from_facts(empty_state(), in_progress, DAY, now=NOW)
    assert dec["reportable"] is False
    assert dec["changed"] is False
    assert dec["deep_needed"] == []
    assert dec["merge_needed"] is False
    assert "in-progress" in dec["reason"]
    assert prepared["days"][DAY]["last_checked_signature"] == dec["signature"]

    # Same state of the world next hour: still no AI call.
    dec_same, _ = prepare_from_facts(prepared, in_progress, DAY, now=LATER)
    assert dec_same["changed"] is False
    assert "in-progress" in dec_same["reason"]

    # Run completes successfully -> final green report (facts-only, no deep).
    done = _minimal_facts(status="completed", conclusion="success")
    dec_done, _ = prepare_from_facts(prepared, done, DAY, now=LATER)
    assert dec_done["changed"] is True
    assert dec_done["reportable"] is True
    assert dec_done["deep_needed"] == []
    assert dec_done["merge_needed"] is False
    assert len(dec_done["completed_runs"]) == len(done["runs"])


def test_force_reruns_even_when_unchanged() -> None:
    decision, prepared = prepare_from_facts(empty_state(), FACTS, DAY, now=NOW)
    state_merged = update_state_merged(
        update_state_evidence(prepared, FACTS, decision, {"stage": "evidence"}, NOW),
        FACTS,
        decision,
        _candidates(FACTS),
        {"stage": "merged"},
        NOW,
    )
    forced, _ = prepare_from_facts(state_merged, FACTS, DAY, now=LATER, force=True)
    assert forced["changed"] is True
    assert forced["reason"] == "forced"
    assert set(forced["deep_needed"]) == {p["id"] for p in FACTS["problems"]}
    assert forced["merge_needed"] is True


def test_select_deep_candidates_prefers_new_then_valid_state() -> None:
    decision, prepared = prepare_from_facts(empty_state(), FACTS, DAY, now=NOW)
    state_merged = update_state_merged(
        update_state_evidence(prepared, FACTS, decision, {"stage": "evidence"}, NOW),
        FACTS,
        decision,
        _candidates(FACTS),
        {"stage": "merged"},
        NOW,
    )
    new = [{"schema_version": "deep-candidate-v1", "problem_id": "R26166e8d", "suspects": [{"pr": 1}]}]
    selected, report = select_deep_candidates(FACTS, state_merged, new)
    by_pid = {c["problem_id"]: c for c in selected}
    assert set(by_pid) == {p["id"] for p in FACTS["problems"]}
    assert by_pid["R26166e8d"]["suspects"] == [{"pr": 1}]
    assert by_pid["R78b74b3a"]["suspects"] == []
    assert report["new"] == ["R26166e8d"]
    assert report["state"] == ["R1d940b06", "R78b74b3a", "Rcd40d610", "Rde9dfa11"]

    # A changed problem signature invalidates the persisted candidate.
    changed = copy.deepcopy(FACTS)
    for p in changed["problems"]:
        if p["id"] == "R78b74b3a":
            p["jobs"][0]["id"] += 1
    selected2, report2 = select_deep_candidates(changed, state_merged, [])
    assert "R78b74b3a" not in {c["problem_id"] for c in selected2}
    assert "R78b74b3a" in report2["stale"]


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


def test_state_roundtrip_and_corrupt_state_fail_closed(tmp_path: Path) -> None:
    state = empty_state()
    p = tmp_path / "automation.json"
    save_state(p, state)
    loaded = load_state(p)
    assert loaded["schema_version"] == STATE_SCHEMA_VERSION
    assert loaded["days"] == {}
    assert load_state(tmp_path / "missing.json")["days"] == {}

    bad = tmp_path / "bad.json"
    bad.write_text("{not json", encoding="utf-8")
    with pytest.raises(AutomationError):
        load_state(bad)
    wrong = tmp_path / "wrong.json"
    wrong.write_text(json.dumps({"schema_version": "other", "days": {}}), encoding="utf-8")
    with pytest.raises(AutomationError):
        load_state(wrong)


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


def test_facts_only_notes_sanitize_untrusted_failure_text() -> None:
    from npu_ci_bot.phase2 import validate_notes

    notes = facts_only_notes(FACTS, reason="P0 urgent @alice <!-- hidden -->")
    clean, report = validate_notes(notes, FACTS)
    assert report["errors"] == []
    assert clean["meta"]["mode"] == "facts-only"
    assert "P0" not in json.dumps(clean)
    assert "@alice" not in json.dumps(clean)


def test_commit_state_guards_remote_and_supports_dry_run(tmp_path: Path) -> None:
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
    state_path = tmp_path / "state.json"
    save_state(state_path, empty_state())

    out = commit_state(state_path, repo, dry_run=True)
    assert out["dry_run"] is True
    assert out["would_commit"] is True
    assert not (repo / ".ci-state" / "automation.json").exists()  # dry-run has no file side effect

    subprocess.run(
        ["git", "remote", "set-url", "origin", "https://github.com/sgl-project/sglang.git"],
        cwd=repo,
        check=True,
    )
    with pytest.raises(AutomationError):
        commit_state(state_path, repo, dry_run=True)
    assert not (repo / ".ci-state" / "automation.json").exists()
