#!/usr/bin/env python3
"""Copy official case inputs into the work directory without modifying /input.

Only existing files are copied. case_id and output_contract are recorded, never invented.
Used by the literature document-parsing Skill.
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

from common import extract_case_id, extract_contract, unique, write_json  # noqa: E402

PATH_EXT = (
    ".md", ".txt", ".bib", ".ris", ".tex", ".docx", ".doc", ".pdf",
    ".json", ".yaml", ".yml", ".csv", ".html", ".htm", ".enw", ".nbib",
    ".rtf", ".paragraph",
)
PATH_RE = re.compile(
    r"(?:/input/|/app/|/skills/|[A-Za-z0-9_./-]+(?:%s))" % "|".join(re.escape(e) for e in PATH_EXT)
)
SKIP_NAMES = {".ds_store", "thumbs.db"}
QUESTION_KEYS = ("questions", "question", "queries", "query", "asks", "qa", "task_questions")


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
                for w in ("path", "file", "paper", "pdf", "doc", "source", "artifact", "material", "attachment")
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


def collect_questions(case: Any, task_text: str) -> list[dict[str, str]]:
    questions: list[dict[str, str]] = []

    def add(qid: str, text: str, origin: str) -> None:
        text = re.sub(r"\s+", " ", (text or "").strip())
        if len(text) < 4:
            return
        questions.append({"id": qid, "text": text, "origin": origin})

    if isinstance(case, dict):
        for key in QUESTION_KEYS:
            val = case.get(key)
            if isinstance(val, str) and val.strip():
                add(f"case.{key}", val, f"case.json:{key}")
            elif isinstance(val, list):
                for i, item in enumerate(val, 1):
                    if isinstance(item, str):
                        add(f"case.{key}.{i}", item, f"case.json:{key}")
                    elif isinstance(item, dict):
                        t = item.get("text") or item.get("question") or item.get("q") or ""
                        qid = str(item.get("id") or f"case.{key}.{i}")
                        add(qid, str(t), f"case.json:{key}")

    # Numbered or explicit questions in task.md. Keep this conservative.
    lines = (task_text or "").splitlines()
    buf: list[str] = []
    current_id = ""
    q_pat = re.compile(
        r"^\s*(?:(?:Q(?:uestion)?\s*[-:]?\s*(\d+))|(?:(?:问题|题)\s*[-:]?\s*(\d+))|(\d+)\s*[\.、\)]|(?:\(?(\d+)\)\s*))\s*(.+)$",
        re.I,
    )
    explicit = re.compile(r"(请回答|请说明|请判断|what is|why does|how many|根据原文|原文是否)", re.I)

    def flush() -> None:
        nonlocal buf, current_id
        if buf and current_id:
            add(current_id, " ".join(buf), "task.md")
        buf, current_id = [], ""

    for line in lines:
        s = line.strip()
        m = q_pat.match(s)
        if m and (explicit.search(s) or ("?" in s or "？" in s) or len(s) > 8):
            flush()
            num = next((g for g in m.groups()[:-1] if g), str(len(questions) + 1))
            current_id = f"task.q{num}"
            buf = [m.group(m.lastindex) or s]
            continue
        if current_id:
            if not s:
                flush()
            elif s.startswith("#") and not s.startswith("##"):
                flush()
            else:
                buf.append(s)
    flush()

    # Dedup by text
    out, seen = [], set()
    for q in questions:
        key = q["text"]
        if key in seen:
            continue
        seen.add(key)
        out.append(q)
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
    questions = collect_questions(case, task_text)

    paper_like = []
    for item in copied:
        name = Path(item["dest"]).name.lower()
        if name in {"case.json", "task.md", "case_summary.json"}:
            continue
        if Path(item["dest"]).suffix.lower() in {
            ".pdf", ".md", ".txt", ".docx", ".doc", ".tex", ".html", ".htm", ".rtf"
        }:
            paper_like.append(item["dest"])

    summary = {
        "case_id": case_id,
        "case_id_missing": not bool(case_id),
        "input_dir": str(input_dir),
        "work_dir": str(work_dir),
        "copied": copied,
        "missing": unique(missing),
        "paper_candidates": paper_like,
        "questions": questions,
        "output_contract_present": contract is not None,
        "output_contract_key": contract_key or None,
        "output_contract_type": type(contract).__name__ if contract is not None else None,
        "output_contract_keys": list(contract.keys()) if isinstance(contract, dict) else contract if isinstance(contract, list) else None,
        "warnings": warnings,
        "note": "只复制已存在的输入文件，不编造论文内容。output_contract 与 case_id 以运行时 case.json 为准，缺失则留空，不编造。",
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
