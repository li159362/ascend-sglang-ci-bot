"""Fast/deep workflow YAML syntax, split, dispatch, and safety tests."""

from __future__ import annotations

import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

BOT = Path(__file__).resolve().parents[1]
FAST = BOT / ".github/workflows/npu-ci-ai-automation.yml"
DEEP = BOT / ".github/workflows/npu-ci-ai-deep.yml"


def _load(path: Path) -> tuple[str, dict]:
    raw = path.read_text(encoding="utf-8")
    data = yaml.safe_load(raw)
    assert isinstance(data, dict)
    return raw, data


def _triggers(data: dict) -> dict:
    triggers = data.get("on", data.get(True))
    assert isinstance(triggers, dict)
    return triggers


def test_fast_workflow_is_hourly_schedule_plus_manual() -> None:
    raw, data = _load(FAST)
    triggers = _triggers(data)
    assert set(triggers) == {"workflow_dispatch", "schedule"}
    sched = triggers.get("schedule") or []
    assert any(str(item.get("cron")) == "0 * * * *" for item in sched if isinstance(item, dict))
    assert {"force", "no_publish", "day"} <= set(triggers["workflow_dispatch"]["inputs"])
    assert "hourly fast" in data["name"].lower()
    assert data["concurrency"]["group"] == "npu-ci-ai-fast"
    assert data["concurrency"]["cancel-in-progress"] is False


def test_fast_jobs_never_wait_for_deep_or_merge() -> None:
    _, data = _load(FAST)
    jobs = data["jobs"]
    assert set(jobs) == {"prepare", "evidence", "finalize-fast", "dispatch-deep"}
    assert jobs["evidence"]["needs"] == "prepare"
    assert "changed == 'true'" in jobs["evidence"]["if"]
    assert set(jobs["finalize-fast"]["needs"]) == {"prepare", "evidence"}
    assert set(jobs["dispatch-deep"]["needs"]) == {"prepare", "evidence", "finalize-fast"}
    # No job needs or defines a deep/merge/finalize job in the fast workflow.
    for name, job in jobs.items():
        needs = job.get("needs") or []
        if isinstance(needs, str):
            needs = [needs]
        assert not ({"deep", "merge", "finalize"} & set(needs)), name
    assert "deep" not in jobs and "merge" not in jobs
    # Fast evidence/publish job is the only fast publish step and takes the short lock.
    ev = jobs["evidence"]
    assert ev["concurrency"] == {"group": "npu-ci-ai-publish", "cancel-in-progress": False}
    assert "deep-merge" not in str(ev)
    assert "automation evidence" in str(ev)


def test_fast_state_and_publish_permissions_and_no_publish() -> None:
    raw, data = _load(FAST)
    perms = data["permissions"]
    assert perms["contents"] == "write"
    assert perms["issues"] == "write"
    assert perms["pull-requests"] == "read"
    assert perms["actions"] == "write"  # dispatch personal deep workflow only
    assert "id-token" not in perms
    finalize = data["jobs"]["finalize-fast"]
    assert finalize["steps"][0]["with"]["persist-credentials"] is True
    assert finalize["steps"][0]["with"]["fetch-depth"] == 0  # rebase retry needs history
    state_step = next(s for s in finalize["steps"] if ".ci-state/automation.json" in str(s.get("name", "")))
    assert "state-commit --kind fast" in str(state_step["run"])
    export_step = next(s for s in finalize["steps"] if "Commit AI report exports" in str(s.get("name", "")))
    assert "exports-commit" in str(export_step["run"])
    assert "inputs.no_publish != true" in finalize["if"]
    ev_run = next(s for s in data["jobs"]["evidence"]["steps"] if "automation evidence" in str(s.get("run", "")))
    assert "--deep-state" in ev_run["run"]
    assert "--no-publish" in ev_run["run"]
    assert "INPUT_NO_PUBLISH" in (ev_run.get("env") or {})


def test_fast_dispatch_deep_only_when_changed_needed_idle() -> None:
    raw, data = _load(FAST)
    dispatch = data["jobs"]["dispatch-deep"]
    cond = dispatch["if"]
    assert "needs.prepare.outputs.changed == 'true'" in cond
    assert "needs.prepare.outputs.deep_needed == 'true'" in cond
    assert "needs.finalize-fast.result == 'success'" in cond
    assert "needs.evidence.result == 'success'" in cond
    assert "inputs.no_publish != true" in cond
    step = dispatch["steps"][-1]
    run = step["run"]
    assert "automation dispatch-deep" in run
    assert "npu-ci-ai-deep.yml" in run
    assert "--day" in run and "needs.prepare.outputs.day" in run
    assert "--problems" in run and "needs.prepare.outputs.deep_problems" in run
    assert "--ref" in run and "github.ref_name" in run
    assert "--facts" in run and "out/prepare/day-facts.json" in run
    assert "--decision" in run and "out/prepare/decision.json" in run
    assert "--deep-state" in run and "DEEP_STATE_PATH" in run
    assert any("Download fast facts/decision for dispatch-time recheck" in str(s.get("name", "")) for s in dispatch["steps"])
    assert (step.get("env") or {}).get("GH_TOKEN") == "${{ github.token }}"
    assert "--repo li159362/ascend-sglang-ci-bot" in run
    # Fast workflow itself never references sglang; dispatch helper guards repo in code.
    assert "sgl-project/sglang" not in raw
    assert "gh workflow run" not in raw  # performed by the guarded Python dispatch helper


def test_deep_workflow_is_dispatch_only_with_single_concurrency() -> None:
    raw, data = _load(DEEP)
    triggers = _triggers(data)
    assert set(triggers) == {"workflow_dispatch"}
    assert "schedule" not in triggers
    assert {"day", "problems", "no_publish"} <= set(triggers["workflow_dispatch"]["inputs"])
    assert "deep" in data["name"].lower()
    assert data["concurrency"]["cancel-in-progress"] is False
    assert str(data["concurrency"]["group"]).startswith("npu-ci-ai-deep")
    perms = data["permissions"]
    assert perms["contents"] == "write"
    assert perms["issues"] == "write"
    assert perms["pull-requests"] == "read"
    assert "actions" not in perms  # deep never dispatches itself/upstream
    assert "automation.json" not in raw


def test_deep_jobs_recompute_merge_gate_and_publish() -> None:
    _, data = _load(DEEP)
    jobs = data["jobs"]
    assert set(jobs) == {"prepare", "evidence", "deep", "merge", "finalize-deep", "publish-deep"}
    assert jobs["evidence"]["needs"] == "prepare"
    assert "has_runs == 'true'" in jobs["evidence"]["if"]

    deep = jobs["deep"]
    assert "deep_needed == 'true'" in deep["if"]
    assert "fromJSON(needs.prepare.outputs.deep_matrix)" in deep["strategy"]["matrix"]
    deep_steps = deep["steps"]
    deep_run = next(s for s in deep_steps if "automation deep" in str(s.get("run", "")))
    assert "--problem-id" in deep_run["run"]
    assert "--repo-dir sglang-readonly" in deep_run["run"]
    assert "--timeout 0" in deep_run["run"]
    assert "GITHUB_TOKEN" not in (deep_run.get("env") or {})
    assert "VOLC_API_KEY" in (deep_run.get("env") or {})
    assert "VOLC_BASE_URL" in (deep_run.get("env") or {})
    assert any("Require Volcano secrets" in str(s.get("name", "")) for s in deep_steps)
    sglang_checkout = next(
        s for s in deep_steps if str(s.get("with", {}).get("repository", "")) == "sgl-project/sglang"
    )
    assert sglang_checkout["with"]["persist-credentials"] is False
    assert sglang_checkout["with"].get("filter") == "blob:none"
    assert any("failed" in str(s.get("name", "")).lower() and "marker" in str(s.get("name", "")).lower() for s in deep_steps)

    merge = jobs["merge"]
    assert set(merge["needs"]) == {"prepare", "evidence", "deep"}
    assert "always()" in merge["if"]
    merge_run = next(s for s in merge["steps"] if "automation deep-merge" in str(s.get("run", "")))
    assert "--prepared out/prepare/requested.json" in merge_run["run"]
    assert "--deep-dir out/deep" in merge_run["run"]
    assert "--state-out out/merge/deep-state.json" in merge_run["run"]
    assert "GITHUB_TOKEN" in (merge_run.get("env") or {})
    assert "VOLC_API_KEY" in (merge_run.get("env") or {})
    # Fresh evidence is generated inside deep-merge at merge time (recomputed).
    assert any("Require Volcano secrets" in str(s.get("name", "")) for s in merge["steps"])

    finalize = jobs["finalize-deep"]
    assert set(finalize["needs"]) == {"prepare", "merge"}
    assert finalize["steps"][0]["with"]["persist-credentials"] is True
    assert finalize["steps"][0]["with"]["fetch-depth"] == 0
    final_run = finalize["steps"][-1]["run"]
    assert "state-commit --kind deep" in final_run
    assert ".ci-state/deep.json" in finalize["steps"][-1]["name"]
    assert "inputs.no_publish != true" in finalize["if"]

    publish = jobs["publish-deep"]
    assert set(publish["needs"]) == {"prepare", "merge", "finalize-deep"}
    assert "needs.finalize-deep.result == 'success'" in publish["if"]
    assert publish["concurrency"] == {"group": "npu-ci-ai-publish", "cancel-in-progress": False}
    pub_run = next(s for s in publish["steps"] if "publish" in str(s.get("run", "")) and "npu_ci_bot.cli publish" in str(s.get("run", "")))
    assert "--facts out/merge/fresh-facts.json" in pub_run["run"]
    assert "--notes out/merge/notes.merged.raw.json" in pub_run["run"]
    assert "--export-dir out/export" in pub_run["run"]
    assert (pub_run.get("env") or {}).get("GITHUB_TOKEN") == "${{ github.token }}"
    assert "inputs.no_publish != true" in publish["if"]


def test_deep_merge_uses_fresh_evidence_and_writes_only_deep_state() -> None:
    raw, data = _load(DEEP)
    merge_run = next(
        s for s in data["jobs"]["merge"]["steps"] if "automation deep-merge" in str(s.get("run", ""))
    )
    # deep-merge recomputes fresh day facts + evidence internally; it must not be
    # handed the baseline evidence notes as its final input.
    assert "--evidence-notes" not in merge_run["run"]
    assert "--facts " not in merge_run["run"]
    assert "deep-merge" in merge_run["run"]
    assert "deep-candidate-" in yaml.safe_dump(data["jobs"]["merge"]["steps"])
    assert "pattern: deep-candidate-*" in yaml.safe_dump(data["jobs"]["merge"]["steps"])
    # Only deep.json is committed; fast state is not referenced in deep workflow.
    assert "automation.json" not in raw
    assert "state-commit --kind deep" in raw
    # Publish is separate, after the deep state commit, and idempotent PATCH is in publish.py.
    finalize_idx = raw.index("finalize-deep:")
    pub_idx = raw.index("publish-deep:")
    assert finalize_idx < pub_idx
    assert "npu_ci_bot.cli publish" in raw


def test_both_workflows_use_volc_env_no_literal_keys_and_no_rerun_comments() -> None:
    fast_raw, fast = _load(FAST)
    deep_raw, deep = _load(DEEP)
    for raw, data in ((fast_raw, fast), (deep_raw, deep)):
        assert "火山AI网关/dashscope/deepseek-v4.1-flash" in raw
        for job_name, job in data["jobs"].items():
            text = yaml.safe_dump(job)
            if "VOLC_API_KEY" in text:
                assert "secrets.VOLC_API_KEY" in text and "secrets.VOLC_BASE_URL" in text
        for marker in ("sk-", "apiKey:", "api_key:", "VOLC_API_KEY="):
            assert marker not in raw
        for forbidden in (
            "gh run rerun",
            "rerun-failed-jobs",
            "/dispatches",
            "issues/comments",
            "git push",
        ):
            assert forbidden not in raw
        # OpenCode jobs do not persist git credentials.
        for job_name in ("prepare", "evidence", "merge"):
            if job_name in data["jobs"]:
                assert data["jobs"][job_name]["steps"][0]["with"]["persist-credentials"] is False
    # Fast never checks out sglang; deep's sglang checkout is explicitly read-only.
    assert "sgl-project/sglang" not in fast_raw
    deep_steps = deep["jobs"]["deep"]["steps"]
    sglang = next(s for s in deep_steps if str(s.get("with", {}).get("repository", "")) == "sgl-project/sglang")
    assert sglang["with"]["persist-credentials"] is False
    # Pinned OpenCode install in all OpenCode-using jobs (fast evidence; deep baseline/matrix/merge).
    assert "opencode-ai@1.19.6" in fast_raw
    assert deep_raw.count("opencode-ai@1.19.6") >= 3
    # Fast state commit is fast-only; deep state commit is deep-only.
    assert "state-commit --kind fast" in fast_raw
    assert "state-commit --kind deep" in deep_raw


def test_no_secret_values_or_upstream_writes_in_workflows() -> None:
    for path in (FAST, DEEP):
        raw, _ = _load(path)
        assert "ghp_" not in raw and "github_pat_" not in raw
        assert "git push https://github.com/sgl-project" not in raw
        assert "workflow_dispatch npu-ci-ai-deep.yml" not in raw  # dispatch via guarded CLI
        assert "publish" in raw or "evidence" in raw
