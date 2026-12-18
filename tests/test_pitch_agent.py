import asyncio
import shutil
import subprocess

import pytest
from aiohttp.test_utils import TestClient, TestServer

from agents.pitch import agent, share, studio
from agents.pitch.agent import Desk, Later
from agents.pitch.maker import MAX_SCENES, write_scenes
from agents.pitch.media import MediaError
from agents.pitch.studio import make_app, save_draft

PROJECT = "We built Scout. It picks the cheapest agent that passed a real test, for teams buying."
CHANGE = "Please make the opening scene shorter."


class Writer:
    """Stands in for the scene writer: two scenes, and a shorter opening line when asked again."""

    def __init__(self):
        self.asked = []
        self.fail: Exception | None = None
        self.hold: asyncio.Event | None = None

    async def __call__(self, chat, scenes, ask):
        self.asked.append((chat, scenes))
        if self.hold:
            await self.hold.wait()
        if self.fail:
            raise self.fail
        opening = "Agents are a gamble." if scenes else "Buying an agent is a gamble."
        says = [opening, "Scout tests first."]
        new = [{"say": s, "picture": f"Picture {n}.", "seconds": 4} for n, s in enumerate(says, 1)]
        return new, f"Cut {len(self.asked)}."


async def no_model(*_):
    raise AssertionError("the model shouldn't be asked")


def talk(desk, *messages, chat="buyer"):
    async def run():
        return [await desk.answer(chat, message) for message in messages]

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
        blank = {f"{part}_{n}": "" for n in range(1, MAX_SCENES + 1) for part in ("say", "picture")}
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
        link = reply.split("record your voice:** ")[1].split()[0]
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


def test_filming_needs_scenes_and_a_public_place_to_watch():
    assert talk(Desk(Writer(), no_model, film=fake_film), "film it") == [agent.NO_DRAFT]
    draft, reply = talk(Desk(Writer(), no_model), PROJECT, "film it")
    assert reply == agent.NOT_OPEN and "film it" not in draft


def test_a_failed_film_can_be_tried_again_and_the_total_is_capped(monkeypatch):
    monkeypatch.setattr(agent, "MAX_FILMS", 1)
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


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg isn't installed")
def test_film_it_ends_on_a_page_anyone_can_watch(tmp_path):
    async def model(instructions, data, schema):
        blank = {f"{part}_{n}": "" for n in range(1, MAX_SCENES + 1) for part in ("say", "picture")}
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
