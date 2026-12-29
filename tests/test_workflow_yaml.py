"""Workflow YAML syntax + safety/disabled-schedule tests."""

from __future__ import annotations

import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

BOT = Path(__file__).resolve().parents[1]
WORKFLOW = BOT / ".github/workflows/npu-ci-ai-automation.yml"


def _load() -> tuple[str, dict]:
    raw = WORKFLOW.read_text(encoding="utf-8")
    data = yaml.safe_load(raw)
    assert isinstance(data, dict)
    return raw, data


def test_yaml_is_valid_and_only_manual_trigger_is_active() -> None:
    raw, data = _load()
    triggers = data.get("on", data.get(True))
    assert isinstance(triggers, dict)
    assert "workflow_dispatch" in triggers
    assert "schedule" not in triggers
    assert set(triggers) == {"workflow_dispatch"}

    # Commented schedule is ready to enable; no active cron.
    assert "#   schedule:" in raw
    assert '#     - cron: "17 * * * *"' in raw
    inputs = triggers["workflow_dispatch"]["inputs"]
    assert {"force", "no_publish", "day"} <= set(inputs)


def test_permissions_are_scoped_to_personal_repo_writes_only() -> None:
    _, data = _load()
    perms = data["permissions"]
    assert perms["contents"] == "write"
    assert perms["issues"] == "write"
    assert perms["pull-requests"] == "read"
    # No workflow dispatch / rerun permission on sglang.
    assert "actions" not in perms
    assert "id-token" not in perms


def test_jobs_pipeline_and_deep_matrix() -> None:
    _, data = _load()
    jobs = data["jobs"]
    assert set(jobs) >= {"prepare", "evidence", "deep", "merge", "finalize"}
    assert jobs["evidence"]["needs"] == "prepare"
    assert "changed == 'true'" in jobs["evidence"]["if"]

    deep = jobs["deep"]
    assert "deep_needed == 'true'" in deep["if"]
    assert "fromJSON(needs.prepare.outputs.deep_matrix)" in deep["strategy"]["matrix"]
    deep_steps = deep["steps"]
    deep_run = next(s for s in deep_steps if "automation deep" in str(s.get("run", "")))
    assert "--problem-id" in deep_run["run"]
    assert "--repo-dir sglang-readonly" in deep_run["run"]
    assert "--timeout 0" in deep_run["run"]  # no artificial time cap
    assert "GITHUB_TOKEN" not in (deep_run.get("env") or {})
    assert "VOLC_API_KEY" in (deep_run.get("env") or {})
    assert "VOLC_BASE_URL" in (deep_run.get("env") or {})
    # Secrets are required before the OpenCode call (fail fast, no silent fallback).
    assert any("Require Volcano secrets" in str(s.get("name", "")) for s in deep_steps)
    ev_steps = jobs["evidence"]["steps"]
    assert any("Require Volcano secrets" in str(s.get("name", "")) for s in ev_steps)

    sglang_checkout = next(
        s for s in deep_steps if str(s.get("with", {}).get("repository", "")) == "sgl-project/sglang"
    )
    assert sglang_checkout["with"]["persist-credentials"] is False
    assert sglang_checkout["with"].get("filter") == "blob:none"

    merge = jobs["merge"]
    assert set(merge["needs"]) == {"prepare", "evidence", "deep"}
    merge_run = next(s for s in merge["steps"] if "automation merge" in str(s.get("run", "")))
    assert "--deep-dir out/deep" in merge_run["run"]
    assert "--evidence-notes out/evidence/notes.raw.json" in merge_run["run"]

    finalize = jobs["finalize"]
    assert "automation state-commit" in finalize["steps"][-1]["run"]
    assert "no_publish != true" in finalize["if"]


def test_evidence_and_deep_use_volc_env_not_literal_keys() -> None:
    raw, data = _load()
    assert "火山AI网关/dashscope/deepseek-v4.1-flash" in raw
    for job_name in ("evidence", "deep"):
        text = yaml.safe_dump(data["jobs"][job_name])
        assert "secrets.VOLC_API_KEY" in text
        assert "secrets.VOLC_BASE_URL" in text
    # The repository config/id is passed only by name; no key material exists in YAML.
    for marker in ("sk-", "apiKey:", "api_key:", "VOLC_API_KEY="):
        assert marker not in raw
    # OpenCode jobs do not persist git credentials in checkouts.
    for job_name in ("prepare", "evidence", "merge"):
        assert data["jobs"][job_name]["steps"][0]["with"]["persist-credentials"] is False


def test_workflow_has_no_rerun_dispatch_to_sglang_or_pr_comment_writes() -> None:
    raw, _ = _load()
    # sglang is only read via checkout/facts log reads; no write/push target.
    for forbidden in (
        "gh run rerun",
        "rerun-failed-jobs",
        "/actions/runs/",
        "/dispatches",
        "issues/comments",
        "git push https://github.com/sgl-project",
    ):
        assert forbidden not in raw
    # The only state push is the guarded bot-repo command.
    assert raw.count("git push") == 0
    assert "automation state-commit" in raw
