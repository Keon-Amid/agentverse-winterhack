"""Title cards: the scenes of a video that have no real footage.

A card is the scene's headline in large type with the project's name, drawn by Chrome and given a
slow push-in. It is made on this machine for free, and it is about the project, which a picture of
an invented person in an invented place is not.
"""

import asyncio
import base64
import html
from pathlib import Path

from agents.pitch import tour
from agents.pitch.media import run

WIDTH, HEIGHT = 1280, 704

CARD = """<!doctype html><meta charset="utf-8"><style>
* { box-sizing: border-box; margin: 0 }
body { width: 1280px; height: 704px; padding: 72px 96px; display: flex; flex-direction: column;
  background: #14161a; color: #f1f2f4; font-family: "Helvetica Neue", "Segoe UI", Arial, sans-serif;
  -webkit-font-smoothing: antialiased }
.name { font-size: 24px; font-weight: 600; color: #a0a6b1; letter-spacing: -.01em }
h1 { margin: auto 0; max-width: 17ch; font-size: SIZEpx; line-height: 1.06; font-weight: 700;
  letter-spacing: -.03em; text-wrap: balance }
.line { max-width: 44ch; margin-top: -40px; margin-bottom: auto; font-size: 30px; line-height: 1.35; color: #a0a6b1 }
.where { height: 4px; border-radius: 2px; background: #30353f }
.where i { display: block; height: 100%; width: PART%; border-radius: 2px; background: #f1f2f4 }
</style><p class="name">NAME</p><h1>HEAD</h1>SUB<div class="where"><i></i></div>"""


def card(scene: dict, name: str, number: int, count: int) -> str:
    """The page for one card. Without a headline, the spoken line itself is the card."""
    title = " ".join(scene.get("title", "").split())
    head = title or scene["say"]
    size = 92 if len(head) <= 28 else 72 if len(head) <= 60 else 52
    return (
        CARD.replace("SIZE", str(size))
        .replace("PART", f"{100 * number / count:.1f}")
        .replace("NAME", html.escape(name))
        .replace("HEAD", html.escape(head))
        .replace("SUB", "")
    )


async def draw(pages: list[tuple[str, Path]]) -> None:
    """Turn each page into a picture, twice as sharp as the video so the push-in stays crisp."""
    async with tour._chrome() as chrome:
        await chrome.send("Page.enable")
        await chrome.send(
            "Emulation.setDeviceMetricsOverride",
            width=WIDTH, height=HEIGHT, deviceScaleFactor=2, mobile=False,
        )  # fmt: skip
        frame = (await chrome.send("Page.getFrameTree"))["frameTree"]["frame"]["id"]
        for page, out in pages:
            await chrome.send("Page.setDocumentContent", frameId=frame, html=page)
            await asyncio.sleep(0.2)
            shot = await chrome.send("Page.captureScreenshot", format="png")
            out.write_bytes(base64.b64decode(shot["data"]))


async def clip(picture: Path, seconds: int, out: Path) -> None:
    """The card as a clip: a short fade in and a slow push-in, so it is never a frozen frame."""
    frames = seconds * 30
    await run(
        "ffmpeg", "-nostdin", "-y", "-v", "error", "-loop", "1", "-i", str(picture),
        "-vf",
        f"zoompan=z='1+0.035*on/{frames}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'"
        f":d={frames}:s={WIDTH}x{HEIGHT}:fps=30,fade=in:0:9",
        "-frames:v", str(frames), "-c:v", "libx264", "-preset", "fast", "-crf", "18",
        "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(out),
    )  # fmt: skip
