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
from fidelity import detect_cues, cue_labels, preserve_list  # noqa: E402


def _locator(unit: dict[str, Any]) -> str:
    span = unit.get("source_span") or {}
    loc = f"pages {unit.get('page_start')}–{unit.get('page_end')}"
    if unit.get("page_start") == unit.get("page_end"):
        loc = f"page {unit.get('page_start')}"
    paras = span.get("para_ids") or unit.get("para_ids") or []
    if paras:
        loc += " · " + ", ".join(str(x) for x in paras)
    src_file = span.get("file") or ""
    if src_file:
        loc += f" · file `{src_file}`"
    start = span.get("char_start")
    end = span.get("char_end")
    if start is not None and end is not None:
        loc += f" · chars {start}-{end}"
    return loc


def _preserve_notes(unit: dict[str, Any], locked_terms: list[dict[str, Any]] | None = None) -> list[str]:
    src = unit.get("source") or ""
    preserved = preserve_list(src)
    notes = []
    keep = []
    for key, label in (("numbers", "数字"), ("units", "单位"), ("citations", "文献编号"), ("fig_refs", "图表/公式编号")):
        vals = preserved.get(key) or []
        if vals:
            keep.append(f"{label}: " + ", ".join(vals))
    if keep:
        notes.append("需原样保留 " + "；".join(keep))
    cues = preserved.get("cues") or cue_labels(detect_cues(src))
    if cues:
        notes.append("语气线索: " + ", ".join(cues) + "（译文中必须可见，不得改为相反或更肯定的表述）")
    applied = []
    for term in locked_terms or []:
        source = term.get("source") or ""
        target = term.get("target") or ""
        if not source or not target:
            continue
        blob = src
        forms = [source, *(term.get("variants") or [])]
        if any(form and form.lower() in blob.lower() for form in forms):
            applied.append(f"{source} → {target}")
    if applied:
        notes.append("本单元锁定术语: " + "；".join(applied))
    return notes


def _locked_terms(glossary: dict[str, Any] | None) -> list[dict[str, Any]]:
    terms = (glossary or {}).get("terms") if isinstance(glossary, dict) else glossary
    if not isinstance(terms, list):
        return []
    return [t for t in terms if t.get("locked") and t.get("target") and t.get("source")]



def bilingual_markdown(units: list[dict[str, Any]], direction: dict[str, str], case_id: str, glossary: dict[str, Any] | None = None) -> str:
    locked = _locked_terms(glossary)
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
        loc = _locator(unit)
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
        lines.append(f"- 定位: {loc}")
        for note in _preserve_notes(unit, locked):
            lines.append("- " + note)
        if unit.get("notes"):
            lines.append("- 说明: " + "; ".join(unit["notes"]))
        if unit.get("rationale"):
            lines.append("- 译法依据: " + str(unit.get("rationale")))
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
    locked = _locked_terms(glossary)
    for u in units:
        preserved = preserve_list(u.get("source") or "")
        u["cues"] = preserved.get("cues") or []
        u["must_keep"] = {
            key: preserved[key]
            for key in ("numbers", "units", "citations", "fig_refs")
            if preserved.get(key)
        }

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
    md = bilingual_markdown(units, direction if isinstance(direction, dict) else {}, case_id, glossary)
    write_text(work_dir / "bilingual.md", md)
    write_text(output_dir / "bilingual.md", md)
    if glossary:
        write_json(output_dir / "glossary.json", glossary)

    # compact source list and per-unit briefs for the agent
    lines = ["# Translation units (source only)", ""]
    briefs = [
        "# 逐单元翻译提纲（示例骨架，不是正式答案）",
        "",
        "翻译当前单元时可以阅读相邻单元，但不得把邻段内容并进本段。保护标记、数字、单位、文献编号和公式必须保留。语气线索（否定、限定、约数、因果、让步）必须在译文中可见。",
        "",
    ]
    for i, u in enumerate(units):
        lines.append(f"## {u.get('unit_id')} [{u.get('type')}] {u.get('section')}")
        lines.append("")
        lines.append(u.get("source_protected") or u.get("source") or "")
        lines.append("")
        prev_src = (units[i - 1].get("source") or "") if i else ""
        next_src = (units[i + 1].get("source") or "") if i + 1 < len(units) else ""
        briefs.append(f"## {u.get('unit_id')} · {u.get('type')} · {_locator(u)}")
        briefs.append("")
        briefs.append("原文:")
        briefs.append("")
        briefs.append(u.get("source_protected") or u.get("source") or "")
        briefs.append("")
        if prev_src:
            briefs.append("上一段（仅作上下文，勿并入本段）: " + prev_src[:400])
            briefs.append("")
        if next_src:
            briefs.append("下一段（仅作上下文，勿并入本段）: " + next_src[:400])
            briefs.append("")
        for note in _preserve_notes(u, locked):
            briefs.append("- " + note)
        briefs.append("")
    write_text(work_dir / "units_protected.md", "\n".join(lines))
    write_text(work_dir / "unit_briefs.md", "\n".join(briefs))
    write_text(output_dir / "unit_briefs.md", "\n".join(briefs))
    print(f"alignment: {len(units)} units, pending={alignment['pending_count']}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
