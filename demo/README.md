# Shop back office: a project built to be operated on

This small shop system exists so the four roles have something real to work on. Every module is
short, the tests pass, and several bugs and gaps are seeded on purpose. Each one has a ticket in
`tickets/`, and all but one have a contract in the parent project under `tasks/demo-*`. The point is
to watch SCOUT, BUILDER, QA and REVIEWER work a ticket, read the artifacts, and approve or reject
against evidence, so keep your own hands off the seeded bugs.

## Run it

```bash
cd demo
python3 -B -m unittest discover -s tests        # the baseline suite: green, bugs and all
python3 -B -m shop --help
python3 -B -m shop picklist ORD-1003              # sorted by SKU, not by aisle: ticket 09
python3 -B -m shop alerts --threshold 2           # misses SPOON-03 at exactly 2: ticket 06
python3 -B -m shop inventory reserve TEA-02 1     # goes to -1 instead of refusing: ticket 04
```

## Run a ticket through the four roles

From the parent project. Offline first, with scripted roles that apply the reference solution:

```bash
cd ..
python3 -B -m quadflow new --profile profiles/demo.json --task tasks/demo-04 --scripted --id demo-04
python3 -B -m quadflow auto demo-04
python3 -B -m quadflow show demo-04
python3 -B -m quadflow scenarios --profile profiles/demo.json --task tasks/demo-04
```

Then live, with Claude Code, which spends your subscription usage:

```bash
python3 -B -m quadflow new --profile profiles/demo.json --task tasks/demo-01 --id live-01
python3 -B -m quadflow stage live-01     # Scout only; read the handoff before continuing
python3 -B -m quadflow auto live-01
python3 -B -m quadflow patch live-01     # a git-applicable patch for this directory
```

The contract's `source` points at this directory, so a run copies it as it is on disk. Once this
repository has commits, switching the source to `git` with a ref pins a run to a commit instead.

Ticket 01 has run live this way, on 2026-12-08 with Sonnet on every role, for $0.17 in all. The record,
with every handoff, packet, check and the patch, is [`../docs/runs/live-demo-01/`](../docs/runs/live-demo-01/).

## The tickets

| Ticket | Seeded situation | What the run shows |
|---|---|---|
| 01 trim customer names | `display_name` keeps surrounding whitespace | the happy path, cheapest live run |
| 02 discount at exactly $100 | `>` where the spec says at least, and a bare 10000 | an acceptance-testable fix plus a review-only requirement |
| 03 refund rounding | `round()` rounds half to even, so two half-cent cases come out a cent short | a numeric bug caught by exact acceptance cases, with a review-only ban on float arithmetic |
| 04 reservations never negative | the existing test asserts the oversell | the "tests were wrong" path: the contract carves that test out of baseline and gives it to QA |
| 05 orders export as CSV | no such subcommand | a new feature across two modules, black-box acceptance through the CLI |
| 06 low-stock at the threshold | `<` where the spec says at or below | the plain path on a second module, with two failing acceptance cases |
| 07 platinum loyalty tier | the tier table lives in code and in `docs/SPEC.md` | contract files and code change together, or acceptance fails |
| 08 make the CLI nicer | no observable acceptance | a ticket the workflow refuses: there is no contract to write |
| 09 pick-list order | sorted by SKU instead of aisle, shelf, SKU | a review-only requirement, purity, caught by the Reviewer and not by checks |

Ticket 08 has no `tasks/demo-08`. That is the lesson: with nothing observable to check, QA has
nothing to pin and the Reviewer has nothing to judge, so the rule from the [fundamentals workflow](https://github.com/NorthwoodsCode/fundamentals/tree/main/workflows/four_agent_coding) applies: write the
acceptance criteria first or do not bother.

The default offline run of every ticket is the happy path. The Reviewer catches in rows 02 and 09, the
out-of-scope edit in row 04 and the spec drift in row 07 are scenarios, run with `--scenario`:

```bash
python3 -B -m quadflow new --profile profiles/demo.json --task tasks/demo-02 --scripted --scenario bare-number --id s02
python3 -B -m quadflow new --profile profiles/demo.json --task tasks/demo-04 --scripted --scenario builder-fixes-the-test --id s04
python3 -B -m quadflow new --profile profiles/demo.json --task tasks/demo-07 --scripted --scenario spec-drift --id s07
python3 -B -m quadflow new --profile profiles/demo.json --task tasks/demo-09 --scripted --scenario mutates-input --id s09
```

In a live run those catches depend on the live Reviewer; the scenarios show what the orchestrator
does with them.

## Where things live

- `shop/`: the application. `tests/`: the baseline suite. `data/`: sample orders, stock, locations.
- `docs/SPEC.md`: the numbers that are locked, mirrored by the code.
- `tickets/`: one markdown file per ticket, the human-facing request.
- `../tasks/demo-NN/`: the contract for a ticket: `task.json`, `checks/acceptance.py`, a reference
  `solution/` the scripted roles apply, and `scripted.py` with the ticket's fault scenarios.
