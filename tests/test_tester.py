import argparse
import asyncio
import logging
from types import SimpleNamespace
from uuid import uuid4

import pytest
from uagents_core.contrib.protocols.chat import ChatAcknowledgement, ChatMessage
from uagents_core.types import DeliveryStatus

from agents.common import chat_reply
from agents.customer import Customer, describe
from agents.tester import agent_address

THEM = "agent1them"


def ask(on_send, delivery=DeliveryStatus.DELIVERED, timeout=0.05):
    """Runs one test against a fake agent. `on_send(hear, session)` plays that agent's part."""
    customer = Customer()
    handlers = {
        **customer.protocol.signed_message_handlers,
        **customer.protocol.unsigned_message_handlers,
    }

    async def hear(message, sender=THEM, session=None):
        ctx = context(session or ours.session)
        await handlers[type(message).build_schema_digest(type(message))](ctx, sender, message)

    async def send(to, message):
        if isinstance(message, ChatMessage):
            await on_send(hear)
        return SimpleNamespace(status=delivery, detail="no such agent")

    def context(session):
        return SimpleNamespace(send=send, session=session, logger=logging.getLogger("test"))

    ours = context(uuid4())
    return asyncio.run(customer.ask(ours, THEM, "hi", timeout))


ACK = ChatAcknowledgement(acknowledged_msg_id=uuid4())


def test_returns_the_reply_even_when_it_beats_the_delivery_receipt():
    async def agent(hear):
        await hear(ACK)
        await hear(chat_reply("hello"))

    answer = ask(agent)
    assert answer.text == "hello" and answer.acknowledged
    assert "hello" in describe(answer)


def test_silence_after_acknowledging_is_no_reply():
    async def agent(hear):
        await hear(ACK)

    answer = ask(agent)
    assert answer.text is None and answer.delivered and answer.acknowledged
    assert describe(answer).startswith("NO REPLY")


def test_ignores_other_agents_and_older_conversations():
    async def agent(hear):
        await hear(chat_reply("not me"), sender="agent1other")
        await hear(chat_reply("late answer"), session=uuid4())

    assert ask(agent).text is None


def test_undelivered_message_does_not_wait():
    async def agent(hear):
        pass

    answer = ask(agent, delivery=DeliveryStatus.FAILED, timeout=30)
    assert not answer.delivered and answer.seconds < 1
    assert "no such agent" in describe(answer)


def test_rejects_something_that_is_not_an_address():
    with pytest.raises(argparse.ArgumentTypeError):
        agent_address("my cool agent")
