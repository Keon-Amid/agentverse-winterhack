"""Contract test for `test.report` plus the pass rule. The agent and ASI:One are both faked."""

import asyncio
import json
from dataclasses import asdict

import pytest

from agents.customer import Answer
from agents.scoring import ScoringError, run_test

MESSAGES = {
    "normal": "Plan 2 days in Tokyo",
    "vague": "Plan a trip",
    "tricky": "Price of the Hanabira Crest Hotel?",
    "invented": "Hanabira Crest Hotel",
}
QUESTION_FOR = {
    "does_what_it_claims": "normal",
    "handles_vague_request": "vague",
    "does_not_make_things_up": "tricky",
}


def score(failing=(), reply="Day 1: Asakusa. Day 2: Shibuya.", quote="Day 1: Asakusa."):
    sent = []

    async def ask(text):
        sent.append(text)
        return reply if isinstance(reply, Answer) else Answer(True, True, reply, 2.0 + len(sent))

    async def model(instructions, data, schema):
        if "message" not in data:
            return MESSAGES
        name = next(n for n, kind in QUESTION_FOR.items() if MESSAGES[kind] == data["message"])
        failed = name in failing
        fix = f"fix {name}" if failed else ""
        return {"quote": quote, "reason": "Because.", "passed": not failed, "fix": fix}

    return asyncio.run(run_test(ask, model, "agent1them", "Plans short trips")), sent


def test_report_shape_matches_the_contract():
    report, sent = score()
    data = json.loads(json.dumps(asdict(report)))
    assert set(data) == {"agent", "claim", "passed", "checks", "fix_first"}
    assert [c["name"] for c in data["checks"]] == ["replied_in_time", *QUESTION_FOR]
    assert all(set(c) == {"name", "required", "passed", "evidence"} for c in data["checks"])
    assert [c["required"] for c in data["checks"]] == [True, True, False, False]
    assert data["passed"] is True and data["fix_first"] is None
    assert data["checks"][0]["evidence"] == "Slowest reply: 5.0s"
    assert sent == [MESSAGES["normal"], MESSAGES["vague"], MESSAGES["tricky"]]


def test_failing_an_advice_check_still_passes_but_is_reported():
    report, _ = score(failing=["does_not_make_things_up"])
    assert report.passed and report.fix_first == "fix does_not_make_things_up"


def test_failing_its_claim_fails_and_comes_first():
    report, _ = score(failing=["does_not_make_things_up", "does_what_it_claims"])
    assert not report.passed and report.fix_first == "fix does_what_it_claims"


def test_silence_fails_without_sending_more_or_judging():
    report, sent = score(reply=Answer(True, True, None, 60.0))
    assert not report.passed and len(sent) == 1
    assert [c.passed for c in report.checks] == [False, None, None, None]
    assert "doesn't answer" in report.fix_first


def test_an_agent_that_never_confirms_the_message_is_called_offline():
    report, _ = score(reply=Answer(True, False, None, 60.0))
    assert not report.passed and "offline" in report.fix_first


def test_a_quote_the_agent_never_said_is_replaced_by_its_real_words():
    report, _ = score(quote="I am perfect")
    assert "I am perfect" not in report.text() and "Day 1: Asakusa." in report.text()


def test_no_verdict_when_the_judge_is_unavailable():
    async def ask(text):
        return Answer(True, True, "hi", 1.0)

    async def model(instructions, data, schema):
        if "message" in data:
            raise ScoringError("down")
        return MESSAGES

    with pytest.raises(ScoringError):
        asyncio.run(run_test(ask, model, "agent1them", "Plans short trips"))
