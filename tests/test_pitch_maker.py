"""The video maker, with stand-ins for ASI:One and Runware. The ffmpeg work is real."""

import asyncio
import re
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
        self.drawn, self.filmed, self.fail, self.models, self.looks = [], [], set(), [], []

    async def still(self, prompt, out, like=None):
        self.drawn.append(prompt)
        self.models.append(like and like.read_bytes())
        out.write_bytes(b"jpg")
        return 0.001

    async def film(self, prompt, still, seconds, out, look="better"):
        self.looks.append(look)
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
        assert draft["price"] == 0.24 and draft["film"] is None
        url = f"/api/drafts/{draft['id']}"
        first = await (await client.post(f"{url}/film")).json()
        assert first["price"] == 0 and first["spent"] == pytest.approx(0.182)
        changed = await (await client.post(f"{url}/chat", json={"text": "Set 2 at night"})).json()
        assert changed["price"] == 0.12 and changed["film"] is None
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
        assert after["price"] == 0.12 and after["spent"] == pytest.approx(0.092)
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
        assert added["scenes"][1]["own"] and added["price"] == 0.12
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
    assert before["scenes"][0]["still"] is None and before["price"] == 0.12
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
    gone = "see github.com/acme/private"
    unread = repo.UNREAD.format(name="acme/private")
    assert asyncio.run(repo.with_repo(gone)) == f"{gone}\n\n{unread}"

    cloned = []
    monkeypatch.setattr(repo, "_signed_in", lambda url: cloned.append(url) or "A private readme.")
    assert "A private readme." in asyncio.run(repo.with_repo(gone, signed_in=True))
    assert cloned == ["https://github.com/acme/private"]


def long_writer(facts=99):
    """Stands in for the model: fills every scene it is asked for, until it runs out of facts."""
    asked = []

    async def ask(brief, data, schema):
        first, last = (int(n) for n in re.search(r"scenes (\d+) to (\d+)", brief).groups())
        asked.append((first, last, data))
        answer = {name: "" for name in schema["properties"]} | {"note": "ok"}
        for slot, number in enumerate(range(first, last + 1), 1):
            if number > facts:
                break
            now = data.get("current", [{}] * 6)[slot - 1] if "current" in data else {}
            funnier = "funnier " if "scene 9" in data["chat"][-1]["text"] and number == 9 else ""
            words = now.get("say", "").removeprefix("funnier ") or f"Point {number} " + "word " * 15
            answer |= {f"say_{slot}": funnier + words, f"picture_{slot}": f"Picture {number}."}
        return answer

    return ask, asked


def test_a_three_minute_video_is_written_in_parts_and_changed_one_scene_at_a_time():
    ask, asked = long_writer()
    chat = [{"from": "customer", "text": "A long story about our product."}]
    made, note = asyncio.run(maker.write_scenes(chat, [], ask, seconds=180))
    total = sum(s["seconds"] for s in made)
    assert len(made) == 24 and 170 <= total <= 200
    assert note.startswith(f"I wrote a {total // 60}:{total % 60:02d} video in 24 scenes.")
    assert [(a, b) for a, b, _ in asked] == [(1, 6), (7, 12), (13, 18), (19, 24)]
    assert len(asked[1][2]["earlier"]) == 6  # each part reads what came before it

    for scene in made:
        scene["still"] = "kept.jpg"
    del asked[:]
    chat = [*chat, {"from": "customer", "text": "Make scene 9 funnier"}]
    changed, note = asyncio.run(maker.write_scenes(chat, made, ask))
    assert note == "I changed scene 9." and len(changed) == 24
    assert [n for n, (a, b) in enumerate(zip(made, changed, strict=True), 1) if a != b] == [9]
    assert all("still" in s for s in changed) and len(asked[0][2]["script"]) == 24

    shorter, _ = asyncio.run(maker.write_scenes(chat, changed, ask, seconds=30))
    assert len(shorter) == 4  # a clearly different length writes the video again


def test_a_video_is_as_long_as_asked_even_when_the_writer_holds_back():
    """Keon asked for 3 minutes about one sentence and got 21 seconds."""
    ask, _ = long_writer(facts=99)
    lazy = iter([3, 0, 6, 6, 6, 6])  # how many scenes each request really gets back

    async def stingy(brief, data, schema):
        answer, most = await ask(brief, data, schema), next(lazy, 6)
        return {
            k: ("" if k != "note" and int(k.rsplit("_")[-1]) > most else v)
            for k, v in answer.items()
        }

    chat = [{"from": "customer", "text": "this is a security project i made"}]
    made, note = asyncio.run(maker.write_scenes(chat, [], stingy, 180))
    assert len(made) == 24 and sum(s["seconds"] for s in made) >= 180
    assert note.startswith("I wrote a 3:12 video in 24 scenes. You didn't tell me much")

    short, note = asyncio.run(maker.write_scenes(chat, [], ask, 30))
    assert sum(s["seconds"] for s in short) >= 30 and "didn't tell me much" in note
    brief = [{"say": "Hi.", "picture": "p", "seconds": 3} for _ in range(4)]
    maker._fill(brief, 30)
    assert [s["seconds"] for s in brief] == [8, 8, 7, 7]  # short lines get pauses, evenly
    more = [*chat, {"from": "customer", "text": "ok"}]
    again, _ = asyncio.run(maker.write_scenes(more, short, ask))
    assert [s["seconds"] for s in again] == [s["seconds"] for s in short]  # so clips are reused


def test_the_page_passes_the_chosen_length_and_refuses_a_silly_one(tmp_path):
    ask, _ = long_writer()

    async def steps(client):
        bad = await client.post("/api/drafts", json={"text": "x", "seconds": 9000})
        draft = await (await client.post("/api/drafts", json={"text": "x", "seconds": 60})).json()
        return bad.status, draft

    async def go():
        async with TestClient(TestServer(make_app(tmp_path, ask, FakeRunware()))) as client:
            return await steps(client)

    status, draft = asyncio.run(go())
    assert status == 400 and not list((tmp_path / "drafts").glob("*/"))[1:]
    assert len(draft["scenes"]) == 8 and draft["seconds"] == sum(
        s["seconds"] for s in draft["scenes"]
    )
    assert draft["price"] == round(draft["seconds"] * 0.04, 2)


HERO = "A woman in her thirties with short dark hair and a mustard-yellow sweater"
STYLE = "Warm cinematic photo."


def test_scenes_with_the_same_character_are_drawn_from_the_first_one(tmp_path):
    market = ("She can't choose.", f"{HERO} frowns at a stall. {STYLE}")
    robots = ("Benchmark tests them.", f"A grey robot checks three tin robots. {STYLE}")
    home = ("Now she knows.", f"{HERO} smiles at home. {STYLE}")
    assert maker.models_for([{"picture": p} for _, p in (market, robots, home)]) == [None, None, 0]

    async def steps(client):
        return await (await client.post("/api/drafts", json={"text": "x"})).json()

    class Named(FakeRunware):
        async def still(self, prompt, out, like=None):
            cost = await super().still(prompt, out, like)
            out.write_bytes(prompt.encode())
            return cost

    _, runware, _ = drive(tmp_path, [scenes(market, robots, home)], steps, Named())
    assert runware.drawn == [market[1], robots[1], home[1]]  # the two without a model go first
    assert runware.models == [None, None, market[1].encode()]


def test_a_better_look_costs_more_and_is_filmed_again(tmp_path):
    async def steps(client):
        draft = await (await client.post("/api/drafts", json={"text": "x"})).json()
        url = f"/api/drafts/{draft['id']}/film"
        assert draft["prices"] == {"standard": 0.18, "better": 0.24, "hd": 0.72}
        assert (await client.post(url, json={"look": "imax"})).status == 400
        first = await (await client.post(url)).json()
        assert first["look"] == "better" and first["prices"] == {
            "standard": 0.18,
            "better": 0,
            "hd": 0.72,
        }
        sharp = await (await client.post(url, json={"look": "hd"})).json()
        assert sharp["look"] == "hd" and sharp["prices"]["hd"] == 0
        return sharp["film"]

    film, runware, _ = drive(tmp_path, [scenes(ONE, TWO)], steps)
    assert runware.looks == ["better", "better", "hd", "hd"]
    probe = ["ffprobe", "-v", "error", "-show_entries", "stream=width,height", "-of", "csv=p=0"]
    video = str(tmp_path / film / "source.mp4")
    assert (
        subprocess.run([*probe, video], check=True, capture_output=True).stdout.strip()
        == b"1920,1080"
    )


def test_two_runware_accounts_share_the_work_and_one_covers_for_the_other(tmp_path, monkeypatch):
    used = []

    async def api(request):
        key = request.headers["Authorization"].removeprefix("Bearer ")
        (task,) = await request.json()
        used.append((task["taskType"], key))
        if key == "broke":
            return web.json_response({"errors": [{"message": "Insufficient credits"}]}, status=402)
        ready = {"taskUUID": task["taskUUID"], "cost": 0.01, "imageURL": str(request.url / "v")}
        ready |= {"videoURL": str(request.url / "v")} if task["taskType"] == "getResponse" else {}
        return web.json_response({"data": [ready]})

    async def picture(_):
        return web.Response(body=b"jpg")

    async def go(first, spare):
        monkeypatch.setenv("RUNWARE_API_KEY", first)
        monkeypatch.setenv("RUNWARE_API_KEY_SPARE", spare)
        app = web.Application()
        app.router.add_post("/api", api)
        app.router.add_get("/api/v", picture)
        async with TestServer(app) as server:
            runware = maker.Runware(url=str(server.make_url("/api")), poll=0)
            for n in range(4):
                await runware.still("p", tmp_path / f"{n}.jpg")
            await runware.film("p", tmp_path / "0.jpg", 3, tmp_path / "c.mp4")

    asyncio.run(go("mine", "spare"))
    assert [key for _, key in used] == ["mine", "spare", "mine", "spare", "mine", "mine"]
    assert used[-2:] == [("videoInference", "mine"), ("getResponse", "mine")]  # same account asks

    del used[:]
    asyncio.run(go("broke", "spare"))
    assert {key for kind, key in used if kind == "getResponse"} == {"spare"}
    assert sum(key == "spare" for kind, key in used if kind == "imageInference") == 4


THREE = ("Then it shows the result.", "A screen glows.")


def test_scenes_about_how_it_works_show_the_real_product_recording(tmp_path):
    said = []

    async def tour(text, folder, log):
        log("Recording the screen…")
        said.append(text)
        clip(folder / "own-aaaaaaaaaaaa.mp4", 20, "1280x704")
        steps = [
            {"at": 0.0, "did": "Opened the page", "text": "Nutcracker dashboard"},
            {"at": 6.0, "did": 'Clicked "Run sweep"', "text": "3 secrets sealed"},
        ]
        return {"video": "own-aaaaaaaaaaaa.mp4", "seconds": 20.0, "title": "Nut", "steps": steps}

    async def broken(text, folder, log):
        raise RuntimeError("npm install failed.")

    place = {f"show_{n}": "" for n in range(1, 7)} | {"show_2": "2", "show_3": "step 2"}

    async def steps(client):
        draft = await (await client.post("/api/drafts", json={"text": "x", "product": True})).json()
        idle = await (await client.get("/api/progress")).json()
        filmed = await (await client.post(f"/api/drafts/{draft['id']}/film")).json()
        return draft, idle, filmed

    async def go(tour, answers):
        asked = []

        async def ask(brief, data, schema):
            asked.append(data)
            return answers.pop(0)

        runware = FakeRunware()
        async with TestClient(TestServer(make_app(tmp_path, ask, runware, tour=tour))) as client:
            return await steps(client), runware, asked

    (draft, idle, filmed), runware, asked = asyncio.run(go(tour, [scenes(ONE, TWO, THREE), place]))
    assert [s["product"] for s in draft["scenes"]] == [False, True, True] and idle == {"doing": ""}
    assert draft["price"] == 0.12 and runware.drawn == [ONE[1]]  # only the drawn scene costs money
    assert 'Clicked "Run sweep". On screen: 3 secrets sealed' in asked[0]["chat"][-1]["text"]
    assert "2 of the scenes show the real product running." in draft["chat"][-1]["text"]
    assert runware.filmed == [ONE[1]] and filmed["film"]
    cuts = maker.product_cuts(
        draft["scenes"], [None, 1, 1], {"steps": [{}, {"at": 6.0}], "seconds": 20}
    )
    assert cuts == [None, 6.0, 9.0]  # the second scene carries on where the first stopped
    four = [{"seconds": 5}] * 4
    rolling = maker.product_cuts(
        four, [None, 0, None, 1], {"steps": [{"at": 0.0}, {"at": 12.0}], "seconds": 20}
    )
    assert rolling == [None, 0.0, 5.0, 12.0]  # the scene in between keeps the recording rolling
    frozen = {"steps": [{"at": 0.0}, {"at": 12.0}], "seconds": 20, "changes": [0.0, 1.0, 2.5]}
    assert maker.product_cuts(four, [None, 0, 0, 1], frozen) == [None, 0.0, None, 12.0]
    # ...but a still screen is never shown twice in a row: those scenes are drawn instead

    # The model answers the "where to show it" question with nothing: the words decide instead.
    nothing = {f"show_{n}": "" for n in range(1, 7)}
    sealed = ("Run a sweep and three secrets are sealed.", "A vault closes.")
    (draft, _, _), _, _ = asyncio.run(go(tour, [scenes(ONE, TWO, sealed), nothing]))
    assert [s["product"] for s in draft["scenes"]] == [False, True, True]
    lines = [{"say": say} for say in (ONE[0], TWO[0], sealed[0])]
    shown = [
        {"did": "Opened the page", "text": "x"},
        {"did": "Clicked", "text": "3 secrets sealed"},
    ]
    assert maker.by_words(lines, {"steps": shown}) == [None, 0, 1]

    (draft, _, _), runware, _ = asyncio.run(go(broken, [scenes(ONE, TWO)]))
    assert "couldn't film the real product" in draft["chat"][-1]["text"]
    assert not any(s["product"] for s in draft["scenes"]) and len(runware.drawn) == 2


def test_strangers_on_the_public_link_cannot_fill_the_disk_or_watch_the_owners_progress(tmp_path):
    from aiohttp.test_utils import make_mocked_request

    from agents.pitch.studio import STATUS, VISITOR_UPLOAD, plain_errors

    outside = {"Cf-Connecting-Ip": "203.0.113.7"}

    async def fine(_):
        return web.Response(text="saved")

    async def go():
        big = {"Content-Length": str(VISITOR_UPLOAD + 1)}
        theirs = make_mocked_request("POST", "/api/projects", headers={**outside, **big})
        mine = make_mocked_request("POST", "/api/projects", headers=big)
        uploads = (await plain_errors(theirs, fine)).status, (await plain_errors(mine, fine)).status
        app = make_app(tmp_path, None, FakeRunware())
        async with TestClient(TestServer(app)) as client:
            app[STATUS].append("Getting github.com/keon/secret-project…")
            seen = await (await client.get("/api/progress", headers=outside)).json()
            own = await (await client.get("/api/progress")).json()
        return uploads, seen, own

    uploads, seen, own = asyncio.run(go())
    assert uploads == (413, 200) and seen == {"doing": ""}
    assert own == {"doing": "Getting github.com/keon/secret-project…"}


def test_a_stranger_gets_real_footage_only_from_a_public_web_address(tmp_path):
    from agents.pitch import repo

    calls = []

    async def tour(text, folder, log, **how):
        calls.append(how)

    outside = {"Cf-Connecting-Ip": "203.0.113.7"}
    texts = ["See https://github.com/acme/scout", "Try it at https://scout.example.com/app."]

    async def go():
        async def ask(brief, data, schema):
            return scenes(ONE, TWO)

        async def unread(text, **_):
            return text

        app = make_app(tmp_path, ask, FakeRunware(), read=unread, tour=tour)
        async with TestClient(TestServer(app)) as client:
            for text in texts:
                reply = await client.post("/api/drafts", json={"text": text}, headers=outside)
                assert reply.status == 200

    asyncio.run(go())
    assert calls == [{"public_only": True}]  # the repo link alone never reaches the recorder
    assert (
        repo.site_in(texts[0]) is None and repo.site_in(texts[1]) == "https://scout.example.com/app"
    )


def test_a_project_made_of_agents_is_shown_by_filming_real_answers_from_them(tmp_path):
    from agents.pitch import talk

    readme = "| **Scout** | picks | [Chat](https://asi1.ai/ai/agent1q" + "a" * 58 + ") |\n"
    readme += "- Benchmark: `agent1q" + "b" * 58 + "`"

    async def writer(brief, data, schema):
        assert data["agents"][0] == {"name": "Scout", "about": "Scout picks Chat"}
        return {"message_1": "I have 50 credits for a recipe app. What should I buy?",
                "message_2": "agent1q" + "c" * 58, "message_3": ""}  # fmt: skip

    jobs = asyncio.run(talk.first_messages(talk.agents_in(readme), readme, writer))
    assert jobs == ["I have 50 credits for a recipe app. What should I buy?", talk.QUESTION]
    names = [agent["name"] for agent in talk.agents_in(readme)]
    assert names == ["Scout", "Benchmark"] and "<b>FAIL</b>" in talk.page(
        [{"name": "B", "address": "agent1q" + "b" * 58, "question": "?", "answer": "**FAIL** <x>",
          "seconds": 3}]
    )  # fmt: skip

    async def nothing_to_open(text, folder, log, **how):
        return None

    async def agents(told, folder, log):
        clip(folder / "own-bbbbbbbbbbbb.mp4", 12, "1280x704")
        steps = [{"at": 0.8, "did": 'Asked Scout "What do you do?"', "text": "Scout answered: x"}]
        return {"video": "own-bbbbbbbbbbbb.mp4", "seconds": 12.0, "title": "t", "steps": steps,
                "kind": "chat"}  # fmt: skip

    async def none_found(told, folder, log):
        return None

    async def go(talk):
        answers = [scenes(ONE, TWO), {f"show_{n}": "1" if n == 2 else "" for n in range(1, 7)}]

        async def ask(brief, data, schema):
            return answers.pop(0)

        app = make_app(tmp_path, ask, FakeRunware(), tour=nothing_to_open, talk=talk)
        async with TestClient(TestServer(app)) as client:
            reply = await client.post("/api/drafts", json={"text": "x", "product": True})
            return await reply.json()

    draft = asyncio.run(go(agents))
    assert [s["product"] for s in draft["scenes"]] == [False, True]
    assert "show real answers from the project's own agents" in draft["chat"][-1]["text"]
    assert (
        "no page to open and no agents to talk to"
        in asyncio.run(go(none_found))["chat"][-1]["text"]
    )


def gray(out):
    still = ["-f", "lavfi", "-i", "color=c=gray:s=2560x1408", "-frames:v", "1", str(out)]
    subprocess.run(["ffmpeg", "-y", "-v", "error", *still], check=True, stdin=subprocess.DEVNULL)


def test_without_ai_footage_scenes_are_title_cards_that_cost_nothing(tmp_path):
    drawn = []

    async def draw_cards(pages):
        for page, out in pages:
            drawn.append(page)
            gray(out)

    async def go():
        answers = [scenes(ONE, TWO) | {"title_1": "A messy inbox."}]

        async def ask(brief, data, schema):
            return answers.pop(0)

        runware = FakeRunware()
        app = make_app(tmp_path, ask, runware, style="cards", draw_cards=draw_cards)
        async with TestClient(TestServer(app)) as client:
            draft = await (
                await client.post("/api/drafts", json={"text": "# Inbox Zero\nx"})
            ).json()
            filmed = await (await client.post(f"/api/drafts/{draft['id']}/film")).json()
            return draft, filmed, runware

    draft, filmed, runware = asyncio.run(go())
    assert [s["card"] for s in draft["scenes"]] == [True, True] and draft["price"] == 0
    assert (
        "A messy inbox</h1>" in drawn[0] and "Inbox Zero" in drawn[0]
    )  # headline and project name
    assert ONE[0] not in drawn[0] and TWO[0] in drawn[3]  # no headline: the line itself is the card
    assert runware.drawn == [] and runware.filmed == [] and filmed["spent"] == 0 and filmed["film"]


def test_one_long_recording_carries_on_through_the_next_scenes(tmp_path):
    clip(tmp_path / "screen.mp4", 8, "640x400")

    async def steps(client):
        draft = await (await client.post("/api/drafts", json={"text": "x"})).json()
        url = f"/api/drafts/{draft['id']}"
        mine = (tmp_path / "screen.mp4").read_bytes()
        return await (await client.put(f"{url}/scenes/1/clip?name=a.mp4", data=mine)).json()

    three = scenes(ONE, TWO, THREE)
    draft, _, _ = drive(tmp_path, [three], steps)
    # 8 seconds over three 3-second scenes: all three are covered, the last one by 2 seconds
    assert [s["own"] for s in draft["scenes"]] == [True, True, True] and draft["price"] == 0


def test_a_numbered_request_only_reaches_the_part_of_the_video_it_names():
    """'Change scene 16' once rewrote scenes 19 and 20 too."""
    ask, asked = long_writer()
    chat = [{"from": "customer", "text": "A long story about our product."}]
    made, _ = asyncio.run(maker.write_scenes(chat, [], ask, seconds=180))
    del asked[:]
    chat = [*chat, {"from": "customer", "text": "Change only scene 9. Make scene 9 funnier"}]
    _, note = asyncio.run(maker.write_scenes(chat, made, ask))
    assert [(first, last) for first, last, _ in asked] == [(7, 12)] and note == "I changed scene 9."
    assert maker._scenes_named("fix scenes 3, 4 and 12 please, not 99", 24) == {3, 4, 12}
