"""The answer to one look-up: what the screens call it, the code behind it, and what the
client's own database already has, in one step."""

import re
from collections.abc import Sequence
from dataclasses import dataclass

from .customizations import Customizations
from .knowledge import Hit, Index, Label, Search

LONGEST_ANSWER = 43_000
"""An AI gets a longer answer as a file, which costs it another step to open."""
BUDGET = {"balanced": 30_000, "deeper": LONGEST_ANSWER}
"""Characters of one answer, by how far the message is checked."""
_LOOK_UPS = {"balanced": 2, "deeper": 3}
_LEAST_CODE = 8_000
_ASKED_MORE = 2_500
_LABELS = (
    ("setting", 10),
    ("menu", 10),
    ("field", 14),
    ("button", 8),
    ("tab", 4),
    ("action", 4),
    ("filter", 3),
)
_CUSTOM_BUDGET = 9_000
_USES_BUDGET = 9_000
_REFUSALS_BUDGET = 5_000
_PIECES = 12
_FIELD = re.compile(r"(?<![\w.])([a-z]+(?:_[a-z]+)*_(?:id|ids|date|qty|price|method))\b")
_FIELDS_CHECKED = 3
_CALL = re.compile(r"\.(_[a-z]\w+)\(")
_CALLED_PART = 5
"""One part in five of the room for code goes to what the found code calls."""
_COMMON_METHOD = 6
"""A method with more versions than this is plumbing: showing one of them says little."""
_NOT_SHOWN = 30


@dataclass(frozen=True, slots=True)
class Wanted:
    """What one look-up asks for."""

    screen_words: str = ""
    searches: Sequence[Search] = ()
    uses: Sequence[str] = ()
    """Fields or methods of which every use is listed."""


def version_text(version: str, index: Index, wanted: Wanted, budget: int) -> str:
    """One version's labels, its uses of a name and its code, in `budget` characters."""
    parts = [f"ODOO {version}\n"]
    if wanted.screen_words.strip():
        parts.append(_labels(index, Search(wanted.screen_words)))
    used = [name.rpartition(".")[2] for name in wanted.uses]
    parts += [_uses(index, name) for name in used]
    parts += [_refusals(index, name) for name in _fields_in(wanted.searches) if name not in used]
    if wanted.searches:
        left = budget - sum(map(len, parts))
        parts.append(_code(index, wanted.searches, max(left, _LEAST_CODE)))
    return "\n".join(parts)


def answer_budget(depth: str, versions: int) -> int:
    """For each version; a comparison is given all the room there is."""
    return (LONGEST_ANSWER if versions > 1 else BUDGET[depth]) // versions


def cut(text: str) -> str:
    if len(text) <= LONGEST_ANSWER:
        return text
    return f"{text[:LONGEST_ANSWER]}\n(cut here: ask for less at once)"


def next_step(depth: str, done: int) -> str:
    """What to do with the answer to the look-up that was the `done`th for a message. Said
    here, beside the facts, it is followed; far away in the instructions it is not."""
    if done >= _LOOK_UPS[depth]:
        return (
            "[This was the last look-up for this message. Answer now with what you saw; leave out "
            "what is still open, or say it is to test. Do not open files.]"
        )
    return (
        "[If this is enough for a correct answer, answer now. If a point you want to state is "
        "still open, or goes through something listed as not shown, make one more look-up with "
        "all of them together: exact names in `code` (a method, a field, a view's id), names in "
        "`uses` for who calls or reads it. Do not open files.]"
    )


def custom_text(customizations: Customizations, wanted: Wanted) -> str:
    return customizations.text([Search(wanted.screen_words), *wanted.searches], _CUSTOM_BUDGET)


def _labels(index: Index, words: Search) -> str:
    lines = [_line(label) for kind, limit in _LABELS for label in index.labels(words, kind, limit)]
    return "On the screens (kind | module | technical name | label | where | more):\n" + (
        "\n".join(lines) if lines else "nothing with these words"
    )


def _line(label: Label) -> str:
    parts = (label.kind, label.module, label.name, f'"{label.label}"', label.path, label.info)
    return " | ".join(part for part in parts if part)


def _uses(index: Index, name: str) -> str:
    """Each line with the name; past the budget, only where the others are."""
    hits = index.uses(name)
    if not hits:
        return f"{name} is used nowhere.\n"
    lines: list[str] = []
    more: list[str] = []
    left = _USES_BUDGET
    for hit in hits:
        line = f"- {hit.module}: {hit.name}: {' // '.join(hit.text.splitlines()[:4])}"[:400]
        left -= len(line)
        lines.append(line) if left > 0 else more.append(f"{hit.module}: {hit.name}")
    others = f"(also: {'; '.join(more[:60])})\n" if more else ""
    every = f"Every use of {name} ({len(hits)} places):\n{'\n'.join(lines)}\n{others}"
    return f"{_refusals(index, name)}{every}"


def _fields_in(searches: Sequence[Search]) -> list[str]:
    """Field names written in the searches: what refuses a change to them matters even when
    nobody asked who uses them."""
    names = (name for search in searches for name in _FIELD.findall(search.words))
    return list(dict.fromkeys(names))[:_FIELDS_CHECKED]


def _refusals(index: Index, name: str) -> str:
    """What stops the person is worth more than any other use, so it is shown whole."""
    left = _REFUSALS_BUDGET
    shown: list[str] = []
    more: list[str] = []
    for hit in index.refusals(name):
        left -= len(hit.text)
        shown.append(_piece(hit)) if left > 0 else more.append(hit.name)
    if not shown and not more:
        return ""
    others = f"(also: {'; '.join(more[:20])})\n" if more else ""
    return f"Where Odoo can refuse because of {name}:\n{'\n'.join(shown)}\n{others}"


def _code(index: Index, searches: Sequence[Search], budget: int) -> str:
    """Each search gets an equal part of what is left, so a wide one does not push out the
    others and what a narrow one leaves is used."""
    seen: dict[Hit, None] = {}
    parts: list[str] = []
    called = budget // _CALLED_PART
    budget -= called
    for at, search in enumerate(searches):
        parts.append(_pieces(index, search, budget // (len(searches) - at), seen))
        budget -= len(parts[-1])
    parts.append(_called(index, searches, list(seen), max(budget + called, 0)))
    return "In the code:\n" + "\n".join(parts)


def _called(index: Index, searches: Sequence[Search], shown: Sequence[Hit], budget: int) -> str:
    """What the shown code hands its work to: often the part that decides. What does not fit
    is named, so that nobody takes a guess about it for a fact."""
    parts: list[str] = []
    missing: list[str] = []
    asked = {word for search in searches for word in search.tokens()}
    for name in sorted(_calls(shown), key=lambda name: -len(asked & set(name.split("_")))):
        found = "\n".join(map(_piece, index.methods(name)[: _COMMON_METHOD + 1]))
        if not found or found.count("\n== ") >= _COMMON_METHOD:
            continue
        if len(found) > budget:
            missing.append(name)
            continue
        budget -= len(found)
        parts.append(found)
    not_shown = ", ".join(missing[:_NOT_SHOWN])
    text = f"Called by the code above but NOT SHOWN, so not seen: {not_shown}\n" if missing else ""
    return f"{text}Called by the code above:\n{'\n'.join(parts)}" if parts else text


def _calls(shown: Sequence[Hit]) -> list[str]:
    """The methods called in the shown code and not shown themselves, in order."""
    known = {hit.name.rpartition(".")[2] for hit in shown}
    called = dict.fromkeys(name for hit in shown for name in _CALL.findall(hit.text))
    return [name for name in called if name not in known]


def _piece(hit: Hit) -> str:
    return f"== {hit.module}: {hit.name} ({hit.place})\n{hit.text}"


def _pieces(index: Index, search: Search, budget: int, seen: dict[Hit, None]) -> str:
    shown: list[str] = []
    more: list[str] = []
    for hit in index.code(search)[:_PIECES]:
        if hit in seen:
            continue
        # What was asked for by name may take some of the others' part.
        if len(hit.text) > (budget + _ASKED_MORE if hit.name in search.words else budget):
            more.append(f"{hit.name} ({hit.place})")
            continue
        seen[hit] = None
        budget -= len(_piece(hit))
        shown.append(_piece(hit))
    if not shown and not more:
        return f'(nothing for "{search.words}"{_in(search)})'
    if more:
        shown.append(f"(also: {'; '.join(more)})")
    return "\n".join(shown)


def _in(search: Search) -> str:
    return f" in {', '.join(search.modules)}" if search.modules else ""


def screen_changes(old: Index, new: Index, modules: Sequence[str]) -> str:
    """What these modules show in one version only. A menu, setting, button or tab that has
    another label or place in the other version, or sits in another module, is said to have
    changed: never gone, nor new."""
    before, after = (_by_name(index.screen(modules)) for index in (old, new))
    old_labels, new_labels = ({_words(one) for one in shown.values()} for shown in (before, after))
    changed, gone, added = [], [], []
    for key, one in before.items():
        now = after.get(key) or new.with_name(*key)
        if now is None:
            if _words(one) not in new_labels:
                gone.append(_short(one))
        elif _place(one) != _place(now):
            changed.append(f"{_short(one)} -> {_place(now)}")
    for key, one in after.items():
        known = key in before or _words(one) in old_labels or old.with_name(*key) is not None
        if not known:
            added.append(_short(one))
    return "".join(
        f"{title}:\n{''.join(f'- {line}\n' for line in lines)}"
        for title, lines in (
            ("Not in the new version under this name (look for what replaced it)", gone),
            ("Other label or place", changed),
            ("New", added),
        )
        if lines
    )


def _by_name(labels: Sequence[Label]) -> dict[tuple[str, str], Label]:
    order = ["setting", "menu", "button", "tab"]
    shown = [one for one in labels if one.kind in order and one.label.strip("? ")]
    shown.sort(key=lambda one: (order.index(one.kind), one.path, one.label))
    return {(one.kind, one.name): one for one in shown}


def _words(label: Label) -> tuple[str, str]:
    return label.kind, label.label.strip().lower()


def _place(label: Label) -> str:
    where = f" ({label.path})" if label.path else ""
    return f'"{label.label.strip()}"{where}'


def _short(label: Label) -> str:
    info = f": {label.info[:140]}" if label.kind == "setting" and label.info else ""
    return f"{label.kind} {_place(label)}{info}"
