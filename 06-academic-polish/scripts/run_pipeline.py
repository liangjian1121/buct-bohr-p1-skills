#!/usr/bin/env python3
"""Prepare and finalize an academic-polish run under the Harbor contract.

Stages:
  prepare  – copy /input into /app/work, discover the manuscript, extract
             protected spans and a term inventory, write an early partial result
  finalize – compare the agent-polished text with the original, write the
             change log, review flags, metrics, polished manuscript, result.json

The scripts never invent official case_id values or scientific facts.
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
from pathlib import Path
from typing import Any

# Allow running as a script from any cwd.
SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import analysis  # noqa: E402
import guards  # noqa: E402
import text_io  # noqa: E402
import write_result  # noqa: E402


DEFAULT_SKILL = Path("/skills/weekly-skill")
PATH_EXT = (
    ".md", ".txt", ".tex", ".rst", ".text", ".latex", ".ltx",
    ".docx", ".doc", ".pdf", ".json", ".yaml", ".yml", ".html", ".htm", ".csv",
)
PATH_RE = re.compile(r"(?:/input/|/app/|/skills/|[A-Za-z0-9_./\-]+(?:%s))" % "|".join(re.escape(e) for e in PATH_EXT))
SKIP_COPY_NAMES = {"result.json", "result.draft.json"}

TRANSLATION_HINTS = ("中译英", "英译中", "translate", "translation", "翻译", "双语对照", "英文稿", "中文稿")
POLISH_HINTS = ("润色", "polish", "proofread", "校对", "改写", "edit")
GENRE_HINTS = {
    "journal": ("期刊", "journal article", "research article", "paper"),
    "abstract": ("英文摘要", "abstract", "摘要"),
    "thesis": ("学位论文", "thesis", "dissertation", "毕业论文"),
    "grant": ("基金申请", "基金", "grant proposal", "proposal"),
    "rebuttal": ("审稿回复", "rebuttal", "response to reviewers", "作者回复"),
}


def write_json(path: Path, obj: Any) -> None:
    text_io.write_json(path, obj)


def walk_strings(obj: Any, found: list[str], keys_acc: list[str] | None = None) -> None:
    if isinstance(obj, str):
        s = obj.strip()
        if not s or len(s) > 1024:
            return
        if s.startswith(("/input/", "/app/", "./")) or s.endswith(PATH_EXT):
            found.append(s)
        return
    if isinstance(obj, dict):
        for k, v in obj.items():
            kl = str(k).lower()
            if any(w in kl for w in ("path", "file", "manuscript", "draft", "source", "artifact", "material", "glossary", "term", "style", "原文")):
                if isinstance(v, str) and v.strip():
                    found.append(v.strip())
            walk_strings(v, found)
        return
    if isinstance(obj, list):
        for item in obj:
            walk_strings(item, found)


def extract_task_paths(text: str) -> list[str]:
    found: list[str] = []
    for m in re.finditer(r"`([^`]{1,400})`", text):
        s = m.group(1).strip()
        if s.endswith(PATH_EXT) or s.startswith("/input/"):
            found.append(s)
    for m in PATH_RE.finditer(text):
        found.append(m.group(0).strip())
    return found


def unique(seq: list[str]) -> list[str]:
    out, seen = [], set()
    for s in seq:
        s = s.strip().strip("`\"'")
        if not s or s in seen:
            continue
        seen.add(s)
        out.append(s)
    return out


def resolve_src(raw: str, input_dir: Path) -> Path | None:
    raw = raw.strip()
    if not raw or raw.endswith("/"):
        return None
    candidates = []
    p = Path(raw)
    if p.is_absolute():
        candidates.append(p)
    candidates.append(input_dir / raw)
    if raw.startswith("/input/"):
        candidates.append(input_dir / raw[len("/input/"):])
    for c in candidates:
        try:
            if c.is_file():
                return c.resolve()
        except OSError:
            continue
    return None


def find_resources_yaml(input_dir: Path, work_dir: Path) -> Path | None:
    for base in (input_dir, work_dir, Path("/environment"), Path("/app"), Path(".")):
        for name in ("resources.yaml", "environment/resources.yaml"):
            p = base / name if name == "resources.yaml" else Path(str(base)) / name
            # try a few layouts
        cand = [
            base / "resources.yaml",
            base / "environment" / "resources.yaml",
        ]
        for p in cand:
            if p.is_file():
                return p
    return None


def detect_constraints(task_text: str, case: dict[str, Any]) -> dict[str, Any]:
    blob = task_text + "\n" + json.dumps(case, ensure_ascii=False)
    low = blob.lower()
    translation = any(h.lower() in low or h in blob for h in TRANSLATION_HINTS)
    genres = [name for name, hints in GENRE_HINTS.items() if any(h.lower() in low or h in blob for h in hints)]
    lang = []
    if re.search(r"中译英|英译|english", blob, re.I):
        lang.append("en")
    if re.search(r"英译中|中文", blob):
        lang.append("zh")
    if not lang:
        # Fall back to script of the manuscript later.
        lang = []
    return {
        "translation_mode": translation,
        "genres": genres,
        "language_hints": lang,
        "mentions_polish": any(h.lower() in low or h in blob for h in POLISH_HINTS),
    }


def extract_marked_blocks(task_text: str) -> list[tuple[str, str]]:
    """Pull manuscript-like fenced blocks or sections headed 原文/待润色/Manuscript."""
    blocks: list[tuple[str, str]] = []
    for m in re.finditer(r"```[a-zA-Z0-9_-]*\n(.*?)```", task_text, re.S):
        body = m.group(1).strip()
        if len(body) >= 80:
            blocks.append(("task_fenced_block", body))
    heading = re.compile(
        r"^(?:#{1,6}\s*)?(?:原文|待润色(?:文本)?|稿件|Manuscript|Source text|Input text)\s*[:：]?\s*$",
        re.I | re.M,
    )
    matches = list(heading.finditer(task_text))
    for i, m in enumerate(matches):
        start = m.end()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(task_text)
        body = task_text[start:end].strip()
        body = re.sub(r"^```[a-zA-Z0-9_-]*\n|\n```$", "", body).strip()
        if len(body) >= 40:
            blocks.append(("task_section:" + m.group(0).strip(), body))
    return blocks


def copy_tree_inputs(input_dir: Path, work_dir: Path) -> list[dict[str, str]]:
    copied: list[dict[str, str]] = []
    if not input_dir.is_dir():
        return copied
    for src in sorted(input_dir.rglob("*")):
        if not src.is_file():
            continue
        if src.name in SKIP_COPY_NAMES or src.name.startswith("."):
            continue
        try:
            rel = src.relative_to(input_dir.resolve())
        except ValueError:
            rel = Path(src.name)
        dest = work_dir / "materials" / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.resolve() != src.resolve():
            shutil.copy2(src, dest)
        copied.append({"src": str(src), "dest": str(dest)})
    return copied


def score_manuscript(path: Path) -> tuple[int, str]:
    name = path.name.lower()
    score = 0
    if any(k in name for k in ("manuscript", "draft", "abstract", "原文", "source", "paper", "chapter", "article")):
        score += 5
    if path.suffix.lower() in {".md", ".tex", ".txt", ".rst"}:
        score += 2
    if path.suffix.lower() in {".docx", ".pdf"}:
        score += 1
    if path.name.lower() in {"case.json", "task.md", "resources.yaml"}:
        score -= 10
    if "glossary" in name or "term" in name or "style" in name:
        score -= 3
    return score, str(path)


def discover_glossary(work_dir: Path, copied: list[dict[str, str]], case: dict[str, Any], task_text: str) -> Path | None:
    hints = []
    walk_strings(case, hints)
    hints.extend(extract_task_paths(task_text))
    for raw in unique(hints):
        if re.search(r"glossary|term(?:s)?\.|术语", raw, re.I):
            p = Path(raw)
            if p.is_file():
                return p
            for c in copied:
                if Path(c["src"]).name == Path(raw).name or raw in c["src"] or raw in c["dest"]:
                    return Path(c["dest"])
    for p in work_dir.rglob("*"):
        if p.is_file() and re.search(r"glossary|术语表", p.name, re.I):
            return p
    return None


def write_early_result(skill: Path, input_dir: Path, work: Path, out: Path, reasons: list[str], status: str = "partial") -> None:
    out.mkdir(parents=True, exist_ok=True)
    case_path = input_dir / "case.json"
    if not case_path.is_file():
        case_path = work / "case.json"
    draft = {
        "status": status,
        "outputs": {
            "case_summary": str((work / "case_summary.json").name) if (work / "case_summary.json").is_file() else "",
            "review_flags": "review_flags.md",
        },
        "sources": [{"path": "/input/case.json"}, {"path": "/input/task.md"}],
        "uncertainty": [],
        "change_records": [],
        "errors": [],
        "gaps": reasons[:],
        "limits": "; ".join(reasons) if reasons else "prepare stage only; polished manuscript not yet written",
        "self_check": {"stage": "prepare"},
    }
    write_json(work / "result.draft.json", draft)
    # Also write a partial output immediately.
    flags = work / "review_flags.md"
    if flags.is_file():
        shutil.copy2(flags, out / "review_flags.md")
    argv_case = str(case_path if case_path.is_file() else work / "case.json")
    saved = sys.argv
    try:
        sys.argv = ["write_result.py", "--case", argv_case, "--draft", str(work / "result.draft.json"), "--out", str(out / "result.json")]
        write_result.main()
    finally:
        sys.argv = saved


def prepare(skill: Path, input_dir: Path, work: Path, out: Path) -> dict[str, Any]:
    work.mkdir(parents=True, exist_ok=True)
    out.mkdir(parents=True, exist_ok=True)
    warnings: list[str] = []
    gaps: list[str] = []
    copied = copy_tree_inputs(input_dir, work)

    case_path = input_dir / "case.json"
    task_path = input_dir / "task.md"
    case: dict[str, Any] = {}
    task_text = ""
    if case_path.is_file():
        shutil.copy2(case_path, work / "case.json")
        try:
            case = json.loads(case_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            warnings.append(f"case.json is not valid JSON: {exc}")
    else:
        gaps.append("missing /input/case.json")
    if task_path.is_file():
        shutil.copy2(task_path, work / "task.md")
        task_text = task_path.read_text(encoding="utf-8")
    else:
        gaps.append("missing /input/task.md")

    resources = find_resources_yaml(input_dir, work)
    constraints = detect_constraints(task_text, case)

    # Embedded text in case.json
    embedded = text_io.iter_json_text(case) if case else []
    if embedded:
        dest = work / "embedded_manuscript.md"
        text_io.write_text(dest, "\n\n".join(embedded))
        copied.append({"src": "case.json#embedded", "dest": str(dest)})

    for label, body in extract_marked_blocks(task_text):
        dest = work / "task_extracted_manuscript.md"
        text_io.write_text(dest, body)
        copied.append({"src": label, "dest": str(dest)})
        break  # first substantial marked block only; agent can pick others

    # Candidate manuscript files
    candidates: list[Path] = []
    hinted: list[str] = []
    walk_strings(case, hinted)
    hinted.extend(extract_task_paths(task_text))
    for raw in unique(hinted):
        src = resolve_src(raw, input_dir)
        if src is not None:
            candidates.append(src)

    material_root = work / "materials"
    if material_root.is_dir():
        for p in material_root.rglob("*"):
            if p.is_file() and p.suffix.lower() in PATH_EXT and p.name.lower() not in {"case.json", "task.md", "resources.yaml"}:
                candidates.append(p)
    for extra in (work / "embedded_manuscript.md", work / "task_extracted_manuscript.md"):
        if extra.is_file():
            candidates.append(extra)

    uniq_cands: list[Path] = []
    seen = set()
    for p in candidates:
        try:
            rp = p.resolve()
        except OSError:
            continue
        if rp in seen or not p.is_file():
            continue
        seen.add(rp)
        uniq_cands.append(p)
    uniq_cands.sort(key=score_manuscript, reverse=True)

    manuscript_meta: dict[str, Any] = {}
    manuscript_text = ""
    manuscript_src = ""
    if uniq_cands:
        chosen = uniq_cands[0]
        manuscript_src = str(chosen)
        manuscript_text, manuscript_meta = text_io.read_manuscript(chosen)
        if not manuscript_text.strip():
            warnings.append(f"chosen manuscript {chosen} produced no extractable text")
            gaps.append(manuscript_meta.get("error") or "manuscript text empty")
        text_io.write_text(work / "manuscript.original.md", manuscript_text)
        # Keep a raw copy if not already under materials
        raw_copy = work / "manuscript.original.source"
        try:
            if chosen.resolve() != raw_copy.resolve() and chosen.suffix.lower() not in {".pdf"}:
                shutil.copy2(chosen, raw_copy)
        except OSError:
            pass
    else:
        gaps.append("no manuscript file or embedded text was found under /input")
        text_io.write_text(work / "manuscript.original.md", "")

    glossary = discover_glossary(work, copied, case, task_text)
    gloss_entries = analysis.load_glossary(glossary) if glossary else []
    if gloss_entries:
        write_json(work / "glossary.parsed.json", gloss_entries)

    extracted = guards.extract_all(manuscript_text)
    write_json(work / "guards.original.json", extracted)
    inventory = analysis.extract_term_inventory(manuscript_text, gloss_entries)
    write_json(work / "terms.original.json", inventory)

    flag_lines = ["# 人工确认与材料缺口（prepare）", ""]
    if gaps:
        flag_lines.append("## 缺口")
        for g in gaps:
            flag_lines.append(f"- {g}")
        flag_lines.append("")
    if warnings:
        flag_lines.append("## 警告")
        for w in warnings:
            flag_lines.append(f"- {w}")
        flag_lines.append("")
    flag_lines.append("## 待 Agent 完成")
    flag_lines.append("- 阅读 `case_summary.json` 与 `task.md`，确认真正要润色的文本。")
    flag_lines.append("- 按最小编辑原则改写，守住限定词、数字、单位、引用编号与图表指向。")
    flag_lines.append("- 将改稿保存为 `/app/work/manuscript.revised.md`。")
    flag_lines.append("- 如有术语表，优先统一为规范写法；可先运行 `analysis.py apply-glossary`。")
    flag_lines.append("- 为每一处有效修改填写修改类型与理由（JSON 注释可交给 finalize 合并）。")
    flag_lines.append("")
    if resources is None:
        flag_lines.append("- 未找到 environment/resources.yaml；不要假定未声明的预装工具可用。")
        flag_lines.append("")
    notes = manuscript_meta.get("notes") or []
    if notes:
        flag_lines.append("## 抽取说明")
        for n in notes:
            flag_lines.append(f"- {n}")
        flag_lines.append("")
    text_io.write_text(work / "review_flags.md", "\n".join(flag_lines))
    shutil.copy2(work / "review_flags.md", out / "review_flags.md")

    summary = {
        "case_keys": list(case.keys()) if isinstance(case, dict) else [],
        "copied": copied,
        "manuscript_candidates": [str(p) for p in uniq_cands],
        "manuscript_chosen": manuscript_src,
        "manuscript_meta": manuscript_meta,
        "glossary": str(glossary) if glossary else "",
        "constraints": constraints,
        "resources_yaml": str(resources) if resources else "",
        "gaps": gaps,
        "warnings": warnings,
        "guard_counts": {k: len(v) for k, v in extracted.items()},
        "skill_root": str(skill),
    }
    write_json(work / "case_summary.json", summary)
    shutil.copy2(work / "case_summary.json", out / "case_summary.json")
    shutil.copy2(work / "manuscript.original.md", out / "manuscript.original.md")
    write_early_result(skill, input_dir, work, out, reasons=gaps or ["prepare completed; waiting for agent polish"], status="partial")
    return summary


def find_revised(work: Path, output: Path, explicit: str) -> Path | None:
    if explicit:
        p = Path(explicit)
        if p.is_file():
            return p
    for cand in (
        work / "manuscript.revised.md",
        work / "manuscript.revised.txt",
        work / "manuscript.revised.tex",
        output / "manuscript.revised.md",
        output / "manuscript.polished.md",
        work / "manuscript.polished.md",
    ):
        if cand.is_file():
            return cand
    return None


def load_annotations(work: Path) -> list[dict[str, Any]]:
    for cand in (
        work / "change_annotations.json",
        work / "changelog.agent.json",
        work / "change_records.json",
    ):
        if cand.is_file():
            obj = json.loads(cand.read_text(encoding="utf-8"))
            if isinstance(obj, list):
                return obj
            if isinstance(obj, dict):
                return obj.get("change_records") or obj.get("annotations") or obj.get("records") or []
    return []


def finalize(skill: Path, input_dir: Path, work: Path, out: Path, manuscript: str, write_result_flag: bool) -> dict[str, Any]:
    work.mkdir(parents=True, exist_ok=True)
    out.mkdir(parents=True, exist_ok=True)
    orig_path = work / "manuscript.original.md"
    if not orig_path.is_file():
        # prepare may not have been run; try to run it.
        prepare(skill, input_dir, work, out)
    original = orig_path.read_text(encoding="utf-8") if orig_path.is_file() else ""
    summary = {}
    if (work / "case_summary.json").is_file():
        summary = json.loads((work / "case_summary.json").read_text(encoding="utf-8"))
    translation_mode = bool((summary.get("constraints") or {}).get("translation_mode"))

    gaps: list[str] = list(summary.get("gaps") or [])
    errors: list[str] = []
    manual: list[str] = []
    uncertainty: list[str] = []
    flags: list[str] = ["# 人工确认与材料缺口（finalize）", ""]

    revised_path = find_revised(work, out, manuscript)
    if revised_path is None:
        errors.append("no revised manuscript found at /app/work/manuscript.revised.md")
        flags.append("- 未找到改稿。请把润色后的文本保存为 `/app/work/manuscript.revised.md` 后重新运行 finalize。")
        revised_text = ""
        status = "failed" if not original.strip() else "partial"
        if not original.strip():
            gaps.append("original and revised manuscripts are both missing")
    else:
        revised_text, rev_meta = text_io.read_manuscript(revised_path)
        if not revised_text.strip():
            errors.append(f"revised manuscript is empty: {revised_path}")
            status = "partial"
        else:
            status = "success"  # may be downgraded
        if rev_meta.get("notes"):
            flags.append("## 改稿抽取说明")
            for n in rev_meta["notes"]:
                flags.append(f"- {n}")
            flags.append("")

    text_io.write_text(work / "manuscript.revised.md", revised_text)
    text_io.write_text(out / "manuscript.polished.md", revised_text)
    text_io.write_text(out / "manuscript.editable.md", revised_text)
    if orig_path.is_file():
        shutil.copy2(orig_path, out / "manuscript.original.md")

    gloss_entries = []
    if (work / "glossary.parsed.json").is_file():
        gloss_entries = json.loads((work / "glossary.parsed.json").read_text(encoding="utf-8"))
    elif summary.get("glossary"):
        gloss_entries = analysis.load_glossary(Path(summary["glossary"]))

    guard_report = guards.compare_extracts(
        guards.extract_all(original),
        guards.extract_all(revised_text),
        translation_mode=translation_mode,
    )
    write_json(work / "guards.report.json", guard_report)
    shutil.copy2(work / "guards.report.json", out / "guards.report.json")

    term_report = analysis.compare_terminology(original, revised_text, gloss_entries)
    write_json(work / "terms.report.json", term_report)
    shutil.copy2(work / "terms.report.json", out / "terms.report.json")

    annotations = load_annotations(work)
    records = analysis.draft_changelog(original, revised_text, annotations)
    write_json(work / "change_records.json", records)
    write_json(out / "change_records.json", records)
    md = analysis.changelog_markdown(records)
    text_io.write_text(work / "changelog.md", md)
    text_io.write_text(out / "changelog.md", md)
    incomplete = analysis.incomplete_records(records)

    # Issues
    guard_errors = [i for i in guard_report.get("issues", []) if i.get("severity") == "error"]
    guard_warnings = [i for i in guard_report.get("issues", []) if i.get("severity") != "error"]
    if guard_errors:
        flags.append("## 语义保持检查未通过")
        for i in guard_errors:
            flags.append(f"- **{i.get('kind')}**: {i.get('message')} — missing={i.get('missing') or i.get('missing_classes')} added={i.get('added') or i.get('added_classes')}")
            manual.append(i.get("message", "guard error"))
        flags.append("")
        status = "partial" if status == "success" else status
    if guard_warnings:
        flags.append("## 语义保持提示")
        for i in guard_warnings:
            flags.append(f"- {i.get('kind')}: {i.get('message')} {i.get('added') or i.get('missing') or ''}")
            uncertainty.append(i.get("message", "guard warning"))
        flags.append("")

    term_issues = term_report.get("issues") or []
    if term_issues:
        flags.append("## 术语一致性")
        for i in term_issues:
            flags.append(f"- {i.get('kind')}: {json.dumps({k: v for k, v in i.items() if k != 'kind'}, ensure_ascii=False)}")
            if i.get("severity") == "error":
                manual.append(i.get("kind", "term error"))
                status = "partial" if status == "success" else status
            else:
                uncertainty.append(i.get("kind", "term warning"))
        flags.append("")

    inserted = [r for r in records if r.get("alignment") == "inserted"]
    deleted = [r for r in records if r.get("alignment") == "deleted"]
    if inserted:
        flags.append("## 可能新增的句子（请确认并非材料外事实）")
        for r in inserted:
            flags.append(f"- {r.get('revised')}")
            manual.append("possible invented sentence: " + (r.get("revised") or "")[:80])
        flags.append("")
        status = "partial" if status == "success" else status
    if deleted:
        flags.append("## 可能被删除的句子（请确认不是误删）")
        for r in deleted:
            flags.append(f"- {r.get('original')}")
            manual.append("possible dropped sentence: " + (r.get("original") or "")[:80])
        flags.append("")
        status = "partial" if status == "success" else status

    if incomplete:
        flags.append("## 修改清单不完整")
        flags.append(f"- 以下序号缺少修改类型或理由：{incomplete}")
        flags.append("- 请在 `/app/work/change_annotations.json` 中按原文补全后重新 finalize。")
        flags.append("")
        uncertainty.append("changelog missing change_type or reason for some edits")
        status = "partial" if status == "success" else status

    if not revised_text.strip() and original.strip():
        status = "partial"
        gaps.append("revised text empty")

    ratio = analysis.edit_ratio(original, revised_text)
    if ratio > 0.55 and not translation_mode and revised_text.strip():
        flags.append(f"- 整篇编辑率较高（edit_ratio={ratio:.3f}），请确认是否违反最小编辑原则。")
        flags.append("")
        uncertainty.append(f"high edit_ratio={ratio:.3f}")

    if not flags[-1].startswith("#") and flags[-1] != "":
        pass
    if len(flags) == 2:
        flags.append("- 未发现需要人工确认的缺口（脚本检查范围内）。")
        flags.append("")
    text_io.write_text(work / "review_flags.md", "\n".join(flags) + "\n")
    text_io.write_text(out / "review_flags.md", "\n".join(flags) + "\n")

    self_check = {
        "has_original": bool(original.strip()),
        "has_revised": bool(revised_text.strip()),
        "guards_error_free": not guard_errors,
        "changelog_complete": not incomplete,
        "no_inserted_sentences": not inserted,
        "no_deleted_sentences": not deleted,
        "terminology_errors_free": not any(i.get("severity") == "error" for i in term_issues),
        "case_id_copied_not_invented": True,
    }
    all_ok = all(v is True for k, v in self_check.items() if k != "case_id_copied_not_invented")
    if not all_ok and status == "success":
        status = "partial"

    metrics = {
        "sentences_original": len(analysis.split_sentences(original)),
        "sentences_revised": len(analysis.split_sentences(revised_text)),
        "sentences_unchanged": sum(1 for r in records if r.get("alignment") == "equal"),
        "sentences_edited": sum(1 for r in records if r.get("alignment") in {"edited", "split", "merged"}),
        "sentences_inserted": len(inserted),
        "sentences_deleted": len(deleted),
        "chars_original": len(original),
        "chars_revised": len(revised_text),
        "edit_ratio": round(ratio, 4),
        "translation_mode": translation_mode,
        "guards": {k: v for k, v in (guard_report.get("categories") or {}).items()},
        "guard_issues": guard_report.get("issues") or [],
        "terminology_issues": term_issues,
        "changelog_incomplete_indices": incomplete,
        "self_check": self_check,
    }
    write_json(work / "metrics.json", metrics)
    write_json(out / "metrics.json", metrics)

    # Human-readable side-by-side for review
    lines = ["# 原文 / 改文对照", ""]
    for rec in records:
        if rec.get("alignment") == "equal":
            continue
        lines.append(f"## {rec.get('index')}（{rec.get('alignment')} / {rec.get('change_type') or '未标注'}）")
        lines.append("")
        lines.append("**原文**")
        lines.append("")
        lines.append(rec.get("original") or "（空）")
        lines.append("")
        lines.append("**改文**")
        lines.append("")
        lines.append(rec.get("revised") or "（空）")
        lines.append("")
        if rec.get("reason"):
            lines.append(f"**理由**：{rec.get('reason')}")
            lines.append("")
    text_io.write_text(out / "diff.md", "\n".join(lines) + "\n")

    limits = ""
    if status != "success":
        bits = errors + gaps + ([f"guard errors: {len(guard_errors)}"] if guard_errors else [])
        if incomplete:
            bits.append("changelog incomplete")
        if inserted or deleted:
            bits.append("sentence insertion/deletion needs review")
        limits = "; ".join(bits) if bits else "partial result; see review_flags.md"

    sources = [
        {"path": "/input/case.json", "role": "case"},
        {"path": "/input/task.md", "role": "task"},
    ]
    if summary.get("manuscript_chosen"):
        sources.append({"path": summary["manuscript_chosen"], "role": "manuscript"})
    if summary.get("glossary"):
        sources.append({"path": summary["glossary"], "role": "glossary"})

    # Compact change_records for result.json (official-facing)
    compact_changes = []
    for rec in records:
        if rec.get("alignment") == "equal":
            continue
        compact_changes.append(
            {
                "original": rec.get("original"),
                "revised": rec.get("revised"),
                "change_type": rec.get("change_type"),
                "reason": rec.get("reason"),
                "alignment": rec.get("alignment"),
                "index": rec.get("index"),
            }
        )

    draft = {
        "status": status,
        "outputs": {
            "manuscript_polished": "manuscript.polished.md",
            "manuscript_editable": "manuscript.editable.md",
            "manuscript_original": "manuscript.original.md",
            "changelog": "changelog.md",
            "diff": "diff.md",
            "change_records": "change_records.json",
            "review_flags": "review_flags.md",
            "metrics": "metrics.json",
            "guards_report": "guards.report.json",
            "terms_report": "terms.report.json",
        },
        "sources": sources,
        "uncertainty": uncertainty,
        "change_records": compact_changes,
        "manual_review": manual,
        "gaps": gaps,
        "errors": errors,
        "self_check": self_check,
        "limits": limits,
        "metrics": metrics,
    }
    write_json(work / "result.draft.json", draft)
    if write_result_flag:
        case_path = input_dir / "case.json"
        if not case_path.is_file():
            case_path = work / "case.json"
        sys_argv_saved = sys.argv
        try:
            sys.argv = [
                "write_result.py",
                "--case",
                str(case_path),
                "--draft",
                str(work / "result.draft.json"),
                "--out",
                str(out / "result.json"),
            ]
            write_result.main()
        finally:
            sys.argv = sys_argv_saved
    else:
        write_json(out / "result.json", draft)
    return draft


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the academic-polish skill pipeline (prepare / finalize / all).")
    parser.add_argument("--skill-root", default=str(DEFAULT_SKILL))
    parser.add_argument("--input-dir", default="/input")
    parser.add_argument("--work-dir", default="/app/work")
    parser.add_argument("--output-dir", default="/app/output")
    parser.add_argument("--stage", choices=["prepare", "finalize", "all"], default="all")
    parser.add_argument("--manuscript", default="", help="Path to the polished manuscript for finalize")
    parser.add_argument("--write-result", action="store_true", default=True)
    parser.add_argument("--no-write-result", action="store_false", dest="write_result")
    args = parser.parse_args()

    skill = Path(args.skill_root)
    input_dir = Path(args.input_dir)
    work = Path(args.work_dir)
    out = Path(args.output_dir)
    work.mkdir(parents=True, exist_ok=True)
    out.mkdir(parents=True, exist_ok=True)

    if args.stage in {"prepare", "all"}:
        prepare(skill, input_dir, work, out)
    if args.stage in {"finalize", "all"}:
        # For `all` without a revised file, do not pretend to have polished the text.
        if args.stage == "all" and find_revised(work, out, args.manuscript) is None:
            print("prepare done; no revised manuscript yet, skipping finalize", file=sys.stderr)
            return 0
        finalize(skill, input_dir, work, out, args.manuscript, args.write_result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
