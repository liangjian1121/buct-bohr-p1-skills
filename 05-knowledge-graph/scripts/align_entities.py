#!/usr/bin/env python3
"""Cross-paper alignment: candidates and explicit non-merges.

Same generic method or material terms can be recorded as candidate_same_as.
They are never collapsed into one node. Valued metrics, conditions, samples,
and conclusions are recorded as not_same_as. Alias merges are not forced.
"""
from __future__ import annotations

import argparse
import sys
from itertools import combinations
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from common import load_json, normalize_key, now_iso, write_json  # noqa: E402


def surface_keys(node: dict) -> set[str]:
    keys = {normalize_key(node.get("canonical_name") or "")}
    for alias in node.get("aliases") or []:
        k = normalize_key(alias)
        if k:
            keys.add(k)
    return {k for k in keys if k}


def overlap_keys(a: dict, b: dict) -> list[str]:
    return sorted(surface_keys(a) & surface_keys(b))


def is_instance(node: dict) -> bool:
    return node.get("instance_kind") == "instance" or node.get("type") in {"metric", "conclusion"} or bool(node.get("value"))


def align_pair(a: dict, b: dict) -> dict[str, Any] | None:
    if a.get("source_id") == b.get("source_id"):
        return None
    if a.get("type") == "paper" or b.get("type") == "paper":
        return None
    shared = overlap_keys(a, b)
    type_match = a.get("type") == b.get("type") or "unknown" in {a.get("type"), b.get("type")}

    # Researchers: only a candidate if the full normalized name matches; still not merged.
    if a.get("type") == "researcher" or b.get("type") == "researcher":
        if not shared or not type_match:
            return None
        return {
            "left": a["id"],
            "right": b["id"],
            "status": "candidate",
            "relation": "candidate_same_as",
            "shared_surfaces": shared,
            "rationale": (
                "The same normalized person name appears in two papers. This is a candidate only; "
                "the nodes stay distinct because authorship and affiliations may still differ."
            ),
        }

    if is_instance(a) or is_instance(b):
        if not shared and normalize_key(a.get("canonical_name") or "") != normalize_key(b.get("canonical_name") or ""):
            # Unrelated instance nodes are not recorded.
            return None
        rationale = (
            "The same generic metric or conclusion wording appears in more than one paper, "
            "or both nodes carry values/conditions. Same wording does not mean the same sample, "
            "dataset, model instance, experimental condition, or numeric result. The nodes must not be merged, "
            "and the values must not be fused into one conclusion."
        )
        if a.get("value") and b.get("value") and a.get("value") != b.get("value"):
            rationale += f" Observed values differ ({a.get('value')} vs {b.get('value')})."
        if a.get("condition") and b.get("condition") and a.get("condition") != b.get("condition"):
            rationale += f" Conditions differ ({a.get('condition')} vs {b.get('condition')})."
        return {
            "left": a["id"],
            "right": b["id"],
            "status": "must_not_merge",
            "relation": "not_same_as",
            "shared_surfaces": shared or [normalize_key(a.get("canonical_name") or ""), normalize_key(b.get("canonical_name") or "")],
            "rationale": rationale,
        }

    # Concept-level method/material/task.
    if not shared:
        return None
    if not type_match:
        return {
            "left": a["id"],
            "right": b["id"],
            "status": "must_not_merge",
            "relation": "not_same_as",
            "shared_surfaces": shared,
            "rationale": (
                f"Surface forms overlap ({', '.join(shared)}), but the types differ "
                f"({a.get('type')} vs {b.get('type')}). The nodes were not merged."
            ),
        }
    return {
        "left": a["id"],
        "right": b["id"],
        "status": "candidate",
        "relation": "candidate_same_as",
        "shared_surfaces": shared,
        "rationale": (
            f"The two papers share the surface form(s) {', '.join(shared)} at the concept level. "
            "This is a candidate alignment only. It does not mean both papers used the same physical "
            "sample, model instance, dataset, or experimental condition. Nodes are kept separate."
        ),
    }


def evidence_pair(a: dict, b: dict) -> list[dict]:
    ev = []
    for node in (a, b):
        items = node.get("evidence") or []
        if items:
            ev.append(items[0])
    return ev


def main() -> int:
    parser = argparse.ArgumentParser(description="Record cross-paper alignment decisions without collapsing nodes.")
    parser.add_argument("--work-dir", required=True)
    args = parser.parse_args()
    work_dir = Path(args.work_dir)
    graph = load_json(work_dir / "graph.json", optional=True) or load_json(work_dir / "graph_raw.json", optional=True) or {}
    nodes = list(graph.get("nodes") or [])
    by_id = {n["id"]: n for n in nodes}
    alignments: list[dict] = []
    new_edges: list[dict] = list(graph.get("edges") or [])
    changes = list(graph.get("change_records") or [])

    # Compare every pair from different papers.
    existing_rel_count = len(new_edges)
    r = existing_rel_count
    for a, b in combinations(nodes, 2):
        rec = align_pair(a, b)
        if not rec:
            continue
        rec["left_name"] = a.get("canonical_name")
        rec["right_name"] = b.get("canonical_name")
        rec["left_source_id"] = a.get("source_id")
        rec["right_source_id"] = b.get("source_id")
        rec["left_type"] = a.get("type")
        rec["right_type"] = b.get("type")
        rec["evidence"] = evidence_pair(a, b)
        alignments.append(rec)
        r += 1
        eid = f"R{r:03d}"
        new_edges.append({
            "id": eid,
            "head": rec["left"],
            "relation": rec["relation"],
            "tail": rec["right"],
            "source_id": f"{a.get('source_id')}+{b.get('source_id')}",
            "condition": "",
            "stance": "unclear",
            "evidence_strength": "weak",
            "evidence": rec["evidence"],
            "alignment_status": rec["status"],
            "rationale": rec["rationale"],
        })
        changes.append({
            "time": now_iso(),
            "action": "candidate_align" if rec["status"] == "candidate" else "refused_merge",
            "edge_id": eid,
            "left": rec["left"],
            "right": rec["right"],
            "status": rec["status"],
            "rationale": rec["rationale"],
        })

    graph["edges"] = new_edges
    graph["alignments"] = alignments
    graph["change_records"] = changes
    graph["alignment_policy"] = {
        "auto_merge_across_papers": False,
        "force_alias_merge": False,
        "instance_values_and_conditions": "never_merged_or_fused",
        "note": "candidate_same_as is not identity. not_same_as records a refusal to merge.",
    }
    write_json(work_dir / "graph.json", graph)
    write_json(work_dir / "alignment.json", {
        "alignments": alignments,
        "policy": graph["alignment_policy"],
        "counts": {
            "candidate": sum(1 for a in alignments if a["status"] == "candidate"),
            "must_not_merge": sum(1 for a in alignments if a["status"] == "must_not_merge"),
        },
    })
    print(
        f"alignment: {len(alignments)} record(s) "
        f"(candidate={sum(1 for a in alignments if a['status']=='candidate')}, "
        f"must_not_merge={sum(1 for a in alignments if a['status']=='must_not_merge')})"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
