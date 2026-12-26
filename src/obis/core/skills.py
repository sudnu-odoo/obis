"""Skills: instructions the AI follows for one kind of work. The app ships built-in
skills (the consultant guides, read-only); people add their own, shared by every
project. A skill is one Markdown file with a name and a description in its front
matter, the format Claude Code skills use, so a skill can be shared as a file.
`/skill-id` in a message makes the AI follow it."""

from __future__ import annotations

import builtins
import shutil
from itertools import count
from pathlib import Path

from obis.core import guides
from obis.core.fsutil import write_atomic
from obis.core.workspace import Workspace
from obis.runtime.models import CamelModel

STORE = ".skills"
"""Where people's own skills are kept, under the workspace root."""
SESSION_DIR = "skills"
"""The folder, inside a session, that receives people's own skills."""
INDEX = "INDEX.md"
"""The list of people's skills the AI reads, inside `SESSION_DIR`."""

LONGEST_IN_MESSAGE = 3_000
"""Characters of a skill that still go with the message itself."""

BUILT_IN: tuple[tuple[str, str, str], ...] = (
    ("odoo-howto", "Odoo how-to", "How to do or set up something in Odoo, step by step."),
    (
        "version-comparison",
        "Version comparison",
        "What differs between two Odoo versions, in general or for one app.",
    ),
    (
        "gap-analysis",
        "Score requirements",
        "Score a list of requirements in the chat: standard, configuration or development.",
    ),
    (
        "rfp-gap",
        "RFP & GAP sheet",
        "Fill in the team's RFP & GAP spreadsheet: requirements, estimates in days and the "
        "GAP analysis.",
    ),
    ("process-map", "Process map", "Draw a business process or a solution on the whiteboard."),
    ("dev-spec", "Development spec", "A visual spec the technical team can build from."),
    ("analysis", "Request analysis", "Analyse one request in depth, grounded in the Odoo source."),
    (
        "impact-check",
        "Impact check",
        "Before changing existing behaviour (stock, valuation, accounting, dates, flows): "
        "find what else it touches and design it safely.",
    ),
    ("upgrade-impact", "Upgrade impact", "What an upgrade means for existing customizations."),
    ("odoo-online", "Odoo Online", "What Odoo Online allows and what not."),
    ("odoo-sh", "Odoo.sh", "What Odoo.sh allows, and what is risky."),
    ("moving-to-sh", "Moving to Odoo.sh", "Moving from Odoo Online to Odoo.sh."),
    (
        "spec-patterns",
        "Map of customizations",
        "What each kind of change needs in a spec: what to show and which rules to tell.",
    ),
    ("lessons", "Spec lessons", "Lessons from earlier specs, read before designing one."),
)
"""The built-in skills: the guides shipped with the app, as (id, name, description)."""

NO_SKILL_WRITTEN = "The AI did not write a skill. Try again."


class SkillInfo(CamelModel):
    """A skill as listed: what it is for, without its instructions."""

    id: str
    """Its `/` token in a message, e.g. "impact-check"."""
    name: str
    description: str
    """When to use it; the AI decides from this."""
    built_in: bool
    """Shipped with the app: it can be read and duplicated, not changed."""
    updated_at: int
    """Unix time in milliseconds; 0 for built-in skills."""


class Skill(CamelModel):
    info: SkillInfo
    body: str
    """The instructions, in Markdown."""


class SkillDraft(CamelModel):
    """A skill as written in the form."""

    name: str
    description: str
    body: str


def slug(name: str) -> str:
    """'Stock valuation check' -> 'stock-valuation-check'."""
    out = ""
    for c in name.strip().lower():
        if c.isascii() and c.isalnum():
            out += c
        elif out and not out.endswith("-"):
            out += "-"
    return out.rstrip("-")


def list(ws: Workspace) -> builtins.list[SkillInfo]:
    """Every skill: the built-in ones first, then people's own by name."""
    mine = sorted((s.info for s in _own(ws)), key=lambda s: s.name.lower())
    return [_built_in_info(entry) for entry in BUILT_IN] + mine


def read(ws: Workspace, id: str) -> Skill:
    """One skill with its instructions."""
    built_in = _built_in(id)
    if built_in is not None:
        return Skill(info=_built_in_info(built_in), body=_built_in_text(id))
    path = _own_path(ws, id)
    if not path.is_file():
        raise ValueError("That skill is not there any more.")
    return _read_own(path)


def save(ws: Workspace, id: str | None, draft: SkillDraft) -> SkillInfo:
    """Save a skill: a new one when `id` is None, else that skill (renamed when its
    name changed)."""
    if not draft.name.strip():
        raise ValueError("Give the skill a name.")
    if not draft.description.strip():
        raise ValueError("Say when to use the skill: the AI chooses skills by their description.")
    wanted = slug(draft.name)
    if not wanted:
        raise ValueError("Give the skill a name with letters or digits.")
    if id is not None:
        if _built_in(id) is not None:
            raise ValueError("Built-in skills cannot be changed. Duplicate it to make your own.")
        if not _own_path(ws, id).is_file():
            raise ValueError("That skill is not there any more.")
    if id != wanted and _is_taken(ws, wanted):
        raise ValueError(f"A skill named {wanted} already exists. Choose another name.")
    path = _write_own(ws, wanted, draft)
    if id is not None and id != wanted:
        _own_path(ws, id).unlink()
    return _read_own(path).info


def delete(ws: Workspace, id: str) -> None:
    """Delete one of people's own skills."""
    if _built_in(id) is not None:
        raise ValueError("Built-in skills cannot be deleted.")
    try:
        _own_path(ws, id).unlink()
    except FileNotFoundError:
        raise ValueError("That skill is not there any more.") from None


def duplicate(ws: Workspace, id: str) -> SkillInfo:
    """Copy any skill into people's own, under a free name, to change it."""
    skill = read(ws, id)
    name = f"{skill.info.name} copy"
    draft = SkillDraft(name=name, description=skill.info.description, body=skill.body)
    return _read_own(_write_own(ws, _free_id(ws, name), draft)).info


def export(ws: Workspace, id: str, dest: Path) -> None:
    """Write a skill to `dest` as a file others can import."""
    skill = read(ws, id)
    text = _render(
        SkillDraft(name=skill.info.name, description=skill.info.description, body=skill.body)
    )
    try:
        Path(dest).write_text(text, encoding="utf-8")
    except OSError as error:
        raise ValueError(f"Could not write {dest}.") from error


def install(ws: Workspace, session_dir: Path) -> None:
    """Give a session people's own skills: each as `skills/<id>.md`, with an index
    the AI reads. Skills deleted since are removed."""
    folder = session_dir / SESSION_DIR
    skills = _own(ws)
    if not skills:
        if folder.is_dir():
            shutil.rmtree(folder)
        return
    folder.mkdir(parents=True, exist_ok=True)
    keep = {f"{s.info.id}.md" for s in skills}
    for entry in folder.iterdir():
        if entry.name != INDEX and entry.name not in keep:
            entry.unlink()
    index = (
        "# Your team's skills\n\nRead a skill with your Read tool when its description fits "
        "the request.\n\n"
    )
    for s in skills:
        path = folder / f"{s.info.id}.md"
        text = _render(SkillDraft(name=s.info.name, description=s.info.description, body=s.body))
        if _read_text(path) != text:
            write_atomic(path, text)
        index += f"- `{SESSION_DIR}/{s.info.id}.md`: {s.info.description}\n"
    write_atomic(folder / INDEX, index)


def writing_prompt(request: str) -> str:
    """What the AI is asked when someone describes a skill they want written."""
    return (
        "Write a skill for an AI assistant that helps Odoo business teams with anything about "
        "Odoo. A skill is instructions the assistant follows for one kind of work.\n\n"
        f"What the skill should do, as the consultant described it:\n{request}\n\n"
        "Answer with the skill file only, nothing before or after it, in this exact form:\n"
        "---\nname: <a short name in sentence case>\n"
        "description: <one sentence: when to use this skill>\n---\n\n"
        "<the instructions in Markdown: short steps and rules, concrete, about Odoo; no "
        "client names>"
    )


def parse_written(answer: str) -> SkillDraft:
    """The skill in the AI's answer to `writing_prompt`."""
    start = answer.find("---")
    if start < 0:
        raise ValueError(NO_SKILL_WRITTEN)
    # The answer may be wrapped in a code fence.
    text = answer[start:].rstrip()
    while text.endswith("```"):
        text = text.removesuffix("```")
    name, description, body = _parse(text.rstrip())
    if name is None or description is None or not body.strip():
        raise ValueError(NO_SKILL_WRITTEN)
    return SkillDraft(name=name, description=description, body=body.strip())


def requested(ws: Workspace, text: str) -> str | None:
    """What tells the AI to follow the skills a message names with `/id`, in order, once
    each; None when it names none. A short skill comes with the message: opening its file
    would cost the person a step of waiting."""
    paths: builtins.list[str] = []
    for word in text.split():
        if not word.startswith("/"):
            continue
        path = _session_path(ws, _trim_end_punctuation(word[1:]))
        if path is not None and path not in paths:
            paths.append(path)
    if not paths:
        return None
    texts = {path: _text_of(ws, Path(path)) for path in paths}
    long = [path for path, text in texts.items() if len(text) > LONGEST_IN_MESSAGE]
    parts = [
        f"[Skill asked for, follow it for this message:]\n{text}\n[End of skill]"
        for path, text in texts.items()
        if path not in long
    ]
    if long:
        listed = ", ".join(f"`{path}`" for path in long)
        parts.append(
            f"[Skills asked for: read {listed} with your Read tool first and follow them for "
            "this message.]"
        )
    return "\n".join(parts)


def _text_of(ws: Workspace, path: Path) -> str:
    if path.parent.name == guides.DIR:
        return dict(guides.GUIDES)[path.name].strip()
    return _own_path(ws, path.stem).read_text(encoding="utf-8").strip()


def _trim_end_punctuation(word: str) -> str:
    end = len(word)
    while end > 0 and not (word[end - 1].isascii() and word[end - 1].isalnum()):
        end -= 1
    return word[:end]


def _session_path(ws: Workspace, id: str) -> str | None:
    """Where a session finds a skill: `guides/<id>.md` or `skills/<id>.md`."""
    if _built_in(id) is not None:
        return f"{guides.DIR}/{id}.md"
    try:
        path = _own_path(ws, id)
    except ValueError:
        return None
    return f"{SESSION_DIR}/{id}.md" if path.is_file() else None


def _built_in(id: str) -> tuple[str, str, str] | None:
    return next((entry for entry in BUILT_IN if entry[0] == id), None)


def _built_in_info(entry: tuple[str, str, str]) -> SkillInfo:
    id, name, description = entry
    return SkillInfo(id=id, name=name, description=description, built_in=True, updated_at=0)


def _built_in_text(id: str) -> str:
    return next((text for file, text in guides.GUIDES if file == f"{id}.md"), "")


def _store(ws: Workspace) -> Path:
    return ws.root / STORE


def _own_path(ws: Workspace, id: str) -> Path:
    if not id or slug(id) != id:
        raise ValueError("Invalid skill name.")
    return _store(ws) / f"{id}.md"


def _is_taken(ws: Workspace, id: str) -> bool:
    if _built_in(id) is not None:
        return True
    try:
        return _own_path(ws, id).is_file()
    except ValueError:
        return False


def _free_id(ws: Workspace, name: str) -> str:
    """The first free id for `name`: "name", then "name-2", "name-3"..."""
    base = slug(name)
    if not base:
        raise ValueError("Give the skill a name with letters or digits.")
    for n in count(1):
        id = base if n == 1 else f"{base}-{n}"
        if not _is_taken(ws, id):
            return id
    raise AssertionError("unreachable")


def _write_own(ws: Workspace, id: str, draft: SkillDraft) -> Path:
    _store(ws).mkdir(parents=True, exist_ok=True)
    path = _own_path(ws, id)
    write_atomic(path, _render(draft))
    return path


def _own(ws: Workspace) -> builtins.list[Skill]:
    skills: builtins.list[Skill] = []
    for path in _own_paths(ws):
        try:
            skills.append(_read_own(path))
        except (OSError, ValueError):
            continue
    return skills


def _own_paths(ws: Workspace) -> builtins.list[Path]:
    try:
        entries = _store(ws).iterdir()
        return sorted(p for p in entries if p.suffix == ".md" and p.is_file())
    except FileNotFoundError:
        return []


def _read_own(path: Path) -> Skill:
    id = path.stem
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as error:
        raise ValueError(f"Could not read the skill {id}.") from error
    name, description, body = _parse(text)
    info = SkillInfo(
        id=id,
        name=name or id,
        description=description or "",
        built_in=False,
        updated_at=path.stat().st_mtime_ns // 1_000_000,
    )
    return Skill(info=info, body=body)


def _read_text(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def _parse(text: str) -> tuple[str | None, str | None, str]:
    """The front matter and body of a skill file. Files without front matter are
    all body."""
    text = text.lstrip("\ufeff")
    rest = _after_opening(text)
    if rest is None or "\n---" not in rest:
        return None, None, text
    head, _, body = rest.partition("\n---")
    return _field(head, "name"), _field(head, "description"), body.lstrip("\r\n")


def _after_opening(text: str) -> str | None:
    for opening in ("---\n", "---\r\n"):
        if text.startswith(opening):
            return text.removeprefix(opening)
    return None


def _field(head: str, key: str) -> str | None:
    for line in head.splitlines():
        if line.startswith(f"{key}:"):
            value = line.removeprefix(f"{key}:").strip().strip('"')
            if value:
                return value
    return None


def _render(draft: SkillDraft) -> str:
    def one_line(s: str) -> str:
        return " ".join(s.split())

    return (
        f"---\nname: {one_line(draft.name)}\ndescription: {one_line(draft.description)}\n"
        f"---\n\n{draft.body.strip()}\n"
    )
