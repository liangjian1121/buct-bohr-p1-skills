#!/usr/bin/env python3
"""Enforce locked glossary targets on already drafted translations.

This is the mechanical half of “术语稳”: if a locked source term (or a
listed variant) appears in a unit, the locked target must appear in the
translation. When the source form is still sitting untranslated in the
target, replace it. Formulas are copied exactly. The script does not
invent translations for pending units and does not guess new glosses.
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

from common import load_json, write_json, write_text  # noqa: E402
from draft_alignment import bilingual_markdown  # noqa: E402


def term_present(haystack: str, term: str) -> bool:
    if not term:
        return False
    return re.search(re.escape(term), haystack or "", re.I) is not None


def replace_term(text: str, source: str, target: str) -> tuple[str, int]:
    """Replace source-term occurrences that were left in the translation."""
    if not source or not target or not text:
        return text, 0
    pattern = re.compile(re.escape(source), re.I)
    count = 0

    def _sub(m: re.Match) -> str:
        nonlocal count
        # Do not touch if this occurrence is already the locked target
        # (can happen when source is a substring of target, rare).
        count += 1
        return target

    new, n = pattern.subn(_sub, text)
    return new, n


def source_in_unit(unit: dict[str, Any], term: dict[str, Any]) -> bool:
    src = unit.get("source") or ""
    if term_present(src, term.get("source") or ""):
        return True
    for v in term.get("variants") or []:
        if term_present(src, v):
            return True
    return False


def main() -> int:
    parser = argparse.ArgumentParser(description="Enforce locked glossary targets on translations")
    parser.add_argument("--work-dir", default="/app/work")
    parser.add_argument("--output-dir", default="/app/output")
    args = parser.parse_args()
    work_dir = Path(args.work_dir)
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    alignment = load_json(work_dir / "alignment.json", optional=True) or load_json(output_dir / "alignment.json", optional=True) or {}
    glossary = (
        load_json(work_dir / "glossary.json", optional=True)
        or load_json(output_dir / "glossary.json", optional=True)
        or {}
    )
    units = alignment.get("units") or []
    terms = glossary.get("terms") if isinstance(glossary, dict) else glossary
    if not isinstance(terms, list):
        terms = []
    locked = [t for t in terms if t.get("locked") and t.get("target") and t.get("source")]

    changes: list[dict[str, Any]] = []
    unresolved: list[dict[str, Any]] = []

    for unit in units:
        uid = unit.get("unit_id") or ""
        typ = unit.get("type")
        src = unit.get("source") or ""
        tgt = unit.get("target") or ""
        status = unit.get("target_status") or "pending"

        if typ == "formula":
            if tgt and re.sub(r"\s+", "", tgt) != re.sub(r"\s+", "", src):
                unit["target"] = src
                unit["target_status"] = "copied"
                changes.append({
                    "unit_id": uid,
                    "action": "restore_formula",
                    "detail": "formula unit was rewritten; restored the source symbols",
                })
            elif not tgt:
                unit["target"] = src
                unit["target_status"] = "copied"
                changes.append({"unit_id": uid, "action": "copy_formula", "detail": "copied source formula"})
            continue

        if not tgt.strip() or status == "pending":
            continue

        for term in locked:
            if not source_in_unit(unit, term):
                continue
            if term_present(tgt, term["target"]):
                continue
            # Try to replace leftover source / variants in the translation.
            new = tgt
            total = 0
            forms = [term["source"], *(term.get("variants") or [])]
            # Longer forms first so "graphene oxide" wins over "graphene".
            forms = sorted({f for f in forms if f}, key=len, reverse=True)
            for form in forms:
                new, n = replace_term(new, form, term["target"])
                total += n
            if total and term_present(new, term["target"]):
                unit["target"] = new
                tgt = new
                changes.append({
                    "unit_id": uid,
                    "action": "enforce_term",
                    "source": term["source"],
                    "target": term["target"],
                    "replacements": total,
                })
            else:
                unresolved.append({
                    "unit_id": uid,
                    "source": term["source"],
                    "expected": term["target"],
                    "detail": "locked term is in the source but the locked target is still absent after enforcement",
                })

    alignment["units"] = units
    alignment["translated_count"] = sum(
        1 for u in units if (u.get("target") or "").strip() and u.get("target_status") != "pending"
    )
    alignment["pending_count"] = sum(
        1 for u in units if u.get("target_status") == "pending" or not (u.get("target") or "").strip()
    )
    write_json(work_dir / "alignment.json", alignment)
    write_json(output_dir / "alignment.json", alignment)
    md = bilingual_markdown(units, alignment.get("direction") or {}, alignment.get("case_id") or "")
    write_text(work_dir / "bilingual.md", md)
    write_text(output_dir / "bilingual.md", md)

    report = {
        "locked_term_count": len(locked),
        "change_count": len(changes),
        "unresolved_count": len(unresolved),
        "changes": changes,
        "unresolved": unresolved,
        "note": "Only locked glossary entries are enforced. Unresolved items need manual review.",
    }
    write_json(work_dir / "glossary_enforcement.json", report)
    write_json(output_dir / "glossary_enforcement.json", report)
    print(
        f"glossary enforcement: locked={len(locked)} changes={len(changes)} unresolved={len(unresolved)}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
