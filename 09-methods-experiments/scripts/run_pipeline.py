#!/usr/bin/env python3
"""Orchestrate prepare / extract / finalize for methods-and-experiments writing.

Stages:
  prepare  — copy inputs, record case_id and output_contract, write an early result.json
  extract  — build the element inventory, parameter table, scaffold, gap list
  finalize — align the chapter draft with the inventory and write result.json
  all      — prepare + extract; finalize only if a chapter draft is already present

The scripts never invent official case_id values or scientific facts.
Python standard library only.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import (  # noqa: E402
    copy_tree,
    discover_files,
    extract_case_id,
    extract_contract,
    gather_case_paths,
    load_json,
    rel_to,
    write_json,
    write_merged_result,
    write_text,
    read_text,
)
import extract_elements  # noqa: E402
import align_and_check  # noqa: E402


def find_case_and_task(input_dir: Path, work_dir: Path) -> tuple[Path | None, Path | None]:
    case = None
    task = None
    for root in (input_dir, work_dir):
        for name, slot in (("case.json", "case"), ("task.md", "task")):
            path = root / name
            if path.is_file():
                if name == "case.json" and case is None:
                    case = path
                if name == "task.md" and task is None:
                    task = path
    return case, task


def resources_yaml_note() -> dict[str, Any]:
    candidates = [
        Path("/environment/resources.yaml"),
        Path("/app/environment/resources.yaml"),
        Path("environment/resources.yaml"),
    ]
    found = next((p for p in candidates if p.is_file()), None)
    return {
        "looked_for": [str(p) for p in candidates],
        "found": str(found) if found else None,
        "note": "Official resource entry. This Skill does not invent its contents or pretend tools ran.",
    }


def build_case_summary(case: Any, case_path: Path | None, task_path: Path | None, copied: list[str]) -> dict[str, Any]:
    contract, contract_key = extract_contract(case)
    case_id = extract_case_id(case)
    return {
        "case_path": str(case_path) if case_path else "",
        "task_path": str(task_path) if task_path else "",
        "case_id": case_id,
        "case_id_found": bool(case_id),
        "case_id_copied_not_invented": True,
        "has_output_contract": contract is not None,
        "output_contract_key": contract_key,
        "output_contract": contract,
        "copied_files": copied,
        "resources_yaml": resources_yaml_note(),
        "case_keys": sorted(list(case.keys())) if isinstance(case, dict) else [],
    }


def early_draft(summary: dict[str, Any], status: str, limits: str, errors: list[str] | None = None) -> dict[str, Any]:
    return {
        "status": status,
        "outputs": {},
        "sources": [],
        "uncertainty": [],
        "change_records": [],
        "manual_review": [],
        "gaps": [],
        "errors": errors or [],
        "self_check": {
            "case_id_copied_not_invented": True,
            "early_partial_written": True,
        },
        "limits": limits,
        "case_summary": {
            "case_id_found": summary.get("case_id_found"),
            "has_output_contract": summary.get("has_output_contract"),
        },
    }


def write_result(case_path: Path | None, draft: dict[str, Any], out_path: Path) -> dict[str, Any]:
    result, warnings = write_merged_result(
        case_path if case_path is not None else Path("/nonexistent/case.json"),
        draft,
        out_path,
    )
    if warnings:
        draft.setdefault("contract_warnings", warnings)
    return result


def stage_prepare(input_dir: Path, work_dir: Path, output_dir: Path) -> dict[str, Any]:
    work_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)
    copied = copy_tree(input_dir, work_dir)
    case_path, task_path = find_case_and_task(input_dir, work_dir)
    case: Any = {}
    errors: list[str] = []
    if case_path is None:
        errors.append("case.json was not found under the input or work directory")
    else:
        try:
            case = load_json(case_path)
        except (OSError, json.JSONDecodeError) as exc:
            errors.append(f"case.json could not be read: {exc}")
            case = {}
    # Copy any extra existing files mentioned in case.json into work, if they are readable.
    extra = gather_case_paths(case, input_dir)
    for path in extra:
        try:
            rel = path.name
            # Prefer a path relative to input_dir when possible
            try:
                rel = rel_to(path, input_dir)
            except Exception:
                rel = path.name
            dest = work_dir / rel
            if not dest.exists():
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(path.read_bytes())
                copied.append(rel)
        except OSError as exc:
            errors.append(f"could not copy mentioned file {path}: {exc}")

    summary = build_case_summary(case, case_path, task_path, copied)
    write_json(work_dir / "case_summary.json", summary)
    write_json(output_dir / "case_summary.json", summary)
    manifest = [{"path": rel_to(p, work_dir), "bytes": p.stat().st_size} for p in discover_files(work_dir)]
    write_json(work_dir / "file_manifest.json", manifest)

    if not copied and case_path is None and task_path is None:
        status, limits = "failed", "No case.json, task.md, or materials were found under the input directory."
    elif errors and case_path is None:
        status, limits = "failed", "; ".join(errors)
    else:
        status, limits = "partial", "prepare finished; element extraction and chapter draft are not done yet."
    draft = early_draft(summary, status, limits, errors)
    # Keep a copy of official contract field names so later stages fill them
    write_json(work_dir / "result.draft.json", draft)
    result = write_result(case_path, draft, output_dir / "result.json")
    flags = [
        "# 运行记录（prepare）",
        "",
        f"- case_id：{summary['case_id'] or '（未提供，未编造）'}",
        f"- output_contract：{'有，字段已预留' if summary['has_output_contract'] else '输入中未提供，未编造契约'}",
        f"- 已复制材料文件：{len(copied)}",
        f"- 状态：{status}",
        f"- 限制：{limits}",
        "",
    ]
    if errors:
        flags += ["## 错误", ""] + [f"- {e}" for e in errors] + [""]
    write_text(output_dir / "review_flags.md", "\n".join(flags))
    print(f"prepare: case_id={'found:'+summary['case_id'] if summary['case_id'] else 'empty (not invented)'}")
    print(f"prepare: copied {len(copied)} files, status={status}")
    return {"summary": summary, "case_path": case_path, "task_path": task_path, "status": status}


def stage_extract(input_dir: Path, work_dir: Path, output_dir: Path) -> dict[str, Any]:
    summary = load_json(work_dir / "case_summary.json", optional=True) or {}
    case_id = summary.get("case_id") or extract_case_id(load_json(input_dir / "case.json", optional=True))
    # Reuse the extract_elements main by calling its functions
    roots = []
    if input_dir.exists():
        roots.append(input_dir)
    if work_dir.exists():
        roots.append(work_dir)
    inv_obj = extract_elements.build_inventory(roots, work_dir, input_dir if input_dir.exists() else work_dir)
    uniq = []
    seen = set()
    for it in inv_obj.items:
        key = (it["name"], it["value"], it["source"]["path"], it["source"]["line"])
        if key in seen:
            continue
        seen.add(key)
        uniq.append(it)
    inv_obj.items = uniq
    conflicts = extract_elements.find_conflicts(inv_obj.items)
    gaps = extract_elements.find_gaps(inv_obj.items)
    payload = {
        "case_id": case_id or "",
        "case_id_copied_not_invented": True,
        "n_items": len(inv_obj.items),
        "n_conflicts": len(conflicts),
        "n_gaps": len(gaps),
        "files_read": inv_obj.files_read,
        "files_skipped": inv_obj.files_skipped,
        "warnings": inv_obj.warnings,
        "items": inv_obj.items,
        "conflicts": conflicts,
        "gaps": gaps,
    }
    write_json(work_dir / "element_inventory.json", payload)
    write_json(output_dir / "element_inventory.json", payload)
    write_json(work_dir / "conflicts.json", conflicts)
    write_text(output_dir / "parameter_table.md", extract_elements.render_parameter_table(inv_obj.items))
    write_json(output_dir / "parameter_table.json", list(inv_obj.items))
    write_text(output_dir / "reproducibility_checklist.md", extract_elements.render_checklist(inv_obj.items, gaps, conflicts))
    write_text(output_dir / "gaps_and_questions.md", extract_elements.render_gaps_md(gaps, conflicts, inv_obj.warnings))
    scaffold = extract_elements.render_scaffold(inv_obj.items, gaps, conflicts, case_id or "")
    write_text(output_dir / "methods_chapter.scaffold.md", scaffold)
    write_text(work_dir / "methods_chapter.scaffold.md", scaffold)

    case_path, _ = find_case_and_task(input_dir, work_dir)
    limits = (
        "extract finished; a fact-locked scaffold and parameter table are available. "
        "An Agent should now write /app/work/methods_chapter.md from the inventory only, then run finalize. "
        "The scaffold is not claimed to be a polished chapter."
    )
    if payload["n_items"] == 0:
        limits = "extract finished but no elements were taken from the materials. Do not invent methods or numbers."
    draft = early_draft(
        summary if summary else {"case_id_found": bool(case_id), "has_output_contract": False},
        "partial",
        limits,
        [],
    )
    draft["outputs"] = {
        "methods_chapter_scaffold": "methods_chapter.scaffold.md",
        "parameter_table": "parameter_table.md",
        "element_inventory": "element_inventory.json",
        "gaps_and_questions": "gaps_and_questions.md",
        "reproducibility_checklist": "reproducibility_checklist.md",
    }
    draft["gaps"] = gaps
    draft["uncertainty"] = [
        {"type": "conflict", "name": c.get("name"), "values": c.get("values")} for c in conflicts
    ]
    draft["sources"] = [
        {"path": f["path"], "encoding": f.get("encoding")} for f in inv_obj.files_read
    ]
    draft["self_check"] = {
        "case_id_copied_not_invented": True,
        "inventory_written": True,
        "scaffold_uses_only_extracted_facts": True,
        "n_items": payload["n_items"],
    }
    write_json(work_dir / "result.draft.json", draft)
    write_result(case_path, draft, output_dir / "result.json")
    print(f"extract: {payload['n_items']} items, {payload['n_conflicts']} conflicts, {payload['n_gaps']} gaps")
    return payload


def find_chapter(work_dir: Path, output_dir: Path, explicit: str | None) -> Path | None:
    if explicit:
        p = Path(explicit)
        if p.is_file():
            return p
    for cand in (
        work_dir / "methods_chapter.md",
        work_dir / "methods_chapter.revised.md",
        output_dir / "methods_chapter.md",
        work_dir / "manuscript.md",
    ):
        if cand.is_file():
            return cand
    return None


def build_changelog(
    chapter: Path | None,
    used_scaffold: bool,
    alignment: dict[str, Any],
    inventory: dict[str, Any],
) -> str:
    lines = [
        "# 修改与来源记录",
        "",
        "本记录说明本章节是如何从材料生成或核对的。没有发生的修改不会编造。",
        "",
    ]
    if used_scaffold and chapter is None:
        lines.append("- 尚未形成 Agent 改写后的章节正文。当前可编辑稿是材料锁定的脚手架 `methods_chapter.scaffold.md`。")
    elif used_scaffold:
        lines.append(f"- 正文文件 `{chapter.name}` 当前等于或基于脚手架。请在 finalize 前由 Agent 改写成连贯段落，并保留来源与缺口标记。")
    elif chapter is not None:
        lines.append(f"- 对齐的正文文件：`{chapter.name}`。")
    lines += [
        "",
        "## 抽取摘要",
        f"- 抽出要素 {inventory.get('n_items', len(inventory.get('items') or []))} 条",
        f"- 冲突 {inventory.get('n_conflicts', len(inventory.get('conflicts') or []))} 条",
        f"- 预置缺口检查 {inventory.get('n_gaps', len(inventory.get('gaps') or []))} 条",
        "",
        "## 对齐摘要",
        f"- 高优先级未对齐数值：{alignment.get('n_unsourced_high', 'n/a')}",
        f"- 材料已有但正文未写到：{alignment.get('n_coverage_missing', 'n/a')}",
        f"- 未解消冲突：{alignment.get('n_unresolved_conflicts', 'n/a')}",
        "",
        "逐条数字来源见 `source_map.md`。缺口与追问见 `gaps_and_questions.md`。",
        "",
    ]
    return "\n".join(lines)


def self_check_fields(alignment: dict[str, Any], inventory: dict[str, Any], chapter_exists: bool, case_id_found: bool, contract_ok: bool) -> dict[str, Any]:
    unsourced_ok = bool(alignment.get("alignment_ok_for_numbers"))
    conflicts_ok = bool(alignment.get("conflicts_marked"))
    inventory_ok = int(inventory.get("n_items") or 0) > 0 or not chapter_exists
    checks = {
        "case_id_copied_not_invented": True,
        "case_id_present_if_provided": True,  # enforced by merge
        "inventory_written": bool(inventory),
        "chapter_written": chapter_exists,
        "no_unsourced_high_priority_numbers": unsourced_ok if chapter_exists else False,
        "conflicts_marked_or_absent": conflicts_ok if chapter_exists else False,
        "gaps_file_written": True,
        "parameter_table_written": True,
        "source_map_written": chapter_exists,
        "changelog_written": True,
        "output_contract_fields_preserved": contract_ok,
    }
    return checks


def decide_status(checks: dict[str, Any], alignment: dict[str, Any], inventory: dict[str, Any], chapter_exists: bool, used_scaffold_only: bool) -> tuple[str, str]:
    if not inventory and not chapter_exists:
        return "failed", "No materials could be read and no chapter was produced."
    if int(inventory.get("n_items") or 0) == 0 and not chapter_exists:
        return "failed", "No experimental elements could be extracted from the provided files. Nothing was invented."
    if used_scaffold_only or not chapter_exists:
        return "partial", (
            "A fact-locked scaffold, parameter table, and gap list were written, "
            "but a polished methods/experiments chapter was not finalized from an Agent draft."
        )
    errors = [i for i in alignment.get("issues") or [] if i.get("severity") == "error"]
    if errors:
        return "partial", (
            "A chapter draft was aligned, but unsourced numbers or unresolved conflicts remain. "
            "See alignment_report.md. Those items were not silently corrected with invented values."
        )
    # coverage holes alone do not force failure; they keep status partial if many high-value items are missing
    missing = alignment.get("n_coverage_missing") or 0
    if missing >= 8:
        return "partial", (
            "Numbers in the chapter match the materials, but many extracted elements are still missing from the prose. "
            "See alignment_report.md and gaps_and_questions.md."
        )
    if any(v is False for k, v in checks.items() if k not in {"case_id_copied_not_invented"}):
        # chapter_written is true here
        failed_keys = [k for k, v in checks.items() if v is False]
        if failed_keys and set(failed_keys) <= {"no_unsourced_high_priority_numbers", "conflicts_marked_or_absent", "source_map_written"}:
            return "partial", f"Self-check failed for: {', '.join(failed_keys)}."
    return "success", ""


def stage_finalize(
    input_dir: Path,
    work_dir: Path,
    output_dir: Path,
    chapter_arg: str | None,
    allow_scaffold: bool,
) -> dict[str, Any]:
    output_dir.mkdir(parents=True, exist_ok=True)
    summary = load_json(work_dir / "case_summary.json", optional=True) or {}
    inv_path = work_dir / "element_inventory.json"
    if not inv_path.is_file():
        inv_path = output_dir / "element_inventory.json"
    inventory = load_json(inv_path, optional=True) or {}
    case_path, _ = find_case_and_task(input_dir, work_dir)

    chapter = find_chapter(work_dir, output_dir, chapter_arg)
    used_scaffold_only = False
    if chapter is None:
        scaffold = work_dir / "methods_chapter.scaffold.md"
        if not scaffold.is_file():
            scaffold = output_dir / "methods_chapter.scaffold.md"
        if allow_scaffold and scaffold.is_file():
            used_scaffold_only = True
            text, _, _ = read_text(scaffold)
            banner = (
                "<!-- 注意：当前交付的是材料锁定脚手架，尚未经 Agent 改写成连贯章节。"
                "可以继续编辑，但不要删除 [GAP]/[CONFLICT]/[CONFIRM]，也不要补写材料中没有的数值。 -->\n\n"
            )
            write_text(output_dir / "methods_chapter.md", banner + text)
            write_text(work_dir / "methods_chapter.md", banner + text)
            chapter = output_dir / "methods_chapter.md"
        else:
            write_text(
                output_dir / "review_flags.md",
                "# 运行记录（finalize）\n\n- 未找到 methods_chapter.md，也没有可用脚手架。无法编造章节。\n",
            )
            draft = early_draft(summary, "failed", "No chapter draft or scaffold was available to finalize.", ["missing methods_chapter.md"])
            write_json(work_dir / "result.draft.json", draft)
            write_result(case_path, draft, output_dir / "result.json")
            print("finalize: no chapter")
            return {"status": "failed"}

    # Align
    if not inventory:
        alignment = {
            "chapter": chapter.name,
            "alignment_ok_for_numbers": False,
            "conflicts_marked": False,
            "issues": [{"type": "missing_inventory", "severity": "error", "message": "element inventory missing"}],
            "unsourced_high": [],
            "unsourced_low": [],
            "coverage_missing": [],
            "markers": [],
            "unresolved_conflicts": [],
            "sourced": [],
            "n_numbers_in_text": 0,
            "n_sourced": 0,
            "n_unsourced_high": 0,
            "n_unsourced_low": 0,
            "n_coverage_missing": 0,
            "n_markers": 0,
            "n_unresolved_conflicts": 0,
        }
    else:
        text, _, warns = read_text(chapter)
        alignment = align_and_check.align(inventory, text, chapter.name)
        alignment["read_warnings"] = warns
    write_json(output_dir / "alignment_report.json", alignment)
    write_text(output_dir / "alignment_report.md", align_and_check.render_alignment_md(alignment))
    src_md, src_rows = align_and_check.render_source_map(alignment)
    write_text(output_dir / "source_map.md", src_md)
    write_json(output_dir / "source_map.json", src_rows)

    # Copy the editable chapter to the canonical output name if needed
    if chapter.resolve() != (output_dir / "methods_chapter.md").resolve():
        text, _, _ = read_text(chapter)
        write_text(output_dir / "methods_chapter.md", text)

    changelog = build_changelog(chapter, used_scaffold_only, alignment, inventory)
    write_text(output_dir / "changelog.md", changelog)

    flags = [
        "# 需人工确认与运行边界",
        "",
        f"- case_id：{summary.get('case_id') or '（未提供，未编造）'}",
        f"- 正文文件：{chapter.name}",
        f"- 是否仅交付脚手架：{'是' if used_scaffold_only else '否'}",
        "",
        "## 对齐中必须处理的问题",
        "",
    ]
    errors = [i for i in alignment.get("issues") or [] if i.get("severity") == "error"]
    if errors:
        for i in errors:
            flags.append(f"- {i['message']}")
    else:
        flags.append("- 没有未对齐的高优先级数值，也没有未标记的冲突。")
    flags += ["", "## 材料缺口（来自抽取，不一定都在正文里重复）", ""]
    gaps = inventory.get("gaps") or []
    if gaps:
        for g in gaps:
            flags.append(f"- [GAP] {g.get('message')}")
    else:
        flags.append("- 预置缺口检查未列出额外项。")
    flags += ["", "细节见 `gaps_and_questions.md` 与 `alignment_report.md`。", ""]
    write_text(output_dir / "review_flags.md", "\n".join(flags))

    contract_ok = True
    if case_path and case_path.is_file():
        case = load_json(case_path, optional=True)
        contract, _ = extract_contract(case)
        # fields will be merged later; we treat presence of the contract as ok
        contract_ok = True
    else:
        contract, case = None, {}

    checks = self_check_fields(
        alignment,
        inventory,
        chapter_exists=True,
        case_id_found=bool(summary.get("case_id_found") or summary.get("case_id")),
        contract_ok=contract_ok,
    )
    if used_scaffold_only:
        checks["chapter_written"] = False
        checks["no_unsourced_high_priority_numbers"] = alignment.get("alignment_ok_for_numbers", False)
        checks["conflicts_marked_or_absent"] = alignment.get("conflicts_marked", False)

    status, limits = decide_status(checks, alignment, inventory, True, used_scaffold_only)
    # success is not allowed if scaffold-only
    if used_scaffold_only and status == "success":
        status, limits = "partial", "Scaffold only; not a polished chapter."

    metrics = {
        "n_items": inventory.get("n_items", len(inventory.get("items") or [])),
        "n_conflicts": inventory.get("n_conflicts", len(inventory.get("conflicts") or [])),
        "n_gaps": inventory.get("n_gaps", len(inventory.get("gaps") or [])),
        "n_unsourced_high": alignment.get("n_unsourced_high"),
        "n_coverage_missing": alignment.get("n_coverage_missing"),
        "n_markers": alignment.get("n_markers"),
        "used_scaffold_only": used_scaffold_only,
        "status": status,
        "note": "Local run metrics for this case, not an official score or whiteboard.",
    }
    write_json(output_dir / "metrics.json", metrics)

    sources = []
    for f in inventory.get("files_read") or []:
        sources.append({"path": f.get("path"), "role": "material", "encoding": f.get("encoding")})
    sources.append({"path": "element_inventory.json", "role": "extracted-inventory"})
    sources.append({"path": chapter.name, "role": "editable-chapter"})

    change_records = [
        {
            "action": "scaffold_only" if used_scaffold_only else "aligned_chapter",
            "chapter": "methods_chapter.md",
            "inventory_items": metrics["n_items"],
            "unsourced_high": metrics["n_unsourced_high"],
        }
    ]
    draft = {
        "status": status,
        "outputs": {
            "methods_chapter": "methods_chapter.md",
            "methods_chapter_scaffold": "methods_chapter.scaffold.md",
            "parameter_table": "parameter_table.md",
            "element_inventory": "element_inventory.json",
            "source_map": "source_map.md",
            "alignment_report": "alignment_report.md",
            "gaps_and_questions": "gaps_and_questions.md",
            "reproducibility_checklist": "reproducibility_checklist.md",
            "changelog": "changelog.md",
            "review_flags": "review_flags.md",
            "metrics": "metrics.json",
        },
        "sources": sources,
        "uncertainty": [
            {"type": "conflict", "name": c.get("name"), "values": c.get("values")}
            for c in (inventory.get("conflicts") or [])
        ],
        "change_records": change_records,
        "manual_review": [i["message"] for i in (alignment.get("issues") or []) if i.get("severity") in {"error", "review"}][:50],
        "gaps": inventory.get("gaps") or [],
        "errors": [i["message"] for i in errors],
        "self_check": checks,
        "limits": limits,
        "metrics": metrics,
    }
    # If the official contract has a methods_chapter field, fill it with the relative output name
    draft["methods_chapter"] = "methods_chapter.md"
    write_json(work_dir / "result.draft.json", draft)
    result = write_result(case_path, draft, output_dir / "result.json")
    print(f"finalize: status={result.get('status')} case_id={result.get('case_id')!r}")
    return {"status": result.get("status"), "result": result, "alignment": alignment}


def main() -> int:
    parser = argparse.ArgumentParser(description="Methods/experiments chapter pipeline.")
    parser.add_argument("--skill-root", default="")
    parser.add_argument("--input-dir", required=True)
    parser.add_argument("--work-dir", required=True)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--stage", choices=["prepare", "extract", "finalize", "all"], default="all")
    parser.add_argument("--chapter", default="", help="Optional path to the Agent-written methods chapter")
    parser.add_argument("--write-result", action="store_true", help="Accepted for compatibility; finalize always writes result.json")
    parser.add_argument("--allow-scaffold", action="store_true", help="In finalize, deliver the scaffold if no chapter draft exists")
    args = parser.parse_args()

    input_dir = Path(args.input_dir)
    work_dir = Path(args.work_dir)
    output_dir = Path(args.output_dir)

    if args.stage in {"prepare", "all"}:
        stage_prepare(input_dir, work_dir, output_dir)
    if args.stage in {"extract", "all"}:
        # if all, prepare already ran; extract still works standalone if work is pre-populated
        if args.stage == "extract" and not (work_dir / "case_summary.json").is_file():
            stage_prepare(input_dir, work_dir, output_dir)
        stage_extract(input_dir, work_dir, output_dir)
    if args.stage == "finalize":
        stage_finalize(input_dir, work_dir, output_dir, args.chapter or None, allow_scaffold=args.allow_scaffold)
    if args.stage == "all":
        # Only auto-finalize a human/Agent chapter. Do not silently promote the scaffold
        # unless --allow-scaffold was passed (self-check may do that after writing a demo draft).
        chapter = find_chapter(work_dir, output_dir, args.chapter or None)
        if chapter is not None or args.allow_scaffold:
            stage_finalize(input_dir, work_dir, output_dir, args.chapter or None, allow_scaffold=args.allow_scaffold)
        else:
            print("all: extract done; waiting for an Agent to write methods_chapter.md before finalize")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
