#!/usr/bin/env python3
"""Shared helpers for the Nanopublication assertion-binding Skill.

Do not invent case_id. Official output_contract fields come from runtime case.json.
Do not invent assertions, evidence spans, or source metadata that are not in the inputs.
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
NUMBER_RE = re.compile(
    r"(?<![A-Za-z])\d+(?:\.\d+)?(?:\s*[%‰])?|"
    r"n\s*=\s*\d+|pH\s*\d+(?:\.\d+)?|"
    r"\d+\s*°C|\d+\s*μM|\d+\s*min",
    re.I,
)

# Condition / scope cues copied from the source wording when present.
CONDITION_CUES = (
    "at ", "under ", "in a ", "in the ", "in vitro", "in-vitro", "in vivo",
    "in-vivo", "with n", "n =", "n=", "after ", "before ", "during ",
    "for ", "using ", "at pH", "ph ", "°c", "μm", "μg", "mg/kg",
    "patients", "mice", "rat", "cell", "assay", "condition",
    "在", "条件下", "体外", "体内", "剂量",
)


def now_iso() -> str:
    return datetime.now(TZ).isoformat(timespec="seconds")


def read_text(path: Path) -> str:
    data = path.read_bytes()
    for enc in ("utf-8-sig", "utf-8", "gb18030", "latin-1"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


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
    raw = path.read_text(encoding="utf-8-sig", errors="replace")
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


def collapse_ws(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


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


def skill_root() -> Path:
    return Path(__file__).resolve().parent.parent


def load_relation_vocab() -> list[dict[str, Any]]:
    path = skill_root() / "resources" / "relation_vocabulary.json"
    data = load_json(path)
    return list(data.get("relations") or [])


def extract_numbers(text: str) -> list[str]:
    return unique([m.group(0).strip() for m in NUMBER_RE.finditer(text or "")])


def find_span(haystack: str, needle: str) -> tuple[int, int] | None:
    """Return the first (start, end) of needle in haystack.

    Prefer an exact character match. Fall back to case-insensitive or
    whitespace-flexible matches, but always return a slice of haystack
    so the evidence text stays an original excerpt.
    """
    if not haystack or not needle:
        return None
    idx = haystack.find(needle)
    if idx >= 0:
        return idx, idx + len(needle)
    idx = haystack.lower().find(needle.lower())
    if idx >= 0:
        return idx, idx + len(needle)
    compact_h = collapse_ws(haystack)
    compact_n = collapse_ws(needle)
    loc = compact_h.lower().find(compact_n.lower()) if compact_n else -1
    if loc >= 0:
        return _map_compact_span(haystack, compact_h, loc, len(compact_n))
    return None


def _map_compact_span(original: str, compact: str, cstart: int, clen: int) -> tuple[int, int] | None:
    # Build mapping from compact index to original index.
    mapping = []
    for i, ch in enumerate(original):
        if ch.isspace():
            if mapping and original[mapping[-1]].isspace():
                continue
            mapping.append(i)
        else:
            mapping.append(i)
    if len(mapping) != len(compact):
        # Fallback: search a shortened regex
        pattern = r"\s+".join(re.escape(tok) for tok in compact[cstart:cstart + clen].split())
        m = re.search(pattern, original)
        if m:
            return m.start(), m.end()
        return None
    start = mapping[cstart]
    end = mapping[cstart + clen - 1] + 1
    return start, end


def first_present(*values: Any) -> str:
    for val in values:
        if isinstance(val, str) and val.strip():
            return val.strip()
        if isinstance(val, (int, float)) and not isinstance(val, bool):
            return str(val)
        if isinstance(val, list) and val:
            parts = [str(x).strip() for x in val if str(x).strip()]
            if parts:
                return "; ".join(parts)
    return ""


def ttl_escape(text: str) -> str:
    return (
        (text or "")
        .replace("\\", "\\\\")
        .replace("\"", "\\\"")
        .replace("\r", " ")
        .replace("\n", "\\n")
    )


def local_uri_token(text: str) -> str:
    token = re.sub(r"[^A-Za-z0-9._-]+", "-", (text or "").strip())
    token = token.strip("-") or "item"
    return token[:80]
