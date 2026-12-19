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


def card(scene: dict, name: str, number: int, count: int, layer: str = "all") -> str:
    """The page for one card. Without a headline, the spoken line itself is the card.

    `layer` "base" leaves the headline out and "head" is only the headline on nothing, so the two
    can move separately in the video.
    """
    title = " ".join(scene.get("title", "").split())
    head = title or scene["say"]
    size = 92 if len(head) <= 28 else 72 if len(head) <= 60 else 52
    page = (
        CARD.replace("SIZE", str(size))
        .replace("PART", f"{100 * number / count:.1f}")
        .replace("NAME", html.escape(name))
        .replace("HEAD", html.escape(head))
        .replace("SUB", "")
    )
    if layer == "base":
        page += "<style>h1 { visibility: hidden }</style>"
    if layer == "head":
        page += (
            "<style>body { background: transparent } .name, .where { visibility: hidden }</style>"
        )
    return page


async def draw(pages: list[tuple[str, Path]]) -> None:
    """Turn each page into a picture, twice as sharp as the video so the push-in stays crisp."""
    async with tour._chrome() as chrome:
        await chrome.send("Page.enable")
        await chrome.send(
            "Emulation.setDeviceMetricsOverride",
            width=WIDTH, height=HEIGHT, deviceScaleFactor=2, mobile=False,
        )  # fmt: skip
        # A page that sets no background comes out see-through, for the headline layer.
        clear = {"r": 0, "g": 0, "b": 0, "a": 0}
        await chrome.send("Emulation.setDefaultBackgroundColorOverride", color=clear)
        frame = (await chrome.send("Page.getFrameTree"))["frameTree"]["frame"]["id"]
        for page, out in pages:
            await chrome.send("Page.setDocumentContent", frameId=frame, html=page)
            await asyncio.sleep(0.2)
            shot = await chrome.send("Page.captureScreenshot", format="png")
            out.write_bytes(base64.b64decode(shot["data"]))


# The headline fades in and settles upward over the first second.
HEADLINE = (
    f"scale={WIDTH}:{HEIGHT}:flags=lanczos,format=rgba,fade=in:st=0.25:d=0.55:alpha=1[head];"
    "[back][head]overlay=x=0:y='if(lt(t,0.95),30*pow(1-t/0.95,2),0)':format=auto,format=yuv420p[out]"
)
ENCODE = ("-c:v", "libx264", "-preset", "fast", "-crf", "18", "-pix_fmt", "yuv420p",
          "-movflags", "+faststart")  # fmt: skip


async def clip(base: Path, head: Path, seconds: int, out: Path) -> None:
    """A title card as a clip: the background pushes in slowly and the headline animates on."""
    frames = seconds * 30
    await run(
        "ffmpeg", "-nostdin", "-y", "-v", "error", "-loop", "1", "-i", str(base),
        "-loop", "1", "-framerate", "30", "-i", str(head), "-filter_complex",
        f"[0:v]zoompan=z='1+0.035*on/{frames}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'"
        f":d={frames}:s={WIDTH}x{HEIGHT}:fps=30[back];[1:v]fps=30," + HEADLINE,
        "-map", "[out]", "-frames:v", str(frames), *ENCODE, str(out),
    )  # fmt: skip


async def over(footage: Path, head: Path, seconds: int, out: Path) -> None:
    """The headline animated over moving footage, which is dimmed so the words stay readable."""
    frames = seconds * 30
    await run(
        "ffmpeg", "-nostdin", "-y", "-v", "error", "-stream_loop", "-1", "-i", str(footage),
        "-loop", "1", "-framerate", "30", "-i", str(head), "-filter_complex",
        f"[0:v]fps=30,scale={WIDTH}:{HEIGHT}:force_original_aspect_ratio=increase,"
        f"crop={WIDTH}:{HEIGHT},eq=brightness=-0.05:saturation=0.9[back];[1:v]fps=30," + HEADLINE,
        "-map", "[out]", "-frames:v", str(frames), *ENCODE, str(out),
    )  # fmt: skip


async def preview(plate: Path, head: Path, out: Path) -> None:
    """One picture of a backdrop scene, for the storyboard."""
    await run(
        "ffmpeg", "-nostdin", "-y", "-v", "error", "-i", str(plate), "-i", str(head),
        "-filter_complex",
        f"[0:v]scale={WIDTH}:{HEIGHT}:force_original_aspect_ratio=increase,crop={WIDTH}:{HEIGHT},"
        f"eq=brightness=-0.05:saturation=0.9[back];[1:v]scale={WIDTH}:{HEIGHT}[head];"
        "[back][head]overlay=0:0",
        "-frames:v", "1", str(out),
    )  # fmt: skip
