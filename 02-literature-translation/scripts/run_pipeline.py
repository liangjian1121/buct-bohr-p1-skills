#!/usr/bin/env python3
"""Run the literature-translation pipeline and write result.json early.

Always writes a result.json, even on failure. Does not invent case_id, paper
text, or scientific translations. If result.json has been written, the process
exits 0 so a mid-run error still leaves a contract-compliant snapshot.
"""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from common import load_json, now_iso, resolve_skill_root, write_json  # noqa: E402
from write_result import merge  # noqa: E402

STAGES = (
    ("prepare", "prepare_workspace.py", ["--input-dir", "{input}", "--work-dir", "{work}"]),
    ("extract", "extract_document.py", ["--work-dir", "{work}"]),
    ("segment", "segment_units.py", ["--work-dir", "{work}"]),
    ("protect", "protect_spans.py", ["--work-dir", "{work}"]),
    ("terms", "extract_terms.py", ["--work-dir", "{work}", "--output-dir", "{output}"]),
    ("align", "draft_alignment.py", ["--work-dir", "{work}", "--output-dir", "{output}"]),
    ("enforce_glossary", "enforce_glossary.py", ["--work-dir", "{work}", "--output-dir", "{output}"]),
    ("restore_fidelity", "restore_fidelity.py", ["--work-dir", "{work}", "--output-dir", "{output}"]),
    ("verify", "verify_translation.py", ["--work-dir", "{work}", "--output-dir", "{output}"]),
)


def run_stage(script: str, argv: list[str]) -> dict[str, Any]:
    rec: dict[str, Any] = {"script": script, "argv": argv, "returncode": None, "ok": False}
    try:
        proc = subprocess.run([sys.executable, str(SCRIPT_DIR / script), *argv], capture_output=True, text=True)
        rec["returncode"] = proc.returncode
        rec["ok"] = proc.returncode == 0
        rec["stdout"] = (proc.stdout or "")[-4000:]
        rec["stderr"] = (proc.stderr or "")[-4000:]
    except OSError as exc:
        rec["returncode"] = -1
        rec["ok"] = False
        rec["stderr"] = str(exc)
        rec["stdout"] = ""
    return rec


def collect_outputs(output_dir: Path) -> dict[str, str]:
    names = (
        "bilingual.md",
        "alignment.json",
        "glossary.json",
        "glossary_enforcement.json",
        "fidelity_restore.json",
        "verification.json",
        "verification.md",
        "unit_briefs.md",
        "result.json",
    )
    out = {}
    for name in names:
        path = output_dir / name
        if path.is_file():
            out[name] = str(path)
    return out


def make_draft(work_dir: Path, output_dir: Path, stage_logs: list[dict[str, Any]], extra_errors: list[str]) -> dict[str, Any]:
    summary = load_json(work_dir / "case_summary.json", optional=True) or {}
    document = load_json(work_dir / "document.json", optional=True) or {}
    units_doc = load_json(work_dir / "units.json", optional=True) or {}
    alignment = load_json(work_dir / "alignment.json", optional=True) or load_json(output_dir / "alignment.json", optional=True) or {}
    glossary = load_json(output_dir / "glossary.json", optional=True) or load_json(work_dir / "glossary.json", optional=True) or {}
    verification = load_json(output_dir / "verification.json", optional=True) or load_json(work_dir / "verification.json", optional=True) or {}
    units = alignment.get("units") or units_doc.get("units") or []

    errors = list(extra_errors)
    for rec in stage_logs:
        if not rec.get("ok"):
            errors.append(f"{rec['script']} failed (code={rec.get('returncode')}): {(rec.get('stderr') or '')[:300]}")

    pending = sum(1 for u in units if u.get("target_status") == "pending" or not (u.get("target") or "").strip())
    translated = sum(1 for u in units if (u.get("target") or "").strip() and u.get("target_status") != "pending")
    verify_errors = int(verification.get("error_count") or 0) if verification else 0

    limits_parts = []
    status = "partial"
    if not units:
        status = "failed"
        limits_parts.append("no translation units were produced from the input.")
    elif pending and translated == 0:
        status = "partial"
        limits_parts.append(
            "pipeline produced a bilingual skeleton and glossary candidates only; scientific translations are still pending."
        )
    elif pending:
        status = "partial"
        limits_parts.append(f"{pending} unit(s) remain untranslated.")
    elif verify_errors:
        status = "partial"
        limits_parts.append(f"translations are present but verification reported {verify_errors} error(s).")
    else:
        status = "success"

    flags = {}
    docs = document.get("documents") or []
    primary = None
    for d in docs:
        if d.get("path") == document.get("primary"):
            primary = d
            break
    if primary is None and docs:
        primary = docs[0]
    if isinstance(primary, dict):
        flags = primary.get("flags") or {}
        if flags.get("encrypted"):
            status = "failed" if not units else "partial"
            limits_parts.append("source PDF appears encrypted or permission-limited.")
        if flags.get("likely_scan"):
            limits_parts.append("source may be a scan; unread pages must be marked untranslated, not invented.")
        if flags.get("likely_two_column"):
            limits_parts.append("two-column layout suspected; verify unit order against the original pages.")
        if flags.get("empty") and not units:
            status = "failed"
            limits_parts.append("no extractable text layer.")

    if summary.get("missing"):
        limits_parts.append("unresolved input paths: " + ", ".join(summary.get("missing")[:8]))
    direction = summary.get("direction") or alignment.get("direction") or {}
    if direction.get("direction_assumed"):
        limits_parts.append(
            f"translation direction was inferred as {direction.get('source_language') or '?'}→{direction.get('target_language') or '?'}."
        )

    uncertainty = []
    for flag_name, reason in (
        ("likely_scan", "possible missing text layer / scan"),
        ("likely_two_column", "possible mixed reading order"),
        ("encrypted", "encrypted or permission-limited source"),
        ("very_long", "long document; later units may still be incomplete"),
    ):
        if flags.get(flag_name):
            uncertainty.append({"item": flag_name, "reason": reason, "confidence": "uncertain"})
    for issue in verification.get("issues") or []:
        if issue.get("severity") == "error":
            uncertainty.append({
                "item": issue.get("kind"),
                "reason": f"{issue.get('unit_id')}: {issue.get('detail')}",
                "confidence": "uncertain",
            })
    for mark in verification.get("uncertain_or_untranslated_marks") or []:
        uncertainty.append({
            "item": mark.get("kind"),
            "reason": f"marked in {mark.get('unit_id')}",
            "confidence": "uncertain",
        })

    manual = []
    for term in (glossary.get("terms") or [])[:]:
        if not term.get("target"):
            # only highlight high-priority unlocked candidates
            types = {o.get("type") for o in term.get("occurrences") or []}
            if types & {"title", "abstract", "caption"}:
                manual.append({
                    "item": term.get("term_id") or term.get("source"),
                    "reason": "high-priority glossary candidate has no locked target yet",
                })
    for issue in verification.get("issues") or []:
        if issue.get("severity") == "error":
            manual.append({"item": issue.get("unit_id") or issue.get("kind"), "reason": issue.get("detail")})

    gaps = []
    if pending:
        gaps.append({"kind": "pending_translation", "detail": f"{pending} unit(s) still pending", "confidence": "missing"})
    if flags.get("empty"):
        gaps.append({"kind": "source_text", "detail": "no extractable source text", "confidence": "missing"})

    sources = []
    if document.get("primary"):
        sources.append({"file": document["primary"], "role": "primary_paper"})
    for item in summary.get("copied") or []:
        dest = item.get("dest") or ""
        if dest.endswith("task.md"):
            sources.append({"file": dest, "role": "task"})
        elif dest.endswith("case.json"):
            sources.append({"file": dest, "role": "case"})
    for unit in units[:40]:
        span = unit.get("source_span") or {}
        if not span and not unit.get("unit_id"):
            continue
        sources.append({
            "file": span.get("file") or document.get("primary") or "",
            "role": "translation_unit",
            "unit_id": unit.get("unit_id"),
            "page_start": span.get("page_start") or unit.get("page_start"),
            "page_end": span.get("page_end") or unit.get("page_end"),
            "para_ids": span.get("para_ids") or unit.get("para_ids") or [],
            "char_start": span.get("char_start"),
            "char_end": span.get("char_end"),
            "excerpt": (span.get("excerpt") or (unit.get("source") or "")[:240]),
        })

    self_check = {
        "bilingual_present": (output_dir / "bilingual.md").is_file(),
        "alignment_present": (output_dir / "alignment.json").is_file(),
        "glossary_present": (output_dir / "glossary.json").is_file(),
        "verification_present": (output_dir / "verification.json").is_file(),
        "unit_count": len(units),
        "translated_count": translated,
        "pending_count": pending,
        "verification_errors": verify_errors,
        "direction": direction,
        "glossary_enforced": (output_dir / "glossary_enforcement.json").is_file(),
        "fidelity_restore_present": (output_dir / "fidelity_restore.json").is_file(),
        "units_with_source_span": sum(1 for u in units if u.get("source_span")),
    }

    change_records = [{"time": now_iso(), "stage": rec["script"], "ok": rec.get("ok")} for rec in stage_logs]

    return {
        "case_id": summary.get("case_id") or alignment.get("case_id") or "",
        "status": status,
        "outputs": collect_outputs(output_dir),
        "sources": sources,
        "uncertainty": uncertainty,
        "change_records": change_records,
        "manual_review": manual,
        "gaps": gaps,
        "errors": errors,
        "self_check": self_check,
        "limits": " ".join(limits_parts),
        "alignment_summary": {
            "unit_count": len(units),
            "types": units_doc.get("types") or {},
            "pending": pending,
            "translated": translated,
        },
        "warnings": list(summary.get("warnings") or []) + list(units_doc.get("warnings") or []),
        "pipeline_stages": [{"script": r["script"], "ok": r.get("ok"), "returncode": r.get("returncode")} for r in stage_logs],
    }


def write_result(case_path: Path, output_dir: Path, draft: dict[str, Any]) -> Path:
    case = load_json(case_path, optional=True) or {}
    result, warnings = merge(case, draft)
    out = output_dir / "result.json"
    write_json(out, result)
    if warnings:
        print("result warnings: " + " | ".join(warnings), file=sys.stderr)
    return out


def _stdlib_write_result(output_dir: Path, draft: dict[str, Any]) -> None:
    """Last-resort writer that does not depend on Skill helpers."""
    import json
    output_dir.mkdir(parents=True, exist_ok=True)
    path = output_dir / "result.json"
    payload = {
        "case_id": draft.get("case_id") or "",
        "status": draft.get("status") or "failed",
        "outputs": draft.get("outputs") or {},
        "sources": draft.get("sources") or [],
        "uncertainty": draft.get("uncertainty") or [],
        "change_records": draft.get("change_records") or [],
        "manual_review": draft.get("manual_review") or [],
        "gaps": draft.get("gaps") or [],
        "errors": draft.get("errors") or [],
        "self_check": draft.get("self_check") or {},
        "limits": draft.get("limits") or "",
    }
    for key, val in draft.items():
        if key not in payload:
            payload[key] = val
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="Run literature-translation pipeline")
    parser.add_argument("--input-dir", default="/input")
    parser.add_argument("--work-dir", default="/app/work")
    parser.add_argument("--output-dir", default="/app/output")
    parser.add_argument("--skill-root", default="", help="Skill root. If omitted, try /app/submission, then /skills/weekly-skill, then this package.")
    args = parser.parse_args()

    skill_root = resolve_skill_root(args.skill_root)
    input_dir = Path(args.input_dir)
    work_dir = Path(args.work_dir)
    output_dir = Path(args.output_dir)
    work_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)
    case_path = input_dir / "case.json"
    stage_logs: list[dict[str, Any]] = []
    errors: list[str] = []

    early = {
        "case_id": "",
        "status": "partial",
        "outputs": {},
        "sources": [],
        "uncertainty": [{"item": "pipeline", "reason": "pipeline still running or interrupted", "confidence": "uncertain"}],
        "change_records": [{"time": now_iso(), "stage": "start", "skill_root": str(skill_root)}],
        "manual_review": [],
        "gaps": [],
        "errors": [],
        "self_check": {"skill_root": str(skill_root)},
        "limits": "pipeline started; this file will be overwritten as stages finish.",
    }
    try:
        write_result(case_path, output_dir, early)
    except Exception as exc:
        errors.append(f"early result.json: {type(exc).__name__}: {exc}")
        try:
            _stdlib_write_result(output_dir, early)
        except Exception as exc2:
            print(f"early result.json could not be written: {exc2}", file=sys.stderr)

    try:
        mapping = {"input": str(input_dir), "work": str(work_dir), "output": str(output_dir)}
        for _name, script, tmpl in STAGES:
            argv = [part.format(**mapping) for part in tmpl]
            stage_logs.append(run_stage(script, argv))
            write_result(case_path, output_dir, make_draft(work_dir, output_dir, stage_logs, errors))
    except Exception as exc:
        errors.append(f"{type(exc).__name__}: {exc}")
        try:
            write_result(case_path, output_dir, make_draft(work_dir, output_dir, stage_logs, errors) | {
                "status": "failed",
                "limits": f"pipeline raised {type(exc).__name__}: {exc}. A result.json snapshot was kept. No translation was invented.",
            })
        except Exception as exc2:
            fallback = dict(early)
            fallback.update({
                "status": "failed",
                "errors": errors + [str(exc2)],
                "limits": f"pipeline raised {type(exc).__name__}: {exc}. A fallback result.json was stored. No translation was invented.",
            })
            try:
                _stdlib_write_result(output_dir, fallback)
            except Exception as exc3:
                print(f"failure result.json could not be written: {exc3}", file=sys.stderr)

    final_path = output_dir / "result.json"
    print(f"pipeline finished; result={final_path}")
    if final_path.is_file():
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
