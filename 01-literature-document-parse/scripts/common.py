#!/usr/bin/env python3
"""Shared helpers for the literature document-parsing Skill.

Do not invent case_id. Official output_contract fields come from runtime case.json.
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Any

TZ = timezone(timedelta(hours=8), name="Asia/Shanghai")

STATUS_OK = {"success", "partial", "failed"}


def now_iso() -> str:
    return datetime.now(TZ).isoformat(timespec="seconds")


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not text.endswith("\n"):
        text += "\n"
    path.write_text(text, encoding="utf-8")


def load_json(path: Path, optional: bool = False) -> Any:
    if not path.is_file():
        if optional:
            return {}
        raise FileNotFoundError(path)
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        if optional:
            return {}
        raise


def write_json(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def extract_contract(case: Any) -> tuple[Any, str]:
    if not isinstance(case, dict):
        return None, ""
    for key in ("output_contract", "expected_outputs", "required_outputs", "outputContract"):
        if key in case:
            return case[key], key
    return None, ""


def extract_case_id(case: Any, draft: Any = None) -> str:
    """Copy case_id from the runtime case. Never invent one."""
    for obj in (case, draft):
        if not isinstance(obj, dict):
            continue
        for key in ("case_id", "caseId"):
            val = obj.get(key)
            if isinstance(val, str) and val.strip():
                return val.strip()
    if isinstance(case, dict) and "case_id" not in case and "caseId" not in case:
        val = case.get("id")
        if isinstance(val, str) and val.strip() and val.strip().lower() not in {"case", "input"}:
            return val.strip()
    return ""


def contract_shell(contract: Any) -> dict[str, Any]:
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


def unique(seq: list[str]) -> list[str]:
    out, seen = [], set()
    for s in seq:
        s = (s or "").strip().strip("`\"'")
        if not s or s in seen:
            continue
        seen.add(s)
        out.append(s)
    return out


def normalize_space(text: str) -> str:
    return re.sub(r"[ \t]+", " ", (text or "").replace("\r\n", "\n")).strip()


def safe_relpath(path: Path, root: Path) -> str:
    try:
        return str(path.resolve().relative_to(root.resolve()))
    except (ValueError, OSError):
        return path.name


def resolve_skill_root(explicit: str = "") -> Path:
    """Prefer /app/submission, then /skills/weekly-skill, then this package."""
    candidates: list[Path] = []
    if explicit and str(explicit).strip():
        candidates.append(Path(str(explicit).strip()))
    candidates.extend([
        Path("/app/submission"),
        Path("/skills/weekly-skill"),
        Path(__file__).resolve().parent.parent,
    ])
    seen: set[Path] = set()
    for cand in candidates:
        try:
            resolved = cand.resolve()
        except OSError:
            resolved = cand
        if resolved in seen:
            continue
        seen.add(resolved)
        if (resolved / "scripts" / "run_pipeline.py").is_file() or (resolved / "SKILL.md").is_file():
            return resolved
    return Path(__file__).resolve().parent.parent
