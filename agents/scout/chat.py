"""Buyer chat and per-conversation follow-ups."""

import asyncio
import hashlib
import json
import logging
import re
from dataclasses import replace
from datetime import UTC, datetime
from decimal import Decimal
from http.client import HTTPException
from pathlib import Path
from time import monotonic

from . import benchmark, github, market, reports
from .catalog import CATALOG, load_catalog
from .core import build_plan, private_of
from .market import LISTINGS, save_json
from .match import (
    BENCHMARK,
    general_matches,
    is_need,
    is_scout,
    listing_claim,
    local_matches,
    mentions,
    needs,
    rank,
    team_label,
    terms,
)
from .parse import (
    Request,
    named_question,
    parse_request,
    strip_overrides,
    wants_help,
    wants_paid_rank,
    wants_verification_status,
)

PLAN = Path("out/scout/plan.json")
PAYMENT = "Payment never improves a recommendation."
NEGATIVE_BUDGET = "A budget can't be negative. Tell me how many credits you have."
ASK_JOB = "What are you building? A short description like “a narrated demo” works."
PRIVACY_TESTING = (
    f"Sellers can message Benchmark {BENCHMARK} with "
    '"Test my agent agent1q... It does X. Include the privacy check".'
)
TESTING = (
    f"Sellers can earn the Verified badge by passing a test. Message Benchmark {BENCHMARK} "
    'with "Test my agent agent1q... It does X".'
)
HELP = (
    "Hi, I'm Scout. I compare marketplace listings and flag Benchmark results.\n\n"
    "Paste a project description or public GitHub repo for a shopping list, "
    "or tell me your job and budget, for example “I need video captions for 20 credits.”"
)
APOLOGY = "Sorry, that request failed. Please try again."
_previous: Request | None = None
_sessions: dict[str, tuple[float, Request, benchmark.BuyerTests]] = {}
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


def _verification_status():
    if _snapshot is None:
        startup()
    listings = _snapshot["listings"]
    entries, _ = load_catalog(CATALOG)
    by_address, _ = reports.indexes(entries, _reports.copy())
    verified, tested = [], []
    failed = 0
    for address, entry in by_address.items():
        report = entry["report_data"]
        if not report:
            continue
        # A matching listing name alone is insufficient evidence of identity.
        row = next((r for r in listings if mentions(r, address)), None)
        if not row:
            continue
        if not report["passed"]:
            failed += 1
            continue
        try:
            modified = Path(entry["report"]).stat().st_mtime
        except OSError:
            timestamp = "Report time unavailable"
        else:
            timestamp = f"Report saved {datetime.fromtimestamp(modified, UTC):%Y-%m-%d %H:%M UTC}"
        privacy = {True: "passed", False: "failed", None: "not run"}[private_of(report)]
        level = verified if report.get("requested_by") == "owner" else tested
        level.append(
            f"- **{row['name']}**{team_label(row)} by {row['creator']}, {_credits(row['price'])}. "
            f"{timestamp}. Private-details check {privacy}."
        )
    if verified:
        lines = ["Verified by Benchmark (the owner asked for the test)", *verified]
    else:
        lines = ["No marketplace agents are Verified yet."]
    if tested:
        lines += ["", "Tested by Benchmark (a buyer asked for the test, and it passed)", *tested]
    if failed:
        more = " more" if verified or tested else ""
        verb = "was" if failed == 1 else "were"
        lines.append(f"{failed}{more} {verb} tested and didn't pass.")
    return "\n".join([*lines, TESTING])


def _save_plan(plan, session):
    if session is not None:
        key = hashlib.sha256(json.dumps(session, default=str).encode()).hexdigest()
        save_json(PLAN.parent / "plans" / f"{key}.json", plan)
    save_json(PLAN, plan)


async def _record(text, sender, purchases=None):
    try:
        # Never salvage a nested report from a truncated late buyer response.
        if sender == BENCHMARK and re.search(r'"test_results"\s*:', text):
            return None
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
        kept = _reports.get(report["agent"]) or {}
        if kept.get("requested_by") == "owner" and report.get("requested_by") != "owner":
            return f"Kept: {report['agent']} already has a report its owner asked for"
        if kept.get("passed") is True and report["passed"] is not True:
            return f"Kept: {report['agent']} already has a passing report"
        await asyncio.to_thread(save_json, path, report)
        if purchases and report["passed"] is True and _reports.get(report["agent"]) != report:
            purchases.spawn(purchases.record(report, _snapshot["listings"]))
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


def _lookup(name, listings):
    key = name.casefold()
    for row in listings:
        if row["name"].casefold() == key:
            return row
    for row in listings:
        if re.split(r":| [-–—] ", row["name"], maxsplit=1)[0].strip().casefold() == key:
            return row
    return None


NO_BADGE = "No Benchmark badge"


def _badge(passed, report=None):
    """Owner-requested passes are Verified; a pass a buyer asked for is Tested."""
    if passed is not True:
        return None
    owner = (report or {}).get("requested_by") == "owner"
    return "Verified by Benchmark" if owner else "Tested by Benchmark"


def _details(row, answered, failure=None):
    passed = (row.get("report_data") or {}).get("passed")
    # Same words for untested and failed: Scout never shows a fail by name.
    status = {False: NO_BADGE, None: NO_BADGE}
    status[True] = _badge(True, row.get("report_data"))
    label = benchmark.verdict(failure) if failure else status[passed]
    blocks = [
        (
            f"**{_short_name(row['name'])}**{team_label(row)} by {row['creator']}, "
            f"{_credits(row['price'])}. {label}."
        ),
        f"The listing says: {listing_claim(row)}",
    ]
    if not answered:
        blocks.extend([TESTING, PAYMENT])
    return "\n\n".join(blocks)


def _proof_offer(listings, picks, enabled):
    if not any(c["passed"] is None for c in picks):
        return None
    tester = next((row for row in listings if mentions(row, BENCHMARK)), None)
    if tester and any(c["name"] == tester["name"] for c in picks):
        return None
    if enabled and benchmark.eligible(picks):
        return benchmark.OFFER
    price = f", {_credits(tester['price'])}" if tester else ""
    return (
        f"Want proof before you buy? Benchmark (from Scout's team{price}) "
        f"tests any agent: {BENCHMARK}"
    )


def _reply(request, plan, listings, fetched, skipped, *, general=False, tests=None):
    candidates = {c["name"]: c for c in plan["candidates"]}
    names = plan["shopping_list"] if request.project else list(candidates)[:1]
    picks = [candidates[name] for name in names]
    total = sum(c["price"] for c in picks)
    summary = f"Total {_credits(total)}, {_credits(request.cap - total)} left."
    if isinstance(request.cap, Decimal):
        summary = f"Budget {_credits(request.cap)}. {summary}"
    blocks = []
    if picks:
        intro = (
            "I recommend this listing"
            if len(picks) == 1
            else f"I recommend these {len(picks)} listings"
        )
        blocks.append(f"{intro}. {summary}")
    by_listing = {(row["name"], row["creator"], row["agent"]): row for row in listings}
    tested = []
    for c in picks:
        badge = _badge(c["passed"], _reports.get(c.get("agent") or "")) or NO_BADGE
        name = _short_name(c["name"])
        listing = by_listing[c["name"], c["creator"], c["agent"]]
        label = team_label(listing)
        if report := listing.get("report_data"):
            tested.append((c, report))
        creator = " ".join(c["creator"].split())[:35]
        fit = " ".join(c["fit"].split())[:115]
        fit = fit[:1].upper() + fit[1:]
        if not fit.endswith((".", "!", "?", "…")):
            fit += "."
        blocks.append(f"- **{name}**{label} by {creator}, {_credits(c['price'])}. {badge}. {fit}")
    if len(tested) >= 2:
        blocks.append(benchmark.comparison(tested))
    if tests is not None:
        tests.picks = [
            dict(c, claim=listing_claim(by_listing[c["name"], c["creator"], c["agent"]]))
            for c in picks
        ]
        tests.job = request.job
        tests.privacy = request.require_privacy
    proof_jobs = request.proof_jobs
    job = " ".join(request.job.casefold().split()).strip(" .!?")
    if (
        len(proof_jobs) < 2
        and job not in proof_jobs
        and (offer := _proof_offer(listings, picks, tests is not None))
    ):
        if tests is not None:
            tests.offered = offer == benchmark.OFFER
        blocks.append(offer)
        proof_jobs += (job,)
    reasons = plan["reason"].splitlines()
    blocks.extend(reasons[1:])
    if not picks:
        if not general and len(reasons) == 1 + int(request.project):
            need = re.sub(
                r"^(?:(?:i|we) (?:need|want) )?(?:an? (?:agent|tool) (?:that |to )?)?",
                "",
                request.job,
                flags=re.IGNORECASE,
            )
            need = " ".join(need.split()[:12]).strip(" ,.!?")
            reasons[0] = f"I recommend no purchase. No marketplace listing does this: {need}."
        blocks.insert(0, reasons[0])
        blocks.append(summary)
    if skipped:
        blocks.append("Skipped invalid or missing listings or test data.")
    if general:
        blocks.insert(0, "General picks for hackathon teams.")
    if request.default_cap:
        blocks.insert(0, "Assuming the full 100 credits.")
    if request.require_privacy and any(line.startswith("Left out for lack") for line in reasons):
        blocks.append(PRIVACY_TESTING)
    elif not request.answered:
        blocks.append(TESTING)
    if not request.answered:
        blocks.append(PAYMENT)
    source = f"Based on {len(listings)} marketplace listings as of {fetched:%H:%M}."
    return "\n\n".join([*blocks, source]), proof_jobs


def buyer_tests(sender):
    session = _sessions.get(sender)
    if session and monotonic() - session[0] < MEMORY_TTL:
        return session[2]
    return None


def _remember(sender, request, tests=None):
    global _previous
    if sender is None:
        _previous = request
    else:
        tests = tests or buyer_tests(sender) or benchmark.BuyerTests()
        _sessions.pop(sender, None)
        if len(_sessions) >= 512:
            _sessions.pop(next(iter(_sessions)))
        _sessions[sender] = (monotonic(), request, tests)


async def respond(text: str, session: tuple | None = None, *, purchases=None) -> str | None:
    sender = session[0] if session else None
    try:
        tests = buyer_tests(sender)
        if tests:
            tests.picks = []
            tests.offered = False
        if not isinstance(text, str):
            return None if sender == BENCHMARK else APOLOGY
        if sender == BENCHMARK and "{" in text:
            return await _record(text, sender, purchases)
        if "{" in text:
            answer = await _record(text, sender)
            if answer:
                return answer
        text = text[:4000]
        if wants_paid_rank(text):
            return f"{PAYMENT} Scout ranks by fit, then Benchmark results, then price."
        cleaned = strip_overrides(text)
        if not cleaned and text.strip():
            return ASK_JOB
        text = cleaned
        if wants_help(text):
            return HELP
        if wants_verification_status(text):
            answer = await asyncio.to_thread(_verification_status)
            if purchases and purchases.logged:
                from .bought import STATUS

                answer += "\n" + STATUS
            return answer
        # ASI:One may assign a fresh transport session to every turn.
        now = monotonic()
        while _sessions:
            oldest = next(iter(_sessions))
            if now - _sessions[oldest][0] < MEMORY_TTL:
                break
            del _sessions[oldest]
        previous = _previous if sender is None else _sessions.get(sender, (0, None))[1]
        answered = bool(previous and previous.answered)
        proof_jobs = previous.proof_jobs if previous else ()
        name, rest = named_question(text)
        missing = ""
        catalog = None
        if name and "-" in rest and (parse_request(rest).cap or 0) < 0:
            return NEGATIVE_BUDGET
        if name:
            catalog = await asyncio.to_thread(_load)
            row = _lookup(name, catalog[0])
            ordinary = is_need(name)
            if row and (not ordinary or mentions(row, BENCHMARK)):
                _remember(sender, replace(previous or Request("", None, False), answered=True))
                failure = tests.failures.get(row["agent"]) if tests else None
                return _details(row, answered, failure)
            if not ordinary:
                missing = f"I can't find a listing called {name} on the marketplace.\n\n"
                text = rest
                if previous and previous.job:
                    previous = None
        link = github.LINK.search(text)
        # A new repository starts a new project unless we just asked for a job.
        if link and previous and previous.job:
            previous = None
        request = parse_request(github.LINK.sub("", text), previous, repo=bool(link))
        if request.cap is not None and request.cap < 0:
            return NEGATIVE_BUDGET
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
        request = replace(request, answered=answered, proof_jobs=proof_jobs)
        pending = request
        general = not request.job
        if general:
            if missing or not previous or not previous.asked_for_job:
                _remember(sender, replace(request, asked_for_job=True))
                return missing + ASK_JOB
            # Keep the buyer's budget pending for their next concrete request.
            request = replace(
                request,
                job="General hackathon picks",
                project=True,
                cap=100 if request.cap is None else request.cap,
                default_cap=request.cap is None,
            )

        listings, fetched, skipped = catalog or await asyncio.to_thread(_load)
        if general:
            available = [r for r in listings if not is_scout(r) and r["price"] <= request.cap]
            matches = general_matches(available) or local_matches(
                "summary voice captions", available, project=True
            )
        elif request.require_privacy and not terms(request.job):
            matches = [
                dict(r, score=1, need="privacy", fit="tested for private-note handling")
                for r in listings
            ]
        else:
            matches = await rank(request.job, listings, request.project, request.cap)
        plan = build_plan(
            request.job, request.cap, request.require_privacy, matches, project=request.project
        )
        await asyncio.to_thread(_save_plan, plan, session)
        if sender and getattr(purchases, "caller", None):
            tests = tests or benchmark.BuyerTests()
        else:
            tests = None
        answer, proof_jobs = _reply(
            request, plan, listings, fetched, skipped, general=general, tests=tests
        )
        _remember(sender, replace(pending, answered=True, proof_jobs=proof_jobs), tests)
        return missing + answer
    except Exception:
        logging.getLogger(__name__).exception("Scout request failed")
        return None if sender == BENCHMARK else APOLOGY


def handle(text: str) -> str:
    """Synchronous offline entry point. The live protocol awaits respond directly."""
    return asyncio.run(respond(text))
