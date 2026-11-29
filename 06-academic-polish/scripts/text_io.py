#!/usr/bin/env python3
"""Read academic manuscripts from common text formats. Python stdlib only.

PDF and Office files are extracted when a local tool exists; otherwise the
caller is told to use the platform tools. This module never invents text.
"""
from __future__ import annotations

import json
import re
import subprocess
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any


TEXT_SUFFIXES = {".md", ".txt", ".tex", ".rst", ".text", ".latex", ".ltx"}
JSON_SUFFIXES = {".json"}
HTML_SUFFIXES = {".html", ".htm"}
DOCX_SUFFIXES = {".docx"}
PDF_SUFFIXES = {".pdf"}
SKIP_NAMES = {"case.json", "result.json", "result.draft.json", "resources.yaml"}


def decode_bytes(data: bytes) -> tuple[str, str]:
    for enc in ("utf-8-sig", "utf-8", "gb18030", "utf-16", "latin-1"):
        try:
            return data.decode(enc), enc
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace"), "utf-8-replace"


def read_text_file(path: Path) -> tuple[str, dict[str, Any]]:
    data = path.read_bytes()
    text, enc = decode_bytes(data)
    meta = {"path": str(path), "encoding": enc, "bytes": len(data), "format": path.suffix.lower() or "txt"}
    return text, meta


def _strip_html(text: str) -> str:
    text = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", "\n", text)
    text = re.sub(r"(?is)<br\s*/?>", "\n", text)
    text = re.sub(r"(?is)</p>", "\n\n", text)
    text = re.sub(r"(?is)</div>", "\n", text)
    text = re.sub(r"(?is)<[^>]+>", "", text)
    text = text.replace("&nbsp;", " ").replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">")
    text = text.replace("&quot;", '"').replace("&#39;", "'")
    return re.sub(r"\n{3,}", "\n\n", text).strip() + "\n"


def _docx_paragraphs(path: Path) -> tuple[str, dict[str, Any]]:
    notes: list[str] = []
    paras: list[str] = []
    try:
        with zipfile.ZipFile(path) as zf:
            name = "word/document.xml"
            if name not in zf.namelist():
                return "", {"path": str(path), "format": "docx", "error": "no word/document.xml", "notes": notes}
            root = ET.fromstring(zf.read(name))
    except (zipfile.BadZipFile, ET.ParseError) as exc:
        return "", {"path": str(path), "format": "docx", "error": str(exc), "notes": notes}
    ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    for p in root.findall(".//w:p", ns):
        texts = [t.text or "" for t in p.findall(".//w:t", ns)]
        line = "".join(texts).strip()
        if line:
            paras.append(line)
    notes.append("docx text was extracted with zip+xml; formatting, comments and tracked changes are not preserved")
    text = "\n\n".join(paras) + ("\n" if paras else "")
    return text, {"path": str(path), "format": "docx", "notes": notes, "paragraphs": len(paras)}


def _pdf_text(path: Path) -> tuple[str, dict[str, Any]]:
    notes: list[str] = []
    for cmd in (
        ["pdftotext", "-layout", "-enc", "UTF-8", str(path), "-"],
        ["pdftotext", "-enc", "UTF-8", str(path), "-"],
    ):
        try:
            proc = subprocess.run(cmd, capture_output=True, timeout=60, check=False)
        except (FileNotFoundError, subprocess.TimeoutExpired) as exc:
            notes.append(f"{cmd[0]} unavailable or timed out: {exc}")
            continue
        if proc.returncode == 0 and (proc.stdout or b"").strip():
            text, enc = decode_bytes(proc.stdout)
            notes.append(f"extracted with {' '.join(cmd[:2])}")
            return text, {"path": str(path), "format": "pdf", "encoding": enc, "notes": notes, "tool": cmd[0]}
        err = (proc.stderr or b"").decode("utf-8", errors="replace").strip()
        notes.append(f"{cmd[0]} exit {proc.returncode}: {err[:200]}")
    notes.append("no local PDF extractor produced text; use platform pdf-text-tool or ocr-tool and save the extracted text under /app/work")
    return "", {"path": str(path), "format": "pdf", "error": "pdf-extract-failed", "notes": notes}


def read_manuscript(path: Path) -> tuple[str, dict[str, Any]]:
    suffix = path.suffix.lower()
    if suffix in DOCX_SUFFIXES:
        return _docx_paragraphs(path)
    if suffix in PDF_SUFFIXES:
        return _pdf_text(path)
    if suffix in HTML_SUFFIXES:
        raw, meta = read_text_file(path)
        meta["format"] = "html"
        return _strip_html(raw), meta
    if suffix in JSON_SUFFIXES:
        raw, meta = read_text_file(path)
        meta["format"] = "json"
        try:
            obj = json.loads(raw)
        except json.JSONDecodeError as exc:
            meta["error"] = f"json decode failed: {exc}"
            return raw, meta
        chunks = list(iter_json_text(obj))
        text = "\n\n".join(chunks)
        meta["json_text_fields"] = len(chunks)
        return (text + ("\n" if text else "")), meta
    return read_text_file(path)


CONTENT_KEYS = (
    "manuscript", "draft", "source_text", "source", "text", "body", "content",
    "abstract", "chapter", "paragraph", "passage", "original", "原文", "待润色",
    "input_text", "article", "section",
)


def iter_json_text(obj: Any, key: str = "") -> list[str]:
    found: list[str] = []
    if isinstance(obj, str):
        s = obj.strip()
        if len(s) >= 80 and key.lower() in {k.lower() for k in CONTENT_KEYS} | {""}:
            if key.lower() in {k.lower() for k in CONTENT_KEYS}:
                found.append(s)
        elif len(s) >= 80 and any(k in key.lower() for k in ("manuscript", "draft", "abstract", "原文", "text", "content", "body")):
            found.append(s)
        return found
    if isinstance(obj, dict):
        for k, v in obj.items():
            found.extend(iter_json_text(v, str(k)))
        return found
    if isinstance(obj, list):
        for item in obj:
            found.extend(iter_json_text(item, key))
    return found


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not text.endswith("\n"):
        text += "\n"
    path.write_text(text, encoding="utf-8")


def write_json(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
