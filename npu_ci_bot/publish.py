"""Phase 3: publish the daily issue to the personal bot repo + export dashboard JSON.

Guard: writes are only allowed to repos under ``li159362/``. The sglang upstream
repo is never written. No rerun/dispatch/PR-comment APIs are used.
"""

from __future__ import annotations

import json
import os
import subprocess
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import requests

from .phase2 import day_from_facts, render_issue, validate_notes

ALLOWED_OWNER = "li159362"
FORBIDDEN_REPOS = {"sgl-project/sglang"}


class PublishError(RuntimeError):
    pass


def _token() -> str:
    tok = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if not tok:
        try:
            tok = subprocess.check_output(["gh", "auth", "token"], text=True, timeout=10).strip()
        except Exception as exc:
            raise PublishError("no GitHub token available") from exc
    return tok


def _assert_personal_repo(repo: str) -> None:
    if repo in FORBIDDEN_REPOS or repo.startswith("sgl-project/"):
        raise PublishError(f"refusing to write to upstream repo {repo!r}; only {ALLOWED_OWNER}/* is allowed")
    if not repo.startswith(ALLOWED_OWNER + "/"):
        raise PublishError(f"repo {repo!r} is not under {ALLOWED_OWNER}/; refusing to write")


class IssueClient:
    def __init__(self, repo: str, token: str | None = None) -> None:
        _assert_personal_repo(repo)
        self.repo = repo
        self.token = token or _token()
        self.base = "https://api.github.com"
        self.session = requests.Session()
        self.session.headers.update(
            {
                "Authorization": f"Bearer {self.token}",
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
                "User-Agent": "ascend-npu-ci-bot/phase3",
            }
        )

    def _req(self, method: str, path: str, **kw: Any) -> Any:
        url = self.base + path
        r = self.session.request(method, url, timeout=60, **kw)
        if r.status_code >= 400:
            raise PublishError(f"{method} {path} failed: HTTP {r.status_code} {r.text[:300]}")
        return r.json() if r.content else {}

    def ensure_label(self, label: str, color: str = "1f4e79", description: str = "NPU CI daily report") -> None:
        r = self.session.get(f"{self.base}/repos/{self.repo}/labels/{urllib.parse.quote(label)}", timeout=60)
        if r.status_code == 200:
            return
        if r.status_code != 404:
            raise PublishError(f"label check failed: HTTP {r.status_code} {r.text[:200]}")
        self._req("POST", f"/repos/{self.repo}/labels", json={"name": label, "color": color, "description": description})

    def find_issue(self, title: str, label: str) -> dict | None:
        data = self._req("GET", f"/repos/{self.repo}/issues", params={"state": "all", "labels": label, "per_page": 100})
        for it in data if isinstance(data, list) else []:
            if it.get("title") == title and "pull_request" not in it:
                return it
        return None

    def upsert_issue(self, title: str, body: str, label: str) -> dict:
        self.ensure_label(label)
        existing = self.find_issue(title, label)
        if existing:
            it = self._req("PATCH", f"/repos/{self.repo}/issues/{existing['number']}", json={"body": body, "state": "open"})
        else:
            it = self._req("POST", f"/repos/{self.repo}/issues", json={"title": title, "body": body, "labels": [label]})
        return {
            "number": it.get("number"),
            "url": it.get("html_url"),
            "state": it.get("state"),
            "updated_at": it.get("updated_at"),
        }


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def build_ai_report(facts: dict, notes: dict, issue: dict, *, model: str | None = None, validation: dict | None = None) -> dict:
    """Build the dashboard-facing ai-report JSON from facts + validated notes + issue metadata."""
    day = day_from_facts(facts)
    day_notes = notes.get("day") or {}
    problems = []
    for fp in facts.get("problems") or []:
        pid = fp["id"]
        n = (notes.get("problems") or {}).get(pid) or {}
        hyp = n.get("hypothesis") or {}
        problems.append(
            {
                "id": pid,
                "title": n.get("title") or fp.get("title"),
                "kind": fp.get("kind"),
                "status": fp.get("status"),
                "notes_status": n.get("status"),
                "confidence": hyp.get("confidence"),
                "hypothesis": hyp.get("text"),
                "disconfirming": hyp.get("disconfirming"),
                "triage": n.get("triage"),
                "fix_note": n.get("fix_note"),
                "workflows": fp.get("workflows") or [],
                "tests": [
                    {"file": f, "function": (fp.get("functions") or [None])[0], "error": (fp.get("errors") or [""])[0]}
                    for f in (fp.get("files") or [None])
                ],
                "jobs": [
                    {"id": j.get("id"), "name": j.get("name"), "url": j.get("html_url"), "hardware": j.get("hardware")}
                    for j in (fp.get("jobs") or [])
                ],
                "history": {
                    "last_pass_run": (fp.get("last_pass") or {}).get("run_id"),
                    "first_fail_run": (fp.get("first_seen") or {}).get("run_id"),
                    "occurrences": fp.get("occurrences"),
                    "compare_url": (fp.get("compare") or {}).get("compare_url"),
                    "total_commits": (fp.get("compare") or {}).get("total_commits"),
                },
                "evidence": n.get("evidence") or fp.get("evidence") or [],
            }
        )

    prs = []
    for pid, n in (notes.get("problems") or {}).items():
        sus = n.get("suspect")
        if isinstance(sus, dict):
            prs.append(
                {
                    "problem_id": pid,
                    "kind": "cause",
                    "repo": sus.get("repo"),
                    "number": sus.get("pr"),
                    "url": f"https://github.com/{sus.get('repo')}/pull/{sus.get('pr')}",
                    "title": None,
                    "author": None,
                    "state": "open",
                    "confidence": sus.get("confidence"),
                    "evidence": sus.get("evidence"),
                }
            )
        fix = n.get("fix")
        if isinstance(fix, dict):
            prs.append(
                {
                    "problem_id": pid,
                    "kind": "fix",
                    "repo": fix.get("repo"),
                    "number": fix.get("pr"),
                    "url": f"https://github.com/{fix.get('repo')}/pull/{fix.get('pr')}",
                    "title": None,
                    "author": None,
                    "state": "open",
                    "confidence": None,
                    "evidence": None,
                }
            )

    # Author board: only entries with a known author; otherwise honest empty.
    by_author: dict[str, dict] = {}
    for pr in prs:
        if not pr.get("author"):
            continue
        a = by_author.setdefault(pr["author"], {"author": pr["author"], "causes": [], "fixes": []})
        (a["causes"] if pr["kind"] == "cause" else a["fixes"]).append({"number": pr["number"], "title": pr.get("title"), "url": pr["url"]})

    tldr = []
    for key in ("new", "better"):
        if day_notes.get(key):
            tldr.append(day_notes[key])
    tldr.extend(day_notes.get("more") or [])

    return {
        "schema_version": "ai-report-v1",
        "date": day,
        "generated_at": _now(),
        "model": model,
        "issue": issue,
        "status": day_notes.get("status") or "YELLOW",
        "tldr": tldr,
        "ask": day_notes.get("ask") or [],
        "summary": {
            "problems": len(problems),
            "covered": sum(1 for p in problems if p.get("confidence") or p.get("hypothesis")),
            "test_problems": sum(1 for p in problems if p.get("kind") == "test"),
            "failed_jobs": (facts.get("summary") or {}).get("failed_jobs"),
            "target_run": (facts.get("target_run") or {}).get("id"),
            "workflow": (facts.get("scope") or {}).get("workflow"),
            "workflows": len(facts.get("workflows") or []),
            "runs": len(facts.get("runs") or []),
        },
        "workflows": facts.get("workflows") or [],
        "runs": facts.get("runs") or [],
        "problems": problems,
        "prs": prs,
        "board": {"window": f"report {day}", "authors": list(by_author.values())},
        "issue_comments": [],
        "validation": validation or {},
        "generated_by": "npu-ci-bot phase3 (read-only facts; OpenCode notes; code validation)",
    }


def write_report_index(export_dir: Path) -> dict:
    """Scan ai-report-*.json and write index.json."""
    reports = []
    for p in sorted(export_dir.glob("ai-report-*.json")):
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            continue
        if d.get("date"):
            reports.append(
                {
                    "date": d["date"],
                    "number": (d.get("issue") or {}).get("number"),
                    "url": (d.get("issue") or {}).get("url"),
                    "status": (d.get("issue") or {}).get("state"),
                    "updated_at": (d.get("issue") or {}).get("updated_at") or d.get("generated_at"),
                }
            )
    reports.sort(key=lambda x: x["date"], reverse=True)
    index = {
        "available": bool(reports),
        "generated_at": _now(),
        "dates": [r["date"] for r in reports],
        "latest": reports[0]["date"] if reports else None,
        "source_issue_repo": "li159362/ascend-sglang-ci-bot",
        "issues": reports,
    }
    (export_dir / "index.json").write_text(json.dumps(index, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return index


def publish(args: Any) -> int:
    facts = json.loads(Path(args.facts).read_text(encoding="utf-8"))
    raw_notes = json.loads(Path(args.notes).read_text(encoding="utf-8"))
    clean, report = validate_notes(raw_notes, facts)
    if report.get("errors"):
        raise PublishError("notes validation failed; refusing to publish: " + "; ".join(report["errors"]))
    day = day_from_facts(facts)
    title = f"[CI Monitor] NPU Daily Report - {day}"
    body = render_issue(facts, clean, report, dry_run=False, model=args.model)
    issue_meta: dict = {"number": None, "url": None, "state": "draft", "updated_at": _now()}
    if not args.no_publish:
        client = IssueClient(args.repo)
        issue_meta = client.upsert_issue(title, body, args.label)
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / f"issue-{day}.md").write_text(body, encoding="utf-8")
    export_dir = Path(args.export_dir)
    export_dir.mkdir(parents=True, exist_ok=True)
    ai_report = build_ai_report(facts, clean, issue_meta, model=args.model, validation=report)
    # Read-only PR metadata enrichment (title/author/state) for Cause & Fix / PR author cards.
    try:
        meta = fetch_pr_metadata(ai_report.get("prs") or [], token=args.token if hasattr(args, "token") else None)
        ai_report = enrich_ai_report(ai_report, meta)
    except Exception:
        pass
    (export_dir / f"ai-report-{day}.json").write_text(json.dumps(ai_report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    index = write_report_index(export_dir)
    result = {"title": title, "issue": issue_meta, "no_publish": args.no_publish, "export": str(export_dir / f"ai-report-{day}.json"), "index": index}
    (out_dir / "publish-result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


def fetch_pr_metadata(prs: list[dict], token: str | None = None) -> dict[tuple[str, int], dict]:
    """Read-only GET of PR metadata (title/author/state) for the dashboard.

    Only GET requests; no PR writes, comments or reruns. A failed lookup leaves
    the PR as written by the agent (never invents metadata).
    """
    tok = token or _token()
    session = requests.Session()
    session.headers.update(
        {
            "Authorization": f"Bearer {tok}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "ascend-npu-ci-bot/phase3",
        }
    )
    out: dict[tuple[str, int], dict] = {}
    seen: set[tuple[str, int]] = set()
    for pr in prs:
        repo, num = pr.get("repo"), pr.get("number")
        if not repo or not isinstance(num, int) or (repo, num) in seen:
            continue
        seen.add((repo, num))
        try:
            r = session.get(f"https://api.github.com/repos/{repo}/pulls/{num}", timeout=30)
            if r.status_code != 200:
                continue
            d = r.json()
            user = (d.get("user") or {}).get("login")
            state = "merged" if d.get("merged_at") else str(d.get("state") or "open")
            out[(repo, num)] = {
                "title": d.get("title"),
                "author": user,
                "state": state,
                "merged_at": d.get("merged_at"),
                "url": d.get("html_url") or pr.get("url"),
            }
        except Exception:
            continue
    return out


def enrich_ai_report(ai: dict, meta: dict[tuple[str, int], dict]) -> dict:
    """Apply read-only PR metadata to ai.prs and rebuild the author board."""
    by_author: dict[str, dict] = {}
    for pr in ai.get("prs") or []:
        m = meta.get((pr.get("repo"), pr.get("number")))
        if m:
            for k in ("title", "author", "state", "merged_at", "url"):
                if m.get(k) is not None:
                    pr[k] = m[k]
        if pr.get("author"):
            a = by_author.setdefault(pr["author"], {"author": pr["author"], "causes": [], "fixes": []})
            (a["causes"] if pr.get("kind") in ("cause", "exposed") else a["fixes"]).append(
                {"number": pr.get("number"), "title": pr.get("title"), "url": pr.get("url")}
            )
    ai["board"] = {"window": ai.get("board", {}).get("window") or f"report {ai.get('date')}", "authors": list(by_author.values())}
    return ai
