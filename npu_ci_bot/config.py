"""Configuration for the Phase 1 facts/ledger collector.

The defaults live in ``config/scope.yml`` so scope (workflows, lookback, skip
patterns, history size) is data, not code.  Nothing here performs I/O.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable

import yaml

DEFAULT_CONFIG_PATH = Path(__file__).resolve().parent.parent / "config" / "scope.yml"


class ConfigError(ValueError):
    """Invalid or missing configuration."""


@dataclass(frozen=True)
class WorkflowConfig:
    path: str
    name: str = ""
    kind: str = "nightly"
    event: str = "schedule"
    branch: str = "main"
    history_event: str = "schedule"
    history_branch: str = "main"

    @property
    def api_name(self) -> str:
        """The file name accepted by the GitHub workflow-runs endpoint."""
        return self.path.rsplit("/", 1)[-1]

    @property
    def label(self) -> str:
        return self.path.rsplit("/", 1)[-1]

    @property
    def has_comparable_history(self) -> bool:
        return bool(self.history_event and self.history_branch)


@dataclass(frozen=True)
class ScopeConfig:
    repo: str
    workflows: tuple[WorkflowConfig, ...]
    lookback_days: int = 7
    history_runs: int = 15
    failed_conclusions: tuple[str, ...] = ("failure", "timed_out")
    non_result_conclusions: tuple[str, ...] = ("cancelled", "skipped", "neutral", "stale")
    max_log_bytes: int = 64 * 1024 * 1024
    max_history_logs: int = 80
    cache_dir: str = ".cache/npu-ci-bot"
    exclude_job_exact: tuple[str, ...] = ("check-all-jobs",)
    exclude_job_patterns: tuple[str, ...] = ()
    problem_prefix: str = "R"
    problem_hash_length: int = 8
    candidate_commits: bool = True
    max_candidate_commits: int = 20
    _exclude_re: tuple[re.Pattern[str], ...] = field(default=(), repr=False, compare=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "_exclude_re", tuple(re.compile(p) for p in self.exclude_job_patterns))

    def workflow_for_path(self, path: str | None) -> WorkflowConfig | None:
        if not path:
            return None
        norm = path.replace("\\", "/").lstrip("./")
        for wf in self.workflows:
            if wf.path.lstrip("./") == norm or wf.api_name == norm:
                return wf
        return None

    def select_workflows(self, selectors: Iterable[str] | None) -> list[WorkflowConfig]:
        """Filter configured workflows by path, file name, name or kind."""
        if not selectors:
            return list(self.workflows)
        wanted = {s.strip() for s in selectors if s and s.strip()}
        out: list[WorkflowConfig] = []
        for wf in self.workflows:
            labels = {wf.path, wf.api_name, wf.name, wf.kind}
            if labels & wanted:
                out.append(wf)
        if not out:
            raise ConfigError(f"no configured workflow matches: {', '.join(sorted(wanted))}")
        return out

    def is_excluded_job(self, name: str) -> bool:
        if name in self.exclude_job_exact:
            return True
        return any(rx.search(name) for rx in self._exclude_re)


def _as_tuple(value: object, name: str) -> tuple[str, ...]:
    if value is None:
        return ()
    if not isinstance(value, (list, tuple)):
        raise ConfigError(f"{name} must be a list")
    return tuple(str(v) for v in value)


def load_config(path: str | Path | None = None) -> ScopeConfig:
    """Load and validate ``config/scope.yml`` (or another YAML file)."""
    cfg_path = Path(path) if path else DEFAULT_CONFIG_PATH
    try:
        raw = yaml.safe_load(cfg_path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise ConfigError(f"config file not found: {cfg_path}") from exc
    except yaml.YAMLError as exc:
        raise ConfigError(f"invalid YAML in {cfg_path}: {exc}") from exc
    if not isinstance(raw, dict):
        raise ConfigError("config root must be a mapping")

    repo = str(raw.get("repo") or "").strip()
    if not repo or "/" not in repo:
        raise ConfigError("config.repo must be 'owner/name'")

    workflows: list[WorkflowConfig] = []
    for i, item in enumerate(raw.get("workflows") or []):
        if not isinstance(item, dict) or not item.get("path"):
            raise ConfigError(f"workflows[{i}] needs a path")
        path_s = str(item["path"]).replace("\\", "/")
        workflows.append(
            WorkflowConfig(
                path=path_s,
                name=str(item.get("name") or ""),
                kind=str(item.get("kind") or "nightly"),
                event=str(item.get("event") or "schedule"),
                branch=str(item.get("branch") or "main"),
                history_event=str(item["history_event"]) if item.get("history_event") is not None else "schedule",
                history_branch=str(item["history_branch"]) if item.get("history_branch") is not None else "main",
            )
        )
    if not workflows:
        raise ConfigError("config.workflows must list at least one workflow")

    coll = raw.get("collection") or {}
    excl = raw.get("exclude_jobs") or {}
    probs = raw.get("problems") or {}
    hist = raw.get("history") or {}

    def _int(mapping: dict, key: str, default: int) -> int:
        try:
            return int(mapping.get(key, default))
        except (TypeError, ValueError) as exc:
            raise ConfigError(f"{key} must be an integer") from exc

    lookback = _int(coll, "lookback_days", 7)
    history_runs = _int(coll, "history_runs", 15)
    max_log_bytes = _int(coll, "max_log_bytes", 64 * 1024 * 1024)
    max_history_logs = _int(coll, "max_history_logs", 80)
    hash_len = _int(probs, "hash_length", 8)
    max_candidates = _int(hist, "max_candidate_commits", 20)
    if lookback < 1:
        raise ConfigError("collection.lookback_days must be >= 1")
    if history_runs < 0:
        raise ConfigError("collection.history_runs must be >= 0")
    if max_log_bytes < 1024:
        raise ConfigError("collection.max_log_bytes must be >= 1024")
    if not 4 <= hash_len <= 64:
        raise ConfigError("problems.hash_length must be between 4 and 64")
    prefix = str(probs.get("prefix") or "R")
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]*", prefix):
        raise ConfigError("problems.prefix must be a short alphanumeric prefix")

    return ScopeConfig(
        repo=repo,
        workflows=tuple(workflows),
        lookback_days=lookback,
        history_runs=history_runs,
        failed_conclusions=_as_tuple(coll.get("failed_conclusions", ["failure", "timed_out"]), "failed_conclusions"),
        non_result_conclusions=_as_tuple(
            coll.get("non_result_conclusions", ["cancelled", "skipped", "neutral", "stale"]),
            "non_result_conclusions",
        ),
        max_log_bytes=max_log_bytes,
        max_history_logs=max(0, max_history_logs),
        cache_dir=str(coll.get("cache_dir") or ".cache/npu-ci-bot"),
        exclude_job_exact=_as_tuple(excl.get("exact"), "exclude_jobs.exact"),
        exclude_job_patterns=_as_tuple(excl.get("patterns"), "exclude_jobs.patterns"),
        problem_prefix=prefix,
        problem_hash_length=hash_len,
        candidate_commits=bool(hist.get("candidate_commits", True)),
        max_candidate_commits=max(0, max_candidates),
    )
