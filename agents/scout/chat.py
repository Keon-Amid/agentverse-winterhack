"""Buyer chat and per-conversation follow-ups."""

import asyncio
import logging
import re
from dataclasses import replace
from datetime import datetime
from http.client import HTTPException
from pathlib import Path

from . import github, market, reports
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
    "Hi, I'm Scout. I compare marketplace listings and flag Benchmark results.\n\n"
    "Paste a project description or public GitHub repo for a shopping list, "
    "or tell me your job and budget, for example “I need video captions for 20 credits.”\n\n"
    + PAYMENT
)
APOLOGY = "Sorry, that request failed. Please try again."
_previous: Request | None = None
_sessions: dict[tuple, Request] = {}
_snapshot: dict | None = None
_reports: dict[str, dict] = {}
_record_lock = asyncio.Lock()


def startup():
    global _snapshot, _reports
    _snapshot = market.load_snapshot(LISTINGS)
    _reports = reports.load_reports()


async def refresh_market(fetcher=market.fetch):
    global _snapshot
    try:
        async with asyncio.timeout(10):
            snapshot = await asyncio.to_thread(market.fetch_snapshot, fetcher)
        await asyncio.to_thread(save_json, market.RUNTIME, snapshot)
        _snapshot = snapshot
    except (OSError, HTTPException, ValueError, TypeError, KeyError, RuntimeError) as error:
        logging.getLogger(__name__).warning("Keeping previous marketplace snapshot: %s", error)


def _load():
    if _snapshot is None:
        startup()
    snapshot = _snapshot
    entries, _ = load_catalog(CATALOG)
    listings = reports.join(snapshot["listings"], entries, _reports.copy())
    return listings, datetime.fromisoformat(snapshot["fetched_at"]).astimezone()


async def _record(text, sender):
    try:
        report = reports.extract(text)
        if report is None:
            return None
        if sender != BENCHMARK:
            return f"Only Benchmark can submit test results.\n\n{TESTING}"
        path = reports.report_path(report)
    except (TypeError, ValueError, RecursionError):
        return "Please send one valid Benchmark test report."
    async with _record_lock:
        if _snapshot is None:
            await asyncio.to_thread(startup)
        await asyncio.to_thread(save_json, path, report)
        _reports[report["agent"]] = report
    return f"Recorded: {report['agent']} {'passed' if report['passed'] else 'failed'}"


def _short_name(name):
    name = " ".join(name.split())
    prefix = re.split(r":| - ", name, maxsplit=1)[0].strip()
    if len(prefix) >= 3:
        name = prefix
    return name if len(name) <= 60 else name[:60].rstrip() + "…"


def _reply(request, plan, count, fetched):
    candidates = {c["name"]: c for c in plan["candidates"]}
    names = plan["shopping_list"] if request.project else list(candidates)[:1]
    picks = [candidates[name] for name in names]
    total = sum(c["price"] for c in picks)
    budget = " Using the default 100 credits." if request.default_cap else ""
    summary = f"Total {total} credits, {request.cap - total} credits left.{budget}"
    blocks = []
    if picks:
        intro = (
            "I found one match" if len(picks) == 1 else f"I recommend these {len(picks)} listings"
        )
        blocks.append(f"{intro}. {summary}")
    for c in picks:
        badge = "Verified by Benchmark" if c["passed"] else "Not tested"
        name = _short_name(c["name"])
        creator = " ".join(c["creator"].split())[:35]
        fit = " ".join(c["fit"].split())[:115]
        fit = fit[:1].upper() + fit[1:]
        if not fit.endswith((".", "!", "?", "…")):
            fit += "."
        blocks.append(f"- **{name}** by {creator}, {c['price']} credits. {badge}. {fit}")
    reasons = plan["reason"].splitlines()
    blocks.extend(reasons[1:])
    if not picks:
        blocks.insert(0, reasons[0])
        blocks.append(summary)
    if request.require_privacy and any(c["private"] is None for c in picks):
        blocks.append("Private-note handling is untested. Leave sensitive details out.")
    source = f"Based on {count} marketplace listings as of {fetched:%H:%M}."
    return "\n\n".join([*blocks, TESTING, PAYMENT, source])


async def respond(text: str, session: tuple | None = None) -> str:
    global _previous
    try:
        if not isinstance(text, str):
            return APOLOGY
        if "{" in text:
            # on_chat constructs the session from the transport sender and session ID.
            answer = await _record(text, session[0] if session else None)
            if answer:
                return answer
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

        listings, fetched = await asyncio.to_thread(_load)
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
        return _reply(request, plan, len(listings), fetched)
    except Exception:
        logging.getLogger(__name__).exception("Scout request failed")
        return APOLOGY


def handle(text: str) -> str:
    """Synchronous offline entry point. The live protocol awaits respond directly."""
    return asyncio.run(respond(text))
