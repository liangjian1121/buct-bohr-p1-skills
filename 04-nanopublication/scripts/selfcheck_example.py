#!/usr/bin/env python3
"""Local self-check on the bundled unofficial example only.

Passing this script is not an official contest score.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

try:
    SCRIPT_DIR = Path(__file__).resolve().parent
except (NameError, TypeError, OSError):
    SCRIPT_DIR = Path.cwd()
SKILL_ROOT = SCRIPT_DIR.parent
EXAMPLES = SKILL_ROOT / "examples"

sys.path.insert(0, str(SCRIPT_DIR))
_COMMON_IMPORT_ERROR = None
try:
    from common import load_json  # noqa: E402
except Exception as _imp_exc:  # noqa: BLE001
    _COMMON_IMPORT_ERROR = _imp_exc


class Failure(Exception):
    pass


def run_pipeline(input_dir: Path, work_dir: Path, output_dir: Path, overrides: str = "") -> None:
    cmd = [
        sys.executable,
        str(SCRIPT_DIR / "run_pipeline.py"),
        "--input-dir", str(input_dir),
        "--work-dir", str(work_dir),
        "--output-dir", str(output_dir),
    ]
    if overrides:
        cmd.extend(["--overrides", overrides])
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise Failure(
            "pipeline failed:\nSTDOUT:\n" + proc.stdout[-4000:] + "\nSTDERR:\n" + proc.stderr[-4000:]
        )


def copy_example_input(dest: Path) -> None:
    dest.mkdir(parents=True, exist_ok=True)
    shutil.copy(EXAMPLES / "sample_case.json", dest / "case.json")
    shutil.copy(EXAMPLES / "sample_task.md", dest / "task.md")
    shutil.copy(EXAMPLES / "sample_paper.md", dest / "sample_paper.md")


def assert_true(cond: bool, msg: str) -> None:
    if not cond:
        raise Failure(msg)


def check_pipeline_on_example() -> list[str]:
    notes = []
    with tempfile.TemporaryDirectory(prefix="nano-selfcheck-") as tmp:
        root = Path(tmp)
        input_dir, work_dir, output_dir = root / "input", root / "work", root / "out"
        copy_example_input(input_dir)
        run_pipeline(input_dir, work_dir, output_dir)
        result = load_json(output_dir / "result.json")
        assert_true(result.get("case_id") == "example-not-official", f"case_id not copied: {result.get('case_id')!r}")
        assert_true(result.get("official_placeholder") == "keep-me", "official_placeholder was not preserved")
        assert_true(result.get("status") in {"success", "partial"}, f"unexpected status {result.get('status')!r}")
        source = load_json(output_dir / "source_metadata.json")
        assert_true("Inhibition of Enzyme Y by Compound X" in (source.get("title") or ""), "title not extracted")
        assert_true(any("Example" in a or "Demo" in a for a in (source.get("authors") or [])), "authors not extracted")
        assert_true(str(source.get("year")) == "2020", f"year not extracted: {source.get('year')!r}")
        assert_true((source.get("identifiers") or {}).get("doi") == "10.0000/example.not-official.2020", "doi not extracted")
        assertions = list((load_json(output_dir / "assertions.json") or {}).get("assertions") or [])
        assert_true(len(assertions) >= 8, f"too few automatic candidates: {len(assertions)}")
        paper = (EXAMPLES / "sample_paper.md").read_text(encoding="utf-8")
        from common import collapse_ws
        texts = " || ".join(a.get("text") or "" for a in assertions)
        assert_true("1 μM" in texts and "18%" in texts, "titration 1 μM / 18% claim was not split out")
        assert_true("10 μM" in texts and "42%" in texts, "titration 10 μM / 42% claim was not split out")
        assert_true("may be selective" in texts.lower() or "may be selective" in paper, "hedged selectivity wording missing in source or candidates")
        assert_true("not reported" in texts.lower(), "not-reported clause was not kept as a candidate")
        # Evidence must be an original excerpt; whitespace-normalized matches are allowed.
        collapsed_paper = collapse_ws(paper)
        headerish = 0
        for a in assertions:
            ev = a.get("evidence") or {}
            span = ev.get("span") or ""
            if span:
                ok = span in paper or collapse_ws(span) in collapsed_paper
                assert_true(ok, f"{a.get('id')} evidence span is not an original excerpt: {span!r}")
            low = (a.get("text") or "").lower()
            if low.startswith("title:") or low.startswith("authors:") or low.startswith("doi:"):
                headerish += 1
            import re
            for num in re.findall(r"\d+(?:\.\d+)?\s*%", a.get("text") or ""):
                assert_true(num.replace(" ", "") in paper.replace(" ", "") or num in paper, f"invented percentage {num} in {a.get('id')}")
        assert_true(headerish == 0, f"metadata header lines were incorrectly turned into assertions ({headerish})")
        ttl = (output_dir / "assertions.ttl").read_text(encoding="utf-8")
        assert_true(ttl.lstrip().startswith("#") or ttl.lstrip().startswith("@prefix"), "Turtle export missing prefixes")
        assert_true("@prefix" in ttl and "local:Assertion" in ttl, "Turtle export missing expected terms")
        assert_true("10.0000/example.not-official.2020" in ttl, "Turtle export missing example DOI")
        # v5 quality: leftover sentences after initials must be split, not glued.
        def _alone(pred):
            return [a for a in assertions if pred(a.get("text") or "")]
        z_only = _alone(lambda s: "did not inhibit enzyme Z" in s)
        sel_only = _alone(lambda s: "may be selective" in s)
        ic_only = _alone(lambda s: "IC50" in s)
        fig_only = _alone(lambda s: s.startswith("Figure 1") or s.startswith("Fig. 1"))
        inc_only = _alone(lambda s: "no increase in enzyme z" in s.lower())
        assert_true(len(z_only) == 1 and "may be selective" not in (z_only[0].get("text") or ""), "enzyme Z negation was not split from the hedged selectivity claim")
        assert_true(len(sel_only) == 1 and "did not inhibit enzyme Z" not in (sel_only[0].get("text") or ""), "hedged selectivity claim was not split out")
        assert_true(len(ic_only) == 1 and "Figure 1" not in (ic_only[0].get("text") or ""), "IC50 'not calculated' claim was still glued to the figure sentence")
        assert_true(len(fig_only) == 1 and "IC50" not in (fig_only[0].get("text") or ""), "figure-display claim was not split from the IC50 sentence")
        assert_true(len(inc_only) >= 1 and all("Figure 1" not in (a.get("text") or "") and "IC50" not in (a.get("text") or "") for a in inc_only), "no-increase claim was not split into its own assertion")
        cellular = _alone(lambda s: "Cellular assays and animal studies were not performed" in s)
        assert_true(cellular, "shared-predicate NP coordination was dropped")
        cell_flags = {f.get("code") for f in (cellular[0].get("quality_flags") or [])}
        assert_true("mixed_subjects" not in cell_flags, "shared-predicate NP coordination was wrongly flagged as mixed_subjects")
        records = list((load_json(output_dir / "assertions.records.json") or {}).get("records") or [])
        assert_true(len(records) == len(assertions), "assertions.records.json count mismatch")
        rec0 = records[0]
        loc = rec0.get("evidence_location") or {}
        assert_true(loc.get("filename") or loc.get("locator"), "records are missing evidence filename/locator")
        assert_true((rec0.get("source") or {}).get("doi") == "10.0000/example.not-official.2020" or (rec0.get("identifiers") or {}).get("doi") == "10.0000/example.not-official.2020", "records missing DOI provenance")
        chain = load_json(output_dir / "provenance_chain.json")
        assert_true(len((chain or {}).get("links") or []) == len(assertions), "provenance_chain.json missing or incomplete")
        assert_true("local:unitId" in ttl or "local:charStart" in ttl, "Turtle export missing evidence offsets or unit ids")
        notes.append(f"automatic pipeline: {len(assertions)} candidates, status={result.get('status')}")
    return notes


def check_good_overrides() -> list[str]:
    notes = []
    with tempfile.TemporaryDirectory(prefix="nano-selfcheck-good-") as tmp:
        root = Path(tmp)
        input_dir, work_dir, output_dir = root / "input", root / "work", root / "out"
        copy_example_input(input_dir)
        # First extract units/docs so overrides can bind against them; run_pipeline with overrides
        # still prepares and binds.
        run_pipeline(input_dir, work_dir, output_dir, overrides=str(EXAMPLES / "sample_assertions.good.json"))
        result = load_json(output_dir / "result.json")
        assert_true(result.get("case_id") == "example-not-official", "good-set case_id not copied")
        assert_true(result.get("official_placeholder") == "keep-me", "good-set official field lost")
        payload = load_json(output_dir / "assertions.json")
        assertions = list(payload.get("assertions") or [])
        assert_true(len(assertions) == 20, f"expected 20 good sample assertions, got {len(assertions)}")
        paper = (EXAMPLES / "sample_paper.md").read_text(encoding="utf-8")
        unbound = []
        dirty = []
        for a in assertions:
            ev = a.get("evidence") or {}
            span = ev.get("span") or ""
            if ev.get("sufficiency") in {None, "not_found"} or not span:
                unbound.append(a.get("id"))
            elif span not in paper:
                unbound.append(a.get("id"))
            codes = {f.get("code") for f in (a.get("quality_flags") or [])}
            # A020 is atomic; good set should mostly be clean. Allow mixed_subjects only if we slipped.
            blocking = codes & {"insufficient_evidence", "missing_source", "wrong_relation"}
            if blocking:
                dirty.append((a.get("id"), sorted(blocking), a.get("quality_flags")))
        assert_true(not unbound, f"good sample assertions failed to bind: {unbound}")
        assert_true(not dirty, f"good sample assertions had blocking flags: {dirty}")
        notes.append("20 unofficial good assertions bound with no blocking quality flags")
    return notes


def check_bad_overrides() -> list[str]:
    notes = []
    expected_map = {
        a["id"]: set(a.get("expected_flags") or [])
        for a in load_json(EXAMPLES / "sample_assertions.bad.json")["assertions"]
    }
    with tempfile.TemporaryDirectory(prefix="nano-selfcheck-bad-") as tmp:
        root = Path(tmp)
        input_dir, work_dir, output_dir = root / "input", root / "work", root / "out"
        copy_example_input(input_dir)
        run_pipeline(input_dir, work_dir, output_dir, overrides=str(EXAMPLES / "sample_assertions.bad.json"))
        assertions = list((load_json(output_dir / "assertions.json") or {}).get("assertions") or [])
        got = {a.get("id"): {f.get("code") for f in (a.get("quality_flags") or [])} for a in assertions}
        missing = []
        for aid, exp in expected_map.items():
            actual = got.get(aid) or set()
            if not exp.issubset(actual):
                missing.append((aid, sorted(exp), sorted(actual)))
        assert_true(not missing, f"bad examples did not raise expected flags: {missing}")
        notes.append(f"bad examples raised expected flags for {len(expected_map)} unofficial cases")
    return notes


def check_empty_input() -> list[str]:
    notes = []
    with tempfile.TemporaryDirectory(prefix="nano-selfcheck-empty-") as tmp:
        root = Path(tmp)
        input_dir, work_dir, output_dir = root / "input", root / "work", root / "out"
        input_dir.mkdir()
        (input_dir / "case.json").write_text(
            json.dumps({
                "case_id": "example-empty-not-official",
                "output_contract": {"official_placeholder": "keep-me"},
                "note": "EXAMPLE ONLY. Empty input for failure-path self-check.",
            }, ensure_ascii=False, indent=2)
            + "\n",
            encoding="utf-8",
        )
        (input_dir / "task.md").write_text(
            "EXAMPLE ONLY. This empty case has no paper. Do not invent assertions.\n",
            encoding="utf-8",
        )
        run_pipeline(input_dir, work_dir, output_dir)
        result = load_json(output_dir / "result.json")
        assert_true(result.get("case_id") == "example-empty-not-official", "empty-case case_id not copied")
        assert_true(result.get("official_placeholder") == "keep-me", "empty-case official field lost")
        assert_true(result.get("status") == "failed", f"empty input should fail, got {result.get('status')!r}")
        assert_true(str(result.get("limits") or "").strip(), "failed status is missing limits")
        notes.append("empty input failed honestly and preserved official fields")
    return notes



JATS_SYNTHETIC = """<?xml version="1.0" encoding="UTF-8"?>
<article xmlns:xlink="http://www.w3.org/1999/xlink">
  <front>
    <article-meta>
      <title-group>
        <article-title>Synthetic JATS Example on Compound Z Inhibition of Enzyme Y</article-title>
      </title-group>
      <contrib-group>
        <contrib contrib-type="author"><name><surname>Demo</surname><given-names>Ada</given-names></name></contrib>
        <contrib contrib-type="author"><name><surname>Example</surname><given-names>Ben</given-names></name></contrib>
      </contrib-group>
      <pub-date><year>2021</year></pub-date>
      <article-id pub-id-type="doi">10.0000/example.jats.not-official</article-id>
    </article-meta>
  </front>
  <body>
    <sec>
      <title>Results</title>
      <p id="p1">In a cell-free assay, Compound Z inhibited Enzyme Y by 18% at 1 μM and by 42% at 10 μM.</p>
      <p id="p2">The same assay did not detect inhibition of Enzyme W. In vivo efficacy was not reported.</p>
      <p id="p3">These data may suggest selectivity for Enzyme Y under the stated in-vitro conditions, but do not establish clinical effectiveness.</p>
    </sec>
  </body>
</article>
"""


def _write_case(input_dir: Path, case_id: str, extra: dict | None = None, task: str = "") -> None:
    import json
    payload = {
        "case_id": case_id,
        "output_contract": {"official_placeholder": "keep-me"},
        "note": "SYNTHETIC EXAMPLE ONLY. Not an official contest case.",
    }
    if extra:
        payload.update(extra)
    input_dir.mkdir(parents=True, exist_ok=True)
    (input_dir / "case.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (input_dir / "task.md").write_text(
        task or "SYNTHETIC EXAMPLE ONLY. Split assertions and bind evidence. Do not treat as official.\n",
        encoding="utf-8",
    )


def check_jats_input() -> list[str]:
    notes = []
    with tempfile.TemporaryDirectory(prefix="nano-selfcheck-jats-") as tmp:
        root = Path(tmp)
        input_dir, work_dir, output_dir = root / "input", root / "work", root / "out"
        _write_case(input_dir, "example-jats-not-official")
        (input_dir / "synthetic_paper.nxml").write_text(JATS_SYNTHETIC, encoding="utf-8")
        run_pipeline(input_dir, work_dir, output_dir)
        result = load_json(output_dir / "result.json")
        assert_true(result.get("case_id") == "example-jats-not-official", "JATS case_id not copied")
        assert_true(result.get("official_placeholder") == "keep-me", "JATS official field lost")
        assert_true((output_dir / "result.json").is_file(), "JATS run missing result.json")
        source = load_json(output_dir / "source_metadata.json")
        assert_true("Compound Z" in (source.get("title") or ""), f"JATS title missing: {source.get('title')!r}")
        assert_true(any("Demo" in a or "Ada" in a for a in (source.get("authors") or [])), f"JATS authors missing: {source.get('authors')!r}")
        assert_true(str(source.get("year")) == "2021", f"JATS year missing: {source.get('year')!r}")
        assert_true((source.get("identifiers") or {}).get("doi") == "10.0000/example.jats.not-official", f"JATS doi missing: {source.get('identifiers')}")
        assertions = list((load_json(output_dir / "assertions.json") or {}).get("assertions") or [])
        assert_true(len(assertions) >= 3, f"JATS produced too few assertions: {len(assertions)}")
        texts = " ".join(a.get("text") or "" for a in assertions)
        assert_true("18%" in texts and "1 μM" in texts, "JATS 1 μM / 18% claim not split")
        notes.append(f"synthetic JATS: {len(assertions)} candidates, status={result.get('status')}")
    return notes


def check_embedded_case() -> list[str]:
    notes = []
    paper = (EXAMPLES / "sample_paper.md").read_text(encoding="utf-8")
    with tempfile.TemporaryDirectory(prefix="nano-selfcheck-embed-") as tmp:
        root = Path(tmp)
        input_dir, work_dir, output_dir = root / "input", root / "work", root / "out"
        _write_case(input_dir, "example-embedded-not-official", extra={"paper": paper, "title": "Inhibition of Enzyme Y by Compound X"})
        run_pipeline(input_dir, work_dir, output_dir)
        result = load_json(output_dir / "result.json")
        assert_true(result.get("case_id") == "example-embedded-not-official", "embedded case_id not copied")
        assert_true(result.get("official_placeholder") == "keep-me", "embedded official field lost")
        assertions = list((load_json(output_dir / "assertions.json") or {}).get("assertions") or [])
        assert_true(len(assertions) >= 5, f"embedded case produced too few assertions: {len(assertions)}")
        notes.append(f"embedded case.json text: {len(assertions)} candidates, status={result.get('status')}")
    return notes


def check_malformed_json() -> list[str]:
    notes = []
    with tempfile.TemporaryDirectory(prefix="nano-selfcheck-badjson-") as tmp:
        root = Path(tmp)
        input_dir, work_dir, output_dir = root / "input", root / "work", root / "out"
        input_dir.mkdir(parents=True)
        (input_dir / "case.json").write_text("{ this is not json but we still need result.json\n", encoding="utf-8")
        (input_dir / "task.md").write_text("SYNTHETIC EXAMPLE ONLY. Malformed case.json.\n", encoding="utf-8")
        run_pipeline(input_dir, work_dir, output_dir)
        assert_true((output_dir / "result.json").is_file(), "malformed case.json did not yield result.json")
        result = load_json(output_dir / "result.json")
        assert_true(result.get("status") in {"failed", "partial"}, f"malformed JSON unexpected status {result.get('status')!r}")
        for key in ("case_id", "outputs", "sources", "uncertainty", "change_records", "limits"):
            assert_true(key in result, f"malformed JSON result missing {key}")
        notes.append(f"malformed case.json still wrote result.json status={result.get('status')}")
    return notes


def check_harbor_layout() -> list[str]:
    """Install the skill at a fake /app/submission and run against the unofficial example."""
    notes = []
    with tempfile.TemporaryDirectory(prefix="nano-selfcheck-harbor-") as tmp:
        root = Path(tmp)
        skill_dest = root / "app" / "submission"
        shutil.copytree(SKILL_ROOT, skill_dest, ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".git"))
        input_dir, work_dir, output_dir = root / "input", root / "app" / "work", root / "app" / "output"
        copy_example_input(input_dir)
        cmd = [
            sys.executable,
            str(skill_dest / "scripts" / "run_pipeline.py"),
            "--input-dir", str(input_dir),
            "--work-dir", str(work_dir),
            "--output-dir", str(output_dir),
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True)
        if proc.returncode != 0:
            raise Failure(
                "harbor-layout pipeline failed:\nSTDOUT:\n"
                + proc.stdout[-4000:]
                + "\nSTDERR:\n"
                + proc.stderr[-4000:]
            )
        result = load_json(output_dir / "result.json")
        assert_true(result.get("case_id") == "example-not-official", "harbor-layout case_id not copied")
        assert_true(result.get("official_placeholder") == "keep-me", "harbor-layout official field lost")
        assert_true((output_dir / "assertions.json").is_file(), "harbor-layout missing assertions.json")
        notes.append(f"fake /app/submission layout status={result.get('status')}")
    return notes



def check_import_all_scripts() -> list[str]:
    import importlib.util
    notes = []
    for path in sorted(SCRIPT_DIR.glob("*.py")):
        name = f"nano_probe_{path.stem}"
        spec = importlib.util.spec_from_file_location(name, path)
        assert_true(spec is not None and spec.loader is not None, f"cannot load spec for {path.name}")
        mod = importlib.util.module_from_spec(spec)
        try:
            spec.loader.exec_module(mod)
        except Exception as exc:  # noqa: BLE001
            raise Failure(f"importing {path.name} raised {type(exc).__name__}: {exc}")
        notes.append(f"imported {path.name}")
    return notes


def check_adversarial_inputs() -> list[str]:
    notes = []
    with tempfile.TemporaryDirectory(prefix="nano-selfcheck-adv-") as tmp:
        root = Path(tmp)
        # PDF-like binary without a text layer
        input_dir, work_dir, output_dir = root / "pdf-in", root / "pdf-work", root / "pdf-out"
        _write_case(input_dir, "example-pdf-not-official")
        (input_dir / "synthetic.pdf").write_bytes(b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n" + b"\x00\xff" * 32)
        run_pipeline(input_dir, work_dir, output_dir)
        result = load_json(output_dir / "result.json")
        assert_true((output_dir / "result.json").is_file(), "pdf-like input missing result.json")
        assert_true(result.get("case_id") == "example-pdf-not-official", "pdf-like case_id not copied")
        assert_true(result.get("official_placeholder") == "keep-me", "pdf-like official field lost")
        assert_true(result.get("status") in {"failed", "partial"}, f"pdf-like unexpected status {result.get('status')!r}")
        notes.append(f"pdf-like input status={result.get('status')}")

        # case.json is a list, plus a sidecar paper
        input_dir, work_dir, output_dir = root / "list-in", root / "list-work", root / "list-out"
        input_dir.mkdir(parents=True)
        (input_dir / "case.json").write_text('["not", "an", "object"]\n', encoding="utf-8")
        (input_dir / "task.md").write_text("SYNTHETIC EXAMPLE ONLY. case.json is a list.\n", encoding="utf-8")
        (input_dir / "sample_paper.md").write_text((EXAMPLES / "sample_paper.md").read_text(encoding="utf-8"), encoding="utf-8")
        run_pipeline(input_dir, work_dir, output_dir)
        result = load_json(output_dir / "result.json")
        assert_true((output_dir / "result.json").is_file(), "list case.json missing result.json")
        for key in ("case_id", "status", "outputs", "sources", "uncertainty", "limits"):
            assert_true(key in result, f"list case.json result missing {key}")
        notes.append(f"list case.json status={result.get('status')}")

        # XML/JATS in a .txt suffix should still be detected by content
        input_dir, work_dir, output_dir = root / "xmltxt-in", root / "xmltxt-work", root / "xmltxt-out"
        _write_case(input_dir, "example-xmltxt-not-official")
        (input_dir / "paper.txt").write_text(JATS_SYNTHETIC, encoding="utf-8")
        run_pipeline(input_dir, work_dir, output_dir)
        result = load_json(output_dir / "result.json")
        assert_true(result.get("case_id") == "example-xmltxt-not-official", "xmltxt case_id not copied")
        assertions = list((load_json(output_dir / "assertions.json") or {}).get("assertions") or [])
        assert_true(len(assertions) >= 3, f"xml-as-txt produced too few assertions: {len(assertions)}")
        notes.append(f"xml-as-txt assertions={len(assertions)} status={result.get('status')}")
    return notes


def check_scripts_invoked() -> list[str]:
    """Import and invoke every script in a fake Harbor layout, including no-arg entry."""
    notes = []
    with tempfile.TemporaryDirectory(prefix="nano-selfcheck-invoke-") as tmp:
        root = Path(tmp)
        skill_dest = root / "app" / "submission"
        shutil.copytree(SKILL_ROOT, skill_dest, ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".git"))
        input_dir, work_dir, output_dir = root / "input", root / "app" / "work", root / "app" / "output"
        copy_example_input(input_dir)
        # First run the pipeline so later no-arg steps have a work dir.
        run_pipeline(input_dir, work_dir, output_dir)
        assert_true((output_dir / "result.json").is_file(), "pre-invoke pipeline missing result.json")
        # Invoke every script with its usual flags, and also with no args (defaults).
        scripts_dir = skill_dest / "scripts"
        for script in sorted(scripts_dir.glob("*.py")):
            if script.name in {"common.py", "safe_runtime.py", "selfcheck_example.py"}:
                continue
            proc = subprocess.run([sys.executable, str(script)], cwd=str(root), capture_output=True, text=True)
            assert_true(proc.returncode != -11, f"{script.name} no-args aborted with SIGSEGV")
            # argparse may exit 2 for unexpected flags, but our defaults should avoid a crash.
            notes.append(f"no-args {script.name} exit={proc.returncode}")
        assert_true((output_dir / "result.json").is_file(), "result.json disappeared after no-arg script runs")
    return notes



def check_chinese_example() -> list[str]:
    notes = []
    with tempfile.TemporaryDirectory(prefix="nano-selfcheck-zh-") as tmp:
        root = Path(tmp)
        input_dir, work_dir, output_dir = root / "input", root / "work", root / "out"
        _write_case(input_dir, "example-zh-not-official")
        shutil.copy(EXAMPLES / "sample_paper_zh.md", input_dir / "sample_paper_zh.md")
        run_pipeline(input_dir, work_dir, output_dir)
        result = load_json(output_dir / "result.json")
        assert_true(result.get("case_id") == "example-zh-not-official", "zh case_id not copied")
        assert_true(result.get("official_placeholder") == "keep-me", "zh official field lost")
        assert_true((output_dir / "result.json").is_file(), "zh run missing result.json")
        source = load_json(output_dir / "source_metadata.json")
        assert_true("化合物X对酶Y" in (source.get("title") or ""), f"zh title missing: {source.get('title')!r}")
        authors = source.get("authors") or []
        assert_true(any("张" in a or "李" in a for a in authors), f"zh authors missing: {authors!r}")
        assert_true(str(source.get("year")) == "2021", f"zh year missing: {source.get('year')!r}")
        assert_true((source.get("identifiers") or {}).get("doi") == "10.0000/example.zh.not-official.2021", f"zh doi missing: {source.get('identifiers')}")
        assertions = list((load_json(output_dir / "assertions.json") or {}).get("assertions") or [])
        assert_true(len(assertions) >= 5, f"zh produced too few assertions: {len(assertions)}")
        texts = " || ".join(a.get("text") or "" for a in assertions)
        assert_true("1 μM" in texts or "1 µM" in texts, "zh 1 μM claim not split")
        assert_true("18%" in texts, "zh 18% claim missing")
        assert_true("10 μM" in texts or "10 µM" in texts, "zh 10 μM claim not split")
        assert_true("42%" in texts, "zh 42% claim missing")
        assert_true("未抑制" in texts or "未报道" in texts or "不能证明" in texts, "zh negation/not-reported wording missing")
        paper = (EXAMPLES / "sample_paper_zh.md").read_text(encoding="utf-8")
        from common import collapse_ws
        collapsed = collapse_ws(paper)
        for a in assertions:
            span = (a.get("evidence") or {}).get("span") or ""
            if span:
                assert_true(span in paper or collapse_ws(span) in collapsed, f"{a.get('id')} zh evidence is not an original excerpt: {span!r}")
        notes.append(f"chinese unofficial example: {len(assertions)} candidates, status={result.get('status')}")
    return notes


def check_unicode_unit_binding() -> list[str]:
    """Binding should accept µ/μ/uM variants but still return an original excerpt."""
    notes = []
    from common import find_span
    hay = "After titration, 10 μM compound X reduced enzyme Y activity by 42%."
    for needle in (
        "10 µM compound X reduced enzyme Y activity by 42%",
        "10 uM compound X reduced enzyme Y activity by 42%",
        "10 μM compound X reduced enzyme Y activity by 42%",
    ):
        found = find_span(hay, needle)
        assert_true(found is not None, f"unit-normalized find_span failed for {needle!r}")
        start, end = found
        assert_true(hay[start:end] in hay and "μM" in hay[start:end], "normalized match did not map back to the original excerpt")
    notes.append("unicode/micro-unit evidence matching maps back to original text")
    return notes


def main() -> int:
    errors = []
    notes = []
    for name, fn in [
        ("example-pipeline", check_pipeline_on_example),
        ("good-overrides", check_good_overrides),
        ("bad-overrides", check_bad_overrides),
        ("empty-input", check_empty_input),
        ("jats-input", check_jats_input),
        ("embedded-case", check_embedded_case),
        ("malformed-json", check_malformed_json),
        ("harbor-layout", check_harbor_layout),
        ("import-all-scripts", check_import_all_scripts),
        ("adversarial-inputs", check_adversarial_inputs),
        ("scripts-invoked", check_scripts_invoked),
        ("chinese-example", check_chinese_example),
        ("unicode-unit-binding", check_unicode_unit_binding),
    ]:
        try:
            notes.extend(fn())
            print(f"PASS {name}")
        except Failure as exc:
            print(f"FAIL {name}: {exc}")
            errors.append(f"{name}: {exc}")
        except Exception as exc:
            print(f"FAIL {name}: unexpected {type(exc).__name__}: {exc}")
            errors.append(f"{name}: unexpected {type(exc).__name__}: {exc}")
    print("---")
    for n in notes:
        print("note:", n)
    if errors:
        print("SELF-CHECK FAILED (not an official score)")
        return 1
    print("SELF-CHECK PASSED on unofficial example data only (not an official score)")
    return 0

def safe_main() -> int:
    """Catch unexpected exceptions so they never escape as a bare runtime crash.

    Intermediate pipeline steps still return a real exit code. Only run_pipeline.py
    converts an existing result.json into process exit 0.
    """
    try:
        return int(main() or 0)
    except SystemExit as exc:
        if exc.code is None:
            return 0
        return exc.code if isinstance(exc.code, int) else 1
    except Exception:
        import traceback
        traceback.print_exc()
        return 1


if __name__ == "__main__":
    try:
        raise SystemExit(safe_main())
    except SystemExit:
        raise
    except Exception:
        import traceback
        traceback.print_exc()
        raise SystemExit(1)
