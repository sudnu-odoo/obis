"""Skills written by the AI."""

from odoo_ai.app.context import AppContext
from odoo_ai.app.registry import CommandError, command
from odoo_ai.core import skills
from odoo_ai.core.claude import one_shot
from odoo_ai.core.providers import Provider
from odoo_ai.core.skills import SkillDraft


@command()
def write_skill_with_ai(ctx: AppContext, request: str) -> SkillDraft:
    """Claude Code writes a skill from the person's description; nothing is saved until
    they save the draft."""
    program = ctx.assistants.ready_program(Provider.CLAUDE)
    if program is None:
        raise CommandError("Writing a skill with AI needs Claude Code, installed and logged in.")
    return skills.parse_written(one_shot.ask(program, skills.writing_prompt(request)))
