#!/usr/bin/env python3
"""Locate source documents in the work directory and extract layout spans.

PDFs are parsed with the best available backend. Text-like files are read as
plain text (no fake glyph boxes). Unreadable parts are marked, never guessed.
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from common import load_json, normalize_space, write_json  # noqa: E402
from pdf_backends import extract_tables_pdfplumber, extract_with_backends, find_resources_yaml, try_official_tools  # noqa: E402

TEXT_EXT = {".md", ".txt", ".tex", ".html", ".htm", ".rtf", ".csv"}
DOC_EXT = TEXT_EXT | {".pdf", ".docx", ".doc"}
SKIP_NAMES = {"case.json", "task.md", "case_summary.json", "document.json", "layout.json"}


def iter_candidates(work_dir: Path, summary: dict[str, Any]) -> list[Path]:
    found: list[Path] = []
    seen: set[Path] = set()

    def add(path: Path) -> None:
        try:
            path = path.resolve()
        except OSError:
            return
        if not path.is_file() or path in seen:
            return
        if path.name.lower() in SKIP_NAMES:
            return
        seen.add(path)
        found.append(path)

    for raw in summary.get("paper_candidates") or []:
        add(Path(raw))
    if work_dir.is_dir():
        for p in sorted(work_dir.rglob("*")):
            if p.is_file() and p.suffix.lower() in DOC_EXT:
                add(p)
    # Prefer PDFs first, then docx, then text
    rank = {".pdf": 0, ".docx": 1, ".doc": 2}
    found.sort(key=lambda p: (rank.get(p.suffix.lower(), 9), len(p.parts), p.name.lower()))
    return found


def extract_text_file(path: Path) -> dict[str, Any]:
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        text = path.read_text(encoding="latin-1", errors="replace")
    lines = text.splitlines()
    spans = []
    y = 0.0
    for line in lines:
        if not line.strip():
            y += 16
            continue
        # Synthetic line boxes, clearly marked as not from a PDF text layer
        spans.append({
            "text": line.rstrip(),
            "x0": 72.0,
            "y0": y,
            "x1": 72.0 + max(len(line), 1) * 7.0,
            "y1": y + 12.0,
            "font": "",
            "size": 12.0,
            "readable": True,
            "position_estimated": True,
        })
        y += 16
    page = {
        "page": 1,
        "page_width": 612.0,
        "page_height": max(y + 72.0, 792.0),
        "y_origin": "top",
        "spans": spans,
        "image_regions": [],
        "unreadable": [],
    }
    empty = len(re.findall(r"[A-Za-z\u4e00-\u9fff]", text)) < 40
    return {
        "backend": "plaintext",
        "path": str(path),
        "pages": [] if empty else [page],
        "warnings": [
            "source is a text file, not a PDF; line boxes are synthetic and column detection may be weak"
        ],
        "errors": ["no extractable text"] if empty else [],
        "flags": {
            "encrypted": False,
            "empty": empty,
            "likely_scan": False,
            "has_image_regions": False,
            "positions_estimated": True,
            "page_count": 0 if empty else 1,
        },
        "full_text": text,
    }


def extract_docx(path: Path) -> dict[str, Any]:
    rec: dict[str, Any] = {
        "backend": "docx",
        "path": str(path),
        "pages": [],
        "warnings": [],
        "errors": [],
        "flags": {"encrypted": False, "empty": True, "likely_scan": False, "has_image_regions": False},
    }
    try:
        import docx  # type: ignore
    except Exception:
        rec["errors"].append("python-docx is not installed; the .docx file was not parsed")
        rec["warnings"].append("do not invent document text; leave the file for manual review")
        return rec
    try:
        document = docx.Document(str(path))
    except Exception as exc:
        rec["errors"].append(f"docx open failed: {exc}")
        return rec
    texts = [p.text for p in document.paragraphs if p.text and p.text.strip()]
    if not texts:
        rec["errors"].append("docx contained no paragraph text")
        return rec
    # Represent as a text page; page breaks are not reliably available
    y = 0.0
    spans = []
    for line in texts:
        spans.append({
            "text": line.strip(),
            "x0": 72.0,
            "y0": y,
            "x1": 72.0 + min(len(line), 80) * 7.0,
            "y1": y + 14.0,
            "font": "",
            "size": 12.0,
            "readable": True,
            "position_estimated": True,
        })
        y += 22
    rec["pages"] = [{
        "page": 1,
        "page_width": 612.0,
        "page_height": max(y + 72.0, 792.0),
        "y_origin": "top",
        "spans": spans,
        "image_regions": [],
        "unreadable": [],
    }]
    rec["flags"]["empty"] = False
    rec["flags"]["page_count"] = 1
    rec["flags"]["positions_estimated"] = True
    rec["warnings"].append("docx paragraphs were extracted; page and column boxes are estimated, not from a PDF layout")
    rec["full_text"] = "\n\n".join(texts)
    return rec


def extract_one(path: Path) -> dict[str, Any]:
    suf = path.suffix.lower()
    if suf == ".pdf":
        rec = extract_with_backends(path)
        try:
            tables = extract_tables_pdfplumber(path)
        except Exception as exc:  # noqa: BLE001
            rec.setdefault("warnings", []).append(
                f"pdfplumber table extraction was skipped: {type(exc).__name__}: {exc}"
            )
            tables = []
        if tables:
            rec["tables"] = tables
            rec.setdefault("warnings", []).append(
                f"attached {len(tables)} pdfplumber table(s) as structure; cell text is literal"
            )
        return rec
    if suf == ".docx":
        return extract_docx(path)
    if suf == ".doc":
        rec = extract_text_file(path)
        rec["kind"] = "doc"
        rec["errors"].append("legacy .doc is not parsed natively; if the bytes are unreadable, do not invent text")
        return rec
    rec = extract_text_file(path)
    rec["kind"] = "text"
    return rec


def maybe_note_ocr(rec: dict[str, Any], tools: dict[str, str]) -> None:
    if not rec.get("flags", {}).get("likely_scan") and not rec.get("flags", {}).get("empty"):
        return
    if rec.get("flags", {}).get("encrypted"):
        return
    if tools.get("ocr_tool") or tools.get("tesseract"):
        rec.setdefault("warnings", []).append(
            "text layer is thin or missing. An OCR tool appears to be installed; the agent may run it on page images. "
            "This Skill does not invent OCR text when the tool is not actually run."
        )
    else:
        rec.setdefault("warnings", []).append(
            "text layer is thin or missing and no OCR tool was found. Pages are marked unreadable rather than guessed."
        )


def main() -> int:
    parser = argparse.ArgumentParser(description="Extract document spans into work/document.json")
    parser.add_argument("--work-dir", default="/app/work")
    parser.add_argument("--input-dir", default="/input")
    parser.add_argument("--out", default="")
    args = parser.parse_args()
    work_dir = Path(args.work_dir)
    out_path = Path(args.out) if args.out else work_dir / "document.json"
    summary = load_json(work_dir / "case_summary.json", optional=True)
    candidates = iter_candidates(work_dir, summary if isinstance(summary, dict) else {})
    tools = try_official_tools()
    res_yaml = find_resources_yaml(Path(args.input_dir), work_dir)
    docs = [extract_one(p) for p in candidates]
    for rec in docs:
        maybe_note_ocr(rec, tools)
        rec.setdefault("kind", Path(rec.get("path") or "").suffix.lower().lstrip(".") or "unknown")
    usable = [d for d in docs if not d.get("flags", {}).get("empty")]
    # Prefer a non-empty PDF over a text sidecar
    primary = None
    if usable:
        def score(d: dict[str, Any]) -> tuple[int, int]:
            is_pdf = 1 if str(d.get("path") or "").lower().endswith(".pdf") else 0
            chars = sum(
                len((s.get("text") or "").strip())
                for p in (d.get("pages") or [])
                for s in (p.get("spans") or [])
            )
            return (is_pdf, chars)
        primary = max(usable, key=score)
    payload = {
        "documents": docs,
        "primary": primary["path"] if primary else "",
        "tools_found": tools,
        "resources_yaml": str(res_yaml) if res_yaml else None,
        "status": "ok" if primary else ("partial" if docs else "failed"),
        "warnings": [] if docs else ["no paper-like files found in the work directory"],
        "errors": [] if docs else ["no source document was copied into the work directory"],
        "note": "Official hidden cases are not bundled here. Only files present in the runtime input were read.",
    }
    write_json(out_path, payload)
    print(f"extracted {len(docs)} document(s); primary={payload['primary'] or 'NONE'}; backend={(primary or {}).get('backend')}")
    print(f"wrote {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
