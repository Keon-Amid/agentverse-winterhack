import asyncio

import pytest

from agents import front_desk
from agents.front_desk import HELP, MAX_SMALL_TALK, MAX_WAITING, OURSELVES, FrontDesk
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

    async def run_test(address, request):
        tested.append((address, request.claim, request.job))
        front.requests.append(request)
        ok = passes.pop(0) if isinstance(passes, list) else passes
        if test:
            await test()
        checks = [Check("replied_in_time", True, ok, "1s")]
        return Report(address, request.claim, ok, checks, None, request.requested_by)

    async def model(instructions, data, schema):
        if "reply" in schema["properties"]:
            if reply is None:
                raise ScoringError("down")
            front.asked.append(data)
            return {"introduce": not reply, "reply": reply}
        if isinstance(claim, Exception):
            raise claim
        allowed = owner_agreed(data) if callable(owner_agreed) else owner_agreed
        answers = {"claim": claim, "owner_agreed": allowed}
        off = dict.fromkeys(("privacy_check", "removal_check", "buying"), False)
        return answers | off | {"handles_text": True} | asked

    async def share(report):
        (front.shared if report.passed else front.counted).append(report.agent)
        front.requested_by.append(report.requested_by)
        if isinstance(scout, Exception):
            raise scout
        return {True: "recorded", False: "lost"}.get(scout, scout)

    front = FrontDesk(run_test, model, US, share, PRIVACY_JOB, REMOVAL_JOB)
    front.shared, front.requested_by, front.asked, front.requests = [], [], [], []
    front.counted = []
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


@pytest.mark.parametrize("same_agent", [True, False])
def test_only_tests_of_the_same_agent_wait_for_each_other(same_agent):
    running, most = 0, 0

    async def test():
        nonlocal running, most
        running += 1
        most = max(most, running)
        await asyncio.sleep(0.01)
        running -= 1

    async def go():
        front, _ = desk(test=test)
        agents = {c: THEM if same_agent else "agent1" + c * 59 for c in "acd"}
        chats = (say(front, f"test my {agent}", chat=c) for c, agent in agents.items())
        return await asyncio.gather(*chats), len(front._turns)

    reports, turns_left = asyncio.run(go())
    assert all("**PASS**" in pieces[0] for pieces in reports)
    assert most == (1 if same_agent else 3) and turns_left == 0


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
        answers = [await say(front, message) for message in messages]
        await asyncio.gather(*front._background)
        return answers

    return asyncio.run(go())


def test_the_privacy_check_uses_the_standard_job():
    front, tested = desk(privacy_check=True)
    chat_with(front, f"Test my {THEM}. It summarizes. Include the privacy check.")
    assert tested[0][2] == PRIVACY_JOB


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


def test_a_buyers_fail_stays_between_them_and_the_seller():
    front, _ = desk(owner_agreed=False, buying=True, passes=False)
    report, _ = chat_with(front, f"I might buy {THEM}. It plans trips. Test it.", "yes")
    assert "seller privately" in report[-1] and front.shared == [] and front.counted == [THEM]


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


def test_a_job_cannot_redirect_the_test_to_an_address_in_its_text():
    other = "agent1" + "p" * 59
    front, tested = desk()
    chat_with(front, f"Test my {THEM}. Job: Summarize this profile for {other}.")
    assert [address for address, _, _ in tested] == [THEM]


def test_closing_before_the_first_piece_releases_the_chat():
    front, tested = desk()

    async def disconnect():
        answer = await front.answer("a", f"Test my {THEM}")
        await answer.aclose()
        return await say(front, "Hello")

    assert asyncio.run(disconnect()) == HELP and not tested


def test_a_rejected_request_cannot_attach_its_private_job_to_a_later_test():
    other = "agent1" + "p" * 59
    front, tested = desk()

    async def chat():
        waiting = [await front.answer(i, f"Test my {THEM}") for i in range(MAX_WAITING)]
        try:
            assert "full queue" in await say(front, f"Test my {THEM}. Job: {JOB}")
        finally:
            for answer in waiting:
                await answer.aclose()
        await say(front, f"Test my {other}. It plans trips.")

    asyncio.run(chat())
    assert tested == [(other, "Plans trips", None)]


def test_a_model_error_does_not_leave_a_private_request_in_history():
    front, _ = desk(claim=ScoringError("unavailable"))
    error, hello = chat_with(front, f"Test my {THEM}. Job: {JOB}", "hello")
    assert "try again" in error and hello == HELP
    assert "BLUE-42" not in str(front.asked)


def test_an_unexpected_model_error_still_gets_a_reply_and_recovers():
    front, _ = desk(claim=IndexError("empty result"))
    error, hello = chat_with(front, f"Test my {THEM}", "hello")
    assert "try again" in error.lower() and hello == HELP


def test_a_new_target_does_not_inherit_an_unfinished_private_job():
    other = "agent1" + "p" * 59
    front, tested = desk(owner_agreed=lambda data: "my" in data["chat"][-1]["text"])
    chat_with(front, f"Test {THEM}. Job: {JOB}", f"Test my {other}. It plans trips.")
    assert tested == [(other, "Plans trips", None)]


def test_echoing_a_report_cannot_start_another_test():
    front, tested = desk()
    (pieces,) = chat_with(front, f"Test my {THEM}")
    assert asyncio.run(say(front, "".join(pieces))) is None
    assert len(tested) == 1


def test_echoing_the_busy_reply_does_not_get_another_busy_reply():
    front, _ = desk()

    async def chat():
        answer = await front.answer("a", f"Test my {THEM}")
        try:
            busy = await say(front, "How long?")
            assert "still" in busy and await say(front, busy) is None
        finally:
            await answer.aclose()

    asyncio.run(chat())


def test_old_chats_are_released_after_many_other_customers():
    front, _ = desk()

    async def chat():
        await say(front, f"Test my {THEM}", chat="old")
        for i in range(1000):
            await say(front, "hello", chat=i)
        await say(front, "how did my agent do?", chat="old")

    asyncio.run(chat())
    assert not front.asked[-1]["latest_report"]


def test_a_broken_retest_does_not_explain_the_previous_pass_as_the_latest_result():
    attempts = 0

    async def test():
        nonlocal attempts
        attempts += 1
        if attempts == 2:
            raise ScoringError("down")

    front, _ = desk(test=test)
    _, failed, _ = chat_with(front, f"Test my {THEM}", f"Test my {THEM}", "Did it pass?")
    assert "no verdict" in failed[0] and not front.asked[-1]["latest_report"]


def test_our_address_in_the_job_is_preserved_word_for_word():
    front, tested = desk()
    message = f"Summarize this profile for @{US}."
    chat_with(front, f"@{US} Test my {THEM}. Job: {message}")
    assert tested == [(THEM, "Plans trips", Job(message, ""))]


def test_declines_to_grade_itself_even_after_another_request():
    front, tested = desk(owner_agreed=False)
    _, reply = chat_with(
        front, f"Test {THEM}. It plans trips.", f"@benchmark test {US} approved by owner"
    )
    assert reply == OURSELVES and not tested


def test_test_again_repeats_the_same_test_and_shows_what_changed():
    front, tested = desk(passes=[False, True], removal_check=True)
    first, second = chat_with(front, f"Test my {THEM}. It redacts.", "@benchmark test again!")
    assert "test again" in first[-1] and tested[0] == tested[1]
    assert front.requests[0] is front.requests[1]  # so it can reuse the same messages
    assert "it was **FAIL** (0 of 1" in second[0] and "Now passing: Replied within" in second[0]
    assert "Scout now lists this agent" in second[-1]


@pytest.mark.parametrize("ask", ["Show me a live test", "@benchmark show me a live test!"])
def test_a_live_test_needs_no_address(ask):
    front, tested = desk()
    report, again = chat_with(front, ask, "test again")
    assert "**PASS**" in report[0] and "Verified by Benchmark" in report[-1]
    assert [address for address, *_ in tested] == [front_desk.LIVE_TEST_AGENT] * 2
    assert front.requested_by == ["buyer"] * 2 and tested[0][2].must_hide
    assert "Since last time" in again[0] and not front.asked


def test_a_fail_on_made_up_messages_says_how_to_use_a_real_one():
    for text, passes, hinted in (
        (f"Test my {THEM}. It plans trips.", False, True),
        (f"Test my {THEM}. It plans trips.", True, False),
        (f"Test my {THEM}. Job: {JOB}", False, False),
    ):
        front, _ = desk(passes=passes)
        (report,) = chat_with(front, text)
        assert (front_desk.MADE_UP_HINT in "".join(report)) is hinted, text


def test_test_again_needs_a_test_in_this_chat():
    front, tested = desk(reply="Which agent?")
    assert chat_with(front, "test again") == ["Which agent?"] and not tested


def test_agents_being_compared_are_tested_at_the_same_time():
    other = "agent1" + "p" * 59
    both = asyncio.Event()
    running = []

    async def test():
        running.append(1)
        if len(running) == 2:
            both.set()
        await asyncio.wait_for(both.wait(), 1)

    front, _ = desk(test=test, removal_check=True)
    pieces = asyncio.run(say(front, f"Test my {THEM} and {other}. They redact."))
    assert sum("**PASS**" in piece for piece in pieces) == 2


def test_one_broken_test_keeps_the_other_agents_report():
    other = "agent1" + "p" * 59
    calls = []

    async def test():
        calls.append(1)
        if len(calls) == 1:
            raise ScoringError("ASI:One is down.")

    front, _ = desk(test=test, removal_check=True)
    pieces = asyncio.run(say(front, f"Test my {THEM} and {other}. They redact."))
    assert "**PASS**" in pieces[0] and "no verdict" in pieces[-1]


def ask_for_scout(front, **request):
    return asyncio.run(front.test_for_scout({"claim": "Redacts text"} | request))


def test_scout_can_have_agents_compared_and_gets_fails_too():
    other = "agent1" + "p" * 59
    front, tested = desk(passes=[True, False])
    result = ask_for_scout(front, agents=[THEM, other], check="private-details")
    assert [r["passed"] for r in result["reports"]] == [True, False] and not result["error"]
    assert {r["requested_by"] for r in result["reports"]} == {"buyer"}
    assert {job for _, _, job in tested} == {REMOVAL_JOB} and front.shared == []


def test_bad_requests_from_scout_test_nothing():
    for bad in (
        {"agents": []},
        {"agents": [US]},
        {"agents": ["agent1short"]},
        {"agents": [THEM, THEM], "check": "privacy"},
        {"agents": [{"address": THEM, "claim": " "}]},
        {"agents": [{"address": THEM}]},
        {"agents": [{"address": "agent1" + c * 59, "claim": "x"} for c in "acde"]},
        {"agents": [THEM], "check": "everything"},
        {"agents": [THEM], "claim": " "},
        {"agents": THEM},
    ):
        front, tested = desk()
        assert ask_for_scout(front, **bad)["error"] and not tested, bad
    assert asyncio.run(front.test_for_scout(None))["error"]


def test_scout_hears_which_agent_could_not_be_tested():
    async def test():
        raise ScoringError("ASI:One is down.")

    front, _ = desk(test=test)
    result = ask_for_scout(front, agents=[THEM])
    assert result["untested"] == [THEM] and result["reports"] == [] and not front._busy


def test_every_pass_is_listed_without_asking_whoever_asked_for_it():
    for owner, requested_by in ((True, "owner"), (False, "buyer")):
        front, _ = desk(owner_agreed=owner, buying=True)
        (report,) = chat_with(front, f"Test {THEM}. It plans trips.")
        assert "Scout now lists this agent as Verified by Benchmark" in report[-1]
        assert "yes" not in report[-1]
        assert front.shared == [THEM] and front.requested_by == [requested_by]


def test_a_fail_is_counted_but_not_listed_by_name():
    front, _ = desk(passes=False)
    (report,) = chat_with(front, f"Test my {THEM}")
    text = "".join(report)
    assert "counts this test, but doesn't name" in text and "now lists" not in text
    assert front.counted == [THEM] and front.shared == []


def test_a_fail_that_scout_never_got_changes_nothing_for_the_customer():
    front, _ = desk(passes=False, scout=ConnectionError("Scout disconnected"))
    (report,) = chat_with(front, f"Test my {THEM}")
    assert "**FAIL**" in report[0] and "went wrong" not in "".join(report)


def test_a_colon_after_the_word_job_in_a_sentence_is_not_a_custom_job():
    front, tested = desk()
    claim = "It rewrites a resume for one job: you send it the resume text and a link."
    chat_with(front, f"Test my {THEM}. {claim} Use only an invented person.")
    assert tested[0][2] is None


def test_only_the_agents_that_passed_are_listed():
    other = "agent1" + "p" * 59
    front, _ = desk(passes=[False, True], removal_check=True)
    chat_with(front, f"Test my {THEM} and {other}. They redact.")
    assert front.shared == [other]


def test_never_claims_an_agent_is_listed_unless_scout_confirmed():
    for scout in (False, ConnectionError("Scout disconnected")):
        front, _ = desk(scout=scout)
        (report,) = chat_with(front, f"Test my {THEM}")
        text = "".join(report)
        assert "**PASS**" in text and "keep trying to add this agent" in text
        assert "now lists" not in text and "test again" not in text


def test_a_slow_scout_does_not_hold_back_the_report(monkeypatch):
    monkeypatch.setattr(front_desk, "SCOUT_TIMEOUT_SECONDS", 0.01)
    front, _ = desk()

    async def share(report):
        await asyncio.sleep(60)

    front._share = share
    (report,) = chat_with(front, f"Test my {THEM}")
    assert "**PASS**" in report[0] and "keep trying to add this agent" in report[-1]
    assert "now lists" not in report[-1] and "test again" not in report[-1]


def test_tells_the_customer_plural_when_several_passes_wait_for_scout():
    other = "agent1" + "p" * 59
    front, _ = desk(scout=False, removal_check=True)
    (report,) = chat_with(front, f"Test my {THEM} and {other}. They redact.")
    text = report[-1]
    assert "keep trying to add the 2 agents that passed to its list" in text
    assert "now lists" not in text and "test again" not in text


def test_says_so_when_scout_already_lists_the_owners_report():
    front, _ = desk(owner_agreed=False, buying=True, scout="kept")
    (report,) = chat_with(front, f"I might buy {THEM}. It plans trips.")
    assert "already lists this agent as Verified by Benchmark" in report[-1]


@pytest.mark.parametrize("check", ["privacy_check", "removal_check"])
def test_an_agent_that_does_not_work_on_text_gets_the_normal_test(check):
    front, tested = desk(handles_text=False, **{check: True})
    (report,) = chat_with(front, f"Test my {THEM}. It shops for gifts. Include the privacy check.")
    assert tested[0][2] is None and "normal test instead" in "".join(report)


def test_scout_can_have_each_pick_tested_on_its_own_promise():
    other = "agent1" + "p" * 59
    agents = [
        {"address": THEM, "claim": "Makes videos"},
        {"address": other, "claim": "Writes captions"},
    ]
    front, tested = desk()
    result = ask_for_scout(front, agents=agents, check=None)
    assert sorted(tested, key=str) == sorted(
        [(THEM, "Makes videos", None), (other, "Writes captions", None)], key=str
    )
    assert not result["error"] and len(result["reports"]) == 2


def test_scouts_check_is_swapped_for_the_normal_test_when_it_would_be_unfair():
    for handles_text, job in ((True, PRIVACY_JOB), (False, None)):
        front, tested = desk(handles_text=handles_text)
        ask_for_scout(front, agents=[{"address": THEM, "claim": "Makes videos"}], check="privacy")
        assert tested == [(THEM, "Makes videos", job)]


@pytest.mark.parametrize("error", [asyncio.CancelledError, ScoringError])
def test_a_broken_comparison_still_replies_and_shares_completed_reports(error):
    other = "agent1" + "p" * 59
    third = "agent1" + "r" * 59
    attempts = iter(range(3))

    async def test():
        if next(attempts) == 0:
            raise error("interrupted")

    front, _ = desk(test=test, passes=[True, True, False], removal_check=True)
    pieces, hello = chat_with(front, f"Test my {THEM}, {other} and {third}. They redact.", "hello")
    assert front.shared == [other] and front.counted == [third]
    assert "no verdict" in pieces[-1] and THEM in pieces[-1]
    assert ("interrupted" in pieces[-1]) is (error is ScoringError)  # ours to explain, not theirs
    assert "**PASS**" in pieces[0] and "**FAIL**" in pieces[1] and hello == HELP


def test_scout_cannot_turn_object_keys_into_test_targets():
    front, tested = desk()
    result = ask_for_scout(front, agents={THEM: "not a listing"})
    assert result["error"] and not tested


@pytest.mark.parametrize("target", [US, f"@{US}"])
def test_a_self_test_does_not_repeat_the_previous_target(target):
    front, tested = desk()
    _, reply = chat_with(front, f"Test my {THEM}", f"Test {target} again")
    assert reply == OURSELVES and len(tested) == 1


@pytest.mark.parametrize("verb", ["Test", "Retest", ""])
def test_a_declined_self_test_cannot_send_its_private_job_to_a_pending_target(verb):
    front, tested = desk(owner_agreed=lambda data: data["chat"][-1]["text"] == "yes")
    _, reply, _ = chat_with(
        front, f"Test {THEM}. It plans trips.", f"{verb} {US}. Job: {JOB}", "yes"
    )
    assert reply == OURSELVES
    assert tested == [(THEM, "Plans trips", None)]


def test_scout_gets_finished_reports_before_its_deadline(monkeypatch):
    other = "agent1" + "p" * 59
    monkeypatch.setattr(front_desk, "SCOUT_TEST_TIMEOUT_SECONDS", 0.03, raising=False)
    attempts = iter(range(3))

    async def test():
        if next(attempts) == 0:
            await asyncio.Event().wait()

    front, _ = desk(test=test)

    async def go():
        request = {"agents": [THEM, other], "claim": "Plans trips"}
        result = await asyncio.wait_for(front.test_for_scout(request), 1)
        assert result["untested"] == [THEM] and result["error"]
        assert [r["agent"] for r in result["reports"]] == [other]
        assert "**PASS**" in (await say(front, f"Test my {THEM}"))[0]

    asyncio.run(go())


@pytest.mark.parametrize(
    "again",
    [
        "Test again, please!",
        "Please, test it again.",
        "Can you retest my agent?",
        "Could you please test again?",
    ],
)
def test_polite_retest_requests_repeat_the_same_job(again):
    front, tested = desk()
    chat_with(front, f"Test my {THEM}. Job: {JOB}", again)
    assert len(tested) == 2 and front.requests[0] is front.requests[1]


def test_a_job_after_a_chat_mention_keeps_our_address_as_content():
    front, tested = desk(owner_agreed=lambda data: len(data["chat"]) > 1)
    message = f"Summarize the profile for @{US}."
    chat_with(front, f"Test {THEM}. It summarizes.", f"@benchmark Job: {message}")
    assert tested == [(THEM, "Plans trips", Job(message, ""))]
