"""Read-only GitHub REST helpers for the NPU CI facts collector.

Only GET requests are implemented. No rerun, dispatch, issue, PR-comment or
other write calls exist in this module.
"""

from __future__ import annotations

import json
import os
import subprocess
import time
import urllib.parse
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import requests

API = "https://api.github.com"


class GitHubError(RuntimeError):
    pass


@dataclass
class GitHub:
    repo: str
    token: str | None = None
    cache_dir: Path | None = None
    timeout: int = 60
    max_retries: int = 2
    _cache: dict[str, Any] | None = None

    def __post_init__(self) -> None:
        if not self.token:
            self.token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
        if not self.token:
            try:
                self.token = subprocess.check_output(["gh", "auth", "token"], text=True, timeout=10).strip()
            except Exception:
                self.token = None
        self._cache = {}
        self._session = requests.Session()

    def _headers(self) -> dict[str, str]:
        h = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "ascend-npu-ci-bot/phase1",
        }
        if self.token:
            h["Authorization"] = f"Bearer {self.token}"
        return h

    def get(self, path: str, params: dict[str, Any] | None = None) -> Any:
        if not path.startswith("/"):
            path = "/" + path
        url = API + path
        if params:
            url += "?" + urllib.parse.urlencode({k: v for k, v in params.items() if v is not None})
        if url in self._cache:
            return self._cache[url]
        last: Exception | None = None
        for attempt in range(self.max_retries + 1):
            try:
                r = self._session.get(url, headers=self._headers(), timeout=self.timeout)
                if r.status_code in (429, 500, 502, 503, 504):
                    raise GitHubError(f"HTTP {r.status_code}")
                if r.status_code >= 400:
                    raise GitHubError(f"GET {path} failed: HTTP {r.status_code} {r.text[:300]}")
                data = r.json()
                self._cache[url] = data
                return data
            except GitHubError as exc:
                last = exc
                if "HTTP 4" in str(exc) and "HTTP 429" not in str(exc):
                    raise
                time.sleep(1 + attempt * 2)
            except Exception as exc:
                last = exc
                time.sleep(1 + attempt * 2)
        raise GitHubError(f"GET {path} failed: {last}")

    def get_all(self, path: str, params: dict[str, Any] | None = None, *, per_page: int = 100, max_pages: int = 20) -> list[Any]:
        out: list[Any] = []
        for page in range(1, max_pages + 1):
            p = dict(params or {})
            p.update({"per_page": per_page, "page": page})
            data = self.get(path, p)
            if not isinstance(data, list):
                raise GitHubError(f"GET {path} did not return a list")
            out.extend(data)
            if len(data) < per_page:
                break
        return out

    def get_log(self, job_id: int) -> str:
        """Return a job log as text. Cached locally if cache_dir is set."""
        if self.cache_dir:
            cache = self.cache_dir / "logs" / f"job-{job_id}.log"
            if cache.exists():
                return cache.read_text(encoding="utf-8", errors="replace")
        url = f"{API}/repos/{self.repo}/actions/jobs/{job_id}/logs"
        last: Exception | None = None
        for attempt in range(self.max_retries + 1):
            try:
                r = self._session.get(url, headers=self._headers(), timeout=max(self.timeout, 120), allow_redirects=True)
                if r.status_code in (429, 500, 502, 503, 504):
                    raise GitHubError(f"HTTP {r.status_code}")
                if r.status_code >= 400:
                    raise GitHubError(f"job log {job_id} failed: HTTP {r.status_code}")
                raw = r.content
                if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
                    text = raw.decode("utf-16", errors="replace")
                else:
                    text = raw.decode("utf-8-sig", errors="replace")
                if self.cache_dir:
                    cache = self.cache_dir / "logs" / f"job-{job_id}.log"
                    cache.parent.mkdir(parents=True, exist_ok=True)
                    cache.write_text(text, encoding="utf-8")
                return text
            except GitHubError as exc:
                last = exc
                if "HTTP 4" in str(exc) and "HTTP 429" not in str(exc):
                    raise
                time.sleep(1 + attempt * 2)
            except Exception as exc:
                last = exc
                time.sleep(1 + attempt * 2)
        raise GitHubError(f"job log {job_id} failed: {last}")

    def workflow_runs(self, workflow_file: str, *, event: str | None = None, branch: str | None = None, per_page: int = 30) -> list[dict]:
        data = self.get(
            f"/repos/{self.repo}/actions/workflows/{workflow_file}/runs",
            {"event": event, "branch": branch, "per_page": per_page},
        )
        return list(data.get("workflow_runs") or [])

    def run(self, run_id: int) -> dict:
        return self.get(f"/repos/{self.repo}/actions/runs/{run_id}")

    def run_jobs(self, run_id: int) -> list[dict]:
        out: list[dict] = []
        for page in range(1, 21):
            data = self.get(
                f"/repos/{self.repo}/actions/runs/{run_id}/jobs",
                {"per_page": 100, "page": page},
            )
            jobs = data.get("jobs") if isinstance(data, dict) else None
            if not isinstance(jobs, list):
                raise GitHubError("jobs response missing jobs list")
            out.extend(jobs)
            if len(jobs) < 100:
                break
        return out

    def compare(self, base: str, head: str) -> dict:
        return self.get(f"/repos/{self.repo}/compare/{base}...{head}")
