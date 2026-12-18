import argparse
import asyncio
import itertools
import logging
from types import SimpleNamespace
from uuid import uuid4

import pytest
from uagents_core.contrib.protocols.chat import (
    ChatAcknowledgement,
    ChatMessage,
    EndStreamContent,
    StartStreamContent,
    TextContent,
)
from uagents_core.types import DeliveryStatus

from agents import customer as customer_module
from agents.common import chat_reply
from agents.customer import Customer, describe
from agents.tester import agent_address

THEM = "agent1them"


@pytest.fixture(autouse=True)
def settle_quickly(monkeypatch):
    monkeypatch.setattr(customer_module, "SETTLE_SECONDS", 0.02)


def ask(on_send, delivery=DeliveryStatus.DELIVERED, timeout=0.05, on_request=None, never=()):
    """Runs one test against a fake agent. `on_send(hear, session)` plays that agent's part."""
    customer = Customer(on_request, frozenset(never))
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


def test_a_streamed_answer_is_whole_and_in_order_however_it_arrives():
    stream = uuid4()
    sent = [
        ChatMessage([StartStreamContent(stream)]),
        ChatMessage([TextContent("Day 1: Asakusa. ")]),
        ChatMessage([TextContent("Day 2: Shibuya.")]),
        ChatMessage([EndStreamContent(stream)]),
    ]
    for arrival in itertools.permutations(sent):

        async def agent(hear, arrival=arrival):
            for message in arrival:
                await hear(message)

        assert ask(agent).text == "Day 1: Asakusa. Day 2: Shibuya."


def test_waits_for_an_open_stream_past_the_settling_time():
    async def agent(hear):
        stream = uuid4()
        await hear(ChatMessage([StartStreamContent(stream), TextContent("On it. ")]))

        async def finish():
            await asyncio.sleep(0.1)
            await hear(ChatMessage([TextContent("Done."), EndStreamContent(stream)]))

        agent.later = asyncio.create_task(finish())

    assert ask(agent, timeout=1).text == "On it. Done."


def test_a_progress_note_is_not_mistaken_for_the_answer():
    async def agent(hear):
        await hear(chat_reply("Working on it..."))
        await hear(chat_reply("Day 1: Asakusa."))

    assert ask(agent).text == "Working on it...\n\nDay 1: Asakusa."


def test_only_new_conversations_from_others_become_requests():
    requests = []

    async def on_request(ctx, sender, text):
        requests.append((sender, text))

    async def agent(hear):
        await hear(chat_reply("stray"), session=uuid4())  # from the agent being tested
        await hear(chat_reply("please test mine"), sender="agent1maker", session=uuid4())

    ask(agent, on_request=on_request)
    assert requests == [("agent1maker", "please test mine")]


def test_undelivered_message_does_not_wait():
    async def agent(hear):
        pass

    answer = ask(agent, delivery=DeliveryStatus.FAILED, timeout=30)
    assert not answer.delivered and answer.seconds < 1
    assert "no such agent" in describe(answer)


def test_rejects_something_that_is_not_an_address():
    with pytest.raises(argparse.ArgumentTypeError):
        agent_address("my cool agent")


def test_never_starts_a_conversation_with_scout():
    requests = []

    async def on_request(ctx, sender, text):
        requests.append(sender)

    async def agent(hear):
        await hear(chat_reply("What is your budget?"), sender="agent1scout", session=uuid4())

    ask(agent, on_request=on_request, never=["agent1scout"])
    assert requests == []
