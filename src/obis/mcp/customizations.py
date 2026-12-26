"""What a client added to the session's database: Studio fields, screens and automations,
and custom modules. Reads how the database is set up, never its records: of those, only how
many use a field."""

import json
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from .knowledge import Index, Search, in_memory

if TYPE_CHECKING:
    from obis.runtime.runtime import Runtime

LISTED = 40
"""Fields and automations named when nothing in them fits the question."""
_LONGEST_CODE = 900
_BUDGET = 9_000
"""Characters of what the client's setup adds to one look-up."""

# Odoo itself adds an `x_plan…` field for each analytic plan: not the client's doing.
_SETUP = """
select json_build_object(
  'fields', (select coalesce(json_agg(json_build_object(
      'model', f.model, 'name', f.name, 'type', f.ttype, 'relation', f.relation,
      'label', f.field_description, 'compute', f.compute, 'related', f.related,
      'table', c.table_name)), '[]')
    from ir_model_fields f left join information_schema.columns c
      on c.table_schema = 'public' and c.column_name = f.name
      and c.table_name = replace(f.model, '.', '_')
    where f.state = 'manual' and f.name !~ '^x_plan[0-9]+_id$'),
  'models', (select coalesce(json_agg(json_build_object('model', model, 'label', name)), '[]')
    from ir_model where state = 'manual'),
  'views', (select coalesce(json_agg(json_build_object(
      'name', v.name, 'model', v.model, 'arch', v.arch_db)), '[]')
    from ir_ui_view v where v.active and exists (select 1 from ir_model_data d
      where d.model = 'ir.ui.view' and d.res_id = v.id and d.module = 'studio_customization')),
  'actions', (select coalesce(json_agg(json_build_object(
      'name', s.name, 'model', m.model, 'code', s.code)), '[]')
    from ir_act_server s join ir_model m on m.id = s.model_id
    where s.state = 'code' and not exists (select 1 from ir_model_data d
      where d.model = 'ir.actions.server' and d.res_id = s.id
      and d.module <> 'studio_customization')),
  'modules', (select coalesce(json_agg(name), '[]')
    from ir_module_module where state = 'installed'))
"""


@dataclass(frozen=True, slots=True)
class _Field:
    model: str
    name: str
    type: str
    relation: str | None
    label: str
    compute: str | None
    related: str | None
    table: str | None
    """Where its values are stored; None for one that is only calculated."""

    def __str__(self) -> str:
        kind = f"{self.type} ({self.relation})" if self.relation else self.type
        source = f", from {self.related}" if self.related else ""
        source = source or (", calculated" if self.compute else "")
        return f'"{self.label}" ({self.model}.{self.name}, {kind}{source})'


@dataclass(frozen=True, slots=True)
class _Snippet:
    """A screen or an automation: what it is called and what it holds."""

    name: str
    model: str
    text: str


class Customizations:
    """One database's own fields, screens, automations and modules."""

    def __init__(self, runtime: "Runtime", database: str) -> None:
        self._runtime = runtime
        self._database = database
        info = runtime.database_info(database)
        self.label = info.label
        self.version = info.version
        setup = json.loads("".join(runtime.psql(database, " ".join(_SETUP.split()))))
        self._fields = [_field(row) for row in setup["fields"]]
        self._models = [f'"{_words(m["label"])}" ({m["model"]})' for m in setup["models"]]
        self._views = [
            _Snippet(_words(v["name"]), v["model"] or "", _words(v["arch"])) for v in setup["views"]
        ]
        self._actions = [
            _Snippet(_words(a["name"]), a["model"], a["code"] or "") for a in setup["actions"]
        ]
        installed = set(setup["modules"])
        folders = [Path(folder) for folder in info.extra_addons]
        self._modules = sorted(installed & _modules_in(folders))
        self._code: Index | None = in_memory(folders) if self._modules else None

    def text(self, searches: Sequence[Search]) -> str:
        """What the client already has on these subjects, then what else there is by name."""
        head = f"CLIENT'S OWN SETUP of the session's database ({self.label}, Odoo {self.version})\n"
        if not (self._fields or self._models or self._views or self._actions or self._modules):
            return f"{head}No custom modules, no Studio fields and no automations of its own.\n"
        parts = [head, self._field_lines(searches), self._action_lines(searches)]
        if self._models:
            parts.append(f"Own document types: {'; '.join(self._models[:LISTED])}\n")
        if self._modules:
            parts.append(f"Custom modules installed: {', '.join(self._modules)}\n")
        text = "".join(parts)
        return text + self._code_pieces(searches, _BUDGET - len(text))

    def _field_lines(self, searches: Sequence[Search]) -> str:
        fitting = [f for f in self._fields if _fits(f"{f.label} {f.name}", searches)]
        others = [f for f in self._fields if f not in fitting][: max(0, LISTED - len(fitting))]
        lines = [f"- {f}: {self._use_of(f)}\n" for f in fitting]
        lines += [f"- {f}\n" for f in others]
        rest = len(self._fields) - len(fitting) - len(others)
        if rest > 0:
            lines.append(f"- and {rest} more on other subjects\n")
        return "Studio fields:\n" + "".join(lines) if lines else ""

    def _use_of(self, field: _Field) -> str:
        """What stops being right when the field is removed or changed."""
        if field.table is None:
            filled = "not stored"
        else:
            empty = f" and \"{field.name}\"::text not in ('', 'false')"
            rows = self._runtime.psql(
                self._database,
                f'select count(*) from "{field.table}" where "{field.name}" is not null{empty}',
            )
            filled = f"filled in on {rows[0]} records"
        views = [v.name for v in self._views if field.name in v.text]
        actions = [a.name for a in self._actions if field.name in a.text]
        shown = f"on the screens: {', '.join(views)}" if views else "on no Studio screen"
        used = f"used by the automations: {', '.join(actions)}" if actions else "in no automation"
        return f"{filled}; {shown}; {used}"

    def _action_lines(self, searches: Sequence[Search]) -> str:
        if not self._actions:
            return ""
        lines = []
        for action in self._actions[:LISTED]:
            line = f'- "{action.name}" on {action.model}'
            if _fits(f"{action.name} {action.text}", searches):
                line += f":\n{action.text.strip()[:_LONGEST_CODE]}"
            lines.append(f"{line}\n")
        return "Own automations:\n" + "".join(lines)

    def _code_pieces(self, searches: Sequence[Search], budget: int) -> str:
        if self._code is None:
            return ""
        out: list[str] = []
        for search in searches:
            # The client's modules have names of their own: the ones asked for are Odoo's.
            for hit in self._code.code(Search(search.words))[:6]:
                piece = f"== {hit.name} ({hit.place})\n{hit.text}\n"
                if hit.module in self._modules and piece not in out:
                    out.append(piece)
        text = ""
        for piece in out:
            if len(text) + len(piece) > budget:
                break
            text += piece
        return f"Their code on these subjects:\n{text}" if text else ""


def _fits(text: str, searches: Sequence[Search]) -> bool:
    words = {w[:6] for w in _split(text)}
    return any(words & {w[:6] for w in _split(s.words) if len(w) > 3} for s in searches)


def _split(text: str) -> list[str]:
    return "".join(c.lower() if c.isalnum() else " " for c in text).split()


def _field(row: dict[str, Any]) -> _Field:
    return _Field(
        row["model"],
        row["name"],
        row["type"],
        row["relation"],
        _words(row["label"]),
        row["compute"],
        row["related"],
        row["table"],
    )


def _words(value: Any) -> str:
    """Odoo keeps a translated text by language, and a plain one as it is."""
    if isinstance(value, dict):
        value = value.get("en_US") or next(iter(value.values()), "")
    return value if isinstance(value, str) else ""


def _modules_in(folders: Sequence[Path]) -> set[str]:
    return {
        child.name
        for folder in folders
        if folder.is_dir()
        for child in folder.iterdir()
        if (child / "__manifest__.py").is_file()
    }
