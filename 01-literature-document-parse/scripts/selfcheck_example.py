#!/usr/bin/env python3
"""Local self-check on unofficial example data only.

This is not an official score and does not use hidden contest cases.
"""
from __future__ import annotations

import shutil
import sys
import tempfile
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
SKILL_ROOT = SCRIPT_DIR.parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from common import load_json  # noqa: E402
from make_sample_pdf import write_sample_pdf  # noqa: E402
from layout import layout_from_span_pages  # noqa: E402


def fail(msg: str) -> None:
    print("SELFCHECK FAIL:", msg, file=sys.stderr)
    raise SystemExit(1)


def check_pipeline() -> None:
    examples = SKILL_ROOT / "examples"
    with tempfile.TemporaryDirectory(prefix="docparse-selfcheck-") as tmp:
        tmp_path = Path(tmp)
        input_dir = tmp_path / "input"
        work_dir = tmp_path / "work"
        output_dir = tmp_path / "output"
        input_dir.mkdir()
        shutil.copy(examples / "sample_case.json", input_dir / "case.json")
        shutil.copy(examples / "sample_task.md", input_dir / "task.md")
        write_sample_pdf(input_dir / "sample_two_column.pdf")

        import run_pipeline
        sys.argv = [
            "run_pipeline.py",
            "--input-dir", str(input_dir),
            "--work-dir", str(work_dir),
            "--output-dir", str(output_dir),
        ]
        rc = run_pipeline.main()
        if rc != 0:
            fail(f"run_pipeline exited {rc}")

        result = load_json(output_dir / "result.json")
        if result.get("case_id") != "example-not-official":
            fail(f"case_id was not copied from the example case: {result.get('case_id')!r}")
        if result.get("official_placeholder") != "keep-me":
            fail("official output_contract field official_placeholder was not preserved")
        if result.get("status") not in {"success", "partial"}:
            fail(f"unexpected status {result.get('status')} limits={result.get('limits')!r}")

        text = (output_dir / "reading_order.md").read_text(encoding="utf-8")
        joined = text
        def pos(tok: str) -> int:
            return joined.find(tok)
        required = [
            "LEFT-UNIQUE-TOKEN",
            "RIGHT-UNIQUE-TOKEN",
            "PAGE-TWO-LEFT-TOKEN",
            "1. Introduction",
            "2. Methods",
            "3. Results",
            "4. Conclusion",
            "5. Discussion",
            "References",
            "91.3%",
            "n = 12",
        ]
        for tok in required:
            if tok not in joined:
                fail(f"missing expected token in reading order: {tok}")
        if not (
            pos("1. Introduction") < pos("2. Methods") < pos("3. Results") < pos("4. Conclusion")
            and pos("LEFT-UNIQUE-TOKEN") < pos("RIGHT-UNIQUE-TOKEN")
            and pos("2. Methods") < pos("RIGHT-UNIQUE-TOKEN")
            and pos("4. Conclusion") < pos("Figure 1")
            and pos("5. Discussion") < pos("References")
            and pos("PAGE-TWO-LEFT-TOKEN") < pos("References")
        ):
            fail("reading order mixed columns or moved the caption too early")
        if "Journal of Sample Studies" in joined.split("阅读顺序正文")[-1].split("## 章节结构")[0] and "已剥离" not in joined:
            # header must not appear in the body section; it may be listed under stripped headers
            body = joined.split("阅读顺序正文")[-1].split("## 章节结构")[0]
            if "Journal of Sample Studies" in body or "Page 1 of 2" in body:
                fail("header/footer leaked into the reading-order body")
        body = joined.split("阅读顺序正文")[-1].split("## 章节结构")[0] if "阅读顺序正文" in joined else joined
        if "Journal of Sample Studies" in body or "Page 1 of 2" in body or "Page 2 of 2" in body:
            fail("header/footer leaked into the reading-order body")

        sections = load_json(output_dir / "sections.json")
        titles = [s.get("title") for s in sections]
        for needed in ("1. Introduction", "2. Methods", "3. Results", "4. Conclusion", "5. Discussion", "References"):
            if needed not in titles:
                fail(f"missing section title {needed}: {titles}")

        blocks = load_json(output_dir / "blocks.json")
        if not blocks or not all(b.get("source", {}).get("page") and b.get("bbox") for b in blocks):
            fail("blocks lack page/bbox provenance")

        structure = load_json(output_dir / "structure.json")
        cov = structure.get("coverage") or {}
        for key in ("title", "authors", "affiliations", "abstract", "section_hierarchy",
                    "figures_and_captions", "tables", "formula_numbers", "references",
                    "headers_footers", "footnotes"):
            if not str(cov.get(key) or "").startswith("present"):
                fail(f"example structure coverage missing {key}: {cov}")
        meta = structure.get("metadata") or {}
        if "Two-Column Layout Test Paper" not in ((meta.get("title") or {}).get("text") or ""):
            fail(f"title not catalogued: {meta.get('title')}")
        author_text = " ".join(a.get("text") or "" for a in meta.get("authors") or [])
        if "Alice Example" not in author_text:
            fail(f"authors not catalogued: {meta.get('authors')}")
        caps = [c.get("text") or "" for c in structure.get("captions") or []]
        if not any("Figure 1" in c for c in caps):
            fail(f"figure caption missing: {caps}")
        if not any("Table 1" in c for c in caps):
            fail(f"table caption missing: {caps}")
        if not (structure.get("tables") or []):
            fail("structured table catalog is empty")
        formulas = structure.get("formulas") or []
        if not any("(1)" in (f.get("text") or "") or f.get("formula_number") == "1" for f in formulas):
            fail(f"numbered formula (1) not catalogued: {formulas}")
        if not (structure.get("footnotes") or []):
            fail("footnote not catalogued")
        if not (structure.get("references") or []):
            fail("references not catalogued")
        if not (output_dir / "structure.md").is_file():
            fail("structure.md was not written")

        headers = load_json(output_dir / "headers_footers.json")
        roles = {(h.get("role"), "Journal" in (h.get("text") or "") or "Page" in (h.get("text") or "")) for h in headers}
        if len(headers) < 4:
            fail(f"expected repeating header/footer lines to be stripped, got {headers}")

        qa = load_json(output_dir / "qa.json")
        if len(qa) < 2:
            fail("expected two example questions")
        # first question should recover 91.3% from Results, not invent a number
        q1 = qa[0]
        if "91.3%" not in (q1.get("answer") or ""):
            fail(f"answerable question did not recover 91.3% from the parsed text: {q1}")
        q2 = qa[1]
        if q2.get("status") != "insufficient_evidence":
            fail(f"unanswerable question must not be fabricated: {q2}")
        if any(tok in (q2.get("answer") or "") for tok in ("91.3%", "n = 12")) and "证据不足" not in (q2.get("answer") or ""):
            fail(f"unanswerable question appears to have been filled with unrelated numbers: {q2}")

        print("pipeline example: OK")


def check_empty() -> None:
    with tempfile.TemporaryDirectory(prefix="docparse-empty-") as tmp:
        tmp_path = Path(tmp)
        input_dir = tmp_path / "input"
        work_dir = tmp_path / "work"
        output_dir = tmp_path / "output"
        input_dir.mkdir()
        (input_dir / "case.json").write_text(
            '{"case_id": "example-empty-not-official", "output_contract": {"official_placeholder": "keep-me"}}\n',
            encoding="utf-8",
        )
        (input_dir / "task.md").write_text("# empty example\nParse whatever document is attached. This is unofficial.\n", encoding="utf-8")
        import run_pipeline
        sys.argv = [
            "run_pipeline.py",
            "--input-dir", str(input_dir),
            "--work-dir", str(work_dir),
            "--output-dir", str(output_dir),
        ]
        run_pipeline.main()
        result = load_json(output_dir / "result.json")
        if result.get("case_id") != "example-empty-not-official":
            fail(f"empty case_id not preserved: {result.get('case_id')!r}")
        if result.get("official_placeholder") != "keep-me":
            fail("official field lost on empty input")
        if result.get("status") != "failed":
            fail(f"empty input should fail honestly, got {result.get('status')}")
        if not (result.get("limits") or "").strip():
            fail("failed status must record limits")
        print("empty input example: OK")


def check_span_fixture() -> None:
    fixture = load_json(SKILL_ROOT / "examples" / "sample_spans.json")
    pages = fixture.get("pages") or []
    layout = layout_from_span_pages(pages, resource_dir=SKILL_ROOT / "resources")
    text = " ".join(b["text"] for b in layout.get("blocks") or [])
    if "LEFT-FIXTURE" not in text or "RIGHT-FIXTURE" not in text:
        fail("fixture tokens missing")
    if text.find("LEFT-FIXTURE") > text.find("RIGHT-FIXTURE"):
        fail("fixture reading order mixed columns")
    if any(h.get("text") == "Running Header" for h in layout.get("headers_footers") or []) is False:
        # header should be stripped
        if "Running Header" in text:
            fail("fixture header leaked into body")
        fail("fixture header was not recorded as stripped")
    if "Running Header" in text or "Page X" in text:
        fail("fixture header/footer leaked into body")
    print("span fixture: OK")


def main() -> int:
    check_span_fixture()
    check_pipeline()
    check_empty()
    print("SELFCHECK PASS (unofficial example data only; not an official score)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
