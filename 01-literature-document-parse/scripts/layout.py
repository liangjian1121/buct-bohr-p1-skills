#!/usr/bin/env python3
"""Multi-column reading order, header/footer stripping, and section structure.

Operates on already-extracted spans with page/block bounding boxes.
Does not invent text. Header/footer lines are removed from the body and
recorded. Unreadable spans stay marked.
"""
from __future__ import annotations

import json
import re
from collections import Counter
from pathlib import Path
from typing import Any

import sys

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from common import load_json, normalize_space  # noqa: E402

PAGE_NUM_RE = re.compile(
    r"^(?:page\s*)?\d+(?:\s*(?:/|of|共|／)\s*\d+)?$|^[-–—]?\s*\d+\s*[-–—]?$",
    re.I,
)
CAPTION_RE = re.compile(
    r"^(?:figure|fig\.?|table|scheme|chart|图|表|方案)\s*[\dA-Z一二三四五六七八九十]+",
    re.I,
)
FOOTNOTE_START_RE = re.compile(r"^(?:\[\d+\]|\d+|[¹²³⁴⁵⁶⁷⁸⁹*]|\*\*?)\s+\S")

FORMULA_NUM_RE = re.compile(
    r"(?:\(\s*[A-Za-z]?\d+[A-Za-z]?\s*\)|\bEq(?:uation)?s?\.?\s*\(?\s*[A-Za-z]?\d+)",
    re.I,
)
MATHISH_RE = re.compile(
    r"[=≈≠≤≥±×÷√∑∫∞αβγδεθλμσφωΔΩπ^_]|\\frac|\\sum|[A-Za-z]\s*=\s*"
)
REF_HEADING_RE = re.compile(r"^(?:\d+[\.\s]+)?(?:references|bibliography|参考文献)\s*$", re.I)


def looks_like_formula(text: str, kind: str, size: float, body_size: float) -> bool:
    if kind in {"caption", "footnote", "heading", "header", "footer"}:
        return False
    t = text or ""
    if not t or len(t) > 280:
        return False
    has_num = bool(FORMULA_NUM_RE.search(t))
    mathish = bool(MATHISH_RE.search(t))
    if has_num and mathish:
        return True
    # Reject ordinary prose that merely contains a measurement like "n = 12".
    if re.search(r"\b(?:the|and|was|were|with|sample size|accuracy of|cutoff)\b", t, re.I) and not has_num:
        return False
    if mathish and t.count("=") >= 1 and len(t) <= 80 and len(t.split()) <= 16:
        return True
    return False

# Heading patterns are also listed in resources/heading_patterns.json; keep a
# conservative built-in copy so the algorithm still runs if the resource is absent.
BUILTIN_HEADING_RE = re.compile(
    r"^(?:"
    r"(?:abstract|keywords?|introduction|related\s+works?|background|"
    r"materials?(?:\s+and\s+methods)?|methods?(?:\s+and\s+materials)?|"
    r"experimental(?:\s+section)?|experiments?|results?(?:\s+and\s+discussion)?|"
    r"discussion|conclusions?|acknowledg?e?ments?|references|bibliography|"
    r"appendix(?:es|ices)?|supporting\s+information|supplementary(?:\s+information)?|"
    r"摘要|关键词|引言|前言|绪论|相关工作|背景|材料与方法|方法|实验|"
    r"结果与讨论|结果|讨论|结论|总结|致谢|参考文献|附录)"
    r"|\d+(?:\.\d+){0,3}\s+[A-Z\u4e00-\u9fff].{0,80}"
    r"|[IVXLCM]{1,6}\.\s+[A-Z\u4e00-\u9fff].{0,80}"
    r")\s*$",
    re.I,
)


def load_heading_patterns(resource_dir: Path | None = None) -> re.Pattern[str]:
    candidates = []
    if resource_dir:
        candidates.append(Path(resource_dir) / "heading_patterns.json")
    candidates.append(SCRIPT_DIR.parent / "resources" / "heading_patterns.json")
    for path in candidates:
        if not path.is_file():
            continue
        try:
            data = load_json(path)
        except Exception:
            continue
        pats = data.get("patterns") if isinstance(data, dict) else data
        if isinstance(pats, list) and pats:
            try:
                return re.compile("|".join(f"(?:{p})" for p in pats), re.I)
            except re.error:
                continue
    return BUILTIN_HEADING_RE


def _norm_header(text: str) -> str:
    t = normalize_space(text).lower()
    t = re.sub(r"\d+", "#", t)
    t = re.sub(r"[^\w\u4e00-\u9fff# ]+", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def group_lines(
    spans: list[dict[str, Any]],
    y_tol: float | None = None,
    page_width: float | None = None,
) -> list[dict[str, Any]]:
    """Cluster spans into visual lines (same page, overlapping y).

    Spans that share a baseline but are separated by a wide horizontal gap
    stay on different lines so a left and right column are not glued together.
    """
    usable = [s for s in spans if s.get("text") is not None]
    if not usable:
        return []
    sizes = [float(s.get("size") or 0) for s in usable if s.get("size")]
    median_size = sorted(sizes)[len(sizes) // 2] if sizes else 10.0
    tol = y_tol if y_tol is not None else max(2.0, median_size * 0.35)
    gap_thresh = max(median_size * 1.8, (page_width or 612.0) * 0.05, 16.0)

    remaining = sorted(
        usable,
        key=lambda s: (float(s.get("y0") or 0), float(s.get("x0") or 0)),
    )
    lines: list[dict[str, Any]] = []
    while remaining:
        seed = remaining.pop(0)
        y0, y1 = float(seed.get("y0") or 0), float(seed.get("y1") or seed.get("y0") or 0)
        mid = (y0 + y1) / 2.0
        members = [seed]
        kept = []
        for s in remaining:
            sy0, sy1 = float(s.get("y0") or 0), float(s.get("y1") or s.get("y0") or 0)
            smid = (sy0 + sy1) / 2.0
            overlap = min(y1, sy1) - max(y0, sy0)
            height = max(min(y1 - y0, sy1 - sy0), 1.0)
            if abs(smid - mid) <= tol or overlap > 0.4 * height:
                members.append(s)
                y0, y1 = min(y0, sy0), max(y1, sy1)
                mid = (y0 + y1) / 2.0
            else:
                kept.append(s)
        remaining = kept
        members.sort(key=lambda s: float(s.get("x0") or 0))
        clusters: list[list[dict[str, Any]]] = []
        current: list[dict[str, Any]] = []
        last_x1 = None
        for s in members:
            x0s = float(s.get("x0") or 0)
            if current and last_x1 is not None and (x0s - last_x1) >= gap_thresh:
                clusters.append(current)
                current = []
            current.append(s)
            last_x1 = float(s.get("x1") or x0s)
        if current:
            clusters.append(current)
        for group in clusters:
            parts: list[str] = []
            last_x1 = None
            for s in group:
                piece = s.get("text") or ""
                if last_x1 is not None:
                    gap = float(s.get("x0") or 0) - last_x1
                    space_w = max(float(s.get("size") or median_size) * 0.25, 1.0)
                    if parts and not parts[-1].endswith(" ") and piece and not piece.startswith(" ") and gap >= space_w:
                        parts.append(" ")
                parts.append(piece)
                last_x1 = float(s.get("x1") or last_x1 or 0)
            text = normalize_space("".join(parts))
            readable = all(s.get("readable", True) for s in group) and bool(text)
            reasons = [s.get("reason") for s in group if not s.get("readable", True) and s.get("reason")]
            x0 = min(float(s.get("x0") or 0) for s in group)
            x1 = max(float(s.get("x1") or 0) for s in group)
            size = max(float(s.get("size") or 0) for s in group)
            lines.append({
                "text": text,
                "x0": x0,
                "y0": min(float(s.get("y0") or 0) for s in group),
                "x1": x1,
                "y1": max(float(s.get("y1") or 0) for s in group),
                "size": size,
                "font": group[0].get("font") or "",
                "readable": readable,
                "reason": reasons[0] if reasons else "",
                "span_count": len(group),
            })
    lines.sort(key=lambda ln: (ln["y0"], ln["x0"]))
    return lines


def detect_headers_footers(pages: list[dict[str, Any]]) -> dict[str, Any]:
    """Find repeating top/bottom lines across pages."""
    n = len(pages)
    top_bag: Counter[str] = Counter()
    bot_bag: Counter[str] = Counter()
    records: list[dict[str, Any]] = []
    for page in pages:
        h = float(page.get("page_height") or 0) or 792.0
        top_band = h * 0.10
        bot_start = h * 0.90
        # also a slightly larger band for short pages
        lines = page.get("lines") or []
        for ln in lines:
            key = _norm_header(ln.get("text") or "")
            if not key or len(key) > 180:
                continue
            y0, y1 = ln["y0"], ln["y1"]
            role = None
            if y1 <= top_band or y0 <= h * 0.08:
                role = "header"
                top_bag[key] += 1
            elif y0 >= bot_start or y1 >= h * 0.92:
                role = "footer"
                bot_bag[key] += 1
            if role:
                records.append({"page": page["page"], "role": role, "key": key, "text": ln["text"], "bbox": [ln["x0"], ln["y0"], ln["x1"], ln["y1"]]})

    min_repeat = 2 if n >= 2 else 3  # on a 1-page doc, only strip obvious page numbers
    header_keys = {k for k, c in top_bag.items() if c >= min_repeat}
    footer_keys = {k for k, c in bot_bag.items() if c >= min_repeat}

    stripped: list[dict[str, Any]] = []
    for page in pages:
        h = float(page.get("page_height") or 0) or 792.0
        keep = []
        for ln in page.get("lines") or []:
            key = _norm_header(ln.get("text") or "")
            y0, y1 = ln["y0"], ln["y1"]
            in_top = y1 <= h * 0.12
            in_bot = y0 >= h * 0.88
            text_stripped = normalize_space(ln.get("text") or "")
            is_page_num = bool(PAGE_NUM_RE.match(text_stripped)) and (in_top or in_bot)
            role = None
            if in_top and (key in header_keys or is_page_num):
                role = "header"
            elif in_bot and (key in footer_keys or is_page_num):
                role = "footer"
            if role:
                item = {
                    "page": page["page"],
                    "role": role,
                    "text": ln["text"],
                    "bbox": [round(ln["x0"], 3), round(ln["y0"], 3), round(ln["x1"], 3), round(ln["y1"], 3)],
                    "block_id": "",
                }
                stripped.append(item)
                ln["role"] = role
            else:
                ln["role"] = "body"
                keep.append(ln)
        page["body_lines"] = keep
        page["stripped_lines"] = [ln for ln in (page.get("lines") or []) if ln.get("role") in {"header", "footer"}]
    return {
        "header_keys": sorted(header_keys),
        "footer_keys": sorted(footer_keys),
        "stripped": stripped,
    }


def detect_columns(page: dict[str, Any], min_gutter_frac: float = 0.06) -> dict[str, Any]:
    """Find a vertical gutter from x0 gaps and assign column boxes.

    Full-width title/abstract/caption lines are ignored during detection so
    they cannot fill the gutter. Histogram coverage is used only as a backup.
    """
    w = float(page.get("page_width") or 0) or 612.0
    lines = [ln for ln in (page.get("body_lines") or page.get("lines") or [])]
    info = {"column_count": 1, "gutters": [], "columns": [{"id": "col1", "x0": 0.0, "x1": w}]}
    if not lines:
        page["column_info"] = info
        return info

    nonwide = [ln for ln in lines if (ln["x1"] - ln["x0"]) < 0.55 * w]
    probe = nonwide if len(nonwide) >= 4 else lines
    xs = sorted(ln["x0"] for ln in probe)
    best_gap = 0.0
    gap_at: tuple[float, float] | None = None
    for a, b in zip(xs, xs[1:]):
        gap = b - a
        mid = (a + b) / 2.0
        if 0.16 * w < mid < 0.84 * w and gap > best_gap:
            best_gap = gap
            gap_at = (a, b)

    if gap_at and best_gap >= max(min_gutter_frac * w, 20.0):
        left_x0_max, right_x0_min = gap_at
        mid_g = (left_x0_max + right_x0_min) / 2.0
        left_lines = [ln for ln in probe if ln["x0"] <= left_x0_max + 1 and ln["x1"] <= mid_g + 0.06 * w]
        right_lines = [ln for ln in probe if ln["x0"] >= right_x0_min - 1]
        if len(left_lines) >= 2 and len(right_lines) >= 2:
            col1_x0 = min(ln["x0"] for ln in left_lines)
            col1_x1 = max(ln["x1"] for ln in left_lines)
            col2_x0 = min(ln["x0"] for ln in right_lines)
            col2_x1 = max(ln["x1"] for ln in right_lines)
            info = {
                "column_count": 2,
                "gutters": [{"x0": min(col1_x1, col2_x0), "x1": max(col1_x1, col2_x0)}],
                "columns": [
                    {"id": "col1", "x0": col1_x0, "x1": col1_x1},
                    {"id": "col2", "x0": col2_x0, "x1": col2_x1},
                ],
            }
            page["column_info"] = info
            return info

    # Backup: coverage histogram on narrow lines only (width <= 0.42 of the page).
    narrow = [ln for ln in lines if (ln["x1"] - ln["x0"]) <= 0.42 * w]
    probe = narrow if len(narrow) >= 4 else probe
    bins = 200
    coverage = [0] * bins

    def bin_x(x: float) -> int:
        return min(max(int(x / w * bins), 0), bins - 1)

    for ln in probe:
        a, b = bin_x(ln["x0"]), bin_x(ln["x1"])
        if b <= a:
            b = min(a + 1, bins - 1)
        for i in range(a, b):
            coverage[i] += 1
    min_gutter = max(int(bins * min_gutter_frac), 4)
    margin = max(int(bins * 0.08), 2)
    gutters: list[tuple[int, int]] = []
    i = margin
    while i < bins - margin:
        if coverage[i] == 0:
            j = i
            while j < bins - margin and coverage[j] == 0:
                j += 1
            if (j - i) >= min_gutter:
                gutters.append((i, j))
            i = j
        else:
            i += 1
    used = [i for i, c in enumerate(coverage) if c > 0]
    if not used:
        page["column_info"] = info
        return info
    content_a, content_b = used[0], used[-1] + 1
    interior = [(a, b) for a, b in gutters if a > content_a + 2 and b < content_b - 2]
    if interior:
        cursor = content_a
        regions = []
        for a, b in interior:
            if a - cursor >= 8:
                regions.append((cursor, a))
            cursor = b
        if content_b - cursor >= 8:
            regions.append((cursor, content_b))
        if len(regions) >= 2:
            cols = []
            for idx, (a, b) in enumerate(regions, 1):
                cols.append({"id": f"col{idx}", "x0": a / bins * w, "x1": b / bins * w})
            info = {
                "column_count": len(cols),
                "columns": cols,
                "gutters": [{"x0": a / bins * w, "x1": b / bins * w} for a, b in interior],
            }
    page["column_info"] = info
    return info



def assign_columns(page: dict[str, Any]) -> None:
    info = page.get("column_info") or detect_columns(page)
    cols = info.get("columns") or []
    w = float(page.get("page_width") or 0) or 612.0
    for ln in page.get("body_lines") or []:
        mid = (ln["x0"] + ln["x1"]) / 2.0
        width = max(ln["x1"] - ln["x0"], 1.0)
        # full-width if the line spans most of the page (or most of the union of columns)
        if len(cols) >= 2:
            union0 = cols[0]["x0"]
            union1 = cols[-1]["x1"]
            span_frac = width / max(union1 - union0, 1.0)
            overlaps = []
            for col in cols:
                ov = min(ln["x1"], col["x1"]) - max(ln["x0"], col["x0"])
                if ov > 0.25 * (col["x1"] - col["x0"]):
                    overlaps.append(col["id"])
            if (
                span_frac >= 0.58
                or (ln["x0"] <= union0 + 0.08 * w and ln["x1"] >= union1 - 0.08 * w)
                or len(overlaps) >= 2
            ):
                ln["column"] = "full"
                continue
            best = None
            best_overlap = -1.0
            for col in cols:
                overlap = min(ln["x1"], col["x1"]) - max(ln["x0"], col["x0"])
                if overlap > best_overlap:
                    best_overlap = overlap
                    best = col["id"]
            ln["column"] = best or "col1"
        else:
            ln["column"] = "col1"


def _band_split(lines: list[dict[str, Any]], page_height: float) -> list[tuple[str, list[dict[str, Any]]]]:
    """Split a page into vertical bands of full-width vs multi-column content.

    A large vertical gap (for example a bottom caption under two columns)
    also starts a new band, so footnotes are not pulled into the left column
    before the right column is emitted.
    """
    if not lines:
        return []
    ordered = sorted(lines, key=lambda x: (x["y0"], x["x0"]))
    heights = [max(ln["y1"] - ln["y0"], 1.0) for ln in ordered]
    med_h = sorted(heights)[len(heights) // 2] if heights else 12.0
    gap_thresh = max(med_h * 4.0, (page_height or 792.0) * 0.08)
    bands: list[tuple[str, list[dict[str, Any]]]] = []
    current_kind = None
    buf: list[dict[str, Any]] = []
    last_y1: float | None = None
    for ln in ordered:
        kind = "full" if ln.get("column") == "full" else "cols"
        big_gap = last_y1 is not None and (ln["y0"] - last_y1) >= gap_thresh
        if current_kind is None:
            current_kind = kind
            buf = [ln]
            last_y1 = ln["y1"]
            continue
        if kind == current_kind and not big_gap:
            buf.append(ln)
        else:
            bands.append((current_kind, buf))
            current_kind = kind
            buf = [ln]
        last_y1 = max(last_y1 or 0.0, ln["y1"])
    if buf and current_kind:
        bands.append((current_kind, buf))
    return bands


def reading_order(pages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Emit body lines in reading order with stable block ids."""
    blocks: list[dict[str, Any]] = []
    seq = 0
    for page in pages:
        page_no = page["page"]
        h = float(page.get("page_height") or 0) or 792.0
        lines = list(page.get("body_lines") or [])
        cols = (page.get("column_info") or {}).get("columns") or []
        col_ids = [c["id"] for c in cols] or ["col1"]
        bands = _band_split(lines, h)
        for kind, band_lines in bands:
            if kind == "full":
                for ln in sorted(band_lines, key=lambda x: (x["y0"], x["x0"])):
                    seq += 1
                    blocks.append(_line_to_block(ln, page_no, seq, "full"))
            else:
                for cid in col_ids:
                    col_lines = [ln for ln in band_lines if ln.get("column") == cid]
                    for ln in sorted(col_lines, key=lambda x: (x["y0"], x["x0"])):
                        seq += 1
                        blocks.append(_line_to_block(ln, page_no, seq, cid))
                # lines with unknown column
                leftovers = [ln for ln in band_lines if ln.get("column") not in col_ids and ln.get("column") != "full"]
                for ln in sorted(leftovers, key=lambda x: (x["y0"], x["x0"])):
                    seq += 1
                    blocks.append(_line_to_block(ln, page_no, seq, ln.get("column") or "unknown"))
    return blocks


def _line_to_block(ln: dict[str, Any], page_no: int, seq: int, column: str) -> dict[str, Any]:
    block_id = f"p{page_no}.b{seq}"
    ln["block_id"] = block_id
    kind = "body"
    text = ln.get("text") or ""
    if CAPTION_RE.match(text):
        kind = "caption"
    elif FOOTNOTE_START_RE.match(text) and (ln.get("size") or 12) <= 10.5:
        kind = "footnote"
    elif looks_like_formula(text, kind, float(ln.get("size") or 0), 10.0):
        kind = "formula"
    return {
        "block_id": block_id,
        "page": page_no,
        "column": column,
        "kind": kind,
        "text": text,
        "bbox": [round(ln["x0"], 3), round(ln["y0"], 3), round(ln["x1"], 3), round(ln["y1"], 3)],
        "font": ln.get("font") or "",
        "size": round(float(ln.get("size") or 0), 3),
        "readable": bool(ln.get("readable", True)),
        "reason": ln.get("reason") or "",
        "source": {"page": page_no, "block_id": block_id, "bbox": [round(ln["x0"], 3), round(ln["y0"], 3), round(ln["x1"], 3), round(ln["y1"], 3)]},
    }


def merge_paragraphs(blocks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Merge adjacent body lines in the same column into paragraphs."""
    if not blocks:
        return []
    paras: list[dict[str, Any]] = []
    buf: list[dict[str, Any]] = []

    def flush() -> None:
        if not buf:
            return
        texts = []
        for i, b in enumerate(buf):
            t = b["text"]
            if i > 0 and texts and texts[-1].endswith("-") and t[:1].islower():
                texts[-1] = texts[-1][:-1] + t
            else:
                if texts and not texts[-1].endswith(" "):
                    texts.append(" ")
                texts.append(t)
        text = normalize_space("".join(texts))
        first, last = buf[0], buf[-1]
        paras.append({
            "para_id": first["block_id"].replace(".b", ".p") if ".b" in first["block_id"] else first["block_id"] + ".p",
            "page": first["page"],
            "column": first["column"],
            "kind": first["kind"] if all(b["kind"] == first["kind"] for b in buf) else "body",
            "text": text,
            "bbox": [
                round(min(b["bbox"][0] for b in buf), 3),
                round(min(b["bbox"][1] for b in buf), 3),
                round(max(b["bbox"][2] for b in buf), 3),
                round(max(b["bbox"][3] for b in buf), 3),
            ],
            "block_ids": [b["block_id"] for b in buf],
            "sources": [b["source"] for b in buf],
            "readable": all(b.get("readable", True) for b in buf),
            "size": first.get("size") or 0,
        })
        buf.clear()

    def can_merge(prev: dict[str, Any], cur: dict[str, Any]) -> bool:
        if prev["page"] != cur["page"] or prev["column"] != cur["column"]:
            return False
        if prev["kind"] != cur["kind"] or prev["kind"] in {"caption"}:
            return False
        if cur.get("is_heading") or prev.get("is_heading"):
            return False
        gap = cur["bbox"][1] - prev["bbox"][3]
        line_h = max(prev["bbox"][3] - prev["bbox"][1], cur["bbox"][3] - cur["bbox"][1], 8.0)
        if gap > line_h * 0.9:
            return False
        # new paragraph if clearly indented relative to previous left edge
        indent = cur["bbox"][0] - prev["bbox"][0]
        if indent > 12 and gap > line_h * 0.2:
            return False
        return True

    for b in blocks:
        if not buf:
            buf = [b]
            continue
        if can_merge(buf[-1], b):
            buf.append(b)
        else:
            flush()
            buf = [b]
    flush()
    return paras


def mark_headings(blocks: list[dict[str, Any]], heading_re: re.Pattern[str], body_size: float) -> None:
    for b in blocks:
        text = normalize_space(b.get("text") or "")
        size = float(b.get("size") or 0)
        short = 2 <= len(text) <= 90
        looks = bool(heading_re.match(text)) if text else False
        # "J. Sample Stud. 1, 1-2." looks like a numbered initial but is a reference line.
        if looks and re.search(r"\b(19|20)\d{2}\b|\d\s*,\s*\d|\[\d+\]|et al\.", text, re.I):
            looks = False
        if looks and re.match(r"^[A-Z]\.", text) and not re.match(r"^[A-Z]\.\s+[A-Z][a-z].{0,40}$", text):
            # allow "A. Methods" but not "J. Sample Stud. 1, 1-2."
            if not re.match(r"^[A-Z]\.\s+[A-Z][A-Za-z].{0,50}$", text) or text.count(".") > 2:
                looks = False
        large = size >= body_size * 1.18 and short and not text.endswith(".") and not text.endswith(",")
        numbered = bool(re.match(r"^\d+(?:\.\d+){0,3}[\.、]?\s+\S", text)) and short
        # first-line fragments of a sentence should not become headings
        sentence_frag = text[:1].isupper() and not numbered and not looks and (
            text.endswith(("the", "and", "of", "to", "a", "an", "splice", "in"))
        )
        b["is_heading"] = bool((looks or numbered or large) and short and b.get("kind") == "body" and not sentence_frag)
        if b["is_heading"]:
            b["kind"] = "heading"
            # heading level
            m = re.match(r"^(\d+(?:\.\d+){0,3})\b", text)
            if m:
                b["level"] = m.group(1).count(".") + 1
            elif re.match(r"^(abstract|摘要|references|参考文献|acknowledg?e?ments?|致谢|keywords?|关键词)\b", text, re.I):
                b["level"] = 1
            elif large and size >= body_size * 1.5:
                b["level"] = 0  # title-like
            else:
                b["level"] = 1


def build_sections(blocks: list[dict[str, Any]], paras: list[dict[str, Any]]) -> list[dict[str, Any]]:
    headings = [b for b in blocks if b.get("is_heading") or b.get("kind") == "heading"]
    sections: list[dict[str, Any]] = []
    if not headings:
        sections.append({
            "section_id": "s0",
            "title": "",
            "level": None,
            "heading_block": None,
            "page_start": blocks[0]["page"] if blocks else None,
            "page_end": blocks[-1]["page"] if blocks else None,
            "block_ids": [b["block_id"] for b in blocks],
            "paragraph_ids": [p["para_id"] for p in paras],
            "note": "no headings were detected; blocks are kept in reading order without invented section titles",
        })
        return sections

    # map heading block -> following content until next heading
    heading_ids = {b["block_id"] for b in headings}
    idx_of = {b["block_id"]: i for i, b in enumerate(blocks)}
    for i, h in enumerate(headings):
        start = idx_of[h["block_id"]]
        end = idx_of[headings[i + 1]["block_id"]] if i + 1 < len(headings) else len(blocks)
        body_blocks = [b for b in blocks[start + 1 : end] if b["block_id"] not in heading_ids]
        body_ids = [b["block_id"] for b in body_blocks]
        para_ids = [p["para_id"] for p in paras if any(bid in body_ids for bid in p.get("block_ids") or [])]
        pages = [h["page"]] + [b["page"] for b in body_blocks]
        sections.append({
            "section_id": f"s{i + 1}",
            "title": h["text"],
            "level": h.get("level"),
            "heading_block": h["block_id"],
            "page_start": min(pages),
            "page_end": max(pages),
            "block_ids": [h["block_id"]] + body_ids,
            "paragraph_ids": para_ids,
            "source": h["source"],
        })
    # preamble (title etc.) before first heading
    first_start = idx_of[headings[0]["block_id"]]
    if first_start > 0:
        pre = blocks[:first_start]
        pre_ids = [b["block_id"] for b in pre]
        para_ids = [p["para_id"] for p in paras if any(bid in pre_ids for bid in p.get("block_ids") or [])]
        sections.insert(0, {
            "section_id": "s0",
            "title": "(preamble)",
            "level": 0,
            "heading_block": None,
            "page_start": pre[0]["page"],
            "page_end": pre[-1]["page"],
            "block_ids": pre_ids,
            "paragraph_ids": para_ids,
            "note": "text before the first detected heading; title is a label, not an author heading",
        })
    return sections


def layout_document(extracted: dict[str, Any], resource_dir: Path | None = None) -> dict[str, Any]:
    heading_re = load_heading_patterns(resource_dir)
    pages_in = extracted.get("pages") or []
    pages: list[dict[str, Any]] = []
    all_unreadable: list[dict[str, Any]] = []
    for p in pages_in:
        spans = list(p.get("spans") or [])
        lines = group_lines(spans, page_width=float(p.get('page_width') or 0) or None)
        page = {
            "page": p.get("page"),
            "page_width": p.get("page_width") or 0,
            "page_height": p.get("page_height") or 0,
            "y_origin": "top",
            "spans": spans,
            "lines": lines,
            "image_regions": p.get("image_regions") or [],
            "unreadable": list(p.get("unreadable") or []),
        }
        for u in page["unreadable"]:
            all_unreadable.append(u)
        for im in page["image_regions"]:
            all_unreadable.append(im if "reason" in im else {**im, "reason": "image region; text not extracted"})
        pages.append(page)

    header_info = detect_headers_footers(pages)
    for page in pages:
        detect_columns(page)
        assign_columns(page)

    blocks = reading_order(pages)
    sizes = [float(b.get("size") or 0) for b in blocks if b.get("kind") == "body" and b.get("size")]
    body_size = sorted(sizes)[len(sizes) // 2] if sizes else 10.0
    mark_headings(blocks, heading_re, body_size)
    for b in blocks:
        if looks_like_formula(b.get("text") or "", b.get("kind") or "body", float(b.get("size") or 0), body_size):
            if b.get("kind") == "body":
                b["kind"] = "formula"
    # re-merge after heading marks so headings stay separate
    paras = merge_paragraphs(blocks)
    sections = build_sections(blocks, paras)
    in_refs = False
    for p in paras:
        title = (p.get("text") or "").strip()
        if p.get("kind") == "heading" and REF_HEADING_RE.match(title):
            in_refs = True
            continue
        if p.get("kind") == "heading" and in_refs:
            in_refs = False
        if in_refs and p.get("kind") in {"body", "formula", "footnote"}:
            p["kind"] = "reference"

    body_text_parts = []
    for b in blocks:
        if not b.get("readable", True):
            body_text_parts.append(f"[UNREADABLE p{b['page']} {b['block_id']}: {b.get('reason') or 'not decoded'}]")
        else:
            body_text_parts.append(b["text"])
    # paragraph-oriented readable text (better for later QA)
    reading_text = "\n\n".join(
        (p["text"] if p.get("readable", True) else f"[UNREADABLE {p['para_id']}]")
        for p in paras
    )

    col_counts = [(page["page"], (page.get("column_info") or {}).get("column_count") or 1) for page in pages]
    multi = [c for c in col_counts if c[1] >= 2]

    return {
        "pages": [
            {
                "page": p["page"],
                "page_width": p["page_width"],
                "page_height": p["page_height"],
                "column_count": (p.get("column_info") or {}).get("column_count") or 1,
                "columns": (p.get("column_info") or {}).get("columns") or [],
                "gutters": (p.get("column_info") or {}).get("gutters") or [],
            }
            for p in pages
        ],
        "blocks": blocks,
        "paragraphs": paras,
        "sections": sections,
        "headers_footers": header_info.get("stripped") or [],
        "unreadable": all_unreadable,
        "reading_text": reading_text,
        "line_text": "\n".join(body_text_parts),
        "stats": {
            "page_count": len(pages),
            "block_count": len(blocks),
            "paragraph_count": len(paras),
            "section_count": len(sections),
            "header_footer_count": len(header_info.get("stripped") or []),
            "unreadable_count": len(all_unreadable),
            "multi_column_pages": [c[0] for c in multi],
            "body_font_size": body_size,
        },
    }


def layout_from_span_pages(pages: list[dict[str, Any]], resource_dir: Path | None = None) -> dict[str, Any]:
    return layout_document({"pages": pages}, resource_dir=resource_dir)


if __name__ == "__main__":
    import sys
    if len(sys.argv) < 2:
        raise SystemExit("usage: layout.py extracted.json")
    data = load_json(Path(sys.argv[1]))
    result = layout_document(data)
    print(json.dumps(result["stats"], ensure_ascii=False, indent=2))
