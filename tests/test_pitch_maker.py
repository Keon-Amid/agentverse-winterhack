"""The video maker, with stand-ins for ASI:One and Runware. The ffmpeg work is real."""

import asyncio
import subprocess

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from agents.pitch import maker
from agents.pitch.media import MediaError, video_seconds
from agents.pitch.studio import make_app, save_draft


def scenes(*pairs, note="Done."):
    answer = {name: "" for name in maker.SCENES_SCHEMA["properties"]} | {"note": note}
    for n, (say, picture) in enumerate(pairs, 1):
        answer |= {f"say_{n}": say, f"picture_{n}": picture}
    return answer


ONE = ("Every inbox is a mess.", "A desk buried in letters.")
TWO = ("Ours sorts itself.", "A tidy desk at dawn.")
NIGHT = ("Ours sorts itself.", "A tidy desk at night.")


class FakeRunware:
    def __init__(self):
        self.drawn, self.filmed, self.fail = [], [], set()

    async def still(self, prompt, out):
        self.drawn.append(prompt)
        out.write_bytes(b"jpg")
        return 0.001

    async def film(self, prompt, still, seconds, out):
        await asyncio.sleep(0)
        if prompt in self.fail:
            raise MediaError("Runware: no")
        self.filmed.append(prompt)
        clip(out, seconds)
        return seconds * 0.03


def clip(out, seconds, size="320x176"):
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"testsrc=s={size}:d={seconds}:r=24",
         "-pix_fmt", "yuv420p", str(out)], check=True, stdin=subprocess.DEVNULL,
    )  # fmt: skip


def beep(out):
    tone = ["-f", "lavfi", "-i", "sine=f=440:d=0.5", "-f", "wav", str(out)]
    subprocess.run(["ffmpeg", "-y", "-v", "error", *tone], check=True, stdin=subprocess.DEVNULL)


def drive(tmp_path, answers, steps, runware=None):
    runware = runware or FakeRunware()
    asked = []

    async def ask(instructions, data, schema):
        asked.append(data)
        return answers.pop(0)

    async def go():
        async with TestClient(TestServer(make_app(tmp_path, ask, runware))) as client:
            return await steps(client)

    return asyncio.run(go()), runware, asked


def test_a_change_redraws_and_refilms_only_the_scene_that_changed(tmp_path):
    async def steps(client):
        draft = await (await client.post("/api/drafts", json={"text": "An inbox agent"})).json()
        assert draft["price"] == 0.18 and draft["film"] is None
        url = f"/api/drafts/{draft['id']}"
        first = await (await client.post(f"{url}/film")).json()
        assert first["price"] == 0 and first["spent"] == pytest.approx(0.182)
        changed = await (await client.post(f"{url}/chat", json={"text": "Set 2 at night"})).json()
        assert changed["price"] == 0.09 and changed["film"] is None
        assert changed["scenes"][0] == first["scenes"][0]
        last = await (await client.post(f"{url}/film")).json()
        booth = await (await client.get(f"/api/projects/{last['film']}")).json()
        assert first["film"] != last["film"]
        return booth

    booth, runware, asked = drive(tmp_path, [scenes(ONE, TWO), scenes(ONE, NIGHT)], steps)
    assert runware.drawn == [ONE[1], TWO[1], NIGHT[1]]
    assert sorted(runware.filmed) == sorted([ONE[1], TWO[1], NIGHT[1]])
    assert asked[1]["current"][0] == {"say": ONE[0], "picture": ONE[1]}
    assert booth["seconds"] == pytest.approx(6, abs=0.1)
    assert booth["script"] == f"0:00 {ONE[0]}\n0:03 {TWO[0]}"


def test_a_failed_scene_does_not_lose_the_paid_one(tmp_path):
    async def steps(client):
        draft = await (await client.post("/api/drafts", json={"text": "x"})).json()
        url = f"/api/drafts/{draft['id']}"
        failed = await client.post(f"{url}/film")
        assert failed.status == 400 and "Runware: no" in await failed.text()
        after = await (await client.get(url)).json()
        assert after["price"] == 0.09 and after["spent"] == pytest.approx(0.092)
        runware.fail.clear()
        assert (await client.post(f"{url}/film")).status == 200

    runware = FakeRunware()
    runware.fail.add(TWO[1])
    drive(tmp_path, [scenes(ONE, TWO)], steps, runware)
    assert runware.filmed == [ONE[1], TWO[1]]


def test_own_recording_is_used_and_not_paid_for(tmp_path):
    clip(tmp_path / "mine.mp4", 1, "200x400")

    async def steps(client):
        draft = await (await client.post("/api/drafts", json={"text": "x"})).json()
        url = f"/api/drafts/{draft['id']}"
        mine = (tmp_path / "mine.mp4").read_bytes()
        added = await (await client.put(f"{url}/scenes/2/clip?name=a.mp4", data=mine)).json()
        assert added["scenes"][1]["own"] and added["price"] == 0.09
        bad = await client.put(f"{url}/scenes/1/clip?name=a.mp4", data=b"not a video")
        assert bad.status == 400
        return await (await client.post(f"{url}/film")).json()

    done, runware, _ = drive(tmp_path, [scenes(ONE, TWO)], steps)
    assert runware.filmed == [ONE[1]]
    seconds = asyncio.run(video_seconds(tmp_path / done["film"] / "source.mp4"))
    assert seconds == pytest.approx(6, abs=0.1)


def test_double_click_and_other_websites_cannot_spend(tmp_path):
    async def steps(client):
        draft = await (await client.post("/api/drafts", json={"text": "x"})).json()
        url = f"/api/drafts/{draft['id']}/film"
        elsewhere = await client.post(url, headers={"Origin": "https://evil.example"})
        both = await asyncio.gather(client.post(url), client.post(url))
        return elsewhere.status, sorted(r.status for r in both)

    statuses, runware, _ = drive(tmp_path, [scenes(ONE, TWO)], steps)
    assert statuses == (403, [200, 409])
    assert len(runware.filmed) == 2


def test_scenes_written_in_chat_open_on_the_page_and_cost_nothing_until_drawn(tmp_path):
    written = [{"say": ONE[0], "picture": ONE[1], "seconds": 3}]
    link = save_draft([{"from": "customer", "text": "x"}], written, tmp_path)

    async def steps(client):
        url = f"/api/drafts/{link.split('#')[1]}"
        before = await (await client.get(url)).json()
        return before, await (await client.post(f"{url}/draw")).json()

    (before, after), runware, _ = drive(tmp_path, [], steps)
    assert before["scenes"][0]["still"] is None and before["price"] == 0.09
    assert before["spent"] == 0 and after["scenes"][0]["still"]
    assert runware.drawn == [ONE[1]]


def test_runware_client_polls_until_ready_and_reports_errors(tmp_path):
    seen = []

    async def api(request):
        assert request.headers["Authorization"] == "Bearer k"
        (task,) = await request.json()
        seen.append(task)
        if task.get("positivePrompt") == "bad":
            return web.json_response({"errors": [{"message": "not allowed"}]}, status=400)
        if task["taskType"] == "audioInference":
            spoken = {
                "taskUUID": task["taskUUID"],
                "cost": 0.001,
                "audioURL": str(request.url / "v"),
            }
            return web.json_response({"data": [spoken]})
        done = {"taskUUID": task["taskUUID"], "cost": 0.09, "videoURL": str(request.url / "v")}
        waiting = {"taskUUID": task["taskUUID"], "status": "processing"}
        ready = [t["taskType"] for t in seen].count("getResponse") == 2
        return web.json_response({"data": [done if ready else waiting]})

    async def video(_):
        return web.Response(body=b"video")

    async def go():
        app = web.Application()
        app.router.add_post("/api", api)
        app.router.add_get("/api/v", video)
        (tmp_path / "s.jpg").write_bytes(b"jpg")
        async with TestServer(app) as server:
            runware = maker.Runware("k", str(server.make_url("/api")), poll=0)
            cost = await runware.film("p", tmp_path / "s.jpg", 3, tmp_path / "c.mp4")
            with pytest.raises(MediaError, match="not allowed"):
                await runware.film("bad", tmp_path / "s.jpg", 3, tmp_path / "d.mp4")
            said = await runware.speak("Hello there.", tmp_path / "line.mp3")
            return cost, said

    assert asyncio.run(go()) == (0.09, 0.001)
    assert seen[-1]["speech"] == {"text": "Hello there."}  # the request Director's code builds
    assert (tmp_path / "c.mp4").read_bytes() == b"video"
    assert seen[0]["inputs"]["frameImages"][0]["image"].startswith("data:image/jpeg;base64,")
    assert [t["taskType"] for t in seen[:3]] == ["videoInference", "getResponse", "getResponse"]


def test_ai_voice_starts_each_line_when_its_words_light_up(tmp_path):
    clip(tmp_path / "demo.mp4", 5)

    class Voice(FakeRunware):
        async def speak(self, text, out):
            beep(out)
            return 0.01

    async def steps(client):
        form = {"script": "0:01 One.\n0:03 Two.", "video": (tmp_path / "demo.mp4").open("rb")}
        made = await (await client.post("/api/projects", data=form)).json()
        url = f"/api/projects/{made['id']}"
        take = await (await client.post(f"{url}/voice")).json()
        assert take == {"file": "take-1.wav", "offset": 0.0, "ai": True, "cost": 0.02}
        assert (await client.post(f"{url}/export", json={"take": 1})).status == 200
        return made["id"]

    project, _, _ = drive(tmp_path, [], steps, Voice())
    heard = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(tmp_path / project / "take-1.wav"),
         "-f", "s16le", "-ac", "1", "-ar", "1000", "-"], check=True, capture_output=True,
    ).stdout  # fmt: skip
    loud = [abs(int.from_bytes(heard[n : n + 2], "little", signed=True)) > 1000
            for n in range(0, len(heard), 2)]  # fmt: skip
    assert len(loud) == pytest.approx(5000, abs=50)
    for start, end, sound in [(0, 950, False), (1050, 1450, True), (1600, 2950, False),
                              (3050, 3450, True), (3600, 4950, False)]:  # fmt: skip
        assert any(loud[start:end]) == sound, (start, end)
    assert not list((tmp_path / project).glob("spoken-*"))


def test_repo_facts_come_from_the_readme_and_the_code_but_not_from_guesses(monkeypatch):
    from types import SimpleNamespace

    from agents.pitch import repo

    async def readme(url):
        return "Scout picks the cheapest tested agent." if url.endswith("/acme/scout") else None

    brief = SimpleNamespace(
        components=["scout: recommends an agent"], features=[], claims=[], tech_stack=[],
        sponsors=[], user_flow="The system runs verification.", problem="Buyers guess.",
    )  # fmt: skip
    monkeypatch.setattr(repo, "readme", readme)
    monkeypatch.setattr(repo, "inspect_codebase", lambda url: brief)

    told = asyncio.run(repo.with_repo("Make it for https://github.com/acme/scout."))
    assert "What github.com/acme/scout says about itself:\nScout picks the cheapest" in told
    assert "Parts: scout: recommends an agent" in told and "verification" not in told
    assert asyncio.run(repo.with_repo("no link here")) == "no link here"
    assert (
        asyncio.run(repo.with_repo("see github.com/acme/private")) == "see github.com/acme/private"
    )
