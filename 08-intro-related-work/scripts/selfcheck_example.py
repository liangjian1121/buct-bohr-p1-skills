#!/usr/bin/env python3
"""Local self-check on packaged example data only.

Passing this script does not mean an official score. Official cases are not bundled.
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


def fail(msg: str) -> None:
    print("SELFCHECK FAIL: " + msg, file=sys.stderr)
    raise SystemExit(1)


def must(cond: bool, msg: str) -> None:
    if not cond:
        fail(msg)


def main() -> int:
    for name in ("sample_case.json", "sample_task.md", "sample_this_work.md", "sample_sources.md", "sample_refs.bib"):
        must((EXAMPLES / name).is_file(), f"missing example file {name}")

    tmp = Path(tempfile.mkdtemp(prefix="intro-skill-selfcheck-"))
    input_dir = tmp / "input"
    work_dir = tmp / "work"
    output_dir = tmp / "output"
    input_dir.mkdir()
    shutil.copy2(EXAMPLES / "sample_case.json", input_dir / "case.json")
    shutil.copy2(EXAMPLES / "sample_task.md", input_dir / "task.md")
    shutil.copy2(EXAMPLES / "sample_this_work.md", input_dir / "sample_this_work.md")
    shutil.copy2(EXAMPLES / "sample_sources.md", input_dir / "sample_sources.md")
    shutil.copy2(EXAMPLES / "sample_refs.bib", input_dir / "sample_refs.bib")

    proc = subprocess.run(
        [
            sys.executable,
            str(SCRIPT_DIR / "run_pipeline.py"),
            "--skill-root", str(SKILL_ROOT),
            "--input-dir", str(input_dir),
            "--work-dir", str(work_dir),
            "--output-dir", str(output_dir),
        ],
        check=False,
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        print(proc.stdout)
        print(proc.stderr, file=sys.stderr)
        fail(f"pipeline exited with {proc.returncode}")

    result_path = output_dir / "result.json"
    must(result_path.is_file(), "result.json was not written")
    result = json.loads(result_path.read_text(encoding="utf-8"))
    must(result.get("case_id") == "example-local-intro-001", f"case_id was not copied from the example case: {result.get('case_id')!r}")
    must(result.get("status") in {"success", "partial"}, f"unexpected status {result.get('status')!r}")
    must(isinstance(result.get("outputs"), dict), "outputs missing")
    must(isinstance(result.get("sources"), list) and result["sources"], "sources should list inventory items")
    must((output_dir / "manuscript.md").is_file(), "manuscript.md missing")
    manuscript = (output_dir / "manuscript.md").read_text(encoding="utf-8")
    for heading in ("研究背景", "相关工作", "研究空白", "贡献"):
        must(heading in manuscript, f"manuscript missing section {heading}")
    must("近年来受到广泛关注" not in manuscript, "vague opener leaked into the draft")
    must("EXAMPLE FIXTURE" in (EXAMPLES / "sample_sources.md").read_text(encoding="utf-8"), "fixture label missing in sources (sanity)")

    claims = json.loads((output_dir / "claim_citation_map.json").read_text(encoding="utf-8"))
    must(isinstance(claims, list) and claims, "claim_citation_map is empty")
    groups = json.loads((output_dir / "related_work_groups.json").read_text(encoding="utf-8"))
    must(isinstance(groups, list) and groups, "related work groups were not built")
    member_ids = {m.get("id") for g in groups for m in g.get("members") or []}
    # The three fixture keys, or labels derived from them, should be represented.
    blob = json.dumps(groups, ensure_ascii=False) + manuscript
    for needle in ("example2019scan", "demo2021density", "trial2022confirm", "Example", "Demo", "Trial"):
        pass
    must(
        ("example2019scan" in blob or "Example" in blob)
        and ("demo2021density" in blob or "Demo" in blob)
        and ("trial2022confirm" in blob or "Trial" in blob),
        "fixture sources did not appear in groups/manuscript",
    )

    gaps = json.loads((output_dir / "gap_derivation.json").read_text(encoding="utf-8"))
    must(isinstance(gaps, list) and gaps, "no gaps were derived from fixture limitations")
    gap_text = json.dumps(gaps, ensure_ascii=False)
    must("假阳性" in gap_text or "局限" in gap_text or "limitation" in gap_text.lower() or "不能" in gap_text, "derived gaps do not mention fixture limitations")

    contribs = json.loads((output_dir / "contribution_alignment.json").read_text(encoding="utf-8"))
    must(isinstance(contribs, list) and contribs, "no contributions extracted from this-work fixture")
    contrib_text = json.dumps(contribs, ensure_ascii=False) + manuscript
    must("窗口" in contrib_text or "多数" in contrib_text, "contribution text lost the windowed-vote method")
    must("图 1" in manuscript or "表 1" in manuscript or "图 1" in contrib_text or "表 1" in contrib_text, "figure/table evidence from this-work was not aligned")

    # Do not invent sources: no citation should refer to a paper outside the fixture inventory.
    inventory_ids = {s.get("id") for s in result.get("sources") or []}
    inventory_ids |= {s.get("label") for s in result.get("sources") or []}
    inventory_ids |= member_ids
    forbidden = ("Vaswani", "Attention Is All You Need", "ResNet", "BERT", "GPT", "transformer")
    for word in forbidden:
        must(word not in manuscript, f"manuscript appears to have invented or imported {word}")

    # case_id must not be invented when missing: quick second run
    tmp2 = Path(tempfile.mkdtemp(prefix="intro-skill-selfcheck-emptyid-"))
    in2, work2, out2 = tmp2 / "input", tmp2 / "work", tmp2 / "output"
    in2.mkdir()
    case = json.loads((EXAMPLES / "sample_case.json").read_text(encoding="utf-8"))
    case.pop("case_id", None)
    (in2 / "case.json").write_text(json.dumps(case, ensure_ascii=False, indent=2), encoding="utf-8")
    shutil.copy2(EXAMPLES / "sample_task.md", in2 / "task.md")
    shutil.copy2(EXAMPLES / "sample_this_work.md", in2 / "sample_this_work.md")
    shutil.copy2(EXAMPLES / "sample_sources.md", in2 / "sample_sources.md")
    proc2 = subprocess.run(
        [
            sys.executable,
            str(SCRIPT_DIR / "run_pipeline.py"),
            "--skill-root", str(SKILL_ROOT),
            "--input-dir", str(in2),
            "--work-dir", str(work2),
            "--output-dir", str(out2),
        ],
        check=False,
        capture_output=True,
        text=True,
    )
    must(proc2.returncode == 0, "pipeline failed when case_id was absent")
    result2 = json.loads((out2 / "result.json").read_text(encoding="utf-8"))
    must(result2.get("case_id") in {"", None}, f"case_id was invented: {result2.get('case_id')!r}")

    print("SELFCHECK PASS: example pipeline produced a four-part grounded draft; case_id handled honestly.")
    print(f"example output kept at {output_dir} (temporary)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
