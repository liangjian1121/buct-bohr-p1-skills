#!/usr/bin/env python3
"""Try available PDF backends and degrade honestly when a tool is missing.

Priority (see resources/backend_priority.md):
  1. resources.yaml-declared tools / pdf-text-tool on PATH
  2. pymupdf (fitz), pdfplumber, pdfminer.six, pypdf / PyPDF2 if importable
  3. poppler pdftotext -bbox-layout or -tsv, if the binary exists
  4. the standard-library parser in pdf_stdlib.py

Never invent text for a backend that failed. Record which backend produced
the spans actually used.
"""
from __future__ import annotations

import html
import os
import re
import shutil
import subprocess
import sys
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from common import load_json, write_json  # noqa: E402
from pdf_stdlib import extract_pdf_stdlib  # noqa: E402


def run_cmd(argv: list[str], timeout: int = 90) -> subprocess.CompletedProcess:
    return subprocess.run(argv, capture_output=True, timeout=timeout)


def find_resources_yaml(input_dir: Path | None, work_dir: Path | None) -> Path | None:
    candidates = []
    for base in (
        Path("/environment/resources.yaml"),
        Path("/opt/environment/resources.yaml"),
        Path("/app/environment/resources.yaml"),
        Path("environment/resources.yaml"),
    ):
        candidates.append(base)
    for root in (input_dir, work_dir, Path("/app"), Path("/")):
        if not root:
            continue
        candidates.append(Path(root) / "environment" / "resources.yaml")
        candidates.append(Path(root) / "resources.yaml")
    env = os.environ.get("RESOURCES_YAML") or os.environ.get("PLAYGROUND_RESOURCES_YAML")
    if env:
        candidates.insert(0, Path(env))
    for p in candidates:
        try:
            if p.is_file():
                return p
        except OSError:
            continue
    return None


def _which_any(names: list[str]) -> str | None:
    for n in names:
        found = shutil.which(n)
        if found:
            return found
    return None


def try_official_tools() -> dict[str, str]:
    found: dict[str, str] = {}
    for key, names in {
        "pdf_text_tool": ["pdf-text-tool", "pdf_text_tool", "pdftexttool"],
        "pdf_render_tool": ["pdf-render-tool", "pdf_render_tool"],
        "ocr_tool": ["ocr-tool", "ocr_tool"],
        "pdftotext": ["pdftotext"],
        "pdfinfo": ["pdfinfo"],
        "pdftoppm": ["pdftoppm"],
        "tesseract": ["tesseract"],
        "mutool": ["mutool"],
    }.items():
        path = _which_any(names)
        if path:
            found[key] = path
    return found


# --- pymupdf ------------------------------------------------------------------

def extract_pymupdf(path: Path) -> dict[str, Any] | None:
    try:
        import fitz  # type: ignore
    except Exception:
        return None
    rec = _empty_rec("pymupdf", path)
    try:
        doc = fitz.open(str(path))
    except Exception as exc:
        rec["errors"].append(f"pymupdf could not open the file: {exc}")
        rec["flags"]["empty"] = True
        return rec
    if doc.is_encrypted:
        rec["flags"]["encrypted"] = True
        rec["errors"].append("PDF is encrypted; password is not guessed")
        rec["flags"]["empty"] = True
        doc.close()
        return rec
    total = 0
    for i, page in enumerate(doc, 1):
        rect = page.rect
        w, h = float(rect.width), float(rect.height)
        spans = []
        unread = []
        try:
            data = page.get_text("dict") or {}
        except Exception as exc:
            rec["warnings"].append(f"page {i}: pymupdf get_text failed: {exc}")
            rec["pages"].append(_page_shell(i, w, h, [], [], [{"page": i, "reason": str(exc)}]))
            continue
        images = []
        for block in data.get("blocks") or []:
            if block.get("type") == 1:
                bbox = block.get("bbox") or [0, 0, 0, 0]
                images.append({
                    "page": i,
                    "bbox": [round(x, 3) for x in bbox],
                    "reason": "image block; text inside the image was not read",
                })
                continue
            for line in block.get("lines") or []:
                for sp in line.get("spans") or []:
                    text = sp.get("text") or ""
                    bbox = sp.get("bbox") or [0, 0, 0, 0]
                    item = {
                        "text": text,
                        "x0": round(float(bbox[0]), 3),
                        "y0": round(float(bbox[1]), 3),
                        "x1": round(float(bbox[2]), 3),
                        "y1": round(float(bbox[3]), 3),
                        "font": sp.get("font") or "",
                        "size": round(float(sp.get("size") or 0), 3),
                        "readable": True,
                    }
                    if not text and not sp.get("chars"):
                        continue
                    spans.append(item)
                    total += len(text.strip())
        rec["pages"].append(_page_shell(i, w, h, spans, images, unread))
        if images:
            rec["flags"]["has_image_regions"] = True
    rec["flags"]["page_count"] = len(rec["pages"])
    rec["flags"]["empty"] = total < 40
    if rec["pages"] and total / max(len(rec["pages"]), 1) < 80:
        rec["flags"]["likely_scan"] = True
        rec["warnings"].append("text layer is very thin; this may be a scanned PDF. Do not invent text.")
    doc.close()
    return rec


def extract_pdfplumber(path: Path) -> dict[str, Any] | None:
    try:
        import pdfplumber  # type: ignore
    except Exception:
        return None
    rec = _empty_rec("pdfplumber", path)
    try:
        doc = pdfplumber.open(str(path))
    except Exception as exc:
        rec["errors"].append(f"pdfplumber could not open the file: {exc}")
        rec["flags"]["empty"] = True
        return rec
    total = 0
    for i, page in enumerate(doc.pages, 1):
        w, h = float(page.width or 0), float(page.height or 0)
        spans = []
        try:
            words = page.extract_words(x_tolerance=1.5, y_tolerance=2, keep_blank_chars=False, use_text_flow=False) or []
        except Exception as exc:
            rec["warnings"].append(f"page {i}: pdfplumber extract_words failed: {exc}")
            words = []
        for wd in words:
            text = wd.get("text") or ""
            item = {
                "text": text,
                "x0": round(float(wd.get("x0") or 0), 3),
                "y0": round(float(wd.get("top") or 0), 3),
                "x1": round(float(wd.get("x1") or 0), 3),
                "y1": round(float(wd.get("bottom") or 0), 3),
                "font": "",
                "size": round(float(wd.get("height") or 0), 3),
                "readable": True,
            }
            spans.append(item)
            total += len(text.strip())
        rec["pages"].append(_page_shell(i, w, h, spans, [], []))
    rec["flags"]["page_count"] = len(rec["pages"])
    rec["flags"]["empty"] = total < 40
    doc.close()
    return rec


def extract_pypdf(path: Path) -> dict[str, Any] | None:
    mod = None
    name = ""
    for cand in ("pypdf", "PyPDF2"):
        try:
            mod = __import__(cand)
            name = cand
            break
        except Exception:
            continue
    if mod is None:
        return None
    rec = _empty_rec(name, path)
    try:
        reader = mod.PdfReader(str(path))
    except Exception as exc:
        rec["errors"].append(f"{name} could not open the file: {exc}")
        rec["flags"]["empty"] = True
        return rec
    if getattr(reader, "is_encrypted", False):
        rec["flags"]["encrypted"] = True
        rec["errors"].append("PDF is encrypted; password is not guessed")
        rec["flags"]["empty"] = True
        return rec
    total = 0
    for i, page in enumerate(reader.pages, 1):
        box = page.mediabox
        w = float(box.width) if box is not None else 612.0
        h = float(box.height) if box is not None else 792.0
        try:
            text = page.extract_text() or ""
        except Exception as exc:
            rec["warnings"].append(f"page {i}: {name} extract_text failed: {exc}")
            text = ""
        spans = []
        # pypdf often has no boxes; keep line-level stubs so layout still has a page hook
        y = 72.0
        for line in text.splitlines():
            if not line.strip():
                y += 14
                continue
            spans.append({
                "text": line,
                "x0": 72.0,
                "y0": y,
                "x1": w - 72.0,
                "y1": y + 12.0,
                "font": "",
                "size": 12.0,
                "readable": True,
                "position_estimated": True,
            })
            total += len(line.strip())
            y += 14
        rec["pages"].append(_page_shell(i, w, h, spans, [], []))
        rec["warnings"].append(
            f"page {i}: {name} does not provide reliable glyph boxes; positions are estimated and column detection may be weak"
        )
    rec["flags"]["page_count"] = len(rec["pages"])
    rec["flags"]["empty"] = total < 40
    rec["flags"]["positions_estimated"] = True
    return rec


# --- poppler ------------------------------------------------------------------

class _BBoxHTMLParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.pages: list[dict[str, Any]] = []
        self._page: dict[str, Any] | None = None
        self._word_attrs: dict[str, str] | None = None
        self._word_text: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        ad = {k: (v or "") for k, v in attrs}
        if tag == "page":
            w = float(ad.get("width") or 0)
            h = float(ad.get("height") or 0)
            self._page = {"page": len(self.pages) + 1, "page_width": w, "page_height": h, "spans": []}
        elif tag == "word" and self._page is not None:
            self._word_attrs = ad
            self._word_text = []

    def handle_endtag(self, tag: str) -> None:
        if tag == "page" and self._page is not None:
            self.pages.append(self._page)
            self._page = None
        elif tag == "word" and self._page is not None and self._word_attrs is not None:
            text = html.unescape("".join(self._word_text))
            a = self._word_attrs
            try:
                x0, y0 = float(a.get("xmin") or 0), float(a.get("ymin") or 0)
                x1, y1 = float(a.get("xmax") or 0), float(a.get("ymax") or 0)
            except ValueError:
                x0 = y0 = x1 = y1 = 0.0
            self._page["spans"].append({
                "text": text,
                "x0": round(min(x0, x1), 3),
                "y0": round(min(y0, y1), 3),
                "x1": round(max(x0, x1), 3),
                "y1": round(max(y0, y1), 3),
                "font": "",
                "size": round(abs(y1 - y0), 3),
                "readable": True,
            })
            self._word_attrs = None
            self._word_text = []

    def handle_data(self, data: str) -> None:
        if self._word_attrs is not None:
            self._word_text.append(data)


def extract_poppler(path: Path) -> dict[str, Any] | None:
    if not shutil.which("pdftotext"):
        return None
    rec = _empty_rec("pdftotext-bbox-layout", path)
    # probe encryption
    try:
        probe = run_cmd(["pdftotext", "-f", "1", "-l", "1", "-enc", "UTF-8", str(path), "-"], timeout=30)
    except (OSError, subprocess.TimeoutExpired) as exc:
        rec["errors"].append(f"pdftotext failed: {exc}")
        return rec
    err = (probe.stderr or b"").decode("utf-8", "replace")
    if re.search(r"password|encrypt|owner permission", err, re.I):
        rec["flags"]["encrypted"] = True
        rec["errors"].append(err.strip() or "PDF appears encrypted or permission-limited")
        rec["flags"]["empty"] = True
        return rec

    import tempfile
    with tempfile.TemporaryDirectory(prefix="pdf-bbox-") as tmp:
        dest = Path(tmp) / "bbox.html"
        try:
            proc = run_cmd(
                ["pdftotext", "-bbox-layout", "-enc", "UTF-8", str(path), str(dest)],
                timeout=180,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            rec["warnings"].append(f"pdftotext -bbox-layout failed: {exc}")
            return _extract_poppler_tsv(path, rec)
        if proc.returncode != 0 or not dest.is_file():
            rec["warnings"].append(
                "pdftotext -bbox-layout returned "
                + (proc.stderr.decode("utf-8", "replace")[:300] or f"code {proc.returncode}")
            )
            tsv = _extract_poppler_tsv(path, rec)
            if tsv and tsv.get("pages"):
                return tsv
        html_text = dest.read_text(encoding="utf-8", errors="replace") if dest.is_file() else ""
    parser = _BBoxHTMLParser()
    try:
        parser.feed(html_text)
        parser.close()
    except Exception as exc:
        rec["warnings"].append(f"bbox HTML parse failed: {exc}")
        return _extract_poppler_tsv(path, rec)
    if not parser.pages:
        rec["warnings"].append("bbox HTML contained no pages; trying TSV")
        return _extract_poppler_tsv(path, rec)
    total = 0
    for p in parser.pages:
        total += sum(len((s.get("text") or "").strip()) for s in p["spans"])
        rec["pages"].append(_page_shell(p["page"], p["page_width"], p["page_height"], p["spans"], [], []))
    rec["flags"]["page_count"] = len(rec["pages"])
    rec["flags"]["empty"] = total < 40
    if rec["pages"] and total / max(len(rec["pages"]), 1) < 80:
        rec["flags"]["likely_scan"] = True
        rec["warnings"].append("text layer is very thin; this may be a scanned PDF. Do not invent text.")
    return rec


def _extract_poppler_tsv(path: Path, rec: dict[str, Any] | None = None) -> dict[str, Any] | None:
    if not shutil.which("pdftotext"):
        return rec
    rec = rec or _empty_rec("pdftotext-tsv", path)
    rec["backend"] = "pdftotext-tsv"
    import tempfile
    with tempfile.TemporaryDirectory(prefix="pdf-tsv-") as tmp:
        dest = Path(tmp) / "page.tsv"
        try:
            proc = run_cmd(["pdftotext", "-tsv", "-enc", "UTF-8", str(path), str(dest)], timeout=180)
        except (OSError, subprocess.TimeoutExpired) as exc:
            rec["errors"].append(f"pdftotext -tsv failed: {exc}")
            return rec
        if not dest.is_file():
            rec["errors"].append("pdftotext -tsv produced no file")
            return rec
        text = dest.read_text(encoding="utf-8", errors="replace")
    # TSV columns used by poppler: level, page_num, par_num, block_num, line_num, word_num,
    # left, top, width, height, conf, text  -- confirm dynamically from header
    lines = text.splitlines()
    if not lines:
        rec["flags"]["empty"] = True
        return rec
    header = lines[0].split("\t")
    idx = {name: i for i, name in enumerate(header)}
    pages: dict[int, dict[str, Any]] = {}
    total = 0
    for row in lines[1:]:
        cols = row.split("\t")
        if len(cols) < 6:
            continue
        def get(name: str, default: str = "0") -> str:
            i = idx.get(name)
            if i is None or i >= len(cols):
                return default
            return cols[i]
        try:
            page_no = int(float(get("page_num", get("page", "1")) or 1))
            left = float(get("left") or 0)
            top = float(get("top") or 0)
            width = float(get("width") or 0)
            height = float(get("height") or 0)
        except ValueError:
            continue
        word = get("text", "")
        # last column may contain tabs already split; rejoin leftover
        if "text" in idx and idx["text"] < len(cols):
            word = "\t".join(cols[idx["text"]:])
        if not word:
            continue
        page = pages.setdefault(page_no, {"page": page_no, "spans": [], "max_x": 0.0, "max_y": 0.0})
        page["spans"].append({
            "text": word,
            "x0": round(left, 3),
            "y0": round(top, 3),
            "x1": round(left + width, 3),
            "y1": round(top + height, 3),
            "font": "",
            "size": round(height, 3),
            "readable": True,
        })
        page["max_x"] = max(page["max_x"], left + width)
        page["max_y"] = max(page["max_y"], top + height)
        total += len(word.strip())
    rec["pages"] = [
        _page_shell(p["page"], max(p["max_x"], 1), max(p["max_y"], 1), p["spans"], [], [])
        for _, p in sorted(pages.items())
    ]
    rec["flags"]["page_count"] = len(rec["pages"])
    rec["flags"]["empty"] = total < 40
    return rec


def _empty_rec(backend: str, path: Path) -> dict[str, Any]:
    return {
        "backend": backend,
        "path": str(path),
        "pages": [],
        "warnings": [],
        "errors": [],
        "flags": {
            "encrypted": False,
            "empty": False,
            "likely_scan": False,
            "has_image_regions": False,
        },
    }


def _page_shell(page: int, w: float, h: float, spans: list, images: list, unread: list) -> dict[str, Any]:
    return {
        "page": page,
        "page_width": w,
        "page_height": h,
        "y_origin": "top",
        "spans": spans,
        "image_regions": images,
        "unreadable": unread,
    }



def extract_tables_pdfplumber(path: Path) -> list[dict]:
    """Best-effort table structure from pdfplumber, if installed.

    Failures return an empty list. Cell text is literal; nothing is invented.
    This is an optional enrichment and must never break text-layer extraction.
    """
    try:
        import pdfplumber  # type: ignore
    except Exception:
        return []
    tables: list[dict] = []
    try:
        doc = pdfplumber.open(str(path))
    except Exception:
        return []
    try:
        for i, page in enumerate(doc.pages, 1):
            try:
                found = page.find_tables() or []
            except Exception:
                found = []
            for j, tbl in enumerate(found, 1):
                try:
                    data = tbl.extract() or []
                except Exception:
                    data = []
                rows = [[("" if c is None else str(c)) for c in (row or [])] for row in data]
                if not rows or sum(len("".join(r).strip()) for r in rows) == 0:
                    continue
                bbox = None
                try:
                    if getattr(tbl, "bbox", None):
                        bbox = [round(float(x), 3) for x in tbl.bbox]
                except Exception:
                    bbox = None
                tables.append({
                    "table_id": f"p{i}.t{j}",
                    "page": i,
                    "bbox": bbox,
                    "rows": rows,
                    "row_count": len(rows),
                    "col_count": max((len(r) for r in rows), default=0),
                    "source": "pdfplumber.find_tables",
                    "readable": True,
                })
    except Exception:
        return tables
    finally:
        try:
            doc.close()
        except Exception:
            pass
    return tables


def extract_with_backends(path: Path, preferred: str | None = None) -> dict[str, Any]:
    """Return the first backend that yields a usable text layer, else the most informative failure."""
    attempts: list[str] = []
    failures: list[dict[str, Any]] = []

    order = [
        ("pymupdf", extract_pymupdf),
        ("pdfplumber", extract_pdfplumber),
        ("poppler", extract_poppler),
        ("pypdf", extract_pypdf),
        ("stdlib", extract_pdf_stdlib),
    ]
    if preferred:
        order = [item for item in order if item[0] == preferred] + [item for item in order if item[0] != preferred]

    best_empty: dict[str, Any] | None = None
    for name, fn in order:
        attempts.append(name)
        try:
            rec = fn(path)
        except Exception as exc:
            failures.append({"backend": name, "error": str(exc)})
            continue
        if rec is None:
            failures.append({"backend": name, "error": "not available in this runtime"})
            continue
        rec.setdefault("backend_attempts", attempts[:])
        rec.setdefault("backend_failures", failures[:])
        if rec.get("flags", {}).get("encrypted"):
            rec["backend_attempts"] = attempts
            rec["backend_failures"] = failures
            return rec
        if rec.get("pages") and not rec.get("flags", {}).get("empty"):
            rec["backend_attempts"] = attempts
            rec["backend_failures"] = failures
            return rec
        # keep first non-none result as fallback (e.g. empty/scan)
        if best_empty is None:
            best_empty = rec
        failures.append({"backend": name, "error": "; ".join(rec.get("errors") or []) or "no usable text layer"})

    if best_empty is not None:
        best_empty["backend_attempts"] = attempts
        best_empty["backend_failures"] = failures
        return best_empty
    rec = _empty_rec("none", path)
    rec["errors"].append("no PDF backend produced output")
    rec["flags"]["empty"] = True
    rec["backend_attempts"] = attempts
    rec["backend_failures"] = failures
    return rec


if __name__ == "__main__":
    import json
    target = Path(sys.argv[1])
    print(json.dumps({k: extract_with_backends(target).get(k) for k in ("backend", "flags", "errors", "warnings", "backend_attempts")}, ensure_ascii=False, indent=2))
