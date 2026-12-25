"""Read and change cells of an .xlsx file without rewriting the rest of it.

Libraries that load and save a workbook drop what they do not know (charts, tab
colours, Google's own formulas). Here a change replaces one cell in the sheet's XML
and every other byte stays as it was.
"""

import contextlib
import io
import math
import os
import re
import time
import zipfile
from collections.abc import Iterable, Iterator
from html import escape, unescape
from pathlib import Path

from obis.core.fsutil import write_atomic
from obis.runtime.models import CamelModel

type CellValue = str | float | bool | None

LOCK_WAIT = 10.0
"""Longest wait for another program (the app, the AI's tools) to finish its change."""
STALE_LOCK = 60.0
"""A lock this old was left by a program that stopped in the middle."""

_CELL = re.compile(r'<c r="(?P<ref>[A-Z]+\d+)"(?P<attrs>[^>]*?)(?:/>|>(?P<body>.*?)</c>)', re.S)
_ROW = re.compile(r'<row r="(\d+)"[^>]*?(?:/>|>.*?</row>)', re.S)
_FORMULA = re.compile(r"<f[ >/].*?(?:</f>|/>)", re.S)
_TYPE = re.compile(r'\s+t="[^"]*"')
_REF = re.compile(r"([A-Z]+)(\d+)")
_GOOGLE_ONLY = "IFERROR(__xludf.DUMMYFUNCTION("
"""How Google writes a formula Excel does not know, followed by its last result."""
_TEXTS_PART = "xl/sharedStrings.xml"
_NO_TEXTS = b"<sst></sst>"
_NOT_ALLOWED = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


class SpreadsheetError(ValueError):
    """A change that cannot be made, told in words for the person."""


class CellEdit(CamelModel):
    """A cell and what it should hold."""

    sheet: str
    cell: str
    """Its place as shown on the sheet, e.g. "D7"."""
    value: str | float | bool | None = None


def version_of(path: Path) -> str:
    """Another one each time the file changes."""
    return str(path.stat().st_mtime_ns)


def edit_cells(
    path: Path, version: str, edits: Iterable[CellEdit], results: Iterable[CellEdit]
) -> str | None:
    """Save cells typed on a screen showing `version`, with what the formulas give now.
    Returns the new version, or None when the file changed in the meantime: the cells
    could be other ones by now, so nothing is saved."""
    with _locked(path):
        if version_of(path) != version:
            return None
        workbook = Workbook(path.read_bytes())
        for edit in edits:
            workbook.write(edit.sheet, edit.cell, edit.value)
        workbook.store_results(results)
        write_atomic(path, workbook.to_bytes())
        return version_of(path)


def replace(path: Path, version: str, workbook: "Workbook") -> bool:
    """Save `workbook`, made from `version` of the file. False when the file changed in
    the meantime: nothing is saved, so a cell typed by someone is never lost."""
    with _locked(path):
        if version_of(path) != version:
            return False
        write_atomic(path, workbook.to_bytes())
        return True


@contextlib.contextmanager
def _locked(path: Path) -> Iterator[None]:
    lock = path.with_name(f".{path.name}.lock")
    deadline = time.monotonic() + LOCK_WAIT
    while True:
        try:
            os.close(os.open(lock, os.O_CREAT | os.O_EXCL))
            break
        except FileExistsError:
            with contextlib.suppress(FileNotFoundError):
                if time.time() - lock.stat().st_mtime > STALE_LOCK:
                    lock.unlink()
                    continue
            if time.monotonic() > deadline:
                raise SpreadsheetError(
                    "The spreadsheet is being changed. Try again in a moment."
                ) from None
            time.sleep(0.05)
    try:
        yield
    finally:
        lock.unlink(missing_ok=True)


class Workbook:
    def __init__(self, contents: bytes) -> None:
        try:
            with zipfile.ZipFile(io.BytesIO(contents)) as archive:
                self._entries = [(info, archive.read(info)) for info in archive.infolist()]
            parts = {info.filename: data for info, data in self._entries}
            self._paths = _sheet_paths(parts)
        except (zipfile.BadZipFile, KeyError) as error:
            raise SpreadsheetError("This file is not a spreadsheet Obis can open.") from error
        self._parts = parts
        self._texts = _SharedTexts(parts.get(_TEXTS_PART, _NO_TEXTS).decode())
        self._sheets: dict[str, _Sheet] = {}

    @property
    def sheet_names(self) -> list[str]:
        return list(self._paths)

    def value(self, sheet: str, cell: str) -> CellValue:
        """What the cell shows; a formula's result as last calculated."""
        found = self._sheet(sheet).cell(cell)
        return None if found is None else self._shown(found)

    def is_calculated(self, sheet: str, cell: str) -> bool:
        found = self._sheet(sheet).cell(cell)
        return found is not None and _FORMULA.search(found["body"] or "") is not None

    def write(self, sheet: str, cell: str, value: CellValue) -> None:
        """Type a value in a cell; its look stays. Formulas are never typed over."""
        if self.is_calculated(sheet, cell):
            raise SpreadsheetError(f"{cell} on {sheet} is calculated, so it cannot be changed.")
        if self.value(sheet, cell) != value:
            self._sheet(sheet).put(cell, self._typed(value))

    def store_results(self, results: Iterable[CellEdit]) -> None:
        """Keep what the formulas give now, for programs that show the file without
        calculating it."""
        for result in results:
            sheet = self._sheet(result.sheet)
            found = sheet.cell(result.cell)
            if found is not None and _is_same(self._shown(found), result.value):
                continue
            formula = _FORMULA.search(found["body"] or "") if found else None
            if formula is None:
                # A formula's list grew into this cell: written the way Google marks it.
                literal = escape(_literal(result.value), quote=False)
                source = f'<f>IFERROR(__xludf.DUMMYFUNCTION("""COMPUTED_VALUE"""),{literal})</f>'
            else:
                source = _with_last_result(formula[0], result.value)
            sheet.put(result.cell, _result(source, result.value))

    def to_bytes(self) -> bytes:
        changed = {self._paths[name]: sheet.xml() for name, sheet in self._sheets.items()}
        if _TEXTS_PART in self._parts:
            changed[_TEXTS_PART] = self._texts.xml()
        # Programs that calculate (Excel, LibreOffice) do so when they open the file.
        book = self._parts["xl/workbook.xml"].decode()
        changed["xl/workbook.xml"] = re.sub(
            r"<calcPr[^>]*/>", '<calcPr fullCalcOnLoad="1"/>', book, count=1
        )
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
            for info, data in self._entries:
                new = changed.get(info.filename)
                archive.writestr(info, data if new is None else new.encode())
        return out.getvalue()

    def _sheet(self, name: str) -> "_Sheet":
        if name not in self._sheets:
            if name not in self._paths:
                raise SpreadsheetError(f"There is no sheet named {name}.")
            self._sheets[name] = _Sheet(self._parts[self._paths[name]].decode())
        return self._sheets[name]

    def _typed(self, value: CellValue) -> tuple[str, str]:
        """A cell's type attribute and content for a value typed in it."""
        if value is None or value == "":
            return "", ""
        if isinstance(value, str):
            if _TEXTS_PART not in self._parts:
                text = escape(_NOT_ALLOWED.sub("", value), quote=False)
                return ' t="inlineStr"', f'<is><t xml:space="preserve">{text}</t></is>'
            return ' t="s"', f"<v>{self._texts.add(value)}</v>"
        if isinstance(value, bool):
            return ' t="b"', f"<v>{int(value)}</v>"
        return "", f"<v>{_number(value)}</v>"

    def _shown(self, cell: re.Match[str]) -> CellValue:
        body = cell["body"] or ""
        kind = re.search(r'\bt="(\w+)"', cell["attrs"])
        if kind and kind[1] == "inlineStr":
            return _text(body) or None
        stored = re.search(r"<v>(.*?)</v>", body, re.S)
        if stored is None or stored[1] == "":
            return None
        match kind[1] if kind else "n":
            case "s":
                return self._texts[int(stored[1])]
            case "b":
                return stored[1] == "1"
            case "n":
                return float(stored[1])
        return unescape(stored[1])


class _SharedTexts:
    """The file's list of texts: cells hold a text's place in it. Text can also be written
    in the cell itself, but the engine of the side panel does not read that."""

    def __init__(self, xml: str) -> None:
        self._xml = xml
        self._texts = [_text(item) for item in re.findall(r"<si>(.*?)</si>|<si/>", xml, re.S)]
        self._added: dict[str, int] = {}

    def __getitem__(self, at: int) -> str:
        return self._texts[at]

    def add(self, text: str) -> int:
        """The place of a plain text, added when it is new."""
        text = _NOT_ALLOWED.sub("", text)
        if text not in self._added:
            self._added[text] = len(self._texts)
            self._texts.append(text)
        return self._added[text]

    def xml(self) -> str:
        if not self._added:
            return self._xml
        items = "".join(
            f'<si><t xml:space="preserve">{escape(text, quote=False)}</t></si>'
            for text in self._added
        )
        # The counts are optional, and they would be wrong now.
        xml = re.sub(r'\s(?:uniqueCount|count)="\d+"', "", self._xml, count=2)
        return xml.replace("</sst>", f"{items}</sst>")


class _Sheet:
    """One sheet's XML, cut in rows so that a change touches a single row."""

    def __init__(self, xml: str) -> None:
        self._chunks: list[str] = []
        self._row_at: dict[int, int] = {}
        end = 0
        for row in _ROW.finditer(xml):
            self._chunks.append(xml[end : row.start()])
            self._row_at[int(row[1])] = len(self._chunks)
            self._chunks.append(row[0])
            end = row.end()
        self._chunks.append(xml[end:])
        self._cells: dict[int, dict[str, re.Match[str]]] = {}

    def xml(self) -> str:
        return "".join(self._chunks)

    def cell(self, ref: str) -> re.Match[str] | None:
        return self._row(_split(ref)[1]).get(ref)

    def put(self, ref: str, content: tuple[str, str]) -> None:
        """Replace a cell's content (its type attribute and what is inside), adding the
        cell when the row does not have it yet."""
        kind, inside = content
        column, number = _split(ref)
        cells = self._row(number)
        at = self._row_at.get(number)
        if at is None:
            raise SpreadsheetError(f"{ref} is below the last row of the sheet.")
        row = self._chunks[at]
        old = cells.get(ref)
        attrs = _TYPE.sub("", old["attrs"]).rstrip() if old else ""
        new = f'<c r="{ref}"{attrs}{kind}' + (f">{inside}</c>" if inside else "/>")
        if old is not None:
            start, end = old.span()
        elif cells:
            after = next(
                (c for r, c in cells.items() if column_index(_split(r)[0]) > column_index(column)),
                None,
            )
            start = end = after.start() if after else row.rindex("</row>")
        else:
            row = re.sub(r"/>$", "></row>", row)
            start = end = row.rindex("</row>")
        self._chunks[at] = row[:start] + new + row[end:]
        del self._cells[number]

    def _row(self, number: int) -> dict[str, re.Match[str]]:
        if number not in self._cells:
            at = self._row_at.get(number)
            row = self._chunks[at] if at is not None else ""
            self._cells[number] = {c["ref"]: c for c in _CELL.finditer(row)}
        return self._cells[number]


def _sheet_paths(parts: dict[str, bytes]) -> dict[str, str]:
    """Each sheet's name, in order, and the part of the file that holds it."""
    targets = {}
    for tag in re.findall(r"<Relationship [^>]*>", parts["xl/_rels/workbook.xml.rels"].decode()):
        targets[_attribute(tag, "Id")] = _attribute(tag, "Target")
    paths = {}
    for tag in re.findall(r"<sheet [^>]*>", parts["xl/workbook.xml"].decode()):
        target = targets[_attribute(tag, "r:id")]
        path = target.lstrip("/") if target.startswith("/") else f"xl/{target}"
        paths[_attribute(tag, "name")] = path
    return paths


def _attribute(tag: str, name: str) -> str:
    found = re.search(rf'\s{name}="([^"]*)"', tag)
    return unescape(found[1]) if found else ""


def _text(xml: str) -> str:
    return unescape("".join(re.findall(r"<t(?:\s[^>]*)?>(.*?)</t>", xml, re.S)))


def _split(ref: str) -> tuple[str, int]:
    found = _REF.fullmatch(ref)
    if found is None:
        raise SpreadsheetError(f"{ref} is not a cell.")
    return found[1], int(found[2])


def column_index(letters: str) -> int:
    index = 0
    for letter in letters:
        index = index * 26 + ord(letter) - 64
    return index


def _result(source: str, value: CellValue) -> tuple[str, str]:
    """A formula cell's type attribute and content, with its result."""
    if isinstance(value, bool):
        return ' t="b"', f"{source}<v>{int(value)}</v>"
    if isinstance(value, (int, float)):
        return "", f"{source}<v>{_number(value)}</v>"
    text = value or ""
    kind = "e" if text.startswith("#") and text.isupper() else "str"
    return f' t="{kind}"', f"{source}<v>{escape(text, quote=False)}</v>"


def _is_same(stored: CellValue, value: CellValue) -> bool:
    if isinstance(stored, float) and isinstance(value, (int, float)):
        return math.isclose(stored, value, rel_tol=1e-9, abs_tol=1e-12)
    return (stored or "") == (value or "") and type(stored or "") is type(value or "")


def _with_last_result(formula: str, value: CellValue) -> str:
    """The formula with the result Excel shows in place of one only Google knows."""
    opening, text = re.fullmatch(r"(<f[^>]*?/?>)(.*)", formula, re.S).groups()  # type: ignore[union-attr]
    source = unescape(text.removesuffix("</f>"))
    if not source.startswith(_GOOGLE_ONLY):
        return formula
    end = len(_GOOGLE_ONLY)
    quoted = False
    while quoted or source[end] != ")":
        quoted ^= source[end] == '"'
        end += 1
    source = f"{source[: end + 1]},{_literal(value)})"
    return f"{opening}{escape(source, quote=False)}</f>"


def _literal(value: CellValue) -> str:
    """A value as written inside a formula."""
    if isinstance(value, bool):
        return str(value).upper()
    if isinstance(value, (int, float)):
        return _number(value)
    return '"' + (value or "").replace('"', '""') + '"'


def _number(value: float) -> str:
    return str(int(value)) if value == int(value) and abs(value) < 1e15 else repr(float(value))
