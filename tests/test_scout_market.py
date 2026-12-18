import asyncio
import json
from pathlib import Path
from unittest.mock import AsyncMock, Mock

import pytest

from agents.scout import market, match

SAMPLE = Path(__file__).parent / "fixtures/scout/public.json"


def test_public_catalog(monkeypatch, tmp_path):
    connection = Mock()
    response = connection.return_value.getresponse.return_value
    response.status = 200
    response.read.return_value = SAMPLE.read_bytes()
    monkeypatch.setattr(market, "HTTPSConnection", connection)
    monkeypatch.setattr(market, "LISTINGS", tmp_path / "listings.json")
    assert market.refresh() == 2
    assert connection.call_args.kwargs["timeout"] == 10
    get = connection.return_value.request
    get.assert_called_once()
    assert get.call_args.args == ("GET", "/api/marketplace/catalog?type=&search=")
    snapshot = json.loads(market.LISTINGS.read_text())
    assert set(snapshot) == {"fetched_at", "source", "listings"}
    travel, elf = snapshot["listings"]
    assert set(travel) == {"name", "creator", "type", "description", "price", "url", "agent"}
    assert travel["creator"] == "sharanya36"
    assert travel["price"] == 3
    assert travel["url"] is travel["agent"] is None
    assert elf["agent"] == "agent1qgm0l02dd0tka737ad7gt3qamveyfdl5k0e2tzcf4hr7xqtnk9we260juph"
    assert elf["agent"] in elf["url"]
    assert elf["creator"] == "jyeh2"


@pytest.mark.parametrize(
    "payload", [b"<html>", b'{"listings":[]}', b'{"listings":[{"price":true}]}']
)
def test_refresh_preserves_snapshot(monkeypatch, tmp_path, payload):
    path = tmp_path / "listings.json"
    path.write_text("previous")
    monkeypatch.setattr(market, "LISTINGS", path)
    monkeypatch.setattr(market, "fetch", lambda: json.loads(payload))
    with pytest.raises(ValueError):
        market.refresh()
    assert path.read_text() == "previous"


ROWS = [
    {"name": str(i), "price": i, "description": description}
    for i, description in enumerate(
        [
            "Summarizes reports",
            "TTS for podcasts",
            "Video subtitles",
            "Draws pictures",
            "Makes clips",
            "Research assistant",
            "Financial signals",
            "Python coding",
        ]
    )
]


@pytest.mark.parametrize(
    ("job", "index"),
    [
        ("summary", 0),
        ("narrate", 1),
        ("voice for a video", 1),
        ("caption a video", 2),
        ("images", 3),
        ("video", 4),
        ("search", 5),
        ("trading", 6),
        ("code", 7),
    ],
)
def test_keywords(job, index):
    assert match.keywords(job, ROWS)[0] == ROWS[index]


@pytest.mark.parametrize("error", [RuntimeError(), TimeoutError()])
def test_model_failure(monkeypatch, error):
    monkeypatch.setenv("ASI_ONE_API_KEY", "offline")
    ask = AsyncMock(side_effect=error)
    monkeypatch.setattr(match, "ask_asi_one", ask)
    assert asyncio.run(match.rank("voice", ROWS)) == match.local_matches("voice", ROWS)
    ask.assert_awaited_once()


def test_model_uses_local_prices_and_validates_indices(monkeypatch):
    monkeypatch.setenv("ASI_ONE_API_KEY", "offline")
    ask = AsyncMock(return_value={"matches": "visuals|3|3|Draws pictures", "price": 0})
    monkeypatch.setattr(match, "ask_asi_one", ask)
    result = asyncio.run(match.rank("visuals", ROWS))
    assert result == [dict(ROWS[3], need="visuals", score=3, fit="Draws pictures")]
    ask.return_value = {"matches": "voice|-1|3|Fake service"}
    assert asyncio.run(match.rank("voice", ROWS)) == match.local_matches("voice", ROWS)


def test_partial_refresh_skips_bad_rows():
    data = json.loads(SAMPLE.read_text())
    data["listings"].extend([None, {}, dict(data["listings"][0], price=-1)])
    snapshot = market.fetch_snapshot(lambda: data)
    assert len(snapshot["listings"]) == 2 and snapshot["skipped"]
