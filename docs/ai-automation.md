# AI automation: hourly fast + separate deep analysis

Status: **implemented in scripts/tests; both workflow schedules are disabled**
(fast is `workflow_dispatch`-only with a commented hourly cron; deep is
`workflow_dispatch`-only). No real issue publish and no network-heavy day
collection were run while implementing this.

## Why fast/deep are split

Deep analysis can take 27min–2h40 (OpenCode, read-only SGLang history, no
artificial time/token cap). The earlier single workflow blocked the hourly fast
publish behind deep/merge, which could make the next hourly check duplicate or
queue work. The split:

- **Fast** (`.github/workflows/npu-ci-ai-automation.yml`) never waits for deep or
  merge. It publishes evidence-only notes merged with already-done deep
  candidates, commits fast state, and only then dispatches the separate deep
  workflow when there is changed work and no deep run is queued/in-progress.
- **Deep** (`.github/workflows/npu-ci-ai-deep.yml`) is dispatch-only, one run at
  a time, recomputes fresh day facts + evidence at merge time, writes only
  `.ci-state/deep.json`, and publishes/PATCHes after the deep state commit.
- Deep failure/timeout cannot block fast: they are separate workflows with
  disjoint state files and separate concurrency groups. Only a short publish
  step is serialized.

## Files

| Area | Files |
|---|---|
| Fast state/detection, fast publish, deep state, deep prepare/baseline/merge, dispatch, guarded commits | `npu_ci_bot/automation.py` |
| Per-problem deep prompt, candidate extraction, merge (no evidence loss) | `npu_ci_bot/deep.py`, `agent/tasks/deep-analysis.md` |
| Suspect timeline gate (local git cache or GitHub compare, PR merge time) | `npu_ci_bot/timeline.py` |
| OpenCode/Volcano runtime config (env placeholders only, isolated config dirs) | `npu_ci_bot/opencode_runtime.py` |
| PR workflow fields, read-only issue comments, idempotent UPSERT, export | `npu_ci_bot/publish.py` |
| Multi-suspect/fix, later candidates, partial reports, timeline drops | `npu_ci_bot/phase2.py`, `npu_ci_bot/day.py` |
| Fast workflow | `.github/workflows/npu-ci-ai-automation.yml` |
| Deep workflow | `.github/workflows/npu-ci-ai-deep.yml` |
| State | `.ci-state/automation.json` (fast), `.ci-state/deep.json` (deep) |
| CLI | `python -m npu_ci_bot.cli automation {...}` |
| Tests | `tests/test_automation.py`, `test_automation_integration.py`, `test_workflow_yaml.py`, `test_deep.py`, `test_timeline.py`, `test_publish_fields.py`, `test_day.py`, `test_phase2.py`, `test_publish.py` |

## Fast workflow (hourly, evidence + deep dispatch)

Jobs: `prepare` → `evidence` (fast-publish) → `finalize-fast` → `dispatch-deep`.
There is **no deep/merge job** in the fast workflow and no job `needs` deep or
merge.

1. **prepare** (`automation prepare`)
   - collects both configured workflows' scheduled/main runs for the current
     Beijing day (`Asia/Shanghai`), including in-progress runs (partial report);
   - reads `.ci-state/automation.json` (fast) and `.ci-state/deep.json` (deep);
   - computes the fast day signature and per-problem signatures;
   - compares `last_published_signature` as before; **unchanged** → only
     facts/state (`last_checked_*`) are updated, no OpenCode, no publish,
     no dispatch;
   - `deep_needed` = current problems without a `done` deep entry whose
     `signature` matches the current problem signature (or all problems when
     `force=true`); `dispatch_deep = changed and deep_needed`;
   - an in-progress run with no failed jobs and no prior published report waits;
     a completed green run publishes a facts-only GREEN report;
   - unchanged facts with missing/failed deep state do **not** trigger deep on
     the hour; fast only dispatches on a change (or `force`), so deep is not
     triggered hourly when nothing new happened.

2. **evidence** (fast-publish; job-level `concurrency: npu-ci-ai-publish`)
   - generates evidence-only notes quickly (OpenCode; facts-only fallback on
     runtime failure);
   - merges all **done** deep candidates from `.ci-state/deep.json` whose stored
     signature matches the current problem signatures *before* rendering/export,
     so fast updates never drop prior deep findings and keep evidence fixes such
     as #62322; fast **never writes** `deep.json`;
   - publishes/PATCHes the daily issue and exports `ai-report-*.json` (read-only
     issue comments, PR workflow fields as before);
   - records fast state (`last_published_signature`, `deep_candidates_used`),
     with no merge-pending flag; fast does not wait for deep.

3. **finalize-fast**
   - commits only `.ci-state/automation.json` via
     `automation state-commit --kind fast` (guarded to
     `li159362/ascend-sglang-ci-bot`); if evidence failed, it commits the
     prepared checked-only state so the next hour retries; `no_publish` skips
     commit.

4. **dispatch-deep**
   - runs only after fast publish + fast state commit, when
     `changed == 'true'`, `deep_needed == 'true'`, and `no_publish` is false;
   - `automation dispatch-deep` re-evaluates `deep_needed` against the latest
     `.ci-state/deep.json` at dispatch time (so a deep run that finished between
     fast prepare and dispatch is not duplicated), then queries
     `gh run list --workflow npu-ci-ai-deep.yml --repo li159362/ascend-sglang-ci-bot`,
     and if any run is queued/in-progress (also waiting/requested/pending), it
     does **not** dispatch;
   - otherwise runs
     `gh workflow run npu-ci-ai-deep.yml --repo li159362/ascend-sglang-ci-bot --ref <ref> -f day=<day> -f problems=<deep_needed CSV>`
     with `GH_TOKEN` (`actions: write`); the helper refuses any repo other than
     the personal bot repo (never sglang).

Fast permissions: `contents: write`, `issues: write`, `pull-requests: read`,
`actions: write` (personal deep dispatch only). Fast concurrency:
`npu-ci-ai-fast`, `cancel-in-progress: false`. Fast schedule is **commented**
(`0 * * * *`) for the owner to enable after manual verification.

## Deep workflow (dispatch-only, one at a time)

`workflow_dispatch` inputs: `day` (default current Beijing day), `problems`
(optional CSV; empty = all current problems), `no_publish` (boolean).
Concurrency: `npu-ci-ai-deep`, `cancel-in-progress: false`. No schedule.
Permissions: `contents: write`, `issues: write`, `pull-requests: read`; no
`actions` permission.

Jobs:

1. **prepare** (`automation deep-prepare`)
   - computes fresh day facts (`day-facts-v1`, including in-progress runs) and
     `problem_signatures`; filters the optional `problems` CSV to current
     problems (unknown IDs are reported, not fatal);
   - writes `day-facts.json` + `requested.json` (`problems`,
     `problem_signatures`, `requested_signatures`, `unknown_problems`), and
     outputs the deep matrix; does not read/write fast/deep state.

2. **evidence** baseline (`automation deep-baseline`)
   - runs evidence-only notes on the prepared facts and uploads a baseline
     artifact; **does not publish**. Merge recomputes evidence anyway, so a
     baseline runtime failure does not block the deep merge (both jobs still
     require the shared Volcano secret preflight).

3. **deep** matrix (`automation deep --problem-id ... --timeout 0`)
   - one job per requested problem, read-only SGLang checkout
     (`persist-credentials: false`, `filter: blob:none`, `fetch-depth: 0`),
     pinned OpenCode, OpenCode receives only `VOLC_API_KEY`/`VOLC_BASE_URL`
     (no GitHub token), no artificial timeout/token cap; a failed/timed-out job
     writes a `.failed.json` marker and uploads whatever it has; `fail-fast:
     false`.

4. **merge** (`automation deep-merge`)
   - **recomputes fresh day facts + fresh evidence at merge time** (another
     OpenCode evidence pass on the latest facts), so results include fast
     changes that happened while deep was running;
   - loads deep candidate files and failure markers; validates candidate shape
     against the latest facts; a candidate prepared for an older problem
     signature is **stale** and not merged, and the problem is marked `failed`
     (rerun needed); missing/failed candidates are marked `failed`;
   - merges candidates (new valid + prior `done` deep state matching latest
     signatures) into the latest evidence notes; evidence findings are primary
     and preserved (e.g. #62322);
   - runs the timeline gate (`validate_notes` with `TimelineVerifier`);
     #53224 is rejected (merged after first failure), #54400 is accepted at LOW;
     any valid ancestor in the `(last pass, first fail]` window is accepted
     (e.g. #62273/#50376 when their real timelines pass);
   - writes only the deep state artifact (`deep-state.json`), fresh facts,
     merged raw/clean notes, validation and merge report; **no publish, no
     commit, no fast state write** in this job.

5. **finalize-deep**
   - after merge succeeds and when not `no_publish`, commits only
     `.ci-state/deep.json` via `automation state-commit --kind deep` (guarded
     personal repo). Deep state is committed **before** the final publish.

6. **publish-deep** (job-level `concurrency: npu-ci-ai-publish`)
   - runs after finalize-deep, only when not `no_publish`;
   - runs `publish` on the fresh facts + merged notes: validates/timeline-gates,
     idempotent UPSERT/PATCH of the daily issue, read-only comments, export
     `ai-report-*.json`; uploads `dashboard-export-deep`.
   - Deep final publish therefore includes the latest facts/evidence and the
     committed deep candidates. If publish fails after the state commit, fast
     can still merge the committed deep candidates on its next change; fast is
     never blocked. `no_publish` skips deep state commit and publish/export.

## State schemas

### Fast state `.ci-state/automation.json` (`automation-state-v1`)

```json
{
  "schema_version": "automation-state-v1",
  "updated_at": "2026-12-30T09:00:00Z",
  "days": {
    "2026-12-29": {
      "last_checked_at": "...",
      "last_checked_signature": "...",
      "last_published_at": "...",
      "last_published_signature": "...",
      "last_evidence_at": "...",
      "last_evidence_signature": "...",
      "publish_stage": "fast",
      "deep_candidates_used": ["R26166e8d"],
      "problem_signatures": {"R...": "..."},
      "runs": [{"id": 0, "workflow": "...", "status": "completed", "conclusion": "failure"}],
      "problems": ["R..."],
      "pending": null
    }
  }
}
```

Fast state **never stores deep candidates** and has no `deep`/`merge_pending`
fields. Fast writes only `automation.json`; deep never writes it.

### Deep state `.ci-state/deep.json` (`deep-state-v1`)

```json
{
  "schema_version": "deep-state-v1",
  "updated_at": "2026-12-30T09:00:00Z",
  "days": {
    "2026-12-29": {
      "problems": {
        "R26166e8d": {
          "signature": "<problem signature the candidate was validated against>",
          "status": "done",
          "candidates": [{"schema_version": "deep-candidate-v1", "problem_id": "R26166e8d", "suspects": [], "fixes": []}],
          "completed_at": "2026-12-30T08:15:00Z",
          "run_id": "123456789",
          "error": null
        },
        "R78b74b3a": {
          "signature": "<latest problem signature>",
          "status": "failed",
          "candidates": [],
          "completed_at": "2026-12-30T08:15:00Z",
          "run_id": "123456789",
          "error": "deep job timed out"
        }
      }
    }
  }
}
```

- `status` is `done` or `failed`; `done` entries must have a non-empty
  `candidates` list and a matching `signature` to be used by fast/deep merge.
- A compact `{YYYY-MM-DD: {problems: {...}}}` form is accepted when loading.
- Deep state is written only by the deep workflow. Fast reads it for
  `deep_needed`/`dispatch_deep` and for merging done candidates before fast
  publish.

Initial tracked files: `.ci-state/automation.json` and `.ci-state/deep.json`
(empty `days`).

## Concurrency, races, and publishing

- **Computation is never serialized across fast/deep**: fast concurrency
  `npu-ci-ai-fast`; deep concurrency `npu-ci-ai-deep`. Deep's long matrix/merge
  never holds a shared lock.
- **Short publish lock**: the fast `evidence` job and deep `publish-deep` job
  both use job-level `concurrency: {group: npu-ci-ai-publish,
  cancel-in-progress: false}`. Because the fast evidence job holds this lock from
  checkout through publish, it reads `deep.json` after any preceding deep publish
  has committed its state, and deep's final publish is ordered relative to fast
  publishes. Fast may wait for deep's *short publish*, never for deep's
  computation.
- **Disjoint state files + guarded commit retry**: fast commits only
  `automation.json`, deep only `deep.json`; if a push races (non-fast-forward),
  `commit_state` pulls `--rebase --autostash` and retries the push once. Both
  helpers refuse any remote other than `li159362/ascend-sglang-ci-bot`.
- **Idempotent issue writes**: both workflows UPSERT/PATCH by the same title
  `[CI Monitor] NPU Daily Report - <Beijing day>` + label `ci-monitor`; deep's
  publish is the final merged writer.
- **Fail-isolated**: deep timeout/failure never blocks fast; a failed deep job is
  recorded as `failed` in deep state (or remains missing) and fast can still
  publish. The narrow window between deep's fresh merge and its short publish is
  covered by the shared publish lock and the merge-time fresh recomputation;
  fast changes arriving after deep's merge are included by the next fast change
  or deep dispatch.

## Enabling schedules / secrets

Repository secrets on `li159362/ascend-sglang-ci-bot`:

- `VOLC_API_KEY` — Volcano gateway API key (required for OpenCode);
- `VOLC_BASE_URL` — Volcano OpenAI-compatible base URL (required);
- `SGLANG_READ_TOKEN` — optional read token for sglang API/checkout; falls back
  to `github.token` (public read).

No secret is written to files or logs. The generated OpenCode config contains
only `{env:VOLC_API_KEY}` / `{env:VOLC_BASE_URL}`; the child's `XDG_CONFIG_HOME`
and `GH_CONFIG_DIR` point to empty temp dirs, `OPENCODE_CONFIG_CONTENT` and
GitHub tokens are removed, and captured output is redacted.

Enablement order:

1. Run the **fast** workflow manually (`workflow_dispatch`) with `no_publish=true`
   or a specific `day`; verify `prepare`/`evidence`/export/state artifact and
   then a real fast test (fast publish, fast state commit, dispatch decision).
2. Manually dispatch **deep** for the same `day`/`problems`; verify fresh
   facts/evidence, deep candidates, timeline gate, `.ci-state/deep.json` commit,
   and the PATCHed issue/export.
3. Uncomment the fast `schedule:` block (`0 * * * *`) and commit it. Deep has no
   schedule and is only dispatched by fast (or manually); fast skips dispatch
   when a deep run is queued/in-progress.
4. Keep the deep workflow dispatch-only; its concurrency group allows one deep
   workflow at a time (`cancel-in-progress: false`).

`force=true` on fast forces a new fast report and deep dispatch for all current
problems even if signatures match. `no_publish=true` on fast: evidence/export
only, no state commit, no deep dispatch. `no_publish=true` on deep: facts/
evidence/deep/merge artifacts only, no deep state commit, no publish/export.

## OpenCode + Volcano model

Model: `火山AI网关/dashscope/deepseek-v4.1-flash`; workflows install pinned
`opencode-ai@1.19.6`. Provider config is generated by
`npu_ci_bot/opencode_runtime.py` with env placeholders only:

```json
{
  "provider": {
    "火山AI网关": {
      "npm": "@ai-sdk/openai-compatible",
      "options": {"baseURL": "{env:VOLC_BASE_URL}", "apiKey": "{env:VOLC_API_KEY}"},
      "models": {"dashscope/deepseek-v4.1-flash": {"name": "DeepSeek-V4.1-Flash"}}
    }
  }
}
```

- Temp config is passed via `OPENCODE_CONFIG` and deleted after the run; local
  OpenCode config is never read/copied.
- Deep runs use `--timeout 0` (no explicit timeout/token cap; GitHub Actions
  platform 6h limit still applies). Fast evidence and deep baseline/fresh-evidence
  use 900s by default.
- Caveat: verify `{env:...}` substitution for provider options once against the
  pinned OpenCode version with real secrets before enabling the fast schedule.

## Dashboard fields

### PR workflow filter

Every `prs[]` entry (cause, fix, fix_candidate) carries `workflow` (primary) and
`workflows` (all source workflows list); PR metadata enrichment preserves them.
Known fix #62322 is exported with `workflow: "nightly-test-npu.yml"`.

### Issue comments (read-only)

After UPSERT, publish does a read-only paginated GET of issue comments and writes
`issue_comments` (`author`, `url`, `body`, `created_at`, `updated_at`, `is_bot`)
plus `issue_comments_meta` (`total`, `included`, `excluded_bot`,
`excluded_bot_logins`, `issue_number`). Bot comments (`type == "Bot"`, `*[bot]`,
`github-actions[bot]`) are excluded by default and counted; no comment write
methods exist. Fetch failure yields `[]` + `error`, never fake comments.
`--no-publish` yields empty comments with `available: false`.

### Timeline gate

A suspect (single `suspect` or `suspects[]`) must satisfy:

- commit is an ancestor of `first_seen.head_sha`;
- commit is not already an ancestor of `last_pass.head_sha`;
- merge/commit time is not at/before last pass and not after first failure;
- precedence: local read-only git cache → GitHub compare API → merge-time window
  fallback; fail closed when a verifier is injected (publish/deep-merge always
  inject one).

Pinned 12/29 case: #53224 (merge `15875e035...`, `2026-12-26T01:17:18Z`, after
first failure `2026-12-25T16:05:55Z`) is **rejected**; #54400 (`28bf1376...`,
`2026-12-25T01:24:38Z`, ancestor of `29b0d26...`) is **accepted at LOW**; known
evidence fix #62322 is preserved; a fix depending solely on a rejected suspect
becomes `fix_candidate` / "Later fix candidate". The gate is generic, so other
valid suspects (e.g. #62273/#50376 when their real timeline passes) pass the same
checks.

## Local invocation

```bash
# Fast prepare (reads automation.json + deep.json; no AI)
python -m npu_ci_bot.cli automation prepare --day 2026-12-29 \
  --state .ci-state/automation.json --deep-state .ci-state/deep.json \
  --state-out out/prepare/state-prepared.json \
  --facts-out out/prepare/day-facts.json \
  --decision-out out/prepare/decision.json

# Fast evidence + merge done deep candidates + publish/export
python -m npu_ci_bot.cli automation evidence --facts out/prepare/day-facts.json \
  --decision out/prepare/decision.json --state out/prepare/state-prepared.json \
  --deep-state .ci-state/deep.json --state-out out/evidence/state-evidence.json \
  --out-dir out/evidence --export-dir out/export \
  --model "火山AI网关/dashscope/deepseek-v4.1-flash"

# Fast state commit (fast kind, guarded) / dispatch decision
python -m npu_ci_bot.cli automation state-commit --kind fast --state out/evidence/state-evidence.json --repo-dir .
python -m npu_ci_bot.cli automation dispatch-deep --day 2026-12-29 --problems R26166e8d --dry-run

# Deep: prepare -> baseline -> per-problem deep -> fresh merge/gate/state -> publish
python -m npu_ci_bot.cli automation deep-prepare --day 2026-12-29 --problems R26166e8d \
  --facts-out out/prepare/day-facts.json --requested-out out/prepare/requested.json
python -m npu_ci_bot.cli automation deep-baseline --facts out/prepare/day-facts.json --out-dir out/baseline
python -m npu_ci_bot.cli automation deep --facts out/prepare/day-facts.json --problem-id R26166e8d \
  --repo-dir /path/to/read-only/sglang --out-dir out/deep/R26166e8d --timeout 0
python -m npu_ci_bot.cli automation deep-merge --day 2026-12-29 \
  --state .ci-state/deep.json --state-out out/merge/deep-state.json \
  --prepared out/prepare/requested.json --deep-dir out/deep --out-dir out/merge \
  --run-id local-1
python -m npu_ci_bot.cli automation state-commit --kind deep --state out/merge/deep-state.json --repo-dir .
python -m npu_ci_bot.cli publish --facts out/merge/fresh-facts.json \
  --notes out/merge/notes.merged.raw.json --out-dir out/publish --export-dir out/export
```

Existing `draft`/`publish` commands remain for manual use; deep analysis is
`automation deep` / deep workflow.

## Tests and smoke evidence

- `python -m pytest -q` → **95 passed** (unit/integration; no external network,
  no OpenCode calls, no GitHub issue writes).
- Coverage highlights: fast jobs do not need/wait for deep; fast dispatches deep
  only when changed+deep_needed+no active deep; active queued/in_progress runs
  suppress dispatch; dispatch guard refuses sglang; deep is dispatch-only with
  `npu-ci-ai-deep` concurrency and shared `npu-ci-ai-publish` publish job lock;
  fast merges done deep candidates before publish; fast state has no deep fields;
  deep state is separate and only deep writes it; deep merge recomputes fresh
  facts+evidence and gates #53224/#54400; evidence fix #62322 preserved; commit
  retry after rebase; workflow YAML syntax/schedule/secrets/no rerun-comments.
- No real issue publish, real OpenCode run, or network-heavy full-day collection
  was run for this change.

## Caveats / operator notes

- Fast schedule remains commented; owner enables after manual fast test. Deep
  never runs on a schedule.
- Real OpenCode `{env:...}` substitution must be confirmed once on the pinned
  version with real secrets.
- Fast dispatches deep only on a **change** (or `force`); a failed deep run is
  not retried hourly on unchanged facts — the next fast change or a manual/force
  dispatch retries it.
- Fast may wait for deep's short publish job (shared lock), never for deep's
  long computation.
- Deep state commit happens before deep publish; if publish then fails, deep
  candidates are committed and fast can include them, but the issue may remain
  at the previous report until deep is rerun or fast changes.
- If fast dispatch itself fails after fast state commit, the same signature will
  not auto-retry hourly; use `force` or manual deep dispatch.
- Issue comments are read-only and fetched only after a real UPSERT; bot comments
  are excluded and counted; human comments are rendered by the dashboard.
- Dashboard should filter on `prs[].workflows`; `workflow` is primary.
- `SGLANG_READ_TOKEN` is optional; `VOLC_API_KEY`/`VOLC_BASE_URL` are required
  and fail fast in OpenCode jobs when missing.
