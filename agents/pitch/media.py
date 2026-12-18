"""Runs ffmpeg for Pitch Crew."""

import asyncio
import json
from pathlib import Path

TIMEOUT = 300


class MediaError(Exception):
    """ffmpeg couldn't read or write a file."""


async def run(*args: str) -> str:
    try:
        process = await asyncio.create_subprocess_exec(
            *args,
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
    except FileNotFoundError as error:
        raise MediaError("ffmpeg isn't installed. On a Mac: brew install ffmpeg") from error
    try:
        out, err = await asyncio.wait_for(process.communicate(), TIMEOUT)
    except TimeoutError as error:
        raise MediaError("The video took too long to process. Try a shorter one.") from error
    finally:
        if process.returncode is None:
            process.kill()
            await process.wait()
    if process.returncode:
        raise MediaError(err.decode(errors="replace").strip()[-400:])
    return out.decode()


async def video_seconds(path: Path) -> float:
    out = await run(
        "ffprobe", "-v", "error", "-select_streams", "v:0",
        "-show_entries", "stream=codec_type:format=duration", "-of", "json", str(path),
    )  # fmt: skip
    info = json.loads(out)
    try:
        if not info["streams"]:
            raise KeyError("streams")
        return float(info["format"]["duration"])
    except (KeyError, ValueError) as error:
        raise MediaError("That file has no readable video.") from error


async def video_width(path: Path) -> int:
    out = await run(
        "ffprobe", "-v", "error", "-select_streams", "v:0",
        "-show_entries", "stream=width", "-of", "json", str(path),
    )  # fmt: skip
    try:
        return int(json.loads(out)["streams"][0]["width"])
    except (KeyError, IndexError, ValueError) as error:
        raise MediaError("That file has no readable video.") from error


BUBBLE = 0.22  # the camera circle is this wide, as a share of the video's width
MARGIN = 0.025  # and sits this far from the edges
CORNERS = {
    "tl": ("{m}", "{m}"),
    "tr": ("W-w-{m}", "{m}"),
    "bl": ("{m}", "H-h-{m}"),
    "br": ("W-w-{m}", "H-h-{m}"),
}


def bubble(width: int, offset: float, corner: str) -> str:
    """The filters that put the take's camera picture on the video as a circle in one corner."""
    size = max(2, round(width * BUBBLE / 2) * 2)
    half = size / 2
    x, y = (spot.format(m=round(width * MARGIN)) for spot in CORNERS[corner])
    return (
        "[0:v]fps=30,scale=trunc(iw/2)*2:trunc(ih/2)*2[base];"
        # A browser recording has uneven frame times: make it a steady 30 a second from 0:00 first,
        # then drop what the camera saw before the video moved, like the sound.
        f"[1:v]fps=30:start_time=0,trim=start={offset:.3f},setpts=PTS-{offset:.3f}/TB,"
        f"crop='min(iw,ih)':'min(iw,ih)',scale={size}:{size},setsar=1,format=yuv420p[cam];"
        # The circle is drawn once and reused for every frame, which keeps a long export fast.
        f"color=black:s={size}x{size}:r=30,format=gray,"
        f"geq=lum='255*clip({half}-hypot(X-{half}+0.5,Y-{half}+0.5)+0.5,0,1)',trim=end_frame=1[mask];"
        "[cam][mask]alphamerge[round];"
        # eof_action=pass: if the camera stops before the video does, the circle goes away.
        f"[base][round]overlay=x={x}:y={y}:eof_action=pass[picture]"
    )


async def mix(
    video: Path,
    audio: Path,
    offset: float,
    seconds: float,
    srt: Path,
    out: Path,
    corner: str | None = None,
):
    """Replace the video's sound with the take, trimmed so that it starts with the picture.

    With a corner ("tl", "tr", "bl" or "br") the take is a camera recording too, and its picture
    goes on the video as a circle in that corner, trimmed the same way.
    """
    partial = out.with_name("partial.mp4")
    voice = (
        f"[1:a]atrim=start={offset:.3f},asetpts=PTS-STARTPTS,"
        "loudnorm=I=-16:TP=-1.5:LRA=11,aresample=48000,"
        f"apad=whole_dur={seconds:.3f},atrim=end={seconds:.3f}[voice]"
    )
    if corner:
        voice += ";" + bubble(await video_width(video), offset, corner)
        picture = ["-map", "[picture]"]
    else:
        picture = ["-map", "0:v:0", "-vf", "scale=trunc(iw/2)*2:trunc(ih/2)*2"]
    await run(
        "ffmpeg", "-nostdin", "-y", "-v", "error",
        "-i", str(video), "-i", str(audio), "-i", str(srt),
        "-filter_complex", voice,
        *picture, "-map", "[voice]", "-map", "2:s", "-t", f"{seconds:.3f}",
        "-c:v", "libx264", "-preset", "veryfast",
        "-crf", "20", "-pix_fmt", "yuv420p", "-c:s", "mov_text", "-metadata:s:s:0", "language=eng",
        # Not 192k: ffmpeg 9.1's encoder hangs on a steady mono tone at that rate.
        "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", str(partial),
    )  # fmt: skip
    partial.replace(out)


async def sound_seconds(path: Path) -> float:
    out = await run(
        "ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)
    )
    try:
        return float(out)
    except ValueError as error:
        raise MediaError("That sound file can't be read.") from error


MAX_SPEED = 1.3  # faster than this and a voice sounds rushed


async def lay_voice(clips: list[tuple[Path, float, float]], seconds: float, out: Path) -> None:
    """One sound file as long as the video. Each clip is (file, when it starts, room it has).

    A clip longer than its room is sped up a little so it doesn't talk over the next one.
    """
    # Input 0 is silence as long as the video, so the result always starts at 0:00 and ends on time.
    inputs = ["-f", "lavfi", "-t", f"{seconds:.3f}", "-i", "anullsrc=r=48000:cl=mono"]
    filters = []
    for n, (clip, start, room) in enumerate(clips, 1):
        speed = min(MAX_SPEED, max(1.0, await sound_seconds(clip) / max(room, 0.1)))
        inputs += ["-i", str(clip)]
        filters.append(
            f"[{n}:a]aresample=48000,atempo={speed:.3f},adelay={round(start * 1000)}:all=1[a{n}]"
        )
    mixed = "[0:a]" + "".join(f"[a{n}]" for n in range(1, len(clips) + 1))
    await run(
        "ffmpeg", "-nostdin", "-y", "-v", "error", *inputs, "-filter_complex",
        ";".join(filters) + f";{mixed}amix=inputs={len(clips) + 1}:duration=first:normalize=0[out]",
        "-map", "[out]", "-ac", "1", "-c:a", "pcm_s16le", str(out),
    )  # fmt: skip


async def segment(video: Path, start: float, seconds: float, out: Path) -> None:
    """A piece of a screen recording, as its own clip."""
    await run(
        "ffmpeg", "-nostdin", "-y", "-v", "error", "-ss", f"{start:.3f}", "-t", f"{seconds:.3f}",
        "-i", str(video), "-an", "-c:v", "libx264", "-preset", "fast", "-crf", "18",
        "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(out),
    )  # fmt: skip
