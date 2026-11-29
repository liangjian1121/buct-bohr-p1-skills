#!/usr/bin/env python3
"""Extract text and bibliography entries from copied case materials.

Reads actual files. Does not invent paper text, metadata, or missing PDFs.
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from common import (  # noqa: E402
    first_heading,
    load_json,
    parse_bib_entries,
    split_markdown_units,
    write_json,
    write_text,
)

TEXT_EXT = {".md", ".txt", ".tex", ".bib", ".ris", ".enw", ".nbib", ".csv", ".html", ".htm", ".rtf", ".paragraph", ".yaml", ".yml"}


def run_cmd(cmd: list[str], timeout: int = 60) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=False)


def extract_pdf(path: Path) -> dict[str, Any]:
    rec: dict[str, Any] = {"kind": "pdf", "text": "", "pages": 0, "errors": []}
    if not shutil.which("pdftotext"):
        rec["errors"].append("pdftotext is not available; cannot extract a text layer")
        return rec
    try:
        proc = run_cmd(["pdftotext", "-enc", "UTF-8", str(path), "-"], timeout=90)
    except subprocess.TimeoutExpired:
        rec["errors"].append("pdftotext timed out")
        return rec
    if proc.returncode != 0 and not (proc.stdout or "").strip():
        rec["errors"].append((proc.stderr or "pdftotext failed").strip()[:400])
        return rec
    rec["text"] = proc.stdout or ""
    if shutil.which("pdfinfo"):
        try:
            info = run_cmd(["pdfinfo", str(path)], timeout=20)
            m = re.search(r"Pages:\s+(\d+)", info.stdout or "")
            if m:
                rec["pages"] = int(m.group(1))
        except (subprocess.TimeoutExpired, ValueError):
            pass
    if not rec["text"].strip():
        rec["errors"].append("PDF text layer is empty; OCR was not assumed to have succeeded")
    return rec


def extract_docx_stdlib(path: Path) -> dict[str, Any]:
    rec: dict[str, Any] = {"kind": "docx", "text": "", "errors": []}
    try:
        with zipfile.ZipFile(path) as zf:
            if "word/document.xml" not in zf.namelist():
                rec["errors"].append("docx has no word/document.xml")
                return rec
            root = ET.fromstring(zf.read("word/document.xml"))
    except (zipfile.BadZipFile, ET.ParseError, OSError) as exc:
        rec["errors"].append(f"failed to read docx: {exc}")
        return rec
    ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    lines: list[str] = []
    for p in root.iter("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}p"):
        texts = [t.text or "" for t in p.iter("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}t")]
        line = "".join(texts).strip()
        if line:
            lines.append(line)
    rec["text"] = "\n".join(lines)
    if not rec["text"]:
        rec["errors"].append("docx contained no readable paragraphs")
    # ns kept only to document the tag we iterate; silence unused if needed
    _ = ns
    return rec


def extract_json_text(path: Path) -> dict[str, Any]:
    rec: dict[str, Any] = {"kind": "json", "text": "", "data": None, "errors": []}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        rec["errors"].append(f"json is not readable: {exc}")
        return rec
    rec["data"] = data
    rec["text"] = json.dumps(data, ensure_ascii=False, indent=2)
    return rec


def extract_text_file(path: Path) -> dict[str, Any]:
    rec: dict[str, Any] = {"kind": path.suffix.lower().lstrip(".") or "text", "text": "", "errors": []}
    try:
        rec["text"] = path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        rec["text"] = path.read_text(encoding="utf-8", errors="replace")
        rec["errors"].append("decoded with replacement characters")
    except OSError as exc:
        rec["errors"].append(str(exc))
    return rec


def extract_one(path: Path) -> dict[str, Any]:
    suf = path.suffix.lower()
    if suf == ".pdf":
        rec = extract_pdf(path)
    elif suf == ".docx":
        rec = extract_docx_stdlib(path)
    elif suf == ".json":
        rec = extract_json_text(path)
    elif suf in TEXT_EXT or suf == "":
        rec = extract_text_file(path)
    else:
        rec = {"kind": suf.lstrip(".") or "binary", "text": "", "errors": [f"no text extractor for {suf or 'unknown type'}"]}
    rec["path"] = str(path)
    rec["name"] = path.name
    rec["title_guess"] = first_heading(rec.get("text") or "")
    rec["bib_entries"] = parse_bib_entries(rec.get("text") or "", str(path)) if suf in {".bib", ".tex", ".md", ".txt"} or "bib" in path.name.lower() else []
    if suf == ".bib" and not rec["bib_entries"] and rec.get("text", "").strip():
        rec["errors"] = list(rec.get("errors") or []) + ["bib file did not parse into entries; kept raw text only"]
    return rec


def main() -> int:
    parser = argparse.ArgumentParser(description="Extract text from copied case materials.")
    parser.add_argument("--work-dir", default="/app/work")
    parser.add_argument("--summary", default="")
    parser.add_argument("--out", default="")
    args = parser.parse_args()

    work_dir = Path(args.work_dir)
    summary_path = Path(args.summary) if args.summary else work_dir / "case_summary.json"
    out_path = Path(args.out) if args.out else work_dir / "documents.json"
    summary = load_json(summary_path, optional=True)
    files = summary.get("files") if isinstance(summary, dict) else None
    if not files:
        copy_root = work_dir / "input_copy"
        files = []
        if copy_root.is_dir():
            for p in sorted(copy_root.rglob("*")):
                if p.is_file():
                    files.append({"path": str(p), "rel": str(p.relative_to(copy_root)), "role": "document"})

    documents: list[dict[str, Any]] = []
    for meta in files:
        path = Path(meta.get("path") or "")
        if not path.is_file():
            documents.append({"path": str(path), "rel": meta.get("rel"), "role": meta.get("role"), "errors": ["file missing after copy"], "text": ""})
            continue
        rec = extract_one(path)
        rec["rel"] = meta.get("rel") or path.name
        rec["role"] = meta.get("role") or "document"
        text = rec.get("text") or ""
        suf = path.suffix.lower()
        should_split = (
            rec["role"] in {"prior_source", "document", "this_work"}
            and suf in {".md", ".txt", ".markdown"}
            and rec["rel"] not in {"case.json", "task.md"}
        )
        if should_split:
            units = split_markdown_units(text, rec["rel"])
            if len(units) > 1:
                for unit in units:
                    child = dict(rec)
                    child["text"] = unit["text"]
                    child["rel"] = unit["rel"]
                    child["title_guess"] = unit.get("title") or first_heading(unit["text"])
                    child["parent_rel"] = rec["rel"]
                    child["bib_entries"] = []
                    documents.append(child)
                # Keep bib entries on a stub so they are not lost.
                if rec.get("bib_entries"):
                    stub = dict(rec)
                    stub["text"] = ""
                    stub["role"] = "bibliography"
                    stub["title_guess"] = rec.get("title_guess") or rec["rel"]
                    documents.append(stub)
                continue
        documents.append(rec)

    payload = {
        "case_id": (summary or {}).get("case_id") or "",
        "documents": documents,
        "n_documents": len(documents),
        "n_with_text": sum(1 for d in documents if (d.get("text") or "").strip()),
        "n_bib_entries": sum(len(d.get("bib_entries") or []) for d in documents),
    }
    write_json(out_path, payload)
    # Also dump plain text siblings for the Agent to read quickly.
    dump_dir = work_dir / "extracted"
    for i, d in enumerate(documents, 1):
        if (d.get("text") or "").strip():
            write_text(dump_dir / f"{i:02d}-{(d.get('rel') or d.get('name') or 'doc').replace('/', '_')}.txt", d["text"])
    print(f"wrote {out_path} documents={payload['n_documents']} with_text={payload['n_with_text']} bib={payload['n_bib_entries']}")
    for d in documents:
        for err in d.get("errors") or []:
            print(f"warning: {d.get('rel')}: {err}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
