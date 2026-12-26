"""Searching an index: the labels on Odoo's screens and the pieces of its code."""

import re
import sqlite3
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path

from .files import SourceFile
from .labels import Label, LabelReader
from .pieces import Piece, pieces

_TABLES = """
create virtual table labels using fts5(
    kind unindexed, module, name, label, path, info, tokenize='porter unicode61');
create virtual table code using fts5(
    module, name, words, place unindexed, text, tokenize='porter unicode61');
"""
_CAMEL = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")
_COMMON = frozenset(
    re.findall(
        r"\w+",
        "a an and are at be by can do does for from has how i if in is it its my not odoo of on "
        "or our set that the their then this to use was we what when where which who will with you",
    )
)
_CANDIDATES = 40
_REFUSES = re.compile(r"raise \w*(?:Error|Warning)\b")


@dataclass(frozen=True, slots=True)
class Search:
    """Words as the code or the screen has them, in some modules or in all of them."""

    words: str
    modules: tuple[str, ...] = ()

    def query(self) -> str | None:
        """Any of the words; the best matches hold the most and the rarest."""
        return " OR ".join(f'"{word}"' for word in self.tokens()) or None

    def tokens(self) -> list[str]:
        found = re.findall(r"\w+", _CAMEL.sub(" ", self.words).replace("_", " "))
        words = dict.fromkeys(w.lower() for w in found)
        return [w for w in words if len(w) > 1 and w not in _COMMON]


@dataclass(frozen=True, slots=True)
class Hit:
    module: str
    name: str
    place: str
    text: str


class Index:
    def __init__(self, database: sqlite3.Connection) -> None:
        self._database = database

    @classmethod
    def open(cls, path: Path) -> "Index":
        return cls(sqlite3.connect(f"file:{path}?mode=ro", uri=True, check_same_thread=False))

    @classmethod
    def build(cls, files: Iterable[SourceFile], path: Path | None = None) -> "Index":
        """An index of `files`, in memory when no `path` is given."""
        database = sqlite3.connect(path or ":memory:", check_same_thread=False)
        database.executescript(_TABLES)
        reader = LabelReader()
        for file in files:
            reader.read(file)
            database.executemany(
                "insert into code values (?,?,?,?,?)", map(_code_row, pieces(file))
            )
        database.executemany("insert into labels values (?,?,?,?,?,?)", map(_row, reader.labels()))
        database.commit()
        return cls(database)

    def close(self) -> None:
        self._database.close()

    def labels(self, search: Search, kind: str, limit: int) -> list[Label]:
        """The labels of a kind that fit best, each once."""
        found = self._best(
            "labels", "kind, module, name, label, path, info", "0,1,3,6,3,1", search, kind
        )
        return list({(r[3], r[4], r[5]): Label(*r) for r in reversed(found)}.values())[::-1][:limit]

    def code(self, search: Search) -> list[Hit]:
        """The pieces that fit best; a piece named exactly in the search comes first."""
        found = [
            Hit(*r) for r in self._best("code", "module, name, place, text", "2,8,4,0,1", search)
        ]
        exact = [
            hit for name in re.findall(r"[\w.]+\.\w+", search.words) for hit in self.named(name)
        ]
        if search.modules:
            exact = [hit for hit in exact if hit.module in search.modules]
        return list(dict.fromkeys(exact + found))

    def named(self, name: str) -> list[Hit]:
        """Every module's part of `model.method` or `model.field`."""
        phrase = '"{}"'.format(name.replace('"', ""))
        rows = self._database.execute(
            "select module, name, place, text from code where code match ? and name = ?",
            (f"name:{phrase}", name),
        )
        return [Hit(*row) for row in rows]

    def methods(self, name: str) -> list[Hit]:
        """Every model's method with this name, whichever the model."""
        rows = self._database.execute(
            "select module, name, place, text from code where code match ?", (f'name:"{name}"',)
        )
        return [Hit(*row) for row in rows if row[1].endswith(f".{name}")]

    def refusals(self, name: str) -> list[Hit]:
        """The code that reads this field and can refuse what the person does; the rules
        checked whenever the field changes come first."""
        word = re.compile(rf"\b{re.escape(name)}\b")
        rule = re.compile(rf"@api\.constrains\([^)]*['\"]{re.escape(name)}['\"]")
        rows = self._database.execute(
            "select module, name, place, text from code where code match ?",
            (f'text:"{name}" AND text:raise',),
        )
        hits = [Hit(*row) for row in rows if word.search(row[3]) and _REFUSES.search(row[3])]
        return sorted(hits, key=lambda hit: (not rule.search(hit.text), len(hit.text)))

    def uses(self, name: str) -> list[Hit]:
        """Every piece with this field or method in it, cut down to the lines that have it."""
        word = re.compile(rf"\b{re.escape(name)}\b")
        rows = self._database.execute(
            "select module, name, place, text from code where code match ?", (f'text:"{name}"',)
        )
        found = []
        for module, piece, place, text in rows:
            lines = [line.strip() for line in text.splitlines() if word.search(line)]
            if lines:
                found.append(Hit(module, piece, place, "\n".join(lines)))
        return found

    def screen(self, modules: Sequence[str]) -> list[Label]:
        """Everything people read on the screens these modules add."""
        marks = ",".join("?" * len(modules))
        rows = self._database.execute(
            f"select kind, module, name, label, path, info from labels where module in ({marks})",
            tuple(modules),
        )
        return [Label(*row) for row in rows]

    def with_name(self, kind: str, name: str) -> Label | None:
        """The label of a kind with this technical name, in whichever module it is."""
        row = self._database.execute(
            "select kind, module, name, label, path, info from labels "
            "where labels match ? and kind = ? and name = ?",
            (f'name:"{name}"', kind, name),
        ).fetchone()
        return Label(*row) if row else None

    def _best(
        self, table: str, columns: str, weights: str, search: Search, kind: str | None = None
    ) -> list[tuple[str, ...]]:
        query = search.query()
        if query is None:
            return []
        sql = f"select {columns} from {table} where {table} match ?"
        given: list[str] = [query]
        if kind is not None:
            sql += " and kind = ?"
            given.append(kind)
        if search.modules:
            sql += f" and module in ({','.join('?' * len(search.modules))})"
            given += search.modules
        sql += f" order by bm25({table},{weights}) limit {_CANDIDATES}"
        return self._database.execute(sql, given).fetchall()


def _row(label: Label) -> tuple[str, ...]:
    return (label.kind, label.module, label.name, label.label, label.path, label.info)


def _code_row(piece: Piece) -> tuple[str, ...]:
    return (piece.module, piece.name, piece.words(), piece.place, piece.text)
