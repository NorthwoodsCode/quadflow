# quadflow

Four roles, one orchestrator. Nothing ships on its own say-so.

[![ci](https://github.com/NorthwoodsCode/quadflow/actions/workflows/ci.yml/badge.svg)](https://github.com/NorthwoodsCode/quadflow/actions/workflows/ci.yml)
[![license: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

> A supervised coding exercise. SCOUT, BUILDER, QA and REVIEWER are fresh Claude Code sessions with
> role-scoped tools. A deterministic Python orchestrator owns the order, file ownership, verification
> and the approval gate. Standard library only; nothing to install beyond Python 3.12, bubblewrap and
> Claude Code.

**Why it matters.** The orchestrator, not the model, decides what counts as done.

**Result so far:** one full live run (2026-12-08, demo ticket 01, Sonnet on every role): SCOUT,
BUILDER, QA and REVIEWER all passed in 4 sessions and 22 turns for $0.17, and the owner approved the
exact verified snapshot by hash. The whole record is in [`docs/runs/live-demo-01/`](docs/runs/live-demo-01/README.md).

**Try it offline in three commands** (no model, no quota): `python3 -B -m quadflow doctor --scripted --strict`,
then `python3 -B -m quadflow new --scripted --id demo`, then `python3 -B -m quadflow auto demo`.

`demo/` is a small shop back office built to be operated on: nine tickets, eight with contracts, seeded
bugs the baseline suite does not catch, and reference solutions the scripted roles apply. Start there
once the greeting exercise makes sense; its [README](demo/README.md) lists the tickets and the lesson
each one shows.

This is the Claude Code version of the four-agent idea described in the
[fundamentals repo](https://github.com/NorthwoodsCode/fundamentals/tree/main/workflows/four_agent_coding) (`workflows/four_agent_coding/`). The scripted version there teaches the shape; this one runs it with a
real coding agent and keeps the gates in code. [docs/comparison.md](docs/comparison.md) explains what
was kept from the original `four-agent-system` repo, what changed, and why.

## Quick start

Everything can run offline first. The scripted provider stands in for the model, so you can see every
artifact of the loop before spending any quota.

```bash
cd quadflow                                  # your clone of this repository
python3 -B -m quadflow doctor --scripted --strict
python3 -B -m quadflow new --scripted --id demo
python3 -B -m quadflow auto demo
python3 -B -m quadflow show demo
python3 -B -m quadflow approve demo --snapshot <hash printed by show>
python3 -B -m quadflow reset demo --confirm demo
```

The offline demo can also show the loop going wrong, which is where most of the lessons are:

```bash
python3 -B -m quadflow scenarios
python3 -B -m quadflow new --scripted --scenario weak-qa --id demo-weak
python3 -B -m quadflow auto demo-weak
```

In `weak-qa` the first QA attempt writes a test that passes on the buggy template, the mutation
check catches it, the orchestrator sends QA back with the reason, and the second attempt pins the
contract. `status` shows both QA attempts in the history. The other scenarios cover an out-of-scope
write, a half fix caught by acceptance, a Builder that never fixes the bug, a wrong test the
Reviewer triages, a Reviewer rejection that reruns Builder, QA and Reviewer, and a failed CLI call
that `retry` resumes. The discount task adds `magic-number`, where every check passes and only the
Reviewer catches the requirement no check can test.

Then the live version. `doctor` checks the Claude Code CLI, its login, every flag the adapter uses and
the sandbox, and makes no model request. A live run spends your Claude subscription usage: four fresh
sessions on the happy path, more if repairs are needed.

```bash
python3 -B -m quadflow doctor --strict
python3 -B -m quadflow new --id first-live
python3 -B -m quadflow stage first-live        # runs only SCOUT: read-only, the cheapest live call
cat .runs/first-live/attempts/01-SCOUT-1/handoff.json
python3 -B -m quadflow auto first-live         # continue with BUILDER, QA and REVIEWER
python3 -B -m quadflow show first-live
```

Stop after the first `stage` and read the handoff. If the Scout's report parsed and `runtime.structured_output_source`
says `structured_output`, the CLI's structured output works as the adapter expects and the rest of the
run can proceed. If the stage is BLOCKED, `stderr.log` and `result.json` in the attempt directory say
why, and `retry` continues once the cause is fixed.

`python3 -B` keeps bytecode caches out of the tree. Forgetting it is harmless here: snapshots ignore
caches at any depth.

## The four roles

| Role | Tools it gets | May change | Receives | Checked after it |
|---|---|---|---|---|
| SCOUT | Read, Grep, Glob | nothing | task contract | nothing |
| BUILDER | Read, Grep, Glob, Edit, Write | the application paths in the contract | contract, Scout report, observed check failures on repair | baseline and acceptance |
| QA | Read, Grep, Glob, Edit, Write | its test folder | contract, diff against the original, observed checks | baseline, acceptance, its own tests, and the mutation check |
| REVIEWER | Read, Grep, Glob | nothing | contract, diff, observed checks; never the Builder's narrative | all checks rerun on the exact snapshot |

Nobody gets Bash. Workers cannot run code or tests. The orchestrator runs the configured checks in a
bubblewrap sandbox with no network, read-only mounts and resource limits, then attaches the observed
results to the handoff and to the next role's packet.

Each worker is one `claude -p` process in the run's working copy, with structured output, restricted
mode, no session persistence, no MCP servers, and a PreToolUse hook that denies writes outside the
role's allowed paths. The command line of every invocation is saved as `command.json` in its attempt
directory, so you can read exactly what was run.

## What is enforced, and what is only asked

| Property | How it holds |
|---|---|
| Stage order, repair cap, invocation cap, timeouts | code in `quadflow/engine.py` |
| Which tools a role has | `--tools`, `--allowedTools` and `--disallowedTools` on the CLI, chosen by the orchestrator |
| File ownership | the hook denies the write; after the stage the orchestrator diffs a hash snapshot and reverts every change of an attempt that touched anything out of scope |
| Verification | only the orchestrator runs checks, in the sandbox; a worker's claim to have tested is ignored |
| Unit-test evidence survives accidents | a trusted parent counts tests on disk with `ast`, runs them in a child, and accepts only a complete result whose count matches; an early exit, a crash or a skipped suite cannot pass |
| QA tests fail at least once on the original | the mutation check runs the QA tests against the original code and requires an assertion failure; errors do not count |
| Fresh context per role | a new process per role, no resume, no persisted session |
| Reviewer sees no worker prose | the Reviewer's packet carries requirements, diff, observed checks and orchestrator facts about earlier attempts, never the report text (summary, findings, evidence) written by Builder or QA. The diff and failing-check output are worker-authored content too; they arrive fenced, as data |
| Worker text stays data | report text, repair reasons and failing-check stderr tails are length-bounded, stripped of control characters and fenced before they reach another role; the diff is fenced but not clipped |
| Human approval | `approve` needs the hash of the exact verified working copy and refuses, without changing anything, on a mismatch |

Only asked, never enforced: that a worker follows its role prompt, that QA tests are thoughtful rather
than merely sensitive, that the Reviewer's judgement is good, and that a worker ignores instructions
found inside files. Two roles on the same model family share blind spots. The human reading `show`
before approving is the real last gate.

A heuristic scan of changed files (`os._exit`, `atexit`, `subprocess`, the evidence marker, and a few
others) is shown to the Reviewer and in `show`. It is advisory, never a gate.

## The local UI

```bash
python3 -B -m quadflow ui              # prints a one-time URL and opens it
python3 -B -m quadflow ui --read-only  # monitoring only: every action is refused
```

The UI is a viewer over the run directories with a few deliberate actions. It lists runs, shows each
run's facts, a "what to do now" line derived from its status, a stage track whose boxes open the
role's latest attempt, the attempts with three badges each (what the orchestrator concluded, what the
role claimed, what the checks measured), packets, reports, hook decisions, check tables, the diff split
per file, the QA tests and the review, and refreshes while a stage runs. From it you can create runs
(scripted by default; a live run needs a typed confirmation that names the cost), start or cancel the
orchestrator, retry, write the patch, reset (by typing the run id inline), and approve by pasting the
verified hash, which the page never fills in for you. When the working copy no longer matches the
verified hash the approval controls are replaced by a warning, the same situation in which the engine
refuses. Scripted runs carry a "scripted demo" marker in the header and the approval card. The Tickets
view lists the runs created from each ticket, and the Doctor view renders readiness as a checklist.
The address bar mirrors the view, run, tab and open attempt, so links such as
`?run=ID&tab=approve` or `?run=ID&attempt=03-QA-1` reopen the same place.

How it stays honest: reads are plain file reads and never take a run lock, so the page can watch a
stage in progress; `auto` and `stage` run as the command-line tool in a subprocess, so lock discipline
and Ctrl+C handling are exactly the CLI's and the UI is never the process holding a run; short actions
call the engine under its own brief lock. The server binds to loopback only, every API request needs
the token in the printed URL, mutating requests also need a loopback Origin and a JSON body, and the
Host header is checked. The review is shown after the measured checks and labelled as opinion.

## What a run leaves behind

```text
.runs/<id>/
  config.json            the frozen profile for this run, contract overrides applied
  state.json             status, next role, counters, verification, history with handoff hashes
  owner.json, .lock      the marker that this tool created the run, and the lock every writer takes
  original/              the pristine starting code: a template copy, a directory copy or a git export
  work/                  the working copy the roles edit; approval binds to its hash
  initial.json           proof that the original passed baseline and failed exactly the expected cases
  initial/<check>/       stdout and stderr of those initial checks
  candidate.patch        from `patch` once checks and review passed; `approved.patch` after approval
  attempts/NN-ROLE-k/
    packet.json          what the role was given
    prompt.txt           the same, rendered as the message the role read
    system_prompt.txt    roles/SHARED.md plus the role file
    command.json         the exact claude command line (live runs)
    settings.json        the hook configuration passed to the CLI (live runs)
    process.json         the worker's pid and start time (live runs)
    stdout.log, stderr.log, result.json   the CLI's output and result envelope (live runs)
    hook.log             the hook's decisions, when it fired
    report.json          the validated report
    handoff.json         report, runtime, actual changed files, scope violations, verification, outcome
    before/              the working copy before the attempt, used to revert it
    verification/<check>/  stdout and stderr of each sandboxed check
```

Every handoff is hashed into `state.json`, and `status` recomputes the hashes.

## Commands

All commands are `python3 -B -m quadflow COMMAND`.

| Command | Effect |
|---|---|
| `doctor [--profile P] [--task DIR] [--scripted] [--strict] [--json]` | local prerequisites; no model request; `--strict` exits 2 when blocked |
| `new [--profile P] [--task DIR] [--id ID] [--scripted] [--scenario NAME]` | create a run from the task's template or source; `--task` picks a contract, `--scenario` applies one scripted fault |
| `scenarios [--profile P] [--task DIR]` | list the fault scenarios the task's scripted roles can demonstrate |
| `stage ID [ROLE]` | run the next stage |
| `auto ID` | run stages until the run stops |
| `status ID [--json]` | one-screen summary with an integrity check |
| `show ID` | the artifacts to approve against: requirements, diff, QA tests, observed checks, review |
| `approve ID --snapshot HASH` | approve the exact verified snapshot |
| `patch ID` | write the verified diff as a git-applicable patch made with `git diff --no-index --binary`, `candidate.patch` before approval and `approved.patch` after, with the check and apply commands |
| `ui [--host H] [--port N] [--read-only] [--no-browser]` | local web UI for starting, watching and approving runs; loopback by default, token in the printed URL |
| `retry ID` | resume after an infrastructure failure or an interrupted orchestrator |
| `reset ID --confirm ID` | delete the run |

Run states: `IDLE` (ready for `next_role`), `RUNNING`, `AWAITING_HUMAN_APPROVAL`, `PASSED` (a human
approved), `FAILED` (a limit was reached or a disagreement could not be routed), `BLOCKED` (the run
cannot continue; `retryable` says whether `retry` applies). `stage` and `auto` exit 2 on `FAILED` or
`BLOCKED`.

## How failures are routed

- Baseline or acceptance fails after any stage: back to BUILDER with the observed output.
- The mutation check fails: the QA tests pass on the original code, so back to QA.
- QA's own tests fail on the Builder's code: the REVIEWER is asked to triage and must name BUILDER or QA.
- The REVIEWER reports FAILED with a repair target: that role runs again, then QA and REVIEWER again.
- The REVIEWER answers a triage question without naming BUILDER or QA: it is asked again, with the
  triage question kept open.
- A role writes outside its paths: everything from that attempt is reverted and the role is asked again.
- A role returns an unusable report: its in-scope edits stay and the role is asked again.
- Each of the above costs one repair cycle. The limit ends the run as FAILED.
- The CLI fails or times out: the attempt is reverted and the run is BLOCKED but retryable. `retry`
  runs the role again and costs no repair cycle.
- The checks cannot run after a valid attempt (a sandbox hiccup): the edits and the report are kept,
  the run is BLOCKED but retryable, and `retry` reruns only the checks. No model call is repeated.
- A contract file or the working copy changes outside the orchestrator: BLOCKED, not retryable.

## Adapting it to another task or another project

`tasks/discount/` is the second built-in task, and `tasks/demo-*/` are the eight contracts for the demo
project. None of them needed an engine change. A task directory holds the contract:

- `task.json`: title, requirements, the acceptance case names in order, and which of them the starting
  code must fail. Optional `source` and `profile_overrides`, below.
- `template/`, or a `source`: the code to operate on. `{"kind": "dir", "path": "demo"}` copies a
  directory under this project as it is on disk; `{"kind": "git", "path": "vendor", "ref": "HEAD",
  "subdir": "app"}` exports a committed tree with `git archive` and records the commit. Either way
  the run keeps a pristine `original/` copy next to its working copy.
- `checks/acceptance.py`: a black-box checker that prints a JSON list of cases with `name` and `passed`,
  running the checked code in child processes rather than importing it. `checks/acceptance_lib.py` in
  this project has the helpers; it is mounted read-only in the sandbox as `/checks`.
- `solution/` and `scripted.py` (optional): a reference solution the scripted roles apply, and the
  ticket's fault scenarios, so the ticket runs offline and the tests prove the contract is satisfiable.

`profile_overrides` lets one profile serve many tickets: per-role `allowed_paths`, `checks`,
`stage_checks` and `qa_check` from the contract replace the profile's. `python3 -B -m quadflow new
--profile profiles/demo.json --task tasks/demo-04` is how the demo does it.

Check kinds: `unittest` runs a flat folder of `test*.py` files through the counting runner, with an
optional `exclude` list of file names; `acceptance` runs the task's script; `command` runs any argv the
project itself uses, inside the sandbox, judged by `expect_exit`, an optional `expect_output` substring
and an optional `forbid_output` list (for example `skipped`). Substring evidence is weaker than the
counting runner, so a command used as the QA check must also declare `fail_output`, the text its tests
print when they fail, and only that text counts as noticing the bug. The sandbox mounts `/usr`, `/bin`, `/lib*` and `/etc/alternatives` read-only; a profile's
`sandbox.extra_ro_binds` adds more, for example a user-local Node install, and `sandbox.path` sets the
`PATH` inside. Network stays off.

Conventions the unit runner relies on: test files are `test*.py` directly in the folder, one test
method per case inside `TestCase` classes, no inheritance between test classes and no generated tests.

A real repository needs more than this tool promises: dependencies and build steps inside the sandbox,
secrets kept out of the working copy, and a judgement about letting a worker read the tree at all. The
`patch` command keeps the target repository read-only: apply the approved diff yourself, on a branch.

## Limitations, stated plainly

- Workers run unsandboxed. They have no Bash and no network tools, but the CLI itself has network access
  and your login. Keep secrets out of the working copy. This is a deliberate step down in isolation
  from the original repo's no-tools workers, traded for realism.
- Unit-test evidence is supporting evidence. Code that runs inside the test process can still forge a
  result on purpose; the parent-child runner stops accidents and early exits, not a determined forger.
  The acceptance checks, which never import worker code, are the gate that matters.
- Working copies live under `.runs/` inside this repo, below its `CLAUDE.md`. Claude Code reads
  `CLAUDE.md` files from the working directory's ancestors, and the result envelope does not say
  whether it did, so assume a worker may see this repo's `CLAUDE.md` and your user memory. The
  content here is harmless for a worker. Set `QUADFLOW_RUNS_DIR` to a directory outside any repo to
  keep working copies away from project instructions, and keep secrets out of memory files.
- The structured-output path has run live on one full run of all four roles and one earlier Scout.
  The parser also accepts a JSON report in the result text and labels which path it used in the handoff.
- Tool and permission semantics belong to the installed Claude Code. `doctor` checks that the flags
  exist, not what they do on the day. Permission denials reported by the CLI are recorded in the
  handoff and listed by `show`.
- The sandbox bounds CPU, memory, file size, descriptors and the size of its private `/tmp`, not the
  number of processes.

## Verified so far

| Date | What | Result |
|---|---|---|
| 2026-11-09 | Offline scripted loop, both built-in tasks, every scenario, through the real bubblewrap sandbox on Linux Mint, Python 3.12.3, bubblewrap 0.9.0 | passes |
| 2026-11-09 | `doctor --strict` against Claude Code 2.1.302 with a claude.ai login | PASSED, all flags present |
| 2026-11-09 | Adapter against a fake `claude` executable: stdin prompt, envelope, exit codes, timeout, result-text fallback | passes |
| 2026-11-09 | First live worker: one read-only SCOUT stage on the greeting task, Claude Code 2.1.302, claude.ai login | PASSED in about 31 s of CLI time (33 s wall clock), 6 turns, report arrived as `structured_output`, no permission denials, hook not needed; the envelope is saved as `tests/fixtures/live_scout_result.json`. The CLI version is from that day's `doctor` output, which the tree does not keep |
| 2026-11-09 | Demo project: the eight runnable tickets and four fault scenarios, offline through the real sandbox | all reach their designed end |
| 2026-12-08 | First full live run: demo ticket 01 (trim customer names) through SCOUT, BUILDER, QA and REVIEWER with `profiles/demo-sonnet.json` (Sonnet on every role), Claude Code 2.1.302, claude.ai login, working copies outside the repository via `QUADFLOW_RUNS_DIR` | AWAITING_HUMAN_APPROVAL after 4 sessions, 22 turns, 36 s of CLI time (41 s wall clock) and $0.17 at list price; every report arrived as `structured_output`; the hook allowed the Builder's one edit and the QA's one new file, both in scope, and denied nothing; no CLI permission denials; baseline 23/23, acceptance 6/6, QA 8/8, and 5 of the 8 QA tests fail on the original; the Reviewer passed on the exact snapshot and the owner approved that hash by hand the same day. The record is `docs/runs/live-demo-01/` |
| not yet | A live worker writing outside its scope | the hook's deny and the revert gate have fired only against scripted and fake workers; in the live run every write was in scope |

The first live Scout ran on the account's default model and the CLI reported a list-price cost of about
thirty cents for that one session. The full run on 2026-12-08 used `profiles/demo-sonnet.json`, which
sets `"model": "sonnet"` on every role, and cost $0.17 for all four sessions. Set `model` per role in
the profile to choose where to spend.

## Tests

```bash
make test            # fast tier, about 20 s: adapter, checks, profiles, sources, workspace
make test-loop       # the whole loop and every demo ticket with scripted roles, about 3 min
make test-sandbox    # the CLI smoke test through bubblewrap and the local UI; needs bubblewrap
make test-all        # everything: python3 -B -m unittest discover -s tests -t .
```

CI runs the fast and loop tiers and the UI tests on every push. The sandbox tier runs locally, because
the hosted runner has no bubblewrap; its tests skip themselves there.

The suite runs the whole loop with scripted roles and a direct (unsandboxed) verifier, exercises every
routing branch and every scenario, the ownership gate and hook (including its generated command through
a shell), the unit runner against a forged summary, both built-in task fixtures, every demo ticket and
scenario, directory and git sources with the patch command, the adapter's command line and parser, the
live adapter against a fake `claude` executable, and a command-line smoke test through the real sandbox
when bubblewrap is available. No test calls a model.

## Related

[Resume site](https://northwoodscode.github.io/resume/) · [dealer-quote-to-order](https://github.com/NorthwoodsCode/dealer-quote-to-order) (.NET and React proof of concept) · [AI-Cyber-Defense-Accelerator](https://github.com/NorthwoodsCode/AI-Cyber-Defense-Accelerator) (security dashboard showcase) · [fundamentals](https://github.com/NorthwoodsCode/fundamentals) (the teaching repo this builds on).
