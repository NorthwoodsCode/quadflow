# Live run `live-demo-01`: trim customer names

The first run of all four roles against live Claude Code sessions, recorded on 2026-12-08. The files
under `attempts/` and `initial/`, with `state.json`, `config.json` and `initial.json`, are the run's
own records, copied as the orchestrator and the CLI wrote them, except that paths under the owner's
home directory are shortened to `~` in `command.json`, `packet.json`, `prompt.txt` and `settings.json`.
`show.md` and `status.json` are command output captured after the approval, the two patches are what
`patch` wrote before and after it, and this page was written for the record.

## The run

| | |
|---|---|
| Task | `tasks/demo-01`, ticket 01 of the demo project: `display_name` keeps surrounding whitespace |
| Profile | `profiles/demo-sonnet.json`, `"model": "sonnet"` on every role; the CLI reported `claude-sonnet-5-5` |
| Claude Code | 2.1.302 with a claude.ai login (`require_subscription_auth` is on) |
| Working copies | outside the repository, `QUADFLOW_RUNS_DIR=~/quadflow-runs` |
| Commands | `doctor --strict`, `new`, `stage` for the Scout alone, `auto` for the rest, `show`, `patch` |
| End state | `PASSED`: the owner approved snapshot `885f3f09…` by hand the same day, after 4 invocations and 0 repair cycles |

| Role | Turns | CLI time | Wall clock | Cost | Report arrived as |
|---|---|---|---|---|---|
| SCOUT | 7 | 10.6 s | 12.2 s | $0.0489 | `structured_output` |
| BUILDER | 4 | 5.8 s | 7.0 s | $0.0394 | `structured_output` |
| QA | 7 | 9.7 s | 10.8 s | $0.0386 | `structured_output` |
| REVIEWER | 4 | 10.0 s | 11.0 s | $0.0395 | `structured_output` |
| Total | 22 | 36 s | 41 s | $0.1664 | |

CLI time is `duration_ms` from each result envelope. Wall clock is the process lifetime the
orchestrator measured. Cost is the list-price figure the CLI reports; a subscription login does not
pay it per request.

## What held

- The Builder changed one file, `shop/customers.py`, the only path its packet allowed. The QA wrote
  one new file under `tests/qa/`. The ownership hook logged one `allow` for each write and denied
  nothing. No attempt was reverted and no scope violation was recorded, so the hook's deny path and
  the revert gate did not fire in this run; they have still only fired against scripted workers.
- The CLI reported no permission denials in any of the four sessions.
- Checks after the Builder: baseline 23 of 23, acceptance 6 of 6. After QA, and again after the
  Reviewer on the exact snapshot: baseline 23 of 23, acceptance 6 of 6, QA 8 of 8, and the mutation
  check saw 5 of the 8 QA tests fail on the original code, which is what makes the QA suite count.
- Before any role ran, the orchestrator checked the untouched original: the baseline suite passed
  (23 of 23) and the acceptance check failed, which is the state a ticket has to start from. See
  `initial.json` and `initial/`.
- The Reviewer's packet carried the requirements, the diff, the observed checks and the tripwire
  note, and no Scout, Builder or QA prose. Only the Builder's packet carries the Scout report. See
  `attempts/04-REVIEWER-1/packet.json`, where `scout_report` is null.
- The advisory tripwire flagged `subprocess` in the QA test file. The Reviewer read the test and
  judged it benign: a fixed argv, a working directory and a timeout.
- The human gate closed the loop: `approve` with the verified hash moved the run to `PASSED` and
  recorded the approval in `state.json`. The patch written after approval is byte-identical to the one
  written before it, which is the point of approving a hash rather than a description.

## What is here

| Path | What it is |
|---|---|
| `show.md` | the `show` output: requirements, diff, QA tests, observed checks, review, sessions, approval state |
| `status.json` | the `status --json` output |
| `state.json` | the run state the orchestrator writes, with every check result on the verified snapshot |
| `config.json` | the resolved profile and task contract the run was created from |
| `initial.json`, `initial/` | the checks run on the untouched original before any role, with the original's snapshot hash, and their stdout and stderr |
| `candidate.patch`, `approved.patch` | the verified diff as `patch` writes it before and after approval, byte-identical; `git apply --directory=demo` applies either to the demo project |
| `attempts/NN-ROLE-1/handoff.json` | what the orchestrator recorded about the attempt: outcome, changed files, runtime facts, verification |
| `attempts/NN-ROLE-1/report.json` | the role's structured report, as parsed |
| `attempts/NN-ROLE-1/packet.json` | what the role received |
| `attempts/NN-ROLE-1/prompt.txt`, `system_prompt.txt` | what the role was told |
| `attempts/NN-ROLE-1/command.json`, `settings.json` | the `claude -p` argument list and the hook settings the orchestrator wrote for that session |
| `attempts/NN-ROLE-1/process.json` | exit code, timing, timeout flag |
| `attempts/NN-ROLE-1/hook.log` | the ownership hook's decisions, present for the two roles that may write |
| `attempts/NN-ROLE-1/verification/CHECK/` | stdout and stderr of each check the orchestrator ran after the stage |

## What is not here, and why

- `result.json` and `stdout.log` of each attempt are the raw CLI envelopes. The handoff keeps the
  facts the orchestrator used from them under `runtime`, and `tests/fixtures/live_scout_result.json`
  holds a complete envelope from the earlier live Scout.
- `stderr.log` was empty for all four attempts.
- `work/`, `original/` and `attempts/*/before/` are copies of the demo project. The difference between
  them is `candidate.patch`.
- `owner.json` and `.lock` are run bookkeeping: the tool marker that lets `quadflow` recognise the
  directory, and the empty lock file.

## Reproducing it

```bash
export QUADFLOW_RUNS_DIR=~/quadflow-runs
python3 -B -m quadflow doctor --strict --profile profiles/demo-sonnet.json
python3 -B -m quadflow new --profile profiles/demo-sonnet.json --task tasks/demo-01 --id live-demo-02
python3 -B -m quadflow stage live-demo-02      # Scout only; read the handoff before continuing
python3 -B -m quadflow auto live-demo-02
python3 -B -m quadflow show live-demo-02
```

Models change. A rerun will differ in wording, turn counts and cost, and may need a repair cycle.
