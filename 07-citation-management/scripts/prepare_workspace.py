#!/usr/bin/env python3
"""Copy official case inputs into the work directory without modifying /input.

This script does not invent manuscript or bibliography content. It only copies
files that already exist and writes a path summary for the agent.
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
from pathlib import Path
from typing import Any


PATH_EXT = (
    ".md",
    ".txt",
    ".bib",
    ".ris",
    ".tex",
    ".docx",
    ".doc",
    ".pdf",
    ".json",
    ".yaml",
    ".yml",
    ".csv",
    ".xml",
    ".html",
    ".enw",
    ".nbib",
)
PATH_RE = re.compile(r"(?:/input/|/app/|/skills/|[A-Za-z0-9_./-]+(?:%s))" % "|".join(re.escape(e) for e in PATH_EXT))


def walk_strings(obj: Any, found: list[str]) -> None:
    if isinstance(obj, str):
        s = obj.strip()
        if not s or len(s) > 512:
            return
        if s.startswith(("/input/", "/app/", "./")) or s.endswith(PATH_EXT) or "/" in s and s.endswith(PATH_EXT):
            found.append(s)
        return
    if isinstance(obj, dict):
        for k, v in obj.items():
            if isinstance(k, str) and any(w in k.lower() for w in ("path", "file", "manuscript", "library", "bib", "source", "artifact", "material")):
                if isinstance(v, str):
                    found.append(v)
            walk_strings(v, found)
        return
    if isinstance(obj, list):
        for item in obj:
            walk_strings(item, found)


def extract_task_paths(text: str) -> list[str]:
    found = []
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
        candidates.append(input_dir / raw[len("/input/") :])
    for c in candidates:
        try:
            if c.is_file():
                return c.resolve()
        except OSError:
            continue
    return None


def main() -> int:
    parser = argparse.ArgumentParser(description="Prepare /app/work from /input without modifying inputs.")
    parser.add_argument("--input-dir", default="/input")
    parser.add_argument("--work-dir", default="/app/work")
    parser.add_argument("--summary", default="", help="Optional JSON summary path (default: <work-dir>/case_summary.json)")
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
        task_text = ""

    found: list[str] = []
    walk_strings(case, found)
    found.extend(extract_task_paths(task_text))

    # Also copy other regular files already sitting in the input directory.
    if input_dir.is_dir():
        for src in input_dir.rglob("*"):
            if src.is_file() and src.name not in {".DS_Store"}:
                found.append(str(src))

    for raw in unique(found):
        src = resolve_src(raw, input_dir)
        if src is None:
            # Only record missing if it looked like an explicit path, not a bare word.
            if raw.startswith("/input/") or raw.startswith("/") or any(raw.endswith(e) for e in PATH_EXT):
                # Skip values that are clearly URLs or the case/task already copied.
                if "://" in raw:
                    continue
                if Path(raw).name in {"case.json", "task.md"}:
                    continue
                if not any(c["src"].endswith("/" + Path(raw).name) or c["src"] == raw for c in copied):
                    # do not flag every unmatched short token
                    if "/" in raw or raw.endswith(PATH_EXT):
                        if not any(Path(c["src"]).name == Path(raw).name for c in copied):
                            missing.append(raw)
            continue
        already = any(Path(c["src"]) == src for c in copied)
        if already:
            continue
        copy_file(src)

    contract = None
    if isinstance(case, dict):
        for key in ("output_contract", "expected_outputs", "required_outputs", "outputContract"):
            if key in case:
                contract = case[key]
                break

    case_id = ""
    if isinstance(case, dict):
        for key in ("case_id", "id", "caseId"):
            val = case.get(key)
            if isinstance(val, str) and val.strip():
                case_id = val.strip()
                break

    summary = {
        "case_id": case_id,
        "case_id_missing": not bool(case_id),
        "input_dir": str(input_dir),
        "work_dir": str(work_dir),
        "copied": copied,
        "missing": missing,
        "output_contract_present": contract is not None,
        "output_contract_type": type(contract).__name__ if contract is not None else None,
        "output_contract_keys": list(contract.keys()) if isinstance(contract, dict) else contract if isinstance(contract, list) else None,
        "warnings": warnings,
        "note": "只复制已存在的输入文件，不编造稿件或文献内容。output_contract 以 case.json 为准；本地公开题面可能不含该字段。",
    }
    summary_path.parent.mkdir(parents=True, exist_ok=True)
    summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"copied {len(copied)} file(s) into {work_dir}")
    print(f"summary: {summary_path}")
    if not case_id:
        print("case_id not found in case.json; do not invent one.", file=sys.stderr)
    if contract is None:
        print("output_contract not found in case.json; preserve any official fields if they appear later.", file=sys.stderr)
    if missing:
        print("unresolved paths: " + "; ".join(missing[:20]), file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
