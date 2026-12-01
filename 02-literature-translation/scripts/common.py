#!/usr/bin/env python3
"""Shared helpers for the literature-translation Skill.

Do not invent case_id. Official output_contract fields come from runtime case.json.
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

TZ = timezone(timedelta(hours=8), name="Asia/Shanghai")
STATUS_OK = {"success", "partial", "failed"}
CJK_RE = re.compile(r"[一-鿿]")
LATIN_RE = re.compile(r"[A-Za-z]")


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
    """Load a UTF-8 JSON file. Invalid or missing files return {} when optional."""
    if not path.is_file():
        if optional:
            return {}
        raise FileNotFoundError(path)
    try:
        raw = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        if optional:
            return {}
        raise
    if not raw.strip():
        if optional:
            return {}
        raise ValueError(f"empty JSON file: {path}")
    try:
        return json.loads(raw)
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


def language_hint(text: str) -> str:
    cjk = len(CJK_RE.findall(text or ""))
    latin = len(LATIN_RE.findall(text or ""))
    if cjk >= 40 and latin >= 80:
        return "mixed"
    if cjk >= 40:
        return "zh"
    if latin >= 80:
        return "en"
    if cjk or latin:
        return "unknown"
    return "unknown"


def infer_direction(case: Any, text: str = "") -> dict[str, str]:
    """Read declared languages from the case; otherwise infer and record the assumption."""
    src = tgt = ""
    assumed = False
    if isinstance(case, dict):
        for key in ("source_language", "source_lang", "src_lang", "from_lang"):
            val = case.get(key)
            if isinstance(val, str) and val.strip():
                src = val.strip().lower()
                break
        for key in ("target_language", "target_lang", "tgt_lang", "to_lang"):
            val = case.get(key)
            if isinstance(val, str) and val.strip():
                tgt = val.strip().lower()
                break
        direction = case.get("direction") or case.get("translation_direction")
        if isinstance(direction, str) and "->" in direction.replace("→", "->"):
            left, right = direction.replace("→", "->").split("->", 1)
            src = src or left.strip().lower()
            tgt = tgt or right.strip().lower()
    hint = language_hint(text)
    if not src:
        src = hint if hint in {"en", "zh"} else ""
        assumed = True
    if not tgt:
        if src == "en":
            tgt = "zh"
            assumed = True
        elif src == "zh":
            tgt = "en"
            assumed = True
    return {
        "source_language": src,
        "target_language": tgt,
        "language_hint": hint,
        "direction_assumed": assumed,
    }


def unit_sort_key(unit_id: str) -> tuple[int, str]:
    m = re.search(r"(\d+)", unit_id or "")
    return (int(m.group(1)) if m else 10**9, unit_id or "")


def resolve_skill_root(explicit: str = "") -> Path:
    """Prefer Harbor standalone ingress path, then the weekly-skill install path.

    Standalone evaluation copies the Skill to /app/submission. The statement also
    says the evaluator may install it under /skills/weekly-skill. Do not assume
    only one of these exists.
    """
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
