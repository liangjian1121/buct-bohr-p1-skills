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


def check_happy_path(failures: list[str]) -> None:
    with tempfile.TemporaryDirectory(prefix="notes-selfcheck-") as tmp:
        root = Path(tmp)
        input_dir = root / "input"
        work_dir = root / "work"
        output_dir = root / "output"
        input_dir.mkdir()
        shutil.copyfile(EXAMPLES / "sample_case.json", input_dir / "case.json")
        shutil.copyfile(EXAMPLES / "sample_task.md", input_dir / "task.md")
        shutil.copyfile(EXAMPLES / "sample_paper.md", input_dir / "sample_paper.md")
        code = run_pipeline(input_dir, work_dir, output_dir)
        if code != 0:
            fail(f"pipeline exited {code} on the example paper", failures)

        result_path = output_dir / "result.json"
        notes_path = output_dir / "notes.md"
        card_path = output_dir / "paper_card.json"
        qa_path = output_dir / "qa.json"
        if not result_path.is_file():
            fail("result.json missing", failures)
            return
        result = json.loads(result_path.read_text(encoding="utf-8"))
        if result.get("case_id") != "example-not-official":
            fail(f"case_id was {result.get('case_id')!r}, expected example-not-official (must be copied, not invented)", failures)
        else:
            ok("case_id copied from the example case.json")
        if result.get("official_placeholder") != "keep-me":
            fail(
                f"official output_contract field official_placeholder was dropped or changed: {result.get('official_placeholder')!r}",
                failures,
            )
        else:
            ok("official_placeholder preserved from output_contract")
        if not notes_path.is_file():
            fail("notes.md missing", failures)
        else:
            text = notes_path.read_text(encoding="utf-8")
            for heading in ("Introduction", "Materials and Methods", "Results", "Discussion", "Conclusions"):
                if heading not in text:
                    fail(f"notes.md does not keep paper heading {heading!r}", failures)
            if "287" not in text:
                fail("notes.md does not retain the example capacity 287 mAh g-1", failures)
            if "通篇摘要" in text and "Introduction" not in text:
                fail("notes look like a generic summary without section alignment", failures)
            ok("notes.md keeps the example paper's section titles and the 287 value")
            # Uncertainty must not be turned into a fabricated pouch-cell result.
            lowered = text.lower()
            if "pouch" in lowered and not any(
                marker in text for marker in ("未报告", "不足", "missing", "not report", "not investigated", "证据不足", "未考察")
            ):
                # still ok if it quotes the limitation sentence
                if "pouch cells" in lowered and "were not investigated" in lowered:
                    ok("pouch-cell limitation is quoted from the paper")
                else:
                    fail("pouch-cell mention may have been written as a fact without the paper's caveat", failures)
            if "source:" not in text and "page=" not in text:
                fail("notes.md has no source anchors", failures)
            else:
                ok("notes.md contains source anchors")

        if not card_path.is_file():
            fail("paper_card.json missing", failures)
        else:
            card = json.loads(card_path.read_text(encoding="utf-8"))
            fields = {f.get("field"): f for f in card.get("fields") or []}
            for key in ("research_question", "methods", "main_findings", "limitations"):
                f = fields.get(key) or {}
                if f.get("confidence") == "missing" or not (f.get("value") or f.get("anchors")):
                    fail(f"example card field {key} is missing though the sample paper states it", failures)
                elif not f.get("anchors"):
                    fail(f"example card field {key} has no anchors", failures)
                else:
                    ok(f"card field {key} is filled with anchors")
            lim = (fields.get("limitations") or {}).get("value") or ""
            if "25" not in lim and "coin" not in lim.lower() and "n = 3" not in lim and "n=3" not in lim:
                # The paper states 25 °C / coin cell / n=3 as limits; at least one should appear
                if "limitation" not in lim.lower() and "局限" not in lim and "not investigated" not in lim.lower():
                    fail("limitations field does not keep the example paper's conditions or caveats", failures)
                else:
                    ok("limitations field captured a caveat")
            else:
                ok("limitations field retains a stated test-condition caveat")

        if not qa_path.is_file():
            fail("qa.json missing", failures)
        else:
            qa = json.loads(qa_path.read_text(encoding="utf-8"))
            if len(qa) < 2:
                fail(f"expected two example questions, got {len(qa)}", failures)
            else:
                first = qa[0]
                blob = json.dumps(first, ensure_ascii=False)
                if "287" not in blob:
                    fail("first example question was not tied to 287 mAh g-1", failures)
                else:
                    ok("answerable example question recovered 287")
                second = qa[1]
                blob = json.dumps(second, ensure_ascii=False).lower()
                conf = (second.get("confidence") or "") + " " + (second.get("status") or "") + " " + (second.get("answer") or "") + " " + (second.get("note") or "")
                if second.get("status") in {"insufficient_evidence", "not_reported"} or "missing" in (second.get("confidence") or "") or "not investigated" in blob or "not reported" in blob or "未" in conf:
                    ok("unreported pouch-cell question was not turned into a fabricated result")
                elif "287" in json.dumps(second, ensure_ascii=False) and "pouch" in json.dumps(second, ensure_ascii=False).lower():
                    fail("pouch-cell question appears to have been answered with the coin-cell capacity", failures)
                else:
                    # If it quoted the limitation, that is acceptable.
                    if "pouch" in json.dumps(second, ensure_ascii=False).lower():
                        ok("pouch-cell question cited the paper's own 'not investigated' statement")
                    else:
                        fail(f"pouch-cell question handling is unclear: {second}", failures)

        if result.get("status") not in {"success", "partial"}:
            fail(f"example run status should be success or partial, got {result.get('status')!r}", failures)
        else:
            ok(f"status={result.get('status')}")

        # Coverage of the six required elements, method conditions, anchors, unread captions.
        notes_text = notes_path.read_text(encoding="utf-8") if notes_path.is_file() else ""
        for label in ("研究问题", "数据", "方法", "结果", "结论", "限制"):
            if label not in notes_text:
                fail(f"notes.md coverage checklist is missing {label}", failures)
        if "方法条件台账" not in notes_text:
            fail("notes.md is missing the method-condition ledger", failures)
        else:
            ok("notes.md has a coverage checklist and a condition ledger")
        cond_path = output_dir / "conditions.json"
        conds = []
        if cond_path.is_file():
            conds = json.loads(cond_path.read_text(encoding="utf-8"))
        blob = json.dumps(conds, ensure_ascii=False) + " " + notes_text
        for token in ("25", "0.05 M", "n = 3", "0.5 A g-1", "CR2032"):
            if token.replace(" ", "") not in blob.replace(" ", "") and token not in blob:
                fail(f"example conditions/notes do not retain {token!r}", failures)
            else:
                ok(f"retained condition token {token}")
        # Figure/table mentions must be recorded as present, not turned into invented values.
        if "Figure 1" not in notes_text and "figure 1" not in notes_text.lower() and "fig=1" not in notes_text.lower():
            fail("example notes do not keep a Figure 1 mention", failures)
        else:
            ok("figure/table mention retained")
        card_fields = {f.get("field"): f for f in (json.loads(card_path.read_text(encoding="utf-8")).get("fields") or [])} if card_path.is_file() else {}
        for key in ("data", "conclusions"):
            f = card_fields.get(key) or {}
            if f.get("confidence") == "missing" or not (f.get("value") or f.get("anchors")):
                fail(f"example card field {key} is missing though the sample paper states it", failures)
            elif not f.get("anchors"):
                fail(f"example card field {key} has no anchors", failures)
            else:
                ok(f"card field {key} is filled with anchors")
        ver = result.get("self_check", {}).get("verification") or {}
        if not ver:
            vpath = output_dir / "verification.json"
            if vpath.is_file():
                ver = json.loads(vpath.read_text(encoding="utf-8"))
        if ver.get("broken_anchors"):
            fail(f"verification reported broken anchors: {ver.get('problems')}", failures)
        elif ver.get("checked_anchors", 0) < 1:
            fail("verification did not check any anchors", failures)
        else:
            ok(f"anchors resolved ({ver.get('checked_anchors')} checked)")
        if ver.get("number_mismatches"):
            fail(f"card numbers missing from evidence: {ver.get('number_mismatches')}", failures)
        else:
            ok("card numbers appear in evidence spans")
        if ver.get("section_order_ok") is False:
            fail(f"section notes do not follow the paper order: {ver.get('problems')}", failures)
        else:
            ok("section notes follow the paper's own order")
        index = {}
        for cand in (output_dir / "search_index.json", work_dir / "search_index.json"):
            if cand.is_file():
                index = json.loads(cand.read_text(encoding="utf-8"))
                break
        if int(index.get("entry_count") or 0) < 5:
            fail(f"search_index is too thin: {index.get('entry_count')}", failures)
        else:
            ok(f"search index has {index.get('entry_count')} entries")
        # Retrieval should resolve a known sample value back to an anchor.
        import index_notes
        hits = index_notes.search(index.get("entries") or [], "287")
        if not hits:
            fail("search_index did not retrieve the sample capacity 287", failures)
        elif not (hits[0].get("anchors") or hits[0].get("text")):
            fail(f"search hit lacks reusable payload: {hits[0]}", failures)
        else:
            ok("notes index can retrieve a sample value with its anchors")


def check_empty_case(failures: list[str]) -> None:
    with tempfile.TemporaryDirectory(prefix="notes-empty-") as tmp:
        root = Path(tmp)
        input_dir = root / "input"
        work_dir = root / "work"
        output_dir = root / "output"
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
        result = json.loads(result_path.read_text(encoding="utf-8"))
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


def check_conflict_case(failures: list[str]) -> None:
    with tempfile.TemporaryDirectory(prefix="notes-conflict-") as tmp:
        root = Path(tmp)
        input_dir = root / "input"
        work_dir = root / "work"
        output_dir = root / "output"
        input_dir.mkdir()
        shutil.copyfile(EXAMPLES / "sample_conflict_case.json", input_dir / "case.json")
        shutil.copyfile(EXAMPLES / "sample_conflict_task.md", input_dir / "task.md")
        shutil.copyfile(EXAMPLES / "sample_conflict.md", input_dir / "sample_conflict.md")
        code = run_pipeline(input_dir, work_dir, output_dir)
        if code != 0:
            fail(f"conflict example pipeline exited {code}", failures)
        result = json.loads((output_dir / "result.json").read_text(encoding="utf-8"))
        if result.get("case_id") != "example-conflict-not-official":
            fail(f"conflict case_id was {result.get('case_id')!r}", failures)
        else:
            ok("conflict example case_id copied")
        if result.get("official_placeholder") != "keep-conflict":
            fail("conflict example dropped official_placeholder", failures)
        else:
            ok("conflict example official field preserved")
        card = json.loads((output_dir / "paper_card.json").read_text(encoding="utf-8")) if (output_dir / "paper_card.json").is_file() else {}
        notes = (output_dir / "notes.md").read_text(encoding="utf-8") if (output_dir / "notes.md").is_file() else ""
        gaps = json.loads((output_dir / "gaps.json").read_text(encoding="utf-8")) if (output_dir / "gaps.json").is_file() else []
        blob = json.dumps(card, ensure_ascii=False) + json.dumps(gaps, ensure_ascii=False) + notes + json.dumps(result, ensure_ascii=False)
        if "310" not in blob or "265" not in blob:
            fail("conflict example lost one of the two capacity values 310 / 265", failures)
        else:
            ok("conflict example retained both 310 and 265")
        if "conflict" not in blob.lower():
            fail("conflict example did not flag an unexplained numeric conflict", failures)
        else:
            ok("conflict example marked the unexplained capacity clash")


def check_two_column_case(failures: list[str]) -> None:
    with tempfile.TemporaryDirectory(prefix="notes-twocol-") as tmp:
        root = Path(tmp)
        input_dir = root / "input"
        work_dir = root / "work"
        output_dir = root / "output"
        input_dir.mkdir()
        shutil.copyfile(EXAMPLES / "sample_two_column_case.json", input_dir / "case.json")
        shutil.copyfile(EXAMPLES / "sample_two_column_task.md", input_dir / "task.md")
        shutil.copyfile(EXAMPLES / "sample_two_column.txt", input_dir / "sample_two_column.txt")
        code = run_pipeline(input_dir, work_dir, output_dir)
        if code != 0:
            fail(f"two-column example pipeline exited {code}", failures)
        result = json.loads((output_dir / "result.json").read_text(encoding="utf-8"))
        if result.get("case_id") != "example-twocolumn-not-official":
            fail(f"two-column case_id was {result.get('case_id')!r}", failures)
        else:
            ok("two-column example case_id copied")
        if result.get("official_placeholder") != "keep-columns":
            fail("two-column example dropped official_placeholder", failures)
        else:
            ok("two-column official field preserved")
        notes = (output_dir / "notes.md").read_text(encoding="utf-8") if (output_dir / "notes.md").is_file() else ""
        import re as _re
        compact = _re.sub(r"\s+", " ", notes)
        left_pos = compact.lower().find("research question")
        right_pos = compact.find("91.3")
        if left_pos < 0 or right_pos < 0:
            fail("two-column notes lost the left-column question or the 91.3% figure", failures)
        elif left_pos > right_pos:
            fail("two-column notes still place the right-column 91.3% figure before the left-column research question", failures)
        else:
            ok("two-column notes keep left-column text before 91.3%")
        if "Journal of Example Studies" in notes:
            fail("two-column notes kept the running header as body text", failures)
        else:
            ok("two-column running header was not kept as a section")
        for heading in ("2. Methods", "3. Results", "4. Limitations"):
            if heading not in notes:
                fail(f"two-column notes lost source heading {heading!r}", failures)
        else:
            ok("two-column notes keep Methods / Results / Limitations headings")



def main() -> int:
    parser = argparse.ArgumentParser(description="Self-check the bundled example (not an official case)")
    parser.parse_args()
    if not (EXAMPLES / "sample_paper.md").is_file():
        print("examples/sample_paper.md is missing", file=sys.stderr)
        return 2
    failures: list[str] = []
    check_happy_path(failures)
    check_empty_case(failures)
    check_conflict_case(failures)
    check_two_column_case(failures)
    if failures:
        print(f"\n{len(failures)} self-check failure(s). This is not an official score.")
        return 1
    print("\nAll local example self-checks passed. This is not an official contest score.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
