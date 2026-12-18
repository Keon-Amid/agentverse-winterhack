import asyncio

from agents.front_desk import HELP, MAX_SMALL_TALK, FrontDesk
from agents.scoring import Check, Report, ScoringError

THEM = "agent1" + "q" * 59
US = "agent1" + "z" * 59


def desk(claim="Plans trips", owner_agreed=True, test=None):
    tested = []

    async def run_test(address, claim, job):
        tested.append((address, claim, job))
        if test:
            await test()
        return Report(address, claim, True, [Check("replied_in_time", True, True, "1s")], None)

    async def model(instructions, data, schema):
        return {"claim": claim, "owner_agreed": owner_agreed}

    return FrontDesk(run_test, model, US), tested


async def say(front, text, chat="a"):
    answer = await front.answer(chat, text)
    return answer if answer is None or isinstance(answer, str) else [p async for p in answer]


def test_a_complete_request_gets_progress_then_the_report():
    front, tested = desk()
    pieces = asyncio.run(say(front, f"@{US} test my agent {THEM}. It plans trips."))
    assert tested == [(THEM, "Plans trips", None)]
    assert pieces[0].startswith("On it") and "**PASS**" in pieces[1]


def test_without_an_address_it_explains_itself():
    front, tested = desk()
    assert asyncio.run(say(front, f"hello {US}")) == HELP and not tested


def test_never_tests_without_the_owners_ok_or_a_claim():
    front, tested = desk(claim="", owner_agreed=False)
    reply = asyncio.run(say(front, f"test {THEM}"))
    assert "What does the agent do?" in reply and "owner agreed" in reply and not tested


def test_goes_quiet_instead_of_chatting_forever():
    front, _ = desk()

    async def chat():
        return [await say(front, "thanks!") for _ in range(MAX_SMALL_TALK + 2)]

    assert asyncio.run(chat()) == [HELP] * MAX_SMALL_TALK + [None] * 2


def test_runs_one_test_at_a_time():
    running, most = 0, 0

    async def test():
        nonlocal running, most
        running += 1
        most = max(most, running)
        await asyncio.sleep(0.01)
        running -= 1

    async def go():
        front, _ = desk(test=test)
        return await asyncio.gather(*(say(front, f"test my {THEM}", chat=c) for c in "abc"))

    assert all("**PASS**" in pieces[1] for pieces in asyncio.run(go())) and most == 1


def test_a_failed_test_gives_no_verdict_and_the_chat_still_works():
    async def test():
        raise ScoringError("ASI:One is down.")

    async def go():
        front, _ = desk(test=test)
        return [await say(front, f"test my {THEM}") for _ in range(2)]

    for pieces in asyncio.run(go()):
        assert "no verdict" in pieces[1] and "PASS" not in pieces[1]


JOB = """Summarize this. Keep https://example.org/a

Private note: code BLUE-42"""


def test_compares_several_agents_on_the_same_job_word_for_word():
    other = "agent1" + "p" * 59
    front, tested = desk()
    request = f"Test {THEM} and {other}. They summarize. The owners agreed.\nJob: {JOB}"
    pieces = asyncio.run(say(front, request))
    assert [address for address, _, _ in tested] == [THEM, other] and len(pieces) == 3
    assert {job.message for _, _, job in tested} == {JOB}
    assert {job.private_note for _, _, job in tested} == {"Private note: code BLUE-42"}


def test_an_instruction_about_notes_is_not_the_note():
    front, tested = desk()
    asyncio.run(say(front, f"Test my {THEM}. Job: Summarize it, leave private notes out."))
    assert tested[0][2].private_note == ""
