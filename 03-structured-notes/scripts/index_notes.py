#!/usr/bin/env python3
"""Build a retrievable index over structured notes.

Makes the notes “用得上”: each card field, section note, knowledge point,
condition and limitation can be looked up by token and resolved back to
its anchors. A --query mode demonstrates retrieval; it does not invent
hits that are not in the notes.
"""
from __future__ import annotations

import argparse
import re
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from common import load_json, write_json, write_text  # noqa: E402

TOKEN_RE = re.compile(r"[A-Za-z][A-Za-z0-9\-]{1,}|[\u4e00-\u9fff]{1,}|[0-9]+(?:\.[0-9]+)?%?", re.U)
STOP = {
    "the", "a", "an", "and", "or", "of", "to", "in", "on", "for", "with", "by",
    "from", "as", "at", "is", "are", "was", "were", "be", "this", "that", "these",
    "those", "we", "our", "their", "its", "into", "than", "then", "also",
}


def tokenize(text: str) -> list[str]:
    toks = [t.lower() for t in TOKEN_RE.findall(text or "")]
    return [t for t in toks if t not in STOP and len(t) > 1]


def add_entry(
    entries: list[dict[str, Any]],
    entry_id: str,
    kind: str,
    field: str,
    text: str,
    anchors: Any,
    extra: dict[str, Any] | None = None,
) -> None:
    text = (text or "").strip()
    if not text:
        return
    item = {
        "id": entry_id,
        "kind": kind,
        "field": field,
        "text": text,
        "anchors": anchors or [],
        "tokens": sorted(set(tokenize(text))),
    }
    if extra:
        item.update(extra)
    entries.append(item)


def collect(notes: dict[str, Any]) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    card = notes.get("paper_card") or notes.get("card") or {}
    fields = card.get("fields") if isinstance(card, dict) else None
    if isinstance(fields, list):
        for i, f in enumerate(fields, 1):
            name = f.get("name") or f.get("field") or f"field{i}"
            add_entry(
                entries,
                f"card.{name}",
                "card_field",
                name,
                f.get("value") or f.get("text") or "",
                f.get("anchors") or f.get("anchor") or [],
                {"status": f.get("status")},
            )
    elif isinstance(card, dict):
        for name, val in card.items():
            if name in {"fields", "title"}:
                continue
            if isinstance(val, dict):
                add_entry(
                    entries,
                    f"card.{name}",
                    "card_field",
                    name,
                    val.get("value") or val.get("text") or "",
                    val.get("anchors") or val.get("anchor") or [],
                )
            elif isinstance(val, str):
                add_entry(entries, f"card.{name}", "card_field", name, val, [])

    for i, sec in enumerate(notes.get("section_notes") or notes.get("sections") or [], 1):
        sid = sec.get("section_id") or sec.get("id") or f"S{i}"
        body = sec.get("summary") or sec.get("note") or sec.get("text") or ""
        add_entry(
            entries,
            f"section.{sid}",
            "section_note",
            sec.get("title") or sid,
            body,
            sec.get("anchors") or [],
            {"section_id": sid, "order": i},
        )
        # purpose/method/result subfields if present
        for sub in ("purpose", "method", "result", "conclusion", "transition"):
            if sec.get(sub):
                add_entry(
                    entries,
                    f"section.{sid}.{sub}",
                    "section_field",
                    sub,
                    sec.get(sub) if isinstance(sec.get(sub), str) else (sec.get(sub) or {}).get("text") or "",
                    (sec.get(sub) or {}).get("anchors") if isinstance(sec.get(sub), dict) else sec.get("anchors") or [],
                    {"section_id": sid},
                )

    for i, kp in enumerate(notes.get("knowledge_points") or [], 1):
        kid = kp.get("id") or f"K{i}"
        add_entry(
            entries,
            f"kp.{kid}",
            "knowledge_point",
            kp.get("type") or kp.get("kind") or "knowledge",
            kp.get("text") or kp.get("claim") or "",
            kp.get("anchors") or [],
            {"aliases": kp.get("aliases") or []},
        )

    for i, cond in enumerate(notes.get("conditions") or notes.get("limitations") or [], 1):
        cid = cond.get("id") or f"C{i}"
        add_entry(
            entries,
            f"condition.{cid}",
            "condition",
            cond.get("kind") or cond.get("type") or "condition",
            cond.get("text") or cond.get("value") or "",
            cond.get("anchors") or [],
        )
    # Some builds keep limitations separately
    if notes.get("limitations") and notes.get("conditions") is not notes.get("limitations"):
        for i, cond in enumerate(notes.get("limitations") or [], 1):
            if not isinstance(cond, dict):
                add_entry(entries, f"limit.{i}", "limitation", "limitation", str(cond), [])
                continue
            cid = cond.get("id") or f"L{i}"
            add_entry(
                entries,
                f"limit.{cid}",
                "limitation",
                cond.get("kind") or "limitation",
                cond.get("text") or cond.get("value") or "",
                cond.get("anchors") or [],
            )
    return entries


def search(entries: list[dict[str, Any]], query: str, limit: int = 8) -> list[dict[str, Any]]:
    qtoks = tokenize(query)
    if not qtoks:
        return []
    scored: list[tuple[int, dict[str, Any]]] = []
    for e in entries:
        et = set(e.get("tokens") or [])
        hit = sum(1 for t in qtoks if t in et)
        if hit:
            # Prefer exact phrase
            bonus = 2 if query.lower() in (e.get("text") or "").lower() else 0
            scored.append((hit + bonus, e))
    scored.sort(key=lambda x: (-x[0], x[1].get("id") or ""))
    results = []
    for score, e in scored[:limit]:
        results.append({
            "id": e.get("id"),
            "kind": e.get("kind"),
            "field": e.get("field"),
            "text": e.get("text"),
            "anchors": e.get("anchors") or [],
            "score": score,
        })
    return results


def render_md(entries: list[dict[str, Any]]) -> str:
    lines = [
        "# 可检索笔记索引",
        "",
        "每条都可以按字段或关键词找回，并回到原文锚点。本文件由笔记草稿生成，不是正式案例答案。",
        "",
        f"共 {len(entries)} 条。",
        "",
        "| id | 类型 | 字段 | 摘录 | 锚点数 |",
        "|----|------|------|------|--------|",
    ]
    for e in entries:
        excerpt = (e.get("text") or "").replace("|", "/").replace("\n", " ")
        if len(excerpt) > 80:
            excerpt = excerpt[:77] + "..."
        anchors = e.get("anchors") or []
        n = len(anchors) if isinstance(anchors, list) else (1 if anchors else 0)
        lines.append(f"| {e.get('id')} | {e.get('kind')} | {e.get('field')} | {excerpt} | {n} |")
    return "\n".join(lines) + "\n"


def load_notes(work_dir: Path, output_dir: Path) -> dict[str, Any]:
    for path in (
        output_dir / "notes.json",
        work_dir / "notes.json",
        output_dir / "structured_notes.json",
        work_dir / "structured_notes.json",
    ):
        data = load_json(path, optional=True)
        if data:
            return data
    # The pipeline writes split files rather than a single notes.json.
    assembled: dict[str, Any] = {}
    card = load_json(output_dir / "paper_card.json", optional=True) or load_json(work_dir / "paper_card.json", optional=True)
    if card:
        assembled["paper_card"] = card
        if isinstance(card, dict) and card.get("conditions") and "conditions" not in assembled:
            assembled["conditions"] = card.get("conditions")
        if isinstance(card, dict) and card.get("limitations") and "limitations" not in assembled:
            assembled["limitations"] = card.get("limitations")
    sections = load_json(output_dir / "section_notes.json", optional=True) or load_json(work_dir / "section_notes.json", optional=True)
    if sections:
        assembled["section_notes"] = sections
    kps = load_json(output_dir / "knowledge_points.json", optional=True) or load_json(work_dir / "knowledge_points.json", optional=True)
    if kps:
        assembled["knowledge_points"] = kps
    conds = load_json(output_dir / "conditions.json", optional=True) or load_json(work_dir / "conditions.json", optional=True)
    if conds:
        assembled["conditions"] = conds
    limits = load_json(output_dir / "limitations.json", optional=True) or load_json(work_dir / "limitations.json", optional=True)
    if limits:
        assembled["limitations"] = limits
    return assembled


def main() -> int:
    parser = argparse.ArgumentParser(description="Build or query a retrievable notes index")
    parser.add_argument("--work-dir", default="/app/work")
    parser.add_argument("--output-dir", default="/app/output")
    parser.add_argument("--query", default="", help="optional retrieval query")
    args = parser.parse_args()
    work_dir = Path(args.work_dir)
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    notes = load_notes(work_dir, output_dir)
    entries = collect(notes)
    index = {
        "entry_count": len(entries),
        "entries": entries,
        "note": "Index over the generated notes only. A hit is not an official score.",
    }
    write_json(work_dir / "search_index.json", index)
    write_json(output_dir / "search_index.json", index)
    write_text(output_dir / "notes_index.md", render_md(entries))

    if args.query:
        hits = search(entries, args.query)
        write_json(output_dir / "search_hits.json", {"query": args.query, "hits": hits})
        print(f"query={args.query!r} hits={len(hits)}")
        for h in hits:
            print(f"- {h['id']} ({h['kind']}) {h['text'][:120]}")
    else:
        print(f"indexed {len(entries)} note entries")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
