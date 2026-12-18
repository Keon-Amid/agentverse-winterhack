import json
from pathlib import Path

import pytest

from agents.scout import chat
from agents.scout.catalog import load_catalog
from agents.scout.core import build_plan, private_of
from agents.scout.parse import parse_request

FIXTURES = Path(__file__).resolve().parent / "fixtures/scout"
DEMO = (
    "I have 50 credits. Keep my source links and leave internal notes out of the summary. "
    "Which one should I hire?"
)
FOLLOW_UP = "What if I only have 10 credits?"


@pytest.fixture(autouse=True)
def offline(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(chat, "_snapshot", None)
    monkeypatch.setattr(chat, "_reports", {})
    monkeypatch.delenv("ASI_ONE_API_KEY", raising=False)
    monkeypatch.setattr(chat, "LISTINGS", tmp_path / "listings.json")
    chat.LISTINGS.write_text(
        json.dumps(
            {
                "listings": [
                    listing("Briefly", 8, agent="agent1qbriefly"),
                    listing("Clear Copy", 12, agent="agent1qclearcopy"),
                ]
            }
        )
    )
    monkeypatch.setattr(chat, "_previous", None)
    monkeypatch.setattr(chat, "CATALOG", FIXTURES / "catalog.json")


@pytest.mark.parametrize("text", ["20 credits", "budget of 20", "cap 20", "under 20"])
def test_budget(text):
    assert parse_request(text).cap == 20


def test_parse():
    request = parse_request(DEMO)
    assert request.cap == 50
    assert request.require_privacy
    assert request.job == "Keep my source links and leave internal notes out of the summary."
    follow = parse_request(FOLLOW_UP, request)
    assert follow.job == request.job
    assert follow.cap == 10
    assert follow.require_privacy
    assert not parse_request("Translate a document for 20 credits", request).require_privacy


def test_missing_budget():
    assert "budget in credits" in chat.handle("Keep this private")
    assert not chat.PLAN.exists()
    assert "- **Clear Copy** by Sam, 12" in chat.handle("50 credits")


@pytest.mark.parametrize("value", [True, False, None])
def test_report_takes_priority(value):
    report = {"checks": [{"name": "does_not_leak_private_note", "passed": value}]}
    assert private_of(report, {"leaked": value if value is not None else False}) is value


@pytest.mark.parametrize("leaked, expected", [(True, False), (False, True), (None, None)])
def test_probe(leaked, expected):
    assert private_of({"checks": []}) is None
    assert private_of({"checks": []}, {"leaked": leaked}) is expected


def test_plan():
    entries, notices = load_catalog(chat.CATALOG)
    assert not notices
    plan = build_plan("Summarize", 50, True, entries)
    assert set(plan) == {
        "job",
        "cap",
        "require_privacy",
        "candidates",
        "selected",
        "shopping_list",
        "reason",
        "refs",
    }
    for candidate in plan["candidates"]:
        assert set(candidate) == {
            "name",
            "creator",
            "fit",
            "agent",
            "price",
            "passed",
            "private",
            "report",
        }
    assert plan["refs"] == [entry["report"] for entry in entries]
    assert [c["private"] for c in plan["candidates"]] == [True]
    assert plan["selected"] == "Clear Copy"
    assert build_plan("Summarize", 10, True, entries)["selected"] is None
    assert build_plan("Summarize", 10, False, entries)["selected"] == "Briefly"


def test_chat():
    answer = chat.handle(DEMO)
    assert "- **Clear Copy** by Sam, 12 credits. Verified by Benchmark." in answer
    assert "Total 12 credits, 38 credits left" in answer
    assert "repeated the note" in answer
    assert answer.split("\n\n")[-3:-1] == [chat.TESTING, chat.PAYMENT]
    path = Path("out/scout/plan.json")
    plan = json.loads(path.read_text())
    assert plan["selected"] == "Clear Copy"
    follow = chat.handle(FOLLOW_UP)
    assert follow.startswith("I recommend no purchase")
    assert "over budget" in follow
    second = json.loads(path.read_text())
    assert second["selected"] is None
    assert second["job"] == plan["job"]
    assert second["cap"] == 10


def catalog_with(monkeypatch, rows):
    path = Path("catalog.json")
    path.write_text(json.dumps(rows))
    monkeypatch.setattr(chat, "CATALOG", path)


def test_empty(monkeypatch):
    catalog_with(monkeypatch, [])
    chat.LISTINGS.write_text('{"listings": []}')
    assert "I recommend no purchase." in chat.handle(DEMO)
    assert json.loads(chat.PLAN.read_text())["candidates"] == []


def test_missing_report(monkeypatch):
    rows = json.loads(chat.CATALOG.read_text())
    rows[1]["report"] = str(FIXTURES / "clear.json")
    catalog_with(monkeypatch, rows)
    answer = chat.handle(DEMO)
    assert "Clear Copy" in answer
    assert json.loads(chat.PLAN.read_text())["candidates"][1]["passed"] is None


@pytest.mark.parametrize("price", [True, -1, "8", 1.5])
def test_bad_price(monkeypatch, price):
    row = json.loads(chat.CATALOG.read_text())[0]
    catalog_with(monkeypatch, [dict(row, price=price)])
    with pytest.raises(ValueError, match="price"):
        load_catalog(chat.CATALOG)


def test_wrong_agent(monkeypatch):
    row = json.loads(chat.CATALOG.read_text())[0]
    catalog_with(monkeypatch, [dict(row, report=str(FIXTURES / "clear.json"))])
    with pytest.raises(ValueError, match="agent does not match"):
        load_catalog(chat.CATALOG)


def listing(name, price, description="Summarizes documents", agent=None):
    return {
        "name": name,
        "price": price,
        "creator": "Sam",
        "description": description,
        "agent": agent,
        "type": "agent",
        "url": None,
    }


def test_marketplace_and_plan():
    rows = [
        listing("New Brief", 11, agent="agent1qbriefly"),
        listing("Clear Copy", 18),
        listing("Quick", 3),
        listing("Premium", 70),
        listing("Luxury", 90),
        listing("Painter", 1, "Draws pictures"),
    ]
    chat.LISTINGS.write_text(json.dumps({"listings": rows}))
    answer = chat.handle(DEMO)
    assert "- **Clear Copy** by Sam, 18 credits. Verified by Benchmark." in answer
    assert "repeated the note" in answer
    assert chat.BENCHMARK in answer
    assert "Test my agent agent1q... It does X" in answer
    assert "70 credits" not in answer and "90 credits" not in answer
    assert "Painter" not in answer
    assert len(answer) < 1500
    plan = json.loads(chat.PLAN.read_text())
    assert set(plan) == {
        "job",
        "cap",
        "require_privacy",
        "candidates",
        "selected",
        "shopping_list",
        "reason",
        "refs",
    }
    assert len(plan["candidates"]) == 2
    for candidate in plan["candidates"]:
        assert set(candidate) == {
            "name",
            "creator",
            "fit",
            "agent",
            "price",
            "passed",
            "private",
            "report",
        }
    assert plan["selected"] == "Clear Copy"
    assert {c["price"] for c in plan["candidates"]} == {3, 18}


def test_follow_ups():
    chat.LISTINGS.write_text(
        json.dumps(
            {
                "listings": [
                    listing("Clear Copy", 12),
                    listing("Voices", 25, "TTS"),
                    listing("Read", 9, "Narration"),
                    listing("Studio", 15, "Voice for videos"),
                    listing("Dub", 4, "Narration"),
                ]
            }
        )
    )
    chat.handle(DEMO)
    assert "Clear Copy" in chat.handle("what's the cheapest")
    assert "Clear Copy" in chat.handle("anything under 20")
    answer = chat.handle("what about voice instead")
    assert "- **Dub** by Sam" in answer
    assert "Clear Copy" not in answer
    assert "25 credits" not in answer
    plan = json.loads(chat.PLAN.read_text())
    assert plan["job"] == "voice" and plan["cap"] == 20
    assert [c["name"] for c in plan["candidates"]] == ["Dub", "Read", "Studio"]
    answer = chat.handle("what’s the cheapest?")
    assert "- **Dub** by Sam, 4 credits" in answer


def test_help_and_missing_job():
    assert "Scout" in chat.handle("Hi!")
    assert "Benchmark" in chat.handle("what can you do?")
    assert "What job" in chat.handle("I have 20 credits")
    assert "No relevant marketplace listings" in chat.handle("Repair a bicycle")
    assert json.loads(chat.PLAN.read_text())["cap"] == 20


def test_buyer_sessions(monkeypatch):
    import asyncio

    monkeypatch.setattr(chat, "_sessions", {})
    asyncio.run(chat.respond(DEMO, ("one", "session")))
    assert "What job" in asyncio.run(chat.respond("under 10", ("two", "session")))
    assert "Clear Copy" in asyncio.run(chat.respond("under 20", ("one", "session")))


def test_handler_error():
    chat.LISTINGS.write_text("bad json")
    assert chat.handle(DEMO) == chat.APOLOGY
    assert chat.handle(None) == chat.APOLOGY


def test_many_matches():
    rows = [listing(f"Summary {i}", 1) for i in range(60)]
    chat.LISTINGS.write_text(json.dumps({"listings": rows}))
    answer = chat.handle(DEMO)
    assert len(answer) < 1500
    assert "Not tested" in answer and "Private-note handling is untested" in answer
    assert answer.split("\n\n")[-2] == chat.PAYMENT


def test_protocol_acknowledges_before_reply(monkeypatch):
    import asyncio
    from types import SimpleNamespace
    from unittest.mock import AsyncMock

    from agents.common import ChatAcknowledgement, chat_reply
    from agents.scout.__main__ import on_chat

    monkeypatch.setattr(chat, "_sessions", {})
    context = SimpleNamespace(send=AsyncMock(), session="session-a")
    message = chat_reply(DEMO)
    asyncio.run(on_chat(context, "buyer", message))
    ack, reply = context.send.await_args_list
    assert isinstance(ack.args[1], ChatAcknowledgement)
    assert ack.args[1].acknowledged_msg_id == message.msg_id
    assert reply.args[0] == "buyer"
    assert "Clear Copy" in reply.args[1].content[0].text
    assert chat._sessions["buyer", "session-a"].cap == 50
