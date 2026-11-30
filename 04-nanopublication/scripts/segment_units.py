#!/usr/bin/env python3
"""Segment extracted documents into paragraph and sentence units with locations.

Does not invent text. Cross-page unfinished sentences are merged when obvious.
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path
from typing import Any

try:
    SCRIPT_DIR = Path(__file__).resolve().parent
except (NameError, TypeError, OSError):
    SCRIPT_DIR = Path.cwd()
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

_COMMON_IMPORT_ERROR = None
try:
    from common import load_json, normalize_space, write_json  # noqa: E402
except Exception as _imp_exc:  # noqa: BLE001
    _COMMON_IMPORT_ERROR = _imp_exc

HEADING_RE = re.compile(r"^(#{1,6}\s+\S|[A-Z][A-Za-z0-9 ,;:‘'’\-()]{0,80}$)")
SECTION_RE = re.compile(
    r"^(abstract|introduction|methods?|materials and methods|results?|discussion|conclusion|references|acknowledgements?)\b",
    re.I,
)
SENT_SPLIT_RE = re.compile(
    r"(?<=[。！？；])|(?<=[.!?;])\s+(?=[A-Z\"“‘(\[]|且|但|在|该|本|其|图|表)"
)
ABBREV_RE = re.compile(
    r"(?:\b(?:Fig|Figs|Tab|Tabs|Eq|Ref|Dr|Prof|vs|et al|No|Vol|pp|i\.e|e\.g|cf|al)\.$)|(?:\b[A-Z]\.$)",
    re.I,
)


def is_heading(text: str) -> bool:
    t = (text or "").strip()
    if not t or len(t) > 120:
        return False
    if t.startswith("#"):
        return True
    if SECTION_RE.match(t.rstrip(":")):
        return True
    if re.match(r"^\d+(\.\d+)*\s+\S", t) and len(t) < 80:
        return True
    return bool(t.isupper() and len(t.split()) <= 8)


def split_sentences(text: str) -> list[str]:
    text = normalize_space(text)
    if not text:
        return []
    parts: list[str] = []
    buf = []
    tokens = re.split(r"(?<=[。！？；.!?])\s+", text)
    # The split above may already be good; still guard abbreviations.
    for i, tok in enumerate(tokens):
        if not tok:
            continue
        if buf and ABBREV_RE.search(buf[-1]):
            buf[-1] = buf[-1] + " " + tok
            continue
        # Decimal or abbreviation ends like "Fig." handled if token itself ends with abbrev and next is lowercase? 
        if tok.endswith(".") and ABBREV_RE.search(tok) and i < len(tokens) - 1:
            buf.append(tok)
            continue
        if buf and ABBREV_RE.search(buf[-1] if False else ""):
            pass
        buf.append(tok)
        joined = " ".join(buf).strip()
        if joined.endswith((".", "!", "?", "。", "！", "？", "；", ";")) and not ABBREV_RE.search(joined):
            parts.append(joined)
            buf = []
    if buf:
        parts.append(" ".join(buf).strip())
    return [p for p in parts if p]


def locator(page: int | None, para_id: str, unit_id: str) -> str:
    bits = []
    if page is not None:
        bits.append(f"p.{page}")
    if para_id:
        bits.append(para_id)
    bits.append(unit_id)
    return " / ".join(bits)


def main() -> int:
    parser = argparse.ArgumentParser(description="Segment documents into locatable units.")
    parser.add_argument("--work-dir", default="/app/work")
    args = parser.parse_args()
    work_dir = Path(args.work_dir)
    payload = load_json(work_dir / "document.json", optional=True)
    documents = list((payload or {}).get("documents") or [])

    units: list[dict[str, Any]] = []
    uid = 1
    warnings: list[str] = []
    pending_tail: dict[str, Any] | None = None

    for doc in documents:
        filename = doc.get("filename") or ""
        pages = doc.get("pages") or []
        if not pages and (doc.get("full_text") or "").strip():
            pages = [{"page": 1, "text": doc["full_text"], "paragraphs": []}]
        for page in pages:
            page_no = page.get("page")
            paras = page.get("paragraphs") or []
            if not paras and (page.get("text") or "").strip():
                text = page.get("text") or ""
                paras = [{"para_id": f"p{page_no or 1}.1", "page": page_no, "text": normalize_space(text.replace("\n", " ")), "offset": 0}]
            for para in paras:
                text = (para.get("text") or "").strip()
                if not text:
                    continue
                # Drop the unofficial-example banner from segmentation? Keep it — it is in the file.
                kind = "heading" if is_heading(text) else "paragraph"
                # Merge a previous unfinished sentence if this paragraph continues lowercase / CJK without heading.
                if pending_tail and kind != "heading" and (
                    (text[:1].islower() or text.startswith(("and ", "or ", "but ", "whereas ")))
                ):
                    pending_tail["text"] = normalize_space(pending_tail["text"] + " " + text)
                    pending_tail["merged_pages"] = unique_pages(pending_tail, page_no)
                    pending_tail = None if pending_tail["text"].endswith((".", "!", "?", "。", "！", "？")) else pending_tail
                    continue
                if pending_tail:
                    finalize_paragraph(pending_tail, units, uid_start=uid)
                    uid += pending_tail.get("_added", 1)
                    pending_tail = None

                rec = {
                    "para_id": para.get("para_id") or f"p{page_no or 1}.{uid}",
                    "page": page_no,
                    "offset": para.get("offset"),
                    "filename": filename,
                    "kind": kind,
                    "text": text,
                    "merged_pages": [page_no] if page_no is not None else [],
                }
                if kind != "heading" and not text.endswith((".", "!", "?", "。", "！", "？", ":", "：")) and len(text) > 40:
                    pending_tail = rec
                    continue
                added = finalize_paragraph(rec, units, uid_start=uid)
                uid += added

        if pending_tail:
            finalize_paragraph(pending_tail, units, uid_start=uid)
            uid += pending_tail.get("_added", 1)
            pending_tail = None

    if not units:
        warnings.append("No textual units were segmented. The source may be missing or unreadable.")

    out = {"units": units, "unit_count": len(units), "warnings": warnings}
    write_json(work_dir / "units.json", out)
    print(f"wrote {work_dir / 'units.json'} ({len(units)} units)")
    return 0


def unique_pages(rec: dict[str, Any], page: int | None) -> list[Any]:
    pages = list(rec.get("merged_pages") or [])
    if page is not None and page not in pages:
        pages.append(page)
    return pages


def finalize_paragraph(rec: dict[str, Any], units: list[dict[str, Any]], uid_start: int) -> int:
    text = rec["text"]
    kind = rec.get("kind") or "paragraph"
    added = 0
    if kind == "heading":
        unit_id = f"U{uid_start:03d}"
        units.append(make_unit(unit_id, rec, text, "heading", parent=None))
        rec["_added"] = 1
        return 1
    sentences = split_sentences(text)
    if not sentences:
        sentences = [text]
    parent_id = f"U{uid_start:03d}"
    # Always keep the paragraph as a parent unit.
    units.append(make_unit(parent_id, rec, text, "paragraph", parent=None))
    added += 1
    if len(sentences) == 1 and sentences[0] == text:
        rec["_added"] = added
        return added
    for i, sent in enumerate(sentences, start=1):
        sid = f"U{uid_start + added:03d}"
        units.append(make_unit(sid, rec, sent, "sentence", parent=parent_id, index=i))
        added += 1
    rec["_added"] = added
    return added


def make_unit(unit_id: str, rec: dict[str, Any], text: str, kind: str, parent: str | None, index: int | None = None) -> dict[str, Any]:
    page = rec.get("page")
    para_id = rec.get("para_id") or ""
    return {
        "unit_id": unit_id,
        "kind": kind,
        "text": text,
        "page": page,
        "para_id": para_id,
        "filename": rec.get("filename") or "",
        "parent_unit_id": parent,
        "sentence_index": index,
        "locator": locator(page, para_id, unit_id),
        "merged_pages": rec.get("merged_pages") or ([] if page is None else [page]),
    }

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
