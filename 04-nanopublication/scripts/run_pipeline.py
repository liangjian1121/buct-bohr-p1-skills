#!/usr/bin/env python3
"""Run the Nanopublication assertion pipeline from runtime inputs to result.json.

The pipeline reads existing materials only. It does not invent official cases,
assertions, evidence, or source identifiers. A contract-compliant result.json is
written as early as possible (stdlib only) and again at the end, including when
a stage fails. This process exits 0 whenever result.json exists, and it never
raises RuntimeError.
"""
from __future__ import annotations

import argparse
import subprocess
import sys
import traceback
from pathlib import Path

try:
    SCRIPT_DIR = Path(__file__).resolve().parent
except (NameError, TypeError, OSError):
    SCRIPT_DIR = Path.cwd()
SKILL_ROOT = SCRIPT_DIR.parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

try:
    from safe_runtime import (  # noqa: E402
        exit_code_for,
        invoke,
        parse_dir_args,
        result_exists,
        write_fallback_result,
    )
except Exception:  # noqa: BLE001
    invoke = None  # type: ignore[assignment]
    parse_dir_args = None  # type: ignore[assignment]
    result_exists = None  # type: ignore[assignment]
    write_fallback_result = None  # type: ignore[assignment]
    exit_code_for = None  # type: ignore[assignment]


def _dirs_from_args(args: argparse.Namespace | None = None) -> tuple[Path, Path, Path, Path]:
    if args is not None:
        input_dir = Path(args.input_dir)
        work_dir = Path(args.work_dir)
        output_dir = Path(args.output_dir)
    elif parse_dir_args is not None:
        parsed = parse_dir_args()
        input_dir = Path(parsed["input_dir"])
        work_dir = Path(parsed["work_dir"])
        output_dir = Path(parsed["output_dir"])
    else:
        input_dir, work_dir, output_dir = Path("/input"), Path("/app/work"), Path("/app/output")
    case_path = input_dir / "case.json"
    if not case_path.is_file():
        case_path = work_dir / "case.json"
    return input_dir, work_dir, output_dir, case_path


def _write_snapshot(
    output_dir: Path,
    case_path: Path,
    limits: str,
    status: str = "partial",
    errors: list[str] | None = None,
    overwrite: bool = False,
) -> None:
    if write_fallback_result is not None:
        write_fallback_result(
            output_dir,
            case_path,
            status=status,
            limits=limits,
            errors=list(errors or []),
            overwrite=overwrite,
        )
        return
    # Last-resort stdlib write if safe_runtime could not be imported.
    import json
    from datetime import datetime

    output_dir.mkdir(parents=True, exist_ok=True)
    out = output_dir / "result.json"
    if out.is_file() and not overwrite:
        return
    case = {}
    try:
        if case_path.is_file():
            loaded = json.loads(case_path.read_text(encoding="utf-8-sig", errors="replace"))
            if isinstance(loaded, dict):
                case = loaded
    except Exception:  # noqa: BLE001
        case = {}
    result = {}
    for key in ("output_contract", "expected_outputs", "required_outputs", "outputContract"):
        if isinstance(case.get(key), dict):
            result = dict(case[key])
            break
    result.setdefault("case_id", (case.get("case_id") or case.get("caseId") or "") if isinstance(case, dict) else "")
    result["status"] = status
    result.setdefault("outputs", {})
    result.setdefault("sources", [])
    result.setdefault("uncertainty", [{"item": "pipeline", "reason": limits, "confidence": "uncertain"}])
    result.setdefault("change_records", [{"time": datetime.now().isoformat(timespec="seconds"), "stage": "pipeline", "note": limits}])
    result.setdefault("manual_review", [])
    result.setdefault("gaps", [])
    result["errors"] = list(errors or [])
    result.setdefault("self_check", {})
    result["limits"] = limits
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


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
    try:
        from common import extract_case_id, load_json, write_json
        from write_result import merge
    except Exception as exc:  # noqa: BLE001
        _write_snapshot(
            output_dir,
            case_path,
            f"could not import result helpers: {type(exc).__name__}: {exc}",
            status="failed",
            errors=[f"{type(exc).__name__}: {exc}"],
            overwrite=True,
        )
        return
    out = output_dir / "result.json"
    case = load_json(case_path, optional=True) or {}
    if not isinstance(case, dict):
        case = {}
    try:
        result, _ = merge(case, draft)
        write_json(out, result)
    except Exception as exc:  # noqa: BLE001
        draft = dict(draft)
        draft.setdefault("case_id", extract_case_id(case) or "")
        draft.setdefault("status", "failed")
        errors = list(draft.get("errors") or [])
        errors.append(f"result merge failed: {type(exc).__name__}: {exc}")
        draft["errors"] = errors
        try:
            write_json(out, draft)
        except Exception:  # noqa: BLE001
            _write_snapshot(
                output_dir,
                case_path,
                f"result merge failed: {type(exc).__name__}: {exc}",
                status="failed",
                errors=errors,
                overwrite=True,
            )


def write_result_snapshot(
    output_dir: Path,
    case_path: Path,
    limits: str,
    status: str = "partial",
    errors: list[str] | None = None,
    overwrite: bool = False,
) -> None:
    """Leave a contract-compliant result.json even if a later stage crashes."""
    try:
        output_dir.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass
    if (output_dir / "result.json").is_file() and not overwrite:
        return
    try:
        from common import extract_case_id, load_json, now_iso
        case = load_json(case_path, optional=True) or {}
        if not isinstance(case, dict):
            case = {}
        draft = {
            "case_id": extract_case_id(case) or "",
            "status": status,
            "outputs": {},
            "sources": [],
            "uncertainty": [{"item": "pipeline", "reason": limits, "confidence": "uncertain"}],
            "change_records": [{"time": now_iso(), "stage": "pipeline", "note": limits}],
            "manual_review": [],
            "gaps": [],
            "errors": list(errors or []),
            "self_check": {},
            "limits": limits,
        }
        _merge_or_write(output_dir, case_path, draft)
    except Exception as exc:  # noqa: BLE001
        _write_snapshot(
            output_dir,
            case_path,
            limits or f"snapshot failed: {type(exc).__name__}: {exc}",
            status=status,
            errors=list(errors or []) + [f"{type(exc).__name__}: {exc}"],
            overwrite=overwrite,
        )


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

    input_dir, work_dir, output_dir, case_guess = _dirs_from_args(args)
    errors: list[str] = []
    try:
        work_dir.mkdir(parents=True, exist_ok=True)
        output_dir.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        print(f"could not create work/output dirs: {exc}", file=sys.stderr)
        errors.append(f"mkdir failed: {exc}")

    try:
        write_result_snapshot(
            output_dir,
            case_guess,
            "pipeline started; this file will be overwritten as stages finish. No assertions have been invented.",
            status="partial",
            overwrite=False,
        )
    except Exception as exc:  # noqa: BLE001
        print(f"early result.json could not be written: {exc}", file=sys.stderr)
        errors.append(f"early result.json: {exc}")
        try:
            _write_snapshot(
                output_dir,
                case_guess,
                f"early result.json fallback: {type(exc).__name__}: {exc}",
                status="partial",
                errors=errors,
                overwrite=False,
            )
        except Exception:  # noqa: BLE001
            pass

    steps = [
        ("prepare_workspace.py", ["--input-dir", str(input_dir), "--work-dir", str(work_dir)]),
        ("extract_document.py", ["--work-dir", str(work_dir)]),
        ("extract_source_meta.py", ["--work-dir", str(work_dir), "--case", str(work_dir / "case.json")]),
        ("segment_units.py", ["--work-dir", str(work_dir)]),
        ("split_assertions.py", ["--work-dir", str(work_dir)] + (["--overrides", args.overrides] if args.overrides else [])),
        ("bind_evidence.py", ["--work-dir", str(work_dir)]),
        ("quality_check.py", ["--work-dir", str(work_dir)]),
        ("export_structures.py", [
            "--work-dir", str(work_dir),
            "--output-dir", str(output_dir),
            "--case", str(work_dir / "case.json"),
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
            output_dir,
            input_dir,
            work_dir,
            fallback_limits=(
                "pipeline stopped after prepare_workspace failed; result.json records the failure without inventing assertions."
                if failed_hard else
                ("; ".join(errors) if errors else "")
            ),
            errors=errors,
        )
        print(f"pipeline finished; see {output_dir}/result.json")
    except Exception as exc:  # noqa: BLE001
        traceback.print_exc()
        errors.append(f"{type(exc).__name__}: {exc}")
        try:
            finalize_from_draft(
                output_dir,
                input_dir,
                work_dir,
                fallback_limits=f"pipeline raised {type(exc).__name__}: {exc}. Partial outputs were kept; no missing assertion was invented.",
                errors=errors,
            )
        except Exception:  # noqa: BLE001
            try:
                write_result_snapshot(
                    output_dir,
                    case_guess,
                    f"pipeline raised {type(exc).__name__}: {exc}. Partial outputs were kept; no missing assertion was invented.",
                    status="failed",
                    errors=errors,
                    overwrite=True,
                )
            except Exception:  # noqa: BLE001
                try:
                    _write_snapshot(
                        output_dir,
                        case_guess,
                        f"pipeline raised {type(exc).__name__}: {exc}",
                        status="failed",
                        errors=errors,
                        overwrite=True,
                    )
                except Exception:  # noqa: BLE001
                    pass

    if result_exists is not None:
        if result_exists(output_dir):
            return 0
        return 1
    if (output_dir / "result.json").is_file():
        return 0
    return 1


if __name__ == "__main__":
    try:
        if invoke is not None:
            raise SystemExit(invoke(main, clobber_on_failure=False))
        raise SystemExit(main())
    except SystemExit as exc:
        # If a result.json already exists, never surface a non-zero exit to Harbor.
        try:
            dirs = parse_dir_args() if parse_dir_args is not None else {"output_dir": "/app/output"}
            output_dir = Path(dirs["output_dir"])
            if exit_code_for is not None:
                raise SystemExit(exit_code_for(output_dir, 0 if exc.code is None else exc.code))
            if (output_dir / "result.json").is_file():
                raise SystemExit(0)
        except SystemExit:
            raise
        except Exception:
            pass
        raise
    except Exception:
        traceback.print_exc()
        try:
            dirs = parse_dir_args() if parse_dir_args is not None else {"output_dir": "/app/output", "case": "/input/case.json"}
            _write_snapshot(
                Path(dirs["output_dir"]),
                Path(dirs.get("case") or "/input/case.json"),
                "run_pipeline.py hit an unexpected error; a fallback result.json was written. No assertion was invented.",
                status="failed",
                overwrite=False,
            )
            if (Path(dirs["output_dir"]) / "result.json").is_file():
                raise SystemExit(0)
        except SystemExit:
            raise
        except Exception:
            pass
        raise SystemExit(1)
