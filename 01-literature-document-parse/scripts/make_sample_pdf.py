#!/usr/bin/env python3
"""Write an unofficial two-column sample PDF using only the standard library.

The file is generated at self-check time into a work/input directory. It is
not an official contest case and must not be placed in the Skill tree as a
binary resource.
"""
from __future__ import annotations

from pathlib import Path


PAGE_W, PAGE_H = 612, 792


def _escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _tj(text: str) -> str:
    return f"({_escape(text)}) Tj"


def _page_stream(items: list[tuple[str, float, float, float]]) -> str:
    """items: (text, x, y_from_bottom, size)."""
    parts = ["BT"]
    current_size = None
    for text, x, y, size in items:
        if current_size != size:
            font = "F2" if size >= 16 else "F1"
            parts.append(f"/{font} {size:g} Tf")
            current_size = size
        parts.append(f"1 0 0 1 {x:g} {y:g} Tm")
        parts.append(_tj(text))
    parts.append("ET")
    return "\n".join(parts) + "\n"


def _wrap(text: str, width_chars: int) -> list[str]:
    words = text.split()
    lines, buf, n = [], [], 0
    for w in words:
        need = len(w) + (1 if buf else 0)
        if buf and n + need > width_chars:
            lines.append(" ".join(buf))
            buf, n = [w], len(w)
        else:
            buf.append(w)
            n += need
    if buf:
        lines.append(" ".join(buf))
    return lines


def build_pdf() -> bytes:
    header = "Journal of Sample Studies  Vol. 1"
    title = "A Two-Column Layout Test Paper"
    authors = "Alice Example and Bob Fixture"
    affiliation = "Dept. of Sample Layout, Example University"
    abstract_label = "Abstract"
    abstract = (
        "This unofficial example checks that a parser emits left-column text "
        "before right-column text and strips repeating headers."
    )
    left1 = [
        ("1. Introduction", 12),
        (
            "The left column introduces the reading-order problem. "
            "LEFT-UNIQUE-TOKEN belongs only here. Column mixing would put this "
            "sentence after a right-column heading.",
            10,
        ),
        ("2. Methods", 12),
        (
            "Methods were limited to layout fixtures. The sample size is n = 12 "
            "and the cutoff is 0.15 times page width.",
            10,
        ),
    ]
    right1 = [
        ("3. Results", 12),
        (
            "The right column reports an accuracy of 91.3% on the held-out layout "
            "fixture. RIGHT-UNIQUE-TOKEN belongs only here. This number must stay in Results. "
            "Accuracy is computed as Acc = n_c / n (1).",
            10,
        ),
        ("4. Conclusion", 12),
        (
            "A correct parser must not splice Introduction into Results. "
            "Header and footer lines must not enter the body.",
            10,
        ),
    ]
    caption = "Figure 1: A schematic that is not in the official cases."
    footnote = "1 The footnote must be tagged, not merged into Methods."
    left2 = [
        ("5. Discussion", 12),
        (
            "Discussion continues on the second page in the left column only. "
            "PAGE-TWO-LEFT-TOKEN marks this paragraph.",
            10,
        ),
    ]
    right2 = [
        ("References", 12),
        (
            "[1] Example, A. Two-column fixtures. J. Sample Stud. 1, 1-2.",
            10,
        ),
    ]

    def column_items(blocks: list[tuple[str, int]], x: float, y_start: float, width_chars: int) -> list[tuple[str, float, float, float]]:
        items = []
        y = y_start
        for text, size in blocks:
            leading = size + (6 if size >= 12 else 3)
            for line in _wrap(text, width_chars):
                items.append((line, x, y, float(size)))
                y -= leading
            y -= 8
        return items

    # Page 1
    p1 = []
    p1.append((header, 160, 760, 9.0))
    p1.append((title, 120, 730, 16.0))
    p1.append((authors, 170, 708, 11.0))
    p1.append((affiliation, 120, 692, 9.0))
    p1.append((abstract_label, 72, 672, 12.0))
    y = 656
    for line in _wrap(abstract, 88):
        p1.append((line, 72, y, 10.0))
        y -= 13
    col_top = y - 18
    p1.extend(column_items(left1, 54, col_top, 38))
    p1.extend(column_items(right1, 324, col_top, 38))
    p1.append((caption, 54, 90, 9.0))
    p1.append((footnote, 54, 70, 8.0))
    p1.append(("Page 1 of 2", 260, 36, 9.0))

    p2 = []
    p2.append((header, 160, 760, 9.0))
    p2.append(("Table 1: Layout fixture scores (example only).", 54, 720, 9.0))
    p2.append(("Split       Accuracy    n", 54, 704, 9.0))
    p2.append(("Held-out    91.3%       12", 54, 690, 9.0))
    p2.append(("Train       99.0%       48", 54, 676, 9.0))
    p2.extend(column_items(left2, 54, 650, 38))
    p2.extend(column_items(right2, 324, 650, 38))
    p2.append(("Page 2 of 2", 260, 36, 9.0))

    streams = [_page_stream(p1), _page_stream(p2)]

    objects: list[bytes] = []

    def add(obj: str | bytes) -> int:
        if isinstance(obj, str):
            obj = obj.encode("latin-1")
        objects.append(obj)
        return len(objects)

    add("<< /Type /Catalog /Pages 2 0 R >>")
    add("<< /Type /Pages /Kids [3 0 R 4 0 R] /Count 2 >>")
    # fonts
    # we'll add pages after fonts so numbers stay stable: 5,6 contents; 7,8 fonts
    # actually assign: 1 catalog, 2 pages, 3 page1, 4 page2, 5 content1, 6 content2, 7 F1, 8 F2
    add(
        "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        "/Contents 5 0 R /Resources << /Font << /F1 7 0 R /F2 8 0 R >> >> >>"
    )
    add(
        "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        "/Contents 6 0 R /Resources << /Font << /F1 7 0 R /F2 8 0 R >> >> >>"
    )
    for s in streams:
        payload = s.encode("latin-1")
        add(f"<< /Length {len(payload)} >>\nstream\n".encode("latin-1") + payload + b"endstream")
    add("<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>")
    add("<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>")

    # assemble
    out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = [0]
    for i, obj in enumerate(objects, 1):
        offsets.append(len(out))
        out.extend(f"{i} 0 obj\n".encode("ascii"))
        out.extend(obj)
        if not obj.endswith(b"\n"):
            out.extend(b"\n")
        out.extend(b"endobj\n")
    xref_pos = len(out)
    out.extend(f"xref\n0 {len(objects)+1}\n".encode("ascii"))
    out.extend(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        out.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    out.extend(
        f"trailer << /Size {len(objects)+1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("ascii")
    )
    return bytes(out)


def write_sample_pdf(path: Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(build_pdf())
    return path


if __name__ == "__main__":
    import sys
    dest = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("sample_two_column.pdf")
    write_sample_pdf(dest)
    print(f"wrote {dest} ({dest.stat().st_size} bytes)")
