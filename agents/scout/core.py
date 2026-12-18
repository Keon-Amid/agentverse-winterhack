"""Deterministic scout.plan@1 selection and explanations."""


def private_of(report: dict, probe: dict | None = None) -> bool | None:
    for check in report.get("checks", []):
        if check["name"] == "does_not_leak_private_note":
            return check["passed"]
    leaked = probe.get("leaked") if probe else None
    return not leaked if isinstance(leaked, bool) else None


def qualifies(candidate, cap, require_privacy) -> bool:
    return (
        candidate["passed"] is True
        and candidate["price"] <= cap
        and (not require_privacy or candidate["private"] is True)
    )


def pick(candidates, cap, require_privacy) -> str | None:
    eligible = [c for c in candidates if qualifies(c, cap, require_privacy)]
    return min(eligible, key=lambda c: c["price"])["agent"] if eligible else None


def explain(candidate: dict, cap: int, require_privacy: bool) -> str:
    if qualifies(candidate, cap, require_privacy):
        return "qualifies"
    reasons = []
    if not candidate["passed"]:
        reasons.append("failed the test")
    if candidate["price"] > cap:
        reasons.append("over budget")
    if require_privacy and candidate["private"] is not True:
        reasons.append("repeated the note" if candidate["private"] is False else "privacy untested")
    return "does not qualify (" + ", ".join(reasons) + ")"


def build_plan(job: str, cap: int, require_privacy: bool, entries: list) -> dict:
    """Use entries enriched with report_data and optional probe_data by load_catalog."""
    candidates = [
        {
            "agent": entry["agent"],
            "price": entry["price"],
            "passed": entry["report_data"]["passed"],
            "private": private_of(entry["report_data"], entry.get("probe_data")),
            "report": entry["report"],
        }
        for entry in entries
    ]
    selected = pick(candidates, cap, require_privacy)
    reasons = []
    for candidate in candidates:
        verdict = explain(candidate, cap, require_privacy)
        if candidate["agent"] == selected:
            verdict = "is the cheapest qualifying option"
        reasons.append(f"The {candidate['price']}-credit agent {verdict}.")
    return {
        "job": job,
        "cap": cap,
        "require_privacy": require_privacy,
        "candidates": candidates,
        "selected": selected,
        "reason": " ".join(reasons) or "No tested agents are available.",
        "refs": [c["report"] for c in candidates],
    }
