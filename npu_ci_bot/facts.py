"""Phase 1 facts / ledger for the two NPU nightly workflows.

Read-only GitHub data -> deterministic test-level facts. No AI and no writes.
"""

from __future__ import annotations

import hashlib
import re
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable

from .config import ScopeConfig, WorkflowConfig
from .github import GitHub, GitHubError
from .logs import ParseResult, normalize_test_path, parse_job_log

FAILED_CONCLUSIONS = {"failure", "timed_out"}
HARDWARE_RE = re.compile(r"(?:^|[-_/ ])a([235])(?:$|[-_/ ]|\))", re.I)


def iso(dt: datetime | None = None) -> str:
    return (dt or datetime.now(timezone.utc)).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_created(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def base_job_name(name: str) -> str:
    # Reusable-workflow jobs look like:
    #   "pr-test-npu / extra-a-test-npu"            -> extra-a-test-npu
    #   "nightly-test-8-npu-a3 / nightly-test-8-npu-a3 (0)" -> nightly-test-8-npu-a3
    # Multi-node: "multi-node-poc (case, ...) / case" -> case.
    text = name.strip()
    if " / " in text:
        text = text.rsplit(" / ", 1)[-1].strip()
    return re.sub(r"\s+\(\d+\)$", "", text).strip()


def job_hardware(name: str) -> str | None:
    m = HARDWARE_RE.search(name)
    if m:
        return f"a{m.group(1)}"
    if "multi-node" in name:
        # Current multi-node jobs run on the A3 image; this matches P-11.
        return "a3"
    return None


def normalize_error(error: str | None) -> str:
    text = (error or "").strip().lower()
    text = re.sub(r"0x[0-9a-f]+", "0x#", text)
    text = re.sub(r"\d+(?:\.\d+)?", "#", text)
    text = re.sub(r"\s+", " ", text)
    return text[:240]


def problem_key(prefix: str, hash_len: int, kind: str, *parts: str | None) -> str:
    raw = "|".join([kind, *[p or "" for p in parts]])
    return prefix + hashlib.sha1(raw.encode("utf-8")).hexdigest()[:hash_len]


def _run_fact(run: dict, workflow: WorkflowConfig) -> dict:
    return {
        "id": run.get("id"),
        "workflow": workflow.api_name,
        "event": run.get("event"),
        "branch": run.get("head_branch"),
        "head_sha": run.get("head_sha"),
        "created_at": run.get("created_at"),
        "conclusion": run.get("conclusion"),
        "status": run.get("status"),
        "run_attempt": run.get("run_attempt"),
        "html_url": run.get("html_url"),
    }


def _job_fact(job: dict, run_id: int) -> dict:
    name = str(job.get("name") or "")
    return {
        "id": job.get("id"),
        "run_id": run_id,
        "name": name,
        "base_name": base_job_name(name),
        "hardware": job_hardware(name),
        "conclusion": job.get("conclusion"),
        "status": job.get("status"),
        "started_at": job.get("started_at"),
        "completed_at": job.get("completed_at"),
        "html_url": job.get("html_url"),
    }


def _job_error_hint(parsed: ParseResult, job_name: str) -> str:
    if parsed.infra:
        return parsed.infra[0][:400]
    if parsed.notes:
        return parsed.notes[0][:400]
    return "job failed but no test-level failure parsed"


class FactsBuilder:
    def __init__(
        self,
        cfg: ScopeConfig,
        gh: GitHub,
        *,
        history_runs: int | None = None,
        max_history_logs: int | None = None,
    ) -> None:
        self.cfg = cfg
        self.gh = gh
        self.history_runs = cfg.history_runs if history_runs is None else max(0, int(history_runs))
        self.max_history_logs = cfg.max_history_logs if max_history_logs is None else max(0, int(max_history_logs))
        self.warnings: list[str] = []
        self._jobs_cache: dict[int, list[dict]] = {}
        self._logs_cache: dict[int, ParseResult] = {}
        self._history_logs = 0

    # ---- GitHub helpers -------------------------------------------------
    def jobs(self, run_id: int) -> list[dict]:
        if run_id not in self._jobs_cache:
            try:
                self._jobs_cache[run_id] = self.gh.run_jobs(run_id)
            except GitHubError as exc:
                self.warnings.append(f"run {run_id}: could not list jobs: {exc}")
                self._jobs_cache[run_id] = []
        return self._jobs_cache[run_id]

    def parsed_log(self, job: dict, *, history: bool = False) -> ParseResult | None:
        jid = job.get("id")
        if jid in self._logs_cache:
            return self._logs_cache[jid]
        if history and self._history_logs >= self.max_history_logs:
            self.warnings.append(f"history log cap reached ({self.max_history_logs}); job {jid} treated as unknown")
            self._logs_cache[jid] = ParseResult(infra=["history log not fetched (cap)"])
            return self._logs_cache[jid]
        try:
            text = self.gh.get_log(int(jid))
        except Exception as exc:
            self.warnings.append(f"job {jid}: log unavailable: {exc}")
            self._logs_cache[jid] = ParseResult(infra=["log unavailable"])
            return self._logs_cache[jid]
        if history:
            self._history_logs += 1
        parsed = parse_job_log(text, job_name=str(job.get("name") or ""))
        self._logs_cache[jid] = parsed
        return parsed

    def target_run(self, workflow: WorkflowConfig, run_id: int | None) -> dict:
        if run_id is not None:
            run = self.gh.run(run_id)
            return run
        runs = self.gh.workflow_runs(workflow.api_name, event=workflow.event, branch=workflow.branch, per_page=50)
        now = datetime.now(timezone.utc)
        cutoff = now - timedelta(days=self.cfg.lookback_days)
        comparable: list[dict] = []
        for r in runs:
            created = parse_created(r.get("created_at"))
            if r.get("status") != "completed":
                continue
            if r.get("event") != workflow.event or r.get("head_branch") != workflow.branch:
                continue
            if created and created < cutoff:
                continue
            comparable.append(r)
        failed = [r for r in comparable if r.get("conclusion") in FAILED_CONCLUSIONS]
        if failed:
            return sorted(failed, key=lambda r: r.get("created_at") or "", reverse=True)[0]
        if comparable:
            self.warnings.append("no failed run in lookback; using latest completed run")
            return sorted(comparable, key=lambda r: r.get("created_at") or "", reverse=True)[0]
        raise GitHubError("no comparable completed runs found")

    def history_run_list(self, workflow: WorkflowConfig, target: dict) -> list[dict]:
        runs = self.gh.workflow_runs(workflow.api_name, event=workflow.history_event, branch=workflow.history_branch, per_page=50)
        target_created = target.get("created_at") or ""
        out = []
        for r in runs:
            if r.get("status") != "completed":
                continue
            if r.get("event") != workflow.history_event or r.get("head_branch") != workflow.history_branch:
                continue
            if (r.get("created_at") or "") > target_created:
                continue
            out.append(r)
        out.sort(key=lambda r: r.get("created_at") or "")
        if not any(r.get("id") == target.get("id") for r in out):
            out.append(target)
            out.sort(key=lambda r: r.get("created_at") or "")
        return out[-self.history_runs :] if self.history_runs else []

    def history_status(
        self,
        file: str,
        function: str | None,
        job_bases: set[str],
        runs: list[dict],
        target_run_id: int,
    ) -> list[dict]:
        """Return per-run status (oldest -> newest): fail / pass / unknown."""
        entries: list[dict] = []
        for run in runs:
            rid = run.get("id")
            jobs = self.jobs(rid)
            matching = [j for j in jobs if base_job_name(str(j.get("name") or "")) in job_bases]
            status = "unknown"
            reason = "no matching job in run"
            if rid == target_run_id:
                matching = [j for j in matching if j.get("conclusion") in FAILED_CONCLUSIONS or j.get("conclusion") == "success"]
            success = [j for j in matching if j.get("conclusion") == "success"]
            failed = [j for j in matching if j.get("conclusion") in FAILED_CONCLUSIONS]
            if rid == target_run_id and failed:
                # In the target run, a test failure wins over any other job
                # sharing the base name; fall through to the failure branch.
                success = []
            if success:
                status, reason = "pass", "matching job succeeded"
            elif failed:
                found_fail = False
                parsed_any = False
                for job in failed:
                    parsed = self.parsed_log(job, history=True)
                    if parsed is None:
                        continue
                    if parsed.tests or parsed.infra:
                        parsed_any = True
                    if any(t.file == file and (t.function or None) == (function or None) for t in parsed.tests):
                        found_fail = True
                        break
                if found_fail:
                    status, reason = "fail", "same test failed"
                elif parsed_any:
                    status, reason = "unknown", "job failed but same test was not found in parsed log"
                else:
                    status, reason = "unknown", "failed job log had no parsed test/infra rows"
            elif matching:
                status, reason = "unknown", "matching job skipped/cancelled"
            entries.append(
                {
                    "run_id": rid,
                    "created_at": run.get("created_at"),
                    "head_sha": run.get("head_sha"),
                    "conclusion": run.get("conclusion"),
                    "status": status,
                    "reason": reason,
                    "html_url": run.get("html_url"),
                }
            )
        return entries

    def episode(self, history: list[dict], target_run_id: int) -> dict:
        """Find the current failure episode ending at the target run."""
        idx = next((i for i, h in enumerate(history) if h.get("run_id") == target_run_id), len(history) - 1)
        if idx < 0:
            return {}
        first_fail = idx
        occurrences = 0
        last_pass: dict | None = None
        for i in range(idx, -1, -1):
            st = history[i].get("status")
            if st == "fail":
                first_fail = i
                occurrences += 1
            elif st == "pass":
                last_pass = history[i]
                break
        earlier_fail = any(h.get("status") == "fail" for h in history[:first_fail])
        if first_fail == 0:
            status = "new"
        elif earlier_fail:
            status = "back"
        else:
            status = "new" if first_fail == idx and occurrences == 1 else "continuing"
        if occurrences > 1:
            status = "continuing"
        return {
            "status": status,
            "first_fail": history[first_fail] if first_fail < len(history) else None,
            "last_pass": last_pass,
            "occurrences": occurrences,
        }

    def compare(self, last_pass: dict | None, first_fail: dict | None) -> dict | None:
        if not last_pass or not first_fail:
            return None
        base, head = last_pass.get("head_sha"), first_fail.get("head_sha")
        if not base or not head or base == head:
            return None
        try:
            data = self.gh.compare(base, head)
        except Exception as exc:
            self.warnings.append(f"compare {base[:8]}...{head[:8]} unavailable: {exc}")
            return None
        commits = data.get("commits") or []
        return {
            "base": base,
            "head": head,
            "total_commits": data.get("total_commits", len(commits)),
            "compare_url": data.get("html_url"),
            "commits": [
                {
                    "sha": c.get("sha"),
                    "message": (c.get("commit", {}).get("message") or "").split("\n")[0][:200],
                    "date": c.get("commit", {}).get("author", {}).get("date"),
                    "html_url": c.get("html_url"),
                }
                for c in commits[:20]
            ],
            "commits_truncated": len(commits) > 20,
        }

    # ---- build ----------------------------------------------------------
    def build(self, workflow: WorkflowConfig, run_id: int | None = None) -> dict:
        target = self.target_run(workflow, run_id)
        run_id_i = int(target["id"])
        run_fact = _run_fact(target, workflow)
        jobs = self.jobs(run_id_i)
        target_jobs = [j for j in jobs if j.get("conclusion") in FAILED_CONCLUSIONS and not self.cfg.is_excluded_job(str(j.get("name") or ""))]
        excluded = [j for j in jobs if self.cfg.is_excluded_job(str(j.get("name") or ""))]
        job_facts: list[dict] = []
        test_events: list[dict] = []
        infra_events: list[dict] = []

        for job in target_jobs:
            jf = _job_fact(job, run_id_i)
            parsed = self.parsed_log(job)
            if parsed is None:
                parsed = ParseResult(infra=["log unavailable"])
            jf["tests"] = [
                {"file": t.file, "function": t.function, "error": t.error, "attempts": t.attempts}
                for t in parsed.tests
            ]
            jf["infra"] = parsed.infra
            jf["problem_ids"] = []
            job_facts.append(jf)
            for t in parsed.tests:
                test_events.append(
                    {
                        "job": jf,
                        "file": t.file,
                        "function": t.function,
                        "error": t.error,
                        "attempts": t.attempts,
                        "errors": t.errors,
                        "excerpt": t.excerpt,
                        "line": t.line,
                    }
                )
            if not parsed.tests:
                infra_events.append(
                    {
                        "job": jf,
                        "error": _job_error_hint(parsed, str(job.get("name") or "")),
                        "infra": parsed.infra,
                    }
                )

        target_bases = {jf["base_name"] for jf in job_facts}
        history_runs = self.history_run_list(workflow, target) if self.history_runs else []
        problems: list[dict] = []
        by_key: dict[str, dict] = {}

        # Group test failures by key (file, function, normalized error).
        for ev in test_events:
            key = problem_key(
                self.cfg.problem_prefix,
                self.cfg.problem_hash_length,
                "test",
                ev["file"],
                ev["function"],
                normalize_error(ev["error"]),
            )
            p = by_key.get(key)
            if p is None:
                title = f"{ev['file'].split('/')[-1]}" + (f"::{ev['function']}" if ev["function"] else "")
                p = {
                    "id": key,
                    "key": key,
                    "kind": "test",
                    "title": title,
                    "files": [ev["file"]],
                    "functions": [ev["function"]] if ev["function"] else [],
                    "errors": [],
                    "attempts": 0,
                    "jobs": [],
                    "evidence": [],
                    "status": "new",
                    "first_seen": run_fact,
                    "last_seen": run_fact,
                }
                by_key[key] = p
                problems.append(p)
            if ev["error"] and ev["error"] not in p["errors"]:
                p["errors"].append(ev["error"])
            p["attempts"] = max(p["attempts"], ev["attempts"])
            if ev["job"]["id"] not in [j["id"] for j in p["jobs"]]:
                p["jobs"].append(
                    {
                        "id": ev["job"]["id"],
                        "name": ev["job"]["name"],
                        "base_name": ev["job"]["base_name"],
                        "hardware": ev["job"]["hardware"],
                        "html_url": ev["job"]["html_url"],
                    }
                )
                ev["job"]["problem_ids"].append(key)
            if ev["job"]["html_url"] and ev["job"]["html_url"] not in p["evidence"]:
                p["evidence"].append(ev["job"]["html_url"])

        for p in problems:
            file = p["files"][0]
            fn = p["functions"][0] if p["functions"] else None
            problem_bases = {jb.get("base_name") for jb in p.get("jobs") or [] if jb.get("base_name")}
            hist = self.history_status(file, fn, problem_bases or target_bases, history_runs, run_id_i) if history_runs else []
            ep = self.episode(hist, run_id_i) if hist else {}
            p["history"] = hist
            p["episode"] = ep
            if ep.get("first_fail"):
                p["first_seen"] = {
                    "run_id": ep["first_fail"].get("run_id"),
                    "created_at": ep["first_fail"].get("created_at"),
                    "head_sha": ep["first_fail"].get("head_sha"),
                    "html_url": ep["first_fail"].get("html_url"),
                }
            p["status"] = ep.get("status", "new")
            p["last_pass"] = {
                "run_id": ep["last_pass"].get("run_id"),
                "created_at": ep["last_pass"].get("created_at"),
                "head_sha": ep["last_pass"].get("head_sha"),
                "html_url": ep["last_pass"].get("html_url"),
            } if ep.get("last_pass") else None
            p["occurrences"] = ep.get("occurrences", 1)
            p["compare"] = self.compare(ep.get("last_pass"), ep.get("first_fail"))
            if p["compare"] and p["compare"].get("compare_url"):
                p["evidence"].append(p["compare"]["compare_url"])
            if p["first_seen"].get("head_sha"):
                p["evidence"].append(
                    f"https://github.com/{self.cfg.repo}/blob/{p['first_seen']['head_sha']}/{file}"
                )
            if p["last_pass"] and p["last_pass"].get("html_url"):
                p["evidence"].append(p["last_pass"]["html_url"])

        # Infra facts: failed jobs without any parsed test.
        for ev in infra_events:
            key = problem_key(
                self.cfg.problem_prefix,
                self.cfg.problem_hash_length,
                "infra",
                ev["job"]["base_name"],
                normalize_error(ev["error"]),
            )
            p = by_key.get(key)
            if p is None:
                p = {
                    "id": key,
                    "key": key,
                    "kind": "infra",
                    "title": f"{ev['job']['base_name']} — {ev['error'][:80]}",
                    "files": [],
                    "functions": [],
                    "errors": [ev["error"]],
                    "attempts": 1,
                    "jobs": [],
                    "evidence": [],
                    "status": "new",
                    "first_seen": run_fact,
                    "last_seen": run_fact,
                    "history": [],
                    "episode": {},
                }
                by_key[key] = p
                problems.append(p)
            p["jobs"].append(
                {
                    "id": ev["job"]["id"],
                    "name": ev["job"]["name"],
                    "base_name": ev["job"]["base_name"],
                    "hardware": ev["job"]["hardware"],
                    "html_url": ev["job"]["html_url"],
                }
            )
            ev["job"]["problem_ids"].append(key)
            if ev["job"]["html_url"]:
                p["evidence"].append(ev["job"]["html_url"])

        problems.sort(key=lambda p: (0 if p["kind"] == "test" else 1, p["id"]))
        return {
            "schema_version": "phase1-facts-v1",
            "generated_at": iso(),
            "repo": self.cfg.repo,
            "scope": {
                "workflow": workflow.api_name,
                "event": workflow.event,
                "branch": workflow.branch,
                "target_run_id": run_id_i,
                "history_runs": len(history_runs),
                "history_event": workflow.history_event,
                "history_branch": workflow.history_branch,
                "read_only": True,
                "auto_rerun": False,
            },
            "target_run": run_fact,
            "runs": [_run_fact(r, workflow) for r in history_runs],
            "jobs": job_facts,
            "excluded_jobs": [_job_fact(j, run_id_i) for j in excluded],
            "problems": problems,
            "summary": {
                "failed_jobs": len(target_jobs),
                "test_problems": sum(1 for p in problems if p["kind"] == "test"),
                "infra_problems": sum(1 for p in problems if p["kind"] == "infra"),
                "problem_status": {s: sum(1 for p in problems if p["status"] == s) for s in sorted({p["status"] for p in problems})},
            },
            "warnings": sorted(set(self.warnings)),
            "sources": [
                f"https://github.com/{self.cfg.repo}/actions/runs/{run_id_i}",
                f"https://api.github.com/repos/{self.cfg.repo}/actions/runs/{run_id_i}",
            ],
        }
