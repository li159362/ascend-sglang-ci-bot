"""CLI: Phase 1 facts + Phase 2 dry-run (context -> OpenCode notes -> validation -> draft issue)."""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path

from .config import ConfigError, load_config
from .facts import FactsBuilder, iso
from .github import GitHub, GitHubError
from .day import build_day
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
    d.add_argument("--model", default="deepseek/deepseek-v4-pro")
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
    pub.add_argument("--model", default="opencode/deepseek-v4.1-flash-free")
    pub.add_argument("--out-dir", required=True)
    pub.add_argument("--export-dir", required=True)
    pub.add_argument("--no-publish", action="store_true", help="render/export only; do not create/update the GitHub issue")
    pub.set_defaults(func=lambda a: publish_cmd(a))

    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except (ConfigError, GitHubError, PublishError) as exc:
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


if __name__ == "__main__":
    raise SystemExit(main())
