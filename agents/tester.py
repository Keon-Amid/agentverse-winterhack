"""Agent tester: tries another agent like a customer would and reports what broke.

Take chat requests:  uv run python -m agents.tester
Test one agent:      uv run python -m agents.tester <agent address> --claim "Plans short trips"
Give one fixed job:  ... <agent address> --claim "Summarizes text" --job examples/job.json
Send one message:    uv run python -m agents.tester <agent address> "<message>"
"""

import argparse
import asyncio
import json
import logging
import os
import socket
import sys
from collections.abc import Awaitable, Callable
from contextlib import aclosing
from dataclasses import asdict, replace
from pathlib import Path
from uuid import uuid4

import aiohttp
from uagents import Agent, Context
from uagents_core.contrib.protocols.chat import (
    ChatMessage,
    EndStreamContent,
    StartStreamContent,
    TextContent,
)
from uagents_core.identity import parse_identifier
from uagents_core.types import DeliveryStatus

from agents.common import chat_reply
from agents.customer import REPLY_TIMEOUT_SECONDS, Answer, Customer, describe
from agents.front_desk import FrontDesk, Test
from agents.job import Job
from agents.outbox import Outbox
from agents.scoring import (
    MESSAGES_SCHEMA,
    Ask,
    AskModel,
    Report,
    ScoringError,
    ask_asi_one,
    run_job,
    run_test,
)

logger = logging.getLogger(__name__)

MAILBOX_WAIT_SECONDS = 600
PORT = 8002
SCOUT = "agent1qgwy7kj2gzljs2j4p000u9p9ga4qam7zqv2sq7mjy8vsdusjj7evcqhdcf6"
EXAMPLES = Path(__file__).parent.parent / "examples"
PRIVACY_JOB = EXAMPLES / "job.json"
REMOVAL_JOB = EXAMPLES / "job-remove-private-details.json"
REPORTS = Path("out/tester")  # the latest report on each agent tested in chat
OUTBOX_INTERVAL_SECONDS = 60


def agent_address(value: str) -> str:
    address = parse_identifier(value.strip())[2]
    if not address.startswith("agent1"):
        raise argparse.ArgumentTypeError("expected an agent address, like agent1q...")
    return address


async def wait_until_reachable(agent: Agent):
    """Answers come back through our Agentverse mailbox, so nothing is sent before it exists."""
    mailbox = f"{agent.agentverse.agents_api}/{agent.address}/mailbox"
    listing = f"{agent.agentverse.almanac_api}/agents/{agent.address}"
    warned = False
    async with asyncio.timeout(MAILBOX_WAIT_SECONDS), aiohttp.ClientSession() as session:
        while True:
            headers = {"Authorization": f"Agent {agent.mailbox_client.attestation}"}
            async with session.get(mailbox, headers=headers) as m, session.get(listing) as a:
                if m.status == a.status == 200:
                    return
                if m.status == 404 and not warned:
                    warned = True
                    print("Open the inspector link above and connect the mailbox. Waiting...")
            await asyncio.sleep(2)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Test another agent like a customer would.")
    parser.add_argument("address", type=agent_address, nargs="?")
    parser.add_argument("message", nargs="?", help="send just this message, with no scoring")
    parser.add_argument("--claim", help="what the agent says it does; runs the full test")
    parser.add_argument("--job", type=Path, help="give it the job in this JSON file instead")
    parser.add_argument("--out", type=Path, help="also save the report as JSON here")
    parser.add_argument("--timeout", type=float, default=REPLY_TIMEOUT_SECONDS)
    args = parser.parse_args()
    if args.address is None:
        if args.claim:
            parser.error("--claim needs an agent address")
    elif bool(args.message) == bool(args.claim):
        parser.error("give either a message or --claim")
    if args.job:
        if not args.claim:
            parser.error("--job needs --claim")
        try:
            args.job = Job.load(args.job)
        except (OSError, ValueError, KeyError) as error:
            parser.error(f"can't use that job file: {error}")
    return args


def make_tester(on_request=None) -> tuple[Agent, Callable[..., Awaitable[Answer]]]:
    """The tester agent, plus `ask(address, text)` to send another agent a message."""
    seed = os.environ.get("AGENT_SEED")
    if not seed:
        raise SystemExit("AGENT_SEED is missing. Copy .env.example to .env and fill it in.")
    with socket.socket() as probe:
        if probe.connect_ex(("127.0.0.1", PORT)) == 0:
            # Two testers would share one mailbox and take each other's replies.
            raise SystemExit(
                f"Port {PORT} is in use. Is the tester already running? Stop it first."
            )
    agent = Agent(
        name="tester",
        seed=f"{seed}:tester",
        port=PORT,
        mailbox=True,
        description="Your agent's first customer: tries your agent and reports what broke.",
        # Connecting the mailbox again overwrites the Agentverse profile, so keep the README here.
        readme_path=str(Path(__file__).with_name("tester_profile.md")),
        loop=asyncio.new_event_loop(),
    )
    customer = Customer(on_request, never_answer=frozenset({SCOUT}))
    agent.include(customer.protocol, publish_manifest=True)

    async def ask(address: str, text: str, timeout: float = REPLY_TIMEOUT_SECONDS) -> Answer:
        # A new context is a new conversation, so one slow answer can't count for the next message.
        return await customer.ask(agent._build_context(), address, text, timeout)

    return agent, ask


async def scouts_test(desk: FrontDesk, text: str) -> str:
    """Scout asks in JSON and gets JSON back, in the same chat."""
    try:
        request = json.loads(text)["test_request"]
    except (ValueError, KeyError, TypeError):
        request = None
    return json.dumps({"test_results": await desk.test_for_scout(request)}, ensure_ascii=False)


def save(report: Report, path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(to_json(report) + "\n")


def to_json(report: Report) -> str:
    return json.dumps(asdict(report), indent=2, ensure_ascii=False)


async def score(
    ask: Ask, address: str, claim: str, job: Job | None, model: AskModel = ask_asi_one
) -> Report:
    if job:
        return await run_job(ask, model, address, claim, job)
    return await run_test(ask, model, address, claim)


def serve():
    """Runs until stopped, testing agents for whoever asks in chat."""
    replies: set[asyncio.Task] = set()

    async def on_request(ctx: Context, sender: str, text: str):
        # In the background, because the tested agent's answers arrive through this same inbox.
        task = asyncio.create_task(reply(ctx, sender, text))
        replies.add(task)
        task.add_done_callback(replies.discard)

    async def answer_to(sender: str, chat: tuple, text: str):
        if sender == SCOUT:
            return await scouts_test(desk, text)
        return await desk.answer(chat, text)

    async def reply(ctx: Context, sender: str, text: str):
        async def send(message: ChatMessage):
            async with asyncio.timeout(REPLY_TIMEOUT_SECONDS):
                status = await ctx.send(sender, message)
            if status.status == DeliveryStatus.FAILED:
                raise ConnectionError("Chat delivery failed")

        stream = None
        try:
            answer = await answer_to(sender, (sender, ctx.session), text)
            if answer is None:
                return
            if isinstance(answer, str):
                message = chat_reply(answer)
            else:
                # Keep the chat waiting, then send the whole report in one piece for ASI:One.
                async with aclosing(answer):
                    stream = uuid4()
                    await send(ChatMessage([StartStreamContent(stream)]))
                    report = "".join([piece async for piece in answer])
                    message = ChatMessage([TextContent(report), EndStreamContent(stream)])
        except Exception:
            ctx.logger.exception("Could not prepare chat reply")
            message = chat_reply("Something went wrong on my side. Please try again.")
            if stream:
                message.content.append(EndStreamContent(stream))
        # Retry the same message once, never the test or the share.
        for _ in range(2):
            try:
                await send(message)
                return
            except Exception:
                ctx.logger.exception("Could not deliver chat reply")

    async def test(address: str, request: Test) -> Report:
        async def model(instructions: str, data: dict, schema: dict) -> dict:
            if schema is not MESSAGES_SCHEMA:
                return await ask_asi_one(instructions, data, schema)
            if not request.messages:
                request.messages.update(await ask_asi_one(instructions, data, schema))
            return request.messages

        report = await score(
            lambda message: ask(address, message), address, request.claim, request.job, model
        )
        report = replace(report, requested_by=request.requested_by)
        save(report, REPORTS / f"{address}-{'job' if request.job else 'check'}.json")
        return report

    async def send_to_scout(report: dict) -> str:
        answer = await ask(SCOUT, json.dumps(report, indent=2, ensure_ascii=False))
        for said, outcome in (("Recorded", "recorded"), ("Kept", "kept")):
            if (answer.text or "").startswith(said):
                return outcome
        logger.warning("Scout did not record a report: %s", describe(answer))
        return "lost"

    outbox = Outbox(REPORTS / "outbox", send_to_scout)

    async def share(report: Report) -> str:
        data = asdict(report)
        try:
            outcome = await send_to_scout(data)
        except BaseException:
            # Also catches cancellation when FrontDesk times out waiting on Scout.
            outbox.add(data)
            raise
        if outcome == "lost":
            outbox.add(data)
        return outcome

    agent, ask = make_tester(on_request)

    # uAgents runs an interval handler once on start, then every period seconds.
    @agent.on_interval(period=OUTBOX_INTERVAL_SECONDS)
    async def deliver_outbox(_ctx: Context):
        try:
            await outbox.deliver()
        except Exception:
            logger.exception("Could not deliver waiting reports")

    jobs = Job.load(PRIVACY_JOB), Job.load(REMOVAL_JOB)
    desk = FrontDesk(test, ask_asi_one, agent.address, share, *jobs)
    agent.run()


def run_once(args: argparse.Namespace):
    """Tests or messages one agent from the terminal, then stops."""
    agent, ask = make_tester()
    results: list[Answer | Report] = []
    problems: list[str] = []

    async def send(text: str) -> Answer:
        return await ask(args.address, text, args.timeout)

    @agent.on_event("startup")
    async def start(_ctx: Context):
        try:
            await wait_until_reachable(agent)
            if args.claim:
                results.append(await score(send, args.address, args.claim, args.job))
            else:
                results.append(await send(args.message))
        except TimeoutError:
            problems.append("Gave up: the tester's own mailbox was never connected.")
        except ScoringError as error:
            problems.append(f"NO VERDICT: {error}")
        finally:
            running.cancel()

    loop = agent._loop
    running = loop.create_task(agent.run_async())
    try:
        loop.run_until_complete(running)
    except (asyncio.CancelledError, KeyboardInterrupt):
        pass

    if not results:
        sys.exit(problems[0] if problems else "Stopped before there was a result.")
    result = results[0]
    if isinstance(result, Report):
        print("\n" + result.text())
        if args.out:
            save(result, args.out)
        return
    print(f"\nSENT: {args.message}\n{describe(result)}")
    sys.exit(0 if result.text is not None else 1)


def main():
    args = parse_args()
    if args.address:
        run_once(args)
    else:
        serve()


if __name__ == "__main__":
    main()
