#!/usr/bin/env python3
"""Split extracted text into stable translation units.

Preserves reading order, joins hyphenated or mid-sentence page breaks, and
classifies title, heading, abstract, body, caption, and formula units.
Does not invent source text.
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
from fidelity import source_span  # noqa: E402

HEADING_KNOWN = re.compile(
    r"^(?:abstract|introduction|background|related work|methods?|materials and methods|"
    r"experimental(?: section)?|results?(?: and discussion)?|discussion|conclusions?|"
    r"acknowledg(?:e)?ments?|references|bibliography|supporting information|"
    r"supplementary(?: information)?|conflicts? of interest|author contributions?|"
    r"摘要|引言|前言|相关工作|方法|材料与方法|实验|结果|结果与讨论|讨论|结论|致谢|参考文献)$",
    re.I,
)
NUMBERED_HEADING = re.compile(
    r"^(?:(?:\d+(?:\.\d+){0,3})|[IVXLCM]+|[A-Z])[.\、)]\s+\S+"
)
CAPTION_START = re.compile(
    r"^(?:(?:Figure|Figures|Fig\.|Figs\.|Table|Tables|Scheme|Schemes|Chart|Charts|"
    r"Equation|Equations|Eq\.|Eqs\.)\s*[.:]?\s*\S+|图\s*[.:：]?\s*\S+|表\s*[.:：]?\s*\S+|"
    r"方案\s*[.:：]?\s*\S+|公式\s*[.:：]?\s*\S+|方程\s*[.:：]?\s*\S+)",
    re.I,
)
EQ_TAG = re.compile(r"^\(?\s*(?:Eq(?:uation)?s?\.?\s*[.:]?\s*\d+[A-Za-z]?|式\s*\d+)\s*\)?\.?\s*$", re.I)
MD_HEADING = re.compile(r"^(#{1,6})\s+(.+)$")
TERMINAL = re.compile(r"[。！？.!?…:：;；]$")
HYPHEN_JOIN = re.compile(r"([A-Za-z]{2,})-\n([a-z]{2,})")


def looks_formula(text: str) -> bool:
    s = (text or "").strip()
    if not s:
        return False
    if s.startswith("$$") or s.endswith("$$") or s.startswith("\\[") or "\\begin{equation" in s or "\\begin{align" in s:
        return True
    if EQ_TAG.match(s):
        return True
    letters = len(re.findall(r"[A-Za-z\u4e00-\u9fff]", s))
    mathish = len(re.findall(r"[=+\-*/^_{}\\]|≤|≥|±|∑|∫|√|→|←", s))
    if letters <= 8 and mathish >= 2 and len(s) <= 160 and " " in s or (mathish >= 3 and letters <= 12 and len(s) <= 120):
        if not re.search(r"\b(the|and|was|were|with|for|this|that|of)\b", s, re.I):
            return True
    return bool(re.fullmatch(r"\$\$[\s\S]+\$\$", s))


def looks_heading(text: str, md_level: int | None = None) -> bool:
    if md_level:
        return True
    s = normalize_space(text)
    if not s or len(s) > 120:
        return False
    if HEADING_KNOWN.match(s.rstrip(":：")):
        return True
    if NUMBERED_HEADING.match(s) and len(s.split()) <= 12:
        return True
    if s.isupper() and 3 <= len(s) <= 80 and not CAPTION_START.match(s):
        return True
    return False


def normalize_block(text: str) -> str:
    text = (text or "").replace("\r\n", "\n").replace("\r", "\n")
    text = HYPHEN_JOIN.sub(r"\1\2", text)
    # keep display math line breaks; otherwise join wrapped lines inside a block
    if "$$" in text or "\\begin{" in text:
        return text.strip()
    lines = [ln.rstrip() for ln in text.split("\n")]
    out = []
    buf = ""
    for ln in lines:
        s = ln.strip()
        if not s:
            if buf:
                out.append(buf)
                buf = ""
            continue
        if buf:
            buf = buf + " " + s
        else:
            buf = s
    if buf:
        out.append(buf)
    return "\n".join(out).strip()


def split_page_blocks(page_text: str) -> list[str]:
    text = (page_text or "").replace("\r\n", "\n")
    # Isolate display math as its own block even without blank lines.
    text = re.sub(r"(\$\$[\s\S]+?\$\$)", r"\n\n\1\n\n", text)
    text = re.sub(r"(\\begin\{(?:equation|align)\*?\}[\s\S]+?\\end\{(?:equation|align)\*?\})", r"\n\n\1\n\n", text)
    chunks = re.split(r"\n\s*\n", text)
    blocks = []
    for chunk in chunks:
        raw = chunk.strip("\n")
        if not raw.strip():
            continue
        # Further split markdown headings and standalone captions/eq tags.
        lines = raw.split("\n")
        buf: list[str] = []

        def flush() -> None:
            if buf:
                blocks.append("\n".join(buf).strip("\n"))
                buf.clear()

        for ln in lines:
            s = ln.strip()
            if MD_HEADING.match(s) or (s and looks_heading(s)) or CAPTION_START.match(s) or EQ_TAG.match(s) or looks_formula(s):
                flush()
                blocks.append(ln)
            else:
                buf.append(ln)
        flush()
    return [b for b in blocks if normalize_space(b)]



def is_conclusion_section(section: str) -> bool:
    s = (section or "").strip().rstrip(":：")
    return bool(re.match(r"^(?:(?:\d+(?:\.\d+)*|[IVXLCM]+)\s+)?(?:conclusions?|concluding remarks|结论|结语)$", s, re.I))


def classify(text: str, section: str, seen_title: bool) -> tuple[str, str, bool]:
    s = normalize_space(text)
    md = MD_HEADING.match(text.strip())
    body = md.group(2).strip() if md else s
    if looks_formula(s) or EQ_TAG.match(s):
        return "formula", section, seen_title
    if CAPTION_START.match(s):
        return "caption", section, seen_title
    if looks_heading(body, md.group(1).__len__() if md else None):
        heading = body.rstrip(":：")
        if not seen_title and (md and md.group(1) == "#" or (not seen_title and not HEADING_KNOWN.match(heading) and not NUMBERED_HEADING.match(heading))):
            # first major heading is the title if it is not a standard section name
            if not HEADING_KNOWN.match(heading):
                return "title", "Title", True
        if HEADING_KNOWN.match(heading) or NUMBERED_HEADING.match(heading) or md:
            return "heading", heading, True
        if not seen_title:
            return "title", "Title", True
        return "heading", heading, True
    if section.lower() in {"abstract", "摘要"} or re.match(r"^(?:(?:\d+(?:\.\d+)*|[IVXLCM]+)\s+)?(?:abstract|摘要)$", (section or "").strip(), re.I):
        return "abstract", section, seen_title
    if is_conclusion_section(section):
        return "conclusion", section, seen_title
    return "body", section, seen_title


def should_merge(prev: dict[str, Any], nxt_text: str) -> bool:
    if prev["type"] in {"title", "heading", "formula", "caption"}:
        return False
    src = prev["source"].rstrip()
    nxt = normalize_space(nxt_text)
    if not src or not nxt:
        return False
    if looks_heading(nxt) or CAPTION_START.match(nxt) or looks_formula(nxt) or EQ_TAG.match(nxt) or MD_HEADING.match(nxt):
        return False
    if TERMINAL.search(src):
        return False
    # mid-sentence page or column break
    if re.match(r"^[a-z]", nxt) or (CJK_ends := bool(re.search(r"[\u4e00-\u9fff]$", src)) and re.match(r"[\u4e00-\u9fff]", nxt)):
        return True
    if re.search(r"[,:;，、]$", src):
        return True
    return False


def segment_document(doc: dict[str, Any], source_file: str = "") -> list[dict[str, Any]]:
    units: list[dict[str, Any]] = []
    section = "Front"
    seen_title = False
    uid = 1
    source_file = source_file or doc.get("path") or ""
    for page in doc.get("pages") or []:
        page_no = int(page.get("page") or 1)
        page_text = page.get("text") or ""
        blocks = split_page_blocks(page_text)
        local_para = 0
        for block in blocks:
            text = normalize_block(block)
            if not text:
                continue
            if units and should_merge(units[-1], text):
                units[-1]["source"] = normalize_space(units[-1]["source"] + " " + text)
                units[-1]["page_end"] = page_no
                units[-1]["para_ids"].append(f"p{page_no}.{local_para + 1}")
                units[-1]["merged_across_pages"] = units[-1]["page_start"] != page_no
                units[-1]["source_span"] = source_span(
                    source_file,
                    units[-1]["page_start"],
                    units[-1]["page_end"],
                    units[-1]["para_ids"],
                    units[-1]["source"],
                    page_text,
                )
                local_para += 1
                continue
            typ, section, seen_title = classify(text, section, seen_title)
            md = MD_HEADING.match(text.strip())
            heading_level = len(md.group(1)) if md else (1 if typ == "title" else (2 if typ == "heading" else 0))
            if typ in {"title", "heading"} and md:
                text = md.group(2).strip()
            if typ == "heading":
                section = normalize_space(text).rstrip(":：")
            if typ != "formula":
                text = normalize_space(text)
            local_para += 1
            para_ids = [f"p{page_no}.{local_para}"]
            units.append({
                "unit_id": f"U{uid:03d}",
                "type": typ,
                "section": section,
                "heading_level": heading_level if typ in {"title", "heading"} else 0,
                "source": text,
                "target": "",
                "target_status": "copied" if typ == "formula" else "pending",
                "page_start": page_no,
                "page_end": page_no,
                "para_ids": para_ids,
                "merged_across_pages": False,
                "notes": [],
                "source_span": source_span(source_file, page_no, page_no, para_ids, text, page_text),
            })
            if typ == "formula":
                units[-1]["target"] = units[-1]["source"]
                units[-1]["notes"].append("formula unit copied from source; do not rewrite symbols")
            uid += 1
    return units


def main() -> int:
    parser = argparse.ArgumentParser(description="Segment a document into translation units")
    parser.add_argument("--work-dir", default="/app/work")
    parser.add_argument("--out", default="")
    args = parser.parse_args()
    work_dir = Path(args.work_dir)
    document = load_json(work_dir / "document.json", optional=True) or {}
    docs = document.get("documents") or []
    primary_path = document.get("primary") or ""
    primary = None
    for d in docs:
        if d.get("path") == primary_path:
            primary = d
            break
    if primary is None and docs:
        primary = docs[0]
    units = segment_document(primary if isinstance(primary, dict) else {}, source_file=primary_path or (primary or {}).get("path") or "")
    flags = (primary or {}).get("flags") or {}
    payload = {
        "primary": primary_path,
        "unit_count": len(units),
        "units": units,
        "types": {t: sum(1 for u in units if u["type"] == t) for t in sorted({u["type"] for u in units})},
        "warnings": list((primary or {}).get("warnings") or []) + list(document.get("warnings") or []),
        "flags": flags,
    }
    if not units:
        payload["warnings"].append("no translation units could be segmented from the extracted text")
    out_path = Path(args.out) if args.out else work_dir / "units.json"
    write_json(out_path, payload)
    print(f"segmented {len(units)} unit(s); wrote {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
