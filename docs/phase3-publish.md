# Phase 3 — Daily issue publish + dashboard export (2026-12-28)

**Personal-repo only:** writes are hard-guarded to `li159362/*`; `sgl-project/sglang` and any `sgl-project/*` repo are refused. No rerun/dispatch/PR-comment APIs exist. No sglang files were modified.

## Published issue

- **Issue #1**: <https://github.com/li159362/ascend-sglang-ci-bot/issues/1>
- Title: `[CI Monitor] NPU Daily Report - 2026-12-27`
- Label: `ci-monitor`; state: open
- Content: facts from run 52134850847 (4 test problems); notes from OpenCode; validation errors=0; daily report + hidden `job-clusters` / `suspect-prs` markers; no fake PRs.
- Body artifact: `phase3/issue-2026-12-27/issue-2026-12-27.md`
- Publish is idempotent by title+label: reruns PATCH the same issue.

## Export for dashboard

- `phase3/export/ai-report-2026-12-27.json` (schema `ai-report-v1`)
- `phase3/export/index.json`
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
