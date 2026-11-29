#!/usr/bin/env python3
"""Run the intro/related-work Skill pipeline.

Always writes a result.json, even on failure. Does not invent case_id or papers.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import traceback
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from common import extract_case_id, load_json, now_iso, write_json  # noqa: E402
from write_result import merge  # noqa: E402

STAGES = ("prepare", "extract", "draft", "write")


def run_script(script: Path, argv: list[str]) -> None:
    cmd = [sys.executable, str(script), *argv]
    proc = subprocess.run(cmd, check=False)
    if proc.returncode != 0:
        raise RuntimeError(f"{script.name} exited with {proc.returncode}")


def early_result(output_dir: Path, case: dict, status: str, limits: str, errors: list[str]) -> None:
    draft = {
        "case_id": extract_case_id(case) if case else "",
        "status": status,
        "outputs": {},
        "sources": [],
        "uncertainty": [],
        "change_records": [{"action": "pipeline_start", "at": now_iso(), "note": "honest partial result written early"}],
        "manual_review": [],
        "gaps": [],
        "errors": errors,
        "self_check": {},
        "limits": limits,
    }
    result, _ = merge(case, draft)
    write_json(output_dir / "result.json", result)


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the intro/related-work pipeline.")
    parser.add_argument("--skill-root", default=str(SCRIPT_DIR.parent))
    parser.add_argument("--input-dir", default="/input")
    parser.add_argument("--work-dir", default="/app/work")
    parser.add_argument("--output-dir", default="/app/output")
    parser.add_argument("--stage", default="all", help="all, or one of prepare,extract,draft,write")
    args = parser.parse_args()

    skill_root = Path(args.skill_root)
    scripts = skill_root / "scripts"
    input_dir = Path(args.input_dir)
    work_dir = Path(args.work_dir)
    output_dir = Path(args.output_dir)
    work_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)

    case_path = input_dir / "case.json"
    case = load_json(case_path, optional=True)
    early_result(output_dir, case if isinstance(case, dict) else {}, "partial", "pipeline started; draft not yet complete", [])

    requested = STAGES if args.stage in {"all", ""} else (args.stage,)
    try:
        if "prepare" in requested:
            run_script(
                scripts / "prepare_workspace.py",
                ["--input-dir", str(input_dir), "--work-dir", str(work_dir), "--summary", str(work_dir / "case_summary.json")],
            )
        if "extract" in requested:
            run_script(
                scripts / "extract_sources.py",
                ["--work-dir", str(work_dir), "--summary", str(work_dir / "case_summary.json"), "--out", str(work_dir / "documents.json")],
            )
        if "draft" in requested:
            run_script(
                scripts / "draft_intro.py",
                [
                    "--work-dir", str(work_dir),
                    "--output-dir", str(output_dir),
                    "--summary", str(work_dir / "case_summary.json"),
                    "--documents", str(work_dir / "documents.json"),
                ],
            )
        if "write" in requested or args.stage == "all":
            draft_path = work_dir / "draft_result.json"
            # Prefer a case copy in work, but merge uses the original input case.
            run_script(
                scripts / "write_result.py",
                ["--case", str(case_path), "--draft", str(draft_path), "--out", str(output_dir / "result.json")],
            )
    except Exception as exc:
        tb = traceback.format_exc()
        (work_dir / "pipeline_error.txt").write_text(tb, encoding="utf-8")
        print(tb, file=sys.stderr)
        draft = load_json(work_dir / "draft_result.json", optional=True) or {}
        if not isinstance(draft, dict):
            draft = {}
        draft.setdefault("case_id", extract_case_id(case) if isinstance(case, dict) else "")
        draft["status"] = "failed" if not draft.get("outputs") else "partial"
        draft.setdefault("errors", [])
        if isinstance(draft["errors"], list):
            draft["errors"].append(str(exc))
        draft["limits"] = (str(draft.get("limits") or "") + "; pipeline error: " + str(exc)).strip("; ")
        result, _ = merge(case if isinstance(case, dict) else {}, draft)
        write_json(output_dir / "result.json", result)
        print(f"wrote partial/failed result to {output_dir / 'result.json'}", file=sys.stderr)
        return 1

    print(f"pipeline complete; result at {output_dir / 'result.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
