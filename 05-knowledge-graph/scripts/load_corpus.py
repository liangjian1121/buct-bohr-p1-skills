#!/usr/bin/env python3
"""Load the two-paper corpus from whatever files the case actually provides.

Known names from the live statement: corpus-manifest.json, material.json,
primary-material.json, secondary-material.json. Other JSON/Markdown/text
files are inspected if present. Missing files are recorded, never invented.

Root DOI/title/authors belong to the first paper only. The same paper in
multiple formats is one source, not two papers. Locators are input
paragraph_id values (JATS), not invented PDF pages.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from common import (  # noqa: E402
    as_string_list,
    load_json,
    normalize_key,
    normalize_text,
    write_json,
)

TEXT_KEYS = ("text", "content", "body", "paragraph", "paragraph_text", "full_text", "value", "xml_text", "jats_text", "plain", "plain_text")
ID_KEYS = ("paragraph_id", "para_id", "jats_id", "jatsId", "p_id", "pid", "id", "xml:id", "xml_id")
SECTION_KEYS = ("section", "section_title", "heading", "sec", "parent_section", "section_id")
SOURCE_KEYS = ("source_id", "sourceId", "paper_id", "paperId", "doc_id", "document_id", "role")
PAPER_LIST_KEYS = ("papers", "documents", "items", "sources", "records", "corpus", "entries", "works")
SKIP_JSON_NAMES = {
    "inventory.json",
    "case_meta.json",
    "corpus.json",
    "candidates.json",
    "annotations.json",
    "sample_annotations.json",
    "graph.json",
    "graph_raw.json",
    "graph.md",
    "graph.ttl",
    "alignment.json",
    "validation.json",
    "queries.json",
    "result.json",
    "case.json",
    "sample_case.json",
    "task.md",
    "sample_task.md",
    "readme.md",
    "skill.md",
    "corpus_summary.json",
}


def first_str(obj: dict, keys: tuple[str, ...]) -> str:
    for key in keys:
        val = obj.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()
    return ""


def paper_sort_key(paper: dict) -> tuple[int, str]:
    role = (paper.get("role") or paper.get("source_id") or "").lower()
    order = {"primary": 0, "main": 0, "first": 0, "secondary": 1, "second": 1}.get(role, 8)
    return (order, paper.get("source_id") or "")


def guess_role(name: str, explicit: str = "") -> str:
    text = f"{explicit} {name}".lower()
    if re.search(r"\bsecondary\b", text) or "second" in text:
        return "secondary"
    if re.search(r"\bprimary\b", text) or "first" in text or "main" in text:
        return "primary"
    return ""


def parse_authors(value: Any) -> list[str]:
    return as_string_list(value)


TEXT_NAME_HINT = re.compile(
    r"(material|paper|paragraph|corpus|primary|secondary|article|fulltext|body|manifest)",
    re.I,
)


def iter_json_files(work_dir: Path) -> list[Path]:
    """Discover material files once, preferring the work-root copy over input_copy."""
    found: dict[str, Path] = {}
    search_roots = [work_dir, work_dir / "input_copy"]
    for root in search_roots:
        if not root.is_dir():
            continue
        for path in sorted(root.rglob("*")):
            if not path.is_file():
                continue
            if path.suffix.lower() not in {".json", ".md", ".txt"}:
                continue
            name = path.name
            lowered = name.lower()
            if lowered in SKIP_JSON_NAMES or name.startswith("."):
                continue
            if path.suffix.lower() in {".md", ".txt"} and not TEXT_NAME_HINT.search(name):
                # task.md, README, and similar notes are not papers.
                continue
            # Prefer the first hit (work root before input_copy).
            if lowered not in found:
                found[lowered] = path
    return list(found.values())


def load_manifest(work_dir: Path, warnings: list[str]) -> list[dict[str, Any]]:
    papers: list[dict[str, Any]] = []
    seen_names = set()
    for name in ("corpus-manifest.json", "manifest.json"):
        for base in (work_dir, work_dir / "input_copy"):
            path = base / name
            if not path.is_file() or name in seen_names:
                continue
            seen_names.add(name)
            data = load_json(path, optional=True)
            origin = name
            papers.extend(extract_manifest_papers(data, origin))
    if not papers:
        warnings.append("corpus-manifest.json was not found; paper metadata will come from material files if present")
    return papers


def extract_manifest_papers(data: Any, origin: str) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    candidates: list[Any] = []
    if isinstance(data, list):
        candidates = data
    elif isinstance(data, dict):
        for key in PAPER_LIST_KEYS:
            if isinstance(data.get(key), list):
                candidates = data[key]
                break
        else:
            if any(k in data for k in ("doi", "title", "authors", "source_id")):
                candidates = [data]
    for item in candidates:
        if not isinstance(item, dict):
            continue
        source_id = first_str(item, SOURCE_KEYS) or first_str(item, ("id", "name"))
        role = guess_role(source_id, first_str(item, ("role",)))
        paper = {
            "source_id": source_id or role or "",
            "role": role,
            "doi": first_str(item, ("doi", "DOI", "id_doi")),
            "title": first_str(item, ("title", "name", "article_title")),
            "authors": parse_authors(item.get("authors") or item.get("author") or item.get("creator")),
            "license": first_str(item, ("license", "licence", "rights")),
            "source_hash": first_str(item, ("source_hash", "hash", "sha256", "checksum")),
            "files": as_string_list(item.get("file") or item.get("files") or item.get("path")),
            "metadata_origin": origin,
            "paragraphs": [],
        }
        found.append(paper)
    return found


def paragraph_from_obj(obj: dict, default_source: str, origin: str, index: int) -> dict[str, Any] | None:
    text = first_str(obj, TEXT_KEYS)
    if not text and isinstance(obj.get("paragraphs"), str):
        text = obj["paragraphs"].strip()
    if not text:
        return None
    pid = first_str(obj, ID_KEYS)
    id_kind = "input-provided"
    id_note = "Locator taken from the input record. Treat as an organizer JATS paragraph_id when that is what the case provides; not an invented PDF page."
    if not pid:
        pid = f"skill-seq-{default_source or 'doc'}-{index:04d}"
        id_kind = "skill-sequential"
        id_note = "No paragraph_id was present on this record, so a sequential id was assigned for processing. This is not an official JATS id and not a PDF page number."
    source_id = first_str(obj, SOURCE_KEYS) or default_source
    section = first_str(obj, SECTION_KEYS)
    # Never promote a 'page' field into an official PDF page claim.
    input_page = obj.get("page") or obj.get("page_no") or obj.get("pdf_page")
    para = {
        "source_id": source_id,
        "paragraph_id": str(pid),
        "section": section,
        "text": text,
        "id_kind": id_kind,
        "id_note": id_note,
        "origin_file": origin,
    }
    if input_page not in (None, ""):
        para["input_page_field"] = input_page
        para["input_page_note"] = (
            "An input record contained a page-like field. It is preserved as input_page_field only. "
            "Do not treat a Skill-built page 1 as the original PDF page. Official locators in this task are paragraph_id values."
        )
    return para


def walk_paragraphs(data: Any, default_source: str, origin: str) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()

    def add(para: dict[str, Any] | None) -> None:
        if not para:
            return
        key = (para.get("source_id") or "", para.get("paragraph_id") or "")
        if key in seen and key[1]:
            # Prefer the longer text if the same id appears again.
            for i, existing in enumerate(out):
                if (existing.get("source_id") or "", existing.get("paragraph_id") or "") == key:
                    if len(para.get("text") or "") > len(existing.get("text") or ""):
                        out[i] = para
                    return
            return
        seen.add(key)
        out.append(para)

    def walk(node: Any, source: str, idx: list[int]) -> None:
        if isinstance(node, dict):
            local_source = first_str(node, SOURCE_KEYS) or source
            # A dict that itself looks like a paragraph.
            if any(k in node for k in TEXT_KEYS) and not any(isinstance(node.get(k), (list, dict)) and k in TEXT_KEYS for k in TEXT_KEYS):
                idx[0] += 1
                add(paragraph_from_obj(node, local_source, origin, idx[0]))
            for key, val in node.items():
                if key in {"papers", "documents", "primary", "secondary", "material", "materials"}:
                    walk(val, guess_role(key, local_source) or local_source, idx)
                elif key in {"paragraphs", "passages", "sections", "body", "content_list", "paras", "items", "sec", "jats", "article", "back", "front", "p"}:
                    if isinstance(val, list):
                        for item in val:
                            if isinstance(item, str) and item.strip():
                                idx[0] += 1
                                add(paragraph_from_obj({"text": item, "source_id": local_source}, local_source, origin, idx[0]))
                            else:
                                walk(item, local_source, idx)
                    else:
                        walk(val, local_source, idx)
                else:
                    walk(val, local_source, idx)
        elif isinstance(node, list):
            for item in node:
                walk(item, source, idx)

    walk(data, default_source, [0])
    return out


def metadata_from_obj(data: Any) -> dict[str, Any]:
    if not isinstance(data, dict):
        return {}
    return {
        "doi": first_str(data, ("doi", "DOI")),
        "title": first_str(data, ("title", "article_title", "name")),
        "authors": parse_authors(data.get("authors") or data.get("author")),
        "license": first_str(data, ("license", "licence", "rights")),
        "source_id": first_str(data, SOURCE_KEYS),
        "role": guess_role(first_str(data, SOURCE_KEYS), first_str(data, ("role",))),
    }


def merge_paper(base: dict[str, Any], extra: dict[str, Any]) -> dict[str, Any]:
    out = dict(base)
    for key in ("doi", "title", "license", "source_hash", "metadata_origin", "role", "source_id"):
        if not out.get(key) and extra.get(key):
            out[key] = extra[key]
    if extra.get("authors"):
        out["authors"] = unique_keep(out.get("authors") or [], extra["authors"])
    if extra.get("files"):
        out["files"] = unique_keep(out.get("files") or [], extra["files"])
    paras = list(out.get("paragraphs") or [])
    seen = {(p.get("source_id"), p.get("paragraph_id")) for p in paras}
    for para in extra.get("paragraphs") or []:
        key = (para.get("source_id"), para.get("paragraph_id"))
        if key in seen:
            continue
        paras.append(para)
        seen.add(key)
    out["paragraphs"] = paras
    return out


def unique_keep(a: list[str], b: list[str]) -> list[str]:
    out, seen = [], set()
    for item in list(a) + list(b):
        if not item or item in seen:
            continue
        seen.add(item)
        out.append(item)
    return out


def assign_source_ids(papers: list[dict[str, Any]], warnings: list[str]) -> list[dict[str, Any]]:
    # Collapse records that share a DOI or a normalized title.
    groups: list[dict[str, Any]] = []
    for paper in papers:
        doi = (paper.get("doi") or "").strip().lower()
        title_key = normalize_key(paper.get("title") or "")
        matched = None
        for existing in groups:
            if doi and (existing.get("doi") or "").strip().lower() == doi:
                matched = existing
                break
            if title_key and normalize_key(existing.get("title") or "") == title_key and title_key:
                matched = existing
                break
            if paper.get("source_id") and existing.get("source_id") == paper.get("source_id"):
                matched = existing
                break
        if matched:
            warnings.append(
                f"Merged two records for the same paper (doi={doi or 'n/a'}, title={paper.get('title') or 'n/a'}). "
                "Multiple formats of one paper are not cross-paper evidence."
            )
            merged = merge_paper(matched, paper)
            matched.clear()
            matched.update(merged)
        else:
            groups.append(paper)

    # Fill roles and source_ids. Primary first.
    groups.sort(key=paper_sort_key)
    used = set()
    # If no role yet, the first remaining paper is primary, the next is secondary.
    for i, paper in enumerate(groups):
        role = paper.get("role") or ""
        if not role:
            role = "primary" if i == 0 else ("secondary" if i == 1 else f"paper{i+1}")
            paper["role"] = role
        sid = paper.get("source_id") or role
        # Keep uniqueness.
        base = sid or role
        cand = base
        n = 2
        while cand in used:
            cand = f"{base}-{n}"
            n += 1
        paper["source_id"] = cand
        used.add(cand)
        for para in paper.get("paragraphs") or []:
            if not para.get("source_id"):
                para["source_id"] = cand
            # If a paragraph was labeled with a generic id before source assignment, keep it
            # but do not rewrite official ids.
    return groups


def maybe_parse_input_xml(work_dir: Path, papers: list[dict[str, Any]], warnings: list[str], notes: list[str]) -> None:
    """Optionally cross-check JATS-like XML supplied as case input. Do not ship XML in the Skill."""
    xml_paths: list[Path] = []
    for base in (work_dir, work_dir / "input_copy"):
        if not base.is_dir():
            continue
        for path in base.rglob("*.xml"):
            if path.is_file() and not any(part.startswith(".") for part in path.relative_to(base).parts):
                xml_paths.append(path)
    if not xml_paths:
        return
    notes.append(
        f"Found {len(xml_paths)} XML file(s) in the case input. They are used only as a cross-check "
        "when present (for example secondary-publisher.xml). The Skill does not ship XML resources."
    )
    try:
        import xml.etree.ElementTree as ET
    except Exception as exc:  # pragma: no cover
        warnings.append(f"Python XML parser unavailable; input XML was not cross-checked: {exc}")
        return
    for path in xml_paths:
        try:
            tree = ET.parse(path)
            root = tree.getroot()
        except Exception as exc:
            warnings.append(f"Could not parse input XML {path.name}: {exc}")
            continue
        xml_paras: dict[str, str] = {}
        for elem in root.iter():
            tag = elem.tag.split("}")[-1].lower() if isinstance(elem.tag, str) else ""
            pid = elem.attrib.get("id") or elem.attrib.get("xml:id") or ""
            if tag in {"p", "paragraph"} and pid:
                text = normalize_text("".join(elem.itertext()))
                if text:
                    xml_paras[pid] = text
        if not xml_paras:
            notes.append(f"{path.name} contained no identifiable paragraph ids for cross-check.")
            continue
        matched = 0
        for paper in papers:
            for para in paper.get("paragraphs") or []:
                ref = xml_paras.get(para.get("paragraph_id") or "")
                if ref and normalize_text(para.get("text") or "") != ref:
                    warnings.append(
                        f"Input XML {path.name} text for paragraph_id={para.get('paragraph_id')} differs from the JSON/Markdown paragraph. Kept the material-file text and recorded the conflict."
                    )
                    para.setdefault("xml_crosscheck", "text_mismatch")
                elif ref:
                    matched += 1
                    para.setdefault("xml_crosscheck", "text_match")
        notes.append(f"XML cross-check {path.name}: {matched} paragraph ids matched material text.")


def load_text_file_as_paragraphs(path: Path, default_source: str) -> list[dict[str, Any]]:
    text = path.read_text(encoding="utf-8")
    chunks = re.split(r"\n\s*\n", text)
    paras = []
    for i, chunk in enumerate(chunks, 1):
        chunk = chunk.strip()
        if not chunk:
            continue
        section = ""
        m = re.match(r"^(#{1,6}\s+.+|[A-Z][A-Za-z0-9 ,;:-]{2,80})$", chunk.splitlines()[0].strip())
        if m and len(chunk.splitlines()) > 1:
            section = re.sub(r"^#+\s*", "", m.group(0)).strip()
        paras.append({
            "source_id": default_source,
            "paragraph_id": f"skill-seq-{default_source}-{i:04d}",
            "section": section,
            "text": chunk,
            "id_kind": "skill-sequential",
            "id_note": "Paragraph boundaries were inferred from a text file. These ids are not official JATS ids and not PDF page numbers.",
            "origin_file": path.name,
        })
    return paras



def redistribute_paragraphs(papers: list[dict], warnings: list[str]) -> list[dict]:
    """Move paragraphs onto the paper that owns their source_id.

    A combined index such as material.json must not become a third paper
    that mixes two sources.
    """
    by_sid = {p.get("source_id"): p for p in papers if p.get("source_id")}
    buckets: dict[str, list] = {sid: [] for sid in by_sid}
    unmatched: list[dict] = []
    for paper in papers:
        for para in paper.get("paragraphs") or []:
            sid = para.get("source_id") or paper.get("source_id") or ""
            if sid in buckets:
                para["source_id"] = sid
                buckets[sid].append(para)
            else:
                unmatched.append((paper, para))

    kept: list[dict] = []
    used_papers = set()
    for paper in papers:
        sid = paper.get("source_id") or ""
        if sid in buckets and sid not in used_papers:
            paper["paragraphs"] = _dedupe_paragraphs(buckets[sid])
            used_papers.add(sid)
            kept.append(paper)
        elif sid not in buckets:
            # Paper with no source_id or unknown id: keep leftover paragraphs.
            leftovers = [para for src, para in unmatched if src is paper]
            has_meta = any(paper.get(k) for k in ("doi", "title", "authors", "license"))
            if leftovers or has_meta:
                paper["paragraphs"] = _dedupe_paragraphs(leftovers)
                kept.append(paper)
            else:
                warnings.append(
                    f"Dropped a wrapper record from {paper.get('metadata_origin') or paper.get('files')} "
                    "after moving its paragraphs onto the papers named in those records."
                )
    return kept


def _dedupe_paragraphs(paras: list[dict]) -> list[dict]:
    seen = set()
    uniq = []
    for para in paras:
        key = (para.get("source_id") or "", para.get("paragraph_id") or "", para.get("text") or "")
        if key in seen:
            continue
        seen.add(key)
        uniq.append(para)
    return uniq



def apply_root_metadata(case: Any, papers: list[dict[str, Any]], notes: list[str]) -> None:
    """Root DOI/title/authors belong to the first paper only."""
    if not isinstance(case, dict) or not papers:
        return
    root_doi = case.get("doi") or case.get("DOI")
    root_title = case.get("title")
    root_authors = parse_authors(case.get("authors") or case.get("author"))
    primary = next((p for p in papers if p.get("role") == "primary"), papers[0])
    if isinstance(root_doi, str) and root_doi.strip() and not primary.get("doi"):
        primary["doi"] = root_doi.strip()
        notes.append("Applied root-level DOI from case.json to the first paper only.")
    if isinstance(root_title, str) and root_title.strip() and not primary.get("title"):
        primary["title"] = root_title.strip()
        notes.append("Applied root-level title from case.json to the first paper only.")
    if root_authors and not primary.get("authors"):
        primary["authors"] = root_authors
        notes.append("Applied root-level authors from case.json to the first paper only.")
    # Guard: never copy onto secondary even if primary already had metadata.
    for paper in papers:
        if paper is primary:
            continue
        if isinstance(root_doi, str) and paper.get("doi") == root_doi and primary.get("doi") == root_doi:
            # possible error if two papers were given the same root doi; warn later in validation
            notes.append("Root-level DOI equals a non-primary paper's DOI; this will be flagged if the papers are distinct.")


def main() -> int:
    parser = argparse.ArgumentParser(description="Load and normalize the case corpus.")
    parser.add_argument("--work-dir", required=True)
    args = parser.parse_args()
    work_dir = Path(args.work_dir)
    warnings: list[str] = []
    notes: list[str] = []
    missing: list[str] = []

    case = load_json(work_dir / "case.json", optional=True) or load_json(work_dir / "input_copy" / "case.json", optional=True)

    papers = load_manifest(work_dir, warnings)

    # Collect paragraphs from known and unknown material files.
    material_files = iter_json_files(work_dir)
    known_first = ["primary-material.json", "secondary-material.json", "material.json"]
    material_files.sort(key=lambda p: (known_first.index(p.name) if p.name in known_first else 50, p.name))

    extra_papers: list[dict[str, Any]] = []
    for path in material_files:
        if path.name in {"corpus-manifest.json", "manifest.json"}:
            continue
        origin = path.name
        default_source = guess_role(path.name)
        if path.suffix.lower() == ".json":
            try:
                data = load_json(path)
            except json.JSONDecodeError as exc:
                warnings.append(f"{origin} is not valid JSON: {exc}")
                continue
            meta = metadata_from_obj(data)
            paras = walk_paragraphs(data, meta.get("source_id") or default_source, origin)
            if not paras and not any(meta.get(k) for k in ("doi", "title", "authors")):
                continue
            source_hint = meta.get("source_id") or default_source
            # Attach paragraphs to matching existing paper, else create a paper record.
            paper = {
                "source_id": source_hint,
                "role": meta.get("role") or default_source,
                "doi": meta.get("doi") or "",
                "title": meta.get("title") or "",
                "authors": meta.get("authors") or [],
                "license": meta.get("license") or "",
                "source_hash": "",
                "files": [origin],
                "metadata_origin": origin,
                "paragraphs": paras,
            }
            extra_papers.append(paper)
        else:
            source_hint = default_source or path.stem
            paras = load_text_file_as_paragraphs(path, source_hint)
            if paras:
                extra_papers.append({
                    "source_id": source_hint,
                    "role": default_source,
                    "doi": "",
                    "title": "",
                    "authors": [],
                    "license": "",
                    "source_hash": "",
                    "files": [origin],
                    "metadata_origin": origin,
                    "paragraphs": paras,
                })

    all_papers = papers + extra_papers
    if not all_papers:
        missing.append("no paper materials could be loaded")
    all_papers = assign_source_ids(all_papers, warnings)
    all_papers = redistribute_paragraphs(all_papers, warnings)
    cleaned = []
    for paper in all_papers:
        has_meta = bool(paper.get("doi") or paper.get("title") or paper.get("authors") or paper.get("license"))
        has_paras = bool(paper.get("paragraphs"))
        if not has_paras:
            warnings.append(
                f"Dropped {paper.get('source_id') or paper.get('files')} because it had no paragraphs after source assignment "
                "(usually a combined index such as material.json)."
            )
            continue
        cleaned.append(paper)
        _ = has_meta
    all_papers = cleaned

    # Re-bind paragraph source_ids that still look empty or that belong to a known paper by doi in the index.
    by_id = {p["source_id"]: p for p in all_papers}
    for paper in all_papers:
        for para in paper["paragraphs"]:
            if para.get("source_id") not in by_id:
                # Keep an explicit foreign source if we later create it; otherwise inherit.
                if not para.get("source_id"):
                    para["source_id"] = paper["source_id"]

    apply_root_metadata(case, all_papers, notes)
    maybe_parse_input_xml(work_dir, all_papers, warnings, notes)

    # Hash check when a real-looking hash is provided and the file exists.
    for paper in all_papers:
        h = paper.get("source_hash") or ""
        if h.startswith("sha256:") and "sample-not-a-real-hash" in h:
            notes.append(f"{paper.get('source_id')}: sample placeholder hash was not verified.")
        elif h.startswith("sha256:"):
            digest = h.split(":", 1)[1].strip()
            matched = False
            for fname in paper.get("files") or []:
                fpath = work_dir / fname
                if not fpath.is_file():
                    fpath = work_dir / "input_copy" / fname
                if fpath.is_file():
                    got = hashlib.sha256(fpath.read_bytes()).hexdigest()
                    if got.lower() == digest.lower():
                        notes.append(f"{paper.get('source_id')}: sha256 of {fname} matched the manifest.")
                    else:
                        warnings.append(f"{paper.get('source_id')}: sha256 of {fname} did not match the manifest.")
                    matched = True
            if not matched:
                notes.append(f"{paper.get('source_id')}: manifest hash present but the referenced file was not found for verification.")

    roles = {p.get("role") for p in all_papers}
    if "primary" not in roles:
        warnings.append("No paper was identified as primary.")
    if "secondary" not in roles:
        warnings.append("No paper was identified as secondary. The live task expects two independent papers.")

    total_paras = sum(len(p.get("paragraphs") or []) for p in all_papers)
    if total_paras == 0:
        missing.append("no paragraphs were found in the provided materials")

    corpus = {
        "papers": all_papers,
        "warnings": warnings,
        "notes": notes,
        "missing": missing,
        "locator_policy": (
            "Use organizer JATS paragraph_id values from the input. "
            "This package may have no PDF page numbers. Do not call a self-built page 1 the original PDF page."
        ),
    }
    write_json(work_dir / "corpus.json", corpus)
    print(
        f"loaded {len(all_papers)} paper(s), {total_paras} paragraph(s); "
        f"warnings={len(warnings)} missing={len(missing)}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
