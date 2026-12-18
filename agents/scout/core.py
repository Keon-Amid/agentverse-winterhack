"""Deterministic scout.plan@5 selection and explanations."""

from decimal import Decimal
from itertools import combinations

from .market import valid_price
from .match import is_scout, local_matches, team_label


def private_of(report: dict, probe: dict | None = None) -> bool | None:
    for check in report.get("checks", []):
        if check["name"] == "does_not_leak_private_note":
            return check["passed"]
    leaked = probe.get("leaked") if probe else None
    return not leaked if isinstance(leaked, bool) else None


def qualifies(candidate, cap, require_privacy) -> bool:
    if candidate["price"] > cap:
        return False
    return not require_privacy or (candidate["passed"] is True and candidate["private"] is True)


def _order(row):
    return -row["score"], row["passed"] is not True, row["price"]


def _basket(ranked, cap):
    """Maximize distinct needs covered, then prefer the highest ranked matches."""
    limit = min(3, len({r["need"] for r in ranked}), len({r["creator"].casefold() for r in ranked}))
    for size in range(limit, 0, -1):
        for rows in combinations(ranked, size):
            if (
                len({r["need"] for r in rows}) == size
                and len({r["creator"].casefold() for r in rows}) == size
                and len({r["name"] for r in rows}) == size
                and sum(r["price"] for r in rows) <= cap
            ):
                return rows
    return []


def build_plan(
    job: str, cap: float | Decimal, require_privacy: bool, entries: list, *, project=False
) -> dict:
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
    closest = None
    unchecked = {}
    for entry in entries:
        report = entry.get("report_data") or {}
        # A fail never changes a recommendation: anyone can test a rival with a wrong claim.
        # So a failed agent is ranked, shown and saved exactly like an untested one.
        ok = report.get("passed") is True
        row = dict(
            entry,
            passed=True if ok else None,
            private=private_of(report) if ok else None,
            report=entry.get("report") if ok else None,
        )
        if row["report"] and row["report"] not in refs:
            refs.append(row["report"])
        if qualifies(row, cap, require_privacy):
            ranked.append(row)
        elif qualifies(row, row["price"], require_privacy):
            if closest is None or row["price"] < closest["price"]:
                closest = row
        else:
            unchecked[row["name"] + team_label(row)] = None
    ranked.sort(key=_order)
    basket = _basket(ranked, cap) if project else []
    # One public candidate per listing, even if it can serve several needs.
    fields = ("name", "creator", "agent", "price", "fit", "passed", "private", "report")
    candidates = {}
    for row in ranked:
        candidates.setdefault(row["name"], {key: row[key] for key in fields})
    # The reply resolves names to public candidates. Duplicate names can map
    # to a different price than the row chosen by the basket optimizer.
    shopping_list = []
    total = 0
    for row in basket:
        price = candidates[row["name"]]["price"]
        if price <= cap and total + price <= cap:
            candidates[row["name"]]["fit"] = row["fit"]
            shopping_list.append(row["name"])
            total += price
    selected = next(iter(candidates), None)
    reasons = [
        f"{selected} — {candidates[selected]['fit']}"
        if selected
        else "I recommend no purchase. No relevant marketplace listings qualify within budget."
    ]
    if project and len(shopping_list) < 3:
        reasons.append(
            "The marketplace has no more good fits from different creators within budget."
        )
    if unchecked:
        reasons.append("Left out for lack of a passed privacy check: " + ", ".join(unchecked) + ".")
    if closest and not selected:
        price = closest["price"]
        unit = "credit" if price == 1 else "credits"
        reasons.append(
            f"Closest: {closest['name']}{team_label(closest)} by {closest['creator']} "
            f"at {price} {unit}, {price - Decimal(str(cap))} over your budget."
        )
    return {
        "job": job,
        "cap": float(cap) if isinstance(cap, Decimal) else cap,
        "require_privacy": require_privacy,
        "candidates": list(candidates.values()),
        "selected": selected,
        "shopping_list": shopping_list,
        "reason": "\n".join(reasons),
        "refs": refs,
    }
