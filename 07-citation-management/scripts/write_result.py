#!/usr/bin/env python3
"""Merge a draft result.json with official output_contract fields from case.json.

Never invent a case_id. Official contract fields are kept even when the draft
omits them; Skill extension fields are added afterwards.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any


EXTENSION_DEFAULTS: dict[str, Any] = {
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


def load_json(path: Path, optional: bool = False) -> Any:
    if not path.is_file():
        if optional:
            return {}
        raise FileNotFoundError(path)
    return json.loads(path.read_text(encoding="utf-8"))


def extract_contract(case: Any) -> tuple[Any, str]:
    if not isinstance(case, dict):
        return None, ""
    for key in ("output_contract", "expected_outputs", "required_outputs", "outputContract"):
        if key in case:
            return case[key], key
    return None, ""


def extract_case_id(case: Any, draft: Any) -> str:
    for obj in (case, draft):
        if not isinstance(obj, dict):
            continue
        for key in ("case_id", "id", "caseId"):
            val = obj.get(key)
            if isinstance(val, str) and val.strip() and key != "id":
                return val.strip()
        # 'id' on the official case object is allowed if it looks like a case id
        val = obj.get("case_id")
        if isinstance(val, str) and val.strip():
            return val.strip()
    if isinstance(case, dict) and isinstance(case.get("id"), str) and case["id"].strip():
        # Only use case.id when case_id itself is absent.
        if "case_id" not in case:
            return case["id"].strip()
    return ""


def contract_shell(contract: Any) -> dict[str, Any]:
    """Preserve official fields with empty placeholders when the draft has no value."""
    if isinstance(contract, dict):
        return dict(contract)
    if isinstance(contract, list):
        shell: dict[str, Any] = {}
        for item in contract:
            if isinstance(item, str) and item.strip():
                shell[item.strip()] = None
            elif isinstance(item, dict) and "name" in item:
                shell[str(item["name"])] = item.get("value", item.get("default", None))
        return shell
    return {}


def merge(case: Any, draft: Any) -> tuple[dict[str, Any], list[str]]:
    warnings: list[str] = []
    draft = dict(draft) if isinstance(draft, dict) else {}
    contract, contract_key = extract_contract(case)
    result: dict[str, Any] = {}

    official = contract_shell(contract)
    # Official keys first, in official order.
    for key, official_val in official.items():
        if key in draft and draft[key] is not None:
            result[key] = draft[key]
        else:
            result[key] = official_val
            if key not in draft:
                warnings.append(f"official field '{key}' missing from draft; kept from {contract_key or 'output_contract'}")

    # Required Harbor fields and Skill extensions, without dropping official keys.
    for key, default in EXTENSION_DEFAULTS.items():
        if key not in result:
            result[key] = draft[key] if key in draft else default

    # Remaining draft keys (except a fabricated case_id handled below).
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
    if status not in {"success", "partial", "failed"}:
        warnings.append(f"status={status!r} is not one of success|partial|failed; consider correcting the draft")

    if status in {"partial", "failed"} and not str(result.get("limits") or "").strip():
        warnings.append("status is partial/failed but limits is empty; record what was not finished")

    if contract is None:
        warnings.append("no output_contract in case.json; wrote Skill fields only")

    result.setdefault("contract_warnings", warnings)
    return result, warnings


def main() -> int:
    parser = argparse.ArgumentParser(description="Write /app/output/result.json honoring official output_contract fields.")
    parser.add_argument("--case", required=True, help="Path to case.json")
    parser.add_argument("--draft", default="", help="Path to a draft result JSON written by the agent")
    parser.add_argument("--out", required=True, help="Destination result.json, usually /app/output/result.json")
    args = parser.parse_args()

    case_path = Path(args.case)
    try:
        case = load_json(case_path)
    except FileNotFoundError:
        print(f"case.json not found: {case_path}", file=sys.stderr)
        case = {}
    except json.JSONDecodeError as exc:
        print(f"case.json is not valid JSON: {exc}", file=sys.stderr)
        case = {}

    draft_path = Path(args.draft) if args.draft else None
    draft = load_json(draft_path, optional=True) if draft_path else {}

    result, warnings = merge(case, draft)
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {out_path}")
    for w in warnings:
        print("warning: " + w, file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
