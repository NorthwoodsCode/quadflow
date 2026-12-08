PY = python3 -B

.PHONY: test test-loop test-sandbox test-all

# Fast tier, about 20 s: the adapter, the checks, profiles, sources and the workspace. No sandbox, no server.
test:
	$(PY) -m unittest tests.test_checks tests.test_claude_cli tests.test_fake_claude tests.test_profile tests.test_sources tests.test_workspace

# Loop tier, about 3 min: the whole state machine and every demo ticket, scripted roles, direct verifier.
test-loop:
	$(PY) -m unittest tests.test_engine tests.test_demo

# Sandbox and UI tier, about 30 s: the CLI smoke test through bubblewrap and the local web UI. Local only.
test-sandbox:
	$(PY) -m unittest tests.test_cli tests.test_ui

# Everything. The sandbox tests skip themselves where bubblewrap is absent.
test-all:
	$(PY) -m unittest discover -s tests -t .
