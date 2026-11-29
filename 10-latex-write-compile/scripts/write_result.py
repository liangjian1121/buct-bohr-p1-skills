#!/usr/bin/env python3
"""Merge a draft result.json with official output_contract fields from case.json.

Never invent a case_id. Official contract fields are kept even when the draft
omits them; Skill extension fields are added afterwards.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

# Allow running as a script from /skills/weekly-skill/scripts or a local copy.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import load_json, write_merged_result  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Write /app/output/result.json honoring official output_contract fields."
    )
    parser.add_argument("--case", required=True, help="Path to case.json")
    parser.add_argument("--draft", default="", help="Path to a draft result JSON written by the agent or pipeline")
    parser.add_argument("--out", required=True, help="Destination result.json, usually /app/output/result.json")
    args = parser.parse_args()

    draft = {}
    if args.draft:
        try:
            draft = load_json(Path(args.draft), optional=True)
        except Exception as exc:  # noqa: BLE001 — keep going and record the error
            draft = {"errors": [f"draft JSON could not be read: {exc}"]}

    result, warnings = write_merged_result(Path(args.case), draft, Path(args.out))
    print(f"wrote {args.out}")
    for w in warnings:
        print("warning: " + w, file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
