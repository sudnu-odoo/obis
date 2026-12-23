from pathlib import Path

import pytest

from odoo_ai.core.providers import Provider
from odoo_ai.core.search import search, snippet
from odoo_ai.core.transcript import Assistant, User
from odoo_ai.core.workspace import Workspace


def said(ws: Workspace, id: str, user: str, assistant: str) -> None:
    ws.append_transcript(id, [User(text=user), Assistant(text=assistant)])


@pytest.fixture
def ws(tmp_path: Path) -> Workspace:
    return Workspace(tmp_path)


@pytest.fixture
def ids(ws: Workspace) -> list[str]:
    ws.create_project("Acme")
    ws.create_project("Globex")
    a = ws.create_session("Acme", "Revise quotation", Provider.CLAUDE).id
    b = ws.create_session("Acme", "Stock report", Provider.CLAUDE).id
    c = ws.create_session("Globex", "Delivery window", Provider.CLAUDE).id
    said(ws, a, "Add a Revise Quotation button", "The original quotation is cancelled.")
    said(
        ws,
        b,
        "Show the expiration date on the stock report",
        "The lot's expiration_date is already printed under the barcode when it is set.",
    )
    said(ws, c, "A delivery window on orders", "Use the commitment date field.")
    return [a, b, c]


def test_finds_words_said_in_a_conversation_with_where_they_were(ws: Workspace, ids: list[str]):
    hits = search(ws, "expiration barcode", 20)
    assert [(h.project, h.session.id) for h in hits] == [("Acme", ids[1])]
    assert any("expiration" in s for s in hits[0].snippets), hits[0].snippets


def test_every_word_must_match_and_case_does_not_matter(ws: Workspace, ids: list[str]):
    assert len(search(ws, "QUOTATION", 20)) == 1
    assert search(ws, "quotation barcode", 20) == []


def test_sessions_named_after_the_search_come_first(ws: Workspace, ids: list[str]):
    assert len(search(ws, "date", 20)) == 2
    assert search(ws, "quotation", 20)[0].session.id == ids[0]


def test_an_empty_search_lists_recent_sessions(ws: Workspace, ids: list[str]):
    hits = search(ws, "  ", 2)
    assert len(hits) == 2
    assert all(h.snippets == [] for h in hits)


def test_a_long_passage_is_cut_around_the_match():
    text = f"{'a' * 200} needle {'b' * 200}"
    s = snippet(text, ["needle"])
    assert s is not None
    assert s.startswith("…") and s.endswith("…") and "needle" in s
    assert len(s) < 140
