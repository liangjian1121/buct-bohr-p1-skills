#!/usr/bin/env python3
"""Apply agent- or user-provided translations onto the alignment.

Accepts a JSON object/list with unit_id and target (and optional target_status,
notes). Restores %%KEEP%% placeholders if the provided text still contains them.
Re-writes bilingual.md. Does not invent missing translations.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from common import load_json, write_json  # noqa: E402
from draft_alignment import bilingual_markdown  # noqa: E402
from protect_spans import restore  # noqa: E402


def index_translations(data: Any) -> dict[str, dict[str, Any]]:
    rows: list[Any]
    if isinstance(data, dict):
        if "units" in data and isinstance(data["units"], list):
            rows = data["units"]
        elif "translations" in data and isinstance(data["translations"], list):
            rows = data["translations"]
        else:
            rows = [{"unit_id": k, "target": v} for k, v in data.items() if isinstance(v, str)]
    elif isinstance(data, list):
        rows = data
    else:
        rows = []
    out: dict[str, dict[str, Any]] = {}
    for item in rows:
        if not isinstance(item, dict):
            continue
        uid = str(item.get("unit_id") or item.get("id") or "").strip()
        if not uid:
            continue
        out[uid] = item
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description="Merge translations into alignment.json")
    parser.add_argument("--work-dir", default="/app/work")
    parser.add_argument("--output-dir", default="/app/output")
    parser.add_argument("--translations", required=True, help="JSON file of unit translations")
    args = parser.parse_args()
    work_dir = Path(args.work_dir)
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    alignment = load_json(work_dir / "alignment.json", optional=True) or load_json(work_dir / "units.json", optional=True) or {}
    units = alignment.get("units") or []
    trans_path = Path(args.translations)
    try:
        provided = index_translations(load_json(trans_path, optional=False))
    except (FileNotFoundError, ValueError, OSError, UnicodeDecodeError) as exc:
        print(f"translations file could not be read ({exc}); no units were changed", file=sys.stderr)
        provided = {}
    except Exception as exc:  # includes json.JSONDecodeError
        print(f"translations file is not usable ({type(exc).__name__}: {exc}); no units were changed", file=sys.stderr)
        provided = {}
    applied = 0
    for unit in units:
        item = provided.get(unit.get("unit_id"))
        if not item:
            continue
        target = item.get("target")
        if target is None:
            continue
        target = str(target)
        if "%%KEEP:" in target:
            target = restore(target, unit.get("protected_spans") or [])
        unit["target"] = target
        status = item.get("target_status")
        if status:
            unit["target_status"] = status
        elif unit.get("type") == "formula":
            unit["target_status"] = "copied"
        else:
            unit["target_status"] = "translated" if target.strip() else "pending"
        if item.get("notes"):
            notes = unit.get("notes") or []
            extra = item["notes"] if isinstance(item["notes"], list) else [str(item["notes"])]
            for n in extra:
                if n not in notes:
                    notes.append(n)
            unit["notes"] = notes
        if item.get("rationale"):
            unit["rationale"] = item.get("rationale")
        applied += 1

    alignment["units"] = units
    alignment["translated_count"] = sum(
        1 for u in units if (u.get("target") or "").strip() and u.get("target_status") != "pending"
    )
    alignment["pending_count"] = sum(
        1 for u in units if u.get("target_status") == "pending" or not (u.get("target") or "").strip()
    )
    write_json(work_dir / "alignment.json", alignment)
    write_json(output_dir / "alignment.json", alignment)
    md = bilingual_markdown(units, alignment.get("direction") or {}, alignment.get("case_id") or "")
    from common import write_text
    write_text(work_dir / "bilingual.md", md)
    write_text(output_dir / "bilingual.md", md)
    print(f"applied translations to {applied} unit(s); pending={alignment['pending_count']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
