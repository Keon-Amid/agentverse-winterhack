"""Talks to another agent the way a customer would: send a chat message, wait for the answer."""

import asyncio
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID

from uagents import Context, Protocol
from uagents_core.contrib.protocols.chat import (
    ChatAcknowledgement,
    ChatMessage,
    EndStreamContent,
    StartStreamContent,
    TextContent,
    chat_protocol_spec,
)
from uagents_core.types import DeliveryStatus

from agents.common import chat_reply

REPLY_TIMEOUT_SECONDS = 60
# An answer can be several messages, so listen this long after it looks finished.
SETTLE_SECONDS = 2


@dataclass
class Answer:
    """What one message to another agent got back. `text` is None when there was no reply."""

    delivered: bool
    acknowledged: bool
    text: str | None
    seconds: float
    detail: str = ""


OnRequest = Callable[[Context, str, str], Awaitable[None]]


class Customer:
    """Sends a chat message to an agent and waits for that agent's answer.

    Messages that start a new conversation with us go to `on_request(ctx, sender, text)`, except
    from `never_answer`: agents we only send things to, which could otherwise chat with us forever.
    """

    def __init__(
        self, on_request: OnRequest | None = None, never_answer: frozenset[str] = frozenset()
    ):
        self._on_request = on_request
        self._never_answer = never_answer
        self._started: set[UUID] = set()
        self._waiting: dict[tuple[str, UUID], asyncio.Queue[ChatMessage]] = {}
        self._acknowledged: set[tuple[str, UUID]] = set()
        self.protocol = Protocol(spec=chat_protocol_spec)
        self.protocol.on_message(ChatMessage)(self._on_chat)
        self.protocol.on_message(ChatAcknowledgement)(self._on_ack)

    async def ask(
        self, ctx: Context, address: str, text: str, timeout: float = REPLY_TIMEOUT_SECONDS
    ) -> Answer:
        # Matching on the conversation id stops a late reply to an earlier test counting as this one.
        key = (address, ctx.session)
        inbox = self._waiting[key] = asyncio.Queue()
        self._started.add(ctx.session)
        started = time.monotonic()
        seconds = 0.0
        pieces: list[ChatMessage] = []
        try:
            async with asyncio.timeout(timeout):
                status = await ctx.send(address, chat_reply(text))
            if status.status != DeliveryStatus.DELIVERED:
                return Answer(False, False, None, _since(started), status.detail)
            while True:
                left = started + timeout - time.monotonic()
                patience = SETTLE_SECONDS if _is_complete(pieces) else left
                pieces.append(await asyncio.wait_for(inbox.get(), patience))
                seconds = _since(started)
        except TimeoutError:
            answer = _joined(pieces)
            if answer is None:
                seconds = _since(started)
            return Answer(True, key in self._acknowledged, answer, seconds)
        finally:
            del self._waiting[key]
            self._acknowledged.discard(key)

    async def _on_chat(self, ctx: Context, sender: str, msg: ChatMessage):
        await ctx.send(
            sender,
            ChatAcknowledgement(timestamp=datetime.now(UTC), acknowledged_msg_id=msg.msg_id),
        )
        key = (sender, ctx.session)
        if key in self._waiting:
            self._waiting[key].put_nowait(msg)
        elif (sender in self._never_answer or ctx.session in self._started) or any(
            sender == who for who, _ in self._waiting
        ):
            # Never answer an agent we are testing, or the two of us could talk forever.
            ctx.logger.warning(f"Ignored a late or stray message from {sender}")
        elif self._on_request and (text := _text(msg).strip()):
            await self._on_request(ctx, sender, text)

    async def _on_ack(self, ctx: Context, sender: str, msg: ChatAcknowledgement):
        if (sender, ctx.session) in self._waiting:
            self._acknowledged.add((sender, ctx.session))


def _since(started: float) -> float:
    return round(time.monotonic() - started, 1)


def _count(pieces: list[ChatMessage], kind: type) -> int:
    return sum(isinstance(c, kind) for msg in pieces for c in msg.content)


def _is_complete(pieces: list[ChatMessage]) -> bool:
    """There is something to read and no stream is still open."""
    still_open = _count(pieces, StartStreamContent) > _count(pieces, EndStreamContent)
    return _joined(pieces) is not None and not still_open


def _joined(pieces: list[ChatMessage]) -> str | None:
    """One answer from all its messages. They can arrive out of order, so go by when they were sent."""
    texts = [_text(msg) for msg in sorted(pieces, key=lambda msg: msg.timestamp)]
    between = "" if _count(pieces, StartStreamContent) else "\n\n"
    return between.join(text for text in texts if text).strip() or None


def _text(msg: ChatMessage) -> str:
    return " ".join(c.text for c in msg.content if isinstance(c, TextContent))


def describe(answer: Answer) -> str:
    if answer.text is not None:
        return f"REPLY after {answer.seconds}s:\n{answer.text}"
    if not answer.delivered:
        return f"NO REPLY: the message could not be delivered ({answer.detail})"
    if answer.acknowledged:
        return f"NO REPLY in {answer.seconds}s. The agent got the message but never answered."
    return f"NO REPLY in {answer.seconds}s. The agent never confirmed getting the message."
