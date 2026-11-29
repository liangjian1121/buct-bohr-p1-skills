#!/usr/bin/env python3
"""Extract text from .docx and, when safe, write citekey marks back. Stdlib only."""
from __future__ import annotations

import argparse
import json
import re
import shutil
import zipfile
from pathlib import Path
import xml.etree.ElementTree as ET
from typing import Any


W_NS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


FIDELITY_LIMITS = (
    "docx 处理使用 zip+XML，不依赖 Microsoft Word。"
    "复杂域代码、文本框、页眉页脚、脚注尾注、修订标记和部分格式可能无法保真。"
    "写回时以段落纯文本替换，可能丢掉同一段落内的局部加粗/上标。"
    "可编辑主稿以 Markdown / 原 .md/.tex 为准；docx 写回只是尽力而为，失败不得假装成功。"
)


def _paragraph_text(p: ET.Element) -> str:
    return "".join((t.text or "") for t in p.iter(W_NS + "t"))


def extract_docx_paragraphs(path: Path) -> list[str]:
    with zipfile.ZipFile(path) as zf:
        try:
            xml = zf.read("word/document.xml")
        except KeyError as exc:
            raise ValueError(f"{path} is not a valid .docx (missing word/document.xml)") from exc
    root = ET.fromstring(xml)
    return [_paragraph_text(p) for p in root.iter(W_NS + "p")]


def extract_docx_text(path: Path) -> str:
    return "\n".join(extract_docx_paragraphs(path)).strip() + "\n"


def write_docx_replacements(
    src: Path,
    dest: Path,
    replacements: list[tuple[str, str]],
) -> dict[str, Any]:
    """Replace full-paragraph or unique substring text in document.xml.

    Returns a report. Unmatched replacements are reported; they are not invented.
    """
    dest.parent.mkdir(parents=True, exist_ok=True)
    if src.resolve() != dest.resolve():
        shutil.copy2(src, dest)
    report: dict[str, Any] = {
        "src": str(src),
        "dest": str(dest),
        "applied": [],
        "skipped": [],
        "limits": FIDELITY_LIMITS,
        "success": False,
    }
    try:
        with zipfile.ZipFile(dest, "r") as zin:
            names = zin.namelist()
            payload = {name: zin.read(name) for name in names}
    except zipfile.BadZipFile as exc:
        report["skipped"].append({"reason": f"not a zip/docx: {exc}"})
        return report
    if "word/document.xml" not in payload:
        report["skipped"].append({"reason": "missing word/document.xml"})
        return report
    root = ET.fromstring(payload["word/document.xml"])
    paras = list(root.iter(W_NS + "p"))
    para_texts = [_paragraph_text(p) for p in paras]

    def apply_to_paragraph(p: ET.Element, new_text: str) -> None:
        t_nodes = list(p.iter(W_NS + "t"))
        if not t_nodes:
            # create a run/text if the paragraph is empty
            r = ET.SubElement(p, W_NS + "r")
            t = ET.SubElement(r, W_NS + "t")
            t.text = new_text
            t.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
            return
        t_nodes[0].text = new_text
        t_nodes[0].set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
        for t in t_nodes[1:]:
            t.text = ""

    for old, new in replacements:
        if not old or old == new:
            report["skipped"].append({"old": old, "reason": "empty or unchanged"})
            continue
        hits = [i for i, t in enumerate(para_texts) if old == t]
        if not hits:
            hits = [i for i, t in enumerate(para_texts) if old in t]
        if not hits:
            report["skipped"].append({"old": old, "reason": "paragraph not found"})
            continue
        if len(hits) > 1:
            report["skipped"].append({"old": old, "reason": f"ambiguous ({len(hits)} paragraphs)"})
            continue
        i = hits[0]
        updated = para_texts[i].replace(old, new, 1) if old != para_texts[i] else new
        apply_to_paragraph(paras[i], updated)
        para_texts[i] = updated
        report["applied"].append({"paragraph": i, "old": old, "new": updated})

    payload["word/document.xml"] = ET.tostring(root, encoding="utf-8", xml_declaration=True)
    tmp = dest.with_suffix(dest.suffix + ".tmp")
    with zipfile.ZipFile(tmp, "w") as zout:
        for name, data in payload.items():
            zout.writestr(name, data)
    tmp.replace(dest)
    report["success"] = bool(report["applied"]) and not report["skipped"]
    report["partial"] = bool(report["applied"]) and bool(report["skipped"])
    return report


def looks_like_docx(path: Path) -> bool:
    if path.suffix.lower() != ".docx":
        return False
    try:
        with zipfile.ZipFile(path) as zf:
            return "word/document.xml" in zf.namelist()
    except (zipfile.BadZipFile, OSError):
        return False


def main() -> int:
    parser = argparse.ArgumentParser(description="Extract or safely update a .docx using zip+XML.")
    parser.add_argument("--input", required=True, help="Source .docx")
    parser.add_argument("--extract", default="", help="Write extracted plain text / markdown to this path")
    parser.add_argument("--out-docx", default="", help="Destination .docx when writing replacements")
    parser.add_argument("--replace-json", default="", help="JSON list of [old, new] paragraph replacements")
    parser.add_argument("--report", default="", help="Optional JSON report path")
    args = parser.parse_args()
    src = Path(args.input)
    report: dict[str, Any] = {"limits": FIDELITY_LIMITS, "extracted": "", "writeback": None}
    try:
        text = extract_docx_text(src)
    except Exception as exc:
        report["error"] = str(exc)
        if args.report:
            Path(args.report).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"failed to extract {src}: {exc}")
        return 1
    if args.extract:
        outp = Path(args.extract)
        outp.parent.mkdir(parents=True, exist_ok=True)
        outp.write_text(text, encoding="utf-8")
        report["extracted"] = str(outp)
        print(f"extracted {len(text)} characters to {outp}")
    else:
        print(text)
    if args.replace_json:
        reps = json.loads(Path(args.replace_json).read_text(encoding="utf-8"))
        pairs = [(str(a), str(b)) for a, b in reps]
        dest = Path(args.out_docx) if args.out_docx else src.with_name(src.stem + ".citekeys.docx")
        wb = write_docx_replacements(src, dest, pairs)
        report["writeback"] = wb
        print(f"writeback applied={len(wb['applied'])} skipped={len(wb['skipped'])} dest={dest}")
    if args.report:
        Path(args.report).parent.mkdir(parents=True, exist_ok=True)
        Path(args.report).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
