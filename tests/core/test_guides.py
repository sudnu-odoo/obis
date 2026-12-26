import pytest

from obis.core.assistant import SYSTEM_PROMPT
from obis.core.guides import DIR, GUIDES, install


def test_writes_every_guide_and_repairs_an_edited_one(tmp_path):
    install(tmp_path)
    for name, text in GUIDES:
        assert (tmp_path / DIR / name).read_text() == text
    edited = tmp_path / DIR / "impact-check.md"
    edited.write_text("changed")
    install(tmp_path)
    assert edited.read_text() == GUIDES[1][1]


@pytest.mark.parametrize(("name", "text"), GUIDES)
def test_guides_hold_no_client_names(name, text):
    for word in ["VUK", "DSP", "ELSW", "BNI", "AR-FIN", "AR-G02"]:
        assert word not in text, f"{name} names a client: {word}"


@pytest.mark.parametrize(("name", "text"), GUIDES)
def test_the_prompt_lists_every_guide_but_those_for_questions(name, text):
    """Those two only come along when a message names their skill: opening a guide before
    each question would cost the person a step of waiting."""
    assert (name in SYSTEM_PROMPT) == (name not in {"odoo-howto.md", "version-comparison.md"})


@pytest.mark.parametrize(("name", "text"), GUIDES)
def test_guides_never_give_estimates_or_name_internal_tools(name, text):
    for word in ["odev", "ps-tools", "ps_tools", "presales", "worktree"]:
        assert word not in text.lower(), f"{name} mentions {word}"
