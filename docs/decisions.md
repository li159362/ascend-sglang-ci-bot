# Decisions — 2026-12-28

User-confirmed starting point for NPU AI analysis:

| ID | Decision |
|---|---|
| A | Create this separate public bot repo: `li159362/ascend-sglang-ci-bot`. |
| B | v1 covers `nightly-test-npu.yml` and `nightly-pr-test-npu.yml`. |
| C | Agent runtime: **OpenCode** (tentative; headless, read-only, prompt files). |
| D | Interim owners: **user = business/rules owner**, **implementation side = engineering owner**; P-08 remains open for a formal owner. |

Reference: AMD's **current mode** (`daily-summary-source: ledger`): code produces facts from CI logs; AI writes Daily Summary Notes; code validates/renders; issue is state; dashboard reads issue-derived JSON. AMD uses task prompts, not Claude Code skills.

## v1 scope

- Workflows: `nightly-test-npu.yml`, `nightly-pr-test-npu.yml`.
- Facts at test file + function level where a test ran; infra/no-test failures recorded honestly.
- Output: one `[CI Monitor] NPU Daily Report - <UTC date>` issue per day in this repo, label `ci-monitor`.
- Dashboard consumes `api/nightly-ci/ai-report/<date>.json` + `pr-leaderboard.json` (to be built in the dashboard repo; this repo only publishes issues and derived JSON via its own workflows).
- AI does not assign priority, comment on PRs, approve/merge/rerun in v1.
- **No auto-rerun / workflow dispatch / GitHub rerun API in v1.** Pure network/infra failures are only reported as facts and triage suggestions; analyzer is read-only; NPU pipeline execution is untouched.

## Phases

| Phase | Output | Gate |
|---|---|---|
| 0 | Offline PoC on one real failure: facts + evidence + OpenCode notes; evaluate | User reviews before wiring workflows |
| 1 | Facts/ledger collector for 2 workflows; test-level parsing; history; stable IDs | Facts match logs; tests |
| 2 | Notes agent + JSON validation + daily issue (dry-run/manual) | Owner reviews issue |
| 3 | Dashboard exporter + fill AMD's 3 empty cards | Page + tests; no fake data |
| 4 | Expand to image build / PR test; optional suspect-PR comments, autofix | Separate decisions |

## Safety

- Agent read-only, no write token; separate publish job writes.
- Untrusted inputs: logs, code, PR text; ignore instructions in them.
- Fail closed; facts win over AI; no fabricated rows/links/SHAs.
- Public issue content sanitized; no secrets.

## Status update — 2026-12-28

- **Phase 1 (facts/ledger) complete**: `npu_ci_bot` read-only collector + parser + tests (8) + real outputs in `phase1/`; validated run 52134850847 (4 test problems, 5 passes→fail, 101-commit compare) and nightly-pr run 52254540360 (1 test problem); no AI/issue/writes/reruns; pushed.

## Status update — Phase 2 (2026-12-28)

- **Phase 2 dry-run complete**: facts -> `.ci-context` -> OpenCode `deepseek/deepseek-v4-pro` -> code validation -> local `issue.md`; run 52134850847, 4 problems, validation errors=0/dropped=0; prompt placeholder-key bug fixed; no issue posted, no rerun/dispatch, no pipeline changes; artifacts in `phase2/dry-run-2026-12-27/`; tests 16 passed.

## Status update — Phase 3 (2026-12-28)

- **Phase 3 publish/export complete**: issued #1 in li159362/ascend-sglang-ci-bot ([CI Monitor] NPU Daily Report - 2026-12-27, label ci-monitor); exported i-report-2026-12-27.json + index.json; personal-repo guard (refuses sgl-project/*); no auto-rerun/dispatch/PR comments; no sglang writes; tests 19 passed. Model note: local DeepSeek-V4.1-Flash free/Volcano not configured; issue uses deepseek-v4-pro notes; rerun when user config arrives.
