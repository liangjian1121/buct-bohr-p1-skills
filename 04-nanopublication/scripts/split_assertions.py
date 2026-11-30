#!/usr/bin/env python3
"""Propose atomic scientific assertions from segmented units.

Candidates stay as close as possible to source wording. The script never adds
numbers, subjects, or conclusions that are not already in the unit text.
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path
from typing import Any

try:
    SCRIPT_DIR = Path(__file__).resolve().parent
except (NameError, TypeError, OSError):
    SCRIPT_DIR = Path.cwd()
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

_COMMON_IMPORT_ERROR = None
try:
    from common import load_json, load_relation_vocab, normalize_space, unique, write_json  # noqa: E402
except Exception as _imp_exc:  # noqa: BLE001
    _COMMON_IMPORT_ERROR = _imp_exc

PREFIX_RE = re.compile(
    r"^(?P<prefix>(?:In|Under|After|Before|During|Following|When|If|For|With|Without|"
    r"Using|At|Among|Within|On|From|By|Afterward|"
    r"在[^，。]{1,40}(?:中|下|时|内)|当[^，。]{1,40}时)\s+.{0,80}?,)\s+",
    re.I,
)
COORD_SPLIT_RE = re.compile(
    r"(?:,\s+and\s+|; ?and\s+|\s+but\s+|\s*,\s+but\s+|\s+whereas\s+|"
    r"\s*,\s+whereas\s+|\s+however,\s+|\s+although\s+|"
    r"\s+；\s*|\s+，但\s+|\s+，而\s+|\s+，同时\s+)",
    re.I,
)
COORD_NP_RE = re.compile(
    r"\b(?:between|among|of|with|without|versus|vs\.?|and\/or)\s+$",
    re.I,
)
VERB_RE = re.compile(
    r"\b(is|are|was|were|be|been|being|have|has|had|do|does|did|"
    r"inhibit(?:s|ed|ing)?|reduce(?:s|d)?|increase(?:s|d)?|retain(?:s|ed)?|"
    r"show(?:s|ed|n)?|suggest(?:s|ed)?|indicate(?:s|d)?|report(?:s|ed)?|"
    r"associat(?:e|ed|es|ing)|participat(?:e|es|ed)|measur(?:e|ed|es)|"
    r"incubate[ds]?|perform(?:ed|s)?|observe[ds]?|calculate[ds]?|"
    r"establish(?:es|ed)?|remain(?:s|ed)|can|may|might|state[sd]?|"
    r"required|unclear|not)\b",
    re.I,
)
METADATA_RE = re.compile(
    r"^(title|authors?|year|journal|doi|pmid|pmcid|version|arxiv|this file is)\s*:",
    re.I,
)
BANNER_RE = re.compile(r"UNOFFICIAL EXAMPLE|EXAMPLE ONLY|not an official contest case", re.I)
HEDGE_RE = re.compile(r"\b(may|might|suggest(?:s|ed)?|appear(?:s|ed)?|possible|indicate(?:s|d)?|can)\b", re.I)
NEG_RE = re.compile(
    r"\b(did not|do not|does not|was not|were not|not reported|not calculated|"
    r"not performed|not examined|not established|no increase|no significant|"
    r"never|neither|cannot|can't|未|不|没有|并非)\b",
    re.I,
)
COMPLEMENT_RE = re.compile(
    r"^(?P<head>.{8,160}?\b(?:do not establish|does not establish|did not establish|"
    r"cannot show|do not show)\s+that\s+)(?P<sub>.+?)\s+"
    r"(?P<verb>is|are|was|were)\s+(?P<a>[^,]+),\s*(?P<b>[^,]+),?\s*or\s+(?P<c>.+)$",
    re.I,
)


def likely_clause(text: str) -> bool:
    t = (text or "").strip()
    if len(t.split()) < 3 and not re.search(r"[一-鿿]{4,}", t):
        return False
    return bool(VERB_RE.search(t))


def leading_prefix(text: str) -> tuple[str, str]:
    m = PREFIX_RE.match(text or "")
    if not m:
        return "", text
    prefix = m.group("prefix").strip()
    rest = (text[m.end():] or "").strip()
    if not rest or len(prefix) > 120:
        return "", text
    return prefix, rest


def capfirst(text: str) -> str:
    if not text:
        return text
    return text[0].upper() + text[1:] if text[0].islower() else text


def ensure_period(text: str) -> str:
    t = normalize_space(text)
    if not t:
        return t
    if t.endswith((".", "!", "?", "。", "！", "？")):
        return t
    return t + "."


def join_prefix(prefix: str, body: str) -> str:
    body = capfirst(body.strip().lstrip(",; "))
    if not prefix:
        return ensure_period(body)
    prefix = prefix.rstrip()
    if not prefix.endswith(","):
        prefix = prefix + ","
    return ensure_period(prefix + " " + body)


def split_coordinated(text: str) -> list[str]:
    prefix, rest = leading_prefix(text)
    work = rest or text
    parts: list[str] = []
    last = 0
    for m in COORD_SPLIT_RE.finditer(work):
        left = work[last:m.start()].strip()
        # Do not split 'between A and B' or list-like NP conjunctions without a comma clause.
        left_context = work[max(0, m.start() - 24):m.start()]
        if COORD_NP_RE.search(left_context):
            continue
        right_preview = work[m.end():].strip()
        # Need both sides to look like clauses to split.
        tentative_left = (work[0:m.start()].strip() if last == 0 else left)
        if last != 0:
            tentative_left = left
        else:
            tentative_left = work[:m.start()].strip()
        if likely_clause(tentative_left) and likely_clause(right_preview):
            if tentative_left:
                # When last!=0, left is only the current segment.
                if last == 0:
                    parts.append(tentative_left)
                else:
                    parts.append(left)
                last = m.end()
    tail = work[last:].strip()
    if tail:
        parts.append(tail)
    if len(parts) <= 1:
        return [ensure_period(text)]
    # If we accumulated poorly, fall back.
    rebuilt = [join_prefix(prefix, p) if prefix else ensure_period(capfirst(p)) for p in parts if p]
    return rebuilt or [ensure_period(text)]


def split_complements(text: str) -> list[str] | None:
    m = COMPLEMENT_RE.match(text.strip().rstrip("."))
    if not m:
        return None
    head, sub, verb, a, b, c = (
        m.group("head"), m.group("sub"), m.group("verb"),
        m.group("a").strip(), m.group("b").strip(), m.group("c").strip(" ."),
    )
    # Keep a shared trailing scope such as "in humans" on the last item, copy to earlier if present.
    scope = ""
    sm = re.search(r"\s+(in [a-z].+)$", c, re.I)
    if sm and not re.search(r"\bin\b", a):
        scope = sm.group(1)
        c_core = c[: sm.start()].strip()
    else:
        c_core = c
    out = []
    for item in (a, b, c_core):
        chunk = f"{head}{sub} {verb} {item}{(' ' + scope) if scope else ''}."
        out.append(normalize_space(chunk))
    return out


def guess_relation(text: str, vocab: list[dict[str, Any]]) -> tuple[str, bool]:
    low = text.lower()
    # Prefer more specific / longer cues first.
    scored: list[tuple[int, int, str]] = []
    for i, rel in enumerate(vocab):
        rid = rel.get("id") or "reports"
        for cue in rel.get("cues") or []:
            cue_l = cue.lower()
            if cue_l and cue_l in low:
                scored.append((len(cue_l), -i, rid))
                break
    if not scored:
        return "reports", True
    scored.sort(reverse=True)
    return scored[0][2], False


def guess_polarity(text: str, relation: str) -> str:
    if NEG_RE.search(text) or relation in {"not_reported", "no_effect"}:
        if "not reported" in text.lower() or "not calculated" in text.lower() or "not performed" in text.lower() or "not established" in text.lower():
            return "absent"
        return "negative"
    if HEDGE_RE.search(text) or relation == "suggests":
        return "hedged"
    return "positive"


def guess_subject_object(text: str) -> tuple[str, str]:
    t = normalize_space(text)
    # Very light heuristic; empty is better than a wrong invented parse.
    m = re.match(r"^(?:In|Under|After|Before|During|Following|When|If|For|With|Using|At) .{0,80}?, (?P<main>.+)$", t, re.I)
    main = m.group("main") if m else t
    subj = ""
    obj = ""
    m2 = re.search(
        r"^(?:The authors suggest that |The data do not establish that |Previous reports have )?"
        r"(?P<subj>.+?)\s+(?P<verb>inhibited|inhibits|reduced|reduces|retained|did not inhibit|"
        r"may be|is|are|was|were|have associated|participates|was measured|shows|show|"
        r"was not calculated|were not performed|was not reported|can inhibit|state that)\s+(?P<obj>.+?)\.?$",
        main,
        re.I,
    )
    if m2:
        subj = m2.group("subj").strip()
        obj = m2.group("obj").strip(" .")
    return subj, obj


def extract_conditions(text: str, prefix: str) -> list[str]:
    found = []
    if prefix:
        found.append(prefix.strip(" ,"))
    for pat in [
        r"\d+\s*°C",
        r"n\s*=\s*\d+",
        r"\d+\s*μM",
        r"\d+\s*min",
        r"pH\s*\d+(?:\.\d+)?",
        r"\bin vitro\b",
        r"\bin-vitro\b",
        r"\bin vivo\b",
        r"\bin humans\b",
        r"laboratory assay",
        r"follow-up titration",
        r"technical replicates",
        r"vehicle control",
        r"the same (?:assay )?conditions",
        r"the stated assay conditions",
    ]:
        for m in re.finditer(pat, text, re.I):
            found.append(m.group(0))
    return unique(found)


def should_skip(unit: dict[str, Any]) -> bool:
    text = unit.get("text") or ""
    if unit.get("kind") == "heading":
        return True
    if METADATA_RE.match(text.strip()):
        return True
    if BANNER_RE.search(text):
        return True
    if text.strip().startswith("# ") and len(text) < 160:
        return True
    # Author-line fragments and other leftover header chips.
    if re.match(r"^[A-Z]\.[A-Z]?\s+\w+[.;]?\s*[A-Z]\.?$", text.strip()):
        return True
    return False


def candidate_units(units: list[dict[str, Any]]) -> list[dict[str, Any]]:
    sentences = [u for u in units if u.get("kind") == "sentence" and not should_skip(u)]
    if sentences:
        return sentences
    return [u for u in units if u.get("kind") in {"paragraph", "sentence"} and not should_skip(u)]


def make_assertion(idx: int, text: str, unit: dict[str, Any], vocab: list[dict[str, Any]], split_from: str) -> dict[str, Any]:
    prefix, _ = leading_prefix(text)
    relation, uncertain = guess_relation(text, vocab)
    polarity = guess_polarity(text, relation)
    subj, obj = guess_subject_object(text)
    aid = f"A{idx:03d}"
    return {
        "id": aid,
        "text": ensure_period(text),
        "conditions": extract_conditions(text, prefix),
        "scope": prefix.strip(" ,") if prefix else "",
        "subject": subj,
        "relation": relation,
        "relation_uncertain": uncertain,
        "object": obj,
        "polarity": polarity,
        "source_unit_ids": [unit.get("unit_id")],
        "origin": {
            "filename": unit.get("filename") or "",
            "page": unit.get("page"),
            "para_id": unit.get("para_id"),
            "unit_id": unit.get("unit_id"),
            "locator": unit.get("locator"),
            "split_from": split_from,
        },
        "evidence": {
            "span": "",
            "kind": "direct",
            "location": {},
            "sufficiency": "not_found",
        },
        "confidence": {"level": "medium", "rationale": "Heuristic split from source wording; evidence not yet bound."},
        "quality_flags": [],
        "identifiers": {},
        "note": "Candidate generated from source text. Review before treating as final. Do not add unsourced content.",
    }


def split_unit(unit: dict[str, Any], vocab: list[dict[str, Any]], start_idx: int) -> list[dict[str, Any]]:
    text = normalize_space(unit.get("text") or "")
    if not text:
        return []
    pieces = split_coordinated(text)
    expanded: list[str] = []
    for piece in pieces:
        comps = split_complements(piece)
        if comps and len(comps) > 1:
            expanded.extend(comps)
        else:
            expanded.append(piece)
    # Deduplicate while preserving order.
    seen = set()
    unique_pieces = []
    for p in expanded:
        key = p.strip().lower()
        if key in seen:
            continue
        seen.add(key)
        unique_pieces.append(p)
    out = []
    split_from = unit.get("text") or ""
    for i, piece in enumerate(unique_pieces):
        out.append(make_assertion(start_idx + i, piece, unit, vocab, split_from=split_from))
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description="Split units into candidate atomic assertions.")
    parser.add_argument("--work-dir", default="/app/work")
    parser.add_argument("--overrides", default="", help="Optional JSON with manually reviewed assertions.")
    args = parser.parse_args()
    work_dir = Path(args.work_dir)
    payload = load_json(work_dir / "units.json", optional=True)
    units = list((payload or {}).get("units") or [])
    vocab = load_relation_vocab()

    overrides_path = Path(args.overrides) if args.overrides else work_dir / "assertions.overrides.json"
    overrides = load_json(overrides_path, optional=True) if overrides_path.is_file() else {}
    if isinstance(overrides, dict) and "assertions" in overrides:
        assertions = list(overrides.get("assertions") or [])
        origin = "overrides"
    elif isinstance(overrides, list):
        assertions = overrides
        origin = "overrides"
    else:
        assertions = []
        origin = "heuristic"
        idx = 1
        for unit in candidate_units(units):
            made = split_unit(unit, vocab, idx)
            assertions.extend(made)
            idx += len(made)

    out = {
        "origin": origin,
        "assertions": assertions,
        "assertion_count": len(assertions),
        "note": "Candidates are derived from source units. They are not official answers. Do not invent additional claims.",
    }
    write_json(work_dir / "assertions.candidates.json", out)
    write_json(work_dir / "assertions.json", {"assertions": assertions, "origin": origin})
    print(f"wrote {work_dir / 'assertions.json'} ({len(assertions)} assertions, origin={origin})")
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
