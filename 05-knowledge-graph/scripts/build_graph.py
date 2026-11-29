#!/usr/bin/env python3
"""Build a paper-scoped graph incrementally: primary first, then secondary.

Existing node ids are never rewritten when the second paper is added.
Intra-paper aliases (case, abbreviation definitions) may merge. Cross-paper
identity is not decided here; see align_entities.py.
"""
from __future__ import annotations

import argparse
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from common import (  # noqa: E402
    ENTITY_TYPES,
    RELATION_TYPES,
    load_json,
    normalize_key,
    now_iso,
    write_json,
)


class UnionFind:
    def __init__(self) -> None:
        self.parent: dict[int, int] = {}

    def find(self, x: int) -> int:
        self.parent.setdefault(x, x)
        if self.parent[x] != x:
            self.parent[x] = self.find(self.parent[x])
        return self.parent[x]

    def union(self, a: int, b: int) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[rb] = ra


def mention_keys(m: dict) -> set[str]:
    keys = {normalize_key(m.get("name") or "")}
    for alias in m.get("aliases") or []:
        k = normalize_key(alias)
        if k:
            keys.add(k)
    if m.get("type") == "metric" and m.get("value"):
        # Valued metrics stay distinct even if the metric name repeats.
        keys = {normalize_key(f"{m.get('name')}|{m.get('value')}|{m.get('condition')}|{m.get('source_id')}")}
    return {k for k in keys if k}


def type_compatible(a: str, b: str) -> bool:
    if a == b:
        return True
    if "unknown" in {a, b}:
        return True
    return False


def preferred_type(a: str, b: str) -> str:
    if a == b:
        return a
    if a == "unknown":
        return b
    if b == "unknown":
        return a
    return a


def intra_paper_clusters(mentions: list[dict], source_id: str) -> list[list[int]]:
    idxs = [i for i, m in enumerate(mentions) if m.get("source_id") == source_id]
    uf = UnionFind()
    key_map: dict[str, list[int]] = defaultdict(list)
    for i in idxs:
        if mentions[i].get("instance_kind") == "instance" or mentions[i].get("type") in {"metric", "conclusion"}:
            # Only merge valued instances with an exact key, handled via mention_keys.
            pass
        for k in mention_keys(mentions[i]):
            key_map[k].append(i)
    for _k, group in key_map.items():
        first = group[0]
        for other in group[1:]:
            if not type_compatible(mentions[first].get("type") or "", mentions[other].get("type") or ""):
                continue
            # Do not merge a valued instance with a bare concept of the same name.
            kinds = {mentions[first].get("instance_kind"), mentions[other].get("instance_kind")}
            if "instance" in kinds and "concept" in kinds:
                continue
            if "instance" in kinds and (mentions[first].get("value") or "") != (mentions[other].get("value") or ""):
                continue
            uf.union(first, other)
    clusters: dict[int, list[int]] = defaultdict(list)
    for i in idxs:
        clusters[uf.find(i)].append(i)
    # Mentions not in idxs are ignored here.
    unused = [i for i in idxs if i not in uf.parent]
    for i in unused:
        clusters[i].append(i) if i not in clusters[uf.find(i)] else None
    return list(clusters.values())


def next_id(prefix: str, n: int) -> str:
    return f"{prefix}{n:03d}"


def build_for_paper(paper: dict, mentions: list[dict], relations: list[dict],
                    start_e: int, start_r: int) -> tuple[list[dict], list[dict], list[dict], int, int]:
    sid = paper.get("source_id") or ""
    clusters = intra_paper_clusters(mentions, sid)
    nodes: list[dict] = []
    changes: list[dict] = []
    mention_to_node: dict[int, str] = {}
    e = start_e
    # Stable order: paper, researchers, then others by first mention order.
    def cluster_sort(c: list[int]) -> tuple[int, int]:
        types = {mentions[i].get("type") for i in c}
        rank = 0 if "paper" in types else (1 if "researcher" in types else 2)
        return (rank, min(c))

    for cluster in sorted(clusters, key=cluster_sort):
        e += 1
        nid = next_id("E", e)
        members = [mentions[i] for i in cluster]
        typ = members[0].get("type") or "unknown"
        for m in members[1:]:
            typ = preferred_type(typ, m.get("type") or "unknown")
        names = []
        aliases = []
        evidence = []
        values = []
        conditions = []
        stances = []
        kinds = []
        for m in members:
            names.append(m.get("name") or "")
            aliases.extend(m.get("aliases") or [])
            aliases.append(m.get("name") or "")
            evidence.extend(m.get("evidence") or [])
            if m.get("value"):
                values.append(m.get("value"))
            if m.get("condition"):
                conditions.append(m.get("condition"))
            if m.get("stance"):
                stances.append(m.get("stance"))
            kinds.append(m.get("instance_kind") or "")
        # Canonical name: prefer a longer lowercase-expanded form over a short abbreviation.
        nonempty = [n for n in names if n]
        canonical = sorted(nonempty, key=lambda s: (-len(s), s.lower()))[0] if nonempty else nid
        aliases = [a for a in dict.fromkeys(aliases) if a and a != canonical]
        kind = "identity" if typ in {"paper", "researcher"} else (
            "instance" if typ in {"metric", "conclusion"} or "instance" in kinds else "concept"
        )
        node = {
            "id": nid,
            "type": typ if typ in ENTITY_TYPES else "unknown",
            "canonical_name": canonical,
            "aliases": aliases,
            "source_id": sid,
            "instance_kind": kind,
            "value": values[0] if values else "",
            "condition": conditions[0] if conditions else "",
            "stance": stances[0] if len(set(stances)) == 1 else ("unclear" if stances else "unclear"),
            "evidence": evidence,
            "merge_history": [
                {
                    "basis": "intra-paper alias or exact/normalized surface",
                    "members": nonempty,
                    "source_id": sid,
                }
            ] if len(members) > 1 else [],
        }
        if typ not in ENTITY_TYPES:
            node["type_note"] = f"type {typ!r} is not in the schema; stored as unknown"
            node["type"] = "unknown"
        nodes.append(node)
        for i in cluster:
            mention_to_node[i] = nid
        changes.append({
            "time": now_iso(),
            "action": "added_node",
            "node_id": nid,
            "source_id": sid,
            "name": canonical,
            "type": node["type"],
        })
        if len(members) > 1:
            changes.append({
                "time": now_iso(),
                "action": "merged_intra",
                "node_id": nid,
                "source_id": sid,
                "members": nonempty,
                "basis": "same paper, matching normalized name or abbreviation definition",
            })

    # Index by name for relation resolution within this paper.
    name_index: dict[str, str] = {}
    for node in nodes:
        name_index[normalize_key(node["canonical_name"])] = node["id"]
        for alias in node["aliases"]:
            name_index.setdefault(normalize_key(alias), node["id"])
    # Also allow reporting-head to resolve to the paper node.
    paper_nodes = [n for n in nodes if n["type"] == "paper"]
    if paper_nodes:
        name_index[normalize_key(sid)] = paper_nodes[0]["id"]
        if paper.get("doi"):
            name_index[normalize_key(paper["doi"])] = paper_nodes[0]["id"]

    edges: list[dict] = []
    r = start_r
    for rel in relations:
        if rel.get("source_id") != sid:
            continue
        head_key = normalize_key(rel.get("head") or "")
        tail_key = normalize_key(rel.get("tail") or "")
        hid = name_index.get(head_key)
        tid = name_index.get(tail_key)
        # For valued metrics, also try name|value|condition
        if not tid:
            for node in nodes:
                if node["type"] == "metric" and normalize_key(node["canonical_name"]) == tail_key:
                    tid = node["id"]
                    break
        if not hid or not tid:
            changes.append({
                "time": now_iso(),
                "action": "skipped_relation",
                "reason": "head or tail could not be resolved to a node in this paper",
                "head": rel.get("head"),
                "tail": rel.get("tail"),
                "source_id": sid,
                "paragraph_id": rel.get("paragraph_id"),
            })
            continue
        if hid == tid and rel.get("relation") != "defined_as":
            continue
        rtype = (rel.get("relation") or "").strip()
        if rtype not in RELATION_TYPES:
            changes.append({
                "time": now_iso(),
                "action": "skipped_relation",
                "reason": f"relation type {rtype!r} is not in the schema",
                "head": rel.get("head"),
                "tail": rel.get("tail"),
                "source_id": sid,
            })
            continue
        r += 1
        eid = next_id("R", r)
        edge = {
            "id": eid,
            "head": hid,
            "relation": rtype,
            "tail": tid,
            "source_id": sid,
            "condition": rel.get("condition") or "",
            "stance": rel.get("stance") or "unclear",
            "evidence_strength": rel.get("evidence_strength") or "direct",
            "evidence": rel.get("evidence") or [],
        }
        edges.append(edge)
        changes.append({
            "time": now_iso(),
            "action": "added_edge",
            "edge_id": eid,
            "source_id": sid,
            "relation": rtype,
        })
    return nodes, edges, changes, e, r


def main() -> int:
    parser = argparse.ArgumentParser(description="Build an incremental evidence-bound graph.")
    parser.add_argument("--work-dir", required=True)
    args = parser.parse_args()
    work_dir = Path(args.work_dir)
    corpus = load_json(work_dir / "corpus.json", optional=True) or {}
    candidates = load_json(work_dir / "candidates.json", optional=True) or {}
    papers = list(corpus.get("papers") or [])
    mentions = list(candidates.get("mentions") or [])
    relations = list(candidates.get("relations") or [])

    # Incremental order: primary, secondary, then any other papers. Keep ids.
    def order(p: dict) -> tuple[int, str]:
        role = (p.get("role") or "").lower()
        return ({"primary": 0, "secondary": 1}.get(role, 8), p.get("source_id") or "")

    papers = sorted(papers, key=order)
    all_nodes: list[dict] = []
    all_edges: list[dict] = []
    changes: list[dict] = []
    e = 0
    r = 0
    snapshots = []
    for paper in papers:
        nodes, edges, ch, e, r = build_for_paper(paper, mentions, relations, e, r)
        all_nodes.extend(nodes)
        all_edges.extend(edges)
        changes.extend(ch)
        snapshots.append({
            "after_source_id": paper.get("source_id"),
            "role": paper.get("role"),
            "node_count": len(all_nodes),
            "edge_count": len(all_edges),
            "last_node_id": all_nodes[-1]["id"] if all_nodes else None,
            "last_edge_id": all_edges[-1]["id"] if all_edges else None,
        })

    graph = {
        "nodes": all_nodes,
        "edges": all_edges,
        "papers": [
            {
                "source_id": p.get("source_id"),
                "role": p.get("role"),
                "doi": p.get("doi"),
                "title": p.get("title"),
                "authors": p.get("authors") or [],
                "license": p.get("license") or "",
                "paragraph_count": len(p.get("paragraphs") or []),
            }
            for p in papers
        ],
        "incremental": {
            "policy": "Primary is ingested first. Secondary (and any further papers) keep existing node and edge ids.",
            "snapshots": snapshots,
        },
        "change_records": changes,
        "locator_policy": (
            "Evidence locators are input paragraph_id values (JATS when provided). "
            "Do not invent original PDF page numbers."
        ),
    }
    write_json(work_dir / "graph_raw.json", graph)
    write_json(work_dir / "graph.json", graph)
    print(f"graph: {len(all_nodes)} node(s), {len(all_edges)} edge(s), papers={len(papers)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
