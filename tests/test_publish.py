import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from npu_ci_bot.phase2 import validate_notes
from npu_ci_bot.publish import PublishError, _assert_personal_repo, build_ai_report, enrich_ai_report, write_report_index

FACTS = json.loads(Path(__file__).resolve().parents[1].joinpath("phase1/facts-52134850847.json").read_text(encoding="utf-8"))
NOTES = json.loads(Path(__file__).resolve().parents[1].joinpath("phase2/dry-run-2026-12-27/notes.json").read_text(encoding="utf-8"))


def test_repo_guard() -> None:
    _assert_personal_repo("li159362/ascend-sglang-ci-bot")
    for bad in ("sgl-project/sglang", "sgl-project/sglang-ci", "someone/else"):
        try:
            _assert_personal_repo(bad)
        except PublishError:
            pass
        else:
            raise AssertionError(f"should reject {bad}")


def test_build_ai_report() -> None:
    clean, report = validate_notes(NOTES, FACTS)
    issue = {"number": 1, "url": "https://github.com/li159362/ascend-sglang-ci-bot/issues/1", "state": "open", "updated_at": "2026-12-28T00:00:00Z"}
    ai = build_ai_report(FACTS, clean, issue, model="test-model", validation=report)
    assert ai["schema_version"] == "ai-report-v1"
    assert ai["date"] == "2026-12-27"
    assert ai["issue"]["number"] == 1
    assert len(ai["problems"]) == len(FACTS["problems"])
    assert ai["prs"] == []
    assert ai["board"]["authors"] == []
    assert ai["validation"]["errors"] == []
    assert ai["problems"][0]["hypothesis"]
    assert ai["problems"][0]["jobs"][0]["url"].startswith("https://github.com/")


def test_write_report_index(tmp_path: Path) -> None:
    ai = {"date": "2026-12-27", "issue": {"number": 1, "url": "u", "state": "open", "updated_at": "t"}, "generated_at": "g"}
    (tmp_path / "ai-report-2026-12-27.json").write_text(json.dumps(ai), encoding="utf-8")
    idx = write_report_index(tmp_path)
    assert idx["available"] is True
    assert idx["latest"] == "2026-12-27"
    assert idx["dates"] == ["2026-12-27"]
    assert (tmp_path / "index.json").exists()

def test_enrich_ai_report_pr_metadata() -> None:
    ai = {"date": "2026-12-27", "prs": [{"problem_id": "R1", "kind": "cause", "repo": "sgl-project/sglang", "number": 59149, "url": "u", "author": None, "title": None}], "board": {"window": "report 2026-12-27", "authors": []}}
    meta = {("sgl-project/sglang", 59149): {"title": "PR title", "author": "alice", "state": "merged", "url": "https://github.com/sgl-project/sglang/pull/59149"}}
    out = enrich_ai_report(ai, meta)
    assert out["prs"][0]["author"] == "alice"
    assert out["prs"][0]["title"] == "PR title"
    assert out["prs"][0]["state"] == "merged"
    assert out["board"]["authors"][0]["author"] == "alice"
    assert out["board"]["authors"][0]["causes"][0]["number"] == 59149

