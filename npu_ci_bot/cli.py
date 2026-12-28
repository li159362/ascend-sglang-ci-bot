"""CLI for Phase 1 facts.

Read-only: only GET requests to GitHub; no rerun/dispatch/issue/PR writes.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .config import ConfigError, load_config
from .facts import FactsBuilder, iso
from .github import GitHub, GitHubError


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
    outputs = []
    for wf, rid in targets:
        builder = FactsBuilder(
            cfg,
            gh,
            history_runs=None if args.history_runs is None else args.history_runs,
            max_history_logs=args.max_history_logs,
        )
        facts = builder.build(wf, rid)
        outputs.append(facts)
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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="npu-ci-bot", description="Ascend NPU CI facts (Phase 1, read-only)")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("facts", help="collect deterministic facts for NPU nightly workflows")
    p.add_argument("--config", default=None, help="scope config YAML (default config/scope.yml)")
    p.add_argument("--workflow", default=None, help="workflow path or file name (default: all configured)")
    p.add_argument("--run-id", type=int, default=None, help="specific GitHub run id (default: latest failed scheduled/main run)")
    p.add_argument("--history-runs", type=int, default=None, help="comparable history runs (default config)")
    p.add_argument("--max-history-logs", type=int, default=None, help="cap on history-only job logs")
    p.add_argument("--out", default=None, help="output JSON path; stdout if omitted")
    p.add_argument("--token", default=None, help="GitHub token (default GITHUB_TOKEN or gh auth token)")
    p.set_defaults(func=cmd_facts)
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except (ConfigError, GitHubError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
