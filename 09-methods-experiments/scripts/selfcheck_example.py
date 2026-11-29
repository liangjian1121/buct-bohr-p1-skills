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
from common import extract_case_id, load_json, merge_result, write_text  # noqa: E402
import run_pipeline  # noqa: E402
import write_result as write_result_mod  # noqa: E402  # register as importable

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
        "sample_config.yaml": "sample_config.yaml",
        "sample_train.log": "sample_train.log",
        "sample_notes.md": "sample_notes.md",
        "sample_requirements.txt": "sample_requirements.txt",
    }
    for src_name, dest_name in mapping.items():
        src = EXAMPLES / src_name
        check(src.is_file(), f"missing example file: {src_name}")
        shutil.copy2(src, dest / dest_name)


def test_case_id_and_contract() -> None:
    case = {
        "case_id": "example-local-methods-001",
        "output_contract": {"official_field": None, "methods_chapter": ""},
    }
    draft = {"status": "partial", "limits": "unit test", "methods_chapter": "methods_chapter.md"}
    result, warnings = merge_result(case, draft)
    check(result["case_id"] == "example-local-methods-001", f"case_id not copied: {result.get('case_id')}")
    check("official_field" in result, result)
    check(result["methods_chapter"] == "methods_chapter.md", result)
    check(result["status"] == "partial", result)

    result2, warnings2 = merge_result({"output_contract": {"x": 1}}, {"status": "partial", "limits": "no id"})
    check(result2["case_id"] == "", f"invented case_id: {result2['case_id']!r}")
    check(any("case_id" in w for w in warnings2), warnings2)
    check("x" in result2, result2)
    print("ok: case_id copy / no invention, output_contract preserved")


def test_pipeline_good_and_bad() -> None:
    with tempfile.TemporaryDirectory(prefix="methods-selfcheck-") as tmp:
        tmp_path = Path(tmp)
        inp = tmp_path / "input"
        work = tmp_path / "work"
        out = tmp_path / "output"
        copy_example(inp)

        run_pipeline.stage_prepare(inp, work, out)
        check((out / "result.json").is_file(), "prepare should write early result.json")
        early = load_json(out / "result.json")
        check(early.get("case_id") == "example-local-methods-001", early)
        check(early.get("status") in {"partial", "failed"}, early)
        check("official_field" in early, f"official contract field dropped: {early.keys()}")

        payload = run_pipeline.stage_extract(inp, work, out)
        check(payload["n_items"] >= 8, f"too few extracted items: {payload['n_items']}")
        items = {it["name"]: it for it in payload["items"]}
        values = {(it["name"], str(it["value"])) for it in payload["items"]}
        # Key facts from the sample config / log / notes
        joined_values = " | ".join(it["value"] for it in payload["items"])
        joined_names = " | ".join(it["name"] for it in payload["items"])
        check("42" in joined_values, f"seed 42 not extracted: {joined_values}")
        check("0.001" in joined_values or "0.0005" in joined_values, f"learning rate not extracted: {joined_values}")
        check("ToyReviews" in joined_values or "toy_reviews" in joined_values.lower() or "ToyReviews" in joined_names, joined_values + " :: " + joined_names)
        check(payload["n_conflicts"] >= 1, f"expected the planted lr conflict, got {payload['n_conflicts']}: {payload['conflicts']}")
        check((out / "methods_chapter.scaffold.md").is_file(), "scaffold missing")
        scaffold = (out / "methods_chapter.scaffold.md").read_text(encoding="utf-8")
        check("[GAP]" in scaffold or "[CONFLICT]" in scaffold, "scaffold should keep gap/conflict markers")
        check("0.01" not in scaffold, "scaffold must not invent the bad-draft learning rate 0.01")

        # Bad draft: invents 0.01 and 20 epochs, hides the conflict
        bad = tmp_path / "work" / "methods_chapter.md"
        write_text(
            bad,
            (
                "# 方法与实验（故意错误的示例草稿，不是正式答案）\n\n"
                "我们使用学习率 0.01 训练了 20 个 epoch。\n"
                "数据集划分与其它设置略。\n"
            ),
        )
        bad_out = tmp_path / "output-bad"
        shutil.copytree(out, bad_out)
        bad_work = tmp_path / "work-bad"
        shutil.copytree(work, bad_work)
        write_text(bad_work / "methods_chapter.md", bad.read_text(encoding="utf-8"))
        fin_bad = run_pipeline.stage_finalize(inp, bad_work, bad_out, str(bad_work / "methods_chapter.md"), allow_scaffold=False)
        bad_result = load_json(bad_out / "result.json")
        check(bad_result.get("case_id") == "example-local-methods-001", bad_result)
        check(bad_result.get("status") in {"partial", "failed"}, f"invented numbers must not yield success: {bad_result.get('status')}")
        align_bad = load_json(bad_out / "alignment_report.json")
        unsourced = " ".join(u["token"] for u in align_bad.get("unsourced_high") or [])
        check("0.01" in unsourced or "20" in unsourced, f"bad numbers not flagged: {align_bad.get('unsourced_high')}")

        # Good draft: only uses inventory facts and keeps the conflict marker
        good_text = (EXAMPLES / "sample_good_chapter.md").read_text(encoding="utf-8")
        check("0.01" not in good_text, "sample_good_chapter.md should not contain the invented 0.01")
        good_work = tmp_path / "work-good"
        shutil.copytree(work, good_work)
        good_out = tmp_path / "output-good"
        shutil.copytree(out, good_out)
        write_text(good_work / "methods_chapter.md", good_text)
        fin_good = run_pipeline.stage_finalize(inp, good_work, good_out, str(good_work / "methods_chapter.md"), allow_scaffold=False)
        good_result = load_json(good_out / "result.json")
        check(good_result.get("case_id") == "example-local-methods-001", good_result)
        check("official_field" in good_result, good_result)
        align_good = load_json(good_out / "alignment_report.json")
        unsourced_tokens = [u["token"] for u in align_good.get("unsourced_high") or []]
        check(unsourced_tokens == [], f"good draft still has unsourced high-priority numbers: {align_good.get('unsourced_high')}")
        check(align_good.get("n_unresolved_conflicts", 1) == 0, f"conflict not marked in good draft: {align_good}")
        check(good_result.get("status") in {"success", "partial"}, good_result)
        check((good_out / "methods_chapter.md").is_file(), "editable chapter missing")
        check((good_out / "changelog.md").is_file(), "changelog missing")
        check((good_out / "source_map.md").is_file(), "source map missing")
        print("ok: pipeline flags invented numbers and accepts a sourced draft")
        print(f"   extract items={payload['n_items']} conflicts={payload['n_conflicts']} gaps={payload['n_gaps']}")
        print(f"   good status={good_result.get('status')} unsourced_high={align_good.get('n_unsourced_high')} coverage_missing={align_good.get('n_coverage_missing')}")
        print(f"   bad status={bad_result.get('status')} unsourced={unsourced}")


def test_empty_case_id() -> None:
    with tempfile.TemporaryDirectory(prefix="methods-empty-") as tmp:
        tmp_path = Path(tmp)
        inp = tmp_path / "input"
        work = tmp_path / "work"
        out = tmp_path / "output"
        inp.mkdir()
        (inp / "case.json").write_text(
            json.dumps({"output_contract": {"official_field": None}}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        (inp / "task.md").write_text("EXAMPLE ONLY. Write nothing invented.\n", encoding="utf-8")
        run_pipeline.stage_prepare(inp, work, out)
        early = load_json(out / "result.json")
        check(early.get("case_id") == "", f"invented case_id on empty case: {early.get('case_id')!r}")
        check("official_field" in early, early)
        print("ok: empty case_id left empty")


def main() -> int:
    try:
        test_case_id_and_contract()
        test_empty_case_id()
        test_pipeline_good_and_bad()
    except CheckFailure as exc:
        print(f"SELFCHECK FAILED: {exc}", file=sys.stderr)
        return 1
    print("ALL SELFCHECK TESTS PASSED (example data only; not an official score)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
