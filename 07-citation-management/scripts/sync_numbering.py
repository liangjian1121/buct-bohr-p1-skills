#!/usr/bin/env python3
"""Sync in-text citations with the bibliography. Citekeys are source of truth."""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from biblib import (  # type: ignore
    dump_bibtex,
    entry_year,
    field,
    first_author_key,
    load_library,
)


CITE_MD = re.compile(r"\[@([^\]]+)\]")
CITE_TEX = re.compile(
    r"\\(cite|citep|citet|citealp|citealt|supercite|parencite|textcite)(?:\[[^\]]*\])?(?:\[([^\]]*)\])?\{([^}]+)\}"
)
NUM_CITE = re.compile(r"\[(\d+(?:\s*[,\-–]\s*\d+)*)\]")


def split_author_list(author: str) -> list[str]:
    if not author:
        return []
    parts = re.split(r"\s+and\s+|;\s*", author, flags=re.I)
    return [p.strip() for p in parts if p.strip()]


def short_name(raw: str) -> str:
    if re.search(r"[\u4e00-\u9fff]", raw):
        return re.sub(r"\s+", "", raw)
    if "," in raw:
        last, first = [x.strip() for x in raw.split(",", 1)]
    else:
        bits = raw.split()
        last, first = bits[-1], " ".join(bits[:-1])
    initials = " ".join(s[0].upper() for s in re.findall(r"[A-Za-z]+", first))
    return f"{last} {initials}".strip() if initials else last


def format_authors_gbt(author: str, is_cjk_title: bool) -> str:
    names = [short_name(a) for a in split_author_list(author)]
    if not names:
        return "[作者缺失]"
    if len(names) <= 3:
        return ", ".join(names)
    tail = ", 等" if is_cjk_title else ", et al."
    return ", ".join(names[:3]) + tail


def format_authors_apa(author: str) -> str:
    names = split_author_list(author)
    def apa_one(raw: str) -> str:
        if re.search(r"[\u4e00-\u9fff]", raw):
            return re.sub(r"\s+", "", raw)
        if "," in raw:
            last, first = [x.strip() for x in raw.split(",", 1)]
        else:
            bits = raw.split()
            last, first = bits[-1], " ".join(bits[:-1])
        initials = " ".join(s[0].upper() + "." for s in re.findall(r"[A-Za-z]+", first))
        return f"{last}, {initials}".strip() if initials else last
    formatted = [apa_one(n) for n in names]
    if not formatted:
        return "[Author missing]"
    if len(formatted) == 1:
        return formatted[0]
    if len(formatted) <= 20:
        return ", ".join(formatted[:-1]) + ", & " + formatted[-1]
    return ", ".join(formatted[:19]) + ", ... & " + formatted[-1]


def missing_fields(entry: dict, keys: tuple[str, ...]) -> list[str]:
    return [k for k in keys if not field(entry, k)]


def format_gbt(entry: dict, number: int | None = None) -> str:
    title = field(entry, "title") or "[题名缺失]"
    is_cjk = bool(re.search(r"[\u4e00-\u9fff]", title))
    authors = format_authors_gbt(field(entry, "author"), is_cjk)
    year = entry_year(entry) or "[年份缺失]"
    typ = (entry.get("type") or "article").lower()
    typ_code = {
        "article": "[J]",
        "book": "[M]",
        "incollection": "[M]",
        "inproceedings": "[C]",
        "conference": "[C]",
        "phdthesis": "[D]",
        "mastersthesis": "[D]",
        "techreport": "[R]",
        "patent": "[P]",
        "misc": "[EB/OL]",
        "unpublished": "[EB/OL]",
        "online": "[EB/OL]",
        "preprint": "[EB/OL]",
        "newspaper": "[N]",
    }.get(typ, "[J]")
    # newspaper heuristic
    if typ == "article" and re.search(r"报|times|news", field(entry, "journal"), re.I) and field(entry, "pages") == "":
        if re.search(r"报$", field(entry, "journal")):
            typ_code = "[N]"
    doi = field(entry, "doi")
    venue = field(entry, "journal", "booktitle", "publisher")
    vol = field(entry, "volume")
    num = field(entry, "number")
    pages = field(entry, "pages")
    url = field(entry, "url")
    accessed = field(entry, "urldate", "accessed", "note")
    if typ in ("book", "incollection"):
        place = field(entry, "address", "location") or "[出版地缺失]"
        pub = field(entry, "publisher") or "[出版者缺失]"
        body = f"{authors}. {title}{typ_code}. {place}: {pub}, {year}."
        if typ == "incollection" and field(entry, "booktitle"):
            body = f"{authors}. {title}{typ_code}//{field(entry, 'booktitle')}. {place}: {pub}, {year}."
            if pages:
                body = body[:-1] + f": {pages}."
    elif typ in ("inproceedings", "conference"):
        body = f"{authors}. {title}{typ_code}//{venue or '[会议名缺失]'}. {year}"
        if pages:
            body += f": {pages}"
        body += "."
    elif typ in ("phdthesis", "mastersthesis"):
        school = field(entry, "school", "institution", "publisher") or "[学位授予单位缺失]"
        place = field(entry, "address", "location")
        loc = f"{place}: {school}" if place else school
        body = f"{authors}. {title}{typ_code}. {loc}, {year}."
    elif typ in ("patent",):
        number = field(entry, "number", "patentnumber") or "[专利号缺失]"
        body = f"{authors}. {title}: {number}{typ_code}. {year}."
    elif typ in ("misc", "unpublished", "online", "preprint") or typ_code == "[EB/OL]":
        body = f"{authors}. {title}{typ_code}."
        if venue:
            body += f" {venue}, {year}."
        else:
            body += f" {year}."
        if url:
            body += f" {url}."
        arxiv = field(entry, "eprint")
        if arxiv and "arXiv" not in body:
            body += f" arXiv:{arxiv}."
    else:
        body = f"{authors}. {title}{typ_code}."
        if venue:
            body += f" {venue}, {year}"
            if vol and num:
                body += f", {vol}({num})"
            elif vol:
                body += f", {vol}"
            if pages:
                body += f": {pages}"
            body += "."
        else:
            body += f" {year}."
    if doi:
        body += f" DOI: {doi}."
    gaps = missing_fields(entry, ("author", "title", "year"))
    optional = []
    if typ in ("article",) and not field(entry, "pages"):
        optional.append("pages")
    if typ in ("article",) and not doi:
        optional.append("doi")
    if gaps or optional:
        body += " （字段缺失: " + ", ".join(gaps + optional) + "）"
    if number is not None:
        return f"[{number}] {body}"
    return body


def format_apa(entry: dict, year_suffix: str = "") -> str:
    authors = format_authors_apa(field(entry, "author"))
    year = entry_year(entry) or "n.d."
    if year_suffix and year != "n.d.":
        year = f"{year}{year_suffix}"
    title = field(entry, "title") or "[Title missing]"
    typ = (entry.get("type") or "article").lower()
    venue = field(entry, "journal", "booktitle")
    vol = field(entry, "volume")
    num = field(entry, "number")
    pages = field(entry, "pages")
    doi = field(entry, "doi")
    body = f"{authors} ({year}). {title}."
    if typ in ("book",) or (not venue and field(entry, "publisher")):
        pub = field(entry, "publisher")
        if pub:
            body += f" {pub}."
    elif typ in ("phdthesis", "mastersthesis"):
        school = field(entry, "school", "institution", "publisher")
        kind = "Doctoral dissertation" if typ == "phdthesis" else "Master's thesis"
        body += f" [{kind}]."
        if school:
            body += f" {school}."
    elif venue:
        body += f" {venue}"
        if vol:
            body += f", {vol}"
            if num:
                body += f"({num})"
        if pages:
            body += f", {pages}"
        body += "."
    if doi:
        body += f" https://doi.org/{doi}"
    elif field(entry, "url"):
        body += f" {field(entry, 'url')}"
    gaps = missing_fields(entry, ("author", "title", "year"))
    optional = []
    if typ == "article" and not doi:
        optional.append("doi")
    if typ == "article" and not pages:
        optional.append("pages")
    if gaps or optional:
        body += " (missing fields: " + ", ".join(gaps + optional) + ")"
    return body


def assign_year_suffixes(entries: list[dict]) -> dict[str, str]:
    """APA 2020a/2020b for the same first author + year among cited works."""
    groups: dict[tuple[str, str], list[dict]] = {}
    for e in entries:
        key = (first_author_key(field(e, "author")) or "", entry_year(e) or "")
        groups.setdefault(key, []).append(e)
    suffixes: dict[str, str] = {}
    for key, members in groups.items():
        if not key[1] or len(members) <= 1:
            for e in members:
                suffixes[e["id"]] = ""
            continue
        members = sorted(members, key=lambda e: normalize_safe(field(e, "title")))
        for i, e in enumerate(members):
            suffixes[e["id"]] = chr(ord("a") + i)
    return suffixes


def parse_md_keys(inner: str) -> list[tuple[str, str]]:
    """Return list of (key, locator) from the inside of [@...]."""
    items = []
    for part in inner.split(";"):
        part = part.strip()
        if not part:
            continue
        part = part.lstrip("@").strip()
        m = re.match(r"^([A-Za-z0-9_:\-]+)(?:\s*,\s*(.*))?$", part)
        if not m:
            # tolerate keys with spaces poorly; take first token
            tok = part.split(",")[0].strip().lstrip("@")
            items.append((tok, ""))
        else:
            items.append((m.group(1), (m.group(2) or "").strip()))
    return items


def build_alias_map(entries: list[dict]) -> dict[str, dict]:
    amap = {}
    for e in entries:
        for k in e.get("aliases") or [e["id"]]:
            amap[k] = e
        amap[e["id"]] = e
    return amap


def iter_citations(text: str, is_tex: bool) -> list[dict]:
    found = []
    if is_tex:
        for m in CITE_TEX.finditer(text):
            keys = [k.strip() for k in m.group(3).split(",") if k.strip()]
            loc = m.group(2) or ""
            found.append({"start": m.start(), "end": m.end(), "keys": keys, "locator": loc, "kind": "tex", "cmd": m.group(1), "raw": m.group(0)})
        return found
    for m in CITE_MD.finditer(text):
        pairs = parse_md_keys(m.group(1))
        found.append({
            "start": m.start(),
            "end": m.end(),
            "keys": [k for k, _ in pairs],
            "locator": "; ".join(loc for _, loc in pairs if loc),
            "locators": pairs,
            "kind": "md",
            "raw": m.group(0),
        })
    return found


def compact_nums(nums: list[int]) -> str:
    nums = sorted(set(nums))
    if not nums:
        return ""
    ranges = []
    start = prev = nums[0]
    for n in nums[1:]:
        if n == prev + 1:
            prev = n
            continue
        ranges.append((start, prev))
        start = prev = n
    ranges.append((start, prev))
    parts = []
    for a, b in ranges:
        if a == b:
            parts.append(str(a))
        elif b == a + 1:
            parts.extend([str(a), str(b)])
        else:
            parts.append(f"{a}-{b}")
    return ",".join(parts)


def author_year_label(entry: dict, loc: str = "") -> str:
    names = split_author_list(field(entry, "author"))
    year = entry_year(entry) or "n.d."
    if not names:
        lead = "Unknown"
    elif len(names) == 1:
        lead = short_name(names[0]).split()[0] if not re.search(r"[\u4e00-\u9fff]", names[0]) else short_name(names[0])
        if not re.search(r"[\u4e00-\u9fff]", names[0]):
            lead = names[0].split(",")[0].split()[-1]
        else:
            lead = short_name(names[0])
    elif len(names) == 2:
        def last(n):
            if re.search(r"[\u4e00-\u9fff]", n):
                return short_name(n)
            return n.split(",")[0].split()[-1]
        lead = f"{last(names[0])} & {last(names[1])}"
    else:
        n0 = names[0]
        lead = (short_name(n0) if re.search(r"[\u4e00-\u9fff]", n0) else n0.split(",")[0].split()[-1]) + " et al."
    core = f"{lead}, {year}"
    if loc:
        core += f", {loc}"
    return core


def author_year_label_with_suffix(entry: dict, loc: str = "", suffix: str = "") -> str:
    label = author_year_label(entry, loc)
    if not suffix:
        return label
    year = entry_year(entry) or "n.d."
    return label.replace(f", {year}", f", {year}{suffix}", 1)


def first_appearance_keys(cites: list[dict], alias_map: dict) -> tuple[list[str], list[str]]:
    ordered = []
    seen = set()
    unknown = []
    for c in cites:
        for k in c["keys"]:
            e = alias_map.get(k)
            cid = e["id"] if e else None
            if cid is None:
                if k not in unknown:
                    unknown.append(k)
                continue
            if cid not in seen:
                seen.add(cid)
                ordered.append(cid)
    return ordered, unknown


def apa_sort_key(entry: dict) -> tuple:
    return (first_author_key(field(entry, "author")) or "zzz", entry_year(entry) or "9999", normalize_safe(field(entry, "title")))


def normalize_safe(title: str) -> str:
    return re.sub(r"\s+", " ", (title or "").lower())


def replace_citations(text: str, cites: list[dict], alias_map: dict, numbers: dict[str, int], scheme: str, is_tex: bool, year_suffixes: dict[str, str] | None = None) -> str:
    year_suffixes = year_suffixes or {}
    out = text
    for c in reversed(cites):
        resolved = []
        locs = {}
        if c.get("locators"):
            for k, loc in c["locators"]:
                locs[k] = loc
        for k in c["keys"]:
            e = alias_map.get(k)
            if not e:
                resolved.append(("missing", k, locs.get(k, c.get("locator") or "")))
            else:
                resolved.append(("ok", e, locs.get(k, "") if c.get("locators") else (c.get("locator") or "")))
        if scheme == "numeric":
            nums = [numbers[e["id"]] for st, e, _ in resolved if st == "ok"]
            missing = [k for st, k, _ in resolved if st == "missing"]
            loc = c.get("locator") or ""
            body = compact_nums(nums)
            if is_tex:
                keys = ",".join(e["id"] if st == "ok" else k for st, e, _ in ((s, x, y) for s, x, y in resolved))
                repl = c["raw"]  # keep compileable cite commands
                # also add a comment with current numbers? keep \cite{canonical keys}
                can_keys = ",".join(e["id"] for st, e, _ in resolved if st == "ok")
                if can_keys:
                    repl = re.sub(r"\{[^}]+\}", "{" + can_keys + "}", c["raw"], count=1)
            else:
                repl = f"[{body}]" if body else ""
                if loc and body:
                    repl = f"[{body}, {loc}]"
                if missing:
                    miss = ",".join("@" + m for m in missing)
                    repl += f"[缺失引用:{miss}]"
        elif scheme == "author-year":
            labels = []
            missing = []
            for st, e, loc in resolved:
                if st == "missing":
                    missing.append(e)
                else:
                    labels.append(author_year_label_with_suffix(e, loc, year_suffixes.get(e['id'], '')))
            if is_tex:
                can_keys = ",".join(e["id"] for st, e, _ in resolved if st == "ok")
                repl = re.sub(r"\{[^}]+\}", "{" + can_keys + "}", c["raw"], count=1) if can_keys else c["raw"]
            else:
                repl = "(" + "; ".join(labels) + ")" if labels else ""
                if missing:
                    repl += "[缺失引用:" + ",".join("@" + m for m in missing) + "]"
        else:  # footnote: use numbers but mark as footnotes in md
            nums = [numbers[e["id"]] for st, e, _ in resolved if st == "ok"]
            missing = [k for st, k, _ in resolved if st == "missing"]
            if is_tex:
                can_keys = ",".join(e["id"] for st, e, _ in resolved if st == "ok")
                repl = re.sub(r"\{[^}]+\}", "{" + can_keys + "}", c["raw"], count=1) if can_keys else c["raw"]
            else:
                marks = "".join(f"[^{n}]" for n in nums)
                repl = marks
                if missing:
                    repl += "[缺失引用:" + ",".join("@" + m for m in missing) + "]"
        out = out[: c["start"]] + repl + out[c["end"] :]
    return out


def bibliography_block(cited: list[dict], style: str, scheme: str, numbers: dict[str, int], year_suffixes: dict[str, str] | None = None) -> str:
    year_suffixes = year_suffixes or {}
    lines = []
    if style == "apa" or scheme == "author-year":
        ordered = sorted(cited, key=apa_sort_key)
        for e in ordered:
            suf = year_suffixes.get(e["id"], "")
            if style == "apa":
                lines.append(format_apa(e, year_suffix=suf))
            else:
                lines.append(format_gbt(e, number=None))
    else:
        ordered = sorted(cited, key=lambda e: numbers[e["id"]])
        for e in ordered:
            if style == "gbt7714":
                lines.append(format_gbt(e, number=numbers[e["id"]]))
            else:
                lines.append(f"[{numbers[e['id']]}] " + format_apa(e, year_suffix=year_suffixes.get(e['id'], '')))
    return "\n".join(lines) + ("\n" if lines else "")


def append_or_replace_refs(text: str, block: str, is_tex: bool) -> str:
    if is_tex:
        # do not invent a bib setup; write a commented preview plus leave cites intact
        banner = "\n% --- formatted bibliography preview (generated; not a formal case answer) ---\n% " + "\n% ".join(block.splitlines()) + "\n"
        return text.rstrip() + "\n" + banner
    pattern = re.compile(r"\n##+\s*(参考文献|References|Bibliography)\b.*\Z", re.S | re.I)
    section = "\n\n## 参考文献\n\n" + block
    if pattern.search(text):
        return pattern.sub(section, text)
    return text.rstrip() + section



def append_footnote_defs(text: str, cited: list[dict], style: str, numbers: dict[str, int]) -> str:
    """Keep [^n] markers in the body and append footnote definitions as the reference list."""
    lines = []
    for e in sorted(cited, key=lambda x: numbers[x["id"]]):
        n = numbers[e["id"]]
        body = format_gbt(e, number=None) if style == "gbt7714" else format_apa(e, year_suffix='')
        lines.append(f"[^{n}]: {body}")
    block = "\n".join(lines) + ("\n" if lines else "")
    # Drop a trailing generated 参考文献 section if the editable draft already had one
    pattern = re.compile(r"\n##+\s*(参考文献|References|Bibliography)\b.*\Z", re.S | re.I)
    text = pattern.sub("", text)
    return text.rstrip() + "\n\n" + block


def main() -> int:
    p = argparse.ArgumentParser(description="Sync citation numbers from citekeys.")
    p.add_argument("--manuscript", required=True)
    p.add_argument("--library", required=True)
    p.add_argument("--style", choices=["gbt7714", "apa"], default="gbt7714")
    p.add_argument("--scheme", choices=["numeric", "author-year", "footnote"], default="numeric")
    p.add_argument("--out-dir", required=True)
    args = p.parse_args()

    ms_path = Path(args.manuscript)
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    text = ms_path.read_text(encoding="utf-8")
    is_tex = ms_path.suffix.lower() == ".tex"
    entries = load_library(Path(args.library))
    alias_map = build_alias_map(entries)
    cites = iter_citations(text, is_tex)
    numeric_only_warning = ""
    if not cites and not is_tex and NUM_CITE.search(text):
        numeric_only_warning = (
            "检测到形如 [1] 的数字引用，但没有 [@citekey] 或 \\cite{}。"
            "请先把引用改写成 citekey 后再运行同步，本脚本不会猜测数字与条目的对应关系。"
        )
        print(numeric_only_warning, file=sys.stderr)
    ordered_ids, unknown = first_appearance_keys(cites, alias_map)

    if args.scheme == "author-year" and args.style == "apa":
        cited_entries = [alias_map[i] for i in ordered_ids]
        sorted_ids = [e["id"] for e in sorted(cited_entries, key=apa_sort_key)]
    else:
        sorted_ids = ordered_ids

    numbers = {cid: i + 1 for i, cid in enumerate(sorted_ids if args.scheme != "author-year" else ordered_ids)}
    # author-year still gets a stable index for footnotes if needed
    if args.scheme == "author-year":
        numbers = {cid: i + 1 for i, cid in enumerate(sorted_ids)}

    cited = [alias_map[i] for i in (sorted_ids if args.scheme == "author-year" else ordered_ids)]
    # unique by id, preserve order
    seen = set()
    uniq = []
    for e in cited:
        if e["id"] not in seen:
            seen.add(e["id"])
            uniq.append(e)
    cited = uniq
    year_suffixes = assign_year_suffixes(cited) if (args.style == "apa" or args.scheme == "author-year") else {}
    numbered = replace_citations(text, cites, alias_map, numbers, args.scheme, is_tex, year_suffixes)
    block = bibliography_block(cited, args.style, args.scheme, numbers, year_suffixes)
    if args.scheme == "footnote" and not is_tex:
        numbered_with_refs = append_footnote_defs(numbered, cited, args.style, numbers)
    else:
        numbered_with_refs = append_or_replace_refs(numbered, block, is_tex)

    ext = ms_path.suffix or ".md"
    editable_path = out_dir / f"manuscript.editable{ext}"
    numbered_path = out_dir / f"manuscript.numbered{ext}"
    # editable keeps citekeys; rewrite aliases to canonical keys for stability
    editable = text
    for c in reversed(cites):
        can = []
        locators = dict(c.get("locators") or [])
        for k in c["keys"]:
            e = alias_map.get(k)
            can.append((e["id"] if e else k, locators.get(k, "")))
        if c.get("kind") == "tex" or is_tex:
            keys = ",".join(k for k, _ in can)
            repl = re.sub(r"\{[^}]+\}", "{" + keys + "}", c["raw"], count=1)
        else:
            inner = "; ".join("@" + k + (f", {loc}" if loc else "") for k, loc in can)
            repl = f"[{inner}]"
        editable = editable[: c["start"]] + repl + editable[c["end"] :]

    editable_path.write_text(editable, encoding="utf-8")
    numbered_path.write_text(numbered_with_refs, encoding="utf-8")
    bib_path = out_dir / "refs.bib"
    fmt_path = out_dir / "refs.formatted.txt"
    bib_path.write_text(dump_bibtex(cited), encoding="utf-8")
    fmt_path.write_text(block, encoding="utf-8")

    cited_ids = {e["id"] for e in cited}
    unused = [e["id"] for e in entries if e["id"] not in cited_ids]
    changelog = {
        "cited": [e["id"] for e in cited],
        "numbers": numbers,
        "unknown_keys": unknown,
        "unused_dropped_from_reference_list": unused,
        "scheme": args.scheme,
        "style": args.style,
        "note": "编号由 citekey 首次出现顺序（或 APA 排序）生成；未引用条目不进入文献表。",
        "numeric_only_warning": numeric_only_warning,
    }
    (out_dir / "sync_report.json").write_text(json.dumps(changelog, ensure_ascii=False, indent=2), encoding="utf-8")
    ch_lines = ["# 编号同步说明", "", f"- 体制: {args.scheme}", f"- 规范: {args.style}", ""]
    ch_lines.append("## 编号分配")
    for cid, n in numbers.items():
        ch_lines.append(f"- [{n}] {cid}")
    if unknown:
        ch_lines += ["", "## 未在文献库中解析到的键（未编造条目）"]
        ch_lines += [f"- {k}" for k in unknown]
    if unused:
        ch_lines += ["", "## 正文未引用、已从文献表去掉的条目"]
        ch_lines += [f"- {k}" for k in unused]
    if numeric_only_warning:
        ch_lines += ["", "## 警告", "", numeric_only_warning]
    (out_dir / "changelog.md").write_text("\n".join(ch_lines) + "\n", encoding="utf-8")

    print(f"cited {len(cited)} / library {len(entries)}; unknown keys: {len(unknown)}; unused dropped: {len(unused)}")
    print(f"editable: {editable_path}")
    print(f"numbered: {numbered_path}")
    print(f"bibliography: {bib_path}, {fmt_path}")
    if unknown:
        print("unknown keys: " + ", ".join(unknown), file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
