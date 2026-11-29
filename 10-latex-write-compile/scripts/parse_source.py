#!/usr/bin/env python3
"""Extract formulas, tables, citations, labels, refs, and template fields from TeX/Bib."""
from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import Any, Iterable

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import line_number, read_text, rel_to, snippet, strip_tex_comments  # noqa: E402

MATH_ENVS = (
    "equation", "equation*", "align", "align*", "alignat", "alignat*",
    "flalign", "flalign*", "gather", "gather*", "multline", "multline*",
    "eqnarray", "eqnarray*", "displaymath", "math", "IEEEeqnarray",
)
THEOREM_ENVS = (
    "theorem", "lemma", "proposition", "corollary", "definition",
    "remark", "proof", "assumption", "claim", "example",
)
TABLE_ENVS = ("tabular", "tabular*", "tabularx", "tabulary", "longtable")

CITE_RE = re.compile(
    r"\\(cite[a-zA-Z]*|parencite|textcite|autocite|footcite|fullcite)\s*(?:\[[^\]]*\]){0,2}\s*\{([^}]*)\}"
)
LABEL_RE = re.compile(r"\\label\s*\{([^}]+)\}")
REF_RE = re.compile(
    r"\\(eqref|cref|Cref|pageref|autoref|ref)\s*(?:\[[^\]]*\])?\s*\{([^}]+)\}"
)
CAPTION_RE = re.compile(r"\\caption\s*(?:\[[^\]]*\])?\s*\{")
FIELD_CMDS = (
    "title", "author", "date", "thanks", "keywords", "keyword",
    "abstract", "affiliation", "address", "email", "institute",
    "studentnumber", "studentid", "advisor", "supervisor",
    "degree", "major", "subject", "tnotetext", "ead",
)
FIELD_RE = re.compile(
    r"\\(" + "|".join(FIELD_CMDS) + r")\s*(?:\[[^\]]*\])?\s*\{",
)
BIB_ENTRY_RE = re.compile(r"@(\w+)\s*\{\s*([^,\s]+)\s*,", re.M)
ENV_OPEN_RE = re.compile(r"\\begin\s*\{([A-Za-z*]+)\}")
ENV_CLOSE_RE = re.compile(r"\\end\s*\{([A-Za-z*]+)\}")


def _keys(blob: str) -> list[str]:
    return [part.strip() for part in blob.split(",") if part.strip()]


def _brace_group(text: str, open_idx: int) -> tuple[str, int]:
    """Return the contents of the first {...} starting at or after open_idx, and end index."""
    start = text.find("{", open_idx)
    if start < 0:
        return "", open_idx
    depth = 0
    i = start
    while i < len(text):
        ch = text[i]
        if ch == "\\" and i + 1 < len(text):
            i += 2
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return text[start + 1:i], i + 1
        i += 1
    return text[start + 1:], len(text)


def extract_macros(text: str, regex: re.Pattern[str]) -> list[dict[str, Any]]:
    body = strip_tex_comments(text)
    out: list[dict[str, Any]] = []
    for m in regex.finditer(body):
        out.append({
            "text": m.group(0),
            "line": line_number(body, m.start()),
            "groups": [g for g in m.groups() if g is not None],
        })
    return out


def extract_cites(path: str, text: str) -> list[dict[str, Any]]:
    body = strip_tex_comments(text)
    out: list[dict[str, Any]] = []
    for m in CITE_RE.finditer(body):
        for key in _keys(m.group(2)):
            out.append({
                "file": path,
                "line": line_number(body, m.start()),
                "command": m.group(1),
                "key": key,
                "snippet": snippet(body, m.start(), m.end()),
            })
    return out


def extract_labels(path: str, text: str) -> list[dict[str, Any]]:
    body = strip_tex_comments(text)
    return [
        {
            "file": path,
            "line": line_number(body, m.start()),
            "label": m.group(1).strip(),
            "snippet": snippet(body, m.start(), m.end()),
        }
        for m in LABEL_RE.finditer(body)
    ]


def extract_refs(path: str, text: str) -> list[dict[str, Any]]:
    body = strip_tex_comments(text)
    out: list[dict[str, Any]] = []
    for m in REF_RE.finditer(body):
        for key in _keys(m.group(2)):
            out.append({
                "file": path,
                "line": line_number(body, m.start()),
                "command": m.group(1),
                "label": key,
                "snippet": snippet(body, m.start(), m.end()),
            })
    return out


def extract_fields(path: str, text: str) -> list[dict[str, Any]]:
    body = strip_tex_comments(text)
    out: list[dict[str, Any]] = []
    for m in FIELD_RE.finditer(body):
        contents, _ = _brace_group(body, m.start())
        out.append({
            "file": path,
            "line": line_number(body, m.start()),
            "field": m.group(1),
            "value": " ".join(contents.split())[:500],
            "empty": not contents.strip(),
        })
    # abstract environment
    for m in re.finditer(r"\\begin\s*\{abstract\}(.*?)\\end\s*\{abstract\}", body, re.S):
        out.append({
            "file": path,
            "line": line_number(body, m.start()),
            "field": "abstract",
            "value": " ".join(m.group(1).split())[:500],
            "empty": not m.group(1).strip(),
        })
    return out


def extract_math(path: str, text: str) -> list[dict[str, Any]]:
    body = strip_tex_comments(text)
    items: list[dict[str, Any]] = []
    for env in MATH_ENVS:
        pattern = re.compile(r"\\begin\s*\{" + re.escape(env) + r"\}(.*?)\\end\s*\{" + re.escape(env) + r"\}", re.S)
        for m in pattern.finditer(body):
            content = m.group(1)
            labels = [x.group(1).strip() for x in LABEL_RE.finditer(content)]
            items.append({
                "file": path,
                "line": line_number(body, m.start()),
                "kind": "environment",
                "environment": env,
                "numbered": not env.endswith("*") and env not in {"displaymath", "math"},
                "labels": labels,
                "snippet": snippet(content, 0, len(content), 240),
            })
    # display \[ \] and $$ $$
    for kind, pattern in (
        ("bracket", re.compile(r"\\\[(.+?)\\\]", re.S)),
        ("dollardollar", re.compile(r"\$\$(.+?)\$\$", re.S)),
    ):
        for m in pattern.finditer(body):
            items.append({
                "file": path,
                "line": line_number(body, m.start()),
                "kind": kind,
                "environment": kind,
                "numbered": False,
                "labels": [x.group(1).strip() for x in LABEL_RE.finditer(m.group(1))],
                "snippet": snippet(m.group(1), 0, len(m.group(1)), 240),
            })
    # inline $...$ (not $$)
    inline = re.compile(r"(?<!\\)\$(?!\$)(.+?)(?<!\\)\$")
    for m in inline.finditer(body):
        items.append({
            "file": path,
            "line": line_number(body, m.start()),
            "kind": "inline",
            "environment": "inline",
            "numbered": False,
            "labels": [],
            "snippet": snippet(m.group(1), 0, len(m.group(1)), 160),
        })
    return items


def _split_tex_row(row: str) -> list[str]:
    cells: list[str] = []
    buf: list[str] = []
    depth = 0
    i = 0
    while i < len(row):
        ch = row[i]
        if ch == "\\" and i + 1 < len(row):
            buf.append(ch)
            buf.append(row[i + 1])
            i += 2
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth = max(0, depth - 1)
        if ch == "&" and depth == 0:
            cells.append(" ".join("".join(buf).split()))
            buf = []
            i += 1
            continue
        buf.append(ch)
        i += 1
    tail = " ".join("".join(buf).split())
    if tail or cells:
        cells.append(tail)
    return cells


def extract_tables(path: str, text: str) -> list[dict[str, Any]]:
    body = strip_tex_comments(text)
    tables: list[dict[str, Any]] = []
    for env in TABLE_ENVS:
        pattern = re.compile(
            r"\\begin\s*\{" + re.escape(env) + r"\}\s*(?:\[[^\]]*\])?\s*(?:\{(?P<cols>[^}]*)\})?(?P<body>.*?)\\end\s*\{" + re.escape(env) + r"\}",
            re.S,
        )
        for m in pattern.finditer(body):
            cols = (m.group("cols") or "").strip()
            raw = m.group("body") or ""
            # drop \caption / \label inside longtable before first row if needed
            rows = []
            for chunk in re.split(r"\\\\", raw):
                cleaned = chunk.strip()
                if not cleaned or cleaned.startswith("\\hline") or cleaned in {"\\toprule", "\\midrule", "\\bottomrule"}:
                    # may still be a row if it contains &
                    if "&" not in cleaned:
                        continue
                if re.fullmatch(r"\\(hline|toprule|midrule|bottomrule)\s*", cleaned):
                    continue
                cells = _split_tex_row(cleaned)
                # strip trailing \\ leftovers and \hline
                cells = [re.sub(r"\\(hline|toprule|midrule|bottomrule)\s*$", "", c).strip() for c in cells]
                if any(cells):
                    rows.append(cells)
            col_count = len(re.findall(r"[lcrpX@|!]", cols)) if cols else (max((len(r) for r in rows), default=0))
            # better column count from preamble letters
            col_spec_count = len(re.findall(r"[lcrXmY]", cols)) if cols else 0
            expected = col_spec_count or col_count
            mismatches = [i + 1 for i, r in enumerate(rows) if expected and len(r) != expected]
            # nearby caption / label
            window_start = max(0, m.start() - 400)
            window = body[window_start:m.end() + 200]
            captions = [extract_braced_after(window, "\\caption")]
            labels = [x.group(1).strip() for x in LABEL_RE.finditer(window)]
            tables.append({
                "file": path,
                "line": line_number(body, m.start()),
                "environment": env,
                "column_spec": cols,
                "column_count": expected,
                "row_count": len(rows),
                "rows": rows,
                "row_width_mismatches": mismatches,
                "captions": [c for c in captions if c],
                "labels": labels,
                "uses_booktabs": any("\\toprule" in raw or "\\midrule" in raw or "\\bottomrule" in raw for _ in (0,)),
            })
    return tables


def extract_braced_after(text: str, cmd: str) -> str:
    idx = text.find(cmd)
    if idx < 0:
        return ""
    contents, _ = _brace_group(text, idx)
    return " ".join(contents.split())[:400]


def extract_bib_keys(path: str, text: str) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for m in BIB_ENTRY_RE.finditer(text):
        out.append({
            "file": path,
            "line": line_number(text, m.start()),
            "type": m.group(1).lower(),
            "key": m.group(2).strip(),
        })
    return out


def env_balance(path: str, text: str) -> list[dict[str, Any]]:
    body = strip_tex_comments(text)
    stack: list[tuple[str, int]] = []
    issues: list[dict[str, Any]] = []
    # iterate in order
    tokens = sorted(
        [("begin", m) for m in ENV_OPEN_RE.finditer(body)]
        + [("end", m) for m in ENV_CLOSE_RE.finditer(body)],
        key=lambda item: item[1].start(),
    )
    for kind, m in tokens:
        name = m.group(1)
        ln = line_number(body, m.start())
        if kind == "begin":
            stack.append((name, ln))
        else:
            if not stack:
                issues.append({
                    "file": path,
                    "line": ln,
                    "kind": "extra_end",
                    "environment": name,
                    "message": f"\\end{{{name}}} has no matching \\begin",
                })
                continue
            # pop until match or report mismatch
            open_name, open_ln = stack[-1]
            if open_name == name:
                stack.pop()
            else:
                issues.append({
                    "file": path,
                    "line": ln,
                    "kind": "env_mismatch",
                    "environment": name,
                    "message": f"\\end{{{name}}} at line {ln} does not match \\begin{{{open_name}}} at line {open_ln}",
                    "open_line": open_ln,
                    "open_environment": open_name,
                })
                stack.pop()
    for name, ln in stack:
        issues.append({
            "file": path,
            "line": ln,
            "kind": "missing_end",
            "environment": name,
            "message": f"\\begin{{{name}}} at line {ln} has no matching \\end",
        })
    return issues


def dollar_and_brace_issues(path: str, text: str) -> list[dict[str, Any]]:
    body = strip_tex_comments(text)
    issues: list[dict[str, Any]] = []
    # unescaped $ count, ignoring $$
    dollars = 0
    i = 0
    while i < len(body):
        if body[i] == "\\" and i + 1 < len(body):
            i += 2
            continue
        if body[i] == "$":
            if i + 1 < len(body) and body[i + 1] == "$":
                i += 2
                continue
            dollars += 1
        i += 1
    if dollars % 2 == 1:
        issues.append({
            "file": path,
            "line": 1,
            "kind": "odd_dollar_count",
            "message": f"unescaped single-dollar count is {dollars} (odd); possible math-mode mismatch",
        })
    braces = 0
    i = 0
    while i < len(body):
        if body[i] == "\\" and i + 1 < len(body):
            i += 2
            continue
        if body[i] == "{":
            braces += 1
        elif body[i] == "}":
            braces -= 1
        i += 1
    if braces != 0:
        issues.append({
            "file": path,
            "line": 1,
            "kind": "brace_imbalance",
            "message": f"unescaped brace balance is {braces:+d}; possible missing or extra braces",
        })
    return issues


def analyze_files(files: Iterable[tuple[str, Path]]) -> dict[str, Any]:
    cites: list[dict[str, Any]] = []
    labels: list[dict[str, Any]] = []
    refs: list[dict[str, Any]] = []
    fields: list[dict[str, Any]] = []
    math: list[dict[str, Any]] = []
    tables: list[dict[str, Any]] = []
    bibs: list[dict[str, Any]] = []
    env_issues: list[dict[str, Any]] = []
    syntax_issues: list[dict[str, Any]] = []
    warnings: list[str] = []

    for rel, path in files:
        text, _, warn = read_text(path)
        warnings.extend(warn)
        if path.suffix.lower() == ".bib":
            bibs.extend(extract_bib_keys(rel, text))
            continue
        if path.suffix.lower() not in {".tex", ".sty", ".cls", ".ltx"}:
            continue
        cites.extend(extract_cites(rel, text))
        labels.extend(extract_labels(rel, text))
        refs.extend(extract_refs(rel, text))
        fields.extend(extract_fields(rel, text))
        math.extend(extract_math(rel, text))
        tables.extend(extract_tables(rel, text))
        env_issues.extend(env_balance(rel, text))
        syntax_issues.extend(dollar_and_brace_issues(rel, text))

    return {
        "citations": cites,
        "labels": labels,
        "references": refs,
        "template_fields": fields,
        "formulas": math,
        "tables": tables,
        "bib_entries": bibs,
        "environment_issues": env_issues,
        "syntax_issues": syntax_issues,
        "warnings": warnings,
        "counts": {
            "citations": len(cites),
            "unique_cite_keys": len({c["key"] for c in cites}),
            "labels": len(labels),
            "references": len(refs),
            "formulas": len(math),
            "numbered_formulas": sum(1 for m in math if m.get("numbered")),
            "tables": len(tables),
            "bib_entries": len(bibs),
            "template_fields": len(fields),
            "environment_issues": len(env_issues),
            "syntax_issues": len(syntax_issues),
        },
    }
