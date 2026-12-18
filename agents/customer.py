"""Talks to another agent the way a customer would: send a chat message, wait for the answer."""

import asyncio
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID

from uagents import Context, Protocol
from uagents_core.contrib.protocols.chat import (
    ChatAcknowledgement,
    ChatMessage,
    TextContent,
    chat_protocol_spec,
)
from uagents_core.types import DeliveryStatus

from agents.common import chat_reply

REPLY_TIMEOUT_SECONDS = 60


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
