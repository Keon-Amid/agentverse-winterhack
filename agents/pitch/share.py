"""The public side of Pitch Crew: the page where a customer watches and downloads a finished video.

Read-only on purpose. Nothing here can start work or spend money, so it is safe to put on the
internet, unlike the studio. A video's address is its 12-character id, which is hard to guess.

Run: uv run python -m agents.pitch.share
"""

import html
import json
import re
from pathlib import Path

from aiohttp import web

from agents.pitch.timing import time_script, to_srt

PAGE = Path(__file__).with_name("watch.html")
DEFAULT_ROOT = Path("out/pitch")
PORT = 8011
ROOT = web.AppKey("root", Path)
TIMESTAMP = re.compile(r"^\[?\d+:[0-5]\d(?:\.\d+)?\]?\s+")
SAFE = {
    "Content-Security-Policy": (
        "default-src 'none'; media-src 'self'; img-src 'self'; style-src 'unsafe-inline' "
        "https://fonts.googleapis.com; font-src https://fonts.gstatic.com; "
        "base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
    ),
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
}
MISSING = "That video doesn't exist. Check the link Pitch Crew sent you."


def project(request: web.Request) -> tuple[Path, dict]:
    name = request.match_info["id"]
    path = request.app[ROOT] / name
    try:
        if not re.fullmatch(r"[0-9a-f]{12}", name):
            raise ValueError(name)
        saved = json.loads((path / "project.json").read_text())
        if not (path / saved["video"]).is_file():
            raise ValueError(name)
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise web.HTTPNotFound(text=MISSING, headers=SAFE) from error
    return path, saved


def video_file(path: Path, saved: dict) -> Path:
    """The narrated version once someone has recorded a voice in the booth, the silent one until then."""
    narrated = path / "final.mp4"
    return narrated if narrated.is_file() else path / saved["video"]


def spoken_lines(saved: dict) -> list[str]:
    lines = [TIMESTAMP.sub("", raw.strip()) for raw in saved["script"].splitlines()]
    return [line for line in lines if line]


def captions(saved: dict) -> str:
    """As SRT. Empty if the script can't be timed, so the video still plays without captions."""
    try:
        _, words = time_script(saved["script"], float(saved["seconds"]))
    except (ValueError, KeyError, TypeError):
        return ""
    return to_srt(words)


async def watch(request: web.Request) -> web.Response:
    path, saved = project(request)
    name = path.name
    lines = spoken_lines(saved)
    title = lines[0] if lines else "Your demo video"
    script = "\n".join(f"<li>{html.escape(line)}</li>" for line in lines)
    narrated = video_file(path, saved).name == "final.mp4"
    page = (
        PAGE.read_text()
        .replace("{{id}}", name)
        .replace("{{title}}", html.escape(title))
        .replace("{{script}}", script)
        .replace("{{seconds}}", str(round(float(saved["seconds"]))))
        .replace("{{sound}}", "Narrated" if narrated else "No voice yet")
    )
    return web.Response(text=page, content_type="text/html", headers=SAFE)


async def video(request: web.Request) -> web.FileResponse:
    path, saved = project(request)
    headers = dict(SAFE)
    if "download" in request.query:
        headers["Content-Disposition"] = 'attachment; filename="pitch-crew-demo.mp4"'
    return web.FileResponse(video_file(path, saved), headers=headers)


async def captions_file(request: web.Request) -> web.Response:
    _, saved = project(request)
    srt = captions(saved)
    if request.match_info["kind"] == "srt":
        headers = {**SAFE, "Content-Disposition": 'attachment; filename="captions.srt"'}
        return web.Response(text=srt, content_type="application/x-subrip", headers=headers)
    stamps = re.sub(r"(\d\d:\d\d:\d\d),(\d\d\d)", r"\1.\2", srt)
    return web.Response(text=f"WEBVTT\n\n{stamps}", content_type="text/vtt", headers=SAFE)


async def nothing(_: web.Request) -> web.Response:
    return web.Response(status=404, text=MISSING, headers=SAFE)


def make_app(root: Path = DEFAULT_ROOT) -> web.Application:
    app = web.Application()
    app[ROOT] = root
    app.add_routes([
        web.get("/v/{id}", watch),
        web.get("/v/{id}/video.mp4", video),
        web.get(r"/v/{id}/captions.{kind:vtt|srt}", captions_file),
        web.get("/{anything:.*}", nothing),
    ])  # fmt: skip
    return app


if __name__ == "__main__":
    web.run_app(make_app(), host="127.0.0.1", port=PORT)
