"""Phase 2 dry-run: facts -> evidence context -> OpenCode notes -> code validation -> issue Markdown.

No GitHub writes: this module only reads local facts JSON, invokes the agent
locally, validates its JSON, and renders a local draft issue. Publishing is a
later phase.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from .opencode_runtime import (
    DEFAULT_MODEL,
    build_opencode_env,
    redact_secrets,
    require_volc_env,
    write_opencode_config,
)
from .timeline import verify_suspect_timeline

REPORT_TZ = timezone(timedelta(hours=8))
CONFIDENCE = ("FACT", "HIGH", "MEDIUM", "LOW", "SPECULATION")
CONF_RANK = {c: i for i, c in enumerate(CONFIDENCE)}  # FACT highest? keep order for downgrade
GITHUB_URL_RE = re.compile(r"https://github\.com/\S+")
PRIORITY_RE = re.compile(r"\b(?:P0|P1|P2|Critical|High Priority|urgent|URGENT)\b")
ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")


def _clean(text: Any, limit: int = 2000) -> str:
    s = str(text or "")
    s = s.replace("\r", " ").replace("\n", " ").strip()
    return s[:limit]


def local_time(value: str | None, fmt: str = "%Y-%m-%d %H:%M") -> str:
    """Format a GitHub UTC timestamp in Beijing time (Asia/Shanghai, UTC+8)."""
    if not value:
        return "—"
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(REPORT_TZ).strftime(fmt) + " (UTC+8)"
    except Exception:
        return str(value)


def day_from_facts(facts: dict) -> str:
    """Report date = Beijing date (Asia/Shanghai, UTC+8) of the target run start."""
    if facts.get("day"):
        return str(facts["day"])
    created = (facts.get("target_run") or {}).get("created_at")
    if created:
        try:
            dt = datetime.fromisoformat(str(created).replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt.astimezone(REPORT_TZ).strftime("%Y-%m-%d")
        except Exception:
            pass
    return datetime.now(REPORT_TZ).strftime("%Y-%m-%d")


def build_context(facts: dict) -> dict[str, str]:
    """Build the .ci-context markdown files from facts JSON."""
    run = facts.get("target_run") or {}
    problems = facts.get("problems") or []
    all_runs = facts.get("runs") or [run]
    lines = [f"# Problems — {day_from_facts(facts)} (Asia/Shanghai, UTC+8)", ""]
    if facts.get("workflows"):
        lines.append(f"Day: {day_from_facts(facts)} (Asia/Shanghai, UTC+8); workflows: " + ", ".join(f"`{w.get('api_name')}`" for w in facts["workflows"]))
        lines.append("")
        for r in all_runs:
            lines.append(f"- Run {r.get('id')} (`{r.get('workflow')}`): {r.get('conclusion')} (status={r.get('status')}) — started {local_time(r.get('created_at'))} — {r.get('html_url')}")
    else:
        lines.extend([f"Target run: {run.get('id')} ({run.get('html_url')})", f"Run started: {local_time(run.get('created_at'))}", f"Commit: {run.get('head_sha')}"])
    lines.append("")
    for p in problems:
        lines.append(f"## {p['id']} — {p.get('title', '')}")
        lines.append("")
        lines.append("**notes asked this run**")
        lines.append("")
        lines.append(f"- Kind: `{p.get('kind')}`; status: `{p.get('status')}`; occurrences: {p.get('occurrences', 1)}; attempts: {p.get('attempts', 0)}")
        for f in p.get("files") or []:
            lines.append(f"- Test file: `{f}`")
        for fn in p.get("functions") or []:
            lines.append(f"- Test function: `{fn}`")
        for e in p.get("errors") or []:
            lines.append(f"- Error: `{_clean(e, 500)}`")
        for jb in p.get("jobs") or []:
            lines.append(f"- Job: [{jb.get('name')}]({jb.get('html_url')}) (hardware={jb.get('hardware')})")
        lp = p.get("last_pass") or {}
        ff = p.get("first_seen") or {}
        if lp:
            lines.append(f"- Last pass: run {lp.get('run_id')} at {local_time(lp.get('created_at'))} ({lp.get('html_url')})")
        if ff:
            lines.append(f"- First fail: run {ff.get('run_id')} at {local_time(ff.get('created_at'))} ({ff.get('html_url')})")
        cmp = p.get("compare") or {}
        if cmp:
            lines.append(f"- Commit range: {cmp.get('base','')[:10]}...{cmp.get('head','')[:10]} — {cmp.get('total_commits')} commits ({cmp.get('compare_url')})")
        hist = p.get("history") or []
        if hist:
            lines.append("- History (oldest → newest): " + " · ".join(f"{h.get('run_id')}:{h.get('status')}" for h in hist))
        lines.append("")
    if not problems:
        lines.append("No failed jobs for this target run; no problems.")
        lines.append("")
    problems_md = "\n".join(lines)

    ev = [f"# Evidence — {day_from_facts(facts)}", ""]
    for p in problems:
        ev.append(f"## {p['id']} — {p.get('title', '')}")
        ev.append("")
        for e in p.get("errors") or []:
            ev.append(f"- Error: `{_clean(e, 600)}`")
        for u in p.get("evidence") or []:
            ev.append(f"- Evidence: {u}")
        cmp = p.get("compare") or {}
        if cmp:
            for c in cmp.get("commits") or []:
                ev.append(f"- Commit {c.get('sha','')[:10]}: {_clean(c.get('message'), 200)} ({c.get('html_url')})")
        ev.append("")
    evidence_md = "\n".join(ev)

    wf = ["# Workflow status — " + day_from_facts(facts), "", ("Workflows" if facts.get("workflows") else "Workflow") + ": `" + str(facts.get("scope", {}).get("workflow")) + "`", ""]
    if facts.get("workflows"):
        wf.append("## Runs")
        wf.append("")
        for w in facts["workflows"]:
            for r in w.get("runs") or []:
                wf.append(f"- `{w.get('api_name')}` run {r.get('id')} — `{r.get('conclusion')}` — failed jobs {r.get('failed_jobs', 0)}, excluded {r.get('excluded_jobs', 0)} — started {local_time(r.get('created_at'))} — {r.get('html_url')}")
        wf.append("")
    else:
        wf.extend([f"Target run: {run.get('id')} — conclusion `{run.get('conclusion')}`", ""])
    wf.extend(["## Failed jobs", ""])
    for j in facts.get("jobs") or []:
        wf.append(f"- {('`' + str(j.get('workflow')) + '` ') if j.get('workflow') else ''}[{j.get('name')}]({j.get('html_url')}) — `{j.get('conclusion')}`, hardware={j.get('hardware')}")
    wf.append("")
    wf.append("## Excluded jobs")
    for j in facts.get("excluded_jobs") or []:
        wf.append(f"- {j.get('name')}")
    wf.append("")
    if facts.get("warnings"):
        wf.append("## Warnings")
        for w in facts["warnings"]:
            wf.append(f"- {w}")
    workflow_md = "\n".join(wf)

    return {
        "problems.md": problems_md,
        "evidence.md": evidence_md,
        "workflow-status.md": workflow_md,
        "previous-summary.md": "# Previous summary\n\nNone (first dry-run).\n",
    }


def extract_notes(text: str) -> dict:
    """Extract the fenced json daily-notes block (or a bare JSON object)."""
    s = ANSI_RE.sub("", text)
    m = re.search(r"```json\s+daily-notes\s*(\{.*?\})\s*```", s, re.S)
    if not m:
        m = re.search(r"```json\s*(\{.*?\})\s*```", s, re.S)
    if not m:
        start, end = s.find("{"), s.rfind("}")
        if start < 0 or end <= start:
            raise ValueError("no JSON daily-notes block found")
        raw = s[start:end + 1]
    else:
        raw = m.group(1)
    return json.loads(raw)


def _is_github(url: str) -> bool:
    return bool(GITHUB_URL_RE.fullmatch(url.strip()))


def _normalize_meta(value: Any) -> dict:
    if not isinstance(value, dict):
        return {}
    out: dict[str, Any] = {}
    for key in ("mode", "stage", "evidence_mode", "reason", "source"):
        if value.get(key) is not None:
            out[key] = _clean(value[key], 300)
    return out


def _dedupe_suspects(items: list[dict]) -> list[dict]:
    out: list[dict] = []
    seen: set[Any] = set()
    for item in items:
        key = (item.get("repo"), item.get("pr"), item.get("sha"))
        if key in seen:
            continue
        seen.add(key)
        out.append(item)
    return out


def _dedupe_fixes(items: list[dict]) -> list[dict]:
    out: list[dict] = []
    seen: set[Any] = set()
    for item in items:
        key = (item.get("repo"), item.get("pr"))
        if key in seen:
            continue
        seen.add(key)
        out.append(item)
    return out


def _as_suspect_list(p: dict) -> list[dict]:
    out: list[dict] = []
    if isinstance(p.get("suspect"), dict):
        out.append(dict(p["suspect"]))
    for item in p.get("suspects") or []:
        if isinstance(item, dict):
            out.append(dict(item))
    return _dedupe_suspects(out)


def _as_fix_list(p: dict) -> list[dict]:
    out: list[dict] = []
    if isinstance(p.get("fix"), dict):
        out.append(dict(p["fix"]))
    for item in p.get("fixes") or []:
        if isinstance(item, dict):
            out.append(dict(item))
    return _dedupe_fixes(out)


def _validate_suspect(
    sus: dict,
    pid: str,
    problem: dict,
    hypothesis_text: str,
    conf: str,
    ev: list[str],
    timeline: Any,
    report: dict,
) -> tuple[dict | None, dict | None]:
    """Validate one suspect; return (clean_suspect, rejected_info)."""
    sus_conf = str(sus.get("confidence") or conf).upper()
    if sus_conf not in CONFIDENCE:
        sus_conf = conf
    if CONF_RANK[sus_conf] < CONF_RANK.get(conf, CONF_RANK["LOW"]):
        report["downgraded"].append(f"{pid}: suspect confidence {sus_conf} lowered to hypothesis {conf}")
        sus_conf = conf

    reason: str | None = None
    if not hypothesis_text:
        reason = "suspect requires a hypothesis"
    elif sus.get("repo") != "sgl-project/sglang":
        reason = "suspect repo must be sgl-project/sglang"
    elif not isinstance(sus.get("pr"), int) or isinstance(sus.get("pr"), bool):
        reason = "suspect.pr missing/not int"
    elif not re.fullmatch(r"[0-9a-f]{40}", str(sus.get("sha") or "")):
        reason = "suspect.sha must be 40-hex"
    elif not str(sus.get("evidence") or "").strip():
        reason = "suspect evidence text is required"
    elif not ev:
        reason = "suspect needs at least one GitHub evidence URL in the problem evidence"

    rejected_info = {
        "pr": sus.get("pr") if isinstance(sus.get("pr"), int) else None,
        "sha": str(sus.get("sha") or ""),
        "reason": reason or "",
    }
    if reason:
        report["dropped"].append(f"{pid}: suspect dropped ({reason})")
        return None, rejected_info

    result = verify_suspect_timeline(sus, problem, timeline)
    report["timeline"].append(result.as_report(pid))
    if result.basis == "unverified":
        report["warnings"].append(f"{pid}: suspect #{sus.get('pr')} timeline not independently verified")
    if not result.ok:
        msg = f"{pid}: suspect #{sus.get('pr')} dropped (timeline: {result.reason})"
        report["dropped"].append(msg)
        rejected_info["reason"] = result.reason
        rejected_info["basis"] = result.basis
        return None, rejected_info

    clean_sus = {
        "repo": "sgl-project/sglang",
        "pr": sus["pr"],
        "sha": str(sus["sha"]),
        "confidence": sus_conf,
        "evidence": _clean(sus.get("evidence"), 800),
        "last_pass_sha": sus.get("last_pass_sha") if re.fullmatch(r"[0-9a-f]{40}", str(sus.get("last_pass_sha") or "")) else None,
        "first_fail_sha": sus.get("first_fail_sha") if re.fullmatch(r"[0-9a-f]{40}", str(sus.get("first_fail_sha") or "")) else None,
        "related_prs": [x for x in (sus.get("related_prs") or []) if isinstance(x, int) and not isinstance(x, bool)],
    }
    return clean_sus, None


def _fix_dependency(fix: dict) -> tuple[int | None, str | None]:
    dep = fix.get("depends_on_suspect")
    if dep is None:
        dep = fix.get("suspect_pr")
    if dep is None:
        dep = fix.get("suspect_sha")
    if dep is None:
        dep = fix.get("depends_on")
    if isinstance(dep, dict):
        pr = dep.get("pr") if isinstance(dep.get("pr"), int) else None
        sha = str(dep.get("sha") or "") or None
        return pr, sha
    if isinstance(dep, int) and not isinstance(dep, bool):
        return dep, None
    if isinstance(dep, str):
        s = dep.strip()
        if re.fullmatch(r"[0-9a-f]{40}", s):
            return None, s
        if s.isdigit():
            return int(s), None
    return None, None


def _validate_fix(
    fix: dict,
    pid: str,
    accepted_suspects: list[dict],
    rejected_suspects: list[dict],
    report: dict,
) -> tuple[dict | None, dict | None]:
    """Validate one fix; return (clean_fix, later_candidate)."""
    repo = str(fix.get("repo") or "sgl-project/sglang")
    pr = fix.get("pr")
    if not isinstance(pr, int) or isinstance(pr, bool) or pr <= 0:
        report["dropped"].append(f"{pid}: fix dropped (fix.pr missing/not int)")
        return None, None

    dep_pr, dep_sha = _fix_dependency(fix)

    def matches(entry: dict) -> bool:
        e_pr, e_sha = entry.get("pr"), str(entry.get("sha") or "")
        if dep_pr is not None and e_pr == dep_pr:
            return True
        if dep_sha and e_sha.lower() == dep_sha.lower():
            return True
        return False

    matched_rejected = next((r for r in rejected_suspects if matches(r)), None)
    matched_accepted = next((s for s in accepted_suspects if matches(s)), None)

    base: dict[str, Any] = {"repo": repo, "pr": pr}
    if dep_pr is not None:
        base["depends_on_suspect"] = dep_pr
    elif dep_sha:
        base["depends_on_suspect"] = dep_sha
    if isinstance(fix.get("evidence"), str) and fix["evidence"].strip():
        base["evidence"] = _clean(fix["evidence"], 800)

    if matched_rejected is not None:
        label = matched_rejected.get("pr") if matched_rejected.get("pr") is not None else str(matched_rejected.get("sha") or "")[:10]
        base["candidate_only"] = True
        base["candidate_reason"] = (
            f"depends on rejected suspect #{label}: {matched_rejected.get('reason') or 'timeline/PR gate failed'}"
        )
        report["later_candidates"].append({"problem_id": pid, **base})
        return None, base

    if (dep_pr is not None or dep_sha) and matched_accepted is None:
        label = dep_pr if dep_pr is not None else str(dep_sha)[:10]
        base["candidate_only"] = True
        base["candidate_reason"] = f"depends on suspect #{label}, which was not accepted/verified"
        report["later_candidates"].append({"problem_id": pid, **base})
        return None, base

    return base, None


def validate_notes(notes: dict, facts: dict, *, timeline: Any = None) -> tuple[dict, dict]:
    """Validate/clean AI notes against facts; return (clean_notes, report).

    ``timeline`` is a :class:`npu_ci_bot.timeline.TimelineVerifier`.  Publish and
    export always inject one; direct callers without a verifier get a best-effort
    facts-only check (legacy tests/dry-runs).  Every valid suspect must pass the
    timeline gate; invalid suspects are dropped with a recorded reason, and fixes
    that depend solely on them become ``fix_candidates`` (later candidates).
    """
    report: dict[str, Any] = {
        "errors": [],
        "warnings": [],
        "downgraded": [],
        "dropped": [],
        "timeline": [],
        "later_candidates": [],
    }
    fact_ids = {p["id"] for p in facts.get("problems") or []}
    clean: dict[str, Any] = {"day": {}, "problems": {}, "regroup": [], "split": []}
    if not isinstance(notes, dict):
        report["errors"].append("notes is not an object")
        return clean, report

    meta = _normalize_meta(notes.get("meta"))
    if meta:
        clean["meta"] = meta

    day = notes.get("day") if isinstance(notes.get("day"), dict) else {}
    status = str(day.get("status") or "").upper()
    if status not in ("GREEN", "YELLOW", "RED"):
        report["warnings"].append(f"invalid day.status {status!r}; using YELLOW")
        status = "YELLOW"
    clean_day: dict[str, Any] = {"status": status}
    for key in ("since_last", "more", "ask"):
        val = day.get(key, [])
        if isinstance(val, str):
            val = [val]
        if isinstance(val, list):
            clean_day[key] = [_clean(v, 1000) for v in val if _clean(v, 1000)]
    for key in ("new", "better"):
        if day.get(key):
            clean_day[key] = _clean(day[key], 1000)
    if isinstance(day.get("workflows"), dict):
        clean_day["workflows"] = {str(k): _clean(v, 500) for k, v in day["workflows"].items()}
    clean["day"] = clean_day

    raw_problems = notes.get("problems") if isinstance(notes.get("problems"), dict) else {}
    for pid, p in raw_problems.items():
        if pid not in fact_ids:
            report["dropped"].append(f"unknown problem key {pid}")
            continue
        if not isinstance(p, dict):
            report["warnings"].append(f"{pid}: not an object; dropped")
            continue
        out: dict[str, Any] = {}
        for key in ("title", "status", "triage", "fix_note"):
            if p.get(key) is not None:
                out[key] = _clean(p[key], 1000 if key == "triage" else 300)
        hyp = p.get("hypothesis") if isinstance(p.get("hypothesis"), dict) else {}
        conf = str(hyp.get("confidence") or "LOW").upper()
        if conf not in CONFIDENCE:
            report["warnings"].append(f"{pid}: invalid confidence {conf}; using LOW")
            conf = "LOW"
        text = _clean(hyp.get("text"), 1200)
        dis = _clean(hyp.get("disconfirming") or "none found", 800)
        ev = p.get("evidence") or []
        ev = [str(u).strip() for u in ev if isinstance(u, str) and _is_github(str(u).strip())]
        if any(not _is_github(str(u)) for u in (p.get("evidence") or []) if isinstance(u, str)):
            report["warnings"].append(f"{pid}: non-GitHub evidence URL dropped")
        if text:
            if conf in ("FACT", "HIGH") and not ev:
                report["downgraded"].append(f"{pid}: {conf} -> MEDIUM (no evidence URL)")
                conf = "MEDIUM"
            out["hypothesis"] = {"confidence": conf, "text": text, "disconfirming": dis or "none found"}
        if ev:
            out["evidence"] = ev

        problem_fact = next((fp for fp in facts.get("problems") or [] if fp.get("id") == pid), {})
        accepted_suspects: list[dict] = []
        rejected_suspects: list[dict] = []
        for sus in _as_suspect_list(p):
            clean_sus, rejected = _validate_suspect(sus, pid, problem_fact, text, conf, ev, timeline, report)
            if clean_sus is not None:
                accepted_suspects.append(clean_sus)
            if rejected is not None:
                rejected_suspects.append(rejected)
        if accepted_suspects:
            accepted_suspects = _dedupe_suspects(accepted_suspects)
            out["suspects"] = accepted_suspects
            out["suspect"] = accepted_suspects[0]

        valid_fixes: list[dict] = []
        later_candidates: list[dict] = []
        for fix in _as_fix_list(p):
            clean_fix, later = _validate_fix(fix, pid, accepted_suspects, rejected_suspects, report)
            if clean_fix is not None:
                valid_fixes.append(clean_fix)
            if later is not None:
                later_candidates.append(later)
        if valid_fixes:
            valid_fixes = _dedupe_fixes(valid_fixes)
            out["fixes"] = valid_fixes
            out["fix"] = valid_fixes[0]
        if later_candidates:
            out["fix_candidates"] = later_candidates

        if out:
            clean["problems"][pid] = out

    # reject priority / @ / HTML comments in any visible text
    # meta is internal (stage/mode/reason), not rendered; only visible day/problem text is checked.
    visible = json.dumps(
        {"day": clean.get("day", {}), "problems": clean.get("problems", {})},
        ensure_ascii=False,
    )
    bad_priority = sorted(set(PRIORITY_RE.findall(visible)))
    if bad_priority:
        report["errors"].append("priority words in notes: " + ", ".join(bad_priority))
    if re.search(r"(?<!\w)@[A-Za-z0-9_.-]+", visible):
        report["errors"].append("agent @-mentions are not allowed")
    if "<!--" in visible:
        report["errors"].append("HTML comments are not allowed in notes")

    clean["regroup"] = notes.get("regroup") if isinstance(notes.get("regroup"), list) else []
    clean["split"] = notes.get("split") if isinstance(notes.get("split"), list) else []
    if clean["regroup"] or clean["split"]:
        report["warnings"].append("regroup/split not applied in Phase 2 dry-run; ignored in render")
    return clean, report


def _notes_label(notes: dict, model: str | None) -> str:
    meta = notes.get("meta") or {}
    if meta.get("mode") == "facts-only":
        return "facts only (AI notes unavailable; no AI hypothesis/suspect/fix)"
    model_s = f" (`{model}`)" if model else ""
    if meta.get("stage") == "merged":
        if meta.get("evidence_mode") == "facts-only":
            return "facts-only evidence + per-problem deep analysis"
        return f"notes from OpenCode{model_s} + per-problem deep analysis"
    return f"notes from OpenCode{model_s}"


def _suspects_of(n: dict) -> list[dict]:
    out: list[dict] = []
    if isinstance(n.get("suspect"), dict):
        out.append(n["suspect"])
    for s in n.get("suspects") or []:
        if isinstance(s, dict):
            out.append(s)
    return _dedupe_suspects(out)


def _fixes_of(n: dict) -> list[dict]:
    out: list[dict] = []
    if isinstance(n.get("fix"), dict):
        out.append(n["fix"])
    for f in n.get("fixes") or []:
        if isinstance(f, dict):
            out.append(f)
    return _dedupe_fixes(out)


def render_issue(
    facts: dict,
    notes: dict,
    validation: dict,
    *,
    issue_number: int | None = None,
    issue_url: str | None = None,
    dry_run: bool = True,
    model: str | None = None,
) -> str:
    run = facts.get("target_run") or {}
    day = day_from_facts(facts)
    day_notes = notes.get("day") or {}
    status = day_notes.get("status") or "YELLOW"
    emoji = {"GREEN": "🟢", "YELLOW": "🟡", "RED": "🔴"}.get(status, "🟡")
    fact_problems = facts.get("problems") or []
    day_problems = notes.get("problems") or {}
    meta = notes.get("meta") or {}
    notes_label = _notes_label(notes, model)
    run_scope = (
        "completed + in-progress scheduled/main runs (partial)"
        if facts.get("partial")
        else "only completed scheduled/main runs"
    )
    out: list[str] = []
    out.append(f"# Daily Cross-Workflow Summary — {day}")
    out.append("")
    if facts.get("workflows"):
        wf_names = ", ".join(f"`{w.get('api_name')}`" for w in facts["workflows"])
        n_runs = len(facts.get("runs") or [])
        out.append(f"**Snapshot**: facts from {len(facts['workflows'])} workflows ({n_runs} runs): {wf_names} · {notes_label} · {run_scope} · no auto-rerun · times/dates: Asia/Shanghai (UTC+8)")
    else:
        out.append(f"**Snapshot**: facts from `{facts.get('scope', {}).get('workflow')}` run {run.get('id')} (commit `{(run.get('head_sha') or '')[:10]}`) · {notes_label} · {run_scope} · no auto-rerun · times/dates: Asia/Shanghai (UTC+8)")

    partial_runs = list(facts.get("in_progress_runs") or [])
    if run.get("status") and run.get("status") != "completed":
        if not any(r.get("id") == run.get("id") for r in partial_runs):
            partial_runs.insert(0, run)
    if partial_runs:
        ids = ", ".join(
            (f"`{r.get('workflow')}` " if r.get("workflow") else "") + f"[{r.get('id')}]({r.get('html_url')})"
            for r in partial_runs
        )
        out.append("")
        out.append(f"> **Partial**: {len(partial_runs)} run(s) still in progress ({ids}); only completed jobs/failures are included. This report will be updated when the run(s) complete.")
    out.append("")
    out.append("## TL;DR")
    out.append(f"{emoji} {status} · **{len(fact_problems)} problems** · notes cover **{len(day_problems)}**")
    if day_notes.get("since_last"):
        out.append("- **Since the last update**: " + "; ".join(day_notes["since_last"]))
    if day_notes.get("new"):
        out.append("- **New**: " + day_notes["new"])
    if day_notes.get("better"):
        out.append("- **Better**: " + day_notes["better"])
    for more in day_notes.get("more") or []:
        out.append("- " + more)
    if day_notes.get("ask"):
        out.append("")
        out.append("👉 **Today's ask**:")
        for i, ask in enumerate(day_notes["ask"], 1):
            out.append(f"{i}. {ask}")
    out.append("")
    out.append("## Workflow status")
    out.append("")
    out.append("| Workflow | Run | Failed jobs | Excluded | Result |")
    out.append("|---|---|---:|---:|---|")
    if facts.get("workflows"):
        for w in facts["workflows"]:
            for r in w.get("runs") or []:
                out.append(f"| `{w.get('api_name')}` | [{r.get('id')}]({r.get('html_url')}) | {r.get('failed_jobs', 0)} | {r.get('excluded_jobs', 0)} | `{r.get('conclusion')}` |")
    else:
        out.append(f"| `{facts.get('scope', {}).get('workflow')}` | [{run.get('id')}]({run.get('html_url')}) | {facts.get('summary', {}).get('failed_jobs')} | {len(facts.get('excluded_jobs') or [])} | `{run.get('conclusion')}` |")
    out.append("")
    out.append("## Failures by problem")
    out.append("")
    for p in fact_problems:
        pid = p["id"]
        n = day_problems.get(pid) or {}
        title = n.get("title") or p.get("title") or pid
        out.append(f"### <!-- {pid} --> {title} — `{p.get('kind')}` · {p.get('status')}")
        out.append("")
        facts_line = f"- **Status** `[FACT]`: {p.get('status')}; errors: " + ("; ".join(f"`{_clean(e, 200)}`" for e in p.get("errors") or []) or "—")
        out.append(facts_line)
        for jb in p.get("jobs") or []:
            out.append(f"- **Job**: [{jb.get('name')}]({jb.get('html_url')}) (hardware={jb.get('hardware')})")
        lp = p.get("last_pass") or {}
        ff = p.get("first_seen") or {}
        if lp or ff:
            out.append(f"- **History**: last pass {lp.get('run_id', '—')} → first fail {ff.get('run_id', '—')}; occurrences={p.get('occurrences', 1)}")
        cmp = p.get("compare") or {}
        if cmp:
            out.append(f"- **Commit range**: [{cmp.get('base','')[:10]}...{cmp.get('head','')[:10]}]({cmp.get('compare_url')}) ({cmp.get('total_commits')} commits; candidates not causal)")
        hyp = n.get("hypothesis")
        if hyp:
            out.append(f"- **Top hypothesis** `[{hyp.get('confidence')}]`: {hyp.get('text')}")
            out.append(f"  - **Disconfirming**: {hyp.get('disconfirming') or 'none found'}")
        for s in _suspects_of(n):
            out.append(f"- **Suspect PR**: [#{s.get('pr')}](https://github.com/{s.get('repo')}/pull/{s.get('pr')}) @ `{str(s.get('sha'))[:10]}` `[{s.get('confidence')}]` — {s.get('evidence')}")
        for f in _fixes_of(n):
            out.append(f"- **In-flight fix**: [#{f.get('pr')}](https://github.com/{f.get('repo')}/pull/{f.get('pr')})")
        for fc in n.get("fix_candidates") or []:
            if not isinstance(fc, dict):
                continue
            out.append(f"- **Later fix candidate**: [#{fc.get('pr')}](https://github.com/{fc.get('repo')}/pull/{fc.get('pr')}) — {fc.get('candidate_reason') or 'depends on an unverified suspect; not a confirmed fix'}")
        if n.get("fix_note"):
            out.append(f"- **Fix note**: {n.get('fix_note')}")
        if n.get("triage"):
            out.append(f"- **Suggested triage**: {n.get('triage')}")
        if n.get("evidence"):
            out.append("- **AI evidence**: " + " · ".join(n["evidence"]))
        if not n:
            out.append("- **AI notes**: not provided for this problem (facts only).")
        # failed test rows
        out.append("")
        out.append("| Job | Test file | Test function | Error (one line) |")
        out.append("|---|---|---|---|")
        files = p.get("files") or []
        funcs = p.get("functions") or []
        errs = p.get("errors") or [""]
        for idx, jb in enumerate(p.get("jobs") or []):
            out.append(f"| [{jb.get('name')}]({jb.get('html_url')}) | `{files[0] if files else '—'}` | `{funcs[0] if funcs else '—'}` | `{_clean(errs[0] if idx == 0 and errs else errs[0] if errs else '', 160)}` |")
        out.append("")

    clusters = {p["id"]: [jb.get("id") for jb in p.get("jobs") or []] for p in fact_problems}
    suspects = []
    for pid, n in day_problems.items():
        for s in _suspects_of(n):
            suspects.append({"cluster": pid, **s})
    out.append("## How this report is generated")
    out.append("")
    out.append("- **Facts** are parsed from job logs by code (`npu_ci_bot`); tests are at test file + function level; only completed scheduled/main runs count (in-progress runs are included as an explicitly marked partial snapshot).")
    out.append("- **Time**: report/issue dates and all displayed times use **Asia/Shanghai (UTC+8)**; raw GitHub Actions log timestamps are UTC and are not copied into the report.")
    out.append("- **Notes** are written by an OpenCode agent from facts/evidence, then validated by code: confidence downgraded without evidence; suspect PR requires hypothesis + evidence; no priority words.")
    out.append("- **Timeline gate**: a suspect PR is kept only when its merge commit can explain the first failure (ancestor of the first-failing run's commit, not already in the last pass, and not merged after the first failure); otherwise it is dropped and recorded in validation.")
    if meta.get("stage") == "merged":
        out.append("- **Deep supplement**: per-problem deep-analysis candidates were merged into the evidence-only notes and passed through the same timeline/PR validation; evidence-only findings (including known fixes) were preserved.")
        if meta.get("evidence_mode") == "facts-only":
            out.append("- **Facts-only evidence**: AI evidence notes were unavailable for this update; facts-only evidence findings were preserved and supplemented by validated deep candidates.")
    if meta.get("mode") == "facts-only":
        out.append("- **Facts-only**: AI notes were unavailable for this update; no AI hypothesis, suspect or fix is shown.")
    out.append("- **Bot does not assign priority, approve, merge, rerun, or dispatch workflows.** No auto-rerun in v1.")
    out.append("- **This is a local dry-run.** No GitHub issue was created or edited; no PR comments were posted." if dry_run else "- **State**: this issue is the state for the day; comments/edits are idempotent. No PR comments were posted; no rerun/dispatch.")
    out.append("")
    out.append(f"<!-- ci-monitor-job-clusters:v1 {json.dumps({'clusters': clusters}, ensure_ascii=False)} -->")
    out.append(f"<!-- ci-monitor-suspect-prs:v1 {json.dumps(suspects, ensure_ascii=False)} -->")
    out.append("")
    if validation.get("errors"):
        out.append("> **Validation errors**: " + "; ".join(validation["errors"]))
        out.append("")
    if validation.get("downgraded"):
        out.append("> Validation downgrades: " + "; ".join(validation["downgraded"]))
        out.append("")
    if validation.get("dropped"):
        out.append("> Validation drops: " + "; ".join(validation["dropped"]))
        out.append("")
    out.append("*Dry-run generated by npu-ci-bot Phase 2; no issue was posted.*" if dry_run else "*Generated by npu-ci-bot; facts by code, notes by OpenCode, validated by code. No auto-rerun.*")
    return "\n".join(out) + "\n"


def run_opencode(
    prompt: str,
    context_dir: Path,
    *,
    model: str = DEFAULT_MODEL,
    opencode_cmd: Any = "opencode",
    timeout: int | None = 900,
    title: str = "NPU Phase 2 dry-run",
    require_volc: bool = True,
) -> str:
    """Run OpenCode headless with generated Volcano config; no GitHub write token.

    The generated config contains only ``{env:VOLC_API_KEY}`` /
    ``{env:VOLC_BASE_URL}`` placeholders and is deleted after the run.  The
    child process has GITHUB_TOKEN/GH_TOKEN removed and an empty GH config dir.
    Output is redacted before it is written to disk or raised in an error.
    """
    if require_volc:
        require_volc_env()
    ctx = context_dir / ".ci-context"
    ctx.mkdir(parents=True, exist_ok=True)
    (ctx / "PROMPT.md").write_text(prompt, encoding="utf-8")
    message = (
        "Read .ci-context/PROMPT.md and all .ci-context markdown files (problems, evidence, "
        "workflow-status, previous-summary, and any task/request files). Follow the instructions "
        "exactly; output ONLY the requested fenced JSON block. Do not modify files."
    )
    config_dir = Path(tempfile.mkdtemp(prefix="npu-bot-oc-config-"))
    gh_dir = Path(tempfile.mkdtemp(prefix="npu-bot-empty-gh-"))
    xdg_dir = Path(tempfile.mkdtemp(prefix="npu-bot-empty-xdg-"))
    config_path = write_opencode_config(config_dir / "opencode.json", model)
    env = build_opencode_env(config_path, base_env=os.environ, gh_config_dir=gh_dir, xdg_config_home=xdg_dir)
    base = list(opencode_cmd) if isinstance(opencode_cmd, (list, tuple)) else [str(opencode_cmd)]
    cmd = base + ["run", "--model", model, "--pure", "--auto", "--title", title, message]
    timeout_val = None if timeout is None or int(timeout) <= 0 else int(timeout)
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(context_dir),
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_val,
        )
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(redact_secrets(f"opencode timed out after {timeout_val}s")) from exc
    except Exception as exc:
        raise RuntimeError(redact_secrets(f"opencode failed to start: {exc}")) from exc
    finally:
        shutil.rmtree(config_dir, ignore_errors=True)
        shutil.rmtree(gh_dir, ignore_errors=True)
        shutil.rmtree(xdg_dir, ignore_errors=True)
    raw = redact_secrets((proc.stdout or "") + ("\n" + proc.stderr if proc.stderr else ""))
    if proc.returncode != 0 and "daily-notes" not in raw and "deep-notes" not in raw:
        raise RuntimeError(f"opencode failed (exit {proc.returncode}): {raw[-800:]}")
    return raw


def evidence_prompt() -> str:
    """Prompt for the evidence-only (quick) notes pass."""
    root = Path(__file__).resolve().parents[1]
    ground = (root / "agent" / "ground-rules.md").read_text(encoding="utf-8")
    task = (root / "agent" / "tasks" / "daily-summary-notes.md").read_text(encoding="utf-8")
    extra = """

## Evidence-only instruction

Read `.ci-context/problems.md`, `.ci-context/evidence.md`, `.ci-context/workflow-status.md`, and `.ci-context/previous-summary.md`. Analyze every problem whose heading says **notes asked this run**. The facts are source of truth; do not invent test rows, PRs, SHAs, counts, or priority. If a cause is not settled, answer at LOW confidence with concrete triage. Deep analysis runs separately in parallel; do not wait for it. Do not modify files. Output ONLY one fenced `json daily-notes` block.
"""
    return ground + "\n\n" + task + "\n" + extra
