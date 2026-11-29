#!/usr/bin/env python3
"""Align a methods/experiments draft with the extracted element inventory.

Flags unsourced numbers, coverage holes, conflicts left unresolved, and
values in the prose that disagree with the materials. Never invents a
correct value to replace an unsourced one.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import read_text, write_json, write_text  # noqa: E402

NUMBER_RE = re.compile(
    r"(?<![A-Za-z0-9_.])"
    r"(?:v)?"
    r"([+-]?(?:\d+\.\d+|\.\d+|\d+)(?:[eE][+-]?\d+)?)"
    r"(?![A-Za-z_])"
)
# Versions like 3.11, 0.3, 1.4.2 should be kept as full tokens when possible.
VERSION_RE = re.compile(r"\bv?\d+(?:\.\d+){1,4}\b")
RATIO_RE = re.compile(r"\b\d+(?:\.\d+)?\s*[:/]\s*\d+(?:\.\d+)?(?:\s*[:/]\s*\d+(?:\.\d+)?)*\b")

# Very common integers that often appear as list numbers or generic wording.
LOW_PRIORITY_INTS = {str(i) for i in range(0, 11)}

MARKER_RE = re.compile(r"\[(GAP|CONFLICT|CONFIRM)\]")


def load_inventory(path: Path) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(data, list):
        return {"items": data, "conflicts": [], "gaps": []}
    return data


def norm_num(text: str) -> str | None:
    s = text.strip().lstrip("+")
    s = s[1:] if s.lower().startswith("v") and re.match(r"v\d", s.lower()) else s
    try:
        val = float(s)
    except ValueError:
        return None
    if val == int(val) and abs(val) < 1e15 and "e" not in s.lower() and "." not in s:
        return str(int(val))
    return format(val, ".12g")


VERSION_TOKEN_RE = re.compile(r"v?\d+(?:\.\d+){1,4}")
RATIO_TOKEN_RE = re.compile(r"\d+(?:\.\d+)?(?:\s*[/:]\s*\d+(?:\.\d+)?)+")


def inventory_index(items: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    by_value: dict[str, list[dict[str, Any]]] = {}
    for it in items:
        if it.get("source_role") == "manuscript":
            continue
        keys = set()
        raw = str(it.get("value", "")).strip()
        keys.add(raw)
        keys.add(raw.lstrip("v"))
        n = it.get("value_num")
        if n is not None:
            keys.add(format(float(n), ".12g"))
            if float(n) == int(n) and abs(float(n)) < 1e15:
                keys.add(str(int(n)))
        # pkg==1.4.2, local-1.2, ToyReviews-v0.3, 0.7/0.15/0.15
        for m in VERSION_TOKEN_RE.finditer(raw):
            tok = m.group(0)
            keys.add(tok)
            keys.add(tok.lstrip("v"))
        for m in RATIO_TOKEN_RE.finditer(raw):
            keys.add(re.sub(r"\s+", "", m.group(0)))
        for k in keys:
            if k == "":
                continue
            by_value.setdefault(k, []).append(it)
    return by_value


def extract_candidates(text: str) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    occupied: list[tuple[int, int]] = []

    def overlap(a: int, b: int) -> bool:
        return any(not (b <= s or a >= e) for s, e in occupied)

    for m in RATIO_RE.finditer(text):
        found.append({"token": m.group(0), "kind": "ratio", "start": m.start(), "end": m.end(), "priority": "high"})
        occupied.append((m.start(), m.end()))
    for m in VERSION_RE.finditer(text):
        if overlap(m.start(), m.end()):
            continue
        tok = m.group(0)
        # single-part integers already handled later; versions have a dot
        if "." not in tok:
            continue
        found.append({"token": tok, "kind": "version", "start": m.start(), "end": m.end(), "priority": "high"})
        occupied.append((m.start(), m.end()))
    for m in NUMBER_RE.finditer(text):
        if overlap(m.start(), m.end()):
            continue
        tok = m.group(1)
        # skip bare years in a conservative way? still check them
        priority = "low" if tok.lstrip("+-") in LOW_PRIORITY_INTS and "." not in tok and "e" not in tok.lower() else "high"
        # line number contexts: "1." at line start is often a list marker
        line_start = text.rfind("\n", 0, m.start()) + 1
        prefix = text[line_start:m.start()]
        if re.fullmatch(r"\s*", prefix) and text[m.end():m.end()+1] in {".", ")", "、"}:
            priority = "low"
            kind = "list-marker"
        else:
            kind = "number"
        found.append({"token": tok, "kind": kind, "start": m.start(), "end": m.end(), "priority": priority})
        occupied.append((m.start(), m.end()))
    return found


def context(text: str, start: int, end: int) -> str:
    line_start = text.rfind("\n", 0, start) + 1
    line_end = text.find("\n", end)
    if line_end < 0:
        line_end = len(text)
    return " ".join(text[line_start:line_end].split())[:240]


def line_of(text: str, index: int) -> int:
    return text.count("\n", 0, max(0, index)) + 1


def match_token(token: str, by_value: dict[str, list[dict[str, Any]]]) -> list[dict[str, Any]]:
    compact = re.sub(r"\s+", "", token)
    keys = {token, token.lstrip("v+"), compact, compact.lstrip("v")}
    n = norm_num(token)
    if n is not None:
        keys.add(n)
    # Ratios: sourced if the full ratio is indexed, or every part is independently sourced.
    parts = re.split(r"[/:]", compact)
    hits: list[dict[str, Any]] = []
    seen = set()

    def add_from(k: str) -> None:
        for it in by_value.get(k, []):
            if it["id"] in seen:
                continue
            seen.add(it["id"])
            hits.append(it)

    for k in keys:
        add_from(k)
    if not hits and len(parts) >= 2 and all(p and (p in by_value or (norm_num(p) or "") in by_value) for p in parts):
        for p in parts:
            add_from(p)
            if norm_num(p):
                add_from(norm_num(p))
    return hits


def _norm(s: str) -> str:
    s = re.sub(r"[`*_>#\[\]()（）“”\"']", " ", s)
    s = re.sub(r"\s+", " ", s)
    return s.lower().strip()


def _text_covers_phrase(phrase: str, text_n: str) -> bool:
    phrase_n = _norm(phrase)
    if not phrase_n:
        return True
    if phrase_n in text_n:
        return True
    # Paraphrase / markdown backticks: require most distinctive tokens.
    tokens = [tok for tok in re.split(r"[\s,;:，。；：/]+", phrase_n) if len(tok) >= 4]
    if tokens:
        hits = sum(1 for tok in tokens if tok in text_n)
        if hits >= min(3, len(tokens)) or hits / len(tokens) >= 0.6:
            return True
    # Long commands: a 24-char window of the body is enough.
    body = re.sub(r"^\[[^\]]+\]\s*", "", phrase_n).strip()
    if len(body) >= 24:
        for i in range(0, len(body) - 23, 8):
            if body[i:i+24] in text_n:
                return True
    return False


def coverage_missing(items: list[dict[str, Any]], text: str) -> list[dict[str, Any]]:
    """Inventory items whose value never appears in the chapter text."""
    missing = []
    text_lc = text.lower()
    text_n = _norm(text)
    for it in items:
        if it.get("source_role") == "manuscript":
            continue
        val = str(it.get("value", "")).strip()
        if not val or val in {"true", "false", "null", "mentioned"}:
            name_leaf = it["name"].split(".")[-1]
            if name_leaf.lower() in text_lc or val.lower() in text_lc:
                continue
            if name_leaf.lower() not in text_lc:
                missing.append(it)
            continue
        if val.lower() in text_lc or val.lstrip("v").lower() in text_lc:
            continue
        if _text_covers_phrase(val, text_n):
            continue
        n = it.get("value_num")
        if n is not None:
            forms = {format(float(n), ".12g"), str(n)}
            if float(n) == int(n) and abs(float(n)) < 1e15:
                forms.add(str(int(n)))
            if any(f in text for f in forms):
                continue
        missing.append(it)
    return missing


def unresolved_markers(text: str) -> list[dict[str, Any]]:
    found = []
    for m in MARKER_RE.finditer(text):
        found.append({
            "marker": m.group(0),
            "line": line_of(text, m.start()),
            "context": context(text, m.start(), m.end()),
        })
    return found


def align(inventory: dict[str, Any], chapter_text: str, chapter_name: str) -> dict[str, Any]:
    items = inventory.get("items") or []
    by_value = inventory_index(items)
    candidates = extract_candidates(chapter_text)
    unsourced_high = []
    unsourced_low = []
    sourced = []
    for cand in candidates:
        hits = match_token(cand["token"], by_value)
        rec = {
            "token": cand["token"],
            "kind": cand["kind"],
            "priority": cand["priority"],
            "line": line_of(chapter_text, cand["start"]),
            "context": context(chapter_text, cand["start"], cand["end"]),
            "matched_ids": [h["id"] for h in hits],
            "matched": [
                {"id": h["id"], "name": h["name"], "value": h["value"], "source": h["source"]}
                for h in hits
            ],
        }
        if hits:
            sourced.append(rec)
        elif cand["priority"] == "high":
            unsourced_high.append(rec)
        else:
            unsourced_low.append(rec)

    missing = coverage_missing(items, chapter_text)
    markers = unresolved_markers(chapter_text)
    conflicts = inventory.get("conflicts") or []
    gaps = inventory.get("gaps") or []

    # A conflict is "resolved in prose" only if the prose mentions the conflict
    # or keeps a [CONFLICT] marker. Mentions of only one value are not resolution.
    unresolved_conflicts = []
    for c in conflicts:
        name = c.get("name", "")
        if "[CONFLICT]" in chapter_text and name.lower() in chapter_text.lower():
            continue
        if "CONFLICT" in chapter_text and name.lower() in chapter_text.lower():
            continue
        unresolved_conflicts.append(c)

    issues = []
    for rec in unsourced_high:
        issues.append({
            "type": "unsourced_number",
            "severity": "error",
            "message": f"章节中的数值 {rec['token']} 在要素清单中找不到来源，可能是为行文补出的值",
            "detail": rec,
        })
    for rec in unsourced_low:
        issues.append({
            "type": "unsourced_common_number",
            "severity": "review",
            "message": f"常见小整数或列表序号 {rec['token']} 未在清单中精确匹配，请人工扫一眼",
            "detail": rec,
        })
    for it in missing:
        if it["category"] in {"parameter", "dataset", "setting", "control", "reproducibility"}:
            # skip very generic 'path' leaves that create noise
            leaf = it["name"].split(".")[-1].lower()
            if leaf in {"path", "type", "key", "id"}:
                continue
            issues.append({
                "type": "coverage_gap",
                "severity": "warning",
                "message": f"材料中的 {it['name']}={it['value']} 未出现在章节正文中",
                "detail": it,
            })
    for c in unresolved_conflicts:
        issues.append({
            "type": "unresolved_conflict",
            "severity": "error",
            "message": f"参数 {c.get('name')} 在材料中有冲突取值，正文未保留冲突标记或说明",
            "detail": c,
        })

    errors = [i for i in issues if i["severity"] == "error"]
    ok_unsourced = len(unsourced_high) == 0
    ok_conflicts = len(unresolved_conflicts) == 0
    return {
        "chapter": chapter_name,
        "n_numbers_in_text": len(candidates),
        "n_sourced": len(sourced),
        "n_unsourced_high": len(unsourced_high),
        "n_unsourced_low": len(unsourced_low),
        "n_coverage_missing": len(missing),
        "n_markers": len(markers),
        "n_unresolved_conflicts": len(unresolved_conflicts),
        "sourced": sourced,
        "unsourced_high": unsourced_high,
        "unsourced_low": unsourced_low,
        "coverage_missing": [
            {"id": it["id"], "name": it["name"], "value": it["value"], "category": it["category"], "source": it["source"]}
            for it in missing
        ],
        "markers": markers,
        "unresolved_conflicts": unresolved_conflicts,
        "material_gaps": gaps,
        "issues": issues,
        "alignment_ok_for_numbers": ok_unsourced,
        "conflicts_marked": ok_conflicts,
    }


def render_alignment_md(report: dict[str, Any]) -> str:
    lines = [
        "# 正文与材料对齐报告",
        "",
        f"检查文件：{report.get('chapter')}",
        f"- 正文数值标记：{report['n_numbers_in_text']}（已对齐 {report['n_sourced']}，高优先级未对齐 {report['n_unsourced_high']}，低优先级 {report['n_unsourced_low']}）",
        f"- 材料要素未写入正文：{report['n_coverage_missing']}",
        f"- 未解消的参数冲突：{report['n_unresolved_conflicts']}",
        f"- 正文中保留的 [GAP]/[CONFLICT]/[CONFIRM] 标记：{report['n_markers']}",
        "",
        "## 可能为行文补出的数值（必须处理）",
    ]
    if report["unsourced_high"]:
        for rec in report["unsourced_high"]:
            lines.append(f"- 第 {rec['line']} 行：`{rec['token']}` — {rec['context']}")
    else:
        lines.append("- 无。正文中的高优先级数值都能在要素清单中找到。")
    lines += ["", "## 未解消冲突"]
    if report["unresolved_conflicts"]:
        for c in report["unresolved_conflicts"]:
            vals = "; ".join(f"{v['value']} @ {v['source']['path']}:{v['source']['line']}" for v in c["values"])
            lines.append(f"- {c.get('name')}: {vals}")
    else:
        lines.append("- 无，或正文已保留冲突说明。")
    lines += ["", "## 材料已有但正文未写到的要素"]
    missing = report["coverage_missing"]
    if missing:
        for it in missing[:80]:
            src = it["source"]
            lines.append(f"- {it['name']} = {it['value']}  （{src['path']}:{src['line']}）")
        if len(missing) > 80:
            lines.append(f"- … 另有 {len(missing) - 80} 条未列出")
    else:
        lines.append("- 抽出的要素在正文中都能找到对应痕迹。")
    lines += ["", "## 仍保留的人工标记"]
    if report["markers"]:
        for m in report["markers"]:
            lines.append(f"- 第 {m['line']} 行：{m['marker']} — {m['context']}")
    else:
        lines.append("- 正文没有 [GAP]/[CONFLICT]/[CONFIRM] 标记。若材料仍有缺口，应补回标记而不是删掉问题。")
    lines.append("")
    return "\n".join(lines)


def render_source_map(report: dict[str, Any]) -> tuple[str, list[dict[str, Any]]]:
    rows = []
    for rec in report.get("sourced", []):
        for m in rec["matched"]:
            rows.append({
                "token": rec["token"],
                "chapter_line": rec["line"],
                "item_id": m["id"],
                "name": m["name"],
                "value": m["value"],
                "source_path": m["source"]["path"],
                "source_line": m["source"]["line"],
                "chapter_context": rec["context"],
            })
    lines = [
        "# 数字与论断来源映射",
        "",
        "| 正文数值 | 正文行 | 要素 ID | 名称 | 材料取值 | 材料位置 |",
        "|----------|--------|---------|------|----------|----------|",
    ]
    for r in rows:
        ctx_name = str(r["name"]).replace("|", "\\|")
        lines.append(
            f"| {r['token']} | {r['chapter_line']} | {r['item_id']} | {ctx_name} | {str(r['value']).replace('|', '\\|')} | {r['source_path']}:{r['source_line']} |"
        )
    if not rows:
        lines.append("| — | — | — | — | — | 正文还没有对齐到材料的数值 |")
    lines.append("")
    return "\n".join(lines), rows


def main() -> int:
    parser = argparse.ArgumentParser(description="Align a methods chapter with the element inventory.")
    parser.add_argument("--inventory", required=True)
    parser.add_argument("--chapter", required=True)
    parser.add_argument("--output-dir", required=True)
    args = parser.parse_args()

    inv = load_inventory(Path(args.inventory))
    chapter_path = Path(args.chapter)
    if not chapter_path.is_file():
        print(f"chapter not found: {chapter_path}", file=sys.stderr)
        report = {
            "chapter": str(chapter_path),
            "error": "chapter file not found",
            "alignment_ok_for_numbers": False,
            "conflicts_marked": False,
            "issues": [{"type": "missing_chapter", "severity": "error", "message": f"chapter not found: {chapter_path}"}],
            "unsourced_high": [],
            "unsourced_low": [],
            "coverage_missing": [],
            "markers": [],
            "unresolved_conflicts": [],
            "sourced": [],
            "n_numbers_in_text": 0,
            "n_sourced": 0,
            "n_unsourced_high": 0,
            "n_unsourced_low": 0,
            "n_coverage_missing": 0,
            "n_markers": 0,
            "n_unresolved_conflicts": 0,
        }
    else:
        text, _, warns = read_text(chapter_path)
        report = align(inv, text, chapter_path.name)
        report["read_warnings"] = warns
    out = Path(args.output_dir)
    write_json(out / "alignment_report.json", report)
    write_text(out / "alignment_report.md", render_alignment_md(report))
    md, rows = render_source_map(report)
    write_text(out / "source_map.md", md)
    write_json(out / "source_map.json", rows)
    print(
        f"alignment: unsourced_high={report.get('n_unsourced_high')} "
        f"coverage_missing={report.get('n_coverage_missing')} "
        f"unresolved_conflicts={report.get('n_unresolved_conflicts')}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
