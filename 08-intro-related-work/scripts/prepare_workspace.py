#!/usr/bin/env python3
"""Copy official case inputs into the work directory without modifying /input.

Records case_id and output_contract from the runtime case; never invents them.
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from common import (  # noqa: E402
    extract_case_id,
    extract_contract,
    language_guess,
    looks_like_bib,
    looks_like_this_work,
    unique,
    write_json,
)

PATH_EXT = (
    ".md", ".txt", ".bib", ".ris", ".tex", ".docx", ".doc", ".pdf",
    ".json", ".yaml", ".yml", ".csv", ".html", ".htm", ".enw", ".nbib",
    ".rtf", ".paragraph",
)
PATH_RE = re.compile(
    r"(?:/input/|/app/|/skills/|[A-Za-z0-9_./\-]+(?:%s))" % "|".join(re.escape(e) for e in PATH_EXT)
)
SKIP_NAMES = {".ds_store", "thumbs.db"}
CONSTRAINT_KEYS = (
    "language", "lang", "locale", "citation_style", "citationStyle", "style",
    "audience", "venue", "journal", "format", "word_limit", "wordLimit",
    "page_limit", "pageLimit", "this_work", "thisWork", "manuscript",
    "sources", "references", "bibliography", "materials",
)


def walk_strings(obj: Any, found: list[str]) -> None:
    if isinstance(obj, str):
        s = obj.strip()
        if not s or len(s) > 512:
            return
        if s.startswith(("/input/", "/app/", "./")) or s.endswith(PATH_EXT) or ("/" in s and s.endswith(PATH_EXT)):
            found.append(s)
        return
    if isinstance(obj, dict):
        for k, v in obj.items():
            if isinstance(k, str) and any(
                w in k.lower()
                for w in (
                    "path", "file", "paper", "pdf", "doc", "source", "artifact",
                    "material", "attachment", "manuscript", "bib", "reference",
                )
            ):
                if isinstance(v, str):
                    found.append(v)
                elif isinstance(v, list):
                    for item in v:
                        if isinstance(item, str):
                            found.append(item)
            walk_strings(v, found)
        return
    if isinstance(obj, list):
        for item in obj:
            walk_strings(item, found)


def extract_task_paths(text: str) -> list[str]:
    found = []
    for m in re.finditer(r"`([^`]{1,400})`", text or ""):
        s = m.group(1).strip()
        if s.endswith(PATH_EXT) or s.startswith("/input/"):
            found.append(s)
    for m in PATH_RE.finditer(text or ""):
        found.append(m.group(0).strip())
    return found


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


def collect_constraints(case: Any, task_text: str) -> dict[str, Any]:
    out: dict[str, Any] = {}
    if isinstance(case, dict):
        for key in CONSTRAINT_KEYS:
            if key in case and case[key] not in (None, ""):
                out[key] = case[key]
        nested = case.get("constraints") or case.get("requirements") or case.get("style")
        if isinstance(nested, dict):
            for k, v in nested.items():
                out.setdefault(k, v)
    # Light, conservative hints from the task text.
    patterns = {
        "citation_style": r"(APA|MLA|Chicago|GB/T\s*7714|国标|IEEE|ACS|Harvard|author-year|vancouver|著者-出版年|顺序编码)",
        "language": r"(中文|英文|English|Chinese|双语|简体中文)",
        "audience": r"(期刊|会议|基金|审稿|导师|同行|journal|conference)",
    }
    for key, pat in patterns.items():
        if key in out:
            continue
        m = re.search(pat, task_text or "", re.I)
        if m:
            out[key] = m.group(1)
    return out


def classify_role(path: Path, rel: str, text_head: str = "") -> str:
    name = rel.lower()
    if path.name.lower() in {"case.json", "task.md"}:
        return "meta"
    if looks_like_bib(name):
        return "bibliography"
    if looks_like_this_work(name, text_head):
        return "this_work"
    if any(h in name for h in ("source", "prior", "related", "literature", "papers", "已有", "相关工作")):
        return "prior_source"
    if path.suffix.lower() in {".pdf", ".docx", ".doc", ".tex", ".md", ".txt", ".html", ".htm", ".rtf"}:
        return "document"
    if path.suffix.lower() in {".json", ".yaml", ".yml", ".csv"}:
        return "structured"
    return "other"


def discover_resources() -> list[str]:
    found = []
    for p in (
        Path("/environment/resources.yaml"),
        Path("/app/environment/resources.yaml"),
        Path("environment/resources.yaml"),
    ):
        if p.is_file():
            found.append(str(p))
    return found


def main() -> int:
    parser = argparse.ArgumentParser(description="Prepare /app/work from /input without modifying inputs.")
    parser.add_argument("--input-dir", default="/input")
    parser.add_argument("--work-dir", default="/app/work")
    parser.add_argument("--summary", default="")
    args = parser.parse_args()

    input_dir = Path(args.input_dir)
    work_dir = Path(args.work_dir)
    work_dir.mkdir(parents=True, exist_ok=True)
    summary_path = Path(args.summary) if args.summary else work_dir / "case_summary.json"

    case_path = input_dir / "case.json"
    task_path = input_dir / "task.md"
    copied: list[dict[str, str]] = []
    missing: list[str] = []
    case: dict[str, Any] = {}
    warnings: list[str] = []
    task_text = ""

    def copy_file(src: Path, dest_name: str | None = None) -> Path:
        rel = dest_name
        if rel is None:
            try:
                rel = str(src.relative_to(input_dir.resolve()))
            except ValueError:
                rel = src.name
        dest = work_dir / "input_copy" / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.resolve() != src.resolve():
            shutil.copy2(src, dest)
        copied.append({"src": str(src), "dest": str(dest), "rel": rel})
        return dest

    if case_path.is_file():
        copy_file(case_path, "case.json")
        try:
            case = json.loads(case_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            warnings.append(f"case.json is not valid JSON: {exc}")
            case = {}
    else:
        missing.append(str(case_path))
        warnings.append("case.json is missing")

    if task_path.is_file():
        copy_file(task_path, "task.md")
        try:
            task_text = task_path.read_text(encoding="utf-8")
        except UnicodeDecodeError as exc:
            warnings.append(f"task.md is not valid UTF-8: {exc}")
            task_text = task_path.read_text(encoding="utf-8", errors="replace")
    else:
        missing.append(str(task_path))
        warnings.append("task.md is missing")

    found: list[str] = []
    walk_strings(case, found)
    found.extend(extract_task_paths(task_text))
    if input_dir.is_dir():
        for src in input_dir.rglob("*"):
            if src.is_file() and src.name.lower() not in SKIP_NAMES and not src.name.startswith("."):
                found.append(str(src))

    seen_src: set[str] = set()
    for raw in unique(found):
        src = resolve_src(raw, input_dir)
        if src is None:
            if "://" in raw:
                continue
            if Path(raw).name in {"case.json", "task.md"}:
                continue
            if any(raw.lower().endswith(ext) for ext in PATH_EXT) or raw.startswith("/input/"):
                missing.append(raw)
            continue
        key = str(src)
        if key in seen_src:
            continue
        seen_src.add(key)
        try:
            if input_dir.resolve() in src.resolve().parents or src.resolve() == (input_dir / src.name).resolve():
                copy_file(src)
            elif src.is_file():
                # Allow only files that were explicitly referenced and exist.
                copy_file(src)
        except OSError as exc:
            warnings.append(f"failed to copy {src}: {exc}")

    files: list[dict[str, Any]] = []
    copy_root = work_dir / "input_copy"
    if copy_root.is_dir():
        for p in sorted(copy_root.rglob("*")):
            if not p.is_file():
                continue
            rel = str(p.relative_to(copy_root))
            head = ""
            if p.suffix.lower() in {".md", ".txt", ".tex", ".bib", ".json", ".csv", ".html", ".htm"}:
                try:
                    head = p.read_text(encoding="utf-8", errors="replace")[:2000]
                except OSError:
                    head = ""
            role = classify_role(p, rel, head)
            files.append({"path": str(p), "rel": rel, "role": role, "suffix": p.suffix.lower(), "bytes": p.stat().st_size})

    contract, contract_key = extract_contract(case)
    case_id = extract_case_id(case)
    constraints = collect_constraints(case, task_text)
    lang = constraints.get("language") or constraints.get("lang") or language_guess(task_text, json.dumps(case, ensure_ascii=False) if case else "")
    if isinstance(lang, str) and re.search(r"中文|Chinese|zh", lang, re.I):
        lang = "zh"
    elif isinstance(lang, str) and re.search(r"英文|English|en", lang, re.I):
        lang = "en"

    if not any(f["role"] == "this_work" for f in files):
        warnings.append("no file was classified as this_work; contributions will stay incomplete unless the Agent assigns a source")
    if not any(f["role"] in {"prior_source", "document", "bibliography"} for f in files if f["rel"] not in {"case.json", "task.md"}):
        warnings.append("no prior-source or bibliography file was found")

    summary = {
        "case_id": case_id,
        "case_id_found": bool(case_id),
        "contract_key": contract_key,
        "has_output_contract": contract is not None,
        "output_contract": contract,
        "constraints": constraints,
        "language": lang,
        "task_excerpt": task_text[:4000],
        "copied": copied,
        "missing": unique(missing),
        "warnings": warnings,
        "files": files,
        "resources_yaml": discover_resources(),
        "input_dir": str(input_dir),
        "work_dir": str(work_dir),
    }
    write_json(summary_path, summary)
    print(f"wrote {summary_path}")
    print(f"case_id={'found:'+case_id if case_id else 'empty (not invented)'}")
    print(f"copied={len(copied)} missing={len(unique(missing))} files={len(files)}")
    for w in warnings:
        print("warning: " + w, file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
