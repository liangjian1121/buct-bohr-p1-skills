#!/usr/bin/env python3
"""Shared helpers for the literature knowledge-graph Skill.

Do not invent case_id. Official output_contract fields come from runtime case.json.
Do not invent official cases, entities, or PDF page numbers.
"""
from __future__ import annotations

import json
import re
import unicodedata
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

TZ = timezone(timedelta(hours=8), name="Asia/Shanghai")

STATUS_OK = {"success", "partial", "failed"}

ENTITY_TYPES = {
    "paper",
    "researcher",
    "material",
    "method",
    "task",
    "metric",
    "conclusion",
    "unknown",
}
RELATION_TYPES = {
    "uses",
    "compares",
    "outperforms",
    "supports",
    "contradicts",
    "reports",
    "authored_by",
    "defined_as",
    "candidate_same_as",
    "not_same_as",
}
STANCES = {"self", "cited", "unclear"}
STRENGTHS = {"direct", "weak", "cited", "unclear", "metadata"}
INSTANCE_KINDS = {"identity", "concept", "instance"}

CONCEPT_TYPES = {"material", "method", "task"}
INSTANCE_TYPES = {"metric", "conclusion"}

SKIP_COPY_NAMES = {".ds_store", "thumbs.db"}
SKIP_COPY_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv"}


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


def normalize_space(text: str) -> str:
    return re.sub(r"[ \t]+", " ", (text or "").replace("\r\n", "\n")).strip()


def normalize_text(text: str) -> str:
    text = unicodedata.normalize("NFKC", text or "")
    text = text.replace("\u00a0", " ")
    text = re.sub(r"\s+", " ", text).strip()
    return text


def normalize_key(text: str) -> str:
    text = normalize_text(text).lower()
    text = text.replace("‐", "-").replace("–", "-").replace("—", "-")
    text = re.sub(r"[^\w\s\-\+\.%μµ°]", " ", text, flags=re.UNICODE)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def short_quote(text: str, limit: int = 200) -> str:
    text = normalize_text(text)
    if len(text) <= limit:
        return text
    return text[: limit - 1].rstrip() + "…"


def quote_in_text(quote: str, text: str) -> tuple[bool, str]:
    """Return (found, mode) where mode is exact, space, casefold, or missing."""
    q = quote or ""
    t = text or ""
    if not q.strip():
        return False, "missing"
    if q in t:
        return True, "exact"
    nq, nt = normalize_text(q), normalize_text(t)
    if nq and nq in nt:
        return True, "space"
    if nq and nq.casefold() in nt.casefold():
        return True, "casefold"
    # Allow a shortened quote that drops a trailing ellipsis we added.
    nq2 = nq.rstrip("…").rstrip(".")
    if nq2 and nq2 in nt:
        return True, "space"
    return False, "missing"


def as_string_list(value: Any) -> list[str]:
    out: list[str] = []
    if value is None:
        return out
    if isinstance(value, str) and value.strip():
        return [value.strip()]
    if isinstance(value, dict):
        for key in ("name", "literal", "full_name", "fullName", "text", "value"):
            if isinstance(value.get(key), str) and value[key].strip():
                return [value[key].strip()]
        given = value.get("given") or value.get("given-names") or ""
        family = value.get("family") or value.get("surname") or ""
        name = normalize_space(f"{given} {family}")
        return [name] if name else out
    if isinstance(value, list):
        for item in value:
            out.extend(as_string_list(item))
    return unique(out)


def skill_root() -> Path:
    return Path(__file__).resolve().parent.parent


def load_schema() -> dict[str, Any]:
    path = skill_root() / "resources" / "schema.json"
    return load_json(path, optional=True) or {}
