#!/usr/bin/env python3
"""Check a bilingual alignment for coverage, number/unit fidelity, citations,
figure references, glossary consistency, and negation/hedge/relation cues.

Cue checks are bidirectional (English or Chinese). Flags problems for human
review. Does not invent corrections.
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
from fidelity import (  # noqa: E402
    MARKUP,
    missing_citations,
    missing_cues,
    missing_fig_refs,
    missing_numbers,
    missing_units,
    normalize_number,
    preserve_list,
)

def term_present(haystack: str, term: str) -> bool:
    if not term:
        return False
    return re.search(re.escape(term), haystack or "", re.I) is not None



def main() -> int:
    parser = argparse.ArgumentParser(description="Verify bilingual alignment against the source")
    parser.add_argument("--work-dir", default="/app/work")
    parser.add_argument("--output-dir", default="/app/output")
    args = parser.parse_args()
    work_dir = Path(args.work_dir)
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    alignment = load_json(work_dir / "alignment.json", optional=True) or {}
    glossary = load_json(work_dir / "glossary.json", optional=True) or load_json(output_dir / "glossary.json", optional=True) or {}
    units = alignment.get("units") or []
    terms = glossary.get("terms") if isinstance(glossary, dict) else glossary
    if not isinstance(terms, list):
        terms = []
    locked = [t for t in terms if t.get("locked") and t.get("target") and t.get("source")]

    issues: list[dict[str, Any]] = []
    markup_spans: list[dict[str, Any]] = []

    def issue(kind: str, unit_id: str, detail: str, severity: str = "error") -> None:
        issues.append({"kind": kind, "unit_id": unit_id, "detail": detail, "severity": severity})

    seen_ids = []
    for unit in units:
        uid = unit.get("unit_id") or ""
        seen_ids.append(uid)
        src = unit.get("source") or ""
        tgt = unit.get("target") or ""
        status = unit.get("target_status") or "pending"
        typ = unit.get("type")

        if typ != "formula" and (not tgt.strip() or status == "pending"):
            issue("coverage", uid, "unit has no translation yet", "warning")
            continue
        if typ == "formula":
            if normalize_number(tgt.replace(" ", "")) and src.replace(" ", "") not in tgt.replace(" ", "") and tgt.replace(" ", "") != src.replace(" ", ""):
                # allow exact or whitespace-normalized copy
                if re.sub(r"\s+", "", tgt) != re.sub(r"\s+", "", src):
                    issue("formula", uid, "formula unit was rewritten; copy the source symbols", "error")
            continue

        for n in missing_numbers(src, tgt):
            issue("number", uid, f"source number {n!r} is missing from the translation", "error")
        for u in missing_units(src, tgt):
            issue("unit", uid, f"source unit {u!r} is missing from the translation", "error")
        for tok in missing_citations(src, tgt):
            issue("citation", uid, f"citation mark {tok!r} is missing from the translation", "error")
        for tok in missing_fig_refs(src, tgt):
            issue("reference", uid, f"figure/table/equation reference {tok!r} may be missing", "error")
        for cue in missing_cues(src, tgt):
            severity = "error" if cue in {"negation", "hedge"} else "warning"
            issue(cue, uid, f"source has a {cue} cue that is not visible in the translation", severity)

        for term in locked:
            if term_present(src, term["source"]) or any(term_present(src, v) for v in term.get("variants") or []):
                if not term_present(tgt, term["target"]):
                    issue(
                        "terminology",
                        uid,
                        f"locked term {term['source']!r} should appear as {term['target']!r}",
                        "error",
                    )

        for m in MARKUP.finditer(tgt):
            markup_spans.append({"unit_id": uid, "kind": m.group(1)})

        leftover = re.findall(r"%%KEEP:[^%]+%%", tgt)
        if leftover:
            issue("placeholder", uid, "unrestored protection placeholders remain: " + ", ".join(leftover), "warning")

    # duplicate / missing ids
    if len(seen_ids) != len(set(seen_ids)):
        issue("alignment", "", "duplicate unit_id values exist", "error")

    def typ_of(u):
        return (u.get("type") or u.get("unit_type") or "body")

    type_names = ("title", "abstract", "caption", "conclusion", "body", "formula", "heading")
    by_type = {}
    for name in type_names:
        group = [u for u in units if typ_of(u) == name]
        if not group:
            continue
        pending_g = [u for u in group if typ_of(u) != "formula" and (u.get("target_status") == "pending" or not (u.get("target") or "").strip())]
        by_type[name] = {"count": len(group), "pending": len(pending_g)}
        if pending_g:
            issue("coverage_type", "", f"{name} units still pending: " + ", ".join((u.get("unit_id") or "?") for u in pending_g[:8]), "warning")

    for term in locked:
        missing_scope = []
        for u in units:
            typ = typ_of(u)
            if typ not in {"title", "abstract", "caption", "conclusion", "body", "heading"}:
                continue
            src_hit = term_present(u.get("source") or "", term["source"]) or any(
                term_present(u.get("source") or "", v) for v in term.get("variants") or []
            )
            if not src_hit:
                continue
            tgt = u.get("target") or ""
            if not tgt.strip() or u.get("target_status") == "pending":
                continue
            if not term_present(tgt, term["target"]):
                missing_scope.append(f"{typ}:{u.get('unit_id')}")
        if missing_scope:
            issue(
                "terminology_scope",
                "",
                f"locked term {term['source']!r}->{term['target']!r} missing in " + ", ".join(missing_scope[:10]),
                "error",
            )

    coverage = {
        "unit_count": len(units),
        "translated": sum(1 for u in units if (u.get("target") or "").strip() and u.get("target_status") != "pending"),
        "pending": sum(1 for u in units if u.get("target_status") == "pending" or not (u.get("target") or "").strip()),
        "formula_copied": sum(1 for u in units if u.get("type") == "formula"),
        "markup_count": len(markup_spans),
        "by_type": by_type,
        "cue_errors": sum(1 for i in issues if i["kind"] in {"negation", "hedge"} and i["severity"] == "error"),
    }
    errors = [i for i in issues if i["severity"] == "error"]
    warnings = [i for i in issues if i["severity"] == "warning"]
    payload = {
        "ok": not errors,
        "coverage": coverage,
        "issue_count": len(issues),
        "error_count": len(errors),
        "warning_count": len(warnings),
        "issues": issues,
        "uncertain_or_untranslated_marks": markup_spans,
        "locked_term_count": len(locked),
        "note": "Verification against source units only. A clean example check is not an official score.",
    }
    write_json(work_dir / "verification.json", payload)
    write_json(output_dir / "verification.json", payload)

    lines = [
        "# 译文核验清单",
        "",
        f"- 单元总数: {coverage['unit_count']}",
        f"- 已译/已复制: {coverage['translated']}",
        f"- 待译: {coverage['pending']}",
        f"- 错误: {payload['error_count']}；警告: {payload['warning_count']}",
        "",
    ]
    if not issues:
        lines.append("未发现脚本可检测的问题。人工仍须核对指代对象、语气与译名是否贴切。否定、限定和约数已由脚本检查，但语气选词仍需人工确认。")
    else:
        lines.append("| 级别 | 类型 | 单元 | 说明 |")
        lines.append("|------|------|------|------|")
        for i in issues:
            detail = (i["detail"] or "").replace("|", "/")
            lines.append(f"| {i['severity']} | {i['kind']} | {i['unit_id']} | {detail} |")
    write_text(output_dir / "verification.md", "\n".join(lines) + "\n")
    write_text(work_dir / "verification.md", "\n".join(lines) + "\n")
    print(f"verification errors={payload['error_count']} warnings={payload['warning_count']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
