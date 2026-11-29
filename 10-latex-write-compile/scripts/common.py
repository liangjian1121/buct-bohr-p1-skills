#!/usr/bin/env python3
"""Shared helpers for the LaTeX writing-and-compile Skill.

Never invent case_id. Official output_contract fields come only from the
runtime case.json. Python standard library only.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import sys
from pathlib import Path
from typing import Any

CONTRACT_KEYS = ("output_contract", "expected_outputs", "required_outputs", "outputContract")
CASE_ID_KEYS = ("case_id", "caseId")

SKIP_COPY_NAMES = {"result.json", "result.draft.json"}
SKIP_DIR_NAMES = {"__pycache__", ".git", ".venv", "venv", "node_modules"}

TEX_SUFFIXES = {".tex", ".bib", ".sty", ".cls", ".bst", ".bbx", ".cbx", ".dtx", ".ins", ".fd"}
TEXT_SUFFIXES = {
    ".md", ".txt", ".py", ".json", ".yaml", ".yml", ".toml", ".ini", ".cfg",
    ".log", ".csv", ".tsv", ".bib", ".tex", ".rst", ".sh", ".bash",
    ".r", ".R", ".jl", ".m", ".ipynb", ".in", ".conf", ".properties",
    ".xml", ".html", ".htm", ".css", ".js", ".sty", ".cls", ".bst",
    ".bbx", ".cbx", ".dtx", ".ins", ".fd", ".ltx",
}
# .xml / .yaml / .log may appear in runtime case materials; they must not
# be shipped inside this Skill tree.

SECRET_NAME_RE = re.compile(
    r"(password|passwd|secret|api[_-]?key|access[_-]?token|private[_-]?key|credential|auth[_-]?token)",
    re.I,
)

EXTENSION_DEFAULTS: dict[str, Any] = {
    "status": "partial",
    "outputs": {},
    "sources": [],
    "uncertainty": [],
    "change_records": [],
    "manual_review": [],
    "gaps": [],
    "errors": [],
    "self_check": {},
    "limits": "",
}


def read_text(path: Path) -> tuple[str, str, list[str]]:
    """Read a text file with encoding fallback. Returns text, encoding, warnings."""
    warnings: list[str] = []
    try:
        data = path.read_bytes()
    except OSError as exc:
        return "", "unknown", [f"{path}: could not read: {exc}"]
    for enc in ("utf-8", "utf-8-sig", "gb18030", "utf-16", "latin-1"):
        try:
            text = data.decode(enc)
            if enc == "latin-1":
                warnings.append(f"{path}: decoded as latin-1; some characters may be wrong")
            return text, enc, warnings
        except UnicodeDecodeError:
            continue
    warnings.append(f"{path}: could not decode; treated as empty")
    return "", "unknown", warnings


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def write_json(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def load_json(path: Path, optional: bool = False) -> Any:
    if not path.is_file():
        if optional:
            return {}
        raise FileNotFoundError(path)
    text, _, _ = read_text(path)
    if not text.strip():
        return {}
    return json.loads(text)


def rel_to(path: Path, root: Path) -> str:
    try:
        return str(path.resolve().relative_to(root.resolve()))
    except ValueError:
        return str(path)


def looks_secret_key(name: str) -> bool:
    return bool(SECRET_NAME_RE.search(name or ""))


def redact(_value: Any) -> str:
    return "[REDACTED]"


def extract_contract(case: Any) -> tuple[Any, str]:
    if not isinstance(case, dict):
        return None, ""
    for key in CONTRACT_KEYS:
        if key in case:
            return case[key], key
    return None, ""


def extract_case_id(case: Any, draft: Any = None) -> str:
    """Copy case_id from the runtime case or an already-copied draft. Never invent one."""
    for obj in (case, draft):
        if not isinstance(obj, dict):
            continue
        for key in CASE_ID_KEYS:
            val = obj.get(key)
            if isinstance(val, str) and val.strip():
                return val.strip()
    if isinstance(case, dict) and isinstance(case.get("id"), str) and case["id"].strip():
        if "case_id" not in case and "caseId" not in case:
            return case["id"].strip()
    return ""


def contract_shell(contract: Any) -> dict[str, Any]:
    if isinstance(contract, dict):
        return dict(contract)
    if isinstance(contract, list):
        shell: dict[str, Any] = {}
        for item in contract:
            if isinstance(item, str) and item.strip():
                shell[item.strip()] = None
            elif isinstance(item, dict) and "name" in item:
                shell[str(item["name"])] = item.get("value", item.get("default", None))
        return shell
    return {}


def merge_result(case: Any, draft: Any) -> tuple[dict[str, Any], list[str]]:
    warnings: list[str] = []
    draft = dict(draft) if isinstance(draft, dict) else {}
    contract, contract_key = extract_contract(case)
    result: dict[str, Any] = {}

    official = contract_shell(contract)
    for key, official_val in official.items():
        if key in draft and draft[key] is not None:
            result[key] = draft[key]
        else:
            result[key] = official_val
            if key not in draft:
                warnings.append(
                    f"official field '{key}' missing from draft; kept from {contract_key or 'output_contract'}"
                )

    for key, default in EXTENSION_DEFAULTS.items():
        if key not in result:
            result[key] = draft[key] if key in draft else default

    for key, val in draft.items():
        if key not in result:
            result[key] = val

    case_id = extract_case_id(case, draft)
    if case_id:
        result["case_id"] = case_id
    else:
        if not result.get("case_id"):
            result["case_id"] = ""
        warnings.append("case_id was not found; left empty rather than invented")

    status = result.get("status")
    if status not in {"success", "partial", "failed"}:
        warnings.append(
            f"status={status!r} is not one of success|partial|failed; consider correcting the draft"
        )
    if status in {"partial", "failed"} and not str(result.get("limits") or "").strip():
        warnings.append("status is partial/failed but limits is empty; record what was not finished")
    if contract is None:
        warnings.append("no output_contract in case.json; wrote Skill fields only")

    result.setdefault("contract_warnings", warnings)
    return result, warnings


def write_merged_result(case_path: Path, draft: Any, out_path: Path) -> tuple[dict[str, Any], list[str]]:
    try:
        case = load_json(case_path)
    except FileNotFoundError:
        case = {}
        draft = dict(draft) if isinstance(draft, dict) else {}
        draft.setdefault("errors", []).append(f"case.json not found: {case_path}")
    except json.JSONDecodeError as exc:
        case = {}
        draft = dict(draft) if isinstance(draft, dict) else {}
        draft.setdefault("errors", []).append(f"case.json is not valid JSON: {exc}")
    result, warnings = merge_result(case, draft)
    write_json(out_path, result)
    return result, warnings


def discover_files(root: Path) -> list[Path]:
    files: list[Path] = []
    if not root.exists():
        return files
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIR_NAMES and not d.startswith(".")]
        for name in filenames:
            if name.startswith("."):
                continue
            files.append(Path(dirpath) / name)
    files.sort()
    return files


def copy_tree(src: Path, dest: Path) -> list[str]:
    """Copy input materials into the work directory without modifying src."""
    copied: list[str] = []
    if not src.exists():
        return copied
    dest.mkdir(parents=True, exist_ok=True)
    for path in discover_files(src):
        if path.name in SKIP_COPY_NAMES:
            continue
        rel = rel_to(path, src)
        target = dest / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, target)
        copied.append(rel)
    return copied


def gather_case_paths(case: Any, input_dir: Path) -> list[Path]:
    """Collect file paths mentioned in case.json, but only if they exist."""
    found: list[Path] = []
    seen: set[Path] = set()

    def consider(value: Any) -> None:
        if isinstance(value, str):
            raw = value.strip()
            if not raw or len(raw) > 1024:
                return
            if any(raw.startswith(p) for p in ("http://", "https://", "git@", "s3://")):
                return
            candidates = []
            p = Path(raw)
            if p.is_file():
                candidates.append(p)
            elif not p.is_absolute():
                for base in (input_dir, Path.cwd()):
                    q = base / raw
                    if q.is_file():
                        candidates.append(q)
                        break
            for c in candidates:
                resolved = c.resolve()
                if resolved in seen:
                    continue
                seen.add(resolved)
                found.append(resolved)
        elif isinstance(value, dict):
            for v in value.values():
                consider(v)
        elif isinstance(value, list):
            for v in value:
                consider(v)

    consider(case)
    return found


def is_probably_text(path: Path) -> bool:
    suffix = path.suffix.lower()
    if suffix in TEXT_SUFFIXES or path.name.lower() in {"makefile", "dockerfile", "requirements.txt", "pipfile"}:
        return True
    if suffix in {".pdf", ".docx", ".pptx", ".xlsx", ".png", ".jpg", ".jpeg", ".gif", ".zip", ".eps"}:
        return False
    try:
        sample = path.read_bytes()[:4096]
    except OSError:
        return False
    if b"\0" in sample:
        return False
    return True


def snippet(text: str, start: int, end: int, width: int = 160) -> str:
    line = text[max(0, start): min(len(text), end)]
    line = " ".join(line.split())
    if len(line) > width:
        line = line[: width - 3] + "..."
    return line


def line_number(text: str, index: int) -> int:
    return text.count("\n", 0, max(0, index)) + 1


def strip_tex_comments(text: str) -> str:
    """Remove TeX comments, keeping escaped percent signs."""
    out: list[str] = []
    for line in text.splitlines():
        buf: list[str] = []
        i = 0
        while i < len(line):
            ch = line[i]
            if ch == "%" and (i == 0 or line[i - 1] != "\\"):
                break
            buf.append(ch)
            i += 1
        out.append("".join(buf))
    return "\n".join(out)


def which_all(names: list[str]) -> dict[str, str]:
    found: dict[str, str] = {}
    for name in names:
        path = shutil.which(name)
        if path:
            found[name] = path
    return found
