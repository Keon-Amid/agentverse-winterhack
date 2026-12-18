"""Matching on saved real marketplace listings. Nothing here uses the network."""

import asyncio
import json
from datetime import datetime
from pathlib import Path
from unittest.mock import AsyncMock, Mock

import pytest

from agents.scout import chat, github, match
from agents.scout.core import build_plan

MARKET = Path(__file__).parent / "fixtures" / "scout" / "market.json"
LISTINGS = json.loads(MARKET.read_text(encoding="utf-8"))["listings"]
NAMES = {row["name"]: row for row in LISTINGS}
DEMO = (
    "What should my project buy? We're making a tool that helps hackathon teams record and "
    "explain their demo. 60 credits"
)
# Message, budget, and the fewest picks a buyer should get from the keyword fallback.
MESSAGES = [
    (DEMO, 60, 2),
    ("I need a voice for my demo video, 20 credits", 20, 1),
    ("narrated demo video with captions, 60 credits", 60, 2),
    (
        (
            "What should my project buy? We're building a trading agent that watches crypto "
            "markets and places testnet trades. 50 credits"
        ),
        50,
        2,
    ),
    (
        (
            "What should my project buy? We're building a research assistant that answers "
            "questions with sources. 40 credits"
        ),
        40,
        2,
    ),
    (
        (
            "What should my project buy? We're building a customer support bot for a small "
            "online shop. 100 credits"
        ),
        100,
        2,
    ),
    ("I just need any 3 agents that work well together for under 30 credits", 30, 2),
]


@pytest.fixture(autouse=True)
def offline(tmp_path, monkeypatch):
    monkeypatch.delenv("ASI_ONE_API_KEY", raising=False)
    monkeypatch.setattr(chat, "_previous", None)
    monkeypatch.setattr(chat, "PLAN", tmp_path / "plan.json")
    monkeypatch.setattr(chat, "_load", lambda: (LISTINGS, datetime(2026, 12, 18, 13, 29), False))
    monkeypatch.setattr(github, "_fetch", Mock(side_effect=AssertionError("unexpected fetch")))
    monkeypatch.setattr(match, "_cache", {})
    monkeypatch.setattr(match, "_pending", {})


def plan():
    return json.loads(chat.PLAN.read_text())


def picks():
    result = plan()
    names = result["shopping_list"] or ([result["selected"]] if result["selected"] else [])
    return [next(c for c in result["candidates"] if c["name"] == name) for name in names]


def model(monkeypatch, **kwargs):
    monkeypatch.setenv("ASI_ONE_API_KEY", "offline")
    ask = AsyncMock(**kwargs)
    monkeypatch.setattr(match, "ask_asi_one", ask)
    return ask


def shown(cap):
    return [row for row in LISTINGS if row["price"] <= cap and row["name"] != "Scout"]


def index(prefix, cap):
    """The index the model would use: its table holds only listings within budget."""
    return next(i for i, row in enumerate(shown(cap)) if row["name"].startswith(prefix))


def check_rules(chosen, cap):
    """Every pick is a real listing at its real price, and the basket rules hold."""
    for pick in chosen:
        real = NAMES[pick["name"]]
        assert (pick["creator"], pick["price"]) == (real["creator"], real["price"])
        assert pick["fit"].strip()
    creators = [pick["creator"].casefold() for pick in chosen]
    assert len(set(creators)) == len(creators) <= 3
    assert sum(pick["price"] for pick in chosen) <= cap


@pytest.mark.parametrize(("message", "cap", "fewest"), MESSAGES)
def test_keyword_fallback_finds_picks(message, cap, fewest):
    answer = chat.handle(message)
    chosen = picks()
    assert len(chosen) >= fewest, answer
    assert "no purchase" not in answer
    assert plan()["cap"] == cap
    check_rules(chosen, cap)


def test_fake_model_picks_are_used(monkeypatch):
    voice, script, tester = (
        index(name, 60) for name in ("🎅 Santa Voice", "MediaDirector", "Agent Tester")
    )
    ask = model(
        monkeypatch,
        return_value={
            "matches": (
                f"narration|{voice}|fit|Reads the demo aloud as an MP3\n"
                f"demo script|{script}|partial|Writes a 30-second demo script\n"
                f"testing|{tester}|no|Checks agent replies, not the recording"
            )
        },
    )
    answer = chat.handle(DEMO)
    chosen = picks()
    assert [pick["name"] for pick in chosen] == [shown(60)[i]["name"] for i in (voice, script)]
    assert "Reads the demo aloud as an MP3" in answer
    assert "Checks agent replies" not in answer and "Partial fit" not in answer
    check_rules(chosen, 60)
    instructions, data, _ = ask.await_args.args
    assert instructions == match._PROJECT
    # The model sees every other listing within budget, and no creator names.
    assert len(data["listings"].splitlines()) == len(shown(60)) + 1
    assert not any(
        row["creator"] in data["listings"] for row in LISTINGS if len(row["creator"]) > 6
    )


@pytest.mark.parametrize(
    "result",
    [
        {"side_effect": TimeoutError},
        {"side_effect": RuntimeError("model down")},
    ],
)
def test_model_failure_falls_back(monkeypatch, result):
    expected = match.local_matches(DEMO, LISTINGS, True)
    ask = model(monkeypatch, **result)
    assert asyncio.run(match.rank(DEMO, LISTINGS, True, 60)) == expected
    ask.assert_awaited_once()
    assert expected


@pytest.mark.parametrize(
    "result",
    [
        {"return_value": {"matches": "Sure! Here are some great agents for you."}},
        {"return_value": {"matches": "voice|not a number|3|Speaks"}},
        {"return_value": {"wrong": "shape"}},
        {"return_value": None},
        {"return_value": {"matches": ""}},
        {"return_value": {"matches": "voice|0|no|Removes emails"}},
        {"return_value": {"matches": "voice|0|fit|  "}},
    ],
)
@pytest.mark.parametrize("project", [True, False])
def test_unusable_model_answer_means_no_purchase(monkeypatch, result, project):
    model(monkeypatch, **result)
    assert asyncio.run(match.rank("voice", LISTINGS, project, 100)) == []


def test_slow_model_times_out(monkeypatch):
    async def slow(*args):
        await asyncio.sleep(60)

    monkeypatch.setattr(match, "MODEL_TIMEOUT", 0.01)
    monkeypatch.setenv("ASI_ONE_API_KEY", "offline")
    monkeypatch.setattr(match, "ask_asi_one", slow)
    answer = chat.handle(DEMO)
    assert len(picks()) >= 2 and "no purchase" not in answer


def test_model_cannot_add_a_listing(monkeypatch):
    voice = index("🎅 Santa Voice", 20)
    real = shown(20)[voice]
    model(
        monkeypatch,
        return_value={
            "matches": (
                f"narration|{len(shown(20))}|fit|Invented Voice Pro by nobody, 1 credit\n"
                "narration|-1|fit|Negative index\n"
                "narration|Invented Agent|3|A name instead of an index\n"
                f"narration|{voice}|fit|Reads the demo aloud"
            )
        },
    )
    rows = asyncio.run(match.rank("voice for my demo", LISTINGS, False, 20))
    assert [row["name"] for row in rows] == [real["name"]]
    assert (rows[0]["price"], rows[0]["creator"]) == (real["price"], real["creator"])


def test_model_rows_on_one_line():
    text = "narration|4|fit|Reads aloud|demo script|7|partial|Writes the script"
    rows = match.parse_matches(text, LISTINGS, project=True)
    assert rows == [("voice", 4, 3, "Reads aloud"), ("script", 7, 2, "Writes the script")]


def test_model_never_sees_listings_over_budget(monkeypatch):
    ask = model(monkeypatch, return_value={"matches": ""})
    asyncio.run(match.rank("voice", LISTINGS, False, 4))
    table = ask.await_args.args[1]["listings"].splitlines()[1:]
    assert table and all(int(line.split(" | ")[3]) <= 4 for line in table)


def test_three_creators_and_budget(monkeypatch):
    # Three needs, but two of the listings share a creator and the budget fits only two.
    by_creator = {}
    for row in LISTINGS:
        by_creator.setdefault(row["creator"], []).append(row)
    pair = next(rows[:2] for rows in by_creator.values() if len(rows) >= 2)
    other = next(r for r in LISTINGS if r["creator"] != pair[0]["creator"] and r["price"] > 0)
    cap = max(row["price"] for row in (*pair, other)) + min(row["price"] for row in pair)
    rows = [f"need {n}|{shown(cap).index(row)}|fit|Fit {n}" for n, row in enumerate((*pair, other))]
    model(monkeypatch, return_value={"matches": "\n".join(rows)})
    matches = asyncio.run(match.rank("a project", LISTINGS, True, cap))
    result = build_plan("a project", cap, False, matches, project=True)
    chosen = [c for c in result["candidates"] if c["name"] in result["shopping_list"]]
    assert chosen
    check_rules(chosen, cap)
    assert not {pair[0]["name"], pair[1]["name"]} <= set(result["shopping_list"])


def test_nothing_fits_is_said_plainly():
    answer = chat.handle("I need a submarine welding certification, 20 credits")
    assert plan()["selected"] is None and "no purchase" in answer


def test_scout_never_reaches_model_or_plan(monkeypatch):
    base = dict(LISTINGS[0], price=1, description="Voice", creator="mlgquickscopingswagtro")
    own = [
        dict(base, name="Scout"),
        dict(base, name="Scout: What to Buy for your demo", creator=match.SCOUT_CREATOR),
        dict(base, name="Hidden", description=f"Voice {match.SCOUT}"),
        dict(base, name="Another", url=f"https://example.org/{match.SCOUT}"),
    ]
    other = dict(base, name="Voice", creator="River")
    ask = model(monkeypatch, return_value={"matches": "voice|0|fit|Speaks"})
    matches = asyncio.run(match.rank("voice", [*own, other]))
    table = ask.await_args.args[1]["listings"]
    assert len(table.splitlines()) == 2 and "Voice" in table and "Scout" not in table
    assert [m["name"] for m in matches] == ["Voice"]
    result = build_plan("voice", 10, False, [*own, other], project=True)
    assert [c["name"] for c in result["candidates"]] == result["shopping_list"] == ["Voice"]


def test_benchmarking_when_model_times_out(monkeypatch):
    ask = model(monkeypatch, side_effect=TimeoutError)
    chat.handle("I need a benchmarking tool")
    ask.assert_awaited_once()
    assert plan()["selected"].startswith("Agent Tester")


@pytest.mark.parametrize(
    "message",
    [
        "what should I buy?",
        "help me pick",
        "recommend something",
        "I have 40 credits",
        (
            "I have a project coming up and some money set aside for it. "
            "Can you recommend some marketplace agents for me?"
        ),
        "I've got credits to spend, what's good?",
        "recommend some agents for my hackathon project",
    ],
)
def test_vague_once(message):
    question = chat.handle(message)
    assert question.count("?") == 1 and "What are you building" in question
    assert "narrated demo" in question and "budget" not in question and not chat.PLAN.exists()
    answer = chat.handle("I’m not sure yet, just pick something")
    assert "General picks" in answer and "What are you building" not in answer
    assert plan()["shopping_list"] and plan()["cap"] == (40 if "40" in message else 100)


@pytest.mark.parametrize("message", ["I need a voice", "something for captions"])
def test_specific_need_does_not_prompt(message):
    assert "What are you building" not in chat.handle(message)
    assert plan()["cap"] == 100


@pytest.mark.parametrize("use_model", [False, True])
def test_no_general_padding_for_agent_testing(monkeypatch, use_model):
    if use_model:
        model(
            monkeypatch,
            return_value={
                "matches": (
                    f"testing|{index('Benchmark:', 10)}|fit|Tests your agent\n"
                    f"general hackathon help|{index('SUBLET MCP', 10)}|no|General help"
                )
            },
        )
    answer = chat.handle("I want to test my agent before I list it, 10 credits")
    assert len(picks()) == 1 and picks()[0]["name"].startswith("Benchmark:")
    assert "general hackathon" not in answer.lower()
    assert "Want proof" not in answer


@pytest.mark.parametrize("use_model", [False, True])
def test_making_a_trading_bot(monkeypatch, use_model):
    if use_model:
        ask = model(
            monkeypatch,
            return_value={
                "matches": (
                    f"risk|{index('CrashTest', 100)}|fit|Sizes the trade\n"
                    f"paper trading|{index('Hunch Paper', 100)}|fit|Simulates trades\n"
                    f"forecast|{index('AlphaScout', 100)}|fit|Supplies trading signals"
                )
            },
        )
    answer = chat.handle("We're making a trading bot that explains its trades in plain English")
    assert "Assuming the full 100 credits" in answer
    assert len(plan()["shopping_list"]) == 3
    check_rules(picks(), 100)
    names = plan()["shopping_list"]
    assert any(name.startswith("Hunch Paper") for name in names)
    if use_model:
        assert ask.await_args.args[0] == match._PROJECT
        assert any(name.startswith("CrashTest") for name in names)
        assert any(name.startswith("AlphaScout") for name in names)
    else:
        assert any(name.startswith("SpreadHawk") for name in names)
        assert any(name.startswith("RiskGuard") for name in names)


@pytest.mark.parametrize(
    "message",
    [
        "What should my project buy? We're making a content tool that writes and schedules social media posts. 30 credits",
        "I need an agent that pilots a submarine, 30 credits",
        "I need an agent that drafts email replies in English and Spanish",
        "I need an agent that drafts email replies in English and Spanish, 1 credit",
        "I need a dog-walking scheduler",
        "I need a 3D printer driver",
        "I need legal contract review in German",
        "File tax returns for a bakery",
    ],
)
def test_no_purchase_for_shared_subject(message):
    answer = chat.handle(message)
    assert "I recommend no purchase. No marketplace listing does this:" in answer
    assert not picks() and "Closest:" not in answer
    assert not match.keywords(message, LISTINGS)


@pytest.mark.parametrize("project", [True, False])
def test_action_must_match_even_with_same_object(project):
    rows = [
        dict(LISTINGS[0], name="Cleaner", description="Strips emails and phone numbers from text"),
        dict(LISTINGS[1], name="Writer", description="Drafts email replies in English and Spanish"),
        dict(LISTINGS[2], name="Outreach", description="Writes a sponsorship email"),
    ]
    for job, expected in [("draft email replies", rows[1:2]), ("remove emails", rows[:1])]:
        assert match.keywords(job, rows) == expected
        assert [r["name"] for r in match.local_matches(job, rows, project)] == [expected[0]["name"]]
    assert not match.keywords(
        "email text data project team tool app marketplace demo credits hackathon", rows
    )


@pytest.mark.parametrize("verdict", ["fit", "partial"])
def test_model_cannot_substitute_outreach_for_replies(monkeypatch, verdict):
    model(
        monkeypatch,
        return_value={
            "matches": (
                f"email|{index('FUNDFINDER', 100)}|{verdict}|Drafts outreach emails\n"
                f"email|{index('Need-to-Know Redactor', 100)}|{verdict}|Removes emails"
            )
        },
    )
    answer = chat.handle("I need an agent that drafts email replies in English and Spanish")
    assert (
        "No marketplace listing does this: drafts email replies in English and Spanish." in answer
    )
    assert not picks() and "Closest:" not in answer


def test_demo_project_rejects_other_inputs_and_written_speeches():
    rows = [
        dict(LISTINGS[0], name="Photo Video", description="Turn photos into a video. Free demo."),
        dict(LISTINGS[1], name="Speech Writer", description="Writes speeches in any voice."),
        dict(LISTINGS[2], name="Reader", description="Returns spoken audio"),
        dict(LISTINGS[3], name="Film", description="Creates demo videos"),
        dict(LISTINGS[4], name="Subtitle Studio", description="Makes timed captions"),
    ]
    job = "Turn a GitHub repo into a demo video with voiceover and captions"
    matches = match.local_matches(job, rows, project=True)
    assert {r["name"] for r in matches} == {"Reader", "Film", "Subtitle Studio"}


def test_rejected_model_rows_never_pad_a_project(monkeypatch):
    model(
        monkeypatch,
        return_value={
            "matches": (
                f"voice|{index('🎅 Santa Voice', 60)}|fit|Reads aloud\n"
                f"script|{index('MediaDirector', 60)}|no|Only writes a script"
            )
        },
    )
    chat.handle(DEMO)
    assert [r["name"] for r in picks()] == [shown(60)[index("🎅 Santa Voice", 60)]["name"]]
