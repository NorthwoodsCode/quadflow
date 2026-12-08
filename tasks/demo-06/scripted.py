"""Scripted roles for ticket 06: the reference solution."""
from pathlib import Path

from four_roles.scripted_support import solution_behaviours

BEHAVIOURS = solution_behaviours(Path(__file__).parent)
SCENARIOS = {}
