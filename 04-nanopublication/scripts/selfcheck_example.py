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

SCRIPT_DIR = Path(__file__).resolve().parent
SKILL_ROOT = SCRIPT_DIR.parent
EXAMPLES = SKILL_ROOT / "examples"

sys.path.insert(0, str(SCRIPT_DIR))
from common import load_json  # noqa: E402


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


def main() -> int:
    errors = []
    notes = []
    for name, fn in [
        ("example-pipeline", check_pipeline_on_example),
        ("good-overrides", check_good_overrides),
        ("bad-overrides", check_bad_overrides),
        ("empty-input", check_empty_input),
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


if __name__ == "__main__":
    raise SystemExit(main())
