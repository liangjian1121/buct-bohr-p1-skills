#!/usr/bin/env python3
"""Bind each assertion to a minimal sufficient evidence span in the source.

Evidence spans must be exact source excerpts. If a span cannot be located,
it is marked not_found rather than invented.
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
    from common import (  # noqa: E402
        CONDITION_CUES,
        collapse_ws,
        content_tokens,
        extract_numbers,
        find_span,
        load_json,
        normalize_space,
        numbers_match,
        split_sentences,
        write_json,
    )
except Exception as _imp_exc:  # noqa: BLE001
    _COMMON_IMPORT_ERROR = _imp_exc


def all_text_maps(documents: list[dict[str, Any]], units: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Search spaces: sentence units, paragraph units, full document pages."""
    maps = []
    for u in units:
        text = u.get("text") or ""
        if not text.strip():
            continue
        maps.append({
            "text": text,
            "filename": u.get("filename") or "",
            "page": u.get("page"),
            "para_id": u.get("para_id"),
            "unit_id": u.get("unit_id"),
            "locator": u.get("locator"),
            "kind": "unit",
        })
    for doc in documents:
        filename = doc.get("filename") or ""
        for page in doc.get("pages") or []:
            text = page.get("text") or ""
            if not text.strip():
                continue
            maps.append({
                "text": text,
                "filename": filename,
                "page": page.get("page"),
                "para_id": None,
                "unit_id": None,
                "locator": f"p.{page.get('page')}" if page.get("page") is not None else filename,
                "kind": "page",
            })
        full = doc.get("full_text") or ""
        if full.strip():
            maps.append({
                "text": full,
                "filename": filename,
                "page": None,
                "para_id": None,
                "unit_id": None,
                "locator": filename or "full_text",
                "kind": "document",
            })
    return maps


def lookup(maps: list[dict[str, Any]], needle: str, prefer_unit: str | None = None) -> dict[str, Any] | None:
    if not needle or not collapse_ws(needle):
        return None
    # Prefer the declared source unit, then any unit, then page/document.
    ordered = []
    if prefer_unit:
        ordered.extend([m for m in maps if m.get("unit_id") == prefer_unit])
    ordered.extend([m for m in maps if m not in ordered and m.get("kind") == "unit"])
    ordered.extend([m for m in maps if m not in ordered])
    for rec in ordered:
        found = find_span(rec["text"], needle)
        if not found:
            # Try without a trailing period added by the splitter.
            trimmed = needle.rstrip(" .。")
            if trimmed and trimmed != needle:
                found = find_span(rec["text"], trimmed)
        if found:
            start, end = found
            return {
                "span": rec["text"][start:end],
                "start": start,
                "end": end,
                "filename": rec.get("filename"),
                "page": rec.get("page"),
                "para_id": rec.get("para_id"),
                "unit_id": rec.get("unit_id"),
                "locator": rec.get("locator"),
                "container_kind": rec.get("kind"),
                "container_text": rec["text"],
            }
    return None


def shrink_span(container: str, start: int, end: int, assertion: dict[str, Any]) -> tuple[int, int, str]:
    """Shrink a located span from the edges while keeping numbers, cues, and polarity words."""
    span = container[start:end]
    required = []
    required.extend(extract_numbers(assertion.get("text") or ""))
    for field in (assertion.get("subject"), assertion.get("object")):
        if field and len(str(field).split()) <= 8:
            required.append(str(field))
    text = assertion.get("text") or ""
    for pat in (r"\bdid not\b", r"\bdo not\b", r"\bnot reported\b", r"\bmay\b", r"\bsuggest\b",
                r"\bin vitro\b", r"\bin-vivo\b", r"\bin vivo\b", r"\bin humans\b"):
        m = re.search(pat, text, re.I)
        if m:
            required.append(m.group(0))
    # Keep at least the sentence that covers required tokens when the span is a whole paragraph.
    # Only shrink if span is clearly longer than the assertion and contains multiple sentences.
    try:
        sentences = split_sentences(span)
    except Exception:
        sentences = []
    if len(sentences) <= 1:
        sentences = [s.strip() for s in re.split(
            r"(?<=[。！？.!?])\s+|(?:,\s+and\s+)|(?:\s+but\s+)|(?:\s+whereas\s+)",
            span,
        ) if s and s.strip()]
    if len(sentences) <= 1:
        return start, end, "kept_single_sentence"
    # Choose the shortest consecutive sentence window that still contains required tokens present in the span.
    tokens = [tok for tok in required if tok and numbers_match(tok, span)]
    if not tokens:
        return start, end, "no_required_tokens_to_shrink"

    def window_ok(chunk: str) -> bool:
        return all(numbers_match(tok, chunk) for tok in tokens)

    best = None
    for i in range(len(sentences)):
        for j in range(i, len(sentences)):
            chunk = " ".join(sentences[i:j + 1]).strip()
            if window_ok(chunk):
                if best is None or len(chunk) < len(best):
                    best = chunk
    if not best or len(best) >= len(span):
        return start, end, "shrink_not_shorter"
    found = find_span(container, best)
    if not found:
        return start, end, "shrink_remap_failed"
    return found[0], found[1], "shrunk_to_supporting_sentences"


def sufficiency(assertion: dict[str, Any], span: str) -> tuple[str, list[str]]:
    notes = []
    atext = assertion.get("text") or ""
    if not span:
        return "not_found", ["evidence span is empty"]
    missing_nums = []
    for num in extract_numbers(atext):
        if not numbers_match(num, span):
            missing_nums.append(num)
    if missing_nums:
        notes.append("numbers in the assertion missing from the span: " + ", ".join(missing_nums))
        return "insufficient", notes
    subj = (assertion.get("subject") or "").strip()
    if subj and len(subj.split()) <= 8:
        # Allow partial token overlap for subjects like "residual activity of enzyme Y"
        tokens = [t for t in re.findall(r"[A-Za-z][A-Za-z0-9\-]+|[一-鿿]+", subj) if t.lower() not in {"the", "a", "an", "of", "and"}]
        if tokens and not any(tok.lower() in span.lower() for tok in tokens):
            notes.append("subject cues not found in the evidence span")
            return "insufficient", notes
    # Conditions present in assertion should remain in a minimal span.
    missing_cond = []
    for cond in assertion.get("conditions") or []:
        if cond and collapse_ws(cond).lower() not in collapse_ws(span).lower() and collapse_ws(cond).lower() not in collapse_ws(atext).lower():
            missing_cond.append(cond)
    if missing_cond:
        notes.append("some recorded conditions are absent from the span")
        return "partial", notes
    return "minimal", notes or ["span is an exact source excerpt covering the assertion's key numbers and wording"]



def required_cues(assertion: dict[str, Any]) -> list[str]:
    cues: list[str] = []
    cues.extend(extract_numbers(assertion.get("text") or ""))
    for field in (assertion.get("subject"), assertion.get("object")):
        if field:
            cues.extend(content_tokens(str(field))[:6])
    text = assertion.get("text") or ""
    for pat in (
        r"\bdid not\b", r"\bdo not\b", r"\bnot reported\b", r"\bmay\b", r"\bsuggest\b",
        r"\bin vitro\b", r"\bin-vivo\b", r"\bin vivo\b", r"\bin humans\b",
        r"未报道", r"未抑制", r"不能证明", r"可能", r"体外", r"体内",
    ):
        m = re.search(pat, text, re.I)
        if m:
            cues.append(m.group(0))
    return [c for c in cues if c]


def covering_window(maps: list[dict[str, Any]], assertion: dict[str, Any], prefer_unit: str | None = None) -> dict[str, Any] | None:
    """Find the shortest exact source window that covers required numbers and cues.

    The returned span is always a contiguous slice of source text. If required
    numbers cannot be found, return None rather than inventing an excerpt.
    """
    cues = required_cues(assertion)
    nums = extract_numbers(assertion.get("text") or "")
    claim_tokens = content_tokens(assertion.get("text") or "")
    if not cues and not nums and not claim_tokens:
        return None
    corpus = " ".join((m.get("text") or "") for m in maps)
    missing_claim = [tok for tok in claim_tokens if tok.lower() not in corpus.lower() and not numbers_match(tok, corpus)]
    # If the assertion introduces multiple tokens absent from the source, do not
    # invent a nearby excerpt (e.g. an unsourced 'cured disease' claim).
    if len(missing_claim) >= 2:
        return None
    ordered = []
    if prefer_unit:
        ordered.extend([m for m in maps if m.get("unit_id") == prefer_unit])
    ordered.extend([m for m in maps if m not in ordered and m.get("kind") == "unit"])
    ordered.extend([m for m in maps if m not in ordered])

    best = None
    for rec in ordered:
        text = rec.get("text") or ""
        if not text.strip():
            continue
        if nums and any(not numbers_match(n, text) for n in nums):
            continue
        if nums:
            need = list(nums)
        else:
            present = [c for c in cues if numbers_match(c, text) or c.lower() in text.lower()]
            need = present
        if not need:
            continue
        try:
            sents = split_sentences(text) or [text]
        except Exception:
            sents = [text]
        window = None
        for i in range(len(sents)):
            for j in range(i, len(sents)):
                chunk = " ".join(sents[i:j + 1]).strip()
                if all(numbers_match(tok, chunk) or tok.lower() in chunk.lower() for tok in need):
                    if window is None or len(chunk) < len(window):
                        window = chunk
        if not window:
            continue
        found = find_span(text, window)
        if not found:
            continue
        start, end = found
        cand = {
            "span": text[start:end],
            "start": start,
            "end": end,
            "filename": rec.get("filename"),
            "page": rec.get("page"),
            "para_id": rec.get("para_id"),
            "unit_id": rec.get("unit_id"),
            "locator": rec.get("locator"),
            "container_kind": rec.get("kind"),
            "container_text": text,
        }
        if best is None or (end - start) < (best["end"] - best["start"]):
            best = cand
            if rec.get("kind") == "unit":
                return best
    return best


def bind_one(assertion: dict[str, Any], maps: list[dict[str, Any]]) -> dict[str, Any]:
    out = dict(assertion)
    ev = dict(assertion.get("evidence") or {})
    prefer = None
    origin = assertion.get("origin") or {}
    ids = assertion.get("source_unit_ids") or []
    if ids:
        prefer = ids[0]
    elif origin.get("unit_id"):
        prefer = origin.get("unit_id")

    needle_candidates = []
    if ev.get("span"):
        needle_candidates.append(ev["span"])
    if assertion.get("text"):
        needle_candidates.append(assertion["text"])
        needle_candidates.append(str(assertion["text"]).rstrip(" .。"))
    # If the assertion added a prefix and a period, also try origin.split_from
    if origin.get("split_from"):
        needle_candidates.append(origin["split_from"])

    located = None
    used_needle = ""
    for needle in needle_candidates:
        located = lookup(maps, needle, prefer_unit=prefer)
        if located:
            used_needle = needle
            break

    if not located:
        located = covering_window(maps, out, prefer_unit=prefer)
        if located:
            used_needle = "covering_window"

    if not located:
        ev["span"] = ev.get("span") or ""
        ev["kind"] = ev.get("kind") or "direct"
        ev["location"] = ev.get("location") or {}
        ev["sufficiency"] = "not_found"
        ev["bind_notes"] = ["could not locate an exact source excerpt for this assertion; span left unbound"]
        out["evidence"] = ev
        return out

    start, end, shrink_note = shrink_span(
        located["container_text"], located["start"], located["end"], out
    )
    span = located["container_text"][start:end]
    # Safety: the shrunken text must still be an exact slice.
    if located["container_text"][start:end] != span:
        start, end, shrink_note = located["start"], located["end"], "shrink_abandoned"
        span = located["span"]
    level, notes = sufficiency(out, span)
    page = located.get("page")
    ev.update({
        "span": span,
        "kind": ev.get("kind") or "direct",
        "sufficiency": level,
        "location": {
            "filename": located.get("filename") or "",
            "page": page,
            "para_id": located.get("para_id") or "",
            "unit_id": located.get("unit_id") or prefer or "",
            "start": start,
            "end": end,
            "locator": located.get("locator") or "",
        },
        "bind_notes": notes + ([shrink_note] if shrink_note else []),
        "matched_from": "provided_span" if used_needle == ev.get("span") else "assertion_or_source_unit",
    })
    out["evidence"] = ev
    if prefer and ev["location"].get("unit_id"):
        out["source_unit_ids"] = unique_ids(list(out.get("source_unit_ids") or []) + [ev["location"]["unit_id"]])
    return out


def unique_ids(items: list[str]) -> list[str]:
    out, seen = [], set()
    for x in items:
        if x and x not in seen:
            seen.add(x)
            out.append(x)
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description="Bind assertions to exact source evidence spans.")
    parser.add_argument("--work-dir", default="/app/work")
    parser.add_argument("--assertions", default="", help="Optional assertions JSON to bind.")
    args = parser.parse_args()
    work_dir = Path(args.work_dir)
    documents = list((load_json(work_dir / "document.json", optional=True) or {}).get("documents") or [])
    units = list((load_json(work_dir / "units.json", optional=True) or {}).get("units") or [])
    src_path = Path(args.assertions) if args.assertions else work_dir / "assertions.json"
    payload = load_json(src_path, optional=True)
    if isinstance(payload, dict):
        assertions = list(payload.get("assertions") or [])
        extra_keys = {k: v for k, v in payload.items() if k != "assertions"}
    elif isinstance(payload, list):
        assertions = payload
        extra_keys = {}
    else:
        assertions = []
        extra_keys = {}

    maps = all_text_maps(documents, units)
    bound = [bind_one(a, maps) if isinstance(a, dict) else a for a in assertions]
    found = sum(1 for a in bound if isinstance(a, dict) and (a.get("evidence") or {}).get("sufficiency") not in {None, "not_found"})
    out = dict(extra_keys)
    out["assertions"] = bound
    out["assertion_count"] = len(bound)
    out["evidence_bound_count"] = found
    out["note"] = "Evidence spans are exact excerpts from the source files. Unlocated spans are marked not_found."
    write_json(work_dir / "assertions.json", out)
    print(f"wrote {work_dir / 'assertions.json'} ({found}/{len(bound)} spans bound)")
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
