import argparse
import asyncio
import itertools
import json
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
from agents import tester
from agents.common import chat_reply
from agents.customer import Answer, Customer, describe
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


def test_an_answer_counts_even_if_its_stream_is_never_ended():
    async def agent(hear):
        await hear(ChatMessage([StartStreamContent(uuid4()), TextContent("Day 1: Asakusa.")]))

    assert ask(agent).text == "Day 1: Asakusa."


def test_an_unrelated_end_marker_does_not_finish_a_stream():
    async def agent(hear):
        stream = uuid4()
        await hear(ChatMessage([StartStreamContent(stream), TextContent("Working. ")]))
        await hear(ChatMessage([EndStreamContent(uuid4())]))

        async def finish():
            await asyncio.sleep(0.1)
            await hear(ChatMessage([TextContent("Done."), EndStreamContent(stream)]))

        agent.later = asyncio.create_task(finish())

    assert ask(agent, timeout=1).text == "Working. Done."


def test_settling_never_extends_the_reply_deadline(monkeypatch):
    monkeypatch.setattr(customer_module, "SETTLE_SECONDS", 0.2)

    async def agent(hear):
        await hear(chat_reply("One."))

        async def late():
            await asyncio.sleep(0.06)
            await hear(chat_reply("Too late."))

        agent.later = asyncio.create_task(late())

    assert ask(agent, timeout=0.03).text == "One."


def chat_service(monkeypatch):
    async def ask(address, message):
        service.tested.append(address)
        return Answer(True, True, None, 60.0)

    def make_tester(on_request):
        service.on_request = on_request
        return SimpleNamespace(address="agent1us", run=lambda: None), ask

    async def model(instructions, data, schema):
        if "introduce" in schema["properties"]:
            return {"introduce": True, "reply": ""}
        if "normal" in schema["properties"]:
            return {"normal": "Plan a trip"}
        return {
            "claim": "Plans trips",
            "privacy_check": False,
            "removal_check": False,
            "handles_text": True,
            "owner_agreed": True,
            "buying": False,
        }

    service = SimpleNamespace(tested=[])
    monkeypatch.setattr(tester, "make_tester", make_tester)
    monkeypatch.setattr(tester, "ask_asi_one", model)
    tester.serve()
    return service


@pytest.mark.parametrize("failure", ["error", "timeout", "undelivered"])
def test_a_dropped_start_marker_does_not_leave_the_chat_busy(monkeypatch, failure, tmp_path):
    monkeypatch.setattr(tester, "REPLY_TIMEOUT_SECONDS", 0.01)
    monkeypatch.setattr(tester, "REPORTS", tmp_path)
    service = chat_service(monkeypatch)
    sent = []
    replied = asyncio.Event()

    async def send(to, msg):
        if isinstance(msg.content[0], StartStreamContent):
            if failure == "timeout":
                await asyncio.Event().wait()
            if failure == "error":
                raise ConnectionError("disconnected")
            return SimpleNamespace(status=DeliveryStatus.FAILED)
        sent.append(msg.text())
        replied.set()
        return SimpleNamespace(status=DeliveryStatus.DELIVERED)

    async def chat():
        ctx = SimpleNamespace(session=uuid4(), send=send, logger=logging.getLogger("test"))
        await service.on_request(ctx, THEM, "Test my agent1" + "q" * 59)
        await asyncio.wait_for(replied.wait(), 1)
        await service.on_request(ctx, THEM, "Hello")
        await asyncio.sleep(0)

    asyncio.run(chat())
    assert not service.tested
    assert len(sent) == 2 and "try again" in sent[0].lower()
    assert sent[-1].startswith("I'm your agent's first customer")


def test_a_transient_failure_sending_the_report_still_ends_the_stream(monkeypatch, tmp_path):
    monkeypatch.setattr(tester, "REPORTS", tmp_path)
    service = chat_service(monkeypatch)
    attempts = []

    async def send(to, msg):
        attempts.append(msg)
        if len(attempts) == 2:
            raise ConnectionError("disconnected")
        return SimpleNamespace(status=DeliveryStatus.DELIVERED)

    async def chat():
        ctx = SimpleNamespace(session=uuid4(), send=send, logger=logging.getLogger("test"))
        await service.on_request(ctx, THEM, "Test my agent1" + "q" * 59)
        async with asyncio.timeout(1):
            while len(attempts) < 3:
                await asyncio.sleep(0)

    asyncio.run(chat())
    # The report is sent again, but the agent isn't tested again. Scout gets the fail to count.
    assert len(attempts) == 3
    assert [agent for agent in service.tested if agent != tester.SCOUT] == ["agent1" + "q" * 59]
    assert "**FAIL**" in attempts[-1].text()
    assert attempts[0].content[0].stream_id == attempts[-1].content[-1].stream_id


def test_a_failed_acknowledgement_does_not_lose_a_customer_request():
    requests = []

    async def request(ctx, sender, text):
        requests.append(text)

    async def send(to, msg):
        raise ConnectionError("cannot send receipt")

    customer = Customer(request)
    ctx = SimpleNamespace(session=uuid4(), send=send, logger=logging.getLogger("test"))
    handlers = customer.protocol.signed_message_handlers
    handler = handlers[ChatMessage.build_schema_digest(ChatMessage)]
    asyncio.run(handler(ctx, THEM, chat_reply("Test my agent")))
    assert requests == ["Test my agent"]


def test_a_lost_delivery_receipt_does_not_discard_an_answer_already_received():
    async def agent(hear):
        await hear(chat_reply("Got it"))
        await asyncio.Event().wait()

    assert ask(agent).text == "Got it"


def test_an_answer_proves_delivery_even_if_the_receipt_says_failed():
    async def agent(hear):
        await hear(chat_reply("Got it"))

    assert ask(agent, delivery=DeliveryStatus.FAILED).text == "Got it"


def test_completed_mailbox_sessions_do_not_accumulate_forever():
    import weakref

    class Session:
        pass

    async def send(to, message):
        return SimpleNamespace(status=DeliveryStatus.FAILED, detail="offline")

    async def go():
        customer = Customer()
        sessions = weakref.WeakSet()
        for _ in range(2000):
            session = Session()
            sessions.add(session)
            await customer.ask(SimpleNamespace(session=session, send=send), THEM, "hi")
        assert len(sessions) < 2000

    asyncio.run(go())


def test_a_different_sender_can_make_a_request_in_the_same_session():
    requests = []

    async def request(ctx, sender, text):
        requests.append((sender, text))

    async def agent(hear):
        await hear(chat_reply("test mine too"), sender="agent1maker")
        await hear(chat_reply("the answer"))

    assert ask(agent, on_request=request).text == "the answer"
    assert requests == [("agent1maker", "test mine too")]


def test_mixed_utc_timestamp_formats_still_sort_by_send_time():
    first = chat_reply("first")
    first.timestamp = first.timestamp.replace(tzinfo=None)
    second = chat_reply("second")

    async def agent(hear):
        await hear(second)
        await hear(first)

    assert ask(agent).text == "first\n\nsecond"


def test_a_redelivered_stream_piece_is_not_counted_twice():
    async def agent(hear):
        stream = uuid4()
        await hear(ChatMessage([StartStreamContent(stream)]))
        piece = chat_reply("https://example.org/")
        await hear(piece)
        await hear(piece)
        await hear(ChatMessage([TextContent("library"), EndStreamContent(stream)]))

    assert ask(agent).text == "https://example.org/library"


def test_text_parts_in_one_stream_message_preserve_the_original_spacing():
    async def agent(hear):
        stream = uuid4()
        await hear(ChatMessage([StartStreamContent(stream)]))
        await hear(ChatMessage([TextContent("https://example.org/"), TextContent("library")]))
        await hear(ChatMessage([EndStreamContent(stream)]))

    assert ask(agent).text == "https://example.org/library"


def test_scouts_request_is_answered_in_json(monkeypatch, tmp_path):
    monkeypatch.setattr(tester, "REPORTS", tmp_path)
    service = chat_service(monkeypatch)
    sent = []

    async def send(to, msg):
        sent.append((to, msg.text()))
        return SimpleNamespace(status=DeliveryStatus.DELIVERED)

    async def chat(text):
        ctx = SimpleNamespace(session=uuid4(), send=send, logger=logging.getLogger("test"))
        await service.on_request(ctx, tester.SCOUT, text)
        async with asyncio.timeout(1):
            while not sent:
                await asyncio.sleep(0)

    them = "agent1" + "q" * 59
    request = {"agents": [them], "claim": "Plans trips", "check": None}
    asyncio.run(chat(json.dumps({"test_request": request})))
    ((to, text),) = sent
    (report,) = json.loads(text)["test_results"]["reports"]
    assert to == tester.SCOUT and service.tested == [them]
    assert report["agent"] == them and report["requested_by"] == "buyer" and not report["passed"]
    sent.clear()
    asyncio.run(chat('"test_request" but not JSON'))
    assert json.loads(sent[0][1])["test_results"]["error"] and len(service.tested) == 1


def test_scout_can_only_ask_for_tests():
    requests = []

    async def on_request(ctx, sender, text):
        requests.append(text)

    async def agent(hear):
        for text in ("What is your budget?", '{"test_request": {}}'):
            await hear(chat_reply(text), sender="agent1scout", session=uuid4())

    ask(agent, on_request=on_request, never=["agent1scout"])
    assert requests == ['{"test_request": {}}']
