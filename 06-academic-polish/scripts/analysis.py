#!/usr/bin/env python3
"""Sentence-level diffs, change-log drafting, and terminology consistency.

These helpers do not invent polished prose. They align original and revised
sentences, draft 原文/改文 records, and report term variants. The agent must
fill change_type and reason, and must apply term choices.
"""
from __future__ import annotations

import argparse
import json
import re
import unicodedata
from collections import defaultdict
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any


CHANGE_TYPES = (
    "grammar",
    "syntax",
    "collocation",
    "punctuation",
    "spelling",
    "terminology",
    "register",
    "clarity",
    "chinglish",
    "consistency",
    "translation",
    "structure",
    "other",
    "no-change",
)

ABBREV_END = {
    "fig", "figs", "figure", "tab", "tabs", "table", "eq", "eqs", "eqn",
    "ref", "refs", "dr", "prof", "vs", "cf", "al", "etc", "approx", "no",
    "pp", "vol", "vols", "ed", "eds", "ca", "inc", "jr", "sr", "st", "rd",
    "mr", "ms", "mrs", "dept", "univ", "assoc", "diam", "temp", "conc",
}


def split_paragraphs(text: str) -> list[str]:
    parts = re.split(r"\n\s*\n", text.replace("\r\n", "\n"))
    return [p.strip() for p in parts if p.strip()]


def _is_abbrev(prefix: str) -> bool:
    word = re.split(r"\s+", prefix.strip())[-1] if prefix.strip() else ""
    word = re.sub(r"[^A-Za-z]+$", "", word)
    if word.lower().rstrip(".") in ABBREV_END:
        return True
    if word in {"i.e", "e.g", "et al", "al"}:
        return True
    if re.fullmatch(r"[A-Z]", word):
        return True
    return False


def split_sentences(text: str) -> list[str]:
    """Split English and Chinese sentences without breaking common abbreviations."""
    text = text.replace("\r\n", "\n").strip()
    if not text:
        return []
    sentences: list[str] = []
    buf: list[str] = []
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        buf.append(ch)
        end = False
        if ch in "。！？；":
            end = True
        elif ch in ".!?":
            nxt = text[i + 1] if i + 1 < n else ""
            if nxt == "":
                end = True
            elif nxt in " \n\t\"'”’)]}" or ("\u4e00" <= nxt <= "\u9fff"):
                prefix = "".join(buf[:-1])
                if ch == "." and _is_abbrev(prefix):
                    end = False
                else:
                    end = True
        if end:
            sent = "".join(buf).strip()
            if sent:
                sentences.append(sent)
            buf = []
            while i + 1 < n and text[i + 1] in " \t":
                i += 1
        i += 1
    tail = "".join(buf).strip()
    if tail:
        sentences.append(tail)
    return sentences


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFKC", s)
    s = re.sub(r"\s+", " ", s).strip().lower()
    return s


def align_sentences(original: list[str], revised: list[str], threshold: float = 0.52) -> list[dict[str, Any]]:
    """Align two sentence lists. Records may be equal, edited, split, merged, deleted, or inserted."""
    used_r: set[int] = set()
    records: list[dict[str, Any]] = []
    matcher = SequenceMatcher(a=[_norm(s) for s in original], b=[_norm(s) for s in revised], autojunk=False)
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            for k in range(i2 - i1):
                records.append(_rec(original[i1 + k], revised[j1 + k], "equal", 1.0))
                used_r.add(j1 + k)
            continue
        if tag == "delete":
            for i in range(i1, i2):
                records.append(_rec(original[i], "", "deleted", 0.0))
            continue
        if tag == "insert":
            for j in range(j1, j2):
                records.append(_rec("", revised[j], "inserted", 0.0))
                used_r.add(j)
            continue
        # replace: try pairwise best match inside the block
        left = list(range(i1, i2))
        right = list(range(j1, j2))
        if len(left) == 1 and len(right) > 1:
            records.append(_rec(original[left[0]], " ".join(revised[j] for j in right), "split", _ratio(original[left[0]], " ".join(revised[j] for j in right))))
            used_r.update(right)
            continue
        if len(left) > 1 and len(right) == 1:
            records.append(_rec(" ".join(original[i] for i in left), revised[right[0]], "merged", _ratio(" ".join(original[i] for i in left), revised[right[0]])))
            used_r.update(right)
            continue
        # greedy pairwise
        pairs: list[tuple[float, int, int]] = []
        for i in left:
            for j in right:
                pairs.append((_ratio(original[i], revised[j]), i, j))
        pairs.sort(reverse=True)
        taken_i, taken_j = set(), set()
        for score, i, j in pairs:
            if i in taken_i or j in taken_j:
                continue
            if score >= threshold:
                records.append(_rec(original[i], revised[j], "edited" if score < 0.999 else "equal", score))
                taken_i.add(i)
                taken_j.add(j)
                used_r.add(j)
        for i in left:
            if i not in taken_i:
                records.append(_rec(original[i], "", "deleted", 0.0))
        for j in right:
            if j not in taken_j:
                records.append(_rec("", revised[j], "inserted", 0.0))
                used_r.add(j)
    # stable-ish order: by original position then inserted
    def sort_key(r: dict[str, Any]) -> tuple[int, int]:
        return (0 if r["original"] else 1, -len(r["original"]))
    # keep opcode order already roughly sequential
    return records


def _ratio(a: str, b: str) -> float:
    return SequenceMatcher(None, _norm(a), _norm(b), autojunk=False).ratio()


def _rec(original: str, revised: str, op: str, score: float) -> dict[str, Any]:
    rec: dict[str, Any] = {
        "original": original,
        "revised": revised,
        "alignment": op,
        "similarity": round(score, 4),
        "change_type": "no-change" if op == "equal" else "",
        "reason": "" if op != "equal" else "未改动",
    }
    if op == "inserted":
        rec["flags"] = ["possible_invented_content"]
    elif op == "deleted":
        rec["flags"] = ["possible_dropped_content"]
    elif op in {"edited", "split", "merged"} and score < 0.35:
        rec["flags"] = ["low_similarity_alignment"]
    else:
        rec["flags"] = []
    return rec


def draft_changelog(original_text: str, revised_text: str, annotations: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    orig = split_sentences(original_text)
    rev = split_sentences(revised_text)
    records = align_sentences(orig, rev)
    if annotations:
        records = merge_annotations(records, annotations)
    for i, rec in enumerate(records, 1):
        rec["index"] = i
    return records


def merge_annotations(records: list[dict[str, Any]], annotations: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Copy change_type/reason from agent annotations when the original sentence matches."""
    by_orig: dict[str, list[dict[str, Any]]] = defaultdict(list)
    by_pair: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for ann in annotations:
        if not isinstance(ann, dict):
            continue
        o = (ann.get("original") or ann.get("原文") or "").strip()
        r = (ann.get("revised") or ann.get("改文") or "").strip()
        if o:
            by_orig[_norm(o)].append(ann)
        if o or r:
            by_pair[(_norm(o), _norm(r))].append(ann)
    used: set[int] = set()
    for rec in records:
        o = _norm(rec["original"])
        r = _norm(rec["revised"])
        cand = by_pair.get((o, r)) or by_orig.get(o) or []
        for ann in cand:
            ident = id(ann)
            if ident in used:
                continue
            ctype = (ann.get("change_type") or ann.get("修改类型") or "").strip()
            reason = (ann.get("reason") or ann.get("理由") or "").strip()
            if ctype:
                rec["change_type"] = ctype
            if reason:
                rec["reason"] = reason
            used.add(ident)
            break
    return records


def changelog_markdown(records: list[dict[str, Any]]) -> str:
    lines = [
        "# 修改清单",
        "",
        "每一处有效修改都应包含原文、改文、修改类型与理由，便于他人判断这处该不该改。",
        "修改类型建议取值：`" + "` / `".join(CHANGE_TYPES) + "`。",
        "",
        "| 序号 | 原文 | 改文 | 修改类型 | 理由 | 对齐 |",
        "|------|------|------|----------|------|------|",
    ]
    for rec in records:
        if rec.get("alignment") == "equal":
            continue
        def cell(s: str) -> str:
            s = (s or "").replace("|", "\\|").replace("\n", " ")
            return s if s else "（空）"
        lines.append(
            "| {index} | {original} | {revised} | {change_type} | {reason} | {alignment} |".format(
                index=rec.get("index", ""),
                original=cell(rec.get("original", "")),
                revised=cell(rec.get("revised", "")),
                change_type=cell(rec.get("change_type", "")),
                reason=cell(rec.get("reason", "")),
                alignment=cell(rec.get("alignment", "")),
            )
        )
    if len(lines) == 6:
        lines.append("| — | （无句级改动） | （无句级改动） | no-change | 改稿与原文在分句后完全一致 | equal |")
    lines.append("")
    return "\n".join(lines)


def incomplete_records(records: list[dict[str, Any]]) -> list[int]:
    missing = []
    for rec in records:
        if rec.get("alignment") == "equal":
            continue
        ctype = (rec.get("change_type") or "").strip()
        reason = (rec.get("reason") or "").strip()
        if not ctype or ctype == "no-change" or not reason:
            missing.append(rec.get("index", -1))
    return missing


# -------------------- terminology --------------------

ABBR_DEF_RE = re.compile(
    r"([A-Za-z][A-Za-z0-9/\- ]{2,80}?)\s*[\(（]\s*([A-Z]{2,}[A-Za-z0-9\-]*)\s*[\)）]"
)
ABBR_TOKEN_RE = re.compile(r"\b[A-Z]{2,}[A-Z0-9\-]*\b")
HYPHEN_VARIANT_RE = re.compile(r"\b[A-Za-z][A-Za-z0-9]*-[A-Za-z0-9][A-Za-z0-9\-]*\b")


def load_glossary(path: Path | None) -> list[dict[str, str]]:
    if path is None or not path.is_file():
        return []
    text = path.read_text(encoding="utf-8")
    entries: list[dict[str, str]] = []
    if path.suffix.lower() == ".json":
        obj = json.loads(text)
        rows = obj if isinstance(obj, list) else obj.get("terms") or obj.get("glossary") or []
        for row in rows:
            if isinstance(row, dict):
                preferred = str(row.get("preferred") or row.get("term") or row.get("canonical") or "").strip()
                variants = row.get("variants") or row.get("aliases") or []
                if isinstance(variants, str):
                    variants = [v.strip() for v in re.split(r"[;,/]|，|、", variants) if v.strip()]
                if preferred:
                    entries.append({"preferred": preferred, "variants": [str(v) for v in variants], "note": str(row.get("note") or "")})
            elif isinstance(row, str) and row.strip():
                entries.append({"preferred": row.strip(), "variants": [], "note": ""})
        return entries
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        line = line.lstrip("-* ").strip()
        if "|" in line:
            parts = [p.strip() for p in line.split("|") if p.strip() and p.strip() != "---"]
            if len(parts) >= 2 and parts[0] not in {"preferred", "规范写法", "术语"}:
                entries.append({"preferred": parts[0], "variants": [x.strip() for x in re.split(r"[;,/]|，|、", parts[1]) if x.strip()], "note": parts[2] if len(parts) > 2 else ""})
        elif "=>" in line or "→" in line or "->" in line:
            line2 = line.replace("→", "=>").replace("->", "=>")
            left, right = [x.strip() for x in line2.split("=>", 1)]
            entries.append({"preferred": right or left, "variants": [v.strip() for v in re.split(r"[;,/]|，|、", left) if v.strip()], "note": ""})
    return entries


def extract_term_inventory(text: str, glossary: list[dict[str, str]] | None = None) -> dict[str, Any]:
    defs = [{"expansion": m.group(1).strip(), "abbr": m.group(2).strip(), "start": m.start()} for m in ABBR_DEF_RE.finditer(text)]
    abbrs = ABBR_TOKEN_RE.findall(text)
    hyphenated = HYPHEN_VARIANT_RE.findall(text)
    # Also collect closed-up and spaced counterparts when the hyphenated form exists.
    variants: dict[str, set[str]] = defaultdict(set)
    for h in hyphenated:
        closed = h.replace("-", "")
        spaced = h.replace("-", " ")
        key = closed.lower()
        variants[key].add(h)
        if re.search(r"\b" + re.escape(closed) + r"\b", text, re.I):
            variants[key].add(closed)
        if re.search(re.escape(spaced), text, re.I):
            variants[key].add(spaced)
    # Case variants of glossary terms and repeated multi-word English terms.
    multi = re.findall(r"\b(?:[A-Z][a-z0-9]+(?:[-][A-Za-z0-9]+)*)(?:\s+[A-Z][a-z0-9]+(?:[-][A-Za-z0-9]+)*)+\b", text)
    inventory = {
        "abbreviation_definitions": defs,
        "abbreviation_counts": dict(Counterish(abbrs)),
        "hyphen_variant_groups": {k: sorted(v) for k, v in variants.items() if len(v) > 1},
        "multiword_terms": dict(Counterish(multi)),
        "glossary": glossary or [],
    }
    return inventory


def Counterish(items: list[str]) -> dict[str, int]:
    c: dict[str, int] = {}
    for x in items:
        c[x] = c.get(x, 0) + 1
    return c


def compare_terminology(original_text: str, revised_text: str, glossary: list[dict[str, str]] | None = None) -> dict[str, Any]:
    inv_o = extract_term_inventory(original_text, glossary)
    inv_r = extract_term_inventory(revised_text, glossary)
    issues: list[dict[str, Any]] = []
    # Glossary: preferred should be used; residual variants after polish are issues.
    for entry in glossary or []:
        preferred = entry.get("preferred") or ""
        vars_ = [preferred] + list(entry.get("variants") or [])
        residual = []
        for v in entry.get("variants") or []:
            if not v:
                continue
            if _count_term(revised_text, v) and _norm(v) != _norm(preferred):
                residual.append({"variant": v, "count": _count_term(revised_text, v)})
        if residual:
            issues.append({"kind": "glossary_variant_remaining", "preferred": preferred, "residual": residual, "severity": "warning"})
        if preferred and _count_term(original_text, preferred) + sum(_count_term(original_text, v) for v in entry.get("variants") or []) > 0:
            if _count_term(revised_text, preferred) == 0 and any(_count_term(revised_text, v) for v in vars_):
                issues.append({"kind": "preferred_term_missing", "preferred": preferred, "severity": "error"})
    # Hyphen / spacing drift still present in the revised text.
    for key, group in inv_r.get("hyphen_variant_groups", {}).items():
        if len(group) > 1:
            issues.append({"kind": "hyphenation_inconsistent", "forms": group, "severity": "warning"})
    # Abbreviation first-use: if original defined an expansion (X (ABBR)), revised should keep a first definition if the abbr remains.
    orig_defs = {d["abbr"]: d["expansion"] for d in inv_o.get("abbreviation_definitions", [])}
    rev_defs = {d["abbr"]: d["expansion"] for d in inv_r.get("abbreviation_definitions", [])}
    for abbr, expansion in orig_defs.items():
        if abbr in (inv_r.get("abbreviation_counts") or {}) and abbr not in rev_defs:
            issues.append({"kind": "abbreviation_definition_dropped", "abbr": abbr, "expansion": expansion, "severity": "warning"})
    return {"original": inv_o, "revised": inv_r, "issues": issues}


def _count_term(text: str, term: str) -> int:
    term = term.strip()
    if not term:
        return 0
    if re.search(r"[A-Za-z]", term):
        pat = re.compile(r"\b" + re.escape(term) + r"\b", re.I)
    else:
        pat = re.compile(re.escape(term))
    return len(pat.findall(text))


def apply_glossary(text: str, glossary: list[dict[str, str]]) -> tuple[str, list[dict[str, Any]]]:
    """Replace exact variant forms with preferred terms. Does not touch unmatched text."""
    changes: list[dict[str, Any]] = []
    out = text
    # Longer variants first.
    ops: list[tuple[str, str]] = []
    for entry in glossary:
        preferred = (entry.get("preferred") or "").strip()
        if not preferred:
            continue
        for v in entry.get("variants") or []:
            v = (v or "").strip()
            if v and _norm(v) != _norm(preferred):
                ops.append((v, preferred))
    ops.sort(key=lambda x: len(x[0]), reverse=True)
    for variant, preferred in ops:
        if re.search(r"[A-Za-z]", variant):
            pat = re.compile(r"\b" + re.escape(variant) + r"\b")
        else:
            pat = re.compile(re.escape(variant))
        hits = pat.findall(out)
        if hits:
            out, n = pat.subn(preferred, out)
            changes.append({"original": variant, "revised": preferred, "count": n, "change_type": "terminology", "reason": "按术语表将异形写法统一为规范写法"})
    return out, changes


def edit_ratio(original: str, revised: str) -> float:
    if not original and not revised:
        return 0.0
    return 1.0 - SequenceMatcher(None, original, revised, autojunk=False).ratio()


def main() -> int:
    parser = argparse.ArgumentParser(description="Diff sentences or check terminology.")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_d = sub.add_parser("diff")
    p_d.add_argument("--original", required=True)
    p_d.add_argument("--revised", required=True)
    p_d.add_argument("--annotations", default="")
    p_d.add_argument("--out-json", required=True)
    p_d.add_argument("--out-md", default="")
    p_t = sub.add_parser("terms")
    p_t.add_argument("--original", required=True)
    p_t.add_argument("--revised", required=True)
    p_t.add_argument("--glossary", default="")
    p_t.add_argument("--out", required=True)
    p_a = sub.add_parser("apply-glossary")
    p_a.add_argument("--in", dest="src", required=True)
    p_a.add_argument("--glossary", required=True)
    p_a.add_argument("--out", required=True)
    p_a.add_argument("--changes", default="")
    args = parser.parse_args()
    if args.cmd == "diff":
        orig = Path(args.original).read_text(encoding="utf-8")
        rev = Path(args.revised).read_text(encoding="utf-8")
        anns = []
        if args.annotations:
            raw = Path(args.annotations).read_text(encoding="utf-8")
            obj = json.loads(raw)
            anns = obj if isinstance(obj, list) else obj.get("change_records") or obj.get("annotations") or []
        recs = draft_changelog(orig, rev, anns)
        Path(args.out_json).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out_json).write_text(json.dumps(recs, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        if args.out_md:
            Path(args.out_md).write_text(changelog_markdown(recs), encoding="utf-8")
        print(f"wrote {args.out_json}; records={len(recs)} incomplete={incomplete_records(recs)}")
        return 0
    if args.cmd == "terms":
        orig = Path(args.original).read_text(encoding="utf-8")
        rev = Path(args.revised).read_text(encoding="utf-8")
        gloss = load_glossary(Path(args.glossary)) if args.glossary else []
        report = compare_terminology(orig, rev, gloss)
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"wrote {args.out}; issues={len(report['issues'])}")
        return 0
    src = Path(args.src).read_text(encoding="utf-8")
    gloss = load_glossary(Path(args.glossary))
    out, changes = apply_glossary(src, gloss)
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(out if out.endswith("\n") else out + "\n", encoding="utf-8")
    if args.changes:
        Path(args.changes).write_text(json.dumps(changes, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {args.out}; replacements={sum(c['count'] for c in changes)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
