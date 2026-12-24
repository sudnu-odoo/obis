"""The Odoo knowledge graph of one version: every model with the fields and methods
each module adds, the views showing them, and where each field or method name is
used. Built once from the local source (Python and XML, see `graph_build.py`), then
read in one step instead of many searches through the source."""

import json
import subprocess
import threading
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from .errors import ToolError

Graph = dict[str, Any]
"""One version's parsed graph; its shape is described in `graph_build.py`."""
BUILD = (Path(__file__).parent / "graph_build.py").read_text(encoding="utf-8")
FULL_MODULES = 6
"""Modules whose fields are listed by name in a model's summary."""
_GIT_TIMEOUT_SECONDS = 10


def path_for(source_dir: Path) -> Path:
    """Where the graph of the source in `source_dir` (e.g. `.../sources/19.0`) is kept."""
    return source_dir / "graph.json"


def ensure(source_dir: Path, roots: Sequence[Path]) -> Path:
    """The graph of these source folders, built first when missing and again when the
    folders or their git revisions changed (a source update, Enterprise arriving)."""
    out = path_for(source_dir)
    stamp = source_dir / "graph.fingerprint"
    if not roots:
        if not out.is_file():
            raise ToolError("The Odoo source of this version is not on this computer.")
        return out
    current = fingerprint(roots)
    if out.is_file() and _read_or_none(stamp) == current:
        return out
    _build(out, roots)
    stamp.write_text(current, encoding="utf-8")
    return out


def _read_or_none(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def _build(out: Path, roots: Sequence[Path]) -> None:
    # The script goes on stdin: a shared temp file would be deleted under a
    # concurrent build.
    try:
        done = subprocess.run(
            ["python3", "-I", "-", str(out), *map(str, roots)],
            input=BUILD.encode(),
            capture_output=True,
            check=False,
        )
    except OSError as error:
        raise ToolError("python3 is needed to read the Odoo source.") from error
    if done.returncode != 0:
        lines = done.stderr.decode(errors="replace").splitlines()
        raise ToolError(f"Could not read the Odoo source: {lines[-1] if lines else ''}")


def fingerprint(roots: Sequence[Path]) -> str:
    """The source folders and the git revision each is at."""
    return "".join(f"{root}\t{_revision(root)}\n" for root in roots)


def _revision(root: Path) -> str:
    try:
        done = subprocess.run(
            ["git", "-C", str(root), "rev-parse", "HEAD"],
            capture_output=True,
            timeout=_GIT_TIMEOUT_SECONDS,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return done.stdout.decode(errors="replace").strip() if done.returncode == 0 else ""


class Cache:
    """Parsed graphs by file, read again when the file changed (it was rebuilt)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._graphs: dict[Path, tuple[int, Any]] = {}

    def get(self, path: Path) -> Any:
        """The graph in `path`, parsed only when it changed since the last call."""
        try:
            modified = path.stat().st_mtime_ns
        except OSError as error:
            raise ToolError("reading the Odoo graph") from error
        with self._lock:
            cached = self._graphs.get(path)
        if cached is not None and cached[0] == modified:
            return cached[1]
        # Parsed outside the lock: it takes seconds, other versions need not wait.
        graph = load(path)
        with self._lock:
            self._graphs[path] = (modified, graph)
        return graph


def load(path: Path) -> Any:
    try:
        raw = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as error:
        raise ToolError("reading the Odoo graph") from error
    try:
        return json.loads(raw)
    except json.JSONDecodeError as error:
        raise ToolError("The Odoo graph is damaged: delete it to rebuild it.") from error


def _at(value: Any, *keys: str | int) -> Any:
    """`value[k1][k2]...` like serde_json's indexing: None when any step is missing."""
    for key in keys:
        if isinstance(key, int):
            if not isinstance(value, list) or key >= len(value):
                return None
            value = value[key]
        elif isinstance(value, dict):
            value = value.get(key)
        else:
            return None
    return value


def _list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _str(value: Any) -> str | None:
    return value if isinstance(value, str) else None


def _strings(values: Any) -> list[str]:
    return [v for v in _list(values) if isinstance(v, str)]


def _debug(text: str) -> str:
    return json.dumps(text, ensure_ascii=False)


def model_text(graph: Any, model: str, details: Sequence[str]) -> str:
    """A model in a few lines: what each module adds (fields), the buttons and
    statuses, and the methods several modules override. `details` lists fields to
    describe fully (type, relation, label, computed, choices, module)."""
    models = _dict(_at(graph, "models"))
    if model not in models:
        close = [k for k in sorted(models) if model in k or k in model][:8]
        listed = ", ".join(_debug(k) for k in close)
        raise ToolError(f"There is no model {model} in this Odoo version. Close: [{listed}]")
    m = models[model]
    out = [f"Model {model} — defined or extended by {len(_list(_at(m, 'modules')))} modules.\n"]
    out.append(_fields_by_module(m))
    out.append(_statuses(m))
    out.append(_buttons(m))
    out.append(_busy_methods(m))
    out.extend(_field_details(m, model, name) for name in details)
    return "".join(out)


def _fields_by_module(m: Any) -> str:
    """The modules adding the most fields in full; the others as a count (their names
    with `fields`), so a model extended by 60 modules stays a short answer."""
    by_module: dict[str, set[str]] = {}
    for name, defs in _dict(_at(m, "fields")).items():
        for d in _list(defs):
            module = _str(_at(d, "module")) or "?"
            by_module.setdefault(module, set()).add(name)
    groups = [(module, sorted(by_module[module])) for module in sorted(by_module)]
    groups.sort(key=lambda group: len(group[1]), reverse=True)
    out = "Fields by module:\n"
    for module, names in groups[:FULL_MODULES]:
        out += f"- {module}: {', '.join(names)}\n"
    if len(groups) > FULL_MODULES:
        rest = ", ".join(f"{module} ({len(names)})" for module, names in groups[FULL_MODULES:])
        out += f"- also: {rest}\n"
    return out


def _statuses(m: Any) -> str:
    state = _at(m, "fields", "state")
    if not isinstance(state, list):
        return ""
    choices = [c for d in state for c in _strings(_at(d, "choices"))]
    return f"Statuses (state): {', '.join(choices)}\n" if choices else ""


def _button(entry: Any) -> str | None:
    name = _str(_at(entry, 0)) or ""
    text = _str(_at(entry, 1)) or ""
    if not name:
        return None
    return f'{name} "{text}"' if text else name


def _buttons(m: Any) -> str:
    found = {
        b
        for view in _list(_at(m, "views"))
        for entry in _list(_at(view, "buttons"))
        if (b := _button(entry)) is not None
    }
    return f"Buttons: {', '.join(sorted(found))}\n" if found else ""


def _busy_methods(m: Any) -> str:
    """Methods several modules override, the most overridden first."""
    busy: list[tuple[int, str]] = []
    for name, mods in sorted(_dict(_at(m, "methods")).items()):
        n = len(_list(mods))
        if n > 1 and not name.startswith("_compute") and not name.startswith("_onchange"):
            busy.append((n, f"{name} ({n})"))
    busy.sort(key=lambda b: b[0], reverse=True)
    if not busy:
        return ""
    return f"Methods overridden by several modules: {', '.join(s for _, s in busy[:15])}\n"


def _field_details(m: Any, model: str, name: str) -> str:
    defs = _at(m, "fields", name)
    if not isinstance(defs, list):
        return f"{name}: not a field of {model}\n"
    return "".join(f"{_field_line(name, d)}\n" for d in defs)


def _field_line(name: str, d: Any) -> str:
    line = f"{name}: {_str(_at(d, 'type')) or '?'}"
    if (relation := _str(_at(d, "relation"))) is not None:
        line += f" ({relation})"
    if (string := _str(_at(d, "string"))) is not None:
        line += f' "{string}"'
    if _at(d, "compute") is True:
        line += " computed"
    if (related := _str(_at(d, "related"))) is not None:
        line += f" related to {related}"
    if choices := _strings(_at(d, "choices")):
        line += f" [{', '.join(choices)}]"
    return f"{line} — added by {_str(_at(d, 'module')) or '?'}"


def uses_text(graph: Any, name: str, model: str | None) -> str:
    """Where a field or method name is used: the modules that define or override it as
    a method of `model` (when given), then the code and views using the name."""
    out = "" if model is None else _defined_in(graph, name, model)
    uses = _strings(_at(graph, "uses", name))
    if not uses and not out:
        raise ToolError(f'"{name}" is not used anywhere in this Odoo version\'s code or views.')
    if uses:
        out += (
            f'Used in {len(uses)} places (code "module: model.method", views "module: view id"):\n'
        )
        out += "".join(f"- {u}\n" for u in uses)
    return out


def _defined_in(graph: Any, name: str, model: str) -> str:
    out = ""
    mods = _at(graph, "models", model, "methods", name)
    if isinstance(mods, list):
        out += f"{model}.{name} is defined or overridden in: {', '.join(_strings(mods))}\n"
    defs = _at(graph, "models", model, "fields", name)
    if isinstance(defs, list):
        modules = [s for d in defs if (s := _str(_at(d, "module"))) is not None]
        out += f"{model}.{name} is a field added by: {', '.join(modules)}\n"
    return out
