#!/usr/bin/env python3
"""Export bound assertions to JSON, Markdown, and Turtle under the output directory.

Turtle is generated at runtime as UTF-8 text. This is a Skill-local serialization,
not a signed Nanopublication.org artefact, and no .xml resource is written.
"""
from __future__ import annotations

import argparse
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
        extract_case_id,
        load_json,
        local_uri_token,
        now_iso,
        ttl_escape,
        write_json,
        write_text,
    )
except Exception as _imp_exc:  # noqa: BLE001
    _COMMON_IMPORT_ERROR = _imp_exc


def md_escape(text: str) -> str:
    return (text or "").replace("\n", " ").strip()


def source_identifiers(source: dict[str, Any]) -> dict[str, str]:
    ids = dict(source.get("identifiers") or {})
    out = {}
    for key in ("doi", "pmid", "pmcid", "arxiv", "url", "issn"):
        val = ids.get(key) or (source.get(key) if key == "doi" else "")
        if val:
            out[key] = str(val)
    return out


def assertion_identifiers(assertion: dict[str, Any], source: dict[str, Any], case_id: str) -> dict[str, str]:
    out = {"local": f"local:{case_id or 'unknown'}/{assertion.get('id') or 'A'}"}
    out.update(source_identifiers(source))
    existing = assertion.get("identifiers") or {}
    if isinstance(existing, dict):
        for key, val in existing.items():
            if val and key not in out:
                out[key] = val
    return out


def evidence_location(ev: dict[str, Any]) -> dict[str, Any]:
    loc = ev.get("location") if isinstance(ev.get("location"), dict) else {}
    return {
        "filename": loc.get("filename") or ev.get("file") or ev.get("source_file") or ev.get("filename") or "",
        "page": loc.get("page") if loc.get("page") is not None else ev.get("page"),
        "para_id": loc.get("para_id") or ev.get("para_id") or ev.get("paragraph_id") or "",
        "unit_id": loc.get("unit_id") or ev.get("unit_id") or "",
        "start": loc.get("start") if loc.get("start") is not None else ev.get("start"),
        "end": loc.get("end") if loc.get("end") is not None else ev.get("end"),
        "locator": loc.get("locator") or ev.get("locator") or "",
    }


def provenance_entry(assertion: dict[str, Any], source: dict[str, Any], case_id: str) -> dict[str, Any]:
    ev = assertion.get("evidence") or {}
    return {
        "assertion_id": assertion.get("id") or assertion.get("assertion_id"),
        "assertion_text": assertion.get("text") or "",
        "evidence_span": ev.get("span") or ev.get("text") or "",
        "evidence_kind": ev.get("kind") or "",
        "evidence_sufficiency": ev.get("sufficiency") or "",
        "evidence_location": evidence_location(ev),
        "source": {
            "title": source.get("title") or "",
            "authors": source.get("authors") or [],
            "year": source.get("year") or source.get("date") or "",
            "version": source.get("version") or "",
            "journal": source.get("journal") or "",
            "identifiers": source_identifiers(source),
        },
        "identifiers": assertion_identifiers(assertion, source, case_id),
    }



def write_markdown(path: Path, case_id: str, source: dict[str, Any], assertions: list[dict[str, Any]], report: dict[str, Any]) -> None:
    lines = [
        "# Nanopublication-style assertion export",
        "",
        "This file is generated at runtime from the current case materials. It is not a prepared official answer.",
        "",
        f"- case_id: `{case_id or '(empty — not found, not invented)'}`",
        f"- assertion_count: {len(assertions)}",
        f"- generated_at: {now_iso()}",
        "",
        "## Source metadata",
        "",
        f"- title: {source.get('title') or '(not found)'}",
        f"- authors: {'; '.join(source.get('authors') or []) or '(not found)'}",
        f"- year: {source.get('year') or '(not found)'}",
        f"- version: {source.get('version') or '(not found)'}",
        f"- journal: {source.get('journal') or '(not found)'}",
        f"- identifiers: {source.get('identifiers') or {}}",
        f"- source_files: {', '.join(source.get('source_files_unique') or []) or '(not found)'}",
        f"- missing_fields: {', '.join(source.get('missing_fields') or []) or 'none recorded'}",
        "",
        "## Assertions",
        "",
    ]
    for a in assertions:
        ev = a.get("evidence") or {}
        loc = ev.get("location") or {}
        flags = a.get("quality_flags") or []
        flag_txt = ", ".join(f.get("code") for f in flags) if flags else "none"
        lines.extend([
            f"### {a.get('id') or 'A?'}",
            "",
            f"- assertion: {md_escape(a.get('text') or '')}",
            f"- subject / relation / object: {md_escape(a.get('subject') or '')} / {md_escape(a.get('relation') or '')} / {md_escape(a.get('object') or '')}",
            f"- polarity: {a.get('polarity') or ''}",
            f"- conditions: {'; '.join(a.get('conditions') or []) or '(none recorded)'}",
            f"- scope: {md_escape(a.get('scope') or '') or '(none recorded)'}",
            f"- evidence.span: {md_escape(ev.get('span') or '') or '(not found)'}",
            f"- evidence.kind / sufficiency: {ev.get('kind') or ''} / {ev.get('sufficiency') or ''}",
            f"- location: {loc.get('locator') or ''} (file={loc.get('filename') or ''} page={loc.get('page')} unit={loc.get('unit_id') or ''} offset={loc.get('start')}-{loc.get('end')})",
            f"- confidence: {(a.get('confidence') or {}).get('level', '')} — {md_escape((a.get('confidence') or {}).get('rationale') or '')}",
            f"- identifiers: {(a.get('identifiers') or {})}",
            f"- quality_flags: {flag_txt}",
            "",
        ])
        for f in flags:
            lines.append(f"  - `{f.get('code')}`: {md_escape(f.get('reason') or '')}")
        if flags:
            lines.append("")
    lines.extend([
        "## Quality summary",
        "",
        f"- clean_count: {(report or {}).get('clean_count')}",
        f"- flag_counts: {(report or {}).get('flag_counts')}",
        "",
    ])
    write_text(path, "\n".join(lines))


def write_ttl(path: Path, case_id: str, source: dict[str, Any], assertions: list[dict[str, Any]]) -> None:
    token_case = local_uri_token(case_id or "unknown-case")
    ids = source.get("identifiers") or {}
    lines = [
        "# Skill-local Turtle export generated at runtime.",
        "# This is NOT a signed Nanopublication.org nanopublication and does not use an official trusty URI.",
        "@prefix dct: <http://purl.org/dc/terms/> .",
        "@prefix prov: <http://www.w3.org/ns/prov#> .",
        "@prefix rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#> .",
        "@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .",
        "@prefix xsd: <http://www.w3.org/2001/XMLSchema#> .",
        "@prefix local: <http://example.local/nanopub/> .",
        "",
        f"local:{token_case} a local:SourceDocument ;",
    ]
    def lit(pred: str, value: str, last: bool = False) -> str:
        end = " ." if last else " ;"
        return f'    {pred} "{ttl_escape(value)}"{end}'

    parts = []
    if case_id:
        parts.append(lit("dct:identifier", case_id))
    if source.get("title"):
        parts.append(lit("dct:title", str(source["title"])))
    if source.get("year"):
        parts.append(lit("dct:issued", str(source["year"])))
    if source.get("version"):
        parts.append(lit("dct:hasVersion", str(source["version"])))
    if source.get("journal"):
        parts.append(lit("dct:publisher", str(source["journal"])))
    for au in source.get("authors") or []:
        parts.append(lit("dct:creator", str(au)))
    if ids.get("doi"):
        parts.append(lit("local:doi", str(ids["doi"])))
    if ids.get("pmid"):
        parts.append(lit("local:pmid", str(ids["pmid"])))
    if ids.get("pmcid"):
        parts.append(lit("local:pmcid", str(ids["pmcid"])))
    if ids.get("arxiv"):
        parts.append(lit("local:arxiv", str(ids["arxiv"])))
    if ids.get("url"):
        parts.append(f'    local:url <{ids["url"].replace(">", "")}> ;')
    if not parts:
        parts.append(lit("rdfs:comment", "No source metadata fields were found; none were invented."))
    # Make last item end with period
    if parts:
        if parts[-1].endswith(" ;"):
            parts[-1] = parts[-1][:-2] + " ."
        elif not parts[-1].rstrip().endswith("."):
            parts[-1] = parts[-1] + " ."
    lines.extend(parts)
    lines.append("")

    for a in assertions:
        aid = local_uri_token(a.get("id") or "assertion")
        ev = a.get("evidence") or {}
        loc = ev.get("location") or {}
        lines.append(f"local:{token_case}-{aid} a local:Assertion ;")
        a_parts = [
            lit("local:assertionId", str(a.get("id") or "")),
            lit("rdfs:label", str(a.get("text") or "")),
        ]
        if a.get("subject"):
            a_parts.append(lit("local:subject", str(a["subject"])))
        if a.get("relation"):
            a_parts.append(lit("local:relation", str(a["relation"])))
        if a.get("object"):
            a_parts.append(lit("local:object", str(a["object"])))
        if a.get("polarity"):
            a_parts.append(lit("local:polarity", str(a["polarity"])))
        if a.get("scope"):
            a_parts.append(lit("local:scope", str(a["scope"])))
        for cond in a.get("conditions") or []:
            a_parts.append(lit("local:condition", str(cond)))
        if ev.get("span"):
            a_parts.append(lit("local:evidenceSpan", str(ev["span"])))
        if ev.get("kind"):
            a_parts.append(lit("local:evidenceKind", str(ev["kind"])))
        if ev.get("sufficiency"):
            a_parts.append(lit("local:evidenceSufficiency", str(ev["sufficiency"])))
        if loc.get("locator"):
            a_parts.append(lit("local:locator", str(loc["locator"])))
        if loc.get("filename"):
            a_parts.append(lit("local:evidenceFile", str(loc["filename"])))
        if loc.get("unit_id"):
            a_parts.append(lit("local:unitId", str(loc["unit_id"])))
        if loc.get("start") is not None:
            a_parts.append(f'    local:charStart "{int(loc["start"])}"^^xsd:integer ;')
        if loc.get("end") is not None:
            a_parts.append(f'    local:charEnd "{int(loc["end"])}"^^xsd:integer ;')
        if loc.get("page") is not None:
            try:
                a_parts.append(f'    local:page "{int(loc["page"])}"^^xsd:integer ;')
            except (TypeError, ValueError):
                a_parts.append(lit("local:page", str(loc["page"])))
        ids = a.get("identifiers") or {}
        if isinstance(ids, dict):
            if ids.get("local"):
                a_parts.append(lit("dct:identifier", str(ids["local"])))
            if ids.get("doi"):
                a_parts.append(lit("local:doi", str(ids["doi"])))
        if (a.get("confidence") or {}).get("level"):
            a_parts.append(lit("local:confidence", str(a["confidence"]["level"])))
        for f in a.get("quality_flags") or []:
            a_parts.append(lit("local:qualityFlag", f"{f.get('code')}: {f.get('reason')}"))
        a_parts.append(f"    prov:wasDerivedFrom local:{token_case} .")
        # The last real triple is wasDerivedFrom, earlier ones stay with ';'
        lines.extend(a_parts)
        lines.append("")
    write_text(path, "\n".join(lines))


def main() -> int:
    parser = argparse.ArgumentParser(description="Export assertions and write a result draft.")
    parser.add_argument("--work-dir", default="/app/work")
    parser.add_argument("--output-dir", default="/app/output")
    parser.add_argument("--case", default="")
    args = parser.parse_args()
    work_dir = Path(args.work_dir)
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    case = load_json(Path(args.case), optional=True) if args.case else load_json(work_dir / "case.json", optional=True)
    if not isinstance(case, dict):
        case = {}
    summary = load_json(work_dir / "case_summary.json", optional=True) or {}
    source = load_json(work_dir / "source_metadata.json", optional=True) or {}
    units_payload = load_json(work_dir / "units.json", optional=True) or {}
    assertions_payload = load_json(work_dir / "assertions.json", optional=True) or {}
    report = load_json(work_dir / "quality_report.json", optional=True) or {}
    documents = list((load_json(work_dir / "document.json", optional=True) or {}).get("documents") or [])
    assertions = list(assertions_payload.get("assertions") or [])
    units = list(units_payload.get("units") or [])
    case_id = extract_case_id(case)

    write_json(output_dir / "assertions.json", assertions_payload)
    write_json(output_dir / "source_metadata.json", source)
    write_json(output_dir / "quality_report.json", report)
    write_json(output_dir / "units.json", units_payload)
    write_markdown(output_dir / "assertions.md", case_id, source, assertions, report)
    write_ttl(output_dir / "assertions.ttl", case_id, source, assertions)
    annotated = []
    records = []
    chain = []
    for a in assertions:
        item = dict(a) if isinstance(a, dict) else {"text": str(a)}
        ev = item.get("evidence") or {}
        conf = item.get("confidence") or {}
        ids = assertion_identifiers(item, source, case_id)
        item["identifiers"] = ids
        loc = evidence_location(ev)
        annotated.append(item)
        records.append({
            "assertion_id": item.get("id") or item.get("assertion_id"),
            "text": item.get("text") or "",
            "subject": item.get("subject") or "",
            "relation": item.get("relation") or "",
            "object": item.get("object") or "",
            "polarity": item.get("polarity") or "",
            "conditions": item.get("conditions") or item.get("condition") or [],
            "scope": item.get("scope") or "",
            "evidence_span": ev.get("span") or ev.get("text") or "",
            "evidence_kind": ev.get("kind") or "",
            "evidence_sufficiency": ev.get("sufficiency") or "",
            "evidence_location": loc,
            "source": {
                "title": source.get("title") or "",
                "authors": source.get("authors") or [],
                "year": source.get("year") or source.get("date") or "",
                "version": source.get("version") or "",
                "journal": source.get("journal") or "",
                "identifiers": source_identifiers(source),
                "doi": source_identifiers(source).get("doi", ""),
            },
            "confidence_level": conf.get("level") or "",
            "confidence_rationale": conf.get("rationale") or "",
            "quality_flags": item.get("quality_flags") or item.get("flags") or [],
            "identifiers": ids,
        })
        chain.append(provenance_entry(item, source, case_id))
    assertions = annotated
    assertions_payload = dict(assertions_payload) if isinstance(assertions_payload, dict) else {"assertions": assertions}
    assertions_payload["assertions"] = assertions
    write_json(output_dir / "assertions.json", assertions_payload)
    write_json(output_dir / "assertions.records.json", {
        "case_id": case_id,
        "note": "One machine-readable record per assertion, including evidence location and source identifiers. This is not an official answer key.",
        "records": records,
    })
    write_json(output_dir / "provenance_chain.json", {
        "case_id": case_id,
        "note": "Assertion-to-evidence-to-source chain for tracing a claim back to the original paper. Not an official answer key.",
        "links": chain,
    })
    write_markdown(output_dir / "assertions.md", case_id, source, assertions, report)
    write_ttl(output_dir / "assertions.ttl", case_id, source, assertions)

    sources = []
    for f in source.get("source_files") or []:
        sources.append({
            "file": f.get("filename") or f.get("path") or "",
            "kind": f.get("kind") or "document",
            "page_count": f.get("page_count"),
            "role": "source_document",
            "empty": f.get("empty"),
            "likely_scan": f.get("likely_scan"),
        })
    if not sources:
        for doc in documents:
            sources.append({
                "file": doc.get("filename") or "",
                "kind": doc.get("kind") or "document",
                "role": "source_document",
            })

    uncertainty = []
    manual = []
    gaps = []
    errors = []
    for doc in documents:
        flags = doc.get("flags") or {}
        for err in doc.get("errors") or []:
            errors.append(err)
        if flags.get("likely_scan"):
            gaps.append("Source PDF appears to lack a usable text layer or looks like a scan.")
            manual.append("Inspect the scanned pages or run a platform OCR tool; do not invent body text.")
        if flags.get("encrypted"):
            errors.append("Source PDF is encrypted or permission-limited.")
            manual.append("Provide a readable copy of the PDF.")
        if flags.get("empty"):
            gaps.append(f"No text was extracted from {doc.get('filename') or 'a source file'}.")
    if source.get("missing_fields"):
        gaps.append("Missing source metadata fields: " + ", ".join(source["missing_fields"]))
        uncertainty.append("Source metadata is incomplete; empty fields were not invented.")
    flagged = []
    for a in assertions:
        ev = a.get("evidence") or {}
        if ev.get("sufficiency") in {None, "not_found", "insufficient"}:
            uncertainty.append(f"{a.get('id')}: evidence was {ev.get('sufficiency') or 'missing'}.")
            manual.append(f"Review {a.get('id')} against the source and bind an exact excerpt or drop the claim.")
        for f in a.get("quality_flags") or []:
            flagged.append(f"{a.get('id')}: {f.get('code')}")
            if f.get("code") in {"insufficient_evidence", "missing_source", "overbroad", "wrong_relation"}:
                uncertainty.append(f"{a.get('id')}: {f.get('code')} — {f.get('reason')}")

    readable = any((d.get("full_text") or "").strip() and not (d.get("flags") or {}).get("empty") for d in documents)
    bound = sum(1 for a in assertions if (a.get("evidence") or {}).get("sufficiency") not in {None, "not_found", ""})
    blocking = sum(
        1
        for a in assertions
        if any(f.get("code") in {"insufficient_evidence", "missing_source"} for f in (a.get("quality_flags") or []))
        or (a.get("evidence") or {}).get("sufficiency") == "not_found"
    )

    limits = []
    if not case_id:
        limits.append("case_id was not found in the runtime case and was left empty.")
    if not readable:
        limits.append("No readable source text was available, so assertions could not be honestly extracted.")
    if assertions and blocking:
        limits.append(f"{blocking} assertion(s) still lack sufficient evidence or source location.")
    if flagged:
        limits.append(f"Quality flags were raised on {len(set(flagged))} assertion-flag pair(s); see quality_report.json.")
    if not assertions and readable:
        limits.append("The splitter produced no candidates; the agent should inspect units and add only source-supported assertions.")
    if not assertions and not readable:
        limits.append("Input materials were missing or unreadable.")

    if not readable or not assertions:
        status = "failed"
    elif blocking or source.get("missing_fields") or any((d.get("flags") or {}).get("likely_scan") for d in documents):
        status = "partial"
    else:
        status = "success"

    outputs = {
        "source": source,
        "units": units,
        "assertions": assertions,
        "quality_report": report,
        "exports": {
            "assertions.json": "assertions.json",
            "assertions.records.json": "assertions.records.json",
            "assertions.md": "assertions.md",
            "assertions.ttl": "assertions.ttl",
            "provenance_chain.json": "provenance_chain.json",
            "source_metadata.json": "source_metadata.json",
            "quality_report.json": "quality_report.json",
            "units.json": "units.json",
        },
        "provenance_chain": chain,
        "counts": {
            "units": len(units),
            "assertions": len(assertions),
            "evidence_bound": bound,
            "quality_flag_pairs": len(flagged),
        },
    }

    draft = {
        "case_id": case_id,
        "status": status,
        "outputs": outputs,
        "sources": sources,
        "uncertainty": uncertainty,
        "change_records": [
            {"at": now_iso(), "step": "export_structures", "detail": "Wrote JSON, Markdown, and Turtle exports from bound assertions."},
            {"at": (summary or {}).get("created_at") or "", "step": "prepare_workspace", "detail": "Copied existing runtime inputs only."},
        ],
        "manual_review": unique_keep(manual),
        "gaps": unique_keep(gaps),
        "errors": unique_keep(errors),
        "self_check": {
            "assertion_count": len(assertions),
            "evidence_bound": bound,
            "readable_source": readable,
            "source_complete": bool(source.get("complete")),
            "quality_flag_pairs": len(flagged),
            "official_score": None,
            "note": "This is a local export summary, not an official evaluation score.",
        },
        "limits": " ".join(limits),
    }
    write_json(work_dir / "result.draft.json", draft)
    print(f"wrote exports under {output_dir} (status={status})")
    return 0


def unique_keep(items: list[str]) -> list[str]:
    out, seen = [], set()
    for x in items:
        x = (x or "").strip()
        if not x or x in seen:
            continue
        seen.add(x)
        out.append(x)
    return out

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
