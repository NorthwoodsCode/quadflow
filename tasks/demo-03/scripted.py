"""Scripted roles for ticket 03: the reference solution."""
from pathlib import Path

from quadflow.scripted_support import solution_behaviours

BEHAVIOURS = solution_behaviours(Path(__file__).parent)
SCENARIOS = {}
