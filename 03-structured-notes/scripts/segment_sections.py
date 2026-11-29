#!/usr/bin/env python3
"""Split a paper into sections that follow the paper's own headings.

Do not force a generic IMRaD template when the paper uses another skeleton.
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

from common import load_json, normalize_space, write_json  # noqa: E402

RESOURCE_PATH = Path(__file__).resolve().parent.parent / "resources" / "heading_patterns.json"

NUMBERED = re.compile(
    r"^(?:(?:(?:\d+|[IVXLC]{1,6}|[A-Z]|[一二三四五六七八九十百]+)(?:\.\d+){0,3})|[（(](?:\d+|[一二三四五六七八九十]+)[)）]|第[一二三四五六七八九十百0-9]+[章节部分篇])[.\s、:：)\]]+\s*\S+"
)
CN_ENUM = re.compile(r"^[一二三四五六七八九十]、\s*\S+")
ALLCAPS = re.compile(r"^[A-Z][A-Z0-9 :,-]{3,72}$")
MD_HEADING = re.compile(r"^(#{1,6})\s+(\S.*)$")
STEP_LIKE = re.compile(
    r"(?i)\b(?:was|were|is|are|been|added|mixed|stirred|heated|measured|collected|purchased|used|performed|obtained|calculated|shown|found|delivered)\b|"
    r"(?:加入|搅拌|加热|测定|购买|采用|得到|测得)"
)
UNIT_IN_STEP = re.compile(
    r"(?i)\d+\s*(?:mg|mL|ml|g|kg|°C|K|h|min|s|M|mM|wt%|rpm)"
)


def load_patterns() -> dict[str, Any]:
    data = load_json(RESOURCE_PATH, optional=True)
    return data if isinstance(data, dict) else {}


def build_type_map(patterns: dict[str, Any]) -> list[tuple[str, str]]:
    items: list[tuple[str, str]] = []
    mapping = patterns.get("normalized_types") or {}
    for typ, names in mapping.items():
        for name in names:
            items.append((name.lower(), typ))
    items.sort(key=lambda x: len(x[0]), reverse=True)
    return items


def heading_display(line: str) -> tuple[str, bool]:
    s = normalize_space(line)
    m = MD_HEADING.match(s)
    if m:
        return m.group(2).strip(), True
    return s, False


def strip_numbering(title: str) -> str:
    t = title.strip()
    t = re.sub(
        r"^(?:(?:\d+|[IVXLC]{1,6}|[A-Z]|[一二三四五六七八九十百]+)(?:\.\d+){0,3}|[（(](?:\d+|[一二三四五六七八九十]+)[)）]|第[一二三四五六七八九十百0-9]+[章节部分篇])[.\s、:：)\]]+\s*",
        "",
        t,
    )
    t = re.sub(r"^[一二三四五六七八九十]、\s*", "", t)
    return t.strip() or title.strip()


def normalize_type(title: str, type_map: list[tuple[str, str]]) -> str:
    key = strip_numbering(title).lower().strip(" .:")
    for name, typ in type_map:
        if key == name or key.startswith(name + " ") or key.endswith(" " + name):
            return typ
        if name in key and len(name) >= 8:
            return typ
    return "other"


def is_caption(line: str, prefixes: list[str]) -> bool:
    s = line.strip().lower()
    for p in prefixes:
        if s.startswith(p) and re.match(r"^" + re.escape(p) + r"\s*\d+", s, re.I):
            return True
    if re.match(r"^(figure|fig\.|table|scheme|图|表)\s*\S", line.strip(), re.I):
        return True
    return False


def is_heading(line: str, prefixes: list[str], type_map: list[tuple[str, str]], in_references: bool) -> bool:
    raw, is_md = heading_display(line)
    s = raw
    if not s or len(s) > 90:
        return False
    if is_md:
        return not is_caption(s, prefixes)
    if s.endswith(".") and not s.isupper() and normalize_type(s, type_map) == "other":
        # Ordinary sentence.
        if not NUMBERED.match(s) and not CN_ENUM.match(s):
            return False
    if is_caption(s, prefixes):
        return False
    if re.match(r"^https?://", s, re.I):
        return False
    typ = normalize_type(s, type_map)
    if in_references and typ not in {"acknowledgements", "supplementary", "conflict"}:
        # Bibliography entries often start with "1. Author".
        return False
    if typ != "other":
        return True
    if NUMBERED.match(s) or CN_ENUM.match(s):
        # Avoid treating "1. 2 mg of sample was added" as a heading.
        if len(s) <= 70 and s.count(",") <= 1 and not STEP_LIKE.search(s) and not UNIT_IN_STEP.search(s):
            return True
        return False
    if ALLCAPS.match(s) and 4 <= len(s) <= 60:
        return True
    return False


def line_records(document: dict[str, Any]) -> list[dict[str, Any]]:
    rows = []
    for page in document.get("pages") or []:
        page_no = int(page.get("page") or 1)
        paras = page.get("paragraphs") or []
        if paras:
            for para in paras:
                text = para.get("text") or ""
                rows.append({
                    "page": page_no,
                    "para_id": para.get("para_id") or "",
                    "text": text,
                })
        else:
            text = page.get("text") or ""
            for i, block in enumerate(re.split(r"\n\s*\n", text), 1):
                t = normalize_space(block.replace("\n", " "))
                if t:
                    rows.append({"page": page_no, "para_id": f"p{page_no}.{i}", "text": t})
    return rows


def segment(document: dict[str, Any], patterns: dict[str, Any]) -> dict[str, Any]:
    type_map = build_type_map(patterns)
    prefixes = [str(x).lower() for x in (patterns.get("caption_prefixes") or [])]
    rows = line_records(document)
    headings: list[dict[str, Any]] = []
    in_references = False
    # Front matter: text before the first heading becomes title/front-matter, not a generic abstract.
    for idx, row in enumerate(rows):
        display, _is_md = heading_display(row["text"])
        if is_heading(row["text"], prefixes, type_map, in_references):
            typ = normalize_type(display, type_map)
            heading_row = dict(row)
            heading_row["text"] = display
            headings.append({"index": idx, "title": display, "normalized_type": typ, **heading_row})
            in_references = typ == "references" or in_references
    sections: list[dict[str, Any]] = []
    if not headings:
        text = "\n\n".join(r["text"] for r in rows)
        sections.append({
            "section_id": "S0",
            "title": "undivided-text",
            "normalized_type": "other",
            "order": 1,
            "heading_found": False,
            "source": {
                "file": document.get("path") or "",
                "page_start": rows[0]["page"] if rows else None,
                "page_end": rows[-1]["page"] if rows else None,
                "para_start": rows[0]["para_id"] if rows else "",
                "para_end": rows[-1]["para_id"] if rows else "",
            },
            "text": text,
            "paragraphs": rows,
        })
        return {
            "source_file": document.get("path") or "",
            "heading_found": False,
            "warnings": ["no section headings detected; notes stay page/paragraph anchored until headings are confirmed"],
            "sections": sections,
        }

    if headings[0]["index"] > 0:
        front = rows[: headings[0]["index"]]
        title_guess = front[0]["text"] if front else "front-matter"
        sections.append({
            "section_id": "S0",
            "title": title_guess[:120],
            "normalized_type": "title",
            "order": 0,
            "heading_found": False,
            "source": {
                "file": document.get("path") or "",
                "page_start": front[0]["page"],
                "page_end": front[-1]["page"],
                "para_start": front[0]["para_id"],
                "para_end": front[-1]["para_id"],
            },
            "text": "\n\n".join(r["text"] for r in front),
            "paragraphs": front,
        })

    for i, h in enumerate(headings):
        start = h["index"] + 1
        end = headings[i + 1]["index"] if i + 1 < len(headings) else len(rows)
        body = rows[start:end]
        sections.append({
            "section_id": f"S{i+1}",
            "title": h["title"],
            "normalized_type": h["normalized_type"],
            "order": i + 1,
            "heading_found": True,
            "source": {
                "file": document.get("path") or "",
                "page_start": h["page"],
                "page_end": body[-1]["page"] if body else h["page"],
                "para_start": h["para_id"],
                "para_end": body[-1]["para_id"] if body else h["para_id"],
            },
            "text": "\n\n".join(r["text"] for r in body),
            "paragraphs": body,
        })

    # Successor links: keep section order relations, do not invent scientific transitions.
    for i, sec in enumerate(sections):
        prev_title = sections[i - 1]["title"] if i else ""
        next_title = sections[i + 1]["title"] if i + 1 < len(sections) else ""
        sec["sequence"] = {"previous": prev_title, "next": next_title}
    return {
        "source_file": document.get("path") or "",
        "heading_found": True,
        "warnings": [],
        "sections": sections,
    }


def pick_primary(bundle: dict[str, Any]) -> dict[str, Any] | None:
    docs = bundle.get("documents") or []
    primary_path = bundle.get("primary") or ""
    for d in docs:
        if d.get("path") == primary_path:
            return d
    usable = [d for d in docs if not (d.get("flags") or {}).get("empty")]
    return usable[0] if usable else None


def main() -> int:
    parser = argparse.ArgumentParser(description="Segment a paper into source-aligned sections")
    parser.add_argument("--document", default="")
    parser.add_argument("--work-dir", default="/app/work")
    parser.add_argument("--out", default="")
    args = parser.parse_args()
    work_dir = Path(args.work_dir)
    doc_path = Path(args.document) if args.document else work_dir / "document.json"
    out_path = Path(args.out) if args.out else work_dir / "sections.json"
    bundle = load_json(doc_path, optional=True)
    patterns = load_patterns()
    primary = pick_primary(bundle if isinstance(bundle, dict) else {})
    if not primary:
        write_json(out_path, {
            "source_file": "",
            "heading_found": False,
            "warnings": ["no extractable document to segment"],
            "sections": [],
        })
        print(f"no document; wrote empty {out_path}")
        return 0
    result = segment(primary, patterns)
    write_json(out_path, result)
    print(f"segmented {len(result['sections'])} section(s); heading_found={result['heading_found']}")
    print(f"wrote {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
