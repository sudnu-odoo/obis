"""A screen that was never reached: the click is told, not everything the wrong page shows."""

from obis.mcp import plan
from obis.mcp.server import about_missed_click, shot_warnings
from obis.mcp.shots import ClickFailed, OtherProblem


def _shots(problem: OtherProblem) -> dict[str, plan.ShotData]:
    return {"search": plan.ShotData(path="s.png", png=b"", map=[], problems=[problem])}


def test_a_missed_click_hides_the_notes_it_left_without_target() -> None:
    shots = _shots(ClickFailed('there is nothing called "Search" to click'))
    assert shot_warnings(shots) == ['there is nothing called "Search" to click']
    assert about_missed_click('search: Nothing called "dialog" on this screenshot.', shots)
    assert not about_missed_click('order: Nothing called "dialog" on this screenshot.', shots)


def test_other_problems_keep_the_notes_without_target() -> None:
    shots = _shots(OtherProblem("one row less than asked"))
    assert not about_missed_click('search: Nothing called "dialog" on this screenshot.', shots)
