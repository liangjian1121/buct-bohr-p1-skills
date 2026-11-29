#!/usr/bin/env python3
"""Self-check the Skill against packaged example data only.

This is not an official contest case and must not be treated as a formal answer.
Exit code 0 only when all checks pass.
"""
from __future__ import annotations

import argparse
import io
import json
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
import xml.etree.ElementTree as ET


def skill_root_from_here() -> Path:
    return Path(__file__).resolve().parent.parent


def run(cmd: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, check=True, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)


def run_allow_fail(cmd: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, check=False, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)


def fail(message: str, failures: list[str]) -> None:
    failures.append(message)


def make_minimal_docx(path: Path, paragraphs: list[str]) -> None:
    W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    document = ET.Element(W + "document")
    body = ET.SubElement(document, W + "body")
    for para in paragraphs:
        p = ET.SubElement(body, W + "p")
        r = ET.SubElement(p, W + "r")
        t = ET.SubElement(r, W + "t")
        t.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
        t.text = para
    xml = ET.tostring(document, encoding="utf-8", xml_declaration=True)
    ctype = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/word/document.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
        "</Types>"
    )
    rels = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
        'Target="word/document.xml"/>'
        "</Relationships>"
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("[Content_Types].xml", ctype)
        zf.writestr("_rels/.rels", rels)
        zf.writestr("word/document.xml", xml)


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the packaged citation-skill example self-check.")
    parser.add_argument("--skill-root", default="", help="Skill root containing SKILL.md, scripts/, examples/")
    parser.add_argument("--out-dir", default="", help="Optional directory to keep example outputs")
    args = parser.parse_args()

    root = Path(args.skill_root).resolve() if args.skill_root else skill_root_from_here()
    scripts = root / "scripts"
    examples = root / "examples"
    manuscript = examples / "sample_manuscript.md"
    library = examples / "sample_library.bib"
    rules = root / "rules" / "dedup-criteria.md"
    required = [
        root / "SKILL.md",
        scripts / "dedup_refs.py",
        scripts / "sync_numbering.py",
        scripts / "match_claims.py",
        scripts / "verify_sources.py",
        scripts / "convert_refs.py",
        scripts / "run_pipeline.py",
        scripts / "office_io.py",
        manuscript,
        library,
        examples / "sample_endnote.txt",
        examples / "sample_cnki.txt",
        examples / "broken_library.bib",
        examples / "failure_modes.md",
        rules,
    ]
    for path in required:
        if not path.is_file():
            print(f"missing required file: {path}", file=sys.stderr)
            return 2

    tmp_parent = Path(args.out_dir).resolve() if args.out_dir else Path(tempfile.mkdtemp(prefix="citation-skill-selfcheck-"))
    tmp_parent.mkdir(parents=True, exist_ok=True)
    work = tmp_parent / "work"
    out = tmp_parent / "out"
    if work.exists():
        shutil.rmtree(work)
    if out.exists():
        shutil.rmtree(out)
    work.mkdir()
    out.mkdir()

    failures: list[str] = []
    print(f"skill root: {root}")
    print(f"example work dir: {tmp_parent}")
    print("NOTE: this self-check uses packaged example data only, not official contest cases.")

    # ---------- dedup ----------
    dedup = run([
        sys.executable, str(scripts / "dedup_refs.py"),
        "--input", str(library), "--rules", str(rules), "--out-dir", str(work),
    ])
    print(dedup.stdout.strip())
    report = json.loads((work / "dedup_report.json").read_text(encoding="utf-8"))
    aliases = report.get("aliases") or {}
    if report.get("input_count") != 10:
        fail(f"expected 10 input entries, got {report.get('input_count')}", failures)
    if report.get("output_count") != 8:
        fail(f"expected 8 entries after dedup (Chen + Liu merges), got {report.get('output_count')}", failures)
    merge_ids = {tuple(sorted(item.get("ids") or [])) for item in report.get("auto_merges") or []}
    if ("Chen2020", "Chen2020arXiv") not in merge_ids:
        fail(f"Chen2020 and Chen2020arXiv were not auto-merged: {report.get('auto_merges')}", failures)
    if ("Liu2023en", "Liu2023zh") not in merge_ids:
        fail(f"Liu zh/en pair with strong evidence was not auto-merged: {report.get('auto_merges')}", failures)
    liu_reason = next((m.get("reason") or "" for m in report.get("auto_merges") or [] if "Liu2023en" in (m.get("ids") or [])), "")
    if "zh/en" not in liu_reason and "translation" not in liu_reason.lower() and "DOI cross-reference" not in liu_reason:
        fail(f"Liu merge should record zh/en or DOI-cross rationale, got {liu_reason!r}", failures)
    if "Chen2020arXiv" not in (aliases.get("Chen2020") or []):
        fail("canonical Chen2020 did not keep Chen2020arXiv as an alias", failures)
    if "Liu2023zh" not in (aliases.get("Liu2023en") or []):
        fail("canonical Liu2023en did not keep Liu2023zh as an alias", failures)
    if any("Wang2018a" in (item.get("ids") or []) and "Wang2018b" in (item.get("ids") or []) for item in report.get("auto_merges") or []):
        fail("ambiguous Wang2018a/Wang2018b were auto-merged; they must remain separate", failures)
    if any("Zhao2017zh" in (item.get("ids") or []) and "Zhao2017en" in (item.get("ids") or []) for item in report.get("auto_merges") or []):
        fail("weak-evidence Zhao2017 zh/en pair was auto-merged; it must remain a suggestion only", failures)
    sugg = report.get("suggestions") or []
    if not any(s.get("left") in {"Zhao2017zh", "Zhao2017en"} and s.get("right") in {"Zhao2017zh", "Zhao2017en"} for s in sugg):
        fail("Zhao2017 zh/en pair should be suggested, not silently dropped", failures)

    bib_text = (work / "library.dedup.bib").read_text(encoding="utf-8")
    for key in ("Wang2018a", "Wang2018b", "Unused1999", "Li2021", "Chen2020", "Zhao2017zh", "Zhao2017en", "Liu2023en"):
        if f"{{{key}," not in bib_text:
            fail(f"{key} missing from deduped library", failures)
    if "@article{Chen2020arXiv" in bib_text or "@article{Liu2023zh" in bib_text:
        fail("merged aliases should not remain as primary keys", failures)
    conflicts = report.get("field_conflicts") or {}
    if "year" not in (conflicts.get("Chen2020") or {}):
        fail("Chen2020 year conflict (2020 vs 2019) should be recorded in field_conflicts", failures)

    # ---------- numbering sync ----------
    sync = run([
        sys.executable, str(scripts / "sync_numbering.py"),
        "--manuscript", str(manuscript),
        "--library", str(work / "library.dedup.bib"),
        "--style", "gbt7714", "--scheme", "numeric", "--out-dir", str(out),
    ])
    print(sync.stdout.strip())
    numbered = (out / "manuscript.numbered.md").read_text(encoding="utf-8")
    editable = (out / "manuscript.editable.md").read_text(encoding="utf-8")
    refs = (out / "refs.formatted.txt").read_text(encoding="utf-8")
    refs_bib = (out / "refs.bib").read_text(encoding="utf-8")
    sync_report = json.loads((out / "sync_report.json").read_text(encoding="utf-8"))

    if "[1]" not in numbered or "[1,2]" not in numbered:
        fail("numbered manuscript should contain [1] and [1,2] in appearance order", failures)
    if "该催化剂的选择性据说极高[" in numbered or "该催化剂的选择性据说极高[@" in numbered:
        fail("the evidence-insufficient sentence was given a citation; example should leave it uncited", failures)
    if "该催化剂的选择性据说极高。" not in numbered:
        fail("the evidence-insufficient sentence was rewritten or lost", failures)
    if "Unused1999" in refs or "Unused1999" in refs_bib or "zeolite" in refs.lower():
        fail("unused library entry Unused1999 should not appear in the formatted bibliography", failures)
    if "Wang2018" in refs or "Wang2018" in refs_bib:
        fail("uncited ambiguous entries should not appear in the formatted bibliography", failures)
    if "Zhao2017" in refs or "Zhao2017" in refs_bib:
        fail("uncited Zhao entries should not appear in the formatted bibliography", failures)
    if sync_report.get("numbers") != {"Chen2020": 1, "Li2021": 2, "Liu2023en": 3}:
        fail(f"unexpected number assignment: {sync_report.get('numbers')}", failures)
    if "Unused1999" not in (sync_report.get("unused_dropped_from_reference_list") or []):
        fail("Unused1999 should be listed as dropped from the reference list", failures)
    if "[@Chen2020]" not in editable or "[@Chen2020; @Li2021]" not in editable:
        fail("editable manuscript should keep canonical citekeys, including alias rewrite of Chen2020arXiv", failures)
    if "[@Chen2020arXiv" in editable:
        fail("editable manuscript should rewrite the preprint alias to the canonical key", failures)
    if "[@Liu2023zh" in editable:
        fail("editable manuscript should rewrite Liu2023zh to the canonical Liu2023en", failures)
    if "[@Liu2023en]" not in editable:
        fail("editable manuscript should contain canonical [@Liu2023en]", failures)
    if "10.9999/invented" in refs + refs_bib + numbered:
        fail("an invented DOI appeared in the output", failures)
    nums = [sync_report["numbers"][k] for k in sync_report.get("cited") or []]
    if nums != list(range(1, len(nums) + 1)):
        fail(f"cited numbers are not continuous from 1: {nums}", failures)
    if "[3]" not in numbered:
        fail("Liu citation should appear as [3] after Chen and Li", failures)

    # Re-run after a human-like edit: drop all Li2021 citekeys
    edited = editable.replace("[@Li2021]", "").replace("[@Chen2020; @Li2021]", "[@Chen2020]")
    edited_path = work / "manuscript.after_human_edit.md"
    edited_path.write_text(edited, encoding="utf-8")
    out2 = tmp_parent / "out-after-edit"
    if out2.exists():
        shutil.rmtree(out2)
    out2.mkdir()
    rerun = run([
        sys.executable, str(scripts / "sync_numbering.py"),
        "--manuscript", str(edited_path),
        "--library", str(work / "library.dedup.bib"),
        "--style", "gbt7714", "--scheme", "numeric", "--out-dir", str(out2),
    ])
    print(rerun.stdout.strip())
    report2 = json.loads((out2 / "sync_report.json").read_text(encoding="utf-8"))
    numbered2 = (out2 / "manuscript.numbered.md").read_text(encoding="utf-8")
    if report2.get("numbers") != {"Chen2020": 1, "Liu2023en": 2}:
        fail(f"after removing Li2021 cites, expected Chen2020=[1], Liu2023en=[2], got {report2.get('numbers')}", failures)
    if "Li2021" in (out2 / "refs.bib").read_text(encoding="utf-8"):
        fail("after human edit, uncited Li2021 should be dropped from refs.bib", failures)
    body2 = numbered2.split("## 参考文献")[0]
    if "[3]" in body2:
        fail("after human edit, body still contains [3]", failures)
    if "该催化剂的选择性据说极高。" not in numbered2:
        fail("re-sync rewrote or dropped the uncited claim sentence", failures)

    # ---------- claim matching ----------
    match_dir = tmp_parent / "match"
    match_dir.mkdir(exist_ok=True)
    match = run([
        sys.executable, str(scripts / "match_claims.py"),
        "--manuscript", str(manuscript),
        "--library", str(work / "library.dedup.bib"),
        "--out-dir", str(match_dir),
    ])
    print(match.stdout.strip())
    draft = json.loads((match_dir / "source_map.draft.json").read_text(encoding="utf-8"))
    unsourced = [c for c in draft.get("claims") or [] if "选择性据说极高" in c.get("excerpt", "")]
    if not unsourced:
        fail("match_claims.py did not record the unsourced example sentence", failures)
    elif unsourced[0].get("match_status") != "unsourced_no_candidate":
        fail(f"unsourced example sentence got status {unsourced[0].get('match_status')}", failures)
    if any(c.get("suggested_keys") for c in unsourced):
        fail("unsourced example sentence should not get a forced suggested citekey", failures)
    flag_codes = {f.get("code") for f in draft.get("review_flags") or []}
    if "unsourced_claim" not in flag_codes:
        fail("review flags should include unsourced_claim for the example sentence", failures)
    if "10.9999/invented" in json.dumps(draft, ensure_ascii=False):
        fail("match_claims invented a DOI", failures)
    # aliases of merged entries should not be flagged as missing
    if "poor_match" in flag_codes:
        fail("valid preprint/zh alias citations were flagged as poor matches", failures)

    # numeric-only manuscript should be flagged, not guessed into a silent sync
    num_dir = tmp_parent / "numeric-match"
    num_dir.mkdir(exist_ok=True)
    run([
        sys.executable, str(scripts / "match_claims.py"),
        "--manuscript", str(examples / "sample_numeric.md"),
        "--library", str(work / "library.dedup.bib"),
        "--out-dir", str(num_dir),
    ])
    num_draft = json.loads((num_dir / "source_map.draft.json").read_text(encoding="utf-8"))
    num_flags = {f.get("code") for f in num_draft.get("review_flags") or []}
    if "numeric_cite_needs_citekey" not in num_flags and not any(
        (c.get("existing_cites") or [{}])[0].get("kind") == "numeric" for c in num_draft.get("claims") or []
    ):
        fail("numeric-only example manuscript was not flagged as needing citekey rewrite", failures)

    # ---------- format conversion ----------
    conv = tmp_parent / "convert"
    conv.mkdir(exist_ok=True)
    run([
        sys.executable, str(scripts / "convert_refs.py"),
        "--input", str(examples / "sample_endnote.txt"),
        "--to", "bib", "--out", str(conv / "endnote.bib"),
    ])
    run([
        sys.executable, str(scripts / "convert_refs.py"),
        "--input", str(examples / "sample_cnki.txt"),
        "--to", "bib", "--out", str(conv / "cnki.bib"),
    ])
    run([
        sys.executable, str(scripts / "convert_refs.py"),
        "--input", str(library),
        "--to", "gbt7714", "--out", str(conv / "all.gbt.txt"),
    ])
    run([
        sys.executable, str(scripts / "convert_refs.py"),
        "--input", str(library),
        "--to", "apa", "--out", str(conv / "all.apa.txt"),
    ])
    endnote_bib = (conv / "endnote.bib").read_text(encoding="utf-8")
    cnki_bib = (conv / "cnki.bib").read_text(encoding="utf-8")
    if "Sun2022" not in endnote_bib or "10.1234/sje.2022.10" not in endnote_bib:
        fail(f"EndNote XML conversion missed Sun2022 or its DOI: {endnote_bib}", failures)
    if "氮掺杂碳载催化剂的表征方法" not in cnki_bib or "10.1234/acex.2021.701" not in cnki_bib:
        fail(f"CNKI conversion missed title or DOI: {cnki_bib}", failures)
    gbt = (conv / "all.gbt.txt").read_text(encoding="utf-8")
    apa = (conv / "all.apa.txt").read_text(encoding="utf-8")
    if "[J]" not in gbt or "DOI:" not in gbt:
        fail("GB/T conversion did not produce journal typemark or DOI", failures)
    if "(" not in apa or "https://doi.org/" not in apa:
        fail("APA conversion did not produce author-year or DOI URL form", failures)
    if "10.9999/invented" in endnote_bib + cnki_bib + gbt + apa:
        fail("conversion invented a DOI", failures)

    # ---------- DOI verification (offline, honest) ----------
    ver_dir = tmp_parent / "verify"
    ver_dir.mkdir(exist_ok=True)
    run([
        sys.executable, str(scripts / "verify_sources.py"),
        "--library", str(work / "library.dedup.bib"),
        "--out-dir", str(ver_dir),
        "--network", "off",
    ])
    ver = json.loads((ver_dir / "verification.json").read_text(encoding="utf-8"))
    if ver.get("network_mode") != "off":
        fail(f"offline verification used network mode {ver.get('network_mode')}", failures)
    if (ver.get("counts") or {}).get("verified", 0) != 0:
        fail("offline mode must not mark records as verified", failures)
    if any(r.get("doi") == "10.9999/invented" for r in ver.get("records") or []):
        fail("verification invented a DOI", failures)
    # invalid format fixture
    bad_bib = tmp_parent / "bad-doi.bib"
    bad_bib.write_text(
        "@article{BadDoi,\n  author={Doe, Jane},\n  title={X},\n  year={2020},\n  doi={not-a-doi}\n}\n",
        encoding="utf-8",
    )
    bad_dir = tmp_parent / "verify-bad"
    bad_dir.mkdir(exist_ok=True)
    run([
        sys.executable, str(scripts / "verify_sources.py"),
        "--library", str(bad_bib),
        "--out-dir", str(bad_dir),
        "--network", "off",
    ])
    bad_ver = json.loads((bad_dir / "verification.json").read_text(encoding="utf-8"))
    if (bad_ver.get("counts") or {}).get("invalid_format", 0) < 1:
        fail("invalid DOI syntax was not reported", failures)
    if "doi = {10." in bad_bib.read_text(encoding="utf-8") and "not-a-doi" not in bad_bib.read_text(encoding="utf-8"):
        fail("verification overwrote the library DOI", failures)

    # ---------- office zip+XML ----------
    docx_path = tmp_parent / "sample.docx"
    make_minimal_docx(docx_path, [
        "多孔碳材料因比表面积高，常被用作载体[1]。",
        "该催化剂的选择性据说极高。",
    ])
    extracted = tmp_parent / "sample.extracted.md"
    report_path = tmp_parent / "docx-report.json"
    run([
        sys.executable, str(scripts / "office_io.py"),
        "--input", str(docx_path),
        "--extract", str(extracted),
        "--report", str(report_path),
    ])
    extracted_text = extracted.read_text(encoding="utf-8")
    if "该催化剂的选择性据说极高。" not in extracted_text or "常被用作载体[1]" not in extracted_text:
        fail("docx extraction missed example paragraphs", failures)
    repl = tmp_parent / "docx-replacements.json"
    repl.write_text(
        json.dumps([["该催化剂的选择性据说极高。", "该催化剂的选择性据说极高。"]], ensure_ascii=False),
        encoding="utf-8",
    )
    # write back a citekey on the first paragraph
    repl.write_text(
        json.dumps([["多孔碳材料因比表面积高，常被用作载体[1]。", "多孔碳材料因比表面积高，常被用作载体[@Chen2020]。"]], ensure_ascii=False),
        encoding="utf-8",
    )
    written_docx = tmp_parent / "sample.citekeys.docx"
    run([
        sys.executable, str(scripts / "office_io.py"),
        "--input", str(docx_path),
        "--extract", str(tmp_parent / "sample.extracted2.md"),
        "--out-docx", str(written_docx),
        "--replace-json", str(repl),
        "--report", str(tmp_parent / "docx-writeback.json"),
    ])
    back = run([
        sys.executable, str(scripts / "office_io.py"),
        "--input", str(written_docx),
        "--extract", str(tmp_parent / "sample.after.md"),
    ])
    after_docx = (tmp_parent / "sample.after.md").read_text(encoding="utf-8")
    if "[@Chen2020]" not in after_docx:
        fail("docx write-back did not persist the citekey mark", failures)
    if "该催化剂的选择性据说极高。" not in after_docx:
        fail("docx write-back dropped the uncited sentence", failures)

    # ---------- write_result contract ----------
    demo_input = tmp_parent / "demo-input"
    demo_output = tmp_parent / "demo-output"
    demo_input.mkdir()
    demo_output.mkdir()
    case = {
        "case_id": "example-not-official",
        "output_contract": {
            "case_id": "",
            "status": "",
            "sources": [],
            "uncertainty": [],
            "change_records": [],
            "official_placeholder": "keep-me",
        },
    }
    (demo_input / "case.json").write_text(json.dumps(case, ensure_ascii=False, indent=2), encoding="utf-8")
    (demo_input / "task.md").write_text("# 示例任务（不是正式案例）\n\n使用 sample 稿件做编号同步。\n", encoding="utf-8")
    shutil.copy2(manuscript, demo_input / "sample_manuscript.md")
    shutil.copy2(library, demo_input / "sample_library.bib")
    prep = run([
        sys.executable, str(scripts / "prepare_workspace.py"),
        "--input-dir", str(demo_input),
        "--work-dir", str(tmp_parent / "demo-work"),
    ])
    print(prep.stdout.strip())
    draft_result = {
        "status": "success",
        "sources": [{"kind": "example", "path": "examples/sample_library.bib"}],
        "uncertainty": [],
        "change_records": ["example self-check only"],
        "outputs": {"manuscript_numbered": "manuscript.numbered.md"},
        "self_check": {"example_only": True},
        "limits": "",
    }
    draft_path = tmp_parent / "demo-work" / "result.draft.json"
    draft_path.write_text(json.dumps(draft_result, ensure_ascii=False, indent=2), encoding="utf-8")
    written = run([
        sys.executable, str(scripts / "write_result.py"),
        "--case", str(demo_input / "case.json"),
        "--draft", str(draft_path),
        "--out", str(demo_output / "result.json"),
    ])
    print(written.stdout.strip())
    result = json.loads((demo_output / "result.json").read_text(encoding="utf-8"))
    if result.get("case_id") != "example-not-official":
        fail(f"write_result.py lost or invented case_id: {result.get('case_id')!r}", failures)
    if result.get("official_placeholder") != "keep-me":
        fail("official output_contract field official_placeholder was dropped", failures)
    if result.get("status") != "success":
        fail("draft status was not copied into result.json", failures)

    empty_case = tmp_parent / "empty-case.json"
    empty_case.write_text("{}", encoding="utf-8")
    empty_out = tmp_parent / "empty-result.json"
    run([
        sys.executable, str(scripts / "write_result.py"),
        "--case", str(empty_case),
        "--out", str(empty_out),
    ])
    empty_result = json.loads(empty_out.read_text(encoding="utf-8"))
    if empty_result.get("case_id"):
        fail(f"missing case_id was invented: {empty_result.get('case_id')!r}", failures)

    # ---------- pipeline: happy path with simulated agent completion ----------
    pipe_in = tmp_parent / "pipe-input"
    pipe_work = tmp_parent / "pipe-work"
    pipe_out = tmp_parent / "pipe-out"
    if pipe_in.exists():
        shutil.rmtree(pipe_in)
    pipe_in.mkdir()
    shutil.copy2(manuscript, pipe_in / "sample_manuscript.md")
    shutil.copy2(library, pipe_in / "sample_library.bib")
    (pipe_in / "case.json").write_text(json.dumps(case, ensure_ascii=False, indent=2), encoding="utf-8")
    (pipe_in / "task.md").write_text("# 示例任务（不是正式案例）\n\n按 GB/T 7714 顺序编码制整理引用。\n", encoding="utf-8")
    run([
        sys.executable, str(scripts / "run_pipeline.py"),
        "--skill-root", str(root),
        "--input-dir", str(pipe_in),
        "--work-dir", str(pipe_work),
        "--output-dir", str(pipe_out),
        "--stage", "prepare",
        "--network", "off",
        "--no-write-result",
    ])
    sm_path = pipe_work / "source_map.draft.json"
    if not sm_path.is_file():
        fail("pipeline prepare did not write source_map.draft.json", failures)
    else:
        sm = json.loads(sm_path.read_text(encoding="utf-8"))
        # Simulated agent judgment on the example only: confirm library cites, leave unsourced claim uncited.
        sm["agent_completed"] = True
        sm["note"] = "示例中的 Agent 判断（不是正式案例）：保留已有库内引用，不给“选择性据说极高”补造文献。"
        for c in sm.get("claims") or []:
            if "选择性据说极高" in (c.get("excerpt") or ""):
                c["suggested_keys"] = []
                c["match_status"] = "unsourced_no_candidate"
                c["agent_decision"] = "leave_uncited"
        (pipe_work / "source_map.json").write_text(json.dumps(sm, ensure_ascii=False, indent=2), encoding="utf-8")
    fin = run([
        sys.executable, str(scripts / "run_pipeline.py"),
        "--skill-root", str(root),
        "--input-dir", str(pipe_in),
        "--work-dir", str(pipe_work),
        "--output-dir", str(pipe_out),
        "--stage", "finalize",
        "--network", "off",
        "--write-result",
    ])
    print(fin.stdout.strip())
    if not (pipe_out / "result.json").is_file():
        fail("pipeline finalize did not write result.json", failures)
    else:
        pipe_result = json.loads((pipe_out / "result.json").read_text(encoding="utf-8"))
        if pipe_result.get("case_id") != "example-not-official":
            fail(f"pipeline lost or invented case_id: {pipe_result.get('case_id')!r}", failures)
        if pipe_result.get("official_placeholder") != "keep-me":
            fail("pipeline dropped official_placeholder", failures)
        if pipe_result.get("status") != "success":
            fail(f"pipeline example path status={pipe_result.get('status')!r} limits={pipe_result.get('limits')!r}", failures)
        metrics = pipe_result.get("metrics") or {}
        if not (pipe_out / "metrics.json").is_file() and not metrics:
            fail("pipeline did not write before/after metrics", failures)
        metrics = metrics or json.loads((pipe_out / "metrics.json").read_text(encoding="utf-8"))
        after = metrics.get("after") or {}
        if after.get("merges_applied") != 2:
            fail(f"metrics.after.merges_applied expected 2, got {after.get('merges_applied')}", failures)
        if after.get("numbering_continuous") is not True:
            fail("metrics should show continuous numbering after sync", failures)
        if after.get("unsourced_claim_like_remaining", 0) < 1:
            fail("metrics should still count the unsourced example claim", failures)
        if not (pipe_out / "source_map.json").is_file() or not (pipe_out / "changelog.md").is_file() or not (pipe_out / "review_flags.md").is_file():
            fail("pipeline finalize missing source_map, changelog, or review_flags", failures)
        numbered_p = (pipe_out / "manuscript.numbered.md").read_text(encoding="utf-8")
        if "该催化剂的选择性据说极高[" in numbered_p:
            fail("pipeline inserted a citation on the unsourced example claim", failures)

    # ---------- pipeline: failed/partial path ----------
    broken_in = tmp_parent / "broken-input"
    broken_work = tmp_parent / "broken-work"
    broken_out = tmp_parent / "broken-out"
    if broken_in.exists():
        shutil.rmtree(broken_in)
    broken_in.mkdir()
    shutil.copy2(examples / "broken_library.bib", broken_in / "library.bib")
    (broken_in / "case.json").write_text(
        json.dumps({"case_id": "example-broken-not-official", "output_contract": {"case_id": "", "status": ""}}, ensure_ascii=False),
        encoding="utf-8",
    )
    (broken_in / "task.md").write_text("# 示例失败路径（不是正式案例）\n", encoding="utf-8")
    broken_run = run_allow_fail([
        sys.executable, str(scripts / "run_pipeline.py"),
        "--skill-root", str(root),
        "--input-dir", str(broken_in),
        "--work-dir", str(broken_work),
        "--output-dir", str(broken_out),
        "--stage", "all",
        "--network", "off",
        "--write-result",
    ])
    print(broken_run.stdout.strip())
    if not (broken_out / "result.json").is_file():
        fail("broken example path did not write an early partial result.json", failures)
    else:
        br = json.loads((broken_out / "result.json").read_text(encoding="utf-8"))
        if br.get("case_id") != "example-broken-not-official":
            fail(f"broken path lost or invented case_id: {br.get('case_id')!r}", failures)
        if br.get("status") not in {"partial", "failed"}:
            fail(f"broken path should be partial or failed, got {br.get('status')!r}", failures)
        if not str(br.get("limits") or "").strip():
            fail("broken path result.json has empty limits", failures)
        if "10.9999/invented" in json.dumps(br, ensure_ascii=False):
            fail("broken path invented a DOI", failures)
    if not (broken_out / "review_flags.md").is_file():
        fail("broken path did not write review_flags.md", failures)
    else:
        flags_txt = (broken_out / "review_flags.md").read_text(encoding="utf-8")
        if "未找到稿件" not in flags_txt:
            fail("broken path flags should mention the missing manuscript", failures)
    dedup_broken = json.loads((broken_out / "dedup_report.json").read_text(encoding="utf-8")) if (broken_out / "dedup_report.json").is_file() else {}
    if not dedup_broken.get("parse_error") and dedup_broken.get("input_count") not in {0, None}:
        fail(f"broken library should not parse as a normal library, got {dedup_broken}", failures)

    if failures:
        print("SELF-CHECK FAILED (example data only):")
        for item in failures:
            print(" - " + item)
        return 1
    print("SELF-CHECK PASSED (example data only; not an official contest case).")
    print(f"numbered preview: {out / 'manuscript.numbered.md'}")
    print(f"editable manuscript: {out / 'manuscript.editable.md'}")
    print(f"pipeline metrics: {pipe_out / 'metrics.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
