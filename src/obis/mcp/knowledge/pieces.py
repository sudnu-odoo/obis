"""Cuts the source into pieces that answer a question on their own: a method, a field, a
view, a menu, a scanner screen."""

import ast
import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from itertools import pairwise

from .files import SourceFile

LINES = 80
"""The longest piece; a longer method or view is several, so none of it is lost."""

_XML_START = re.compile(r"^\s{0,8}<(?:record|template|menuitem|t\s+t-name=)")
_XML_NAME = re.compile(r"(?:\bid|t-name)=[\"']([^\"']+)")
_JS_METHOD = re.compile(r"^    (?:async |get |set |static )*([A-Za-z_]\w+)\(.*\) \{$")
_CAMEL = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")


@dataclass(frozen=True, slots=True)
class Piece:
    module: str
    name: str
    """`sale.order.action_confirm`, a view's id, or `line.validate` for a screen's script."""
    place: str
    """The file and the first line."""
    text: str

    def words(self) -> str:
        """The words inside joined names, which the search would else take as one."""
        joined = {w for w in re.findall(r"\w+", f"{self.name} {self.text}") if _CAMEL.search(w)}
        return " ".join(sorted(_CAMEL.sub(" ", w) for w in joined))


def pieces(file: SourceFile) -> Iterator[Piece]:
    text = file.text()
    cut = {".py": _python, ".xml": _xml, ".js": _javascript}[file.path.suffix]
    lines = text.splitlines()
    for name, start, end in cut(text, lines, file.path.stem):
        for first in range(start, end, LINES):
            body = "\n".join(lines[first : min(first + LINES, end)])
            if body.strip():
                yield Piece(file.module, name, f"{file.shown}:{first + 1}", body)


type _Spans = Iterator[tuple[str, int, int]]
"""A piece's name, its first line and the line after its last, from 0."""


def _python(text: str, _: Sequence[str], stem: str) -> _Spans:
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError):
        return
    for node in tree.body:
        if isinstance(node, ast.ClassDef):
            model = model_name(node) or node.name
            for part in node.body:
                name = _member(part)
                if name:
                    yield f"{model}.{name}", *_span(part)
        elif isinstance(node, ast.FunctionDef):
            yield f"{stem}.{node.name}", *_span(node)


def model_name(node: ast.ClassDef) -> str | None:
    """The model a class defines, else the one it extends."""
    found: dict[str, str] = {}
    for part in node.body:
        if not (isinstance(part, ast.Assign) and isinstance(part.targets[0], ast.Name)):
            continue
        value: ast.expr | None = part.value
        if isinstance(value, ast.List | ast.Tuple):
            value = value.elts[0] if value.elts else None
        if isinstance(value, ast.Constant) and isinstance(value.value, str):
            found[part.targets[0].id] = value.value
    return found.get("_name") or found.get("_inherit")


def _member(node: ast.stmt) -> str | None:
    if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
        return node.name
    # A field, or a rule of the table: anything else is Odoo's own plumbing.
    if (
        isinstance(node, ast.Assign)
        and isinstance(node.targets[0], ast.Name)
        and isinstance(node.value, ast.Call | ast.List)
    ):
        return node.targets[0].id
    return None


def _span(node: ast.stmt) -> tuple[int, int]:
    first = node.lineno
    if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef) and node.decorator_list:
        first = node.decorator_list[0].lineno
    return first - 1, node.end_lineno or node.lineno


def _xml(_: str, lines: Sequence[str], stem: str) -> _Spans:
    starts = [i for i, line in enumerate(lines) if _XML_START.match(line)]
    for start, end in pairwise([*starts, len(lines)]):
        name = _XML_NAME.search("\n".join(lines[start : start + 4]))
        yield (name[1] if name else stem), start, end


def _javascript(_: str, lines: Sequence[str], stem: str) -> _Spans:
    for start, line in enumerate(lines):
        found = _JS_METHOD.match(line)
        if found is None:
            continue
        end = start + 1
        while end < len(lines) and lines[end].rstrip(",") != "    }":
            end += 1
        yield f"{stem}.{found[1]}", start, end + 1
