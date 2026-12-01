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
    r"(?<![A-Za-z])\d+(?:\.\d+)?(?:\s*[%％‰])?|"
    r"n\s*=\s*\d+|pH\s*\d+(?:\.\d+)?|"
    r"\d+\s*(?:°|˚)?C|\d+\s*(?:μ|µ|u)M|\d+\s*(?:mM|nM|pM)|"
    r"\d+(?:\.\d+)?\s*(?:min|h|hr|hours?|weeks?|days?)|"
    r"\d+(?:\.\d+)?\s*(?:mg/kg|μg/kg|µg/kg|ng/mL|μg/mL|µg/mL)",
    re.I,
)

# Condition / scope cues copied from the source wording when present.
CONDITION_CUES = (
    "at ", "under ", "in a ", "in the ", "in vitro", "in-vitro", "in vivo",
    "in-vivo", "with n", "n =", "n=", "after ", "before ", "during ",
    "for ", "using ", "at pH", "ph ", "°c", "μm", "μg", "mg/kg",
    "patients", "mice", "rat", "cell", "assay", "condition",
    "在", "条件下", "体外", "体内", "剂量", "浓度", "培养",
)

# Character-level normalizations used only for matching. Evidence spans always
# remain slices of the original source text.
_CHAR_REPLACEMENTS = (
    ("℃", "°C"),
    ("µ", "μ"),
    ("％", "%"),
    (" ", " "),
    (" ", " "),
    ("　", " "),
    ("–", "-"),
    ("—", "-"),
    ("−", "-"),
    ("˚", "°"),
    ("．", "."),
)
ABBREV_WORD_RE = re.compile(
    r"(?i)\b(?:fig|figs|tab|tabs|eq|eqs|ref|refs|dr|prof|vs|al|no|vol|pp|"
    r"approx|dept|univ|inc|ltd|mr|ms|mrs|jr|sr|st|nd|rd|th)$"
)
LATIN_ABBREV_RE = re.compile(r"(?i)\b(?:i\.e|e\.g|cf|et al)$")
NEW_SENTENCE_RE = re.compile(
    r"^(?:The|This|These|Those|A|An|No|Not|In|On|At|After|Before|During|"
    r"Under|When|If|For|With|Without|Using|Figure|Fig|Table|Results?|"
    r"However|Moreover|Furthermore|Therefore|Thus|Hence|Additionally|"
    r"Cellular|Animal|Selectivity|Residual|Purified|Compound|Enzyme|"
    r"Previous|Authors?|Data|Formal)\b"
)
CJK_PRED_RE = re.compile(
    r"(抑制|降低|升高|增加|减少|显示|表明|提示|证明|报道|观察|测定|导致|"
    r"参与|具有|不是|未能|没有|未报道|未抑制|未计算|未进行|保持|保留|证实)"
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


def normalize_for_match(text: str) -> tuple[str, list[int]]:
    """Return a match-normalized string and a map from each norm index to original index."""
    out_chars: list[str] = []
    index_map: list[int] = []
    i = 0
    raw = text or ""
    while i < len(raw):
        replaced = False
        # Micro-unit spelling uM / uM already handled after char replacements via regex below.
        for src, dst in _CHAR_REPLACEMENTS:
            if raw.startswith(src, i):
                for j, ch in enumerate(dst):
                    out_chars.append(ch)
                    index_map.append(i if j == 0 else i + min(j, len(src) - 1))
                i += len(src)
                replaced = True
                break
        if replaced:
            continue
        out_chars.append(raw[i])
        index_map.append(i)
        i += 1
    norm = "".join(out_chars)
    # Map ASCII uM to μM for unit matching without touching words like "maximum".
    def _um_fix(s: str, mapping: list[int]) -> tuple[str, list[int]]:
        chars = list(s)
        new_s: list[str] = []
        new_m: list[int] = []
        k = 0
        while k < len(chars):
            if chars[k] in {"u", "U"} and k + 1 < len(chars) and chars[k + 1] in {"M", "m"}:
                prev = chars[k - 1] if k else " "
                if not prev.isalpha():
                    new_s.append("μ")
                    new_m.append(mapping[k])
                    new_s.append("M")
                    new_m.append(mapping[k + 1])
                    k += 2
                    continue
            new_s.append(chars[k])
            new_m.append(mapping[k])
            k += 1
        return "".join(new_s), new_m
    norm, index_map = _um_fix(norm, index_map)
    return norm, index_map


def _span_from_norm(index_map: list[int], start: int, length: int, original_len: int) -> tuple[int, int] | None:
    if start < 0 or length <= 0 or start >= len(index_map):
        return None
    end_idx = start + length - 1
    if end_idx >= len(index_map):
        return None
    a = index_map[start]
    b = index_map[end_idx] + 1
    if a < 0 or b > original_len or a >= b:
        return None
    return a, b


def find_span(haystack: str, needle: str) -> tuple[int, int] | None:
    """Return the first (start, end) of needle in haystack.

    Prefer an exact character match. Fall back to case-insensitive,
    whitespace-flexible, or punctuation/micro-unit-normalized matches,
    but always return a slice of haystack so the evidence text stays an
    original excerpt.
    """
    if not haystack or not needle:
        return None
    idx = haystack.find(needle)
    if idx >= 0:
        return idx, idx + len(needle)
    idx = haystack.lower().find(needle.lower())
    if idx >= 0:
        # Needle length may differ in case-only matches but characters align 1:1.
        return idx, idx + len(needle)
    compact_h = collapse_ws(haystack)
    compact_n = collapse_ws(needle)
    loc = compact_h.lower().find(compact_n.lower()) if compact_n else -1
    if loc >= 0:
        found = _map_compact_span(haystack, compact_h, loc, len(compact_n))
        if found:
            return found
    hay_n, hay_map = normalize_for_match(haystack)
    nee_n, _ = normalize_for_match(needle)
    if nee_n:
        loc = hay_n.find(nee_n)
        if loc < 0:
            loc = hay_n.lower().find(nee_n.lower())
        if loc >= 0:
            found = _span_from_norm(hay_map, loc, len(nee_n), len(haystack))
            if found:
                return found
        compact_h2 = collapse_ws(hay_n)
        compact_n2 = collapse_ws(nee_n)
        loc = compact_h2.lower().find(compact_n2.lower()) if compact_n2 else -1
        if loc >= 0:
            # Map compact normalized span back through hay_n to original.
            found_n = _map_compact_span(hay_n, compact_h2, loc, len(compact_n2))
            if found_n:
                a, b = found_n
                return _span_from_norm(hay_map, a, b - a, len(haystack))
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



def numbers_match(num_a: str, haystack: str) -> bool:
    """True if a recorded number/unit appears in haystack, allowing μ/µ/u and %/％ variants."""
    if not num_a:
        return False
    if collapse_ws(num_a).lower() in collapse_ws(haystack).lower() or num_a in haystack:
        return True
    na, _ = normalize_for_match(num_a)
    hb, _ = normalize_for_match(haystack)
    return collapse_ws(na).lower() in collapse_ws(hb).lower()


def content_tokens(text: str) -> list[str]:
    stop = {
        "the", "a", "an", "of", "and", "or", "each", "this", "that", "these", "those",
        "for", "to", "in", "on", "by", "with", "from", "is", "are", "was", "were",
        "be", "as", "at", "its", "their", "than", "into",
        "的", "了", "与", "及", "和", "或", "在", "中", "对",
    }
    tokens = re.findall(r"[A-Za-z][A-Za-z0-9\-]+|[一-鿿]{1,8}", text or "")
    return [tok for tok in tokens if tok.lower() not in stop and len(tok) > 1]


def looks_like_clause(text: str) -> bool:
    t = (text or "").strip()
    if not t:
        return False
    words = t.split()
    if len(words) < 3 and not CJK_PRED_RE.search(t) and not re.search(r"[一-鿿]{4,}", t):
        return False
    if CJK_PRED_RE.search(t):
        return True
    if re.search(
        r"\b(is|are|was|were|be|been|being|have|has|had|do|does|did|"
        r"inhibit(?:s|ed|ing)?|reduce(?:s|d)?|increase(?:s|d)?|retain(?:s|ed)?|"
        r"show(?:s|ed|n)?|suggest(?:s|ed)?|indicate(?:s|d)?|report(?:s|ed)?|"
        r"associat(?:e|ed|es|ing)|participat(?:e|es|ed)|measur(?:e|ed|es)|"
        r"incubate[ds]?|perform(?:ed|s)?|observe[ds]?|calculate[ds]?|"
        r"establish(?:es|ed)?|remain(?:s|ed)|can|may|might|state[sd]?|"
        r"required|unclear|not)\b",
        t,
        re.I,
    ):
        return True
    return bool(re.search(r"[一-鿿]{6,}", t) and re.search(r"[。！？；，]", t + "。"))


def is_abbrev_ending(text: str, next_chunk: str | None) -> bool:
    """Return True if a trailing period should not start a new sentence."""
    t = (text or "").rstrip()
    if not t.endswith("."):
        return False
    last = t.split()[-1] if t.split() else t
    core = last[:-1]
    core_stripped = core.replace(".", "")
    if LATIN_ABBREV_RE.search(core) or ABBREV_WORD_RE.fullmatch(core_stripped):
        # "No." as abbreviation vs "No increase..." handled by next_chunk.
        nxt = (next_chunk or "").lstrip()
        if core_stripped.lower() == "no" and nxt and NEW_SENTENCE_RE.match(nxt):
            return False
        return True
    if re.fullmatch(r"[A-Z]\.", last) or re.fullmatch(r"[A-Z]\.[A-Z]\.", last):
        nxt = (next_chunk or "").lstrip()
        if not nxt:
            return True
        # "enzyme Y. The authors" / "enzyme Y. A formal IC50" start new sentences.
        # "A. Example" should stay together as an initial plus surname.
        if NEW_SENTENCE_RE.match(nxt):
            return False
        return True
    return False


def split_sentences(text: str) -> list[str]:
    """Split a paragraph into sentences, without treating 'enzyme Y.' as an abbreviation."""
    text = normalize_space(text)
    if not text:
        return []
    raw_parts = re.split(r"(?<=[。！？；])|(?<=[.!?])\s+", text)
    raw_parts = [p.strip() for p in raw_parts if p and p.strip()]
    if not raw_parts:
        return []
    merged: list[str] = []
    buf = raw_parts[0]
    for nxt in raw_parts[1:]:
        if is_abbrev_ending(buf, nxt):
            buf = buf + " " + nxt
        else:
            merged.append(buf.strip())
            buf = nxt
    if buf.strip():
        merged.append(buf.strip())
    return [p for p in merged if p]
