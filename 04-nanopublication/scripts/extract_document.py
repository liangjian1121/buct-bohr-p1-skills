#!/usr/bin/env python3
"""Extract text from papers found in the work directory.

Reads actual files. Does not invent text. Flags encrypted, empty, likely-scan,
very long, and non-text inputs so the agent can take over honestly.
"""
from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

try:
    SCRIPT_DIR = Path(__file__).resolve().parent
except (NameError, TypeError, OSError):
    SCRIPT_DIR = Path.cwd()
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

_COMMON_IMPORT_ERROR = None
try:
    from common import language_hint, load_json, normalize_space, write_json  # noqa: E402
except Exception as _imp_exc:  # noqa: BLE001
    _COMMON_IMPORT_ERROR = _imp_exc

TEXT_EXT = {".md", ".txt", ".tex", ".html", ".htm", ".rtf", ".csv", ".ttl"}
XML_EXT = {".xml", ".nxml", ".jats", ".xhtml"}
DOC_EXT = TEXT_EXT | XML_EXT | {".pdf", ".docx", ".doc"}
SKIP_NAMES = {
    "case.json", "task.md", "case_summary.json", "document.json",
    "units.json", "assertions.json", "assertions.overrides.json",
    "source_metadata.json", "quality_report.json", "result.json",
    "result.draft.json",
}


def run_cmd(argv: list[str], timeout: int = 60) -> subprocess.CompletedProcess:
    return subprocess.run(argv, capture_output=True, timeout=timeout)


HEADER_LINE_RE = re.compile(r"^[A-Za-z][A-Za-z0-9 /._-]{0,24}:\s+\S")


def _split_chunks(text: str) -> list[str]:
    """Split on blank lines; also isolate labeled header lines (Title:, DOI:, ...)."""
    blocks = re.split(r"\n\s*\n", text or "")
    chunks: list[str] = []
    for block in blocks:
        lines = block.split("\n")
        headerish = sum(1 for ln in lines if HEADER_LINE_RE.match(ln.strip()))
        if headerish >= 2 or (headerish and len(lines) > 1):
            buf: list[str] = []
            def flush():
                if buf:
                    chunks.append("\n".join(buf))
                    buf.clear()
            for ln in lines:
                if HEADER_LINE_RE.match(ln.strip()):
                    flush()
                    chunks.append(ln)
                else:
                    buf.append(ln)
            flush()
        else:
            chunks.append(block)
    return chunks


def paragraphs_from_text(text: str, page: int | None, start_id: int = 1) -> list[dict[str, Any]]:
    chunks = _split_chunks(text or "")
    out = []
    pid = start_id
    source = text or ""
    cursor = 0
    for chunk in chunks:
        cleaned = normalize_space(chunk.replace("\n", " "))
        if not cleaned:
            continue
        local = source.find(chunk.strip("\n"), cursor)
        if local < 0:
            local = source.find(cleaned, cursor)
        if local < 0:
            local = cursor
        out.append({
            "para_id": f"p{page or 1}.{pid}",
            "page": page,
            "text": cleaned,
            "offset": local,
        })
        pid += 1
        cursor = max(cursor, local) + max(len(chunk.strip("\n")), 1)
    return out


def pdf_page_count(path: Path) -> int | None:
    if not shutil.which("pdfinfo"):
        return None
    try:
        proc = run_cmd(["pdfinfo", str(path)], timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return None
    m = re.search(r"Pages:\s+(\d+)", proc.stdout.decode("utf-8", "replace"))
    return int(m.group(1)) if m else None


def pdf_meta(path: Path) -> dict[str, str]:
    meta: dict[str, str] = {}
    if not shutil.which("pdfinfo"):
        return meta
    try:
        proc = run_cmd(["pdfinfo", str(path)], timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return meta
    text = proc.stdout.decode("utf-8", "replace")
    for line in text.splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            k, v = k.strip().lower(), v.strip()
            if k in {"title", "author", "authors", "creator", "producer", "subject", "keywords"} and v:
                meta[k] = v
    return meta


def pdftotext_page(path: Path, page: int, layout: bool) -> tuple[str, str]:
    if not shutil.which("pdftotext"):
        return "", "pdftotext not found"
    cmd = ["pdftotext", "-f", str(page), "-l", str(page), "-enc", "UTF-8"]
    if layout:
        cmd.append("-layout")
    cmd.extend([str(path), "-"])
    try:
        proc = run_cmd(cmd, timeout=60)
    except subprocess.TimeoutExpired:
        return "", f"pdftotext timed out on page {page}"
    except OSError as exc:
        return "", str(exc)
    err = proc.stderr.decode("utf-8", "replace")
    out = proc.stdout.decode("utf-8", "replace")
    return out, err


def extract_pdf(path: Path) -> dict[str, Any]:
    rec: dict[str, Any] = {
        "path": str(path),
        "filename": path.name,
        "kind": "pdf",
        "pages": [],
        "warnings": [],
        "errors": [],
        "pdf_meta": pdf_meta(path),
        "flags": {
            "encrypted": False,
            "likely_scan": False,
            "empty": False,
            "permission_limited": False,
            "very_long": False,
            "language_hint": "unknown",
            "page_count": 0,
            "ocr_attempted": False,
        },
    }
    if not shutil.which("pdftotext"):
        rec["errors"].append("pdftotext is not available; cannot extract a text layer")
        rec["flags"]["empty"] = True
        rec["full_text"] = ""
        return rec

    probe_text, probe_err = pdftotext_page(path, 1, layout=False)
    if re.search(r"password|encrypt|owner|permission", probe_err, re.I):
        rec["flags"]["encrypted"] = True
        rec["flags"]["permission_limited"] = True
        rec["errors"].append(probe_err.strip() or "PDF appears encrypted or permission-limited")
        rec["full_text"] = ""
        rec["flags"]["empty"] = True
        return rec

    n = pdf_page_count(path) or 0
    if n <= 0:
        # Try a generous range if pdfinfo is missing.
        n = 50
        rec["warnings"].append("pdfinfo did not report a page count; probed up to 50 pages")
    rec["flags"]["page_count"] = n
    pages = []
    empty_pages = 0
    texts = []
    for i in range(1, n + 1):
        text, err = pdftotext_page(path, i, layout=True)
        if not text.strip():
            text, err2 = pdftotext_page(path, i, layout=False)
            err = err or err2
        if not text.strip() and i > 20 and n == 50:
            break
        if not text.strip():
            empty_pages += 1
        pages.append({
            "page": i,
            "text": text,
            "paragraphs": paragraphs_from_text(text, i),
            "char_count": len(text.strip()),
        })
        texts.append(text)
        if err and "password" in err.lower():
            rec["flags"]["encrypted"] = True
            rec["errors"].append(err.strip())
            break
    full = "\n\n".join(t for t in texts if t)
    rec["pages"] = pages
    rec["full_text"] = full
    rec["flags"]["language_hint"] = language_hint(full)
    rec["flags"]["empty"] = not bool(full.strip())
    rec["flags"]["very_long"] = len(full) > 200_000 or len(pages) > 80
    if rec["flags"]["empty"] or (pages and empty_pages / max(len(pages), 1) >= 0.6 and len(full.strip()) < 200):
        rec["flags"]["likely_scan"] = True
        rec["warnings"].append(
            "PDF has little or no text layer and may be a scan. Do not invent body text. "
            "If a platform OCR tool is available, use it and record that the text came from OCR."
        )
    if rec["flags"]["very_long"]:
        rec["warnings"].append("Document is very long; process incrementally and save partial results early.")
    return rec



def _localname(tag: str) -> str:
    return tag.split("}", 1)[-1] if "}" in tag else (tag or "")


def read_text_bytes(path: Path) -> tuple[str, str]:
    data = path.read_bytes()
    for enc in ("utf-8-sig", "utf-8", "gb18030", "latin-1"):
        try:
            text = data.decode(enc)
            note = "" if enc in {"utf-8", "utf-8-sig"} else f"Decoded {path.name} as {enc}."
            return text, note
        except UnicodeDecodeError:
            continue
    text = data.decode("utf-8", errors="replace")
    return text, f"File {path.name} was not valid UTF-8; invalid bytes were replaced."


def _looks_like_html(text: str) -> bool:
    head = (text or "").lstrip()[:400].lower()
    return head.startswith("<!doctype html") or head.startswith("<html")


def _looks_like_pdf(path: Path) -> bool:
    try:
        return path.read_bytes()[:5] == b"%PDF-"
    except OSError:
        return False


def _looks_like_xml_or_jats(path: Path) -> bool:
    try:
        head = path.read_bytes()[:400].lstrip().lower()
    except OSError:
        return False
    return (
        head.startswith(b"<?xml")
        or head.startswith(b"<article")
        or head.startswith(b"<!doctype article")
        or b"<article " in head[:200]
    )


def _iter_xml_elements(root: ET.Element):
    yield root
    for child in list(root):
        yield from _iter_xml_elements(child)


def _element_text(node: ET.Element) -> str:
    return normalize_space("".join(node.itertext()))


def extract_xml_document(path: Path) -> dict[str, Any]:
    """Extract JATS / generic XML at runtime. Never writes .xml into the Skill tree."""
    rec: dict[str, Any] = {
        "path": str(path),
        "filename": path.name,
        "kind": "xml",
        "pages": [],
        "warnings": [],
        "errors": [],
        "pdf_meta": {},
        "flags": {
            "encrypted": False,
            "likely_scan": False,
            "empty": False,
            "permission_limited": False,
            "very_long": False,
            "language_hint": "unknown",
            "page_count": 1,
            "ocr_attempted": False,
        },
    }
    raw_text = ""
    try:
        raw_text, enc_note = read_text_bytes(path)
        if enc_note:
            rec["warnings"].append(enc_note)
        root = ET.fromstring(raw_text)
    except ET.ParseError as exc:
        rec["warnings"].append(f"XML/JATS parse failed ({exc}); falling back to tag-stripped text.")
        rec["full_text"] = strip_html(raw_text)
        rec["pages"] = [{
            "page": 1,
            "text": rec["full_text"],
            "paragraphs": paragraphs_from_text(rec["full_text"], 1),
            "char_count": len(rec["full_text"]),
        }]
        rec["flags"]["empty"] = not bool(rec["full_text"].strip())
        rec["flags"]["language_hint"] = language_hint(rec["full_text"])
        return rec
    except Exception as exc:  # noqa: BLE001
        rec["errors"].append(f"cannot read XML/JATS: {exc}")
        rec["full_text"] = ""
        rec["flags"]["empty"] = True
        return rec

    titles: list[str] = []
    abstracts: list[str] = []
    paras: list[dict[str, Any]] = []
    authors: list[str] = []
    years: list[str] = []
    doi = ""
    pid = 1
    seen_para: set[str] = set()
    for node in _iter_xml_elements(root):
        name = _localname(node.tag).lower()
        if name == "article-title":
            tx = _element_text(node)
            if tx and tx not in titles:
                titles.append(tx)
        elif name == "abstract":
            tx = _element_text(node)
            if tx:
                abstracts.append(tx)
        elif name == "contrib":
            given = family = ""
            for child in _iter_xml_elements(node):
                cn = _localname(child.tag).lower()
                if cn in {"given-names", "givenname"}:
                    given = _element_text(child)
                elif cn == "surname":
                    family = _element_text(child)
            who = normalize_space(f"{given} {family}")
            if who and who not in authors:
                authors.append(who)
        elif name == "year":
            y = _element_text(node)
            if y and y not in years:
                years.append(y)
        elif name == "article-id":
            pubid = (node.attrib.get("pub-id-type") or "").lower()
            val = _element_text(node)
            if val and (pubid == "doi" or val.startswith("10.")):
                doi = val
        elif name in {"p", "paragraph"}:
            tx = _element_text(node)
            if tx and tx not in seen_para:
                seen_para.add(tx)
                attr_id = node.attrib.get("id") or f"p{pid}"
                paras.append({"para_id": str(attr_id), "page": 1, "text": tx, "offset": 0})
                pid += 1
        elif name == "title":
            # section titles; skip the article-title already captured
            tx = _element_text(node)
            if tx and tx not in titles and tx not in seen_para:
                seen_para.add(tx)
                paras.append({"para_id": f"sec{pid}", "page": 1, "text": tx, "offset": 0})
                pid += 1

    parts: list[str] = []
    if titles:
        parts.append("Title: " + titles[0])
    if authors:
        parts.append("Authors: " + "; ".join(authors))
    if years:
        parts.append("Year: " + years[0])
    if doi:
        parts.append("DOI: " + doi)
    if abstracts:
        parts.append("Abstract\n\n" + "\n\n".join(abstracts))
    body = "\n\n".join(item["text"] for item in paras)
    if body:
        parts.append(body)
    full = "\n\n".join(parts)
    if not full.strip():
        full = strip_html(ET.tostring(root, encoding="unicode"))
        paras = paragraphs_from_text(full, 1)
        rec["warnings"].append("XML had no JATS paragraph tags; used flattened text.")
    rec["kind"] = "jats" if (titles or abstracts or "article" in _localname(root.tag).lower()) else "xml"
    rec["full_text"] = full
    rec["pages"] = [{
        "page": 1,
        "text": full,
        "paragraphs": paras if paras else paragraphs_from_text(full, 1),
        "char_count": len(full),
    }]
    if titles:
        rec["pdf_meta"]["title"] = titles[0]
    if authors:
        rec["pdf_meta"]["author"] = "; ".join(authors)
    if years:
        rec["pdf_meta"]["year"] = years[0]
    if doi:
        rec["pdf_meta"]["doi"] = doi
    rec["flags"]["language_hint"] = language_hint(full)
    rec["flags"]["empty"] = not bool(full.strip())
    rec["flags"]["very_long"] = len(full) > 200_000
    rec["jats_meta"] = {
        "title": titles[0] if titles else "",
        "authors": authors,
        "year": years[0] if years else "",
        "doi": doi,
    }
    return rec


def strip_html(text: str) -> str:
    text = re.sub(r"(?is)<(script|style).*?>.*?</\1>", " ", text)
    text = re.sub(r"(?is)<br\s*/?>", "\n", text)
    text = re.sub(r"(?is)</p>", "\n\n", text)
    text = re.sub(r"(?is)<[^>]+>", " ", text)
    text = re.sub(r"&nbsp;", " ", text)
    text = re.sub(r"&amp;", "&", text)
    text = re.sub(r"&lt;", "<", text)
    text = re.sub(r"&gt;", ">", text)
    return text


def extract_docx(path: Path) -> dict[str, Any]:
    rec: dict[str, Any] = {
        "path": str(path),
        "filename": path.name,
        "kind": "docx",
        "pages": [],
        "warnings": ["DOCX has no reliable native page numbers; locations use paragraph ids only."],
        "errors": [],
        "pdf_meta": {},
        "flags": {
            "encrypted": False,
            "likely_scan": False,
            "empty": False,
            "permission_limited": False,
            "very_long": False,
            "language_hint": "unknown",
            "page_count": 1,
            "ocr_attempted": False,
        },
    }
    try:
        with zipfile.ZipFile(path) as zf:
            xml = zf.read("word/document.xml")
    except (OSError, KeyError, zipfile.BadZipFile) as exc:
        rec["errors"].append(f"cannot read docx: {exc}")
        rec["full_text"] = ""
        rec["flags"]["empty"] = True
        return rec
    # Parse without writing any .xml file into the Skill tree.
    try:
        root = ET.fromstring(xml)
    except ET.ParseError as exc:
        rec["errors"].append(f"docx XML could not be parsed: {exc}")
        rec["full_text"] = ""
        rec["flags"]["empty"] = True
        return rec
    ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    paras = []
    for node in root.findall(".//w:p", ns):
        texts = [t.text or "" for t in node.findall(".//w:t", ns)]
        line = normalize_space("".join(texts))
        if line:
            paras.append(line)
    full = "\n\n".join(paras)
    rec["full_text"] = full
    rec["pages"] = [{
        "page": None,
        "text": full,
        "paragraphs": paragraphs_from_text(full, None),
        "char_count": len(full),
    }]
    rec["flags"]["language_hint"] = language_hint(full)
    rec["flags"]["empty"] = not bool(full.strip())
    rec["flags"]["very_long"] = len(full) > 200_000
    return rec


def extract_text_file(path: Path) -> dict[str, Any]:
    rec: dict[str, Any] = {
        "path": str(path),
        "filename": path.name,
        "kind": path.suffix.lower().lstrip(".") or "text",
        "pages": [],
        "warnings": [],
        "errors": [],
        "pdf_meta": {},
        "flags": {
            "encrypted": False,
            "likely_scan": False,
            "empty": False,
            "permission_limited": False,
            "very_long": False,
            "language_hint": "unknown",
            "page_count": 1,
            "ocr_attempted": False,
        },
    }
    raw, enc_note = read_text_bytes(path)
    if enc_note:
        rec["warnings"].append(enc_note)
    if path.suffix.lower() in {".html", ".htm"} or _looks_like_html(raw):
        raw = strip_html(raw)
    rec["full_text"] = raw
    rec["pages"] = [{
        "page": 1,
        "text": raw,
        "paragraphs": paragraphs_from_text(raw, 1),
        "char_count": len(raw),
    }]
    rec["flags"]["language_hint"] = language_hint(raw)
    rec["flags"]["empty"] = not bool(raw.strip())
    rec["flags"]["very_long"] = len(raw) > 200_000
    if rec["flags"]["empty"]:
        rec["warnings"].append("Text file is empty.")
    return rec


def extract_file(path: Path) -> dict[str, Any]:
    try:
        suffix = path.suffix.lower()
        if suffix == ".pdf" or _looks_like_pdf(path):
            return extract_pdf(path)
        if suffix == ".docx":
            return extract_docx(path)
        if suffix in XML_EXT or _looks_like_xml_or_jats(path):
            return extract_xml_document(path)
        if suffix == ".doc":
            rec = extract_text_file(path)
            rec["kind"] = "doc"
            rec["warnings"].append("Legacy .doc is not parsed as binary Word; if this is not plain text, mark it unreadable.")
            return rec
        return extract_text_file(path)
    except Exception as exc:  # noqa: BLE001
        return {
            "path": str(path),
            "filename": path.name,
            "kind": "unreadable",
            "pages": [],
            "full_text": "",
            "warnings": [],
            "errors": [f"{type(exc).__name__} while extracting {path.name}: {exc}"],
            "pdf_meta": {},
            "flags": {"empty": True, "likely_scan": False, "encrypted": False, "page_count": 0},
        }


def choose_materials(work_dir: Path, summary: dict[str, Any]) -> list[Path]:
    names = list(summary.get("material_files") or [])
    found = []
    seen = set()
    for name in names:
        candidates = [work_dir / name, work_dir / Path(name).name]
        for p in candidates:
            try:
                if p.is_file() and p.name.lower() not in SKIP_NAMES:
                    key = str(p.resolve())
                    if key not in seen:
                        seen.add(key)
                        found.append(p)
                    break
            except OSError:
                continue
    if found:
        return found
    # Fallback: any document-like file in the work dir, including one subdirectory level+.
    try:
        iterator = work_dir.rglob("*")
    except OSError:
        iterator = []
    for p in sorted(iterator):
        try:
            if p.is_file() and p.suffix.lower() in DOC_EXT and p.name.lower() not in SKIP_NAMES and not p.name.startswith("."):
                found.append(p)
        except OSError:
            continue
    return found


def main() -> int:
    parser = argparse.ArgumentParser(description="Extract source text from work-dir materials.")
    parser.add_argument("--work-dir", default="/app/work")
    args = parser.parse_args()
    work_dir = Path(args.work_dir)
    summary = load_json(work_dir / "case_summary.json", optional=True)
    materials = choose_materials(work_dir, summary if isinstance(summary, dict) else {})
    documents = []
    if not materials:
        documents.append({
            "path": "",
            "filename": "",
            "kind": "missing",
            "pages": [],
            "full_text": "",
            "warnings": [],
            "errors": ["No source document was found in the work directory."],
            "pdf_meta": {},
            "flags": {"empty": True, "likely_scan": False, "encrypted": False, "page_count": 0},
        })
    for path in materials:
        documents.append(extract_file(path))
    payload = {
        "documents": documents,
        "document_count": len(documents),
        "readable": any(not d.get("flags", {}).get("empty") and (d.get("full_text") or "").strip() for d in documents),
    }
    write_json(work_dir / "document.json", payload)
    print(f"wrote {work_dir / 'document.json'} ({len(documents)} document(s))")
    return 0

def safe_main() -> int:
    """Catch unexpected exceptions so they never escape as a bare runtime crash.

    Intermediate pipeline steps still return a real exit code. Only run_pipeline.py
    converts an existing result.json into process exit 0.
    """
    try:
        return int(main() or 0)
    except SystemExit as exc:
        if exc.code is None:
            return 0
        return exc.code if isinstance(exc.code, int) else 1
    except Exception:
        import traceback
        traceback.print_exc()
        return 1


if __name__ == "__main__":
    try:
        raise SystemExit(safe_main())
    except SystemExit:
        raise
    except Exception:
        import traceback
        traceback.print_exc()
        raise SystemExit(1)
