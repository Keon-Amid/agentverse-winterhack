"""Optional marketplace calls. Only public verification facts can enter shared memory."""

import asyncio
import hashlib
import json
import logging
import re
from collections import deque
from datetime import UTC, datetime
from time import monotonic
from typing import NamedTuple

from agents.common import chat_reply

from . import benchmark, chat, reports
from .core import private_of
from .match import BENCHMARK, mentions

logger = logging.getLogger(__name__)


class Purchase(NamedTuple):
    name: str
    creator: str
    address: str
    description: str


REDACTOR = Purchase(
    "Need-to-Know Redactor",
    "nianniaw",
    "agent1qwuf27h33dhkepuk7t4hzanzjl68tjvxzphpx3hpgh2fuhgggapc2zq0hx2",
    "Removes phone numbers, emails and similar details and lists what it removed.",
)
MEMORY = Purchase(
    "Memory Store",
    "jasimarshad",
    "agent1qf27njpy06ug2t204404a27wkdz4ltwdtht0qfqnar555axygwrz6a2pu8h",
    "Stores and summarizes shared memories. Try it with “summary” only.",
)
AGENTS = (REDACTOR, MEMORY)
MENU = "\n".join(
    [
        *(f"{a.name} by {a.creator} — {a.description}" for a in AGENTS),
        "Agentverse Call Adapter by AVemmos (code) — lets Scout call other agents over chat.",
    ]
)
CREDIT = (
    "Called through agentverse-call-adapter by AVemmos, which our team bought on the marketplace."
)
STATUS = "Scout also keeps this log in Memory Store by jasimarshad, which our team bought."
REFUSAL = (
    f"I can only run agents our team bought: {', '.join(a.name for a in AGENTS)}. "
    f"To test any other agent, ask Benchmark: {BENCHMARK}"
)
COMMAND = re.compile(
    r"^(try|test|ask)\s+(?:the\s+)?([^:\n]{1,120}?)(?:\s+with\b\s*:?|:)(.*)$",
    re.IGNORECASE | re.DOTALL,
)


def reserve(report):
    """Claim before sending, including across restarts and intervening retests."""
    digest = hashlib.sha256(json.dumps(report, sort_keys=True).encode()).hexdigest()
    folder = reports.REPORTS / "memory"
    folder.mkdir(parents=True, exist_ok=True)
    try:
        (folder / digest).touch(exist_ok=False)
    except FileExistsError:
        return False
    return True


class Purchases:
    def __init__(self, caller, context_factory):
        self.caller = caller
        self.context_factory = context_factory
        self.tries = deque()
        self.locks = {a.address: asyncio.Lock() for a in AGENTS}
        self.locks[BENCHMARK] = asyncio.Lock()
        self.sessions = {}
        self.tests = deque()
        self.testing = set()
        self.logged = (reports.REPORTS / "memory" / "sent").is_file()

    def feed(self, sender, msg, session):
        # Benchmark also pushes standalone reports, even after the adapter has called it.
        if sender == BENCHMARK:
            if not any("test_results" in getattr(c, "text", "") for c in msg.content):
                return False
            if sender not in self.sessions or self.sessions[sender] != session:
                return False
        # The adapter matches by address alone. Never deliver a stale reply to another buyer.
        if sender in self.locks and self.sessions.get(sender) != session:
            return True
        try:
            return self.caller.feed(sender, msg)
        except Exception:  # noqa: BLE001
            logger.warning("Marketplace reply routing failed")
            return sender in self.locks

    async def ask(self, address, text, timeout):
        # Include time waiting behind another call and transport time in the deadline.
        async with asyncio.timeout(timeout), self.locks[address]:
            ctx = self.context_factory()
            self.sessions[address] = ctx.session
            try:
                return await self.caller.ask(address, text, timeout=timeout, retries=0, ctx=ctx)
            finally:
                del self.sessions[address]

    def spawn(self, flow):
        try:
            self.caller.spawn(flow)
            return True
        except Exception:  # noqa: BLE001
            flow.close()
            logger.warning("Could not start marketplace call")
            return False

    async def handle(self, ctx, sender, text):
        tests = chat.buyer_tests(sender)
        if tests and self.caller:
            selected = tests.select(text, chat._short_name)
            tests.offered = False
            if selected:
                await self.start_test(ctx, sender, tests, selected)
                return True
        if self.caller and benchmark.wants_test(text):
            await ctx.send(sender, chat_reply(benchmark.NO_PICKS))
            return True
        if text.casefold().rstrip("?! .") in ("what can you try", "what did your team buy"):
            await ctx.send(sender, chat_reply(MENU))
            return True
        match = COMMAND.match(text)
        if not match:
            return False
        name = re.sub(r"[\s‐‑–-]+", " ", match[2].strip().casefold())
        prompt = match[3].strip()[:2000]
        agent = next((a for a in AGENTS if name == a.name.lower().replace("-", " ")), None)
        if name == "redactor":
            agent = REDACTOR
        now = monotonic()
        while self.tries and now - self.tries[0][0] >= 3600:
            self.tries.popleft()
        if not agent:
            answer = REFUSAL
        elif agent == MEMORY and prompt.casefold() != "summary":
            answer = 'Memory Store is shared. Try "ask Memory Store: summary" only.'
        elif not prompt:
            answer = 'Please include text, like "try the redactor: hello".'
        elif any(user == sender and now - at < 30 for at, user in self.tries):
            answer = "Please wait 30 seconds between tries."
        elif len(self.tries) >= 30:
            answer = "Scout has reached 30 tries this hour. Please try again later."
        else:
            self.tries.append((now, sender))
            answer = f"Asking {agent.name} by {agent.creator} now. This can take up to 30 seconds."
            await ctx.send(sender, chat_reply(answer))
            if self.spawn(self.trial(ctx, sender, agent, prompt)):
                return True
            answer = f"{agent.name} did not answer in time."
        await ctx.send(sender, chat_reply(answer))
        return True

    async def start_test(self, ctx, sender, tests, selected):
        now = monotonic()
        while self.tests and now - self.tests[0][0] >= 3600:
            self.tests.popleft()
        picks = benchmark.eligible(
            [p for p in selected if (chat._reports.get(p["agent"]) or {}).get("passed") is not True]
        )
        if sender in self.testing:
            answer = "Benchmark is still working on your last test."
        elif any(user == sender and now - at < 120 for at, user in self.tests):
            answer = "Please wait a couple of minutes between tests."
        elif not picks:
            answer = "There are no untested agents with an address in those picks."
        elif len(self.tests) >= 20:
            answer = "Scout has reached 20 tests this hour. Please try again later."
        else:
            payload = tests.payload(picks)
            self.tests.append((now, sender))
            self.testing.add(sender)
            names = ", ".join(p["name"] for p in picks)
            answer = f"Asking Benchmark to test {names}. This takes up to two minutes."
            try:
                await ctx.send(sender, chat_reply(answer))
                if self.spawn(self.run_test(ctx, sender, tests, picks, payload)):
                    return
            except Exception:  # noqa: BLE001
                logger.warning("Could not announce Benchmark test")
            self.testing.discard(sender)
            answer = benchmark.TIMEOUT
        await ctx.send(sender, chat_reply(answer))

    async def run_test(self, ctx, sender, tests, picks, payload):
        answer = benchmark.TIMEOUT
        try:
            result = await self.ask(BENCHMARK, payload, 100)
            if result.ok and result.text:
                found = benchmark.decode(result.text, picks)
                for address, report in found.items():
                    if report["passed"]:
                        tests.failures.pop(address, None)
                        await chat._record(json.dumps(report), BENCHMARK, self)
                    else:
                        tests.failures[address] = report
                answer = benchmark.summary(picks, found)
        except Exception:  # noqa: BLE001
            logger.warning("Benchmark test did not finish")
        finally:
            self.testing.discard(sender)
        try:
            # A result can arrive after a new shopping answer and interrupt its offer.
            tests.offered = False
            await ctx.send(sender, chat_reply(answer))
        except Exception:  # noqa: BLE001
            logger.warning("Could not deliver Benchmark result")

    async def trial(self, ctx, sender, agent, prompt):
        answer = f"{agent.name} did not answer in time."
        try:
            result = await self.ask(agent.address, "summary" if agent == MEMORY else prompt, 30)
            if result.ok and result.text:
                answer = f"{result.text[:1500].strip()}\n\n{agent.name} replied in {result.seconds:g} seconds. {CREDIT}"
        except Exception:  # noqa: BLE001
            logger.warning("Marketplace trial failed for %s", agent.name)
        try:
            await ctx.send(sender, chat_reply(answer))
        except Exception:  # noqa: BLE001
            logger.warning("Could not deliver marketplace trial result")

    async def record(self, report, listings):
        try:
            row = next((r for r in listings if mentions(r, report["agent"])), None)
            if (
                not row
                or report["passed"] is not True
                or not await asyncio.to_thread(reserve, report)
            ):
                return
            privacy = {True: "passed", False: "failed", None: "not run"}[private_of(report)]
            verdict = "passed" if report["passed"] else "failed"
            text = (
                f"remember Benchmark tested {row['name']} by {row['creator']} on "
                f"{datetime.now(UTC):%Y-%m-%d %H:%M UTC}: {verdict}. "
                f"Private-details check: {privacy}. Source: Scout verification log."
            )
            result = await self.ask(MEMORY.address, text, 20)
            if not result.ok:
                logger.warning("Memory Store did not answer")
                return
            self.logged = True
            await asyncio.to_thread((reports.REPORTS / "memory" / "sent").touch)
        except Exception:  # noqa: BLE001
            logger.warning("Could not log Benchmark result in Memory Store")
