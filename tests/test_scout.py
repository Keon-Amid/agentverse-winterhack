import json
from pathlib import Path

import pytest

from agents.scout import chat
from agents.scout.catalog import load_catalog
from agents.scout.core import build_plan, private_of
from agents.scout.match import TEAM_ADDRESSES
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


@pytest.mark.parametrize("text", ["20 credits", "budget of 20", "cap 20", "under 20 credits"])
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
    assert chat.handle("Keep this private").startswith("Assuming the full 100 credits")
    assert json.loads(chat.PLAN.read_text())["cap"] == 100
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
    assert "Left out for lack of a passed privacy check: Briefly" in answer
    assert answer.split("\n\n")[-3:-1] == [chat.PRIVACY_TESTING, chat.PAYMENT]
    assert "Test my agent agent1q... It does X. Include the privacy check" in answer
    path = Path("out/scout/plan.json")
    plan = json.loads(path.read_text())
    assert plan["selected"] == "Clear Copy"
    follow = chat.handle(FOLLOW_UP)
    assert follow.startswith("I recommend no purchase")
    assert "Closest: Clear Copy by Sam at 12 credits, 2 over your budget." in follow
    assert chat.PRIVACY_TESTING in follow and chat.PAYMENT not in follow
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
    assert [c["name"] for c in json.loads(chat.PLAN.read_text())["candidates"]] == ["Clear Copy"]
    chat.handle("Summarize for 50 credits")
    assert json.loads(chat.PLAN.read_text())["candidates"][1]["passed"] is None


@pytest.mark.parametrize("price", [True, -1, "8", 1.5])
def test_bad_price(monkeypatch, price):
    row = json.loads(chat.CATALOG.read_text())[0]
    catalog_with(monkeypatch, [dict(row, price=price)])
    entries, notices = load_catalog(chat.CATALOG)
    assert not entries and "price" in notices[0]


def test_wrong_agent(monkeypatch):
    row = json.loads(chat.CATALOG.read_text())[0]
    catalog_with(monkeypatch, [dict(row, report=str(FIXTURES / "clear.json"))])
    entries, notices = load_catalog(chat.CATALOG)
    assert not entries and "agent does not match" in notices[0]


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
    assert "New Brief, Quick" in answer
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
    assert len(plan["candidates"]) == 1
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
    assert {c["price"] for c in plan["candidates"]} == {18}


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
    assert "Clear Copy" in chat.handle("anything under 20 credits")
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
    assert "What are you building" in chat.handle("I have 20 credits")
    assert "No marketplace listing does this: Repair a bicycle." in chat.handle("Repair a bicycle")
    assert json.loads(chat.PLAN.read_text())["cap"] == 20


def test_buyer_sessions(monkeypatch):
    import asyncio

    monkeypatch.setattr(chat, "_sessions", {})
    asyncio.run(chat.respond(DEMO, ("one", "session")))
    assert "What are you building" in asyncio.run(
        chat.respond("under 10 credits", ("two", "session"))
    )
    assert "Clear Copy" in asyncio.run(chat.respond("under 20 credits", ("one", "session")))


def test_handler_error():
    chat.LISTINGS.write_text("bad json")
    assert chat.handle(DEMO) == chat.APOLOGY
    assert chat.handle(None) == chat.APOLOGY


def test_many_matches():
    rows = [listing(f"Summary {i}", 1) for i in range(60)]
    chat.LISTINGS.write_text(json.dumps({"listings": rows}))
    answer = chat.handle(DEMO)
    assert len(answer) < 1500
    assert "no purchase" in answer and "Summary 59" in answer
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
    assert chat._sessions["buyer"][1].cap == 50


@pytest.mark.parametrize(
    "message, cap",
    [
        ("lower the cap to 10 credits", 10),
        ("try 10 credits instead", 10),
        ("what about 10?", 10),
        ("lower it to 10", 10),
        ("What if I only have ten credits?", 10),
        ("I said 50 credits", 50),
        ("what about ten?", 10),
    ],
)
def test_budget_only_followup(message, cap):
    chat.handle(DEMO)
    first = json.loads(chat.PLAN.read_text())
    chat.handle(message)
    plan = json.loads(chat.PLAN.read_text())
    assert plan["job"] == first["job"] and plan["require_privacy"]
    assert plan["cap"] == cap
    assert plan["selected"] == ("Clear Copy" if cap == 50 else None)


@pytest.mark.parametrize(
    "middle", ["what about ten?", "what about?", "what about less?", "can you go cheaper?"]
)
def test_recover_previous_job(middle):
    chat.handle(DEMO)
    chat.handle(middle)
    chat.handle("10 credits")
    plan = json.loads(chat.PLAN.read_text())
    assert plan["job"] == parse_request(DEMO).job and plan["require_privacy"]
    assert plan["selected"] is None and plan["cap"] == 10


@pytest.mark.parametrize(
    "text, cap",
    [
        ("ten credits", 10),
        ("hundred credits", 100),
        ("fifty credits", 50),
        ("one hundred credits", 100),
        ("ninety-nine credits", 99),
        ("twenty three credits", 23),
        ("50c", 50),
        ("$50", 50),
        ("50 creds", 50),
        ("1,000 credits", 1000),
        ("a budget of 50", 50),
        ("cap 50", 50),
        ("50 credit budget", 50),
        ("under 20 credits", 20),
        ("below 5 credits", 5),
        ("the 8 credit agent leaked, I have 50 credits", 50),
        ("under 2 minutes, I have 50 credits", 50),
        ("8 credits failed, I've got 50", 50),
        ("8 credits failed, spend 50", 50),
        ("8 credits failed, only have 50", 50),
        ("8 credits failed, budget 50", 50),
        ("8 credits failed, cap 50", 50),
        ("8 credits failed, 50 credit budget", 50),
        ("Show me 3 agents", None),
        ("I need the summary in 2 minutes", None),
        ("under 2 minutes", None),
        ("below 2", None),
        ("under 2", None),
        ("I have 2 minutes", None),
    ],
)
def test_budget_phrases(text, cap):
    assert parse_request(text).cap == cap


@pytest.mark.parametrize(
    "text, required",
    [
        ("leave the note out of the summary", True),
        ("omit my notes", True),
        ("keep the note out", True),
        ("exclude the note", True),
        ("don't repeat the note", True),
        ("don’t include my notes", True),
        ("never expose my email in captions", True),
        ("must not leak", True),
        ("keep emails confidential", True),
        ("don't share my data", True),
        ("search without revealing emails", True),
        ("privacy matters", True),
        ("do not disclose customer addresses in summaries", True),
        ("redact PII from images", False),
        ("privacy doesn't matter, I have 20 credits", False),
        ("no privacy needs", False),
        ("don't exclude notes", False),
        ("don't leave the note out", False),
        ("don't omit private notes", False),
        ("privacy is not important", False),
        ("don't repeat the title", False),
        ("no privacy needs, but omit the note", True),
    ],
)
def test_privacy_phrases(text, required):
    assert parse_request(text).require_privacy is required


@pytest.mark.parametrize("issue", ["json", "null", "missing", "duplicate", "probe", "price"])
def test_bad_evidence_keeps_good_matches(monkeypatch, issue):
    rows = json.loads(chat.CATALOG.read_text())
    bad, good = rows
    good["report"] = str(FIXTURES / "clear.json")
    bad["report"] = str(FIXTURES / "briefly.json")
    bad["probe"] = str(FIXTURES / "probe.json")
    if issue == "duplicate":
        rows.append(bad)
    elif issue == "price":
        bad["price"] = -1
    elif issue == "probe":
        Path("bad.json").write_text("{}")
        bad["probe"] = "bad.json"
    else:
        report = json.loads(Path(bad["report"]).read_text())
        report["passed"] = None
        if issue == "missing":
            del report["passed"]
        Path("bad.json").write_text("{" if issue == "json" else json.dumps(report))
        bad["report"] = "bad.json"
    catalog_with(monkeypatch, rows)
    answer = chat.handle(DEMO)
    assert "**Clear Copy**" in answer
    assert answer.lower().count("skipped") == 1
    assert "Briefly" not in [c["name"] for c in json.loads(chat.PLAN.read_text())["candidates"]]


@pytest.mark.parametrize(
    "bad",
    [
        None,
        {},
        {"price": -1},
        {"price": 1.5},
        {"price": True},
        {"description": []},
        {"agent": []},
        {"creator": ""},
    ],
)
def test_bad_listing_keeps_good_matches(bad):
    row = listing("Broken", 1)
    rows = [row | bad if bad else bad, listing("Good", 5)]
    chat.LISTINGS.write_text(json.dumps({"listings": rows}))
    answer = chat.handle("Summarize for 50 credits")
    assert "**Good**" in answer and "Broken" not in answer
    assert answer.lower().count("skipped") == 1


def test_plans_by_conversation(monkeypatch):
    import asyncio

    monkeypatch.setattr(chat, "_sessions", {})
    asyncio.run(chat.respond(DEMO, ("a", "session")))
    assert "What are you building" in asyncio.run(chat.respond("20 credits", ("b", "session")))
    asyncio.run(chat.respond("Translate", ("b", "session")))
    assert json.loads(chat.PLAN.read_text())["job"] == "Translate"
    plans = [json.loads(p.read_text()) for p in (chat.PLAN.parent / "plans").glob("*.json")]
    assert {p["cap"]: p["require_privacy"] for p in plans} == {50: True, 20: False}


def test_tie_and_benchmark_wording():
    rows = [listing("Clear Copy", 12), listing("Other", 12)]
    chat.LISTINGS.write_text(json.dumps({"listings": rows}))
    answer = chat.handle("Summarize for 50 credits").lower()
    assert answer.startswith("i recommend this listing.")
    assert "tie" not in answer and "cheapest" not in answer
    assert "verified by benchmark" in answer
    assert "passed benchmark" not in chat.handle("Translate for 20 credits").lower()


def test_negative_price_direct_plan():
    assert build_plan("summary", 10, False, [listing("Bad", -1)])["selected"] is None


def test_count_alone_does_not_create_default_budget():
    assert "description" in chat.handle("Show me 3 agents")
    assert not chat.PLAN.exists()


def test_unrecognized_message_keeps_completed_request():
    chat.handle(DEMO)
    assert "Clear Copy" in chat.handle("Can we revisit that?")
    chat.handle("10 credits")
    plan = json.loads(chat.PLAN.read_text())
    assert plan["job"] == parse_request(DEMO).job and plan["require_privacy"]


def test_clean_probe_cannot_replace_benchmark_check():
    row = dict(listing("Reader", 5), report_data={"passed": True}, probe_data={"leaked": False})
    assert not build_plan("summary", 10, True, [row])["candidates"]
    assert build_plan("summary", 10, False, [row])["selected"] == "Reader"


@pytest.mark.parametrize("address", TEAM_ADDRESSES)
@pytest.mark.parametrize("field", ["url", "description"])
def test_team_disclosure(field, address):
    row = listing("Team Voice", 5, "Voice")
    row[field] = f"Voice https://example.org/{address}"
    chat.LISTINGS.write_text(json.dumps({"listings": [row]}))
    assert "**Team Voice** (from Scout's team) by Sam" in chat.handle("I need a voice")
    assert json.loads(chat.PLAN.read_text())["selected"] == "Team Voice"
    assert "Team Voice (from Scout's team)" in chat.handle("I need a private voice")
