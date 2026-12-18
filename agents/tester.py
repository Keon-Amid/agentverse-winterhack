"""Agent tester. For now it sends one message to another agent and shows what came back.

Run: uv run python -m agents.tester <agent address> "<message>"
"""

import argparse
import asyncio
import os
import sys
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID

import aiohttp
from uagents import Agent, Context, Protocol
from uagents_core.contrib.protocols.chat import (
    ChatAcknowledgement,
    ChatMessage,
    TextContent,
    chat_protocol_spec,
)
from uagents_core.identity import parse_identifier
from uagents_core.types import DeliveryStatus

from agents.common import chat_reply

REPLY_TIMEOUT_SECONDS = 60
MAILBOX_WAIT_SECONDS = 600


@dataclass
class Answer:
    """What one message to another agent got back. `text` is None when there was no reply."""

    delivered: bool
    acknowledged: bool
    text: str | None
    seconds: float
    detail: str = ""


class Customer:
    """Sends a chat message to an agent and waits for that agent's answer."""

    def __init__(self):
        self.protocol = Protocol(spec=chat_protocol_spec)
        self._waiting: dict[tuple[str, UUID], asyncio.Future[str]] = {}
        self._acknowledged: set[tuple[str, UUID]] = set()
        self.protocol.on_message(ChatMessage)(self._on_chat)
        self.protocol.on_message(ChatAcknowledgement)(self._on_ack)

    async def ask(
        self, ctx: Context, address: str, text: str, timeout: float = REPLY_TIMEOUT_SECONDS
    ) -> Answer:
        # Matching on the conversation id stops a late reply to an earlier test counting as this one.
        key = (address, ctx.session)
        reply = self._waiting[key] = asyncio.get_running_loop().create_future()
        started = time.monotonic()
        try:
            async with asyncio.timeout(timeout):
                status = await ctx.send(address, chat_reply(text))
                if status.status != DeliveryStatus.DELIVERED:
                    return self._answer(key, started, delivered=False, detail=status.detail)
                return self._answer(key, started, text=await reply)
        except TimeoutError:
            return self._answer(key, started)
        finally:
            del self._waiting[key]
            self._acknowledged.discard(key)

    def _answer(self, key, started, delivered=True, text=None, detail="") -> Answer:
        seconds = round(time.monotonic() - started, 1)
        return Answer(delivered, key in self._acknowledged, text, seconds, detail)

    async def _on_chat(self, ctx: Context, sender: str, msg: ChatMessage):
        await ctx.send(
            sender,
            ChatAcknowledgement(timestamp=datetime.now(UTC), acknowledged_msg_id=msg.msg_id),
        )
        text = " ".join(c.text for c in msg.content if isinstance(c, TextContent)).strip()
        reply = self._waiting.get((sender, ctx.session))
        if reply is None:
            ctx.logger.warning(f"Ignored a message outside the current test, from {sender}")
        elif text and not reply.done():
            reply.set_result(text)

    async def _on_ack(self, ctx: Context, sender: str, msg: ChatAcknowledgement):
        if (sender, ctx.session) in self._waiting:
            self._acknowledged.add((sender, ctx.session))


def describe(answer: Answer) -> str:
    if answer.text is not None:
        return f"REPLY after {answer.seconds}s:\n{answer.text}"
    if not answer.delivered:
        return f"NO REPLY: the message could not be delivered ({answer.detail})"
    if answer.acknowledged:
        return f"NO REPLY in {answer.seconds}s. The agent got the message but never answered."
    return f"NO REPLY in {answer.seconds}s. The agent never confirmed getting the message."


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


def main():
    parser = argparse.ArgumentParser(description="Send one message to an agent, show its reply.")
    parser.add_argument("address", type=agent_address)
    parser.add_argument("message")
    parser.add_argument("--timeout", type=float, default=REPLY_TIMEOUT_SECONDS)
    args = parser.parse_args()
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
    result: list[Answer] = []

    @agent.on_event("startup")
    async def run_once(ctx: Context):
        try:
            await wait_until_reachable(agent)
            result.append(await customer.ask(ctx, args.address, args.message, args.timeout))
        except TimeoutError:
            print("Gave up: the tester's own mailbox was never connected.")
        finally:
            running.cancel()

    running = loop.create_task(agent.run_async())
    try:
        loop.run_until_complete(running)
    except (asyncio.CancelledError, KeyboardInterrupt):
        pass
    if result:
        print(f"\nSENT: {args.message}\n{describe(result[0])}")
    sys.exit(0 if result and result[0].text is not None else 1)


if __name__ == "__main__":
    main()
