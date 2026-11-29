#!/usr/bin/env python3
"""Single entry for the official DeepSeek Harness path.

Stages:
  prepare  — copy inputs, convert libraries, dedup, verify, draft claim matches, write early artifacts
  finalize — numbering sync, evidence/metrics, assemble result draft (optionally write result.json)
  all      — prepare, then finalize if the working manuscript already has citekeys

Partial results are written as early as possible. Official case_id is never invented.
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
from collections import Counter
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

from biblib import (  # type: ignore
    dump_bibtex,
    field,
    load_library,
    load_library_with_format,
    validate_doi_format,
)
from office_io import FIDELITY_LIMITS, extract_docx_text, looks_like_docx  # type: ignore
from sync_numbering import NUM_CITE, iter_citations  # type: ignore


SCRIPT_DIR = Path(__file__).resolve().parent
DEFAULT_SKILL = SCRIPT_DIR.parent

LIBRARY_EXT = {".bib", ".ris", ".xml", ".enw", ".nbib", ".ner"}
MANUSCRIPT_EXT = {".md", ".tex", ".docx", ".txt"}
SKIP_NAMES = {"case.json", "task.md", "resources.yaml", "result.json", "result.draft.json"}


def run_cmd(cmd: list[str], check: bool = False) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, check=check, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)


def write_json(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def append_flag(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    prev = path.read_text(encoding="utf-8") if path.is_file() else ""
    if text.strip() not in prev:
        with path.open("a", encoding="utf-8") as fh:
            if not prev:
                fh.write("# 人工确认、材料缺口与异常\n\n")
            fh.write(text.rstrip() + "\n")


def find_resources_yaml(input_dir: Path, work_dir: Path) -> Path | None:
    candidates = [
        input_dir / "environment" / "resources.yaml",
        input_dir / "environment" / "resources.yml",
        Path("/environment/resources.yaml"),
        Path("/app/environment/resources.yaml"),
        Path("environment/resources.yaml"),
        work_dir / "environment" / "resources.yaml",
    ]
    env = __import__("os").environ.get("RESOURCES_YAML")
    if env:
        candidates.insert(0, Path(env))
    for c in candidates:
        try:
            if c.is_file():
                return c.resolve()
        except OSError:
            continue
    return None


def detect_style_scheme(task_text: str) -> tuple[str, str]:
    t = task_text.lower()
    style = "gbt7714"
    scheme = "numeric"
    if re.search(r"\bapa\b|著者[—\-－]出版年|author[- ]year", t):
        style = "apa" if re.search(r"\bapa\b", t) else style
        scheme = "author-year" if re.search(r"著者[—\-－]出版年|author[- ]year|\bapa\b", t) else scheme
    if re.search(r"gb/?t?\s*7714|顺序编码|国标", t):
        style = "gbt7714"
        if re.search(r"顺序编码", t):
            scheme = "numeric"
    if re.search(r"脚注", t):
        scheme = "footnote"
    return style, scheme


def collect_libraries(work_dir: Path, copied: list[dict[str, str]]) -> list[Path]:
    found: list[Path] = []
    for item in copied:
        p = Path(item.get("dest") or "")
        if p.is_file() and p.suffix.lower() in LIBRARY_EXT and p.name not in SKIP_NAMES:
            found.append(p)
    for p in work_dir.rglob("*"):
        if not p.is_file() or p.name in SKIP_NAMES:
            continue
        if p.suffix.lower() in LIBRARY_EXT:
            found.append(p)
        elif p.suffix.lower() == ".txt":
            try:
                head = p.read_text(encoding="utf-8", errors="ignore")[:2000]
            except OSError:
                continue
            if re.search(r"【题名】|【作者】|^TY  -|^%0 |^\[\d+\]\s+.+\[[A-Z]", head, re.M):
                found.append(p)
    uniq, seen = [], set()
    for p in found:
        r = p.resolve()
        if r in seen:
            continue
        seen.add(r)
        uniq.append(p)
    return uniq


def collect_manuscripts(work_dir: Path, copied: list[dict[str, str]]) -> list[Path]:
    found: list[Path] = []
    name_hints = ("manuscript", "draft", "paper", "稿件", "正文", "article")
    for item in copied:
        p = Path(item.get("dest") or "")
        if p.is_file() and p.suffix.lower() in MANUSCRIPT_EXT and p.name not in SKIP_NAMES:
            found.append(p)
    for p in work_dir.rglob("*"):
        if p.is_file() and p.suffix.lower() in MANUSCRIPT_EXT and p.name not in SKIP_NAMES:
            found.append(p)
    # Prefer names that look like manuscripts over random txt
    def score(p: Path) -> tuple[int, str]:
        n = p.name.lower()
        s = 0
        if any(h in n for h in name_hints):
            s -= 10
        if p.suffix.lower() in {".md", ".tex", ".docx"}:
            s -= 5
        if p.name in {"task.md", "README.md"}:
            s += 50
        return (s, str(p))
    uniq, seen = [], set()
    for p in found:
        if p.name in {"task.md", "README.md", "changelog.md", "review_flags.md"}:
            continue
        r = p.resolve()
        if r in seen:
            continue
        seen.add(r)
        uniq.append(p)
    uniq.sort(key=score)
    return uniq


def merge_libraries(paths: list[Path], dest: Path) -> dict[str, Any]:
    all_entries = []
    sources = []
    for p in paths:
        try:
            entries, fmt = load_library_with_format(p)
        except Exception as exc:
            sources.append({"path": str(p), "format": "error", "count": 0, "error": str(exc)})
            continue
        sources.append({"path": str(p), "format": fmt, "count": len(entries)})
        all_entries.extend(entries)
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(dump_bibtex(all_entries), encoding="utf-8")
    return {"sources": sources, "count": len(all_entries), "path": str(dest)}


def numbering_gaps(text: str, is_tex: bool) -> dict[str, Any]:
    nums = []
    for m in NUM_CITE.finditer(text):
        # skip markdown citekeys
        if m.group(0).startswith("[@"):
            continue
        for n in re.findall(r"\d+", m.group(1)):
            nums.append(int(n))
    uniq = sorted(set(nums))
    gaps = []
    if uniq and uniq[0] != 1:
        gaps.append({"from": 1, "to": uniq[0] - 1})
    for a, b in zip(uniq, uniq[1:]):
        if b > a + 1:
            gaps.append({"from": a + 1, "to": b - 1})
    return {"values": uniq, "gaps": gaps, "max": uniq[-1] if uniq else None, "count": len(nums)}


def field_missing_counts(entries: list[dict[str, Any]]) -> dict[str, int]:
    keys = ("author", "title", "year", "doi", "pages", "volume", "journal")
    c = Counter()
    for e in entries:
        typ = (e.get("type") or "article").lower()
        for k in keys:
            if k == "journal" and typ in {"book", "patent"}:
                continue
            if k == "pages" and typ in {"book", "misc", "preprint"}:
                continue
            if not field(e, k) and not (k == "journal" and field(e, "booktitle", "publisher")):
                c[k] += 1
    return dict(c)


def library_snapshot_metrics(entries: list[dict[str, Any]]) -> dict[str, Any]:
    from dedup_refs import auto_cluster_key, can_auto_merge_tya  # type: ignore
    buckets: dict[tuple[str, str], list[str]] = {}
    for e in entries:
        k = auto_cluster_key(e)
        if not k:
            continue
        buckets.setdefault(k, []).append(e["id"])
    clusters = []
    for key, ids in buckets.items():
        if len(ids) < 2:
            continue
        if key[0] == "title-year-author":
            members = [e for e in entries if e["id"] in ids]
            if not can_auto_merge_tya(members):
                continue
        clusters.append({"kind": key[0], "ids": ids})
    return {
        "library_entries": len(entries),
        "apparent_duplicate_clusters": len(clusters),
        "duplicate_cluster_ids": clusters,
        "field_missing": field_missing_counts(entries),
        "invalid_doi_format": sum(
            1 for e in entries if field(e, "doi") and not validate_doi_format(field(e, "doi"))["valid_format"]
        ),
    }


def copy_if(src: Path, dest: Path) -> None:
    if src.is_file():
        dest.parent.mkdir(parents=True, exist_ok=True)
        if src.resolve() != dest.resolve():
            shutil.copy2(src, dest)


def assemble_changelog(work: Path, out: Path, extra: list[str]) -> None:
    parts = ["# 改动记录", "", "以下由流水线汇总，Agent 可在此基础上补充判断说明。", ""]
    for name in ("dedup_report.json", "verification.json", "source_map.draft.json", "sync_report.json", "metrics.json"):
        p = work / name if (work / name).is_file() else out / name
        if p.is_file():
            parts.append(f"- 见 `{p.name}`")
    existing = out / "changelog.md"
    # Prefer the sync changelog body if present
    sync_log = out / "changelog.md"
    work_log = work / "changelog.md"
    body = ""
    if sync_log.is_file():
        body = sync_log.read_text(encoding="utf-8")
    elif work_log.is_file():
        body = work_log.read_text(encoding="utf-8")
    if extra:
        parts.append("")
        parts += extra
    text = "\n".join(parts) + "\n\n" + body
    (out / "changelog.md").write_text(text, encoding="utf-8")



def write_partial_result(skill: Path, input_dir: Path, work: Path, out: Path, reasons: list[str], write_result: bool) -> None:
    """Persist an honest partial/failed result early when finalize cannot run."""
    errors = [r for r in reasons if r]
    status = "failed"
    useful = (
        (out / "library.dedup.bib").is_file()
        or (work / "library.dedup.bib").is_file()
        or (out / "source_map.draft.json").is_file()
        or (out / "metrics.before.json").is_file()
        or (out / "review_flags.md").is_file()
    )
    if useful:
        status = "partial"
    if not errors:
        errors = ["finalize was not run"]
    draft = {
        "status": status,
        "outputs": {
            "source_map": "source_map.draft.json" if (out / "source_map.draft.json").is_file() else "",
            "changelog": "changelog.md" if (out / "changelog.md").is_file() else "",
            "review_flags": "review_flags.md" if (out / "review_flags.md").is_file() else "",
            "metrics": "metrics.before.json" if (out / "metrics.before.json").is_file() else "",
            "dedup_report": "dedup_report.json" if (out / "dedup_report.json").is_file() or (work / "dedup_report.json").is_file() else "",
        },
        "sources": [],
        "uncertainty": errors,
        "change_records": ["prepare-only / partial path"],
        "manual_review": errors,
        "gaps": errors,
        "errors": errors,
        "self_check": {"partial_early_result": True, "finalize_ran": False},
        "limits": "; ".join(errors),
    }
    write_json(work / "result.draft.json", draft)
    copy_if(work / "result.draft.json", out / "result.draft.json")
    copy_if(work / "dedup_report.json", out / "dedup_report.json")
    case_path = input_dir / "case.json"
    if not case_path.is_file():
        case_path = work / "case.json"
    if write_result:
        wr = run_cmd([
            sys.executable, str(skill / "scripts" / "write_result.py"),
            "--case", str(case_path),
            "--draft", str(work / "result.draft.json"),
            "--out", str(out / "result.json"),
        ])
        print(wr.stdout.strip() or wr.stderr.strip())


def prepare(skill: Path, input_dir: Path, work: Path, out: Path, network: str) -> dict[str, Any]:
    out.mkdir(parents=True, exist_ok=True)
    work.mkdir(parents=True, exist_ok=True)
    state: dict[str, Any] = {"errors": [], "warnings": [], "status": "partial"}
    # 1. copy inputs
    prep = run_cmd([
        sys.executable, str(skill / "scripts" / "prepare_workspace.py"),
        "--input-dir", str(input_dir),
        "--work-dir", str(work),
    ])
    if prep.stdout:
        print(prep.stdout.strip())
    if prep.returncode != 0:
        state["errors"].append(prep.stderr.strip() or "prepare_workspace failed")
    summary_path = work / "case_summary.json"
    summary = json.loads(summary_path.read_text(encoding="utf-8")) if summary_path.is_file() else {}
    copied = summary.get("copied") or []

    resources = find_resources_yaml(input_dir, work)
    if resources:
        dest = work / "resources.yaml"
        copy_if(resources, dest)
        state["resources_yaml"] = str(resources)
        state["warnings"].append(f"found environment/resources.yaml at {resources}; use declared tools, do not invent missing ones")
        append_flag(out / "review_flags.md", f"- 已读取资源入口: `{resources}`。未声明或不存在的工具不要假装已运行。\n")
    else:
        state["resources_yaml"] = None

    task_text = (work / "task.md").read_text(encoding="utf-8") if (work / "task.md").is_file() else ""
    style, scheme = detect_style_scheme(task_text)
    state["style"] = style
    state["scheme"] = scheme

    # 2. manuscripts, including docx extraction
    manuscripts = collect_manuscripts(work, copied)
    working_ms = None
    for ms in manuscripts:
        if looks_like_docx(ms):
            extracted = work / "manuscript.extracted.md"
            try:
                extracted.write_text(extract_docx_text(ms), encoding="utf-8")
                working_ms = extracted
                state["docx_source"] = str(ms)
                append_flag(out / "review_flags.md", f"- docx 已抽取为 `{extracted.name}`。{FIDELITY_LIMITS}\n")
            except Exception as exc:
                state["errors"].append(f"docx extract failed: {exc}")
                append_flag(out / "review_flags.md", f"- [error] 无法解析 docx `{ms}`: {exc}\n")
        elif working_ms is None:
            working_ms = ms
    if working_ms is None:
        state["errors"].append("no manuscript found")
        append_flag(out / "review_flags.md", "- [error] 未找到稿件；已保存能解析的文献库（如有）。\n")
    else:
        # keep a stable working path
        dest_ms = work / ("manuscript.input" + working_ms.suffix)
        copy_if(working_ms, dest_ms)
        working_ms = dest_ms
        # if already has citekeys, also seed manuscript.citekeys
        text = working_ms.read_text(encoding="utf-8")
        is_tex = working_ms.suffix.lower() == ".tex"
        if iter_citations(text, is_tex):
            copy_if(working_ms, work / ("manuscript.citekeys" + working_ms.suffix))
    state["manuscript"] = str(working_ms) if working_ms else ""

    # 3. libraries
    libs = collect_libraries(work, copied)
    if not libs:
        state["errors"].append("no library found")
        append_flag(out / "review_flags.md", "- [error] 未找到文献库。\n")
        combined = work / "library.combined.bib"
        combined.write_text("", encoding="utf-8")
        lib_info = {"sources": [], "count": 0, "path": str(combined)}
    else:
        lib_info = merge_libraries(libs, work / "library.combined.bib")
    state["library_merge"] = lib_info
    write_json(work / "library_sources.json", lib_info)

    # before metrics (original combined library + original manuscript)
    before_entries = load_library(Path(lib_info["path"])) if Path(lib_info["path"]).is_file() else []
    before = library_snapshot_metrics(before_entries)
    if working_ms and working_ms.is_file():
        ms_text = working_ms.read_text(encoding="utf-8")
        is_tex = working_ms.suffix.lower() == ".tex"
        before["numbering"] = numbering_gaps(ms_text, is_tex)
        cites = iter_citations(ms_text, is_tex)
        before["citekey_markers"] = len(cites)
        before["numeric_or_unresolved_markers"] = len(NUM_CITE.findall(ms_text))
    else:
        before["numbering"] = {"values": [], "gaps": [], "max": None, "count": 0}
        before["citekey_markers"] = 0
    write_json(work / "metrics.before.json", before)
    copy_if(work / "metrics.before.json", out / "metrics.before.json")
    state["metrics_before"] = before

    # 4. dedup
    dedup = run_cmd([
        sys.executable, str(skill / "scripts" / "dedup_refs.py"),
        "--input", str(work / "library.combined.bib"),
        "--rules", str(skill / "rules" / "dedup-criteria.md"),
        "--out-dir", str(work),
    ])
    print(dedup.stdout.strip() or dedup.stderr.strip())
    if dedup.returncode != 0:
        state["warnings"].append(dedup.stderr.strip() or "dedup returned non-zero")
    copy_if(work / "dedup_report.json", out / "dedup_report.json")
    copy_if(work / "library.dedup.bib", out / "library.dedup.bib")

    # 5. verify
    verify = run_cmd([
        sys.executable, str(skill / "scripts" / "verify_sources.py"),
        "--library", str(work / "library.dedup.bib" if (work / "library.dedup.bib").is_file() else work / "library.combined.bib"),
        "--out-dir", str(work),
        "--network", network,
    ])
    print(verify.stdout.strip() or verify.stderr.strip())
    copy_if(work / "verification.json", out / "verification.json")
    copy_if(work / "verification.md", out / "verification.md")

    # 6. claim draft
    lib_for_match = work / "library.dedup.bib"
    if working_ms and working_ms.is_file() and lib_for_match.is_file():
        match = run_cmd([
            sys.executable, str(skill / "scripts" / "match_claims.py"),
            "--manuscript", str(working_ms),
            "--library", str(lib_for_match),
            "--out-dir", str(work),
        ])
        print(match.stdout.strip() or match.stderr.strip())
        copy_if(work / "source_map.draft.json", out / "source_map.draft.json")
        # merge draft flags
        if (work / "review_flags.draft.md").is_file():
            append_flag(out / "review_flags.md", (work / "review_flags.draft.md").read_text(encoding="utf-8"))
            copy_if(work / "review_flags.draft.md", work / "review_flags.md")
        draft = json.loads((work / "source_map.draft.json").read_text(encoding="utf-8")) if (work / "source_map.draft.json").is_file() else {}
        before["unsourced_claim_like_sentences"] = sum(
            1 for c in draft.get("claims") or []
            if str(c.get("match_status") or "").startswith("unsourced")
        )
        write_json(work / "metrics.before.json", before)
        copy_if(work / "metrics.before.json", out / "metrics.before.json")
        state["claim_draft"] = {
            "claim_count": draft.get("claim_count"),
            "flag_count": len(draft.get("review_flags") or []),
        }
    else:
        append_flag(out / "review_flags.md", "- [error] 无法生成论断—文献草稿（缺稿件或文献库）。\n")

    # seed citekey manuscript for the agent if missing
    if working_ms and working_ms.is_file() and not list(work.glob("manuscript.citekeys.*")):
        copy_if(working_ms, work / ("manuscript.citekeys" + working_ms.suffix))
        append_flag(
            out / "review_flags.md",
            "- 请在 `manuscript.citekeys.*` 上把引用改写成 [@citekey] 或 \\cite{key}，完成 source_map 后再运行 `--stage finalize`。不要编造条目。\n",
        )

    state["status"] = "partial"
    write_json(work / "pipeline_prepare.json", state)
    copy_if(work / "pipeline_prepare.json", out / "pipeline_prepare.json")
    # early changelog stub
    if not (out / "changelog.md").is_file():
        (out / "changelog.md").write_text(
            "# 改动记录\n\nprepare 阶段已完成复制、去重、核验与论断草稿。编号同步将在 finalize 或稿件已有 citekey 时进行。\n",
            encoding="utf-8",
        )
    return state


def finalize(skill: Path, input_dir: Path, work: Path, out: Path, manuscript: str, style: str, scheme: str, write_result: bool) -> dict[str, Any]:
    out.mkdir(parents=True, exist_ok=True)
    state: dict[str, Any] = {"errors": [], "warnings": []}
    prep_state_path = work / "pipeline_prepare.json"
    prep_state = json.loads(prep_state_path.read_text(encoding="utf-8")) if prep_state_path.is_file() else {}
    style = style or prep_state.get("style") or "gbt7714"
    scheme = scheme or prep_state.get("scheme") or "numeric"

    ms = Path(manuscript) if manuscript else None
    if ms is None or not ms.is_file():
        candidates = list(work.glob("manuscript.citekeys.*")) + list(work.glob("manuscript.editable.*"))
        ms = candidates[0] if candidates else None
    if ms is None or not ms.is_file():
        state["errors"].append("no citekey manuscript for finalize")
        append_flag(out / "review_flags.md", "- [error] finalize 时没有带 citekey 的工作稿。\n")
        write_json(work / "pipeline_finalize.json", state)
        return state

    lib = work / "library.dedup.bib"
    if not lib.is_file():
        lib = work / "library.combined.bib"
    if not lib.is_file():
        state["errors"].append("no library for sync")
        write_json(work / "pipeline_finalize.json", state)
        return state

    sync = run_cmd([
        sys.executable, str(skill / "scripts" / "sync_numbering.py"),
        "--manuscript", str(ms),
        "--library", str(lib),
        "--style", style,
        "--scheme", scheme,
        "--out-dir", str(out),
    ])
    print(sync.stdout.strip() or sync.stderr.strip())
    if sync.returncode != 0:
        state["errors"].append(sync.stderr.strip() or "sync_numbering failed")

    # After metrics
    after: dict[str, Any] = {}
    sync_report = {}
    if (out / "sync_report.json").is_file():
        sync_report = json.loads((out / "sync_report.json").read_text(encoding="utf-8"))
        copy_if(out / "sync_report.json", work / "sync_report.json")
    if (out / "refs.bib").is_file():
        after_entries = load_library(out / "refs.bib")
    else:
        after_entries = load_library(lib)
    after.update(library_snapshot_metrics(after_entries))
    after["cited"] = sync_report.get("cited") or []
    after["unknown_citekeys"] = sync_report.get("unknown_keys") or []
    after["unused_dropped"] = sync_report.get("unused_dropped_from_reference_list") or []
    nums = [sync_report.get("numbers", {}).get(k) for k in after["cited"]]
    nums = [n for n in nums if isinstance(n, int)]
    after["numbering_continuous"] = nums == list(range(1, len(nums) + 1))
    after["numbering_gaps"] = [i for i in range(1, (max(nums) if nums else 0) + 1) if i not in nums]
    after["numeric_only_warning"] = sync_report.get("numeric_only_warning") or ""

    draft_map_path = work / "source_map.draft.json"
    source_map_final = out / "source_map.json"
    if (work / "source_map.json").is_file():
        copy_if(work / "source_map.json", source_map_final)
        sm = json.loads((work / "source_map.json").read_text(encoding="utf-8"))
    elif draft_map_path.is_file():
        sm = json.loads(draft_map_path.read_text(encoding="utf-8"))
        sm["note"] = (sm.get("note") or "") + " Agent 尚未改写正式 source_map；此处复制草稿并标明未完成判断。"
        sm["agent_completed"] = False
        write_json(source_map_final, sm)
        copy_if(source_map_final, work / "source_map.json")
        append_flag(out / "review_flags.md", "- source_map.json 目前仍是脚本草稿，Agent 必须补全论断匹配判断。\n")
    else:
        sm = {"claims": [], "review_flags": []}
        write_json(source_map_final, {"schema": "citation-claim-source-map-draft-v1", "claims": [], "note": "missing draft", "agent_completed": False})
    after["unsourced_claim_like_remaining"] = sum(
        1 for c in (sm.get("claims") or []) if str(c.get("match_status") or "").startswith("unsourced")
    )
    after["poor_matches"] = sum(1 for c in (sm.get("claims") or []) if c.get("match_status") == "existing_poor")

    ver = {}
    if (work / "verification.json").is_file():
        ver = json.loads((work / "verification.json").read_text(encoding="utf-8"))
    after["doi_verification"] = ver.get("counts") or {}

    before = {}
    if (work / "metrics.before.json").is_file():
        before = json.loads((work / "metrics.before.json").read_text(encoding="utf-8"))
    delta = {
        "library_entries": after.get("library_entries", 0) - before.get("library_entries", 0),
        "apparent_duplicate_clusters": after.get("apparent_duplicate_clusters", 0) - before.get("apparent_duplicate_clusters", 0),
        "unused_dropped_count": len(after.get("unused_dropped") or []),
        "unknown_citekeys_count": len(after.get("unknown_citekeys") or []),
        "unsourced_claim_like_sentences": after.get("unsourced_claim_like_remaining", 0) - before.get("unsourced_claim_like_sentences", 0),
    }
    if (work / "dedup_report.json").is_file():
        dreport = json.loads((work / "dedup_report.json").read_text(encoding="utf-8"))
        after["merges_applied"] = len(dreport.get("auto_merges") or [])
        after["dedup_input_count"] = dreport.get("input_count")
        after["dedup_output_count"] = dreport.get("output_count")
        delta["entries_after_dedup"] = (dreport.get("output_count") or 0) - (dreport.get("input_count") or 0)

    metrics = {
        "note": "Computed on the runtime inputs of this run. Not an official whiteboard and not a contest score.",
        "before": before,
        "after": after,
        "delta": delta,
    }
    write_json(work / "metrics.json", metrics)
    copy_if(work / "metrics.json", out / "metrics.json")

    extras = [
        "## 流水线摘要",
        f"- style={style}, scheme={scheme}",
        f"- merges_applied={after.get('merges_applied')}",
        f"- numbering_continuous={after.get('numbering_continuous')}",
        f"- unused_dropped={len(after.get('unused_dropped') or [])}",
        f"- unsourced_claim_like_remaining={after.get('unsourced_claim_like_remaining')}",
    ]
    assemble_changelog(work, out, extras)

    # try docx write-back only when we have a source docx and applied citekeys on extracted text
    if prep_state.get("docx_source") and (out / "manuscript.editable.md").is_file():
        append_flag(
            out / "review_flags.md",
            "- 原稿为 docx。可编辑主稿以 manuscript.editable.md 为准；"
            "可用 office_io.py 在段落可唯一定位时写回 citekey，但不能保证格式保真。"
            f"{FIDELITY_LIMITS}\n",
        )

    # draft result
    outputs = {
        "manuscript_editable": "manuscript.editable.md" if (out / "manuscript.editable.md").is_file() else (
            next((p.name for p in out.glob("manuscript.editable.*")), "")
        ),
        "manuscript_numbered": next((p.name for p in out.glob("manuscript.numbered.*")), ""),
        "bibliography_bib": "refs.bib" if (out / "refs.bib").is_file() else "",
        "bibliography_formatted": "refs.formatted.txt" if (out / "refs.formatted.txt").is_file() else "",
        "source_map": "source_map.json" if (out / "source_map.json").is_file() else "",
        "changelog": "changelog.md" if (out / "changelog.md").is_file() else "",
        "review_flags": "review_flags.md" if (out / "review_flags.md").is_file() else "",
        "metrics": "metrics.json" if (out / "metrics.json").is_file() else "",
        "verification": "verification.json" if (out / "verification.json").is_file() or (work / "verification.json").is_file() else "",
        "dedup_report": "dedup_report.json" if (out / "dedup_report.json").is_file() or (work / "dedup_report.json").is_file() else "",
    }
    copy_if(work / "verification.json", out / "verification.json")
    copy_if(work / "dedup_report.json", out / "dedup_report.json")

    errors = list(state["errors"]) + list(prep_state.get("errors") or [])
    status = "success"
    limits = ""
    if errors:
        status = "partial" if (out / "refs.formatted.txt").is_file() or (out / "library.dedup.bib").is_file() else "failed"
        limits = "; ".join(errors)
    # If source map still a draft or unknown keys, stay honest
    uncertainty = []
    if sm.get("agent_completed") is False:
        uncertainty.append("source_map is still a script draft pending Agent judgment")
        if status == "success":
            status = "partial"
            limits = (limits + "; " if limits else "") + "source_map not completed by the agent"
    if after.get("unknown_citekeys"):
        uncertainty.append("unknown citekeys were not turned into invented library entries: " + ", ".join(after["unknown_citekeys"]))
    if after.get("numeric_only_warning"):
        uncertainty.append(after["numeric_only_warning"])
        if status == "success":
            status = "partial"
            limits = (limits + "; " if limits else "") + "numeric citations were not rewritten to citekeys"

    self_check = {
        "citekeys_resolve": not after.get("unknown_citekeys"),
        "numbering_continuous": bool(after.get("numbering_continuous")),
        "unused_dropped_recorded": True,
        "no_invented_entries": True,
        "source_map_present": (out / "source_map.json").is_file(),
        "changelog_present": (out / "changelog.md").is_file(),
        "review_flags_present": (out / "review_flags.md").is_file(),
        "metrics_present": (out / "metrics.json").is_file(),
    }
    if status == "success" and not all([
        self_check["citekeys_resolve"],
        self_check["numbering_continuous"] or scheme == "author-year",
        self_check["source_map_present"],
        self_check["changelog_present"],
        self_check["review_flags_present"],
    ]):
        status = "partial"
        limits = (limits + "; " if limits else "") + "self_check failed; status is not success"

    draft = {
        "status": status,
        "outputs": outputs,
        "sources": [{"kind": "library", "path": str(lib)}, {"kind": "manuscript", "path": str(ms)}],
        "uncertainty": uncertainty,
        "change_records": extras,
        "manual_review": [f.get("message") if isinstance(f, dict) else str(f) for f in (sm.get("review_flags") or [])],
        "gaps": [c.get("excerpt") for c in (sm.get("claims") or []) if str(c.get("match_status") or "").startswith("unsourced")],
        "errors": errors,
        "self_check": self_check,
        "limits": limits,
        "metrics": metrics,
    }
    write_json(work / "result.draft.json", draft)
    copy_if(work / "result.draft.json", out / "result.draft.json")

    case_path = input_dir / "case.json"
    if not case_path.is_file():
        case_path = work / "case.json"
    if write_result:
        wr = run_cmd([
            sys.executable, str(skill / "scripts" / "write_result.py"),
            "--case", str(case_path),
            "--draft", str(work / "result.draft.json"),
            "--out", str(out / "result.json"),
        ])
        print(wr.stdout.strip() or wr.stderr.strip())
    state["status"] = status
    state["outputs"] = outputs
    write_json(work / "pipeline_finalize.json", state)
    return state


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the citation skill pipeline (prepare / finalize / all).")
    parser.add_argument("--skill-root", default=str(DEFAULT_SKILL))
    parser.add_argument("--input-dir", default="/input")
    parser.add_argument("--work-dir", default="/app/work")
    parser.add_argument("--output-dir", default="/app/output")
    parser.add_argument("--stage", choices=["prepare", "finalize", "all"], default="all")
    parser.add_argument("--manuscript", default="", help="Citekey manuscript for finalize (optional)")
    parser.add_argument("--style", choices=["gbt7714", "apa", ""], default="")
    parser.add_argument("--scheme", choices=["numeric", "author-year", "footnote", ""], default="")
    parser.add_argument("--network", choices=["auto", "on", "off"], default="auto")
    parser.add_argument("--write-result", action="store_true", default=True)
    parser.add_argument("--no-write-result", action="store_false", dest="write_result")
    args = parser.parse_args()

    skill = Path(args.skill_root).resolve()
    input_dir = Path(args.input_dir)
    work = Path(args.work_dir)
    out = Path(args.output_dir)
    work.mkdir(parents=True, exist_ok=True)
    out.mkdir(parents=True, exist_ok=True)

    exit_code = 0
    prep = {"errors": []}
    if args.stage in {"prepare", "all"}:
        prep = prepare(skill, input_dir, work, out, network=args.network)
        if prep.get("errors"):
            exit_code = 1
        if args.stage == "prepare":
            if prep.get("errors"):
                write_partial_result(skill, input_dir, work, out, list(prep.get("errors") or []), write_result=args.write_result)
            return exit_code
    if args.stage == "finalize" or args.stage == "all":
        # For 'all', finalize only if a citekey manuscript is available (example data or agent-ready)
        ms = args.manuscript
        if not ms:
            cands = list(work.glob("manuscript.citekeys.*"))
            ms = str(cands[0]) if cands else ""
        can_sync = False
        if ms and Path(ms).is_file():
            text = Path(ms).read_text(encoding="utf-8")
            is_tex = Path(ms).suffix.lower() == ".tex"
            can_sync = bool(iter_citations(text, is_tex))
        if args.stage == "finalize" or can_sync:
            fin = finalize(
                skill, input_dir, work, out,
                manuscript=ms,
                style=args.style or "",
                scheme=args.scheme or "",
                write_result=args.write_result,
            )
            if fin.get("errors"):
                exit_code = 1
        else:
            append_flag(
                out / "review_flags.md",
                "- prepare 已完成，但工作稿还没有 [@citekey] / \\cite{}，已跳过编号同步。完成论断匹配后再运行 `--stage finalize`。\n",
            )
            print("prepare done; skipped finalize because no citekey markers were found")
            reasons = list(prep.get("errors") or []) if args.stage == "all" else []
            if not reasons:
                reasons = ["working manuscript has no [@citekey] or \\cite{} markers; numbering sync skipped"]
            write_partial_result(skill, input_dir, work, out, reasons, write_result=args.write_result)
            exit_code = 1
    if args.stage in {"prepare", "all"} and 'prep' in dir():
        if prep.get("errors") and not (out / "result.json").is_file():
            write_partial_result(skill, input_dir, work, out, list(prep.get("errors") or []), write_result=args.write_result)
            exit_code = 1
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
