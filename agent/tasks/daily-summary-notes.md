## Daily Summary Notes (NPU)

The daily issue's facts are produced by code: which tests failed in which job/run/commit, the error, how often, and the last-pass / first-fail commits. Code renders every table, count and link. Your job is the part needing judgement:

- **title**: the problem in a few plain words;
- **status**: what today's runs add beyond the counts (optional);
- **hypothesis**: top cause + confidence + strongest disconfirming evidence;
- **suspect**: only when the hypothesis blames a merged PR (must include evidence);
- **fix**: an open/merged PR that actually fixes this cause (optional);
- **triage**: one or two concrete next steps;
- **day**: TL;DR status and today's ask;
- **regroup / split**: only when facts/evidence show the grouping is wrong.

Do not invent problems, counts, PRs, SHAs, or test rows. Use **exactly the problem IDs from .ci-context/problems.md** as keys (they look like R + 8 hex; never use P1/P2 placeholders).

### Input files

- `.ci-context/problems.md`: facts by problem (tests, errors, jobs, runs, commits, hardware, history, code found).
- `.ci-context/evidence.md`: quoted log lines, run/commit facts, commits touching the failing test/code, fix candidates.
- `.ci-context/workflow-status.md`: runs and job outcomes.
- `.ci-context/previous-summary.md`: previous summary, if any (for "since last update").

Facts win over any other account. Verify every commit/PR before citing. You may open the job log link or the test/code at the tested commit when the quoted evidence does not settle the cause.

### What to write

For each problem whose heading says **notes asked this run**, plus the day:

- **title**: plain words, under ~200 chars. No `R` ID.
- **status**: optional; what today adds (e.g. "fails in 2 of the last 3 nights", "first seen today").
- **hypothesis**:
  - `confidence`: `FACT` | `HIGH` | `MEDIUM` | `LOW` | `SPECULATION`;
  - `text`: 1–2 sentences; if blaming a change, open with the PR + commit link;
  - `disconfirming`: strongest counter-evidence, or `none found`.
  - `FACT`/`HIGH` needs at least one evidence URL, else code lowers to `MEDIUM`.
- **suspect** (only if blaming a merged PR):
  - `repo` = `sgl-project/sglang` (NPU scope; do not blame `aiter`/Docker/infra here);
  - `pr`, `sha`, `confidence` (never higher than hypothesis), `evidence` (1–2 sentences a PR author can check), `last_pass_sha`, `first_fail_sha`, `related_prs`.
  - If the PR only added an already-failing test, it **exposed** rather than caused the failure; say so and do not use it as cause.
- **fix**: `{repo, pr}` when a real open/merged fix exists; `fix_note` optional.
- **triage**: concrete next steps.
- **day**:
  - `status`: `RED` | `YELLOW` | `GREEN`;
  - `since_last`: optional list;
  - `new`: optional text;
  - `better`: optional text;
  - `more`: optional list (max 3);
  - `ask`: list of concrete actions, plain words, linked;
  - `workflows`: optional short note per workflow.

### Output

One fenced `json daily-notes` block and nothing else:

````
```json daily-notes
{
  "day": {
    "status": "YELLOW",
    "since_last": [],
    "new": "",
    "better": "",
    "more": [],
    "ask": [],
    "workflows": {}
  },
  "problems": {
    "R1234abcd": {
      "title": "",
      "status": "",
      "hypothesis": {"confidence": "LOW", "text": "", "disconfirming": "none found"},
      "fix": null,
      "fix_note": "",
      "triage": "",
      "evidence": []
    }
  },
  "regroup": [],
  "split": []
}
```
````

- Keys of `problems` must be the display IDs in `problems.md`; any other key is dropped.
- Leave out `suspect`, `fix`, or any field with nothing to say.
- Text fields are Markdown on one line; no `@`-mentions, no HTML comments, no priority words.
- `evidence` holds GitHub URLs only (job/run pages, commits, PRs, files at commits).
- If you cannot establish a cause in the time available, write what evidence supports at a lower confidence; do not guess.
- Bot does not assign priority. Do not include P0/P1/Critical/High Priority.
