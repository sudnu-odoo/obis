"""Files the person attaches to a message, made cheap and safe for the AI.

A PDF report becomes a Markdown file with each page's text in its original
columns (`pdftotext -layout`), plus a tiny picture of page 1 that shows the
layout but not the words; spreadsheets and office documents become text too.
Personal data the app recognises is removed from the text. The original
document is never kept in the session folder, which the AI reads (see
`attach` for every kind of file).
"""

import errno
import fnmatch
import re
import shutil
import subprocess
import tempfile
import time
import zipfile
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date, datetime
from datetime import time as daytime
from itertools import count
from pathlib import Path
from typing import Any

from pydantic import AliasChoices, BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel

FOLDER = "attachments"
"""Folder of the session where attachments are kept, relative to the session."""
LAYOUT_WIDTH = 200
"""Width of the layout picture: enough to see the blocks, too small to read."""
LAYOUT_SUFFIX = "-layout.png"
"""Ends the name of a PDF's layout picture, which goes with its text."""

REDACTED = (
    "Personal data the app recognised is replaced by [email], [phone], "
    "[amount], [tax id], [bank account] or [number]."
)
"""Said in every text kept for the AI, so it knows what the placeholders are."""

CODE = frozenset(("py", "js", "ts", "tsx", "jsx", "css", "scss", "rs", "java", "sh", "svg", "toml"))
"""Files kept as they are: source code (no personal data to look for, and redacting
numbers would change the code). Formats that often carry exported records (xml,
html, sql, yml, po) are not here: they are redacted like text."""
PICTURES = frozenset(("png", "jpg", "jpeg", "gif", "webp"))
SPREADSHEETS = frozenset(("xlsx", "xls", "xlsm", "xlsb", "ods"))
OFFICE_PARTS = {
    "docx": ("word/document.xml",),
    "docm": ("word/document.xml",),
    "pptx": ("ppt/slides/slide*.xml",),
    "odt": ("content.xml",),
    "odp": ("content.xml",),
}
MAX_TEXT = 1_000_000
"""Longest text kept from one file, in bytes."""


class Attachment(BaseModel):
    """An attached file, as the chat shows it and the AI is told about it."""

    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)

    name: str
    """The file the person chose, e.g. "quotation.pdf"."""
    stored_file: str = Field(validation_alias=AliasChoices("storedFile", "textFile", "stored_file"))
    """What is kept for the AI, relative to the session: the text of a document
    (e.g. "attachments/quotation.md"), or a picture or code file as it is."""
    layout_image: str | None = None
    pages: int = 1
    removed: int = 0
    """How many pieces of personal data were removed."""
    scanned: bool = False
    """Its pages are pictures without text (a scan): only the layout can be used."""


@dataclass(frozen=True)
class PdfTools:
    """The poppler tools that read PDFs (Ubuntu's poppler-utils)."""

    pdftotext: Path = Path("pdftotext")
    pdftoppm: Path = Path("pdftoppm")


def layout_of(stem: str) -> str:
    """The layout picture of the PDF kept as `<stem>.md`."""
    return f"{stem}{LAYOUT_SUFFIX}"


def attach_pdf(session_dir: Path, pdf: Path, tools: PdfTools | None = None) -> Attachment:
    """Turn the PDF at `pdf` into the session's attachment files."""
    tools = tools or PdfTools()
    name = pdf.name
    if not name.lower().endswith(".pdf"):
        raise ValueError("Only PDF files can be attached for now.")
    folder = session_dir / FOLDER
    folder.mkdir(parents=True, exist_ok=True)
    stem = _free_name(folder, _safe_stem(name), (".md", LAYOUT_SUFFIX))
    try:
        text = _run(tools.pdftotext, "-layout", str(pdf), "-")
    except ValueError as error:
        raise ValueError(
            f"Could not read the PDF's text. Is poppler-utils installed? ({error})"
        ) from error
    # pdftotext ends every page with a form feed.
    pages = text.rstrip("\f").split("\f")
    letters = sum(c.isalnum() for page in pages for c in page)
    scanned = letters < 20 * len(pages)
    markdown, removed = _pdf_markdown(name, pages, scanned)
    stored_file = f"{FOLDER}/{stem}.md"
    (session_dir / stored_file).write_text(markdown, encoding="utf-8")
    return Attachment(
        name=name,
        stored_file=stored_file,
        layout_image=_layout_picture(session_dir, pdf, stem, tools),
        pages=len(pages),
        removed=removed,
        scanned=scanned,
    )


def _pdf_markdown(name: str, pages: list[str], scanned: bool) -> tuple[str, int]:
    plural = "" if len(pages) == 1 else "s"
    markdown = (
        f"# {name}\n\nA report the person attached ({len(pages)} page{plural}), as text in "
        f"its original columns. {REDACTED}\n"
    )
    if scanned:
        return markdown + (
            "\nThis PDF is a scan: its pages are pictures without text. Only the layout "
            "picture can be used; ask the person what its fields are.\n"
        ), 0
    removed = 0
    for number, page in enumerate(pages, start=1):
        clean, n = redact(page)
        removed += n
        markdown += f"\n## Page {number}\n\n```text\n{clean.rstrip()}\n```\n"
    return markdown, removed


def _layout_picture(session_dir: Path, pdf: Path, stem: str, tools: PdfTools) -> str | None:
    png = f"{FOLDER}/{layout_of(stem)}"
    # pdftoppm adds the extension itself.
    prefix = session_dir / png.removesuffix(".png")
    try:
        _run(
            tools.pdftoppm,
            *("-png", "-singlefile", "-f", "1", "-l", "1"),
            *("-scale-to", str(LAYOUT_WIDTH), str(pdf), str(prefix)),
        )
    except ValueError:
        return None
    return png if (session_dir / png).is_file() else None


def attach(session_dir: Path, file: Path, tools: PdfTools | None = None) -> Attachment:
    """Attach any file, like Claude Desktop: a PDF, spreadsheet or office document
    becomes its text, a text file of any kind is kept, both without the personal
    data the app recognises; code and pictures are kept as they are; any other file
    is named for the assistant but its bytes are not kept."""
    if not file.name or not file.is_file():
        raise ValueError("That is not a file.")
    ext = file.suffix.lower().removeprefix(".")
    if ext == "pdf":
        return attach_pdf(session_dir, file, tools)
    folder = session_dir / FOLDER
    folder.mkdir(parents=True, exist_ok=True)
    kept = _Kept(session_dir, file)
    if ext in SPREADSHEETS:
        text, removed = _spreadsheet_text(file, file.name)
        return kept.text_as_markdown(text, removed)
    if ext in OFFICE_PARTS:
        office = _office_text(file, OFFICE_PARTS[ext])
        if office is not None:
            clean, removed = redact(office)
            text = (
                f"# {file.name}\n\nA document the person attached, as text. {REDACTED}\n\n"
                f"{clean.strip()}\n"
            )
            return kept.text_as_markdown(text, removed)
    if ext in PICTURES:
        return kept.as_is()
    return _attach_other(kept, file, ext)


def _attach_other(kept: "_Kept", file: Path, ext: str) -> Attachment:
    data = file.read_bytes()
    text = _as_text(data)
    if text is None:
        return kept.text_as_markdown(
            f"# {file.name}\n\nA file the person attached ({-(-len(data) // 1024)} KB) that "
            "the app cannot read; its content is not kept. Ask the person what it holds if "
            "it matters.\n",
            0,
        )
    if ext in CODE:
        return kept.as_is()
    if len(data) > MAX_TEXT:
        text = data[:MAX_TEXT].decode("utf-8", "ignore")
        text += "\n[… the rest of the file is left out]"
    clean, removed = redact(text)
    return kept.text_under_its_name(clean, removed)


class _Kept:
    """Writes an attachment's stored file in the session's attachments folder."""

    def __init__(self, session_dir: Path, file: Path) -> None:
        self._session_dir = session_dir
        self._folder = session_dir / FOLDER
        self._file = file

    def text_as_markdown(self, text: str, removed: int) -> Attachment:
        """Text made by the app goes to `<stem>.md`."""
        stem = _free_name(self._folder, _safe_stem(self._file.name), (".md",))
        return self._write(f"{stem}.md", text, removed)

    def text_under_its_name(self, text: str, removed: int) -> Attachment:
        return self._write(_kept_name(self._folder, self._file.name), text, removed)

    def as_is(self) -> Attachment:
        stored_file = f"{FOLDER}/{_kept_name(self._folder, self._file.name)}"
        shutil.copyfile(self._file, self._session_dir / stored_file)
        return Attachment(name=self._file.name, stored_file=stored_file)

    def _write(self, stored: str, text: str, removed: int) -> Attachment:
        stored_file = f"{FOLDER}/{stored}"
        (self._session_dir / stored_file).write_text(text, encoding="utf-8")
        return Attachment(name=self._file.name, stored_file=stored_file, removed=removed)


def _as_text(data: bytes) -> str | None:
    if b"\0" in data[:8192]:
        return None
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return None


def keep(folder: Path, file: Path) -> str:
    """Copy `file` into `folder`'s attachments folder byte for byte, under its own
    name (made free if taken). Returns the stored name."""
    if not file.name or not file.is_file():
        raise ValueError("That is not a file.")
    target = folder / FOLDER
    target.mkdir(parents=True, exist_ok=True)
    stored = _kept_name(target, file.name)
    shutil.copyfile(file, target / stored)
    return stored


def _kept_name(folder: Path, name: str) -> str:
    """`name` made safe and free in `folder`, its extension kept."""
    name = name.replace("/", "_").replace("\\", "_")
    stem, dot, ext = name.rpartition(".")
    if dot and stem:
        return f"{_free_name(folder, stem, (f'.{ext}',))}.{ext}"
    return _free_name(folder, name, ("",))


def _free_name(folder: Path, stem: str, suffixes: tuple[str, ...]) -> str:
    """`stem`, or `stem-2`, `stem-3`...: the first for which no `stem + suffix` is in
    `folder` yet, so an attachment never replaces one an older message points at."""
    for n in count(1):
        candidate = stem if n == 1 else f"{stem}-{n}"
        if not any((folder / f"{candidate}{suffix}").exists() for suffix in suffixes):
            return candidate
    raise AssertionError("unreachable")


def _safe_stem(name: str) -> str:
    """A file name the session folder can hold: letters, digits, - and _."""
    stem = name.rpartition(".")[0] if "." in name else name
    clean = "".join(c if (c.isascii() and c.isalnum()) or c in "-_" else "-" for c in stem)
    clean = clean.strip("-")
    return clean[:60] if clean else "attachment"


def _spreadsheet_text(path: Path, name: str) -> tuple[str, int]:
    """A spreadsheet as text: each sheet as comma-separated lines, personal data
    removed, with how many items were removed."""
    markdown = (
        f"# {name}\n\nA spreadsheet the person added, each sheet as comma-separated lines. "
        f"{REDACTED}\n"
    )
    removed = 0
    for sheet, rows in _sheets(path):
        lines = "\n".join(",".join(_cell(c).replace(",", " ") for c in row) for row in rows)
        clean, n = redact(lines)
        removed += n
        markdown += f"\n## Sheet {sheet}\n\n```csv\n{clean.rstrip()}\n```\n"
    return markdown, removed


def spreadsheet_tables(path: Path) -> str:
    """A spreadsheet for the person to read: each sheet as a Markdown table.
    Nothing is removed: it is shown on this computer only, never sent to the AI."""
    sheets = list(_sheets(path))
    markdown = ""
    for sheet, rows in sheets:
        if not rows:
            continue
        if len(sheets) > 1:
            markdown += f"## {sheet}\n\n"
        head, *body = rows
        markdown += _table_line(head)
        markdown += f"|{' --- |' * len(head)}\n"
        markdown += "".join(_table_line(row) for row in body)
        markdown += "\n"
    return markdown


def _table_line(row: list[Any]) -> str:
    cells = (_cell(c).replace("|", "\\|").replace("\n", " ") for c in row)
    return f"| {' | '.join(cells)} |\n"


def _sheets(path: Path) -> Iterator[tuple[str, list[list[Any]]]]:
    """Each sheet's name and its used cells, from the first used row and column."""
    from python_calamine import CalamineWorkbook  # noqa: PLC0415 - loaded only when needed

    try:
        book = CalamineWorkbook.from_path(str(path))
        sheets = [(name, book.get_sheet_by_name(name).to_python()) for name in book.sheet_names]
    except Exception as error:
        raise ValueError("Could not read the spreadsheet.") from error
    for name, rows in sheets:
        yield name, _used_range([[None if c == "" else c for c in row] for row in rows])


def _used_range(rows: list[list[Any]]) -> list[list[Any]]:
    """The rows and columns between the first and last used cells, all as wide."""
    used = [i for i, row in enumerate(rows) if any(c is not None for c in row)]
    if not used:
        return []
    rows = rows[used[0] : used[-1] + 1]
    columns = [i for row in rows for i, c in enumerate(row) if c is not None]
    first, last = min(columns), max(columns)
    return [(row + [None] * (last + 1 - len(row)))[first : last + 1] for row in rows]


def _cell(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    if isinstance(value, datetime | date | daytime):
        return value.isoformat()
    return str(value)


def _office_text(file: Path, parts: tuple[str, ...]) -> str | None:
    """The text of a Word, PowerPoint or LibreOffice document, one paragraph a line."""
    try:
        with zipfile.ZipFile(file) as archive:
            names = [n for n in archive.namelist() if any(fnmatch.fnmatch(n, p) for p in parts)]
            if not names:
                return None
            xml = "".join(archive.read(n).decode("utf-8", "replace") for n in names)
    except (zipfile.BadZipFile, OSError):
        return None
    text = _BREAKS.sub("\n", xml).replace("<w:tab/>", "\t")
    text = _TAG.sub("", text)
    for entity, char in _ENTITIES:
        text = text.replace(entity, char)
    return "\n".join(line.rstrip() for line in text.splitlines())


_BREAKS = re.compile(r"</(w|a|text):p>|<(w:br|text:line-break)[^>]*/>|</text:h>")
_TAG = re.compile(r"<[^>]+>")
_ENTITIES = (("&lt;", "<"), ("&gt;", ">"), ("&quot;", '"'), ("&apos;", "'"), ("&amp;", "&"))


def with_mention(text: str, attachments: list[Attachment]) -> str:
    """The message as typed, followed by what the AI is told about its attachments."""
    return f"{text}\n\n{mention(attachments)}" if attachments else text


def mention(attachments: list[Attachment]) -> str:
    """What the AI is told about the attachments of a message: PDF reports (to map
    onto Odoo's reports, see the guide) apart from other files."""
    reports = [a for a in attachments if a.name.lower().endswith(".pdf")]
    files = [a for a in attachments if not a.name.lower().endswith(".pdf")]
    parts: list[str] = []
    if reports:
        lines = "\n".join(_report_line(a) for a in reports)
        parts.append(f"[Attached reports, personal data removed:\n{lines}]")
    if files:
        lines = "\n".join(f"- {a.name}: {a.stored_file}" for a in files)
        parts.append(
            "[Attached files, personal data removed from their text (read one when the "
            f"question needs it):\n{lines}]"
        )
    return "\n".join(parts)


def _report_line(a: Attachment) -> str:
    layout = (
        f"; its layout (page 1, words unreadable on purpose): {a.layout_image}"
        if a.layout_image
        else ""
    )
    return f"- {a.name}: the text is in {a.stored_file}{layout}"


_RULES = [
    (re.compile(pattern), replacement)
    for pattern, replacement in (
        (r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", "[email]"),
        # Tax / VAT numbers like BE0477472701 or US12345675.
        (r"\b[A-Z]{2} ?\d{8,12}\b", "[tax id]"),
        # IBAN: country, check digits, then groups.
        (r"\b[A-Z]{2}\d{2}(?: ?[A-Z0-9]{4}){2,7}(?: ?[A-Z0-9]{1,4})?\b", "[bank account]"),
        # Other long numbers (accounts, references of people).
        (r"\b\d{8,}\b", "[number]"),
        # Amounts with a currency, or with decimals / thousands separators.
        (r"(?:[$€£¥₹]|\b(?:Rp|IDR|USD|EUR)\b\.?) ?\d[\d.,]*", "[amount]"),
        (r"\b\d{1,3}(?:[.,]\d{3})+(?:[.,]\d{1,2})?\b", "[amount]"),
        (r"\b\d+[.,]\d{2}\b", "[amount]"),
        # Phones: +32 2 290 34 90, (555) 123-4567, 0812-3456-7890. Each group is
        # separated by one space, dot or dash, so "S00002" or a column of
        # numbers is never taken for one.
        (
            r"(?:\+\d{1,3}[ .-]?\(?\d{1,4}\)?|\(\d{2,4}\)|\b\d{2,4})(?:[ .-]\d{2,4}){2,4}\b",
            "[phone]",
        ),
    )
]


def redact(text: str) -> tuple[str, int]:
    """Remove the personal data the app can recognise. Returns the text and how many
    pieces were removed. Labels, dates and the columns stay, so the report's layout
    can still be mapped."""
    total = 0
    for rule, replacement in _RULES:
        text, n = rule.subn(replacement, text)
        total += n
    return text, total


def pdf_thumbnail(pdf: Path, tools: PdfTools | None, width: int) -> bytes:
    """The first page of `pdf` as a PNG `width` pixels wide."""
    tools = tools or PdfTools()
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder) / "page"
        _run(
            tools.pdftoppm,
            *("-png", "-singlefile", "-f", "1", "-l", "1"),
            *("-scale-to-x", str(width), "-scale-to-y", "-1", str(pdf), str(root)),
        )
        return root.with_suffix(".png").read_bytes()


def _run(program: Path, *args: str) -> str:
    # A program written a moment ago can be "busy" (ETXTBSY) while another process
    # starts: wait a little and try again rather than call it missing.
    for tries in count():
        try:
            done = subprocess.run(
                [str(program), *args], stdin=subprocess.DEVNULL, capture_output=True, check=False
            )
            break
        except OSError as error:
            if error.errno == errno.ETXTBSY and tries < 20:
                time.sleep(0.025)
                continue
            raise ValueError(f"{program} is not installed.") from error
    if done.returncode != 0:
        raise ValueError(done.stderr.decode("utf-8", "replace").strip())
    return done.stdout.decode("utf-8", "replace")
