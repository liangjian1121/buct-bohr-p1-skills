#!/usr/bin/env python3
"""Convert a bibliography between supported formats. Standard library only.

Supported inputs: BibTeX, RIS, EndNote XML, EndNote tagged (.enw), CNKI text, nbib.
Supported outputs: bib, ris, gbt7714, apa. Missing fields are marked, never invented.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from biblib import dump_bibtex, dump_ris, load_library_with_format  # type: ignore
from sync_numbering import format_apa, format_gbt  # type: ignore


def main() -> int:
    parser = argparse.ArgumentParser(description="Convert bibliography formats without inventing fields.")
    parser.add_argument("--input", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--to", choices=["bib", "ris", "gbt7714", "apa"], required=True)
    parser.add_argument("--report", default="", help="Optional sidecar text describing the conversion.")
    args = parser.parse_args()
    src = Path(args.input)
    dest = Path(args.out)
    dest.parent.mkdir(parents=True, exist_ok=True)
    entries, fmt = load_library_with_format(src)
    if not entries:
        dest.write_text("", encoding="utf-8")
        print(f"no entries parsed from {src} (detected={fmt})", file=sys.stderr)
        return 1
    if args.to == "bib":
        text = dump_bibtex(entries)
    elif args.to == "ris":
        text = dump_ris(entries)
    elif args.to == "gbt7714":
        lines = [format_gbt(e, number=i + 1) for i, e in enumerate(entries)]
        text = "\n".join(lines) + "\n"
    else:
        lines = [format_apa(e) for e in entries]
        text = "\n".join(lines) + "\n"
    dest.write_text(text, encoding="utf-8")
    msg = f"parsed {len(entries)} entries as {fmt} from {src}; wrote {args.to} to {dest}"
    print(msg)
    if args.report:
        Path(args.report).write_text(msg + "\n字段缺失已在格式化文本中标注（如有），未编造 DOI 或页码。\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
