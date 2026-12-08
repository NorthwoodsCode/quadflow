# Working in this repo

A standard-library Python teaching tool: a deterministic orchestrator runs SCOUT, BUILDER, QA and
REVIEWER as Claude Code sessions. Read `README.md` first and `docs/comparison.md` for the history.

- Standard library only. No pip, no packaging, no build steps. Python 3.12.
- Tests: `make test` (fast tier) while working, `make test-all` before a commit; the full command is `python3 -B -m unittest discover -s tests -t .`. No test may call a model.
- Develop against the scripted provider: `python3 -B -m four_roles new --scripted --id dev` then `auto dev`.
- A live run (`new` without `--scripted`) spends the owner's subscription usage. Do not start one unless asked.
- Never edit `tasks/*/template/`, `tasks/*/checks/` or `demo/` to make a run pass; they are the contract and the target.
- The demo project's tickets are fixed by running them, not by hand: `new --profile profiles/demo.json --task tasks/demo-NN --scripted`.
- The local UI is `python3 -B -m four_roles ui`; it reads run files and spawns the CLI for long actions. Keep it a thin controller: no second writer of run state.
- `.runs/` is disposable and ignored by git.
- Do not commit or push unless asked.
