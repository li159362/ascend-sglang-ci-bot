import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from npu_ci_bot.day import merge_day_facts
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
