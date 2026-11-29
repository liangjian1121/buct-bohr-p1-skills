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

from common import (  # noqa: E402
    SKIP_COPY_DIRS,
    SKIP_COPY_NAMES,
    extract_case_id,
    extract_contract,
    unique,
    write_json,
)

PATH_EXT = (
    ".md", ".txt", ".bib", ".ris", ".tex", ".docx", ".doc", ".pdf",
    ".json", ".yaml", ".yml", ".csv", ".html", ".htm", ".enw", ".nbib",
    ".rtf", ".paragraph", ".ttl", ".xml",
)
QUESTION_KEYS = ("questions", "question", "queries", "query", "asks", "qa", "task_questions")


def should_skip(path: Path, root: Path) -> bool:
    rel = path.relative_to(root)
    if any(part in SKIP_COPY_DIRS or part.startswith(".") for part in rel.parts):
        return True
    if path.name.lower() in SKIP_COPY_NAMES or path.name.startswith("."):
        return True
    return False


def copy_tree(input_dir: Path, work_dir: Path) -> list[str]:
    copied: list[str] = []
    if not input_dir.is_dir():
        return copied
    for src in input_dir.rglob("*"):
        if not src.is_file() or should_skip(src, input_dir):
            continue
        rel = src.relative_to(input_dir)
        dest = work_dir / "input_copy" / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dest)
        # Also flatten well-known names to the work root for easier lookup.
        if rel.parts[0] and len(rel.parts) == 1:
            flat = work_dir / src.name
            if not flat.exists():
                shutil.copy2(src, flat)
        copied.append(str(rel).replace("\\", "/"))
    return copied


def collect_questions(case: Any, task_text: str) -> list[dict[str, str]]:
    questions: list[dict[str, str]] = []

    def add(qid: str, text: str, origin: str) -> None:
        text = re.sub(r"\s+", " ", (text or "").strip())
        if len(text) < 4:
            return
        if any(q["text"] == text for q in questions):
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

    lines = (task_text or "").splitlines()
    q_pat = re.compile(
        r"^\s*(?:(?:Q(?:uestion)?\s*[-:]?\s*(\d+))|(?:(?:问题|题|查询)\s*[-:]?\s*(\d+))|(\d+)\s*[\.、\)])\s*(.+)$",
        re.I,
    )
    for line in lines:
        s = line.strip()
        m = q_pat.match(s)
        if not m:
            continue
        num = next(g for g in m.groups()[:-1] if g)
        body = m.group(m.lastindex) if m.lastindex else s
        if "?" in body or "？" in body or len(body) > 12:
            add(f"task.q{num}", body, "task.md")
    return questions


def main() -> int:
    parser = argparse.ArgumentParser(description="Copy /input to the work directory and record case metadata.")
    parser.add_argument("--input-dir", required=True)
    parser.add_argument("--work-dir", required=True)
    args = parser.parse_args()

    input_dir = Path(args.input_dir)
    work_dir = Path(args.work_dir)
    work_dir.mkdir(parents=True, exist_ok=True)

    case_path = input_dir / "case.json"
    task_path = input_dir / "task.md"
    case: Any = {}
    if case_path.is_file():
        try:
            case = json.loads(case_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            case = {"_error": f"case.json is not valid JSON: {exc}"}

    task_text = task_path.read_text(encoding="utf-8") if task_path.is_file() else ""
    copied = copy_tree(input_dir, work_dir)
    case_id = extract_case_id(case)
    contract, contract_key = extract_contract(case if isinstance(case, dict) else {})
    questions = collect_questions(case, task_text)

    expected = [
        "case.json",
        "task.md",
        "corpus-manifest.json",
        "material.json",
        "primary-material.json",
        "secondary-material.json",
    ]
    present = []
    missing = []
    for name in expected:
        if (input_dir / name).is_file() or any(Path(c).name == name for c in copied):
            present.append(name)
        elif name in {"case.json", "task.md"} or True:
            # Only mark known materials missing; case/task may also be absent.
            if not (input_dir / name).is_file():
                missing.append(name)

    inventory = {
        "case_id": case_id,
        "case_id_note": "copied from runtime case.json; empty if absent; never invented",
        "contract_key": contract_key,
        "has_output_contract": contract is not None,
        "copied_files": copied,
        "present_expected_files": present,
        "missing_expected_files": missing,
        "questions": questions,
        "input_dir": str(input_dir),
        "work_dir": str(work_dir),
        "notes": [
            "Only files that already exist under the input directory were copied.",
            "Root DOI/title/authors in a case or material file belong to the first paper only.",
            "Do not invent missing papers, paragraph ids, or PDF page numbers.",
        ],
    }
    write_json(work_dir / "inventory.json", inventory)
    write_json(work_dir / "case_meta.json", {
        "case_id": case_id,
        "output_contract": contract,
        "contract_key": contract_key,
    })
    print(f"copied {len(copied)} file(s); case_id={case_id or '(empty, not invented)'}")
    if missing:
        print("missing expected names: " + ", ".join(missing))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
