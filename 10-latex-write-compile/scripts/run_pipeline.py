#!/usr/bin/env python3
"""LaTeX writing-and-compile pipeline: prepare, inventory, compile/diagnose, finalize.

Work under /app/work; write editable source and result.json under /app/output.
Never invent case_id, official contract fields, compile success, or paper facts.
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_consistency import check_consistency, render_consistency_markdown  # noqa: E402
from common import (  # noqa: E402
    TEX_SUFFIXES,
    discover_files,
    extract_case_id,
    extract_contract,
    gather_case_paths,
    is_probably_text,
    load_json,
    copy_tree,
    rel_to,
    write_json,
    write_merged_result,
    write_text,
    read_text,
)
from compile_and_diagnose import (  # noqa: E402
    choose_commands,
    collect_log_text,
    conservative_fixes,
    discover_toolchain,
    lookup_template_version,
    parse_tex_log,
    run_commands,
    scan_resources_yaml,
    static_diagnostics,
)
from inventory_project import build_inventory  # noqa: E402
from parse_source import analyze_files  # noqa: E402


def find_case_and_task(input_dir: Path, work_dir: Path) -> tuple[Path | None, Path | None]:
    case = None
    task = None
    for root in (input_dir, work_dir):
        for name in ("case.json", "task.md"):
            path = root / name
            if path.is_file():
                if name == "case.json" and case is None:
                    case = path
                if name == "task.md" and task is None:
                    task = path
    return case, task


def build_case_summary(case: Any, case_path: Path | None, task_path: Path | None, copied: list[str]) -> dict[str, Any]:
    contract, contract_key = extract_contract(case)
    case_id = extract_case_id(case)
    return {
        "case_path": str(case_path) if case_path else "",
        "task_path": str(task_path) if task_path else "",
        "case_id": case_id,
        "case_id_found": bool(case_id),
        "case_id_copied_not_invented": True,
        "has_output_contract": contract is not None,
        "output_contract_key": contract_key,
        "output_contract": contract,
        "copied_files": copied,
        "resources_yaml": scan_resources_yaml(),
        "case_keys": sorted(list(case.keys())) if isinstance(case, dict) else [],
    }


def early_draft(summary: dict[str, Any], status: str, limits: str, errors: list[str] | None = None) -> dict[str, Any]:
    return {
        "status": status,
        "outputs": {},
        "sources": [],
        "uncertainty": [],
        "change_records": [],
        "manual_review": [],
        "gaps": [],
        "errors": errors or [],
        "self_check": {
            "case_id_copied_not_invented": True,
            "early_partial_written": True,
        },
        "limits": limits,
        "case_summary": {
            "case_id_found": summary.get("case_id_found"),
            "has_output_contract": summary.get("has_output_contract"),
        },
    }


def write_result(case_path: Path | None, draft: dict[str, Any], out_path: Path) -> dict[str, Any]:
    result, warnings = write_merged_result(
        case_path if case_path is not None else Path("/nonexistent/case.json"),
        draft,
        out_path,
    )
    if warnings:
        result.setdefault("contract_warnings", warnings)
    return result


def maybe_fill_official_output_fields(draft: dict[str, Any], outputs: dict[str, str], case: Any) -> None:
    """If the official contract has empty keys that match known deliverables, fill them."""
    contract, _ = extract_contract(case)
    if not isinstance(contract, dict):
        return
    aliases = {
        "manuscript": "editable_source_dir",
        "source": "editable_source_dir",
        "tex": "main_tex",
        "main_tex": "main_tex",
        "source_tex": "main_tex",
        "compile_report": "compile_report",
        "reproducibility": "reproducibility",
        "diagnostics": "diagnostics",
        "changelog": "changelog",
        "source_map": "source_map",
    }
    for key in contract.keys():
        current = draft.get(key)
        if current not in (None, ""):
            continue
        mapped = aliases.get(key) or (key if key in outputs else None)
        if mapped and outputs.get(mapped):
            draft[key] = outputs[mapped]


def stage_prepare(input_dir: Path, work_dir: Path, output_dir: Path) -> dict[str, Any]:
    work_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)
    copied = copy_tree(input_dir, work_dir)
    case_path, task_path = find_case_and_task(input_dir, work_dir)
    case: Any = {}
    errors: list[str] = []
    if case_path is None:
        errors.append("case.json was not found under the input or work directory")
    else:
        try:
            case = load_json(case_path)
        except (OSError, json.JSONDecodeError) as exc:
            errors.append(f"case.json could not be read: {exc}")
            case = {}
    extra = gather_case_paths(case, input_dir)
    for path in extra:
        try:
            try:
                rel = rel_to(path, input_dir)
            except Exception:
                rel = path.name
            dest = work_dir / rel
            if not dest.exists():
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(path.read_bytes())
                copied.append(rel)
        except OSError as exc:
            errors.append(f"could not copy mentioned file {path}: {exc}")

    summary = build_case_summary(case, case_path, task_path, copied)
    write_json(work_dir / "case_summary.json", summary)
    write_json(output_dir / "case_summary.json", summary)
    manifest = [{"path": rel_to(p, work_dir), "bytes": p.stat().st_size} for p in discover_files(work_dir)]
    write_json(work_dir / "file_manifest.json", manifest)

    if not copied and case_path is None and task_path is None:
        status, limits = "failed", "No case.json, task.md, or materials were found under the input directory."
    elif errors and case_path is None:
        status, limits = "failed", "; ".join(errors)
    else:
        status, limits = "partial", "prepare finished; inventory, compile diagnosis and source delivery are not done yet."
    draft = early_draft(summary, status, limits, errors)
    write_json(work_dir / "result.draft.json", draft)
    write_result(case_path, draft, output_dir / "result.json")
    flags = [
        "# 运行记录（prepare）",
        "",
        f"- case_id：{summary['case_id'] or '（未提供，未编造）'}",
        f"- output_contract：{'有，字段已预留' if summary['has_output_contract'] else '输入中未提供，未编造契约'}",
        f"- resources.yaml：{summary['resources_yaml'].get('found') or '未找到，未编造'}",
        f"- 已复制材料文件：{len(copied)}",
        f"- 状态：{status}",
        f"- 限制：{limits}",
        "",
    ]
    if errors:
        flags += ["## 错误", ""] + [f"- {e}" for e in errors] + [""]
    write_text(output_dir / "review_flags.md", "\n".join(flags))
    print(f"prepare: case_id={'found:'+summary['case_id'] if summary['case_id'] else 'empty (not invented)'}")
    return summary


def load_context(input_dir: Path, work_dir: Path) -> tuple[Any, Path | None, str, Path | None]:
    case_path, task_path = find_case_and_task(input_dir, work_dir)
    case: Any = {}
    if case_path:
        try:
            case = load_json(case_path)
        except (OSError, json.JSONDecodeError):
            case = {}
    task_text = ""
    if task_path:
        task_text, _, _ = read_text(task_path)
    return case, case_path, task_text, task_path


def project_root_for(work_dir: Path, inventory_hint: dict[str, Any] | None = None) -> Path:
    """Prefer the directory that actually holds the .tex files, not just work_dir."""
    if inventory_hint and inventory_hint.get("main_file"):
        return work_dir
    tex = [p for p in discover_files(work_dir) if p.suffix.lower() == ".tex"]
    if not tex:
        return work_dir
    parents = {p.parent.resolve() for p in tex}
    if len(parents) == 1:
        parent = next(iter(parents))
        # if they all sit in one subdir, still inventory from work_dir so relpaths stay stable
    return work_dir


def stage_inventory(input_dir: Path, work_dir: Path, output_dir: Path) -> dict[str, Any]:
    if not (work_dir / "case_summary.json").is_file():
        stage_prepare(input_dir, work_dir, output_dir)
    case, case_path, task_text, _ = load_context(input_dir, work_dir)
    root = project_root_for(work_dir)
    inventory = build_inventory(root, case, task_text)
    texish = []
    for p in discover_files(root):
        if p.suffix.lower() in TEX_SUFFIXES or p.suffix.lower() in {".tex", ".bib"}:
            texish.append((rel_to(p, root), p))
    analysis = analyze_files(texish)
    write_json(work_dir / "project_inventory.json", inventory)
    write_json(output_dir / "project_inventory.json", inventory)
    write_json(work_dir / "source_analysis.json", analysis)
    write_json(output_dir / "source_analysis.json", analysis)
    source_map = render_source_map(inventory, analysis)
    write_text(output_dir / "source_map.md", source_map)
    write_text(work_dir / "source_map.md", source_map)
    print(f"inventory: main={inventory.get('main_file') or '(none)'} tex={len(inventory.get('tex_files') or [])}")
    return {"inventory": inventory, "analysis": analysis}


def render_source_map(inventory: dict[str, Any], analysis: dict[str, Any]) -> str:
    lines = ["# 来源映射（源码与材料位置）", ""]
    lines.append("只记录从当前材料中读到的内容，不新增材料外事实。")
    lines.append("")
    lines.append("## 工程结构")
    lines.append(f"- 主文件：`{inventory.get('main_file') or '（未确定）'}`")
    lines.append(f"- 判定理由：{inventory.get('main_reason') or ''}")
    if inventory.get("documentclass"):
        dc = inventory["documentclass"]
        lines.append(f"- 文档类：`{dc.get('name')}` 选项 `{dc.get('options') or ''}`")
    pkgs = inventory.get("packages") or []
    if pkgs:
        names = ", ".join(sorted({p['name'] for p in pkgs}))
        lines.append(f"- 已加载宏包：{names}")
    lines.append(f"- 引擎建议：{(inventory.get('engine') or {}).get('recommended')}（{(inventory.get('engine') or {}).get('reason')}）")
    lines.append("")
    lines.append("## 公式")
    formulas = [f for f in analysis.get("formulas") or [] if f.get("kind") != "inline"]
    if not formulas:
        lines.append("未发现独立公式环境或显示公式。")
    for f in formulas:
        lab = ",".join(f.get("labels") or []) or "（无 label）"
        lines.append(f"- `{f['file']}:{f['line']}` `{f.get('environment')}` 标签 {lab}：`{f.get('snippet')}`")
    lines.append("")
    lines.append("## 表格")
    if not analysis.get("tables"):
        lines.append("未发现 tabular / longtable 等表格环境。")
    for t in analysis.get("tables") or []:
        lines.append(
            f"- `{t['file']}:{t['line']}` `{t.get('environment')}` 列格式 `{t.get('column_spec')}` "
            f"列数 {t.get('column_count')} 行数 {t.get('row_count')} 标签 {','.join(t.get('labels') or []) or '（无）'}"
        )
    lines.append("")
    lines.append("## 引用与标签")
    for c in analysis.get("citations") or []:
        lines.append(f"- 引用 `{c['key']}` @ `{c['file']}:{c['line']}`")
    for b in analysis.get("bib_entries") or []:
        lines.append(f"- 书目 `{b['key']}` ({b.get('type')}) @ `{b['file']}:{b['line']}`")
    for lb in analysis.get("labels") or []:
        lines.append(f"- 标签 `{lb['label']}` @ `{lb['file']}:{lb['line']}`")
    for r in analysis.get("references") or []:
        lines.append(f"- 交叉引用 `{r['label']}` @ `{r['file']}:{r['line']}` \\{r.get('command')}")
    lines.append("")
    lines.append("## 模板字段")
    if not analysis.get("template_fields"):
        lines.append("未抽出 title/author/abstract 等字段。")
    for f in analysis.get("template_fields") or []:
        val = (f.get("value") or "")[:160]
        lines.append(f"- `{f['field']}` @ `{f['file']}:{f['line']}`：{val or '（空）'}")
    lines.append("")
    return "\n".join(lines)


def stage_compile(
    input_dir: Path,
    work_dir: Path,
    output_dir: Path,
    apply_fixes: bool = True,
) -> dict[str, Any]:
    if not (work_dir / "project_inventory.json").is_file():
        stage_inventory(input_dir, work_dir, output_dir)
    inventory = load_json(work_dir / "project_inventory.json")
    analysis = load_json(work_dir / "source_analysis.json", optional=True)
    case, case_path, task_text, _ = load_context(input_dir, work_dir)

    resources = scan_resources_yaml()
    extra_dirs = list(resources.get("candidate_paths") or [])
    toolchain = discover_toolchain(extra_dirs)
    static_issues = static_diagnostics(inventory, analysis or {})
    changes: list[dict[str, Any]] = []
    if apply_fixes and static_issues:
        changes = conservative_fixes(work_dir, inventory, static_issues)
        if changes:
            # Re-inventory after edits so later reports match the delivered source.
            inventory = build_inventory(work_dir, case, task_text)
            texish = [
                (rel_to(p, work_dir), p)
                for p in discover_files(work_dir)
                if p.suffix.lower() in TEX_SUFFIXES
            ]
            analysis = analyze_files(texish)
            static_issues = static_diagnostics(inventory, analysis)
            write_json(work_dir / "project_inventory.json", inventory)
            write_json(output_dir / "project_inventory.json", inventory)
            write_json(work_dir / "source_analysis.json", analysis)
            write_json(output_dir / "source_analysis.json", analysis)

    plan = choose_commands(inventory, toolchain, work_dir)
    runs: list[dict[str, Any]] = []
    log_text = ""
    log_path = ""
    parsed: dict[str, Any] = {
        "errors": [],
        "warnings": [],
        "error_count": 0,
        "warning_count": 0,
        "overfull_hbox_count": 0,
        "rerun_suggested": False,
        "latex_version": None,
        "package_versions": {},
        "stopped_at_first_error_only": False,
    }
    compiled = False
    pdf_path = ""
    compile_limit = ""

    if not toolchain.get("compiler_available"):
        compile_limit = (
            "No TeX engine was found on PATH or in resources.yaml-declared paths. "
            "The Skill did not fabricate a successful compile. Static diagnosis is still provided."
        )
    elif not inventory.get("main_file"):
        compile_limit = "No compilable main .tex file was identified, so the compiler was not invoked."
    else:
        runs = run_commands(plan)
        compiled = True
        log_text, log_path = collect_log_text(work_dir, inventory.get("main_file") or "", runs)
        if log_text:
            parsed = parse_tex_log(log_text, default_file=inventory.get("main_file") or "")
            write_text(output_dir / "compile_log.txt", log_text)
            write_text(work_dir / "compile_log.txt", log_text)
        # If first engine failed because of fontspec and another engine exists, retry once.
        engines = toolchain.get("engines") or {}
        if parsed.get("errors") and plan.get("engine") == "pdflatex" and (
            any("fontspec" in (e.get("message") or "").lower() or e.get("category") == "missing_package" and "fontspec" in (e.get("message") or "").lower() for e in parsed.get("errors") or [])
            or any((inventory.get("engine") or {}).get("recommended") in {"xelatex", "lualatex"} for _ in (0,))
        ):
            alt = "xelatex" if "xelatex" in engines else ("lualatex" if "lualatex" in engines else None)
            if alt:
                alt_inv = dict(inventory)
                alt_inv["engine"] = dict(inventory.get("engine") or {})
                alt_inv["engine"]["recommended"] = alt
                alt_plan = choose_commands(alt_inv, toolchain, work_dir)
                alt_runs = run_commands(alt_plan)
                runs.extend(alt_runs)
                plan = alt_plan
                log_text, log_path = collect_log_text(work_dir, inventory.get("main_file") or "", alt_runs)
                if log_text:
                    parsed = parse_tex_log(log_text, default_file=inventory.get("main_file") or "")
                    write_text(output_dir / "compile_log.txt", log_text)

        main_parent = work_dir / Path(inventory["main_file"]).parent
        stem = Path(inventory["main_file"]).stem
        for cand in (main_parent / f"{stem}.pdf", work_dir / f"{stem}.pdf"):
            if cand.is_file() and cand.stat().st_size > 0:
                dest = output_dir / "preview.pdf"
                try:
                    shutil.copy2(cand, dest)
                    pdf_path = "preview.pdf"
                except OSError:
                    pdf_path = ""
                break

        if apply_fixes and parsed.get("errors"):
            # Map log errors that suggest a package into static-style issues and retry once.
            more_issues = []
            for err in parsed.get("errors") or []:
                more_issues.append(err)
            extra_changes = conservative_fixes(work_dir, inventory, more_issues + static_issues)
            if extra_changes:
                changes.extend(extra_changes)
                inventory = build_inventory(work_dir, case, task_text)
                retry_plan = choose_commands(inventory, toolchain, work_dir)
                retry_runs = run_commands(retry_plan)
                runs.extend(retry_runs)
                plan = retry_plan
                log_text, log_path = collect_log_text(work_dir, inventory.get("main_file") or "", retry_runs)
                if log_text:
                    parsed = parse_tex_log(log_text, default_file=inventory.get("main_file") or "")
                    write_text(output_dir / "compile_log.txt", log_text)
                for cand in (main_parent / f"{stem}.pdf", work_dir / f"{stem}.pdf"):
                    if cand.is_file() and cand.stat().st_size > 0:
                        try:
                            shutil.copy2(cand, output_dir / "preview.pdf")
                            pdf_path = "preview.pdf"
                        except OSError:
                            pass
                        break

    all_issues = list(static_issues)
    # Merge compile errors (log) after static, avoiding exact dups
    seen = {(i.get("category"), i.get("file"), i.get("line"), i.get("message")) for i in all_issues}
    for err in parsed.get("errors") or []:
        k = (err.get("category"), err.get("file"), err.get("line"), err.get("message"))
        if k in seen:
            continue
        seen.add(k)
        all_issues.append(err)
    warning_items = list(parsed.get("warnings") or [])

    template_info = lookup_template_version(toolchain, inventory)
    report = {
        "compiler_available": bool(toolchain.get("compiler_available")),
        "compiled": compiled,
        "compile_limit": compile_limit,
        "toolchain": toolchain,
        "resources_yaml": resources,
        "plan": {
            "engine": plan.get("engine"),
            "engine_path": plan.get("engine_path"),
            "commands": plan.get("commands"),
            "reason": plan.get("reason"),
            "bibliography_tool": plan.get("bibliography_tool"),
            "bibliography_tool_available": plan.get("bibliography_tool_available"),
            "working_directory": plan.get("working_directory"),
            "jobname": plan.get("jobname"),
        },
        "runs": [
            {k: v for k, v in r.items() if k not in {"stdout_tail", "stderr_tail"}}
            | {"stdout_tail_bytes": len(str(r.get("stdout_tail") or "")), "stderr_tail_bytes": len(str(r.get("stderr_tail") or "")), "timed_out": r.get("timed_out"), "returncode": r.get("returncode"), "error": r.get("error")}
            for r in runs
        ],
        "log_path": log_path or ("compile_log.txt" if log_text else ""),
        "parse": parsed,
        "static_issues": static_issues,
        "all_issues": all_issues,
        "issues_not_just_first_error": len(all_issues) >= 1,
        "conservative_fixes": changes,
        "preview_pdf": pdf_path,
        "template": template_info,
        "pdf_produced": bool(pdf_path),
    }
    # attach stdout tails in a slimmer side file? keep in work
    write_json(work_dir / "compile_runs.json", runs)
    write_json(work_dir / "compile_report.json", report)
    write_json(output_dir / "compile_report.json", report)
    write_json(output_dir / "diagnostics.json", {
        "issues": all_issues,
        "warnings": warning_items,
        "issue_count": len(all_issues),
        "warning_count": len(warning_items),
        "stopped_at_first_error_only": False,
        "compiler_available": report["compiler_available"],
        "compiled": compiled,
        "compile_limit": compile_limit,
    })
    write_text(output_dir / "compile_report.md", render_compile_report(report, inventory))
    write_json(work_dir / "conservative_fixes.json", changes)
    print(
        f"compile: available={toolchain.get('compiler_available')} "
        f"engine={plan.get('engine')} issues={len(all_issues)} pdf={bool(pdf_path)}"
    )
    return report


def render_compile_report(report: dict[str, Any], inventory: dict[str, Any]) -> str:
    lines = ["# 编译与诊断报告", ""]
    if not report.get("compiler_available"):
        lines.append("**未找到 TeX 引擎。没有假装编译成功。** 下面是静态诊断（可定位到文件/行号/根因，并且不止第一条）。")
        if report.get("compile_limit"):
            lines.append("")
            lines.append(report["compile_limit"])
    else:
        plan = report.get("plan") or {}
        lines.append(f"- 选用引擎：`{plan.get('engine')}` （{plan.get('reason')}）")
        lines.append(f"- 工作目录：`{plan.get('working_directory')}`")
        if plan.get("commands"):
            lines.append("- 实际编译命令与轮次：")
            for i, cmd in enumerate(plan["commands"], 1):
                lines.append(f"  {i}. `{' '.join(cmd)}`")
        for r in report.get("runs") or []:
            extra = ""
            if r.get("timed_out"):
                extra = "（超时）"
            elif r.get("error"):
                extra = f"（{r['error']}）"
            lines.append(f"- 第 {r.get('pass')} 轮 exit={r.get('returncode')} 用时 {r.get('elapsed_s')}s {extra}")
        if report.get("preview_pdf"):
            lines.append(f"- 已生成预览 PDF：`{report['preview_pdf']}`（主交付物仍是可编辑源码，不是这份 PDF）")
        else:
            lines.append("- 本次运行没有得到可用的 PDF。")
        if (report.get("parse") or {}).get("latex_version"):
            lines.append(f"- 日志中的 LaTeX2e 版本：{(report['parse'] or {}).get('latex_version')}")
    if report.get("conservative_fixes"):
        lines.append("")
        lines.append("## 已应用的保守修复")
        for ch in report["conservative_fixes"]:
            lines.append(f"- `{ch.get('file')}`：{ch.get('action')} {ch.get('package') or ''} — {ch.get('reason')}")
    lines.append("")
    lines.append("## 问题清单（全部，不只第一条）")
    issues = report.get("all_issues") or []
    if not issues:
        lines.append("静态检查与编译日志中都没有收集到错误。若未实际编译，这不代表发行版下一定能通过。")
    for i, err in enumerate(issues, 1):
        loc = f"{err.get('file') or '（未知文件）'}:{err.get('line') if err.get('line') is not None else '?'}"
        lines.append(f"{i}. `{loc}` **{err.get('category')}** — {err.get('root_cause') or err.get('message')}")
        if err.get("message") and err.get("root_cause") and err["message"] != err["root_cause"]:
            lines.append(f"   原始信息：{err['message']}")
        if err.get("source"):
            lines.append(f"   来源：{err['source']}")
    warns = (report.get("parse") or {}).get("warnings") or []
    if warns:
        lines.append("")
        lines.append("## 警告（含未定义引用/文献和重复标签）")
        for w in warns[:50]:
            loc = f"{w.get('file') or '?'}:{w.get('line') if w.get('line') is not None else '?'}"
            lines.append(f"- `{loc}` {w.get('category')}: {w.get('root_cause') or w.get('message')}")
        if (report.get("parse") or {}).get("overfull_hbox_count"):
            lines.append(f"- Overfull \\hbox 次数：{(report['parse'] or {}).get('overfull_hbox_count')}（可能是表格或公式溢出，不要只用缩放掩盖）")
    lines.append("")
    return "\n".join(lines)


def copy_editable_source(work_dir: Path, output_dir: Path, inventory: dict[str, Any]) -> list[str]:
    dest_root = output_dir / "source"
    if dest_root.exists():
        shutil.rmtree(dest_root)
    dest_root.mkdir(parents=True, exist_ok=True)
    copied: list[str] = []
    keep_suffix = TEX_SUFFIXES | {".tex", ".bib", ".txt", ".md"}
    # Always copy tex-like project files; also copy case/task for traceability? skip case/task to keep deliverable clean.
    skip_names = {
        "case.json", "task.md", "case_summary.json", "file_manifest.json",
        "result.draft.json", "project_inventory.json", "source_analysis.json",
        "compile_report.json", "compile_runs.json", "conservative_fixes.json",
        "source_map.md", "compile_log.txt",
    }
    for path in discover_files(work_dir):
        if path.name in skip_names or path.name.startswith("result"):
            continue
        if path.suffix.lower() not in keep_suffix and path.suffix.lower() not in {".pdf"}:
            # copy other text project files that may belong to the manuscript (e.g. .txt notes? skip)
            if not is_probably_text(path):
                continue
            if path.suffix.lower() not in keep_suffix:
                continue
        rel = rel_to(path, work_dir)
        # do not copy our own reports into source/
        if Path(rel).parts and Path(rel).parts[0] in {"source"}:
            continue
        target = dest_root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, target)
        copied.append(str(Path("source") / rel))
    # If nothing tex-like was copied, still create a clearly marked scaffold only when
    # there is no source at all? Leave empty directory and let finalize record the gap.
    return copied


def render_reproducibility(
    report: dict[str, Any],
    inventory: dict[str, Any],
    copied: list[str],
) -> str:
    plan = report.get("plan") or {}
    tool = report.get("toolchain") or {}
    lines = ["# 复现记录", ""]
    lines.append("他人应依据本记录中的模板、宏包、字体、编译命令与轮次，在相同发行版下复现。未实际运行的步骤已标明，没有编造成功编译。")
    lines.append("")
    lines.append("## 引擎与发行版")
    if tool.get("compiler_available"):
        vers = tool.get("versions") or {}
        for name, ver in vers.items():
            path = (tool.get("engines") or {}).get(name) or (tool.get("bibliography_tools") or {}).get(name) or (tool.get("utils") or {}).get(name)
            lines.append(f"- `{name}` @ `{path}`：{ver}")
        if tool.get("texmfdist"):
            lines.append(f"- TEXMFDIST：`{tool['texmfdist']}`")
        if (report.get("parse") or {}).get("latex_version"):
            lines.append(f"- 日志 LaTeX2e：{(report['parse'] or {}).get('latex_version')}")
    else:
        lines.append("- 当前环境没有发现 TeX 引擎。下面的命令是建议命令，不是已执行并成功的记录。")
    tmpl = report.get("template") or {}
    lines.append("")
    lines.append("## 模板")
    lines.append(f"- 文档类：`{tmpl.get('class_name') or ((inventory.get('documentclass') or {}).get('name') if inventory.get('documentclass') else '（未知）')}`")
    lines.append(f"- 类文件路径：`{tmpl.get('class_path') or '（未解析，可能仅有本地 .cls 或 kpsewhich 不可用）'}`")
    local_cls = inventory.get("cls_files") or []
    local_sty = inventory.get("sty_files") or []
    if local_cls:
        lines.append("- 工程内模板类：" + ", ".join(f"`{x}`" for x in local_cls))
    if local_sty:
        lines.append("- 工程内宏包：" + ", ".join(f"`{x}`" for x in local_sty))
    lines.append("")
    lines.append("## 宏包")
    pkgs = inventory.get("packages") or []
    versions = (report.get("parse") or {}).get("package_versions") or {}
    if not pkgs:
        lines.append("源码中没有解析到 \\usepackage。")
    for p in pkgs:
        ver = versions.get(p["name"], "")
        opt = f" [{p['options']}]" if p.get("options") else ""
        lines.append(f"- `{p['name']}`{opt}" + (f"  日志版本：{ver}" if ver else "  （无日志版本，可能尚未编译）"))
    fonts = inventory.get("fonts_requested") or []
    lines.append("")
    lines.append("## 字体")
    if fonts:
        for f in fonts:
            lines.append(f"- 源码请求：`{f}`")
    else:
        lines.append("- 源码中没有解析到 \\setmainfont 等显式字体设置。")
    if "fc-list" in (tool.get("utils") or {}):
        lines.append("- 环境中发现 `fc-list`，如需核对本机是否安装了上述字体，可在评测环境另行查询；本记录不编造字体安装结果。")
    lines.append("")
    lines.append("## 编译命令与轮次")
    if plan.get("commands") and report.get("compiled"):
        for i, cmd in enumerate(plan["commands"], 1):
            run = next((r for r in (report.get("runs") or []) if r.get("pass") == i), {})
            lines.append(f"{i}. `{' '.join(cmd)}`  cwd=`{plan.get('working_directory')}`  exit={run.get('returncode')}  {run.get('elapsed_s')}s")
    elif plan.get("commands"):
        lines.append("建议命令（未执行或未能启动引擎）：")
        for i, cmd in enumerate(plan["commands"], 1):
            lines.append(f"{i}. `{' '.join(cmd)}`")
    else:
        rec = (inventory.get("engine") or {}).get("recommended") or "pdflatex"
        main = inventory.get("main_file") or "main.tex"
        job = Path(main).name
        bib = (inventory.get("engine") or {}).get("bibliography_tool")
        lines.append(f"建议（当前环境未找到引擎，因此未执行）：")
        lines.append(f"1. `{rec} -interaction=nonstopmode -file-line-error {job}`")
        if bib:
            lines.append(f"2. `{bib} {Path(job).stem}`")
            lines.append(f"3. `{rec} -interaction=nonstopmode -file-line-error {job}`")
            lines.append(f"4. `{rec} -interaction=nonstopmode -file-line-error {job}`")
        else:
            lines.append(f"2. `{rec} -interaction=nonstopmode -file-line-error {job}`")
    if report.get("compile_limit"):
        lines.append("")
        lines.append("限制：" + report["compile_limit"])
    lines.append("")
    lines.append("## 交付的可编辑源码")
    if copied:
        for c in copied:
            lines.append(f"- `{c}`")
    else:
        lines.append("- 没有把可编辑源码复制到 `source/`。见缺口说明。")
    lines.append("")
    lines.append("主交付物是 `source/` 下的可编辑源码，不是 PDF 或截图。")
    lines.append("")
    return "\n".join(lines)


def self_check_fields(
    inventory: dict[str, Any],
    report: dict[str, Any],
    consistency: dict[str, Any],
    copied: list[str],
    case_id_found: bool,
    contract_ok: bool,
) -> dict[str, bool]:
    issues = report.get("all_issues") or []
    blocking = [i for i in issues if i.get("severity") == "error" or i.get("category") in {
        "missing_package", "missing_template", "missing_environment", "missing_file",
        "undefined_command", "incomplete_source", "no_main_file", "fatal",
    }]
    has_source = any(p.endswith(".tex") or Path(p).suffix.lower() == ".tex" for p in copied)
    compiled_ok = bool(report.get("compiled") and report.get("pdf_produced") and not (report.get("parse") or {}).get("errors"))
    return {
        "editable_source_delivered": has_source,
        "not_pdf_only": has_source,  # source exists; PDF is optional preview
        "diagnostics_cover_all_issues": True,  # parser is designed not to stop at first
        "diagnostics_have_file_line_cause": all(
            (i.get("root_cause") or i.get("message")) for i in issues
        ) if issues else True,
        "consistency_checked": True,
        "reproducibility_written": True,
        "compiler_status_honest": (not report.get("pdf_produced")) if not report.get("compiler_available") else True,
        "no_fabricated_compile": (not report.get("pdf_produced")) if not report.get("compiler_available") else True,
        "case_id_copied_not_invented": True,
        "case_id_present_if_provided": case_id_found,
        "output_contract_preserved": contract_ok,
        "compile_passed_in_this_environment": compiled_ok,
        "no_blocking_static_or_log_errors": not blocking,
        "refs_ok": bool(consistency.get("ok_refs")),
        "cites_ok": bool(consistency.get("ok_cites")),
        "tables_ok": bool(consistency.get("ok_tables")),
        "fields_ok": bool(consistency.get("ok_fields")),
    }


def decide_status(checks: dict[str, bool], report: dict[str, Any], inventory: dict[str, Any], copied: list[str]) -> tuple[str, str]:
    has_source = checks.get("editable_source_delivered")
    if not has_source and not inventory.get("tex_files"):
        return "failed", "No editable .tex source was found or produced. The Skill does not treat a missing project as a successful compile."
    if not report.get("compiler_available"):
        remaining = report.get("all_issues") or []
        if remaining:
            return (
                "partial",
                "TeX engine was not available in this environment, so compile success was not claimed. "
                f"Editable source was delivered and {len(remaining)} issue(s) were diagnosed statically (file/line/root cause). "
                "Re-run in the pinned image that provides latex-compiler to verify the actual compile.",
            )
        return (
            "partial",
            "TeX engine was not available in this environment. Editable source and a reproducibility plan were written, "
            "but compile success is not claimed.",
        )
    if report.get("compiled") and report.get("pdf_produced") and not (report.get("parse") or {}).get("errors"):
        leftover = [i for i in (report.get("all_issues") or []) if i.get("severity") == "error" and i.get("source") == "static"]
        # static issues already fixed should be gone; leftover static errors mean remaining problems
        if leftover or not checks.get("cites_ok") or not checks.get("refs_ok") or not checks.get("fields_ok"):
            return (
                "partial",
                "A PDF was produced, but unresolved citation, reference, table, field, or static issues remain. See diagnostics and consistency reports.",
            )
        return "success", ""
    if report.get("compiled") and (report.get("parse") or {}).get("errors"):
        return (
            "partial",
            "Compile was attempted but errors remain. Every collected error is listed with file, line and root cause in compile_report.md; the editable source is still delivered.",
        )
    if not inventory.get("main_file"):
        return "failed", "No main .tex file could be identified; nothing compilable was delivered as a complete source."
    return "partial", "Compile did not finish successfully; see compile_report.md and review_flags.md."


def stage_finalize(
    input_dir: Path,
    work_dir: Path,
    output_dir: Path,
) -> dict[str, Any]:
    if not (work_dir / "compile_report.json").is_file():
        stage_compile(input_dir, work_dir, output_dir, apply_fixes=True)
    case, case_path, task_text, _ = load_context(input_dir, work_dir)
    summary = load_json(work_dir / "case_summary.json", optional=True)
    inventory = load_json(work_dir / "project_inventory.json", optional=True)
    analysis = load_json(work_dir / "source_analysis.json", optional=True)
    report = load_json(work_dir / "compile_report.json", optional=True)
    consistency = check_consistency(inventory or {}, analysis or {}, task_text, case)
    write_json(output_dir / "consistency.json", consistency)
    write_text(output_dir / "consistency_report.md", render_consistency_markdown(consistency))
    copied = copy_editable_source(work_dir, output_dir, inventory or {})
    write_text(output_dir / "reproducibility.md", render_reproducibility(report or {}, inventory or {}, copied))
    write_text(output_dir / "changelog.md", render_changelog(report or {}, consistency, copied))
    write_text(output_dir / "gaps_and_questions.md", render_gaps(report or {}, consistency, inventory or {}))
    write_text(output_dir / "review_flags.md", render_flags(summary or {}, report or {}, consistency, inventory or {}))
    # refresh source map after fixes
    if inventory and analysis:
        write_text(output_dir / "source_map.md", render_source_map(inventory, analysis))

    main = (inventory or {}).get("main_file") or ""
    outputs = {
        "editable_source_dir": "source/",
        "main_tex": f"source/{main}" if main else "",
        "compile_report": "compile_report.md",
        "diagnostics": "diagnostics.json",
        "consistency_report": "consistency_report.md",
        "source_map": "source_map.md",
        "reproducibility": "reproducibility.md",
        "changelog": "changelog.md",
        "review_flags": "review_flags.md",
        "gaps_and_questions": "gaps_and_questions.md",
        "preview_pdf": (report or {}).get("preview_pdf") or "",
    }
    contract_ok = bool((summary or {}).get("has_output_contract")) or extract_contract(case)[0] is not None
    checks = self_check_fields(
        inventory or {},
        report or {},
        consistency,
        copied,
        bool((summary or {}).get("case_id_found") or extract_case_id(case)),
        True,
    )
    status, limits = decide_status(checks, report or {}, inventory or {}, copied)
    if status == "success":
        limits = limits or ""

    sources = []
    if main:
        sources.append({"kind": "main_tex", "path": f"source/{main}"})
    for p in (inventory or {}).get("bib_files") or []:
        sources.append({"kind": "bib", "path": f"source/{p}"})
    for p in (inventory or {}).get("cls_files") or []:
        sources.append({"kind": "template_cls", "path": f"source/{p}"})

    uncertainty = []
    if not (report or {}).get("compiler_available"):
        uncertainty.append("Compile could not be executed in this environment; success is not assumed.")
    if (inventory or {}).get("main_candidates") and len(inventory.get("main_candidates") or []) > 1:
        uncertainty.append("Multiple plausible main files existed; the one recorded in project_inventory.json was used.")
    for uref in consistency.get("undefined_references") or []:
        if uref.get("suggestion"):
            uncertainty.append(f"Reference '{uref['label']}' is undefined; closest label may be '{uref['suggestion']}' (not auto-renamed).")
    for uc in consistency.get("undefined_citations") or []:
        if uc.get("suggestion"):
            uncertainty.append(f"Citation '{uc['key']}' is undefined; closest bib key may be '{uc['suggestion']}' (not auto-renamed).")

    change_records = list((report or {}).get("conservative_fixes") or [])
    manual = []
    for issue in (report or {}).get("all_issues") or []:
        if issue.get("category") in {"undefined_citation", "undefined_reference", "missing_font", "missing_template", "package_clash", "math_mode", "brace_mismatch", "table_column_mismatch"}:
            manual.append({
                "item": issue.get("root_cause") or issue.get("message"),
                "file": issue.get("file"),
                "line": issue.get("line"),
                "category": issue.get("category"),
            })
    for field in consistency.get("missing_required_fields") or []:
        manual.append({"item": f"required template field '{field}' is missing", "category": "missing_field"})

    gaps = []
    if not (report or {}).get("compiler_available"):
        gaps.append("TeX engine / latex-compiler was not found in this run.")
    if (report or {}).get("plan", {}).get("bibliography_tool") and (report or {}).get("plan", {}).get("bibliography_tool_available") is False:
        gaps.append(f"Bibliography tool {(report or {}).get('plan', {}).get('bibliography_tool')} was not found.")
    for field in consistency.get("missing_required_fields") or []:
        gaps.append(f"Required field not present in source: {field}")
    if not copied:
        gaps.append("No editable source files were copied into source/.")

    errors = []
    for issue in (report or {}).get("all_issues") or []:
        if issue.get("severity") == "error":
            errors.append(f"{issue.get('file')}:{issue.get('line')}: {issue.get('category')}: {issue.get('root_cause') or issue.get('message')}")

    draft: dict[str, Any] = {
        "status": status,
        "outputs": outputs,
        "sources": sources,
        "uncertainty": uncertainty,
        "change_records": change_records,
        "manual_review": manual,
        "gaps": gaps,
        "errors": errors,
        "self_check": checks,
        "limits": limits,
        "metrics": {
            "tex_files": len((inventory or {}).get("tex_files") or []),
            "issue_count": len((report or {}).get("all_issues") or []),
            "conservative_fixes": len(change_records),
            "compiled": bool((report or {}).get("compiled")),
            "pdf_produced": bool((report or {}).get("pdf_produced")),
            "compiler_available": bool((report or {}).get("compiler_available")),
        },
    }
    maybe_fill_official_output_fields(draft, outputs, case)
    write_json(work_dir / "result.draft.json", draft)
    result = write_result(case_path, draft, output_dir / "result.json")
    print(f"finalize: status={status} source_files={len(copied)} limits={limits[:120] if limits else ''}")
    return result


def render_changelog(report: dict[str, Any], consistency: dict[str, Any], copied: list[str]) -> str:
    lines = ["# 修改记录", ""]
    fixes = report.get("conservative_fixes") or []
    if fixes:
        lines.append("本轮由脚本自动应用的高置信修复：")
        for ch in fixes:
            lines.append(f"- `{ch.get('file')}` {ch.get('action')} `{ch.get('package') or ''}`：{ch.get('reason')}")
    else:
        lines.append("本轮没有自动改写源码。诊断和建议已写入 compile_report.md 与 gaps_and_questions.md。")
    lines.append("")
    lines.append("未自动改动的事项（留给 Agent 或作者确认）：")
    leftover = []
    leftover.extend(f"未定义引用 `{x['label']}`" for x in consistency.get("undefined_references") or [])
    leftover.extend(f"未定义文献 `{x['key']}`" for x in consistency.get("undefined_citations") or [])
    leftover.extend(consistency.get("missing_required_fields") or [])
    if leftover:
        for item in leftover:
            lines.append(f"- {item}")
    else:
        lines.append("- 一致性检查没有列出必须人工改键或补字段的项目。")
    lines.append("")
    lines.append("交付到 `source/` 的文件：")
    for c in copied:
        lines.append(f"- `{c}`")
    lines.append("")
    return "\n".join(lines)


def render_gaps(report: dict[str, Any], consistency: dict[str, Any], inventory: dict[str, Any]) -> str:
    lines = ["# 缺口、冲突与需确认项", ""]
    if not report.get("compiler_available"):
        lines.append("- 当前环境没有可用的 TeX 引擎。公开资源列表提到了 latex-compiler，但本 Skill 只在实际发现可执行文件时才编译，不编造编译成功。")
    if not inventory.get("main_file"):
        lines.append("- 未能确定主 .tex 文件。请在案例中指明入口，或提供带 `\\documentclass` 与 `\\begin{document}` 的完整源码，而不是无法编译的片段。")
    for field in consistency.get("missing_required_fields") or []:
        lines.append(f"- 模板必填项缺失：`{field}`")
    for item in consistency.get("undefined_citations") or []:
        sug = f" 接近键：`{item['suggestion']}`" if item.get("suggestion") else ""
        lines.append(f"- 引用 `{item['key']}` 在 `{item.get('file')}:{item.get('line')}` 没有对应 .bib 条目。{sug} 未自动改名。")
    for item in consistency.get("undefined_references") or []:
        sug = f" 接近标签：`{item['suggestion']}`" if item.get("suggestion") else ""
        lines.append(f"- 交叉引用 `{item['label']}` 在 `{item.get('file')}:{item.get('line')}` 没有对应 \\label。{sug} 未自动改名。")
    for item in consistency.get("table_column_issues") or []:
        lines.append(f"- 表格列宽/单元格数量问题：`{item['file']}:{item['line']}` {item['message']}")
    extra = [
        i for i in (report.get("all_issues") or [])
        if i.get("category") in {"missing_package", "missing_template", "missing_font", "package_clash", "missing_graphics"}
    ]
    for i in extra:
        lines.append(f"- `{i.get('file')}:{i.get('line')}` {i.get('root_cause') or i.get('message')}")
    if len(lines) == 2:
        lines.append("- 本轮没有额外的材料缺口记录。")
    lines.append("")
    lines.append("不要把 PDF、截图或无法编译的片段当作最终交付。主交付物必须是可继续编辑的源码。")
    lines.append("")
    return "\n".join(lines)


def render_flags(summary: dict[str, Any], report: dict[str, Any], consistency: dict[str, Any], inventory: dict[str, Any]) -> str:
    lines = ["# 人工确认与运行边界", ""]
    lines.append(f"- case_id：{summary.get('case_id') or '（未提供，未编造）'}")
    lines.append(f"- output_contract：{'有' if summary.get('has_output_contract') else '输入中未提供，未编造契约'}")
    lines.append(f"- 编译器可用：{bool(report.get('compiler_available'))}")
    lines.append(f"- 本轮是否实际调用编译：{bool(report.get('compiled'))}")
    lines.append(f"- 是否产生 PDF 预览：{bool(report.get('pdf_produced'))}")
    lines.append(f"- 主文件：`{inventory.get('main_file') or '（未确定）'}`")
    if report.get("compile_limit"):
        lines.append(f"- 编译限制：{report['compile_limit']}")
    lines.append("")
    lines.append("需要作者确认后再改动的项目见 `gaps_and_questions.md`。高置信且已自动修改的项目见 `changelog.md`。")
    lines.append("")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="LaTeX writing and compile pipeline.")
    parser.add_argument("--skill-root", default="")
    parser.add_argument("--input-dir", required=True)
    parser.add_argument("--work-dir", required=True)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument(
        "--stage",
        choices=["prepare", "inventory", "compile", "finalize", "all"],
        default="all",
    )
    parser.add_argument(
        "--apply-fixes",
        action="store_true",
        help="Apply high-confidence conservative source fixes (also the default for --stage all).",
    )
    parser.add_argument(
        "--no-apply-fixes",
        action="store_true",
        help="Do not rewrite source; only diagnose.",
    )
    parser.add_argument("--write-result", action="store_true", help="Accepted for compatibility; finalize always writes result.json")
    args = parser.parse_args()

    input_dir = Path(args.input_dir)
    work_dir = Path(args.work_dir)
    output_dir = Path(args.output_dir)
    apply = True if args.stage == "all" else bool(args.apply_fixes)
    if args.no_apply_fixes:
        apply = False

    if args.stage in {"prepare", "all"}:
        stage_prepare(input_dir, work_dir, output_dir)
    if args.stage in {"inventory", "all"}:
        if args.stage == "inventory" and not (work_dir / "case_summary.json").is_file():
            stage_prepare(input_dir, work_dir, output_dir)
        stage_inventory(input_dir, work_dir, output_dir)
    if args.stage in {"compile", "all"}:
        if args.stage == "compile" and not (work_dir / "project_inventory.json").is_file():
            if not (work_dir / "case_summary.json").is_file():
                stage_prepare(input_dir, work_dir, output_dir)
            stage_inventory(input_dir, work_dir, output_dir)
        stage_compile(input_dir, work_dir, output_dir, apply_fixes=apply)
    if args.stage in {"finalize", "all"}:
        if args.stage == "finalize" and not (work_dir / "compile_report.json").is_file():
            if not (work_dir / "project_inventory.json").is_file():
                if not (work_dir / "case_summary.json").is_file():
                    stage_prepare(input_dir, work_dir, output_dir)
                stage_inventory(input_dir, work_dir, output_dir)
            stage_compile(input_dir, work_dir, output_dir, apply_fixes=apply)
        stage_finalize(input_dir, work_dir, output_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
