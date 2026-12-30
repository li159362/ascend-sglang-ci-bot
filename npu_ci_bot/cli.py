"""CLI: Phase 1 facts + Phase 2 dry-run (context -> OpenCode notes -> validation -> draft issue)."""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path

from .automation import (
    commit_exports,
    DEEP_STATE_PATH,
    STATE_PATH,
    AutomationError,
    commit_state,
    deep_baseline_automation,
    deep_merge_automation,
    deep_prepare_automation,
    dispatch_deep_workflow,
    evidence_automation,
    load_deep_state,
    prepare_automation,
)
from .config import ConfigError, load_config
from .deep import DeepAnalysisError, run_deep_analysis
from .facts import FactsBuilder, iso
from .github import GitHub, GitHubError
from .day import build_day
from .opencode_runtime import DEFAULT_MODEL, OpenCodeConfigError
from .publish import PublishError, publish as publish_cmd
from .phase2 import (
    build_context,
    day_from_facts,
    extract_notes,
    render_issue,
    run_opencode,
    validate_notes,
)


def cmd_facts(args: argparse.Namespace) -> int:
    cfg = load_config(args.config)
    workflows = cfg.select_workflows([args.workflow] if args.workflow else None)
    if args.run_id is not None:
        if len(workflows) != 1:
            raise ConfigError("--run-id needs exactly one --workflow")
        targets = [(workflows[0], args.run_id)]
    else:
        targets = [(w, None) for w in workflows]

    gh = GitHub(cfg.repo, token=args.token, cache_dir=Path(cfg.cache_dir))
    for wf, rid in targets:
        builder = FactsBuilder(
            cfg,
            gh,
            history_runs=None if args.history_runs is None else args.history_runs,
            max_history_logs=args.max_history_logs,
        )
        facts = builder.build(wf, rid)
        text = json.dumps(facts, ensure_ascii=False, indent=2) + "\n"
        if args.out:
            out = Path(args.out)
            if len(targets) > 1:
                out = out.with_name(f"{out.stem}-{wf.kind}{out.suffix}")
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(text, encoding="utf-8")
            print(f"wrote {out}")
        else:
            print(text)
        target = facts["target_run"]
        summary = facts["summary"]
        print(
            f"{wf.api_name} run {target['id']} ({target['conclusion']}): "
            f"failed_jobs={summary['failed_jobs']} test_problems={summary['test_problems']} "
            f"infra_problems={summary['infra_problems']} warnings={len(facts['warnings'])}",
            file=sys.stderr,
        )
        for p in facts["problems"]:
            print(f"  {p['id']} [{p['kind']}] {p['title']} — {p['status']}", file=sys.stderr)
    return 0


def _prompt_for() -> str:
    root = Path(__file__).resolve().parents[1]
    ground = (root / "agent" / "ground-rules.md").read_text(encoding="utf-8")
    task = (root / "agent" / "tasks" / "daily-summary-notes.md").read_text(encoding="utf-8")
    extra = """

## Phase 2 dry-run instruction

Read `.ci-context/problems.md`, `.ci-context/evidence.md`, `.ci-context/workflow-status.md`, and `.ci-context/previous-summary.md`. Analyze every problem whose heading says **notes asked this run**. The facts are source of truth; do not invent test rows, PRs, SHAs, counts, or priority. If a cause is not settled, answer at LOW confidence with concrete triage. Do not modify files. Output ONLY one fenced `json daily-notes` block.
"""
    return ground + "\n\n" + task + "\n" + extra


def cmd_draft(args: argparse.Namespace) -> int:
    facts = json.loads(Path(args.facts).read_text(encoding="utf-8"))
    out_dir = Path(args.out_dir)
    ctx_dir = out_dir / ".ci-context"
    ctx_dir.mkdir(parents=True, exist_ok=True)
    for name, content in build_context(facts).items():
        (ctx_dir / name).write_text(content, encoding="utf-8")

    notes: dict | None = None
    raw = ""
    if args.notes:
        notes = json.loads(Path(args.notes).read_text(encoding="utf-8"))
    elif args.no_run:
        existing = out_dir / "notes.json"
        if existing.exists():
            notes = json.loads(existing.read_text(encoding="utf-8"))
    if notes is None:
        prompt = _prompt_for()
        raw = run_opencode(prompt, out_dir, model=args.model, opencode_cmd=args.opencode_cmd, timeout=args.timeout)
        (out_dir / "opencode-output.txt").write_text(raw, encoding="utf-8")
        notes = extract_notes(raw)
    else:
        raw = "notes loaded from file; OpenCode not invoked\n"

    clean, report = validate_notes(notes, facts)
    (out_dir / "notes.raw.json").write_text(json.dumps(notes, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (out_dir / "notes.json").write_text(json.dumps(clean, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (out_dir / "validation.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    issue = render_issue(facts, clean, report)
    (out_dir / "issue.md").write_text(issue, encoding="utf-8")
    print(f"wrote {out_dir}/notes.json, validation.json, issue.md ({len(issue)} chars); date={day_from_facts(facts)}")
    print(f"validation: errors={len(report['errors'])} warnings={len(report['warnings'])} downgraded={len(report['downgraded'])} dropped={len(report['dropped'])}")
    for e in report["errors"]:
        print(f"  ERROR: {e}", file=sys.stderr)
    for w in report["warnings"]:
        print(f"  warn: {w}", file=sys.stderr)
    return 1 if report["errors"] else 0


def _load_json(path: str | None, default: dict | None = None) -> dict:
    if not path:
        return {} if default is None else default
    p = Path(path)
    if not p.exists():
        return {} if default is None else default
    return json.loads(p.read_text(encoding="utf-8"))


def cmd_automation_prepare(args: argparse.Namespace) -> int:
    cfg = load_config(args.config)
    gh = GitHub(cfg.repo, token=args.token, cache_dir=Path(cfg.cache_dir))
    decision = prepare_automation(
        cfg,
        gh,
        state_path=args.state,
        deep_state_path=args.deep_state,
        state_out=args.state_out,
        facts_out=args.facts_out,
        decision_out=args.decision_out,
        github_output=args.github_output,
        day=args.day or None,
        now=args.now or None,
        force=bool(args.force),
    )
    public = {k: decision.get(k) for k in (
        "day", "changed", "reportable", "reason", "signature", "deep_needed",
        "deep_needed_count", "deep_problems", "dispatch_deep", "existing_deep",
        "in_progress_runs", "completed_runs", "facts_out", "state_out",
    )}
    print(json.dumps(public, ensure_ascii=False, indent=2))
    return 0


def cmd_automation_evidence(args: argparse.Namespace) -> int:
    facts = json.loads(Path(args.facts).read_text(encoding="utf-8"))
    state = _load_json(args.state)
    deep_state = load_deep_state(args.deep_state)
    decision = _load_json(args.decision) if args.decision else None
    result = evidence_automation(
        facts,
        state,
        out_dir=args.out_dir,
        export_dir=args.export_dir,
        deep_state=deep_state,
        decision=decision,
        state_out=args.state_out,
        model=args.model,
        opencode_cmd=args.opencode_cmd,
        timeout=None if args.timeout is None or int(args.timeout) <= 0 else int(args.timeout),
        repo=args.repo,
        label=args.label,
        no_publish=bool(args.no_publish),
        token=args.token,
        repo_dir=args.repo_dir,
    )
    public = {k: result.get(k) for k in (
        "stage", "generated", "fallback", "fallback_reason", "deep_candidates_used",
        "deep_state_report", "issue", "export", "state_out", "no_publish", "validation",
    )}
    print(json.dumps(public, ensure_ascii=False, indent=2))
    return 0


def cmd_automation_deep(args: argparse.Namespace) -> int:
    import concurrent.futures

    facts = json.loads(Path(args.facts).read_text(encoding="utf-8"))
    known = [p["id"] for p in facts.get("problems") or []]
    pids = list(args.problem_id or known)
    if not pids:
        print("no problems to analyze (facts contain no failed jobs)")
        return 0
    missing = [pid for pid in pids if pid not in known]
    if missing:
        raise DeepAnalysisError(f"unknown problem id(s): {', '.join(missing)}")
    out_root = Path(args.out_dir)
    out_root.mkdir(parents=True, exist_ok=True)
    timeout = None if args.timeout is None or int(args.timeout) <= 0 else int(args.timeout)
    # A single problem (matrix job) writes directly to --out-dir; a multi-problem
    # run uses one subdirectory per problem so .ci-context does not collide.
    single = bool(args.problem_id) and len(pids) == 1

    def _one(pid: str) -> dict:
        out = out_root if single else out_root / pid
        return run_deep_analysis(
            facts,
            pid,
            out,
            model=args.model,
            opencode_cmd=args.opencode_cmd,
            timeout=timeout,
            repo_dir=args.repo_dir,
        )

    results: list[dict] = []
    errors: list[dict] = []
    parallel = max(1, int(args.parallel or 1))
    if parallel == 1 or len(pids) == 1:
        for pid in pids:
            try:
                results.append(_one(pid))
            except Exception as exc:
                errors.append({"problem_id": pid, "error": str(exc)[:500]})
    else:
        with concurrent.futures.ThreadPoolExecutor(max_workers=min(parallel, len(pids))) as pool:
            futures = {pool.submit(_one, pid): pid for pid in pids}
            for fut in concurrent.futures.as_completed(futures):
                pid = futures[fut]
                try:
                    results.append(fut.result())
                except Exception as exc:
                    errors.append({"problem_id": pid, "error": str(exc)[:500]})
    results.sort(key=lambda r: r["problem_id"])
    summary = {
        "stage": "deep",
        "model": args.model,
        "requested": pids,
        "completed": [r["problem_id"] for r in results],
        "failed": errors,
        "files": [r["candidate_path"] for r in results],
        "parallel": parallel,
        "timeout_seconds": timeout,
    }
    (out_root / "deep-report.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 1 if errors else 0


def cmd_automation_deep_prepare(args: argparse.Namespace) -> int:
    cfg = load_config(args.config)
    gh = GitHub(cfg.repo, token=args.token, cache_dir=Path(cfg.cache_dir))
    result = deep_prepare_automation(
        cfg,
        gh,
        day=args.day or None,
        problems=args.problems,
        facts_out=args.facts_out,
        requested_out=args.requested_out,
        github_output=args.github_output,
        now=args.now or None,
    )
    public = {k: result.get(k) for k in (
        "day", "has_runs", "problems", "unknown_problems", "deep_needed",
        "deep_matrix", "facts_out", "requested_out",
    )}
    print(json.dumps(public, ensure_ascii=False, indent=2))
    return 0


def cmd_automation_deep_baseline(args: argparse.Namespace) -> int:
    facts = json.loads(Path(args.facts).read_text(encoding="utf-8"))
    result = deep_baseline_automation(
        facts,
        args.out_dir,
        model=args.model,
        opencode_cmd=args.opencode_cmd,
        timeout=None if args.timeout is None or int(args.timeout) <= 0 else int(args.timeout),
        token=args.token,
        repo_dir=args.repo_dir,
    )
    public = {k: result.get(k) for k in ("stage", "generated", "fallback", "fallback_reason")}
    print(json.dumps(public, ensure_ascii=False, indent=2))
    return 0


def cmd_automation_deep_merge(args: argparse.Namespace) -> int:
    cfg = load_config(args.config)
    gh = GitHub(cfg.repo, token=args.token, cache_dir=Path(cfg.cache_dir))
    result = deep_merge_automation(
        cfg,
        gh,
        day=args.day or None,
        deep_state_path=args.state,
        state_out=args.state_out,
        prepared_path=args.prepared,
        requested_problems=args.problems,
        deep_dir=args.deep_dir,
        out_dir=args.out_dir,
        model=args.model,
        opencode_cmd=args.opencode_cmd,
        timeout=None if args.timeout is None or int(args.timeout) <= 0 else int(args.timeout),
        token=args.token,
        repo_dir=args.repo_dir,
        now=args.now or None,
        run_id=args.run_id,
    )
    public = {k: result.get(k) for k in (
        "stage", "day", "run_id", "requested", "candidates_used", "selection",
        "deep_state_updates", "state_out", "fresh_facts", "notes_path", "validation", "fallback",
    )}
    print(json.dumps(public, ensure_ascii=False, indent=2))
    return 0


def cmd_automation_dispatch_deep(args: argparse.Namespace) -> int:
    facts = json.loads(Path(args.facts).read_text(encoding="utf-8")) if args.facts else None
    decision = _load_json(args.decision) if args.decision else None
    deep_state = load_deep_state(args.deep_state) if args.deep_state else None
    result = dispatch_deep_workflow(
        day=args.day or None,
        problems=args.problems,
        repo=args.repo,
        workflow=args.workflow,
        ref=args.ref,
        dry_run=bool(args.dry_run),
        facts=facts,
        decision=decision,
        deep_state=deep_state,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


def cmd_automation_state_commit(args: argparse.Namespace) -> int:
    state_path = args.state or (DEEP_STATE_PATH if args.kind == "deep" else STATE_PATH)
    result = commit_state(
        state_path,
        args.repo_dir,
        kind=args.kind,
        dry_run=bool(args.dry_run),
        allowed_owner=args.allowed_owner,
        allowed_repo=args.allowed_repo,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="npu-ci-bot", description="Ascend NPU CI facts + dry-run notes (read-only; no issue publishing)")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("facts", help="collect deterministic facts for NPU nightly workflows")
    p.add_argument("--config", default=None)
    p.add_argument("--workflow", default=None)
    p.add_argument("--run-id", type=int, default=None)
    p.add_argument("--history-runs", type=int, default=None)
    p.add_argument("--max-history-logs", type=int, default=None)
    p.add_argument("--out", default=None)
    p.add_argument("--token", default=None)
    p.set_defaults(func=cmd_facts)

    d = sub.add_parser("draft", help="Phase 2 dry-run: facts -> context -> OpenCode notes -> validation -> local issue Markdown")
    d.add_argument("--facts", required=True, help="facts JSON from `facts`")
    d.add_argument("--out-dir", required=True)
    d.add_argument("--model", default=DEFAULT_MODEL)
    d.add_argument("--opencode-cmd", default="opencode")
    d.add_argument("--timeout", type=int, default=900)
    d.add_argument("--no-run", action="store_true", help="reuse out-dir/notes.json instead of invoking OpenCode")
    d.add_argument("--notes", default=None, help="validate/render an existing notes JSON instead of invoking OpenCode")
    d.set_defaults(func=cmd_draft)

    dayp = sub.add_parser("day", help="Collect all configured NPU workflows for one Beijing day (Asia/Shanghai)")
    dayp.add_argument("--date", required=True, help="Beijing date YYYY-MM-DD")
    dayp.add_argument("--workflows", nargs="*", default=None, help="workflow selectors (default: all configured)")
    dayp.add_argument("--config", default=None)
    dayp.add_argument("--history-runs", type=int, default=6)
    dayp.add_argument("--max-history-logs", type=int, default=12)
    dayp.add_argument("--out", default=None)
    dayp.add_argument("--token", default=None)
    dayp.set_defaults(func=cmd_day)

    pub = sub.add_parser("publish", help="Phase 3: publish daily issue (personal bot repo only) + export dashboard JSON")
    pub.add_argument("--facts", required=True)
    pub.add_argument("--notes", required=True)
    pub.add_argument("--repo", default="li159362/ascend-sglang-ci-bot")
    pub.add_argument("--label", default="ci-monitor")
    pub.add_argument("--model", default=DEFAULT_MODEL)
    pub.add_argument("--token", default=None)
    pub.add_argument("--repo-dir", default=None, help="optional read-only local SGLang checkout for suspect timeline verification")
    pub.add_argument("--out-dir", required=True)
    pub.add_argument("--export-dir", required=True)
    pub.add_argument("--no-publish", action="store_true", help="render/export only; do not create/update the GitHub issue")
    pub.set_defaults(func=lambda a: publish_cmd(a))

    auto = sub.add_parser("automation", help="Fast/deep automation (prepare/evidence/deep-prepare/deep-baseline/deep-merge/dispatch-deep/state-commit)")
    asub = auto.add_subparsers(dest="automation_command", required=True)

    ap = asub.add_parser("prepare", help="Collect both workflows' day runs (incl. in-progress), detect changes, update facts/state only")
    ap.add_argument("--config", default=None)
    ap.add_argument("--state", default=STATE_PATH)
    ap.add_argument("--deep-state", default=DEEP_STATE_PATH)
    ap.add_argument("--state-out", default=None)
    ap.add_argument("--facts-out", default=None)
    ap.add_argument("--decision-out", default=None)
    ap.add_argument("--github-output", default=None)
    ap.add_argument("--day", default=None, help="Beijing date YYYY-MM-DD (default: current Beijing day)")
    ap.add_argument("--now", default=None, help="ISO timestamp override (tests/manual)")
    ap.add_argument("--force", action="store_true", help="Run AI even when signature is unchanged")
    ap.add_argument("--token", default=None)
    ap.set_defaults(func=cmd_automation_prepare)

    ae = asub.add_parser("evidence", help="Evidence-only pass: quick OpenCode notes + publish; facts-only fallback")
    ae.add_argument("--facts", required=True)
    ae.add_argument("--state", required=True)
    ae.add_argument("--deep-state", default=DEEP_STATE_PATH)
    ae.add_argument("--state-out", default=None)
    ae.add_argument("--decision", default=None)
    ae.add_argument("--out-dir", required=True)
    ae.add_argument("--export-dir", required=True)
    ae.add_argument("--repo", default="li159362/ascend-sglang-ci-bot")
    ae.add_argument("--label", default="ci-monitor")
    ae.add_argument("--model", default=DEFAULT_MODEL)
    ae.add_argument("--opencode-cmd", default="opencode")
    ae.add_argument("--timeout", type=int, default=900, help="evidence pass timeout seconds; <=0 means no explicit timeout")
    ae.add_argument("--no-publish", action="store_true")
    ae.add_argument("--token", default=None)
    ae.add_argument("--repo-dir", default=None)
    ae.set_defaults(func=cmd_automation_evidence)

    ad = asub.add_parser("deep", help="Deep analysis pass (per problem; parallel or matrix); read-only SGLang access")
    ad.add_argument("--facts", required=True)
    ad.add_argument("--problem-id", action="append", default=None, help="problem id (repeatable; default: all)")
    ad.add_argument("--out-dir", required=True)
    ad.add_argument("--model", default=DEFAULT_MODEL)
    ad.add_argument("--opencode-cmd", default="opencode")
    ad.add_argument("--timeout", type=int, default=0, help="seconds; 0/negative = no explicit time cap (default)")
    ad.add_argument("--parallel", type=int, default=4)
    ad.add_argument("--repo-dir", default=None, help="read-only local SGLang checkout")
    ad.set_defaults(func=cmd_automation_deep)

    adp = asub.add_parser("deep-prepare", help="Deep workflow: fresh day facts + requested problems/signatures (no AI/state)")
    adp.add_argument("--config", default=None)
    adp.add_argument("--day", default=None, help="Beijing date YYYY-MM-DD (default: current Beijing day)")
    adp.add_argument("--problems", default=None, help="optional CSV of problem IDs (default: all current problems)")
    adp.add_argument("--facts-out", default=None)
    adp.add_argument("--requested-out", default=None)
    adp.add_argument("--github-output", default=None)
    adp.add_argument("--now", default=None)
    adp.add_argument("--token", default=None)
    adp.set_defaults(func=cmd_automation_deep_prepare)

    adb = asub.add_parser("deep-baseline", help="Deep workflow: evidence baseline notes on prepared facts (no publish)")
    adb.add_argument("--facts", required=True)
    adb.add_argument("--out-dir", required=True)
    adb.add_argument("--model", default=DEFAULT_MODEL)
    adb.add_argument("--opencode-cmd", default="opencode")
    adb.add_argument("--timeout", type=int, default=900)
    adb.add_argument("--token", default=None)
    adb.add_argument("--repo-dir", default=None)
    adb.set_defaults(func=cmd_automation_deep_baseline)

    adm = asub.add_parser("deep-merge", help="Deep workflow: recompute fresh facts+evidence, merge candidates, timeline gate, write deep state (no publish)")
    adm.add_argument("--config", default=None)
    adm.add_argument("--day", default=None)
    adm.add_argument("--state", default=DEEP_STATE_PATH)
    adm.add_argument("--state-out", default=None)
    adm.add_argument("--prepared", default=None, help="requested.json from deep-prepare")
    adm.add_argument("--problems", default=None, help="optional CSV override of requested problems")
    adm.add_argument("--deep-dir", default=None)
    adm.add_argument("--out-dir", required=True)
    adm.add_argument("--model", default=DEFAULT_MODEL)
    adm.add_argument("--opencode-cmd", default="opencode")
    adm.add_argument("--timeout", type=int, default=900)
    adm.add_argument("--token", default=None)
    adm.add_argument("--repo-dir", default=None)
    adm.add_argument("--now", default=None)
    adm.add_argument("--run-id", default=None)
    adm.set_defaults(func=cmd_automation_deep_merge)

    add = asub.add_parser("dispatch-deep", help="Dispatch npu-ci-ai-deep.yml via gh only when no deep run is queued/in_progress")
    add.add_argument("--day", default=None)
    add.add_argument("--problems", default=None, help="optional CSV of problems to pass to deep workflow")
    add.add_argument("--facts", default=None, help="facts JSON to re-evaluate needed problems at dispatch time")
    add.add_argument("--decision", default=None, help="fast decision JSON (force/reason)")
    add.add_argument("--deep-state", default=DEEP_STATE_PATH, help="latest deep state for dispatch-time recheck")
    add.add_argument("--repo", default="li159362/ascend-sglang-ci-bot")
    add.add_argument("--workflow", default="npu-ci-ai-deep.yml")
    add.add_argument("--ref", default="main")
    add.add_argument("--dry-run", action="store_true")
    add.set_defaults(func=cmd_automation_dispatch_deep)

    ac = asub.add_parser("state-commit", help="Commit only fast/deep state file to the personal bot repo (guarded)")
    ac.add_argument("--state", default=None, help="state file (default: .ci-state/automation.json for fast, .ci-state/deep.json for deep)")
    ac.add_argument("--kind", choices=["fast", "deep"], default="fast")
    ac.add_argument("--repo-dir", default=".")
    ac.add_argument("--dry-run", action="store_true")
    ac.add_argument("--allowed-owner", default="li159362")
    ac.add_argument("--allowed-repo", default="ascend-sglang-ci-bot")
    ac.set_defaults(func=cmd_automation_state_commit)

    ec = asub.add_parser("exports-commit", help="Copy ai-report exports into phase3/export and commit/push (personal bot repo only)")
    ec.add_argument("--export-dir", required=True)
    ec.add_argument("--repo-dir", default=".")
    ec.add_argument("--dry-run", action="store_true")
    ec.add_argument("--allowed-owner", default="li159362")
    ec.add_argument("--allowed-repo", default="ascend-sglang-ci-bot")
    ec.set_defaults(func=cmd_automation_exports_commit)

    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except (ConfigError, GitHubError, PublishError, AutomationError, DeepAnalysisError, OpenCodeConfigError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2



def cmd_day(args: argparse.Namespace) -> int:
    cfg = load_config(args.config)
    workflows = cfg.select_workflows(args.workflows or None)
    gh = GitHub(cfg.repo, token=args.token, cache_dir=Path(cfg.cache_dir))
    facts = build_day(
        cfg,
        gh,
        args.date,
        history_runs=args.history_runs,
        max_history_logs=args.max_history_logs,
        workflows=workflows,
    )
    text = json.dumps(facts, ensure_ascii=False, indent=2) + "\n"
    if args.out:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text, encoding="utf-8")
        print(f"wrote {out}")
    else:
        print(text)
    summary = facts["summary"]
    print(
        f"day {args.date} (Asia/Shanghai): workflows={summary['workflows']} runs={summary['runs']} "
        f"failed_jobs={summary['failed_jobs']} test_problems={summary['test_problems']} warnings={len(facts['warnings'])}",
        file=sys.stderr,
    )
    for p in facts["problems"]:
        print(f"  {p['id']} [{p['kind']}] {p['title']} — {p['status']} ({','.join(p.get('workflows') or [])})", file=sys.stderr)
    return 0



def cmd_automation_exports_commit(args: argparse.Namespace) -> int:
    result = commit_exports(
        args.export_dir,
        args.repo_dir,
        dry_run=bool(args.dry_run),
        allowed_owner=args.allowed_owner,
        allowed_repo=args.allowed_repo,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
