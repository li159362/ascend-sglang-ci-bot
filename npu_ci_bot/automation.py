"""Hourly change-triggered automation for the two NPU nightly workflows.

Flow (scripts; workflow file under ``.github/workflows/`` is dispatch-only until
the schedule is explicitly enabled):

1. ``prepare``: collect both configured workflows' scheduled/main runs for the
   current Beijing day (including in-progress runs), build facts, compute a
   persisted signature and decide whether anything changed.  Unchanged → only
   facts/state are updated; OpenCode is not invoked.
2. ``evidence``: if changed, generate evidence-only notes quickly (facts-only
   fallback if the agent fails) and publish the evidence report.
3. ``deep``: per-problem deep analysis (parallel/matrix), read-only SGLang
   access; candidates are artifacts.
4. ``merge``: merge deep candidates into the evidence notes (never dropping
   evidence-only findings, e.g. known fix #62322), run the timeline gate, and
   publish/export the merged report.
5. ``state-commit``: commit only ``.ci-state/automation.json`` to the personal
   bot repo (guarded; never sglang).

No auto-rerun, no PR comments, no workflow dispatch, and no sglang writes exist.
"""

from __future__ import annotations

import copy
import hashlib
import json
import os
import re
import shutil
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from .config import ScopeConfig, WorkflowConfig
from .day import build_day, runs_in_day
from .deep import (
    DEFAULT_MODEL,
    DeepAnalysisError,
    load_deep_candidates,
    merge_deep_candidates,
    validate_deep_candidate_shape,
)
from .github import GitHub
from .opencode_runtime import redact_secrets
from .phase2 import (
    build_context,
    day_from_facts,
    evidence_prompt,
    extract_notes,
    run_opencode,
    validate_notes,
)
from .publish import publish_report
from .timeline import TimelineVerifier

REPORT_TZ = timezone(timedelta(hours=8))
STATE_SCHEMA_VERSION = "automation-state-v1"
STATE_PATH = ".ci-state/automation.json"
DEFAULT_STATE_REPO = "li159362/ascend-sglang-ci-bot"
DEFAULT_STATE_OWNER = "li159362"
DEFAULT_STATE_REPO_NAME = "ascend-sglang-ci-bot"

# State-day entry keys that are safe to persist.
_EMPTY_DAY: dict[str, Any] = {
    "last_checked_at": None,
    "last_checked_signature": None,
    "last_published_at": None,
    "last_published_signature": None,
    "last_evidence_at": None,
    "last_evidence_signature": None,
    "last_merged_at": None,
    "merge_pending": False,
    "problem_signatures": {},
    "runs": [],
    "problems": [],
    "deep": {},
}


class AutomationError(RuntimeError):
    pass


# ---- time / canonical helpers ---------------------------------------------
def _iso(value: Any = None) -> str:
    if isinstance(value, str) and value:
        try:
            dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        except Exception:
            return value
    if isinstance(value, datetime):
        dt = value if value.tzinfo else value.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def beijing_day(now: Any = None) -> str:
    """Beijing (Asia/Shanghai, UTC+8) calendar day of ``now``."""
    dt = datetime.now(timezone.utc)
    if isinstance(now, datetime):
        dt = now if now.tzinfo else now.replace(tzinfo=timezone.utc)
    elif isinstance(now, str) and now:
        try:
            dt = datetime.fromisoformat(now.replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
        except Exception:
            dt = datetime.now(timezone.utc)
    return dt.astimezone(REPORT_TZ).strftime("%Y-%m-%d")


def _digest(obj: Any) -> str:
    raw = json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _run_sig_entry(r: dict) -> dict:
    return {
        "id": r.get("id"),
        "workflow": r.get("workflow"),
        "status": r.get("status"),
        "conclusion": r.get("conclusion"),
        "head_sha": r.get("head_sha"),
        "run_attempt": r.get("run_attempt"),
    }


def run_signature(facts: dict) -> str:
    """Signature for "new failed jobs/problems or changed run state".

    Deliberately excludes volatile fields such as ``updated_at`` so an in-progress
    run does not look "changed" merely because GitHub touched it.
    """
    runs = sorted((facts.get("runs") or []), key=lambda r: (str(r.get("workflow") or ""), r.get("id") or 0))
    jobs = sorted(
        (facts.get("jobs") or []),
        key=lambda j: (str(j.get("workflow") or ""), j.get("run_id") or 0, j.get("id") or 0),
    )
    problems = sorted((facts.get("problems") or []), key=lambda p: str(p.get("id")))
    sig_jobs = [
        {
            "id": j.get("id"),
            "workflow": j.get("workflow"),
            "run_id": j.get("run_id"),
            "base_name": j.get("base_name"),
            "hardware": j.get("hardware"),
            "conclusion": j.get("conclusion"),
            "status": j.get("status"),
        }
        for j in jobs
    ]
    sig_problems = [
        {
            "id": p.get("id"),
            "kind": p.get("kind"),
            "status": p.get("status"),
            "workflows": sorted(p.get("workflows") or []),
            "jobs": sorted(j.get("id") for j in (p.get("jobs") or []) if j.get("id") is not None),
            "files": p.get("files") or [],
            "functions": p.get("functions") or [],
            "errors": p.get("errors") or [],
            "occurrences": p.get("occurrences"),
            "first_seen": {
                "run_id": (p.get("first_seen") or {}).get("run_id"),
                "head_sha": (p.get("first_seen") or {}).get("head_sha"),
            },
            "last_pass": {
                "run_id": (p.get("last_pass") or {}).get("run_id"),
                "head_sha": (p.get("last_pass") or {}).get("head_sha"),
            },
            "compare": {
                "base": (p.get("compare") or {}).get("base"),
                "head": (p.get("compare") or {}).get("head"),
                "total_commits": (p.get("compare") or {}).get("total_commits"),
            },
        }
        for p in problems
    ]
    return _digest(
        {
            "schema": "automation-signature-v1",
            "runs": [_run_sig_entry(r) for r in runs],
            "jobs": sig_jobs,
            "problems": sig_problems,
            "partial": bool(facts.get("partial")),
        }
    )


def problem_signatures(facts: dict) -> dict[str, str]:
    """Per-problem signature for deep-analysis reuse.

    Deliberately excludes the run's in-progress/completed envelope and target run
    ids so a partial→final transition with the same failed jobs reuses the deep
    result; it includes failed jobs, errors, first/last pass, compare range and
    history so a new failure or new evidence reruns deep analysis.
    """
    out: dict[str, str] = {}
    for p in facts.get("problems") or []:
        key = {
            "id": p.get("id"),
            "kind": p.get("kind"),
            "status": p.get("status"),
            "workflows": sorted(p.get("workflows") or []),
            "files": p.get("files") or [],
            "functions": p.get("functions") or [],
            "errors": p.get("errors") or [],
            "attempts": p.get("attempts"),
            "occurrences": p.get("occurrences"),
            "jobs": sorted(
                [
                    {
                        "id": j.get("id"),
                        "run_id": j.get("run_id"),
                        "workflow": j.get("workflow"),
                        "base_name": j.get("base_name"),
                        "hardware": j.get("hardware"),
                        "conclusion": j.get("conclusion"),
                        "status": j.get("status"),
                    }
                    for j in (p.get("jobs") or [])
                ],
                key=lambda x: (str(x.get("workflow") or ""), x.get("run_id") or 0, x.get("id") or 0),
            ),
            "first_seen": {
                "run_id": (p.get("first_seen") or {}).get("run_id"),
                "head_sha": (p.get("first_seen") or {}).get("head_sha"),
                "created_at": (p.get("first_seen") or {}).get("created_at"),
            },
            "last_pass": {
                "run_id": (p.get("last_pass") or {}).get("run_id"),
                "head_sha": (p.get("last_pass") or {}).get("head_sha"),
                "created_at": (p.get("last_pass") or {}).get("created_at"),
            },
            "compare": {
                "base": (p.get("compare") or {}).get("base"),
                "head": (p.get("compare") or {}).get("head"),
                "total_commits": (p.get("compare") or {}).get("total_commits"),
                "commits": [c.get("sha") for c in ((p.get("compare") or {}).get("commits") or []) if isinstance(c, dict)],
            },
            "history": [
                {"run_id": h.get("run_id"), "status": h.get("status"), "head_sha": h.get("head_sha")}
                for h in (p.get("history") or [])
            ],
        }
        out[p["id"]] = _digest(key)
    return out


# ---- state persistence ----------------------------------------------------
def empty_state() -> dict:
    return {"schema_version": STATE_SCHEMA_VERSION, "updated_at": None, "days": {}}


def load_state(path: str | Path) -> dict:
    p = Path(path)
    if not p.exists():
        return empty_state()
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except Exception as exc:
        raise AutomationError(f"automation state is not valid JSON: {p}: {exc}") from exc
    if not isinstance(data, dict) or data.get("schema_version") != STATE_SCHEMA_VERSION:
        raise AutomationError(f"unsupported automation state schema in {p}")
    if not isinstance(data.get("days"), dict):
        raise AutomationError(f"automation state days must be an object: {p}")
    return data


def save_state(path: str | Path, state: dict) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(state, ensure_ascii=False, indent=2, sort_keys=False) + "\n"
    p.write_text(text, encoding="utf-8")


def _day_entry(state: dict, day: str) -> dict:
    days = state.setdefault("days", {})
    entry = days.setdefault(day, {})
    for key, value in _EMPTY_DAY.items():
        entry.setdefault(key, copy.deepcopy(value))
    return entry


def _runs_summary(facts: dict) -> list[dict]:
    runs = sorted(
        facts.get("runs") or [],
        key=lambda r: (str(r.get("workflow") or ""), r.get("id") or 0),
    )
    return [
        {
            "id": r.get("id"),
            "workflow": r.get("workflow"),
            "status": r.get("status"),
            "conclusion": r.get("conclusion"),
            "head_sha": r.get("head_sha"),
            "html_url": r.get("html_url"),
        }
        for r in runs
    ]


# ---- change detection -----------------------------------------------------
def _deep_matrix(pids: list[str]) -> dict:
    # GitHub Actions rejects an empty matrix `include`; use a sentinel that is
    # skipped by `if: deep_needed == 'true'` when there is nothing to analyze.
    if pids:
        return {"include": [{"problem_id": pid} for pid in pids]}
    return {"include": [{"problem_id": "_none"}]}


def decide(state: dict, facts: dict, day: str, *, now: Any = None, force: bool = False) -> dict:
    """Decide whether this check should invoke AI and which problems need deep work."""
    now_s = _iso(now)
    entry = ((state or {}).get("days") or {}).get(day) or {}
    sig = run_signature(facts)
    psigs = problem_signatures(facts)
    pids = [p["id"] for p in facts.get("problems") or []]
    runs = facts.get("runs") or []
    has_runs = bool(runs)
    has_problems = bool(facts.get("problems"))
    has_completed = any(r.get("status") == "completed" for r in runs)
    prev_pub = entry.get("last_published_signature")
    prev_checked = entry.get("last_checked_signature")
    prev_published = bool(prev_pub or entry.get("last_published_at"))
    reportable = bool(has_runs and (has_problems or has_completed or prev_published))
    forced = bool(force)

    if not has_runs:
        changed = False
        reason = "no runs for day"
    elif not reportable:
        changed = False
        reason = "in-progress with no failures yet; waiting for first failure or completion"
    elif forced:
        changed = True
        reason = "forced"
    elif prev_pub == sig:
        changed = False
        reason = "unchanged"
    else:
        changed = True
        reason = "first report for day" if prev_pub is None else "changed: new failed jobs/problems or run state"

    deep_all = entry.get("deep") or {}
    existing_deep: list[str] = []
    deep_needed: list[str] = []
    if changed:
        for pid in pids:
            item = deep_all.get(pid)
            matches = isinstance(item, dict) and item.get("signature") == psigs.get(pid) and isinstance(item.get("candidate"), dict)
            if matches:
                existing_deep.append(pid)
            if forced or not matches:
                deep_needed.append(pid)
    else:
        for pid in pids:
            item = deep_all.get(pid)
            if isinstance(item, dict) and item.get("signature") == psigs.get(pid) and isinstance(item.get("candidate"), dict):
                existing_deep.append(pid)

    merge_needed = bool(changed and pids and (deep_needed or existing_deep))
    in_progress = [
        r for r in (facts.get("in_progress_runs") or runs) if r.get("status") and r.get("status") != "completed"
    ]
    completed_runs = [r for r in runs if r.get("status") == "completed"]
    return {
        "day": day,
        "now": now_s,
        "signature": sig,
        "previous_published_signature": prev_pub,
        "previous_checked_signature": prev_checked,
        "has_runs": has_runs,
        "reportable": reportable,
        "changed": changed,
        "reason": reason,
        "runs": _runs_summary(facts),
        "run_ids": sorted(r.get("id") for r in runs if r.get("id") is not None),
        "problems": pids,
        "problem_signatures": psigs,
        "deep_needed": deep_needed,
        "deep_needed_count": len(deep_needed),
        "deep_matrix": _deep_matrix(deep_needed),
        "existing_deep": existing_deep,
        "merge_needed": merge_needed,
        "in_progress_runs": sorted(r.get("id") for r in in_progress if r.get("id") is not None),
        "completed_runs": sorted(r.get("id") for r in completed_runs if r.get("id") is not None),
        "has_completed_runs": has_completed,
        "has_problems": has_problems,
    }


def update_state_prepared(state: dict, facts: dict, decision: dict, now: Any = None) -> dict:
    out = copy.deepcopy(state) if isinstance(state, dict) else empty_state()
    out["schema_version"] = STATE_SCHEMA_VERSION
    now_s = _iso(now)
    out["updated_at"] = now_s
    day = decision.get("day") or day_from_facts(facts)
    entry = _day_entry(out, day)
    entry["last_checked_at"] = now_s
    entry["last_checked_signature"] = decision.get("signature")
    entry["problem_signatures"] = copy.deepcopy(decision.get("problem_signatures") or {})
    entry["runs"] = copy.deepcopy(decision.get("runs") or [])
    entry["problems"] = list(decision.get("problems") or [])
    entry["partial"] = bool(facts.get("partial"))
    entry["in_progress_runs"] = list(decision.get("in_progress_runs") or [])
    entry["pending"] = {
        "signature": decision.get("signature"),
        "changed": decision.get("changed"),
        "reportable": decision.get("reportable"),
        "merge_needed": decision.get("merge_needed"),
        "deep_needed": list(decision.get("deep_needed") or []),
        "reason": decision.get("reason"),
    }
    return out


def prepare_from_facts(state: dict, facts: dict, day: str, *, now: Any = None, force: bool = False) -> tuple[dict, dict]:
    decision = decide(state, facts, day, now=now, force=force)
    prepared = update_state_prepared(state, facts, decision, now)
    return decision, prepared


def update_state_evidence(
    state: dict,
    facts: dict,
    decision: dict,
    notes_meta: dict,
    now: Any = None,
    *,
    merge_needed: bool | None = None,
    published: bool | None = None,
) -> dict:
    out = copy.deepcopy(state) if isinstance(state, dict) else empty_state()
    out["schema_version"] = STATE_SCHEMA_VERSION
    now_s = _iso(now)
    out["updated_at"] = now_s
    day = decision.get("day") or day_from_facts(facts)
    entry = _day_entry(out, day)
    sig = decision.get("signature") or run_signature(facts)
    merge = decision.get("merge_needed", False) if merge_needed is None else bool(merge_needed)
    if published is None:
        published = not merge
    entry["last_evidence_at"] = now_s
    entry["last_evidence_signature"] = sig
    entry["evidence_meta"] = copy.deepcopy(notes_meta or {})
    entry["merge_pending"] = bool(merge and not published)
    if published:
        entry["last_published_at"] = now_s
        entry["last_published_signature"] = sig
        entry["publish_stage"] = "evidence"
        entry["merge_pending"] = False
        entry["pending"] = None
    else:
        entry["pending"] = {
            "signature": sig,
            "merge_needed": True,
            "deep_needed": list(decision.get("deep_needed") or []),
            "reason": "evidence published; deep merge pending",
        }
    return out


def update_state_merged(
    state: dict,
    facts: dict,
    decision: dict,
    candidates: list[dict],
    notes_meta: dict,
    now: Any = None,
) -> dict:
    out = copy.deepcopy(state) if isinstance(state, dict) else empty_state()
    out["schema_version"] = STATE_SCHEMA_VERSION
    now_s = _iso(now)
    out["updated_at"] = now_s
    day = decision.get("day") or day_from_facts(facts)
    entry = _day_entry(out, day)
    sig = decision.get("signature") or run_signature(facts)
    psigs = problem_signatures(facts)
    current = {p["id"] for p in facts.get("problems") or []}
    deep: dict[str, dict] = {}
    for cand in candidates or []:
        pid = cand.get("problem_id") if isinstance(cand, dict) else None
        if pid in current:
            deep[pid] = {
                "signature": psigs.get(pid),
                "candidate": copy.deepcopy(cand),
                "analyzed_at": now_s,
            }
    entry["deep"] = deep
    entry["last_merged_at"] = now_s
    entry["last_published_at"] = now_s
    entry["last_published_signature"] = sig
    entry["merge_pending"] = False
    entry["publish_stage"] = "merged"
    entry["merged_meta"] = copy.deepcopy(notes_meta or {})
    entry["pending"] = None
    return out


def select_deep_candidates(facts: dict, state: dict, new_candidates: list[dict]) -> tuple[list[dict], dict]:
    """Select deep candidates for the current problems (new artifacts win over state)."""
    day = day_from_facts(facts)
    entry = ((state or {}).get("days") or {}).get(day) or {}
    deep = entry.get("deep") or {}
    psigs = problem_signatures(facts)
    pids = [p["id"] for p in facts.get("problems") or []]
    report: dict[str, Any] = {"new": [], "state": [], "stale": [], "missing": [], "skipped": []}
    new_by_pid: dict[str, dict] = {}
    for cand in new_candidates or []:
        if not isinstance(cand, dict):
            report["skipped"].append({"reason": "candidate is not an object"})
            continue
        pid = cand.get("problem_id")
        if pid not in pids:
            report["skipped"].append({"problem_id": pid, "reason": "unknown problem"})
            continue
        new_by_pid[pid] = cand
    selected: list[dict] = []
    for pid in pids:
        if pid in new_by_pid:
            selected.append(new_by_pid[pid])
            report["new"].append(pid)
            continue
        item = deep.get(pid)
        if isinstance(item, dict) and item.get("signature") == psigs.get(pid) and isinstance(item.get("candidate"), dict):
            selected.append(item["candidate"])
            report["state"].append(pid)
        elif isinstance(item, dict):
            report["stale"].append(pid)
        else:
            report["missing"].append(pid)
    return selected, report


# ---- facts-only fallback ---------------------------------------------------
def _safe_reason(reason: str) -> str:
    """Sanitize a fallback reason so it cannot trip visible-text validation."""
    s = str(reason or "")
    s = re.sub(r"\b(?:P0|P1|P2|Critical|High Priority|urgent|URGENT)\b", "issue", s)
    s = re.sub(r"(?<!\w)@[A-Za-z0-9_.-]+", "user", s)
    s = s.replace("<!--", "")
    s = s.replace("\r", " ").replace("\n", " ").strip()
    return s[:300]


def facts_only_notes(facts: dict, *, reason: str = "AI notes unavailable", stage: str = "evidence") -> dict:
    """Honest facts-only notes; never invents hypotheses, suspects or fixes."""
    problems = facts.get("problems") or []
    runs = facts.get("runs") or []
    in_progress = [r for r in runs if r.get("status") and r.get("status") != "completed"]
    safe_reason = _safe_reason(reason)
    if problems:
        status = "RED"
        new = f"Facts only: {len(problems)} failure problem(s) recorded; AI notes unavailable ({safe_reason})."
    elif in_progress:
        status = "YELLOW"
        new = "Facts only: runs still in progress; no failed jobs recorded yet."
    else:
        status = "GREEN"
        new = "Facts only: no failed jobs in the completed runs."
    return {
        "meta": {"mode": "facts-only", "stage": stage, "reason": safe_reason},
        "day": {"status": status, "since_last": [], "new": new, "better": "", "more": [], "ask": []},
        "problems": {},
        "regroup": [],
        "split": [],
    }


# ---- prepare / evidence / merge orchestration ------------------------------
def _write_github_output(path: str | Path | None, values: dict[str, Any]) -> None:
    if not path:
        return
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    lines = []
    for key, value in values.items():
        if isinstance(value, bool):
            sval = "true" if value else "false"
        elif isinstance(value, (dict, list)):
            sval = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
        else:
            sval = str(value if value is not None else "")
        sval = sval.replace("\r", " ").replace("\n", " ")
        lines.append(f"{key}={sval}")
    with p.open("a", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")


def _decision_outputs(decision: dict) -> dict[str, Any]:
    return {
        "changed": bool(decision.get("changed")),
        "reportable": bool(decision.get("reportable")),
        "has_runs": bool(decision.get("has_runs")),
        "day": decision.get("day"),
        "signature": decision.get("signature"),
        "deep_needed": bool(decision.get("deep_needed")),
        "deep_needed_count": decision.get("deep_needed_count", 0),
        "deep_matrix": decision.get("deep_matrix") or {"include": []},
        "merge_needed": bool(decision.get("merge_needed")),
        "reason": decision.get("reason"),
    }


def _write_json(path: str | Path | None, obj: Any) -> None:
    if not path:
        return
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def prepare_automation(
    cfg: ScopeConfig,
    gh: GitHub,
    *,
    state_path: str | Path = STATE_PATH,
    state_out: str | Path | None = None,
    facts_out: str | Path | None = None,
    decision_out: str | Path | None = None,
    github_output: str | Path | None = None,
    day: str | None = None,
    now: Any = None,
    force: bool = False,
    history_runs: int = 6,
    max_history_logs: int = 12,
) -> dict:
    """Collect both workflows' day runs, detect change, update state/facts only."""
    now_s = _iso(now)
    day_s = day or beijing_day(now_s)
    state = load_state(state_path)
    run_items: list[tuple[WorkflowConfig, dict]] = []
    for wf in cfg.workflows:
        for r in runs_in_day(gh, wf, day_s, include_in_progress=True):
            run_items.append((wf, r))

    if not run_items:
        facts = {"day": day_s, "runs": [], "problems": [], "jobs": [], "workflows": [], "partial": False, "in_progress_runs": []}
        decision, prepared = prepare_from_facts(state, facts, day_s, now=now_s, force=force)
        decision["reason"] = "no runs for day"
        decision["changed"] = False
        decision["reportable"] = False
        # Recompute state check fields with corrected reason/decision.
        prepared = update_state_prepared(state, facts, decision, now_s)
        _write_json(decision_out, decision)
        target_state = state_out or state_path
        save_state(target_state, prepared)
        _write_github_output(github_output, _decision_outputs(decision))
        return {**decision, "state_out": str(target_state)}

    facts = build_day(
        cfg,
        gh,
        day_s,
        history_runs=history_runs,
        max_history_logs=max_history_logs,
        workflows=list(cfg.workflows),
        include_in_progress=True,
    )
    facts["day"] = day_s
    decision, prepared = prepare_from_facts(state, facts, day_s, now=now_s, force=force)
    _write_json(facts_out, facts)
    _write_json(decision_out, decision)
    target_state = state_out or state_path
    save_state(target_state, prepared)
    _write_github_output(github_output, _decision_outputs(decision))
    return {**decision, "facts_out": str(facts_out) if facts_out else None, "state_out": str(target_state)}


def _timeline_verifier(repo_dir: str | Path | None = None, token: str | None = None) -> TimelineVerifier:
    return TimelineVerifier(
        "sgl-project/sglang",
        repo_dir=repo_dir or os.environ.get("SGLANG_REPO_DIR"),
        token=token,
    )


def _evidence_notes(
    facts: dict,
    out_dir: Path,
    *,
    model: str,
    opencode_cmd: Any,
    timeout: int | None,
    timeline: TimelineVerifier,
) -> tuple[dict, dict]:
    """Return (raw notes, generation meta) with a facts-only fallback."""
    if not facts.get("problems"):
        notes = facts_only_notes(facts, reason="no problems")
        return notes, {"generated": False, "fallback": False, "reason": "no problems"}

    context = build_context(facts)
    ctx_dir = out_dir / ".ci-context"
    ctx_dir.mkdir(parents=True, exist_ok=True)
    for name, content in context.items():
        (ctx_dir / name).write_text(content, encoding="utf-8")
    prompt = evidence_prompt()
    (ctx_dir / "PROMPT.md").write_text(prompt, encoding="utf-8")
    try:
        raw_text = run_opencode(
            prompt,
            out_dir,
            model=model,
            opencode_cmd=opencode_cmd,
            timeout=timeout,
            title="NPU evidence-only notes",
        )
        (out_dir / "opencode-output.txt").write_text(raw_text, encoding="utf-8")
        notes = extract_notes(raw_text)
    except Exception as exc:
        err = redact_secrets(str(exc))[:400]
        notes = facts_only_notes(facts, reason=f"OpenCode evidence pass unavailable: {err}")
        return notes, {"generated": False, "fallback": True, "reason": err}

    notes = dict(notes) if isinstance(notes, dict) else {}
    notes["meta"] = {"stage": "evidence", **(notes.get("meta") if isinstance(notes.get("meta"), dict) else {})}
    clean, report = validate_notes(notes, facts, timeline=timeline)
    if report.get("errors"):
        reason = "; ".join(report["errors"])[:300]
        fallback = facts_only_notes(facts, reason=f"evidence notes failed validation: {reason}")
        return fallback, {"generated": False, "fallback": True, "reason": reason, "validation_errors": report["errors"]}
    return notes, {"generated": True, "fallback": False, "reason": None}


def evidence_automation(
    facts: dict,
    state: dict,
    *,
    out_dir: str | Path,
    export_dir: str | Path,
    decision: dict | None = None,
    state_out: str | Path | None = None,
    model: str = DEFAULT_MODEL,
    opencode_cmd: Any = "opencode",
    timeout: int | None = 900,
    repo: str = DEFAULT_STATE_REPO,
    label: str = "ci-monitor",
    no_publish: bool = False,
    token: str | None = None,
    repo_dir: str | Path | None = None,
    now: Any = None,
    timeline: TimelineVerifier | None = None,
) -> dict:
    """Evidence-only pass: generate notes quickly, publish, and mark evidence state."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    now_s = _iso(now)
    day = facts.get("day") or day_from_facts(facts)
    verifier = timeline or _timeline_verifier(repo_dir, token)

    entry = ((state or {}).get("days") or {}).get(day) or {}
    pending = entry.get("pending") if isinstance(entry.get("pending"), dict) else {}
    if isinstance(decision, dict) and "merge_needed" in decision:
        merge_needed = bool(decision["merge_needed"])
    elif "merge_needed" in pending:
        merge_needed = bool(pending["merge_needed"])
    else:
        merge_needed = bool(facts.get("problems"))

    notes, gen_meta = _evidence_notes(
        facts,
        out,
        model=model,
        opencode_cmd=opencode_cmd,
        timeout=timeout,
        timeline=verifier,
    )
    report_model = model if gen_meta.get("generated") else None
    published = publish_report(
        facts,
        notes,
        repo=repo,
        label=label,
        out_dir=out,
        export_dir=export_dir,
        model=report_model,
        no_publish=no_publish,
        token=token,
        repo_dir=repo_dir,
        timeline=verifier,
    )
    sig = run_signature(facts)
    dec = {
        "day": day,
        "signature": sig,
        "merge_needed": merge_needed,
        "deep_needed": list((decision or {}).get("deep_needed") or pending.get("deep_needed") or []),
    }
    new_state = state
    if not no_publish:
        new_state = update_state_evidence(
            state,
            facts,
            dec,
            {"stage": "evidence", "mode": "facts-only" if notes.get("meta", {}).get("mode") == "facts-only" else "ai", "fallback": gen_meta.get("fallback")},
            now_s,
            merge_needed=merge_needed,
        )
        if state_out:
            save_state(state_out, new_state)
    elif state_out:
        save_state(state_out, state)

    result = {
        "stage": "evidence",
        "generated": gen_meta.get("generated"),
        "fallback": gen_meta.get("fallback"),
        "fallback_reason": gen_meta.get("reason"),
        "merge_needed": merge_needed,
        "issue": published["issue"],
        "export": published["export"],
        "title": published["title"],
        "validation": published["validation"],
        "state_out": str(state_out) if state_out else None,
        "no_publish": no_publish,
    }
    _write_json(out / "evidence-result.json", result)
    return {**result, "state": new_state, "publish": published, "notes": notes}


def merge_automation(
    facts: dict,
    state: dict,
    *,
    evidence_notes: dict,
    out_dir: str | Path,
    export_dir: str | Path,
    deep_dir: str | Path | None = None,
    decision: dict | None = None,
    state_out: str | Path | None = None,
    model: str = DEFAULT_MODEL,
    repo: str = DEFAULT_STATE_REPO,
    label: str = "ci-monitor",
    no_publish: bool = False,
    token: str | None = None,
    repo_dir: str | Path | None = None,
    now: Any = None,
    timeline: TimelineVerifier | None = None,
) -> dict:
    """Merge deep candidates into evidence notes, timeline-gate, publish/export."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    now_s = _iso(now)
    day = facts.get("day") or day_from_facts(facts)
    verifier = timeline or _timeline_verifier(repo_dir, token)

    raw_new = load_deep_candidates(deep_dir) if deep_dir else []
    new_candidates: list[dict] = []
    shape_report: dict[str, Any] = {"accepted": [], "rejected": []}
    for cand in raw_new:
        pid = cand.get("problem_id") if isinstance(cand, dict) else None
        clean, report = validate_deep_candidate_shape(cand, pid, facts)
        if report.get("errors"):
            shape_report["rejected"].append({"problem_id": pid, "errors": report["errors"]})
            continue
        new_candidates.append(clean)
        shape_report["accepted"].append(pid)

    candidates, sel_report = select_deep_candidates(facts, state, new_candidates)
    merged_raw = merge_deep_candidates(evidence_notes, candidates, facts)
    (out / "notes.merged.raw.json").write_text(json.dumps(merged_raw, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    published = publish_report(
        facts,
        merged_raw,
        repo=repo,
        label=label,
        out_dir=out,
        export_dir=export_dir,
        model=model,
        no_publish=no_publish,
        token=token,
        repo_dir=repo_dir,
        timeline=verifier,
    )
    dec = {"day": day, "signature": run_signature(facts)}
    new_state = state
    if not no_publish:
        new_state = update_state_merged(
            state,
            facts,
            dec,
            candidates,
            merged_raw.get("meta") or {"stage": "merged"},
            now_s,
        )
        if state_out:
            save_state(state_out, new_state)
    elif state_out:
        save_state(state_out, state)

    merge_report = {
        "candidates_selected": len(candidates),
        "selection": sel_report,
        "shape": shape_report,
        "notes_meta": merged_raw.get("meta"),
        "validation": published["validation"],
        "issue": published["issue"],
        "export": published["export"],
        "no_publish": no_publish,
    }
    _write_json(out / "merge-report.json", merge_report)
    result = {
        "stage": "merged",
        "candidates": len(candidates),
        "selection": sel_report,
        "issue": published["issue"],
        "export": published["export"],
        "title": published["title"],
        "validation": published["validation"],
        "state_out": str(state_out) if state_out else None,
        "no_publish": no_publish,
    }
    return {**result, "state": new_state, "publish": published, "merge_report": merge_report}


# ---- guarded state commit --------------------------------------------------
_REMOTE_RE = re.compile(
    r"^(?:https?://(?:[^@/]+@)?github\.com/|git@github\.com:|ssh://git@github\.com/)"
    r"([^/]+)/([^/]+?)(?:\.git)?/?$"
)


def parse_github_remote(url: str) -> tuple[str, str]:
    m = _REMOTE_RE.fullmatch(str(url or "").strip())
    if not m:
        raise AutomationError(f"unsupported git remote URL: {url!r}")
    return m.group(1), m.group(2)


def assert_state_commit_remote(
    url: str,
    *,
    allowed_owner: str = DEFAULT_STATE_OWNER,
    allowed_repo: str | None = DEFAULT_STATE_REPO_NAME,
) -> tuple[str, str]:
    """Only the personal bot repo may receive state commits; sglang is never written."""
    owner, repo = parse_github_remote(url)
    if owner == "sgl-project" or repo == "sglang" or f"{owner}/{repo}" == "sgl-project/sglang":
        raise AutomationError(f"refusing state commit to upstream repo {owner}/{repo}")
    if owner != allowed_owner:
        raise AutomationError(f"refusing state commit to non-personal owner {owner!r} (allowed {allowed_owner!r})")
    if allowed_repo is not None and repo != allowed_repo:
        raise AutomationError(f"refusing state commit to repo {owner}/{repo}; only {allowed_owner}/{allowed_repo} is allowed")
    return owner, repo


def commit_state(
    state_path: str | Path,
    repo_dir: str | Path,
    *,
    dry_run: bool = False,
    allowed_owner: str = DEFAULT_STATE_OWNER,
    allowed_repo: str | None = DEFAULT_STATE_REPO_NAME,
    message: str = "chore: update NPU CI automation state [skip ci]",
) -> dict:
    """Commit only ``.ci-state/automation.json`` to the personal bot repo."""
    repo = Path(repo_dir)
    if not repo.is_dir():
        raise AutomationError(f"repo dir not found: {repo}")
    state = load_state(state_path)
    proc = subprocess.run(["git", "-C", str(repo), "config", "--get", "remote.origin.url"], capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        raise AutomationError("repo has no origin remote; refusing to commit state")
    assert_state_commit_remote(proc.stdout.strip(), allowed_owner=allowed_owner, allowed_repo=allowed_repo)

    target = repo / ".ci-state" / "automation.json"
    new_text = json.dumps(state, ensure_ascii=False, indent=2) + "\n"
    old_text = target.read_text(encoding="utf-8") if target.exists() else None
    if old_text == new_text:
        return {"committed": False, "reason": "state unchanged", "target": str(target)}
    if dry_run:
        return {"committed": False, "dry_run": True, "would_commit": True, "target": str(target)}
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(new_text, encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "add", "--", ".ci-state/automation.json"], check=True, capture_output=True, text=True)
    diff = subprocess.run(["git", "-C", str(repo), "diff", "--cached", "--quiet"], check=False, capture_output=True, text=True)
    if diff.returncode == 0:
        return {"committed": False, "reason": "no staged diff", "target": str(target)}
    commit = subprocess.run(["git", "-C", str(repo), "commit", "-m", message, "--", ".ci-state/automation.json"], capture_output=True, text=True)
    if commit.returncode != 0:
        raise AutomationError(f"state commit failed: {redact_secrets((commit.stdout or '') + (commit.stderr or ''))[-400:]}")
    push = subprocess.run(["git", "-C", str(repo), "push", "origin", "HEAD"], capture_output=True, text=True)
    if push.returncode != 0:
        raise AutomationError(f"state push failed: {redact_secrets((push.stdout or '') + (push.stderr or ''))[-400:]}")
    return {"committed": True, "target": str(target), "pushed": True}
