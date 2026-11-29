#!/usr/bin/env python3
"""Write a bilingual alignment skeleton from segmented units.

Translations are left empty except for formula units copied from the source.
This is not a scientific translation and must not be treated as an official answer.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from common import infer_direction, load_json, write_json, write_text  # noqa: E402


def bilingual_markdown(units: list[dict[str, Any]], direction: dict[str, str], case_id: str) -> str:
    src_lang = direction.get("source_language") or "source"
    tgt_lang = direction.get("target_language") or "target"
    lines = [
        "# 双语对照（草稿）",
        "",
        f"- case_id: `{case_id or ''}`（从运行时案例复制，未找到则留空）",
        f"- 方向: {src_lang} → {tgt_lang}"
        + ("（推断，需核对）" if direction.get("direction_assumed") else ""),
        "- 本文件由脚本根据原文单元生成。未填写的译文不是答案。",
        "",
    ]
    current_section = None
    for unit in units:
        section = unit.get("section")
        if section != current_section:
            current_section = section
            lines.extend([f"## {section}", ""])
        status = unit.get("target_status") or "pending"
        loc = f"pages {unit.get('page_start')}–{unit.get('page_end')}"
        if unit.get("page_start") == unit.get("page_end"):
            loc = f"page {unit.get('page_start')}"
        lines.append(f"### {unit.get('unit_id')} · {unit.get('type')} · {loc} · {status}")
        lines.append("")
        lines.append("**原文**")
        lines.append("")
        lines.append(unit.get("source") or "")
        lines.append("")
        lines.append("**译文**")
        lines.append("")
        lines.append(unit.get("target") or "（待译）")
        lines.append("")
        if unit.get("notes"):
            lines.append("- 说明: " + "; ".join(unit["notes"]))
            lines.append("")
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="Write bilingual alignment drafts")
    parser.add_argument("--work-dir", default="/app/work")
    parser.add_argument("--output-dir", default="/app/output")
    args = parser.parse_args()
    work_dir = Path(args.work_dir)
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    summary = load_json(work_dir / "case_summary.json", optional=True) or {}
    case = load_json(work_dir / "case.json", optional=True) or {}
    units_doc = load_json(work_dir / "units.json", optional=True) or {}
    glossary = load_json(work_dir / "glossary.json", optional=True) or {}
    document = load_json(work_dir / "document.json", optional=True) or {}
    units = units_doc.get("units") or []
    direction = summary.get("direction") or infer_direction(case, "")
    case_id = summary.get("case_id") or ""

    alignment = {
        "case_id": case_id,
        "direction": direction,
        "unit_count": len(units),
        "translated_count": sum(1 for u in units if (u.get("target") or "").strip() and u.get("target_status") != "pending"),
        "pending_count": sum(1 for u in units if u.get("target_status") == "pending" or not (u.get("target") or "").strip()),
        "units": units,
        "glossary_ref": "glossary.json",
        "note": "Skeleton only. Empty targets are not translations. Official cases are supplied at runtime.",
    }
    write_json(work_dir / "alignment.json", alignment)
    write_json(output_dir / "alignment.json", alignment)
    md = bilingual_markdown(units, direction if isinstance(direction, dict) else {}, case_id)
    write_text(work_dir / "bilingual.md", md)
    write_text(output_dir / "bilingual.md", md)
    if glossary:
        write_json(output_dir / "glossary.json", glossary)

    # compact source list for the agent
    lines = ["# Translation units (source only)", ""]
    for u in units:
        lines.append(f"## {u.get('unit_id')} [{u.get('type')}] {u.get('section')}")
        lines.append("")
        lines.append(u.get("source_protected") or u.get("source") or "")
        lines.append("")
    write_text(work_dir / "units_protected.md", "\n".join(lines))
    print(f"alignment: {len(units)} units, pending={alignment['pending_count']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
