#!/usr/bin/env python3
"""Shared helpers for the literature-structured-notes Skill.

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
    return json.loads(path.read_text(encoding="utf-8"))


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


SENTENCE_SPLIT = re.compile(r"(?<=[。！？!?.;；])\s+|(?<=[.!?])\s+(?=[A-Z\"“‘])")


def split_sentences(text: str) -> list[str]:
    text = re.sub(r"\s+", " ", (text or "").strip())
    if not text:
        return []
    parts = [p.strip() for p in SENTENCE_SPLIT.split(text) if p and p.strip()]
    return parts or [text]


def normalize_space(text: str) -> str:
    return re.sub(r"[ \t]+", " ", (text or "").replace("\r\n", "\n")).strip()


NUM_UNIT_RE = re.compile(
    r"(?P<num>\d+(?:\.\d+)?)\s*"
    r"(?P<unit>wt%|vol%|%|mAh(?:\s*(?:g-1|g−1|g⁻¹|/g))?|kJ(?:\s*mol-1)?|eV|ppm|°\s*C|K|hours|hour|min|h\b|MPa|kV|mM|μM|uM|nM|\bM\b|A\s*g-1|A\s*g⁻¹|A\s*g−1)",
    re.I,
)

UNIT_ALIASES = {
    "mah g-1": "mAh_g-1",
    "mah g−1": "mAh_g-1",
    "mah g⁻¹": "mAh_g-1",
    "mah/g": "mAh_g-1",
    "° c": "°C",
    "°c": "°C",
    "wt%": "wt%",
    "vol%": "vol%",
    "%": "%",
    "kj mol-1": "kJ_mol-1",
    "a g-1": "A_g-1",
    "a g⁻¹": "A_g-1",
    "a g−1": "A_g-1",
}


def normalize_unit(unit: str) -> str:
    u = re.sub(r"\s+", " ", (unit or "").strip().lower())
    u = u.replace("−", "-").replace("⁻¹", "-1")
    return UNIT_ALIASES.get(u, u)


def extract_numbers(text: str) -> list[dict[str, str]]:
    found: list[dict[str, str]] = []
    for m in NUM_UNIT_RE.finditer(text or ""):
        found.append({
            "raw": m.group(0).strip(),
            "value": m.group("num"),
            "unit": normalize_unit(m.group("unit") or ""),
        })
    # Bare integers sometimes matter (cycle counts, n=3) — keep conservative.
    for m in re.finditer(r"\bn\s*=\s*(\d+)\b", text or "", re.I):
        found.append({"raw": m.group(0), "value": m.group(1), "unit": "n", "kind": "sample_size"})
    return found
