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

try:
    SCRIPT_DIR = Path(__file__).resolve().parent
except (NameError, TypeError, OSError):
    SCRIPT_DIR = Path.cwd()
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

_COMMON_IMPORT_ERROR = None
try:
    from common import extract_case_id, extract_contract, now_iso, unique, write_json  # noqa: E402
except Exception as _imp_exc:  # noqa: BLE001
    _COMMON_IMPORT_ERROR = _imp_exc

PATH_EXT = (
    ".md", ".txt", ".tex", ".docx", ".doc", ".pdf",
    ".json", ".yaml", ".yml", ".csv", ".html", ".htm", ".rtf", ".ttl",
    ".xml", ".nxml", ".jats", ".xhtml",
)
PATH_RE = re.compile(
    r"(?:/input/|/app/|/skills/|[A-Za-z0-9_./-]+(?:%s))" % "|".join(re.escape(e) for e in PATH_EXT)
)
SKIP_NAMES = {".ds_store", "thumbs.db"}
SKIP_COPY_NAMES = {
    "result.json", "assertions.json", "assertions.ttl", "assertions.md",
    "quality_report.md", "quality_report.json",
}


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


def resolve_src(raw: str, input_dir: Path) -> Path | None:
    raw = (raw or "").strip().strip("`\"'")
    if not raw or raw.endswith("/"):
        return None
    candidates = []
    p = Path(raw)
    if p.is_absolute():
        candidates.append(p)
    candidates.append(input_dir / raw)
    if raw.startswith("/input/"):
        candidates.append(input_dir / raw[len("/input/"):])
    name = Path(raw).name
    if name:
        candidates.append(input_dir / name)
    for c in candidates:
        try:
            if c.is_file():
                return c.resolve()
        except OSError:
            continue
    return None


def copy_file(src: Path, dest_dir: Path, input_root: Path | None = None) -> Path | None:
    if src.name.lower() in SKIP_NAMES or src.name.startswith("."):
        return None
    dest_dir.mkdir(parents=True, exist_ok=True)
    rel = Path(src.name)
    if input_root is not None:
        try:
            if src.resolve().is_relative_to(input_root.resolve()):
                rel = src.resolve().relative_to(input_root.resolve())
        except (OSError, ValueError, AttributeError):
            rel = Path(src.name)
    dest = dest_dir / rel
    try:
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.exists() and dest.resolve() == src.resolve():
            return dest
        shutil.copy2(src, dest)
        return dest
    except OSError:
        return None



EMBED_KEYS = {
    "paper", "papers", "text", "content", "body", "abstract", "material",
    "materials", "document", "documents", "full_text", "fulltext", "article",
    "passage", "passages", "paragraph", "paragraphs", "source_text", "sourcetext",
    "html", "xml", "jats", "markdown", "md", "paper_text", "papertext",
    "raw_text", "rawtext", "article_xml", "article_text", "input_text",
}



def rel_to_work(dest: Path, work_dir: Path) -> str:
    try:
        return str(dest.resolve().relative_to(work_dir.resolve()))
    except (OSError, ValueError):
        return dest.name


def looks_like_embedded_document(text: str) -> bool:
    s = (text or "").strip()
    if len(s) < 120:
        return False
    if s.startswith(("/", "./")) and "\n" not in s and len(s) < 400:
        return False
    if s.lower().startswith("http://") or s.lower().startswith("https://"):
        if "\n" not in s and len(s) < 500:
            return False
    return (
        "\n" in s
        or "。" in s
        or ". " in s
        or s.lstrip().startswith("<?xml")
        or s.lstrip().startswith("<article")
        or "abstract" in s.lower()
    )


def harvest_embedded(case: Any, work_dir: Path) -> list[str]:
    """Copy long document-like strings out of case.json into work files.

    The written files contain only the original field text. Provenance is recorded
    in case_summary.json. Nothing is invented.
    """
    written: list[str] = []
    counter = 0

    def write_blob(key: str, text: str) -> None:
        nonlocal counter
        if not looks_like_embedded_document(text):
            return
        counter += 1
        raw = text.lstrip()
        if raw.startswith("<?xml") or raw.startswith("<article") or raw.startswith("<!DOCTYPE article"):
            name = f"embedded_from_case_{counter}.nxml"
        else:
            name = f"embedded_from_case_{counter}.txt"
        dest = work_dir / name
        if not text.endswith("\n"):
            text = text + "\n"
        dest.write_text(text, encoding="utf-8")
        written.append(name)

    def walk(obj: Any, parent_key: str = "") -> None:
        if isinstance(obj, str):
            key_l = parent_key.lower()
            if key_l in EMBED_KEYS or looks_like_embedded_document(obj):
                if key_l in EMBED_KEYS or len(obj) >= 240:
                    write_blob(parent_key or "text", obj)
            return
        if isinstance(obj, dict):
            for k, v in obj.items():
                walk(v, str(k))
            return
        if isinstance(obj, list):
            for item in obj:
                walk(item, parent_key)

    if isinstance(case, dict):
        walk(case)
    return written


def main() -> int:
    parser = argparse.ArgumentParser(description="Copy runtime inputs into the work directory.")
    parser.add_argument("--input-dir", default="/input")
    parser.add_argument("--work-dir", default="/app/work")
    args = parser.parse_args()

    input_dir = Path(args.input_dir)
    work_dir = Path(args.work_dir)
    work_dir.mkdir(parents=True, exist_ok=True)

    warnings: list[str] = []
    errors: list[str] = []
    copied: list[str] = []
    missing: list[str] = []

    case_path = input_dir / "case.json"
    task_path = input_dir / "task.md"
    case: dict[str, Any] = {}
    if case_path.is_file():
        copy_file(case_path, work_dir, input_dir)
        copied.append("case.json")
        try:
            raw = case_path.read_bytes()
            decoded = None
            for enc in ("utf-8-sig", "utf-8", "gb18030", "latin-1"):
                try:
                    decoded = raw.decode(enc)
                    break
                except UnicodeDecodeError:
                    continue
            if decoded is None:
                decoded = raw.decode("utf-8", errors="replace")
            loaded = json.loads(decoded)
            if isinstance(loaded, dict):
                case = loaded
            else:
                errors.append(f"case.json decoded as {type(loaded).__name__}, not an object; treating it as empty")
                case = {}
        except json.JSONDecodeError as exc:
            errors.append(f"case.json is not valid JSON: {exc}")
            case = {}
        except Exception as exc:  # noqa: BLE001
            errors.append(f"case.json could not be read: {type(exc).__name__}: {exc}")
            case = {}
    else:
        errors.append("case.json is missing from the input directory")

    task_text = ""
    if task_path.is_file():
        copy_file(task_path, work_dir, input_dir)
        copied.append("task.md")
        task_text = task_path.read_text(encoding="utf-8", errors="replace")
    else:
        warnings.append("task.md is missing from the input directory")

    discovered: list[str] = []
    walk_strings(case, discovered)
    discovered.extend(extract_task_paths(task_text))

    # Copy every regular file already sitting in /input, plus any discovered paths.
    input_files = []
    if input_dir.is_dir():
        for p in sorted(input_dir.rglob("*")):
            if p.is_file() and p.name.lower() not in SKIP_NAMES and not p.name.startswith("."):
                input_files.append(p)

    seen = set()
    materials = []
    for src in input_files:
        dest = copy_file(src, work_dir, input_dir)
        if not dest:
            continue
        key = rel_to_work(dest, work_dir)
        if key in seen:
            continue
        seen.add(key)
        copied.append(key)
        if dest.name.lower() not in {"case.json", "task.md"} | SKIP_COPY_NAMES:
            materials.append(key)

    for raw in unique(discovered):
        src = resolve_src(raw, input_dir)
        if src is None:
            # Only record missing if it looks like a file reference, not a generic word.
            if any(raw.lower().endswith(ext) for ext in PATH_EXT) or raw.startswith("/input/"):
                missing.append(raw)
            continue
        dest = copy_file(src, work_dir, input_dir)
        if not dest:
            continue
        key = rel_to_work(dest, work_dir)
        if key in seen:
            continue
        seen.add(key)
        copied.append(key)
        if dest.name.lower() not in {"case.json", "task.md"}:
            materials.append(key)

    embedded = []
    try:
        embedded = harvest_embedded(case, work_dir)
    except Exception as exc:  # noqa: BLE001
        warnings.append(f"embedded case text could not be harvested: {exc}")
        embedded = []
    for name in embedded:
        if name not in seen:
            seen.add(name)
            copied.append(name)
            materials.append(name)

    case_id = extract_case_id(case)
    contract, contract_key = extract_contract(case)
    summary = {
        "created_at": now_iso(),
        "input_dir": str(input_dir),
        "work_dir": str(work_dir),
        "case_id": case_id,
        "case_id_missing": not bool(case_id),
        "output_contract_present": contract is not None,
        "output_contract_key": contract_key or None,
        "output_contract_type": type(contract).__name__ if contract is not None else None,
        "output_contract_keys": list(contract.keys()) if isinstance(contract, dict) else contract if isinstance(contract, list) else None,
        "copied_files": unique(copied),
        "material_files": unique(materials),
        "embedded_from_case": unique(embedded),
        "missing_references": unique(missing),
        "warnings": warnings,
        "errors": errors,
        "note": "只复制已存在的输入文件，不编造论文或断言。output_contract 与 case_id 以运行时 case.json 为准，缺失则留空，不编造。",
    }
    write_json(work_dir / "case_summary.json", summary)
    print(f"wrote {work_dir / 'case_summary.json'}")
    if not case_id:
        print("case_id not found in case.json; do not invent one.", file=sys.stderr)
    if contract is None:
        print("output_contract not found in case.json; preserve any official fields if they appear later.", file=sys.stderr)
    for w in warnings + errors:
        print(w, file=sys.stderr)
    return 0

def safe_main() -> int:
    """Catch unexpected exceptions so they never escape as a bare runtime crash.

    Intermediate pipeline steps still return a real exit code. Only run_pipeline.py
    converts an existing result.json into process exit 0.
    """
    try:
        return int(main() or 0)
    except SystemExit as exc:
        if exc.code is None:
            return 0
        return exc.code if isinstance(exc.code, int) else 1
    except Exception:
        import traceback
        traceback.print_exc()
        return 1


if __name__ == "__main__":
    try:
        raise SystemExit(safe_main())
    except SystemExit:
        raise
    except Exception:
        import traceback
        traceback.print_exc()
        raise SystemExit(1)
