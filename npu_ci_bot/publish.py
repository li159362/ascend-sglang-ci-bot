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

from .opencode_runtime import redact_secrets
from .phase2 import day_from_facts, render_issue, validate_notes
from .timeline import TimelineVerifier

ALLOWED_OWNER = "li159362"
FORBIDDEN_REPOS = {"sgl-project/sglang"}
BOT_LOGINS = {"github-actions[bot]"}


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


BOT_LOGINS = {"github-actions[bot]"}
COMMENT_FIELDS = ("author", "url", "body", "created_at", "updated_at", "is_bot")


def _is_bot_author(user: dict, bot_logins: set[str]) -> bool:
    login = str((user or {}).get("login") or "")
    utype = str((user or {}).get("type") or "")
    return utype == "Bot" or login.endswith("[bot]") or login in bot_logins


def fetch_issue_comments(
    repo: str,
    issue_number: int,
    *,
    token: str | None = None,
    session: requests.Session | None = None,
    include_bots: bool = False,
    bot_logins: set[str] | list[str] | None = None,
    per_page: int = 100,
    max_pages: int = 10,
) -> tuple[list[dict], dict]:
    """Read-only GET of issue comments for the dashboard.

    Only GET requests are issued.  Bot comments (GitHub App/bot accounts such as
    ``github-actions[bot]``) are excluded by default and counted in the returned
    meta; with ``include_bots=True`` they are included and clearly marked
    ``is_bot=true``.  No comment is ever posted, edited or deleted.  A failed
    request raises :class:`PublishError`; callers decide whether to degrade
    honestly (empty list + error) instead of inventing comments.
    """
    page_size = max(1, min(100, int(per_page)))
    pages = max(1, int(max_pages))
    if session is None:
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
    bots = set(BOT_LOGINS) | set(bot_logins or [])
    comments: list[dict] = []
    total = 0
    excluded_bot = 0
    excluded_logins: set[str] = set()
    for page in range(1, pages + 1):
        r = session.get(
            f"https://api.github.com/repos/{repo}/issues/{int(issue_number)}/comments",
            params={"per_page": page_size, "page": page},
            timeout=60,
        )
        if r.status_code >= 400:
            raise PublishError(f"GET issue comments failed: HTTP {r.status_code} {str(getattr(r, 'text', ''))[:300]}")
        try:
            data = r.json()
        except Exception as exc:
            raise PublishError(f"issue comments response was not JSON: {exc}") from exc
        if not isinstance(data, list):
            raise PublishError("issue comments response is not a list")
        if not data:
            break
        total += len(data)
        for c in data:
            if not isinstance(c, dict):
                continue
            user = c.get("user") or {}
            login = str(user.get("login") or "")
            is_bot = _is_bot_author(user, bots)
            if is_bot:
                excluded_logins.add(login or "(unknown bot)")
                if not include_bots:
                    excluded_bot += 1
                    continue
            url = str(c.get("html_url") or "")
            if not url:
                url = f"https://github.com/{repo}/issues/{int(issue_number)}#issuecomment-{c.get('id')}"
            comments.append(
                {
                    "author": login or "unknown",
                    "url": url,
                    "body": str(c.get("body") or ""),
                    "created_at": c.get("created_at"),
                    "updated_at": c.get("updated_at"),
                    "is_bot": is_bot,
                }
            )
        if len(data) < page_size:
            break
    meta = {
        "total": total,
        "included": len(comments),
        "excluded_bot": excluded_bot,
        "excluded_bot_logins": sorted(excluded_logins),
        "issue_number": int(issue_number),
        "include_bots": bool(include_bots),
    }
    return comments, meta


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

    def list_comments(self, issue_number: int, *, include_bots: bool = False) -> tuple[list[dict], dict]:
        """Read-only GET comments for this issue (never posts/edits comments)."""
        return fetch_issue_comments(
            self.repo,
            issue_number,
            session=self.session,
            include_bots=include_bots,
        )


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _notes_list(n: dict, single: str, plural: str) -> list[dict]:
    out: list[dict] = []
    if isinstance(n.get(single), dict):
        out.append(n[single])
    for item in n.get(plural) or []:
        if isinstance(item, dict):
            out.append(item)
    seen: set[Any] = set()
    deduped: list[dict] = []
    for item in out:
        key = (item.get("repo"), item.get("pr"), item.get("sha"))
        if key in seen:
            continue
        seen.add(key)
        deduped.append(item)
    return deduped


def _workflows_for_problem(facts: dict, pid: str) -> list[str]:
    fp = next((p for p in facts.get("problems") or [] if p.get("id") == pid), None) or {}
    wfs = [str(w) for w in (fp.get("workflows") or []) if w]
    if not wfs:
        scope_wf = (facts.get("scope") or {}).get("workflow")
        if scope_wf:
            wfs = [str(scope_wf)]
    return wfs


def build_ai_report(
    facts: dict,
    notes: dict,
    issue: dict,
    *,
    model: str | None = None,
    validation: dict | None = None,
    issue_comments: list[dict] | None = None,
    issue_comments_meta: dict | None = None,
) -> dict:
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

    prs: list[dict] = []
    seen_prs: set[tuple] = set()
    for pid, n in (notes.get("problems") or {}).items():
        if not isinstance(n, dict):
            continue
        wfs = _workflows_for_problem(facts, pid)
        primary_wf = wfs[0] if wfs else None

        def _add(entry: dict) -> None:
            key = (entry.get("problem_id"), entry.get("kind"), entry.get("repo"), entry.get("number"))
            if key in seen_prs:
                return
            seen_prs.add(key)
            prs.append(entry)

        for sus in _notes_list(n, "suspect", "suspects"):
            repo = sus.get("repo")
            num = sus.get("pr")
            _add(
                {
                    "problem_id": pid,
                    "kind": "cause",
                    "repo": repo,
                    "number": num,
                    "url": f"https://github.com/{repo}/pull/{num}",
                    "title": None,
                    "author": None,
                    "state": "open",
                    "confidence": sus.get("confidence"),
                    "evidence": sus.get("evidence"),
                    "workflow": primary_wf,
                    "workflows": wfs,
                }
            )
        for fix in _notes_list(n, "fix", "fixes"):
            repo = fix.get("repo")
            num = fix.get("pr")
            entry = {
                "problem_id": pid,
                "kind": "fix",
                "repo": repo,
                "number": num,
                "url": f"https://github.com/{repo}/pull/{num}",
                "title": None,
                "author": None,
                "state": "open",
                "confidence": None,
                "evidence": fix.get("evidence"),
                "workflow": primary_wf,
                "workflows": wfs,
            }
            if fix.get("depends_on_suspect") is not None:
                entry["depends_on_suspect"] = fix.get("depends_on_suspect")
            _add(entry)
        for fc in n.get("fix_candidates") or []:
            if not isinstance(fc, dict):
                continue
            repo = fc.get("repo")
            num = fc.get("pr")
            entry = {
                "problem_id": pid,
                "kind": "fix_candidate",
                "repo": repo,
                "number": num,
                "url": f"https://github.com/{repo}/pull/{num}",
                "title": None,
                "author": None,
                "state": "open",
                "confidence": None,
                "evidence": fc.get("evidence"),
                "candidate_reason": fc.get("candidate_reason"),
                "workflow": primary_wf,
                "workflows": wfs,
            }
            if fc.get("depends_on_suspect") is not None:
                entry["depends_on_suspect"] = fc.get("depends_on_suspect")
            _add(entry)

    # Author board: only entries with a known author; otherwise honest empty.
    by_author: dict[str, dict] = {}
    for pr in prs:
        if not pr.get("author"):
            continue
        a = by_author.setdefault(pr["author"], {"author": pr["author"], "causes": [], "fixes": []})
        (a["causes"] if pr["kind"] in ("cause", "exposed") else a["fixes"]).append(
            {"number": pr["number"], "title": pr.get("title"), "url": pr["url"]}
        )

    tldr = []
    for key in ("new", "better"):
        if day_notes.get(key):
            tldr.append(day_notes[key])
    tldr.extend(day_notes.get("more") or [])

    comments = list(issue_comments or [])
    cmeta = {"total": len(comments), "included": len(comments), "excluded_bot": 0}
    if issue_comments_meta:
        cmeta.update(issue_comments_meta)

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
        "issue_comments": comments,
        "issue_comments_meta": cmeta,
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


def _default_timeline(repo_dir: str | Path | None = None, token: str | None = None) -> TimelineVerifier:
    return TimelineVerifier(
        "sgl-project/sglang",
        repo_dir=repo_dir or os.environ.get("SGLANG_REPO_DIR"),
        token=token,
    )


def _safe_error(exc: Exception) -> str:
    return redact_secrets(str(exc))[:400]


def publish_report(
    facts: dict,
    raw_notes: dict,
    *,
    repo: str = "li159362/ascend-sglang-ci-bot",
    label: str = "ci-monitor",
    out_dir: str | Path,
    export_dir: str | Path,
    model: str | None = None,
    no_publish: bool = False,
    token: str | None = None,
    repo_dir: str | Path | None = None,
    timeline: Any = None,
    fetch_comments: bool = True,
) -> dict:
    """Validate notes (incl. timeline gate), publish the issue, export ai-report JSON.

    Writes only the personal bot repo issue (never sglang).  Comment ingestion is
    read-only GET after UPSERT; failures degrade to an empty list + recorded
    error, never fabricated comments.  Returns a result dict (no secrets).
    """
    verifier = timeline if timeline is not None else _default_timeline(repo_dir, token)
    clean, report = validate_notes(raw_notes, facts, timeline=verifier)
    if report.get("errors"):
        raise PublishError("notes validation failed; refusing to publish: " + "; ".join(report["errors"]))

    day = day_from_facts(facts)
    title = f"[CI Monitor] NPU Daily Report - {day}"
    body = render_issue(facts, clean, report, dry_run=False, model=model)
    issue_meta: dict = {"number": None, "url": None, "state": "draft", "updated_at": _now()}
    comments: list[dict] = []
    comments_meta: dict = {
        "total": 0,
        "included": 0,
        "excluded_bot": 0,
        "available": False,
        "reason": "no issue published" if no_publish else "comments not fetched",
    }
    comments_error: str | None = None
    if not no_publish:
        client = IssueClient(repo, token=token)
        issue_meta = client.upsert_issue(title, body, label)
        if fetch_comments and issue_meta.get("number") is not None:
            try:
                comments, comments_meta = client.list_comments(int(issue_meta["number"]))
            except Exception as exc:
                comments = []
                comments_error = _safe_error(exc)
                comments_meta = {
                    "total": 0,
                    "included": 0,
                    "excluded_bot": 0,
                    "available": False,
                    "issue_number": issue_meta.get("number"),
                    "error": comments_error,
                }

    out_path = Path(out_dir)
    out_path.mkdir(parents=True, exist_ok=True)
    (out_path / "issue.md").write_text(body, encoding="utf-8")
    (out_path / "notes.raw.json").write_text(json.dumps(raw_notes, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (out_path / "notes.json").write_text(json.dumps(clean, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (out_path / "validation.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    export_path = Path(export_dir)
    export_path.mkdir(parents=True, exist_ok=True)
    ai_report = build_ai_report(
        facts,
        clean,
        issue_meta,
        model=model,
        validation=report,
        issue_comments=comments,
        issue_comments_meta=comments_meta,
    )
    # Read-only PR metadata enrichment (title/author/state) for Cause & Fix / PR author cards.
    try:
        meta = fetch_pr_metadata(ai_report.get("prs") or [], token=token)
        ai_report = enrich_ai_report(ai_report, meta)
    except Exception:
        pass
    report_file = export_path / f"ai-report-{day}.json"
    report_file.write_text(json.dumps(ai_report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    index = write_report_index(export_path)
    return {
        "title": title,
        "day": day,
        "issue": issue_meta,
        "no_publish": no_publish,
        "export": str(report_file),
        "index": index,
        "issue_comments": comments,
        "issue_comments_meta": comments_meta,
        "comments_error": comments_error,
        "validation": report,
        "notes": clean,
        "ai_report": ai_report,
    }


def publish(args: Any) -> int:
    facts = json.loads(Path(args.facts).read_text(encoding="utf-8"))
    raw_notes = json.loads(Path(args.notes).read_text(encoding="utf-8"))
    result = publish_report(
        facts,
        raw_notes,
        repo=args.repo,
        label=args.label,
        out_dir=args.out_dir,
        export_dir=args.export_dir,
        model=args.model,
        no_publish=args.no_publish,
        token=getattr(args, "token", None),
        repo_dir=getattr(args, "repo_dir", None),
    )
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    public = {
        "title": result["title"],
        "issue": result["issue"],
        "no_publish": result["no_publish"],
        "export": result["export"],
        "index": result["index"],
        "issue_comments": result["issue_comments_meta"],
        "comments_error": result["comments_error"],
    }
    (out_dir / "publish-result.json").write_text(json.dumps(public, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(public, ensure_ascii=False, indent=2))
    return 0


def fetch_pr_metadata(prs: list[dict], token: str | None = None) -> dict[tuple[str, int], dict]:
    """Read-only GET of PR metadata (title/author/state) for the dashboard.

    Only GET requests; no PR writes, comments or reruns. A failed lookup leaves
    the PR as written by the agent (never invents metadata).
    """
    if not prs:
        return {}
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
