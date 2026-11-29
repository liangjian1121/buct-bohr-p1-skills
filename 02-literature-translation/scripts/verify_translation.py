#!/usr/bin/env python3
"""Check a bilingual alignment for coverage, number/unit fidelity, citations,
figure references, glossary consistency, and negation/limitation cues.

Flags problems for human review. Does not invent corrections.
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
from protect_spans import find_spans, load_patterns  # noqa: E402

SRC_NEG = re.compile(
    r"\b(?:not|no|never|neither|nor|without|cannot|can't|don't|doesn't|didn't|"
    r"wasn't|weren't|is not|are not|was not|were not|do not|does not|did not|"
    r"no longer|none|nobody|nothing)\b",
    re.I,
)
TGT_NEG = re.compile(
    r"不|未|无|非|没有|并非|绝不|未能|无法|不宜|勿|并非是|不是|不再|尚未"
)
MARKUP = re.compile(r"\[\[(UNCERTAIN|UNTRANSLATED|CONFLICT):")
NUM_TOKEN = re.compile(
    r"(?<![A-Za-z])[+-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?:\s*[×x]\s*10\s*\^?\s*[-−]?\s*\d+)?"
)
UNIT_TOKEN = re.compile(
    r"(?:°C|℃|eV|nm|μm|µm|mm|cm|μmol|µmol|mmol|mol|mL|μL|µL|kPa|MPa|GPa|"
    r"mAh|wt%|mol%|vol%|ppm|ppb|h-1|h⁻¹|Hz|kHz|MHz)"
)
CITE_TOKEN = re.compile(r"\[\s*\d+(?:\s*[-–—,;]\s*\d+)*\s*\]")
FIG_TOKEN = re.compile(
    r"(?i)(?:Fig(?:ure)?s?\.?|Tables?|Schemes?|Eq(?:uation)?s?\.?|图|表|公式|方程)"
    r"\s*[.:：]?\s*\(?\s*[0-9A-Za-z]+"
)


def normalize_number(token: str) -> str:
    t = token.replace(",", "").replace("−", "-").replace(" ", "")
    t = t.replace("×10^", "e").replace("x10^", "e").replace("×10", "e")
    return t


def numbers_in(text: str) -> list[str]:
    return [m.group(0) for m in NUM_TOKEN.finditer(text or "")]


def missing_numbers(source: str, target: str) -> list[str]:
    have = {normalize_number(n) for n in numbers_in(target)}
    missing = []
    for n in numbers_in(source):
        key = normalize_number(n)
        if key not in have:
            missing.append(n)
    return missing


def missing_tokens(pattern: re.Pattern, source: str, target: str) -> list[str]:
    found = [m.group(0) for m in pattern.finditer(source or "")]
    missing = []
    tgt = target or ""
    for tok in found:
        # For fig/eq, accept if the identifier number appears with either language label.
        if pattern is FIG_TOKEN:
            m = re.search(r"([0-9A-Za-z]+)\s*\)?$", tok.strip())
            ident = m.group(1) if m else tok
            if ident and ident in tgt:
                continue
        if tok not in tgt:
            missing.append(tok)
    return missing


def source_has_negation(text: str) -> bool:
    return bool(SRC_NEG.search(text or ""))


def target_has_negation(text: str) -> bool:
    return bool(TGT_NEG.search(text or "")) or bool(SRC_NEG.search(text or ""))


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
        for u in UNIT_TOKEN.findall(src):
            if u not in tgt and u.replace("µ", "μ") not in tgt and u.replace("μ", "µ") not in tgt:
                issue("unit", uid, f"source unit {u!r} is missing from the translation", "error")
        for tok in missing_tokens(CITE_TOKEN, src, tgt):
            issue("citation", uid, f"citation mark {tok!r} is missing from the translation", "error")
        for tok in missing_tokens(FIG_TOKEN, src, tgt):
            issue("reference", uid, f"figure/table/equation reference {tok!r} may be missing", "error")
        if source_has_negation(src) and not target_has_negation(tgt) and not MARKUP.search(tgt):
            issue("negation", uid, "source has a negation or limitation cue that is not visible in the translation", "error")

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
        lines.append("未发现脚本可检测的问题。人工仍须核对指代、因果与译名是否贴切。")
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
