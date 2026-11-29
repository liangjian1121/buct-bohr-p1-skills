#!/usr/bin/env python3
"""Deduplicate a bibliography with explainable merge decisions."""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

# allow running from any cwd
sys.path.insert(0, str(Path(__file__).resolve().parent))

from biblib import (  # type: ignore
    dump_bibtex,
    entry_year,
    field,
    first_author_key,
    load_library_with_format,
    normalize_arxiv,
    normalize_doi,
    normalize_title,
    validate_doi_format,
)


def richness(entry: dict) -> int:
    keys = ("doi", "pages", "volume", "number", "journal", "publisher", "title", "author")
    return sum(1 for k in keys if field(entry, k))


def is_preprint(entry: dict) -> bool:
    blob = " ".join(
        [
            field(entry, "journal", "booktitle", "eprinttype", "archiveprefix", "note", "url"),
            entry.get("type") or "",
        ]
    ).lower()
    return any(s in blob for s in ("arxiv", "preprint", "biorxiv", "medrxiv", "ssrn"))


def pick_canonical(members: list[dict]) -> dict:
    formal = [e for e in members if field(e, "doi") and not is_preprint(e)]
    pool = formal or members
    return sorted(pool, key=lambda e: (-richness(e), e["id"]))[0]


def auto_cluster_key(entry: dict) -> tuple[str, str] | None:
    doi = normalize_doi(field(entry, "doi"))
    if doi:
        return ("doi", doi)
    arxiv = normalize_arxiv(
        " ".join([field(entry, "eprint", "note", "url", "archiveprefix", "journal")])
    )
    if arxiv:
        return ("arxiv", arxiv)
    title = normalize_title(field(entry, "title"))
    year = entry_year(entry)
    author = first_author_key(field(entry, "author"))
    if title and year and author:
        return ("title-year-author", f"{title}|{year}|{author}")
    return None


def journal_or_venue(entry: dict) -> str:
    return normalize_title(field(entry, "journal", "booktitle", "publisher"))


def can_auto_merge_tya(members: list[dict]) -> bool:
    if len(members) <= 1:
        return True
    # pairwise: at least one extra signal for the whole group vs canonical
    can = pick_canonical(members)
    for e in members:
        if e is can:
            continue
        extra = False
        if journal_or_venue(e) and journal_or_venue(e) == journal_or_venue(can):
            extra = True
        if field(e, "volume") and field(e, "volume") == field(can, "volume"):
            extra = True
        def names(x):
            return {p.strip().lower() for p in field(x, "author").replace(" and ", ";").split(";") if p.strip()}
        if len(names(e) & names(can)) >= 2:
            extra = True
        if is_preprint(e) != is_preprint(can):
            extra = True
        if not extra:
            return False
    return True




TRANSLATION_CUES = re.compile(
    r"英文题名|中文题名|英译|译自|译名|翻译题名|also published as|"
    r"english title|chinese title|translated title|translation of|"
    r"title in english|title in chinese",
    re.I,
)


def is_cjk_title(entry: dict) -> bool:
    return bool(re.search(r"[\u4e00-\u9fff]", field(entry, "title")))


def is_latin_title(entry: dict) -> bool:
    title = field(entry, "title")
    latin = len(re.findall(r"[A-Za-z]", title))
    cjk = len(re.findall(r"[\u4e00-\u9fff]", title))
    return latin >= 4 and latin > cjk


def entry_blob(entry: dict) -> str:
    return " ".join([
        field(entry, "note"),
        field(entry, "title"),
        field(entry, "url"),
        field(entry, "doi"),
        field(entry, "ids"),
        " ".join(entry.get("aliases") or []),
    ])


def doi_of(entry: dict) -> str:
    return normalize_doi(field(entry, "doi"))


def author_year_compatible(a: dict, b: dict) -> bool:
    ya, yb = entry_year(a), entry_year(b)
    if ya and yb and ya != yb:
        # allow preprint year offset of 1 only when one is preprint
        if abs(int(ya) - int(yb)) > 1:
            return False
    return True


def strong_zh_en_evidence(a: dict, b: dict) -> str | None:
    """Return a reason if zh/en (or translation) pair may be auto-merged."""
    if a is b:
        return None
    da, db = doi_of(a), doi_of(b)
    if da and db and da == db:
        return f"DOI identical: {da}"
    cjk_lat = (is_cjk_title(a) and is_latin_title(b)) or (is_cjk_title(b) and is_latin_title(a))
    blob_a, blob_b = entry_blob(a), entry_blob(b)
    ta, tb = field(a, "title"), field(b, "title")
    title_cross = bool(ta and ta.lower() in blob_b.lower()) or bool(tb and tb.lower() in blob_a.lower())
    doi_cross = bool(da and da in normalize_doi(blob_b) + blob_b.lower()) or bool(db and db in normalize_doi(blob_a) + blob_a.lower())
    # also raw doi string in the other note
    if da and da in blob_b.lower():
        doi_cross = True
    if db and db in blob_a.lower():
        doi_cross = True
    cue = bool(TRANSLATION_CUES.search(blob_a) or TRANSLATION_CUES.search(blob_b))
    if not author_year_compatible(a, b):
        return None
    # Strong evidence 1: DOI of one is recorded on the other, plus translation cue or title cross-ref.
    if doi_cross and (cue or title_cross or cjk_lat):
        return "DOI cross-reference plus translation cue or counterpart title in note/fields"
    # Strong evidence 2: explicit translation cue AND the exact title of one appears in the other record,
    # plus same year (or one year missing) and not conflicting DOIs.
    if da and db and da != db:
        return None
    ya, yb = entry_year(a), entry_year(b)
    year_ok = (ya == yb) or (not ya) or (not yb)
    if cue and title_cross and year_ok and (cjk_lat or cue):
        return "explicit translation/DOI note and counterpart title recorded, same or missing year"
    return None


def cluster_zh_en(entries: list[dict], already: list[set[int]]) -> list[tuple[set[int], str]]:
    used = set().union(*already) if already else set()
    pairs: list[tuple[set[int], str]] = []
    claimed = set()
    for i, a in enumerate(entries):
        if i in used or i in claimed:
            continue
        for j, b in enumerate(entries):
            if j <= i or j in used or j in claimed:
                continue
            reason = strong_zh_en_evidence(a, b)
            if reason:
                pairs.append((set([i, j]), reason))
                claimed.add(i)
                claimed.add(j)
                break
    return pairs


def suggest_zhen_pairs(entries: list[dict], auto_groups: list[set[int]]) -> list[dict]:
    assigned = set().union(*auto_groups) if auto_groups else set()
    suggestions = []
    for i, a in enumerate(entries):
        for j, b in enumerate(entries):
            if j <= i:
                continue
            if i in assigned and j in assigned and any(i in g and j in g for g in auto_groups):
                continue
            cjk_lat = (is_cjk_title(a) and is_latin_title(b)) or (is_cjk_title(b) and is_latin_title(a))
            if not cjk_lat:
                continue
            ya, yb = entry_year(a), entry_year(b)
            # Same year only (or one year missing). Do not use a 1-year window:
            # that would flag unrelated zh/en papers from adjacent years.
            year_ok = (ya == yb) or (not ya) or (not yb)
            if not year_ok:
                continue
            if strong_zh_en_evidence(a, b):
                continue
            suggestions.append({
                "left": a["id"],
                "right": b["id"],
                "reason": "中英文题名且年份接近，但缺少相同 DOI、DOI 互指或明确翻译声明，默认不合并",
            })
    return suggestions


def suggest_pairs(entries: list[dict], auto_groups: list[set[int]]) -> list[dict]:
    """Flag near-duplicates that were not auto-merged."""
    assigned = set().union(*auto_groups) if auto_groups else set()
    suggestions = []
    for i, a in enumerate(entries):
        for j, b in enumerate(entries):
            if j <= i:
                continue
            if i in assigned and j in assigned and any(i in g and j in g for g in auto_groups):
                continue
            ta, tb = normalize_title(field(a, "title")), normalize_title(field(b, "title"))
            if not ta or not tb:
                continue
            same_author = first_author_key(field(a, "author")) and (
                first_author_key(field(a, "author")) == first_author_key(field(b, "author"))
            )
            ya, yb = entry_year(a), entry_year(b)
            year_close = ya and yb and abs(int(ya) - int(yb)) <= 1
            similar_title = ta == tb or ta in tb or tb in ta
            if same_author and year_close and similar_title:
                suggestions.append(
                    {
                        "left": a["id"],
                        "right": b["id"],
                        "reason": "题名相似且作者、年份接近，可能是预印本/正式版或中英文题名，默认不合并",
                    }
                )
    return suggestions


def merge_group(members: list[dict], reason: str) -> dict:
    can = pick_canonical(members)
    merged = {
        "id": can["id"],
        "type": can.get("type") or "article",
        "fields": dict(can.get("fields") or {}),
        "aliases": [],
        "merged_from": [],
        "merge_reason": reason,
        "field_conflicts": {},
    }
    alias = []
    for e in members:
        alias.extend(e.get("aliases") or [e["id"]])
        if e["id"] != can["id"]:
            merged["merged_from"].append(e["id"])
        for k, v in (e.get("fields") or {}).items():
            if not v:
                continue
            if k not in merged["fields"] or not merged["fields"][k]:
                merged["fields"][k] = v
            elif str(merged["fields"][k]).strip() != str(v).strip():
                # keep canonical value; record conflict (don't drop preprint note)
                merged["field_conflicts"].setdefault(k, [])
                if v not in merged["field_conflicts"][k] and v != merged["fields"][k]:
                    merged["field_conflicts"][k].append(v)
                if k == "note":
                    if str(v) not in str(merged["fields"][k]):
                        merged["fields"][k] = f"{merged['fields'][k]}; {v}"
    merged["aliases"] = sorted(set(alias))
    parts = [f"merged from {', '.join(merged['merged_from'])} ({reason})"] if merged["merged_from"] else []
    if is_preprint(can) is False and any(is_preprint(e) for e in members if e is not can):
        parts.append("canonical is the published version; preprint identifiers kept in note/aliases")
    merged["merge_note"] = " ".join(parts)
    return merged


def dedup(entries: list[dict]) -> tuple[list[dict], dict]:
    buckets: dict[tuple[str, str], list[int]] = defaultdict(list)
    unkeyed: list[int] = []
    for i, e in enumerate(entries):
        k = auto_cluster_key(e)
        if k:
            buckets[k].append(i)
        else:
            unkeyed.append(i)

    used = set()
    out: list[dict] = []
    auto_report = []
    skipped_tya = []
    auto_groups: list[set[int]] = []

    for key, idxs in buckets.items():
        kind, token = key
        members = [entries[i] for i in idxs]
        if len(idxs) == 1:
            continue  # handle later to preserve order? we'll rebuild in input order
        if kind == "title-year-author" and not can_auto_merge_tya(members):
            skipped_tya.append({"key": token, "ids": [e["id"] for e in members]})
            continue
        reason = {
            "doi": f"DOI identical: {token}",
            "arxiv": f"arXiv id identical: {token}",
            "title-year-author": "normalized title + year + first author, with extra venue/volume/author or preprint-formal signal",
        }[kind]
        auto_groups.append(set(idxs))
        auto_report.append({"reason": reason, "ids": [e["id"] for e in members], "canonical": pick_canonical(members)["id"]})

    for group, reason in cluster_zh_en(entries, auto_groups):
        members = [entries[i] for i in sorted(group)]
        auto_groups.append(group)
        auto_report.append({
            "reason": "zh/en or translation pair: " + reason,
            "ids": [e["id"] for e in members],
            "canonical": pick_canonical(members)["id"],
        })

    # build output in first-seen order
    index_to_group = {}
    for g in auto_groups:
        for i in g:
            index_to_group[i] = frozenset(g)

    seen_groups = set()
    for i, e in enumerate(entries):
        g = index_to_group.get(i)
        if not g:
            if i not in used:
                out.append(dict(e, aliases=list(e.get("aliases") or [e["id"]])))
                used.add(i)
            continue
        if g in seen_groups:
            continue
        seen_groups.add(g)
        members = [entries[j] for j in sorted(g)]
        reason = next(r["reason"] for r in auto_report if set(r["ids"]) == {m["id"] for m in members})
        out.append(merge_group(members, reason))
        used.update(g)

    report = {
        "input_count": len(entries),
        "output_count": len(out),
        "auto_merges": auto_report,
        "not_auto_merged_title_year_author": skipped_tya,
        "suggestions": suggest_pairs(entries, auto_groups) + suggest_zhen_pairs(entries, auto_groups),
        "aliases": {e["id"]: e.get("aliases", [e["id"]]) for e in out},
        "field_conflicts": {
            e["id"]: e.get("field_conflicts", {})
            for e in out
            if e.get("field_conflicts")
        },
    }
    return out, report


def main() -> int:
    p = argparse.ArgumentParser(description="Deduplicate a BibTeX/RIS library.")
    p.add_argument("--input", required=True, help="Path to .bib, .ris, EndNote XML, .enw, CNKI text, or nbib")
    p.add_argument("--rules", default="", help="Optional rules markdown (for the agent; not parsed).")
    p.add_argument("--out-dir", required=True)
    args = p.parse_args()

    src = Path(args.input)
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    try:
        entries, fmt = load_library_with_format(src)
    except Exception as exc:
        print(f"failed to parse library {src}: {exc}", file=sys.stderr)
        entries, fmt = [], "unknown"
    if not entries:
        # still write empty outputs so the pipeline can record a partial result
        report = {
            "input_count": 0,
            "output_count": 0,
            "auto_merges": [],
            "not_auto_merged_title_year_author": [],
            "suggestions": [],
            "aliases": {},
            "field_conflicts": {},
            "parse_error": f"no entries parsed from {src}",
            "detected_format": fmt,
        }
        lib_path = out_dir / "library.dedup.bib"
        report_path = out_dir / "dedup_report.json"
        lib_path.write_text("", encoding="utf-8")
        report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"read 0 entries from {src} (format={fmt}); wrote empty library")
        return 1
    deduped, report = dedup(entries)
    report["detected_format"] = fmt
    # annotate invalid DOI formats without inventing replacements
    invalid = []
    for e in deduped:
        info = validate_doi_format(field(e, "doi"))
        if field(e, "doi") and not info["valid_format"]:
            invalid.append({"id": e["id"], "doi": info["raw"]})
    report["invalid_doi_format"] = invalid
    lib_path = out_dir / "library.dedup.bib"
    report_path = out_dir / "dedup_report.json"
    lib_path.write_text(dump_bibtex(deduped), encoding="utf-8")
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"read {report['input_count']} entries, wrote {report['output_count']} to {lib_path}")
    print(f"auto merges: {len(report['auto_merges'])}; suggestions: {len(report['suggestions'])}")
    print(f"report: {report_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
