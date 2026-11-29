#!/usr/bin/env python3
"""Run the Nanopublication assertion pipeline from runtime inputs to result.json.

The pipeline reads existing materials only. It does not invent official cases,
assertions, evidence, or source identifiers.
"""
from __future__ import annotations

import argparse
import subprocess
import sys
import traceback
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))


def run_step(script: str, argv: list[str]) -> int:
    cmd = [sys.executable, str(SCRIPT_DIR / script), *argv]
    print("+", " ".join(cmd))
    try:
        proc = subprocess.run(cmd)
    except OSError as exc:
        print(f"{script} could not be started: {exc}", file=sys.stderr)
        return 1
    if proc.returncode != 0:
        print(f"{script} exited with {proc.returncode}", file=sys.stderr)
    return proc.returncode


def write_early_result(output_dir: Path, case_path: Path, limits: str) -> None:
    """Leave a contract-compliant result.json even if a later stage crashes."""
    if str(SCRIPT_DIR) not in sys.path:
        sys.path.insert(0, str(SCRIPT_DIR))
    from common import extract_case_id, load_json, now_iso, write_json  # noqa: WPS433
    case = load_json(case_path, optional=True) or {}
    out = output_dir / "result.json"
    draft = {
        "case_id": extract_case_id(case) or "",
        "status": "partial",
        "outputs": {},
        "sources": [],
        "uncertainty": [{"item": "pipeline", "reason": "pipeline still running or a later stage failed", "confidence": "uncertain"}],
        "change_records": [{"time": now_iso(), "stage": "start"}],
        "manual_review": [],
        "gaps": [],
        "errors": [],
        "self_check": {},
        "limits": limits,
    }
    if out.is_file():
        return
    # Prefer write_result merge if available, but never crash the pipeline for this.
    try:
        from write_result import merge
        result, _ = merge(case, draft)
        write_json(out, result)
    except Exception as exc:  # noqa: BLE001
        draft["errors"] = [f"early result merge failed: {exc}"]
        write_json(out, draft)


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the assertion-splitting and evidence-binding pipeline.")
    parser.add_argument("--input-dir", default="/input")
    parser.add_argument("--work-dir", default="/app/work")
    parser.add_argument("--output-dir", default="/app/output")
    parser.add_argument("--overrides", default="", help="Optional reviewed assertions JSON.")
    args = parser.parse_args()

    input_dir = str(Path(args.input_dir))
    work_dir = str(Path(args.work_dir))
    output_dir = str(Path(args.output_dir))
    Path(work_dir).mkdir(parents=True, exist_ok=True)
    Path(output_dir).mkdir(parents=True, exist_ok=True)
    case_guess = Path(args.input_dir) / "case.json"
    if not case_guess.is_file():
        case_guess = Path(work_dir) / "case.json"
    try:
        write_early_result(
            Path(output_dir),
            case_guess,
            "pipeline started; this file will be overwritten as stages finish. No assertions have been invented.",
        )
    except Exception as exc:  # noqa: BLE001
        print(f"early result.json could not be written: {exc}", file=sys.stderr)

    steps = [
        ("prepare_workspace.py", ["--input-dir", input_dir, "--work-dir", work_dir]),
        ("extract_document.py", ["--work-dir", work_dir]),
        ("extract_source_meta.py", ["--work-dir", work_dir, "--case", str(Path(work_dir) / "case.json")]),
        ("segment_units.py", ["--work-dir", work_dir]),
        ("split_assertions.py", ["--work-dir", work_dir] + (["--overrides", args.overrides] if args.overrides else [])),
        ("bind_evidence.py", ["--work-dir", work_dir]),
        ("quality_check.py", ["--work-dir", work_dir]),
        ("export_structures.py", [
            "--work-dir", work_dir,
            "--output-dir", output_dir,
            "--case", str(Path(work_dir) / "case.json"),
        ]),
        ("write_result.py", [
            "--case", str(Path(input_dir) / "case.json"),
            "--draft", str(Path(work_dir) / "result.draft.json"),
            "--out", str(Path(output_dir) / "result.json"),
        ]),
    ]
    # If /input/case.json is missing, fall back to the copied work-dir case, if any.
    if not (Path(input_dir) / "case.json").is_file():
        steps[-1] = (
            "write_result.py",
            [
                "--case", str(Path(work_dir) / "case.json"),
                "--draft", str(Path(work_dir) / "result.draft.json"),
                "--out", str(Path(output_dir) / "result.json"),
            ],
        )

    try:
        for script, argv in steps:
            code = run_step(script, argv)
            # Continue after a non-zero step only if later steps can still record failure honestly.
            if code != 0 and script in {"prepare_workspace.py"}:
                return code
        print(f"pipeline finished; see {output_dir}/result.json")
        return 0
    except Exception as exc:  # noqa: BLE001
        traceback.print_exc()
        try:
            write_early_result(
                Path(output_dir),
                case_guess,
                f"pipeline raised {type(exc).__name__}: {exc}. Partial outputs were kept; no missing assertion was invented.",
            )
        except Exception:
            pass
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
