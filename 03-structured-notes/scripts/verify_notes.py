#!/usr/bin/env python3
"""Mechanical checks on drafted notes.

This is not an official contest score. It only checks that anchors resolve to
extracted paragraphs and that numbers in card values still appear in evidence.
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

from common import extract_numbers, load_json, write_json  # noqa: E402

CORE_FIELDS = (
    "research_question",
    "data",
    "methods",
    "main_findings",
    "conclusions",
    "limitations",
)


def index_paragraphs(document: dict[str, Any], sections: dict[str, Any]) -> dict[str, dict[str, Any]]:
    found: dict[str, dict[str, Any]] = {}
    for doc in document.get("documents") or [document] if document.get("pages") else document.get("documents") or []:
        for page in (doc.get("pages") or []):
            for para in page.get("paragraphs") or []:
                pid = str(para.get("para_id") or "")
                if pid:
                    found[pid] = para
    for sec in sections.get("sections") or []:
        for para in sec.get("paragraphs") or []:
            pid = str(para.get("para_id") or "")
            if pid and pid not in found:
                found[pid] = para
    return found


def check_anchor(anchor: dict[str, Any], paras: dict[str, dict[str, Any]], pages: set[int]) -> list[str]:
    problems = []
    if not anchor:
        return ["empty anchor"]
    pid = str(anchor.get("para_id") or "")
    page = anchor.get("page")
    locator = anchor.get("locator") or ""
    if pid and pid not in paras:
        problems.append(f"para_id {pid} not found in extracted paragraphs")
    if page not in (None, "", 0) and pages:
        try:
            if int(page) not in pages:
                problems.append(f"page {page} not in extracted pages {sorted(pages)[:12]}")
        except (TypeError, ValueError):
            problems.append(f"page {page!r} is not a number")
    if pid and pid in paras and page not in (None, ""):
        actual = paras[pid].get("page")
        try:
            if actual is not None and int(actual) != int(page):
                problems.append(f"anchor page {page} does not match paragraph page {actual} for {pid}")
        except (TypeError, ValueError):
            pass
    if locator and pid and f"para={pid}" not in locator:
        problems.append(f"locator {locator} does not mention para={pid}")
    return problems


def numbers_in_text(text: str) -> set[str]:
    vals = {n["value"] for n in extract_numbers(text or "")}
    vals.update(re.findall(r"\d+(?:\.\d+)?", text or ""))
    return vals


def verify(work_dir: Path, output_dir: Path) -> dict[str, Any]:
    document = load_json(work_dir / "document.json", optional=True) or {}
    sections = load_json(work_dir / "sections.json", optional=True) or {}
    card = load_json(output_dir / "paper_card.json", optional=True) or {}
    qa = load_json(output_dir / "qa.json", optional=True) or []
    notes_path = output_dir / "notes.md"
    result = load_json(output_dir / "result.json", optional=True) or {}

    paras = index_paragraphs(document if isinstance(document, dict) else {}, sections if isinstance(sections, dict) else {})
    pages: set[int] = set()
    for para in paras.values():
        try:
            pages.add(int(para.get("page")))
        except (TypeError, ValueError):
            pass

    problems: list[str] = []
    checked_anchors = 0
    broken_anchors = 0
    number_mismatches = []
    missing_core = []

    def visit(anchor: dict[str, Any], context: str) -> None:
        nonlocal checked_anchors, broken_anchors
        if not isinstance(anchor, dict):
            return
        checked_anchors += 1
        issues = check_anchor(anchor, paras, pages)
        if issues:
            broken_anchors += 1
            problems.append(f"{context}: " + "; ".join(issues))

    fields = card.get("fields") if isinstance(card, dict) else []
    by = {f.get("field"): f for f in (fields or []) if isinstance(f, dict)}
    for name in CORE_FIELDS:
        f = by.get(name)
        if not f or f.get("confidence") == "missing" or not (f.get("value") or f.get("anchors")):
            missing_core.append(name)
        if not f:
            continue
        for a in f.get("anchors") or []:
            visit(a, f"card.{name}")
        value_nums = numbers_in_text(f.get("value") or "")
        if value_nums:
            evidence_blob = " ".join(span.get("text") or "" for span in f.get("evidence_spans") or [])
            evidence_nums = numbers_in_text(evidence_blob)
            leftover = sorted(value_nums - evidence_nums)
            if leftover:
                number_mismatches.append(f"{name}: values {leftover} were not found in evidence spans")
                problems.append(number_mismatches[-1])

    for cond in (card.get("conditions") or []):
        for a in cond.get("anchors") or []:
            visit(a, f"condition.{cond.get('id')}")

    for item in qa if isinstance(qa, list) else []:
        for a in item.get("anchors") or []:
            visit(a, f"qa.{item.get('id')}")

    notes_present = notes_path.is_file()
    if notes_present:
        text = notes_path.read_text(encoding="utf-8")
        if "研究问题" not in text or "限制" not in text:
            problems.append("notes.md does not contain the coverage checklist labels")
        if "方法条件台账" not in text:
            problems.append("notes.md is missing the method-condition ledger heading")

    # Section-order fidelity: notes must follow the paper's own section order.
    section_order_ok = True
    paper_titles = []
    for sec in (sections.get("sections") if isinstance(sections, dict) else sections) or []:
        if isinstance(sec, dict):
            title = (sec.get("title") or sec.get("heading") or "").strip()
            if title:
                paper_titles.append(title)
    section_notes = load_json(output_dir / "section_notes.json", optional=True) or []
    if isinstance(section_notes, dict):
        section_notes = section_notes.get("sections") or section_notes.get("notes") or []
    note_titles = []
    for sec in section_notes or []:
        if isinstance(sec, dict):
            title = (sec.get("title") or sec.get("heading") or "").strip()
            if title:
                note_titles.append(title)
    if paper_titles and note_titles:
        # Compare relative order of titles that appear in both lists.
        paper_pos = {t: i for i, t in enumerate(paper_titles)}
        shared = [t for t in note_titles if t in paper_pos]
        shared_sorted = sorted(shared, key=lambda t: paper_pos[t])
        if shared and shared != shared_sorted:
            section_order_ok = False
            problems.append("section_notes order does not follow the paper's own section order")
        # Generic template substitution: if the paper uses custom titles but notes only have IMRaD labels
        generic = {"introduction", "methods", "results", "discussion", "conclusion", "conclusions"}
        if paper_titles and all(t.strip().lower() in generic for t in note_titles) and not all(t.strip().lower() in generic for t in paper_titles):
            section_order_ok = False
            problems.append("section notes appear to use generic IMRaD titles instead of the paper's own headings")

    index = load_json(output_dir / "search_index.json", optional=True) or load_json(work_dir / "search_index.json", optional=True) or {}
    index_count = int((index.get("entry_count") if isinstance(index, dict) else 0) or 0)

    case_id_ok = True
    if isinstance(result, dict) and "case_id" in result:
        # case_id may legally be empty when the runtime case has none.
        case_id_ok = isinstance(result.get("case_id"), str)

    payload = {
        "ok": not problems,
        "checked_anchors": checked_anchors,
        "broken_anchors": broken_anchors,
        "missing_core_fields": missing_core,
        "number_mismatches": number_mismatches,
        "problems": problems,
        "notes_present": notes_present,
        "section_order_ok": section_order_ok,
        "search_index_entries": index_count,
        "case_id_field_is_string": case_id_ok,
        "paragraphs_indexed": len(paras),
        "note": "Local mechanical verification only. This is not an official contest score.",
    }
    return payload


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify drafted notes against extracted paragraphs")
    parser.add_argument("--work-dir", default="/app/work")
    parser.add_argument("--output-dir", default="/app/output")
    args = parser.parse_args()
    work_dir = Path(args.work_dir)
    output_dir = Path(args.output_dir)
    report = verify(work_dir, output_dir)
    write_json(output_dir / "verification.json", report)
    write_json(work_dir / "verification.json", report)
    print(f"verification ok={report['ok']} anchors={report['checked_anchors']} broken={report['broken_anchors']}")
    for p in report["problems"][:20]:
        print(" - " + p, file=sys.stderr)
    return 0  # always 0; pipeline records the report honestly


if __name__ == "__main__":
    raise SystemExit(main())
