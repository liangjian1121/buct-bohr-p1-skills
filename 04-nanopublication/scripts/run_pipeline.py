#!/usr/bin/env python3
"""Run the Nanopublication assertion pipeline from runtime inputs to result.json.

The pipeline reads existing materials only. It does not invent official cases,
assertions, evidence, or source identifiers. A contract-compliant result.json is
written as early as possible and again at the end, including when a stage fails.
"""
from __future__ import annotations

import argparse
import subprocess
import sys
import traceback
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
SKILL_ROOT = SCRIPT_DIR.parent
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


def _merge_or_write(output_dir: Path, case_path: Path, draft: dict) -> None:
    from common import extract_case_id, load_json, write_json  # noqa: WPS433

    out = output_dir / "result.json"
    case = load_json(case_path, optional=True) or {}
    if not isinstance(case, dict):
        case = {}
    try:
        from write_result import merge
        result, _ = merge(case, draft)
        write_json(out, result)
    except Exception as exc:  # noqa: BLE001
        draft = dict(draft)
        draft.setdefault("case_id", extract_case_id(case) or "")
        draft.setdefault("status", "failed")
        errors = list(draft.get("errors") or [])
        errors.append(f"result merge failed: {type(exc).__name__}: {exc}")
        draft["errors"] = errors
        write_json(out, draft)


def write_result_snapshot(
    output_dir: Path,
    case_path: Path,
    limits: str,
    status: str = "partial",
    errors: list[str] | None = None,
    overwrite: bool = False,
) -> None:
    """Leave a contract-compliant result.json even if a later stage crashes."""
    output_dir.mkdir(parents=True, exist_ok=True)
    out = output_dir / "result.json"
    if out.is_file() and not overwrite:
        return
    from common import extract_case_id, load_json, now_iso  # noqa: WPS433

    case = load_json(case_path, optional=True) or {}
    draft = {
        "case_id": extract_case_id(case) or "",
        "status": status,
        "outputs": {},
        "sources": [],
        "uncertainty": [
            {
                "item": "pipeline",
                "reason": limits,
                "confidence": "uncertain",
            }
        ],
        "change_records": [{"time": now_iso(), "stage": "pipeline", "note": limits}],
        "manual_review": [],
        "gaps": [],
        "errors": list(errors or []),
        "self_check": {},
        "limits": limits,
    }
    _merge_or_write(output_dir, case_path, draft)


def finalize_from_draft(
    output_dir: Path,
    input_dir: Path,
    work_dir: Path,
    fallback_limits: str = "",
    errors: list[str] | None = None,
) -> None:
    """Prefer write_result.py on the draft; otherwise snapshot a failed/partial result."""
    case_path = Path(input_dir) / "case.json"
    if not case_path.is_file():
        case_path = Path(work_dir) / "case.json"
    argv = [
        "--case", str(case_path),
        "--draft", str(Path(work_dir) / "result.draft.json"),
        "--out", str(Path(output_dir) / "result.json"),
    ]
    code = run_step("write_result.py", argv)
    if code == 0 and (Path(output_dir) / "result.json").is_file():
        return
    write_result_snapshot(
        Path(output_dir),
        case_path,
        fallback_limits or "write_result.py failed; a fallback result.json was written. No missing assertion was invented.",
        status="failed" if code != 0 else "partial",
        errors=list(errors or []) + ([f"write_result.py exited {code}"] if code != 0 else []),
        overwrite=True,
    )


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
    errors: list[str] = []
    try:
        Path(work_dir).mkdir(parents=True, exist_ok=True)
        Path(output_dir).mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        print(f"could not create work/output dirs: {exc}", file=sys.stderr)
        errors.append(f"mkdir failed: {exc}")

    case_guess = Path(args.input_dir) / "case.json"
    if not case_guess.is_file():
        case_guess = Path(work_dir) / "case.json"
    try:
        write_result_snapshot(
            Path(output_dir),
            case_guess,
            "pipeline started; this file will be overwritten as stages finish. No assertions have been invented.",
            status="partial",
            overwrite=False,
        )
    except Exception as exc:  # noqa: BLE001
        print(f"early result.json could not be written: {exc}", file=sys.stderr)
        errors.append(f"early result.json: {exc}")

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
    ]

    failed_hard = False
    try:
        for script, argv in steps:
            code = run_step(script, argv)
            if code != 0:
                errors.append(f"{script} exited {code}")
                if script == "prepare_workspace.py":
                    failed_hard = True
                    break
        finalize_from_draft(
            Path(output_dir),
            Path(input_dir),
            Path(work_dir),
            fallback_limits=("pipeline stopped after prepare_workspace failed; result.json records the failure without inventing assertions."
                             if failed_hard else
                             ("; ".join(errors) if errors else "")),
            errors=errors,
        )
        print(f"pipeline finished; see {output_dir}/result.json")
        # Exit 0 when a result.json was written, including honest failed/partial
        # scientific outcomes (empty input, missing text layer, etc.).
        if (Path(output_dir) / "result.json").is_file():
            return 0
        return 1
    except Exception as exc:  # noqa: BLE001
        traceback.print_exc()
        errors.append(f"{type(exc).__name__}: {exc}")
        try:
            finalize_from_draft(
                Path(output_dir),
                Path(input_dir),
                Path(work_dir),
                fallback_limits=f"pipeline raised {type(exc).__name__}: {exc}. Partial outputs were kept; no missing assertion was invented.",
                errors=errors,
            )
        except Exception:
            try:
                write_result_snapshot(
                    Path(output_dir),
                    case_guess,
                    f"pipeline raised {type(exc).__name__}: {exc}. Partial outputs were kept; no missing assertion was invented.",
                    status="failed",
                    errors=errors,
                    overwrite=True,
                )
            except Exception:
                pass
        return 1


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except SystemExit:
        raise
    except Exception:
        traceback.print_exc()
        raise SystemExit(1)
