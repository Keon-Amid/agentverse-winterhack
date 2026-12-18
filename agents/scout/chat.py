"""Buyer chat and per-conversation follow-ups."""

import asyncio
import hashlib
import json
import logging
import re
from dataclasses import replace
from datetime import datetime
from http.client import HTTPException
from pathlib import Path
from time import monotonic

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
_sessions: dict[str, tuple[float, Request]] = {}
MEMORY_TTL = 2 * 60 * 60
_snapshot: dict | None = None
_reports: dict[str, dict] = {}
_skipped_reports: set[str] = set()
_record_lock = asyncio.Lock()


def startup():
    global _snapshot, _reports, _skipped_reports
    _snapshot = market.load_snapshot(LISTINGS)
    _reports, _skipped_reports = reports.load_reports()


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
    rejected = _skipped_reports.copy()
    entries, notices = load_catalog(CATALOG, rejected=rejected)
    listings = reports.join(snapshot["listings"], entries, _reports.copy(), rejected)
    skipped = bool(notices or _skipped_reports or snapshot.get("skipped"))
    return listings, datetime.fromisoformat(snapshot["fetched_at"]).astimezone(), skipped


def _save_plan(plan, session):
    if session is not None:
        key = hashlib.sha256(json.dumps(session, default=str).encode()).hexdigest()
        save_json(PLAN.parent / "plans" / f"{key}.json", plan)
    save_json(PLAN, plan)


async def _record(text, sender):
    try:
        report = reports.extract(text)
        if report is None:
            return None
        if sender != BENCHMARK:
            return f"Only Benchmark can submit test results.\n\n{TESTING}"
        path = reports.report_path(report)
    except (TypeError, ValueError, RecursionError):
        return None if sender == BENCHMARK else "Please send one valid Benchmark test report."
    async with _record_lock:
        if _snapshot is None:
            await asyncio.to_thread(startup)
        await asyncio.to_thread(save_json, path, report)
        _reports[report["agent"]] = report
        _skipped_reports.discard(report["agent"])
    return f"Recorded: {report['agent']} {'passed' if report['passed'] else 'failed'}"


def _short_name(name):
    name = " ".join(name.split())
    prefix = re.split(r":| - ", name, maxsplit=1)[0].strip()
    if len(prefix) >= 3:
        name = prefix
    return name if len(name) <= 60 else name[:60].rstrip() + "…"


def _credits(amount):
    return f"{amount} credit" if amount == 1 else f"{amount} credits"


def _reply(request, plan, count, fetched, skipped, *, example=False):
    candidates = {c["name"]: c for c in plan["candidates"]}
    names = plan["shopping_list"] if request.project else list(candidates)[:1]
    picks = [candidates[name] for name in names]
    total = sum(c["price"] for c in picks)
    summary = f"Total {_credits(total)}, {_credits(request.cap - total)} left."
    blocks = []
    if picks:
        intro = (
            "I recommend this listing"
            if len(picks) == 1
            else f"I recommend these {len(picks)} listings"
        )
        if not request.project and any(
            c["price"] == picks[0]["price"] for c in plan["candidates"][1:]
        ):
            intro += " in a price tie"
        blocks.append(f"{intro}. {summary}")
    for c in picks:
        badge = "Passed Benchmark" if c["passed"] is True else "Not tested"
        name = _short_name(c["name"])
        creator = " ".join(c["creator"].split())[:35]
        fit = " ".join(c["fit"].split())[:115]
        fit = fit[:1].upper() + fit[1:]
        if not fit.endswith((".", "!", "?", "…")):
            fit += "."
        blocks.append(f"- **{name}** by {creator}, {_credits(c['price'])}. {badge}. {fit}")
    reasons = plan["reason"].splitlines()
    blocks.extend(reasons[1:])
    if not picks:
        blocks.insert(0, reasons[0])
        blocks.append(summary)
    if request.require_privacy and any(c["private"] is None for c in picks):
        blocks.append("Private-note handling is untested. Leave sensitive details out.")
    if skipped:
        blocks.append("Skipped invalid or missing listings or test data.")
    if example:
        blocks.insert(0, "Here’s an example for video captions while I wait for your project.")
    if request.default_cap:
        blocks.insert(0, "Assuming the full 100 credits; tell me your budget to narrow it.")
    source = f"Based on {count} marketplace listings as of {fetched:%H:%M}."
    return "\n\n".join([*blocks, TESTING, PAYMENT, source])


async def respond(text: str, session: tuple | None = None) -> str | None:
    global _previous
    sender = session[0] if session else None
    try:
        if not isinstance(text, str):
            return None if sender == BENCHMARK else APOLOGY
        if sender == BENCHMARK:
            return await _record(text, sender)
        if "{" in text:
            answer = await _record(text, sender)
            if answer:
                return answer
        text = text[:4000]
        if wants_help(text):
            return HELP
        # ASI:One may assign a fresh transport session to every turn.
        now = monotonic()
        while _sessions:
            oldest = next(iter(_sessions))
            if now - _sessions[oldest][0] < MEMORY_TTL:
                break
            del _sessions[oldest]
        previous = _previous if sender is None else _sessions.get(sender, (0, None))[1]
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
            if request.cap is None:
                request = replace(request, cap=100, default_cap=True)
        if sender is None:
            _previous = request
        else:
            _sessions.pop(sender, None)
            if len(_sessions) >= 512:
                _sessions.pop(next(iter(_sessions)))
            _sessions[sender] = (monotonic(), request)

        example = not request.job
        if example:
            if not previous or previous.job:
                return "What are you building? Paste a project description or a public GitHub link."
            # Keep the real budget pending, without treating the example as the buyer's job.
            request = replace(
                request,
                job="Video captions",
                cap=100 if request.cap is None else request.cap,
                default_cap=request.cap is None,
            )

        listings, fetched, skipped = await asyncio.to_thread(_load)
        if request.require_privacy and not terms(request.job):
            matches = [
                dict(r, score=1, need="privacy", fit="tested for private-note handling")
                for r in listings
                if private_of(r.get("report_data") or {}, r.get("probe_data")) is not None
            ]
        else:
            matches = await rank(request.job, listings, request.project, request.cap)
        plan = build_plan(
            request.job, request.cap, request.require_privacy, matches, project=request.project
        )
        await asyncio.to_thread(_save_plan, plan, session)
        return _reply(request, plan, len(listings), fetched, skipped, example=example)
    except Exception:
        logging.getLogger(__name__).exception("Scout request failed")
        return None if sender == BENCHMARK else APOLOGY


def handle(text: str) -> str:
    """Synchronous offline entry point. The live protocol awaits respond directly."""
    return asyncio.run(respond(text))
