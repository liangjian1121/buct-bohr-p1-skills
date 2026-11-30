#!/usr/bin/env python3
"""Stdlib-only crash padding for Harbor standalone evaluation.

This module imports only the Python standard library so that a contract-shaped
result.json can still be written if later Skill imports fail. It must never
raise RuntimeError. Callers should treat a written result.json as a successful
handoff even when the scientific status is failed or partial.
"""
from __future__ import annotations

import json
import sys
import traceback
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable

try:
    TZ = timezone(timedelta(hours=8), name="Asia/Shanghai")
except Exception:  # noqa: BLE001
    TZ = timezone(timedelta(hours=8))


def now_iso() -> str:
    try:
        return datetime.now(TZ).isoformat(timespec="seconds")
    except Exception:  # noqa: BLE001
        try:
            return datetime.now().isoformat(timespec="seconds")
        except Exception:  # noqa: BLE001
            return ""


def _flag_value(argv: list[str], names: tuple[str, ...], default: str) -> str:
    for i, tok in enumerate(argv):
        for name in names:
            if tok == name and i + 1 < len(argv):
                return argv[i + 1]
            prefix = name + "="
            if tok.startswith(prefix):
                return tok[len(prefix):]
    return default


def parse_dir_args(argv: list[str] | None = None) -> dict[str, str]:
    """Best-effort directory recovery that does not use argparse."""
    argv = list(sys.argv[1:] if argv is None else argv)
    input_dir = _flag_value(argv, ("--input-dir", "--input"), "/input")
    work_dir = _flag_value(argv, ("--work-dir", "--work"), "/app/work")
    output_dir = _flag_value(argv, ("--output-dir", "--output", "--out"), "/app/output")
    case = _flag_value(argv, ("--case",), "")
    if not case:
        guess = Path(input_dir) / "case.json"
        case = str(guess if guess.is_file() else Path(work_dir) / "case.json")
    if output_dir in {"", "--out"}:
        output_dir = "/app/output"
    # write_result.py uses --out for the result file itself
    out_flag = _flag_value(argv, ("--out",), "")
    if out_flag.endswith("result.json"):
        output_dir = str(Path(out_flag).parent)
    return {
        "input_dir": input_dir,
        "work_dir": work_dir,
        "output_dir": output_dir,
        "case": case,
    }


def load_json_loose(path: Path) -> Any:
    try:
        if not path.is_file():
            return {}
        raw = path.read_text(encoding="utf-8-sig", errors="replace")
        data = json.loads(raw)
        return data
    except Exception:  # noqa: BLE001
        return {}


def extract_case_id_loose(case: Any) -> str:
    if not isinstance(case, dict):
        return ""
    for key in ("case_id", "caseId"):
        val = case.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()
    return ""


def contract_shell_loose(case: Any) -> dict[str, Any]:
    if not isinstance(case, dict):
        return {}
    contract = None
    for key in ("output_contract", "expected_outputs", "required_outputs", "outputContract"):
        if key in case:
            contract = case[key]
            break
    if isinstance(contract, dict):
        return dict(contract)
    if isinstance(contract, list):
        shell: dict[str, Any] = {}
        for item in contract:
            if isinstance(item, str) and item.strip():
                shell[item.strip()] = None
            elif isinstance(item, dict) and item.get("name"):
                shell[str(item["name"])] = item.get("value", item.get("default", None))
        return shell
    return {}


def result_path(output_dir: str | Path) -> Path:
    return Path(output_dir) / "result.json"


def result_exists(output_dir: str | Path) -> bool:
    path = result_path(output_dir)
    try:
        if not path.is_file() or path.stat().st_size <= 2:
            return False
        data = json.loads(path.read_text(encoding="utf-8-sig", errors="replace"))
        return isinstance(data, dict)
    except Exception:  # noqa: BLE001
        return False


def write_json_safe(path: Path, obj: Any) -> bool:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return path.is_file()
    except Exception:  # noqa: BLE001
        return False


def write_fallback_result(
    output_dir: str | Path,
    case_path: str | Path | None = None,
    status: str = "failed",
    limits: str = "",
    errors: list[str] | None = None,
    overwrite: bool = False,
) -> bool:
    """Write a contract-shaped result.json using only stdlib helpers.

    Existing result.json is left alone unless overwrite=True, so a later crash
    does not clobber a more complete file.
    """
    out_dir = Path(output_dir)
    try:
        out_dir.mkdir(parents=True, exist_ok=True)
    except Exception:  # noqa: BLE001
        pass
    out = result_path(out_dir)
    if out.is_file() and not overwrite:
        return True
    case: Any = {}
    if case_path:
        case = load_json_loose(Path(case_path))
        if not isinstance(case, dict):
            case = {}
    result = contract_shell_loose(case)
    result.setdefault("case_id", extract_case_id_loose(case))
    result["status"] = status if status in {"success", "partial", "failed"} else "failed"
    result.setdefault("outputs", {})
    result.setdefault("sources", [])
    result.setdefault("uncertainty", [
        {"item": "pipeline", "reason": limits or "pipeline could not finish", "confidence": "uncertain"}
    ])
    result.setdefault("change_records", [{"time": now_iso(), "stage": "safe_runtime", "note": limits}])
    result.setdefault("manual_review", [])
    result.setdefault("gaps", [])
    existing_errors = list(result.get("errors") or []) if isinstance(result.get("errors"), list) else []
    result["errors"] = existing_errors + list(errors or [])
    result.setdefault("self_check", {})
    result["limits"] = limits or str(result.get("limits") or "")
    return write_json_safe(out, result)


def exit_code_for(output_dir: str | Path, code: int | None) -> int:
    """Prefer exit 0 whenever a contract result.json is already on disk."""
    if result_exists(output_dir):
        return 0
    if code is None:
        return 1
    try:
        return int(code)
    except Exception:  # noqa: BLE001
        return 1


def invoke(main_fn: Callable[[], int], *, clobber_on_failure: bool = False) -> int:
    """Run a script main() without letting unexpected exceptions escape.

    Never raises RuntimeError. SystemExit from argparse is converted into a
    return code; if result.json already exists the process still exits 0.
    """
    dirs = parse_dir_args()
    output_dir = dirs["output_dir"]
    try:
        code = main_fn()
        return exit_code_for(output_dir, 0 if code is None else code)
    except SystemExit as exc:
        raw = exc.code
        if raw is None:
            code = 0
        elif isinstance(raw, int):
            code = raw
        else:
            code = 1
        if not result_exists(output_dir) and code not in {0, None}:
            write_fallback_result(
                output_dir,
                dirs.get("case"),
                status="failed",
                limits="script exited before a final result was written; a fallback result.json was stored. No assertion was invented.",
                errors=[f"SystemExit: {raw!r}"],
                overwrite=False,
            )
        return exit_code_for(output_dir, code)
    except Exception as exc:  # noqa: BLE001
        traceback.print_exc()
        write_fallback_result(
            output_dir,
            dirs.get("case"),
            status="failed",
            limits=f"script raised {type(exc).__name__}: {exc}. A fallback result.json was stored. No assertion was invented.",
            errors=[f"{type(exc).__name__}: {exc}"],
            overwrite=clobber_on_failure,
        )
        return exit_code_for(output_dir, 1)
