#!/usr/bin/env python3
"""Run the structured-notes pipeline and write result.json early, then improve it.

Always writes a result.json, even on failure. Does not invent case_id or paper text.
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

from common import load_json, now_iso, write_json  # noqa: E402
from write_result import merge  # noqa: E402

STAGES = (
    ("prepare", "prepare_workspace.py"),
    ("extract", "extract_document.py"),
    ("segment", "segment_sections.py"),
    ("notes", "build_notes.py"),
    ("index", "index_notes.py"),
    ("verify", "verify_notes.py"),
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
        "notes.md",
        "paper_card.json",
        "section_notes.json",
        "knowledge_points.json",
        "qa.json",
        "gaps.json",
        "conditions.json",
        "verification.json",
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
    built = load_json(work_dir / "notes_build.json", optional=True) or {}
    card = load_json(output_dir / "paper_card.json", optional=True) or built.get("card") or {}
    gaps = load_json(output_dir / "gaps.json", optional=True) or built.get("gaps") or []
    qa = load_json(output_dir / "qa.json", optional=True) or built.get("qa") or []

    errors = list(extra_errors)
    for rec in stage_logs:
        if not rec.get("ok"):
            errors.append(f"{rec['script']} failed (code={rec.get('returncode')}): {(rec.get('stderr') or '')[:300]}")

    status = built.get("status") or "partial"
    limits = built.get("limits") or ""
    if not (output_dir / "notes.md").is_file():
        status = "failed" if status != "failed" else status
        if not limits:
            limits = "notes.md was not produced."
    if not document and not (work_dir / "document.json").is_file():
        status = "failed"
        limits = limits or "document extraction did not run."

    change_records = [{"time": now_iso(), "stage": rec["script"], "ok": rec.get("ok")} for rec in stage_logs]
    uncertainty = []
    for g in gaps:
        uncertainty.append({
            "item": g.get("field") or g.get("kind"),
            "reason": g.get("detail") or "",
            "confidence": g.get("confidence") or "uncertain",
        })
    manual = []
    for item in qa:
        if item.get("status") in {"insufficient_evidence", "draft"} or item.get("confidence") in {"inferred", "missing", "uncertain"}:
            manual.append({
                "item": item.get("id") or "qa",
                "reason": item.get("note") or "question draft or missing evidence needs review",
            })
    for f in (card.get("fields") or []):
        if f.get("confidence") in {"inferred", "conflict", "uncertain"}:
            manual.append({"item": f.get("field"), "reason": f.get("note") or "needs human confirmation"})

    verification = load_json(output_dir / "verification.json", optional=True) or load_json(work_dir / "verification.json", optional=True) or {}
    self_check = {
        "notes_present": (output_dir / "notes.md").is_file(),
        "paper_card_present": (output_dir / "paper_card.json").is_file(),
        "heading_found": bool((load_json(work_dir / "sections.json", optional=True) or {}).get("heading_found")),
        "question_count": len(qa),
        "gap_count": len(gaps),
        "condition_count": len(card.get("conditions") or built.get("conditions") or []),
        "core_fields_missing": [
            f.get("field")
            for f in (card.get("fields") or [])
            if f.get("field") in {"research_question", "data", "methods", "main_findings", "limitations", "conclusions"}
            and f.get("confidence") == "missing"
        ],
        "verification": verification,
    }

    sources = built.get("sources") or []
    if not sources:
        primary = document.get("primary") if isinstance(document, dict) else ""
        if primary:
            sources = [{"file": primary, "role": "primary_paper"}]

    return {
        "case_id": summary.get("case_id") or built.get("case_id") or "",
        "status": status,
        "outputs": collect_outputs(output_dir),
        "sources": sources,
        "uncertainty": uncertainty,
        "change_records": change_records,
        "manual_review": manual,
        "gaps": gaps,
        "errors": errors,
        "self_check": self_check,
        "limits": limits,
        "paper_card": card,
        "qa": qa,
        "warnings": built.get("warnings") or [],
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


def main() -> int:
    parser = argparse.ArgumentParser(description="Run literature structured-notes pipeline")
    parser.add_argument("--input-dir", default="/input")
    parser.add_argument("--work-dir", default="/app/work")
    parser.add_argument("--output-dir", default="/app/output")
    args = parser.parse_args()

    input_dir = Path(args.input_dir)
    work_dir = Path(args.work_dir)
    output_dir = Path(args.output_dir)
    work_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)

    case_path = input_dir / "case.json"
    stage_logs: list[dict[str, Any]] = []
    errors: list[str] = []

    # Early placeholder so a timeout still leaves a result.
    early = {
        "case_id": "",
        "status": "partial",
        "outputs": {},
        "sources": [],
        "uncertainty": [{"item": "pipeline", "reason": "pipeline still running or interrupted", "confidence": "uncertain"}],
        "change_records": [{"time": now_iso(), "stage": "start"}],
        "manual_review": [],
        "gaps": [],
        "errors": [],
        "self_check": {},
        "limits": "pipeline started; this file will be overwritten as stages finish.",
    }
    write_result(case_path, output_dir, early)

    stage_logs.append(run_stage("prepare_workspace.py", [
        "--input-dir", str(input_dir),
        "--work-dir", str(work_dir),
    ]))
    write_result(case_path, output_dir, make_draft(work_dir, output_dir, stage_logs, errors))

    stage_logs.append(run_stage("extract_document.py", ["--work-dir", str(work_dir)]))
    write_result(case_path, output_dir, make_draft(work_dir, output_dir, stage_logs, errors))

    stage_logs.append(run_stage("segment_sections.py", ["--work-dir", str(work_dir)]))
    write_result(case_path, output_dir, make_draft(work_dir, output_dir, stage_logs, errors))

    stage_logs.append(run_stage("build_notes.py", [
        "--work-dir", str(work_dir),
        "--output-dir", str(output_dir),
    ]))
    write_result(case_path, output_dir, make_draft(work_dir, output_dir, stage_logs, errors))
    stage_logs.append(run_stage("index_notes.py", [
        "--work-dir", str(work_dir),
        "--output-dir", str(output_dir),
    ]))
    write_result(case_path, output_dir, make_draft(work_dir, output_dir, stage_logs, errors))
    stage_logs.append(run_stage("verify_notes.py", [
        "--work-dir", str(work_dir),
        "--output-dir", str(output_dir),
    ]))
    final_path = write_result(case_path, output_dir, make_draft(work_dir, output_dir, stage_logs, errors))
    print(f"pipeline finished; result={final_path}")
    # Non-zero only if prepare+extract both failed hard and no notes exist.
    if not (output_dir / "notes.md").is_file() and not any(r.get("ok") for r in stage_logs):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
