# Phase 2 — Notes + validation + daily issue dry-run (2026-12-28)

**Status:** dry-run complete. No GitHub issue was created, no PR comments, no rerun/dispatch, no pipeline changes, no auto-rerun. The agent only read local `.ci-context`; code rendered a local `issue.md`.

## Run

- Input facts: `phase1/facts-52134850847.json` (`nightly-test-npu.yml`, scheduled main, 2026-12-27; 4 test problems).
- Agent: **OpenCode 1.18.30**, model `deepseek/deepseek-v4-pro`, headless, read-only (no GitHub token in env).
- Prompt: `agent/ground-rules.md` + `agent/tasks/daily-summary-notes.md` + Phase-2 instruction; context: `.ci-context/{problems,evidence,workflow-status,previous-summary}.md`.
- Output: `phase2/dry-run-2026-12-27/{opencode-output.txt, notes.raw.json, notes.json, validation.json, issue.md}`.

## Result

- **RED**, 4 problems, notes cover 4; validation **errors=0, warnings=0, downgraded=0, dropped=0**.
- All 4 hypotheses are `LOW`; no suspect PR and no fix PR (evidence did not settle a cause); 3-6 evidence links per problem.
- Day notes: all four A3 failures first appeared after the 101-commit boundary `5e7e60ed1a...699b344fc7`; ask = inspect logs for the generic Kimi GPQA failure, bisect the range, confirm DeepSeek-V4 Pro GPQA 0.0 is eval/model-load.
- Note: "rerun/bisect" appears only as **human triage suggestions**; code never executes them.

## Bug found & fixed during dry-run

- First run: agent used placeholder keys `P1..P4` because the task prompt example used `P1`; validator correctly dropped them → notes covered 0.
- Fix: prompt example now uses `R1234abcd` and explicitly says use exact IDs from `.ci-context/problems.md`.
- Rerun: keys `R26166e8d`, `R6b87cc72`, `R9bfccee5`, `Rcd40d610`; dropped=0.

## Code validation implemented

- Strict JSON extraction (`json daily-notes`); unknown keys dropped; schema fields cleaned/truncated.
- `FACT`/`HIGH` without GitHub evidence URLs → downgraded to `MEDIUM`.
- Suspect PR: repo must be `sgl-project/sglang`, PR int, SHA 40-hex, evidence GitHub URL, confidence ≤ hypothesis; otherwise dropped.
- Evidence URLs must be `github.com`; priority words (`P0/P1/P2/Critical/...`), `@`-mentions and HTML comments are validation errors.
- Day status restricted to `GREEN/YELLOW/RED` (invalid → warning + `YELLOW`).
- Renderer includes TL;DR, workflow table, per-problem facts/hypothesis/triage, hidden `ci-monitor-job-clusters:v1` / `ci-monitor-suspect-prs:v1` markers, and a dry-run footer.

## Tests

`pytest`: **16 passed** (Phase 1 + Phase 2: context, extraction, validation, downgrade, priority/@ rejection, suspect drop, unknown key drop, render).

## Known limitations / next

- AI saw facts/evidence only (20/101 commits listed); not the full job logs or 101 commits — hypotheses are deliberately LOW; no suspect/fix.
- Script-level failures (Kimi GPQA) still have a generic error; Phase 1 parser should extract the real assertion in a later pass.
- No issue publishing yet: next is review of this dry-run, then wire the daily issue publisher (bot-owned issue only) and the dashboard exporter + AMD's 3 empty cards (Phase 3).
- Still **no auto-rerun / dispatch / rerun API / PR comments**.
