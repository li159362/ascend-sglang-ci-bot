# Phase 1 — Facts / Ledger (minimal, completed 2026-12-28)

Code produces deterministic, read-only facts from the two v1 workflows. **No AI, no issue publishing, no rerun/dispatch, no pipeline changes.**

## Real validation

| Case | Result |
|---|---|
| `nightly-test-npu.yml`, run `52134850847` (scheduled main, 2026-12-27) | 4 failed jobs → 4 test problems; no warnings; `phase1/facts-52134850847.json` |
| `nightly-pr-test-npu.yml`, run `52254540360` (scheduled main, 2026-12-28) | 1 failed job → 1 test problem; no warnings; `phase1/facts-nightly-pr-latest.json` |

For run `52134850847`:

- `R6b87cc72` — `test_npu_eplb_min_rebalancing_utilization_threshold.py::test_gsm8k` (Qwen3-30B-A3B GSM8K, attempts 2, error 0.82 < 0.86); history 5 passes → 1 fail; last pass `51972598113` (`5e7e60ed1a`), first fail `52134850847` (`699b344fc7`), compare 101 commits.
- `Rcd40d610` — DeepSeek-V4 Pro multi-node GPQA accuracy 0.0 < 0.9108; last pass/first fail same; 101 commits.
- `R26166e8d` / `R9bfccee5` — Kimi-K3 multi-node decode-prefix / GPQA failures; same history.
- `check-all-jobs` excluded.
- History is only comparable scheduled/main runs; PR-branch runs are not mixed in.

For `nightly-pr-test-npu.yml`, run `52254540360`:

- `R645ef31d` — `test_npu_ascend_backend.py::test_sliding_window_and_context_parallelism_keep_fia`; `AttributeError: 'types.SimpleNamespace' object has no attribute 'modelslim_cache_layout'`; last pass `52164543901`, first fail `52254540360`, new.

## Commands

```bash
# read-only GitHub token: GITHUB_TOKEN or `gh auth token`
python -m npu_ci_bot.cli facts \
  --workflow nightly-test-npu.yml \
  --run-id 52134850847 \
  --history-runs 6 \
  --max-history-logs 12 \
  --out phase1/facts-52134850847.json

python -m npu_ci_bot.cli facts \
  --workflow nightly-pr-test-npu.yml \
  --history-runs 3 --max-history-logs 4 \
  --out phase1/facts-nightly-pr-latest.json
```

Omit `--run-id` to use the latest failed scheduled/main run in the lookback (config default 7 days).

## Notes / limitations

- **History assumption:** a matching job's `success` is treated as the test passing. Tests added after the pass could make "last pass" wrong; Phase 2 should check the test file/registration at the pass commit.
- **Unknowns are not passes:** skipped/cancelled jobs, failed jobs whose log cannot be read or does not name the test, and history-cap cases are `unknown`; the episode stops at a real pass.
- **Script tests:** multi-node files without `test_*` functions are recorded at file level (`function=null`); generic script errors are kept as-is.
- **Parser:** framework/helper frames (`unittest/case.py`, `sglang/srt/utils`, `_server_info`, `retry`) do not become tests; assertions win over retry/BrokenPipe noise; duplicate error lines are deduped. `attempts` counts distinct assertion/error messages.
- **Infra:** container/runner markers are recorded; when tests exist, they do not replace the test failure.
- **candidate commits:** the compare list is the first 20 commits (of 101 in the 12/27 case); no causal claim.
- **No step:line log anchors** yet (job/run links + timestamps/excerpts).
- **Scope:** scheduled/main only; no pull_request runs, no per-PR analysis yet.
- **No writes:** only GitHub GET; no rerun/dispatch/issue/PR comment; no AI call.
