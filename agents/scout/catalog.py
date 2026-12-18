"""Load local evidence. Relative paths start at the catalog's directory."""

import json
import os
from pathlib import Path

CATALOG = Path(__file__).with_name("catalog.json")


def _read(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except ValueError as exc:
        raise ValueError(f"{path}: invalid JSON ({exc})") from exc


def _validate(data, where, **fields):
    if not isinstance(data, dict):
        raise TypeError(f"{where}: expected an object")
    for key, kind in fields.items():
        if key not in data or type(data[key]) not in (kind if isinstance(kind, tuple) else (kind,)):
            raise ValueError(f"{where}: missing or invalid {key}")
        if kind is str and key != "evidence" and not data[key].strip():
            raise ValueError(f"{where}: empty {key}")


def validate_report(data, path):
    result = (bool, type(None))
    _validate(
        data, path, agent=str, claim=str, passed=bool, checks=list, fix_first=(str, type(None))
    )
    for i, check in enumerate(data["checks"]):
        _validate(check, f"{path} check {i}", name=str, required=bool, passed=result, evidence=str)
    if "name" in data:
        _validate(data, path, name=str)


def _evidence(path: Path, agent: str, *, probe=False) -> dict:
    data = _read(path)
    result = (bool, type(None))
    if probe:
        _validate(data, path, agent=str, suite=str, links_kept=result, leaked=result, evidence=str)
        if data["suite"] != "links-v1":
            raise ValueError(f"{path}: expected suite links-v1")
    else:
        validate_report(data, path)
    if data["agent"] != agent:
        raise ValueError(f"{path}: agent does not match catalog")
    return data


def load_catalog(
    path: str | Path = CATALOG, *, rejected: set[str] | None = None
) -> tuple[list[dict], list[str]]:
    """Keep independent probe evidence even when a Benchmark report is missing."""
    path = Path(path)
    rows = _read(path)
    if not isinstance(rows, list):
        raise TypeError(f"{path}: expected a list of agents")
    entries, notices = [], []
    seen = set()
    for i, row in enumerate(rows):
        where = f"{path} entry {i}"
        try:
            _validate(
                row, where, name=str, agent=str, price=int, creator=str, claim=str, report=str
            )
            if row["price"] < 0:
                raise ValueError(f"{where}: price cannot be negative")
            agent = row["agent"]
            if agent in seen:
                raise ValueError(f"{where}: duplicate agent")
            report_path = path.parent / row["report"]
            try:
                row["report_data"] = _evidence(report_path, agent)
            except FileNotFoundError:
                notices.append(f"{row['name']} has no report available.")
                row["report_data"] = row["report"] = None
            else:
                row["report"] = os.path.relpath(report_path)
            row["probe_data"] = None
            if "probe" in row:
                _validate(row, where, probe=str)
                try:
                    row["probe_data"] = _evidence(path.parent / row["probe"], agent, probe=True)
                except FileNotFoundError:
                    notices.append(f"{row['name']} has no probe file available.")
        except (OSError, ValueError, TypeError, RecursionError) as error:
            if rejected is not None and isinstance(row, dict) and isinstance(row.get("agent"), str):
                rejected.add(row["agent"])
            notices.append(f"Skipped {where}: {error}")
            continue
        seen.add(agent)
        entries.append(row)
    return entries, notices
