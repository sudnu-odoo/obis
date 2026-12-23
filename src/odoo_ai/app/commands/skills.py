"""The skills page: built-in skills and people's own."""

from pathlib import Path

from odoo_ai.app.context import AppContext
from odoo_ai.app.registry import command
from odoo_ai.core import skills
from odoo_ai.core.skills import Skill, SkillDraft, SkillInfo


@command()
def list_skills(ctx: AppContext) -> list[SkillInfo]:
    return skills.list(ctx.workspace)


@command()
def read_skill(ctx: AppContext, id: str) -> Skill:
    return skills.read(ctx.workspace, id)


@command()
def save_skill(ctx: AppContext, draft: SkillDraft, id: str | None = None) -> SkillInfo:
    """Save a new skill (`id` None) or change one of the person's own."""
    return skills.save(ctx.workspace, id, draft)


@command()
def delete_skill(ctx: AppContext, id: str) -> None:
    skills.delete(ctx.workspace, id)


@command()
def duplicate_skill(ctx: AppContext, id: str) -> SkillInfo:
    return skills.duplicate(ctx.workspace, id)


@command()
def export_skill(ctx: AppContext, id: str, dest: Path) -> None:
    skills.export(ctx.workspace, id, dest)
