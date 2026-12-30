"""Deep-analysis supplement: per-problem agent prompt, candidate parsing and merge.

Evidence-only notes are generated and published first.  Deep analysis runs per
problem (in parallel or as a matrix job) with read-only access to SGLang code and
history; its *candidates* are then merged into the evidence notes without
dropping any evidence-only finding.  Timeline validation and final acceptance
happen in :mod:`npu_ci_bot.phase2` / :mod:`npu_ci_bot.timeline` before publish.
"""

from __future__ import annotations

import copy
import json
import re
from pathlib import Path
from typing import Any, Iterable, Mapping

from .opencode_runtime import DEFAULT_MODEL

DEEP_SCHEMA_VERSION = "deep-candidate-v1"
GITHUB_URL_RE = re.compile(r"https://github\.com/\S+")
ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
CONFIDENCE = ("FACT", "HIGH", "MEDIUM", "LOW", "SPECULATION")

ROOT = Path(__file__).resolve().parents[1]
AGENT_DIR = ROOT / "agent"
TASKS_DIR = AGENT_DIR / "tasks"


class DeepAnalysisError(RuntimeError):
    pass


def _clean(text: Any, limit: int = 2000) -> str:
    s = str(text or "").replace("\r", " ").replace("\n", " ").strip()
    return s[:limit]


def _is_github_url(value: Any) -> bool:
    return isinstance(value, str) and bool(GITHUB_URL_RE.fullmatch(value.strip()))


def _dedupe(items: list[dict], key_fn) -> list[dict]:
    out: list[dict] = []
    seen: set[Any] = set()
    for item in items:
        try:
            key = key_fn(item)
        except Exception:
            key = None
        if key is not None:
            if key in seen:
                continue
            seen.add(key)
        out.append(item)
    return out


def _suspect_key(s: dict) -> Any:
    repo = s.get("repo")
    pr = s.get("pr")
    sha = s.get("sha")
    if pr is not None or sha:
        return (repo, pr, sha)
    return None


def _fix_key(f: dict) -> Any:
    repo = f.get("repo")
    pr = f.get("pr")
    if pr is not None:
        return (repo, pr)
    return None


def _extract_json_object(text: str, fence: str | None = None) -> dict:
    """Extract a JSON object from a fenced block, a bare object, or fenced JSON."""
    s = ANSI_RE.sub("", text or "")
    patterns: list[str] = []
    if fence:
        patterns.append(rf"```json\s+{re.escape(fence)}\s*(\{{.*?\}})\s*```")
    patterns.extend(
        [
            r"```json\s+daily-notes\s*(\{.*?\})\s*```",
            r"```json\s+deep-notes\s*(\{.*?\})\s*```",
            r"```json\s*(\{.*?\})\s*```",
        ]
    )
    match = None
    for pat in patterns:
        match = re.search(pat, s, re.S)
        if match:
            break
    if match:
        raw = match.group(1)
    else:
        start, end = s.find("{"), s.rfind("}")
        if start < 0 or end <= start:
            raise DeepAnalysisError("no JSON deep-notes block found")
        raw = s[start : end + 1]
    try:
        obj = json.loads(raw)
    except Exception as exc:
        raise DeepAnalysisError(f"invalid JSON in deep-notes block: {exc}") from exc
    if not isinstance(obj, dict):
        raise DeepAnalysisError("deep-notes block is not a JSON object")
    return obj


def extract_deep_candidate(text: str, problem_id: str | None = None) -> dict:
    """Extract one deep candidate from an agent response.

    Accepts the requested ``json deep-notes`` fence, a daily-notes ``problems``
    map (selecting ``problem_id``), or a bare JSON object.
    """
    obj = _extract_json_object(text, "deep-notes")
    if isinstance(obj.get("candidate"), dict):
        obj = obj["candidate"]
    if isinstance(obj.get("problems"), dict) and "problem_id" not in obj:
        problems = obj["problems"]
        pid = problem_id
        if pid is None:
            if len(problems) != 1:
                raise DeepAnalysisError("daily-notes block has multiple problems; problem_id is required")
            pid = next(iter(problems))
        entry = problems.get(pid)
        if not isinstance(entry, dict):
            raise DeepAnalysisError(f"deep-notes block has no entry for {pid}")
        obj = {"problem_id": pid, **entry}
    if problem_id:
        found = obj.get("problem_id")
        if found and found != problem_id:
            raise DeepAnalysisError(f"deep-notes problem_id {found!r} does not match requested {problem_id!r}")
        obj = {**obj, "problem_id": problem_id}
    return obj


def validate_deep_candidate_shape(
    raw: dict,
    problem_id: str | None = None,
    facts: dict | None = None,
) -> tuple[dict, dict]:
    """Validate the candidate's structural shape (timeline/PR rules happen later)."""
    report: dict[str, Any] = {"errors": [], "warnings": [], "dropped": []}
    if not isinstance(raw, dict):
        report["errors"].append("deep candidate is not an object")
        return {}, report
    pid = problem_id or raw.get("problem_id")
    if not isinstance(pid, str) or not pid:
        report["errors"].append("problem_id missing")
        return {}, report
    if raw.get("problem_id") and raw["problem_id"] != pid:
        report["errors"].append(f"problem_id {raw.get('problem_id')!r} does not match {pid!r}")
        return {}, report
    if facts is not None:
        known = {p["id"] for p in facts.get("problems") or []}
        if pid not in known:
            report["errors"].append(f"unknown problem_id {pid!r}")
            return {}, report

    clean: dict[str, Any] = {"schema_version": DEEP_SCHEMA_VERSION, "problem_id": pid}
    for key, limit in (("title", 300), ("status", 300), ("triage", 1000), ("summary", 1200), ("notes", 2000)):
        if raw.get(key):
            clean[key] = _clean(raw[key], limit)

    hyp = raw.get("hypothesis")
    if isinstance(hyp, dict) and _clean(hyp.get("text")):
        conf = str(hyp.get("confidence") or "LOW").upper()
        if conf not in CONFIDENCE:
            report["warnings"].append(f"invalid hypothesis confidence {conf}; using LOW")
            conf = "LOW"
        clean["hypothesis"] = {
            "confidence": conf,
            "text": _clean(hyp.get("text"), 1200),
            "disconfirming": _clean(hyp.get("disconfirming") or "none found", 800),
        }

    evidence: list[str] = []
    for url in raw.get("evidence") or []:
        if _is_github_url(url):
            if url not in evidence:
                evidence.append(str(url).strip())
        else:
            report["dropped"].append(f"non-GitHub evidence URL dropped: {_clean(url, 120)}")
    if evidence:
        clean["evidence"] = evidence

    suspects: list[dict] = []
    if isinstance(raw.get("suspect"), dict):
        suspects.append(dict(raw["suspect"]))
    for s in raw.get("suspects") or []:
        if isinstance(s, dict):
            suspects.append(dict(s))
        else:
            report["warnings"].append("non-object suspect ignored")
    suspects = _dedupe(suspects, _suspect_key)
    if suspects:
        clean["suspects"] = suspects

    fixes: list[dict] = []
    if isinstance(raw.get("fix"), dict):
        fixes.append(dict(raw["fix"]))
    for f in raw.get("fixes") or []:
        if isinstance(f, dict):
            fixes.append(dict(f))
        else:
            report["warnings"].append("non-object fix ignored")
    fixes = _dedupe(fixes, _fix_key)
    if fixes:
        clean["fixes"] = fixes
    return clean, report


def load_deep_candidates(path: str | Path) -> list[dict]:
    """Load candidate JSON files from one file or a directory tree."""
    p = Path(path)
    files: list[Path]
    if p.is_dir():
        files = sorted(
            f
            for f in p.rglob("deep-*.json")
            if not any(tag in f.name for tag in (".raw", "report", "validation", "summary", ".failed"))
        )
    elif p.is_file():
        files = [p]
    else:
        return []
    out: list[dict] = []
    for f in files:
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            continue
        if isinstance(data, dict) and isinstance(data.get("candidate"), dict):
            data = data["candidate"]
        if isinstance(data, dict):
            if isinstance(data.get("problems"), dict) and "problem_id" not in data:
                for pid, entry in data["problems"].items():
                    if isinstance(entry, dict):
                        out.append({"problem_id": pid, **entry})
            elif data.get("problem_id"):
                out.append(data)
    return out


def _as_list(value: Any, single_key: str, key: str) -> list[dict]:
    out: list[dict] = []
    if isinstance(value.get(single_key), dict):
        out.append(dict(value[single_key]))
    for item in value.get(key) or []:
        if isinstance(item, dict):
            out.append(dict(item))
    return out


def merge_deep_candidates(
    evidence_notes: dict,
    candidates: Iterable[dict],
    facts: dict,
) -> dict:
    """Merge deep candidates into evidence-only notes, preserving evidence fields.

    Evidence findings stay primary: title, status, hypothesis, triage and
    evidence URLs (in their original order), plus any existing suspect/fix.
    Deep candidates may add evidence URLs and suspect/fix candidates; duplicates
    are ignored in favour of the evidence-only entry.  No candidate is accepted
    causally here: timeline/confidence/PR gates run in ``validate_notes``.
    """
    merged = copy.deepcopy(evidence_notes) if isinstance(evidence_notes, dict) else {}
    merged.setdefault("day", {})
    merged.setdefault("problems", {})
    meta = dict(merged.get("meta") or {})
    evidence_meta = (evidence_notes.get("meta") or {}) if isinstance(evidence_notes, dict) else {}
    meta["stage"] = "merged"
    meta.setdefault("evidence_stage", evidence_meta.get("stage"))
    if evidence_meta.get("mode"):
        meta["evidence_mode"] = evidence_meta.get("mode")
        if evidence_meta.get("mode") == "facts-only":
            # The evidence pass was facts-only, but deep candidates are AI-generated;
            # label the merged report as mixed, not pure facts-only.
            meta["mode"] = "mixed"
    merged["meta"] = meta

    facts_by_id = {p["id"]: p for p in facts.get("problems") or []}
    merge_report: dict[str, Any] = {"candidates": 0, "merged": [], "skipped": [], "added_suspects": [], "added_fixes": []}

    for cand in candidates or []:
        if not isinstance(cand, dict):
            merge_report["skipped"].append({"reason": "candidate is not an object"})
            continue
        pid = cand.get("problem_id")
        if not isinstance(pid, str) or pid not in facts_by_id:
            merge_report["skipped"].append({"problem_id": pid, "reason": "unknown problem_id"})
            continue
        merge_report["candidates"] += 1
        ev = merged["problems"].setdefault(pid, {})
        base_ev = {
            k: ev.get(k)
            for k in ("title", "status", "triage", "hypothesis", "evidence", "suspect", "fix")
            if ev.get(k) not in (None, "", [])
        }

        # Evidence-first: fill only missing descriptive fields; never overwrite.
        for key, limit in (("title", 300), ("status", 300), ("triage", 1000)):
            if cand.get(key) and not ev.get(key):
                ev[key] = _clean(cand[key], limit)
        if not (isinstance(ev.get("hypothesis"), dict) and _clean(ev["hypothesis"].get("text"))):
            if isinstance(cand.get("hypothesis"), dict) and _clean(cand["hypothesis"].get("text")):
                ev["hypothesis"] = copy.deepcopy(cand["hypothesis"])

        # Union evidence URLs, preserving evidence-only order first.
        ev_urls = [u for u in ev.get("evidence") or [] if _is_github_url(u)]
        for u in cand.get("evidence") or []:
            if _is_github_url(u):
                u = str(u).strip()
                if u not in ev_urls:
                    ev_urls.append(u)
        if ev_urls:
            ev["evidence"] = ev_urls

        existing_suspects = _dedupe(_as_list(ev, "suspect", "suspects"), _suspect_key)
        existing_fixes = _dedupe(_as_list(ev, "fix", "fixes"), _fix_key)

        candidate_suspects = _as_list(cand, "suspect", "suspects")
        candidate_fixes = _as_list(cand, "fix", "fixes")

        seen_s = {_suspect_key(s) for s in existing_suspects}
        added_s: list[dict] = []
        for s in candidate_suspects:
            key = _suspect_key(s)
            if key in seen_s:
                continue
            existing_suspects.append(s)
            added_s.append(s)
            if key is not None:
                seen_s.add(key)

        seen_f = {_fix_key(f) for f in existing_fixes}
        added_f: list[dict] = []
        for f in candidate_fixes:
            key = _fix_key(f)
            if key in seen_f:
                continue
            existing_fixes.append(f)
            added_f.append(f)
            if key is not None:
                seen_f.add(key)

        if existing_suspects:
            ev["suspects"] = existing_suspects
            ev["suspect"] = existing_suspects[0]
        if existing_fixes:
            ev["fixes"] = existing_fixes
            ev["fix"] = existing_fixes[0]

        merge_report["merged"].append(
            {
                "problem_id": pid,
                "evidence_preserved": sorted(base_ev),
                "added_suspects": [s.get("pr") for s in added_s],
                "added_fixes": [f.get("pr") for f in added_f],
            }
        )
        merge_report["added_suspects"].extend({"problem_id": pid, "pr": s.get("pr"), "sha": s.get("sha")} for s in added_s)
        merge_report["added_fixes"].extend({"problem_id": pid, "pr": f.get("pr")} for f in added_f)

    merged.setdefault("regroup", [])
    merged.setdefault("split", [])
    merged["meta"] = meta
    merged["merge_report"] = merge_report
    return merged


def _prompt_for_deep(problem_id: str, repo_dir: str | None = None) -> str:
    ground = (AGENT_DIR / "ground-rules.md").read_text(encoding="utf-8")
    task = (TASKS_DIR / "deep-analysis.md").read_text(encoding="utf-8")
    extra = f"""

## Deep-analysis job instruction

You are analysing problem `{problem_id}` only. Read `.ci-context/deep-request.md`,
`.ci-context/problems.md`, `.ci-context/evidence.md`, `.ci-context/workflow-status.md`
and `.ci-context/previous-summary.md`, then investigate the read-only SGLang code /
commit history / PRs as needed.
"""
    if repo_dir:
        extra += (
            f"A read-only SGLang checkout is available at `{repo_dir}`. Use only read-only "
            "git commands there; never modify, fetch, checkout, or reset it.\n"
        )
    extra += (
        "Timeline gate: a suspect merge commit must be an ancestor of the first-failing "
        "run's head_sha, must not already be in the last-passing run, and its merge time "
        "must be after the last pass and no later than the first failure. Do not submit a "
        "commit merged after the first failure as a cause.\n"
        "Output ONLY one fenced json deep-notes block for this problem. Do not write files "
        "or use GitHub write APIs.\n"
    )
    return ground + "\n\n" + task + "\n" + extra


def build_deep_context(facts: dict, problem_id: str, repo_dir: str | None = None) -> dict[str, str]:
    """Build the per-problem .ci-context files for a deep-analysis run."""
    from .phase2 import build_context

    problem = next((p for p in facts.get("problems") or [] if p.get("id") == problem_id), None)
    if problem is None:
        raise DeepAnalysisError(f"unknown problem {problem_id!r} in facts")
    filtered = copy.deepcopy(facts)
    filtered["problems"] = [copy.deepcopy(problem)]
    ctx = build_context(filtered)
    first = problem.get("first_seen") or {}
    last = problem.get("last_pass") or {}
    compare = problem.get("compare") or {}
    req = [
        f"# Deep analysis request — {problem_id}",
        "",
        f"- Problem: {problem.get('title') or problem_id} (`{problem.get('kind')}`)",
        f"- Last pass: run {last.get('run_id')} @ {last.get('created_at')} commit `{last.get('head_sha')}`",
        f"- First fail: run {first.get('run_id')} @ {first.get('created_at')} commit `{first.get('head_sha')}`",
        f"- Compare range: `{compare.get('base')}` ... `{compare.get('head')}` ({compare.get('total_commits')} commits, {compare.get('compare_url')})",
        f"- Read-only SGLang checkout: `{repo_dir or 'not provided; use public GitHub read-only pages'}`",
        "",
        "Timeline rule: a suspect commit must be an ancestor of the first-fail commit, not",
        "already present at the last pass, and merged after last pass / no later than first fail.",
        "If the evidence does not isolate a cause, say so at LOW confidence; do not guess.",
        "",
    ]
    ctx["deep-request.md"] = "\n".join(req)
    return ctx


def run_deep_analysis(
    facts: dict,
    problem_id: str,
    out_dir: str | Path,
    *,
    model: str = DEFAULT_MODEL,
    opencode_cmd: Any = "opencode",
    timeout: int | None = None,
    repo_dir: str | Path | None = None,
) -> dict:
    """Run one deep-analysis agent job and write candidate/raw/validation files."""
    from .phase2 import run_opencode

    out = Path(out_dir)
    ctx_dir = out / ".ci-context"
    ctx_dir.mkdir(parents=True, exist_ok=True)
    repo_s = str(repo_dir) if repo_dir else None
    context = build_deep_context(facts, problem_id, repo_s)
    for name, content in context.items():
        (ctx_dir / name).write_text(content, encoding="utf-8")
    prompt = _prompt_for_deep(problem_id, repo_s)
    (ctx_dir / "PROMPT.md").write_text(prompt, encoding="utf-8")

    raw = run_opencode(
        prompt,
        out,
        model=model,
        opencode_cmd=opencode_cmd,
        timeout=timeout,
        title=f"NPU deep analysis {problem_id}",
    )
    raw_path = out / f"deep-{problem_id}.raw.txt"
    raw_path.write_text(raw, encoding="utf-8")
    try:
        extracted = extract_deep_candidate(raw, problem_id)
        candidate, report = validate_deep_candidate_shape(extracted, problem_id, facts)
        if report.get("errors"):
            raise DeepAnalysisError("; ".join(report["errors"]))
    except Exception as exc:
        raise DeepAnalysisError(f"{problem_id}: deep candidate invalid: {exc}") from exc

    candidate_path = out / f"deep-{problem_id}.json"
    candidate_path.write_text(json.dumps(candidate, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (out / f"deep-{problem_id}.validation.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return {
        "problem_id": problem_id,
        "candidate_path": str(candidate_path),
        "raw_path": str(raw_path),
        "candidate": candidate,
        "validation": report,
    }
