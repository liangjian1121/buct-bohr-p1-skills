#!/usr/bin/env python3
"""Build a paper card, section notes, knowledge points, conditions and optional QA.

Every claim is tied to a source anchor. Missing or uncertain evidence is marked
and is never written as a fact. This script is a mechanical first pass; the
agent must verify wording against the actual paper.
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
    extract_numbers,
    load_json,
    normalize_space,
    normalize_unit,
    split_sentences,
    write_json,
    write_text,
)
from layout_text import CAPTION_RE  # noqa: E402

FIELD_SECTIONS = {
    "research_question": {"introduction", "abstract", "title"},
    "data": {"data", "methods", "abstract"},
    "methods": {"methods", "data", "abstract", "results_discussion"},
    "main_findings": {"results", "discussion", "abstract", "conclusion", "results_discussion", "discussion_conclusion"},
    "limitations": {"limitation", "discussion", "conclusion", "results_discussion", "discussion_conclusion"},
    "conclusions": {"conclusion", "discussion", "abstract", "discussion_conclusion", "results_discussion"},
}
CORE_FIELDS = (
    "research_question",
    "data",
    "methods",
    "main_findings",
    "conclusions",
    "limitations",
)
SKIP_TYPES = {"references", "acknowledgements", "supplementary", "keywords", "conflict"}

CUES: dict[str, list[re.Pattern]] = {
    "research_question": [
        re.compile(r"(?:this (?:study|paper|work|article) (?:aims|sought|seeks|investigates|examines|explores|focuses|reports))", re.I),
        re.compile(r"(?:the (?:aim|goal|purpose|objective)s? of (?:this|the present))", re.I),
        re.compile(r"(?:we (?:aim|propose|investigate|examine|study|report|develop))", re.I),
        re.compile(r"(?:research question|to (?:address|answer) whether)", re.I),
        re.compile(r"(?:本文|本研究|本工作|本试验)(?:旨在|试图|研究|探讨|提出|考察|关注|报道)"),
        re.compile(r"(?:研究问题|目的是|为了(?:解决|考察|验证))"),
    ],
    "data": [
        re.compile(r"(?:dataset|data (?:were|was) collected|cohort|sample size|n\s*=\s*\d+|participants|subjects)", re.I),
        re.compile(r"(?:materials?(?: used)?|chemicals were|purchased from)", re.I),
        re.compile(r"(?:数据(?:集|来自|采集)|样本(?:量|来自)|受试者|材料(?:为|来自)|收集了)"),
    ],
    "methods": [
        re.compile(r"(?:we (?:used|performed|synthesized|prepared|trained|measured|conducted|applied|assembled))", re.I),
        re.compile(r"(?:was (?:performed|carried out|measured|synthesized|assembled)(?: at| under)?)", re.I),
        re.compile(r"(?:\d+\s*(?:°C|K|h|hours|min|rpm|MPa|kV)|under (?:an? )?(?:argon|nitrogen|ambient))", re.I),
        re.compile(r"(?:采用|使用了|在.{0,12}条件下|实验(?:方法|步骤)|制备了|测量了|合成了|组装了)"),
    ],
    "main_findings": [
        re.compile(r"(?:we (?:found|observed|show|showed|demonstrate|demonstrated|achieved))", re.I),
        re.compile(r"(?:significantly (?:increased|decreased|improved|reduced)|higher than|lower than)", re.I),
        re.compile(r"\d+(?:\.\d+)?\s*(?:%|wt%|mAh(?:\s*g(?:-1|⁻¹|−1))?|kJ|eV|ppm|MPa)"),
        re.compile(r"(?:结果(?:表明|显示|发现)|显著(?:提高|降低|改善|增加|减少)|达到了|观察到)"),
    ],
    "limitations": [
        re.compile(r"(?:limitation|limited by|future work|not (?:been )?(?:investigated|reported|examined|studied|tested)|only tested|small sample)", re.I),
        re.compile(r"(?:caution|should be interpreted|cannot be generalized|should not be generalized|only .+ (?:are|were) reported)", re.I),
        re.compile(r"(?:局限|不足|有待|未(?:能)?考察|仅在|难以推广|样本量(?:较小|有限)|未来(?:工作|研究)|不可推广)"),
    ],
    "conclusions": [
        re.compile(r"(?:in conclusion|we conclude|these results (?:indicate|suggest|demonstrate))", re.I),
        re.compile(r"(?:taken together|overall,)", re.I),
        re.compile(r"(?:综上|综上所述|结论(?:是|表明)|本文(?:表明|证实)|可以得出)"),
    ],
}

SCOPE_HINT = re.compile(
    r"(?i)limitation|limited by|future work|not (?:been )?(?:investigated|reported|examined|studied|tested)|"
    r"only (?:tested|performed|reported|examined)|small sample|cannot be generalized|should not be generalized|"
    r"should be interpreted|only .{0,40} results are reported|"
    r"局限|不足|有待|未(?:能)?考察|仅在|难以推广|样本量(?:较小|有限)|未来(?:工作|研究)|不可推广"
)
DATA_HINT = re.compile(
    r"(?i)dataset|data (?:were|was) collected|purchased from|sample size|n\s*=\s*\d+|cohort|participants|"
    r"materials?(?: used)?|数据(?:集|来自|采集)|样本(?:量|来自)|材料(?:为|来自)|收集了|受试者"
)
CONDITION_SPECS: list[tuple[str, re.Pattern]] = [
    ("temperature", re.compile(r"(?i)(-?\d+(?:\.\d+)?)\s*°\s*C|\b(-?\d+(?:\.\d+)?)\s*K\b")),
    ("concentration", re.compile(r"(?i)\b(\d+(?:\.\d+)?)\s*(mM|μM|uM|nM|wt%|vol%|M)\b")),
    ("sample_size", re.compile(r"(?i)\bn\s*=\s*(\d+)\b|(?:sample size(?: of)?\s*)(\d+)|样本量[为是:]?\s*(\d+)|(\d+)\s*(?:independent )?(?:cells|replicates|participants|subjects|patients)\b")),
    ("duration", re.compile(r"(?i)\b(\d+(?:\.\d+)?)\s*(?:hours|hour|h|minutes|min|seconds|days|weeks|cycles)\b|(\d+)\s*(?:次循环|小时|分钟|天|周)")),
    ("rate_or_current", re.compile(r"(?i)(\d+(?:\.\d+)?)\s*(?:A\s*g-1|A\s*g⁻¹|A\s*g−1|mA(?:\s*cm(?:-2|⁻²))?|mV\s*s-1)")),
    ("apparatus", re.compile(r"(?i)\b(CR2032|coin cells?|pouch cells?|glove ?box|three-electrode|NMR|SEM|TEM|XRD|XPS|HPLC)\b|(纽扣电池|软包电池|手套箱)")),
    ("atmosphere", re.compile(r"(?i)under (?:an? )?(argon|nitrogen|ambient air|ambient|vacuum|air)|(?:惰性气氛|氮气|氩气|空气中)")),
]

ABBR = re.compile(r"\b([A-Z][A-Za-z0-9/+-]{1,10})\s*\(([^)]{3,80})\)")
CN_ABBR = re.compile(r"([一-鿿]{2,20})\s*[（(]([A-Z][A-Za-z0-9/+-]{1,12})[)）]")
TOKEN = re.compile(r"[A-Za-z][A-Za-z0-9/+-]*|\d+(?:\.\d+)?|[一-鿿]+")
STOPWORDS = {
    "the", "a", "an", "of", "for", "to", "in", "on", "at", "by", "and", "or", "as",
    "is", "are", "was", "were", "be", "been", "being", "do", "does", "did", "done",
    "what", "which", "who", "whom", "how", "many", "much", "after", "before",
    "with", "without", "from", "into", "than", "then", "that", "this", "these",
    "those", "it", "its", "their", "paper", "study", "article", "please",
    "report", "reports", "reported", "result", "results", "using", "used",
    "是否", "请问", "请", "根据", "原文", "论文", "本文", "报告", "结果", "什么", "多少",
}

NOT_REPORTED = re.compile(
    r"(?:not (?:been )?(?:investigated|reported|examined|studied|tested|measured)|"
    r"were not (?:investigated|reported|examined|studied)|"
    r"is not reported|no .{0,20}(?:was|were) reported|"
    r"未(?:能)?(?:考察|报告|研究|测试|涉及)|未报道|没有报告)",
    re.I,
)
COMPARE_RE = re.compile(
    r"compared with|relative to|versus|\bvs\.?|from\s+\d|\bto\s+\d|"
    r"with(?:out)? the additive|respectively|increased\s+from|decreased\s+from|"
    r"提高|降低|从\s*\d|升至|降至|相比|对照",
    re.I,
)
FROM_TO_RE = re.compile(
    r"(?i)(?:from\s+\d+(?:\.\d+)?\s*(?:\S+)?\s+to\s+\d+)|(?:increased|decreased|raised|reduced)\s+from|"
    r"(?:从\s*\d.{0,20}(?:到|至|升至|降至)\s*\d)"
)
RESULT_METRIC = re.compile(
    r"(?i)capacity|efficiency|accuracy|yield|purity|rmse|mae|auc|f1|precision|recall|"
    r"比容量|库仑效率|效率|准确率|产率|纯度"
)
REPORT_QUESTION = re.compile(
    r"(?i)does (?:the )?(?:paper|study|article) report|is .{0,40} reported|are .{0,40} reported|"
    r"是否(?:报告|报道|给出|考察)|有没有|有无.{0,20}(?:结果|数据|报告)"
)


def make_anchor(file: str, page: Any, section_id: str, para_id: str, extra: str = "", sentence: str = "") -> dict[str, Any]:
    bits = []
    if extra:
        bits.append(extra)
    fig = table = formula = scheme = ""
    if sentence:
        for m in CAPTION_RE.finditer(sentence):
            token = m.group(0)
            ident = str(m.group("id") or "")
            if re.match(r"(?i)(figure|fig\.?|图)", token):
                fig = ident
                bits.append(f"fig={ident}")
            elif re.match(r"(?i)(table|表)", token):
                table = ident
                bits.append(f"table={ident}")
            elif re.match(r"(?i)(scheme|方案)", token):
                scheme = ident
                bits.append(f"scheme={ident}")
            elif re.match(r"(?i)(equation|eq\.?|公式)", token):
                formula = ident
                bits.append(f"formula={ident}")
    # Dedup bits while keeping order
    seen = set()
    uniq = []
    for b in bits:
        if b not in seen:
            seen.add(b)
            uniq.append(b)
    loc = f"page={page}&section={section_id}&para={para_id}"
    if uniq:
        loc += "&" + "&".join(uniq)
    return {
        "file": file or "",
        "page": page,
        "section_id": section_id,
        "para_id": para_id,
        "fig": fig,
        "table": table,
        "scheme": scheme,
        "formula": formula,
        "locator": f"source:{Path(file).name}#{loc}" if file else f"#{loc}",
    }


def field_blank(name: str) -> dict[str, Any]:
    return {
        "field": name,
        "value": "",
        "confidence": "missing",
        "anchors": [],
        "evidence_spans": [],
        "note": "原文未报告或本轮未能定位，不能写成事实。",
    }


def section_score(typ: str, field: str) -> int:
    prefer = FIELD_SECTIONS.get(field) or set()
    if typ in SKIP_TYPES:
        return 0
    if typ in prefer:
        return 3
    if typ == "references":
        return 0
    return 1


def harvest_field(field: str, sections: list[dict[str, Any]], source_file: str) -> dict[str, Any]:
    cues = CUES[field]
    hits: list[dict[str, Any]] = []
    for sec in sections:
        typ = sec.get("normalized_type") or "other"
        base = section_score(typ, field)
        if base <= 0:
            continue
        for para in sec.get("paragraphs") or []:
            text = para.get("text") or ""
            for sent in split_sentences(text):
                score = base
                if any(c.search(sent) for c in cues):
                    score += 5
                elif field == "methods" and any(p.search(sent) for _, p in CONDITION_SPECS):
                    score += 3
                elif field == "data" and DATA_HINT.search(sent):
                    score += 3
                elif field == "limitations" and SCOPE_HINT.search(sent):
                    score += 4
                elif field == "main_findings" and RESULT_METRIC.search(sent) and extract_numbers(sent) and typ in {
                    "results", "abstract", "discussion", "results_discussion", "conclusion"
                }:
                    score += 3
                else:
                    continue
                hits.append({
                    "score": score,
                    "sentence": sent,
                    "anchor": make_anchor(source_file, para.get("page"), sec.get("section_id") or "", para.get("para_id") or "", sentence=sent),
                    "section_id": sec.get("section_id"),
                    "section_title": sec.get("title"),
                    "order": len(hits),
                })
    hits.sort(key=lambda h: (-h["score"], h["order"]))
    uniq = []
    seen = set()
    for h in hits:
        key = h["sentence"]
        if key in seen:
            continue
        seen.add(key)
        uniq.append(h)
        if len(uniq) >= 8:
            break
    if not uniq:
        return field_blank(field)
    chosen = uniq[:4]
    value = " ".join(h["sentence"] for h in chosen)
    return {
        "field": field,
        "value": value,
        "confidence": "supported",
        "anchors": [h["anchor"] for h in uniq],
        "evidence_spans": [
            {"text": h["sentence"], "anchor": h["anchor"], "section_title": h["section_title"]}
            for h in uniq
        ],
        "note": "机械抽取，须对照原文核对措辞、数字、变量与方法条件。",
    }


def title_and_authors(sections: list[dict[str, Any]], source_file: str) -> tuple[dict[str, Any], dict[str, Any]]:
    title = field_blank("title")
    authors = field_blank("authors")
    front = next((s for s in sections if s.get("normalized_type") == "title"), sections[0] if sections else None)
    if not front:
        return title, authors
    paras = front.get("paragraphs") or []
    if paras:
        t = paras[0]
        title = {
            "field": "title",
            "value": t.get("text") or "",
            "confidence": "supported" if t.get("text") else "missing",
            "anchors": [make_anchor(source_file, t.get("page"), front.get("section_id") or "S0", t.get("para_id") or "", sentence=t.get("text") or "")],
            "evidence_spans": [{"text": t.get("text") or "", "anchor": make_anchor(source_file, t.get("page"), front.get("section_id") or "S0", t.get("para_id") or "", sentence=t.get("text") or "")}],
            "note": "取文首段落作为题名候选，须人工确认。",
        }
        author_lines = []
        for para in paras[1:4]:
            txt = para.get("text") or ""
            if re.search(r"(university|institute|department|学院|大学|研究院|实验室|et al|,)", txt, re.I) or (
                2 <= len(re.findall(r"[A-Z][a-z]+", txt)) and len(txt) < 240
            ):
                author_lines.append((txt, para))
        if author_lines:
            authors = {
                "field": "authors",
                "value": " / ".join(t for t, _ in author_lines),
                "confidence": "inferred",
                "anchors": [make_anchor(source_file, p.get("page"), front.get("section_id") or "S0", p.get("para_id") or "", sentence=t) for t, p in author_lines],
                "evidence_spans": [{"text": t, "anchor": make_anchor(source_file, p.get("page"), front.get("section_id") or "S0", p.get("para_id") or "", sentence=t)} for t, p in author_lines],
                "note": "作者/单位行是启发式识别，可能混入通讯信息。",
            }
    return title, authors


def iter_sentences(sections: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows = []
    for sec in sections:
        if sec.get("normalized_type") in SKIP_TYPES:
            continue
        for para in sec.get("paragraphs") or []:
            sents = split_sentences(para.get("text") or "") or ([para.get("text") or ""] if para.get("text") else [])
            for sent in sents:
                rows.append({
                    "section": sec,
                    "para": para,
                    "sentence": sent,
                    "tokens": content_tokens(sent),
                })
    return rows


def extract_conditions(sections: list[dict[str, Any]], source_file: str) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    n = 1
    for row in iter_sentences(sections):
        typ = row["section"].get("normalized_type") or "other"
        if typ in SKIP_TYPES | {"references"}:
            continue
        # Prefer methods / data / abstract, but keep conditions stated in results caveats.
        sent = row["sentence"]
        para = row["para"]
        sec = row["section"]
        for kind, pat in CONDITION_SPECS:
            for m in pat.finditer(sent):
                raw = normalize_space(m.group(0))
                key = (kind, raw.lower())
                if key in seen:
                    continue
                seen.add(key)
                out.append({
                    "id": f"C{n}",
                    "kind": kind,
                    "value": raw,
                    "raw": sent,
                    "section_id": sec.get("section_id"),
                    "section_title": sec.get("title"),
                    "confidence": "supported",
                    "anchors": [make_anchor(source_file, para.get("page"), sec.get("section_id") or "", para.get("para_id") or "", sentence=sent)],
                    "note": "只摘录原文中的条件，须确认它约束的是哪一个实验或结论。",
                })
                n += 1
    return out


def section_note(sec: dict[str, Any], source_file: str, captions: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    typ = sec.get("normalized_type") or "other"
    paras = sec.get("paragraphs") or []
    sents: list[tuple[str, dict[str, Any]]] = []
    for para in paras:
        for sent in split_sentences(para.get("text") or ""):
            if sent:
                sents.append((sent, para))
    selected: list[tuple[str, dict[str, Any]]] = []
    seen: set[str] = set()

    def add(item: tuple[str, dict[str, Any]]) -> None:
        if item[0] in seen or len(selected) >= 6:
            return
        seen.add(item[0])
        selected.append(item)

    for item in sents[:2]:
        add(item)
    for item in sents:
        sent = item[0]
        if any(c.search(sent) for cues in CUES.values() for c in cues) or SCOPE_HINT.search(sent) or NOT_REPORTED.search(sent) or extract_numbers(sent):
            add(item)
        if len(selected) >= 6:
            break
    if sents and sents[-1][0] not in seen:
        add(sents[-1])

    purpose = ""
    if typ in {"introduction", "abstract"}:
        purpose = "交代背景与研究问题" if typ == "introduction" else "概括全文要点"
    elif typ in {"methods", "data"}:
        purpose = "说明方法、材料、数据与使结论成立的实验条件"
    elif typ in {"results", "results_discussion"}:
        purpose = "报告主要发现与数据" if typ == "results" else "同时报告结果并讨论其范围"
    elif typ in {"discussion", "discussion_conclusion"}:
        purpose = "解释结果并讨论限制"
    elif typ == "conclusion":
        purpose = "收束结论及其前提"
    elif typ == "limitation":
        purpose = "集中陈述局限"
    bullets = [s for s, _ in selected]
    anchors = [
        make_anchor(source_file, p.get("page"), sec.get("section_id") or "", p.get("para_id") or "", sentence=s)
        for s, p in selected
    ]
    seq = sec.get("sequence") or {}
    src = sec.get("source") or {}
    unread = []
    for cap in captions or []:
        page = cap.get("page")
        start, end = src.get("page_start"), src.get("page_end")
        if page is None or start is None:
            continue
        try:
            if int(start) <= int(page) <= int(end or start):
                unread.append(cap)
        except (TypeError, ValueError):
            continue
    return {
        "section_id": sec.get("section_id"),
        "title": sec.get("title"),
        "normalized_type": typ,
        "purpose": purpose,
        "bullets": bullets,
        "handoff": {
            "previous": seq.get("previous") or "",
            "next": seq.get("next") or "",
        },
        "source": src,
        "anchors": anchors,
        "unread_captions": unread,
        "empty": not bool((sec.get("text") or "").strip()),
    }


def knowledge_points(sections: list[dict[str, Any]], card: dict[str, Any], conditions: list[dict[str, Any]], source_file: str) -> list[dict[str, Any]]:
    points: list[dict[str, Any]] = []
    seen: set[str] = set()

    def add(pid: str, typ: str, label: str, statement: str, aliases: list[str], anchor: dict[str, Any], confidence: str) -> None:
        key = normalize_space(label).lower()
        if not key or key in seen:
            return
        seen.add(key)
        for a in aliases:
            seen.add(normalize_space(a).lower())
        points.append({
            "id": pid,
            "type": typ,
            "label": label,
            "aliases": aliases,
            "statement": statement,
            "confidence": confidence,
            "anchors": [anchor] if anchor else [],
        })

    n = 1
    for sec in sections:
        if sec.get("normalized_type") in SKIP_TYPES:
            continue
        for para in sec.get("paragraphs") or []:
            text = para.get("text") or ""
            anchor = make_anchor(source_file, para.get("page"), sec.get("section_id") or "", para.get("para_id") or "", sentence=text)
            for m in ABBR.finditer(text):
                add(f"K{n}", "term", m.group(1), m.group(0), [m.group(1), m.group(2)], anchor, "supported")
                n += 1
            for m in CN_ABBR.finditer(text):
                add(f"K{n}", "term", m.group(2), m.group(0), [m.group(1), m.group(2)], anchor, "supported")
                n += 1

    mapping = [
        ("research_question", "question", "研究问题"),
        ("data", "data", "数据或材料"),
        ("methods", "method", "方法条件"),
        ("main_findings", "finding", "主要发现"),
        ("limitations", "limitation", "局限"),
        ("conclusions", "finding", "结论"),
    ]
    fields = {f["field"]: f for f in card.get("fields", [])}
    for key, typ, label in mapping:
        f = fields.get(key)
        if not f or f.get("confidence") == "missing":
            continue
        anchors = f.get("anchors") or []
        add(f"K{n}", typ, label, f.get("value") or "", [label], anchors[0] if anchors else {}, f.get("confidence") or "inferred")
        n += 1

    for cond in conditions:
        anchors = cond.get("anchors") or []
        add(f"K{n}", "condition", f"{cond.get('kind')}:{cond.get('value')}", cond.get("raw") or cond.get("value") or "", [cond.get("value") or ""], anchors[0] if anchors else {}, "supported")
        n += 1
    return points


def tokenize(text: str) -> set[str]:
    toks = set()
    for t in TOKEN.findall(text or ""):
        tl = t.lower().strip("-/")
        if not tl or len(tl) < 2:
            continue
        toks.add(tl)
        if "-" in tl:
            toks.update(p for p in tl.split("-") if len(p) > 1)
    return toks


def content_tokens(text: str) -> set[str]:
    return {t for t in tokenize(text) if t not in STOPWORDS}


def question_phrases(qtext: str) -> list[str]:
    phrases = []
    for m in re.findall(r"[A-Za-z][A-Za-z0-9]+(?:-[A-Za-z0-9]+)+", qtext or ""):
        phrases.append(m.lower())
        phrases.append(m.lower().replace("-", " "))
    for m in re.findall(r"[A-Z]{2,}[A-Za-z0-9/-]*", qtext or ""):
        if len(m) >= 3:
            phrases.append(m.lower())
    for m in re.findall(r"[一-鿿]{2,}", qtext or ""):
        phrases.append(m)
    return list(dict.fromkeys(phrases))


def answer_questions(questions: list[dict[str, Any]], sections: list[dict[str, Any]], source_file: str) -> list[dict[str, Any]]:
    rows = iter_sentences(sections)
    df: dict[str, int] = {}
    for row in rows:
        for t in row["tokens"]:
            df[t] = df.get(t, 0) + 1
    answers = []
    for q in questions:
        qtext = q.get("text") or ""
        qtok = content_tokens(qtext)
        phrases = question_phrases(qtext)
        is_report_q = bool(REPORT_QUESTION.search(qtext))
        rare = sorted((t for t in qtok if df.get(t, 0) <= max(2, len(rows) // 8)), key=lambda t: (df.get(t, 0), -len(t)))
        required = set(rare[:3])
        scored: list[tuple[int, dict[str, Any]]] = []
        for row in rows:
            sent_l = row["sentence"].lower()
            overlap = len(qtok & row["tokens"])
            phrase_hits = sum(1 for p in phrases if p in sent_l)
            score = overlap + 4 * phrase_hits
            if required and (required & row["tokens"] or any(t in sent_l for t in required)):
                score += 5
            if NOT_REPORTED.search(row["sentence"]) and (phrase_hits or (required & row["tokens"]) or any(t in sent_l for t in required)):
                score += 8
            if is_report_q and NOT_REPORTED.search(row["sentence"]) and (phrase_hits or overlap):
                score += 6
            # Numeric questions should prefer sentences that actually contain a number.
            if extract_numbers(qtext) or re.search(r"(?i)how many|what (?:reversible |specific )?capacity|多少", qtext):
                if extract_numbers(row["sentence"]):
                    score += 3
            if score:
                scored.append((score, row))
        scored.sort(key=lambda x: -x[0])
        filtered = []
        for sc, row in scored:
            sent_l = row["sentence"].lower()
            if required and not (required & row["tokens"]) and not any(t in sent_l for t in required) and not any(p in sent_l for p in phrases):
                continue
            filtered.append((sc, row))
        top = [row for sc, row in filtered[:4] if sc >= 2]
        if not top:
            answers.append({
                "id": q.get("id") or "",
                "question": qtext,
                "answer": "",
                "confidence": "missing",
                "status": "insufficient_evidence",
                "anchors": [],
                "evidence_spans": [],
                "note": "未能在原文中定位足够证据，不能编造答案。",
                "origin": q.get("origin") or "",
            })
            continue
        spans = []
        anchors = []
        seen = set()
        for row in top:
            para = row["para"]
            sec = row["section"]
            anc = make_anchor(source_file, para.get("page"), sec.get("section_id") or "", para.get("para_id") or "", sentence=row["sentence"])
            key = (anc.get("locator"), row["sentence"])
            if key in seen:
                continue
            seen.add(key)
            spans.append({"text": row["sentence"], "anchor": anc, "section_title": sec.get("title")})
            anchors.append(anc)
        chosen = spans[0]["text"]
        has_neg = any(NOT_REPORTED.search(s["text"]) for s in spans)
        if has_neg:
            for s in spans:
                if NOT_REPORTED.search(s["text"]):
                    chosen = s["text"]
                    break
            confidence, status, note = "supported", "not_reported", "原文写明该项未考察或未报告，不能补造结果。"
        else:
            confidence, status, note = "inferred", "draft", "检索命中的原文句子，须由 Agent 对照问题核验后再定稿。"
        answers.append({
            "id": q.get("id") or "",
            "question": qtext,
            "answer": chosen,
            "confidence": confidence,
            "status": status,
            "anchors": anchors,
            "evidence_spans": spans,
            "note": note,
            "origin": q.get("origin") or "",
        })
    return answers


def _quantity_label(text: str, start: int) -> str:
    window = text[max(0, start - 48):start]
    m = RESULT_METRIC.search(window)
    if m:
        return m.group(0).lower()
    toks = re.findall(r"[A-Za-z]+|[一-鿿]+", window)
    return " ".join(toks[-3:]).lower() if toks else ""


def detect_conflicts(card: dict[str, Any]) -> list[dict[str, Any]]:
    """Flag unexplained numeric clashes for the same result metric.

    Comparisons like 'from 198 to 287' or 'compared with' in the same sentence
    are not conflicts. Method-like quantities (temperature, concentration)
    are not treated as result conflicts.
    """
    conflicts = []
    mentions: list[dict[str, Any]] = []
    for field in card.get("fields") or []:
        if field.get("field") not in {"main_findings", "conclusions", "research_question", "data"} and field.get("field") != "methods":
            # Still scan findings-like values; skip methods for result conflicts.
            if field.get("field") not in {"main_findings", "conclusions"}:
                # include abstract-like text stored under those fields only
                if field.get("field") not in {"main_findings", "conclusions", "research_question"}:
                    pass
        target_fields = {"main_findings", "conclusions"}
        # Also look at evidence that landed in other fields if it carries a result metric.
        for span in field.get("evidence_spans") or []:
            text = span.get("text") or ""
            if not RESULT_METRIC.search(text) and field.get("field") not in target_fields:
                continue
            if field.get("field") in {"methods", "data"} and field.get("field") not in target_fields:
                continue
            for m in re.finditer(
                r"(\d+(?:\.\d+)?)\s*(%|wt%|mAh(?:\s*(?:g-1|g−1|g⁻¹|/g))?)",
                text,
            ):
                mentions.append({
                    "field": field.get("field"),
                    "value": m.group(1),
                    "unit": normalize_unit(m.group(2) or ""),
                    "label": _quantity_label(text, m.start()),
                    "sentence": text,
                    "compared": bool(COMPARE_RE.search(text) or FROM_TO_RE.search(text)),
                    "anchor": span.get("anchor") or {},
                })
    # Pairwise within the same unit and similar label.
    seen_pairs: set[tuple[str, str, str]] = set()
    for i, a in enumerate(mentions):
        for b in mentions[i + 1:]:
            if a["unit"] != b["unit"] or not a["unit"]:
                continue
            if a["value"] == b["value"]:
                continue
            label_ok = False
            if a["label"] and b["label"] and (a["label"] in b["label"] or b["label"] in a["label"]):
                label_ok = True
            if RESULT_METRIC.search(a["sentence"]) and RESULT_METRIC.search(b["sentence"]):
                # both talk about a result metric with the same unit
                if not a["label"] or not b["label"] or label_ok:
                    label_ok = True if (not a["label"] or not b["label"] or label_ok) else label_ok
            if not label_ok:
                continue
            if a["compared"] or b["compared"]:
                # same-sentence or explicit comparison: do not flag
                # unless the two sentences have no comparison and are still inconsistent — already skipped if either compared.
                continue
            key = tuple(sorted([a["value"], b["value"]])) + (a["unit"],)
            if key in seen_pairs:
                continue
            seen_pairs.add(key)
            conflicts.append({
                "field": a["field"] if a["field"] == b["field"] else f"{a['field']}/{b['field']}",
                "detail": (
                    f"同一指标出现不同数值 {a['value']} 与 {b['value']} {a['unit']}，"
                    f"且未见比较措辞，需对照原文，不能自行抹平。"
                ),
                "confidence": "conflict",
                "anchors": [x for x in (a.get("anchor"), b.get("anchor")) if x],
            })
    return conflicts


def collect_unreported(sections: list[dict[str, Any]], source_file: str) -> list[dict[str, Any]]:
    items = []
    for row in iter_sentences(sections):
        if NOT_REPORTED.search(row["sentence"]):
            sec = row["section"]
            para = row["para"]
            items.append({
                "kind": "unreported",
                "field": "not_reported",
                "confidence": "not_reported",
                "detail": "原文写明未考察或未报告: " + row["sentence"],
                "anchors": [make_anchor(source_file, para.get("page"), sec.get("section_id") or "", para.get("para_id") or "", sentence=row["sentence"])],
            })
    return items


def coverage_map(fields: list[dict[str, Any]]) -> dict[str, str]:
    labels = {
        "research_question": "研究问题",
        "data": "数据",
        "methods": "方法",
        "main_findings": "结果",
        "conclusions": "结论",
        "limitations": "限制",
    }
    by = {f.get("field"): f for f in fields}
    out = {}
    for key, label in labels.items():
        f = by.get(key) or {}
        out[key] = {
            "label": label,
            "confidence": f.get("confidence") or "missing",
            "filled": f.get("confidence") not in {None, "", "missing"} and bool(f.get("value") or f.get("anchors")),
        }
    return out


def render_notes(
    case_id: str,
    card: dict[str, Any],
    section_notes: list[dict[str, Any]],
    points: list[dict[str, Any]],
    qa: list[dict[str, Any]],
    gaps: list[dict[str, Any]],
    warnings: list[str],
    conditions: list[dict[str, Any]],
    coverage: dict[str, Any],
    captions: list[dict[str, Any]],
) -> str:
    def anchors(xs: list[dict[str, Any]]) -> str:
        locs = [a.get("locator") or "" for a in xs if a]
        return "; ".join(locs) if locs else "（无锚点）"

    lines = [
        "# 结构化文献笔记",
        "",
        "> 本文件可继续编辑。关键论断须保留来源锚点。标注为 missing / uncertain / conflict / not_reported 的内容不是既成事实。本笔记由脚本机械起草，须对照原文核验。",
        "",
        "## 元信息",
        f"- case_id: {case_id or '（输入未提供，未编造）'}",
        f"- source_file: {card.get('source_file') or ''}",
        f"- status_hint: {card.get('status_hint') or ''}",
        "",
        "## 要素覆盖（研究问题、数据、方法、结果、结论、限制）",
        "",
    ]
    for key in CORE_FIELDS:
        item = (coverage or {}).get(key) or {}
        mark = "已记录" if item.get("filled") else "缺失（不能写成事实）"
        lines.append(f"- {item.get('label') or key}: {mark}；置信度 {item.get('confidence') or 'missing'}")
    lines += ["", "## 论文卡片", "", "| 字段 | 内容 | 置信度 | 锚点 |", "|------|------|--------|------|"]
    for f in card.get("fields") or []:
        val = (f.get("value") or "").replace("|", "\\|")
        if f.get("confidence") in {"missing", "uncertain", "conflict"} and not val:
            val = f.get("note") or "未报告"
        lines.append(f"| {f.get('field')} | {val} | {f.get('confidence')} | {anchors(f.get('anchors') or [])} |")
    lines += ["", "### 卡片证据摘录", ""]
    for f in card.get("fields") or []:
        if f.get("field") in {"title", "authors"}:
            continue
        spans = f.get("evidence_spans") or []
        if not spans:
            lines.append(f"- {f.get('field')}: （无证据句）{f.get('note') or ''}")
            continue
        for span in spans[:4]:
            lines.append(f"- {f.get('field')}: 「{span.get('text')}」 — { (span.get('anchor') or {}).get('locator') or ''} ")
    lines += ["", "## 方法条件台账", ""]
    if not conditions:
        lines.append("- 本轮未从原文抽出独立的方法条件。若原文有温度、浓度、装置、样本量或气氛，请对照原文补记并保留锚点。")
    else:
        lines += ["| ID | 类型 | 原文取值 | 锚点 |", "|----|------|----------|------|"]
        for cond in conditions:
            lines.append(f"| {cond.get('id')} | {cond.get('kind')} | {(cond.get('value') or '').replace('|', '\\|')} | {anchors(cond.get('anchors') or [])} |")
    lines += ["", "## 章节笔记（按原文顺序）", ""]
    if not section_notes:
        lines.append("未切分出章节。请对照原文补出章节骨架，不要套用通用摘要模板。")
    for note in section_notes:
        lines.append(f"### {note.get('section_id')} {note.get('title')}")
        if note.get("purpose"):
            lines.append(f"- 本节作用: {note['purpose']}")
        hand = note.get("handoff") or {}
        if hand.get("previous") or hand.get("next"):
            lines.append(f"- 章节承接: 上一节「{hand.get('previous') or '（无）'}」→ 本节 → 下一节「{hand.get('next') or '（无）'}」")
        src = note.get("source") or {}
        lines.append(f"- 范围: page {src.get('page_start')}–{src.get('page_end')}; {src.get('para_start')}–{src.get('para_end')}")
        for b in note.get("bullets") or []:
            lines.append(f"- 要点: {b}")
        if not note.get("bullets"):
            lines.append("- 要点: （本节正文为空或未能抽取，列入缺失）")
        unread = note.get("unread_captions") or []
        for cap in unread:
            lines.append(
                f"- 未读出的{cap.get('kind') or '图表'} {cap.get('id') or ''}: 原文提及「{cap.get('text')}」，内容未必已解析，不能编造其中的数值。"
            )
        lines.append(f"- 锚点: {anchors(note.get('anchors') or [])}")
        lines.append("")
    lines += ["## 知识点清单", "", "| ID | 类型 | 名称 | 陈述 | 别名 | 置信度 | 锚点 |", "|----|------|------|------|------|--------|------|"]
    if not points:
        lines.append("|  |  |  | 未抽出独立知识点 |  | missing |  |")
    for p in points:
        stmt = (p.get("statement") or "").replace("|", "\\|")
        alias = ", ".join(p.get("aliases") or [])
        lines.append(f"| {p.get('id')} | {p.get('type')} | {p.get('label')} | {stmt} | {alias} | {p.get('confidence')} | {anchors(p.get('anchors') or [])} |")
    lines += ["", "## 任务问答", ""]
    if not qa:
        lines.append("本案未解析到独立问题。若 task.md 或 case.json 后续出现提问，应在此补写带锚点的回答。")
    for item in qa:
        lines.append(f"### {item.get('id') or 'Q'}")
        lines.append(f"- 问题: {item.get('question')}")
        if item.get("confidence") in {"missing", "uncertain"} or item.get("status") == "insufficient_evidence":
            lines.append(f"- 回答: （证据不足，不编造）{item.get('note') or ''}")
        else:
            lines.append(f"- 回答: {item.get('answer')}")
        lines.append(f"- 置信度: {item.get('confidence')}; 状态: {item.get('status')}")
        lines.append(f"- 锚点: {anchors(item.get('anchors') or [])}")
        lines.append("")
    lines += ["## 未读出的图、表与公式", ""]
    if not captions:
        lines.append("- 本轮未定位到图、表或公式提及。若原文有图而未被抽出，请在人工复核时补记“存在但未读出”。")
    for cap in captions:
        lines.append(
            f"- {cap.get('kind')} {cap.get('id') or ''}（第 {cap.get('page')} 页，{cap.get('para_id') or ''}）: 「{cap.get('text')}」。{cap.get('note') or ''}"
        )
    lines += ["", "## 不确定、缺失与冲突", ""]
    if not gaps:
        lines.append("- 本轮未记录额外缺口。仍须人工抽查数字、条件与锚点。")
    for g in gaps:
        lines.append(f"- [{g.get('confidence') or g.get('kind') or 'gap'}] {g.get('detail') or g}")
    if warnings:
        lines += ["", "## 解析警告", ""]
        for w in warnings:
            lines.append(f"- {w}")
    lines += [
        "",
        "## 人工复核",
        "",
        "- 核对章节标题是否与原文一致，而不是套用 IMRaD 模板。",
        "- 核对卡片中的数字、单位、变量、样本量与方法条件，并确认锚点指向真正对应的段落。",
        "- 确认研究问题、数据、方法、结果、结论、限制均已覆盖，或已显式标为缺失。",
        "- 对 missing / uncertain / conflict / not_reported 项，仅在找回原文证据后改写。",
        "- 编辑后请保留锚点，并重新运行 `scripts/verify_notes.py` 与 `scripts/write_result.py`。",
        "",
    ]
    return "\n".join(lines)


def build(summary: dict[str, Any], document_bundle: dict[str, Any], sections_obj: dict[str, Any]) -> dict[str, Any]:
    case_id = summary.get("case_id") or ""
    source_file = sections_obj.get("source_file") or document_bundle.get("primary") or ""
    sections = sections_obj.get("sections") or []
    warnings = list(sections_obj.get("warnings") or [])
    captions: list[dict[str, Any]] = list(document_bundle.get("captions") or [])
    for doc in document_bundle.get("documents") or []:
        warnings.extend(doc.get("warnings") or [])
        warnings.extend(doc.get("errors") or [])
        flags = doc.get("flags") or {}
        for key in ("encrypted", "likely_scan", "likely_two_column", "column_reordered", "permission_limited", "very_long", "empty"):
            if flags.get(key):
                warnings.append(f"{Path(doc.get('path') or '').name}: flag {key}=true")
        if doc.get("path") == source_file or (not captions and doc.get("captions")):
            if doc.get("captions"):
                captions = list(doc.get("captions") or [])

    title, authors = title_and_authors(sections, source_file)
    fields = [title, authors]
    for name in CORE_FIELDS:
        fields.append(harvest_field(name, sections, source_file))
    card = {
        "source_file": source_file,
        "fields": fields,
        "status_hint": "",
    }
    conditions = extract_conditions(sections, source_file)
    card["conditions"] = conditions
    conflicts = detect_conflicts(card)
    section_notes = [section_note(s, source_file, captions) for s in sections if s.get("normalized_type") not in {"references"}]
    points = knowledge_points(sections, card, conditions, source_file)
    questions = summary.get("questions") or []
    qa = answer_questions(questions, sections, source_file)
    unreported = collect_unreported(sections, source_file)
    coverage = coverage_map(fields)

    gaps = []
    for f in fields:
        if f.get("confidence") in {"missing", "uncertain", "conflict"}:
            gaps.append({"kind": "field", "field": f.get("field"), "confidence": f.get("confidence"), "detail": f"{f.get('field')}: " + (f.get("note") or "未能从原文落实")})
    for item in qa:
        if item.get("status") == "insufficient_evidence":
            gaps.append({"kind": "question", "field": item.get("id"), "confidence": "missing", "detail": f"问题未找到足够证据: {item.get('question')}"})
    for c in conflicts:
        gaps.append({"kind": "conflict", "field": c.get("field"), "confidence": "conflict", "detail": c.get("detail"), "anchors": c.get("anchors") or []})
        # Mark matching fields, including combined "main_findings/conclusions".
        names = {part.strip() for part in str(c.get("field") or "").split("/") if part.strip()}
        for f in fields:
            if f.get("field") in names:
                f["confidence"] = "conflict"
                f["note"] = c.get("detail")
    for u in unreported:
        gaps.append(u)
    for cap in captions:
        gaps.append({
            "kind": "unread_caption",
            "field": f"{cap.get('kind')}:{cap.get('id')}",
            "confidence": "uncertain",
            "detail": f"{cap.get('kind')} {cap.get('id') or ''} 已定位但内容未必读出，不能编造数值。",
            "anchors": [{"page": cap.get("page"), "para_id": cap.get("para_id")}],
        })

    missing_core = [f["field"] for f in fields if f["field"] in CORE_FIELDS and f.get("confidence") == "missing"]
    has_text = any((s.get("text") or "").strip() for s in sections)
    if not has_text:
        status = "failed"
        limits = "没有可阅读的正文，无法生成可核验笔记。"
    elif missing_core or any((d.get("flags") or {}).get("likely_scan") or (d.get("flags") or {}).get("encrypted") for d in document_bundle.get("documents") or []) or conflicts:
        status = "partial"
        reasons = []
        if missing_core:
            reasons.append("以下核心字段仍缺失: " + ", ".join(missing_core))
        if conflicts:
            reasons.append("存在待核对的数值冲突，未自动抹平")
        if any((d.get("flags") or {}).get("likely_scan") for d in document_bundle.get("documents") or []):
            reasons.append("文本层偏少，可能是扫描件")
        if any((d.get("flags") or {}).get("encrypted") for d in document_bundle.get("documents") or []):
            reasons.append("文档加密或权限受限")
        if any((d.get("flags") or {}).get("likely_two_column") or (d.get("flags") or {}).get("column_reordered") for d in document_bundle.get("documents") or []):
            reasons.append("双栏文本已尝试按左栏后右栏重排，锚点须对照页面复核")
        if any(q.get("status") == "insufficient_evidence" for q in qa):
            reasons.append("部分问题证据不足")
        limits = "；".join(reasons) or "部分字段未落实"
    elif any(q.get("status") == "insufficient_evidence" for q in qa):
        status = "partial"
        limits = "笔记已起草，但至少有一个任务问题未能从原文定位证据。"
    else:
        status = "success"
        limits = ""
        if any((d.get("flags") or {}).get("column_reordered") or (d.get("flags") or {}).get("likely_two_column") for d in document_bundle.get("documents") or []):
            # Still success if fields are filled, but record a limit about anchors.
            limits = "双栏文本已尝试按左栏后右栏重排，锚点须对照页面复核。"
    card["status_hint"] = status
    card["coverage"] = coverage

    sources = []
    if source_file:
        sources.append({"file": source_file, "role": "primary_paper"})
    for f in fields:
        for a in f.get("anchors") or []:
            sources.append(a)

    return {
        "case_id": case_id,
        "status": status,
        "limits": limits,
        "card": card,
        "section_notes": section_notes,
        "knowledge_points": points,
        "conditions": conditions,
        "coverage": coverage,
        "captions": captions,
        "qa": qa,
        "gaps": gaps,
        "warnings": unique_keep(warnings),
        "sources": sources,
        "notes_markdown": render_notes(
            case_id, card, section_notes, points, qa, gaps, unique_keep(warnings), conditions, coverage, captions
        ),
    }


def unique_keep(items: list[str]) -> list[str]:
    out, seen = [], set()
    for x in items:
        x = (x or "").strip()
        if not x or x in seen:
            continue
        seen.add(x)
        out.append(x)
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description="Build structured notes from segmented sections")
    parser.add_argument("--work-dir", default="/app/work")
    parser.add_argument("--output-dir", default="/app/output")
    args = parser.parse_args()
    work_dir = Path(args.work_dir)
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    summary = load_json(work_dir / "case_summary.json", optional=True) or {}
    document = load_json(work_dir / "document.json", optional=True) or {}
    sections = load_json(work_dir / "sections.json", optional=True) or {}
    built = build(summary if isinstance(summary, dict) else {}, document if isinstance(document, dict) else {}, sections if isinstance(sections, dict) else {})

    write_json(output_dir / "paper_card.json", built["card"])
    write_json(output_dir / "section_notes.json", built["section_notes"])
    write_json(output_dir / "knowledge_points.json", built["knowledge_points"])
    write_json(output_dir / "conditions.json", built["conditions"])
    write_json(output_dir / "qa.json", built["qa"])
    write_json(work_dir / "notes_build.json", {k: v for k, v in built.items() if k != "notes_markdown"})
    write_text(output_dir / "notes.md", built["notes_markdown"])
    write_json(output_dir / "gaps.json", built["gaps"])
    print(f"wrote notes to {output_dir} (status_hint={built['status']})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
