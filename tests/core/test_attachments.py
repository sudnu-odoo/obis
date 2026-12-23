"""Attached files made cheap and safe for the AI: PDFs through the PDF tools (fakes, and
the real poppler-utils where installed), and any other kind of file."""

import shutil
import struct
import subprocess
from pathlib import Path

import pytest

from odoo_ai.core.attachments import (
    FOLDER,
    Attachment,
    PdfTools,
    attach,
    attach_pdf,
    mention,
    pdf_thumbnail,
    redact,
)

FIXTURES = Path(__file__).parents[1] / "fixtures"
QUOTATION = """\
Deco Addict                                   Quotation # S00002
Contact: Ana Sousa  ana.sousa@example.com  Phone: +32 2 290 34 90
VAT: BE0477472701           IBAN BE71 0961 2345 6769
Quotation Date   Expiration     Salesperson
10/20/2026       11/19/2026     Mitchell Admin
Description              Quantity   Unit Price   Taxes   Amount
Office Chair                  3.00       295.00     15%   $ 885.00
Desk                          1.00     1,200.50     15%   1.200,50 €
                                        Total             Rp 1.250.000
Reference 1234567890"""


def test_personal_data_goes_and_the_report_shape_stays():
    clean, n = redact(QUOTATION)
    for gone in [
        "ana.sousa@example.com",
        "+32",
        "290 34 90",
        "BE0477472701",
        "BE71 0961",
        "885.00",
        "1,200.50",
        "1.200,50",
        "1.250.000",
        "1234567890",
        "295.00",
    ]:
        assert gone not in clean, f"{gone} is still in:\n{clean}"
    for kept in [
        "Quotation # S00002",
        "Quotation Date   Expiration     Salesperson",
        "10/20/2026",
        "Description              Quantity   Unit Price   Taxes   Amount",
        "15%",
        "Total",
    ]:
        assert kept in clean, f"{kept} was lost:\n{clean}"
    assert n >= 10
    assert "VAT: [tax id]" in clean and "IBAN [bank account]" in clean
    assert "Reference [number]" in clean


def test_names_are_left_for_the_person_to_remove():
    assert redact("Customer: Deco Addict") == ("Customer: Deco Addict", 0)


def fake(folder: Path, name: str, body: str) -> Path:
    path = folder / name
    path.write_text(f"#!/bin/sh\n{body}\n")
    path.chmod(0o755)
    return path


def tools(folder: Path, text: str) -> PdfTools:
    return PdfTools(
        pdftotext=fake(folder, "pdftotext", f"printf '{text}'"),
        # Writes <prefix>.png, the last argument.
        pdftoppm=fake(folder, "pdftoppm", "for last; do :; done; printf 'PNG' > \"$last.png\""),
    )


def test_a_pdf_thumbnail_is_its_first_page_as_png(tmp_path: Path):
    pdf = tmp_path / "a.pdf"
    pdf.write_text("%PDF")
    assert pdf_thumbnail(pdf, tools(tmp_path, ""), 320) == b"PNG"


def test_a_pdf_becomes_markdown_and_a_layout_picture_and_is_not_kept(tmp_path: Path):
    session = tmp_path / "session"
    session.mkdir()
    pdf = tmp_path / "Client quotation (v2).pdf"
    pdf.write_text("%PDF")
    text = "Quotation # S00002\\nMail: a@b.co\\n\\fPage two terms and conditions text\\n\\f"
    a = attach_pdf(session, pdf, tools(tmp_path, text))
    assert a.name == "Client quotation (v2).pdf"
    assert a.stored_file == "attachments/Client-quotation--v2.md"
    assert a.layout_image == "attachments/Client-quotation--v2-layout.png"
    assert (a.pages, a.removed, a.scanned) == (2, 1, False)
    md = (session / a.stored_file).read_text()
    assert "## Page 2" in md and "[email]" in md and "a@b.co" not in md
    assert all(not f.name.endswith(".pdf") for f in (session / FOLDER).iterdir())
    assert "attachments/Client-quotation--v2.md" in mention([a])


def test_a_scan_is_told_apart(tmp_path: Path):
    pdf = tmp_path / "scan.pdf"
    pdf.write_text("%PDF")
    a = attach_pdf(tmp_path, pdf, tools(tmp_path, "\\n \\n\\f"))
    assert a.scanned
    assert "This PDF is a scan" in (tmp_path / a.stored_file).read_text()


def test_only_pdfs_are_taken_and_missing_tools_are_explained(tmp_path: Path):
    doc = tmp_path / "notes.docx"
    doc.write_text("x")
    with pytest.raises(ValueError, match="Only PDF"):
        attach_pdf(tmp_path, doc)
    pdf = tmp_path / "a.pdf"
    pdf.write_text("%PDF")
    none = PdfTools(Path("/nonexistent/pdftotext"), Path("/nonexistent/pdftoppm"))
    with pytest.raises(ValueError, match="poppler-utils"):
        attach_pdf(tmp_path, pdf, none)


def test_the_ui_s_older_name_for_the_stored_file_is_read():
    old = Attachment.model_validate({"name": "a.pdf", "textFile": "attachments/a.md"})
    assert old.model_dump(by_alias=True)["storedFile"] == "attachments/a.md"


@pytest.mark.skipif(
    not all(Path(p).is_file() for p in ["/usr/bin/pdftotext", "/usr/bin/pdftoppm"]),
    reason="poppler-utils is not installed",
)
def test_a_real_client_quotation_becomes_clean_text_and_a_layout_picture(tmp_path: Path):
    a = attach_pdf(tmp_path, FIXTURES / "client-quotation.pdf")
    assert (a.pages, a.scanned) == (1, False)
    md = (tmp_path / a.stored_file).read_text()
    for kept in [
        "QUOTATION",
        "Customer PO Number: PO-77821",
        "Incoterm: FOB Jakarta",
        "Payment terms",
        "Item code",
        "Disc.",
        "VAT 11%",
    ]:
        assert kept in md, f"{kept} was lost:\n{md}"
    for gone in [
        "sales@sample-trading.example",
        "5550 1234",
        "0123456789",
        "1.250.000",
        "23.171.250",
        "3456 7890",
    ]:
        assert gone not in md, f"{gone} is still there:\n{md}"
    assert a.removed >= 8
    assert a.layout_image is not None
    png = (tmp_path / a.layout_image).read_bytes()
    (width,) = struct.unpack(">I", png[16:20])
    assert width <= 200


def attach_here(folder: Path, file: Path) -> tuple[Attachment, str]:
    a = attach(folder, file)
    stored = folder / a.stored_file
    return a, stored.read_text(errors="replace") if stored.is_file() else ""


def test_a_text_file_of_any_kind_is_kept_without_personal_data(tmp_path: Path):
    mail = tmp_path / "from the client.eml"
    mail.write_text("Hi, call me on +32 475 12 34 56 or boss@client.com\nWe need approvals.")
    a, text = attach_here(tmp_path, mail)
    assert a.name == "from the client.eml"
    assert a.stored_file.startswith("attachments/")
    assert "We need approvals." in text
    assert "boss@client.com" not in text and "475 12" not in text


def test_code_is_kept_as_it_is(tmp_path: Path):
    py = tmp_path / "sale.py"
    py.write_text("amount = 1250.00\n")
    a, text = attach_here(tmp_path, py)
    assert a.stored_file == "attachments/sale.py"
    assert text == "amount = 1250.00\n"


def test_a_spreadsheet_becomes_text_per_sheet(tmp_path: Path):
    a, text = attach_here(tmp_path, FIXTURES / "prices.xlsx")
    assert a.stored_file == "attachments/prices.md"
    assert text.startswith("# prices.xlsx") and "## Sheet Prices" in text
    assert "Chair,120,[email]" in text
    assert "buyer@client.com" not in text
    assert a.removed > 0, "the removed count reaches the person"


@pytest.mark.parametrize(
    ("name", "body"),
    [
        ("dump.sql", "INSERT INTO res_partner VALUES ('boss@client.com', '+32 475 12 34 56');\n"),
        ("partners.xml", '<record><field name="email">boss@client.com</field></record>\n'),
        ("data.yml", "email: boss@client.com\n"),
    ],
)
def test_data_exports_in_code_formats_are_redacted(tmp_path: Path, name: str, body: str):
    file = tmp_path / name
    file.write_text(body)
    a, text = attach_here(tmp_path, file)
    assert "boss@client.com" not in text
    assert a.removed > 0


@pytest.mark.skipif(shutil.which("zip") is None, reason="zip is not installed")
def test_a_word_document_becomes_text_without_personal_data(tmp_path: Path):
    source = tmp_path / "docx/word"
    source.mkdir(parents=True)
    (source / "document.xml").write_text(
        "<w:document><w:body><w:p><w:r><w:t>Approval rules</w:t></w:r></w:p><w:p><w:r>"
        "<w:t>Ask anna@client.com</w:t></w:r></w:p></w:body></w:document>"
    )
    docx = tmp_path / "rules.docx"
    subprocess.run(["zip", "-qr", str(docx), "word"], cwd=tmp_path / "docx", check=True)
    a, text = attach_here(tmp_path / "s", docx)
    assert a.stored_file == "attachments/rules.md"
    assert text.startswith("# rules.docx")
    assert "Approval rules\n" in text and "Ask [email]" in text


def test_a_picture_is_kept_as_it_is(tmp_path: Path):
    png = tmp_path / "screen.png"
    png.write_bytes(b"\x89PNG\r\n\x1a\nxxxx")
    a, _ = attach_here(tmp_path / "s", png)
    assert a.stored_file == "attachments/screen.png"
    assert (tmp_path / "s/attachments/screen.png").is_file()


def test_any_other_file_is_accepted_and_named_but_not_kept(tmp_path: Path):
    dump = tmp_path / "backup.dump"
    dump.write_bytes(bytes([0, 159, 146, 150, 0, 1, 2]))
    session = tmp_path / "s"
    a, text = attach_here(session, dump)
    assert "backup.dump" in text and "cannot" in text
    assert not (session / "attachments/backup.dump").exists(), "its bytes stay out"
    assert a.name == "backup.dump"


def test_attaching_files_with_the_same_name_keeps_each_one(tmp_path: Path):
    session = tmp_path / "s"
    first, second = tmp_path / "v1/notes.txt", tmp_path / "v2/notes.txt"
    for file, text in ((first, "First version"), (second, "Second version")):
        file.parent.mkdir()
        file.write_text(text)
    a, _ = attach_here(session, first)
    b, text = attach_here(session, second)
    assert a.stored_file != b.stored_file
    assert text == "Second version"
    assert (session / a.stored_file).read_text() == "First version"

    dump = tmp_path / "report.dump"
    dump.write_bytes(bytes([0, 1, 2]))
    xlsx = tmp_path / "report.xlsx"
    shutil.copy(FIXTURES / "prices.xlsx", xlsx)
    c, _ = attach_here(session, dump)
    e, _ = attach_here(session, xlsx)
    assert c.stored_file != e.stored_file
    assert "report.dump" in (session / c.stored_file).read_text()
