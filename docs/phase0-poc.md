# Phase 0 PoC — 2026-12-28

**Scope:** one real scheduled-main NPU failure → hand-built facts/evidence → OpenCode Daily Summary Notes → review.  
**No pipeline changes, no issue published, no PR comments, no auto-rerun / workflow dispatch / GitHub rerun API.** The analyzer only read logs and local evidence.

## Case

- Workflow: `nightly-test-npu.yml` (schedule, `main`)
- Run: [52134850847](https://github.com/sgl-project/sglang/actions/runs/52134850847) (2026-12-27 16:05 UTC, commit [`699b344fc7`](https://github.com/sgl-project/sglang/commit/699b344fc796b024ac3a96d2e6a167d23645d96d))
- Job: [nightly-test-8-npu-a3 / nightly-test-8-npu-a3 (0)](https://github.com/sgl-project/sglang/actions/runs/52134850847/job/161209963211) — failure
- Test: `test/registered/npu/basic_function/parallel_strategy/expert_parallelism/test_npu_eplb_min_rebalancing_utilization_threshold.py` → `TestEplbMinRebalancingUtilizationThreshold095.test_gsm8k`
- Error: GSM8K accuracy `0.85` then `0.82` on retry, threshold `0.86` (model `Qwen3-30B-A3B-w8a8`, A3, EPLB enabled).
- History: previous scheduled run [51972598113](https://github.com/sgl-project/sglang/actions/runs/51972598113) (2026-12-26 16:05 UTC) passed the same job; 101 commits between last pass and first fail; test file last modified 2026-12-24.

Artifacts: [`phase0/context/`](context/) (problems, evidence, workflow status), [`phase0/PROMPT.md`](PROMPT.md), [`phase0/opencode-output.txt`](opencode-output.txt), [`phase0/notes.json`](notes.json).

## Agent run

- Runtime: **OpenCode 1.18.30** (headless `opencode run`), model `deepseek/deepseek-v4-pro`.
- Prompt: `agent/ground-rules.md` + `agent/tasks/daily-summary-notes.md` + Phase-0 instruction.
- Inputs: `.ci-context/problems.md`, `.ci-context/evidence.md`, `.ci-context/workflow-status.md`; no repo writes; no write token; no rerun.
- Result: valid `json daily-notes` for `P1`; hypothesis `LOW`; no suspect PR; no fix PR; 6 GitHub evidence links; triage = rerun to check flake and, if persistent, bisect the 101-commit range around MoE/EPLB/quantization; day status `YELLOW`.

### What worked

- Followed the output contract; test-file + function level; did not invent a cause/PR/SHA.
- Distinguished facts from hypothesis; included disconfirming evidence (retry also below 0.86).
- Evidence links are all real; no priority assigned; triage is concrete.
- Low-confidence "not settled" is the correct outcome given the evidence.

### Gaps / fixes for Phase 1–2

- Prompt asked for optional `previous-summary.md`; harness should create an empty file or omit it (OpenCode attempted to read the missing file; harmless).
- Day status (`YELLOW` with one failing job) needs an explicit rule in code; AI should not invent status policy.
- Evidence pack should include log-line anchors (step:line) where available; current evidence is timestamp + job link.
- Facts/evidence were hand-built; Phase 1 must automate ledger parsing, history, and stable IDs.
- Output file encoding from PowerShell redirect was UTF-16; collector should capture agent stdout in UTF-8.
- Agent used only the evidence pack; Phase 2 can allow reading the job log/code to deepen cause search.

## Verdict

**OpenCode + DeepSeek v4-pro is viable for the Notes role.** Proceed to Phase 1 (facts/ledger automation for `nightly-test-npu` + `nightly-pr-test-npu`); no need to switch to Claude Code yet. Keep the agent adapter/prompt files runtime-agnostic.

## Explicitly not in v1

- No auto-rerun, no GitHub rerun API, no workflow dispatch.
- No issue publishing yet (Phase 2), no PR comments, no autofix, no per-job agents, no suspect-PR mentions.
