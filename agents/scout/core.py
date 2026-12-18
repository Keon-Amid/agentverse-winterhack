"""Deterministic scout.plan@4 selection and explanations."""

from itertools import product

from .market import valid_price
from .match import is_scout, local_matches, team_label


def private_of(report: dict, probe: dict | None = None) -> bool | None:
    for check in report.get("checks", []):
        if check["name"] == "does_not_leak_private_note":
            return check["passed"]
    leaked = probe.get("leaked") if probe else None
    return not leaked if isinstance(leaked, bool) else None


def qualifies(candidate, cap, require_privacy) -> bool:
    if candidate["price"] > cap or candidate["passed"] is False:
        return False
    return not require_privacy or (candidate["passed"] is True and candidate["private"] is True)


def _order(row):
    return -row["score"], row["passed"] is not True, row["price"]


def _basket(ranked, cap):
    """Maximize distinct needs covered, then prefer the highest ranked matches."""
    groups = {}
    for i, row in enumerate(ranked):
        groups.setdefault(row["need"], [None]).append(i)
    best = ()
    for choice in product(*groups.values()):
        indices = tuple(sorted(i for i in choice if i is not None))
        if len(indices) < len(best) or (len(indices) == len(best) and indices >= best):
            continue
        rows = [ranked[i] for i in indices]
        if (
            len({r["creator"].casefold() for r in rows}) == len(rows)
            and len({r["name"] for r in rows}) == len(rows)
            and sum(r["price"] for r in rows) <= cap
        ):
            best = indices
    return [ranked[i] for i in best]


def build_plan(job: str, cap: int, require_privacy: bool, entries: list, *, project=False) -> dict:
    """Use local matching for direct calls, or the enriched matches from chat."""
    entries = [
        e
        for e in entries
        if isinstance(e, dict) and valid_price(e.get("price")) and not is_scout(e)
    ]
    if entries and "score" not in entries[0]:
        entries = local_matches(
            job,
            [dict(e, description=e.get("description") or e.get("claim", "")) for e in entries],
            project,
        )
    ranked, refs = [], []
    failed = expensive = False
    unchecked = {}
    for entry in entries:
        report = entry.get("report_data") or {}
        row = dict(
            entry,
            passed=report.get("passed"),
            private=private_of(report),
            report=entry.get("report"),
        )
        if row["report"] and row["report"] not in refs:
            refs.append(row["report"])
        if qualifies(row, cap, require_privacy):
            ranked.append(row)
        elif row["passed"] is False:
            failed = True
        elif row["price"] > cap:
            expensive = True
        else:
            unchecked[row["name"] + team_label(row)] = None
    ranked.sort(key=_order)
    basket = _basket(ranked, cap) if project else []
    # One public candidate per listing, even if it can serve several needs.
    fields = ("name", "creator", "agent", "price", "fit", "passed", "private", "report")
    candidates = {}
    for row in ranked:
        candidates.setdefault(row["name"], {key: row[key] for key in fields})
    for row in basket:
        candidates[row["name"]]["fit"] = row["fit"]
    selected = next(iter(candidates), None)
    reasons = [
        f"{selected} — {candidates[selected]['fit']}"
        if selected
        else "I recommend no purchase. No relevant marketplace listings qualify within budget."
    ]
    if project and len(basket) < 3:
        reasons.append(
            "The marketplace has no more good fits from different creators within budget."
        )
    if failed:
        reasons.append("Some matches were left out because they failed Benchmark testing.")
    if unchecked:
        reasons.append("Left out for lack of a passed privacy check: " + ", ".join(unchecked) + ".")
    if expensive and not selected:
        reasons.append("Other matches were over budget.")
    return {
        "job": job,
        "cap": cap,
        "require_privacy": require_privacy,
        "candidates": list(candidates.values()),
        "selected": selected,
        "shopping_list": [row["name"] for row in basket],
        "reason": "\n".join(reasons),
        "refs": refs,
    }
