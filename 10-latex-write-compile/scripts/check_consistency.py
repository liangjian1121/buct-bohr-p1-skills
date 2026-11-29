#!/usr/bin/env python3
"""Check formulas, tables, cross-refs, bibliography, and required template fields."""
from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import extract_case_id  # noqa: E402

FIELD_SYNONYMS = {
    "title": ("title", "标题"),
    "author": ("author", "authors", "作者"),
    "abstract": ("abstract", "摘要"),
    "keywords": ("keywords", "keyword", "关键词"),
    "affiliation": ("affiliation", "institute", "address", "单位", "affiliations"),
    "date": ("date", "日期"),
    "advisor": ("advisor", "supervisor", "导师"),
}

REQUIRED_HINT_RE = re.compile(
    r"(必填|必须|需要包含|required|must include|must have|模板必填)",
    re.I,
)


def _task_required_fields(task_text: str, case: Any) -> list[str]:
    wanted: list[str] = []
    blob = (task_text or "") + "\n"
    if isinstance(case, dict):
        for key in ("required_fields", "template_fields", "required", "must_include"):
            val = case.get(key)
            if isinstance(val, list):
                wanted.extend(str(x).strip().lower() for x in val if str(x).strip())
            elif isinstance(val, str) and val.strip():
                wanted.extend(x.strip().lower() for x in val.split(",") if x.strip())
        blob += " ".join(str(v) for v in case.values() if isinstance(v, str))
    lower = blob.lower()
    # If the task talks about required template fields, look for known names nearby.
    for canonical, names in FIELD_SYNONYMS.items():
        for name in names:
            if re.search(r"(必填|必须|required|must).{0,24}" + re.escape(name), lower) or re.search(
                re.escape(name) + r".{0,24}(必填|必须|required|must)", lower
            ):
                if canonical not in wanted:
                    wanted.append(canonical)
    # Default academic minimum only when the task mentions 模板必填项 or required fields.
    if REQUIRED_HINT_RE.search(blob) and not wanted:
        wanted.extend(["title", "author", "abstract"])
    # Always record presence of title/author/abstract as informational, but only
    # mark missing ones as gaps when they were requested.
    return wanted


def present_fields(analysis: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
    found: dict[str, list[dict[str, Any]]] = {}
    for item in analysis.get("template_fields") or []:
        name = (item.get("field") or "").lower()
        canonical = name
        for key, names in FIELD_SYNONYMS.items():
            if name in names:
                canonical = key
                break
        if item.get("empty"):
            continue
        found.setdefault(canonical, []).append(item)
    return found


def closest_label(missing: str, labels: list[str]) -> str | None:
    if not missing or not labels:
        return None
    miss = missing.lower()
    # same after punctuation
    norm = re.sub(r"[^a-z0-9]+", "", miss)
    candidates = []
    for lab in labels:
        n = re.sub(r"[^a-z0-9]+", "", lab.lower())
        if not n:
            continue
        if n == norm or n.startswith(norm) or norm.startswith(n):
            candidates.append((abs(len(n) - len(norm)), lab))
        elif n[:4] and n[:4] == norm[:4] and abs(len(n) - len(norm)) <= 3:
            candidates.append((abs(len(n) - len(norm)) + 2, lab))
    candidates.sort()
    return candidates[0][1] if candidates else None


def closest_key(missing: str, keys: list[str]) -> str | None:
    return closest_label(missing, keys)


def check_consistency(
    inventory: dict[str, Any],
    analysis: dict[str, Any],
    task_text: str = "",
    case: Any = None,
) -> dict[str, Any]:
    present = present_fields(analysis)
    required = _task_required_fields(task_text, case)
    missing_fields = [f for f in required if f not in present]

    labels = [lb["label"] for lb in analysis.get("labels") or []]
    bib_keys = [e["key"] for e in analysis.get("bib_entries") or []]
    cite_keys = [c["key"] for c in analysis.get("citations") or []]
    ref_labels = [r["label"] for r in analysis.get("references") or []]

    undefined_refs = []
    for ref in analysis.get("references") or []:
        if ref["label"] not in labels:
            undefined_refs.append({
                **ref,
                "suggestion": closest_label(ref["label"], labels),
            })
    undefined_cites = []
    for cite in analysis.get("citations") or []:
        if cite["key"] not in set(bib_keys):
            undefined_cites.append({
                **cite,
                "suggestion": closest_key(cite["key"], bib_keys),
            })
    unused_bib = [k for k in bib_keys if k not in set(cite_keys)]
    unused_labels = [k for k in labels if k not in set(ref_labels)]

    table_issues = []
    table_values: list[dict[str, Any]] = []
    for table in analysis.get("tables") or []:
        for idx in table.get("row_width_mismatches") or []:
            table_issues.append({
                "file": table.get("file"),
                "line": table.get("line"),
                "row": idx,
                "column_spec": table.get("column_spec"),
                "message": f"row {idx} does not match column spec {table.get('column_spec')!r}",
            })
        for r_i, row in enumerate(table.get("rows") or [], 1):
            for c_i, cell in enumerate(row, 1):
                if re.search(r"\d", cell or ""):
                    table_values.append({
                        "file": table.get("file"),
                        "table_line": table.get("line"),
                        "row": r_i,
                        "column": c_i,
                        "value": cell,
                        "source": f"{table.get('file')}:{table.get('line')} row {r_i} col {c_i}",
                    })

    numbered = [f for f in analysis.get("formulas") or [] if f.get("numbered")]
    unlabelled_numbered = [f for f in numbered if not f.get("labels")]

    notes: list[str] = []
    if unused_bib:
        notes.append("Some .bib entries are never cited; they were not deleted.")
    if unused_labels:
        notes.append("Some labels are never referenced; they were not deleted.")
    if unlabelled_numbered:
        notes.append(
            f"{len(unlabelled_numbered)} numbered formula environment(s) have no \\label; numbering will exist but cannot be cross-referenced."
        )

    return {
        "required_fields_requested": required,
        "fields_present": {k: v for k, v in present.items()},
        "missing_required_fields": missing_fields,
        "undefined_references": undefined_refs,
        "undefined_citations": undefined_cites,
        "unused_bib_keys": unused_bib,
        "unused_labels": unused_labels,
        "duplicate_labels": [
            name for name, n in __import__("collections").Counter(labels).items() if n > 1
        ],
        "table_column_issues": table_issues,
        "table_values": table_values,
        "formulas": {
            "total": len(analysis.get("formulas") or []),
            "numbered": len(numbered),
            "numbered_without_label": len(unlabelled_numbered),
        },
        "notes": notes,
        "ok_refs": not undefined_refs and not any(
            __import__("collections").Counter(labels).values() and n > 1
            for n in __import__("collections").Counter(labels).values()
        ),
        "ok_cites": not undefined_cites,
        "ok_tables": not table_issues,
        "ok_fields": not missing_fields,
    }


def render_consistency_markdown(check: dict[str, Any]) -> str:
    lines = ["# 一致性检查（源码意图与模板约束）", ""]
    lines.append("本报告只根据当前源码和任务说明核对，不编造表格数值或参考文献。")
    lines.append("")
    lines.append("## 模板必填项")
    if check.get("required_fields_requested"):
        lines.append("任务或案例中明确要求的字段： " + ", ".join(check["required_fields_requested"]))
        if check.get("missing_required_fields"):
            lines.append("缺失： " + ", ".join(check["missing_required_fields"]))
        else:
            lines.append("要求的字段在源码中均能找到非空内容。")
    else:
        lines.append("任务未明确列出必填项。已观察到的字段： " + (
            ", ".join(check.get("fields_present") or []) or "（无）"
        ))
    lines.append("")
    lines.append("## 交叉引用")
    uref = check.get("undefined_references") or []
    if not uref:
        lines.append("所有 \\ref/\\eqref/\\cref 都能在源码中找到对应 \\label。")
    else:
        for item in uref:
            sug = f"（源码中接近的标签：`{item['suggestion']}`）" if item.get("suggestion") else ""
            lines.append(f"- `{item.get('file')}:{item.get('line')}` `\\{item.get('command')}{{{item.get('label')}}}` 无对应标签 {sug}")
    if check.get("duplicate_labels"):
        lines.append("重复标签：" + ", ".join(f"`{x}`" for x in check["duplicate_labels"]))
    lines.append("")
    lines.append("## 参考文献")
    ucite = check.get("undefined_citations") or []
    if not ucite:
        lines.append("所有引用键都能在已解析的 .bib 条目中找到。")
    else:
        for item in ucite:
            sug = f"（接近的条目：`{item['suggestion']}`）" if item.get("suggestion") else ""
            lines.append(f"- `{item.get('file')}:{item.get('line')}` `\\{item.get('command')}{{{item.get('key')}}}` 无对应条目 {sug}")
    if check.get("unused_bib_keys"):
        lines.append("未被引用、因此未删除的条目：" + ", ".join(f"`{k}`" for k in check["unused_bib_keys"]))
    lines.append("")
    lines.append("## 表格数值与列宽")
    if check.get("table_column_issues"):
        for item in check["table_column_issues"]:
            lines.append(f"- `{item['file']}:{item['line']}` {item['message']}")
    else:
        lines.append("未发现行内单元格数量与列格式不一致。")
    values = check.get("table_values") or []
    if values:
        lines.append("")
        lines.append("从源码抽出的含数字单元格（供与原文意图对照，数值未改写）：")
        for v in values[:80]:
            lines.append(f"- {v['source']}: `{v['value']}`")
        if len(values) > 80:
            lines.append(f"- … 其余 {len(values) - 80} 个单元格见 consistency.json")
    else:
        lines.append("源码中没有抽出含数字的表格单元格。")
    lines.append("")
    lines.append("## 公式编号")
    f = check.get("formulas") or {}
    lines.append(
        f"共 {f.get('total', 0)} 处公式，其中编号环境 {f.get('numbered', 0)} 处，"
        f"编号但无 \\label 的 {f.get('numbered_without_label', 0)} 处。"
    )
    for note in check.get("notes") or []:
        lines.append(f"- {note}")
    lines.append("")
    return "\n".join(lines)
