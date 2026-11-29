#!/usr/bin/env python3
"""Minimal PDF text-layer extractor using only the Python standard library.

This is a fallback when poppler / pypdf / pymupdf / pdfminer are not in the
runtime image. It reads the actual PDF bytes. Unreadable fonts, image-only
regions, and unsupported filters are marked, never guessed.

Supported well enough for many academic text-layer PDFs:
  - traditional xref and xref streams, object streams
  - FlateDecode (optional PNG/TIFF predictors), ASCII85, ASCIIHex, RunLength
  - page tree, content streams, concatenated contents
  - text operators (Tj/TJ/'/"/Tm/Td/TD/T*/Tc/Tw/Tz/TL/Tf) and CTM (cm/q/Q)
  - WinAnsi / MacRoman / Standard encodings, Differences, ToUnicode CMaps
  - Type0/Identity-H only when a ToUnicode map is present

Not supported (recorded as limits, not fabricated): encryption, JBIG2/DCT/JPX
image text, missing ToUnicode CID fonts, Type3 glyph drawing, form XObject
recursion beyond a small depth.
"""
from __future__ import annotations

import re
import zlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

# --- encodings ----------------------------------------------------------------

STANDARD_ENCODING = {
    32: " ", 33: "!", 34: '"', 35: "#", 36: "$", 37: "%", 38: "&", 39: "'",
    40: "(", 41: ")", 42: "*", 43: "+", 44: ",", 45: "-", 46: ".", 47: "/",
    48: "0", 49: "1", 50: "2", 51: "3", 52: "4", 53: "5", 54: "6", 55: "7",
    56: "8", 57: "9", 58: ":", 59: ";", 60: "<", 61: "=", 62: ">", 63: "?",
    64: "@", 65: "A", 66: "B", 67: "C", 68: "D", 69: "E", 70: "F", 71: "G",
    72: "H", 73: "I", 74: "J", 75: "K", 76: "L", 77: "M", 78: "N", 79: "O",
    80: "P", 81: "Q", 82: "R", 83: "S", 84: "T", 85: "U", 86: "V", 87: "W",
    88: "X", 89: "Y", 90: "Z", 91: "[", 92: "\\", 93: "]", 94: "^", 95: "_",
    96: "`", 97: "a", 98: "b", 99: "c", 100: "d", 101: "e", 102: "f", 103: "g",
    104: "h", 105: "i", 106: "j", 107: "k", 108: "l", 109: "m", 110: "n",
    111: "o", 112: "p", 113: "q", 114: "r", 115: "s", 116: "t", 117: "u",
    118: "v", 119: "w", 120: "x", 121: "y", 122: "z", 123: "{", 124: "|",
    125: "}", 126: "~",
    161: "¡", 162: "¢", 163: "£", 164: "/", 165: "¥", 166: "ƒ", 167: "§",
    168: "¤", 169: "'", 170: "“", 171: "«", 172: "‹", 173: "›", 174: "ﬁ",
    175: "ﬂ", 177: "–", 178: "†", 179: "‡", 180: "·", 182: "¶", 183: "•",
    184: "‚", 185: "„", 186: "”", 187: "»", 188: "…", 189: "‰", 191: "¿",
    193: "`", 194: "´", 195: "ˆ", 196: "˜", 197: "¯", 198: "˘", 199: "˙",
    200: "¨", 202: "˚", 203: "¸", 205: "˝", 206: "˛", 207: "ˇ",
    225: "Æ", 227: "ª", 232: "Ł", 233: "Ø", 234: "Œ", 235: "º",
    241: "æ", 245: "ł", 249: "ø", 250: "œ", 251: "ß",
}

WINANSI = {i: bytes([i]).decode("cp1252", "replace") for i in range(32, 256)}
MACROMAN = {}
for i in range(32, 256):
    try:
        MACROMAN[i] = bytes([i]).decode("mac_roman")
    except Exception:
        MACROMAN[i] = ""

# Approximate unscaled width of a Latin glyph in a typical text font (1000 units).
DEFAULT_CHAR_WIDTH = 500


# --- tokenizer ----------------------------------------------------------------

_WS = set(b" \t\r\n\f\x00")


def _skip_ws_and_comments(data: bytes, i: int) -> int:
    n = len(data)
    while i < n:
        if data[i] in _WS:
            i += 1
            continue
        if data[i] == 37:  # %
            while i < n and data[i] not in b"\r\n":
                i += 1
            continue
        break
    return i


def _parse_literal_string(data: bytes, i: int) -> tuple[bytes, int]:
    assert data[i] == 40
    i += 1
    n = len(data)
    depth = 1
    out = bytearray()
    while i < n and depth:
        c = data[i]
        if c == 92:  # backslash
            i += 1
            if i >= n:
                break
            c2 = data[i]
            if c2 in b"nrtbf":
                out.append({ord("n"): 10, ord("r"): 13, ord("t"): 9, ord("b"): 8, ord("f"): 12}[c2])
                i += 1
            elif c2 in b"\r\n":
                if c2 == 13 and i + 1 < n and data[i + 1] == 10:
                    i += 2
                else:
                    i += 1
            elif c2 in b"01234567":
                octal = 0
                count = 0
                while i < n and data[i] in b"01234567" and count < 3:
                    octal = octal * 8 + (data[i] - 48)
                    i += 1
                    count += 1
                out.append(octal & 0xFF)
            else:
                out.append(c2)
                i += 1
        elif c == 40:
            depth += 1
            out.append(c)
            i += 1
        elif c == 41:
            depth -= 1
            if depth:
                out.append(c)
            i += 1
        else:
            out.append(c)
            i += 1
    return bytes(out), i


def _parse_hex_string(data: bytes, i: int) -> tuple[bytes, int]:
    assert data[i] == 60
    i += 1
    n = len(data)
    hexchars = bytearray()
    while i < n and data[i] != 62:
        if data[i] not in _WS:
            hexchars.append(data[i])
        i += 1
    if i < n and data[i] == 62:
        i += 1
    if len(hexchars) % 2:
        hexchars.append(ord("0"))
    try:
        return bytes.fromhex(hexchars.decode("ascii")), i
    except ValueError:
        return b"", i


def tokenize(data: bytes) -> list[Any]:
    """Tokenize a PDF content stream or object body (no 'stream' payload)."""
    tokens: list[Any] = []
    i = 0
    n = len(data)
    while i < n:
        i = _skip_ws_and_comments(data, i)
        if i >= n:
            break
        c = data[i]
        if c == 40:  # (
            s, i = _parse_literal_string(data, i)
            tokens.append(("str", s))
            continue
        if c == 60:  # < or <<
            if i + 1 < n and data[i + 1] == 60:
                tokens.append("<<")
                i += 2
                continue
            s, i = _parse_hex_string(data, i)
            tokens.append(("str", s))
            continue
        if c == 62:  # >> or >
            if i + 1 < n and data[i + 1] == 62:
                tokens.append(">>")
                i += 2
            else:
                tokens.append(">")
                i += 1
            continue
        if c == 91:
            tokens.append("[")
            i += 1
            continue
        if c == 93:
            tokens.append("]")
            i += 1
            continue
        if c == 47:  # name
            i += 1
            name = bytearray()
            while i < n and data[i] not in _WS and data[i] not in b"()<>[]{}/":
                if data[i] == 35 and i + 2 < n:  # #HH
                    try:
                        name.append(int(data[i + 1 : i + 3].decode("ascii"), 16))
                        i += 3
                        continue
                    except ValueError:
                        pass
                name.append(data[i])
                i += 1
            tokens.append(("name", name.decode("latin-1", "replace")))
            continue
        # number or keyword or ref
        if c in b"+-.0123456789":
            j = i
            if data[j] in b"+-":
                j += 1
            while j < n and data[j] in b"0123456789":
                j += 1
            if j < n and data[j] == 46:
                j += 1
                while j < n and data[j] in b"0123456789":
                    j += 1
            raw = data[i:j].decode("ascii", "replace")
            i = j
            try:
                if "." in raw or raw in {"+", "-", "+.", "-."}:
                    tokens.append(("num", float(raw) if raw not in {"+", "-", "+.", "-."} else 0.0))
                else:
                    tokens.append(("num", int(raw)))
            except ValueError:
                tokens.append(("kw", raw))
            continue
        # keyword
        j = i
        while j < n and data[j] not in _WS and data[j] not in b"()<>[]{/}%":
            j += 1
        kw = data[i:j].decode("latin-1", "replace")
        i = j
        if kw:
            tokens.append(("kw", kw))
    return tokens


def parse_value(tokens: list[Any], i: int = 0) -> tuple[Any, int]:
    if i >= len(tokens):
        return None, i
    t = tokens[i]
    if t == "<<":
        i += 1
        d: dict[str, Any] = {}
        while i < len(tokens) and tokens[i] != ">>":
            key = tokens[i]
            if isinstance(key, tuple) and key[0] == "name":
                val, i = parse_value(tokens, i + 1)
                d[key[1]] = val
            else:
                i += 1
        if i < len(tokens) and tokens[i] == ">>":
            i += 1
        return d, i
    if t == "[":
        i += 1
        arr: list[Any] = []
        while i < len(tokens) and tokens[i] != "]":
            val, i = parse_value(tokens, i)
            arr.append(val)
        if i < len(tokens) and tokens[i] == "]":
            i += 1
        return arr, i
    if isinstance(t, tuple):
        kind = t[0]
        if kind in {"name", "str", "num"}:
            return t, i + 1
    if isinstance(t, tuple) and t[0] == "kw":
        word = t[1]
        if word == "true":
            return True, i + 1
        if word == "false":
            return False, i + 1
        if word == "null":
            return None, i + 1
        if word == "R" and i >= 2:
            # should be handled as ref when seeing num num R; fallback
            return t, i + 1
        return t, i + 1
    return t, i + 1


def parse_objects_body(tokens: list[Any]) -> Any:
    """Parse a dict or other object after 'obj'."""
    val, _ = parse_value(tokens, 0)
    return val


def as_name(val: Any) -> str | None:
    if isinstance(val, tuple) and val[0] == "name":
        return val[1]
    if isinstance(val, str):
        return val
    return None


def as_num(val: Any, default: float = 0.0) -> float:
    if isinstance(val, tuple) and val[0] == "num":
        return float(val[1])
    if isinstance(val, (int, float)):
        return float(val)
    return default


def as_ref(val: Any) -> tuple[int, int] | None:
    if isinstance(val, tuple) and val[0] == "ref":
        return val[1], val[2]
    return None


def coalesce_refs(tokens: list[Any]) -> list[Any]:
    """Turn 'num num R' into ('ref', id, gen)."""
    out: list[Any] = []
    i = 0
    n = len(tokens)
    while i < n:
        if (
            i + 2 < n
            and isinstance(tokens[i], tuple)
            and tokens[i][0] == "num"
            and isinstance(tokens[i][1], int)
            and isinstance(tokens[i + 1], tuple)
            and tokens[i + 1][0] == "num"
            and isinstance(tokens[i + 1][1], int)
            and isinstance(tokens[i + 2], tuple)
            and tokens[i + 2][0] == "kw"
            and tokens[i + 2][1] == "R"
        ):
            out.append(("ref", tokens[i][1], tokens[i + 1][1]))
            i += 3
            continue
        out.append(tokens[i])
        i += 1
    return out


# --- stream filters -----------------------------------------------------------

def _ascii85_decode(data: bytes) -> bytes:
    data = data.strip()
    if data.startswith(b"<~"):
        data = data[2:]
    if data.endswith(b"~>"):
        data = data[:-2]
    out = bytearray()
    acc = 0
    n = 0
    for c in data:
        if c in _WS:
            continue
        if c == 122 and n == 0:  # z
            out.extend(b"\x00\x00\x00\x00")
            continue
        if 33 <= c <= 117:
            acc = acc * 85 + (c - 33)
            n += 1
            if n == 5:
                out.extend(acc.to_bytes(4, "big"))
                acc = 0
                n = 0
    if n:
        for _ in range(n, 5):
            acc = acc * 85 + 84
        chunk = acc.to_bytes(4, "big")
        out.extend(chunk[: n - 1])
    return bytes(out)


def _runlength_decode(data: bytes) -> bytes:
    out = bytearray()
    i = 0
    n = len(data)
    while i < n:
        length = data[i]
        i += 1
        if length == 128:
            break
        if length < 128:
            cnt = length + 1
            out.extend(data[i : i + cnt])
            i += cnt
        else:
            if i >= n:
                break
            out.extend([data[i]] * (257 - length))
            i += 1
    return bytes(out)


def _apply_predictor(data: bytes, params: dict[str, Any] | None) -> bytes:
    if not params:
        return data
    predictor = int(as_num(params.get("Predictor"), 1))
    if predictor <= 1:
        return data
    columns = int(as_num(params.get("Columns"), 1))
    colors = int(as_num(params.get("Colors"), 1))
    bpc = int(as_num(params.get("BitsPerComponent"), 8))
    row_in = columns * colors * bpc // 8
    if row_in <= 0:
        return data
    if predictor == 2:
        # TIFF predictor
        out = bytearray()
        bpp = max(colors * bpc // 8, 1)
        for r in range(0, len(data), row_in):
            row = bytearray(data[r : r + row_in])
            for i in range(bpp, len(row)):
                row[i] = (row[i] + row[i - bpp]) & 0xFF
            out.extend(row)
        return bytes(out)
    # PNG predictors: each row prefixed with a predictor byte
    out = bytearray()
    row_out = row_in
    prev = bytearray(row_out)
    i = 0
    bpp = max(colors * bpc // 8, 1)
    while i < len(data):
        tag = data[i]
        i += 1
        row = bytearray(data[i : i + row_out])
        i += row_out
        if len(row) < row_out:
            row.extend(b"\x00" * (row_out - len(row)))
        if tag == 1:  # sub
            for j in range(len(row)):
                left = row[j - bpp] if j >= bpp else 0
                row[j] = (row[j] + left) & 0xFF
        elif tag == 2:  # up
            for j in range(len(row)):
                row[j] = (row[j] + prev[j]) & 0xFF
        elif tag == 3:  # average
            for j in range(len(row)):
                left = row[j - bpp] if j >= bpp else 0
                row[j] = (row[j] + ((left + prev[j]) // 2)) & 0xFF
        elif tag == 4:  # paeth
            for j in range(len(row)):
                a = row[j - bpp] if j >= bpp else 0
                b = prev[j]
                c = prev[j - bpp] if j >= bpp else 0
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                pr = a if pa <= pb and pa <= pc else (b if pb <= pc else c)
                row[j] = (row[j] + pr) & 0xFF
        # tag 0: none
        out.extend(row)
        prev = row
    return bytes(out)


def decode_stream(data: bytes, flt: Any, params: Any) -> tuple[bytes, list[str]]:
    warnings: list[str] = []
    filters = flt if isinstance(flt, list) else ([flt] if flt is not None else [])
    param_list = params if isinstance(params, list) else ([params] if params is not None else [])
    out = data
    for idx, f in enumerate(filters):
        name = as_name(f) or ""
        p = param_list[idx] if idx < len(param_list) and isinstance(param_list[idx], dict) else {}
        if name in {"FlateDecode", "Fl"}:
            try:
                raw = zlib.decompress(out)
            except zlib.error as exc:
                # some streams have extra bytes after zlib
                try:
                    raw = zlib.decompressobj().decompress(out)
                except zlib.error:
                    warnings.append(f"FlateDecode failed: {exc}")
                    return out, warnings
            out = _apply_predictor(raw, p or None)
        elif name in {"ASCII85Decode", "A85"}:
            out = _ascii85_decode(out)
        elif name in {"ASCIIHexDecode", "AHx"}:
            hx = re.sub(br"[^0-9A-Fa-f]", b"", out.split(b">")[0])
            if len(hx) % 2:
                hx += b"0"
            try:
                out = bytes.fromhex(hx.decode("ascii"))
            except ValueError as exc:
                warnings.append(f"ASCIIHexDecode failed: {exc}")
        elif name in {"RunLengthDecode", "RL"}:
            out = _runlength_decode(out)
        elif name in {"DCTDecode", "DCT", "JPXDecode", "JBIG2Decode", "CCITTFaxDecode", "CCF", "LZWDecode", "LZW"}:
            warnings.append(f"unsupported filter {name}; stream left encoded")
            return out, warnings
        elif name:
            warnings.append(f"unknown filter {name}")
            return out, warnings
    return out, warnings


# --- PDF reader ---------------------------------------------------------------

@dataclass
class PdfObject:
    objnum: int
    gen: int
    value: Any = None
    stream: bytes | None = None


class PdfReader:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.data = self.path.read_bytes()
        self.objects: dict[tuple[int, int], PdfObject] = {}
        self.obj_by_num: dict[int, PdfObject] = {}
        self.trailer: dict[str, Any] = {}
        self.warnings: list[str] = []
        self.errors: list[str] = []
        self.encrypted = False
        self._parse()

    def _parse(self) -> None:
        if not self.data.startswith(b"%PDF"):
            self.errors.append("file does not start with %PDF")
            return
        if re.search(br"/Encrypt\b", self.data[: min(len(self.data), 500000)]):
            # may still be a false positive in embedded metadata; confirmed via trailer later
            pass
        start = self.data.rfind(b"startxref")
        if start < 0:
            # fallback: scan all objects
            self._scan_all_objects()
            return
        m = re.search(br"startxref\s+(\d+)", self.data[start:])
        if not m:
            self._scan_all_objects()
            return
        xref_pos = int(m.group(1))
        self._load_xref(xref_pos, seen=set())
        if as_ref(self.trailer.get("Encrypt")) or (
            isinstance(self.trailer.get("Encrypt"), dict)
        ):
            self.encrypted = True
            self.errors.append("PDF is encrypted; password is not guessed")

    def _load_xref(self, pos: int, seen: set[int]) -> None:
        if pos in seen or pos < 0 or pos >= len(self.data):
            return
        seen.add(pos)
        # xref stream object?
        head = self.data[pos : pos + 64]
        if re.match(br"\s*\d+\s+\d+\s+obj", head) or (head.lstrip()[:1].isdigit()):
            self._load_xref_stream(pos, seen)
            return
        if self.data[pos : pos + 4] != b"xref" and b"xref" in self.data[pos : pos + 32]:
            pos = self.data.find(b"xref", pos)
        if self.data[pos : pos + 4] != b"xref":
            # maybe still an object
            self._load_xref_stream(pos, seen)
            return
        i = pos + 4
        while True:
            i = _skip_ws_and_comments(self.data, i)
            # subsection or trailer
            if self.data[i : i + 7] == b"trailer":
                break
            m = re.match(br"(\d+)\s+(\d+)", self.data[i : i + 40])
            if not m:
                break
            start_id = int(m.group(1))
            count = int(m.group(2))
            # advance to end of line
            while i < len(self.data) and self.data[i] not in b"\r\n":
                i += 1
            while i < len(self.data) and self.data[i] in b"\r\n":
                i += 1
            for k in range(count):
                line = self.data[i : i + 20]
                if len(line) < 18:
                    break
                try:
                    offset = int(line[0:10])
                    gen = int(line[11:16])
                    flag = chr(line[17])
                except ValueError:
                    break
                objnum = start_id + k
                if flag == "n" and (objnum, gen) not in self.objects:
                    self._read_indirect(objnum, gen, offset)
                i += 20
                if i < len(self.data) and self.data[i] in b"\r\n":
                    i += 1
                    if i < len(self.data) and self.data[i] in b"\r\n":
                        i += 1
        i = self.data.find(b"trailer", pos)
        if i >= 0:
            body = self.data[i + 7 :]
            # only the dict
            end = body.find(b"startxref")
            tokens = coalesce_refs(tokenize(body[: end if end >= 0 else 4000]))
            trailer = parse_objects_body(tokens)
            if isinstance(trailer, dict):
                if not self.trailer:
                    self.trailer = trailer
                else:
                    for k, v in trailer.items():
                        self.trailer.setdefault(k, v)
                prev = trailer.get("Prev")
                if isinstance(prev, tuple) and prev[0] == "num":
                    self._load_xref(int(prev[1]), seen)

    def _load_xref_stream(self, pos: int, seen: set[int]) -> None:
        obj = self._read_indirect_at(pos)
        if obj is None or not isinstance(obj.value, dict):
            self.warnings.append(f"failed to parse xref stream at {pos}")
            self._scan_all_objects()
            return
        d = obj.value
        if as_name(d.get("Type")) not in {"XRef", None}:
            # maybe a regular object; fall back to scanning
            self._scan_all_objects()
            return
        if not self.trailer:
            self.trailer = dict(d)
        else:
            for k, v in d.items():
                if k not in {"W", "Index", "Filter", "DecodeParms", "Length", "Type"}:
                    self.trailer.setdefault(k, v)
        stream = obj.stream or b""
        w = [int(as_num(x)) for x in (d.get("W") or [])]
        if len(w) != 3:
            self.warnings.append("xref stream missing W")
            return
        index = d.get("Index")
        if not isinstance(index, list) or len(index) < 2:
            size = int(as_num(d.get("Size"), 0))
            ranges = [(0, size)]
        else:
            nums = [int(as_num(x)) for x in index]
            ranges = list(zip(nums[0::2], nums[1::2]))
        entry_len = sum(w)
        if entry_len <= 0:
            return
        p = 0
        for start_id, count in ranges:
            for k in range(count):
                if p + entry_len > len(stream):
                    break
                rec = stream[p : p + entry_len]
                p += entry_len
                fields = []
                off = 0
                for width in w:
                    if width == 0:
                        fields.append(0)
                    else:
                        fields.append(int.from_bytes(rec[off : off + width], "big"))
                        off += width
                typ, f2, f3 = fields
                if typ == 0:
                    continue
                objnum = start_id + k
                if typ == 1:
                    gen = f3
                    if (objnum, gen) not in self.objects:
                        self._read_indirect(objnum, gen, f2)
                elif typ == 2:
                    # object stream: f2 = stm objnum, f3 = index
                    self._schedule_objstm(objnum, f2, f3)
        prev = d.get("Prev")
        if isinstance(prev, tuple) and prev[0] == "num":
            self._load_xref(int(prev[1]), seen)

        # resolve pending object streams
        self._materialize_objstms()

    def _schedule_objstm(self, objnum: int, stm_objnum: int, index: int) -> None:
        if not hasattr(self, "_pending_objstm"):
            self._pending_objstm: list[tuple[int, int, int]] = []
        self._pending_objstm.append((objnum, stm_objnum, index))

    def _materialize_objstms(self) -> None:
        pending = getattr(self, "_pending_objstm", [])
        if not pending:
            return
        by_stm: dict[int, list[tuple[int, int]]] = {}
        for objnum, stm_objnum, index in pending:
            by_stm.setdefault(stm_objnum, []).append((objnum, index))
        for stm_objnum, items in by_stm.items():
            stm_obj = self.get_object(stm_objnum, 0)
            if stm_obj is None or stm_obj.stream is None or not isinstance(stm_obj.value, dict):
                self.warnings.append(f"missing object stream {stm_objnum}")
                continue
            n = int(as_num(stm_obj.value.get("N"), 0))
            first = int(as_num(stm_obj.value.get("First"), 0))
            payload = stm_obj.stream
            header = payload[:first]
            tokens = coalesce_refs(tokenize(header))
            nums = [int(t[1]) for t in tokens if isinstance(t, tuple) and t[0] == "num"]
            pairs = list(zip(nums[0::2], nums[1::2]))  # objnum, offset relative to First
            wanted = {idx: objn for objn, idx in items}
            for idx, (onum, rel) in enumerate(pairs):
                if idx not in wanted and onum not in {w[0] for w in items}:
                    # still load all, cheap
                    pass
                start = first + rel
                end = first + pairs[idx + 1][1] if idx + 1 < len(pairs) else len(payload)
                body = payload[start:end]
                tks = coalesce_refs(tokenize(body))
                value = parse_objects_body(tks)
                obj = PdfObject(onum, 0, value, None)
                self.objects[(onum, 0)] = obj
                self.obj_by_num.setdefault(onum, obj)
        self._pending_objstm = []

    def _read_indirect(self, objnum: int, gen: int, offset: int) -> PdfObject | None:
        if offset <= 0 or offset >= len(self.data):
            return None
        return self._read_indirect_at(offset, expect=(objnum, gen))

    def _read_indirect_at(self, offset: int, expect: tuple[int, int] | None = None) -> PdfObject | None:
        i = _skip_ws_and_comments(self.data, offset)
        m = re.match(br"(\d+)\s+(\d+)\s+obj", self.data[i : i + 40])
        if not m:
            return None
        objnum, gen = int(m.group(1)), int(m.group(2))
        i = i + m.end()
        end = self.data.find(b"endobj", i)
        if end < 0:
            return None
        chunk = self.data[i:end]
        stream_pos = chunk.find(b"stream")
        stream_bytes = None
        dict_bytes = chunk if stream_pos < 0 else chunk[:stream_pos]
        tokens = coalesce_refs(tokenize(dict_bytes))
        value = parse_objects_body(tokens)
        if stream_pos >= 0:
            # skip 'stream' and the newline after it
            abs_stream = i + stream_pos + len(b"stream")
            if abs_stream < len(self.data) and self.data[abs_stream : abs_stream + 2] == b"\r\n":
                abs_stream += 2
            elif abs_stream < len(self.data) and self.data[abs_stream : abs_stream + 1] in {b"\n", b"\r"}:
                abs_stream += 1
            length = None
            if isinstance(value, dict) and "Length" in value:
                length_val = value["Length"]
                if isinstance(length_val, tuple) and length_val[0] == "num":
                    length = int(length_val[1])
                elif isinstance(length_val, tuple) and length_val[0] == "ref":
                    lo = self.get_object(length_val[1], length_val[2])
                    if lo is not None and isinstance(lo.value, tuple) and lo.value[0] == "num":
                        length = int(lo.value[1])
                    elif lo is not None and isinstance(lo.value, (int, float)):
                        length = int(lo.value)
            if length is not None and length >= 0:
                raw = self.data[abs_stream : abs_stream + length]
            else:
                endstream = self.data.find(b"endstream", abs_stream)
                raw = self.data[abs_stream:endstream] if endstream >= 0 else b""
                if raw.endswith(b"\r\n"):
                    raw = raw[:-2]
                elif raw.endswith(b"\n") or raw.endswith(b"\r"):
                    raw = raw[:-1]
            if isinstance(value, dict):
                raw, w = decode_stream(raw, value.get("Filter") or value.get("F"), value.get("DecodeParms") or value.get("DP"))
                self.warnings.extend(w)
            stream_bytes = raw
        obj = PdfObject(objnum, gen, value, stream_bytes)
        self.objects[(objnum, gen)] = obj
        self.obj_by_num[objnum] = obj
        return obj

    def _scan_all_objects(self) -> None:
        self.warnings.append("fell back to scanning all objects (xref missing or unreadable)")
        for m in re.finditer(br"(\d+)\s+(\d+)\s+obj", self.data):
            if (int(m.group(1)), int(m.group(2))) not in self.objects:
                self._read_indirect_at(m.start())
        # try to find a catalog
        for obj in self.objects.values():
            if isinstance(obj.value, dict) and as_name(obj.value.get("Type")) == "Catalog":
                self.trailer.setdefault("Root", ("ref", obj.objnum, obj.gen))

    def get_object(self, objnum: int, gen: int | None = 0) -> PdfObject | None:
        if gen is None:
            return self.obj_by_num.get(objnum)
        obj = self.objects.get((objnum, gen))
        if obj:
            return obj
        return self.obj_by_num.get(objnum)

    def resolve(self, val: Any, depth: int = 0) -> Any:
        if depth > 20:
            return val
        if isinstance(val, tuple) and val[0] == "ref":
            obj = self.get_object(val[1], val[2])
            if obj is None:
                return None
            if obj.stream is not None and isinstance(obj.value, dict):
                return obj
            return self.resolve(obj.value, depth + 1)
        return val

    def resolve_dict(self, val: Any) -> dict[str, Any]:
        v = self.resolve(val)
        if isinstance(v, PdfObject) and isinstance(v.value, dict):
            return v.value
        if isinstance(v, dict):
            return v
        return {}

    def resolve_stream(self, val: Any) -> bytes:
        v = self.resolve(val)
        if isinstance(v, PdfObject):
            return v.stream or b""
        if isinstance(val, tuple) and val[0] == "ref":
            obj = self.get_object(val[1], val[2])
            if obj and obj.stream is not None:
                return obj.stream
        return b""

    def catalog(self) -> dict[str, Any]:
        return self.resolve_dict(self.trailer.get("Root"))

    def pages(self) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []

        def walk(node: Any) -> None:
            d = self.resolve_dict(node)
            if not d:
                return
            typ = as_name(d.get("Type"))
            if typ == "Pages" or "Kids" in d:
                kids = d.get("Kids") or []
                if isinstance(kids, list):
                    for kid in kids:
                        walk(kid)
                return
            if typ == "Page" or "MediaBox" in d or "Contents" in d:
                out.append(d)

        walk(self.catalog().get("Pages"))
        return out


# --- fonts & text -------------------------------------------------------------

def _hex_to_int(s: str) -> int:
    s = s.strip()
    if s.startswith("<") and s.endswith(">"):
        s = s[1:-1]
    s = re.sub(r"\s+", "", s)
    if not s:
        return 0
    return int(s, 16)


def parse_tounicode(data: bytes) -> dict[int, str]:
    text = data.decode("latin-1", "replace")
    mapping: dict[int, str] = {}

    def ucs(hexstr: str) -> str:
        h = re.sub(r"[\s<>]", "", hexstr)
        if len(h) % 2:
            h = "0" + h
        raw = bytes.fromhex(h) if h else b""
        if raw.startswith(b"\xfe\xff"):
            return raw[2:].decode("utf-16-be", "replace")
        if len(raw) == 1:
            return chr(raw[0])
        try:
            return raw.decode("utf-16-be", "replace")
        except Exception:
            return raw.decode("latin-1", "replace")

    for m in re.finditer(
        r"beginbfchar\s*(.*?)\s*endbfchar", text, re.S | re.I
    ):
        for src, dst in re.findall(r"<([0-9A-Fa-f\s]+)>\s*<([0-9A-Fa-f\s]+)>", m.group(1)):
            mapping[_hex_to_int(src)] = ucs(dst)
    for m in re.finditer(
        r"beginbfrange\s*(.*?)\s*endbfrange", text, re.S | re.I
    ):
        body = m.group(1)
        for a, b, dests in re.findall(
            r"<([0-9A-Fa-f\s]+)>\s*<([0-9A-Fa-f\s]+)>\s*\[(.*?)\]", body, re.S
        ):
            start, end = _hex_to_int(a), _hex_to_int(b)
            dest_list = re.findall(r"<([0-9A-Fa-f\s]+)>", dests)
            for i, hx in enumerate(dest_list):
                if start + i <= end:
                    mapping[start + i] = ucs(hx)
        for a, b, c in re.findall(
            r"<([0-9A-Fa-f\s]+)>\s*<([0-9A-Fa-f\s]+)>\s*<([0-9A-Fa-f\s]+)>", body
        ):
            start, end, dest0 = _hex_to_int(a), _hex_to_int(b), ucs(c)
            # increment last code unit
            if dest0:
                base = ord(dest0[-1])
                prefix = dest0[:-1]
                for i in range(end - start + 1):
                    mapping[start + i] = prefix + chr(base + i)
    return mapping


class Font:
    def __init__(self, name: str = "", subtype: str = "", encoding: str = ""):
        self.name = name
        self.subtype = subtype
        self.encoding = encoding
        self.differences: dict[int, str] = {}
        self.tounicode: dict[int, str] = {}
        self.widths: dict[int, float] = {}
        self.missing_width = DEFAULT_CHAR_WIDTH
        self.first_char = 0
        self.last_char = 255
        self.descendant: Font | None = None
        self.wmode_cid = False
        self.readable = True
        self.unreadable_reason = ""
        self.code_width = 1  # 1 or 2 bytes

    def decode_bytes(self, raw: bytes) -> tuple[str, bool, str]:
        """Return (text, ok, reason). ok=False if glyphs could not be mapped."""
        if self.wmode_cid or self.code_width == 2 or self.subtype == "Type0":
            return self._decode_cid(raw)
        chars = []
        missing = 0
        for b in raw:
            ch = self._map_simple(b)
            if ch is None:
                missing += 1
                chars.append("\ufffd")
            else:
                chars.append(ch)
        text = "".join(chars)
        if missing and missing == len(raw):
            return text, False, f"font {self.name or '?'} has no mapping for extracted bytes"
        if missing:
            return text, False, f"font {self.name or '?'} left {missing} unmapped code(s)"
        return text, True, ""

    def _map_simple(self, code: int) -> str | None:
        if code in self.tounicode:
            return self.tounicode[code]
        if code in self.differences:
            return self.differences[code]
        table = WINANSI
        if self.encoding in {"MacRomanEncoding"}:
            table = MACROMAN
        elif self.encoding in {"StandardEncoding"}:
            table = STANDARD_ENCODING
        if code in table:
            return table[code]
        if 32 <= code <= 126:
            return chr(code)
        return None

    def _decode_cid(self, raw: bytes) -> tuple[str, bool, str]:
        chars = []
        missing = 0
        i = 0
        while i < len(raw):
            if i + 1 < len(raw):
                code = (raw[i] << 8) + raw[i + 1]
                width = 2
            else:
                code = raw[i]
                width = 1
            # try 2-byte then 1-byte ToUnicode
            ch = self.tounicode.get(code)
            if ch is None and width == 2:
                ch = self.tounicode.get(raw[i])  # unlikely
            if ch is None:
                missing += 1
                chars.append("\ufffd")
            else:
                chars.append(ch)
            i += width
        text = "".join(chars)
        if not self.tounicode:
            return "", False, f"CID font {self.name or '?'} has no ToUnicode map; glyphs were not guessed"
        if missing:
            return text, False, f"CID font {self.name or '?'} left {missing} unmapped CID(s)"
        return text, True, ""

    def width_of(self, raw: bytes, font_size: float) -> float:
        if self.code_width == 2 or self.subtype == "Type0":
            n = (len(raw) + 1) // 2
            return n * (self.missing_width / 1000.0) * font_size
        total = 0.0
        for b in raw:
            total += self.widths.get(b, self.missing_width)
        return (total / 1000.0) * font_size


def _glyph_name_to_char(name: str) -> str:
    if not name:
        return ""
    if len(name) == 1:
        return name
    # common names
    table = {
        "space": " ", "period": ".", "comma": ",", "hyphen": "-", "minus": "-",
        "colon": ":", "semicolon": ";", "slash": "/", "backslash": "\\",
        "parenleft": "(", "parenright": ")", "bracketleft": "[", "bracketright": "]",
        "quoteleft": "‘", "quoteright": "’", "quotedblleft": "“", "quotedblright": "”",
        "quotedbl": '"', "quotesingle": "'", "endash": "–", "emdash": "—",
        "bullet": "•", "ellipsis": "…", "fi": "fi", "fl": "fl", "ff": "ff",
        "copyright": "©", "registered": "®", "trademark": "™", "dagger": "†",
        "daggerdbl": "‡", "section": "§", "paragraph": "¶", "asterisk": "*",
        "plus": "+", "equal": "=", "underscore": "_", "at": "@", "numbersign": "#",
        "dollar": "$", "percent": "%", "ampersand": "&", "question": "?",
        "exclam": "!", "acute": "´", "grave": "`", "tilde": "~", "asciitilde": "~",
        "asciicircum": "^", "bar": "|", "braceleft": "{", "braceright": "}",
        "less": "<", "greater": ">", "sterling": "£", "yen": "¥", "euro": "€",
        "ae": "æ", "oe": "œ", "AE": "Æ", "OE": "Œ", "ss": "ß", "o": "o",
    }
    if name in table:
        return table[name]
    if name.startswith("uni") and len(name) >= 7:
        try:
            return chr(int(name[3:7], 16))
        except ValueError:
            return ""
    if name.startswith("u") and len(name) >= 5:
        try:
            return chr(int(name[1:], 16))
        except ValueError:
            return ""
    return ""


def load_font(reader: PdfReader, font_obj: Any) -> Font:
    d = reader.resolve_dict(font_obj)
    font = Font()
    font.subtype = as_name(d.get("Subtype")) or ""
    base = as_name(d.get("BaseFont")) or ""
    font.name = base
    enc = d.get("Encoding")
    enc_name = as_name(enc)
    if enc_name:
        font.encoding = enc_name
    enc_dict = reader.resolve_dict(enc) if not enc_name else {}
    if enc_dict:
        font.encoding = as_name(enc_dict.get("BaseEncoding")) or font.encoding or "WinAnsiEncoding"
        diffs = enc_dict.get("Differences") or []
        if isinstance(diffs, list):
            code = 0
            for item in diffs:
                if isinstance(item, tuple) and item[0] == "num":
                    code = int(item[1])
                elif isinstance(item, tuple) and item[0] == "name":
                    ch = _glyph_name_to_char(item[1])
                    font.differences[code] = ch or item[1]
                    code += 1
    tu = d.get("ToUnicode")
    if tu is not None:
        data = reader.resolve_stream(tu)
        if data:
            font.tounicode = parse_tounicode(data)
    font.first_char = int(as_num(d.get("FirstChar"), 0))
    font.last_char = int(as_num(d.get("LastChar"), 255))
    widths = d.get("Widths")
    if isinstance(widths, list):
        for i, w in enumerate(widths):
            font.widths[font.first_char + i] = as_num(w, DEFAULT_CHAR_WIDTH)
    dw = d.get("DW")
    if dw is not None:
        font.missing_width = as_num(dw, DEFAULT_CHAR_WIDTH)
    if font.subtype == "Type0":
        font.code_width = 2
        font.wmode_cid = (as_name(d.get("Encoding")) or "").startswith("Identity")
        desc = d.get("DescendantFonts")
        if isinstance(desc, list) and desc:
            child = load_font(reader, desc[0])
            font.descendant = child
            if not font.tounicode and child.tounicode:
                font.tounicode = child.tounicode
            font.missing_width = child.missing_width or font.missing_width
        if not font.tounicode:
            font.readable = False
            font.unreadable_reason = f"CID font {font.name or '?'} has no ToUnicode map"
    return font


def multiply(m1: list[float], m2: list[float]) -> list[float]:
    a, b, c, d, e, f = m1
    A, B, C, D, E, F = m2
    return [a * A + c * B, b * A + d * B, a * C + c * D, b * C + d * D, a * E + c * F + e, b * E + d * F + f]


def apply_matrix(m: list[float], x: float, y: float) -> tuple[float, float]:
    a, b, c, d, e, f = m
    return a * x + c * y + e, b * x + d * y + f


@dataclass
class RawSpan:
    text: str
    x0: float
    y0: float
    x1: float
    y1: float
    font: str
    size: float
    readable: bool
    reason: str = ""


def extract_page_spans(reader: PdfReader, page: dict[str, Any], form_depth: int = 0) -> tuple[list[RawSpan], dict[str, Any], list[str]]:
    warnings: list[str] = []
    mediabox = page.get("MediaBox") or page.get("CropBox") or [("num", 0), ("num", 0), ("num", 612), ("num", 792)]
    if isinstance(mediabox, list) and len(mediabox) >= 4:
        x_min, y_min = as_num(mediabox[0]), as_num(mediabox[1])
        x_max, y_max = as_num(mediabox[2]), as_num(mediabox[3])
    else:
        x_min = y_min = 0.0
        x_max, y_max = 612.0, 792.0
    width, height = abs(x_max - x_min), abs(y_max - y_min)
    resources = reader.resolve_dict(page.get("Resources"))
    fonts: dict[str, Font] = {}
    font_res = reader.resolve_dict(resources.get("Font")) if resources else {}
    for key, val in font_res.items():
        fonts[key] = load_font(reader, val)

    # record image xobjects as unreadable figure regions later
    xobjects = reader.resolve_dict(resources.get("XObject")) if resources else {}
    image_boxes: list[dict[str, Any]] = []

    contents = page.get("Contents")
    streams: list[bytes] = []
    if isinstance(contents, list):
        for c in contents:
            streams.append(reader.resolve_stream(c))
    elif contents is not None:
        # could be a single ref or already an object
        data = reader.resolve_stream(contents)
        if not data:
            resolved = reader.resolve(contents)
            if isinstance(resolved, PdfObject):
                data = resolved.stream or b""
            elif isinstance(resolved, list):
                for c in resolved:
                    streams.append(reader.resolve_stream(c))
        if data:
            streams.append(data)
    data = b"\n".join(streams)
    tokens = tokenize(data)

    spans: list[RawSpan] = []
    ctm = [1.0, 0.0, 0.0, 1.0, 0.0, 0.0]
    stack: list[list[float]] = []
    text_matrix = [1.0, 0.0, 0.0, 1.0, 0.0, 0.0]
    line_matrix = [1.0, 0.0, 0.0, 1.0, 0.0, 0.0]
    font = Font()
    font_name = ""
    font_size = 12.0
    leading = 0.0
    char_space = 0.0
    word_space = 0.0
    horiz_scale = 1.0
    in_text = False
    operands: list[Any] = []

    def current_font() -> Font:
        return fonts.get(font_name, font)

    def show_text(raw: bytes) -> None:
        nonlocal text_matrix
        fnt = current_font()
        text, ok, reason = fnt.decode_bytes(raw)
        size = abs(font_size)
        w = fnt.width_of(raw, size) + (raw.count(b" ") * word_space) + (max(len(raw) - 1, 0) * char_space)
        w *= horiz_scale
        x0, y0 = apply_matrix(multiply(ctm, text_matrix), 0, 0)
        x1, y1 = apply_matrix(multiply(ctm, text_matrix), w, size)
        # normalize box
        xa, xb = sorted([x0 - x_min, x1 - x_min])
        # y in PDF is from bottom; convert later. Keep as bottom-origin page coords.
        ya, yb = sorted([y0 - y_min, y1 - y_min])
        if text or not ok:
            spans.append(
                RawSpan(
                    text=text if ok or text else "",
                    x0=xa,
                    y0=ya,
                    x1=xb,
                    y1=yb,
                    font=fnt.name or font_name,
                    size=size,
                    readable=ok and bool(text.strip()) or (ok and text == ""),
                    reason=reason if not ok else "",
                )
            )
            if not ok and not reason:
                spans[-1].reason = fnt.unreadable_reason or "unreadable text span"
                spans[-1].readable = False
            if not ok:
                spans[-1].readable = False
        # advance text matrix on x
        text_matrix = multiply(text_matrix, [1, 0, 0, 1, w, 0])

    i = 0
    ntok = len(tokens)
    while i < ntok:
        t = tokens[i]
        if isinstance(t, tuple) and t[0] in {"num", "str", "name"}:
            operands.append(t)
            i += 1
            continue
        if t in {"[", "<<"}:
            val, i = parse_value(tokens, i)
            operands.append(val)
            continue
        op = t[1] if isinstance(t, tuple) and t[0] == "kw" else (t if isinstance(t, str) else "")
        i += 1
        if op == "q":
            stack.append(ctm[:])
        elif op == "Q":
            if stack:
                ctm = stack.pop()
        elif op == "cm" and len(operands) >= 6:
            m = [as_num(x) for x in operands[-6:]]
            ctm = multiply(ctm, m)
        elif op == "BT":
            in_text = True
            text_matrix = [1, 0, 0, 1, 0, 0]
            line_matrix = [1, 0, 0, 1, 0, 0]
        elif op == "ET":
            in_text = False
        elif op == "Tf" and len(operands) >= 2:
            font_name = as_name(operands[-2]) or font_name
            font_size = as_num(operands[-1], font_size)
            fnt = current_font()
            if leading == 0:
                leading = font_size
        elif op == "Tc" and operands:
            char_space = as_num(operands[-1])
        elif op == "Tw" and operands:
            word_space = as_num(operands[-1])
        elif op == "Tz" and operands:
            horiz_scale = as_num(operands[-1], 100.0) / 100.0
        elif op == "TL" and operands:
            leading = as_num(operands[-1])
        elif op == "Tm" and len(operands) >= 6:
            text_matrix = [as_num(x) for x in operands[-6:]]
            line_matrix = text_matrix[:]
        elif op == "Td" and len(operands) >= 2:
            tx, ty = as_num(operands[-2]), as_num(operands[-1])
            text_matrix = multiply(line_matrix, [1, 0, 0, 1, tx, ty])
            line_matrix = text_matrix[:]
        elif op == "TD" and len(operands) >= 2:
            tx, ty = as_num(operands[-2]), as_num(operands[-1])
            leading = -ty
            text_matrix = multiply(line_matrix, [1, 0, 0, 1, tx, ty])
            line_matrix = text_matrix[:]
        elif op == "T*":
            text_matrix = multiply(line_matrix, [1, 0, 0, 1, 0, -leading])
            line_matrix = text_matrix[:]
        elif op == "Tj" and operands:
            s = operands[-1]
            if isinstance(s, tuple) and s[0] == "str":
                show_text(s[1])
        elif op in {"'", '"'} and operands:
            if op == '"' and len(operands) >= 3:
                word_space = as_num(operands[-3])
                char_space = as_num(operands[-2])
            text_matrix = multiply(line_matrix, [1, 0, 0, 1, 0, -leading])
            line_matrix = text_matrix[:]
            s = operands[-1]
            if isinstance(s, tuple) and s[0] == "str":
                show_text(s[1])
        elif op == "TJ" and operands:
            arr = operands[-1] if isinstance(operands[-1], list) else []
            fnt = current_font()
            for item in arr:
                if isinstance(item, tuple) and item[0] == "str":
                    show_text(item[1])
                elif isinstance(item, tuple) and item[0] == "num":
                    adj = as_num(item)
                    dx = -adj / 1000.0 * font_size * horiz_scale
                    text_matrix = multiply(text_matrix, [1, 0, 0, 1, dx, 0])
        elif op == "Do" and operands and form_depth < 3:
            name = as_name(operands[-1])
            xo = xobjects.get(name or "")
            xo_d = reader.resolve_dict(xo)
            subtype = as_name(xo_d.get("Subtype")) if xo_d else ""
            if subtype == "Form":
                # recurse lightly: treat form dict as a page-like object
                try:
                    form_page = dict(xo_d)
                    form_page["Resources"] = xo_d.get("Resources") or page.get("Resources")
                    # Contents is the form stream itself
                    if isinstance(xo, tuple) and xo[0] == "ref":
                        form_page["Contents"] = xo
                    sub, _meta, w = extract_page_spans(reader, form_page, form_depth + 1)
                    spans.extend(sub)
                    warnings.extend(w)
                except Exception as exc:
                    warnings.append(f"form XObject {name} not fully parsed: {exc}")
            elif subtype == "Image":
                # record current CTM as a rough image box; do not invent OCR text
                x0, y0 = apply_matrix(ctm, 0, 0)
                x1, y1 = apply_matrix(ctm, 1, 1)
                image_boxes.append({
                    "x0": min(x0, x1) - x_min,
                    "y0": min(y0, y1) - y_min,
                    "x1": max(x0, x1) - x_min,
                    "y1": max(y0, y1) - y_min,
                    "name": name,
                    "note": "image XObject; text inside the image was not read",
                })
        operands = []

    meta = {
        "page_width": width,
        "page_height": height,
        "media_box": [x_min, y_min, x_max, y_max],
        "image_regions": image_boxes,
        "y_origin": "bottom",
    }
    return spans, meta, warnings


def extract_pdf_stdlib(path: Path) -> dict[str, Any]:
    rec: dict[str, Any] = {
        "backend": "stdlib",
        "path": str(path),
        "pages": [],
        "warnings": [],
        "errors": [],
        "flags": {
            "encrypted": False,
            "empty": False,
            "likely_scan": False,
            "has_image_regions": False,
        },
    }
    try:
        reader = PdfReader(path)
    except Exception as exc:
        rec["errors"].append(f"stdlib PDF reader failed to open file: {exc}")
        rec["flags"]["empty"] = True
        return rec
    rec["warnings"].extend(reader.warnings)
    rec["errors"].extend(reader.errors)
    rec["flags"]["encrypted"] = reader.encrypted
    if reader.encrypted:
        rec["flags"]["empty"] = True
        return rec
    try:
        pages = reader.pages()
    except Exception as exc:
        rec["errors"].append(f"page tree could not be walked: {exc}")
        rec["flags"]["empty"] = True
        return rec
    if not pages:
        rec["errors"].append("no page objects were found")
        rec["flags"]["empty"] = True
        return rec

    out_pages = []
    total_chars = 0
    unreadable = 0
    for idx, page in enumerate(pages, 1):
        try:
            spans, meta, warns = extract_page_spans(reader, page)
        except Exception as exc:
            rec["warnings"].append(f"page {idx} stdlib extract failed: {exc}")
            out_pages.append({
                "page": idx,
                "page_width": 0,
                "page_height": 0,
                "y_origin": "bottom",
                "spans": [],
                "image_regions": [],
                "unreadable": [{"page": idx, "reason": str(exc)}],
            })
            continue
        rec["warnings"].extend(f"page {idx}: {w}" for w in warns)
        norm_spans = []
        page_unread = []
        for s in spans:
            # convert to top-origin for layout
            h = meta["page_height"] or 1.0
            top_y0 = h - s.y1
            top_y1 = h - s.y0
            item = {
                "text": s.text,
                "x0": round(s.x0, 3),
                "y0": round(top_y0, 3),
                "x1": round(s.x1, 3),
                "y1": round(top_y1, 3),
                "font": s.font,
                "size": round(s.size, 3),
                "readable": s.readable,
            }
            if not s.readable:
                item["reason"] = s.reason or "unreadable span"
                page_unread.append({
                    "page": idx,
                    "bbox": [item["x0"], item["y0"], item["x1"], item["y1"]],
                    "reason": item["reason"],
                    "raw_preview": s.text[:80],
                })
                unreadable += 1
            else:
                total_chars += len(s.text.strip())
            if s.text or not s.readable:
                norm_spans.append(item)
        image_regions = []
        for im in meta.get("image_regions") or []:
            h = meta["page_height"] or 1.0
            image_regions.append({
                "page": idx,
                "bbox": [
                    round(im["x0"], 3),
                    round(h - im["y1"], 3),
                    round(im["x1"], 3),
                    round(h - im["y0"], 3),
                ],
                "reason": im.get("note") or "image region; text not extracted",
            })
            rec["flags"]["has_image_regions"] = True
        out_pages.append({
            "page": idx,
            "page_width": meta["page_width"],
            "page_height": meta["page_height"],
            "y_origin": "top",
            "spans": norm_spans,
            "image_regions": image_regions,
            "unreadable": page_unread,
        })

    rec["pages"] = out_pages
    rec["flags"]["page_count"] = len(out_pages)
    rec["flags"]["empty"] = total_chars < 40
    if out_pages and total_chars / max(len(out_pages), 1) < 80:
        rec["flags"]["likely_scan"] = True
        rec["warnings"].append("text layer is very thin; this may be a scanned PDF. Do not invent text.")
    if unreadable:
        rec["warnings"].append(f"{unreadable} span(s) could not be decoded and were marked unreadable")
    return rec


if __name__ == "__main__":
    import json
    import sys
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else None
    if not target:
        raise SystemExit("usage: pdf_stdlib.py FILE.pdf")
    print(json.dumps(extract_pdf_stdlib(target), ensure_ascii=False, indent=2)[:4000])
