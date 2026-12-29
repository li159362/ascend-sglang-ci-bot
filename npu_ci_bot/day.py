"""Day-level aggregation across configured NPU workflows (Beijing date, UTC+8)."""

from __future__ import annotations

import copy
from datetime import datetime, timedelta, timezone

from .config import ScopeConfig, WorkflowConfig
from .facts import FactsBuilder, parse_created

REPORT_TZ = timezone(timedelta(hours=8))


def day_bounds_utc(day: str) -> tuple[datetime, datetime]:
    """Return [start, end) in UTC for a Beijing calendar day (YYYY-MM-DD)."""
    start_local = datetime.strptime(day, "%Y-%m-%d").replace(tzinfo=REPORT_TZ)
    return start_local.astimezone(timezone.utc), (start_local + timedelta(days=1)).astimezone(timezone.utc)


def runs_in_day(gh, workflow: WorkflowConfig, day: str, *, include_in_progress: bool = False) -> list[dict]:
    """Runs created inside the Beijing day; by default only completed runs.

    ``include_in_progress=True`` includes queued/in-progress runs so hourly
    automation can publish explicitly-marked partial snapshots and later update
    them when the run completes.
    """
    start, end = day_bounds_utc(day)
    runs = gh.workflow_runs(workflow.api_name, event=workflow.event, branch=workflow.branch, per_page=50)
    out = []
    for r in runs:
        if not include_in_progress and r.get("status") != "completed":
            continue
        created = parse_created(r.get("created_at"))
        if created is None or not (start <= created < end):
            continue
        out.append(r)
    out.sort(key=lambda r: str(r.get("created_at") or ""))
    return out


def _annotate(jobs: list[dict], wf: WorkflowConfig, run_id: int) -> list[dict]:
    out = []
    for j in jobs or []:
        jj = copy.deepcopy(j)
        jj["workflow"] = wf.api_name
        jj["kind"] = wf.kind
        jj["run_id"] = run_id
        out.append(jj)
    return out


def merge_day_facts(day: str, run_items: list[tuple[WorkflowConfig, dict]]) -> dict:
    """Merge per-run facts into one day-level cross-workflow facts document."""
    workflows: list[dict] = []
    all_runs: list[dict] = []
    all_jobs: list[dict] = []
    all_excluded: list[dict] = []
    problems: dict[str, dict] = {}
    warnings: set[str] = set()
    sources: set[str] = set()

    for wf, facts in run_items:
        run = facts.get("target_run") or {}
        rid = int(run["id"])
        fws = facts.get("summary") or {}
        run_entry = dict(run)
        run_entry["workflow"] = wf.api_name
        run_entry["kind"] = wf.kind
        run_entry["failed_jobs"] = fws.get("failed_jobs", 0)
        run_entry["excluded_jobs"] = len(facts.get("excluded_jobs") or [])
        run_entry["test_problems"] = fws.get("test_problems", 0)
        all_runs.append(run_entry)
        all_jobs.extend(_annotate(facts.get("jobs") or [], wf, rid))
        all_excluded.extend(_annotate(facts.get("excluded_jobs") or [], wf, rid))
        warnings.update(facts.get("warnings") or [])
        sources.update(facts.get("sources") or [])
        workflows.append(
            {
                "path": wf.path,
                "api_name": wf.api_name,
                "name": wf.name,
                "kind": wf.kind,
                "runs": [run_entry],
                "failed_jobs": fws.get("failed_jobs", 0),
                "excluded_jobs": len(facts.get("excluded_jobs") or []),
                "test_problems": fws.get("test_problems", 0),
                "infra_problems": fws.get("infra_problems", 0),
            }
        )
        for p in facts.get("problems") or []:
            pid = p["id"]
            pp = copy.deepcopy(p)
            pp["jobs"] = _annotate(pp.get("jobs") or [], wf, rid)
            pp["workflows"] = [wf.api_name]
            if pid not in problems:
                problems[pid] = pp
            else:
                cur = problems[pid]
                for jb in pp["jobs"]:
                    if jb.get("id") not in [x.get("id") for x in cur.get("jobs") or []]:
                        cur.setdefault("jobs", []).append(jb)
                for k in ("errors", "files", "functions", "evidence"):
                    for v in pp.get(k) or []:
                        if v not in cur.setdefault(k, []):
                            cur[k].append(v)
                for w in pp.get("workflows") or []:
                    if w not in cur.setdefault("workflows", []):
                        cur["workflows"].append(w)
                cur["occurrences"] = max(cur.get("occurrences", 1), pp.get("occurrences", 1))
                if (pp.get("first_seen") or {}).get("created_at") and (
                    not (cur.get("first_seen") or {}).get("created_at")
                    or str(pp["first_seen"].get("created_at")) < str(cur["first_seen"].get("created_at"))
                ):
                    cur["first_seen"] = pp.get("first_seen")
                cur["attempts"] = max(cur.get("attempts", 0), pp.get("attempts", 0))

    # Merge workflow rows when one workflow has multiple runs in the day.
    merged_wfs: dict[str, dict] = {}
    for w in workflows:
        key = w["api_name"]
        if key not in merged_wfs:
            merged_wfs[key] = w
        else:
            m = merged_wfs[key]
            m["runs"].extend(w["runs"])
            for k in ("failed_jobs", "excluded_jobs", "test_problems", "infra_problems"):
                m[k] = m.get(k, 0) + w.get(k, 0)
    wf_list = list(merged_wfs.values())

    primary = next((r for r in all_runs if r.get("conclusion") in ("failure", "timed_out")), all_runs[0] if all_runs else {})
    merged_problems = sorted(problems.values(), key=lambda p: (0 if p.get("kind") == "test" else 1, p["id"]))
    failed_jobs = sum(w.get("failed_jobs", 0) for w in wf_list)
    in_progress_runs = [dict(r) for r in all_runs if r.get("status") and r.get("status") != "completed"]
    return {
        "schema_version": "day-facts-v1",
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "repo": run_items[0][1].get("repo") if run_items else "",
        "day": day,
        "timezone": "Asia/Shanghai",
        "scope": {
            "workflow": ", ".join(w["api_name"] for w in wf_list),
            "workflows": [w["api_name"] for w in wf_list],
            "event": "schedule",
            "branch": "main",
            "day": day,
            "timezone": "Asia/Shanghai",
            "read_only": True,
            "auto_rerun": False,
        },
        "target_run": primary,
        "runs": all_runs,
        "workflows": wf_list,
        "jobs": all_jobs,
        "excluded_jobs": all_excluded,
        "problems": merged_problems,
        "summary": {
            "failed_jobs": failed_jobs,
            "test_problems": sum(1 for p in merged_problems if p.get("kind") == "test"),
            "infra_problems": sum(1 for p in merged_problems if p.get("kind") == "infra"),
            "runs": len(all_runs),
            "workflows": len(wf_list),
            "in_progress_runs": len(in_progress_runs),
            "problem_status": {s: sum(1 for p in merged_problems if p.get("status") == s) for s in sorted({p.get("status") for p in merged_problems})},
        },
        "partial": bool(in_progress_runs),
        "in_progress_runs": in_progress_runs,
        "warnings": sorted(warnings),
        "sources": sorted(sources),
    }


def build_day(cfg: ScopeConfig, gh, day: str, *, history_runs: int = 6, max_history_logs: int = 12, workflows: list[WorkflowConfig] | None = None, include_in_progress: bool = False) -> dict:
    """Fetch scheduled/main runs for a Beijing day across configured workflows.

    By default only completed runs are collected (backfill/daily reports).
    ``include_in_progress=True`` is used by hourly automation for partial reports.
    """
    wfs = workflows or list(cfg.workflows)
    items: list[tuple[WorkflowConfig, dict]] = []
    for wf in wfs:
        runs = runs_in_day(gh, wf, day, include_in_progress=include_in_progress)
        for run in runs:
            builder = FactsBuilder(cfg, gh, history_runs=history_runs, max_history_logs=max_history_logs)
            facts = builder.build(wf, int(run["id"]))
            items.append((wf, facts))
    if not items:
        raise ValueError(f"no completed scheduled/main runs found for {day} (Asia/Shanghai)")
    return merge_day_facts(day, items)
