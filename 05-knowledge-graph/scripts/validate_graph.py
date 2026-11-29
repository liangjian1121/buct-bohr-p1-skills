#!/usr/bin/env python3
"""Quality checks: missing evidence, wrong type, mixed subject, invented nodes, fusion."""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from common import ENTITY_TYPES, RELATION_TYPES, load_json, quote_in_text, write_json  # noqa: E402


def issue(code: str, severity: str, message: str, **extra: Any) -> dict[str, Any]:
    rec = {"code": code, "severity": severity, "message": message}
    rec.update(extra)
    return rec


def paragraph_index(corpus: dict) -> dict[tuple[str, str], dict]:
    idx = {}
    for paper in corpus.get("papers") or []:
        for para in paper.get("paragraphs") or []:
            idx[(para.get("source_id") or "", para.get("paragraph_id") or "")] = para
    return idx


def check_evidence(item: dict, kind: str, item_id: str, paras: dict, issues: list) -> None:
    evs = item.get("evidence") or []
    typ = item.get("type") or item.get("relation")
    if typ in {"paper", "researcher"} and item.get("instance_kind") == "identity":
        # Metadata-only evidence is allowed if labelled.
        if not evs:
            issues.append(issue("missing_evidence", "warning", f"{kind} {item_id} has no evidence", item_id=item_id))
            return
    elif not evs:
        issues.append(issue("missing_evidence", "error", f"{kind} {item_id} has no evidence", item_id=item_id))
        return
    for ev in evs:
        sid = ev.get("source_id") or ""
        pid = ev.get("paragraph_id") or ""
        quote = ev.get("quote") or ""
        strength = ev.get("evidence_strength") or ""
        if strength == "metadata" or ev.get("locator_kind") == "metadata" or ev.get("note"):
            if not sid:
                issues.append(issue("missing_evidence", "warning", f"{kind} {item_id} metadata evidence lacks source_id", item_id=item_id))
            continue
        if not sid or not pid or not quote:
            issues.append(issue(
                "missing_evidence", "error",
                f"{kind} {item_id} is missing source_id, paragraph_id, or quote",
                item_id=item_id, evidence=ev,
            ))
            continue
        para = paras.get((sid, pid))
        if not para:
            issues.append(issue(
                "invented_node", "error",
                f"{kind} {item_id} cites unknown paragraph {sid}/{pid}",
                item_id=item_id,
            ))
            continue
        found, mode = quote_in_text(quote, para.get("text") or "")
        if not found:
            issues.append(issue(
                "quote_not_in_paragraph", "error",
                f"{kind} {item_id} quote was not found in {sid}/{pid}",
                item_id=item_id, quote=quote, paragraph_id=pid, source_id=sid,
            ))
        elif mode == "casefold":
            issues.append(issue(
                "quote_not_in_paragraph", "warning",
                f"{kind} {item_id} quote matched only after ignoring case in {sid}/{pid}",
                item_id=item_id,
            ))
        node_sid = item.get("source_id") or ""
        if node_sid and "+" not in node_sid and sid != node_sid and typ not in {"candidate_same_as", "not_same_as"}:
            issues.append(issue(
                "mixed_subject", "error",
                f"{kind} {item_id} belongs to {node_sid} but its evidence cites {sid}",
                item_id=item_id,
            ))


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate evidence, types, and cross-paper constraints.")
    parser.add_argument("--work-dir", required=True)
    args = parser.parse_args()
    work_dir = Path(args.work_dir)
    graph = load_json(work_dir / "graph.json", optional=True) or {}
    corpus = load_json(work_dir / "corpus.json", optional=True) or {}
    issues: list[dict] = []
    paras = paragraph_index(corpus)
    papers = list(corpus.get("papers") or [])
    primary = next((p for p in papers if p.get("role") == "primary"), papers[0] if papers else None)
    secondary = next((p for p in papers if p.get("role") == "secondary"), None)

    for node in graph.get("nodes") or []:
        typ = node.get("type")
        if typ not in ENTITY_TYPES:
            issues.append(issue("wrong_type", "error", f"node {node.get('id')} has type {typ!r}", item_id=node.get("id")))
        check_evidence(node, "node", node.get("id") or "", paras, issues)
        # Invented name: must appear in some paragraph of that source, or in manifest metadata.
        name = node.get("canonical_name") or ""
        sid = node.get("source_id") or ""
        if typ == "paper":
            continue
        appears = False
        if typ == "researcher":
            paper = next((p for p in papers if p.get("source_id") == sid), None)
            if paper and name in (paper.get("authors") or []):
                appears = True
        for para in (next((p for p in papers if p.get("source_id") == sid), {}) or {}).get("paragraphs") or []:
            if name and name in (para.get("text") or ""):
                appears = True
                break
            for alias in node.get("aliases") or []:
                if alias and alias in (para.get("text") or ""):
                    appears = True
                    break
        if not appears and typ != "paper":
            # Case-insensitive fallback.
            for para in (next((p for p in papers if p.get("source_id") == sid), {}) or {}).get("paragraphs") or []:
                blob = (para.get("text") or "").casefold()
                if name.casefold() in blob or any((a or "").casefold() in blob for a in (node.get("aliases") or [])):
                    appears = True
                    break
        if not appears:
            issues.append(issue(
                "invented_node", "error",
                f"node {node.get('id')} ({name!r}) was not found in the text or metadata of {sid}",
                item_id=node.get("id"),
            ))

    for edge in graph.get("edges") or []:
        typ = edge.get("relation")
        if typ not in RELATION_TYPES:
            issues.append(issue("wrong_type", "error", f"edge {edge.get('id')} has relation {typ!r}", item_id=edge.get("id")))
        check_evidence(edge, "edge", edge.get("id") or "", paras, issues)

    # Mixed subject: primary metadata copied onto secondary.
    if primary and secondary:
        p_doi = (primary.get("doi") or "").strip()
        p_title = (primary.get("title") or "").strip()
        p_authors = set(primary.get("authors") or [])
        s_doi = (secondary.get("doi") or "").strip()
        s_title = (secondary.get("title") or "").strip()
        s_authors = set(secondary.get("authors") or [])
        if p_doi and s_doi and p_doi == s_doi and p_title and s_title and p_title != s_title:
            issues.append(issue("mixed_subject", "error", "Primary and secondary papers share a DOI but have different titles."))
        if p_title and s_title and p_title == s_title and p_doi and s_doi and p_doi != s_doi:
            issues.append(issue("same_paper_as_two_sources", "warning", "Two source_ids have the same title but different DOIs."))
        # Author list of primary must not be stored as authors of secondary unless they truly match.
        if p_authors and s_authors and p_authors == s_authors and (p_doi != s_doi or p_title != s_title):
            issues.append(issue(
                "mixed_subject", "warning",
                "Primary and secondary papers have an identical author list while other metadata differs; confirm this is not copied root metadata.",
            ))
        # Nodes of secondary must not use primary DOI as their canonical identity.
        for node in graph.get("nodes") or []:
            if node.get("source_id") == secondary.get("source_id") and p_doi and node.get("canonical_name") == p_doi:
                issues.append(issue("mixed_subject", "error", f"Secondary node {node.get('id')} uses the first paper's DOI as its name", item_id=node.get("id")))
            if node.get("source_id") == secondary.get("source_id") and node.get("type") == "researcher":
                if node.get("canonical_name") in p_authors and node.get("canonical_name") not in s_authors:
                    issues.append(issue(
                        "mixed_subject", "error",
                        f"Researcher {node.get('canonical_name')!r} from the first paper was attached to the second paper",
                        item_id=node.get("id"),
                    ))

    # Cross-paper value fusion: one node carrying two papers' values or mixed source evidence for an instance.
    for node in graph.get("nodes") or []:
        if node.get("instance_kind") != "instance" and node.get("type") not in {"metric", "conclusion"}:
            continue
        sources = {ev.get("source_id") for ev in (node.get("evidence") or []) if ev.get("source_id")}
        if len(sources) > 1:
            issues.append(issue(
                "cross_paper_value_fusion", "error",
                f"instance node {node.get('id')} mixes evidence from {sorted(sources)}",
                item_id=node.get("id"),
            ))
        # A single source_id field containing plus is also fusion if it is not an alignment edge.
        if isinstance(node.get("source_id"), str) and "+" in node.get("source_id"):
            issues.append(issue(
                "cross_paper_value_fusion", "error",
                f"instance node {node.get('id')} has a combined source_id",
                item_id=node.get("id"),
            ))

    # PDF page claims.
    blob = str(graph) + str(corpus)
    if re.search(r"(原\s*PDF\s*页|original PDF page|pdf page\s*1\b)", blob, re.I):
        if re.search(r"self-built|自建|skill-built|invented", blob, re.I) is None or re.search(r"original PDF page", blob, re.I):
            # Flag only if something claims an original PDF page rather than explaining the prohibition.
            for node in graph.get("nodes") or []:
                evtext = str(node.get("evidence") or "")
                if re.search(r"(pdf page|PDF页|page\s*=\s*1)", evtext, re.I) and "not" not in evtext.lower():
                    issues.append(issue("pdf_page_claimed", "error", f"node {node.get('id')} appears to claim a PDF page locator", item_id=node.get("id")))

    for paper in papers:
        for para in paper.get("paragraphs") or []:
            if para.get("id_kind") == "skill-sequential":
                issues.append(issue(
                    "missing_evidence", "warning",
                    f"paragraph {para.get('paragraph_id')} uses a skill-sequential id because the input had no paragraph_id. It is not a PDF page.",
                    paragraph_id=para.get("paragraph_id"),
                ))

    if len(papers) < 2:
        issues.append(issue("missing_evidence", "error", "Fewer than two papers were loaded. The live task expects two independent papers."))

    queries = load_json(work_dir / "queries.json", optional=True) or {}
    qlist = queries.get("queries") if isinstance(queries, dict) else queries
    qlist = qlist or []
    if len(qlist) < 3:
        issues.append(issue(
            "insufficient_queries", "error",
            f"The live task requires at least 3 actually executed queries; found {len(qlist)}.",
        ))
    executed_with_payload = 0
    for q in qlist:
        ev = q.get("evidence") or []
        und = q.get("undetermined") or []
        sub = q.get("subgraph") or {}
        has_nodes = bool((sub.get("nodes") or []) or (sub.get("edges") or []))
        if ev or und or has_nodes or q.get("status") in {"no_result", "undetermined", "insufficient"}:
            executed_with_payload += 1
        # Official locators in evidence must be source_id + paragraph_id, not PDF pages.
        flat_ev = ev if isinstance(ev, list) else [ev]
        for item in flat_ev:
            recs = item if isinstance(item, list) else [item]
            for rec in recs:
                if not isinstance(rec, dict):
                    continue
                if rec.get("page") and not rec.get("paragraph_id"):
                    issues.append(issue(
                        "pdf_page_claimed", "error",
                        f"query {q.get('query_id')} evidence uses a page locator without paragraph_id",
                        item_id=q.get("query_id"),
                    ))
    if qlist and executed_with_payload < min(3, len(qlist)):
        issues.append(issue(
            "insufficient_queries", "error",
            "Fewer than 3 queries recorded a subgraph, evidence, or an honest undetermined result.",
        ))

    errors = [i for i in issues if i.get("severity") == "error"]
    warnings = [i for i in issues if i.get("severity") == "warning"]
    report = {
        "issues": issues,
        "error_count": len(errors),
        "warning_count": len(warnings),
        "ok": len(errors) == 0,
    }
    write_json(work_dir / "validation.json", report)
    print(f"validation: {len(errors)} error(s), {len(warnings)} warning(s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
