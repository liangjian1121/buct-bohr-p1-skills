#!/usr/bin/env python3
"""Draft claim–source matches from a manuscript and a provided library only.

The script never invents references or DOIs. Candidate scores use author/year/
title/keyword overlap with the given library. The Agent must complete the
source_map; this output is a draft plus review flags.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

from biblib import (  # type: ignore
    entry_year,
    field,
    first_author_key,
    load_library,
    normalize_title,
)
from sync_numbering import CITE_MD, CITE_TEX, NUM_CITE, iter_citations  # type: ignore


STOPWORDS = {
    "the", "a", "an", "of", "and", "or", "in", "on", "for", "to", "with", "by",
    "this", "that", "from", "as", "at", "is", "are", "was", "were", "be", "been",
    "it", "its", "we", "our", "their", "via", "using", "based", "into", "than",
    "的", "了", "在", "与", "和", "或", "及", "等", "其", "这", "那", "被", "对",
    "从", "为", "是", "也", "还", "并", "将", "把", "而", "中", "上", "下", "后",
    "前", "已", "可", "能", "会", "就", "都", "很", "更", "最", "一个", "一种",
    "本文", "本节", "如下", "以上", "图", "表", "所示",
}

CLAIM_CUES = re.compile(
    r"(表明|显示|报道|研究[表明发现]|发现|证明|指出|提出|认为|结果|表明了|"
    r"显著|提高|降低|增加|减少|优于|高于|低于|据说|据报道|高达|高达|"
    r"showed|shown|reported|found|demonstrated|suggest(?:s|ed)?|"
    r"according to|et al\.?|significantly|increased|decreased|improved|"
    r"比表面积|选择性|转化率|产率|活性|稳定性)",
    re.I,
)
DATA_CUES = re.compile(
    r"\d+(?:\.\d+)?\s*%|\d+\s*°C|\d+(?:\.\d+)?\s*(?:kJ|MPa|mA|eV)|"
    r"(?:19|20)\d{2}\s*年|\d+\s*倍"
)
WEAK_TRANSITION = re.compile(
    r"^(下面|本节|本章|首先|其次|最后|总之|综上所述|接下来|引言|致谢|"
    r"in this (?:paper|section|work)|we (?:then|next|first)|finally)[:：,]?",
    re.I,
)
HEADING = re.compile(r"^\s{0,3}#{1,6}\s+\S")
AUTHOR_YEAR = re.compile(
    r"\(([^()]{2,80}?,\s*(?:19|20)\d{2}[a-z]?)\)"
)

CJK_RE = re.compile(r"[\u4e00-\u9fff]")


def split_sentences(text: str) -> list[dict[str, Any]]:
    """Split into sentences while keeping character offsets."""
    # Strip a trailing bibliography so it is not treated as claims.
    cut = re.search(r"\n##+\s*(参考文献|References|Bibliography)\b", text, re.I)
    body = text if not cut else text[: cut.start()]
    # Split on sentence punctuation, keeping the delimiter.
    parts: list[dict[str, Any]] = []
    buf = []
    start = 0
    i = 0
    while i < len(body):
        ch = body[i]
        buf.append(ch)
        end_here = False
        if ch in "。！？；":
            end_here = True
        elif ch in ".!?":
            nxt = body[i + 1] if i + 1 < len(body) else ""
            prev = body[i - 1] if i else ""
            # avoid 1.5 or et al.
            if prev.isdigit() and nxt.isdigit():
                end_here = False
            elif body[max(0, i - 5) : i].lower().endswith("al"):
                end_here = False
            elif nxt and nxt not in " \n\t\"'”’)]}" and not CJK_RE.match(nxt or ""):
                end_here = False
            else:
                end_here = True
        elif ch == "\n":
            # paragraph break
            if "".join(buf).strip():
                end_here = True
        if end_here:
            raw = "".join(buf)
            excerpt = raw.strip()
            if excerpt:
                leading = len(raw) - len(raw.lstrip())
                parts.append({
                    "text": excerpt,
                    "start": start + leading,
                    "end": start + leading + len(excerpt),
                })
            start = i + 1
            buf = []
        i += 1
    if "".join(buf).strip():
        raw = "".join(buf)
        excerpt = raw.strip()
        leading = len(raw) - len(raw.lstrip())
        parts.append({
            "text": excerpt,
            "start": start + leading,
            "end": start + leading + len(excerpt),
        })
    return parts


def tokenize(text: str) -> set[str]:
    s = normalize_title(text)
    toks: set[str] = set()
    for w in s.split():
        if len(w) < 2 or w in STOPWORDS:
            continue
        if CJK_RE.search(w):
            # character 2-grams plus the whole token if short
            chars = CJK_RE.findall(w)
            if len(chars) >= 2:
                for a, b in zip(chars, chars[1:]):
                    toks.add(a + b)
            else:
                toks.add(w)
            # also keep latin bits inside mixed tokens
            for lat in re.findall(r"[a-z0-9]{2,}", w):
                if lat not in STOPWORDS:
                    toks.add(lat)
        else:
            toks.add(w)
    return toks


def cite_spans(text: str, is_tex: bool) -> list[dict[str, Any]]:
    found = []
    if is_tex:
        for m in CITE_TEX.finditer(text):
            keys = [k.strip() for k in m.group(3).split(",") if k.strip()]
            found.append({"start": m.start(), "end": m.end(), "raw": m.group(0), "keys": keys, "kind": "tex"})
        return found
    for m in CITE_MD.finditer(text):
        inner = m.group(1)
        keys = []
        for part in inner.split(";"):
            tok = part.strip().lstrip("@").split(",")[0].strip()
            if tok:
                keys.append(tok)
        found.append({"start": m.start(), "end": m.end(), "raw": m.group(0), "keys": keys, "kind": "citekey"})
    for m in NUM_CITE.finditer(text):
        # skip if this range already sits inside a [@...] match
        if any(c["start"] <= m.start() < c["end"] for c in found):
            continue
        found.append({"start": m.start(), "end": m.end(), "raw": m.group(0), "keys": [], "kind": "numeric", "numbers": m.group(1)})
    for m in AUTHOR_YEAR.finditer(text):
        if any(c["start"] <= m.start() < c["end"] for c in found):
            continue
        found.append({"start": m.start(), "end": m.end(), "raw": m.group(0), "keys": [], "kind": "author-year", "label": m.group(1)})
    found.sort(key=lambda c: c["start"])
    return found


def parse_embedded_bibliography(text: str) -> dict[str, str]:
    """Map [n] -> raw line if a 参考文献 section exists. Does not invent keys."""
    m = re.search(r"\n##+\s*(参考文献|References|Bibliography)\b(.*)$", text, re.S | re.I)
    if not m:
        return {}
    mapping: dict[str, str] = {}
    for line in m.group(2).splitlines():
        lm = re.match(r"\[(\d+)\]\s*(.+)$", line.strip())
        if lm:
            mapping[lm.group(1)] = lm.group(2).strip()
    return mapping


def is_claim_like(text: str, has_cite: bool) -> tuple[bool, list[str]]:
    t = text.strip()
    if not t or HEADING.match(t) or len(re.sub(r"\s+", "", t)) < 8:
        return False, ["too_short_or_heading"]
    if WEAK_TRANSITION.match(t) and len(t) < 30 and not has_cite and not DATA_CUES.search(t):
        return False, ["transition"]
    reasons = []
    if has_cite:
        reasons.append("has_citation")
    if CLAIM_CUES.search(t):
        reasons.append("claim_cue")
    if DATA_CUES.search(t):
        reasons.append("data_cue")
    # specific attributions / findings often end with a period and a concrete NP
    if re.search(r"(催化剂|材料|方法|模型|算法|实验|样品).{0,20}(性能|效果|结果)", t):
        reasons.append("result_pattern")
    if reasons:
        return True, reasons
    return False, ["no_claim_cue"]


def entry_tokens(entry: dict[str, Any]) -> set[str]:
    blob = " ".join([
        field(entry, "title"),
        field(entry, "author"),
        field(entry, "journal", "booktitle"),
        field(entry, "keywords"),
        field(entry, "abstract", "note"),
        field(entry, "year"),
        entry.get("id") or "",
    ])
    return tokenize(blob)


def author_tokens(entry: dict[str, Any]) -> set[str]:
    authors = field(entry, "author")
    toks = set()
    fa = first_author_key(authors)
    if fa:
        toks.add(fa.lower())
    for part in re.split(r"\s+and\s+|[;；、]", authors, flags=re.I):
        part = part.strip()
        if not part:
            continue
        if CJK_RE.search(part):
            toks.add(re.sub(r"\s+", "", part))
        else:
            if "," in part:
                toks.add(part.split(",", 1)[0].strip().lower())
            else:
                bits = part.split()
                if bits:
                    toks.add(bits[-1].lower())
    return {t for t in toks if t}


def score_entry(sentence: str, entry: dict[str, Any]) -> dict[str, Any]:
    sent_toks = tokenize(sentence)
    title_toks = tokenize(field(entry, "title"))
    lib_toks = entry_tokens(entry)
    title_overlap = sent_toks & title_toks
    all_overlap = sent_toks & lib_toks
    signals: list[str] = []
    score = 0.0
    if title_overlap:
        denom = max(3, min(len(title_toks), 12))
        s = min(0.7, 0.15 * len(title_overlap) + 0.3 * (len(title_overlap) / denom))
        score += s
        signals.append("title_overlap:" + ",".join(sorted(title_overlap)[:8]))
    elif all_overlap:
        score += min(0.25, 0.05 * len(all_overlap))
        signals.append("keyword_overlap:" + ",".join(sorted(all_overlap)[:8]))
    year = entry_year(entry)
    if year and re.search(rf"\b{year}\b|{year}年", sentence):
        score += 0.2
        signals.append(f"year:{year}")
    au = author_tokens(entry)
    sent_low = sentence.lower()
    hit_au = [a for a in au if a and a.lower() in sent_low]
    if hit_au:
        score += 0.25
        signals.append("author:" + ",".join(hit_au[:4]))
    # citekey mentioned explicitly
    cid = entry.get("id") or ""
    aliases = entry.get("aliases") or [cid]
    if any(re.search(rf"[@{{,;]\s*{re.escape(a)}\b", sentence) or a in sentence for a in aliases if a):
        score += 0.4
        signals.append("citekey_mentioned")
    score = min(1.0, score)
    return {"id": cid, "score": round(score, 3), "signals": signals}


def map_numeric_to_candidates(
    numbers_blob: str,
    bibliography: dict[str, str],
    entries: list[dict[str, Any]],
) -> list[str]:
    """Best-effort only when the manuscript already has a numbered reference list."""
    ids = []
    nums = re.findall(r"\d+", numbers_blob)
    for n in nums:
        line = bibliography.get(n)
        if not line:
            continue
        best = None
        best_score = 0.0
        for e in entries:
            sc = score_entry(line, e)
            if sc["score"] > best_score:
                best_score = sc["score"]
                best = e["id"]
        if best and best_score >= 0.35:
            ids.append(best)
    return ids


def build_source_map(text: str, entries: list[dict[str, Any]], is_tex: bool) -> dict[str, Any]:
    sentences = split_sentences(text)
    cites = cite_spans(text, is_tex)
    bib_map = parse_embedded_bibliography(text)
    claims = []
    flags = []
    for idx, sent in enumerate(sentences):
        s, e0 = sent["start"], sent["end"]
        here = [c for c in cites if c["start"] >= s and c["end"] <= e0 + 1]
        # also include cites immediately after the sentence punctuation
        here += [c for c in cites if c not in here and abs(c["start"] - e0) <= 2]
        excerpt = sent["text"]
        claimish, reasons = is_claim_like(excerpt, bool(here))
        existing = []
        existing_keys: list[str] = []
        for c in here:
            item = {"raw": c["raw"], "kind": c["kind"], "keys": list(c.get("keys") or [])}
            if c["kind"] == "numeric" and bib_map:
                mapped = map_numeric_to_candidates(c.get("numbers") or "", bib_map, entries)
                item["mapped_from_bibliography"] = mapped
                item["keys"] = mapped
            existing.append(item)
            existing_keys.extend(item["keys"])
        scored = [score_entry(excerpt, ent) for ent in entries]
        scored.sort(key=lambda x: (-x["score"], x["id"]))
        candidates = [c for c in scored if c["score"] >= 0.2][:5]
        suggested = [c["id"] for c in candidates if c["score"] >= 0.45]
        # never invent: suggestions must be library ids (canonical)
        lib_ids = {ent["id"] for ent in entries}
        alias_to_id = {}
        for ent in entries:
            alias_to_id[ent["id"]] = ent["id"]
            for a in ent.get("aliases") or []:
                alias_to_id[a] = ent["id"]
        suggested = [k for k in suggested if k in lib_ids]
        # resolve aliases such as preprint keys to the canonical id
        resolved_existing = []
        unresolved = []
        for k in existing_keys:
            if k in alias_to_id:
                resolved_existing.append(alias_to_id[k])
            elif k:
                unresolved.append(k)
        existing_keys = resolved_existing
        poor = []
        for k in unresolved:
            poor.append({"key": k, "reason": "not_in_library"})
        for k in existing_keys:
            sc = next((c for c in scored if c["id"] == k), None)
            if sc and sc["score"] < 0.2 and "citekey_mentioned" not in (sc.get("signals") or []):
                poor.append({"key": k, "reason": "low_overlap_with_claim", "score": sc["score"]})
        if not claimish and not here:
            continue
        if existing_keys and not poor:
            status = "existing_ok"
        elif existing_keys and poor:
            status = "existing_poor"
        elif claimish and suggested:
            status = "unsourced_with_candidates"
        elif claimish:
            status = "unsourced_no_candidate"
        else:
            status = "has_marker_only"
        confidence = "low"
        top = candidates[0]["score"] if candidates else 0.0
        if status == "existing_ok" and top >= 0.45:
            confidence = "high"
        elif status in {"existing_ok", "unsourced_with_candidates"} and top >= 0.3:
            confidence = "medium"
        rec = {
            "claim_id": f"c{idx + 1}",
            "excerpt": excerpt,
            "location": {"char_start": s, "char_end": e0, "sentence_index": idx},
            "is_claim_like": claimish,
            "claim_signals": reasons,
            "existing_cites": existing,
            "candidates": candidates,
            "suggested_keys": suggested,
            "match_status": status,
            "confidence": confidence,
            "agent_must_confirm": True,
            "rationale": (
                "候选仅来自当前文献库的作者/年份/题名/关键词重叠；"
                "脚本不插入引用、不编造条目。须由 Agent 判定论断是否真的匹配。"
            ),
        }
        claims.append(rec)
        if status == "unsourced_no_candidate":
            flags.append({
                "claim_id": rec["claim_id"],
                "severity": "review",
                "code": "unsourced_claim",
                "message": f"论断可能需要来源，但文献库中没有足够重叠的条目，不得编造。摘录：{excerpt}",
            })
        elif status == "unsourced_with_candidates":
            flags.append({
                "claim_id": rec["claim_id"],
                "severity": "review",
                "code": "unsourced_with_candidates",
                "message": f"未引用论断有库内候选 {suggested}，须由 Agent 确认是否真的匹配后再决定是否引用。摘录：{excerpt}",
            })
        elif status == "existing_poor":
            flags.append({
                "claim_id": rec["claim_id"],
                "severity": "review",
                "code": "poor_match",
                "message": f"已有引用与论断重叠偏低或键不在文献库中：{poor}。摘录：{excerpt}",
            })
        for c in existing:
            if c["kind"] == "numeric" and not c.get("keys"):
                flags.append({
                    "claim_id": rec["claim_id"],
                    "severity": "action",
                    "code": "numeric_cite_needs_citekey",
                    "message": f"数字引用 {c['raw']} 无法在不猜测的情况下对应到文献库；请先改写成 [@citekey] 再同步编号。",
                })
    return {
        "schema": "citation-claim-source-map-draft-v1",
        "note": (
            "这是脚本生成的草稿，必须由 Agent 完成判断后写入正式 source_map。"
            "禁止编造文献条目或 DOI。示例输出不得当作正式案例答案。"
        ),
        "library_ids": [e["id"] for e in entries],
        "claim_count": len(claims),
        "claims": claims,
        "review_flags": flags,
    }


def flags_to_markdown(draft: dict[str, Any]) -> str:
    lines = [
        "# 人工确认与材料缺口（草稿）",
        "",
        "本文件由 `match_claims.py` 生成，需 Agent 核对后保留或改写。不得编造文献。",
        "",
    ]
    flags = draft.get("review_flags") or []
    if not flags:
        lines.append("脚本未发现必须标记的缺口；Agent 仍须检查论断与文献是否真正匹配。")
        return "\n".join(lines) + "\n"
    for f in flags:
        lines.append(f"- [{f.get('severity')}] `{f.get('code')}` ({f.get('claim_id')}): {f.get('message')}")
    lines.append("")
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="Draft claim–source matches from a library; never invent refs.")
    parser.add_argument("--manuscript", required=True)
    parser.add_argument("--library", required=True, help="Deduped library (.bib or other supported format)")
    parser.add_argument("--out-dir", required=True)
    args = parser.parse_args()

    ms_path = Path(args.manuscript)
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    if not ms_path.is_file():
        print(f"manuscript not found: {ms_path}", file=sys.stderr)
        return 1
    text = ms_path.read_text(encoding="utf-8")
    is_tex = ms_path.suffix.lower() == ".tex"
    entries = load_library(Path(args.library))
    draft = build_source_map(text, entries, is_tex)
    map_path = out_dir / "source_map.draft.json"
    flags_path = out_dir / "review_flags.draft.md"
    map_path.write_text(json.dumps(draft, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    flags_path.write_text(flags_to_markdown(draft), encoding="utf-8")
    print(f"claims={draft['claim_count']} flags={len(draft['review_flags'])} map={map_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
