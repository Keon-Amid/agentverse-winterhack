"""Pitch Crew's local pages: make a demo video by chatting, then narrate it in the voice booth.

Run: uv run python -m agents.pitch.studio
"""

import asyncio
import json
import logging
import re
import secrets
from functools import partial
from pathlib import Path

from aiohttp import ClientError, web
from dotenv import load_dotenv

from agents.pitch import cards, maker, public, repo
from agents.pitch.media import MediaError, lay_voice, mix, segment, video_seconds
from agents.pitch.timing import as_json, time_script, to_srt
from agents.scoring import AskModel, ScoringError

logger = logging.getLogger(__name__)

PAGE = Path(__file__).with_name("studio.html")
MAKER_PAGE = Path(__file__).with_name("maker.html")
DEFAULT_ROOT = Path("out/pitch")
PORT = 8010
MAX_UPLOAD = 1024**3
VISITOR_UPLOAD = 200 * 1024**2
VIDEO_TYPES = {".mp4", ".mov", ".webm", ".m4v"}
AUDIO_TYPES = {
    "audio/webm": "webm", "audio/mp4": "m4a", "audio/ogg": "ogg", "audio/wav": "wav",
    "video/webm": "webm", "video/mp4": "mp4",  # the camera and the voice in one file
}  # fmt: skip
MAX_MESSAGE = 4000
# This page only opens on this computer, so it may use the computer's own GitHub sign-in.
READ_HERE = partial(repo.with_repo, signed_in=True)
AT_ONCE = 4
MAX_SPOKEN_LINES = 30  # each line read by the AI voice is one paid request (a 3-minute video is 24)
ROOT = web.AppKey("root", Path)
ASK = web.AppKey("ask", object)
RUNWARE = web.AppKey("runware", maker.Runware)
READ = web.AppKey("read", object)
TOUR = web.AppKey("tour", object)
TALK = web.AppKey("talk", object)
CARDS = web.AppKey("cards", object)
STYLE = web.AppKey("style", str)
# What a scene without real footage looks like: an AI-drawn scene, a title card, or the headline
# over a moving background that Runware films.
STYLES = ("scenes", "cards", "motion")
STATUS = web.AppKey("status", list)
CAMERA = web.AppKey("camera", asyncio.Lock)
BUSY = web.AppKey("busy", set)


def folder(request: web.Request) -> Path:
    project = request.match_info["id"]
    path = request.app[ROOT] / project
    if not re.fullmatch(r"[0-9a-f]{12}", project) or not (path / "project.json").is_file():
        raise web.HTTPNotFound(text="That project doesn't exist.")
    return path


def load(path: Path) -> dict:
    return json.loads((path / "project.json").read_text())


def save(path: Path, project: dict) -> None:
    (path / "project.json").write_text(json.dumps(project, indent=2))


async def page(_: web.Request) -> web.FileResponse:
    return web.FileResponse(PAGE, headers={"Cache-Control": "no-store"})


async def create(request: web.Request) -> web.Response:
    """Multipart form, script first or last: `script` and `video`."""
    path = request.app[ROOT] / secrets.token_hex(6)
    path.mkdir(parents=True)
    script, video = "", None
    async for part in await request.multipart():
        if part.name == "script":
            script = await part.text()
        elif part.name == "video":
            suffix = Path(part.filename or "").suffix.lower()
            if suffix not in VIDEO_TYPES:
                raise web.HTTPBadRequest(text="Use an mp4, mov or webm video.")
            video = path / f"source{suffix}"
            with video.open("wb") as file:
                while chunk := await part.read_chunk(1024 * 256):
                    file.write(chunk)
    if video is None:
        raise web.HTTPBadRequest(text="Add a video first.")
    seconds = await video_seconds(video)
    time_script(script, seconds)  # refuse a script we can't time before saving anything
    save(path, {"video": video.name, "seconds": seconds, "script": script, "takes": []})
    return web.json_response({"id": path.name}, status=201)


async def show(request: web.Request) -> web.Response:
    path = folder(request)
    project = load(path)
    timed = as_json(*time_script(project["script"], project["seconds"]))
    return web.json_response({"id": path.name, **project, **timed})


async def set_script(request: web.Request) -> web.Response:
    path = folder(request)
    project = load(path)
    script = str((await request.json())["script"])
    time_script(script, project["seconds"])
    project["script"] = script
    save(path, project)
    return await show(request)


async def add_take(request: web.Request) -> web.Response:
    """The raw recording is the body. `offset` is how long the mic ran before the video moved."""
    path = folder(request)
    kind = AUDIO_TYPES.get(request.content_type)
    if kind is None:
        raise web.HTTPBadRequest(text="That recording format isn't supported.")
    try:
        offset = float(request.query.get("offset", "0"))
    except ValueError:
        offset = -1
    if not 0 <= offset < 30:
        raise web.HTTPBadRequest(text="The recording offset is wrong.")
    audio = await request.read()
    if not audio:
        raise web.HTTPBadRequest(text="The recording is empty.")
    project = load(path)
    take = {"file": f"take-{len(project['takes']) + 1}.{kind}", "offset": offset}
    if request.content_type.startswith("video/"):
        take["camera"] = True
    (path / take["file"]).write_bytes(audio)
    project["takes"].append(take)
    save(path, project)
    return web.json_response(take, status=201)


async def ai_voice(request: web.Request) -> web.Response:
    """Add a take read by the AI voice: each line starts when its words light up."""
    path = folder(request)
    busy = request.app[BUSY]
    if path.name in busy:
        raise web.HTTPConflict(text="The AI voice is still reading. It takes about a minute.")
    if public.is_visitor(request):
        public.book_write(request.app[ROOT])  # the AI voice spends credits too
    busy.add(path.name)
    try:
        project = load(path)
        lines, _ = time_script(project["script"], project["seconds"])
        if not 0 < len(lines) <= MAX_SPOKEN_LINES:
            raise MediaError(
                f"The AI voice reads up to {MAX_SPOKEN_LINES} lines. Shorten the script."
            )
        number = len(project["takes"]) + 1
        spoken = [path / f"spoken-{number}-{n}.mp3" for n in range(len(lines))]
        try:
            runware = request.app[RUNWARE]
            room = asyncio.Semaphore(AT_ONCE)  # a long script is 20 or more lines

            async def read(line, file) -> float:
                async with room:
                    return await runware.speak(line.text, file)

            costs = await asyncio.gather(
                *(read(line, file) for line, file in zip(lines, spoken, strict=True))
            )
            starts = [line.start for line in lines] + [project["seconds"]]
            clips = [(file, starts[n], starts[n + 1] - starts[n]) for n, file in enumerate(spoken)]
            take = {"file": f"take-{number}.wav", "offset": 0.0, "ai": True}
            await lay_voice(clips, project["seconds"], path / take["file"])
        finally:
            for file in spoken:
                file.unlink(missing_ok=True)
        project = load(path)  # a take recorded while we waited must not be lost
        if len(project["takes"]) + 1 != number:
            raise MediaError("A take was recorded while the AI voice was reading. Try again.")
        project["takes"].append(take)
        save(path, project)
        return web.json_response({**take, "cost": round(sum(costs), 4)}, status=201)
    finally:
        busy.discard(path.name)


async def export(request: web.Request) -> web.Response:
    path = folder(request)
    project = load(path)
    asked = await request.json()
    number, corner = asked.get("take"), asked.get("corner", "br")
    if not isinstance(number, int) or not 1 <= number <= len(project["takes"]):
        raise web.HTTPBadRequest(text="Record a take first.")
    if corner not in ("tl", "tr", "bl", "br"):
        raise web.HTTPBadRequest(text="Pick a corner for the camera: tl, tr, bl or br.")
    take = project["takes"][number - 1]
    _, words = time_script(project["script"], project["seconds"])
    srt = path / "captions.srt"
    srt.write_text(to_srt(words))
    await mix(
        path / project["video"], path / take["file"], take["offset"], project["seconds"],
        srt, path / "final.mp4", corner if take.get("camera") else None,
    )  # fmt: skip
    media = f"/media/{path.name}"
    return web.json_response({"video": f"{media}/final.mp4", "captions": f"{media}/captions.srt"})


async def media(request: web.Request) -> web.FileResponse:
    path = folder(request)
    name = request.match_info["name"]
    project = load(path)
    allowed = {
        project["video"],
        "final.mp4",
        "captions.srt",
        *(t["file"] for t in project["takes"]),
    }
    if name not in allowed or not (path / name).is_file():
        raise web.HTTPNotFound(text="That file doesn't exist.")
    return web.FileResponse(path / name, headers={"Cache-Control": "no-store"})


def save_draft(chat: list[dict], scenes: list[dict], root: Path = DEFAULT_ROOT) -> str:
    """Save scenes written elsewhere, such as in ASI:One. Returns the page to finish them on.

    Nothing is drawn or paid for until someone opens the page and asks for it.
    """
    path = root / "drafts" / secrets.token_hex(6)
    path.mkdir(parents=True)
    draft = {"chat": chat, "scenes": scenes, "spent": 0.0, "film": None, "look": maker.DEFAULT_LOOK}
    (path / "draft.json").write_text(json.dumps(draft, indent=2))
    return f"http://127.0.0.1:{PORT}/make#{path.name}"


async def maker_page(_: web.Request) -> web.FileResponse:
    return web.FileResponse(MAKER_PAGE, headers={"Cache-Control": "no-store"})


class Draft:
    """One video being worked on. Only one change runs at a time, so a double click can't pay twice."""

    def __init__(self, request: web.Request, new: bool = False):
        name = secrets.token_hex(6) if new else request.match_info["id"]
        self.path = request.app[ROOT] / "drafts" / name
        self._busy = request.app[BUSY]
        if new:
            self.path.mkdir(parents=True)
            self.data = {"chat": [], "scenes": [], "spent": 0.0, "film": None}
            self.data["look"] = maker.DEFAULT_LOOK
            self.data["style"] = request.app[STYLE]
            self._cards = request.app[CARDS]
        elif re.fullmatch(r"[0-9a-f]{12}", name) and (self.path / "draft.json").is_file():
            self._cards = request.app[CARDS]
            self.data = json.loads((self.path / "draft.json").read_text())
            # Drafts from before headlines could move: draw their cards again, in two layers.
            if "style" not in self.data:
                # A draft saved from chat has no style of its own: it gets this studio's.
                self.data["style"] = "cards" if self.data.get("ai") is False else request.app[STYLE]
            for scene in self.data["scenes"]:
                if scene.get("card") and "layers" not in scene:
                    scene.pop("card")
                    scene.pop("still", None)
        else:
            raise web.HTTPNotFound(text="That draft doesn't exist.")

    def __enter__(self):
        if self.path.name in self._busy:
            raise web.HTTPConflict(text="Still working on your last change.")
        self._busy.add(self.path.name)
        return self

    def __exit__(self, *_):
        self._busy.discard(self.path.name)

    def save(self) -> None:
        (self.path / "draft.json").write_text(json.dumps(self.data, indent=2))

    def reply(self) -> web.Response:
        base = f"/drafts/{self.path.name}"
        scenes = []
        for scene in self.data["scenes"]:
            ready = ("own" in scene or "still" in scene) and (
                self.path / maker.clip_name(scene, self.look)
            ).is_file()
            scenes.append({
                "say": scene["say"], "picture": scene["picture"], "seconds": scene["seconds"],
                "own": "own" in scene,
                "product": bool(scene.get("product")) and "own" in scene,
                "card": bool(scene.get("card") or scene.get("backdrop")) and "own" not in scene,
                "still": f"{base}/{scene['still']}" if "still" in scene else None,
                "clip": f"{base}/{maker.clip_name(scene, self.look)}" if ready else None,
            })  # fmt: skip
        return web.json_response({
            "id": self.path.name, "chat": self.data["chat"], "scenes": scenes,
            "spent": round(self.data["spent"], 4), "film": self.data["film"],
            "price": maker.price(self.path, self.data["scenes"], self.look),
            "look": self.look,
            "prices": {
                look: maker.price(self.path, self.data["scenes"], look) for look in maker.LOOKS
            },
            "seconds": sum(scene["seconds"] for scene in self.data["scenes"]),
        })  # fmt: skip

    @property
    def look(self) -> str:
        # A video filmed before looks existed was filmed the standard way.
        return self.data.get("look") or ("standard" if self.data["film"] else maker.DEFAULT_LOOK)

    async def draw(self, runware: maker.Runware) -> None:
        """A still for every scene that has none. Finished ones are kept if another fails.

        Scenes that share a character are drawn from the first one's picture, so the character
        looks the same. Those first ones are drawn first.
        """
        scenes = self.data["scenes"]
        models = maker.models_for(scenes)

        async def one(n: int) -> None:
            name = f"still-{secrets.token_hex(6)}.jpg"
            model = scenes[models[n]].get("still") if models[n] is not None else None
            like = self.path / model if model else None
            extra = (like,) if like else ()
            cost = await runware.still(scenes[n]["picture"], self.path / name, *extra)
            self.data["spent"] += cost  # on its own line: other scenes add theirs while we wait
            scenes[n]["still"] = name

        blank = [n for n, s in enumerate(scenes) if "still" not in s and "own" not in s]
        style = self.data.get("style", "scenes")
        if blank and style in ("cards", "motion"):
            # Scenes without real footage get the project's own words on screen: a title card, or
            # (motion) the headline over a moving background that Runware films.
            try:
                name, count, pages, made = self.data.get("name", ""), len(scenes), [], {}
                for n in blank:
                    key = secrets.token_hex(6)
                    made[n] = key
                    for layer in ("all", "base", "head"):
                        page = cards.card(scenes[n], name, n + 1, count, layer)
                        pages.append((page, self.path / f"still-{key}-{layer}.png"))
                await self._cards(pages)

                async def backdrop(n: int) -> None:
                    key, about = made[n], maker.BACKDROP_MOVES[n % len(maker.BACKDROP_MOVES)]
                    plate = self.path / f"still-{key}-plate.jpg"
                    cost = await runware.still(maker.BACKDROP.format(about=about), plate)
                    self.data["spent"] += cost
                    head = self.path / f"still-{key}-head.png"
                    await cards.preview(plate, head, self.path / f"still-{key}.jpg")
                    scenes[n].update(
                        still=f"still-{key}.jpg", backdrop=True, layers=[plate.name, head.name]
                    )

                if style == "motion":
                    await self._all(backdrop(n) for n in blank)
                else:
                    for n in blank:
                        key = made[n]
                        (self.path / f"still-{key}-all.png").rename(self.path / f"still-{key}.png")
                        layers = [f"still-{key}-base.png", f"still-{key}-head.png"]
                        scenes[n].update(still=f"still-{key}.png", card=True, layers=layers)
                self.save()
                return
            except Exception:  # no Chrome here: fall back to drawn pictures
                logger.exception("drawing the title cards failed")
        await self._all(one(n) for n in blank if models[n] is None)
        await self._all(one(n) for n in blank if models[n] is not None)

    async def show_product(self, scenes: list[dict], recording: dict, ask: AskModel) -> int:
        """Put pieces of the screen recording in the scenes they fit. Returns how many."""
        picks = await maker.place_product(scenes, recording, ask)
        starts = maker.product_cuts(scenes, picks, recording)
        shown = 0
        for scene, start in zip(scenes, starts, strict=True):
            if start is None:
                continue
            name = f"own-{secrets.token_hex(6)}.mp4"
            await segment(self.path / recording["video"], start, scene["seconds"], self.path / name)
            scene.update(own=name, product=True)
            shown += 1
        return shown

    async def film(self, runware: maker.Runware) -> None:
        async def one(scene: dict) -> None:
            out = self.path / maker.clip_name(scene, self.look)
            if scene.get("card"):
                base, head = (self.path / layer for layer in scene["layers"])
                await cards.clip(base, head, scene["seconds"], out)
                return
            if scene.get("backdrop"):
                plate, head = (self.path / layer for layer in scene["layers"])
                raw = out.with_name(f"raw-{out.name}")
                number = self.data["scenes"].index(scene)
                about = maker.BACKDROP_MOVES[number % len(maker.BACKDROP_MOVES)]
                extra = () if self.look == maker.DEFAULT_LOOK else (self.look,)
                cost = await runware.film(
                    maker.BACKDROP.format(about=about), plate, scene["seconds"], raw, *extra
                )
                self.data["spent"] += cost
                await cards.over(raw, head, scene["seconds"], out)
                raw.unlink(missing_ok=True)
                return
            extra = () if self.look == maker.DEFAULT_LOOK else (self.look,)
            cost = await runware.film(
                scene["picture"],
                self.path / scene["still"],
                scene["seconds"],
                self.path / maker.clip_name(scene, self.look),
                *extra,
            )
            self.data["spent"] += cost

        waiting = {maker.clip_name(s, self.look): s for s in self.data["scenes"]}
        await self._all(one(s) for name, s in waiting.items() if not (self.path / name).is_file())

    async def _all(self, jobs) -> None:
        """A few at a time: a 3-minute video is over 20 scenes, and Runware limits how many run."""
        room = asyncio.Semaphore(AT_ONCE)

        async def turn(job):
            async with room:
                return await job

        results = await asyncio.gather(*(turn(job) for job in jobs), return_exceptions=True)
        self.save()
        for result in results:
            if isinstance(result, BaseException):
                raise result


async def tell(request: web.Request) -> web.Response:
    """Start a draft, or change one: the customer says what they want in plain words."""
    body = await request.json()
    text = str(body.get("text", "")).strip()
    if not 0 < len(text) <= MAX_MESSAGE:
        raise web.HTTPBadRequest(text=f"Write something, up to {MAX_MESSAGE} characters.")
    seconds = body.get("seconds")
    if seconds is not None and not (
        isinstance(seconds, int) and maker.MIN_TOTAL_SECONDS <= seconds <= maker.MAX_TOTAL_SECONDS
    ):
        raise web.HTTPBadRequest(text="Pick a length from 15 seconds to 3 minutes.")
    status = request.app[STATUS]
    # Someone on the public link is a stranger. Their repo is never run on this computer, no page
    # is opened for them, and only public repos are read for them.
    visitor = public.is_visitor(request)
    read = repo.with_repo if visitor else request.app[READ]
    # Did they ask to see the real product in the video? (Strangers do unless they say no.)
    asked = bool(body.get("product", visitor)) and "id" not in request.match_info
    if visitor:
        public.book_write(request.app[ROOT])
        # A stranger's product is filmed only from a public web address, never by starting a repo.
        wanted = body.get("product", True) and "id" not in request.match_info
        body["product"] = bool(wanted and repo.site_in(text))
        barred = bool(wanted) and not body["product"]
    with Draft(request, new="id" not in request.match_info) as draft:
        try:
            if body.get("style") in STYLES and not draft.data["scenes"]:
                draft.data["style"] = body["style"]
            recording, problem = None, ""
            if body.get("product") and not draft.data["scenes"]:
                try:
                    # A longer video needs a longer look around the product.
                    how = {"clicks": 8 if seconds > 90 else 6} if (seconds or 0) > 45 else {}
                    if visitor:
                        how["public_only"] = True
                    log = (lambda _: None) if visitor else status.append
                    async with request.app[CAMERA]:  # one recording at a time: Chrome is heavy
                        recording = await request.app[TOUR](text, draft.path, log, **how)
                except Exception as error:  # the video still gets made, with drawn scenes
                    if type(error).__name__ != "TourError":
                        logger.exception("recording the product failed")
                    problem = f" I couldn't film the real product, so every scene is drawn. {error}"
            status.append("Reading what it says about itself…")
            told = await read(text)
            if asked and not recording and not problem:
                # Nothing to open in a browser. If the project is agents, the product is the
                # conversation: ask them what they do and film the real answers.
                try:
                    log = (lambda _: None) if visitor else status.append
                    async with request.app[CAMERA]:
                        recording = await request.app[TALK](told, draft.path, log)
                except Exception as error:
                    if type(error).__name__ != "TourError":
                        logger.exception("filming the agents failed")
                    problem = f" I couldn't film the real product, so every scene is drawn. {error}"
                if not recording and not problem and not visitor:
                    problem = (
                        " I found no page to open and no agents to talk to in this project, so"
                        " every scene is drawn. You can swap your own recording into any scene."
                    )
            if recording:
                told += "\n\n" + maker.seen_on_screen(recording)
            heading = re.search(r"^#\s+(.{2,60})$", told, re.MULTILINE)
            draft.data.setdefault("name", heading[1].strip() if heading else "")
            chat = [*draft.data["chat"], {"from": "customer", "text": told}]
            status.append("Writing the scenes…")
            scenes, note = await maker.write_scenes(
                chat, draft.data["scenes"], request.app[ASK], seconds
            )
            if "(Pitch Crew could not read github.com/" in told:
                note += (
                    " I couldn't read that GitHub repo, so I wrote this from your message alone."
                )
            if recording:
                draft.data["recording"] = recording  # kept, so it never has to be recorded twice
                status.append("Choosing where to show the real product…")
                shown = await draft.show_product(scenes, recording, request.app[ASK])
                real = (
                    "real answers from the project's own agents"
                    if recording.get("kind") == "chat"
                    else "the real product running"
                )
                note += (
                    f" {shown} of the scenes show {real}."
                    if shown
                    else " I recorded the product, but no line matched what was on screen."
                )
            note += problem
            if visitor and barred and (repo.LINK.search(text) or repo.SITE.search(text)):
                note += " Filming the real product only works on the computer Pitch Crew runs on, so these scenes are drawn. You can swap your own recording into any scene."
            draft.data.update(
                chat=[*chat, {"from": "crew", "text": note}], scenes=scenes, film=None
            )
            draft.save()
            status.append("Drawing the pictures…")
            try:
                await draft.draw(request.app[RUNWARE])
            except (MediaError, ClientError, TimeoutError) as error:
                # The scenes are saved. Filming draws whatever is missing.
                draft.data["chat"].append(
                    {"from": "crew", "text": f"A picture is missing. {error}"}
                )
                draft.save()
            return draft.reply()
        finally:
            status.clear()


async def progress(request: web.Request) -> web.Response:
    """The latest line about what is being worked on. One person uses this page at a time."""
    status = request.app[STATUS]
    # A stranger must not see what the owner is working on, such as a private repo's name.
    mine = status and not public.is_visitor(request)
    return web.json_response({"doing": status[-1] if mine else ""})


async def show_draft(request: web.Request) -> web.Response:
    return Draft(request).reply()


async def own_clip(request: web.Request) -> web.Response:
    """Put the customer's own recording in a scene (the body is the file), or take it out again."""
    with Draft(request) as draft:
        number = int(request.match_info["n"])
        if not 1 <= number <= len(draft.data["scenes"]):
            raise web.HTTPNotFound(text="That scene doesn't exist.")
        scene = draft.data["scenes"][number - 1]
        if request.method == "DELETE":
            scene.pop("own", None)
        else:
            suffix = Path(request.query.get("name", "")).suffix.lower()
            if suffix not in VIDEO_TYPES:
                raise web.HTTPBadRequest(text="Use an mp4, mov or webm video.")
            clip = draft.path / f"own-{secrets.token_hex(6)}{suffix}"
            with clip.open("wb") as file:
                async for chunk in request.content.iter_chunked(1024 * 256):
                    file.write(chunk)
            try:
                length = await video_seconds(clip)
            except MediaError:
                clip.unlink()
                raise
            scene["own"] = clip.name
            scene.pop("product", None)
            # A recording longer than its scene carries on through the next scenes, so one
            # screen recording can cover the whole "how it works" part.
            at = float(scene["seconds"])
            for later in draft.data["scenes"][number:]:
                if length - at < 2:
                    break
                piece = f"own-{secrets.token_hex(6)}.mp4"
                await segment(clip, at, later["seconds"], draft.path / piece)
                later["own"] = piece
                later.pop("product", None)
                at += later["seconds"]
        draft.data["film"] = None
        draft.save()
        return draft.reply()


async def film(request: web.Request) -> web.Response:
    """Film what isn't filmed yet, join it, and open it in the voice booth as a new project."""
    look = (await request.json() if request.can_read_body else {}).get("look")
    if look is not None and look not in maker.LOOKS:
        raise web.HTTPBadRequest(text="Pick a quality from the list.")
    with Draft(request) as draft:
        scenes = draft.data["scenes"]
        if not scenes:
            raise web.HTTPBadRequest(text="Describe your video first.")
        if public.is_visitor(request):
            # Strangers share one filming budget and can't pick a dearer look.
            unfilmed = {
                maker.clip_name(s, draft.look) if "still" in s else str(n): s["seconds"]
                for n, s in enumerate(scenes)
                if "own" not in s
            }
            public.book_film(
                request.app[ROOT],
                sum(s for name, s in unfilmed.items() if not (draft.path / name).is_file()),
            )
        elif look:
            draft.data["look"] = look
        await draft.draw(request.app[RUNWARE])
        await draft.film(request.app[RUNWARE])
        path = request.app[ROOT] / secrets.token_hex(6)
        path.mkdir()
        seconds = await maker.cut(draft.path, scenes, path / "source.mp4", draft.look)
        script = maker.script_for(scenes)
        save(path, {"video": "source.mp4", "seconds": seconds, "script": script, "takes": []})
        draft.data["film"] = path.name
        draft.save()
        return draft.reply()


async def draw(request: web.Request) -> web.Response:
    with Draft(request) as draft:
        await draft.draw(request.app[RUNWARE])
        return draft.reply()


async def start(request: web.Request) -> web.Response:
    """What a customer told Pitch Crew in chat, for the page to open with."""
    text = public.read_start(request.app[ROOT], request.match_info["id"])
    if text is None:
        raise web.HTTPNotFound(text="That link has run out. Tell us what you built here instead.")
    return web.json_response({"text": text})


async def draft_file(request: web.Request) -> web.FileResponse:
    name = request.match_info["name"]
    path = Draft(request).path / name
    if not re.fullmatch(r"(still|clip|own)-[0-9a-f]{12}\.\w+", name) or not path.is_file():
        raise web.HTTPNotFound(text="That file doesn't exist.")
    return web.FileResponse(path)


@web.middleware
async def plain_errors(request: web.Request, handler):
    # Another website open in the same browser must not be able to spend the user's credits.
    origin = request.headers.get("Origin")
    if origin and origin.split("://")[-1] != request.host:
        return web.Response(status=403, text="Open this page directly to use it.")
    # Strangers on the public link may not fill this computer's disk.
    if public.is_visitor(request) and request.method in ("POST", "PUT"):
        if request.content_length is None and request.can_read_body:
            return web.Response(status=411, text="Send the file's size with the upload.")
        if (request.content_length or 0) > VISITOR_UPLOAD:
            return web.Response(status=413, text="That file is too big. Use one under 200 MB.")
    try:
        return await handler(request)
    except (MediaError, ScoringError, ValueError) as error:
        return web.Response(status=400, text=str(error))
    except (ClientError, TimeoutError):
        return web.Response(status=502, text="Lost the connection to Runware. Try again.")


async def film_agents(readme: str, folder: Path, log) -> dict | None:
    from agents.pitch import talk  # Chrome is only needed when this is used

    return await talk.film(readme, folder, log, write=maker.ask_patiently)


def make_app(
    root: Path = DEFAULT_ROOT,
    ask: AskModel = maker.ask_patiently,
    runware: maker.Runware | None = None,
    read=READ_HERE,
    tour=repo.film_product,
    talk=None,
    style: str = "scenes",
    draw_cards=cards.draw,
) -> web.Application:
    """`style` is what a scene without real footage looks like unless a draft says otherwise."""
    app = web.Application(client_max_size=MAX_UPLOAD, middlewares=[plain_errors])
    app[ROOT] = root
    app[ASK] = ask
    app[RUNWARE] = runware or maker.Runware()
    app[BUSY] = set()
    app[READ] = read
    app[TOUR] = tour
    app[TALK] = talk or film_agents
    app[STYLE] = style
    app[CARDS] = draw_cards
    app[STATUS] = []
    app[CAMERA] = asyncio.Lock()
    app.add_routes([
        web.get("/", page),
        web.post("/api/projects", create),
        web.get("/api/projects/{id}", show),
        web.put("/api/projects/{id}/script", set_script),
        web.post("/api/projects/{id}/takes", add_take),
        web.post("/api/projects/{id}/voice", ai_voice),
        web.post("/api/projects/{id}/export", export),
        web.get("/media/{id}/{name}", media),
        web.get("/make", maker_page),
        web.get("/api/starts/{id}", start),
        web.post("/api/drafts", tell),
        web.get("/api/progress", progress),
        web.get("/api/drafts/{id}", show_draft),
        web.post("/api/drafts/{id}/chat", tell),
        web.put(r"/api/drafts/{id}/scenes/{n:\d+}/clip", own_clip),
        web.delete(r"/api/drafts/{id}/scenes/{n:\d+}/clip", own_clip),
        web.post("/api/drafts/{id}/draw", draw),
        web.post("/api/drafts/{id}/film", film),
        web.get("/drafts/{id}/{name}", draft_file),
    ])  # fmt: skip
    return app


if __name__ == "__main__":
    load_dotenv()
    # Keon's rule: a video shows the real project, not invented people and robots. Scenes without
    # real footage are the project's own headline, animated over a background Runware films.
    web.run_app(make_app(style="motion"), host="127.0.0.1", port=PORT)
