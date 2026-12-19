"""Keep buyer context in Scout. The shared make_agent handler receives only text."""

import logging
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
from agents.scout.benchmark import HANDLES
from agents.scout.chat import BENCHMARK, refresh_market, respond, startup

purchases = None
chat = Protocol(spec=chat_protocol_spec)


@chat.on_message(ChatMessage)
async def on_chat(ctx: Context, sender: str, msg: ChatMessage):
    if purchases and purchases.feed(sender, msg, ctx.session):
        await ctx.send(
            sender, ChatAcknowledgement(timestamp=datetime.now(UTC), acknowledged_msg_id=msg.msg_id)
        )
        return
    text = " ".join(c.text for c in msg.content if isinstance(c, TextContent)).strip()
    if sender != BENCHMARK:
        # ASI:One puts the agent's @handle in front: "@use-scout what about 10?".
        text = HANDLES.sub("", text).strip() or text
    session = (sender, ctx.session)
    answer = await respond(text, session, purchases=purchases) if sender == BENCHMARK else None
    if sender == BENCHMARK and answer is None:
        return
    await ctx.send(
        sender, ChatAcknowledgement(timestamp=datetime.now(UTC), acknowledged_msg_id=msg.msg_id)
    )
    if text:
        if answer is None:
            if purchases and await purchases.handle(ctx, sender, text):
                return
            answer = await respond(text, session, purchases=purchases)
        if answer is not None:
            await ctx.send(sender, chat_reply(answer))


@chat.on_message(ChatAcknowledgement)
async def on_ack(ctx: Context, sender: str, msg: ChatAcknowledgement):
    if purchases:
        try:
            purchases.caller.feed_ack(sender, msg)
        except Exception:  # noqa: BLE001
            logging.getLogger(__name__).warning("Marketplace acknowledgement routing failed")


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
    if os.getenv("SCOUT_BOUGHT", "1").lower() not in {"0", "false", "off", "no"}:
        try:
            from agents.scout.bought import Purchases
            from agents.scout.vendor_agent_call import ChatCaller

            # A fresh outbound session keeps late replies isolated from subsequent calls.
            purchases = Purchases(
                ChatCaller().attach(agent, handle_chat=False), agent._build_context
            )
        except Exception:  # noqa: BLE001
            logging.getLogger(__name__).warning("Scout marketplace calls unavailable")

    @agent.on_interval(period=180)
    async def refresh_listings(ctx: Context):
        await refresh_market()

    agent.include(chat, publish_manifest=True)
    agent.run()
