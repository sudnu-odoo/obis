"""Whether everything the person asked for has a place on the drawing."""

import re
from collections.abc import Iterable, Mapping

from .schema import ShotData, SpecPlan

LONG_REQUEST = 300
"""A request this long has several points: they are worth a list."""

_PLACES = ("chat", "context", "tests", "access", "flow")
_QUOTED = re.compile(r'(?<![=\w])["“]([^"“”<>\n]{3,120})["”]')
_MAP_TEXT = 60
"""The map of a picture keeps this much of a text."""


def forgotten(
    plan: SpecPlan, shots: Mapping[str, ShotData], drawn: Iterable[str], request: str
) -> list[str]:
    """What the assistant should add, or place better, before the drawing is done."""
    if not plan.asked and len(request) > LONG_REQUEST:
        return ["`asked` is missing: list each point of the request with the place that shows it."]
    return [*_without_place(plan), *_unseen_words(shots, drawn, request)]


def _without_place(plan: SpecPlan) -> list[str]:
    screens = {sc.name for s in plan.sections for sc in s.screens}
    sections = {s.title.casefold() for s in plan.sections}
    empty = {name for name in ("context", "tests", "access", "flow") if not getattr(plan, name)}
    found = []
    for point in plan.asked:
        for place in (p.strip() for p in point.where.split(",")):
            known = place in screens or place.casefold() in sections or place in _PLACES
            if not known or place in empty:
                found.append(f'"{point.point}" has no place: there is no "{place}" on the drawing.')
    return found


def _unseen_words(shots: Mapping[str, ShotData], drawn: Iterable[str], request: str) -> list[str]:
    """Labels and messages the request gives word for word, which nothing shows."""
    seen = [_plain(text) for text in drawn]
    seen += [_plain(e.text) for shot in shots.values() for e in shot.map]
    whole = "\n".join(seen)
    asked = dict.fromkeys(m.group(1).strip() for m in _QUOTED.finditer(request))
    unseen = [text for text in asked if (w := _plain(text)[: _MAP_TEXT - 2]) and w not in whole]
    if not unseen:
        return []
    words = ", ".join(f'"{text}"' for text in unseen)
    return [
        f"The request gives these words and nothing on the drawing shows them: {words}. Add the "
        "ones the user will read on the new screens; leave out the others."
    ]


def _plain(text: str) -> str:
    return re.sub(r"\W+", " ", text).strip().casefold()
