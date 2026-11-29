#!/usr/bin/env python3
"""Propose a terminology glossary from the source units.

Candidates come from acronym definitions and repeated phrases. Target names are
left empty unless a case-provided glossary already locks them. No invented
scientific translations.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from common import load_json, normalize_space, write_json  # noqa: E402

STOP = {
    "the", "a", "an", "and", "or", "of", "in", "on", "for", "to", "with", "by", "as",
    "from", "at", "this", "that", "these", "those", "we", "our", "is", "are", "was",
    "were", "be", "been", "being", "than", "but", "not", "no", "into", "over", "under",
    "between", "after", "before", "about", "via", "using", "used", "use", "based",
    "shown", "reported", "study", "paper", "results", "result", "figure", "table",
    "eq", "equation", "introduction", "abstract", "conclusions", "conclusion",
    "discussion", "methods", "method",
}

ACRONYM_DEF = re.compile(
    r"([A-Za-z][A-Za-z0-9/+-]{1,}(?:[ \-][A-Za-z][A-Za-z0-9/+-]{1,}){0,6})\s+\(([A-Za-z][A-Za-z0-9-]{1,15})\)"
)
CHEM_LIKE = re.compile(r"\b[gcsn]-?[A-Z][A-Za-z]*\d+[A-Za-z0-9-]*\b")
TOKEN = re.compile(r"[A-Za-z][A-Za-z0-9-]*")
UNITISH = {
    "nm", "um", "mm", "cm", "m", "kg", "g", "mg", "ev", "v", "ma", "mv",
    "k", "c", "h", "s", "min", "hz", "mol", "mmol", "l", "ml", "ppm", "ppb",
}

def norm_term(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "").strip()).lower()


def add_occ(index: dict[str, dict[str, Any]], source: str, unit: dict[str, Any], reason: str, variant: str = "") -> None:
    key = norm_term(source)
    if not key or key in STOP or len(key) < 2:
        return
    words = [w for w in re.split(r"[ \-]", key) if w]
    if words and all(w in STOP for w in words):
        return
    rec = index.get(key)
    if rec is None:
        rec = {
            "source": source.strip(),
            "target": "",
            "locked": False,
            "variants": [],
            "occurrences": [],
            "reasons": [],
            "source_count": 0,
            "notes": "",
        }
        index[key] = rec
    rec["source_count"] += 1
    uid = unit.get("unit_id")
    occ = {"unit_id": uid, "section": unit.get("section"), "type": unit.get("type")}
    if occ not in rec["occurrences"]:
        rec["occurrences"].append(occ)
    if reason not in rec["reasons"]:
        rec["reasons"].append(reason)
    for v in (variant, source.strip()):
        if v and v != rec["source"] and v not in rec["variants"]:
            rec["variants"].append(v)


def tokens_of(text: str) -> list[str]:
    return TOKEN.findall(text or "")


def is_junk_phrase(phrase: str) -> bool:
    words = phrase.lower().split()
    if not words:
        return True
    if words[0] in STOP or words[-1] in STOP:
        return True
    if words[0] in UNITISH or words[-1] in UNITISH:
        return True
    if all(w in STOP or w in UNITISH for w in words):
        return True
    return False


def extract_candidates(units: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    index: dict[str, dict[str, Any]] = {}
    phrase_counts: dict[str, list[tuple[str, dict[str, Any]]]] = defaultdict(list)
    for unit in units:
        src = unit.get("source") or ""
        for m in ACRONYM_DEF.finditer(src):
            add_occ(index, m.group(1), unit, "acronym_definition")
            add_occ(index, m.group(2), unit, "acronym", variant=m.group(2))
        for m in CHEM_LIKE.finditer(src):
            add_occ(index, m.group(0), unit, "material_or_formula_token")
        toks = tokens_of(src)
        for n in range(2, 6):
            for i in range(0, len(toks) - n + 1):
                words = toks[i:i + n]
                phrase = " ".join(words)
                if is_junk_phrase(phrase):
                    continue
                phrase_counts[norm_term(phrase)].append((phrase, unit))
    # Keep phrases that occur at least twice, or once in the title and once-like
    # technical compounds with hyphens (visible-light-driven ...).
    for key, rows in phrase_counts.items():
        units_hit = {id(r[1]) for r in rows}
        hyphenated = any("-" in r[0] for r in rows)
        in_title = any(r[1].get("type") == "title" for r in rows)
        in_abs = any(r[1].get("type") == "abstract" for r in rows)
        if len(units_hit) < 2 and not (hyphenated and (in_title or in_abs) and len(rows) >= 2):
            if not (in_title and (in_abs or len(units_hit) >= 2)):
                if len(units_hit) < 2:
                    continue
        preferred = rows[0][0]
        for phrase, unit in rows:
            if unit.get("type") in {"title", "abstract"}:
                preferred = phrase
                break
        # Prefer longer title phrases when a shorter one is contained and equally frequent
        for phrase, unit in rows:
            add_occ(index, preferred, unit, "repeated_phrase", variant=phrase)
    # Drop shorter phrases that are fully contained in a more frequent longer phrase
    keys = list(index)
    drop = set()
    for a in keys:
        for b in keys:
            if a == b:
                continue
            if f" {a} " in f" {b} " or b.startswith(a + " ") or b.endswith(" " + a):
                if index[b]["source_count"] >= index[a]["source_count"] and len(b) > len(a):
                    # keep a if it also has an acronym/material reason
                    if not (set(index[a].get("reasons") or {}) & {"acronym", "acronym_definition", "material_or_formula_token"}):
                        drop.add(a)
    for k in drop:
        index.pop(k, None)
    return index



def load_provided(work_dir: Path, summary: dict[str, Any]) -> list[dict[str, Any]]:
    provided: list[dict[str, Any]] = []
    for item in summary.get("inline_glossary_entries") or []:
        if isinstance(item, dict):
            provided.append(item)
    for raw in summary.get("glossary_files") or []:
        path = Path(raw)
        if not path.is_file():
            continue
        try:
            data = load_json(path)
        except Exception:
            continue
        rows = data if isinstance(data, list) else data.get("terms") or data.get("glossary") or []
        if isinstance(rows, list):
            provided.extend(x for x in rows if isinstance(x, dict))
        elif isinstance(data, dict):
            for src, tgt in data.items():
                if isinstance(src, str) and isinstance(tgt, str) and src not in {"terms", "glossary"}:
                    provided.append({"source": src, "target": tgt, "locked": bool(str(tgt).strip())})
    return provided


def source_of(item: dict[str, Any]) -> str:
    return normalize_space(str(item.get("source") or item.get("src") or item.get("term") or item.get("en") or ""))


def target_of(item: dict[str, Any]) -> str:
    return normalize_space(str(item.get("target") or item.get("tgt") or item.get("translation") or item.get("zh") or ""))


def merge_provided(index: dict[str, dict[str, Any]], provided: list[dict[str, Any]]) -> None:
    for item in provided:
        src = source_of(item)
        if not src:
            continue
        key = norm_term(src)
        tgt = target_of(item)
        if key not in index:
            index[key] = {
                "source": src,
                "target": tgt,
                "locked": bool(tgt) or bool(item.get("locked")),
                "variants": list(item.get("variants") or []),
                "occurrences": [],
                "reasons": ["provided_glossary"],
                "source_count": 0,
                "notes": str(item.get("notes") or ""),
            }
        rec = index[key]
        if tgt:
            rec["target"] = tgt
            rec["locked"] = True
        if item.get("locked"):
            rec["locked"] = True
        if "provided_glossary" not in rec["reasons"]:
            rec["reasons"].append("provided_glossary")


def prefer_priority(rec: dict[str, Any]) -> tuple[int, int, str]:
    types = {o.get("type") for o in rec.get("occurrences") or []}
    pri = 0
    if "title" in types:
        pri += 8
    if "abstract" in types:
        pri += 4
    if "caption" in types:
        pri += 2
    if rec.get("locked"):
        pri += 10
    if "acronym_definition" in rec.get("reasons", []):
        pri += 3
    return (-pri, -int(rec.get("source_count") or 0), rec.get("source") or "")


def main() -> int:
    parser = argparse.ArgumentParser(description="Extract and merge a terminology glossary")
    parser.add_argument("--work-dir", default="/app/work")
    parser.add_argument("--output-dir", default="")
    args = parser.parse_args()
    work_dir = Path(args.work_dir)
    summary = load_json(work_dir / "case_summary.json", optional=True) or {}
    units_doc = load_json(work_dir / "units.json", optional=True) or {}
    units = units_doc.get("units") or []
    index = extract_candidates(units)
    provided = load_provided(work_dir, summary if isinstance(summary, dict) else {})
    merge_provided(index, provided)
    rows = [index[k] for k in index]
    rows.sort(key=prefer_priority)
    glossary = []
    for i, rec in enumerate(rows, 1):
        rec = dict(rec)
        rec["term_id"] = f"T{i:03d}"
        glossary.append(rec)
    payload = {
        "terms": glossary,
        "term_count": len(glossary),
        "locked_count": sum(1 for t in glossary if t.get("locked") and t.get("target")),
        "note": "Candidate terms only. Empty targets are not translations; lock a target before enforcing it.",
    }
    write_json(work_dir / "glossary.json", payload)
    if args.output_dir:
        out = Path(args.output_dir)
        out.mkdir(parents=True, exist_ok=True)
        write_json(out / "glossary.json", payload)
    print(f"glossary candidates: {len(glossary)} (locked={payload['locked_count']})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
