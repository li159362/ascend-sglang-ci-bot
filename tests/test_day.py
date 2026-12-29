import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import copy

from npu_ci_bot.config import WorkflowConfig
from npu_ci_bot.day import merge_day_facts, runs_in_day
from npu_ci_bot.phase2 import render_issue, validate_notes

BOT = Path(__file__).resolve().parents[1]


def test_day_facts_merge_multi_workflow() -> None:
    day = json.loads((BOT / "phase1/day-facts-2026-12-28.json").read_text(encoding="utf-8"))
    assert day["schema_version"] == "day-facts-v1"
    assert len(day["workflows"]) == 2
    assert {w["api_name"] for w in day["workflows"]} == {"nightly-test-npu.yml", "nightly-pr-test-npu.yml"}
    assert day["summary"]["runs"] == 3
    assert len(day["problems"]) == 5
    ids = {p["id"] for p in day["problems"]}
    assert "R645ef31d" in ids  # nightly-pr failure included
    assert all(p.get("workflows") for p in day["problems"])
    assert {j.get("workflow") for p in day["problems"] for j in p["jobs"]} == {"nightly-test-npu.yml", "nightly-pr-test-npu.yml"}


def test_issue_renders_both_workflows() -> None:
    day = json.loads((BOT / "phase1/day-facts-2026-12-28.json").read_text(encoding="utf-8"))
    notes = json.loads((BOT / "phase3/issue-2026-12-28/notes.day.json").read_text(encoding="utf-8"))
    clean, report = validate_notes(notes, day)
    assert report["errors"] == []
    md = render_issue(day, clean, report, model="test")
    assert "facts from 2 workflows (3 runs)" in md
    assert "`nightly-test-npu.yml`" in md and "`nightly-pr-test-npu.yml`" in md
    assert "R645ef31d" in md


def test_runs_in_day_include_in_progress_flag() -> None:
    class FakeGH:
        def workflow_runs(self, *args, **kwargs):
            return [
                {"id": 1, "status": "completed", "conclusion": "failure", "created_at": "2026-12-28T16:06:03Z"},
                {"id": 2, "status": "in_progress", "conclusion": None, "created_at": "2026-12-29T02:00:00Z"},
                {"id": 3, "status": "completed", "conclusion": "success", "created_at": "2026-12-27T16:00:00Z"},
            ]

    wf = WorkflowConfig(path=".github/workflows/nightly-test-npu.yml", event="schedule", branch="main")
    done = runs_in_day(FakeGH(), wf, "2026-12-29")
    assert [r["id"] for r in done] == [1]
    both = runs_in_day(FakeGH(), wf, "2026-12-29", include_in_progress=True)
    assert [r["id"] for r in both] == [1, 2]


def test_partial_day_facts_render_in_progress_warning() -> None:
    facts = json.loads((BOT / "phase1/day-facts-2026-12-29.json").read_text(encoding="utf-8"))
    notes = json.loads((BOT / "phase3/issue-2026-12-29/notes.day.json").read_text(encoding="utf-8"))
    partial = copy.deepcopy(facts)
    run = partial["runs"][0]
    partial["partial"] = True
    partial["in_progress_runs"] = [dict(run, status="in_progress", conclusion=None)]
    clean, report = validate_notes(notes, partial)
    assert report["errors"] == []
    md = render_issue(partial, clean, report, model="test")
    assert "**Partial**" in md
    assert "completed + in-progress scheduled/main runs (partial)" in md
    assert str(run["id"]) in md
