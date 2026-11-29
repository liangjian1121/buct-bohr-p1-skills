#!/usr/bin/env python3
"""Conservative mention candidates from the loaded corpus only.

Authors and abbreviations are taken from text or the corpus manifest.
Method-like phrases and valued metrics are extracted only when the span
literally appears in a paragraph. Nothing is invented from world knowledge.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from common import (  # noqa: E402
    load_json,
    normalize_key,
    normalize_text,
    short_quote,
    write_json,
)

ABBR_PAT = re.compile(
    r"(?<![A-Za-z])([A-Za-z][A-Za-z0-9][\w\- ]{1,80}?)\s+[\(（]\s*([A-Z][A-Z0-9][-A-Z0-9]{0,11})\s*[\)）]"
)
METHOD_CUES = (
    "filtration", "assembly", "deposition", "polymerization", "annealing",
    "spectroscopy", "chromatography", "microscopy", "diffraction", "titration",
    "algorithm", "model", "network", "learning", "assay", "protocol",
    "synthesis", "reduction", "oxidation", "calculation", "simulation",
    "alignment", "extraction", "training", "inference", "clustering",
)
MATERIAL_CUES = (
    "oxide", "membrane", "film", "catalyst", "polymer", "composite",
    "nanotube", "graphene", "hydrogel", "electrode", "alloy", "crystal",
    "solution", "dispersion", "substrate", "reagent",
)
TASK_CUES = (
    "rejection", "classification", "detection", "prediction", "separation",
    "adsorption", "removal", "translation", "recognition", "segmentation",
    "optimization", "evaluation",
)
METRIC_NAMES = (
    "rejection rate", "rejection", "accuracy", "precision", "recall",
    "f1", "auc", "rmse", "mae", "yield", "conversion", "selectivity",
    "water flux", "flux", "capacity", "efficiency", "error", "score",
)
PREP_PAT = re.compile(
    r"\b(?:by|using|via|through)\s+((?:[A-Za-z][A-Za-z0-9+\-]+(?:\s+|$)){1,6}?)"
    r"(?=(?:to|for|and|in|at|on|with|under|,|;|\.))",
    re.I,
)
WE_USE_PAT = re.compile(
    r"\b(?:we\s+(?:use|used|assemble|assembled|prepare|prepared|propose|proposed|evaluate|evaluated|perform|performed)|in this (?:work|paper|study))\b[^. ]{0,20}\s+"
    r"(?:by\s+|using\s+|via\s+)?"
    r"([A-Za-z][A-Za-z0-9+\-][A-Za-z0-9+\- ]{2,60})",
    re.I,
)
# Valued metric: "rejection rate of 98%" or "water flux was 12 L m-2 h-1"
VALUE_PAT = re.compile(
    r"(?P<name>rejection rate|water flux|accuracy|precision|recall|f1(?:-score)?|"
    r"auc|rmse|mae|yield|conversion|selectivity|capacity|efficiency|flux)\s+"
    r"(?:of|was|is|reached(?:\s+a)?|=|:)\s*"
    r"(?P<value>\d+(?:\.\d+)?(?:\s*%)?)",
    re.I,
)
SENTENCE_PAT = re.compile(r"(?<=[。！？!?.;；])\s+|\n+")
CONDITION_PAT = re.compile(
    r"\b(?:at|under)\s+(\d+(?:\.\d+)?\s*(?:bar|kpa|mpa|°c|c|k|pa|atm|h|hours|min)\b(?:\s+and\s+\d+(?:\.\d+)?\s*(?:bar|kpa|mpa|°c|c))?)",
    re.I,
)
CITED_PAT = re.compile(
    r"\b(?:previous studies|prior work|has been studied|have used|was reported|were reported|et al\.|others have)\b",
    re.I,
)
SELF_PAT = re.compile(
    r"\b(?:in this work|in this paper|in this study|the present study|we use|we used|we prepare|we assemble|we propose|these values apply only)\b",
    re.I,
)


def guess_type(name: str, default: str = "unknown") -> str:
    key = normalize_key(name)
    for cue in METHOD_CUES:
        if cue in key:
            return "method"
    for cue in MATERIAL_CUES:
        if cue in key:
            return "material"
    for cue in TASK_CUES:
        if cue in key and not any(m in key for m in ("rate", "flux", "accuracy")):
            return "task"
    for cue in METRIC_NAMES:
        if cue in key:
            return "metric"
    return default


def stance_of(paragraph: dict) -> str:
    text = paragraph.get("text") or ""
    section = (paragraph.get("section") or "").lower()
    cited = bool(CITED_PAT.search(text))
    selfish = bool(SELF_PAT.search(text))
    if selfish and not cited:
        return "self"
    if cited and not selfish:
        return "cited"
    if "related" in section or section.startswith("intro"):
        if cited:
            return "cited"
    if section in {"methods", "results", "conclusions", "abstract"} and selfish:
        return "self"
    if cited and selfish:
        return "unclear"
    return "unclear"


def evidence(para: dict, quote: str, strength: str = "direct") -> dict[str, Any]:
    return {
        "source_id": para.get("source_id") or "",
        "paragraph_id": para.get("paragraph_id") or "",
        "quote": short_quote(quote, 200),
        "section": para.get("section") or "",
        "evidence_strength": strength,
        "locator_kind": para.get("id_kind") or "input-provided",
    }


def add_mention(mentions: list[dict], *, name: str, typ: str, para: dict, quote: str,
                stance: str, aliases: list[str] | None = None, value: str = "",
                condition: str = "", instance_kind: str = "", origin: str = "text",
                strength: str = "direct") -> None:
    name = normalize_text(name)
    if not name or len(name) < 2:
        return
    # Drop overly generic captures.
    if normalize_key(name) in {"the", "this", "that", "we", "a", "an", "in this work", "in this paper"}:
        return
    typ = typ if typ else guess_type(name)
    if typ == "metric" or value:
        kind = "instance"
    elif typ in {"paper", "researcher"}:
        kind = "identity"
    elif typ in {"material", "method", "task"}:
        kind = "concept"
    else:
        kind = instance_kind or "concept"
    mentions.append({
        "name": name,
        "type": typ,
        "aliases": [a for a in (aliases or []) if a and a != name],
        "source_id": para.get("source_id") or "",
        "paragraph_id": para.get("paragraph_id") or "",
        "quote": short_quote(quote or name, 200),
        "stance": stance,
        "value": normalize_text(value),
        "condition": normalize_text(condition),
        "instance_kind": kind,
        "origin": origin,
        "evidence": [evidence(para, quote or name, strength)],
    })


def load_annotations(work_dir: Path) -> dict[str, Any]:
    for name in ("annotations.json", "sample_annotations.json"):
        for base in (work_dir, work_dir / "input_copy"):
            path = base / name
            if path.is_file():
                data = load_json(path, optional=True)
                if isinstance(data, dict):
                    return data
    return {}


def mentions_from_annotations(ann: dict, papers: list[dict]) -> tuple[list[dict], list[dict], list[str]]:
    mentions: list[dict] = []
    relations: list[dict] = []
    warnings: list[str] = []
    para_index = {}
    for paper in papers:
        for para in paper.get("paragraphs") or []:
            para_index[(para.get("source_id"), para.get("paragraph_id"))] = para

    for item in ann.get("entities") or []:
        if not isinstance(item, dict):
            continue
        name = item.get("mention") or item.get("name") or ""
        sid = item.get("source_id") or ""
        pid = item.get("paragraph_id") or ""
        para = para_index.get((sid, pid))
        if not para:
            warnings.append(f"annotation entity {name!r} refers to missing paragraph {sid}/{pid}")
            continue
        quote = item.get("quote") or name
        add_mention(
            mentions,
            name=name,
            typ=item.get("type") or "unknown",
            para=para,
            quote=quote,
            stance=item.get("stance") or stance_of(para),
            aliases=item.get("aliases") or [],
            value=item.get("value") or "",
            condition=item.get("condition") or "",
            origin="annotation",
            strength=item.get("evidence_strength") or "direct",
        )
    for item in ann.get("relations") or []:
        if not isinstance(item, dict):
            continue
        sid = item.get("source_id") or ""
        pid = item.get("paragraph_id") or ""
        para = para_index.get((sid, pid))
        if not para:
            warnings.append(f"annotation relation {item.get('relation')} refers to missing paragraph {sid}/{pid}")
            continue
        relations.append({
            "head": normalize_text(item.get("head") or item.get("subject") or ""),
            "relation": (item.get("relation") or item.get("type") or "").strip(),
            "tail": normalize_text(item.get("tail") or item.get("object") or ""),
            "source_id": sid,
            "paragraph_id": pid,
            "quote": short_quote(item.get("quote") or "", 200),
            "condition": normalize_text(item.get("condition") or ""),
            "stance": item.get("stance") or stance_of(para),
            "evidence_strength": item.get("evidence_strength") or "direct",
            "origin": "annotation",
            "evidence": [evidence(para, item.get("quote") or "", item.get("evidence_strength") or "direct")],
        })
    return mentions, relations, warnings


def extract_from_paragraph(para: dict, mentions: list[dict], relations: list[dict]) -> None:
    text = para.get("text") or ""
    if not text.strip():
        return
    stance = stance_of(para)
    # Abbreviation definitions.
    for m in ABBR_PAT.finditer(text):
        full, abbr = m.group(1).strip(), m.group(2).strip()
        typ = guess_type(full) if guess_type(full) != "unknown" else guess_type(abbr)
        quote = m.group(0)
        add_mention(mentions, name=full, typ=typ, para=para, quote=quote, stance=stance, aliases=[abbr], origin="abbrev")
        add_mention(mentions, name=abbr, typ=typ, para=para, quote=quote, stance=stance, aliases=[full], origin="abbrev")
        relations.append({
            "head": abbr,
            "relation": "defined_as",
            "tail": full,
            "source_id": para.get("source_id") or "",
            "paragraph_id": para.get("paragraph_id") or "",
            "quote": short_quote(quote, 200),
            "condition": "",
            "stance": stance,
            "evidence_strength": "direct",
            "origin": "abbrev",
            "evidence": [evidence(para, quote, "direct")],
        })

    # "by / using / via" method-like phrases, restricted by cues.
    for pat in (PREP_PAT,):
        for m in pat.finditer(text):
            span = normalize_text(m.group(1))
            span = re.sub(r"\s+", " ", span).strip(" ,;.")
            if not span or len(span) < 4:
                continue
            typ = guess_type(span)
            if typ not in {"method", "material"}:
                continue
            add_mention(mentions, name=span, typ=typ, para=para, quote=m.group(0), stance=stance, origin="pattern")

    def sentence_containing(span: str) -> str:
        """Return the sentence that already exists in the paragraph; never invent text."""
        if not span or span not in text:
            return span
        parts = [s.strip() for s in SENTENCE_PAT.split(text) if s and s.strip()]
        for sent in parts:
            if span in sent:
                return sent
        return span

    # Valued metrics, always paper-scoped instances.
    cond = ""
    cm = CONDITION_PAT.search(text)
    if cm:
        cond = normalize_text(cm.group(0))
    for m in VALUE_PAT.finditer(text):
        metric_name = normalize_text(m.group("name"))
        value = normalize_text(m.group("value"))
        if not metric_name or not value:
            continue
        quote = short_quote(sentence_containing(m.group(0)), 200)
        add_mention(
            mentions,
            name=metric_name,
            typ="metric",
            para=para,
            quote=quote,
            stance=stance,
            value=value,
            condition=cond if cond and cond in (para.get("text") or "") else "",
            instance_kind="instance",
            origin="metric-pattern",
        )
        relations.append({
            "head": para.get("source_id") or "",
            "relation": "reports",
            "tail": metric_name,
            "source_id": para.get("source_id") or "",
            "paragraph_id": para.get("paragraph_id") or "",
            "quote": quote,
            "condition": cond if cond and cond in (para.get("text") or "") else "",
            "stance": stance,
            "evidence_strength": "direct",
            "origin": "metric-pattern",
            "evidence": [evidence(para, quote, "direct")],
        })


def extract_paper_level(paper: dict, mentions: list[dict], relations: list[dict]) -> None:
    sid = paper.get("source_id") or ""
    title = paper.get("title") or sid or "untitled paper"
    # Use title paragraph if present, else a synthetic metadata evidence record.
    title_para = None
    for para in paper.get("paragraphs") or []:
        if (para.get("section") or "").lower() == "title" or (para.get("text") or "").startswith(title[:20] if title else " "):
            title_para = para
            break
    if title_para is None:
        title_para = {
            "source_id": sid,
            "paragraph_id": "",
            "section": "metadata",
            "text": title,
            "id_kind": "metadata",
        }
    add_mention(
        mentions,
        name=title,
        typ="paper",
        para=title_para if title_para.get("paragraph_id") else {
            **title_para,
            "paragraph_id": "",
        },
        quote=title,
        stance="self",
        origin="manifest" if not (title_para.get("paragraph_id")) else "text",
        strength="metadata" if not title_para.get("paragraph_id") else "direct",
    )
    # Fix origin/strength on last mention if metadata.
    if mentions and mentions[-1]["type"] == "paper":
        mentions[-1]["instance_kind"] = "identity"
        mentions[-1]["source_id"] = sid
        if not mentions[-1]["paragraph_id"]:
            mentions[-1]["evidence"][0]["evidence_strength"] = "metadata"
            mentions[-1]["evidence"][0]["note"] = "Paper metadata from the corpus manifest or material file; not a JATS paragraph."
            mentions[-1]["origin"] = "manifest"

    for author in paper.get("authors") or []:
        # Prefer a paragraph that actually mentions the author.
        hit = None
        for para in paper.get("paragraphs") or []:
            if author in (para.get("text") or ""):
                hit = para
                break
        if hit:
            add_mention(mentions, name=author, typ="researcher", para=hit, quote=author, stance="self", origin="text", strength="direct")
        else:
            meta_para = {"source_id": sid, "paragraph_id": "", "section": "metadata", "text": author, "id_kind": "metadata"}
            add_mention(mentions, name=author, typ="researcher", para=meta_para, quote=author, stance="self", origin="manifest", strength="metadata")
            mentions[-1]["evidence"][0]["note"] = "Author name taken from corpus-manifest or material metadata, not a JATS paragraph."
            mentions[-1]["instance_kind"] = "identity"
        relations.append({
            "head": title,
            "relation": "authored_by",
            "tail": author,
            "source_id": sid,
            "paragraph_id": (hit or {}).get("paragraph_id") if hit else "",
            "quote": author if hit else author,
            "condition": "",
            "stance": "self",
            "evidence_strength": "direct" if hit else "metadata",
            "origin": "text" if hit else "manifest",
            "evidence": [({
                "source_id": sid,
                "paragraph_id": (hit or {}).get("paragraph_id") if hit else "",
                "quote": author,
                "section": (hit or {}).get("section") if hit else "metadata",
                "evidence_strength": "direct" if hit else "metadata",
                "locator_kind": (hit or {}).get("id_kind") if hit else "metadata",
                **({} if hit else {"note": "Author attribution from corpus metadata."}),
            })],
        })


def main() -> int:
    parser = argparse.ArgumentParser(description="Extract conservative entity/relation candidates.")
    parser.add_argument("--work-dir", required=True)
    args = parser.parse_args()
    work_dir = Path(args.work_dir)
    corpus = load_json(work_dir / "corpus.json", optional=True)
    papers = corpus.get("papers") if isinstance(corpus, dict) else []
    mentions: list[dict] = []
    relations: list[dict] = []
    warnings: list[str] = []

    for paper in papers or []:
        extract_paper_level(paper, mentions, relations)
        for para in paper.get("paragraphs") or []:
            extract_from_paragraph(para, mentions, relations)

    ann = load_annotations(work_dir)
    if ann:
        am, ar, aw = mentions_from_annotations(ann, papers or [])
        mentions.extend(am)
        relations.extend(ar)
        warnings.extend(aw)

    payload = {
        "mentions": mentions,
        "relations": relations,
        "warnings": warnings,
        "annotation_loaded": bool(ann),
        "notes": [
            "Candidates were extracted only from provided text or corpus metadata.",
            "Valued metrics are paper-scoped instances and must not be merged across papers.",
            "Agent annotations, if present, were merged after the same evidence rules.",
        ],
    }
    write_json(work_dir / "candidates.json", payload)
    print(
        f"candidates: {len(mentions)} mention(s), {len(relations)} relation(s), "
        f"annotations={'yes' if ann else 'no'}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
