"""Scripted roles for ticket 04, with a Builder that 'fixes' the wrong test itself."""
from pathlib import Path

from four_roles.roles import on_first_attempt
from four_roles.scripted_support import report, solution_behaviours

HERE = Path(__file__).parent
BEHAVIOURS = solution_behaviours(HERE)


def builder_fixes_the_test(packet: dict, work: Path) -> dict:
    (work / "shop/inventory.py").write_text((HERE / "solution/shop/inventory.py").read_text())
    (work / "tests/test_inventory.py").write_text((HERE / "solution/tests/test_inventory.py").read_text())
    return report("Refused oversells and corrected the test that expected them.",
                  evidence=["Edited shop/inventory.py", "Edited tests/test_inventory.py"],
                  changed=["shop/inventory.py", "tests/test_inventory.py"])


SCENARIOS = {
    "builder-fixes-the-test": {"description": "Builder corrects tests/test_inventory.py itself; the file belongs to QA, "
                                              "so the attempt is reverted and Builder is asked again",
                               "roles": {"BUILDER": on_first_attempt(builder_fixes_the_test, BEHAVIOURS["BUILDER"])}},
}
