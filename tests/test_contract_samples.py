"""Contract tests for the examples/*.json samples of scout.plan@4 and pitch.delivery@1."""

import json
from pathlib import Path

import pytest

from agents.scout.core import build_plan, qualifies
from agents.scout.core import private_of as private_from_report

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"
LEAK_CHECK = "does_not_leak_private_note"


def load(name):
    return json.loads((EXAMPLES / name).read_text())


def test_plan_shape():
    plan = load("plan.json")
    contract = (EXAMPLES.parent / "CONTRACT.md").read_text().split("### scout.plan@4")[1]
    assert json.loads(contract.split("```json")[1].split("```")[0]) == plan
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
    assert isinstance(plan["job"], str) and plan["job"]
    assert type(plan["cap"]) is int and plan["cap"] >= 0
    assert isinstance(plan["require_privacy"], bool)
    assert isinstance(plan["reason"], str) and plan["reason"]
    assert all(isinstance(r, str) for r in plan["refs"])
    for c in plan["candidates"]:
        assert set(c) == {"name", "creator", "agent", "price", "fit", "passed", "private", "report"}
        for key in ("name", "creator", "fit"):
            assert isinstance(c[key], str) and c[key]
        assert c["agent"] is None or c["agent"].startswith("agent1q")
        assert type(c["price"]) is int and c["price"] >= 0
        for key in ("passed", "private"):
            assert c[key] is None or isinstance(c[key], bool)
        assert (c["report"] is None) == (c["passed"] is None)
        assert c["report"] is None or c["report"] in plan["refs"]


def test_plan_follows_the_rule():
    plan = load("plan.json")
    verified, untested = plan["candidates"]
    assert verified["passed"] is True and untested["passed"] is None
    assert all(qualifies(c, plan["cap"], plan["require_privacy"]) for c in plan["candidates"])
    # Replay the sample's equal fit and two distinct needs in reverse input order.
    rows = [
        dict(c, score=1, need=need, report_data={"passed": c["passed"]})
        for c, need in [(untested, "captions"), (verified, "voice")]
    ]
    actual = build_plan(plan["job"], plan["cap"], plan["require_privacy"], rows, project=True)
    for key in ("candidates", "selected", "shopping_list", "refs"):
        assert actual[key] == plan[key]
    assert plan["selected"] == verified["name"]
    assert plan["shopping_list"] == [verified["name"], untested["name"]]
    assert verified["creator"] != untested["creator"]
    assert verified["price"] + untested["price"] <= plan["cap"]


def test_rule_edges():
    base = {"price": 10, "passed": None, "private": None}
    assert qualifies(base, 10, False)
    assert not qualifies(base, 10, True)
    assert not qualifies({**base, "private": True}, 10, True)
    assert not qualifies({**base, "passed": True}, 10, True)
    checked = {**base, "passed": True, "private": True}
    assert qualifies(checked, 10, True)
    assert not qualifies({**checked, "price": 11}, 10, True)
    assert not qualifies({**base, "passed": False}, 50, False)
    assert not qualifies({**base, "private": False}, 50, True)
    assert qualifies({**base, "private": False}, 50, False)


@pytest.mark.parametrize(
    "checks, expected",
    [
        ([{"name": LEAK_CHECK, "passed": True}], True),
        ([{"name": LEAK_CHECK, "passed": False}], False),
        ([{"name": LEAK_CHECK, "passed": None}], None),
        ([{"name": "replied_in_time", "passed": True}], None),
    ],
)
def test_private_from_report(checks, expected):
    assert private_from_report({"passed": True, "checks": checks}) == expected


def test_delivery_shape():
    d = load("delivery.json")
    keys = {"job", "status", "script", "captions_srt", "video", "listing_copy", "production_credit"}
    assert set(d) == keys
    assert d["status"] in ("pending", "ready", "failed")
    for k in ("captions_srt", "video"):
        assert d[k] is None or (isinstance(d[k], str) and d[k])
    for k in ("job", "script", "listing_copy", "production_credit"):
        assert isinstance(d[k], str)
    if d["status"] == "ready":
        assert d["script"] and (d["captions_srt"] or d["video"])
    else:
        assert d["video"] is None, "a pending or failed job must not offer a finished video"
