"""Builds tiny PDFs for the RFP intake tests, so they do not depend on any document stored in the repository."""

from pathlib import Path


def _escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def write_pdf(path: Path, lines: list[str], table: list[list[str]] | None = None) -> Path:
    """One page with `lines` of text and, optionally, a ruled table under them."""
    commands = []
    y = 800
    for line in lines:
        commands.append(f"BT /F1 10 Tf 50 {y} Td ({_escape(line)}) Tj ET")
        y -= 14
    if table:
        top, height, width = y - 10, 20, 200
        columns = len(table[0])
        for index in range(len(table) + 1):
            commands.append(f"50 {top - index * height} m {50 + columns * width} {top - index * height} l S")
        for index in range(columns + 1):
            commands.append(f"{50 + index * width} {top} m {50 + index * width} {top - len(table) * height} l S")
        for row, cells in enumerate(table):
            for column, cell in enumerate(cells):
                commands.append(f"BT /F1 10 Tf {55 + column * width} {top - row * height - 14} Td ({_escape(cell)}) Tj ET")
    stream = "\n".join(commands).encode("cp1252")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
        b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream",
    ]
    data = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, 1):
        offsets.append(len(data))
        data += b"%d 0 obj\n" % number + body + b"\nendobj\n"
    start = len(data)
    data += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    data += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    data += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, start)
    path.write_bytes(bytes(data))
    return path
