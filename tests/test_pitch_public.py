"""The public link: the chat hands people to the page, and strangers there are kept in bounds."""

import asyncio
import subprocess

from aiohttp.test_utils import TestClient, TestServer

from agents.pitch import agent, public
from agents.pitch.studio import make_app

OUTSIDE = {"Cf-Connecting-Ip": "203.0.113.9"}
ABOUT = "We built Scout. It picks the cheapest tested agent for your job and budget."


def test_with_a_public_page_the_chat_only_hands_out_the_link(tmp_path):
    async def never(*_):
        raise AssertionError("the chat must not write scenes when it has a page to send people to")

    desk = agent.Desk(
        never, never, public_url="https://studio.example/",
        open_door=lambda text: public.save_start(text, tmp_path),
    )  # fmt: skip
    hello = asyncio.run(desk.answer("a", "hi"))
    assert "https://studio.example/make\n" in hello and "?start=" not in hello

    told = asyncio.run(desk.answer("a", f"@agent1{'q' * 59} {ABOUT}"))
    start = told.split("/make?start=")[1].split()[0]
    assert public.read_start(tmp_path, start) == ABOUT and "already filled in" in told
    assert "film it" not in told.lower().replace("film it,", "")

    replies = [asyncio.run(desk.answer("a", "thanks")) for _ in range(8)]
    assert replies[-1] is None  # two agents can't trade links forever
    assert public.read_start(tmp_path, "../../etc") is None


class Paid:
    def __init__(self):
        self.filmed = []

    async def still(self, prompt, out, like=None):
        out.write_bytes(b"jpg")
        return 0.001

    async def film(self, prompt, still, seconds, out, look="better"):
        self.filmed.append(look)
        tone = ["-f", "lavfi", "-i", f"testsrc=s=320x176:d={seconds}:r=24", "-pix_fmt", "yuv420p"]
        await asyncio.to_thread(
            subprocess.run, ["ffmpeg", "-y", "-v", "error", *tone, str(out)],
            check=True, stdin=subprocess.DEVNULL,
        )  # fmt: skip
        return seconds * 0.04


def test_strangers_share_one_filming_budget_and_never_touch_this_computer(tmp_path, monkeypatch):
    monkeypatch.setattr(public, "FILM_SECONDS", 10)
    runware, toured, read_as = Paid(), [], []

    async def ask(brief, data, schema):
        answer = {name: "" for name in schema["properties"]} | {"note": "Done."}
        return answer | {
            "say_1": "Every inbox is a mess.", "picture_1": "A desk buried in letters.",
            "say_2": "Ours sorts itself.", "picture_2": "A tidy desk at dawn.",
        }  # fmt: skip

    async def tour(text, folder, log, **how):
        toured.append(how)

    async def read_here(text):
        read_as.append("signed in")
        return text

    async def go():
        app = make_app(tmp_path, ask, runware, read=read_here, tour=tour)
        async with TestClient(TestServer(app)) as client:
            # A repo link: starting it would run a stranger's code here, so it is never filmed.
            said = {"text": "Film https://github.com/acme/scout for me", "product": True}
            first = await (await client.post("/api/drafts", json=said, headers=OUTSIDE)).json()
            film = f"/api/drafts/{first['id']}/film"
            ok = await client.post(film, json={"look": "hd"}, headers=OUTSIDE)
            second = await (await client.post("/api/drafts", json=said, headers=OUTSIDE)).json()
            full = await client.post(f"/api/drafts/{second['id']}/film", headers=OUTSIDE)
            mine = await client.post(f"/api/drafts/{second['id']}/film")
            link = public.save_start("hello", tmp_path)
            start = await (await client.get(f"/api/starts/{link}")).json()
            return first, ok.status, full.status, await full.text(), mine.status, start

    first, ok, full, why, mine, start = asyncio.run(go())
    assert toured == [] and read_as == []  # nothing run, nothing read with Keon's sign-in
    assert "only works on the computer Pitch Crew runs on" in first["chat"][-1]["text"]
    assert ok == 200 and runware.filmed[:2] == ["better", "better"]  # not the dearer look
    assert full == 400 and "sold out" in why and "4 seconds are left" in why
    assert mine == 200 and start == {"text": "hello"}  # on this computer nothing is capped
