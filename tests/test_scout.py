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
    assert "Clear Copy at 12" in chat.handle("50 credits")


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
        "reason",
        "refs",
    }
    for candidate in plan["candidates"]:
        assert set(candidate) == {"agent", "price", "passed", "private", "report"}
    assert plan["refs"] == [entry["report"] for entry in entries]
    assert [c["private"] for c in plan["candidates"]] == [False, True]
    assert plan["selected"] == "agent1qclearcopy"
    assert build_plan("Summarize", 10, True, entries)["selected"] is None
    assert build_plan("Summarize", 10, False, entries)["selected"] == "agent1qbriefly"


def test_chat():
    answer = chat.handle(DEMO)
    assert answer.startswith("I recommend Clear Copy at 12 credits.")
    assert "fits your 50-credit budget" in answer
    assert "repeated the note" in answer
    assert answer.endswith("Payment never improves a recommendation.")
    path = Path("out/scout/plan.json")
    plan = json.loads(path.read_text())
    assert plan["selected"] == "agent1qclearcopy"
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
    assert "I recommend no purchase. I have no tested agents yet." in chat.handle(DEMO)
    assert json.loads(chat.PLAN.read_text())["candidates"] == []


def test_missing_report(monkeypatch):
    rows = json.loads(chat.CATALOG.read_text())
    rows[1]["report"] = str(FIXTURES / "clear.json")
    catalog_with(monkeypatch, rows)
    answer = chat.handle(DEMO)
    assert "Skipped Briefly because its report is missing." in answer
    assert "I recommend Clear Copy" in answer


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
