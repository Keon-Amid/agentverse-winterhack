"""Buyer chat. Marketplace suggestions never enter the plan without a report."""

import asyncio
import json
import logging
import re
from pathlib import Path
from textwrap import shorten

from .catalog import CATALOG, load_catalog
from .core import build_plan, explain
from .market import LISTINGS, save_json
from .match import keywords, overlap, rank, terms
from .parse import Request, parse_request, wants_help

PLAN = Path("out/scout/plan.json")
PAYMENT = "Payment never improves a recommendation."
BENCHMARK = "agent1q2hvhkzsp0vuqpzplln8uptx240zdr3tdy0jmpcwg2nr5jayq6pr5xa5qsc"
TESTING = (
    "I can't vouch for these until Benchmark tests them. Ask the owner to message "
    f'Benchmark at {BENCHMARK} with "Test my agent agent1q... It does X".'
)
HELP = (
    "Hi, I'm Scout. I compare marketplace prices and Benchmark results. "
    "Tell me your job and budget, for example “I need video captions for 20 credits.” "
    "Mention any privacy requirements.\n" + PAYMENT
)
APOLOGY = "Sorry, that request failed. Please try again."
_previous: Request | None = None  # Single-conversation offline handle().
_sessions: dict[tuple, Request] = {}


def _load():
    entries, notices = load_catalog(CATALOG)
    listings = json.loads(LISTINGS.read_text(encoding="utf-8"))["listings"]
    return entries, notices, listings


def _join(entries, listings):
    """Prefer an address. Never transfer a report to a different known address."""
    by_address = {r["agent"]: r for r in listings if r["agent"]}
    by_name = {r["name"]: r for r in listings if not r["agent"]}
    tested_addresses = set()
    tested_names = set()
    for entry in entries:
        row = by_address.get(entry["agent"]) or by_name.get(entry["name"])
        if row:
            entry.update(name=row["name"], price=row["price"], creator=row["creator"])
            if row["agent"]:
                tested_addresses.add(row["agent"])
            else:
                tested_names.add(row["name"])
        entry["description"] = entry["report_data"]["claim"]
    return [
        row
        for row in listings
        if row["agent"] not in tested_addresses
        and (row["agent"] or row["name"] not in tested_names)
    ]


def _tested(entry, candidate, request):
    answers = {True: "yes", False: "no", None: "not tested"}
    result = "passed" if candidate["passed"] else "failed"
    private = answers[candidate["private"]]
    verdict = explain(candidate, request.cap, request.require_privacy)
    links = ""
    if probe := entry["probe_data"]:
        links = f" Kept source links: {answers[probe['links_kept']]}."
    return (
        f"{entry['name']}, {candidate['price']} credits, {result} the test.{links} "
        f"Kept the private note out: {private}. {verdict.capitalize()}."
    )


def _suggestion(job, row):
    description = " ".join(row["description"].split())
    _, shared = overlap(job, row)
    if "voice" in shared and re.search(r"voiceover (?:demo )?script", description, re.IGNORECASE):
        why = "offers a voiceover script, no audio promised"
    else:
        clauses = re.split(r"(?<=[.!?])\s+|[,;]\s+", description)
        clause = max(clauses, key=lambda c: len(terms(c) & shared))
        why = shorten(clause, width=100, placeholder="…")
    return f"{row['name']} by {row['creator']}, {row['price']} credits — {why}"


def _reply(request, plan, entries, matches, notices, has_reports):
    cap = request.cap
    selected = plan["selected"]
    if selected:
        winner = next(e for e in entries if e["agent"] == selected)
        first = (
            f"I recommend {winner['name']} at {winner['price']} credits. "
            f"It fits your {cap}-credit budget and is the cheapest qualifying option."
        )
    else:
        reason = "I have no tested agents yet."
        if entries:
            reason = "No tested match meets all your requirements within budget."
        elif has_reports:
            reason = "No tested agent matches this job."
        first = "I recommend no purchase. " + reason

    pairs = list(zip(entries, plan["candidates"], strict=True))
    pairs.sort(key=lambda pair: (pair[1]["agent"] != selected, pair[1]["price"]))
    tested = [_tested(e, c, request) for e, c in pairs]
    affordable = [r for r in matches if r["price"] <= cap]
    if request.cheapest:
        affordable.sort(key=lambda r: r["price"])
    suggestions = [_suggestion(request.job, row) for row in affordable]
    over = [r["price"] for r in matches + entries if r["price"] > cap]
    tail = []
    if suggestions:
        tail.append(TESTING)
    if over:
        tail.append(f"Over budget: the cheapest such match costs {min(over)} credits.")
    if not matches and not entries:
        tail.append("I found no relevant marketplace listings for this job.")
    tail.append(PAYMENT)

    # Reserve space for each section before adding more results.
    lines = [first]
    if tested:
        lines.extend(["Tested", tested[0]])
    remaining = 1490 - len("\n".join(lines + tail))
    if suggestions:
        remaining -= len("\nNot tested yet\n" + suggestions[0])
    for line in tested[1:]:
        if len(line) + 1 > remaining:
            break
        lines.append(line)
        remaining -= len(line) + 1
    if suggestions:
        lines.extend(["Not tested yet", suggestions[0]])
    for line in suggestions[1:] + notices:
        if len(line) + 1 > remaining:
            break
        lines.append(line)
        remaining -= len(line) + 1
    return "\n".join(lines + tail)


async def respond(text: str, session: tuple | None = None) -> str:
    global _previous
    try:
        if not isinstance(text, str) or len(text) > 8000:
            return APOLOGY
        if wants_help(text):
            return HELP
        previous = _previous if session is None else _sessions.get(session)
        request = parse_request(text, previous)
        if session is None:
            _previous = request
        else:
            if len(_sessions) >= 512 and session not in _sessions:
                _sessions.pop(next(iter(_sessions)))
            _sessions[session] = request
        if not request.job:
            return "What job do you need the agent to do?"
        if request.cap is None:
            return "What is your budget in credits?"

        entries, notices, listings = await asyncio.to_thread(_load)
        untested = _join(entries, listings)
        # Match tested capabilities against the evidence, not broader sales copy.
        relevant = keywords(request.job, entries)
        if request.require_privacy and not terms(request.job):
            relevant = entries
        matches = await rank(request.job, untested)
        plan = build_plan(request.job, request.cap, request.require_privacy, relevant)
        await asyncio.to_thread(save_json, PLAN, plan)
        return _reply(request, plan, relevant, matches, notices, bool(entries))
    except Exception:
        logging.getLogger(__name__).exception("Scout request failed")
        return APOLOGY


def handle(text: str) -> str:
    """Synchronous offline entry point. The live protocol awaits respond directly."""
    return asyncio.run(respond(text))
