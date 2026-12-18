"""Benchmark reports received over authenticated agent chat."""

import json
import logging
from pathlib import Path

from .catalog import validate_report
from .market import ADDRESS

REPORTS = Path("out/scout/reports")
KEYS = {"agent", "claim", "passed", "checks", "fix_first"}


def extract(text: str, *, keys=KEYS) -> dict | None:
    """Allow prose and Markdown fences around a single report."""
    decoder = json.JSONDecoder()
    report = None
    offset = 0
    while (start := text.find("{", offset)) != -1:
        try:
            obj, offset = decoder.raw_decode(text, start)
        except json.JSONDecodeError:
            offset = start + 1
            continue
        if keys <= obj.keys():
            if report is not None:
                raise ValueError("Expected only one report")
            report = obj
    return report


def report_path(report: dict) -> Path:
    validate_report(report, "Benchmark")
    if not ADDRESS.fullmatch(report["agent"]):
        raise ValueError("Invalid agent address")
    if report.get("requested_by", "buyer") not in ("owner", "buyer"):
        raise ValueError("requested_by must be owner or buyer")
    required = [c for c in report["checks"] if c["required"]]
    if not required or report["passed"] != all(c["passed"] is True for c in required):
        raise ValueError("Missing or inconsistent required checks")
    return REPORTS / f"{report['agent']}.json"


def load_reports() -> tuple[dict[str, dict], set[str]]:
    skipped = set()
    reports = {}
    for path in REPORTS.glob("*.json"):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if report_path(data) != path:
                raise ValueError("Wrong report filename")
            reports[data["agent"]] = data
        except (OSError, ValueError, TypeError, RecursionError) as error:
            skipped.add(path.stem)
            logging.getLogger(__name__).warning("Ignoring invalid report %s: %s", path, error)
    return reports, skipped


def indexes(entries, reports):
    by_address = {e["agent"]: e for e in entries}
    by_name = {e["name"].casefold(): e for e in entries}
    for address, report in reports.items():
        evidence = {
            "agent": address,
            "report": str(REPORTS / f"{address}.json"),
            "report_data": report,
            "probe_data": by_address.get(address, {}).get("probe_data"),
        }
        by_address[address] = evidence
        for label in (report["claim"], report.get("name")):
            if label:
                by_name[label.casefold()] = evidence

    return by_address, by_name


def join(listings, entries, reports, rejected=()):
    by_address, by_name = indexes(entries, reports)
    rows = []
    for listing in listings:
        row = listing.copy()
        if not row["agent"]:
            named = by_name.get(row["name"].casefold())
            if named:
                row["agent"] = named["agent"]
        entry = by_address.get(row["agent"])
        if entry:
            for key in ("report", "report_data", "probe_data"):
                row[key] = entry[key]
        elif row["agent"] in rejected:
            # Never reintroduce a rejected agent as an untested listing.
            continue
        rows.append(row)
    return rows
