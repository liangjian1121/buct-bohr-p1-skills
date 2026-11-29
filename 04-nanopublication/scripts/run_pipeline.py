#!/usr/bin/env python3
"""Run the Nanopublication assertion pipeline from runtime inputs to result.json.

The pipeline reads existing materials only. It does not invent official cases,
assertions, evidence, or source identifiers.
"""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))


def run_step(script: str, argv: list[str]) -> int:
    cmd = [sys.executable, str(SCRIPT_DIR / script), *argv]
    print("+", " ".join(cmd))
    proc = subprocess.run(cmd)
    if proc.returncode != 0:
        print(f"{script} exited with {proc.returncode}", file=sys.stderr)
    return proc.returncode


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the assertion-splitting and evidence-binding pipeline.")
    parser.add_argument("--input-dir", default="/input")
    parser.add_argument("--work-dir", default="/app/work")
    parser.add_argument("--output-dir", default="/app/output")
    parser.add_argument("--overrides", default="", help="Optional reviewed assertions JSON.")
    args = parser.parse_args()

    input_dir = str(Path(args.input_dir))
    work_dir = str(Path(args.work_dir))
    output_dir = str(Path(args.output_dir))
    Path(work_dir).mkdir(parents=True, exist_ok=True)
    Path(output_dir).mkdir(parents=True, exist_ok=True)

    steps = [
        ("prepare_workspace.py", ["--input-dir", input_dir, "--work-dir", work_dir]),
        ("extract_document.py", ["--work-dir", work_dir]),
        ("extract_source_meta.py", ["--work-dir", work_dir, "--case", str(Path(work_dir) / "case.json")]),
        ("segment_units.py", ["--work-dir", work_dir]),
        ("split_assertions.py", ["--work-dir", work_dir] + (["--overrides", args.overrides] if args.overrides else [])),
        ("bind_evidence.py", ["--work-dir", work_dir]),
        ("quality_check.py", ["--work-dir", work_dir]),
        ("export_structures.py", [
            "--work-dir", work_dir,
            "--output-dir", output_dir,
            "--case", str(Path(work_dir) / "case.json"),
        ]),
        ("write_result.py", [
            "--case", str(Path(input_dir) / "case.json"),
            "--draft", str(Path(work_dir) / "result.draft.json"),
            "--out", str(Path(output_dir) / "result.json"),
        ]),
    ]
    # If /input/case.json is missing, fall back to the copied work-dir case, if any.
    if not (Path(input_dir) / "case.json").is_file():
        steps[-1] = (
            "write_result.py",
            [
                "--case", str(Path(work_dir) / "case.json"),
                "--draft", str(Path(work_dir) / "result.draft.json"),
                "--out", str(Path(output_dir) / "result.json"),
            ],
        )

    for script, argv in steps:
        code = run_step(script, argv)
        # Continue after a non-zero step only if later steps can still record failure honestly.
        if code != 0 and script in {"prepare_workspace.py"}:
            return code
    print(f"pipeline finished; see {output_dir}/result.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
