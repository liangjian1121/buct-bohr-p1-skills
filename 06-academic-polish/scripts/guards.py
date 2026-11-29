#!/usr/bin/env python3
"""Extract and verify protected spans: math, citations, cross-refs, numbers/units, hedges.

Comparisons use language-agnostic bags so a translation can be checked for
claim-strength and data preservation even when sentence wording changes.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any


# ---------------------------------------------------------------------------
# Patterns
# ---------------------------------------------------------------------------

MATH_PATTERNS = [
    re.compile(r"\$\$.*?\$\$", re.S),
    re.compile(r"\$[^$\n]+\$"),
    re.compile(r"\\\((?:\\.|[^\\])+?\\\)"),
    re.compile(r"\\\[(?:\\.|[^\\])+?\\\]"),
    re.compile(r"\\begin\{(equation|align|alignat|multline|gather|eqnarray)\*?\}.*?\\end\{\1\*?\}", re.S),
]

URL_RE = re.compile(r"https?://[^\s)\]>]+|doi:\s*\S+|10\.\d{4,9}/[^\s)\]>]+", re.I)

# Numeric citations, cite commands, author-year parentheses.
CITE_PATTERNS = [
    re.compile(r"\\cite[a-zA-Z]*\*?(?:\[[^\]]*\]){0,2}\{[^}]+\}"),
    re.compile(r"\[@[^\]]+\]"),
    re.compile(r"\[(?:\d{1,3}(?:\s*[–\-−~至]\s*\d{1,3})?(?:\s*,\s*\d{1,3}(?:\s*[–\-−~至]\s*\d{1,3})?)*)\]"),
    re.compile(r"（(?:[\u4e00-\u9fffA-Za-z][\u4e00-\u9fffA-Za-z\s,.;，、.&]*?)(?:，|,)?\s*\d{4}[a-z]?[^）]{0,40}）"),
    re.compile(
        r"\((?:[A-Z][A-Za-z\-]+(?:\s+et\s+al\.)?(?:\s+(?:and|&)\s+[A-Z][A-Za-z\-]+)?,?\s*\d{4}[a-z]?"
        r"(?:\s*[;,]\s*[A-Z][A-Za-z\-]+(?:\s+et\s+al\.)?,?\s*\d{4}[a-z]?)*\s*)\)"
    ),
]

CROSSREF_PATTERNS = [
    re.compile(r"\\(?:ref|autoref|cref|Cref|eqref|pageref)\{[^}]+\}"),
    re.compile(
        r"\b(?:Supplementary\s+)?(?:Fig(?:ure)?s?|Tab(?:le)?s?|Eq(?:uation)?s?|Schemes?|Charts?|"
        r"Sections?|Appendices|Appendix|Chapters?|Supp(?:lementary)?\s+(?:Fig(?:ure)?|Table)s?)\.?\s*"
        r"(?:S?\d+[A-Za-z]?|S?[A-Z])(?:\s*[–\-&,and]+\s*S?\d+[A-Za-z]?)*",
        re.I,
    ),
    re.compile(r"（?(?:补充)?(?:图|表|式|方程|方案|附录|章|节)\s*S?\d+[A-Za-z]?[）)]?(?:\s*[~\-–至和及、,，]\s*S?\d+[A-Za-z]?)*"),
    re.compile(r"\b(?:Fig|Tab|Eq|Sec|Ch)\.?\s*S?\d+[A-Za-z]?\b", re.I),
]

UNIT = (
    r"(?:°C|℃|°F|℉|K|"
    r"GPa|MPa|kPa|Pa|"
    r"kJ|MJ|J|meV|eV|"
    r"mV|kV|V|mA|μA|uA|A|"
    r"mW|kW|W|GHz|MHz|kHz|Hz|rpm|"
    r"wt%|vol%|mol%|at%|atom%|"
    r"mmol\s*g\s*(?:\^-1|^{-1}|-1)|"
    r"mg\s*g\s*(?:\^-1|^{-1}|-1)|"
    r"mol\s*[·.]?\s*L\s*(?:\^-1|^{-1}|-1)|mol\s*L-1|"
    r"mmol|μmol|umol|nmol|mol|"
    r"mM|μM|uM|nM|M(?![A-Za-z])|"
    r"kg|mg|μg|ug|ng|pg|g|"
    r"mL|μL|uL|nL|L|"
    r"cm\^?2|mm\^?2|m\^?2|cm\^?3|mm\^?3|m\^?3|"
    r"μm|um|nm|pm|Å|mm|cm|"
    r"ms|μs|us|ns|ps|min|hr|"
    r"mAh|Ah|"
    r"bar|torr|atm|ppm|ppb|ppt|kDa|Da|bp|kbp|cP|Ω|ohm|%|‰|"
    r"m(?![A-Za-z])|h(?![A-Za-z])|s(?![A-Za-z]))"
)

NUM_BODY = r"(?:[+-]?\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?:[eE][+-]?\d+)?(?:\s*[×xX]\s*10\s*(?:\^|\*\*)?\s*\{?[-+]?\d+\}?)?"

# Do not use IGNORECASE: "M" (molar) must not swallow "mmol" or "MPa".
# Lookbehind avoids ASCII letters/digits only, so 至42.5% still matches.
NUMBER_UNIT_RE = re.compile(
    rf"(?<![A-Za-z0-9.])({NUM_BODY})(?:\s*([–\-−~至到])\s*({NUM_BODY}))?(?:\s*({UNIT}))?"
)

# Hedge / modality  / quantifier / causal language, grouped by claim-strength class.
# Do not move a claim up or down this scale during polishing or translation.
HEDGE_CLASSES: dict[str, list[str]] = {
    "possibility": [
        r"\bmay\b", r"\bmight\b", r"\bcould\b", r"\bpossibly\b", r"\bperhaps\b",
        r"\bpotential(?:ly)?\b", r"\bmaybe\b",
        "有可能", "可能", "或许", "也许", "说不定",
    ],
    "appearance": [
        r"\bappears?\s+to\b", r"\bappeared\s+to\b", r"\bseems?\s+to\b", r"\bseemed\s+to\b",
        r"\bapparently\b", r"\bseemingly\b",
        "似乎", "看上去", "显得", "看上去像",
    ],
    "tendency": [
        r"\btend(?:s|ed)?\s+to\b", r"\blikely\b", r"\bunlikely\b", r"\bprobably\b",
        "往往", "倾向于", "很可能", "不太可能", "大概",
    ],
    "suggest": [
        r"\bsuggest(?:s|ed|ing)?\b", r"\bimplication(?:s)?\b", r"\bimply\b", r"\bimplies\b", r"\bimplied\b",
        "提示", "暗示", "意味着",
    ],
    "indicate": [
        r"\bindicat(?:e|es|ed|ing)\b",
        "表明", "显示出", "显示",
    ],
    "consistent": [
        r"\bconsistent\s+with\b", r"\bin\s+line\s+with\b", r"\bcompatible\s+with\b",
        "与此相符", "与之相符", "与.{0,12}一致", "相一致",
    ],
    "associate": [
        r"\bassociat(?:ed|ion)\s+with\b", r"\bcorrelat(?:ed|ion)\s+with\b", r"\brelated\s+to\b",
        "与.{0,12}相关", "相关联", "有关",
    ],
    "show": [
        r"\bshow(?:s|ed|n|ing)?\b", r"\breveal(?:s|ed|ing)?\b",
        "说明", "揭示",
    ],
    "demonstrate": [
        r"\bdemonstrat(?:e|es|ed|ing)\b",
        "论证了", "论证",
    ],
    "confirm": [
        r"\bconfirm(?:s|ed|ing)?\b", r"\bsupport(?:s|ed|ing)?\b",
        "证实", "确认", "支持了",
    ],
    "prove": [
        r"\bprov(?:e|es|ed|ing)\b", r"\bestablish(?:es|ed|ing)?\b",
        "证明了", "证明", "确立了",
    ],
    "cause": [
        r"\bcaus(?:e|es|ed|ing)\b", r"\bled\s+to\b", r"\bleads?\s+to\b", r"\bresult(?:s|ed)?\s+in\b",
        r"\bdue\s+to\b", r"\bowing\s+to\b",
        "导致", "引起", "造成", "使得", "源于", "归因于",
    ],
    "approx": [
        r"\bapproximately\b", r"\bapprox\.?\b", r"\broughly\b", r"\babout\s+(?:[\d~≈]|the\s+\d)", r"\baround\s+[\d~≈]",
        r"\bca\.\b", r"\bnearly\b", r"\balmost\b", r"~", r"≈",
        "大约", "约为", "约等于", "左右", "将近", "近似",
    ],
    "lower_bound": [
        r"\bat\s+least\b", r"\bno\s+less\s+than\b", r"\bmore\s+than\b", r"\bgreater\s+than\b",
        "至少", "不少于", "大于", "超过", "高达",
    ],
    "upper_bound": [
        r"\bat\s+most\b", r"\bno\s+more\s+than\b", r"\bless\s+than\b", r"\bup\s+to\b",
        "至多", "不超过", "小于", "低于", "不足",
    ],
    "only": [
        r"\bonly\b", r"\bsolely\b", r"\bmerely\b",
        "仅仅", "只有", "仅有",
    ],
    "negation": [
        r"\bnot\b", r"(?<![A-Za-z.])no(?![A-Za-z.])", r"\bneither\b", r"\bnever\b", r"\bcannot\b", r"\bcan't\b",
        r"\bfailed\s+to\b", r"\bwithout\b", r"\bnon-\w+", r"\bdon't\b", r"\bdoesn't\b", r"\bdidn't\b", r"\bisn't\b", r"\baren't\b", r"\bwasn't\b", r"\bweren't\b", r"\bwon't\b", r"\bwouldn't\b",
        "未能", "无法", "并非", "没有", "不是", "不会", "不能",
    ],
    "universal": [
        r"\ball\b", r"\balways\b", r"\bevery\b", r"\beverything\b", r"\bnone\b", r"\bnever\b",
        r"\bcompletely\b", r"\bentirely\b", r"\bfully\b",
        "所有", "全部", "总是", "从不", "完全", "无一",
    ],
    "partial": [
        r"\bsome\b", r"\bmany\b", r"\bmost\b", r"\bseveral\b", r"\bfew\b", r"\bvarious\b",
        r"\boften\b", r"\bsometimes\b", r"\brarely\b",
        "部分", "一些", "某些", "多数", "大多数", "少数", "个别", "常常", "有时",
    ],
    "significant": [
        r"\bhighly\s+significant\b", r"\bvery\s+significant\b", r"\bsignificant(?:ly)?\b",
        "极显著", "非常显著", "显著",
    ],
}

# Compiled later, longer phrases first within each class.
_COMPILED_HEDGES: list[tuple[str, re.Pattern[str], str]] = []


def _compile_hedges() -> None:
    if _COMPILED_HEDGES:
        return
    items: list[tuple[str, str]] = []
    for cls, pats in HEDGE_CLASSES.items():
        for p in pats:
            items.append((cls, p))
    items.sort(key=lambda x: len(x[1].replace(r"\b", "").replace(r"\s+", " ")), reverse=True)
    for cls, p in items:
        flags = 0 if re.search(r"[\u4e00-\u9fff]", p) else re.I
        _COMPILED_HEDGES.append((cls, re.compile(p, flags), p))


# Words that should not be treated as the English hedge "about" in every context
# are still accepted; verification compares bags, so incidental uses should match
# if the polish is minimal.


def _span(kind: str, text: str, start: int, end: int, **extra: Any) -> dict[str, Any]:
    rec = {"kind": kind, "text": text[start:end], "start": start, "end": end}
    rec.update(extra)
    return rec


def _find_all(patterns: list[re.Pattern[str]], text: str, kind: str) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    occupied: list[tuple[int, int]] = []
    for pat in patterns:
        for m in pat.finditer(text):
            span = (m.start(), m.end())
            if any(not (span[1] <= a or span[0] >= b) for a, b in occupied):
                continue
            occupied.append(span)
            found.append(_span(kind, text, m.start(), m.end()))
    found.sort(key=lambda s: s["start"])
    return found


def extract_math(text: str) -> list[dict[str, Any]]:
    return _find_all(MATH_PATTERNS, text, "math")


def extract_urls(text: str) -> list[dict[str, Any]]:
    return _find_all([URL_RE], text, "url_doi")


def extract_citations(text: str) -> list[dict[str, Any]]:
    return _find_all(CITE_PATTERNS, text, "citation")


def extract_crossrefs(text: str) -> list[dict[str, Any]]:
    return _find_all(CROSSREF_PATTERNS, text, "crossref")


def normalize_number(raw: str) -> str:
    s = raw.strip().replace(",", "").replace(" ", "")
    s = s.replace("×", "x").replace("X", "x")
    s = re.sub(r"x10\^?\{?([+-]?\d+)\}?", lambda m: f"e{m.group(1)}", s, flags=re.I)
    s = re.sub(r"\*\*\{?([+-]?\d+)\}?", r"e\1", s)
    return s.lower()


def normalize_unit(raw: str) -> str:
    if not raw:
        return ""
    s = raw.strip()
    s = s.replace("℃", "°C").replace("℉", "°F").replace("μ", "u").replace("·", "")
    s = re.sub(r"\s+", "", s)
    s = s.replace("^{-1}", "-1").replace("^-1", "-1")
    return s.lower()


def normalize_crossref(raw: str) -> str:
    s = raw.strip()
    s = s.replace("（", "(").replace("）", ")")
    s = re.sub(r"\s+", "", s)
    mapping = {
        "figure": "fig", "figures": "fig", "figs": "fig", "fig.": "fig",
        "table": "tab", "tables": "tab", "tabs": "tab", "tab.": "tab",
        "equation": "eq", "equations": "eq", "eqs": "eq", "eq.": "eq",
        "section": "sec", "sections": "sec", "sec.": "sec",
        "scheme": "scheme", "appendix": "app",
        "图": "fig", "表": "tab", "式": "eq", "方程": "eq", "节": "sec", "章": "ch", "附录": "app", "方案": "scheme",
    }
    low = s.lower()
    for k, v in mapping.items():
        if low.startswith(k):
            rest = s[len(k):]
            return v + rest.lower()
    return low


def normalize_citation(raw: str) -> str:
    s = re.sub(r"\s+", "", raw.strip())
    s = s.replace("（", "(").replace("）", ")").replace("，", ",").replace("–", "-").replace("−", "-")
    return s.lower()


def _occupied_from(spans: list[dict[str, Any]]) -> list[tuple[int, int]]:
    return [(s["start"], s["end"]) for s in spans]


def _overlaps(start: int, end: int, occupied: list[tuple[int, int]]) -> bool:
    return any(not (end <= a or start >= b) for a, b in occupied)


def extract_numbers(text: str, occupied: list[tuple[int, int]] | None = None) -> list[dict[str, Any]]:
    occupied = list(occupied or [])
    found: list[dict[str, Any]] = []
    for m in NUMBER_UNIT_RE.finditer(text):
        if _overlaps(m.start(), m.end(), occupied):
            continue
        a, sep, b, unit = m.group(1), m.group(2), m.group(3), m.group(4) or ""
        rec = _span(
            "number",
            text,
            m.start(),
            m.end(),
            value=normalize_number(a),
            value_end=normalize_number(b) if b else "",
            unit=normalize_unit(unit),
            range_sep=sep or "",
        )
        found.append(rec)
        occupied.append((m.start(), m.end()))
    return found


def extract_hedges(text: str, occupied: list[tuple[int, int]] | None = None) -> list[dict[str, Any]]:
    _compile_hedges()
    occupied = list(occupied or [])
    found: list[dict[str, Any]] = []
    for cls, pat, _raw in _COMPILED_HEDGES:
        for m in pat.finditer(text):
            if _overlaps(m.start(), m.end(), occupied):
                continue
            # Avoid treating the article/preposition "a" etc.; patterns already use boundaries.
            rec = _span("hedge", text, m.start(), m.end(), hedge_class=cls)
            found.append(rec)
            occupied.append((m.start(), m.end()))
    found.sort(key=lambda s: s["start"])
    return found


def extract_all(text: str) -> dict[str, list[dict[str, Any]]]:
    math = extract_math(text)
    urls = extract_urls(text)
    cites = extract_citations(text)
    refs = extract_crossrefs(text)
    occupied = _occupied_from(math + urls + cites + refs)
    numbers = extract_numbers(text, occupied)
    # Hedges may legally appear near numbers ("approximately 3.0"); do not mask numbers for hedges.
    # Do mask math/citations so we do not parse cite authors as hedges.
    hedges = extract_hedges(text, _occupied_from(math + urls + cites))
    return {
        "math": math,
        "url_doi": urls,
        "citation": cites,
        "crossref": refs,
        "number": numbers,
        "hedge": hedges,
    }


def bag_of(spans: list[dict[str, Any]], kind: str) -> Counter[str]:
    keys: list[str] = []
    for s in spans:
        if kind == "number":
            key = s.get("value", "")
            if s.get("value_end"):
                key += ".." + s["value_end"]
            if s.get("unit"):
                key += "|" + s["unit"]
        elif kind == "hedge":
            key = s.get("hedge_class", "") + ":" + re.sub(r"\s+", " ", s.get("text", "")).strip().lower()
        elif kind == "crossref":
            key = normalize_crossref(s.get("text", ""))
        elif kind == "citation":
            key = normalize_citation(s.get("text", ""))
        else:
            key = re.sub(r"\s+", "", s.get("text", "")).strip()
        if key:
            keys.append(key)
    return Counter(keys)


# Class-level bag for hedges, used especially in translation.
def hedge_class_bag(spans: list[dict[str, Any]]) -> Counter[str]:
    return Counter(s.get("hedge_class", "") for s in spans if s.get("hedge_class"))


HEDGE_STRENGTH = {
    "possibility": 1,
    "appearance": 2,
    "tendency": 3,
    "suggest": 4,
    "indicate": 5,
    "consistent": 5,
    "associate": 5,
    "show": 6,
    "demonstrate": 7,
    "confirm": 8,
    "prove": 9,
    "cause": 8,
}


def compare_extracts(
    original: dict[str, list[dict[str, Any]]],
    revised: dict[str, list[dict[str, Any]]],
    translation_mode: bool = False,
) -> dict[str, Any]:
    report: dict[str, Any] = {"translation_mode": translation_mode, "categories": {}, "issues": []}
    for kind in ("math", "url_doi", "citation", "crossref", "number", "hedge"):
        before = bag_of(original.get(kind, []), kind)
        after = bag_of(revised.get(kind, []), kind)
        missing = list((before - after).elements())
        added = list((after - before).elements())
        cat = {
            "original_count": sum(before.values()),
            "revised_count": sum(after.values()),
            "missing": missing,
            "added": added,
        }
        if kind == "hedge":
            bcls = hedge_class_bag(original.get(kind, []))
            acls = hedge_class_bag(revised.get(kind, []))
            cat["class_original"] = dict(bcls)
            cat["class_revised"] = dict(acls)
            cat["class_missing"] = dict(bcls - acls)
            cat["class_added"] = dict(acls - bcls)
            # In translation mode, compare classes rather than surface forms.
            if translation_mode:
                cat["missing"] = [f"{k}×{v}" for k, v in (bcls - acls).items()]
                cat["added"] = [f"{k}×{v}" for k, v in (acls - bcls).items()]
        report["categories"][kind] = cat

        if kind == "hedge" and translation_mode:
            if cat["class_missing"] or cat["class_added"]:
                report["issues"].append(
                    {
                        "kind": "hedge_class_shift",
                        "severity": "error",
                        "message": "限定强度类别发生变化",
                        "missing_classes": cat["class_missing"],
                        "added_classes": cat["class_added"],
                    }
                )
        elif kind == "hedge":
            # Surface-form changes within the same class are notes; class shifts are errors.
            if cat["class_missing"] or cat["class_added"]:
                report["issues"].append(
                    {
                        "kind": "hedge_class_shift",
                        "severity": "error",
                        "message": "限定词/情态强度被加强或削弱，或否定/量词范围改变",
                        "missing_classes": cat["class_missing"],
                        "added_classes": cat["class_added"],
                    }
                )
            elif missing or added:
                report["issues"].append(
                    {
                        "kind": "hedge_rephrase",
                        "severity": "note",
                        "message": "限定词表面形式改变但类别未变，请确认强度仍一致",
                        "missing": missing,
                        "added": added,
                    }
                )
        else:
            # Math must match exactly (whitespace-normalized already in bag).
            # Citations, numbers, cross-refs, dois: missing is an error; added may be a warning
            # (e.g. a typo fix that introduces a second mention is unusual).
            if missing:
                report["issues"].append(
                    {
                        "kind": f"{kind}_missing",
                        "severity": "error",
                        "message": f"原文中的{kind}在改稿中缺失或被改写",
                        "missing": missing,
                    }
                )
            if added and kind in {"number", "citation", "crossref", "math", "url_doi"}:
                report["issues"].append(
                    {
                        "kind": f"{kind}_added",
                        "severity": "warning",
                        "message": f"改稿新增了原文没有的{kind}，请确认并非编造",
                        "added": added,
                    }
                )
    return report


def extract_file(path: Path) -> dict[str, list[dict[str, Any]]]:
    text = path.read_text(encoding="utf-8")
    return extract_all(text)


def main() -> int:
    parser = argparse.ArgumentParser(description="Extract or verify protected academic spans.")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_ex = sub.add_parser("extract", help="Extract guards from a text file")
    p_ex.add_argument("--in", dest="src", required=True)
    p_ex.add_argument("--out", required=True)
    p_vf = sub.add_parser("verify", help="Compare original and revised guards")
    p_vf.add_argument("--original", required=True)
    p_vf.add_argument("--revised", required=True)
    p_vf.add_argument("--out", required=True)
    p_vf.add_argument("--translation", action="store_true")
    args = parser.parse_args()

    if args.cmd == "extract":
        text = Path(args.src).read_text(encoding="utf-8")
        data = extract_all(text)
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"wrote {args.out}")
        return 0

    orig = Path(args.original).read_text(encoding="utf-8")
    rev = Path(args.revised).read_text(encoding="utf-8")
    report = compare_extracts(extract_all(orig), extract_all(rev), translation_mode=args.translation)
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    errors = [i for i in report["issues"] if i.get("severity") == "error"]
    print(f"wrote {args.out}; issues={len(report['issues'])} errors={len(errors)}")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
