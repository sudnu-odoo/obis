"""Skills written by the AI."""

from obis.app.context import AppContext
from obis.app.registry import CommandError, command
from obis.core import skills
from obis.core.claude import one_shot
from obis.core.providers import Provider
from obis.core.skills import SkillDraft


@command()
def write_skill_with_ai(ctx: AppContext, request: str) -> SkillDraft:
    """Claude Code writes a skill from the person's description; nothing is saved until
    they save the draft."""
    program = ctx.assistants.ready_program(Provider.CLAUDE)
    if program is None:
        raise CommandError("Writing a skill with AI needs Claude Code, installed and logged in.")
    return skills.parse_written(one_shot.ask(program, skills.writing_prompt(request)))
