import asyncio
import logging
from types import SimpleNamespace

from uagents_core.contrib.protocols.chat import ChatAcknowledgement, ChatMessage

from agents.common import chat_protocol, chat_reply, make_agent


def talk(handler, text):
    sent = []

    async def send(to, message):
        sent.append(message)

    ctx = SimpleNamespace(send=send, logger=logging.getLogger("test"))
    protocol = chat_protocol(handler)
    handlers = {**protocol.signed_message_handlers, **protocol.unsigned_message_handlers}
    on_chat = handlers[ChatMessage.build_schema_digest(ChatMessage)]
    asyncio.run(on_chat(ctx, "buyer", chat_reply(text)))
    return sent


def test_acknowledges_then_replies():
    ack, reply = talk(lambda text: text.upper(), "hello")
    assert isinstance(ack, ChatAcknowledgement)
    assert reply.content[0].text == "HELLO"


def test_async_handler():
    async def handler(text):
        return text[::-1]

    assert talk(handler, "abc")[1].content[0].text == "cba"


def test_failed_handler_still_replies_without_leaking_the_error():
    def handler(text):
        raise RuntimeError("secret detail")

    text = talk(handler, "x")[1].content[0].text
    assert "failed" in text and "secret" not in text


def test_empty_message_is_only_acknowledged():
    assert len(talk(lambda text: text, "")) == 1


def test_addresses_are_stable_and_distinct(monkeypatch):
    monkeypatch.setenv("AGENT_SEED", "test-only-seed")
    asyncio.set_event_loop(asyncio.new_event_loop())  # asyncio.run() in earlier tests closed theirs
    a, again, b = (make_agent(n, "", p, str) for n, p in [("a", 8101), ("a", 8102), ("b", 8103)])
    assert a.address == again.address != b.address
