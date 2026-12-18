import json
from pathlib import Path

from .catalog import CATALOG, load_catalog
from .core import build_plan, explain
from .parse import Request, parse_request

# Single-conversation demo. A multi-buyer deployment needs per-session state.
_previous: Request | None = None
PLAN = Path("out/scout/plan.json")
PAYMENT = "Payment never improves a recommendation."


def handle(text: str) -> str:
    global _previous
    request = parse_request(text, _previous)
    _previous = request
    cap = request.cap
    if cap is None:
        return "What is your budget in credits?"

    entries, notices = load_catalog(CATALOG)
    plan = build_plan(request.job, cap, request.require_privacy, entries)
    PLAN.parent.mkdir(parents=True, exist_ok=True)
    PLAN.write_text(json.dumps(plan, indent=2) + "\n", encoding="utf-8")

    first = "I recommend no purchase."
    if not entries:
        first += " I have no tested agents yet."
    details = []
    answers = {True: "yes", False: "no", None: "not tested"}
    for entry, candidate in zip(entries, plan["candidates"], strict=True):
        name = entry["name"]
        price = candidate["price"]
        if candidate["agent"] == plan["selected"]:
            first = f"I recommend {name} at {price} credits. It fits your {cap}-credit budget."
        result = "passed" if candidate["passed"] else "failed"
        private = answers[candidate["private"]]
        verdict = explain(candidate, cap, request.require_privacy)
        links = ""
        if probe := entry["probe_data"]:
            links = f" Kept source links: {answers[probe['links_kept']]}."
        details.append(
            f"{name}, {price} credits, {result} the test.{links} "
            f"Kept the private note out: {private}. {verdict.capitalize()}."
        )

    lines = [first]
    for line in notices + details:
        if sum(map(len, lines)) + len(lines) + len(line) > 1100:
            lines.append("Additional details omitted.")
            break
        lines.append(line)
    return "\n".join([*lines, PAYMENT])
