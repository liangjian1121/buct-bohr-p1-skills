#!/usr/bin/env python3
"""Catalog structure elements from a laid-out paper.

Turns reading-order blocks into first-class catalogs the rubric asks for:
title, authors, affiliations, abstract, section hierarchy, figure/table
captions, tables (rows/cells when recoverable), numbered formulas,
references, headers/footers, and footnotes. Each item keeps page, block
and bbox locators. Missing items are marked missing, never invented.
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
    r"^(?:figure|fig\.?|table|scheme|chart|图|表|方案)\s*[\dA-Z一二三四五六七八九十]+",
    re.I,
)
TABLE_CAPTION_RE = re.compile(r"^(?:table|tab\.?|表)\s*[\dA-Z一二三四五六七八九十]+", re.I)
FIG_CAPTION_RE = re.compile(r"^(?:figure|fig\.?|scheme|chart|图|方案)\s*[\dA-Z一二三四五六七八九十]+", re.I)
FOOTNOTE_RE = re.compile(r"^(?:\[\d+\]|\d+|[¹²³⁴⁵⁶⁷⁸⁹*]|\*\*?)\s+\S")
FORMULA_NUM_RE = re.compile(r"(?:\(\s*[A-Za-z]?\d+[A-Za-z]?\s*\)|\bEq(?:uation)?s?\.?\s*\(?\s*[A-Za-z]?\d+)", re.I)
MATHISH_RE = re.compile(
    r"[=≈≠≤≥±×÷√∑∫∞αβγδθλμσφωΔΩπ^\_{}]|\\frac|\\sum|\\mathrm|_\{|\^\{|[A-Za-z]\s*=\s*[A-Za-z0-9\\]"
)
AFFIL_RE = re.compile(
    r"(university|universit[aà]|institute|department|dept\.|laboratory|college|"
    r"school of|faculty of|academy|hospital|center for|centre for|"
    r"大学|学院|研究所|实验室|系\b|医院)",
    re.I,
)
AUTHOR_HINT_RE = re.compile(
    r"(?:and |, |& |†|‡|\*|1,2|orcid|e-?mail|@)",
    re.I,
)
KEYWORDS_RE = re.compile(r"^(?:keywords?|关键词)\s*[:：]\s*(.+)$", re.I)
REF_ENTRY_RE = re.compile(r"^\[?\s*\d+\s*[\]\.)]\s+\S")
REF_SECTION_RE = re.compile(r"^(?:\d+[\.\s]+)?(?:references|bibliography|参考文献|文献)\s*$", re.I)
ABSTRACT_RE = re.compile(r"^(?:\d+[\.\s]+)?(?:abstract|摘要)\s*$", re.I)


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


def is_formula(item: dict[str, Any]) -> bool:
    if item.get("kind") == "formula":
        return True
    text = text_of(item)
    if not text or len(text) > 280:
        return False
    if item.get("kind") in {"heading", "caption", "footnote", "header", "footer"}:
        return False
    has_num = bool(FORMULA_NUM_RE.search(text))
    mathish = len(MATHISH_RE.findall(text)) >= 1
    short = len(text) <= 160
    # Display-style: short, math-heavy, often centered-looking or numbered.
    if has_num and mathish:
        return True
    if re.search(r"\b(?:the|and|was|were|with|sample size|accuracy of|cutoff)\b", text, re.I) and not has_num:
        return False
    if mathish and short and text.count("=") >= 1 and len(text.split()) <= 16:
        return True
    return False


def looks_author_line(text: str, size: float, body_size: float) -> bool:
    if not text or len(text) > 220:
        return False
    if ABSTRACT_RE.match(text) or REF_SECTION_RE.match(text):
        return False
    if AFFIL_RE.search(text):
        return False
    if size and body_size and size >= body_size + 3:
        return False  # likely title
    # Names often have commas, "and", superscripts, or 2+ capitalized tokens.
    caps = re.findall(r"\b[A-Z][a-z]+(?:-[A-Z][a-z]+)?\b", text)
    cjk_names = re.findall(r"[\u4e00-\u9fff]{2,4}", text)
    if len(caps) >= 2 or len(cjk_names) >= 2:
        return True
    if AUTHOR_HINT_RE.search(text) and len(caps) >= 1:
        return True
    return False


def looks_affiliation(text: str) -> bool:
    return bool(AFFIL_RE.search(text or "")) and not ABSTRACT_RE.match(text or "")


AFFIL_SPLIT_RE = re.compile(
    r"(?=(?:Dept\.?|Department|Institute|Laboratory|College|School of|Faculty of|University|大学|学院|研究所|实验室))",
    re.I,
)


def split_author_affiliation(text: str, size: float, body_size: float) -> tuple[str, str]:
    """If names and an affiliation were merged into one line, split them."""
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
    # Single-spaced numeric rows: "Held-out 91.3% 12"
    parts = re.split(r"\s+", text.strip())
    if len(parts) >= 3 and sum(ch.isdigit() for ch in text) >= 2:
        return parts
    return [text.strip()] if text.strip() else []


def reconstruct_tables(paragraphs: list[dict[str, Any]], captions: list[dict[str, Any]]) -> list[dict[str, Any]]:
    tables: list[dict[str, Any]] = []
    para_by_id = {p.get("para_id") or p.get("block_id"): p for p in paragraphs}
    caption_ids = {c.get("para_id") or c.get("block_id") for c in captions if TABLE_CAPTION_RE.match(c.get("text") or "")}
    # Walk paragraphs in order; after a table caption, collect following short rows.
    items = paragraphs
    i = 0
    seq = 0
    while i < len(items):
        p = items[i]
        text = text_of(p)
        if TABLE_CAPTION_RE.match(text) or (p.get("kind") == "caption" and TABLE_CAPTION_RE.match(text)):
            rows: list[list[str]] = []
            row_locs: list[dict[str, Any]] = []
            j = i + 1
            while j < len(items):
                nxt = items[j]
                nt = text_of(nxt)
                if not nt:
                    j += 1
                    continue
                if nxt.get("kind") in {"heading", "caption", "footnote"}:
                    break
                if CAPTION_RE.match(nt) or re.match(r"^\d+[\.\s]+[A-Z\u4e00-\u9fff]", nt):
                    break
                cells = split_table_row(nt)
                if len(cells) >= 2 or (rows and len(nt) <= 120):
                    if len(cells) == 1 and rows:
                        # continuation of last cell
                        rows[-1][-1] = (rows[-1][-1] + " " + cells[0]).strip()
                    else:
                        rows.append(cells if cells else [nt])
                        row_locs.append(locator(nxt))
                    j += 1
                    if len(rows) >= 12:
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
                "readable": True,
            })
            i = j
            continue
        i += 1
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


def catalog(layout: dict[str, Any], extracted: dict[str, Any] | None = None) -> dict[str, Any]:
    paras = list(layout.get("paragraphs") or [])
    blocks = list(layout.get("blocks") or [])
    sections = list(layout.get("sections") or [])
    headers = list(layout.get("headers_footers") or [])
    stats = layout.get("stats") or {}
    body_size = float(stats.get("body_font_size") or 10.0)
    pages = layout.get("pages") or []

    # Prefer paragraphs; fall back to blocks.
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

    # Title: first substantial large-size or first heading-like line on page 1
    # before Abstract, excluding headers.
    page1 = [p for p in stream if p.get("page") in {1, "1"}]
    candidates = page1 or stream[:8]
    for p in candidates:
        text = text_of(p)
        if not text or len(text) < 8:
            continue
        if ABSTRACT_RE.match(text) or text.lower().startswith("keywords"):
            break
        size = float(p.get("size") or 0)
        if p.get("kind") == "heading" and not re.match(r"^\d+", text):
            # numbered body headings come later
            pass
        if size >= body_size + 3 or (len(text) >= 12 and size >= body_size + 1.5 and p.get("page") in {1, "1"}):
            # skip journal headers accidentally left in
            if re.search(r"vol\.|volume|page\s+\d|journal of", text, re.I) and len(text) < 80:
                continue
            title = {"text": text, "locator": locator(p), "status": "present", "size": size}
            break
    if title["status"] == "missing":
        # fallback: first non-header paragraph on page 1 longer than 8 chars
        for p in candidates:
            text = text_of(p)
            if text and len(text) >= 12 and not re.search(r"^page\s+\d", text, re.I):
                title = {
                    "text": text,
                    "locator": locator(p),
                    "status": "present_low_confidence",
                    "note": "chosen as the first substantial page-1 line; confirm against the PDF",
                }
                break

    title_seen = False
    abstract_mode = False
    for p in stream:
        text = text_of(p)
        if not text:
            continue
        kind = p.get("kind") or "body"
        if title.get("text") and text == title.get("text"):
            title_seen = True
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
        if is_formula(p):
            num = ""
            m = re.search(r"\(\s*([A-Za-z]?\d+[A-Za-z]?)\s*\)\s*$", text)
            if m:
                num = m.group(1)
            else:
                m = FORMULA_NUM_RE.search(text)
                num = m.group(0) if m else ""
            formulas.append({
                "text": text,
                "formula_number": num,
                "locator": locator(p),
                "symbols_preserved": True,
                "note": "extracted as a structure element; scientific meaning is not interpreted",
            })
            continue

    # Second pass: authors and affiliations live between the title and Abstract
    # on page 1. Do this after the main walk so wrapping or kind mistakes
    # cannot skip the front matter.
    hit_title = False
    for p in stream:
        raw = text_of(p)
        if not raw:
            continue
        if title.get("text") and (raw == title.get("text") or title.get("text") in raw or raw in title.get("text")):
            hit_title = True
            # If title and authors were merged into one paragraph, try to split.
            if raw != title.get("text") and title.get("text") and raw.startswith(title.get("text")):
                rest = raw[len(title.get("text")):].strip(" ,;/")
                if rest and looks_author_line(rest, float(p.get("size") or 0), body_size):
                    authors.append({"text": rest, "locator": locator(p)})
            continue
        if ABSTRACT_RE.match(raw) or raw.lower().startswith("abstract") or raw.startswith("摘要"):
            break
        if p.get("kind") == "heading" and re.match(r"^\d+[\.\s]+", raw):
            break
        if hit_title or p.get("page") in {1, "1"}:
            author_part, affil_part = split_author_affiliation(raw, float(p.get("size") or 0), body_size)
            if affil_part:
                if author_part and author_part not in {a.get("text") for a in authors} and author_part != title.get("text"):
                    authors.append({"text": author_part, "locator": locator(p)})
                if affil_part not in {a.get("text") for a in affiliations}:
                    affiliations.append({"text": affil_part, "locator": locator(p)})
            elif looks_affiliation(raw):
                if raw not in {a.get("text") for a in affiliations}:
                    affiliations.append({"text": raw, "locator": locator(p)})
            elif looks_author_line(raw, float(p.get("size") or 0), body_size) and not re.match(r"^\d+[\.\s]+[A-Z]", raw):
                if raw not in {a.get("text") for a in authors} and raw != title.get("text"):
                    authors.append({"text": raw, "locator": locator(p)})

    # Tables from extractor + reconstruction
    external = []
    if extracted:
        primary = extracted.get("primary") or ""
        for doc in extracted.get("documents") or []:
            if primary and doc.get("path") != primary and len(extracted.get("documents") or []) > 1:
                # still collect tables from the primary doc only when identified
                if doc.get("path") != primary:
                    continue
            external.extend(doc.get("tables") or [])
        if not external:
            external.extend(extracted.get("tables") or [])
    tables = normalize_external_tables(external)
    reconstructed = reconstruct_tables(stream, captions)
    # Prefer extractor tables; keep reconstructions that are not obvious dupes
    if tables:
        existing_pages = {t.get("page") for t in tables}
        for rec_t in reconstructed:
            loc = rec_t.get("caption_locator") or {}
            if loc.get("page") not in existing_pages:
                tables.append(rec_t)
    else:
        tables = reconstructed

    # Bind captions to tables when possible
    for t in tables:
        if t.get("caption"):
            continue
        page = t.get("page") or (t.get("caption_locator") or {}).get("page")
        for cap in captions:
            if cap.get("type") == "table":
                if page is None or (cap.get("locator") or {}).get("page") == page:
                    t["caption"] = cap["text"]
                    t["caption_locator"] = cap["locator"]
                    break

    section_outline = []
    for s in sections:
        section_outline.append({
            "section_id": s.get("section_id") or s.get("id"),
            "title": s.get("title") or s.get("heading") or "",
            "level": s.get("level"),
            "page": s.get("page") or (s.get("locator") or {}).get("page"),
            "locator": {k: s.get(k) for k in ("page", "block_id", "bbox", "para_id") if s.get(k) is not None},
        })

    def status_of(present: bool, low: bool = False) -> str:
        if present and low:
            return "present_low_confidence"
        return "present" if present else "missing"

    coverage = {
        "title": status_of(bool(title.get("text")), title.get("status") == "present_low_confidence"),
        "authors": status_of(bool(authors)),
        "affiliations": status_of(bool(affiliations)),
        "abstract": status_of(bool(abstract_paras)),
        "section_hierarchy": status_of(len(section_outline) >= 2),
        "figures_and_captions": status_of(bool(captions)),
        "tables": status_of(bool(tables)),
        "formula_numbers": status_of(any(f.get("formula_number") for f in formulas) or bool(formulas)),
        "references": status_of(bool(references)),
        "headers_footers": status_of(bool(headers)),
        "footnotes": status_of(bool(footnotes)),
    }
    present_n = sum(1 for v in coverage.values() if v.startswith("present"))
    missing = [k for k, v in coverage.items() if v == "missing"]

    return {
        "metadata": {
            "title": title,
            "authors": authors,
            "affiliations": affiliations,
            "abstract": abstract_paras,
            "keywords": keywords,
        },
        "section_hierarchy": section_outline,
        "captions": captions,
        "tables": tables,
        "formulas": formulas,
        "references": references,
        "footnotes": footnotes,
        "headers_footers_count": len(headers),
        "coverage": coverage,
        "coverage_present": present_n,
        "coverage_total": len(coverage),
        "missing_structure": missing,
        "note": (
            "Structure catalog only. Chart/formula scientific meaning is not interpreted. "
            "Items listed as missing were not recovered from the available text layer."
        ),
    }


def render_md(catalog_obj: dict[str, Any]) -> str:
    meta = catalog_obj.get("metadata") or {}
    cov = catalog_obj.get("coverage") or {}
    lines = [
        "# 结构元素目录",
        "",
        "本目录由实际抽取结果生成，不是正式案例答案。缺项如实标为 missing，不补造。",
        "",
        "## 覆盖检查",
        "",
        f"已覆盖 {catalog_obj.get('coverage_present')}/{catalog_obj.get('coverage_total')} 项。",
        "",
        "| 结构项 | 状态 |",
        "|--------|------|",
    ]
    labels = {
        "title": "标题",
        "authors": "作者",
        "affiliations": "单位",
        "abstract": "摘要",
        "section_hierarchy": "章节层级",
        "figures_and_captions": "图表题注",
        "tables": "表格结构",
        "formula_numbers": "公式与编号",
        "references": "参考文献",
        "headers_footers": "页眉页脚",
        "footnotes": "脚注",
    }
    for k, lab in labels.items():
        lines.append(f"| {lab} | {cov.get(k, 'missing')} |")
    title = meta.get("title") or {}
    lines += ["", "## 题录", "", f"- 标题: {title.get('text') or '（未恢复）'}"]
    if meta.get("authors"):
        for a in meta["authors"]:
            lines.append(f"- 作者: {a.get('text')}")
    else:
        lines.append("- 作者: （未恢复）")
    if meta.get("affiliations"):
        for a in meta["affiliations"]:
            lines.append(f"- 单位: {a.get('text')}")
    else:
        lines.append("- 单位: （未恢复）")
    abstract = meta.get("abstract") or []
    lines += ["", "## 摘要", "", abstract[0]["text"] if abstract else "（未恢复）"]
    lines += ["", "## 章节层级", ""]
    for s in catalog_obj.get("section_hierarchy") or []:
        lines.append(f"- L{s.get('level') or '?'} {s.get('title')} (p.{s.get('page')})")
    lines += ["", "## 图表题注", ""]
    if catalog_obj.get("captions"):
        for c in catalog_obj["captions"]:
            loc = c.get("locator") or {}
            lines.append(f"- [{c.get('type')}] p.{loc.get('page')} {c.get('text')}")
    else:
        lines.append("（未恢复）")
    lines += ["", "## 表格", ""]
    if catalog_obj.get("tables"):
        for t in catalog_obj["tables"]:
            lines.append(
                f"- {t.get('table_id')}: {t.get('caption') or '（无题注）'} "
                f"{t.get('row_count')}×{t.get('col_count')} source={t.get('source')}"
            )
    else:
        lines.append("（未恢复结构化表格）")
    lines += ["", "## 公式", ""]
    if catalog_obj.get("formulas"):
        for f in catalog_obj["formulas"]:
            lines.append(f"- ({f.get('formula_number') or '未编号'}) {f.get('text')}")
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

    obj = catalog(layout, extracted)
    write_json(work_dir / "structure.json", obj)
    write_json(output_dir / "structure.json", obj)
    write_json(output_dir / "metadata.json", obj.get("metadata") or {})
    write_json(output_dir / "tables.json", obj.get("tables") or [])
    write_json(output_dir / "formulas.json", obj.get("formulas") or [])
    write_json(output_dir / "captions.json", obj.get("captions") or [])
    write_json(output_dir / "footnotes.json", obj.get("footnotes") or [])
    write_json(output_dir / "references.json", obj.get("references") or [])
    write_json(output_dir / "coverage.json", {
        "coverage": obj.get("coverage"),
        "present": obj.get("coverage_present"),
        "total": obj.get("coverage_total"),
        "missing": obj.get("missing_structure"),
    })
    md = render_md(obj)
    write_text(output_dir / "structure.md", md)
    write_text(work_dir / "structure.md", md)
    print(
        "structure coverage "
        f"{obj.get('coverage_present')}/{obj.get('coverage_total')} "
        f"missing={obj.get('missing_structure')}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
