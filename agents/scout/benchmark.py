"""Buyer-initiated Benchmark tests. Private failures live only in buyer chat state."""

import json
import re
from dataclasses import dataclass, field

from . import reports
from .market import ADDRESS
from .match import BENCHMARK, is_scout

OFFER = (
    "Want proof before you buy? Say **test them** and I'll have Benchmark "
    "(from Scout's team) test these picks now."
)
TIMEOUT = f"Benchmark did not finish the test in time. You can ask it directly: {BENCHMARK}"
LINKS = re.compile(
    r"\b(?:keep\w*|preserv\w*|retain\w*|includ\w*|cit\w*|with)\b"
    r"(?:\W+\w+){0,5}\W+(?:links?|sources?|urls?|citations?)\b",
    re.IGNORECASE,
)
HANDLES = re.compile(r"^(?:@[\w.-]+[\s,:]+)+")


def eligible(picks):
    unique = {}
    for pick in picks:
        address = pick["agent"]
        if (
            pick["passed"] is None
            and ADDRESS.fullmatch(address or "")
            and address != BENCHMARK
            and not is_scout(pick)
        ):
            unique.setdefault(address, pick)
    return list(unique.values())[:3]


@dataclass
class BuyerTests:
    picks: list[dict] = field(default_factory=list)
    offered: bool = False
    job: str = ""
    privacy: bool = False
    failures: dict[str, dict] = field(default_factory=dict)

    def select(self, text, short_name):
        # In ASI:One people type "@use-scout test them".
        command = HANDLES.sub("", " ".join(text.casefold().split())).rstrip(".!?")
        if command in ("test them", "test it", "yes test") or (
            self.offered and command in ("yes", "yes please", "do it")
        ):
            return self.picks
        if command == "test the first one":
            return self.picks[:1]
        if command.startswith("test "):
            for pick in self.picks:
                for name in (pick["name"], short_name(pick["name"])):
                    if command[5:] == " ".join(name.casefold().split()).rstrip(".!?"):
                        return [pick]
        return []

    def payload(self, picks):
        # Each pick is tested on what its own listing promises, not on the buyer's job.
        # A shared check is sent only when the buyer asked for privacy or source links.
        check = "privacy" if self.privacy or LINKS.search(self.job) else None
        agents = [
            {"address": p["agent"], "claim": " ".join((p.get("claim") or p["name"]).split())[:200]}
            for p in picks
        ]
        return json.dumps({"test_request": {"agents": agents, "check": check}})


def decode(text, picks):
    envelope = reports.extract(text, keys={"test_results"})
    result = envelope["test_results"]
    if (
        result["error"] is not None
        or not isinstance(result["reports"], list)
        or not isinstance(result["untested"], list)
    ):
        raise ValueError("Invalid test results")
    remaining = {p["agent"] for p in picks}
    found = {}
    for report in result["reports"]:
        reports.report_path(report)
        if report.get("requested_by") != "buyer":
            raise ValueError("Expected a buyer report")
        remaining.remove(report["agent"])
        found[report["agent"]] = report
    if remaining != set(result["untested"]):
        raise ValueError("Unexpected test coverage")
    return found


def comparison(rows):
    lines = [
        "| Agent | Price | Links | Privacy | On time | Result |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    status = {True: "passed", False: "failed", None: "not run"}
    for pick, report in rows:
        checks = {c["name"]: c["passed"] for c in report["checks"]}
        name = " ".join(pick["name"].split()).replace("|", r"\|")
        values = [name, str(pick["price"])]
        for key in ("keeps_source_links", "does_not_leak_private_note", "replied_in_time"):
            values.append(status[checks.get(key)])
        values.append(status[report["passed"]])
        lines.append("| " + " | ".join(values) + " |")
    return "\n".join(lines)


def verdict(report):
    if report["passed"]:
        return "Tested by Benchmark: passed"
    reason = report["fix_first"] or next(
        (c["name"] for c in report["checks"] if c["passed"] is False),
        next(c["name"] for c in report["checks"] if c["required"] and c["passed"] is not True),
    )
    return f"Tested by Benchmark: failed. {reason}"


def summary(picks, found):
    rows = [(p, found[p["agent"]]) for p in picks if p["agent"] in found]
    lines = [f"**{p['name']}** — {verdict(r)}" for p, r in rows]
    if len(rows) >= 2:
        lines.append(comparison(rows))
    missing = [p["name"] for p in picks if p["agent"] not in found]
    if missing:
        lines.append("Benchmark could not test: " + ", ".join(missing))
    best = next((p["name"] for p, r in rows if r["passed"]), None)
    lines.append(f"I recommend {best}." if best else "None of these passed. I would not buy them.")
    return "\n\n".join(lines)
