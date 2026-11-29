#!/usr/bin/env python3
"""Copy official case inputs into the work directory without modifying /input.

Only existing files are copied. case_id and output_contract are recorded, never invented.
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

from common import extract_case_id, extract_contract, infer_direction, unique, write_json  # noqa: E402

PATH_EXT = (
    ".md", ".txt", ".tex", ".docx", ".doc", ".pdf",
    ".json", ".yaml", ".yml", ".csv", ".html", ".htm", ".rtf",
)
PATH_RE = re.compile(
    r"(?:/input/|/app/|/skills/|[A-Za-z0-9_./-]+(?:%s))" % "|".join(re.escape(e) for e in PATH_EXT)
)
SKIP_NAMES = {".ds_store", "thumbs.db"}
GLOSSARY_KEYS = ("glossary", "terminology", "term_table", "terms", "lexicon", "glossary_path")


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
                for w in ("path", "file", "paper", "pdf", "doc", "source", "artifact", "material", "attachment", "glossary")
            ):
                if isinstance(v, str):
                    found.append(v)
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


def collect_inline_glossary(case: Any) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    if not isinstance(case, dict):
        return entries
    for key in GLOSSARY_KEYS:
        val = case.get(key)
        if isinstance(val, list):
            for item in val:
                if isinstance(item, dict) and (item.get("source") or item.get("src") or item.get("term")):
                    entries.append(item)
                elif isinstance(item, str) and "\t" in item:
                    src, tgt = item.split("\t", 1)
                    entries.append({"source": src.strip(), "target": tgt.strip(), "locked": bool(tgt.strip())})
        elif isinstance(val, dict) and not any(k in val for k in ("path", "file")):
            for src, tgt in val.items():
                if isinstance(src, str) and isinstance(tgt, str):
                    entries.append({"source": src, "target": tgt, "locked": bool(tgt.strip())})
    return entries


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
        dest = work_dir / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.resolve() != src.resolve():
            shutil.copy2(src, dest)
        copied.append({"src": str(src), "dest": str(dest)})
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

    if task_path.is_file():
        copy_file(task_path, "task.md")
        task_text = task_path.read_text(encoding="utf-8")
    else:
        missing.append(str(task_path))

    found: list[str] = []
    walk_strings(case, found)
    found.extend(extract_task_paths(task_text))
    if input_dir.is_dir():
        for src in input_dir.rglob("*"):
            if src.is_file() and src.name.lower() not in SKIP_NAMES:
                found.append(str(src))

    for raw in unique(found):
        src = resolve_src(raw, input_dir)
        if src is None:
            if "://" in raw:
                continue
            if Path(raw).name in {"case.json", "task.md"}:
                continue
            if raw.startswith("/input/") or raw.startswith("/") or any(raw.endswith(e) for e in PATH_EXT):
                if "/" in raw or raw.endswith(PATH_EXT):
                    if not any(Path(c["src"]).name == Path(raw).name for c in copied):
                        missing.append(raw)
            continue
        if any(Path(c["src"]) == src for c in copied):
            continue
        copy_file(src)

    contract, contract_key = extract_contract(case)
    case_id = extract_case_id(case)
    direction = infer_direction(case, task_text)
    inline_glossary = collect_inline_glossary(case)

    paper_like = []
    glossary_files = []
    for item in copied:
        dest = Path(item["dest"])
        name = dest.name.lower()
        if name in {"case.json", "task.md", "case_summary.json"}:
            continue
        if dest.suffix.lower() in {".pdf", ".md", ".txt", ".docx", ".doc", ".tex", ".html", ".htm", ".rtf"}:
            if "glossary" not in name and "term" not in name:
                paper_like.append(item["dest"])
        if "glossary" in name or name in {"terms.json", "terminology.json", "lexicon.json"}:
            glossary_files.append(item["dest"])

    if direction["direction_assumed"]:
        warnings.append(
            "translation direction was inferred from case fields or text language; confirm before treating it as official"
        )

    summary = {
        "case_id": case_id,
        "case_id_missing": not bool(case_id),
        "input_dir": str(input_dir),
        "work_dir": str(work_dir),
        "copied": copied,
        "missing": unique(missing),
        "paper_candidates": paper_like,
        "glossary_files": glossary_files,
        "inline_glossary_entries": inline_glossary,
        "direction": direction,
        "output_contract_present": contract is not None,
        "output_contract_key": contract_key or None,
        "output_contract_type": type(contract).__name__ if contract is not None else None,
        "output_contract_keys": list(contract.keys()) if isinstance(contract, dict) else contract if isinstance(contract, list) else None,
        "warnings": warnings,
        "note": "只复制已存在的输入文件，不编造论文或译文。output_contract 与 case_id 以运行时 case.json 为准，缺失则留空，不编造。",
    }
    write_json(summary_path, summary)
    print(f"copied {len(copied)} file(s) into {work_dir}")
    print(f"summary: {summary_path}")
    if not case_id:
        print("case_id not found in case.json; do not invent one.", file=sys.stderr)
    if contract is None:
        print("output_contract not found in case.json; preserve any official fields if they appear later.", file=sys.stderr)
    if missing:
        print("unresolved paths: " + "; ".join(unique(missing)[:20]), file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
