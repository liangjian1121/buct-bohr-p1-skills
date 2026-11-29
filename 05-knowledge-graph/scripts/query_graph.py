#!/usr/bin/env python3
"""Execute at least three graph queries and return subgraphs with evidence.

Default templates always run. Additional questions from case.json or task.md
are also executed. These are live queries against the built graph, not canned
official answers.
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

from common import load_json, normalize_key, skill_root, unique, write_json  # noqa: E402


def node_by_id(graph: dict) -> dict[str, dict]:
    return {n["id"]: n for n in graph.get("nodes") or []}


def compact_node(n: dict) -> dict:
    ev = (n.get("evidence") or [{}])[0]
    return {
        "id": n.get("id"),
        "type": n.get("type"),
        "name": n.get("canonical_name"),
        "source_id": n.get("source_id"),
        "value": n.get("value") or "",
        "condition": n.get("condition") or "",
        "stance": n.get("stance"),
        "evidence": {
            "source_id": ev.get("source_id"),
            "paragraph_id": ev.get("paragraph_id"),
            "quote": ev.get("quote"),
        } if ev else {},
    }


def compact_edge(e: dict, nodes: dict) -> dict:
    ev = (e.get("evidence") or [{}])[0]
    return {
        "id": e.get("id"),
        "head": e.get("head"),
        "head_name": (nodes.get(e.get("head") or "") or {}).get("canonical_name"),
        "relation": e.get("relation"),
        "tail": e.get("tail"),
        "tail_name": (nodes.get(e.get("tail") or "") or {}).get("canonical_name"),
        "source_id": e.get("source_id"),
        "condition": e.get("condition") or "",
        "alignment_status": e.get("alignment_status") or "",
        "evidence": {
            "source_id": ev.get("source_id"),
            "paragraph_id": ev.get("paragraph_id"),
            "quote": ev.get("quote"),
        } if ev else {},
    }


def result_record(qid: str, question: str, kind: str, nodes: list, edges: list,
                  undetermined: list[str], status: str, note: str = "") -> dict:
    return {
        "query_id": qid,
        "question": question,
        "kind": kind,
        "status": status,
        "subgraph": {"nodes": nodes, "edges": edges},
        "evidence": [n.get("evidence") for n in nodes if n.get("evidence")] + [e.get("evidence") for e in edges if e.get("evidence")],
        "undetermined": undetermined,
        "note": note,
    }


def q_methods(graph: dict, nodes: dict) -> tuple[list, list, list[str], str]:
    papers = [n for n in graph.get("nodes") or [] if n.get("type") == "paper"]
    method_nodes = []
    edges = []
    undetermined = []
    for paper in papers:
        uses = [e for e in graph.get("edges") or [] if e.get("relation") == "uses" and e.get("source_id") == paper.get("source_id")]
        methods = [n for n in graph.get("nodes") or [] if n.get("type") == "method" and n.get("source_id") == paper.get("source_id")]
        if not methods:
            undetermined.append(f"No method node was extracted for source {paper.get('source_id')}.")
        for n in methods:
            method_nodes.append(compact_node(n))
        for e in uses:
            tail = nodes.get(e.get("tail") or "")
            if tail and tail.get("type") in {"method", "material"}:
                edges.append(compact_edge(e, nodes))
            elif e.get("head") and nodes.get(e.get("head") or "", {}).get("type") == "method":
                edges.append(compact_edge(e, nodes))
        # Also include defined_as for method abbreviations.
        for e in graph.get("edges") or []:
            if e.get("relation") == "defined_as" and e.get("source_id") == paper.get("source_id"):
                head = nodes.get(e.get("head") or "")
                if head and head.get("type") == "method":
                    edges.append(compact_edge(e, nodes))
    # Dedup edges
    seen = set()
    uniq_edges = []
    for e in edges:
        if e["id"] in seen:
            continue
        seen.add(e["id"])
        uniq_edges.append(e)
    status = "answered" if method_nodes else "no_result"
    if method_nodes and undetermined:
        status = "partial"
    return method_nodes, uniq_edges, undetermined, status


def q_alignment(graph: dict, nodes: dict) -> tuple[list, list, list[str], str]:
    alignments = list(graph.get("alignments") or [])
    keep_ids = set()
    edges = []
    for e in graph.get("edges") or []:
        if e.get("relation") in {"candidate_same_as", "not_same_as"}:
            edges.append(compact_edge(e, nodes))
            keep_ids.add(e.get("head"))
            keep_ids.add(e.get("tail"))
    out_nodes = [compact_node(nodes[i]) for i in keep_ids if i in nodes]
    undetermined = []
    papers = {n.get("source_id") for n in graph.get("nodes") or [] if n.get("source_id")}
    if len(papers) < 2:
        undetermined.append("Fewer than two papers are in the graph, so cross-paper alignment is incomplete.")
    if not alignments:
        undetermined.append("No cross-paper candidate or non-merge records were produced.")
    status = "answered" if alignments else "no_result"
    if alignments and undetermined:
        status = "partial"
    return out_nodes, edges, undetermined, status


def q_metrics(graph: dict, nodes: dict) -> tuple[list, list, list[str], str]:
    metrics = [n for n in graph.get("nodes") or [] if n.get("type") == "metric"]
    out_nodes = [compact_node(n) for n in metrics]
    edges = []
    for e in graph.get("edges") or []:
        if e.get("relation") == "reports":
            edges.append(compact_edge(e, nodes))
        if e.get("relation") == "not_same_as":
            left, right = nodes.get(e.get("head") or ""), nodes.get(e.get("tail") or "")
            if left and right and (left.get("type") == "metric" or right.get("type") == "metric"):
                edges.append(compact_edge(e, nodes))
    undetermined = []
    papers = list(graph.get("papers") or [])
    for paper in papers:
        sid = paper.get("source_id")
        if not any(n.get("source_id") == sid for n in metrics):
            undetermined.append(f"No valued metric was extracted for source {sid}. This may be unreported in the text.")
    status = "answered" if metrics else "no_result"
    if metrics and undetermined:
        status = "partial"
    return out_nodes, edges, undetermined, status


def q_keyword(graph: dict, nodes: dict, question: str) -> tuple[list, list, list[str], str, str]:
    """Conservative keyword lookup against node names and quotes. Does not invent answers."""
    text = question or ""
    # Pull quoted phrases and longer tokens.
    phrases = re.findall(r"[\"“](.+?)[\"”]", text)
    tokens = [t for t in re.findall(r"[A-Za-z][A-Za-z0-9\-]{2,}|[\u4e00-\u9fff]{2,}", text) if t.lower() not in {
        "what", "which", "does", "either", "paper", "papers", "report", "reported", "each",
        "the", "and", "for", "with", "from", "that", "this", "under", "what", "when",
        "combined", "both", "one", "experiment", "please", "answer",
    }]
    keys = unique([normalize_key(p) for p in phrases + tokens if len(p) > 2])
    hit_nodes = []
    for n in graph.get("nodes") or []:
        surfaces = [n.get("canonical_name") or ""] + list(n.get("aliases") or [])
        blob = " ".join(surfaces + [n.get("value") or "", n.get("condition") or ""]).lower()
        if any(k and k in normalize_key(blob) for k in keys):
            hit_nodes.append(n)
    ids = {n["id"] for n in hit_nodes}
    edges = []
    for e in graph.get("edges") or []:
        if e.get("head") in ids or e.get("tail") in ids:
            edges.append(compact_edge(e, nodes))
            if e.get("head") in nodes:
                ids.add(e.get("head"))
            if e.get("tail") in nodes:
                ids.add(e.get("tail"))
    out_nodes = [compact_node(nodes[i]) for i in ids if i in nodes]
    undetermined: list[str] = []
    note = ""
    # If the question asks whether something was reported / examined / combined, prefer the text evidence over yes/no invention.
    lowered = text.lower()
    if any(w in lowered for w in ("does either", "did either", "is there", "是否", "有没有", "未报告", "not report", "combined")):
        # Look for explicit unreported wording in evidence quotes.
        quotes = " ".join((n.get("evidence") or {}).get("quote") or "" for n in out_nodes).lower()
        if any(w in quotes for w in ("not reported", "not examined", "was not", "did not", "未报告", "未考察", "does not report")):
            note = "The matched passages include an explicit unreported or negative statement. This is not a fabricated yes."
            return out_nodes, edges, undetermined, "answered", note
        if not out_nodes:
            undetermined.append("No node or quote in the graph answers this question. The graph does not invent a result.")
            return out_nodes, edges, undetermined, "no_result", "Insufficient evidence in the extracted graph."
        undetermined.append("The question may require a yes/no decision that the graph cannot confirm beyond the retrieved evidence.")
        return out_nodes, edges, undetermined, "partial", note
    if not out_nodes:
        return out_nodes, edges, ["No matching node was found in the graph."], "no_result", "Insufficient evidence in the extracted graph."
    return out_nodes, edges, undetermined, "answered", note


KIND_RUNNERS = {
    "methods_by_paper": q_methods,
    "cross_paper_alignment": q_alignment,
    "metrics_by_paper": q_metrics,
}


def load_templates() -> list[dict]:
    data = load_json(skill_root() / "resources" / "query_templates.json", optional=True) or {}
    return list(data.get("templates") or [])


def extra_questions(work_dir: Path) -> list[dict]:
    out = []
    inv = load_json(work_dir / "inventory.json", optional=True) or {}
    for q in inv.get("questions") or []:
        out.append({"id": q.get("id") or f"extra-{len(out)+1}", "question": q.get("text") or "", "kind": "keyword"})
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description="Run graph queries with evidence and undetermined marks.")
    parser.add_argument("--work-dir", required=True)
    args = parser.parse_args()
    work_dir = Path(args.work_dir)
    graph = load_json(work_dir / "graph.json", optional=True) or {}
    nodes = node_by_id(graph)
    results = []
    seen_questions = set()

    for tmpl in load_templates():
        qtext = tmpl.get("question") or ""
        kind = tmpl.get("kind") or ""
        runner = KIND_RUNNERS.get(kind)
        if not runner:
            continue
        n, e, und, status = runner(graph, nodes)
        results.append(result_record(tmpl.get("id") or kind, qtext, kind, n, e, und, status))
        seen_questions.add(normalize_key(qtext))

    # Always guarantee the three official-style queries even if the resource file is missing.
    if len(results) < 3:
        fallback = [
            ("Q-methods-by-paper", "What methods does each paper use, and what evidence supports those uses?", "methods_by_paper", q_methods),
            ("Q-cross-paper-alignment", "Which concepts appear in both papers, and which must not be merged?", "cross_paper_alignment", q_alignment),
            ("Q-metrics-by-paper", "What quantitative metrics or results does each paper report, and under what conditions?", "metrics_by_paper", q_metrics),
        ]
        for qid, qtext, kind, runner in fallback:
            if normalize_key(qtext) in seen_questions:
                continue
            n, e, und, status = runner(graph, nodes)
            results.append(result_record(qid, qtext, kind, n, e, und, status))
            seen_questions.add(normalize_key(qtext))

    for extra in extra_questions(work_dir):
        qtext = extra.get("question") or ""
        if not qtext or normalize_key(qtext) in seen_questions:
            continue
        n, e, und, status, note = q_keyword(graph, nodes, qtext)
        results.append(result_record(extra["id"], qtext, "keyword", n, e, und, status, note))
        seen_questions.add(normalize_key(qtext))

    payload = {
        "queries": results,
        "executed": len(results),
        "note": "Queries were executed against the graph built from the current input. This is not an official answer key.",
    }
    write_json(work_dir / "queries.json", payload)
    print(f"queries executed: {len(results)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
