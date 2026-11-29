#!/usr/bin/env python3
"""Mark citations, math, figure/table/equation references, and numeric units.

Protected spans are replaced by %%KEEP:kind:id%% placeholders so a translator
cannot casually rewrite them. Original strings are stored for restoration.
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
RESOURCE_DIR = SCRIPT_DIR.parent / "resources"
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from common import load_json, write_json  # noqa: E402

KIND_ORDER = ("math", "citation", "fig_table_eq_ref", "identifier", "number_unit")
PLACEHOLDER = "%%KEEP:{kind}:{id}%%"


def load_patterns() -> dict[str, list[re.Pattern]]:
    data = load_json(RESOURCE_DIR / "protect_patterns.json")
    compiled: dict[str, list[re.Pattern]] = {}
    for kind in KIND_ORDER:
        compiled[kind] = []
        for pat in data.get(kind) or []:
            try:
                compiled[kind].append(re.compile(pat))
            except re.error as exc:
                print(f"skipping invalid pattern for {kind}: {exc}", file=sys.stderr)
    return compiled


def find_spans(text: str, patterns: dict[str, list[re.Pattern]]) -> list[dict[str, Any]]:
    hits: list[dict[str, Any]] = []
    for kind, regs in patterns.items():
        for rgx in regs:
            for m in rgx.finditer(text or ""):
                piece = m.group(0)
                if not piece or not piece.strip():
                    continue
                # Drop bare integers that are just list markers or years handled elsewhere? keep all numbers;
                # skip single spaces.
                hits.append({
                    "kind": kind,
                    "text": piece,
                    "start": m.start(),
                    "end": m.end(),
                })
    hits.sort(key=lambda h: (h["start"], -(h["end"] - h["start"])))
    kept = []
    occupied = []
    for h in hits:
        if any(not (h["end"] <= a or h["start"] >= b) for a, b in occupied):
            continue
        occupied.append((h["start"], h["end"]))
        kept.append(h)
    return kept


def apply_placeholders(text: str, spans: list[dict[str, Any]], start_index: int) -> tuple[str, list[dict[str, Any]], int]:
    # Apply from the end so offsets stay valid.
    protected = text
    recorded = []
    idx = start_index
    for span in sorted(spans, key=lambda s: s["start"], reverse=True):
        tok = PLACEHOLDER.format(kind=span["kind"], id=idx)
        protected = protected[: span["start"]] + tok + protected[span["end"] :]
        rec = dict(span)
        rec["placeholder"] = tok
        rec["id"] = idx
        recorded.append(rec)
        idx += 1
    recorded.sort(key=lambda s: s["start"])
    return protected, recorded, idx


def restore(text: str, spans: list[dict[str, Any]]) -> str:
    out = text or ""
    for span in spans:
        tok = span.get("placeholder") or ""
        if tok and tok in out:
            out = out.replace(tok, span.get("text") or "")
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description="Protect non-translatable spans in translation units")
    parser.add_argument("--work-dir", default="/app/work")
    args = parser.parse_args()
    work_dir = Path(args.work_dir)
    units_doc = load_json(work_dir / "units.json", optional=True) or {}
    units = units_doc.get("units") or []
    patterns = load_patterns()
    next_id = 1
    for unit in units:
        src = unit.get("source") or ""
        if unit.get("type") == "formula":
            unit["source_protected"] = src
            unit["protected_spans"] = [{"kind": "math", "text": src, "placeholder": "", "id": 0, "start": 0, "end": len(src)}]
            unit["target_status"] = unit.get("target_status") or "copied"
            if not unit.get("target"):
                unit["target"] = src
            continue
        spans = find_spans(src, patterns)
        protected, recorded, next_id = apply_placeholders(src, spans, next_id)
        unit["source_protected"] = protected
        unit["protected_spans"] = recorded
    units_doc["units"] = units
    units_doc["protected_span_count"] = sum(len(u.get("protected_spans") or []) for u in units)
    write_json(work_dir / "units.json", units_doc)
    print(f"protected {units_doc['protected_span_count']} span(s) across {len(units)} unit(s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
