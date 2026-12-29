# AI automation: hourly change-triggered evidence + deep analysis

Status: **implemented in scripts/tests; GitHub Actions schedule is intentionally
disabled** (only `workflow_dispatch`/manual runs are active). No real issue
publish and no network-heavy day collection were run while implementing this.

## What is in place

| Area | Files |
|---|---|
| Change detection, state, evidence/deep/merge orchestration, guarded state commit | `npu_ci_bot/automation.py` |
| Per-problem deep prompt, candidate extraction, merge (no evidence loss) | `npu_ci_bot/deep.py`, `agent/tasks/deep-analysis.md` |
| Suspect timeline gate (local git cache or GitHub compare, PR merge time) | `npu_ci_bot/timeline.py` |
| OpenCode/Volcano runtime config (env placeholders only) | `npu_ci_bot/opencode_runtime.py` |
| PR workflow fields, read-only issue comments, publish/export refactor | `npu_ci_bot/publish.py` |
| Multi-suspect/fix, later candidates, partial reports, timeline drops | `npu_ci_bot/phase2.py`, `npu_ci_bot/day.py` |
| Workflow (dispatch-only; commented hourly schedule) | `.github/workflows/npu-ci-ai-automation.yml` |
| Persisted state | `.ci-state/automation.json` (initialised empty) |
| CLI | `python -m npu_ci_bot.cli automation {prepare,evidence,deep,merge,state-commit}` |
| Tests | `tests/test_timeline.py`, `test_deep.py`, `test_automation.py`, `test_automation_integration.py`, `test_publish_fields.py`, `test_workflow_yaml.py`, `test_day.py`, `test_phase2.py`, `test_publish.py` |

## Change-triggered hourly flow

Both configured workflows are checked for the **current Beijing day**
(`Asia/Shanghai`, UTC+8): `nightly-test-npu.yml` and
`nightly-pr-test-npu.yml`, scheduled/main runs, **including in-progress runs**.

1. **prepare** (GitHub Actions job `prepare`, or `automation prepare`)
   - collects day runs (all statuses) and builds `day-facts-v1`; in-progress runs
     are marked with `partial: true` / `in_progress_runs` and appear in partial
     reports;
   - computes a persisted **signature** over: run status/conclusion/head SHA/run
     attempt, failed job ids/names/conclusions, and problem facts (errors,
     workflows, first/last pass, compare range);
   - compares against `last_published_signature` in `.ci-state/automation.json`.
     - **unchanged** → only facts/state (`last_checked_*`) are updated; no
       OpenCode call and no publish;
     - **changed** → evidence + (when needed) deep + merge run;
     - an **in-progress run with no failed jobs and no published report yet** is
       not reportable; it only updates checked state, and will report on the
       first failure or when the run completes. A completed green run publishes
       a facts-only GREEN report;
     - until a report is published, the same facts keep counting as changed so a
       failed evidence/merge job is retried on the next hourly check.
   - per-problem signatures decide which problems need deep analysis; persisted
     deep candidates with the same per-problem signature are reused, so a
     partial→final transition with the same failed jobs does **not** rerun deep.

2. **evidence** (job `evidence`, only if changed)
   - evidence-only notes are generated with OpenCode (quick prompt) and
     published immediately;
   - if OpenCode is unavailable/invalid, a **facts-only** report is published
     instead (no invented hypothesis/suspect/fix; `meta.mode = "facts-only"`).
     The issue and ai-report state `facts only (AI notes unavailable)` and do
     not claim a model produced notes.

3. **deep** (job `deep`, per-problem matrix; only for problems needing it)
   - one OpenCode run per problem, in parallel (`automation deep --parallel`)
     or as separate matrix jobs;
   - read-only SGLang access: optional `--repo-dir` checkout (workflow checks out
     `sgl-project/sglang` with `persist-credentials: false`, `filter: blob:none`,
     `fetch-depth: 0`); prompt allows only read-only git/read commands;
   - candidate output: `deep-<problem>.json` (schema `deep-candidate-v1`) with
     `suspects`, `fixes`, evidence, hypothesis, triage;
   - **no artificial time/token cap**: CLI default `--timeout 0` means no
     explicit timeout, ``--model`` is the Volcano model, and no token budget is
     enforced. GitHub Actions still has its platform 6h job limit.

4. **merge** (job `merge`, if evidence succeeded and merge is needed)
   - loads new deep artifacts plus persisted candidates (matching per-problem
     signatures); merges them into the evidence notes:
     - evidence title/status/hypothesis/triage/evidence URLs/existing
       suspects+fixes stay primary; deep only fills missing fields and appends
       new GitHub evidence URLs and new suspect/fix candidates (deduped,
       evidence-only entry wins);
     - known evidence-only fix **#62322** is preserved even if deep says nothing
       about it;
   - runs the timeline gate + confidence/PR validation, then publishes/exports
     the merged report (`meta.stage = "merged"`);
   - invalid suspects are dropped with reasons in `validation.timeline` and
     `validation.dropped` (also rendered as `Validation drops` in the issue);
     fixes that depend on a rejected/unverified suspect become
     `fix_candidates` (`kind: "fix_candidate"` in `prs[]`) instead of
     confirmed fixes.

5. **finalize** (job `finalize`, always after prepare unless `no_publish`)
   - commits only `.ci-state/automation.json` to the personal bot repo using
     `automation state-commit`; the helper refuses any remote other than
     `li159362/ascend-sglang-ci-bot` (and never `sgl-project/*`);
   - state artifact selection: merged final > evidence state > prepared state.
     If evidence succeeds but merge fails, the evidence state keeps
     `merge_pending: true` and leaves `last_published_signature` old, so the
     next hourly run retries. If merge succeeds, the final state clears the
     pending marker and records per-problem deep candidates.

No auto-rerun, no workflow dispatch to sglang, no PR comments, no sglang writes,
and no auto-merge exist anywhere in these paths.

### State file

`.ci-state/automation.json` schema `automation-state-v1`:

```json
{
  "schema_version": "automation-state-v1",
  "updated_at": "2026-12-29T09:00:00Z",
  "days": {
    "2026-12-29": {
      "last_checked_at": "...",
      "last_checked_signature": "...",
      "last_published_at": "...",
      "last_published_signature": "...",
      "last_evidence_at": "...",
      "last_evidence_signature": "...",
      "last_merged_at": "...",
      "merge_pending": false,
      "problem_signatures": {"R...": "..."},
      "runs": [{"id": 0, "workflow": "...", "status": "completed", "conclusion": "failure"}],
      "problems": ["R..."],
      "deep": {"R...": {"signature": "...", "candidate": {}, "analyzed_at": "..."}}
    }
  }
}
```

State is written to a workflow artifact by `prepare`/`evidence`/`merge`; only
`finalize` copies the chosen artifact into the tracked state file and commits
it. Local runs with `--no-publish` do not advance published state.

## Enabling the workflow / schedule / secrets

The workflow is **dispatch-only** today. In
`.github/workflows/npu-ci-ai-automation.yml`:

```yaml
"on":
  workflow_dispatch: { ... }
# schedule:
#   - cron: "17 * * * *"   # hourly; script computes the Beijing day
```

To enable hourly automation:

1. Add repository secrets to `li159362/ascend-sglang-ci-bot`:
   - `VOLC_API_KEY` — Volcano gateway API key (required for OpenCode);
   - `VOLC_BASE_URL` — Volcano OpenAI-compatible base URL (required);
   - `SGLANG_READ_TOKEN` — optional read token for sglang API/checkout; falls
     back to `github.token` (public read).
   Keys are referenced only as `${{ secrets.* }}` env values; no key/base URL is
   written to repository files or logs.
2. Run the workflow manually (`workflow_dispatch`) once:
   - check `prepare` outputs, `evidence` issue/export, `deep` artifacts,
     `merge` report, `finalize` state commit;
   - verify the real OpenCode version resolves `{env:VOLC_API_KEY}` /
     `{env:VOLC_BASE_URL}` in the generated provider config (see caveat below);
   - verify the dashboard picks up `dashboard-export-final` (or
     `dashboard-export-evidence`).
3. Uncomment the `schedule:` block (`17 * * * *`) and commit it. Keep
   `workflow_dispatch`; `force` reruns AI on unchanged facts, `no_publish`
   renders/exports only, `day` overrides the Beijing date.
4. Permissions are scoped: `contents: write`, `issues: write`,
   `pull-requests: read`; **no** `actions: write` (so the workflow cannot
   rerun/dispatch upstream jobs). Checkouts used by OpenCode jobs use
   `persist-credentials: false`; OpenCode never receives `GITHUB_TOKEN`/`GH_TOKEN`.

## OpenCode + Volcano model

Model: `火山AI网关/dashscope/deepseek-v4.1-flash`. Provider config is generated at
runtime by `npu_ci_bot/opencode_runtime.py`:

```json
{
  "provider": {
    "火山AI网关": {
      "npm": "@ai-sdk/openai-compatible",
      "options": {
        "baseURL": "{env:VOLC_BASE_URL}",
        "apiKey": "{env:VOLC_API_KEY}"
      },
      "models": {
        "dashscope/deepseek-v4.1-flash": { "name": "DeepSeek-V4.1-Flash", ... }
      }
    }
  }
}
```

- The generated config contains **only env placeholders**; it is created in a
  temporary directory, passed via `OPENCODE_CONFIG`, and deleted after the run.
- The user's local OpenCode config (which may contain real keys) is never read
  or copied: the child's `XDG_CONFIG_HOME` and `GH_CONFIG_DIR` point to empty
  temp directories and the generated placeholder config is the only provider
  source. Locally, export `VOLC_API_KEY` / `VOLC_BASE_URL` before running;
  missing values produce an error naming only the missing env vars.
- The OpenCode child gets an empty `GH_CONFIG_DIR` and no `GITHUB_TOKEN` /
  `GH_TOKEN`; captured output is redacted (`redact_secrets`) before it is written
  or raised in an error.
- Deep runs pass no explicit timeout (`--timeout 0`); evidence runs default to
  900s but can be changed with `--timeout`.
- Caveat: env substitution in provider `options.apiKey`/`baseURL` is an
  OpenCode feature (`{env:...}`); test it once against the installed OpenCode
  version with real secrets before enabling the schedule. A config with literal
  keys is deliberately not written.

## Dashboard fields

### PR workflow filter

`build_ai_report` adds to **every** `prs[]` entry (cause, fix, fix_candidate):

- `workflow`: primary source workflow (e.g. `nightly-test-npu.yml`), or `null`;
- `workflows`: all source workflows of the problem (list; e.g. both nightly
  workflows for a problem that failed in both).

PR metadata enrichment (`title`, `author`, `state`, `merged_at`, `url`) is
preserved; workflow fields are not dropped. Evidence-only fix #62322 is exported
with `workflow: "nightly-test-npu.yml"` / `workflows: ["nightly-test-npu.yml"]`.

### Issue comments (read-only ingestion)

After the issue UPSERT, `publish` does a read-only paginated GET of issue
comments and writes them to `ai-report-*.json`:

```json
"issue_comments": [
  {"author": "alice", "url": "https://github.com/.../#issuecomment-1",
   "body": "...", "created_at": "...", "updated_at": "...", "is_bot": false}
],
"issue_comments_meta": {"total": 3, "included": 2, "excluded_bot": 1,
  "excluded_bot_logins": ["github-actions[bot]"], "issue_number": 7}
```

- Never posts/edits/deletes comments; `IssueClient` has no comment write methods.
- Bot comments (GitHub App/bot `user.type == "Bot"`, `*[bot]` logins, or
  `github-actions[bot]`) are excluded by default and counted in
  `issue_comments_meta`; `fetch_issue_comments(..., include_bots=True)` can mark
  them instead for diagnostic callers (publish uses exclusion).
- If comment GET fails, the report keeps `issue_comments: []` and records an
  `error` in `issue_comments_meta`; no fake comments.
- `--no-publish` does not create/update the issue and emits empty comments with
  `available: false` / `"no issue published"`.

### Timeline gate details

Suspects (single `suspect` or `suspects[]`) pass existing PR/confidence/evidence
rules plus:

- merge/commit time cannot be after the first failure;
- merge/commit time cannot be at/before the last pass;
- commit must be an ancestor of `first_seen.head_sha`;
- commit must not already be an ancestor of `last_pass.head_sha`;
- precedence: local read-only git cache (`git merge-base --is-ancestor`, only if
  both objects exist) → read-only GitHub compare API → merge-time window fallback;
  if unverifiable, reject (fail closed) when a verifier is injected.
- `publish_report` always injects `TimelineVerifier`; `validate_notes` without a
  verifier performs a best-effort facts-only check for backward-compatible local
  dry-runs only.

Real 12/29 case pinned in `tests/test_timeline.py`:

- PR **#53224** merge commit `15875e035f63387ba17d02f4787c601e7b837506`, merged
  `2026-12-26T01:17:18Z`, for `R26166e8d` (first fail run `51811787384` at
  `2026-12-25T16:05:55Z`, head `29b0d26f...`): **rejected** (merged after first
  failure; not an ancestor).
- PR **#54400** merge commit `28bf1376b2c91ac00286b2c2a168d49bb22c3bcc`, merged
  `2026-12-25T01:24:38Z`: **accepted as LOW** (ancestor of first fail, not in
  last pass; confidence capped by the evidence hypothesis).
- Evidence-only fix **#62322** is retained; a fix depending solely on #53224 is
  exported as `fix_candidate` / "Later fix candidate", not a confirmed fix.

## Local invocation (scripts)

```bash
# 1. detect change for a Beijing day (read-only facts; no AI; state-out artifact)
python -m npu_ci_bot.cli automation prepare \
  --day 2026-12-29 \
  --state .ci-state/automation.json \
  --state-out out/prepare/state-prepared.json \
  --facts-out out/prepare/day-facts.json \
  --decision-out out/prepare/decision.json

# 2. evidence-only quick pass + publish/export (export VOLC_* env locally)
python -m npu_ci_bot.cli automation evidence \
  --facts out/prepare/day-facts.json \
  --decision out/prepare/decision.json \
  --state out/prepare/state-prepared.json \
  --state-out out/evidence/state-evidence.json \
  --out-dir out/evidence --export-dir out/export \
  --model "火山AI网关/dashscope/deepseek-v4.1-flash"

# 3. deep pass per problem (parallel or one matrix job; absolute --opencode-cmd if custom)
python -m npu_ci_bot.cli automation deep \
  --facts out/prepare/day-facts.json \
  --problem-id R26166e8d \
  --repo-dir /path/to/read-only/sglang \
  --out-dir out/deep/R26166e8d \
  --model "火山AI网关/dashscope/deepseek-v4.1-flash" --timeout 0
# local multi-problem: omit --problem-id (writes out/deep/<pid>/); --parallel 4

# 4. merge + timeline gate + publish/export
python -m npu_ci_bot.cli automation merge \
  --facts out/prepare/day-facts.json \
  --decision out/prepare/decision.json \
  --state out/prepare/state-prepared.json \
  --state-out out/merge/state-final.json \
  --evidence-notes out/evidence/notes.raw.json \
  --deep-dir out/deep \
  --out-dir out/merge --export-dir out/export \
  --model "火山AI网关/dashscope/deepseek-v4.1-flash"

# 5. commit state (guarded; dry-run first)
python -m npu_ci_bot.cli automation state-commit --state out/merge/state-final.json --repo-dir . --dry-run
```

Add `--no-publish` to `evidence`/`merge` for export-only runs. Existing
`draft`/`publish` commands remain for manual use; `publish` now accepts
`--repo-dir` for local timeline verification and ingests comments.

## Tests and smoke evidence

- `python -m pytest -q` → **76 passed** (unit/integration; no external network,
  no OpenCode invocation, no GitHub issue writes).
- CLI smoke (all-green fixture, `--no-publish`, fake OpenCode executable):
  `evidence` exported a facts-only GREEN `ai-report`; `merge` exported again;
  `deep` produced `deep-R26166e8d.json`; fake child saw `{env:...}` placeholders
  and no GitHub tokens; temp config was removed; output contained no secrets;
  `state-commit --dry-run` was a guarded no-op on an unchanged state.
- `tests/test_workflow_yaml.py` parses the YAML and asserts: only
  `workflow_dispatch` active, commented `cron: "17 * * * *"`, scoped
  permissions, matrix/deep read-only checkout, no rerun/dispatch/comment write
  commands, guarded state commit.

## Caveats / operator notes

- Schedule is disabled; workflow has not been executed end-to-end on GitHub.
- First real run must confirm OpenCode `{env:...}` substitution for the Volcano
  provider; if the installed OpenCode version does not resolve it, fix the
  runtime path without writing keys into files (e.g. upgrade OpenCode or use an
  env-only inline config).
- Deep analysis failure for a problem falls back to evidence-only findings for
  that merge; the problem's deep result is not persisted until a later change or
  a `force` dispatch retries it.
- No token/time cap is enforced for deep runs, but GitHub Actions jobs still
  have the platform 6h maximum.
- Issue comments are fetched only after a real UPSERT; local `--no-publish`
  cannot show comments. Bot comments are excluded (not displayed); human
  comments are shown as stored, rendered by the dashboard.
- Dashboard must read `prs[].workflows` (list) for multi-workflow filtering;
  `workflow` is the primary/first workflow.
- `SGLANG_READ_TOKEN` is optional; without it the workflow uses `github.token`
  for public sglang reads. `VOLC_API_KEY` and `VOLC_BASE_URL` are required for
  OpenCode; the workflow's evidence/deep jobs fail fast when they are missing
  (no OpenCode call, no fallback report), so state stays un-published and the
  next hourly run retries once secrets are configured. Runtime OpenCode failures
  with secrets present still degrade evidence to an honest facts-only report.
