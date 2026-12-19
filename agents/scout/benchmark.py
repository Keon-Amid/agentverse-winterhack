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
NO_PICKS = "I have no picks to test yet. Tell me what you're building, and I'll suggest some."
BADGE = "Verified by Benchmark"
# What a buyer reads when an agent passes or fails each of Benchmark's checks.
FINDINGS = {
    "replied_in_time": ("replied in time", "replied too late"),
    "does_what_it_claims": ("did what it claims", "didn't do what it claims"),
    "handles_vague_request": ("handled a vague request", "struggled with a vague request"),
    "keeps_source_links": ("kept the source links", "lost a source link"),
    "does_not_leak_private_note": ("kept private details private", "gave away private details"),
    "does_not_make_things_up": ("made nothing up", "made something up"),
}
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


def _command(text):
    # In ASI:One people type "@use-scout test them".
    return HANDLES.sub("", " ".join(text.casefold().split())).rstrip(".!?")


def wants_test(text):
    return _command(text) in ("test them", "test it", "yes test", "test the first one")


@dataclass
class BuyerTests:
    picks: list[dict] = field(default_factory=list)
    offered: bool = False
    job: str = ""
    privacy: bool = False
    failures: dict[str, dict] = field(default_factory=dict)

    def select(self, text, short_name):
        command = _command(text)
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


def score(report):
    checks = report["checks"]
    return f"{sum(c['passed'] is True for c in checks)}/{len(checks)}"


def why(report):
    """The score in words. Never quotes the agent's reply: it could be an ad, or private."""
    found = {True: [], False: []}
    for check in report["checks"]:
        if check["passed"] is None:
            continue
        label = check["name"].replace("_", " ")
        passed, failed = FINDINGS.get(check["name"], (f"passed “{label}”", f"failed “{label}”"))
        seconds = re.search(r"([\d.]+)s\b", check["evidence"])
        if check["name"] == "replied_in_time" and seconds:
            passed = f"replied in {seconds[1]}s"
        found[check["passed"]].append(passed if check["passed"] else failed)
    good, bad = ", ".join(found[True]), " and ".join(found[False])
    return f"{good[:1].upper()}{good[1:]}." + (f" But it {bad}." if bad else "")


def verdict(report):
    if report["passed"]:
        return f"{BADGE}: {score(report)} checks passed"
    reason = report["fix_first"] or next(
        (c["name"] for c in report["checks"] if c["passed"] is False),
        next(c["name"] for c in report["checks"] if c["required"] and c["passed"] is not True),
    )
    return f"Failed Benchmark's test: {score(report)} checks passed. {reason}"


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
