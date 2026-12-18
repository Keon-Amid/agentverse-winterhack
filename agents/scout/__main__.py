"""Keep buyer context in Scout. The shared make_agent handler receives only text."""

import os
from datetime import UTC, datetime

from uagents import Agent, Context, Protocol
from uagents_core.contrib.protocols.chat import (
    ChatAcknowledgement,
    ChatMessage,
    TextContent,
    chat_protocol_spec,
)

from agents.common import chat_reply
from agents.scout.chat import BENCHMARK, refresh_market, respond, startup

chat = Protocol(spec=chat_protocol_spec)


@chat.on_message(ChatMessage)
async def on_chat(ctx: Context, sender: str, msg: ChatMessage):
    text = " ".join(c.text for c in msg.content if isinstance(c, TextContent)).strip()
    session = (sender, ctx.session)
    answer = await respond(text, session) if sender == BENCHMARK else None
    if sender == BENCHMARK and answer is None:
        return
    await ctx.send(
        sender, ChatAcknowledgement(timestamp=datetime.now(UTC), acknowledged_msg_id=msg.msg_id)
    )
    if text:
        if answer is None:
            answer = await respond(text, session)
        if answer is not None:
            await ctx.send(sender, chat_reply(answer))


@chat.on_message(ChatAcknowledgement)
async def on_ack(ctx: Context, sender: str, msg: ChatAcknowledgement):
    pass


if __name__ == "__main__":
    seed = os.environ.get("AGENT_SEED")
    if not seed:
        raise SystemExit("AGENT_SEED is missing. Copy .env.example to .env and fill it in.")
    agent = Agent(
        name="scout",
        seed=f"{seed}:scout",
        description="I match your project and budget to marketplace listings and flag Benchmark results.",
        port=8003,
        mailbox=True,
    )
    startup()

    @agent.on_interval(period=180)
    async def refresh_listings(ctx: Context):
        await refresh_market()

    agent.include(chat, publish_manifest=True)
    agent.run()
