#!/usr/bin/env python3
"""Export a readable graph as UTF-8 JSON, Markdown, and Turtle. Never write XML."""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from common import load_json, write_json, write_text  # noqa: E402


def turtle_escape(text: str) -> str:
    return (text or "").replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ")


def local_name(eid: str) -> str:
    safe = re.sub(r"[^A-Za-z0-9_\-]", "_", eid or "id")
    if not re.match(r"[A-Za-z_]", safe):
        safe = "n_" + safe
    return safe


def to_markdown(graph: dict, queries: dict) -> str:
    lines = [
        "# Literature knowledge graph",
        "",
        "This file is an editable export of the graph built from the current case input. It is not an official answer key.",
        "",
        "Locators are input `paragraph_id` values (JATS when provided). They are not invented PDF page numbers.",
        "",
        "## Papers",
        "",
    ]
    for paper in graph.get("papers") or []:
        lines.append(f"- **{paper.get('source_id')}** ({paper.get('role') or 'n/a'}): {paper.get('title') or 'untitled'}")
        if paper.get("doi"):
            lines.append(f"  - DOI: `{paper.get('doi')}` (belongs only to this source_id)")
        if paper.get("authors"):
            lines.append("  - Authors: " + ", ".join(paper.get("authors") or []))
        lines.append(f"  - Paragraphs: {paper.get('paragraph_count', 'n/a')}")
    lines += ["", "## Nodes", ""]
    for node in graph.get("nodes") or []:
        alias = f" aliases: {', '.join(node.get('aliases') or [])};" if node.get("aliases") else ""
        value = f" value: {node.get('value')};" if node.get("value") else ""
        cond = f" condition: {node.get('condition')};" if node.get("condition") else ""
        ev = (node.get("evidence") or [{}])[0]
        loc = f"{ev.get('source_id')}/{ev.get('paragraph_id')}" if ev else "n/a"
        quote = ev.get("quote") or ""
        lines.append(
            f"- `{node.get('id')}` **{node.get('canonical_name')}** "
            f"({node.get('type')}, {node.get('instance_kind')}, source={node.get('source_id')}, stance={node.get('stance')})"
            f"{alias}{value}{cond}"
        )
        lines.append(f"  - evidence: `{loc}` — {quote}")
    lines += ["", "## Edges", ""]
    by_id = {n["id"]: n for n in graph.get("nodes") or []}
    for edge in graph.get("edges") or []:
        h = (by_id.get(edge.get("head") or "") or {}).get("canonical_name") or edge.get("head")
        t = (by_id.get(edge.get("tail") or "") or {}).get("canonical_name") or edge.get("tail")
        ev = (edge.get("evidence") or [{}])[0]
        loc = f"{ev.get('source_id')}/{ev.get('paragraph_id')}" if ev else "n/a"
        extra = ""
        if edge.get("alignment_status"):
            extra = f" [{edge.get('alignment_status')}]"
        lines.append(f"- `{edge.get('id')}` {h} —**{edge.get('relation')}**→ {t}{extra} (source={edge.get('source_id')})")
        if ev.get("quote"):
            lines.append(f"  - evidence: `{loc}` — {ev.get('quote')}")
        if edge.get("rationale"):
            lines.append(f"  - note: {edge.get('rationale')}")
        if edge.get("condition"):
            lines.append(f"  - condition: {edge.get('condition')}")
    lines += ["", "## Cross-paper alignment", ""]
    aligns = graph.get("alignments") or []
    if not aligns:
        lines.append("No cross-paper alignment records were produced.")
    for rec in aligns:
        lines.append(
            f"- {rec.get('status')}: `{rec.get('left')}` {rec.get('left_name')} "
            f"vs `{rec.get('right')}` {rec.get('right_name')} ({rec.get('relation')})"
        )
        lines.append(f"  - {rec.get('rationale')}")
    lines += ["", "## Queries", ""]
    for q in (queries.get("queries") or []):
        lines.append(f"### {q.get('query_id')}: {q.get('question')}")
        lines.append(f"- status: {q.get('status')}")
        if q.get("note"):
            lines.append(f"- note: {q.get('note')}")
        ncount = len((q.get("subgraph") or {}).get("nodes") or [])
        ecount = len((q.get("subgraph") or {}).get("edges") or [])
        lines.append(f"- subgraph: {ncount} node(s), {ecount} edge(s)")
        for und in q.get("undetermined") or []:
            lines.append(f"- undetermined: {und}")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def to_turtle(graph: dict) -> str:
    lines = [
        "@prefix kg: <https://example.local/kg/> .",
        "@prefix rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#> .",
        "@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .",
        "",
        "# Turtle export for inspection. This is not RDF/XML and not an official answer.",
        "",
    ]
    for node in graph.get("nodes") or []:
        s = "kg:" + local_name(node.get("id") or "node")
        typ = local_name(node.get("type") or "unknown")
        lines.append(f"{s} a kg:{typ} ;")
        lines.append(f'  rdfs:label "{turtle_escape(node.get("canonical_name") or "")}" ;')
        lines.append(f'  kg:sourceId "{turtle_escape(node.get("source_id") or "")}" ;')
        ev = (node.get("evidence") or [{}])[0]
        if ev:
            if ev.get("paragraph_id"):
                lines.append(f'  kg:paragraphId "{turtle_escape(ev.get("paragraph_id") or "")}" ;')
            if ev.get("quote"):
                lines.append(f'  kg:quote "{turtle_escape(ev.get("quote") or "")}" ;')
        if node.get("value"):
            lines.append(f'  kg:value "{turtle_escape(node.get("value"))}" ;')
        lines[-1] = lines[-1].rstrip(" ;") + " ."
        lines.append("")
    by_id = {n["id"]: n for n in graph.get("nodes") or []}
    for edge in graph.get("edges") or []:
        h = "kg:" + local_name(edge.get("head") or "head")
        t = "kg:" + local_name(edge.get("tail") or "tail")
        rel = local_name(edge.get("relation") or "related")
        lines.append(f"{h} kg:{rel} {t} .")
        ev = (edge.get("evidence") or [{}])[0]
        if ev.get("paragraph_id") or ev.get("quote"):
            e = "kg:" + local_name(edge.get("id") or "edge")
            lines.append(f"{e} a kg:EvidenceBoundEdge ;")
            lines.append(f"  kg:head {h} ;")
            lines.append(f"  kg:tail {t} ;")
            if ev.get("paragraph_id"):
                lines.append(f'  kg:paragraphId "{turtle_escape(ev.get("paragraph_id") or "")}" ;')
            if ev.get("quote"):
                lines.append(f'  kg:quote "{turtle_escape(ev.get("quote") or "")}" ;')
            lines[-1] = lines[-1].rstrip(" ;") + " ."
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="Export graph.json, graph.md and graph.ttl (no XML).")
    parser.add_argument("--work-dir", required=True)
    parser.add_argument("--output-dir", required=True)
    args = parser.parse_args()
    work_dir = Path(args.work_dir)
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    graph = load_json(work_dir / "graph.json", optional=True) or {}
    queries = load_json(work_dir / "queries.json", optional=True) or {}
    alignment = load_json(work_dir / "alignment.json", optional=True) or {}
    validation = load_json(work_dir / "validation.json", optional=True) or {}
    corpus = load_json(work_dir / "corpus.json", optional=True) or {}

    write_json(output_dir / "graph.json", graph)
    write_text(output_dir / "graph.md", to_markdown(graph, queries))
    write_text(output_dir / "graph.ttl", to_turtle(graph))
    write_json(output_dir / "queries.json", queries)
    write_json(output_dir / "alignment.json", alignment)
    write_json(output_dir / "validation.json", validation)
    summary = {
        "papers": [
            {
                "source_id": p.get("source_id"),
                "role": p.get("role"),
                "doi": p.get("doi"),
                "title": p.get("title"),
                "authors": p.get("authors") or [],
                "paragraph_count": len(p.get("paragraphs") or []),
            }
            for p in (corpus.get("papers") or [])
        ],
        "warnings": corpus.get("warnings") or [],
        "missing": corpus.get("missing") or [],
        "locator_policy": corpus.get("locator_policy"),
    }
    write_json(output_dir / "corpus_summary.json", summary)
    # Also keep copies under work.
    write_text(work_dir / "graph.md", to_markdown(graph, queries))
    write_text(work_dir / "graph.ttl", to_turtle(graph))
    print(f"exported graph.json, graph.md, graph.ttl to {output_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
