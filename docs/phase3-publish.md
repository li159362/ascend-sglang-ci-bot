# Phase 3 — Daily issue publish + dashboard export (2026-12-28)

**Personal-repo only:** writes are hard-guarded to `li159362/*`; `sgl-project/sglang` and any `sgl-project/*` repo are refused. No rerun/dispatch/PR-comment APIs exist. No sglang files were modified.

## Published issue

- **Issue #1**: <https://github.com/li159362/ascend-sglang-ci-bot/issues/1>
- Title: `[CI Monitor] NPU Daily Report - 2026-12-28` (Beijing date of run 52134850847; raw GitHub UTC 2026-12-27 16:05)
- Label: `ci-monitor`; state: open
- Content: facts from run 52134850847 (4 test problems); notes from OpenCode; validation errors=0; daily report + hidden `job-clusters` / `suspect-prs` markers; no fake PRs.
- Body artifact: `phase3/issue-2026-12-27/issue-2026-12-27.md`
- Publish is idempotent by title+label: reruns PATCH the same issue.

## Export for dashboard

- `phase3/export/ai-report-2026-12-28.json` (#1, 4 problems; schema `ai-report-v1`) and `ai-report-2026-12-29.json` (#2, 3 problems partial)
- `phase3/export/index.json` (dates `2026-12-29, 2026-12-28`)
- **All report/issue dates use Beijing time (Asia/Shanghai, UTC+8) of the run start.** Raw GitHub Actions log timestamps are UTC and are not copied into the report; raw logs stay behind links.
- Dashboard copies live at `site/api/nightly-ci/ai-report/`; page reads the report JSON and renders the three AMD cards.
- First report: `prs: []`, `board.authors: []` (no suspect/fix PRs identified) — cards must show honest empty state, not fake PR rows.

## CLI

```bash
# render + publish + export (personal repo only; requires token with issues:write on li159362/ascend-sglang-ci-bot)
python -m npu_ci_bot.cli publish \
  --facts phase1/facts-52134850847.json \
  --notes phase3/issue-2026-12-27/notes.publish.json \
  --out-dir phase3/issue-2026-12-27 \
  --export-dir phase3/export \
  --model deepseek/deepseek-v4-pro

# render + export only (no issue write)
python -m npu_ci_bot.cli publish ... --no-publish
```

## Model note

**Updated:** the user's WSL OpenCode config (`~/.config/opencode/opencode.jsonc`) defines provider `火山AI网关` with model `dashscope/deepseek-v4.1-flash` (DeepSeek-V4.1-Flash). The Windows config did not have it; first issue used `deepseek/deepseek-v4-pro`; after finding the WSL config, the notes were regenerated with **`火山AI网关/dashscope/deepseek-v4.1-flash`** and issue #1 / export updated. API keys/baseURL are never copied into repo files or logs; only the model name is recorded. Re-run with the same model on future reports (or set `--model` to another Volcano model).

## Guard / tests

- `_assert_personal_repo`: allows `li159362/*`; rejects `sgl-project/sglang`, any `sgl-project/*`, and other owners.
- `IssueClient` only does label/issue GET/POST/PATCH; no PR/rerun/dispatch methods.
- Tests: **19 passed** (Phase 1 + 2 + publish/export).
- `--no-publish` verified before publishing; issue created then updated with cleaned notes/model snapshot.
- No auto-rerun / no workflow dispatch / no PR comments.

## Time basis (final, 2026-12-29)

User confirmed: **all displayed times use Beijing time (Asia/Shanghai, UTC+8)**. Run 52134850847 (UTC 2026-12-27 16:05) = Beijing 2026-12-28 00:05 → issue #1 date **2026-12-28**. Run 52332886488 (UTC 2026-12-28 16:06) = Beijing 2026-12-29 00:06 → issue #2 date **2026-12-29**. GitHub API/log raw timestamps remain UTC.


## Multi-workflow daily collection (2026-12-29)

`python -m npu_ci_bot.cli day --date YYYY-MM-DD --out phase1/day-facts-<date>.json` collects all completed scheduled/main runs of all configured workflows in the Beijing day and merges facts (`day-facts-v1`, `workflows[]`, `runs[]`, problems with job `workflow/run_id`). 12/28 (#1) = 2 workflows / 3 runs -> 5 problems (incl. nightly-pr R645ef31d); 12/29 (#2) = 2 workflows / 2 runs -> 5 problems. Per-problem history corrected R26166e8d/Rcd40d610 to continuing (failing since 12/25) and withdrew the earlier #59149 suspect.
