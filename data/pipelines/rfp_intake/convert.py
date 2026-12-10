"""PDF to Markdown, the first step of the intake: no agent ever reads the PDF itself.

MarkItDown produces the text. It reads tables column by column, which separates each value from its row (in the sample RFP,
the evaluation criteria end up far from their weights), so the tables are read again with pdfplumber and appended as Markdown
tables. The document is untrusted input: nothing in it is executed or fetched.
"""

import re
from pathlib import Path

TABLES_HEADING = "## Tables of the document (rows as laid out in the PDF)"

# pdfminer writes "(cid:N)" for a glyph it cannot map to a character; at the start of a line it is a list bullet.
_BULLET = re.compile(r"^[ \t]*\(cid:\d+\)[ \t]*", re.MULTILINE)
_UNMAPPED = re.compile(r"\(cid:\d+\)")


class ConversionError(Exception):
    """The file cannot be turned into text (not a PDF, damaged, protected, or only images)."""


def _clean(text: str) -> str:
    text = _BULLET.sub("- ", text)
    text = _UNMAPPED.sub("", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def _cell(value: str | None) -> str:
    return " ".join(_clean(value or "").split()).replace("|", "\\|")


def _markdown_table(rows: list[list[str | None]]) -> str:
    cells = [[_cell(value) for value in row] for row in rows]
    cells = [row for row in cells if any(row)]
    if len(cells) < 2 or len(cells[0]) < 2:
        return ""
    lines = ["| " + " | ".join(cells[0]) + " |", "|" + " --- |" * len(cells[0])]
    lines += ["| " + " | ".join(row) + " |" for row in cells[1:]]
    return "\n".join(lines)


def _tables(path: Path) -> list[str]:
    import pdfplumber

    with pdfplumber.open(path) as document:
        found = [_markdown_table(rows) for page in document.pages for rows in page.extract_tables()]
    return [table for table in found if table]


def pdf_to_markdown(path: str | Path) -> str:
    """Return the Markdown of the PDF at `path`, or raise ConversionError."""
    path = Path(path)
    try:
        with path.open("rb") as handle:
            header = handle.read(5)
    except OSError as error:
        raise ConversionError("the file cannot be read") from error
    if header != b"%PDF-":
        raise ConversionError("the file is not a PDF")

    # Imported here: it is heavy, and the API only needs it when it analyses a document.
    from markitdown import MarkItDown

    try:
        text = _clean(MarkItDown(enable_plugins=False).convert_local(str(path)).text_content)
        tables = _tables(path) if text else []
    except Exception as error:  # the parsers raise many unrelated types on damaged or protected files
        raise ConversionError("the PDF is damaged or protected and cannot be converted") from error

    if not text:
        raise ConversionError("the PDF has no extractable text (it may be a scanned image)")
    if tables:
        text = "\n\n".join([text, TABLES_HEADING, *tables])
    return text + "\n"
