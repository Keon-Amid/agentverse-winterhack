"""Talks to another agent the way a customer would: send a chat message, wait for the answer."""

import asyncio
import json
import time
from collections import deque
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
        self._finished: deque[tuple[str, UUID]] = deque(maxlen=1024)
        self._waiting: dict[tuple[str, UUID], asyncio.Queue[tuple[float, ChatMessage]]] = {}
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
        started = time.monotonic()
        received = started
        pieces: list[ChatMessage] = []
        seen: set[UUID] = set()
        try:
            try:
                async with asyncio.timeout(timeout):
                    status = await ctx.send(address, chat_reply(text))
                if status.status != DeliveryStatus.DELIVERED and inbox.empty():
                    return Answer(False, False, None, _since(started), status.detail)
            except TimeoutError:
                pass  # The reply may already be here even if its delivery receipt isn't.
            while True:
                if inbox.empty():
                    left = started + timeout - time.monotonic()
                    patience = min(SETTLE_SECONDS, left) if _is_complete(pieces) else left
                    try:
                        arrived, msg = await asyncio.wait_for(inbox.get(), patience)
                    except TimeoutError:
                        break
                else:
                    arrived, msg = inbox.get_nowait()
                if arrived > started + timeout:
                    break
                if msg.msg_id in seen:
                    continue
                seen.add(msg.msg_id)
                received = arrived
                pieces.append(msg)
            # Customers see what arrived, even if the agent forgets to end its stream.
            answer = _joined(pieces)
            seconds = round(received - started, 1) if answer else _since(started)
            return Answer(True, key in self._acknowledged, answer, seconds)
        finally:
            self._finished.append(key)
            del self._waiting[key]
            self._acknowledged.discard(key)

    async def _on_chat(self, ctx: Context, sender: str, msg: ChatMessage):
        key = (sender, ctx.session)
        inbox = self._waiting.get(key)
        if inbox is not None:
            inbox.put_nowait((time.monotonic(), msg))
        try:
            async with asyncio.timeout(REPLY_TIMEOUT_SECONDS):
                await ctx.send(
                    sender,
                    ChatAcknowledgement(
                        timestamp=datetime.now(UTC), acknowledged_msg_id=msg.msg_id
                    ),
                )
        except Exception:
            ctx.logger.exception("Could not acknowledge chat message")
        if inbox is not None:
            return
        text = msg.text().strip()
        if sender in self._never_answer:
            # Scout may ask for a test in another chat, even while we're sending it a report.
            welcome = _is_test_request(text)
        else:
            welcome = all(sender != who for who, _ in self._waiting)
        if not welcome or key in self._finished:
            # Never answer an agent we are testing, or the two of us could talk forever.
            ctx.logger.warning(f"Ignored a late or stray message from {sender}")
        elif self._on_request and text:
            await self._on_request(ctx, sender, text)

    async def _on_ack(self, ctx: Context, sender: str, msg: ChatAcknowledgement):
        if (sender, ctx.session) in self._waiting:
            self._acknowledged.add((sender, ctx.session))


def _is_test_request(text: str) -> bool:
    try:
        message = json.loads(text)
    except (ValueError, RecursionError):
        return False
    return isinstance(message, dict) and "test_request" in message


def _since(started: float) -> float:
    return round(time.monotonic() - started, 1)


def _streams(pieces: list[ChatMessage], kind: type) -> set[UUID]:
    return {c.stream_id for msg in pieces for c in msg.content if isinstance(c, kind)}


def _is_complete(pieces: list[ChatMessage]) -> bool:
    """There is something to read and no stream is still open."""
    still_open = _streams(pieces, StartStreamContent) - _streams(pieces, EndStreamContent)
    return not still_open and any(msg.text().strip() for msg in pieces)


def _joined(pieces: list[ChatMessage]) -> str | None:
    """One answer from all its messages. They can arrive out of order, so go by when they were sent."""

    def sent(msg: ChatMessage) -> datetime:
        # The chat protocol specifies UTC, sometimes sent without an explicit offset.
        return msg.timestamp if msg.timestamp.tzinfo else msg.timestamp.replace(tzinfo=UTC)

    texts = [msg.text() for msg in sorted(pieces, key=sent)]
    between = "" if _streams(pieces, StartStreamContent) else "\n\n"
    return between.join(text for text in texts if text).strip() or None


def describe(answer: Answer) -> str:
    if answer.text is not None:
        return f"REPLY after {answer.seconds}s:\n{answer.text}"
    if not answer.delivered:
        return f"NO REPLY: the message could not be delivered ({answer.detail})"
    if answer.acknowledged:
        return f"NO REPLY in {answer.seconds}s. The agent got the message but never answered."
    return f"NO REPLY in {answer.seconds}s. The agent never confirmed getting the message."
