"""Agent tester: tries another agent like a customer would and reports what broke.

Full test:    uv run python -m agents.tester <agent address> --claim "Plans short trips"
One message:  uv run python -m agents.tester <agent address> "<message>"
"""

import argparse
import asyncio
import json
import os
import sys
from dataclasses import asdict
from pathlib import Path

import aiohttp
from uagents import Agent, Context
from uagents_core.identity import parse_identifier

from agents.customer import REPLY_TIMEOUT_SECONDS, Answer, Customer, describe
from agents.scoring import Report, ScoringError, ask_asi_one, run_test

MAILBOX_WAIT_SECONDS = 600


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
    parser.add_argument("address", type=agent_address)
    parser.add_argument("message", nargs="?", help="send just this message, with no scoring")
    parser.add_argument("--claim", help="what the agent says it does; runs the full test")
    parser.add_argument("--out", type=Path, help="also save the report as JSON here")
    parser.add_argument("--timeout", type=float, default=REPLY_TIMEOUT_SECONDS)
    args = parser.parse_args()
    if bool(args.message) == bool(args.claim):
        parser.error("give either a message or --claim")
    return args


def main():
    args = parse_args()
    seed = os.environ.get("AGENT_SEED")
    if not seed:
        raise SystemExit("AGENT_SEED is missing. Copy .env.example to .env and fill it in.")

    loop = asyncio.new_event_loop()
    agent = Agent(
        name="tester",
        seed=f"{seed}:tester",
        port=8002,
        mailbox=True,
        description="Your agent's first customer: tries your agent and reports what broke.",
        loop=loop,
    )
    customer = Customer()
    agent.include(customer.protocol, publish_manifest=True)
    results: list[Answer | Report] = []
    problems: list[str] = []

    async def ask(text: str) -> Answer:
        # A new context is a new conversation, so one slow answer can't count for the next message.
        return await customer.ask(agent._build_context(), args.address, text, args.timeout)

    @agent.on_event("startup")
    async def run_once(_ctx: Context):
        try:
            await wait_until_reachable(agent)
            if args.claim:
                results.append(await run_test(ask, ask_asi_one, args.address, args.claim))
            else:
                results.append(await ask(args.message))
        except TimeoutError:
            problems.append("Gave up: the tester's own mailbox was never connected.")
        except ScoringError as error:
            problems.append(f"NO VERDICT: {error}")
        finally:
            running.cancel()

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
            args.out.write_text(json.dumps(asdict(result), indent=2, ensure_ascii=False) + "\n")
        return
    print(f"\nSENT: {args.message}\n{describe(result)}")
    sys.exit(0 if result.text is not None else 1)


if __name__ == "__main__":
    main()
