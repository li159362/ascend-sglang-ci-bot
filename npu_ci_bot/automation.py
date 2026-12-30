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
DEEP_STATE_SCHEMA_VERSION = "deep-state-v1"
DEEP_STATE_PATH = ".ci-state/deep.json"
DEFAULT_STATE_REPO = "li159362/ascend-sglang-ci-bot"
DEFAULT_STATE_OWNER = "li159362"
DEFAULT_STATE_REPO_NAME = "ascend-sglang-ci-bot"
DEEP_WORKFLOW_NAME = "npu-ci-ai-deep.yml"
# GitHub run statuses that mean a deep run is pending/running and must not be duplicated.
DEEP_ACTIVE_STATUSES = {"queued", "in_progress", "waiting", "requested", "pending"}

# State-day entry keys that are safe to persist.
_EMPTY_DAY: dict[str, Any] = {
    "last_checked_at": None,
    "last_checked_signature": None,
    "last_published_at": None,
    "last_published_signature": None,
    "last_evidence_at": None,
    "last_evidence_signature": None,
    "problem_signatures": {},
    "runs": [],
    "problems": [],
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


def empty_deep_state() -> dict:
    return {"schema_version": DEEP_STATE_SCHEMA_VERSION, "updated_at": None, "days": {}}


def _looks_like_day_mapping(data: dict) -> bool:
    return any(isinstance(k, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", k) for k in data)


def load_deep_state(path: str | Path) -> dict:
    """Load the separate deep-analysis state (``.ci-state/deep.json``).

    Accepts the canonical ``{schema_version, updated_at, days}`` form and the
    compact ``{YYYY-MM-DD: {problems: {...}}}`` form for convenience.
    """
    p = Path(path)
    if not p.exists():
        return empty_deep_state()
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except Exception as exc:
        raise AutomationError(f"deep state is not valid JSON: {p}: {exc}") from exc
    if not isinstance(data, dict):
        raise AutomationError(f"deep state must be an object: {p}")
    if "days" not in data and "schema_version" not in data and _looks_like_day_mapping(data):
        data = {"schema_version": DEEP_STATE_SCHEMA_VERSION, "updated_at": None, "days": data}
    if data.get("schema_version") != DEEP_STATE_SCHEMA_VERSION or not isinstance(data.get("days"), dict):
        raise AutomationError(f"unsupported deep state schema in {p}")
    return data


def save_deep_state(path: str | Path, state: dict) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(state, ensure_ascii=False, indent=2) + "\n"
    p.write_text(text, encoding="utf-8")


def _deep_problems(deep_state: dict | None, day: str) -> dict:
    days = (deep_state or {}).get("days") if isinstance(deep_state, dict) else {}
    entry = (days or {}).get(day) if isinstance(days, dict) else {}
    probs = entry.get("problems") if isinstance(entry, dict) else {}
    return probs if isinstance(probs, dict) else {}


def deep_state_report(facts: dict, deep_state: dict | None) -> dict:
    """Classify each current problem's deep state: done / failed / stale / missing."""
    day = day_from_facts(facts)
    psigs = problem_signatures(facts)
    probs = _deep_problems(deep_state, day)
    report: dict[str, list[str]] = {"done": [], "failed": [], "stale": [], "missing": []}
    for p in facts.get("problems") or []:
        pid = p["id"]
        item = probs.get(pid)
        if not isinstance(item, dict):
            report["missing"].append(pid)
            continue
        cands = [
            c
            for c in (item.get("candidates") or [])
            if isinstance(c, dict) and (c.get("problem_id") in (None, pid))
        ]
        if item.get("status") == "done" and item.get("signature") == psigs.get(pid) and cands:
            report["done"].append(pid)
        elif item.get("status") == "failed":
            report["failed"].append(pid)
        else:
            report["stale"].append(pid)
    return report


def done_deep_candidates(facts: dict, deep_state: dict | None) -> tuple[list[dict], dict]:
    """Return deep candidates whose stored signature matches the current problem facts."""
    report = deep_state_report(facts, deep_state)
    probs = _deep_problems(deep_state, day_from_facts(facts))
    selected: list[dict] = []
    for pid in report["done"]:
        item = probs.get(pid) or {}
        for cand in item.get("candidates") or []:
            if isinstance(cand, dict) and cand.get("problem_id") in (None, pid):
                selected.append(copy.deepcopy(cand))
    return selected, report


def update_deep_state(
    existing: dict | None,
    day: str,
    updates: dict[str, dict],
    *,
    run_id: str | None = None,
    now: Any = None,
) -> dict:
    """Update only ``days[day].problems[*]`` in the deep state; preserve everything else."""
    out = copy.deepcopy(existing) if isinstance(existing, dict) else empty_deep_state()
    out["schema_version"] = DEEP_STATE_SCHEMA_VERSION
    now_s = _iso(now)
    out["updated_at"] = now_s
    days = out.setdefault("days", {})
    entry = days.setdefault(day, {})
    problems = entry.setdefault("problems", {})
    for pid, patch in updates.items():
        item = dict(problems.get(pid) or {})
        item.update(copy.deepcopy(patch))
        if run_id is not None:
            item["run_id"] = str(run_id)
        item.setdefault("completed_at", now_s)
        problems[pid] = item
    return out


def select_deep_candidates_for_merge(
    facts: dict,
    deep_state: dict | None,
    new_candidates: list[dict],
    *,
    prepared_signatures: dict[str, str] | None = None,
) -> tuple[list[dict], dict]:
    """Combine fresh deep candidates with prior done candidates for the latest facts.

    A fresh candidate is used only when its problem still exists and its prepared
    problem signature equals the latest signature (facts may have changed while
    deep analysis was running).  Otherwise the previous done candidate is kept
    only if it matches the latest signature.
    """
    latest = problem_signatures(facts)
    pids = [p["id"] for p in facts.get("problems") or []]
    new_by_pid: dict[str, list[dict]] = {}
    stale_new: list[str] = []
    rejected: list[dict] = []
    for cand in new_candidates or []:
        if not isinstance(cand, dict):
            rejected.append({"reason": "candidate is not an object"})
            continue
        pid = cand.get("problem_id")
        if pid not in latest:
            rejected.append({"problem_id": pid, "reason": "problem no longer in fresh facts"})
            continue
        if prepared_signatures is not None and prepared_signatures.get(pid) != latest.get(pid):
            stale_new.append(pid)
            continue
        new_by_pid.setdefault(pid, []).append(cand)

    existing, state_report = done_deep_candidates(facts, deep_state)
    existing_by_pid: dict[str, list[dict]] = {}
    for cand in existing:
        existing_by_pid.setdefault(cand.get("problem_id"), []).append(cand)

    selected: list[dict] = []
    report: dict[str, Any] = {
        "new": [],
        "state": [],
        "stale_new": sorted(set(stale_new)),
        "failed": state_report["failed"],
        "stale": state_report["stale"],
        "missing": state_report["missing"],
        "rejected": rejected,
    }
    for pid in pids:
        if new_by_pid.get(pid):
            selected.extend(new_by_pid[pid])
            report["new"].append(pid)
        elif existing_by_pid.get(pid):
            selected.extend(existing_by_pid[pid])
            report["state"].append(pid)
        elif pid in stale_new and pid not in report["stale"]:
            report["stale"].append(pid)
    return selected, report


def decide(state: dict, facts: dict, day: str, *, deep_state: dict | None = None, now: Any = None, force: bool = False) -> dict:
    """Decide whether fast should run and which problems still need deep analysis.

    Deep state is read from the separate ``.ci-state/deep.json``; fast state never
    stores deep candidates.  Deep dispatch is only requested for a changed fast
    report and problems without a done candidate matching their current signature.
    """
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

    deep_rep = deep_state_report(facts, deep_state or empty_deep_state())
    existing_deep = list(deep_rep["done"])
    if changed:
        done_set = set(existing_deep)
        deep_needed = [pid for pid in pids if forced or pid not in done_set]
    else:
        deep_needed = []
    dispatch_deep = bool(changed and deep_needed)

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
        "deep_problems": list(deep_needed),
        "existing_deep": existing_deep,
        "deep_state_report": deep_rep,
        "dispatch_deep": dispatch_deep,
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
    # Fast state never stores deep candidates (they live in deep.json).
    for legacy_key in ("deep", "merge_pending", "last_merged_at"):
        entry.pop(legacy_key, None)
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
        "deep_needed": list(decision.get("deep_needed") or []),
        "dispatch_deep": bool(decision.get("dispatch_deep")),
        "reason": decision.get("reason"),
    }
    return out


def prepare_from_facts(
    state: dict,
    facts: dict,
    day: str,
    *,
    deep_state: dict | None = None,
    now: Any = None,
    force: bool = False,
) -> tuple[dict, dict]:
    decision = decide(state, facts, day, deep_state=deep_state, now=now, force=force)
    prepared = update_state_prepared(state, facts, decision, now)
    return decision, prepared


def update_state_evidence(
    state: dict,
    facts: dict,
    decision: dict,
    notes_meta: dict,
    now: Any = None,
    *,
    candidates_used: list[dict] | None = None,
) -> dict:
    """Mark a fast evidence publish as done; fast never waits for deep/merge."""
    out = copy.deepcopy(state) if isinstance(state, dict) else empty_state()
    out["schema_version"] = STATE_SCHEMA_VERSION
    now_s = _iso(now)
    out["updated_at"] = now_s
    day = decision.get("day") or day_from_facts(facts)
    entry = _day_entry(out, day)
    sig = decision.get("signature") or run_signature(facts)
    entry.pop("deep", None)
    entry.pop("merge_pending", None)
    used: list[str] = []
    for item in candidates_used or []:
        pid = item.get("problem_id") if isinstance(item, dict) else item
        if pid and pid not in used:
            used.append(str(pid))
    entry["last_evidence_at"] = now_s
    entry["last_evidence_signature"] = sig
    entry["evidence_meta"] = copy.deepcopy(notes_meta or {})
    entry["deep_candidates_used"] = used
    entry["last_published_at"] = now_s
    entry["last_published_signature"] = sig
    entry["publish_stage"] = "fast"
    entry["pending"] = None
    return out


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
        "deep_problems": ",".join(decision.get("deep_problems") or decision.get("deep_needed") or []),
        "dispatch_deep": bool(decision.get("dispatch_deep")),
        "deep_matrix": decision.get("deep_matrix") or {"include": []},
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
    deep_state_path: str | Path = DEEP_STATE_PATH,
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
    """Collect both workflows' day runs, detect change, update fast state/facts only.

    Reads the separate deep state (``deep.json``) only for deep_needed/dispatch
    decisions; never writes it.
    """
    now_s = _iso(now)
    day_s = day or beijing_day(now_s)
    state = load_state(state_path)
    deep_state = load_deep_state(deep_state_path)
    run_items: list[tuple[WorkflowConfig, dict]] = []
    for wf in cfg.workflows:
        for r in runs_in_day(gh, wf, day_s, include_in_progress=True):
            run_items.append((wf, r))

    if not run_items:
        facts = {"day": day_s, "runs": [], "problems": [], "jobs": [], "workflows": [], "partial": False, "in_progress_runs": []}
        decision, prepared = prepare_from_facts(state, facts, day_s, deep_state=deep_state, now=now_s, force=force)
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
    decision, prepared = prepare_from_facts(state, facts, day_s, deep_state=deep_state, now=now_s, force=force)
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
    deep_state: dict | None = None,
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
    """Fast pass: evidence-only notes + already-done deep candidates, publish, state.

    Fast never waits for deep computation.  Completed deep candidates matching the
    current problem signatures in the separate deep state are merged into the
    evidence notes before rendering/exporting, so fast updates never drop prior
    deep findings.  Fast state records only the publication; it never stores deep
    candidates or writes ``deep.json``.
    """
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    now_s = _iso(now)
    day = facts.get("day") or day_from_facts(facts)
    verifier = timeline or _timeline_verifier(repo_dir, token)

    deep_candidates, deep_report = done_deep_candidates(facts, deep_state or empty_deep_state())
    deep_used_pids = sorted(
        {c.get("problem_id") for c in deep_candidates if isinstance(c, dict) and c.get("problem_id")}
    )

    notes, gen_meta = _evidence_notes(
        facts,
        out,
        model=model,
        opencode_cmd=opencode_cmd,
        timeout=timeout,
        timeline=verifier,
    )
    if deep_candidates:
        notes = merge_deep_candidates(notes, deep_candidates, facts)
    report_model = model if (gen_meta.get("generated") or deep_candidates) else None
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
    entry = ((state or {}).get("days") or {}).get(day) or {}
    pending = entry.get("pending") if isinstance(entry.get("pending"), dict) else {}
    dec = {
        "day": day,
        "signature": sig,
        "deep_needed": list((decision or {}).get("deep_needed") or pending.get("deep_needed") or []),
    }
    notes_meta = notes.get("meta") if isinstance(notes.get("meta"), dict) else {}
    meta_for_state = {
        "stage": notes_meta.get("stage") or "evidence",
        "mode": notes_meta.get("mode"),
        "evidence_mode": notes_meta.get("evidence_mode"),
        "fallback": gen_meta.get("fallback"),
        "deep_candidates_used": deep_used_pids,
    }
    new_state = state
    if not no_publish:
        new_state = update_state_evidence(
            state,
            facts,
            dec,
            meta_for_state,
            now_s,
            candidates_used=deep_candidates,
        )
        if state_out:
            save_state(state_out, new_state)
    elif state_out:
        save_state(state_out, state)

    result = {
        "stage": "fast",
        "generated": gen_meta.get("generated"),
        "fallback": gen_meta.get("fallback"),
        "fallback_reason": gen_meta.get("reason"),
        "deep_candidates_used": deep_used_pids,
        "deep_state_report": deep_report,
        "issue": published["issue"],
        "export": published["export"],
        "title": published["title"],
        "validation": published["validation"],
        "state_out": str(state_out) if state_out else None,
        "no_publish": no_publish,
    }
    _write_json(out / "evidence-result.json", result)
    return {**result, "state": new_state, "publish": published, "notes": notes}


# ---- deep workflow: fresh facts + evidence at merge, separate deep state ----
def _parse_problem_csv(problems: Any) -> list[str] | None:
    if problems is None:
        return None
    if isinstance(problems, (list, tuple, set)):
        raw = list(problems)
    else:
        raw = str(problems).split(",")
    out: list[str] = []
    for item in raw:
        s = str(item).strip()
        if s and s not in out:
            out.append(s)
    return out


def _collect_day_facts(
    cfg: ScopeConfig,
    gh: GitHub,
    day: str,
    *,
    history_runs: int = 6,
    max_history_logs: int = 12,
) -> tuple[dict | None, list[tuple[WorkflowConfig, dict]]]:
    run_items: list[tuple[WorkflowConfig, dict]] = []
    for wf in cfg.workflows:
        for r in runs_in_day(gh, wf, day, include_in_progress=True):
            run_items.append((wf, r))
    if not run_items:
        return None, []
    facts = build_day(
        cfg,
        gh,
        day,
        history_runs=history_runs,
        max_history_logs=max_history_logs,
        workflows=list(cfg.workflows),
        include_in_progress=True,
    )
    facts["day"] = day
    return facts, run_items


def deep_prepare_automation(
    cfg: ScopeConfig,
    gh: GitHub,
    *,
    day: str | None = None,
    problems: Any = None,
    facts_out: str | Path | None = None,
    requested_out: str | Path | None = None,
    github_output: str | Path | None = None,
    now: Any = None,
    history_runs: int = 6,
    max_history_logs: int = 12,
) -> dict:
    """Deep workflow prepare: fresh day facts + requested problems/signatures.

    Does not read or write fast/deep state; deep workflow computes an independent
    selection of problems (all by default, or the optional ``problems`` CSV).
    """
    now_s = _iso(now)
    day_s = day or beijing_day(now_s)
    facts, run_items = _collect_day_facts(
        cfg, gh, day_s, history_runs=history_runs, max_history_logs=max_history_logs
    )
    has_runs = bool(run_items)
    if facts is None:
        facts = {
            "day": day_s,
            "runs": [],
            "problems": [],
            "jobs": [],
            "workflows": [],
            "partial": False,
            "in_progress_runs": [],
        }
    current = [p["id"] for p in facts.get("problems") or []]
    psigs = problem_signatures(facts)
    wanted = _parse_problem_csv(problems)
    unknown: list[str] = []
    requested: list[str]
    if wanted is None:
        requested = list(current)
    else:
        known = set(current)
        requested = [pid for pid in wanted if pid in known]
        unknown = [pid for pid in wanted if pid not in known]
        # preserve current facts order
        requested = [pid for pid in current if pid in set(requested)]
    requested_sigs = {pid: psigs[pid] for pid in requested}
    _write_json(facts_out, facts)
    request_info = {
        "day": day_s,
        "problems": requested,
        "problem_signatures": psigs,
        "requested_signatures": requested_sigs,
        "unknown_problems": unknown,
        "has_runs": has_runs,
    }
    _write_json(requested_out, request_info)
    deep_needed = bool(has_runs and requested)
    matrix = _deep_matrix(requested) if deep_needed else {"include": [{"problem_id": "_none"}]}
    outputs = {
        "day": day_s,
        "has_runs": has_runs,
        "deep_needed": deep_needed,
        "deep_matrix": matrix,
        "requested_problems": ",".join(requested),
        "problem_count": len(requested),
        "unknown_problems": ",".join(unknown),
    }
    _write_github_output(github_output, outputs)
    return {
        "day": day_s,
        "has_runs": has_runs,
        "problems": requested,
        "problem_signatures": psigs,
        "requested_signatures": requested_sigs,
        "unknown_problems": unknown,
        "deep_needed": deep_needed,
        "deep_matrix": matrix,
        "facts_out": str(facts_out) if facts_out else None,
        "requested_out": str(requested_out) if requested_out else None,
    }


def deep_baseline_automation(
    facts: dict,
    out_dir: str | Path,
    *,
    model: str = DEFAULT_MODEL,
    opencode_cmd: Any = "opencode",
    timeout: int | None = 900,
    token: str | None = None,
    repo_dir: str | Path | None = None,
    timeline: TimelineVerifier | None = None,
) -> dict:
    """Deep workflow baseline: evidence-only notes on prepared facts (no publish/state)."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    verifier = timeline or _timeline_verifier(repo_dir, token)
    notes, gen_meta = _evidence_notes(
        facts,
        out,
        model=model,
        opencode_cmd=opencode_cmd,
        timeout=timeout,
        timeline=verifier,
    )
    (out / "notes.baseline.json").write_text(
        json.dumps(notes, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    result = {
        "stage": "baseline",
        "generated": gen_meta.get("generated"),
        "fallback": gen_meta.get("fallback"),
        "fallback_reason": gen_meta.get("reason"),
    }
    _write_json(out / "baseline-result.json", result)
    return {**result, "notes": notes}


def _deep_failure_markers(deep_dir: str | Path | None) -> dict[str, str]:
    out: dict[str, str] = {}
    if not deep_dir:
        return out
    p = Path(deep_dir)
    if not p.is_dir():
        return out
    for f in p.rglob("*.failed.json"):
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            continue
        if not isinstance(data, dict):
            continue
        pid = data.get("problem_id")
        if not pid:
            stem = f.name.replace(".failed.json", "")
            pid = stem.split("deep-", 1)[-1] if stem.startswith("deep-") else stem
        out[str(pid)] = str(redact_secrets(str(data.get("error") or "deep job failed or timed out")))[:300]
    return out


def deep_merge_automation(
    cfg: ScopeConfig,
    gh: GitHub,
    *,
    day: str | None = None,
    deep_state_path: str | Path = DEEP_STATE_PATH,
    state_out: str | Path | None = None,
    prepared_path: str | Path | None = None,
    prepared: dict | None = None,
    requested_problems: Any = None,
    deep_dir: str | Path | None = None,
    out_dir: str | Path,
    model: str = DEFAULT_MODEL,
    opencode_cmd: Any = "opencode",
    timeout: int | None = 900,
    token: str | None = None,
    repo_dir: str | Path | None = None,
    now: Any = None,
    run_id: str | None = None,
    timeline: TimelineVerifier | None = None,
    history_runs: int = 6,
    max_history_logs: int = 12,
) -> dict:
    """Deep merge: recompute FRESH day facts + evidence, merge candidates, gate, state.

    Writes only the separate deep state artifact (never fast state), fresh facts,
    merged raw/clean notes, validation and merge report.  Publishing is a separate
    short job after the deep state commit, so the deep workflow's final publish
    always includes the latest facts/evidence and the committed deep candidates.
    """
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    now_s = _iso(now)
    day_s = day or beijing_day(now_s)
    existing_deep = load_deep_state(deep_state_path)
    prep: dict = {}
    if prepared_path:
        prep = json.loads(Path(prepared_path).read_text(encoding="utf-8"))
    if isinstance(prepared, dict):
        prep = {**prep, **prepared}
    requested_in = requested_problems if requested_problems is not None else prep.get("problems")
    requested = _parse_problem_csv(requested_in) or []
    prepared_sigs = prep.get("requested_signatures") or prep.get("problem_signatures") or {}
    run_id_s = str(run_id or os.environ.get("GITHUB_RUN_ID") or "") or None
    verifier = timeline or _timeline_verifier(repo_dir, token)

    facts, run_items = _collect_day_facts(
        cfg, gh, day_s, history_runs=history_runs, max_history_logs=max_history_logs
    )
    if facts is None:
        raise AutomationError(f"no runs found for {day_s}; cannot merge deep analysis")
    _write_json(out / "fresh-facts.json", facts)
    fresh_psigs = problem_signatures(facts)
    latest_pids = [p["id"] for p in facts.get("problems") or []]

    # Recompute fresh evidence at merge time so results include the latest fast changes.
    fresh_notes, gen_meta = _evidence_notes(
        facts,
        out / "fresh-evidence",
        model=model,
        opencode_cmd=opencode_cmd,
        timeout=timeout,
        timeline=verifier,
    )
    _write_json(out / "evidence.fresh.raw.json", fresh_notes)

    raw_new = load_deep_candidates(deep_dir) if deep_dir else []
    shape_ok: list[dict] = []
    shape_report: dict[str, Any] = {"accepted": [], "rejected": []}
    for cand in raw_new:
        pid = cand.get("problem_id") if isinstance(cand, dict) else None
        clean, report = validate_deep_candidate_shape(cand, pid, facts)
        if report.get("errors"):
            shape_report["rejected"].append({"problem_id": pid, "errors": report["errors"]})
            continue
        shape_ok.append(clean)
        shape_report["accepted"].append(pid)

    candidates_used, sel_report = select_deep_candidates_for_merge(
        facts,
        existing_deep,
        shape_ok,
        prepared_signatures=prepared_sigs or None,
    )
    by_pid: dict[str, list[dict]] = {}
    for cand in candidates_used:
        if isinstance(cand, dict) and cand.get("problem_id"):
            by_pid.setdefault(cand["problem_id"], []).append(cand)
    failures = _deep_failure_markers(deep_dir)

    updates: dict[str, dict] = {}
    for pid in requested:
        prepared_sig = (prep.get("requested_signatures") or prep.get("problem_signatures") or {}).get(pid)
        if pid not in latest_pids:
            updates[pid] = {
                "signature": prepared_sig,
                "status": "failed",
                "candidates": [],
                "error": "problem not present in fresh facts",
                "completed_at": now_s,
            }
            continue
        cands = by_pid.get(pid) or []
        if cands:
            updates[pid] = {
                "signature": fresh_psigs[pid],
                "status": "done",
                "candidates": copy.deepcopy(cands),
                "error": None,
                "completed_at": now_s,
            }
        else:
            if pid in sel_report.get("stale_new", []):
                error = "deep candidate was prepared for an older problem signature; facts changed while deep ran"
            elif pid in failures:
                error = failures[pid]
            else:
                error = "deep analysis failed/timed out or produced no valid candidate"
            updates[pid] = {
                "signature": fresh_psigs[pid],
                "status": "failed",
                "candidates": [],
                "error": error,
                "completed_at": now_s,
            }

    new_deep_state = update_deep_state(
        existing_deep, day_s, updates, run_id=run_id_s, now=now_s
    )
    deep_state_out = state_out or (out / "deep-state.json")
    save_deep_state(deep_state_out, new_deep_state)

    merged_raw = merge_deep_candidates(fresh_notes, candidates_used, facts)
    (out / "notes.merged.raw.json").write_text(
        json.dumps(merged_raw, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    clean, validation = validate_notes(merged_raw, facts, timeline=verifier)
    (out / "validation.json").write_text(
        json.dumps(validation, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    (out / "notes.merged.json").write_text(
        json.dumps(clean, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    merge_report = {
        "stage": "deep-merge",
        "day": day_s,
        "run_id": run_id_s,
        "requested": requested,
        "prepared_signatures": prep.get("requested_signatures") or {},
        "fresh_problem_signatures": fresh_psigs,
        "fresh_runs": len(run_items),
        "generated": gen_meta.get("generated"),
        "fallback": gen_meta.get("fallback"),
        "fallback_reason": gen_meta.get("reason"),
        "shape": shape_report,
        "selection": sel_report,
        "candidates_used": [
            {"problem_id": c.get("problem_id"), "prs": sorted(
                {s.get("pr") for s in (c.get("suspects") or []) if isinstance(s, dict) and s.get("pr") is not None}
                | {f.get("pr") for f in (c.get("fixes") or []) if isinstance(f, dict) and f.get("pr") is not None}
            )}
            for c in candidates_used
        ],
        "deep_state_updates": {
            pid: {
                "status": entry.get("status"),
                "signature": entry.get("signature"),
                "error": entry.get("error"),
                "candidates": len(entry.get("candidates") or []),
            }
            for pid, entry in updates.items()
        },
        "validation": validation,
        "notes_meta": merged_raw.get("meta"),
        "fresh_facts": str(out / "fresh-facts.json"),
        "notes_path": str(out / "notes.merged.raw.json"),
    }
    _write_json(out / "merge-report.json", merge_report)
    result = {
        "stage": "deep-merge",
        "day": day_s,
        "run_id": run_id_s,
        "requested": requested,
        "candidates_used": len(candidates_used),
        "selection": sel_report,
        "deep_state_updates": merge_report["deep_state_updates"],
        "state_out": str(deep_state_out),
        "fresh_facts": str(out / "fresh-facts.json"),
        "notes_path": str(out / "notes.merged.raw.json"),
        "validation": validation,
        "fallback": gen_meta.get("fallback"),
    }
    return {**result, "deep_state": new_deep_state, "merged_raw": merged_raw, "clean": clean, "merge_report": merge_report}


# ---- deep dispatch (fast -> deep workflow; guarded personal repo only) ----
def deep_needed_now(facts: dict, deep_state: dict | None = None, *, force: bool = False) -> list[str]:
    """Problems that still need deep work right now (latest deep state)."""
    pids = [p["id"] for p in facts.get("problems") or []]
    if force:
        return list(pids)
    done = set(deep_state_report(facts, deep_state or empty_deep_state())["done"])
    return [pid for pid in pids if pid not in done]


def assert_dispatch_repo(repo: str = DEFAULT_STATE_REPO) -> str:
    """Only the personal bot repo may receive a deep-workflow dispatch."""
    if repo == "sgl-project/sglang" or repo.startswith("sgl-project/") or repo != DEFAULT_STATE_REPO:
        raise AutomationError(f"refusing to dispatch deep workflow outside {DEFAULT_STATE_REPO}: {repo!r}")
    return repo


def _run_gh(cmd: list[str], env: dict[str, str] | None = None, runner: Any = None):
    if runner is not None:
        return runner(cmd, env)
    return subprocess.run(cmd, capture_output=True, text=True, env=env, check=False)


def active_deep_runs(
    *,
    repo: str = DEFAULT_STATE_REPO,
    workflow: str = DEEP_WORKFLOW_NAME,
    runner: Any = None,
    env: dict[str, str] | None = None,
    limit: int = 20,
) -> list[dict]:
    """Return queued/in-progress deep workflow runs (read-only ``gh run list``)."""
    assert_dispatch_repo(repo)
    cmd = [
        "gh",
        "run",
        "list",
        "--workflow",
        workflow,
        "--repo",
        repo,
        "--limit",
        str(int(limit)),
        "--json",
        "databaseId,status,conclusion,createdAt,displayTitle,url",
    ]
    proc = _run_gh(cmd, env=env, runner=runner)
    if proc.returncode != 0:
        raise AutomationError(
            "gh run list failed: " + str(redact_secrets((proc.stderr or proc.stdout or "").strip()))[-400:]
        )
    try:
        runs = json.loads(proc.stdout or "[]")
    except Exception as exc:
        raise AutomationError(f"gh run list returned invalid JSON: {exc}") from exc
    if not isinstance(runs, list):
        raise AutomationError("gh run list did not return a JSON list")
    return [r for r in runs if isinstance(r, dict) and str(r.get("status") or "").lower() in DEEP_ACTIVE_STATUSES]


def dispatch_deep_workflow(
    *,
    day: str | None = None,
    problems: Any = None,
    repo: str = DEFAULT_STATE_REPO,
    workflow: str = DEEP_WORKFLOW_NAME,
    ref: str = "main",
    runner: Any = None,
    env: dict[str, str] | None = None,
    dry_run: bool = False,
    active: list[dict] | None = None,
    facts: dict | None = None,
    decision: dict | None = None,
    deep_state: dict | None = None,
) -> dict:
    """Dispatch the deep workflow only when no deep run is queued/in_progress.

    If ``facts`` is supplied, the needed set is re-evaluated against the latest
    ``deep_state`` at dispatch time (so a deep run that finished between fast
    prepare and dispatch is not duplicated).  Uses
    ``gh run list --workflow npu-ci-ai-deep.yml`` and
    ``gh workflow run npu-ci-ai-deep.yml`` against the personal bot repo only.
    """
    assert_dispatch_repo(repo)
    day_s = day or beijing_day()
    plist = _parse_problem_csv(problems) or []
    if facts is not None:
        force = bool(isinstance(decision, dict) and decision.get("reason") == "forced")
        needed = deep_needed_now(facts, deep_state, force=force)
        if plist:
            allowed = set(needed)
            plist = [pid for pid in plist if pid in allowed]
        else:
            plist = needed
        if not plist:
            return {
                "dispatched": False,
                "reason": "no deep problem still needed at dispatch time",
                "day": day_s,
                "problems": [],
                "workflow": workflow,
                "repo": repo,
            }
    if active is None:
        active = active_deep_runs(repo=repo, workflow=workflow, runner=runner, env=env)
    if active:
        return {
            "dispatched": False,
            "reason": "active deep run already queued/in_progress",
            "active": active,
            "day": day_s,
            "problems": plist,
            "workflow": workflow,
            "repo": repo,
        }
    cmd = ["gh", "workflow", "run", workflow, "--repo", repo, "--ref", ref]
    if day_s:
        cmd += ["-f", f"day={day_s}"]
    if plist:
        cmd += ["-f", f"problems={','.join(plist)}"]
    if dry_run:
        return {
            "dispatched": False,
            "dry_run": True,
            "would_dispatch": True,
            "command": cmd,
            "day": day_s,
            "problems": plist,
            "workflow": workflow,
            "repo": repo,
        }
    proc = _run_gh(cmd, env=env, runner=runner)
    if proc.returncode != 0:
        raise AutomationError(
            "gh workflow run failed: " + str(redact_secrets((proc.stderr or proc.stdout or "").strip()))[-400:]
        )
    return {
        "dispatched": True,
        "command": cmd,
        "day": day_s,
        "problems": plist,
        "workflow": workflow,
        "repo": repo,
        "stdout": str(redact_secrets((proc.stdout or "").strip()))[:400],
    }


# ---- guarded state commit (fast/deep state files only) ----------------------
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


def _state_commit_spec(kind: str) -> tuple[str, Any, str]:
    k = (kind or "fast").lower()
    if k == "deep":
        return DEEP_STATE_PATH, load_deep_state, "chore: update NPU CI deep analysis state [skip ci]"
    if k in ("fast", "automation"):
        return STATE_PATH, load_state, "chore: update NPU CI automation state [skip ci]"
    raise AutomationError(f"unknown state kind {kind!r}; expected fast or deep")


def commit_state(
    state_path: str | Path,
    repo_dir: str | Path,
    *,
    kind: str = "fast",
    dry_run: bool = False,
    allowed_owner: str = DEFAULT_STATE_OWNER,
    allowed_repo: str | None = DEFAULT_STATE_REPO_NAME,
    message: str | None = None,
    runner: Any = None,
) -> dict:
    """Commit only the fast or deep state file to the personal bot repo (guarded).

    Fast and deep touch disjoint files (``.ci-state/automation.json`` vs
    ``.ci-state/deep.json``).  If a push races with the other workflow's state
    commit, the helper rebases/retries once so disjoint state commits do not lose
    each other; neither workflow holds a lock while deep analysis runs.
    """
    target_rel, loader, default_message = _state_commit_spec(kind)
    repo = Path(repo_dir)
    if not repo.is_dir():
        raise AutomationError(f"repo dir not found: {repo}")
    state = loader(state_path)

    def git(args: list[str]):
        cmd = ["git", "-C", str(repo), *args]
        if runner is not None:
            return runner(cmd, None)
        return subprocess.run(cmd, capture_output=True, text=True, check=False)

    proc = git(["config", "--get", "remote.origin.url"])
    if proc.returncode != 0:
        raise AutomationError("repo has no origin remote; refusing to commit state")
    assert_state_commit_remote(proc.stdout.strip(), allowed_owner=allowed_owner, allowed_repo=allowed_repo)

    target = repo / target_rel
    new_text = json.dumps(state, ensure_ascii=False, indent=2) + "\n"
    old_text = target.read_text(encoding="utf-8") if target.exists() else None
    if old_text == new_text:
        return {"committed": False, "reason": "state unchanged", "target": str(target), "kind": kind}
    if dry_run:
        return {"committed": False, "dry_run": True, "would_commit": True, "target": str(target), "kind": kind}
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(new_text, encoding="utf-8")
    add = git(["add", "--", target_rel])
    if add.returncode != 0:
        raise AutomationError("state add failed: " + str(redact_secrets((add.stderr or add.stdout or "").strip()))[-300:])
    diff = git(["diff", "--cached", "--quiet", "--", target_rel])
    if diff.returncode == 0:
        return {"committed": False, "reason": "no staged diff", "target": str(target), "kind": kind}
    commit = git(["commit", "-m", message or default_message, "--", target_rel])
    if commit.returncode != 0:
        raise AutomationError(f"state commit failed: {redact_secrets((commit.stdout or '') + (commit.stderr or ''))[-400:]}")

    branch_proc = git(["rev-parse", "--abbrev-ref", "HEAD"])
    branch = (branch_proc.stdout or "").strip() or "main"
    if branch == "HEAD":
        branch = "main"
    push = git(["push", "origin", "HEAD"])
    retried = False
    if push.returncode != 0:
        retried = True
        pull = git(["pull", "--rebase", "--autostash", "origin", branch])
        if pull.returncode != 0:
            raise AutomationError(
                "state rebase before push failed: "
                + str(redact_secrets((pull.stdout or '') + (pull.stderr or ''))[-400:])
            )
        push = git(["push", "origin", "HEAD"])
    if push.returncode != 0:
        raise AutomationError(f"state push failed: {redact_secrets((push.stdout or '') + (push.stderr or ''))[-400:]}")
    return {"committed": True, "target": str(target), "pushed": True, "kind": kind, "retried": retried}


def commit_exports(
    export_dir: str | Path,
    repo_dir: str | Path,
    *,
    dry_run: bool = False,
    allowed_owner: str = DEFAULT_STATE_OWNER,
    allowed_repo: str | None = DEFAULT_STATE_REPO_NAME,
    message: str = "chore: update AI report exports",
    runner: Any = None,
) -> dict:
    """Copy exported AI reports to ``phase3/export`` and commit/push (guarded).

    The dashboard deploy workflow reads these public files from the personal
    bot repo so fast/deep reports reach the live site without a dashboard token.
    Only ``phase3/export/ai-report-*.json`` + ``index.json`` are touched; any
    other repo (including sglang) is refused.
    """
    from .publish import write_report_index

    source = Path(export_dir)
    if not source.is_dir():
        raise AutomationError(f"export dir not found: {source}")
    reports = sorted(source.glob("ai-report-*.json"))
    if not reports:
        raise AutomationError(f"no ai-report-*.json in {source}")
    repo = Path(repo_dir)
    if not repo.is_dir():
        raise AutomationError(f"repo dir not found: {repo}")

    def git(args: list[str]):
        cmd = ["git", "-C", str(repo), *args]
        if runner is not None:
            return runner(cmd, None)
        return subprocess.run(cmd, capture_output=True, text=True, check=False)

    proc = git(["config", "--get", "remote.origin.url"])
    if proc.returncode != 0:
        raise AutomationError("repo has no origin remote; refusing to commit exports")
    assert_state_commit_remote(proc.stdout.strip(), allowed_owner=allowed_owner, allowed_repo=allowed_repo)

    target = repo / "phase3" / "export"
    target.mkdir(parents=True, exist_ok=True)
    written: list[str] = []
    for rp in reports:
        try:
            data = json.loads(rp.read_text(encoding="utf-8"))
        except Exception as exc:
            raise AutomationError(f"invalid export JSON {rp.name}: {exc}") from exc
        if not isinstance(data, dict) or data.get("schema_version") != "ai-report-v1" or not data.get("date"):
            raise AutomationError(f"invalid AI report {rp.name}")
        dst = target / rp.name
        dst.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        written.append(rp.name)
    write_report_index(target)
    if dry_run:
        return {"committed": False, "dry_run": True, "would_commit": True, "target": str(target), "files": written}
    add = git(["add", "--", "phase3/export"])
    if add.returncode != 0:
        raise AutomationError("export add failed: " + str(redact_secrets((add.stderr or add.stdout or "").strip()))[-300:])
    diff = git(["diff", "--cached", "--quiet", "--", "phase3/export"])
    if diff.returncode == 0:
        return {"committed": False, "reason": "exports unchanged", "target": str(target), "files": written}
    commit = git(["commit", "-m", message, "--", "phase3/export"])
    if commit.returncode != 0:
        raise AutomationError("export commit failed: " + str(redact_secrets((commit.stdout or "") + (commit.stderr or ""))[-400:]))
    branch_proc = git(["rev-parse", "--abbrev-ref", "HEAD"])
    branch = (branch_proc.stdout or "").strip() or "main"
    if branch == "HEAD":
        branch = "main"
    push = git(["push", "origin", "HEAD"])
    retried = False
    if push.returncode != 0:
        retried = True
        pull = git(["pull", "--rebase", "--autostash", "origin", branch])
        if pull.returncode != 0:
            raise AutomationError("export rebase before push failed: " + str(redact_secrets((pull.stdout or "") + (pull.stderr or ""))[-400:]))
        push = git(["push", "origin", "HEAD"])
    if push.returncode != 0:
        raise AutomationError("export push failed: " + str(redact_secrets((push.stdout or "") + (push.stderr or ""))[-400:]))
    return {"committed": True, "target": str(target), "files": written, "pushed": True, "retried": retried}
