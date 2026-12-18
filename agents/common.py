"""Shared plumbing: turns a plain function into an agent that ASI:One can chat with."""

import inspect
import os
import secrets
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from uuid import uuid4

from dotenv import load_dotenv
from uagents import Agent, Context, Protocol
from uagents_core.contrib.protocols.chat import (
    ChatAcknowledgement,
    ChatMessage,
    TextContent,
    chat_protocol_spec,
)

load_dotenv()

Handler = Callable[[str], str | Awaitable[str]]


def chat_reply(text: str) -> ChatMessage:
    return ChatMessage(
        timestamp=datetime.now(UTC),
        msg_id=uuid4(),
        content=[TextContent(type="text", text=text)],
    )


def chat_protocol(handler: Handler) -> Protocol:
    protocol = Protocol(spec=chat_protocol_spec)

    @protocol.on_message(ChatMessage)
    async def on_chat(ctx: Context, sender: str, msg: ChatMessage):
        await ctx.send(
            sender,
            ChatAcknowledgement(timestamp=datetime.now(UTC), acknowledged_msg_id=msg.msg_id),
        )
        text = " ".join(c.text for c in msg.content if isinstance(c, TextContent)).strip()
        if not text:  # session start/end messages carry no text
            return
        try:
            answer = handler(text)
            if inspect.isawaitable(answer):
                answer = await answer
        except Exception:
            ctx.logger.exception("handler failed")
            answer = "Sorry, that request failed. Please try again."
        await ctx.send(sender, chat_reply(answer))

    @protocol.on_message(ChatAcknowledgement)
    async def on_ack(ctx: Context, sender: str, msg: ChatAcknowledgement):
        pass

    return protocol


def make_agent(name: str, description: str, port: int, handler: Handler) -> Agent:
    """Each agent needs its own name and port. Handlers must not block: use async for slow calls."""
    seed = os.environ.get("AGENT_SEED")
    if not seed:
        raise SystemExit("AGENT_SEED is missing. Copy .env.example to .env and fill it in.")
    agent = Agent(
        name=name,
        seed=f"{seed}:{name}",
        port=port,
        mailbox=True,
        description=description,
    )
    agent.include(chat_protocol(handler), publish_manifest=True)
    return agent


if __name__ == "__main__":
    print(secrets.token_hex(32))
