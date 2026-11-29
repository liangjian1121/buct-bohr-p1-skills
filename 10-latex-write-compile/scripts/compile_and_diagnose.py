#!/usr/bin/env python3
"""Discover the TeX toolchain, compile if possible, and locate every error.

Never invent a successful compile. If no engine is present, still run static
checks and record the missing compiler honestly.
"""
from __future__ import annotations

import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import read_text, rel_to, which_all, write_text  # noqa: E402

ENGINE_NAMES = ["latexmk", "xelatex", "lualatex", "pdflatex", "latex"]
BIB_NAMES = ["biber", "bibtex"]
UTIL_NAMES = ["kpsewhich", "kpsepath", "fc-list", "mktexlsr"]

RESOURCES_CANDIDATES = [
    Path("/environment/resources.yaml"),
    Path("/app/environment/resources.yaml"),
    Path("environment/resources.yaml"),
]

FILE_LINE_ERR_RE = re.compile(
    r"^(?P<file>.+?):(?P<line>\d+):\s*(?:LaTeX Error:\s*)?(?P<msg>.+)$"
)
ERROR_BANG_RE = re.compile(r"^!\s+(?:LaTeX Error:\s*)?(?P<msg>.+)$")
LINE_MARKER_RE = re.compile(r"^l\.(?P<line>\d+)\s*(?P<rest>.*)$")
PACKAGE_ERR_RE = re.compile(
    r"^(?:(?P<file>.+):(?P<line>\d+):\s*)?Package\s+(?P<pkg>\S+)\s+Error:\s*(?P<msg>.+)$"
)
WARNING_RE = re.compile(
    r"^(?:(?P<file>.+):(?P<line>\d+):\s*)?(?:LaTeX|Package|Class)\s+(?P<pkg>\S*)\s*(?:Warning|warning):\s*(?P<msg>.+)$"
)
CITE_UNDEF_RE = re.compile(r"Citation\s+[`'“”‘’]?([^'`”’]+)[`'“”‘’]?\s+on page\s+.*undefined", re.I)
REF_UNDEF_RE = re.compile(r"Reference\s+[`'“”‘’]?([^'`”’]+)[`'“”‘’]?\s+on page\s+.*undefined", re.I)
MULTILABEL_RE = re.compile(r"Label\s+[`'“”‘’]?([^'`”’]+)[`'“”‘’]?\s+multiply defined", re.I)
MISSING_FILE_RE = re.compile(r"File\s+[`'“”‘’]?([^'`”’]+)[`'“”‘’]?\s+not found", re.I)
UNDEF_CS_RE = re.compile(r"Undefined control sequence", re.I)
MISSING_DOLLAR_RE = re.compile(r"Missing \$ inserted", re.I)
OVERFULL_RE = re.compile(r"Overfull \\hbox \(([^)]+)\)")
ENV_UNDEF_RE = re.compile(r"Environment\s+(\S+)\s+undefined", re.I)
OPTION_CLASH_RE = re.compile(r"Option clash for package\s+(\S+)", re.I)
FONT_RE = re.compile(r"(?:Font|font).*?(?:not found|not loadable|cannot)", re.I)
RERUN_RE = re.compile(r"Rerun to get|Label\(s\) may have changed", re.I)
PACKAGE_VER_RE = re.compile(
    r"^Package:\s+(\S+)\s+(\d{4}/\d{2}/\d{2}|\d{4}-\d{2}-\d{2})?(.*)$"
)
LATEX_VER_RE = re.compile(r"LaTeX2e\s+<([^>]+)>")
FILE_OPEN_RE = re.compile(r"\((?P<path>(?:[A-Za-z]:)?[^\s()]+?\.(?:tex|sty|cls|def|fd|clo|cfg))")

ENV_TO_PACKAGE = {
    "align": "amsmath",
    "align*": "amsmath",
    "alignat": "amsmath",
    "gather": "amsmath",
    "gather*": "amsmath",
    "multline": "amsmath",
    "multline*": "amsmath",
    "flalign": "amsmath",
    "subequations": "amsmath",
    "theorem": "amsthm",
    "lemma": "amsthm",
    "proof": "amsthm",
    "tikzpicture": "tikz",
    "tabularx": "tabularx",
    "longtable": "longtable",
    "tabu": "tabu",
    "algorithm": "algorithm",
    "lstlisting": "listings",
    "minted": "minted",
    "tcolorbox": "tcolorbox",
}
CMD_TO_PACKAGE = {
    "toprule": "booktabs",
    "midrule": "booktabs",
    "bottomrule": "booktabs",
    "includegraphics": "graphicx",
    "citet": "natbib",
    "citep": "natbib",
    "cref": "cleveref",
    "Cref": "cleveref",
    "url": "url",
    "href": "hyperref",
    "hypersetup": "hyperref",
    "si": "siunitx",
    "SI": "siunitx",
    "ce": "mhchem",
    "Set": "braket",
    "bm": "bm",
    "mathbb": "amssymb",
    "text": "amsmath",
    "boldsymbol": "amsmath",
    "dfrac": "amsmath",
    "setmainfont": "fontspec",
    "addbibresource": "biblatex",
    "printbibliography": "biblatex",
    "includegraphics": "graphicx",
}


def scan_resources_yaml() -> dict[str, Any]:
    looked = [str(p) for p in RESOURCES_CANDIDATES]
    found = next((p for p in RESOURCES_CANDIDATES if p.is_file()), None)
    hits: list[dict[str, Any]] = []
    extra_paths: list[str] = []
    if found is not None:
        text, _, _ = read_text(found)
        for i, line in enumerate(text.splitlines(), 1):
            if re.search(r"(latex|texlive|pdflatex|xelatex|lualatex|bibtex|biber|kpsewhich|texmf)", line, re.I):
                hits.append({"line": i, "text": line.strip()[:300]})
                for m in re.finditer(r"(/[^\s\"']+)", line):
                    extra_paths.append(m.group(1).rstrip(":,\"'"))
    return {
        "looked_for": looked,
        "found": str(found) if found else None,
        "latex_related_lines": hits,
        "candidate_paths": extra_paths,
        "note": "Official resource entry. This Skill does not invent its contents or pretend tools ran.",
    }


def _run_version(cmd: list[str], timeout: int = 15) -> str:
    try:
        proc = subprocess.run(
            cmd,
            check=False,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        out = (proc.stdout or "") + ("\n" + proc.stderr if proc.stderr else "")
        return out.strip().splitlines()[0][:240] if out.strip() else f"exit {proc.returncode}, no version text"
    except (OSError, subprocess.TimeoutExpired) as exc:
        return f"unavailable: {exc}"


def discover_toolchain(extra_dirs: list[str] | None = None) -> dict[str, Any]:
    found_engines = which_all(ENGINE_NAMES)
    found_bib = which_all(BIB_NAMES)
    found_utils = which_all(UTIL_NAMES)
    # Also honour paths from resources.yaml if they exist and are executable.
    extra_discovered: dict[str, str] = {}
    for raw in extra_dirs or []:
        p = Path(raw)
        if p.is_file() and os_executable(p):
            extra_discovered[p.name] = str(p)
        elif p.is_dir():
            for name in ENGINE_NAMES + BIB_NAMES + UTIL_NAMES:
                cand = p / name
                if cand.is_file() and os_executable(cand) and name not in found_engines and name not in found_bib and name not in found_utils:
                    extra_discovered[name] = str(cand)
    for name, path in extra_discovered.items():
        if name in ENGINE_NAMES and name not in found_engines:
            found_engines[name] = path
        elif name in BIB_NAMES and name not in found_bib:
            found_bib[name] = path
        elif name in UTIL_NAMES and name not in found_utils:
            found_utils[name] = path

    versions: dict[str, str] = {}
    for name, path in {**found_engines, **found_bib, **found_utils}.items():
        versions[name] = _run_version([path, "--version"])

    texmf = None
    if "kpsewhich" in found_utils:
        try:
            proc = subprocess.run(
                [found_utils["kpsewhich"], "-var-value", "TEXMFDIST"],
                check=False,
                capture_output=True,
                text=True,
                timeout=15,
            )
            if proc.returncode == 0 and proc.stdout.strip():
                texmf = proc.stdout.strip()
        except (OSError, subprocess.TimeoutExpired):
            texmf = None

    available = bool(found_engines)
    return {
        "engines": found_engines,
        "bibliography_tools": found_bib,
        "utils": found_utils,
        "versions": versions,
        "texmfdist": texmf,
        "compiler_available": available,
        "missing": [n for n in ENGINE_NAMES if n not in found_engines],
    }


def os_executable(path: Path) -> bool:
    try:
        return path.is_file() and bool(path.stat().st_mode & 0o111)
    except OSError:
        return False


def classify_message(msg: str, rest: str = "") -> tuple[str, str]:
    text = (msg or "") + "\n" + (rest or "")
    mfile = MISSING_FILE_RE.search(text)
    if mfile:
        name = mfile.group(1)
        lower = name.lower()
        if lower.endswith(".sty"):
            return "missing_package", f"Package file {name} is not in this TeX tree or not on the search path."
        if lower.endswith(".cls"):
            return "missing_template", f"Document class / template file {name} is missing."
        if lower.endswith(".bst") or lower.endswith(".bib"):
            return "missing_bibliography", f"Bibliography file {name} was not found at the path used."
        if Path(lower).suffix in {".png", ".pdf", ".jpg", ".jpeg", ".eps", ".tif"}:
            return "missing_graphics", f"Graphics file {name} is missing."
        return "missing_file", f"Required file {name} was not found."
    env = ENV_UNDEF_RE.search(text)
    if env:
        env_name = env.group(1)
        pkg = ENV_TO_PACKAGE.get(env_name) or ENV_TO_PACKAGE.get(env_name.rstrip("*"))
        hint = f" Load \\usepackage{{{pkg}}}." if pkg else " A supporting package is probably not loaded."
        return "missing_environment", f"Environment {env_name} is undefined.{hint}"
    if UNDEF_CS_RE.search(text):
        return "undefined_command", "A macro is not defined; this is often a typo or a missing package."
    if MISSING_DOLLAR_RE.search(text):
        return "math_mode", "Text/math mode mismatch (Missing $ inserted). Check subscripts, carets, or a stray math token in text."
    if "Missing }" in text or "Too many }" in text or "Extra }" in text:
        return "brace_mismatch", "Unbalanced braces around this line or an earlier unclosed group."
    if OPTION_CLASH_RE.search(text):
        return "package_clash", "The same package was loaded twice with different options; do not add a second load to 'fix' this blindly."
    if FONT_RE.search(text):
        return "missing_font", "A requested font is not installed in this environment."
    if "can be used only in preamble" in text:
        return "preamble_command", "A preamble-only command was used after \\begin{document}."
    if "Emergency stop" in text or "Fatal error" in text:
        return "fatal", "Compilation aborted. Inspect earlier errors for the root cause; this is usually a follow-on failure."
    if CITE_UNDEF_RE.search(text):
        key = CITE_UNDEF_RE.search(text).group(1)
        return "undefined_citation", f"Citation key '{key}' is not in the .bib file or the bibliography has not been compiled yet."
    if REF_UNDEF_RE.search(text):
        key = REF_UNDEF_RE.search(text).group(1)
        return "undefined_reference", f"Label '{key}' is missing, misspelled, or needs another compile pass."
    return "other", msg.strip()[:240] or "Unclassified TeX error; see the raw message and line."


def _current_file(stack: list[str]) -> str:
    return stack[-1] if stack else ""


def parse_tex_log(text: str, default_file: str = "") -> dict[str, Any]:
    """Parse a TeX log, collecting every error and relevant warning, not just the first."""
    errors: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []
    package_versions: dict[str, str] = {}
    latex_version = None
    rerun = False
    stack: list[str] = []
    pending: dict[str, Any] | None = None
    overfull = 0

    lines = text.splitlines()
    i = 0
    while i < len(lines):
        line = lines[i]
        if not latex_version:
            mver = LATEX_VER_RE.search(line)
            if mver:
                latex_version = mver.group(1)
        mpv = PACKAGE_VER_RE.match(line.strip())
        if mpv:
            package_versions[mpv.group(1)] = " ".join(x for x in (mpv.group(2), (mpv.group(3) or "").strip()) if x)[:200]
        if RERUN_RE.search(line):
            rerun = True
        if OVERFULL_RE.search(line):
            overfull += 1

        for mopen in FILE_OPEN_RE.finditer(line):
            stack.append(mopen.group("path"))
        # crude close: count unmatched ) at end of a path-only line
        if line.startswith(")") and stack:
            # closing files; pop one per leading )
            n = len(line) - len(line.lstrip(")"))
            for _ in range(min(n, len(stack))):
                stack.pop()

        mcite = CITE_UNDEF_RE.search(line)
        if mcite:
            warnings.append({
                "severity": "warning",
                "category": "undefined_citation",
                "root_cause": f"Citation key '{mcite.group(1)}' is undefined after this compile.",
                "message": line.strip()[:400],
                "file": _current_file(stack) or default_file,
                "line": None,
                "source": "log",
            })
        mref = REF_UNDEF_RE.search(line)
        if mref:
            warnings.append({
                "severity": "warning",
                "category": "undefined_reference",
                "root_cause": f"Label '{mref.group(1)}' is undefined after this compile.",
                "message": line.strip()[:400],
                "file": _current_file(stack) or default_file,
                "line": None,
                "source": "log",
            })
        mlab = MULTILABEL_RE.search(line)
        if mlab:
            warnings.append({
                "severity": "warning",
                "category": "duplicate_label",
                "root_cause": f"Label '{mlab.group(1)}' is defined more than once.",
                "message": line.strip()[:400],
                "file": _current_file(stack) or default_file,
                "line": None,
                "source": "log",
            })

        mpkg = PACKAGE_ERR_RE.match(line)
        mfl = FILE_LINE_ERR_RE.match(line)
        mbang = ERROR_BANG_RE.match(line)
        starts_new_error = (mpkg and "Error" in line) or bool(mbang) or bool(
            mfl and (
                "Error" in line
                or line.split(":", 2)[-1].strip().startswith("!")
                or "Fatal" in line
                or "Emergency" in line
                or "Undefined" in line
                or "Missing" in line
                or "not found" in line.lower()
            )
        )
        if starts_new_error and pending is not None:
            errors.append(pending)
            pending = None
        if mpkg and "Error" in line:
            category, cause = classify_message(mpkg.group("msg"), "")
            errors.append({
                "severity": "error",
                "category": category,
                "root_cause": cause,
                "message": mpkg.group("msg").strip()[:400],
                "file": mpkg.group("file") or _current_file(stack) or default_file,
                "line": int(mpkg.group("line")) if mpkg.group("line") else None,
                "package": mpkg.group("pkg"),
                "source": "log",
            })
            pending = None
        elif mfl and ("Error" in line or line.split(":", 2)[-1].strip().startswith("!") or "Fatal" in line or "Emergency" in line or "Undefined" in line or "Missing" in line or "not found" in line.lower()):
            # file:line: message  (from -file-line-error)
            msg = mfl.group("msg").strip()
            if msg.startswith("!"):
                msg = msg[1:].strip()
            category, cause = classify_message(msg, "")
            errors.append({
                "severity": "error",
                "category": category,
                "root_cause": cause,
                "message": msg[:400],
                "file": mfl.group("file") or default_file,
                "line": int(mfl.group("line")),
                "source": "log",
            })
            pending = None
        elif mbang:
            category, cause = classify_message(mbang.group("msg"), "")
            pending = {
                "severity": "error",
                "category": category,
                "root_cause": cause,
                "message": mbang.group("msg").strip()[:400],
                "file": _current_file(stack) or default_file,
                "line": None,
                "source": "log",
                "context": "",
            }
        elif pending is not None:
            lm = LINE_MARKER_RE.match(line)
            if lm:
                pending["line"] = int(lm.group("line"))
                pending["context"] = (lm.group("rest") or "")[:200]
                # try to enrich undefined control sequence with the command
                if pending["category"] == "undefined_command":
                    rest = (lm.group("rest") or "") + " " + (lines[i + 1] if i + 1 < len(lines) else "")
                    cmd = re.search(r"(\\[A-Za-z@]+)", rest)
                    if cmd:
                        name = cmd.group(1).lstrip("\\")
                        pkg = CMD_TO_PACKAGE.get(name)
                        extra = f" Command \\{name} is undefined."
                        if pkg:
                            extra += f" It is commonly provided by \\usepackage{{{pkg}}}."
                        pending["root_cause"] = extra.strip()
                        pending["command"] = "\\" + name
                errors.append(pending)
                pending = None
            elif line.startswith("***") or line.startswith("! "):
                errors.append(pending)
                pending = None
                continue  # reprocess
        mw = WARNING_RE.match(line)
        if mw and "Warning" in line:
            msg = mw.group("msg")
            category, cause = classify_message(msg, "")
            if category == "other":
                category, cause = "warning", msg.strip()[:240]
            warnings.append({
                "severity": "warning",
                "category": category,
                "root_cause": cause,
                "message": msg.strip()[:400],
                "file": mw.group("file") or _current_file(stack) or default_file,
                "line": int(mw.group("line")) if mw.group("line") else None,
                "package": mw.group("pkg") or None,
                "source": "log",
            })
        i += 1

    if pending is not None:
        errors.append(pending)

    # Dedup exact repeats that TeX sometimes reprints
    def _key(item: dict[str, Any]) -> tuple[Any, ...]:
        return (item.get("file"), item.get("line"), item.get("message"), item.get("category"))

    uniq_err = []
    seen = set()
    for e in errors:
        k = _key(e)
        if k in seen:
            continue
        seen.add(k)
        uniq_err.append(e)
    uniq_warn = []
    seen_w = set()
    for w in warnings:
        k = _key(w)
        if k in seen_w:
            continue
        seen_w.add(k)
        uniq_warn.append(w)

    return {
        "errors": uniq_err,
        "warnings": uniq_warn,
        "error_count": len(uniq_err),
        "warning_count": len(uniq_warn),
        "overfull_hbox_count": overfull,
        "rerun_suggested": rerun,
        "latex_version": latex_version,
        "package_versions": package_versions,
        "stopped_at_first_error_only": False,
    }


def static_diagnostics(inventory: dict[str, Any], analysis: dict[str, Any]) -> list[dict[str, Any]]:
    """Find likely compile/consistency problems without running TeX."""
    issues: list[dict[str, Any]] = []
    loaded = {p["name"].lower() for p in inventory.get("packages") or []}
    # packages used in any included file
    for item in analysis.get("environment_issues") or []:
        issues.append({
            "severity": "error",
            "category": item.get("kind") or "env_mismatch",
            "root_cause": item.get("message"),
            "message": item.get("message"),
            "file": item.get("file"),
            "line": item.get("line"),
            "source": "static",
        })
    for item in analysis.get("syntax_issues") or []:
        issues.append({
            "severity": "error" if item.get("kind") != "odd_dollar_count" else "warning",
            "category": item.get("kind"),
            "root_cause": item.get("message"),
            "message": item.get("message"),
            "file": item.get("file"),
            "line": item.get("line"),
            "source": "static",
        })

    # environments in formulas/tables that need packages
    for formula in analysis.get("formulas") or []:
        env = (formula.get("environment") or "").rstrip()
        pkg = ENV_TO_PACKAGE.get(env) or ENV_TO_PACKAGE.get(env.rstrip("*"))
        if pkg and pkg.lower() not in loaded and formula.get("kind") == "environment":
            issues.append({
                "severity": "error",
                "category": "missing_environment",
                "root_cause": f"Environment {env} usually requires \\usepackage{{{pkg}}}, which is not loaded.",
                "message": f"Used \\begin{{{env}}} without loading {pkg}",
                "file": formula.get("file"),
                "line": formula.get("line"),
                "source": "static",
                "suggested_package": pkg,
            })
    for table in analysis.get("tables") or []:
        env = table.get("environment") or ""
        pkg = ENV_TO_PACKAGE.get(env)
        if pkg and pkg.lower() not in loaded:
            issues.append({
                "severity": "error",
                "category": "missing_environment",
                "root_cause": f"Environment {env} usually requires \\usepackage{{{pkg}}}, which is not loaded.",
                "message": f"Used \\begin{{{env}}} without loading {pkg}",
                "file": table.get("file"),
                "line": table.get("line"),
                "source": "static",
                "suggested_package": pkg,
            })
        if table.get("uses_booktabs") and "booktabs" not in loaded:
            issues.append({
                "severity": "error",
                "category": "missing_package",
                "root_cause": "Table uses \\toprule/\\midrule/\\bottomrule but booktabs is not loaded.",
                "message": "booktabs commands used without \\usepackage{booktabs}",
                "file": table.get("file"),
                "line": table.get("line"),
                "source": "static",
                "suggested_package": "booktabs",
            })
        for idx in table.get("row_width_mismatches") or []:
            issues.append({
                "severity": "warning",
                "category": "table_column_mismatch",
                "root_cause": f"Row {idx} cell count does not match column specification {table.get('column_spec')!r}.",
                "message": f"Table starting at line {table.get('line')} has a width mismatch at row {idx}",
                "file": table.get("file"),
                "line": table.get("line"),
                "source": "static",
            })

    bib_keys = {e["key"] for e in analysis.get("bib_entries") or []}
    has_bib_file = bool(inventory.get("bib_files") or inventory.get("resolved_bibliographies"))
    for cite in analysis.get("citations") or []:
        if cite["key"] not in bib_keys:
            issues.append({
                "severity": "error" if has_bib_file or bib_keys else "warning",
                "category": "undefined_citation",
                "root_cause": f"Citation key '{cite['key']}' does not match any @entry in the available .bib files."
                + (" No .bib file was found." if not has_bib_file and not bib_keys else ""),
                "message": f"\\{cite.get('command','cite')}{{{cite['key']}}} has no matching bibliography entry",
                "file": cite.get("file"),
                "line": cite.get("line"),
                "source": "static",
                "key": cite["key"],
            })
    labels = [lb["label"] for lb in analysis.get("labels") or []]
    seen_labels: dict[str, list[dict[str, Any]]] = {}
    for lb in analysis.get("labels") or []:
        seen_labels.setdefault(lb["label"], []).append(lb)
    for name, occs in seen_labels.items():
        if len(occs) > 1:
            issues.append({
                "severity": "error",
                "category": "duplicate_label",
                "root_cause": f"Label '{name}' is defined {len(occs)} times.",
                "message": f"multiply defined label {name}",
                "file": occs[0].get("file"),
                "line": occs[0].get("line"),
                "source": "static",
                "occurrences": occs,
            })
    for ref in analysis.get("references") or []:
        if ref["label"] not in labels:
            issues.append({
                "severity": "warning",
                "category": "undefined_reference",
                "root_cause": f"\\{ref.get('command','ref')}{{{ref['label']}}} has no matching \\label in the source. This will not resolve even after extra compile passes unless the label is added or the key is corrected.",
                "message": f"reference '{ref['label']}' has no label in source",
                "file": ref.get("file"),
                "line": ref.get("line"),
                "source": "static",
                "key": ref["label"],
            })

    for item in inventory.get("resolved_inputs") or []:
        if item.get("missing"):
            issues.append({
                "severity": "error",
                "category": "missing_file",
                "root_cause": f"\\input/\\include target '{item['ref']}' was not found in the project tree.",
                "message": f"missing input {item['ref']}",
                "file": inventory.get("main_file") or "",
                "line": None,
                "source": "static",
            })
    for item in inventory.get("resolved_bibliographies") or []:
        if item.get("missing") and item.get("ref"):
            issues.append({
                "severity": "error",
                "category": "missing_bibliography",
                "root_cause": f"Bibliography '{item['ref']}' named in the source was not found.",
                "message": f"missing bib {item['ref']}",
                "file": inventory.get("main_file") or "",
                "line": None,
                "source": "static",
            })
    for item in inventory.get("resolved_graphics") or []:
        if item.get("missing"):
            issues.append({
                "severity": "warning",
                "category": "missing_graphics",
                "root_cause": f"Graphics file '{item['ref']}' was not found. Compile may fail or show a placeholder.",
                "message": f"missing graphic {item['ref']}",
                "file": inventory.get("main_file") or "",
                "line": None,
                "source": "static",
            })

    main = inventory.get("main_file")
    if not main:
        issues.append({
            "severity": "error",
            "category": "no_main_file",
            "root_cause": "No main .tex file with \\documentclass and \\begin{document} could be identified.",
            "message": "main file not found",
            "file": "",
            "line": None,
            "source": "static",
        })
    else:
        for s in inventory.get("structures") or []:
            if s.get("path") == main:
                if not s.get("has_begin_document"):
                    issues.append({
                        "severity": "error",
                        "category": "incomplete_source",
                        "root_cause": "The main file has no \\begin{document}; this is a fragment, not a compilable source.",
                        "message": "missing \\begin{document}",
                        "file": main,
                        "line": None,
                        "source": "static",
                    })
                if not s.get("has_end_document"):
                    issues.append({
                        "severity": "error",
                        "category": "incomplete_source",
                        "root_cause": "The main file has no \\end{document}.",
                        "message": "missing \\end{document}",
                        "file": main,
                        "line": None,
                        "source": "static",
                    })
                if not s.get("documentclass"):
                    issues.append({
                        "severity": "error",
                        "category": "missing_template",
                        "root_cause": "The main file has no \\documentclass; the template is unspecified.",
                        "message": "missing \\documentclass",
                        "file": main,
                        "line": None,
                        "source": "static",
                    })

    # Dedup
    uniq = []
    seen = set()
    for it in issues:
        k = (it.get("category"), it.get("file"), it.get("line"), it.get("message"))
        if k in seen:
            continue
        seen.add(k)
        uniq.append(it)
    return uniq


def choose_commands(inventory: dict[str, Any], toolchain: dict[str, Any], project_root: Path) -> dict[str, Any]:
    rec = ((inventory.get("engine") or {}).get("recommended")) or "pdflatex"
    engines = toolchain.get("engines") or {}
    bibs = toolchain.get("bibliography_tools") or {}
    bib_needed = (inventory.get("engine") or {}).get("bibliography_tool")
    main = inventory.get("main_file") or ""
    job = Path(main).name
    chosen_engine = None
    if rec in engines:
        chosen_engine = rec
    elif rec == "xelatex" and "lualatex" in engines:
        chosen_engine = "lualatex"
    elif rec == "lualatex" and "xelatex" in engines:
        chosen_engine = "xelatex"
    else:
        for name in ("latexmk", "xelatex", "lualatex", "pdflatex", "latex"):
            if name in engines:
                chosen_engine = name
                break

    if not chosen_engine:
        return {
            "engine": None,
            "commands": [],
            "reason": "No TeX engine was found on PATH or in resources.yaml paths. Compile will not be fabricated.",
            "bibliography_tool": bib_needed,
        }

    commands: list[list[str]] = []
    engine_path = engines[chosen_engine]
    if chosen_engine == "latexmk":
        args = [engine_path, "-interaction=nonstopmode", "-file-line-error", "-halt-on-error-"]
        # latexmk uses -pdf / -xelatex / -lualatex
        prefer = (inventory.get("engine") or {}).get("recommended") or "pdflatex"
        if prefer == "xelatex":
            args.append("-xelatex")
        elif prefer == "lualatex":
            args.append("-lualatex")
        else:
            args.append("-pdf")
        args.append(job)
        commands.append(args)
    else:
        base = [engine_path, "-interaction=nonstopmode", "-file-line-error", job]
        commands.append(list(base))
        bib_tool = None
        if bib_needed == "biber" and "biber" in bibs:
            bib_tool = "biber"
            commands.append([bibs["biber"], Path(job).stem])
            commands.append(list(base))
            commands.append(list(base))
        elif bib_needed == "bibtex" and "bibtex" in bibs:
            bib_tool = "bibtex"
            commands.append([bibs["bibtex"], Path(job).stem])
            commands.append(list(base))
            commands.append(list(base))
        elif bib_needed and bib_needed not in bibs:
            bib_tool = bib_needed
            # still plan extra engine passes; record missing bib tool
        else:
            bib_tool = bib_needed
            # no bib needed: two passes for refs
            commands.append(list(base))
        return {
            "engine": chosen_engine,
            "engine_path": engine_path,
            "commands": commands,
            "reason": (inventory.get("engine") or {}).get("reason") or "available engine",
            "bibliography_tool": bib_tool,
            "bibliography_tool_available": (bib_tool in bibs) if bib_tool else None,
            "working_directory": str(project_root / Path(main).parent) if main else str(project_root),
            "jobname": job,
        }

    return {
        "engine": chosen_engine,
        "engine_path": engine_path,
        "commands": commands,
        "reason": (inventory.get("engine") or {}).get("reason") or "available engine",
        "bibliography_tool": bib_needed,
        "bibliography_tool_available": (bib_needed in bibs) if bib_needed else None,
        "working_directory": str(project_root / Path(main).parent) if main else str(project_root),
        "jobname": job,
    }


def run_commands(plan: dict[str, Any], timeout_s: int = 180) -> list[dict[str, Any]]:
    runs: list[dict[str, Any]] = []
    cwd = plan.get("working_directory") or "."
    for i, cmd in enumerate(plan.get("commands") or [], 1):
        started = time.time()
        record: dict[str, Any] = {
            "pass": i,
            "argv": cmd,
            "cwd": cwd,
        }
        try:
            proc = subprocess.run(
                cmd,
                check=False,
                cwd=cwd,
                capture_output=True,
                text=True,
                timeout=timeout_s,
            )
            record["returncode"] = proc.returncode
            record["elapsed_s"] = round(time.time() - started, 3)
            record["stdout_tail"] = (proc.stdout or "")[-4000:]
            record["stderr_tail"] = (proc.stderr or "")[-4000:]
            record["timed_out"] = False
        except subprocess.TimeoutExpired as exc:
            record["returncode"] = None
            record["elapsed_s"] = round(time.time() - started, 3)
            record["timed_out"] = True
            record["error"] = f"timed out after {timeout_s}s"
            record["stdout_tail"] = ((exc.stdout or b"") if isinstance(exc.stdout, (bytes, bytearray)) else (exc.stdout or "")) 
            if isinstance(record["stdout_tail"], (bytes, bytearray)):
                record["stdout_tail"] = record["stdout_tail"].decode("utf-8", "replace")[-4000:]
            else:
                record["stdout_tail"] = str(record["stdout_tail"])[-4000:]
            record["stderr_tail"] = str(exc.stderr or "")[-4000:]
        except OSError as exc:
            record["returncode"] = None
            record["elapsed_s"] = round(time.time() - started, 3)
            record["timed_out"] = False
            record["error"] = f"could not start: {exc}"
        runs.append(record)
        # If the engine itself could not start, later passes will not help.
        if record.get("error") and "could not start" in str(record.get("error")):
            break
    return runs


def collect_log_text(project_dir: Path, main_file: str, runs: list[dict[str, Any]]) -> tuple[str, str]:
    """Find the engine log produced by the compile, if any."""
    stem = Path(main_file).stem if main_file else ""
    parent = project_dir / Path(main_file).parent if main_file else project_dir
    candidates = []
    if stem:
        candidates.extend([
            parent / f"{stem}.log",
            parent / f"{stem}.blg",
        ])
    for path in candidates:
        if path.is_file():
            text, _, _ = read_text(path)
            if text.strip():
                return text, str(path)
    # fall back to concatenated stdout
    joined = "\n".join(str(r.get("stdout_tail") or "") + "\n" + str(r.get("stderr_tail") or "") for r in runs)
    return joined, ""


def conservative_fixes(
    project_root: Path,
    inventory: dict[str, Any],
    issues: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Apply only high-confidence source fixes. Record every edit. Skip risky changes."""
    changes: list[dict[str, Any]] = []
    main = inventory.get("main_file") or ""
    if not main:
        return changes
    main_path = project_root / main
    if not main_path.is_file():
        return changes
    text, enc, warnings = read_text(main_path)
    original = text
    loaded = {p["name"].lower() for p in inventory.get("packages") or []}

    packages_to_add: list[str] = []
    for issue in issues:
        pkg = issue.get("suggested_package")
        if not pkg:
            # infer from category
            if issue.get("category") == "missing_environment":
                m = re.search(r"usepackage\{([^}]+)\}", issue.get("root_cause") or "")
                if m:
                    pkg = m.group(1)
        if pkg and pkg.lower() not in loaded and pkg not in packages_to_add:
            # only add if we are reasonably sure
            if pkg.lower() in {
                "amsmath", "amssymb", "amsthm", "booktabs", "graphicx",
                "longtable", "tabularx",
            }:
                packages_to_add.append(pkg)

    if packages_to_add:
        insert = "".join(f"\\usepackage{{{p}}} % added by skill: conservative fix for a detected missing package\n" for p in packages_to_add)
        # insert after \documentclass line if present, else at top
        m = re.search(r"\\documentclass\s*(?:\[[^\]]*\])?\s*\{[^}]+\}\s*\n", text)
        if m:
            text = text[:m.end()] + insert + text[m.end():]
        else:
            text = insert + text
        for p in packages_to_add:
            loaded.add(p.lower())
            changes.append({
                "file": main,
                "action": "add_usepackage",
                "package": p,
                "reason": f"high-confidence: source uses a command/environment that requires {p}, and it was not loaded",
            })

    if text != original:
        write_text(main_path, text)
    return changes


def lookup_template_version(toolchain: dict[str, Any], inventory: dict[str, Any]) -> dict[str, Any]:
    info: dict[str, Any] = {"lookups": [], "class_path": None, "class_name": None}
    cls = (inventory.get("documentclass") or {}).get("name") if inventory.get("documentclass") else None
    info["class_name"] = cls
    kpse = (toolchain.get("utils") or {}).get("kpsewhich")
    if not (kpse and cls):
        local = inventory.get("cls_files") or []
        info["class_path"] = local[0] if local else None
        info["note"] = "kpsewhich not available or no documentclass; recorded local .cls if any."
        return info
    try:
        proc = subprocess.run(
            [kpse, f"{cls}.cls"],
            check=False,
            capture_output=True,
            text=True,
            timeout=15,
        )
        info["lookups"].append({"argv": [kpse, f"{cls}.cls"], "stdout": (proc.stdout or "").strip(), "returncode": proc.returncode})
        if proc.returncode == 0 and proc.stdout.strip():
            info["class_path"] = proc.stdout.strip()
    except (OSError, subprocess.TimeoutExpired) as exc:
        info["lookups"].append({"error": str(exc)})
    return info
