#!/usr/bin/env python3
"""Local self-check on bundled example data only.

This is not an official case, not a formal score, and not a prepared answer
for the evaluation platform. It only checks that the Skill interface works
on the sample files shipped in examples/.
"""
from __future__ import annotations

import json
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import extract_case_id, load_json, merge_result  # noqa: E402
from compile_and_diagnose import parse_tex_log, static_diagnostics  # noqa: E402
from inventory_project import build_inventory  # noqa: E402
from parse_source import analyze_files  # noqa: E402
import run_pipeline  # noqa: E402

SKILL_ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = SKILL_ROOT / "examples"


class CheckFailure(Exception):
    pass


def check(cond: bool, message: object) -> None:
    if not cond:
        raise CheckFailure(str(message))


def copy_example(dest: Path) -> None:
    dest.mkdir(parents=True, exist_ok=True)
    mapping = {
        "sample_case.json": "case.json",
        "sample_task.md": "task.md",
        "sample_main.tex": "sample_main.tex",
        "sample_refs.bib": "sample_refs.bib",
    }
    for src_name, dest_name in mapping.items():
        src = EXAMPLES / src_name
        check(src.is_file(), f"missing example file: {src_name}")
        shutil.copy2(src, dest / dest_name)


def test_case_id_and_contract() -> None:
    case = {
        "case_id": "example-local-latex-001",
        "output_contract": {"official_field": None, "manuscript": ""},
    }
    draft = {
        "status": "partial",
        "limits": "unit test",
        "manuscript": "source/sample_main.tex",
        "official_field": "filled",
    }
    result, warnings = merge_result(case, draft)
    check(result["case_id"] == "example-local-latex-001", f"case_id not copied: {result.get('case_id')}")
    check("official_field" in result, result)
    check(result["official_field"] == "filled", result)
    check(result["manuscript"] == "source/sample_main.tex", result)
    check(result["status"] == "partial", result)

    result2, warnings2 = merge_result({"output_contract": {"x": 1}}, {"status": "partial", "limits": "no id"})
    check(result2["case_id"] == "", f"invented case_id: {result2['case_id']!r}")
    check(any("case_id" in w for w in warnings2), warnings2)
    check("x" in result2, result2)
    check(extract_case_id({"id": "not-a-case-id-key", "case_id": "keep-me"}) == "keep-me", "prefer case_id")
    print("ok: case_id copy / no invention, output_contract preserved")


def test_log_parser_finds_multiple_errors() -> None:
    log_path = EXAMPLES / "sample_tex_log.txt"
    text = log_path.read_text(encoding="utf-8")
    parsed = parse_tex_log(text, default_file="sample_main.tex")
    check(parsed["error_count"] >= 4, f"parser stopped too early: {json.dumps(parsed, ensure_ascii=False, indent=2)}")
    categories = {e.get("category") for e in parsed["errors"]}
    check("missing_package" in categories, f"booktabs missing not classified: {categories}")
    check("undefined_command" in categories, f"undefined command missing: {categories}")
    check("math_mode" in categories, f"missing $ not classified: {categories}")
    check("missing_environment" in categories, f"align undefined not classified: {categories}")
    # file/line present for at least some
    with_line = [e for e in parsed["errors"] if e.get("line")]
    check(len(with_line) >= 2, f"expected file/line on multiple errors: {parsed['errors']}")
    warn_cat = {w.get("category") for w in parsed["warnings"]}
    check("undefined_citation" in warn_cat, warn_cat)
    check("undefined_reference" in warn_cat, warn_cat)
    check("duplicate_label" in warn_cat, warn_cat)
    check(parsed["overfull_hbox_count"] >= 1, parsed)
    check(parsed["rerun_suggested"] is True, parsed)
    check(parsed["latex_version"] == "2023-11-01", parsed)
    check(parsed["stopped_at_first_error_only"] is False, parsed)
    print(f"ok: log parser collected {parsed['error_count']} errors and {parsed['warning_count']} warnings")


def test_static_diagnostics_on_broken_fixture() -> None:
    with tempfile.TemporaryDirectory(prefix="latex-broken-") as tmp:
        root = Path(tmp)
        shutil.copy2(EXAMPLES / "sample_broken_main.tex", root / "sample_broken_main.tex")
        inv = build_inventory(root, case={"main_tex": "sample_broken_main.tex"}, task_text="")
        analysis = analyze_files([("sample_broken_main.tex", root / "sample_broken_main.tex")])
        issues = static_diagnostics(inv, analysis)
        cats = {i.get("category") for i in issues}
        check("missing_environment" in cats or "odd_dollar_count" in cats, f"expected multiple static issues, got {issues}")
        check(any(i.get("category") == "undefined_citation" for i in issues), issues)
        check(any(i.get("category") == "undefined_reference" for i in issues), issues)
        check(len(issues) >= 3, f"should not stop at the first static issue: {issues}")
        print(f"ok: static diagnostics on broken fixture collected {len(issues)} issues")


def test_pipeline_good_and_missing() -> None:
    with tempfile.TemporaryDirectory(prefix="latex-selfcheck-") as tmp:
        tmp_path = Path(tmp)
        inp = tmp_path / "input"
        work = tmp_path / "work"
        out = tmp_path / "output"
        copy_example(inp)

        run_pipeline.stage_prepare(inp, work, out)
        check((out / "result.json").is_file(), "prepare should write early result.json")
        early = load_json(out / "result.json")
        check(early.get("case_id") == "example-local-latex-001", early)
        check("official_field" in early, f"official contract field dropped: {early}")
        check(early.get("status") in {"partial", "failed", "success"}, early)

        run_pipeline.stage_inventory(inp, work, out)
        inv = load_json(out / "project_inventory.json")
        check(inv.get("main_file") == "sample_main.tex", inv)
        check((out / "source_map.md").is_file(), "missing source_map.md")

        run_pipeline.stage_compile(inp, work, out, apply_fixes=True)
        run_pipeline.stage_finalize(inp, work, out)
        result = load_json(out / "result.json")
        check(result.get("case_id") == "example-local-latex-001", result)
        check("official_field" in result, result)
        # manuscript should be filled from contract alias if empty official field
        check(result.get("manuscript") in {"source/", "source/sample_main.tex"} or result.get("outputs", {}).get("editable_source_dir") == "source/", result)
        check((out / "source" / "sample_main.tex").is_file(), "editable source not delivered")
        check((out / "source" / "sample_refs.bib").is_file(), "bib not delivered with source")
        check((out / "compile_report.md").is_file(), "missing compile report")
        check((out / "diagnostics.json").is_file(), "missing diagnostics")
        check((out / "consistency_report.md").is_file(), "missing consistency report")
        check((out / "reproducibility.md").is_file(), "missing reproducibility record")
        check((out / "changelog.md").is_file(), "missing changelog")
        tex = (out / "source" / "sample_main.tex").read_text(encoding="utf-8")
        check("amsmath" in tex, "conservative fix should add amsmath because align was used")
        diag = load_json(out / "diagnostics.json")
        check(diag.get("stopped_at_first_error_only") is False, diag)

        compiler = bool((load_json(out / "compile_report.json") or {}).get("compiler_available"))
        if not compiler:
            check(result.get("status") == "partial", f"without TeX, must not claim success: {result.get('status')} {result.get('limits')}")
            check(not (out / "preview.pdf").is_file(), "must not fabricate a PDF when no compiler is present")
            check(result.get("self_check", {}).get("no_fabricated_compile") is True, result.get("self_check"))
            limits = str(result.get("limits") or "")
            check("not available" in limits.lower() or "not claimed" in limits.lower() or "TeX engine" in limits, limits)
        else:
            check(result.get("status") in {"success", "partial"}, result)
        print(f"ok: pipeline on sample fixture status={result.get('status')} compiler={compiler}")

    with tempfile.TemporaryDirectory(prefix="latex-empty-") as tmp:
        tmp_path = Path(tmp)
        inp = tmp_path / "input"
        inp.mkdir()
        work = tmp_path / "work"
        out = tmp_path / "output"
        run_pipeline.stage_prepare(inp, work, out)
        early = load_json(out / "result.json")
        check(early.get("status") == "failed", f"empty input should fail, got {early}")
        check(early.get("case_id") == "", f"invented case_id on empty input: {early.get('case_id')!r}")
        print("ok: empty input fails without inventing case_id")


def main() -> int:
    tests = [
        test_case_id_and_contract,
        test_log_parser_finds_multiple_errors,
        test_static_diagnostics_on_broken_fixture,
        test_pipeline_good_and_missing,
    ]
    for fn in tests:
        fn()
    print("all local self-checks passed (example fixtures only, not an official score)")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except CheckFailure as exc:
        print(f"SELF-CHECK FAILED: {exc}", file=sys.stderr)
        raise SystemExit(1)
