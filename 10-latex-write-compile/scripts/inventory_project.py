#!/usr/bin/env python3
"""Inventory a LaTeX project: main file, includes, packages, bib, templates, engine hints."""
from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import (  # noqa: E402
    TEX_SUFFIXES,
    discover_files,
    is_probably_text,
    line_number,
    read_text,
    rel_to,
    strip_tex_comments,
)

DOCUMENTCLASS_RE = re.compile(
    r"\\documentclass\s*(?:\[(?P<opts>[^\]]*)\])?\s*\{(?P<cls>[^}]+)\}",
    re.S,
)
USEPACKAGE_RE = re.compile(
    r"\\usepackage\s*(?:\[(?P<opts>[^\]]*)\])?\s*\{(?P<pkg>[^}]+)\}",
    re.S,
)
INPUT_RE = re.compile(r"\\(?:input|include|subfile|subimport)\s*(?:\[[^\]]*\])?\s*\{([^}]+)\}")
GRAPHICS_RE = re.compile(r"\\includegraphics\s*(?:\[[^\]]*\])?\s*\{([^}]+)\}")
BIBLIOGRAPHY_RE = re.compile(r"\\bibliography\s*\{([^}]+)\}")
ADDBIB_RE = re.compile(r"\\addbibresource\s*(?:\[[^\]]*\])?\s*\{([^}]+)\}")
BIBSTYLE_RE = re.compile(r"\\bibliographystyle\s*\{([^}]+)\}")
USEFONT_RE = re.compile(r"\\(?:setmainfont|setsansfont|setmonofont|setCJKmainfont|IfFontExistsTF)\s*(?:\[[^\]]*\])?\s*\{([^}]+)\}")

MAIN_NAME_HINTS = (
    "main.tex", "manuscript.tex", "paper.tex", "article.tex",
    "thesis.tex", "report.tex", "chapter.tex", "draft.tex",
)
CASE_MAIN_KEYS = (
    "main_tex", "main", "entry_tex", "manuscript", "source_tex",
    "tex_main", "latex_main", "primary_tex",
)
ENGINE_MACROS = {
    "xelatex": ("fontspec", "xecjk", "xecjk", "xeCJK", "xltxtra", "xunicode"),
    "lualatex": ("luatextra", "luaotfload", "luatexja"),
}


def _split_names(blob: str) -> list[str]:
    return [part.strip() for part in blob.replace("\\", "/").split(",") if part.strip()]


def _norm_tex_ref(raw: str) -> list[str]:
    name = raw.strip().strip("{}").replace("\\", "/")
    if not name:
        return []
    variants = [name]
    if "." not in Path(name).name:
        variants.extend([name + ext for ext in (".tex", ".bib", ".sty", ".cls", ".bst")])
    return variants


def look_like_main(text: str) -> bool:
    body = strip_tex_comments(text)
    return "\\documentclass" in body and "\\begin{document}" in body


def detect_mains_from_case(case: Any, root: Path) -> list[Path]:
    hits: list[Path] = []
    if not isinstance(case, dict):
        return hits

    def consider(value: Any) -> None:
        if isinstance(value, str):
            raw = value.strip()
            if raw.lower().endswith(".tex") or raw.lower() in {"main", "manuscript"}:
                for base in (root, Path.cwd()):
                    p = Path(raw) if Path(raw).is_absolute() else base / raw
                    if p.is_file() and p not in hits:
                        hits.append(p)
        elif isinstance(value, dict):
            for k, v in value.items():
                if str(k).lower() in CASE_MAIN_KEYS or str(k).lower() in {"files", "latex", "sources", "artifacts"}:
                    consider(v)
                else:
                    consider(v)
        elif isinstance(value, list):
            for v in value:
                consider(v)

    consider(case)
    return hits


def choose_main(tex_files: list[Path], root: Path, case: Any) -> tuple[str, list[str], str]:
    """Return (relative main path or '', candidates, reason)."""
    notes: list[str] = []
    case_hits = detect_mains_from_case(case, root)
    if case_hits:
        rel = rel_to(case_hits[0], root)
        return rel, [rel_to(p, root) for p in case_hits], "named in case.json"

    ranked: list[tuple[int, Path]] = []
    for path in tex_files:
        text, _, _ = read_text(path)
        if not text:
            continue
        score = 0
        if look_like_main(text):
            score += 50
        elif "\\documentclass" in strip_tex_comments(text):
            score += 20
        if path.name.lower() in MAIN_NAME_HINTS:
            score += 15
        if path.parent.resolve() == root.resolve():
            score += 5
        if score:
            ranked.append((score, path))
    ranked.sort(key=lambda item: (-item[0], len(str(item[1])), str(item[1])))
    if not ranked:
        if len(tex_files) == 1:
            rel = rel_to(tex_files[0], root)
            return rel, [rel], "only .tex file in the project"
        notes.append("no file with \\documentclass and \\begin{document} was found")
        return "", [rel_to(p, root) for p in tex_files], "; ".join(notes) or "no main file detected"
    best_score = ranked[0][0]
    top = [p for s, p in ranked if s == best_score]
    rels = [rel_to(p, root) for p in top]
    if len(top) > 1:
        return rels[0], rels, f"multiple equally likely main files; chose {rels[0]} and recorded the others"
    reason = "has \\documentclass and \\begin{document}"
    if tex_files and Path(rels[0]).name.lower() in MAIN_NAME_HINTS:
        reason += " and a common main filename"
    return rels[0], rels, reason


def parse_tex_structure(path: Path, text: str) -> dict[str, Any]:
    body = strip_tex_comments(text)
    doc = DOCUMENTCLASS_RE.search(body)
    packages: list[dict[str, str]] = []
    for m in USEPACKAGE_RE.finditer(body):
        for name in _split_names(m.group("pkg") or ""):
            packages.append({
                "name": name,
                "options": (m.group("opts") or "").strip(),
                "line": line_number(body, m.start()),
            })
    inputs = [m.group(1).strip() for m in INPUT_RE.finditer(body)]
    graphics = [m.group(1).strip() for m in GRAPHICS_RE.finditer(body)]
    bibs: list[str] = []
    for m in BIBLIOGRAPHY_RE.finditer(body):
        bibs.extend(_split_names(m.group(1)))
    for m in ADDBIB_RE.finditer(body):
        bibs.append(m.group(1).strip())
    styles = [m.group(1).strip() for m in BIBSTYLE_RE.finditer(body)]
    fonts = [m.group(1).strip() for m in USEFONT_RE.finditer(body)]
    uses_biblatex = "\\usepackage" in body and re.search(r"\\usepackage\s*(?:\[[^\]]*\])?\s*\{[^}]*biblatex", body)
    return {
        "path": str(path),
        "documentclass": {
            "name": (doc.group("cls") or "").strip(),
            "options": (doc.group("opts") or "").strip(),
            "line": line_number(body, doc.start()) if doc else None,
        } if doc else None,
        "packages": packages,
        "inputs": inputs,
        "graphics": graphics,
        "bibliographies": bibs,
        "bibliographystyle": styles,
        "fonts_requested": fonts,
        "has_begin_document": "\\begin{document}" in body,
        "has_end_document": "\\end{document}" in body,
        "uses_biblatex": bool(uses_biblatex),
        "uses_fontspec": any(p["name"].lower() in {"fontspec", "unicode-math"} for p in packages),
        "uses_xecjk": any(p["name"].lower() in {"xecjk", "ctex"} or "xecjk" in p["name"].lower() for p in packages)
        or "\\documentclass" in body and re.search(r"\\documentclass\s*(?:\[[^\]]*\])?\s*\{ctex", body),
        "uses_bibtex_commands": bool(bibs and not uses_biblatex),
    }


def infer_engine(structures: list[dict[str, Any]], task_text: str, case: Any) -> dict[str, Any]:
    requested = ""
    blob = (task_text or "") + "\n" + str(case or "")
    lower = blob.lower()
    for name in ("lualatex", "xelatex", "pdflatex", "latexmk"):
        if re.search(r"\b" + name + r"\b", lower):
            requested = name
            break
    need_xe = any(s.get("uses_fontspec") or s.get("uses_xecjk") for s in structures)
    need_lua = False
    for s in structures:
        for pkg in s.get("packages") or []:
            if pkg["name"].lower() in ENGINE_MACROS["lualatex"]:
                need_lua = True
    recommended = "pdflatex"
    reason = "default engine for a standard .tex file when no contrary hint is present"
    if requested:
        recommended = requested
        reason = "named in the task or case input"
    elif need_lua:
        recommended = "lualatex"
        reason = "source loads a LuaTeX-only package"
    elif need_xe:
        recommended = "xelatex"
        reason = "source loads fontspec, xeCJK, or a ctex class typically compiled with XeLaTeX"
    bib = "biber" if any(s.get("uses_biblatex") for s in structures) else (
        "bibtex" if any(s.get("bibliographies") or s.get("bibliographystyle") for s in structures) else ""
    )
    return {
        "requested": requested or None,
        "recommended": recommended,
        "reason": reason,
        "bibliography_tool": bib or None,
    }


def resolve_missing(refs: list[str], root: Path, default_ext: str = "") -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for ref in refs:
        variants = _norm_tex_ref(ref)
        if default_ext and ref and "." not in Path(ref).name:
            variants.append(ref + default_ext)
        found = None
        for var in variants:
            p = (root / var)
            if p.is_file():
                found = rel_to(p, root)
                break
            # also search by basename
            hits = list(root.rglob(Path(var).name))
            file_hits = [h for h in hits if h.is_file() and not any(part.startswith(".") for part in h.parts)]
            if len(file_hits) == 1:
                found = rel_to(file_hits[0], root)
                break
        out.append({"ref": ref, "found": found, "missing": found is None})
    return out


def build_inventory(root: Path, case: Any = None, task_text: str = "") -> dict[str, Any]:
    files = discover_files(root)
    tex_files = [p for p in files if p.suffix.lower() == ".tex"]
    bib_files = [p for p in files if p.suffix.lower() == ".bib"]
    sty_files = [p for p in files if p.suffix.lower() == ".sty"]
    cls_files = [p for p in files if p.suffix.lower() == ".cls"]
    bst_files = [p for p in files if p.suffix.lower() == ".bst"]
    other_texish = [p for p in files if p.suffix.lower() in TEX_SUFFIXES - {".tex", ".bib", ".sty", ".cls", ".bst"}]

    structures: list[dict[str, Any]] = []
    encodings: list[dict[str, str]] = []
    warnings: list[str] = []
    for path in tex_files:
        text, enc, warn = read_text(path)
        warnings.extend(warn)
        encodings.append({"path": rel_to(path, root), "encoding": enc})
        info = parse_tex_structure(path, text)
        info["path"] = rel_to(path, root)
        structures.append(info)

    main, candidates, reason = choose_main(tex_files, root, case)
    engine = infer_engine(structures, task_text, case)

    inputs: list[str] = []
    bibs: list[str] = []
    graphics: list[str] = []
    packages: list[dict[str, str]] = []
    fonts: list[str] = []
    docclass = None
    for s in structures:
        inputs.extend(s.get("inputs") or [])
        bibs.extend(s.get("bibliographies") or [])
        graphics.extend(s.get("graphics") or [])
        packages.extend(s.get("packages") or [])
        fonts.extend(s.get("fonts_requested") or [])
        if s.get("documentclass") and (s.get("path") == main or docclass is None):
            docclass = s["documentclass"]
            if s.get("path") == main:
                pass

    resolved_inputs = resolve_missing(inputs, root, ".tex")
    resolved_bibs = resolve_missing(bibs, root, ".bib")
    resolved_graphics = resolve_missing(graphics, root)

    return {
        "root": str(root),
        "main_file": main,
        "main_candidates": candidates,
        "main_reason": reason,
        "tex_files": [rel_to(p, root) for p in tex_files],
        "bib_files": [rel_to(p, root) for p in bib_files],
        "sty_files": [rel_to(p, root) for p in sty_files],
        "cls_files": [rel_to(p, root) for p in cls_files],
        "bst_files": [rel_to(p, root) for p in bst_files],
        "other_tex_resources": [rel_to(p, root) for p in other_texish],
        "documentclass": docclass,
        "packages": packages,
        "fonts_requested": fonts,
        "engine": engine,
        "resolved_inputs": resolved_inputs,
        "resolved_bibliographies": resolved_bibs,
        "resolved_graphics": resolved_graphics,
        "structures": structures,
        "encodings": encodings,
        "warnings": warnings,
        "file_count": len(files),
        "text_file_count": sum(1 for p in files if is_probably_text(p)),
    }


if __name__ == "__main__":
    import argparse
    from common import write_json

    parser = argparse.ArgumentParser(description="Inventory a LaTeX project tree.")
    parser.add_argument("--root", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    inv = build_inventory(Path(args.root))
    write_json(Path(args.out), inv)
    print(f"wrote {args.out}; main={inv['main_file'] or '(none)'}")
