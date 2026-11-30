#!/usr/bin/env python3
"""Merge a draft result.json with official output_contract fields from case.json.

Official fields are preserved in official order. case_id is copied from the
runtime case and is never invented. Skill extension fields are added after.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

try:
    SCRIPT_DIR = Path(__file__).resolve().parent
except (NameError, TypeError, OSError):
    SCRIPT_DIR = Path.cwd()
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

_COMMON_IMPORT_ERROR = None
try:
    from common import (  # noqa: E402
        STATUS_OK,
        contract_shell,
        extract_case_id,
        extract_contract,
        load_json,
        write_json,
    )
except Exception as _imp_exc:  # noqa: BLE001
    _COMMON_IMPORT_ERROR = _imp_exc

EXTENSION_DEFAULTS = {
    "status": "partial",
    "outputs": {},
    "sources": [],
    "uncertainty": [],
    "change_records": [],
    "manual_review": [],
    "gaps": [],
    "errors": [],
    "self_check": {},
    "limits": "",
}


def merge(case, draft) -> tuple[dict, list[str]]:
    warnings: list[str] = []
    draft = dict(draft) if isinstance(draft, dict) else {}
    contract, contract_key = extract_contract(case)
    result: dict = {}

    official = contract_shell(contract)
    for key, official_val in official.items():
        if key in draft and draft[key] is not None:
            result[key] = draft[key]
        else:
            result[key] = official_val
            if key not in draft:
                warnings.append(
                    f"official field '{key}' missing from draft; kept from {contract_key or 'output_contract'}"
                )

    for key, default in EXTENSION_DEFAULTS.items():
        if key not in result:
            result[key] = draft[key] if key in draft else default

    for key, val in draft.items():
        if key not in result:
            result[key] = val

    case_id = extract_case_id(case, draft)
    if case_id:
        result["case_id"] = case_id
    else:
        if not result.get("case_id"):
            result["case_id"] = ""
        warnings.append("case_id was not found; left empty rather than invented")

    status = result.get("status")
    if status not in STATUS_OK:
        warnings.append(
            f"status={status!r} is not one of success|partial|failed; consider correcting the draft"
        )
    if status in {"partial", "failed"} and not str(result.get("limits") or "").strip():
        warnings.append("status is partial/failed but limits is empty; record what was not finished")
    if contract is None:
        warnings.append("no output_contract in case.json; wrote Skill fields only")

    result.setdefault("contract_warnings", warnings)
    return result, warnings


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Write /app/output/result.json honoring official output_contract fields."
    )
    parser.add_argument("--case", default="", help="Path to case.json")
    parser.add_argument("--draft", default="", help="Path to a draft result JSON")
    parser.add_argument("--out", default="/app/output/result.json", help="Destination, usually /app/output/result.json")
    args = parser.parse_args()

    case_path = Path(args.case) if args.case else Path("/input/case.json")
    if not case_path.is_file():
        alt = Path("/app/work/case.json")
        if alt.is_file():
            case_path = alt
    try:
        case = load_json(case_path, optional=True) or {}
    except FileNotFoundError:
        print(f"case.json not found: {case_path}", file=sys.stderr)
        case = {}
    except json.JSONDecodeError as exc:
        print(f"case.json is not valid JSON: {exc}", file=sys.stderr)
        case = {}
    except Exception as exc:  # noqa: BLE001
        print(f"case.json could not be read: {type(exc).__name__}: {exc}", file=sys.stderr)
        case = {}
    if not isinstance(case, dict):
        case = {}

    draft = load_json(Path(args.draft), optional=True) if args.draft else {}
    if not isinstance(draft, dict):
        draft = {}
    result, warnings = merge(case, draft)
    out_path = Path(args.out)
    write_json(out_path, result)
    print(f"wrote {out_path}")
    for w in warnings:
        print("warning: " + w, file=sys.stderr)
    return 0

def safe_main() -> int:
    """Catch unexpected exceptions so they never escape as a bare runtime crash.

    Intermediate pipeline steps still return a real exit code. Only run_pipeline.py
    converts an existing result.json into process exit 0.
    """
    try:
        return int(main() or 0)
    except SystemExit as exc:
        if exc.code is None:
            return 0
        return exc.code if isinstance(exc.code, int) else 1
    except Exception:
        import traceback
        traceback.print_exc()
        return 1


if __name__ == "__main__":
    try:
        raise SystemExit(safe_main())
    except SystemExit:
        raise
    except Exception:
        import traceback
        traceback.print_exc()
        raise SystemExit(1)
