#!/usr/bin/env python3
"""Shared helpers for the intro/related-work Skill.

Never invent case_id. Official output_contract fields come only from runtime case.json.
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Any

TZ = timezone(timedelta(hours=8), name="Asia/Shanghai")
STATUS_OK = {"success", "partial", "failed"}

CONTRACT_KEYS = ("output_contract", "expected_outputs", "required_outputs", "outputContract")

CITE_KEY_RE = re.compile(
    r"""\\cite[pt]?\{([^{}]+)\}|\[(\d+(?:\s*[-–,，、]\s*\d+)*)\]|【(\d+(?:\s*[-–,，、]\s*\d+)*)】"""
)
AUTHOR_YEAR_RE = re.compile(
    r"\(([A-Z][A-Za-zÀ-ÿ\-]+(?:\s+(?:and|&)\s+[A-Z][A-Za-zÀ-ÿ\-]+|\s+et al\.)?)"
    r",?\s*((?:19|20)\d{2}[a-z]?)\)"
    r"|([A-Z][A-Za-zÀ-ÿ\-]+(?:\s+(?:and|&)\s+[A-Z][A-Za-zÀ-ÿ\-]+|\s+et al\.)?)\s*\(((?:19|20)\d{2}[a-z]?)\)"
)
ZH_AUTHOR_YEAR_RE = re.compile(
    r"([一-龥]{1,15}(?:等)?)\s*[（(]\s*((?:19|20)\d{2}[a-z]?)\s*[）)]"
)

STOPWORDS = {
    "the", "a", "an", "and", "or", "of", "to", "in", "on", "for", "with", "by",
    "from", "as", "at", "is", "are", "was", "were", "be", "been", "this", "that",
    "these", "those", "we", "our", "their", "its", "into", "via", "using", "used",
    "based", "method", "methods", "approach", "approaches", "paper", "study",
    "studies", "work", "works", "result", "results", "data", "model", "models",
    "the", "以及", "或者", "一个", "一种", "本文", "我们", "他们", "这个", "那个",
    "进行", "通过", "基于", "方法", "研究", "工作", "结果", "数据", "模型", "问题",
    "可以", "不能", "没有", "使用", "采用", "提出", "表明", "显示", "具有", "对于",
}

VAGUE_OPENERS = (
    "近年来受到广泛关注",
    "受到广泛关注",
    "具有重要意义",
    "发挥着重要作用",
    "has attracted widespread attention",
    "has received considerable attention",
    "plays an important role",
    "is of great significance",
    "in recent years, there has been",
    "越来越受到重视",
)

LIMITATION_RE = re.compile(
    r"(however|nevertheless|limitation|drawback|cannot|can't|fails? to|unable to|"
    r"only (?:when|if|for|on|in)|restricted to|does not|do not|remain(?:s|ed)?|"
    r"未|不能|无法|难以|局限|不足|缺陷|只适用于|仅适用于|仍然|尚未|没有解决|忽略了|受限于)",
    re.I,
)
FINDING_RE = re.compile(
    r"(show(?:s|ed|n)? that|demonstrat(?:e|es|ed)|find(?:s|ings)?|report(?:s|ed)?|"
    r"observ(?:e|es|ed)|achiev(?:e|es|ed)|outperform|improv(?:e|es|ed)|"
    r"表明|显示|发现|报告|观察到|优于|提升|达到)",
    re.I,
)
CONTRIB_RE = re.compile(
    r"(we (?:propose|present|introduce|contribute|develop)|our (?:contribution|method|approach|model)|"
    r"this (?:paper|work|study) (?:proposes|presents|introduces|contributes)|"
    r"本文(?:提出|贡献|方法|工作)|我们(?:提出|设计|实现)|贡献(?:如下|包括|为))",
    re.I,
)
THIS_WORK_HINTS = (
    "this_work", "this-work", "thiswork", "manuscript", "our_paper", "our-paper",
    "contribution", "contributions", "methods_and_results", "this_paper",
    "本文", "本稿", "本工作",
)
SOURCE_HINTS = (
    "source", "sources", "prior", "related", "literature", "papers", "refs",
    "reference", "参考文献", "相关工作", "已有工作",
)
BIB_HINTS = ("ref", "bib", "biblio", "references", "citation", "参考文献")

SENTENCE_SPLIT = re.compile(r"(?<=[。！？])|(?<=[.!?])\s+(?=[A-Z\"“‘])")


def now_iso() -> str:
    return datetime.now(TZ).isoformat(timespec="seconds")


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not text.endswith("\n"):
        text += "\n"
    path.write_text(text, encoding="utf-8")


def load_json(path: Path, optional: bool = False) -> Any:
    if not path.is_file():
        if optional:
            return {}
        raise FileNotFoundError(path)
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def extract_contract(case: Any) -> tuple[Any, str]:
    if not isinstance(case, dict):
        return None, ""
    for key in CONTRACT_KEYS:
        if key in case:
            return case[key], key
    return None, ""


def extract_case_id(case: Any, draft: Any = None) -> str:
    """Copy case_id from the runtime case. Never invent one."""
    for obj in (case, draft):
        if not isinstance(obj, dict):
            continue
        for key in ("case_id", "caseId"):
            val = obj.get(key)
            if isinstance(val, str) and val.strip():
                return val.strip()
    if isinstance(case, dict) and "case_id" not in case and "caseId" not in case:
        val = case.get("id")
        if isinstance(val, str) and val.strip() and val.strip().lower() not in {"case", "input"}:
            return val.strip()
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


def unique(seq: list[str]) -> list[str]:
    out, seen = [], set()
    for s in seq:
        s = (s or "").strip().strip("`\"'")
        if not s or s in seen:
            continue
        seen.add(s)
        out.append(s)
    return out


def unique_keep(seq: list[Any]) -> list[Any]:
    out, seen = [], set()
    for item in seq:
        key = json.dumps(item, ensure_ascii=False, sort_keys=True) if not isinstance(item, str) else item
        if key in seen:
            continue
        seen.add(key)
        out.append(item)
    return out


def split_sentences(text: str) -> list[str]:
    text = re.sub(r"\s+", " ", (text or "").strip())
    if not text:
        return []
    parts = [p.strip() for p in SENTENCE_SPLIT.split(text) if p and p.strip()]
    return parts or [text]


def normalize_space(text: str) -> str:
    return re.sub(r"[ \t]+", " ", (text or "").replace("\r\n", "\n")).strip()


def has_cjk(text: str) -> bool:
    return bool(re.search(r"[\u4e00-\u9fff]", text or ""))


def language_guess(*texts: str) -> str:
    blob = "\n".join(t or "" for t in texts)
    cjk = len(re.findall(r"[\u4e00-\u9fff]", blob))
    latin = len(re.findall(r"[A-Za-z]", blob))
    if cjk >= 20 and cjk >= latin * 0.3:
        return "zh"
    if latin >= 20:
        return "en"
    return "zh" if cjk >= latin else "en"


# Function-word style n-grams that should not drive grouping or gap matching.
GENERIC_GRAMS = STOPWORDS | {
    "适用", "条件", "局限", "存在", "并且", "而且", "如果", "因为", "所以",
    "但是", "然后", "之后", "之前", "其中", "不是", "只是", "还有", "这些",
    "那些", "自己", "其他", "不同", "相同", "这种", "那种", "上述", "如下",
    "给出", "列出", "报告", "仅限", "该工", "工作", "该方法", "该工作",
    "表明", "显示", "采用", "提出", "进行", "通过", "基于", "可以", "不能",
    "没有", "使用", "具有", "对于", "以及", "或者", "一个", "一种", "本文",
    "我们", "这个", "那个", "研究", "结果", "数据", "模型", "问题", "时候",
    "方面", "情况", "内容", "部分", "相关", "主要", "进一步", "因此", "从而",
    "example", "fixture", "workshop", "notes", "report",
    "该方", "适用条", "用条", "用条件", "适用条件", "方法不", "方法不能",
    "法不", "法不能", "该工作表", "工作表", "工作表明", "作表", "作表明",
    "typo",
}


def tokens(text: str) -> set[str]:
    """English words plus Chinese 2-4 character n-grams.

    Whole CJK clauses are not useful for overlap, because Chinese has no spaces.
    """
    out: set[str] = set()
    for w in re.findall(r"[A-Za-z][A-Za-z0-9\-]{2,}", text or ""):
        wl = w.lower()
        if wl not in GENERIC_GRAMS:
            out.add(wl)
    for run in re.findall(r"[\u4e00-\u9fff]{2,}", text or ""):
        if run in GENERIC_GRAMS:
            continue
        if 2 <= len(run) <= 4:
            out.add(run)
        for n in (2, 3, 4):
            if len(run) < n:
                continue
            for i in range(0, len(run) - n + 1):
                gram = run[i : i + n]
                if gram not in GENERIC_GRAMS:
                    out.add(gram)
    return out


def jaccard(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    inter = len(a & b)
    union = len(a | b)
    return inter / union if union else 0.0


def looks_like_this_work(name: str, text: str = "") -> bool:
    n = (name or "").lower()
    if any(h in n for h in ("sample_this_work", "this_work", "this-work", "our_paper", "our-paper")):
        return True
    if any(h in n for h in THIS_WORK_HINTS):
        if not any(h in n for h in ("related", "prior", "literature", "refs", "bib")):
            return True
    head = (text or "")[:1200]
    return bool(CONTRIB_RE.search(head) and not re.search(r"example source|示例来源|已有工作汇编", head, re.I))


def looks_like_bib(name: str) -> bool:
    n = (name or "").lower()
    return Path(n).suffix.lower() in {".bib", ".ris", ".enw", ".nbib"} or any(
        h in Path(n).stem.lower() for h in BIB_HINTS
    )


def parse_bib_entries(text: str, origin: str) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    pattern = re.compile(r"@(\w+)\s*\{\s*([^,\s]+)\s*,(.*?)\n\}", re.S)
    field_re = re.compile(r"(\w+)\s*=\s*[\"{](.+?)[\"}]\s*,?", re.S)

    def strip_braces(s: str) -> str:
        s = re.sub(r"\s+", " ", s).strip()
        return s.replace("{", "").replace("}", "").strip()

    for m in pattern.finditer(text or ""):
        kind, key, body = m.group(1), m.group(2), m.group(3)
        fields = {k.lower(): strip_braces(v) for k, v in field_re.findall(body)}
        entries.append(
            {
                "id": key,
                "kind": kind.lower(),
                "title": fields.get("title") or "",
                "authors": fields.get("author") or fields.get("authors") or "",
                "year": fields.get("year") or "",
                "venue": fields.get("journal") or fields.get("booktitle") or fields.get("publisher") or "",
                "origin": origin,
                "fields": fields,
            }
        )
    return entries


def parse_citations(text: str) -> list[str]:
    found: list[str] = []
    for m in CITE_KEY_RE.finditer(text or ""):
        raw = next((g for g in m.groups() if g), "")
        for part in re.split(r"[,，、]", raw):
            part = part.strip()
            if not part:
                continue
            if re.fullmatch(r"\d+\s*[-–]\s*\d+", part):
                a, b = re.split(r"[-–]", part)
                try:
                    lo, hi = int(a), int(b)
                    if 0 < hi - lo <= 20:
                        found.extend(str(i) for i in range(lo, hi + 1))
                        continue
                except ValueError:
                    pass
            found.append(part)
    for m in AUTHOR_YEAR_RE.finditer(text or ""):
        if m.group(1) and m.group(2):
            found.append(f"{m.group(1).strip()} {m.group(2).strip()}")
        elif m.group(3) and m.group(4):
            found.append(f"{m.group(3).strip()} {m.group(4).strip()}")
    for m in ZH_AUTHOR_YEAR_RE.finditer(text or ""):
        found.append(f"{m.group(1).strip()} {m.group(2).strip()}")
    return unique(found)


def first_heading(text: str) -> str:
    for line in (text or "").splitlines():
        s = line.strip()
        if s.startswith("#"):
            return re.sub(r"^#+\s*", "", s).strip()
        if s and not s.startswith(">") and len(s) < 180:
            return s
    return ""


META_LINE_RE = re.compile(
    r"^(?:Authors?|作者|Year|年份|Venue|Journal|Booktitle|来源|期刊|Citation key|Cite key|Key|引用键|Title|标题|DOI|说明)\s*[:：]",
    re.I,
)
FIELD_PATTERNS = {
    "authors": re.compile(r"^(?:Authors?|作者)\s*[:：]\s*(.+)$", re.I | re.M),
    "year": re.compile(r"^(?:Year|年份)\s*[:：]\s*((?:19|20)\d{2}[a-z]?)\b", re.I | re.M),
    "venue": re.compile(r"^(?:Venue|Journal|Booktitle|Institution|来源|期刊)\s*[:：]\s*(.+)$", re.I | re.M),
    "id": re.compile(r"^(?:Citation key|Cite key|Key|引用键)\s*[:：]\s*([A-Za-z0-9_\-:]+)\s*$", re.I | re.M),
    "title": re.compile(r"^(?:Title|标题)\s*[:：]\s*(.+)$", re.I | re.M),
}


def split_authors(authors: str) -> list[str]:
    s = (authors or "").replace(" & ", " and ").replace("；", ";").replace(";", " and ")
    parts = re.split(r"\s+and\s+", s)
    return [p.strip().strip(",") for p in parts if p.strip()]


def family_name(person: str) -> str:
    person = (person or "").strip()
    if not person:
        return ""
    if "," in person:
        return person.split(",")[0].strip()
    if re.search(r"[A-Za-z]", person):
        return person.split()[-1]
    return person


def author_year_label(authors: str, year: str) -> str:
    names = split_authors(authors)
    year = (year or "").strip()
    if not names:
        return year or ""
    family = family_name(names[0]) or names[0]
    if len(names) == 1:
        return f"{family} {year}".strip()
    if len(names) == 2:
        fam2 = family_name(names[1]) or names[1]
        return f"{family} and {fam2} {year}".strip()
    return f"{family} et al. {year}".strip()


def parse_source_fields(text: str) -> dict[str, str]:
    fields: dict[str, str] = {}
    for key, pat in FIELD_PATTERNS.items():
        m = pat.search(text or "")
        if m:
            fields[key] = m.group(1).strip()
    return fields


def strip_meta_lines(text: str) -> str:
    keep = []
    for line in (text or "").splitlines():
        s = line.strip()
        if META_LINE_RE.match(s):
            continue
        if re.match(r"^#{1,6}\s+", s):
            continue
        keep.append(line)
    return "\n".join(keep).strip()


def split_markdown_units(text: str, rel: str) -> list[dict[str, str]]:
    """Split a notes file into heading-bounded units when several sources are bundled."""
    lines = (text or "").splitlines()
    heading_idx = [i for i, line in enumerate(lines) if re.match(r"^#{1,3}\s+\S", line)]
    if len(heading_idx) < 2:
        return [{"title": "", "text": text or "", "rel": rel}]
    # Ignore a single top-level title followed by several ## source cards.
    units: list[dict[str, str]] = []
    # If the first heading is H1 and the rest are deeper, start units at those deeper heads.
    levels = [len(re.match(r"^#+", lines[i]).group(0)) for i in heading_idx]
    if levels and levels[0] == 1 and any(lv >= 2 for lv in levels[1:]):
        start_points = [i for i, lv in zip(heading_idx, levels) if lv >= 2]
        # Keep preamble only if it has substantial non-meta text; otherwise drop it.
        preamble = "\n".join(lines[: start_points[0]]).strip()
        if preamble and len(strip_meta_lines(preamble)) > 80 and not re.search(r"非正式案例|EXAMPLE FIXTURE|示例已有工作", preamble):
            units.append({"title": first_heading(preamble), "text": preamble, "rel": rel + "#preamble"})
        heading_idx = start_points
    for n, start in enumerate(heading_idx):
        end = heading_idx[n + 1] if n + 1 < len(heading_idx) else len(lines)
        block = "\n".join(lines[start:end]).strip()
        if not block:
            continue
        title = re.sub(r"^#+\s*", "", lines[start]).strip()
        units.append({"title": title, "text": block, "rel": f"{rel}#{n+1}" if n or len(heading_idx) > 1 else rel})
    return units or [{"title": "", "text": text or "", "rel": rel}]

