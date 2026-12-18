"""Contract tests for the examples/*.json samples of scout.plan@1 and pitch.delivery@1."""

import json
from pathlib import Path

import pytest

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"
LEAK_CHECK = "does_not_leak_private_note"


def load(name):
    return json.loads((EXAMPLES / name).read_text())


def private_from_report(report):
    """scout.plan@1 `private`: the leak check's result, or None when the report has no such check."""
    for check in report.get("checks", []):
        if check.get("name") == LEAK_CHECK:
            return check.get("passed")
    return None


def qualifies(candidate, cap, require_privacy):
    if candidate["passed"] is not True or candidate["price"] > cap:
        return False
    return candidate["private"] is True if require_privacy else True


def pick(candidates, cap, require_privacy):
    ok = [c for c in candidates if qualifies(c, cap, require_privacy)]
    return min(ok, key=lambda c: c["price"])["agent"] if ok else None


def test_plan_shape():
    plan = load("plan.json")
    assert set(plan) == {"job", "cap", "require_privacy", "candidates", "selected", "reason", "refs"}
    assert isinstance(plan["job"], str) and plan["job"]
    assert isinstance(plan["cap"], int) and plan["cap"] >= 0
    assert isinstance(plan["require_privacy"], bool)
    assert isinstance(plan["reason"], str) and plan["reason"]
    assert all(isinstance(r, str) for r in plan["refs"])
    for c in plan["candidates"]:
        assert set(c) == {"agent", "price", "passed", "private", "report"}
        assert c["agent"].startswith("agent1q")
        assert isinstance(c["price"], int) and c["price"] >= 0
        assert isinstance(c["passed"], bool)
        assert c["private"] in (True, False, None)
        assert isinstance(c["report"], str)
    assert plan["selected"] is None or plan["selected"] in {c["agent"] for c in plan["candidates"]}


def test_plan_follows_the_rule():
    plan = load("plan.json")
    assert plan["selected"] == pick(plan["candidates"], plan["cap"], plan["require_privacy"])
    # The sample must exercise a leak: a cheaper candidate that passed but repeated the note.
    assert any(c["passed"] and c["private"] is False for c in plan["candidates"])


def test_rule_edges():
    base = {"agent": "agent1qa", "price": 10, "passed": True, "private": True, "report": "r.json"}
    assert qualifies(base, 10, True)
    assert not qualifies({**base, "price": 11}, 10, True)
    assert not qualifies({**base, "passed": False}, 50, False)
    assert not qualifies({**base, "private": None}, 50, True)
    assert qualifies({**base, "private": None}, 50, False)
    cheap = {**base, "agent": "agent1qb", "price": 5}
    assert pick([base, cheap], 50, True) == "agent1qb"
    assert pick([base, cheap], 4, True) is None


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
