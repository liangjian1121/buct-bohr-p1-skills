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


def main() -> int:
    parser = argparse.ArgumentParser(description="Self-check the bundled example (not an official case)")
    parser.parse_args()
    if not (EXAMPLES / "sample_paper.md").is_file():
        print("examples/sample_paper.md is missing", file=sys.stderr)
        return 2
    failures: list[str] = []
    check_happy_path(failures)
    check_empty_case(failures)
    if failures:
        print(f"\n{len(failures)} self-check failure(s). This is not an official score.")
        return 1
    print("\nAll local example self-checks passed. This is not an official contest score.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
