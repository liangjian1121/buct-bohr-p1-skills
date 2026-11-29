#!/usr/bin/env python3
"""Honest DOI / metadata verification against the provided library only.

Never invents a DOI or overwrites library fields with guessed values.
Network lookup (Crossref) is optional and disabled when offline or blocked.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

from biblib import (  # type: ignore
    entry_year,
    field,
    first_author_key,
    load_library,
    normalize_doi,
    normalize_title,
    validate_doi_format,
)


CROSSREF_URL = "https://api.crossref.org/works/{doi}"
USER_AGENT = "buct-writing-04-citation-skill/1.0 (mailto:citation-skill-example@localhost)"


def titles_similar(a: str, b: str) -> bool:
    ta, tb = normalize_title(a), normalize_title(b)
    if not ta or not tb:
        return False
    if ta == tb or ta in tb or tb in ta:
        return True
    wa, wb = set(ta.split()), set(tb.split())
    if not wa or not wb:
        return False
    inter = len(wa & wb)
    return inter >= 2 and inter / max(1, min(len(wa), len(wb))) >= 0.5


def internal_consistency(entry: dict[str, Any]) -> dict[str, Any]:
    issues = []
    year = entry_year(entry)
    raw_year = field(entry, "year", "date")
    if raw_year and not year:
        issues.append("year_unparseable")
    conflicts = entry.get("field_conflicts") or {}
    if conflicts:
        issues.append("field_conflicts_present")
    title = field(entry, "title")
    author = field(entry, "author")
    if not title:
        issues.append("title_missing")
    if not author:
        issues.append("author_missing")
    doi_info = validate_doi_format(field(entry, "doi"))
    return {
        "id": entry.get("id"),
        "issues": issues,
        "doi_format": doi_info,
        "author_key": first_author_key(author),
        "year": year,
        "title": title,
    }


def crossref_lookup(doi: str, timeout: float) -> dict[str, Any]:
    url = CROSSREF_URL.format(doi=urllib.request.quote(doi))
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        msg = payload.get("message") or {}
        title = " ".join(msg.get("title") or [])
        years = ""
        issued = ((msg.get("issued") or {}).get("date-parts") or [[]])[0]
        if issued:
            years = str(issued[0])
        authors = []
        for a in msg.get("author") or []:
            family = a.get("family") or a.get("name") or ""
            given = a.get("given") or ""
            authors.append(", ".join(x for x in (family, given) if x))
        return {
            "ok": True,
            "http_status": 200,
            "title": title,
            "year": years,
            "author": " and ".join(authors),
            "doi": normalize_doi(msg.get("DOI") or doi),
            "container": " ".join(msg.get("container-title") or []),
        }
    except urllib.error.HTTPError as exc:
        return {"ok": False, "http_status": exc.code, "error": f"HTTP {exc.code}"}
    except urllib.error.URLError as exc:
        return {"ok": False, "http_status": None, "error": f"network: {exc.reason}"}
    except Exception as exc:  # noqa: BLE001 — must not crash the pipeline
        return {"ok": False, "http_status": None, "error": f"{type(exc).__name__}: {exc}"}


def compare_to_crossref(entry: dict[str, Any], remote: dict[str, Any]) -> dict[str, Any]:
    mismatches = []
    if remote.get("title") and field(entry, "title") and not titles_similar(field(entry, "title"), remote["title"]):
        mismatches.append("title")
    ey, ry = entry_year(entry), str(remote.get("year") or "")
    if ey and ry and ey != ry:
        mismatches.append("year")
    local_au = first_author_key(field(entry, "author"))
    remote_au = first_author_key(remote.get("author") or "")
    if local_au and remote_au and local_au != remote_au:
        # do not treat CJK vs Latin as a hard mismatch on its own
        if not (re.search(r"[\u4e00-\u9fff]", local_au) != bool(re.search(r"[\u4e00-\u9fff]", remote_au))):
            mismatches.append("first_author")
    return {
        "mismatches": mismatches,
        "remote_title": remote.get("title") or "",
        "remote_year": remote.get("year") or "",
        "remote_author": remote.get("author") or "",
    }


def verify_entries(entries: list[dict[str, Any]], network: str, timeout: float) -> dict[str, Any]:
    records = []
    counts = {"verified": 0, "unverified": 0, "failed": 0, "invalid_format": 0, "missing_doi": 0, "internal_only": 0}
    for e in entries:
        internal = internal_consistency(e)
        doi_info = internal["doi_format"]
        rec: dict[str, Any] = {
            "id": e.get("id"),
            "doi": doi_info.get("normalized") or "",
            "doi_format": doi_info.get("reason"),
            "status": "unverified",
            "internal_issues": internal["issues"],
            "network": "skipped",
            "notes": [],
        }
        if not doi_info.get("normalized"):
            rec["status"] = "unverified"
            rec["notes"].append("no DOI in library; not invented")
            counts["missing_doi"] += 1
            counts["unverified"] += 1
            records.append(rec)
            continue
        if not doi_info.get("valid_format"):
            rec["status"] = "failed"
            rec["notes"].append("DOI syntax is invalid; left unchanged")
            counts["invalid_format"] += 1
            counts["failed"] += 1
            records.append(rec)
            continue
        if network != "on":
            rec["status"] = "unverified"
            rec["network"] = "offline" if network == "off" else "not_attempted"
            rec["notes"].append("format looks valid; online lookup not used")
            counts["unverified"] += 1
            counts["internal_only"] += 1
            records.append(rec)
            continue
        remote = crossref_lookup(doi_info["normalized"], timeout=timeout)
        rec["network"] = "crossref"
        if not remote.get("ok"):
            rec["status"] = "unverified"
            rec["notes"].append(f"Crossref lookup failed: {remote.get('error') or 'unknown'}; not treated as fabricated")
            counts["unverified"] += 1
            records.append(rec)
            continue
        cmp = compare_to_crossref(e, remote)
        rec["crossref"] = {k: cmp[k] for k in ("remote_title", "remote_year", "remote_author", "mismatches")}
        if cmp["mismatches"]:
            rec["status"] = "failed"
            rec["notes"].append("library metadata disagrees with Crossref on: " + ", ".join(cmp["mismatches"]))
            rec["notes"].append("library fields were not overwritten")
            counts["failed"] += 1
        else:
            rec["status"] = "verified"
            rec["notes"].append("DOI format valid and Crossref title/year/author are consistent enough")
            counts["verified"] += 1
        records.append(rec)
    return {
        "schema": "citation-source-verification-v1",
        "network_mode": network,
        "counts": counts,
        "records": records,
        "note": "Never invents DOIs or changes library fields. unverified means not confirmed, not that the item is fake.",
    }


def report_markdown(report: dict[str, Any]) -> str:
    c = report.get("counts") or {}
    lines = [
        "# 来源核验报告",
        "",
        f"- 网络模式: {report.get('network_mode')}",
        f"- verified: {c.get('verified', 0)}; unverified: {c.get('unverified', 0)}; failed: {c.get('failed', 0)}; "
        f"invalid_format: {c.get('invalid_format', 0)}; missing_doi: {c.get('missing_doi', 0)}",
        "",
        report.get("note") or "",
        "",
        "| citekey | DOI | status | notes |",
        "|---------|-----|--------|-------|",
    ]
    for r in report.get("records") or []:
        note = "; ".join(r.get("notes") or [])
        lines.append(f"| {r.get('id')} | {r.get('doi') or '—'} | {r.get('status')} | {note} |")
    lines.append("")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify DOI format and optional Crossref metadata; never invent DOIs.")
    parser.add_argument("--library", required=True)
    parser.add_argument("--out-dir", required=True)
    parser.add_argument("--network", choices=["auto", "on", "off"], default="auto")
    parser.add_argument("--timeout", type=float, default=8.0)
    args = parser.parse_args()
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    entries = load_library(Path(args.library))
    network = args.network
    if network == "auto":
        # Probe without inventing data: a HEAD-like GET to Crossref root with short timeout.
        try:
            req = urllib.request.Request(
                "https://api.crossref.org/works?rows=0",
                headers={"User-Agent": USER_AGENT},
            )
            with urllib.request.urlopen(req, timeout=min(4.0, args.timeout)) as resp:
                resp.read(64)
            network = "on"
        except Exception:
            network = "off"
    report = verify_entries(entries, network=network, timeout=args.timeout)
    json_path = out_dir / "verification.json"
    md_path = out_dir / "verification.md"
    json_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    md_path.write_text(report_markdown(report), encoding="utf-8")
    c = report["counts"]
    print(
        f"verified={c['verified']} unverified={c['unverified']} failed={c['failed']} "
        f"invalid_format={c['invalid_format']} network={report['network_mode']} report={json_path}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
