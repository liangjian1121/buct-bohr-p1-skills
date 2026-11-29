#!/usr/bin/env python3
"""Local self-check on the bundled example only.

This is not an official contest case and does not produce a contest score.
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
SKILL_ROOT = SCRIPT_DIR.parent
EXAMPLES = SKILL_ROOT / "examples"


def fail(msg: str, failures: list[str]) -> None:
    failures.append(msg)
    print("FAIL: " + msg, file=sys.stderr)


def ok(msg: str) -> None:
    print("OK: " + msg)


def run_pipeline(input_dir: Path, work_dir: Path, output_dir: Path) -> int:
    proc = subprocess.run(
        [
            sys.executable,
            str(SCRIPT_DIR / "run_pipeline.py"),
            "--input-dir", str(input_dir),
            "--work-dir", str(work_dir),
            "--output-dir", str(output_dir),
        ],
        capture_output=True,
        text=True,
    )
    if proc.stdout:
        print(proc.stdout)
    if proc.stderr:
        print(proc.stderr, file=sys.stderr)
    return proc.returncode


def copy_examples(input_dir: Path, with_annotations: bool) -> None:
    input_dir.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(EXAMPLES / "sample_case.json", input_dir / "case.json")
    shutil.copyfile(EXAMPLES / "sample_task.md", input_dir / "task.md")
    for name in (
        "corpus-manifest.json",
        "material.json",
        "primary-material.json",
        "secondary-material.json",
    ):
        shutil.copyfile(EXAMPLES / name, input_dir / name)
    if with_annotations:
        shutil.copyfile(EXAMPLES / "sample_annotations.json", input_dir / "annotations.json")


def load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def check_happy_path(failures: list[str], with_annotations: bool) -> None:
    label = "with-annotations" if with_annotations else "candidates-only"
    with tempfile.TemporaryDirectory(prefix=f"kg-selfcheck-{label}-") as tmp:
        root = Path(tmp)
        input_dir, work_dir, output_dir = root / "input", root / "work", root / "output"
        copy_examples(input_dir, with_annotations=with_annotations)
        code = run_pipeline(input_dir, work_dir, output_dir)
        if code != 0:
            fail(f"{label}: pipeline exited {code}", failures)

        result_path = output_dir / "result.json"
        if not result_path.is_file():
            fail(f"{label}: result.json missing", failures)
            return
        result = load(result_path)
        if result.get("case_id") != "example-not-official":
            fail(f"{label}: case_id was {result.get('case_id')!r}, expected example-not-official", failures)
        else:
            ok(f"{label}: case_id copied from the example case.json")
        if result.get("official_placeholder") != "keep-me":
            fail(f"{label}: official_placeholder was dropped or changed: {result.get('official_placeholder')!r}", failures)
        else:
            ok(f"{label}: official_placeholder preserved from output_contract")
        if result.get("status") not in {"success", "partial"}:
            fail(f"{label}: status should be success or partial, got {result.get('status')!r}", failures)
        else:
            ok(f"{label}: status={result.get('status')}")

        for name in ("graph.json", "graph.md", "graph.ttl", "queries.json", "alignment.json", "validation.json"):
            if not (output_dir / name).is_file():
                fail(f"{label}: {name} missing from output", failures)
            else:
                ok(f"{label}: wrote {name}")

        graph = load(output_dir / "graph.json")
        papers = graph.get("papers") or []
        sids = {p.get("source_id") for p in papers}
        roles = {p.get("role") for p in papers}
        if "primary" not in roles or "secondary" not in roles:
            fail(f"{label}: expected primary and secondary papers, got roles={roles}", failures)
        else:
            ok(f"{label}: both papers present ({sids})")
        dois = {p.get("doi") for p in papers}
        if "10.0000/sample-primary-go-membrane" not in dois or "10.0000/sample-secondary-rgo-membrane" not in dois:
            fail(f"{label}: sample DOIs were not kept on their own papers: {dois}", failures)
        else:
            ok(f"{label}: each sample DOI stays on its own paper")
        primary = next(p for p in papers if p.get("role") == "primary")
        secondary = next(p for p in papers if p.get("role") == "secondary")
        if "Ada Sample" in (secondary.get("authors") or []):
            fail(f"{label}: first-paper author was copied onto the second paper", failures)
        else:
            ok(f"{label}: first-paper authors were not copied onto the second paper")

        nodes = graph.get("nodes") or []
        if len(nodes) < 6:
            fail(f"{label}: expected a non-trivial graph, got {len(nodes)} node(s)", failures)
        else:
            ok(f"{label}: {len(nodes)} node(s), {len(graph.get('edges') or [])} edge(s)")

        # Evidence quotes must appear in the corpus paragraphs.
        corpus = load(work_dir / "corpus.json")
        para = {}
        for paper in corpus.get("papers") or []:
            for item in paper.get("paragraphs") or []:
                para[(item.get("source_id"), item.get("paragraph_id"))] = item.get("text") or ""
        ev_fail = 0
        for node in nodes:
            typ = node.get("type")
            for ev in node.get("evidence") or []:
                if ev.get("evidence_strength") == "metadata" or ev.get("locator_kind") == "metadata":
                    continue
                text = para.get((ev.get("source_id"), ev.get("paragraph_id")), "")
                quote = ev.get("quote") or ""
                if quote and quote not in text and quote.rstrip("…") not in text:
                    ev_fail += 1
        if ev_fail:
            fail(f"{label}: {ev_fail} node quote(s) were not found in the cited paragraph", failures)
        else:
            ok(f"{label}: node quotes bind to real paragraph text")

        # 98% and 45% must not live on one node.
        fused = False
        for node in nodes:
            evtext = json.dumps(node, ensure_ascii=False)
            if "98%" in evtext and "45%" in evtext:
                fused = True
            if node.get("value") and "98" in str(node.get("value")) and "45" in str(node.get("value")):
                fused = True
        if fused:
            fail(f"{label}: 98% and 45% appear fused on one node", failures)
        else:
            ok(f"{label}: 98% and 45% were not fused into one node")

        # GO should be a cross-paper candidate; valued rejection rates must not merge.
        aligns = graph.get("alignments") or load(output_dir / "alignment.json").get("alignments") or []
        cand_go = False
        refused_metric = False
        for rec in aligns:
            names = " ".join([
                rec.get("left_name") or "",
                rec.get("right_name") or "",
                " ".join(rec.get("shared_surfaces") or []),
            ]).lower()
            if rec.get("status") == "candidate" and ("graphene oxide" in names or names.strip() == "go" or " go " in f" {names} "):
                cand_go = True
            if rec.get("status") == "must_not_merge" and rec.get("relation") == "not_same_as":
                if rec.get("left_type") == "metric" or rec.get("right_type") == "metric" or "rejection" in names:
                    refused_metric = True
        if not cand_go:
            fail(f"{label}: expected a candidate_same_as record for graphene oxide / GO across papers", failures)
        else:
            ok(f"{label}: GO/graphene oxide recorded as a cross-paper candidate, not a forced merge")
        if not refused_metric:
            fail(f"{label}: expected a not_same_as record for the valued rejection metrics", failures)
        else:
            ok(f"{label}: valued rejection metrics were marked must-not-merge")

        queries = load(output_dir / "queries.json")
        qlist = queries.get("queries") or []
        if len(qlist) < 3:
            fail(f"{label}: expected at least 3 executed queries, got {len(qlist)}", failures)
        else:
            ok(f"{label}: {len(qlist)} queries executed")
        answered = [q for q in qlist if q.get("status") in {"answered", "partial"}]
        if len(answered) < 3:
            fail(f"{label}: fewer than 3 queries returned a subgraph or partial result", failures)
        else:
            ok(f"{label}: at least 3 queries returned results with evidence")

        md = (output_dir / "graph.md").read_text(encoding="utf-8")
        ttl = (output_dir / "graph.ttl").read_text(encoding="utf-8")
        if "PDF page" in md.lower() and "not" not in md.lower():
            fail(f"{label}: graph.md appears to claim PDF page numbers", failures)
        if "<rdf:" in ttl.lower() or "<xml" in ttl.lower():
            fail(f"{label}: Turtle export unexpectedly contains XML", failures)
        else:
            ok(f"{label}: exports are Markdown/JSON/Turtle text, not XML")

        # Combined experiment question should not be answered as a fabricated yes.
        combined = [q for q in qlist if "combined" in (q.get("question") or "").lower() or "methylene blue and nacl" in (q.get("question") or "").lower()]
        for q in combined:
            blob = json.dumps(q, ensure_ascii=False).lower()
            if q.get("status") == "answered" and "yes" in (q.get("note") or "").lower() and "not" not in blob:
                fail(f"{label}: combined GO/rGO experiment was answered as a fact", failures)
            elif q.get("status") in {"no_result", "partial", "answered"}:
                ok(f"{label}: unreported combined experiment was not fabricated (status={q.get('status')})")

        validation = load(output_dir / "validation.json")
        mixed = [i for i in validation.get("issues") or [] if i.get("code") == "mixed_subject" and i.get("severity") == "error"]
        if mixed:
            fail(f"{label}: mixed_subject errors on the clean example: {mixed}", failures)
        else:
            ok(f"{label}: no mixed_subject errors on the example")
        if result.get("status") == "success" and validation.get("error_count", 0) > 0:
            fail(f"{label}: status=success but validation still has errors", failures)


def check_empty_case(failures: list[str]) -> None:
    with tempfile.TemporaryDirectory(prefix="kg-empty-") as tmp:
        root = Path(tmp)
        input_dir, work_dir, output_dir = root / "input", root / "work", root / "output"
        input_dir.mkdir()
        case = {
            "case_id": "example-empty-not-official",
            "output_contract": {"official_placeholder": "keep-me-too", "case_id": ""},
        }
        (input_dir / "case.json").write_text(json.dumps(case, ensure_ascii=False), encoding="utf-8")
        (input_dir / "task.md").write_text("示例空输入（不是正式案例）。请在材料缺失时诚实说明。\n", encoding="utf-8")
        code = run_pipeline(input_dir, work_dir, output_dir)
        result_path = output_dir / "result.json"
        if not result_path.is_file():
            fail("empty-case run did not write result.json", failures)
            return
        result = load(result_path)
        if result.get("case_id") != "example-empty-not-official":
            fail(f"empty-case case_id was {result.get('case_id')!r}", failures)
        else:
            ok("empty-case case_id copied")
        if result.get("official_placeholder") != "keep-me-too":
            fail("empty-case dropped official_placeholder", failures)
        else:
            ok("empty-case official_placeholder preserved")
        if result.get("status") not in {"failed", "partial"}:
            fail(f"empty case should be failed or partial, got {result.get('status')!r}", failures)
        else:
            ok(f"empty-case status={result.get('status')}")
        if not str(result.get("limits") or "").strip():
            fail("empty-case result lacks limits", failures)
        else:
            ok("empty-case recorded limits")
        if code not in {0, 1}:
            fail(f"empty-case unexpected exit {code}", failures)


def check_skill_tree(failures: list[str]) -> None:
    banned_suffix = {".xml", ".pyc", ".pyo", ".so", ".env"}
    banned_names = {".gitignore", ".gitattributes", ".ds_store", "thumbs.db"}
    for path in SKILL_ROOT.rglob("*"):
        rel = path.relative_to(SKILL_ROOT)
        if any(part in {"__pycache__", ".git"} or part.startswith(".") for part in rel.parts):
            if path.name not in {"."}:
                fail(f"Skill tree contains a hidden or skipped path that should not be submitted: {rel}", failures)
            continue
        if path.is_symlink():
            fail(f"symlink in Skill tree: {rel}", failures)
        if path.is_file():
            if path.suffix.lower() in banned_suffix or path.name.lower() in banned_names:
                fail(f"unsupported or banned file in Skill tree: {rel}", failures)
            if path.name == "GITHUB_URL.txt":
                fail("GITHUB_URL.txt is present but no real public repository was provided; omit the file", failures)
    ok("Skill tree has no .xml, dotfiles, symlinks, or bytecode in the walk used for this check")


def main() -> int:
    parser = argparse.ArgumentParser(description="Self-check the bundled example (not an official case)")
    parser.parse_args()
    if not (EXAMPLES / "primary-material.json").is_file():
        print("examples/primary-material.json is missing", file=sys.stderr)
        return 2
    failures: list[str] = []
    check_skill_tree(failures)
    check_happy_path(failures, with_annotations=False)
    check_happy_path(failures, with_annotations=True)
    check_empty_case(failures)
    if failures:
        print(f"\n{len(failures)} self-check failure(s). This is not an official score.")
        return 1
    print("\nAll local example self-checks passed. This is not an official contest score.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
