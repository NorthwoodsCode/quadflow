# What changed from `four-agent-system`, and why

The original repo, `four-agent-system` (a private, Codex-built predecessor that is not published), was reviewed twice, on 2026-11-02 and
2026-11-09, the second time by three independent reviewers with a skeptic each. This repo is the response.
The tables record what those reviews found and what changed here; the paths in the `Original` column
point into the private repo and cannot be followed. The spine was kept; the parts that made it brittle or unrealistic were replaced.

## Kept

| Idea | Original | Here |
|---|---|---|
| Deterministic orchestrator owns order, verification, handoffs and approval | `four_agents/engine.py` | `four_roles/engine.py` |
| Fresh session per role; the Reviewer never sees the Builder's narrative | yes | yes, enforced by packet construction |
| Checks run by the orchestrator in bubblewrap, never by a worker | yes | yes, same mount and limit design |
| Evidence over exit codes | completion counts in one process | parent-child runner with an on-disk count |
| Bounded repairs with routing | yes | yes, plus triage mode and the mutation check |
| Approval bound to the hash of the verified working copy | yes | yes, and a mismatch no longer changes state |
| Honest vocabulary: installed, logged in and a completed request are three facts | yes | yes |
| Simulated providers for tests | yes | yes, as `ScriptedWorker`, also used for the offline demo |

## Changed, with the finding that motivated it

| Finding in the original | Change here |
|---|---|
| Workers had no tools and returned whole-file JSON replacements; the only realistic thing was the prose | Workers are `claude -p` sessions with Read, Grep, Glob and, for Builder and QA, Edit and Write, inside the working copy |
| Ownership was a path allowlist on JSON edits | Ownership is a PreToolUse hook plus a post-stage hash diff that reverts the whole attempt on a violation |
| Whole-repo integrity hashing: a README edit or one run without `-B` blocked every run | Only the contract files are protected (task, roles, checks, hooks); caches are ignored at any depth |
| `approve` with a wrong hash flipped a verified run to BLOCKED | `approve` raises and changes nothing on any mismatch |
| Every transient failure was terminal; stranded RUNNING runs could only be reset | Infrastructure failures revert the attempt and are retryable; `retry` also recovers an interrupted orchestrator |
| Unit-test evidence could be forged from inside the test process by a two-line print | The trusted parent never imports worker code and requires a complete result matching its own count; the residual is documented |
| QA saw the Builder's code and nothing checked that its tests caught the bug | The mutation check runs QA tests against the template and requires failures |
| Configuration rejected anything but the built-in greeting task | Task, allowed paths, checks and limits are configuration; `tasks/discount/` proves it |
| Codex-centric with a sixteen-flag denylist and Claude limited to Reviewer | One provider, Claude Code, for every role; no Codex |
| Approval was a hash paste with no artifact view | `show` prints requirements, diff, QA tests, observed checks and the review before the hash |
| Stale `last_failure` evidence reached later repairs | cleared whenever a verification passes |
| Preflight repeated several CLI calls per role per stage | one `inspect` per orchestrator process |
| Docs recorded a sandbox blocker that belonged to the authoring agent's environment | the README states what has and has not run live |

## Found by the review of this repo, and fixed before the first commit

Three independent reviewers and three skeptics looked at the finished code on 2026-11-09. They
confirmed, and this repo fixed: a triage flag that was dropped when a Reviewer's triage attempt was invalid,
which looped forever; check failures that threw away a finished attempt and repeated the model call;
unhandled exceptions that left a run RUNNING; a hook command whose `tests_qa/*` pattern the shell
expanded before the hook saw it; a hook that failed open when it crashed; Reviewer packets that
carried Builder prose through non-passing reports; prompts that never told the Reviewer that triage
requires a FAILED outcome with a target; a misleading repair reason for a misnamed test file; and a
mutation check that counted import errors as sensitivity. They also asked for fault scenarios in the
offline demo and for the live adapter to be tested at all, both now done.

## Added after the first review round

Task sources (`dir` and `git`, with a pristine `original/` per run), the `command` check kind with
`expect_output`, `forbid_output` and `fail_output`, `exclude` for unit-test checks, `/etc/alternatives`
and configurable read-only binds in the sandbox, `profile_overrides` in the contract with the `--task`
switch, the `patch` command built on `git diff --no-index --binary`, and the `demo/` shop project with
eight runnable tickets. A second review round on 2026-11-09 then found, and this repo fixed: a run marked
retryable that died after an unexpected error because the expected working-copy hash was updated
before the attempt was committed; patches `git apply` rejected for files without a final newline or
with CRLF; symlinks in a git source surfacing only at the QA stage; half-built run directories after
creation errors; a purity acceptance case that could not see mutation; and worker-facing wording in the
demo that contradicted a ticket.

## Deliberately not carried over

- The Codex adapter and its stream parser.
- tmux panes and the HTML guide. The artifacts are plain files; `status` and `show` are the viewers.
- The requirement that every profile match the built-in greeting task.
- Session-ID "freshness" evidence that compared a UUID the orchestrator had generated itself.
- The recorded-validation prose and the manual stage-by-stage walkthrough as a separate document.
  `stage` still runs one role at a time, and the README's live quick start uses it for the first call.

## A regression, on purpose

The original's workers had no tools at all, so the only thing a worker could do was return text.
Here Builder and QA edit files with real tools and every worker can read the working copy, and the
CLI process itself has network access and the user's login. The ownership hook, the post-stage
revert and the absence of Bash and network tools limit what a worker can do to the copy, not what
the CLI process could do if it were compromised. That trade is what makes the exercise resemble
real agentic coding, and it is stated in the README's limitations.

## Still behavioral

Prompts are not boundaries. Whether a worker follows its role file, how good the QA tests are beyond
sensitivity, whether the Reviewer is careful, and whether a worker ignores instructions planted in
files all remain the model's behavior. The structure makes these visible in the artifacts; it does not
make them impossible.
