import asyncio
import json
import shutil
import subprocess

import pytest
from aiohttp.test_utils import TestClient, TestServer

from agents.pitch import agent, share, studio
from agents.pitch.agent import Desk, Later
from agents.pitch.maker import CHUNK, write_scenes
from agents.pitch.media import MediaError
from agents.pitch.studio import make_app, save_draft

PROJECT = "We built Scout. It picks the cheapest agent that passed a real test, for teams buying."
CHANGE = "Please make the opening scene shorter."


class Writer:
    """Stands in for the scene writer: two scenes, and a shorter opening line when asked again."""

    def __init__(self):
        self.asked = []
        self.lengths = []
        self.fail: Exception | None = None
        self.hold: asyncio.Event | None = None

    async def __call__(self, chat, scenes, ask, seconds=None):
        self.asked.append((chat, scenes))
        self.lengths.append(seconds)
        if self.hold:
            await self.hold.wait()
        if self.fail:
            raise self.fail
        opening = "Agents are a gamble." if scenes else "Buying an agent is a gamble."
        says = [opening, "Scout tests first."]
        if seconds and seconds > 60:  # a long video: many scenes with long picture notes
            says = [f"Point number {n} of the long cut is made here." for n in range(seconds // 9)]
        picture = "A long description of the shot that goes on about light and camera moves. " * 4
        new = [
            {"say": say, "picture": f"Picture {n}. {picture if len(says) > 2 else ''}".strip(),
             "seconds": 9 if len(says) > 2 else 4}
            for n, say in enumerate(says, 1)
        ]  # fmt: skip
        return new, f"Cut {len(self.asked)}."


async def no_model(*_):
    raise AssertionError("the model shouldn't be asked")


def talk(desk, *messages, chat="buyer"):
    """The replies. A long script sends "On it" first; here we wait and keep what follows."""

    async def run():
        replies = []
        for message in messages:
            reply = await desk.answer(chat, message)
            if isinstance(reply, Later) and reply.now.startswith("On it."):
                reply = await reply.later
            replies.append(reply)
        return replies

    return asyncio.run(run())


def test_explains_itself_before_writing_anything():
    writer = Writer()
    desk = Desk(writer, no_model)
    replies = talk(desk, "hi", "What can you do?", "make a video", "captions", "listing")
    assert replies[:3] == [agent.HELP] * 3 and replies[3:] == [agent.NO_DRAFT] * 2
    assert writer.asked == []


def test_first_draft_reads_as_a_storyboard():
    (reply,) = talk(Desk(Writer(), no_model), PROJECT)
    assert reply.startswith("**Your demo video, draft 1** (2 scenes, 8 seconds)")
    assert "**1. 0:00** “Buying an agent is a gamble.”" in reply
    assert "**2. 0:04** “Scout tests first.”" in reply
    assert "*On screen: Picture 2.*" in reply and "Cut 1." in reply
    assert "http" not in reply  # no link until customers can open the studio


def test_a_change_builds_on_the_same_video():
    writer = Writer()
    replies = talk(Desk(writer, no_model), PROJECT, CHANGE)
    chat, scenes = writer.asked[1]
    assert [turn["text"] for turn in chat] == [PROJECT, "Cut 1.", CHANGE]
    assert scenes[0]["say"] == "Buying an agent is a gamble."
    assert (
        replies[1].startswith("**Your demo video, draft 2**")
        and "Agents are a gamble" in replies[1]
    )


def test_each_chat_has_its_own_video_and_new_starts_over():
    writer = Writer()
    desk = Desk(writer, no_model)
    talk(desk, PROJECT)
    talk(desk, PROJECT, chat="someone else")
    assert talk(desk, "new", PROJECT)[0] == agent.FRESH
    assert [scenes for _, scenes in writer.asked] == [[], [], []]


def test_captions_are_timed_to_the_scenes():
    _, captions = talk(Desk(Writer(), no_model), PROJECT, "Captions")
    assert "captions.srt" in captions and "1\n00:00:00," in captions
    assert "Buying an agent is a gamble." in captions and "\n00:00:04," in captions


def test_listing_uses_only_what_the_customer_said():
    seen = {}

    async def model(instructions, data, schema):
        seen.update(data)
        return {
            "name": "Scout",
            "description": "Picks tested agents.",
            "test_prompt": "Find me one.",
        }

    _, listing = talk(Desk(Writer(), model), PROJECT, "listing")
    assert seen == {"chat": [PROJECT]}
    assert "**Name:** Scout" in listing and "**Test prompt:** Find me one." in listing


def test_says_thanks_once_then_stays_quiet():
    writer = Writer()
    replies = talk(Desk(writer, no_model), PROJECT, "thanks!", "ok great", "Thank you")
    assert replies[1:] == [agent.WELCOME, None, None] and len(writer.asked) == 1


def test_stops_changing_a_video_at_the_limit(monkeypatch):
    monkeypatch.setattr(agent, "MAX_CHANGES", 2)
    writer = Writer()
    replies = talk(Desk(writer, no_model), PROJECT, CHANGE, CHANGE, CHANGE)
    assert replies[2] == agent.ENOUGH and replies[3] is None and len(writer.asked) == 2


def test_hourly_limit_covers_everyone_and_lifts(monkeypatch):
    monkeypatch.setattr(agent, "MAX_PER_HOUR", 1)
    now = [0.0]
    desk = Desk(Writer(), no_model, clock=lambda: now[0])
    assert talk(desk, PROJECT, chat="a")[0].startswith("**Your demo video")
    assert talk(desk, PROJECT, chat="b") == [agent.FULL]
    now[0] = 3601
    assert talk(desk, PROJECT, chat="b")[0].startswith("**Your demo video")


def test_a_second_message_waits_for_the_first():
    async def run():
        writer = Writer()
        writer.hold = asyncio.Event()
        desk = Desk(writer, no_model)
        first = asyncio.create_task(desk.answer("buyer", PROJECT))
        await asyncio.sleep(0)
        assert await desk.answer("buyer", CHANGE) == agent.WORKING
        writer.hold.set()
        assert (await first).startswith("**Your demo video")
        assert len(writer.asked) == 1

    asyncio.run(run())


def test_passes_on_what_the_writer_needs_and_refuses_an_essay():
    writer = Writer()
    desk = Desk(writer, no_model)
    writer.fail = MediaError("Tell me what it does and who it's for.")
    assert talk(desk, PROJECT) == ["Tell me what it does and who it's for."]
    writer.fail = None
    assert talk(desk, "word " * 900) == [agent.TOO_LONG]
    assert talk(desk, PROJECT)[0].startswith("**Your demo video, draft 1**")


def test_remembers_each_video_across_a_restart(tmp_path):
    memory = tmp_path / "pitch" / "chats.json"
    talk(Desk(Writer(), no_model, memory=memory), PROJECT)
    writer = Writer()
    (reply,) = talk(Desk(writer, no_model, memory=memory), CHANGE)
    assert writer.asked[0][1][0]["say"] == "Buying an agent is a gamble."
    assert reply.startswith("**Your demo video, draft 2**")


def test_the_link_opens_the_same_scenes_in_the_real_studio(tmp_path):
    async def model(instructions, data, schema):
        blank = {f"{part}_{n}": "" for n in range(1, CHUNK + 1) for part in ("say", "picture")}
        return {
            **blank,
            "note": "Here's a first cut.",
            "say_1": "Buying an agent is a gamble.",
            "picture_1": "A hand hovering over a buy button, soft light.",
            "say_2": "Scout tests it before you pay.",
            "picture_2": "A magnifying glass over a small robot.",
        }

    class Pictures:
        async def still(self, prompt, out):
            raise AssertionError("chatting must never pay for a picture")

    async def run():
        desk = Desk(
            write_scenes,
            model,
            lambda chat, scenes: save_draft(chat, scenes, tmp_path),
            "https://pitch.example/",
        )
        reply = await desk.answer("buyer", PROJECT)
        link = reply.split("your own recordings at ")[1].split()[0]
        assert link.startswith("https://pitch.example/make#")
        async with TestClient(TestServer(make_app(tmp_path, model, Pictures()))) as studio:
            page = await studio.get(f"/api/drafts/{link.rsplit('#', 1)[1]}")
            return reply, await page.json()

    reply, draft = asyncio.run(run())
    assert "draft 1** (2 scenes" in reply and "Here's a first cut." in reply
    assert [scene["say"] for scene in draft["scenes"]] == [
        "Buying an agent is a gamble.",
        "Scout tests it before you pay.",
    ]
    assert draft["chat"][0] == {"from": "customer", "text": PROJECT} and draft["spent"] == 0


def test_a_github_link_is_enough_and_its_readme_reaches_the_writer():
    async def read(url):
        return "Scout picks the cheapest tested agent." if url.endswith("/acme/scout") else None

    writer = Writer()
    (reply,) = talk(Desk(writer, no_model, read_repo=read), "github.com/acme/scout.git")
    said = writer.asked[0][0][0]["text"]
    assert "The README of github.com/acme/scout:\nScout picks the cheapest tested agent." in said
    assert "I read the README of github.com/acme/scout. Cut 1." in reply


def test_says_so_when_it_cannot_read_the_repo():
    async def read(url):
        return None

    writer = Writer()
    desk = Desk(writer, no_model, read_repo=read)
    assert talk(desk, "Here it is: https://github.com/acme/private-thing") == [agent.NO_README]
    assert writer.asked == []


async def fake_film(chat, scenes):
    return "https://v.example/v/0123456789ab"


def test_films_once_per_chat_and_sends_the_link():
    async def run():
        desk = Desk(Writer(), no_model, film=fake_film)
        draft = await desk.answer("buyer", PROJECT)
        assert "Say **film it**" in draft
        filming = await desk.answer("buyer", "Film it!")
        assert isinstance(filming, Later) and "Filming your 2 scenes now" in filming.now
        assert await desk.answer("buyer", CHANGE) == agent.STILL_FILMING
        ready = await filming.later
        assert "https://v.example/v/0123456789ab" in ready and "no voice yet" in ready
        again = await desk.answer("buyer", "film it")
        assert again == agent.ONE_EACH.format(link="https://v.example/v/0123456789ab")
        await desk.answer("buyer", "new")
        assert "Say **film it**" not in await desk.answer("buyer", PROJECT)
        assert await desk.answer("buyer", "film it") == again

    asyncio.run(run())


def test_commands_work_with_the_agents_address_in_front():
    me = "@agent1qgxpktueh45094jd845deymtqzpepq8wdcnx605uaseq4a3gvu4svqa9eze"
    writer = Writer()

    async def run():
        desk = Desk(writer, no_model, film=fake_film)
        await desk.answer("buyer", f"{me} {PROJECT}")
        assert "captions.srt" in await desk.answer("buyer", f"{me} captions")
        filming = await desk.answer("buyer", f"{me} film it")
        assert isinstance(filming, Later)
        assert "https://v.example/v/0123456789ab" in await filming.later

    asyncio.run(run())
    assert len(writer.asked) == 1 and me not in str(writer.asked)


def test_filming_needs_scenes_and_a_public_place_to_watch():
    assert talk(Desk(Writer(), no_model, film=fake_film), "film it") == [agent.NO_DRAFT]
    draft, reply = talk(Desk(Writer(), no_model), PROJECT, "film it")
    assert reply == agent.NOT_OPEN and "film it" not in draft


def test_a_failed_film_can_be_tried_again_and_total_seconds_are_capped(monkeypatch):
    monkeypatch.setattr(agent, "MAX_FILMED_SECONDS", 12)  # room for one 8-second video
    fail = [True]

    async def film(chat, scenes):
        if fail:
            fail.pop()
            raise MediaError("Runware took too long to film a scene. Try again.")
        return "https://v.example/v/0123456789ab"

    async def run():
        desk = Desk(Writer(), no_model, film=film)
        await desk.answer("a", PROJECT)
        failed = await (await desk.answer("a", "film it")).later
        assert "didn't finish" in failed and "Runware took too long" in failed
        assert "is ready" in await (await desk.answer("a", "film it")).later
        await desk.answer("b", PROJECT)
        assert await desk.answer("b", "film it") == agent.SOLD_OUT

    asyncio.run(run())


def test_a_long_video_is_script_only(monkeypatch):
    async def film(chat, scenes):
        raise AssertionError("a long video must never be filmed from chat")

    monkeypatch.setattr(agent, "MAX_FILM_SECONDS", 45)  # a lower limit than the real one
    desk = Desk(Writer(), no_model, film=film)
    draft, refused = talk(desk, f"{PROJECT} Make it 3 minutes.", "film it")
    assert "up to 45 seconds from chat, so this one is script and captions only" in draft
    assert "Say **film it**" not in draft
    assert "this video runs 3 minutes" in refused and "film up to 45 seconds" in refused


def test_any_length_pitch_crew_writes_can_be_filmed():
    asked = []

    async def film(chat, scenes):
        asked.append(sum(scene["seconds"] for scene in scenes))
        return "https://v.example/v/0123456789ab"

    desk = Desk(Writer(), no_model, film=film)
    draft, filming = talk(desk, f"{PROJECT} Make it 3 minutes.", "film it")
    assert "Say **film it**" in draft and "script and captions only" not in draft
    assert "about 10 minutes" in filming.now
    assert "is ready" in asyncio.run(filming.later) and asked == [180]


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg isn't installed")
def test_film_it_ends_on_a_page_anyone_can_watch(tmp_path):
    async def model(instructions, data, schema):
        blank = {f"{part}_{n}": "" for n in range(1, CHUNK + 1) for part in ("say", "picture")}
        return {
            **blank,
            "note": "Here's a first cut.",
            "say_1": "Buying an agent is a gamble.",
            "picture_1": "A hand hovering over a buy button, soft light.",
            "say_2": "Scout tests it before you pay.",
            "picture_2": "A magnifying glass over a small robot.",
        }

    made = tmp_path / "one-second.mp4"
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=blue:s=320x176:r=30:d=1",
         "-pix_fmt", "yuv420p", str(made)],
        check=True, stdin=subprocess.DEVNULL,
    )  # fmt: skip
    clip = made.read_bytes()

    class Camera:
        """Stands in for Runware: a picture is a few bytes, a clip is a real one-second video."""

        filmed = 0

        async def still(self, prompt, out):
            out.write_bytes(b"jpg")
            return 0.001

        async def film(self, prompt, still, seconds, out):
            Camera.filmed += 1
            out.write_bytes(clip)
            return 0.09

    async def run():
        async with (
            TestServer(studio.make_app(tmp_path, model, Camera())) as studio_server,
            TestClient(TestServer(share.make_app(tmp_path))) as public,
        ):
            film = agent.studio_film(
                "https://v.example/",
                lambda chat, scenes: studio.save_draft(chat, scenes, tmp_path),
                str(studio_server.make_url("")).rstrip("/"),
            )
            desk = Desk(write_scenes, model, film=film)
            await desk.answer("buyer", PROJECT)
            ready = await (await desk.answer("buyer", "film it")).later
            link = ready.split("is ready:** ")[1].split()[0]
            assert link.startswith("https://v.example/v/")
            path = link.removeprefix("https://v.example")
            page = await public.get(path)
            video = await public.get(f"{path}/video.mp4")
            return await page.text(), video.status, (await video.read())[4:8]

    page, status, kind = asyncio.run(run())
    assert "Buying an agent is a gamble." in page and "No voice yet" in page
    assert status == 200 and kind == b"ftyp" and Camera.filmed == 2


@pytest.mark.parametrize(
    ("text", "seconds"),
    [
        ("3 minutes", 180),
        ("make it 90 seconds", 90),
        ("2 min please", 120),
        ("1:30", 90),
        ("Make it a minute and a half", 90),
        ("keep it to 45s", 45),
        ("1 minute 30 seconds", 90),
        ("Half a minute", 30),
        (f"{PROJECT} It should be about two minutes long.", 120),
        (f"{PROJECT} I want a 3-minute video for the judges tonight.", 180),
        (f"{PROJECT} It answers in 5 seconds and saves teams 10 minutes a day.", None),
        ("Open with the problem and make the ending warmer", None),
    ],
)
def test_reads_the_length_a_customer_asks_for(text, seconds):
    assert agent.read_length(text) == seconds


def test_a_new_video_is_short_and_asks_how_long_it_should_be():
    writer = Writer()
    (reply,) = talk(Desk(writer, no_model), PROJECT)
    assert writer.lengths == [None]
    assert "This video runs 8 seconds. How long do you want it?" in reply
    assert (
        'How long do you want it? Say a length like "make it 3 minutes", up to 3 minutes.' in reply
    )


def test_a_length_is_passed_on_once_and_the_reply_says_how_long_it_runs():
    writer = Writer()
    desk = Desk(writer, no_model)
    _, long, change = talk(desk, PROJECT, "make it 3 minutes", CHANGE)
    assert writer.lengths == [None, 180, None]  # a later change keeps the length it has
    assert long.startswith("**Your demo video, draft 2** (20 scenes, 3 minutes)")
    assert "How long do you want it" not in long and "How long do you want it" not in change


def test_a_three_minute_video_still_fits_one_message():
    (reply,) = talk(Desk(Writer(), no_model), f"{PROJECT} Make it 3 minutes.")
    assert len(reply) <= agent.MAX_REPLY
    assert "**20. 2:51** “Point number 19 of the long cut is made here.”" in reply
    assert "…*" in reply and "goes on about light and camera moves. A long" not in reply


def test_drops_picture_notes_when_even_short_ones_do_not_fit(monkeypatch):
    monkeypatch.setattr(agent, "MAX_REPLY", 2600)
    (reply,) = talk(Desk(Writer(), no_model), f"{PROJECT} Make it 3 minutes.")
    assert "On screen" not in reply and "I left out the picture notes" in reply
    assert "**20. 2:51**" in reply and "Say **captions**" in reply


def test_lengths_outside_the_range_are_pulled_in_and_said_so():
    writer = Writer()
    desk = Desk(writer, no_model)
    _, reply = talk(desk, PROJECT, "make it 10 minutes")
    assert writer.lengths[-1] == 180
    assert "I make videos from 15 seconds to 3 minutes, so I aimed for 3 minutes." in reply


def test_a_length_given_before_the_description_is_kept():
    writer = Writer()
    noted, reply = talk(Desk(writer, no_model), "2 minutes", PROJECT)
    assert noted == agent.LENGTH_NOTED.format(length="2 minutes")
    assert writer.lengths == [120] and "13 scenes" in reply


def test_an_older_writer_without_lengths_still_works():
    asked = []

    async def old_writer(chat, scenes, ask):
        asked.append(chat)
        return [{"say": "Scout tests first.", "picture": "Picture.", "seconds": 4}], "Cut."

    first, second = talk(Desk(old_writer, no_model), PROJECT, "make it 3 minutes")
    assert len(asked) == 2 and "How long do you want it" not in first
    assert "I can't change the length yet, so this runs 4 seconds." in second


def test_remembers_filmed_seconds_from_before_they_were_counted(tmp_path, monkeypatch):
    monkeypatch.setattr(agent, "MAX_FILMED_SECONDS", 12)
    memory = tmp_path / "chats.json"
    old = {"a|1": {"chat": [], "changes": 1, "film": "https://v.example/v/0123456789ab",
                   "scenes": [{"say": "One.", "picture": "P.", "seconds": 8}]}}  # fmt: skip
    memory.write_text(json.dumps(old))
    desk = Desk(Writer(), no_model, memory=memory, film=fake_film)
    assert talk(desk, PROJECT, "film it", chat="b|1")[1] == agent.SOLD_OUT


def test_commands_are_understood_however_they_are_phrased():
    for said, wanted in [
        ("can you film it please", "film"), ("ok film the video now", "film"),
        ("send me the captions", "captions"), ("subtitles please", "captions"),
        ("write my listing", "listing"), ("start over", "new"), ("new video", "new"),
        ("film it at night", None), ("make it feel like a film noir", None),
        ("start", None), ("add captions about pricing to scene two and three please", None),
    ]:  # fmt: skip
        assert agent.asks_for(said) == wanted, said


def test_a_long_script_says_it_is_working_and_a_filmed_video_comes_back_narrated():
    async def film(chat, scenes):
        return "https://watch.example/v/abc", True, "abc"

    desk = Desk(Writer(), no_model, film=film, public_url="https://studio.example")

    async def run():
        slow = await desk.answer("buyer", f"Make it 2 minutes. {PROJECT}")
        assert isinstance(slow, Later) and slow.now.startswith(
            "On it. Writing your video (2 minutes)"
        )
        assert await desk.answer("buyer", "captions") == agent.WORKING  # still writing
        assert "draft 1" in await slow.later
        await desk.answer("buyer", "make it 20 seconds")
        filming = await desk.answer("buyer", "can you film it please")
        return await filming.later

    ready = asyncio.run(run())
    assert "https://watch.example/v/abc" in ready and "An AI voice reads your script." in ready
    assert "Record over it here: https://studio.example/#abc" in ready


def test_a_public_web_address_gets_its_real_site_recorded_by_the_studio():
    calls, filmed = [], []

    async def studio_write(draft, text, seconds):
        calls.append((draft, text, seconds))
        if "broken.example" in text:
            raise agent.MediaError("A recording is already running. Try again in a minute.")
        scenes = [
            {"say": "Guessing is slow.", "picture": "A desk.", "seconds": 4, "product": False},
            {"say": "Here it is, live.", "picture": "The site.", "seconds": 6, "product": True},
        ]
        return "d1", scenes, f"Version {len(calls)}."

    async def film(chat, scenes, draft=None):
        filmed.append(draft)
        return "https://watch.example/v/abc", True, "abc"

    def site_in(text):
        found = [word for word in text.split() if word.startswith("https://")]
        return found[0] if found else None

    desk = Desk(
        Writer(), no_model, film=film, public_url="https://studio.example",
        save_draft=lambda *_: "x#copy", studio_write=studio_write, site_in=site_in,
    )  # fmt: skip

    async def run():
        first = await desk.answer("buyer", f"{PROJECT} See https://scout.example")
        assert isinstance(first, Later) and "opening https://scout.example" in first.now
        board = await first.later
        changed = await desk.answer("buyer", "open with the problem instead of the desk")
        changed = await changed.later
        ready = await (await desk.answer("buyer", "film it")).later
        busy = await desk.answer("other", f"{PROJECT} See https://broken.example")
        return board, changed, ready, await busy.later

    board, changed, ready, busy = asyncio.run(run())
    assert "your real product, recorded from your site" in board and "*On screen: A desk.*" in board
    assert "https://studio.example/make#d1" in board and "Version 2." in changed
    assert [draft for draft, _, _ in calls][:2] == [None, "d1"]  # changes go to the same draft
    assert (
        filmed == ["d1"] and "watch.example/v/abc" in ready
    )  # the recording is filmed, not a copy
    assert busy == "A recording is already running. Try again in a minute."


def test_the_studio_can_ask_another_agent_but_only_with_the_key_and_within_limits():
    from types import SimpleNamespace

    other, own, asked = "agent1" + "b" * 59, "agent1" + "a" * 59, []
    gate = asyncio.Event()

    async def send(address, text, timeout):
        asked.append((address, text, timeout))
        await gate.wait()
        return SimpleNamespace(text="I test agents.", seconds=2.5, delivered=True)

    now = [0.0]
    talker = agent.Talker(send, own, "secret", clock=lambda: now[0])
    nothing = {"text": "", "seconds": 0.0, "delivered": False}

    async def run():
        assert await talker.ask("wrong", other, "hi") == nothing
        assert await talker.ask("secret", own, "hi") == nothing  # never itself
        assert await talker.ask("secret", "not an address", "hi") == nothing
        assert await talker.ask("secret", other, "  ") == nothing
        assert asked == []
        three = [asyncio.create_task(talker.ask("secret", other, " hi ")) for _ in range(3)]
        await asyncio.sleep(0)
        assert await talker.ask("secret", other, "hi") == nothing  # three are already running
        gate.set()
        answers = await asyncio.gather(*three)
        for _ in range(agent.TALK_PER_HOUR - 3):
            await talker.ask("secret", other, "hi")
        full = await talker.ask("secret", other, "hi")
        now[0] = 3700.0
        return answers, full, await talker.ask("secret", other, "hi")

    answers, full, later = asyncio.run(run())
    good = {"text": "I test agents.", "seconds": 2.5, "delivered": True}
    assert answers == [good] * 3 and asked[0] == (other, "hi", agent.TALK_SECONDS)
    assert full == nothing and later == good  # 60 an hour, then it opens again


def test_the_chat_describes_what_will_really_be_filmed():
    scenes = [
        {"say": "Buying agents is a gamble.", "picture": "Office workers and orbs.", "seconds": 7,
         "title": "Buying Agents Is a Gamble"},
        {"say": "Here it is.", "picture": "The site.", "seconds": 6, "product": True, "title": "x"},
    ]  # fmt: skip
    board = agent.storyboard(scenes, "Done.", 1)
    assert "*On screen: the headline “Buying Agents Is a Gamble” over moving footage.*" in board
    assert "Office workers" not in board and "your real product, recorded from your site" in board


def test_a_failed_clip_is_asked_for_again_and_the_same_footage_is_reused(tmp_path):
    from aiohttp import web
    from aiohttp.test_utils import TestServer

    calls, saved = [], []

    async def film(request):
        calls.append(request.match_info["id"])
        assert request.headers["X-Forwarded-For"] == "asi-one"
        if len(calls) == 1:
            return web.Response(status=400, text="Runware: a clip failed. Try again.")
        return web.json_response({"film": "abc"})

    async def voice(request):
        return web.json_response({"file": "take-1.wav"}, status=201)

    async def show(request):
        return web.json_response({"takes": [{}]})

    async def export(request):
        return web.json_response({"video": "/media/abc/final.mp4"})

    def save_draft(chat, scenes):
        saved.append(len(scenes))
        return f"http://127.0.0.1:8010/make#draft{len(saved)}"

    async def run():
        app = web.Application()
        app.router.add_post("/api/drafts/{id}/film", film)
        app.router.add_post("/api/projects/abc/voice", voice)
        app.router.add_get("/api/projects/abc", show)
        app.router.add_post("/api/projects/abc/export", export)
        async with TestServer(app) as server:
            films = agent.studio_film(
                "https://watch.example", save_draft, str(server.make_url("")).rstrip("/"),
                retry_after=0,
            )  # fmt: skip
            memory = tmp_path / "chats.json"
            desk = Desk(Writer(), no_model, save_draft=save_draft, memory=memory, film=films)
            await desk.answer("a", PROJECT)
            ready = await (await desk.answer("a", "film it")).later
            # After a restart the chat still knows its draft, so nothing is filmed twice.
            again = Desk(Writer(), no_model, save_draft=save_draft, memory=memory, film=films)
            return ready, again._chats["a"]["draft"]

    ready, remembered = asyncio.run(run())
    assert "https://watch.example/v/abc" in ready and "An AI voice reads your script." in ready
    assert calls == ["draft1", "draft1"] and saved == [2]  # asked twice, same draft, saved once
    assert remembered == "draft1"
