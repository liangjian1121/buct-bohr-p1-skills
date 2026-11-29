#!/usr/bin/env python3
"""Build a grounded intro/related-work draft from extracted case materials.

The draft only uses sources present in the input. Missing evidence is flagged,
never fabricated. The Agent should revise the prose against the original files.
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from common import (  # noqa: E402
    CONTRIB_RE,
    FINDING_RE,
    LIMITATION_RE,
    VAGUE_OPENERS,
    author_year_label,
    family_name,
    first_heading,
    has_cjk,
    jaccard,
    language_guess,
    load_json,
    looks_like_this_work,
    normalize_space,
    now_iso,
    parse_citations,
    parse_source_fields,
    split_authors,
    split_sentences,
    strip_meta_lines,
    tokens,
    unique,
    unique_keep,
    write_json,
    write_text,
)

FIG_RE = re.compile(r"(?:图|表|Figure|Fig\.|Table|Tab\.)\s*([A-Za-z]?\d+[A-Za-z]?)", re.I)
YEAR_RE = re.compile(r"\b((?:19|20)\d{2}[a-z]?)\b")


def role_of(doc: dict[str, Any]) -> str:
    role = doc.get("role") or "document"
    rel = str(doc.get("rel") or doc.get("name") or "")
    text = doc.get("text") or ""
    if role in {"this_work", "bibliography", "meta", "prior_source"}:
        return role
    if rel in {"case.json", "task.md"}:
        return "meta"
    if looks_like_this_work(rel, text):
        return "this_work"
    if (doc.get("bib_entries") or []) and not (text.strip() and len(split_sentences(text)) > 8):
        return "bibliography"
    if role in {"document", "structured", "other"}:
        return "prior_source" if rel not in {"case.json", "task.md"} else "meta"
    return role


def short_span(text: str, limit: int = 220) -> str:
    t = normalize_space(text)
    return t if len(t) <= limit else t[: limit - 1] + "…"


def source_card(doc: dict[str, Any], bib_index: dict[str, dict[str, Any]], idx: int) -> dict[str, Any]:
    text = doc.get("text") or ""
    rel = doc.get("rel") or doc.get("name") or f"doc-{idx}"
    title = doc.get("title_guess") or first_heading(text) or rel
    # Prefer matching bib metadata when a title or key overlaps.
    meta = {}
    blob = (title + " " + rel).lower()
    for key, entry in bib_index.items():
        hay = " ".join([key, entry.get("title") or "", entry.get("authors") or ""]).lower()
        if key.lower() in blob or (entry.get("title") and entry["title"].lower() in blob) or (entry.get("title") and blob in entry["title"].lower()):
            meta = entry
            break
        if entry.get("title") and jaccard(tokens(entry["title"]), tokens(title)) >= 0.5:
            meta = entry
            break

    fields = parse_source_fields(text)
    authors = fields.get("authors") or meta.get("authors") or ""
    year = fields.get("year") or meta.get("year") or ""
    venue = fields.get("venue") or meta.get("venue") or ""
    key = fields.get("id") or meta.get("id") or ""
    if fields.get("title"):
        title = fields["title"]
    if not year:
        # Only accept a year if it appears near a title/author heading, not any year in the body.
        head = "\n".join((text or "").splitlines()[:8])
        ym = YEAR_RE.search(head)
        if ym:
            year = ym.group(1)
    if not key:
        key = re.sub(r"[^A-Za-z0-9]+", "", Path(rel).stem)[:40] or f"src{idx}"

    body = strip_meta_lines(text)
    sents = split_sentences(body)
    findings, limits, methods, conditions = [], [], [], []
    for s in sents:
        rec = {"text": s, "span": short_span(s), "origin": rel}
        if LIMITATION_RE.search(s):
            limits.append(rec)
        if FINDING_RE.search(s):
            findings.append(rec)
        if re.search(r"(method|approach|algorithm|模型|方法|算法|采用|提出)", s, re.I) and not re.search(r"本文|we propose|our contribution", s, re.I):
            methods.append(rec)
        if re.search(r"(under|when|assuming|仅适用于|只适用于|在.+条件下|适用于|适用条件)", s, re.I):
            conditions.append(rec)

    figures = unique(FIG_RE.findall(text))
    label = author_year_label(authors, year) or key
    return {
        "id": key,
        "label": label,
        "title": title,
        "authors": authors,
        "year": year,
        "venue": venue,
        "origin": rel,
        "role": role_of(doc),
        "findings": findings[:20],
        "limitations": limits[:20],
        "methods": methods[:20],
        "conditions": conditions[:12],
        "figures": figures,
        "citations_in_text": parse_citations(text),
        "excerpt": short_span(body, 400),
        "token_set": sorted(tokens(" ".join([re.sub(r"\((?:EXAMPLE FIXTURE|fixture)\)", "", title, flags=re.I), body, " ".join(x["text"] for x in methods[:8]), " ".join(x["text"] for x in findings[:8])]))),
    }


def build_bib_index(documents: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    index: dict[str, dict[str, Any]] = {}
    for doc in documents:
        for entry in doc.get("bib_entries") or []:
            if entry.get("id"):
                index[entry["id"]] = dict(entry)
                index[entry["id"]]["origin"] = entry.get("origin") or doc.get("rel")
    return index


def group_sources(cards: list[dict[str, Any]]) -> list[dict[str, Any]]:
    prior = [c for c in cards if c.get("role") != "this_work"]
    if not prior:
        return []
    parent = {c["id"]: c["id"] for c in prior}

    def find(x: str) -> str:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: str, b: str) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    token_map = {c["id"]: set(c.get("token_set") or []) for c in prior}
    for i, a in enumerate(prior):
        for b in prior[i + 1 :]:
            inter = token_map[a["id"]] & token_map[b["id"]]
            score = jaccard(token_map[a["id"]], token_map[b["id"]])
            if score >= 0.14 or len(inter) >= 4:
                union(a["id"], b["id"])

    clusters: dict[str, list[dict[str, Any]]] = {}
    for c in prior:
        clusters.setdefault(find(c["id"]), []).append(c)

    groups = []
    for i, members in enumerate(clusters.values(), 1):
        GENERIC = {
            "example", "fixture", "workshop", "notes", "report", "informal",
            "局限", "适用条件", "条件", "表明", "该工作", "该方法", "工作",
            "title", "flags", "typo",
        }
        shared: list[str] = []
        if members:
            inter = set(members[0].get("token_set") or [])
            for m in members[1:]:
                inter &= set(m.get("token_set") or [])
            shared = [w for w in sorted(inter) if w not in GENERIC and "example" not in w and "fixture" not in w]
            # Prefer short content words over n-gram fragments when naming a group.
            def name_key(w: str) -> tuple[int, int, str]:
                is_cjk = bool(__import__("re").search(r"[\u4e00-\u9fff]", w))
                return (0 if is_cjk and len(w) == 2 else 1 if is_cjk and len(w) == 3 else 2, len(w), w)
            shared = sorted(shared, key=name_key)[:10]
        if shared:
            name = " / ".join(shared[:3])
            basis = "这些来源在方法或问题表述上共享词项：" + "、".join(shared[:6])
        elif len(members) == 1:
            name = members[0].get("label") or members[0]["id"]
            basis = "材料中没有足够的共享特征把它与其他来源归入同一路线，故单独成组，避免按年份硬排。"
        else:
            name = f"group-{i}"
            basis = "来源被分到同一组，但缺少可命名的共享方法词，需要人工确认分组依据。"
        groups.append(
            {
                "id": f"G{i}",
                "name": name,
                "basis": basis,
                "comparison_dimensions": ["问题设定", "方法路线", "数据与评价方式"],
                "members": [
                    {
                        "id": m["id"],
                        "label": m["label"],
                        "title": m["title"],
                        "authors": m["authors"],
                        "year": m["year"],
                        "venue": m["venue"],
                        "origin": m["origin"],
                        "findings": [x["span"] for x in m.get("findings") or []],
                        "limitations": [x["span"] for x in m.get("limitations") or []],
                        "methods": [x["span"] for x in m.get("methods") or []],
                        "conditions": [x["span"] for x in m.get("conditions") or []],
                    }
                    for m in members
                ],
            }
        )
    return groups


def bind_claim(text: str, cards: list[dict[str, Any]], bib_index: dict[str, dict[str, Any]]) -> dict[str, Any]:
    explicit = parse_citations(text)
    cites: list[str] = []
    spans: list[dict[str, str]] = []
    confidence = "unsupported"
    note = ""

    def resolve(token: str) -> dict[str, Any] | None:
        t = token.strip()
        if t in bib_index:
            return bib_index[t]
        tl = t.lower()
        for c in cards:
            if t == c["id"] or t == c["label"] or tl == (c.get("id") or "").lower():
                return c
            year = str(c.get("year") or "")
            if year and year in t:
                families = [family_name(p).lower() for p in split_authors(c.get("authors") or "")]
                if c.get("label"):
                    families.append(c["label"].split()[0].lower())
                if any(f and f in t.lower() for f in families):
                    return c
        return None

    for tok in explicit:
        rec = resolve(tok)
        if rec:
            cites.append(rec.get("id") or rec.get("label") or tok)
            spans.append({"source_id": rec.get("id") or tok, "origin": rec.get("origin") or "", "matched": tok})
        else:
            cites.append(tok)
            spans.append({"source_id": "", "origin": "", "matched": tok, "note": "citation token not found in inventory"})

    if explicit and any(s.get("source_id") for s in spans):
        confidence = "explicit"
        note = "citation mark in the sentence resolved to an inventory source"
    elif explicit:
        confidence = "inferred"
        note = "sentence has a citation mark, but it could not be fully resolved against the inventory"

    if confidence == "unsupported":
        tset = tokens(text)
        scored = []
        for c in cards:
            sc = jaccard(tset, set(c.get("token_set") or []))
            # Prefer distinctive overlap, not generic academic words already filtered.
            if sc >= 0.2:
                scored.append((sc, c))
        scored.sort(key=lambda x: x[0], reverse=True)
        if scored:
            c = scored[0][1]
            cites.append(c["id"])
            spans.append({"source_id": c["id"], "origin": c.get("origin") or "", "matched": "token overlap", "score": f"{scored[0][0]:.2f}"})
            confidence = "inferred"
            note = "no explicit citation; bound by overlapping distinctive terms, needs human check"

    if re.search(r"作者判断|we believe|we argue|我们认为|可以认为", text, re.I):
        confidence = "author_judgment"
        if not note:
            note = "marked as author judgment"
    if any(v.lower() in text.lower() for v in VAGUE_OPENERS):
        if confidence == "unsupported":
            note = (note + " " if note else "") + "vague opener without a source"
        else:
            note = (note + " " if note else "") + "contains a vague opener; keep only if a concrete problem and source remain"

    return {
        "claim": text,
        "citations": unique(cites),
        "source_spans": spans,
        "confidence": confidence,
        "note": note.strip(),
    }


def derive_gaps(prior: list[dict[str, Any]], this_cards: list[dict[str, Any]]) -> list[dict[str, Any]]:
    gaps: list[dict[str, Any]] = []
    # Common limitation tokens across at least two sources.
    lim_items: list[tuple[dict[str, Any], dict[str, Any], set[str]]] = []
    for c in prior:
        for lim in c.get("limitations") or []:
            lim_items.append((c, lim, tokens(lim.get("text") or "")))

    used = set()
    for i, (c1, lim1, t1) in enumerate(lim_items):
        partners = [c1["id"]]
        evidence = [{"source_id": c1["id"], "origin": c1["origin"], "span": lim1.get("span") or lim1.get("text")}]
        for j, (c2, lim2, t2) in enumerate(lim_items):
            if j <= i or c2["id"] == c1["id"]:
                continue
            if jaccard(t1, t2) >= 0.2:
                partners.append(c2["id"])
                evidence.append({"source_id": c2["id"], "origin": c2["origin"], "span": lim2.get("span") or lim2.get("text")})
        key = tuple(sorted(set(partners)))
        if len(key) >= 2 and key not in used:
            used.add(key)
            gaps.append(
                {
                    "id": f"gap-shared-{len(gaps)+1}",
                    "kind": "shared_limitation",
                    "statement": "已引工作存在可对照的共同限制，见下列原文局限。",
                    "derived_from": evidence,
                    "this_work_fill": "",
                    "needs_review": False,
                }
            )

    # Single-source limitations still count as candidate gaps, but must stay attributed.
    for c in prior:
        for n, lim in enumerate(c.get("limitations") or [], 1):
            gaps.append(
                {
                    "id": f"gap-{c['id']}-{n}",
                    "kind": "source_limitation",
                    "statement": lim.get("span") or lim.get("text"),
                    "derived_from": [{"source_id": c["id"], "origin": c["origin"], "span": lim.get("span") or lim.get("text")}],
                    "this_work_fill": "",
                    "needs_review": False,
                }
            )

    # If this-work text claims to address a limitation, record the correspondence when terms overlap.
    this_blobs = []
    for c in this_cards:
        this_blobs.append((c, " ".join([c.get("excerpt") or ""] + [x["text"] for x in (c.get("methods") or []) + (c.get("findings") or [])])))
    for gap in gaps:
        gset = tokens(" ".join(e.get("span") or "" for e in gap["derived_from"]))
        for card, blob in this_blobs:
            if (jaccard(gset, tokens(blob)) >= 0.08 or len(gset & tokens(blob)) >= 3) and tokens(blob):
                gap["this_work_fill"] = f"本文材料 {card['origin']} 中有与该局限词项重叠的方法或结果表述，需人工确认是否真正填补。"
                break
        if not gap["this_work_fill"]:
            gap["this_work_fill"] = "本文材料未给出可核对的对应填补，保持 [材料不足]，不要写成已完成工作。"
            gap["needs_review"] = True
    return gaps[:30]


def align_contributions(this_cards: list[dict[str, Any]]) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for c in this_cards:
        text = "\n".join(
            [c.get("excerpt") or ""]
            + [x.get("text") or "" for x in (c.get("methods") or []) + (c.get("findings") or [])]
        )
        # Also scan original sentences from excerpt is weak; use limitations? no.
        # Re-split from methods/findings plus any contrib-like sentences stored as findings/methods.
        candidates = []
        for bucket in (c.get("methods") or []), (c.get("findings") or []):
            for rec in bucket:
                if CONTRIB_RE.search(rec.get("text") or "") or re.search(r"(我们|本文|we |our )", rec.get("text") or "", re.I):
                    candidates.append(rec)
        if not candidates:
            for rec in (c.get("methods") or [])[:5]:
                candidates.append(rec)
        figs = c.get("figures") or []
        for n, rec in enumerate(candidates, 1):
            ev = [rec.get("span") or rec.get("text")]
            if figs:
                ev.extend(f"figure/table mention: {f}" for f in figs[:6])
            items.append(
                {
                    "id": f"contrib-{c['id']}-{n}",
                    "statement": rec.get("span") or rec.get("text"),
                    "evidence": ev,
                    "origin": c.get("origin"),
                    "aligned": bool(rec.get("text")),
                    "note": "compressed from this-work materials only; do not broaden the scope",
                }
            )
    return items[:20]


def pick_background_sentences(this_cards: list[dict[str, Any]], prior: list[dict[str, Any]]) -> list[dict[str, Any]]:
    sents: list[dict[str, Any]] = []

    def consider(text: str, origin: str, source_id: str, prefer: bool = False) -> None:
        t = normalize_space(text or "")
        if len(t) < 12:
            return
        if any(v.lower() in t.lower() for v in VAGUE_OPENERS):
            return
        if re.search(r"本文贡献仅限于|贡献如下|our contributions? (?:are|include)", t, re.I) and not prefer:
            return
        sents.append({"text": t, "origin": origin, "source_id": source_id})

    # Prefer this-work opening / problem sentences, not contribution wrap-ups.
    problem_re = re.compile(r"(问题|局限|不能|无法|不足|however|cannot|fail|未解决|已有)", re.I)
    for c in this_cards:
        body_sents = split_sentences(strip_meta_lines(c.get("excerpt") or ""))
        # excerpt may be short; also use extracted sentences.
        pool = body_sents + [rec.get("text") or "" for rec in (c.get("findings") or []) + (c.get("methods") or [])]
        # If excerpt is too short, we still have methods/findings.
        ranked = []
        for t in pool:
            if not t:
                continue
            score = 2 if problem_re.search(t) else 0
            score -= 2 if re.search(r"本文贡献|our contribution", t, re.I) else 0
            ranked.append((score, t))
        ranked.sort(key=lambda x: -x[0])
        for score, t in ranked:
            before = len(sents)
            consider(t, c["origin"], c["id"], prefer=score >= 2)
            if len([s for s in sents if s["source_id"] == c["id"]]) >= 3:
                break
    for c in prior:
        for rec in (c.get("findings") or [])[:1] + (c.get("limitations") or [])[:1]:
            consider(rec.get("text") or rec.get("span") or "", c["origin"], c["id"])
        if len(sents) >= 7:
            break
    return unique_keep(sents)[:8]


def render_manuscript(
    lang: str,
    case_id: str,
    this_cards: list[dict[str, Any]],
    prior: list[dict[str, Any]],
    groups: list[dict[str, Any]],
    gaps: list[dict[str, Any]],
    contribs: list[dict[str, Any]],
    claims: list[dict[str, Any]],
    warnings: list[str],
) -> str:
    zh = lang == "zh"
    lines: list[str] = []
    if zh:
        lines += [
            "# 引言与相关工作（草稿，仅依据当前案例材料）",
            "",
            "> 本稿只使用输入中出现的来源。未在材料中出现的文献不会被补写。"
            "标有 `[待核]`、`[材料不足]`、`[作者判断]` 的句子需要人工确认。"
            + (f" case_id：{case_id}。" if case_id else " 输入未提供 case_id，未编造。"),
            "",
            "## 研究背景",
            "",
        ]
    else:
        lines += [
            "# Introduction and related work (draft; grounded in case materials only)",
            "",
            "> This draft uses only sources present in the input. Papers that do not appear in the materials are not added. "
            "Sentences marked `[待核]`, `[材料不足]`, or `[作者判断]` need human review."
            + (f" case_id: {case_id}." if case_id else " No case_id was provided; none was invented."),
            "",
            "## Research background",
            "",
        ]

    bg = pick_background_sentences(this_cards, prior)
    if bg:
        for item in bg:
            label = next((c["label"] or c["id"] for c in this_cards + prior if c["id"] == item["source_id"]), item["source_id"])
            lines.append(f"{item['text']} [{label}]")
            lines.append("")
    else:
        lines.append("材料未提供可用于交代具体研究脉络或未解决问题的句子。此处保持 [材料不足]，不使用空转铺垫。" if zh else "The materials do not provide sentences that establish a concrete research lineage or unsolved problem. Left as [材料不足]; no vague opener was added.")
        lines.append("")

    lines.append("## 相关工作" if zh else "## Related work")
    lines.append("")
    if not groups:
        lines.append("文献库为空或没有可分组的已有工作，不能编造相关工作。已在核对标记中说明。" if zh else "The literature inventory is empty; related work was not invented.")
        lines.append("")
    for g in groups:
        lines.append(f"### {g['id']}：{g['name']}")
        lines.append("")
        lines.append(("分组依据：" if zh else "Grouping basis: ") + g["basis"])
        lines.append("")
        lines.append("比较维度：问题设定、方法路线、数据与评价方式。" if zh else "Comparison dimensions: problem setting, method family, data and evaluation.")
        lines.append("")
        for m in g["members"]:
            label = m.get("label") or m["id"]
            meta_bits = [x for x in [m.get("authors"), m.get("year"), m.get("venue")] if x]
            meta = "；".join(meta_bits) if meta_bits else "作者/年份/来源字段在输入中缺失，未补造"
            def clean_span(s: str) -> str:
                return re.sub(r"^(结论|局限|适用条件|方法)\s*[:：]\s*", "", s or "").strip()

            findings = "；".join(clean_span(x) for x in m.get("findings")[:2]) if m.get("findings") else "材料未抽出可核对的结论句"
            cond = "；".join(clean_span(x) for x in m.get("conditions")[:2]) if m.get("conditions") else "材料未明确适用条件"
            lim = "；".join(clean_span(x) for x in m.get("limitations")[:2]) if m.get("limitations") else "材料未抽出局限句"
            if zh:
                lines.append(f"- **{label}**（{meta}；来源：{m.get('origin')}）。结论：{findings} 适用条件：{cond} 局限：{lim} [{m['id']}]")
            else:
                lines.append(f"- **{label}** ({meta}; source: {m.get('origin')}). Claim: {findings} Conditions: {cond} Limitations: {lim} [{m['id']}]")
        lines.append("")
        if len(g["members"]) >= 2:
            labels = "、".join(m.get("label") or m["id"] for m in g["members"])
            lines.append((f"同维度比较：{labels} 被放在同一路线下，以便对照方法取舍与适用边界，而不是按时间罗列。比较仅基于上列已抽出的结论、条件与局限。" if zh else f"Same-dimension comparison: {labels} are grouped so trade-offs can be compared; the comparison uses only the extracted claims, conditions, and limitations."))
            lines.append("")
        else:
            lines.append("该组只有一项来源，未做跨工作比较，避免把单篇摘要扩展成一条路线。" if zh else "Only one source is in this group; no cross-paper comparison was invented.")
            lines.append("")

    lines.append("## 研究空白" if zh else "## Research gap")
    lines.append("")
    shared = [g for g in gaps if g.get("kind") == "shared_limitation"]
    show = shared or gaps[:6]
    if not show:
        lines.append("无法从已引文献的局限或冲突推出空白，不编造空白。 [材料不足]" if zh else "No gap could be derived from cited limitations or conflicts; none was invented. [材料不足]")
        lines.append("")
    for g in show[:8]:
        ev = "；".join(f"{e['source_id']}: {e['span']}" for e in g.get("derived_from") or [])
        fill = g.get("this_work_fill") or ""
        lines.append(f"- {g.get('statement')}（依据：{ev}）。与本文对应：{fill}")
        lines.append("")

    lines.append("## 贡献" if zh else "## Contributions")
    lines.append("")
    if not contribs:
        lines.append("本文材料中没有可压缩成贡献条目的方法、图表或结果表述，故不撰写贡献。 [材料不足]" if zh else "This-work materials do not contain statements that can be compressed into contributions. [材料不足]")
        lines.append("")
    for i, c in enumerate(contribs, 1):
        ev = "；".join(c.get("evidence") or []) or "无"
        lines.append(f"{i}. {c.get('statement')}（证据：{ev}；来源：{c.get('origin')}）")
        lines.append("")

    lines.append("## 引用列表" if zh else "## References used")
    lines.append("")
    used_ids = set()
    for cl in claims:
        used_ids.update(cl.get("citations") or [])
    for c in prior + this_cards:
        if c["id"] in used_ids or c.get("role") != "this_work":
            bits = [c.get("authors") or "作者字段缺失", c.get("year") or "年份缺失", c.get("title") or "", c.get("venue") or "来源字段缺失", f"id={c['id']}", f"file={c.get('origin')}"]
            lines.append("- " + "；".join(b for b in bits if b))
    if not prior and not this_cards:
        lines.append("无可用来源。" if zh else "No sources available.")
    lines.append("")
    if warnings:
        lines.append("## 运行说明" if zh else "## Runtime notes")
        lines.append("")
        for w in warnings:
            lines.append(f"- {w}")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def render_source_log(cards: list[dict[str, Any]], bib_index: dict[str, Any]) -> str:
    lines = ["# 来源日志", "", "只记录输入中实际出现的来源与字段。缺字段保持为空，不补造。", ""]
    for c in cards:
        lines.append(f"## {c['id']} （{c.get('label') or ''}）")
        lines.append("")
        for k in ("role", "title", "authors", "year", "venue", "origin"):
            lines.append(f"- {k}: {c.get(k) or '（缺失）'}")
        lines.append(f"- findings: {len(c.get('findings') or [])}")
        lines.append(f"- limitations: {len(c.get('limitations') or [])}")
        lines.append(f"- methods: {len(c.get('methods') or [])}")
        lines.append("")
    if bib_index:
        lines.append("## 书目条目")
        lines.append("")
        for key, e in bib_index.items():
            lines.append(f"- `{key}`: {e.get('authors') or ''} ({e.get('year') or ''}). {e.get('title') or ''}. {e.get('venue') or ''}. origin={e.get('origin')}")
        lines.append("")
    return "\n".join(lines)


def render_flags(warnings: list[str], claims: list[dict[str, Any]], gaps: list[dict[str, Any]], prior: list[dict], this_cards: list[dict]) -> str:
    lines = ["# 核对标记与不确定性", ""]
    if not prior:
        lines.append("- 文献库为空或没有已有工作文本：不能撰写相关工作或空白，status 不得写成 success。")
    if not this_cards:
        lines.append("- 未识别到本文材料：贡献部分保持材料不足，不要编造方法或实验结果。")
    for w in warnings:
        lines.append(f"- {w}")
    weak = [c for c in claims if c.get("confidence") in {"unsupported", "inferred", "author_judgment"}]
    if weak:
        lines.append("")
        lines.append("## 需要人工确认的论断")
        lines.append("")
        for c in weak:
            lines.append(f"- [{c['confidence']}] {c['claim']} —— {c.get('note') or ''} citations={c.get('citations')}")
    needs = [g for g in gaps if g.get("needs_review")]
    if needs:
        lines.append("")
        lines.append("## 空白与本文对应未确认")
        lines.append("")
        for g in needs:
            lines.append(f"- {g['id']}: {g.get('this_work_fill')}")
    lines.append("")
    return "\n".join(lines)


def self_check(manuscript: str, claims: list[dict[str, Any]], groups: list, gaps: list, contribs: list, cards: list, prior: list, this_cards: list) -> dict[str, Any]:
    inventory = {c["id"] for c in cards}
    inventory.update({c.get("label") for c in cards if c.get("label")})
    unknown = []
    for cl in claims:
        for cite in cl.get("citations") or []:
            if cite not in inventory and not any(cite == c["id"] or cite == c.get("label") or (c.get("year") and c["year"] in cite) for c in cards):
                unknown.append(cite)
    sections_ok = all(k in manuscript for k in ("研究背景", "相关工作", "研究空白", "贡献")) or all(
        k.lower() in manuscript.lower() for k in ("Research background", "Related work", "Research gap", "Contributions")
    )
    unsupported = sum(1 for c in claims if c.get("confidence") == "unsupported")
    vague = [v for v in VAGUE_OPENERS if v.lower() in manuscript.lower()]
    ok = sections_ok and not unknown and (bool(prior) or "材料不足" in manuscript or "not invented" in manuscript.lower())
    return {
        "four_sections_present": sections_ok,
        "unknown_citations": unique(unknown),
        "unsupported_claims": unsupported,
        "n_claims": len(claims),
        "n_groups": len(groups),
        "n_gaps": len(gaps),
        "n_contributions": len(contribs),
        "n_prior_sources": len(prior),
        "n_this_work": len(this_cards),
        "vague_openers_in_draft": vague,
        "passed_structural_checks": ok and not vague,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Draft intro/related work from extracted materials only.")
    parser.add_argument("--work-dir", default="/app/work")
    parser.add_argument("--output-dir", default="/app/output")
    parser.add_argument("--summary", default="")
    parser.add_argument("--documents", default="")
    args = parser.parse_args()

    work_dir = Path(args.work_dir)
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    summary = load_json(Path(args.summary) if args.summary else work_dir / "case_summary.json", optional=True)
    docs_payload = load_json(Path(args.documents) if args.documents else work_dir / "documents.json", optional=True)
    documents = docs_payload.get("documents") if isinstance(docs_payload, dict) else []
    warnings = list(summary.get("warnings") or []) if isinstance(summary, dict) else []
    if isinstance(summary, dict):
        warnings.extend(f"missing input: {m}" for m in (summary.get("missing") or []))
    if not documents:
        warnings.append("no extracted documents")

    bib_index = build_bib_index(documents)
    cards: list[dict[str, Any]] = []
    # Build cards from textual documents, then add bib-only entries not already represented.
    used_bib = set()
    n = 0
    for doc in documents:
        role = role_of(doc)
        if role == "meta":
            continue
        text = doc.get("text") or ""
        if role == "bibliography" and not text.strip():
            continue
        if role == "bibliography" and (doc.get("bib_entries") or []) and len(split_sentences(text)) <= 3:
            continue
        n += 1
        card = source_card(doc, bib_index, n)
        card["role"] = role if role != "document" else card["role"]
        if looks_like_this_work(card["origin"], text):
            card["role"] = "this_work"
        cards.append(card)
        used_bib.add(card["id"].lower())
        if card.get("title"):
            used_bib.add(card["title"].lower())

    for key, entry in bib_index.items():
        if key.lower() in used_bib or (entry.get("title") or "").lower() in used_bib:
            continue
        cards.append(
            {
                "id": key,
                "label": author_year_label(entry.get("authors") or "", entry.get("year") or "") or key,
                "title": entry.get("title") or "",
                "authors": entry.get("authors") or "",
                "year": entry.get("year") or "",
                "venue": entry.get("venue") or "",
                "origin": entry.get("origin") or "",
                "role": "prior_source",
                "findings": [],
                "limitations": [],
                "methods": [],
                "conditions": [],
                "figures": [],
                "citations_in_text": [],
                "excerpt": "",
                "token_set": sorted(tokens(" ".join([entry.get("title") or "", entry.get("authors") or ""]))),
            }
        )

    this_cards = [c for c in cards if c.get("role") == "this_work"]
    prior = [c for c in cards if c.get("role") != "this_work"]
    # If every document was tagged this_work, keep the richest one and move others to prior when possible.
    if this_cards and not prior and len(this_cards) > 1:
        this_cards = this_cards[:1]
        prior = [c for c in cards if c["id"] != this_cards[0]["id"]]
        for c in prior:
            c["role"] = "prior_source"

    groups = group_sources(prior)
    gaps = derive_gaps(prior, this_cards)
    contribs = align_contributions(this_cards)

    claim_seeds: list[str] = []
    for c in this_cards + prior:
        for rec in (c.get("findings") or [])[:4] + (c.get("limitations") or [])[:3]:
            claim_seeds.append(rec.get("text") or rec.get("span") or "")
    claims = [bind_claim(s, cards, bib_index) for s in unique(claim_seeds) if s]

    lang = (summary or {}).get("language") or language_guess(
        (summary or {}).get("task_excerpt") or "",
        " ".join((d.get("text") or "")[:500] for d in documents[:5]),
    )
    if lang not in {"zh", "en"}:
        lang = "zh" if has_cjk((summary or {}).get("task_excerpt") or "") else "en"

    case_id = (summary or {}).get("case_id") or ""
    manuscript = render_manuscript(lang, case_id, this_cards, prior, groups, gaps, contribs, claims, warnings)
    # Bind factual draft sentences only, not headings, disclaimers, or reference-list boilerplate.
    extra_sents = []
    for rec in pick_background_sentences(this_cards, prior):
        extra_sents.append(rec.get("text") or "")
    for c in contribs:
        extra_sents.append(c.get("statement") or "")
    for g in gaps:
        extra_sents.append(g.get("statement") or "")
    for sent in unique(extra_sents):
        if sent and sent not in claim_seeds and len(sent) >= 12:
            claims.append(bind_claim(sent, cards, bib_index))

    check = self_check(manuscript, claims, groups, gaps, contribs, cards, prior, this_cards)
    status = "success"
    limits = []
    if not prior:
        status = "failed" if not this_cards else "partial"
        limits.append("no prior sources available; related work and gaps cannot be completed")
    elif not this_cards:
        status = "partial"
        limits.append("no this-work materials; contributions left incomplete")
    if (summary or {}).get("missing"):
        status = "partial" if status == "success" else status
        limits.append("some referenced inputs were missing")
    if check["unsupported_claims"] or check["unknown_citations"] or check["vague_openers_in_draft"]:
        status = "partial" if status == "success" else status
        if check["unsupported_claims"]:
            limits.append(f"{check['unsupported_claims']} claims remain unsupported")
        if check["unknown_citations"]:
            limits.append("some citation tokens were not in the inventory")
        if check["vague_openers_in_draft"]:
            limits.append("vague openers remain in the draft and must be removed or sourced")
    if status == "success" and (not groups or not contribs):
        status = "partial"
        limits.append("structural draft is incomplete pending Agent revision")

    uncertainty = []
    manual = []
    for cl in claims:
        if cl["confidence"] in {"inferred", "author_judgment", "unsupported"}:
            item = {"item": cl["claim"], "confidence": cl["confidence"], "note": cl.get("note") or ""}
            uncertainty.append(item)
            manual.append(item)
    for g in gaps:
        if g.get("needs_review"):
            manual.append({"item": g["id"], "note": g.get("this_work_fill") or ""})

    sources_out = []
    for c in cards:
        sources_out.append(
            {
                "id": c["id"],
                "label": c.get("label"),
                "title": c.get("title"),
                "authors": c.get("authors"),
                "year": c.get("year"),
                "venue": c.get("venue"),
                "origin": c.get("origin"),
                "role": c.get("role"),
            }
        )

    change_records = [
        {"action": "prepare_and_extract", "at": now_iso(), "note": "copied inputs and extracted text/bibliography without modifying /input"},
        {"action": "inventory_and_group", "at": now_iso(), "note": f"built {len(cards)} source cards and {len(groups)} related-work groups from provided materials only"},
        {"action": "draft_manuscript", "at": now_iso(), "note": "wrote a four-part draft; Agent must verify wording against original files"},
    ]

    write_text(output_dir / "manuscript.md", manuscript)
    write_json(output_dir / "claim_citation_map.json", claims)
    write_json(output_dir / "related_work_groups.json", groups)
    write_json(output_dir / "gap_derivation.json", gaps)
    write_json(output_dir / "contribution_alignment.json", contribs)
    write_text(output_dir / "source_log.md", render_source_log(cards, bib_index))
    write_text(output_dir / "change_log.md", "# 修改与来源记录\n\n" + "\n".join(f"- {r['at']}: {r['action']} — {r['note']}" for r in change_records) + "\n")
    write_text(output_dir / "review_flags.md", render_flags(warnings, claims, gaps, prior, this_cards))

    outputs = {
        "manuscript": "manuscript.md",
        "claim_citation_map": "claim_citation_map.json",
        "related_work_groups": "related_work_groups.json",
        "gap_derivation": "gap_derivation.json",
        "contribution_alignment": "contribution_alignment.json",
        "source_log": "source_log.md",
        "change_log": "change_log.md",
        "review_flags": "review_flags.md",
    }
    draft = {
        "case_id": case_id,
        "status": status,
        "outputs": outputs,
        "sources": sources_out,
        "uncertainty": uncertainty,
        "change_records": change_records,
        "manual_review": manual,
        "gaps": gaps,
        "errors": [e for e in warnings if "fail" in e.lower() or "missing" in e.lower() or "缺失" in e],
        "self_check": check,
        "limits": "; ".join(limits),
        "manuscript_markdown": manuscript,
    }
    write_json(work_dir / "draft_result.json", draft)
    write_json(work_dir / "source_cards.json", cards)
    print(f"wrote draft under {output_dir} status={status} sources={len(cards)} claims={len(claims)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
