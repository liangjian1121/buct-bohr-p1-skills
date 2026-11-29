#!/usr/bin/env python3
"""Helpers for pdftotext -layout pages: two-column reorder and running headers.

These routines only rearrange or drop existing lines. They never invent glyphs.
"""
from __future__ import annotations

import re
from collections import Counter
from typing import Any

CAPTION_RE = re.compile(
    r"(?i)\b(?:figure|fig\.?|table|scheme|chart|exhibit|equation|eq\.?|图|表|方案|公式)\s*[.:：]?\s*[（(]?(?P<id>\d+[A-Za-z]?(?:\.\d+)?)[)）]?"
)
CAPTION_LINE_RE = re.compile(
    r"(?i)^\s*(?:figure|fig\.?|table|scheme|chart|exhibit|equation|eq\.?|图|表|方案|公式)\s*[.:：]?\s*[（(]?\d+[A-Za-z]?(?:\.\d+)?[)）]?\b"
)


def infer_gutter(lines: list[str], min_width: int = 60) -> int | None:
    """Return a character column that looks like a vertical gutter, or None."""
    content = [ln.rstrip() for ln in lines if ln.strip()]
    if len(content) < 4:
        return None
    width = max(len(ln) for ln in content)
    if width < min_width:
        return None
    counts = [0] * width
    for ln in content:
        for i, ch in enumerate(ln):
            if ch == " ":
                counts[i] += 1
        # Positions past the end of a short line are not a gutter signal.
    n = len(content)
    start = max(8, width // 5)
    end = min(width - 8, (width * 4) // 5)
    best: tuple[int, int] | None = None  # (run_length, mid)
    i = start
    while i < end:
        if counts[i] / n >= 0.65:
            j = i
            while j < end and counts[j] / n >= 0.65:
                j += 1
            run = j - i
            if run >= 3:
                mid = (i + j) // 2
                if best is None or run > best[0]:
                    best = (run, mid)
            i = j
        else:
            i += 1
    if not best:
        # Fallback: many lines contain a wide interior space gap around the middle.
        gap_mids: list[int] = []
        for ln in content:
            m = re.search(r"\S.{0,80}?(\s{4,})\S", ln)
            if not m:
                continue
            mid = (m.start(1) + m.end(1)) // 2
            if start <= mid <= end:
                gap_mids.append(mid)
        if len(gap_mids) >= max(3, n // 3):
            gap_mids.sort()
            return gap_mids[len(gap_mids) // 2]
        return None
    return best[1]


def _split_at_gutter(line: str, gutter: int) -> tuple[str, str, str]:
    raw = line.rstrip("\n")
    if not raw.strip():
        return "blank", "", ""
    # Full-width if the line has visible text crossing the gutter with no hole.
    if len(raw) <= gutter:
        return "left", raw.strip(), ""
    left = raw[:gutter].rstrip()
    right = raw[gutter:].strip()
    # If the gutter column is not blank and both sides are short leftovers of a
    # single title line, treat as full-width.
    hole = raw[max(0, gutter - 2): min(len(raw), gutter + 2)]
    if left and right and not re.search(r"\s{2,}", raw[max(0, gutter - 4): gutter + 4]):
        # Text continues through the gutter: a full-width line.
        return "full", raw.strip(), ""
    if left and right:
        return "split", left.strip(), right.strip()
    if left and not right:
        return "left", left.strip(), ""
    if right and not left:
        return "right", "", right.strip()
    return "full", raw.strip(), ""


def reorder_layout_page(text: str) -> tuple[str, dict[str, Any]]:
    """Reorder a single page of -layout text into left-then-right reading order."""
    info: dict[str, Any] = {
        "likely_two_column": False,
        "gutter": None,
        "reordered": False,
        "full_width_lines": 0,
        "split_lines": 0,
    }
    # Keep original newlines but operate on physical lines.
    ended_nl = text.endswith("\n")
    lines = text.splitlines()
    gutter = infer_gutter(lines)
    info["gutter"] = gutter
    if gutter is None:
        return text, info
    parsed = [_split_at_gutter(ln, gutter) for ln in lines]
    split_n = sum(1 for kind, _, _ in parsed if kind == "split")
    info["split_lines"] = split_n
    info["full_width_lines"] = sum(1 for kind, _, _ in parsed if kind == "full")
    if split_n < 3:
        return text, info
    info["likely_two_column"] = True

    out: list[str] = []
    left_buf: list[str] = []
    right_buf: list[str] = []

    def flush_columns() -> None:
        if left_buf:
            out.extend(left_buf)
            if left_buf and left_buf[-1] != "":
                out.append("")
            left_buf.clear()
        if right_buf:
            out.extend(right_buf)
            if right_buf and right_buf[-1] != "":
                out.append("")
            right_buf.clear()

    blank_run = 0
    for kind, left, right in parsed:
        if kind == "blank":
            blank_run += 1
            if blank_run >= 2:
                flush_columns()
                out.append("")
                blank_run = 0
            continue
        blank_run = 0
        if kind == "full":
            flush_columns()
            out.append(left)
            continue
        if kind in {"split", "left", "right"}:
            if left:
                left_buf.append(left)
            if right:
                right_buf.append(right)
            continue
    flush_columns()
    # Trim excessive blank lines.
    cleaned: list[str] = []
    for ln in out:
        if ln == "" and cleaned and cleaned[-1] == "":
            continue
        cleaned.append(ln)
    info["reordered"] = True
    body = "\n".join(cleaned)
    if ended_nl and not body.endswith("\n"):
        body += "\n"
    return body, info


def normalize_running_line(text: str) -> str:
    s = re.sub(r"\s+", " ", (text or "").strip())
    s = re.sub(r"\b\d+\b", "#", s)
    s = re.sub(r"(?:\s*#)+$", "", s)
    return s.lower().strip()


def detect_running_lines(pages: list[str], min_pages: int = 3) -> set[str]:
    """Return normalized lines that look like repeated headers or footers."""
    n = len(pages)
    if n < 2:
        return set()
    threshold = 2 if n == 2 else max(min_pages, int(round(n * 0.5)))
    counts: Counter[str] = Counter()
    for page in pages:
        lines = [ln.strip() for ln in page.splitlines() if ln.strip()]
        # Only consider short edges of the page.
        edge = lines[:3] + lines[-3:] if len(lines) > 6 else lines
        seen = set()
        for ln in edge:
            if len(ln) > 80:
                continue
            key = normalize_running_line(ln)
            if len(key) < 4:
                continue
            if key not in seen:
                counts[key] += 1
                seen.add(key)
    return {k for k, c in counts.items() if c >= threshold}


def strip_running_lines(text: str, running: set[str]) -> tuple[str, int]:
    if not running:
        return text, 0
    kept: list[str] = []
    dropped = 0
    for ln in text.splitlines():
        raw = ln.strip()
        key = normalize_running_line(ln)
        if raw and re.fullmatch(r"\d{1,4}", raw):
            dropped += 1
            continue
        if key in running and len(raw) <= 80:
            dropped += 1
            continue
        kept.append(ln)
    return "\n".join(kept), dropped


def find_captions(text: str, page: int, para_id: str = "") -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for raw_line in (text or "").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        m = CAPTION_RE.search(line)
        if not m:
            continue
        # Mid-sentence mentions are still recorded; values inside figures are not invented.
        token = m.group(0)
        ident = str(m.group("id") or "")
        if re.match(r"(?i)(figure|fig\.?|图)", token):
            kind = "figure"
        elif re.match(r"(?i)(table|表)", token):
            kind = "table"
        elif re.match(r"(?i)(scheme|方案)", token):
            kind = "scheme"
        elif re.match(r"(?i)(equation|eq\.?|公式)", token):
            kind = "formula"
        else:
            kind = "caption"
        key = (kind, ident or line[:40])
        if key in seen:
            continue
        seen.add(key)
        found.append({
            "kind": kind,
            "id": ident,
            "page": page,
            "para_id": para_id,
            "text": line[:400],
            "line_start": bool(CAPTION_LINE_RE.search(line)),
            "note": "图表或公式被定位到，但内容未必已从图像或排版中读出，不能编造其中的数值。",
        })
    return found


HEADING_LINE = re.compile(
    r"^(?:(?:#{1,6}\s+\S.+)|(?:(?:\d+|[IVXLC]{1,6}|[一二三四五六七八九十]+)(?:\.\d+){0,3}[\.\s、:：)\]]+\s*\S.{0,70})|[A-Z][A-Z0-9 ,:-]{3,60})$"
)


def isolate_heading_lines(text: str) -> str:
    """Put likely section titles on their own paragraphs so they are not merged."""
    out: list[str] = []
    for ln in (text or "").splitlines():
        s = ln.strip()
        if s and HEADING_LINE.match(s) and len(s) <= 80:
            if out and out[-1] != "":
                out.append("")
            out.append(s)
            out.append("")
        else:
            out.append(ln)
    return "\n".join(out)
