"""Suspect timeline gate: a blamed commit must be able to explain the first failure.

A suspect PR/commit is only accepted when the commit was introduced in the
``(last pass, first fail]`` window:

* it is an ancestor of the first-failing run's ``head_sha``;
* it was *not* already contained in the last-passing run's ``head_sha``;
* and (when known) its merge/commit time is not after the first failure.

Verification prefers a read-only local git cache (``git merge-base``) and falls
back to the read-only GitHub compare API.  When a merge/commit time is available
and ancestry cannot be resolved, the timestamp window is used as a fallback.
Anything that cannot be verified is rejected when a verifier is supplied (fail
closed).  This module performs no writes and never reruns/dispatches anything.
"""

from __future__ import annotations

import subprocess
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from .github import GitHub



@dataclass
class TimelineResult:
    ok: bool
    basis: str
    reason: str
    sha: str = ""
    pr: int | None = None
    merged_at: str | None = None
    first_fail_sha: str | None = None
    last_pass_sha: str | None = None
    first_fail_created_at: str | None = None
    last_pass_created_at: str | None = None
    details: dict[str, Any] = field(default_factory=dict)

    @property
    def status(self) -> str:
        return "accepted" if self.ok else "rejected"

    def as_report(self, problem_id: str) -> dict[str, Any]:
        return {
            "problem_id": problem_id,
            "pr": self.pr,
            "sha": self.sha,
            "status": self.status,
            "basis": self.basis,
            "reason": self.reason,
            "merged_at": self.merged_at,
            "first_fail_sha": self.first_fail_sha,
            "last_pass_sha": self.last_pass_sha,
        }


def _parse_time(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except Exception:
        return None


def _is_full_sha(value: Any) -> bool:
    s = str(value or "")
    return len(s) == 40 and all(c in "0123456789abcdef" for c in s.lower())


def _short(sha: Any) -> str:
    return str(sha or "")[:10]


class TimelineVerifier:
    """Read-only ancestry + merge-time lookup with local-cache/API fallback."""

    def __init__(
        self,
        repo: str = "sgl-project/sglang",
        *,
        compare_fn: Callable[[str, str], dict | None] | None = None,
        pr_lookup: Callable[[int], dict | None] | None = None,
        pr_meta: dict[Any, dict] | None = None,
        repo_dir: str | Path | None = None,
        gh: GitHub | None = None,
        token: str | None = None,
    ) -> None:
        self.repo = repo
        self.compare_fn = compare_fn
        self.pr_lookup = pr_lookup
        self.pr_meta = dict(pr_meta or {})
        self.repo_dir = Path(repo_dir) if repo_dir else None
        self._gh = gh
        self._token = token
        self._ancestor_cache: dict[tuple[str, str], bool | None] = {}
        self._pr_cache: dict[int, dict] = {}
        self._commit_cache: dict[str, dict] = {}

    # ---- read-only lookups ------------------------------------------------
    def _github(self) -> GitHub:
        if self._gh is None:
            self._gh = GitHub(self.repo, token=self._token)
        return self._gh

    def _local_is_ancestor(self, sha: str, head: str) -> bool | None:
        """Use a local read-only git object cache when both commits are present."""
        if not self.repo_dir or not self.repo_dir.is_dir():
            return None
        if not (_is_full_sha(sha) and _is_full_sha(head)):
            return None

        def _run(*args: str) -> subprocess.CompletedProcess:
            return subprocess.run(
                ["git", "-C", str(self.repo_dir), *args],
                capture_output=True,
                text=True,
                timeout=30,
                check=False,
            )

        # Missing objects (shallow/partial clone) fall back to the API; never fetch.
        for rev in (sha, head):
            if _run("cat-file", "-e", f"{rev}^{{commit}}").returncode != 0:
                return None
        proc = _run("merge-base", "--is-ancestor", sha, head)
        if proc.returncode == 0:
            return True
        if proc.returncode == 1:
            return False
        return None

    def _compare(self, base: str, head: str) -> dict | None:
        if self.compare_fn is not None:
            try:
                return self.compare_fn(base, head)
            except Exception:
                return None
        try:
            return self._github().compare(base, head)
        except Exception:
            return None

    def is_ancestor(self, sha: str, head: str) -> bool | None:
        """Return True/False, or None when ancestry cannot be established."""
        if not (_is_full_sha(sha) and _is_full_sha(head)):
            return False
        key = (sha.lower(), head.lower())
        if key in self._ancestor_cache:
            return self._ancestor_cache[key]
        local = self._local_is_ancestor(sha, head)
        if local is not None:
            self._ancestor_cache[key] = local
            return local
        data = self._compare(sha, head)
        result: bool | None
        if not isinstance(data, dict):
            result = None
        else:
            mb = (data.get("merge_base_commit") or {}).get("sha")
            status = str(data.get("status") or "")
            if mb and mb.lower() == sha.lower() and status in ("ahead", "identical"):
                result = True
            elif mb and mb.lower() != sha.lower():
                result = False
            elif status in ("behind", "diverged"):
                result = False
            else:
                result = None
        self._ancestor_cache[key] = result
        return result

    def _meta_for_pr(self, pr: int) -> dict | None:
        for key in ((self.repo, pr), (None, pr), pr, str(pr)):
            try:
                if key in self.pr_meta:
                    return self.pr_meta[key]
            except TypeError:
                continue
        return None

    def pr_info(self, pr: int) -> dict:
        """Read-only PR metadata (cached); empty dict when unavailable."""
        if pr in self._pr_cache:
            return self._pr_cache[pr]
        meta = self._meta_for_pr(pr)
        if meta is not None:
            self._pr_cache[pr] = dict(meta)
            return self._pr_cache[pr]
        out: dict = {}
        if self.pr_lookup is not None:
            try:
                out = dict(self.pr_lookup(pr) or {})
            except Exception:
                out = {}
        else:
            try:
                out = dict(
                    self._github().get(f"/repos/{self.repo}/pulls/{pr}") or {}
                )
            except Exception:
                out = {}
        self._pr_cache[pr] = out
        return out

    def commit_info(self, sha: str) -> dict:
        if sha in self._commit_cache:
            return self._commit_cache[sha]
        out: dict = {}
        try:
            out = dict(self._github().get(f"/repos/{self.repo}/commits/{sha}") or {})
        except Exception:
            out = {}
        self._commit_cache[sha] = out
        return out

    def merged_at(self, pr: int | None = None, sha: str | None = None) -> str | None:
        """PR merge time, falling back to the commit date; None when unknown."""
        if isinstance(pr, int):
            info = self.pr_info(pr)
            merged = info.get("merged_at")
            if merged:
                return str(merged)
        if sha:
            commit = self.commit_info(sha)
            c = (commit.get("commit") or {}) if commit else {}
            for key in ("committer", "author"):
                date = (c.get(key) or {}).get("date")
                if date:
                    return str(date)
        return None

    # ---- decision ---------------------------------------------------------
    def verify(self, suspect: dict, problem: dict) -> TimelineResult:
        return verify_suspect_timeline(suspect, problem, self)


def _result(
    suspect: dict,
    problem: dict,
    *,
    ok: bool,
    basis: str,
    reason: str,
    merged_at: str | None = None,
    extra: dict | None = None,
) -> TimelineResult:
    first = problem.get("first_seen") or {}
    last = problem.get("last_pass") or {}
    return TimelineResult(
        ok=ok,
        basis=basis,
        reason=reason,
        sha=str(suspect.get("sha") or ""),
        pr=suspect.get("pr") if isinstance(suspect.get("pr"), int) else None,
        merged_at=merged_at,
        first_fail_sha=first.get("head_sha"),
        last_pass_sha=last.get("head_sha"),
        first_fail_created_at=first.get("created_at"),
        last_pass_created_at=last.get("created_at"),
        details=extra or {},
    )


def _verify_with_facts_only(suspect: dict, problem: dict) -> TimelineResult:
    """Best-effort check when no verifier is injected (draft/direct validation).

    This can only use facts already in the facts JSON.  Publishing/exporting
    always injects a :class:`TimelineVerifier` so the gate is authoritative.
    """
    sha = str(suspect.get("sha") or "")
    first = problem.get("first_seen") or {}
    last = problem.get("last_pass") or {}
    first_sha = first.get("head_sha")
    last_sha = last.get("head_sha")
    first_at = first.get("created_at")
    last_at = last.get("created_at")
    merged_at = str(suspect.get("merged_at") or "") or None
    merged_dt, first_dt, last_dt = _parse_time(merged_at), _parse_time(first_at), _parse_time(last_at)

    if merged_dt and first_dt and merged_dt > first_dt:
        return _result(
            suspect,
            problem,
            ok=False,
            basis="merged_after_first_fail",
            reason=(
                f"merged {merged_at} after first failure {first_at}; "
                f"commit {_short(sha)} cannot explain the first failure"
            ),
            merged_at=merged_at,
        )

    cmp = problem.get("compare") or {}
    commits = [c.get("sha") for c in (cmp.get("commits") or []) if isinstance(c, dict)]
    in_range = bool(cmp.get("base") == last_sha and cmp.get("head") == first_sha)
    if commits and sha in commits:
        return _result(
            suspect,
            problem,
            ok=True,
            basis="facts_compare",
            reason="commit is listed in the facts last-pass..first-fail compare range",
            merged_at=merged_at,
        )
    if in_range and commits and not cmp.get("commits_truncated") and sha not in commits:
        return _result(
            suspect,
            problem,
            ok=False,
            basis="not_in_compare_range",
            reason=(
                f"commit {_short(sha)} is not in the complete facts compare range "
                f"{_short(last_sha)}...{_short(first_sha)}"
            ),
            merged_at=merged_at,
        )
    if not first_sha and not last_sha:
        return _result(
            suspect,
            problem,
            ok=True,
            basis="unverified",
            reason="no timeline SHAs in facts; no verifier supplied",
            merged_at=merged_at,
        )
    return _result(
        suspect,
        problem,
        ok=True,
        basis="unverified",
        reason="facts alone do not establish ancestry; publish injects a verifier",
        merged_at=merged_at,
    )


def verify_suspect_timeline(
    suspect: dict,
    problem: dict,
    verifier: TimelineVerifier | None = None,
) -> TimelineResult:
    """Validate one suspect against the problem's last-pass/first-fail timeline."""
    if verifier is None:
        return _verify_with_facts_only(suspect, problem)

    sha = str(suspect.get("sha") or "")
    pr = suspect.get("pr") if isinstance(suspect.get("pr"), int) else None
    first = problem.get("first_seen") or {}
    last = problem.get("last_pass") or {}
    first_sha = first.get("head_sha")
    last_sha = last.get("head_sha")
    first_at = first.get("created_at")
    last_at = last.get("created_at")

    if not first_sha and not first_at:
        return _result(
            suspect,
            problem,
            ok=False,
            basis="missing_first_fail",
            reason="facts have no first-seen head SHA/time; cannot verify suspect timeline",
        )

    merged_at = verifier.merged_at(pr=pr, sha=sha)
    merged_dt = _parse_time(merged_at)
    first_dt = _parse_time(first_at)
    last_dt = _parse_time(last_at)

    anc_first = verifier.is_ancestor(sha, first_sha) if first_sha else None
    anc_last = verifier.is_ancestor(sha, last_sha) if last_sha else None

    # A merge/commit time after the first failure is decisive: the commit was
    # not yet in the first-failing run, regardless of what later ancestry says.
    if merged_dt and first_dt and merged_dt > first_dt:
        ancestor_note = ""
        if anc_first is False:
            ancestor_note = f"; commit {_short(sha)} is not an ancestor of first-fail commit {_short(first_sha)}"
        return _result(
            suspect,
            problem,
            ok=False,
            basis="merged_after_first_fail",
            reason=(
                f"merged {merged_at} after first failure {first_at}{ancestor_note}; "
                "commit cannot explain the first failure"
            ),
            merged_at=merged_at,
            extra={"ancestor_of_first_fail": anc_first, "ancestor_of_last_pass": anc_last},
        )

    if merged_dt and last_dt and merged_dt <= last_dt:
        return _result(
            suspect,
            problem,
            ok=False,
            basis="merged_before_last_pass",
            reason=(
                f"merged {merged_at} at or before the last pass {last_at}; "
                "commit was already present at the last pass"
            ),
            merged_at=merged_at,
            extra={"ancestor_of_first_fail": anc_first, "ancestor_of_last_pass": anc_last},
        )

    if anc_first is False:
        return _result(
            suspect,
            problem,
            ok=False,
            basis="not_ancestor_of_first_fail",
            reason=(
                f"commit {_short(sha)} is not an ancestor of first-fail commit "
                f"{_short(first_sha)}"
                + (f" (merged {merged_at}, first failure {first_at})" if merged_at else "")
            ),
            merged_at=merged_at,
            extra={"ancestor_of_first_fail": anc_first, "ancestor_of_last_pass": anc_last},
        )

    if anc_first is True:
        if last_sha:
            if anc_last is True:
                return _result(
                    suspect,
                    problem,
                    ok=False,
                    basis="already_present_at_last_pass",
                    reason=(
                        f"commit {_short(sha)} is already an ancestor of last-pass commit "
                        f"{_short(last_sha)}; it cannot explain a new failure"
                    ),
                    merged_at=merged_at,
                    extra={"ancestor_of_first_fail": anc_first, "ancestor_of_last_pass": anc_last},
                )
            if anc_last is False or (merged_dt and last_dt and merged_dt > last_dt):
                return _result(
                    suspect,
                    problem,
                    ok=True,
                    basis="ancestor",
                    reason=(
                        f"commit {_short(sha)} is an ancestor of first-fail commit "
                        f"{_short(first_sha)} and was not present at last-pass commit {_short(last_sha)}"
                    ),
                    merged_at=merged_at,
                    extra={"ancestor_of_first_fail": anc_first, "ancestor_of_last_pass": anc_last},
                )
            return _result(
                suspect,
                problem,
                ok=False,
                basis="last_pass_unknown",
                reason=(
                    f"commit {_short(sha)} is an ancestor of the first failure, but ancestry at "
                    f"last-pass commit {_short(last_sha)} is unknown; fail closed"
                ),
                merged_at=merged_at,
                extra={"ancestor_of_first_fail": anc_first, "ancestor_of_last_pass": anc_last},
            )
        return _result(
            suspect,
            problem,
            ok=True,
            basis="ancestor_of_first_fail",
            reason=(
                f"commit {_short(sha)} is an ancestor of first-fail commit {_short(first_sha)}; "
                "no last-pass run exists in facts"
            ),
            merged_at=merged_at,
            extra={"ancestor_of_first_fail": anc_first, "ancestor_of_last_pass": anc_last},
        )

    # Ancestry could not be established: fall back to the merge-time window.
    if merged_dt and first_dt:
        if last_dt:
            if last_dt < merged_dt <= first_dt:
                return _result(
                    suspect,
                    problem,
                    ok=True,
                    basis="merged_between",
                    reason=(
                        f"ancestry unavailable; merged {merged_at} between last pass {last_at} "
                        f"and first failure {first_at}"
                    ),
                    merged_at=merged_at,
                    extra={"ancestor_of_first_fail": anc_first, "ancestor_of_last_pass": anc_last},
                )
            return _result(
                suspect,
                problem,
                ok=False,
                basis="outside_window",
                reason=(
                    f"ancestry unavailable and merge time {merged_at} is outside "
                    f"last pass {last_at} .. first failure {first_at}"
                ),
                merged_at=merged_at,
                extra={"ancestor_of_first_fail": anc_first, "ancestor_of_last_pass": anc_last},
            )
        if merged_dt <= first_dt:
            return _result(
                suspect,
                problem,
                ok=True,
                basis="merged_before_first_fail",
                reason=(
                    f"ancestry unavailable; merged {merged_at} no later than first failure {first_at}; "
                    "no last-pass run exists"
                ),
                merged_at=merged_at,
                extra={"ancestor_of_first_fail": anc_first, "ancestor_of_last_pass": anc_last},
            )

    return _result(
        suspect,
        problem,
        ok=False,
        basis="timeline_unverified",
        reason=(
            "could not verify timeline: ancestry and merge/commit time are unavailable "
            f"for commit {_short(sha)}"
        ),
        merged_at=merged_at,
        extra={"ancestor_of_first_fail": anc_first, "ancestor_of_last_pass": anc_last},
    )
