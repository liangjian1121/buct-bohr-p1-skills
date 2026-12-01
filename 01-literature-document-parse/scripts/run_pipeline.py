#!/usr/bin/env python3
"""Run the document-parsing pipeline from /input to /app/output.

Always writes a result.json, even on failure. Prefer the Skill at
/app/submission, then /skills/weekly-skill. If result.json has been written,
the process exits 0 so a mid-run error still leaves a contract-compliant
snapshot. Does not invent official cases, case_id values, or unread text.
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from common import (  # noqa: E402
    extract_case_id,
    load_json,
    now_iso,
    normalize_space,
    resolve_skill_root,
    write_json,
    write_text,
)
from extract_document import extract_one, iter_candidates, maybe_note_ocr  # noqa: E402
from catalog_structure import catalog_safe, write_catalog_outputs, render_md  # noqa: E402
from layout import layout_document  # noqa: E402
from pdf_backends import find_resources_yaml, try_official_tools  # noqa: E402
from prepare_workspace import main as prepare_main  # noqa: E402
from write_result import merge  # noqa: E402


def token_set(text: str) -> set[str]:
    return set(re.findall(r"[A-Za-z\u4e00-\u9fff0-9%]{2,}", (text or "").lower()))


STOPWORDS = {
    "the", "and", "for", "that", "with", "this", "from", "are", "was", "were",
    "of", "in", "to", "on", "or", "a", "an", "is", "be", "by", "as", "at",
    "it", "its", "we", "our", "does", "did", "do", "what", "which", "how",
    "many", "much", "report", "reports", "reported", "paper", "papers",
    "result", "results", "study", "studies", "using", "used", "into", "than",
    "是否", "什么", "多少", "如何", "论文", "本文", "报告", "结果",
}


def answer_questions(questions: list[dict[str, str]], paragraphs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    answers = []
    paras = [p for p in paragraphs if p.get("readable", True) and (p.get("text") or "").strip()]
    corpus: set[str] = set()
    for p in paras:
        corpus |= token_set(p["text"])
    for q in questions:
        qtext = q.get("text") or ""
        qtok = token_set(qtext)
        content = {t for t in qtok if t not in STOPWORDS}
        rare = {t for t in content if len(t) >= 5 or any(ch.isdigit() for ch in t)}
        missing_rare = rare - corpus
        scored = []
        for p in paras:
            ptok = token_set(p["text"])
            overlap = (content & ptok)
            rare_hit = rare & ptok
            if rare and not rare_hit:
                continue
            if overlap:
                scored.append((len(rare_hit), len(overlap), p, overlap))
        scored.sort(key=lambda x: (-x[0], -x[1]))
        insufficient = {
            "id": q.get("id") or "",
            "question": qtext,
            "answer": "证据不足：在已解析正文中没有找到可以核验的依据，因此不编造答案。",
            "status": "insufficient_evidence",
            "sources": [],
            "origin": q.get("origin") or "",
        }
        if missing_rare:
            insufficient["missing_terms"] = sorted(missing_rare)
            answers.append(insufficient)
            continue
        if not scored or (rare and scored[0][0] < 1) or (not rare and scored[0][1] < 2):
            answers.append(insufficient)
            continue
        best = scored[0][2]
        answers.append({
            "id": q.get("id") or "",
            "question": qtext,
            "answer": best["text"],
            "status": "excerpt",
            "note": "答案是原文摘录，不是改写后的新事实。请对照页码与区块复核。",
            "sources": best.get("sources") or [{
                "page": best.get("page"),
                "block_ids": best.get("block_ids"),
                "bbox": best.get("bbox"),
            }],
            "origin": q.get("origin") or "",
        })
    return answers


def markdown_report(layout: dict[str, Any], extract_rec: dict[str, Any], qa: list[dict[str, Any]]) -> str:
    stats = layout.get("stats") or {}
    lines = [
        "# 文献解析结果（可编辑草稿）",
        "",
        "本文件由 Skill 根据实际输入文件生成，不是正式案例的预制答案。",
        "",
        "## 解析概要",
        "",
        f"- 后端: `{extract_rec.get('backend') or 'unknown'}`",
        f"- 页数: {stats.get('page_count')}",
        f"- 多栏页: {stats.get('multi_column_pages') or []}",
        f"- 章节数: {stats.get('section_count')}",
        f"- 块数: {stats.get('block_count')}",
        f"- 去掉的页眉/页脚行: {stats.get('header_footer_count')}",
        f"- 未读出标记: {stats.get('unreadable_count')}",
        "",
        "结构化目录（题录、题注、表格、公式、参考文献、脚注与覆盖检查）见同目录 `structure.md`。该目录不改写上方阅读顺序。",
        "",
        "## 阅读顺序正文",
        "",
        layout.get("reading_text") or "（无正文）",
        "",
        "## 章节结构",
        "",
    ]
    for sec in layout.get("sections") or []:
        title = sec.get("title") or "(untitled)"
        pages = f"p.{sec.get('page_start')}"
        if sec.get("page_end") and sec.get("page_end") != sec.get("page_start"):
            pages += f"-{sec.get('page_end')}"
        src = sec.get("source") or {}
        lines.append(f"- `{sec.get('section_id')}` **{title}** ({pages})")
        if src:
            lines.append(f"  - 来源: page {src.get('page')} block `{src.get('block_id')}` bbox `{src.get('bbox')}`")
        if sec.get("note"):
            lines.append(f"  - {sec['note']}")
    headers = layout.get("headers_footers") or []
    if headers:
        lines.extend(["", "## 已剥离的页眉页脚", ""])
        for h in headers:
            lines.append(f"- p.{h.get('page')} {h.get('role')}: {h.get('text')}")
    unread = layout.get("unreadable") or []
    if unread:
        lines.extend(["", "## 未读出部分（未猜测）", ""])
        for u in unread:
            lines.append(f"- p.{u.get('page')} {u.get('reason')} bbox `{u.get('bbox')}`")
    if qa:
        lines.extend(["", "## 任务问题（仅依据已解析正文）", ""])
        for item in qa:
            lines.append(f"### {item.get('id') or 'q'}")
            lines.append(f"- 问题: {item.get('question')}")
            lines.append(f"- 状态: {item.get('status')}")
            lines.append(f"- 回答: {item.get('answer')}")
            if item.get("sources"):
                lines.append(f"- 来源: `{item['sources']}`")
            lines.append("")
    lines.append("")
    return "\n".join(lines)


def build_draft(
    case: dict[str, Any],
    summary: dict[str, Any],
    extract_payload: dict[str, Any],
    layout: dict[str, Any] | None,
    output_dir: Path,
    qa: list[dict[str, Any]],
    structure: dict[str, Any] | None = None,
) -> dict[str, Any]:
    primary = None
    for doc in extract_payload.get("documents") or []:
        if doc.get("path") == extract_payload.get("primary"):
            primary = doc
            break
    if primary is None and extract_payload.get("documents"):
        primary = extract_payload["documents"][0]

    errors = list(extract_payload.get("errors") or [])
    warnings = list(extract_payload.get("warnings") or [])
    if primary:
        errors.extend(primary.get("errors") or [])
        warnings.extend(primary.get("warnings") or [])

    missing = list(summary.get("missing") or [])
    limits = []
    status = "success"
    if not primary or (primary.get("flags") or {}).get("empty"):
        status = "failed"
        limits.append("没有可用的正文文本层或源文件缺失，未编造正文。")
    elif (primary.get("flags") or {}).get("encrypted"):
        status = "failed"
        limits.append("PDF 加密或权限受限，未猜测口令。")
    elif (layout or {}).get("stats", {}).get("unreadable_count"):
        status = "partial"
        limits.append("部分文字或图像区域未能解码，已在 unreadable 中标注，未猜测内容。")
    if (primary or {}).get("flags", {}).get("likely_scan"):
        status = "partial" if status == "success" else status
        limits.append("文本层很薄，可能是扫描件；未在缺少 OCR 结果时补写文字。")
    if (primary or {}).get("flags", {}).get("positions_estimated"):
        status = "partial" if status == "success" else status
        limits.append("部分坐标是估计值（例如纯文本或无框后端），列检测可能较弱。")
    if missing:
        status = "partial" if status == "success" else status
        limits.append("有路径未能解析: " + "; ".join(missing[:8]))
    structure = structure or {}
    unrecovered = structure.get("unrecovered_detected_tables") or []
    if unrecovered:
        limits.append(
            "检测到表格题注但未能恢复单元格网格（未编造单元格）: " + ", ".join(str(x) for x in unrecovered[:8])
        )

    outputs = {
        "reading_order_md": str(output_dir / "reading_order.md"),
        "layout_json": str(output_dir / "layout.json"),
        "sections_json": str(output_dir / "sections.json"),
        "blocks_json": str(output_dir / "blocks.json"),
        "headers_footers_json": str(output_dir / "headers_footers.json"),
        "unreadable_json": str(output_dir / "unreadable.json"),
    }
    if qa:
        outputs["qa_json"] = str(output_dir / "qa.json")
    if structure:
        if (output_dir / "structure.md").is_file() or structure.get("coverage"):
            outputs["structure_md"] = str(output_dir / "structure.md")
            outputs["structure_json"] = str(output_dir / "structure.json")
            outputs["metadata_json"] = str(output_dir / "metadata.json")
            outputs["tables_json"] = str(output_dir / "tables.json")
            outputs["formulas_json"] = str(output_dir / "formulas.json")
            outputs["captions_json"] = str(output_dir / "captions.json")
            outputs["footnotes_json"] = str(output_dir / "footnotes.json")
            outputs["references_json"] = str(output_dir / "references.json")
            outputs["coverage_json"] = str(output_dir / "coverage.json")

    sources = []
    if layout:
        for b in (layout.get("blocks") or [])[:3]:
            sources.append(b.get("source"))
        if layout.get("blocks"):
            sources = [
                {
                    "note": "每个块和段落都带 page/block_id/bbox，详见 blocks.json 与 sections.json",
                    "page_count": (layout.get("stats") or {}).get("page_count"),
                    "block_count": (layout.get("stats") or {}).get("block_count"),
                }
            ]

    uncertainty = []
    for u in (layout or {}).get("unreadable") or []:
        uncertainty.append({
            "type": "unreadable",
            "page": u.get("page"),
            "bbox": u.get("bbox"),
            "reason": u.get("reason"),
        })
    if (primary or {}).get("backend_failures"):
        uncertainty.append({
            "type": "backend",
            "detail": primary.get("backend_failures"),
        })
    for item in unrecovered:
        uncertainty.append({
            "type": "unrecovered_table",
            "item": item,
            "reason": "table caption was detected but the cell grid was not recovered; cells were not invented",
        })

    draft = {
        "case_id": extract_case_id(case) or summary.get("case_id") or "",
        "status": status,
        "outputs": outputs,
        "sources": sources,
        "uncertainty": uncertainty,
        "change_records": [
            {
                "at": now_iso(),
                "action": "pipeline",
                "backend": (primary or {}).get("backend"),
                "pages": (layout or {}).get("stats", {}).get("page_count") if layout else 0,
            }
        ],
        "manual_review": [],
        "gaps": missing,
        "errors": errors,
        "self_check": {
            "backend": (primary or {}).get("backend"),
            "tools_found": list((extract_payload.get("tools_found") or {}).keys()),
            "multi_column_pages": (layout or {}).get("stats", {}).get("multi_column_pages") if layout else [],
            "header_footer_count": (layout or {}).get("stats", {}).get("header_footer_count") if layout else 0,
            "section_titles": [s.get("title") for s in (layout or {}).get("sections") or []],
            "structure_coverage": structure.get("coverage") or {},
            "structure_missing": structure.get("missing_structure") or [],
        },
        "limits": " ".join(limits),
        "warnings": warnings,
        "document_path": (primary or {}).get("path") or "",
        "layout_stats": (layout or {}).get("stats") or {},
        "document_structure": {
            "title": ((structure.get("metadata") or {}).get("title") or {}).get("text") or "",
            "authors": [a.get("text") for a in ((structure.get("metadata") or {}).get("authors") or [])],
            "affiliations": [a.get("text") for a in ((structure.get("metadata") or {}).get("affiliations") or [])],
            "abstract": ((structure.get("metadata") or {}).get("abstract") or {}).get("text") or "",
            "coverage": structure.get("coverage") or {},
            "table_count": len(structure.get("tables") or []),
            "formula_count": len(structure.get("formulas") or []),
            "caption_count": len(structure.get("captions") or []),
            "reference_count": len(structure.get("references") or []),
            "footnote_count": len(structure.get("footnotes") or []),
        } if structure else {},
    }
    if status in {"partial", "failed"}:
        draft["manual_review"].append({
            "reason": "部分内容需要人工对照原 PDF 复核",
            "limits": draft["limits"],
        })
    return draft


def copy_skill_markers(skill_root: Path, output_dir: Path) -> None:
    """Copy GITHUB_URL.txt and SKILL.md into the output dir when present."""
    for name in ("GITHUB_URL.txt", "SKILL.md"):
        src = skill_root / name
        dest = output_dir / name
        if src.is_file() and not dest.is_file():
            try:
                dest.write_text(src.read_text(encoding="utf-8"), encoding="utf-8")
            except OSError as exc:
                print(f"could not copy {name} to output: {exc}", file=sys.stderr)


def write_merged(case: dict[str, Any], draft: dict[str, Any], output_dir: Path) -> dict[str, Any]:
    result, warnings = merge(case, draft)
    write_json(output_dir / "result.json", result)
    for w in warnings:
        print("warning: " + w, file=sys.stderr)
    return result


def run_pipeline(input_dir: Path, work_dir: Path, output_dir: Path, skill_root: Path) -> dict[str, Any]:
    resource_dir = skill_root / "resources"
    if not resource_dir.is_dir():
        resource_dir = SCRIPT_DIR.parent / "resources"

    sys.argv = ["prepare_workspace.py", "--input-dir", str(input_dir), "--work-dir", str(work_dir)]
    prepare_main()
    summary = load_json(work_dir / "case_summary.json", optional=True) or {}
    case = load_json(work_dir / "case.json", optional=True) or {}
    if not case:
        case = load_json(input_dir / "case.json", optional=True) or {}

    tools = try_official_tools()
    res_yaml = find_resources_yaml(input_dir, work_dir)
    candidates = iter_candidates(work_dir, summary)
    docs = [extract_one(p) for p in candidates]
    for rec in docs:
        maybe_note_ocr(rec, tools)
    usable = [d for d in docs if not d.get("flags", {}).get("empty")]
    primary = None
    if usable:
        def score(d: dict[str, Any]) -> tuple[int, int]:
            is_pdf = 1 if str(d.get("path") or "").lower().endswith(".pdf") else 0
            chars = sum(len((s.get("text") or "").strip()) for p in (d.get("pages") or []) for s in (p.get("spans") or []))
            return (is_pdf, chars)
        primary = max(usable, key=score)
    extract_payload = {
        "documents": docs,
        "primary": primary["path"] if primary else "",
        "tools_found": tools,
        "resources_yaml": str(res_yaml) if res_yaml else None,
        "status": "ok" if primary else ("partial" if docs else "failed"),
        "warnings": [] if docs else ["no paper-like files found in the work directory"],
        "errors": [] if docs else ["no source document was copied into the work directory"],
    }
    write_json(work_dir / "document.json", extract_payload)

    layout = None
    structure: dict[str, Any] = {}
    if primary and primary.get("pages"):
        layout = layout_document(primary, resource_dir=resource_dir)
        write_json(work_dir / "layout.json", layout)
        write_json(output_dir / "layout.json", {
            "pages": layout.get("pages"),
            "stats": layout.get("stats"),
            "backend": primary.get("backend"),
            "path": primary.get("path"),
        })
        write_json(output_dir / "sections.json", layout.get("sections") or [])
        write_json(output_dir / "blocks.json", layout.get("blocks") or [])
        write_json(output_dir / "paragraphs.json", layout.get("paragraphs") or [])
        write_json(output_dir / "headers_footers.json", layout.get("headers_footers") or [])
        write_json(output_dir / "unreadable.json", layout.get("unreadable") or [])
        write_text(output_dir / "reading_order.md", markdown_report(layout, primary, []))
        try:
            structure = catalog_safe(layout, extract_payload)
            write_catalog_outputs(structure, work_dir, output_dir)
        except Exception as exc:  # noqa: BLE001
            structure = {
                "coverage": {},
                "missing_structure": ["catalog_error"],
                "errors": [f"{type(exc).__name__}: {exc}"],
                "note": "structure catalog failed; reading-order outputs were left unchanged",
            }
            try:
                write_json(output_dir / "structure.json", structure)
            except OSError:
                pass

    qa = answer_questions(summary.get("questions") or [], (layout or {}).get("paragraphs") or [])
    if qa:
        write_json(output_dir / "qa.json", qa)
    if layout:
        write_text(output_dir / "reading_order.md", markdown_report(layout, primary or {}, qa))
    else:
        write_text(
            output_dir / "reading_order.md",
            "# 文献解析结果\n\n未能从输入中抽出可用正文。未编造文本。\n",
        )
        write_json(output_dir / "unreadable.json", [{"reason": "no usable text layer"}])

    copy_skill_markers(skill_root, output_dir)
    draft = build_draft(case, summary, extract_payload, layout, output_dir, qa, structure)
    result = write_merged(case, draft, output_dir)
    print(f"status={result.get('status')} case_id={result.get('case_id')!r} backend={(primary or {}).get('backend')} skill_root={skill_root}")
    print(f"wrote {output_dir / 'result.json'}")
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description="Parse a research PDF into reading-order text and sections.")
    parser.add_argument("--skill-root", default="", help="Skill root. If omitted, try /app/submission, then /skills/weekly-skill, then this package.")
    parser.add_argument("--input-dir", default="/input")
    parser.add_argument("--work-dir", default="/app/work")
    parser.add_argument("--output-dir", default="/app/output")
    args = parser.parse_args()

    skill_root = resolve_skill_root(args.skill_root)
    input_dir = Path(args.input_dir)
    work_dir = Path(args.work_dir)
    output_dir = Path(args.output_dir)
    work_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)

    case = {}
    try:
        case = load_json(input_dir / "case.json", optional=True) or {}
    except Exception as exc:  # noqa: BLE001
        print(f"case.json could not be read before start: {exc}", file=sys.stderr)
        case = {}

    try:
        early, _ = merge(case, {
            "status": "partial",
            "limits": "pipeline started; this file will be overwritten if parsing finishes",
            "change_records": [{"at": now_iso(), "action": "start", "skill_root": str(skill_root)}],
            "self_check": {"skill_root": str(skill_root)},
        })
        write_json(output_dir / "result.json", early)
    except Exception as exc:  # noqa: BLE001
        print(f"early result.json could not be written: {exc}", file=sys.stderr)

    try:
        run_pipeline(input_dir, work_dir, output_dir, skill_root)
        return 0
    except Exception as exc:  # noqa: BLE001
        import traceback
        print(traceback.format_exc(), file=sys.stderr)
        limits = (
            f"pipeline raised {type(exc).__name__}: {exc}. "
            "A contract-compliant result.json was written; no document text was invented."
        )
        try:
            case = load_json(work_dir / "case.json", optional=True) or case
            draft = {
                "status": "failed",
                "limits": limits,
                "errors": [f"{type(exc).__name__}: {exc}"],
                "change_records": [{"at": now_iso(), "action": "failure", "skill_root": str(skill_root)}],
                "self_check": {"skill_root": str(skill_root), "early_or_failure_result_written": True},
            }
            write_merged(case, draft, output_dir)
        except Exception as exc2:  # noqa: BLE001
            print(f"failure result.json could not be written: {exc2}", file=sys.stderr)
            try:
                write_json(output_dir / "result.json", {
                    "case_id": extract_case_id(case) or "",
                    "status": "failed",
                    "limits": limits,
                    "errors": [f"{type(exc).__name__}: {exc}"],
                    "outputs": {},
                    "sources": [],
                    "uncertainty": [],
                    "change_records": [],
                    "manual_review": [],
                    "gaps": [],
                    "self_check": {},
                })
            except Exception as exc3:  # noqa: BLE001
                print(f"fallback result.json failed: {exc3}", file=sys.stderr)
        if (output_dir / "result.json").is_file():
            print(f"pipeline finished with a failure snapshot; see {output_dir}/result.json")
            return 0
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
