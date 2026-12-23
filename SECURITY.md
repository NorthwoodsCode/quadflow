# Security policy

quadflow is a standard-library teaching tool, not a hardened product. Please report security problems privately.

## Reporting

Use GitHub's private vulnerability reporting: open the repository's Security tab and choose "Report a vulnerability".
Please do not file public issues for vulnerabilities. This is a personal project, so I answer when I can and make no promise about timing.

## Trust boundary

- What the orchestrator enforces, and what it only asks of the models, is listed in the README section
  [What is enforced, and what is only asked](README.md#what-is-enforced-and-what-is-only-asked).
- Known limits are in [Limitations, stated plainly](README.md#limitations-stated-plainly). Notably, workers are not
  sandboxed beyond tool restrictions and a write-scope hook, and unit-test evidence can be forged on purpose by code
  running inside the test process.
- The verifier and the checks run inside a bubblewrap sandbox with the network off. Workers have no Bash tool.
- Keep secrets out of any working copy a run uses.

## Sharing run evidence

Use synthetic inputs for public runs. Before adding anything under `docs/runs/` or `tests/fixtures/`, inspect prompts, responses, logs, patches, filenames and metadata together. Check for copied client code, personal paths, credentials and material the contributor cannot redistribute. Verify applicable provider terms. Keep original private runs outside the repository and export only the reviewed example.
