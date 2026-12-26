"""People's own skills next to the built-in ones: written, shared, given to sessions
and asked for with `/id`."""

from pathlib import Path

import pytest

from obis.core import guides, skills
from obis.core.skills import BUILT_IN, SkillDraft
from obis.core.workspace import Workspace


@pytest.fixture
def ws(tmp_path: Path) -> Workspace:
    return Workspace(tmp_path)


def draft(name: str, **changes: str) -> SkillDraft:
    fields = {
        "name": name,
        "description": "Check stock valuation before a change.",
        "body": "1. Read the valuation layers.\n2. Compare totals.",
    }
    return SkillDraft(**{**fields, **changes})


def test_every_built_in_skill_has_its_guide():
    assert {f"{id}.md" for id, _, _ in BUILT_IN} == {name for name, _ in guides.GUIDES}


def test_a_written_skill_is_read_from_the_ai_s_answer():
    answer = (
        "```markdown\n---\nname: Returns\ndescription: Customer returns to the right "
        "warehouse.\n---\n\n1. Check the route.\n```\n"
    )
    d = skills.parse_written(answer)
    assert (d.name, d.description, d.body) == (
        "Returns",
        "Customer returns to the right warehouse.",
        "1. Check the route.",
    )
    with pytest.raises(ValueError):
        skills.parse_written("Sorry, I cannot.")
    assert "returns" in skills.writing_prompt("returns")


def test_names_become_tokens():
    assert skills.slug("Stock valuation check") == "stock-valuation-check"
    assert skills.slug("  Odoo.sh / risks!  ") == "odoo-sh-risks"
    assert skills.slug("!!") == ""


def test_front_matter_is_read_and_files_without_it_are_all_body(ws: Workspace):
    store = ws.root / ".skills"
    store.mkdir()
    (store / "pricing.md").write_text(
        '---\nname: Pricing\ndescription: "Price lists"\n---\n\nUse lists.\n'
    )
    (store / "plain.md").write_text("# Just text")
    pricing = skills.read(ws, "pricing")
    assert (pricing.info.name, pricing.info.description, pricing.body) == (
        "Pricing",
        "Price lists",
        "Use lists.\n",
    )
    plain = skills.read(ws, "plain")
    assert (plain.info.name, plain.body) == ("plain", "# Just text")


def test_built_in_skills_are_listed_readable_and_cannot_be_changed(ws: Workspace):
    assert any(s.id == "impact-check" and s.built_in for s in skills.list(ws))
    assert skills.read(ws, "impact-check").body.startswith("# Impact check")
    with pytest.raises(ValueError):
        skills.save(ws, "impact-check", draft("Impact check"))
    with pytest.raises(ValueError):
        skills.delete(ws, "impact-check")
    with pytest.raises(ValueError):
        skills.save(ws, None, draft("Impact check"))


def test_own_skills_are_written_renamed_and_deleted(ws: Workspace):
    made = skills.save(ws, None, draft("Valuation check"))
    assert (made.id, made.built_in) == ("valuation-check", False)
    assert skills.read(ws, "valuation-check").body == (
        "1. Read the valuation layers.\n2. Compare totals.\n"
    )
    with pytest.raises(ValueError):
        skills.save(ws, None, draft("Valuation check"))
    with pytest.raises(ValueError):
        skills.save(ws, None, draft("X", description=" "))

    renamed = skills.save(ws, "valuation-check", draft("Stock valuation"))
    assert renamed.id == "stock-valuation"
    with pytest.raises(ValueError):
        skills.read(ws, "valuation-check")
    skills.delete(ws, "stock-valuation")
    assert all(s.built_in for s in skills.list(ws))
    with pytest.raises(ValueError):
        skills.read(ws, "../../etc/passwd")


def test_a_built_in_skill_is_duplicated_into_an_editable_one(ws: Workspace):
    copy = skills.duplicate(ws, "impact-check")
    assert (copy.id, copy.built_in) == ("impact-check-copy", False)
    assert skills.duplicate(ws, "impact-check").id == "impact-check-copy-2"
    skills.save(ws, "impact-check-copy", draft("Impact check copy", body="Mine"))
    assert skills.read(ws, "impact-check-copy").body == "Mine\n"


def test_a_skill_is_exported_as_a_file_with_its_front_matter(ws: Workspace, tmp_path: Path):
    skills.save(ws, None, draft("Pricing rules"))
    out = tmp_path / "out.md"
    skills.export(ws, "pricing-rules", out)
    assert out.read_text().startswith("---\nname: Pricing rules\n")
    skills.export(ws, "impact-check", out)
    assert "name: Impact check" in out.read_text()


def test_sessions_get_people_s_skills_and_messages_ask_for_skills_by_token(
    ws: Workspace, tmp_path: Path
):
    session = tmp_path / "session"
    session.mkdir()
    skills.save(ws, None, draft("Valuation check"))
    skills.install(ws, session)
    index = (session / "skills/INDEX.md").read_text()
    assert "`skills/valuation-check.md`: Check stock valuation" in index
    assert (session / "skills/valuation-check.md").is_file()

    asked = skills.requested(ws, "Please /impact-check and /valuation-check, then /impact-check.")
    assert asked is not None
    assert "read `guides/impact-check.md` with your Read tool first" in asked
    assert "Skill asked for, follow it for this message:]" in asked, "a short one comes along"
    assert "skills/valuation-check.md" not in asked
    assert skills.requested(ws, "Compare /version-sh-19.0 and a/b") is None

    skills.delete(ws, "valuation-check")
    skills.install(ws, session)
    assert not (session / "skills").exists()
