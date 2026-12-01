#!/usr/bin/env python3
"""Shared source-fidelity helpers for literature translation.

Detect numbers, units, citations, figure/equation labels, negation, hedges,
and causal/concessive cues in either English or Chinese. These checks do not
invent scientific translations; they only compare a target against its source.
"""
from __future__ import annotations

import re
from typing import Any

NUM_TOKEN = re.compile(
    r"(?<![A-Za-z])[+-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?:\s*[×x]\s*10\s*\^?\s*[-−]?\s*\d+)?"
)
UNIT_TOKEN = re.compile(
    r"(?:°C|℃|℉|°F|eV|keV|MeV|μmol|µmol|mmol|nm|μm|µm|mm|cm|"
    r"mL|μL|µL|kPa|MPa|GPa|mAh|wt%|mol%|vol%|ppm|ppb|h-1|h⁻¹|"
    r"s-1|s⁻¹|min-1|min⁻¹|Hz|kHz|MHz|GHz|%|％)"
)
CITE_TOKEN = re.compile(r"\[\s*\d+(?:\s*[-–—,;]\s*\d+)*\s*\]")
FIG_TOKEN = re.compile(
    r"(?i)(?:Fig(?:ure)?s?\.?|Tables?|Schemes?|Eq(?:uation)?s?\.?|图|表|方案|公式|方程)"
    r"\s*[.:：]?\s*\(?\s*[0-9A-Za-z]+"
)

# Word-level English cues. "about" only counts when it hedges a number.
EN_NEG = re.compile(
    r"\b(?:not|no|never|neither|nor|without|cannot|can't|don't|doesn't|didn't|"
    r"wasn't|weren't|isn't|aren't|won't|wouldn't|shouldn't|couldn't|"
    r"no longer|none|nobody|nothing|nowhere|hardly|scarcely)\b|"
    r"\b(?:is|are|was|were|do|does|did|can|could|has|have|had)\s+not\b",
    re.I,
)
ZH_NEG = re.compile(
    r"不|未|无|非|没有|并非|绝不|未能|无法|不宜|勿|不是|不再|尚未|并不|未予|未被|不曾"
)
EN_HEDGE = re.compile(
    r"\b(?:may|might|could|possibly|perhaps|likely|unlikely|apparently|"
    r"seemingly|presumably|approximately|roughly|potentially|putative|"
    r"preliminary|arguably|reportedly)\b|"
    r"\babout\s+[+-]?\d|"
    r"\bca\.\s*\d|"
    r"\bsuggest(?:s|ed|ing)?\b|"
    r"\bappear(?:s|ed|ing)?\s+to\b|"
    r"\bseem(?:s|ed)?\s+to\b|"
    r"\btend(?:s|ed)?\s+to\b",
    re.I,
)
ZH_HEDGE = re.compile(
    r"可能|似乎|大约|约为|约有|约在|或许|大概|近乎|倾向于|初步|潜在|"
    r"据估计|暗示|显得|近于|左右"
)
EN_CONCESSION = re.compile(
    r"\b(?:although|though|however|nevertheless|nonetheless|despite|"
    r"in spite of|whereas|even though|even if)\b",
    re.I,
)
ZH_CONCESSION = re.compile(
    r"尽管|虽然|虽则|然而|但是|不过|即便|即使|尽管如此"
)
EN_CAUSAL = re.compile(
    r"\b(?:therefore|thus|hence|because|consequently|thereby|"
    r"as a result|due to|owing to)\b",
    re.I,
)
ZH_CAUSAL = re.compile(
    r"因此|所以|因为|因而|从而|由于|故而|以至于"
)

MARKUP = re.compile(r"\[\[(UNCERTAIN|UNTRANSLATED|CONFLICT):")


def normalize_number(token: str) -> str:
    t = (token or "").replace(",", "").replace("−", "-").replace(" ", "")
    t = t.replace("×10^", "e").replace("x10^", "e").replace("×10", "e")
    return t


def normalize_unit(token: str) -> str:
    t = (token or "").replace("µ", "μ").replace("％", "%").replace("℃", "°C").replace("⁻¹", "-1")
    return t


def numbers_in(text: str) -> list[str]:
    return [m.group(0) for m in NUM_TOKEN.finditer(text or "")]


def units_in(text: str) -> list[str]:
    return [m.group(0) for m in UNIT_TOKEN.finditer(text or "")]


def citations_in(text: str) -> list[str]:
    return [m.group(0) for m in CITE_TOKEN.finditer(text or "")]


def fig_refs_in(text: str) -> list[str]:
    return [m.group(0) for m in FIG_TOKEN.finditer(text or "")]


def missing_numbers(source: str, target: str) -> list[str]:
    have = {normalize_number(n) for n in numbers_in(target)}
    missing = []
    for n in numbers_in(source):
        key = normalize_number(n)
        if key not in have:
            missing.append(n)
    return missing


def missing_units(source: str, target: str) -> list[str]:
    tgt = target or ""
    have = {normalize_unit(u) for u in units_in(tgt)}
    # also accept the raw form and common typographic variants already in tgt
    missing = []
    for u in units_in(source):
        nu = normalize_unit(u)
        if nu in have:
            continue
        if u in tgt or nu in tgt or u.replace("μ", "µ") in tgt:
            continue
        # '%' sometimes written as “百分之” next to the number; still require the sign
        # unless the typographic full-width form is present (already handled).
        missing.append(u)
    return missing


def fig_ident(tok: str) -> str:
    m = re.search(r"([0-9A-Za-z]+)\s*\)?$", (tok or "").strip())
    return m.group(1) if m else (tok or "")


def missing_fig_refs(source: str, target: str) -> list[str]:
    missing = []
    tgt = target or ""
    for tok in fig_refs_in(source):
        ident = fig_ident(tok)
        if ident and ident in tgt:
            continue
        if tok in tgt:
            continue
        missing.append(tok)
    return missing


def missing_citations(source: str, target: str) -> list[str]:
    tgt = re.sub(r"\s+", "", target or "")
    missing = []
    for tok in citations_in(source):
        compact = re.sub(r"\s+", "", tok)
        if compact not in tgt and tok not in (target or ""):
            missing.append(tok)
    return missing


def detect_cues(text: str) -> dict[str, bool]:
    t = text or ""
    return {
        "negation": bool(EN_NEG.search(t) or ZH_NEG.search(t)),
        "hedge": bool(EN_HEDGE.search(t) or ZH_HEDGE.search(t)),
        "concession": bool(EN_CONCESSION.search(t) or ZH_CONCESSION.search(t)),
        "causal": bool(EN_CAUSAL.search(t) or ZH_CAUSAL.search(t)),
    }


def cue_labels(cues: dict[str, bool]) -> list[str]:
    order = ("negation", "hedge", "concession", "causal")
    return [k for k in order if cues.get(k)]


def missing_cues(source: str, target: str) -> list[str]:
    """Return cue names present in the source but not visible in the target.

    Marks such as [[UNCERTAIN: ...]] count as an honest acknowledgement, so
    those units are not flagged.
    """
    if MARKUP.search(target or ""):
        return []
    src = detect_cues(source)
    tgt = detect_cues(target)
    return [name for name, present in src.items() if present and not tgt.get(name)]


def preserve_list(source: str) -> dict[str, list[str]]:
    return {
        "numbers": numbers_in(source),
        "units": units_in(source),
        "citations": citations_in(source),
        "fig_refs": fig_refs_in(source),
        "cues": cue_labels(detect_cues(source)),
    }


def number_unit_phrases(source: str) -> list[str]:
    """Return source phrases like '12.4 μmol h-1' or '6.8%'."""
    phrases = []
    for num in NUM_TOKEN.finditer(source or ""):
        cursor = num.end()
        units = []
        while True:
            rest = source[cursor:]
            m = re.match(r"(\s*)(" + UNIT_TOKEN.pattern + ")", rest)
            if not m:
                break
            units.append(m.group(2))
            cursor += len(m.group(0))
        if units:
            phrases.append(source[num.start():cursor])
    return phrases


def restore_number_unit_phrases(target: str, source: str) -> str:
    """If a source number survived in the target but its unit phrase did not, put the phrase back."""
    tgt = target or ""
    for phrase in number_unit_phrases(source):
        compact = re.sub(r"\s+", "", phrase).replace("µ", "μ").replace("％", "%")
        compact_tgt = re.sub(r"\s+", "", tgt).replace("µ", "μ").replace("％", "%")
        if compact in compact_tgt:
            continue
        m = NUM_TOKEN.match(phrase)
        if not m:
            continue
        number = m.group(0)
        if number not in tgt:
            continue
        new, n = re.subn(re.escape(number), phrase, tgt, count=1)
        if n:
            tgt = new
    return tgt


def insert_unit_after_number(target: str, unit: str, source: str) -> str | None:
    """If the number that precedes this unit in the source is in the target, restore the full phrase."""
    restored = restore_number_unit_phrases(target, source)
    if restored != (target or ""):
        return restored
    return None

def append_token(target: str, token: str) -> str:
    t = (target or "").rstrip()
    if not t:
        return token
    return t + " " + token


def source_span(
    file: str,
    page_start: int | None,
    page_end: int | None,
    para_ids: list[str],
    source: str,
    page_text: str = "",
) -> dict[str, Any]:
    excerpt = source if len(source or "") <= 240 else (source[:237] + "...")
    start = None
    src = source or ""
    page = page_text or ""
    if src and page:
        idx = page.find(src)
        if idx < 0:
            compact_page = re.sub(r"\s+", " ", page)
            compact_src = re.sub(r"\s+", " ", src)
            idx2 = compact_page.find(compact_src[: min(80, len(compact_src))])
            idx = idx2 if idx2 >= 0 else idx
        if idx >= 0:
            start = idx
    return {
        "file": file or "",
        "page_start": page_start,
        "page_end": page_end,
        "para_ids": list(para_ids or []),
        "char_start": start,
        "char_end": (start + len(src)) if start is not None else None,
        "excerpt": excerpt,
    }
