"""Timeline gate tests, including the real 2026-12-29 deep-analysis case.

The real case (facts: phase1/day-facts-2026-12-29.json, problem R26166e8d):
  * last pass run 51621171189 @ 2026-12-24T16:06:08Z, commit 6512f42f...
  * first fail run 51811787384 @ 2026-12-25T16:05:55Z, commit 29b0d26f...
  * PR #53224 merge commit 15875e035... merged 2026-12-26T01:17:18Z (after first fail)
  * PR #54400 merge commit 28bf1376... merged 2026-12-25T01:24:38Z (in range)

The fake compare/pr data mirrors those GitHub facts without network calls.
"""

from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from npu_ci_bot.deep import merge_deep_candidates
from npu_ci_bot.phase2 import render_issue, validate_notes
from npu_ci_bot.publish import build_ai_report, publish_report
from npu_ci_bot.timeline import TimelineVerifier, verify_suspect_timeline

BOT = Path(__file__).resolve().parents[1]
FACTS = json.loads((BOT / "phase1/day-facts-2026-12-29.json").read_text(encoding="utf-8"))
EVIDENCE_NOTES = json.loads((BOT / "phase3/issue-2026-12-29/notes.day.json").read_text(encoding="utf-8"))
REPO = "sgl-project/sglang"

# Real SHAs from the 2026-12-29 facts/PRs.
LAST_PASS = "6512f42f98969fc425e662618e0898a4554a1ac6"
FIRST_FAIL = "29b0d26f62815a5d2e51cdc7ac3a78ddc9c7db8c"
SHA_53224 = "15875e035f63387ba17d02f4787c601e7b837506"
SHA_54400 = "28bf1376b2c91ac00286b2c2a168d49bb22c3bcc"

# Small commit graph: each entry lists commits reachable from it (newest last).
CHAINS = {
    LAST_PASS: [LAST_PASS],
    FIRST_FAIL: [LAST_PASS, "1111111111111111111111111111111111111111", SHA_54400, FIRST_FAIL],
    SHA_54400: [LAST_PASS, SHA_54400],
    SHA_53224: [LAST_PASS, FIRST_FAIL, SHA_53224],
}

PR_META = {
    (REPO, 53224): {
        "number": 53224,
        "merged_at": "2026-12-26T01:17:18Z",
        "merge_commit_sha": SHA_53224,
        "state": "closed",
    },
    (REPO, 54400): {
        "number": 54400,
        "merged_at": "2026-12-25T01:24:38Z",
        "merge_commit_sha": SHA_54400,
        "state": "closed",
    },
    (REPO, 11111): {
        "number": 11111,
        "merged_at": "2026-12-25T01:00:00Z",
        "merge_commit_sha": "a" * 40,
        "state": "closed",
    },
}


def _problem(pid: str = "R26166e8d") -> dict:
    return next(p for p in FACTS["problems"] if p["id"] == pid)


def _compare(base: str, head: str):
    if base == head:
        return {"status": "identical", "merge_base_commit": {"sha": base}}
    base_chain = CHAINS.get(base)
    head_chain = CHAINS.get(head)
    if not base_chain or not head_chain:
        return None
    if base in head_chain:
        return {"status": "ahead", "merge_base_commit": {"sha": base}}
    if head in base_chain:
        return {"status": "behind", "merge_base_commit": {"sha": head}}
    common = [sha for sha in base_chain if sha in head_chain]
    return {"status": "diverged", "merge_base_commit": {"sha": common[-1] if common else ""}}


def _verifier() -> TimelineVerifier:
    return TimelineVerifier(REPO, compare_fn=_compare, pr_meta=PR_META)


def _suspect(pr: int, sha: str, confidence: str = "LOW") -> dict:
    return {
        "repo": REPO,
        "pr": pr,
        "sha": sha,
        "confidence": confidence,
        "evidence": "Touches the decode-prefix path; merged between last pass and first fail.",
        "last_pass_sha": LAST_PASS,
        "first_fail_sha": FIRST_FAIL,
    }


def test_real_1229_53224_rejected_and_54400_accepted() -> None:
    problem = _problem()
    verifier = _verifier()

    bad = verify_suspect_timeline(_suspect(53224, SHA_53224, "MEDIUM"), problem, verifier)
    assert bad.ok is False
    assert "after first failure" in bad.reason
    assert "not an ancestor" in bad.reason
    assert bad.basis == "merged_after_first_fail"

    good = verify_suspect_timeline(_suspect(54400, SHA_54400, "LOW"), problem, verifier)
    assert good.ok is True
    assert good.basis in {"ancestor", "ancestor_of_first_fail"}
    assert good.merged_at == "2026-12-25T01:24:38Z"


def test_suspect_already_in_last_pass_is_rejected() -> None:
    verifier = TimelineVerifier(REPO, compare_fn=_compare, pr_meta=PR_META)
    result = verify_suspect_timeline(_suspect(54400, LAST_PASS), _problem(), verifier)
    assert result.ok is False
    assert "already" in result.reason.lower() or "last-pass" in result.reason.lower()


def test_merged_between_timestamps_used_when_ancestry_unavailable() -> None:
    sha = "a" * 40
    verifier = TimelineVerifier(REPO, compare_fn=lambda base, head: None, pr_meta=PR_META)
    result = verify_suspect_timeline(_suspect(11111, sha), _problem(), verifier)
    assert result.ok is True
    assert result.basis == "merged_between"
    assert result.merged_at == "2026-12-25T01:00:00Z"


def test_timeline_gate_fails_closed_without_first_fail_sha() -> None:
    problem = copy.deepcopy(_problem())
    problem["first_seen"] = {}
    problem["last_pass"] = {}
    result = verify_suspect_timeline(_suspect(54400, SHA_54400), problem, _verifier())
    assert result.ok is False
    assert "first-seen" in result.reason.lower() or "timeline" in result.reason.lower()


def test_real_1229_merge_keeps_62322_drops_53224_and_keeps_54400_low() -> None:
    """End-to-end merge + gate on the real 12/29 case.

    Evidence-only notes already carry the known fix #62322 on R78b74b3a.
    Deep analysis for R26166e8d proposes both #53224 and #54400.  After merge
    and timeline validation: evidence fix #62322 is preserved, #53224 is
    dropped with its reason recorded, and #54400 remains as LOW (capped by the
    evidence hypothesis confidence).
    """
    candidate = {
        "schema_version": "deep-candidate-v1",
        "problem_id": "R26166e8d",
        "hypothesis": {
            "confidence": "MEDIUM",
            "text": "Deep analysis points at two candidate PRs in the decode path.",
            "disconfirming": "No benchmark rerun with either PR reverted.",
        },
        "suspects": [
            _suspect(53224, SHA_53224, "HIGH"),
            _suspect(54400, SHA_54400, "MEDIUM"),
        ],
        "evidence": ["https://github.com/sgl-project/sglang/pull/54400"],
    }
    merged = merge_deep_candidates(EVIDENCE_NOTES, [candidate], FACTS)
    # Evidence-only finding (known fix #62322) survives the merge untouched.
    assert merged["problems"]["R78b74b3a"]["fix"] == {"repo": REPO, "pr": 62322}

    clean, report = validate_notes(merged, FACTS, timeline=_verifier())

    assert report["errors"] == []
    r261 = clean["problems"]["R26166e8d"]
    assert [s["pr"] for s in r261.get("suspects", [])] == [54400]
    assert r261["suspect"]["pr"] == 54400
    assert r261["suspect"]["confidence"] == "LOW"  # never higher than hypothesis
    assert "53224" not in json.dumps(r261)
    assert clean["problems"]["R78b74b3a"]["fix"] == {"repo": REPO, "pr": 62322}

    timeline = report["timeline"]
    by_pr = {entry["pr"]: entry for entry in timeline}
    assert by_pr[53224]["status"] == "rejected"
    assert "after first failure" in by_pr[53224]["reason"]
    assert by_pr[54400]["status"] == "accepted"
    assert by_pr[54400]["basis"] in {"ancestor", "ancestor_of_first_fail"}
    assert any("53224" in msg and "timeline" in msg for msg in report["dropped"])

    # The rendered issue records the drop reason; the exported PR list contains
    # only the accepted suspect and the preserved evidence-only fix.
    md = render_issue(FACTS, clean, report, model="tests")
    assert "Validation drops" in md
    assert "53224" in md
    assert "#54400" in md
    assert "#62322" in md
    ai = build_ai_report(
        FACTS,
        clean,
        {"number": 2, "url": "https://github.com/li159362/ascend-sglang-ci-bot/issues/2", "state": "open", "updated_at": "t"},
        model="tests",
        validation=report,
    )
    assert [pr["number"] for pr in ai["prs"] if pr["kind"] == "cause"] == [54400]
    assert [pr["number"] for pr in ai["prs"] if pr["kind"] == "fix"] == [62322]
    cause = next(pr for pr in ai["prs"] if pr["kind"] == "cause")
    assert cause["workflows"] == ["nightly-test-npu.yml"]
    assert cause["workflow"] == "nightly-test-npu.yml"


def test_fix_depending_on_rejected_suspect_is_later_candidate_only() -> None:
    notes = copy.deepcopy(EVIDENCE_NOTES)
    notes["problems"]["R26166e8d"]["suspect"] = _suspect(53224, SHA_53224, "LOW")
    notes["problems"]["R26166e8d"]["fix"] = {
        "repo": REPO,
        "pr": 62323,
        "depends_on_suspect": 53224,
    }
    clean, report = validate_notes(notes, FACTS, timeline=_verifier())
    assert report["errors"] == []
    r261 = clean["problems"]["R26166e8d"]
    assert "suspect" not in r261 and "suspects" not in r261
    assert "fix" not in r261 and "fixes" not in r261
    assert [f["pr"] for f in r261["fix_candidates"]] == [62323]
    assert r261["fix_candidates"][0]["candidate_only"] is True
    assert "53224" in r261["fix_candidates"][0]["candidate_reason"]
    assert report["later_candidates"]
    assert any(sc["problem_id"] == "R26166e8d" and sc["pr"] == 62323 for sc in report["later_candidates"])

    md = render_issue(FACTS, clean, report, model="tests")
    assert "Later fix candidate" in md
    assert "#62323" in md
    ai = build_ai_report(
        FACTS,
        clean,
        {"number": 2, "url": "u", "state": "open", "updated_at": "t"},
        validation=report,
    )
    cand = next(pr for pr in ai["prs"] if pr["kind"] == "fix_candidate")
    assert cand["number"] == 62323
    assert cand["depends_on_suspect"] == 53224
    # The known evidence-only fix on another problem is untouched.
    assert any(pr["kind"] == "fix" and pr["number"] == 62322 for pr in ai["prs"])


def test_timeline_gate_runs_before_publish_export(monkeypatch, tmp_path: Path) -> None:
    """Invalid suspects never reach ai-report export (publish/export path)."""
    notes = copy.deepcopy(EVIDENCE_NOTES)
    notes["problems"]["R26166e8d"]["hypothesis"] = {
        "confidence": "LOW",
        "text": "Latency regression somewhere in the compare range.",
        "disconfirming": "No revert test.",
    }
    notes["problems"]["R26166e8d"]["suspects"] = [
        _suspect(53224, SHA_53224, "LOW"),
        _suspect(54400, SHA_54400, "LOW"),
    ]
    notes["problems"]["R26166e8d"]["suspect"] = _suspect(53224, SHA_53224, "LOW")
    # Avoid read-only PR metadata network lookup in this unit test.
    monkeypatch.setattr("npu_ci_bot.publish.fetch_pr_metadata", lambda prs, token=None: {})
    result = publish_report(
        FACTS,
        notes,
        out_dir=tmp_path / "issue",
        export_dir=tmp_path / "export",
        model="tests",
        no_publish=True,
        timeline=_verifier(),
    )
    ai = json.loads((tmp_path / "export" / "ai-report-2026-12-29.json").read_text(encoding="utf-8"))
    causes = [pr for pr in ai["prs"] if pr["kind"] == "cause"]
    assert [(pr["number"], pr["confidence"]) for pr in causes] == [(54400, "LOW")]
    assert "53224" not in json.dumps(causes)
    assert any(pr["kind"] == "fix" and pr["number"] == 62322 for pr in ai["prs"])
    assert ai["issue_comments"] == []
    assert any(e["pr"] == 53224 and e["status"] == "rejected" for e in result["validation"]["timeline"])
    assert any("53224" in msg and "timeline" in msg for msg in result["validation"]["dropped"])
    # The exported issue body records the drop reason too.
    issue_md = (tmp_path / "issue" / "issue.md").read_text(encoding="utf-8")
    assert "Validation drops" in issue_md and "53224" in issue_md
