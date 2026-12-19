import asyncio
import os

from agents.outbox import Outbox

AGENT_A = "agent1" + "a" * 59
AGENT_B = "agent1" + "b" * 59


def report(agent=AGENT_A, passed=True, claim="Plans trips", requested_by="owner"):
    return {
        "agent": agent,
        "claim": claim,
        "passed": passed,
        "checks": [
            {"name": "replied_in_time", "required": True, "passed": passed, "evidence": "1s"}
        ],
        "fix_first": None if passed else "Reply faster.",
        "requested_by": requested_by,
    }


def test_delivered_after_scout_comes_back(tmp_path):
    outcomes = ["lost", "recorded", "kept"]
    sent = []

    async def send(data):
        sent.append(data)
        return outcomes.pop(0)

    outbox = Outbox(tmp_path, send)
    outbox.add(report(AGENT_A, passed=True))
    assert asyncio.run(outbox.deliver()) == 0
    assert (tmp_path / f"{AGENT_A}-pass.json").exists()

    assert asyncio.run(outbox.deliver()) == 1
    assert not list(tmp_path.glob("*.json"))

    outbox.add(report(AGENT_B, passed=True, requested_by="buyer"))
    assert asyncio.run(outbox.deliver()) == 1
    assert not list(tmp_path.glob("*.json"))
    assert [r["agent"] for r in sent] == [AGENT_A, AGENT_A, AGENT_B]


def test_survives_a_restart(tmp_path):
    async def down(data):
        return "lost"

    first = Outbox(tmp_path, down)
    first.add(report(AGENT_A, passed=True))
    assert asyncio.run(first.deliver()) == 0

    sent = []

    async def back_up(data):
        sent.append(data)
        return "recorded"

    restarted = Outbox(tmp_path, back_up)
    assert asyncio.run(restarted.deliver()) == 1
    assert [r["agent"] for r in sent] == [AGENT_A]
    assert not list(tmp_path.glob("*.json"))


def test_a_fail_does_not_replace_a_waiting_pass(tmp_path):
    sent = []

    async def send(data):
        sent.append((data["agent"], data["passed"]))
        return "recorded"

    outbox = Outbox(tmp_path, send)
    pass_file = outbox.add(report(AGENT_A, passed=True))
    fail_file = outbox.add(report(AGENT_A, passed=False))
    os.utime(pass_file, (1_000, 1_000))
    os.utime(fail_file, (2_000, 2_000))

    assert pass_file.name == f"{AGENT_A}-pass.json"
    assert fail_file.name == f"{AGENT_A}-fail.json"
    assert pass_file.exists() and fail_file.exists()

    assert asyncio.run(outbox.deliver()) == 2
    assert sent == [(AGENT_A, True), (AGENT_A, False)]
    assert not list(tmp_path.glob("*.json"))


def test_a_newer_pass_replaces_an_older_one(tmp_path):
    sent = []

    async def send(data):
        sent.append(data["claim"])
        return "recorded"

    outbox = Outbox(tmp_path, send)
    outbox.add(report(AGENT_A, passed=True, claim="Old claim"))
    outbox.add(report(AGENT_A, passed=True, claim="New claim"))

    assert [p.name for p in tmp_path.iterdir()] == [f"{AGENT_A}-pass.json"]
    assert asyncio.run(outbox.deliver()) == 1
    assert sent == ["New claim"]


def test_a_corrupt_file_does_not_block_others(tmp_path):
    sent = []

    async def send(data):
        sent.append(data["agent"])
        return "recorded"

    outbox = Outbox(tmp_path, send)
    bad_json = tmp_path / "broken.json"
    bad_json.write_text("{not valid json", encoding="utf-8")
    not_a_report = tmp_path / "stray.json"
    not_a_report.write_text('{"hello": "world"}', encoding="utf-8")
    good = outbox.add(report(AGENT_A, passed=True))

    os.utime(bad_json, (1_000, 1_000))
    os.utime(not_a_report, (2_000, 2_000))
    os.utime(good, (3_000, 3_000))

    assert asyncio.run(outbox.deliver()) == 1
    assert sent == [AGENT_A]
    assert (tmp_path / "broken.bad").exists() and (tmp_path / "stray.bad").exists()
    assert not list(tmp_path.glob("*.json"))


def test_stops_the_round_when_scout_is_down(tmp_path):
    for failure in ("lost", ConnectionError("Scout disconnected")):
        folder = tmp_path / ("lost" if failure == "lost" else "error")
        sent = []

        async def send(data, failure=failure, sent=sent):
            sent.append(data["agent"])
            if isinstance(failure, Exception):
                raise failure
            return failure

        outbox = Outbox(folder, send)
        first = outbox.add(report(AGENT_A, passed=True))
        second = outbox.add(report(AGENT_B, passed=True))
        os.utime(first, (1_000, 1_000))
        os.utime(second, (2_000, 2_000))

        assert asyncio.run(outbox.deliver()) == 0
        assert sent == [AGENT_A]
        assert first.exists() and second.exists()


def test_a_report_scout_cannot_read_does_not_block_the_others(tmp_path):
    sent = []

    async def send(data):
        sent.append(data["agent"])
        return "lost" if data["agent"] == AGENT_A else "recorded"

    outbox = Outbox(tmp_path, send)
    for agent, when in ((AGENT_A, 1_000), (AGENT_B, 2_000)):
        os.utime(outbox.add(report(agent)), (when, when))

    assert [asyncio.run(outbox.deliver()) for _ in range(2)] == [0, 1]
    assert sent == [AGENT_A, AGENT_B, AGENT_A]


def test_does_not_delete_a_file_replaced_while_sending(tmp_path):
    sent = []

    async def send(data):
        sent.append(data["claim"])
        if data["claim"] == "First":
            outbox.add(report(AGENT_A, passed=True, claim="Second"))
        return "recorded"

    outbox = Outbox(tmp_path, send)
    outbox.add(report(AGENT_A, passed=True, claim="First"))

    assert asyncio.run(outbox.deliver()) == 1
    assert (tmp_path / f"{AGENT_A}-pass.json").exists()
    assert asyncio.run(outbox.deliver()) == 1
    assert sent == ["First", "Second"]
    assert not list(tmp_path.glob("*.json"))


def test_two_delivery_rounds_never_overlap(tmp_path):
    started = asyncio.Event()
    finish = asyncio.Event()
    calls = 0

    async def send(data):
        nonlocal calls
        calls += 1
        started.set()
        await finish.wait()
        return "recorded"

    outbox = Outbox(tmp_path, send)
    outbox.add(report(AGENT_A, passed=True))

    async def run():
        first = asyncio.create_task(outbox.deliver())
        await started.wait()
        second = await outbox.deliver()
        finish.set()
        return await first, second

    assert asyncio.run(run()) == (1, 0)
    assert calls == 1
