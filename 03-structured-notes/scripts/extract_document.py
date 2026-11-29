#!/usr/bin/env python3
"""Extract text from papers found in the work directory.

Reads actual files. Does not invent text. Flags encrypted, empty, likely-scan,
two-column, very long, and non-text inputs so the agent can take over honestly.
When layout text looks two-column, reorder left then right instead of leaving
row-wise interleaving in place.
"""
from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from common import load_json, normalize_space, write_json  # noqa: E402
from layout_text import (  # noqa: E402
    detect_running_lines,
    find_captions,
    isolate_heading_lines,
    reorder_layout_page,
    strip_running_lines,
)

TEXT_EXT = {".md", ".txt", ".tex", ".html", ".htm", ".rtf", ".csv"}
DOC_EXT = TEXT_EXT | {".pdf", ".docx", ".doc"}
SKIP_NAMES = {"case.json", "task.md", "case_summary.json", "document.json", "questions.json"}
CJK_RE = re.compile(r"[一-鿿]")
LATIN_RE = re.compile(r"[A-Za-z]")


def language_hint(text: str) -> str:
    cjk = len(CJK_RE.findall(text or ""))
    latin = len(LATIN_RE.findall(text or ""))
    if cjk >= 40 and latin >= 80:
        return "mixed"
    if cjk >= 40:
        return "zh"
    if latin >= 80:
        return "en"
    if cjk or latin:
        return "unknown"
    return "unknown"


def paragraphs_from_text(text: str, page: int, start_id: int = 1) -> list[dict[str, Any]]:
    text = isolate_heading_lines(text or "")
    chunks = re.split(r"\n\s*\n", text or "")
    out = []
    pid = start_id
    offset = 0
    for chunk in chunks:
        raw = chunk.strip("\n")
        cleaned = normalize_space(raw.replace("\n", " "))
        if not cleaned:
            offset += len(chunk) + 2
            continue
        out.append({
            "para_id": f"p{page}.{pid}",
            "page": page,
            "text": cleaned,
            "offset": offset,
        })
        pid += 1
        offset += len(chunk) + 2
    return out


def run_cmd(argv: list[str], timeout: int = 60) -> subprocess.CompletedProcess:
    return subprocess.run(argv, capture_output=True, timeout=timeout)


def pdf_page_count(path: Path) -> int | None:
    if not shutil.which("pdfinfo"):
        return None
    try:
        proc = run_cmd(["pdfinfo", str(path)], timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return None
    m = re.search(r"Pages:\s+(\d+)", proc.stdout.decode("utf-8", "replace"))
    return int(m.group(1)) if m else None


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


def count_gap_lines(layout_text: str) -> int:
    n = 0
    for line in (layout_text or "").splitlines():
        if re.search(r"\S.{10,40}? {6,}\S", line):
            n += 1
    return n


def finalize_page_text(raw: str, layout_text: str, page: int, rec: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    """Choose a reading-order text for one page, reordering columns when needed."""
    meta: dict[str, Any] = {"source": "raw", "reordered": False, "likely_two_column": False}
    layout_text = layout_text or ""
    raw = raw or ""
    gap_lines = count_gap_lines(layout_text)
    if gap_lines >= 4:
        rec["flags"]["likely_two_column"] = True
    chosen = raw if raw.strip() else layout_text
    # Prefer layout + left-then-right when the page looks two-column.
    if layout_text.strip() and (gap_lines >= 4 or rec["flags"].get("likely_two_column")):
        reordered, info = reorder_layout_page(layout_text)
        meta.update(info)
        if info.get("reordered") and reordered.strip():
            chosen = reordered
            meta["source"] = "layout_reordered"
            rec["flags"]["column_reordered"] = True
        elif layout_text.strip():
            chosen = layout_text
            meta["source"] = "layout"
            rec["warnings"].append(
                f"page {page}: two-column layout suspected but gutter was not confident; kept layout text and left a warning"
            )
    elif not raw.strip() and layout_text.strip():
        chosen = layout_text
        meta["source"] = "layout"
    return chosen, meta


def extract_pdf(path: Path) -> dict[str, Any]:
    rec: dict[str, Any] = {
        "path": str(path),
        "kind": "pdf",
        "pages": [],
        "warnings": [],
        "errors": [],
        "captions": [],
        "flags": {
            "encrypted": False,
            "likely_scan": False,
            "likely_two_column": False,
            "column_reordered": False,
            "empty": False,
            "permission_limited": False,
            "very_long": False,
            "language_hint": "unknown",
            "page_count": 0,
            "ocr_attempted": False,
            "headers_stripped": 0,
        },
    }
    if not shutil.which("pdftotext"):
        rec["errors"].append("pdftotext is not available; cannot extract a text layer")
        rec["flags"]["empty"] = True
        rec["full_text"] = ""
        return rec

    n = pdf_page_count(path)
    pages: list[dict[str, Any]] = []
    stderr_all = []
    probe_text, probe_err = pdftotext_page(path, 1, layout=False)
    if re.search(r"password|encrypt|owner|permission", probe_err, re.I):
        rec["flags"]["encrypted"] = True
        rec["flags"]["permission_limited"] = True
        rec["errors"].append(probe_err.strip() or "PDF appears encrypted or permission-limited")
        rec["full_text"] = ""
        rec["flags"]["empty"] = True
        return rec

    max_pages = n or 200
    empty_streak = 0
    raw_pages: list[tuple[str, str]] = []
    for i in range(1, max_pages + 1):
        text, err = pdftotext_page(path, i, layout=False)
        layout_text, err2 = pdftotext_page(path, i, layout=True)
        if err:
            stderr_all.append(err.strip())
        if n is None and not text.strip() and not layout_text.strip():
            empty_streak += 1
            if i > 1 and empty_streak >= 2:
                break
            if i == 1 and empty_streak == 1 and not n:
                continue
        else:
            empty_streak = 0
        raw_pages.append((text, layout_text))
        if n is None and i >= 80:
            rec["warnings"].append("page count unknown; stopped at 80 pages")
            rec["flags"]["very_long"] = True
            break

    running = detect_running_lines([lt or t for t, lt in raw_pages])
    dropped_total = 0
    for i, (text, layout_text) in enumerate(raw_pages, 1):
        if running:
            text, d1 = strip_running_lines(text, running)
            layout_text, d2 = strip_running_lines(layout_text, running)
            dropped_total += max(d1, d2)
        chosen, meta = finalize_page_text(text, layout_text, i, rec)
        if running:
            chosen, dropped = strip_running_lines(chosen, running)
            dropped_total += dropped
        pages.append({
            "page": i,
            "text": chosen,
            "char_count": len(chosen.strip()),
            "paragraphs": paragraphs_from_text(chosen, i),
            "layout": meta,
        })

    rec["flags"]["headers_stripped"] = dropped_total
    if dropped_total:
        rec["warnings"].append(
            f"dropped {dropped_total} repeated header/footer line(s); confirm that no unique title line was removed"
        )
    rec["pages"] = pages
    rec["flags"]["page_count"] = len(pages)
    if len(pages) >= 40:
        rec["flags"]["very_long"] = True
        rec["warnings"].append("paper is long; notes should stay incremental and keep anchors")
    full = "\n\n".join(p["text"] for p in pages)
    rec["full_text"] = full
    rec["flags"]["language_hint"] = language_hint(full)
    total_chars = sum(p["char_count"] for p in pages)
    rec["flags"]["empty"] = total_chars < 40
    if pages and (total_chars / max(len(pages), 1) < 80):
        rec["flags"]["likely_scan"] = True
        rec["warnings"].append(
            "text layer is very thin; this may be a scanned PDF. Try OCR if available; do not invent text."
        )
        ocr_notes = maybe_ocr(path, rec)
        if ocr_notes:
            rec["warnings"].append(ocr_notes)
    attach_captions(rec)
    if rec["flags"]["likely_two_column"]:
        rec["warnings"].append(
            "layout suggests two-column pages; text was reordered left-then-right when a gutter was found. "
            "Verify section cuts and anchors against the PDF, because reading order may still be offset."
        )
    if rec["flags"]["empty"] and not rec["flags"]["encrypted"]:
        rec["errors"].append("no extractable text layer")
    return rec


def attach_captions(rec: dict[str, Any]) -> None:
    captions: list[dict[str, Any]] = []
    for page in rec.get("pages") or []:
        page_no = int(page.get("page") or 1)
        paras = page.get("paragraphs") or []
        if paras:
            for para in paras:
                for cap in find_captions(para.get("text") or "", page_no, para.get("para_id") or ""):
                    captions.append(cap)
        else:
            captions.extend(find_captions(page.get("text") or "", page_no, ""))
    # Dedup by kind+id+page
    out, seen = [], set()
    for cap in captions:
        key = (cap.get("kind"), cap.get("id"), cap.get("page"), cap.get("text"))
        if key in seen:
            continue
        seen.add(key)
        out.append(cap)
    rec["captions"] = out
    if out:
        rec["warnings"].append(
            f"located {len(out)} figure/table/formula mention(s); record them as present but do not invent unread values"
        )


def maybe_ocr(path: Path, rec: dict[str, Any]) -> str:
    """Attempt OCR only when a text layer is missing and tools exist. Never invent text."""
    if not shutil.which("pdftoppm"):
        return "OCR skipped: pdftoppm not found"
    if not shutil.which("tesseract"):
        return "OCR skipped: tesseract not found; use the platform OCR tool if provided, or mark pages as unreadable"
    rec["flags"]["ocr_attempted"] = True
    import tempfile

    limit = min(rec["flags"].get("page_count") or 3, 8)
    try:
        with tempfile.TemporaryDirectory(prefix="note-ocr-") as tmp:
            tmp_path = Path(tmp)
            prefix = tmp_path / "page"
            try:
                proc = run_cmd(
                    ["pdftoppm", "-png", "-r", "200", "-f", "1", "-l", str(max(limit, 1)), str(path), str(prefix)],
                    timeout=180,
                )
            except subprocess.TimeoutExpired:
                return "OCR aborted: pdftoppm timed out"
            if proc.returncode != 0:
                return "OCR aborted: pdftoppm failed: " + proc.stderr.decode("utf-8", "replace")[:300]
            images = sorted(tmp_path.glob("page*.png"))
            if not images:
                return "OCR aborted: no page images"
            langs = "eng"
            try:
                langs_out = run_cmd(["tesseract", "--list-langs"], timeout=20)
                available = langs_out.stdout.decode("utf-8", "replace") + langs_out.stderr.decode("utf-8", "replace")
                if "chi_sim" in available:
                    langs = "eng+chi_sim"
            except (OSError, subprocess.TimeoutExpired):
                pass
            recovered = 0
            for img in images:
                m = re.search(r"(\d+)$", img.stem)
                page_no = int(m.group(1)) if m else None
                try:
                    ocr = run_cmd(["tesseract", str(img), "stdout", "-l", langs], timeout=90)
                except subprocess.TimeoutExpired:
                    rec["warnings"].append(f"tesseract timed out on {img.name}")
                    continue
                text = ocr.stdout.decode("utf-8", "replace")
                if len(text.strip()) < 20:
                    continue
                recovered += 1
                if page_no and 1 <= page_no <= len(rec["pages"]):
                    page = rec["pages"][page_no - 1]
                    if page["char_count"] < len(text.strip()):
                        page["text"] = text
                        page["char_count"] = len(text.strip())
                        page["paragraphs"] = paragraphs_from_text(text, page_no)
                        page["ocr"] = True
            rec["full_text"] = "\n\n".join(p["text"] for p in rec["pages"])
            rec["flags"]["empty"] = len(rec["full_text"].strip()) < 40
            rec["flags"]["language_hint"] = language_hint(rec["full_text"])
            attach_captions(rec)
            return f"OCR ran on {len(images)} page image(s); recovered text on {recovered} page(s). Later pages may still lack text."
    except OSError as exc:
        return f"OCR failed: {exc}"


def extract_docx(path: Path) -> dict[str, Any]:
    rec: dict[str, Any] = {
        "path": str(path),
        "kind": "docx",
        "pages": [],
        "warnings": ["DOCX has no reliable print page numbers; anchors use paragraph ids."],
        "errors": [],
        "captions": [],
        "flags": {
            "encrypted": False,
            "likely_scan": False,
            "likely_two_column": False,
            "column_reordered": False,
            "empty": False,
            "permission_limited": False,
            "very_long": False,
            "language_hint": "unknown",
            "page_count": 1,
            "ocr_attempted": False,
            "headers_stripped": 0,
        },
    }
    try:
        import docx  # type: ignore
    except Exception as exc:
        rec["errors"].append(f"python-docx is not available: {exc}")
        rec["flags"]["empty"] = True
        rec["full_text"] = ""
        return rec
    try:
        doc = docx.Document(str(path))
    except Exception as exc:
        rec["errors"].append(f"failed to open DOCX: {exc}")
        rec["flags"]["empty"] = True
        rec["full_text"] = ""
        return rec
    paras = []
    parts = []
    for i, p in enumerate(doc.paragraphs, 1):
        t = normalize_space(p.text)
        if not t:
            continue
        paras.append({"para_id": f"p1.{i}", "page": 1, "text": t, "offset": i})
        parts.append(t)
    full = "\n\n".join(parts)
    rec["pages"] = [{"page": 1, "text": full, "char_count": len(full), "paragraphs": paras}]
    rec["full_text"] = full
    rec["flags"]["language_hint"] = language_hint(full)
    rec["flags"]["empty"] = len(full.strip()) < 40
    attach_captions(rec)
    return rec


def extract_text_file(path: Path) -> dict[str, Any]:
    kind = "html" if path.suffix.lower() in {".html", ".htm"} else "text"
    rec: dict[str, Any] = {
        "path": str(path),
        "kind": kind,
        "pages": [],
        "warnings": [],
        "errors": [],
        "captions": [],
        "flags": {
            "encrypted": False,
            "likely_scan": False,
            "likely_two_column": False,
            "column_reordered": False,
            "empty": False,
            "permission_limited": False,
            "very_long": False,
            "language_hint": "unknown",
            "page_count": 1,
            "ocr_attempted": False,
            "headers_stripped": 0,
        },
    }
    try:
        raw = path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        raw = path.read_text(encoding="utf-8", errors="replace")
        rec["warnings"].append("file was not clean UTF-8; replacement characters were used")
    except OSError as exc:
        rec["errors"].append(str(exc))
        rec["flags"]["empty"] = True
        rec["full_text"] = ""
        return rec
    if kind == "html":
        text = re.sub(r"(?is)<script[^>]*>.*?</script>|<style[^>]*>.*?</style>", " ", raw)
        text = re.sub(r"(?i)<br\s*/?>", "\n", text)
        text = re.sub(r"(?i)</p>", "\n\n", text)
        text = re.sub(r"<[^>]+>", " ", text)
        text = re.sub(r"&nbsp;", " ", text)
        text = re.sub(r"&amp;", "&", text)
        text = re.sub(r"&lt;", "<", text)
        text = re.sub(r"&gt;", ">", text)
    else:
        text = raw
    chunks = text.split("\f") if "\f" in text else [text]
    running = detect_running_lines(chunks) if len(chunks) >= 2 else set()
    dropped_total = 0
    pages = []
    for i, chunk in enumerate(chunks, 1):
        body = chunk
        if running:
            body, dropped = strip_running_lines(body, running)
            dropped_total += dropped
        if count_gap_lines(body) >= 3:
            rec["flags"]["likely_two_column"] = True
            reordered, info = reorder_layout_page(body)
            if info.get("reordered") and reordered.strip():
                body = reordered
                rec["flags"]["column_reordered"] = True
            else:
                rec["warnings"].append(f"page {i}: two-column layout suspected but not confidently reordered")
        pages.append({
            "page": i,
            "text": body,
            "char_count": len(body.strip()),
            "paragraphs": paragraphs_from_text(body, i),
        })
    rec["flags"]["headers_stripped"] = dropped_total
    if dropped_total:
        rec["warnings"].append(f"dropped {dropped_total} repeated header/footer line(s)")
    rec["pages"] = pages
    rec["flags"]["page_count"] = len(pages)
    rec["full_text"] = "\n\n".join(p["text"] for p in pages)
    rec["flags"]["language_hint"] = language_hint(rec["full_text"])
    rec["flags"]["empty"] = len(rec["full_text"].strip()) < 40
    if len(rec["full_text"]) > 200_000:
        rec["flags"]["very_long"] = True
        rec["warnings"].append("text is very long; process incrementally and keep anchors")
    if rec["flags"].get("column_reordered"):
        rec["warnings"].append(
            "two-column text was reordered left-then-right; verify anchors against the original layout"
        )
    attach_captions(rec)
    return rec


def iter_candidates(work_dir: Path, summary: dict[str, Any]) -> list[Path]:
    out: list[Path] = []
    seen: set[Path] = set()
    for raw in summary.get("paper_candidates") or []:
        p = Path(raw)
        if p.is_file() and p.resolve() not in seen:
            seen.add(p.resolve())
            out.append(p)
    for p in work_dir.rglob("*"):
        if not p.is_file() or p.name in SKIP_NAMES:
            continue
        if p.suffix.lower() in DOC_EXT and p.resolve() not in seen:
            if p.parts and "scripts" in p.parts:
                continue
            seen.add(p.resolve())
            out.append(p)
    return out


def extract_one(path: Path) -> dict[str, Any]:
    suf = path.suffix.lower()
    if suf == ".pdf":
        return extract_pdf(path)
    if suf == ".docx":
        return extract_docx(path)
    if suf == ".doc":
        rec = extract_text_file(path)
        rec["kind"] = "doc"
        rec["errors"].append("legacy .doc is not parsed natively; raw bytes were read as text and may be unusable")
        rec["flags"]["empty"] = rec["flags"]["empty"] or len(re.findall(r"[A-Za-z\u4e00-\u9fff]", rec.get("full_text") or "")) < 40
        return rec
    return extract_text_file(path)


def main() -> int:
    parser = argparse.ArgumentParser(description="Extract document text into work/document.json")
    parser.add_argument("--work-dir", default="/app/work")
    parser.add_argument("--out", default="")
    args = parser.parse_args()
    work_dir = Path(args.work_dir)
    out_path = Path(args.out) if args.out else work_dir / "document.json"
    summary = load_json(work_dir / "case_summary.json", optional=True)
    candidates = iter_candidates(work_dir, summary if isinstance(summary, dict) else {})
    docs = [extract_one(p) for p in candidates]
    usable = [d for d in docs if not d.get("flags", {}).get("empty")]
    primary = None
    if usable:
        primary = max(usable, key=lambda d: len((d.get("full_text") or "")))
    payload = {
        "documents": docs,
        "primary": primary["path"] if primary else "",
        "status": "ok" if primary else ("partial" if docs else "failed"),
        "warnings": [] if docs else ["no paper-like files found in the work directory"],
        "captions": (primary or {}).get("captions") or [],
    }
    if not docs:
        payload["errors"] = ["no source document was copied into the work directory"]
    write_json(out_path, payload)
    print(f"extracted {len(docs)} document(s); primary={payload['primary'] or 'NONE'}")
    print(f"wrote {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
