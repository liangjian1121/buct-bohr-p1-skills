#!/usr/bin/env python3
"""Quality-check assertions for overbroad claims, weak evidence, bad relations, mixed subjects, and missing sources.

Each flag includes a reproducible rationale. The script does not rewrite source text or invent evidence.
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
    from common import collapse_ws, extract_numbers, load_json, load_relation_vocab, looks_like_clause, numbers_match, write_json  # noqa: E402
except Exception as _imp_exc:  # noqa: BLE001
    _COMMON_IMPORT_ERROR = _imp_exc

OVERBROAD_ASSERT = re.compile(
    r"\b(all|always|never|every|prove[sd]?|proven|certainly|definitely|universal)\b|全部|所有|总是|一定|证明了",
    re.I,
)
HEDGE_SRC = re.compile(
    r"\b(may|might|suggest(?:s|ed)?|appear(?:s|ed)?|possible|indicate(?:s|d)?)\b|可能|提示|似乎",
    re.I,
)
NEG_SRC = re.compile(
    r"\b(did not|do not|does not|was not|were not|not reported|not calculated|not performed|"
    r"not established|no increase|no significant)\b|未报道|未计算|未进行|未抑制|不能证明|没有",
    re.I,
)
HUMAN_RE = re.compile(r"\b(human|humans|patient|patients|clinical)\b|人体|患者|临床", re.I)
VITRO_RE = re.compile(r"\b(in vitro|in-vitro|assay|purified enzyme|laboratory)\b|体外|实验室测定", re.I)
CONDITION_PATTERNS = [
    r"\d+\s*(?:°|˚)?C",
    r"n\s*=\s*\d+",
    r"\d+(?:\.\d+)?\s*(?:μ|µ|u)M",
    r"\d+\s*min",
    r"pH\s*\d+(?:\.\d+)?",
    r"\bin vitro\b",
    r"\bin-vitro\b",
    r"\bin vivo\b",
    r"\bin humans\b",
    r"laboratory assay",
    r"the same (?:assay )?conditions",
    r"the stated assay conditions",
    r"technical replicates",
    r"体外",
    r"体内",
    r"实验室测定",
    r"相同条件(?:下)?",
    r"人体中",
]


def vocab_ids() -> set[str]:
    return {r.get("id") for r in load_relation_vocab() if r.get("id")}


def flag(code: str, reason: str) -> dict[str, str]:
    return {"code": code, "reason": reason}


def polarity_positive(assertion: dict[str, Any]) -> bool:
    return (assertion.get("polarity") or "").lower() in {"positive", "", "pos"}


def check_overbroad(assertion: dict[str, Any], ev_text: str, ev_or_unit: str) -> list[dict[str, str]]:
    flags = []
    text = assertion.get("text") or ""
    if OVERBROAD_ASSERT.search(text) and ev_text and not OVERBROAD_ASSERT.search(ev_text):
        flags.append(flag("overbroad", "Assertion uses absolute wording that the evidence span does not use."))
    if HEDGE_SRC.search(ev_or_unit) and not HEDGE_SRC.search(text) and not NEG_SRC.search(text):
        flags.append(flag("overbroad", "Evidence or source unit is hedged (may/suggest/indicate), but the assertion drops the hedge."))
    if VITRO_RE.search(ev_or_unit) and HUMAN_RE.search(text) and not HUMAN_RE.search(ev_or_unit):
        flags.append(flag("overbroad", "Assertion widens an in-vitro or assay finding to humans/patients."))
    if NEG_SRC.search(ev_or_unit) and not NEG_SRC.search(text) and polarity_positive(assertion):
        flags.append(flag("overbroad", "Assertion drops a negation or limitation that is present in the evidence."))
    # Conditions in evidence but not in assertion text or conditions list.
    covered = collapse_ws(" ".join([text, " ".join(assertion.get("conditions") or []), assertion.get("scope") or ""])).lower()
    missing = []
    for pat in CONDITION_PATTERNS:
        for m in re.finditer(pat, ev_or_unit, re.I):
            cue = m.group(0)
            if collapse_ws(cue).lower() not in covered:
                missing.append(cue)
    # de-dupe similar
    if missing:
        # Ignore cues that are only in a long paragraph but not needed if assertion is a different sentence.
        # Only flag if the evidence span (preferred) contains the cue, or the assertion claims the same measurement.
        span_missing = [c for c in missing if collapse_ws(c).lower() in collapse_ws(ev_text).lower()]
        if span_missing:
            flags.append(flag(
                "overbroad",
                "Assertion drops condition or scope cues present in the evidence: " + ", ".join(dict.fromkeys(span_missing)),
            ))
    return flags


def check_evidence(assertion: dict[str, Any], ev: dict[str, Any], source_text: str) -> list[dict[str, str]]:
    flags = []
    span = ev.get("span") or ""
    if ev.get("sufficiency") == "not_found" or not span:
        flags.append(flag("insufficient_evidence", "No exact source excerpt was bound to this assertion."))
        return flags
    if source_text and span not in source_text and collapse_ws(span) not in collapse_ws(source_text):
        flags.append(flag("insufficient_evidence", "Recorded evidence span was not found as a continuous excerpt in the source text."))
    missing_nums = []
    for num in extract_numbers(assertion.get("text") or ""):
        if not numbers_match(num, span):
            missing_nums.append(num)
    if missing_nums:
        flags.append(flag("insufficient_evidence", "Assertion numbers not present in the evidence span: " + ", ".join(missing_nums)))
    stop = {"the", "a", "an", "of", "and", "or", "each", "this", "that", "these", "those", "for", "to", "in", "on", "by", "with", "from", "is", "are", "was", "were"}
    def content_tokens(s: str) -> list[str]:
        return [tok for tok in re.findall(r"[A-Za-z][A-Za-z0-9\-]+|[一-鿿]+", s or "") if tok.lower() not in stop and len(tok) > 1]

    subj = assertion.get("subject") or ""
    tokens = content_tokens(subj)
    if tokens and not any(tok.lower() in span.lower() for tok in tokens):
        flags.append(flag("insufficient_evidence", "Subject cues do not appear in the evidence span."))
    obj = assertion.get("object") or ""
    obj_tokens = content_tokens(obj)
    if obj_tokens and not any(tok.lower() in span.lower() for tok in obj_tokens):
        flags.append(flag("insufficient_evidence", "Object cues do not appear in the evidence span."))
    # Claim words that are simply not in the evidence (invented entities, outcomes, etc.).
    # Condition/scope tokens may have been copied from a leading adjunct and recorded separately.
    allowed_extra = content_tokens(" ".join([
        " ".join(assertion.get("conditions") or []),
        assertion.get("scope") or "",
        (assertion.get("origin") or {}).get("split_from") or "",
    ]))
    claim_tokens = content_tokens(assertion.get("text") or "")
    missing_claim = [
        tok for tok in claim_tokens
        if tok.lower() not in span.lower() and tok.lower() not in {x.lower() for x in allowed_extra}
    ]
    if len(missing_claim) >= 2:
        flags.append(flag(
            "insufficient_evidence",
            "Assertion wording not supported by the evidence span: " + ", ".join(missing_claim[:6]),
        ))
    if ev.get("sufficiency") == "insufficient":
        if not any(f["code"] == "insufficient_evidence" for f in flags):
            flags.append(flag("insufficient_evidence", "Binder marked the evidence as insufficient."))
    return flags


def check_relation(assertion: dict[str, Any], ev_or_unit: str, allowed: set[str]) -> list[dict[str, str]]:
    flags = []
    rel = (assertion.get("relation") or "").strip()
    text = assertion.get("text") or ""
    polarity = (assertion.get("polarity") or "").lower()
    if rel and rel not in allowed:
        flags.append(flag("wrong_relation", f"Relation '{rel}' is not in the Skill-local controlled vocabulary."))
    src = ev_or_unit or text
    if re.search(r"\b(associat\w*|correlat\w*)\b|相关|关联", src, re.I) and rel == "causes":
        flags.append(flag("wrong_relation", "Source wording is associative, but the relation was recorded as causes."))
    if HEDGE_SRC.search(src) and rel == "causes":
        flags.append(flag("wrong_relation", "Source wording is hedged, but the relation was recorded as causes."))
    if rel == "causes" and not re.search(r"\b(cause[sd]?|causing|lead[s]? to|led to|result[s]? in|resulted in|therefore)\b", src, re.I):
        flags.append(flag("wrong_relation", "Relation is recorded as causes, but the evidence/source wording has no causal cue."))
    if NEG_SRC.search(src):
        if rel in {"inhibits", "activates", "increases", "decreases", "causes"} and polarity in {"positive", ""}:
            flags.append(flag("wrong_relation", f"Source contains negation, but relation '{rel}' was recorded with positive polarity."))
        if re.search(r"\b(do not establish|does not establish|did not establish|do not show)\b", src, re.I) and polarity == "positive":
            flags.append(flag("wrong_relation", "Source says the data do not establish a conclusion, but the assertion polarity is positive."))
    return flags


def _clause_parts(text: str) -> list[str]:
    parts = re.split(
        r",\s+and\s+|\s+but\s+|\s+whereas\s+|\s+however,\s+|，但|，并且|，而且|，同时|，而",
        text or "",
        flags=re.I,
    )
    return [p.strip() for p in parts if p and p.strip()]


def check_mixed(assertion: dict[str, Any]) -> list[dict[str, str]]:
    flags = []
    text = assertion.get("text") or ""
    # Only flag clause-level coordination. "Cellular assays and animal studies were not
    # performed" is a single predicate over coordinated noun phrases, not two claims.
    parts = _clause_parts(text)
    # Bare "and" is mixed only when BOTH sides are independent clauses, e.g.
    # "X inhibited Y and did not inhibit Z". Do not treat coordinated noun
    # phrases that share one predicate as mixed subjects.
    if len(parts) <= 1 and re.search(r"\s+and\s+", text) and not re.search(r",\s+and\s+", text, re.I):
        left, right = re.split(r"\s+and\s+", text, maxsplit=1, flags=re.I)
        try:
            both = looks_like_clause(left) and looks_like_clause(right)
        except Exception:
            both = False
        if both:
            parts = [left.strip(), right.strip()]
    if len(parts) >= 2:
        try:
            clauseish = [looks_like_clause(p) for p in parts]
        except Exception:
            clauseish = [bool(re.search(r"\b(?:is|are|was|were|did not|inhibit|reduce)\b", p, re.I)) for p in parts]
        if sum(1 for ok in clauseish if ok) >= 2:
            flags.append(flag("mixed_subjects", "Assertion still contains coordinated independent clauses that should be split."))
    subj = assertion.get("subject") or ""
    if re.search(r"\band\b", subj) and len(_clause_parts(text)) >= 2:
        flags.append(flag("mixed_subjects", "Subject field combines multiple entities that appear with distinct predicates."))
    return flags


def check_source(assertion: dict[str, Any], source_meta: dict[str, Any]) -> list[dict[str, str]]:
    flags = []
    ev = assertion.get("evidence") or {}
    loc = ev.get("location") or {}
    has_loc = any(loc.get(k) not in (None, "") for k in ("filename", "page", "para_id", "unit_id", "locator"))
    has_file = bool((source_meta.get("source_files") or source_meta.get("source_files_unique")))
    has_id = any((source_meta.get("identifiers") or {}).values()) if isinstance(source_meta, dict) else False
    has_core = bool(source_meta.get("title") or source_meta.get("authors") or source_meta.get("year"))
    if not has_loc and ev.get("sufficiency") in {None, "not_found", ""}:
        flags.append(flag("missing_source", "Assertion has no source location and no bound evidence."))
    if source_meta and not has_file and not has_id and not has_core:
        flags.append(flag("missing_source", "Paper-level metadata is missing title, authors, year, identifier, and source file."))
    return flags


def apply_confidence(assertion: dict[str, Any], flags: list[dict[str, str]]) -> dict[str, Any]:
    codes = {f["code"] for f in flags}
    ev = assertion.get("evidence") or {}
    if "insufficient_evidence" in codes or "missing_source" in codes or ev.get("sufficiency") == "not_found":
        level, why = "low", "Evidence or source is missing or insufficient."
    elif "overbroad" in codes or "wrong_relation" in codes or "mixed_subjects" in codes:
        level, why = "low", "Quality check found over-broad wording, a relation/polarity mismatch, or mixed subjects."
    elif ev.get("sufficiency") == "partial" or assertion.get("relation_uncertain") or assertion.get("polarity") == "hedged":
        level, why = "medium", "Evidence is only partial, the relation is uncertain, or the claim is hedged."
    else:
        level, why = "high", "Exact source excerpt was bound and no blocking quality flags were raised."
    conf = dict(assertion.get("confidence") or {})
    conf["level"] = level
    # Keep any prior rationale and append the checker rationale.
    prev = (conf.get("rationale") or "").strip()
    conf["rationale"] = (prev + " " if prev and why not in prev else "") + why
    assertion["confidence"] = conf
    return assertion


def check_one(assertion: dict[str, Any], source_text: str, source_meta: dict[str, Any], allowed: set[str]) -> dict[str, Any]:
    ev = dict(assertion.get("evidence") or {})
    ev_text = ev.get("span") or ""
    origin = assertion.get("origin") or {}
    unit_text = origin.get("split_from") or ""
    ev_or_unit = ev_text or unit_text
    flags = []
    flags.extend(check_evidence(assertion, ev, source_text))
    flags.extend(check_overbroad(assertion, ev_text, ev_or_unit))
    flags.extend(check_relation(assertion, ev_or_unit, allowed))
    flags.extend(check_mixed(assertion))
    flags.extend(check_source(assertion, source_meta))
    # Deduplicate codes with combined reasons if repeated.
    merged: dict[str, list[str]] = {}
    for f in flags:
        merged.setdefault(f["code"], []).append(f["reason"])
    compact = [flag(code, " ".join(dict.fromkeys(reasons))) for code, reasons in merged.items()]
    out = dict(assertion)
    out["quality_flags"] = compact
    return apply_confidence(out, compact)


def main() -> int:
    parser = argparse.ArgumentParser(description="Run reproducible quality checks on assertions.")
    parser.add_argument("--work-dir", default="/app/work")
    args = parser.parse_args()
    work_dir = Path(args.work_dir)
    payload = load_json(work_dir / "assertions.json", optional=True)
    assertions = list((payload or {}).get("assertions") or []) if isinstance(payload, dict) else list(payload or [])
    source_meta = load_json(work_dir / "source_metadata.json", optional=True) or {}
    documents = list((load_json(work_dir / "document.json", optional=True) or {}).get("documents") or [])
    source_text = "\n\n".join(d.get("full_text") or "" for d in documents)
    allowed = vocab_ids()

    checked = [check_one(a, source_text, source_meta, allowed) if isinstance(a, dict) else a for a in assertions]
    counts: dict[str, int] = {}
    for a in checked:
        for f in a.get("quality_flags") or []:
            counts[f["code"]] = counts.get(f["code"], 0) + 1
    report = {
        "assertion_count": len(checked),
        "flag_counts": counts,
        "flagged": [
            {"id": a.get("id"), "flags": a.get("quality_flags"), "text": a.get("text")}
            for a in checked if a.get("quality_flags")
        ],
        "clean_count": sum(1 for a in checked if not a.get("quality_flags")),
        "rules": "See resources/quality_rules.md. Flags are mechanical and must be reviewed against the source.",
    }
    if isinstance(payload, dict):
        out = dict(payload)
    else:
        out = {}
    out["assertions"] = checked
    out["assertion_count"] = len(checked)
    write_json(work_dir / "assertions.json", out)
    write_json(work_dir / "quality_report.json", report)
    print(f"wrote {work_dir / 'quality_report.json'} (flagged {len(report['flagged'])}/{len(checked)})")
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
