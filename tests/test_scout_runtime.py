import asyncio
import json
import os
import threading
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from agents.common import chat_reply
from agents.scout import __main__ as live
from agents.scout import bought, chat, market, reports
from agents.scout.__main__ import on_chat

FIXTURES = Path(__file__).resolve().parent / "fixtures/scout"
ADDRESS = "agent1qgm0l02dd0tka737ad7gt3qamveyfdl5k0e2tzcf4hr7xqtnk9we260juph"
OTHER = "agent1q0663lqsvtetcsspktcmn6s63vstst0qtn8gqja5rdnwusy8zjtkw3d3gq8"
STAMP = "2026-12-18T21:03:00+00:00"
ASK = "Voice for 20 credits"


def listing(name, address=None):
    return {
        "name": name,
        "agent": address,
        "creator": "River",
        "price": 15,
        "description": "Records narration",
    }


@pytest.fixture(autouse=True)
def offline(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("ASI_ONE_API_KEY", raising=False)
    monkeypatch.setattr(chat, "_snapshot", None)
    monkeypatch.setattr(chat, "_reports", {})
    monkeypatch.setattr(chat, "_previous", None)
    monkeypatch.setattr(chat, "_sessions", {})
    monkeypatch.setattr(chat, "LISTINGS", tmp_path / "committed.json")
    rows = [listing("Reader"), listing("Studio", ADDRESS)]
    market.save_json(chat.LISTINGS, {"fetched_at": STAMP, "listings": rows})


def report(**changes):
    data = json.loads((FIXTURES / "clear.json").read_text())
    return {**data, "agent": ADDRESS, **changes}


def send(text, sender=chat.BENCHMARK, session="session"):
    ctx = SimpleNamespace(send=AsyncMock(), session=session)
    asyncio.run(on_chat(ctx, sender, chat_reply(text)))
    if not ctx.send.await_count:
        return None
    return ctx.send.await_args_list[-1].args[1].content[0].text


@pytest.mark.parametrize("separator", [": ", " - "])
def test_markdown_and_time(separator):
    title = "Studio" + separator + "long tagline " * 8
    market.save_json(
        chat.LISTINGS, {"fetched_at": STAMP, "listings": [listing(title), listing("B")]}
    )
    blocks = chat.handle(ASK).split("\n\n")
    assert len(blocks[0]) < 100
    assert blocks[1] == "- **Studio** by River, 15 credits. No Benchmark badge. Records narration."
    local = datetime.fromisoformat(STAMP).astimezone()
    assert blocks[2:] == [
        f"Want proof before you buy? Benchmark (from Scout's team) tests any agent: {chat.BENCHMARK}",
        chat.TESTING,
        chat.PAYMENT,
        f"Based on 2 marketplace listings as of {local:%H:%M}.",
    ]
    assert json.loads(chat.PLAN.read_text())["selected"] == title
    assert chat._short_name("AB: " + "x" * 80) == "AB: " + "x" * 56 + "…"


@pytest.mark.parametrize("hour, expected", [(20, "Reader"), (21, "Reader"), (22, "Updated")])
def test_startup_chooses_newest_fetch(hour, expected):
    market.save_json(
        market.RUNTIME,
        {"fetched_at": STAMP.replace("T21", f"T{hour}"), "listings": [listing("Updated")]},
    )
    chat.startup()
    assert f"**{expected}**" in chat.handle(ASK)


def test_refresh_and_failure(caplog):
    original = chat.LISTINGS.read_bytes()
    chat.startup()
    started = threading.Event()
    release = threading.Event()

    def slow_fetch():
        started.set()
        assert release.wait(5)
        return json.loads((FIXTURES / "public.json").read_text())

    async def exercise():
        refresh = asyncio.create_task(chat.refresh_market(slow_fetch))
        try:
            assert await asyncio.to_thread(started.wait, 2)
            assert "**Reader**" in await chat.respond(ASK)
        finally:
            release.set()
        await refresh

    asyncio.run(exercise())
    saved = market.RUNTIME.read_bytes()
    assert chat._snapshot == json.loads(saved)
    assert "Roamie" in chat.handle("Travel for 10 credits")
    failure = Mock(side_effect=TimeoutError("offline"))
    asyncio.run(chat.refresh_market(failure))
    failure.assert_called_once()
    assert len(caplog.records) == 1 and caplog.records[0].levelname == "WARNING"
    assert market.RUNTIME.read_bytes() == saved and chat.LISTINGS.read_bytes() == original
    market.RUNTIME.unlink()
    assert "Roamie" in chat.handle("Travel for 10 credits")


def test_sender_persistence_and_ranking():
    data = report()
    data["checks"][0]["evidence"] = "x" * 4100
    text = f"From {chat.BENCHMARK}\n```json\n{json.dumps(data)}\n```"
    assert "**Reader**" in chat.handle(ASK)
    denied = send(text, OTHER)
    assert "Only Benchmark can submit test results" in denied and chat.TESTING in denied
    assert not reports.REPORTS.exists() and not chat._reports
    assert send(text) == f"Recorded: {ADDRESS} passed"
    path = reports.REPORTS / f"{ADDRESS}.json"
    assert json.loads(path.read_text()) == data
    assert "**Studio** by River, 15 credits. Tested by Benchmark." in chat.handle(ASK)
    chat._reports.clear()
    chat.startup()
    path.unlink()
    assert "**Studio**" in chat.handle(ASK)
    plan = json.loads(chat.PLAN.read_text())
    assert plan["candidates"][0]["private"] is True and plan["refs"] == [str(path)]
    data["passed"] = data["checks"][0]["passed"] = False
    data["fix_first"] = "Try again."
    # A later fail never takes a pass away.
    assert send(json.dumps(data)) == f"Kept: {ADDRESS} already has a passing report"
    answer = chat.handle(ASK)
    assert "**Studio**" in answer and "failed" not in answer.casefold()


@pytest.mark.parametrize("key", ["name", "claim"])
def test_name_only_when_no_address(key):
    rows = [listing("Studio", OTHER), listing("Booth")]
    market.save_json(chat.LISTINGS, {"fetched_at": STAMP, "listings": rows})
    assert send(json.dumps(report(**{key: "sTuDiO"}))) == f"Recorded: {ADDRESS} passed"
    assert "No Benchmark badge" in chat.handle(ASK)
    send(json.dumps(report(**{key: "BOOTH"})))
    assert "**Booth** by River, 15 credits. Tested by Benchmark" in chat.handle(ASK)
    assert json.loads(chat.PLAN.read_text())["candidates"][0]["agent"] == ADDRESS


@pytest.mark.parametrize(
    "changes", [{"agent": "../bad"}, {"passed": 1}, {"checks": [{}]}, {"passed": False}]
)
def test_invalid_report(changes):
    assert send(json.dumps(report(**changes))) is None
    assert not chat._reports and not reports.REPORTS.exists()


def test_bad_saved_report():
    market.save_json(reports.REPORTS / f"{ADDRESS}.json", report(passed=None))
    answer = chat.handle(ASK)
    assert "**Reader**" in answer and "No Benchmark badge" in answer
    assert answer.lower().count("skipped") == 1


@pytest.mark.parametrize("text", ["{bad", "{}"])
def test_benchmark_broken_report_gets_no_send(text):
    assert send(text) is None
    assert not chat.PLAN.exists()


def test_benchmark_plain_question_gets_an_answer():
    # Benchmark tests Scout from the same address its reports come from.
    answer = send(ASK)
    assert answer and "Recorded" not in answer


@pytest.mark.parametrize("amount", ["10", "10 credits", "ten", "$10", "10c"])
def test_new_session_per_message(amount):
    send(json.dumps(report()))
    project = "My private project needs narration"
    answer = send(project, "alice", "a1")
    assert answer.splitlines()[0] == "Assuming the full 100 credits."
    first = json.loads(chat.PLAN.read_text())
    assert first["cap"] == 100 and first["selected"]
    assert "What are you building" in send(amount, "bob", "b1")
    assert "10 credits left" in send(amount, "alice", "a2")
    second = json.loads(chat.PLAN.read_text())
    assert second["job"] == first["job"] and second["require_privacy"]
    assert second["cap"] == 10 and not second["selected"]
    send("Translate", "bob", "b2")
    other = json.loads(chat.PLAN.read_text())
    assert other["job"] == "Translate" and other["cap"] == 10 and not other["require_privacy"]


def test_no_repeated_question():
    assert "What are you building" in send("20", "alice", "a1")
    answer = send("10", "alice", "a2")
    assert "General picks" in answer
    assert "What are you building" not in answer and "10 credits left" in answer
    send("Voice", "alice", "a3")
    assert json.loads(chat.PLAN.read_text())["cap"] == 10


def test_expiry(monkeypatch):
    now = 0
    monkeypatch.setattr(chat, "monotonic", lambda: now)
    send(ASK, "alice", "a1")
    now = 7199
    assert "Reader" in send("20", "alice", "a2")
    now += 7200
    assert "What are you building" in send("10", "alice", "a3")


def test_one_credit():
    market.save_json(
        chat.LISTINGS, {"fetched_at": STAMP, "listings": [dict(listing("Solo"), price=1)]}
    )
    answer = chat.handle("Voice for 2 credits")
    assert "Total 1 credit, 1 credit left" in answer
    assert "by River, 1 credit." in answer


@pytest.mark.parametrize(
    "question",
    [
        "what projects have been verified so far",
        "which agents are verified?",
        "what has Benchmark tested?",
        "show me the verified agents",
        "who passed Benchmark?",
        "list tested agents",
    ],
)
def test_verification_status_without_reports(question):
    assert send(question, OTHER) == f"No marketplace agents are Verified yet.\n{chat.TESTING}"
    assert not chat.PLAN.parent.exists()
    assert OTHER not in chat._sessions


@pytest.mark.parametrize(
    "job",
    [
        "I need a verified voice agent, 20 credits",
        "we're building a tool that verifies invoices",
        "I need something to test my agent",
    ],
)
def test_verification_words_in_jobs(job):
    send(job, OTHER)
    assert chat.PLAN.exists()


def test_verification_requires_listed_address():
    send(json.dumps(report(agent=OTHER, claim="Reader")))
    assert chat.handle("list tested agents") == (
        f"No marketplace agents are Verified yet.\n{chat.TESTING}"
    )


@pytest.mark.parametrize(
    "private, result", [(True, "passed"), (False, "failed"), (None, "not run")]
)
def test_verification_status(private, result):
    team = dict(listing("Team Studio"), url=f"https://example.org/{chat.BENCHMARK}")
    failed = dict(listing("Failed Studio"), description=f"Contact {OTHER}")
    market.save_json(chat.LISTINGS, {"fetched_at": STAMP, "listings": [team, failed]})
    data = report(agent=chat.BENCHMARK)
    if private is None:
        data["checks"].pop()
    else:
        data["checks"][1]["passed"] = private
    send(json.dumps(data))
    stamp = datetime.fromisoformat(STAMP).timestamp()
    os.utime(reports.report_path(data), (stamp, stamp))
    failure = report(agent=OTHER, passed=False)
    failure["checks"][0]["passed"] = False
    send(json.dumps(failure))
    answer = chat.handle("which agents are verified?")
    assert "**Team Studio** (from Scout's team) by River, 15 credits" in answer
    assert "2026-12-18 21:03 UTC" in answer
    assert f"Private-details check {result}" in answer
    assert "1 more was tested and didn't pass." in answer
    assert "Failed Studio" not in answer and OTHER not in answer
    assert answer.endswith(chat.TESTING)
    assert not chat.PLAN.exists()


def test_verification_preserves_job_and_budget():
    send(ASK, OTHER)
    previous = chat._sessions[OTHER]
    plan = chat.PLAN.read_bytes()
    send(json.dumps(report()))
    assert "**Studio**" in send("what projects have been verified so far", OTHER)
    assert chat._sessions[OTHER] == previous
    assert chat.PLAN.read_bytes() == plan
    assert "**Studio**" in send("what about 16?", OTHER)


def test_verification_keeps_cached_result_if_file_disappears():
    send(json.dumps(report()))
    reports.report_path(report()).unlink()
    answer = chat.handle("list tested agents")
    assert "**Studio**" in answer and "Report time unavailable" in answer
    assert answer.endswith(chat.TESTING)


@pytest.fixture
def caller(monkeypatch):
    fake = Mock()
    fake.feed.return_value = False
    fake.ask = AsyncMock(return_value=SimpleNamespace(ok=True, text="clean", seconds=1.25))
    fake.pending = []
    fake.spawn.side_effect = fake.pending.append
    monkeypatch.setattr(live, "purchases", bought.Purchases(fake, Mock()))
    return fake


def exchange(caller, text, sender=OTHER):
    async def run():
        ctx = SimpleNamespace(send=AsyncMock(), session="buyer")
        await on_chat(ctx, sender, chat_reply(text))
        assert not caller.pending or ctx.send.await_count == 2
        while caller.pending:
            await caller.pending.pop(0)
        return [c.args[1].content[0].text for c in ctx.send.await_args_list[1:]]

    return asyncio.run(run())


def test_adapter_routing(caller):
    caller.feed.return_value = True
    ctx = SimpleNamespace(send=AsyncMock(), session="s")
    msg = chat_reply(ASK)
    asyncio.run(on_chat(ctx, OTHER, msg))
    caller.feed.assert_called_once_with(OTHER, msg)
    ctx.send.assert_awaited_once()
    ack = ctx.send.await_args.args[1]
    assert ack.acknowledged_msg_id == msg.msg_id
    asyncio.run(live.on_ack(ctx, OTHER, ack))
    caller.feed_ack.assert_called_once_with(OTHER, ack)
    assert not chat._sessions and not chat.PLAN.exists()
    live.purchases.sessions[bought.REDACTOR.address] = "new"
    assert exchange(caller, ASK, bought.REDACTOR.address) == []
    assert caller.feed.call_count == 1


@pytest.mark.parametrize(
    "command",
    [
        "try the redactor: ",
        "TEST Need-to-Know Redactor with ",
        "ask REDACTOR: ",
        "try need to know redactor with: ",
    ],
)
def test_trial(caller, command):
    assert exchange(caller, command + "x" * 2100) == [
        "Asking Need-to-Know Redactor by nianniaw now. This can take up to 30 seconds.",
        (
            "clean\n\nNeed-to-Know Redactor replied in 1.25 seconds. "
            "Called through agentverse-call-adapter by AVemmos, which our team bought on the marketplace."
        ),
    ]
    assert caller.ask.await_args.args == (bought.REDACTOR.address, "x" * 2000)
    assert caller.ask.await_args.kwargs["timeout"] == 30
    assert caller.ask.await_args.kwargs["retries"] == 0
    assert not chat._sessions and not chat.PLAN.exists()


def test_trial_preserves_shopping(caller):
    expected = asyncio.run(chat.respond(ASK, ("baseline", "s")))
    assert exchange(caller, ASK) == [expected]
    previous = chat._sessions[OTHER]
    plan = chat.PLAN.read_bytes()
    caller.ask.side_effect = TimeoutError
    assert exchange(caller, "try redactor: private")[1].endswith("did not answer in time.")
    assert chat._sessions[OTHER] == previous and chat.PLAN.read_bytes() == plan
    assert "10 credits" in exchange(caller, "try 10 credits instead")[0]


def test_trial_limits(caller, monkeypatch):
    now = 0
    monkeypatch.setattr(bought, "monotonic", lambda: now)
    command = "try redactor: hello"
    caller.ask.return_value.text = "x" * 1600
    assert exchange(caller, command)[1].count("x") == 1500
    assert "30 seconds between" in exchange(caller, command)[0]
    now = 30
    assert len(exchange(caller, command)) == 2
    for i in range(28):
        exchange(caller, command, str(i))
    assert "30 tries" in exchange(caller, command, "new")[0]
    assert caller.ask.await_count == 30
    now = 3600
    assert len(exchange(caller, command, "new")) == 2


def test_menu_and_shared_memory(caller):
    for question in ("what can you try?", "What did your team buy?"):
        (menu,) = exchange(caller, question)
        assert len(menu.splitlines()) == 3
        assert all(name in menu for name in ("nianniaw", "jasimarshad", "AVemmos (code)"))
    assert exchange(caller, "try Studio with: secret") == [bought.REFUSAL]
    assert "shared" in exchange(caller, "ask Memory Store: remember secret")[0]
    caller.ask.assert_not_awaited()
    exchange(caller, "test the memory store with: SUMMARY")
    assert caller.ask.await_args.args == (bought.MEMORY.address, "summary")


def test_public_log(caller, monkeypatch):
    question = "which agents are verified?"
    assert bought.STATUS not in exchange(caller, question)[0]
    assert not exchange(caller, json.dumps(report(passed=False)), chat.BENCHMARK)
    exchange(caller, json.dumps(report(agent=OTHER)), chat.BENCHMARK)
    caller.ask.assert_not_awaited()
    data = report(claim="private claim")
    data["checks"][0]["evidence"] = "private evidence"
    text = json.dumps(data)
    assert exchange(caller, text, chat.BENCHMARK) == [f"Recorded: {ADDRESS} passed"]
    address, body = caller.ask.await_args.args
    assert address == bought.MEMORY.address
    assert body.startswith("remember Benchmark tested Studio by River on ")
    assert body.endswith(
        " UTC: passed. Private-details check: passed. Source: Scout verification log."
    )
    assert "private claim" not in body and "private evidence" not in body
    assert caller.ask.await_args.kwargs["timeout"] == 20
    assert caller.ask.await_args.kwargs["retries"] == 0
    exchange(caller, text, chat.BENCHMARK)
    chat.startup()
    monkeypatch.setattr(live, "purchases", bought.Purchases(caller, Mock()))
    exchange(caller, text, chat.BENCHMARK)
    caller.ask.assert_awaited_once()
    assert exchange(caller, question)[0].endswith(bought.STATUS)
    assert bought.STATUS not in chat.handle(question)


def test_log_failure(caller, caplog):
    caller.ask.side_effect = RuntimeError("offline")
    assert exchange(caller, json.dumps(report()), chat.BENCHMARK) == [f"Recorded: {ADDRESS} passed"]
    assert "Memory Store" in caplog.text
    assert bought.STATUS not in exchange(caller, "which agents are verified?")[0]


def test_adapter_with_fake_transport(monkeypatch):
    from agents.scout.vendor_agent_call import ChatCaller

    async def run():
        async def deliver(address, msg):
            assert address == bought.REDACTOR.address
            assert msg.content[0].text == "example"
            for session, reply in [("old", "stale"), ("current", "clean")]:
                ctx = SimpleNamespace(send=AsyncMock(), session=session)
                await on_chat(ctx, address, chat_reply(reply))
                ctx.send.assert_awaited_once()
            return SimpleNamespace(status="sent")

        transport = SimpleNamespace(session="current", send=deliver)
        adapter = ChatCaller()
        monkeypatch.setattr(live, "purchases", bought.Purchases(adapter, lambda: transport))
        buyer = SimpleNamespace(session="buyer", send=AsyncMock())
        await on_chat(buyer, OTHER, chat_reply("try redactor: example"))
        assert buyer.send.await_count == 2
        await asyncio.wait_for(asyncio.gather(*adapter._tasks), timeout=1)
        assert buyer.send.await_count == 3
        assert buyer.send.await_args.args[1].content[0].text.startswith("clean\n\n")

    asyncio.run(run())


def test_two_badge_levels_and_owner_report_is_kept():
    send(json.dumps(report(requested_by="buyer")))
    assert "Tested by Benchmark" in chat.handle(ASK)
    status = chat.handle("which agents are verified?")
    assert "No marketplace agents are Verified yet." in status
    assert "Tested by Benchmark (a buyer asked for the test, and it passed)" in status
    send(json.dumps(report(requested_by="owner")))
    assert "Verified by Benchmark" in chat.handle(ASK)
    status = chat.handle("which agents are verified?")
    assert "Verified by Benchmark (the owner asked for the test)" in status
    assert "No marketplace agents are Verified yet." not in status
    assert send(json.dumps(report(requested_by="buyer", passed=True))).startswith("Kept:")
    assert "Verified by Benchmark" in chat.handle(ASK)
    assert send(json.dumps(report(requested_by="stranger"))) is None


def test_a_verified_agent_request_is_still_a_job():
    assert "Verified yet" not in chat.handle("I need a verified agent for translation, 20 credits")
