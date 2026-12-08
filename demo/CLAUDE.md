# Shop back office

A small standard-library Python project: customers, pricing, refunds, inventory, orders, alerts,
picking. Money is integer cents. `docs/SPEC.md` is the source of truth for every number in the
pricing rules.

## Commands
- Tests: `python3 -B -m unittest discover -s tests`
- CLI: `python3 -B -m shop --help` (run from this directory; data files are under `data/`)

## Conventions
- Standard library only. Type hints on every signature. Frozen dataclasses for records.
- Functions are pure where they can be: return new values, never mutate inputs.
- Tests are flat: `tests/test_<module>.py`, `test_*` methods inside `unittest.TestCase` classes,
  no inheritance between test classes, no generated tests.
- Changing a number in `docs/SPEC.md` sections 2 or 3 means changing the spec and the code together.

## About this repository
Its tickets live in `tickets/`, and the contracts that run them live in the parent project under
`tasks/demo-*`. A role working on a ticket changes only what its packet allows.
