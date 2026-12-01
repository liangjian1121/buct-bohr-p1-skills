#!/usr/bin/env python3
"""Restore dropped numbers' companion units, citation marks, and formulas.

This is a mechanical safety net for 关系准. It never invents scientific
prose. Pending units are left untouched. Formula units are copied from the
source. Citation marks that disappeared from an already-translated unit are
appended in their original form. A unit that still sits next to its number
in the source is reinserted after that number when the number itself survived.
Missing bare numbers are reported, not guessed into the sentence.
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
from fidelity import (  # noqa: E402
    append_token,
    missing_citations,
    missing_numbers,
    missing_units,
    restore_number_unit_phrases,
)
from protect_spans import restore  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Restore dropped units, citations, and formulas")
    parser.add_argument("--work-dir", default="/app/work")
    parser.add_argument("--output-dir", default="/app/output")
    args = parser.parse_args()
    work_dir = Path(args.work_dir)
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    alignment = load_json(work_dir / "alignment.json", optional=True) or load_json(output_dir / "alignment.json", optional=True) or {}
    units = alignment.get("units") or []
    changes: list[dict[str, Any]] = []
    unresolved: list[dict[str, Any]] = []

    for unit in units:
        uid = unit.get("unit_id") or ""
        typ = unit.get("type")
        src = unit.get("source") or ""
        tgt = unit.get("target") or ""
        status = unit.get("target_status") or "pending"

        if typ == "formula":
            if re.sub(r"\s+", "", tgt) != re.sub(r"\s+", "", src):
                unit["target"] = src
                unit["target_status"] = "copied"
                changes.append({"unit_id": uid, "action": "restore_formula", "detail": "formula unit restored from source"})
            elif not tgt.strip():
                unit["target"] = src
                unit["target_status"] = "copied"
                changes.append({"unit_id": uid, "action": "copy_formula", "detail": "copied source formula"})
            continue

        if not tgt.strip() or status == "pending":
            continue

        if "%%KEEP:" in tgt:
            restored = restore(tgt, unit.get("protected_spans") or [])
            if restored != tgt:
                unit["target"] = restored
                tgt = restored
                changes.append({"unit_id": uid, "action": "restore_placeholders", "detail": "replaced leftover %%KEEP%% placeholders"})

        for cite in missing_citations(src, tgt):
            tgt = append_token(tgt, cite)
            unit["target"] = tgt
            changes.append({"unit_id": uid, "action": "restore_citation", "token": cite})

        restored = restore_number_unit_phrases(tgt, src)
        if restored != tgt:
            unit["target"] = restored
            tgt = restored
            changes.append({"unit_id": uid, "action": "restore_units", "detail": "restored number-unit phrases from the source"})
        for unit_tok in missing_units(src, tgt):
            unresolved.append({
                "unit_id": uid,
                "kind": "unit",
                "token": unit_tok,
                "detail": "source unit is still missing and could not be placed after its number",
            })

        for num in missing_numbers(src, tgt):
            unresolved.append({
                "unit_id": uid,
                "kind": "number",
                "token": num,
                "detail": "source number is missing; not inserted automatically because placement would be guessed",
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
        "change_count": len(changes),
        "unresolved_count": len(unresolved),
        "changes": changes,
        "unresolved": unresolved,
        "note": "Mechanical restorations only. Missing bare numbers are reported, not invented.",
    }
    write_json(work_dir / "fidelity_restore.json", report)
    write_json(output_dir / "fidelity_restore.json", report)
    print(f"fidelity restore: changes={len(changes)} unresolved={len(unresolved)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
