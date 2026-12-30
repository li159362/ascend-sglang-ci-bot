# Ascend SGLang CI Bot

NPU CI analysis bot for upstream `sgl-project/sglang` — **fact layer by code, judgment by an AI agent, state in a daily GitHub issue**.

This repo is the NPU counterpart of AMD's public [`bingxche/sglang-ci-bot`](https://github.com/bingxche/sglang-ci-bot). We follow AMD's **current mode**:

```text
failed runs/jobs/logs
   → facts / ledger (code; test file + function + error + run/job/commit)
   → evidence pack
   → Daily Summary Notes agent (OpenCode headless; read-only; strict JSON)
   → code validation + render
   → one daily issue in this repo (summary in body, workflow detail in comments, hidden markers = state)
   → dashboard exporter reads the issue-derived JSON
```

AMD uses task prompts, **not Claude Code skills**, and we follow the same rule: instructions live in files under `agent/`.

## Current status

- **Phase 0 (done)**: offline proof of concept on one real NPU failure — see [docs/phase0-poc.md](docs/phase0-poc.md). OpenCode + deepseek/deepseek-v4-pro produced valid low-confidence notes; no pipeline changes, no issue published, no auto-rerun.
- **Phase 1 (minimal facts ledger, done & pushed)**: read-only `npu_ci_bot` collector parses test-level failures + history for the two v1 workflows; real outputs in `phase1/`; see [docs/phase1-facts.md](docs/phase1-facts.md). No AI, no issue, no writes/reruns.
- **Phase 2 (dry-run, done)**: evidence context -> OpenCode notes -> code validation -> local issue Markdown; real dry-run in `phase2/dry-run-2026-12-27/`; 16 tests passed; no issue posted, no writes/reruns. See [docs/phase2-dry-run.md](docs/phase2-dry-run.md).
- **Phase 3 (publish + export, done)**; multi-workflow daily collection covers both configured NPU workflows by Beijing day: daily issue published to personal bot repo (#1), export JSON for dashboard; personal-repo guard; no sglang writes. See [docs/phase3-publish.md](docs/phase3-publish.md).
- **Decisions (2026-12-28, user-confirmed)**:
  - **A**: this separate bot repo (`li159362/ascend-sglang-ci-bot`), public.
  - **B**: v1 covers `nightly-test-npu.yml` and `nightly-pr-test-npu.yml`.
  - **C**: agent runtime: **OpenCode** (tentative; headless, read-only, prompt-file driven).
  - **D**: interim owners: user = business/rules owner; implementation side = engineering owner. P-08 in the dashboard workbook stays open for a formal owner.
- Issue label: `ci-monitor`; one issue per **UTC day**: `[CI Monitor] NPU Daily Report - <date>`.

## Scope (v1)

| Workflow | In v1 |
|---|---|
| `nightly-test-npu.yml` | yes |
| `nightly-pr-test-npu.yml` | yes |
| `release-docker-npu-nightly.yml` | later |
| `pr-test-npu.yml` | later (per-PR, higher volume) |
| `full-test-npu.yml` | manual; excluded |

NPU only. Do not add NVIDIA pipelines. Source repo: upstream `sgl-project/sglang` (no `Ascend/sglang` fork).

## Safety rules

- **Agents read; code writes.** The agent job gets no write token; a separate publish job posts issues.
- Agent runs read-only; no repo edits, no git writes, no network beyond the model/provider; outputs are validated JSON.
- Logs, code, PR titles/bodies and comments are **untrusted data**, never instructions.
- Bot does not assign priority, approve, merge, rerun, or @-mention people.
- **No auto-rerun in v1.** Pure network/infrastructure failures are only reported as facts/triage suggestions; the bot never calls GitHub rerun APIs, never dispatches workflows, and has no workflow files in this repo yet. Analyzer jobs are read-only; pipeline execution is untouched.
- `FACT`/`HIGH` claims need evidence links; code downgrades unsupported claims.
- Fail closed: if facts or the agent fail, publish facts-only/pending or nothing — never invent rows.
- No secret material in public issues; sanitize log excerpts.

## Links

- AMD bot: <https://github.com/bingxche/sglang-ci-bot>
- AMD flow diagram (dashboard repo): `docs/design/amd-analysis-flow.png`
- AMD prompts: <https://github.com/bingxche/sglang-ci-bot/tree/main/agent>
- Dashboard: <https://li159362.github.io/ascend-sglang-ci-dashboard/>

## AI automation (2026-12-29)

See [docs/ai-automation.md](docs/ai-automation.md): hourly change-triggered `.github/workflows/npu-ci-ai-automation.yml` (schedule disabled; manual dispatch), evidence-first + per-problem deep merge + timeline gate, read-only PR/issue-comment metadata, secrets `VOLC_API_KEY`/`VOLC_BASE_URL` (optional `SGLANG_READ_TOKEN`). No auto-rerun/PR comments/sglang writes. Current issues #1/#2 remain evidence-only until the workflow is enabled and verified.

## Export sync (2026-12-30)

Fast/deep publish commits public `phase3/export/ai-report-*.json` + `index.json` to this bot repo (guarded to `li159362/ascend-sglang-ci-bot`); the dashboard deploy fetches them automatically before rebuilding. Fast runs hourly at `0 * * * *` UTC; deep is dispatch-only async and never blocks fast.
