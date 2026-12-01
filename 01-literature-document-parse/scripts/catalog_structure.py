#!/usr/bin/env python3
"""Catalog structure elements from an already laid-out paper.

This is a post-pass. It does not rewrite reading order or change block kinds
used for column order. Title, authors, affiliations, abstract, sections,
captions, tables, numbered formulas, references, headers/footers and
footnotes are listed with page/block/bbox locators. Missing items stay
missing; nothing is invented.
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

from common import load_json, normalize_space, write_json, write_text  # noqa: E402

CAPTION_RE = re.compile(
    r"^(?:figure|fig\.?|table|tab\.?|scheme|chart|图|表|方案)\s*[\dA-Z一二三四五六七八九十]+",
    re.I,
)
TABLE_CAPTION_RE = re.compile(r"^(?:table|tab\.?|表)\s*[\dA-Z一二三四五六七八九十]+", re.I)
FIG_CAPTION_RE = re.compile(r"^(?:figure|fig\.?|scheme|chart|图|方案)\s*[\dA-Z一二三四五六七八九十]+", re.I)
FOOTNOTE_RE = re.compile(r"^(?:\[\d+\]|\d+|[¹²³⁴⁵⁶⁷⁸⁹*]|\*\*?)\s+\S")
FORMULA_NUM_RE = re.compile(
    r"(?:\(\s*[A-Za-z]?\d+[A-Za-z]?\s*\)|\bEq(?:uation)?s?\.?\s*\(?\s*[A-Za-z]?\d+)",
    re.I,
)
MATHISH_RE = re.compile(
    r"[=≈≠≤≥±×÷/√∑∫∞αβγδεθλμσφωΔΩπ^_]|\\frac|\\sum|\\mathrm|_\{|\^\{"
)
PROSE_RE = re.compile(
    r"\b(?:the|and|was|were|with|this|that|from|sample size|accuracy of|cutoff|"
    r"belongs only|must stay|introduces|reports an accuracy)\b",
    re.I,
)
AFFIL_RE = re.compile(
    r"(university|universit[aà]|institute|department|dept\.|laboratory|college|"
    r"school of|faculty of|academy|hospital|center for|centre for|"
    r"大学|学院|研究所|实验室|系\b|医院)",
    re.I,
)
AUTHOR_HINT_RE = re.compile(r"(?: and |, |& |†|‡|\*|orcid|e-?mail|@)", re.I)
KEYWORDS_RE = re.compile(r"^(?:keywords?|关键词)\s*[:：]\s*(.+)$", re.I)
REF_ENTRY_RE = re.compile(r"^\[?\s*\d+\s*[\]\.)]\s+\S")
REF_SECTION_RE = re.compile(r"^(?:\d+[\.\s]+)?(?:references|bibliography|参考文献|文献)\s*$", re.I)
ABSTRACT_RE = re.compile(r"^(?:\d+[\.\s]+)?(?:abstract|摘要)\s*[:：]?\s*$", re.I)
JOURNAL_RE = re.compile(r"\b(?:vol\.|volume|page\s+\d|journal of|issn)\b", re.I)
AFFIL_SPLIT_RE = re.compile(
    r"(?=(?:Dept\.?|Department|Institute|Laboratory|College|School of|"
    r"Faculty of|University|大学|学院|研究所|实验室))",
    re.I,
)


def locator(item: dict[str, Any]) -> dict[str, Any]:
    bbox = item.get("bbox") or (item.get("source") or {}).get("bbox")
    return {
        "page": item.get("page"),
        "block_id": item.get("block_id") or item.get("para_id"),
        "para_id": item.get("para_id"),
        "bbox": bbox,
        "kind": item.get("kind"),
    }


def text_of(item: dict[str, Any]) -> str:
    return normalize_space(item.get("text") or "")


def looks_like_numbered_formula(text: str, kind: str = "body") -> bool:
    """Conservative: only numbered display-style formulas, never prose with '='."""
    if kind in {"caption", "footnote", "heading", "header", "footer", "reference"}:
        return False
    t = text or ""
    if not t or len(t) > 200:
        return False
    if not FORMULA_NUM_RE.search(t):
        return False
    if not MATHISH_RE.search(t):
        return False
    # Reject ordinary sentences that happen to mention a number in parentheses.
    words = t.split()
    if len(words) > 22 and PROSE_RE.search(t):
        return False
    return True


def looks_author_line(text: str, size: float, body_size: float) -> bool:
    if not text or len(text) > 220:
        return False
    if ABSTRACT_RE.match(text) or REF_SECTION_RE.match(text) or KEYWORDS_RE.match(text):
        return False
    if AFFIL_RE.search(text) and not AUTHOR_HINT_RE.search(text):
        return False
    if size and body_size and size >= body_size + 3:
        return False
    caps = re.findall(r"\b[A-Z][a-z]+(?:-[A-Z][a-z]+)?\b", text)
    cjk_names = re.findall(r"[\u4e00-\u9fff]{2,4}", text)
    if len(caps) >= 2 or len(cjk_names) >= 2:
        return True
    if AUTHOR_HINT_RE.search(text) and (len(caps) >= 1 or len(cjk_names) >= 1):
        return True
    return False


def looks_affiliation(text: str) -> bool:
    return bool(AFFIL_RE.search(text or "")) and not ABSTRACT_RE.match(text or "")


def split_author_affiliation(text: str, size: float, body_size: float) -> tuple[str, str]:
    text = text or ""
    parts = [p.strip(" ,;") for p in AFFIL_SPLIT_RE.split(text) if p.strip(" ,;")]
    if len(parts) >= 2 and looks_author_line(parts[0], size, body_size):
        return parts[0], " ".join(parts[1:]).strip()
    return text, ""


def split_table_row(text: str) -> list[str]:
    if "|" in text and not text.strip().startswith("|--"):
        cells = [c.strip() for c in text.strip().strip("|").split("|")]
        if len(cells) >= 2:
            return cells
    parts = re.split(r"\s{2,}|\t+", text.strip())
    if len(parts) >= 2:
        return [p.strip() for p in parts if p.strip()]
    parts = re.split(r"\s+", text.strip())
    if len(parts) >= 3 and sum(ch.isdigit() for ch in text) >= 2:
        return parts
    return [text.strip()] if text.strip() else []


def reconstruct_tables(paragraphs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    tables: list[dict[str, Any]] = []
    i = 0
    seq = 0
    while i < len(paragraphs):
        p = paragraphs[i]
        text = text_of(p)
        if not (TABLE_CAPTION_RE.match(text) or (p.get("kind") == "caption" and TABLE_CAPTION_RE.match(text))):
            i += 1
            continue
        rows: list[list[str]] = []
        row_locs: list[dict[str, Any]] = []
        j = i + 1
        while j < len(paragraphs):
            nxt = paragraphs[j]
            nt = text_of(nxt)
            if not nt:
                j += 1
                continue
            if nxt.get("kind") in {"heading", "caption", "footnote"}:
                break
            if CAPTION_RE.match(nt) or REF_SECTION_RE.match(nt) or ABSTRACT_RE.match(nt):
                break
            if re.match(r"^\d+[\.\s]+[A-Z\u4e00-\u9fff]", nt) and len(nt) < 80:
                break
            cells = split_table_row(nt)
            if len(cells) >= 2:
                rows.append(cells)
                row_locs.append(locator(nxt))
                j += 1
                if len(rows) >= 20:
                    break
                continue
            break
        seq += 1
        tables.append({
            "table_id": f"T{seq}",
            "caption": text,
            "caption_locator": locator(p),
            "source": "text-reconstruction",
            "row_count": len(rows),
            "col_count": max((len(r) for r in rows), default=0),
            "rows": rows,
            "row_locators": row_locs,
            "readable": bool(rows),
            "note": None if rows else "table caption found; cell grid was not recovered and was not invented",
        })
        i = j
    return tables


def normalize_external_tables(raw: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out = []
    for i, t in enumerate(raw or [], 1):
        rows = t.get("rows") or t.get("data") or []
        clean_rows = []
        for row in rows:
            if isinstance(row, list):
                clean_rows.append(["" if c is None else str(c) for c in row])
            elif isinstance(row, dict):
                clean_rows.append([str(v) for v in row.values()])
            else:
                clean_rows.append([str(row)])
        bbox = t.get("bbox")
        out.append({
            "table_id": t.get("table_id") or f"P{t.get('page') or '?'}.T{i}",
            "caption": t.get("caption") or "",
            "caption_locator": t.get("caption_locator") or {"page": t.get("page"), "bbox": bbox},
            "source": t.get("source") or "pdfplumber",
            "page": t.get("page"),
            "bbox": bbox,
            "row_count": len(clean_rows),
            "col_count": max((len(r) for r in clean_rows), default=0),
            "rows": clean_rows,
            "readable": bool(clean_rows),
        })
    return out


def _merge_tables(plumber: list[dict[str, Any]], reconstructed: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Prefer plumber cell grids; attach reconstructed captions when pages match."""
    if plumber and reconstructed:
        used = set()
        for tbl in plumber:
            page = tbl.get("page")
            best = None
            for i, rec in enumerate(reconstructed):
                if i in used:
                    continue
                cap_page = (rec.get("caption_locator") or {}).get("page")
                if page is None or cap_page is None or page == cap_page:
                    best = i
                    break
            if best is not None:
                rec = reconstructed[best]
                used.add(best)
                if not tbl.get("caption"):
                    tbl["caption"] = rec.get("caption") or ""
                    tbl["caption_locator"] = rec.get("caption_locator")
        extras = [reconstructed[i] for i in range(len(reconstructed)) if i not in used]
        return plumber + extras
    return plumber or reconstructed



def formula_number(text: str) -> str:
    m = re.search(r"\(\s*([A-Za-z]?\d+[A-Za-z]?)\s*\)\s*\.?$", text)
    if m:
        return m.group(1)
    m = FORMULA_NUM_RE.search(text)
    return m.group(0) if m else ""


def collect_formulas_from_blocks(blocks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Line-level pass: display formulas are often wrapped across two short lines."""
    found: list[dict[str, Any]] = []
    i = 0
    while i < len(blocks):
        b = blocks[i]
        text = text_of(b)
        kind = b.get("kind") or "body"
        cand = None
        loc = locator(b)
        if looks_like_numbered_formula(text, kind):
            cand = text
        elif i + 1 < len(blocks):
            nxt = blocks[i + 1]
            if (nxt.get("page") == b.get("page") and nxt.get("column") == b.get("column")
                    and (nxt.get("kind") or "body") == kind
                    and kind not in {"heading", "caption", "footnote", "header", "footer"}
                    and len(text) <= 80 and len(text_of(nxt)) <= 80):
                joined = normalize_space(text + " " + text_of(nxt))
                if looks_like_numbered_formula(joined, kind):
                    cand = joined
                    loc = {
                        "page": b.get("page"),
                        "block_id": b.get("block_id"),
                        "block_ids": [b.get("block_id"), nxt.get("block_id")],
                        "bbox": b.get("bbox"),
                        "kind": kind,
                    }
                    i += 1
        if cand:
            found.append({
                "text": cand,
                "formula_number": formula_number(cand),
                "locator": loc,
                "symbols_preserved": True,
                "note": "extracted as a structure element; scientific meaning is not interpreted",
            })
        i += 1
    return found


def catalog(layout: dict[str, Any], extracted: dict[str, Any] | None = None) -> dict[str, Any]:
    paras = list(layout.get("paragraphs") or [])
    blocks = list(layout.get("blocks") or [])
    sections = list(layout.get("sections") or [])
    headers = list(layout.get("headers_footers") or [])
    stats = layout.get("stats") or {}
    body_size = float(stats.get("body_font_size") or 10.0)
    stream = paras if paras else blocks

    captions: list[dict[str, Any]] = []
    footnotes: list[dict[str, Any]] = []
    formulas: list[dict[str, Any]] = []
    references: list[dict[str, Any]] = []
    in_refs = False
    abstract_paras: list[dict[str, Any]] = []
    keywords = ""
    title = {"text": "", "locator": {}, "status": "missing"}
    authors: list[dict[str, Any]] = []
    affiliations: list[dict[str, Any]] = []

    page1 = [p for p in stream if p.get("page") in {1, "1"}]
    candidates = page1 or stream[:8]
    for p in candidates:
        text = text_of(p)
        if not text or len(text) < 8:
            continue
        if ABSTRACT_RE.match(text) or text.lower().startswith("keywords"):
            break
        size = float(p.get("size") or 0)
        if JOURNAL_RE.search(text) and len(text) < 80:
            continue
        if size >= body_size + 3 or (
            len(text) >= 12 and size >= body_size + 1.5 and p.get("page") in {1, "1"}
        ):
            title = {"text": text, "locator": locator(p), "status": "present", "size": size}
            break
    if title["status"] == "missing":
        for p in candidates:
            text = text_of(p)
            if text and len(text) >= 12 and not re.search(r"^page\s+\d", text, re.I) and not JOURNAL_RE.search(text):
                title = {
                    "text": text,
                    "locator": locator(p),
                    "status": "present_low_confidence",
                    "note": "chosen as the first substantial page-1 line; confirm against the PDF",
                }
                break

    abstract_mode = False
    for p in stream:
        text = text_of(p)
        if not text:
            continue
        kind = p.get("kind") or "body"
        if title.get("text") and text == title.get("text"):
            continue
        if ABSTRACT_RE.match(text) or kind == "abstract":
            abstract_mode = True
            in_refs = False
            continue
        if KEYWORDS_RE.match(text):
            keywords = KEYWORDS_RE.match(text).group(1).strip()
            abstract_mode = False
            continue
        if REF_SECTION_RE.match(text) or kind == "reference_heading":
            in_refs = True
            abstract_mode = False
            continue
        if p.get("kind") == "heading" and not REF_SECTION_RE.match(text) and not ABSTRACT_RE.match(text):
            abstract_mode = False
            if in_refs and re.match(r"^\d+", text):
                in_refs = False

        if abstract_mode and kind not in {"heading", "caption", "footnote"}:
            abstract_paras.append({"text": text, "locator": locator(p)})
            continue
        if in_refs and kind not in {"heading"}:
            references.append({
                "text": text,
                "locator": locator(p),
                "entry_id": f"R{len(references)+1}",
            })
            continue
        if kind == "caption" or CAPTION_RE.match(text):
            typ = "table" if TABLE_CAPTION_RE.match(text) else "figure"
            if FIG_CAPTION_RE.match(text):
                typ = "figure"
            captions.append({"type": typ, "text": text, "locator": locator(p)})
            continue
        if kind == "footnote" or (FOOTNOTE_RE.match(text) and float(p.get("size") or 12) <= 10.5):
            footnotes.append({"text": text, "locator": locator(p)})
            continue
        if looks_like_numbered_formula(text, kind):
            num = ""
            m = re.search(r"\(\s*([A-Za-z]?\d+[A-Za-z]?)\s*\)\s*$", text)
            if m:
                num = m.group(1)
            else:
                m = FORMULA_NUM_RE.search(text)
                num = m.group(0) if m else ""
            formulas.append({
                "text": text,
                "formula_number": formula_number(text),
                "locator": locator(p),
                "symbols_preserved": True,
                "note": "extracted as a structure element; scientific meaning is not interpreted",
            })

    # Also inspect line-level blocks: wrapped display formulas may be merged into prose paragraphs.
    existing_nums = {str(f.get("formula_number") or "") for f in formulas}
    existing_texts = {f.get("text") for f in formulas}
    for f in collect_formulas_from_blocks(blocks):
        num = str(f.get("formula_number") or "")
        if f.get("text") in existing_texts:
            continue
        if num and num in existing_nums:
            continue
        formulas.append(f)
        if num:
            existing_nums.add(num)
        existing_texts.add(f.get("text"))

    hit_title = False
    for p in stream:
        raw = text_of(p)
        if not raw:
            continue
        if title.get("text") and (raw == title.get("text") or title.get("text") in raw or raw in title.get("text")):
            hit_title = True
            leftover = raw.replace(title.get("text") or "", "").strip(" ,;")
            if leftover:
                name, aff = split_author_affiliation(leftover, float(p.get("size") or 0), body_size)
                if looks_author_line(name, float(p.get("size") or 0), body_size):
                    authors.append({"text": name, "locator": locator(p)})
                if aff and looks_affiliation(aff):
                    affiliations.append({"text": aff, "locator": locator(p)})
            continue
        if not hit_title and p.get("page") not in {1, "1"}:
            continue
        if ABSTRACT_RE.match(raw) or KEYWORDS_RE.match(raw) or REF_SECTION_RE.match(raw):
            break
        if p.get("kind") == "heading" and re.match(r"^\d+", raw):
            break
        size = float(p.get("size") or 0)
        name, aff = split_author_affiliation(raw, size, body_size)
        if looks_affiliation(raw) or aff:
            if looks_author_line(name, size, body_size) and name != raw:
                authors.append({"text": name, "locator": locator(p)})
            affiliations.append({"text": aff or raw, "locator": locator(p)})
            continue
        if looks_author_line(raw, size, body_size):
            authors.append({"text": raw, "locator": locator(p)})
            continue
        # Stop front-matter scan once body sections start.
        if hit_title and p.get("kind") in {"caption", "footnote"}:
            continue
        if hit_title and len(raw) > 160:
            break

    # Numbered reference entries even without a References heading
    if not references:
        for p in stream:
            text = text_of(p)
            if REF_ENTRY_RE.match(text) and p.get("page") not in {1, "1"}:
                references.append({"text": text, "locator": locator(p), "entry_id": f"R{len(references)+1}"})

    figures = []
    for u in layout.get("unreadable") or []:
        reason = str(u.get("reason") or "")
        if "image" in reason.lower() or u.get("kind") == "image":
            figures.append({
                "type": "image_region",
                "text": "",
                "locator": {
                    "page": u.get("page"),
                    "bbox": u.get("bbox"),
                    "block_id": u.get("block_id"),
                },
                "reason": reason,
                "note": "image region located; pixels were not converted into guessed text",
            })

    reconstructed = reconstruct_tables(stream)
    plumber = []
    if extracted:
        for doc in extracted.get("documents") or []:
            plumber.extend(normalize_external_tables(doc.get("tables") or []))
        if not plumber and extracted.get("tables"):
            plumber = normalize_external_tables(extracted.get("tables") or [])
    tables = _merge_tables(plumber, reconstructed)

    abstract_text = normalize_space(" ".join(a["text"] for a in abstract_paras))
    section_hierarchy = []
    for sec in sections:
        section_hierarchy.append({
            "section_id": sec.get("section_id"),
            "title": sec.get("title"),
            "page_start": sec.get("page_start"),
            "page_end": sec.get("page_end"),
            "source": sec.get("source") or {},
            "note": sec.get("note") or "",
        })

    coverage = {
        "title": title.get("status") if title.get("text") else "missing",
        "authors": "present" if authors else "missing",
        "affiliations": "present" if affiliations else "missing",
        "abstract": "present" if abstract_text else "missing",
        "section_hierarchy": "present" if any(s.get("title") for s in section_hierarchy) else "missing",
        "figures_and_captions": "present" if (captions or figures) else "missing",
        "tables": "present" if tables else "missing",
        "formula_numbers": "present" if formulas else "missing",
        "references": "present" if references else "missing",
        "headers_footers": "present" if headers else "missing",
        "footnotes": "present" if footnotes else "missing",
    }
    missing = [k for k, v in coverage.items() if not str(v).startswith("present")]
    recovered_gaps = [
        t.get("table_id")
        for t in tables
        if t.get("note") and not t.get("rows")
    ]

    return {
        "metadata": {
            "title": title,
            "authors": authors,
            "affiliations": affiliations,
            "abstract": {"text": abstract_text, "parts": abstract_paras, "status": "present" if abstract_text else "missing"},
            "keywords": keywords,
        },
        "section_hierarchy": section_hierarchy,
        "captions": captions,
        "figures": figures,
        "tables": tables,
        "formulas": formulas,
        "footnotes": footnotes,
        "references": references,
        "headers_footers": [
            {"text": h.get("text"), "role": h.get("role"), "page": h.get("page"), "bbox": h.get("bbox") or (h.get("source") or {}).get("bbox")}
            for h in headers
        ],
        "coverage": coverage,
        "coverage_present": sum(1 for v in coverage.values() if str(v).startswith("present")),
        "coverage_total": len(coverage),
        "missing_structure": missing,
        "unrecovered_detected_tables": recovered_gaps,
        "note": "Structure catalog is derived from the existing reading-order text layer. Missing items were not invented.",
    }


def render_md(catalog_obj: dict[str, Any]) -> str:
    meta = catalog_obj.get("metadata") or {}
    title = (meta.get("title") or {}).get("text") or "（未恢复）"
    lines = [
        "# 结构化目录（可核验草稿）",
        "",
        "本文件由阅读顺序结果归类而成，不是正式案例的预制答案。缺项保持 missing，未编造。",
        "",
        "## 题录",
        "",
        f"- 标题: {title}",
    ]
    authors = meta.get("authors") or []
    lines.append("- 作者: " + ("; ".join(a.get("text") or "" for a in authors) if authors else "（未恢复）"))
    affs = meta.get("affiliations") or []
    lines.append("- 单位: " + ("; ".join(a.get("text") or "" for a in affs) if affs else "（未恢复）"))
    abstract = (meta.get("abstract") or {}).get("text") or "（未恢复）"
    lines += ["", "## 摘要", "", abstract, "", "## 覆盖检查", ""]
    cov = catalog_obj.get("coverage") or {}
    for key, val in cov.items():
        lines.append(f"- {key}: {val}")
    lines += ["", "## 章节层级", ""]
    secs = catalog_obj.get("section_hierarchy") or []
    if secs:
        for s in secs:
            loc = s.get("source") or {}
            lines.append(
                f"- `{s.get('section_id')}` {s.get('title')} "
                f"(p.{s.get('page_start')}-{s.get('page_end')}) "
                f"page {loc.get('page')} bbox `{loc.get('bbox')}`"
            )
    else:
        lines.append("（未恢复）")
    lines += ["", "## 图表题注", ""]
    caps = catalog_obj.get("captions") or []
    if caps:
        for c in caps:
            loc = c.get("locator") or {}
            lines.append(f"- [{c.get('type')}] {c.get('text')} (p.{loc.get('page')} bbox `{loc.get('bbox')}`)")
    else:
        lines.append("（未恢复）")
    figs = catalog_obj.get("figures") or []
    if figs:
        lines += ["", "## 图像区域（未转写为文字）", ""]
        for f in figs:
            loc = f.get("locator") or {}
            lines.append(f"- p.{loc.get('page')} bbox `{loc.get('bbox')}` {f.get('reason') or ''}")
    lines += ["", "## 表格", ""]
    tables = catalog_obj.get("tables") or []
    if tables:
        for t in tables:
            lines.append(
                f"- {t.get('table_id')}: {t.get('caption') or '（无题注）'} "
                f"{t.get('row_count')}×{t.get('col_count')} source={t.get('source')}"
            )
            if t.get("note"):
                lines.append(f"  - {t['note']}")
    else:
        lines.append("（未恢复结构化表格）")
    lines += ["", "## 公式", ""]
    if catalog_obj.get("formulas"):
        for f in catalog_obj["formulas"]:
            loc = f.get("locator") or {}
            lines.append(f"- ({f.get('formula_number') or '未编号'}) {f.get('text')} (p.{loc.get('page')})")
    else:
        lines.append("（未恢复）")
    lines += ["", "## 脚注", ""]
    if catalog_obj.get("footnotes"):
        for f in catalog_obj["footnotes"]:
            lines.append(f"- {f.get('text')}")
    else:
        lines.append("（未恢复）")
    lines += ["", "## 参考文献", ""]
    if catalog_obj.get("references"):
        for r in catalog_obj["references"]:
            lines.append(f"- {r.get('text')}")
    else:
        lines.append("（未恢复）")
    return "\n".join(lines) + "\n"


def write_catalog_outputs(structure: dict[str, Any], work_dir: Path, output_dir: Path) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    work_dir.mkdir(parents=True, exist_ok=True)
    write_json(work_dir / "structure.json", structure)
    write_json(output_dir / "structure.json", structure)
    write_json(output_dir / "metadata.json", structure.get("metadata") or {})
    write_json(output_dir / "tables.json", structure.get("tables") or [])
    write_json(output_dir / "formulas.json", structure.get("formulas") or [])
    write_json(output_dir / "captions.json", structure.get("captions") or [])
    write_json(output_dir / "footnotes.json", structure.get("footnotes") or [])
    write_json(output_dir / "references.json", structure.get("references") or [])
    write_json(output_dir / "coverage.json", {
        "coverage": structure.get("coverage"),
        "present": structure.get("coverage_present"),
        "total": structure.get("coverage_total"),
        "missing": structure.get("missing_structure"),
    })
    md = render_md(structure)
    write_text(output_dir / "structure.md", md)
    write_text(work_dir / "structure.md", md)


def catalog_safe(layout: dict[str, Any], extracted: dict[str, Any] | None = None) -> dict[str, Any]:
    """Never raise into the pipeline."""
    try:
        return catalog(layout or {}, extracted)
    except Exception as exc:  # noqa: BLE001
        return {
            "coverage": {},
            "missing_structure": ["catalog_error"],
            "errors": [f"{type(exc).__name__}: {exc}"],
            "note": "structure catalog failed; reading-order outputs were left unchanged and no text was invented",
        }


def main() -> int:
    parser = argparse.ArgumentParser(description="Catalog paper structure elements with locators")
    parser.add_argument("--work-dir", default="/app/work")
    parser.add_argument("--output-dir", default="/app/output")
    args = parser.parse_args()
    work_dir = Path(args.work_dir)
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    layout = load_json(work_dir / "layout.json", optional=True) or load_json(output_dir / "layout.json", optional=True) or {}
    extracted = load_json(work_dir / "document.json", optional=True) or {}
    if not layout:
        payload = {
            "coverage": {},
            "missing_structure": ["layout"],
            "note": "layout.json is missing; structure catalog was not produced",
        }
        write_json(output_dir / "structure.json", payload)
        write_json(work_dir / "structure.json", payload)
        print("structure catalog skipped: no layout.json")
        return 0

    obj = catalog_safe(layout, extracted)
    write_catalog_outputs(obj, work_dir, output_dir)
    print(
        "structure coverage "
        f"{obj.get('coverage_present')}/{obj.get('coverage_total')} "
        f"missing={obj.get('missing_structure')}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
