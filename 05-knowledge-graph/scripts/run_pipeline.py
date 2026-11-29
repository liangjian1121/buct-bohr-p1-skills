#!/usr/bin/env python3
"""Run the knowledge-graph pipeline and keep an honest result.json up to date."""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from common import load_json, now_iso, write_json  # noqa: E402
from write_result import merge  # noqa: E402

STAGES = [
    "prepare_workspace.py",
    "load_corpus.py",
    "extract_candidates.py",
    "build_graph.py",
    "align_entities.py",
    "validate_graph.py",
    "query_graph.py",
    "export_graph.py",
]


def run_stage(name: str, argv: list[str]) -> dict[str, Any]:
    proc = subprocess.run(
        [sys.executable, str(SCRIPT_DIR / name), *argv],
        capture_output=True,
        text=True,
    )
    rec = {
        "stage": name,
        "ok": proc.returncode == 0,
        "returncode": proc.returncode,
        "stdout": (proc.stdout or "").strip()[-4000:],
        "stderr": (proc.stderr or "").strip()[-4000:],
    }
    print(proc.stdout or "", end="")
    if proc.stderr:
        print(proc.stderr, file=sys.stderr, end="")
    return rec


def write_result(case_path: Path, output_dir: Path, draft: dict) -> Path:
    case = {}
    if case_path.is_file():
        try:
            case = json.loads(case_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            case = {}
    result, _warnings = merge(case, draft)
    out = output_dir / "result.json"
    write_json(out, result)
    return out


def collect_sources(work_dir: Path, output_dir: Path) -> list[dict]:
    graph = load_json(work_dir / "graph.json", optional=True) or {}
    sources = []
    seen = set()
    for node in graph.get("nodes") or []:
        for ev in node.get("evidence") or []:
            key = (ev.get("source_id"), ev.get("paragraph_id"), ev.get("quote"))
            if key in seen:
                continue
            seen.add(key)
            sources.append({
                "source_id": ev.get("source_id") or "",
                "paragraph_id": ev.get("paragraph_id") or "",
                "quote": ev.get("quote") or "",
                "item": node.get("id"),
            })
    return sources[:400]


def make_draft(work_dir: Path, output_dir: Path, stage_logs: list[dict], started: str) -> dict[str, Any]:
    corpus = load_json(work_dir / "corpus.json", optional=True) or {}
    graph = load_json(work_dir / "graph.json", optional=True) or {}
    queries = load_json(work_dir / "queries.json", optional=True) or {}
    alignment = load_json(work_dir / "alignment.json", optional=True) or {}
    validation = load_json(work_dir / "validation.json", optional=True) or {}
    inventory = load_json(work_dir / "inventory.json", optional=True) or {}

    papers = list(corpus.get("papers") or [])
    nodes = list(graph.get("nodes") or [])
    edges = list(graph.get("edges") or [])
    qlist = list(queries.get("queries") or [])
    issues = list(validation.get("issues") or [])
    errors = [i for i in issues if i.get("severity") == "error"]
    missing = list(corpus.get("missing") or []) + list(inventory.get("missing_expected_files") or [])
    stage_fail = [s["stage"] for s in stage_logs if not s.get("ok")]

    uncertainty = []
    for issue in issues:
        uncertainty.append({
            "item": issue.get("item_id") or issue.get("code"),
            "reason": issue.get("message"),
            "confidence": "uncertain" if issue.get("severity") == "warning" else "error",
        })
    for w in corpus.get("warnings") or []:
        uncertainty.append({"item": "corpus", "reason": w, "confidence": "uncertain"})

    gaps = []
    for m in corpus.get("missing") or []:
        gaps.append({"item": "corpus", "reason": m})
    for name in inventory.get("missing_expected_files") or []:
        if name not in {"case.json", "task.md"}:
            gaps.append({"item": name, "reason": f"{name} was not present in the input. It was not invented."})
    if not any(p.get("role") == "secondary" for p in papers) and papers:
        gaps.append({"item": "secondary", "reason": "A second independent paper was not identified."})

    manual = []
    if any(n.get("type") == "unknown" for n in nodes):
        manual.append("Some nodes have type unknown and need a human or Agent review against the source text.")
    if load_json(work_dir / "candidates.json", optional=True).get("annotation_loaded") is False:
        manual.append("No annotations.json was provided. Conservative candidates only were used; Agent review can add evidenced entities and relations.")

    outputs = {}
    for name in ("graph.json", "graph.md", "graph.ttl", "queries.json", "alignment.json", "validation.json", "corpus_summary.json"):
        if (output_dir / name).is_file():
            outputs[name.replace(".", "_")] = name

    change_records = [{"time": started, "stage": "start"}]
    change_records.extend({"time": now_iso(), "stage": s["stage"], "ok": s.get("ok")} for s in stage_logs)
    change_records.extend((graph.get("change_records") or [])[:80])

    # Status policy.
    limits = []
    status = "success"
    if not papers or sum(len(p.get("paragraphs") or []) for p in papers) == 0:
        status = "failed"
        limits.append("No usable paper paragraphs were loaded.")
    elif errors or len(papers) < 2 or len(qlist) < 3 or stage_fail:
        status = "partial"
        if errors:
            limits.append(f"{len(errors)} validation error(s) remain.")
        if len(papers) < 2:
            limits.append("Fewer than two papers were loaded.")
        if len(qlist) < 3:
            limits.append("Fewer than three queries were executed.")
        if stage_fail:
            limits.append("Failed stages: " + ", ".join(stage_fail))
    if missing and status == "success":
        # Missing optional filenames are not fatal if two papers still loaded.
        if any("no paper" in m or "no paragraph" in m for m in (corpus.get("missing") or [])):
            status = "failed"
            limits.append("; ".join(corpus.get("missing") or []))

    if status == "success" and not limits:
        limits_text = (
            "Graph built from the provided papers only. Cross-paper concept matches are candidates, "
            "not identity. Numeric results and conditions remain paper-scoped."
        )
    else:
        limits_text = " ".join(limits) or "Partial or failed run; see gaps and uncertainty."

    self_check = {
        "paper_count": len(papers),
        "node_count": len(nodes),
        "edge_count": len(edges),
        "query_count": len(qlist),
        "alignment_counts": (alignment.get("counts") or {}),
        "validation_errors": validation.get("error_count", len(errors)),
        "validation_warnings": validation.get("warning_count", 0),
        "stages_ok": [s["stage"] for s in stage_logs if s.get("ok")],
        "stages_failed": stage_fail,
    }

    return {
        "status": status,
        "outputs": outputs,
        "sources": collect_sources(work_dir, output_dir),
        "uncertainty": uncertainty,
        "change_records": change_records,
        "manual_review": manual,
        "gaps": gaps,
        "errors": [s.get("stderr") or s["stage"] for s in stage_logs if not s.get("ok")],
        "self_check": self_check,
        "limits": limits_text,
        "graph_summary": {
            "papers": [
                {"source_id": p.get("source_id"), "role": p.get("role"), "doi": p.get("doi"), "title": p.get("title")}
                for p in papers
            ],
            "nodes": len(nodes),
            "edges": len(edges),
            "queries_executed": len(qlist),
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the literature knowledge-graph pipeline.")
    parser.add_argument("--input-dir", required=True)
    parser.add_argument("--work-dir", required=True)
    parser.add_argument("--output-dir", required=True)
    args = parser.parse_args()

    input_dir = Path(args.input_dir)
    work_dir = Path(args.work_dir)
    output_dir = Path(args.output_dir)
    work_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)

    case_path = input_dir / "case.json"
    started = now_iso()
    early = {
        "case_id": "",
        "status": "partial",
        "outputs": {},
        "sources": [],
        "uncertainty": [{"item": "pipeline", "reason": "pipeline still running or interrupted", "confidence": "uncertain"}],
        "change_records": [{"time": started, "stage": "start"}],
        "manual_review": [],
        "gaps": [],
        "errors": [],
        "self_check": {},
        "limits": "pipeline started; this file will be overwritten as stages finish.",
    }
    write_result(case_path, output_dir, early)

    stage_logs: list[dict] = []
    stage_logs.append(run_stage("prepare_workspace.py", ["--input-dir", str(input_dir), "--work-dir", str(work_dir)]))
    write_result(case_path, output_dir, make_draft(work_dir, output_dir, stage_logs, started))

    for name in ("load_corpus.py", "extract_candidates.py", "build_graph.py", "align_entities.py", "validate_graph.py", "query_graph.py"):
        if not (work_dir / "corpus.json").is_file() and name != "load_corpus.py":
            # Still try; load_corpus should have run first.
            pass
        stage_logs.append(run_stage(name, ["--work-dir", str(work_dir)]))
        write_result(case_path, output_dir, make_draft(work_dir, output_dir, stage_logs, started))

    stage_logs.append(run_stage("export_graph.py", ["--work-dir", str(work_dir), "--output-dir", str(output_dir)]))
    final = write_result(case_path, output_dir, make_draft(work_dir, output_dir, stage_logs, started))
    print(f"pipeline finished; result={final}")
    graph_ok = (output_dir / "graph.json").is_file() or (work_dir / "graph.json").is_file()
    if not graph_ok and not any(s.get("ok") for s in stage_logs):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
