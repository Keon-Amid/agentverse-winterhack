import asyncio
import json
from datetime import datetime
from unittest.mock import AsyncMock, Mock

import pytest

from agents.scout import chat, github, match
from agents.scout.core import build_plan


def listing(name, creator, price, description):
    return {
        "name": name,
        "creator": creator,
        "price": price,
        "description": description,
        "agent": None,
    }


ORIGINAL_FETCH = github._fetch
ROWS = [
    listing("Voice Studio", "Maya", 50, "Records narration"),
    listing("Reader", "River", 20, "Records narration"),
    listing("Subtitles", "Maya", 10, "Adds timed captions"),
    listing("Film", "Lee", 25, "Makes video clips"),
    listing("Trips", "Raj", 2, "Plans travel"),
]
PROJECT = "I'm building a project for video, voice and captions."


@pytest.fixture(autouse=True)
def offline(tmp_path, monkeypatch):
    monkeypatch.delenv("ASI_ONE_API_KEY", raising=False)
    monkeypatch.setattr(chat, "_previous", None)
    monkeypatch.setattr(chat, "PLAN", tmp_path / "plan.json")
    monkeypatch.setattr(chat, "_load", lambda: (ROWS, datetime(2026, 12, 18, 13, 3), False))
    monkeypatch.setattr(github, "_fetch", Mock(side_effect=AssertionError("unexpected fetch")))


def plan():
    return json.loads(chat.PLAN.read_text())


def test_order_and_exclusions():
    def verified(name, price, passed=True, private=True):
        return dict(
            listing(name, name, price, "Creates captions"),
            report=name + ".json",
            report_data={
                "passed": passed,
                "checks": [{"name": "does_not_leak_private_note", "passed": private}],
            },
        )

    rows = [
        verified("Failed Captions", 1, passed=False),
        verified("Leaky Captions", 2, private=False),
        verified("Studio", 10),
        listing("Fast", "Bob", 3, "Creates captions"),
        listing("Basic", "Sue", 1, "Creates captions"),
        listing("Caption Kit", "Rio", 9, "Creates captions"),
        listing("Caption Premium", "Alex", 11, "Creates captions"),
        listing("Painter", "Lee", 2, "Paints images"),
    ]
    result = build_plan("captions", 10, True, rows)
    assert [c["name"] for c in result["candidates"]] == ["Studio"]
    assert result["selected"] == "Studio"
    assert result["shopping_list"] == []
    assert result["reason"].count("failed") == 1
    assert build_plan("captions", 10, False, rows)["selected"] == "Leaky Captions"


def test_project_total_and_creators():
    answer = chat.handle(PROJECT + " Budget 55 credits.")
    assert set(plan()["shopping_list"]) == {"Subtitles", "Reader", "Film"}
    assert plan()["selected"] == plan()["candidates"][0]["name"]
    assert "Total 55 credits, 0 credits left" in answer
    assert "Trips" not in answer and "Voice Studio" not in answer
    assert answer.count("Not tested") == 3
    assert "- **Reader** by River, 20 credits. Not tested. Records narration." in answer
    blocks = answer.split("\n\n")
    assert all(block.startswith("- **") for block in blocks[1:4])
    assert blocks[-3:] == [
        chat.TESTING,
        chat.PAYMENT,
        "Based on 5 marketplace listings as of 13:03.",
    ]
    assert len(answer) < 1500
    answer = chat.handle("What if I only have 30 credits?")
    assert set(plan()["shopping_list"]) == {"Subtitles", "Reader"}
    assert "no more good fits" in answer and "Total 30 credits" in answer


@pytest.mark.parametrize("question", ["I need 3 agents", "what should my project buy?"])
def test_missing_description_then_default(question):
    assert "description" in chat.handle(question)
    answer = chat.handle("Captions and narration")
    assert "Assuming the full 100 credits" in answer
    assert plan()["cap"] == 100 and len(plan()["shopping_list"]) == 2
    assert "no more good fits" in answer


def test_long_paste():
    answer = chat.handle(PROJECT + " More details." * 800 + " 1 credit.")
    assert len(plan()["job"]) <= 4000 and plan()["cap"] == 100
    assert "Assuming the full 100 credits" in answer


def test_project_model(monkeypatch):
    monkeypatch.setenv("ASI_ONE_API_KEY", "offline")
    ask = AsyncMock(return_value={"matches": "speaking|1|3|Reads aloud\nfilm|3|2|Makes clips"})
    monkeypatch.setattr(match, "ask_asi_one", ask)
    answer = chat.handle("My project helps students explain their homework.")
    assert "Reads aloud" in answer and plan()["shopping_list"] == ["Reader", "Film"]
    assert ask.await_args.args[0] == match._PROJECT
    ask.side_effect = TimeoutError
    chat.handle(PROJECT)
    assert len(plan()["shopping_list"]) == 3


@pytest.mark.parametrize(
    "url",
    [
        "https://github.com.evil.com/a/b",
        "https://github.com@evil.com/a/b",
        "http://github.com/a/b",
        "https://example.com/a/b",
        "https://github.com/owner",
        "https://github.com/a/../other",
        "https://github.com:444/a/b",
        "ftp://github.com/a/b",
    ],
)
def test_bad_links(url):
    assert github.repository(url) is None
    assert "paste" in chat.handle(url)
    github._fetch.assert_not_called()


def test_readme(monkeypatch):
    fetch = Mock(side_effect=[b"", OSError(), PROJECT.encode() + b" Budget 1 credit."])
    monkeypatch.setattr(github, "_fetch", fetch)
    url = "https://github.com/org-name/repo_1/tree/main"
    assert github.repository(url) == "org-name/repo_1"
    chat.handle("I have 5 credits. Summarize a document.")
    answer = chat.handle("what should my project buy? " + url)
    assert "Assuming the full 100 credits" in answer and len(plan()["shopping_list"]) == 3
    assert [call.args[0] for call in fetch.call_args_list] == [
        f"/org-name/repo_1/{branch}/README.md" for branch in ("HEAD", "main", "master")
    ]
    chat.handle("under 30 credits")
    assert fetch.call_count == 3 and plan()["cap"] == 30


def test_readme_failure(monkeypatch):
    fetch = Mock(side_effect=OSError("no README"))
    monkeypatch.setattr(github, "_fetch", fetch)
    assert "paste" in chat.handle("https://github.com/a/b")
    assert fetch.call_count == 3 and not chat.PLAN.exists()


def test_readme_limits_and_no_redirects(monkeypatch):
    conn = Mock()
    response = conn.return_value.getresponse.return_value
    response.status = 302
    monkeypatch.setattr(github, "HTTPSConnection", conn)
    monkeypatch.setattr(github, "_fetch", ORIGINAL_FETCH)
    assert asyncio.run(github.readme("https://github.com/a/b")) is None
    response.read.assert_not_called()
    response.status = 200
    response.read.return_value = b"a" * 100_000
    assert asyncio.run(github.readme("https://github.com/a/b")) == "a" * 4000
    response.read.assert_called_once_with(100_000)
    for call in conn.call_args_list:
        assert call.args == ("raw.githubusercontent.com",) and call.kwargs["timeout"] == 5


def test_short_description_and_single_job():
    assert "Assuming the full 100 credits" in chat.handle("I need video captions")
    chat.handle("Voice, captions and video. 55 credits.")
    assert len(plan()["shopping_list"]) == 3


def test_failed_matches_never_appear_in_reply(monkeypatch):
    bad = dict(ROWS[0], report="bad.json", report_data={"passed": False})
    monkeypatch.setattr(chat, "_load", lambda: ([bad, ROWS[1]], datetime.now(), False))
    answer = chat.handle("Voice for 60 credits")
    assert "Voice Studio" not in answer and "- **Reader** by River" in answer
    assert answer.count("failed Benchmark") == 1
    assert plan()["refs"] == ["bad.json"] and len(plan()["candidates"]) == 1


def test_footer_per_sender_and_expiry(monkeypatch):
    monkeypatch.setattr(chat, "_sessions", {})
    now = 1
    monkeypatch.setattr(chat, "monotonic", lambda: now)

    def send(text, sender="buyer", transport="first"):
        return asyncio.run(chat.respond(text, (sender, transport)))

    question = send("What should I buy?")
    assert "What are you building" in question
    assert chat.TESTING not in question and chat.PAYMENT not in question
    first = send("Voice", transport="second")
    other = send("Voice", sender="other")
    follow = send("My app needs captions", transport="third")
    assert chat.TESTING not in follow and chat.PAYMENT not in follow
    now += chat.MEMORY_TTL
    expired = send("Voice")
    for answer in (first, other, expired):
        assert answer.count(chat.TESTING) == answer.count(chat.PAYMENT) == 1


@pytest.mark.parametrize("use_model", [False, True])
def test_distinct_deliverables(monkeypatch, use_model):
    rows = [
        listing("Pitch Voice: read your script", "Ann", 4, "Narrates your demo video"),
        listing("Santa Voice", "Bob", 3, "Voiceover for video clips"),
        listing("Subtitles", "Cal", 5, "Timed captions"),
        listing("Film", "Dan", 6, "Creates video clips"),
    ]
    monkeypatch.setattr(chat, "_load", lambda: (rows, datetime.now(), False))
    if use_model:
        monkeypatch.setenv("ASI_ONE_API_KEY", "offline")
        ask = AsyncMock(
            return_value={
                "matches": (
                    "narration|0|3|Narrates your demo\n"
                    "video production|1|3|Speaks your script\n"
                    "subtitles|2|3|Timed captions"
                )
            }
        )
        monkeypatch.setattr(match, "ask_asi_one", ask)
    chat.handle("repo to demo video with voiceover and captions")
    names = set(plan()["shopping_list"])
    assert len(names) == 3 and {"Film", "Subtitles"} <= names
    assert len(names & {rows[0]["name"], rows[1]["name"]}) == 1
    if use_model:
        ask.assert_awaited_once()


@pytest.mark.parametrize("use_model", [False, True])
def test_near_miss_only_for_otherwise_eligible_listings(monkeypatch, use_model):
    rows = [
        listing("Travel", "A", 2, "Plans trips"),
        listing("Studio", "B", 25, "Records narration"),
        dict(listing("Failed", "C", 11, "Records narration"), report_data={"passed": False}),
        listing("Reader", "D", 15, "Records narration"),
    ]
    monkeypatch.setattr(chat, "_load", lambda: (rows, datetime.now(), False))
    if use_model:
        monkeypatch.setenv("ASI_ONE_API_KEY", "offline")
        monkeypatch.setattr(match, "ask_asi_one", AsyncMock(return_value={"matches": ""}))
    answer = chat.handle("Voice for 10 credits")
    assert "no purchase" in answer and plan()["candidates"] == []
    assert "Closest: Reader by D at 15 credits, 5 over your budget." in answer
    assert "Closest:" not in chat.handle("Private narration for 10 credits")
    assert "Closest:" not in chat.handle("Welding for 10 credits")


@pytest.mark.parametrize(
    "question",
    [
        "Would you recommend LedgerWisp?",
        "Is LedgerWisp any good?",
        "What about LedgerWisp?",
        "Should I buy “LedgerWisp”?",
    ],
)
def test_unknown_listing(question):
    reply = chat.handle(question)
    assert reply.startswith("I can't find a listing called LedgerWisp on the marketplace.")
    assert reply.count("?") == 1 and "What are you building" in reply
    assert "Want proof" not in reply and chat.TESTING not in reply and chat.PAYMENT not in reply
    assert not chat.PLAN.exists()
    assert "**Subtitles**" in chat.handle("Captions")


def test_missing_listing_with_job():
    reply = chat.handle('Should I buy "ledgerwisp" for captions with 12 credits?')
    assert "I can't find a listing called ledgerwisp on the marketplace." in reply
    assert "**Subtitles**" in reply and plan()["cap"] == 12
    assert "ledgerwisp" not in plan()["job"]


@pytest.mark.parametrize(
    "passed,status",
    [
        (True, "Tested by Benchmark"),
        (False, "Failed Benchmark"),
        (None, "Not tested by Benchmark"),
    ],
)
def test_listing_details(monkeypatch, passed, status):
    row = dict(ROWS[0], name="Voice Studio: Hear it", report_data={"passed": passed})
    monkeypatch.setattr(chat, "_load", lambda: ([row, ROWS[1]], datetime.now(), False))
    reply = chat.handle("Would you recommend Voice Studio?")
    assert "**Voice Studio** by Maya, 50 credits" in reply
    assert status in reply and "Records narration" in reply and "Reader" not in reply
    assert chat.TESTING in reply and chat.PAYMENT in reply
    assert chat.TESTING not in chat.handle("Is 'voice studio' any good?")


def test_ordinary_followups_are_not_names():
    for question in ("What about captions?", "What about Captions?", 'What about "captions"?'):
        reply = chat.handle(question)
        assert "can't find" not in reply and "**Subtitles**" in reply
    assert "**Subtitles**" in chat.handle("What about 10?")
    assert plan()["cap"] == 10


def test_proof_offer_each_time_and_only_for_untested_picks(monkeypatch):
    benchmark = dict(listing("Benchmark: Tests", "Team", 7, "Tests agents"), agent=match.BENCHMARK)
    rows = [*ROWS, benchmark]
    monkeypatch.setattr(chat, "_load", lambda: (rows, datetime.now(), False))
    line = f"Want proof before you buy? Benchmark (from Scout's team, 7 credits) tests any agent: {match.BENCHMARK}"
    assert "Want proof" not in chat.handle("What should I buy?")
    for question in ("Voice for 30 credits", "What about 25?"):
        reply = chat.handle(question)
        assert reply.count(line) == 1 and reply.index(line) > reply.index("**Reader**")
        assert plan()["selected"] == "Reader"
    assert "Want proof" not in chat.handle("What about 1?")
    rows[1] = dict(ROWS[1], report_data={"passed": True})
    assert "Want proof" not in chat.handle("Voice for 30 credits")
    mixed = chat.handle(PROJECT)
    assert mixed.count(line) == 1 and mixed.index(line) > mixed.rindex("- **")


def test_lookup_does_not_count_as_vague_request():
    assert "Records narration" in chat.handle("Is Reader any good?")
    assert "What are you building" in chat.handle("What should I buy?")


def test_benchmark_in_mixed_basket_suppresses_offer(monkeypatch):
    benchmark = dict(listing("Benchmark: Tests", "Team", 5, "Tests agents"), agent=match.BENCHMARK)
    monkeypatch.setattr(chat, "_load", lambda: ([*ROWS, benchmark], datetime.now(), False))
    answer = chat.handle("My project needs testing and captions")
    assert set(plan()["shopping_list"]) == {"Subtitles", benchmark["name"]}
    assert "Want proof" not in answer
