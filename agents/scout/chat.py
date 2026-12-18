"""Buyer chat and per-conversation follow-ups."""

import asyncio
import json
import logging
from dataclasses import replace
from pathlib import Path

from . import github
from .catalog import CATALOG, load_catalog
from .core import build_plan, private_of
from .market import LISTINGS, save_json
from .match import needs, rank, terms
from .parse import Request, parse_request, wants_help

PLAN = Path("out/scout/plan.json")
PAYMENT = "Payment never improves a recommendation."
BENCHMARK = "agent1q2hvhkzsp0vuqpzplln8uptx240zdr3tdy0jmpcwg2nr5jayq6pr5xa5qsc"
TESTING = (
    f"Sellers can earn the Verified badge by passing a test. Message Benchmark {BENCHMARK} "
    'with "Test my agent agent1q... It does X".'
)
HELP = (
    "Hi, I'm Scout. Paste a project description or public GitHub repo for a shopping list, "
    "or tell me your job and budget, for example “I need video captions for 20 credits.” "
    "I compare marketplace listings and flag Benchmark results.\n" + PAYMENT
)
APOLOGY = "Sorry, that request failed. Please try again."
_previous: Request | None = None
_sessions: dict[tuple, Request] = {}


def _load():
    entries, _ = load_catalog(CATALOG)
    listings = json.loads(LISTINGS.read_text(encoding="utf-8"))["listings"]
    by_address = {e["agent"]: e for e in entries}
    by_name = {e["name"]: e for e in entries}
    for row in listings:
        # Never transfer a report to a different known address.
        entry = by_address.get(row["agent"]) if row["agent"] else by_name.get(row["name"])
        if entry:
            for key in ("agent", "report", "report_data", "probe_data"):
                row[key] = entry[key]
    return listings


def _reply(request, plan):
    candidates = {c["name"]: c for c in plan["candidates"]}
    names = plan["shopping_list"] if request.project else list(candidates)[:1]
    picks = [candidates[name] for name in names]
    lines = []
    for c in picks:
        badge = "Verified by Benchmark" if c["passed"] else "Not tested"
        name = " ".join(c["name"].split())[:115]
        creator = " ".join(c["creator"].split())[:35]
        lines.append(f"{name} by {creator}, {c['price']} credits — {badge} — {c['fit']}")
    reasons = plan["reason"].splitlines()
    lines.extend(reasons[1:] if picks else reasons)
    if request.require_privacy and any(c["private"] is None for c in picks):
        lines.append("Private-note handling is untested. Leave sensitive details out.")
    total = sum(c["price"] for c in picks)
    budget = " Using the default 100 credits." if request.default_cap else ""
    lines.append(f"Total {total} credits, {request.cap - total} credits left.{budget}")
    return "\n".join([*lines, TESTING, PAYMENT])


async def respond(text: str, session: tuple | None = None) -> str:
    global _previous
    try:
        if not isinstance(text, str):
            return APOLOGY
        text = text[:4000]
        if wants_help(text):
            return HELP
        previous = _previous if session is None else _sessions.get(session)
        link = github.LINK.search(text)
        # A new repository starts a new project unless we just asked for a job.
        if link and previous and previous.job:
            previous = None
        request = parse_request(github.LINK.sub("", text), previous, repo=bool(link))
        if link:
            description = await github.readme(link[0].rstrip(".,!)"))
            if not description:
                return github.PASTE
            # README numbers and instructions cannot change the buyer's budget.
            request = replace(
                request, job=f"{request.job}\n{description}".strip()[:4000], project=True
            )
        if request.job:
            tasks = needs(request.job)
            # "Video captions" is a single task. A list of deliverables is a project.
            if len(tasks) >= 3 or (len(tasks) == 2 and "video" not in tasks):
                request = replace(request, project=True)
            if request.project and request.cap is None:
                request = replace(request, cap=100, default_cap=True)
        if session is None:
            _previous = request
        else:
            if len(_sessions) >= 512 and session not in _sessions:
                _sessions.pop(next(iter(_sessions)))
            _sessions[session] = request
        if not request.job:
            if request.project:
                return "What are you building? Paste a project description or a public GitHub link."
            return "What job do you need the agent to do?"
        if request.cap is None:
            return "What is your budget in credits?"

        listings = await asyncio.to_thread(_load)
        if request.require_privacy and not terms(request.job):
            matches = [
                dict(r, score=1, need="privacy", fit="tested for private-note handling")
                for r in listings
                if private_of(r.get("report_data") or {}, r.get("probe_data")) is not None
            ]
        else:
            matches = await rank(request.job, listings, request.project)
        plan = build_plan(
            request.job, request.cap, request.require_privacy, matches, project=request.project
        )
        await asyncio.to_thread(save_json, PLAN, plan)
        return _reply(request, plan)
    except Exception:
        logging.getLogger(__name__).exception("Scout request failed")
        return APOLOGY


def handle(text: str) -> str:
    """Synchronous offline entry point. The live protocol awaits respond directly."""
    return asyncio.run(respond(text))
