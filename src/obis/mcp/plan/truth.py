"""Whether a picture shows what its words say, read from the map of the picture."""

import re
from collections.abc import Iterator, Mapping, Sequence

from obis.mcp.shots import Element, Kind

from .prepare import proto_name
from .schema import Screen, ShotData, SpecPlan

_ABSENT = re.compile(r"^(is |now )?(hidden|removed|gone|no longer (shown|seen|there))\.?$", re.I)


def contradictions(plan: SpecPlan, shots: Mapping[str, ShotData]) -> list[str]:
    """What a reader would see and not believe, for the assistant to correct."""
    found: list[str] = []
    pictures: dict[bytes, Screen] = {}
    for screen in (sc for s in plan.sections for sc in s.screens):
        shot = shots.get(screen.name)
        if shot is None:
            continue
        found.extend(f"{screen.name}: {told}" for told in _on_picture(screen, shot.map))
        twin = pictures.setdefault(shot.png, screen)
        if twin is not screen and _told(twin) != _told(screen):
            found.append(
                f"{screen.name} is the same picture as {twin.name}, though it tells another "
                "moment: show what differs, or put the notes on one of them."
            )
    return found


def _on_picture(screen: Screen, shot_map: Sequence[Element]) -> Iterator[str]:
    yield from _other_status(screen, shot_map)
    for f in screen.new_fields:
        names = (f.technical, proto_name(f.technical))
        mine = [e for e in shot_map if e.name in names]
        if any(e.kind is Kind.CELL for e in mine):
            cells = [e for e in mine if e.kind is Kind.CELL]
            if not any(e.text for e in cells):
                yield f'the column "{f.label}" is empty: give example values.'
    for note in screen.notes:
        if note.anchor and note.lines and _ABSENT.match(note.lines[0].strip()):
            yield (
                f'the note on "{note.anchor}" says "{note.lines[0]}" while it is seen: cross it '
                "out (`crossed`) or say it on what stays."
            )


def _other_status(screen: Screen, shot_map: Sequence[Element]) -> Iterator[str]:
    """The case above the picture names a status, and the record is in another one."""
    current = next((e.text for e in shot_map if e.kind is Kind.STATUSBAR), "")
    steps = {e.text for e in shot_map if e.kind is Kind.STATUS and e.text}
    if current not in steps:
        return
    title = " ".join(t for t in (screen.condition, screen.caption) if t)
    named = [s for s in steps if re.search(rf"\b(is|in|status|once) {re.escape(s)}\b", title, re.I)]
    if named and current not in named:
        yield f"its title says {named[0]}, the record is in {current}."


def _told(screen: Screen) -> tuple[str | None, str | None]:
    return screen.condition, screen.caption
