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

from common import load_json, resolve_skill_root  # noqa: E402
from make_sample_pdf import write_sample_pdf  # noqa: E402
from layout import layout_from_span_pages  # noqa: E402


def fail(msg: str) -> None:
    print("SELFCHECK FAIL:", msg, file=sys.stderr)
    raise SystemExit(1)


def run_pipeline_on(input_dir: Path, work_dir: Path, output_dir: Path, skill_root: Path | None = None) -> int:
    import run_pipeline
    argv = [
        "run_pipeline.py",
        "--input-dir", str(input_dir),
        "--work-dir", str(work_dir),
        "--output-dir", str(output_dir),
    ]
    if skill_root is not None:
        argv.extend(["--skill-root", str(skill_root)])
    sys.argv = argv
    return run_pipeline.main()


def write_blank_pdf(path: Path) -> Path:
    """Unofficial fixture: a one-page PDF with no text operators (scan-like)."""
    # Minimal empty page, no fonts, no Tj operators.
    objects = []

    def add(obj: str | bytes) -> int:
        if isinstance(obj, str):
            obj = obj.encode("latin-1")
        objects.append(obj)
        return len(objects)

    add("<< /Type /Catalog /Pages 2 0 R >>")
    add("<< /Type /Pages /Kids [3 0 R] /Count 1 >>")
    add("<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R >>")
    stream = b"% no text layer\n"
    add(f"<< /Length {len(stream)} >>\nstream\n".encode("latin-1") + stream + b"endstream")
    out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = [0]
    for i, obj in enumerate(objects, 1):
        offsets.append(len(out))
        out.extend(f"{i} 0 obj\n".encode("ascii"))
        out.extend(obj)
        if not obj.endswith(b"\n"):
            out.extend(b"\n")
        out.extend(b"endobj\n")
    xref_pos = len(out)
    out.extend(f"xref\n0 {len(objects)+1}\n".encode("ascii"))
    out.extend(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        out.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    out.extend(
        f"trailer << /Size {len(objects)+1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("ascii")
    )
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(bytes(out))
    return path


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

        rc = run_pipeline_on(input_dir, work_dir, output_dir, SKILL_ROOT)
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
        body = joined.split("阅读顺序正文")[-1].split("## 章节结构")[0] if "阅读顺序正文" in joined else joined
        if "Journal of Sample Studies" in body or "Page 1 of 2" in body or "Page 2 of 2" in body:
            fail("header/footer leaked into the reading-order body")
        # Structure catalog must not drop unique tokens from the reading-order body.
        if "n = 12" not in body:
            fail("methods measurement was dropped from reading-order body")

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
        for key in (
            "title", "authors", "affiliations", "abstract", "section_hierarchy",
            "figures_and_captions", "tables", "formula_numbers", "references",
            "headers_footers", "footnotes",
        ):
            if not str(cov.get(key) or "").startswith("present"):
                fail(f"example structure coverage missing {key}: {cov}")
        meta = structure.get("metadata") or {}
        if "Two-Column Layout Test Paper" not in ((meta.get("title") or {}).get("text") or ""):
            fail(f"title not catalogued: {meta.get('title')}")
        author_text = " ".join(a.get("text") or "" for a in meta.get("authors") or [])
        if "Alice Example" not in author_text:
            fail(f"authors not catalogued: {meta.get('authors')}")
        aff_text = " ".join(a.get("text") or "" for a in meta.get("affiliations") or [])
        if "Example University" not in aff_text:
            fail(f"affiliations not catalogued: {meta.get('affiliations')}")
        caps = [c.get("text") or "" for c in structure.get("captions") or []]
        if not any("Figure 1" in c for c in caps):
            fail(f"figure caption missing: {caps}")
        if not any("Table 1" in c for c in caps):
            fail(f"table caption missing: {caps}")
        if not (structure.get("tables") or []):
            fail("structured table catalog is empty")
        table_rows = (structure.get("tables") or [{}])[0].get("rows") or []
        flat = " ".join(" ".join(r) for r in table_rows)
        if "91.3%" not in flat and "Held-out" not in flat:
            fail(f"table cells were not recovered: {table_rows}")
        formulas = structure.get("formulas") or []
        if not any("(1)" in (f.get("text") or "") or str(f.get("formula_number") or "") in {"1", "(1)"} for f in formulas):
            fail(f"numbered formula (1) not catalogued: {formulas}")
        # Prose with n = 12 must not be the only 'formula'
        if any("sample size is n = 12" in (f.get("text") or "") for f in formulas):
            fail(f"prose measurement was misclassified as a formula: {formulas}")
        if not (structure.get("footnotes") or []):
            fail("footnote not catalogued")
        if not (structure.get("references") or []):
            fail("references not catalogued")
        if not (output_dir / "structure.md").is_file():
            fail("structure.md was not written")
        ds = result.get("document_structure") or {}
        if "Two-Column Layout Test Paper" not in (ds.get("title") or ""):
            fail(f"result.json document_structure missing title: {ds}")

        headers = load_json(output_dir / "headers_footers.json")
        if len(headers) < 4:
            fail(f"expected repeating header/footer lines to be stripped, got {headers}")

        qa = load_json(output_dir / "qa.json")
        if len(qa) < 2:
            fail("expected two example questions")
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
        rc = run_pipeline_on(input_dir, work_dir, output_dir, SKILL_ROOT)
        if rc != 0:
            fail(f"empty input pipeline exited {rc}")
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


def check_malformed_case() -> None:
    with tempfile.TemporaryDirectory(prefix="docparse-badcase-") as tmp:
        tmp_path = Path(tmp)
        input_dir = tmp_path / "input"
        work_dir = tmp_path / "work"
        output_dir = tmp_path / "output"
        input_dir.mkdir()
        (input_dir / "case.json").write_text("{this is not json", encoding="utf-8")
        (input_dir / "task.md").write_text("# malformed unofficial case\n", encoding="utf-8")
        rc = run_pipeline_on(input_dir, work_dir, output_dir, SKILL_ROOT)
        if rc != 0:
            fail(f"malformed case.json must still exit 0 when result.json exists, got {rc}")
        if not (output_dir / "result.json").is_file():
            fail("malformed case.json left no result.json")
        result = load_json(output_dir / "result.json")
        if result.get("case_id"):
            fail(f"malformed case must not invent case_id: {result.get('case_id')!r}")
        if result.get("status") not in {"failed", "partial"}:
            fail(f"malformed case unexpected status {result.get('status')}")
        print("malformed case.json: OK")


def check_missing_pdf() -> None:
    with tempfile.TemporaryDirectory(prefix="docparse-missingpdf-") as tmp:
        tmp_path = Path(tmp)
        input_dir = tmp_path / "input"
        work_dir = tmp_path / "work"
        output_dir = tmp_path / "output"
        input_dir.mkdir()
        (input_dir / "case.json").write_text(
            '{"case_id": "example-missing-pdf-not-official", "paper": "does-not-exist.pdf",'
            ' "output_contract": {"official_placeholder": "keep-me"}}\n',
            encoding="utf-8",
        )
        (input_dir / "task.md").write_text("# missing pdf unofficial\n", encoding="utf-8")
        rc = run_pipeline_on(input_dir, work_dir, output_dir, SKILL_ROOT)
        if rc != 0:
            fail(f"missing pdf pipeline exited {rc}")
        result = load_json(output_dir / "result.json")
        if result.get("case_id") != "example-missing-pdf-not-official":
            fail(f"missing pdf case_id not preserved: {result.get('case_id')!r}")
        if result.get("official_placeholder") != "keep-me":
            fail("official field lost when the PDF is missing")
        if result.get("status") not in {"failed", "partial"}:
            fail(f"missing pdf should not be success, got {result.get('status')}")
        limits = (result.get("limits") or "") + " " + " ".join(str(x) for x in (result.get("gaps") or []))
        if "does-not-exist.pdf" not in limits and "没有可用" not in (result.get("limits") or "") and "源文件缺失" not in (result.get("limits") or ""):
            # Honest failure is enough; path mention is preferred.
            if not (result.get("limits") or "").strip():
                fail("missing pdf must record limits")
        print("missing pdf example: OK")


def check_scanned_like() -> None:
    with tempfile.TemporaryDirectory(prefix="docparse-scan-") as tmp:
        tmp_path = Path(tmp)
        input_dir = tmp_path / "input"
        work_dir = tmp_path / "work"
        output_dir = tmp_path / "output"
        input_dir.mkdir()
        (input_dir / "case.json").write_text(
            '{"case_id": "example-scan-not-official", "output_contract": {"official_placeholder": "keep-me"}}\n',
            encoding="utf-8",
        )
        (input_dir / "task.md").write_text("# scan-like unofficial example\n", encoding="utf-8")
        write_blank_pdf(input_dir / "scan_like.pdf")
        rc = run_pipeline_on(input_dir, work_dir, output_dir, SKILL_ROOT)
        if rc != 0:
            fail(f"scan-like pipeline exited {rc}")
        result = load_json(output_dir / "result.json")
        if result.get("case_id") != "example-scan-not-official":
            fail(f"scan-like case_id not preserved: {result.get('case_id')!r}")
        if result.get("official_placeholder") != "keep-me":
            fail("official field lost on scan-like input")
        if result.get("status") not in {"failed", "partial"}:
            fail(f"scan-like PDF with no text layer must not be success, got {result.get('status')} {result.get('limits')!r}")
        # Must not invent body text
        reading = (output_dir / "reading_order.md").read_text(encoding="utf-8") if (output_dir / "reading_order.md").is_file() else ""
        if "Alice Example" in reading or "LEFT-UNIQUE-TOKEN" in reading:
            fail("scan-like output appears to have invented text from the other fixture")
        print("scan-like empty text layer: OK")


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
        if "Running Header" in text:
            fail("fixture header leaked into body")
        fail("fixture header was not recorded as stripped")
    if "Running Header" in text or "Page X" in text:
        fail("fixture header/footer leaked into body")
    print("span fixture: OK")


def check_skill_root_preference() -> None:
    if Path("/app/submission/scripts/run_pipeline.py").is_file():
        if resolve_skill_root("") != Path("/app/submission").resolve():
            fail("should prefer /app/submission when it exists")
        print("resolve_skill_root prefers /app/submission")
    elif Path("/skills/weekly-skill/scripts/run_pipeline.py").is_file():
        if resolve_skill_root("") != Path("/skills/weekly-skill").resolve():
            fail("should use weekly-skill when /app/submission is absent")
        print("resolve_skill_root uses /skills/weekly-skill")
    else:
        resolved = resolve_skill_root("")
        if resolved != SKILL_ROOT.resolve():
            fail(f"resolve_skill_root returned {resolved}, expected {SKILL_ROOT.resolve()}")
        print("resolve_skill_root falls back to this package")


def main() -> int:
    check_skill_root_preference()
    check_span_fixture()
    check_pipeline()
    check_empty()
    check_malformed_case()
    check_missing_pdf()
    check_scanned_like()
    print("SELFCHECK PASS (unofficial example data only; not an official score)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
