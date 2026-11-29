#!/usr/bin/env python3
"""Local self-check on packaged example data. This is not an official score.

Run from the skill root or by absolute path. The script writes temporary
files under a scratch directory and never touches official case inputs.
"""
from __future__ import annotations

import json
import shutil
import sys
import tempfile
import traceback
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
SKILL_ROOT = SCRIPT_DIR.parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import analysis  # noqa: E402
import guards  # noqa: E402
import run_pipeline  # noqa: E402
import text_io  # noqa: E402
import write_result  # noqa: E402


class Fail(AssertionError):
    pass


def check(cond: bool, msg: str) -> None:
    if not cond:
        raise Fail(msg)


def test_good_english_polish() -> None:
    orig = (SKILL_ROOT / "examples/sample_abstract_en.md").read_text(encoding="utf-8")
    good = (SKILL_ROOT / "examples/sample_abstract_en.good.md").read_text(encoding="utf-8")
    report = guards.compare_extracts(guards.extract_all(orig), guards.extract_all(good))
    errors = [i for i in report["issues"] if i.get("severity") == "error"]
    check(not errors, f"good polish should keep guards: {errors}")
    # Numbers 42.5, 250, 3.0, 6, 1.0 and citations / fig refs must all remain.
    cats = report["categories"]
    check(not cats["number"]["missing"], f"numbers missing in good polish: {cats['number']}")
    check(not cats["citation"]["missing"], f"citations missing: {cats['citation']}")
    check(not cats["crossref"]["missing"], f"crossrefs missing: {cats['crossref']}")
    check(not cats["hedge"]["class_missing"], f"hedge classes missing: {cats['hedge']}")


def test_naive_rewrite_caught() -> None:
    orig = (SKILL_ROOT / "examples/sample_abstract_en.md").read_text(encoding="utf-8")
    naive = (SKILL_ROOT / "examples/sample_abstract_en.naive.md").read_text(encoding="utf-8")
    report = guards.compare_extracts(guards.extract_all(orig), guards.extract_all(naive))
    kinds = {i["kind"] for i in report["issues"] if i.get("severity") == "error"}
    check("hedge_class_shift" in kinds, f"naive rewrite should shift hedges, got {report['issues']}")
    check("number_missing" in kinds, f"naive rewrite should change 42.5% to 43%, got {report['issues']}")
    # [12] after Fig. 2a was dropped; [12-14] remains, so a citation token is missing.
    check("citation_missing" in kinds, f"naive rewrite should drop a citation, got {report['issues']}")


def test_chinese_terms_and_guards() -> None:
    orig = (SKILL_ROOT / "examples/sample_paragraph_zh.md").read_text(encoding="utf-8")
    good = (SKILL_ROOT / "examples/sample_paragraph_zh.good.md").read_text(encoding="utf-8")
    extracted = guards.extract_all(orig)
    num_vals = {s["value"] + ("|" + s["unit"] if s["unit"] else "") for s in extracted["number"]}
    check("42.5|%" in num_vals, f"Chinese sample should extract 42.5%: {extracted['number']}")
    check("3.0|mmolg-1" in num_vals, f"Chinese sample should extract 3.0 mmol g-1: {extracted['number']}")
    check(extracted["citation"], "Chinese sample should extract citations")
    check(extracted["crossref"], "Chinese sample should extract figure/table refs")
    report = guards.compare_extracts(extracted, guards.extract_all(good))
    errors = [i for i in report["issues"] if i.get("severity") == "error"]
    check(not errors, f"good Chinese polish should keep guards: {errors}")
    gloss = analysis.load_glossary(SKILL_ROOT / "examples/sample_glossary.json")
    applied, changes = analysis.apply_glossary(orig, gloss)
    check(any(c["preferred"] == "金属有机框架" if False else c["revised"] == "金属有机框架" for c in changes) or "金属-有机框架" not in applied,
          f"glossary should unify 金属-有机框架: changes={changes}")
    check("金属-有机框架" not in applied, f"variant still present: {applied}")
    check("42.5%" in applied and "[12]" in applied, "glossary apply must not eat numbers/citations")


def test_changelog_and_annotations() -> None:
    orig = (SKILL_ROOT / "examples/sample_abstract_en.md").read_text(encoding="utf-8")
    good = (SKILL_ROOT / "examples/sample_abstract_en.good.md").read_text(encoding="utf-8")
    anns = json.loads((SKILL_ROOT / "examples/change_annotations.sample.json").read_text(encoding="utf-8"))
    recs = analysis.draft_changelog(orig, good, anns)
    edited = [r for r in recs if r["alignment"] != "equal"]
    check(edited, "good polish should have some sentence-level edits")
    missing = analysis.incomplete_records(recs)
    check(not missing, f"annotated changelog should be complete, incomplete={missing} recs={edited}")
    md = analysis.changelog_markdown(recs)
    for col in ("原文", "改文", "修改类型", "理由"):
        check(col in md, f"changelog markdown missing column {col}")
    types = {r["change_type"] for r in edited}
    check("grammar" in types and "terminology" in types, f"expected grammar+terminology labels, got {types}")


def test_write_result_contract() -> None:
    case = {
        "case_id": "example-local-001",
        "output_contract": {"official_field": None, "polished_text": ""},
        "id": "should-not-override-case-id",
    }
    draft = {"status": "success", "polished_text": "ok", "outputs": {"changelog": "changelog.md"}}
    result, warnings = write_result.merge(case, draft)
    check(result["case_id"] == "example-local-001", f"case_id not copied: {result.get('case_id')}")
    check("official_field" in result and "polished_text" in result, f"official fields dropped: {result.keys()}")
    check(result["polished_text"] == "ok", "draft should fill official field")
    check(result["status"] == "success", result["status"])
    check("sources" in result and "uncertainty" in result and "change_records" in result, "extension fields missing")

    empty_case = {"title": "no id here"}
    result2, warnings2 = write_result.merge(empty_case, {"status": "partial", "limits": "no case id"})
    check(result2["case_id"] == "", f"invented case_id: {result2['case_id']!r}")
    check(any("case_id" in w for w in warnings2), warnings2)


def test_pipeline_good_and_naive(tmp: Path) -> None:
    def run_one(name: str, revised_src: Path, expect_success: bool) -> dict:
        root = tmp / name
        inp, work, out = root / "input", root / "work", root / "output"
        inp.mkdir(parents=True)
        case = {
            "case_id": f"example-local-{name}",
            "output_contract": {"task_output": None},
            "manuscript_path": "abstract.md",
        }
        (inp / "case.json").write_text(json.dumps(case, ensure_ascii=False, indent=2), encoding="utf-8")
        (inp / "task.md").write_text(
            "# 示例任务（非正式）\n\n请润色 `abstract.md` 中的英文摘要，保持原意，并给出修改清单。\n",
            encoding="utf-8",
        )
        shutil.copy2(SKILL_ROOT / "examples/sample_abstract_en.md", inp / "abstract.md")
        shutil.copy2(SKILL_ROOT / "examples/sample_glossary.json", inp / "sample_glossary.json")
        run_pipeline.prepare(SKILL_ROOT, inp, work, out)
        check((work / "manuscript.original.md").is_file(), "prepare did not write original manuscript")
        check((out / "result.json").is_file(), "prepare should write early result.json")
        early = json.loads((out / "result.json").read_text(encoding="utf-8"))
        check(early.get("case_id") == f"example-local-{name}", early)
        check(early.get("status") in {"partial", "failed"}, f"prepare should not claim success: {early.get('status')}")
        shutil.copy2(revised_src, work / "manuscript.revised.md")
        if name == "good":
            shutil.copy2(SKILL_ROOT / "examples/change_annotations.sample.json", work / "change_annotations.json")
        draft = run_pipeline.finalize(SKILL_ROOT, inp, work, out, str(work / "manuscript.revised.md"), True)
        result = json.loads((out / "result.json").read_text(encoding="utf-8"))
        check(result.get("case_id") == f"example-local-{name}", result)
        check("task_output" in result, f"official field missing: {result.keys()}")
        check((out / "changelog.md").is_file() and (out / "metrics.json").is_file(), "finalize outputs missing")
        check((out / "manuscript.polished.md").read_text(encoding="utf-8").strip() == revised_src.read_text(encoding="utf-8").strip(), "polished output does not match revised source")
        if expect_success:
            check(result["status"] == "success", f"good polish expected success, got {result['status']} limits={result.get('limits')} flags=\n{(out / 'review_flags.md').read_text(encoding='utf-8')}")
            check(result["self_check"]["guards_error_free"], result["self_check"])
            check(result["self_check"]["changelog_complete"], result["self_check"])
        else:
            check(result["status"] != "success", f"naive rewrite must not be success: {result}")
            check(not result["self_check"]["guards_error_free"], result["self_check"])
        return result

    run_one("good", SKILL_ROOT / "examples/sample_abstract_en.good.md", True)
    run_one("naive", SKILL_ROOT / "examples/sample_abstract_en.naive.md", False)


def test_missing_manuscript(tmp: Path) -> None:
    root = tmp / "empty"
    inp, work, out = root / "input", root / "work", root / "output"
    inp.mkdir(parents=True)
    (inp / "case.json").write_text(json.dumps({"case_id": "example-local-empty", "output_contract": {"x": 1}}), encoding="utf-8")
    (inp / "task.md").write_text("请润色稿件。本示例故意不提供稿件。\n", encoding="utf-8")
    run_pipeline.prepare(SKILL_ROOT, inp, work, out)
    early = json.loads((out / "result.json").read_text(encoding="utf-8"))
    check(early.get("case_id") == "example-local-empty", early)
    check(early.get("status") in {"partial", "failed"}, early)
    check(early.get("case_id") != "", "case_id should still be copied")
    # finalize without revised
    draft = run_pipeline.finalize(SKILL_ROOT, inp, work, out, "", True)
    result = json.loads((out / "result.json").read_text(encoding="utf-8"))
    check(result["status"] in {"partial", "failed"}, result)
    check(result["status"] != "success", result)
    check(result.get("limits"), "limits must explain the failure")


def test_encoding_roundtrip(tmp: Path) -> None:
    raw = "产物收率大约为3.0%。这不是正式案例。".encode("gb18030")
    path = tmp / "gb.txt"
    path.write_bytes(raw)
    text, meta = text_io.read_text_file(path)
    check("大约" in text and "3.0%" in text, meta)
    check(meta.get("encoding") in {"gb18030", "utf-8", "utf-8-sig"} or "3.0%" in text, meta)


def test_translation_mode_class_bags() -> None:
    en = "These results suggest that the catalyst may enhance conversion to 42.5% [12]."
    zh = "这些结果提示该催化剂可能将转化率提高至42.5%[12]。"
    report = guards.compare_extracts(guards.extract_all(en), guards.extract_all(zh), translation_mode=True)
    errors = [i for i in report["issues"] if i.get("severity") == "error"]
    check(not errors, f"aligned translation should keep hedge classes and numbers: {report}")
    bad = "这些结果证明该催化剂将转化率提高至43%[12]。"
    report2 = guards.compare_extracts(guards.extract_all(en), guards.extract_all(bad), translation_mode=True)
    kinds = {i["kind"] for i in report2["issues"] if i.get("severity") == "error"}
    check("hedge_class_shift" in kinds, report2)
    check("number_missing" in kinds, report2)


def main() -> int:
    tests = [
        test_good_english_polish,
        test_naive_rewrite_caught,
        test_chinese_terms_and_guards,
        test_changelog_and_annotations,
        test_write_result_contract,
        test_translation_mode_class_bags,
    ]
    tmp = Path(tempfile.mkdtemp(prefix="polish-selfcheck-"))
    try:
        tests.append(lambda: test_encoding_roundtrip(tmp))
        tests.append(lambda: test_pipeline_good_and_naive(tmp))
        tests.append(lambda: test_missing_manuscript(tmp))
        failed = 0
        for fn in tests:
            name = getattr(fn, "__name__", fn.__class__.__name__)
            if name == "<lambda>":
                name = fn.__code__.co_names[-1] if fn.__code__.co_names else "lambda"
            try:
                fn()
                print(f"PASS  {name}")
            except Exception as exc:  # noqa: BLE001 — self-check must report any failure
                failed += 1
                print(f"FAIL  {name}: {exc}")
                traceback.print_exc()
        print(f"\n{len(tests) - failed}/{len(tests)} checks passed")
        print("This self-check uses packaged example data only; it is not an official score.")
        return 1 if failed else 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
