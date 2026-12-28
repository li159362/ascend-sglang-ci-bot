"""Parse NPU CI job logs into test-level / infra facts (Phase 1, read-only).

Conservative rules:
- only files under test/registered/... are tests;
- only functions starting with test_ become test records; helper/framework frames
  (unittest/case.py, sglang/srt/utils, test/ascend harness, _server_info, retry)
  never become tests and never clear the current test;
- retries merge by (file, function); assertions win over retry/BrokenPipe noise;
- multi-node/script failures fall back to test file from job/test_case and are
  recorded as function=None; infra/no-test failures are recorded separately.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
PREFIX_TS_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?Z\s?")
FILE_TRACE_RE = re.compile(r'File "([^"]+\.py)", line (\d+), in (\w+)')
PYTEST_FAIL_RE = re.compile(r"^FAILED\s+(\S+\.py)(?:::(\S+))?(?:\s+-\s+(.*))?$")
ERROR_TEST_RE = re.compile(r"^ERROR:\s+(test_\w+)\s+\(__main__\.([\w.]+?)(?:\.(test_\w+))?\)")
FILE_FAIL_RE = re.compile(r"(?:✗\s*)?FAILED:\s*(?:[A-Za-z_][\w.-]*:\s*)?(/\S+\.py|test/\S+\.py)\b")
ERROR_LINE_RE = re.compile(
    r"(AssertionError|Exception|RuntimeError|ValueError|TypeError|"
    r"ImportError|ModuleNotFoundError|FileNotFoundError|TimeoutError|BrokenPipeError|"
    r"MemoryError|OSError|KeyError|AttributeError|IndexError|NotImplementedError):\s*(.*)"
)
INFRA_MARKERS = (
    "executing the custom container implementation failed",
    "runner lost communication",
    "runner has received a shutdown signal",
    "the runner has received a shutdown signal",
    "no space left on device",
    "could not resolve host",
    "timed out waiting for",
)
SCRIPT_CASE_RE = re.compile(r"(test/registered/npu/\S+\.py)")
SCRIPT_FILE_NAME_RE = re.compile(r"(test_npu_[\w.-]+\.py)")
_WORKSPACE_PREFIXES = ("/__w/sglang/sglang/", "/workspace/sglang/", "/sglang/")


def _is_test_file(path: str) -> bool:
    return path.replace("\\", "/").startswith("test/registered/")


def _is_test_function(fn: str | None) -> bool:
    return bool(fn and fn.startswith("test_"))


@dataclass
class TestFailure:
    file: str
    function: str | None = None
    error: str = ""
    line: int | None = None
    attempts: int = 0
    errors: list[str] = field(default_factory=list)
    excerpt: list[str] = field(default_factory=list)


@dataclass
class ParseResult:
    tests: list[TestFailure] = field(default_factory=list)
    infra: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "tests": [
                {
                    "file": t.file,
                    "function": t.function,
                    "error": t.error,
                    "line": t.line,
                    "attempts": t.attempts,
                    "errors": t.errors,
                    "excerpt": t.excerpt,
                }
                for t in self.tests
            ],
            "infra": self.infra,
            "notes": self.notes,
        }


def strip_prefix(line: str) -> str:
    line = ANSI_RE.sub("", line).rstrip("\r\n")
    if "\t" in line and re.match(r"^[^\t]+\t[^\t]*\t", line):
        line = line.split("\t", 2)[2]
    line = PREFIX_TS_RE.sub("", line)
    return line.strip()


def normalize_test_path(path: str) -> str:
    p = path.replace("\\", "/")
    for prefix in _WORKSPACE_PREFIXES:
        if p.startswith(prefix):
            p = p[len(prefix):]
            break
    if "/test/" in p and not p.startswith("test/"):
        p = "test/" + p.split("/test/", 1)[1]
    return p.lstrip("/")


def _key(file: str, function: str | None) -> tuple[str, str]:
    return (file, function or "")


def _record(
    tests: dict[tuple[str, str], TestFailure],
    file: str,
    function: str | None,
    *,
    line: int | None = None,
    error: str | None = None,
    excerpt: str | None = None,
) -> TestFailure:
    k = _key(file, function)
    rec = tests.get(k)
    if rec is None:
        rec = TestFailure(file=file, function=function, line=line)
        tests[k] = rec
    if line is not None and rec.line is None:
        rec.line = line
    if error:
        rec.errors.append(error)
        rec.error = error
        rec.attempts += 1
    if excerpt:
        rec.excerpt.append(excerpt)
        rec.excerpt = rec.excerpt[-6:]
    return rec


def parse_job_log(text: str, *, job_name: str | None = None) -> ParseResult:
    result = ParseResult()
    tests: dict[tuple[str, str], TestFailure] = {}
    current: tuple[str, str] | None = None
    last_file: str | None = None
    pending_errors: list[str] = []
    infra_seen: set[str] = set()
    raw_lines = text.splitlines()

    for raw in raw_lines:
        line = strip_prefix(raw)
        if not line:
            continue

        m = FILE_TRACE_RE.search(line)
        if m:
            file = normalize_test_path(m.group(1))
            fn = m.group(3)
            if _is_test_file(file) and _is_test_function(fn):
                last_file, current = file, _key(file, fn)
                _record(tests, file, fn, line=int(m.group(2)), excerpt=line)
            continue

        m = ERROR_TEST_RE.search(line)
        if m:
            fn = m.group(3) or m.group(1)
            file = last_file
            if file and _is_test_file(file) and _is_test_function(fn):
                current = _key(file, fn)
                _record(tests, file, fn, excerpt=line)
            continue

        m = FILE_FAIL_RE.search(line)
        if m:
            file = normalize_test_path(m.group(1))
            if _is_test_file(file):
                last_file = file
                if current is None or current[0] != file:
                    current = _key(file, None)
                    _record(tests, file, None, excerpt=line)
            continue

        m = PYTEST_FAIL_RE.search(line)
        if m:
            file = normalize_test_path(m.group(1))
            if not _is_test_file(file):
                continue
            node = m.group(2) or ""
            fn = node.split("::")[-1] if node else None
            msg = (m.group(3) or "").strip()
            current = _key(file, fn)
            _record(tests, file, fn, error=msg or None, excerpt=line)
            last_file = file
            continue

        m = ERROR_LINE_RE.search(line)
        if m:
            err = f"{m.group(1)}: {m.group(2).strip()}"[:600]
            if current and _is_test_file(current[0]):
                rec = tests.get(current)
                if rec is None:
                    rec = _record(tests, current[0], current[1] or None, error=err, excerpt=line)
                else:
                    rec.errors.append(err)
                    rec.error = err
                    rec.attempts += 1
                    rec.excerpt.append(line)
                    rec.excerpt = rec.excerpt[-6:]
            else:
                pending_errors.append(err)
                pending_errors = pending_errors[-6:]
            continue

        low = line.lower()
        for marker in INFRA_MARKERS:
            if marker in low and marker not in infra_seen:
                infra_seen.add(marker)
                result.infra.append(line[:400])
                break
        if "exception: the test result was failed" in low:
            if not any("test result was FAILED" in x for x in result.notes):
                result.notes.append(line[:400])

    # Script/multi-node fallback: locate a test file from job name / test_case.
    if not tests:
        candidates: set[str] = set()
        if job_name:
            job_norm = job_name.replace("\\", "/")
            full_paths = {normalize_test_path(m.group(1)) for m in SCRIPT_CASE_RE.finditer(job_norm)}
            candidates.update(full_paths)
            if not full_paths:
                for m in SCRIPT_FILE_NAME_RE.finditer(job_norm):
                    candidates.add("test/registered/npu/" + m.group(1))
        for raw in raw_lines:
            line = strip_prefix(raw)
            if "test_case" in line or "test_file" in line:
                m = re.search(r"(test/registered/npu/\S+\.py)", line)
                if m:
                    candidates.add(normalize_test_path(m.group(1)))
        failure_text = "\n".join(strip_prefix(r) for r in raw_lines)
        failed_marker = "FAILED" in failure_text or "test result was FAILED" in failure_text
        if failed_marker:
            generic = "script/test failed (exit code 1); no test function parsed"
            if "test result was FAILED" in failure_text:
                generic = "script/test failed: The test result was FAILED!"
            pending_assertions = [e for e in pending_errors if e.startswith("AssertionError:")]
            chosen = pending_assertions[-1] if pending_assertions else generic
            for path in sorted(candidates):
                rec = TestFailure(file=path, function=None, error=chosen, attempts=1, errors=[chosen], excerpt=[chosen])
                tests[_key(path, "")] = rec

    # Resolve records: drop file-only placeholders when named tests exist for the
    # file; pick assertions over retry/pipe noise; count actual error attempts.
    test_files_with_functions = {f for (f, fn) in tests if fn}
    resolved: list[TestFailure] = []
    for (file, fn), rec in tests.items():
        if not fn and file in test_files_with_functions:
            continue
        if not rec.errors:
            continue
        unique = list(dict.fromkeys(rec.errors))
        assertions = [e for e in unique if e.startswith("AssertionError:")]
        real = [e for e in unique if not e.startswith("Exception: retry()") and not e.startswith("BrokenPipeError:")]
        if assertions:
            rec.error, rec.attempts = assertions[-1], len(assertions)
        elif real:
            rec.error, rec.attempts = real[-1], len(real)
        else:
            rec.error, rec.attempts = unique[-1], len(unique)
        rec.errors = unique
        resolved.append(rec)
    # Prefer test-function records over file-only; keep file-only scripts only if
    # there are no test records at all.
    named = [r for r in resolved if r.function]
    result.tests = named if named else resolved
    if not result.tests and not result.infra:
        if any("FAILED" in strip_prefix(r) or "##[error]" in strip_prefix(r) for r in raw_lines):
            result.infra.append("job failed but no test-level failure or known infra marker was parsed")
    return result
