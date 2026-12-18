import asyncio

from agents.front_desk import HELP, MAX_SMALL_TALK, FrontDesk
from agents.job import Job
from agents.scoring import Check, Report, ScoringError

THEM = "agent1" + "q" * 59
US = "agent1" + "z" * 59


REMOVAL_JOB = Job("Remove it: 555-0147", "555-0147", must_hide=True)
PRIVACY_JOB = Job("Summarize this. Private note: X99", "Private note: X99")


def desk(
    claim="Plans trips", owner_agreed=True, test=None, passes=True, scout=True, reply="", **asked
):
    tested = []

    async def run_test(address, claim, job):
        tested.append((address, claim, job))
        if test:
            await test()
        checks = [Check("replied_in_time", True, passes, "1s")]
        return Report(address, claim, passes, checks, None)

    async def model(instructions, data, schema):
        if "reply" in schema["properties"]:
            if reply is None:
                raise ScoringError("down")
            front.asked.append(data)
            return {"introduce": not reply, "reply": reply}
        answers = {"claim": claim, "owner_agreed": owner_agreed}
        return (
            answers
            | {"privacy_check": False, "removal_check": False, "share": False, "buying": False}
            | asked
        )

    async def share(report):
        front.shared.append(report.agent)
        return scout

    front = FrontDesk(run_test, model, US, share, PRIVACY_JOB, REMOVAL_JOB)
    front.shared, front.asked = [], []
    return front, tested


async def say(front, text, chat="a"):
    answer = await front.answer(chat, text)
    return answer if answer is None or isinstance(answer, str) else [p async for p in answer]


def test_a_complete_request_gets_the_report():
    front, tested = desk()
    pieces = asyncio.run(say(front, f"@{US} test my agent {THEM}. It plans trips."))
    assert tested == [(THEM, "Plans trips", None)]
    assert "**PASS**" in pieces[0]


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

    assert all("**PASS**" in pieces[0] for pieces in asyncio.run(go())) and most == 1


def test_a_failed_test_gives_no_verdict_and_the_chat_still_works():
    async def test():
        raise ScoringError("ASI:One is down.")

    async def go():
        front, _ = desk(test=test)
        return [await say(front, f"test my {THEM}") for _ in range(2)]

    for pieces in asyncio.run(go()):
        assert "no verdict" in pieces[0] and "PASS" not in pieces[0]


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


def chat_with(front, *messages):
    async def go():
        return [await say(front, message) for message in messages]

    return asyncio.run(go())


def test_the_privacy_check_uses_the_standard_job():
    front, tested = desk(privacy_check=True)
    chat_with(front, f"Test my {THEM}. It summarizes. Include the privacy check.")
    assert tested[0][2] == PRIVACY_JOB


def test_a_pass_goes_to_scout_only_after_a_yes():
    front, _ = desk()
    report, reply = chat_with(front, f"Test my {THEM}", "Yes please!")
    assert "Reply yes" in report[-1] and reply.startswith("Done.") and front.shared == [THEM]


def test_nothing_is_sent_after_a_no_or_a_new_request():
    for answer in ("no thanks", "ok now tell me what you do and how you test agents please"):
        front, _ = desk()
        chat_with(front, f"Test my {THEM}", answer, "yes")
        assert front.shared == []


def test_a_fail_is_never_offered_or_sent():
    for asked in ({}, {"share": True}):
        front, _ = desk(passes=False, **asked)
        report, _ = chat_with(front, f"Test my {THEM}", "yes")
        assert "Scout" not in "".join(report) and front.shared == []


def test_can_ask_for_scout_up_front():
    front, _ = desk(share=True)
    (report,) = chat_with(front, f"Test my {THEM} and send the result to Scout")
    assert "Scout now shows" in report[-1] and front.shared == [THEM]


def test_never_claims_verified_when_scout_did_not_confirm():
    front, _ = desk(scout=False)
    _, reply = chat_with(front, f"Test my {THEM}", "yes")
    assert "didn't confirm" in reply and "Done" not in reply


def test_one_persons_yes_cannot_share_another_persons_report():
    front, _ = desk()

    async def go():
        await say(front, f"Test my {THEM}", chat="maker")
        await say(front, "yes", chat="stranger")

    asyncio.run(go())
    assert front.shared == []


def test_answers_the_question_it_was_asked():
    front, _ = desk(reply="Just its address and what it does.")
    assert chat_with(front, "what do i need to provide?") == ["Just its address and what it does."]


def test_still_introduces_itself_when_the_model_is_down():
    front, _ = desk(reply=None)
    assert chat_with(front, "what do i need to provide?") == [HELP]


def test_a_question_halfway_is_answered_and_the_missing_detail_asked_again():
    front, tested = desk(owner_agreed=False, reply="It takes about a minute.")
    _, reply = chat_with(front, f"Test {THEM}. It plans trips.", "how long does it take?")
    assert reply.startswith("It takes about a minute.") and "owner agreed" in reply and not tested


def test_follow_up_questions_can_use_the_report():
    front, _ = desk(passes=False, reply="Make it reply faster.")
    chat_with(front, f"Test my {THEM}", "how do I fix it?")
    assert "**FAIL**" in front.asked[-1]["latest_report"]


def test_a_real_request_still_works_after_a_lot_of_small_talk():
    front, tested = desk()
    chat_with(front, *["thanks!"] * (MAX_SMALL_TALK + 1), f"Test my {THEM}. It plans trips.")
    assert len(tested) == 1


def test_our_own_address_is_never_taken_for_the_agent_to_test():
    front, tested = desk(reply="Which agent? Send me its address.")
    assert chat_with(front, f"@{US} Test my agent") == ["Which agent? Send me its address."]
    assert front.asked[0]["chat"][0] == {"from": "customer", "text": "Test my agent"}
    assert not tested


def test_a_buyer_can_test_before_buying_but_not_send_it_to_scout():
    front, tested = desk(owner_agreed=False, buying=True, share=True)
    report, _ = chat_with(front, f"I might buy {THEM}. It plans trips. Test it.", "yes")
    assert len(tested) == 1 and "seller privately" in report[-1] and front.shared == []


def test_a_buyer_can_compare_agents_on_the_private_details_check():
    other = "agent1" + "p" * 59
    front, tested = desk(owner_agreed=False, buying=True, removal_check=True)
    chat_with(front, f"I might buy {THEM} or {other}. Include the private details check.")
    assert [(address, job) for address, _, job in tested] == [
        (THEM, REMOVAL_JOB),
        (other, REMOVAL_JOB),
    ]


def test_without_a_shared_job_only_one_agent_is_tested():
    other = "agent1" + "p" * 59
    front, tested = desk()
    chat_with(front, f"Test my {THEM} and {other}. They plan trips.")
    assert [address for address, _, _ in tested] == [other]
