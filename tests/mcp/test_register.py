"""Which pages belong to a cash register, and what a scenario clicks."""

import pytest

from obis.mcp import register
from obis.mcp.scenario import Scenario


@pytest.mark.parametrize(
    ("page", "number", "login"),
    [
        ("/pos/ui/3", 3, False),
        ("/pos/ui/3/login", 3, True),
        ("/pos/ui?config_id=2", 2, False),
        ("/odoo/point-of-sale", None, False),
    ],
)
def test_register_pages(page: str, number: int | None, login: bool) -> None:
    assert register.register_of(page) == number
    assert register.shows_login(page) is login


def test_only_registers_shown_open_are_opened() -> None:
    pages = ["/pos/ui/3", "/pos/ui/1/login", "/pos/ui/3?x=1", "/odoo"]
    assert register.to_open(pages) == [3]


def test_only_the_sessions_opened_are_closed() -> None:
    assert "of [7]" in register.close_script("[7]")
    assert "of []" in register.close_script("")


def test_one_click_or_several() -> None:
    assert Scenario().clicks == ()
    assert Scenario(click="Confirm").clicks == ("Confirm",)
    assert Scenario(click=["Add a line", "Search"]).clicks == ("Add a line", "Search")
