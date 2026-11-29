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
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
SKILL_ROOT = SCRIPT_DIR.parent
EXAMPLES = SKILL_ROOT / "examples"


def fail(msg: str, failures: list[str]) -> None:
    failures.append(msg)
    print("FAIL: " + msg, file=sys.stderr)


def ok(msg: str) -> None:
    print("OK: " + msg)


def run(script: str, argv: list[str]) -> int:
    proc = subprocess.run(
        [sys.executable, str(SCRIPT_DIR / script), *argv],
        capture_output=True,
        text=True,
    )
    if proc.stdout:
        print(proc.stdout)
    if proc.stderr:
        print(proc.stderr, file=sys.stderr)
    return proc.returncode


def copy_example(input_dir: Path) -> None:
    input_dir.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(EXAMPLES / "sample_case.json", input_dir / "case.json")
    shutil.copyfile(EXAMPLES / "sample_task.md", input_dir / "task.md")
    shutil.copyfile(EXAMPLES / "sample_paper.md", input_dir / "sample_paper.md")


def lock_glossary(glossary_path: Path, lock_path: Path) -> None:
    data = json.loads(glossary_path.read_text(encoding="utf-8")) if glossary_path.is_file() else {"terms": []}
    terms = data.get("terms") or []
    lock = json.loads(lock_path.read_text(encoding="utf-8"))
    by_src = {}
    for t in terms:
        src = (t.get("source") or "").strip().lower()
        if src:
            by_src[src] = t
        for v in t.get("variants") or []:
            by_src[(v or "").strip().lower()] = t
    for item in lock.get("terms") or []:
        src = (item.get("source") or "").strip()
        tgt = item.get("target") or ""
        rec = by_src.get(src.lower())
        if rec is None:
            rec = {
                "term_id": f"T{len(terms)+1:03d}",
                "source": src,
                "target": tgt,
                "locked": True,
                "variants": list(item.get("variants") or []),
                "occurrences": [],
                "reasons": ["example_lock"],
                "source_count": 0,
                "notes": "example lock",
            }
            terms.append(rec)
            by_src[src.lower()] = rec
        rec["target"] = tgt
        rec["locked"] = True
        for v in item.get("variants") or []:
            if v and v not in rec.get("variants", []):
                rec.setdefault("variants", []).append(v)
    data["terms"] = terms
    data["locked_count"] = sum(1 for t in terms if t.get("locked") and t.get("target"))
    glossary_path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def load(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def check_pipeline_skeleton(failures: list[str], work_dir: Path, output_dir: Path) -> list[dict[str, Any]]:
    result_path = output_dir / "result.json"
    if not result_path.is_file():
        fail("result.json missing after pipeline", failures)
        return []
    result = load(result_path)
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
    if result.get("status") not in {"success", "partial"}:
        fail(f"example pipeline status should be success or partial, got {result.get('status')!r}", failures)
    else:
        ok(f"pipeline status={result.get('status')}")
    if result.get("status") == "partial" and not str(result.get("limits") or "").strip():
        fail("partial status has empty limits", failures)

    units_doc = load(work_dir / "units.json") if (work_dir / "units.json").is_file() else {}
    units = units_doc.get("units") or []
    if len(units) < 10:
        fail(f"expected at least 10 units from the sample paper, got {len(units)}", failures)
    types = {u.get("type") for u in units}
    for typ in ("title", "heading", "abstract", "body", "caption", "formula"):
        if typ not in types:
            fail(f"missing unit type {typ}", failures)
        else:
            ok(f"unit type {typ} present")
    sources = " \n ".join(u.get("source") or "" for u in units)
    for needle in (
        "Visible-Light-Driven Photocatalysis",
        "apparent quantum yield",
        "12.4 μmol h-1",
        "Fig. 2",
        "Table 1",
        "Eq. 1",
        "[3,4]",
        "was not investigated",
        r"$$ r = k C^{0.5} $$",
    ):
        if needle not in sources:
            fail(f"segmented source is missing {needle!r}", failures)
        else:
            ok(f"source retains {needle}")
    # Protection
    all_spans = []
    for u in units:
        all_spans.extend(u.get("protected_spans") or [])
    blob = " | ".join(s.get("text") or "" for s in all_spans)
    for needle, label in (
        ("420 nm", "wavelength"),
        ("6.8%", "AQY number"),
        ("2.7 eV", "band gap"),
        ("12.4 μmol h-1", "rate with unit"),
        ("[3,4]", "multi citation"),
        ("Fig. 2", "figure reference"),
        ("Table 1", "table reference"),
    ):
        if needle not in blob:
            fail(f"protected spans missing {label}: {needle}", failures)
        else:
            ok(f"protected {label}")

    glossary = load(output_dir / "glossary.json") if (output_dir / "glossary.json").is_file() else load(work_dir / "glossary.json") if (work_dir / "glossary.json").is_file() else {"terms": []}
    joined = " | ".join((t.get("source") or "").lower() for t in glossary.get("terms") or [])
    for term in ("visible-light-driven photocatalysis", "apparent quantum yield", "hydrogen evolution rate", "g-c3n4", "graphitic carbon nitride"):
        if term not in joined:
            fail(f"glossary candidates missing {term!r}", failures)
        else:
            ok(f"glossary has {term}")

    bilingual = (output_dir / "bilingual.md").read_text(encoding="utf-8") if (output_dir / "bilingual.md").is_file() else ""
    if "U001" not in bilingual or "Visible-Light-Driven Photocatalysis" not in bilingual:
        fail("bilingual.md does not keep unit ids and the sample title", failures)
    else:
        ok("bilingual.md lists unit ids and the sample title")
    if "was not investigated" not in bilingual:
        fail("bilingual.md dropped the sample limitation sentence", failures)
    else:
        ok("bilingual.md retains the uninvestigated-stability sentence")
    return units


def check_happy_and_verifier(failures: list[str]) -> None:
    with tempfile.TemporaryDirectory(prefix="trans-selfcheck-") as tmp:
        root = Path(tmp)
        input_dir, work_dir, output_dir = root / "input", root / "work", root / "output"
        copy_example(input_dir)
        code = run("run_pipeline.py", ["--input-dir", str(input_dir), "--work-dir", str(work_dir), "--output-dir", str(output_dir)])
        if code != 0:
            fail(f"pipeline exited {code} on the example paper", failures)
        check_pipeline_skeleton(failures, work_dir, output_dir)

        glossary_path = output_dir / "glossary.json"
        if not glossary_path.is_file():
            glossary_path = work_dir / "glossary.json"
        if glossary_path.is_file():
            lock_glossary(glossary_path, EXAMPLES / "sample_glossary.lock.json")
            if glossary_path != work_dir / "glossary.json":
                shutil.copyfile(glossary_path, work_dir / "glossary.json")
            ok("applied unofficial example glossary lock")

        code = run("apply_translations.py", [
            "--work-dir", str(work_dir),
            "--output-dir", str(output_dir),
            "--translations", str(EXAMPLES / "sample_translations.good.json"),
        ])
        if code != 0:
            fail(f"apply_translations exited {code} on the good example", failures)
        run("verify_translation.py", ["--work-dir", str(work_dir), "--output-dir", str(output_dir)])
        ver = load(output_dir / "verification.json")
        if ver.get("error_count") != 0:
            fail(f"good example translations should have 0 verification errors, got {ver.get('error_count')}: {ver.get('issues')}", failures)
        else:
            ok("good example translations passed source-fidelity checks")
        if ver.get("coverage", {}).get("pending"):
            fail(f"good example still has pending units: {ver.get('coverage')}", failures)
        else:
            ok("good example covers every sample unit")

        # Term lock must be mechanically enforced, not only described.
        alignment = load(work_dir / "alignment.json")
        drifted = False
        for u in alignment.get("units") or []:
            tgt = u.get("target") or ""
            if "可见光驱动光催化" in tgt:
                u["target"] = tgt.replace("可见光驱动光催化", "visible-light-driven photocatalysis")
                drifted = True
                break
        if not drifted:
            fail("could not construct a leftover-term fixture for enforcement", failures)
        else:
            (work_dir / "alignment.json").write_text(json.dumps(alignment, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            code = run("enforce_glossary.py", ["--work-dir", str(work_dir), "--output-dir", str(output_dir)])
            if code != 0:
                fail(f"enforce_glossary exited {code}", failures)
            restored = load(work_dir / "alignment.json")
            if not any("可见光驱动光催化" in (u.get("target") or "") for u in restored.get("units") or []):
                fail("enforce_glossary did not write the locked term back into the translation", failures)
            else:
                ok("enforce_glossary restored a leftover locked term")
            report = load(output_dir / "glossary_enforcement.json")
            if not (report.get("change_count") or 0):
                fail(f"enforcement report recorded no changes: {report}", failures)

        run("verify_translation.py", ["--work-dir", str(work_dir), "--output-dir", str(output_dir)])
        ver = load(output_dir / "verification.json")
        if ver.get("error_count") != 0:
            fail(f"after enforcement, verification should be clean, got {ver.get('issues')}", failures)

        # Bad translations in a fresh copy of the skeleton (re-apply on current alignment sources).
        # First restore empty targets except formulas by re-running draft? Current alignment has good
        # translations; applying bad file will overwrite provided units and leave U013 if omitted.
        code = run("apply_translations.py", [
            "--work-dir", str(work_dir),
            "--output-dir", str(output_dir),
            "--translations", str(EXAMPLES / "sample_translations.bad.json"),
        ])
        # U013 was translated in the good file and the bad file omits it; apply_translations keeps old target.
        # Clear U013 to model a missed paragraph.
        alignment = load(work_dir / "alignment.json")
        for u in alignment.get("units") or []:
            if u.get("unit_id") == "U013":
                u["target"] = ""
                u["target_status"] = "pending"
        (work_dir / "alignment.json").write_text(json.dumps(alignment, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        run("verify_translation.py", ["--work-dir", str(work_dir), "--output-dir", str(output_dir)])
        ver = load(output_dir / "verification.json")
        kinds = {i.get("kind") for i in ver.get("issues") or []}
        for expected in ("number", "citation", "terminology", "negation", "coverage"):
            if expected not in kinds:
                fail(f"bad example should trigger {expected} issues, got {sorted(kinds)}: {ver.get('issues')}", failures)
            else:
                ok(f"verifier caught {expected} on the bad example")


def check_empty_case(failures: list[str]) -> None:
    with tempfile.TemporaryDirectory(prefix="trans-empty-") as tmp:
        root = Path(tmp)
        input_dir, work_dir, output_dir = root / "input", root / "work", root / "output"
        input_dir.mkdir()
        case = {
            "case_id": "example-empty-not-official",
            "output_contract": {"official_placeholder": "keep-me-too", "case_id": ""},
        }
        (input_dir / "case.json").write_text(json.dumps(case, ensure_ascii=False), encoding="utf-8")
        (input_dir / "task.md").write_text("示例空输入（不是正式案例）。请在材料缺失时诚实说明。\n", encoding="utf-8")
        code = run("run_pipeline.py", ["--input-dir", str(input_dir), "--work-dir", str(work_dir), "--output-dir", str(output_dir)])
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


def main() -> int:
    parser = argparse.ArgumentParser(description="Self-check the bundled example (not an official case)")
    parser.parse_args()
    if not (EXAMPLES / "sample_paper.md").is_file():
        print("examples/sample_paper.md is missing", file=sys.stderr)
        return 2
    failures: list[str] = []
    check_happy_and_verifier(failures)
    check_empty_case(failures)
    if failures:
        print(f"\n{len(failures)} self-check failure(s). This is not an official score.")
        return 1
    print("\nAll local example self-checks passed. This is not an official contest score.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
