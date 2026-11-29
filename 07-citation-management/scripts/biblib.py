#!/usr/bin/env python3
"""Minimal bibliography helpers (BibTeX, RIS, EndNote, CNKI). Standard library only."""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any


def normalize_doi(value: str | None) -> str:
    if not value:
        return ""
    s = value.strip()
    s = re.sub(r"^https?://(dx\.)?doi\.org/", "", s, flags=re.I)
    s = re.sub(r"^doi:\s*", "", s, flags=re.I)
    return s.strip().lower().rstrip(".")


def normalize_arxiv(value: str | None) -> str:
    if not value:
        return ""
    m = re.search(r"(?:arXiv\s*:?\s*)(\d{4}\.\d{4,5}(?:v\d+)?)", value, re.I)
    if m:
        return re.sub(r"v\d+$", "", m.group(1))
    m = re.search(r"arxiv\.org/abs/([0-9.]+)", value, re.I)
    if m:
        return re.sub(r"v\d+$", "", m.group(1))
    return ""


def normalize_title(value: str | None) -> str:
    if not value:
        return ""
    s = re.sub(r"<[^>]+>", " ", value)
    s = s.replace("{", "").replace("}", "")
    s = s.lower()
    s = s.replace("（", "(").replace("）", ")").replace("，", ",").replace("：", ":")
    s = re.sub(r"[^\w\u4e00-\u9fff]+", " ", s, flags=re.UNICODE)
    return re.sub(r"\s+", " ", s).strip()


def first_author_key(author: str | None) -> str:
    if not author:
        return ""
    # BibTeX authors split by " and "
    parts = re.split(r"\s+and\s+", author.replace("\n", " "), flags=re.I)
    first = parts[0].strip()
    if not first:
        return ""
    if re.search(r"[\u4e00-\u9fff]", first):
        return re.sub(r"\s+", "", first)
    if "," in first:
        surname = first.split(",", 1)[0]
    else:
        surname = first.split()[-1]
    return re.sub(r"[^A-Za-z\u4e00-\u9fff\-]", "", surname).lower()


def _strip_braces(value: str) -> str:
    s = value.strip().strip(",").strip()
    if s.startswith("{") and s.endswith("}"):
        s = s[1:-1]
    if s.startswith('"') and s.endswith('"'):
        s = s[1:-1]
    return re.sub(r"\s+", " ", s.replace("{", "").replace("}", "")).strip()



def _parse_bibtex_fields(fields_raw: str) -> dict[str, str]:
    """Parse BibTeX fields, including values with nested braces."""
    fields: dict[str, str] = {}
    i = 0
    n = len(fields_raw)
    while i < n:
        while i < n and fields_raw[i] in " \t\r\n,":
            i += 1
        m = re.match(r"(\w+)\s*=\s*", fields_raw[i:])
        if not m:
            break
        name = m.group(1).lower()
        i += m.end()
        if i < n and fields_raw[i] == "{":
            depth = 0
            j = i
            while j < n:
                ch = fields_raw[j]
                if ch == "{":
                    depth += 1
                elif ch == "}":
                    depth -= 1
                    if depth == 0:
                        j += 1
                        break
                j += 1
            fields[name] = _strip_braces(fields_raw[i:j])
            i = j
        elif i < n and fields_raw[i] == '"':
            j = i + 1
            while j < n and fields_raw[j] != '"':
                if fields_raw[j] == "\\" and j + 1 < n:
                    j += 2
                    continue
                j += 1
            fields[name] = _strip_braces(fields_raw[i : j + 1])
            i = j + 1
        else:
            j = i
            while j < n and fields_raw[j] not in ",\n}":
                j += 1
            fields[name] = _strip_braces(fields_raw[i:j])
            i = j
    return fields


def parse_bibtex(text: str) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    i = 0
    n = len(text)
    while True:
        at = text.find("@", i)
        if at < 0:
            break
        m = re.match(r"@([A-Za-z]+)\s*\{", text[at:], re.S)
        if not m:
            i = at + 1
            continue
        typ = m.group(1).lower()
        start = at + m.end()
        # read citekey until comma
        comma = text.find(",", start)
        brace_depth = 1
        j = start
        while j < n:
            ch = text[j]
            if ch == "{":
                brace_depth += 1
            elif ch == "}":
                brace_depth -= 1
                if brace_depth == 0:
                    break
            j += 1
        body = text[start:j]
        if comma < 0 or comma > j:
            i = j + 1
            continue
        key = body[: body.find(",")].strip()
        fields_raw = body[body.find(",") + 1 :]
        fields = _parse_bibtex_fields(fields_raw)
        aliases = [key]
        extra = fields.get("ids") or fields.get("aliases") or ""
        if extra:
            aliases.extend(a.strip() for a in re.split(r"[,;\s]+", extra) if a.strip())
        # unique, keep order
        seen = set()
        uniq = []
        for a in aliases:
            if a not in seen:
                seen.add(a)
                uniq.append(a)
        entry = {"id": key, "type": typ, "fields": fields, "aliases": uniq}
        entries.append(entry)
        i = j + 1
    return entries


def parse_ris(text: str) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    current: dict[str, list[str]] = {}
    def flush():
        nonlocal current
        if not current:
            return
        typ = (current.get("TY", ["misc"])[0] or "misc").lower()
        authors = " and ".join(current.get("AU", []) + current.get("A1", []))
        title = (current.get("TI") or current.get("T1") or [""])[0]
        year = (current.get("PY") or current.get("Y1") or [""])[0][:4]
        doi = (current.get("DO") or current.get("DI") or [""])[0]
        journal = (current.get("JO") or current.get("JF") or current.get("T2") or [""])[0]
        key = (current.get("ID") or [None])[0]
        if not key:
            fa = first_author_key(authors) or "anon"
            slug = re.sub(r"[^A-Za-z0-9\u4e00-\u9fff]+", "", (title or "untitled"))[:16]
            key = f"{fa}{year or 'nd'}{slug}"
        fields = {
            "author": authors,
            "title": title,
            "year": year,
            "doi": doi,
            "journal": journal,
            "volume": (current.get("VL") or [""])[0],
            "number": (current.get("IS") or [""])[0],
            "pages": (current.get("SP") or [""])[0]
            + (("-" + current.get("EP")[0]) if current.get("EP") else ""),
            "note": " ".join(current.get("N1", []) + current.get("AB", [])),
        }
        fields = {k: v for k, v in fields.items() if v}
        entries.append({"id": key, "type": typ, "fields": fields, "aliases": [key]})
        current = {}

    for line in text.splitlines():
        if re.match(r"[A-Z0-9]{2}\s{1,2}-", line):
            tag = line[:2]
            val = line[line.find("-") + 1 :].strip()
            if tag == "TY" and current:
                flush()
            current.setdefault(tag, []).append(val)
            if tag == "ER":
                flush()
        elif current:
            # continuation
            last = next(reversed(current))
            current[last][-1] += " " + line.strip()
    flush()
    return entries


DOI_FORMAT_RE = re.compile(r"^10\.\d{4,9}/[-._;()/:A-Z0-9]+$", re.I)


def validate_doi_format(value: str | None) -> dict[str, Any]:
    """Check DOI syntax only. Does not look up the DOI and never invents one."""
    raw = (value or "").strip()
    norm = normalize_doi(raw)
    if not raw:
        return {"raw": "", "normalized": "", "valid_format": False, "reason": "missing"}
    ok = bool(DOI_FORMAT_RE.match(norm))
    return {
        "raw": raw,
        "normalized": norm,
        "valid_format": ok,
        "reason": "ok" if ok else "invalid_format",
    }


def read_text_auto(path: Path) -> str:
    data = Path(path).read_bytes()
    if data.startswith(b"\xff\xfe") or data.startswith(b"\xfe\xff"):
        return data.decode("utf-16")
    for enc in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def _local_tag(tag: str) -> str:
    return tag.split("}", 1)[-1] if "}" in tag else tag


def _xml_text(node: ET.Element | None) -> str:
    if node is None:
        return ""
    return re.sub(r"\s+", " ", "".join(node.itertext())).strip()


def _xml_first(node: ET.Element, *names: str) -> str:
    wanted = {n.lower() for n in names}
    for child in node.iter():
        if _local_tag(child.tag).lower() in wanted:
            text = _xml_text(child)
            if text:
                return text
    return ""


def _xml_all(node: ET.Element, *names: str) -> list[str]:
    wanted = {n.lower() for n in names}
    out = []
    for child in node.iter():
        if _local_tag(child.tag).lower() in wanted:
            text = _xml_text(child)
            if text:
                out.append(text)
    return out


ENDNOTE_TYPE_MAP = {
    "journal article": "article",
    "article": "article",
    "book": "book",
    "book section": "incollection",
    "conference proceedings": "inproceedings",
    "conference paper": "inproceedings",
    "thesis": "phdthesis",
    "dissertation": "phdthesis",
    "report": "techreport",
    "web page": "misc",
    "electronic article": "article",
    "newspaper article": "article",
    "patent": "patent",
    "preprint": "preprint",
    "generic": "misc",
}


def parse_endnote_xml(text: str) -> list[dict[str, Any]]:
    """Parse EndNote XML export. Best-effort; unknown tags are ignored."""
    cleaned = text.strip()
    if not cleaned:
        return []
    # Some exports wrap multiple records without a single root.
    if not cleaned.lstrip().startswith("<"):
        return []
    try:
        root = ET.fromstring(cleaned)
    except ET.ParseError:
        try:
            root = ET.fromstring("<_wrap>" + cleaned + "</_wrap>")
        except ET.ParseError:
            return []
    records = [n for n in root.iter() if _local_tag(n.tag).lower() in {"record", "cite"}]
    if not records and _local_tag(root.tag).lower() in {"record", "cite"}:
        records = [root]
    entries: list[dict[str, Any]] = []
    for rec in records:
        typ_raw = _xml_first(rec, "ref-type", "reftype", "ref_type")
        typ_name = ""
        for child in rec.iter():
            if _local_tag(child.tag).lower() in {"ref-type", "reftype"}:
                typ_name = (child.attrib.get("name") or typ_raw or "").strip()
                break
        typ = ENDNOTE_TYPE_MAP.get(typ_name.lower(), "article" if "journal" in typ_name.lower() else "misc")
        authors = _xml_all(rec, "author")
        # EndNote sometimes nests secondary authors; keep unique order
        seen_au, uniq_au = set(), []
        for a in authors:
            if a not in seen_au:
                seen_au.add(a)
                uniq_au.append(a)
        title = _xml_first(rec, "title")
        year = _xml_first(rec, "year")
        if year:
            m = re.search(r"\d{4}", year)
            year = m.group(0) if m else year
        journal = _xml_first(rec, "secondary-title", "full-title", "periodical")
        doi = _xml_first(rec, "electronic-resource-num", "doi")
        if not doi:
            # sometimes in accession-num or urls
            blob = " ".join(_xml_all(rec, "url", "related-urls", "accession-num", "notes"))
            dm = re.search(r"10\.\d{4,9}/[-._;()/:A-Z0-9]+", blob, re.I)
            if dm:
                doi = dm.group(0)
        rec_id = _xml_first(rec, "rec-number", "id", "key")
        fields = {
            "author": " and ".join(uniq_au),
            "title": title,
            "year": year,
            "journal": journal,
            "volume": _xml_first(rec, "volume"),
            "number": _xml_first(rec, "number", "issue"),
            "pages": _xml_first(rec, "pages"),
            "doi": doi,
            "publisher": _xml_first(rec, "publisher"),
            "address": _xml_first(rec, "pub-location", "city"),
            "url": _xml_first(rec, "url"),
            "note": _xml_first(rec, "notes", "abstract", "research-notes"),
            "isbn": _xml_first(rec, "isbn", "issn"),
        }
        fields = {k: v for k, v in fields.items() if v}
        key = rec_id if rec_id and re.match(r"^[A-Za-z][A-Za-z0-9_:-]*$", rec_id) else ""
        if not key:
            fa = first_author_key(fields.get("author", "")) or "anon"
            slug = re.sub(r"[^A-Za-z0-9\u4e00-\u9fff]+", "", (title or "untitled"))[:16]
            key = f"{fa}{year or 'nd'}{slug}"
        entries.append({"id": key, "type": typ, "fields": fields, "aliases": [key]})
    return entries


ENW_TYPE_MAP = {
    "journal article": "article",
    "book": "book",
    "book section": "incollection",
    "conference proceedings": "inproceedings",
    "conference paper": "inproceedings",
    "thesis": "phdthesis",
    "report": "techreport",
    "web page": "misc",
    "electronic article": "article",
    "patent": "patent",
    "generic": "misc",
}


def parse_enw(text: str) -> list[dict[str, Any]]:
    """Parse EndNote tagged (.enw) or NoteExpress-like %0 records."""
    entries: list[dict[str, Any]] = []
    chunks: list[list[str]] = []
    cur: list[str] = []
    for line in text.splitlines():
        if line.startswith("%0") or line.strip() == "{参考文献":
            if cur:
                chunks.append(cur)
            cur = [line]
        elif line.strip() in {"}", "ER  -"} and cur:
            chunks.append(cur)
            cur = []
        elif cur:
            cur.append(line)
    if cur:
        chunks.append(cur)
    # If the file is a single record starting with %A/%T without %0
    if not chunks and re.search(r"^%[A-Z0-9] ", text, re.M):
        chunks = [text.splitlines()]
    for rec_lines in chunks:
        tags: dict[str, list[str]] = {}
        for line in rec_lines:
            m = re.match(r"%([A-Z0-9])\s+(.*)$", line)
            if m:
                tags.setdefault(m.group(1), []).append(m.group(2).strip())
            elif line.startswith("%") and len(line) >= 2:
                continue
        typ = ENW_TYPE_MAP.get((tags.get("0", ["generic"])[0] or "generic").lower(), "misc")
        authors = " and ".join(tags.get("A", []) + tags.get("E", []))
        title = (tags.get("T") or tags.get("B") or [""])[0]
        year = ""
        if tags.get("D"):
            m = re.search(r"\d{4}", tags["D"][0])
            year = m.group(0) if m else tags["D"][0]
        doi = (tags.get("R") or [""])[0]
        fields = {
            "author": authors,
            "title": title,
            "year": year,
            "journal": (tags.get("J") or tags.get("B") or [""])[0],
            "volume": (tags.get("V") or [""])[0],
            "number": (tags.get("N") or [""])[0],
            "pages": (tags.get("P") or [""])[0],
            "doi": doi,
            "publisher": (tags.get("I") or [""])[0],
            "address": (tags.get("C") or [""])[0],
            "url": (tags.get("U") or [""])[0],
            "note": " ".join(tags.get("X", []) + tags.get("Z", []) + tags.get("K", [])),
        }
        fields = {k: v for k, v in fields.items() if v}
        fa = first_author_key(authors) or "anon"
        slug = re.sub(r"[^A-Za-z0-9\u4e00-\u9fff]+", "", (title or "untitled"))[:16]
        key = f"{fa}{year or 'nd'}{slug}"
        entries.append({"id": key, "type": typ, "fields": fields, "aliases": [key]})
    return entries


CNKI_FIELD_MAP = {
    "题名": "title",
    "篇名": "title",
    "标题": "title",
    "title": "title",
    "作者": "author",
    "著者": "author",
    "author": "author",
    "刊名": "journal",
    "期刊": "journal",
    "来源": "journal",
    "journal": "journal",
    "年": "year",
    "年份": "year",
    "出版年": "year",
    "year": "year",
    "卷": "volume",
    "volume": "volume",
    "期": "number",
    "期号": "number",
    "number": "number",
    "页码": "pages",
    "页": "pages",
    "起止页": "pages",
    "pages": "pages",
    "doi": "doi",
    "DOI": "doi",
    "摘要": "note",
    "关键词": "keywords",
    "出版者": "publisher",
    "出版社": "publisher",
    "出版地": "address",
    "机构": "institution",
    "单位": "institution",
    "网址": "url",
    "url": "url",
}


def _cnki_flush(fields: dict[str, str], typ: str, entries: list[dict[str, Any]]) -> None:
    if not any(fields.get(k) for k in ("title", "author", "doi")):
        return
    authors = fields.get("author", "")
    authors = re.sub(r"[;；、]+", " and ", authors)
    authors = re.sub(r"\s+", " ", authors).strip()
    fields = dict(fields)
    fields["author"] = authors
    year = ""
    if fields.get("year"):
        m = re.search(r"\d{4}", fields["year"])
        year = m.group(0) if m else fields["year"]
        fields["year"] = year
    fa = first_author_key(authors) or "anon"
    slug = re.sub(r"[^A-Za-z0-9\u4e00-\u9fff]+", "", (fields.get("title") or "untitled"))[:16]
    key = f"{fa}{year or 'nd'}{slug}"
    fields = {k: v for k, v in fields.items() if v}
    entries.append({"id": key, "type": typ or "article", "fields": fields, "aliases": [key]})


def parse_cnki_text(text: str) -> list[dict[str, Any]]:
    """Parse common CNKI / NoteExpress text exports (【字段】, 字段=, or GB/T-like lines)."""
    entries: list[dict[str, Any]] = []
    # Block records with 【field】 or 字段=
    if re.search(r"【[^】]{1,12}】", text) or re.search(r"^(题名|篇名|作者|刊名)\s*[=:：]", text, re.M):
        current: dict[str, str] = {}
        typ = "article"
        def start_new():
            nonlocal current, typ
            _cnki_flush(current, typ, entries)
            current, typ = {}, "article"
        for raw in text.splitlines():
            line = raw.strip()
            if not line:
                if current:
                    start_new()
                continue
            m = re.match(r"【\s*([^】]+?)\s*】\s*(.*)$", line)
            if not m:
                m = re.match(r"^([\w\u4e00-\u9fff]{1,12})\s*[=:：]\s*(.+)$", line)
            if m:
                name, val = m.group(1).strip(), m.group(2).strip()
                key = CNKI_FIELD_MAP.get(name, CNKI_FIELD_MAP.get(name.lower(), ""))
                if name in {"文献类型", "类型"} or name.lower() in {"type"}:
                    typ = {"期刊": "article", "硕士": "mastersthesis", "博士": "phdthesis", "会议": "inproceedings", "专利": "patent"}.get(val, typ)
                    continue
                if key:
                    if key in current and current[key] and key == "author":
                        current[key] = current[key] + " and " + val
                    elif key not in current or not current[key]:
                        current[key] = val
                continue
            if re.match(r"^[-—]{3,}$", line) or line.startswith("【来源】") and current:
                start_new()
                if line.startswith("【来源】"):
                    # already handled if mapped; 来源 may be journal
                    pass
        start_new()
        if entries:
            return entries
    # Numbered GB/T-like lines: [1] Authors. Title[J]. Venue, year, vol(num): pages.
    line_re = re.compile(
        r"^\[?\d+\]?\s*(.+?)\.\s*(.+?)\s*\[([A-Z]+(?:/[A-Z]+)?)\]\.\s*(.+)$"
    )
    typ_map = {"J": "article", "M": "book", "C": "inproceedings", "D": "phdthesis", "N": "article", "P": "patent", "EB/OL": "misc", "R": "techreport"}
    found = []
    for raw in text.splitlines():
        line = raw.strip()
        m = line_re.match(line)
        if not m:
            continue
        authors, title, code, rest = m.group(1), m.group(2), m.group(3), m.group(4)
        typ = typ_map.get(code, "article")
        year = ""
        ym = re.search(r"(19|20)\d{2}", rest)
        if ym:
            year = ym.group(0)
        doi = ""
        dm = re.search(r"10\.\d{4,9}/[-._;()/:A-Z0-9]+", rest, re.I)
        if dm:
            doi = dm.group(0)
        journal = rest
        journal = re.sub(r",\s*(19|20)\d{2}.*$", "", journal).strip().rstrip(".,")
        fields = {"author": re.sub(r"[;；、]+", " and ", authors), "title": title.strip(), "year": year, "journal": journal, "doi": doi}
        vol = re.search(r",\s*(\d+)\s*(?:\((\d+)\))?", rest)
        if vol and year and vol.start() > rest.find(year):
            fields["volume"] = vol.group(1)
            if vol.group(2):
                fields["number"] = vol.group(2)
        pg = re.search(r":\s*([0-9]+\s*[-–—]\s*[0-9]+)", rest)
        if pg:
            fields["pages"] = pg.group(1).replace("—", "-").replace("–", "-")
        fields = {k: v for k, v in fields.items() if v}
        fa = first_author_key(fields.get("author", "")) or "anon"
        slug = re.sub(r"[^A-Za-z0-9\u4e00-\u9fff]+", "", title)[:16]
        key = f"{fa}{year or 'nd'}{slug}"
        found.append({"id": key, "type": typ, "fields": fields, "aliases": [key], "parse_confidence": "low"})
    return found


def parse_nbib(text: str) -> list[dict[str, Any]]:
    """Minimal PubMed nbib / MEDLINE tagged format."""
    entries: list[dict[str, Any]] = []
    current: dict[str, list[str]] = {}

    def flush():
        nonlocal current
        if not current:
            return
        authors = " and ".join(current.get("FAU", []) or current.get("AU", []))
        title = (current.get("TI") or [""])[0]
        year = ""
        if current.get("DP"):
            m = re.search(r"\d{4}", current["DP"][0])
            year = m.group(0) if m else ""
        doi = ""
        for aid in current.get("AID", []) + current.get("LID", []):
            if "doi" in aid.lower() or re.match(r"10\.\d{4,9}/", aid):
                doi = normalize_doi(aid.split("[")[0])
                break
        pmid = (current.get("PMID") or [""])[0]
        fields = {
            "author": authors,
            "title": title,
            "year": year,
            "journal": (current.get("JT") or current.get("TA") or [""])[0],
            "volume": (current.get("VI") or [""])[0],
            "number": (current.get("IP") or [""])[0],
            "pages": (current.get("PG") or [""])[0],
            "doi": doi,
            "pmid": pmid,
        }
        fields = {k: v for k, v in fields.items() if v}
        key = f"PMID{pmid}" if pmid else f"{first_author_key(authors) or 'anon'}{year or 'nd'}"
        entries.append({"id": key, "type": "article", "fields": fields, "aliases": [key]})
        current = {}

    last = None
    for line in text.splitlines():
        m = re.match(r"([A-Z]{2,4})\s*-\s*(.*)$", line)
        if m:
            tag, val = m.group(1), m.group(2).strip()
            if tag == "PMID" and current:
                flush()
            current.setdefault(tag, []).append(val)
            last = tag
        elif last and current and line.startswith("      "):
            current[last][-1] += " " + line.strip()
    flush()
    return entries


def detect_library_format(text: str, suffix: str = "") -> str:
    sfx = (suffix or "").lower()
    head = text.lstrip()
    if sfx == ".bib" or (head.startswith("@") and re.match(r"@[A-Za-z]+\s*\{", head)):
        return "bibtex"
    if sfx == ".ris" or head.startswith("TY  -") or re.search(r"^TY\s\s-", text, re.M):
        return "ris"
    if sfx in {".xml", ".enl"} or "<records" in head[:2000].lower() or "<record" in head[:2000].lower():
        if "<" in head[:200]:
            return "endnote-xml"
    if sfx in {".enw", ".ner"} or re.search(r"^%0\s+", text, re.M):
        return "enw"
    if sfx == ".nbib" or re.search(r"^PMID-\s+", text, re.M):
        return "nbib"
    if re.search(r"【[^】]{1,12}】", text) or re.search(r"^(题名|篇名|作者|刊名)\s*[=:：]", text, re.M):
        return "cnki"
    if re.search(r"^\[\d+\]\s+.+\[[A-Z]+(?:/[A-Z]+)?\]\.", text, re.M):
        return "cnki-gbt-lines"
    if head.startswith("@"):
        return "bibtex"
    return "unknown"


def parse_library_text(text: str, suffix: str = "") -> tuple[list[dict[str, Any]], str]:
    fmt = detect_library_format(text, suffix)
    parsers = {
        "bibtex": parse_bibtex,
        "ris": parse_ris,
        "endnote-xml": parse_endnote_xml,
        "enw": parse_enw,
        "nbib": parse_nbib,
        "cnki": parse_cnki_text,
        "cnki-gbt-lines": parse_cnki_text,
    }
    if fmt in parsers:
        entries = parsers[fmt](text)
        if entries:
            return entries, fmt
    # Fallback chain if the suffix/guess was wrong or parse was empty.
    for name, fn in (("ris", parse_ris), ("endnote-xml", parse_endnote_xml), ("enw", parse_enw),
                     ("nbib", parse_nbib), ("cnki", parse_cnki_text), ("bibtex", parse_bibtex)):
        if name == fmt:
            continue
        try:
            entries = fn(text)
        except Exception:
            continue
        if entries:
            return entries, name
    return [], fmt if fmt != "unknown" else "unknown"


def load_library(path: Path) -> list[dict[str, Any]]:
    text = read_text_auto(Path(path))
    entries, _fmt = parse_library_text(text, Path(path).suffix)
    return entries


def load_library_with_format(path: Path) -> tuple[list[dict[str, Any]], str]:
    text = read_text_auto(Path(path))
    return parse_library_text(text, Path(path).suffix)


def field(entry: dict[str, Any], *names: str) -> str:
    fields = entry.get("fields") or {}
    for n in names:
        v = fields.get(n.lower())
        if v:
            return str(v)
    return ""


def entry_year(entry: dict[str, Any]) -> str:
    y = field(entry, "year", "date")
    m = re.search(r"\d{4}", y)
    return m.group(0) if m else ""


def dump_bibtex(entries: list[dict[str, Any]]) -> str:
    blocks = []
    for e in entries:
        typ = e.get("type") or "article"
        lines = [f"@{typ}{{{e['id']},"]
        aliases = [a for a in e.get("aliases", []) if a != e["id"]]
        fields = dict(e.get("fields") or {})
        if aliases and "ids" not in fields:
            fields["ids"] = ", ".join(aliases)
        if e.get("merge_note") and "note" in fields:
            fields["note"] = (fields.get("note", "") + " " + e["merge_note"]).strip()
        elif e.get("merge_note"):
            fields["note"] = e["merge_note"]
        for k, v in fields.items():
            if v is None or str(v).strip() == "":
                continue
            val = str(v).replace("{", "").replace("}", "")
            lines.append(f"  {k} = {{{val}}},")
        lines.append("}")
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks) + ("\n" if blocks else "")

RIS_TYPE_MAP = {
    "article": "JOUR",
    "book": "BOOK",
    "inproceedings": "CONF",
    "conference": "CONF",
    "incollection": "CHAP",
    "phdthesis": "THES",
    "mastersthesis": "THES",
    "techreport": "RPRT",
    "misc": "GEN",
    "preprint": "INPR",
    "patent": "PAT",
    "unpublished": "UNPB",
}


def dump_ris(entries: list[dict[str, Any]]) -> str:
    blocks = []
    for e in entries:
        typ = RIS_TYPE_MAP.get((e.get("type") or "article").lower(), "GEN")
        f = e.get("fields") or {}
        lines = [f"TY  - {typ}", f"ID  - {e['id']}"]
        for au in re.split(r"\s+and\s+", f.get("author") or "", flags=re.I):
            if au.strip():
                lines.append(f"AU  - {au.strip()}")
        if f.get("title"):
            lines.append(f"TI  - {f['title']}")
        if f.get("year"):
            lines.append(f"PY  - {f['year']}")
        if f.get("journal"):
            lines.append(f"JO  - {f['journal']}")
        if f.get("volume"):
            lines.append(f"VL  - {f['volume']}")
        if f.get("number"):
            lines.append(f"IS  - {f['number']}")
        pages = f.get("pages") or ""
        if pages:
            parts = re.split(r"[-–—]", pages, maxsplit=1)
            lines.append(f"SP  - {parts[0].strip()}")
            if len(parts) == 2 and parts[1].strip():
                lines.append(f"EP  - {parts[1].strip()}")
        if f.get("doi"):
            lines.append(f"DO  - {f['doi']}")
        if f.get("url"):
            lines.append(f"UR  - {f['url']}")
        if f.get("note"):
            lines.append(f"N1  - {f['note']}")
        lines.append("ER  - ")
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks) + ("\n" if blocks else "")

