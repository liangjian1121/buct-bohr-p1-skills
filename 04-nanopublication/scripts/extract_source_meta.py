#!/usr/bin/env python3
"""Collect source metadata from the runtime case and extracted documents.

Never invent a DOI, author list, year, or title that is not present in the inputs.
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
    from common import first_present, load_json, unique, write_json  # noqa: E402
except Exception as _imp_exc:  # noqa: BLE001
    _COMMON_IMPORT_ERROR = _imp_exc

DOI_RE = re.compile(r"(?:https?://(?:dx\.)?doi\.org/|doi:\s*)?(10\.\d{4,9}/[-._;()/:A-Z0-9]+)", re.I)
ARXIV_RE = re.compile(r"\barXiv:\s*(\d{4}\.\d{4,5}(?:v\d+)?)", re.I)
PMID_RE = re.compile(r"\bPMID:?\s*(\d{5,9})\b", re.I)
PMCID_RE = re.compile(r"\bPMC\d+\b", re.I)
ISSN_RE = re.compile(r"\bISSN:?\s*(\d{4}-\d{3}[\dXx])\b", re.I)
YEAR_RE = re.compile(r"\b((?:19|20)\d{2})\b")
URL_RE = re.compile(r"https?://[^\s<>\]\"']+", re.I)


def as_list(val: Any) -> list[str]:
    if val is None:
        return []
    if isinstance(val, list):
        return unique([str(x).strip() for x in val if str(x).strip()])
    if isinstance(val, str) and val.strip():
        parts = re.split(r"\s*;\s*|\s*；\s*|\s*、\s*|\s+and\s+|,\s+(?=[A-Z\u4e00-\u9fff])", val.strip())
        return unique([p.strip() for p in parts if p.strip()])
    return [str(val)] if str(val).strip() else []


def from_case(case: dict[str, Any]) -> dict[str, Any]:
    src = case.get("source") if isinstance(case.get("source"), dict) else {}
    meta_block = case.get("metadata") if isinstance(case.get("metadata"), dict) else {}
    pools = [case, src, meta_block]

    def pick(*keys: str) -> str:
        vals = []
        for block in pools:
            for key in keys:
                if key in block:
                    vals.append(block[key])
        return first_present(*vals)

    authors = []
    for block in pools:
        for key in ("authors", "author", "creator"):
            authors.extend(as_list(block.get(key)))
    doi = pick("doi", "DOI")
    if doi.lower().startswith("doi:"):
        doi = doi[4:].strip()
    return {
        "title": pick("title", "paper_title", "article_title", "name"),
        "authors": unique(authors),
        "year": pick("year", "publication_year", "pub_year", "date"),
        "version": pick("version", "paper_version", "edition"),
        "journal": pick("journal", "venue", "publication", "source_title"),
        "identifiers": {
            "doi": doi,
            "pmid": pick("pmid", "PMID"),
            "pmcid": pick("pmcid", "PMCID"),
            "arxiv": pick("arxiv", "arxiv_id"),
            "url": pick("url", "landing_url", "paper_url"),
            "issn": pick("issn", "ISSN"),
        },
    }


def from_text(text: str, pdf_meta: dict[str, Any] | None = None) -> dict[str, Any]:
    pdf_meta = pdf_meta or {}
    found: dict[str, Any] = {
        "title": "",
        "authors": [],
        "year": "",
        "version": "",
        "journal": "",
        "identifiers": {"doi": "", "pmid": "", "pmcid": "", "arxiv": "", "url": "", "issn": ""},
        "derived_from": [],
    }
    # Labeled header lines, common in example and preprint text.
    for key, pattern in {
        "title": r"(?im)^(?:Title|题目|标题)\s*[:：]\s*(.+)$",
        "year": r"(?im)^(?:Year|年份|年代)\s*[:：]\s*(.+)$",
        "version": r"(?im)^(?:Version|版本)\s*[:：]\s*(.+)$",
        "journal": r"(?im)^(?:Journal|期刊|杂志)\s*[:：]\s*(.+)$",
    }.items():
        m = re.search(pattern, text or "")
        if m:
            found[key] = m.group(1).strip()
            found["derived_from"].append(f"labeled_{key}")
    m = re.search(r"(?im)^(?:Authors?|作者|通讯作者)\s*[:：]\s*(.+)$", text or "")
    if m:
        found["authors"] = as_list(m.group(1))
        found["derived_from"].append("labeled_authors")
    doi = DOI_RE.search(text or "")
    if doi:
        found["identifiers"]["doi"] = doi.group(1).rstrip(".")
        found["derived_from"].append("doi_regex")
    arxiv = ARXIV_RE.search(text or "")
    if arxiv:
        found["identifiers"]["arxiv"] = arxiv.group(1)
        found["derived_from"].append("arxiv_regex")
    pmid = PMID_RE.search(text or "")
    if pmid and pmid.group(1):
        # Skip placeholder phrases like "not issued"
        found["identifiers"]["pmid"] = pmid.group(1)
        found["derived_from"].append("pmid_regex")
    pmcid = PMCID_RE.search(text or "")
    if pmcid:
        found["identifiers"]["pmcid"] = pmcid.group(0)
        found["derived_from"].append("pmcid_regex")
    issn = ISSN_RE.search(text or "")
    if issn:
        found["identifiers"]["issn"] = issn.group(1)
        found["derived_from"].append("issn_regex")
    if not found["identifiers"].get("url"):
        for um in URL_RE.finditer(text or ""):
            url = um.group(0).rstrip(").,;")
            if "doi.org" in url.lower():
                continue
            found["identifiers"]["url"] = url
            found["derived_from"].append("url_regex")
            break
    if not found["year"]:
        # Prefer a labeled or bibliographic year near the head, including '2021年'.
        head = (text or "")[:2000]
        m_year = re.search(r"(?im)(?:published|accepted|copyright|©|出版|发表)\s*[:：]?\s*((?:19|20)\d{2})", head)
        if m_year:
            found["year"] = m_year.group(1)
            found["derived_from"].append("year_published_cue")
        else:
            years = [m.group(1) for m in YEAR_RE.finditer(head)]
            if years:
                found["year"] = years[0]
                found["derived_from"].append("year_regex_head")
    # Normalize a year field that may be '2021年' or a longer date.
    if found["year"]:
        ym = re.search(r"((?:19|20)\d{2})", str(found["year"]))
        if ym:
            found["year"] = ym.group(1)
    if pdf_meta.get("title") and not found["title"]:
        found["title"] = str(pdf_meta["title"]).strip()
        found["derived_from"].append("pdfinfo_title")
    if pdf_meta.get("author") and not found["authors"]:
        found["authors"] = as_list(pdf_meta.get("author"))
        found["derived_from"].append("pdfinfo_author")
    if pdf_meta.get("year") and not found["year"]:
        found["year"] = str(pdf_meta["year"]).strip()
        found["derived_from"].append("document_year")
    if pdf_meta.get("doi") and not found["identifiers"]["doi"]:
        found["identifiers"]["doi"] = str(pdf_meta["doi"]).strip()
        found["derived_from"].append("document_doi")
    return found


def merge_meta(base: dict[str, Any], extra: dict[str, Any]) -> dict[str, Any]:
    out = {
        "title": base.get("title") or extra.get("title") or "",
        "authors": unique(list(base.get("authors") or []) + list(extra.get("authors") or [])),
        "year": str(base.get("year") or extra.get("year") or ""),
        "version": base.get("version") or extra.get("version") or "",
        "journal": base.get("journal") or extra.get("journal") or "",
        "identifiers": {},
        "source_files": [],
        "missing_fields": [],
        "derived_from": list(extra.get("derived_from") or []),
        "complete": False,
    }
    bids = dict(base.get("identifiers") or {})
    eids = dict(extra.get("identifiers") or {})
    for key in ("doi", "pmid", "pmcid", "arxiv", "url", "issn"):
        val = first_present(bids.get(key), eids.get(key))
        if val.lower() in {"not issued", "n/a", "na", "none", "null", "-"}:
            val = ""
        out["identifiers"][key] = val
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description="Extract source metadata without inventing identifiers.")
    parser.add_argument("--work-dir", default="/app/work")
    parser.add_argument("--case", default="")
    args = parser.parse_args()
    work_dir = Path(args.work_dir)
    case_path = Path(args.case) if args.case else work_dir / "case.json"
    case = load_json(case_path, optional=True)
    if not isinstance(case, dict):
        case = {}
    doc_payload = load_json(work_dir / "document.json", optional=True)
    documents = list((doc_payload or {}).get("documents") or [])

    meta = merge_meta(from_case(case), {})
    for doc in documents:
        pdf_meta = dict(doc.get("pdf_meta") or {})
        jats = doc.get("jats_meta") if isinstance(doc.get("jats_meta"), dict) else {}
        for src_key, dst_key in (("title", "title"), ("authors", "author"), ("year", "year"), ("doi", "doi")):
            if jats.get(src_key) and not pdf_meta.get(dst_key):
                val = jats.get(src_key)
                pdf_meta[dst_key] = "; ".join(val) if isinstance(val, list) else val
        extra = from_text(doc.get("full_text") or "", pdf_meta)
        meta = merge_meta(meta, extra)
        if doc.get("filename"):
            meta["source_files"].append({
                "filename": doc.get("filename"),
                "path": doc.get("path") or "",
                "kind": doc.get("kind") or "",
                "page_count": (doc.get("flags") or {}).get("page_count"),
                "empty": bool((doc.get("flags") or {}).get("empty")),
                "likely_scan": bool((doc.get("flags") or {}).get("likely_scan")),
                "encrypted": bool((doc.get("flags") or {}).get("encrypted")),
            })
    meta["source_files_unique"] = unique([f["filename"] for f in meta["source_files"] if f.get("filename")])

    required = {
        "title": meta["title"],
        "authors": meta["authors"],
        "year": meta["year"],
        "identifier": any(meta["identifiers"].values()),
        "source_file": bool(meta["source_files"]),
    }
    meta["missing_fields"] = [k for k, ok in required.items() if not ok]
    meta["complete"] = not meta["missing_fields"]
    meta["note"] = "Metadata fields are left empty when not found. Do not invent DOI, authors, year, or title."
    write_json(work_dir / "source_metadata.json", meta)
    print(f"wrote {work_dir / 'source_metadata.json'}")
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
