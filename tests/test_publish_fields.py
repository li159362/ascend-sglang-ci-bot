"""Publish/export tests for PR workflow fields and read-only issue comments."""

from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from npu_ci_bot import publish as publish_mod
from npu_ci_bot.phase2 import validate_notes
from npu_ci_bot.publish import (
    IssueClient,
    build_ai_report,
    enrich_ai_report,
    fetch_issue_comments,
    publish_report,
)

BOT = Path(__file__).resolve().parents[1]
FACTS = json.loads((BOT / "phase1/day-facts-2026-12-29.json").read_text(encoding="utf-8"))
NOTES = json.loads((BOT / "phase3/issue-2026-12-29/notes.day.json").read_text(encoding="utf-8"))
REPO = "sgl-project/sglang"
SHA_54400 = "28bf1376b2c91ac00286b2c2a168d49bb22c3bcc"
ISSUE_URL = "https://github.com/li159362/ascend-sglang-ci-bot/issues/7"


def _clean(facts: dict | None = None, notes: dict | None = None):
    f = FACTS if facts is None else facts
    n = NOTES if notes is None else notes
    clean, report = validate_notes(n, f)
    assert report["errors"] == []
    return clean, report


def test_prs_carry_workflow_and_workflows_fields() -> None:
    notes = copy.deepcopy(NOTES)
    suspect = {
        "repo": REPO,
        "pr": 54400,
        "sha": SHA_54400,
        "confidence": "LOW",
        "evidence": "Touches the decode path.",
    }
    notes["problems"]["R26166e8d"]["suspect"] = suspect
    notes["problems"]["R26166e8d"]["suspects"] = [suspect]
    facts = copy.deepcopy(FACTS)
    # Simulate a problem that appeared in both configured workflows.
    for p in facts["problems"]:
        if p["id"] == "R26166e8d":
            p["workflows"] = ["nightly-test-npu.yml", "nightly-pr-test-npu.yml"]
    clean, report = _clean(facts, notes)
    ai = build_ai_report(facts, clean, {"number": 7, "url": ISSUE_URL, "state": "open", "updated_at": "t"}, validation=report)

    by_problem = {}
    for pr in ai["prs"]:
        by_problem.setdefault(pr["problem_id"], []).append(pr)
        assert "workflow" in pr and "workflows" in pr
        assert isinstance(pr["workflows"], list)

    # Known fix #62322 (nightly-test-npu.yml only) is preserved with its workflow.
    fix = next(pr for pr in by_problem["R78b74b3a"] if pr["kind"] == "fix")
    assert fix["number"] == 62322
    assert fix["workflow"] == "nightly-test-npu.yml"
    assert fix["workflows"] == ["nightly-test-npu.yml"]

    # Multi-workflow source: workflow = primary, workflows = all.
    cause = next(pr for pr in by_problem["R26166e8d"] if pr["kind"] == "cause")
    assert cause["workflow"] == "nightly-test-npu.yml"
    assert cause["workflows"] == ["nightly-test-npu.yml", "nightly-pr-test-npu.yml"]

    # PR metadata enrichment must not drop the workflow fields.
    meta = {(REPO, 54400): {"title": "Deepseek V4.1 CP", "author": "alice", "state": "merged", "url": "https://github.com/sgl-project/sglang/pull/54400"}}
    enriched = enrich_ai_report(ai, meta)
    cause2 = next(pr for pr in enriched["prs"] if pr["number"] == 54400)
    assert cause2["title"] == "Deepseek V4.1 CP"
    assert cause2["workflow"] == "nightly-test-npu.yml"
    assert cause2["workflows"] == ["nightly-test-npu.yml", "nightly-pr-test-npu.yml"]


def test_later_fix_candidate_is_exported_as_fix_candidate() -> None:
    # Build clean notes first (no suspect), then inject a later candidate cleanly.
    clean, report = _clean()
    clean["problems"]["R26166e8d"]["fix_candidates"] = [
        {
            "repo": REPO,
            "pr": 62323,
            "depends_on_suspect": 54400,
            "candidate_only": True,
            "candidate_reason": "depends on rejected suspect #54400: timeline failed",
        }
    ]
    ai = build_ai_report(FACTS, clean, {"number": 7, "url": ISSUE_URL, "state": "open", "updated_at": "t"}, validation=report)
    cand = next(pr for pr in ai["prs"] if pr["kind"] == "fix_candidate")
    assert cand["number"] == 62323
    assert cand["problem_id"] == "R26166e8d"
    assert cand["workflows"] == ["nightly-test-npu.yml"]
    assert "rejected suspect" in (cand.get("candidate_reason") or "")


class _Resp:
    def __init__(self, status: int, payload):
        self.status_code = status
        self._payload = payload
        self.text = json.dumps(payload) if payload is not None else ""

    def json(self):
        return self._payload


class _Session:
    def __init__(self, pages: dict[int, list[dict]]):
        self.pages = pages
        self.calls: list[tuple[str, str, dict]] = []
        self.headers: dict[str, str] = {}

    def get(self, url: str, params=None, timeout=None, **kw):
        self.calls.append(("GET", url, dict(params or {})))
        page = int((params or {}).get("page", 1))
        return _Resp(200, self.pages.get(page, []))


def _comment(login: str, user_type: str, cid: int, body: str) -> dict:
    return {
        "id": cid,
        "html_url": f"https://github.com/li159362/ascend-sglang-ci-bot/issues/7#issuecomment-{cid}",
        "body": body,
        "created_at": "2026-12-29T07:00:00Z",
        "updated_at": "2026-12-29T07:00:00Z",
        "user": {"login": login, "type": user_type},
    }


def test_fetch_issue_comments_is_read_only_paginated_and_excludes_bots() -> None:
    pages = {
        1: [
            _comment("alice", "User", 1, "first human comment"),
            _comment("github-actions[bot]", "Bot", 2, "bot-generated text"),
        ],
        2: [_comment("bob", "User", 3, "second human comment")],
    }
    session = _Session(pages)
    comments, meta = fetch_issue_comments(
        "li159362/ascend-sglang-ci-bot", 7, session=session, per_page=2, max_pages=5
    )

    assert [c["author"] for c in comments] == ["alice", "bob"]
    assert comments[0] == {
        "author": "alice",
        "url": "https://github.com/li159362/ascend-sglang-ci-bot/issues/7#issuecomment-1",
        "body": "first human comment",
        "created_at": "2026-12-29T07:00:00Z",
        "updated_at": "2026-12-29T07:00:00Z",
        "is_bot": False,
    }
    assert meta["total"] == 3
    assert meta["included"] == 2
    assert meta["excluded_bot"] == 1
    assert meta["excluded_bot_logins"] == ["github-actions[bot]"]
    assert meta["issue_number"] == 7

    # Only GETs; no comment writes/post/edit calls.
    assert all(method == "GET" for method, _, _ in session.calls)
    assert len(session.calls) == 2
    assert not hasattr(IssueClient, "post_comment")
    assert not hasattr(IssueClient, "create_comment")
    assert not hasattr(IssueClient, "update_comment")
    assert not hasattr(IssueClient, "delete_comment")


def test_fetch_issue_comments_can_mark_bots_when_asked() -> None:
    session = _Session({1: [_comment("github-actions[bot]", "Bot", 2, "bot text")]})
    comments, meta = fetch_issue_comments(
        "li159362/ascend-sglang-ci-bot", 7, session=session, include_bots=True, per_page=100
    )
    assert len(comments) == 1
    assert comments[0]["is_bot"] is True
    assert meta["excluded_bot"] == 0


class FakeIssueClient:
    instances: list["FakeIssueClient"] = []

    def __init__(self, repo: str, token: str | None = None):
        self.repo = repo
        self.token = token
        self.calls: list[str] = []
        self.comments = [
            {
                "author": "alice",
                "url": ISSUE_URL + "#issuecomment-1",
                "body": "Please share the bisect result.",
                "created_at": "2026-12-29T08:00:00Z",
                "is_bot": False,
            }
        ]
        self.meta = {"total": 2, "included": 1, "excluded_bot": 1, "issue_number": 7}
        self.fail_comments = False
        FakeIssueClient.instances.append(self)

    def ensure_label(self, *args, **kwargs):
        self.calls.append("ensure_label")

    def upsert_issue(self, title, body, label):
        self.ensure_label()
        self.calls.append("upsert_issue")
        return {"number": 7, "url": ISSUE_URL, "state": "open", "updated_at": "2026-12-29T08:05:00Z"}

    def list_comments(self, issue_number, **kwargs):
        self.calls.append(f"list_comments:{issue_number}")
        if self.fail_comments:
            raise RuntimeError("comments API unavailable")
        return self.comments, self.meta


def test_publish_report_fetches_comments_after_upsert_and_includes_them(monkeypatch, tmp_path: Path) -> None:
    FakeIssueClient.instances.clear()
    monkeypatch.setattr(publish_mod, "IssueClient", FakeIssueClient)
    monkeypatch.setattr(publish_mod, "fetch_pr_metadata", lambda prs, token=None: {})
    out_dir = tmp_path / "issue"
    export_dir = tmp_path / "export"
    result = publish_report(
        FACTS,
        NOTES,
        repo="li159362/ascend-sglang-ci-bot",
        label="ci-monitor",
        model="test-model",
        out_dir=out_dir,
        export_dir=export_dir,
        token="fake-token",
    )
    client = FakeIssueClient.instances[0]
    assert client.repo == "li159362/ascend-sglang-ci-bot"
    assert client.calls == ["ensure_label", "upsert_issue", "list_comments:7"]

    report_path = export_dir / "ai-report-2026-12-29.json"
    ai = json.loads(report_path.read_text(encoding="utf-8"))
    assert ai["issue"]["number"] == 7
    assert ai["issue_comments"] == client.comments
    assert ai["issue_comments_meta"]["excluded_bot"] == 1
    # Evidence-only fix #62322 is still exported, now with workflow fields.
    fix = next(pr for pr in ai["prs"] if pr["kind"] == "fix")
    assert fix["number"] == 62322
    assert fix["workflow"] == "nightly-test-npu.yml"
    assert fix["workflows"] == ["nightly-test-npu.yml"]
    assert (out_dir / "notes.json").exists()
    assert (out_dir / "validation.json").exists()
    assert result["issue_comments"] == client.comments


def test_publish_report_comment_failure_is_honest_not_fabricated(monkeypatch, tmp_path: Path) -> None:
    FakeIssueClient.instances.clear()

    class FailingClient(FakeIssueClient):
        def __init__(self, *a, **kw):
            super().__init__(*a, **kw)
            self.fail_comments = True

    monkeypatch.setattr(publish_mod, "IssueClient", FailingClient)
    monkeypatch.setattr(publish_mod, "fetch_pr_metadata", lambda prs, token=None: {})
    result = publish_report(
        FACTS,
        NOTES,
        out_dir=tmp_path / "issue",
        export_dir=tmp_path / "export",
        token="fake-token",
    )
    ai = json.loads((tmp_path / "export/ai-report-2026-12-29.json").read_text(encoding="utf-8"))
    assert ai["issue_comments"] == []
    assert "error" in ai["issue_comments_meta"]
    assert result["issue_comments"] == []


def test_publish_report_no_publish_does_not_fetch_or_write_comments(monkeypatch, tmp_path: Path) -> None:
    FakeIssueClient.instances.clear()
    monkeypatch.setattr(publish_mod, "IssueClient", FakeIssueClient)
    monkeypatch.setattr(publish_mod, "fetch_pr_metadata", lambda prs, token=None: {})
    result = publish_report(
        FACTS,
        NOTES,
        out_dir=tmp_path / "issue",
        export_dir=tmp_path / "export",
        no_publish=True,
    )
    assert FakeIssueClient.instances == []
    ai = json.loads((tmp_path / "export/ai-report-2026-12-29.json").read_text(encoding="utf-8"))
    assert ai["issue_comments"] == []
    assert result["no_publish"] is True


def test_same_pr_is_exported_for_each_problem_it_is_linked_to() -> None:
    notes = copy.deepcopy(NOTES)
    suspect = {
        "repo": REPO,
        "pr": 54400,
        "sha": SHA_54400,
        "confidence": "LOW",
        "evidence": "Shared suspect.",
    }
    for pid in ("R26166e8d", "R78b74b3a"):
        notes["problems"][pid]["suspect"] = suspect
        notes["problems"][pid]["suspects"] = [suspect]
    clean, report = _clean(notes=notes)
    ai = build_ai_report(FACTS, clean, {"number": 7, "url": ISSUE_URL, "state": "open", "updated_at": "t"}, validation=report)
    causes = [pr for pr in ai["prs"] if pr["kind"] == "cause" and pr["number"] == 54400]
    assert {pr["problem_id"] for pr in causes} == {"R26166e8d", "R78b74b3a"}
    assert all(pr["workflows"] == ["nightly-test-npu.yml"] for pr in causes)
